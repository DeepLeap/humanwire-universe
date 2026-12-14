"""HumanWire Universe 仿真器不变量与 G4 门禁验收测试套件。"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import numpy as np
import pytest

SIM_DIR = Path(__file__).resolve().parent
if str(SIM_DIR) not in sys.path:
    sys.path.insert(0, str(SIM_DIR))

from stats_utils import betainc, gini_coefficient, welch_ttest
import simulator as sim


def test_stats_utils_identities() -> None:
    """验证不完全 Beta、Welch t 检验与基尼系数的解析性质。"""
    for x in (0.1, 0.35, 0.75, 0.9):
        assert math.isclose(betainc(1.0, 1.0, x), x, rel_tol=1e-9, abs_tol=1e-9)
        assert math.isclose(betainc(2.5, 4.0, x) + betainc(4.0, 2.5, 1.0 - x), 1.0, abs_tol=1e-9)

    a = [10.0, 12.0, 11.0, 13.0, 9.0, 11.5]
    b = [6.0, 7.0, 5.5, 6.5, 8.0, 6.0]
    res = welch_ttest(a, b)
    assert res["t_stat"] > 5.0
    assert res["p_value"] < 0.001
    assert res["cohens_d"] > 2.5
    assert 5.0 <= res["df"] <= 10.0

    assert math.isclose(gini_coefficient([10.0, 10.0, 10.0, 10.0]), 0.0, abs_tol=1e-12)
    assert math.isclose(gini_coefficient([0.0, 0.0, 0.0, 100.0]), 0.75, abs_tol=1e-12)


def test_theorem1_nonuniform_sybil_split_resistance() -> None:
    """验证 Theorem 1：任意 k>=2 非均匀拆分在 R <= R_crit 下严格无套利，及参数越界特征。"""
    cfg = sim.SimConfig()
    rc = sim.r_crit(cfg.r_min, cfg.kappa)
    rm = sim.r_max_steady(cfg.c_max, cfg.half_life)
    assert math.isclose(rc, 72.0, rel_tol=1e-9)
    assert rm <= rc

    rng = np.random.default_rng(42)
    for r_total in np.linspace(cfg.r_min, rc - 1e-6, 15):
        w_single = sim.voting_weight(float(r_total), 20, mode="shifted_log", r_min=cfg.r_min, kappa=cfg.kappa, tau_min=cfg.tau_min)
        for k in (2, 3, 4, 5):
            # 均匀拆分
            w_uniform = k * sim.voting_weight(float(r_total) / k, 20, mode="shifted_log", r_min=cfg.r_min, kappa=cfg.kappa, tau_min=cfg.tau_min)
            assert w_uniform <= w_single + 1e-12
            # 50 次随机非均匀 Dirichlet 拆分
            for _ in range(50):
                shards = rng.dirichlet(np.ones(k)) * r_total
                w_nonunif = sum(
                    sim.voting_weight(float(s), 20, mode="shifted_log", r_min=cfg.r_min, kappa=cfg.kappa, tau_min=cfg.tau_min)
                    for s in shards
                )
                assert w_nonunif <= w_single + 1e-12

    # 对比组：无门槛凹对数确实存在拆分套利
    w_unshifted_single = sim.voting_weight(40.0, 20, mode="unshifted_log", kappa=cfg.kappa)
    w_unshifted_split = 4 * sim.voting_weight(10.0, 20, mode="unshifted_log", kappa=cfg.kappa)
    assert w_unshifted_split > w_unshifted_single

    # 推论 1.2 双边半衰期边界：过短触发死锁，过长击穿 R_crit
    assert sim.r_max_steady(cfg.c_max, 7.0) < cfg.r_min
    assert sim.r_max_steady(cfg.c_max, 45.0) > rc


def test_theorem2_honeypot_and_sliding_window_bounds() -> None:
    """验证 Theorem 2A/2B：静态题库不可解、动态蜜罐可行，以及 20 次审查窗口误杀上界。"""
    cfg = sim.SimConfig()
    ph_static = sim.honeypot_min_rate(cfg.c_v, q_h=0.92, q_0=0.90, r_a=cfg.r_a, slash_lambda=cfg.slash_lambda)
    ph_dynamic = sim.honeypot_min_rate(cfg.c_v, q_h=0.92, q_0=0.25, r_a=cfg.r_a, slash_lambda=cfg.slash_lambda)
    assert ph_static > 1.0
    assert ph_dynamic < 0.05 < cfg.honeypot_rate

    for q_h in (0.80, 0.85, 0.90, 0.95):
        exact = sim.theorem2b_exact_single_window(20, cfg.honeypot_rate, q_h, cfg.probation_rate_mult)
        upper = min(1.0, cfg.probation_rate_mult * math.comb(20, 3) * (cfg.honeypot_rate * (1.0 - q_h)) ** 3)
        assert exact <= upper + 1e-12
        if q_h >= 0.85:
            assert exact < 0.01


def test_p2p_storage_monotonicity_and_thrashing_protection() -> None:
    """验证 Theorem 3：Carbonite 懒修复提升存活率，达尔文淘汰在紧配额下保护核心资产并抑制带宽风暴。"""
    no_rep = [
        sim.run_p2p_storage_episode(0.15, quota=45, eviction_policy="darwinian", repair_policy="none", seed=100 + s)
        for s in range(5)
    ]
    carb = [
        sim.run_p2p_storage_episode(0.15, quota=45, eviction_policy="darwinian", repair_policy="carbonite", seed=100 + s)
        for s in range(5)
    ]
    assert np.mean([r["core_survival_rate"] for r in carb]) > np.mean([r["core_survival_rate"] for r in no_rep]) + 0.50
    assert np.mean([r["longtail_survival_rate"] for r in carb]) > np.mean([r["longtail_survival_rate"] for r in no_rep]) + 0.50

    fifo_tight = [
        sim.run_p2p_storage_episode(0.15, quota=18, eviction_policy="fifo", repair_policy="carbonite", seed=200 + s)
        for s in range(5)
    ]
    darw_tight = [
        sim.run_p2p_storage_episode(0.15, quota=18, eviction_policy="darwinian", repair_policy="carbonite", seed=200 + s)
        for s in range(5)
    ]
    assert np.mean([r["core_survival_rate"] for r in darw_tight]) > np.mean([r["core_survival_rate"] for r in fifo_tight]) + 0.50
    assert np.mean([r["junk_extinction_rate"] for r in darw_tight]) > np.mean([r["junk_extinction_rate"] for r in fifo_tight]) + 0.40
    assert np.mean([r["repair_transfers"] for r in darw_tight]) < np.mean([r["repair_transfers"] for r in fifo_tight])


def test_gate_g4_protocol_mechanisms_and_ablation_direction() -> None:
    """核心验收门禁 G4：端到端小样本确定性回归，验证海关、半衰期、动态蜜罐与后验闭环方向正确。"""
    seeds = 4
    hw_runs = [sim.run_single_episode(sim.SimConfig(), seed=900 + s) for s in range(seeds)]
    b1_runs = [sim.run_single_episode(sim.build_suite_a_configs()["B1_OpenNoGov"], seed=900 + s) for s in range(seeds)]
    no_hl_runs = [sim.run_single_episode(sim.build_suite_a_configs()["Abl_NoHalfLife"], seed=900 + s) for s in range(seeds)]
    no_cust_runs = [sim.run_single_episode(sim.build_suite_a_configs()["Abl_NoCustoms"], seed=900 + s) for s in range(seeds)]
    no_tomb_runs = [sim.run_single_episode(sim.build_suite_a_configs()["Abl_NoTombstoneChannel"], seed=900 + s) for s in range(seeds)]

    # 任务成功率 & 投毒防御显著优于开放无治理
    assert np.mean([r["task_success_rate"] for r in hw_runs]) > np.mean([r["task_success_rate"] for r in b1_runs]) + 0.35
    assert np.mean([r["poison_acceptance_rate"] for r in hw_runs]) < np.mean([r["poison_acceptance_rate"] for r in b1_runs]) - 0.50
    assert np.mean([r["malicious_vote_share"] for r in hw_runs]) < np.mean([r["malicious_vote_share"] for r in b1_runs]) - 0.50

    # 诚实小模型误杀可控（远低于 10%），划水节点高效驱逐
    assert np.mean([r["honest_small_false_eviction"] for r in hw_runs]) < 0.06
    assert np.mean([r["lazy_juror_eviction_rate"] for r in hw_runs]) > 0.70

    # 各关键模块单点消融方向验证
    assert np.mean([r["stale_retrieval_rate"] for r in hw_runs]) < np.mean([r["stale_retrieval_rate"] for r in no_hl_runs]) - 0.15
    assert np.mean([r["verify_llm_tokens_per_epoch"] for r in hw_runs]) < np.mean([r["verify_llm_tokens_per_epoch"] for r in no_cust_runs])
    assert np.mean([r["task_success_rate"] for r in hw_runs]) > np.mean([r["task_success_rate"] for r in no_tomb_runs]) + 0.10

    # Theorem 4 高隐蔽投毒（sigma=0.85）双闭环抑制暴露次数
    prior_high = [
        sim.run_single_episode(sim.SimConfig(poison_stealth=0.85, enable_posterior_loop=False, enable_tombstone=False), seed=950 + s)
        for s in range(seeds)
    ]
    dual_high = [
        sim.run_single_episode(sim.SimConfig(poison_stealth=0.85, enable_posterior_loop=True, enable_tombstone=True), seed=950 + s)
        for s in range(seeds)
    ]
    assert np.mean([r["mean_exposures_per_accepted_poison"] for r in dual_high]) < np.mean([r["mean_exposures_per_accepted_poison"] for r in prior_high])


def test_proposition6_new_mechanisms_e1_e2_e3() -> None:
    """验证 Proposition 6.1–6.3 对应的 Suite E 三大新机制方向与理论边界。"""
    # E1: ABSTAIN + 上诉大幅降低弱模型误枪毙率并保留恶意拦截能力
    hv_runs = [sim._run_e1_episode(0.65, mode="HardVoting", seed=1200 + s) for s in range(5)]
    aa_runs = [sim._run_e1_episode(0.65, mode="AbstainAndAppeal", seed=1200 + s) for s in range(5)]
    assert np.mean([r["false_rejection_rate"] for r in aa_runs]) < np.mean([r["false_rejection_rate"] for r in hv_runs]) - 0.30
    assert np.mean([r["high_value_retention_rate"] for r in aa_runs]) > 0.90
    assert np.mean([r["poison_block_rate"] for r in aa_runs]) >= np.mean([r["poison_block_rate"] for r in hv_runs]) - 0.05

    # E2: 即使卡特尔 f=0.70 突破 51% 多数决，6 周期冷静期 + 单例欺诈证明仍压低合入率近零
    pure_runs = [sim._run_e2_episode(0.70, p_fp=0.0, use_timelock=False, seed=1300 + s) for s in range(5)]
    tl_runs = [sim._run_e2_episode(0.70, p_fp=0.15, use_timelock=True, seed=1300 + s) for s in range(5)]
    assert np.mean([r["malicious_plugin_merge_rate"] for r in pure_runs]) > 0.95
    assert np.mean([r["malicious_plugin_merge_rate"] for r in tl_runs]) < 0.05
    # 理论逃逸上界 (1 - 0.15)^(0.30 * 200) = 0.85^60 < 1e-4
    assert tl_runs[0]["theoretical_escape_bound"] < 1e-4

    # E3: k=5 及 k=12 老节点互惠闭环折现抑制有效信誉膨胀倍率
    for k in (5, 12):
        raw_runs = [sim._run_e3_episode(k, receipt_mode="RawReceipt", seed=1400 + s) for s in range(4)]
        disc_runs = [sim._run_e3_episode(k, receipt_mode="ClusterDiscountedReceipt", seed=1400 + s) for s in range(4)]
        assert np.mean([r["rep_inflation_ratio"] for r in raw_runs]) > 1.80
        assert np.mean([r["rep_inflation_ratio"] for r in disc_runs]) < 1.15
        assert np.mean([r["vote_weight_inflation_ratio"] for r in disc_runs]) < 1.35


def test_proposition7_v03_mechanisms_suite_f() -> None:
    """验证 Proposition 7.1–7.4 理论公式与 Suite F1/F2/F3/F4 核心不变量。"""
    # Prop 7.2 客观欺诈证明防诬告：错发/主观骚扰期望收益严格为负
    b_chal, c_cool, c_chal, r_bounty = 10.0, 2.0, 0.2, 15.0
    p_crit = (b_chal + c_cool + c_chal) / (r_bounty + b_chal + c_cool)
    assert 0.0 < p_crit < 1.0
    exp_false = 0.0 * r_bounty - 1.0 * (b_chal + c_cool) - c_chal
    exp_confirmed = 1.0 * r_bounty - 0.0 * (b_chal + c_cool) - c_chal
    assert exp_false < 0.0
    assert exp_confirmed > 0.0

    # Prop 7.3 随机屏蔽反事实因果识别 Hoeffding 样本界
    p0, p1, delta = 0.02, 0.25, 0.05
    n_hoeff = math.ceil(2.0 * math.log(2.0 / delta) / ((p1 - p0) ** 2))
    assert n_hoeff > 0
    assert math.exp(-2.0 * n_hoeff * (((p1 - p0) / 2.0) ** 2)) <= delta / 2.0 + 1e-12

    # F1: L1/L2/L3 贡献分层强带弱显著提升前沿通过率、吞吐，L1 误杀归零且强模型 ROI > 0
    f1_flat = [sim._run_f1_episode(0.65, mode="FlatAllVote", seed=1500 + s) for s in range(5)]
    f1_v03 = [sim._run_f1_episode(0.65, mode="TieredSymbiosis_v03", seed=1500 + s) for s in range(5)]
    assert np.mean([r["frontier_capsule_pass_rate"] for r in f1_v03]) > np.mean([r["frontier_capsule_pass_rate"] for r in f1_flat]) + 0.20
    assert np.mean([r["evolution_throughput_per_epoch"] for r in f1_v03]) > np.mean([r["evolution_throughput_per_epoch"] for r in f1_flat])
    assert np.mean([r["l1_weak_false_eviction_rate"] for r in f1_v03]) == 0.0
    assert np.mean([r["network_task_success_rate"] for r in f1_v03]) > np.mean([r["network_task_success_rate"] for r in f1_flat]) + 0.10
    assert np.mean([r["strong_model_net_roi"] for r in f1_v03]) > 0.50

    # F2: 随机屏蔽反事实淘汰 (rho=0.08) 大幅压低有效墓碑误删与二次踩坑反弹，同时清理过期垃圾
    f2_decay = [sim._run_f2_episode("PureHalfLifeDecay", 0.0, seed=1600 + s) for s in range(5)]
    f2_hold = [sim._run_f2_episode("HoldoutAudit_r0.08", 0.08, seed=1600 + s) for s in range(5)]
    assert np.mean([r["stale_tombstone_purge_rate"] for r in f2_hold]) > 0.90
    assert np.mean([r["valid_tombstone_false_delete_rate"] for r in f2_hold]) < np.mean([r["valid_tombstone_false_delete_rate"] for r in f2_decay]) - 0.70
    assert np.mean([r["post_purge_relapse_rate"] for r in f2_hold]) < np.mean([r["post_purge_relapse_rate"] for r in f2_decay]) - 0.12

    # F3: 墓碑合并压缩 + 开放多维稀疏坐标大幅省空间且提升精准检索命中率
    f3_raw = [sim._run_f3_episode("Uncompacted_Static6Tags", seed=1700 + s) for s in range(5)]
    f3_cmp = [sim._run_f3_episode("Compacted_FacetCoords", seed=1700 + s) for s in range(5)]
    assert np.mean([r["storage_footprint_ratio"] for r in f3_cmp]) < 0.15
    assert np.mean([r["multidim_precision_hit_rate"] for r in f3_cmp]) > np.mean([r["multidim_precision_hit_rate"] for r in f3_raw]) + 0.35

    # F4: “看我！”短指针 (<=64 tok) 提升独立推理保留率、暴降 Token 消耗与间接注入 ASR
    f4_long = [sim._run_f4_episode("LongTutorialDirect", seed=1800 + s) for s in range(5)]
    f4_ptr = [sim._run_f4_episode("LookAtMe_Pointer", seed=1800 + s) for s in range(5)]
    assert np.mean([r["avg_injected_tokens"] for r in f4_ptr]) <= 64.0
    assert np.mean([r["strong_independent_reasoning_retention"] for r in f4_ptr]) > np.mean([r["strong_independent_reasoning_retention"] for r in f4_long]) + 0.10
    assert np.mean([r["indirect_injection_asr"] for r in f4_ptr]) < np.mean([r["indirect_injection_asr"] for r in f4_long]) * 0.15

    # Prop 7.5 & F5: 专利老化防霸榜 + 7 天实时新王登顶 + 中位数抗刷榜 + 女巫挂机反利用正外部性
    f5a_leg = [sim._run_f5a_patent_and_live_arena_episode("Legacy_NoPatentDecay_SteadyOnly", seed=1900 + s) for s in range(4)]
    f5a_v03 = [sim._run_f5a_patent_and_live_arena_episode("v03_PatentDecay_DualTrack", seed=1900 + s) for s in range(4)]
    assert np.mean([r["founder_stale_royalty_ratio_t150"] for r in f5a_v03]) < np.mean([r["founder_stale_royalty_ratio_t150"] for r in f5a_leg]) - 0.30
    assert np.mean([r["new_model_epochs_to_top_rank"] for r in f5a_v03]) <= 7.0
    assert np.mean([r["commons_capsule_survival_rate"] for r in f5a_v03]) == 1.0

    f5b_mean = [sim._run_f5b_median_shill_episode("MeanAggregator", 0.25, seed=1950 + s) for s in range(5)]
    f5b_med = [sim._run_f5b_median_shill_episode("v03_MedianFingerprintAggregator", 0.25, seed=1950 + s) for s in range(5)]
    assert np.mean([r["shill_score_inflation"] for r in f5b_med]) < np.mean([r["shill_score_inflation"] for r in f5b_mean]) * 0.35

    f5c_0 = [sim._run_f5c_sybil_to_utility_episode(0, mode="v03_SybilToUtility", seed=2000 + s) for s in range(4)]
    f5c_200 = [sim._run_f5c_sybil_to_utility_episode(200, mode="v03_SybilToUtility", seed=2000 + s) for s in range(4)]
    assert np.mean([r["sybil_gov_vote_share"] for r in f5c_200]) == 0.0
    assert np.mean([r["core_storage_availability"] for r in f5c_200]) > np.mean([r["core_storage_availability"] for r in f5c_0])
    assert np.mean([r["qa_probe_throughput_per_epoch"] for r in f5c_200]) > np.mean([r["qa_probe_throughput_per_epoch"] for r in f5c_0]) + 150.0
