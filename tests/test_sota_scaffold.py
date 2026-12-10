"""Real end-to-end test verifying freshly scaffolded Python products pass all SOTA quality gates."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sov_init_product import init_python_service


class TestSotaProductScaffold(unittest.TestCase):
    def test_scaffolded_python_service_passes_verify_and_sov_qa_quality_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "demo-service"
            init_python_service(dest, repo="demo-service", port=8099)
            self.assertTrue((dest / "sov_budget.toml").is_file())

            # 1. Run the scaffolded repo's own ./scripts/verify.sh (ruff format, ruff, pyright, tach, vulture, complexipy, pytest)
            env = {**os.environ, "PYTHONPATH": str(dest)}
            proc = subprocess.run(
                ["./scripts/verify.sh"],
                cwd=str(dest),
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"verify.sh failed:\n{proc.stdout}\n{proc.stderr}")

            # 2. Run deployed sov_qa.quality_gate (if installed) with complexipy + ruff format!
            sov_qa_path = Path("/opt/sovworks/sov-qa/current")
            if sov_qa_path.is_dir():
                sys.path.insert(0, str(sov_qa_path))
                from sov_qa.quality_gate import check_quality_gate

                rep = check_quality_gate(dest, run_complexipy=True, run_format_check=True)
                self.assertTrue(rep["ok"], rep["violations"])
                self.assertEqual(rep["mode"], "product_auto")
                self.assertIsNone(rep["statement_cap"])


if __name__ == "__main__":
    unittest.main()
