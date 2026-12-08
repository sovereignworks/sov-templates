#!/usr/bin/env python3
"""Living Oracle Contract lifecycle CLI: init (Pre-Sprint HTML5) -> evaluate/amend (Build) -> after-action (Post-Sprint HTML5)."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from sov_sprint_bundle import render_bundle

VALID_ACTIONS = frozenset({"add", "amend", "deprecate"})
VALID_DIRECTIONS = frozenset({"added", "tightened", "relaxed", "deprecated"})
REVIEW_REQUIRED_DIRECTIONS = frozenset({"relaxed", "deprecated"})


def _now_utc() -> str:
    return datetime.now(UTC).isoformat()


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_contract(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "oracles" not in data or "amendments" not in data:
        raise ValueError("invalid_living_oracle_contract")
    return data


def init_contract(
    *,
    program: str,
    sprint_id: str,
    title: str,
    subtitle: str,
    stories: list[dict],
    oracles: list[dict],
    screens: list[dict] | None = None,
    callouts: list[dict] | None = None,
    uat_url: str = "",
) -> dict:
    """Create a version 1 Living Oracle Contract ready for Pre-Sprint human approval."""
    normalized_oracles = []
    for idx, orc in enumerate(oracles, 1):
        oid = str(orc.get("id") or f"ORC-{idx:02d}")
        normalized_oracles.append({
            "id": oid,
            "story_code": str(orc.get("story_code") or ""),
            "name": str(orc.get("name") or oid),
            "kind": str(orc.get("kind") or "http"),
            "detail": str(orc.get("detail") or ""),
            "check": orc.get("check"),
            "status": "active",
            "introduced_version": 1,
            "last_modified_version": 1,
        })
    return {
        "schema_version": 1,
        "program": program,
        "sprint_id": sprint_id,
        "title": title,
        "subtitle": subtitle,
        "uat_url": uat_url,
        "version": 1,
        "status": "proposed",
        "created_at": _now_utc(),
        "stories": stories,
        "screens": screens or [],
        "callouts": callouts or [],
        "oracles": normalized_oracles,
        "amendments": [],
        "evaluations": [],
    }


def apply_amendment(
    contract: dict,
    *,
    oracle_id: str,
    action: str,
    direction: str,
    reason: str,
    evidence: str,
    after: dict | None = None,
    proposed_by: str = "oracle",
    sha: str = "",
) -> dict:
    """Apply an auditable, anti-gaming amendment to a Living Oracle Contract.

    Any relaxation or deprecation is NEVER silent: it sets needs_human_review=True and preserves
    the exact before/after state for the After-Action Report.
    """
    act = action.strip().lower()
    dirn = direction.strip().lower()
    if act not in VALID_ACTIONS:
        raise ValueError(f"invalid_amendment_action:{act}")
    if dirn not in VALID_DIRECTIONS:
        raise ValueError(f"invalid_amendment_direction:{dirn}")
    if not reason.strip() or not evidence.strip():
        raise ValueError("amendment_requires_reason_and_evidence")
    if act == "deprecate" and dirn != "deprecated":
        dirn = "deprecated"
    if act == "add" and dirn != "added":
        dirn = "added"

    from_ver = int(contract.get("version") or 1)
    to_ver = from_ver + 1
    oracles = contract["oracles"]
    existing = next((o for o in oracles if o.get("id") == oracle_id), None)

    before_snapshot: dict | None = None
    if act == "add":
        if existing is not None:
            raise ValueError(f"oracle_id_already_exists:{oracle_id}")
        if not isinstance(after, dict):
            raise ValueError("add_amendment_requires_after_object")
        new_orc = {
            "id": oracle_id,
            "story_code": str(after.get("story_code") or ""),
            "name": str(after.get("name") or oracle_id),
            "kind": str(after.get("kind") or "http"),
            "detail": str(after.get("detail") or ""),
            "check": after.get("check"),
            "status": "active",
            "introduced_version": to_ver,
            "last_modified_version": to_ver,
        }
        oracles.append(new_orc)
        after_snapshot: dict | str = {k: new_orc[k] for k in ("name", "detail", "check") if new_orc.get(k) is not None}
    elif act == "amend":
        if existing is None:
            raise ValueError(f"oracle_id_not_found:{oracle_id}")
        if not isinstance(after, dict):
            raise ValueError("amend_requires_after_object")
        before_snapshot = {k: existing.get(k) for k in ("name", "detail", "check", "status")}
        for key in ("name", "detail", "check", "kind", "story_code"):
            if key in after:
                existing[key] = after[key]
        existing["last_modified_version"] = to_ver
        after_snapshot = {k: existing.get(k) for k in ("name", "detail", "check", "status")}
    else:  # deprecate
        if existing is None:
            raise ValueError(f"oracle_id_not_found:{oracle_id}")
        before_snapshot = {k: existing.get(k) for k in ("name", "detail", "check", "status")}
        existing["status"] = "deprecated"
        existing["last_modified_version"] = to_ver
        after_snapshot = {"status": "deprecated"}

    needs_review = dirn in REVIEW_REQUIRED_DIRECTIONS
    record = {
        "amendment_id": f"AMD-{len(contract['amendments']) + 1:03d}",
        "oracle_id": oracle_id,
        "action": act,
        "direction": dirn,
        "from_version": from_ver,
        "to_version": to_ver,
        "before": before_snapshot,
        "after": after_snapshot,
        "reason": reason.strip(),
        "evidence": evidence.strip(),
        "proposed_by": proposed_by,
        "sha": sha,
        "needs_human_review": needs_review,
        "timestamp_utc": _now_utc(),
    }
    contract["amendments"].append(record)
    contract["version"] = to_ver
    return record


def evaluate_contract_http(
    contract: dict,
    *,
    uat_url: str,
    uat_auth_file: str | Path | None = None,
    sha: str = "",
) -> dict:
    """Evaluate all active HTTP checks in a Living Oracle Contract against live UAT (0 LLM tokens)."""
    sys.path.insert(0, "/opt/sovworks/sov-qa/current")
    from sov_qa.oracle import load_uat_auth, replay_qa_plan

    uat_auth = load_uat_auth(uat_auth_file) if uat_auth_file else None
    http_checks = []
    id_by_name: dict[str, str] = {}
    for orc in contract["oracles"]:
        if orc.get("status") != "active":
            continue
        chk = orc.get("check")
        if isinstance(chk, dict) and chk.get("path"):
            name = str(chk.get("name") or orc["id"])
            http_checks.append({**chk, "name": name})
            id_by_name[name] = orc["id"]
    rep = replay_qa_plan({"checks": http_checks}, uat_url, uat_auth=uat_auth) if http_checks else {"ok": True, "total": 0, "results": []}
    for r in rep.get("results") or []:
        r["oracle_id"] = id_by_name.get(str(r.get("name") or ""), "")
    ev = {
        "evaluated_at": _now_utc(),
        "contract_version": contract["version"],
        "uat_url": uat_url,
        "sha": sha,
        "ok": rep["ok"],
        "total": rep["total"],
        "results": rep["results"],
    }
    contract.setdefault("evaluations", []).append(ev)
    return ev


def _render_pre_spec(contract: dict) -> dict:
    return {
        "mode": "pre",
        "title": contract["title"],
        "subtitle": contract["subtitle"],
        "pills": [
            {"label": f"Sprint {contract['sprint_id'][:8]} · Living Oracle v{contract['version']}", "tone": "warn"},
            {"label": f"{len(contract['stories'])} Stories · {len(contract['oracles'])} Expected Oracles", "tone": ""},
            {"label": f"UAT: {contract.get('uat_url') or 'sov-apps'}", "tone": "ok"},
        ],
        "screens": contract.get("screens") or [],
        "stories": contract.get("stories") or [],
        "oracle_checks": [
            {"name": f"{o['id']} · {o['name']}", "detail": o["detail"]}
            for o in contract["oracles"]
            if o.get("status") == "active"
        ],
        "callouts": contract.get("callouts") or [],
    }


def _render_after_action_spec(
    contract: dict,
    *,
    post_screens: list[dict] | None = None,
    extra_checks: list[dict] | None = None,
    stories_override: list[dict] | None = None,
    extra_callouts: list[dict] | None = None,
) -> dict:
    latest_eval = (contract.get("evaluations") or [None])[-1]
    res_by_id = {str(r.get("oracle_id") or ""): r for r in ((latest_eval or {}).get("results") or [])}
    checks = []
    for orc in contract["oracles"]:
        oid = orc["id"]
        st = orc.get("status")
        if st == "deprecated":
            checks.append({"name": f"{oid} · {orc['name']} (DEPRECATED)", "detail": orc["detail"], "ok": False})
            continue
        ev_r = res_by_id.get(oid)
        if ev_r is not None:
            errs = "; ".join(ev_r.get("errors") or [])
            suffix = f" [HTTP {ev_r.get('status')}]" + (f" ({errs})" if errs else "")
            checks.append({"name": f"{oid} · {orc['name']}", "detail": orc["detail"] + suffix, "ok": ev_r.get("ok") is True})
    checks.extend(extra_checks or [])

    amendments = contract.get("amendments") or []
    needs_signoff = sum(1 for a in amendments if a.get("needs_human_review") is True)
    passed_count = sum(1 for c in checks if c.get("ok") is True)
    pills = [
        {"label": f"Sprint {contract['sprint_id'][:8]} · After-Action Report", "tone": "ok" if passed_count == len(checks) and checks else "warn"},
        {"label": f"Living Oracle v1 → v{contract['version']} ({len(amendments)} amendments)", "tone": "warn" if needs_signoff else "ok"},
        {"label": f"Checks: {passed_count}/{len(checks)} PASS", "tone": "ok" if passed_count == len(checks) and checks else "bad"},
    ]
    if needs_signoff:
        pills.append({"label": f"{needs_signoff} Amendment(s) Need Sign-Off", "tone": "warn"})
    return {
        "mode": "post",
        "title": f"{contract['title']} — After-Action Report",
        "subtitle": contract["subtitle"],
        "pills": pills,
        "screens": post_screens or [],
        "stories": stories_override or contract.get("stories") or [],
        "oracle_checks": checks,
        "oracle_amendments": amendments,
        "callouts": (contract.get("callouts") or []) + (extra_callouts or []),
    }


def _fetch_agile_stories(agile_url: str, token_file: str, sprint_id: str) -> list[dict]:
    token = Path(token_file).read_text(encoding="utf-8").strip()
    req = urllib.request.Request(
        f"{agile_url.rstrip('/')}/v1/rpc",
        data=json.dumps({"schema_version": 1, "op": "list_sprint_stories", "args": {"sprint_id": sprint_id}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError):
        return []
    return list(data.get("result") or []) if isinstance(data, dict) and data.get("ok") else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sov-living-oracle")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Create v1 Living Oracle Contract + Pre-Sprint HTML5 Explainer")
    p_init.add_argument("--seed", required=True, help="Seed JSON with program, sprint_id, title, subtitle, stories, oracles, screens")
    p_init.add_argument("--contract-out", required=True)
    p_init.add_argument("--html-out", required=True)
    p_init.add_argument("--agile-url", default="http://127.0.0.1:18780")
    p_init.add_argument("--agile-token-file")

    p_am = sub.add_parser("amend", help="Record an auditable amendment (add/amend/deprecate) on a Living Oracle Contract")
    p_am.add_argument("--contract", required=True)
    p_am.add_argument("--oracle-id", required=True)
    p_am.add_argument("--action", required=True, choices=sorted(VALID_ACTIONS))
    p_am.add_argument("--direction", required=True, choices=sorted(VALID_DIRECTIONS))
    p_am.add_argument("--reason", required=True)
    p_am.add_argument("--evidence", required=True)
    p_am.add_argument("--after-json", help="JSON object describing new/updated oracle fields")
    p_am.add_argument("--proposed-by", default="oracle")
    p_am.add_argument("--sha", default="")

    p_ev = sub.add_parser("evaluate", help="Run 0-token HTTP evaluation of active Living Oracles against live UAT")
    p_ev.add_argument("--contract", required=True)
    p_ev.add_argument("--uat-url", required=True)
    p_ev.add_argument("--uat-auth-file")
    p_ev.add_argument("--sha", default="")

    p_aa = sub.add_parser("after-action", help="Render Post-Sprint HTML5 After-Action Report with Expected vs Actual & Oracle Amendments")
    p_aa.add_argument("--contract", required=True)
    p_aa.add_argument("--html-out", required=True)
    p_aa.add_argument("--evidence-json", help="Optional JSON with post_screens, extra_checks, stories, callouts")
    p_aa.add_argument("--evidence-root", help="Directory root containing screenshots")

    args = parser.parse_args(argv)
    if args.cmd == "init":
        seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
        stories = seed.get("stories") or []
        if not stories and args.agile_token_file and seed.get("sprint_id"):
            raw_stories = _fetch_agile_stories(args.agile_url, args.agile_token_file, seed["sprint_id"])
            stories = [{"code": s["id"][:8], "title": s.get("title", ""), "status": s.get("status", "planned"), "pr_sha": "-"} for s in raw_stories]
        contract = init_contract(
            program=seed["program"], sprint_id=seed["sprint_id"], title=seed["title"],
            subtitle=seed.get("subtitle", ""), stories=stories, oracles=seed.get("oracles") or [],
            screens=seed.get("screens") or [], callouts=seed.get("callouts") or [], uat_url=seed.get("uat_url", ""),
        )
        _atomic_write_json(Path(args.contract_out), contract)
        out_html = Path(args.html_out)
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(render_bundle(_render_pre_spec(contract)), encoding="utf-8")
        print(json.dumps({"ok": True, "contract": args.contract_out, "html": args.html_out, "version": contract["version"], "oracles": len(contract["oracles"])}))
        return 0

    if args.cmd == "amend":
        cpath = Path(args.contract)
        contract = load_contract(cpath)
        after = json.loads(args.after_json) if args.after_json else None
        rec = apply_amendment(
            contract, oracle_id=args.oracle_id, action=args.action, direction=args.direction,
            reason=args.reason, evidence=args.evidence, after=after, proposed_by=args.proposed_by, sha=args.sha,
        )
        _atomic_write_json(cpath, contract)
        print(json.dumps({"ok": True, "version": contract["version"], "amendment": rec}, indent=2))
        return 0

    if args.cmd == "evaluate":
        cpath = Path(args.contract)
        contract = load_contract(cpath)
        ev = evaluate_contract_http(contract, uat_url=args.uat_url, uat_auth_file=args.uat_auth_file, sha=args.sha)
        _atomic_write_json(cpath, contract)
        print(json.dumps(ev, indent=2))
        return 0 if ev["ok"] else 1

    cpath = Path(args.contract)
    contract = load_contract(cpath)
    extra = json.loads(Path(args.evidence_json).read_text(encoding="utf-8")) if args.evidence_json else {}
    spec = _render_after_action_spec(
        contract,
        post_screens=extra.get("post_screens"),
        extra_checks=extra.get("extra_checks"),
        stories_override=extra.get("stories"),
        extra_callouts=extra.get("callouts"),
    )
    ev_root = Path(args.evidence_root) if args.evidence_root else None
    out_html = Path(args.html_out)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(render_bundle(spec, evidence_root=ev_root), encoding="utf-8")
    print(json.dumps({"ok": True, "html": args.html_out, "version": contract["version"], "amendments": len(contract["amendments"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
