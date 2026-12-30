#!/usr/bin/env python3
"""delegation-payback: did delegating to subagents pay off?

The analysis rules here are mirrored in index.html. Change both together.
"""
import argparse
import csv
import math
import re
import sys
from pathlib import Path

COLUMNS = ("task", "strategy", "success", "time_seconds", "cost_usd")
STRATEGIES = ("free-choice", "solo", "parallel")
NUMBER = re.compile(r"(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", re.ASCII)
MAX_VALUE = 1e12
EPS = 1e-9
DEMO = Path(__file__).resolve().parent / "demo.csv"


class DataError(ValueError):
    pass


def _number(text, name, line):
    if not NUMBER.fullmatch(text) or float(text) > MAX_VALUE:
        raise DataError(f"line {line}: {name} must be a number from 0 to 1e12, got {text!r}")
    return float(text)


def parse(lines):
    """Turn CSV lines into a list of run dicts, or raise DataError."""
    reader = csv.reader(lines, strict=True)
    header, runs = None, []
    try:
        for row in reader:
            row = [cell.strip() for cell in row]
            if not any(row):
                continue
            line = reader.line_num
            if header is None:
                header = row
                if sorted(header) != sorted(COLUMNS):
                    raise DataError(f"line {line}: header must be {','.join(COLUMNS)}")
                continue
            if len(row) != len(header):
                raise DataError(f"line {line}: expected {len(header)} fields, got {len(row)}")
            run = dict(zip(header, row))
            if not run["task"]:
                raise DataError(f"line {line}: task is empty")
            if run["strategy"] not in STRATEGIES:
                raise DataError(f"line {line}: strategy must be one of {', '.join(STRATEGIES)}, "
                                f"got {run['strategy']!r}")
            if run["success"] not in ("0", "1"):
                raise DataError(f"line {line}: success must be 1 or 0, got {run['success']!r}")
            run["success"] = int(run["success"])
            for name in ("time_seconds", "cost_usd"):
                run[name] = _number(run[name], name, line)
            runs.append(run)
    except csv.Error as exc:
        raise DataError(f"line {reader.line_num}: bad CSV ({exc})") from exc
    if not runs:
        raise DataError("no data rows found")
    return runs


def _summarise(runs):
    n = len(runs)
    wins = sum(r["success"] for r in runs)
    return {"runs": n, "wins": wins, "rate": wins / n,
            # Rounded so that float noise cannot break ties between equal means.
            "time": round(sum(r["time_seconds"] for r in runs) / n, 9),
            "cost": round(sum(r["cost_usd"] for r in runs) / n, 9)}


def _fixed(value, places):
    """Format a non-negative number, rounding halves up like the web UI."""
    return f"{math.floor(value * 10 ** places + 0.5) / 10 ** places:.{places}f}"


def _cut(base, alt):
    """Fraction saved relative to base. Negative means an increase."""
    return (base - alt) / base if base else 0.0


def _change(base, alt, word):
    if not base:
        return f"{word} unchanged" if alt == base else f"{word} up from zero"
    delta = (alt - base) / base
    if abs(delta) < 0.0005:
        return f"{word} unchanged"
    return f"{word} {'up' if delta > 0 else 'down'} {_fixed(abs(delta) * 100, 1)}%"


def _analyze_task(stats, threshold):
    if "free-choice" in stats:
        base = "free-choice"
    else:
        succeeded = [s for s in stats if stats[s]["wins"]]
        base = max(succeeded, key=lambda s: (stats[s]["cost"], stats[s]["time"]), default=None)

    flags, notes = [], []
    for name, alt in stats.items():
        if base is None or name == base:
            continue
        b = stats[base]
        time_cut, cost_cut = _cut(b["time"], alt["time"]), _cut(b["cost"], alt["cost"])
        slower, costlier = alt["time"] > b["time"] + EPS, alt["cost"] > b["cost"] + EPS
        diff = f"{_change(b['time'], alt['time'], 'time')}, {_change(b['cost'], alt['cost'], 'cost')}"
        reliable = alt["wins"] == alt["runs"]
        if reliable and not slower and not costlier and max(time_cut, cost_cut) >= threshold - EPS:
            flags.append({"strategy": name, "time_cut": time_cut, "cost_cut": cost_cut, "diff": diff})
            continue
        if slower and costlier:
            why = "lost on both time and cost"
        elif not reliable:
            why = f"failed {alt['runs'] - alt['wins']} of {alt['runs']} runs"
        elif slower or costlier:
            why = "one metric went up"
        else:
            why = "saving is below the threshold"
        notes.append(f"{name} vs {base}: {diff}; not flagged, {why}.")

    reliable = [s for s in stats if stats[s]["wins"] == stats[s]["runs"]]
    pct = f"{threshold * 100:g}%"
    if len(stats) == 1:
        advice = f"Only {next(iter(stats))} was run. Add another strategy to compare."
    elif flags:
        best = max(flags, key=lambda f: f["time_cut"] + f["cost_cut"])
        n = stats[best["strategy"]]["runs"]
        advice = (f"Use {best['strategy']} instead of {base}: {best['diff']}, "
                  f"succeeded in {n} of {n} runs.")
    elif not reliable:
        advice = "No strategy succeeded in every run. Fix reliability before optimising time or cost."
    elif base in reliable:
        advice = f"Keep {base}. No alternative met the savings rule at {pct}."
    else:
        advice = (f"{base} had failed runs. {' and '.join(reliable)} succeeded in every run, "
                  f"but did not meet the savings rule at {pct}.")
    if len(stats) > 1 and min(s["runs"] for s in stats.values()) < 3:
        advice += " Small sample (under 3 runs): treat as a hint."
    return {"baseline": base, "stats": stats, "flags": flags, "notes": notes, "advice": advice}


def analyze(runs, threshold=0.5):
    """Return {task: result}, tasks in order of first appearance."""
    tasks = {}
    for run in runs:
        tasks.setdefault(run["task"], {}).setdefault(run["strategy"], []).append(run)
    return {task: _analyze_task({s: _summarise(groups[s]) for s in STRATEGIES if s in groups},
                                threshold)
            for task, groups in tasks.items()}


def report(results, threshold):
    out = [f"Savings threshold: {threshold * 100:g}%"]
    for task, res in results.items():
        out += ["", f"Task: {task}  (baseline: {res['baseline'] or 'none, no successful runs'})",
                f"  {'strategy':<12} {'runs':>4} {'success':>8} {'mean time':>11} {'mean cost':>10}"]
        for name, s in res["stats"].items():
            out.append(f"  {name:<12} {s['runs']:>4} {_fixed(s['rate'] * 100, 0) + '%':>8} "
                       f"{_fixed(s['time'], 1):>10}s {'$' + _fixed(s['cost'], 4):>10}")
        out += [f"  MISSED SAVING: {f['strategy']} ({f['diff']})" for f in res["flags"]]
        out += [f"  Note: {note}" for note in res["notes"]]
        out.append(f"  Recommendation: {res['advice']}")
    return "\n".join(out)


def _threshold(text):
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(f"must be a fraction above 0 and at most 1, got {text!r}")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="Did delegating to subagents pay off?")
    parser.add_argument("csv_file", nargs="?", help="run data (default: bundled demo.csv)")
    parser.add_argument("--threshold", type=_threshold, default=0.5,
                        help="minimum cut in time or cost, as a fraction (default 0.5)")
    args = parser.parse_args(argv)
    path = args.csv_file or DEMO
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            runs = parse(handle)
    except (OSError, UnicodeDecodeError, DataError) as exc:
        print(f"error: {path}: {exc}", file=sys.stderr)
        return 2
    if args.csv_file is None:
        print("DEMO DATA (invented sample, not real measurements)")
    print(report(analyze(runs, args.threshold), args.threshold))
    return 0


if __name__ == "__main__":
    sys.exit(main())
