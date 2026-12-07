#!/usr/bin/env python3
"""Validate source repository/commit hints embedded in verified Proxmox .debs.

The input .deb files have already been selected from the signature-verified
Packages index and checked by probe-proxmox-source-binaries.py. This stage
treats the embedded SOURCE file only as a lead: it validates the remote commit
and the package's Debian changelog before recording a usable source mapping.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any


class VerificationError(RuntimeError):
    """A SOURCE hint is malformed or a verified revision cannot be established."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VerificationError(f"cannot read {path}: {exc}") from exc


def parse_source_hint(text: str) -> tuple[str, str]:
    urls = re.findall(r"^\s*git clone\s+(https?://\S+|git://\S+)", text, re.MULTILINE)
    commits = re.findall(r"^\s*git checkout\s+([0-9a-f]{40})\s*$", text, re.MULTILINE)
    if len(urls) != 1 or len(commits) != 1:
        raise VerificationError(
            f"SOURCE file must contain one git clone URL and one full commit SHA "
            f"(found {len(urls)} URLs and {len(commits)} SHAs)"
        )
    url = urls[0].rstrip(".,")
    if not re.fullmatch(r"(?:git|https)://git\.proxmox\.com/git/[A-Za-z0-9_.+-]+\.git", url):
        raise VerificationError(f"SOURCE URL is not a canonical Proxmox Git-service URL: {url}")
    return url, commits[0]


def changelog_first_line(root: Path, commit: str) -> tuple[str, str]:
    for path in ("debian/changelog", "changelog.Debian", "debian/changelog.Debian"):
        result = subprocess.run(
            ["git", "-C", str(root), "show", f"{commit}:{path}"],
            check=False, capture_output=True, text=True,
        )
        if result.returncode == 0 and result.stdout.splitlines():
            return path, result.stdout.splitlines()[0]
    raise VerificationError(f"{commit}: no supported Debian changelog path exists at this commit")


def canonical_https(url: str) -> str:
    if url.startswith("git://"):
        return "https://" + url.removeprefix("git://")
    return url


def validate_changelog_line(source_name: str, source_version: str, line: str) -> None:
    expected = f"{source_name} ({source_version}) "
    if not line.startswith(expected):
        raise VerificationError(
            f"changelog line does not match {source_name} {source_version}: {line!r}"
        )


def verify_one(
    source_name: str,
    source_version: str,
    url: str,
    commit: str,
    workspace: Path,
) -> dict[str, Any]:
    attempts = [url]
    https = canonical_https(url)
    if https != url:
        attempts.append(https)

    errors = []
    checkout = workspace / (source_name + "-" + commit[:10])
    for candidate in attempts:
        if checkout.exists():
            shutil.rmtree(checkout)
        result = subprocess.run(
            ["git", "clone", "--quiet", "--filter=blob:none", candidate, str(checkout)],
            check=False, capture_output=True, text=True, timeout=90,
        )
        if result.returncode == 0:
            selected_url = candidate
            break
        errors.append({
            "url": candidate,
            "error": (result.stderr.strip() or result.stdout.strip())[-1200:],
        })
    else:
        return {
            "source_package": source_name,
            "source_version": source_version,
            "source_url": url,
            "source_commit": commit,
            "status": "remote-clone-failed",
            "attempts": errors,
        }

    fetched = subprocess.run(
        ["git", "-C", str(checkout), "fetch", "--quiet", "--no-tags", "origin", commit],
        check=False, capture_output=True, text=True, timeout=60,
    )
    if fetched.returncode:
        return {
            "source_package": source_name,
            "source_version": source_version,
            "source_url": url,
            "source_commit": commit,
            "transport_url": selected_url,
            "status": "commit-fetch-failed",
            "error": (fetched.stderr.strip() or fetched.stdout.strip())[-1200:],
        }
    exists = subprocess.run(
        ["git", "-C", str(checkout), "cat-file", "-e", f"{commit}^{{commit}}"],
        check=False, capture_output=True, text=True,
    )
    if exists.returncode:
        return {
            "source_package": source_name,
            "source_version": source_version,
            "source_url": url,
            "source_commit": commit,
            "transport_url": selected_url,
            "status": "commit-not-present",
        }

    path, first = changelog_first_line(checkout, commit)
    try:
        validate_changelog_line(source_name, source_version, first)
    except VerificationError:
        return {
            "source_package": source_name,
            "source_version": source_version,
            "source_url": url,
            "source_commit": commit,
            "transport_url": selected_url,
            "status": "changelog-mismatch",
            "changelog_path": path,
            "changelog_line": first,
        }
    tags = subprocess.run(
        ["git", "-C", str(checkout), "tag", "--points-at", commit],
        check=False, capture_output=True, text=True,
    )
    return {
        "source_package": source_name,
        "source_version": source_version,
        "source_url": url,
        "source_commit": commit,
        "transport_url": selected_url,
        "status": "verified-exact-source-commit",
        "changelog_path": path,
        "changelog_line": first,
        "exact_tags": tags.stdout.splitlines() if tags.returncode == 0 else [],
    }


def verify_evidence(evidence: dict[str, Any], scratch: Path) -> dict[str, Any]:
    if evidence.get("schema_version") != 1:
        raise VerificationError("source evidence schema version is not 1")
    if evidence.get("evidence", {}).get("apt_simulation_only") is not True:
        raise VerificationError("source hints are not tied to the APT simulation")
    scratch.mkdir(parents=True, exist_ok=True)

    grouped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for source_name, rows in evidence.get("sources", {}).items():
        for row in rows:
            for doc in row.get("documentation", []):
                if not doc.get("path", "").endswith("/SOURCE"):
                    continue
                url, commit = parse_source_hint(doc.get("text", ""))
                key = (source_name, row["source_version"], url, commit)
                grouped[key] = {
                    "source_package": source_name,
                    "source_version": row["source_version"],
                    "url": url,
                    "commit": commit,
                }

    results = []
    with tempfile.TemporaryDirectory(prefix="carbide-source-hint-check-") as temp:
        root = Path(temp)
        for item in sorted(grouped.values(), key=lambda row: row["source_package"]):
            try:
                results.append(verify_one(
                    item["source_package"], item["source_version"],
                    item["url"], item["commit"], root,
                ))
            except (OSError, subprocess.TimeoutExpired, VerificationError) as exc:
                results.append({
                    "source_package": item["source_package"],
                    "source_version": item["source_version"],
                    "source_url": item["url"],
                    "source_commit": item["commit"],
                    "status": "verification-error",
                    "error": str(exc),
                })

    verified = [row for row in results if row["status"] == "verified-exact-source-commit"]
    return {
        "schema_version": 1,
        "purpose": (
            "Verify repository and commit references found in SHA-256-verified "
            "Proxmox binary package SOURCE documentation; not a binary installation "
            "or source-build result."
        ),
        "results": results,
        "verified_sources": {
            row["source_package"]: {
                "repository": row["source_url"].rsplit("/", 1)[-1].removesuffix(".git"),
                "url": row["source_url"].replace("git://", "https://", 1),
                "version": row["source_version"],
                "commit": row["source_commit"],
                "changelog_path": row["changelog_path"],
                "changelog_line": row["changelog_line"],
                "exact_tags": row["exact_tags"],
            }
            for row in verified
        },
        "summary": {
            "source_hints_found": len(results),
            "verified_exact_source_commits": len(verified),
            "unverified_source_hints": len(results) - len(verified),
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-evidence", required=True, type=Path)
    parser.add_argument("--scratch-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        evidence = verify_evidence(read_json(args.source_evidence), args.scratch_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(args.output)
    except (VerificationError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Embedded SOURCE hints found: {evidence['summary']['source_hints_found']}")
    print(f"Exact source commits verified: {evidence['summary']['verified_exact_source_commits']}")
    for row in evidence["results"]:
        print(row["source_package"], row["status"], row.get("source_commit", ""))
    print(f"Evidence: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
