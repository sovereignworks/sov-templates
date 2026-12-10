#!/usr/bin/env python3
"""SovWorks Product Bootstrapper: stamp self-governing python-service or ts-web-game repos."""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")


def _write(root: Path, rel: str, content: str, *, executable: bool = False) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        os.chmod(path, 0o755)


def _common_files(root: Path, *, repo: str, port: int, template: str, verify_cmd: str) -> None:
    _write(root, "AGENTS.md", f"""# {repo} — Agent Instructions

- **Verification gate (run on every edit):** `{verify_cmd}`
- **Read first:** `specs/architecture.md`, `specs/feature_map.md`, `specs/statechart.md`
- **No legacy shims:** Migrate callers and delete old APIs in the same change.
- **Comments:** Only for non-obvious invariants; if code needs prose, improve the name or add a test.

## Rule-to-Enforcer Table (Push Judgment into Determinism)
| Rule | Enforcer |
|---|---|
| Strict types / unrepresentable invalid states | `pyright` (strict) / `tsc --noEmit` |
| Pure `core` boundary (zero I/O or UI imports) | `tach check` / `eslint` (`no-restricted-imports`) |
| No dead code or unused exports | `vulture` / `knip` |
| Real behavior & invariants across inputs | `pytest`+`Hypothesis` / `vitest`+`fast-check` |
| Runtime verification & live SHA smoke | `scripts/driver.*` + `scripts/smoke.sh` + `tests/qa_plans/` |
| Anti-gaming AST shape, complexity & canonical style | `ruff format --check` + `complexipy <= 15` + `sov_qa.quality_gate` (`sov_budget.toml`) |
| Protected paths (`.github/`, `.sovworks/`, `sov-program.toml`, `sov_budget.toml`, `complexipy-snapshot.json`, `AGENTS.md`, `tach.toml`) | `sov_qa.policy` + GitHub rulesets |
""")
    _write(root, "specs/feature_map.md", f"""# {repo} — User-POV Feature Map

Shared vocabulary for humans, coding agents, and QA Oracles.

| Surface | Path / Entry | User-Visible Behavior | Driver / Oracle Check |
|---|---|---|---|
| Health | `GET /health` | Confirms process is alive (`200`, `ok: true`) | `scripts/driver` |
| Version | `GET /version` | Returns deployed `sha` and `nonce` | `scripts/smoke.sh` |
| Status | `GET /status` | Returns service readiness + `sha` | `tests/qa_plans/` |
""")
    _write(root, "specs/statechart.md", f"""# {repo} — Core Statechart (User POV)

```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Active: user action / request
    Active --> Ready: reset / complete
    Active --> Error: invalid input (4xx, never 5xx)
    Error --> Ready: recover
```
""")
    _write(root, "specs/architecture.md", f"""# {repo} — Architecture Specification

## Overview
- Service name: `{repo}`
- Template: `{template}`
- Live UAT endpoint: `http://sov-apps:{port}`

## Module Boundaries (Enforced Deterministically)
- `core`: Pure domain/simulation logic. Zero network, filesystem, or UI imports. Illegal states must be unrepresentable via strict types.
- `server` / `ui`: Thin I/O and rendering shell calling `core`.

## Verification & Oracles
- Deterministic gate (`{verify_cmd}`): strict types, lint, import boundaries, dead-code check, and real + property/simulation tests.
- Live smoke: `./scripts/smoke.sh <sha> http://sov-apps:{port}/version`
- Frozen regression QA plans: `tests/qa_plans/`
""")
    _write(root, ".sovworks/deploy.toml", f"""environment = "uat"
deploy_cmd = ["/usr/local/sbin/sov-deploy-app", "{repo}", "{{sha}}"]
smoke_cmd = ["./scripts/smoke.sh", "{{sha}}", "http://sov-apps:{port}/version"]
deploy_timeout_s = 120
smoke_timeout_s = 30
""")
    _write(root, "scripts/smoke.sh", f"""#!/usr/bin/env bash
set -euo pipefail
EXPECTED_SHA="${{1:?40-char expected sha required}}"
URL="${{2:-http://sov-apps:{port}/version}}"
BODY="$(curl -sf --max-time 10 "$URL")"
python3 - "$EXPECTED_SHA" "$BODY" <<'PY'
import json, sys
want, raw = sys.argv[1], sys.argv[2]
data = json.loads(raw)
if data.get("sha") != want:
    raise SystemExit(f"SMOKE FAIL: expected sha={{want}}, got {{data.get('sha')}}")
print(raw)
PY
""", executable=True)
    _write(root, "tests/qa_plans/.gitkeep", "")


def init_python_service(dest: Path, *, repo: str, port: int) -> None:
    pkg = repo.replace("-", "_")
    _common_files(dest, repo=repo, port=port, template="python-service", verify_cmd="./scripts/verify.sh")
    _write(dest, "sov-program.toml", f"""[program]
name = "{repo}"
stack = "python-service"

[commands]
test = ["./scripts/verify.sh"]
""")
    _write(dest, "sov_budget.toml", """schema_version = 1
mode = "product_auto"

# Universal SOTA anti-gaming shape invariants (auto-scales as new product features are built;
# protected in sov_qa.policy PROTECTED_EXACT alongside tach.toml and sov-program.toml).
max_file_statements = 260
max_func_statements = 65
max_cognitive_complexity = 15
max_test_file_lines = 500
max_test_lines = 5000
max_inline_blob_lines = 35
min_clone_statements = 12
forbid_multi_stmt_lines = true
enforce_format = true
exclude_paths = ["scripts"]
""")
    _write(dest, "pyproject.toml", f"""[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "C901"]
ignore = ["E501"]

[tool.ruff.lint.mccabe]
max-complexity = 15

[tool.mutmut]
paths_to_mutate = ["{pkg}/core.py"]
tests_dir = ["tests"]
""")
    _write(dest, "scripts/driver.py", f"""#!/usr/bin/env python3
\"\"\"Low-token runtime driver CLI for {repo}: exercises live endpoints and emits JSON evidence.\"\"\"

from __future__ import annotations

import json
import sys
from urllib.request import urlopen

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://sov-apps:{port}").rstrip("/")
out = {{}}
for ep in ("/health", "/version", "/status"):
    with urlopen(BASE + ep, timeout=5) as resp:
        out[ep] = {{"status": resp.status, "body": json.loads(resp.read().decode())}}
print(json.dumps(out, indent=2))
""", executable=True)
    _write(dest, "scripts/mutate.sh", """#!/usr/bin/env bash
set -euo pipefail
mutmut run
mutmut results
""", executable=True)
    _write(dest, "pyrightconfig.json", """{
  "pythonVersion": "3.12",
  "typeCheckingMode": "strict",
  "include": ["."],
  "exclude": ["**/__pycache__", ".venv"]
}
""")
    _write(dest, "tach.toml", f"""source_roots = ["."]

[[modules]]
path = "{pkg}.core"
depends_on = []

[[modules]]
path = "{pkg}.server"
depends_on = ["{pkg}.core"]
""")
    _write(dest, f"{pkg}/__init__.py", '"""Pure core + thin HTTP server."""\n')
    _write(dest, f"{pkg}/core.py", '''"""Pure, strictly typed domain logic (zero I/O imports — enforced by tach)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceIdentity:
    service: str
    sha: str
    nonce: str

    def to_dict(self) -> dict[str, str]:
        return {"service": self.service, "sha": self.sha, "nonce": self.nonce}


def build_status(identity: ServiceIdentity, *, ok: bool = True) -> dict[str, object]:
    return {"service": identity.service, "ok": ok, "sha": identity.sha}
''')
    _write(dest, f"{pkg}/server.py", f'''"""Thin HTTP server shell delegating pure logic to {pkg}.core."""

from __future__ import annotations

import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .core import ServiceIdentity, build_status


def _read_sha() -> str:
    env_sha = os.environ.get("SOV_DEPLOY_SHA", "").strip()
    if env_sha:
        return env_sha
    sha_file = Path(__file__).resolve().parent.parent / "SOURCE_SHA"
    return sha_file.read_text(encoding="utf-8").strip() if sha_file.is_file() else "dev"


def create_server(host: str = "0.0.0.0", port: int = {port}) -> ThreadingHTTPServer:
    identity = ServiceIdentity(service="{repo}", sha=_read_sha(), nonce=secrets.token_hex(8))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

        def _send(self, code: int, payload: dict[str, object]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send(200, {{"ok": True, "service": identity.service}})
            elif self.path == "/version":
                self._send(200, dict(identity.to_dict()))
            elif self.path == "/status":
                self._send(200, build_status(identity))
            else:
                self._send(404, {{"error": "not_found"}})

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    port = int(os.environ.get("PORT", "{port}"))
    srv = create_server("0.0.0.0", port)
    try:
        srv.serve_forever()
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
''')
    _write(dest, "tests/test_app.py", f'''"""Real HTTP boundary tests + Hypothesis property-based tests."""

from __future__ import annotations

import json
import threading
import unittest
from urllib.request import urlopen

from hypothesis import given
from hypothesis import strategies as st

from {pkg}.core import ServiceIdentity, build_status
from {pkg}.server import create_server


class TestService(unittest.TestCase):
    @given(
        svc=st.text(min_size=1, max_size=32),
        sha=st.text(min_size=1, max_size=40),
        nonce=st.text(min_size=1, max_size=32),
        ok=st.booleans(),
    )
    def test_status_preserves_identity_invariants(
        self, svc: str, sha: str, nonce: str, ok: bool
    ) -> None:
        ident = ServiceIdentity(service=svc, sha=sha, nonce=nonce)
        status = build_status(ident, ok=ok)
        self.assertEqual(status["service"], svc)
        self.assertEqual(status["sha"], sha)
        self.assertIs(status["ok"], ok)

    def test_live_http_endpoints(self) -> None:
        srv = create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{{port}}/version", timeout=5) as r:
                ver = json.loads(r.read().decode())
            self.assertEqual(ver["service"], "{repo}")
            self.assertIn("nonce", ver)
            with urlopen(f"http://127.0.0.1:{{port}}/status", timeout=5) as r:
                st_data = json.loads(r.read().decode())
            self.assertTrue(st_data["ok"])
            self.assertEqual(st_data["sha"], ver["sha"])
        finally:
            srv.shutdown()
            srv.server_close()
''')
    _write(dest, "scripts/verify.sh", f"""#!/usr/bin/env bash
set -euo pipefail
PY="${{SOV_QA_PYTHON:-/opt/sovworks/qa-tools-venv/bin/python}}"
if [ ! -x "$PY" ]; then PY="python3"; fi
ruff format --check {pkg} tests
ruff check {pkg} tests
pyright {pkg}
tach check
vulture {pkg} --min-confidence 80 --ignore-names "do_GET,log_message,main"
complexipy --isolated --no-ignore --max-complexity-allowed 15 --failed --plain -- {pkg}
"$PY" -W error -m pytest -q tests
""", executable=True)
    _write(dest, ".github/workflows/ci.yml", """name: ci
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  test:
    runs-on: ${{ vars.SOV_RUNNER_LABEL || 'ubuntu-latest' }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with:
          python-version: "3.12"
      - name: Install deterministic QA toolchain
        run: python3 -m pip install --upgrade ruff pyright vulture tach complexipy pytest hypothesis
      - name: Run full deterministic verification
        run: SOV_QA_PYTHON=python3 ./scripts/verify.sh
""")


def init_ts_web_game(dest: Path, *, repo: str, port: int) -> None:
    _common_files(dest, repo=repo, port=port, template="ts-web-game", verify_cmd="./scripts/verify.sh")
    _write(dest, "sov-program.toml", f"""[program]
name = "{repo}"
stack = "ts-web-game"

[commands]
test = ["./scripts/verify.sh"]
""")
    _write(dest, "package.json", f"""{{
  "name": "{repo}",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "scripts": {{
    "typecheck": "tsc --noEmit",
    "lint": "eslint src tests",
    "deadcode": "knip",
    "test": "vitest run",
    "verify": "npm run typecheck && npm run lint && npm run deadcode && npm run test",
    "start": "node src/server.mjs"
  }},
  "devDependencies": {{
    "@eslint/js": "^9.22.0",
    "eslint": "^9.22.0",
    "fast-check": "^3.23.2",
    "knip": "^5.46.0",
    "typescript": "^5.8.2",
    "typescript-eslint": "^8.26.1",
    "vitest": "^3.0.8"
  }}
}}
""")
    _write(dest, "tsconfig.json", """{
  "compilerOptions": {
    "target": "ES2022",
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,
    "noImplicitOverride": true,
    "noEmit": true,
    "skipLibCheck": true
  },
  "include": ["src/**/*.ts", "tests/**/*.ts"]
}
""")
    _write(dest, "eslint.config.mjs", """import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default [
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["src/server.mjs"],
    languageOptions: {
      globals: { process: "readonly", Buffer: "readonly", console: "readonly" }
    }
  },
  {
    files: ["src/core/**/*.ts"],
    rules: {
      "no-restricted-imports": ["error", {
        "patterns": ["../ui/*", "./ui/*", "node:*"]
      }],
      "no-restricted-globals": ["error", "window", "document", "localStorage", "fetch"]
    }
  }
];
""")
    _write(dest, "knip.json", """{
  "$schema": "https://unpkg.com/knip@5/schema.json",
  "entry": ["src/ui/main.ts"],
  "project": ["src/**/*.{ts,mjs}", "tests/**/*.ts"]
}
""")
    _write(dest, "src/core/engine.ts", """/** Pure deterministic core simulation (zero DOM/network imports — enforced by ESLint). */
export interface GameState {
  readonly tick: number;
  readonly score: number;
  readonly seed: number;
  readonly finished: boolean;
}

export type InputAction = "step" | "score" | "reset";

function nextRand(seed: number): readonly [number, number] {
  const s = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(s ^ (s >>> 15), 1 | s);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  const val = ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  return [val, s >>> 0];
}

export function createInitialState(seed: number): GameState {
  return { tick: 0, score: 0, seed: seed >>> 0, finished: false };
}

export function stepState(state: GameState, action: InputAction): GameState {
  if (action === "reset") {
    return createInitialState(state.seed);
  }
  const [r, nextSeed] = nextRand(state.seed);
  const delta = action === "score" ? 1 + Math.floor(r * 5) : 0;
  return {
    tick: state.tick + 1,
    score: state.score + delta,
    seed: nextSeed,
    finished: state.finished,
  };
}
""")
    _write(dest, "src/ui/main.ts", """import { createInitialState, stepState, type GameState } from "../core/engine.js";

export function renderSummary(seed: number): string {
  const s1: GameState = stepState(createInitialState(seed), "score");
  return `tick=${s1.tick} score=${s1.score}`;
}
""")
    _write(dest, "public/index.html", f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{repo}</title></head>
<body>
  <h1 id="app-title">{repo}</h1>
  <p id="status">Ready</p>
</body>
</html>
""")
    _write(dest, "src/server.mjs", f"""import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import {{ fileURLToPath }} from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const shaPath = path.join(rootDir, "SOURCE_SHA");
const sha = (process.env.SOV_DEPLOY_SHA || (fs.existsSync(shaPath) ? fs.readFileSync(shaPath, "utf8") : "dev")).trim();
const nonce = crypto.randomBytes(8).toString("hex");
const port = Number(process.env.PORT || {port});
const indexHtml = fs.readFileSync(path.join(rootDir, "public", "index.html"), "utf8");

const server = http.createServer((req, res) => {{
  const sendJson = (code, body) => {{
    const raw = JSON.stringify(body);
    res.writeHead(code, {{ "Content-Type": "application/json", "Content-Length": Buffer.byteLength(raw) }});
    res.end(raw);
  }};
  if (req.url === "/health") return sendJson(200, {{ ok: true, service: "{repo}" }});
  if (req.url === "/version") return sendJson(200, {{ service: "{repo}", sha, nonce }});
  if (req.url === "/status") return sendJson(200, {{ service: "{repo}", ok: true, sha }});
  if (req.url === "/" || req.url === "/index.html") {{
    res.writeHead(200, {{ "Content-Type": "text/html; charset=utf-8", "Content-Length": Buffer.byteLength(indexHtml) }});
    res.end(indexHtml);
    return;
  }}
  sendJson(404, {{ error: "not_found" }});
}});

server.listen(port, "0.0.0.0");
""")
    _write(dest, "tests/core.test.ts", """import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { createInitialState, stepState, type InputAction } from "../src/core/engine.js";

describe("core deterministic simulation", () => {
  it("is 100% deterministic for any seed and action sequence", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_000_000 }),
        fc.array(fc.constantFrom<InputAction>("step", "score", "reset"), { maxLength: 60 }),
        (seed, actions) => {
          let a = createInitialState(seed);
          let b = createInitialState(seed);
          for (const act of actions) {
            a = stepState(a, act);
            b = stepState(b, act);
            expect(a).toEqual(b);
            expect(a.score).toBeGreaterThanOrEqual(0);
            expect(a.tick).toBeGreaterThanOrEqual(0);
          }
        },
      ),
    );
  });
});
""")
    _write(dest, "scripts/driver.mjs", f"""#!/usr/bin/env node
// Low-token runtime driver CLI for {repo}: exercises live endpoints and emits JSON evidence.
const base = (process.argv[2] || "http://sov-apps:{port}").replace(/\\/$/, "");
const out = {{}};
for (const ep of ["/health", "/version", "/status"]) {{
  const res = await fetch(base + ep);
  out[ep] = {{ status: res.status, body: await res.json() }};
}}
console.log(JSON.stringify(out, null, 2));
""", executable=True)
    _write(dest, "scripts/verify.sh", """#!/usr/bin/env bash
set -euo pipefail
npm run verify
""", executable=True)
    _write(dest, ".github/workflows/ci.yml", """name: ci
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  test:
    runs-on: ${{ vars.SOV_RUNNER_LABEL || 'ubuntu-latest' }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
      - uses: actions/setup-node@39370e3970a6d050c480ffad7ff0ed4d3fdee5af # v4
        with:
          node-version: "22"
      - run: npm ci
      - run: ./scripts/verify.sh
""")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sov-init-product")
    p.add_argument("repo", help="Lowercase repo slug (e.g. hex-quest)")
    p.add_argument("--template", choices=("python-service", "ts-web-game"), required=True)
    p.add_argument("--port", type=int, required=True, help="Assigned sov-apps UAT port (e.g. 8090)")
    p.add_argument("--dest", required=True, help="Output directory")
    args = p.parse_args(argv)
    if not _NAME_RE.fullmatch(args.repo):
        raise SystemExit(f"Invalid repo slug: {args.repo!r} (lowercase letters, digits, hyphens)")
    dest = Path(args.dest)
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"Destination not empty: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    if args.template == "python-service":
        init_python_service(dest, repo=args.repo, port=args.port)
    else:
        init_ts_web_game(dest, repo=args.repo, port=args.port)
    print(f"Initialized {args.template} product '{args.repo}' (port {args.port}) in {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
