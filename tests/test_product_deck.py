"""Tests for sov_product_deck Living Product Vision HTML5 Slide Deck generator."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sov_product_deck as spd


class TestProductVisionDeck(unittest.TestCase):
    def _sample_seed(self) -> dict:
        return {
            "program": "CODEX",
            "title": "The Infinite Codex — Final Vision",
            "tagline": "Structured novel plotter & studio",
            "current_sprint_label": "Post-Sprint 1",
            "non_goals": ["Auto-writing prose"],
            "slides": [
                {
                    "id": "outline-studio",
                    "nav_label": "Plotter Studio",
                    "eyebrow": "MVP 1",
                    "title": "Story Outline Studio",
                    "subtitle": "Organize acts and scenes",
                    "mvp_tag": "MVP 1",
                    "status": "next",
                    "cards": [{"tag": "MVP 1", "title": "Plotter", "body": "Acts + Chapters + Scenes"}],
                    "bullets": ["Story -> Act -> Chapter -> Scene"],
                    "mockup_html": "<div><script>alert(1)</script><h1>Preview</h1></div>",
                    "screen_url": "/stories/1",
                }
            ],
        }

    def test_init_revise_v2_v3_expires_stale_badges_and_sandboxes_scripts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            seed_p, deck_p, html_p, rev_p = root / "seed.json", root / "codex.json", root / "codex-vision-deck.html", root / "rev.json"
            seed_p.write_text(json.dumps(self._sample_seed()), encoding="utf-8")

            self.assertEqual(spd.main(["init", "--seed", str(seed_p), "--deck-out", str(deck_p), "--html-out", str(html_p)]), 0)
            with self.assertRaises(FileExistsError):
                spd.main(["init", "--seed", str(seed_p), "--deck-out", str(deck_p), "--html-out", str(html_p)])

            html_v1 = html_p.read_text(encoding="utf-8")
            self.assertIn("Living Deck v1", html_v1)
            self.assertIn('sandbox=""', html_v1)
            self.assertIn("default-src &#x27;none&#x27;", html_v1)
            self.assertNotIn("<script>alert(1)</script>", html_v1)
            self.assertNotIn("UPDATED IN v", html_v1)

            # v2: update card + change_note
            rev_p.write_text(json.dumps({
                "changes": [{"slide_id": "outline-studio", "before": "Act->Ch->Scene", "after": "Act->Scene", "reason": "Writer workflow"}],
                "slide_updates": {
                    "outline-studio": {
                        "cards": [{"tag": "MVP 1", "title": "Plotter", "body": "Acts -> Scenes", "changed": True}],
                        "change_note": "v2 chapter removal note",
                    }
                },
            }), encoding="utf-8")
            self.assertEqual(spd.main(["revise", "--deck", str(deck_p), "--sprint-label", "Pre-Sprint 2", "--summary", "Drop chapters", "--revision-json", str(rev_p), "--html-out", str(html_p)]), 0)
            html_v2 = html_p.read_text(encoding="utf-8")
            self.assertIn("UPDATED IN v2", html_v2)
            self.assertIn("UPDATED v2", html_v2)
            self.assertIn("v2 chapter removal note", html_v2)

            # v3: slide_updates-only revision (no explicit changes[]) MUST NOT say "Baseline", MUST clear stale v2 note & card badge!
            rev_p.write_text(json.dumps({
                "changes": [],
                "slide_updates": {"outline-studio": {"subtitle": "Organize acts and scenes cleanly"}},
            }), encoding="utf-8")
            self.assertEqual(spd.main(["revise", "--deck", str(deck_p), "--sprint-label", "Post-Sprint 2", "--summary", "Polish copy", "--revision-json", str(rev_p), "--html-out", str(html_p)]), 0)
            html_v3 = html_p.read_text(encoding="utf-8")
            self.assertIn("UPDATED IN v3", html_v3)
            self.assertNotIn("UPDATED v3", html_v3)  # card from v2 expired!
            self.assertNotIn("v2 chapter removal note", html_v3)  # stale v2 note cleared!
            self.assertIn("Updated fields: subtitle", html_v3)

            # render subcommand works cleanly
            self.assertEqual(spd.main(["render", "--deck", str(deck_p), "--html-out", str(html_p)]), 0)

    def test_validation_rejects_bad_patches_noop_and_unknown_slide_ids_without_corrupting_deck(self):
        deck = spd.init_deck(self._sample_seed())
        before_json = json.dumps(deck, sort_keys=True)

        # Malformed patch (cards not dicts / non-int height) raises AND leaves deck unmutated
        for bad_patch in ({"cards": ["oops"]}, {"diagram_height": "tall"}):
            with self.assertRaises((TypeError, ValueError)):
                spd.revise_deck(deck, sprint_label="S2", summary="bad", changes=[], slide_updates={"outline-studio": bad_patch})
            self.assertEqual(json.dumps(deck, sort_keys=True), before_json)

        # No-op patch (including re-sending identical cards with caller-supplied changed=True/updated_in_version!) raises
        with self.assertRaises(ValueError):
            spd.revise_deck(deck, sprint_label="S2", summary="noop", changes=[], slide_updates={"outline-studio": {"subtitle": "Organize acts and scenes"}})
        with self.assertRaises(ValueError):
            spd.revise_deck(
                deck, sprint_label="S2", summary="fake card badge", changes=[],
                slide_updates={"outline-studio": {"cards": [{"tag": "MVP 1", "title": "Plotter", "body": "Acts + Chapters + Scenes", "changed": True, "updated_in_version": 99}]}},
            )

        # Duplicate slide ID rejected
        dup_seed = self._sample_seed()
        dup_seed["slides"].append(dict(dup_seed["slides"][0]))
        with self.assertRaises(ValueError):
            spd.init_deck(dup_seed)

        # Unknown slide_id in changes[] or non-dict change raises
        with self.assertRaises(ValueError):
            spd.revise_deck(deck, sprint_label="S2", summary="typo", changes=[{"slide_id": "nonexistent", "after": "x", "reason": "r"}])
        with self.assertRaises(TypeError):
            spd.revise_deck(deck, sprint_label="S2", summary="bad", changes=["not-a-dict"])  # type: ignore[list-item]


if __name__ == "__main__":
    unittest.main()
