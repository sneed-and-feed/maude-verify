"""INV-CLONE (Tier 3, HEURISTIC_SCREEN): High-entropy batch-replay & cross-key clone loops."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import duckdb

from maude_verify.logic.fingerprints import compute_clone_fingerprint
from maude_verify.schemas import ManufacturerCluster, Witness


def detect_clone_clusters_in_memory(
    records: list[dict[str, Any]],
    *,
    min_distinct_reports: int = 3,
) -> list[Witness]:
    """Pure-Python high-entropy clone detector for unit tests & verification.

    Enforces all three domain pre-guards:
      1. Excludes ASR / VMSR summary reports (summary_report_flag='Y' or noe_summarized > 1).
      2. Excludes short / boilerplate / low-entropy narratives.
      3. Counts ONLY distinct ``report_number`` values (legitimate Initial/Followup pairs
         sharing ``report_number`` are collapsed into a single report and NEVER flagged).
    """
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        lot_or_model = rec.get("lot_number") or rec.get("model_number") or ""
        _, comp_hash = compute_clone_fingerprint(
            manufacturer_name=rec.get("manufacturer_d_name"),
            brand_name=rec.get("brand_name"),
            date_of_event=rec.get("date_of_event"),
            lot_or_model=lot_or_model,
            narrative=rec.get("narrative"),
            summary_report_flag=rec.get("summary_report_flag"),
            noe_summarized=rec.get("noe_summarized"),
            device_date_of_manufacturer=rec.get("device_date_of_manufacturer"),
            udi_di=rec.get("udi_di"),
            product_problems=rec.get("product_problems"),
        )
        if comp_hash is None:
            continue
        buckets[comp_hash].append(rec)

    witnesses: list[Witness] = []
    for comp_hash, items in buckets.items():
        distinct_reports = {
            (x.get("report_number") or "").strip()
            for x in items
            if (x.get("report_number") or "").strip()
        }
        if len(distinct_reports) < min_distinct_reports:
            continue

        deaths = sum(1 for x in items if x.get("event_type") == "Death")
        injuries = sum(1 for x in items if x.get("event_type") == "Injury")
        ordered_items = sorted(
            items,
            key=lambda x: (
                str(x.get("date_received") or ""),
                int(str(x.get("mdr_report_key") or "0"))
                if str(x.get("mdr_report_key") or "").isdigit()
                else 0,
            ),
        )
        rep = ordered_items[0]
        score = round(min(99.0, 30.0 + len(distinct_reports) * 1.5 + deaths * 5.0), 2)
        witnesses.append(
            Witness(
                invariant_id="INV-CLONE",
                sub_rule="high_entropy_batch_replay",
                proof_backing="HEURISTIC_SCREEN",
                proof_tier=3,
                mdr_report_key=str(rep["mdr_report_key"]),
                report_number=rep.get("report_number") or None,
                related_keys=[str(x["mdr_report_key"]) for x in ordered_items[:12]],
                product_code=rep.get("product_code") or None,
                brand_name=rep.get("brand_name") or None,
                generic_name=rep.get("generic_name") or None,
                manufacturer_name=rep.get("manufacturer_d_name") or None,
                pma_pmn_number=rep.get("pma_pmn_number") or None,
                event_type=rep.get("event_type") or None,
                date_received=rep.get("date_received") or None,
                severity_score=score,
                summary=(
                    f"High-entropy batch-replay clone cluster ({len(distinct_reports)} distinct "
                    f"report_numbers, {len(items)} MDRs, {deaths} Death / {injuries} Injury) "
                    f"for {rep.get('manufacturer_d_name')} / {rep.get('brand_name')} on "
                    f"date_of_event={rep.get('date_of_event')}."
                ),
                evidence={
                    "clone_key": comp_hash,
                    "distinct_report_numbers": len(distinct_reports),
                    "total_mdrs_in_cluster": len(items),
                    "death_count": deaths,
                    "injury_count": injuries,
                    "sample_report_numbers": [
                        str(x.get("report_number")) for x in ordered_items[:10] if x.get("report_number")
                    ],
                    "date_of_event": rep.get("date_of_event"),
                },
                openfda_query=f'mdr_report_key:"{rep["mdr_report_key"]}"',
            )
        )
    return witnesses


def scan_inv_clone(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    *,
    min_distinct_reports: int = 5,
    max_witnesses: int = 30,
) -> dict[str, Any]:
    """Full-corpus DuckDB scan over precomputed high-entropy clone_key fingerprints."""
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE clone_clusters AS
        SELECT
            clone_key,
            COUNT(*)::BIGINT AS total_mdrs,
            COUNT(DISTINCT report_number)::BIGINT AS distinct_report_numbers,
            SUM(CASE WHEN event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS death_count,
            SUM(CASE WHEN event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS injury_count,
            MIN(date_received) AS min_date_received,
            MAX(date_received) AS max_date_received,
            ANY_VALUE(date_of_event) AS date_of_event,
            ANY_VALUE(product_code) AS product_code,
            ANY_VALUE(brand_name) AS brand_name,
            ANY_VALUE(generic_name) AS generic_name,
            ANY_VALUE(manufacturer_d_name) AS manufacturer_d_name,
            ANY_VALUE(pma_pmn_number) AS pma_pmn_number,
            ANY_VALUE(event_type) AS sample_event_type,
            MAX(narrative_len)::INT AS narrative_len,
            LIST(mdr_report_key ORDER BY date_received, COALESCE(TRY_CAST(mdr_report_key AS BIGINT), 0), mdr_report_key)[:10] AS sample_keys,
            LIST(report_number ORDER BY date_received, COALESCE(TRY_CAST(mdr_report_key AS BIGINT), 0), mdr_report_key)[:10] AS sample_reports
        FROM read_parquet('{events_glob}')
        WHERE clone_key IS NOT NULL
          AND clone_key <> ''
          AND report_number IS NOT NULL
          AND TRIM(report_number) <> ''
          AND COALESCE(UPPER(summary_report_flag), '') <> 'Y'
          AND COALESCE(noe_summarized, 1) <= 1
        GROUP BY clone_key
        HAVING COUNT(DISTINCT report_number) >= {min_distinct_reports}
        """
    )

    agg_all = con.execute(
        """
        SELECT
            COUNT(*)::BIGINT AS clusters,
            COALESCE(SUM(total_mdrs), 0)::BIGINT AS total_mdrs,
            COALESCE(SUM(distinct_report_numbers), 0)::BIGINT AS distinct_reports,
            COALESCE(SUM(death_count), 0)::BIGINT AS deaths,
            COALESCE(SUM(injury_count), 0)::BIGINT AS injuries
        FROM clone_clusters
        """
    ).fetchone()

    agg_severe = con.execute(
        """
        SELECT
            COUNT(*)::BIGINT AS clusters,
            COALESCE(SUM(total_mdrs), 0)::BIGINT AS total_mdrs,
            COALESCE(SUM(death_count), 0)::BIGINT AS deaths
        FROM clone_clusters
        WHERE death_count > 0
        """
    ).fetchone()

    prevalence = {
        "high_entropy_batch_replay": {
            "total_clusters": int(agg_all[0] or 0),
            "total_mdrs": int(agg_all[1] or 0),
            "total_distinct_reports": int(agg_all[2] or 0),
            "deaths": int(agg_all[3] or 0),
            "injuries": int(agg_all[4] or 0),
        },
        "high_entropy_death_replay": {
            "total_clusters": int(agg_severe[0] or 0),
            "total_mdrs": int(agg_severe[1] or 0),
            "deaths": int(agg_severe[2] or 0),
        },
    }

    # Top manufacturer x product_code clone concentrations
    crows = con.execute(
        """
        SELECT
            COALESCE(NULLIF(manufacturer_d_name, ''), 'UNKNOWN') AS mfr,
            COALESCE(NULLIF(product_code, ''), 'UNK') AS pc,
            COUNT(*)::INT AS num_clusters,
            SUM(distinct_report_numbers)::INT AS total_cloned_reports,
            SUM(death_count)::INT AS deaths,
            SUM(injury_count)::INT AS injuries,
            ANY_VALUE(sample_keys) AS sample_keys,
            ANY_VALUE(sample_reports) AS sample_reports
        FROM clone_clusters
        GROUP BY 1, 2
        ORDER BY deaths DESC, total_cloned_reports DESC
        LIMIT 25
        """
    ).fetchall()
    clusters = [
        ManufacturerCluster(
            manufacturer_name=r[0],
            product_code=r[1],
            invariant_id="INV-CLONE",
            sub_rule="high_entropy_batch_replay",
            proof_backing="HEURISTIC_SCREEN",
            hit_count=int(r[3]),
            death_count=int(r[4]),
            injury_count=int(r[5]),
            sample_mdr_keys=[str(k) for k in r[6]],
            sample_report_numbers=[str(rn) for rn in r[7]],
            notes=f"{r[2]} high-entropy clone clusters across distinct report_numbers.",
        ).model_dump()
        for r in crows
    ]

    # Pick diverse top witnesses: mix of Death replay clusters + largest overall replay clusters
    rows = con.execute(
        f"""
        WITH ranked AS (
            SELECT *,
                   ROW_NUMBER() OVER (
                       PARTITION BY COALESCE(NULLIF(product_code, ''), 'UNK'),
                                    COALESCE(NULLIF(manufacturer_d_name, ''), 'UNK')
                       ORDER BY death_count DESC, distinct_report_numbers DESC
                   ) AS rn
            FROM clone_clusters
        )
        SELECT
            clone_key, total_mdrs, distinct_report_numbers, death_count, injury_count,
            min_date_received, max_date_received, date_of_event, product_code,
            brand_name, generic_name, manufacturer_d_name, pma_pmn_number,
            sample_event_type, narrative_len, sample_keys, sample_reports
        FROM ranked
        WHERE rn <= 2
        ORDER BY
            CASE WHEN death_count > 0 THEN 0 ELSE 1 END,
            death_count DESC,
            distinct_report_numbers DESC
        LIMIT {max_witnesses}
        """
    ).fetchall()

    witnesses: list[Witness] = []
    for r in rows:
        (
            ck,
            tot_m,
            dist_r,
            deaths,
            injuries,
            min_dt,
            max_dt,
            doe,
            pc,
            bn,
            gn,
            mfr,
            pma,
            sev_t,
            nlen,
            keys,
            reps,
        ) = r
        sub_rule = "high_entropy_death_replay" if deaths > 0 else "high_entropy_batch_replay"
        score = round(min(99.0, 35.0 + float(deaths) * 3.0 + min(float(dist_r) * 0.25, 45.0)), 2)
        witnesses.append(
            Witness(
                invariant_id="INV-CLONE",
                sub_rule=sub_rule,
                proof_backing="HEURISTIC_SCREEN",
                proof_tier=3,
                mdr_report_key=str(keys[0]),
                report_number=str(reps[0]) if reps else None,
                related_keys=[str(k) for k in keys],
                product_code=pc or None,
                brand_name=bn or None,
                generic_name=gn or None,
                manufacturer_name=mfr or None,
                pma_pmn_number=pma or None,
                event_type="Death" if deaths > 0 else (sev_t or None),
                date_received=max_dt,
                severity_score=score,
                summary=(
                    f"High-entropy clone cluster ({dist_r} distinct report_numbers, {tot_m} MDRs, "
                    f"{deaths} Death / {injuries} Injury, narrative_len={nlen}) for "
                    f"{mfr or 'Unknown'} / {bn or pc or 'Unknown'} on event date {doe}."
                ),
                evidence={
                    "clone_key": ck,
                    "distinct_report_numbers": int(dist_r),
                    "total_mdrs_in_cluster": int(tot_m),
                    "death_count": int(deaths),
                    "injury_count": int(injuries),
                    "date_of_event": doe,
                    "min_date_received": min_dt,
                    "max_date_received": max_dt,
                    "narrative_len": int(nlen),
                    "sample_report_numbers": [str(x) for x in reps],
                },
                openfda_query=f'mdr_report_key:"{keys[0]}"',
            )
        )

    return {
        "invariant_id": "INV-CLONE",
        "proof_backing": "HEURISTIC_SCREEN",
        "proof_tier": 3,
        "prevalence": prevalence,
        "clusters": clusters,
        "witnesses": [w.model_dump() for w in witnesses],
    }
