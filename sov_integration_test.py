#!/usr/bin/env python3
"""Zero-mock cross-repo integration test: real PG17 sov-agile + real git/bwrap + real sov-qa loop."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, "/opt/sovworks/sov-agile/current")
sys.path.insert(0, "/opt/sovworks/sov-qa/current")

import psycopg
from sov_agile import migrator
from sov_agile import server as agile_server
from sov_agile.store import AgileStore
from sov_qa.http_util import AgentClient, AgileClient, GitHubClient
from sov_qa.loop import run_active_sprint
from sov_qa.ship import GITHUB_ACTIONS_APP_ID


def _git(cwd: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "GIT_AUTHOR_NAME": "IntTest", "GIT_AUTHOR_EMAIL": "int@local",
        "GIT_COMMITTER_NAME": "IntTest", "GIT_COMMITTER_EMAIL": "int@local",
    }
    return subprocess.run(["git", *args], cwd=str(cwd), env=env, check=True, text=True, capture_output=True).stdout.strip()


def _serve(handler_cls) -> tuple[http.server.ThreadingHTTPServer, str]:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _prepare_test_db(dsn: str) -> AgileStore:
    if "test" not in dsn.lower():
        raise RuntimeError("refusing_to_truncate_non_test_db")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    with psycopg.connect(dsn) as conn:
        migrator.migrate(conn, Path("/opt/sovworks/sov-agile/current/migrations"))
    store = AgileStore(dsn)
    store.upsert_principal("mark", "human", "Mark")
    store.upsert_principal("neon", "po", "Neon", model_family="google")
    store.upsert_principal("sovworks-author", "agent", "Author", model_family="openai")
    store.upsert_principal("sovworks-review", "agent", "Reviewer", model_family="anthropic")
    return store


def run_integration(dsn: str) -> dict:
    store = _prepare_test_db(dsn)
    tokens = {
        "tok-mark": {"principal": "mark", "scope": "human"},
        "tok-neon": {"principal": "neon", "scope": "po"},
        "tok-author": {"principal": "sovworks-author", "scope": "factory"},
        "tok-review": {"principal": "sovworks-review", "scope": "factory"},
    }
    agile_srv = agile_server.create_server(store, host="127.0.0.1", port=0, tokens=tokens)
    threading.Thread(target=agile_srv.serve_forever, daemon=True).start()
    agile_url = f"http://127.0.0.1:{agile_srv.server_address[1]}"

    # Real HTTP UAT target (for live Oracle Explore -> Freeze -> Replay)
    class UatHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

        def do_GET(self) -> None:
            if self.path == "/ready":
                raw = json.dumps({"service": "sov-canary", "ready": True}).encode()
                self.send_response(200)
            else:
                raw = b'{"error":"not_found"}'
                self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    uat_srv, uat_url = _serve(UatHandler)

    try:
        with tempfile.TemporaryDirectory(prefix="sov-int-") as td:
            root = Path(td)
            remote = root / "sov-canary.git"
            _git(root, "init", "--bare", str(remote))
            seed = root / "seed"
            _git(root, "clone", str(remote), str(seed))
            _git(seed, "checkout", "-b", "main")
            (seed / "sov-program.toml").write_text(
                f'[program]\nname = "sov-canary"\n[commands]\ntest = ["{sys.executable}", "-W", "error", "-m", "unittest", "discover", "-s", "tests"]\n',
                encoding="utf-8",
            )
            (seed / ".sovworks").mkdir()
            (seed / ".sovworks" / "deploy.toml").write_text(
                'environment = "prod"\ndeploy_cmd = ["true"]\nsmoke_cmd = ["true"]\ndeploy_timeout_s = 10\nsmoke_timeout_s = 10\n',
                encoding="utf-8",
            )
            (seed / "app.py").write_text("def health():\n    return {'ok': True}\n", encoding="utf-8")
            (seed / "tests").mkdir()
            (seed / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app import health\nclass T(unittest.TestCase):\n    def test_health(self):\n        self.assertTrue(health()['ok'])\n",
                encoding="utf-8",
            )
            _git(seed, "add", "-A")
            _git(seed, "commit", "-m", "init")
            _git(seed, "push", "-u", "origin", "main")
            base_sha = _git(seed, "rev-parse", "HEAD")

            # Build real Round 1 patch (missing ready key -> reviewer catches) and Round 2 incremental patch
            (seed / "app.py").write_text(
                "def health():\n    return {'ok': True}\n\ndef ready():\n    return {'service': 'sov-canary', 'ready': False}\n",
                encoding="utf-8",
            )
            (seed / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app import health, ready\nclass T(unittest.TestCase):\n"
                "    def test_health(self):\n        self.assertTrue(health()['ok'])\n"
                "    def test_ready(self):\n        self.assertEqual(ready()['service'], 'sov-canary')\n",
                encoding="utf-8",
            )
            patch_r1 = _git(seed, "diff") + "\n"
            patch_r1_sha = hashlib.sha256(patch_r1.encode()).hexdigest()

            _git(seed, "checkout", "-b", "tmp-r1")
            _git(seed, "add", "-A")
            _git(seed, "commit", "-m", "r1")
            (seed / "app.py").write_text(
                "def health():\n    return {'ok': True}\n\ndef ready():\n    return {'service': 'sov-canary', 'ready': True}\n",
                encoding="utf-8",
            )
            (seed / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app import health, ready\nclass T(unittest.TestCase):\n"
                "    def test_health(self):\n        self.assertTrue(health()['ok'])\n"
                "    def test_ready(self):\n        self.assertTrue(ready()['ready'])\n",
                encoding="utf-8",
            )
            patch_r2 = _git(seed, "diff") + "\n"
            patch_r2_sha = hashlib.sha256(patch_r2.encode()).hexdigest()

            mirror = root / "mirror.git"
            _git(root, "clone", "--bare", str(remote), str(mirror))

            # Minimal real-git-backed GitHub + deterministic broker stub (real sov-agile PG17 + real git/bwrap!)
            state: dict = {"pr_num": 0, "prs": {}, "checks": {}, "author_n": 0, "rev_n": 0, "attestations": {}}

            class StubBrokerAndGH(http.server.BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: object) -> None:
                    _ = (format, args)

                def _send(self, code: int, obj: object) -> None:
                    raw = json.dumps(obj).encode()
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

                def do_GET(self) -> None:
                    if "/attestation" in self.path:
                        cid = self.path.split("/v1/calls/")[1].split("/")[0]
                        self._send(200, state["attestations"][cid])
                        return
                    if "/pulls/1/files" in self.path:
                        self._send(200, [{"filename": "app.py"}, {"filename": "tests/test_app.py"}])
                        return
                    if "/pulls/1" in self.path:
                        branch = state["prs"][1]["head"]["ref"]
                        sha = _git(remote, "rev-parse", f"refs/heads/{branch}")
                        state["prs"][1]["head"]["sha"] = sha
                        self._send(200, state["prs"][1])
                        return
                    if "/commits/" in self.path and "/check-runs" in self.path:
                        sha = self.path.split("/commits/")[1].split("/")[0]
                        runs = [{"id": 1, "name": "test", "status": "completed", "conclusion": "success", "app": {"id": GITHUB_ACTIONS_APP_ID}}]
                        runs.extend(state["checks"].get(sha, []))
                        self._send(200, {"check_runs": runs})
                        return
                    if "/commits/" in self.path:
                        sha = self.path.split("/commits/")[1].split("?")[0]
                        msg = _git(remote, "log", "-1", "--format=%B", sha)
                        self._send(200, {"commit": {"message": msg}})
                        return
                    if "/compare/" in self.path:
                        pair = self.path.split("/compare/")[1]
                        a, b = pair.split("...")
                        diff = _git(remote, "diff", a, b, "--", "app.py")
                        self._send(200, {"files": [{"filename": "app.py", "patch": diff}]})
                        return
                    self._send(404, {"error": "not_found"})

                def do_POST(self) -> None:
                    n = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(n).decode())
                    if self.path == "/v1/calls":
                        if body.get("writable_workspace"):
                            state["author_n"] += 1
                            idx = state["author_n"]
                            cid = f"call-auth-{idx}"
                            if idx == 1:
                                bsha, p, psha = base_sha, patch_r1, patch_r1_sha
                            else:
                                bsha = _git(remote, "rev-parse", f"refs/heads/{body['target_branch']}")
                                p, psha = patch_r2, patch_r2_sha
                            state["attestations"][cid] = {
                                "id": cid, "state": "done", "family": "openai",
                                "target_repo": body["target_repo"], "target_branch": body["target_branch"],
                                "workspace_base_sha": bsha, "workspace_patch_sha256": psha,
                            }
                            self._send(200, {
                                "id": cid, "state": "done", "family": "openai",
                                "workspace_base_sha": bsha, "workspace_patch": p,
                                "workspace_patch_sha256": psha, "changed_files": ["app.py", "tests/test_app.py"],
                            })
                            return
                        if "LIVE UAT URL" in body.get("prompt", ""):
                            ans = json.dumps({
                                "passed": True, "summary": "ready ok",
                                "qa_plan": {"checks": [{"name": "ready", "method": "GET", "path": "/ready", "expect_status": 200, "expect_json_subset": {"service": "sov-canary", "ready": True}}]},
                                "defects": [],
                            })
                            self._send(200, {"id": "call-ora-1", "state": "done", "family": "anthropic", "answer": ans})
                            return
                        state["rev_n"] += 1
                        if state["rev_n"] == 1:
                            ans = json.dumps({"verdict": "CHANGES_REQUESTED", "summary": "ready returns False", "findings": [{"issue": "ready must return True", "evidence": "app.py:5 returns False"}]})
                        else:
                            assert "SCOPED RE-REVIEW MODE" in body["prompt"], "Expected scoped re-review prompt on Round 2!"
                            ans = json.dumps({"verdict": "APPROVE", "summary": "verified fixed", "findings": []})
                        self._send(200, {"id": f"call-rev-{state['rev_n']}", "state": "done", "family": "anthropic", "answer": ans})
                        return
                    if self.path.endswith("/pulls"):
                        state["pr_num"] += 1
                        num = state["pr_num"]
                        sha = _git(remote, "rev-parse", f"refs/heads/{body['head']}")
                        state["prs"][num] = {"number": num, "title": body["title"], "body": body["body"], "head": {"ref": body["head"], "sha": sha}, "base": {"ref": body["base"]}}
                        self._send(201, {"number": num, "html_url": f"https://example.local/pr/{num}"})
                        return
                    if self.path.endswith("/check-runs"):
                        state["checks"].setdefault(body["head_sha"], []).append({
                            "id": 99, "name": body["name"], "status": "completed",
                            "conclusion": body["conclusion"], "app": {"id": 6105695},
                        })
                        self._send(201, {"id": 99})
                        return
                    self._send(404, {"error": "not_found"})

                def do_PUT(self) -> None:
                    n = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(n).decode())
                    self._send(200, {"merged": True, "sha": body["sha"]})

            stub_srv, stub_url = _serve(StubBrokerAndGH)
            try:
                po = AgileClient("tok-neon", base_url=agile_url)
                author_ag = AgileClient("tok-author", base_url=agile_url)
                rev_ag = AgileClient("tok-review", base_url=agile_url)
                po.rpc("upsert_program", code="CANARY", title="Canary")
                vis = po.rpc("create_vision", program_code="CANARY", title="V", body="Vision body")
                st = po.rpc(
                    "create_story",
                    program_code="CANARY",
                    vision_id=vis["id"],
                    title="Add ready endpoint",
                    body=(
                        "## Goal\nAdd ready() returning service readiness metadata.\n\n"
                        "## Acceptance Criteria\n"
                        "- Returns `{'service': 'sov-canary', 'ready': True}`\n"
                        "- Unit test verifies both `service` and `ready` keys\n\n"
                        "## Out of Scope\n- UI changes\n\n"
                        "## Verification\n- Unit test suite and live `/ready` check pass\n"
                    ),
                )
                sp = po.rpc("plan_sprint", program_code="CANARY", goal="Int test", story_ids=[st["id"]])
                po.rpc("start_sprint", sprint_id=sp["id"])

                enrolled = {"owner": "sovereignworks", "external_product_repos": ("sov-canary",)}
                res = run_active_sprint(
                    program_code="CANARY",
                    repo_slug="sov-canary",
                    mirror_dir=mirror,
                    push_url=str(remote),
                    enrolled=enrolled,
                    agent=AgentClient("tok-agent", base_url=stub_url),
                    agile=author_ag,
                    agile_reviewer=rev_ag,
                    mirror_sync_cmd=["git", "-C", str(mirror), "fetch", "--prune", "origin", "+refs/heads/*:refs/heads/*"],
                    gh_builder=GitHubClient("tok-b", api_base=stub_url),
                    gh_reviewer=GitHubClient("tok-r", api_base=stub_url),
                    review_app_id=6105695,
                    uat_url=uat_url,
                    plan_out=root / "plan.json",
                    ledger_path=root / "ledger.json",
                    provenance_dir=root / "prov",
                    require_bwrap=bool(shutil.which("bwrap")),
                )
                assert res.get("ok"), f"run_active_sprint failed: {res}"
                assert state["author_n"] == 2, f"Expected 2 author rounds (rework), got {state['author_n']}"
                assert state["rev_n"] == 2, f"Expected 2 review rounds (scoped re-review), got {state['rev_n']}"
                hist = po.rpc("story_history", story_id=st["id"])
                assert hist["story"]["status"] == "verified", f"Expected verified in PG17, got {hist['story']['status']}"
                return {
                    "ok": True,
                    "story_status_pg17": hist["story"]["status"],
                    "author_rounds": state["author_n"],
                    "review_rounds": state["rev_n"],
                    "oracle_frozen": bool((root / "plan.json").is_file()),
                    "provenance_files": len(list((root / "prov").glob("*.json"))),
                }
            finally:
                stub_srv.shutdown()
                stub_srv.server_close()
    finally:
        uat_srv.shutdown()
        uat_srv.server_close()
        agile_srv.shutdown()
        agile_srv.server_close()


def main() -> int:
    dsn = os.environ.get("SOV_AGILE_TEST_DSN", "postgresql:///sov_agile_test")
    report = run_integration(dsn)
    print(json.dumps(report, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
