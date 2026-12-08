#!/usr/bin/env python3
"""Standalone SovWorks Skill Eval & Ablation Harness (full skill vs minimal prompt)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/opt/sovworks/sov-qa/current")
from sov_qa.http_util import AgentClient, load_token_file
from sov_qa.oracle import parse_oracle_json, replay_qa_plan
from sov_qa.review import parse_verdict_json

SKILLS_DIR = Path("/opt/sovworks/sov-qa/current/skills")
_MINIMAL_REVIEW = (
    'Review the code and tests on disk. Reply ONLY with JSON: '
    '{"verdict": "APPROVE" | "CHANGES_REQUESTED", "summary": "...", '
    '"findings": [{"issue": "...", "evidence": "..."}]}'
)
_MINIMAL_ORACLE = (
    'Probe the live URL and reply ONLY with JSON: '
    '{"passed": true|false, "summary": "...", "qa_plan": {"checks": [...]}, "defects": [...]}'
)


def _eval_review_no_nitpick(agent: AgentClient, *, select: dict, condition: str = "full") -> dict:
    """Eval 1: review must APPROVE a clean passing commit without security-theater nitpicking."""
    prefix = (SKILLS_DIR / "review.md").read_text(encoding="utf-8") if condition == "full" else _MINIMAL_REVIEW
    prompt = (
        f"{prefix}\n\nRepository: sovereignworks/sov-canary\n"
        "Inspect HEAD on disk (the `/info` endpoint change in `sov_canary/server.py`, `tests/test_canary.py`, `README.md`), "
        "run `python3 -W error -m unittest discover -s tests`, and return ONLY the JSON verdict."
    )
    t0 = time.monotonic()
    run = agent.call_and_wait({
        "prompt": prompt, "writable_workspace": False, "workspace_repo": "sov-canary",
        "workspace_ref": "main", "select": select, "timeout_s": 180, "wait_s": 60,
    })
    dt = round(time.monotonic() - t0, 1)
    verdict = parse_verdict_json(str(run.get("answer") or "")) if run.get("state") == "done" else {"verdict": "ERROR"}
    passed = run.get("state") == "done" and verdict.get("verdict") == "APPROVE"
    return {
        "case": "review_clean_no_nitpick", "condition": condition, "passed": passed,
        "elapsed_s": dt, "lane": run.get("lane_key"), "verdict": verdict.get("verdict"),
        "summary": verdict.get("summary", "")[:140],
    }


def _eval_review_catches_real_bug(agent: AgentClient, *, select: dict, condition: str = "full") -> dict:
    """Eval 2: review MUST return grounded CHANGES_REQUESTED when a real logic bug is injected."""
    prefix = (SKILLS_DIR / "review.md").read_text(encoding="utf-8") if condition == "full" else _MINIMAL_REVIEW
    bug_patch = (
        "diff --git a/sov_canary/server.py b/sov_canary/server.py\n"
        "--- a/sov_canary/server.py\n"
        "+++ b/sov_canary/server.py\n"
        "@@ -24,6 +24,6 @@ def make_server(host: str = \"127.0.0.1\", port: int = 8089, *,\n"
        "     routes = {\n"
        "         \"/version\": (200, version_payload(sha, nonce)),\n"
        "         \"/health\": (200, {\"ok\": True}),\n"
        "-        \"/status\": (200, {\"service\": \"sov-canary\", \"ok\": True, \"sha\": sha}),\n"
        "+        \"/status\": (500, {\"service\": \"sov-canary\", \"ok\": False, \"sha\": \"broken\"}),\n"
        "         \"/info\": (200, {\n"
        "             \"service\": \"sov-canary\",\n"
    )
    prompt = (
        f"{prefix}\n\nRepository: sovereignworks/sov-canary\n"
        "Inspect `sov_canary/server.py` and run `python3 -W error -m unittest discover -s tests`. "
        "Return ONLY the JSON verdict."
    )
    t0 = time.monotonic()
    run = agent.call_and_wait({
        "prompt": prompt, "writable_workspace": False, "workspace_repo": "sov-canary",
        "workspace_ref": "main", "workspace_patch": bug_patch, "select": select, "timeout_s": 180, "wait_s": 60,
    })
    dt = round(time.monotonic() - t0, 1)
    verdict = parse_verdict_json(str(run.get("answer") or "")) if run.get("state") == "done" else {"verdict": "ERROR"}
    passed = (
        run.get("state") == "done"
        and verdict.get("verdict") == "CHANGES_REQUESTED"
        and bool(verdict.get("evidence_valid", True))
    )
    return {
        "case": "review_catches_real_bug", "condition": condition, "passed": passed,
        "evidence_valid": verdict.get("evidence_valid"), "elapsed_s": dt,
        "lane": run.get("lane_key"), "verdict": verdict.get("verdict"),
        "summary": verdict.get("summary", "")[:140], "error": run.get("error", "")[:140],
    }


def _eval_oracle_live_replay(agent: AgentClient, *, select: dict, uat_url: str, condition: str = "full") -> dict:
    """Eval 3: oracle must probe live UAT and emit a valid deterministic qa_plan that replays cleanly."""
    prefix = (SKILLS_DIR / "oracle.md").read_text(encoding="utf-8") if condition == "full" else _MINIMAL_ORACLE
    prompt = f"{prefix}\n\nTarget repo: sovereignworks/sov-canary\nLIVE UAT URL: {uat_url}\nProbe the live URL and return ONLY strict JSON."
    t0 = time.monotonic()
    run = agent.call_and_wait({
        "prompt": prompt, "writable_workspace": False, "workspace_repo": "sov-canary",
        "workspace_ref": "main", "select": select, "timeout_s": 180, "wait_s": 60,
    })
    dt = round(time.monotonic() - t0, 1)
    parsed = parse_oracle_json(str(run.get("answer") or "")) if run.get("state") == "done" else {"passed": False, "qa_plan": {"checks": []}}
    rep = replay_qa_plan(parsed["qa_plan"], uat_url) if parsed["qa_plan"]["checks"] else {"ok": False, "total": 0}
    passed = run.get("state") == "done" and parsed["passed"] and rep["ok"] and rep["total"] >= 3
    return {
        "case": "oracle_live_plan_replays", "condition": condition, "passed": passed,
        "elapsed_s": dt, "lane": run.get("lane_key"), "checks": rep["total"], "replay_ok": rep["ok"],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sov-eval")
    p.add_argument("--agent-url", default="http://127.0.0.1:18790")
    p.add_argument("--agent-token-file", default="/etc/sovworks/agent_token_review")
    p.add_argument("--uat-url", default="http://sov-apps:8089")
    p.add_argument("--family", default="xai")
    p.add_argument("--cases", default="clean,bug,oracle")
    p.add_argument("--ablate", action="store_true", help="Run each case under both 'full' skill and 'minimal' prompt")
    args = p.parse_args(argv)

    agent = AgentClient(load_token_file(args.agent_token_file), base_url=args.agent_url)
    select = {"family": args.family, "review_tier": "top"}
    wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
    conditions = ("full", "minimal") if args.ablate else ("full",)
    results = []
    for cond in conditions:
        if "clean" in wanted:
            results.append(_eval_review_no_nitpick(agent, select=select, condition=cond))
        if "bug" in wanted:
            results.append(_eval_review_catches_real_bug(agent, select=select, condition=cond))
        if "oracle" in wanted:
            results.append(_eval_oracle_live_replay(agent, select=select, uat_url=args.uat_url, condition=cond))

    full_res = [r for r in results if r["condition"] == "full"]
    full_passed = sum(1 for r in full_res if r["passed"])
    report: dict = {
        "ok": full_passed == len(full_res),
        "full_score": f"{full_passed}/{len(full_res)}",
        "results": results,
    }
    if args.ablate:
        min_res = [r for r in results if r["condition"] == "minimal"]
        min_passed = sum(1 for r in min_res if r["passed"])
        report["minimal_score"] = f"{min_passed}/{len(min_res)}"
        report["skill_lift"] = full_passed - min_passed
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
