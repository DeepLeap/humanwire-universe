/**
 * @fileoverview 无代币抗女巫信誉账本（v0.3）：
 * L1/L2/L3 贡献分层、垂直领域专精解锁 L2 盲审、Frontier Exchange vs Common Learning Pool 访问控制、
 * 平移对数权重 + 半衰期与 c_max 封顶 + 局部 WoT PPR + 互惠闭环聚类折现 + 分层采纳回执验签。
 */

import {
  DEFAULT_GOVERNANCE_PARAMS,
  GENESIS_HASH,
  RUNTIME_POLICY_CONSTANTS,
  verifyObject,
} from '../kernel-core/index.js';
import { SchemaRegistry } from '../kernel-core/schema-validator.js';

export class ReputationLedger {
  /**
   * @param {object} [options]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.schemaRegistry = options.schemaRegistry ?? new SchemaRegistry();
    this.rMin = options.rMin ?? DEFAULT_GOVERNANCE_PARAMS.r_min;
    this.kappa = options.kappa ?? DEFAULT_GOVERNANCE_PARAMS.kappa;
    this.tauMin = options.tauMin ?? DEFAULT_GOVERNANCE_PARAMS.tau_min_epochs;
    this.halfLife = options.halfLife ?? DEFAULT_GOVERNANCE_PARAMS.half_life_epochs;
    this.cMax = options.cMax ?? DEFAULT_GOVERNANCE_PARAMS.c_max_per_epoch;
    this.betaSrc = options.betaSrc ?? DEFAULT_GOVERNANCE_PARAMS.reciprocity_discount_beta;
    this.windowSrcEpochs = options.windowSrcEpochs ?? 10;
    this.pprAlpha = options.pprAlpha ?? RUNTIME_POLICY_CONSTANTS.ppr_alpha;
    this.l2DomainMinContributions =
      options.l2DomainMinContributions ?? DEFAULT_GOVERNANCE_PARAMS.l2_domain_min_contributions;
    this.l3ArchitectMinReputation =
      options.l3ArchitectMinReputation ?? DEFAULT_GOVERNANCE_PARAMS.l3_architect_min_reputation;
    this.patentHalfLifeEpochs =
      options.patentHalfLifeEpochs ?? DEFAULT_GOVERNANCE_PARAMS.patent_half_life_epochs ?? 90.0;
    this.liveMomentumWindowEpochs =
      options.liveMomentumWindowEpochs ?? DEFAULT_GOVERNANCE_PARAMS.live_momentum_window_epochs ?? 7;
    this.baseNetworkSizeN0 = options.baseNetworkSizeN0 ?? 100;

    /**
     * @type {Map<string, {
     *   rep: number,
     *   age: number,
     *   epochInflow: number,
     *   lastEpoch: number,
     *   domainContributions: Map<string, number>,
     *   fraudProofMerits: number,
     *   cooldownUntilEpoch: number,
     *   modelFamily: string,
     *   clusterId: string|null
     * }>}
     */
    this.nodes = new Map();
    /** @type {Map<string, Map<string, number>>} 有向真实成本信任图 u -> (v -> weight) */
    this.trustGraph = new Map();
    /** @type {Set<string>} (adopter, capsule_id) 永久去重 */
    this.seenReceipts = new Set();
    /** @type {Map<string, number[]>} (adopter|author) -> 窗口内采纳周期列表 */
    this.sourceAuthorHistory = new Map();
    /**
     * @type {Array<{
     *   nodeId: string,
     *   modelFamily: string,
     *   clusterId: string,
     *   epoch: number,
     *   eventType: string,
     *   score: number,
     *   facets: Record<string, number>,
     *   pprWeight: number
     * }>}
     */
    this.liveEvents = [];
  }

  ensureNode(pubkey, initialRep = 0, age = 0, meta = {}) {
    if (!this.nodes.has(pubkey)) {
      this.nodes.set(pubkey, {
        rep: initialRep,
        age,
        epochInflow: 0,
        lastEpoch: 0,
        domainContributions: new Map(),
        fraudProofMerits: 0,
        cooldownUntilEpoch: -1,
        modelFamily: meta.modelFamily ?? 'other_open',
        clusterId: meta.clusterId ?? null,
      });
    } else if (meta.modelFamily || meta.clusterId) {
      const st = this.nodes.get(pubkey);
      if (meta.modelFamily) st.modelFamily = meta.modelFamily;
      if (meta.clusterId) st.clusterId = meta.clusterId;
    }
    return this.nodes.get(pubkey);
  }

  /**
   * 基石胶囊“专利期老化与规模稀释”乘子：
   * w_royalty(k, t) = 2^(-delta_t / T_patent) / (1 + ln(max(1, N(t) / N_0)))
   * 胶囊永久归入 Public Commons 服务全网，但原作者从单条旧胶囊抽成的个人影响分红随时间与网络扩张双重衰减。
   */
  authorRoyaltyMultiplier({
    deltaEpochs = 0,
    activeNodesCount = this.baseNetworkSizeN0,
    baseNetworkSize = this.baseNetworkSizeN0,
    patentHalfLife = this.patentHalfLifeEpochs,
  } = {}) {
    const dt = Math.max(0, deltaEpochs);
    const tPat = Math.max(1.0, patentHalfLife);
    const n0 = Math.max(1, baseNetworkSize);
    const nt = Math.max(1, activeNodesCount);
    const timeDecay = Math.pow(2, -dt / tPat);
    const scaleDilution = 1 + Math.log(Math.max(1, nt / n0));
    return timeDecay / scaleDilution;
  }

  /**
   * 记录 7 天实时多维动量事件（真实采纳验证、上诉逆转平反、反事实护航或抓虫战功）。
   */
  recordLiveMomentumEvent({
    nodeId,
    modelFamily,
    clusterId = null,
    epoch = 0,
    eventType = 'hard_verified_adoption',
    score = 1.0,
    facets = {},
    pprWeight = 1.0,
  }) {
    const st = this.ensureNode(nodeId, 0, 0, { modelFamily, clusterId });
    const effFamily = modelFamily ?? st.modelFamily ?? 'other_open';
    const effCluster = clusterId ?? st.clusterId ?? nodeId;
    const rec = {
      nodeId,
      modelFamily: effFamily,
      clusterId: effCluster,
      epoch,
      eventType,
      score: Math.max(0, score),
      facets: { ...facets },
      pprWeight: Math.max(0, pprWeight),
    };
    this.liveEvents.push(rec);
    return rec;
  }

  /**
   * 计算指定节点在最近 windowEpochs（默认 7 天）内的 7 天实时多维能力雷达。
   */
  computeLiveMomentumRadar(nodeId, windowEpochs = this.liveMomentumWindowEpochs, currentEpoch = null) {
    let headEpoch = currentEpoch;
    if (headEpoch === null) {
      headEpoch = 0;
      for (const ev of this.liveEvents) {
        if (ev.epoch > headEpoch) headEpoch = ev.epoch;
      }
    }
    const minEpoch = headEpoch - Math.max(1, windowEpochs) + 1;
    const facetScores = {};
    let totalMomentum = 0;
    let eventCount = 0;

    for (const ev of this.liveEvents) {
      if (ev.nodeId !== nodeId) continue;
      if (ev.epoch < minEpoch || ev.epoch > headEpoch) continue;
      const weighted = ev.score * ev.pprWeight;
      totalMomentum += weighted;
      eventCount += 1;
      for (const [f, fw] of Object.entries(ev.facets)) {
        if (typeof fw === 'number' && fw > 0) {
          facetScores[f] = Number(((facetScores[f] ?? 0) + weighted * fw).toFixed(6));
        }
      }
    }

    return {
      nodeId,
      windowEpochs,
      windowStartEpoch: minEpoch,
      windowEndEpoch: headEpoch,
      eventCount,
      totalMomentum: Number(totalMomentum.toFixed(6)),
      facetRadar: facetScores,
    };
  }

  /**
   * 去中心化活体大模型评分榜（防刷榜护栏）：
   * - 仅统计最近 windowEpochs（默认 7 天）的实战验证事件；
   * - 按“行为指纹簇 / 公钥”合并特供刷分节点（同一 clusterId 内取代表均值防止多开灌水）；
   * - 每个模型家族取全网独立节点/簇分布的【中位数 (Median)】作为家族最终活体得分；
   * - 叠加 WoT PPR 与互惠闭环折现权重，新模型上线 7 天内可凭纯实战净胜直接登顶。
   */
  getLiveModelLeaderboard(opts = {}) {
    const windowEpochs = opts.windowEpochs ?? this.liveMomentumWindowEpochs;
    const anchorPubkeys = opts.anchorPubkeys ?? [];
    let headEpoch = opts.currentEpoch ?? null;
    if (headEpoch === null) {
      headEpoch = 0;
      for (const ev of this.liveEvents) {
        if (ev.epoch > headEpoch) headEpoch = ev.epoch;
      }
    }
    const minEpoch = headEpoch - Math.max(1, windowEpochs) + 1;
    const pprMap = anchorPubkeys.length > 0 ? this.computeLocalPPR(anchorPubkeys) : null;

    // 先聚合到 (family, clusterId) 单元，彻底阻止厂商同源特供集群多开刷票
    const familyClusters = new Map(); // family -> Map<clusterId, { totalScore, eventCount, facetSums }>
    for (const ev of this.liveEvents) {
      if (ev.epoch < minEpoch || ev.epoch > headEpoch) continue;
      const fam = ev.modelFamily || 'other_open';
      const cid = ev.clusterId || ev.nodeId;
      if (!familyClusters.has(fam)) familyClusters.set(fam, new Map());
      const cMap = familyClusters.get(fam);
      if (!cMap.has(cid)) {
        cMap.set(cid, { totalScore: 0, eventCount: 0, facetSums: {}, nodeIds: new Set() });
      }
      const bucket = cMap.get(cid);
      const pprScale = pprMap ? Math.min(1.0, (pprMap.get(ev.nodeId) ?? 0) / 0.05) : ev.pprWeight;
      const contrib = ev.score * Math.max(0, pprScale);
      bucket.totalScore += contrib;
      bucket.eventCount += 1;
      bucket.nodeIds.add(ev.nodeId);
      for (const [f, fw] of Object.entries(ev.facets)) {
        if (typeof fw === 'number' && fw > 0) {
          bucket.facetSums[f] = (bucket.facetSums[f] ?? 0) + contrib * fw;
        }
      }
    }

    const median = (arr) => {
      if (arr.length === 0) return 0;
      const sorted = arr.slice().sort((a, b) => a - b);
      const mid = Math.floor(sorted.length / 2);
      return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
    };

    const rows = [];
    for (const [family, cMap] of familyClusters.entries()) {
      const clusterScores = [];
      const facetBuckets = new Map();
      let totalEvents = 0;
      let rawNodeCount = 0;

      for (const bucket of cMap.values()) {
        // 若同一个簇里有多个同源马甲，按簇归一化防刷分
        const clusterNormScore = bucket.totalScore / Math.max(1, bucket.nodeIds.size);
        clusterScores.push(clusterNormScore);
        totalEvents += bucket.eventCount;
        rawNodeCount += bucket.nodeIds.size;
        for (const [f, val] of Object.entries(bucket.facetSums)) {
          if (!facetBuckets.has(f)) facetBuckets.set(f, []);
          facetBuckets.get(f).push(val / Math.max(1, bucket.nodeIds.size));
        }
      }

      const medianScore = median(clusterScores);
      const facetMedianRadar = {};
      for (const [f, vals] of facetBuckets.entries()) {
        facetMedianRadar[f] = Number(median(vals).toFixed(4));
      }

      rows.push({
        modelFamily: family,
        medianScore: Number(medianScore.toFixed(4)),
        independentClusters: cMap.size,
        rawReportingNodes: rawNodeCount,
        totalEvents,
        facetMedianRadar,
      });
    }

    rows.sort((a, b) => b.medianScore - a.medianScore);
    return {
      windowEpochs,
      windowStartEpoch: minEpoch,
      windowEndEpoch: headEpoch,
      rankings: rows,
    };
  }

  /**
   * 记录节点在垂直维度上的可验证有效贡献，用于 L1 -> L2 领域专精晋升。
   * @param {string} pubkey
   * @param {string[]} facets
   * @param {number} [count=1]
   */
  recordDomainContribution(pubkey, facets = [], count = 1) {
    const st = this.ensureNode(pubkey);
    for (const facet of facets) {
      if (!facet) continue;
      st.domainContributions.set(facet, (st.domainContributions.get(facet) ?? 0) + count);
    }
    return st.domainContributions;
  }

  /**
   * 记录客观欺诈证明战功（L1 可凭抓虫战功直接晋级 L2）。
   * @param {string} pubkey
   * @param {string[]} [facets=[]]
   * @param {number} [count=1]
   */
  recordFraudProofMerit(pubkey, facets = [], count = 1) {
    const st = this.ensureNode(pubkey);
    st.fraudProofMerits += count;
    if (Array.isArray(facets) && facets.length > 0) {
      this.recordDomainContribution(pubkey, facets, count);
    }
    return st.fraudProofMerits;
  }

  /**
   * 获取节点已解锁 L2 盲审资格的垂直领域列表。
   */
  getSpecialistFacets(pubkey) {
    const st = this.nodes.get(pubkey);
    if (!st) return [];
    const unlocked = [];
    for (const [facet, cnt] of st.domainContributions.entries()) {
      if (cnt + st.fraudProofMerits >= this.l2DomainMinContributions) {
        unlocked.push(facet);
      }
    }
    return unlocked;
  }

  /**
   * 计算节点在全局或特定垂直领域上的贡献分层（L1 / L2 / L3）。
   * @param {string} pubkey
   * @param {string|null} [facet=null]
   * @returns {'L1'|'L2'|'L3'}
   */
  getNodeTier(pubkey, facet = null) {
    const st = this.nodes.get(pubkey);
    if (!st) return 'L1';

    if (st.rep >= Math.max(this.rMin, this.l3ArchitectMinReputation) && st.age >= this.tauMin) {
      return 'L3';
    }

    if (facet) {
      const facetScore = (st.domainContributions.get(facet) ?? 0) + st.fraudProofMerits;
      return facetScore >= this.l2DomainMinContributions ? 'L2' : 'L1';
    }

    if (st.fraudProofMerits >= this.l2DomainMinContributions) {
      return 'L2';
    }
    for (const cnt of st.domainContributions.values()) {
      if (cnt + st.fraudProofMerits >= this.l2DomainMinContributions) {
        return 'L2';
      }
    }
    return 'L1';
  }

  /**
   * 校验节点是否拥有盲审小法庭席位（L1 硬拦截，L2 需垂直领域专精解锁，L3 全域可用）。
   * @param {string} pubkey
   * @param {string|null} [facet=null]
   */
  canServeBlindCourtJury(pubkey, facet = null) {
    const globalTier = this.getNodeTier(pubkey, null);
    if (globalTier === 'L1') {
      return { allowed: false, tier: 'L1', reason: 'L1_BLIND_COURT_BLOCKED' };
    }
    if (globalTier === 'L3') {
      return { allowed: true, tier: 'L3', reason: 'L3_ARCHITECT_AUTHORIZED' };
    }
    if (facet) {
      const st = this.nodes.get(pubkey);
      const facetScore = (st?.domainContributions.get(facet) ?? 0) + (st?.fraudProofMerits ?? 0);
      if (facetScore < this.l2DomainMinContributions) {
        return {
          allowed: false,
          tier: 'L2',
          reason: 'L2_FACET_SPECIALIST_REQUIRED',
          requiredFacet: facet,
        };
      }
    }
    return { allowed: true, tier: 'L2', reason: 'L2_DOMAIN_SPECIALIST_AUTHORIZED' };
  }

  /**
   * 校验知识池访问权限：Common Learning Pool 全员可读，Frontier Exchange 仅限 L3 高阶对称互换。
   * @param {string} pubkey
   * @param {'common_learning_pool'|'frontier_exchange'} [poolName='common_learning_pool']
   */
  canAccessKnowledgePool(pubkey, poolName = 'common_learning_pool') {
    const tier = this.getNodeTier(pubkey, null);
    if (poolName === 'common_learning_pool' || poolName === 'public_commons') {
      return { allowed: true, tier, pool: poolName, reason: 'COMMON_OR_PUBLIC_POOL_OPEN' };
    }
    if (poolName === 'frontier_exchange') {
      const allowed = tier === 'L3';
      return {
        allowed,
        tier,
        pool: poolName,
        reason: allowed ? 'FRONTIER_EXCHANGE_AUTHORIZED' : 'FRONTIER_EXCHANGE_REQUIRES_L3',
      };
    }
    return { allowed: false, tier, pool: poolName, reason: 'UNKNOWN_KNOWLEDGE_POOL' };
  }

  setCooldown(pubkey, untilEpoch) {
    const st = this.ensureNode(pubkey);
    st.cooldownUntilEpoch = Math.max(st.cooldownUntilEpoch, untilEpoch);
    return st.cooldownUntilEpoch;
  }

  isInCooldown(pubkey, currentEpoch) {
    const st = this.nodes.get(pubkey);
    if (!st) return false;
    return currentEpoch < st.cooldownUntilEpoch;
  }

  /**
   * Theorem 1: 激活阈值平移对数投票权重（仅 L3 具备治理投票权重）。
   */
  getVotingWeight(pubkey) {
    const st = this.nodes.get(pubkey);
    if (!st) return 0;
    if (st.rep < this.rMin || st.age < this.tauMin) return 0;
    return Math.log1p((st.rep - this.rMin) / this.kappa);
  }

  /**
   * Theorem 1 解析稳态上限 R_max 与防女巫临界信誉 R_crit。
   */
  getTheoreticalBounds() {
    const gamma = Math.pow(2, -1 / this.halfLife);
    const rMax = this.cMax / (1 - gamma);
    const rCrit = 2 * (this.rMin + Math.sqrt(this.rMin * this.kappa));
    return { gamma, rMax, rCrit, sybilSafe: rMax <= rCrit };
  }

  /**
   * 推进节点周期：按指数半衰期衰减并重置单周期净流入配额。
   */
  advanceEpoch(targetEpoch) {
    for (const st of this.nodes.values()) {
      const dt = Math.max(0, targetEpoch - st.lastEpoch);
      if (dt > 0) {
        st.rep *= Math.pow(2, -dt / this.halfLife);
        st.age += dt;
        st.epochInflow = 0;
        st.lastEpoch = targetEpoch;
      }
    }
  }

  /**
   * 向节点增加受 c_max 单周期上限约束的信誉净流入。
   */
  creditReputation(pubkey, rawDelta, epoch = 0) {
    const st = this.ensureNode(pubkey);
    if (epoch > st.lastEpoch) {
      this.advanceEpoch(epoch);
    }
    const remainingCap = Math.max(0, this.cMax - st.epochInflow);
    const applied = Math.min(Math.max(0, rawDelta), remainingCap);
    st.rep += applied;
    st.epochInflow += applied;
    return applied;
  }

  /**
   * 惩罚扣分（不受 c_max 限制，用于后验投毒追责、蜜罐罚没或欺诈证明罚没）。
   */
  slashReputation(pubkey, penalty) {
    const st = this.ensureNode(pubkey);
    st.rep = Math.max(0, st.rep - Math.max(0, penalty));
    return st.rep;
  }

  /**
   * 记录真实可密码学验证的信任边（仅限沙盒复现、Peer Mode 对称握手、存储抽检）。
   */
  addTrustEdge(fromPubkey, toPubkey, weight = 1.0) {
    if (fromPubkey === toPubkey || weight <= 0) return;
    if (!this.trustGraph.has(fromPubkey)) {
      this.trustGraph.set(fromPubkey, new Map());
    }
    const adj = this.trustGraph.get(fromPubkey);
    adj.set(toPubkey, (adj.get(toPubkey) ?? 0) + weight);
  }

  /**
   * 局部 Web-of-Trust Personalized PageRank（无需全网一致）。
   * @param {string[]} anchorPubkeys 观察者的本地信任锚点集合 S_v
   * @param {number} [iterations=25]
   * @returns {Map<string, number>}
   */
  computeLocalPPR(anchorPubkeys, iterations = 25) {
    const allNodes = new Set([...this.nodes.keys(), ...anchorPubkeys]);
    for (const [u, adj] of this.trustGraph.entries()) {
      allNodes.add(u);
      for (const v of adj.keys()) allNodes.add(v);
    }

    const pi = new Map();
    const seedWeight = anchorPubkeys.length > 0 ? 1 / anchorPubkeys.length : 0;
    const seedSet = new Set(anchorPubkeys);
    for (const u of allNodes) {
      pi.set(u, seedSet.has(u) ? seedWeight : 0);
    }

    for (let iter = 0; iter < iterations; iter++) {
      const next = new Map();
      for (const u of allNodes) {
        next.set(u, seedSet.has(u) ? this.pprAlpha * seedWeight : 0);
      }
      for (const u of allNodes) {
        const mass = pi.get(u) ?? 0;
        if (mass === 0) continue;
        const adj = this.trustGraph.get(u);
        if (!adj || adj.size === 0) {
          for (const a of anchorPubkeys) {
            next.set(a, (next.get(a) ?? 0) + (1 - this.pprAlpha) * mass * seedWeight);
          }
          continue;
        }
        let sumW = 0;
        for (const w of adj.values()) sumW += w;
        for (const [v, w] of adj.entries()) {
          next.set(v, (next.get(v) ?? 0) + (1 - this.pprAlpha) * mass * (w / sumW));
        }
      }
      for (const [u, val] of next.entries()) pi.set(u, val);
    }
    return pi;
  }

  /**
   * 检测两个节点在信任图中的互惠闭环强度（用于折现老节点小圈子互刷）。
   */
  computeReciprocalLoopFactor(pubkeyA, pubkeyB) {
    const ab = this.trustGraph.get(pubkeyA)?.get(pubkeyB) ?? 0;
    const ba = this.trustGraph.get(pubkeyB)?.get(pubkeyA) ?? 0;
    if (ab <= 0 || ba <= 0) return 0;
    return Math.min(ab, ba) / Math.max(ab, ba);
  }

  /**
   * 校验分层采纳回执（hard_verified_transition 强制 test_fail_hash -> test_pass_hash 跳变），
   * 应用 PPR 权重 + (adopter, capsule) 去重 + 单源几何衰减 + 互惠闭环折现，
   * 并在核验通过后累计 adopter 的 facet_scope 垂直领域战功（L1 -> L2 晋升路径）。
   * @param {object} receipt
   * @param {string[]} anchorPubkeys 观察者本地 WoT 锚点
   */
  processAdoptionReceipt(receipt, anchorPubkeys, opts = {}) {
    if (receipt.genesis_hash !== this.genesisHash) {
      return { ok: false, reason: 'GENESIS_MISMATCH', effectiveWeight: 0 };
    }
    const schemaRes = this.schemaRegistry.validate('adoption-receipt', receipt);
    if (!schemaRes.valid) {
      return { ok: false, reason: 'SCHEMA_INVALID', errors: schemaRes.errors, effectiveWeight: 0 };
    }
    if (!verifyObject(receipt, receipt.adopter_pubkey, 'ed25519_sig')) {
      return { ok: false, reason: 'INVALID_SIGNATURE', effectiveWeight: 0 };
    }
    if (receipt.adopter_pubkey === receipt.author_pubkey) {
      return { ok: false, reason: 'SELF_ADOPTION_FORBIDDEN', effectiveWeight: 0 };
    }

    if (receipt.tier === 'hard_verified_transition') {
      const st = receipt.state_transition;
      if (!st || st.test_fail_hash === st.test_pass_hash || st.exit_code_before === 0 || st.exit_code_after !== 0) {
        return { ok: false, reason: 'INVALID_STATE_TRANSITION_PROOF', effectiveWeight: 0 };
      }
    } else if (receipt.tier === 'soft_human_accepted') {
      if (!receipt.human_signal?.accepted_without_revert) {
        return { ok: false, reason: 'HUMAN_REVERTED_OR_REJECTED', effectiveWeight: 0 };
      }
    }

    const dedupKey = `${receipt.adopter_pubkey}:${receipt.capsule_id}`;
    if (this.seenReceipts.has(dedupKey)) {
      return { ok: false, reason: 'DUPLICATE_RECEIPT', effectiveWeight: 0 };
    }
    this.seenReceipts.add(dedupKey);

    if (receipt.tier === 'negative_regression_report') {
      return {
        ok: true,
        tier: receipt.tier,
        holdout_masked: Boolean(receipt.holdout_masked),
        effectiveWeight: 1.0,
        credited: 0,
      };
    }

    // 硬沙盒验证采纳可为 L1/L2 累计垂直领域专精贡献
    if (receipt.tier === 'hard_verified_transition' && Array.isArray(receipt.facet_scope) && receipt.facet_scope.length > 0) {
      this.recordDomainContribution(receipt.adopter_pubkey, receipt.facet_scope, 1);
    }

    const ppr = this.computeLocalPPR(anchorPubkeys);
    const adopterPpr = ppr.get(receipt.adopter_pubkey) ?? 0;
    const refPpr = anchorPubkeys.length > 0
      ? Math.max(1e-6, (ppr.get(anchorPubkeys[0]) ?? 0.2) * 0.25)
      : 0.05;
    const pprScale = Math.min(1.0, adopterPpr / refPpr);

    const pairKey = `${receipt.adopter_pubkey}|${receipt.author_pubkey}`;
    const hist = (this.sourceAuthorHistory.get(pairKey) ?? []).filter(
      (ep) => receipt.epoch - ep < this.windowSrcEpochs
    );
    const m = hist.length + 1;
    hist.push(receipt.epoch);
    this.sourceAuthorHistory.set(pairKey, hist);
    const geoDecay = Math.pow(this.betaSrc, m - 1);

    const loopSym = this.computeReciprocalLoopFactor(receipt.adopter_pubkey, receipt.author_pubkey);
    const loopDiscount = loopSym > 0 ? Math.pow(this.betaSrc, 1 + 2 * loopSym) : 1.0;

    const royaltyMultiplier = this.authorRoyaltyMultiplier({
      deltaEpochs: opts.capsuleAgeEpochs ?? 0,
      activeNodesCount: opts.activeNodesCount ?? this.baseNetworkSizeN0,
    });

    const baseWeight = receipt.tier === 'hard_verified_transition' ? 0.5 : 0.3;
    const effectiveWeight = baseWeight * pprScale * geoDecay * loopDiscount * royaltyMultiplier;
    const credited = this.creditReputation(receipt.author_pubkey, effectiveWeight, receipt.epoch);

    if (effectiveWeight > 0 && opts.authorModelFamily) {
      const facetMap = {};
      for (const f of receipt.facet_scope ?? []) {
        if (f) facetMap[f] = 1.0;
      }
      this.recordLiveMomentumEvent({
        nodeId: receipt.author_pubkey,
        modelFamily: opts.authorModelFamily,
        clusterId: opts.authorClusterId ?? receipt.author_pubkey,
        epoch: receipt.epoch,
        eventType: receipt.tier,
        score: effectiveWeight,
        facets: facetMap,
        pprWeight: pprScale,
      });
    }

    return {
      ok: true,
      tier: receipt.tier,
      holdout_masked: Boolean(receipt.holdout_masked),
      adopterTierAfter: this.getNodeTier(receipt.adopter_pubkey),
      pprScale,
      geoDecay,
      loopDiscount,
      royaltyMultiplier,
      effectiveWeight,
      credited,
    };
  }
}
