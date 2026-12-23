#!/usr/bin/env python3
"""Strict machine validator for Wave 2 swarm verdict JSON files."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from maude_verify.config import DATA_DIR, VERDICTS_DIR
from maude_verify.schemas import Verdict


def validate_verdicts(
    verdicts_dir: Path,
    docket_path: Path,
    *,
    require_complete: bool = False,
    require_verified: bool = False,
) -> int:
    docket = json.loads(docket_path.read_text(encoding="utf-8"))
    expected_ids = {e["docket_id"]: e for e in docket}
    files = sorted(verdicts_dir.glob("DK-*.json"))

    errors: list[str] = []
    counts: Counter[str] = Counter()
    ver_status: Counter[str] = Counter()
    seen: set[str] = set()

    for f in files:
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            v = Verdict(**raw)
        except (json.JSONDecodeError, ValidationError) as exc:
            errors.append(f"{f.name}: schema error -> {exc}")
            continue

        if f.stem != v.docket_id:
            errors.append(f"{f.name}: filename stem != docket_id ({v.docket_id})")
        if v.docket_id not in expected_ids:
            errors.append(f"{f.name}: unknown docket_id {v.docket_id}")
        else:
            exp = expected_ids[v.docket_id]
            if v.invariant_id != exp["invariant_id"] or v.sub_rule != exp["sub_rule"]:
                errors.append(
                    f"{f.name}: invariant/sub_rule mismatch ({v.invariant_id}:{v.sub_rule} vs {exp['invariant_id']}:{exp['sub_rule']})"
                )
            if v.proof_backing != exp["proof_backing"]:
                errors.append(
                    f"{f.name}: proof_backing mismatch ({v.proof_backing} vs {exp['proof_backing']})"
                )
            if exp["witness"].get("smtlib2_ref") and v.smt_replayed == "not_applicable":
                errors.append(
                    f"{f.name}: witness has SMT-LIB2 proof ({exp['witness']['smtlib2_ref']}) so smt_replayed cannot be 'not_applicable'"
                )

        if v.verdict == "LITERATURE_CONTAMINATION" and not v.contamination_hits:
            errors.append(f"{f.name}: LITERATURE_CONTAMINATION requires >= 1 contamination_hits entry")
        if v.verdict == "KILLED_ARTIFACT" and not (
            v.regression_test_needed and len(v.regression_test_needed.strip()) >= 10
        ):
            errors.append(f"{f.name}: KILLED_ARTIFACT requires non-empty regression_test_needed")
        if require_verified and v.verifier_status != "APPROVED":
            errors.append(f"{f.name}: verifier_status={v.verifier_status} (must be APPROVED)")

        seen.add(v.docket_id)
        counts[v.verdict] += 1
        ver_status[v.verifier_status] += 1

    missing = sorted(set(expected_ids.keys()) - seen)
    if require_complete and missing:
        errors.append(f"Missing verdict files ({len(missing)}): {', '.join(missing)}")

    print(f"Validated {len(seen)}/{len(expected_ids)} verdict files in {verdicts_dir}")
    if counts:
        print("Verdict breakdown:", dict(counts))
        print("Verifier status:", dict(ver_status))
    if errors:
        print(f"\nERRORS ({len(errors)}):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("OK — all checked verdicts conform to schemas/verdict.schema.json")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate forensic verdict JSON files")
    parser.add_argument("--verdicts-dir", type=Path, default=VERDICTS_DIR)
    parser.add_argument("--docket", type=Path, default=DATA_DIR / "docket.json")
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--require-verified", action="store_true")
    args = parser.parse_args()
    raise SystemExit(
        validate_verdicts(
            args.verdicts_dir,
            args.docket,
            require_complete=args.require_complete,
            require_verified=args.require_verified,
        )
    )


if __name__ == "__main__":
    main()
