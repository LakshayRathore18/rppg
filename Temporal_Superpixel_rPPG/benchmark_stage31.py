"""Sequential bounded experiments with NVIDIA telemetry and comparable outputs."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter, sleep


def execute(project, root, name, backend, variant, interval, frames, start, threads, interpreter):
    directory = root / name
    if directory.exists():
        raise ValueError(f"Refusing to overwrite {directory}")
    command = [str(interpreter), "stage3_1.py", "--flow-backend", backend,
               "--variant", variant, "--refresh-interval", str(interval), "--max-frames", str(frames),
               "--start-frame", str(start), "--threads", str(threads), "--diagnostics", "minimal",
               "--output-dir", str(directory)]
    return run_with_telemetry(project, root, name, command, directory)


def run_with_telemetry(project, root, name, command, directory):
    samples = []
    begin = perf_counter()
    with (root / f"{name}_execution.txt").open("w", encoding="utf-8") as log:
        log.write(subprocess.list2cmdline(command) + "\n")
        log.flush()
        process = subprocess.Popen(command, cwd=project, stdout=log, stderr=subprocess.STDOUT)
        while process.poll() is None:
            snapshot = subprocess.run(["nvidia-smi", "--query-gpu=uuid,name,memory.used,memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True, timeout=15)
            samples.append({"elapsed_seconds": perf_counter()-begin, "returncode": snapshot.returncode,
                            "stdout": snapshot.stdout, "stderr": snapshot.stderr})
            sleep(0.25)
    external_seconds = perf_counter() - begin
    (root / f"{name}_telemetry.json").write_text(json.dumps(samples, indent=2) + "\n", encoding="utf-8")
    if process.returncode:
        raise RuntimeError(f"{name} failed: exit {process.returncode}; see execution log")
    result = json.loads((directory / "run_summary.json").read_text())
    telemetry = []
    for sample in samples:
        if sample["returncode"] == 0:
            for row in csv.reader(sample["stdout"].splitlines()):
                if len(row) == 5 and "RTX 3050" in row[1]:
                    telemetry.append((float(row[2]), float(row[4])))
    result["gpu_telemetry"] = {"samples": len(telemetry),
        "peak_device_memory_mib": max((v[0] for v in telemetry), default=None),
        "mean_utilization_percent": sum(v[1] for v in telemetry)/len(telemetry) if telemetry else None,
        "peak_utilization_percent": max((v[1] for v in telemetry), default=None),
        "scope": "sampled whole-device readings over subprocess lifetime; includes other apps; not allocator peak"}
    result.update(name=name, external_process_wall_seconds=external_seconds, exact_command=command)
    return result


def compare(root, results):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = []
    for s in results:
        q = s["quantitative_review"]
        phase = s["phase_seconds"]
        rows.append({"name": s["name"], "backend": s["backend"], "variant": s["variant"],
                     "frames": s["frames"], "start_frame": s["source_start_frame"],
                     "diagnostics": s["diagnostics"], "threads": s["software"]["threads"],
                     "processing_fps": s["processing_fps"], "processing_seconds": s["processing_wall_seconds"],
                     "external_process_seconds": s["external_process_wall_seconds"],
                     "validation_seconds": s["validation_seconds"], "warmup_seconds": s["warmup_seconds_excluded"],
                     "synchronized_compute_seconds": phase.get("synchronized_compute_seconds", 0),
                     "upload_seconds": phase.get("upload_seconds", 0), "download_seconds": phase.get("download_seconds", 0),
                     "segmentation_refinement_seconds": phase.get("segmentation_refinement_seconds", 0),
                     "association_anchor_seconds": phase.get("association_and_anchor_seconds", 0),
                     "io_seconds": phase.get("io_diagnostics_seconds", 0),
                     "flow_total_seconds": phase.get("total_seconds", 0),
                     "gpu_util_mean_percent": s["gpu_telemetry"]["mean_utilization_percent"],
                     "gpu_util_peak_percent": s["gpu_telemetry"]["peak_utilization_percent"],
                     "peak_device_vram_mib": s["gpu_telemetry"]["peak_device_memory_mib"],
                     "retention_mean": q["retention_per_transition"]["mean"],
                     "retention_median": q["retention_per_transition"]["median"],
                     "births_after_initial": q["births_after_initialization"], "retired": q["retired_ids"],
                     "all_id_lifetime_median_frames": q["lifetime_consecutive_observations"]["median"],
                     "all_id_lifetime_mean_frames": q["lifetime_consecutive_observations"]["mean"],
                     "distinct_ids": q["distinct_ids"], "refresh_count": s["refresh_count_excluding_initial"],
                     "accepted_iou_mean": q["accepted_match_distributions"]["iou"]["mean"],
                     "valid_pixel_fraction": s["tracking_valid_pixel_fraction_excluding_initial"]["mean"]})
    with (root / "benchmark_comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    labels = [r["name"] for r in rows]
    fig, axes = plt.subplots(1, 2, figsize=(15, 6), layout="constrained")
    axes[0].bar(labels, [r["processing_fps"] for r in rows]); axes[0].set(ylabel="Frames/s", title="Processing (warm-up excluded)")
    axes[1].bar(labels, [r["external_process_seconds"] for r in rows]); axes[1].set(ylabel="Seconds", title="Whole subprocess, including startup/provenance/validation")
    for ax in axes:
        ax.tick_params(axis="x", labelrotation=65)
    fig.savefig(root / "benchmark_comparison.png", dpi=140); plt.close(fig)
    fig, axes = plt.subplots(1, 3, figsize=(17, 6), layout="constrained")
    for ax, key, title in zip(axes, ("retention_mean", "all_id_lifetime_median_frames", "valid_pixel_fraction"),
                               ("Mean retention (not accuracy)", "All-ID median observations", "Accepted tracking-valid pixels")):
        ax.bar(labels, [r[key] for r in rows]); ax.set(title=title); ax.tick_params(axis="x", labelrotation=65)
    fig.savefig(root / "tracking_stability_comparison.png", dpi=140); plt.close(fig)
    (root / "benchmark_runs.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/stage3_1/benchmarks60"))
    parser.add_argument("--frames", type=int, choices=(20, 60, 150), default=60)
    parser.add_argument("--start-frame", type=int, default=0)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeat", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    project = Path(__file__).resolve().parent
    root = args.output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    results = []
    for repeat in range(args.repeat):
        for backend, variant, interval in [("cpu", "baseline", 5), ("cuda", "baseline", 5),
                                           ("cpu", "propagation", 5), ("cuda", "propagation", 5),
                                           ("cpu", "propagation", 10), ("cuda", "propagation", 10),
                                           ("cpu", "propagation", 15), ("cuda", "propagation", 15)]:
            name = f"{backend}_{variant}_r{interval}_repeat{repeat+1}"
            print(f"Starting {name}: {args.frames} frames at {args.start_frame}", flush=True)
            results.append(execute(project, root, name, backend, variant, interval, args.frames,
                                   args.start_frame, args.threads, sys.executable))
            compare(root, results)
    print(json.dumps({"complete": len(results), "directory": str(root)}))


if __name__ == "__main__":
    main()
