"""Tests for Living Oracle Contract lifecycle: init, anti-gaming amendments, HTTP evaluation, and After-Action diff rendering."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sov_living_oracle import _render_after_action_spec, apply_amendment, init_contract
from sov_sprint_bundle import render_bundle

_TINY_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class TestLivingOracle(unittest.TestCase):
    def _sample_contract(self) -> dict:
        return init_contract(
            program="CODEX",
            sprint_id="088b00f4dd9e49ef",
            title="CODEX Sprint 2",
            subtitle="Authenticated Outline",
            stories=[{"code": "CODEX-03a", "title": "Story CRUD", "status": "planned", "pr_sha": "-"}],
            oracles=[
                {"id": "ORC-01", "story_code": "CODEX-03a", "name": "Create story 201", "detail": "POST /api/stories -> 201"},
                {"id": "ORC-02", "story_code": "CODEX-03b", "name": "Delete cascade 409", "detail": "DELETE act -> 409"},
            ],
            uat_url="http://sov-apps:8091",
        )

    def test_amendments_flag_relax_and_deprecate_for_human_review_while_tighten_and_add_auto(self):
        c = self._sample_contract()
        self.assertEqual(c["version"], 1)

        a1 = apply_amendment(
            c, oracle_id="ORC-03", action="add", direction="added",
            reason="Live Lunduke probe found NUL byte crash", evidence="POST /api/stories title='a\\u0000' -> 422",
            after={"story_code": "CODEX-03a", "name": "Reject NUL 422", "detail": "NUL in title returns 422"},
        )
        self.assertEqual(c["version"], 2)
        self.assertFalse(a1["needs_human_review"])

        a2 = apply_amendment(
            c, oracle_id="ORC-01", action="amend", direction="relaxed",
            reason="Endpoint returns 200 instead of 201 on upsert", evidence="Observed HTTP 200 on POST /api/stories",
            after={"detail": "POST /api/stories -> 200"},
        )
        self.assertEqual(c["version"], 3)
        self.assertTrue(a2["needs_human_review"])
        self.assertEqual(a2["before"]["detail"], "POST /api/stories -> 201")
        self.assertEqual(a2["after"]["detail"], "POST /api/stories -> 200")

        a3 = apply_amendment(
            c, oracle_id="ORC-02", action="deprecate", direction="deprecated",
            reason="Replaced by ORC-04", evidence="Split into explicit cascade test",
        )
        self.assertEqual(c["version"], 4)
        self.assertTrue(a3["needs_human_review"])
        self.assertEqual(next(o for o in c["oracles"] if o["id"] == "ORC-02")["status"], "deprecated")

        with tempfile.TemporaryDirectory() as td:
            shot = Path(td) / "live.png"
            shot.write_bytes(_TINY_PNG)
            spec = _render_after_action_spec(
                c,
                post_screens=[{"name": "Live", "screenshot_path": str(shot), "passed": True}],
                extra_checks=[{"name": "ORC-03", "detail": "422 verified", "ok": True}],
            )
            html_out = render_bundle(spec, evidence_root=Path(td))
            self.assertIn("Living Oracle Amendments (Changes During Build)", html_out)
            self.assertIn("NEEDS SIGN-OFF", html_out)
            self.assertIn("AUTO-TIGHTENED", html_out)
            self.assertIn("POST /api/stories -&gt; 201", html_out)
            self.assertIn("POST /api/stories -&gt; 200", html_out)
            self.assertIn("2 Amendment(s) Need Sign-Off", html_out)

    def test_amendment_requires_reason_and_evidence(self):
        c = self._sample_contract()
        with self.assertRaises(ValueError):
            apply_amendment(c, oracle_id="ORC-01", action="amend", direction="tightened", reason="", evidence="ev", after={"detail": "x"})
        with self.assertRaises(ValueError):
            apply_amendment(c, oracle_id="ORC-01", action="amend", direction="tightened", reason="why", evidence="", after={"detail": "x"})
        self.assertEqual(json.loads(json.dumps(c))["version"], 1)


if __name__ == "__main__":
    unittest.main()
