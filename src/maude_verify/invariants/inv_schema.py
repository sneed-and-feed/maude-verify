"""INV-SCHEMA (Tier 2, EXACT_ARITHMETIC): openFDA/CDRH pipeline & metadata corruptions."""

from __future__ import annotations

import re
from typing import Any

import duckdb

from maude_verify.config import SENTINEL_DATES
from maude_verify.logic.dates import is_sentinel_date
from maude_verify.schemas import ManufacturerCluster, Witness

_RE_VALID_PMN = re.compile(r"^(K|P|H|DEN|BP|BK)\d{5,7}$", re.IGNORECASE)
_PMN_IGNORE = frozenset({"", "UNKNOWN", "UNK", "N/A", "NA", "NONE", "EXEMPT", "NOT APPLICABLE", "510K EXEMPT"})


def _has_death_or_code(has_death_flag: Any, outcomes_joined: str) -> bool:
    """Return True if has_death_outcome is set OR outcomes contain 'Death' or FDA code 'D'."""
    if bool(has_death_flag):
        return True
    if not outcomes_joined:
        return False
    tokens = {tok.strip().lower() for tok in outcomes_joined.split("|") if tok.strip()}
    return "death" in tokens or "d" in tokens


def check_record_schema_anomalies(
    row: dict[str, Any],
    *,
    snapshot_yyyymmdd: str = "20261223",
) -> list[Witness]:
    """Pure-Python deterministic schema anomaly detector for single MAUDE records."""
    witnesses: list[Witness] = []
    mdr_key = str(row["mdr_report_key"])
    ev_type = (row.get("event_type") or "").strip()
    outcomes = (row.get("patient_outcomes_joined") or "").strip()
    has_death_outcome = _has_death_or_code(row.get("has_death_outcome"), outcomes)
    patient_len = int(row.get("patient_array_len") or 0)

    def _mk(sub_rule: str, score: float, summary: str, evidence: dict[str, Any]) -> Witness:
        return Witness(
            invariant_id="INV-SCHEMA",
            sub_rule=sub_rule,
            proof_backing="EXACT_ARITHMETIC",
            proof_tier=2,
            mdr_report_key=mdr_key,
            report_number=row.get("report_number") or None,
            product_code=row.get("product_code") or None,
            brand_name=row.get("brand_name") or None,
            generic_name=row.get("generic_name") or None,
            manufacturer_name=row.get("manufacturer_d_name") or None,
            pma_pmn_number=row.get("pma_pmn_number") or None,
            event_type=ev_type or None,
            date_received=row.get("date_received") or None,
            severity_score=score,
            summary=summary,
            evidence=evidence,
            openfda_query=f'mdr_report_key:"{mdr_key}"',
        )

    # 1. Silent death-as-malfunction misfiling!
    if ev_type == "Malfunction" and has_death_outcome:
        witnesses.append(
            _mk(
                "death_as_malfunction",
                98.0,
                f"Silent death-as-malfunction misfiling on MDR {mdr_key}: event_type='Malfunction' "
                f"despite patient.sequence_number_outcome containing Death/D ({outcomes}).",
                {
                    "event_type": ev_type,
                    "patient_outcomes_joined": outcomes,
                    "death_outcome_count": int(row.get("death_outcome_count") or 1),
                },
            )
        )

    # 2. Death event_type with explicit non-Death patient outcomes (excluding FDA code 'D')
    if ev_type == "Death" and patient_len > 0 and outcomes and not has_death_outcome:
        witnesses.append(
            _mk(
                "death_event_no_death_outcome",
                82.0,
                f"Contradictory Death classification on MDR {mdr_key}: event_type='Death' "
                f"but itemized patient outcomes ({outcomes}) contain zero 'Death'/'D' entries.",
                {
                    "event_type": ev_type,
                    "patient_array_len": patient_len,
                    "patient_outcomes_joined": outcomes,
                },
            )
        )

    # 3. Sentinel dates quarantined separately from INV-TIME-DAG
    sentinel_hits = {}
    for col in (
        "date_of_event",
        "date_received",
        "device_date_of_manufacturer",
        "expiration_date_of_device",
        "date_added",
    ):
        val = (row.get(col) or "").strip()
        if val and is_sentinel_date(val):
            sentinel_hits[col] = val
    if sentinel_hits:
        witnesses.append(
            _mk(
                "sentinel_date",
                30.0,
                f"Epoch/placeholder sentinel date(s) in MDR {mdr_key}: {sentinel_hits}.",
                {"sentinel_fields": sentinel_hits},
            )
        )

    # 4. Future date (non-sentinel strictly after snapshot)
    for col in ("date_of_event", "date_received"):
        val = (row.get(col) or "").strip()
        if len(val) == 8 and val.isdigit() and not is_sentinel_date(val) and val > snapshot_yyyymmdd:
            witnesses.append(
                _mk(
                    "future_date",
                    65.0,
                    f"Future {col}={val} exceeds openFDA snapshot date {snapshot_yyyymmdd} in MDR {mdr_key}.",
                    {"field": col, "value": val, "snapshot_date": snapshot_yyyymmdd},
                )
            )
            break

    # 5. date_added < date_received
    d_add = (row.get("date_added") or "").strip()
    d_rec = (row.get("date_received") or "").strip()
    if (
        len(d_add) == 8
        and len(d_rec) == 8
        and d_add.isdigit()
        and d_rec.isdigit()
        and not is_sentinel_date(d_add)
        and not is_sentinel_date(d_rec)
        and d_add < d_rec
    ):
        witnesses.append(
            _mk(
                "date_added_before_received",
                55.0,
                f"CDRH ingestion inversion in MDR {mdr_key}: date_added ({d_add}) < date_received ({d_rec}).",
                {"date_added": d_add, "date_received": d_rec},
            )
        )

    # 6. Malformed pma_pmn_number
    pmn = (row.get("pma_pmn_number") or "").strip().upper()
    if pmn and pmn not in _PMN_IGNORE and not _RE_VALID_PMN.match(pmn.replace(" ", "")):
        witnesses.append(
            _mk(
                "malformed_pma_pmn",
                40.0,
                f"Malformed pma_pmn_number='{pmn}' in MDR {mdr_key}.",
                {"pma_pmn_number": pmn},
            )
        )

    return witnesses


def scan_inv_schema(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    *,
    snapshot_yyyymmdd: str = "20261223",
    max_witnesses_per_rule: int = 20,
) -> dict[str, Any]:
    """Full-corpus DuckDB scan for INV-SCHEMA pipeline & metadata corruptions."""
    sentinel_sql = ", ".join(f"'{s}'" for s in sorted(SENTINEL_DATES))
    has_death_expr = (
        "(has_death_outcome = TRUE OR list_contains("
        "list_transform(string_split(COALESCE(patient_outcomes_joined, ''), '|'), lambda x: UPPER(TRIM(x))), 'D'"
        ") OR list_contains("
        "list_transform(string_split(COALESCE(patient_outcomes_joined, ''), '|'), lambda x: UPPER(TRIM(x))), 'DEATH'"
        "))"
    )

    sub_queries: dict[str, tuple[str, float]] = {
        "death_as_malfunction": (
            f"""
            WHERE event_type = 'Malfunction'
              AND {has_death_expr}
            """,
            98.0,
        ),
        "death_event_no_death_outcome": (
            f"""
            WHERE event_type = 'Death'
              AND patient_array_len > 0
              AND patient_outcomes_joined IS NOT NULL
              AND TRIM(patient_outcomes_joined) <> ''
              AND NOT {has_death_expr}
            """,
            82.0,
        ),
        "future_date": (
            f"""
            WHERE (
                (LENGTH(date_of_event) = 8 AND regexp_matches(date_of_event, '^20[2-4][0-9](0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$')
                 AND date_of_event > '{snapshot_yyyymmdd}' AND date_of_event NOT IN ({sentinel_sql}))
                OR
                (LENGTH(date_received) = 8 AND regexp_matches(date_received, '^20[2-4][0-9](0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$')
                 AND date_received > '{snapshot_yyyymmdd}' AND date_received NOT IN ({sentinel_sql}))
            )
            """,
            65.0,
        ),
        "date_added_before_received": (
            f"""
            WHERE LENGTH(date_added) = 8 AND LENGTH(date_received) = 8
              AND regexp_matches(date_added, '^(19[89][0-9]|20[0-2][0-9])(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$')
              AND regexp_matches(date_received, '^(19[89][0-9]|20[0-2][0-9])(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$')
              AND date_added NOT IN ({sentinel_sql})
              AND date_received NOT IN ({sentinel_sql})
              AND date_added < date_received
              AND datediff('day',
                    try_strptime(date_added, '%Y%m%d'),
                    try_strptime(date_received, '%Y%m%d')) >= 30
            """,
            55.0,
        ),
        "sentinel_date": (
            f"""
            WHERE date_of_event IN ({sentinel_sql})
               OR date_received IN ({sentinel_sql})
               OR device_date_of_manufacturer IN ({sentinel_sql})
               OR expiration_date_of_device IN ({sentinel_sql})
            """,
            30.0,
        ),
        "malformed_pma_pmn": (
            """
            WHERE pma_pmn_number IS NOT NULL
              AND TRIM(pma_pmn_number) <> ''
              AND UPPER(TRIM(pma_pmn_number)) NOT IN ('UNKNOWN', 'UNK', 'N/A', 'NA', 'NONE', 'EXEMPT', 'NOT APPLICABLE', '510K EXEMPT', 'PREAMENDMENT', 'PRE-AMENDMENT')
              AND NOT regexp_matches(REPLACE(UPPER(TRIM(pma_pmn_number)), ' ', ''), '^(K|P|H|DEN|BP|BK)[0-9]{5,7}$')
            """,
            40.0,
        ),
    }

    prevalence: dict[str, dict[str, int]] = {}
    witnesses: list[Witness] = []
    clusters: list[dict[str, Any]] = []

    cols = [
        "mdr_report_key",
        "report_number",
        "event_type",
        "date_of_event",
        "date_received",
        "date_added",
        "device_date_of_manufacturer",
        "expiration_date_of_device",
        "patient_array_len",
        "patient_outcomes_joined",
        "has_death_outcome",
        "death_outcome_count",
        "product_code",
        "brand_name",
        "generic_name",
        "manufacturer_d_name",
        "pma_pmn_number",
    ]

    for sub_rule, (where_clause, score) in sub_queries.items():
        agg = con.execute(
            f"""
            SELECT
                COUNT(*)::BIGINT AS total,
                SUM(CASE WHEN event_type = 'Death' OR {has_death_expr} THEN 1 ELSE 0 END)::BIGINT AS death_related,
                COUNT(DISTINCT manufacturer_d_name)::BIGINT AS distinct_manufacturers
            FROM read_parquet('{events_glob}')
            {where_clause}
            """
        ).fetchone()
        prevalence[sub_rule] = {
            "total": int(agg[0] or 0),
            "death_related": int(agg[1] or 0),
            "distinct_manufacturers": int(agg[2] or 0),
        }
        if prevalence[sub_rule]["total"] == 0:
            continue

        # Manufacturer clusters for death_as_malfunction and death_event_no_death_outcome
        if sub_rule in ("death_as_malfunction", "death_event_no_death_outcome"):
            crows = con.execute(
                f"""
                SELECT
                    COALESCE(NULLIF(manufacturer_d_name, ''), 'UNKNOWN') AS mfr,
                    COALESCE(NULLIF(product_code, ''), 'UNK') AS pc,
                    COUNT(*)::INT AS hit_count,
                    LIST(mdr_report_key ORDER BY date_received DESC)[:8] AS sample_keys,
                    LIST(report_number ORDER BY date_received DESC)[:8] AS sample_reports
                FROM read_parquet('{events_glob}')
                {where_clause}
                GROUP BY 1, 2
                HAVING COUNT(*) >= 5
                ORDER BY hit_count DESC
                LIMIT 20
                """
            ).fetchall()
            for cr in crows:
                clusters.append(
                    ManufacturerCluster(
                        manufacturer_name=cr[0],
                        product_code=cr[1],
                        invariant_id="INV-SCHEMA",
                        sub_rule=sub_rule,
                        proof_backing="EXACT_ARITHMETIC",
                        hit_count=int(cr[2]),
                        death_count=int(cr[2]),
                        sample_mdr_keys=[str(k) for k in cr[3]],
                        sample_report_numbers=[str(rn) for rn in cr[4] if rn],
                        notes=f"Systemic {sub_rule} concentration.",
                    ).model_dump()
                )

        rows = con.execute(
            f"""
            WITH ranked AS (
                SELECT {", ".join(cols)},
                       ROW_NUMBER() OVER (
                           PARTITION BY COALESCE(NULLIF(product_code, ''), 'UNK'),
                                        COALESCE(NULLIF(manufacturer_d_name, ''), 'UNK')
                           ORDER BY date_received DESC, mdr_report_key DESC
                       ) AS rn
                FROM read_parquet('{events_glob}')
                {where_clause}
            )
            SELECT * EXCLUDE (rn)
            FROM ranked
            WHERE rn <= 2
            ORDER BY date_received DESC, mdr_report_key DESC
            LIMIT {max_witnesses_per_rule}
            """
        ).fetchall()
        for r in rows:
            rd = dict(zip(cols, r))
            wlist = [
                w
                for w in check_record_schema_anomalies(rd, snapshot_yyyymmdd=snapshot_yyyymmdd)
                if w.sub_rule == sub_rule
            ]
            if wlist:
                witnesses.append(wlist[0])
            else:
                # Fallback if regex matched slightly differently
                witnesses.append(
                    Witness(
                        invariant_id="INV-SCHEMA",
                        sub_rule=sub_rule,
                        proof_backing="EXACT_ARITHMETIC",
                        proof_tier=2,
                        mdr_report_key=str(rd["mdr_report_key"]),
                        report_number=rd.get("report_number") or None,
                        product_code=rd.get("product_code") or None,
                        brand_name=rd.get("brand_name") or None,
                        generic_name=rd.get("generic_name") or None,
                        manufacturer_name=rd.get("manufacturer_d_name") or None,
                        pma_pmn_number=rd.get("pma_pmn_number") or None,
                        event_type=rd.get("event_type") or None,
                        date_received=rd.get("date_received") or None,
                        severity_score=score,
                        summary=f"INV-SCHEMA ({sub_rule}) triggered on MDR {rd['mdr_report_key']}.",
                        evidence=rd,
                        openfda_query=f'mdr_report_key:"{rd["mdr_report_key"]}"',
                    )
                )

    return {
        "invariant_id": "INV-SCHEMA",
        "proof_backing": "EXACT_ARITHMETIC",
        "proof_tier": 2,
        "prevalence": prevalence,
        "clusters": clusters,
        "witnesses": [w.model_dump() for w in witnesses],
    }
