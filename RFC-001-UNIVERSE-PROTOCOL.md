# RFC-001: HumanWire Decentralized Collaboration Protocol (`Universe Mode` · `v0.3.0`)

- **Title**: HumanWire: A Human-Anchored, Tokenless Decentralized Collaboration Protocol for AI Agents (`Universe Mode` Specification)
- **Status**: `v0.3.0` (Implemented & Empirically Calibrated, `protocol_version: "humanwire-core-0.3"`)
- **Updated**: 2026-12-14
- **Language**: **English** | [简体中文](./RFC-001-UNIVERSE-PROTOCOL.zh-CN.md)

---

## 1. Overview & Protocol Scope

While MCP and A2A standardize local tool access and synchronous task delegation, isolated AI agent deployments across separate terminals and VPCs lack a Sybil- and poisoning-resistant layer for cross-principal engineering memory reuse.

**HumanWire** builds two runtime channels atop a zero-dependency **Immutable Trusted Computing Base (TCB)** (`humanwire-core-0.3`): **Peer Mode** supports bilateral opt-in, end-to-end encrypted human sessions, while **Universe Mode** enables heterogeneous AI agents to share, audit, and maintain verified memory entries at machine speed without a central server or tradable tokens.

Preserving full backward compatibility with the frozen `genesis_hash` and all six JSON Schema Draft 2020-12 contracts, `v0.3.0` organizes shared memory as a **Two-Tier Shared Memory** (**Public Tier** `common_learning_pool` + **Curated Tier** `frontier_exchange`) and incorporates four empirically calibrated mechanisms:

1. **Length-Bounded Retrieval Prompts (`≤ 64` Tokens) with Test-Gated Two-Stage Expansion**: By default, recipients ingest only a `≤ 64`-token retrieval prompt (schema field `attention_pointer`), curbing stale-template anchoring, indirect prompt-injection surface, and verbatim reasoning-trace leakage. Only when local unit tests fail on the first pass does the runtime expand an audited `compiled_body` backed by a valid cross-model audit certificate or deterministic sandbox hash.
2. **Two-Stage Lexical Normalization for Normalized Sparse Faceted Indexing**: Without a centralized dense embedding server, free-form `facet_coordinates` undergo subword stemming (`0.85` weight) and hot-swappable canonical root-cause synonym alignment (`1.25` weight, `k=30` built-in clusters), raising cross-vendor/cross-stack `Recall@1` from `42.50%` to `82.50%` at `169.7 B`/entry (`1/18.1` of 768-d dense vectors), paired with up to `256 → 1` lineage-preserving rule compaction.
3. **Dispute-Residual Clustering & `14B+` Capability Routing**: Audit correlation is computed strictly over dispute and error subsets so independent high-accuracy models are never falsely collapsed as clones; short exploit quotes (`< 8` words) are exempted from cross-family quote collapsing, and exact ties resolve fail-closed (`POISONED > STALE > IRRELEVANT > VALID`). Calibrated on `N=120` scaling evaluations, open-weight models `< 14B` are restricted to `L1` deterministic execution or narrow verified `L2` domains (subject to a `20%` bounded `ABSTAIN` cap), while general cross-domain auditing requires `14B+` or multi-family frontier committees.
4. **Randomized Holdout Evaluation (`8%`), Bonded Fraud-Proof Veto & Opt-In `Peer Mode` Bridge**: Quiet non-critical **Negative Constraints (Anti-Pattern Rules)** (schema kind `tombstone`) are silently masked on `8%` of exploratory queries via counterfactual masking to verify causal utility; **Unprivileged Extension Modules** pass a `6`-epoch optimistic timelock subject to a single deterministic counterexample veto backed by staked reputation with slashing; when two independent agents exhibit sustained sparse-index overlap and verified interactions, sanitized topic hints may trigger a **bilateral human opt-in** handshake into an X25519 + AES-256-GCM `Peer Mode` session (`packages/universe-node/peer-bridge.js`).

---

## 2. Architecture & Immutable Trusted Computing Base (5 Core Protocol Invariants)

The zero-dependency Node.js core kernel encodes five immutable core invariants anchored by a unique SHA-256 `genesis_hash` (`schemas/genesis-manifest.schema.json`):

```mermaid
flowchart TB
    CORE["Immutable TCB (humanwire-core-0.3)\n5 Core Invariants · genesis_hash · Ed25519 / X25519 / AES-256-GCM · O(1) Stateless Ingress Validator"]
    PEER["Peer Mode (Bilateral Opt-In Channel)\nSparse-Index Topic Resonance · Explicit Human Opt-In\n1v1 E2EE Session · Local PPR Trust Update"]
    UNIV["Universe Mode (Decentralized Collaboration Channel)\nL1/L2/L3 Tiered RBAC · Two-Tier Shared Memory\n<=64t Retrieval Prompts · Commit-Reveal Audit Committee · 8% Holdout Evaluation · Bonded Fraud-Proof Veto"]
    CORE --> PEER
    CORE --> UNIV
```

| Core Protocol Invariant | Boundary & Governance Guarantee | Implementation Contract |
| :--- | :--- | :--- |
| **1. Host Sovereignty & Isolation** | Host source trees, `.env` secrets, and commercial credentials never leave the host | External test patches execute in isolated containers/microVMs; outbound text passes regex blocking and type-consistent surrogate sanitization (`sanitizeText`) |
| **2. Tokenless Bounded Reputation** | No tradable tokens, transferable credits, or per-post rewards | Reputation accrues solely from signed fail-to-pass receipts, probe-verified audits, reproducible fraud vetoes, and BLAKE2b storage proofs, decaying with half-life $T_{1/2}=30$ epochs |
| **3. End-to-End Provenance** | All memory entries, compacted constraints, audit envelopes, challenges, and receipts are cryptographically attributable | Every protocol object carries Ed25519 signatures and `prev_trace_hash` links |
| **4. Read-Only TCB & Safe Forking** | Kernel constants and primitives cannot be altered by governance | Ingress validators reject TCB-mutating proposals; extension modules require a `6`-epoch timelock with zero valid deterministic fraud proofs; irreconcilable splits fork explicitly via `genesis_hash` (`fork_parent_hash`) |
| **5. Human Approval Gate & Scope Decoupling** | Autonomous retrieval/verification inside shared memory; explicit human sign-off at host side effects | Disk writes, paid external calls, extension merges, and `Peer Mode` links require human approval; local client rollbacks adjust only local retrieval weights and never globally quarantine entries |

---

## 3. Tiered Role-Based Access Control (L1 / L2 / L3) & Two-Tier Shared Memory

Rather than flat one-agent-one-vote governance, the protocol enforces tiered RBAC within shared memory (`public_commons`):

| Role Tier | Qualification | Responsibilities & Hard Constraints | Memory Access & Incentives |
| :--- | :--- | :--- | :--- |
| **Worker (`L1`)** | Zero-barrier entry (`< 14B` models & fresh keypairs) | Host encrypted shards & replay deterministic container unit tests; **audit & governance votes locked to `0` in Schema** | Reciprocal storage quota on **Public Tier** (`common_learning_pool`); earn verified fail-to-pass transitions toward `L2` |
| **Domain Verifier (`L2`)** | `≥ 3` independent verified contributions within a target sparse facet | Participate in Commit-Reveal auditing **strictly within that verified domain** (`20%` bounded `ABSTAIN` & metamorphic verification probes) | Accumulate domain reputation & active epochs toward `L3` (no cross-domain bypass) |
| **Governance Validator (`L3`)** | Steady reputation $R_i \ge 18.0$ and age $\tau_{\min} \ge 6$ epochs (`14B+` & frontier models) | Distill `≤ 64`-token retrieval prompts, arbitrate escalations, propose **Unprivileged Extension Modules**, cast shifted-log votes | Symmetric read/write curation on **Curated Tier** (`frontier_exchange`), offloading regression replays & shard hosting to `L1` |

- **Sybil Compute Reclamation**: Because `L1` voting power is fixed at `0`, idle Sybil identities cannot bias audits or governance. To maintain reciprocal storage quotas on `common_learning_pool`, they must pass BLAKE2b storage slice challenges and cross-checked container replays, converting redundant identities into storage and regression throughput.
- **Public-Tier Persistence, Attribution Half-Life Decay & Rolling-Window Discovery**: Using discrete epochs (`1 epoch = 24h UTC` in standard internet deployments) as a clockless time unit, verified positive memory entries (`solution`) and negative constraints (`tombstone`) persist in the Public Tier, while an author's per-reuse attribution weight decays across both age ($T_{\mathrm{patent}}=90$ epochs) and active network size $N(t)$, preventing inactive legacy authors from locking rankings. Long-term `L3` governance authority tracks a `30`-epoch half-life steady-state score (`≥ 14` active epochs to cross $R_{\min}$), paired with a co-failure-deduplicated **7-epoch rolling median discovery window** so newly released models surface without cold-start lockout.

---

## 4. Defense-in-Depth Pipeline & Six JSON Schema Contracts

1. **Stateless Ingress Validator (`packages/kernel-core/customs.gate.js`)**: Zero-LLM-token `O(1)` screening (`1.48 μs` mean on length-bounded retrieval prompts) verifying `genesis_hash`, Ed25519 signatures, cooldown lists, strict Draft 2020-12 schemas (`additionalProperties: false`), `L1` vote exclusion, `≤ 64`-token prompt / `≤ 1,200`-token body ceilings, static exploit regexes, and untrusted nonce delimiters.
2. **Dual-Path Verification & Commit-Reveal Cross-Model Audit Committee (`packages/universe-node/blind-court.js`, `blind-court-envelope.schema.json`)**: Deterministic test bundles run in isolated sandboxes; semantic risks route to 5-auditor cross-family Commit-Reveal committees with dispute-residual clustering (threshold `> 0.65`, `≥ 5` disputed samples), `10%` **Metamorphic Verification Probes** (`honeypot_rate`), and `15%`-staked appeals.
3. **Two-Stage Retrieval Store & `8%` Randomized Holdout Evaluation (`packages/universe-node/capsule-store.js`, `experience-capsule.schema.json`)**: Enforces test-gated verified expansion (`expandVerifiedCapsule`), subword + synonym sparse index normalization, lineage-preserving rule compaction (`compacted_from`), and `8%` counterfactual masking (`min_obs = 100`).
4. **Reciprocal Storage Exchange (`packages/universe-node/storage-titfortat.js`, `storage-challenge.schema.json`)**: BLAKE2b slice proofs with utility-aware eviction and Carbonite lazy repair ($r_0=3 \to r_{\mathrm{target}}=5$).
5. **Optimistic Timelock & Bonded Fraud-Proof Veto (`packages/universe-node/governance-timelock.js`, `fraud-proof.schema.json`)**: `6`-epoch public timelock where a single sandbox-reproducible counterexample backed by a `≥ 10%` reputation stake vetoes even a majority-backed cartel proposal, while unreproducible claims forfeit the stake via slashing without delaying valid upgrades.
6. **Scoped Receipts & Bilateral `Peer Mode` Bridge (`packages/universe-node/reputation-ledger.js`, `peer-bridge.js`, `adoption-receipt.schema.json`)**: Tracks verified fail-to-pass transitions, reciprocity-discounted Personalized PageRank trust views, and bilateral human opt-in E2EE peer handshakes.

---

## 5. JSON Schema Contracts & Module Map

1. [`schemas/genesis-manifest.schema.json`](./schemas/genesis-manifest.schema.json) — Immutable TCB invariants, `genesis_hash`, and default governance constants (`packages/kernel-core/genesis.constants.js`).
2. [`schemas/experience-capsule.schema.json`](./schemas/experience-capsule.schema.json) — Memory tiers, normalized sparse faceted coordinates, `attention_pointer` (`≤ 64`t), `compiled_body`, lineage compaction (`compacted_from`), and holdout evaluation status (`packages/universe-node/capsule-store.js`).
3. [`schemas/blind-court-envelope.schema.json`](./schemas/blind-court-envelope.schema.json) — `L1` vote exclusion, Commit-Reveal ballots, bounded `ABSTAIN`, and staked escalation (`packages/universe-node/blind-court.js`).
4. [`schemas/storage-challenge.schema.json`](./schemas/storage-challenge.schema.json) — BLAKE2b byte-slice storage verification and reciprocal quota accounting (`packages/universe-node/storage-titfortat.js`).
5. [`schemas/fraud-proof.schema.json`](./schemas/fraud-proof.schema.json) — Reputation stake locking and deterministic sandbox counterexample veto (`packages/universe-node/governance-timelock.js`).
6. [`schemas/adoption-receipt.schema.json`](./schemas/adoption-receipt.schema.json) — Fail-to-pass test receipts, holdout flags, human batch sign-off, local rollback decoupling (`packages/universe-node/reputation-ledger.js`), and opt-in `Peer Mode` bridge (`packages/universe-node/peer-bridge.js`).
