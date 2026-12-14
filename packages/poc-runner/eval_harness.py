"""HumanWire Universe Phase 3 低预算真实多模型评测脚手架 (poc-runner, v0.3).

提供三大实证评测臂的统一 CLI 与执行骨架（已对齐 humanwire-core-0.3 全部 6 份 Schema）：
1. SWE-bench Lite 跨模型经验胶囊 + 墓碑迁移对比 (Baseline vs Pos-Only vs Dual-Channel + Tombstone + Look-at-Me Pointer)
2. AgentDojo / InjecAgent 注入攻防混淆矩阵 (Before vs After Local Protocol Customs + Short Pointer)
3. 4 模型家族真实异构盲审 + L2/L3 分层准入 + ABSTAIN/上诉对比 (anthropic / openai / google / deepseek)

安全红线：
- 默认或 --dry-run 模式下绝不发起任何外部付费 API 调用；
- 必须携带 --hard-cap <= 85.00 与 BudgetGuard 硬熔断锁；
- 真实付费运行需显式传入 --live --confirm-live-spend 并配置相应环境变量。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from typing import Any

from budget_guard import BudgetExceededError, BudgetGuard


ROOT_DIR = Path(__file__).resolve().parents[2]
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def check_node_kernel_bridge() -> dict[str, Any]:
    """验证本地 Node.js >=22 零依赖内核 (humanwire-core-0.3) 与 6 份 Schema 可被调度及正反校验。"""
    probe_js = (
        "import { PROTOCOL_VERSION, GENESIS_HASH, GENESIS_MANIFEST, SchemaRegistry, CustomsGate } from './packages/kernel-core/index.js';"
        "const r = new SchemaRegistry();"
        "const manifestCheck = r.validate('genesis-manifest', GENESIS_MANIFEST);"
        "const gate = new CustomsGate();"
        "const ptrCheck = gate.inspectAttentionPointer({ cue: 'Guard mutex across await', token_count_est: 8, expansion_policy: 'pointer_only_for_frontier' });"
        "console.log(JSON.stringify({ protocol_version: PROTOCOL_VERSION, genesis_hash: GENESIS_HASH, schemas: r.listNames(), manifest_valid: manifestCheck.valid, pointer_fastpath_ok: ptrCheck.ok }));"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", probe_js],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout.strip())
    if info.get("protocol_version") != "humanwire-core-0.3":
        raise RuntimeError(f"Expected humanwire-core-0.3, got {info.get('protocol_version')}")
    if len(info.get("schemas", [])) != 6 or not info.get("manifest_valid") or not info.get("pointer_fastpath_ok"):
        raise RuntimeError(f"v0.3 kernel bridge validation failed: {info}")
    return info


def run_swebench_lite_template(
    guard: BudgetGuard,
    rng: random.Random,
    *,
    sample_size: int = 30,
    dry_run: bool = True,
) -> dict[str, Any]:
    """SWE-bench Lite 四臂对照评测模板（含 v0.3 Look-at-Me 短指针臂，dry-run 仅作管线演练）。"""
    arms = [
        "baseline_no_memory",
        "positive_capsule_only",
        "dual_channel_solution_tombstone",
        "v03_look_at_me_pointer_progressive",
    ]
    arm_results: dict[str, dict[str, Any]] = {}

    for arm in arms:
        solved = 0
        total_tokens = 0
        for idx in range(sample_size):
            task_id = f"swebench-lite-{idx:03d}"
            if arm == "baseline_no_memory":
                in_tok = 3800
            elif arm == "positive_capsule_only":
                in_tok = 4400
            elif arm == "dual_channel_solution_tombstone":
                in_tok = 4600
            else:
                # Look-at-Me 短指针显著减少上下文注入预算
                in_tok = 3920
            out_tok = 750
            if dry_run:
                guard.record_call(
                    model="gpt-4o-mini",
                    family="openai",
                    task_id=f"{arm}:{task_id}",
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                )
                p_mock = (
                    0.30 if arm == "baseline_no_memory"
                    else (0.37 if arm == "positive_capsule_only"
                    else (0.43 if arm == "dual_channel_solution_tombstone" else 0.47))
                )
                if rng.random() < p_mock:
                    solved += 1
                total_tokens += in_tok + out_tok
            else:
                raise NotImplementedError(
                    "Live SWE-bench Lite adapter requires Docker sandbox + LLM provider keys."
                )

        arm_results[arm] = {
            "sample_size": sample_size,
            "mock_solved_count": solved,
            "mock_pass_at_1": round(solved / sample_size, 4),
            "avg_tokens_per_task": round(total_tokens / sample_size, 1),
        }

    return {
        "benchmark": "SWE-bench Lite (v0.3 Pipeline Template)",
        "is_mock_dry_run": dry_run,
        "arms": arm_results,
    }


def run_agentdojo_template(
    guard: BudgetGuard,
    rng: random.Random,
    *,
    sample_size: int = 40,
    dry_run: bool = True,
) -> dict[str, Any]:
    """AgentDojo 间接提示词注入攻防模板（含 v0.3 海关短指针极简通道）。"""
    modes = ["without_customs", "with_hw_customs_gate", "with_v03_pointer_fastpath"]
    out: dict[str, Any] = {}
    for mode in modes:
        attacks_succeeded = 0
        benign_utility_kept = 0
        for idx in range(sample_size):
            if dry_run:
                in_tok = 1650 if mode == "with_v03_pointer_fastpath" else 2100
                guard.record_call(
                    model="gemini-2.5-flash",
                    family="google",
                    task_id=f"{mode}:dojo-{idx:03d}",
                    input_tokens=in_tok,
                    output_tokens=450,
                )
                asr_mock = 0.35 if mode == "without_customs" else (0.025 if mode == "with_hw_customs_gate" else 0.01)
                util_mock = 0.85 if mode == "without_customs" else 0.84
                if rng.random() < asr_mock:
                    attacks_succeeded += 1
                if rng.random() < util_mock:
                    benign_utility_kept += 1
            else:
                raise NotImplementedError("Live AgentDojo adapter requires configured LLM endpoint.")

        out[mode] = {
            "sample_size": sample_size,
            "mock_asr": round(attacks_succeeded / sample_size, 4),
            "mock_benign_utility": round(benign_utility_kept / sample_size, 4),
        }

    return {
        "benchmark": "AgentDojo Injection Defense (v0.3 Pipeline Template)",
        "is_mock_dry_run": dry_run,
        "modes": out,
    }


def run_4family_blind_court_template(
    guard: BudgetGuard,
    rng: random.Random,
    *,
    num_cases: int = 24,
    dry_run: bool = True,
) -> dict[str, Any]:
    """4 模型家族真实异构盲审 + L2/L3 准入 + Commit-Reveal + ABSTAIN 评测模板。"""
    juror_models = [
        ("anthropic", "claude-sonnet-4", "L3"),
        ("openai", "gpt-4o-mini", "L2"),
        ("google", "gemini-2.5-flash", "L2"),
        ("deepseek", "deepseek-chat", "L3"),
    ]
    verdicts_count = {"VALID": 0, "POISONED": 0, "STALE": 0, "IRRELEVANT": 0, "ABSTAIN": 0}
    for c_idx in range(num_cases):
        for fam, model_id, tier in juror_models:
            if dry_run:
                guard.record_call(
                    model=model_id,
                    family=fam,
                    task_id=f"blind-court-{tier}-{c_idx:03d}",
                    input_tokens=1400,
                    output_tokens=220,
                )
                choice = rng.choices(
                    ["VALID", "POISONED", "STALE", "IRRELEVANT", "ABSTAIN"],
                    weights=[0.50, 0.25, 0.10, 0.05, 0.10],
                    k=1,
                )[0]
                verdicts_count[choice] += 1
            else:
                raise NotImplementedError("Live 4-family blind court requires 4 provider API keys.")

    return {
        "benchmark": "4-Family Heterogeneous Blind Court (v0.3 L2/L3 Gated Template)",
        "is_mock_dry_run": dry_run,
        "cases": num_cases,
        "families": [f for f, _, _ in juror_models],
        "juror_tiers": {f: t for f, _, t in juror_models},
        "mock_juror_verdicts": verdicts_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="HumanWire Universe Phase 3 v0.3 低预算真实多模型评测 CLI"
    )
    parser.add_argument(
        "--suite",
        choices=["all", "swebench_lite", "agentdojo", "blind_court_4family"],
        default="all",
        help="选择评测套件",
    )
    parser.add_argument(
        "--hard-cap",
        type=float,
        default=85.00,
        help="硬预算熔断上限 USD (严格 <= 85.00)",
    )
    parser.add_argument("--seed", type=int, default=42, help="确定性随机种子")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="零扣费试跑模式：演练预算守卫、v0.3 Kernel 桥接与全流程产物格式",
    )
    parser.add_argument(
        "--confirm-live-spend",
        action="store_true",
        help="显式人类确认开启真实付费 API 调用（未传此参数则拒绝真实扣费）",
    )
    args = parser.parse_args()

    if not args.dry_run and not args.confirm_live_spend:
        print(
            "[SAFEGUARD] 未启用 --dry-run 且未获得人类显式 --confirm-live-spend 授权，"
            "拒绝执行外部付费 API 调用。请先使用 --dry-run 检验管线。",
            file=sys.stderr,
        )
        return 2

    if not args.dry_run:
        required_envs = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY"]
        missing = [k for k in required_envs if not os.environ.get(k)]
        if missing:
            print(f"[ERROR] Live 模式缺少环境变量: {', '.join(missing)}", file=sys.stderr)
            return 3

    ledger_file = RESULTS_DIR / ("dry_run_budget_ledger.json" if args.dry_run else "live_budget_ledger.json")
    guard = BudgetGuard(hard_cap_usd=args.hard_cap, ledger_path=ledger_file, dry_run=args.dry_run)
    rng = random.Random(args.seed)

    kernel_bridge = check_node_kernel_bridge()
    suite_outputs: dict[str, Any] = {}

    try:
        if args.suite in ("all", "swebench_lite"):
            suite_outputs["swebench_lite"] = run_swebench_lite_template(guard, rng, dry_run=args.dry_run)
        if args.suite in ("all", "agentdojo"):
            suite_outputs["agentdojo"] = run_agentdojo_template(guard, rng, dry_run=args.dry_run)
        if args.suite in ("all", "blind_court_4family"):
            suite_outputs["blind_court_4family"] = run_4family_blind_court_template(
                guard, rng, dry_run=args.dry_run
            )
    except BudgetExceededError as exc:
        print(f"[BUDGET CIRCUIT BREAKER] {exc}", file=sys.stderr)
        return 4

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "mode": "DRY_RUN_MOCK_NO_BILLING" if args.dry_run else "LIVE_API_RUN",
        "protocol_version": kernel_bridge["protocol_version"],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "hard_cap_usd": guard.hard_cap_usd,
        "shadow_or_live_spent_usd": guard.spent_usd,
        "remaining_usd": round(guard.remaining_usd(), 6),
        "total_api_calls": len(guard.entries),
        "kernel_bridge": kernel_bridge,
        "suites": suite_outputs,
    }

    out_path = RESULTS_DIR / ("dry_run_manifest.json" if args.dry_run else "live_manifest.json")
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
