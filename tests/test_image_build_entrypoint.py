#!/usr/bin/env python3
"""Exercise the Carbide image adapter against temporary Git submodules."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "image/build-platform-base.sh"
BUILDER_REL = Path("scripts/run-mi50-resolute-image-local.sh")


def run(args, *, cwd=None, env=None, check=True):
    result = subprocess.run(
        args, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if check and result.returncode:
        raise AssertionError(f"command failed: {args}\n{result.stdout}")
    return result


def init_repo(path: Path, *, include_builder=False):
    path.mkdir(parents=True)
    run(["git", "init", "-q", str(path)])
    run(["git", "-C", str(path), "config", "user.name", "Carbide test"])
    run(["git", "-C", str(path), "config", "user.email", "test@example.invalid"])
    (path / "README").write_text("fixture\n")
    if include_builder:
        builder = path / BUILDER_REL
        builder.parent.mkdir(parents=True)
        builder.write_text(
            '#!/usr/bin/env bash\n'
            'printf "%s\\n" "$@" > "$CARBIDE_TEST_ARGS"\n'
            'if [ -n "${CARBIDE_TEST_LAYER:-}" ]; then\n'
            '  env | grep "^MI50_DOWNSTREAM_" | sort > "$CARBIDE_TEST_LAYER"\n'
            'fi\n'
            'if [ -n "${CARBIDE_TEST_ENV:-}" ]; then\n'
            '  printf "%s\\n" "$MI50_PREFIX_LEGACY_SOURCE_LABEL" > "$CARBIDE_TEST_ENV"\n'
            'fi\n'
        )
        builder.chmod(0o755)
    run(["git", "-C", str(path), "add", "-A"])
    run(["git", "-C", str(path), "commit", "-qm", "fixture"])


def add_platform_submodule(root: Path, platform_source: Path) -> Path:
    run([
        "git", "-c", "protocol.file.allow=always", "-C", str(root),
        "submodule", "add", platform_source.as_uri(), "platform/mi50-arm",
    ])
    run(["git", "-C", str(root), "commit", "-qm", "add pinned platform submodule"])
    return root / "platform/mi50-arm"


def install_adapter(root: Path) -> Path:
    adapter = root / "image/build-platform-base.sh"
    adapter.parent.mkdir(parents=True, exist_ok=True)
    adapter.write_bytes(ADAPTER.read_bytes())
    return adapter


def add_omnicortex_layer(root: Path, temp: Path) -> str:
    """Give the fixture Carbide an OmniCortex gitlink, the hook and an origin."""
    oc = temp / "omnicortex-source"
    oc.mkdir()
    run(["git", "init", "-q", str(oc)])
    (oc / "requirements-core.txt").write_text("")
    run(["git", "-C", str(oc), "add", "-A"])
    run(["git", "-C", str(oc), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "oc"])
    oc_commit = run(["git", "-C", str(oc), "rev-parse", "HEAD"]).stdout.strip()
    run(["git", "-C", str(root), "update-index", "--add", "--cacheinfo", f"160000,{oc_commit},workbench/omnicortex"])
    run(["git", "-C", str(root), "config", "-f", ".gitmodules", "submodule.workbench/omnicortex.path",
         "workbench/omnicortex"])
    run(["git", "-C", str(root), "config", "-f", ".gitmodules", "submodule.workbench/omnicortex.url", oc.as_uri()])
    run(["git", "-C", str(root), "add", ".gitmodules"])
    (root / "workbench/omnicortex").mkdir(parents=True)   # as a checkout leaves an uninitialized submodule
    hook = root / "image/carbide-customize-image.sh"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/usr/bin/env bash\ntrue\n")
    run(["git", "-C", str(root), "add", "image/carbide-customize-image.sh"])
    run(["git", "-C", str(root), "commit", "-qm", "layer"])
    run(["git", "-C", str(root), "remote", "add", "origin", "https://github.com/HelaFaye/Carbide.git"])
    return oc_commit


class ImageEntrypointTests(unittest.TestCase):
    def test_image_modes_stage_the_omnicortex_layer_and_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            add_platform_submodule(root, platform_source)
            oc_commit = add_omnicortex_layer(root, temp)
            adapter = install_adapter(root)
            # Stage only the adapter: add -A would drop the gitlink, whose directory is absent.
            run(["git", "-C", str(root), "add", "image/build-platform-base.sh"])
            run(["git", "-C", str(root), "commit", "-qm", "adapter"])
            layer = temp / "layer.txt"
            env = os.environ.copy()
            env.update(CARBIDE_TEST_ARGS=str(temp / "args.txt"), CARBIDE_TEST_LAYER=str(layer),
                       OMNICORTEX_SOURCE_DIR=str(temp / "omnicortex-source"),
                       MI50_BUILDER_ROOT=str(temp / "builder"))
            run(["bash", str(adapter), "image", "--check-only"], cwd=root, env=env)
            got = dict(line.split("=", 1) for line in layer.read_text().splitlines())
            self.assertEqual(got["MI50_DOWNSTREAM_ID"], "carbide")
            self.assertEqual(got["MI50_DOWNSTREAM_REPOSITORY"], "https://github.com/HelaFaye/Carbide.git")
            self.assertEqual(got["MI50_DOWNSTREAM_HOOK_PATH"], "image/carbide-customize-image.sh")
            self.assertEqual(got["MI50_DOWNSTREAM_PAYLOAD_NAME"], "carbide-omnicortex-src.tar")
            payload = Path(got["MI50_DOWNSTREAM_PAYLOAD_PATH"])
            self.assertEqual(payload, temp / "builder/artifacts/carbide-omnicortex" / f"omnicortex-{oc_commit}.tar")
            import hashlib, tarfile
            self.assertEqual(hashlib.sha256(payload.read_bytes()).hexdigest(), got["MI50_DOWNSTREAM_PAYLOAD_SHA256"])
            with tarfile.open(payload) as tar:
                self.assertEqual(tar.pax_headers.get("comment"), oc_commit)

            # patch mode builds no image, so it stages no layer.
            layer.unlink()
            run(["bash", str(adapter), "patch", "--check-only"], cwd=root, env=env)
            self.assertEqual(layer.read_text(), "")

    def test_image_layer_refuses_a_dirty_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            add_platform_submodule(root, platform_source)
            add_omnicortex_layer(root, temp)
            adapter = install_adapter(root)            # left uncommitted: the tree is dirty
            env = os.environ.copy()
            env.update(CARBIDE_TEST_ARGS=str(temp / "args.txt"),
                       OMNICORTEX_SOURCE_DIR=str(temp / "omnicortex-source"))
            result = run(["bash", str(adapter), "image"], cwd=root, env=env, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("uncommitted changes", result.stdout)
            self.assertFalse((temp / "args.txt").exists())

    def test_forwards_arguments_from_exact_pinned_submodule(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            add_platform_submodule(root, platform_source)
            adapter = install_adapter(root)

            result_file = temp / "args.txt"
            env_file = temp / "env.txt"
            env = os.environ.copy()
            env["CARBIDE_TEST_ARGS"] = str(result_file)
            env["CARBIDE_TEST_ENV"] = str(env_file)
            run(["bash", str(adapter), "all", "--check-only"], cwd=root, env=env)
            self.assertEqual(result_file.read_text().splitlines(), ["all", "--check-only"])
            self.assertEqual(
                env_file.read_text().strip(),
                str(root / "platform/mi50-arm"),
            )

    def test_accepts_external_checkout_without_initialized_submodule(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "standalone-mi50"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            submodule = add_platform_submodule(root, platform_source)
            shutil.rmtree(submodule)
            adapter = install_adapter(root)

            result_file = temp / "args.txt"
            env_file = temp / "env.txt"
            env = os.environ.copy()
            env["CARBIDE_TEST_ARGS"] = str(result_file)
            env["CARBIDE_TEST_ENV"] = str(env_file)
            run([
                "bash", str(adapter), "--platform-source", str(platform_source),
                "all", "--check-only",
            ], cwd=root, env=env)
            self.assertEqual(
                result_file.read_text().splitlines(),
                ["all", "--check-only"],
            )
            self.assertEqual(
                env_file.read_text().strip(),
                str(root / "platform/mi50-arm"),
            )

    def test_accepts_external_checkout_from_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "standalone-mi50"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            submodule = add_platform_submodule(root, platform_source)
            shutil.rmtree(submodule)
            adapter = install_adapter(root)

            result_file = temp / "args.txt"
            env = os.environ.copy()
            env["CARBIDE_TEST_ARGS"] = str(result_file)
            env["MI50_PLATFORM_SOURCE_DIR"] = str(platform_source)
            run([
                "bash", str(adapter), "image", "--check-only",
            ], cwd=root, env=env)
            self.assertEqual(
                result_file.read_text().splitlines(),
                ["image", "--check-only"],
            )

    def test_forwards_patch_only_validation_mode_from_exact_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            add_platform_submodule(root, platform_source)
            adapter = install_adapter(root)

            result_file = temp / "args.txt"
            env = os.environ.copy()
            env["CARBIDE_TEST_ARGS"] = str(result_file)
            run([
                "bash", str(adapter), "--platform-source", str(platform_source),
                "patch",
            ], cwd=root, env=env)
            self.assertEqual(result_file.read_text().splitlines(), ["patch"])

    def test_rejects_external_checkout_that_does_not_match_gitlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "standalone-mi50"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            submodule = add_platform_submodule(root, platform_source)
            shutil.rmtree(submodule)
            adapter = install_adapter(root)

            (platform_source / "README").write_text("advanced source revision\\n")
            run([
                "git", "-C", str(platform_source), "commit", "-qam",
                "advance source",
            ])
            result = run([
                "bash", str(adapter), "--platform-source", str(platform_source),
                "all", "--check-only",
            ], cwd=root, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not match the Carbide gitlink", result.stdout)

    def test_fails_closed_when_builder_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source)
            add_platform_submodule(root, platform_source)
            adapter = install_adapter(root)

            result = run(
                ["bash", str(adapter), "all", "--check-only"],
                cwd=root, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not yet contain the reviewed local image builder", result.stdout)

    def test_fails_closed_when_submodule_does_not_match_gitlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            root = temp / "carbide"
            platform_source = temp / "platform-source"
            init_repo(root)
            init_repo(platform_source, include_builder=True)
            submodule = add_platform_submodule(root, platform_source)
            adapter = install_adapter(root)

            (platform_source / "README").write_text("advanced source revision\n")
            run(["git", "-C", str(platform_source), "commit", "-qam", "advance source"])
            advanced = subprocess.check_output(
                ["git", "-C", str(platform_source), "rev-parse", "HEAD"],
                text=True,
            ).strip()
            run(["git", "-C", str(submodule), "fetch", "origin"])
            run(["git", "-C", str(submodule), "checkout", "--detach", advanced])

            result = run(
                ["bash", str(adapter), "all", "--check-only"],
                cwd=root, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not match the Carbide gitlink", result.stdout)


if __name__ == "__main__":
    unittest.main()
