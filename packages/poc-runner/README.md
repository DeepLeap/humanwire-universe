# HumanWire Universe Phase 3: `poc-runner` 低预算真实多模型评测脚手架

> **安全声明**：本模块内置硬预算熔断锁（`--hard-cap <= 85.00 USD`）与人类显式授权门禁（`--confirm-live-spend`）。在 `--dry-run` 模式下**绝不发起任何外部网络请求或真实 API 扣费**，仅用于校验预算守卫、`kernel-core` 零依赖桥接及评测结果结构。

## 文件说明

1. [`budget_guard.py`](./budget_guard.py)：
   - 实时计算单次 API 调用估算成本并在调用前做预扣费断言；
   - 触及或即将突破 `--hard-cap 85.00` 时立刻抛出 `BudgetExceededError` 熔断中止；
   - 持久化审计账本至 `results/*_budget_ledger.json`。
2. [`eval_harness.py`](./eval_harness.py)：
   - **SWE-bench Lite 三臂对照模板**：`baseline_no_memory` vs `positive_capsule_only` vs `dual_channel_solution_tombstone`；
   - **AgentDojo 注入攻防模板**：对比启用无状态入站验证器前后 ASR 与良性效用留存；
   - **4 模型家族跨模型审计模板**：调度 `anthropic`、`openai`、`google`、`deepseek` 执行 Commit-Reveal 与 `ABSTAIN` 裁决；
   - 通过 `node` 子进程实时核验 `packages/kernel-core` 的 `GENESIS_HASH` 与 6 份 Schema 注册表。

## 零扣费 Dry-Run 验收命令

```bash
python packages/poc-runner/budget_guard.py --hard-cap 85.00
python packages/poc-runner/eval_harness.py --dry-run --hard-cap 85.00 --suite all
```
