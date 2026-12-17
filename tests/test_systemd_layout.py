#!/usr/bin/env python3
"""Verify Carbide service identities and filesystem policy using systemd tools."""
from __future__ import annotations

import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSUSERS = ROOT / "server/systemd/sysusers.d/carbide.conf"
TMPFILES = ROOT / "server/systemd/tmpfiles.d/carbide.conf"
ENGINE_UNIT = ROOT / "server/systemd/carbide-engine.service"
GATEWAY_UNIT = ROOT / "server/systemd/carbide-gateway.service"
STUDIO_UNIT = ROOT / "server/systemd/carbide-studio.service"


def run(*args: str) -> None:
    subprocess.run(args, check=True, text=True)


def read_accounts(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    passwd: dict[str, list[str]] = {}
    for line in (root / "etc/passwd").read_text(encoding="utf-8").splitlines():
        fields = line.split(":")
        if len(fields) >= 7:
            passwd[fields[0]] = fields
    groups: dict[str, list[str]] = {}
    for line in (root / "etc/group").read_text(encoding="utf-8").splitlines():
        fields = line.split(":")
        if len(fields) >= 4:
            groups[fields[0]] = fields
    return passwd, groups


def main() -> None:
    for tool in ("systemd-sysusers", "systemd-tmpfiles"):
        if shutil.which(tool) is None:
            raise SystemExit(f"required systemd tool is missing: {tool}")
    for path in (SYSUSERS, TMPFILES, ENGINE_UNIT, GATEWAY_UNIT, STUDIO_UNIT):
        if not path.is_file():
            raise SystemExit(f"required Carbide packaging file is missing: {path}")

    engine = ENGINE_UNIT.read_text(encoding="utf-8")
    gateway = GATEWAY_UNIT.read_text(encoding="utf-8")
    studio = STUDIO_UNIT.read_text(encoding="utf-8")
    if "StateDirectoryMode=0700" not in engine:
        raise SystemExit("engine cache must be private (StateDirectoryMode=0700)")
    if "RuntimeDirectoryMode=0750" not in engine or "RuntimeDirectoryPreserve=no" not in engine:
        raise SystemExit("engine socket directory must be private and removed on stop")
    if "SupplementaryGroups=render video carbide-models" not in engine:
        raise SystemExit("engine must receive explicit GPU and model-read groups")
    engine_runtime_requirements = (
        "EnvironmentFile=-/etc/mi50-rocm.env",
        "Environment=HSA_USERPTR_FOR_PAGED_MEM=0",
        "Environment=HIP_VISIBLE_DEVICES=0",
        "Environment=ROCR_VISIBLE_DEVICES=0",
        "DevicePolicy=closed",
        "DeviceAllow=/dev/kfd rw",
        "DeviceAllow=/dev/dri/renderD* rw",
    )
    for requirement in engine_runtime_requirements:
        if requirement not in engine:
            raise SystemExit(f"engine is missing its MI50 runtime contract: {requirement}")
    if "PrivateDevices=yes" in engine:
        raise SystemExit("engine must not hide the host KFD/DRM device nodes")
    if "Group=carbide-api" not in gateway or "PrivateDevices=yes" not in gateway:
        raise SystemExit("gateway must use the API socket group and private device namespace")
    if "StateDirectoryMode=0700" not in studio or "PrivateDevices=yes" not in studio:
        raise SystemExit("Studio state must be private and Studio must not receive devices")
    if "LoadCredential=studio-token:/etc/carbide/studio-token" not in studio:
        raise SystemExit("Studio must load its separate token using systemd credentials")
    if "IPAddressDeny=any" not in studio or "IPAddressAllow=localhost" not in studio:
        raise SystemExit("Studio must retain its loopback-only network restriction")

    with tempfile.TemporaryDirectory(prefix="carbide-systemd-root-") as tmp:
        root = Path(tmp)
        for path in (
            root / "etc",
            root / "usr/lib/sysusers.d",
            root / "usr/lib/tmpfiles.d",
            root / "var/lib",
        ):
            path.mkdir(parents=True, exist_ok=True)

        # Minimal target-rootfs account database. The real parsers operate on
        # this tree only and cannot modify the runner's /etc or system accounts.
        (root / "etc/passwd").write_text(
            "root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8"
        )
        (root / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
        shutil.copy2(SYSUSERS, root / "usr/lib/sysusers.d/carbide.conf")
        shutil.copy2(TMPFILES, root / "usr/lib/tmpfiles.d/carbide.conf")

        run("systemd-sysusers", f"--root={root}")
        run("systemd-tmpfiles", "--create", f"--root={root}")

        passwd, groups = read_accounts(root)
        for group in ("carbide-api", "carbide-models", "carbide-studio"):
            if group not in groups:
                raise SystemExit(f"systemd-sysusers did not create {group}")

        for user, primary_group in (
            ("carbide-engine", "carbide-api"),
            ("carbide-gateway", "carbide-api"),
            ("carbide-studio", "carbide-studio"),
        ):
            if user not in passwd:
                raise SystemExit(f"systemd-sysusers did not create {user}")
            if passwd[user][6] != "/usr/sbin/nologin":
                raise SystemExit(f"{user} is not configured with nologin")
            primary_gid = int(groups[primary_group][2])
            if int(passwd[user][3]) != primary_gid:
                raise SystemExit(f"{user} does not use primary group {primary_group}")

        model_members = set(filter(None, groups["carbide-models"][3].split(",")))
        if "carbide-engine" not in model_members:
            raise SystemExit("engine is not in carbide-models")
        if {"carbide-gateway", "carbide-studio"} & model_members:
            raise SystemExit("gateway and Studio must not be in carbide-models")

        group_ids = {name: int(fields[2]) for name, fields in groups.items()}
        expected = (
            (root / "etc/carbide", 0o700, "root"),
            (root / "var/lib/carbide", 0o755, "root"),
            (root / "var/lib/carbide/models", 0o750, "carbide-models"),
        )
        for path, mode, group_name in expected:
            info = path.stat()
            if not stat.S_ISDIR(info.st_mode):
                raise SystemExit(f"{path} is not a directory")
            if stat.S_IMODE(info.st_mode) != mode:
                raise SystemExit(
                    f"{path} mode is {stat.S_IMODE(info.st_mode):04o}, expected {mode:04o}"
                )
            expected_gid = 0 if group_name == "root" else group_ids[group_name]
            if info.st_uid != 0 or info.st_gid != expected_gid:
                raise SystemExit(
                    f"{path} owner/group is {info.st_uid}:{info.st_gid}, expected 0:{expected_gid}"
                )

        if any((root / "etc/carbide").iterdir()):
            raise SystemExit("tmpfiles must not create or embed service credentials")

    print("PASS: systemd-sysusers creates non-login engine, gateway and Studio identities")
    print("PASS: the model-read group contains only the engine")
    print("PASS: systemd-tmpfiles creates root-only credential and protected model directories")
    print("PASS: engine cache/socket lifecycle and private Studio state are configured")


if __name__ == "__main__":
    main()
