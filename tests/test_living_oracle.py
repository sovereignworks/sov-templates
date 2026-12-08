"""Tests for Living Oracle Contract lifecycle: anti-gaming amendments, overwrite protection, HTTP evaluation, and After-Action rendering."""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from sov_living_oracle import (
    _render_after_action_spec,
    apply_amendment,
    evaluate_contract_http,
    init_contract,
    main,
)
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
                {"id": "ORC-01", "story_code": "CODEX-03a", "name": "Health ok", "detail": "GET /healthz -> 200", "check": {"method": "GET", "path": "/healthz", "expect_status": 200}},
                {"id": "ORC-02", "story_code": "CODEX-03b", "name": "Delete cascade 409", "detail": "DELETE act -> 409"},
            ],
            uat_url="http://127.0.0.1:0",
        )

    def test_anti_gaming_flags_every_amend_even_when_labeled_tightened_and_captures_all_fields(self):
        c = self._sample_contract()
        # Self-labeling a check removal as "tightened" STILL mechanically sets needs_human_review=True (B1).
        a1 = apply_amendment(
            c, oracle_id="ORC-01", action="amend", direction="tightened",
            reason="Tried to drop check", evidence="ev1",
            after={"check": None, "kind": "manual", "story_code": "OTHER", "detail": "<script>x</script>"},
        )
        self.assertTrue(a1["needs_human_review"])
        self.assertEqual(a1["before"]["kind"], "http")
        self.assertEqual(a1["after"]["kind"], "manual")
        self.assertEqual(a1["before"]["story_code"], "CODEX-03a")
        self.assertEqual(a1["after"]["story_code"], "OTHER")

        # amend + added direction is rejected.
        with self.assertRaises(ValueError):
            apply_amendment(c, oracle_id="ORC-01", action="amend", direction="added", reason="r", evidence="e", after={"detail": "d"})

        # Pure add does NOT require human review.
        a2 = apply_amendment(
            c, oracle_id="ORC-03", action="add", direction="added",
            reason="Found NUL 500", evidence="POST /api/stories",
            after={"story_code": "CODEX-03a", "name": "NUL 422", "detail": "Reject NUL"},
        )
        self.assertFalse(a2["needs_human_review"])

        # Unevaluated active oracles NEVER vanish — they render FAIL / NOT EVALUATED (B2).
        with tempfile.TemporaryDirectory() as td:
            shot = Path(td) / "live.png"
            shot.write_bytes(_TINY_PNG)
            spec = _render_after_action_spec(c, post_screens=[{"name": "Live", "screenshot_path": str(shot), "passed": True}])
            html_out = render_bundle(spec, evidence_root=Path(td))
            self.assertIn("Living Oracle Amendments (Changes During Build)", html_out)
            self.assertIn("NEEDS SIGN-OFF", html_out)
            self.assertIn("ADDED", html_out)
            self.assertIn("NOT EVALUATED", html_out)
            self.assertNotIn("<script>x</script>", html_out)
            self.assertIn("1 Amendment(s) Need Sign-Off", html_out)

    def test_init_refuses_silent_overwrite_and_evaluate_runs_real_http(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_GET(self):
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}"

        with tempfile.TemporaryDirectory() as td:
            seed = Path(td) / "seed.json"
            contract_p = Path(td) / "contract.json"
            html_p = Path(td) / "pre.html"
            seed.write_text(json.dumps({
                "program": "CODEX", "sprint_id": "sp123456", "title": "S2", "subtitle": "Sub",
                "stories": [{"code": "S1", "title": "T1", "status": "planned", "pr_sha": "-"}],
                "oracles": [{"id": "ORC-01", "name": "Health", "detail": "GET /healthz", "check": {"method": "GET", "path": "/healthz", "expect_status": 200}}],
            }))
            self.assertEqual(main(["init", "--seed", str(seed), "--contract-out", str(contract_p), "--html-out", str(html_p)]), 0)
            # Re-running init without --overwrite MUST fail (B3).
            with self.assertRaises(FileExistsError):
                main(["init", "--seed", str(seed), "--contract-out", str(contract_p), "--html-out", str(html_p)])

            c = json.loads(contract_p.read_text())
            ev = evaluate_contract_http(c, uat_url=url)
            self.assertTrue(ev["ok"], ev)
            self.assertEqual(ev["results"][0]["oracle_id"], "ORC-01")

            # Vacuous 0-check contract returns ok=False.
            c["oracles"][0]["check"] = None
            ev_empty = evaluate_contract_http(c, uat_url=url)
            self.assertFalse(ev_empty["ok"])

    def test_amendment_requires_reason_and_evidence(self):
        c = self._sample_contract()
        with self.assertRaises(ValueError):
            apply_amendment(c, oracle_id="ORC-01", action="amend", direction="tightened", reason="", evidence="ev", after={"detail": "x"})
        with self.assertRaises(ValueError):
            apply_amendment(c, oracle_id="ORC-01", action="amend", direction="tightened", reason="why", evidence="", after={"detail": "x"})
        self.assertEqual(c["version"], 1)

    def test_extra_checks_cannot_override_stale_or_failing_http_oracle_and_deprecate_flags_review(self):
        c = self._sample_contract()
        c["evaluations"].append({"contract_version": 1, "ok": False, "total": 1, "results": [{"oracle_id": "ORC-01", "ok": False, "status": 500, "errors": ["boom"]}]})
        # Add a trivial oracle to bump version to v2 (making v1 eval stale), then attempt extra_checks override on ORC-01 (HTTP).
        apply_amendment(c, oracle_id="ORC-03", action="add", direction="added", reason="extra", evidence="ev", after={"kind": "http", "name": "Extra", "detail": "d"})
        a_dep = apply_amendment(c, oracle_id="ORC-02", action="deprecate", direction="deprecated", reason="retired", evidence="ev2")
        self.assertTrue(a_dep["needs_human_review"])
        self.assertEqual(c["version"], 3)

        spec = _render_after_action_spec(c, extra_checks=[{"oracle_id": "ORC-01", "detail": "fake pass", "ok": True}])
        orc1 = next(ch for ch in spec["oracle_checks"] if ch["name"].startswith("ORC-01"))
        self.assertFalse(orc1["ok"])
        self.assertIn("STALE", orc1["detail"])


if __name__ == "__main__":
    unittest.main()
