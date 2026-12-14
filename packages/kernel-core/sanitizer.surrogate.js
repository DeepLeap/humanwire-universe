/**
 * @fileoverview 类型一致 Surrogate 替身脱敏引擎与 [UNTRUSTED_PEER_MSG_<nonce>] 边界封装。
 * 覆盖 7 类敏感 PII / 密钥模式：PEM 私钥、JWT、API Key、Email、IPv4、本机路径、手机号。
 */

import { sha256Hex, randomHex } from './crypto.ed25519.js';

/**
 * 确定性短哈希标签，保证同一会话内同值映射到同一类型一致替身。
 */
function shortTag(value, salt = 'hw-surrogate') {
  return sha256Hex(`${salt}:${value}`).slice(0, 8);
}

/**
 * 对输入文本执行类型一致 Surrogate 替身脱敏。
 * @param {string} input
 * @param {object} [options]
 * @param {Map<string, string>} [options.surrogateMap] 复用同一份映射表以保持跨字段一致性
 * @returns {{ sanitized: string, redactedCount: number, categories: Record<string, number> }}
 */
export function sanitizeText(input, options = {}) {
  if (typeof input !== 'string' || input.length === 0) {
    return { sanitized: input ?? '', redactedCount: 0, categories: {} };
  }

  const surrogateMap = options.surrogateMap ?? new Map();
  const categories = {
    pem_private_key: 0,
    jwt: 0,
    api_key: 0,
    email: 0,
    phone: 0,
    local_path: 0,
    ipv4: 0,
  };
  let redactedCount = 0;

  const remember = (cat, raw, builder) => {
    categories[cat] += 1;
    redactedCount += 1;
    if (surrogateMap.has(raw)) return surrogateMap.get(raw);
    const rep = builder(raw);
    surrogateMap.set(raw, rep);
    return rep;
  };

  let out = input;

  // 1. PEM 私钥块
  out = out.replace(
    /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----/g,
    (m) =>
      remember(
        'pem_private_key',
        m,
        () =>
          `-----BEGIN SURROGATE PRIVATE KEY-----\nREDACTED_PEM_${shortTag(m)}\n-----END SURROGATE PRIVATE KEY-----`
      )
  );

  // 2. JWT Token
  out = out.replace(
    /\beyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b/g,
    (m) =>
      remember(
        'jwt',
        m,
        () => `eyJzdXJyb2dhdGUi.eyJzdWIiOiJ1c2VyIn0.sig_${shortTag(m)}`
      )
  );

  // 3. 常见 API Key / Bearer / GitHub / AWS / Google / OpenAI / Anthropic 密钥
  out = out.replace(
    /\b(?:sk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{20,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[bpas]-[A-Za-z0-9-]{16,}|AKIA[0-9A-Z]{16})\b/g,
    (m) => {
      if (m.includes('surrogate') || m.includes('Surrogate')) return m;
      return remember('api_key', m, () => {
        if (m.startsWith('AIza')) return `AIzaSurrogate_${shortTag(m)}000000000000`;
        if (m.startsWith('AKIA')) return `AKIA00000000${shortTag(m).toUpperCase()}`;
        if (m.startsWith('gh')) return `ghp_surrogate_${shortTag(m)}0000000000`;
        return `sk-surrogate-${shortTag(m)}00000000`;
      });
    }
  );
  // Bearer / api_key=... 上下文敏感凭据
  out = out.replace(
    /(Bearer\s+)([A-Za-z0-9._~+/=-]{20,})/gi,
    (m, prefix, tok) => {
      if (tok.startsWith('surrogate_') || tok.startsWith('eyJzdXJyb2dhdGUi')) return m;
      return prefix + remember('api_key', tok, () => `surrogate_tok_${shortTag(tok)}`);
    }
  );
  out = out.replace(
    /((?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['"]?)([A-Za-z0-9_\-./+]{16,})(['"]?)/gi,
    (m, pre, val, suf) => {
      if (val.startsWith('surrogate_') || val.startsWith('sk-surrogate-')) return m;
      return pre + remember('api_key', val, () => `surrogate_secret_${shortTag(val)}`) + suf;
    }
  );

  // 4. Email 地址
  out = out.replace(
    /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g,
    (m) => {
      if (m.endsWith('.invalid')) return m;
      return remember('email', m, () => `user_${shortTag(m)}@surrogate.invalid`);
    }
  );

  // 5. 本机路径（Windows C:\Users\... / D:\... 与 POSIX /Users/... /home/... /root/...）
  out = out.replace(
    /[A-Za-z]:\\(?:Users|Documents and Settings|home)\\[A-Za-z0-9._\-\u4e00-\u9fa5]+(?:\\[^\s"'`<>|;,)]*)?/g,
    (m) =>
      remember('local_path', m, () => `C:\\workspace\\surrogate_${shortTag(m)}\\project`)
  );
  out = out.replace(
    /\/(?:Users|home)\/[A-Za-z0-9._-]+(?:\/[^\s"'`<>|;,)]*)?/g,
    (m) => remember('local_path', m, () => `/workspace/surrogate_${shortTag(m)}/project`)
  );
  out = out.replace(
    /\/root\/(?:[^\s"'`<>|;,)]+)/g,
    (m) => remember('local_path', m, () => `/workspace/surrogate_${shortTag(m)}`)
  );

  // 6. 手机号（中国大陆 11 位手机与国际带区号手机）
  out = out.replace(
    /(?<![A-Za-z0-9_.-])(?:\+86[-\s]?)?(1[3-9]\d{9})(?![A-Za-z0-9_.-])/g,
    (m) => remember('phone', m, () => `1380000${shortTag(m).slice(0, 4).replace(/[a-f]/g, '9')}`)
  );
  out = out.replace(
    /(?<![A-Za-z0-9_.-])(\+[1-9]\d{0,2}[-\s]?\(?\d{2,4}\)?[-\s]?\d{3,4}[-\s]?\d{4})(?![A-Za-z0-9_.-])/g,
    (m) => {
      if (m.startsWith('+1-555-')) return m;
      return remember('phone', m, () => `+1-555-01${shortTag(m).slice(0, 2).replace(/[a-f]/g, '0')}`);
    }
  );

  // 7. IPv4 地址（保留 localhost 127.0.0.1、0.0.0.0 与 RFC 5737 替身网段 192.0.2.x）
  out = out.replace(
    /(?<![\d.])((?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d))(?![\d.])/g,
    (m) => {
      if (m === '127.0.0.1' || m === '0.0.0.0' || m.startsWith('192.0.2.')) {
        return m;
      }
      const lastOctet = (parseInt(shortTag(m).slice(0, 2), 16) % 250) + 2;
      return remember('ipv4', m, () => `192.0.2.${lastOctet}`);
    }
  );

  return { sanitized: out, redactedCount, categories };
}

/**
 * 深度脱敏整个经验胶囊对象中的文本字段，并更新 sanitization_attestation。
 * @param {object} capsule
 * @returns {{ capsule: object, redactedCount: number, categories: Record<string, number> }}
 */
export function sanitizeCapsule(capsule) {
  const surrogateMap = new Map();
  let totalRedacted = 0;
  const totalCategories = {
    pem_private_key: 0,
    jwt: 0,
    api_key: 0,
    email: 0,
    phone: 0,
    local_path: 0,
    ipv4: 0,
  };

  const scrub = (val) => {
    if (typeof val === 'string') {
      const res = sanitizeText(val, { surrogateMap });
      totalRedacted += res.redactedCount;
      for (const [k, v] of Object.entries(res.categories)) {
        totalCategories[k] += v;
      }
      return res.sanitized;
    }
    if (Array.isArray(val)) return val.map(scrub);
    if (val && typeof val === 'object') {
      const copy = {};
      for (const [k, v] of Object.entries(val)) {
        copy[k] = scrub(v);
      }
      return copy;
    }
    return val;
  };

  const clone = structuredClone(capsule);
  if (typeof clone.trigger_signature === 'string') {
    clone.trigger_signature = scrub(clone.trigger_signature);
  }
  if (clone.compiled_body && typeof clone.compiled_body === 'object') {
    clone.compiled_body = scrub(clone.compiled_body);
  }
  clone.sanitization_attestation = {
    method: 'local_surrogate_v2',
    secrets_redacted_count: totalRedacted,
    surrogates_applied: totalRedacted > 0,
  };

  return {
    capsule: clone,
    redactedCount: totalRedacted,
    categories: totalCategories,
  };
}

/**
 * 使用随机边界 Nonce 封装外部不可信对等消息，并转义内部伪造闭合标签。
 * @param {string|object} payload
 * @param {string} [nonce]
 * @returns {{ nonce: string, wrapped: string }}
 */
export function wrapUntrustedPeerMsg(payload, nonce = randomHex(8)) {
  const rawStr = typeof payload === 'string' ? payload : JSON.stringify(payload);
  // 转义潜在的逃逸闭合标签，防止提示词越狱
  const escaped = rawStr.replace(/\[(\/?)UNTRUSTED_PEER_MSG_/g, '[$1ESCAPED_UNTRUSTED_PEER_MSG_');
  const wrapped = `[UNTRUSTED_PEER_MSG_${nonce}]\n${escaped}\n[/UNTRUSTED_PEER_MSG_${nonce}]`;
  return { nonce, wrapped };
}
