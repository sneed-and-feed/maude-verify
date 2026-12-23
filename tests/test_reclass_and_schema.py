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
