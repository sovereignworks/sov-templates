#!/usr/bin/env python3
"""Lightweight SovWorks DORA & Broker Metrics CLI (queries PG17 sov_agile + sov-agent ledger.sqlite)."""
from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

LEDGER_PATH = Path("/var/lib/sovworks/agent/ledger.sqlite")
PROVENANCE_DIR = Path("/var/lib/sovworks/qa/provenance")


def _broker_metrics(ledger_path: Path, days: int) -> dict:
    if not ledger_path.is_file():
        return {"available": False, "reason": "ledger_not_found"}
    cutoff = datetime.datetime.now(datetime.UTC).timestamp() - days * 86400
    con = sqlite3.connect(f"file:{ledger_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT family, lane_key, state, created_at, finished_at "
            "FROM runs WHERE created_at >= ?",
            (cutoff,),
        ).fetchall()
    finally:
        con.close()
    by_state: dict[str, int] = {}
    by_family: dict[str, int] = {}
    durations: list[float] = []
    for fam, _lane, state, t0, t1 in rows:
        by_state[state] = by_state.get(state, 0) + 1
        key = fam or "unknown"
        by_family[key] = by_family.get(key, 0) + 1
        if t0 and t1 and t1 >= t0:
            durations.append(float(t1 - t0))
    avg_s = round(sum(durations) / len(durations), 1) if durations else 0.0
    total = len(rows)
    done = by_state.get("done", 0)
    return {
        "available": True,
        "window_days": days,
        "total_calls": total,
        "success_rate_pct": round(100.0 * done / total, 1) if total else 0.0,
        "avg_latency_s": avg_s,
        "by_state": by_state,
        "by_family": by_family,
    }


def _agile_metrics(days: int) -> dict:
    sql = f"""
    SELECT json_build_object(
      'programs', (SELECT count(*) FROM programs),
      'stories_by_status', COALESCE((SELECT json_object_agg(status, cnt) FROM (SELECT status, count(*) AS cnt FROM stories GROUP BY status) s), '{{}}'::json),
      'sprints_by_status', COALESCE((SELECT json_object_agg(status, cnt) FROM (SELECT status, count(*) AS cnt FROM sprints GROUP BY status) sp), '{{}}'::json),
      'deliveries_window', (SELECT count(*) FROM deliveries WHERE created_at >= now() - interval '{int(days)} days'),
      'reviews_by_status', COALESCE((SELECT json_object_agg(status, cnt) FROM (SELECT status, count(*) AS cnt FROM review_requests WHERE created_at >= now() - interval '{int(days)} days' GROUP BY status) r), '{{}}'::json),
      'feedback_observations_window', (SELECT count(*) FROM deployment_observations WHERE kind = 'feedback' AND created_at >= now() - interval '{int(days)} days'),
      'avg_lead_time_min', COALESCE((
        SELECT round(avg(extract(epoch FROM (d.created_at - st.created_at)) / 60.0)::numeric, 1)
        FROM deliveries d JOIN stories st ON st.id = d.story_id
        WHERE d.created_at >= now() - interval '{int(days)} days'
      ), 0)
    );
    """
    proc = subprocess.run(
        ["sudo", "-n", "-u", "postgres", "psql", "-P", "pager=off", "-At", "-d", "sov_agile", "-c", sql],
        text=True, capture_output=True, check=False, timeout=15,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"available": False, "error": (proc.stderr or proc.stdout).strip()[:200]}
    data = json.loads(proc.stdout.strip())
    data["available"] = True
    data["window_days"] = days
    return data


def _provenance_metrics() -> dict:
    factory_receipts = {}
    for comp in ("sov-agile", "sov-agent", "sov-qa"):
        p = Path(f"/opt/sovworks/{comp}/current/provenance.json")
        if p.is_file():
            try:
                info = json.loads(p.read_text(encoding="utf-8"))
                factory_receipts[comp] = {"sha": info.get("sha", "")[:12], "deployed_at_utc": info.get("deployed_at_utc")}
            except ValueError:
                factory_receipts[comp] = {"error": "invalid_json"}
    product_count = len(list(PROVENANCE_DIR.glob("*.json"))) if PROVENANCE_DIR.is_dir() else 0
    return {"factory_current": factory_receipts, "product_receipts_count": product_count}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sov-metrics")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--ledger", default=str(LEDGER_PATH))
    args = parser.parse_args(argv)

    report = {
        "generated_at_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "track_a_factory_broker": _broker_metrics(Path(args.ledger), args.days),
        "track_b_product_delivery": _agile_metrics(args.days),
        "provenance": _provenance_metrics(),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
