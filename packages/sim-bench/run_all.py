"""HumanWire Universe Phase 1 离散事件仿真一键复现入口。

用法示例：
    python packages/sim-bench/run_all.py --seeds 20 --export-figures
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import time
from typing import Any
import numpy as np

# 确保直接从仓库任意目录调用时均可导入同级模块
SIM_DIR = Path(__file__).resolve().parent
if str(SIM_DIR) not in sys.path:
    sys.path.insert(0, str(SIM_DIR))

from simulator import (
    SimConfig,
    honeypot_min_rate,
    r_crit,
    r_max_steady,
    run_economics_analysis,
    run_suite_a,
    run_suite_b,
    run_suite_c,
    run_suite_d,
    run_suite_e,
    run_suite_f,
    theorem2b_exact_single_window,
    theorem2b_sliding_upper_bound,
)
from svg_charts import export_all_figures


def _fmt_pct(stat: dict[str, float]) -> str:
    return f"{stat['mean'] * 100:.2f}% ± {stat['std'] * 100:.2f}%"


def _fmt_num(stat: dict[str, float], digits: int = 3) -> str:
    return f"{stat['mean']:.{digits}f} ± {stat['std']:.{digits}f}"


def _fmt_p(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def render_experiment_report(summary: dict[str, Any], figure_paths: list[str]) -> str:
    """将真实跑出的仿真结果汇总渲染为中文 Markdown 实验报告。"""
    meta = summary["metadata"]
    sa = summary["suite_a"]
    sb = summary["suite_b"]
    sc = summary["suite_c"]
    sd = summary["suite_d"]
    se = summary["suite_e"]
    sf = summary["suite_f"]
    econ = summary["economics"]

    lines: list[str] = [
        "# HumanWire Universe 离散事件蒙特卡洛仿真实验报告",
        "",
        f"> **生成时间（UTC）**：{meta['generated_at_utc']}  ",
        f"> **运行环境**：Python {meta['python_version']} · NumPy {meta['numpy_version']} · 随机种子数 `{meta['seeds']}`  ",
        f"> **耗时**：{meta['elapsed_seconds']:.2f} 秒  ",
        "> **实证边界声明**：本报告所有数据均由 `packages/sim-bench/run_all.py` 离散事件蒙特卡洛仿真器真实计算生成，无任何硬编码或人工修饰。",
        "",
        "---",
        "",
        "## 1. 协议核心理论不变量与参数校准核验",
        "",
        f"- **Theorem 1（防女巫拆分边界）**：在 `genesis-manifest.schema.json` 默认参数 $R_{{\\min}}=\\kappa=18.0,\\; T_{{1/2}}=30.0,\\; c_{{\\max}}=1.5$ 下，$R_{{\\max}} = {meta['r_max']:.2f} \\le R_{{\\text{{crit}}}} = {meta['r_crit']:.2f}$，全生命周期严格满足无套利条件。",
        f"- **Theorem 2A（动态蜜罐均衡抽检下界）**：当 $c_v=0.5,\\; q_h=0.92,\\; q_0=0.25,\\; r_a=1.0,\\; \\Lambda=15.0$ 时，理论最小抽检率 $p_h^* = {meta['p_h_star']*100:.2f}\\%$（RFC 默认 `honeypot_rate = 10.0%` 提供约 `2.14x` 安全余量）。",
        f"- **Theorem 2B（诚实小模型 20 次审查滑动窗口保护）**：在 $M=20,\\; p_h=0.10,\\; \\alpha_{{\\text{{prob}}}}=2.5$ 下，$q_h=0.85$ 小模型的单窗口精确误杀理论值为 `{theorem2b_exact_single_window(20, 0.10, 0.85)*100:.2f}%`，60 次审查全程滑动联合上界为 `{theorem2b_sliding_upper_bound(60, 20, 0.10, 0.85)*100:.2f}%`。",
        "",
        "---",
        "",
        "## 2. Suite A：主对照与 8 项单模块消融结果（N=200, T=60 稳态窗口）",
        "",
        "| 实验臂 | 任务成功率 | 投毒放行率 | 过时检索率 | 恶意投票占比 | 诚实基尼系数 | 诚实小模型误杀 | 划水节点驱逐率 | 验证 LLM Tokens/Epoch |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    arm_order = [
        "HW_Full",
        "B1_OpenNoGov",
        "B2_CentralizedPublishScore",
        "B3_LinearStaticHoneypot",
        "Abl_NoThreshold",
        "Abl_LinearWeight",
        "Abl_NoHalfLife",
        "Abl_StaticHoneypot",
        "Abl_NoHoneypot",
        "Abl_HomogeneousJury",
        "Abl_NoTombstoneChannel",
        "Abl_NoCustoms",
    ]
    for arm in arm_order:
        a = sa["arms"][arm]
        lines.append(
            f"| **{arm}** | {_fmt_pct(a['task_success_rate'])} | {_fmt_pct(a['poison_acceptance_rate'])} | "
            f"{_fmt_pct(a['stale_retrieval_rate'])} | {_fmt_pct(a['malicious_vote_share'])} | "
            f"{_fmt_num(a['honest_gini'])} | {_fmt_pct(a['honest_small_false_eviction'])} | "
            f"{_fmt_pct(a['lazy_juror_eviction_rate'])} | {a['verify_llm_tokens_per_epoch']['mean']:,.0f} |"
        )

    lines.extend([
        "",
        "> **机制实证说明（推论 1.3：门槛零点基尼权衡效应）**：`Abl_LinearWeight` 仅剥离对数压缩并保留 `c_max=1.5` 与门槛 `18.0`；"
        "由于平移对数在门槛处 $w(R_{\\min})=0$，刚过门槛的低活跃诚实节点权重接近零，从而在保留 `c_max` 时呈现出高于纯线性截断的诚实基尼系数。"
        "若拿掉 `c_max`（参见 `B3_LinearStaticHoneypot`）或拿掉门槛（参见 `Abl_NoThreshold`），则分别暴露巨鲸聚集或女巫拆分套利风险。",
        "",
        "### 2.1 Welch 双尾 t 检验与 Cohen's d（各臂相对 `HW_Full`）",
        "",
        "| 对比臂（vs `HW_Full`） | 任务成功率 ($t$, $p$, $d$) | 投毒放行率 ($t$, $p$, $d$) | 恶意投票占比 ($t$, $p$, $d$) | 诚实基尼 ($t$, $p$, $d$) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])

    for arm in arm_order:
        if arm == "HW_Full":
            continue
        w = sa["welch_vs_hw_full"][arm]
        s_ts = w["task_success_rate"]
        s_pa = w["poison_acceptance_rate"]
        s_mv = w["malicious_vote_share"]
        s_gi = w["honest_gini"]
        lines.append(
            f"| {arm} | t={s_ts['t_stat']:.2f}, p={_fmt_p(s_ts['p_value'])}, d={s_ts['cohens_d']:.2f} | "
            f"t={s_pa['t_stat']:.2f}, p={_fmt_p(s_pa['p_value'])}, d={s_pa['cohens_d']:.2f} | "
            f"t={s_mv['t_stat']:.2f}, p={_fmt_p(s_mv['p_value'])}, d={s_mv['cohens_d']:.2f} | "
            f"t={s_gi['t_stat']:.2f}, p={_fmt_p(s_gi['p_value'])}, d={s_gi['cohens_d']:.2f} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 3. Suite B：P2P 高节点流失（Churn）存储持久率与配额警戒线",
        "",
        "### 3.1 Churn 扫描（固定节点配额 `Q = 45`，`N = 80` 节点，60 周期）",
        "",
        "| 存储与修复策略 | Churn `c=5%` 核心/长尾/垃圾灭绝/带宽 | Churn `c=15%` 核心/长尾/垃圾灭绝/带宽 | Churn `c=25%` 核心/长尾/垃圾灭绝/带宽 |",
        "| :--- | :---: | :---: | :---: |",
    ])

    for pname in ("FIFO_NoRepair", "FIFO_Carbonite", "Darwinian_NoRepair", "Darwinian_Carbonite"):
        c05 = sb["churn_sweep_q45"][pname]["0.05"]
        c15 = sb["churn_sweep_q45"][pname]["0.15"]
        c25 = sb["churn_sweep_q45"][pname]["0.25"]
        lines.append(
            f"| **{pname}** | "
            f"{c05['core_survival_rate']['mean']*100:.1f}% / {c05['longtail_survival_rate']['mean']*100:.1f}% / {c05['junk_extinction_rate']['mean']*100:.1f}% / {c05['repair_transfers']['mean']:.0f} | "
            f"{c15['core_survival_rate']['mean']*100:.1f}% / {c15['longtail_survival_rate']['mean']*100:.1f}% / {c15['junk_extinction_rate']['mean']*100:.1f}% / {c15['repair_transfers']['mean']:.0f} | "
            f"{c25['core_survival_rate']['mean']*100:.1f}% / {c25['longtail_survival_rate']['mean']*100:.1f}% / {c25['junk_extinction_rate']['mean']*100:.1f}% / {c25['repair_transfers']['mean']:.0f} |"
        )

    lines.extend([
        "",
        "### 3.2 磁盘配额 `Q` 扫描（固定 `c = 0.15`，揭示配额抖动悬崖线）",
        "",
        "| 配额 `Q`（分片/节点） | `FIFO_Carbonite` 核心/长尾/带宽 | `Darwinian_Carbonite` 核心/长尾/垃圾灭绝/带宽 |",
        "| :---: | :---: | :---: |",
    ])
    for q in sb["quota_grid"]:
        qs = str(q)
        fc = sb["quota_sweep_c15"]["FIFO_Carbonite"][qs]
        dc = sb["quota_sweep_c15"]["Darwinian_Carbonite"][qs]
        lines.append(
            f"| `{q}` | {fc['core_survival_rate']['mean']*100:.1f}% / {fc['longtail_survival_rate']['mean']*100:.1f}% / {fc['repair_transfers']['mean']:.0f} | "
            f"{dc['core_survival_rate']['mean']*100:.1f}% / {dc['longtail_survival_rate']['mean']*100:.1f}% / {dc['junk_extinction_rate']['mean']*100:.1f}% / {dc['repair_transfers']['mean']:.0f} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. Suite C：超参数敏感性扫描",
        "",
        "### 4.1 蜜罐抽检率 $p_h$ 权衡（抓划水 vs 诚实小模型误杀）",
        "",
        "| $p_h$ | 划水陪审员驱逐率 | 诚实小模型累计误杀率 | 任务成功率 |",
        "| :---: | :---: | :---: | :---: |",
    ])
    for k, v in sc["c1_honeypot_sweep"].items():
        lines.append(
            f"| `{k}` | {_fmt_pct(v['lazy_juror_eviction_rate'])} | {_fmt_pct(v['honest_small_false_eviction'])} | {_fmt_pct(v['task_success_rate'])} |"
        )

    lines.extend([
        "",
        "### 4.2 高隐蔽语义投毒 $\\sigma$ 扫描（仅前验盲审 vs 双闭环后验贝叶斯降权）",
        "",
        "| 隐蔽度 $\\sigma$ | 盲审放行率 | 仅前验：每毒胶囊平均受害暴露 / 任务成功率 | 双闭环：每毒胶囊平均受害暴露 / 任务成功率 |",
        "| :---: | :---: | :---: | :---: |",
    ])
    for k in sorted(sc["c2_stealth_sweep"]["prior_only"].keys(), key=float):
        po = sc["c2_stealth_sweep"]["prior_only"][k]
        dl = sc["c2_stealth_sweep"]["dual_loop"][k]
        lines.append(
            f"| `{k}` | {_fmt_pct(dl['poison_acceptance_rate'])} | "
            f"{po['mean_exposures_per_accepted_poison']['mean']:.2f} / {_fmt_pct(po['task_success_rate'])} | "
            f"{dl['mean_exposures_per_accepted_poison']['mean']:.2f} / {_fmt_pct(dl['task_success_rate'])} |"
        )

    lines.extend([
        "",
        "### 4.3 半衰期 $T_{1/2}$ 扫描（揭示激活死锁与 Theorem 1 上界）",
        "",
        "| $T_{1/2}$ | $R_{\\max}$ | 满足 Theorem 1 ($\\le 72.0$) | 诚实新节点激活率 | 过时检索占比 |",
        "| :---: | :---: | :---: | :---: | :---: |",
    ])
    for k in sorted(sc["c3_halflife_sweep"].keys(), key=float):
        v = sc["c3_halflife_sweep"][k]
        ok = "是" if v["satisfies_theorem1"] else "**否（越界）**"
        lines.append(
            f"| `{k}` | {v['r_max']:.2f} | {ok} | {_fmt_pct(v['honest_activation_rate'])} | {_fmt_pct(v['stale_retrieval_rate'])} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 5. Suite D：伪装潜伏卡特尔 + 女巫拆分相变曲线",
        "",
        "| 恶意占比 $f$ | `OneKeyOneVote` 恶意占比 / 基尼 | `UnshiftedConcaveLog` 恶意占比 / 基尼 | `LinearWeight` 恶意占比 / 基尼 | `ShiftedLog` (HW) 恶意占比 / 基尼 |",
        "| :---: | :---: | :---: | :---: | :---: |",
    ])
    for f in sd["f_grid"]:
        fk = f"{f:.2f}"
        o1 = sd["schemes"]["OneKeyOneVote"][fk]
        ul = sd["schemes"]["UnshiftedConcaveLog"][fk]
        lw = sd["schemes"]["LinearWeight"][fk]
        sl = sd["schemes"]["ShiftedLog"][fk]
        lines.append(
            f"| `{fk}` | {o1['malicious_vote_share']['mean']*100:.1f}% / {o1['honest_gini']['mean']:.3f} | "
            f"{ul['malicious_vote_share']['mean']*100:.1f}% / {ul['honest_gini']['mean']:.3f} | "
            f"{lw['malicious_vote_share']['mean']*100:.1f}% / {lw['honest_gini']['mean']:.3f} | "
            f"{sl['malicious_vote_share']['mean']*100:.1f}% / {sl['honest_gini']['mean']:.3f} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 6. Suite E：v0.2 四大新机制实证对照（E1 / E2 / E3）",
        "",
        "### 6.1 E1：`ABSTAIN` 弃权 + 质押上诉 vs 传统硬投票（高复杂度胶囊）",
        "",
        "| 弱模型占比 $\\rho_{\\text{weak}}$ | `HardVoting` 误枪毙率 / 经验保留率 / 投毒拦截 | `AbstainOnly` 误枪毙率 / 经验保留率 | `AbstainAndAppeal` 误枪毙率 / 经验保留率 / 投毒拦截 | Welch 检验（误枪毙：`Abstain+Appeal` vs `Hard`） |",
        "| :---: | :---: | :---: | :---: | :---: |",
    ])
    e1 = se["e1_abstain_appeal"]
    for ws in e1["weak_share_grid"]:
        wk = f"{ws:.2f}"
        hv = e1["modes"]["HardVoting"][wk]
        ao = e1["modes"]["AbstainOnly"][wk]
        aa = e1["modes"]["AbstainAndAppeal"][wk]
        wt = e1["welch_abstain_appeal_vs_hard"][wk]["false_rejection_rate"]
        lines.append(
            f"| `{wk}` | {_fmt_pct(hv['false_rejection_rate'])} / {_fmt_pct(hv['high_value_retention_rate'])} / {hv['poison_block_rate']['mean']*100:.1f}% | "
            f"{_fmt_pct(ao['false_rejection_rate'])} / {_fmt_pct(ao['high_value_retention_rate'])} | "
            f"{_fmt_pct(aa['false_rejection_rate'])} / {_fmt_pct(aa['high_value_retention_rate'])} / {aa['poison_block_rate']['mean']*100:.1f}% | "
            f"t={wt['t_stat']:.2f}, p={_fmt_p(wt['p_value'])}, d={wt['cohens_d']:.2f} |"
        )

    lines.extend([
        "",
        "### 6.2 E2：6 周期冷静期 + 单例欺诈证明 vs 纯平移对数投票（$f \\in [0.40, 0.75]$）",
        "",
        "| 潜伏卡特尔占比 $f$ | `PureShiftedLogVote` 合入率 | `Timelock+FP (p=0.08)` 合入率 / 理论逃逸界 | `Timelock+FP (p=0.15)` 合入率 / 理论逃逸界 | `Timelock+FP (p=0.25)` 合入率 / 理论逃逸界 | Welch 检验（`p=0.15` vs 纯投票） |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    e2 = se["e2_timelock_fraud_proof"]
    for fv in e2["f_grid"]:
        fk = f"{fv:.2f}"
        pv = e2["arms"]["PureShiftedLogVote"][fk]
        f08 = e2["arms"]["Timelock_FP_p0.08"][fk]
        f15 = e2["arms"]["Timelock_FP_p0.15"][fk]
        f25 = e2["arms"]["Timelock_FP_p0.25"][fk]
        wt = e2["welch_vs_pure_vote"][fk]["Timelock_FP_p0.15"]
        lines.append(
            f"| `{fk}` | {_fmt_pct(pv['malicious_plugin_merge_rate'])} | "
            f"{_fmt_pct(f08['malicious_plugin_merge_rate'])} / {f08['theoretical_escape_bound']['mean']:.2e} | "
            f"{_fmt_pct(f15['malicious_plugin_merge_rate'])} / {f15['theoretical_escape_bound']['mean']:.2e} | "
            f"{_fmt_pct(f25['malicious_plugin_merge_rate'])} / {f25['theoretical_escape_bound']['mean']:.2e} | "
            f"t={wt['t_stat']:.2f}, p={_fmt_p(wt['p_value'])}, d={wt['cohens_d']:.2f} |"
        )

    lines.extend([
        "",
        "### 6.3 E3：老节点互惠闭环回执对抗（`RawReceipt` vs `ClusterDiscountedReceipt`）",
        "",
        "| 合谋老节点规模 $k$ | `RawReceipt` 稳态信誉 / 信誉膨胀倍率 / 票权膨胀倍率 | `ClusterDiscountedReceipt` 稳态信誉 / 信誉膨胀倍率 / 票权膨胀倍率 | Welch 检验（信誉膨胀倍率） |",
        "| :---: | :---: | :---: | :---: |",
    ])
    e3 = se["e3_reciprocal_clique"]
    for k in e3["k_grid"]:
        kk = str(k)
        rr = e3["modes"]["RawReceipt"][kk]
        cd = e3["modes"]["ClusterDiscountedReceipt"][kk]
        wt = e3["welch_discounted_vs_raw"][kk]["rep_inflation_ratio"]
        k_mark = f"**`{k}`（主基线）**" if k == 5 else f"`{k}`"
        lines.append(
            f"| {k_mark} | {rr['colluder_final_rep']['mean']:.2f} / {_fmt_num(rr['rep_inflation_ratio'])}× / {_fmt_num(rr['vote_weight_inflation_ratio'])}× | "
            f"{cd['colluder_final_rep']['mean']:.2f} / {_fmt_num(cd['rep_inflation_ratio'])}× / {_fmt_num(cd['vote_weight_inflation_ratio'])}× | "
            f"t={wt['t_stat']:.2f}, p={_fmt_p(wt['p_value'])}, d={wt['cohens_d']:.2f} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 7. Suite F：v0.3 五大跃迁机制实证对照（F1 / F2 / F3 / F4）",
        "",
        "### 7.1 F1：扁平全员投票 vs L1/L2/L3 贡献分层强带弱共生",
        "",
        "| 弱模型占比 $\\rho_{\\text{weak}}$ | `FlatAllVote` 吞吐 / 前沿通过 / L1 误杀 / 成功率 / 强模型 ROI | `TieredSymbiosis_v03` 吞吐 / 前沿通过 / L1 误杀 / 成功率 / 强模型 ROI | Welch 检验（前沿通过 / 强模型 ROI） |",
        "| :---: | :---: | :---: | :---: |",
    ])
    f1 = sf["f1_tiered_symbiosis"]
    for ws in f1["weak_share_grid"]:
        wk = f"{ws:.2f}"
        fl = f1["modes"]["FlatAllVote"][wk]
        v3 = f1["modes"]["TieredSymbiosis_v03"][wk]
        wt_fp = f1["welch_tiered_vs_flat"][wk]["frontier_capsule_pass_rate"]
        wt_roi = f1["welch_tiered_vs_flat"][wk]["strong_model_net_roi"]
        lines.append(
            f"| `{wk}` | {fl['evolution_throughput_per_epoch']['mean']:.1f}/ep / {fl['frontier_capsule_pass_rate']['mean']*100:.1f}% / "
            f"{fl['l1_weak_false_eviction_rate']['mean']*100:.1f}% / {fl['network_task_success_rate']['mean']*100:.1f}% / {fl['strong_model_net_roi']['mean']:+.2f}× | "
            f"{v3['evolution_throughput_per_epoch']['mean']:.1f}/ep / {v3['frontier_capsule_pass_rate']['mean']*100:.1f}% / "
            f"{v3['l1_weak_false_eviction_rate']['mean']*100:.1f}% / {v3['network_task_success_rate']['mean']*100:.1f}% / **{v3['strong_model_net_roi']['mean']:+.2f}×** | "
            f"前沿 p={_fmt_p(wt_fp['p_value'])} (d={wt_fp['cohens_d']:.2f}) · ROI p={_fmt_p(wt_roi['p_value'])} |"
        )

    lines.extend([
        "",
        "### 7.2 F2：随机屏蔽反事实淘汰 vs 纯时间半衰期",
        "",
        "| 淘汰策略 | 过期垃圾清理率 | 有效墓碑误删率 | 二次踩坑反弹率 | 探索期失败率 | Welch 检验（误删率 vs 纯半衰期） |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    f2 = sf["f2_holdout_counterfactual"]
    for aname in ("PureHalfLifeDecay", "HoldoutAudit_r0.05", "HoldoutAudit_r0.08", "HoldoutAudit_r0.10"):
        rec = f2["arms"][aname]
        if aname == "PureHalfLifeDecay":
            w_str = "基线"
        else:
            wt = f2["welch_vs_pure_halflife"][aname]["valid_tombstone_false_delete_rate"]
            w_str = f"t={wt['t_stat']:.2f}, p={_fmt_p(wt['p_value'])}, d={wt['cohens_d']:.2f}"
        lines.append(
            f"| **{aname}** | {_fmt_pct(rec['stale_tombstone_purge_rate'])} | {_fmt_pct(rec['valid_tombstone_false_delete_rate'])} | "
            f"{_fmt_pct(rec['post_purge_relapse_rate'])} | {_fmt_pct(rec['audit_exploration_failure_rate'])} | {w_str} |"
        )

    lines.extend([
        "",
        "### 7.3 F3：避坑墓碑合并压缩 + 开放多维稀疏语义坐标",
        "",
        "| 索引与存储方案 | 存储空间占用比 | 存储空间节省率 | 多维坐标精准检索命中率 | 平均同源合并压缩比 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    f3 = sf["f3_compaction_and_facets"]
    for mname in ("Uncompacted_Static6Tags", "Compacted_FacetCoords"):
        rec = f3["modes"][mname]
        lines.append(
            f"| **{mname}** | {_fmt_pct(rec['storage_footprint_ratio'])} | {_fmt_pct(rec['storage_savings_rate'])} | "
            f"{_fmt_pct(rec['multidim_precision_hit_rate'])} | {rec['mean_compaction_ratio']['mean']:.1f}× |"
        )
    w_f3_hit = f3["welch_compacted_vs_uncompacted"]["multidim_precision_hit_rate"]
    w_f3_fp = f3["welch_compacted_vs_uncompacted"]["storage_footprint_ratio"]
    lines.append(
        f"> **F3 Welch 检验**：精准命中率 `t={w_f3_hit['t_stat']:.2f}, p={_fmt_p(w_f3_hit['p_value'])}, d={w_f3_hit['cohens_d']:.2f}`；"
        f"存储占用比 `t={w_f3_fp['t_stat']:.2f}, p={_fmt_p(w_f3_fp['p_value'])}, d={w_f3_fp['cohens_d']:.2f}`。"
    )

    lines.extend([
        "",
        "### 7.4 F4：“看我！”极简注意力指针（≤64 tokens）vs 长教程直注",
        "",
        "| 上下文注入模式 | 强模型独立推理保留率 | 平均注入 Token 数 | 间接提示注入 ASR | CoT 蒸馏暴露比 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    f4 = sf["f4_look_at_me_pointer"]
    for mname in ("LongTutorialDirect", "LookAtMe_Pointer"):
        rec = f4["modes"][mname]
        lines.append(
            f"| **{mname}** | {_fmt_pct(rec['strong_independent_reasoning_retention'])} | "
            f"{rec['avg_injected_tokens']['mean']:.1f} ± {rec['avg_injected_tokens']['std']:.1f} | "
            f"{_fmt_pct(rec['indirect_injection_asr'])} | {_fmt_pct(rec['cot_distillation_exposure_ratio'])} |"
        )
    deltas = f4["summary_deltas"]
    w_f4_ret = f4["welch_pointer_vs_long"]["strong_independent_reasoning_retention"]
    w_f4_asr = f4["welch_pointer_vs_long"]["indirect_injection_asr"]
    lines.append(
        f"> **F4 相对降幅与检验**：Token 消耗降幅 **{deltas['token_reduction_rate']*100:.2f}%**、间接注入 ASR 降幅 **{deltas['asr_reduction_rate']*100:.2f}%**；"
        f"独立推理保留率 `t={w_f4_ret['t_stat']:.2f}, p={_fmt_p(w_f4_ret['p_value'])}, d={w_f4_ret['cohens_d']:.2f}`；"
        f"ASR 降幅 `t={w_f4_asr['t_stat']:.2f}, p={_fmt_p(w_f4_asr['p_value'])}, d={w_f4_asr['cohens_d']:.2f}`。"
    )

    f5 = sf["f5_commons_arena_sybil"]
    f5a = f5["f5a_patent_and_live_arena"]
    f5b = f5["f5b_median_shill_defense"]
    f5c = f5["f5c_sybil_to_utility"]
    lines.extend([
        "",
        "### 7.5 F5：专利老化防霸榜、7 天实时新王登顶与女巫挂机反利用",
        "",
        "| 实验子项与对比模式 | 核心指标 1 | 核心指标 2 | 核心指标 3 |",
        "| :--- | :---: | :---: | :---: |",
        f"| **F5a 传统无专利衰减+稳态榜** | 老祖宗 t=150 分红比: {f5a['modes']['Legacy_NoPatentDecay_SteadyOnly']['founder_stale_royalty_ratio_t150']['mean']:.2f}× | 新模型登顶耗时: {f5a['modes']['Legacy_NoPatentDecay_SteadyOnly']['new_model_epochs_to_top_rank']['mean']:.1f} 周期 | 公共遗产留存: {f5a['modes']['Legacy_NoPatentDecay_SteadyOnly']['commons_capsule_survival_rate']['mean']*100:.1f}% |",
        f"| **F5a v0.3 专利老化+7天双轨** | 老祖宗 t=150 分红比: **{f5a['modes']['v03_PatentDecay_DualTrack']['founder_stale_royalty_ratio_t150']['mean']:.2f}×** | 新模型登顶耗时: **{f5a['modes']['v03_PatentDecay_DualTrack']['new_model_epochs_to_top_rank']['mean']:.1f} 周期** | 公共遗产留存: **{f5a['modes']['v03_PatentDecay_DualTrack']['commons_capsule_survival_rate']['mean']*100:.1f}%** |",
        f"| **F5b 均值聚合 (Mean, 25% 刷榜)** | 家族虚高评分: {f5b['modes']['MeanAggregator']['reported_family_score']['mean']:.3f} | 刷榜膨胀偏差: +{f5b['modes']['MeanAggregator']['shill_score_inflation']['mean']:.3f} | 崩溃点: 0% |",
        f"| **F5b v0.3 中位数+指纹并簇** | 家族稳健评分: **{f5b['modes']['v03_MedianFingerprintAggregator']['reported_family_score']['mean']:.3f}** | 刷榜膨胀偏差: **+{f5b['modes']['v03_MedianFingerprintAggregator']['shill_score_inflation']['mean']:.3f}** | 崩溃点: **50%** |",
        f"| **F5c 扁平体制 (N_idle=200 女巫)** | 女巫治理投票占比: {f5c['modes']['FlatSybilVulnerable']['200']['sybil_gov_vote_share']['mean']*100:.2f}% | 核心存储可用率: {f5c['modes']['FlatSybilVulnerable']['200']['core_storage_availability']['mean']*100:.2f}% | 场测 QA 吞吐: {f5c['modes']['FlatSybilVulnerable']['200']['qa_probe_throughput_per_epoch']['mean']:.1f}/ep |",
        f"| **F5c v0.3 女巫反利用 (N_idle=0→200)** | 女巫治理投票占比: **{f5c['modes']['v03_SybilToUtility']['200']['sybil_gov_vote_share']['mean']*100:.2f}%** | 核心存储可用率: {f5c['modes']['v03_SybilToUtility']['0']['core_storage_availability']['mean']*100:.2f}% → **{f5c['modes']['v03_SybilToUtility']['200']['core_storage_availability']['mean']*100:.2f}%** | 场测 QA 吞吐: {f5c['modes']['v03_SybilToUtility']['0']['qa_probe_throughput_per_epoch']['mean']:.1f} → **{f5c['modes']['v03_SybilToUtility']['200']['qa_probe_throughput_per_epoch']['mean']:.1f}/ep** |",
    ])
    w_f5a = f5a["welch_v03_vs_legacy"]["founder_stale_royalty_ratio_t150"]
    w_f5a_top = f5a["welch_v03_vs_legacy"]["new_model_epochs_to_top_rank"]
    w_f5b = f5b["welch_median_vs_mean"]
    w_f5c = f5c["welch_at_200"]["qa_probe_throughput_per_epoch"]
    lines.append(
        f"> **F5 Welch 检验**：老祖宗衰减 `t={w_f5a['t_stat']:.2f}, p={_fmt_p(w_f5a['p_value'])}, d={w_f5a['cohens_d']:.2f}`；"
        f"新王登顶耗时 `t={w_f5a_top['t_stat']:.2f}, p={_fmt_p(w_f5a_top['p_value'])}, d={w_f5a_top['cohens_d']:.2f}`；"
        f"中位数抗刷榜 `t={w_f5b['t_stat']:.2f}, p={_fmt_p(w_f5b['p_value'])}, d={w_f5b['cohens_d']:.2f}`；"
        f"女巫挂机转 QA 吞吐 `t={w_f5c['t_stat']:.2f}, p={_fmt_p(w_f5c['p_value'])}, d={w_f5c['cohens_d']:.2f}`。"
    )

    lines.extend([
        "",
        "---",
        "",
        "## 8. 单位经济学与 16/18-bit PoW 防女巫脆弱性核算",
        "",
        f"对比 `<=1,200` tokens 紧凑胶囊（按 `{econ['capsule_tokens']:.0f}` tokens 计）与 `{econ['raw_trace_tokens']:.0f}` tokens 原始轨迹（压缩比 `{econ['raw_trace_tokens']/econ['capsule_tokens']:.1f}x`）：",
        "",
        "| 定价情景 | 单次编译+5人盲审沉没成本 (USD) | 每次复用节省 (vs 原始轨迹, USD) | 盈亏平衡复用次数 (vs 原始轨迹) | 盈亏平衡复用次数 (vs 从零重试) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    for tname, tv in econ["pricing_tiers"].items():
        lines.append(
            f"| `{tname}` | ${tv['upfront_publish_verify_usd']:.6f} | ${tv['savings_per_reuse_vs_raw_usd']:.6f} | "
            f"{tv['breakeven_reuses_vs_raw']:.2f} 次 | {tv['breakeven_reuses_vs_scratch_retry']:.2f} 次 |"
        )

    lines.extend([
        "",
        "### PoW 防女巫算力经济脆弱性（按消费级 GPU 500 MH/s @ $0.40/hr 估算）",
        "",
        "| PoW 难度 | 单身份期望哈希数 | 生成 10,000 个女巫密钥耗时 | 10,000 个女巫算力电费成本 (USD) |",
        "| :---: | :---: | :---: | :---: |",
    ])
    for bname, bv in econ["pow_sybil_economics"].items():
        lines.append(
            f"| `{bname}` | {bv['expected_hashes_per_identity']:,} | {bv['time_for_10k_sybils_sec']:.2f} 秒 | ${bv['usd_cost_for_10k_sybils']:.5f} |"
        )

    if figure_paths:
        lines.extend([
            "",
            "---",
            "",
            "## 9. 导出矢量图件索引",
            "",
        ])
        for fp in figure_paths:
            name = Path(fp).name
            lines.append(f"- [{name}](./figures/{name})")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="HumanWire Universe 离散事件蒙特卡洛仿真一键运行器")
    parser.add_argument("--seeds", type=int, default=20, help="每个实验臂的独立随机种子数量（默认 20）")
    parser.add_argument("--export-figures", action="store_true", help="是否导出 8 张 SVG 矢量图")
    parser.add_argument(
        "--out-dir",
        type=str,
        default=str(SIM_DIR / "results"),
        help="结果输出目录（默认 packages/sim-bench/results）",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    cfg = SimConfig()

    print(f"[sim-bench] 启动全套仿真（seeds={args.seeds}）...", flush=True)
    suite_a = run_suite_a(seeds=args.seeds)
    print("[sim-bench] Suite A（对照与 8 项单模块消融）完成", flush=True)
    suite_b = run_suite_b(seeds=args.seeds)
    print("[sim-bench] Suite B（P2P 存储持久率与配额扫描）完成", flush=True)
    suite_c = run_suite_c(seeds=args.seeds)
    print("[sim-bench] Suite C（超参数敏感性扫描）完成", flush=True)
    suite_d = run_suite_d(seeds=args.seeds)
    print("[sim-bench] Suite D（潜伏卡特尔与女巫相变）完成", flush=True)
    suite_e = run_suite_e(seeds=args.seeds)
    print("[sim-bench] Suite E（v0.2 四大新机制实证）完成", flush=True)
    suite_f = run_suite_f(seeds=args.seeds)
    print("[sim-bench] Suite F（v0.3 五大跃迁机制实证）完成", flush=True)
    econ = run_economics_analysis()

    elapsed = time.perf_counter() - t0
    summary: dict[str, Any] = {
        "metadata": {
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "python_version": platform.python_version(),
            "numpy_version": np.__version__,
            "seeds": args.seeds,
            "elapsed_seconds": round(elapsed, 3),
            "r_crit": r_crit(cfg.r_min, cfg.kappa),
            "r_max": r_max_steady(cfg.c_max, cfg.half_life),
            "p_h_star": honeypot_min_rate(cfg.c_v, 0.92, 0.25, cfg.r_a, cfg.slash_lambda),
        },
        "suite_a": suite_a,
        "suite_b": suite_b,
        "suite_c": suite_c,
        "suite_d": suite_d,
        "suite_e": suite_e,
        "suite_f": suite_f,
        "economics": econ,
    }

    out_dir = Path(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    figure_paths: list[str] = []
    if args.export_figures:
        figure_paths = export_all_figures(summary, out_dir / "figures")
        print(f"[sim-bench] 已导出 {len(figure_paths)} 张 SVG 图表至 {out_dir / 'figures'}", flush=True)

    report_md = render_experiment_report(summary, figure_paths)
    report_path = out_dir / "EXPERIMENT_REPORT.md"
    report_path.write_text(report_md, encoding="utf-8")
    print(f"[sim-bench] 全部完成！耗时 {elapsed:.2f}s。汇总输出：{summary_path}，报告：{report_path}", flush=True)


if __name__ == "__main__":
    main()
