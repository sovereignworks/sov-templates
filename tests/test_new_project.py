"""Tests for the one-step project bootstrapper (local smoke, safe rerun, mocked remote)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sov_new_project import MockRemoteSetup, bootstrap_project, validate_project_inputs


class TestOneStepProjectBootstrapper(unittest.TestCase):
    def test_bootstrap_creates_working_project_with_passing_smoke_and_mock_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "signal-board"
            remote = MockRemoteSetup()
            receipt = bootstrap_project(
                repo="signal-board", dest_dir=dest, port=8123, template="python-service", remote=remote,
            )
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["program"], "SIGNAL_BOARD")
            self.assertTrue(receipt["git_initialized"])
            self.assertEqual(len(receipt["git_head"]), 40)
            self.assertEqual(receipt["preserved_files"], [])
            self.assertIn("signal_board/server.py", receipt["created_files"])
            self.assertIn("scripts/smoke.sh", receipt["created_files"])

            # Real loopback HTTP smoke + scripts/smoke.sh passed against exact commit SHA.
            self.assertTrue(receipt["smoke"]["passed"])
            self.assertTrue(receipt["smoke"]["health"]["ok"])
            self.assertEqual(receipt["smoke"]["version"]["service"], "signal-board")
            self.assertEqual(receipt["smoke"]["version"]["sha"], receipt["git_head"])

            # Remote setup was mocked only (zero real repository creation or grants).
            self.assertEqual(receipt["remote_mode"], "mock")
            self.assertEqual([a["action"] for a in remote.actions], ["create_repo", "configure_ruleset", "enroll_product"])
            self.assertTrue(all(a["applied"] is False for a in remote.actions))

    def test_safe_rerun_preserves_existing_user_files_and_restores_missing_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "field-notes"
            first = bootstrap_project(repo="field-notes", dest_dir=dest, port=8124, run_smoke=False)
            self.assertTrue(first["git_initialized"])

            # User edits scaffolded files, adds custom file, and removes one scaffolded doc.
            custom_agents = "# Custom User AGENTS.md — DO NOT OVERWRITE\n"
            (dest / "AGENTS.md").write_text(custom_agents, encoding="utf-8")
            custom_note = dest / "notes" / "custom_user_file.txt"
            custom_note.parent.mkdir(parents=True, exist_ok=True)
            custom_note.write_text("user-owned content\n", encoding="utf-8")
            (dest / "specs" / "statechart.md").unlink()

            rerun = bootstrap_project(repo="field-notes", dest_dir=dest, port=8124, run_smoke=True)
            self.assertFalse(rerun["git_initialized"])
            self.assertEqual(rerun["git_head"], first["git_head"])
            self.assertEqual(rerun["created_files"], ["specs/statechart.md"])
            self.assertIn("AGENTS.md", rerun["preserved_files"])
            self.assertIn("field_notes/core.py", rerun["preserved_files"])
            self.assertEqual((dest / "AGENTS.md").read_text(encoding="utf-8"), custom_agents)
            self.assertEqual(custom_note.read_text(encoding="utf-8"), "user-owned content\n")
            self.assertTrue((dest / "specs" / "statechart.md").is_file())
            self.assertTrue(rerun["smoke"]["passed"])

    def test_validation_rejects_forbidden_repos_and_cli_runs_mock_mode(self) -> None:
        for bad in ("sov-qa", "sov-agent", "sov-templates", "Bad_Slug", "a"):
            with self.assertRaises(ValueError):
                validate_project_inputs(repo=bad)
        with self.assertRaises(ValueError):
            validate_project_inputs(repo="good-app", port=80)
        with self.assertRaises(ValueError):
            validate_project_inputs(repo="good-app", template="unknown")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "cli-demo"
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parents[1] / "sov_new_project.py"), "--repo", "cli-demo", "--dest", str(dest), "--port", "8125"],
                capture_output=True, text=True, timeout=20.0, check=True,
            )
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue(data["smoke"]["passed"])
            self.assertEqual(data["remote_mode"], "mock")


if __name__ == "__main__":
    unittest.main()
