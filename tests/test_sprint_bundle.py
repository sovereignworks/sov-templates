"""Tests for sov_sprint_bundle HTML5 generator safety, fail-closed defaults, and escaping."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from sov_sprint_bundle import render_bundle

_TINY_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class TestSprintBundle(unittest.TestCase):
    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            render_bundle({"mode": "typo", "title": "bad"})

    def test_post_mode_fails_closed_on_missing_or_string_flags_and_missing_screenshot(self):
        html_out = render_bundle({
            "mode": "post",
            "title": "<script>alert(1)</script>",
            "generated_at": "2026-12-08 00:00 UTC",
            "screens": [{"name": "NoShot", "passed": True}],
            "oracle_checks": [
                {"name": "missing_ok", "detail": "d1"},
                {"name": "string_false", "detail": "d2", "ok": "false"},
                {"name": "real_pass", "detail": "d3", "ok": True},
            ],
            "stories": [{"code": 0, "title": "Zero", "status": "verified", "pr_sha": None}],
        })
        self.assertNotIn("<script>alert(1)</script>", html_out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_out)
        self.assertIn('<span class="pill bad">FAIL</span>', html_out)
        self.assertEqual(html_out.count("[FAIL]"), 2)
        self.assertEqual(html_out.count("[PASS]"), 1)
        self.assertIn("<code>0</code>", html_out)
        self.assertIn("<code>-</code>", html_out)

    def test_embed_image_enforces_magic_bytes_no_symlink_and_evidence_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ev"
            root.mkdir()
            png = root / "ok.png"
            png.write_bytes(_TINY_PNG)
            txt = root / "secret.txt"
            txt.write_text("TOP_SECRET_TOKEN")
            link = root / "link.png"
            os.symlink(png, link)
            outside = Path(td) / "outside.png"
            outside.write_bytes(_TINY_PNG)

            out_ok = render_bundle({"mode": "post", "screens": [{"name": "S1", "screenshot_path": str(png), "passed": True}]}, evidence_root=root)
            self.assertIn("data:image/png;base64,", out_ok)
            self.assertIn('<span class="pill ok">PASS</span>', out_ok)

            out_txt = render_bundle({"mode": "post", "screens": [{"name": "S2", "screenshot_path": str(txt), "passed": True}]}, evidence_root=root)
            self.assertNotIn("TOP_SECRET_TOKEN", out_txt)
            self.assertIn('<span class="pill bad">FAIL</span>', out_txt)

            out_link = render_bundle({"mode": "post", "screens": [{"name": "S3", "screenshot_path": str(link), "passed": True}]}, evidence_root=root)
            self.assertNotIn("data:image/png;base64,", out_link)

            with self.assertRaises(PermissionError):
                render_bundle({"mode": "post", "screens": [{"name": "S4", "screenshot_path": str(outside), "passed": True}]}, evidence_root=root)

    def test_pre_mode_sandboxes_mockup_in_iframe(self):
        out = render_bundle({"mode": "pre", "screens": [{"name": "Login", "mockup_html": "<script>x()</script><p>hi</p>"}]})
        self.assertIn('<iframe class="mock-frame" sandbox="" srcdoc="', out)
        self.assertNotIn("<script>x()</script>", out)


if __name__ == "__main__":
    unittest.main()
