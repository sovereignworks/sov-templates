#!/usr/bin/env python3
"""Repeatable Living Product Vision HTML5 Slide Deck generator (init v1 -> revise v2..vN -> render)."""
from __future__ import annotations

import argparse
import copy
import fcntl
import html
import json
import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_IFRAME_CSP = "default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; img-src data:"

_CSS = """
:root {
  --bg: #0c0f16; --panel: #151a25; --panel-2: #1c2231; --border: #2a3347;
  --text: #e9eef8; --muted: #9aa5bc; --accent: #7aa2ff; --ok: #34d399;
  --warn: #fbbf24; --changed: #f59e0b; --paper: #faf8f4;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
.topbar { position: sticky; top: 0; z-index: 20; background: rgba(12,15,22,.94); backdrop-filter: blur(8px); border-bottom: 1px solid var(--border); padding: 10px 20px; display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 14px; }
.pill { display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; border: 1px solid var(--border); background: var(--panel-2); }
.pill.ok { color: var(--ok); border-color: rgba(52,211,153,.4); background: rgba(52,211,153,.12); }
.pill.warn { color: var(--warn); border-color: rgba(251,191,36,.45); background: rgba(251,191,36,.14); }
.pill.accent { color: var(--accent); border-color: rgba(122,162,255,.4); background: rgba(122,162,255,.12); }
.nav-rail { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.nav-btn { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer; }
.nav-btn.active { background: var(--accent); color: #091021; border-color: var(--accent); }
.nav-btn.changed { border-color: var(--changed); box-shadow: 0 0 0 1px rgba(245,158,11,.35); }
.controls { display: flex; gap: 8px; align-items: center; }
.stage { max-width: 1180px; margin: 22px auto 64px; padding: 0 20px; }
.slide { display: none; background: var(--panel); border: 1px solid var(--border); border-radius: 16px; padding: 26px 28px; box-shadow: 0 18px 42px rgba(0,0,0,.35); }
.slide.active { display: block; }
body.grid-mode .stage { display: grid; grid-template-columns: repeat(auto-fit, minmax(520px, 1fr)); gap: 18px; max-width: 1520px; }
body.grid-mode .slide { display: block; }
.slide-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid var(--border); flex-wrap: wrap; }
.eyebrow { text-transform: uppercase; letter-spacing: .1em; font-size: 11px; color: var(--accent); font-weight: 700; }
h1 { margin: 4px 0 6px; font-size: 28px; line-height: 1.2; }
h2 { margin: 4px 0 4px; font-size: 22px; line-height: 1.25; }
h3 { margin: 0 0 6px; font-size: 15px; }
.muted { color: var(--muted); font-size: 13px; }
.change-banner { background: rgba(245,158,11,.12); border: 1px solid rgba(245,158,11,.5); border-radius: 10px; padding: 10px 14px; margin-bottom: 16px; font-size: 13px; color: #fde68a; }
.grid { display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.card { background: var(--panel-2); border: 1px solid var(--border); border-radius: 12px; padding: 15px; }
.card.changed-card { border-color: rgba(245,158,11,.6); background: linear-gradient(180deg, rgba(245,158,11,.08), var(--panel-2)); }
.browser-frame { border: 1px solid var(--border); border-radius: 12px; overflow: hidden; background: var(--paper); margin-top: 12px; }
.browser-bar { background: #1d2434; color: #cbd5e1; padding: 7px 12px; display: flex; align-items: center; gap: 7px; font-size: 12px; }
.dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
.dot.r { background: #f87171; } .dot.y { background: #fbbf24; } .dot.g { background: #34d399; }
.url-box { background: #0e131e; padding: 2px 10px; border-radius: 6px; margin-left: 6px; flex: 1; font-family: ui-monospace, monospace; color: #94a3b8; }
iframe.sandbox-frame { width: 100%; border: 0; display: block; background: var(--paper); }
iframe.svg-frame { width: 100%; border: 1px solid var(--border); border-radius: 10px; display: block; background: #121722; }
table { width: 100%; border-collapse: collapse; font-size: 13px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
th, td { padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
th { background: #121722; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; }
tr:last-child td { border-bottom: none; }
ul.bullets { margin: 10px 0 0; padding-left: 18px; font-size: 14px; }
ul.bullets li { margin-bottom: 6px; }
.footer-bar { position: fixed; bottom: 0; left: 0; right: 0; background: rgba(12,15,22,.94); border-top: 1px solid var(--border); padding: 8px 20px; display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: var(--muted); }
"""

_JS = """
(function() {
  const slides = Array.from(document.querySelectorAll('.slide'));
  const btns = Array.from(document.querySelectorAll('.nav-btn[data-idx]'));
  const counter = document.getElementById('slide-counter');
  let cur = 0;
  function show(i) {
    if (!slides.length) return;
    cur = (i + slides.length) % slides.length;
    slides.forEach((s, idx) => s.classList.toggle('active', idx === cur));
    btns.forEach((b, idx) => b.classList.toggle('active', idx === cur));
    if (counter) counter.textContent = 'Slide ' + (cur + 1) + ' / ' + slides.length;
  }
  btns.forEach(b => b.addEventListener('click', () => {
    document.body.classList.remove('grid-mode');
    show(parseInt(b.dataset.idx, 10));
  }));
  const prev = document.getElementById('btn-prev');
  const next = document.getElementById('btn-next');
  const grid = document.getElementById('btn-grid');
  if (prev) prev.addEventListener('click', () => { document.body.classList.remove('grid-mode'); show(cur - 1); });
  if (next) next.addEventListener('click', () => { document.body.classList.remove('grid-mode'); show(cur + 1); });
  if (grid) grid.addEventListener('click', () => document.body.classList.toggle('grid-mode'));
  document.addEventListener('keydown', e => {
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (tag === 'BUTTON' && (e.key === ' ' || e.key === 'Enter')) return;
    if (e.key === 'ArrowRight' || e.key === ' ') { e.preventDefault(); document.body.classList.remove('grid-mode'); show(cur + 1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); document.body.classList.remove('grid-mode'); show(cur - 1); }
    else if (e.key === 'g' || e.key === 'G') { document.body.classList.toggle('grid-mode'); }
  });
  show(0);
})();
"""

_STR_KEYS = ("nav_label", "eyebrow", "title", "subtitle", "mvp_tag", "status", "diagram_svg", "screen_url", "mockup_html")
_INT_KEYS = ("diagram_height", "mockup_height")


def _now_utc() -> str:
    return datetime.now(UTC).isoformat()


def _esc(val: object, default: str = "") -> str:
    return html.escape(default if val is None else str(val), quote=True)


def _srcdoc(body_html: str, *, bg: str = "#faf8f4", center: bool = False) -> str:
    style = f"margin:0;background:{bg}" + (";display:flex;align-items:center;justify-content:center;min-height:100vh" if center else "")
    doc = (
        "<!doctype html><html><head>"
        f"<meta http-equiv='Content-Security-Policy' content=\"{_IFRAME_CSP}\">"
        f"</head><body style='{style}'>{body_html}</body></html>"
    )
    return html.escape(doc, quote=True)


_INT_DEFAULTS = {"diagram_height": 260, "mockup_height": 460}


def _card_content(card: dict[str, Any]) -> tuple[str, str, str]:
    return (str(card.get("tag") or ""), str(card.get("title") or ""), str(card.get("body") or ""))


def _coerce_cards(raw_cards: Any, *, version: int, prev_cards: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], bool]:
    """Validate cards and derive each card's updated_in_version purely by diffing (tag, title, body)."""
    if not isinstance(raw_cards, list):
        raise TypeError("cards_must_be_list")
    prev_list = prev_cards or []
    prev_by_content = {_card_content(c): int(c.get("updated_in_version") or 1) for c in prev_list if isinstance(c, dict)}
    out: list[dict[str, Any]] = []
    for c in raw_cards:
        if not isinstance(c, dict):
            raise TypeError("each_card_must_be_object")
        key = _card_content(c)
        card_ver = prev_by_content.get(key, version)
        out.append({"tag": key[0], "title": key[1], "body": key[2], "updated_in_version": card_ver})
    changed = [_card_content(c) for c in out] != [_card_content(c) for c in prev_list if isinstance(c, dict)]
    return out, changed


def _coerce_bullets(raw_bullets: Any) -> list[str]:
    if not isinstance(raw_bullets, list):
        raise TypeError("bullets_must_be_list")
    return [str(b) for b in raw_bullets]


def _coerce_int(val: Any, name: str, *, default: int) -> int:
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        try:
            coerced = int(val)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid_int_{name}") from exc
    else:
        coerced = val
    if coerced < 80 or coerced > 2000:
        raise ValueError(f"out_of_range_{name}")
    return coerced


@contextmanager
def _deck_lock(path: Path) -> Iterator[None]:
    lp = path.with_suffix(path.suffix + ".lock")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_text(path: Path, text: str, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_p = Path(tmp_name)
    closed = False
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            closed = True
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_p, path)
    except BaseException:
        if not closed:
            os.close(fd)
        tmp_p.unlink(missing_ok=True)
        raise


def init_deck(seed: dict[str, Any]) -> dict[str, Any]:
    """Create a v1 Living Product Vision Deck contract from a validated seed."""
    if not isinstance(seed, dict):
        raise TypeError("seed_must_be_object")
    prog = str(seed.get("program") or "").strip().upper()
    title = str(seed.get("title") or "").strip()
    raw_slides = seed.get("slides")
    if not prog or not title or not isinstance(raw_slides, list) or not raw_slides:
        raise ValueError("deck_seed_requires_program_title_and_slides")
    slides: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, sl in enumerate(raw_slides, 1):
        if not isinstance(sl, dict):
            raise TypeError(f"invalid_slide_at_{idx}")
        sid = str(sl.get("id") or f"slide-{idx:02d}").strip()
        if not sid or sid in seen_ids:
            raise ValueError(f"duplicate_or_empty_slide_id:{sid}")
        seen_ids.add(sid)
        slides.append({
            "id": sid,
            "nav_label": str(sl.get("nav_label") or f"{idx}. {str(sl.get('title') or sid)[:18]}"),
            "eyebrow": str(sl.get("eyebrow") or ""),
            "title": str(sl.get("title") or sid),
            "subtitle": str(sl.get("subtitle") or ""),
            "mvp_tag": str(sl.get("mvp_tag") or ""),
            "status": str(sl.get("status") or "planned"),
            "bullets": _coerce_bullets(sl.get("bullets") or []),
            "cards": _coerce_cards(sl.get("cards") or [], version=1)[0],
            "diagram_svg": str(sl.get("diagram_svg") or ""),
            "diagram_height": _coerce_int(sl.get("diagram_height"), "diagram_height", default=260),
            "screen_url": str(sl.get("screen_url") or ""),
            "mockup_html": str(sl.get("mockup_html") or ""),
            "mockup_height": _coerce_int(sl.get("mockup_height"), "mockup_height", default=460),
            "change_note": "",
            "introduced_version": 1,
            "updated_in_version": 1,
        })
    return {
        "schema_version": 1,
        "program": prog,
        "title": title,
        "tagline": str(seed.get("tagline") or ""),
        "non_goals": [str(x) for x in (seed.get("non_goals") or [])],
        "version": 1,
        "current_sprint_label": str(seed.get("current_sprint_label") or "Pre-Sprint 1"),
        "created_at": _now_utc(),
        "updated_at": _now_utc(),
        "slides": slides,
        "revisions": [
            {
                "version": 1,
                "sprint_label": str(seed.get("current_sprint_label") or "Initial Vision"),
                "summary": "Initial Big-Picture Product Vision Deck baseline (v1).",
                "changes": [],
                "timestamp_utc": _now_utc(),
            }
        ],
    }


def revise_deck(
    deck: dict[str, Any],
    *,
    sprint_label: str,
    summary: str,
    changes: list[dict[str, Any]],
    slide_updates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate completely on a copy before mutating; derive UPDATED badges from real diffs only."""
    if not sprint_label.strip() or not summary.strip():
        raise ValueError("revision_requires_sprint_label_and_summary")
    if not isinstance(changes, list):
        raise TypeError("changes_must_be_list")
    if slide_updates is not None and not isinstance(slide_updates, dict):
        raise TypeError("slide_updates_must_be_object")

    work = copy.deepcopy(deck)
    new_ver = int(work.get("version") or 1) + 1
    slides_by_id = {str(s["id"]): s for s in work["slides"]}

    # Validate & normalize explicit changes first (zero silent skips or unknown slide_id typos).
    norm_changes: list[dict[str, str]] = []
    explicit_change_slides: set[str] = set()
    for ch in changes:
        if not isinstance(ch, dict):
            raise TypeError("each_change_must_be_object")
        sid = str(ch.get("slide_id") or "").strip()
        if sid and sid not in slides_by_id:
            raise ValueError(f"unknown_slide_id_in_changes:{sid}")
        reason = str(ch.get("reason") or "").strip()
        if not reason:
            raise ValueError("each_change_requires_reason")
        norm_changes.append({
            "slide_id": sid, "before": str(ch.get("before") or ""),
            "after": str(ch.get("after") or ""), "reason": reason,
        })
        if sid:
            explicit_change_slides.add(sid)

    # Validate & apply slide_updates only when values actually differ.
    touched_slides: set[str] = set()
    explicit_notes: dict[str, str] = {}
    for sid, patch in (slide_updates or {}).items():
        if sid not in slides_by_id:
            raise ValueError(f"unknown_slide_id:{sid}")
        if not isinstance(patch, dict):
            raise TypeError(f"invalid_slide_patch:{sid}")
        target = slides_by_id[sid]
        changed_fields: list[str] = []
        for k in _STR_KEYS:
            if k in patch:
                new_val = str(patch[k] or "")
                if target.get(k) != new_val:
                    target[k] = new_val
                    changed_fields.append(k)
        for k in _INT_KEYS:
            if k in patch:
                new_int = _coerce_int(patch[k], k, default=_INT_DEFAULTS[k])
                if target.get(k) != new_int:
                    target[k] = new_int
                    changed_fields.append(k)
        if "bullets" in patch:
            new_b = _coerce_bullets(patch["bullets"])
            if target.get("bullets") != new_b:
                target["bullets"] = new_b
                changed_fields.append("bullets")
        if "cards" in patch:
            new_c, cards_changed = _coerce_cards(patch["cards"], version=new_ver, prev_cards=target.get("cards"))
            if cards_changed:
                target["cards"] = new_c
                changed_fields.append("cards")
        if patch.get("change_note") and (changed_fields or sid in explicit_change_slides):
            explicit_notes[sid] = str(patch["change_note"]).strip()
        if changed_fields:
            touched_slides.add(sid)
            if sid not in explicit_change_slides:
                norm_changes.append({
                    "slide_id": sid, "before": "",
                    "after": f"Updated fields: {', '.join(changed_fields)}",
                    "reason": explicit_notes.get(sid) or summary.strip(),
                })

    if not norm_changes and not touched_slides:
        raise ValueError("revision_has_no_effective_changes")

    # Clear stale change notes on all touched/referenced slides before applying current version notes.
    all_updated = touched_slides | explicit_change_slides
    for sid in all_updated:
        sl = slides_by_id[sid]
        sl["updated_in_version"] = new_ver
        sl["change_note"] = explicit_notes.get(sid, "")
        if not sl["change_note"]:
            first = next((c for c in norm_changes if c["slide_id"] == sid), None)
            if first:
                sl["change_note"] = f"{first['before']} → {first['after']} ({first['reason']})" if first["before"] else f"{first['after']} ({first['reason']})"

    work["version"] = new_ver
    work["current_sprint_label"] = sprint_label.strip()
    work["updated_at"] = _now_utc()
    work.setdefault("revisions", []).append({
        "version": new_ver,
        "sprint_label": sprint_label.strip(),
        "summary": summary.strip(),
        "changes": norm_changes,
        "timestamp_utc": _now_utc(),
    })
    # Commit validated copy back into caller's dict in place.
    deck.clear()
    deck.update(work)
    return deck


def render_deck_html(deck: dict[str, Any]) -> str:
    """Render a self-contained interactive HTML5 slide deck with version-scoped change highlights."""
    ver = int(deck.get("version") or 1)
    slides = list(deck.get("slides") or [])
    revs = list(deck.get("revisions") or [])
    nav_btns: list[str] = []
    slide_divs: list[str] = []

    for idx, sl in enumerate(slides):
        is_changed = ver > 1 and int(sl.get("updated_in_version") or 1) == ver
        cls_btn = "nav-btn changed" if is_changed else "nav-btn"
        dot_txt = " ★" if is_changed else ""
        nav_btns.append(f'<button class="{cls_btn}" data-idx="{idx}">{_esc(sl.get("nav_label") or sl.get("id"))}{dot_txt}</button>')

        pills = []
        if sl.get("mvp_tag"):
            pills.append(f'<span class="pill accent">{_esc(sl["mvp_tag"])}</span>')
        st = str(sl.get("status") or "planned").lower()
        st_tone = "ok" if st in ("shipped", "done", "verified") else ("warn" if st in ("next", "in_progress", "active") else "")
        pills.append(f'<span class="pill {st_tone}">{_esc(st.upper())}</span>')
        if is_changed:
            pills.append(f'<span class="pill warn">UPDATED IN v{ver}</span>')

        body_parts: list[str] = []
        if is_changed and sl.get("change_note"):
            body_parts.append(f'<div class="change-banner"><strong>Changed in v{ver} ({_esc(deck.get("current_sprint_label"))}):</strong> {_esc(sl["change_note"])}</div>')

        if sl.get("cards"):
            c_html = []
            for c in sl["cards"]:
                c_changed = ver > 1 and int(c.get("updated_in_version") or 1) == ver
                c_cls = "card changed-card" if c_changed else "card"
                c_badge = f' <span class="pill warn">UPDATED v{ver}</span>' if c_changed else ""
                c_tag = f'<div class="eyebrow">{_esc(c.get("tag"))}</div>' if c.get("tag") else ""
                c_html.append(f'<div class="{c_cls}">{c_tag}<h3>{_esc(c.get("title"))}{c_badge}</h3><p class="muted" style="margin:0">{_esc(c.get("body"))}</p></div>')
            body_parts.append(f'<div class="grid">{"".join(c_html)}</div>')

        if sl.get("bullets"):
            li = "".join(f"<li>{_esc(b)}</li>" for b in sl["bullets"])
            body_parts.append(f'<ul class="bullets">{li}</ul>')

        if sl.get("diagram_svg"):
            dh = _coerce_int(sl.get("diagram_height"), "diagram_height", default=260)
            body_parts.append(
                f'<div style="margin-top:14px"><iframe class="svg-frame" sandbox="" srcdoc="{_srcdoc(str(sl["diagram_svg"]), bg="#121722", center=True)}" '
                f'title="{_esc(sl.get("title"), "Diagram")}" style="height:{dh}px"></iframe></div>'
            )

        if sl.get("mockup_html"):
            mh = _coerce_int(sl.get("mockup_height"), "mockup_height", default=460)
            surl = _esc(sl.get("screen_url") or "/")
            body_parts.append(
                f'<div class="browser-frame"><div class="browser-bar"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>'
                f'<span class="url-box">{surl}</span></div>'
                f'<iframe class="sandbox-frame" sandbox="" srcdoc="{_srcdoc(str(sl["mockup_html"]))}" '
                f'title="{_esc(sl.get("title"), "Mockup")}" style="height:{mh}px"></iframe></div>'
            )

        slide_divs.append(
            f'<section class="slide" data-slide-id="{_esc(sl["id"])}">'
            f'<div class="slide-head"><div><div class="eyebrow">{_esc(sl.get("eyebrow") or deck["program"])}</div>'
            f'<h2>{_esc(sl.get("title"))}</h2><div class="muted">{_esc(sl.get("subtitle"))}</div></div>'
            f'<div style="display:flex;gap:6px;flex-wrap:wrap">{"".join(pills)}</div></div>'
            f'{"".join(body_parts)}</section>'
        )

    evo_idx = len(slides)
    nav_btns.append(f'<button class="nav-btn{" changed" if ver > 1 else ""}" data-idx="{evo_idx}">Evolution Log (v{ver})</button>')
    rev_rows: list[str] = []
    for rv in reversed(revs):
        rver = int(rv.get("version") or 1)
        ch_list = rv.get("changes") or []
        if ch_list:
            ch_html = "".join(
                f'<div style="margin-bottom:8px"><strong>[{_esc(c.get("slide_id") or "roadmap")}]</strong> '
                f'{("Before: " + _esc(c["before"]) + " &rarr; ") if c.get("before") else ""}'
                f'<strong>After:</strong> {_esc(c.get("after"))}<br><span class="muted">Why: {_esc(c.get("reason"))}</span></div>'
                for c in ch_list
            )
        elif rver == 1:
            ch_html = '<span class="muted">Baseline product vision established.</span>'
        else:
            ch_html = '<span class="muted">(No field-level diff recorded.)</span>'
        rev_rows.append(
            f'<tr><td><span class="pill accent">v{rver}</span></td>'
            f'<td><strong>{_esc(rv.get("sprint_label"))}</strong><br><span class="muted">{_esc(str(rv.get("timestamp_utc") or "")[:19])}Z</span></td>'
            f'<td>{_esc(rv.get("summary"))}</td><td>{ch_html}</td></tr>'
        )
    non_goals_html = ""
    if deck.get("non_goals"):
        ng = "".join(f"<li>{_esc(x)}</li>" for x in deck["non_goals"])
        non_goals_html = f'<div class="card" style="margin-top:16px"><div class="eyebrow">Explicit Boundaries (What This App Will NOT Do)</div><ul class="bullets">{ng}</ul></div>'

    slide_divs.append(
        '<section class="slide" data-slide-id="evolution-log">'
        '<div class="slide-head"><div><div class="eyebrow">Living Vision Changelog</div>'
        f'<h2>How the Big Picture Evolved (v1 &rarr; v{ver})</h2>'
        '<div class="muted">Every human decision and post-sprint discovery that changed the backlog or final UX is logged here so you always know what you are signing off on.</div></div>'
        f'<div><span class="pill warn">Version v{ver} · {_esc(deck.get("current_sprint_label"))}</span></div></div>'
        f'<table><thead><tr><th>Ver</th><th>Milestone</th><th>Summary</th><th>Changes (Before &rarr; After &amp; Why)</th></tr></thead><tbody>{"".join(rev_rows)}</tbody></table>'
        f'{non_goals_html}</section>'
    )

    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{_esc(deck['title'])} — Living Vision Deck v{ver}</title><style>{_CSS}</style></head><body>"
        f"<div class='topbar'><div class='brand'><span>{_esc(deck['title'])}</span>"
        f"<span class='pill warn'>Living Deck v{ver}</span><span class='pill accent'>{_esc(deck.get('current_sprint_label'))}</span></div>"
        f"<div class='nav-rail'>{''.join(nav_btns)}</div>"
        f"<div class='controls'><button class='nav-btn' id='btn-prev'>&larr; Prev</button>"
        f"<button class='nav-btn' id='btn-next'>Next &rarr;</button>"
        f"<button class='nav-btn' id='btn-grid'>Overview Grid (G)</button></div></div>"
        f"<main class='stage'>{''.join(slide_divs)}</main>"
        f"<div class='footer-bar'><span id='slide-counter'>Slide 1 / {len(slide_divs)}</span>"
        f"<span>Use &larr; / &rarr; keys or click any slide tab · Press G for full-deck overview · SovWorks Living Vision Deck (Poteto P7 &amp; P11)</span></div>"
        f"<script>{_JS}</script></body></html>"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sov-product-deck")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Create v1 Living Product Vision Deck JSON + HTML5 slide deck")
    p_init.add_argument("--seed", required=True)
    p_init.add_argument("--deck-out", required=True)
    p_init.add_argument("--html-out", required=True)
    p_init.add_argument("--overwrite", action="store_true")

    p_rev = sub.add_parser("revise", help="Increment deck vN -> vN+1 with highlighted sprint/negotiation changes")
    p_rev.add_argument("--deck", required=True)
    p_rev.add_argument("--sprint-label", required=True)
    p_rev.add_argument("--summary", required=True)
    p_rev.add_argument("--revision-json", required=True, help="JSON with changes[] and optional slide_updates{}")
    p_rev.add_argument("--html-out", required=True)

    p_ren = sub.add_parser("render", help="Re-render HTML5 slide deck from an existing deck JSON")
    p_ren.add_argument("--deck", required=True)
    p_ren.add_argument("--html-out", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "init":
        dpath, hpath = Path(args.deck_out), Path(args.html_out)
        seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
        deck = init_deck(seed)
        rendered = render_deck_html(deck)
        with _deck_lock(dpath):
            if dpath.exists() and not args.overwrite:
                raise FileExistsError(f"deck_already_exists:{dpath}")
            _atomic_write_text(hpath, rendered)
            _atomic_write_text(dpath, json.dumps(deck, indent=2) + "\n")
        print(json.dumps({"ok": True, "deck": args.deck_out, "html": args.html_out, "version": deck["version"], "slides": len(deck["slides"]) + 1}))
        return 0

    if args.cmd == "revise":
        dpath, hpath = Path(args.deck), Path(args.html_out)
        rev_data = json.loads(Path(args.revision_json).read_text(encoding="utf-8"))
        if not isinstance(rev_data, dict):
            raise TypeError("revision_json_must_be_object")
        with _deck_lock(dpath):
            deck = json.loads(dpath.read_text(encoding="utf-8"))
            revise_deck(
                deck,
                sprint_label=args.sprint_label,
                summary=args.summary,
                changes=rev_data.get("changes") or [],
                slide_updates=rev_data.get("slide_updates"),
            )
            rendered = render_deck_html(deck)
            _atomic_write_text(hpath, rendered)
            _atomic_write_text(dpath, json.dumps(deck, indent=2) + "\n")
        print(json.dumps({"ok": True, "deck": args.deck, "html": args.html_out, "version": deck["version"], "revisions": len(deck["revisions"])}))
        return 0

    dpath, hpath = Path(args.deck), Path(args.html_out)
    with _deck_lock(dpath):
        deck = json.loads(dpath.read_text(encoding="utf-8"))
        rendered = render_deck_html(deck)
        _atomic_write_text(hpath, rendered)
    print(json.dumps({"ok": True, "html": args.html_out, "version": deck["version"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
