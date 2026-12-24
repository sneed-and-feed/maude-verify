# `maude-verify` — Formal-Verification Forensic Audit of FDA MAUDE (1991–2026)

> **openFDA Snapshot Pinned**: `openfda_last_updated = 2026-12-23` (`380/380` `device/event` shards = **27,115,485** exact records spanning `1991-12-24` to `2026-11-30`; **342,725** linked records across `device/classification`, `device/510k`, `device/pma`, `device/recall`, and `device/enforcement`).
> **License & Disclaimer**: Data provided by the U.S. Food and Drug Administration via openFDA under [CC0 1.0 Universal](https://open.fda.gov/license/). *Do not rely on openFDA to make decisions regarding medical care. While we make every effort to ensure that data is accurate, you should assume all results are unvalidated.* Every case verdict below was independently cross-checked against live `api.fda.gov` responses, standalone Z3 `QF_LIA` `.smt2` proofs, and authoritative PubMed/PMC/Crossref/arXiv sources.

---

## 1. Executive Summary

We executed a 3-wave formal-verification forensic audit over the entire historical **FDA MAUDE** (`device/event`) corpus (**27,115,485** records: **233,515** Death, **9,756,156** Injury, **16,960,896** Malfunction) cross-linked against **510(k)** (`177,032`), **PMA** (`57,721`), **Recall** (`60,043`), **Enforcement** (`40,821`), and **Classification** (`7,108`) tables.

Rather than mixing formal theorem-proving results with heuristic screens, every invariant and count in this audit is strictly separated into **three non-blended provenance tiers**:

| Provenance Tier | Proof Backing | Invariants | Docket Cases | Standalone `.smt2` Proofs |
| :--- | :--- | :--- | :---: | :---: |
| **Tier 1** | `Z3_SMT_UNSAT` (`QF_LIA`) | `INV-TIME-DAG`, `INV-COUNT-SMT` | 12 (`DK-01`–`DK-12`) | **184 / 184** (`100% UNSAT`) |
| **Tier 2** | `GRAPH_REACHABILITY` / `EXACT_ARITHMETIC` | `INV-LINK-510K`, `INV-RECLASS`, `INV-SCHEMA` | 12 (`DK-13`–`DK-24`) | N/A (deterministic) |
| **Tier 3** | `HEURISTIC_SCREEN` | `INV-CLONE`, `INV-XREF-LIT` | 8 (`DK-25`–`DK-32`) | N/A (heuristic screen) |

### Wave 2 Adversarial Verification Scorecard (**32 / 32 `APPROVED`**, **0 `DISPUTED`**)

Every stratified docket case (`DK-01`..`DK-32`) passed three independent stages: **(1)** investigator live-API + DuckDB drafting, **(2)** adversarial red-teaming to actively falsify or kill weak claims, and **(3)** independent cross-model verification (`verifier-1` & `verifier-2`, zero shared conversation history, fresh openFDA cache, live verification of **38+ unique PMIDs/PMCs/DOIs/arXiv IDs** with **zero fabricated citations**).

| Final Verified Verdict | Count | Share | Docket Cases |
| :--- | :---: | :---: | :--- |
| **`CONFIRMED_CORRUPTION`** | **8** | 25.0% | `DK-01`, `DK-02`, `DK-04`, `DK-07`, `DK-11`, `DK-21`, `DK-25`, `DK-28` |
| **`CONFIRMED_CONTRADICTION`** | **7** | 21.9% | `DK-08`, `DK-10`, `DK-12`, `DK-22`, `DK-23`, `DK-24`, `DK-30` |
| **`LITERATURE_CONTAMINATION`** | **1** | 3.1% | `DK-32` (**3 verified peer-reviewed publications distorted**) |
| **`DOWNGRADED_REGULATORY_EXPLAINED`** | **10** | 31.3% | `DK-03`, `DK-05`, `DK-06`, `DK-09`, `DK-13`, `DK-14`, `DK-15`, `DK-26`, `DK-27`, `DK-29` |
| **`KILLED_ARTIFACT`** | **6** | 18.8% | `DK-16`, `DK-17`, `DK-18`, `DK-19`, `DK-20`, `DK-31` |
| **Total Verified** | **32** | **100%** | **32 / 32 `APPROVED`** (`validate_verdicts.py --require-complete --require-verified`) |

### Seven Headline Discoveries

1. **openFDA / CDRH 22-Character `report_number` Truncation Bug (`DK-18`, `DK-19`, `DK-20`, `DK-04`)**:
   Across all **27,115,485** rows, **zero** records have `LENGTH(report_number) >= 23`. High-volume 10-digit FEI manufacturers issuing >99,999 MDRs/year have the 23rd digit silently truncated (e.g., verbatim narrative `"MDR 3003442380-2026-0126148"` in Unomedical `51134539` truncated to `3003442380-2026-012614`), colliding up to **10 unrelated Initial submissions** onto a single `report_number`. Across the corpus, `10-4-6` 22-char prefixes produce **`802,314` extra colliding rows** (`3,892,861` rows over `3,090,547` distinct keys). Excluding 22-char collisions eliminates **100% (`33/33`)** of apparent `death_to_malfunction` and `death_to_injury` downgrades and **`6,364 / 6,378`** injury downgrades (and fixing lexicographic string sorting eliminates `11/14` of the remainder, leaving only **3** genuine legacy re-filings).
2. **Confirmed Downstream Peer-Reviewed Literature Contamination (`DK-32`, 3 Verified Papers)**:
   CareFusion SD's BD Alaris `FRN` servicing/recall-remediation wave under `21 CFR 803.52(f)(11)(iii)` (**1,346,508** total MDRs, **99.90% Malfunction**, no patient involvement; **862,992** in 2022 = **29.3% of all 2022 MAUDE submissions**, `100.0%` filed with `summary_report_flag='N'`) measurably distorted three verified published studies:
   - **[`PMID:39850626` / `PMC11755539`](https://pubmed.ncbi.nlm.nih.gov/39850626/)** (*Digital Health*, 2025): linked the 2022 peak (`3,135,501` events / `2,945,026` submissions) to the 2018 VMSR summary program without disclosing CareFusion SD's `862,992` non-summary `FRN` reports (`4.46×` larger than Table 3's `193,592` VMSR summary events) or its **+4.98 day** inflation of 2005–2022 Initial-submission Malfunction reporting lag (`86.91 → 91.89` days; paper reports `89` days).
   - **[`PMID:39516116`](https://pubmed.ncbi.nlm.nih.gov/39516116/)** (*Clinical Therapeutics*, 2025): ranked `"infusion pumps (10.1%)"` #1 across 2005–2022 manufacturer reports (exact DuckDB match: `1,484,120 / 14,667,129 = 10.12%`). CareFusion SD drives **75.4%** (`1,119,588`) of those reports; excluding CareFusion SD drops `FRN` **3.76×** from **#1 (`10.12%`) to #8 (`2.69%`)**.
   - **[`DOI:10.31354/globalce.v6i1.157`](https://globalce.org/index.php/GlobalCE/article/view/157)** (*Global Clinical Engineering Journal*, 2023): cited `"more than 2.5 million"` reports in the first 10 months of 2022 (`32.5%` Jan–Oct = `834,709 / 2,569,802`; `32.2%` through Nov 4 = `839,246 / 2,604,968` CareFusion SD `FRN`) as evidence of accelerating adverse-event reporting without disclosing the non-patient servicing wave.
3. **BD GmbH CAPA 11910483 Gateway Replay Burst (`DK-28`, `+1,496%` Inflation)**:
   Between `2025-09-03` and `2025-09-19`, BD GmbH filed **2,499 uncancelled duplicate `Initial submission` MDRs** (`9680577-2025-00387..02910`; `2,225` exact + `274` 1-char variants) re-filing a **single 2024-02-21 Turkish complaint** (`18754451` / `9680577-2024-00003`, contaminated Columbia Agar lot `3312039`). A FOIA `(b)(6)` redaction leak in live MDR `23064950` (`9680577-2025-02107`) reveals the single Turkish hospital (`ANKARA UNIVERSITESI TIP FAKULTESI IBNI SINA HASTANESI`), conclusively refuting distinct-site reporting and inflating BD GmbH's all-time `KZI` corpus by **`+1,496%`** (`93.7%` duplicates).
4. **Straumann Group `noe_summarized = 0` Gateway Regression (`DK-04`)**:
   openFDA blanks `number_devices_in_event` and `number_patients_in_event` across **100%** of the 27.1M corpus. On `noe_summarized`, **Straumann Group accounts for `139,179 / 139,248` (`99.95%`)** of all severe `noe_summarized = 0` records corpus-wide, flipping `1 → 0` on `100.00%` (`99,545 / 99,545`) of non-summary filings after `date_report = 2026-07-23` while appending stale May 2020 COVID-19 storage boilerplate in October 2026.
5. **Acute `2022-03-14..15` openFDA/CDRH `patient[]` Array Drop Outage (`DK-01`)**:
   **`15 / 21` (`71.4%`)** of all corpus `death_requires_itemized_patient` rows — alongside `5,254` Injury/Malfunction rows (**`5,269` dropped `patient[]` arrays** across unrelated manufacturers) — cluster solely on `date_added` `2022-03-14..2022-03-15`, proving an acute ETL ingestion drop rather than voluntary MedWatch omissions (`4,223 / 4,224` voluntary Deaths retain `patient[]`).
6. **Silent Death-as-Malfunction Misfilings & FDA `'D'` Outcome Code Traps (`DK-21`, `DK-22`, `DK-23`, `DK-25`)**:
   **`2,894`** corpus-wide records carry `event_type = 'Malfunction'` while recording a patient death (`Death` or FDA single-letter code `'D'`, often with leading whitespace `' D'` in raw openFDA JSON), exemplified by Boston Scientific `50601445` (`CONFIRMED_CORRUPTION`), which remained `Malfunction` even after a supplemental filing explicitly intended to correct H1 Type of Reportable Event. Conversely, **`3,245`** `Death` events list explicit non-death patient outcomes (`DK-23`, `DK-30`), and Cyberonics injected **+20 phantom Death records** (`DK-25`) from non-fatal neck-pain lead-fracture literature (`PMID:21144802`).
7. **Systematic Batch Temporal Corruptions (`DK-07`, `DK-08`, `DK-10`, `DK-11`, `DK-12`, `DK-24`)**:
   Formal Z3 `QF_LIA` `UNSAT` proofs uncovered: (a) **Abbott Vascular's 12-record PMCF batch overwrite** on `date_report = 2025-10-03` (`DK-12`, `6` Death / `6` Injury), overwriting `date_of_event` to study end dates up to **501 days after `date_received`** (and jumping patient age `47 → 69` in `17618808`); (b) **Unomedical's CAPA date-copy bug** (`DK-11`, `1,000` `mfg > event` MDRs, `655 >= 30d`, `4` Deaths copying `date_report` or `date_manufacturer_received` into `device_date_of_manufacturer` when model/lot are unknown); and (c) impossible expiration (`DK-07`, `10,258d`), explant (`DK-08`, `5,845d`), and CDRH `date_added < date_received` (`DK-24`, `379` `>=30d`) inversions.

---

## 2. Corpus Coverage & Three-Tier Prevalence Tables

> **Strict Anti-Blending Rule**: Counts below are **never summed or blended across tiers**. Tier 1 counts reflect pre-screened records whose witness samples were formally proved `UNSAT` by Z3 `QF_LIA`; Tier 2 counts reflect exact deterministic SQL/graph checks (with Wave 3 post-fix calibration explicitly documented in Section 6); Tier 3 counts reflect heuristic screens requiring human/agentic adjudication.

### 2.1 Corpus Inventory (`openfda_last_updated: 2026-12-23`)

| Dataset | Records | Span / Notes |
| :--- | ---: | :--- |
| `device/event` (MAUDE, 380 Zstd Parquet shards) | **27,115,485** | `1991-12-24`..`2026-11-30` · `26,312,541` distinct `report_number`s · `233,515` Death · `9,756,156` Injury · `16,960,896` Malfunction |
| `device/510k` | **177,032** | Strict raw `k_number` linkage (ignoring loose `openfda.k_number` auto-enrichment) |
| `device/pma` | **57,721** | Original approvals + supplements + `decision_code` (e.g., `APWD`) |
| `device/recall` | **60,043** | `k_numbers`, `pma_numbers`, `product_res_number`, `reason_for_recall` |
| `device/enforcement` | **40,821** | Class I / II / III classification & termination status |
| `device/classification` | **7,108** | Authoritative FDA `product_code` device class & regulation metadata |

### 2.2 Tier 1 — Formal SMT Proofs (`Z3_SMT_UNSAT`, `QF_LIA`, 184 / 184 Replayed `UNSAT`)

| Invariant | Sub-Rule | Total Flagged | Deaths | Injuries | Distinct Mfrs | Exported `.smt2` | Wave 2 Calibration / Verdict Split |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: | :--- |
| `INV-TIME-DAG` | `manufacture_after_event` (`>=30d`) | 24,768 | 118 | 11,475 | 949 | 25 | `DK-10` (`CONTRADICTION`), `DK-11` (`CORRUPTION`) |
| `INV-TIME-DAG` | `event_after_received` (`>=30d`) | 18,692 | 363 | 10,860 | 1,632 | 25 | `DK-12` (`CONTRADICTION` — 12-record Abbott PMCF overwrite) |
| `INV-TIME-DAG` | `implant_after_explant` (year interval) | 879 | 2 | 798 | 265 | 25 | `DK-08` (`CONTRADICTION` — dual year + narrative conflict) |
| `INV-TIME-DAG` | `manufacture_after_expiration` (`>=30d`) | 2,781 | 27 | 1,571 | 337 | 25 | `DK-07` (`CORRUPTION` — `10,258d` impossible 1997 exp) |
| `INV-TIME-DAG` | `clearance_after_event` (`>=180d`) | 23,697 | 1,975 | 11,950 | 940 | 25 | `DK-05`, `DK-06`, `DK-09` (`DOWNGRADED` — Literature cohort-start proxies) |
| `INV-COUNT-SMT` | `severe_event_requires_event_count` (`noe=0`) | 139,248 | 0 | 139,248 | 10 | 20 | `DK-04` (`CORRUPTION` — `99.95%` Straumann; `99,546` `flag='N'`) vs `DK-03` (`DOWNGRADED` — `67` S&N `RWD` migrations) |
| `INV-COUNT-SMT` | `severe_event_requires_device` (`dev[]=0`) | 3,292 | 224 | 3,068 | 92 | 20 | `DK-02` (`CORRUPTION` — orphaned Death, empty `device[]` & `mdr_text[]`) |
| `INV-COUNT-SMT` | `death_requires_itemized_patient` (`pat[]=0`) | 21 | 21 | 0 | 12 | 19 | `DK-01` (`CORRUPTION` — `15/21` on `2022-03-14..15` ETL drop) |
| `INV-COUNT-SMT` | `devices_ge_itemized` / `patients_ge_itemized` / `death_requires_patient` / `non_summary_single_event` / `patients_ge_deaths` / `chain_patients_monotone` | 0 | 0 | 0 | 0 | 0 | **Structural Finding**: openFDA blanks `number_devices_in_event` & `number_patients_in_event` on **100%** of 27.1M rows |

### 2.3 Tier 2 — Deterministic Relational & Schema Checks (`GRAPH_REACHABILITY` / `EXACT_ARITHMETIC`)

| Invariant | Sub-Rule | Proof Backing | Wave 1 Raw Count | Death-Related / Deaths | Injuries | Distinct Mfrs | Wave 2 Calibration / Post-Fix Impact |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| `INV-RECLASS` | `death_to_malfunction_downgrade` | `EXACT_ARITHMETIC` | 33 chains (92 rows) | 33 | — | 3 | **0** survive after excluding 22-char `report_number` truncation (`DK-18`, `DK-19` `KILLED_ARTIFACT`) |
| `INV-RECLASS` | `death_to_injury_downgrade` | `EXACT_ARITHMETIC` | 33 chains (98 rows) | 33 | — | 5 | **0** survive after excluding 22-char truncation (`DK-20` `KILLED_ARTIFACT`) |
| `INV-RECLASS` | `injury_to_malfunction_downgrade` | `EXACT_ARITHMETIC` | 6,378 chains (22,169 rows) | — | 6,378 | 30 | **14** survive `len<22`; fixing string sort (`'25812656' < '689066'`) leaves **3** genuine legacy chains |
| `INV-RECLASS` | `patient_outcome_erasure` | `EXACT_ARITHMETIC` | 0 | 0 | 0 | 0 | **0** independent non-truncated erasures |
| `INV-LINK-510K` | `post_termination_severe_cluster` | `GRAPH_REACHABILITY` | 51 doc clusters | 4,644 | 83,095 | — | `DK-13`/`DK-14` (`DOWNGRADED`), `DK-31` (`KILLED_ARTIFACT` — umbrella PMA `P140031` leak) |
| `INV-LINK-510K` | `recalled_predicate_lineage` | `GRAPH_REACHABILITY` | 36 successor 510(k)s | 312 | 17,182 | — | `DK-16` (`KILLED_ARTIFACT` — `MIN()` row-stitching + Elcam vendor cross-link; fixed in Wave 3) |
| `INV-LINK-510K` | `recall_death_zero_mdr` | `GRAPH_REACHABILITY` | 31 Class I recalls | 0 | 316 | — | `22/31` (`71.0%`) conditional wording false positives (`DK-17` `KILLED_ARTIFACT`; fixed in Wave 3) |
| `INV-LINK-510K` | `unrecalled_death_cluster` (`>=50` Deaths) | `GRAPH_REACHABILITY` | 94 doc clusters | 26,115 | 516,513 | — | `DK-15` (`DOWNGRADED` — `76.1%` clinical/post-approval study deaths on withdrawn `APWD` PMA) |
| `INV-SCHEMA` | `death_as_malfunction` | `EXACT_ARITHMETIC` | **2,894** | 2,894 | — | 641 | `DK-21` (`CORRUPTION`), `DK-22` (`CONTRADICTION`); includes `149` `'D'`-coded rows |
| `INV-SCHEMA` | `death_event_no_death_outcome` | `EXACT_ARITHMETIC` | **3,245** | 3,245 | — | 567 | `DK-23` (`CONTRADICTION`), `DK-30` (`CONTRADICTION`); excludes `9,518` valid `'D'`-coded Deaths |
| `INV-SCHEMA` | `date_added_before_received` (`>=30d`) | `EXACT_ARITHMETIC` | **379** (`811 >=1d`) | 19 | — | 222 | `DK-24` (`CONTRADICTION` — modern 2020/2021 CDRH ingestion overwrite) |
| `INV-SCHEMA` | `sentinel_date` (quarantined) | `EXACT_ARITHMETIC` | **8,523** | 9 | — | 86 | Quarantined from `INV-TIME-DAG` (`19000101`, `19700101`, `99991231`, etc.) |
| `INV-SCHEMA` | `malformed_pma_pmn` | `EXACT_ARITHMETIC` | **858,131** | 20,116 | — | 3,970 | Non-standard/corrupted `pma_pmn_number` entries |
| `INV-SCHEMA` | `future_date` (`>2026-12-23`) | `EXACT_ARITHMETIC` | **0** | 0 | — | 0 | Clean in snapshot |

### 2.4 Tier 3 — Heuristic Screens (`HEURISTIC_SCREEN`)

| Invariant | Sub-Rule | Total Clusters | Total MDRs | Distinct `report_number`s | Deaths | Injuries | Wave 2 Calibration |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `INV-CLONE` | `high_entropy_batch_replay` (`>=5` reports) | 73,603 | 1,067,794 | 1,067,438 | 281 | 22,735 | Mix of genuine gateway replays (`DK-28`: BD GmbH `2,499` dupes) and `21 CFR 803.52(f)(11)(iii)` servicing boilerplate (`DK-27`/`DK-29`: CareFusion SD `427,504` rows = `40.0%` of screen hits) |
| `INV-CLONE` | `high_entropy_death_replay` (`death_count > 0`) | 41 | 303 | — | 281 | — | Mix of genuine death-coding corruption (`DK-25`: Cyberonics `+20` phantom Deaths) and standardized recall-intake templates (`DK-26`: Philips Respironics CPAP) |

---

## 3. Master 32-Case Verified Forensic Docket (`DK-01`..`DK-32`)

All 32 dossiers live in [`verdicts/`](verdicts/) and are **32 / 32 `APPROVED`** by independent cross-model verifiers (`verifier-1` on `DK-01`–`DK-16`; `verifier-2` on `DK-17`–`DK-32`).

| ID | Tier | Invariant / Sub-Rule | Primary Entity / Device (`Key`) | Verdict (`Confidence`) | Key Verified Finding |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `DK-01` | T1 | `INV-COUNT-SMT` / `death_requires_itemized_patient` | Seikagaku / SUPARTZ FX (`13757175`) | **`CONFIRMED_CORRUPTION`** (`high`) | `15/21` (`71.4%`) corpus empty-patient Deaths + `5,254` other rows dropped on `2022-03-14..15` ETL outage |
| `DK-02` | T1 | `INV-COUNT-SMT` / `severe_event_requires_device` | Unattributed Voluntary Death (`20735452`) | **`CONFIRMED_CORRUPTION`** (`high`) | Orphaned Death with empty `device[]` & empty `mdr_text[]`; representative of `3,292` severe (`224` Death) orphans |
| `DK-03` | T1 | `INV-COUNT-SMT` / `severe_event_requires_event_count` | Smith & Nephew / AJRR (`22164399`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | FDA-directed July 2025 void/migration under `RWD2300584` to live MDR `21990428` (`noe=45`) |
| `DK-04` | T1 | `INV-COUNT-SMT` / `severe_event_requires_event_count` | Medentika / Straumann (`25138930`) | **`CONFIRMED_CORRUPTION`** (`high`) | Non-summary `noe=0` (`99.95%` Straumann = `139,179/139,248`), stale 2020 COVID text in 2026, `Injury` vs "no injuries" |
| `DK-05` | T1 | `INV-TIME-DAG` / `clearance_after_event` | Abbott Medical / `P810002` (`50105506`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | `source_type=['Literature']` 1965–2024 pediatric valve cohort proxy date (`1965-04-01`, `6,469d` before PMA) |
| `DK-06` | T1 | `INV-TIME-DAG` / `clearance_after_event` | Thoratec / `P160054` (`25860520`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | Literature cohort-start proxy (`2005-01-01`, `4,617d` before PMA) citing verified `PMID:39977343` |
| `DK-07` | T1 | `INV-TIME-DAG` / `manufacture_after_expiration` | Unomedical / `K210544` (`51312097`) | **`CONFIRMED_CORRUPTION`** (`high`) | `mfg=2025-08-01` vs `exp=1997-07-01` (`10,258d` inverted) on 2021-cleared Inset Guard lot `6015099` |
| `DK-08` | T1 | `INV-TIME-DAG` / `implant_after_explant` | Smith & Nephew / `K122296` (`11169209`) | **`CONFIRMED_CONTRADICTION`** (`high`) | `implant=2018` > `removed=2001` (`5,845d` UNSAT) AND narrative states stem `"LEFT IN PLACE"` |
| `DK-09` | T1 | `INV-TIME-DAG` / `clearance_after_event` | Abbott Medical / `P230007` (`50524328`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | Foreign (Germany) pooled MitraClip+TriClip literature proxy (`2014-09-01`, `3,500d` before US PMA; `PMID:43064649`) |
| `DK-10` | T1 | `INV-TIME-DAG` / `manufacture_after_event` | Advanced Bionics / `P960058` (`17869960`) | **`CONFIRMED_CONTRADICTION`** (`high`) | `mfg=2022-04-21` & `implant=2023` > `event=2018-07-09` & `removed=2018` (`1,382d`), plus explant vs in-situ conflict |
| `DK-11` | T1 | `INV-TIME-DAG` / `manufacture_after_event` | Unomedical Devices (`25497284`) | **`CONFIRMED_CORRUPTION`** (`high`) | CAPA unknown-lot bug copying `date_report`/`date_mfr_received` into `mfg` (`1,000` MDRs, `655 >=30d`, `4` Deaths) |
| `DK-12` | T1 | `INV-TIME-DAG` / `event_after_received` | Abbott Vascular / `P110019` (`17619014`) | **`CONFIRMED_CONTRADICTION`** (`high`) | 12-record PMCF batch overwrite on `date_report=2025-10-03` (`501d` post-receipt; `17618808` age `47→69`) |
| `DK-13` | T2 | `INV-LINK-510K` / `post_termination_severe_cluster` | Tandem t:slim / `K111210` (`15537108`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | Routine all-cause MDRs on huge legacy pump base (`0/77` Death `leak`; `52/26,495` Injury `cartridge+leak`) |
| `DK-14` | T2 | `INV-LINK-510K` / `post_termination_severe_cluster` | Cordis OPTEASE / `K034050` (`16461518`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | `83.4%` (`830/995`) & `80%` Deaths (`20/25`) implanted `<=2014` pre-recall + litigation awareness dates |
| `DK-15` | T2 | `INV-LINK-510K` / `unrecalled_death_cluster` | Medtronic Endeavor / `P060033` (`12179515`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | `76.1%` (`1,163/1,528`) Study Deaths on withdrawn (`APWD`) PMA; had packaging recall `Z-1367-2011` |
| `DK-16` | T2 | `INV-LINK-510K` / `recalled_predicate_lineage` | Insulet Omnipod / `K192659` (`16524764`) | `KILLED_ARTIFACT` (`high`) | `MIN()` row-stitching bug + Elcam vendor cross-link (`K192659` had 3 Class II recalls; successor `K211575` has 2026 Class I) |
| `DK-17` | T2 | `INV-LINK-510K` / `recall_death_zero_mdr` | Medtech SAS / `K182417` (`10520363`) | `KILLED_ARTIFACT` (`high`) | `Z-0118-2022` cites *hypothetical* risk (`"could result in ... death"`), not actual deaths (`22/31` = `71.0%` rule FPs) |
| `DK-18` | T2 | `INV-RECLASS` / `death_to_malfunction_downgrade` | Atrium Medical (`22552173`) | `KILLED_ARTIFACT` (`high`) | 10 unrelated `Initial submission`s colliding on 22-char `3011175548-2025-000007` (exposes `802,314`-row truncation bug) |
| `DK-19` | T2 | `INV-RECLASS` / `death_to_malfunction_downgrade` | Unomedical (`51189182`) | `KILLED_ARTIFACT` (`high`) | 10 unrelated `Initial submission`s on 22-char `3003442380-2026-012614` (`51134539` verbatim `"0126148"` proves truncation) |
| `DK-20` | T2 | `INV-RECLASS` / `death_to_injury_downgrade` | AbbVie DUODOPA (`18989345`) | `KILLED_ARTIFACT` (`high`) | 10 unrelated multi-country `Initial submission`s colliding on 22-char `3010757606-2024-000017` |
| `DK-21` | T2 | `INV-SCHEMA` / `death_as_malfunction` | Boston Scientific / `P010012` (`50601445`) | **`CONFIRMED_CORRUPTION`** (`high`) | True silent Death filed as `Malfunction` (`['Life Threatening', ' D', ' R']`) even after H1 correction follow-up |
| `DK-22` | T2 | `INV-SCHEMA` / `death_as_malfunction` | C.R. Bard Foley / `K910318` (`50616652`) | **`CONFIRMED_CONTRADICTION`** (`medium`) | `Malfunction` + `ae='N'` + ruptured balloon narrative vs `['Other', ' D']` (likely miscoded `'D'` outcome) |
| `DK-23` | T2 | `INV-SCHEMA` / `death_event_no_death_outcome` | Dexcom G7 / `K213919` (`24334205`) | **`CONFIRMED_CONTRADICTION`** (`high`) | `event_type='Death'` + verbatim `"ULTIMATELY PASSED AWAY"`, yet `sequence_number_outcome=['Other', ' H']` |
| `DK-24` | T2 | `INV-SCHEMA` / `date_added_before_received` | BD Veritor EUA (`10988463`) | **`CONFIRMED_CONTRADICTION`** (`high`) | Modern `date_added=2020-12-10` < `date_received=2021-01-13` CDRH post-ingestion overwrite (`379 >=30d` corpus-wide) |
| `DK-25` | T3 | `INV-CLONE` / `high_entropy_death_replay` | Cyberonics / `P970003` (`2262583`) | **`CONFIRMED_CORRUPTION`** (`high`) | 20 non-fatal neck-pain lead-fracture MDRs (`PMID:21144802`) corrupted with `event_type='Death'` (`+1.1%` Cyberonics LYJ deaths) |
| `DK-26` | T3 | `INV-CLONE` / `high_entropy_death_replay` | Philips Respironics / `K131982` (`20987442`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | Distinct patient deaths across 7 states using Class I PE-PUR template (`date_of_event=dmfr=2023-10-09`, `24,187` rows) |
| `DK-27` | T3 | `INV-CLONE` / `high_entropy_batch_replay` | CareFusion SD Alaris (`15483870`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | `731` distinct serviced pump units (`328` doms, `3` UDIs, distinct defects) under `21 CFR 803.52(f)(11)(iii)` |
| `DK-28` | T3 | `INV-CLONE` / `high_entropy_batch_replay` | BD GmbH Columbia Agar (`23045354`) | **`CONFIRMED_CORRUPTION`** (`high`) | **2,499** uncancelled duplicate replays of 1 Turkish complaint (`+1,496%` KZI inflation; `23064950` FOIA leak proves 1 hospital) |
| `DK-29` | T3 | `INV-CLONE` / `high_entropy_batch_replay` | CareFusion SD Alaris (`16684735`) | `DOWNGRADED_REGULATORY_EXPLAINED` (`high`) | `632` distinct serviced pump units (`311` doms, `5` UDIs) under `21 CFR 803.52(f)(11)(iii)` (same template as `DK-27`) |
| `DK-30` | T3 | `INV-XREF-LIT` / `literature_signal_contamination` | Spectranetics Stellarex `ONU` (`12113984`) | **`CONFIRMED_CONTRADICTION`** (`high`) | `394` (`402` incl. variant name) `Death` + `['Other']` registry late-death contradictions (0 confirmed paper contamination) |
| `DK-31` | T3 | `INV-XREF-LIT` / `literature_signal_contamination` | Edwards SAPIEN / `P140031` (`21094270`) | `KILLED_ARTIFACT` (`high`) | Umbrella-PMA join leak across 9 product codes (`0/22,285` match recalled Certitude `9600CT20A-29A`; only 2 blank-PMA MDRs ever) |
| `DK-32` | T3 | `INV-XREF-LIT` / `literature_signal_contamination` | CareFusion SD Alaris `FRN` (`25025313`) | **`LITERATURE_CONTAMINATION`** (`high`) | **3 peer-reviewed studies distorted** by `862,992` non-summary `FRN` servicing reports in 2022 (`29.3%` of all MAUDE) |

---

## 4. Deep-Dive Forensic Findings

### 4.1 Upstream openFDA / CDRH Infrastructure Bugs

1. **Hard 22-Character `report_number` Truncation (`DK-18`, `DK-19`, `DK-20`, `DK-04`)**:
   - **Proof**: Across all `27,115,485` records, `MAX(LENGTH(report_number)) = 22` and `COUNT(*) WHERE LENGTH(report_number) >= 23 = 0`. In `DK-19`, live MDR `51134539` contains the verbatim text `"MDR 3003442380-2026-0126148"` (23 chars), while openFDA's `report_number` field stores `"3003442380-2026-012614"` (22 chars), colliding with 9 unrelated Initial submissions (`...0126140` through `...0126149`).
   - **Scale**: `3,892,861` rows match the `10-4-6` 22-char pattern over only `3,090,547` distinct values — **`802,314` extra colliding rows** across high-volume 10-digit FEI manufacturers (Straumann `731,340` rows / `249,526` prefixes; Unomedical `143,531` colliding rows; Atrium `6,961`; AbbVie `7,719`).
   - **Analytical Impact**: Any downstream join, deduplication, or follow-up chain reconstruction keyed on `report_number` silently merges up to **10 unrelated patients and devices** whenever a 10-digit FEI firm exceeds 99,999 reports/year.
2. **Global Blanking of `number_devices_in_event` & `number_patients_in_event` + Stale `has_death_outcome` on `'D'` Codes**:
   - openFDA leaves `number_devices_in_event` and `number_patients_in_event` blank on **100%** of all 27.1M rows.
   - Raw openFDA `patient[].sequence_number_outcome` carries FDA single-letter codes with leading whitespace (e.g., `['Life Threatening', ' D', ' R']` in `DK-21`). Naive parsers checking only `"Death"` miss **`11,100`** `'D'`-coded rows (`9,518` Death, `1,361` Injury, `149` Malfunction, `4` Other, `1` blank — of which `11,033` lacked `"Death"`), inflating apparent `death_event_no_death_outcome` from **`3,245` to `12,763`** (`3.93×` error) and hiding `149` `death_as_malfunction` cases!
3. **`2022-03-14..15` `patient[]` Array Drop Outage (`DK-01`)**:
   - `5,269` records ingested on `date_added` `2022-03-14..2022-03-15` (including `15/21` = `71.4%` of all corpus `Death` events lacking `patient[]`) suffered an upstream array drop across unrelated manufacturers.

### 4.2 Manufacturer Gateway Corruptions & Replay Inflations

- **BD GmbH CAPA 11910483 Replay Burst (`DK-28`)**: **2,499** uncancelled duplicate Initial submissions (`2,225` exact + `274` 1-char variants) re-filing one 2024-02-21 Turkish Columbia Agar complaint (`18754451`), confirmed single-site via a FOIA `(b)(6)` redaction leak in `23064950`, inflating BD GmbH's all-time `KZI` corpus by **`+1,496%`** (`93.7%` duplicates).
- **Straumann Group `noe_summarized = 0` Regression (`DK-04`)**: **`139,179 / 139,248` (`99.95%`)** of all severe `noe_summarized = 0` rows corpus-wide; **`99,545 / 99,545` (`100.00%`)** of non-summary filings flipped `1 → 0` starting `date_report = 2026-07-23`.
- **Abbott Vascular 12-Record PMCF Overwrite (`DK-12`)**: Batch filing on `date_report = 2025-10-03` overwrote `date_of_event` to study end dates up to **501 days after `date_received`** (`6` Death, `6` Injury), with `17618808` explicitly admitting `"END DATE OF THE STUDY PERIOD"` and altering patient age `47 → 69`.
- **Unomedical CAPA Date-Copy Bug (`DK-11`) & 1997 Expiration (`DK-07`)**: `1,000` `mfg > event` MDRs (`655 >= 30d`, `4` Deaths) copying `date_report` (`202`) or `date_manufacturer_received` (`256`) into `device_date_of_manufacturer` when product/lot are unknown.
- **Cyberonics Literature Death Corruption (`DK-25`)**: `20` non-fatal neck-pain/efficacy lead-fracture MDRs extracted from Elliott et al. 2011 (`PMID:21144802`) corrupted with `event_type = 'Death'` (`+1.1%` of Cyberonics' `1,805` all-time `LYJ` Deaths).

### 4.3 Verified Downstream Literature Contamination (`DK-32`)

CareFusion SD's BD Alaris (`FRN`) `21 CFR 803.52(f)(11)(iii)` servicing/recall-remediation filings represent distinct serviced hardware units (`DK-27`, `DK-29` — **not** HTTP gateway replays), **yet** because **100.0% (`862,992 / 862,992` in 2022)** were submitted as individual non-summary reports (`summary_report_flag = 'N'`, `99.98%` Malfunction, zero patient involvement), they massively distorted three verified peer-reviewed MAUDE analyses:

| Verified Publication | Affected Claim | Exact DuckDB Counterfactual | Severity |
| :--- | :--- | :--- | :---: |
| **[`PMID:39850626` / `PMC11755539`](https://pubmed.ncbi.nlm.nih.gov/39850626/)** (*Digital Health*, 2025) | Linked 2022 MAUDE peak (`3,135,501` events / `2,945,026` submissions) to 2018 VMSR summary reporting and reported `89`-day manufacturer Malfunction lag | CareFusion SD filed `862,992` **non-summary** (`flag='N'`) `FRN` reports in 2022 (`29.3%` of all submissions; **`4.46×`** larger than Table 3's `193,592` VMSR events, reproduced to within 1 report: `3,238 / 193,594`). Excluding CareFusion SD drops 2005–2022 Initial-submission Malfunction mean lag by **`-4.98d`** (`91.89 → 86.91d`; `-5.88d` across all `is_initial=TRUE`: `69.08 → 63.20d`). | **High** |
| **[`PMID:39516116`](https://pubmed.ncbi.nlm.nih.gov/39516116/)** (*Clinical Therapeutics*, 2025) | Ranked `"infusion pumps (10.1%)"` #1 across 2005–2022 manufacturer reports (exact DuckDB match: `1,484,120 / 14,667,129 = 10.12%`) | CareFusion SD's 2020–2022 servicing wave accounts for **`75.4%`** (`1,119,588`) of all 2005–2022 manufacturer `FRN` reports. Excluding CareFusion SD drops `FRN` **`3.76×`** from **#1 (`10.12%`) to #8 (`2.69%`)**. | **High** |
| **[`DOI:10.31354/globalce.v6i1.157`](https://globalce.org/index.php/GlobalCE/article/view/157)** (*GlobalCE*, 2023) | Cited `"more than 2.5 million"` reports in the first 10 months of 2022 as evidence of accelerating adverse-event reporting | CareFusion SD `FRN` servicing reports account for **`32.5%`** (`834,709 / 2,569,802`) in Jan–Oct 2022 and **`32.2%`** (`839,246 / 2,604,968`) through the Nov 4 cutoff. | **Medium** |

*(Negative Controls Audited & Confirmed Clean: `DK-25` VNS literature [`PMID:38875724`, `PMID:37341672`], `DK-26` Philips CPAP papers [6 PMIDs incl. `PMC9790747`], `DK-30` paclitaxel DCB papers [7 PMIDs], `DK-31` TAVR papers [4 PMIDs], `PMID:40105162`, and `arXiv:2406.05307v1` DeviceBERT — **zero** false contamination accusations.)*

---

## 5. Wave 3 Detector Hardening & Regression Tests

Every detector artifact surfaced by Wave 2 (`KILLED_ARTIFACT` & red-team findings) has been fixed in `src/maude_verify/` and locked in by [`tests/test_wave2_regressions.py`](tests/test_wave2_regressions.py) (**23 / 23 `pytest` passing**):

| Wave 2 Finding | Module Fixed | Hardening Applied |
| :--- | :--- | :--- |
| `DK-18`–`DK-20` (22-char `report_number` truncation, `FIRST_VALUE` bug, string sort `'25812656' < '689066'`) | [`inv_reclass.py`](src/maude_verify/invariants/inv_reclass.py) | Added `is_truncated_report_number()` exclusion for `10-4-6` 22-char prefixes; switched tie-breaking to numeric `TRY_CAST(mdr_report_key AS BIGINT)`; replaced `FIRST_VALUE` with `MAX(STRUCT_PACK(...))` anchoring on actual prior-max-severity row; normalized outcome tokens via `lambda x: UPPER(TRIM(x))`. |
| `DK-16`, `DK-17`, `DK-31` (`MIN()`/`ANY_VALUE()` row stitching, vendor cross-links, conditional death wording, umbrella PMA leak) | [`inv_link_510k.py`](src/maude_verify/invariants/inv_link_510k.py) | Replaced `MIN()`/`ANY_VALUE()` with single-row `ROW_NUMBER()` in Sub-rules A & B; added `firms_match()` vendor filter; added `_RE_DEATH_CONDITIONAL` / `_RE_DEATH_AFFIRMATIVE` guard in `recall_cites_death()`; added `event_matches_recall_scope()` & recall `product_code` alignment for umbrella PMAs. |
| `DK-21`–`DK-23`, `DK-30` (untrimmed `' D'` whitespace token) | [`inv_schema.py`](src/maude_verify/invariants/inv_schema.py) | Normalized `string_split` tokens via `list_transform(..., lambda x: UPPER(TRIM(x)))` for both `'D'` and `'DEATH'`. |
| `DK-25`, `DK-27`, `DK-29` (`803.52(f)(11)(iii)` servicing boilerplate, unit fields, `UNK` brand split, list alignment) | [`fingerprints.py`](src/maude_verify/logic/fingerprints.py), [`inv_clone.py`](src/maude_verify/invariants/inv_clone.py) | Added `21 CFR 803.52(f)(11)(iii)` boilerplate rejection, `'UNK'→'UNKNOWN'` brand normalization, optional `device_date_of_manufacturer`/`udi_di`/`product_problems` fingerprint components, and aligned `sample_keys`/`sample_reports` ordering. |
| `DK-03`, `DK-04`, `DK-05`, `DK-06`, `DK-09` (Literature proxies & `summary_report_flag` stratification) | [`inv_time.py`](src/maude_verify/invariants/inv_time.py), [`inv_count.py`](src/maude_verify/invariants/inv_count.py) | Added `is_literature_cohort_proxy()` guard in `evaluate_event_temporal_smt()` and `summary_flag_n` / `summary_flag_y` stratification in `scan_inv_count_smt()`. |

---

## 6. Reproducibility & Verification Commands

```bash
# 1. Run full unit + Wave 2/3 regression test suite (23/23 passing)
uv run pytest -v

# 2. Validate all 32 verdicts against schemas/verdict.schema.json (32/32 APPROVED)
uv run python scripts/validate_verdicts.py --require-complete --require-verified

# 3. Independently replay all 184 standalone Z3 QF_LIA .smt2 proofs (-> UNSAT)
uv run python scripts/verify_witness.py --docket data/docket.json --limit 32
uv run python scripts/verify_witness.py --all-smt

# 4. Rebuild static explorer data bundle and verify zero drift
uv run python scripts/build_site_data.py
```
