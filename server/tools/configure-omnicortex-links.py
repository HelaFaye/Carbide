#!/usr/bin/env python3
"""Build OmniCortex's private linked-host configuration for Carbide Studio.

The bearer token is read from a protected file (normally a systemd credential),
never from argv or the environment. It is written only to the supplied runtime
file, which must live in a private service-owned directory.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import stat
import sys
import tempfile
from pathlib import Path

GATEWAY_URL = "http://127.0.0.1:7869"
LINK_NAME = "Carbide"


def read_token(path: Path) -> str:
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError(f"cannot inspect gateway token credential: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("gateway token credential must be a regular file, not a symlink")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("gateway token credential must not be group- or world-accessible")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("gateway token credential changed while it was opened")
        if not stat.S_ISREG(opened.st_mode) or opened.st_size < 32 or opened.st_size > 4096:
            raise ValueError("gateway token credential must contain 32..4096 bytes")
        data = os.read(fd, 4097)
    finally:
        os.close(fd)
    if len(data) > 4096:
        raise ValueError("gateway token credential exceeds 4096 bytes")
    try:
        token = data.decode("ascii").removesuffix("\n").removesuffix("\r")
    except UnicodeDecodeError as exc:
        raise ValueError("gateway token must be ASCII") from exc
    if not 32 <= len(token) <= 256 or any(ord(c) < 0x21 or ord(c) > 0x7e for c in token):
        raise ValueError("gateway token must contain 32..256 printable non-space ASCII bytes")
    return token


def private_parent(path: Path) -> Path:
    parent = path.parent
    try:
        info = parent.lstat()
    except OSError as exc:
        raise ValueError(f"cannot inspect links-file directory: {exc}") from exc
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("links-file parent must be a real directory, not a symlink")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("links-file parent directory must be private (0700)")
    resolved = parent.resolve(strict=True)
    if resolved != parent.absolute():
        raise ValueError("links-file parent directory must not traverse symlinks")
    return parent


def write_links(token_file: Path, output: Path) -> None:
    token = read_token(token_file)
    private_parent(output)
    try:
        existing = output.lstat()
    except FileNotFoundError:
        existing = None
    if existing is not None and not stat.S_ISREG(existing.st_mode):
        raise ValueError("existing links-file path must be a regular file, not a symlink")
    payload = {
        "links": [{
            "name": LINK_NAME,
            "url": GATEWAY_URL,
            "token": token,
            "fingerprint": "",
            # An OpenAI-compatible inference endpoint, not a linked OmniCortex Studio: OmniCortex then uses it
            # for inference only and never sends it Studio administration requests.
            "kind": "openai",
        }]
    }
    encoded = (json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    fd, tmp_name = tempfile.mkstemp(prefix=".carbide-links-", suffix=".tmp", dir=str(output.parent))
    tmp = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, output)
        os.chmod(output, 0o600)
        dir_fd = os.open(output.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", required=True, help="systemd credential file containing the Carbide client token")
    parser.add_argument("--output", required=True, help="links.json destination in a private runtime directory")
    args = parser.parse_args(argv)
    try:
        write_links(Path(args.token_file), Path(args.output))
    except (OSError, ValueError) as exc:
        print(f"carbide Studio link configuration failed: {exc}", file=sys.stderr)
        return 1
    print(f"configured OmniCortex linked host {LINK_NAME} at {GATEWAY_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
