"""Synthetic planted-bug tests for INV-RECLASS, INV-SCHEMA, and Initial/Followup guards."""

from __future__ import annotations

from maude_verify.invariants.inv_clone import detect_clone_clusters_in_memory
from maude_verify.invariants.inv_reclass import detect_chain_reclassifications
from maude_verify.invariants.inv_schema import check_record_schema_anomalies


def test_planted_death_to_malfunction_downgrade_caught() -> None:
    records = [
        {
            "mdr_report_key": "800001",
            "report_number": "2020100-2025-00042",
            "date_received": "20250110",
            "is_initial": True,
            "event_type": "Death",
            "has_death_outcome": True,
            "patient_outcomes_joined": "Death",
            "product_code": "NIQ",
            "manufacturer_d_name": "SYNTH CORP",
        },
        {
            "mdr_report_key": "800002",
            "report_number": "2020100-2025-00042",
            "date_received": "20250315",
            "is_initial": False,
            "event_type": "Malfunction",
            "has_death_outcome": False,
            "patient_outcomes_joined": "",
            "product_code": "NIQ",
            "manufacturer_d_name": "SYNTH CORP",
        },
    ]
    hits = detect_chain_reclassifications(records)
    assert len(hits) == 1
    assert hits[0].invariant_id == "INV-RECLASS"
    assert hits[0].sub_rule == "death_to_malfunction_downgrade"
    assert hits[0].proof_backing == "EXACT_ARITHMETIC"


def test_legitimate_severity_escalation_not_flagged() -> None:
    records = [
        {
            "mdr_report_key": "800010",
            "report_number": "2020100-2025-00099",
            "date_received": "20250110",
            "is_initial": True,
            "event_type": "Malfunction",
            "has_death_outcome": False,
        },
        {
            "mdr_report_key": "800011",
            "report_number": "2020100-2025-00099",
            "date_received": "20250201",
            "is_initial": False,
            "event_type": "Death",
            "has_death_outcome": True,
        },
    ]
    assert detect_chain_reclassifications(records) == []


def test_planted_death_as_malfunction_and_schema_corruptions() -> None:
    row = {
        "mdr_report_key": "800020",
        "report_number": "2020100-2025-00100",
        "event_type": "Malfunction",
        "has_death_outcome": True,
        "death_outcome_count": 1,
        "patient_array_len": 1,
        "patient_outcomes_joined": "Death|Hospitalization",
        "date_of_event": "20250105",
        "date_received": "20250201",
        "date_added": "20241001",
        "device_date_of_manufacturer": "19000101",
    }
    hits = check_record_schema_anomalies(row, snapshot_yyyymmdd="20261223")
    rules = {h.sub_rule for h in hits}
    assert "death_as_malfunction" in rules
    assert "sentinel_date" in rules
    assert "date_added_before_received" in rules


def test_initial_followup_same_report_number_not_flagged_as_clone() -> None:
    rich_narrative = (
        "During percutaneous coronary intervention on a 68-year-old male patient with "
        "calcified left anterior descending artery stenosis, the guide catheter tip "
        "fractured inside the proximal vessel segment requiring snare retrieval under "
        "fluoroscopy and surgical backup standby with elevated troponin measurements."
    )
    records = [
        {
            "mdr_report_key": "800031",
            "report_number": "3001234-2025-00555",
            "date_of_event": "20250401",
            "date_received": "20250410",
            "manufacturer_d_name": "CARDIO LABS",
            "brand_name": "GUIDEPRO 6F",
            "lot_number": "LOT-9912A",
            "narrative": rich_narrative,
            "event_type": "Injury",
        },
        {
            "mdr_report_key": "800032",
            "report_number": "3001234-2025-00555",
            "date_of_event": "20250401",
            "date_received": "20250510",
            "manufacturer_d_name": "CARDIO LABS",
            "brand_name": "GUIDEPRO 6F",
            "lot_number": "LOT-9912A",
            "narrative": rich_narrative,
            "event_type": "Injury",
        },
        {
            "mdr_report_key": "800033",
            "report_number": "3001234-2025-00555",
            "date_of_event": "20250401",
            "date_received": "20250610",
            "manufacturer_d_name": "CARDIO LABS",
            "brand_name": "GUIDEPRO 6F",
            "lot_number": "LOT-9912A",
            "narrative": rich_narrative,
            "event_type": "Injury",
        },
    ]
    # All 3 share report_number -> legitimate Initial + 2 Followups -> 0 clone hits!
    assert detect_clone_clusters_in_memory(records, min_distinct_reports=3) == []


def test_fda_single_letter_d_outcome_code_handled_accurately() -> None:
    # Death event with single-letter 'D' outcome code MUST NOT be flagged as death_event_no_death_outcome
    row_death_d = {
        "mdr_report_key": "800040",
        "event_type": "Death",
        "has_death_outcome": False,  # simulates legacy parquet flag before harvest fix
        "patient_array_len": 1,
        "patient_outcomes_joined": "D|Life Threatening|R",
    }
    rules_d = {h.sub_rule for h in check_record_schema_anomalies(row_death_d)}
    assert "death_event_no_death_outcome" not in rules_d

    # Malfunction event with single-letter 'D' outcome code MUST be caught as death_as_malfunction
    row_malf_d = {
        "mdr_report_key": "800041",
        "event_type": "Malfunction",
        "has_death_outcome": False,
        "patient_array_len": 1,
        "patient_outcomes_joined": "D|H",
    }
    rules_m = {h.sub_rule for h in check_record_schema_anomalies(row_malf_d)}
    assert "death_as_malfunction" in rules_m

    # Death event with only non-Death/non-D outcomes IS caught
    row_true_mismatch = {
        "mdr_report_key": "800042",
        "event_type": "Death",
        "has_death_outcome": False,
        "patient_array_len": 1,
        "patient_outcomes_joined": "Hospitalization|Other",
    }
    rules_t = {h.sub_rule for h in check_record_schema_anomalies(row_true_mismatch)}
    assert "death_event_no_death_outcome" in rules_t


def test_docket_enforces_unique_report_numbers_and_multifamily_lit() -> None:
    from maude_verify.docket import build_stratified_docket
    from maude_verify.schemas import Witness

    w1 = Witness(
        invariant_id="INV-RECLASS",
        sub_rule="death_to_malfunction_downgrade",
        proof_backing="EXACT_ARITHMETIC",
        proof_tier=2,
        mdr_report_key="901",
        report_number="SAME-REP-001",
        manufacturer_name="ATRIUM",
        product_code="DSY",
        severity_score=95.0,
        summary="Duplicate report number case 1.",
    )
    w2 = Witness(
        invariant_id="INV-RECLASS",
        sub_rule="death_to_malfunction_downgrade",
        proof_backing="EXACT_ARITHMETIC",
        proof_tier=2,
        mdr_report_key="902",
        report_number="SAME-REP-001",
        manufacturer_name="ATRIUM",
        product_code="KDQ",
        severity_score=95.0,
        summary="Duplicate report number case 2.",
    )
    w3 = Witness(
        invariant_id="INV-RECLASS",
        sub_rule="death_to_malfunction_downgrade",
        proof_backing="EXACT_ARITHMETIC",
        proof_tier=2,
        mdr_report_key="903",
        report_number="OTHER-REP-002",
        manufacturer_name="UNOMEDICAL",
        product_code="FPA",
        severity_score=95.0,
        summary="Distinct manufacturer report number case 3.",
    )
    entries, _, _ = build_stratified_docket(
        {
            "INV-RECLASS": {
                "proof_backing": "EXACT_ARITHMETIC",
                "proof_tier": 2,
                "prevalence": {},
                "clusters": [],
                "witnesses": [w1.model_dump(), w2.model_dump(), w3.model_dump()],
            }
        },
        target_size=10,
    )
    rns = [e.witness.report_number for e in entries]
    assert rns.count("SAME-REP-001") == 1
    assert "OTHER-REP-002" in rns

