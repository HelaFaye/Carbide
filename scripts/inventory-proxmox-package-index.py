#!/usr/bin/env python3
"""Verify and inventory the public Proxmox VE Trixie ARM64 binary package index."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen

DEFAULT_INRELEASE_URL = "https://download.proxmox.com/debian/pve/dists/trixie/InRelease"
DEFAULT_COMPONENT = "pve-no-subscription"
DEFAULT_ARCHITECTURE = "arm64"
DEFAULT_SEED_PACKAGES = ("pve-manager", "pve-container", "qemu-server")
USER_AGENT = "Carbide-Proxmox-Source-Inventory/1.0"
REPO_ROOT = Path(__file__).resolve().parents[1]


class InventoryError(RuntimeError):
    pass


def parse_deb822(text: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    current: dict[str, str] = {}
    last_key: str | None = None

    def flush() -> None:
        nonlocal current, last_key
        if current:
            records.append(current)
        current = {}
        last_key = None

    for line in text.splitlines():
        if not line.strip():
            flush()
        elif line[0] in " \t":
            if last_key is None:
                raise InventoryError("continuation without a preceding field")
            current[last_key] += "\n" + line[1:]
        else:
            if ":" not in line:
                raise InventoryError(f"malformed control line: {line!r}")
            key, value = line.split(":", 1)
            if not key or key in current:
                raise InventoryError(f"empty or duplicate control field: {key!r}")
            current[key] = value.lstrip()
            last_key = key
    flush()
    return records


def extract_inrelease_payload(text: str) -> str:
    if not text.startswith("-----BEGIN PGP SIGNED MESSAGE-----\n"):
        raise InventoryError("InRelease is not OpenPGP clear-signed")
    header_end = text.find("\n\n")
    signature_start = text.find("\n-----BEGIN PGP SIGNATURE-----")
    if header_end < 0 or signature_start < 0 or signature_start <= header_end:
        raise InventoryError("malformed clear-signed InRelease")
    payload = text[header_end + 2:signature_start]
    return "\n".join(line[2:] if line.startswith("- ") else line
                     for line in payload.splitlines()) + "\n"


def parse_sha256_entries(release: dict[str, str]) -> dict[str, tuple[str, int]]:
    entries: dict[str, tuple[str, int]] = {}
    for line in release.get("SHA256", "").splitlines():
        match = re.fullmatch(r"\s*([0-9a-fA-F]{64})\s+(\d+)\s+(\S+)\s*", line)
        if not match:
            continue
        digest, size, path = match.groups()
        if path.startswith("/") or ".." in Path(path).parts:
            raise InventoryError(f"unsafe Release index path: {path!r}")
        entries[path] = (digest.lower(), int(size))
    if not entries:
        raise InventoryError("Release metadata contains no SHA256 index entries")
    return entries


def source_identity(package: dict[str, str]) -> tuple[str, str]:
    if package.get("Source-Package") and package.get("Source-Version"):
        return package["Source-Package"], package["Source-Version"]
    field = package.get("Source", "").strip()
    if not field:
        return package["Package"], package["Version"]
    match = re.fullmatch(r"([^\s()]+)(?:\s+\(([^()]+)\))?", field)
    if not match:
        raise InventoryError(f"unrecognized Source field for {package.get('Package')}: {field!r}")
    name, version = match.groups()
    return name, version or package["Version"]


def load_source_repository_map(path: Path) -> tuple[dict[str, dict[str, str]], str]:
    """Load and validate the checked-in Debian Source -> upstream Git map."""
    try:
        raw = path.read_bytes()
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise InventoryError(f"cannot read source repository map {path}: {exc}") from exc
    if (not isinstance(payload, dict)
            or type(payload.get("schema_version")) is not int
            or payload.get("schema_version") != 1):
        raise InventoryError("source repository map must use schema_version 1")
    mappings = payload.get("mappings")
    if not isinstance(mappings, dict):
        raise InventoryError("source repository map has no mappings object")

    validated: dict[str, dict[str, str]] = {}
    for source_name, mapping in mappings.items():
        if not isinstance(source_name, str) or not source_name:
            raise InventoryError("source map contains an empty Debian source name")
        if not isinstance(mapping, dict):
            raise InventoryError(f"source map entry {source_name!r} is not an object")
        repository = mapping.get("repository")
        url = mapping.get("url")
        status = mapping.get("mapping_status")
        if not all(isinstance(value, str) and value.strip()
                   for value in (repository, url, status)):
            raise InventoryError(
                f"source map entry {source_name!r} requires repository, url and mapping_status"
            )
        if not url.startswith("https://"):
            raise InventoryError(f"source map URL for {source_name!r} is not HTTPS")
        if not (url.startswith("https://github.com/proxmox/")
                or url.startswith("https://git.proxmox.com/")):
            raise InventoryError(f"source map URL for {source_name!r} is outside Proxmox origins")
        subdirectory = mapping.get("subdirectory")
        if subdirectory is not None:
            if (not isinstance(subdirectory, str) or not subdirectory
                    or Path(subdirectory).is_absolute()
                    or ".." in Path(subdirectory).parts):
                raise InventoryError(f"unsafe subdirectory for {source_name!r}")
        for hash_field in (
                "upstream_discovery_commit", "debian_control_blob",
                "debian_changelog_blob", "cargo_manifest_blob",
                "version_changelog_commit",
        ):
            digest = mapping.get(hash_field)
            if digest is not None and (
                    not isinstance(digest, str)
                    or not re.fullmatch(r"[0-9a-f]{40}", digest)):
                raise InventoryError(
                    f"invalid {hash_field} for source map entry {source_name!r}"
                )
        version = mapping.get("index_max_source_version")
        version_commit = mapping.get("version_changelog_commit")
        version_path = mapping.get("version_changelog_path")
        version_line = mapping.get("version_changelog_line")
        version_fields = (version, version_commit, version_path, version_line)
        if any(value is not None for value in version_fields):
            if not all(isinstance(value, str) and value.strip()
                       for value in version_fields):
                raise InventoryError(
                    f"incomplete source-version reconciliation for {source_name!r}"
                )
            if not re.fullmatch(r"[0-9A-Za-z.+:~-]+", version):
                raise InventoryError(
                    f"invalid signed-index source version for {source_name!r}"
                )
            if (Path(version_path).is_absolute()
                    or ".." in Path(version_path).parts
                    or not (version_path.endswith("debian/changelog")\n                            or version_path.endswith("changelog.Debian"))):
                raise InventoryError(
                    f"unsafe version changelog path for {source_name!r}"
                )
            expected_line_prefix = f"{source_name} ({version}) "
            if not version_line.startswith(expected_line_prefix):
                raise InventoryError(
                    f"version changelog line does not match source/version for {source_name!r}"
                )
        validated[source_name] = {
            str(key): str(value)
            for key, value in mapping.items()
            if isinstance(value, (str, int, float, bool))
        }
    return validated, hashlib.sha256(raw).hexdigest()


def attach_source_repository_mappings(
    index: dict[str, object],
    mappings: dict[str, dict[str, str]],
) -> dict[str, object]:
    """Annotate source stanzas and binary records without mutating input data."""
    result = dict(index)

    def annotate_binary(
        binary: dict[str, str],
        mapping: dict[str, str] | None,
    ) -> dict[str, str]:
        item = dict(binary)
        item["Vcs-Repository"] = mapping.get("repository", "") if mapping else ""
        item["Vcs-URL"] = mapping.get("url", "") if mapping else ""
        item["Vcs-Subdirectory"] = mapping.get("subdirectory", "") if mapping else ""
        item["Vcs-Mapping-Status"] = (
            mapping.get("mapping_status", "unmapped") if mapping else "unmapped"
        )
        return item

    enriched = []
    for source in index["source_packages"]:
        item = dict(source)
        mapping = mappings.get(item["source_package"])
        item["vcs_mapping"] = dict(mapping) if mapping else {
            "mapping_status": "unmapped",
        }
        item["binaries"] = [
            annotate_binary(binary, mapping)
            for binary in source["binaries"]
        ]
        enriched.append(item)
    result["source_packages"] = enriched
    if "binary_packages" in index:
        result["binary_packages"] = [
            annotate_binary(
                binary,
                mappings.get(binary.get("Source-Package", "")),
            )
            for binary in index["binary_packages"]
        ]
    return result


def split_debian_relationships(value: str, separator: str) -> list[str]:
    """Split a Debian relationship field outside version/arch/profile groups."""
    if separator not in {",", "|"}:
        raise InventoryError(f"unsupported Debian relationship separator: {separator!r}")
    pairs = {"(": ")", "[": "]", "<": ">"}
    closing = {value: key for key, value in pairs.items()}
    stack: list[str] = []
    parts: list[str] = []
    start = 0
    for index, char in enumerate(value):
        if char in {"(", "["}:
            stack.append(pairs[char])
        elif char == "<" and (not stack or stack[-1] != ")"):
            stack.append(">")
        elif char in closing:
            if stack and stack[-1] == char:
                stack.pop()
            elif char == ">" and stack and stack[-1] == ")":
                # Comparison operator inside a version constraint.
                continue
            else:
                raise InventoryError("unbalanced Debian dependency relationship")
        elif char == separator and not stack:
            part = value[start:index].strip()
            if not part:
                raise InventoryError("empty item in Debian dependency relationship")
            parts.append(part)
            start = index + 1
    if stack:
        raise InventoryError("unterminated group in Debian dependency relationship")
    tail = value[start:].strip()
    if tail:
        parts.append(tail)
    elif value.strip():
        raise InventoryError("trailing separator in Debian dependency relationship")
    return parts


def parse_dependency_field(value: str) -> list[list[dict[str, str | None]]]:
    """Parse Depends/Pre-Depends into clauses and alternatives.

    Version constraints, architecture restrictions and build profiles are
    retained as source text. They are deliberately not evaluated here.
    """
    if not value.strip():
        return []
    clauses: list[list[dict[str, str | None]]] = []
    pattern = re.compile(
        r"^([a-z0-9][a-z0-9+.-]*)(?::([a-z0-9][a-z0-9-]*))?(?=\s|$|\(|\[|<)"
    )
    for clause_text in split_debian_relationships(value, ","):
        alternatives: list[dict[str, str | None]] = []
        for alternative_text in split_debian_relationships(clause_text, "|"):
            match = pattern.match(alternative_text)
            if not match:
                raise InventoryError(
                    f"invalid Debian dependency alternative: {alternative_text!r}"
                )
            package_name, architecture_qualifier = match.groups()
            remainder = alternative_text[match.end():].strip()
            version_match = re.search(r"\(([^()]*)\)", remainder)
            architecture_match = re.search(r"\[([^\]]*)\]", remainder)
            profiles = re.findall(r"<([^<>]*)>", remainder)
            alternatives.append({
                "package": package_name,
                "architecture_qualifier": architecture_qualifier,
                "version_constraint": version_match.group(1).strip() if version_match else None,
                "architecture_restrictions": architecture_match.group(1).strip() if architecture_match else None,
                "build_profiles": " ".join(profiles) if profiles else None,
                "qualifiers": remainder or None,
            })
        clauses.append(alternatives)
    return clauses


def binary_identity(package: dict[str, str]) -> str:
    return "|".join((package["Package"], package["Version"], package["Architecture"]))


def build_dependency_closure(
    binary_packages: list[dict[str, str]],
    seed_packages: tuple[str, ...] | list[str] = DEFAULT_SEED_PACKAGES,
) -> dict[str, object]:
    """Build a conservative closure over binary packages in this one component.

    Every alternative that is present in the component is expanded. This is an
    over-approximation, not an APT solver: version constraints, architecture
    restrictions, Multi-Arch rules, build profiles and provider versions are
    retained but not evaluated.
    """
    by_name: dict[str, list[dict[str, str]]] = {}
    by_provider: dict[str, list[dict[str, str]]] = {}
    for package in binary_packages:
        by_name.setdefault(package["Package"], []).append(package)
    for package in binary_packages:
        for clause in parse_dependency_field(package.get("Provides", "")):
            for provided in clause:
                by_provider.setdefault(provided["package"], []).append(package)

    nodes: dict[str, dict[str, object]] = {}
    pending: list[dict[str, str]] = []
    missing_seeds: list[str] = []
    for name in seed_packages:
        matches = by_name.get(name, [])
        if not matches:
            missing_seeds.append(name)
        else:
            pending.extend(matches)

    while pending:
        package = pending.pop()
        identity = binary_identity(package)
        if identity in nodes:
            continue
        source_name, source_version = source_identity(package)
        dependencies: list[dict[str, object]] = []
        for field in ("Pre-Depends", "Depends"):
            clauses = parse_dependency_field(package.get(field, ""))
            for alternatives in clauses:
                candidates: list[dict[str, str]] = []
                candidate_ids: set[str] = set()
                for alternative in alternatives:
                    name = alternative["package"]
                    matches = list(by_name.get(name, []))
                    matches.extend(by_provider.get(name, []))
                    for match in matches:
                        candidate_id = binary_identity(match)
                        if candidate_id in candidate_ids:
                            continue
                        candidate_ids.add(candidate_id)
                        via_provider = match["Package"] != name
                        candidates.append({
                            "package": match["Package"],
                            "version": match["Version"],
                            "architecture": match["Architecture"],
                            "provided_virtual_package": name if via_provider else "",
                        })
                        pending.append(match)
                dependencies.append({
                    "field": field,
                    "alternatives": alternatives,
                    "available_in_component": candidates,
                    "has_candidate_in_component": bool(candidates),
                })
        nodes[identity] = {
            "package": package["Package"],
            "version": package["Version"],
            "architecture": package["Architecture"],
            "source_package": source_name,
            "source_version": source_version,
            "vcs_mapping": {
                "repository": package.get("Vcs-Repository", ""),
                "url": package.get("Vcs-URL", ""),
                "subdirectory": package.get("Vcs-Subdirectory", ""),
                "mapping_status": package.get("Vcs-Mapping-Status", "unmapped"),
            },
            "dependencies": dependencies,
        }

    ordered_nodes = [nodes[key] for key in sorted(nodes)]
    unresolved = []
    for node in ordered_nodes:
        for dependency in node["dependencies"]:
            if not dependency["has_candidate_in_component"]:
                unresolved.append({
                    "from_package": node["package"],
                    "from_version": node["version"],
                    "field": dependency["field"],
                    "alternatives": dependency["alternatives"],
                    "status": "not-present-in-this-component",
                })

    return {
        "seed_packages": list(seed_packages),
        "missing_seed_packages": missing_seeds,
        "package_count": len(ordered_nodes),
        "unresolved_clause_count": len(unresolved),
        "packages": ordered_nodes,
        "unresolved_clauses": unresolved,
        "resolution_method": "conservative expansion of every available alternative in this component",
        "not_an_apt_solver": True,
        "version_constraints_evaluated": False,
        "architecture_restrictions_evaluated": False,
        "multi_arch_rules_evaluated": False,
        "versioned_provides_evaluated": False,
        "build_profiles_evaluated": False,
    }


def parse_packages_index(
    raw_gzip: bytes,
    architecture: str,
    source_mappings: dict[str, dict[str, str]] | None = None,
) -> dict[str, object]:
    try:
        decoded = gzip.decompress(raw_gzip).decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InventoryError(f"cannot decode Packages.gz: {exc}") from exc
    records = parse_deb822(decoded)
    if not records:
        raise InventoryError("Packages index is empty")

    groups: dict[tuple[str, str], list[dict[str, str]]] = {}
    seen: set[tuple[str, str, str]] = set()
    for package in records:
        for key in ("Package", "Version", "Architecture"):
            if not package.get(key):
                raise InventoryError(f"binary stanza missing {key}")
        arch = package["Architecture"]
        if arch not in {architecture, "all"}:
            raise InventoryError(f"unexpected package architecture {arch!r}")
        identity = (package["Package"], package["Version"], arch)
        if identity in seen:
            raise InventoryError(f"duplicate binary package record: {identity}")
        seen.add(identity)
        source_name, source_version = source_identity(package)
        compact = {
            field: package[field]
            for field in (
                "Package", "Version", "Architecture", "Depends", "Pre-Depends",
                "Provides", "Filename", "Size", "SHA256",
            )
            if field in package
        }
        compact["Source-Package"] = source_name
        compact["Source-Version"] = source_version
        groups.setdefault((source_name, source_version), []).append(compact)

    sources = []
    for (name, version), binaries in sorted(groups.items()):
        binaries.sort(key=lambda item: (item["Package"], item["Architecture"], item["Version"]))
        sources.append({
            "source_package": name,
            "source_version": version,
            "binary_count": len(binaries),
            "binaries": binaries,
        })
    result = {
        "binary_package_count": len(records),
        "source_package_version_count": len(sources),
        "source_packages": sources,
        "architecture": architecture,
        "binary_packages": [
            package
            for source in sources
            for package in source["binaries"]
        ],
    }
    return attach_source_repository_mappings(result, source_mappings or {})


def verify_inrelease(path: Path, keyring: Path) -> None:
    if not keyring.is_file():
        raise InventoryError(f"Proxmox keyring not found: {keyring}")
    if shutil.which("gpgv") is None:
        raise InventoryError("gpgv is required")
    result = subprocess.run(
        ["gpgv", "--keyring", str(keyring), str(path)],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        raise InventoryError("InRelease signature verification failed: " +
                             (result.stderr.strip() or result.stdout.strip()))


def fetch_https(url: str) -> bytes:
    if not url.startswith("https://"):
        raise InventoryError(f"refusing non-HTTPS URL: {url}")
    request = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=60) as response:
            if response.status != 200:
                raise InventoryError(f"HTTP {response.status}: {url}")
            if not response.geturl().startswith("https://"):
                raise InventoryError(f"metadata request was redirected away from HTTPS: {url}")
            return response.read()
    except (URLError, TimeoutError, OSError) as exc:
        raise InventoryError(f"fetch failed for {url}: {exc}") from exc


def render_markdown(report: dict[str, object]) -> str:
    lines = [
        "# Proxmox VE Trixie ARM64 binary/source-package inventory",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Repository: {report['repository']}",
        f"- Suite/codename/component: {report['suite']} / {report.get('codename', report['suite'])} / {report['component']}",
        f"- Architecture: {report['architecture']} (including all)",
        f"- Signature verified: {report['signature_verified']}",
        f"- InRelease SHA-256: {report['inrelease_sha256']}",
        f"- Packages.gz SHA-256: {report['packages_gzip_sha256']}",
        f"- Source map: {report['source_repository_map']}",
        f"- Source map SHA-256: {report['source_repository_map_sha256']}",
        f"- Binary records: {report['binary_package_count']}",
        f"- Source package/version pairs: {report['source_package_version_count']}",
        f"- Seeded dependency-closure packages: {report['dependency_closure']['package_count']}",
        f"- Dependency clauses outside this component: {report['dependency_closure']['unresolved_clause_count']}",
        f"- Dependency closure is an APT solver result: {not report['dependency_closure']['not_an_apt_solver']}",
        "",
        "This inventory is derived from the signed binary Packages index. It does",
        "not include source archives or an approved source-code pin. Candidate",
        "Git URLs are attached from the checked-in source map; each Source package",
        "version must still be matched to an exact upstream tag and commit.",
        "",
        "The dependency closure conservatively expands every available alternative",
        "inside this component. It does not evaluate version constraints, architecture",
        "restrictions, Multi-Arch, versioned Provides or build profiles; unresolved",
        "clauses may be satisfied by Debian base repositories or other Proxmox",
        "components. It is not an APT solver or a closed build dependency graph.",
        "",
        "| Debian source package | Source version | Candidate Git source | Binary packages |",
        "| --- | --- | --- | --- |",
    ]
    for source in report["source_packages"]:
        binaries = ", ".join(
            f"{item['Package']} ({item['Version']}; {item['Architecture']})"
            for item in source["binaries"]
        )
        mapping = source.get("vcs_mapping", {"mapping_status": "unmapped"})
        if mapping.get("url"):
            git_source = f"[{mapping['repository']}]({mapping['url']})"
            if mapping.get("subdirectory"):
                git_source += f" / `{mapping['subdirectory']}`"
            git_source += f" — {mapping.get('mapping_status', 'status not recorded')}"
        else:
            git_source = "UNMAPPED"
        lines.append(
            f"| `{source['source_package']}` | `{source['source_version']}` | "
            f"{git_source} | {binaries} |"
        )
    closure = report["dependency_closure"]
    lines.extend([
        "",
        "## Conservative dependency closure",
        "",
        "Seed packages: " + ", ".join(f"`{name}`" for name in closure["seed_packages"]),
        "",
        "Every alternative available in this component is expanded. The JSON",
        "report records clause-level edges and packages outside this component.",
        "This is not an APT solver: version constraints, architecture restrictions,",
        "Multi-Arch, versioned Provides and build profiles are not evaluated.",
        "",
        "| Binary package | Version | Architecture | Debian source | Candidate Git source |",
        "| --- | --- | --- | --- | --- |",
    ])
    for package in closure["packages"]:
        mapping = package.get("vcs_mapping", {})
        if mapping.get("url"):
            source_url = f"[{mapping['repository']}]({mapping['url']})"
            if mapping.get("subdirectory"):
                source_url += f" / `{mapping['subdirectory']}`"
            source_url += f" — {mapping.get('mapping_status', 'status not recorded')}"
        else:
            source_url = "UNMAPPED"
        lines.append(
            f"| `{package['package']}` | `{package['version']}` | "
            f"{package['architecture']} | `{package['source_package']} "
            f"({package['source_version']})` | {source_url} |"
        )
    if closure["missing_seed_packages"]:
        lines.extend([
            "",
            "Missing seed packages in this component: "
            + ", ".join(f"`{name}`" for name in closure["missing_seed_packages"]),
        ])
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def validate_release_codename(release: dict[str, str], expected_codename: str) -> None:
    """Validate the distribution codename independently of its moving suite alias."""
    codename = release.get("Codename")
    suite = release.get("Suite")
    if codename != expected_codename:
        raise InventoryError(
            f"expected Release Codename {expected_codename!r}, received {codename!r}"
        )
    if suite and suite not in {expected_codename, "stable"}:
        raise InventoryError(
            f"unexpected Release Suite {suite!r} for {expected_codename!r}"
        )


def build_inventory(*, keyring: Path, output_dir: Path,
                    source_map_path: Path = REPO_ROOT / "config/proxmox-source-repository-map.json",
                    inrelease_url: str = DEFAULT_INRELEASE_URL,
                    component: str = DEFAULT_COMPONENT,
                    architecture: str = DEFAULT_ARCHITECTURE,
                    seed_packages: tuple[str, ...] = DEFAULT_SEED_PACKAGES) -> dict[str, object]:
    base_url = inrelease_url.rsplit("/", 1)[0]
    source_mappings, source_map_sha256 = load_source_repository_map(source_map_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    inrelease_bytes = fetch_https(inrelease_url)
    inrelease_path = output_dir / "InRelease"
    verification_path = output_dir / ".InRelease.verify.tmp"
    write_atomic(verification_path, inrelease_bytes)
    try:
        verify_inrelease(verification_path, keyring)
    finally:
        verification_path.unlink(missing_ok=True)
    write_atomic(inrelease_path, inrelease_bytes)

    try:
        signed_text = inrelease_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InventoryError("InRelease is not UTF-8") from exc
    release_records = parse_deb822(extract_inrelease_payload(signed_text))
    if len(release_records) != 1:
        raise InventoryError("InRelease must contain exactly one Release stanza")
    release = release_records[0]
    suite = release.get("Suite")
    codename = release.get("Codename")
    validate_release_codename(release, "trixie")
    if component not in release.get("Components", "").split():
        raise InventoryError(f"component missing from Release: {component}")
    if architecture not in release.get("Architectures", "").split():
        raise InventoryError(f"architecture missing from Release: {architecture}")

    relative_index = f"{component}/binary-{architecture}/Packages.gz"
    entries = parse_sha256_entries(release)
    if relative_index not in entries:
        raise InventoryError(f"signed Release does not list {relative_index}")
    expected_hash, expected_size = entries[relative_index]
    packages_bytes = fetch_https(f"{base_url}/{relative_index}")
    actual_hash = hashlib.sha256(packages_bytes).hexdigest()
    if len(packages_bytes) != expected_size or actual_hash != expected_hash:
        raise InventoryError("Packages.gz size or SHA256 does not match signed Release")

    index = parse_packages_index(packages_bytes, architecture, source_mappings)
    index["dependency_closure"] = build_dependency_closure(
        index["binary_packages"], seed_packages
    )
    report: dict[str, object] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": base_url,
        "suite": suite or codename,
        "codename": codename,
        "component": component,
        "architecture": architecture,
        "release_date": release.get("Date"),
        "origin": release.get("Origin"),
        "label": release.get("Label"),
        "inrelease_url": inrelease_url,
        "inrelease_sha256": hashlib.sha256(inrelease_bytes).hexdigest(),
        "packages_index_path": relative_index,
        "packages_gzip_sha256": actual_hash,
        "packages_gzip_size": len(packages_bytes),
        "signature_verified": True,
        "source_repository_map": source_map_path.name,
        "source_repository_map_sha256": source_map_sha256,
        "dependency_seed_packages": list(seed_packages),
        **index,
    }
    write_atomic(output_dir / "Packages.gz", packages_bytes)
    write_atomic(
        output_dir / "proxmox-pve-trixie-arm64-package-source-inventory.json",
        (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    write_atomic(
        output_dir / "proxmox-pve-trixie-arm64-package-source-inventory.md",
        render_markdown(report).encode("utf-8"),
    )
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keyring", type=Path,
        default=Path("/usr/share/keyrings/proxmox-archive-keyring.gpg"),
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--source-map", type=Path,
        default=REPO_ROOT / "config/proxmox-source-repository-map.json",
        help="Debian Source package to candidate upstream Git repository map",
    )
    parser.add_argument("--inrelease-url", default=DEFAULT_INRELEASE_URL)
    parser.add_argument("--component", default=DEFAULT_COMPONENT)
    parser.add_argument("--architecture", default=DEFAULT_ARCHITECTURE)
    parser.add_argument(
        "--seed-package", action="append", dest="seed_packages",
        help="binary package root for the conservative dependency closure "
             "(repeatable; defaults to pve-manager, pve-container, qemu-server)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = args.output_dir.expanduser().resolve()
    if output_dir == REPO_ROOT or REPO_ROOT in output_dir.parents:
        print("ERROR: package index output must be outside the Carbide checkout", file=sys.stderr)
        return 2
    try:
        report = build_inventory(
            keyring=args.keyring.expanduser().resolve(),
            output_dir=output_dir,
            source_map_path=args.source_map.expanduser().resolve(),
            inrelease_url=args.inrelease_url,
            component=args.component,
            architecture=args.architecture,
            seed_packages=tuple(args.seed_packages or DEFAULT_SEED_PACKAGES),
        )
    except (InventoryError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        f"Verified {report['binary_package_count']} binary records from "
        f"{report['source_package_version_count']} source package/version pairs"
    )
    print(f"InRelease SHA-256: {report['inrelease_sha256']}")
    print(f"Packages.gz SHA-256: {report['packages_gzip_sha256']}")
    print(f"Inventory: {output_dir / 'proxmox-pve-trixie-arm64-package-source-inventory.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
