"""统计检验与度量工具模块（仅依赖标准库 math 与 numpy）。

实现：
1. 正则化不完全 Beta 函数 I_x(a, b)（连分式 Lentz 迭代法）
2. Welch 双尾 t 检验（含 Welch-Satterthwaite 精确自由度与精确 p 值）
3. Cohen's d 效应量
4. 基尼系数与均值/标准差摘要工具
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence
import numpy as np


def _betacf(a: float, b: float, x: float, max_iter: int = 200, eps: float = 3.0e-14) -> float:
    """使用改进的 Lentz 连分式算法计算不完全 Beta 函数的连分式部分。"""
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d

    for m in range(1, max_iter + 1):
        m2 = 2 * m
        # 偶数步系数
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c

        # 奇数步系数
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break

    return h


def betainc(a: float, b: float, x: float) -> float:
    """计算正则化不完全 Beta 函数 I_x(a, b)，满足 a > 0, b > 0, 0 <= x <= 1。"""
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"Beta 函数参数必须为正数，收到 a={a}, b={b}")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0

    # 对称变换确保连分式快速收敛
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    bt = math.exp(log_bt)

    if x < (a + 1.0) / (a + b + 2.0):
        return min(1.0, max(0.0, bt * _betacf(a, b, x) / a))
    return min(1.0, max(0.0, 1.0 - bt * _betacf(b, a, 1.0 - x) / b))


def student_t_two_tailed_p(t_stat: float, df: float) -> float:
    """根据 t 统计量与自由度 df 计算 Student-t 双尾 p 值。"""
    if df <= 0.0 or math.isnan(t_stat) or math.isnan(df):
        return float("nan")
    if math.isinf(t_stat):
        return 0.0
    x = df / (df + t_stat * t_stat)
    p = betainc(0.5 * df, 0.5, x)
    return min(1.0, max(0.0, p))


def welch_ttest(sample_a: Sequence[float] | np.ndarray, sample_b: Sequence[float] | np.ndarray) -> dict[str, float]:
    """执行 Welch 双尾 t 检验并计算 Cohen's d。

    返回字典包含：
    - t_stat: (mean_a - mean_b) / se
    - df: Welch-Satterthwaite 近似自由度
    - p_value: 双尾 p 值
    - cohens_d: 合并标准差标准化效应量 (mean_a - mean_b) / s_pooled
    - mean_diff: mean_a - mean_b
    """
    a = np.asarray(sample_a, dtype=np.float64)
    b = np.asarray(sample_b, dtype=np.float64)
    n_a, n_b = len(a), len(b)
    if n_a < 2 or n_b < 2:
        raise ValueError(f"Welch t 检验要求每组样本量 >= 2，当前 n_a={n_a}, n_b={n_b}")

    mean_a = float(np.mean(a))
    mean_b = float(np.mean(b))
    var_a = float(np.var(a, ddof=1))
    var_b = float(np.var(b, ddof=1))

    diff = mean_a - mean_b
    se_sq = var_a / n_a + var_b / n_b

    # 合并标准差（用于 Cohen's d）
    pooled_var = ((n_a - 1) * var_a + (n_b - 1) * var_b) / (n_a + n_b - 2)
    pooled_sd = math.sqrt(max(0.0, pooled_var))

    if se_sq <= 1.0e-24:
        if abs(diff) <= 1.0e-15:
            return {
                "t_stat": 0.0,
                "df": float(n_a + n_b - 2),
                "p_value": 1.0,
                "cohens_d": 0.0,
                "mean_diff": 0.0,
            }
        return {
            "t_stat": math.copysign(1.0e9, diff),
            "df": float(n_a + n_b - 2),
            "p_value": 0.0,
            "cohens_d": math.copysign(1.0e6, diff),
            "mean_diff": diff,
        }

    t_stat = diff / math.sqrt(se_sq)
    num = se_sq * se_sq
    den = 0.0
    if var_a > 0.0:
        den += (var_a / n_a) ** 2 / (n_a - 1)
    if var_b > 0.0:
        den += (var_b / n_b) ** 2 / (n_b - 1)
    df = num / den if den > 1.0e-30 else float(n_a + n_b - 2)
    p_value = student_t_two_tailed_p(t_stat, df)
    cohens_d = diff / pooled_sd if pooled_sd > 1.0e-15 else 0.0

    return {
        "t_stat": float(t_stat),
        "df": float(df),
        "p_value": float(p_value),
        "cohens_d": float(cohens_d),
        "mean_diff": float(diff),
    }


def gini_coefficient(values: Iterable[float] | np.ndarray) -> float:
    """计算非负向量的基尼系数（0 表示完全均等，接近 1 表示极度集中）。"""
    arr = np.asarray(list(values), dtype=np.float64)
    if arr.size == 0:
        return 0.0
    arr = np.maximum(arr, 0.0)
    total = float(np.sum(arr))
    if total <= 1.0e-18:
        return 0.0
    sorted_arr = np.sort(arr)
    n = sorted_arr.size
    index = np.arange(1, n + 1, dtype=np.float64)
    gini = float((2.0 * np.sum(index * sorted_arr)) / (n * total) - (n + 1.0) / n)
    return min(1.0, max(0.0, gini))


def mean_std(values: Sequence[float] | np.ndarray) -> dict[str, float]:
    """返回均值、样本标准差、最小与最大值。"""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return {"mean": 0.0, "std": 0.0, "min": 0.0, "max": 0.0}
    std = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
    return {
        "mean": float(np.mean(arr)),
        "std": std,
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
    }
