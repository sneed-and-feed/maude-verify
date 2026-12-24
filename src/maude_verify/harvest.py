"""Checkpointed streaming openFDA bulk harvester -> lean Zstd Parquet."""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import orjson
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from maude_verify.config import (
    DATA_DIR,
    MANIFEST_PATH,
    OPENFDA_DOWNLOAD_MANIFEST_URL,
    PARQUET_DIR,
    RAW_DIR,
    REFERENCE_ENDPOINTS,
)
from maude_verify.logic.fingerprints import (
    compute_clone_fingerprint,
    normalize_narrative,
)

INJURY_OUTCOME_KEYWORDS = frozenset(
    {
        "life threatening",
        "hospitalization",
        "disability",
        "required intervention",
        "congenital anomaly",
    }
)

EVENT_ARROW_SCHEMA = pa.schema(
    [
        ("shard_id", pa.int16()),
        ("mdr_report_key", pa.string()),
        ("report_number", pa.string()),
        ("event_key", pa.string()),
        ("event_type", pa.string()),
        ("type_of_report", pa.string()),
        ("is_initial", pa.bool_()),
        ("is_followup", pa.bool_()),
        ("report_source_code", pa.string()),
        ("summary_report_flag", pa.string()),
        ("noe_summarized", pa.int32()),
        ("exemption_number", pa.string()),
        ("pma_pmn_number", pa.string()),
        ("removal_correction_number", pa.string()),
        ("date_of_event", pa.string()),
        ("date_received", pa.string()),
        ("date_report", pa.string()),
        ("report_date", pa.string()),
        ("date_added", pa.string()),
        ("date_changed", pa.string()),
        ("date_facility_aware", pa.string()),
        ("date_manufacturer_received", pa.string()),
        ("device_date_of_manufacturer", pa.string()),
        ("expiration_date_of_device", pa.string()),
        ("implant_date_year", pa.string()),
        ("date_removed_year", pa.string()),
        ("number_devices_in_event", pa.int32()),
        ("device_array_len", pa.int32()),
        ("number_patients_in_event", pa.int32()),
        ("patient_array_len", pa.int32()),
        ("patient_outcomes_joined", pa.string()),
        ("has_death_outcome", pa.bool_()),
        ("death_outcome_count", pa.int32()),
        ("has_injury_outcome", pa.bool_()),
        ("product_code", pa.string()),
        ("brand_name", pa.string()),
        ("generic_name", pa.string()),
        ("manufacturer_d_name", pa.string()),
        ("model_number", pa.string()),
        ("lot_number", pa.string()),
        ("catalog_number", pa.string()),
        ("udi_di", pa.string()),
        ("implant_flag", pa.string()),
        ("device_operator", pa.string()),
        ("narrative_len", pa.int32()),
        ("narr_hash", pa.string()),
        ("clone_key", pa.string()),
    ]
)


def _s(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        return "|".join(str(x).strip() for x in val if x is not None and str(x).strip())
    return str(val).strip()


def _parse_int(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, int):
        return val
    s = str(val).strip()
    if not s:
        return None
    if s.isdigit():
        try:
            v = int(s)
            return v if -2147483648 <= v <= 2147483647 else None
        except ValueError:
            return None
    return None


def _download_file(
    url: str,
    dest: Path,
    *,
    session: requests.Session | None = None,
    max_retries: int = 8,
    max_retry_after: int = 60,
) -> tuple[int, bool]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    client = session or requests
    last_err: Exception | None = None
    hit_429 = False
    for attempt in range(1, max_retries + 1):
        try:
            with client.get(url, stream=True, timeout=(20, 240)) as resp:
                if resp.status_code == 429:
                    hit_429 = True
                    ra_hdr = resp.headers.get("Retry-After", "")
                    ra = int(ra_hdr) if ra_hdr.isdigit() else min(30 * attempt, 120)
                    if ra > max_retry_after:
                        raise RuntimeError(
                            f"HTTP 429 Retry-After={ra}s exceeds cap ({max_retry_after}s) for {url}"
                        )
                    wait_sec = ra + 15
                    print(
                        f"  [rate-limit] 429 on {dest.name} (Retry-After={ra}s), sleeping {wait_sec}s (attempt {attempt}/{max_retries})...",
                        flush=True,
                    )
                    time.sleep(wait_sec)
                    continue
                resp.raise_for_status()
                total = 0
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                            total += len(chunk)
                os.replace(tmp, dest)
                return total, hit_429
        except Exception as exc:
            last_err = exc
            if "Retry-After=" in str(exc):
                raise
            time.sleep(min(2**attempt, 20))
    raise RuntimeError(f"Failed downloading {url} after {max_retries} attempts: {last_err}")


def _read_zip_json(zip_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path, "r") as zf:
        json_names = [n for n in zf.namelist() if n.endswith(".json")]
        if not json_names:
            raise ValueError(f"No .json member found in {zip_path}")
        with zf.open(json_names[0], "r") as member:
            raw_bytes = member.read()
    return orjson.loads(raw_bytes)


def _extract_event_rows(shard_id: int, results: list[dict[str, Any]]) -> pa.Table:
    cols: dict[str, list[Any]] = {f.name: [] for f in EVENT_ARROW_SCHEMA}

    for rec in results:
        cols["shard_id"].append(shard_id)
        cols["mdr_report_key"].append(_s(rec.get("mdr_report_key")))
        cols["report_number"].append(_s(rec.get("report_number")))
        cols["event_key"].append(_s(rec.get("event_key")))
        cols["event_type"].append(_s(rec.get("event_type")))

        tor_raw = rec.get("type_of_report") or []
        if isinstance(tor_raw, str):
            tor_list = [tor_raw.strip()] if tor_raw.strip() else []
        else:
            tor_list = [str(x).strip() for x in tor_raw if x and str(x).strip()]
        tor_low = {x.lower() for x in tor_list}
        cols["type_of_report"].append("|".join(tor_list))
        cols["is_initial"].append(any("initial" in x for x in tor_low))
        cols["is_followup"].append(any("follow" in x or "supplement" in x for x in tor_low))

        cols["report_source_code"].append(_s(rec.get("report_source_code")))
        srf = _s(rec.get("summary_report_flag"))
        cols["summary_report_flag"].append(srf)
        noe = _parse_int(rec.get("noe_summarized"))
        cols["noe_summarized"].append(noe)
        cols["exemption_number"].append(_s(rec.get("exemption_number")))
        cols["pma_pmn_number"].append(_s(rec.get("pma_pmn_number")))
        cols["removal_correction_number"].append(_s(rec.get("removal_correction_number")))

        doe = _s(rec.get("date_of_event"))
        cols["date_of_event"].append(doe)
        cols["date_received"].append(_s(rec.get("date_received")))
        cols["date_report"].append(_s(rec.get("date_report")))
        cols["report_date"].append(_s(rec.get("report_date")))
        cols["date_added"].append(_s(rec.get("date_added")))
        cols["date_changed"].append(_s(rec.get("date_changed")))
        cols["date_facility_aware"].append(_s(rec.get("date_facility_aware")))
        cols["date_manufacturer_received"].append(_s(rec.get("date_manufacturer_received")))
        cols["device_date_of_manufacturer"].append(
            _s(rec.get("device_date_of_manufacturer") or rec.get("date_of_manufacture"))
        )

        # Device array (strictly raw fields, never openfda.*)
        devs = rec.get("device") or []
        if not isinstance(devs, list):
            devs = []
        d0 = devs[0] if devs and isinstance(devs[0], dict) else {}

        exp_dt = ""
        imp_yr = ""
        rem_yr = ""
        for dv in devs:
            if not isinstance(dv, dict):
                continue
            if not exp_dt and dv.get("expiration_date_of_device"):
                exp_dt = _s(dv.get("expiration_date_of_device"))
            if not imp_yr and dv.get("implant_date_year"):
                imp_yr = _s(dv.get("implant_date_year"))
            if not rem_yr and dv.get("date_removed_year"):
                rem_yr = _s(dv.get("date_removed_year"))

        cols["expiration_date_of_device"].append(exp_dt)
        cols["implant_date_year"].append(imp_yr)
        cols["date_removed_year"].append(rem_yr)

        cols["number_devices_in_event"].append(_parse_int(rec.get("number_devices_in_event")))
        cols["device_array_len"].append(len(devs))

        # Patient array & outcomes
        pats = rec.get("patient") or []
        if not isinstance(pats, list):
            pats = []
        cols["number_patients_in_event"].append(_parse_int(rec.get("number_patients_in_event")))
        cols["patient_array_len"].append(len(pats))

        all_outcomes: set[str] = set()
        death_pat_cnt = 0
        has_inj = False
        for pt in pats:
            if not isinstance(pt, dict):
                continue
            outs = pt.get("sequence_number_outcome") or []
            if isinstance(outs, str):
                outs = [outs]
            pat_has_death = False
            for o in outs:
                os_clean = _s(o)
                if not os_clean:
                    continue
                all_outcomes.add(os_clean)
                ol = os_clean.lower()
                if ol in ("death", "d"):
                    pat_has_death = True
                elif ol in ("l", "h", "ds", "ca", "r") or any(k in ol for k in INJURY_OUTCOME_KEYWORDS):
                    has_inj = True
            if pat_has_death:
                death_pat_cnt += 1

        cols["patient_outcomes_joined"].append("|".join(sorted(all_outcomes)))
        cols["has_death_outcome"].append(death_pat_cnt > 0)
        cols["death_outcome_count"].append(death_pat_cnt)
        cols["has_injury_outcome"].append(has_inj)

        pc = _s(d0.get("device_report_product_code")).rstrip("-").upper()
        bn = _s(d0.get("brand_name"))
        gn = _s(d0.get("generic_name"))
        mfr = (
            _s(d0.get("manufacturer_d_name"))
            or _s(rec.get("manufacturer_name"))
            or _s(rec.get("manufacturer_g1_name"))
        )
        model_no = _s(d0.get("model_number"))
        lot_no = _s(d0.get("lot_number"))

        cols["product_code"].append(pc)
        cols["brand_name"].append(bn)
        cols["generic_name"].append(gn)
        cols["manufacturer_d_name"].append(mfr)
        cols["model_number"].append(model_no)
        cols["lot_number"].append(lot_no)
        cols["catalog_number"].append(_s(d0.get("catalog_number")))
        cols["udi_di"].append(_s(d0.get("udi_di")))
        cols["implant_flag"].append(_s(d0.get("implant_flag")))
        cols["device_operator"].append(_s(d0.get("device_operator")))

        # Narrative fingerprinting (high-entropy guard, excludes ASR/VMSR)
        texts = rec.get("mdr_text") or []
        if isinstance(texts, list) and texts:
            parts = []
            for t in texts:
                if isinstance(t, dict) and t.get("text"):
                    parts.append((_s(t.get("text_type_code")), _s(t.get("text"))))
            parts.sort(key=lambda x: x[0])
            full_text = " ".join(p[1] for p in parts if p[1])
        else:
            full_text = ""

        nlen = len(full_text)
        cols["narrative_len"].append(nlen)
        if nlen >= 180 and mfr and doe:
            nh, ck = compute_clone_fingerprint(
                manufacturer_name=mfr,
                brand_name=bn,
                date_of_event=doe,
                lot_or_model=lot_no or model_no,
                narrative=full_text,
                summary_report_flag=srf,
                noe_summarized=noe,
            )
            cols["narr_hash"].append(nh or "")
            cols["clone_key"].append(ck or "")
        else:
            cols["narr_hash"].append("")
            cols["clone_key"].append("")

    return pa.Table.from_pydict(cols, schema=EVENT_ARROW_SCHEMA)


def _convert_zip_to_parquet(
    shard_id: int,
    url: str,
    zip_path_str: str,
    zip_bytes: int,
    out_dir_str: str,
) -> dict[str, Any]:
    """CPU-bound worker: parse already-downloaded .json.zip -> Zstd Parquet -> unlink .zip."""
    t0 = time.monotonic()
    zip_path = Path(zip_path_str)
    out_dir = Path(out_dir_str)
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = out_dir / f"shard_{shard_id:04d}.parquet"
    tmp_parquet = out_dir / f"shard_{shard_id:04d}.parquet.tmp"

    try:
        payload = _read_zip_json(zip_path)
        results = payload.get("results") or []
        row_count = len(results)
        table = _extract_event_rows(shard_id, results)
        del results
        del payload
        pq.write_table(
            table,
            tmp_parquet,
            compression="zstd",
            compression_level=3,
            row_group_size=100_000,
        )
        del table
        os.replace(tmp_parquet, parquet_path)
        pq_bytes = parquet_path.stat().st_size
    finally:
        if zip_path.exists():
            zip_path.unlink()
        if tmp_parquet.exists():
            tmp_parquet.unlink()
        gc.collect()

    elapsed = round(time.monotonic() - t0, 2)
    return {
        "shard_id": shard_id,
        "url": url,
        "records": row_count,
        "zip_bytes": zip_bytes,
        "parquet_bytes": pq_bytes,
        "parquet_file": f"data/parquet/device_event/shard_{shard_id:04d}.parquet",
        "elapsed_sec": elapsed,
        "completed_utc": datetime.now(timezone.utc).isoformat(),
    }


def _project_reference_table(endpoint: str, results: list[dict[str, Any]]) -> pa.Table:
    if endpoint == "classification":
        fields = [
            "product_code",
            "device_class",
            "device_name",
            "implant_flag",
            "life_sustain_support_flag",
            "summary_malfunction_reporting",
            "medical_specialty",
            "medical_specialty_description",
            "regulation_number",
            "review_panel",
            "submission_type_id",
        ]
        cols = {k: [_s(r.get(k)) for r in results] for k in fields}
        return pa.Table.from_pydict(cols)

    if endpoint == "510k":
        fields = [
            "k_number",
            "product_code",
            "applicant",
            "device_name",
            "date_received",
            "decision_date",
            "decision_code",
            "decision_description",
            "clearance_type",
            "advisory_committee",
            "advisory_committee_description",
            "statement_or_summary",
            "third_party_flag",
        ]
        cols = {k: [_s(r.get(k)) for r in results] for k in fields}
        return pa.Table.from_pydict(cols)

    if endpoint == "pma":
        fields = [
            "pma_number",
            "supplement_number",
            "product_code",
            "applicant",
            "trade_name",
            "generic_name",
            "date_received",
            "decision_date",
            "decision_code",
            "supplement_type",
            "supplement_reason",
            "ao_statement",
            "advisory_committee_description",
        ]
        cols = {k: [_s(r.get(k)) for r in results] for k in fields}
        return pa.Table.from_pydict(cols)

    if endpoint == "recall":
        str_fields = [
            "cfres_id",
            "product_res_number",
            "res_event_number",
            "product_code",
            "recalling_firm",
            "recall_status",
            "event_date_initiated",
            "event_date_posted",
            "event_date_terminated",
            "root_cause_description",
            "reason_for_recall",
            "product_description",
            "product_quantity",
            "action",
        ]
        cols: dict[str, Any] = {k: [_s(r.get(k)) for r in results] for k in str_fields}
        cols["k_numbers"] = [
            [str(x).strip() for x in (r.get("k_numbers") or []) if x and str(x).strip()]
            for r in results
        ]
        cols["pma_numbers"] = [
            [str(x).strip() for x in (r.get("pma_numbers") or []) if x and str(x).strip()]
            for r in results
        ]
        schema = pa.schema(
            [(k, pa.string()) for k in str_fields]
            + [
                ("k_numbers", pa.list_(pa.string())),
                ("pma_numbers", pa.list_(pa.string())),
            ]
        )
        return pa.Table.from_pydict(cols, schema=schema)

    if endpoint == "enforcement":
        fields = [
            "recall_number",
            "event_id",
            "classification",
            "status",
            "recalling_firm",
            "recall_initiation_date",
            "center_classification_date",
            "report_date",
            "termination_date",
            "reason_for_recall",
            "product_description",
            "product_quantity",
            "code_info",
            "voluntary_mandated",
        ]
        cols = {k: [_s(r.get(k)) for r in results] for k in fields}
        return pa.Table.from_pydict(cols)

    raise ValueError(f"Unsupported reference endpoint: {endpoint}")


def load_or_init_manifest(refresh_remote: bool = False) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if MANIFEST_PATH.exists() and not refresh_remote:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    resp = requests.get(OPENFDA_DOWNLOAD_MANIFEST_URL, timeout=60)
    resp.raise_for_status()
    remote = resp.json()
    meta = remote.get("meta", {})
    dev = remote["results"]["device"]

    existing: dict[str, Any] = {}
    if MANIFEST_PATH.exists():
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    manifest: dict[str, Any] = {
        "source": "openFDA Bulk Download API (https://api.fda.gov/download.json)",
        "openfda_last_updated": meta.get("last_updated", ""),
        "openfda_license": meta.get("license", "https://open.fda.gov/license/"),
        "openfda_disclaimer": meta.get("disclaimer", ""),
        "transformations": [
            "Streamed each openFDA bulk .json.zip shard directly to lean typed Zstd-compressed Parquet (level 3) and immediately deleted raw .json.zip archives.",
            "Extracted strict raw device[0] and top-level fields without joining loose openfda.* auto-enrichment arrays.",
            "Precomputed high-entropy normalized narrative hashes (len >= 180, unique tokens >= 22, Shannon entropy >= 3.6) excluding ASR/VMSR summary reports.",
        ],
        "manifest_fetched_utc": datetime.now(timezone.utc).isoformat(),
        "reference_endpoints": existing.get("reference_endpoints", {}),
        "device_event": {
            "total_partitions": len(dev["event"]["partitions"]),
            "expected_total_records": int(dev["event"]["total_records"]),
            "partitions": dev["event"]["partitions"],
            "completed_shards": existing.get("device_event", {}).get("completed_shards", {}),
        },
        "remote_reference_partitions": {
            ep: dev[ep] for ep in REFERENCE_ENDPOINTS if ep in dev
        },
    }
    _save_manifest(manifest)
    return manifest


def _save_manifest(manifest: dict[str, Any]) -> None:
    tmp = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, MANIFEST_PATH)


def harvest_references(manifest: dict[str, Any], force: bool = False) -> None:
    ref_dir = PARQUET_DIR / "ref"
    ref_dir.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()

    for ep in REFERENCE_ENDPOINTS:
        out_path = ref_dir / f"{ep}.parquet"
        if not force and out_path.exists() and ep in manifest["reference_endpoints"]:
            print(f"[ref] {ep}: already harvested ({manifest['reference_endpoints'][ep]['records']} records)")
            continue

        ep_info = manifest["remote_reference_partitions"][ep]
        all_results: list[dict[str, Any]] = []
        t0 = time.monotonic()
        for idx, part in enumerate(ep_info["partitions"]):
            zip_path = RAW_DIR / f"ref_{ep}_{idx:03d}.json.zip"
            try:
                _download_file(part["file"], zip_path, session=session)
                payload = _read_zip_json(zip_path)
                all_results.extend(payload.get("results") or [])
            finally:
                if zip_path.exists():
                    zip_path.unlink()

        table = _project_reference_table(ep, all_results)
        tmp_pq = out_path.with_suffix(".parquet.tmp")
        pq.write_table(table, tmp_pq, compression="zstd", compression_level=3)
        os.replace(tmp_pq, out_path)
        elapsed = round(time.monotonic() - t0, 2)
        manifest["reference_endpoints"][ep] = {
            "records": len(all_results),
            "expected_records": int(ep_info.get("total_records", len(all_results))),
            "parquet_file": f"data/parquet/ref/{ep}.parquet",
            "parquet_bytes": out_path.stat().st_size,
            "elapsed_sec": elapsed,
            "completed_utc": datetime.now(timezone.utc).isoformat(),
        }
        _save_manifest(manifest)
        print(
            f"[ref] {ep}: {len(all_results):,} records -> {out_path.stat().st_size / 1e6:.2f} MB ({elapsed}s)",
            flush=True,
        )
        del all_results
        del table
        gc.collect()


def harvest_event_shards(
    manifest: dict[str, Any],
    *,
    max_shards: int = 30,
    workers: int = 3,
    min_interval: float = 23.0,
    auto_wait_429: bool = False,
    largest_first: bool = False,
) -> dict[str, Any]:
    """Polite single-stream HTTP downloader feeding parallel CPU JSON->Parquet workers."""
    out_dir = PARQUET_DIR / "device_event"
    out_dir.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    partitions = manifest["device_event"]["partitions"]
    completed: dict[str, Any] = manifest["device_event"]["completed_shards"]

    pending: list[tuple[int, str, int]] = []
    for idx, part in enumerate(partitions):
        key = str(idx)
        pq_path = out_dir / f"shard_{idx:04d}.parquet"
        if key in completed and pq_path.exists():
            continue
        pending.append((idx, part["file"], int(part.get("records", 0))))

    if not pending:
        print("[event] All shards already harvested!", flush=True)
        return _manifest_summary(manifest)

    if largest_first:
        pending.sort(key=lambda x: (-x[2], x[0]))

    batch = pending[:max_shards] if max_shards > 0 else pending
    max_ra = 900 if auto_wait_429 else 60
    print(
        f"[event] Harvesting {len(batch)} shards (pending={len(pending)}/{len(partitions)}, "
        f"1 polite HTTP stream + {workers} CPU workers, min_interval={min_interval}s, "
        f"auto_wait_429={auto_wait_429}, largest_first={largest_first})...",
        flush=True,
    )

    t_batch = time.monotonic()
    session = requests.Session()
    in_flight: dict[Any, int] = {}
    done_in_batch = 0

    def _drain_completed(wait_one: bool = False) -> None:
        nonlocal done_in_batch
        if not in_flight:
            return
        ready = [f for f in list(in_flight) if f.done()]
        if wait_one and not ready:
            for f in as_completed(list(in_flight)):
                ready = [f]
                break
        for fut in ready:
            in_flight.pop(fut, None)
            res = fut.result()
            completed[str(res["shard_id"])] = res
            done_in_batch += 1
            _save_manifest(manifest)
            tot_done = len(completed)
            tot_recs = sum(int(v["records"]) for v in completed.values())
            tot_mb = sum(int(v["parquet_bytes"]) for v in completed.values()) / 1e6
            if done_in_batch % 5 == 0 or done_in_batch == len(batch) or done_in_batch == 1:
                print(
                    f"  [{done_in_batch}/{len(batch)}] shard {res['shard_id']:04d} "
                    f"({res['records']:,} recs, {res['parquet_bytes']/1e6:.1f} MB, parse={res['elapsed_sec']}s) "
                    f"| cumulative: {tot_done}/{len(partitions)} shards, {tot_recs:,} recs, {tot_mb:.1f} MB",
                    flush=True,
                )

    rate_limited = False
    cur_interval = min_interval
    last_req_start = 0.0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for idx, url, _ in batch:
            while len(in_flight) >= workers:
                _drain_completed(wait_one=True)
            _drain_completed(wait_one=False)

            if last_req_start > 0 and cur_interval > 0:
                since_last = time.monotonic() - last_req_start
                if since_last < cur_interval:
                    time.sleep(cur_interval - since_last)

            zip_path = RAW_DIR / f"event_shard_{idx:04d}.json.zip"
            last_req_start = time.monotonic()
            try:
                zip_bytes, hit_429 = _download_file(
                    url,
                    zip_path,
                    session=session,
                    max_retry_after=max_ra,
                )
                if hit_429:
                    cur_interval = min(cur_interval + 3.0, 45.0)
                    last_req_start = time.monotonic()
                    print(
                        f"  [pacing] Adapted min_interval -> {cur_interval:.1f}s after 429 recovery.",
                        flush=True,
                    )
            except Exception as exc:
                print(f"  [stop] Stopping batch cleanly at shard {idx:04d}: {exc}", flush=True)
                rate_limited = True
                break

            fut = ex.submit(
                _convert_zip_to_parquet,
                idx,
                url,
                str(zip_path),
                zip_bytes,
                str(out_dir),
            )
            in_flight[fut] = idx

        while in_flight:
            _drain_completed(wait_one=True)

    print(
        f"[event] Batch finished in {time.monotonic() - t_batch:.1f}s "
        f"(completed_in_batch={done_in_batch}, rate_limited={rate_limited}).",
        flush=True,
    )
    return _manifest_summary(manifest)


def _manifest_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    completed = manifest["device_event"]["completed_shards"]
    return {
        "openfda_last_updated": manifest["openfda_last_updated"],
        "references_done": len(manifest["reference_endpoints"]),
        "event_shards_done": len(completed),
        "event_shards_total": manifest["device_event"]["total_partitions"],
        "event_records_harvested": sum(int(v["records"]) for v in completed.values()),
        "event_parquet_mb": round(
            sum(int(v["parquet_bytes"]) for v in completed.values()) / 1e6, 2
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Harvest openFDA device bulk data to Zstd Parquet")
    parser.add_argument("--refs-only", action="store_true", help="Harvest only reference endpoints")
    parser.add_argument("--skip-refs", action="store_true", help="Skip reference endpoints")
    parser.add_argument("--max-shards", type=int, default=30, help="Max event shards per run (0=all)")
    parser.add_argument("--workers", type=int, default=3, help="Parallel CPU workers for JSON->Parquet")
    parser.add_argument("--min-interval", type=float, default=23.0, help="Min seconds between download starts")
    parser.add_argument("--auto-wait-429", action="store_true", help="Automatically sleep through Retry-After 429s")
    parser.add_argument("--largest-first", action="store_true", help="Harvest largest shards first")
    parser.add_argument("--initial-wait", type=int, default=0, help="Initial cooldown wait seconds before starting")
    parser.add_argument("--refresh-manifest", action="store_true", help="Refresh remote download.json")
    parser.add_argument("--summary", action="store_true", help="Print harvest summary and exit")
    args = parser.parse_args()

    manifest = load_or_init_manifest(refresh_remote=args.refresh_manifest)
    if args.summary:
        print(json.dumps(_manifest_summary(manifest), indent=2))
        return

    if args.initial_wait > 0:
        print(f"[wait] Sleeping {args.initial_wait}s initial cooldown...", flush=True)
        time.sleep(args.initial_wait)

    if not args.skip_refs:
        harvest_references(manifest)
    if not args.refs_only:
        summary = harvest_event_shards(
            manifest,
            max_shards=args.max_shards,
            workers=args.workers,
            min_interval=args.min_interval,
            auto_wait_429=args.auto_wait_429,
            largest_first=args.largest_first,
        )
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
