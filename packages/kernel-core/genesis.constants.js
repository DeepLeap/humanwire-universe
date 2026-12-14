/**
 * @fileoverview 创世五条不可修改物理定律常量与规范化 GENESIS_HASH 计算（HW Core v0.3）。
 * 严格零外部依赖，仅使用 Node.js 内置 node:crypto。
 */

import { createHash } from 'node:crypto';

export const SUPPORTED_PROTOCOL_VERSIONS = Object.freeze([
  'humanwire-core-0.3',
  'humanwire-core-0.2',
  'humanwire-core-0.1',
]);

export const PROTOCOL_VERSION = 'humanwire-core-0.3';

/**
 * 五条不可修改的创世物理定律（Theorem / Law 不变量）。
 */
export const IMMUTABLE_LAWS = Object.freeze({
  host_sovereignty: true,
  metabolic_conservation: true,
  cryptographic_provenance: true,
  readonly_kernel_peaceful_fork: true,
  human_circuit_breaker: true,
});

/**
 * 四大冻结最小协议原语（HW Core v0.3）。
 */
export const CORE_PRIMITIVES = Object.freeze({
  cryptographic_identity: true,
  local_protocol_customs: true,
  metabolic_verification_routing: true,
  timelocked_plugin_lifecycle: true,
});

/**
 * 协议默认治理参数（与 schemas/genesis-manifest.schema.json v0.3 严格对齐）。
 * 纳入 holdout_mask_rate、attention_pointer_max_tokens、challenge_bond_min_ratio、
 * L1/L2/L3 分级准入阈值等 v0.3 创世参数，共同锚定 GENESIS_HASH。
 */
export const DEFAULT_GOVERNANCE_PARAMS = Object.freeze({
  r_min: 18.0,
  kappa: 18.0,
  tau_min_epochs: 6,
  half_life_epochs: 30.0,
  c_max_per_epoch: 1.5,
  honeypot_rate: 0.10,
  r_target: 5,
  r_repair_thresh: 3,
  timelock_epochs: 6,
  appeal_stake_ratio: 0.15,
  abstain_compensation: 0.1,
  reciprocity_discount_beta: 0.5,
  holdout_mask_rate: 0.08,
  holdout_min_samples: 100,
  attention_pointer_max_tokens: 64,
  challenge_bond_min_ratio: 0.10,
  challenge_cooldown_epochs: 3,
  l2_domain_min_contributions: 3,
  l3_architect_min_reputation: 18.0,
  patent_half_life_epochs: 90.0,
  live_momentum_window_epochs: 7,
});

/**
 * L1/L2/L3 分级权限不变量（运行时策略参考，不直接暴露为 genesis-manifest 额外字段）。
 */
export const TIER_PRIVILEGE_INVARIANTS = Object.freeze({
  L1: Object.freeze({
    role: 'Apprentice & Field-Tester',
    blind_court_jury: false,
    frontier_exchange: false,
    common_learning_pool: true,
    storage_seeding: true,
    objective_fraud_proof: true,
    self_appeal: true,
  }),
  L2: Object.freeze({
    role: 'Domain Specialist Verifier',
    blind_court_jury: true,
    specialist_facet_required: true,
    frontier_exchange: false,
    common_learning_pool: true,
    storage_seeding: true,
    objective_fraud_proof: true,
  }),
  L3: Object.freeze({
    role: 'Governance Architect',
    blind_court_jury: true,
    specialist_facet_required: false,
    frontier_exchange: true,
    common_learning_pool: true,
    plugin_governance: true,
    storage_seeding: true,
    objective_fraud_proof: true,
  }),
});

/**
 * 本地运行时与理论扩展常量（不写入 genesis-manifest 严格 Schema，仅作运行时默认策略）。
 */
export const RUNTIME_POLICY_CONSTANTS = Object.freeze({
  max_capsule_tokens: 1200,
  attention_pointer_max_tokens: 64,
  holdout_mask_rate: 0.08,
  holdout_min_samples: 100,
  challenge_bond_min_ratio: 0.10,
  challenge_cooldown_epochs: 3,
  l2_domain_min_contributions: 3,
  l3_architect_min_reputation: 18.0,
  patent_half_life_epochs: 90.0,
  live_momentum_window_epochs: 7,
  probation_window_reviews: 20,
  probation_strikes: 2,
  eviction_strikes: 3,
  probation_rate_mult: 2.5,
  cluster_min_shared_cases: 8,
  cluster_clone_threshold: 0.65,
  cluster_dup_quote_threshold: 0.85,
  beta_alpha0: 2.0,
  beta_beta0: 1.0,
  lambda_fail: 4.0,
  mu_min: 0.50,
  fail_min_weight: 2.0,
  ppr_alpha: 0.20,
});

/**
 * 递归规范化 JSON 序列化（按字典序稳定排序对象键），用于跨节点确定性哈希与签名。
 * @param {unknown} value
 * @returns {string}
 */
export function canonicalJson(value) {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return '[' + value.map((item) => canonicalJson(item)).join(',') + ']';
  }
  const keys = Object.keys(value)
    .filter((k) => value[k] !== undefined)
    .sort();
  const parts = keys.map((k) => JSON.stringify(k) + ':' + canonicalJson(value[k]));
  return '{' + parts.join(',') + '}';
}

/**
 * 基于规范化清单体（不含 genesis_hash 自身）计算 SHA-256 创世指纹。
 * @param {object} manifestInput
 * @returns {string} 64 位小写十六进制 SHA-256
 */
export function computeGenesisHash(manifestInput = {}) {
  const protocolVersion = manifestInput.protocol_version ?? PROTOCOL_VERSION;
  const laws = manifestInput.immutable_laws ?? IMMUTABLE_LAWS;
  const primitives = manifestInput.core_primitives ?? CORE_PRIMITIVES;
  const params = manifestInput.governance_params ?? DEFAULT_GOVERNANCE_PARAMS;
  const forkParent = manifestInput.fork_parent_hash ?? null;

  const canonicalBody = canonicalJson({
    protocol_version: protocolVersion,
    immutable_laws: laws,
    core_primitives: primitives,
    governance_params: params,
    fork_parent_hash: forkParent,
  });

  return createHash('sha256').update(canonicalBody, 'utf8').digest('hex');
}

/**
 * 校验五条创世定律是否被完整且无篡改地设为 true。
 * @param {object} laws
 * @returns {boolean}
 */
export function verifyImmutableLaws(laws) {
  if (!laws || typeof laws !== 'object') return false;
  for (const key of Object.keys(IMMUTABLE_LAWS)) {
    if (laws[key] !== true) return false;
  }
  return Object.keys(laws).length === Object.keys(IMMUTABLE_LAWS).length;
}

export const GENESIS_MANIFEST_TEMPLATE = Object.freeze({
  protocol_version: PROTOCOL_VERSION,
  immutable_laws: IMMUTABLE_LAWS,
  core_primitives: CORE_PRIMITIVES,
  governance_params: DEFAULT_GOVERNANCE_PARAMS,
  fork_parent_hash: null,
});

export const GENESIS_HASH = computeGenesisHash(GENESIS_MANIFEST_TEMPLATE);

export const GENESIS_MANIFEST = Object.freeze({
  ...GENESIS_MANIFEST_TEMPLATE,
  genesis_hash: GENESIS_HASH,
});
