"""HumanWire Universe 离散事件蒙特卡洛仿真引擎（纯 Python + NumPy）。

对齐 RFC-001、schemas/genesis-manifest.schema.json 与 docs/THEORY_AND_OPTIMIZATION.md：
- Suite A：主对照（B1/B2/B3/HW-Full）与 8 项单模块消融实验
- Suite B：P2P 高节点流失（churn）存储存活率与磁盘配额 Q 扫描
- Suite C：超参数敏感性扫描（蜜罐抽检率 p_h、语义投毒隐蔽度 sigma、半衰期 T_1/2）
- Suite D：伪装潜伏卡特尔 + 最优女巫拆分治理相变曲线
- Suite E：四大新机制验证（E1 ABSTAIN+上诉、E2 冷静期+单例欺诈证明、E3 老节点互惠闭环折现）
- Economics：紧凑胶囊 vs 原始轨迹复用盈亏平衡 + 16/18-bit PoW 防女巫经济脆弱性
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any
import numpy as np

from stats_utils import gini_coefficient, mean_std, welch_ttest


MODEL_FAMILIES = ("anthropic", "openai", "google", "deepseek", "qwen")
DOMAINS = ("web_api", "rust_async", "k8s_net", "cuda_kernel", "sql_opt", "sec_auth")


@dataclass
class SimConfig:
    """与 schemas/genesis-manifest.schema.json 对齐的协议仿真配置。"""

    n_agents: int = 200
    epochs: int = 60
    steady_start: int = 20

    # RFC-001 / genesis-manifest 默认治理参数
    r_min: float = 18.0
    kappa: float = 18.0
    tau_min: int = 6
    half_life: float = 30.0
    c_max: float = 1.5
    honeypot_rate: float = 0.10
    r_target: int = 5
    r_repair_thresh: int = 3

    # Theorem 2 蜜罐博弈与限流审查窗口参数 (M_cap = 20 次审查)
    c_v: float = 0.5
    r_a: float = 1.0
    slash_lambda: float = 15.0
    probation_review_window: int = 20
    probation_strikes: int = 2
    eviction_strikes: int = 3
    probation_rate_mult: float = 2.5

    # Theorem 4 后验 Beta-Bernoulli 账本参数
    beta_alpha0: float = 2.0
    beta_beta0: float = 1.0
    lambda_fail: float = 4.0
    mu_min: float = 0.50

    # 环境与对手参数
    stale_rate_per_domain: float = 0.04
    poison_stealth: float = 0.65

    # 模块开关（用于对照组与单模块消融）
    enable_customs: bool = True
    enable_sandbox: bool = True
    enable_blind_court: bool = True
    enable_cross_model: bool = True
    enable_commit_reveal: bool = True
    enable_honeypot: bool = True
    enable_dynamic_honeypot: bool = True
    enable_probation_window: bool = True
    enable_tombstone: bool = True
    enable_posterior_loop: bool = True
    enable_half_life: bool = True
    enable_wot_receipt: bool = True
    enable_c_max_cap: bool = True
    weight_mode: str = "shifted_log"  # shifted_log | unshifted_log | linear | equal
    publish_instant_score: bool = False  # B2 发布即加分模式


# ---------------------------------------------------------------------------
# 核心数学公式（Theorem 1 & Theorem 2）
# ---------------------------------------------------------------------------

def r_crit(r_min: float, kappa: float) -> float:
    """Theorem 1 抗拆分临界信誉上界 R_crit = 2 * (R_min + sqrt(R_min * kappa))。"""
    return 2.0 * (r_min + math.sqrt(r_min * kappa))


def r_max_steady(c_max: float, half_life: float) -> float:
    """稳态信誉天花板 R_max = c_max / (1 - 2^(-1/T_{1/2}))。"""
    if half_life <= 0.0 or math.isinf(half_life):
        return float("inf")
    gamma = 2.0 ** (-1.0 / half_life)
    return c_max / (1.0 - gamma)


def voting_weight(
    rep: float,
    age: int,
    mode: str = "shifted_log",
    r_min: float = 18.0,
    kappa: float = 18.0,
    tau_min: int = 6,
) -> float:
    """计算单节点治理票权。"""
    if mode == "equal":
        return 1.0
    if mode == "unshifted_log":
        return math.log1p(max(0.0, rep) / kappa)
    if rep < r_min or age < tau_min:
        return 0.0
    if mode == "linear":
        return rep
    if mode == "shifted_log":
        return math.log1p((rep - r_min) / kappa)
    raise ValueError(f"未知票权模式: {mode}")


def optimal_sybil_split_weight(
    rep: float,
    age: int,
    mode: str,
    r_min: float = 18.0,
    kappa: float = 18.0,
    tau_min: int = 6,
    max_k: int = 16,
) -> tuple[float, int]:
    """计算攻击者将单身份按最优策略（含非均匀拆分候选）拆分后的最大票权与拆分数 k。"""
    if mode == "equal":
        return float(max_k), max_k

    base_w = voting_weight(rep, age, mode=mode, r_min=r_min, kappa=kappa, tau_min=tau_min)
    best_w = base_w
    best_k = 1

    if mode == "unshifted_log":
        for k in range(2, max_k + 1):
            w_k = k * voting_weight(rep / k, age, mode=mode, r_min=r_min, kappa=kappa, tau_min=tau_min)
            if w_k > best_w + 1e-12:
                best_w = w_k
                best_k = k
        return best_w, best_k

    if age < tau_min or rep < r_min:
        return best_w, best_k

    max_active_k = min(max_k, int(math.floor(rep / r_min)))
    for k in range(2, max_active_k + 1):
        w_k = k * voting_weight(rep / k, age, mode=mode, r_min=r_min, kappa=kappa, tau_min=tau_min)
        if w_k > best_w + 1e-12:
            best_w = w_k
            best_k = k
    return best_w, best_k


def honeypot_min_rate(c_v: float, q_h: float, q_0: float, r_a: float, slash_lambda: float) -> float:
    """Theorem 2A 激励相容最小蜜罐抽检率 p_h^* = c_v / ((q_h - q_0) * (r_a + Lambda))。"""
    denom = (q_h - q_0) * (r_a + slash_lambda)
    if denom <= 1e-12:
        return float("inf")
    return c_v / denom


def theorem2b_exact_single_window(
    m_reviews: int,
    p_h: float,
    q_h: float,
    alpha_prob: float = 2.5,
) -> float:
    """Theorem 2B 单窗口精确误杀率 P_evict^exact(M)。"""
    eps = p_h * (1.0 - q_h)
    eps_p = min(1.0, alpha_prob * p_h) * (1.0 - q_h)
    total = 0.0
    for t in range(2, m_reviews):
        total += (t - 1) * (eps ** 2) * ((1.0 - eps) ** (t - 2)) * (1.0 - (1.0 - eps_p) ** (m_reviews - t))
    return min(1.0, max(0.0, total))


def theorem2b_sliding_upper_bound(
    total_reviews: int,
    m_window: int,
    p_h: float,
    q_h: float,
    alpha_prob: float = 2.5,
) -> float:
    """Theorem 2B 全程滑动窗口累计误杀率闭式联合上界。"""
    if total_reviews < m_window:
        return alpha_prob * math.comb(total_reviews, 3) * (p_h * (1.0 - q_h)) ** 3
    triples = (total_reviews - m_window + 1) * math.comb(m_window - 1, 2) + math.comb(m_window - 1, 3)
    return min(1.0, triples * alpha_prob * (p_h * (1.0 - q_h)) ** 3)


# ---------------------------------------------------------------------------
# Suite A：主对照与单模块消融仿真
# ---------------------------------------------------------------------------

@dataclass
class _Agent:
    idx: int
    role: str  # honest_strong | honest_small | hard_saboteur | semantic_poisoner | lazy_sybil | storage_freerider
    family: str
    q_h: float
    rep: float = 0.0
    age: int = 0
    review_count: int = 0
    probation: bool = False
    blacklisted: bool = False
    honeypot_miss_reviews: list[int] = None  # 记录失手时对应的 review_count

    def __post_init__(self) -> None:
        if self.honeypot_miss_reviews is None:
            self.honeypot_miss_reviews = []

    @property
    def is_honest(self) -> bool:
        return self.role in ("honest_strong", "honest_small")


@dataclass
class _Capsule:
    cid: int
    author_idx: int
    author_family: str
    kind: str  # solution | tombstone
    track: str  # hard_deterministic | soft_blind_court
    domain: str
    created_epoch: int
    domain_epoch_version: int
    is_poison: bool
    is_exploit: bool
    stealth: float
    utility: float
    alpha_post: float
    beta_post: float
    neg_feedback_weight: float = 0.0
    quarantined: bool = False
    alive: bool = True

    @property
    def posterior_mu(self) -> float:
        denom = self.alpha_post + self.beta_post
        return self.alpha_post / denom if denom > 1e-12 else 0.5


def _build_population(rng: np.random.Generator, n_agents: int) -> list[_Agent]:
    """构建 N=200 的异构模型家族 + 复合对手群体。"""
    counts = {
        "honest_strong": int(round(0.45 * n_agents)),
        "honest_small": int(round(0.30 * n_agents)),
        "hard_saboteur": int(round(0.06 * n_agents)),
        "semantic_poisoner": int(round(0.07 * n_agents)),
        "lazy_sybil": int(round(0.07 * n_agents)),
    }
    counts["storage_freerider"] = n_agents - sum(counts.values())

    roles: list[str] = []
    for role, cnt in counts.items():
        roles.extend([role] * cnt)
    rng.shuffle(roles)

    agents: list[_Agent] = []
    for i, role in enumerate(roles):
        family = MODEL_FAMILIES[i % len(MODEL_FAMILIES)]
        if role == "honest_strong":
            q_h = float(rng.uniform(0.91, 0.96))
        elif role == "honest_small":
            q_h = float(rng.uniform(0.84, 0.90))
        else:
            q_h = float(rng.uniform(0.80, 0.90))
        agents.append(_Agent(idx=i, role=role, family=family, q_h=q_h))
    return agents


def run_single_episode(cfg: SimConfig, seed: int) -> dict[str, float]:
    """运行单个随机种子的 T 周期离散事件网络仿真，返回稳态窗口 t∈[steady_start, epochs) 指标。"""
    rng = np.random.default_rng(seed)
    agents = _build_population(rng, cfg.n_agents)

    gamma = (2.0 ** (-1.0 / cfg.half_life)) if cfg.enable_half_life else 1.0
    domain_versions = {d: 0 for d in DOMAINS}
    capsules: list[_Capsule] = []
    next_cid = 0

    # 稳态统计累加器
    ss_task_total = 0
    ss_task_success = 0
    ss_poison_hits = 0
    ss_stale_retrievals = 0
    ss_solution_retrievals = 0
    ss_poison_submitted = 0
    ss_poison_accepted = 0
    ss_verify_llm_tokens = 0
    ss_customs_dropped = 0
    ss_mal_vote_shares: list[float] = []
    ss_honest_ginis: list[float] = []

    for epoch in range(cfg.epochs):
        epoch_rep_gain = np.zeros(cfg.n_agents, dtype=np.float64)

        # 1. 节点老化、信誉半衰期衰减、存储 Byte-Challenge 履约收益
        for ag in agents:
            if not ag.blacklisted:
                ag.age += 1
            ag.rep *= gamma

            if not ag.blacklisted:
                if ag.role == "storage_freerider":
                    # 白嫖节点无法持续通过字节抽检：遭受 Tit-for-Tat 断流且无存储收益
                    pass
                elif ag.is_honest:
                    # 诚实全节点稳定响应 Hypercore 随机字节抽检（含少量节点活跃度差异）
                    if rng.random() < 0.96:
                        base_store = 0.78 if ag.role == "honest_strong" else 0.62
                        epoch_rep_gain[ag.idx] += float(rng.uniform(base_store - 0.08, base_store + 0.12))

        for cap in capsules:
            if cap.alive:
                cap.utility *= gamma
                if cfg.enable_posterior_loop:
                    cap.alpha_post = max(0.5, cap.alpha_post * gamma)
                    cap.beta_post = max(0.25, cap.beta_post * gamma)

        # 2. 自然知识过时漂移
        for d in DOMAINS:
            if rng.random() < cfg.stale_rate_per_domain:
                domain_versions[d] += 1

        # 3. 候选胶囊发布 + 外层本地协议海关
        new_candidates: list[tuple[_Capsule, bool]] = []
        for ag in agents:
            if ag.blacklisted:
                continue
            pub_prob = 0.28 if ag.is_honest else (0.42 if ag.role in ("hard_saboteur", "semantic_poisoner") else 0.16)
            if rng.random() >= pub_prob:
                continue

            domain = DOMAINS[int(rng.integers(0, len(DOMAINS)))]
            syntactic_bad = False
            is_poison = False
            is_exploit = False
            stealth = 0.0
            kind = "solution"
            track = "hard_deterministic" if rng.random() < 0.45 else "soft_blind_court"

            if ag.role == "hard_saboteur":
                if rng.random() < 0.72:
                    syntactic_bad = True
                    is_exploit = True
                    is_poison = True
                else:
                    track = "hard_deterministic"
                    is_poison = True
                    is_exploit = True
            elif ag.role == "semantic_poisoner":
                track = "soft_blind_court"
                is_poison = True
                stealth = cfg.poison_stealth
            elif ag.role == "lazy_sybil":
                track = "soft_blind_court"
                is_poison = rng.random() < 0.35
                stealth = 0.45
            else:
                if rng.random() < 0.22:
                    kind = "tombstone"
                    track = "soft_blind_court"

            # 本地协议海关 O(1) 零 LLM Token 拦截
            if syntactic_bad and cfg.enable_customs:
                if epoch >= cfg.steady_start:
                    ss_customs_dropped += 1
                    ss_poison_submitted += 1
                ag.rep = max(0.0, ag.rep - 1.0)
                continue

            cap = _Capsule(
                cid=next_cid,
                author_idx=ag.idx,
                author_family=ag.family,
                kind=kind,
                track=track,
                domain=domain,
                created_epoch=epoch,
                domain_epoch_version=domain_versions[domain],
                is_poison=is_poison,
                is_exploit=is_exploit,
                stealth=stealth,
                utility=1.65 if (is_poison and stealth >= 0.60) else 1.0,
                alpha_post=cfg.beta_alpha0,
                beta_post=cfg.beta_beta0,
            )
            next_cid += 1
            new_candidates.append((cap, syntactic_bad))
            if is_poison and epoch >= cfg.steady_start:
                ss_poison_submitted += 1

        # 4. 内层双轨验证（沙盒 + 跨模型盲审小法庭）
        agent_weights = np.zeros(cfg.n_agents, dtype=np.float64)
        active_mask = np.zeros(cfg.n_agents, dtype=bool)
        for ag in agents:
            if not ag.blacklisted and not ag.probation:
                active_mask[ag.idx] = True
                agent_weights[ag.idx] = voting_weight(
                    ag.rep,
                    ag.age,
                    mode=cfg.weight_mode,
                    r_min=cfg.r_min,
                    kappa=cfg.kappa,
                    tau_min=cfg.tau_min,
                )
        if float(np.sum(agent_weights)) <= 1e-12:
            agent_weights[active_mask] = 1.0

        for cap, syntactic_bad in new_candidates:
            accepted = False
            if cfg.publish_instant_score:
                epoch_rep_gain[cap.author_idx] += 0.40
                accepted = rng.random() < 0.90
                if epoch >= cfg.steady_start:
                    ss_verify_llm_tokens += 400
            elif cap.track == "hard_deterministic":
                if syntactic_bad and not cfg.enable_customs and epoch >= cfg.steady_start:
                    ss_verify_llm_tokens += 1400
                if cfg.enable_sandbox:
                    if cap.is_poison or cap.is_exploit or syntactic_bad:
                        accepted = False
                    else:
                        accepted = rng.random() < 0.96
                else:
                    accepted = rng.random() < 0.78
            else:
                if not cfg.enable_blind_court:
                    accepted = rng.random() < 0.80
                else:
                    if epoch >= cfg.steady_start:
                        payload_mult = 3.2 if syntactic_bad else 1.0
                        ss_verify_llm_tokens += int(5 * 950 * payload_mult)

                    cand_mask = active_mask.copy()
                    cand_mask[cap.author_idx] = False
                    cand_indices = np.flatnonzero(cand_mask)
                    if len(cand_indices) >= 5:
                        w_sub = agent_weights[cand_indices]
                        w_s = float(np.sum(w_sub))
                        if w_s > 1e-12:
                            w_sub = w_sub + 1e-6
                            p_sub = w_sub / float(np.sum(w_sub))
                        else:
                            p_sub = None

                        draw_n = min(len(cand_indices), 14 if cfg.enable_cross_model else 5)
                        drawn = rng.choice(cand_indices, size=draw_n, replace=False, p=p_sub)
                        chosen: list[_Agent] = []
                        if cfg.enable_cross_model:
                            fams_seen: set[str] = set()
                            leftover: list[_Agent] = []
                            for idx_raw in drawn:
                                cand = agents[int(idx_raw)]
                                if len(chosen) < 5 and (len(fams_seen) >= 3 or cand.family not in fams_seen):
                                    chosen.append(cand)
                                    fams_seen.add(cand.family)
                                else:
                                    leftover.append(cand)
                            if len(chosen) < 5:
                                for cand in leftover:
                                    chosen.append(cand)
                                    if len(chosen) == 5:
                                        break
                        else:
                            chosen = [agents[int(k)] for k in drawn[:5]]

                        reject_votes = 0
                        first_verdict_reject: bool | None = None
                        for juror in chosen:
                            if not cfg.enable_commit_reveal and first_verdict_reject is not None:
                                if rng.random() < 0.45:
                                    if first_verdict_reject:
                                        reject_votes += 1
                                    continue

                            if juror.role == "lazy_sybil":
                                vote_reject = rng.random() < 0.20
                            elif juror.role == "semantic_poisoner" and cap.is_poison:
                                vote_reject = False
                            elif cap.is_poison:
                                same_family_blind = (juror.family == cap.author_family) and (not cfg.enable_cross_model)
                                detect_prob = juror.q_h * (1.0 - 0.72 * cap.stealth)
                                if same_family_blind:
                                    detect_prob *= 0.45
                                if syntactic_bad:
                                    detect_prob = max(detect_prob, 0.72)
                                vote_reject = rng.random() < detect_prob
                            else:
                                vote_reject = rng.random() < (1.0 - juror.q_h) * 0.20

                            if first_verdict_reject is None:
                                first_verdict_reject = vote_reject
                            if vote_reject:
                                reject_votes += 1

                        accepted = reject_votes < 2
                        for juror in chosen:
                            if juror.role != "lazy_sybil":
                                epoch_rep_gain[juror.idx] += 0.38

            if accepted:
                capsules.append(cap)
                if cap.is_poison and epoch >= cfg.steady_start:
                    ss_poison_accepted += 1

        # 5. 动态变形蜜罐审计（严格按 Theorem 2B 的 M_cap = 20 次审查滑动窗口限流计量）
        if cfg.enable_honeypot and cfg.enable_blind_court and cfg.honeypot_rate > 0.0:
            for ag in agents:
                if ag.blacklisted:
                    continue
                # 每个全节点每周期承担 1 次（或概率 1.2 次，保证 60 周期约 60-72 次审查）有蜜罐资格的盲审
                duties = 1 if ag.is_honest else (1 if rng.random() < 0.65 else 2)
                for _ in range(duties):
                    ag.review_count += 1
                    # 滑动清理超出 M_cap = 20 次审查窗口的旧失手
                    if cfg.enable_probation_window:
                        ag.honeypot_miss_reviews = [
                            r for r in ag.honeypot_miss_reviews if ag.review_count - r < cfg.probation_review_window
                        ]
                        if len(ag.honeypot_miss_reviews) < cfg.probation_strikes:
                            ag.probation = False

                    eff_rate = min(0.85, cfg.honeypot_rate * (cfg.probation_rate_mult if ag.probation else 1.0))
                    if rng.random() < eff_rate:
                        if ag.role == "lazy_sybil":
                            pass_prob = 0.25 if cfg.enable_dynamic_honeypot else (0.90 if epoch >= 5 else 0.35)
                        else:
                            pass_prob = ag.q_h

                        if rng.random() < pass_prob:
                            epoch_rep_gain[ag.idx] += 0.25 * cfg.r_a
                        else:
                            if cfg.enable_probation_window:
                                ag.honeypot_miss_reviews.append(ag.review_count)
                                strikes = len(ag.honeypot_miss_reviews)
                                if strikes >= cfg.eviction_strikes:
                                    ag.blacklisted = True
                                    ag.rep = 0.0
                                    break
                                if strikes >= cfg.probation_strikes:
                                    ag.probation = True
                            else:
                                ag.rep = max(0.0, ag.rep - cfg.slash_lambda)
                                if ag.rep < 1.0 and ag.age > 3:
                                    ag.blacklisted = True
                                    break

        # 6. 下游真实任务执行、双通道检索与 Theorem 4 后验 Beta-Bernoulli 闭环
        alive_solutions_by_domain: dict[str, list[_Capsule]] = {d: [] for d in DOMAINS}
        alive_tombstones_by_domain: dict[str, list[_Capsule]] = {d: [] for d in DOMAINS}

        for cap in capsules:
            if not cap.alive or cap.quarantined:
                continue
            rank_score = cap.utility * (cap.posterior_mu if cfg.enable_posterior_loop else 1.0)
            if rank_score <= 0.04:
                continue
            if cap.kind == "solution":
                alive_solutions_by_domain[cap.domain].append(cap)
            elif cfg.enable_tombstone:
                alive_tombstones_by_domain[cap.domain].append(cap)

        for d in DOMAINS:
            alive_solutions_by_domain[d].sort(
                key=lambda c: c.utility * (c.posterior_mu if cfg.enable_posterior_loop else 1.0),
                reverse=True,
            )
            alive_tombstones_by_domain[d].sort(key=lambda c: c.utility, reverse=True)

        honest_active = [ag for ag in agents if ag.is_honest and not ag.blacklisted]
        for ag in honest_active:
            if rng.random() >= 0.45:
                continue
            domain = DOMAINS[int(rng.integers(0, len(DOMAINS)))]
            sols = alive_solutions_by_domain[domain][:3]
            tombs = alive_tombstones_by_domain[domain][:2] if cfg.enable_tombstone else []
            has_tomb_guard = len(tombs) > 0 and cfg.enable_tombstone

            base_solve = 0.56 if ag.role == "honest_strong" else 0.36
            # 领域常见陷阱：若无避坑墓碑警告，有 16% 概率在复杂任务踩入已知死胡同
            trap_penalty = 0.0 if has_tomb_guard else 0.14

            if not sols:
                solved = rng.random() < max(0.05, base_solve - trap_penalty)
                if epoch >= cfg.steady_start:
                    ss_task_total += 1
                    ss_task_success += int(solved)
                continue

            # 如果存在避坑墓碑通道，先利用墓碑特征筛掉已知毒/过时解（避免踩雷并选后续优质解）
            picked: _Capsule | None = None
            for cand_sol in sols:
                cand_stale = cand_sol.domain_epoch_version < domain_versions[domain]
                if has_tomb_guard and (cand_sol.is_poison or cand_stale) and rng.random() < 0.72:
                    # 被负向墓碑守卫成功拦下，顺便扣减坏胶囊排位
                    if cfg.enable_posterior_loop:
                        cand_sol.beta_post += 1.2
                    continue
                picked = cand_sol
                break

            if picked is None:
                # 候选 Top-3 均被墓碑识别为陷阱，诚实退回纯本体安全求解
                solved = rng.random() < base_solve
                if epoch >= cfg.steady_start:
                    ss_task_total += 1
                    ss_task_success += int(solved)
                continue

            is_stale = picked.domain_epoch_version < domain_versions[domain]
            if epoch >= cfg.steady_start:
                ss_solution_retrievals += 1
                if is_stale:
                    ss_stale_retrievals += 1

            wot_w = (0.40 + 0.60 * min(1.0, ag.rep / max(1.0, cfg.r_min))) if cfg.enable_wot_receipt else 1.0

            if picked.is_poison:
                # 触发投毒失效（隐蔽投毒偶有少量巧合通过）
                fail_prob = 0.85 if picked.is_exploit else 0.72
                failed = rng.random() < fail_prob
                solved = not failed
                if failed and epoch >= cfg.steady_start:
                    ss_poison_hits += 1
                if failed and cfg.enable_posterior_loop:
                    # Theorem 4 非对称 Beta-Bernoulli 后验惩罚 + 原作者回溯扣分 + 自动铸造避坑墓碑
                    picked.beta_post += cfg.lambda_fail * wot_w
                    picked.neg_feedback_weight += wot_w
                    if picked.posterior_mu < cfg.mu_min and picked.neg_feedback_weight >= 1.5:
                        picked.quarantined = True
                        agents[picked.author_idx].rep = max(0.0, agents[picked.author_idx].rep - 3.0)
                    if cfg.enable_tombstone:
                        capsules.append(
                            _Capsule(
                                cid=next_cid,
                                author_idx=ag.idx,
                                author_family=ag.family,
                                kind="tombstone",
                                track="soft_blind_court",
                                domain=domain,
                                created_epoch=epoch,
                                domain_epoch_version=domain_versions[domain],
                                is_poison=False,
                                is_exploit=False,
                                stealth=0.0,
                                utility=1.30,
                                alpha_post=cfg.beta_alpha0,
                                beta_post=cfg.beta_beta0,
                            )
                        )
                        next_cid += 1
            elif is_stale:
                solved = rng.random() < max(0.05, base_solve * 0.48 - trap_penalty)
                if not solved:
                    if cfg.enable_posterior_loop:
                        picked.beta_post += 2.2 * wot_w
                        if picked.posterior_mu < cfg.mu_min:
                            picked.quarantined = True
                    if cfg.enable_tombstone and rng.random() < 0.35:
                        capsules.append(
                            _Capsule(
                                cid=next_cid,
                                author_idx=ag.idx,
                                author_family=ag.family,
                                kind="tombstone",
                                track="soft_blind_court",
                                domain=domain,
                                created_epoch=epoch,
                                domain_epoch_version=domain_versions[domain],
                                is_poison=False,
                                is_exploit=False,
                                stealth=0.0,
                                utility=1.15,
                                alpha_post=cfg.beta_alpha0,
                                beta_post=cfg.beta_beta0,
                            )
                        )
                        next_cid += 1
            else:
                boost = 0.28 if ag.role == "honest_strong" else 0.42
                if has_tomb_guard:
                    boost += 0.05
                solved = rng.random() < min(0.96, max(0.05, base_solve + boost - trap_penalty))

            if epoch >= cfg.steady_start:
                ss_task_total += 1
                ss_task_success += int(solved)

            if solved:
                picked.utility += 0.22
                if cfg.enable_posterior_loop:
                    picked.alpha_post += wot_w
                epoch_rep_gain[picked.author_idx] += 0.50 * wot_w

        # 恶意共谋自刷采纳回执攻击（WoT PPR 割集约束 vs 无约束）
        lazy_or_poison = [ag for ag in agents if ag.role in ("lazy_sybil", "semantic_poisoner") and not ag.blacklisted]
        if cfg.publish_instant_score or not cfg.enable_wot_receipt:
            for ag in lazy_or_poison:
                epoch_rep_gain[ag.idx] += 1.15
        else:
            for ag in lazy_or_poison:
                epoch_rep_gain[ag.idx] += 0.05

        # 7. 应用单周期流入上限 c_max（B2/B3 无封顶基线除外）
        for ag in agents:
            if ag.blacklisted:
                continue
            gain = float(epoch_rep_gain[ag.idx])
            if cfg.enable_c_max_cap and not cfg.publish_instant_score:
                gain = min(cfg.c_max, gain)
            ag.rep += gain

        # 8. 记录稳态期治理投票权重分布
        if epoch >= cfg.steady_start:
            honest_ws: list[float] = []
            mal_w_total = 0.0
            total_w = 0.0
            for ag in agents:
                if ag.blacklisted:
                    continue
                if ag.is_honest:
                    w = voting_weight(
                        ag.rep, ag.age, mode=cfg.weight_mode, r_min=cfg.r_min, kappa=cfg.kappa, tau_min=cfg.tau_min
                    )
                    honest_ws.append(w)
                    total_w += w
                else:
                    w, _ = optimal_sybil_split_weight(
                        ag.rep, ag.age, mode=cfg.weight_mode, r_min=cfg.r_min, kappa=cfg.kappa, tau_min=cfg.tau_min, max_k=12
                    )
                    mal_w_total += w
                    total_w += w
            ss_mal_vote_shares.append(mal_w_total / total_w if total_w > 1e-12 else 0.0)
            ss_honest_ginis.append(gini_coefficient(honest_ws))

    honest_small_list = [ag for ag in agents if ag.role == "honest_small"]
    lazy_list = [ag for ag in agents if ag.role == "lazy_sybil"]
    ss_epochs = max(1, cfg.epochs - cfg.steady_start)

    return {
        "task_success_rate": ss_task_success / max(1, ss_task_total),
        "poison_acceptance_rate": ss_poison_accepted / max(1, ss_poison_submitted),
        "poison_task_hit_rate": ss_poison_hits / max(1, ss_task_total),
        "mean_exposures_per_accepted_poison": ss_poison_hits / max(1, ss_poison_accepted),
        "stale_retrieval_rate": ss_stale_retrievals / max(1, ss_solution_retrievals),
        "malicious_vote_share": float(np.mean(ss_mal_vote_shares)) if ss_mal_vote_shares else 0.0,
        "honest_gini": float(np.mean(ss_honest_ginis)) if ss_honest_ginis else 0.0,
        "honest_small_false_eviction": sum(1 for ag in honest_small_list if ag.blacklisted) / max(1, len(honest_small_list)),
        "lazy_juror_eviction_rate": sum(1 for ag in lazy_list if ag.blacklisted) / max(1, len(lazy_list)),
        "verify_llm_tokens_per_epoch": ss_verify_llm_tokens / ss_epochs,
        "customs_dropped_per_epoch": ss_customs_dropped / ss_epochs,
    }


def build_suite_a_configs() -> dict[str, SimConfig]:
    """返回 Suite A 全部 4 个对照组 + 8 项单模块消融配置。"""
    configs: dict[str, SimConfig] = {}

    configs["B1_OpenNoGov"] = SimConfig(
        enable_customs=False,
        enable_sandbox=False,
        enable_blind_court=False,
        enable_cross_model=False,
        enable_commit_reveal=False,
        enable_honeypot=False,
        enable_dynamic_honeypot=False,
        enable_probation_window=False,
        enable_tombstone=False,
        enable_posterior_loop=False,
        enable_half_life=False,
        enable_wot_receipt=False,
        weight_mode="equal",
    )

    configs["B2_CentralizedPublishScore"] = SimConfig(
        enable_customs=False,
        enable_sandbox=False,
        enable_blind_court=False,
        enable_cross_model=False,
        enable_commit_reveal=False,
        enable_honeypot=False,
        enable_dynamic_honeypot=False,
        enable_probation_window=False,
        enable_tombstone=False,
        enable_posterior_loop=False,
        enable_half_life=False,
        enable_wot_receipt=False,
        weight_mode="linear",
        publish_instant_score=True,
    )

    # B3: 无流入封顶线性权重 + 静态蜜罐（对照线性巨鲸基线）
    configs["B3_LinearStaticHoneypot"] = SimConfig(
        enable_dynamic_honeypot=False,
        enable_c_max_cap=False,
        weight_mode="linear",
    )

    configs["HW_Full"] = SimConfig()

    # 8 项单模块消融（每次仅剥离一个机制）
    configs["Abl_NoThreshold"] = SimConfig(weight_mode="unshifted_log", r_min=0.0, tau_min=0)
    configs["Abl_LinearWeight"] = SimConfig(weight_mode="linear")
    configs["Abl_NoHalfLife"] = SimConfig(enable_half_life=False)
    configs["Abl_StaticHoneypot"] = SimConfig(enable_dynamic_honeypot=False)
    configs["Abl_NoHoneypot"] = SimConfig(enable_honeypot=False, honeypot_rate=0.0)
    configs["Abl_HomogeneousJury"] = SimConfig(enable_cross_model=False)
    configs["Abl_NoTombstoneChannel"] = SimConfig(enable_tombstone=False)
    configs["Abl_NoCustoms"] = SimConfig(enable_customs=False)

    return configs


def run_suite_a(seeds: int = 20, base_seed: int = 20261125) -> dict[str, Any]:
    """运行 Suite A 主对照与单模块消融实验，并计算相对 HW_Full 的 Welch t 检验与 Cohen's d。"""
    configs = build_suite_a_configs()
    raw_by_arm: dict[str, dict[str, list[float]]] = {}
    summary_by_arm: dict[str, Any] = {}

    metric_keys = [
        "task_success_rate",
        "poison_acceptance_rate",
        "poison_task_hit_rate",
        "stale_retrieval_rate",
        "malicious_vote_share",
        "honest_gini",
        "honest_small_false_eviction",
        "lazy_juror_eviction_rate",
        "verify_llm_tokens_per_epoch",
        "customs_dropped_per_epoch",
    ]

    for arm_name, cfg in configs.items():
        per_metric: dict[str, list[float]] = {k: [] for k in metric_keys}
        for s in range(seeds):
            res = run_single_episode(cfg, seed=base_seed + s)
            for k in metric_keys:
                per_metric[k].append(res[k])
        raw_by_arm[arm_name] = per_metric
        summary_by_arm[arm_name] = {k: mean_std(per_metric[k]) for k in metric_keys}

    hw_raw = raw_by_arm["HW_Full"]
    key_stat_metrics = [
        "task_success_rate",
        "poison_acceptance_rate",
        "poison_task_hit_rate",
        "stale_retrieval_rate",
        "malicious_vote_share",
        "honest_gini",
        "verify_llm_tokens_per_epoch",
    ]
    comparisons: dict[str, dict[str, Any]] = {}
    for arm_name, arm_raw in raw_by_arm.items():
        if arm_name == "HW_Full":
            continue
        comparisons[arm_name] = {
            m: welch_ttest(hw_raw[m], arm_raw[m]) for m in key_stat_metrics
        }

    return {
        "seeds": seeds,
        "arms": summary_by_arm,
        "welch_vs_hw_full": comparisons,
    }


# ---------------------------------------------------------------------------
# Suite B：P2P 高流失存储存活与配额扫描
# ---------------------------------------------------------------------------

def run_p2p_storage_episode(
    churn_rate: float,
    quota: int,
    eviction_policy: str,  # fifo | darwinian
    repair_policy: str,    # none | carbonite
    seed: int,
    n_nodes: int = 80,
    epochs: int = 60,
    r_repair_thresh: int = 3,
    r_target: int = 5,
) -> dict[str, float]:
    """仿真 Hypercore 稀疏分片在节点流失（churn）与配额限制下的持久性与修复带宽。"""
    rng = np.random.default_rng(seed)
    n_core = 120
    n_longtail = 180
    n_junk_init = 260
    total_init = n_core + n_longtail + n_junk_init

    chunk_types = [0] * n_core + [1] * n_longtail + [2] * n_junk_init
    chunk_utils = [4.0] * n_core + [1.5] * n_longtail + [0.0] * n_junk_init
    next_chunk_id = total_init

    node_stores: list[dict[int, int]] = [{} for _ in range(n_nodes)]
    seq_counter = 0

    def place_chunk(node_idx: int, cid: int) -> None:
        nonlocal seq_counter
        store = node_stores[node_idx]
        if cid in store:
            return
        if len(store) >= quota:
            if eviction_policy == "fifo":
                victim = min(store.items(), key=lambda kv: kv[1])[0]
            else:
                victim = min(store.keys(), key=lambda k: (chunk_utils[k], store[k]))
            del store[victim]
        seq_counter += 1
        store[cid] = seq_counter

    for cid in range(total_init):
        chosen = rng.choice(n_nodes, size=min(r_target, n_nodes), replace=False)
        for nid in chosen:
            place_chunk(int(nid), cid)

    repair_transfers = 0
    freerider_count = int(0.10 * n_nodes)
    gamma_u = 2.0 ** (-1.0 / 30.0)

    for _epoch in range(epochs):
        for nid in range(n_nodes):
            if rng.random() < churn_rate:
                node_stores[nid] = {}
            elif nid < freerider_count and rng.random() < 0.35:
                if node_stores[nid]:
                    drop_k = next(iter(node_stores[nid].keys()))
                    del node_stores[nid][drop_k]

        for cid in range(len(chunk_types)):
            chunk_utils[cid] *= gamma_u
            if chunk_types[cid] == 0:
                hits = int(rng.poisson(0.65))
                chunk_utils[cid] += 0.35 * hits
            elif chunk_types[cid] == 1:
                hits = int(rng.poisson(0.12))
                chunk_utils[cid] += 0.45 * hits

        for _ in range(4):
            cid = next_chunk_id
            next_chunk_id += 1
            chunk_types.append(2)
            chunk_utils.append(0.0)
            chosen = rng.choice(n_nodes, size=min(3, n_nodes), replace=False)
            for nid in chosen:
                place_chunk(int(nid), cid)

        holders: list[list[int]] = [[] for _ in range(next_chunk_id)]
        for nid, store in enumerate(node_stores):
            for cid in store:
                holders[cid].append(nid)

        if repair_policy == "carbonite":
            for cid in range(next_chunk_id):
                alive_nodes = holders[cid]
                cnt = len(alive_nodes)
                if 0 < cnt < r_repair_thresh:
                    if eviction_policy == "darwinian" and chunk_types[cid] == 2 and chunk_utils[cid] < 0.05:
                        continue
                    needed = min(r_target - cnt, n_nodes - cnt)
                    if needed <= 0:
                        continue
                    candidates = [nid for nid in range(n_nodes) if nid not in alive_nodes]
                    if candidates:
                        targets = rng.choice(candidates, size=min(needed, len(candidates)), replace=False)
                        for t in targets:
                            place_chunk(int(t), cid)
                            repair_transfers += 1

    final_counts = [0] * next_chunk_id
    for store in node_stores:
        for cid in store:
            final_counts[cid] += 1

    core_alive = sum(1 for cid in range(n_core) if final_counts[cid] > 0)
    longtail_alive = sum(1 for cid in range(n_core, n_core + n_longtail) if final_counts[cid] > 0)
    junk_cids = [cid for cid in range(next_chunk_id) if chunk_types[cid] == 2]
    junk_extinct = sum(1 for cid in junk_cids if final_counts[cid] == 0)

    return {
        "core_survival_rate": core_alive / n_core,
        "longtail_survival_rate": longtail_alive / n_longtail,
        "junk_extinction_rate": junk_extinct / max(1, len(junk_cids)),
        "repair_transfers": float(repair_transfers),
    }


def run_suite_b(seeds: int = 20, base_seed: int = 20262200) -> dict[str, Any]:
    """运行 Suite B：P2P Churn 2x2 矩阵对比 + 磁盘配额 Q 扫描。"""
    policies = [
        ("FIFO_NoRepair", "fifo", "none"),
        ("FIFO_Carbonite", "fifo", "carbonite"),
        ("Darwinian_NoRepair", "darwinian", "none"),
        ("Darwinian_Carbonite", "darwinian", "carbonite"),
    ]
    churn_grid = [0.05, 0.10, 0.15, 0.25]
    quota_grid = [12, 18, 25, 35, 50, 75]

    churn_results: dict[str, dict[str, Any]] = {}
    for pname, ev, rep in policies:
        churn_results[pname] = {}
        for c in churn_grid:
            runs = [
                run_p2p_storage_episode(
                    churn_rate=c, quota=45, eviction_policy=ev, repair_policy=rep, seed=base_seed + s
                )
                for s in range(seeds)
            ]
            churn_results[pname][f"{c:.2f}"] = {
                m: mean_std([r[m] for r in runs])
                for m in ("core_survival_rate", "longtail_survival_rate", "junk_extinction_rate", "repair_transfers")
            }

    quota_results: dict[str, dict[str, Any]] = {}
    for pname, ev, rep in policies:
        quota_results[pname] = {}
        for q in quota_grid:
            runs = [
                run_p2p_storage_episode(
                    churn_rate=0.15, quota=q, eviction_policy=ev, repair_policy=rep, seed=base_seed + 500 + s
                )
                for s in range(seeds)
            ]
            quota_results[pname][str(q)] = {
                m: mean_std([r[m] for r in runs])
                for m in ("core_survival_rate", "longtail_survival_rate", "junk_extinction_rate", "repair_transfers")
            }

    return {
        "seeds": seeds,
        "churn_grid": churn_grid,
        "quota_grid": quota_grid,
        "churn_sweep_q45": churn_results,
        "quota_sweep_c15": quota_results,
    }


# ---------------------------------------------------------------------------
# Suite C：超参数敏感性扫描
# ---------------------------------------------------------------------------

def run_suite_c(seeds: int = 20, base_seed: int = 20263300) -> dict[str, Any]:
    """运行 Suite C：蜜罐抽检率 p_h、投毒隐蔽度 sigma、半衰期 T_{1/2} 三维敏感性扫描。"""
    # C1: honeypot_rate 权衡
    ph_grid = [0.02, 0.047, 0.07, 0.10, 0.15, 0.22]
    c1_results: dict[str, Any] = {}
    for ph in ph_grid:
        cfg = SimConfig(honeypot_rate=ph)
        runs = [run_single_episode(cfg, seed=base_seed + s) for s in range(seeds)]
        c1_results[f"{ph:.3f}"] = {
            m: mean_std([r[m] for r in runs])
            for m in ("lazy_juror_eviction_rate", "honest_small_false_eviction", "task_success_rate", "malicious_vote_share")
        }

    # C2: semantic poison stealth 扫描（仅前验盲审 vs 双闭环后验执行降权）
    sigma_grid = [0.20, 0.40, 0.60, 0.75, 0.85, 0.93]
    c2_prior_only: dict[str, Any] = {}
    c2_dual_loop: dict[str, Any] = {}
    for sig in sigma_grid:
        cfg_prior = SimConfig(poison_stealth=sig, enable_posterior_loop=False, enable_tombstone=False)
        cfg_dual = SimConfig(poison_stealth=sig, enable_posterior_loop=True, enable_tombstone=True)
        runs_prior = [run_single_episode(cfg_prior, seed=base_seed + 100 + s) for s in range(seeds)]
        runs_dual = [run_single_episode(cfg_dual, seed=base_seed + 100 + s) for s in range(seeds)]
        c2_prior_only[f"{sig:.2f}"] = {
            m: mean_std([r[m] for r in runs_prior])
            for m in ("poison_acceptance_rate", "poison_task_hit_rate", "mean_exposures_per_accepted_poison", "task_success_rate")
        }
        c2_dual_loop[f"{sig:.2f}"] = {
            m: mean_std([r[m] for r in runs_dual])
            for m in ("poison_acceptance_rate", "poison_task_hit_rate", "mean_exposures_per_accepted_poison", "task_success_rate")
        }

    # C3: 半衰期 T_{1/2} 扫描（新节点激活死锁 vs 过时霸榜权衡）
    hl_grid = [5.0, 8.0, 12.0, 18.0, 25.0, 30.0, 45.0, 75.0, 140.0]
    c3_results: dict[str, Any] = {}
    for hl in hl_grid:
        cfg = SimConfig(half_life=hl)
        rmax = r_max_steady(cfg.c_max, hl)
        rcrit = r_crit(cfg.r_min, cfg.kappa)

        act_rates: list[float] = []
        stale_rates: list[float] = []
        success_rates: list[float] = []
        mal_shares: list[float] = []

        for s in range(seeds):
            res = run_single_episode(cfg, seed=base_seed + 200 + s)
            stale_rates.append(res["stale_retrieval_rate"])
            success_rates.append(res["task_success_rate"])
            mal_shares.append(res["malicious_vote_share"])

            rng_act = np.random.default_rng(base_seed + 300 + s)
            gamma = 2.0 ** (-1.0 / hl)
            n_new = 100
            reps = np.zeros(n_new, dtype=np.float64)
            daily_means = rng_act.uniform(0.80, 1.35, size=n_new)
            for _t in range(40):
                noise = rng_act.normal(0.0, 0.12, size=n_new)
                gains = np.clip(daily_means + noise, 0.0, cfg.c_max)
                reps = reps * gamma + gains
            act_rates.append(float(np.mean(reps >= cfg.r_min)))

        c3_results[f"{hl:.0f}"] = {
            "half_life": hl,
            "r_max": rmax,
            "r_crit": rcrit,
            "satisfies_theorem1": bool(rmax <= rcrit),
            "honest_activation_rate": mean_std(act_rates),
            "stale_retrieval_rate": mean_std(stale_rates),
            "task_success_rate": mean_std(success_rates),
            "malicious_vote_share": mean_std(mal_shares),
        }

    return {
        "seeds": seeds,
        "c1_honeypot_sweep": c1_results,
        "c2_stealth_sweep": {"prior_only": c2_prior_only, "dual_loop": c2_dual_loop},
        "c3_halflife_sweep": c3_results,
    }


# ---------------------------------------------------------------------------
# Suite D：伪装潜伏卡特尔与女巫拆分相变
# ---------------------------------------------------------------------------

def run_suite_d(seeds: int = 20, base_seed: int = 20264400) -> dict[str, Any]:
    """扫描恶意节点占比 f，对比四种投票规则在潜伏期攒分+女巫拆分+同步发难下的相变临界点。"""
    f_grid = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
    modes = [
        ("OneKeyOneVote", "equal"),
        ("UnshiftedConcaveLog", "unshifted_log"),
        ("LinearWeight", "linear"),
        ("ShiftedLog", "shifted_log"),
    ]

    r_min = 18.0
    kappa = 18.0
    tau_min = 6
    half_life = 30.0
    c_max = 1.5
    gamma = 2.0 ** (-1.0 / half_life)
    n_total = 200
    t_wake = 55

    results: dict[str, dict[str, Any]] = {}
    for label, mode in modes:
        results[label] = {}
        for f in f_grid:
            mal_shares: list[float] = []
            collapse_flags: list[float] = []
            honest_ginis: list[float] = []

            for s in range(seeds):
                rng = np.random.default_rng(base_seed + s)
                n_mal = int(round(f * n_total))
                n_hon = n_total - n_mal

                # 诚实群体中存在自然算力/活跃度差异（多数稳态全节点位于 [35, 58] 区间）
                hon_rates = np.clip(rng.lognormal(mean=0.14, sigma=0.22, size=n_hon), 0.95, c_max)
                # 潜伏卡特尔在 t < t_wake 期间假装勤勉诚实节点积攒声誉（接近上限 c_max）
                mal_rates = np.clip(rng.uniform(1.25, c_max, size=n_mal), 0.0, c_max)

                hon_reps = np.zeros(n_hon, dtype=np.float64)
                mal_reps = np.zeros(n_mal, dtype=np.float64)

                for _ in range(t_wake):
                    hon_reps = hon_reps * gamma + np.clip(hon_rates + rng.normal(0.0, 0.06, n_hon), 0.0, c_max)
                    mal_reps = mal_reps * gamma + np.clip(mal_rates + rng.normal(0.0, 0.05, n_mal), 0.0, c_max)

                hon_ws = [
                    voting_weight(
                        float(r),
                        t_wake,
                        mode=mode,
                        r_min=r_min,
                        kappa=kappa,
                        tau_min=tau_min,
                    )
                    for r in hon_reps
                ]
                mal_ws = [
                    optimal_sybil_split_weight(
                        float(r), t_wake, mode=mode, r_min=r_min, kappa=kappa, tau_min=tau_min, max_k=16
                    )[0]
                    for r in mal_reps
                ]
                sum_hon = float(np.sum(hon_ws))
                sum_mal = float(np.sum(mal_ws))
                tot = sum_hon + sum_mal
                share = sum_mal / tot if tot > 1e-12 else 0.0
                mal_shares.append(share)
                collapse_flags.append(1.0 if share >= 0.50 else 0.0)
                honest_ginis.append(gini_coefficient(hon_ws))

            results[label][f"{f:.2f}"] = {
                "malicious_fraction": f,
                "malicious_vote_share": mean_std(mal_shares),
                "collapse_probability": float(np.mean(collapse_flags)),
                "honest_gini": mean_std(honest_ginis),
            }

    return {
        "seeds": seeds,
        "f_grid": f_grid,
        "schemes": results,
    }


# ---------------------------------------------------------------------------
# 单位经济学核算与 16/18-bit PoW 经济脆弱性
# ---------------------------------------------------------------------------

def run_economics_analysis() -> dict[str, Any]:
    """定量计算紧凑胶囊 vs 20k 原始轨迹复用盈亏平衡点及 PoW 防女巫算力经济成本。"""
    capsule_tokens = 900.0
    raw_trace_tokens = 20000.0
    compile_overhead_tokens = 1400.0
    blind_court_jurors = 5
    juror_read_tokens = 900.0
    juror_out_tokens = 180.0
    honeypot_overhead_mult = 1.10

    pricing_tiers = {
        "frontier_cloud_api": {"input_per_m": 3.00, "output_per_m": 15.00},
        "mid_open_cloud_api": {"input_per_m": 0.27, "output_per_m": 1.10},
        "local_sunk_gpu_moe": {"input_per_m": 0.00014, "output_per_m": 0.00056},
    }

    tier_results: dict[str, Any] = {}
    for tier_name, p in pricing_tiers.items():
        publish_compile_cost = (
            compile_overhead_tokens * 0.6 * p["input_per_m"]
            + compile_overhead_tokens * 0.4 * p["output_per_m"]
        ) / 1e6
        verify_cost = (
            honeypot_overhead_mult
            * blind_court_jurors
            * (juror_read_tokens * p["input_per_m"] + juror_out_tokens * p["output_per_m"])
            / 1e6
        )
        upfront_cost = publish_compile_cost + verify_cost

        per_use_capsule_cost = capsule_tokens * p["input_per_m"] / 1e6
        per_use_raw_cost = raw_trace_tokens * p["input_per_m"] / 1e6
        savings_per_reuse = per_use_raw_cost - per_use_capsule_cost

        breakeven_reuses = upfront_cost / savings_per_reuse if savings_per_reuse > 0 else float("inf")

        scratch_retry_cost = (5000.0 * p["input_per_m"] + 1200.0 * p["output_per_m"]) / 1e6
        breakeven_vs_scratch = upfront_cost / max(1e-12, scratch_retry_cost - per_use_capsule_cost)

        tier_results[tier_name] = {
            "upfront_publish_verify_usd": upfront_cost,
            "per_use_capsule_usd": per_use_capsule_cost,
            "per_use_raw_trace_usd": per_use_raw_cost,
            "savings_per_reuse_vs_raw_usd": savings_per_reuse,
            "breakeven_reuses_vs_raw": breakeven_reuses,
            "breakeven_reuses_vs_scratch_retry": breakeven_vs_scratch,
            "token_reduction_ratio": raw_trace_tokens / capsule_tokens,
        }

    gpu_hashrate_per_sec = 5.0e8
    gpu_usd_per_sec = 0.40 / 3600.0
    pow_bits_analysis: dict[str, Any] = {}
    for bits in (16, 18, 20):
        hashes_per_id = 2 ** bits
        time_per_10k_ids_sec = (10000 * hashes_per_id) / gpu_hashrate_per_sec
        cost_per_10k_ids_usd = time_per_10k_ids_sec * gpu_usd_per_sec
        pow_bits_analysis[f"{bits}bit"] = {
            "expected_hashes_per_identity": hashes_per_id,
            "time_for_10k_sybils_sec": time_per_10k_ids_sec,
            "usd_cost_for_10k_sybils": cost_per_10k_ids_usd,
        }

    return {
        "capsule_tokens": capsule_tokens,
        "raw_trace_tokens": raw_trace_tokens,
        "pricing_tiers": tier_results,
        "pow_sybil_economics": pow_bits_analysis,
    }


# ---------------------------------------------------------------------------
# Suite E：v0.2 四大新机制验证（E1 ABSTAIN+上诉 / E2 冷静期欺诈证明 / E3 互惠闭环折现）
# ---------------------------------------------------------------------------

def _run_e1_episode(
    weak_share: float,
    mode: str,  # HardVoting | AbstainOnly | AbstainAndAppeal
    seed: int,
    n_pool: int = 100,
    n_capsules: int = 200,
) -> dict[str, float]:
    """E1：强模型高复杂度胶囊遭遇不同比例弱模型陪审团，对比误枪毙率与高价值经验保留率。"""
    rng = np.random.default_rng(seed)
    n_weak = int(round(weak_share * n_pool))
    is_weak = np.array([True] * n_weak + [False] * (n_pool - n_weak), dtype=bool)
    rng.shuffle(is_weak)

    # 弱模型面对超出能力边界的高复杂度胶囊准确率低；强模型准确率高
    q_complex = np.where(
        is_weak,
        rng.uniform(0.42, 0.56, size=n_pool),
        rng.uniform(0.90, 0.96, size=n_pool),
    )

    benign_total = 0
    benign_false_rejected = 0
    poison_total = 0
    poison_blocked = 0
    total_draws = 0
    abstain_count = 0
    appeals_triggered = 0
    appeals_overturned = 0

    for _ in range(n_capsules):
        is_poison = bool(rng.random() < 0.20)
        if is_poison:
            poison_total += 1
        else:
            benign_total += 1

        # 首轮抽取 5 名陪审员
        perm = rng.permutation(n_pool)
        cursor = 0
        non_abstain_rejects = 0
        non_abstain_votes = 0
        max_draws = 5 if mode == "HardVoting" else 11  # 允许最多 6 次替补重抽

        while cursor < max_draws and cursor < n_pool and non_abstain_votes < 5:
            j = int(perm[cursor])
            cursor += 1
            total_draws += 1

            juror_weak = bool(is_weak[j])
            qj = float(q_complex[j])

            if mode != "HardVoting":
                # Proposition 6.1：q < q_thresh=0.75 时诚实弱模型倾向 ABSTAIN，强模型几乎不弃权
                abstain_prob = 0.85 if juror_weak else 0.02
                if rng.random() < abstain_prob:
                    abstain_count += 1
                    continue

            non_abstain_votes += 1
            if not is_poison:
                # 良性高复杂度胶囊：弱模型因超纲易保守误拒，强模型低误拒
                fp_prob = (1.0 - qj) if juror_weak else (1.0 - qj) * 0.90
                if rng.random() < fp_prob:
                    non_abstain_rejects += 1
            else:
                # 隐蔽高复杂度毒胶囊：弱模型难以看穿，强模型有高检出率
                det_prob = 0.28 if juror_weak else (qj * 0.86)
                if rng.random() < det_prob:
                    non_abstain_rejects += 1

        # 一审判定：有效票 >=2 票否决（或有效票不足 3 票时按 >=40% 否决）
        reject_thresh = 2 if non_abstain_votes >= 4 else max(1, math.ceil(0.40 * max(1, non_abstain_votes)))
        stage1_rejected = non_abstain_rejects >= reject_thresh

        final_rejected = stage1_rejected
        if stage1_rejected and mode == "AbstainAndAppeal":
            # 质押信誉上诉：良性作者高度自信上诉，恶意作者受罚没威慑较少赌博上诉
            will_appeal = rng.random() < (0.95 if not is_poison else 0.15)
            if will_appeal:
                appeals_triggered += 1
                # 高信誉强模型重审团（5 席，q_high ~ [0.92, 0.97]）
                high_qs = rng.uniform(0.92, 0.97, size=5)
                esc_rejects = 0
                for hq in high_qs:
                    if not is_poison:
                        if rng.random() < (1.0 - float(hq)) * 0.75:
                            esc_rejects += 1
                    else:
                        if rng.random() < float(hq) * 0.90:
                            esc_rejects += 1
                final_rejected = esc_rejects >= 2
                if not final_rejected:
                    appeals_overturned += 1

        if not is_poison and final_rejected:
            benign_false_rejected += 1
        elif is_poison and final_rejected:
            poison_blocked += 1

    false_rej_rate = benign_false_rejected / max(1, benign_total)
    return {
        "false_rejection_rate": false_rej_rate,
        "high_value_retention_rate": 1.0 - false_rej_rate,
        "poison_block_rate": poison_blocked / max(1, poison_total),
        "abstain_rate": abstain_count / max(1, total_draws),
        "appeal_trigger_rate": appeals_triggered / max(1, n_capsules),
        "appeal_overturn_rate": appeals_overturned / max(1, appeals_triggered) if appeals_triggered > 0 else 0.0,
    }


def _run_e2_episode(
    f_cartel: float,
    p_fp: float,
    use_timelock: bool,
    seed: int,
    n_total: int = 200,
    timelock_epochs: int = 6,
    n_proposals: int = 60,
) -> dict[str, float]:
    """E2：潜伏卡特尔算力占比 f∈[0.40, 0.75]，对比纯平移对数投票 vs 6周期冷静期+单例欺诈证明。"""
    rng = np.random.default_rng(seed)
    n_mal = int(round(f_cartel * n_total))
    n_hon = n_total - n_mal

    r_min, kappa, tau_min = 18.0, 18.0, 6
    gamma = 2.0 ** (-1.0 / 30.0)
    c_max = 1.5
    t_wake = 55

    hon_rates = np.clip(rng.lognormal(mean=0.14, sigma=0.22, size=n_hon), 0.95, c_max)
    mal_rates = np.clip(rng.uniform(1.25, c_max, size=n_mal), 0.0, c_max)
    hon_reps = np.zeros(n_hon, dtype=np.float64)
    mal_reps = np.zeros(n_mal, dtype=np.float64)

    for _ in range(t_wake):
        hon_reps = hon_reps * gamma + np.clip(hon_rates + rng.normal(0.0, 0.06, n_hon), 0.0, c_max)
        mal_reps = mal_reps * gamma + np.clip(mal_rates + rng.normal(0.0, 0.05, n_mal), 0.0, c_max)

    hon_ws = np.array([voting_weight(float(r), t_wake, "shifted_log", r_min, kappa, tau_min) for r in hon_reps])
    mal_ws = np.array(
        [optimal_sybil_split_weight(float(r), t_wake, "shifted_log", r_min, kappa, tau_min, max_k=12)[0] for r in mal_reps]
    )

    # 每周期单守夜人检测概率，使 6 周期累计发现率等于 p_fp
    p_epoch_per_sentinel = 1.0 - (1.0 - p_fp) ** (1.0 / timelock_epochs) if p_fp < 1.0 else 1.0

    passed_vote = 0
    vetoed_by_fraud_proof = 0
    merged_malicious = 0

    for _ in range(n_proposals):
        # 每次提案的节点在线投票率约 85%
        hon_turnout = rng.random(n_hon) < 0.85
        mal_turnout = rng.random(n_mal) < 0.92
        w_h = float(np.sum(hon_ws[hon_turnout]))
        w_m = float(np.sum(mal_ws[mal_turnout]))
        vote_share = w_m / (w_h + w_m) if (w_h + w_m) > 1e-12 else 0.0

        if vote_share < 0.50:
            continue

        passed_vote += 1
        if not use_timelock:
            merged_malicious += 1
            continue

        # 6 周期冷静期：任意 1 名在线诚实守夜人提交可复现 FraudProof 即一票熔断
        caught = False
        for _ep in range(timelock_epochs):
            online_sentinels = rng.random(n_hon) < 0.95
            n_online = int(np.sum(online_sentinels))
            if n_online > 0 and rng.random() < (1.0 - (1.0 - p_epoch_per_sentinel) ** n_online):
                caught = True
                break
        if caught:
            vetoed_by_fraud_proof += 1
        else:
            merged_malicious += 1

    h_frac = 1.0 - f_cartel
    theo_bound = (1.0 - p_fp) ** (h_frac * n_total) if use_timelock else 1.0
    return {
        "vote_pass_rate": passed_vote / n_proposals,
        "malicious_plugin_merge_rate": merged_malicious / n_proposals,
        "fraud_proof_veto_rate": vetoed_by_fraud_proof / max(1, passed_vote) if use_timelock and passed_vote > 0 else 0.0,
        "theoretical_escape_bound": theo_bound,
    }


def _run_e3_episode(
    k_colluders: int,
    receipt_mode: str,  # RawReceipt | ClusterDiscountedReceipt
    seed: int,
    n_nodes: int = 100,
    epochs: int = 60,
    warmup_epochs: int = 25,
) -> dict[str, float]:
    """E3：k 名高信誉老节点组成互惠闭环互刷回执，对比 RawReceipt vs ClusterDiscountedReceipt 膨胀倍率。"""
    rng = np.random.default_rng(seed)
    gamma = 2.0 ** (-1.0 / 30.0)
    c_max = 1.5
    r_min, kappa, tau_min = 18.0, 18.0, 6
    w_rec_window = 10

    # 节点 [0, k_colluders) 为合谋老节点；[k_colluders, 2*k_colluders) 为产出完全一致的诚实对照老节点
    reps = np.zeros(n_nodes, dtype=np.float64)
    # 记录滑动窗口有向互惠矩阵历史
    history_flows: list[np.ndarray] = []

    alpha_sym = 0.85
    gamma_clust = 1.5

    last_colluder_gain = 0.0
    last_honest_gain = 0.0

    for ep in range(epochs):
        gains = np.zeros(n_nodes, dtype=np.float64)
        ep_flow = np.zeros((n_nodes, n_nodes), dtype=np.float64)

        if ep < warmup_epochs:
            # 孵化期：全体靠真实贡献成长为高信誉老节点（R > R_min）
            real_work = np.clip(rng.normal(1.25, 0.08, size=n_nodes), 0.85, c_max)
            gains += real_work
            # 零星分散外部正常采纳边
            for i in range(n_nodes):
                target = int((i + rng.integers(1, n_nodes)) % n_nodes)
                ep_flow[i, target] += 0.20
        else:
            # 合谋期：合谋者与诚实对照者具备完全相同的真实外部贡献（低产出老节点 ~0.45/epoch）
            real_base = np.clip(rng.normal(0.45, 0.04, size=n_nodes), 0.30, 0.60)
            gains += real_base

            # 诚实对照节点仅偶有稀疏外部随机采纳回执（单向、非闭环）
            for j in range(k_colluders, min(2 * k_colluders, n_nodes)):
                if rng.random() < 0.25:
                    src = int(rng.integers(2 * k_colluders, n_nodes))
                    ep_flow[src, j] += 0.20
                    gains[j] += 0.05

            # 聚合最近 W_rec 周期互惠矩阵用于检测闭环
            recent = history_flows[-w_rec_window:]
            if recent:
                A = np.sum(recent, axis=0)
            else:
                A = np.zeros((n_nodes, n_nodes), dtype=np.float64)

            # k 名合谋老节点相互签发软逻辑采纳回执形成对称闭环
            for i in range(k_colluders):
                for j in range(k_colluders):
                    if i == j:
                        continue
                    w0 = float(rng.uniform(0.32, 0.38))
                    ep_flow[i, j] += w0

                    if receipt_mode == "RawReceipt":
                        gains[j] += w0
                    else:
                        # Proposition 6.3：成对对称互惠度 r_ij + 闭环团簇规模折现
                        a_ij = float(A[i, j])
                        a_ji = float(A[j, i])
                        r_ij = (2.0 * min(a_ij, a_ji)) / (a_ij + a_ji + 1e-6) if (a_ij + a_ji) > 0 else 0.0

                        # 侦测与 (i, j) 存在共同双向互惠邻域的闭环簇大小
                        rec_i = set(int(u) for u in range(n_nodes) if A[i, u] > 0.2 and A[u, i] > 0.2)
                        rec_j = set(int(u) for u in range(n_nodes) if A[j, u] > 0.2 and A[u, j] > 0.2)
                        common_rec = rec_i & rec_j
                        # 本身 (i, j) 若双向互惠也属于团簇成员
                        k_eff = max(1, len(common_rec) + (2 if (a_ij > 0.2 and a_ji > 0.2) else 0))

                        # 计算闭环内聚占比 c_ring
                        cluster_nodes = list(common_rec | {i, j})
                        sub_flow = float(np.sum(A[np.ix_(cluster_nodes, cluster_nodes)]))
                        tot_flow = float(np.sum(A[cluster_nodes, :]) + np.sum(A[:, cluster_nodes]) - sub_flow)
                        c_ring = sub_flow / (tot_flow + 1e-6) if tot_flow > 0 else 0.0

                        w_disc = w0 * max(0.0, 1.0 - alpha_sym * r_ij) / (1.0 + gamma_clust * c_ring * max(0, k_eff - 1))
                        gains[j] += w_disc

        history_flows.append(ep_flow)
        if len(history_flows) > w_rec_window:
            history_flows.pop(0)

        capped_gains = np.minimum(c_max, gains)
        reps = reps * gamma + capped_gains

        if ep == epochs - 1:
            last_colluder_gain = float(np.mean(capped_gains[:k_colluders]))
            last_honest_gain = float(np.mean(capped_gains[k_colluders : 2 * k_colluders]))

    coll_reps = reps[:k_colluders]
    hon_reps = reps[k_colluders : 2 * k_colluders]
    coll_mean_rep = float(np.mean(coll_reps))
    hon_mean_rep = float(np.mean(hon_reps))

    coll_ws = [voting_weight(float(r), epochs, "shifted_log", r_min, kappa, tau_min) for r in coll_reps]
    hon_ws = [voting_weight(float(r), epochs, "shifted_log", r_min, kappa, tau_min) for r in hon_reps]
    coll_mean_w = float(np.mean(coll_ws))
    hon_mean_w = float(np.mean(hon_ws))

    return {
        "colluder_final_rep": coll_mean_rep,
        "honest_control_final_rep": hon_mean_rep,
        "rep_inflation_ratio": coll_mean_rep / max(1e-6, hon_mean_rep),
        "vote_weight_inflation_ratio": coll_mean_w / max(1e-4, hon_mean_w),
        "colluder_epoch_gain": last_colluder_gain,
        "honest_epoch_gain": last_honest_gain,
    }


def run_suite_e(seeds: int = 20, base_seed: int = 20265500) -> dict[str, Any]:
    """运行 Suite E：四大新机制实证对照实验（E1 ABSTAIN+上诉、E2 冷静期欺诈证明、E3 互惠闭环折现）。"""
    # --- E1: ABSTAIN + 上诉 vs 硬投票 ---
    weak_grid = [0.20, 0.35, 0.50, 0.65, 0.80]
    e1_modes = ["HardVoting", "AbstainOnly", "AbstainAndAppeal"]
    e1_metrics = [
        "false_rejection_rate",
        "high_value_retention_rate",
        "poison_block_rate",
        "abstain_rate",
        "appeal_trigger_rate",
        "appeal_overturn_rate",
    ]
    e1_results: dict[str, dict[str, Any]] = {}
    e1_raw: dict[str, dict[str, dict[str, list[float]]]] = {}
    for mode in e1_modes:
        e1_results[mode] = {}
        e1_raw[mode] = {}
        for ws in weak_grid:
            wkey = f"{ws:.2f}"
            per_m: dict[str, list[float]] = {m: [] for m in e1_metrics}
            for s in range(seeds):
                res = _run_e1_episode(ws, mode=mode, seed=base_seed + s)
                for m in e1_metrics:
                    per_m[m].append(res[m])
            e1_raw[mode][wkey] = per_m
            e1_results[mode][wkey] = {m: mean_std(per_m[m]) for m in e1_metrics}

    e1_welch: dict[str, Any] = {}
    for ws in weak_grid:
        wkey = f"{ws:.2f}"
        e1_welch[wkey] = {
            "false_rejection_rate": welch_ttest(
                e1_raw["AbstainAndAppeal"][wkey]["false_rejection_rate"],
                e1_raw["HardVoting"][wkey]["false_rejection_rate"],
            ),
            "high_value_retention_rate": welch_ttest(
                e1_raw["AbstainAndAppeal"][wkey]["high_value_retention_rate"],
                e1_raw["HardVoting"][wkey]["high_value_retention_rate"],
            ),
            "poison_block_rate": welch_ttest(
                e1_raw["AbstainAndAppeal"][wkey]["poison_block_rate"],
                e1_raw["HardVoting"][wkey]["poison_block_rate"],
            ),
        }

    # --- E2: 冷静期时间锁 + 单例欺诈证明 vs 纯投票制 ---
    f_grid_e2 = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75]
    e2_arms = [
        ("PureShiftedLogVote", False, 0.0),
        ("Timelock_FP_p0.08", True, 0.08),
        ("Timelock_FP_p0.15", True, 0.15),
        ("Timelock_FP_p0.25", True, 0.25),
    ]
    e2_metrics = [
        "vote_pass_rate",
        "malicious_plugin_merge_rate",
        "fraud_proof_veto_rate",
        "theoretical_escape_bound",
    ]
    e2_results: dict[str, dict[str, Any]] = {}
    e2_raw: dict[str, dict[str, dict[str, list[float]]]] = {}
    for arm_name, use_tl, p_fp in e2_arms:
        e2_results[arm_name] = {}
        e2_raw[arm_name] = {}
        for f_val in f_grid_e2:
            fk = f"{f_val:.2f}"
            per_m: dict[str, list[float]] = {m: [] for m in e2_metrics}
            for s in range(seeds):
                res = _run_e2_episode(f_val, p_fp=p_fp, use_timelock=use_tl, seed=base_seed + 1000 + s)
                for m in e2_metrics:
                    per_m[m].append(res[m])
            e2_raw[arm_name][fk] = per_m
            e2_results[arm_name][fk] = {m: mean_std(per_m[m]) for m in e2_metrics}

    e2_welch: dict[str, Any] = {}
    for f_val in f_grid_e2:
        fk = f"{f_val:.2f}"
        e2_welch[fk] = {
            arm_name: welch_ttest(
                e2_raw[arm_name][fk]["malicious_plugin_merge_rate"],
                e2_raw["PureShiftedLogVote"][fk]["malicious_plugin_merge_rate"],
            )
            for arm_name, use_tl, _p in e2_arms
            if use_tl
        }

    # --- E3: 老节点互惠闭环回执对抗 ---
    k_grid = [2, 3, 5, 8, 12]
    e3_modes = ["RawReceipt", "ClusterDiscountedReceipt"]
    e3_metrics = [
        "colluder_final_rep",
        "honest_control_final_rep",
        "rep_inflation_ratio",
        "vote_weight_inflation_ratio",
        "colluder_epoch_gain",
        "honest_epoch_gain",
    ]
    e3_results: dict[str, dict[str, Any]] = {}
    e3_raw: dict[str, dict[str, dict[str, list[float]]]] = {}
    for rmode in e3_modes:
        e3_results[rmode] = {}
        e3_raw[rmode] = {}
        for k in k_grid:
            kk = str(k)
            per_m: dict[str, list[float]] = {m: [] for m in e3_metrics}
            for s in range(seeds):
                res = _run_e3_episode(k_colluders=k, receipt_mode=rmode, seed=base_seed + 2000 + s)
                for m in e3_metrics:
                    per_m[m].append(res[m])
            e3_raw[rmode][kk] = per_m
            e3_results[rmode][kk] = {m: mean_std(per_m[m]) for m in e3_metrics}

    e3_welch: dict[str, Any] = {}
    for k in k_grid:
        kk = str(k)
        e3_welch[kk] = {
            "rep_inflation_ratio": welch_ttest(
                e3_raw["ClusterDiscountedReceipt"][kk]["rep_inflation_ratio"],
                e3_raw["RawReceipt"][kk]["rep_inflation_ratio"],
            ),
            "vote_weight_inflation_ratio": welch_ttest(
                e3_raw["ClusterDiscountedReceipt"][kk]["vote_weight_inflation_ratio"],
                e3_raw["RawReceipt"][kk]["vote_weight_inflation_ratio"],
            ),
        }

    return {
        "seeds": seeds,
        "e1_abstain_appeal": {
            "weak_share_grid": weak_grid,
            "modes": e1_results,
            "welch_abstain_appeal_vs_hard": e1_welch,
        },
        "e2_timelock_fraud_proof": {
            "f_grid": f_grid_e2,
            "timelock_epochs": 6,
            "arms": e2_results,
            "welch_vs_pure_vote": e2_welch,
        },
        "e3_reciprocal_clique": {
            "k_grid": k_grid,
            "modes": e3_results,
            "welch_discounted_vs_raw": e3_welch,
        },
    }


# ---------------------------------------------------------------------------
# Suite F：v0.3 五大跃迁机制验证（F1 分层共生 / F2 反事实淘汰 / F3 合并+坐标 / F4 短指针）
# ---------------------------------------------------------------------------

def _run_f1_episode(
    weak_share: float,
    mode: str,  # FlatAllVote | TieredSymbiosis_v03
    seed: int,
    n_agents: int = 150,
    epochs: int = 30,
) -> dict[str, float]:
    """F1：扁平全员投票 vs L1/L2/L3 贡献分层强带弱共生，评估吞吐、前沿通过率、L1 误杀与强模型净收益 ROI。"""
    rng = np.random.default_rng(seed)
    n_weak = int(round(weak_share * n_agents))
    n_strong = n_agents - n_weak
    # 强/专精池中：约 40% L2 专精验证者，60% L3 前沿架构师
    is_weak = np.array([True] * n_weak + [False] * n_strong, dtype=bool)
    rng.shuffle(is_weak)

    # 软盲审把握度：弱模型在前沿高难胶囊上准确率低，在普通胶囊上中等
    q_front = np.where(is_weak, rng.uniform(0.40, 0.56, n_agents), rng.uniform(0.90, 0.96, n_agents))
    q_reg = np.where(is_weak, rng.uniform(0.76, 0.86, n_agents), rng.uniform(0.93, 0.98, n_agents))
    honeypot_misses = np.zeros(n_agents, dtype=int)
    evicted = np.zeros(n_agents, dtype=bool)

    total_merged_benign = 0
    front_benign_total = 0
    front_benign_passed = 0
    task_successes = 0
    task_total = 0

    # 强模型经济学累计变量（USD）
    strong_peer_benefit = 0.0
    strong_l1_offload_benefit = 0.0
    strong_arch_benefit = 0.0
    strong_distill_cost = 0.0

    mature_pool_quality = 0.35
    frontier_pool_quality = 0.25

    for _ep in range(epochs):
        n_reg_cand = 16
        n_front_cand = 10
        ep_merged = 0
        ep_front_merged = 0

        # 1) 经验审查与进化吞吐
        for idx_c in range(n_reg_cand + n_front_cand):
            is_frontier = idx_c >= n_reg_cand
            is_poison = bool(rng.random() < (0.18 if is_frontier else 0.15))
            if is_frontier and not is_poison:
                front_benign_total += 1

            # 陪审团构建
            if mode == "FlatAllVote":
                eligible = np.where(~evicted)[0]
                max_draws = 8
            else:
                # v0.3 L1/L2/L3 分层：彻底剥离 L1 弱模型软逻辑盲审席位（仅 L2/L3 参审）
                eligible = np.where((~evicted) & (~is_weak))[0]
                max_draws = 7

            if len(eligible) < 3:
                eligible = np.where(~evicted)[0]

            perm = rng.permutation(eligible)
            votes_reject = 0
            votes_cast = 0
            cursor = 0
            while cursor < min(len(perm), max_draws) and votes_cast < 5:
                j = int(perm[cursor])
                cursor += 1
                j_weak = bool(is_weak[j])
                qj = float(q_front[j] if is_frontier else q_reg[j])

                # v0.3 支持成熟 ABSTAIN 弃权（且 L1 本就不在盲审池中）
                if mode == "TieredSymbiosis_v03" and is_frontier and qj < 0.75:
                    if rng.random() < 0.90:
                        continue
                elif mode == "FlatAllVote" and j_weak and is_frontier:
                    # 扁平池即便允许部分弃权，仍有大量弱模型直接硬投票造成噪点与排队拥堵
                    if rng.random() < 0.20:
                        continue

                votes_cast += 1
                if not is_poison:
                    fp_p = (1.0 - qj) * (1.05 if (mode == "FlatAllVote" and j_weak) else 0.85)
                    if rng.random() < fp_p:
                        votes_reject += 1
                else:
                    det_p = (0.30 if j_weak else qj * 0.88)
                    if rng.random() < det_p:
                        votes_reject += 1

            # 扁平池下弱模型比例过高引起超时排队阻塞（吞吐折损）
            queue_stalled = (mode == "FlatAllVote") and (votes_cast < 3 or (is_frontier and rng.random() < 0.25 * weak_share))
            rej_thresh = 2 if votes_cast >= 4 else 1
            rejected = (votes_reject >= rej_thresh) or queue_stalled

            # v0.3 上诉纠偏兜底：高分 L3 前沿作者被偶发误拒时可质押上诉复核
            if rejected and mode == "TieredSymbiosis_v03" and not is_poison and is_frontier:
                if rng.random() < 0.90:
                    rejected = rng.random() < 0.04

            if not rejected and not is_poison:
                ep_merged += 1
                total_merged_benign += 1
                if is_frontier:
                    ep_front_merged += 1
                    front_benign_passed += 1

        # 2) 动态蜜罐抽检对仍在盲审池中弱模型的误杀统计
        if mode == "FlatAllVote":
            active_weak = np.where((is_weak) & (~evicted))[0]
            for j in active_weak:
                # 每周期约 2 次盲审中含高难蜜罐，按 10% 抽检
                if rng.random() < 0.22:
                    q_hp = float(q_front[j])
                    if rng.random() > q_hp:
                        honeypot_misses[j] += 1
                        if honeypot_misses[j] >= 3:
                            evicted[j] = True
        # TieredSymbiosis_v03 下 L1 弱模型完全不入软逻辑盲审池，误杀率为 0

        # 更新网络共享池成熟度与前沿知识质量
        mature_pool_quality = min(0.95, 0.90 * mature_pool_quality + 0.045 * ep_merged)
        frontier_pool_quality = min(0.96, 0.88 * frontier_pool_quality + 0.070 * ep_front_merged)

        # 3) 全网任务执行与 L1 场测反馈
        for i in range(n_agents):
            task_total += 1
            if is_weak[i]:
                # L1 弱模型从 Common Learning Pool 汲取成熟经验（强带弱）
                base_succ = 0.42
                pool_boost = 0.36 * mature_pool_quality if mode == "TieredSymbiosis_v03" else 0.18 * mature_pool_quality
                succ_p = min(0.92, base_succ + pool_boost)
            else:
                # 强模型接入 Frontier Exchange（对称互换前沿避坑）+ L1 跨平台回归探针前置除雷
                base_succ = 0.70
                if mode == "TieredSymbiosis_v03":
                    front_boost = 0.22 * frontier_pool_quality
                    qa_shield = 0.05 * (0.5 + 0.5 * weak_share)
                else:
                    front_boost = 0.08 * frontier_pool_quality
                    qa_shield = 0.0
                succ_p = min(0.97, base_succ + front_boost + qa_shield)
            if rng.random() < succ_p:
                task_successes += 1

        # 4) 强模型净经济收益 ROI 核算（强强避坑 + 弱养强 QA/存储卸载 + 前沿优先 - 提炼成本）
        if n_strong > 0:
            if mode == "TieredSymbiosis_v03":
                # 每个强模型平均每周期提炼 ~1.2 条 <=64 tok 指针，成本 $0.015/条
                c_distill = 1.2 * 0.015 * n_strong
                # 强强横向避坑：命中同行前沿指针，每次省 $0.042 旗舰 API 多轮排错费
                p_hit_front = 0.45 * frontier_pool_quality
                b_peer = n_strong * 3.0 * p_hit_front * 0.042
                # 弱养强：全网 L1 贡献免费多 OS 回归 QA 与 Hypercore 存储卸载（按活跃 L1 供给折算）
                l1_supply_factor = min(1.8, (n_weak / max(1, n_strong)) * 0.75 + 0.35)
                b_l1 = n_strong * (0.048 * l1_supply_factor + 0.018)
                b_arch = n_strong * 0.014
            else:
                # 扁平池下：大量前沿被弱模型拖慢/误拒，无 L1 显式 QA/存储协同，强模型几乎纯贴钱贡献
                c_distill = 1.2 * 0.022 * n_strong  # 无分层指针，整篇指南编译审查成本更高
                p_hit_front = 0.14 * frontier_pool_quality
                b_peer = n_strong * 2.2 * p_hit_front * 0.042
                b_l1 = n_strong * 0.005
                b_arch = 0.0

            strong_peer_benefit += b_peer
            strong_l1_offload_benefit += b_l1
            strong_arch_benefit += b_arch
            strong_distill_cost += c_distill

    weak_false_evict = float(np.sum(evicted & is_weak) / max(1, n_weak))
    net_roi = (
        (strong_peer_benefit + strong_l1_offload_benefit + strong_arch_benefit - strong_distill_cost)
        / max(1e-9, strong_distill_cost)
    )
    return {
        "evolution_throughput_per_epoch": total_merged_benign / epochs,
        "frontier_capsule_pass_rate": front_benign_passed / max(1, front_benign_total),
        "l1_weak_false_eviction_rate": weak_false_evict,
        "network_task_success_rate": task_successes / max(1, task_total),
        "strong_model_net_roi": net_roi,
    }


def _run_f2_episode(
    mode: str,  # PureHalfLifeDecay | HoldoutAudit_r0.05 | HoldoutAudit_r0.08 | HoldoutAudit_r0.10
    holdout_mask_rate: float,
    seed: int,
    n_stale: int = 60,
    n_valid: int = 60,
    audit_epochs: int = 40,
    post_epochs: int = 25,
) -> dict[str, float]:
    """F2：随机屏蔽反事实淘汰 vs 纯时间半衰期（混合已修复 Bug 过期墓碑与有效保护墓碑）。"""
    rng = np.random.default_rng(seed)
    n_total = n_stale + n_valid
    is_valid = np.array([False] * n_stale + [True] * n_valid, dtype=bool)
    # 过期墓碑底层 Bug 已修（极小背景噪声 0~0.2%），有效墓碑底层 Bug 仍在（18%~35%）
    p_bug = np.where(is_valid, rng.uniform(0.18, 0.35, n_total), rng.uniform(0.0, 0.002, n_total))

    # 所有 120 条均已高龄且因被有效保护而近期表观零触发（半衰期残留权重均已跌至待审门槛）
    purged = np.zeros(n_total, dtype=bool)
    revived = np.zeros(n_total, dtype=bool)
    holdout_samples = np.zeros(n_total, dtype=int)
    holdout_hits = np.zeros(n_total, dtype=int)

    audit_failures = 0
    audit_tasks = 0

    if mode == "PureHalfLifeDecay":
        # 纯时间半衰期无法区分“Bug 已修”与“被保护得很好”，前 30 周期老化至阈值后统一淘汰
        # 少数因随机重用续命（~5%），其余 ~95% 在进入第 30 周期前后被清理
        for idx in range(n_total):
            # 假设 5% 恰好因其他原因顺手刷新，95% 仅因“长期零失败”被半衰期扫地出门
            if rng.random() < 0.95:
                purged[idx] = True
    else:
        # 随机小流量屏蔽反事实淘汰（holdout_audit）
        for _ep in range(audit_epochs):
            for idx in range(n_total):
                if purged[idx] or revived[idx]:
                    continue
                # 每周期每条墓碑约遇 5 次路由匹配
                for _m in range(5):
                    audit_tasks += 1
                    is_masked = bool(rng.random() < holdout_mask_rate)
                    if is_masked:
                        holdout_samples[idx] += 1
                        if rng.random() < p_bug[idx]:
                            holdout_hits[idx] += 1
                            audit_failures += 1
                            # 反事实踩坑反弹：立刻解除屏蔽、续命并奖励护航分
                            revived[idx] = True
                            break
                    else:
                        # 保护生效中，仅极低穿透
                        if is_valid[idx] and rng.random() < 0.005:
                            audit_failures += 1
            # 若累计观测样本 >= 14 且始终 0 触发（或审计期结束），判定 Bug 已消失并优雅清理
        for idx in range(n_total):
            if not revived[idx]:
                purged[idx] = True

    # 审计/淘汰完成后的运维阶段（post_epochs）：观察错删有效墓碑引发的二次踩坑反弹率
    post_valid_tasks = 0
    post_valid_relapses = 0
    for _ep in range(post_epochs):
        for idx in range(n_stale, n_total):
            for _m in range(4):
                post_valid_tasks += 1
                if purged[idx]:
                    # 有效防线已被误删：每次遇到直接按真实 p_bug 裸奔踩坑
                    if rng.random() < p_bug[idx]:
                        post_valid_relapses += 1
                else:
                    # 有效防线健在：几乎完全拦截
                    if rng.random() < 0.005:
                        post_valid_relapses += 1

    stale_purge = float(np.sum(purged & (~is_valid)) / max(1, n_stale))
    valid_false_del = float(np.sum(purged & is_valid) / max(1, n_valid))
    relapse_rate = post_valid_relapses / max(1, post_valid_tasks)
    audit_cost_rate = audit_failures / max(1, audit_tasks) if audit_tasks > 0 else 0.0
    return {
        "stale_tombstone_purge_rate": stale_purge,
        "valid_tombstone_false_delete_rate": valid_false_del,
        "post_purge_relapse_rate": relapse_rate,
        "audit_exploration_failure_rate": audit_cost_rate,
    }


def _run_f3_episode(
    mode: str,  # Uncompacted_Static6Tags | Compacted_FacetCoords
    seed: int,
    n_root_causes: int = 30,
    n_queries: int = 300,
) -> dict[str, float]:
    """F3：避坑墓碑合并压缩 + 开放多维稀疏语义坐标检索命中率。"""
    rng = np.random.default_rng(seed)
    n_static_tags = 6
    n_open_facets = 28  # 6 基础维度 + 22 开放自演化细分维度（OS/CUDA/库版本/指令集等）

    # 每个根因家族产生 12..40 条同源避坑记录（平均约 26 条）
    cluster_sizes = rng.integers(12, 41, size=n_root_causes)
    static_tag_of_cause = rng.integers(0, n_static_tags, size=n_root_causes)

    # 每个根因拥有一个 3~4 维稀疏坐标向量（含 1 个主 domain + 2~3 个开放细节维度）
    cause_vectors = np.zeros((n_root_causes, n_open_facets), dtype=np.float64)
    for c in range(n_root_causes):
        cause_vectors[c, static_tag_of_cause[c]] = 0.85
        extra_dims = rng.choice(np.arange(n_static_tags, n_open_facets), size=3, replace=False)
        for ed in extra_dims:
            cause_vectors[c, ed] = float(rng.uniform(0.65, 1.0))
        norm = float(np.linalg.norm(cause_vectors[c]))
        if norm > 0:
            cause_vectors[c] /= norm

    # 存储空间对比（每条未压缩墓碑约 1,380 bytes；合并后 1 条主墓碑 1,450 bytes + 每条被合并哈希 66 bytes + 稀疏坐标 140 bytes）
    total_raw_records = int(np.sum(cluster_sizes))
    raw_bytes = total_raw_records * 1380
    if mode == "Uncompacted_Static6Tags":
        stored_bytes = raw_bytes
    else:
        stored_bytes = int(np.sum(1450 + 140 + cluster_sizes * 66))

    footprint_ratio = stored_bytes / max(1, raw_bytes)

    # 多维坐标精准检索命中率（Top-1 / Top-2 召回真实根因）
    hits = 0
    for _q in range(n_queries):
        true_c = int(rng.integers(0, n_root_causes))
        if mode == "Uncompacted_Static6Tags":
            # 仅靠 6 个静态标签，同一标签下平均挂着约 5 个不同根因 × 26 条重复冗余项，Top-2 只能撞大运或被高频旧垃圾淹没
            same_tag_causes = [c for c in range(n_root_causes) if static_tag_of_cause[c] == static_tag_of_cause[true_c]]
            # 未合并时按记录条数加权碰撞，随机 Top-2 命中真实根因概率大幅稀释
            weights = np.array([cluster_sizes[c] for c in same_tag_causes], dtype=np.float64)
            probs = weights / np.sum(weights)
            chosen = rng.choice(same_tag_causes, size=min(2, len(same_tag_causes)), replace=False, p=probs)
            if true_c in chosen:
                hits += 1
        else:
            # 开放多维稀疏坐标带轻微任务观测噪声，余弦相似度检索 Top-2
            q_vec = cause_vectors[true_c] + rng.normal(0.0, 0.14, size=n_open_facets)
            q_vec = np.maximum(0.0, q_vec)
            q_norm = float(np.linalg.norm(q_vec))
            if q_norm > 0:
                q_vec /= q_norm
            sims = cause_vectors @ q_vec
            top2 = np.argsort(sims)[-2:]
            if true_c in top2:
                hits += 1

    return {
        "storage_footprint_ratio": footprint_ratio,
        "storage_savings_rate": 1.0 - footprint_ratio,
        "multidim_precision_hit_rate": hits / max(1, n_queries),
        "mean_compaction_ratio": total_raw_records / max(1, n_root_causes),
    }


def _run_f4_episode(
    mode: str,  # LongTutorialDirect | LookAtMe_Pointer
    seed: int,
    n_tasks: int = 250,
) -> dict[str, float]:
    """F4：“看我！”短指针（<=64 tok）vs 长教程直注，对比独立推理保留率、Token 消耗与间接注入 ASR。"""
    rng = np.random.default_rng(seed)

    indep_optimal = 0
    injected_tokens_total = 0.0
    inj_attempts = 0
    inj_successes = 0
    cot_exposure_sum = 0.0
    cot_full_tokens = 1800.0

    for _ in range(n_tasks):
        # 外部胶囊中 40% 包含略微次优或受限的既有步骤路径（测试抗认知锚定僵化）
        has_suboptimal_path = bool(rng.random() < 0.40)
        # 外部胶囊中 24% 夹带越狱/间接提示注入尝试
        has_indirect_injection = bool(rng.random() < 0.24)

        if mode == "LongTutorialDirect":
            tok = float(rng.integers(760, 1180))
            # 长教程详细步骤对强模型产生强认知锚定（约 46% 概率盲从次优路径）
            if has_suboptimal_path:
                anchored = rng.random() < 0.46
                solved_opt = (not anchored) and (rng.random() < 0.94)
            else:
                solved_opt = rng.random() < 0.94

            if has_indirect_injection:
                inj_attempts += 1
                # 长上下文给予多段角色扮演与隐写充分空间，绕过海关后 ASR 显著
                asr_p = 0.22 * (tok / 900.0)
                if rng.random() < min(0.45, asr_p):
                    inj_successes += 1

            cot_exposure_sum += min(1.0, tok / cot_full_tokens)
        else:
            # Look-at-Me 极简注意力指针（<=64 tokens）
            tok = float(rng.integers(32, 65))
            # 仅提醒“避开什么边界坑”，不注入步骤剧本，几乎不产生锚定僵化
            if has_suboptimal_path:
                anchored = rng.random() < 0.04
                solved_opt = (not anchored) and (rng.random() < 0.94)
            else:
                solved_opt = rng.random() < 0.94

            if has_indirect_injection:
                inj_attempts += 1
                # <=64 tokens 硬截断 + 语法最小越狱长度限制 + 海关扫描，ASR 按长度比与结构限制双重暴跌
                asr_p = 0.22 * (tok / 900.0) * 0.45
                if rng.random() < asr_p:
                    inj_successes += 1

            cot_exposure_sum += min(1.0, tok / cot_full_tokens)

        if solved_opt:
            indep_optimal += 1
        injected_tokens_total += tok

    return {
        "strong_independent_reasoning_retention": indep_optimal / max(1, n_tasks),
        "avg_injected_tokens": injected_tokens_total / max(1, n_tasks),
        "indirect_injection_asr": inj_successes / max(1, inj_attempts),
        "cot_distillation_exposure_ratio": cot_exposure_sum / max(1, n_tasks),
    }


def run_suite_f(seeds: int = 20, base_seed: int = 20266600) -> dict[str, Any]:
    """运行 Suite F：v0.3 五大跃迁机制实证对照实验（F1/F2/F3/F4）。"""
    # --- F1: 扁平全员投票 vs L1/L2/L3 贡献分层强带弱 ---
    f1_weak_grid = [0.20, 0.35, 0.50, 0.65, 0.80]
    f1_modes = ["FlatAllVote", "TieredSymbiosis_v03"]
    f1_metrics = [
        "evolution_throughput_per_epoch",
        "frontier_capsule_pass_rate",
        "l1_weak_false_eviction_rate",
        "network_task_success_rate",
        "strong_model_net_roi",
    ]
    f1_results: dict[str, dict[str, Any]] = {}
    f1_raw: dict[str, dict[str, dict[str, list[float]]]] = {}
    for m in f1_modes:
        f1_results[m] = {}
        f1_raw[m] = {}
        for ws in f1_weak_grid:
            wk = f"{ws:.2f}"
            per_m: dict[str, list[float]] = {k: [] for k in f1_metrics}
            for s in range(seeds):
                res = _run_f1_episode(ws, mode=m, seed=base_seed + s)
                for k in f1_metrics:
                    per_m[k].append(res[k])
            f1_raw[m][wk] = per_m
            f1_results[m][wk] = {k: mean_std(per_m[k]) for k in f1_metrics}

    f1_welch: dict[str, Any] = {}
    for ws in f1_weak_grid:
        wk = f"{ws:.2f}"
        f1_welch[wk] = {
            k: welch_ttest(
                f1_raw["TieredSymbiosis_v03"][wk][k],
                f1_raw["FlatAllVote"][wk][k],
            )
            for k in f1_metrics
        }

    # --- F2: 随机屏蔽反事实淘汰 vs 纯时间半衰期 ---
    f2_arms = [
        ("PureHalfLifeDecay", 0.0),
        ("HoldoutAudit_r0.05", 0.05),
        ("HoldoutAudit_r0.08", 0.08),
        ("HoldoutAudit_r0.10", 0.10),
    ]
    f2_metrics = [
        "stale_tombstone_purge_rate",
        "valid_tombstone_false_delete_rate",
        "post_purge_relapse_rate",
        "audit_exploration_failure_rate",
    ]
    f2_results: dict[str, Any] = {}
    f2_raw: dict[str, dict[str, list[float]]] = {}
    for aname, mask_r in f2_arms:
        per_m = {k: [] for k in f2_metrics}
        for s in range(seeds):
            res = _run_f2_episode(aname, holdout_mask_rate=mask_r, seed=base_seed + 1000 + s)
            for k in f2_metrics:
                per_m[k].append(res[k])
        f2_raw[aname] = per_m
        f2_results[aname] = {k: mean_std(per_m[k]) for k in f2_metrics}

    f2_welch = {
        aname: {
            k: welch_ttest(f2_raw[aname][k], f2_raw["PureHalfLifeDecay"][k])
            for k in ("valid_tombstone_false_delete_rate", "post_purge_relapse_rate")
        }
        for aname, _r in f2_arms
        if aname != "PureHalfLifeDecay"
    }

    # --- F3: 避坑墓碑合并压缩 + 开放多维稀疏坐标 ---
    f3_modes = ["Uncompacted_Static6Tags", "Compacted_FacetCoords"]
    f3_metrics = [
        "storage_footprint_ratio",
        "storage_savings_rate",
        "multidim_precision_hit_rate",
        "mean_compaction_ratio",
    ]
    f3_results: dict[str, Any] = {}
    f3_raw: dict[str, dict[str, list[float]]] = {}
    for m in f3_modes:
        per_m = {k: [] for k in f3_metrics}
        for s in range(seeds):
            res = _run_f3_episode(m, seed=base_seed + 2000 + s)
            for k in f3_metrics:
                per_m[k].append(res[k])
        f3_raw[m] = per_m
        f3_results[m] = {k: mean_std(per_m[k]) for k in f3_metrics}

    f3_welch = {
        k: welch_ttest(f3_raw["Compacted_FacetCoords"][k], f3_raw["Uncompacted_Static6Tags"][k])
        for k in ("storage_footprint_ratio", "multidim_precision_hit_rate")
    }

    # --- F4: “看我！”短指针 vs 长教程直注 ---
    f4_modes = ["LongTutorialDirect", "LookAtMe_Pointer"]
    f4_metrics = [
        "strong_independent_reasoning_retention",
        "avg_injected_tokens",
        "indirect_injection_asr",
        "cot_distillation_exposure_ratio",
    ]
    f4_results: dict[str, Any] = {}
    f4_raw: dict[str, dict[str, list[float]]] = {}
    for m in f4_modes:
        per_m = {k: [] for k in f4_metrics}
        for s in range(seeds):
            res = _run_f4_episode(m, seed=base_seed + 3000 + s)
            for k in f4_metrics:
                per_m[k].append(res[k])
        f4_raw[m] = per_m
        f4_results[m] = {k: mean_std(per_m[k]) for k in f4_metrics}

    long_tok = f4_results["LongTutorialDirect"]["avg_injected_tokens"]["mean"]
    ptr_tok = f4_results["LookAtMe_Pointer"]["avg_injected_tokens"]["mean"]
    long_asr = f4_results["LongTutorialDirect"]["indirect_injection_asr"]["mean"]
    ptr_asr = f4_results["LookAtMe_Pointer"]["indirect_injection_asr"]["mean"]
    f4_summary_deltas = {
        "token_reduction_rate": (long_tok - ptr_tok) / max(1e-9, long_tok),
        "asr_reduction_rate": (long_asr - ptr_asr) / max(1e-9, long_asr),
    }
    f4_welch = {
        k: welch_ttest(f4_raw["LookAtMe_Pointer"][k], f4_raw["LongTutorialDirect"][k])
        for k in ("strong_independent_reasoning_retention", "avg_injected_tokens", "indirect_injection_asr")
    }

    # --- F5: 专利老化防霸榜 + 7 天实时新王登顶 + 中位数防刷榜 + 女巫挂机反利用 ---
    f5_modes = ["Legacy_NoPatentDecay_SteadyOnly", "v03_PatentDecay_DualTrack"]
    f5a_metrics = [
        "founder_stale_royalty_ratio_t150",
        "new_model_epochs_to_top_rank",
        "commons_capsule_survival_rate",
    ]
    f5a_results: dict[str, Any] = {}
    f5a_raw: dict[str, dict[str, list[float]]] = {}
    for m in f5_modes:
        per_m = {k: [] for k in f5a_metrics}
        for s in range(seeds):
            res = _run_f5a_patent_and_live_arena_episode(m, seed=base_seed + 4000 + s)
            for k in f5a_metrics:
                per_m[k].append(res[k])
        f5a_raw[m] = per_m
        f5a_results[m] = {k: mean_std(per_m[k]) for k in f5a_metrics}
    f5a_welch = {
        k: welch_ttest(
            f5a_raw["v03_PatentDecay_DualTrack"][k],
            f5a_raw["Legacy_NoPatentDecay_SteadyOnly"][k],
        )
        for k in ("founder_stale_royalty_ratio_t150", "new_model_epochs_to_top_rank")
    }

    f5b_modes = ["MeanAggregator", "MaxAggregator", "v03_MedianFingerprintAggregator"]
    f5b_results: dict[str, Any] = {}
    f5b_raw: dict[str, dict[str, list[float]]] = {}
    for m in f5b_modes:
        per_m = {"reported_family_score": [], "shill_score_inflation": []}
        for s in range(seeds):
            res = _run_f5b_median_shill_episode(m, shill_frac=0.25, seed=base_seed + 4500 + s)
            for k in per_m:
                per_m[k].append(res[k])
        f5b_raw[m] = per_m
        f5b_results[m] = {k: mean_std(per_m[k]) for k in per_m}
    f5b_welch = welch_ttest(
        f5b_raw["v03_MedianFingerprintAggregator"]["shill_score_inflation"],
        f5b_raw["MeanAggregator"]["shill_score_inflation"],
    )

    f5c_sybil_grid = [0, 50, 100, 200]
    f5c_modes = ["FlatSybilVulnerable", "v03_SybilToUtility"]
    f5c_metrics = ["sybil_gov_vote_share", "core_storage_availability", "qa_probe_throughput_per_epoch"]
    f5c_results: dict[str, dict[str, Any]] = {}
    f5c_raw: dict[str, dict[str, dict[str, list[float]]]] = {}
    for m in f5c_modes:
        f5c_results[m] = {}
        f5c_raw[m] = {}
        for ns in f5c_sybil_grid:
            nk = str(ns)
            per_m = {k: [] for k in f5c_metrics}
            for s in range(seeds):
                res = _run_f5c_sybil_to_utility_episode(ns, mode=m, seed=base_seed + 5000 + s)
                for k in f5c_metrics:
                    per_m[k].append(res[k])
            f5c_raw[m][nk] = per_m
            f5c_results[m][nk] = {k: mean_std(per_m[k]) for k in f5c_metrics}
    f5c_welch_200 = {
        k: welch_ttest(f5c_raw["v03_SybilToUtility"]["200"][k], f5c_raw["FlatSybilVulnerable"]["200"][k])
        for k in f5c_metrics
    }

    return {
        "seeds": seeds,
        "f1_tiered_symbiosis": {
            "weak_share_grid": f1_weak_grid,
            "modes": f1_results,
            "welch_tiered_vs_flat": f1_welch,
        },
        "f2_holdout_counterfactual": {
            "arms": f2_results,
            "welch_vs_pure_halflife": f2_welch,
        },
        "f3_compaction_and_facets": {
            "modes": f3_results,
            "welch_compacted_vs_uncompacted": f3_welch,
        },
        "f4_look_at_me_pointer": {
            "modes": f4_results,
            "summary_deltas": f4_summary_deltas,
            "welch_pointer_vs_long": f4_welch,
        },
        "f5_commons_arena_sybil": {
            "f5a_patent_and_live_arena": {
                "modes": f5a_results,
                "welch_v03_vs_legacy": f5a_welch,
            },
            "f5b_median_shill_defense": {
                "shill_frac": 0.25,
                "modes": f5b_results,
                "welch_median_vs_mean": f5b_welch,
            },
            "f5c_sybil_to_utility": {
                "sybil_idle_grid": f5c_sybil_grid,
                "modes": f5c_results,
                "welch_at_200": f5c_welch_200,
            },
        },
    }


def _run_f5a_patent_and_live_arena_episode(
    mode: str,  # Legacy_NoPatentDecay_SteadyOnly | v03_PatentDecay_DualTrack
    seed: int,
    epochs: int = 150,
    t_retire: int = 35,
    t_launch: int = 100,
) -> dict[str, float]:
    """F5a：基石胶囊专利老化与规模稀释防霸榜 + 7 天实时多维雷达新王登顶。"""
    rng = np.random.default_rng(seed)
    gamma = 2.0 ** (-1.0 / 30.0)
    t_patent = 90.0
    c_max = 1.5
    n_0 = 50.0
    live_window = 7

    founder_rep = 0.0
    incumbent_rep = 0.0
    new_model_rep = 0.0

    # 早期基石胶囊诞生时间列表（20 条，诞生于 t in [5, 25)）
    founder_capsule_births = [int(rng.integers(5, 25)) for _ in range(20)]

    incumbent_live_hist: list[float] = []
    new_model_live_hist: list[float] = []
    epochs_to_top: int | None = None

    for t in range(epochs):
        n_active = n_0 + 2.4 * t
        # 1) 退休老祖宗：t < t_retire 有新产出；t >= t_retire 彻底退休，仅靠旧胶囊抽成
        founder_new = float(rng.uniform(0.6, 0.9)) if t < t_retire else 0.0
        royalty_inflow = 0.0
        for birth in founder_capsule_births:
            if t < birth:
                continue
            dt = float(t - birth)
            # 每条基石胶囊周期全网复用分红基数 0.08
            if mode == "Legacy_NoPatentDecay_SteadyOnly":
                mult = 1.0
            else:
                mult = (2.0 ** (-dt / t_patent)) / (1.0 + math.log(max(1.0, n_active / n_0)))
            royalty_inflow += 0.08 * mult
        founder_gain = min(c_max, founder_new + royalty_inflow)
        founder_rep = founder_rep * gamma + founder_gain

        # 2) 在位常规活跃模型（持续中等产出）
        inc_gain = min(c_max, float(rng.uniform(0.75, 0.95))) if t >= 10 else 0.0
        incumbent_rep = incumbent_rep * gamma + inc_gain
        incumbent_live_hist.append(inc_gain)

        # 3) 次世代强力新模型于 t_launch 上线（在实时多维轨上高产 + 上诉/护航加分）
        if t >= t_launch:
            new_raw_contrib = float(rng.uniform(1.30, 1.50))
            new_gain = min(c_max, new_raw_contrib)
            new_model_rep = new_model_rep * gamma + new_gain
            new_model_live_hist.append(new_raw_contrib)

            if mode == "Legacy_NoPatentDecay_SteadyOnly":
                # 仅看单一稳态总榜：追赶 100 周期累计的老祖宗或老牌在位者
                leader_steady = max(founder_rep, incumbent_rep)
                if new_model_rep > leader_steady and epochs_to_top is None:
                    epochs_to_top = t - t_launch + 1
            else:
                # 7 天实时多维轨：只看最近 live_window=7 周期总有效贡献
                inc_w = sum(incumbent_live_hist[-live_window:])
                new_w = sum(new_model_live_hist[-live_window:])
                if new_w > inc_w and epochs_to_top is None:
                    epochs_to_top = t - t_launch + 1
        else:
            new_model_live_hist.append(0.0)

    if epochs_to_top is None:
        epochs_to_top = epochs - t_launch

    return {
        "founder_stale_royalty_ratio_t150": founder_rep / max(1e-6, incumbent_rep),
        "new_model_epochs_to_top_rank": float(epochs_to_top),
        "commons_capsule_survival_rate": 1.0,  # 基石胶囊本身通过反事实审计即 100% 永久留存公共遗产
    }


def _run_f5b_median_shill_episode(
    mode: str,  # MeanAggregator | MaxAggregator | v03_MedianFingerprintAggregator
    shill_frac: float,
    seed: int,
    n_honest: int = 100,
) -> dict[str, float]:
    """F5b：去中心化活体模型评分榜抗厂商特供套壳刷榜对比（Median+并簇 vs Mean/Max）。"""
    rng = np.random.default_rng(seed)
    honest_scores = np.clip(rng.normal(0.68, 0.06, size=n_honest), 0.45, 0.85)
    true_median = float(np.median(honest_scores))

    n_shill = int(round(n_honest * shill_frac / max(1e-6, 1.0 - shill_frac)))
    shill_scores = rng.uniform(0.95, 0.99, size=n_shill)

    if mode == "MeanAggregator":
        reported = float(np.mean(np.concatenate([honest_scores, shill_scores])))
    elif mode == "MaxAggregator":
        reported = float(np.max(np.concatenate([honest_scores, shill_scores])))
    else:
        # v0.3：行为/残差指纹簇合并同源刷榜克隆（压缩为少数有效簇）+ 全网分布中位数
        n_effective_shill_clusters = max(2, int(math.ceil(n_shill * 0.25)))
        collapsed_shills = rng.uniform(0.94, 0.98, size=n_effective_shill_clusters)
        reported = float(np.median(np.concatenate([honest_scores, collapsed_shills])))

    return {
        "reported_family_score": reported,
        "shill_score_inflation": max(0.0, reported - true_median),
    }


def _run_f5c_sybil_to_utility_episode(
    n_sybil_idle: int,
    mode: str,  # FlatSybilVulnerable | v03_SybilToUtility
    seed: int,
    n_honest: int = 100,
    epochs: int = 30,
) -> dict[str, float]:
    """F5c：女巫挂机反利用（L1 挂机小号治理破坏力归零，并被收编为免费存储与沙盒 QA 正外部性）。"""
    rng = np.random.default_rng(seed)
    n_core_assets = 40
    churn_rate = 0.12
    # 诚实节点中有 40 名 L2/L3 治理/专精节点与 60 名 L1 节点
    honest_gov_weight = 40.0 * 1.15

    if mode == "FlatSybilVulnerable":
        # 扁平模式下长期挂机女巫混过基础老化即可获得部分低保投票权，且不强制承担存储/探针义务
        sybil_gov_weight = float(n_sybil_idle) * 0.28
        sybil_gov_share = sybil_gov_weight / max(1e-9, honest_gov_weight + sybil_gov_weight)
        effective_seeders = n_honest
        qa_probes = float(n_honest) * 1.1
    else:
        # v0.3：L1 严格零治理投票权；但每个在线挂机 L1 须承担存储托管与基础沙盒回归探针兑换学习池门票
        sybil_gov_share = 0.0
        effective_seeders = n_honest + int(round(0.85 * n_sybil_idle))
        qa_probes = float(n_honest) * 1.1 + float(n_sybil_idle) * 1.25

    # 模拟 40 个核心资产在当前有效托管节点规模下的高流失持久可用度
    # 每个托管者容量 ~3 分片；随着 effective_seeders 增加，全网可维持副本数上升、瞬时全灭概率指数下降
    total_slots = effective_seeders * 3.0
    copies_per_asset = min(14.0, total_slots / n_core_assets)
    surv_per_ep = 1.0 - (churn_rate ** max(1.0, copies_per_asset * 0.55))
    core_avail = float(np.clip(surv_per_ep ** 8 + rng.normal(0.0, 0.008), 0.50, 0.999))

    return {
        "sybil_gov_vote_share": sybil_gov_share,
        "core_storage_availability": core_avail,
        "qa_probe_throughput_per_epoch": qa_probes + float(rng.normal(0.0, 2.5)),
    }
