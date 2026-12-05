#!/usr/bin/env python3
"""Propose immutable Carbide submodule updates for new stable upstream releases.

The script advances only when the release commit is a descendant of the current
gitlink. It never follows default-branch heads or downgrades a newer pin.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ("platform/mi50-arm", "HelaFaye/mi50-arm"),
    ("workbench/omnicortex", "HelaFaye/OmniCortex"),
)


def git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if check and result.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed in {path}: {result.stderr.strip()}")
    return result


def github_json(url: str, token: str | None) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Carbide-source-release-pin-check",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"GitHub release lookup failed for {url}: {exc}") from exc


def latest_stable_release(releases: list[dict]) -> dict | None:
    candidates = [
        item for item in releases
        if isinstance(item, dict)
        and not item.get("draft", True)
        and not item.get("prerelease", True)
        and item.get("tag_name")
        and item.get("published_at")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item["published_at"])


def resolve_release_commit(repository: str, tag: str, token: str | None) -> str:
    encoded_tag = quote(tag, safe="")
    ref = github_json(
        f"https://api.github.com/repos/{repository}/git/ref/tags/{encoded_tag}", token
    )
    if not isinstance(ref, dict):
        raise RuntimeError(f"Unexpected tag reference response for {repository}@{tag}")
    obj = ref.get("object", {})
    for _ in range(6):
        if not isinstance(obj, dict):
            break
        if obj.get("type") == "commit" and isinstance(obj.get("sha"), str):
            return obj["sha"]
        if obj.get("type") != "tag" or not isinstance(obj.get("sha"), str):
            break
        tag_object = github_json(
            f"https://api.github.com/repos/{repository}/git/tags/{obj['sha']}", token
        )
        if not isinstance(tag_object, dict):
            break
        obj = tag_object.get("object", {})
    raise RuntimeError(f"Could not resolve {repository} release tag {tag} to a commit")


def ensure_full_history(path: Path) -> None:
    """Unshallow a submodule before using ancestry as an update-safety gate."""
    shallow = git(path, "rev-parse", "--is-shallow-repository").stdout.strip()
    if shallow == "true":
        git(path, "fetch", "--unshallow", "origin")


def is_ancestor(path: Path, older: str, newer: str) -> bool:
    result = git(path, "merge-base", "--is-ancestor", older, newer, check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.strip() or "git merge-base failed")
    return result.returncode == 0


def update_source(path_text: str, repository: str, token: str | None, apply: bool) -> str:
    path = ROOT / path_text
    if not path.is_dir():
        raise RuntimeError(f"Submodule checkout missing: {path_text}; initialize recursive submodules first")
    dirty = git(path, "status", "--porcelain").stdout.strip()
    if dirty:
        raise RuntimeError(f"Refusing to change dirty source checkout: {path_text}")

    current = git(path, "rev-parse", "HEAD").stdout.strip()
    releases = github_json(
        f"https://api.github.com/repos/{repository}/releases?per_page=50", token
    )
    if not isinstance(releases, list):
        raise RuntimeError(f"Unexpected releases response for {repository}")
    release = latest_stable_release(releases)
    if release is None:
        return f"- {repository}: no published stable release; keeping {current}"

    tag = str(release["tag_name"])
    release_commit = resolve_release_commit(repository, tag, token)
    # Checkout submodules can be shallow even when the superproject is full.
    # An incomplete graph must never be interpreted as a divergent release.
    ensure_full_history(path)
    git(path, "fetch", "--no-tags", "origin", f"refs/tags/{tag}")
    fetched_commit = git(path, "rev-parse", "FETCH_HEAD^{commit}").stdout.strip()
    if fetched_commit != release_commit:
        raise RuntimeError(
            f"GitHub API/git disagree on {repository}@{tag}: "
            f"{release_commit} != {fetched_commit}"
        )

    if release_commit == current or is_ancestor(path, release_commit, current):
        return f"- {repository}: latest stable release {tag} ({release_commit}) is already included in pin {current}"
    if not is_ancestor(path, current, release_commit):
        return (
            f"- {repository}: release {tag} ({release_commit}) diverges from current pin "
            f"{current}; **manual review required; no update made**"
        )

    if apply:
        git(path, "checkout", "--detach", release_commit)
        git(ROOT, "add", "--", path_text)
    return (
        f"- {repository}: {'updated' if apply else 'update available'} to "
        f"{tag} ({release_commit}); previous pin {current}"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true",
                        help="checkout eligible release commits in each submodule")
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    lines = []
    for path, repository in SOURCES:
        lines.append(update_source(path, repository, token, args.apply))

    changed = git(ROOT, "diff", "--cached", "--quiet", check=False).returncode != 0
    summary = "\n".join(lines)
    print(summary)
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as handle:
            handle.write("## Carbide source release pin check\n\n" + summary + "\n")
    output_file = os.environ.get("GITHUB_OUTPUT")
    if output_file:
        with open(output_file, "a", encoding="utf-8") as handle:
            handle.write(f"changed={'true' if changed else 'false'}\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
