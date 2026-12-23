"""Synthetic planted-bug tests for INV-CLONE entropy/ASR guards and INV-LINK-510K strict keys."""

from __future__ import annotations

from maude_verify.invariants.inv_clone import detect_clone_clusters_in_memory
from maude_verify.invariants.inv_link_510k import (
    recall_cites_death,
    strict_match_event_to_recall_keys,
)
from maude_verify.logic.fingerprints import compute_clone_fingerprint


def test_low_entropy_boilerplate_and_asr_summary_rejected() -> None:
    boilerplate = (
        "The device was not returned for evaluation. No additional information is "
        "available. No patient injury reported. Manufacturer has not received the device."
    )
    nh, ch = compute_clone_fingerprint(
        manufacturer_name="ACME",
        brand_name="WIDGET",
        date_of_event="20250101",
        lot_or_model="L1",
        narrative=boilerplate,
    )
    assert nh is None and ch is None

    rich_narrative = (
        "Patient experienced sudden loss of pacing capture 14 hours after dual-chamber "
        "generator replacement with impedance rising above 2800 ohms on ventricular lead "
        "channel B2 requiring emergent external pacing and lead revision in electrophysiology lab."
    )
    # ASR / VMSR summary report flag must be excluded
    nh_asr, ch_asr = compute_clone_fingerprint(
        manufacturer_name="ACME",
        brand_name="PACER-X",
        date_of_event="20250101",
        lot_or_model="L1",
        narrative=rich_narrative,
        summary_report_flag="Y",
        noe_summarized=1,
    )
    assert nh_asr is None and ch_asr is None

    # noe_summarized > 1 must also be excluded
    nh_sum, ch_sum = compute_clone_fingerprint(
        manufacturer_name="ACME",
        brand_name="PACER-X",
        date_of_event="20250101",
        lot_or_model="L1",
        narrative=rich_narrative,
        summary_report_flag="N",
        noe_summarized=18,
    )
    assert nh_sum is None and ch_sum is None


def test_high_entropy_multi_report_replay_loop_caught() -> None:
    rich_narrative = (
        "An insulin infusion pump reservoir occlusion alarm failed to sound during nocturnal "
        "basal delivery resulting in diabetic ketoacidosis with arterial pH 7.12, blood glucose "
        "584 mg/dL, ICU admission for intravenous insulin drip and potassium repletion at county hospital."
    )
    records = [
        {
            "mdr_report_key": f"70000{i}",
            "report_number": f"3009999-2025-000{i}",
            "date_of_event": "20250214",
            "date_received": "20250220",
            "manufacturer_d_name": "GLUCO TECH INC",
            "brand_name": "INSULFLOW 400",
            "lot_number": "LOT-44291X",
            "product_code": "LZG",
            "event_type": "Injury",
            "narrative": rich_narrative,
        }
        for i in range(1, 6)
    ]
    hits = detect_clone_clusters_in_memory(records, min_distinct_reports=3)
    assert len(hits) == 1
    assert hits[0].invariant_id == "INV-CLONE"
    assert hits[0].proof_backing == "HEURISTIC_SCREEN"
    assert hits[0].proof_tier == 3
    assert hits[0].evidence["distinct_report_numbers"] == 5


def test_loose_openfda_k_number_rejected_for_exact_pma_pmn() -> None:
    recall_keys = {"K210999"}
    # Event has loose openfda.k_number matching K210999, but raw pma_pmn_number is K180111
    event_loose_only = {
        "mdr_report_key": "600001",
        "pma_pmn_number": "K180111",
        "device": [{"openfda": {"k_number": ["K210999", "K180111"]}}],
    }
    assert strict_match_event_to_recall_keys(event_loose_only, recall_keys) is None

    # Exact raw pma_pmn_number matches
    event_exact = {
        "mdr_report_key": "600002",
        "pma_pmn_number": "k210999 ",
        "device": [{"openfda": {"k_number": []}}],
    }
    assert strict_match_event_to_recall_keys(event_exact, recall_keys) == "K210999"


def test_recall_cites_death_negation_guard() -> None:
    assert not recall_cites_death("Software bug may halt delivery. There have been no reported deaths.")
    assert not recall_cites_death("Battery depletion issue; 0 deaths reported to date.")
    assert recall_cites_death("Catheter tip detachment; 4 patient deaths and 12 serious injuries reported.")
