#!/usr/bin/env python3
"""Benchmark the optional Level 2 frozen MuRIL encoder (`google/muril-base-cased`).

This script measures model load time, warm-up latency, batch throughput, memory
footprint (RSS), and sequence truncation behavior using `FrozenMuRILEncoder`.
CPU is the primary benchmark target. Passing an optional throughput benchmark
does NOT justify replacing the Level 1 TF-IDF + Logistic Regression default, and
makes no claim about downstream RT-05 classification accuracy.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time
from typing import Any

import numpy as np

from feedback_engine.config import load_configs
from feedback_engine.features.muril_encoder import (
    DEFAULT_MURIL_CHECKPOINT,
    FrozenMuRILEncoder,
    MuRILDependencyError,
    MuRILLoadError,
)


def _peak_rss_mb() -> float:
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # macOS reports ru_maxrss in bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def _sysctl_str(key: str) -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, check=True)
        return out.stdout.strip() or None
    except Exception:
        return None


def _collect_environment_metadata(torch_mod: Any, transformers_mod: Any) -> dict[str, Any]:
    tokenizers_mod = None
    hf_hub_mod = None
    try:
        tokenizers_mod = importlib.import_module("tokenizers")
    except ImportError:
        pass
    try:
        hf_hub_mod = importlib.import_module("huggingface_hub")
    except ImportError:
        pass

    mem_bytes_str = _sysctl_str("hw.memsize")
    ram_gb = round(int(mem_bytes_str) / (1024.0**3), 2) if mem_bytes_str and mem_bytes_str.isdigit() else None

    mps_backend = getattr(getattr(torch_mod, "backends", None), "mps", None)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_brand": _sysctl_str("machdep.cpu.brand_string") or platform.processor() or "unknown",
        "cpu_logical_cores": _sysctl_str("hw.ncpu"),
        "cpu_physical_cores": _sysctl_str("hw.physicalcpu"),
        "ram_gb": ram_gb,
        "torch_version": getattr(torch_mod, "__version__", "unknown"),
        "transformers_version": getattr(transformers_mod, "__version__", "unknown"),
        "tokenizers_version": getattr(tokenizers_mod, "__version__", "not_installed"),
        "huggingface_hub_version": getattr(hf_hub_mod, "__version__", "not_installed"),
        "numpy_version": np.__version__,
        "torch_num_threads": int(torch_mod.get_num_threads()),
        "torch_num_interop_threads": int(torch_mod.get_num_interop_threads()),
        "mps_available": bool(mps_backend is not None and mps_backend.is_available()),
    }


def build_multilingual_benchmark_corpus(n_records: int) -> list[str]:
    """Generate deterministic multilingual/code-mixed retail texts spanning short-to-truncated lengths."""
    if n_records <= 0:
        raise ValueError(f"`n_records` must be positive, got {n_records}.")

    long_eng = (
        "Customer escalated repeated cold chain failure at express dairy chiller unit 4: "
        + " ".join(
            [
                "milk pouches warm at plus nine degrees celsius, yogurt tubs bloated, ice cream melted inside backroom freezer, "
                "morning shift staff reported compressor noise twice on WhatsApp without technician dispatch."
            ]
            * 6
        )
    )
    long_code_mixed = (
        "Billing counter 2 and POS scanner dono hang ho rahe hain subah 8 baje se: "
        + " ".join(
            [
                "UPI QR code generate nahi hota aur card machine baar baar network timeout dikhata hai, "
                "lambi queue lag gayi hai aur customers bina saaman liye wapas jaa rahe hain."
            ]
            * 6
        )
    )

    templates = [
        "Delivery box crushed, eggs broken",
        "Freezer #2 subah se warm hai +9C, doodh kharab ho raha",
        "काउंटर पर यूपीआई पेमेंट दो बार फेल हुआ और बिलिंग बहुत धीमी है",
        "குளிர்சாதன பெட்டி வேலை செய்யவில்லை, பால் பாக்கெட்டுகள் கெட்டுவிட்டன",
        "स्टोअरमध्ये एसी बंद आहे आणि रांग खूप मोठी आहे",
        "[CALL LOG TRANSCRIPT] Customer said pos terminal 3 pe card swipe fail hua twice today",
        "Biscuit packet label claimed nut free par andar peanuts mile, allergy reaction risk",
        "App checkout pe promo discount apply nahi ho raha, double charge kat gaya ₹480",
        "Worst queue ever!! 35 mins wait at evening rush hour with only 1 cashier open",
        "Floor near vegetable crates slippery hai, oil spill clean nahi kiya gaya",
        "Expired bread loaves still stacked on shelf B3, date sticker torn",
        "ग्राहक ने बताया कि होम डिलीवरी ऑर्डर में दो आइटम कम आए हैं और पैकेज खुला था",
        "Fresh veggies stock missing before 10 AM; crate truck late again from hub",
        "Cashier behavior rude tha aur return policy ke baad bhi refund refuse kiya",
        long_eng,
        long_code_mixed,
    ]
    return [f"{templates[i % len(templates)]} [ref #{i + 1}]" for i in range(n_records)]


def inspect_sequence_lengths(
    encoder: FrozenMuRILEncoder,
    texts: list[str],
    max_length: int,
) -> dict[str, Any]:
    """Measure unclipped token-length distribution and active truncation count cleanly."""
    encoder.load()
    raw_tok = encoder._tokenizer(
        texts,
        padding=False,
        truncation=False,
        return_attention_mask=False,
    )
    lengths = np.asarray([len(ids) for ids in raw_tok["input_ids"]], dtype=np.int64)
    truncated_count = int((lengths > max_length).sum())
    at_or_above = int((lengths >= max_length).sum())
    return {
        "n_texts": int(len(lengths)),
        "configured_max_length": int(max_length),
        "raw_min_tokens": int(lengths.min()),
        "raw_median_tokens": float(np.median(lengths)),
        "raw_p95_tokens": float(np.percentile(lengths, 95)),
        "raw_max_tokens": int(lengths.max()),
        "truncated_count": truncated_count,
        "truncated_fraction": float(truncated_count / max(len(lengths), 1)),
        "at_or_above_max_length_count": at_or_above,
    }


def benchmark_batch_size(
    encoder: FrozenMuRILEncoder,
    texts: list[str],
    batch_size: int,
    repeats: int,
) -> dict[str, Any]:
    """Measure end-to-end encode latency and per-batch latency distribution."""
    pass_durations: list[float] = []
    batch_durations: list[float] = []
    emb_dim = 0
    dtype_str = "unknown"
    at_max_seen = 0

    for rep in range(repeats):
        t_pass0 = time.perf_counter()
        # Run through the actual FrozenMuRILEncoder.encode_with_metadata batch by batch so we capture
        # both real per-batch latency samples and total pass throughput without changing behavior.
        rep_at_max = 0
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            t_b0 = time.perf_counter()
            out = encoder.encode_with_metadata(batch, batch_size=batch_size)
            batch_durations.append(time.perf_counter() - t_b0)
            if rep == 0 and start == 0:
                emb_dim = out.embedding_dim
                dtype_str = str(out.embeddings.dtype)
            rep_at_max += out.at_max_length_count
        pass_durations.append(time.perf_counter() - t_pass0)
        at_max_seen = rep_at_max

    pass_arr = np.asarray(pass_durations, dtype=np.float64)
    batch_arr = np.asarray(batch_durations, dtype=np.float64) * 1000.0  # ms
    med_total = float(np.median(pass_arr))
    p95_total = float(np.percentile(pass_arr, 95))

    return {
        "batch_size": int(batch_size),
        "repeats": int(repeats),
        "n_batches_total": int(len(batch_durations)),
        "n_records_per_pass": int(len(texts)),
        "embedding_dim": int(emb_dim),
        "output_dtype": dtype_str,
        "at_max_length_count_per_pass": int(at_max_seen),
        "median_total_seconds": round(med_total, 4),
        "p95_total_seconds": round(p95_total, 4),
        "median_batch_latency_ms": round(float(np.median(batch_arr)), 3),
        "p95_batch_latency_ms": round(float(np.percentile(batch_arr, 95)), 3),
        "median_per_record_ms": round((med_total / max(len(texts), 1)) * 1000.0, 3),
        "records_per_second": round(len(texts) / max(med_total, 1e-9), 2),
        "peak_rss_mb_after": round(_peak_rss_mb(), 2),
    }


def run_benchmark(
    *,
    checkpoint: str,
    device: str,
    max_length: int,
    n_records: int,
    batch_sizes: list[int],
    repeats: int,
    warmup_records: int,
    local_files_only: bool,
) -> dict[str, Any]:
    torch_mod = importlib.import_module("torch")
    transformers_mod = importlib.import_module("transformers")
    env_meta = _collect_environment_metadata(torch_mod, transformers_mod)

    corpus = build_multilingual_benchmark_corpus(n_records)
    warmup_texts = corpus[: min(warmup_records, len(corpus))]

    encoder = FrozenMuRILEncoder(
        checkpoint=checkpoint,
        max_length=max_length,
        batch_size=batch_sizes[0],
        device=device,
        local_files_only=local_files_only,
    )

    rss_before_load = _peak_rss_mb()
    load_seconds = encoder.load()
    rss_after_load = _peak_rss_mb()

    seq_stats = inspect_sequence_lengths(encoder, corpus, max_length=max_length)

    t_warm0 = time.perf_counter()
    warm_out = encoder.encode_with_metadata(warmup_texts, batch_size=min(len(warmup_texts), max(batch_sizes)))
    warmup_seconds = time.perf_counter() - t_warm0

    batch_results = [
        benchmark_batch_size(encoder, corpus, batch_size=bs, repeats=repeats)
        for bs in batch_sizes
    ]

    meta = encoder.metadata()
    encoder.unload()

    return {
        "benchmark_scope_note": (
            "Embedding latency benchmark for experimental opt-in Level 2 FrozenMuRILEncoder only. "
            "Level 1 TF-IDF + Logistic Regression remains default; throughput metrics make no claim "
            "about downstream RT-05 classification accuracy."
        ),
        "environment": env_meta,
        "encoder_metadata": meta,
        "load_seconds": round(load_seconds, 4),
        "warmup_seconds": round(warmup_seconds, 4),
        "warmup_n_records": int(len(warmup_texts)),
        "warmup_embedding_shape": [int(warm_out.n_records), int(warm_out.embedding_dim)],
        "sequence_length_stats": seq_stats,
        "rss_before_load_mb": round(rss_before_load, 2),
        "rss_after_load_mb": round(rss_after_load, 2),
        "peak_process_rss_mb": round(_peak_rss_mb(), 2),
        "batch_benchmarks": batch_results,
    }


def main() -> int:
    cfg = load_configs("configs")
    l2_cfg = cfg.model.get("level2_muril", {})

    parser = argparse.ArgumentParser(description="Benchmark frozen Level 2 MuRIL encoder throughput & latency.")
    parser.add_argument("--checkpoint", default=str(l2_cfg.get("checkpoint", DEFAULT_MURIL_CHECKPOINT)))
    parser.add_argument("--device", default=str(l2_cfg.get("device", "cpu")), choices=["cpu", "mps"])
    parser.add_argument("--max-length", type=int, default=int(l2_cfg.get("max_length", 160)))
    parser.add_argument("--n-records", type=int, default=64)
    parser.add_argument("--batch-sizes", type=int, nargs="+", default=[1, 4, 8, 16])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--warmup-records", type=int, default=8)
    parser.add_argument("--local-files-only", action="store_true")
    parser.add_argument("--json-out", default=None, help="Optional JSON output path (e.g. outputs/muril_bench.json).")
    args = parser.parse_args()

    try:
        report = run_benchmark(
            checkpoint=args.checkpoint,
            device=args.device,
            max_length=args.max_length,
            n_records=args.n_records,
            batch_sizes=args.batch_sizes,
            repeats=args.repeats,
            warmup_records=args.warmup_records,
            local_files_only=args.local_files_only,
        )
    except (MuRILDependencyError, MuRILLoadError, RuntimeError, ValueError, ImportError) as exc:
        print(f"BENCHMARK BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
