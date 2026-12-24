# Wave 1 Stratified Forensic Docket (`maude-verify`)

- **openFDA `last_updated`**: `2026-12-23`
- **Total MAUDE `device/event` records scanned**: `27,115,485`
- **Docket size**: `32` stratified cases
- **License & Terms**: openFDA CC0 1.0 (https://open.fda.gov/license/) — unvalidated public regulatory data.

> [!IMPORTANT]
> Counts across **Tier 1 (`Z3_SMT_UNSAT`)**, **Tier 2 (Deterministic)**, and **Tier 3 (`HEURISTIC_SCREEN`)** are strictly separated and never summed or blended.

## Tier 1 — Formal Z3 `QF_LIA` UNSAT Proofs (`Z3_SMT_UNSAT`)

| Docket | Invariant | Sub-Rule | Proof Backing | Anchor MDR | Product / Mfr | Summary | Proof |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **DK-01** | `INV-COUNT-SMT` | `death_requires_itemized_patient` | `Z3_SMT_UNSAT` | `13757175` | `MOZ` / SEIKAGAKU CORPORATION, TAKAH | Z3 QF_LIA UNSAT (death_requires_itemized_patient): count conservation violation on MDR 13757175 (event_type=Death). | `witnesses/INV-COUNT-SMT_death_requires_itemized_patient_13757175.smt2` |
| **DK-02** | `INV-COUNT-SMT` | `severe_event_requires_device` | `Z3_SMT_UNSAT` | `20735452` | `—` / Unknown | Z3 QF_LIA UNSAT (severe_event_requires_device): count conservation violation on MDR 20735452 (event_type=Death). | `witnesses/INV-COUNT-SMT_severe_event_requires_device_20735452.smt2` |
| **DK-03** | `INV-COUNT-SMT` | `severe_event_requires_event_count` | `Z3_SMT_UNSAT` | `22160677` | `JDJ` / SMITH & NEPHEW, INC. | Z3 QF_LIA UNSAT (severe_event_requires_event_count): count conservation violation on MDR 22160677 (event_type=Injury). | `witnesses/INV-COUNT-SMT_severe_event_requires_event_count_22160677.smt2` |
| **DK-04** | `INV-COUNT-SMT` | `severe_event_requires_event_count` | `Z3_SMT_UNSAT` | `22164399` | `MBH` / SMITH & NEPHEW, INC. | Z3 QF_LIA UNSAT (severe_event_requires_event_count): count conservation violation on MDR 22164399 (event_type=Injury). | `witnesses/INV-COUNT-SMT_severe_event_requires_event_count_22164399.smt2` |
| **DK-05** | `INV-TIME-DAG` | `clearance_after_event` | `Z3_SMT_UNSAT` | `50105506` | `LWQ` / Abbott Medical | Z3 QF_LIA UNSAT (clearance_after_event): causal temporal inversion of 6469 days in MDR 50105506 (event_type=Death). | `witnesses/INV-TIME-DAG_clearance_after_event_50105506.smt2` |
| **DK-06** | `INV-TIME-DAG` | `clearance_after_event` | `Z3_SMT_UNSAT` | `25860520` | `DSQ` / THORATEC CORPORATION | Z3 QF_LIA UNSAT (clearance_after_event): causal temporal inversion of 4617 days in MDR 25860520 (event_type=Death). | `witnesses/INV-TIME-DAG_clearance_after_event_25860520.smt2` |
| **DK-07** | `INV-TIME-DAG` | `manufacture_after_expiration` | `Z3_SMT_UNSAT` | `51312097` | `FPA` / UNOMEDICAL A/S | Z3 QF_LIA UNSAT (manufacture_after_expiration): causal temporal inversion of 10258 days in MDR 51312097 (event_type=Injury). | `witnesses/INV-TIME-DAG_manufacture_after_expiration_51312097.smt2` |
| **DK-08** | `INV-TIME-DAG` | `implant_after_explant` | `Z3_SMT_UNSAT` | `11169209` | `LZO` / SMITH & NEPHEW ORTHOPAEDICS  | Z3 QF_LIA UNSAT (implant_after_explant): causal temporal inversion of 5845 days in MDR 11169209 (event_type=Injury). | `witnesses/INV-TIME-DAG_implant_after_explant_11169209.smt2` |
| **DK-09** | `INV-TIME-DAG` | `clearance_after_event` | `Z3_SMT_UNSAT` | `50524328` | `NPS` / Abbott Medical | Z3 QF_LIA UNSAT (clearance_after_event): causal temporal inversion of 3500 days in MDR 50524328 (event_type=Death). | `witnesses/INV-TIME-DAG_clearance_after_event_50524328.smt2` |
| **DK-10** | `INV-TIME-DAG` | `manufacture_after_event` | `Z3_SMT_UNSAT` | `17869960` | `MCM` / ADVANCED BIONICS, LLC | Z3 QF_LIA UNSAT (manufacture_after_event): causal temporal inversion of 1382 days in MDR 17869960 (event_type=Injury). | `witnesses/INV-TIME-DAG_manufacture_after_event_17869960.smt2` |
| **DK-11** | `INV-TIME-DAG` | `manufacture_after_event` | `Z3_SMT_UNSAT` | `25497284` | `FPA` / UNOMEDICAL DEVICES S.A DE C. | Z3 QF_LIA UNSAT (manufacture_after_event): causal temporal inversion of 604 days in MDR 25497284 (event_type=Death). | `witnesses/INV-TIME-DAG_manufacture_after_event_25497284.smt2` |
| **DK-12** | `INV-TIME-DAG` | `event_after_received` | `Z3_SMT_UNSAT` | `17619014` | `NIQ` / ABBOTT VASCULAR | Z3 QF_LIA UNSAT (event_after_received): causal temporal inversion of 501 days in MDR 17619014 (event_type=Death). | `witnesses/INV-TIME-DAG_event_after_received_17619014.smt2` |

## Tier 2 — Deterministic Checks (`EXACT_ARITHMETIC` / `GRAPH_REACHABILITY`)

| Docket | Invariant | Sub-Rule | Proof Backing | Anchor MDR | Product / Mfr | Summary | Proof |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **DK-13** | `INV-LINK-510K` | `post_termination_severe_cluster` | `GRAPH_REACHABILITY` | `15537108` | `LZG` / TANDEM DIABETES CARE | Post-termination severe cluster on K111210: 77 Death and 26495 Injury MDRs occurred after Class I recall Z-0827-2014 terminated on 20140923, with zero subsequent recall. | — |
| **DK-14** | `INV-LINK-510K` | `post_termination_severe_cluster` | `GRAPH_REACHABILITY` | `16461518` | `DTK` / CORDIS CASHEL | Post-termination severe cluster on K034050: 25 Death and 970 Injury MDRs occurred after Class I recall Z-1887-2013 terminated on 20141027, with zero subsequent recall. | — |
| **DK-15** | `INV-LINK-510K` | `unrecalled_death_cluster` | `GRAPH_REACHABILITY` | `12179515` | `NIQ` / MEDTRONIC IRELAND | Unrecalled Death MDR cluster on P060033 (ENDEAVOR RX): 1528 Death MDRs and 4081 Injury MDRs (19450323..20230302) with 0 matching device/recall entries for P060033. | — |
| **DK-16** | `INV-LINK-510K` | `recalled_predicate_lineage` | `GRAPH_REACHABILITY` | `16524764` | `LZG` / INSULET CORPORATION | Successor 510(k) K192659 (cleared 20191021, INSULET CORPORATION, product_code LZG) follows Class I recalled predecessor K122953 (recall Z-0393-2016, 20150713) and has accumulated 40 Death / 5399 Injury MDRs with no Class I recall. | — |
| **DK-17** | `INV-LINK-510K` | `recall_death_zero_mdr` | `GRAPH_REACHABILITY` | `10520363` | `HAW` / MEDTECH SAS | Class I recall Z-0118-2022 (MEDTECH SAS, K182417, initiated 20210922) cites death/fatality risk in reason_for_recall but has 0 Death MDRs (total_mdrs=212) under exact pma_pmn_number=K182417. | — |
| **DK-18** | `INV-RECLASS` | `death_to_malfunction_downgrade` | `EXACT_ARITHMETIC` | `22456623` | `DSY` / ATRIUM MEDICAL CORPORATION | Cross-version death_to_malfunction_downgrade on report_number 3011175548-2025-000007 (chain_len=10): prior Death (MDR 22347120, 20250627) -> Malfunction (MDR 22456623, 20250709). | — |
| **DK-19** | `INV-RECLASS` | `death_to_malfunction_downgrade` | `EXACT_ARITHMETIC` | `22506150` | `KDQ` / ATRIUM MEDICAL CORPORATION | Cross-version death_to_malfunction_downgrade on report_number 3011175548-2025-000007 (chain_len=10): prior Death (MDR 22347120, 20250627) -> Malfunction (MDR 22506150, 20250715). | — |
| **DK-20** | `INV-RECLASS` | `death_to_injury_downgrade` | `EXACT_ARITHMETIC` | `18979037` | `KNT` / ABBVIE MEDICAL DEVICE CENTRE | Cross-version death_to_injury_downgrade on report_number 3010757606-2024-000017 (chain_len=10): prior Death (MDR 18943335, 20240320) -> Injury (MDR 18979037, 20240326). | — |
| **DK-21** | `INV-SCHEMA` | `death_as_malfunction` | `EXACT_ARITHMETIC` | `50536675` | `OZP` / Medtronic Puerto Rico Operat | Silent death-as-malfunction misfiling on MDR 50536675: event_type='Malfunction' despite patient.sequence_number_outcome containing 'Death' (Death). | — |
| **DK-22** | `INV-SCHEMA` | `death_as_malfunction` | `EXACT_ARITHMETIC` | `50594690` | `NIK` / Medtronic Europe Sarl | Silent death-as-malfunction misfiling on MDR 50594690: event_type='Malfunction' despite patient.sequence_number_outcome containing 'Death' (Death). | — |
| **DK-23** | `INV-SCHEMA` | `death_event_no_death_outcome` | `EXACT_ARITHMETIC` | `51430877` | `PNJ` / Abbott Medical (CRM-Sylmar) | Contradictory Death classification on MDR 51430877: event_type='Death' but itemized patient outcomes (D\|Life Threatening\|R) contain zero 'Death' entries. | — |
| **DK-24** | `INV-SCHEMA` | `date_added_before_received` | `EXACT_ARITHMETIC` | `10988463` | `QKP` / BECTON, DICKINSON & CO. (SPA | CDRH ingestion inversion in MDR 10988463: date_added (20201210) < date_received (20210113). | — |

## Tier 3 — Heuristic Triage Screens (`HEURISTIC_SCREEN`)

| Docket | Invariant | Sub-Rule | Proof Backing | Anchor MDR | Product / Mfr | Summary | Proof |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **DK-25** | `INV-CLONE` | `high_entropy_death_replay` | `HEURISTIC_SCREEN` | `2020255` | `LYJ` / CYBERONICS, INC. | High-entropy clone cluster (16 distinct report_numbers, 16 MDRs, 16 Death / 0 Injury, narrative_len=470) for CYBERONICS, INC. / LEAD MODEL UNKNOWN on event date 20100101. | — |
| **DK-26** | `INV-CLONE` | `high_entropy_death_replay` | `HEURISTIC_SCREEN` | `21101816` | `BZD` / RESPIRONICS, INC. | High-entropy clone cluster (15 distinct report_numbers, 15 MDRs, 15 Death / 0 Injury, narrative_len=771) for RESPIRONICS, INC. / DREAMSTATION CPAP on event date 20231009. | — |
| **DK-27** | `INV-CLONE` | `high_entropy_batch_replay` | `HEURISTIC_SCREEN` | `15483870` | `FRN` / CAREFUSION SD | High-entropy clone cluster (731 distinct report_numbers, 731 MDRs, 0 Death / 0 Injury, narrative_len=520) for CAREFUSION SD / ALARIS SYSTEM on event date 20220916. | — |
| **DK-28** | `INV-CLONE` | `high_entropy_batch_replay` | `HEURISTIC_SCREEN` | `16626995` | `FRN` / CAREFUSION SD | High-entropy clone cluster (632 distinct report_numbers, 632 MDRs, 0 Death / 0 Injury, narrative_len=523) for CAREFUSION SD / ALARIS SYSTEM on event date 20230322. | — |
| **DK-29** | `INV-CLONE` | `high_entropy_batch_replay` | `HEURISTIC_SCREEN` | `22951737` | `KZI` / BECTON DICKINSON GMBH | High-entropy clone cluster (2225 distinct report_numbers, 2225 MDRs, 0 Death / 0 Injury, narrative_len=1760) for BECTON DICKINSON GMBH / PLATE COLUMBIA AG 5% SB 90MM 20 on event date 20240105. | — |
| **DK-30** | `INV-XREF-LIT` | `literature_signal_contamination` | `HEURISTIC_SCREEN` | `10431563` | `QBJ` / DEXCOM, INC. | Downstream literature & ML-benchmark contamination audit target for product_code QBJ (DEXCOM, INC.): 185,074 INV-CLONE:high_entropy_batch_replay hits (0 death-associated) potentially distorting published MAUDE analyses. | — |
| **DK-31** | `INV-XREF-LIT` | `literature_signal_contamination` | `HEURISTIC_SCREEN` | `10739765` | `PZE` / ABBOTT DIABETES CARE INC | Downstream literature & ML-benchmark contamination audit target for product_code PZE (ABBOTT DIABETES CARE INC): 64,289 INV-CLONE:high_entropy_batch_replay hits (0 death-associated) potentially distorting published MAUDE analyses. | — |
| **DK-32** | `INV-XREF-LIT` | `literature_signal_contamination` | `HEURISTIC_SCREEN` | `17815164` | `QLG` / ABBOTT DIABETES CARE INC | Downstream literature & ML-benchmark contamination audit target for product_code QLG (ABBOTT DIABETES CARE INC): 36,479 INV-CLONE:high_entropy_batch_replay hits (0 death-associated) potentially distorting published MAUDE analyses. | — |

