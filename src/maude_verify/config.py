"""Central paths, constants, and proof-backing taxonomy for maude-verify."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PARQUET_DIR = DATA_DIR / "parquet"
INVARIANTS_DIR = DATA_DIR / "invariants"
WITNESSES_DIR = ROOT_DIR / "witnesses"
VERDICTS_DIR = ROOT_DIR / "verdicts"
SCHEMAS_DIR = ROOT_DIR / "schemas"
SITE_DIR = ROOT_DIR / "site"
MANIFEST_PATH = DATA_DIR / "manifest.json"
DOCKET_PATH = DATA_DIR / "docket.json"
DOCKET_MD_PATH = DATA_DIR / "docket.md"
PREVALENCE_PATH = DATA_DIR / "prevalence_summary.json"
CLUSTERS_PATH = DATA_DIR / "manufacturer_clusters.json"

OPENFDA_DOWNLOAD_MANIFEST_URL = "https://api.fda.gov/download.json"
OPENFDA_API_BASE = "https://api.fda.gov"

# Endpoints harvested in Wave 1
REFERENCE_ENDPOINTS: tuple[str, ...] = (
    "classification",
    "510k",
    "pma",
    "recall",
    "enforcement",
)

ProofBacking = Literal[
    "Z3_SMT_UNSAT",
    "EXACT_ARITHMETIC",
    "INTERVAL_ORDER",
    "GRAPH_REACHABILITY",
    "HEURISTIC_SCREEN",
]

InvariantId = Literal[
    "INV-TIME-DAG",
    "INV-COUNT-SMT",
    "INV-RECLASS",
    "INV-LINK-510K",
    "INV-SCHEMA",
    "INV-CLONE",
    "INV-XREF-LIT",
]

INVARIANT_PROOF_BACKING: dict[str, ProofBacking] = {
    "INV-TIME-DAG": "Z3_SMT_UNSAT",
    "INV-COUNT-SMT": "Z3_SMT_UNSAT",
    "INV-RECLASS": "EXACT_ARITHMETIC",
    "INV-LINK-510K": "GRAPH_REACHABILITY",
    "INV-SCHEMA": "EXACT_ARITHMETIC",
    "INV-CLONE": "HEURISTIC_SCREEN",
    "INV-XREF-LIT": "HEURISTIC_SCREEN",
}

PROOF_TIER_MAP: dict[ProofBacking, int] = {
    "Z3_SMT_UNSAT": 1,
    "EXACT_ARITHMETIC": 2,
    "INTERVAL_ORDER": 2,
    "GRAPH_REACHABILITY": 2,
    "HEURISTIC_SCREEN": 3,
}

# Known MAUDE placeholder / epoch sentinel dates excluded from INV-TIME-DAG
SENTINEL_DATES: frozenset[str] = frozenset(
    {
        "19000101",
        "19010101",
        "19700101",
        "19691231",
        "18991230",
        "18991231",
        "00000000",
        "99991231",
        "99990101",
        "20991231",
        "19111111",
        "11111111",
    }
)
