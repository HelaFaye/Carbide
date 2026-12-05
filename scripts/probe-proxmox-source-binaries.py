#!/usr/bin/env python3
"""Extract source-provenance evidence from authenticated Proxmox .deb files.

The .deb files are downloaded only to inspect their embedded documentation.
They are never installed or used as build inputs. Every file is selected from
the signed ARM64 Packages index, then checked for exact size and SHA-256 before
dpkg-deb extracts documentation into a temporary directory.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

TARGET_SOURCES = (
    "libcrypt-openssl-rsa-perl",
    "libtpms",
    "lvm2",
    "proxmox-enterprise-support-keyring",
    "rrdtool",
    "swtpm",
)
REPOSITORY_ROOT = "https://download.proxmox.com/debian/pve/"
FILENAME_PREFIX = "dists/trixie/pve-no-subscription/binary-arm64/"
USER_AGENT = "Carbide-Proxmox-Source-Provenance/1.0"


class EvidenceError(RuntimeError):
    """An index record or downloaded package failed validation."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"cannot read JSON file {path}: {exc}") from exc


def apt_source_rows(apt: dict[str, Any]) -> list[dict[str, str]]:
    if apt.get("architecture") != "arm64" or apt.get("suite") != "trixie":
        raise EvidenceError("APT resolution must target ARM64 Trixie")
    if apt.get("resolver") != "APT" or apt.get("simulation_only") is not True:
        raise EvidenceError("APT input must be the recorded resolver simulation")
    rows = apt.get("plans", {}).get("no_recommends")
    if not isinstance(rows, list) or not rows:
        raise EvidenceError("APT no-Recommends plan is missing")
    return [
        row for row in rows
        if row.get("repository_family") == "proxmox"
        and row.get("source_package") in TARGET_SOURCES
    ]


def select_package_records(
    inventory: dict[str, Any],
    apt: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    if inventory.get("signature_verified") is not True:
        raise EvidenceError("Proxmox InRelease signature was not verified")
    if inventory.get("architecture") != "arm64" or inventory.get("codename") != "trixie":
        raise EvidenceError("signed index is not the ARM64 Trixie inventory")
    binary_records = inventory.get("binary_packages")
    if not isinstance(binary_records, list):
        raise EvidenceError("signed index has no binary package records")

    wanted: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    for row in apt_source_rows(apt):
        key = (
            row["package"], row["version"], row["architecture"],
            row["source_package"], row["source_version"],
        )
        wanted[key] = row

    selected: dict[str, list[dict[str, Any]]] = {
        name: [] for name in TARGET_SOURCES
    }
    found: set[tuple[str, str, str, str, str]] = set()
    for record in binary_records:
        key = (
            record.get("Package", ""),
            record.get("Version", ""),
            record.get("Architecture", ""),
            record.get("Source-Package", record.get("Package", "")),
            record.get("Source-Version", record.get("Version", "")),
        )
        if key not in wanted:
            continue
        source_name = key[3]
        filename = record.get("Filename", "")
        digest = record.get("SHA256", "")
        size = record.get("Size", "")
        path = PurePosixPath(filename)
        if (
            not filename.startswith(FILENAME_PREFIX)
            or path.is_absolute()
            or ".." in path.parts
        ):
            raise EvidenceError(f"unsafe or unexpected package filename: {filename!r}")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise EvidenceError(f"{key[0]} has no valid signed-index SHA256")
        if not size.isdigit():
            raise EvidenceError(f"{key[0]} has no valid signed-index size")
        selected[source_name].append({
            "package": key[0],
            "version": key[1],
            "architecture": key[2],
            "source_package": source_name,
            "source_version": key[4],
            "filename": filename,
            "sha256": digest,
            "size": int(size),
            "repository": "Proxmox Trixie pve-no-subscription",
            "provenance": "signed ARM64 Packages index",
        })
        found.add(key)

    missing = sorted(set(wanted) - found)
    if missing:
        raise EvidenceError(
            "APT selected packages missing from the signed package index: "
            + ", ".join(f"{row[0]}={row[1]}:{row[2]}" for row in missing)
        )
    for records in selected.values():
        records.sort(key=lambda row: (row["package"], row["architecture"]))
    return {source_name: records for source_name, records in selected.items() if records}


def download_verified(record: dict[str, Any], destination: Path) -> None:
    url = REPOSITORY_ROOT + record["filename"]
    request = Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    size = 0
    try:
        with urlopen(request, timeout=90) as response, destination.open("wb") as out:
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                out.write(block)
                digest.update(block)
                size += len(block)
    except (OSError, URLError) as exc:
        raise EvidenceError(f"download failed for {record['filename']}: {exc}") from exc
    if size != record["size"]:
        raise EvidenceError(
            f"{record['package']}: size mismatch (expected {record['size']}, got {size})"
        )
    if digest.hexdigest() != record["sha256"]:
        raise EvidenceError(f"{record['package']}: SHA-256 mismatch")


def dpkg_field(deb: Path, field: str) -> str:
    result = subprocess.run(
        ["dpkg-deb", "--field", str(deb), field],
        check=False, capture_output=True, text=True,
    )
    if result.returncode:
        raise EvidenceError(
            f"dpkg-deb could not read {field} for {deb.name}: "
            f"{result.stderr.strip()}"
        )
    return result.stdout.strip()


def bounded_text(path: Path, *, max_bytes: int = 24_000, max_lines: int = 40) -> str:
    raw = path.read_bytes()[:max_bytes]
    if path.name.endswith(".gz"):
        try:
            raw = gzip.decompress(path.read_bytes())[:max_bytes]
        except OSError as exc:
            raise EvidenceError(f"invalid gzip documentation file {path}: {exc}") from exc
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[:max_lines]) + "\n[truncated]"
    if len(text) > max_bytes:
        text = text[:max_bytes] + "\n[truncated]"
    return text


def inspect_package(
    record: dict[str, Any],
    package_dir: Path,
    scratch: Path,
) -> dict[str, Any]:
    deb = scratch / (record["package"] + "_" + record["version"] + ".deb")
    download_verified(record, deb)
    fields = {
        key: dpkg_field(deb, key)
        for key in ("Package", "Version", "Architecture", "Source")
    }
    for key in ("Package", "Version", "Architecture"):
        expected = record[key.lower()]
        if fields[key] != expected:
            raise EvidenceError(
                f"{record['package']}: .deb {key} mismatch "
                f"(index {expected!r}, archive {fields[key]!r})"
            )

    extract = package_dir / (
        record["package"] + "-" + hashlib.sha256(record["filename"].encode()).hexdigest()[:10]
    )
    extract.mkdir(parents=True)
    result = subprocess.run(
        ["dpkg-deb", "--extract", str(deb), str(extract)],
        check=False, capture_output=True, text=True,
    )
    if result.returncode:
        raise EvidenceError(
            f"dpkg-deb extraction failed for {record['package']}: {result.stderr.strip()}"
        )

    docs = extract / "usr/share/doc"
    evidence_files: list[dict[str, str]] = []
    if docs.exists():
        for path in sorted(docs.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            if path.name == "SOURCE" or path.name in {
                "changelog.Debian.gz", "changelog.gz", "copyright"
            }:
                evidence_files.append({
                    "path": "/" + path.relative_to(extract).as_posix(),
                    "text": bounded_text(path),
                })

    source_files = [
        item for item in evidence_files
        if item["path"].endswith("/SOURCE")
    ]
    source_hints = []
    for item in source_files:
        text = item["text"]
        urls = re.findall(r"https?://[^\s'\"<>]+", text)
        revisions = re.findall(r"\b[0-9a-f]{40}\b", text)
        source_hints.append({
            "path": item["path"],
            "urls": sorted(set(urls)),
            "commit_shas": sorted(set(revisions)),
        })

    return {
        **record,
        "archive_control": fields,
        "archive_verified": True,
        "source_hint_status": "found" if source_hints else "no-SOURCE-file",
        "source_hints": source_hints,
        "documentation": evidence_files,
    }


def make_evidence(
    inventory_path: Path,
    apt_path: Path,
    scratch_root: Path,
) -> dict[str, Any]:
    inventory = read_json(inventory_path)
    apt = read_json(apt_path)
    selected = select_package_records(inventory, apt)
    scratch_root.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="carbide-source-evidence-") as temp:
        temp_root = Path(temp)
        for source_name in sorted(selected):
            rows = []
            source_dir = scratch_root / source_name
            source_dir.mkdir(parents=True, exist_ok=True)
            for record in selected[source_name]:
                rows.append(inspect_package(record, source_dir, temp_root))
            result[source_name] = rows

    return {
        "schema_version": 1,
        "purpose": (
            "Inspect source-provenance documentation embedded in selected Proxmox "
            "packages; package binaries are hash-verified but never installed or used "
            "as source build inputs."
        ),
        "evidence": {
            "release_date": inventory.get("release_date"),
            "inrelease_sha256": inventory.get("inrelease_sha256"),
            "packages_gzip_sha256": inventory.get("packages_gzip_sha256"),
            "source_map_sha256": apt.get("source_map_sha256"),
            "apt_resolver": "APT",
            "apt_simulation_only": True,
        },
        "policy": {
            "install_or_use_prebuilt_proxmox_binaries": False,
            "use_prebuilt_binary_docs_only_as_provenance_evidence": True,
        },
        "sources": result,
        "summary": {
            "source_count": len(result),
            "binary_count": sum(len(rows) for rows in result.values()),
            "source_files_found": sum(
                row["source_hint_status"] == "found"
                for rows in result.values() for row in rows
            ),
            "binary_packages_with_no_SOURCE_file": sum(
                row["source_hint_status"] == "no-SOURCE-file"
                for rows in result.values() for row in rows
            ),
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signed-inventory", required=True, type=Path)
    parser.add_argument("--apt-resolution", required=True, type=Path)
    parser.add_argument("--scratch-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        evidence = make_evidence(
            args.signed_inventory, args.apt_resolution, args.scratch_root
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(args.output)
    except (EvidenceError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    summary = evidence["summary"]
    print(f"Unresolved source packages inspected: {summary['source_count']}")
    print(f"Authenticated binary packages inspected: {summary['binary_count']}")
    print(f"Packages containing SOURCE metadata: {summary['source_files_found']}")
    print(f"Packages without SOURCE metadata: {summary['binary_packages_with_no_SOURCE_file']}")
    for source, rows in evidence["sources"].items():
        hints = [
            f"{item['package']}:{item['version']}={item['source_hint_status']}"
            for item in rows
        ]
        print(f"{source}: " + ", ".join(hints))
    print(f"Evidence: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
