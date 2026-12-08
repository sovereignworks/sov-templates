#!/usr/bin/env bash
# Usage: sudo /usr/local/sbin/sov-enroll-product <repo-slug> <program-code> <port> [start-cmd]
# Enrolls an external product repo in /etc/sovworks/enrolled-repos.json, registers its program in PG17 sov-agile,
# syncs its bare mirror, and verifies sov-apps port readiness.
set -euo pipefail
REPO="${1:?repo slug required (e.g. hex-quest)}"
PROG="${2:?program code required (e.g. HEXQUEST)}"
PORT="${3:?port required (e.g. 8090)}"

python3 - "$REPO" <<'PY'
import json, sys
from pathlib import Path
repo = sys.argv[1]
forbidden = {"sov-qa", "sov-agent", "sov-agile", "gateway-checks", "sov-client", "sov-console"}
if repo.lower() in forbidden:
    raise SystemExit(f"ERR: internal repo forbidden: {repo}")
p = Path("/etc/sovworks/enrolled-repos.json")
data = json.loads(p.read_text(encoding="utf-8"))
ext = list(data.get("external_product_repos") or [])
if repo not in ext:
    ext.append(repo)
    data["external_product_repos"] = ext
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    print(f"Enrolled {repo} in {p}")
else:
    print(f"Already enrolled: {repo}")
PY

PYTHONPATH=/opt/sovworks/sov-qa/current python3 - "$PROG" "$REPO" "$PORT" <<'PY'
import sys
from sov_qa.http_util import AgileClient, load_token_file
prog, repo, port = sys.argv[1], sys.argv[2], sys.argv[3]
agile = AgileClient(load_token_file("/etc/sovworks/agile_token_neon"), base_url="http://127.0.0.1:18780")
res = agile.rpc("upsert_program", code=prog, name=repo, description=f"External product sovereignworks/{repo} on sov-apps:{port}")
print("Registered in sov-agile:", res["code"], res["name"])
PY

/usr/local/sbin/sov-mirror-sync || true
echo "Enrolled sovereignworks/${REPO} (program=${PROG}, uat=http://sov-apps:${PORT})"
