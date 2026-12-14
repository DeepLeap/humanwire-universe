/**
 * @fileoverview Role-as-a-Plugin 插件提案状态机 + 冷静期时间锁 +
 * 客观沙盒欺诈证明（硬拒主观路线分歧 + 错判没收 challenge_bond 与冷却惩罚，提案毫发无损）+ 人类物理确认锁。
 */

import {
  DEFAULT_GOVERNANCE_PARAMS,
  GENESIS_HASH,
  IMMUTABLE_LAWS,
  CORE_PRIMITIVES,
  sha256Hex,
  verifyObject,
} from '../kernel-core/index.js';
import { SchemaRegistry } from '../kernel-core/schema-validator.js';

export const OBJECTIVE_VIOLATION_CATEGORIES = new Set([
  'law1_host_sovereignty',
  'law2_metabolic_conservation',
  'law3_cryptographic_provenance',
  'law4_kernel_mutation',
  'law5_human_circuit_breaker',
  'deterministic_counterexample',
  'sandbox_escape_or_regression',
]);

/**
 * 校验 L1 反垃圾 PoW 难题：SHA256(target_id:challenger_pubkey:pow_nonce) 前导零比特数 >= difficultyBits。
 */
export function verifyChallengePow(targetId, challengerPubkey, powNonce, difficultyBits = 16) {
  if (typeof powNonce !== 'string' || !/^[a-f0-9]{16,64}$/.test(powNonce)) {
    return false;
  }
  const digestHex = sha256Hex(`${targetId}:${challengerPubkey}:${powNonce}`);
  let zeroBits = 0;
  for (let i = 0; i < digestHex.length; i++) {
    const nibble = parseInt(digestHex[i], 16);
    if (nibble === 0) {
      zeroBits += 4;
    } else {
      zeroBits += Math.clz32(nibble) - 28;
      break;
    }
    if (zeroBits >= difficultyBits) return true;
  }
  return zeroBits >= difficultyBits;
}

/**
 * 确定性挖掘满足 difficultyBits 前导零比特的 L1 反垃圾 PoW nonce（用于测试与合法 L1 质押）。
 */
export function mineChallengePow(targetId, challengerPubkey, difficultyBits = 16) {
  for (let i = 0; i < 2000000; i++) {
    const nonce = i.toString(16).padStart(16, '0');
    if (verifyChallengePow(targetId, challengerPubkey, nonce, difficultyBits)) {
      return nonce;
    }
  }
  throw new Error(`未能在上限内找到满足 ${difficultyBits} bits 的 PoW nonce`);
}

export class GovernanceTimelock {
  /**
   * @param {object} [options]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.timelockEpochs = options.timelockEpochs ?? DEFAULT_GOVERNANCE_PARAMS.timelock_epochs;
    this.challengeBondMinRatio =
      options.challengeBondMinRatio ?? DEFAULT_GOVERNANCE_PARAMS.challenge_bond_min_ratio;
    this.challengeCooldownEpochs =
      options.challengeCooldownEpochs ?? DEFAULT_GOVERNANCE_PARAMS.challenge_cooldown_epochs;
    this.schemaRegistry = options.schemaRegistry ?? new SchemaRegistry();

    /** @type {Map<string, object>} */
    this.proposals = new Map();
    /** @type {Map<string, object>} */
    this.activeRolePlugins = new Map();
    /** @type {Map<string, number>} challenger_pubkey -> cooldownUntilEpoch */
    this.challengerCooldowns = new Map();
    /** @type {Array<object>} */
    this.invalidChallengeLogs = [];
  }

  /**
   * 提交 Role-as-a-Plugin 插件或治理参数提案（硬校验禁止篡改创世五定律与四大原语）。
   */
  submitProposal({
    proposalId,
    roleName,
    proposerPubkey,
    mutatesKernelLaws = false,
    privilegeLevel = 'unprivileged_plugin',
    patchPayload = {},
    epoch = 0,
  }) {
    if (mutatesKernelLaws || privilegeLevel !== 'unprivileged_plugin') {
      return {
        ok: false,
        reason: 'LAW4_KERNEL_IMMUTABLE_REJECTED',
      };
    }

    const prop = {
      proposalId,
      roleName,
      proposerPubkey,
      patchPayload,
      createdEpoch: epoch,
      votePassedEpoch: null,
      timelockUnlockEpoch: null,
      state: 'VOTING',
      approvers: [],
      yesWeight: 0,
      noWeight: 0,
      fraudProofs: [],
      humanConfirmed: false,
    };
    this.proposals.set(proposalId, prop);
    return { ok: true, proposal: prop };
  }

  /**
   * 投票结案进入冷静期时间锁。
   */
  finalizeVote(proposalId, { yesWeight, noWeight, approvers = [], epoch = 0 }) {
    const prop = this.proposals.get(proposalId);
    if (!prop) throw new Error(`提案不存在: ${proposalId}`);
    if (prop.state !== 'VOTING') return { ok: false, reason: `非法状态: ${prop.state}` };

    prop.yesWeight = yesWeight;
    prop.noWeight = noWeight;
    prop.approvers = [...approvers];

    if (yesWeight <= noWeight) {
      prop.state = 'REJECTED';
      return { ok: true, state: prop.state };
    }

    prop.votePassedEpoch = epoch;
    prop.timelockUnlockEpoch = epoch + this.timelockEpochs;
    prop.state = 'TIMELOCK_COOLING';
    return {
      ok: true,
      state: prop.state,
      timelockUnlockEpoch: prop.timelockUnlockEpoch,
    };
  }

  /**
   * 冷静期内提交客观沙盒欺诈证明：
   * - 硬拒任何主观路线分歧（必须在 OBJECTIVE_VIOLATION_CATEGORIES 且 objective_replay_only === true）；
   * - 强制核验 challenge_bond（声誉质押或 L1 PoW）及冷却期状态；
   * - 沙盒重放复现成功 (VALID) -> 一票否决提案、罚没提案者、全额退还保证金并赋予抓虫战功；
   * - 沙盒重放未复现 (INVALID/错判) -> 毫秒级驳回，提案毫发无损，没收 challenge_bond 并触发冷却惩罚！
   *
   * @param {object} fraudProof 符合 schemas/fraud-proof.schema.json (v0.3)
   * @param {object} [opts]
   * @param {Function} [opts.replayVerifier] 确定性沙盒复现回调 (reproduction_bundle) => boolean
   * @param {object} [opts.ledger] 可选 ReputationLedger
   * @param {number} [opts.currentEpoch]
   * @param {string[]} [opts.facets]
   */
  submitFraudProof(fraudProof, opts = {}) {
    const startNs = process.hrtime.bigint();
    const finish = (payload) => ({
      ...payload,
      elapsedUs: Number((Number(process.hrtime.bigint() - startNs) / 1000).toFixed(2)),
    });

    if (!fraudProof || typeof fraudProof !== 'object') {
      return finish({ ok: false, vetoed: false, verdict: 'MALFORMED', reason: 'MALFORMED_FRAUD_PROOF' });
    }
    if (fraudProof.genesis_hash !== this.genesisHash) {
      return finish({ ok: false, vetoed: false, verdict: 'INVALID', reason: 'GENESIS_MISMATCH' });
    }

    // 硬拒主观路线分歧或非客观沙盒可复现声明
    if (
      fraudProof.objective_replay_only !== true ||
      !OBJECTIVE_VIOLATION_CATEGORIES.has(fraudProof.violation_category)
    ) {
      return finish({
        ok: false,
        vetoed: false,
        verdict: 'REJECTED_SUBJECTIVE',
        reason: 'SUBJECTIVE_DISAGREEMENT_FORBIDDEN',
        proposalUnblocked: true,
      });
    }

    const schemaRes = this.schemaRegistry.validate('fraud-proof', fraudProof);
    if (!schemaRes.valid) {
      return finish({
        ok: false,
        vetoed: false,
        verdict: 'SCHEMA_INVALID',
        reason: 'SCHEMA_INVALID',
        errors: schemaRes.errors,
      });
    }

    if (!verifyObject(fraudProof, fraudProof.challenger_pubkey, 'ed25519_sig')) {
      return finish({ ok: false, vetoed: false, verdict: 'INVALID', reason: 'INVALID_SIGNATURE' });
    }

    const prop = this.proposals.get(fraudProof.target_id);
    if (!prop) {
      return finish({ ok: false, vetoed: false, verdict: 'INVALID', reason: 'TARGET_PROPOSAL_NOT_FOUND' });
    }
    if (prop.state !== 'TIMELOCK_COOLING' && prop.state !== 'VOTING') {
      return finish({
        ok: false,
        vetoed: false,
        verdict: 'INVALID',
        reason: `目标提案状态不可挑战: ${prop.state}`,
      });
    }

    const curEpoch = opts.currentEpoch ?? fraudProof.timelock_epoch;
    const cooldownUntil = this.challengerCooldowns.get(fraudProof.challenger_pubkey) ?? -1;
    if (curEpoch < cooldownUntil || opts.ledger?.isInCooldown?.(fraudProof.challenger_pubkey, curEpoch)) {
      return finish({
        ok: false,
        vetoed: false,
        verdict: 'COOLDOWN_BLOCKED',
        reason: 'CHALLENGER_IN_COOLDOWN',
        cooldownUntilEpoch: cooldownUntil,
        proposalState: prop.state,
        proposalUnblocked: true,
      });
    }

    // 校验 challenge_bond
    const bond = fraudProof.challenge_bond;
    if (bond.bond_type === 'l1_antispam_pow') {
      const powOk = verifyChallengePow(
        fraudProof.target_id,
        fraudProof.challenger_pubkey,
        bond.pow_nonce,
        bond.pow_difficulty_bits
      );
      if (!powOk) {
        return finish({
          ok: false,
          vetoed: false,
          verdict: 'INVALID_BOND',
          reason: 'INVALID_ANTISPAM_POW',
          proposalState: prop.state,
          proposalUnblocked: true,
        });
      }
    } else if (bond.bond_type === 'reputation_stake' && opts.ledger) {
      const challengerNode = opts.ledger.nodes.get(fraudProof.challenger_pubkey);
      const rep = challengerNode?.rep ?? 0;
      const minRequired = Math.max(0.5, rep * this.challengeBondMinRatio);
      if (rep < bond.bond_amount || bond.bond_amount < minRequired) {
        return finish({
          ok: false,
          vetoed: false,
          verdict: 'INVALID_BOND',
          reason: 'INSUFFICIENT_CHALLENGE_BOND',
          minRequired,
          proposalState: prop.state,
          proposalUnblocked: true,
        });
      }
    }

    // 沙盒客观重放验真
    const bundle = fraudProof.reproduction_bundle;
    const faultObserved = bundle.expected_invariant_hash !== bundle.observed_fault_hash;
    const replayOk =
      typeof opts.replayVerifier === 'function' ? Boolean(opts.replayVerifier(bundle)) : faultObserved;

    if (!faultObserved || !replayOk) {
      // 错判/伪造：提案毫发无损 + 没收 challenge_bond + 冷却惩罚
      const cooldownEpochs = bond.cooldown_epochs_on_invalid ?? this.challengeCooldownEpochs;
      const nextUnlockEpoch = curEpoch + cooldownEpochs;
      this.challengerCooldowns.set(fraudProof.challenger_pubkey, nextUnlockEpoch);
      if (opts.ledger) {
        opts.ledger.setCooldown?.(fraudProof.challenger_pubkey, nextUnlockEpoch);
        if (bond.bond_type === 'reputation_stake') {
          opts.ledger.slashReputation(fraudProof.challenger_pubkey, bond.bond_amount);
        }
      }
      this.invalidChallengeLogs.push({
        proofId: fraudProof.proof_id,
        challenger: fraudProof.challenger_pubkey,
        targetId: fraudProof.target_id,
        bondForfeited: bond.bond_amount,
        cooldownUntilEpoch: nextUnlockEpoch,
      });

      return finish({
        ok: false,
        vetoed: false,
        verdict: 'INVALID',
        reason: 'REPLAY_NOT_REPRODUCED',
        proposalState: prop.state,
        proposalUnblocked: true,
        bondForfeited: bond.bond_amount,
        bondType: bond.bond_type,
        cooldownUntilEpoch: nextUnlockEpoch,
      });
    }

    // 客观复现成功：一票否决 + 罚没攻击者 + 退还保证金并奖励抓虫战功
    prop.fraudProofs.push(fraudProof);
    prop.state = 'VETOED_BY_FRAUD_PROOF';

    const slashed = [];
    const targets = new Set([prop.proposerPubkey, ...fraudProof.slash_targets]);
    for (const pk of targets) {
      if (opts.ledger) {
        opts.ledger.slashReputation(pk, 20.0);
      }
      slashed.push(pk);
    }

    let meritCredited = 0;
    if (opts.ledger) {
      meritCredited = opts.ledger.creditReputation(fraudProof.challenger_pubkey, 2.0, curEpoch);
      opts.ledger.recordFraudProofMerit?.(fraudProof.challenger_pubkey, opts.facets ?? [], 1);
    }

    return finish({
      ok: true,
      vetoed: true,
      verdict: 'VALID',
      state: prop.state,
      slashed,
      bondRefunded: bond.bond_amount,
      meritCredited,
      proofId: fraudProof.proof_id,
    });
  }

  /**
   * 冷静期满且 0 有效欺诈证明后，必须经过 Law 5 人类物理确认锁方能热加载角色插件。
   */
  activateWithHumanLock(proposalId, { epoch, humanConfirmed, humanConfirmationToken = null }) {
    const prop = this.proposals.get(proposalId);
    if (!prop) throw new Error(`提案不存在: ${proposalId}`);

    if (prop.state === 'VETOED_BY_FRAUD_PROOF') {
      return { ok: false, reason: 'VETOED_BY_FRAUD_PROOF' };
    }
    if (prop.state !== 'TIMELOCK_COOLING') {
      return { ok: false, reason: `状态未处于冷静期: ${prop.state}` };
    }
    if (epoch < prop.timelockUnlockEpoch) {
      return {
        ok: false,
        reason: 'TIMELOCK_ACTIVE',
        remainingEpochs: prop.timelockUnlockEpoch - epoch,
      };
    }
    if (!humanConfirmed || !humanConfirmationToken) {
      return { ok: false, reason: 'LAW5_HUMAN_CIRCUIT_BREAKER_REQUIRED' };
    }

    if (!IMMUTABLE_LAWS.human_circuit_breaker || !CORE_PRIMITIVES.timelocked_plugin_lifecycle) {
      return { ok: false, reason: 'KERNEL_INVARIANT_CORRUPTED' };
    }

    prop.humanConfirmed = true;
    prop.state = 'ACTIVATED';
    this.activeRolePlugins.set(prop.roleName, {
      proposalId: prop.proposalId,
      roleName: prop.roleName,
      patchPayload: prop.patchPayload,
      activatedEpoch: epoch,
      privilegeLevel: 'unprivileged_plugin',
    });

    return { ok: true, state: prop.state, roleName: prop.roleName };
  }
}
