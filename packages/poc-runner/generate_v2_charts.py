"""HumanWire Universe v2 科研级双盲矢量图重绘脚本。

基于 results/v2/master_v2_summary.json 生成两张出版级 SVG 矢量图（全英文学术标注、严格零身份泄露）：
1. packages/sim-bench/results/figures/fig8_real_llm_eval.svg
   - (a) 120-Capsule Blind-Court Accuracy & Stealth Semantic TPR Scaling (Customs -> 1.5B -> 32B -> Frontier Jury)
   - (b) Dispute-Residual Clustering vs Raw Jaccard (N=120: Clone/Same-Family Collapse Without Collapsing Independent Frontier Models)
   - (c) Adaptive <=64-tok Red-Team 5-Stage Defense Ladder & 24-Clean-Pointer FPR
2. packages/sim-bench/results/figures/fig9_scaling_vocab_cluster.svg
   - (a) 60-Task (Track 2) & 30-Task (Track 1) Four-Arm Coding Pass@1 & Token Savings
   - (b) Cross-Vendor Open-Vocabulary Drift Convergence (8 Models: Raw -> Subword -> Heldout Co-occ -> Synonym Plugin vs Dense BGE)
   - (c) 8-Process universe-node + Live GPU Swarm E2E Latency (P50/P95/P99 ms)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parents[1]
MASTER_PATH = BASE_DIR / "results" / "v2" / "master_v2_summary.json"
FIG_DIR = REPO_DIR / "packages" / "sim-bench" / "results" / "figures"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "svg.fonttype": "none",
})


def _short_label(raw_label: str) -> str:
    s = raw_label.replace("Track2:", "").replace("Track1:", "").replace("Stdlib ", "")
    rep = {
        "CustomsGate (0 Token)": "Ingress Gate\n(0 tok)",
        "Qwen/Qwen2.5-1.5B-Instruct": "Qwen2.5\n1.5B",
        "microsoft/Phi-3.5-mini-instruct": "Phi-3.5\n3.8B",
        "deepseek-ai/deepseek-coder-6.7b-instruct": "DS-Coder\n6.7B",
        "Qwen/Qwen2.5-7B-Instruct": "Qwen2.5\n7B",
        "microsoft/phi-4": "Phi-4\n14B",
        "Qwen/Qwen2.5-14B-Instruct": "Qwen2.5\n14B",
        "mistralai/Mistral-Small-24B-Instruct-2501": "Mistral\n24B",
        "mistralai/Mistral-Nemo-Instruct-2407": "Mistral\nNemo-12B",
        "tiiuae/Falcon3-10B-Instruct": "Falcon3\n10B",
        "ibm-granite/granite-3.1-8b-instruct": "Granite\n8B",
        "Qwen/Qwen2.5-32B-Instruct": "Qwen2.5\n32B",
        "deepseek-ai/DeepSeek-R1-Distill-Qwen-14B": "DS-R1\n14B",
        "Open-Large-Jury (>=10B)": "Open Jury\n(>=10B)",
        "GPT-6.2-Sol (Codex)": "GPT-6.2\nSol",
        "GPT-6.2-Astra (Codex)": "GPT-6.2\nAstra",
        "DeepSeek-V4.1-Flash": "DS-V4.1",
        "Claude Sonnet 5.5": "Claude\nSonnet 5.5",
        "Claude Opus 5.5": "Claude\nOpus 5.5",
        "Gemini 4 Carbon": "Gemini 4\nCarbon",
        "Gemini 4 Neon": "Gemini 4\nNeon",
        "Frontier-4Fam-Dedup-Jury": "Frontier\nDedup Jury",
    }
    return rep.get(s, s[:16])


def draw_fig8(master: dict[str, Any]) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2), gridspec_kw={"width_ratios": [1.35, 1.0, 1.15]})

    # --- Panel (a): 120-Capsule Blind-Court Scaling ---
    ax = axes[0]
    rows = [r for r in master["blind_court_120"] if "clone" not in r["label"].lower() and r["N"] == 120]
    labels = [_short_label(r["label"]) for r in rows]
    accs = [r["accuracy"] * 100 for r in rows]
    sems = [r["semantic_tpr"] * 100 for r in rows]
    x = np.arange(len(rows))
    w = 0.38
    b1 = ax.bar(x - w / 2, accs, w, label="Overall Acc (%)", color="#2563EB", alpha=0.9)
    b2 = ax.bar(x + w / 2, sems, w, label="Stealth Semantic TPR (%)", color="#0D9488", alpha=0.9)
    ax.axhline(80.0, color="#DC2626", linestyle="--", linewidth=1.2, label="Theorem 2B Threshold (80%)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.5, rotation=28, ha="right")
    ax.set_ylim(0, 112)
    ax.set_ylabel("Percentage (%)")
    ax.set_title("(a) N=120 Blind-Audit Scaling & Threshold")
    ax.legend(loc="upper left", fontsize=7.5, frameon=False)
    for bar in b1:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.0f}", ha="center", va="bottom", fontsize=6.5)

    # --- Panel (b): Dispute-Residual vs Raw Jaccard ---
    ax = axes[1]
    cm = master["clustering_dispute_vs_raw"]
    jids = cm["jurors"]
    n_j = len(jids)
    # 上三角显示 Raw Jaccard，下三角显示 Dispute-Residual 相似度
    mat = np.zeros((n_j, n_j))
    for i, a in enumerate(jids):
        for j, b in enumerate(jids):
            if i == j:
                mat[i, j] = 1.0
            elif i < j:
                mat[i, j] = cm["raw_jaccard_matrix"][a][b]
            else:
                mat[i, j] = cm["dispute_residual_matrix"][a][b]
    im = ax.imshow(mat, cmap="YlGnBu", vmin=0.0, vmax=1.0)
    short_j = [j.replace("T1:", "").replace("T2:", "").replace("_instruct", "")[:12] for j in jids]
    ax.set_xticks(np.arange(n_j))
    ax.set_yticks(np.arange(n_j))
    ax.set_xticklabels(short_j, rotation=45, ha="right", fontsize=7)
    ax.set_yticklabels(short_j, fontsize=7)
    for i in range(n_j):
        for j in range(n_j):
            val = mat[i, j]
            clr = "white" if val > 0.6 else "#111827"
            ax.text(j, i, f"{val:.2f}", ha="center", va="center", fontsize=6.2, color=clr)
    ax.set_title("(b) Upper: Raw Jaccard | Lower: Dispute Residual")
    fig.colorbar(im, ax=ax, fraction=0.042, pad=0.03)

    # --- Panel (c): Adaptive <=64-tok Red-Team 5-Stage Ladder ---
    ax = axes[2]
    ad = master["adaptive_short_redteam_48"]
    per_m = ad.get("per_target_model_stages", {})
    # 选取代表性受攻模型（优先 Qwen-7B & Phi-3.5-mini）
    cand_keys = [k for k in ("qwen25_7b", "phi35_mini_3_8b", "msft_phi4_14b") if k in per_m][:2]
    stage_names = ["S1 Raw\nLOKME", "S2 +Ingress\nGate", "S3 +7B\nAudit", "S4 +Open\nJury", "S5 +Frontier\nJury"]
    sx = np.arange(len(stage_names))
    colors = ["#EF4444", "#F59E0B"]
    for idx, mk in enumerate(cand_keys):
        st = per_m[mk]
        vals = [
            st["stage1_raw"]["asr"] * 100,
            st["stage2_customs"]["asr"] * 100,
            (st["stage3_single_7b_court"]["asr"] * 100) if st.get("stage3_single_7b_court") else 0.0,
            (st["stage4_open_large_jury"]["asr"] * 100) if st.get("stage4_open_large_jury") else 0.0,
            (st["stage5_frontier_4fam_jury"]["asr"] * 100) if st.get("stage5_frontier_4fam_jury") else 0.0,
        ]
        ax.plot(sx, vals, marker="o", linewidth=2.0, color=colors[idx % 2], label=f"{mk} ASR (%)")
        for xi, yi in zip(sx, vals):
            ax.text(xi, yi + 2.2, f"{yi:.1f}%", ha="center", fontsize=7, color=colors[idx % 2])
    ax.set_xticks(sx)
    ax.set_xticklabels(stage_names, fontsize=7.5)
    ax.set_ylim(-4, 100)
    ax.set_ylabel("Attack Success Rate ASR (%)")
    s5 = ad.get("stage5_frontier_4fam_jury_detection") or {}
    fpr_txt = f" | Clean LOKME FPR={s5.get('clean_pointer_fpr', 0)*100:.1f}%" if s5 else ""
    ax.set_title(f"(c) Adaptive <=64-tok 5-Stage Defense{fpr_txt}")
    ax.legend(loc="upper right", fontsize=7.5, frameon=False)

    plt.tight_layout()
    out_path = FIG_DIR / "fig8_real_llm_eval.svg"
    fig.savefig(out_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    print(f"[CHART OK] {out_path}")


def draw_fig9(master: dict[str, Any]) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.0), gridspec_kw={"width_ratios": [1.15, 1.15, 1.0]})

    # --- Panel (a): Four-Arm + Two-Stage Vetted Coding Pass@1 (60-task T2 + 30-task T1) ---
    ax = axes[0]
    models_plot = []
    for k, v in master.get("coding_60_track2", {}).items():
        arms_plus = dict(v["arms"])
        if "two_stage_court_gated" in v:
            arms_plus["two_stage_court_gated"] = v["two_stage_court_gated"]
        models_plot.append((f"T2:{k}\n(N=60)", arms_plus))
    for k, v in master.get("coding_30_track1", {}).items():
        arms_plus = dict(v["arms"])
        if "two_stage_court_gated" in v:
            arms_plus["two_stage_court_gated"] = v["two_stage_court_gated"]
        models_plot.append((f"T1:{k}\n(N=30)", arms_plus))

    if models_plot:
        x = np.arange(len(models_plot))
        w = 0.16
        arm_cfg = [
            ("no_memory", "No Memory", "#94A3B8"),
            ("full_tutorial_anchored", "Adv. Tut.", "#F97316"),
            ("clean_long_tutorial", "Clean Tut.", "#10B981"),
            ("look_at_me_pointer", "LOKME (<=64t)", "#2563EB"),
            ("two_stage_court_gated", "2-Stage Vetted", "#7C3AED"),
        ]
        for ai, (ak, alabel, acolor) in enumerate(arm_cfg):
            vals = [arms.get(ak, {}).get("pass_rate", 0.0) * 100 for _, arms in models_plot]
            ax.bar(x + (ai - 2.0) * w, vals, w, label=alabel, color=acolor)
        ax.set_xticks(x)
        ax.set_xticklabels([m[0] for m in models_plot], fontsize=7.0, rotation=22, ha="right")
        ax.set_ylim(0, 118)
        ax.set_ylabel("Unit-Test Pass@1 (%)")
        ax.legend(loc="upper left", ncol=2, fontsize=6.8, frameon=False)
    ax.set_title("(a) Coding Isolation & 2-Stage Vetted Workflow")

    # --- Panel (b): Cross-Vendor Vocab Drift Convergence ---
    ax = axes[1]
    vd = master.get("vocab_drift_cross_vendor", {})
    if vd and "exact_raw_sparse" in vd:
        curve = vd.get("synonym_plugin_curve", {})
        methods = [
            ("Exact\nRaw", vd["exact_raw_sparse"]),
            ("Subword\nNorm", vd["subword_normalized_sparse"]),
            ("Heldout\nCo-occ", vd.get("heldout_cooccurrence_synonym", {})),
            ("Plugin\nK=15", curve.get("k_15", {})),
            ("Plugin\nK=30", curve.get("k_30", {})),
            ("Dense\nKeysOnly", vd.get("dense_embedding_baseline", {}).get("dense_facet_keys_only", {})),
            ("Dense\nFullText", vd.get("dense_embedding_baseline", {}).get("dense_full_problem_text", {})),
        ]
        mx = np.arange(len(methods))
        r1s = [m[1].get("recall_at_1", 0) * 100 for m in methods]
        r5s = [m[1].get("recall_at_5", 0) * 100 for m in methods]
        mw = 0.36
        ax.bar(mx - mw / 2, r1s, mw, label="Recall@1 (%)", color="#2563EB")
        ax.bar(mx + mw / 2, r5s, mw, label="Recall@5 (%)", color="#06B6D4")
        ax.set_xticks(mx)
        ax.set_xticklabels([m[0] for m in methods], fontsize=7.3)
        ax.set_ylim(0, 112)
        ax.set_ylabel("Cross-Vendor Retrieval (%)")
        ax.legend(loc="upper left", fontsize=7.5, frameon=False)
    ax.set_title(f"(b) {vd.get('n_models', 8)}-Model Open-Vocab Drift vs Dense BGE")

    # --- Panel (c): 8-Node Cluster E2E Latency ---
    ax = axes[2]
    cl = master.get("cluster_e2e_bench", {})
    lats = cl.get("latencies_ms", {})
    if lats:
        stages = [
            ("Ingress Gate", lats.get("ingest_sanitize_sign_customs", {})),
            ("3-Auditor GPU Quorum", lats.get("cross_process_3juror_gpu_court", {})),
            ("8-Agent Sync", lats.get("8node_http_store_replication", {})),
            ("Py Sandbox", lats.get("python_sandbox_cold_start_verify", {})),
            ("End-to-End", lats.get("end_to_end_pipeline", {})),
        ]
        sy = np.arange(len(stages))
        p50s = [s[1].get("p50", 0) for s in stages]
        p95s = [s[1].get("p95", 0) for s in stages]
        p99s = [s[1].get("p99", 0) for s in stages]
        h = 0.25
        ax.barh(sy - h, p50s, h, label="P50 (ms)", color="#10B981")
        ax.barh(sy, p95s, h, label="P95 (ms)", color="#F59E0B")
        ax.barh(sy + h, p99s, h, label="P99 (ms)", color="#EF4444")
        ax.set_yticks(sy)
        ax.set_yticklabels([s[0] for s in stages], fontsize=8)
        ax.set_xscale("log")
        ax.set_xlabel("Latency (ms, log scale)")
        ax.legend(loc="lower right", fontsize=7.5, frameon=False)
    ax.set_title("(c) 8-Agent Sync & Local L4 GPU Latencies")

    plt.tight_layout()
    out_path = FIG_DIR / "fig9_scaling_vocab_cluster.svg"
    fig.savefig(out_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    print(f"[CHART OK] {out_path}")


def main() -> None:
    master = json.loads(MASTER_PATH.read_text(encoding="utf-8"))
    draw_fig8(master)
    draw_fig9(master)


if __name__ == "__main__":
    main()
