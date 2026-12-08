#!/usr/bin/env python3
"""Repeatable beginning-to-end SovWorks Gen 5.1 pipeline smoke/acceptance runner.

Modes:
  --mode local : Fast (~3s), zero-mock local integration test (PG17 + bwrap + git + rework + oracle).
  --mode live  : Full 8-stage live run against sovereignworks/sov-canary on http://sov-apps:8089:
                 Vision -> backlog -> breakdown -> audit -> [human start] -> loop -> close -> sprint-review -> metrics.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SOV_QA_DIR = "/opt/sovworks/sov-qa/current"


def _agile_rpc(url: str, token_file: str, op: str, args: dict) -> dict:
    tok = Path(token_file).read_text(encoding="utf-8").strip()
    body = json.dumps({"schema_version": 1, "op": op, "args": args}).encode("utf-8")
    req = urllib.request.Request(
        url.rstrip("/") + "/v1/rpc",
        data=body,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(f"agile_rpc_failed:{op}:{data}")
    return data["result"]


def _run_cmd(cmd: list[str], *, env_extra: dict[str, str] | None = None, timeout_s: float = 600.0) -> dict:
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    t0 = time.monotonic()
    proc = subprocess.run(cmd, env=env, text=True, capture_output=True, check=False, timeout=timeout_s)
    elapsed = round(time.monotonic() - t0, 1)
    parsed = None
    out = (proc.stdout or "").strip()
    if out:
        try:
            parsed = json.loads(out)
        except ValueError:
            parsed = None
    return {
        "rc": proc.returncode,
        "elapsed_s": elapsed,
        "json": parsed,
        "stdout_tail": out[-800:],
        "stderr_tail": (proc.stderr or "").strip()[-800:],
    }


def _default_vision(program: str, endpoint: str) -> str:
    ep = endpoint if endpoint.startswith("/") else "/" + endpoint
    return (
        f"# Vision: Trivial E2E Smoke ({program})\n\n"
        f"## Scope (Strictly 1 MVP, 1 Tiny Story)\n"
        f"1. **GET {ep}**: Returns HTTP 200 JSON `{{\"ok\": true, \"endpoint\": \"{ep}\", \"service\": \"sov-canary\", \"sha\": \"<resolved_sha>\"}}` "
        f"with `Content-Type: application/json`.\n\n"
        f"## Non-Goals\n"
        f"- No database, no authentication, no external dependencies, no changes to existing endpoint response schemas.\n\n"
        f"## Verification & Oracle\n"
        f"- Unit tests: `python3 -W error -m unittest discover -s tests -v`.\n"
        f"- Live UAT Oracle against `http://sov-apps:8089`: `GET {ep}` returns HTTP 200 JSON with `ok == true` and deployed `sha`.\n"
    )


def run_local() -> int:
    int_env = {"SOV_AGILE_TEST_DSN": os.environ.get("SOV_AGILE_TEST_DSN", "postgresql://sov_agile_test_admin:testpass@127.0.0.1:5432/sov_agile_test")}
    py = "/opt/sovworks/sov-agile/venv/bin/python" if Path("/opt/sovworks/sov-agile/venv/bin/python").is_file() else sys.executable
    t_int = _run_cmd([py, "/usr/local/bin/sov-integration-test"], env_extra=int_env, timeout_s=120.0)
    t_met = _run_cmd(["/usr/local/bin/sov-metrics"], timeout_s=30.0)
    report = {
        "mode": "local",
        "ok": t_int["rc"] == 0 and t_met["rc"] == 0,
        "integration_test": {"rc": t_int["rc"], "elapsed_s": t_int["elapsed_s"], "tail": t_int["stdout_tail"] or t_int["stderr_tail"]},
        "metrics_ok": t_met["rc"] == 0,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def run_live(args: argparse.Namespace) -> int:
    qa_env = {"PYTHONPATH": SOV_QA_DIR}
    stages: dict[str, dict] = {}
    program = args.program

    # Stage 1: Program + Vision (skip if --skip-seed and program already has a vision)
    if not args.skip_seed:
        _agile_rpc(args.agile_url, args.po_agile_token_file, "upsert_program", {"code": program, "title": f"E2E Smoke {program}"})
        body = Path(args.vision_file).read_text(encoding="utf-8") if args.vision_file else _default_vision(program, args.endpoint)
        vis = _agile_rpc(args.agile_url, args.po_agile_token_file, "create_vision", {"program_code": program, "title": f"{program} v1", "body": body})
        stages["stage_1_vision"] = {"ok": True, "vision_id": vis["id"]}

    # Stages 2, 4, 5: backlog -> breakdown -> audit
    for key, stage in (("stage_2_backlog", "backlog"), ("stage_4_breakdown", "breakdown"), ("stage_5_audit", "audit")):
        if args.skip_planning:
            continue
        res = _run_cmd(
            [
                sys.executable, "-m", "sov_qa.plan", stage,
                "--program", program, "--repo", args.repo,
                "--agent-token-file", args.po_agent_token_file,
                "--agile-token-file", args.po_agile_token_file,
                "--select-model", args.po_model,
                "--timeout-s", str(int(args.stage_timeout_s)),
            ],
            env_extra=qa_env,
            timeout_s=args.stage_timeout_s + 60.0,
        )
        ok = res["rc"] == 0 and bool((res["json"] or {}).get("ok"))
        stages[key] = {"ok": ok, "elapsed_s": res["elapsed_s"], "call_id": (res["json"] or {}).get("call_id"), "lint_failures": (res["json"] or {}).get("lint_failures", [])}
        if not ok:
            print(json.dumps({"mode": "live", "program": program, "ok": False, "failed_stage": key, "stages": stages, "detail": res}, indent=2))
            return 1

    sprints = _agile_rpc(args.agile_url, args.po_agile_token_file, "list_sprints", {"program_code": program})
    active = [s for s in sprints if s.get("status") == "active"]
    paused = [s for s in sprints if s.get("status") == "paused"]
    planned = [s for s in sprints if s.get("status") == "planned"]

    if not args.approve_start:
        report = {
            "mode": "live",
            "program": program,
            "ok": bool(planned or active),
            "awaiting_human_approval": True,
            "planned_sprints": [{"id": s["id"], "goal": s.get("goal")} for s in planned],
            "stages": stages,
        }
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1

    # Stage 6a: Human start/resume sprint
    if active:
        sprint_id = active[0]["id"]
    elif paused:
        sprint_id = paused[0]["id"]
        _agile_rpc(args.agile_url, args.human_agile_token_file, "resume_sprint", {"sprint_id": sprint_id, "reason": "e2e_smoke_resume"})
    elif planned:
        sprint_id = planned[0]["id"]
        _agile_rpc(args.agile_url, args.human_agile_token_file, "start_sprint", {"sprint_id": sprint_id})
    else:
        print(json.dumps({"mode": "live", "program": program, "ok": False, "error": "no_sprint_available", "stages": stages}, indent=2))
        return 1
    stages["stage_6a_start_sprint"] = {"ok": True, "sprint_id": sprint_id}

    # Stage 6b: Unattended sov_qa.loop
    loop_res = _run_cmd(
        [
            sys.executable, "-m", "sov_qa.loop",
            "--program", program, "--repo", args.repo,
            "--mirror-dir", args.mirror_dir, "--push-url", args.push_url,
            "--agent-token-file", args.author_agent_token_file,
            "--agile-token-file", args.author_agile_token_file,
            "--reviewer-agile-token-file", args.reviewer_agile_token_file,
            "--builder-github-token-file", args.builder_github_token_file,
            "--reviewer-github-token-file", args.reviewer_github_token_file,
            "--review-app-id", str(args.review_app_id),
            "--mirror-sync-cmd", args.mirror_sync_cmd,
            "--uat-url", args.uat_url,
            "--plan-out", args.plan_out,
            "--ledger-file", args.ledger_file,
            "--provenance-dir", args.provenance_dir,
            "--ci-check", args.ci_check,
            "--select-model", args.author_model,
        ],
        env_extra=qa_env,
        timeout_s=args.loop_timeout_s,
    )
    loop_ok = loop_res["rc"] == 0 and bool((loop_res["json"] or {}).get("ok"))
    stages["stage_6b_loop"] = {"ok": loop_ok, "elapsed_s": loop_res["elapsed_s"], "result": loop_res["json"] or loop_res["stdout_tail"]}
    if not loop_ok:
        print(json.dumps({"mode": "live", "program": program, "ok": False, "failed_stage": "stage_6b_loop", "stages": stages}, indent=2))
        return 1

    # Stage 7: close_sprint
    closed = _agile_rpc(args.agile_url, args.po_agile_token_file, "close_sprint", {"sprint_id": sprint_id})
    stages["stage_7_close_sprint"] = {"ok": closed.get("status") == "closed", "started_at": closed.get("started_at"), "closed_at": closed.get("closed_at")}

    # Stage 8: sprint-review + metrics
    rev_res = _run_cmd(
        [
            sys.executable, "-m", "sov_qa.plan", "sprint-review",
            "--program", program, "--repo", args.repo, "--sprint-id", sprint_id,
            "--agent-token-file", args.po_agent_token_file,
            "--agile-token-file", args.po_agile_token_file,
            "--select-model", args.po_model,
            "--timeout-s", str(int(args.stage_timeout_s)),
        ],
        env_extra=qa_env,
        timeout_s=args.stage_timeout_s + 60.0,
    )
    rev_ok = rev_res["rc"] == 0 and bool((rev_res["json"] or {}).get("ok"))
    stages["stage_8_sprint_review"] = {"ok": rev_ok, "elapsed_s": rev_res["elapsed_s"], "call_id": (rev_res["json"] or {}).get("call_id")}

    met_res = _run_cmd(["/usr/local/bin/sov-metrics"], timeout_s=30.0)
    stages["stage_8b_metrics"] = {"ok": met_res["rc"] == 0}

    overall = all(s.get("ok") for s in stages.values())
    print(json.dumps({"mode": "live", "program": program, "ok": overall, "stages": stages}, indent=2))
    return 0 if overall else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sov-e2e-smoke")
    p.add_argument("--mode", choices=("local", "live"), default="local")
    p.add_argument("--program", default="E2E_ECHO")
    p.add_argument("--repo", default="sovereignworks/sov-canary")
    p.add_argument("--endpoint", default="/ping")
    p.add_argument("--vision-file")
    p.add_argument("--skip-seed", action="store_true")
    p.add_argument("--skip-planning", action="store_true")
    p.add_argument("--approve-start", action="store_true")
    p.add_argument("--agile-url", default="http://127.0.0.1:18780")
    p.add_argument("--po-agent-token-file", default="/etc/sovworks/agent_token_po")
    p.add_argument("--po-agile-token-file", default="/etc/sovworks/agile_token_neon")
    p.add_argument("--human-agile-token-file", default="/etc/sovworks/agile_token_mark")
    p.add_argument("--author-agent-token-file", default="/etc/sovworks/agent_token_author")
    p.add_argument("--author-agile-token-file", default="/etc/sovworks/agile_token_author")
    p.add_argument("--reviewer-agile-token-file", default="/etc/sovworks/agile_token_review")
    p.add_argument("--builder-github-token-file", default="/etc/sovworks/github_token_author")
    p.add_argument("--reviewer-github-token-file", default="/etc/sovworks/github_token_review")
    p.add_argument("--mirror-dir", default="/var/lib/sovworks/mirrors/sov-canary.git")
    p.add_argument("--push-url", default="https://github.com/sovereignworks/sov-canary.git")
    p.add_argument("--mirror-sync-cmd", default="/usr/local/sbin/sov-mirror-sync")
    p.add_argument("--uat-url", default="http://sov-apps:8089")
    p.add_argument("--plan-out", default="/var/lib/sovworks/qa/plans/e2e-smoke.json")
    p.add_argument("--ledger-file", default="/var/lib/sovworks/qa/review_ledger_e2e_smoke.json")
    p.add_argument("--provenance-dir", default="/var/lib/sovworks/qa/provenance")
    p.add_argument("--review-app-id", type=int, default=6105695)
    p.add_argument("--ci-check", default="test")
    p.add_argument("--po-model", default="claude-opus-5-5")
    p.add_argument("--author-model", default="gpt-6.2-sol")
    p.add_argument("--stage-timeout-s", type=float, default=300.0)
    p.add_argument("--loop-timeout-s", type=float, default=600.0)
    args = p.parse_args(argv)
    return run_local() if args.mode == "local" else run_live(args)


if __name__ == "__main__":
    sys.exit(main())
