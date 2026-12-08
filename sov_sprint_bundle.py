#!/usr/bin/env python3
"""Generate self-contained HTML5 Pre-Sprint Approval Explainers and Post-Sprint Expected-vs-Actual Evidence Bundles."""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path

_MAX_IMAGE_BYTES = 5 * 1024 * 1024

_CSS = """
:root {
  --bg: #0f1117; --panel: #171b24; --panel-2: #1f2533; --border: #2c3447;
  --text: #e8ecf5; --muted: #98a2b8; --accent: #7aa2ff; --ok: #34d399;
  --warn: #fbbf24; --bad: #f87171; --paper: #faf8f4; --ink: #1c1917;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }
.wrap { max-width: 1180px; margin: 0 auto; padding: 28px 22px 64px; }
header.hero { background: linear-gradient(135deg, #171d2c, #1b2236); border: 1px solid var(--border); border-radius: 16px; padding: 26px 28px; margin-bottom: 24px; }
.eyebrow { text-transform: uppercase; letter-spacing: .1em; font-size: 11px; color: var(--accent); font-weight: 700; }
h1 { margin: 6px 0 10px; font-size: 28px; line-height: 1.2; }
h2 { font-size: 19px; margin: 28px 0 12px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }
h3 { font-size: 15px; margin: 0 0 8px; }
.meta { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
.pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid var(--border); background: var(--panel-2); }
.pill.ok { color: var(--ok); border-color: rgba(52,211,153,.35); background: rgba(52,211,153,.1); }
.pill.warn { color: var(--warn); border-color: rgba(251,191,36,.35); background: rgba(251,191,36,.1); }
.pill.bad { color: var(--bad); border-color: rgba(248,113,113,.35); background: rgba(248,113,113,.1); }
.grid { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); }
.grid-2 { display: grid; gap: 18px; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); }
.card { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
.muted { color: var(--muted); font-size: 13px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; background: var(--panel); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; }
th { background: var(--panel-2); color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; }
tr:last-child td { border-bottom: none; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
pre { background: #0c0f14; border: 1px solid var(--border); padding: 12px; border-radius: 8px; overflow-x: auto; white-space: pre-wrap; }
.tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.tab-btn { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600; }
.tab-btn.active { background: var(--accent); color: #0c1020; border-color: var(--accent); }
.tab-panel { display: none; }
.tab-panel.active { display: block; }
.browser-frame { border: 1px solid var(--border); border-radius: 12px; overflow: hidden; background: var(--paper); color: var(--ink); box-shadow: 0 12px 32px rgba(0,0,0,.35); }
.browser-bar { background: #1e2433; color: #cbd5e1; padding: 8px 14px; display: flex; align-items: center; gap: 8px; font-size: 12px; }
.dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.dot.r { background: #f87171; } .dot.y { background: #fbbf24; } .dot.g { background: #34d399; }
.url-box { background: #0f131d; padding: 3px 10px; border-radius: 6px; margin-left: 8px; flex: 1; font-family: ui-monospace, monospace; color: #94a3b8; }
iframe.mock-frame { width: 100%; height: 480px; border: 0; display: block; background: var(--paper); }
.shot img { width: 100%; height: auto; display: block; border-radius: 8px; border: 1px solid var(--border); }
.check-list { list-style: none; padding: 0; margin: 0; }
.check-list li { padding: 7px 0; border-bottom: 1px solid var(--border); display: flex; gap: 10px; font-size: 13px; }
.check-list li:last-child { border-bottom: none; }
.badge-ok { color: var(--ok); font-weight: 700; }
.badge-bad { color: var(--bad); font-weight: 700; }
.badge-exp { color: var(--accent); font-weight: 700; }
footer { margin-top: 36px; text-align: center; color: var(--muted); font-size: 12px; }
"""

_JS = """
document.querySelectorAll('.tab-group').forEach(group => {
  const btns = group.querySelectorAll('.tab-btn');
  const panels = group.querySelectorAll('.tab-panel');
  btns.forEach(btn => btn.addEventListener('click', () => {
    const target = btn.dataset.tab;
    btns.forEach(b => b.classList.toggle('active', b === btn));
    panels.forEach(p => p.classList.toggle('active', p.dataset.panel === target));
  }));
});
"""


def _esc(val: object, default: str = "") -> str:
    if val is None:
        return html.escape(default, quote=True)
    return html.escape(str(val), quote=True)


def _embed_image(path: str | Path, *, evidence_root: Path | None = None) -> str:
    """Safely embed a verified PNG/JPEG regular non-symlink image within size/root bounds."""
    p = Path(path)
    if evidence_root is not None:
        root_res = evidence_root.resolve(strict=True)
        try:
            cand_res = p.resolve(strict=True)
        except OSError:
            return ""
        if not cand_res.is_relative_to(root_res):
            raise PermissionError(f"screenshot_outside_evidence_root:{p.name}")
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_size > _MAX_IMAGE_BYTES:
            os.close(fd)
            return ""
    except OSError:
        os.close(fd)
        return ""
    with os.fdopen(fd, "rb") as handle:
        raw = handle.read(_MAX_IMAGE_BYTES + 1)
    if len(raw) > _MAX_IMAGE_BYTES:
        return ""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    else:
        return ""
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_bundle(spec: dict, *, evidence_root: Path | None = None) -> str:
    """Render a self-contained HTML5 pre-sprint explainer or post-sprint expected-vs-actual evidence bundle."""
    mode = str(spec.get("mode") or "").strip().lower()
    if mode not in ("pre", "post"):
        raise ValueError(f"invalid_bundle_mode:{mode!r}")
    eyebrow = "Pre-Sprint Approval Explainer (Intent & Oracle Contract)" if mode == "pre" else "Post-Sprint Evidence Bundle (Expected vs. Actual)"
    title = _esc(spec.get("title"), "Sprint Bundle")
    subtitle = _esc(spec.get("subtitle"))
    pills = "".join(
        f'<span class="pill {_esc(p.get("tone"))}">{_esc(p.get("label"))}</span>'
        for p in (spec.get("pills") or [])
    )

    sections: list[str] = []

    overview = spec.get("overview")
    if isinstance(overview, dict) and (overview.get("summary") or overview.get("highlights")):
        hl_cards = "".join(
            f'<div class="card"><div class="eyebrow">{_esc(h.get("story"))}</div>'
            f'<h3 style="margin-top:4px">{_esc(h.get("headline"))}</h3>'
            f'<p class="muted" style="margin:0">{_esc(h.get("plain_english"))}</p></div>'
            for h in (overview.get("highlights") or [])
        )
        summary_p = f'<p style="font-size:15px;margin:0 0 14px">{_esc(overview.get("summary"))}</p>' if overview.get("summary") else ""
        sections.append(f'<h2>In Plain English: What This Sprint Does</h2>{summary_p}<div class="grid">{hl_cards}</div>')

    diagrams = spec.get("diagrams") or []
    if diagrams:
        dcards = []
        for d in diagrams:
            svg_doc = html.escape(
                "<!doctype html><html><head>"
                "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; img-src data:\">"
                "</head><body style='margin:0;background:#131722;display:flex;align-items:center;justify-content:center;min-height:100vh'>"
                f"{d.get('svg') or ''}</body></html>",
                quote=True,
            )
            h_px = int(d.get("height") or 240)
            dcards.append(
                f'<div class="card"><h3>{_esc(d.get("title"))}</h3>'
                f'<p class="muted" style="margin:0 0 10px">{_esc(d.get("caption"))}</p>'
                f'<iframe sandbox="" srcdoc="{svg_doc}" title="{_esc(d.get("title"), "Diagram")}" '
                f'style="width:100%;height:{h_px}px;border:1px solid var(--border);border-radius:8px;background:#131722"></iframe></div>'
            )
        sections.append(f'<h2>Visual Architecture &amp; User Flow</h2><div class="grid">{"".join(dcards)}</div>')

    screens = spec.get("screens") or []
    if screens:
        if mode == "pre":
            btns = []
            panels = []
            for idx, scr in enumerate(screens):
                act = " active" if idx == 0 else ""
                tid = f"scr_{idx}"
                btns.append(f'<button class="tab-btn{act}" data-tab="{tid}">{_esc(scr.get("name"), f"Screen {idx + 1}")}</button>')
                url = _esc(scr.get("url"), "http://sov-apps:8091/")
                caption = _esc(scr.get("caption"))
                srcdoc = html.escape(
                    "<!doctype html><html><head>"
                    "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; img-src data:\">"
                    f"</head><body style='margin:0'>{scr.get('mockup_html') or ''}</body></html>",
                    quote=True,
                )
                panels.append(
                    f'<div class="tab-panel{act}" data-panel="{tid}">'
                    f'<div class="browser-frame"><div class="browser-bar">'
                    f'<span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>'
                    f'<span class="url-box">{url}</span></div>'
                    f'<iframe class="mock-frame" sandbox="" srcdoc="{srcdoc}" title="{_esc(scr.get("name"), "Preview")}"></iframe></div>'
                    f'<p class="muted" style="margin-top:10px">{caption}</p></div>'
                )
            sections.append(
                "<h2>Visual UI Preview (What Will Be Built)</h2>"
                f'<div class="tab-group"><div class="tabs">{"".join(btns)}</div>{"".join(panels)}</div>'
            )
        else:
            cards = []
            for scr in screens:
                img_uri = _embed_image(scr["screenshot_path"], evidence_root=evidence_root) if scr.get("screenshot_path") else ""
                img_block = f'<div class="shot"><img src="{img_uri}" alt="{_esc(scr.get("name"))}"></div>' if img_uri else '<p class="muted">(screenshot not captured)</p>'
                exp_html = f'<p class="muted"><strong>Expected:</strong> {_esc(scr.get("expected"))}</p>' if scr.get("expected") is not None else ""
                act_html = f'<p class="muted"><strong>Actual:</strong> {_esc(scr.get("actual"))}</p>' if scr.get("actual") is not None else ""
                passed = (scr.get("passed") is True) and bool(img_uri)
                status_cls = "ok" if passed else "bad"
                status_lbl = "PASS" if passed else "FAIL"
                cards.append(
                    f'<div class="card"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">'
                    f'<h3>{_esc(scr.get("name"), "Screen")}</h3><span class="pill {status_cls}">{status_lbl}</span></div>'
                    f'{img_block}{exp_html}{act_html}</div>'
                )
            sections.append(f'<h2>Live Playwright Screenshots & Expected vs. Actual</h2><div class="grid-2">{"".join(cards)}</div>')

    stories = spec.get("stories") or []
    if stories:
        rows = []
        for st in stories:
            tone = "ok" if st.get("status") in ("verified", "done") else ("warn" if st.get("status") == "planned" else "")
            extra = _esc(st.get("evidence") if st.get("evidence") is not None else st.get("summary"))
            rows.append(
                f"<tr><td><code>{_esc(st.get('code'))}</code></td>"
                f"<td><strong>{_esc(st.get('title'))}</strong><div class='muted'>{extra}</div></td>"
                f"<td><span class='pill {tone}'>{_esc(st.get('status'))}</span></td>"
                f"<td><code>{_esc(st.get('pr_sha'), '-')}</code></td></tr>"
            )
        sections.append(
            "<h2>Sprint Stories & Scope</h2>"
            "<table><thead><tr><th>Story</th><th>Deliverable & Evidence</th><th>Status</th><th>PR / SHA</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
        )

    checks = spec.get("oracle_checks") or []
    if checks:
        items = []
        for chk in checks:
            if mode == "pre":
                badge = '<span class="badge-exp">[EXPECTED]</span>'
            else:
                ok_val = chk.get("ok") is True
                badge = '<span class="badge-ok">[PASS]</span>' if ok_val else '<span class="badge-bad">[FAIL]</span>'
            items.append(
                f"<li>{badge}<div><strong>{_esc(chk.get('name'))}</strong> — {_esc(chk.get('detail'))}</div></li>"
            )
        heading = "Expected Oracle Verification Contract (Post-Sprint Evaluator Checklist)" if mode == "pre" else "Deterministic Gate & Live Oracle Verification Results"
        sections.append(f'<h2>{heading}</h2><div class="card"><ul class="check-list">{"".join(items)}</ul></div>')

    amendments = spec.get("oracle_amendments") or []
    if amendments:
        arows = []
        for am in amendments:
            action = str(am.get("action") or "amend").lower()
            direction = str(am.get("direction") or ("deprecated" if action == "deprecate" else action)).lower()
            needs_review = (am.get("needs_human_review") is True) or direction in ("relaxed", "deprecated") or action in ("amend", "deprecate")
            tone = "bad" if direction == "deprecated" else ("warn" if needs_review else "ok")
            flag = '<span class="pill warn">NEEDS SIGN-OFF</span>' if needs_review else '<span class="pill ok">ADDED</span>'
            before_txt = json.dumps(am["before"], sort_keys=True) if isinstance(am.get("before"), (dict, list)) else str(am.get("before") or "—")
            after_txt = json.dumps(am["after"], sort_keys=True) if isinstance(am.get("after"), (dict, list)) else str(am.get("after") or "—")
            arows.append(
                f"<tr><td><code>{_esc(am.get('oracle_id'))}</code><div class='muted'>v{_esc(am.get('from_version'), '?')}→v{_esc(am.get('to_version'), '?')}</div></td>"
                f"<td><span class='pill {tone}'>{_esc(direction.upper())}</span><div style='margin-top:6px'>{flag}</div></td>"
                f"<td><strong>Before:</strong> <code>{_esc(before_txt)}</code><br><strong>After:</strong> <code>{_esc(after_txt)}</code></td>"
                f"<td><strong>{_esc(am.get('reason'))}</strong><div class='muted'>{_esc(am.get('evidence'))}</div></td></tr>"
            )
        sections.append(
            "<h2>Living Oracle Amendments (Changes During Build)</h2>"
            "<table><thead><tr><th>Oracle ID</th><th>Change &amp; Review</th><th>Before → After</th><th>Reason &amp; Evidence</th></tr></thead>"
            f"<tbody>{''.join(arows)}</tbody></table>"
        )

    callouts = spec.get("callouts") or []
    if callouts:
        cards = [
            f'<div class="card"><h3>{_esc(c.get("title"))}</h3>'
            f'<p class="muted">{_esc(c.get("body"))}</p>'
            + (f'<pre>{_esc(c["code"])}</pre>' if c.get("code") is not None else "")
            + "</div>"
            for c in callouts
        ]
        sections.append(f'<h2>Architecture, Statechart & Audit Notes</h2><div class="grid">{"".join(cards)}</div>')

    gen_at = _esc(spec.get("generated_at") or datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="eyebrow">{eyebrow}</div>
    <h1>{title}</h1>
    <p class="muted" style="margin:0;font-size:15px">{subtitle}</p>
    <div class="meta">{pills}</div>
  </header>
  {"".join(sections)}
  <footer>SovWorks Gen 5.1 · Poteto Principle #7 (Review by Artifact) · Generated {gen_at}</footer>
</div>
<script>{_JS}</script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sov-sprint-bundle")
    parser.add_argument("--spec", required=True, help="Input JSON spec describing the pre-sprint or post-sprint bundle")
    parser.add_argument("--out", required=True, help="Output self-contained HTML5 file path")
    parser.add_argument("--mode", choices=("pre", "post"), help="Optional override for spec mode")
    parser.add_argument("--evidence-root", help="Optional directory root that all screenshot_path entries must stay inside")
    args = parser.parse_args(argv)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    if args.mode:
        spec["mode"] = args.mode
    ev_root = Path(args.evidence_root) if args.evidence_root else None
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_bundle(spec, evidence_root=ev_root), encoding="utf-8")
    print(f"WROTE {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
