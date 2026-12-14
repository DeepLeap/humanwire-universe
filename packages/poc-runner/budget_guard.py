"""HumanWire Universe Phase 3 硬预算守卫 (Hard Budget Guard).

强制实施 <= $85.00 USD 的 API 消费硬熔断上限（Human-on-the-Loop 红线 5），
支持预扣费校验、精确模型计价估算、实时账本持久化及命令行守卫检查。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


# 默认公开 API 估算单价（USD / 1M tokens），仅作保守预扣与上限保护
DEFAULT_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    # model_id: (input_usd_per_1m, output_usd_per_1m)
    "claude-sonnet-4": (3.00, 15.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "deepseek-chat": (0.27, 1.10),
    "qwen-plus": (0.40, 1.20),
    "mock-dry-run": (0.00, 0.00),
}


class BudgetExceededError(RuntimeError):
    """触及或即将突破硬预算上限时抛出的熔断异常。"""


@dataclass
class SpendEntry:
    timestamp_utc: str
    model: str
    family: str
    task_id: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    dry_run: bool = False


@dataclass
class BudgetGuard:
    """硬预算熔断守卫：单次实验与累计账本均不可突破 hard_cap_usd。"""

    hard_cap_usd: float = 85.00
    ledger_path: Path | None = None
    dry_run: bool = True
    spent_usd: float = 0.0
    entries: list[SpendEntry] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.hard_cap_usd <= 0 or self.hard_cap_usd > 85.00:
            raise ValueError(
                f"hard_cap_usd 必须落在 (0, 85.00] 安全区间内，当前收到: {self.hard_cap_usd}"
            )
        if self.ledger_path and self.ledger_path.exists() and not self.dry_run:
            self._load_ledger()

    def _load_ledger(self) -> None:
        assert self.ledger_path is not None
        data = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        self.spent_usd = float(data.get("spent_usd", 0.0))
        if self.spent_usd >= self.hard_cap_usd:
            raise BudgetExceededError(
                f"历史累计花费 ${self.spent_usd:.4f} 已达到或超过硬顶 ${self.hard_cap_usd:.2f}"
            )

    @staticmethod
    def estimate_cost_usd(
        model: str,
        input_tokens: int,
        output_tokens: int,
        pricing: dict[str, tuple[float, float]] | None = None,
    ) -> float:
        table = pricing or DEFAULT_MODEL_PRICING_PER_1M
        in_rate, out_rate = table.get(model, (3.00, 15.00))
        return (max(0, input_tokens) * in_rate + max(0, output_tokens) * out_rate) / 1_000_000.0

    def remaining_usd(self) -> float:
        return max(0.0, self.hard_cap_usd - self.spent_usd)

    def assert_within_budget(self, projected_cost_usd: float) -> None:
        if self.spent_usd + projected_cost_usd > self.hard_cap_usd:
            raise BudgetExceededError(
                f"预算熔断触发：已花费 ${self.spent_usd:.4f} + 本次预估 ${projected_cost_usd:.4f} "
                f"> 硬上限 ${self.hard_cap_usd:.2f}"
            )

    def record_call(
        self,
        *,
        model: str,
        family: str,
        task_id: str,
        input_tokens: int,
        output_tokens: int,
        override_cost_usd: float | None = None,
    ) -> SpendEntry:
        """先校验预算上限再记账；dry_run 模式下计算模拟影子成本但不扣真实额度。"""
        est_cost = (
            override_cost_usd
            if override_cost_usd is not None
            else self.estimate_cost_usd(model, input_tokens, output_tokens)
        )
        # 即使在 dry_run 下也检验影子预算逻辑是否正常触发熔断
        self.assert_within_budget(est_cost)

        entry = SpendEntry(
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            model=model,
            family=family,
            task_id=task_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=round(est_cost, 6),
            dry_run=self.dry_run,
        )
        self.spent_usd = round(self.spent_usd + est_cost, 6)
        self.entries.append(entry)
        self.save_ledger()
        return entry

    def save_ledger(self) -> None:
        if not self.ledger_path:
            return
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "hard_cap_usd": self.hard_cap_usd,
            "spent_usd": self.spent_usd,
            "remaining_usd": round(self.remaining_usd(), 6),
            "dry_run": self.dry_run,
            "call_count": len(self.entries),
            "entries": [e.__dict__ for e in self.entries],
        }
        self.ledger_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="HumanWire Phase 3 硬预算守卫自检 CLI")
    parser.add_argument("--hard-cap", type=float, default=85.00, help="硬预算上限 (USD, <= 85.00)")
    parser.add_argument("--simulate-calls", type=int, default=5, help="模拟校验调用次数")
    args = parser.parse_args()

    guard = BudgetGuard(hard_cap_usd=args.hard_cap, dry_run=True)
    for i in range(args.simulate_calls):
        guard.record_call(
            model="gpt-4o-mini",
            family="openai",
            task_id=f"selfcheck-{i}",
            input_tokens=1200,
            output_tokens=300,
        )
    print(
        json.dumps(
            {
                "status": "OK",
                "hard_cap_usd": guard.hard_cap_usd,
                "simulated_shadow_spent_usd": guard.spent_usd,
                "remaining_usd": round(guard.remaining_usd(), 6),
                "calls": len(guard.entries),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
