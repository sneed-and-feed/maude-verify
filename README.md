# `maude-verify` — Formal Forensic Audit of openFDA MAUDE

A 3-wave formal-verification forensic audit of the full historical **openFDA MAUDE** medical device adverse event corpus (`device/event`, **27,115,485** reports across `1991-12-24`..`2026-11-30`, pinned `openfda_last_updated: 2026-12-23`) cross-linked against **openFDA `device/recall`**, **`device/enforcement`**, **`device/510k`**, **`device/pma`**, and **`device/classification`**.

- **Interactive Explorer (Live)**: <https://maude-verify.sneed-and-feed.workers.dev>
- **Full Forensic Report**: [`REPORT.md`](REPORT.md)
- **Verified Verdict Dossiers**: [`verdicts/DK-01.json`](verdicts/DK-01.json) – [`verdicts/DK-32.json`](verdicts/DK-32.json) (**32 / 32 `APPROVED`** — 8 `CONFIRMED_CORRUPTION`, 7 `CONFIRMED_CONTRADICTION`, 1 `LITERATURE_CONTAMINATION` [3 peer-reviewed papers], 10 `DOWNGRADED_REGULATORY_EXPLAINED`, 6 `KILLED_ARTIFACT`)
- **Standalone Z3 Proofs**: [`witnesses/`](witnesses/) (**184 / 184** `QF_LIA` `.smt2` proofs independently replayed `UNSAT`)

## Strict 3-Tier Provenance Taxonomy

Every finding and prevalence table in `maude-verify` declares its exact `proof_backing` tier and never blends counts across tiers:

- **Tier 1 — `Z3_SMT_UNSAT`** (standalone replayable `witnesses/*.smt2` proofs in `QF_LIA`):
  - `INV-TIME-DAG`: Causal temporal partial-order inversions (`manufacture ≤ expiration`, `manufacture ≤ implant ≤ explant`, `manufacture ≤ event ≤ date_received`, and commercial `clearance ≤ event` excluding IDE/exemption reports and sentinel dates).
  - `INV-COUNT-SMT`: Event / device / patient multiplicity conservation and follow-up chain count monotonicity.
- **Tier 2 — Deterministic (`EXACT_ARITHMETIC` / `GRAPH_REACHABILITY`)**:
  - `INV-RECLASS`: Cross-version severity downgrades (`Death → Malfunction`, `Death → Injury`, `Injury → Malfunction`) and patient Death outcome erasure across versions sharing `report_number`.
  - `INV-LINK-510K`: Strict raw-key (`pma_pmn_number` / `k_numbers` / `pma_numbers`) post-recall-termination Death/Injury clusters, recalled-predicate successor 510(k) lineages, recall-vs-MDR death contradictions, and unrecalled death clusters (never loose `openfda.*` product-code enrichment).
  - `INV-SCHEMA`: Silent death-as-malfunction misfilings (`event_type="Malfunction"` with `Death` patient outcome), `Death` events lacking `Death` outcomes, future dates, `date_added < date_received`, quarantined sentinel dates (`19000101`/`19700101`), and malformed `pma_pmn_number` values.
- **Tier 3 — `HEURISTIC_SCREEN`** (high-entropy triage):
  - `INV-CLONE`: High-entropy batch-replay loops across distinct `report_number` values (excluding `Initial`/`Followup` pairs, ASR/VMSR summary reports, and short/boilerplate narratives).
  - `INV-XREF-LIT`: Downstream scientific literature & ML-benchmark contamination targets (PubMed, Europe PMC, arXiv).

## Quickstart

```bash
uv sync --extra dev
uv run pytest -v

# Harvest reference endpoints and stream MAUDE event shards into Zstd Parquet
uv run python -m maude_verify.harvest --max-shards 50 --workers 3

# Run all 3-tier invariants, export standalone Z3 .smt2 proofs, and build 32-case docket
uv run python -m maude_verify.run_wave1

# Replay all exported Z3 SMT-LIB2 proofs and validate verdicts
uv run python scripts/verify_witness.py --all-smt
uv run python scripts/verify_witness.py --docket data/docket.json --limit 32
uv run python scripts/validate_verdicts.py
```

## openFDA Terms & Licensing

Data sourced from [openFDA](https://open.fda.gov/) under [CC0 1.0 Universal](https://open.fda.gov/license/) subject to [openFDA API Terms](https://open.fda.gov/apis/). Do not rely on openFDA data to make decisions regarding medical care; all raw results are unvalidated public regulatory data. Every harvest manifest (`data/manifest.json`), report, and explorer footer pins openFDA's `meta.last_updated` timestamp and documents all transformations.
