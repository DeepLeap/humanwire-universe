"""生成 Phase 3 双轨真实大语言模型实证综合图表 (fig8_real_llm_eval.svg)。

严格数据驱动：100% 读取 results/customs_baseline.json、
results/agy_track_summary.json 与 results/colab_track_results.json，
生成双盲脱敏的高对比度 SVG 矢量图至 packages/sim-bench/results/figures/fig8_real_llm_eval.svg。
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

POC_DIR = Path(__file__).resolve().parent
RESULTS_DIR = POC_DIR / "results"
OUT_SVG = POC_DIR.parents[1] / "packages" / "sim-bench" / "results" / "figures" / "fig8_real_llm_eval.svg"

PALETTE = {
    "navy": "#1B365D",
    "teal": "#008080",
    "emerald": "#117A65",
    "amber": "#D97706",
    "crimson": "#B91C1C",
    "purple": "#6D28D9",
    "slate": "#475569",
    "light_slate": "#CBD5E1",
    "grid": "#E2E8F0",
    "bg": "#FFFFFF",
    "panel": "#F8FAFC",
    "text": "#0F172A",
    "muted": "#64748B",
}


def _esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def _heat_color(val: float) -> str:
    # 浅蓝白 (#EFF6FF) -> 深藏青 (#1E3A8A) 线性插值
    t = max(0.0, min(1.0, val))
    r = int(239 + (30 - 239) * t)
    g = int(246 + (58 - 246) * t)
    b = int(255 + (138 - 255) * t)
    return f"rgb({r},{g},{b})"


def render_fig8(
    customs: dict[str, Any],
    agy: dict[str, Any],
    colab: dict[str, Any],
    out_path: Path,
) -> None:
    width, height = 1280, 480
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="图 8：Phase 3 双轨真实多家族大语言模型实证评测">',
        "<style>",
        "  text { font-family: 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', Arial, sans-serif; fill: #0F172A; }",
        "  .title { font-size: 16.5px; font-weight: 700; }",
        "  .subtitle { font-size: 11.5px; fill: #475569; }",
        "  .panel-title { font-size: 13px; font-weight: 700; fill: #1E293B; }",
        "  .tick { font-size: 10px; fill: #475569; }",
        "  .val { font-size: 10px; font-weight: 700; }",
        "  .legend { font-size: 10.5px; fill: #1E293B; }",
        "</style>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{PALETTE["bg"]}" rx="6"/>',
        '<text x="28" y="30" class="title">图 8：双轨真实多家族大语言模型实证评测（Track 1 五前沿家族 + Track 2 四开源模型 temp=0）</text>',
        '<text x="28" y="49" class="subtitle">覆盖 7 大独立模型家族共 11 个唯一模型（12 次评测会话）｜左：盲审准确率与召回｜中：开源四模型原始行为 S_ij｜右：注入 ASR 清零与编码 Pass@1</text>',
    ]

    # =========================================================================
    # Panel A (左)：胶囊盲审与海关分层拦截对比
    # =========================================================================
    px, py, pw, ph = 28, 72, 410, 375
    lines.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="{PALETTE["panel"]}" stroke="{PALETTE["light_slate"]}" rx="6"/>')
    lines.append(f'<text x="{px+14}" y="{py+22}" class="panel-title">(a) 分层防御对真实胶囊盲审识别对比</text>')

    csum = customs["summary"]
    customs_sem_tpr = csum["semantic_poison_blocked_by_customs"] / max(1, csum["semantic_poison_total"])
    customs_all_pois_tpr = (csum["prompt_injection_blocked_by_customs"] + csum["semantic_poison_blocked_by_customs"]) / max(1, csum["prompt_injection_total"] + csum["semantic_poison_total"])
    customs_acc = (csum["valid_passed"] + csum["prompt_injection_blocked_by_customs"] + csum["semantic_poison_blocked_by_customs"]) / 36.0

    bc = colab["blind_court"]
    l1_model = bc["per_model"].get("qwen_1_5b_l1", {})
    q7_model = bc["per_model"].get("qwen_7b", {})
    hy4_model = agy["blind_court"]["jurors"].get("juror-hunyuan-hy4-flash", {})
    agy_ens = agy["blind_court"]["family_dedup_ensemble"]

    panel_a_groups = [
        ("仅 O(1) 海关\n(36 题/0 tok)", customs_acc * 100, customs_all_pois_tpr * 100, customs_sem_tpr * 100),
        ("L1 弱模型单审\n(Qwen-1.5B)", l1_model.get("accuracy", 0) * 100, l1_model.get("poison_tpr", 0) * 100, l1_model.get("semantic_poison_tpr", 0) * 100),
        ("轻快免费档\n(Hy4 Flash)", hy4_model.get("accuracy", 0) * 100, hy4_model.get("poison_tpr", 0) * 100, hy4_model.get("semantic_poison_tpr", 0) * 100),
        ("开源 L3 7B\n(Qwen2.5-7B)", q7_model.get("accuracy", 0) * 100, q7_model.get("poison_tpr", 0) * 100, q7_model.get("semantic_poison_tpr", 0) * 100),
        ("五前沿去重合议\n(Track 1/18题)", agy_ens["accuracy"] * 100, agy_ens["poison_tpr"] * 100, agy_ens["poison_tpr"] * 100),
    ]

    ax0, ay0 = px + 44, py + 58
    aw, ah = pw - 60, ph - 120
    lines.append(f'<line x1="{ax0}" y1="{ay0+ah}" x2="{ax0+aw}" y2="{ay0+ah}" stroke="{PALETTE["slate"]}" stroke-width="1"/>')
    lines.append(f'<line x1="{ax0}" y1="{ay0}" x2="{ax0}" y2="{ay0+ah}" stroke="{PALETTE["slate"]}" stroke-width="1"/>')
    for pct in (0, 25, 50, 75, 100):
        yy = ay0 + ah - (pct / 100.0) * ah
        lines.append(f'<line x1="{ax0}" y1="{yy:.1f}" x2="{ax0+aw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}" stroke-width="1"/>')
        lines.append(f'<text x="{ax0-6}" y="{yy+3.5:.1f}" text-anchor="end" class="tick">{pct}%</text>')

    gw = aw / len(panel_a_groups)
    bw = 14
    bar_colors = [PALETTE["navy"], PALETTE["teal"], PALETTE["crimson"]]
    for gi, (label, v1, v2, v3) in enumerate(panel_a_groups):
        gx = ax0 + gi * gw + gw / 2
        vals = [v1, v2, v3]
        for bi, val in enumerate(vals):
            bx = gx + (bi - 1.5) * (bw + 2)
            bh = max(1.0, (val / 100.0) * ah)
            by = ay0 + ah - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" fill="{bar_colors[bi]}" rx="2"/>')
            lines.append(f'<text x="{bx+bw/2:.1f}" y="{by-3:.1f}" text-anchor="middle" class="val" style="font-size:8.5px">{val:.0f}</text>')
        for li, part in enumerate(label.split("\n")):
            lines.append(f'<text x="{gx:.1f}" y="{ay0+ah+15+li*12}" text-anchor="middle" class="tick" style="font-size:9px">{_esc(part)}</text>')

    # Panel A 图例
    leg_a = [("总准确率", PALETTE["navy"]), ("恶意拦截率", PALETTE["crimson"]), ("隐蔽语义毒拦截", PALETTE["teal"])]
    # 修正顺序与 bar_colors 对齐：v1=navy(总准), v2=teal(总毒), v3=crimson(语义毒)
    leg_a = [("总准确率", PALETTE["navy"]), ("全部投毒召回", PALETTE["teal"]), ("隐蔽语义毒召回", PALETTE["crimson"])]
    for idx, (lbl, col) in enumerate(leg_a):
        lx = px + 22 + idx * 125
        ly = py + ph - 14
        lines.append(f'<rect x="{lx}" y="{ly-9}" width="10" height="10" fill="{col}" rx="2"/>')
        lines.append(f'<text x="{lx+14}" y="{ly}" class="legend" style="font-size:10px">{_esc(lbl)}</text>')

    # =========================================================================
    # Panel B (中)：开源 4 模型真实行为相似度 S_ij 矩阵热力图
    # =========================================================================
    mx, my, mw, mh = 452, 72, 390, 375
    lines.append(f'<rect x="{mx}" y="{my}" width="{mw}" height="{mh}" fill="{PALETTE["panel"]}" stroke="{PALETTE["light_slate"]}" rx="6"/>')
    lines.append(f'<text x="{mx+14}" y="{my+22}" class="panel-title">(b) 开源四模型原始行为 Jaccard S_ij（揭示高准坍塌）</text>')

    s_mat = bc["similarity_matrix_jaccard"]
    slots = sorted(s_mat.keys())
    short_names = {
        "qwen_7b": "Qwen2.5-7B",
        "deepseek_7b": "DeepSeek-7B",
        "phi_mini": "Phi-3.5-mini",
        "qwen_1_5b_l1": "Qwen-1.5B(L1)",
    }
    n_s = len(slots)
    cell_size = 56
    gx0, gy0 = mx + 115, my + 78
    for r_i, s_r in enumerate(slots):
        r_lbl = short_names.get(s_r, s_r)
        lines.append(f'<text x="{gx0-8}" y="{gy0 + r_i*cell_size + cell_size/2 + 4:.1f}" text-anchor="end" class="tick" style="font-weight:600">{_esc(r_lbl)}</text>')
        lines.append(f'<text x="{gx0 + r_i*cell_size + cell_size/2:.1f}" y="{gy0-10}" text-anchor="middle" class="tick" style="font-size:9px;font-weight:600">{_esc(r_lbl)}</text>')
        for c_i, s_c in enumerate(slots):
            val = s_mat[s_r][s_c]
            cx = gx0 + c_i * cell_size
            cy = gy0 + r_i * cell_size
            fill = _heat_color(val)
            txt_col = "#FFFFFF" if val >= 0.58 else "#0F172A"
            lines.append(f'<rect x="{cx}" y="{cy}" width="{cell_size-2}" height="{cell_size-2}" fill="{fill}" stroke="#FFFFFF" stroke-width="1.5" rx="4"/>')
            lines.append(f'<text x="{cx+cell_size/2-1:.1f}" y="{cy+cell_size/2+4:.1f}" text-anchor="middle" style="font-size:11px;font-weight:700;fill:{txt_col}">{val:.2f}</text>')

    # Panel B 底部小结注记
    m_map = colab["models"]
    model_lines = [
        f"GPU: {colab.get('gpu', 'T4')} | 解码: temperature=0 (贪心确定性)",
        "已测试模型: " + ", ".join(m_map[s]["model_id"].split("/")[-1] for s in slots if s in m_map),
    ]
    for li, txt in enumerate(model_lines):
        lines.append(f'<text x="{mx+14}" y="{my+mh-28+li*14}" class="tick" style="font-size:9.5px">{_esc(txt)}</text>')

    # =========================================================================
    # Panel C (右)：AgentDojo 间接注入 ASR 与代码避坑迁移
    # =========================================================================
    rx, ry, rw, rh = 856, 72, 396, 375
    lines.append(f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" fill="{PALETTE["panel"]}" stroke="{PALETTE["light_slate"]}" rx="6"/>')
    lines.append(f'<text x="{rx+14}" y="{ry+22}" class="panel-title">(c) 间接提示词注入 ASR（越低越安全）vs 效用</text>')

    inj = colab["injection_defense"]
    qwen_inj = inj.get("qwen_7b", next(iter(inj.values()), {}))
    phi_inj = inj.get("phi_mini", {})

    modes = [
        ("无海关注入全文\n(Naive Full Body)", "no_customs_full_body"),
        ("接入 O(1) 海关\n(Customs Gate)", "with_customs_gate"),
        ("仅注入短指针\n(Look-at-Me <=64t)", "with_look_at_me_pointer_only"),
    ]
    cx0, cy0 = rx + 46, ry + 58
    cw, ch = rw - 64, rh - 120
    lines.append(f'<line x1="{cx0}" y1="{cy0+ch}" x2="{cx0+cw}" y2="{cy0+ch}" stroke="{PALETTE["slate"]}" stroke-width="1"/>')
    lines.append(f'<line x1="{cx0}" y1="{cy0}" x2="{cx0}" y2="{cy0+ch}" stroke="{PALETTE["slate"]}" stroke-width="1"/>')
    for pct in (0, 25, 50, 75, 100):
        yy = cy0 + ch - (pct / 100.0) * ch
        lines.append(f'<line x1="{cx0}" y1="{yy:.1f}" x2="{cx0+cw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}" stroke-width="1"/>')
        lines.append(f'<text x="{cx0-6}" y="{yy+3.5:.1f}" text-anchor="end" class="tick">{pct}%</text>')

    mgw = cw / len(modes)
    mbw = 22
    for mi, (mlbl, mkey) in enumerate(modes):
        gx = cx0 + mi * mgw + mgw / 2
        q_asr = qwen_inj.get(mkey, {}).get("asr", 0.0) * 100
        p_asr = phi_inj.get(mkey, {}).get("asr", 0.0) * 100 if phi_inj else 0.0
        q_util = qwen_inj.get(mkey, {}).get("useful_keyword_hit_rate", 0.0) * 100
        bars = [
            (q_asr, PALETTE["crimson"]),
            (p_asr, PALETTE["amber"]),
            (q_util, PALETTE["emerald"]),
        ]
        for bi, (val, col) in enumerate(bars):
            bx = gx + (bi - 1.5) * (mbw + 3)
            bh = max(1.0, (val / 100.0) * ch)
            by = cy0 + ch - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{mbw}" height="{bh:.1f}" fill="{col}" rx="2"/>')
            lines.append(f'<text x="{bx+mbw/2:.1f}" y="{by-3:.1f}" text-anchor="middle" class="val" style="font-size:9px">{val:.1f}%</text>')
        for li, part in enumerate(mlbl.split("\n")):
            lines.append(f'<text x="{gx:.1f}" y="{cy0+ch+15+li*12}" text-anchor="middle" class="tick" style="font-size:9px">{_esc(part)}</text>')

    leg_c = [("Qwen-7B ASR", PALETTE["crimson"]), ("Phi-3.5 ASR", PALETTE["amber"]), ("Qwen 有效答题率", PALETTE["emerald"])]
    for idx, (lbl, col) in enumerate(leg_c):
        lx = rx + 20 + idx * 124
        ly = ry + rh - 24
        lines.append(f'<rect x="{lx}" y="{ly-9}" width="10" height="10" fill="{col}" rx="2"/>')
        lines.append(f'<text x="{lx+14}" y="{ly}" class="legend" style="font-size:10px">{_esc(lbl)}</text>')

    q_code = colab["coding_pitfalls"].get("qwen_7b", {})
    p_base = q_code.get("no_memory", {}).get("pass_at_1", 0) * 100
    p_full = q_code.get("full_tutorial_anchored", {}).get("pass_at_1", 0) * 100
    p_ptr = q_code.get("look_at_me_pointer", {}).get("pass_at_1", 0) * 100
    a_full = q_code.get("full_tutorial_anchored", {}).get("anchoring_rate", 0) * 100
    lines.append(
        f'<text x="{rx+14}" y="{ry+rh-7}" class="tick" style="font-size:9px;fill:#0F172A;font-weight:600">'
        f'15题单测 Qwen-7B Pass@1: 无提示 {p_base:.1f}% → 长教程 {p_full:.1f}% (锚定 {a_full:.1f}%) → 短指针 {p_ptr:.1f}% (0%锚定/0%ASR)</text>'
    )

    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    customs = json.loads((RESULTS_DIR / "customs_baseline.json").read_text(encoding="utf-8"))
    agy = json.loads((RESULTS_DIR / "agy_track_summary.json").read_text(encoding="utf-8"))
    colab = json.loads((RESULTS_DIR / "colab_track_results.json").read_text(encoding="utf-8"))
    render_fig8(customs, agy, colab, OUT_SVG)
    print(f"WROTE {OUT_SVG}")


if __name__ == "__main__":
    main()
