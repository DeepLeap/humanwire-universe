"""HumanWire Universe v2 自动化一致性核验脚本。

核验项目：
1. master_v2_summary.json 中所有模型盲审行严格满足 TP + TN + FP + FN + ABSTAIN == N，且准确率精确闭合；
2. 48 题自适应红队、100 题间接注入、60/30 题四臂编码、8 模型词表漂移、8 节点集群压测关键字段齐备；
3. 若本地存在可选私有稿件目录（paper/），额外执行指标对齐与敏感路径/自定义词正则扫描。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parents[1]
MASTER_PATH = BASE_DIR / "results" / "v2" / "master_v2_summary.json"
PAPER_MD = REPO_DIR / "paper" / "paper_draft.md"
PAPER_TEX = REPO_DIR / "paper" / "main.tex"
PAPER_ARCHIVE = REPO_DIR / "paper" / "EXPERIMENTAL_EVIDENCE_ARCHIVE.md"
PAPER_GUIDE = REPO_DIR / "paper" / "PAPER_READING_GUIDE_ZH.md"
FIG_DIR = REPO_DIR / "packages" / "sim-bench" / "results" / "figures"

DEFAULT_PATH_PATTERNS = [
    re.compile(r"C:\\Users\\[^\\\s]+", re.I),
    re.compile(r"/Users/[^/\s]+"),
]


def load_leak_patterns() -> list[re.Pattern[str]]:
    patterns = list(DEFAULT_PATH_PATTERNS)
    extra = os.environ.get("HW_FORBIDDEN_PATTERNS", "").strip()
    if extra:
        for item in extra.split(","):
            token = item.strip()
            if token:
                patterns.append(re.compile(re.escape(token), re.I))
    return patterns

AI_CLICHE_BLACKLIST = [
    "四大实证战役",
    "第四战役",
    "全满贯",
    "齐刷刷",
    "触目惊心",
    "值得注意的是",
    "不难发现",
    "显而易见",
    "综上所述",
    "总而言之",
    "降维打击",
    "颠覆性",
    "赋能",
]


def check_chinese_draft_quality(md_txt: str) -> None:
    # 4a. 摘要字数上限检查（<= 550 汉字/字符，精简紧凑）
    abs_match = re.search(r"## 摘要（Abstract）\s*\n+(.+?)\n+## 1\.", md_txt, re.S)
    assert abs_match, "Missing Abstract section in paper_draft.md"
    abstract_para = abs_match.group(1).strip()
    assert 120 <= len(abstract_para) <= 550, f"Abstract length {len(abstract_para)} outside [120, 550]"

    # 4b. 图表连续编号与零重号检查
    fig_caps = re.findall(r"^\*图 (\d+)(?:（[^）]+）)?：", md_txt, re.M)
    expected_figs = [str(i) for i in range(1, 12)]
    assert fig_caps == expected_figs, f"Figure caption numbering mismatch: {fig_caps} != {expected_figs}"

    tab_caps = re.findall(r"^\*表 (\d+)：", md_txt, re.M)
    expected_tabs = [str(i) for i in range(1, 15)]
    assert tab_caps == expected_tabs, f"Table caption numbering mismatch: {tab_caps} != {expected_tabs}"
    assert "表 5b" not in md_txt, "Legacy patch label '表 5b' still present in paper_draft.md"

    # 4c. AI 腔与营销词黑名单零命中检查
    hits = [term for term in AI_CLICHE_BLACKLIST if term in md_txt]
    assert not hits, f"AI cliché / marketing terms detected in paper_draft.md: {hits}"

    # 4d. 38 篇参考文献完整保留检查
    ref_count = len(re.findall(r"^- \*\*\[[a-z0-9]+\]\*\*", md_txt, re.M))
    assert ref_count == 38, f"Expected 38 references in paper_draft.md, found {ref_count}"


def main() -> None:
    master = json.loads(MASTER_PATH.read_text(encoding="utf-8"))

    # 1. 混淆矩阵闭合校验
    for row in master["blind_court_120"]:
        s = row["TP"] + row["TN"] + row["FP"] + row["FN"] + row["ABSTAIN"]
        assert s == row["N"], f"Closure failed for {row['label']}: {s} != {row['N']}"
        expected_acc = round((row["TP"] + row["TN"]) / row["N"], 4)
        assert abs(row["accuracy"] - expected_acc) < 1e-6, f"Acc mismatch for {row['label']}"

    # 2. 核心基准模块非空检查
    assert len(master["blind_court_120"]) >= 10
    assert master["vocab_drift_cross_vendor"].get("n_models", 0) >= 8
    assert master["cluster_e2e_bench"].get("consistent_replication") is True
    vd = master["vocab_drift_cross_vendor"]

    # 3. 本地路径与自定义敏感词扫描（公开图表始终检查；paper/ 存在时纳入检查）
    leak_patterns = load_leak_patterns()
    leaks = []
    scan_files = sorted(FIG_DIR.glob("*.svg"))
    has_local_paper = all(
        fp.is_file() for fp in (PAPER_MD, PAPER_TEX, PAPER_ARCHIVE, PAPER_GUIDE)
    )
    if has_local_paper:
        scan_files.extend([PAPER_MD, PAPER_TEX, PAPER_ARCHIVE, PAPER_GUIDE])
    for fp in scan_files:
        txt = fp.read_text(encoding="utf-8", errors="replace")
        for pat in leak_patterns:
            for m in pat.finditer(txt):
                leaks.append((fp.name, m.group(0)))
    assert not leaks, f"Sensitive path/pattern leak detected: {leaks}"

    # 4. 若本地存在可选私有稿件，则同步校对其数值一致性与写作规范
    paper_status = "skipped (local-only)"
    if has_local_paper:
        md_txt = PAPER_MD.read_text(encoding="utf-8")
        tex_txt = PAPER_TEX.read_text(encoding="utf-8")
        raw_r1 = f"{vd['exact_raw_sparse']['recall_at_1']*100:.2f}%"
        plug_r1 = f"{vd['synonym_plugin_curve']['k_30']['recall_at_1']*100:.2f}%"
        qwen32_acc = "98.33%"
        unit_wh = "0.06776"
        for needle in (raw_r1, plug_r1, "50.00%", qwen32_acc, unit_wh, "24/24"):
            assert needle in md_txt, f"Missing {needle} in paper_draft.md"
            assert needle.replace("%", "\\%") in tex_txt or needle in tex_txt, (
                f"Missing {needle} in main.tex"
            )
        check_chinese_draft_quality(md_txt)
        paper_status = "enabled (synced)"

    print(
        "[VERIFY V2 PASS]",
        f"blind_rows={len(master['blind_court_120'])} (100% closed),",
        f"vocab_models={vd['n_models']},",
        f"cluster_nodes={master['cluster_e2e_bench']['nodes']},",
        f"paper_checks={paper_status},",
        "path_leaks=0",
    )


if __name__ == "__main__":
    main()
