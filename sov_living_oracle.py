#!/usr/bin/env python3
"""Living Oracle Contract lifecycle CLI: init (Pre-Sprint HTML5) -> evaluate/amend (Build) -> after-action (Post-Sprint HTML5)."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sov_sprint_bundle import render_bundle

VALID_ACTIONS = frozenset({"add", "amend", "deprecate"})
VALID_DIRECTIONS = frozenset({"added", "tightened", "relaxed", "deprecated"})
MUTABLE_KEYS = ("name", "detail", "check", "kind", "story_code")
SNAPSHOT_KEYS = (*MUTABLE_KEYS, "status")


def _now_utc() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def _contract_lock(contract_path: Path):
    lock_path = contract_path.with_suffix(contract_path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_text(path: Path, text: str, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_json(path: Path, payload: dict) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2) + "\n")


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
    overview: dict | None = None,
    diagrams: list[dict] | None = None,
    callouts: list[dict] | None = None,
    uat_url: str = "",
) -> dict:
    """Create a version 1 Living Oracle Contract ready for Pre-Sprint human approval."""
    normalized_oracles = []
    seen_ids: set[str] = set()
    for idx, orc in enumerate(oracles, 1):
        oid = str(orc.get("id") or f"ORC-{idx:02d}")
        if oid in seen_ids:
            raise ValueError(f"duplicate_oracle_id:{oid}")
        seen_ids.add(oid)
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
        "overview": overview or {},
        "diagrams": diagrams or [],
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

    Anti-gaming rule: NEVER trust self-declared direction alone. Any `amend` or `deprecate`
    on an existing oracle (especially baseline v1 or any change to `check`) mechanically sets
    `needs_human_review=True` and snapshots the full mutable key set before and after.
    """
    act = action.strip().lower()
    dirn = direction.strip().lower()
    if act not in VALID_ACTIONS:
        raise ValueError(f"invalid_amendment_action:{act}")
    if dirn not in VALID_DIRECTIONS:
        raise ValueError(f"invalid_amendment_direction:{dirn}")
    if act == "amend" and dirn == "added":
        raise ValueError("amend_action_cannot_use_added_direction")
    if not reason.strip() or not evidence.strip():
        raise ValueError("amendment_requires_reason_and_evidence")
    if act == "deprecate":
        dirn = "deprecated"
    elif act == "add":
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
        after_snapshot: dict = {k: new_orc[k] for k in SNAPSHOT_KEYS}
        needs_review = False
    elif act == "amend":
        if existing is None:
            raise ValueError(f"oracle_id_not_found:{oracle_id}")
        if not isinstance(after, dict) or not any(k in after for k in MUTABLE_KEYS):
            raise ValueError("amend_requires_mutable_fields")
        before_snapshot = {k: existing.get(k) for k in SNAPSHOT_KEYS}
        for key in MUTABLE_KEYS:
            if key in after:
                existing[key] = after[key] if key == "check" else str(after[key] or "")
        existing["last_modified_version"] = to_ver
        after_snapshot = {k: existing.get(k) for k in SNAPSHOT_KEYS}
        # Any modification of an existing oracle mechanically requires human sign-off (cannot be bypassed by direction label).
        needs_review = True
    else:  # deprecate
        if existing is None:
            raise ValueError(f"oracle_id_not_found:{oracle_id}")
        before_snapshot = {k: existing.get(k) for k in SNAPSHOT_KEYS}
        existing["status"] = "deprecated"
        existing["last_modified_version"] = to_ver
        after_snapshot = {k: existing.get(k) for k in SNAPSHOT_KEYS}
        needs_review = True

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
    for orc in contract["oracles"]:
        if orc.get("status") != "active":
            continue
        chk = orc.get("check")
        if isinstance(chk, dict) and chk.get("path"):
            http_checks.append({**chk, "name": orc["id"]})
    if not http_checks:
        rep = {"ok": False, "total": 0, "results": []}
    else:
        rep = replay_qa_plan({"checks": http_checks}, uat_url, uat_auth=uat_auth)
    for r in rep.get("results") or []:
        r["oracle_id"] = str(r.get("name") or "")
    return {
        "evaluated_at": _now_utc(),
        "contract_version": contract["version"],
        "uat_url": uat_url,
        "sha": sha,
        "ok": rep["ok"],
        "total": rep["total"],
        "results": rep["results"],
    }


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
        "overview": contract.get("overview") or {},
        "diagrams": contract.get("diagrams") or [],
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
    cur_ver = int(contract.get("version") or 1)
    latest_eval = (contract.get("evaluations") or [None])[-1]
    eval_fresh = isinstance(latest_eval, dict) and latest_eval.get("contract_version") == cur_ver
    res_by_id = {str(r.get("oracle_id") or ""): r for r in ((latest_eval or {}).get("results") or [])} if eval_fresh else {}

    extra_by_prefix = {str(c.get("oracle_id") or ""): c for c in (extra_checks or []) if c.get("oracle_id")}
    checks = []
    for orc in contract["oracles"]:
        oid = orc["id"]
        if orc.get("status") == "deprecated":
            checks.append({"name": f"{oid} · {orc['name']} (DEPRECATED)", "detail": str(orc.get("detail") or ""), "ok": False})
            continue
        ev_r = res_by_id.get(oid)
        is_http_oracle = (orc.get("kind") == "http") or isinstance(orc.get("check"), dict)
        if ev_r is not None:
            errs = "; ".join(ev_r.get("errors") or [])
            suffix = f" [HTTP {ev_r.get('status')}]" + (f" ({errs})" if errs else "")
            checks.append({"name": f"{oid} · {orc['name']}", "detail": str(orc.get("detail") or "") + suffix, "ok": ev_r.get("ok") is True})
        elif (not is_http_oracle) and oid in extra_by_prefix:
            ec = extra_by_prefix[oid]
            checks.append({"name": f"{oid} · {orc['name']} [UI/E2E]", "detail": str(ec.get("detail") or orc.get("detail") or ""), "ok": ec.get("ok") is True})
        else:
            stale_note = "STALE (evaluated at older version)" if (latest_eval and not eval_fresh) else "NOT EVALUATED"
            checks.append({"name": f"{oid} · {orc['name']}", "detail": f"{orc.get('detail') or ''} [{stale_note} at v{cur_ver}]", "ok": False})

    for ec in extra_checks or []:
        if not ec.get("oracle_id"):
            checks.append(ec)

    amendments = contract.get("amendments") or []
    needs_signoff = sum(
        1 for a in amendments
        if (a.get("needs_human_review") is True)
        or str(a.get("action") or "").lower() in ("amend", "deprecate")
        or str(a.get("direction") or "").lower() in ("relaxed", "deprecated")
    )
    passed_count = sum(1 for c in checks if c.get("ok") is True)
    pills = [
        {"label": f"Sprint {contract['sprint_id'][:8]} · After-Action Report", "tone": "ok" if passed_count == len(checks) and checks else "warn"},
        {"label": f"Living Oracle v1 → v{cur_ver} ({len(amendments)} amendments)", "tone": "warn" if needs_signoff else "ok"},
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
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError("agile_list_sprint_stories_failed")
    return list(data.get("result") or [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sov-living-oracle")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Create v1 Living Oracle Contract + Pre-Sprint HTML5 Explainer")
    p_init.add_argument("--seed", required=True, help="Seed JSON with program, sprint_id, title, subtitle, stories, oracles, screens")
    p_init.add_argument("--contract-out", required=True)
    p_init.add_argument("--html-out", required=True)
    p_init.add_argument("--overwrite", action="store_true", help="Explicitly overwrite an existing contract file")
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
        cpath = Path(args.contract_out)
        seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
        stories = seed.get("stories") or []
        if not stories and args.agile_token_file and seed.get("sprint_id"):
            raw_stories = _fetch_agile_stories(args.agile_url, args.agile_token_file, seed["sprint_id"])
            stories = [{"code": str(s.get("id") or "")[:8], "title": str(s.get("title") or ""), "status": str(s.get("status") or "planned"), "pr_sha": "-"} for s in raw_stories]
        contract = init_contract(
            program=seed["program"], sprint_id=seed["sprint_id"], title=seed["title"],
            subtitle=seed.get("subtitle", ""), stories=stories, oracles=seed.get("oracles") or [],
            overview=seed.get("overview"), diagrams=seed.get("diagrams"),
            screens=seed.get("screens") or [], callouts=seed.get("callouts") or [], uat_url=seed.get("uat_url", ""),
        )
        with _contract_lock(cpath):
            if cpath.exists() and not args.overwrite:
                raise FileExistsError(f"contract_already_exists:{cpath}")
            _atomic_write_json(cpath, contract)
        _atomic_write_text(Path(args.html_out), render_bundle(_render_pre_spec(contract)))
        print(json.dumps({"ok": True, "contract": args.contract_out, "html": args.html_out, "version": contract["version"], "oracles": len(contract["oracles"])}))
        return 0

    if args.cmd == "amend":
        cpath = Path(args.contract)
        after = json.loads(args.after_json) if args.after_json else None
        with _contract_lock(cpath):
            contract = load_contract(cpath)
            rec = apply_amendment(
                contract, oracle_id=args.oracle_id, action=args.action, direction=args.direction,
                reason=args.reason, evidence=args.evidence, after=after, proposed_by=args.proposed_by, sha=args.sha,
            )
            _atomic_write_json(cpath, contract)
        print(json.dumps({"ok": True, "version": contract["version"], "amendment": rec}, indent=2))
        return 0

    if args.cmd == "evaluate":
        cpath = Path(args.contract)
        snapshot = load_contract(cpath)
        ev = evaluate_contract_http(snapshot, uat_url=args.uat_url, uat_auth_file=args.uat_auth_file, sha=args.sha)
        with _contract_lock(cpath):
            latest = load_contract(cpath)
            latest.setdefault("evaluations", []).append(ev)
            _atomic_write_json(cpath, latest)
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
    _atomic_write_text(Path(args.html_out), render_bundle(spec, evidence_root=ev_root))
    print(json.dumps({"ok": True, "html": args.html_out, "version": contract["version"], "amendments": len(contract["amendments"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
