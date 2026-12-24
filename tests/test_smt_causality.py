"""Synthetic planted-bug & edge-case tests for INV-TIME-DAG and INV-COUNT-SMT."""

from __future__ import annotations

from maude_verify.invariants.inv_count import evaluate_event_count_smt
from maude_verify.invariants.inv_time import evaluate_event_temporal_smt
from maude_verify.logic.dates import is_sentinel_date, parse_date_interval
from maude_verify.logic.smt_causality import replay_smt2


def test_planted_event_before_manufacture_unsat_and_smt2_replay() -> None:
    row = {
        "mdr_report_key": "90000001",
        "report_number": "3000123456-2025-00001",
        "event_type": "Death",
        "device_date_of_manufacturer": "20250615",
        "date_of_event": "20240110",
        "date_received": "20250701",
        "product_code": "DXY",
        "brand_name": "TEST PUMP X",
        "manufacturer_d_name": "ACME MED",
    }
    res, witness = evaluate_event_temporal_smt(row, min_inversion_days=30)
    assert res.status == "unsat"
    assert res.sub_rule == "manufacture_after_event"
    assert witness is not None
    assert witness.proof_backing == "Z3_SMT_UNSAT"
    assert witness.proof_tier == 1
    assert "order_manufacture_le_event" in res.unsat_core

    replayed_status, replayed_core = replay_smt2(res.smtlib2)
    assert replayed_status == "unsat"
    assert "order_manufacture_le_event" in replayed_core


def test_sentinel_19000101_does_not_false_alarm_inv_time_dag() -> None:
    assert is_sentinel_date("19000101")
    assert is_sentinel_date("19700101")
    assert is_sentinel_date("99991231")

    row = {
        "mdr_report_key": "90000002",
        "event_type": "Injury",
        "device_date_of_manufacturer": "19000101",
        "date_of_event": "20240501",
        "date_received": "20240510",
    }
    res, witness = evaluate_event_temporal_smt(row, min_inversion_days=1)
    assert res.status == "sat"
    assert witness is None
    assert res.details["excluded_sentinels"]["manufacture"] == "19000101"


def test_legitimate_pre_510k_ide_clinical_study_guarded() -> None:
    row = {
        "mdr_report_key": "90000003",
        "event_type": "Injury",
        "date_of_event": "20220301",
        "date_received": "20220315",
        "pma_pmn_number": "K240123",
        "exemption_number": "G210045",
    }
    # Even though 510(k) cleared in 2024 (after 2022 event), IDE exemption guards it
    res_ide, witness_ide = evaluate_event_temporal_smt(row, clearance_date="20240601")
    assert res_ide.status == "sat"
    assert witness_ide is None

    # Without IDE exemption, commercial pre-clearance event IS caught as UNSAT
    row_comm = dict(row, exemption_number="")
    res_comm, witness_comm = evaluate_event_temporal_smt(row_comm, clearance_date="20240601")
    assert res_comm.status == "unsat"
    assert res_comm.sub_rule == "clearance_after_event"
    assert witness_comm is not None
    status, _ = replay_smt2(res_comm.smtlib2)
    assert status == "unsat"


def test_year_interval_lifting_implant_explant() -> None:
    # Same year (2022 vs 2022) must be SAT under DateInterval lifting
    iv = parse_date_interval("2022")
    assert iv is not None and iv.precision == "year"

    row_same = {
        "mdr_report_key": "90000004",
        "implant_date_year": "2022",
        "date_removed_year": "2022",
        "date_of_event": "20220601",
        "date_received": "20220615",
    }
    res_same, w_same = evaluate_event_temporal_smt(row_same, min_inversion_days=1)
    assert res_same.status == "sat"
    assert w_same is None

    # Strictly inverted years (implanted 2024, explanted 2021) must be UNSAT
    row_inv = dict(row_same, implant_date_year="2024", date_removed_year="2021")
    res_inv, w_inv = evaluate_event_temporal_smt(row_inv, min_inversion_days=1)
    assert res_inv.status == "unsat"
    assert res_inv.sub_rule == "implant_after_explant"
    assert w_inv is not None
    assert replay_smt2(res_inv.smtlib2)[0] == "unsat"


def test_inv_count_smt_conservation_and_chain_drop() -> None:
    # Case 1: itemized devices > reported number_devices_in_event
    row_dev = {
        "mdr_report_key": "90000010",
        "event_type": "Death",
        "number_devices_in_event": 1,
        "device_array_len": 4,
        "number_patients_in_event": 1,
        "patient_array_len": 1,
    }
    res, w = evaluate_event_count_smt(row_dev)
    assert res.status == "unsat"
    assert res.sub_rule == "devices_ge_itemized"
    assert w is not None and w.proof_backing == "Z3_SMT_UNSAT"
    assert replay_smt2(res.smtlib2)[0] == "unsat"

    # Case 2: Death event with explicit 0 patients
    row_zero = {
        "mdr_report_key": "90000011",
        "event_type": "Death",
        "number_patients_in_event": 0,
        "patient_array_len": 0,
    }
    res2, w2 = evaluate_event_count_smt(row_zero)
    assert res2.status == "unsat"
    assert res2.sub_rule == "death_requires_patient"
    assert w2 is not None
    assert replay_smt2(res2.smtlib2)[0] == "unsat"

    # Case 3: Follow-up chain patient count drop (5 -> 1)
    row_chain = {
        "mdr_report_key": "90000012",
        "report_number": "12345-2025-0001",
        "chain_patient_counts": [5, 1],
    }
    res3, w3 = evaluate_event_count_smt(row_chain)
    assert res3.status == "unsat"
    assert w3 is not None
    assert replay_smt2(res3.smtlib2)[0] == "unsat"


def test_inv_count_smt_noe_and_empty_arrays() -> None:
    # Non-summary report claiming noe_summarized = 12
    row_noe = {
        "mdr_report_key": "90000020",
        "event_type": "Injury",
        "summary_report_flag": "N",
        "noe_summarized": 12,
        "device_array_len": 1,
        "patient_array_len": 1,
    }
    res, w = evaluate_event_count_smt(row_noe)
    assert res.status == "unsat"
    assert res.sub_rule == "non_summary_single_event"
    assert w is not None and w.proof_backing == "Z3_SMT_UNSAT"
    assert replay_smt2(res.smtlib2)[0] == "unsat"

    # Death report with noe_summarized = 0 and 0 itemized patients
    row_zero_death = {
        "mdr_report_key": "90000021",
        "event_type": "Death",
        "summary_report_flag": "N",
        "noe_summarized": 0,
        "device_array_len": 1,
        "patient_array_len": 0,
    }
    res2, w2 = evaluate_event_count_smt(row_zero_death)
    assert res2.status == "unsat"
    assert w2 is not None
    assert replay_smt2(res2.smtlib2)[0] == "unsat"

