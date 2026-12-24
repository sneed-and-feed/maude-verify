"""INV-COUNT-SMT (Tier 1, Z3_SMT_UNSAT): Event/device/patient multiplicity conservation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from maude_verify.config import WITNESSES_DIR
from maude_verify.logic.smt_causality import SmtProofResult, check_count_conservation
from maude_verify.schemas import Witness


def evaluate_event_count_smt(row: dict[str, Any]) -> tuple[SmtProofResult, Witness | None]:
    """Evaluate a single MAUDE event or follow-up chain with Z3 QF_LIA count conservation."""
    mdr_key = str(row["mdr_report_key"])
    res = check_count_conservation(
        mdr_report_key=mdr_key,
        number_devices_in_event=row.get("number_devices_in_event"),
        device_array_len=int(row.get("device_array_len") or 0),
        number_patients_in_event=row.get("number_patients_in_event"),
        patient_array_len=int(row.get("patient_array_len") or 0),
        event_type=row.get("event_type"),
        death_outcome_count=int(row.get("death_outcome_count") or 0),
        summary_report_flag=row.get("summary_report_flag"),
        noe_summarized=row.get("noe_summarized"),
        chain_device_counts=row.get("chain_device_counts"),
        chain_patient_counts=row.get("chain_patient_counts"),
    )
    if res.status != "unsat":
        return res, None

    ev_type = row.get("event_type") or ""
    sev_mult = 3.0 if ev_type == "Death" else (2.0 if ev_type == "Injury" else 1.0)
    severity_score = round(sev_mult * 25.0, 2)

    witness = Witness(
        invariant_id="INV-COUNT-SMT",
        sub_rule=res.sub_rule,
        proof_backing="Z3_SMT_UNSAT",
        proof_tier=1,
        mdr_report_key=mdr_key,
        report_number=row.get("report_number") or None,
        related_keys=list(row.get("related_keys") or []),
        product_code=row.get("product_code") or None,
        brand_name=row.get("brand_name") or None,
        generic_name=row.get("generic_name") or None,
        manufacturer_name=row.get("manufacturer_d_name") or None,
        pma_pmn_number=row.get("pma_pmn_number") or None,
        event_type=ev_type or None,
        date_received=row.get("date_received") or None,
        severity_score=severity_score,
        summary=(
            f"Z3 QF_LIA UNSAT ({res.sub_rule}): count conservation violation on "
            f"MDR {mdr_key} (event_type={ev_type or 'Unknown'})."
        ),
        evidence=res.details,
        unsat_core=res.unsat_core,
        openfda_query=f'mdr_report_key:"{mdr_key}"',
    )
    return res, witness


def scan_inv_count_smt(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    *,
    witnesses_dir: Path = WITNESSES_DIR,
    max_witnesses_per_rule: int = 20,
) -> dict[str, Any]:
    """Scan all MAUDE events for multiplicity conservation contradictions and export .smt2 proofs."""
    witnesses_dir.mkdir(parents=True, exist_ok=True)

    sub_queries: dict[str, str] = {
        "devices_ge_itemized": """
            WHERE number_devices_in_event IS NOT NULL
              AND number_devices_in_event >= 0
              AND device_array_len > number_devices_in_event
        """,
        "patients_ge_itemized": """
            WHERE number_patients_in_event IS NOT NULL
              AND number_patients_in_event >= 0
              AND patient_array_len > number_patients_in_event
        """,
        "death_requires_patient": """
            WHERE event_type = 'Death'
              AND number_patients_in_event IS NOT NULL
              AND number_patients_in_event = 0
        """,
        "severe_event_requires_event_count": """
            WHERE event_type IN ('Death', 'Injury')
              AND noe_summarized IS NOT NULL
              AND noe_summarized = 0
        """,
        "non_summary_single_event": """
            WHERE UPPER(TRIM(COALESCE(summary_report_flag, ''))) = 'N'
              AND noe_summarized IS NOT NULL
              AND noe_summarized > 1
        """,
        "death_requires_itemized_patient": """
            WHERE event_type = 'Death'
              AND number_patients_in_event IS NULL
              AND patient_array_len = 0
        """,
        "severe_event_requires_device": """
            WHERE event_type IN ('Death', 'Injury')
              AND number_devices_in_event IS NULL
              AND device_array_len = 0
        """,
        "patients_ge_deaths": """
            WHERE death_outcome_count > 0
              AND number_patients_in_event IS NOT NULL
              AND number_patients_in_event < death_outcome_count
        """,
    }

    prevalence: dict[str, dict[str, int]] = {}
    witnesses: list[Witness] = []
    smt_files_written: list[str] = []

    cols = [
        "mdr_report_key",
        "report_number",
        "event_type",
        "date_received",
        "number_devices_in_event",
        "device_array_len",
        "number_patients_in_event",
        "patient_array_len",
        "death_outcome_count",
        "summary_report_flag",
        "noe_summarized",
        "product_code",
        "brand_name",
        "generic_name",
        "manufacturer_d_name",
        "pma_pmn_number",
    ]

    for sub_rule, where_clause in sub_queries.items():
        agg = con.execute(
            f"""
            SELECT
                COUNT(*)::BIGINT AS total,
                SUM(CASE WHEN event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS deaths,
                SUM(CASE WHEN event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS injuries,
                COUNT(DISTINCT manufacturer_d_name)::BIGINT AS distinct_manufacturers,
                SUM(CASE WHEN UPPER(TRIM(COALESCE(summary_report_flag, ''))) = 'N' THEN 1 ELSE 0 END)::BIGINT AS summary_n,
                SUM(CASE WHEN UPPER(TRIM(COALESCE(summary_report_flag, ''))) = 'Y' THEN 1 ELSE 0 END)::BIGINT AS summary_y
            FROM read_parquet('{events_glob}')
            {where_clause}
            """
        ).fetchone()
        prevalence[sub_rule] = {
            "total": int(agg[0] or 0),
            "deaths": int(agg[1] or 0),
            "injuries": int(agg[2] or 0),
            "distinct_manufacturers": int(agg[3] or 0),
            "summary_flag_n": int(agg[4] or 0),
            "summary_flag_y": int(agg[5] or 0),
        }
        if prevalence[sub_rule]["total"] == 0:
            continue

        rows = con.execute(
            f"""
            WITH ranked AS (
                SELECT {", ".join(cols)},
                       ROW_NUMBER() OVER (
                           PARTITION BY COALESCE(NULLIF(manufacturer_d_name, ''), 'UNK'),
                                        COALESCE(NULLIF(product_code, ''), 'UNK')
                           ORDER BY
                               CASE event_type WHEN 'Death' THEN 0 WHEN 'Injury' THEN 1 ELSE 2 END,
                               CASE WHEN UPPER(COALESCE(summary_report_flag, '')) = 'N' THEN 0 ELSE 1 END,
                               (device_array_len - COALESCE(number_devices_in_event, 0)) DESC,
                               (patient_array_len - COALESCE(number_patients_in_event, 0)) DESC,
                               date_received DESC
                       ) AS rn
                FROM read_parquet('{events_glob}')
                {where_clause}
            )
            SELECT * EXCLUDE (rn)
            FROM ranked
            WHERE rn <= 2
            ORDER BY
                CASE event_type WHEN 'Death' THEN 0 WHEN 'Injury' THEN 1 ELSE 2 END,
                CASE WHEN UPPER(COALESCE(summary_report_flag, '')) = 'N' THEN 0 ELSE 1 END,
                date_received DESC
            LIMIT {max_witnesses_per_rule * 2}
            """
        ).fetchall()

        verified = 0
        for r in rows:
            if verified >= max_witnesses_per_rule:
                break
            row_dict = dict(zip(cols, r))
            proof, witness = evaluate_event_count_smt(row_dict)
            if proof.status == "unsat" and witness is not None:
                fname = f"INV-COUNT-SMT_{witness.sub_rule}_{witness.mdr_report_key}.smt2"
                smt_path = witnesses_dir / fname
                smt_path.write_text(proof.smtlib2, encoding="utf-8")
                witness.smtlib2_ref = f"witnesses/{fname}"
                witnesses.append(witness)
                smt_files_written.append(witness.smtlib2_ref)
                verified += 1

    # Also check follow-up chain non-monotonic patient count drops across same report_number
    chain_agg = con.execute(
        f"""
        WITH chains AS (
            SELECT
                report_number,
                MIN(CASE WHEN is_initial THEN number_patients_in_event END) AS init_p,
                MIN(CASE WHEN is_followup AND NOT is_initial THEN number_patients_in_event END) AS fup_p,
                COUNT(*)::INT AS chain_len
            FROM read_parquet('{events_glob}')
            WHERE report_number IS NOT NULL AND TRIM(report_number) <> ''
              AND number_patients_in_event IS NOT NULL AND number_patients_in_event > 0
            GROUP BY report_number
            HAVING init_p IS NOT NULL AND fup_p IS NOT NULL AND fup_p < init_p
        )
        SELECT COUNT(*)::BIGINT FROM chains
        """
    ).fetchone()
    prevalence["chain_patients_monotone"] = {
        "total": int(chain_agg[0] or 0),
        "deaths": 0,
        "injuries": 0,
        "distinct_manufacturers": 0,
    }

    if prevalence["chain_patients_monotone"]["total"] > 0:
        chain_rows = con.execute(
            f"""
            WITH chains AS (
                SELECT
                    report_number,
                    MAX(CASE WHEN is_initial THEN number_patients_in_event END) AS init_p,
                    MIN(CASE WHEN is_followup AND NOT is_initial THEN number_patients_in_event END) AS fup_p,
                    LIST(mdr_report_key ORDER BY date_received, mdr_report_key) AS keys,
                    ANY_VALUE(product_code) AS product_code,
                    ANY_VALUE(brand_name) AS brand_name,
                    ANY_VALUE(generic_name) AS generic_name,
                    ANY_VALUE(manufacturer_d_name) AS manufacturer_d_name,
                    ANY_VALUE(pma_pmn_number) AS pma_pmn_number,
                    ANY_VALUE(event_type) AS event_type,
                    MAX(date_received) AS date_received
                FROM read_parquet('{events_glob}')
                WHERE report_number IS NOT NULL AND TRIM(report_number) <> ''
                  AND number_patients_in_event IS NOT NULL AND number_patients_in_event > 0
                GROUP BY report_number
                HAVING init_p IS NOT NULL AND fup_p IS NOT NULL AND fup_p < init_p
                ORDER BY (init_p - fup_p) DESC, date_received DESC
                LIMIT {max_witnesses_per_rule}
            )
            SELECT * FROM chains
            """
        ).fetchall()
        for r in chain_rows:
            (
                rep_no,
                init_p,
                fup_p,
                keys,
                pc,
                bn,
                gn,
                mfr,
                pma,
                ev_t,
                dt,
            ) = r
            row_dict = {
                "mdr_report_key": str(keys[0]),
                "report_number": rep_no,
                "related_keys": [str(k) for k in keys[:10]],
                "product_code": pc,
                "brand_name": bn,
                "generic_name": gn,
                "manufacturer_d_name": mfr,
                "pma_pmn_number": pma,
                "event_type": ev_t,
                "date_received": dt,
                "chain_patient_counts": [int(init_p), int(fup_p)],
            }
            proof, witness = evaluate_event_count_smt(row_dict)
            if proof.status == "unsat" and witness is not None:
                fname = f"INV-COUNT-SMT_chain_patients_drop_{witness.mdr_report_key}.smt2"
                smt_path = witnesses_dir / fname
                smt_path.write_text(proof.smtlib2, encoding="utf-8")
                witness.smtlib2_ref = f"witnesses/{fname}"
                witness.openfda_query = f'report_number:"{rep_no}"'
                witnesses.append(witness)
                smt_files_written.append(witness.smtlib2_ref)

    return {
        "invariant_id": "INV-COUNT-SMT",
        "proof_backing": "Z3_SMT_UNSAT",
        "proof_tier": 1,
        "prevalence": prevalence,
        "witnesses": [w.model_dump() for w in witnesses],
        "smt_files_written": smt_files_written,
    }
