"""HumanWire Universe 全量实验证据 SHA-256 只读封存与核验脚本。

只读扫描并锁定以下核心实验资产（绝不改动任何源文件一字节）：
1. v1/v2 题库与核心评测脚本（datasets/, build_datasets_v2.py, score_v2_all.py, colab_v2_*.py, run_local_frontier_v2.py）
2. v2 真实模型分片、商业前沿会话、8 节点 L4 GPU 集群与词表漂移原始/汇总结果
3. 单机 Node.js 微基准、20 种子 Python 群体仿真报告与 11 张脱敏 SVG 矢量图

用法：
  python packages/poc-runner/freeze_evidence_manifest.py          # 生成/刷新封存清单
  python packages/poc-runner/freeze_evidence_manifest.py --verify # 逐文件校验字节与 SHA-256
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parents[1]
MANIFEST_PATH = BASE_DIR / "results" / "v2" / "EVIDENCE_SHA256_MANIFEST.json"


def collect_target_files() -> list[tuple[str, Path]]:
    groups: list[tuple[str, list[Path]]] = [
        ("datasets_v2", sorted((BASE_DIR / "datasets" / "v2").glob("*.json"))),
        ("datasets_v1", sorted((BASE_DIR / "datasets").glob("*.json"))),
        (
            "eval_scripts",
            sorted(
                [
                    BASE_DIR / "build_datasets_v2.py",
                    BASE_DIR / "score_v2_all.py",
                    BASE_DIR / "run_local_frontier_v2.py",
                    *sorted(BASE_DIR.glob("colab_v2_*.py")),
                ]
            ),
        ),
        ("v2_colab_shards", sorted((BASE_DIR / "results" / "v2" / "colab_shards").glob("*.json"))),
        ("v2_local_frontier", sorted((BASE_DIR / "results" / "v2" / "local_frontier").glob("*.json"))),
        (
            "v2_summaries_and_cluster",
            [
                *sorted((BASE_DIR / "results" / "v2").glob("cluster_e2e_*.json")),
                BASE_DIR / "results" / "v2" / "vocab_drift_results.json",
                BASE_DIR / "results" / "v2" / "customs_v2_baseline.json",
                BASE_DIR / "results" / "v2" / "master_v2_summary.json",
                BASE_DIR / "results" / "v2" / "EXPERIMENT_V2_REPORT.md",
            ],
        ),
        ("node_microbench", [REPO_DIR / "packages" / "universe-node" / "results" / "system_bench.json"]),
        (
            "sim_bench_20seed",
            [
                REPO_DIR / "packages" / "sim-bench" / "results" / "summary.json",
                REPO_DIR / "packages" / "sim-bench" / "results" / "EXPERIMENT_REPORT.md",
            ],
        ),
        ("figures_svg", sorted((REPO_DIR / "packages" / "sim-bench" / "results" / "figures").glob("*.svg"))),
    ]

    seen: set[Path] = set()
    items: list[tuple[str, Path]] = []
    for category, paths in groups:
        for fp in paths:
            resolved = fp.resolve()
            if resolved in seen:
                continue
            if not resolved.is_file():
                raise FileNotFoundError(f"Required evidence file missing: {fp}")
            seen.add(resolved)
            items.append((category, resolved))
    return items


def summarize_file(fp: Path) -> str:
    if fp.suffix.lower() != ".json":
        text = fp.read_text(encoding="utf-8", errors="replace")
        return f"lines={len(text.splitlines())}"
    try:
        data: Any = json.loads(fp.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return f"json_array_len={len(data)}"
        if isinstance(data, dict):
            return f"json_object_keys={len(data)}"
        return f"json_{type(data).__name__}"
    except Exception as exc:
        return f"json_parse_err={type(exc).__name__}"


def sha256_file(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest() -> dict[str, Any]:
    entries = []
    for category, fp in collect_target_files():
        rel = fp.relative_to(REPO_DIR).as_posix()
        entries.append(
            {
                "category": category,
                "path": rel,
                "bytes": fp.stat().st_size,
                "sha256": sha256_file(fp),
                "summary": summarize_file(fp),
            }
        )
    return {
        "schema_version": "hw-evidence-manifest-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_files": len(entries),
        "total_bytes": sum(item["bytes"] for item in entries),
        "files": entries,
    }


def verify_manifest() -> int:
    if not MANIFEST_PATH.is_file():
        print(f"[EVIDENCE VERIFY FAIL] Manifest not found: {MANIFEST_PATH}", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    files = manifest.get("files", [])
    mismatches: list[str] = []
    for item in files:
        fp = REPO_DIR / item["path"]
        if not fp.is_file():
            mismatches.append(f"MISSING: {item['path']}")
            continue
        actual_bytes = fp.stat().st_size
        actual_sha = sha256_file(fp)
        if actual_bytes != item["bytes"] or actual_sha != item["sha256"]:
            mismatches.append(
                f"CHANGED: {item['path']} (bytes {actual_bytes} vs {item['bytes']}, sha {actual_sha[:12]} vs {item['sha256'][:12]})"
            )
    if mismatches:
        for msg in mismatches:
            print(f"[EVIDENCE MISMATCH] {msg}", file=sys.stderr)
        print(f"[EVIDENCE VERIFY FAIL] files={len(files)} mismatched={len(mismatches)}", file=sys.stderr)
        return 1
    print(f"[EVIDENCE VERIFY PASS] files={len(files)} total_bytes={manifest.get('total_bytes', 0)} mismatched=0")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze or verify HumanWire Universe experimental evidence hashes.")
    parser.add_argument("--verify", action="store_true", help="Verify existing evidence manifest against disk.")
    args = parser.parse_args()
    if args.verify:
        return verify_manifest()
    manifest = build_manifest()
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"[EVIDENCE FROZEN] files={manifest['total_files']} "
        f"total_bytes={manifest['total_bytes']} -> {MANIFEST_PATH.relative_to(REPO_DIR).as_posix()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
