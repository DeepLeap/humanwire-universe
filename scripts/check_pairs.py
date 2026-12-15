"""Recount archived HumanWire outcomes with Python 3.10+ (offline, standard library).

Run python scripts/check_pairs.py [--json]. No answers or model code are executed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path("packages/poc-runner/results/v2")
MODELS = {
    "deepseek_coder_6_7b": (39, 48, 54, 55, 12, 3),
    "qwen25_7b": (36, 45, 51, 53, 11, 2),
    "msft_phi4_14b": (48, 53, 58, 58, 6, 1),
    "mistral_24b": (47, 50, 55, 56, 6, 3),
    "qwen25_32b": (47, 47, 57, 57, 7, 7),
}
COLUMNS = ("no_hint", "hint", "clean_guide", "offline_replay", "gained", "lost")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_files(root: Path, entries: list[dict]) -> dict[str, int]:
    """保留原始 SHA-256，单列仅因 Git 换行转换才匹配的文件。"""
    root = root.resolve()
    seen = set()
    converted = 0
    for entry in entries:
        path = (root / entry["path"]).resolve()
        if not path.is_relative_to(root) or path in seen:
            raise ValueError(f"Invalid or duplicate manifest path: {entry['path']}")
        seen.add(path)
        raw = path.read_bytes()
        digest = entry["sha256"]
        if hashlib.sha256(raw).hexdigest() == digest:
            continue
        lf = raw.replace(b"\r\n", b"\n")
        if not any(
            hashlib.sha256(b).hexdigest() == digest
            for b in (lf, lf.replace(b"\n", b"\r\n"))
        ):
            raise ValueError(f"Evidence hash mismatch: {entry['path']}")
        converted += 1
    return {"exact": len(seen) - converted, "line_endings_only": converted}


def passed(rows: list[dict], expected: set[str]) -> set[str]:
    """按题号配对，避免把不同输出顺序当成结果变化。"""
    if len(rows) != len(expected) or {row["task_id"] for row in rows} != expected:
        raise ValueError("Missing, duplicate or unexpected task IDs")
    if any(type(row["passed"]) is not bool for row in rows):
        raise ValueError("Expected boolean pass flags")
    return {row["task_id"] for row in rows if row["passed"]}


def compare(arms: dict, ids: set[str]) -> dict:
    plain, hint, guide = (
        passed(arms[key]["per_task"], ids)
        for key in ("no_memory", "look_at_me_pointer", "clean_long_tutorial")
    )
    # 回放仅合并两个独立条件下的历史结果，没有新增推理或社区检索。
    values = (plain, hint, guide, hint | guide, hint - plain, plain - hint)
    return {
        **dict(zip(COLUMNS, map(len, values))),
        "both_passed": len(plain & hint),
        "both_failed": len(ids - plain - hint),
        "gained_ids": sorted(hint - plain),
        "lost_ids": sorted(plain - hint),
    }


def audit(root: Path = ROOT) -> dict:
    base = root / RESULTS
    manifest = read_json(base / "EVIDENCE_SHA256_MANIFEST.json")
    if len(manifest["files"]) != 81 or manifest["total_files"] != 81:
        raise ValueError("Expected the v0.3.0 manifest with 81 files")
    checks = check_files(root, manifest["files"])
    tasks = read_json(root / "packages/poc-runner/datasets/v2/coding_four_arm_60.json")
    ids = {row["task_id"] for row in tasks}
    if len(tasks) != 60 or len(ids) != 60:
        raise ValueError("Expected 60 unique tasks")
    results = {}
    for name, expected in MODELS.items():
        data = read_json(base / "colab_shards" / f"shard_{name}.json")
        row = compare(data["results"]["coding_60"]["arms"], ids)
        if tuple(row[k] for k in COLUMNS) != expected:
            raise ValueError(
                f"Recount differs from the published comparison for {name}: {row}"
            )
        results[name] = row
    totals = {k: sum(row[k] for row in results.values()) for k in COLUMNS}
    qwen = results["qwen25_32b"]
    if "CODE-02" not in qwen["lost_ids"] or "CODE-24" not in qwen["gained_ids"]:
        raise ValueError(
            "The two worked examples no longer match the recorded outcomes"
        )
    frontier = list((base / "local_frontier").glob("coding30_*.json"))
    subset = {row["task_id"] for row in tasks if row["track1_coding_subset"]}
    if len(frontier) != 5 or len(subset) != 30:
        raise ValueError("Expected five runs on the 30-task subset")
    for path in frontier:
        rows = read_json(path)["arms"]["no_memory"]["per_task"]
        if passed(rows, subset) != subset:
            raise ValueError(f"Unexpected no-hint result for {path.name}")
    sim = read_json(root / "packages/sim-bench/results/summary.json")["suite_f"]
    arms = sim["f2_holdout_counterfactual"]["arms"]
    rates = [
        round(100 * arms[k]["valid_tombstone_false_delete_rate"]["mean"], 2)
        for k in ("PureHalfLifeDecay", "HoldoutAudit_r0.08")
    ]
    if sim["seeds"] != 20 or rates != [95.75, 1.83]:
        raise ValueError("Unexpected Suite F2 simulation summary")
    return {
        "sha256": checks,
        "tasks": len(ids),
        "models": results,
        "total": totals,
        "frontier_no_hint": {"runs": len(frontier), "passed_per_run": len(subset)},
        "simulation": {"seeds": sim["seeds"], "false_deletion_percent": rates},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Print machine-readable results"
    )
    args = parser.parse_args()
    try:
        report = audit()
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Recount failed: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    hashes = report["sha256"]
    print(
        f"SHA-256: {hashes['exact']} exact, {hashes['line_endings_only']} line-ending conversions"
    )
    print(
        "Recorded test passes per 60 tasks. Replay combines independent outputs offline."
    )
    print(f"{'Model':<21}", *(f"{key:>14}" for key in COLUMNS))
    for name, row in [
        *report["models"].items(),
        ("Total (300 pairs)", report["total"]),
    ]:
        print(f"{name:<21}", *(f"{row[k]:>14}" for k in COLUMNS))
    qwen = report["models"]["qwen25_32b"]
    print(
        f"Qwen2.5-32B: {qwen['both_passed']} passed both, {qwen['both_failed']} failed both"
    )
    print("Gained:", *qwen["gained_ids"])
    print("Lost:  ", *qwen["lost_ids"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
