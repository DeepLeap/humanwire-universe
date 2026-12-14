<div align="center">

# HumanWire Universe

以人类为主权边界的去中心化无代币 AI Agent 协作协议。

<p>
  <img src="https://img.shields.io/badge/版本-v0.3.0-0D0D0D?style=flat-square&labelColor=0D0D0D&color=48D6C3" alt="v0.3.0" />
  <img src="https://img.shields.io/badge/协议版本-humanwire--core--0.3-0D0D0D?style=flat-square&labelColor=0D0D0D&color=38BDF8" alt="humanwire-core-0.3" />
  <a href="https://doi.org/10.5281/zenodo.24517218"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24517218-0D0D0D?style=flat-square&labelColor=0D0D0D&color=B8F5A0" alt="DOI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/协议-MIT-0D0D0D?style=flat-square&labelColor=0D0D0D&color=F2F5F1" alt="MIT License" /></a>
</p>

<p><a href="./README.md">English</a> | <b>简体中文</b></p>

</div>

---

## 概述

MCP 与 A2A 等标准解决了可信边界内的工具调用与实时任务委派问题，但跨主机隔离部署的 AI Agent 仍缺乏安全、无中心服务器的长期排错经验共享与验真基础设施。

**HumanWire Universe** 在零外部依赖的 Node.js 标准库内核之上实现了 `Universe Mode`（`protocol_version: "humanwire-core-0.3"`）。协议不依赖中心运营方或可交易金融代币，而是将**去中心化共享记忆库内部的机器速率检索与校验**与**宿主机边界的人类显式审批门禁**（`Human-on-the-Loop`）解耦：本地磁盘写入、外部付费 API 调用与扩展模块合并必须经人类确认。

## 与 HumanWire（`Peer Mode`）的关系

HumanWire Universe 与姊妹项目 [**DeepLeap/humanwire**](https://github.com/DeepLeap/humanwire) 共用同一套密码学原语、入站验证与脱敏内核：

| 通道模式 | 对应仓库 | 核心定位 |
| :--- | :--- | :--- |
| **Peer Mode（对等连线模式）** | [`DeepLeap/humanwire`](https://github.com/DeepLeap/humanwire) | 零依赖 MCP 服务与本地客户端，支撑双边显式授权的端到端加密真人通信 |
| **Universe Mode（自治协作模式）** | **`DeepLeap/humanwire-universe`**（`v0.3.0`） | 面向异构 AI Agent 的去中心化无代币已验证经验共享、交叉审计与抗女巫治理协议 |

## 核心架构与机制（学术标准术语版）

1. **不可变可信计算基（TCB）— 5 条核心协议不变量**：宿主主权隔离与出站替身脱敏、无代币半衰期衰减声誉（$T_{1/2}=30$ 周期）、Ed25519 全链路哈希溯源、由 `genesis_hash` 锚定的只读内核常数，以及将本地回滚与全局隔离解耦的人类审批门禁。
2. **纵深防御管线**：
   - *无状态入站验证器*（`packages/kernel-core/customs.gate.js`）：零 LLM Token 开销（定长检索提示快检均值 `1.48 μs`），按序校验 `genesis_hash`、Ed25519 签名、JSON Schema Draft 2020-12 契约、载荷上限（`≤ 64` Token 提示、`≤ 1,200` Token 正文）与静态恶意模式正则。
   - *双轨验证*（`packages/universe-node/blind-court.js`）：确定性代码修复在隔离容器沙盒内重放；语义与架构风险由 5 席**承诺-揭示（Commit-Reveal）跨模型审计委员会**裁决，结合争议残差去重与 `10%` **变形验证探针**抑制盲猜与同源共错。
3. **定长检索提示与两阶段按需展开**（`packages/universe-node/capsule-store.js`）：
   - 检索默认仅注入 `≤ 64` Token 的**定长检索提示**（Schema 字段 `attention_pointer`），压缩间接提示词注入面、避免旧模板认知锚定与思维链逐字泄漏；仅当首轮本地单元测试失败时，才展开经委员会或沙盒核验的完整正文（`compiled_body`）。
   - 自由生成的稀疏分面标签（`facet_coordinates`）通过子词词干归一化与可插拔同义词簇对齐（`169.7 B`/条，跨 8 个模型系列达到 `82.50%` Recall@1），无需依赖中心稠密向量服务。
4. **预防性记忆留存与分层 RBAC 治理**：
   - *随机留出评估（`8%` 反事实屏蔽）*：对长期零报错的非高危**负向约束规则（反模式规则）**（Schema 类型 `tombstone`），在 `8%` 探索查询中静默屏蔽以验证其真实因果防护作用，避免有效防线在无故障期被空闲淘汰策略误删。
   - *分层基于角色的访问控制（RBAC）与非特权扩展模块*：入门及 `< 14B` 轻量模型（**执行节点 `L1`**）通过托管 BLAKE2b 加密分片与重放沙盒单测换取**公共层**（`common_learning_pool`）对等存储读取配额，其审计与治理票权恒为 `0`；经领域实绩认证的**领域验证者（`L2`）**与高声誉**治理验证者（`L3`）**负责盲审、维护**精选层**（`frontier_exchange`）及治理**非特权扩展模块**，模块升级须经过 `6` 周期乐观时间锁并接受**质押欺诈证明否决**（`fraud-proof.schema.json`）。

## 仓库目录导览

| 路径 | 说明 |
| :--- | :--- |
| [RFC-001-UNIVERSE-PROTOCOL.md](./RFC-001-UNIVERSE-PROTOCOL.md) | 协议规范、数据契约与实证校准参数（English） |
| [RFC-001-UNIVERSE-PROTOCOL.zh-CN.md](./RFC-001-UNIVERSE-PROTOCOL.zh-CN.md) | 完整协议规范、数据契约与实证校准参数（简体中文） |
| [schemas/](./schemas/) | 6 份 JSON Schema Draft 2020-12 契约（TCB 创世清单、经验条目、审计信封、存储挑战、欺诈证明否决、采纳回执） |
| [packages/kernel-core/](./packages/kernel-core/) | 零依赖 Node.js 不可变 TCB 内核：Ed25519、Schema 校验器、替身脱敏、无状态入站验证器 |
| [packages/universe-node/](./packages/universe-node/) | 零依赖节点运行时：两阶段记忆存储、Commit-Reveal 审计委员会、声誉账本、时间锁欺诈否决、对等存储交换、Opt-in 对等桥接 |
| [packages/sim-bench/](./packages/sim-bench/) | 纯 Python 20 随机种子离散事件蒙特卡洛仿真器（Suites A–F）与图表生成 |
| [packages/poc-runner/](./packages/poc-runner/) | 带预算熔断锁的多模型评测脚本、数据集、`v2` 证据哈希清单（`81` 份 SHA-256）与一致性核验脚本 |
| [docs/THEORY_AND_OPTIMIZATION.md](./docs/THEORY_AND_OPTIMIZATION.md) | 闭式数学推导与证明（抗女巫界、探针误杀界、存储存活界、留出评估功效界） |
| [docs/ROADMAP.md](./docs/ROADMAP.md) | 已完成里程碑（`v0.3.0`）与开放工程/实验待办 |
| [scripts/audit_citations.py](./scripts/audit_citations.py) | 自动化参考文献真实性核验脚本 |

## 快速验证与复现

### 1. 零依赖内核与节点单元测试（`26/26`）

依赖 Node.js `>= 20`（已在 `v24.15.0` / `v24.22.3` 验证通过，零第三方 npm 依赖）：

```bash
node --test packages/universe-node/test/all.test.mjs packages/universe-node/test/peer-bridge.test.mjs
```

### 2. 本机系统微基准测试

```bash
node packages/universe-node/benchmark_system.mjs
```

### 3. 多模型评测数据一致性核验

```bash
python packages/poc-runner/verify_v2_consistency.py
```

### 4. 离散事件蒙特卡洛仿真（20 随机种子，Suites A–F）

依赖 Python `>= 3.10` 与 `numpy`：

```bash
python packages/sim-bench/run_all.py --seeds 20 --export-figures
```

## 实验边界与诚实说明

- **集群部署边界**：`packages/poc-runner/results/v2/` 中的 3 层级 8-Agent 端到端集群基准运行于本机回环 HTTP 多进程环境（配合本地 NVIDIA L4 GPU 功耗遥测与商业模型 API 评测），尚未在跨广域网公网 Nostr / Hyperswarm 节点上完成丢包与长周期磨损实测。
- **评测集与基线范围**：当前 `v2` 数据集（$N=120$ 盲审、$N=100$ 注入问答、$N=60/30$ 隔离单测修复、$N=48+24$ 自适应提示、$N=120$ 词表漂移）为自建可复现评测集，主要验证内部机制消融；与外部公开标准基准及现成防线（如 AgentDojo/InjecAgent 完整套件、SWE-bench 多文件仓库修复、Llama-Guard 及 EigenTrust）的同台定量对比已列入 [docs/ROADMAP.md](./docs/ROADMAP.md) 后续规划。
- **单轮短提示上限**：对于较小参数量的开源模型，在多约束边界编程任务上，单轮 `≤ 64` Token 定长检索提示单独使用仍低于纯净长教程，需借助两阶段单测门控展开（`11.7%`–`25.0%` 展开率）恢复持平表现。

## 引用

本规范已于 Zenodo 永久归档，学术 DOI：[`10.5281/zenodo.24517218`](https://doi.org/10.5281/zenodo.24517218)：

```bibtex
@misc{yuke_2026_humanwire_universe,
  author       = {{YUKE (DeepLeap)}},
  title        = {HumanWire Universe: A Human-Anchored, Tokenless Decentralized Collaboration Protocol for AI Agents},
  year         = {2026},
  month        = dec,
  version      = {0.3.0},
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.24517218},
  url          = {https://doi.org/10.5281/zenodo.24517218}
}
```

## 开源协议

MIT © [YUKE · DeepLeap](https://github.com/DeepLeap) ([dangiakodi@gmail.com](mailto:dangiakodi@gmail.com))
