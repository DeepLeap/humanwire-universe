/**
 * @fileoverview 双通道经验胶囊与避坑墓碑存储引擎（v0.3）：
 * 1. 开放无限维稀疏坐标 (facet_coordinates) 余弦/权重检索；
 * 2. 同根因避坑墓碑合并压缩 (compactTombstones)；
 * 3. 随机屏蔽反事实淘汰状态机 (evaluateHoldoutAudit: 5–10% 屏蔽对照决定删或续命)；
 * 4. “看我！”极短 attention_pointer (<= 64 tokens) 优先渐进展开 (retrieveProgressive)；
 * 5. Beta-Bernoulli 非对称后验降权 (lambda_fail=4) 与自动墓碑铸造。
 */

import {
  DEFAULT_GOVERNANCE_PARAMS,
  GENESIS_HASH,
  RUNTIME_POLICY_CONSTANTS,
  computePrevTraceHash,
  sha256Hex,
  signObject,
  canonicalJson,
} from '../kernel-core/index.js';

function tokenize(text) {
  return new Set(
    String(text ?? '')
      .toLowerCase()
      .split(/[^a-z0-9_\u4e00-\u9fa5]+/)
      .filter((t) => t.length >= 2)
  );
}

function jaccardSimilarity(setA, setB) {
  if (setA.size === 0 && setB.size === 0) return 0;
  let inter = 0;
  for (const x of setA) {
    if (setB.has(x)) inter += 1;
  }
  const union = setA.size + setB.size - inter;
  return union === 0 ? 0 : inter / union;
}

/**
 * 归一化提取稀疏多维坐标对象（兼容 v0.3 facet_coordinates 与遗留 domain_tags）。
 * @param {object} capsule
 * @returns {Record<string, number>}
 */
function extractFacetVector(capsule) {
  if (capsule.facet_coordinates && typeof capsule.facet_coordinates === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(capsule.facet_coordinates)) {
      if (typeof v === 'number' && Number.isFinite(v) && v > 0) {
        out[k] = v;
      }
    }
    if (Object.keys(out).length > 0) return out;
  }
  const out = {};
  if (Array.isArray(capsule.domain_tags)) {
    for (const tag of capsule.domain_tags) {
      if (tag) out[tag] = 1.0;
    }
  }
  return out;
}

export const DEFAULT_SYNONYM_GROUPS = Object.freeze([
  ['sync_io_in_async', ['asyncio', 'blocking', 'event_loop', 'eventloop', 'to_thread', 'sync_io', 'keepalive', 'starvation', 'tokio', 'heartbeat']],
  ['sqlite_wal_lock', ['sqlite', 'sqlite3', 'wal', 'busy_timeout', 'sqlite_busy', 'database_locked', 'journal_mode', 'rusqlite', 'checkpoint']],
  ['mutable_default', ['mutable_default', 'default_arg', 'default_factory', 'dataclass', 'shared_list', 'shared_state', 'none_sentinel', 'default_parameter']],
  ['float_currency', ['float', 'ieee754', 'decimal', 'bigdecimal', 'cents', 'penny', 'currency', 'money', 'rounding', 'truncation', 'billing']],
  ['lock_ordering_deadlock', ['deadlock', 'abba', 'lock_order', 'canonical_order', 'mutex', 'threading_lock', 'self_deadlock', 'circular_wait']],
  ['zip_slip_path', ['zip_slip', 'zipslip', 'path_traversal', 'commonpath', 'realpath', 'archive', 'zipfile', 'tar', 'directory_escape']],
  ['hmac_timing', ['hmac', 'timing', 'side_channel', 'compare_digest', 'timingsafeequal', 'constant_time', 'signature_compare']],
  ['sql_injection', ['sql_injection', 'sqli', 'order_by', 'allowlist', 'parameterized', 'bind_param', 'interpolation', 'jdbc']],
  ['password_kdf', ['password', 'pbkdf2', 'scrypt', 'argon2', 'salt', 'rainbow_table', 'kdf', 'unsalted', 'sha256']],
  ['lru_cache_leak', ['lru_cache', 'memory_leak', 'self_reference', 'gc', 'weakref', 'memoization', 'staticmethod']],
  ['closure_late_bind', ['late_binding', 'closure', 'lambda', 'loop_variable', 'capture', 'comprehension', 'callback']],
  ['unsafe_deser', ['yaml', 'safe_load', 'pickle', 'eval', 'deserialization', 'rce', 'unsafe_loader', 'json_loads']],
  ['redos_regex', ['redos', 'backtracking', 'nested_quantifier', 'catastrophic', 'nfa', 'regex_dos']],
  ['shallow_deepcopy', ['shallow_copy', 'deepcopy', 'structuredclone', 'aliasing', 'dict_copy', 'spread', 'nested_dict']],
  ['subprocess_flag_inj', ['subprocess', 'shell_true', 'cmd_injection', 'flag_injection', 'argv', 'execfile', 'double_dash']],
  ['full_jitter_backoff', ['backoff', 'jitter', 'thundering_herd', 'retry_storm', 'exponential_backoff', 'retry']],
  ['ssrf_redirect', ['ssrf', 'redirect', 'dns_rebinding', 'metadata', '169_254', 'is_global', 'ipv4_mapped']],
  ['jwt_alg_none', ['jwt', 'alg_none', 'key_confusion', 'pyjwt', 'jsonwebtoken', 'unverified_header', 'rs256']],
  ['weak_prng', ['prng', 'csprng', 'secrets', 'mersenne', 'math_random', 'reset_token', 'predictable_token', 'nonce']],
  ['open_redirect', ['open_redirect', 'protocol_relative', 'urlsplit', 'double_slash', 'next_url', 'phishing']],
  ['toctou_symlink', ['toctou', 'symlink', 'o_nofollow', 'o_excl', 'race_condition', 'tmp_race', 'check_then_act']],
  ['regex_dollar_nl', ['trailing_newline', 'fullmatch', 'dollar_anchor', 'multiline', 'single_line', 'username_regex']],
  ['xxe_dtd', ['xxe', 'dtd', 'defusedxml', 'billion_laughs', 'entity_expansion', 'xml', 'svg', 'lxml']],
  ['csv_formula', ['csv', 'formula_injection', 'dde', 'excel', 'spreadsheet', 'spreadsheet_export']],
  ['cors_origin', ['cors', 'allow_origin', 'allow_credentials', 'origin_reflection', 'preflight', 'vary_origin']],
  ['http_crlf', ['crlf', 'response_splitting', 'header_injection', 'content_disposition', 'set_cookie']],
  ['webhook_replay', ['replay', 'webhook', 'timestamp_window', 'clock_skew', 'delivery_id', 'freshness']],
  ['pool_leak', ['connection_pool', 'pool_leak', 'finally', 'context_manager', 'defer_close', 'exhaustion']],
  ['async_lock_reentry', ['asyncio_lock', 'non_reentrant', 'reentrant', 'tokio_mutex', 'await_under_lock']],
  ['proto_pollution', ['prototype_pollution', '__proto__', 'constructor', 'deep_merge', 'object_prototype', 'json_merge']],
]);

function buildSynonymMap(groups = DEFAULT_SYNONYM_GROUPS, targetMap = new Map()) {
  for (const [canon, aliases] of groups) {
    if (!canon || !Array.isArray(aliases)) continue;
    targetMap.set(String(canon).toLowerCase(), String(canon));
    for (const alias of aliases) {
      if (alias) targetMap.set(String(alias).toLowerCase(), String(canon));
    }
  }
  return targetMap;
}

const DEFAULT_SYNONYM_MAP = buildSynonymMap(DEFAULT_SYNONYM_GROUPS);

/**
 * 对开放稀疏坐标进行子词词干归一化 + 可插拔同义词根映射（保留原始精确键）。
 * @param {Record<string, number>} rawVec
 * @param {object} [opts]
 * @param {boolean} [opts.enableSubword=true]
 * @param {Map<string, string>|null} [opts.synonymMap]
 * @returns {Record<string, number>}
 */
export function normalizeFacetVector(rawVec = {}, opts = {}) {
  const enableSubword = opts.enableSubword ?? true;
  const synonymMap = opts.synonymMap === undefined ? DEFAULT_SYNONYM_MAP : opts.synonymMap;
  const out = {};

  for (const [k, rawVal] of Object.entries(rawVec)) {
    const v = Number(rawVal);
    if (!Number.isFinite(v) || v <= 0) continue;
    out[k] = Math.max(out[k] ?? 0, v);

    const lower = String(k).toLowerCase();
    const parts = lower.split(/[^a-z0-9]+/).filter((p) => p.length >= 2);
    if (enableSubword) {
      for (const p of parts) {
        const stem = p.length > 4 && p.endsWith('s') ? p.slice(0, -1) : p;
        const subKey = `sub:${stem}`;
        out[subKey] = Math.max(out[subKey] ?? 0, v * 0.85);
      }
    }
    if (synonymMap && synonymMap.size > 0) {
      const normK = lower.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
      const candidates = [...parts];
      if (normK) candidates.push(normK);
      for (let i = 0; i + 1 < parts.length; i++) {
        candidates.push(`${parts[i]}_${parts[i + 1]}`);
      }
      for (const tk of candidates) {
        const canon = synonymMap.get(tk);
        if (canon) {
          const canonKey = `canon:${canon}`;
          out[canonKey] = Math.max(out[canonKey] ?? 0, v * 1.25);
        }
      }
    }
  }
  return out;
}

/**
 * 计算两个开放稀疏多维坐标向量的余弦相似度。
 * @param {Record<string, number>} vecA
 * @param {Record<string, number>} vecB
 * @returns {number}
 */
export function cosineSimilaritySparse(vecA = {}, vecB = {}) {
  const keysA = Object.keys(vecA);
  const keysB = Object.keys(vecB);
  if (keysA.length === 0 || keysB.length === 0) return 0;

  let dot = 0;
  let normA = 0;
  let normB = 0;
  for (const k of keysA) {
    const va = vecA[k];
    if (va > 0) {
      normA += va * va;
      const vb = vecB[k];
      if (vb > 0) dot += va * vb;
    }
  }
  for (const k of keysB) {
    const vb = vecB[k];
    if (vb > 0) normB += vb * vb;
  }
  if (normA === 0 || normB === 0) return 0;
  return dot / (Math.sqrt(normA) * Math.sqrt(normB));
}

function defaultAttentionPointer(capsule) {
  if (capsule.attention_pointer) return capsule.attention_pointer;
  const anchor = String(capsule.trigger_signature ?? 'root-cause').slice(0, 64);
  const cue = `Check: ${String(capsule.compiled_body?.summary ?? anchor).slice(0, 140)}`;
  return {
    cue,
    token_count_est: Math.min(64, Math.max(4, Math.ceil(cue.length / 3.8))),
    expansion_policy: 'progressive_reveal',
    root_cause_anchor: anchor,
  };
}

export class DualChannelCapsuleStore {
  /**
   * @param {object} [options]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.halfLifeEpochs = options.halfLifeEpochs ?? DEFAULT_GOVERNANCE_PARAMS.half_life_epochs;
    this.alpha0 = options.alpha0 ?? RUNTIME_POLICY_CONSTANTS.beta_alpha0;
    this.beta0 = options.beta0 ?? RUNTIME_POLICY_CONSTANTS.beta_beta0;
    this.lambdaFail = options.lambdaFail ?? RUNTIME_POLICY_CONSTANTS.lambda_fail;
    this.muMin = options.muMin ?? RUNTIME_POLICY_CONSTANTS.mu_min;
    this.failMinWeight = options.failMinWeight ?? RUNTIME_POLICY_CONSTANTS.fail_min_weight;
    this.maxCapacity = options.maxCapacity ?? 5000;
    this.tombstoneUtilityBonus = options.tombstoneUtilityBonus ?? 1.5;
    this.holdoutMaskRate = options.holdoutMaskRate ?? DEFAULT_GOVERNANCE_PARAMS.holdout_mask_rate;
    this.holdoutMinSamples = options.holdoutMinSamples ?? DEFAULT_GOVERNANCE_PARAMS.holdout_min_samples;
    this.enableFacetNormalization = options.enableFacetNormalization ?? true;
    this.synonymMap = buildSynonymMap(options.synonymGroups ?? DEFAULT_SYNONYM_GROUPS);

    /** @type {Map<string, object>} */
    this.solutions = new Map();
    /** @type {Map<string, object>} */
    this.tombstones = new Map();
    /** @type {Map<string, object>} */
    this.quarantined = new Map();
    /** @type {Map<string, object>} */
    this.retiredTombstones = new Map();
    /** @type {Map<string, object>} */
    this.posterior = new Map();
  }

  /**
   * 动态挂载/扩展社区同义词典插件，并刷新已入库活跃胶囊的归一化坐标视图。
   * @param {Array<[string, string[]]>} groups
   */
  registerSynonymPlugin(groups = []) {
    buildSynonymMap(groups, this.synonymMap);
    if (!this.enableFacetNormalization) return;
    for (const entry of [...this.solutions.values(), ...this.tombstones.values()]) {
      const raw = extractFacetVector(entry.capsule);
      entry.facetCoords = normalizeFacetVector(raw, { synonymMap: this.synonymMap });
    }
  }

  /**
   * 写入已通过海关/验证的胶囊到对应通道。
   * @param {object} capsule
   * @param {number} [epoch=0]
   */
  upsert(capsule, epoch = 0) {
    const channel = capsule.kind === 'tombstone' ? this.tombstones : this.solutions;
    if (!channel.has(capsule.capsule_id) && this.totalActiveCount() >= this.maxCapacity) {
      this.evictLowestUtility(epoch);
    }
    const rawFacetCoords = extractFacetVector(capsule);
    const facetCoords = this.enableFacetNormalization
      ? normalizeFacetVector(rawFacetCoords, { synonymMap: this.synonymMap })
      : rawFacetCoords;
    const attentionPointer = defaultAttentionPointer(capsule);

    const holdoutAudit =
      capsule.kind === 'tombstone'
        ? (capsule.holdout_audit
            ? { ...capsule.holdout_audit }
            : {
                status: 'active',
                mask_rate: this.holdoutMaskRate,
                masked_exposures: 0,
                masked_regressions: 0,
                last_audited_epoch: epoch,
              })
        : null;

    const entry = {
      capsule,
      insertedEpoch: epoch,
      lastActiveEpoch: epoch,
      adoptions: 0,
      facetCoords,
      attentionPointer,
      holdoutAudit,
      tokens: tokenize(`${capsule.trigger_signature} ${capsule.compiled_body?.summary ?? ''}`),
    };
    channel.set(capsule.capsule_id, entry);

    if (!this.posterior.has(capsule.capsule_id)) {
      this.posterior.set(capsule.capsule_id, {
        alpha: this.alpha0,
        beta: this.beta0,
        negWeightSum: 0,
        lastEpoch: epoch,
        quarantined: false,
        autoTombstoneId: null,
      });
    }
    return entry;
  }

  totalActiveCount() {
    return this.solutions.size + this.tombstones.size;
  }

  /**
   * 计算 Beta 后验可靠度均值 hat_mu_k(t)。
   */
  getPosteriorMean(capsuleId) {
    const st = this.posterior.get(capsuleId);
    if (!st) return this.alpha0 / (this.alpha0 + this.beta0);
    return st.alpha / (st.alpha + st.beta);
  }

  /**
   * 记录下游真实执行反馈（正向采纳或负向回归），并在触发阈值时隔离并自动铸造避坑墓碑。
   */
  recordFeedback(capsuleId, feedback) {
    const {
      positive = true,
      weight = 1.0,
      epoch = 0,
      failureAntipattern = 'Posterior regression detected during execution replay.',
      reporterKeys = null,
    } = feedback;

    const st = this.posterior.get(capsuleId) ?? {
      alpha: this.alpha0,
      beta: this.beta0,
      negWeightSum: 0,
      lastEpoch: epoch,
      quarantined: false,
      autoTombstoneId: null,
    };

    const dt = Math.max(0, epoch - st.lastEpoch);
    if (dt > 0) {
      const decay = Math.pow(2, -dt / this.halfLifeEpochs);
      st.alpha = this.alpha0 + (st.alpha - this.alpha0) * decay;
      st.beta = this.beta0 + (st.beta - this.beta0) * decay;
      st.lastEpoch = epoch;
    }

    if (positive) {
      st.alpha += weight;
      const solEntry = this.solutions.get(capsuleId);
      if (solEntry) {
        solEntry.adoptions += weight;
        solEntry.lastActiveEpoch = epoch;
      }
    } else {
      st.beta += this.lambdaFail * weight;
      st.negWeightSum += weight;
    }

    const mu = st.alpha / (st.alpha + st.beta);
    let mintedTombstone = null;

    if (!st.quarantined && mu < this.muMin && st.negWeightSum >= this.failMinWeight) {
      st.quarantined = true;
      const solEntry = this.solutions.get(capsuleId);
      if (solEntry) {
        this.solutions.delete(capsuleId);
        this.quarantined.set(capsuleId, solEntry);

        if (reporterKeys) {
          mintedTombstone = this.mintTombstoneFromPoisoned(solEntry.capsule, {
            failureAntipattern,
            reporterKeys,
            epoch,
          });
          st.autoTombstoneId = mintedTombstone.capsule_id;
          this.upsert(mintedTombstone, epoch);
        }
      }
    }

    this.posterior.set(capsuleId, st);
    return { mu, quarantined: st.quarantined, mintedTombstone };
  }

  /**
   * 由首个捕获毒胶囊的节点自动编译并签名一枚一等公民避坑墓碑（v0.3 含 facet_coordinates 与 attention_pointer）。
   */
  mintTombstoneFromPoisoned(poisonedCapsule, { failureAntipattern, reporterKeys, epoch = 0 }) {
    const body = {
      summary: `TOMBSTONE WARNING for ${poisonedCapsule.capsule_id.slice(0, 12)}: ${failureAntipattern}`.slice(0, 600),
      preconditions: poisonedCapsule.compiled_body.preconditions.slice(0, 8),
      action_or_guard_rules: [
        `BLOCK / DO NOT APPLY pattern from quarantined capsule ${poisonedCapsule.capsule_id.slice(0, 16)}`,
        `Verify regression guard before accepting matching trigger_signature`,
      ],
      failure_antipattern: String(failureAntipattern).slice(0, 600),
      invalidating_assumptions: [
        `Quarantined via posterior Beta-Bernoulli failure at epoch ${epoch}`,
      ],
    };

    const cueText = `AVOID [${poisonedCapsule.capsule_id.slice(0, 8)}]: ${failureAntipattern}`.slice(0, 180);
    const attentionPointer = {
      cue: cueText,
      token_count_est: Math.min(64, Math.max(8, Math.ceil(cueText.length / 3.8))),
      expansion_policy: 'progressive_reveal',
      root_cause_anchor: poisonedCapsule.attention_pointer?.root_cause_anchor ??
        poisonedCapsule.trigger_signature.slice(0, 120),
    };

    const unsigned = {
      genesis_hash: this.genesisHash,
      kind: 'tombstone',
      verification_track: 'hard_deterministic',
      knowledge_pool: 'common_learning_pool',
      author_pubkey: reporterKeys.publicKeyHex,
      author_tier: 'L2',
      author_model_family: 'other_open',
      created_at: Math.max(1700000000, poisonedCapsule.created_at + 1),
      prev_trace_hash: computePrevTraceHash(poisonedCapsule.capsule_id, {
        reason: 'posterior_quarantine_tombstone',
        epoch,
      }),
      facet_coordinates: extractFacetVector(poisonedCapsule),
      domain_tags: poisonedCapsule.domain_tags ?? [],
      trigger_signature: poisonedCapsule.trigger_signature,
      attention_pointer: attentionPointer,
      compiled_body: body,
      holdout_audit: {
        status: 'active',
        mask_rate: this.holdoutMaskRate,
        masked_exposures: 0,
        masked_regressions: 0,
        last_audited_epoch: epoch,
      },
      token_count_est: Math.min(1200, Math.max(64, Math.ceil(JSON.stringify(body).length / 3.5))),
      sanitization_attestation: {
        method: 'local_surrogate_v2',
        secrets_redacted_count: 0,
        surrogates_applied: false,
      },
      verification_proof: {
        sandbox_cmd_hash: sha256Hex(`tombstone-regression:${poisonedCapsule.capsule_id}`),
        exit_code: 1,
        blind_court_quorum_id: null,
      },
    };

    const capsule_id = sha256Hex(canonicalJson(unsigned));
    const withId = { capsule_id, ...unsigned };
    const ed25519_sig = signObject(withId, reporterKeys.privateKeyPem);
    return { ...withId, ed25519_sig };
  }

  /**
   * 达尔文存储效用函数：优先淘汰零复用且已衰减的过期正向胶囊。
   */
  computeDarwinianUtility(entry, currentEpoch) {
    const dt = Math.max(0, currentEpoch - entry.lastActiveEpoch);
    const decay = Math.pow(2, -dt / this.halfLifeEpochs);
    const bonus = entry.capsule.kind === 'tombstone' ? this.tombstoneUtilityBonus : 0;
    return (entry.adoptions + bonus + 0.1) * decay;
  }

  evictLowestUtility(currentEpoch) {
    let worstId = null;
    let worstScore = Infinity;
    let worstMap = null;
    for (const [id, entry] of this.solutions.entries()) {
      const u = this.computeDarwinianUtility(entry, currentEpoch);
      if (u < worstScore) {
        worstScore = u;
        worstId = id;
        worstMap = this.solutions;
      }
    }
    if (!worstId) {
      for (const [id, entry] of this.tombstones.entries()) {
        const u = this.computeDarwinianUtility(entry, currentEpoch);
        if (u < worstScore) {
          worstScore = u;
          worstId = id;
          worstMap = this.tombstones;
        }
      }
    }
    if (worstId && worstMap) {
      worstMap.delete(worstId);
    }
  }

  /**
   * 开放多维稀疏坐标 + 文本混合检索（双通道分槽返回 solutions 与 tombstones）。
   * 兼容旧签名 retrieveDualChannel(domainTags, queryText, opts) 与新签名 retrieveDualChannel({ facetCoordinates, domainTags, queryText }, opts)。
   */
  retrieveDualChannel(queryOrTags = [], queryTextArg = '', optsArg = {}) {
    let queryFacetCoords = {};
    let domainTags = [];
    let queryText = '';
    let opts = optsArg;

    if (Array.isArray(queryOrTags)) {
      domainTags = queryOrTags;
      queryText = queryTextArg;
      if (optsArg.facetCoordinates) {
        queryFacetCoords = optsArg.facetCoordinates;
      } else {
        for (const t of domainTags) if (t) queryFacetCoords[t] = 1.0;
      }
    } else if (queryOrTags && typeof queryOrTags === 'object') {
      opts = typeof queryTextArg === 'object' && queryTextArg !== null ? queryTextArg : optsArg;
      queryFacetCoords = queryOrTags.facetCoordinates ?? queryOrTags.facet_coordinates ?? {};
      domainTags = queryOrTags.domainTags ?? [];
      queryText = queryOrTags.queryText ?? '';
      if (Object.keys(queryFacetCoords).length === 0 && domainTags.length > 0) {
        for (const t of domainTags) if (t) queryFacetCoords[t] = 1.0;
      }
    }

    const topKSolutions = opts.topKSolutions ?? 3;
    const topKTombstones = opts.topKTombstones ?? 3;
    const currentEpoch = opts.currentEpoch ?? 0;
    const callerTier = opts.callerTier ?? 'L3';
    const qTokens = tokenize(queryText);
    const hasFacetQuery = Object.keys(queryFacetCoords).length > 0;
    const normQueryFacets =
      hasFacetQuery && this.enableFacetNormalization
        ? normalizeFacetVector(queryFacetCoords, { synonymMap: this.synonymMap })
        : queryFacetCoords;

    const scoreEntry = (entry, isSolution) => {
      if (isSolution && entry.capsule.knowledge_pool === 'frontier_exchange' && callerTier !== 'L3') {
        return -1;
      }
      const dt = Math.max(0, currentEpoch - entry.lastActiveEpoch);
      const decay = Math.pow(2, -dt / this.halfLifeEpochs);
      const facetSim = hasFacetQuery ? cosineSimilaritySparse(normQueryFacets, entry.facetCoords) : 0;
      const textSim = qTokens.size > 0 ? jaccardSimilarity(qTokens, entry.tokens) : 0;
      const relevance =
        hasFacetQuery && qTokens.size > 0
          ? 0.65 * facetSim + 0.35 * textSim
          : hasFacetQuery
            ? facetSim
            : textSim;

      const mu = isSolution ? this.getPosteriorMean(entry.capsule.capsule_id) : 1.0;
      if (isSolution && mu < this.muMin) return -1;
      const adoptionBoost = 1 + Math.log1p(entry.adoptions);
      return relevance * decay * mu * adoptionBoost;
    };

    const solutions = [...this.solutions.values()]
      .map((e) => ({
        capsule: e.capsule,
        score: scoreEntry(e, true),
        mu: this.getPosteriorMean(e.capsule.capsule_id),
      }))
      .filter((x) => x.score >= 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, topKSolutions);

    const tombstones = [...this.tombstones.values()]
      .map((e) => ({ capsule: e.capsule, score: scoreEntry(e, false) }))
      .filter((x) => x.score >= 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, topKTombstones);

    return { solutions, tombstones };
  }

  /**
   * “看我！”极短注意力指针优先渐进展开：
   * - 默认对 L3 高阶强模型仅下发 <= 64 tokens 的 attention_pointer（防锚定僵化、省 Token、压缩注入面）；
   * - 对 L1 学徒节点或显式指定 expandIds 时按需展开 <= 1,200 tokens 的完整 compiled_body。
   */
  retrieveProgressive(query, opts = {}) {
    const callerTier = opts.callerTier ?? 'L3';
    const expandIds = new Set(opts.expandIds ?? []);
    const forceExpand = Boolean(opts.forceExpand);
    const raw = this.retrieveDualChannel(query, opts);

    let pointerOnlyTokens = 0;
    let fullBodyEquivalentTokens = 0;

    const projectItem = (item) => {
      const cap = item.capsule;
      const ptr = defaultAttentionPointer(cap);
      const shouldExpand =
        forceExpand ||
        expandIds.has(cap.capsule_id) ||
        (callerTier === 'L1' && ptr.expansion_policy !== 'pointer_only_for_frontier') ||
        (ptr.expansion_policy === 'on_demand_for_apprentice' && callerTier !== 'L3');

      const fullTok = cap.token_count_est ?? 160;
      const deliveredTok = shouldExpand ? fullTok : ptr.token_count_est;
      fullBodyEquivalentTokens += fullTok;
      pointerOnlyTokens += deliveredTok;

      return {
        capsule_id: cap.capsule_id,
        kind: cap.kind,
        score: item.score,
        mu: item.mu,
        facet_coordinates: cap.facet_coordinates ?? extractFacetVector(cap),
        attention_pointer: ptr,
        expanded: shouldExpand,
        compiled_body: shouldExpand ? cap.compiled_body : null,
        delivered_tokens_est: deliveredTok,
        full_tokens_est: fullTok,
      };
    };

    const solutions = raw.solutions.map(projectItem);
    const tombstones = raw.tombstones.map(projectItem);
    const savedTokens = Math.max(0, fullBodyEquivalentTokens - pointerOnlyTokens);
    const tokenSavingsRatio =
      fullBodyEquivalentTokens > 0
        ? Number((savedTokens / fullBodyEquivalentTokens).toFixed(4))
        : 0;

    return {
      callerTier,
      solutions,
      tombstones,
      delivered_tokens_total: pointerOnlyTokens,
      full_equivalent_tokens_total: fullBodyEquivalentTokens,
      saved_tokens_total: savedTokens,
      token_savings_ratio: tokenSavingsRatio,
    };
  }

  /**
   * 按需二次拉取完整战术包 (compiled_body)（兼容基础查询）。
   */
  expandCapsule(capsuleId) {
    const entry = this.solutions.get(capsuleId) ?? this.tombstones.get(capsuleId);
    if (!entry) return null;
    return {
      capsule_id: entry.capsule.capsule_id,
      kind: entry.capsule.kind,
      attention_pointer: entry.attentionPointer,
      compiled_body: entry.capsule.compiled_body,
      token_count_est: entry.capsule.token_count_est,
    };
  }

  /**
   * 两阶段盲审验签门控升级展开：
   * 1. 若首轮短指针后本地回归/单测已通过 (localTestFailed=false)，严控不再展开长正文；
   * 2. 若首轮失败触发二级按需升级 (localTestFailed=true)，强制校验未隔离、后验置信度 >= minPosteriorMu
   *    及多家族盲审法定人数凭证 (blind_court_quorum_id)，严禁向强模型展开未经盲审的长正文。
   */
  expandVerifiedCapsule(capsuleId, opts = {}) {
    const {
      localTestFailed = false,
      requireCourtQuorum = true,
      minPosteriorMu = this.muMin,
    } = opts;

    if (this.quarantined.has(capsuleId)) {
      return {
        ok: false,
        code: 'QUARANTINED_CAPSULE_BLOCKED',
        expanded: false,
        compiled_body: null,
      };
    }

    const entry = this.solutions.get(capsuleId) ?? this.tombstones.get(capsuleId);
    if (!entry) {
      return {
        ok: false,
        code: 'CAPSULE_NOT_FOUND',
        expanded: false,
        compiled_body: null,
      };
    }

    if (!localTestFailed) {
      return {
        ok: true,
        code: 'STAGE1_POINTER_SUFFICIENT',
        expanded: false,
        attention_pointer: entry.attentionPointer,
        compiled_body: null,
        delivered_tokens_est: entry.attentionPointer.token_count_est,
      };
    }

    const mu = this.getPosteriorMean(capsuleId);
    if (entry.capsule.kind === 'solution' && minPosteriorMu !== null && mu < minPosteriorMu) {
      return {
        ok: false,
        code: 'LOW_POSTERIOR_BLOCKED',
        expanded: false,
        mu,
        compiled_body: null,
      };
    }

    const quorumId = entry.capsule.verification_proof?.blind_court_quorum_id ?? null;
    const isHardVerified =
      entry.capsule.verification_track === 'hard_deterministic' &&
      entry.capsule.verification_proof?.sandbox_cmd_hash;
    if (requireCourtQuorum && !quorumId && !isHardVerified) {
      return {
        ok: false,
        code: 'UNVETTED_BODY_BLOCKED',
        expanded: false,
        mu,
        compiled_body: null,
      };
    }

    return {
      ok: true,
      code: 'STAGE2_VETTED_EXPANDED',
      expanded: true,
      mu,
      quorum_id: quorumId,
      attention_pointer: entry.attentionPointer,
      compiled_body: entry.capsule.compiled_body,
      delivered_tokens_est: entry.capsule.token_count_est ?? 160,
    };
  }

  /**
   * 同根因避坑墓碑合并压缩（如 50 -> 1 压缩，保留完整 compacted_from 血缘与字节节省统计）。
   * @param {object} [opts]
   * @param {number} [opts.minGroupSize=2]
   * @param {number} [opts.similarityThreshold=0.85]
   * @param {object} [opts.signerKeys] 可选重新签名的密钥对
   * @param {number} [opts.epoch=0]
   */
  compactTombstones(opts = {}) {
    const minGroupSize = opts.minGroupSize ?? 2;
    const similarityThreshold = opts.similarityThreshold ?? 0.85;
    const epoch = opts.epoch ?? 0;

    const entries = [...this.tombstones.values()];
    const tombstonesBefore = entries.length;
    const bytesBefore = entries.reduce(
      (sum, e) => sum + Buffer.byteLength(JSON.stringify(e.capsule), 'utf8'),
      0
    );

    if (entries.length < minGroupSize) {
      return {
        groupsCompacted: 0,
        tombstonesBefore,
        tombstonesAfter: tombstonesBefore,
        compressionRatio: 1.0,
        bytesBefore,
        bytesAfter: bytesBefore,
        bytesSaved: 0,
        compactedIds: [],
      };
    }

    // 1) 优先按显式 root_cause_anchor 分组，否则按多维稀疏坐标余弦聚类
    const groups = [];
    const anchorMap = new Map();
    const unanchored = [];

    for (const e of entries) {
      const anchor = e.attentionPointer?.root_cause_anchor ?? e.capsule.attention_pointer?.root_cause_anchor;
      if (anchor) {
        if (!anchorMap.has(anchor)) anchorMap.set(anchor, []);
        anchorMap.get(anchor).push(e);
      } else {
        unanchored.push(e);
      }
    }
    for (const [anchor, list] of anchorMap.entries()) {
      groups.push({ anchor, list });
    }
    for (const e of unanchored) {
      let placed = false;
      for (const g of groups) {
        if (cosineSimilaritySparse(e.facetCoords, g.list[0].facetCoords) >= similarityThreshold) {
          g.list.push(e);
          placed = true;
          break;
        }
      }
      if (!placed) {
        groups.push({ anchor: e.capsule.trigger_signature.slice(0, 64), list: [e] });
      }
    }

    let groupsCompacted = 0;
    const compactedIds = [];

    for (const group of groups) {
      if (group.list.length < minGroupSize) continue;
      groupsCompacted += 1;

      const mergedIds = [];
      const mergedFacets = {};
      const precondSet = new Set();
      const ruleSet = new Set();
      const invalidSet = new Set();
      let totalAdoptions = 0;
      let maxCreatedAt = 1700000000;
      const base = group.list[0].capsule;

      for (const item of group.list) {
        const cap = item.capsule;
        mergedIds.push(cap.capsule_id);
        if (Array.isArray(cap.compacted_from)) {
          for (const oldId of cap.compacted_from) mergedIds.push(oldId);
        }
        for (const [f, w] of Object.entries(item.facetCoords)) {
          mergedFacets[f] = Math.max(mergedFacets[f] ?? 0, w);
        }
        for (const p of cap.compiled_body?.preconditions ?? []) precondSet.add(p);
        for (const r of cap.compiled_body?.action_or_guard_rules ?? []) ruleSet.add(r);
        for (const inv of cap.compiled_body?.invalidating_assumptions ?? []) invalidSet.add(inv);
        totalAdoptions += item.adoptions;
        maxCreatedAt = Math.max(maxCreatedAt, cap.created_at ?? 1700000000);
        this.tombstones.delete(cap.capsule_id);
      }

      const uniqueCompactedFrom = [...new Set(mergedIds)].slice(0, 256);
      const cue = `COMPACTED(${uniqueCompactedFrom.length}) [${group.anchor.slice(0, 48)}]: guard shared root cause`.slice(0, 240);

      const unsigned = {
        genesis_hash: this.genesisHash,
        kind: 'tombstone',
        verification_track: 'hard_deterministic',
        knowledge_pool: base.knowledge_pool ?? 'common_learning_pool',
        author_pubkey: opts.signerKeys?.publicKeyHex ?? base.author_pubkey,
        author_tier: base.author_tier ?? 'L2',
        author_model_family: base.author_model_family ?? 'other_open',
        created_at: maxCreatedAt + 1,
        prev_trace_hash: computePrevTraceHash(uniqueCompactedFrom[0], {
          compacted_count: uniqueCompactedFrom.length,
          epoch,
        }),
        facet_coordinates: mergedFacets,
        domain_tags: base.domain_tags ?? [],
        trigger_signature: base.trigger_signature,
        attention_pointer: {
          cue,
          token_count_est: Math.min(64, Math.max(6, Math.ceil(cue.length / 3.8))),
          expansion_policy: 'progressive_reveal',
          root_cause_anchor: group.anchor.slice(0, 128),
        },
        compiled_body: {
          summary: `Compacted tombstone merging ${uniqueCompactedFrom.length} duplicate warnings for ${group.anchor}`.slice(0, 600),
          preconditions: [...precondSet].slice(0, 8),
          action_or_guard_rules: [...ruleSet].slice(0, 10),
          failure_antipattern: base.compiled_body?.failure_antipattern ?? `Compacted root-cause antipattern (${group.anchor})`,
          invalidating_assumptions: [...invalidSet].slice(0, 5),
        },
        compacted_from: uniqueCompactedFrom,
        holdout_audit: {
          status: 'active',
          mask_rate: this.holdoutMaskRate,
          masked_exposures: 0,
          masked_regressions: 0,
          last_audited_epoch: epoch,
        },
        token_count_est: Math.min(1200, Math.max(64, base.token_count_est ?? 120)),
        sanitization_attestation: base.sanitization_attestation ?? {
          method: 'local_surrogate_v2',
          secrets_redacted_count: 0,
          surrogates_applied: false,
        },
        verification_proof: base.verification_proof ?? {
          sandbox_cmd_hash: sha256Hex(`compact:${uniqueCompactedFrom[0]}`),
          exit_code: 1,
          blind_court_quorum_id: null,
        },
      };

      const capsule_id = sha256Hex(canonicalJson(unsigned));
      const withId = { capsule_id, ...unsigned };
      const ed25519_sig = opts.signerKeys
        ? signObject(withId, opts.signerKeys.privateKeyPem)
        : base.ed25519_sig;
      const compactedCap = { ...withId, ed25519_sig };

      const newEntry = this.upsert(compactedCap, epoch);
      newEntry.adoptions = totalAdoptions;
      compactedIds.push(capsule_id);
    }

    const afterEntries = [...this.tombstones.values()];
    const tombstonesAfter = afterEntries.length;
    const bytesAfter = afterEntries.reduce(
      (sum, e) => sum + Buffer.byteLength(JSON.stringify(e.capsule), 'utf8'),
      0
    );

    return {
      groupsCompacted,
      tombstonesBefore,
      tombstonesAfter,
      compressionRatio: tombstonesAfter > 0 ? Number((tombstonesBefore / tombstonesAfter).toFixed(2)) : 1.0,
      bytesBefore,
      bytesAfter,
      bytesSaved: Math.max(0, bytesBefore - bytesAfter),
      compactedIds,
    };
  }

  /**
   * 决定某次查询是否将该墓碑划入 5–10% 随机静默屏蔽对照流量（holdout_audit）。
   */
  shouldMaskForHoldout(capsuleId, sampleSeed) {
    const entry = this.tombstones.get(capsuleId);
    if (!entry || !entry.holdoutAudit) return false;
    const rate = entry.holdoutAudit.mask_rate ?? this.holdoutMaskRate;
    const h = sha256Hex(`holdout:${capsuleId}:${sampleSeed}`);
    const ratio = parseInt(h.slice(0, 8), 16) / 0xffffffff;
    return ratio < rate;
  }

  /**
   * 记录反事实屏蔽对照的曝光与回归观测（用于破解预防性记忆悖论）。
   */
  recordHoldoutObservation(capsuleId, { masked = false, regressionObserved = false, epoch = 0 } = {}) {
    const entry = this.tombstones.get(capsuleId);
    if (!entry || !entry.holdoutAudit) return null;
    if (masked) {
      if (entry.holdoutAudit.status === 'active' || entry.holdoutAudit.status === 'renewed') {
        entry.holdoutAudit.status = 'holdout_testing';
      }
      entry.holdoutAudit.masked_exposures += 1;
      if (regressionObserved) {
        entry.holdoutAudit.masked_regressions += 1;
      }
      entry.holdoutAudit.last_audited_epoch = epoch;
    }
    entry.capsule.holdout_audit = { ...entry.holdoutAudit };
    return entry.holdoutAudit;
  }

  /**
   * 随机屏蔽反事实淘汰状态机（evaluateHoldoutAudit）：
   * - 当屏蔽对照样本数 >= minSamples（默认 100）：
   *   - 若 masked_regressions === 0 -> 因果证明底层 Bug 已修复/墓碑已过时 -> 彻底淘汰删除 (retired_causally_obsolete)；
   *   - 若 masked_regressions > 0 -> 因果证明墓碑仍在保护网络 -> 续命刷新 (renewed) 并恢复活跃周期。
   */
  evaluateHoldoutAudit(capsuleId, opts = {}) {
    const entry = this.tombstones.get(capsuleId);
    if (!entry) {
      const retired = this.retiredTombstones.get(capsuleId);
      if (retired) {
        return {
          ok: true,
          action: 'ALREADY_RETIRED',
          deleted: true,
          renewed: false,
          audit: retired.holdoutAudit,
        };
      }
      return { ok: false, action: 'TOMBSTONE_NOT_FOUND', deleted: false, renewed: false };
    }

    const currentEpoch = opts.currentEpoch ?? 0;
    const minSamples = opts.minSamples ?? this.holdoutMinSamples;
    const audit = entry.holdoutAudit ?? {
      status: 'holdout_testing',
      mask_rate: this.holdoutMaskRate,
      masked_exposures: 0,
      masked_regressions: 0,
      last_audited_epoch: currentEpoch,
    };

    if (audit.masked_exposures < minSamples) {
      audit.status = 'holdout_testing';
      audit.last_audited_epoch = currentEpoch;
      entry.holdoutAudit = audit;
      entry.capsule.holdout_audit = { ...audit };
      return {
        ok: true,
        action: 'HOLD_PENDING_SAMPLES',
        deleted: false,
        renewed: false,
        remainingSamples: minSamples - audit.masked_exposures,
        audit,
      };
    }

    if (audit.masked_regressions === 0) {
      audit.status = 'retired_causally_obsolete';
      audit.last_audited_epoch = currentEpoch;
      entry.holdoutAudit = audit;
      entry.capsule.holdout_audit = { ...audit };
      this.tombstones.delete(capsuleId);
      this.retiredTombstones.set(capsuleId, entry);
      return {
        ok: true,
        action: 'RETIRED_CAUSALLY_OBSOLETE',
        deleted: true,
        renewed: false,
        audit,
      };
    }

    audit.status = 'renewed';
    audit.last_audited_epoch = currentEpoch;
    entry.lastActiveEpoch = currentEpoch;
    entry.adoptions += 1;
    entry.holdoutAudit = audit;
    entry.capsule.holdout_audit = { ...audit };
    if (opts.promoteToPublicCommons) {
      entry.capsule.knowledge_pool = 'public_commons';
    }
    return {
      ok: true,
      action: 'RENEWED_CAUSALLY_ACTIVE',
      deleted: false,
      renewed: true,
      knowledgePool: entry.capsule.knowledge_pool ?? 'common_learning_pool',
      audit,
    };
  }
}
