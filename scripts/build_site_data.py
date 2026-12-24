#!/usr/bin/env python3
"""Compile Wave 1 prevalence, docket, Z3 .smt2 proofs, and Wave 2 verdicts into site/data.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from maude_verify.config import (
    CLUSTERS_PATH,
    DOCKET_PATH,
    PREVALENCE_PATH,
    ROOT_DIR,
    SITE_DIR,
    VERDICTS_DIR,
)


def build_site_data(output_path: Path | None = None) -> Path:
    target = output_path or (SITE_DIR / "data.json")
    target.parent.mkdir(parents=True, exist_ok=True)

    prevalence = json.loads(PREVALENCE_PATH.read_text(encoding="utf-8"))
    docket = json.loads(DOCKET_PATH.read_text(encoding="utf-8"))
    clusters = (
        json.loads(CLUSTERS_PATH.read_text(encoding="utf-8"))
        if CLUSTERS_PATH.exists()
        else []
    )

    verdicts_by_id: dict[str, Any] = {}
    verdict_breakdown: dict[str, int] = {}
    for vf in sorted(VERDICTS_DIR.glob("DK-*.json")):
        v = json.loads(vf.read_text(encoding="utf-8"))
        verdicts_by_id[v["docket_id"]] = v
        label = str(v.get("verdict") or "UNKNOWN")
        verdict_breakdown[label] = verdict_breakdown.get(label, 0) + 1

    enriched_cases: list[dict[str, Any]] = []
    for entry in docket:
        smt_text = None
        smt_ref = entry["witness"].get("smtlib2_ref")
        if smt_ref:
            smt_file = ROOT_DIR / smt_ref
            if smt_file.exists():
                smt_text = smt_file.read_text(encoding="utf-8")
        enriched_cases.append(
            {
                **entry,
                "smtlib2_text": smt_text,
                "verdict": verdicts_by_id.get(entry["docket_id"]),
            }
        )

    payload = {
        "schema_version": "1.0",
        "openfda_last_updated": prevalence.get("openfda_last_updated"),
        "openfda_license": prevalence.get("openfda_license"),
        "prevalence": prevalence,
        "manufacturer_clusters": clusters[:40],
        "verdict_count": len(verdicts_by_id),
        "verdict_breakdown": dict(sorted(verdict_breakdown.items())),
        "cases": enriched_cases,
    }
    target.write_text(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


def main() -> None:
    out = build_site_data()
    print(f"Wrote {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
