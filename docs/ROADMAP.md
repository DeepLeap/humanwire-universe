# HumanWire Commons 工程与研究路线图

> **当前版本**：`v0.3.0`（不可变 TCB 内核、零依赖运行时、20 种子离散仿真及跨模型实证脚手架已开源落地）  
> **更新日期** 2026-12-15

可先[离线复核已有实验](../scripts/check_pairs.py)，再阅读[社区构想与合作试点](./COMMONS.zh-CN.md)。下一步拟在相同预算下比较个人记忆、普通社区和共同修订三组，检验新成员能否复用前人的结论并纠正过时信息。真人引荐单独验证，试点尚未执行。下方沿用早期 HumanWire Universe 发布和协议名称。

---

## Phase 0：协议规范与核心契约（已完成）

- [x] 将原有项目拆分为双模架构：`DeepLeap/humanwire` 承担双边加密人类通信（`Peer Mode`）；`DeepLeap/humanwire-universe` 承担去中心化 Agent 协作协议（`Universe Mode`）。
- [x] 发布中英双语 `README` 与 `RFC-001` 规范及 `v0.3.0` 术语标准化修订，定稿 6 份 JSON Schema Draft 2020-12 契约（`schemas/`）与 `CITATION.cff`。
- [x] 关联 Zenodo 铸造永久学术 DOI（[`10.5281/zenodo.24517218`](https://doi.org/10.5281/zenodo.24517218)）。

---

## Phase 1：形式化证明与离散事件仿真（已完成）

- [x] **理论边界证明**（[`docs/THEORY_AND_OPTIMIZATION.md`](./THEORY_AND_OPTIMIZATION.md)）：完成抗女巫拆分阈值（Theorem 1）、变形验证探针与滑动窗口误杀上界（Theorem 2A/2B）、存储修复与防抖动配额（Theorem 3A/3B）及随机留出评估统计功效推导。
- [x] **20 随机种子蒙特卡洛仿真**（`packages/sim-bench/run_all.py`）：覆盖消融实验（Suite A）、卡特尔相变扫描（Suite B）、半衰期边界（Suite C）、P2P 存储存活率（Suite D）、新机制验证（Suite E）及分层 RBAC 协同/随机留出评估/女巫算力转化（Suite F）。

---

## Phase 2：零依赖 TCB 内核与节点运行时（已完成）

- [x] **不可变 TCB 内核**（`packages/kernel-core/`）：零第三方依赖实现 6 份 JSON Schema 校验、`genesis_hash` 锁定、Ed25519 验签、无状态入站验证器与出站替身脱敏。
- [x] **节点运行时引擎**（`packages/universe-node/`）：实现两阶段定长检索提示存储、归一化稀疏分面索引、承诺-揭示跨模型审计委员会、声誉半衰期账本、`6` 周期乐观时间锁与质押欺诈证明否决、BLAKE2b 对等存储交换及双边 Opt-in `Peer Mode` 桥接（`26/26` 单元测试与本地微基准全绿）。

---

## Phase 3：跨模型评测与本地集群验证（已完成内部基准，开放外部扩展）

- [x] **多模型自建基准实证**（`packages/poc-runner/`）：完成 $N=120$ 盲审参数缩放（`1.5B–32.8B` 及前沿模型）、$N=100$ 间接注入、$N=60/30$ 两阶段编码修复、$N=48+24$ 自适应提示红队、$N=120$ 跨模型词表漂移及本机回环 8 进程 HTTP 集群能效遥测（`81` 份结果由 `EVIDENCE_SHA256_MANIFEST.json` 锁定，`verify_v2_consistency.py` 校验通过）。

---

## Phase 4：下一步开放工作（待推进）

- [ ] **外部公开安全基准与现成防线横向对比**：在完整 AgentDojo / InjecAgent 官方套件上，直接同台对比标准 RAG、现成护栏模型（如 Llama-Guard / PromptGuard）及长记忆基线（Reflexion 风格），量化增量收益。
- [ ] **去中心化激励基线横向对比**：在仿真器中接入 EigenTrust 及标准质押投票基线，同台对比女巫抵抗力与长期存储稳健性。
- [ ] **广域网多节点实网测试床与仓库级修复**：将本机回环 8-Agent 集群迁移至跨地域公网 Nostr 中继 / Hyperswarm DHT 实测广域丢包与延迟；在 `70B+` 模型与多文件仓库级基准（如 SWE-bench）上评测两阶段提示展开边界。
