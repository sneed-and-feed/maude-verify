#!/usr/bin/env python3
"""Replay standalone Z3 SMT-LIB2 proofs and optionally verify docket cases against live openFDA."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from maude_verify.config import DATA_DIR, ROOT_DIR, WITNESSES_DIR
from maude_verify.logic.smt_causality import replay_smt2


def verify_all_smt(witnesses_dir: Path) -> int:
    files = sorted(witnesses_dir.glob("*.smt2"))
    if not files:
        print(f"ERROR: No .smt2 proof files found in {witnesses_dir}", file=sys.stderr)
        return 1
    failures: list[str] = []
    for path in files:
        status, core = replay_smt2(path.read_text(encoding="utf-8"))
        if status != "unsat" or not core:
            failures.append(f"{path.name}: expected unsat with non-empty core, got status={status}, core={core}")
    if failures:
        print(f"FAILED {len(failures)}/{len(files)} SMT-LIB2 proofs:", file=sys.stderr)
        for f in failures[:20]:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print(f"OK — replayed {len(files)}/{len(files)} standalone Z3 QF_LIA .smt2 proofs -> UNSAT")
    return 0


def verify_docket(docket_path: Path, limit: int = 32, live: bool = False) -> int:
    docket = json.loads(docket_path.read_text(encoding="utf-8"))[:limit]
    smt_checked = 0
    live_checked = 0
    errors: list[str] = []

    for entry in docket:
        did = entry["docket_id"]
        w = entry["witness"]
        smt_ref = w.get("smtlib2_ref")
        if entry["proof_backing"] == "Z3_SMT_UNSAT":
            if not smt_ref:
                errors.append(f"{did}: Tier 1 Z3_SMT_UNSAT missing smtlib2_ref")
            else:
                smt_file = ROOT_DIR / smt_ref
                if not smt_file.exists():
                    errors.append(f"{did}: missing proof file {smt_ref}")
                else:
                    status, core = replay_smt2(smt_file.read_text(encoding="utf-8"))
                    if status != "unsat" or not core:
                        errors.append(f"{did}: {smt_ref} replayed as {status} (core={core})")
                    else:
                        smt_checked += 1

        if live:
            q = w.get("openfda_query")
            if q:
                with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
                    out_path = tf.name
                try:
                    cmd = [
                        sys.executable,
                        str(ROOT_DIR / "scripts" / "openfda_query.py"),
                        "search",
                        "--category",
                        "device",
                        "--endpoint",
                        "event",
                        "--search",
                        q,
                        "--limit",
                        "3",
                        "--output",
                        out_path,
                    ]
                    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                    if proc.returncode != 0:
                        errors.append(f"{did}: live openfda_query failed ({proc.stderr.strip()})")
                    else:
                        payload = json.loads(Path(out_path).read_text(encoding="utf-8"))
                        if payload.get("status") == "error" or not payload.get("results"):
                            errors.append(f"{did}: live openFDA returned 0 results for {q}")
                        else:
                            live_checked += 1
                finally:
                    Path(out_path).unlink(missing_ok=True)

    print(
        f"Checked {len(docket)} docket entries: {smt_checked} Z3 SMT-LIB2 proofs UNSAT"
        + (f", {live_checked} live openFDA verified" if live else "")
    )
    if errors:
        print(f"ERRORS ({len(errors)}):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify maude-verify Z3 witnesses and live openFDA records")
    parser.add_argument("--all-smt", action="store_true", help="Replay all .smt2 proofs in witnesses/")
    parser.add_argument("--docket", type=Path, default=None, help="Verify docket JSON entries")
    parser.add_argument("--limit", type=int, default=32)
    parser.add_argument("--live", action="store_true", help="Also verify via live scripts/openfda_query.py")
    args = parser.parse_args()

    rc = 0
    if args.all_smt:
        rc = max(rc, verify_all_smt(WITNESSES_DIR))
    if args.docket is not None:
        rc = max(rc, verify_docket(args.docket, limit=args.limit, live=args.live))
    if not args.all_smt and args.docket is None:
        rc = max(rc, verify_docket(DATA_DIR / "docket.json", limit=args.limit, live=args.live))
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
