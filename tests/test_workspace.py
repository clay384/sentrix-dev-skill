"""Exercise the CLI in temporary Git repos. No project checkout or remote access."""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "sentrix-dev"


class Workspace(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.root = self.tmp / "开发 空间"
        self.root.mkdir()
        self.local = self.root / ".sentrix-dev"
        self.base = self.root / "AGENTS.md"
        self.override = self.root / "AGENTS.override.md"
        self.exclude = self.root / ".git/info/exclude"
        self.skill = self.tmp / "规范 包" / "sentrix-dev"
        shutil.copytree(SKILL, self.skill)
        self.script = self.skill / "scripts/workspace.py"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-q", "--template=")
        self.exclude.parent.mkdir(exist_ok=True)
        self.exclude.write_bytes(b"private-note\r\nother/")
        (self.root / "README.md").write_bytes(b"# Sentrix\n")
        self.git("add", "README.md")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], env=self.env)

    def commit(self):
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "fixture",
        )

    def cli(self, mode, *, ok=True, repo=None):
        proc = subprocess.run(
            [sys.executable, "-IB", str(self.script), mode, "--repo", str(repo or self.root)],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0 if ok else 1, (proc.stdout, proc.stderr))
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def test_fresh_plan_and_round_trip(self):
        before = self.exclude.read_bytes()
        self.cli("plan")
        self.cli("check", ok=False)
        self.assertFalse(self.base.exists())
        self.assertFalse(self.local.exists())
        self.assertEqual(before, self.exclude.read_bytes())
        self.cli("install")
        self.assertIn(".sentrix-dev/AGENTS.md", self.cli("check"))
        self.assertEqual(self.git("status", "--porcelain"), b"")
        first = self.exclude.read_bytes()
        self.cli("install")
        self.assertEqual(first, self.exclude.read_bytes())
        self.assertEqual(self.base.read_text().count(".sentrix-dev/AGENTS.md"), 1)
        for doc in self.local.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                if "://" not in link and not link.startswith("#"):
                    self.assertTrue((doc.parent / link.split("#")[0]).is_file(), link)
        self.cli("uninstall")
        self.cli("uninstall")
        self.assertFalse(self.base.exists())
        self.assertFalse(self.local.exists())
        self.assertEqual(before, self.exclude.read_bytes())

    def test_tracked_rules_and_dirty_checkout_stay_untouched(self):
        self.base.write_bytes(b"already tracked\n")
        self.git("add", "AGENTS.md")
        self.commit()
        self.base.write_bytes(b"uncommitted change\n")
        status = self.git("status", "--porcelain")
        self.cli("install")
        self.assertEqual(self.base.read_bytes(), b"uncommitted change\n")
        self.assertIn(".sentrix-dev/AGENTS.md", self.override.read_text())
        self.assertEqual(status, self.git("status", "--porcelain"))
        self.cli("uninstall")
        self.assertFalse(self.override.exists())
        self.assertEqual(status, self.git("status", "--porcelain"))

    def test_existing_local_override_preserves_newlines_and_new_edits(self):
        original = b"keep\r\nmy rules"
        self.override.write_bytes(original)
        self.cli("install")
        self.assertTrue(self.override.read_bytes().startswith(original + b"\r\n"))
        with self.override.open("ab") as stream:
            stream.write(b"\r\nextra")
        self.cli("uninstall")
        self.assertEqual(self.override.read_bytes(), original + b"\r\nextra")

    def test_tracked_override_uses_explicit_mode(self):
        self.override.write_bytes(b"protected")
        self.git("add", self.override.name)
        self.commit()
        self.cli("install")
        self.cli("check")
        self.assertFalse(self.base.exists())
        self.assertEqual(self.override.read_bytes(), b"protected")
        self.assertEqual(self.git("status", "--porcelain"), b"")

    def test_incomplete_download_cannot_remove_installed_reference(self):
        self.cli("install")
        name = "references/development.md"
        before = (self.local / name).read_bytes()
        (self.skill / name).unlink()
        self.cli("install", ok=False)
        self.assertEqual((self.local / name).read_bytes(), before)
        self.cli("uninstall")

    def test_upgrade_preserves_user_edits(self):
        self.cli("install")
        doc = self.skill / "assets/AGENTS.md"
        doc.write_text(doc.read_text() + "\nupdated\n")
        self.cli("check", ok=False)
        self.cli("install")
        entry = self.local / "AGENTS.md"
        self.assertTrue(entry.read_text().endswith("updated\n"))
        self.cli("check")
        entry.write_bytes(b"local edit")
        for mode in ("install", "check", "uninstall"):
            self.cli(mode, ok=False)
        self.assertEqual(entry.read_bytes(), b"local edit")

    def test_reject_wrong_repo_and_subdirectory(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.cli("install", repo=sub, ok=False)
        (self.root / "README.md").write_text("Different project")
        self.cli("install", ok=False)
        self.assertFalse(self.local.exists())

    def test_reject_symlinks(self):
        victim = self.tmp / "victim"
        victim.write_bytes(b"keep")
        for path in (self.base, self.override, self.local, self.exclude):
            path.unlink(missing_ok=True)
            path.symlink_to(victim)
            self.cli("install", ok=False)
            self.assertEqual(victim.read_bytes(), b"keep")
            path.unlink()

    def test_reject_foreign_install(self):
        self.local.mkdir()
        (self.local / "user.md").write_bytes(b"user")
        self.cli("install", ok=False)
        self.cli("uninstall", ok=False)
        self.assertEqual((self.local / "user.md").read_bytes(), b"user")

    def test_rollback_on_unignored_paths(self):
        before = self.exclude.read_bytes()
        (self.root / ".gitignore").write_bytes(b"!/AGENTS.md\n")
        self.cli("install", ok=False)
        self.assertEqual(self.exclude.read_bytes(), before)
        self.assertFalse(self.local.exists())
        self.assertFalse(self.base.exists())

    def test_rollback_on_injected_write_failure(self):
        self.cli("install")
        before = {p: p.read_bytes() for p in self.local.rglob("*") if p.is_file()}
        (self.skill / "assets/AGENTS.md").write_text("next version")
        spec = importlib.util.spec_from_file_location("workspace", self.script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        old = module.edit

        def interrupted(p, prior, new):
            if p.name == "manifest.json":
                raise OSError("simulated failure")
            old(p, prior, new)

        with patch("builtins.print"), patch.object(module, "edit", interrupted), self.assertRaises(OSError):
            module.run("install", self.root)
        self.assertEqual(before, {p: p.read_bytes() for p in self.local.rglob("*") if p.is_file()})


if __name__ == "__main__":
    unittest.main()
