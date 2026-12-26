#!/usr/bin/env python3
"""
Aggregate individual run results into benchmark summary statistics.

Reads grading.json files from run directories and produces:
- run_summary with mean, stddev, min, max for each metric
- delta between with_skill and without_skill configurations

Usage:
    python aggregate_benchmark.py <benchmark_dir>

Example:
    python aggregate_benchmark.py benchmarks/2026-01-15T10-30-00/

The script supports these directory layouts:

    Workspace layout (what SKILL.md tells you to build): one run per
    configuration, grading.json and timing.json in the config directory.
    An eval directory is any subdirectory holding eval_metadata.json, or
    one named eval-*; its name can be descriptive.
    <benchmark_dir>/
    └── <eval-name>/
        ├── eval_metadata.json
        ├── with_skill/
        │   ├── outputs/
        │   ├── grading.json
        │   └── timing.json
        └── without_skill/          (or old_skill/ when improving a skill)
            ├── outputs/
            ├── grading.json
            └── timing.json

    Repeated runs: run-N/ subdirectories inside each config directory.
    <benchmark_dir>/
    └── eval-N/
        ├── with_skill/
        │   ├── run-1/grading.json
        │   └── run-2/grading.json
        └── without_skill/
            ├── run-1/grading.json
            └── run-2/grading.json

    Legacy layout (with runs/ subdirectory): either of the above under runs/.

Delta = primary minus baseline. The primary is with_skill (or new_skill);
the baseline is without_skill (or old_skill); other names fall back to
sorted order. Tokens come from timing.json's total_tokens and are null when
no run recorded them (never a character count).

Modified for OpenBeast: the run-1 layout, eval discovery by
eval_metadata.json, explicit primary/baseline order, null tokens and a
measured runs_per_configuration (upstream hard-coded 3).
"""

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path


def calculate_stats(values: list[float]) -> dict:
    """Calculate mean, stddev, min, max for a list of values."""
    if not values:
        return {"mean": 0.0, "stddev": 0.0, "min": 0.0, "max": 0.0}

    n = len(values)
    mean = sum(values) / n

    if n > 1:
        variance = sum((x - mean) ** 2 for x in values) / (n - 1)
        stddev = math.sqrt(variance)
    else:
        stddev = 0.0

    return {
        "mean": round(mean, 4),
        "stddev": round(stddev, 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4)
    }


PRIMARY_CONFIGS = ("with_skill", "new_skill")
BASELINE_CONFIGS = ("without_skill", "old_skill")


def order_configs(names) -> list[str]:
    """Primary first, baseline second, any other config after in sorted order."""
    names = list(names)
    ordered = []
    primary = next((c for c in PRIMARY_CONFIGS if c in names), None)
    baseline = next((c for c in BASELINE_CONFIGS if c in names), None)
    if primary:
        ordered.append(primary)
    if baseline:
        ordered.append(baseline)
    ordered.extend(sorted(c for c in names if c not in ordered))
    return ordered


def _is_eval_dir(path: Path) -> bool:
    return path.is_dir() and (
        (path / "eval_metadata.json").exists() or path.name.startswith("eval-")
    )


def _config_runs(config_dir: Path) -> list[tuple[int, Path]]:
    """The (run_number, run_dir) pairs of one config directory.

    run-N/ subdirectories when present; otherwise the config directory
    itself is run 1 when it holds grading.json. Anything else (inputs/,
    outputs/, a skill snapshot) is not a config and yields nothing.
    """
    runs = []
    for run_dir in sorted(config_dir.glob("run-*")):
        if not run_dir.is_dir():
            continue
        try:
            runs.append((int(run_dir.name.split("-")[1]), run_dir))
        except (IndexError, ValueError):
            continue
    if not runs and (config_dir / "grading.json").exists():
        runs.append((1, config_dir))
    return runs


def _read_json(path: Path):
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def load_run_results(benchmark_dir: Path) -> dict:
    """
    Load all run results from a benchmark directory.

    Returns dict keyed by config name (e.g. "with_skill"/"without_skill",
    or "new_skill"/"old_skill"), primary first and baseline second, each
    containing a list of run results.
    """
    # Support both layouts: eval dirs directly under benchmark_dir, or under runs/
    runs_dir = benchmark_dir / "runs"
    if runs_dir.is_dir() and any(_is_eval_dir(d) for d in runs_dir.iterdir()):
        search_dir = runs_dir
    elif any(_is_eval_dir(d) for d in benchmark_dir.iterdir()):
        search_dir = benchmark_dir
    else:
        print(f"No eval directories found in {benchmark_dir} or {benchmark_dir / 'runs'}")
        return {}

    results: dict[str, list] = {}
    eval_dirs = sorted(d for d in search_dir.iterdir() if _is_eval_dir(d))

    for eval_idx, eval_dir in enumerate(eval_dirs):
        eval_id = eval_idx
        eval_name = eval_dir.name
        metadata = _read_json(eval_dir / "eval_metadata.json")
        if isinstance(metadata, dict):
            eval_id = metadata.get("eval_id", eval_idx)
            eval_name = metadata.get("eval_name") or eval_name
        else:
            try:
                eval_id = int(eval_dir.name.split("-")[1])
            except (IndexError, ValueError):
                eval_id = eval_idx

        # Discover config directories dynamically rather than hardcoding names
        for config_dir in sorted(eval_dir.iterdir()):
            if not config_dir.is_dir():
                continue
            config_runs = _config_runs(config_dir)
            # Skip non-config directories (inputs, outputs, etc.)
            if not config_runs:
                continue
            config = config_dir.name
            results.setdefault(config, [])

            for run_number, run_dir in config_runs:
                grading_file = run_dir / "grading.json"

                if not grading_file.exists():
                    print(f"Warning: grading.json not found in {run_dir}")
                    continue

                try:
                    with open(grading_file) as f:
                        grading = json.load(f)
                except json.JSONDecodeError as e:
                    print(f"Warning: Invalid JSON in {grading_file}: {e}")
                    continue

                # Extract metrics
                result = {
                    "eval_id": eval_id,
                    "eval_name": eval_name,
                    "run_number": run_number,
                    "pass_rate": grading.get("summary", {}).get("pass_rate", 0.0),
                    "passed": grading.get("summary", {}).get("passed", 0),
                    "failed": grading.get("summary", {}).get("failed", 0),
                    "total": grading.get("summary", {}).get("total", 0),
                }

                # Timing: grading.json first, then sibling timing.json.
                # Tokens: timing.json only (null when absent, never chars).
                timing = grading.get("timing", {}) or {}
                result["time_seconds"] = timing.get("total_duration_seconds", 0.0) or 0.0
                result["tokens"] = None
                timing_data = _read_json(run_dir / "timing.json")
                if isinstance(timing_data, dict):
                    if not result["time_seconds"]:
                        result["time_seconds"] = timing_data.get("total_duration_seconds", 0.0) or 0.0
                    tokens = timing_data.get("total_tokens")
                    if isinstance(tokens, (int, float)) and not isinstance(tokens, bool) and tokens > 0:
                        result["tokens"] = tokens

                # Extract metrics if available
                metrics = grading.get("execution_metrics", {}) or {}
                result["tool_calls"] = metrics.get("total_tool_calls", 0)
                result["errors"] = metrics.get("errors_encountered", 0)

                # Extract expectations — viewer requires fields: text, passed, evidence
                raw_expectations = grading.get("expectations", [])
                for exp in raw_expectations:
                    if "text" not in exp or "passed" not in exp:
                        print(f"Warning: expectation in {grading_file} missing required fields (text, passed, evidence): {exp}")
                result["expectations"] = raw_expectations

                # Extract notes from user_notes_summary
                notes_summary = grading.get("user_notes_summary", {})
                notes = []
                notes.extend(notes_summary.get("uncertainties", []))
                notes.extend(notes_summary.get("needs_review", []))
                notes.extend(notes_summary.get("workarounds", []))
                result["notes"] = notes

                results[config].append(result)

    return {config: results[config] for config in order_configs(results)}


def _mean(summary: dict, metric: str):
    stat = summary.get(metric)
    return stat.get("mean") if isinstance(stat, dict) else None


def _delta(primary: dict, baseline: dict, metric: str, fmt: str):
    a, b = _mean(primary, metric), _mean(baseline, metric)
    if a is None or b is None:
        return None
    return format(a - b, fmt)


def aggregate_results(results: dict) -> dict:
    """
    Aggregate run results into summary statistics.

    Returns run_summary with stats for each configuration and delta
    (primary minus baseline; see order_configs).
    """
    run_summary = {}
    configs = order_configs(results.keys())

    for config in configs:
        runs = results.get(config, [])

        if not runs:
            run_summary[config] = {
                "pass_rate": {"mean": 0.0, "stddev": 0.0, "min": 0.0, "max": 0.0},
                "time_seconds": {"mean": 0.0, "stddev": 0.0, "min": 0.0, "max": 0.0},
                "tokens": None,
            }
            continue

        pass_rates = [r["pass_rate"] for r in runs]
        times = [r["time_seconds"] for r in runs]
        tokens = [r["tokens"] for r in runs if r.get("tokens") is not None]

        run_summary[config] = {
            "pass_rate": calculate_stats(pass_rates),
            "time_seconds": calculate_stats(times),
            "tokens": calculate_stats(tokens) if tokens else None,
        }

    primary = run_summary.get(configs[0], {}) if configs else {}
    baseline = run_summary.get(configs[1], {}) if len(configs) >= 2 else {}

    run_summary["delta"] = {
        "pass_rate": _delta(primary, baseline, "pass_rate", "+.2f"),
        "time_seconds": _delta(primary, baseline, "time_seconds", "+.1f"),
        "tokens": _delta(primary, baseline, "tokens", "+.0f"),
    }

    return run_summary


def generate_benchmark(benchmark_dir: Path, skill_name: str = "", skill_path: str = "") -> dict:
    """
    Generate complete benchmark.json from run results.
    """
    results = load_run_results(benchmark_dir)
    run_summary = aggregate_results(results)

    # Build runs array for benchmark.json
    runs = []
    for config in results:
        for result in results[config]:
            runs.append({
                "eval_id": result["eval_id"],
                "eval_name": result["eval_name"],
                "configuration": config,
                "run_number": result["run_number"],
                "result": {
                    "pass_rate": result["pass_rate"],
                    "passed": result["passed"],
                    "failed": result["failed"],
                    "total": result["total"],
                    "time_seconds": result["time_seconds"],
                    "tokens": result.get("tokens"),
                    "tool_calls": result.get("tool_calls", 0),
                    "errors": result.get("errors", 0)
                },
                "expectations": result["expectations"],
                "notes": result["notes"]
            })

    # Determine eval IDs from results
    eval_ids = sorted(set(
        r["eval_id"]
        for config in results.values()
        for r in config
    ), key=lambda e: (0, e, "") if isinstance(e, (int, float)) else (1, 0, str(e)))

    # Runs per configuration: the most runs any (eval, config) pair had
    per_pair: dict[tuple, int] = {}
    for config, config_results in results.items():
        for r in config_results:
            key = (str(r["eval_id"]), config)
            per_pair[key] = per_pair.get(key, 0) + 1

    benchmark = {
        "metadata": {
            "skill_name": skill_name or "<skill-name>",
            "skill_path": skill_path or "<path/to/skill>",
            "executor_model": "<model-name>",
            "analyzer_model": "<model-name>",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "evals_run": eval_ids,
            "runs_per_configuration": max(per_pair.values(), default=0)
        },
        "runs": runs,
        "run_summary": run_summary,
        "notes": []  # To be filled by analyzer
    }

    return benchmark


def generate_markdown(benchmark: dict) -> str:
    """Generate human-readable benchmark.md from benchmark data."""
    metadata = benchmark["metadata"]
    run_summary = benchmark["run_summary"]

    # Determine config names (excluding "delta")
    configs = order_configs(k for k in run_summary if k != "delta")
    config_a = configs[0] if len(configs) >= 1 else "config_a"
    config_b = configs[1] if len(configs) >= 2 else "config_b"
    label_a = config_a.replace("_", " ").title()
    label_b = config_b.replace("_", " ").title()

    lines = [
        f"# Skill Benchmark: {metadata['skill_name']}",
        "",
        f"**Model**: {metadata['executor_model']}",
        f"**Date**: {metadata['timestamp']}",
        f"**Evals**: {', '.join(map(str, metadata['evals_run']))} ({metadata['runs_per_configuration']} runs each per configuration)",
        "",
        "## Summary",
        "",
        f"| Metric | {label_a} | {label_b} | Delta |",
        "|--------|------------|---------------|-------|",
    ]

    a_summary = run_summary.get(config_a, {})
    b_summary = run_summary.get(config_b, {})
    delta = run_summary.get("delta", {})

    def dash(value, suffix=""):
        return "—" if value is None else f"{value}{suffix}"

    # Format pass rate
    a_pr = a_summary.get("pass_rate", {})
    b_pr = b_summary.get("pass_rate", {})
    lines.append(f"| Pass Rate | {a_pr.get('mean', 0)*100:.0f}% ± {a_pr.get('stddev', 0)*100:.0f}% | {b_pr.get('mean', 0)*100:.0f}% ± {b_pr.get('stddev', 0)*100:.0f}% | {dash(delta.get('pass_rate'))} |")

    # Format time
    a_time = a_summary.get("time_seconds", {})
    b_time = b_summary.get("time_seconds", {})
    lines.append(f"| Time | {a_time.get('mean', 0):.1f}s ± {a_time.get('stddev', 0):.1f}s | {b_time.get('mean', 0):.1f}s ± {b_time.get('stddev', 0):.1f}s | {dash(delta.get('time_seconds'), 's')} |")

    # Format tokens (null when no run recorded them)
    def fmt_tokens(stat):
        if not isinstance(stat, dict):
            return "—"
        return f"{stat.get('mean', 0):.0f} ± {stat.get('stddev', 0):.0f}"

    lines.append(f"| Tokens | {fmt_tokens(a_summary.get('tokens'))} | {fmt_tokens(b_summary.get('tokens'))} | {dash(delta.get('tokens'))} |")

    # Notes section
    if benchmark.get("notes"):
        lines.extend([
            "",
            "## Notes",
            ""
        ])
        for note in benchmark["notes"]:
            lines.append(f"- {note}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Aggregate benchmark run results into summary statistics"
    )
    parser.add_argument(
        "benchmark_dir",
        type=Path,
        help="Path to the benchmark directory"
    )
    parser.add_argument(
        "--skill-name",
        default="",
        help="Name of the skill being benchmarked"
    )
    parser.add_argument(
        "--skill-path",
        default="",
        help="Path to the skill being benchmarked"
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        help="Output path for benchmark.json (default: <benchmark_dir>/benchmark.json)"
    )

    args = parser.parse_args()

    if not args.benchmark_dir.exists():
        print(f"Directory not found: {args.benchmark_dir}")
        sys.exit(1)

    # Generate benchmark
    benchmark = generate_benchmark(args.benchmark_dir, args.skill_name, args.skill_path)

    # Determine output paths
    output_json = args.output or (args.benchmark_dir / "benchmark.json")
    output_md = output_json.with_suffix(".md")

    # Write benchmark.json
    with open(output_json, "w") as f:
        json.dump(benchmark, f, indent=2)
    print(f"Generated: {output_json}")

    # Write benchmark.md
    markdown = generate_markdown(benchmark)
    with open(output_md, "w") as f:
        f.write(markdown)
    print(f"Generated: {output_md}")

    # Print summary
    run_summary = benchmark["run_summary"]
    configs = order_configs(k for k in run_summary if k != "delta")
    delta = run_summary.get("delta", {})

    print(f"\nSummary:")
    for config in configs:
        pr = run_summary[config]["pass_rate"]["mean"]
        label = config.replace("_", " ").title()
        print(f"  {label}: {pr*100:.1f}% pass rate")
    print(f"  Delta:         {delta.get('pass_rate') or '—'}")


if __name__ == "__main__":
    main()
