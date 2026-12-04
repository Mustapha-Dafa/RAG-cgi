"""Step 7b - the regression gate: fail when a key metric drops below its threshold.

    python eval/regression_gate.py                       # checks eval_metrics_dev.json
    python eval/regression_gate.py --split test
    python eval/regression_gate.py --metrics path.json --thresholds path.json
    python eval/regression_gate.py --show                # print the current values and bounds
    python eval/regression_gate.py --update-baseline     # rewrite the recorded baseline values

Exit code 0 = every gate held, 1 = at least one regression, 2 = the metrics file is missing
or unreadable (treated as a failure on purpose: a gate that cannot measure must not pass).

Meant for the yearly re-run: rebuild the corpus and the indexes on the new CGI edition, run
`eval/run_eval.py`, then this. The thresholds live in `eval/thresholds.json` with a reason
for each one, and the deterministic metrics are set tight while the LLM-judged ones are set
loose - they are there to catch a collapse, not to grade quality.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "eval" / "reports"
THRESHOLDS = ROOT / "eval" / "thresholds.json"


def dig(data: dict, path: str):
    """`summary.citations.first_try_rate` -> the value, or None if any key is missing."""
    node = data
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def derived(metrics: dict) -> dict:
    """Rates the report keeps as counts, so a threshold can be written on a rate."""
    summary = metrics.get("summary") or {}
    citations = summary.get("citations") or {}
    correctness = summary.get("correctness") or {}
    produced, verified = citations.get("produced") or 0, citations.get("verified") or 0
    checked, ok = correctness.get("numeric_checked") or 0, correctness.get("numeric_ok") or 0
    out = {"summary": {"citations": {}, "correctness": {}}}
    out["summary"]["citations"]["verified_rate"] = (verified / produced) if produced else 1.0
    out["summary"]["correctness"]["numeric_ok_rate"] = (ok / checked) if checked else 1.0
    return out


def merge(base: dict, extra: dict) -> dict:
    out = json.loads(json.dumps(base, default=str))
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def check(metrics: dict, thresholds: dict) -> tuple[list[dict], list[dict]]:
    """Returns (failures, results) - results holds every gate with its measured value."""
    data = merge(metrics, derived(metrics))
    failures, results = [], []
    for gate in thresholds.get("gates", []):
        value = dig(data, gate["path"])
        row = {"path": gate["path"], "value": value, "why": gate.get("why", ""),
               "skipped": False}
        if "min" in gate:
            row["bound"], row["op"] = gate["min"], "min"
            row["ok"] = value is not None and value >= gate["min"]
        else:
            row["bound"], row["op"] = gate["max"], "max"
            row["ok"] = value is not None and value <= gate["max"]
        if value is None:
            # "not applicable" (the run had no question of that kind) is not a regression;
            # "missing" (the metric vanished from the report) is.
            needed = gate.get("requires")
            count = dig(data, needed) if needed else None
            if needed and not count:
                row["ok"], row["skipped"] = True, True
                row["why"] = f"not applicable: {needed} = {count} - {row['why']}"
            else:
                row["ok"] = False
                row["why"] = f"metric not found in the report - {row['why']}"
        results.append(row)
        if not row["ok"]:
            failures.append(row)
    return failures, results


def fmt(value) -> str:
    if value is None:
        return "missing"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--metrics", default=None)
    ap.add_argument("--thresholds", default=str(THRESHOLDS))
    ap.add_argument("--show", action="store_true", help="print the table and always exit 0")
    ap.add_argument("--update-baseline", action="store_true",
                    help="record the measured values as the baseline (does not move bounds)")
    args = ap.parse_args(argv)

    metrics_path = Path(args.metrics) if args.metrics else \
        REPORTS / f"eval_metrics_{args.split}.json"
    if not metrics_path.exists():
        print(f"GATE ERROR: {metrics_path} not found - run "
              f"`python eval/run_eval.py --split {args.split}` first")
        return 2
    try:
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        thresholds = json.loads(Path(args.thresholds).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"GATE ERROR: cannot read the inputs ({exc})")
        return 2

    failures, results = check(metrics, thresholds)
    base = thresholds.get("baseline", {})
    print(f"regression gate on {metrics_path.name} "
          f"(n={metrics.get('n')}, split={metrics.get('split')}, "
          f"model={metrics.get('model')}, rubric v{metrics.get('rubric_version')})")
    print(f"thresholds baseline: {base.get('measured_on', '?')} on "
          f"{base.get('n_questions', '?')} {base.get('split', '?')} questions")
    print(f"\n{'metric':46s}{'value':>10s}  {'bound':<14s}verdict")
    print("-" * 86)
    for row in results:
        bound = f"{row['op']} {fmt(row['bound'])}"
        verdict = "skipped" if row["skipped"] else ("ok" if row["ok"] else "FAIL")
        print(f"{row['path']:46s}{fmt(row['value']):>10s}  {bound:<14s}{verdict}")
    print("-" * 86)

    if args.update_baseline:
        thresholds["baseline"] = {
            "split": metrics.get("split"), "measured_on": metrics.get("generated_at", "")[:10],
            "n_questions": metrics.get("n"),
            "note": base.get("note", ""),
            "measured": {row["path"]: row["value"] for row in results},
        }
        Path(args.thresholds).write_text(
            json.dumps(thresholds, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"baseline values recorded in {args.thresholds} (bounds unchanged)")

    if failures and not args.show:
        print(f"\n{len(failures)} REGRESSION(S):")
        for row in failures:
            print(f"  - {row['path']}: {fmt(row['value'])} vs {row['op']} "
                  f"{fmt(row['bound'])} — {row['why']}")
        return 1
    skipped = sum(1 for row in results if row["skipped"])
    held = len(results) - len(failures) - skipped
    print(f"\n{held}/{len(results) - skipped} gates held"
          + (f", {skipped} not applicable" if skipped else "")
          + (" (--show: not failing)" if failures and args.show else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
