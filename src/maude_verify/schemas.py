"""Pydantic models for witnesses, clusters, docket entries, and Wave 2 verdicts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from maude_verify.config import InvariantId, ProofBacking, SCHEMAS_DIR


class Witness(BaseModel):
    """A single invariant violation or screen hit with explicit proof backing."""

    invariant_id: InvariantId
    sub_rule: str = Field(..., min_length=2)
    proof_backing: ProofBacking
    proof_tier: Literal[1, 2, 3]
    mdr_report_key: str = Field(..., min_length=1)
    report_number: str | None = None
    related_keys: list[str] = Field(default_factory=list)
    product_code: str | None = None
    brand_name: str | None = None
    generic_name: str | None = None
    manufacturer_name: str | None = None
    pma_pmn_number: str | None = None
    event_type: str | None = None
    date_received: str | None = None
    severity_score: float = Field(..., ge=0.0)
    summary: str = Field(..., min_length=10)
    evidence: dict[str, Any] = Field(default_factory=dict)
    smtlib2_ref: str | None = None
    unsat_core: list[str] = Field(default_factory=list)
    openfda_query: str | None = None


class ManufacturerCluster(BaseModel):
    """Aggregated manufacturer × product_code anomaly concentration."""

    manufacturer_name: str
    product_code: str
    invariant_id: InvariantId
    sub_rule: str
    proof_backing: ProofBacking
    hit_count: int = Field(..., ge=1)
    death_count: int = Field(default=0, ge=0)
    injury_count: int = Field(default=0, ge=0)
    sample_mdr_keys: list[str] = Field(default_factory=list)
    sample_report_numbers: list[str] = Field(default_factory=list)
    notes: str = ""


class DocketEntry(BaseModel):
    """Stratified Wave 2 forensic investigation docket item (DK-01 .. DK-32)."""

    docket_id: str = Field(..., pattern=r"^DK-\d{2}$")
    invariant_id: InvariantId
    sub_rule: str
    proof_backing: ProofBacking
    proof_tier: Literal[1, 2, 3]
    stratum: str
    priority_rank: int = Field(..., ge=1)
    mdr_report_keys: list[str] = Field(..., min_length=1)
    report_numbers: list[str] = Field(default_factory=list)
    product_code: str | None = None
    brand_name: str | None = None
    manufacturer_name: str | None = None
    pma_pmn_number: str | None = None
    recall_numbers: list[str] = Field(default_factory=list)
    witness: Witness
    live_verification_queries: list[str] = Field(default_factory=list)
    literature_search_terms: list[str] = Field(default_factory=list)
    red_team_hypotheses: list[str] = Field(default_factory=list)


class LiteratureSource(BaseModel):
    """Verified external literature or regulatory reference."""

    source_type: Literal[
        "pubmed",
        "europepmc",
        "arxiv",
        "fda",
        "openfda",
        "journal_web",
        "other",
    ]
    identifier: str = Field(
        ...,
        min_length=2,
        description="PMID, PMCID, arXiv ID, FDA Recall/510(k)/PMA ID, or DOI",
    )
    url: str = Field(..., pattern=r"^https?://")
    title: str = Field(..., min_length=3)
    relevance: str = Field(..., min_length=5)


class ContaminationHit(BaseModel):
    """Downstream paper, review, guideline, or ML benchmark affected by MAUDE anomalies."""

    citing_source: LiteratureSource
    contaminated_claim: str = Field(..., min_length=10)
    impact_severity: Literal["high", "medium", "low"]


class Verdict(BaseModel):
    """Strict machine-validated Wave 2 forensic & red-team verdict schema."""

    docket_id: str = Field(..., pattern=r"^DK-\d{2}$")
    invariant_id: InvariantId
    sub_rule: str
    proof_backing: ProofBacking
    mdr_report_keys: list[str] = Field(..., min_length=1)
    report_numbers: list[str] = Field(default_factory=list)
    verdict: Literal[
        "CONFIRMED_CORRUPTION",
        "LITERATURE_CONTAMINATION",
        "CONFIRMED_CONTRADICTION",
        "DOWNGRADED_REGULATORY_EXPLAINED",
        "KNOWN_ERRATA",
        "KILLED_ARTIFACT",
    ]
    confidence: Literal["high", "medium", "low"]
    investigator_worker: str = Field(..., min_length=2)
    red_team_worker: str = Field(..., min_length=2)
    verifier_worker: str | None = None
    verifier_status: Literal["PENDING", "APPROVED", "DISPUTED", "REVISED"] = "PENDING"
    live_api_checked_utc: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}T")
    live_api_urls: list[str] = Field(..., min_length=1)
    verbatim_evidence: list[str] = Field(..., min_length=1)
    smt_replayed: Literal["unsat_verified", "not_applicable", "failed"] = "not_applicable"
    red_team_falsification_attempts: list[str] = Field(..., min_length=1)
    contamination_hits: list[ContaminationHit] = Field(default_factory=list)
    literature_sources: list[LiteratureSource] = Field(default_factory=list)
    regression_test_needed: str | None = None
    summary: str = Field(..., min_length=20)


def export_verdict_json_schema(output_path: Path | None = None) -> Path:
    """Export Verdict Pydantic model JSON schema to schemas/verdict.schema.json."""
    target = output_path or (SCHEMAS_DIR / "verdict.schema.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    schema = Verdict.model_json_schema()
    target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    return target
