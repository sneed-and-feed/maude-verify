# Implementation Plan — `maude-verify` (Formal Forensic Audit of openFDA MAUDE)

## Goal Description

Build and execute **`maude-verify`**, a 3-wave formal-verification forensic audit of **openFDA MAUDE** (`device/event`, ~26.8M medical device adverse event reports) cross-linked against **openFDA `device/recall`**, **`device/enforcement`**, **`device/510k`**, **`device/pma`**, and **`device/classification`**, plus downstream **PubMed**, **Europe PMC**, and **arXiv** literature/ML-benchmark contamination tracing.

This plan directly incorporates every architectural, formal-methods, red-teaming, and deployment lesson learned during [`ct-verify`](https://github.com/sneed-and-feed/ct-verify), engineered from commit 1 to avoid the scale bottlenecks and false-positive traps discovered in Waves 1–2.

> [!IMPORTANT]
> **openFDA Terms & Licensing Notice**: Before downloading or querying openFDA data, review the API terms at https://open.fda.gov/apis/ and license at https://open.fda.gov/license. Every harvest manifest, report, and explorer footer will pin openFDA's `meta.last_updated` timestamp and explicitly document all transformations.

---

## Key Lessons Transferred from `ct-verify` to MAUDE

| Lesson from `ct-verify` | How It Applies to `maude-verify` |
| --- | --- |
| **1. Strict 3-Tier Provenance From Day 1** (`Z3_SMT_UNSAT` vs Deterministic vs `HEURISTIC_SCREEN`) | At ~26.8M records, heuristic rules will emit hundreds of thousands of rows. Every invariant must declare `proof_backing` upfront (`Z3_SMT_UNSAT`, `EXACT_ARITHMETIC`, `INTERVAL_ORDER`, `GRAPH_REACHABILITY`, `HEURISTIC_SCREEN`) and never blend counts in `docket.md`, `REPORT.md`, or `site/`. |
| **2. Streaming Shard-by-Shard Storage (`83 GB` VM Disk)** | `ct-verify` (`617K` + `81.5K`) fit raw gzipped on disk (`~835 MB`). MAUDE's full bulk `.json.zip` corpus is ~40× larger (~150+ GB uncompressed). We must stream each S3 `.json.zip` shard → project lean typed columns into Zstd Parquet (`~8–14 GB` total) → delete raw `.zip` immediately, checkpointed per shard in `data/manifest.json` in ~2–3 min batches (well below the ~9m52s command cap). |
| **3. Pre-Guard Domain False-Positive Traps Before Wave 1** | Just as `ct-verify` had historical controls, maternal-infant dyads, and low-entropy `['1|||']*7` clone collisions, MAUDE has four predictable traps that must be guarded *before* docket generation: (a) **Supplemental/Follow-up MDRs** sharing `report_number` vs genuine batch-replay loops, (b) **ASR / VMSR summary reports**, (c) **boilerplate short-narrative clone collisions** (require high-entropy composite fingerprints), and (d) **openFDA auto-enriched `openfda.*` fields** joined loosely by `product_code` (never trust `openfda.k_number` without checking raw `pma_pmn_number` / `brand_name` / `udi_di`). |
| **4. Date-Interval Lifting & Sentinel Separation** | Reuse `ct-verify`'s `DateInterval` engine (`YYYYMMDD` + partial/sentinel detection) to separate epoch/placeholder typos (`19000101`, `19700101`) from genuine causality inversions (`date_of_event < date_of_manufacture`, `date_received < date_of_event`, `explant < implant`). |
| **5. Wave 2 Adversarial Swarm + Fresh Verifier** | Keep `swarm/` out of the repo; enforce `schemas/verdict.schema.json` + `scripts/validate_verdicts.py --require-complete --require-verified`; run `gemini-helium-xhigh` investigators/red-teamers/literature auditors + a fresh `gemini-4-neon-high` independent verifier checking live `api.fda.gov` (via `openfda_query.py`) and PubMed/PMC/arXiv. |
| **6. Day-1 CI + Modern Web Guidance Explorer** | Ship `.github/workflows/ci.yml` (`pytest`, `validate_verdicts.py`, `verify_witness.py --all-smt`, `build_site_data.py` drift check, `wrangler deploy --dry-run`) and a Modern Web Guidance Cloudflare Workers explorer (`site/` + `wrangler.jsonc`) with all dossiers collapsed by default, adaptive `light-dark()` theme, native `<details>`, sortable `@container` prevalence table, and live openFDA API verification. |

---

## Architecture Overview

```mermaid
flowchart TD
    A["openFDA Bulk Download Manifest (download.json)"] --> B["Wave 1A: Streaming 4-Core Shard Harvester"]
    B --> C["Compact Zstd Parquet + DuckDB (data/parquet/)"]
    C --> D1["Z3 QF_LIA Temporal Causality & Count Conservation (.smt2)"]
    C --> D2["Deterministic Interval / State-Machine / 510(k) Graph Checks"]
    C --> D3["High-Entropy Batch-Replay & Clone Fingerprinting"]
    D1 & D2 & D3 --> E["Stratified 32-Case Docket (data/docket.json + proof_backing)"]
    E --> F["Wave 2: Adversarial Swarm (Helium xHigh) + Verifier (Neon High)"]
    F --> G["Live openfda_query.py + PubMed / Europe PMC / arXiv Replay"]
    G --> H["32/32 APPROVED verdicts/DK-*.json"]
    H --> I["Wave 3: Regression Fixes + REPORT.md + Cloudflare Workers Explorer + CI"]
```

---

## Formal Invariant & Forensic Audit Families (Wave 1)

Every invariant maps to an explicit `proof_backing` tier:

### Tier 1 — `Z3_SMT_UNSAT` (Standalone Replayable `witnesses/*.smt2`)
1. **`INV-TIME-DAG` (Temporal Causality Difference Logic, `QF_LIA`)**:
   - Models causal partial order per MDR (`manufacture_date ≤ implant_date ≤ event_date ≤ report_date ≤ date_received`, `manufacture_date ≤ expiration_date`, `implant_date ≤ explant_date`) and cross-feed clearance order (`510k.decision_date` or `pma.decision_date ≤ commercial_event_date` when not IDE/investigational).
   - Emits minimal `unsat` core pinpointing exact conflicting date fields while excluding known sentinel placeholders (`19000101`, `19700101`) into a separate `INV-SCHEMA:sentinel_date` rule.
2. **`INV-COUNT-SMT` (Event / Patient / Device Multiplicity Conservation, `QF_LIA`)**:
   - Verifies conservation across `number_devices_in_event`, `number_patients_in_event`, `len(device)`, `len(patient)`, and supplemental `report_number` update chains (`Initial → Followup` monotonicity and contradictory total counts).

### Tier 2 — Deterministic (`EXACT_ARITHMETIC` / `INTERVAL_ORDER` / `GRAPH_REACHABILITY`)
3. **`INV-RECLASS` (Cross-Version Outcome Reclassification & Severity Erasure)**:
   - Groups all MDRs sharing `report_number` (`Initial submission` vs `Followup` / `Supplemental`) and detects **severity downgrades** (`Death → Malfunction`, `Death → Injury`, `Injury → Malfunction`) or **unexplained patient-outcome erasure** (`patient_sequence_number` outcomes vanishing across follow-ups), plus macro **reclassification wave spikes** by manufacturer × `product_code` × month (detecting systemic manufacturer re-coding campaigns).
4. **`INV-LINK-510K` (Recalled-Predicate Reachability & Unrecalled Injury Clusters)**:
   - Cross-joins `device/recall` (Class I/II) and `device/enforcement` against `device/510k` and `device/pma` using strict raw keys (`pma_pmn_number` / `k_number` / `udi_di`, never loose `openfda.*` enrichment).
   - Detects: (a) **active `Death`/`Injury` clusters** occurring *after* a Class I recall termination date with zero new recall, (b) **510(k) clearances whose predicate chain traces to a Class I recalled device** while accumulating severe MDRs, and (c) **recall-to-MDR count contradictions** (e.g., Class I recall citing deaths with 0 matching death MDRs, or massive death clusters with 0 recall records).
5. **`INV-SCHEMA` (openFDA / FDA CDRH Pipeline & Metadata Corruptions)**:
   - Future `date_received` / `date_of_event`, `date_added < date_received`, malformed `udi_di` / `pma_pmn_number` formats, contradictory `event_type="Death"` with `patient.sequence_number_outcome` containing zero `"Death"` entries (or vice versa: `patient.sequence_number_outcome` contains `"Death"` while `event_type="Malfunction"` — **silent death-as-malfunction misfiling!**).

### Tier 3 — `HEURISTIC_SCREEN` (High-Entropy Triage Only)
6. **`INV-CLONE` (Batch-Replay & Cross-Key Cloning Loops)**:
   - Computes high-entropy fingerprints over `(manufacturer_d_name, brand_name, date_of_event, lot_number/model_number, normalized narrative hash where len >= 180 chars)` across **distinct `report_number` values** (strictly excluding legitimate `Initial`/`Followup` pairs sharing `report_number` and excluding ASR/VMSR summary reports!).
   - Detects manufacturer/submission-gateway replay loops producing dozens to thousands of cloned MDRs inflating MAUDE signal counts.
7. **`INV-XREF-LIT` (Downstream Scientific Literature & Regulatory Contamination)**:
   - Cross-queries **PubMed**, **Europe PMC**, and **arXiv** for top corrupted `product_code`s, device brand names, recall numbers, and known MAUDE-mining papers / ML benchmarks (e.g., disproportionality/PRR/ROR analyses and medical-device NLP datasets) to check whether batch-replay clones or death-as-malfunction misfilings distorted published safety signals.

---

## Proposed Repository Structure (`maude-verify`)

### New Repository & Core Package
#### [NEW] `pyproject.toml`, `.gitignore`, `.licenses/openfda_database_LICENSE.txt`, `README.md`
- Python 3.11+ managed via `uv` (`duckdb`, `z3-solver`, `pydantic`, `pyarrow`, `scipy`, `numpy`, `polite-http`, `pytest`).
- Gitignores `data/raw/`, `data/parquet/`, `data/db/`, `tmp_*/`, `.venv/`.

#### [NEW] `src/maude_verify/{config.py,schemas.py,harvest.py,docket.py,run_wave1.py}`
- **`harvest.py`**: Checkpointed streaming downloader reading openFDA `download.json`, pulling `device/recall`, `device/enforcement`, `device/510k`, `device/pma`, `device/classification` (small, <500 MB total), then streaming `device/event` shards in resumable batches (`--max-shards 25`, 4-core parallel parse → Zstd Parquet → unlink raw `.zip`).
- **`schemas.py`**: Pydantic models for `Witness` (with mandatory `proof_backing` field), `ManufacturerCluster`, `DocketEntry`, and `Verdict` (generating `schemas/verdict.schema.json`).

#### [NEW] `src/maude_verify/logic/{dates.py,smt_causality.py,fingerprints.py}`
- Exact `DateInterval` parser (`YYYYMMDD` + sentinel classification), Z3 `QF_LIA` solver exporting standalone `witnesses/*.smt2` proofs with minimal unsat cores, and high-entropy narrative/tuple deduplicator.

#### [NEW] `src/maude_verify/invariants/{inv_time.py,inv_count.py,inv_reclass.py,inv_link_510k.py,inv_schema.py,inv_clone.py}`
- DuckDB SQL + vectorized Python/Z3 passes over `data/parquet/device_event/*.parquet` joined with recall/510k/PMA tables.

#### [NEW] `scripts/{verify_witness.py,validate_verdicts.py,build_site_data.py}`
- `verify_witness.py`: Supports `--all-smt` (replays all exported `.smt2` proofs) and `--live` (replays via `openfda_query.py`).
- `validate_verdicts.py`: Enforces `32/32` schema + verifier approval gate.
- `build_site_data.py`: Compiles verified JSONs + `.smt2` texts into `site/data.json`.

#### [NEW] `.github/workflows/ci.yml`, `site/{index.html,styles.css,app.js,data.json}`, `wrangler.jsonc`
- Day-1 CI (`pytest` Python 3.11/3.12, `validate_verdicts.py`, `verify_witness.py --all-smt`, `build_site_data.py` drift check, `node --check`, `wrangler deploy --dry-run`).
- Modern Web Guidance static explorer ready for `npx wrangler deploy`.

---

## Verification Plan

### Automated Tests
1. **Synthetic Planted-Bug & Edge-Case Unit Suite (`tests/`)** — written *before* Wave 1 scan:
   - `test_smt_causality.py`: planted `event < manufacture` `unsat` + `.smt2` replay; sentinel `19000101` does not false-alarm `INV-TIME-DAG`; legitimate pre-510k IDE/clinical-study reports guarded.
   - `test_reclass_and_schema.py`: planted `Death → Malfunction` downgrade across follow-ups; planted `event_type="Malfunction"` with `outcome=["Death"]` caught; legitimate `Initial → Followup` same-`report_number` pair not flagged as clone.
   - `test_clone_and_510k.py`: low-entropy boilerplate narratives rejected; true high-entropy multi-key replay loop caught; loose `openfda.*` product-code join rejected in favor of exact `pma_pmn_number` / recall linkage.
   - Run via: `uv run pytest -v`
2. **Wave 2 Adjudication & Proof Gate**:
   - `uv run python scripts/validate_verdicts.py --require-complete --require-verified`
   - `uv run python scripts/verify_witness.py --all-smt`
3. **Pre-Deploy Optimization & Bugfix Audit (Mandatory before Cloudflare Deploy)**:
   - Audit every Wave 1–3 module (`harvest.py`, DuckDB/Parquet queries, Z3 solvers, `site/` HTML/CSS/JS, and CI) for performance bottlenecks, memory/disk efficiency, edge-case bugs, and Modern Web Guidance compliance before running `npx wrangler deploy`.
4. **CI & Explorer Checks**:
   - `node --check site/app.js && npx -y wrangler deploy --dry-run`
   - Browser verification of deployed Cloudflare Workers site (`0` console errors, collapsed default dossiers, light/dark mode, sortable table, live openFDA API check).

### Manual Verification
- User reviews `REPORT.md`, `walkthrough.md`, and live Cloudflare Workers explorer URL; confirms GitHub Actions CI is green.

---

## Open Questions (Please Confirm Before Execution)

> [!IMPORTANT]
> Please let me know your preferences on these four choices so we can start cleanly:

1. **Repository & Workspace**: Should we create a new public GitHub repo **`sneed-and-feed/maude-verify`** (at `/home/antigravity/maude-verify`) inside this conversation/project, or would you prefer a different repo name (or starting a fresh chat)?
2. **MAUDE Corpus Scope**:
   - **(Recommended)** **Full ~26.8M historical MAUDE corpus** (`1991–2026`, streamed shard-by-shard to ~10–14 GB Zstd Parquet across checkpointed batches, ~30–45 min) + **100%** of `device/recall`, `device/enforcement`, `device/510k`, `device/pma`, and `device/classification`.
   - **Faster option**: Recent high-volume window (`2020–2026`, ~14–16M records, ~15–20 min) + 100% of recall/510k/PMA.
3. **`FDA_API_KEY`**: Bulk `.json.zip` harvesting requires no key, but Wave 2 live verification via `openfda_query.py` can hit the 1,000/day keyless cap. Do you want to register a free `FDA_API_KEY` (instant at https://open.fda.gov/apis/authentication/ — raises limit to 120,000/day), or run Wave 2 cautiously in keyless mode?
4. **Swarm & Deployment**: Same Wave 2 setup as `ct-verify` — 32-case stratified docket, `gemini-helium-xhigh` investigators/red-teamers/literature auditors + fresh `gemini-4-neon-high` verifier, GitHub Actions CI, and Cloudflare Workers deploy (`maude-verify.sneed-and-feed.workers.dev`)?
