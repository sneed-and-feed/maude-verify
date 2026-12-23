"""End-to-end synthetic Parquet + DuckDB + Z3 SMT-LIB2 pipeline test for all 6 invariants."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from maude_verify.docket import build_stratified_docket
from maude_verify.harvest import _extract_event_rows, _project_reference_table
from maude_verify.invariants.inv_clone import scan_inv_clone
from maude_verify.invariants.inv_count import scan_inv_count_smt
from maude_verify.invariants.inv_link_510k import scan_inv_link_510k
from maude_verify.invariants.inv_reclass import scan_inv_reclass
from maude_verify.invariants.inv_schema import scan_inv_schema
from maude_verify.invariants.inv_time import scan_inv_time_dag
from maude_verify.logic.smt_causality import replay_smt2


def _make_rich_narrative(seed: str) -> str:
    return (
        f"During an interventional cardiology procedure ({seed}) on a 71-year-old patient "
        "with severe calcific coronary stenosis, the distal catheter shaft separated within "
        "the left main bifurcation necessitating snare retrieval under fluoroscopic guidance "
        "and emergent hemodynamic stabilization in the catheterization suite."
    )


def test_full_parquet_duckdb_pipeline(tmp_path: Path) -> None:
    events_dir = tmp_path / "device_event"
    ref_dir = tmp_path / "ref"
    witnesses_dir = tmp_path / "witnesses"
    events_dir.mkdir(parents=True)
    ref_dir.mkdir(parents=True)
    witnesses_dir.mkdir(parents=True)

    # Build synthetic raw openFDA event records planting bugs across all 6 invariants
    raw_events = [
        # 1. INV-TIME-DAG: manufacture_after_event (20250601 > 20240101)
        {
            "mdr_report_key": "1001",
            "report_number": "R-1001",
            "event_type": "Death",
            "type_of_report": ["Initial submission"],
            "date_of_event": "20240101",
            "date_received": "20250615",
            "date_added": "20250620",
            "device_date_of_manufacturer": "20250601",
            "pma_pmn_number": "K200100",
            "number_devices_in_event": "1",
            "number_patients_in_event": "1",
            "device": [{"brand_name": "PUMP A", "manufacturer_d_name": "MFR A", "device_report_product_code": "DXY"}],
            "patient": [{"sequence_number_outcome": ["Death"]}],
            "mdr_text": [{"text_type_code": "D", "text": "Short event text."}],
        },
        # 2. INV-COUNT-SMT: itemized devices (2) > number_devices_in_event (1)
        {
            "mdr_report_key": "1002",
            "report_number": "R-1002",
            "event_type": "Injury",
            "type_of_report": ["Initial submission"],
            "date_of_event": "20240501",
            "date_received": "20240510",
            "date_added": "20240515",
            "number_devices_in_event": "1",
            "number_patients_in_event": "1",
            "device": [
                {"brand_name": "LEAD A", "manufacturer_d_name": "MFR B", "device_report_product_code": "NVN"},
                {"brand_name": "LEAD B", "manufacturer_d_name": "MFR B", "device_report_product_code": "NVN"},
            ],
            "patient": [{"sequence_number_outcome": ["Hospitalization"]}],
            "mdr_text": [],
        },
        # 3-4. INV-RECLASS: Death -> Malfunction downgrade on R-RECLASS
        {
            "mdr_report_key": "1003",
            "report_number": "R-RECLASS",
            "event_type": "Death",
            "type_of_report": ["Initial submission"],
            "date_of_event": "20240201",
            "date_received": "20240210",
            "date_added": "20240212",
            "device": [{"brand_name": "STENT Z", "manufacturer_d_name": "MFR C", "device_report_product_code": "NIQ"}],
            "patient": [{"sequence_number_outcome": ["Death"]}],
            "mdr_text": [],
        },
        {
            "mdr_report_key": "1004",
            "report_number": "R-RECLASS",
            "event_type": "Malfunction",
            "type_of_report": ["Followup"],
            "date_of_event": "20240201",
            "date_received": "20240410",
            "date_added": "20240412",
            "device": [{"brand_name": "STENT Z", "manufacturer_d_name": "MFR C", "device_report_product_code": "NIQ"}],
            "patient": [{"sequence_number_outcome": ["Other"]}],
            "mdr_text": [],
        },
        # 5. INV-SCHEMA: death_as_malfunction
        {
            "mdr_report_key": "1005",
            "report_number": "R-1005",
            "event_type": "Malfunction",
            "type_of_report": ["Initial submission"],
            "date_of_event": "20240601",
            "date_received": "20240610",
            "date_added": "20240612",
            "device": [{"brand_name": "VALVE V", "manufacturer_d_name": "MFR D", "device_report_product_code": "NPT"}],
            "patient": [{"sequence_number_outcome": ["Death"]}],
            "mdr_text": [],
        },
    ]

    # 6. INV-CLONE: 6 distinct report_numbers with identical high-entropy narrative
    shared_narr = _make_rich_narrative("BATCH-REPLAY-99")
    for i in range(6):
        raw_events.append(
            {
                "mdr_report_key": str(2000 + i),
                "report_number": f"R-CLONE-{i}",
                "event_type": "Death" if i < 2 else "Injury",
                "type_of_report": ["Initial submission"],
                "date_of_event": "20250301",
                "date_received": f"2025031{i}",
                "date_added": "20250320",
                "device": [
                    {
                        "brand_name": "CATHETER Q",
                        "manufacturer_d_name": "MFR E",
                        "device_report_product_code": "DQY",
                        "lot_number": "LOT777",
                    }
                ],
                "patient": [{"sequence_number_outcome": ["Death" if i < 2 else "Hospitalization"]}],
                "mdr_text": [{"text_type_code": "Description", "text": shared_narr}],
            }
        )

    # 7. INV-LINK-510K: 12 post-termination severe MDRs on K190001 after Class I recall terminated 2023-06-01
    for i in range(12):
        raw_events.append(
            {
                "mdr_report_key": str(3000 + i),
                "report_number": f"R-POSTTERM-{i}",
                "event_type": "Death" if i < 3 else "Injury",
                "type_of_report": ["Initial submission"],
                "date_of_event": "20240815",
                "date_received": "20240825",
                "date_added": "20240826",
                "pma_pmn_number": "K190001",
                "device": [{"brand_name": "DEFIB X", "manufacturer_d_name": "MFR F", "device_report_product_code": "MKJ"}],
                "patient": [{"sequence_number_outcome": ["Death" if i < 3 else "Hospitalization"]}],
                "mdr_text": [],
            }
        )

    tbl = _extract_event_rows(0, raw_events)
    pq.write_table(tbl, events_dir / "shard_0000.parquet", compression="zstd")

    # Write minimal reference tables
    pq.write_table(
        _project_reference_table(
            "510k",
            [
                {
                    "k_number": "K190001",
                    "product_code": "MKJ",
                    "applicant": "MFR F",
                    "device_name": "DEFIB X",
                    "date_received": "2019-01-01",
                    "decision_date": "2019-03-01",
                    "decision_code": "SESE",
                },
                {
                    "k_number": "K200100",
                    "product_code": "DXY",
                    "applicant": "MFR A",
                    "device_name": "PUMP A",
                    "date_received": "2020-01-01",
                    "decision_date": "2020-06-01",
                    "decision_code": "SESE",
                },
            ],
        ),
        ref_dir / "510k.parquet",
    )
    pq.write_table(
        _project_reference_table(
            "pma",
            [
                {
                    "pma_number": "P100001",
                    "supplement_number": "",
                    "product_code": "NPT",
                    "applicant": "MFR D",
                    "trade_name": "VALVE V",
                    "decision_date": "2015-01-01",
                }
            ],
        ),
        ref_dir / "pma.parquet",
    )
    pq.write_table(
        _project_reference_table(
            "recall",
            [
                {
                    "cfres_id": "99001",
                    "product_res_number": "Z-0100-2023",
                    "res_event_number": "91000",
                    "product_code": "MKJ",
                    "recalling_firm": "MFR F",
                    "recall_status": "Terminated",
                    "event_date_initiated": "2023-01-10",
                    "event_date_terminated": "2023-06-01",
                    "k_numbers": ["K190001"],
                    "pma_numbers": [],
                    "reason_for_recall": "Battery failure causing loss of defibrillation therapy.",
                }
            ],
        ),
        ref_dir / "recall.parquet",
    )
    pq.write_table(
        _project_reference_table(
            "enforcement",
            [
                {
                    "recall_number": "Z-0100-2023",
                    "event_id": "91000",
                    "classification": "Class I",
                    "status": "Terminated",
                    "recalling_firm": "MFR F",
                    "recall_initiation_date": "20230110",
                    "termination_date": "20230601",
                }
            ],
        ),
        ref_dir / "enforcement.parquet",
    )
    pq.write_table(
        _project_reference_table(
            "classification",
            [{"product_code": "MKJ", "device_class": "3", "device_name": "AED"}],
        ),
        ref_dir / "classification.parquet",
    )

    con = duckdb.connect(":memory:")
    glob = str(events_dir / "shard_*.parquet")

    r_time = scan_inv_time_dag(con, glob, ref_dir, witnesses_dir=witnesses_dir)
    r_count = scan_inv_count_smt(con, glob, witnesses_dir=witnesses_dir)
    r_reclass = scan_inv_reclass(con, glob)
    r_link = scan_inv_link_510k(con, glob, ref_dir)
    r_schema = scan_inv_schema(con, glob, snapshot_yyyymmdd="20261223")
    r_clone = scan_inv_clone(con, glob, min_distinct_reports=5)

    assert r_time["prevalence"]["manufacture_after_event"]["total"] == 1
    assert len(r_time["smt_files_written"]) >= 1
    assert r_count["prevalence"]["devices_ge_itemized"]["total"] == 1
    assert len(r_count["smt_files_written"]) >= 1
    assert r_reclass["prevalence"]["death_to_malfunction_downgrade"]["total"] == 1
    assert r_link["prevalence"]["post_termination_severe_cluster"]["total"] == 1
    assert r_schema["prevalence"]["death_as_malfunction"]["total"] == 1
    assert r_clone["prevalence"]["high_entropy_batch_replay"]["total_clusters"] == 1

    # Replay every exported .smt2 proof
    smt_files = list(witnesses_dir.glob("*.smt2"))
    assert len(smt_files) >= 2
    for sf in smt_files:
        status, core = replay_smt2(sf.read_text(encoding="utf-8"))
        assert status == "unsat" and len(core) >= 2

    # Build docket from combined results
    entries, tier_summary, _ = build_stratified_docket(
        {
            "INV-TIME-DAG": r_time,
            "INV-COUNT-SMT": r_count,
            "INV-RECLASS": r_reclass,
            "INV-LINK-510K": r_link,
            "INV-SCHEMA": r_schema,
            "INV-CLONE": r_clone,
        },
        target_size=10,
    )
    assert len(entries) >= 6
    assert "tier_1_z3_smt_unsat" in tier_summary
    assert "tier_2_deterministic" in tier_summary
    assert "tier_3_heuristic_screen" in tier_summary
