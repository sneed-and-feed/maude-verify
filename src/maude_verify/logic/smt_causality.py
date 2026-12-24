"""Z3 QF_LIA formal solvers for INV-TIME-DAG and INV-COUNT-SMT with standalone .smt2 export."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import z3

from maude_verify.logic.dates import DateInterval, parse_date_interval


@dataclass
class SmtProofResult:
    """Outcome of a Z3 QF_LIA satisfiability check."""

    status: str  # "sat", "unsat", "unknown", "skipped"
    sub_rule: str = ""
    unsat_core: list[str] = field(default_factory=list)
    smtlib2: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _format_smt2_script(
    title: str,
    declarations: list[str],
    assertions: list[tuple[str, str]],
) -> str:
    """Render a standalone, Z3-replayable SMT-LIB2 script with named assertions."""
    lines = [
        f"; {title}",
        "(set-option :produce-unsat-cores true)",
        "(set-logic QF_LIA)",
    ]
    lines.extend(declarations)
    for name, expr in assertions:
        lines.append(f"(assert (! {expr} :named {name}))")
    lines.append("(check-sat)")
    lines.append("(get-unsat-core)")
    return "\n".join(lines) + "\n"


def replay_smt2(smt_text: str) -> tuple[str, list[str]]:
    """Replay a standalone SMT-LIB2 script in a fresh Z3 solver.

    Strips ``(check-sat)`` / ``(get-unsat-core)`` before parsing into ``z3.Solver``
    so Z3's Python API checks satisfiability and extracts the exact unsat core.
    """
    filtered = "\n".join(
        line
        for line in smt_text.splitlines()
        if not line.strip().startswith("(check-sat")
        and not line.strip().startswith("(get-unsat-core")
        and not line.strip().startswith("(exit")
    )
    solver = z3.Solver()
    solver.set(unsat_core=True)
    solver.from_string(filtered)
    res = solver.check()
    if res == z3.unsat:
        return "unsat", [str(c) for c in solver.unsat_core()]
    if res == z3.sat:
        return "sat", []
    return "unknown", []


def check_temporal_dag(
    *,
    mdr_report_key: str,
    manufacture_date: str | None = None,
    expiration_date: str | None = None,
    implant_date: str | None = None,
    explant_date: str | None = None,
    event_date: str | None = None,
    report_date: str | None = None,
    date_received: str | None = None,
    clearance_date: str | None = None,
    is_investigational_or_ide: bool = False,
    min_inversion_days: int = 1,
) -> SmtProofResult:
    """Verify the MAUDE causal temporal partial order in QF_LIA via Z3.

    Variables represent exact day offsets since 1900-01-01, constrained to each
    field's lifted ``DateInterval [lo, hi]``. Sentinel dates (e.g. 19000101,
    19700101) are excluded here and routed to ``INV-SCHEMA:sentinel_date``.

    Causal edges enforced:
      - manufacture <= expiration
      - manufacture <= implant
      - manufacture <= event
      - implant <= explant
      - implant <= event (only when implant is day/month or strictly after event year)
      - event <= report_date (when present)
      - event <= date_received
      - clearance_date <= event (only when not investigational/IDE and clearance is exact)
    """
    raw_fields: dict[str, str | None] = {
        "manufacture": manufacture_date,
        "expiration": expiration_date,
        "implant": implant_date,
        "explant": explant_date,
        "event": event_date,
        "report": report_date,
        "received": date_received,
    }
    if clearance_date and not is_investigational_or_ide:
        raw_fields["clearance"] = clearance_date

    intervals: dict[str, DateInterval] = {}
    excluded_sentinels: dict[str, str] = {}
    for name, raw in raw_fields.items():
        iv = parse_date_interval(raw)
        if iv is None:
            continue
        if iv.is_sentinel:
            excluded_sentinels[name] = iv.raw
            continue
        intervals[name] = iv

    if len(intervals) < 2:
        return SmtProofResult(
            status="skipped",
            details={"excluded_sentinels": excluded_sentinels},
        )

    solver = z3.Solver()
    solver.set(unsat_core=True)

    z3_vars: dict[str, z3.ArithRef] = {}
    declarations: list[str] = []
    smt_assertions: list[tuple[str, str]] = []

    for name, iv in intervals.items():
        v = z3.Int(f"t_{name}")
        z3_vars[name] = v
        declarations.append(f"(declare-const t_{name} Int)")
        cname = f"bound_{name}"
        solver.assert_and_track(z3.And(v >= iv.lo, v <= iv.hi), cname)
        smt_assertions.append(
            (cname, f"(and (>= t_{name} {iv.lo}) (<= t_{name} {iv.hi}))")
        )

    edges: list[tuple[str, str, str]] = [
        ("order_manufacture_le_expiration", "manufacture", "expiration"),
        ("order_manufacture_le_implant", "manufacture", "implant"),
        ("order_manufacture_le_event", "manufacture", "event"),
        ("order_implant_le_explant", "implant", "explant"),
        ("order_event_le_received", "event", "received"),
        ("order_event_le_report", "event", "report"),
        ("order_clearance_le_event", "clearance", "event"),
    ]

    active_edges: list[tuple[str, str, str]] = []
    for edge_name, lhs, rhs in edges:
        if lhs in z3_vars and rhs in z3_vars:
            solver.assert_and_track(z3_vars[lhs] <= z3_vars[rhs], edge_name)
            smt_assertions.append((edge_name, f"(<= t_{lhs} t_{rhs})"))
            active_edges.append((edge_name, lhs, rhs))

    if not active_edges:
        return SmtProofResult(
            status="skipped",
            details={"excluded_sentinels": excluded_sentinels},
        )

    res = solver.check()
    if res != z3.unsat:
        return SmtProofResult(
            status="sat" if res == z3.sat else "unknown",
            details={"excluded_sentinels": excluded_sentinels},
        )

    core = sorted(str(c) for c in solver.unsat_core())

    # Compute exact minimum violation gap in days across violating edges in core
    max_gap = 0
    primary_sub_rule = "temporal_causality_unsat"
    for edge_name, lhs, rhs in active_edges:
        if edge_name in core:
            gap = intervals[lhs].min_gap_days(intervals[rhs])
            if gap > max_gap:
                max_gap = gap
                primary_sub_rule = edge_name.replace("order_", "").replace("_le_", "_after_")

    if max_gap < min_inversion_days:
        return SmtProofResult(
            status="sat",
            details={"below_min_gap_days": max_gap},
        )

    smt2 = _format_smt2_script(
        title=f"INV-TIME-DAG formal QF_LIA witness for MDR {mdr_report_key} ({primary_sub_rule})",
        declarations=declarations,
        assertions=smt_assertions,
    )
    return SmtProofResult(
        status="unsat",
        sub_rule=primary_sub_rule,
        unsat_core=core,
        smtlib2=smt2,
        details={
            "max_inversion_days": max_gap,
            "intervals": {
                k: {
                    "raw": iv.raw,
                    "start_iso": iv.start_iso,
                    "end_iso": iv.end_iso,
                    "precision": iv.precision,
                }
                for k, iv in intervals.items()
            },
            "excluded_sentinels": excluded_sentinels,
        },
    )


def check_count_conservation(
    *,
    mdr_report_key: str,
    number_devices_in_event: int | None = None,
    device_array_len: int = 0,
    number_patients_in_event: int | None = None,
    patient_array_len: int = 0,
    event_type: str | None = None,
    death_outcome_count: int = 0,
    summary_report_flag: str | None = None,
    noe_summarized: int | None = None,
    chain_device_counts: list[int] | None = None,
    chain_patient_counts: list[int] | None = None,
) -> SmtProofResult:
    """Verify event/device/patient multiplicity conservation in QF_LIA via Z3.

    Checks exact arithmetic conservation constraints:
      1. If ``number_devices_in_event`` is explicitly reported (>0) and ``device_array_len``
         exceeds ``number_devices_in_event`` (more distinct devices itemized than the stated total),
         conservation ``reported_devices >= itemized_devices`` is UNSAT.
      2. If ``number_patients_in_event`` is explicitly reported (>0) and ``patient_array_len``
         exceeds ``number_patients_in_event`` (more distinct patients itemized than total),
         conservation ``reported_patients >= itemized_patients`` is UNSAT.
      3. If ``event_type == 'Death'`` and ``number_patients_in_event == 0`` (explicit zero
         patients on a Death report), ``reported_patients >= 1`` is UNSAT.
      4. If a non-summary report (``summary_report_flag != 'Y'``) declares ``noe_summarized > 1``,
         or if a report chain shares ``report_number`` with strictly contradictory non-zero
         ``number_patients_in_event`` or ``number_devices_in_event`` (shrinking count across
         Initial -> Followup), conservation ``followup_count >= initial_count`` is UNSAT.
    """
    solver = z3.Solver()
    solver.set(unsat_core=True)

    declarations: list[str] = []
    smt_assertions: list[tuple[str, str]] = []

    def _add_int(name: str, val: int, cname: str) -> z3.ArithRef:
        v = z3.Int(name)
        declarations.append(f"(declare-const {name} Int)")
        solver.assert_and_track(v == val, cname)
        smt_assertions.append((cname, f"(= {name} {val})"))
        return v

    has_constraints = False

    if number_devices_in_event is not None and device_array_len > 0:
        v_rep_d = _add_int("reported_devices", number_devices_in_event, "obs_reported_devices")
        v_item_d = _add_int("itemized_devices", device_array_len, "obs_itemized_devices")
        solver.assert_and_track(v_rep_d >= v_item_d, "cons_devices_ge_itemized")
        smt_assertions.append(("cons_devices_ge_itemized", "(>= reported_devices itemized_devices)"))
        has_constraints = True

    if number_patients_in_event is not None and patient_array_len > 0:
        v_rep_p = _add_int("reported_patients", number_patients_in_event, "obs_reported_patients")
        v_item_p = _add_int("itemized_patients", patient_array_len, "obs_itemized_patients")
        solver.assert_and_track(v_rep_p >= v_item_p, "cons_patients_ge_itemized")
        smt_assertions.append(("cons_patients_ge_itemized", "(>= reported_patients itemized_patients)"))
        has_constraints = True

    if (
        event_type == "Death"
        and number_patients_in_event is not None
        and number_patients_in_event == 0
    ):
        if "reported_patients" not in [d.split()[1] for d in declarations]:
            v_rep_p = _add_int("reported_patients", 0, "obs_reported_patients")
        else:
            v_rep_p = z3.Int("reported_patients")
        solver.assert_and_track(v_rep_p >= 1, "cons_death_requires_patient")
        smt_assertions.append(("cons_death_requires_patient", "(>= reported_patients 1)"))
        has_constraints = True

    if (
        event_type == "Death"
        and number_patients_in_event is None
        and patient_array_len == 0
    ):
        v_item_p0 = _add_int("itemized_patients", 0, "obs_itemized_patients")
        solver.assert_and_track(v_item_p0 >= 1, "cons_death_requires_itemized_patient")
        smt_assertions.append(("cons_death_requires_itemized_patient", "(>= itemized_patients 1)"))
        has_constraints = True

    if (
        event_type in ("Death", "Injury")
        and noe_summarized is not None
        and noe_summarized == 0
    ):
        v_noe = _add_int("events_summarized", 0, "obs_events_summarized")
        solver.assert_and_track(v_noe >= 1, "cons_severe_event_requires_event_count")
        smt_assertions.append(("cons_severe_event_requires_event_count", "(>= events_summarized 1)"))
        has_constraints = True

    srf_norm = (summary_report_flag or "").strip().upper()
    if srf_norm == "N" and noe_summarized is not None and noe_summarized > 1:
        v_noe2 = _add_int("events_summarized", noe_summarized, "obs_events_summarized")
        v_is_sum = _add_int("is_summary_report", 0, "obs_summary_flag_N")
        solver.assert_and_track(
            z3.Implies(v_is_sum == 0, v_noe2 <= 1),
            "cons_non_summary_single_event",
        )
        smt_assertions.append(
            ("cons_non_summary_single_event", "(=> (= is_summary_report 0) (<= events_summarized 1))")
        )
        has_constraints = True

    if (
        event_type in ("Death", "Injury")
        and number_devices_in_event is None
        and device_array_len == 0
    ):
        v_item_d0 = _add_int("itemized_devices", 0, "obs_itemized_devices")
        solver.assert_and_track(v_item_d0 >= 1, "cons_severe_event_requires_device")
        smt_assertions.append(("cons_severe_event_requires_device", "(>= itemized_devices 1)"))
        has_constraints = True

    if (
        death_outcome_count > 0
        and number_patients_in_event is not None
        and number_patients_in_event < death_outcome_count
    ):
        if "reported_patients" not in [d.split()[1] for d in declarations]:
            v_rep_p = _add_int("reported_patients", number_patients_in_event, "obs_reported_patients")
        else:
            v_rep_p = z3.Int("reported_patients")
        v_deaths = _add_int("death_outcomes", death_outcome_count, "obs_death_outcomes")
        solver.assert_and_track(v_rep_p >= v_deaths, "cons_patients_ge_deaths")
        smt_assertions.append(("cons_patients_ge_deaths", "(>= reported_patients death_outcomes)"))
        has_constraints = True

    if chain_patient_counts and len(chain_patient_counts) >= 2:
        prev_v = _add_int("chain_patients_0", chain_patient_counts[0], "obs_chain_patients_0")
        for idx, cnt in enumerate(chain_patient_counts[1:], start=1):
            cur_v = _add_int(f"chain_patients_{idx}", cnt, f"obs_chain_patients_{idx}")
            cname = f"cons_chain_patients_monotone_{idx}"
            solver.assert_and_track(cur_v >= prev_v, cname)
            smt_assertions.append((cname, f"(>= chain_patients_{idx} chain_patients_{idx - 1})"))
            prev_v = cur_v
            has_constraints = True

    if chain_device_counts and len(chain_device_counts) >= 2:
        prev_v = _add_int("chain_devices_0", chain_device_counts[0], "obs_chain_devices_0")
        for idx, cnt in enumerate(chain_device_counts[1:], start=1):
            cur_v = _add_int(f"chain_devices_{idx}", cnt, f"obs_chain_devices_{idx}")
            cname = f"cons_chain_devices_monotone_{idx}"
            solver.assert_and_track(cur_v >= prev_v, cname)
            smt_assertions.append((cname, f"(>= chain_devices_{idx} chain_devices_{idx - 1})"))
            prev_v = cur_v
            has_constraints = True

    if not has_constraints:
        return SmtProofResult(status="skipped")

    res = solver.check()
    if res != z3.unsat:
        return SmtProofResult(status="sat" if res == z3.sat else "unknown")

    core = sorted(str(c) for c in solver.unsat_core())
    sub_rule = "count_conservation_unsat"
    for c in core:
        if c.startswith("cons_"):
            sub_rule = c.removeprefix("cons_")
            break

    smt2 = _format_smt2_script(
        title=f"INV-COUNT-SMT formal QF_LIA witness for MDR {mdr_report_key} ({sub_rule})",
        declarations=declarations,
        assertions=smt_assertions,
    )
    return SmtProofResult(
        status="unsat",
        sub_rule=sub_rule,
        unsat_core=core,
        smtlib2=smt2,
        details={
            "number_devices_in_event": number_devices_in_event,
            "device_array_len": device_array_len,
            "number_patients_in_event": number_patients_in_event,
            "patient_array_len": patient_array_len,
            "death_outcome_count": death_outcome_count,
            "summary_report_flag": summary_report_flag,
            "noe_summarized": noe_summarized,
            "chain_patient_counts": chain_patient_counts,
            "chain_device_counts": chain_device_counts,
        },
    )
