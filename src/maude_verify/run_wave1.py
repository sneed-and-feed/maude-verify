"""Wave 1 orchestrator: run all 3-tier invariants over harvested Zstd Parquet + build 32-case docket."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from maude_verify.config import (
    INVARIANTS_DIR,
    MANIFEST_PATH,
    PARQUET_DIR,
    WITNESSES_DIR,
)
from maude_verify.docket import build_stratified_docket, write_wave1_outputs
from maude_verify.invariants.inv_clone import scan_inv_clone
from maude_verify.invariants.inv_count import scan_inv_count_smt
from maude_verify.invariants.inv_link_510k import scan_inv_link_510k
from maude_verify.invariants.inv_reclass import scan_inv_reclass
from maude_verify.invariants.inv_schema import scan_inv_schema
from maude_verify.invariants.inv_time import scan_inv_time_dag


def run_wave1(
    *,
    parquet_dir: Path = PARQUET_DIR,
    witnesses_dir: Path = WITNESSES_DIR,
    invariants_dir: Path = INVARIANTS_DIR,
    target_docket_size: int = 32,
    memory_limit: str = "10GB",
    threads: int = 4,
) -> dict[str, Any]:
    t0 = time.monotonic()
    events_dir = parquet_dir / "device_event"
    ref_dir = parquet_dir / "ref"
    shard_files = sorted(events_dir.glob("shard_*.parquet"))
    if not shard_files:
        raise FileNotFoundError(f"No Parquet shards found in {events_dir}. Run harvest first.")

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}
    last_updated = manifest.get("openfda_last_updated", "2026-12-23")
    snapshot_yyyymmdd = last_updated.replace("-", "") if len(last_updated) == 10 else "20261223"

    # Clean stale .smt2 proofs so witnesses/ reflects exact current run
    witnesses_dir.mkdir(parents=True, exist_ok=True)
    for old_smt in witnesses_dir.glob("*.smt2"):
        old_smt.unlink()
    invariants_dir.mkdir(parents=True, exist_ok=True)

    events_glob = str(events_dir / "shard_*.parquet")
    con = duckdb.connect(database=":memory:")
    con.execute(f"PRAGMA memory_limit='{memory_limit}'")
    con.execute(f"PRAGMA threads={threads}")
    con.execute("PRAGMA temp_directory='/tmp/duckdb_tmp'")

    corpus_stats = con.execute(
        f"""
        SELECT
            COUNT(*)::BIGINT AS total_events,
            COUNT(DISTINCT report_number)::BIGINT AS distinct_report_numbers,
            SUM(CASE WHEN event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS death_events,
            SUM(CASE WHEN event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS injury_events,
            SUM(CASE WHEN event_type = 'Malfunction' THEN 1 ELSE 0 END)::BIGINT AS malfunction_events,
            MIN(date_received) FILTER (WHERE LENGTH(date_received) = 8 AND date_received >= '19910101') AS min_date_received,
            MAX(date_received) FILTER (WHERE LENGTH(date_received) = 8 AND date_received <= '{snapshot_yyyymmdd}') AS max_date_received
        FROM read_parquet('{events_glob}')
        """
    ).fetchone()
    total_events = int(corpus_stats[0] or 0)
    print(
        f"[wave1] Corpus loaded: {total_events:,} MAUDE events across {len(shard_files)} shards "
        f"(Death={int(corpus_stats[2] or 0):,}, Injury={int(corpus_stats[3] or 0):,}, "
        f"Malfunction={int(corpus_stats[4] or 0):,})",
        flush=True,
    )

    results: dict[str, dict[str, Any]] = {}

    def _run_step(name: str, fn: Any) -> None:
        ts = time.monotonic()
        print(f"[wave1] Running {name}...", flush=True)
        res = fn()
        results[name] = res
        (invariants_dir / f"{name}.json").write_text(
            json.dumps(res, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"[wave1] {name} done in {time.monotonic() - ts:.1f}s "
            f"(witnesses={len(res.get('witnesses', []))}, smt={len(res.get('smt_files_written', []))})",
            flush=True,
        )

    _run_step(
        "INV-TIME-DAG",
        lambda: scan_inv_time_dag(con, events_glob, ref_dir, witnesses_dir=witnesses_dir),
    )
    _run_step(
        "INV-COUNT-SMT",
        lambda: scan_inv_count_smt(con, events_glob, witnesses_dir=witnesses_dir),
    )
    _run_step("INV-RECLASS", lambda: scan_inv_reclass(con, events_glob))
    _run_step("INV-LINK-510K", lambda: scan_inv_link_510k(con, events_glob, ref_dir))
    _run_step(
        "INV-SCHEMA",
        lambda: scan_inv_schema(con, events_glob, snapshot_yyyymmdd=snapshot_yyyymmdd),
    )
    _run_step("INV-CLONE", lambda: scan_inv_clone(con, events_glob))

    entries, tier_summary, all_clusters = build_stratified_docket(
        results, target_size=target_docket_size
    )

    total_smt = len(list(witnesses_dir.glob("*.smt2")))
    prevalence_doc: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "openfda_last_updated": last_updated,
        "openfda_license": manifest.get("openfda_license", "https://open.fda.gov/license/"),
        "shards_scanned": len(shard_files),
        "total_events_scanned": total_events,
        "corpus_breakdown": {
            "distinct_report_numbers": int(corpus_stats[1] or 0),
            "death_events": int(corpus_stats[2] or 0),
            "injury_events": int(corpus_stats[3] or 0),
            "malfunction_events": int(corpus_stats[4] or 0),
            "min_date_received": corpus_stats[5],
            "max_date_received": corpus_stats[6],
        },
        "reference_counts": {
            ep: int(info.get("records", 0))
            for ep, info in (manifest.get("reference_endpoints") or {}).items()
        },
        "docket_size": len(entries),
        "docket_tier_counts": {
            "tier_1_z3_smt_unsat": sum(1 for e in entries if e.proof_tier == 1),
            "tier_2_deterministic": sum(1 for e in entries if e.proof_tier == 2),
            "tier_3_heuristic_screen": sum(1 for e in entries if e.proof_tier == 3),
        },
        "smt2_proofs_exported": total_smt,
        "tiers": tier_summary,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }

    write_wave1_outputs(entries, prevalence_doc, all_clusters)
    print(
        f"[wave1] COMPLETE in {prevalence_doc['elapsed_sec']}s: "
        f"{len(entries)} docket cases, {total_smt} standalone Z3 .smt2 proofs.",
        flush=True,
    )
    return prevalence_doc


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute Wave 1 formal audit over MAUDE Parquet")
    parser.add_argument("--target-docket-size", type=int, default=32)
    parser.add_argument("--memory-limit", type=str, default="10GB")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    run_wave1(
        target_docket_size=args.target_docket_size,
        memory_limit=args.memory_limit,
        threads=args.threads,
    )


if __name__ == "__main__":
    main()
