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
                    "bullets": ["Story -> Act -> Chapter -> Scene"],
                    "mockup_html": "<div><script>alert(1)</script><h1>Preview</h1></div>",
                    "screen_url": "http://sov-apps:8091/stories/1",
                }
            ],
        }

    def test_init_revise_highlights_changes_and_sandboxes_mockups(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            seed_p = root / "seed.json"
            deck_p = root / "codex.json"
            html_p = root / "codex-vision-deck.html"
            rev_p = root / "rev.json"
            seed_p.write_text(json.dumps(self._sample_seed()), encoding="utf-8")

            rc = spd.main(["init", "--seed", str(seed_p), "--deck-out", str(deck_p), "--html-out", str(html_p)])
            self.assertEqual(rc, 0)
            # Refuses silent overwrite without --overwrite
            with self.assertRaises(FileExistsError):
                spd.main(["init", "--seed", str(seed_p), "--deck-out", str(deck_p), "--html-out", str(html_p)])

            html_v1 = html_p.read_text(encoding="utf-8")
            self.assertIn("Living Deck v1", html_v1)
            self.assertIn('sandbox=""', html_v1)
            self.assertIn("default-src &#x27;none&#x27;", html_v1)
            self.assertNotIn("UPDATED IN v", html_v1)

            rev_p.write_text(json.dumps({
                "changes": [
                    {
                        "slide_id": "outline-studio",
                        "before": "Mandatory Act -> Chapter -> Scene",
                        "after": "Story -> Act -> Scene; flexible Chapter Breaks in MVP 4",
                        "reason": "Authors break scenes into chapters later, sometimes mid-Scene/Sequel",
                    }
                ],
                "slide_updates": {
                    "outline-studio": {
                        "bullets": ["Story -> Act -> Scene (no forced chapters)"],
                        "change_note": "Removed mandatory Chapters from plotting tree.",
                    }
                },
            }), encoding="utf-8")

            rc2 = spd.main([
                "revise", "--deck", str(deck_p),
                "--sprint-label", "Pre-Sprint 2 Review",
                "--summary", "Defer chapters to pacing/compile layer",
                "--revision-json", str(rev_p),
                "--html-out", str(html_p),
            ])
            self.assertEqual(rc2, 0)
            html_v2 = html_p.read_text(encoding="utf-8")
            self.assertIn("Living Deck v2", html_v2)
            self.assertIn("UPDATED IN v2", html_v2)
            self.assertIn("Removed mandatory Chapters from plotting tree.", html_v2)
            self.assertIn("Evolution Log (v2)", html_v2)
            self.assertIn("Authors break scenes into chapters later", html_v2)

    def test_validation_rejects_empty_revisions_and_duplicate_slide_ids(self):
        bad = self._sample_seed()
        bad["slides"].append(dict(bad["slides"][0]))
        with self.assertRaises(ValueError):
            spd.init_deck(bad)
        deck = spd.init_deck(self._sample_seed())
        with self.assertRaises(ValueError):
            spd.revise_deck(deck, sprint_label="S2", summary="empty", changes=[])


if __name__ == "__main__":
    unittest.main()
