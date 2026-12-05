#!/usr/bin/env python3
"""Offline tests for validating Proxmox binary SOURCE hints."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-proxmox-source-hints.py"
SPEC = importlib.util.spec_from_file_location("verify_proxmox_source_hints", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SourceHintTests(unittest.TestCase):
    def test_parses_canonical_git_service_url_and_full_commit(self):
        url, commit = MODULE.parse_source_hint(
            "git clone git://git.proxmox.com/git/example.git\n"
            "git checkout 0123456789abcdef0123456789abcdef01234567\n"
        )
        self.assertEqual(url, "git://git.proxmox.com/git/example.git")
        self.assertEqual(commit, "0123456789abcdef0123456789abcdef01234567")

    def test_rejects_multiple_urls_or_commits(self):
        with self.assertRaises(MODULE.VerificationError):
            MODULE.parse_source_hint(
                "git clone git://git.proxmox.com/git/a.git\n"
                "git clone git://git.proxmox.com/git/b.git\n"
                "git checkout " + "0" * 40 + "\n"
            )

    def test_rejects_non_proxmox_repository_urls(self):
        with self.assertRaises(MODULE.VerificationError):
            MODULE.parse_source_hint(
                "git clone https://evil.invalid/project.git\n"
                "git checkout " + "0" * 40 + "\n"
            )

    def test_git_protocol_has_https_transport_alternative(self):
        self.assertEqual(
            MODULE.canonical_https("git://git.proxmox.com/git/example.git"),
            "https://git.proxmox.com/git/example.git",
        )

    def test_source_changelog_version_is_checked(self):
        MODULE.validate_changelog_line(
            "some-source", "1.0",
            "some-source (1.0) trixie; urgency=medium",
        )
        with self.assertRaises(MODULE.VerificationError):
            MODULE.validate_changelog_line(
                "some-source", "1.0",
                "some-source (1.1) trixie; urgency=medium",
            )


if __name__ == "__main__":
    unittest.main()
