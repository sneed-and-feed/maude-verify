"""Stratified 32-case docket builder with strict 3-tier proof_backing separation."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from maude_verify.config import (
    CLUSTERS_PATH,
    DOCKET_MD_PATH,
    DOCKET_PATH,
    OPENFDA_API_BASE,
    PREVALENCE_PATH,
)
from maude_verify.schemas import DocketEntry, Witness

TARGET_QUOTAS: list[tuple[str, str, int, str]] = [
    # Tier 1: Z3_SMT_UNSAT (10 cases)
    ("INV-TIME-DAG", "manufacture_after_event", 2, "Tier1-Temporal-MfgAfterEvent"),
    ("INV-TIME-DAG", "event_after_received", 1, "Tier1-Temporal-EventAfterRec"),
    ("INV-TIME-DAG", "implant_after_explant", 1, "Tier1-Temporal-ImplantAfterExplant"),
    ("INV-TIME-DAG", "manufacture_after_expiration", 1, "Tier1-Temporal-MfgAfterExp"),
    ("INV-TIME-DAG", "clearance_after_event", 1, "Tier1-Temporal-PreClearance"),
    ("INV-COUNT-SMT", "severe_event_requires_event_count", 2, "Tier1-Count-SevereZeroNOE"),
    ("INV-COUNT-SMT", "non_summary_single_event", 1, "Tier1-Count-NonSummaryMultiNOE"),
    ("INV-COUNT-SMT", "death_requires_itemized_patient", 1, "Tier1-Count-DeathZeroPatArr"),
    ("INV-COUNT-SMT", "severe_event_requires_device", 1, "Tier1-Count-SevereZeroDevArr"),
    # Tier 2: Deterministic EXACT_ARITHMETIC / GRAPH_REACHABILITY (14 cases)
    ("INV-RECLASS", "death_to_malfunction_downgrade", 2, "Tier2-Reclass-DeathToMalf"),
    ("INV-RECLASS", "death_to_injury_downgrade", 1, "Tier2-Reclass-DeathToInj"),
    ("INV-RECLASS", "patient_outcome_erasure", 1, "Tier2-Reclass-OutcomeErasure"),
    ("INV-LINK-510K", "post_termination_severe_cluster", 2, "Tier2-Link-PostTermCluster"),
    ("INV-LINK-510K", "recalled_predicate_lineage", 1, "Tier2-Link-PredicateLineage"),
    ("INV-LINK-510K", "recall_death_zero_mdr", 1, "Tier2-Link-RecallZeroDeath"),
    ("INV-LINK-510K", "unrecalled_death_cluster", 1, "Tier2-Link-UnrecalledDeaths"),
    ("INV-SCHEMA", "death_as_malfunction", 2, "Tier2-Schema-DeathAsMalf"),
    ("INV-SCHEMA", "death_event_no_death_outcome", 1, "Tier2-Schema-DeathNoOutcome"),
    ("INV-SCHEMA", "future_date", 1, "Tier2-Schema-FutureDate"),
    ("INV-SCHEMA", "date_added_before_received", 1, "Tier2-Schema-AddedBeforeRec"),
    # Tier 3: HEURISTIC_SCREEN (8 cases: 5 INV-CLONE + 3 INV-XREF-LIT)
    ("INV-CLONE", "high_entropy_death_replay", 2, "Tier3-Clone-DeathReplay"),
    ("INV-CLONE", "high_entropy_batch_replay", 3, "Tier3-Clone-BatchReplay"),
    ("INV-XREF-LIT", "literature_signal_contamination", 3, "Tier3-Lit-Contamination"),
]


def _default_red_team_hypotheses(inv_id: str, sub_rule: str) -> list[str]:
    if inv_id == "INV-TIME-DAG":
        return [
            "Check whether date typo (MM/DD swap or single-digit year typo) explains inversion in mdr_text narrative.",
            "Check whether device is refurbish/remanufactured or IDE/clinical-trial exempt.",
            "Verify exact field values on live openFDA API via mdr_report_key.",
        ]
    if inv_id == "INV-COUNT-SMT":
        return [
            "Check whether multiple device[] entries represent components/accessories of a single kit rather than distinct devices.",
            "Check whether patient[] array duplicates patient_sequence_number across supplemental submissions.",
            "Verify exact counts against live openFDA API JSON.",
        ]
    if inv_id == "INV-RECLASS":
        return [
            "Check follow-up mdr_text narrative to see if manufacturer explicitly documented death was unrelated to device or originally misattributed.",
            "Confirm whether FDA/manufacturer follow-up intentionally corrected initial user-facility error.",
            "Verify all versions sharing report_number on live openFDA API.",
        ]
    if inv_id == "INV-LINK-510K":
        return [
            "Check whether post-termination events reflect pre-recall implanted devices still in situ (explant/latency lag) rather than ongoing distribution.",
            "Check whether a newer 510(k) or recall exists under a sibling K-number or firm acquisition name.",
            "Verify exact pma_pmn_number and recall termination details on live openFDA recall/510k/enforcement APIs.",
        ]
    if inv_id == "INV-SCHEMA":
        return [
            "Check mdr_text narrative to confirm whether a patient death actually occurred (true silent death-as-malfunction) or patient outcome code was miscoded.",
            "Check whether date_added < date_received reflects legacy 1990s CDRH database migration artifacts.",
            "Verify live openFDA JSON fields verbatim.",
        ]
    if inv_id == "INV-CLONE":
        return [
            "Check whether distinct report_numbers actually describe distinct patients in a multi-patient clinical incident using a shared template narrative.",
            "Check whether manufacturer submitted batch-replayed gateway duplicates with identical lot/event_date/narrative.",
            "Compare full mdr_text across at least 3 distinct report_numbers on live openFDA API.",
        ]
    return [
        "Search PubMed, Europe PMC, and arXiv for MAUDE disproportionality, safety-signal, or NLP benchmark papers using this product_code or device family.",
        "Determine whether published counts/signals include the documented clone/misfiling/reclassification distortion.",
        "Document exact PMID/PMCID/arXiv IDs and verbatim claims.",
    ]


def _build_live_queries(w: Witness) -> list[str]:
    queries: list[str] = []
    if w.openfda_query:
        queries.append(f"{OPENFDA_API_BASE}/device/event.json?search={w.openfda_query}&limit=10")
    if w.report_number and (not w.openfda_query or "report_number" not in w.openfda_query):
        queries.append(
            f'{OPENFDA_API_BASE}/device/event.json?search=report_number:"{w.report_number}"&limit=20'
        )
    if w.pma_pmn_number:
        pmn = w.pma_pmn_number.strip().upper()
        if pmn.startswith("K"):
            queries.append(f'{OPENFDA_API_BASE}/device/510k.json?search=k_number:"{pmn}"&limit=5')
            queries.append(f'{OPENFDA_API_BASE}/device/recall.json?search=k_numbers:"{pmn}"&limit=10')
        elif pmn.startswith("P"):
            queries.append(f'{OPENFDA_API_BASE}/device/pma.json?search=pma_number:"{pmn}"&limit=5')
            queries.append(f'{OPENFDA_API_BASE}/device/recall.json?search=pma_numbers:"{pmn}"&limit=10')
    if w.product_code:
        queries.append(
            f'{OPENFDA_API_BASE}/device/classification.json?search=product_code:"{w.product_code}"&limit=5'
        )
    return queries


def _build_lit_terms(w: Witness) -> list[str]:
    terms: list[str] = []
    if w.product_code:
        terms.append(f'MAUDE "{w.product_code}"')
    if w.brand_name:
        terms.append(f'MAUDE "{w.brand_name}"')
    if w.generic_name:
        terms.append(f'MAUDE "{w.generic_name}" adverse events')
    if w.pma_pmn_number:
        terms.append(f'"{w.pma_pmn_number}" FDA')
    return terms[:4]


def _synthesize_xref_lit_witnesses(
    all_clusters: list[dict[str, Any]],
) -> list[Witness]:
    """Build Tier 3 INV-XREF-LIT literature-contamination targets stratified across anomaly families."""
    by_source_inv: dict[str, list[dict[str, Any]]] = {}
    for c in all_clusters:
        inv_src = str(c.get("invariant_id") or "")
        by_source_inv.setdefault(inv_src, []).append(c)

    for bucket in by_source_inv.values():
        bucket.sort(
            key=lambda c: (
                int(c.get("death_count", 0)) * 50 + int(c.get("hit_count", 0)),
                int(c.get("hit_count", 0)),
            ),
            reverse=True,
        )

    # Round-robin across distinct source invariant families so DK-30..DK-32 span
    # (1) silent death-as-malfunction, (2) high-entropy clone inflation, and (3) recall/reclass clusters.
    preferred_order = ["INV-SCHEMA", "INV-CLONE", "INV-LINK-510K", "INV-RECLASS"]
    ordered_candidates: list[dict[str, Any]] = []
    max_depth = max((len(v) for v in by_source_inv.values()), default=0)
    for depth in range(max_depth):
        for inv_src in preferred_order:
            bucket = by_source_inv.get(inv_src) or []
            if depth < len(bucket):
                ordered_candidates.append(bucket[depth])

    witnesses: list[Witness] = []
    seen_pc: set[str] = set()
    seen_mfr: set[str] = set()
    for c in ordered_candidates:
        pc = (c.get("product_code") or "").strip()
        mfr = (c.get("manufacturer_name") or "UNKNOWN").strip()
        if not pc or pc == "UNK" or pc in seen_pc or mfr.upper() in seen_mfr:
            continue
        keys = c.get("sample_mdr_keys") or []
        if not keys:
            continue
        seen_pc.add(pc)
        seen_mfr.add(mfr.upper())
        inv_src = c.get("invariant_id")
        sub_src = c.get("sub_rule")
        hits = int(c.get("hit_count", 0))
        deaths = int(c.get("death_count", 0))
        # Preserve stratified round-robin priority in severity_score so top 3 cover 3 distinct families
        rank_bonus = max(0, 6 - len(witnesses))
        witnesses.append(
            Witness(
                invariant_id="INV-XREF-LIT",
                sub_rule="literature_signal_contamination",
                proof_backing="HEURISTIC_SCREEN",
                proof_tier=3,
                mdr_report_key=str(keys[0]),
                report_number=(c.get("sample_report_numbers") or [None])[0],
                related_keys=[str(k) for k in keys[:10]],
                product_code=pc,
                manufacturer_name=mfr,
                event_type="Death" if deaths > 0 else "Systemic Cluster",
                severity_score=round(90.0 + rank_bonus + min(deaths * 0.01, 3.0), 2),
                summary=(
                    f"Downstream literature & ML-benchmark contamination audit target for "
                    f"product_code {pc} ({mfr}): {hits:,} {inv_src}:{sub_src} hits "
                    f"({deaths:,} death-associated) potentially distorting published MAUDE analyses."
                ),
                evidence={
                    "source_invariant": inv_src,
                    "source_sub_rule": sub_src,
                    "source_proof_backing": c.get("proof_backing"),
                    "cluster_hit_count": hits,
                    "cluster_death_count": deaths,
                    "cluster_injury_count": int(c.get("injury_count", 0)),
                    "sample_report_numbers": c.get("sample_report_numbers") or [],
                },
                openfda_query=f'device.device_report_product_code:"{pc}"',
            )
        )
        if len(witnesses) >= 6:
            break
    return witnesses


def build_stratified_docket(
    invariant_results: dict[str, dict[str, Any]],
    *,
    target_size: int = 32,
) -> tuple[list[DocketEntry], dict[str, Any], list[dict[str, Any]]]:
    """Select a stratified 32-case docket strictly separated by proof_backing tier."""
    all_clusters: list[dict[str, Any]] = []
    pool_by_rule: dict[tuple[str, str], list[Witness]] = {}
    all_witnesses: list[Witness] = []

    for inv_id, res in invariant_results.items():
        all_clusters.extend(res.get("clusters") or [])
        for raw_w in res.get("witnesses") or []:
            w = Witness(**raw_w)
            pool_by_rule.setdefault((w.invariant_id, w.sub_rule), []).append(w)
            all_witnesses.append(w)

    # Synthesize INV-XREF-LIT targets from top macro clusters across distinct families
    lit_witnesses = _synthesize_xref_lit_witnesses(all_clusters)
    for w in lit_witnesses:
        pool_by_rule.setdefault((w.invariant_id, w.sub_rule), []).append(w)
        all_witnesses.append(w)

    # Sort each bucket by severity_score desc, then mdr_report_key
    for bucket in pool_by_rule.values():
        bucket.sort(key=lambda w: (-w.severity_score, w.mdr_report_key))

    selected: list[tuple[str, Witness]] = []
    used_keys: set[tuple[str, str]] = set()
    used_reports: set[str] = set()
    used_mfr_per_subrule: Counter[tuple[str, str, str]] = Counter()
    used_mfr_per_inv: Counter[tuple[str, str]] = Counter()

    def _is_duplicate(w: Witness) -> bool:
        if (w.mdr_report_key, w.sub_rule) in used_keys:
            return True
        rn = (w.report_number or "").strip()
        if rn and rn in used_reports:
            return True
        return False

    def _record(stratum: str, w: Witness) -> None:
        used_keys.add((w.mdr_report_key, w.sub_rule))
        rn = (w.report_number or "").strip()
        if rn:
            used_reports.add(rn)
        mfr = (w.manufacturer_name or "UNK").strip().upper()
        used_mfr_per_subrule[(w.invariant_id, w.sub_rule, mfr)] += 1
        used_mfr_per_inv[(w.invariant_id, mfr)] += 1
        selected.append((stratum, w))

    def _pick_from_bucket(inv_id: str, sub_rule: str, quota: int, stratum: str) -> int:
        picked = 0
        bucket = pool_by_rule.get((inv_id, sub_rule), [])
        # First pass: strict distinct manufacturer per sub_rule (<= 1) and per invariant (<= 2)
        for w in bucket:
            if picked >= quota:
                break
            if _is_duplicate(w):
                continue
            mfr = (w.manufacturer_name or "UNK").strip().upper()
            if (
                used_mfr_per_subrule[(w.invariant_id, w.sub_rule, mfr)] >= 1
                or used_mfr_per_inv[(w.invariant_id, mfr)] >= 2
            ):
                continue
            _record(stratum, w)
            picked += 1
        # Second pass: relax manufacturer cap while still preserving report_number uniqueness
        if picked < quota:
            for w in bucket:
                if picked >= quota:
                    break
                if _is_duplicate(w):
                    continue
                _record(stratum, w)
                picked += 1
        return picked

    for inv_id, sub_rule, quota, stratum in TARGET_QUOTAS:
        _pick_from_bucket(inv_id, sub_rule, quota, stratum)

    # Backfill to exact target_size if any sub-rule had fewer hits than its quota
    if len(selected) < target_size:
        backfill_candidates = sorted(
            all_witnesses,
            key=lambda w: (w.proof_tier, -w.severity_score, w.mdr_report_key),
        )
        # First backfill pass respects manufacturer diversity
        for w in backfill_candidates:
            if len(selected) >= target_size:
                break
            if _is_duplicate(w):
                continue
            mfr = (w.manufacturer_name or "UNK").strip().upper()
            if used_mfr_per_inv[(w.invariant_id, mfr)] >= 2:
                continue
            _record(f"Tier{w.proof_tier}-Backfill-{w.invariant_id}", w)
        # Second backfill pass if still short
        for w in backfill_candidates:
            if len(selected) >= target_size:
                break
            if _is_duplicate(w):
                continue
            _record(f"Tier{w.proof_tier}-Backfill-{w.invariant_id}", w)

    # Order cleanly: Tier 1 first, then Tier 2, then Tier 3, highest severity first within tier
    selected.sort(key=lambda item: (item[1].proof_tier, item[1].invariant_id, -item[1].severity_score))
    selected = selected[:target_size]

    entries: list[DocketEntry] = []
    for idx, (stratum, w) in enumerate(selected, start=1):
        docket_id = f"DK-{idx:02d}"
        keys = [w.mdr_report_key] + [k for k in w.related_keys if k != w.mdr_report_key]
        reports: list[str] = []
        if w.report_number:
            reports.append(w.report_number)
        for rn in w.evidence.get("sample_report_numbers") or []:
            if rn and rn not in reports:
                reports.append(str(rn))

        recall_nums: list[str] = []
        for rk in ("recall_number", "predecessor_recall_number"):
            val = w.evidence.get(rk)
            if val and str(val) not in recall_nums:
                recall_nums.append(str(val))

        entries.append(
            DocketEntry(
                docket_id=docket_id,
                invariant_id=w.invariant_id,
                sub_rule=w.sub_rule,
                proof_backing=w.proof_backing,
                proof_tier=w.proof_tier,
                stratum=stratum,
                priority_rank=idx,
                mdr_report_keys=keys[:12],
                report_numbers=reports[:10],
                product_code=w.product_code,
                brand_name=w.brand_name,
                manufacturer_name=w.manufacturer_name,
                pma_pmn_number=w.pma_pmn_number,
                recall_numbers=recall_nums,
                witness=w,
                live_verification_queries=_build_live_queries(w),
                literature_search_terms=_build_lit_terms(w),
                red_team_hypotheses=_default_red_team_hypotheses(w.invariant_id, w.sub_rule),
            )
        )

    # Strict 3-tier prevalence summary (never blending counts across tiers)
    tier_summary: dict[str, Any] = {
        "tier_1_z3_smt_unsat": {},
        "tier_2_deterministic": {},
        "tier_3_heuristic_screen": {},
    }
    for inv_id, res in invariant_results.items():
        tier = int(res["proof_tier"])
        bucket_key = (
            "tier_1_z3_smt_unsat"
            if tier == 1
            else ("tier_2_deterministic" if tier == 2 else "tier_3_heuristic_screen")
        )
        tier_summary[bucket_key][inv_id] = {
            "proof_backing": res["proof_backing"],
            "prevalence": res["prevalence"],
            "smt_proofs_exported": len(res.get("smt_files_written") or []),
        }

    return entries, tier_summary, all_clusters


def render_docket_markdown(
    entries: list[DocketEntry],
    prevalence_doc: dict[str, Any],
) -> str:
    """Render human-readable data/docket.md with strict 3-tier provenance separation."""
    lines = [
        "# Wave 1 Stratified Forensic Docket (`maude-verify`)",
        "",
        f"- **openFDA `last_updated`**: `{prevalence_doc.get('openfda_last_updated', 'unknown')}`",
        f"- **Total MAUDE `device/event` records scanned**: `{prevalence_doc.get('total_events_scanned', 0):,}`",
        f"- **Docket size**: `{len(entries)}` stratified cases",
        "- **License & Terms**: openFDA CC0 1.0 (https://open.fda.gov/license/) — unvalidated public regulatory data.",
        "",
        "> [!IMPORTANT]",
        "> Counts across **Tier 1 (`Z3_SMT_UNSAT`)**, **Tier 2 (Deterministic)**, and **Tier 3 (`HEURISTIC_SCREEN`)** are strictly separated and never summed or blended.",
        "",
    ]

    for tier_num, heading in (
        (1, "## Tier 1 — Formal Z3 `QF_LIA` UNSAT Proofs (`Z3_SMT_UNSAT`)"),
        (2, "## Tier 2 — Deterministic Checks (`EXACT_ARITHMETIC` / `GRAPH_REACHABILITY`)"),
        (3, "## Tier 3 — Heuristic Triage Screens (`HEURISTIC_SCREEN`)"),
    ):
        tier_entries = [e for e in entries if e.proof_tier == tier_num]
        lines.append(heading)
        lines.append("")
        lines.append("| Docket | Invariant | Sub-Rule | Proof Backing | Anchor MDR | Product / Mfr | Summary | Proof |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for e in tier_entries:
            prod = f"`{e.product_code or '—'}` / {(e.manufacturer_name or 'Unknown')[:28]}"
            smt = f"`{e.witness.smtlib2_ref}`" if e.witness.smtlib2_ref else "—"
            summ = e.witness.summary.replace("|", "\\|")
            lines.append(
                f"| **{e.docket_id}** | `{e.invariant_id}` | `{e.sub_rule}` | "
                f"`{e.proof_backing}` | `{e.witness.mdr_report_key}` | {prod} | {summ} | {smt} |"
            )
        lines.append("")

    return "\n".join(lines) + "\n"


def write_wave1_outputs(
    entries: list[DocketEntry],
    prevalence_doc: dict[str, Any],
    clusters: list[dict[str, Any]],
    *,
    docket_path: Path = DOCKET_PATH,
    docket_md_path: Path = DOCKET_MD_PATH,
    prevalence_path: Path = PREVALENCE_PATH,
    clusters_path: Path = CLUSTERS_PATH,
) -> None:
    docket_path.parent.mkdir(parents=True, exist_ok=True)
    docket_path.write_text(
        json.dumps([e.model_dump() for e in entries], indent=2) + "\n",
        encoding="utf-8",
    )
    docket_md_path.write_text(
        render_docket_markdown(entries, prevalence_doc),
        encoding="utf-8",
    )
    prevalence_path.write_text(
        json.dumps(prevalence_doc, indent=2) + "\n",
        encoding="utf-8",
    )
    clusters_path.write_text(
        json.dumps(clusters, indent=2) + "\n",
        encoding="utf-8",
    )
