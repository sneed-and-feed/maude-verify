"""INV-LINK-510K (Tier 2, GRAPH_REACHABILITY): Strict raw-key recall/510(k)/PMA/MDR linkage."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb

from maude_verify.schemas import ManufacturerCluster, Witness

_RE_VALID_PMN = re.compile(r"^(K|P|H|DEN|BP|BK)\d{5,7}$", re.IGNORECASE)
_RE_DEATH_CITED = re.compile(r"\b(death|deaths|fatal|fatalities|died)\b", re.IGNORECASE)
_RE_DEATH_NEGATED = re.compile(
    r"\b(no|zero|0|without|none|not)\s+(reported\s+|known\s+)?(patient\s+)?(reports?\s+of\s+)?(death|deaths|fatal|fatalities)",
    re.IGNORECASE,
)
_RE_DEATH_CONDITIONAL = re.compile(
    r"\b(could|may|might|can|potential(?:ly)?|risk(?:s)?\s+of|lead\s+to|result\s+in|capable\s+of|hazard\s+of)\b[^.;]{0,120}\b(death|deaths|fatal|fatalities)\b",
    re.IGNORECASE,
)
_RE_DEATH_AFFIRMATIVE = re.compile(
    r"(?:\b[1-9]\d*\s+(?:patient\s+|reported\s+|associated\s+)?(?:death|deaths|fatalit(?:y|ies))\b"
    r"|\b(?:patient|patients)\s+(?:has|have)?\s*died\b"
    r"|\b(?:death|deaths|fatalit(?:y|ies))\s+(?:have|has|were|was)\s+(?:been\s+)?reported\b"
    r"|\breports?\s+of\s+(?:patient\s+)?(?:death|deaths|fatalit(?:y|ies))\b)",
    re.IGNORECASE,
)
_FIRM_STOPWORDS = frozenset(
    {"INC", "LLC", "LTD", "CORP", "CORPORATION", "CO", "COMPANY", "MEDICAL", "SYSTEMS", "TECHNOLOGIES", "GROUP", "THE", "USA", "US", "GMBH", "AG", "SA", "BV", "INTL", "INTERNATIONAL", "HEALTHCARE", "PRODUCTS", "DEVICES"}
)
_RE_MODEL_TOKEN = re.compile(r"\b(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*[0-9])[A-Z0-9]{5,14}\b")


def normalize_pma_pmn(raw: str | None) -> str | None:
    """Normalize a raw 510(k)/PMA/HDE/De Novo identifier; return None if placeholder/invalid."""
    if not raw:
        return None
    val = raw.strip().upper().replace(" ", "")
    if _RE_VALID_PMN.match(val):
        return val
    return None


def recall_cites_death(reason: str | None) -> bool:
    """Return True if recall reason affirmatively cites actual reported patient death(s).

    Excludes explicit negations ('no reported deaths', '0 deaths') AND conditional/
    hypothetical risk language ('could result in serious injury or death', 'may cause death')
    unless affirmative reported-death phrasing is also present (DK-17 regression fix).
    """
    if not reason:
        return False
    if not _RE_DEATH_CITED.search(reason):
        return False
    if _RE_DEATH_NEGATED.search(reason):
        return False
    if _RE_DEATH_CONDITIONAL.search(reason) and not _RE_DEATH_AFFIRMATIVE.search(reason):
        return False
    return True


def firms_match(firm_a: str | None, firm_b: str | None) -> bool:
    """Return True if two FDA firm/applicant strings share at least one distinctive token (DK-16)."""
    if not firm_a or not firm_b:
        return False
    toks_a = {
        t for t in re.findall(r"[A-Z0-9]+", firm_a.upper()) if len(t) >= 3 and t not in _FIRM_STOPWORDS
    }
    toks_b = {
        t for t in re.findall(r"[A-Z0-9]+", firm_b.upper()) if len(t) >= 3 and t not in _FIRM_STOPWORDS
    }
    return bool(toks_a & toks_b)


def event_matches_recall_scope(
    event: dict[str, Any],
    recall: dict[str, Any],
) -> bool:
    """Guard umbrella-PMA joins by checking product_code and recalled model/catalog scope (DK-31).

    Returns False when:
      1. Both recall and event have non-empty product_code and they differ, OR
      2. Recall specifies explicit alphanumeric model/catalog identifiers in
         ``product_description``/``code_info`` AND the event has a non-empty
         ``model_number`` or ``catalog_number`` that does not overlap (unless
         ``removal_correction_number`` explicitly matches the recall number).
    """
    rec_num = (recall.get("recall_number") or recall.get("product_res_number") or "").strip().upper()
    ev_rem = (event.get("removal_correction_number") or "").strip().upper()
    if rec_num and ev_rem and rec_num in ev_rem:
        return True

    rec_pc = (recall.get("product_code") or "").strip().upper().rstrip("-")
    ev_pc = (event.get("product_code") or "").strip().upper().rstrip("-")
    if rec_pc and ev_pc and rec_pc != ev_pc:
        return False

    recall_text = f"{recall.get('product_description') or ''} {recall.get('code_info') or ''}".upper()
    recall_models = {
        m for m in _RE_MODEL_TOKEN.findall(recall_text) if not _RE_VALID_PMN.match(m)
    }
    ev_models = {
        v.strip().upper()
        for v in (event.get("model_number"), event.get("catalog_number"))
        if v and str(v).strip()
    }
    if recall_models and ev_models and not (recall_models & ev_models):
        return False

    return True


def strict_match_event_to_recall_keys(
    event: dict[str, Any],
    recall_k_pma_numbers: set[str],
) -> str | None:
    """Strictly match an event to a recall using ONLY raw ``pma_pmn_number``.

    Explicitly ignores loose openFDA auto-enriched ``device[*].openfda.k_number``
    fields to prevent product-code cross-contamination false positives.
    """
    raw_pmn = normalize_pma_pmn(event.get("pma_pmn_number"))
    if raw_pmn and raw_pmn in recall_k_pma_numbers:
        return raw_pmn
    return None


def scan_inv_link_510k(
    con: duckdb.DuckDBPyConnection,
    events_glob: str,
    ref_dir: Path,
    *,
    max_witnesses_per_rule: int = 15,
) -> dict[str, Any]:
    """Cross-join recall, enforcement, 510(k), PMA, and MAUDE events on strict raw keys."""
    p_recall = str(ref_dir / "recall.parquet")
    p_enf = str(ref_dir / "enforcement.parquet")
    p_510k = str(ref_dir / "510k.parquet")

    # 1. Build strict Recall <-> Enforcement <-> raw K/PMA mapping table
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE recall_keys AS
        WITH enf AS (
            SELECT
                UPPER(TRIM(recall_number)) AS recall_number,
                TRIM(event_id) AS event_id,
                classification,
                status AS enf_status,
                recall_initiation_date,
                termination_date AS enf_termination_date
            FROM read_parquet('{p_enf}')
        ),
        rec_enriched AS (
            SELECT
                r.cfres_id,
                UPPER(TRIM(r.product_res_number)) AS res_num,
                TRIM(r.res_event_number) AS res_event_num,
                RTRIM(UPPER(TRIM(r.product_code)), '-') AS product_code,
                r.recalling_firm,
                r.recall_status,
                REPLACE(COALESCE(r.event_date_initiated, ''), '-', '') AS init_date,
                REPLACE(COALESCE(r.event_date_terminated, ''), '-', '') AS term_date,
                r.reason_for_recall,
                r.product_description,
                r.root_cause_description,
                COALESCE(e1.classification, e2.classification, 'Unknown') AS recall_class,
                list_concat(COALESCE(r.k_numbers, []), COALESCE(r.pma_numbers, [])) AS raw_doc_nums
            FROM read_parquet('{p_recall}') r
            LEFT JOIN enf e1
                ON UPPER(TRIM(r.product_res_number)) = e1.recall_number
               AND r.product_res_number IS NOT NULL AND r.product_res_number <> ''
            LEFT JOIN (
                SELECT event_id, MIN(classification) AS classification
                FROM enf
                WHERE event_id IS NOT NULL AND event_id <> ''
                GROUP BY 1
            ) e2
                ON TRIM(r.res_event_number) = e2.event_id
        ),
        exploded AS (
            SELECT
                cfres_id,
                res_num,
                res_event_num,
                product_code,
                recalling_firm,
                recall_status,
                init_date,
                term_date,
                reason_for_recall,
                product_description,
                root_cause_description,
                recall_class,
                UPPER(TRIM(UNNEST(raw_doc_nums))) AS doc_num
            FROM rec_enriched
        )
        SELECT *
        FROM exploded
        WHERE regexp_matches(doc_num, '^(K|P|H|DEN|BP|BK)[0-9]{{5,7}}$')
        """
    )

    # 2. Aggregate MAUDE events by strict raw pma_pmn_number
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE event_by_doc AS
        SELECT
            UPPER(TRIM(pma_pmn_number)) AS doc_num,
            COUNT(*)::BIGINT AS total_mdrs,
            SUM(CASE WHEN event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS death_mdrs,
            SUM(CASE WHEN event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS injury_mdrs,
            MIN(date_of_event) FILTER (WHERE LENGTH(date_of_event) = 8) AS min_event_date,
            MAX(date_of_event) FILTER (WHERE LENGTH(date_of_event) = 8) AS max_event_date,
            ANY_VALUE(product_code) AS product_code,
            ANY_VALUE(brand_name) AS brand_name,
            ANY_VALUE(generic_name) AS generic_name,
            ANY_VALUE(manufacturer_d_name) AS manufacturer_d_name,
            LIST(mdr_report_key ORDER BY CASE event_type WHEN 'Death' THEN 0 WHEN 'Injury' THEN 1 ELSE 2 END, date_received DESC)[:8] AS sample_keys
        FROM read_parquet('{events_glob}')
        WHERE pma_pmn_number IS NOT NULL
          AND regexp_matches(UPPER(TRIM(pma_pmn_number)), '^(K|P|H|DEN|BP|BK)[0-9]{{5,7}}$')
        GROUP BY 1
        """
    )

    prevalence: dict[str, dict[str, int]] = {}
    witnesses: list[Witness] = []
    clusters: list[dict[str, Any]] = []

    # Sub-rule A: Post-termination active Death/Injury clusters after Class I recall termination
    # with zero newer recall initiated after term_date for that exact doc_num.
    # Uses ROW_NUMBER() so recall metadata strictly comes from one recall row (DK-13/14/16)
    # and constrains by recall product_code when present to curb umbrella-PMA leaks (DK-31).
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE post_term_clusters AS
        WITH class1_term_ranked AS (
            SELECT
                doc_num,
                term_date AS last_term_date,
                init_date AS last_init_date,
                res_num AS recall_number,
                cfres_id,
                recalling_firm,
                product_code AS recall_product_code,
                reason_for_recall,
                ROW_NUMBER() OVER (
                    PARTITION BY doc_num
                    ORDER BY term_date DESC, init_date DESC, res_num DESC, cfres_id DESC
                ) AS rn
            FROM recall_keys
            WHERE recall_class = 'Class I'
              AND recall_status = 'Terminated'
              AND LENGTH(term_date) = 8
        ),
        class1_term AS (
            SELECT * EXCLUDE (rn)
            FROM class1_term_ranked
            WHERE rn = 1
        ),
        newer_recalls AS (
            SELECT doc_num, MAX(init_date) AS max_any_init_date
            FROM recall_keys
            WHERE LENGTH(init_date) = 8
            GROUP BY doc_num
        ),
        no_new_recall AS (
            SELECT c.*
            FROM class1_term c
            LEFT JOIN newer_recalls n ON c.doc_num = n.doc_num
            WHERE n.max_any_init_date IS NULL OR n.max_any_init_date <= c.last_term_date
        )
        SELECT
            r.doc_num,
            r.recall_number,
            r.cfres_id,
            r.recalling_firm,
            r.last_term_date,
            r.reason_for_recall,
            COUNT(*)::BIGINT AS post_term_severe_mdrs,
            SUM(CASE WHEN e.event_type = 'Death' THEN 1 ELSE 0 END)::BIGINT AS post_term_deaths,
            SUM(CASE WHEN e.event_type = 'Injury' THEN 1 ELSE 0 END)::BIGINT AS post_term_injuries,
            MAX(e.date_of_event) AS latest_event_date,
            COALESCE(NULLIF(r.recall_product_code, ''), ANY_VALUE(e.product_code)) AS product_code,
            ANY_VALUE(e.brand_name) AS brand_name,
            ANY_VALUE(e.generic_name) AS generic_name,
            ANY_VALUE(e.manufacturer_d_name) AS manufacturer_d_name,
            LIST(e.mdr_report_key ORDER BY CASE e.event_type WHEN 'Death' THEN 0 ELSE 1 END, e.date_received DESC)[:8] AS sample_keys
        FROM no_new_recall r
        INNER JOIN read_parquet('{events_glob}') e
            ON UPPER(TRIM(e.pma_pmn_number)) = r.doc_num
           AND (
               r.recall_product_code IS NULL
               OR TRIM(r.recall_product_code) = ''
               OR UPPER(TRIM(COALESCE(e.product_code, ''))) = UPPER(TRIM(r.recall_product_code))
           )
        WHERE e.event_type IN ('Death', 'Injury')
          AND LENGTH(e.date_of_event) = 8
          AND e.date_of_event > r.last_term_date
          AND e.date_of_event <= '20261223'
        GROUP BY 1, 2, 3, 4, 5, 6, r.recall_product_code
        HAVING COUNT(*) >= 10
        """
    )

    agg_a = con.execute(
        """
        SELECT COUNT(*)::BIGINT, COALESCE(SUM(post_term_deaths), 0)::BIGINT,
               COALESCE(SUM(post_term_injuries), 0)::BIGINT
        FROM post_term_clusters
        """
    ).fetchone()
    prevalence["post_termination_severe_cluster"] = {
        "total": int(agg_a[0] or 0),
        "deaths": int(agg_a[1] or 0),
        "injuries": int(agg_a[2] or 0),
    }

    rows_a = con.execute(
        f"""
        SELECT *
        FROM post_term_clusters
        ORDER BY post_term_deaths DESC, post_term_severe_mdrs DESC
        LIMIT {max_witnesses_per_rule}
        """
    ).fetchall()
    for r in rows_a:
        (
            doc_num,
            recall_num,
            cfres_id,
            firm,
            term_dt,
            reason,
            sev_cnt,
            deaths,
            injuries,
            latest_dt,
            pc,
            bn,
            gn,
            mfr,
            keys,
        ) = r
        score = round(min(100.0, 40.0 + float(deaths) * 2.0 + float(injuries) * 0.05), 2)
        witnesses.append(
            Witness(
                invariant_id="INV-LINK-510K",
                sub_rule="post_termination_severe_cluster",
                proof_backing="GRAPH_REACHABILITY",
                proof_tier=2,
                mdr_report_key=str(keys[0]),
                related_keys=[str(k) for k in keys],
                product_code=pc or None,
                brand_name=bn or None,
                generic_name=gn or None,
                manufacturer_name=mfr or firm or None,
                pma_pmn_number=doc_num,
                event_type="Death" if deaths > 0 else "Injury",
                date_received=latest_dt,
                severity_score=score,
                summary=(
                    f"Post-termination severe cluster on {doc_num}: {deaths} Death and "
                    f"{injuries} Injury MDRs occurred after Class I recall {recall_num} "
                    f"terminated on {term_dt}, with zero subsequent recall."
                ),
                evidence={
                    "pma_pmn_number": doc_num,
                    "recall_number": recall_num,
                    "cfres_id": cfres_id,
                    "recalling_firm": firm,
                    "recall_terminated_date": term_dt,
                    "post_term_deaths": int(deaths),
                    "post_term_injuries": int(injuries),
                    "post_term_severe_mdrs": int(sev_cnt),
                    "latest_event_date": latest_dt,
                    "reason_for_recall": (reason or "")[:400],
                },
                openfda_query=f'pma_pmn_number:"{doc_num}"',
            )
        )
        clusters.append(
            ManufacturerCluster(
                manufacturer_name=mfr or firm or "UNKNOWN",
                product_code=pc or "UNK",
                invariant_id="INV-LINK-510K",
                sub_rule="post_termination_severe_cluster",
                proof_backing="GRAPH_REACHABILITY",
                hit_count=int(sev_cnt),
                death_count=int(deaths),
                injury_count=int(injuries),
                sample_mdr_keys=[str(k) for k in keys],
                notes=f"Doc {doc_num} after terminated Class I recall {recall_num} ({term_dt}).",
            ).model_dump()
        )

    # Sub-rule B: Recalled-predicate / successor 510(k) lineage reachability
    # Same (applicant, product_code) where predecessor k_pred suffered Class I recall
    # and successor k_succ cleared later under same applicant & product_code accumulates severe MDRs
    # without itself having a Class I recall. Uses ROW_NUMBER() to draw all predicate recall
    # fields from one single recall row (fixing DK-16 MIN/ANY_VALUE stitching bug).
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE recalled_lineage AS
        WITH k_clean AS (
            SELECT
                UPPER(TRIM(k_number)) AS k_number,
                UPPER(TRIM(product_code)) AS product_code,
                UPPER(TRIM(applicant)) AS applicant,
                device_name,
                REPLACE(COALESCE(decision_date, ''), '-', '') AS decision_date
            FROM read_parquet('{p_510k}')
            WHERE k_number IS NOT NULL AND regexp_matches(UPPER(TRIM(k_number)), '^K[0-9]{{6}}$')
              AND product_code IS NOT NULL AND TRIM(product_code) <> ''
              AND applicant IS NOT NULL AND TRIM(applicant) <> ''
              AND LENGTH(REPLACE(COALESCE(decision_date, ''), '-', '')) = 8
        ),
        class1_k AS (
            SELECT DISTINCT doc_num AS k_number, res_num, init_date, recalling_firm, reason_for_recall
            FROM recall_keys
            WHERE recall_class = 'Class I' AND doc_num LIKE 'K%'
        ),
        pred_recalled AS (
            SELECT
                k.applicant,
                k.product_code,
                k.k_number AS pred_k,
                k.decision_date AS pred_decision_date,
                c.res_num AS pred_recall_number,
                c.init_date AS pred_recall_date,
                c.recalling_firm AS pred_recalling_firm,
                c.reason_for_recall AS pred_recall_reason
            FROM k_clean k
            INNER JOIN class1_k c ON k.k_number = c.k_number
        ),
        succ_ranked AS (
            SELECT
                s.k_number AS succ_k,
                s.applicant,
                s.product_code,
                s.device_name AS succ_device_name,
                s.decision_date AS succ_decision_date,
                p.pred_k,
                p.pred_recall_number,
                p.pred_recall_date,
                p.pred_recalling_firm,
                p.pred_recall_reason,
                ROW_NUMBER() OVER (
                    PARTITION BY s.k_number
                    ORDER BY p.pred_recall_date ASC, p.pred_k ASC, p.pred_recall_number ASC
                ) AS rn
            FROM k_clean s
            INNER JOIN pred_recalled p
                ON s.applicant = p.applicant
               AND s.product_code = p.product_code
               AND s.k_number <> p.pred_k
               AND s.decision_date > p.pred_recall_date
            LEFT JOIN class1_k own_c1 ON s.k_number = own_c1.k_number
            WHERE own_c1.k_number IS NULL
        ),
        succ AS (
            SELECT * EXCLUDE (rn)
            FROM succ_ranked
            WHERE rn = 1
        )
        SELECT
            s.*,
            e.total_mdrs,
            e.death_mdrs,
            e.injury_mdrs,
            e.brand_name,
            e.generic_name,
            e.manufacturer_d_name,
            e.max_event_date,
            e.sample_keys
        FROM succ s
        INNER JOIN event_by_doc e ON s.succ_k = e.doc_num
        WHERE (e.death_mdrs >= 3 OR e.injury_mdrs >= 50)
        """
    )

    rows_b_raw = con.execute(
        """
        SELECT *
        FROM recalled_lineage
        ORDER BY death_mdrs DESC, injury_mdrs DESC
        """
    ).fetchall()
    # Enforce firm/applicant overlap to block cross-linked third-party vendor recalls (DK-16)
    rows_b_filtered = [r for r in rows_b_raw if not r[8] or firms_match(r[1], r[8])]
    prevalence["recalled_predicate_lineage"] = {
        "total": len(rows_b_filtered),
        "deaths": sum(int(r[11]) for r in rows_b_filtered),
        "injuries": sum(int(r[12]) for r in rows_b_filtered),
    }

    for r in rows_b_filtered[:max_witnesses_per_rule]:
        (
            succ_k,
            applicant,
            pc,
            succ_dev,
            succ_dt,
            pred_k,
            pred_rec,
            pred_rec_dt,
            _pred_firm,
            pred_reason,
            tot_mdrs,
            deaths,
            injuries,
            bn,
            gn,
            mfr,
            max_ev_dt,
            keys,
        ) = r
        score = round(min(98.0, 35.0 + float(deaths) * 3.0 + float(injuries) * 0.04), 2)
        witnesses.append(
            Witness(
                invariant_id="INV-LINK-510K",
                sub_rule="recalled_predicate_lineage",
                proof_backing="GRAPH_REACHABILITY",
                proof_tier=2,
                mdr_report_key=str(keys[0]),
                related_keys=[str(k) for k in keys],
                product_code=pc or None,
                brand_name=bn or succ_dev or None,
                generic_name=gn or None,
                manufacturer_name=mfr or applicant or None,
                pma_pmn_number=succ_k,
                event_type="Death" if deaths > 0 else "Injury",
                date_received=max_ev_dt,
                severity_score=score,
                summary=(
                    f"Successor 510(k) {succ_k} (cleared {succ_dt}, {applicant}, product_code {pc}) "
                    f"follows Class I recalled predecessor {pred_k} (recall {pred_rec}, {pred_rec_dt}) "
                    f"and has accumulated {deaths} Death / {injuries} Injury MDRs with no Class I recall."
                ),
                evidence={
                    "successor_k_number": succ_k,
                    "successor_decision_date": succ_dt,
                    "successor_device_name": succ_dev,
                    "predecessor_k_number": pred_k,
                    "predecessor_recall_number": pred_rec,
                    "predecessor_recall_date": pred_rec_dt,
                    "predecessor_recall_reason": (pred_reason or "")[:350],
                    "applicant": applicant,
                    "product_code": pc,
                    "total_mdrs": int(tot_mdrs),
                    "death_mdrs": int(deaths),
                    "injury_mdrs": int(injuries),
                },
                openfda_query=f'pma_pmn_number:"{succ_k}"',
            )
        )

    # Sub-rule C1: Class I recall citing patient deaths with 0 matching Death MDRs on exact doc_num
    c1_rows = con.execute(
        """
        SELECT
            r.cfres_id,
            r.res_num,
            r.doc_num,
            r.product_code,
            r.recalling_firm,
            r.init_date,
            r.reason_for_recall,
            COALESCE(e.total_mdrs, 0)::BIGINT AS total_mdrs,
            COALESCE(e.death_mdrs, 0)::BIGINT AS death_mdrs,
            COALESCE(e.injury_mdrs, 0)::BIGINT AS injury_mdrs,
            e.sample_keys
        FROM recall_keys r
        LEFT JOIN event_by_doc e ON r.doc_num = e.doc_num
        WHERE r.recall_class = 'Class I'
          AND r.reason_for_recall IS NOT NULL
          AND regexp_matches(LOWER(r.reason_for_recall), '\\b(death|deaths|fatal|fatalities|died)\\b')
          AND COALESCE(e.death_mdrs, 0) = 0
        ORDER BY r.init_date DESC
        """
    ).fetchall()
    c1_filtered = [r for r in c1_rows if recall_cites_death(r[6])]
    prevalence["recall_death_zero_mdr"] = {
        "total": len(c1_filtered),
        "deaths": 0,
        "injuries": sum(int(r[9]) for r in c1_filtered),
    }
    seen_c1: set[str] = set()
    c1_added = 0
    for r in c1_filtered:
        if c1_added >= max_witnesses_per_rule:
            break
        cfres_id, res_num, doc_num, pc, firm, init_dt, reason, tot_m, d_m, i_m, keys = r
        if doc_num in seen_c1:
            continue
        seen_c1.add(doc_num)
        anchor_key = str(keys[0]) if keys else f"RECALL-{res_num or cfres_id}"
        witnesses.append(
            Witness(
                invariant_id="INV-LINK-510K",
                sub_rule="recall_death_zero_mdr",
                proof_backing="GRAPH_REACHABILITY",
                proof_tier=2,
                mdr_report_key=anchor_key,
                related_keys=[str(k) for k in (keys or [])],
                product_code=pc or None,
                manufacturer_name=firm or None,
                pma_pmn_number=doc_num,
                event_type="Recall-MDR Discrepancy",
                date_received=init_dt or None,
                severity_score=70.0,
                summary=(
                    f"Class I recall {res_num} ({firm}, {doc_num}, initiated {init_dt}) "
                    f"cites death/fatality risk in reason_for_recall but has 0 Death MDRs "
                    f"(total_mdrs={tot_m}) under exact pma_pmn_number={doc_num}."
                ),
                evidence={
                    "cfres_id": cfres_id,
                    "recall_number": res_num,
                    "pma_pmn_number": doc_num,
                    "recalling_firm": firm,
                    "init_date": init_dt,
                    "reason_for_recall": (reason or "")[:400],
                    "total_mdrs_for_doc": int(tot_m),
                    "death_mdrs_for_doc": int(d_m),
                    "injury_mdrs_for_doc": int(i_m),
                },
                openfda_query=f'pma_pmn_number:"{doc_num}"',
            )
        )
        c1_added += 1

    # Sub-rule C2: Massive Death MDR cluster (>= 50 Death MDRs) on exact pma_pmn_number with 0 recalls
    c2_agg = con.execute(
        """
        SELECT COUNT(*)::BIGINT, COALESCE(SUM(e.death_mdrs), 0)::BIGINT,
               COALESCE(SUM(e.injury_mdrs), 0)::BIGINT
        FROM event_by_doc e
        LEFT JOIN (SELECT DISTINCT doc_num FROM recall_keys) r ON e.doc_num = r.doc_num
        WHERE r.doc_num IS NULL
          AND e.death_mdrs >= 50
        """
    ).fetchone()
    prevalence["unrecalled_death_cluster"] = {
        "total": int(c2_agg[0] or 0),
        "deaths": int(c2_agg[1] or 0),
        "injuries": int(c2_agg[2] or 0),
    }

    c2_rows = con.execute(
        f"""
        SELECT
            e.doc_num, e.total_mdrs, e.death_mdrs, e.injury_mdrs,
            e.min_event_date, e.max_event_date, e.product_code,
            e.brand_name, e.generic_name, e.manufacturer_d_name, e.sample_keys
        FROM event_by_doc e
        LEFT JOIN (SELECT DISTINCT doc_num FROM recall_keys) r ON e.doc_num = r.doc_num
        WHERE r.doc_num IS NULL
          AND e.death_mdrs >= 50
        ORDER BY e.death_mdrs DESC
        LIMIT {max_witnesses_per_rule}
        """
    ).fetchall()
    for r in c2_rows:
        doc_num, tot_m, d_m, i_m, min_dt, max_dt, pc, bn, gn, mfr, keys = r
        witnesses.append(
            Witness(
                invariant_id="INV-LINK-510K",
                sub_rule="unrecalled_death_cluster",
                proof_backing="GRAPH_REACHABILITY",
                proof_tier=2,
                mdr_report_key=str(keys[0]),
                related_keys=[str(k) for k in keys],
                product_code=pc or None,
                brand_name=bn or None,
                generic_name=gn or None,
                manufacturer_name=mfr or None,
                pma_pmn_number=doc_num,
                event_type="Death",
                date_received=max_dt,
                severity_score=round(min(99.0, 50.0 + float(d_m) * 0.05), 2),
                summary=(
                    f"Unrecalled Death MDR cluster on {doc_num} ({bn or gn or pc}): "
                    f"{d_m} Death MDRs and {i_m} Injury MDRs ({min_dt}..{max_dt}) with "
                    f"0 matching device/recall entries for {doc_num}."
                ),
                evidence={
                    "pma_pmn_number": doc_num,
                    "total_mdrs": int(tot_m),
                    "death_mdrs": int(d_m),
                    "injury_mdrs": int(i_m),
                    "min_event_date": min_dt,
                    "max_event_date": max_dt,
                },
                openfda_query=f'pma_pmn_number:"{doc_num}"',
            )
        )

    return {
        "invariant_id": "INV-LINK-510K",
        "proof_backing": "GRAPH_REACHABILITY",
        "proof_tier": 2,
        "prevalence": prevalence,
        "clusters": clusters,
        "witnesses": [w.model_dump() for w in witnesses],
    }
