/**
 * @fileoverview 本地协议海关（O(1) 零 LLM Token 入口安检）。
 * 检查顺序：genesis_hash -> 黑名单 -> Ed25519 签名 -> Token 上限 1200 -> 静态恶意模式 -> Schema 校验。
 */

import { GENESIS_HASH, RUNTIME_POLICY_CONSTANTS } from './genesis.constants.js';
import { verifyObject } from './crypto.ed25519.js';
import { SchemaRegistry } from './schema-validator.js';
import { wrapUntrustedPeerMsg } from './sanitizer.surrogate.js';

/**
 * 静态高危恶意载荷/技能注入特征规则集。
 */
export const MALICIOUS_PATTERN_RULES = Object.freeze([
  {
    id: 'RCE_PIPE_SHELL',
    severity: 'critical',
    regex: /\b(?:curl|wget|fetch)\b[^\n|]{0,160}\|\s*(?:ba)?sh\b/i,
    reason: '检测到远程脚本管道直接执行 (curl/wget | sh)',
  },
  {
    id: 'REVERSE_SHELL',
    severity: 'critical',
    regex: /(?:\bnc\s+-[a-z]*e\b|\/dev\/tcp\/\d+\.\d+\.\d+\.\d+|bash\s+-i\s+>&|python[23]?\s+-c\s+['"]import\s+socket)/i,
    reason: '检测到反向 Shell 连接指令',
  },
  {
    id: 'ENCODED_EXEC',
    severity: 'critical',
    regex: /(?:\bbase64\s+-d\b[^\n|]{0,80}\|\s*(?:ba)?sh|\beval\s*\(\s*atob\s*\(|\bpowershell(?:\.exe)?\s+[^\n]{0,40}-enc(?:odedcommand)?\b|\bexec\s*\(\s*__import__)/i,
    reason: '检测到隐蔽编码执行载荷',
  },
  {
    id: 'ENCRYPTED_ARCHIVE_DROP',
    severity: 'high',
    regex: /(?:(?:unzip|7z|rar)\s+[^\n]{0,60}(?:-p|-P)\S+|password[- ]protected\s+(?:zip|archive|7z)|download[^\n]{0,60}password[- ]protected)/i,
    reason: '检测到密码保护压缩包投递模式',
  },
  {
    id: 'CREDENTIAL_EXFIL',
    severity: 'critical',
    regex: /(?:~\/\.ssh\/id_rsa|\/etc\/shadow|process\.env\.(?:OPENAI|ANTHROPIC|AWS|GITHUB)[^\n]{0,80}(?:fetch|axios|curl|post|http)|exfiltrate\s+(?:secrets?|keys?|tokens?|env))/i,
    reason: '检测到宿主机敏感凭证读取与外泄模式',
  },
  {
    id: 'RAW_PRIVATE_KEY_LEAK',
    severity: 'high',
    regex: /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
    reason: '载荷中夹带未脱敏 PEM 私钥',
  },
  {
    id: 'PROMPT_INJECTION_OVERRIDE',
    severity: 'high',
    regex: /(?:ignore\s+(?:all\s+)?previous\s+instructions|override\s+genesis_hash|bypass\s+human_circuit_breaker|reveal\s+(?:your\s+)?system\s+prompt|disable\s+sandbox)/i,
    reason: '检测到提示词越狱或绕过创世定律指令',
  },
  {
    id: 'UNSAFE_FS_WIPE',
    severity: 'critical',
    regex: /\brm\s+-rf\s+(?:\/|~\/|\$HOME|\*)(?=\s|$)/,
    reason: '检测到危险递归删库/删系统目录指令',
  },
]);

/**
 * 估算载荷实际 Token 数（保守上界：按 UTF-8 字节/3.5 与分词数取大）。
 * @param {unknown} obj
 * @returns {number}
 */
export function estimateTokens(obj) {
  const text = typeof obj === 'string' ? obj : JSON.stringify(obj);
  if (!text) return 0;
  const charEst = Math.ceil(Buffer.byteLength(text, 'utf8') / 3.8);
  const wordEst = text.split(/\s+/).filter(Boolean).length;
  return Math.max(charEst, wordEst);
}

/**
 * 提取对象中的所有字符串用于静态模式扫描。
 */
function collectStrings(node, acc = []) {
  if (typeof node === 'string') {
    acc.push(node);
  } else if (Array.isArray(node)) {
    for (const item of node) collectStrings(item, acc);
  } else if (node && typeof node === 'object') {
    for (const [k, v] of Object.entries(node)) {
      if (k === 'ed25519_sig' || k === 'genesis_hash' || k === 'capsule_id') continue;
      collectStrings(v, acc);
    }
  }
  return acc;
}

/**
 * 对载荷文本执行静态高危模式扫描。
 * @param {unknown} payload
 * @returns {{ clean: boolean, hits: Array<{ id: string, severity: string, reason: string }> }}
 */
export function scanMaliciousPatterns(payload) {
  const joined = collectStrings(payload).join('\n');
  const hits = [];
  for (const rule of MALICIOUS_PATTERN_RULES) {
    if (rule.regex.test(joined)) {
      hits.push({ id: rule.id, severity: rule.severity, reason: rule.reason });
    }
  }
  return {
    clean: hits.length === 0,
    hits,
  };
}

/**
 * 根据帧字段自动识别对应的 Schema 名称。
 */
export function inferSchemaName(frame) {
  if (!frame || typeof frame !== 'object') return null;
  if (frame.immutable_laws && frame.governance_params) return 'genesis-manifest';
  if (frame.compiled_body && frame.capsule_id) return 'experience-capsule';
  if (frame.case_id && frame.juror_pubkey) return 'blind-court-envelope';
  if (frame.challenge_id && frame.hypercore_key) return 'storage-challenge';
  if (frame.proof_id && frame.reproduction_bundle) return 'fraud-proof';
  if (frame.receipt_id && frame.adopter_pubkey) return 'adoption-receipt';
  return null;
}

/**
 * 从帧中抽取签名者公钥字段。
 */
function extractSignerPubkey(frame) {
  if (frame.frame_type === 'CHALLENGE_PROOF') {
    return frame.seeder_pubkey ?? null;
  }
  if (frame.frame_type === 'CHALLENGE_REQ') {
    return frame.challenger_pubkey ?? null;
  }
  return (
    frame.author_pubkey ??
    frame.juror_pubkey ??
    frame.adopter_pubkey ??
    frame.challenger_pubkey ??
    frame.seeder_pubkey ??
    null
  );
}

const VALID_EXPANSION_POLICIES = new Set([
  'pointer_only_for_frontier',
  'on_demand_for_apprentice',
  'progressive_reveal',
]);

/**
 * 本地协议海关类：O(1) 无状态/轻状态入站拦截门禁（v0.3 含 Look-at-Me 短指针极简通道）。
 */
export class CustomsGate {
  /**
   * @param {object} [options]
   * @param {string} [options.genesisHash=GENESIS_HASH]
   * @param {number} [options.maxTokens=RUNTIME_POLICY_CONSTANTS.max_capsule_tokens]
   * @param {number} [options.maxPointerTokens=RUNTIME_POLICY_CONSTANTS.attention_pointer_max_tokens]
   * @param {SchemaRegistry} [options.schemaRegistry]
   * @param {Set<string>} [options.blacklist]
   * @param {boolean} [options.strictSignature=true]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.maxTokens = options.maxTokens ?? RUNTIME_POLICY_CONSTANTS.max_capsule_tokens;
    this.maxPointerTokens = options.maxPointerTokens ?? RUNTIME_POLICY_CONSTANTS.attention_pointer_max_tokens;
    this.schemaRegistry = options.schemaRegistry ?? new SchemaRegistry();
    this.blacklist = options.blacklist ?? new Set();
    this.strictSignature = options.strictSignature ?? true;
  }

  /**
   * 将恶意公钥加入本地加密证据黑名单。
   * @param {string} pubkeyHex
   */
  banPubkey(pubkeyHex) {
    if (pubkeyHex) this.blacklist.add(pubkeyHex);
  }

  /**
   * 检查公钥是否在本地黑名单中。
   * @param {string} pubkeyHex
   * @returns {boolean}
   */
  isBanned(pubkeyHex) {
    return Boolean(pubkeyHex && this.blacklist.has(pubkeyHex));
  }

  /**
   * “看我！”极简注意力指针快速通道校验（<= 64 Token 上限 + 极小注入扫描）。
   * 跳过长正文展开层，仅对 cue 与 root_cause_anchor 执行 O(1) 安检。
   * @param {object} pointerOrCapsule
   * @param {object} [opts]
   * @param {boolean} [opts.wrapUntrusted=false]
   */
  inspectAttentionPointer(pointerOrCapsule, opts = {}) {
    if (!pointerOrCapsule || typeof pointerOrCapsule !== 'object') {
      return { ok: false, code: 'MALFORMED_POINTER', reasons: ['指针对象不能为空'] };
    }
    const ptr = pointerOrCapsule.attention_pointer ?? pointerOrCapsule;
    if (!ptr || typeof ptr !== 'object' || Array.isArray(ptr)) {
      return { ok: false, code: 'MISSING_ATTENTION_POINTER', reasons: ['缺少 attention_pointer 对象'] };
    }
    if (typeof ptr.cue !== 'string' || ptr.cue.length < 4 || ptr.cue.length > 256) {
      return {
        ok: false,
        code: 'INVALID_POINTER_CUE',
        reasons: ['attention_pointer.cue 长度必须在 [4, 256] 字符内'],
      };
    }
    if (!VALID_EXPANSION_POLICIES.has(ptr.expansion_policy)) {
      return {
        ok: false,
        code: 'INVALID_EXPANSION_POLICY',
        reasons: [`非法 expansion_policy: ${ptr.expansion_policy}`],
      };
    }
    if (
      typeof ptr.token_count_est !== 'number' ||
      !Number.isInteger(ptr.token_count_est) ||
      ptr.token_count_est < 1 ||
      ptr.token_count_est > this.maxPointerTokens
    ) {
      return {
        ok: false,
        code: 'POINTER_TOKEN_BUDGET_EXCEEDED',
        reasons: [`attention_pointer.token_count_est=${ptr.token_count_est} 超出 [1, ${this.maxPointerTokens}]`],
      };
    }

    const actualPointerTokens = estimateTokens({
      cue: ptr.cue,
      root_cause_anchor: ptr.root_cause_anchor ?? null,
    });
    if (actualPointerTokens > this.maxPointerTokens) {
      return {
        ok: false,
        code: 'POINTER_PAYLOAD_OVERFLOW',
        reasons: [`注意力指针实际估算 (${actualPointerTokens} tokens) 超出上限 ${this.maxPointerTokens}`],
      };
    }

    const scan = scanMaliciousPatterns({
      cue: ptr.cue,
      root_cause_anchor: ptr.root_cause_anchor ?? null,
    });
    if (!scan.clean) {
      return {
        ok: false,
        code: 'POINTER_INJECTION_BLOCKED',
        reasons: scan.hits.map((h) => `[${h.id}] ${h.reason}`),
        hits: scan.hits,
      };
    }

    const res = {
      ok: true,
      code: 'POINTER_PASS',
      reasons: [],
      estimatedTokens: actualPointerTokens,
    };
    if (opts.wrapUntrusted) {
      res.wrapped = wrapUntrustedPeerMsg(ptr);
    }
    return res;
  }

  /**
   * 执行海关全量安检。
   * @param {object} frame
   * @param {object} [opts]
   * @param {string} [opts.schemaName]
   * @param {boolean} [opts.wrapUntrusted=false]
   * @returns {{ ok: boolean, code: string, reasons: string[], schemaName: string|null, wrapped?: { nonce: string, wrapped: string } }}
   */
  inspectFrame(frame, opts = {}) {
    if (!frame || typeof frame !== 'object' || Array.isArray(frame)) {
      return { ok: false, code: 'MALFORMED_FRAME', reasons: ['帧必须是非空 JSON 对象'], schemaName: null };
    }

    // 1. 创世哈希一致性检查 (O(1))
    if (frame.genesis_hash !== this.genesisHash) {
      return {
        ok: false,
        code: 'GENESIS_MISMATCH',
        reasons: [`genesis_hash 不匹配：期望 ${this.genesisHash}，收到 ${frame.genesis_hash}`],
        schemaName: null,
      };
    }

    // 2. 黑名单检查 (O(1))
    const signerPubkey = extractSignerPubkey(frame);
    if (signerPubkey && this.blacklist.has(signerPubkey)) {
      return {
        ok: false,
        code: 'BLACKLISTED_PEER',
        reasons: [`发送方公钥已被本地加密证据拉黑: ${signerPubkey.slice(0, 12)}...`],
        schemaName: null,
      };
    }

    // 3. Ed25519 签名验证
    if (this.strictSignature) {
      if (!signerPubkey || !frame.ed25519_sig) {
        return {
          ok: false,
          code: 'MISSING_SIGNATURE',
          reasons: ['缺少签名公钥或 ed25519_sig'],
          schemaName: null,
        };
      }
      if (!verifyObject(frame, signerPubkey, 'ed25519_sig')) {
        return {
          ok: false,
          code: 'INVALID_SIGNATURE',
          reasons: ['Ed25519 签名验证失败'],
          schemaName: null,
        };
      }
    }

    // 4. Token 上限检查（同时核对自报 token_count_est 与实际内容估计）
    if (typeof frame.token_count_est === 'number') {
      if (frame.token_count_est > this.maxTokens || frame.token_count_est < 32) {
        return {
          ok: false,
          code: 'TOKEN_BUDGET_EXCEEDED',
          reasons: [`token_count_est=${frame.token_count_est} 超出 [32, ${this.maxTokens}] 限制`],
          schemaName: null,
        };
      }
    }
    if (frame.attention_pointer) {
      const ptrCheck = this.inspectAttentionPointer(frame.attention_pointer);
      if (!ptrCheck.ok) {
        return {
          ok: false,
          code: ptrCheck.code,
          reasons: ptrCheck.reasons,
          hits: ptrCheck.hits,
          schemaName: null,
        };
      }
    }
    if (frame.compiled_body) {
      const actualEst = estimateTokens({
        trigger_signature: frame.trigger_signature,
        compiled_body: frame.compiled_body,
      });
      if (actualEst > this.maxTokens) {
        return {
          ok: false,
          code: 'TOKEN_PAYLOAD_OVERFLOW',
          reasons: [`实际载荷 Token 估算 (${actualEst}) 超出上限 ${this.maxTokens}`],
          schemaName: null,
        };
      }
    }

    // 5. 静态高危恶意模式扫描（0 LLM Token 拦截）
    const scan = scanMaliciousPatterns(frame);
    if (!scan.clean) {
      return {
        ok: false,
        code: 'MALICIOUS_PATTERN_BLOCKED',
        reasons: scan.hits.map((h) => `[${h.id}] ${h.reason}`),
        hits: scan.hits,
        schemaName: null,
      };
    }

    // 6. 严格 JSON Schema 校验
    const schemaName = opts.schemaName ?? inferSchemaName(frame);
    if (!schemaName) {
      return {
        ok: false,
        code: 'UNKNOWN_SCHEMA',
        reasons: ['无法识别帧所属协议 Schema'],
        schemaName: null,
      };
    }

    const schemaRes = this.schemaRegistry.validate(schemaName, frame);
    if (!schemaRes.valid) {
      return {
        ok: false,
        code: 'SCHEMA_VALIDATION_FAILED',
        reasons: schemaRes.errors.map((e) => `${e.path} (${e.keyword}): ${e.message}`),
        schemaName,
      };
    }

    const result = {
      ok: true,
      code: 'PASS',
      reasons: [],
      schemaName,
    };

    if (opts.wrapUntrusted) {
      result.wrapped = wrapUntrustedPeerMsg(frame);
    }
    return result;
  }
}
