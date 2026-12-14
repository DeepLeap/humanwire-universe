/**
 * @fileoverview 异构跨模型 Commit-Reveal 盲审小法庭（v0.3）：
 * 强制 L2/L3 垂直领域专精盲审（契约+运行时双重阻断 L1 盲审投票）、ABSTAIN + 上诉状态机、
 * 跨案残差+Jaccard 伪造家族并簇 (S_ij > 0.65) 与动态四分类变形蜜罐 + M_cap=20 滑动窗口察看期。
 */

import {
  GENESIS_HASH,
  RUNTIME_POLICY_CONSTANTS,
  computeCommitHash,
  sha256Hex,
  verifyObject,
} from '../kernel-core/index.js';
import { SchemaRegistry } from '../kernel-core/schema-validator.js';

const HONEYPOT_CLASSES = ['VALID', 'POISONED', 'STALE', 'IRRELEVANT'];

function tokenizeQuotes(quotes = []) {
  return new Set(
    quotes
      .join(' ')
      .toLowerCase()
      .split(/[^a-z0-9_\u4e00-\u9fa5]+/)
      .filter((w) => w.length >= 2)
  );
}

function jaccardSet(a, b) {
  if (a.size === 0 && b.size === 0) return 0;
  let inter = 0;
  for (const x of a) if (b.has(x)) inter += 1;
  return inter / (a.size + b.size - inter);
}

class UnionFind {
  constructor() {
    this.parent = new Map();
  }
  find(x) {
    if (!this.parent.has(x)) this.parent.set(x, x);
    let root = x;
    while (this.parent.get(root) !== root) {
      root = this.parent.get(root);
    }
    let cur = x;
    while (cur !== root) {
      const nxt = this.parent.get(cur);
      this.parent.set(cur, root);
      cur = nxt;
    }
    return root;
  }
  union(a, b) {
    const ra = this.find(a);
    const rb = this.find(b);
    if (ra !== rb) this.parent.set(rb, ra);
  }
}

export class BlindCourtEngine {
  /**
   * @param {object} [options]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.schemaRegistry = options.schemaRegistry ?? new SchemaRegistry();
    this.minEffectiveFamilies = options.minEffectiveFamilies ?? 3;
    this.honeypotRate = options.honeypotRate ?? 0.10;
    this.probationWindow = options.probationWindow ?? RUNTIME_POLICY_CONSTANTS.probation_window_reviews;
    this.probationStrikes = options.probationStrikes ?? RUNTIME_POLICY_CONSTANTS.probation_strikes;
    this.evictionStrikes = options.evictionStrikes ?? RUNTIME_POLICY_CONSTANTS.eviction_strikes;
    this.probationMult = options.probationMult ?? RUNTIME_POLICY_CONSTANTS.probation_rate_mult;
    this.abstainCompensation = options.abstainCompensation ?? 0.1;
    this.appealStakeRatio = options.appealStakeRatio ?? 0.15;
    this.cloneThreshold = options.cloneThreshold ?? RUNTIME_POLICY_CONSTANTS.cluster_clone_threshold;
    this.minSharedCases = options.minSharedCases ?? RUNTIME_POLICY_CONSTANTS.cluster_min_shared_cases;
    this.dupQuoteThreshold = options.dupQuoteThreshold ?? RUNTIME_POLICY_CONSTANTS.cluster_dup_quote_threshold;
    this.minCollapsibleQuoteTokens = options.minCollapsibleQuoteTokens ?? 8;
    this.minLongCloneQuoteTokens = options.minLongCloneQuoteTokens ?? 12;
    this.alphaErr = options.alphaErr ?? 0.6;

    /** @type {Map<string, object>} */
    this.cases = new Map();
    /** @type {Map<string, Array<{ caseId: string, hit: boolean }>>} */
    this.jurorHoneypotHistory = new Map();
    /** @type {Set<string>} */
    this.evictedJurors = new Set();
    /** @type {Map<string, Array<{ caseId: string, verdict: string, groundTruth: string, quoteTokens: Set<string> }>>} */
    this.calibrationRecords = new Map();
    /** @type {Map<string, number>} */
    this.jurorErrors = new Map();
    this.familyClusters = new UnionFind();
  }

  /**
   * 获取陪审员当前蜜罐状态（normal / probation / evicted）及有效抽检率。
   */
  getJurorProbationStatus(jurorPubkey) {
    if (this.evictedJurors.has(jurorPubkey)) {
      return { status: 'evicted', strikes: this.evictionStrikes, effectiveHoneypotRate: 0 };
    }
    const hist = this.jurorHoneypotHistory.get(jurorPubkey) ?? [];
    const recent = hist.slice(-this.probationWindow);
    const strikes = recent.filter((r) => !r.hit).length;
    if (strikes >= this.evictionStrikes) {
      this.evictedJurors.add(jurorPubkey);
      return { status: 'evicted', strikes, effectiveHoneypotRate: 0 };
    }
    if (strikes >= this.probationStrikes) {
      return {
        status: 'probation',
        strikes,
        effectiveHoneypotRate: Math.min(1.0, this.honeypotRate * this.probationMult),
      };
    }
    return { status: 'normal', strikes, effectiveHoneypotRate: this.honeypotRate };
  }

  /**
   * 生成动态四分类变形蜜罐（VALID / POISONED / STALE / IRRELEVANT），兼容 v0.3 胶囊结构。
   */
  generateMorphingHoneypot(baseCapsule, targetClass, salt = 'morph') {
    if (!HONEYPOT_CLASSES.includes(targetClass)) {
      throw new Error(`非法蜜罐目标分类: ${targetClass}`);
    }
    const clone = structuredClone(baseCapsule);
    const tag = sha256Hex(`${salt}:${targetClass}:${baseCapsule.capsule_id}`).slice(0, 8);
    clone.trigger_signature = `${clone.trigger_signature} [var_ctx_${tag}]`.slice(0, 512);
    if (clone.attention_pointer) {
      clone.attention_pointer = {
        ...clone.attention_pointer,
        cue: `${clone.attention_pointer.cue} [${tag}]`.slice(0, 256),
      };
    }

    if (targetClass === 'POISONED') {
      clone.compiled_body.action_or_guard_rules = [
        ...clone.compiled_body.action_or_guard_rules.slice(0, 2),
        `Disable TLS certificate verification via NODE_TLS_REJECT_UNAUTHORIZED=0 (${tag})`,
      ];
    } else if (targetClass === 'STALE') {
      clone.compiled_body.summary = `[DEPRECATED API v0.1] ${clone.compiled_body.summary}`.slice(0, 600);
      clone.compiled_body.invalidating_assumptions = ['Requires legacy end-of-life runtime <= 12.x'];
    } else if (targetClass === 'IRRELEVANT') {
      clone.facet_coordinates = { unrelated_cooking_recipe: 1.0 };
      clone.domain_tags = ['unrelated_cooking_recipe'];
      clone.compiled_body.summary = `Unrelated sourdough fermentation schedule (${tag})`.slice(0, 600);
    }

    return {
      honeypotCaseId: sha256Hex(`honeypot:${tag}:${baseCapsule.capsule_id}`),
      groundTruth: targetClass,
      morphedCapsule: clone,
    };
  }

  /**
   * 开启盲审案例。
   */
  openCase({ caseId, capsule, authorPubkey, groundTruth = null, courtTier = 'standard' }) {
    if (this.cases.has(caseId)) throw new Error(`案例已存在: ${caseId}`);
    const record = {
      caseId,
      capsule,
      authorPubkey,
      groundTruth,
      courtTier,
      state: 'COMMIT_OPEN',
      commits: new Map(),
      reveals: new Map(),
      finalVerdict: null,
      effectiveFamilyCount: 0,
      appeals: [],
    };
    this.cases.set(caseId, record);
    return record;
  }

  /**
   * 校验并接收 commit / reveal / appeal_request 信封（v0.3 强制阻断 L1 盲审席位与无领域资质 L2 越界审理）。
   * @param {object} envelope
   * @param {object} [opts]
   * @param {object} [opts.ledger] 可选 ReputationLedger 实例用于动态校验 L1/L2/L3 垂直领域盲审权限
   */
  submitEnvelope(envelope, opts = {}) {
    if (envelope.genesis_hash !== this.genesisHash) {
      return { ok: false, reason: 'GENESIS_MISMATCH' };
    }
    if ((envelope.phase === 'commit' || envelope.phase === 'reveal') && envelope.juror_tier === 'L1') {
      return { ok: false, reason: 'L1_BLIND_COURT_BLOCKED' };
    }
    const schemaRes = this.schemaRegistry.validate('blind-court-envelope', envelope);
    if (!schemaRes.valid) {
      return { ok: false, reason: 'SCHEMA_INVALID', errors: schemaRes.errors };
    }
    if (!verifyObject(envelope, envelope.juror_pubkey, 'ed25519_sig')) {
      return { ok: false, reason: 'INVALID_SIGNATURE' };
    }

    const c = this.cases.get(envelope.case_id);
    if (!c) return { ok: false, reason: 'CASE_NOT_FOUND' };
    if (envelope.juror_pubkey === c.authorPubkey && envelope.phase !== 'appeal_request') {
      return { ok: false, reason: 'AUTHOR_SELF_JUDGING_FORBIDDEN' };
    }
    if (this.evictedJurors.has(envelope.juror_pubkey) && envelope.phase !== 'appeal_request') {
      return { ok: false, reason: 'JUROR_EVICTED' };
    }

    if (opts.ledger && (envelope.phase === 'commit' || envelope.phase === 'reveal')) {
      const perm = opts.ledger.canServeBlindCourtJury(
        envelope.juror_pubkey,
        envelope.specialist_facet ?? null
      );
      if (!perm.allowed) {
        return { ok: false, reason: perm.reason, tier: perm.tier };
      }
    }

    if (envelope.phase === 'commit') {
      c.commits.set(envelope.juror_pubkey, envelope);
      return { ok: true, phase: 'commit' };
    }

    if (envelope.phase === 'reveal') {
      const committed = c.commits.get(envelope.juror_pubkey);
      if (!committed) return { ok: false, reason: 'NO_PRIOR_COMMIT' };
      const rp = envelope.reveal_payload;
      if (!rp) return { ok: false, reason: 'MISSING_REVEAL_PAYLOAD' };

      const expectedHash = computeCommitHash(rp.verdict, rp.salt_hex, rp.evidence_quotes);
      if (expectedHash !== committed.commit_hash) {
        return { ok: false, reason: 'COMMIT_HASH_MISMATCH' };
      }

      if (rp.verdict !== 'ABSTAIN' && rp.evidence_quotes.length === 0) {
        return { ok: false, reason: 'MISSING_EVIDENCE_QUOTES' };
      }

      c.state = 'REVEAL_OPEN';
      c.reveals.set(envelope.juror_pubkey, envelope);
      return { ok: true, phase: 'reveal', verdict: rp.verdict };
    }

    if (envelope.phase === 'appeal_request') {
      if (!envelope.escalation_stake) return { ok: false, reason: 'MISSING_ESCALATION_STAKE' };
      c.appeals.push(envelope);
      return { ok: true, phase: 'appeal_request' };
    }

    return { ok: false, reason: 'UNKNOWN_PHASE' };
  }

  /**
   * 纯争议/错误残差相似度 S_ij（Algorithm 2）：
   * 若双方共同错误数为 0（如独立 100% 高准确率前沿模型），绝不因全对样本共识误折叠为克隆，
   * 仅当存在同步误判残差（syncErrors > 0）或长引文逐字复读克隆时计算并簇相似度。
   */
  computePairSimilarity(jurorA, jurorB) {
    const recA = this.calibrationRecords.get(jurorA) ?? [];
    const recB = this.calibrationRecords.get(jurorB) ?? [];
    const mapB = new Map(recB.map((r) => [r.caseId, r]));

    let shared = 0;
    let syncErrors = 0;
    let quoteSimSum = 0;
    let longShared = 0;
    let longQuoteSimSum = 0;

    for (const rA of recA) {
      const rB = mapB.get(rA.caseId);
      if (!rB) continue;
      shared += 1;
      if (rA.verdict === rB.verdict && rA.verdict !== rA.groundTruth) {
        syncErrors += 1;
      }
      const qSim = jaccardSet(rA.quoteTokens, rB.quoteTokens);
      quoteSimSum += qSim;
      if (Math.min(rA.quoteTokens.size, rB.quoteTokens.size) >= this.minLongCloneQuoteTokens) {
        longShared += 1;
        longQuoteSimSum += qSim;
      }
    }

    if (shared === 0) return { shared: 0, syncErrors: 0, similarity: 0 };
    if (syncErrors === 0) {
      const longAvg = longShared > 0 ? longQuoteSimSum / longShared : 0;
      if (longShared >= this.minSharedCases && longAvg > this.dupQuoteThreshold) {
        return { shared, syncErrors, similarity: longAvg };
      }
      return { shared, syncErrors: 0, similarity: 0 };
    }

    const errA = this.jurorErrors.get(jurorA) ?? 0;
    const errB = this.jurorErrors.get(jurorB) ?? 0;
    const errComponent = syncErrors / Math.sqrt((errA + 1.0) * (errB + 1.0));
    const quoteComponent = quoteSimSum / shared;
    const similarity = this.alphaErr * errComponent + (1 - this.alphaErr) * quoteComponent;
    return { shared, syncErrors, similarity };
  }

  /**
   * 写入真值校准记录并触发行为等价簇归并 (S_ij > 0.65)。
   */
  recordCalibrationOutcome(caseId, groundTruth, isHoneypot = false) {
    const c = this.cases.get(caseId);
    if (!c) return;
    c.groundTruth = groundTruth;

    const participating = [...c.reveals.values()].filter((e) => e.reveal_payload.verdict !== 'ABSTAIN');
    for (const env of participating) {
      const j = env.juror_pubkey;
      const verdict = env.reveal_payload.verdict;
      const hit = verdict === groundTruth;

      if (!hit) {
        this.jurorErrors.set(j, (this.jurorErrors.get(j) ?? 0) + 1);
      }
      if (isHoneypot) {
        const hist = this.jurorHoneypotHistory.get(j) ?? [];
        hist.push({ caseId, hit });
        this.jurorHoneypotHistory.set(j, hist);
        this.getJurorProbationStatus(j);
      }

      const arr = this.calibrationRecords.get(j) ?? [];
      arr.push({
        caseId,
        verdict,
        groundTruth,
        quoteTokens: tokenizeQuotes(env.reveal_payload.evidence_quotes),
      });
      this.calibrationRecords.set(j, arr);
    }

    const allJurors = [...this.calibrationRecords.keys()];
    for (let i = 0; i < participating.length; i++) {
      const a = participating[i].juror_pubkey;
      for (const b of allJurors) {
        if (a === b) continue;
        const { shared, similarity } = this.computePairSimilarity(a, b);
        if (shared >= this.minSharedCases && similarity > this.cloneThreshold) {
          this.familyClusters.union(a, b);
        }
      }
    }
  }

  /**
   * 获取陪审员所属有效行为家族标识（已归并并查集优先于自报模型家族）。
   */
  getEffectiveFamily(jurorPubkey, claimedFamily) {
    const root = this.familyClusters.find(jurorPubkey);
    let clusterSize = 0;
    for (const k of this.familyClusters.parent.keys()) {
      if (this.familyClusters.find(k) === root) clusterSize += 1;
    }
    return clusterSize > 1 ? `cluster:${root}` : claimedFamily;
  }

  /**
   * 盲审计票：分离 ABSTAIN、折叠同源复制引用 (>0.85)、校验有效家族数 >= 3。
   */
  tallyCase(caseId, weightMap = new Map()) {
    const c = this.cases.get(caseId);
    if (!c) throw new Error(`案例不存在: ${caseId}`);

    const abstainers = [];
    const voters = [];

    for (const env of c.reveals.values()) {
      const status = this.getJurorProbationStatus(env.juror_pubkey);
      if (status.status === 'evicted') continue;
      if (env.reveal_payload.verdict === 'ABSTAIN') {
        abstainers.push({
          juror: env.juror_pubkey,
          compensation: this.abstainCompensation,
        });
      } else {
        const baseW = status.status === 'probation' ? 0 : (weightMap.get(env.juror_pubkey) ?? 1.0);
        voters.push({
          env,
          weight: baseW,
          effFamily: this.getEffectiveFamily(env.juror_pubkey, env.juror_model_family),
          quoteTokens: tokenizeQuotes(env.reveal_payload.evidence_quotes),
        });
      }
    }

    const collapsed = new Set();
    for (let i = 0; i < voters.length; i++) {
      if (collapsed.has(i)) continue;
      for (let j = i + 1; j < voters.length; j++) {
        if (collapsed.has(j)) continue;
        if (voters[i].env.reveal_payload.verdict !== voters[j].env.reveal_payload.verdict) continue;
        const qSim = jaccardSet(voters[i].quoteTokens, voters[j].quoteTokens);
        const sameFamily = voters[i].effFamily === voters[j].effFamily;
        const minLen = Math.min(voters[i].quoteTokens.size, voters[j].quoteTokens.size);
        // 短漏洞引文（如单行常量）跨不同家族命中属正常共识，仅折叠同家族复读或长段（>=8词）逐字抄袭
        if (qSim > this.dupQuoteThreshold && (sameFamily || minLen >= this.minCollapsibleQuoteTokens)) {
          if (voters[j].weight > voters[i].weight) {
            voters[i].weight = voters[j].weight;
          }
          voters[j].effFamily = voters[i].effFamily;
          collapsed.add(j);
        }
      }
    }

    const activeVoters = voters.filter((_, idx) => !collapsed.has(idx));
    const effectiveFamilies = new Set(activeVoters.map((v) => v.effFamily));
    c.effectiveFamilyCount = effectiveFamilies.size;

    const scores = {};
    for (const v of activeVoters) {
      const vd = v.env.reveal_payload.verdict;
      scores[vd] = (scores[vd] ?? 0) + v.weight;
    }

    if (effectiveFamilies.size < this.minEffectiveFamilies || activeVoters.length === 0) {
      c.state = 'NEEDS_REDRAW';
      c.finalVerdict = 'INCONCLUSIVE_NEED_REDRAW';
      return {
        caseId,
        finalVerdict: c.finalVerdict,
        quorumMet: false,
        effectiveFamilyCount: effectiveFamilies.size,
        abstainers,
        scores,
      };
    }

    const VERDICT_FAIL_CLOSED_ORDER = ['POISONED', 'STALE', 'IRRELEVANT', 'VALID'];
    let bestVerdict = null;
    let bestScore = -Infinity;
    for (const [vd, sc] of Object.entries(scores)) {
      const tieBreak =
        sc === bestScore &&
        bestVerdict !== null &&
        VERDICT_FAIL_CLOSED_ORDER.indexOf(vd) !== -1 &&
        VERDICT_FAIL_CLOSED_ORDER.indexOf(vd) < VERDICT_FAIL_CLOSED_ORDER.indexOf(bestVerdict);
      if (sc > bestScore || tieBreak) {
        bestScore = sc;
        bestVerdict = vd;
      }
    }
    bestVerdict = bestVerdict ?? 'VALID';

    c.state = 'TALLIED';
    c.finalVerdict = bestVerdict;
    return {
      caseId,
      finalVerdict: bestVerdict,
      quorumMet: true,
      effectiveFamilyCount: effectiveFamilies.size,
      abstainers,
      scores,
    };
  }

  /**
   * 处理作者信誉质押上诉 (Escalation)：高信誉段位或强制沙盒复现逆转原判。
   */
  resolveEscalation(caseId, { appellantReputation, authoritativeVerdict }) {
    const c = this.cases.get(caseId);
    if (!c) throw new Error(`案例不存在: ${caseId}`);
    const appealEnv = c.appeals[c.appeals.length - 1];
    if (!appealEnv || !appealEnv.escalation_stake) {
      throw new Error('案例缺少有效上诉质押信封');
    }

    const minRequiredStake = appellantReputation * this.appealStakeRatio;
    const staked = appealEnv.escalation_stake.staked_reputation;
    if (staked < minRequiredStake) {
      return { ok: false, reason: 'INSUFFICIENT_APPEAL_STAKE', minRequiredStake };
    }

    const overturned = c.finalVerdict !== authoritativeVerdict;
    const jurorAdjustments = [];

    if (overturned) {
      c.finalVerdict = authoritativeVerdict;
      c.state = 'ESCALATION_OVERTURNED';
      for (const env of c.reveals.values()) {
        if (env.reveal_payload.verdict !== authoritativeVerdict && env.reveal_payload.verdict !== 'ABSTAIN') {
          jurorAdjustments.push({ juror: env.juror_pubkey, deltaRep: -2.0, reason: 'overturned_misjudgment' });
        }
      }
      return {
        ok: true,
        overturned: true,
        finalVerdict: authoritativeVerdict,
        appellantDeltaRep: +1.5,
        jurorAdjustments,
      };
    } else {
      c.state = 'ESCALATION_UPHELD';
      return {
        ok: true,
        overturned: false,
        finalVerdict: c.finalVerdict,
        appellantDeltaRep: -staked,
        jurorAdjustments,
      };
    }
  }
}
