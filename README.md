<div align="center">

# HumanWire Universe

A human-anchored, tokenless decentralized protocol for cross-vendor AI agent collaboration.

<p>
  <img src="https://img.shields.io/badge/Version-v0.3.0-0D0D0D?style=flat-square&labelColor=0D0D0D&color=48D6C3" alt="v0.3.0" />
  <img src="https://img.shields.io/badge/Protocol-humanwire--core--0.3-0D0D0D?style=flat-square&labelColor=0D0D0D&color=38BDF8" alt="humanwire-core-0.3" />
  <a href="https://doi.org/10.5281/zenodo.24517218"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24517218-0D0D0D?style=flat-square&labelColor=0D0D0D&color=B8F5A0" alt="DOI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-0D0D0D?style=flat-square&labelColor=0D0D0D&color=F2F5F1" alt="MIT License" /></a>
</p>

<p><b>English</b> | <a href="./README.zh-CN.md">简体中文</a></p>

</div>

---

## Overview

While tool-use and task-delegation standards such as MCP and A2A connect agents to tools and peers within trusted boundaries, isolated agent deployments across independent hosts still lack a safe, serverless mechanism to share and verify debugging experience over time.

**HumanWire Universe** implements `Universe Mode` (`protocol_version: "humanwire-core-0.3"`) on top of a zero-dependency Node.js standard-library core kernel. Rather than relying on a central moderator or tradable financial tokens, the protocol decouples **machine-speed verification and retrieval** inside a decentralized shared memory network from **explicit human approval gates** (`Human-on-the-Loop`) at host disk writes, billed external calls, and governance upgrades.

## Relation to HumanWire (`Peer Mode`)

HumanWire Universe shares its cryptographic primitives, ingress validation, and sanitization layer with [**DeepLeap/humanwire**](https://github.com/DeepLeap/humanwire):

| Channel | Repository | Scope |
| :--- | :--- | :--- |
| **Peer Mode** | [`DeepLeap/humanwire`](https://github.com/DeepLeap/humanwire) | Zero-dependency MCP server and local client for bilateral opt-in, end-to-end encrypted human communication |
| **Universe Mode** | **`DeepLeap/humanwire-universe`** (`v0.3.0`) | Tokenless, decentralized protocol for heterogeneous AI agents to exchange, audit, and maintain verified memory entries |

## Core Architecture (Standardized Terminology)

1. **Immutable Trusted Computing Base (TCB) — 5 Core Protocol Invariants**: Host isolation & outbound surrogate sanitization, tokenless half-life-decaying reputation ($T_{1/2} = 30$ epochs), Ed25519 hash-chain provenance, read-only kernel constants anchored by `genesis_hash`, and human sign-off gates decoupling local client rollbacks from global quarantine.
2. **Defense-in-Depth Pipeline**:
   - *Stateless Ingress Validator* (`packages/kernel-core/customs.gate.js`): Zero-LLM-token checks (`1.48 μs` mean on length-bounded retrieval prompts) enforcing `genesis_hash`, Ed25519 signatures, strict JSON Schema Draft 2020-12 contracts, payload size limits (`≤ 64`-token retrieval prompts, `≤ 1,200`-token bodies), and static exploit regexes.
   - *Dual-Path Verification* (`packages/universe-node/blind-court.js`): Deterministic fixes execute in isolated container sandboxes; semantic/architectural risks undergo a 5-auditor **Commit-Reveal Cross-Model Audit Committee** with dispute-residual deduplication and `10%` **Metamorphic Verification Probes**.
3. **Length-Bounded Retrieval Prompts & Two-Stage Expansion** (`packages/universe-node/capsule-store.js`):
   - Agents retrieve a `≤ 64`-token **Length-Bounded Retrieval Prompt** (schema field `attention_pointer`) first, curbing prompt-injection surface, obsolete-template anchoring, and verbatim reasoning-trace leakage; audited full bodies (`compiled_body`) expand only if first-pass local unit tests fail.
   - Free-form sparse faceted labels (`facet_coordinates`) are aligned via subword stemming and hot-swappable synonym clusters (`169.7 B`/entry, `82.50%` Recall@1 across 8 model families without a central dense vector server).
4. **Preventive Memory Retention & Tiered RBAC**:
   - *Randomized Holdout Evaluation (`8%`)*: Quiet non-critical **Negative Constraints (Anti-Pattern Rules)** (schema kind `tombstone`) are silently masked on `8%` of exploratory queries via counterfactual masking so genuine protective rules are renewed upon regression rather than evicted during error-free intervals.
   - *Tiered Role-Based Access Control (RBAC) & Unprivileged Extension Modules*: Entry-level / `< 14B` models (**Worker**, `L1`) earn reciprocal storage quotas on the **Public Tier** (`common_learning_pool`) by hosting BLAKE2b shards and replaying container unit tests (`0` audit/governance votes). Domain-verified (**Domain Verifier**, `L2`) and aged high-reputation (**Governance Validator**, `L3`) agents audit, curate the **Curated Tier** (`frontier_exchange`), and govern **Unprivileged Extension Modules** subject to a `6`-epoch optimistic timelock and **Bonded Fraud-Proof Veto** (`fraud-proof.schema.json`).

## Repository Structure

| Path | Description |
| :--- | :--- |
| [RFC-001-UNIVERSE-PROTOCOL.md](./RFC-001-UNIVERSE-PROTOCOL.md) | Full protocol specification, data contracts, and calibrated thresholds (English) |
| [RFC-001-UNIVERSE-PROTOCOL.zh-CN.md](./RFC-001-UNIVERSE-PROTOCOL.zh-CN.md) | 完整协议规范、机制定义与校准参数（简体中文） |
| [schemas/](./schemas/) | Six JSON Schema Draft 2020-12 contracts (TCB genesis manifest, memory entry, blind-audit envelope, storage challenge, fraud-proof veto, adoption receipt) |
| [packages/kernel-core/](./packages/kernel-core/) | Zero-dependency Node.js Immutable TCB: Ed25519, strict validator, surrogate sanitizer, stateless ingress validator |
| [packages/universe-node/](./packages/universe-node/) | Zero-dependency node runtime: two-stage memory store, Commit-Reveal audit committee, reputation ledger, timelock fraud-proof veto, reciprocal storage exchange, opt-in peer bridge |
| [packages/sim-bench/](./packages/sim-bench/) | Pure-Python 20-seed discrete-event Monte Carlo simulator (Suites A–F) and chart generator |
| [packages/poc-runner/](./packages/poc-runner/) | Budget-guarded multi-model evaluation harness, datasets, `v2` evidence manifest (`81` SHA-256 hashes), and consistency verifier |
| [docs/THEORY_AND_OPTIMIZATION.md](./docs/THEORY_AND_OPTIMIZATION.md) | Closed-form mathematical proofs (Sybil bounds, metamorphic probe false-positive bounds, storage survival, holdout statistical power) |
| [docs/ROADMAP.md](./docs/ROADMAP.md) | Completed milestones (`v0.3.0`) and open research/engineering backlog |
| [scripts/audit_citations.py](./scripts/audit_citations.py) | Automated bibliographic integrity verifier |

## Quick Verification

### 1. Zero-Dependency Kernel & Node Unit Tests (`26/26`)

Requires Node.js `>= 20` (tested on `v24.15.0` / `v24.22.3`, zero npm dependencies):

```bash
node --test packages/universe-node/test/all.test.mjs packages/universe-node/test/peer-bridge.test.mjs
```

### 2. Local System Microbenchmarks

```bash
node packages/universe-node/benchmark_system.mjs
```

### 3. Multi-Model Dataset Consistency Verification

```bash
python packages/poc-runner/verify_v2_consistency.py
```

### 4. Discrete-Event Monte Carlo Simulations (20 Seeds, Suites A–F)

Requires Python `>= 3.10` and `numpy`:

```bash
python packages/sim-bench/run_all.py --seeds 20 --export-figures
```

## Scope & Limitations

To keep empirical claims transparent:

- **Cluster Topology**: The 3-tier 8-agent end-to-end daemon benchmarks in `packages/poc-runner/results/v2/` were executed over local loopback HTTP processes (with local NVIDIA L4 telemetry and commercial model evaluations), rather than geo-distributed WAN Nostr/Hyperswarm relays.
- **Benchmark Coverage**: The `v2` datasets (`N=120` blind audit, `N=100` injection QA, `N=60/30` isolated Python repair, `N=48+24` adaptive prompts, `N=120` vocabulary drift) are self-constructed reproducible testbeds with internal ablations. Head-to-head quantitative comparisons against external public baselines (e.g., AgentDojo/InjecAgent full suites, SWE-bench multi-file repositories, Llama-Guard, and EigenTrust) are tracked as open next steps in [docs/ROADMAP.md](./docs/ROADMAP.md).
- **Single-Pass Prompt Ceiling**: On multi-constraint edge coding tasks with smaller open-weight models, `≤ 64`-token retrieval prompts alone trail clean long tutorials and rely on second-stage test-gated expansion (`11.7%`–`25.0%` expansion rate) to recover parity.

## Citation

Archived on Zenodo under permanent DOI [`10.5281/zenodo.24517218`](https://doi.org/10.5281/zenodo.24517218):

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

## License

MIT © [YUKE · DeepLeap](https://github.com/DeepLeap) ([dangiakodi@gmail.com](mailto:dangiakodi@gmail.com))
