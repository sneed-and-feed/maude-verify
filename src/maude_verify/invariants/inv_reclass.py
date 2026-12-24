"""INV-RECLASS (Tier 2, EXACT_ARITHMETIC): Cross-version outcome reclassification & severity erasure."""

from __future__ import annotations

import re
from typing import Any

import duckdb

from maude_verify.schemas import ManufacturerCluster, Witness

_RE_TRUNCATED_REPORT_NO = re.compile(r"^[0-9]{10}-[0-9]{4}-[0-9]{6}$")

SEVERITY_RANK: dict[str, int] = {
    "Death": 3,
    "Injury": 2,
    "Malfunction": 1,
    "Other": 0,
    "No answer provided": 0,
}


def is_truncated_report_number(report_number: str | None) -> bool:
    """Return True if report_number matches openFDA's 22-char 10-4-6 truncation prefix.

    openFDA truncates report_number to 22 chars globally; 10-digit FEI manufacturers
    issuing >99,999 MDRs/year collide up to 10 unrelated Initial submissions onto
    one 22-char prefix (e.g., 3003442380-2026-0126148 -> 3003442380-2026-012614).
    """
    rn = (report_number or "").strip()
    return len(rn) == 22 and bool(_RE_TRUNCATED_REPORT_NO.match(rn))


def _mdr_key_sort_val(raw: Any) -> tuple[int, str]:
    s = str(raw or "").strip()
    return (int(s), s) if s.isdigit() else (0, s)


def _rec_has_death_outcome(rec: dict[str, Any]) -> bool:
    if bool(rec.get("has_death_outcome")):
        return True
    raw = str(rec.get("patient_outcomes_joined") or "")
    tokens = {tok.strip().upper() for tok in raw.split("|") if tok.strip()}
    return "DEATH" in tokens or "D" in tokens


def detect_chain_reclassifications(
    records: list[dict[str, Any]],
    *,
    exclude_truncated_22: bool = True,
) -> list[Witness]:
    """Pure-Python deterministic detector for unit testing and per-chain verification.

    Groups records sharing the same ``report_number`` ordered chronologically by
    ``(date_received, is_initial, int(mdr_report_key))`` and flags:
      - ``death_to_malfunction_downgrade``: earlier version has Death, later version has Malfunction
      - ``death_to_injury_downgrade``: earlier version has Death, later version has Injury
      - ``injury_to_malfunction_downgrade``: earlier version has Injury, later version has Malfunction
      - ``patient_outcome_erasure``: earlier version records ``Death``/``D`` in patient outcomes,
        later version has empty/non-Death outcomes on the same report_number.

    By default excludes 22-char ``10-4-6`` openFDA truncated report_number prefixes
    which collide unrelated Initial submissions (DK-18/19/20).
    """
    by_report: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        rn = (rec.get("report_number") or "").strip()
        if not rn:
            continue
        if exclude_truncated_22 and is_truncated_report_number(rn):
            continue
        by_report.setdefault(rn, []).append(rec)

    witnesses: list[Witness] = []
    for rn, group in by_report.items():
        if len(group) < 2:
            continue
        ordered = sorted(
            group,
            key=lambda x: (
                str(x.get("date_received") or ""),
                0 if x.get("is_initial") else 1,
                _mdr_key_sort_val(x.get("mdr_report_key")),
            ),
        )
        max_rank = -1
        max_rec: dict[str, Any] | None = None
        had_death_outcome = False
        death_outcome_rec: dict[str, Any] | None = None

        for rec in ordered:
            ev = (rec.get("event_type") or "").strip()
            rank = SEVERITY_RANK.get(ev, 0)
            has_death_out = _rec_has_death_outcome(rec)

            if max_rec is not None and rank < max_rank and rank > 0:
                prev_ev = (max_rec.get("event_type") or "").strip()
                if prev_ev == "Death" and ev == "Malfunction":
                    sub_rule = "death_to_malfunction_downgrade"
                    score = 95.0
                elif prev_ev == "Death" and ev == "Injury":
                    sub_rule = "death_to_injury_downgrade"
                    score = 80.0
                else:
                    sub_rule = "injury_to_malfunction_downgrade"
                    score = 55.0

                witnesses.append(
                    Witness(
                        invariant_id="INV-RECLASS",
                        sub_rule=sub_rule,
                        proof_backing="EXACT_ARITHMETIC",
                        proof_tier=2,
                        mdr_report_key=str(rec["mdr_report_key"]),
                        report_number=rn,
                        related_keys=[str(x["mdr_report_key"]) for x in ordered],
                        product_code=rec.get("product_code") or max_rec.get("product_code"),
                        brand_name=rec.get("brand_name") or max_rec.get("brand_name"),
                        generic_name=rec.get("generic_name") or max_rec.get("generic_name"),
                        manufacturer_name=rec.get("manufacturer_d_name")
                        or max_rec.get("manufacturer_d_name"),
                        pma_pmn_number=rec.get("pma_pmn_number") or max_rec.get("pma_pmn_number"),
                        event_type=ev,
                        date_received=rec.get("date_received"),
                        severity_score=score,
                        summary=(
                            f"Cross-version severity downgrade ({prev_ev} -> {ev}) on "
                            f"report_number {rn}: MDR {max_rec['mdr_report_key']} "
                            f"({max_rec.get('date_received')}) -> MDR {rec['mdr_report_key']} "
                            f"({rec.get('date_received')})."
                        ),
                        evidence={
                            "report_number": rn,
                            "chain_length": len(ordered),
                            "from_mdr_key": str(max_rec["mdr_report_key"]),
                            "from_event_type": prev_ev,
                            "from_date_received": max_rec.get("date_received"),
                            "to_mdr_key": str(rec["mdr_report_key"]),
                            "to_event_type": ev,
                            "to_date_received": rec.get("date_received"),
                        },
                        openfda_query=f'report_number:"{rn}"',
                    )
                )
                break

            if had_death_outcome and not has_death_out and death_outcome_rec is not None:
                witnesses.append(
                    Witness(
                        invariant_id="INV-RECLASS",
                        sub_rule="patient_outcome_erasure",
                        proof_backing="EXACT_ARITHMETIC",
                        proof_tier=2,
                        mdr_report_key=str(rec["mdr_report_key"]),
                        report_number=rn,
                        related_keys=[str(x["mdr_report_key"]) for x in ordered],
                        product_code=rec.get("product_code") or death_outcome_rec.get("product_code"),
                        brand_name=rec.get("brand_name") or death_outcome_rec.get("brand_name"),
                        generic_name=rec.get("generic_name") or death_outcome_rec.get("generic_name"),
                        manufacturer_name=rec.get("manufacturer_d_name")
                        or death_outcome_rec.get("manufacturer_d_name"),
                        pma_pmn_number=rec.get("pma_pmn_number")
                        or death_outcome_rec.get("pma_pmn_number"),
                        event_type=ev or None,
                        date_received=rec.get("date_received"),
                        severity_score=85.0,
                        summary=(
                            f"Patient Death outcome erased across versions of report_number {rn}: "
                            f"MDR {death_outcome_rec['mdr_report_key']} recorded Death outcome, "
                            f"subsequent MDR {rec['mdr_report_key']} removed it."
                        ),
                        evidence={
                            "report_number": rn,
                            "from_mdr_key": str(death_outcome_rec["mdr_report_key"]),
                            "from_outcomes": death_outcome_rec.get("patient_outcomes_joined"),
                            "to_mdr_key": str(rec["mdr_report_key"]),
                            "to_outcomes": rec.get("patient_outcomes_joined"),
                        },
                        openfda_query=f'report_number:"{rn}"',
                    )
                )
                break

            if rank > max_rank:
                max_rank = rank
                max_rec = rec
            if has_death_out and not had_death_outcome:
                had_death_outcome = True
                death_outcome_rec = rec

    return witnesses


def scan_inv_reclass(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    *,
    max_witnesses_per_rule: int = 20,
    exclude_truncated_22: bool = True,
) -> dict[str, Any]:
    """Full-corpus DuckDB scan for cross-version severity downgrades & outcome erasure."""
    trunc_filter = (
        "AND NOT (LENGTH(TRIM(report_number)) = 22 AND regexp_matches(TRIM(report_number), '^[0-9]{10}-[0-9]{4}-[0-9]{6}$'))"
        if exclude_truncated_22
        else ""
    )
    eff_death_sql = (
        "(e.has_death_outcome OR list_contains("
        "list_transform(string_split(COALESCE(e.patient_outcomes_joined, ''), '|'), lambda x: UPPER(TRIM(x))), 'D'"
        ") OR list_contains("
        "list_transform(string_split(COALESCE(e.patient_outcomes_joined, ''), '|'), lambda x: UPPER(TRIM(x))), 'DEATH'"
        "))"
    )
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE reclass_chains AS
        WITH multi_reports AS (
            SELECT report_number
            FROM read_parquet('{events_glob}')
            WHERE report_number IS NOT NULL AND TRIM(report_number) <> ''
              {trunc_filter}
            GROUP BY report_number
            HAVING COUNT(*) >= 2
        ),
        base AS (
            SELECT
                e.report_number,
                e.mdr_report_key,
                COALESCE(TRY_CAST(e.mdr_report_key AS BIGINT), 0) AS mdr_key_num,
                e.date_received,
                e.is_initial,
                e.event_type,
                {eff_death_sql} AS eff_death_outcome,
                e.patient_outcomes_joined,
                e.product_code,
                e.brand_name,
                e.generic_name,
                e.manufacturer_d_name,
                e.pma_pmn_number,
                CASE e.event_type
                    WHEN 'Death' THEN 3
                    WHEN 'Injury' THEN 2
                    WHEN 'Malfunction' THEN 1
                    ELSE 0
                END AS sev_rank
            FROM read_parquet('{events_glob}') e
            INNER JOIN multi_reports m ON e.report_number = m.report_number
        ),
        ordered AS (
            SELECT
                *,
                MAX(STRUCT_PACK(sev := sev_rank, dt := date_received, mdr := mdr_report_key)) OVER (
                    PARTITION BY report_number
                    ORDER BY date_received, CASE WHEN is_initial THEN 0 ELSE 1 END, mdr_key_num, mdr_report_key
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS prev_max_struct,
                MAX(CASE WHEN eff_death_outcome THEN 1 ELSE 0 END) OVER (
                    PARTITION BY report_number
                    ORDER BY date_received, CASE WHEN is_initial THEN 0 ELSE 1 END, mdr_key_num, mdr_report_key
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS prev_had_death_outcome,
                COUNT(*) OVER (PARTITION BY report_number) AS chain_len
            FROM base
        )
        SELECT
            report_number,
            mdr_report_key,
            date_received,
            event_type,
            eff_death_outcome,
            patient_outcomes_joined,
            product_code,
            brand_name,
            generic_name,
            manufacturer_d_name,
            pma_pmn_number,
            sev_rank,
            prev_max_struct.sev AS prev_max_sev,
            prev_had_death_outcome,
            prev_max_struct.mdr AS first_mdr_key,
            prev_max_struct.dt AS first_date_received,
            chain_len,
            CASE
                WHEN prev_max_struct.sev = 3 AND sev_rank = 1 THEN 'death_to_malfunction_downgrade'
                WHEN prev_max_struct.sev = 3 AND sev_rank = 2 THEN 'death_to_injury_downgrade'
                WHEN prev_max_struct.sev = 2 AND sev_rank = 1 THEN 'injury_to_malfunction_downgrade'
                WHEN prev_had_death_outcome = 1 AND NOT eff_death_outcome THEN 'patient_outcome_erasure'
                ELSE NULL
            END AS sub_rule
        FROM ordered
        WHERE (prev_max_struct.sev = 3 AND sev_rank IN (1, 2))
           OR (prev_max_struct.sev = 2 AND sev_rank = 1)
           OR (prev_had_death_outcome = 1 AND NOT eff_death_outcome)
        """
    )

    prevalence: dict[str, dict[str, int]] = {}
    for sr in (
        "death_to_malfunction_downgrade",
        "death_to_injury_downgrade",
        "injury_to_malfunction_downgrade",
        "patient_outcome_erasure",
    ):
        agg = con.execute(
            """
            SELECT
                COUNT(DISTINCT report_number)::BIGINT AS total,
                COUNT(*)::BIGINT AS total_rows,
                COUNT(DISTINCT manufacturer_d_name)::BIGINT AS distinct_manufacturers
            FROM reclass_chains
            WHERE sub_rule = ?
            """,
            [sr],
        ).fetchone()
        prevalence[sr] = {
            "total": int(agg[0] or 0),
            "total_rows": int(agg[1] or 0),
            "distinct_manufacturers": int(agg[2] or 0),
        }

    # Macro manufacturer x product_code reclassification wave clusters
    cluster_rows = con.execute(
        """
        SELECT
            COALESCE(NULLIF(manufacturer_d_name, ''), 'UNKNOWN') AS mfr,
            COALESCE(NULLIF(product_code, ''), 'UNK') AS pc,
            sub_rule,
            COUNT(DISTINCT report_number)::INT AS hit_count,
            LIST(DISTINCT mdr_report_key)[:8] AS sample_keys,
            LIST(DISTINCT report_number)[:8] AS sample_reports
        FROM reclass_chains
        GROUP BY 1, 2, 3
        HAVING COUNT(DISTINCT report_number) >= 5
        ORDER BY
            CASE sub_rule
                WHEN 'death_to_malfunction_downgrade' THEN 0
                WHEN 'death_to_injury_downgrade' THEN 1
                WHEN 'patient_outcome_erasure' THEN 2
                ELSE 3
            END,
            hit_count DESC
        LIMIT 30
        """
    ).fetchall()
    clusters = [
        ManufacturerCluster(
            manufacturer_name=r[0],
            product_code=r[1],
            invariant_id="INV-RECLASS",
            sub_rule=r[2],
            proof_backing="EXACT_ARITHMETIC",
            hit_count=int(r[3]),
            death_count=int(r[3]) if "death" in r[2] else 0,
            injury_count=int(r[3]) if "injury" in r[2] else 0,
            sample_mdr_keys=[str(k) for k in r[4]],
            sample_report_numbers=[str(rn) for rn in r[5]],
            notes="Cross-version report_number severity downgrade / erasure concentration.",
        ).model_dump()
        for r in cluster_rows
    ]

    witnesses: list[Witness] = []
    score_map = {
        "death_to_malfunction_downgrade": 95.0,
        "patient_outcome_erasure": 85.0,
        "death_to_injury_downgrade": 80.0,
        "injury_to_malfunction_downgrade": 55.0,
    }
    for sr, score in score_map.items():
        rows = con.execute(
            """
            WITH per_report AS (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY report_number
                           ORDER BY date_received DESC, mdr_report_key DESC
                       ) AS rn_rep
                FROM reclass_chains
                WHERE sub_rule = ?
            ),
            dedup AS (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY COALESCE(NULLIF(manufacturer_d_name, ''), 'UNK'),
                                        COALESCE(NULLIF(product_code, ''), 'UNK')
                           ORDER BY chain_len DESC, date_received DESC, mdr_report_key DESC
                       ) AS rn
                FROM per_report
                WHERE rn_rep = 1
            )
            SELECT
                mdr_report_key, report_number, first_mdr_key, first_date_received,
                date_received, event_type, prev_max_sev, patient_outcomes_joined,
                product_code, brand_name, generic_name, manufacturer_d_name,
                pma_pmn_number, chain_len
            FROM dedup
            WHERE rn <= 2
            ORDER BY date_received DESC, chain_len DESC
            LIMIT ?
            """,
            [sr, max_witnesses_per_rule],
        ).fetchall()
        for r in rows:
            (
                mdr_key,
                rep_no,
                first_key,
                first_dt,
                dt,
                ev_t,
                prev_sev,
                outcomes,
                pc,
                bn,
                gn,
                mfr,
                pma,
                clen,
            ) = r
            prev_label = {3: "Death", 2: "Injury", 1: "Malfunction"}.get(int(prev_sev or 0), "Unknown")
            witnesses.append(
                Witness(
                    invariant_id="INV-RECLASS",
                    sub_rule=sr,
                    proof_backing="EXACT_ARITHMETIC",
                    proof_tier=2,
                    mdr_report_key=str(mdr_key),
                    report_number=rep_no,
                    related_keys=[str(first_key), str(mdr_key)],
                    product_code=pc or None,
                    brand_name=bn or None,
                    generic_name=gn or None,
                    manufacturer_name=mfr or None,
                    pma_pmn_number=pma or None,
                    event_type=ev_t or None,
                    date_received=dt or None,
                    severity_score=score,
                    summary=(
                        f"Cross-version {sr} on report_number {rep_no} (chain_len={clen}): "
                        f"prior {prev_label} (MDR {first_key}, {first_dt}) -> {ev_t} (MDR {mdr_key}, {dt})."
                    ),
                    evidence={
                        "report_number": rep_no,
                        "chain_length": int(clen),
                        "first_mdr_key": str(first_key),
                        "first_date_received": first_dt,
                        "downgraded_mdr_key": str(mdr_key),
                        "downgraded_date_received": dt,
                        "prev_max_severity": prev_label,
                        "later_event_type": ev_t,
                        "later_outcomes": outcomes,
                    },
                    openfda_query=f'report_number:"{rep_no}"',
                )
            )

    return {
        "invariant_id": "INV-RECLASS",
        "proof_backing": "EXACT_ARITHMETIC",
        "proof_tier": 2,
        "prevalence": prevalence,
        "clusters": clusters,
        "witnesses": [w.model_dump() for w in witnesses],
    }
