"""Wave 3 regression tests directly derived from Wave 2 KILLED_ARTIFACT & red-team findings."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from maude_verify.invariants.inv_clone import detect_clone_clusters_in_memory
from maude_verify.invariants.inv_link_510k import (
    event_matches_recall_scope,
    firms_match,
    recall_cites_death,
    scan_inv_link_510k,
)
from maude_verify.invariants.inv_reclass import (
    detect_chain_reclassifications,
    is_truncated_report_number,
    scan_inv_reclass,
)
from maude_verify.invariants.inv_schema import scan_inv_schema
from maude_verify.invariants.inv_time import evaluate_event_temporal_smt
from maude_verify.logic.fingerprints import compute_clone_fingerprint


def test_dk18_19_20_truncated_22char_report_number_excluded_and_numeric_sort() -> None:
    """DK-18/19/20: 22-char 10-4-6 openFDA truncation collisions must not trigger INV-RECLASS,
    and 6-digit vs 8-digit mdr_report_key ties must sort numerically (689066 < 25812656)."""
    assert is_truncated_report_number("3003442380-2026-012614")
    assert is_truncated_report_number("3011175548-2025-000007")
    assert not is_truncated_report_number("2124215-2008-30902")
    assert not is_truncated_report_number("3003442380-2026-01261")

    # Colliding 22-char Initial submissions (Unomedical / Atrium pattern)
    colliding = [
        {
            "mdr_report_key": "51134530",
            "report_number": "3003442380-2026-012614",
            "date_received": "20260401",
            "is_initial": True,
            "event_type": "Death",
            "has_death_outcome": True,
            "patient_outcomes_joined": "Death",
        },
        {
            "mdr_report_key": "51134539",
            "report_number": "3003442380-2026-012614",
            "date_received": "20260402",
            "is_initial": True,
            "event_type": "Malfunction",
            "has_death_outcome": False,
            "patient_outcomes_joined": "",
        },
    ]
    assert detect_chain_reclassifications(colliding) == []

    # Same-date tie-break: earlier 6-digit key 689066 (Malfunction) vs later 8-digit key 25812656 (Injury)
    # Lexicographic sort erroneously puts '25812656' < '689066' (Injury -> Malfunction downgrade);
    # numeric sort puts 689066 < 25812656 (legitimate escalation Malfunction -> Injury -> 0 hits).
    numeric_tie = [
        {
            "mdr_report_key": "25812656",
            "report_number": "2182207-2006-01234",
            "date_received": "20060320",
            "is_initial": True,
            "event_type": "Injury",
            "has_death_outcome": False,
        },
        {
            "mdr_report_key": "689066",
            "report_number": "2182207-2006-01234",
            "date_received": "20060320",
            "is_initial": True,
            "event_type": "Malfunction",
            "has_death_outcome": False,
        },
    ]
    assert detect_chain_reclassifications(numeric_tie) == []


def test_dk18_sql_reclass_anchors_on_actual_max_severity_row_and_trims_d(tmp_path: Path) -> None:
    """Verify scan_inv_reclass DuckDB SQL:
    (1) excludes 22-char collisions,
    (2) anchors first_mdr_key on the actual prior-max-severity row (not chronological row 1),
    (3) handles untrimmed ' D ' whitespace outcome tokens in both inv_reclass and inv_schema."""
    events_path = tmp_path / "events.parquet"
    rows = [
        # Non-truncated 3-step chain: row1 Malfunction (101) -> row2 Death (102) -> row3 Malfunction (103)
        # Anchor MUST be 102 (Death), NOT chronological first_mdr_key 101!
        {
            "mdr_report_key": "101",
            "report_number": "2124215-2025-00010",
            "date_received": "20250101",
            "date_of_event": "20241225",
            "date_added": "20250102",
            "device_date_of_manufacturer": "",
            "expiration_date_of_device": "",
            "is_initial": True,
            "event_type": "Malfunction",
            "has_death_outcome": False,
            "death_outcome_count": 0,
            "patient_array_len": 1,
            "patient_outcomes_joined": "Other",
            "product_code": "NIQ",
            "brand_name": "TEST",
            "generic_name": "TEST",
            "manufacturer_d_name": "TEST MFR",
            "pma_pmn_number": "K200001",
        },
        {
            "mdr_report_key": "102",
            "report_number": "2124215-2025-00010",
            "date_received": "20250201",
            "date_of_event": "20241225",
            "date_added": "20250202",
            "device_date_of_manufacturer": "",
            "expiration_date_of_device": "",
            "is_initial": False,
            "event_type": "Death",
            "has_death_outcome": False,  # stale False flag, only untrimmed ' D ' in outcomes!
            "death_outcome_count": 1,
            "patient_array_len": 1,
            "patient_outcomes_joined": "Life Threatening| D | R",
            "product_code": "NIQ",
            "brand_name": "TEST",
            "generic_name": "TEST",
            "manufacturer_d_name": "TEST MFR",
            "pma_pmn_number": "K200001",
        },
        {
            "mdr_report_key": "103",
            "report_number": "2124215-2025-00010",
            "date_received": "20250301",
            "date_of_event": "20241225",
            "date_added": "20250302",
            "device_date_of_manufacturer": "",
            "expiration_date_of_device": "",
            "is_initial": False,
            "event_type": "Malfunction",
            "has_death_outcome": False,
            "death_outcome_count": 0,
            "patient_array_len": 1,
            "patient_outcomes_joined": "Other",
            "product_code": "NIQ",
            "brand_name": "TEST",
            "generic_name": "TEST",
            "manufacturer_d_name": "TEST MFR",
            "pma_pmn_number": "K200001",
        },
        # Malfunction with untrimmed ' D ' outcome (DK-21/22 pattern)
        {
            "mdr_report_key": "201",
            "report_number": "2124215-2025-00099",
            "date_received": "20250401",
            "date_of_event": "20250320",
            "date_added": "20250402",
            "device_date_of_manufacturer": "",
            "expiration_date_of_device": "",
            "is_initial": True,
            "event_type": "Malfunction",
            "has_death_outcome": False,
            "death_outcome_count": 0,
            "patient_array_len": 1,
            "patient_outcomes_joined": "Life Threatening| D | R",
            "product_code": "FPA",
            "brand_name": "TEST2",
            "generic_name": "TEST2",
            "manufacturer_d_name": "TEST MFR",
            "pma_pmn_number": "K200002",
        },
    ]
    pq.write_table(pa.Table.from_pylist(rows), events_path)
    con = duckdb.connect()
    try:
        res_reclass = scan_inv_reclass(con, str(events_path))
        assert res_reclass["prevalence"]["death_to_malfunction_downgrade"]["total"] == 1
        w = res_reclass["witnesses"][0]
        assert w["evidence"]["first_mdr_key"] == "102"
        assert w["evidence"]["first_date_received"] == "20250201"
        assert w["evidence"]["downgraded_mdr_key"] == "103"

        res_schema = scan_inv_schema(con, str(events_path))
        # Row 201 (Malfunction + ' D ') caught; row 102 (Death + ' D ') NOT falsely flagged
        assert res_schema["prevalence"]["death_as_malfunction"]["total"] == 1
        assert res_schema["prevalence"]["death_event_no_death_outcome"]["total"] == 0
    finally:
        con.close()


def test_dk17_recall_cites_death_rejects_conditional_risk_wording() -> None:
    """DK-17: Hypothetical/conditional fatality warnings must not trigger recall_death_zero_mdr."""
    assert not recall_cites_death(
        "Failure to detect occlusion could result in serious injury or death."
    )
    assert not recall_cites_death(
        "Software anomaly may cause over-infusion, which might lead to patient fatality."
    )
    assert not recall_cites_death(
        "Potential risk of severe bleeding and death if catheter detaches."
    )
    # Affirmative reported death phrasing MUST still return True
    assert recall_cites_death(
        "Could result in serious injury or death. There have been 3 patient deaths reported."
    )
    assert recall_cites_death(
        "Balloon rupture; 2 deaths have been reported associated with this defect."
    )


def test_dk16_and_dk31_single_row_recall_and_umbrella_pma_scope_guards(tmp_path: Path) -> None:
    """DK-16 & DK-31: Verify firm matching, umbrella-PMA model/catalog scope guard,
    and single-row ROW_NUMBER() predicate selection without MIN()/ANY_VALUE() stitching."""
    # DK-16: Elcam Medical vs Tandem Diabetes Care must NOT match
    assert not firms_match("TANDEM DIABETES CARE, INC.", "ELCAM MEDICAL, INC.")
    assert firms_match("TANDEM DIABETES CARE, INC.", "TANDEM DIABETES CARE INC")

    # DK-31: SAPIEN 3 Ultra RESILIA (9755RSL23A) under P140031 must NOT match Certitude Z-0293-2018 (9600CT20A-29A)
    certitude_recall = {
        "recall_number": "Z-0293-2018",
        "product_code": "NPT",
        "product_description": (
            "Edwards Certitude Delivery System, Model Numbers: 9600CT20A, 9600CT23A, 9600CT26A, 9600CT29A"
        ),
        "code_info": "Lots 61001..61999",
    }
    sapien_event = {
        "mdr_report_key": "22000001",
        "pma_pmn_number": "P140031",
        "product_code": "NPT",
        "model_number": "9755RSL23A",
        "catalog_number": "9755RSL23A",
    }
    other_pc_event = {
        "mdr_report_key": "22000002",
        "pma_pmn_number": "P140031",
        "product_code": "NPU",
        "model_number": "",
        "catalog_number": "",
    }
    matching_certitude_event = {
        "mdr_report_key": "10212050",
        "pma_pmn_number": "P140031",
        "product_code": "NPT",
        "model_number": "",
        "catalog_number": "9600CT23A",
    }
    assert not event_matches_recall_scope(sapien_event, certitude_recall)
    assert not event_matches_recall_scope(other_pc_event, certitude_recall)
    assert event_matches_recall_scope(matching_certitude_event, certitude_recall)

    # SQL end-to-end check for DK-16 single-row ROW_NUMBER() (no cross-row MIN stitching)
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "k_number": "K111210",
                    "product_code": "LZG",
                    "applicant": "TANDEM DIABETES CARE, INC.",
                    "device_name": "T:SLIM PUMP",
                    "decision_date": "2011-11-18",
                },
                {
                    "k_number": "K122953",
                    "product_code": "LZG",
                    "applicant": "TANDEM DIABETES CARE, INC.",
                    "device_name": "T:SLIM CARTRIDGE",
                    "decision_date": "2013-02-01",
                },
                {
                    "k_number": "K192659",
                    "product_code": "LZG",
                    "applicant": "TANDEM DIABETES CARE, INC.",
                    "device_name": "T:SLIM X2",
                    "decision_date": "2019-12-13",
                },
            ]
        ),
        ref_dir / "510k.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "cfres_id": "1001",
                    "product_res_number": "Z-0827-2014",
                    "res_event_number": "67001",
                    "product_code": "LZG",
                    "recalling_firm": "TANDEM DIABETES CARE, INC.",
                    "recall_status": "Terminated",
                    "event_date_initiated": "2014-01-10",
                    "event_date_terminated": "2015-06-01",
                    "reason_for_recall": "Cartridge leak issue.",
                    "product_description": "t:slim cartridge",
                    "root_cause_description": "Design",
                    "k_numbers": ["K111210"],
                    "pma_numbers": [],
                },
                # Cross-linked third-party vendor recall (Elcam Medical) attached to K122953
                {
                    "cfres_id": "1002",
                    "product_res_number": "Z-2748-2015",
                    "res_event_number": "71880",
                    "product_code": "LZG",
                    "recalling_firm": "ELCAM MEDICAL, INC.",
                    "recall_status": "Terminated",
                    "event_date_initiated": "2015-08-01",
                    "event_date_terminated": "2016-05-01",
                    "reason_for_recall": "Stopcock crack.",
                    "product_description": "Elcam stopcock",
                    "root_cause_description": "Material",
                    "k_numbers": ["K122953"],
                    "pma_numbers": [],
                },
            ]
        ),
        ref_dir / "recall.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "recall_number": "Z-0827-2014",
                    "event_id": "67001",
                    "classification": "Class I",
                    "status": "Terminated",
                    "recall_initiation_date": "20140110",
                    "termination_date": "20150601",
                },
                {
                    "recall_number": "Z-2748-2015",
                    "event_id": "71880",
                    "classification": "Class I",
                    "status": "Terminated",
                    "recall_initiation_date": "20150801",
                    "termination_date": "20160501",
                },
            ]
        ),
        ref_dir / "enforcement.parquet",
    )
    events_path = tmp_path / "events_510k.parquet"
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "mdr_report_key": f"500{i}",
                    "pma_pmn_number": "K192659",
                    "event_type": "Death",
                    "date_of_event": f"2022010{i}",
                    "date_received": f"2022011{i}",
                    "product_code": "LZG",
                    "brand_name": "T:SLIM X2",
                    "generic_name": "INSULIN PUMP",
                    "manufacturer_d_name": "TANDEM DIABETES CARE, INC.",
                }
                for i in range(1, 5)
            ]
        ),
        events_path,
    )
    con = duckdb.connect()
    try:
        out = scan_inv_link_510k(con, str(events_path), ref_dir)
        lin_witnesses = [
            w for w in out["witnesses"] if w["sub_rule"] == "recalled_predicate_lineage"
        ]
        assert len(lin_witnesses) == 1
        ev = lin_witnesses[0]["evidence"]
        # Must consistently pair K111210 with Z-0827-2014 and 20140110 (all from ONE row!)
        assert ev["predecessor_k_number"] == "K111210"
        assert ev["predecessor_recall_number"] == "Z-0827-2014"
        assert ev["predecessor_recall_date"] == "20140110"
    finally:
        con.close()


def test_dk27_29_servicing_boilerplate_and_unit_fields_and_dk25_brand_norm() -> None:
    """DK-27/29: 21 CFR 803.52(f)(11)(iii) servicing MDRs and distinct manufacture dates/UDIs
    must not trigger INV-CLONE; DK-25: UNK vs UNKNOWN brand merges into one cluster."""
    alaris_servicing = (
        "Per 803.52(f)(11)(iii) the information provided represents all of the known information "
        "for this planned preventive maintenance or recall remediation service event. The Alaris "
        "8100 pump module underwent keypad bezel replacement during depot calibration and passed "
        "post-service verification testing. There was no reported patient involvement."
    )
    records_alaris = [
        {
            "mdr_report_key": f"9100{i}",
            "report_number": f"3004056078-2022-000{i}",
            "date_of_event": "20220510",
            "date_received": "20220520",
            "manufacturer_d_name": "CAREFUSION 303 INC",
            "brand_name": "ALARIS PUMP MODULE",
            "model_number": "8100",
            "device_date_of_manufacturer": f"20180{i}15",
            "udi_di": f"008854030000{i}",
            "product_problems": f"Problem_{i}",
            "event_type": "Malfunction",
            "narrative": alaris_servicing,
        }
        for i in range(1, 6)
    ]
    assert detect_clone_clusters_in_memory(records_alaris, min_distinct_reports=3) == []

    # Distinct unit manufacture dates also separate non-servicing narratives
    rich_text = (
        "Infusion pump experienced unexpected occlusion alarm failure during nocturnal basal "
        "delivery resulting in battery fault code E-412, requiring replacement module swap "
        "and diagnostic telemetry log extraction by hospital biomedical engineering staff."
    )
    _, ck1 = compute_clone_fingerprint(
        manufacturer_name="ACME",
        brand_name="PUMP-8100",
        date_of_event="20240101",
        lot_or_model="8100",
        narrative=rich_text,
        device_date_of_manufacturer="20200101",
    )
    _, ck2 = compute_clone_fingerprint(
        manufacturer_name="ACME",
        brand_name="PUMP-8100",
        date_of_event="20240101",
        lot_or_model="8100",
        narrative=rich_text,
        device_date_of_manufacturer="20210615",
    )
    assert ck1 is not None and ck2 is not None and ck1 != ck2

    # DK-25: 'UNK' and 'UNKNOWN' brand names normalize identically
    _, ck_unk = compute_clone_fingerprint(
        manufacturer_name="CYBERONICS, INC.",
        brand_name="UNK",
        date_of_event="20100101",
        lot_or_model="LEAD",
        narrative=rich_text,
    )
    _, ck_unknown = compute_clone_fingerprint(
        manufacturer_name="CYBERONICS, INC.",
        brand_name="UNKNOWN",
        date_of_event="20100101",
        lot_or_model="LEAD",
        narrative=rich_text,
    )
    assert ck_unk is not None and ck_unk == ck_unknown


def test_dk05_06_09_literature_cohort_proxy_guarded_in_inv_time() -> None:
    """DK-05/06/09: Retrospective Literature cohort-start proxies must not fire clearance_after_event."""
    lit_row = {
        "mdr_report_key": "50524328",
        "event_type": "Death",
        "date_of_event": "20140901",
        "date_received": "20260410",
        "pma_pmn_number": "P230007",
        "source_type": ["Literature"],
    }
    res, w = evaluate_event_temporal_smt(lit_row, clearance_date="20240401")
    assert res.status == "sat"
    assert w is None
