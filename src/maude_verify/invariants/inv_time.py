"""INV-TIME-DAG (Tier 1, Z3_SMT_UNSAT): Temporal causality DAG checks with .smt2 proofs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from maude_verify.config import SENTINEL_DATES, WITNESSES_DIR
from maude_verify.logic.smt_causality import SmtProofResult, check_temporal_dag
from maude_verify.schemas import Witness


def _is_investigational_record(
    exemption_number: str | None,
    report_source_code: str | None = None,
) -> bool:
    """Guard legitimate pre-clearance IDE / HDE / clinical investigation reports."""
    if exemption_number and exemption_number.strip() not in ("", "NONE", "N/A", "NA", "0"):
        return True
    if report_source_code and "investigational" in report_source_code.lower():
        return True
    return False


def is_literature_cohort_proxy(
    source_type: str | list[str] | None,
    narrative: str | None = None,
) -> bool:
    """Return True if a record is a retrospective Literature report using a cohort-start proxy date (DK-05/06/09)."""
    if isinstance(source_type, list):
        src_joined = " ".join(str(x) for x in source_type).lower()
    else:
        src_joined = str(source_type or "").lower()
    if "literature" in src_joined:
        return True
    text = (narrative or "").lower()
    if "literature article" in text and any(
        cue in text for cue in ("estimated", "approximate", "study period", "cohort", "date of event is")
    ):
        return True
    return False


def evaluate_event_temporal_smt(
    row: dict[str, Any],
    *,
    clearance_date: str | None = None,
    min_inversion_days: int = 30,
) -> tuple[SmtProofResult, Witness | None]:
    """Evaluate a single MAUDE event record with Z3 QF_LIA temporal DAG solver."""
    mdr_key = str(row["mdr_report_key"])
    is_ide = _is_investigational_record(
        row.get("exemption_number"),
        row.get("report_source_code"),
    ) or is_literature_cohort_proxy(
        row.get("source_type"),
        row.get("narrative"),
    )
    res = check_temporal_dag(
        mdr_report_key=mdr_key,
        manufacture_date=row.get("device_date_of_manufacturer"),
        expiration_date=row.get("expiration_date_of_device"),
        implant_date=row.get("implant_date_year"),
        explant_date=row.get("date_removed_year"),
        event_date=row.get("date_of_event"),
        report_date=row.get("date_report") or row.get("report_date"),
        date_received=row.get("date_received"),
        clearance_date=clearance_date,
        is_investigational_or_ide=is_ide,
        min_inversion_days=min_inversion_days,
    )
    if res.status != "unsat":
        return res, None

    gap_days = int(res.details.get("max_inversion_days", 0))
    ev_type = row.get("event_type") or ""
    sev_mult = 3.0 if ev_type == "Death" else (2.0 if ev_type == "Injury" else 1.0)
    severity_score = round(sev_mult * (10.0 + min(gap_days / 30.0, 200.0)), 2)

    witness = Witness(
        invariant_id="INV-TIME-DAG",
        sub_rule=res.sub_rule,
        proof_backing="Z3_SMT_UNSAT",
        proof_tier=1,
        mdr_report_key=mdr_key,
        report_number=row.get("report_number") or None,
        product_code=row.get("product_code") or None,
        brand_name=row.get("brand_name") or None,
        generic_name=row.get("generic_name") or None,
        manufacturer_name=row.get("manufacturer_d_name") or None,
        pma_pmn_number=row.get("pma_pmn_number") or None,
        event_type=ev_type or None,
        date_received=row.get("date_received") or None,
        severity_score=severity_score,
        summary=(
            f"Z3 QF_LIA UNSAT ({res.sub_rule}): causal temporal inversion of "
            f"{gap_days} days in MDR {mdr_key} (event_type={ev_type or 'Unknown'})."
        ),
        evidence={
            "max_inversion_days": gap_days,
            "intervals": res.details.get("intervals", {}),
            "excluded_sentinels": res.details.get("excluded_sentinels", {}),
            "clearance_date": clearance_date,
            "exemption_number": row.get("exemption_number") or "",
        },
        unsat_core=res.unsat_core,
        openfda_query=f'mdr_report_key:"{mdr_key}"',
    )
    return res, witness


def scan_inv_time_dag(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    ref_dir: Path,
    *,
    witnesses_dir: Path = WITNESSES_DIR,
    max_witnesses_per_rule: int = 25,
    min_inversion_days: int = 30,
) -> dict[str, Any]:
    """Run full-corpus DuckDB pre-screen + Z3 QF_LIA verification for INV-TIME-DAG.

    Returns prevalence counts (strictly excluding sentinel dates) and exported
    Z3-verified Witness objects with standalone ``witnesses/*.smt2`` proofs.
    """
    witnesses_dir.mkdir(parents=True, exist_ok=True)
    sentinel_sql = ", ".join(f"'{s}'" for s in sorted(SENTINEL_DATES))

    p510k = str(ref_dir / "510k.parquet")
    ppma = str(ref_dir / "pma.parquet")

    # Build unified clearance date table (strict raw k_number / pma_number -> earliest decision_date)
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE clearance_dates AS
        SELECT UPPER(TRIM(k_number)) AS doc_num,
               MIN(REPLACE(decision_date, '-', '')) AS clearance_date
        FROM read_parquet('{p510k}')
        WHERE k_number IS NOT NULL AND TRIM(k_number) <> ''
          AND decision_date IS NOT NULL AND LENGTH(REPLACE(decision_date, '-', '')) = 8
        GROUP BY 1
        UNION ALL
        SELECT UPPER(TRIM(pma_number)) AS doc_num,
               MIN(REPLACE(decision_date, '-', '')) AS clearance_date
        FROM read_parquet('{ppma}')
        WHERE pma_number IS NOT NULL AND TRIM(pma_number) <> ''
          AND decision_date IS NOT NULL AND LENGTH(REPLACE(decision_date, '-', '')) = 8
        GROUP BY 1
        """
    )

    valid_d = (
        lambda col: f"({col} IS NOT NULL AND LENGTH({col}) = 8 "
        f"AND regexp_matches({col}, '^(19[2-9][0-9]|20[0-4][0-9])(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$') "
        f"AND {col} NOT IN ({sentinel_sql}))"
    )
    valid_y = (
        lambda col: f"({col} IS NOT NULL AND LENGTH({col}) = 4 "
        f"AND regexp_matches({col}, '^(19[2-9][0-9]|20[0-4][0-9])$') "
        f"AND {col} NOT IN ('1900', '1901', '1970'))"
    )

    sub_queries: dict[str, str] = {
        "manufacture_after_event": f"""
            WHERE {valid_d('e.device_date_of_manufacturer')}
              AND {valid_d('e.date_of_event')}
              AND e.device_date_of_manufacturer > e.date_of_event
              AND datediff('day',
                    try_strptime(e.date_of_event, '%Y%m%d'),
                    try_strptime(e.device_date_of_manufacturer, '%Y%m%d')) >= {min_inversion_days}
        """,
        "event_after_received": f"""
            WHERE {valid_d('e.date_of_event')}
              AND {valid_d('e.date_received')}
              AND e.date_of_event > e.date_received
              AND datediff('day',
                    try_strptime(e.date_received, '%Y%m%d'),
                    try_strptime(e.date_of_event, '%Y%m%d')) >= {min_inversion_days}
        """,
        "implant_after_explant": f"""
            WHERE {valid_y('e.implant_date_year')}
              AND {valid_y('e.date_removed_year')}
              AND CAST(e.implant_date_year AS INT) > CAST(e.date_removed_year AS INT)
        """,
        "manufacture_after_expiration": f"""
            WHERE {valid_d('e.device_date_of_manufacturer')}
              AND {valid_d('e.expiration_date_of_device')}
              AND e.device_date_of_manufacturer > e.expiration_date_of_device
              AND datediff('day',
                    try_strptime(e.expiration_date_of_device, '%Y%m%d'),
                    try_strptime(e.device_date_of_manufacturer, '%Y%m%d')) >= {min_inversion_days}
        """,
        "clearance_after_event": f"""
            WHERE c.clearance_date IS NOT NULL
              AND {valid_d('c.clearance_date')}
              AND {valid_d('e.date_of_event')}
              AND (e.exemption_number IS NULL OR TRIM(e.exemption_number) IN ('', 'NONE', 'N/A', 'NA', '0'))
              AND c.clearance_date > e.date_of_event
              AND datediff('day',
                    try_strptime(e.date_of_event, '%Y%m%d'),
                    try_strptime(c.clearance_date, '%Y%m%d')) >= 180
        """,
    }

    prevalence: dict[str, dict[str, int]] = {}
    witnesses: list[Witness] = []
    smt_files_written: list[str] = []

    for sub_rule, where_clause in sub_queries.items():
        join_clause = (
            "LEFT JOIN clearance_dates c ON UPPER(TRIM(e.pma_pmn_number)) = c.doc_num"
            if sub_rule == "clearance_after_event"
            else "LEFT JOIN (SELECT NULL::VARCHAR AS doc_num, NULL::VARCHAR AS clearance_date WHERE FALSE) c ON FALSE"
        )

        # Prevalence aggregate
        agg = con.execute(
            f"""
            SELECT
                COUNT(*)::BIGINT AS total,
                SUM(CASE WHEN e.event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS deaths,
                SUM(CASE WHEN e.event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS injuries,
                COUNT(DISTINCT e.manufacturer_d_name)::BIGINT AS distinct_manufacturers
            FROM read_parquet('{events_glob}') e
            {join_clause}
            {where_clause}
            """
        ).fetchone()
        prevalence[sub_rule] = {
            "total": int(agg[0] or 0),
            "deaths": int(agg[1] or 0),
            "injuries": int(agg[2] or 0),
            "distinct_manufacturers": int(agg[3] or 0),
        }

        if prevalence[sub_rule]["total"] == 0:
            continue

        # Select diverse high-impact candidates (prioritizing Death/Injury and distinct product_codes)
        cols = [
            "e.mdr_report_key",
            "e.report_number",
            "e.event_type",
            "e.date_of_event",
            "e.date_received",
            "e.date_report",
            "e.report_date",
            "e.device_date_of_manufacturer",
            "e.expiration_date_of_device",
            "e.implant_date_year",
            "e.date_removed_year",
            "e.exemption_number",
            "e.report_source_code",
            "e.product_code",
            "e.brand_name",
            "e.generic_name",
            "e.manufacturer_d_name",
            "e.pma_pmn_number",
            "c.clearance_date",
        ]
        rows = con.execute(
            f"""
            WITH ranked AS (
                SELECT {", ".join(cols)},
                       ROW_NUMBER() OVER (
                           PARTITION BY COALESCE(NULLIF(e.product_code, ''), 'UNK'),
                                        COALESCE(NULLIF(e.manufacturer_d_name, ''), 'UNK')
                           ORDER BY
                               CASE e.event_type WHEN 'Death' THEN 0 WHEN 'Injury' THEN 1 ELSE 2 END,
                               e.date_received DESC,
                               e.mdr_report_key DESC
                       ) AS rn
                FROM read_parquet('{events_glob}') e
                {join_clause}
                {where_clause}
            )
            SELECT * EXCLUDE (rn)
            FROM ranked
            WHERE rn <= 2
            ORDER BY
                CASE event_type WHEN 'Death' THEN 0 WHEN 'Injury' THEN 1 ELSE 2 END,
                date_received DESC,
                mdr_report_key DESC
            LIMIT {max_witnesses_per_rule * 2}
            """
        ).fetchall()
        col_names = [c.split(".")[-1] for c in cols]

        verified_count = 0
        for r in rows:
            if verified_count >= max_witnesses_per_rule:
                break
            row_dict = dict(zip(col_names, r))
            proof, witness = evaluate_event_temporal_smt(
                row_dict,
                clearance_date=row_dict.get("clearance_date"),
                min_inversion_days=min_inversion_days,
            )
            if proof.status == "unsat" and witness is not None:
                fname = f"INV-TIME-DAG_{witness.sub_rule}_{witness.mdr_report_key}.smt2"
                smt_path = witnesses_dir / fname
                smt_path.write_text(proof.smtlib2, encoding="utf-8")
                witness.smtlib2_ref = f"witnesses/{fname}"
                witnesses.append(witness)
                smt_files_written.append(witness.smtlib2_ref)
                verified_count += 1

    return {
        "invariant_id": "INV-TIME-DAG",
        "proof_backing": "Z3_SMT_UNSAT",
        "proof_tier": 1,
        "prevalence": prevalence,
        "witnesses": [w.model_dump() for w in witnesses],
        "smt_files_written": smt_files_written,
    }
