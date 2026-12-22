#!/usr/bin/env python3
"""One-step SovWorks project bootstrapper (local scaffold, safe rerun, smoke test, mocked remote)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.error import URLError
from urllib.request import urlopen

import sov_init_product

_REPO_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
_PROG_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,23}$")
_FORBIDDEN_REPOS = frozenset({
    "sov-qa", "sov-agent", "sov-agile", "sov-workflow", "sov-control",
    "gateway-checks", "sov-client", "sov-console", "sov-templates",
})
_TEMPLATES = ("python-service", "ts-web-game")


class RemoteSetupAdapter(Protocol):
    """Protocol for remote repository and enrollment setup (mocked in dev/test)."""

    mode: str

    def create_repo(self, *, org: str, repo: str, visibility: str) -> dict[str, Any]: ...

    def configure_ruleset(self, *, org: str, repo: str, branch: str, required_checks: tuple[str, ...]) -> dict[str, Any]: ...

    def enroll_product(self, *, repo: str, program: str, port: int) -> dict[str, Any]: ...


@dataclass
class MockRemoteSetup:
    """Offline mock remote adapter: records planned remote steps without touching GitHub or host state."""

    mode: str = "mock"
    actions: list[dict[str, Any]] = field(default_factory=list)

    def create_repo(self, *, org: str, repo: str, visibility: str) -> dict[str, Any]:
        rec = {"action": "create_repo", "org": org, "repo": repo, "visibility": visibility, "applied": False}
        self.actions.append(rec)
        return rec

    def configure_ruleset(self, *, org: str, repo: str, branch: str, required_checks: tuple[str, ...]) -> dict[str, Any]:
        rec = {
            "action": "configure_ruleset", "org": org, "repo": repo,
            "branch": branch, "required_checks": list(required_checks), "applied": False,
        }
        self.actions.append(rec)
        return rec

    def enroll_product(self, *, repo: str, program: str, port: int) -> dict[str, Any]:
        rec = {"action": "enroll_product", "repo": repo, "program": program, "port": port, "applied": False}
        self.actions.append(rec)
        return rec


def validate_project_inputs(
    *,
    repo: str,
    program: str | None = None,
    port: int = 8090,
    template: str = "python-service",
) -> tuple[str, str, int, str]:
    clean_repo = repo.strip() if isinstance(repo, str) else ""
    if not _REPO_RE.fullmatch(clean_repo) or clean_repo in _FORBIDDEN_REPOS:
        raise ValueError(f"invalid_or_forbidden_repo:{repo!r}")
    derived_prog = clean_repo.upper().replace("-", "_")[:24]
    clean_prog = (program.strip().upper() if isinstance(program, str) and program.strip() else derived_prog)
    if not _PROG_RE.fullmatch(clean_prog):
        raise ValueError(f"invalid_program:{program!r}")
    if isinstance(port, bool) or not isinstance(port, int) or not (1024 <= port <= 65535):
        raise ValueError(f"invalid_port:{port!r}")
    if template not in _TEMPLATES:
        raise ValueError(f"invalid_template:{template!r}")
    return clean_repo, clean_prog, port, template


def _copy_missing_files(stage_dir: Path, dest_dir: Path) -> tuple[list[str], list[str]]:
    created: list[str] = []
    preserved: list[str] = []
    dest_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(p for p in stage_dir.rglob("*") if p.is_file()):
        rel = src.relative_to(stage_dir)
        dst = dest_dir / rel
        if dst.exists():
            preserved.append(rel.as_posix())
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        created.append(rel.as_posix())
    return created, preserved


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True,
    )
    return res.stdout.strip()


def _ensure_local_git(dest_dir: Path, repo: str, created: list[str]) -> tuple[bool, str]:
    if (dest_dir / ".git").exists():
        head = _git(dest_dir, "rev-parse", "HEAD") if _has_head(dest_dir) else ""
        return False, head
    if not created:
        return False, ""
    _git(dest_dir, "init", "-b", "main")
    _git(dest_dir, "config", "user.name", "SovWorks Bootstrap")
    _git(dest_dir, "config", "user.email", "bootstrap@sovereignworks.local")
    _git(dest_dir, "add", "--", *created)
    _git(dest_dir, "commit", "-m", f"chore: bootstrap {repo} from sov-templates")
    return True, _git(dest_dir, "rev-parse", "HEAD")


def _has_head(dest_dir: Path) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=dest_dir, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )
    return proc.returncode == 0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_health(port: int, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    url = f"http://127.0.0.1:{port}/health"
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except (URLError, OSError):
            time.sleep(0.05)
    raise RuntimeError(f"smoke_server_failed_to_start:{url}")


def run_python_service_smoke(dest_dir: Path, *, repo: str, expected_sha: str) -> dict[str, Any]:
    """Start the generated service on an ephemeral loopback port and run health + scripts/smoke.sh."""
    pkg = repo.replace("-", "_")
    port = _free_port()
    env = {**os.environ, "PORT": str(port), "SOV_DEPLOY_SHA": expected_sha, "PYTHONPATH": str(dest_dir)}
    code = f"from {pkg}.server import create_server; create_server('127.0.0.1', {port}).serve_forever()"
    proc = subprocess.Popen(
        [sys.executable, "-c", code], cwd=dest_dir, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        health = _wait_health(port)
        with urlopen(f"http://127.0.0.1:{port}/status", timeout=3.0) as resp:
            status_body = json.loads(resp.read().decode("utf-8"))
        smoke = subprocess.run(
            ["bash", str(dest_dir / "scripts" / "smoke.sh"), expected_sha, f"http://127.0.0.1:{port}/version"],
            cwd=dest_dir, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10.0, check=True,
        )
        version_body = json.loads(smoke.stdout.strip())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3.0)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()
    return {"passed": True, "health": health, "status": status_body, "version": version_body}


def bootstrap_project(
    *,
    repo: str,
    dest_dir: str | Path,
    program: str | None = None,
    port: int = 8090,
    template: str = "python-service",
    org: str = "sovereignworks",
    visibility: str = "private",
    run_smoke: bool = True,
    remote: RemoteSetupAdapter | None = None,
) -> dict[str, Any]:
    """Scaffold a project safely (preserving existing files), init git, run smoke, and plan mocked remote."""
    clean_repo, clean_prog, clean_port, clean_tpl = validate_project_inputs(
        repo=repo, program=program, port=port, template=template,
    )
    target = Path(dest_dir).resolve()
    with tempfile.TemporaryDirectory(prefix=f"sov-stage-{clean_repo}-") as tmp:
        stage = Path(tmp) / clean_repo
        if clean_tpl == "python-service":
            sov_init_product.init_python_service(stage, repo=clean_repo, port=clean_port)
        else:
            sov_init_product.init_ts_web_game(stage, repo=clean_repo, port=clean_port)
        created, preserved = _copy_missing_files(stage, target)

    git_initialized, git_head = _ensure_local_git(target, clean_repo, created)
    smoke_sha = git_head or ("0" * 40)
    smoke_result: dict[str, Any] = {"passed": False, "skipped": True}
    if run_smoke and clean_tpl == "python-service":
        smoke_result = run_python_service_smoke(target, repo=clean_repo, expected_sha=smoke_sha)

    adapter: RemoteSetupAdapter = remote if remote is not None else MockRemoteSetup()
    remote_actions = [
        adapter.create_repo(org=org, repo=clean_repo, visibility=visibility),
        adapter.configure_ruleset(org=org, repo=clean_repo, branch="main", required_checks=("test",)),
        adapter.enroll_product(repo=clean_repo, program=clean_prog, port=clean_port),
    ]
    return {
        "ok": True,
        "repo": clean_repo,
        "program": clean_prog,
        "template": clean_tpl,
        "port": clean_port,
        "dest_dir": str(target),
        "created_files": created,
        "preserved_files": preserved,
        "git_initialized": git_initialized,
        "git_head": git_head,
        "smoke": smoke_result,
        "remote_mode": adapter.mode,
        "remote_actions": remote_actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One-step SovWorks project bootstrapper (mocked remote by default)")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--dest", required=True)
    parser.add_argument("--program")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--template", choices=_TEMPLATES, default="python-service")
    parser.add_argument("--org", default="sovereignworks")
    parser.add_argument("--visibility", choices=("private", "public"), default="private")
    parser.add_argument("--skip-smoke", action="store_true")
    args = parser.parse_args(argv)
    receipt = bootstrap_project(
        repo=args.repo, dest_dir=args.dest, program=args.program, port=args.port,
        template=args.template, org=args.org, visibility=args.visibility, run_smoke=not args.skip_smoke,
    )
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
