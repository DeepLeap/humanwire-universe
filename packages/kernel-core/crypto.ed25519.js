/**
 * @fileoverview Ed25519 签名/验签、X25519 + AES-256-GCM 端到端加密、prev_trace_hash 与 BLAKE2b-256/SHA-256。
 * 严格零外部依赖，全部基于 Node.js >=22 内置 node:crypto。
 */

import {
  createCipheriv,
  createDecipheriv,
  createHash,
  createPrivateKey,
  createPublicKey,
  diffieHellman,
  generateKeyPairSync,
  hkdfSync,
  randomBytes,
  sign as cryptoSign,
  verify as cryptoVerify,
} from 'node:crypto';
import { canonicalJson } from './genesis.constants.js';

// Ed25519 & X25519 32 字节裸公钥对应的固定 ASN.1 SPKI DER 前缀（12 字节）
const ED25519_SPKI_PREFIX = Buffer.from('302a300506032b6570032100', 'hex');
const X25519_SPKI_PREFIX = Buffer.from('302a300506032b656e032100', 'hex');

/**
 * 计算 SHA-256（64 位小写十六进制）。
 * @param {string|Buffer|Uint8Array} data
 * @returns {string}
 */
export function sha256Hex(data) {
  return createHash('sha256').update(data).digest('hex');
}

/**
 * 计算 BLAKE2b-256 摘要（使用 Node 内置 blake2b512 取 256-bit 前缀）。
 * @param {string|Buffer|Uint8Array} data
 * @returns {string} 64 位小写十六进制
 */
export function blake2b256Hex(data) {
  return createHash('blake2b512').update(data).digest('hex').slice(0, 64);
}

/**
 * 生成指定字节数的随机小写十六进制串。
 * @param {number} [numBytes=16]
 * @returns {string}
 */
export function randomHex(numBytes = 16) {
  return randomBytes(numBytes).toString('hex');
}

/**
 * 将 64 位十六进制 Ed25519 裸公钥还原为 Node KeyObject。
 * @param {string} publicKeyHex
 */
export function ed25519PublicKeyFromHex(publicKeyHex) {
  if (typeof publicKeyHex !== 'string' || !/^[a-f0-9]{64}$/.test(publicKeyHex)) {
    throw new Error('无效的 Ed25519 公钥十六进制格式');
  }
  const der = Buffer.concat([ED25519_SPKI_PREFIX, Buffer.from(publicKeyHex, 'hex')]);
  return createPublicKey({ key: der, format: 'der', type: 'spki' });
}

/**
 * 将 64 位十六进制 X25519 裸公钥还原为 Node KeyObject。
 * @param {string} publicKeyHex
 */
export function x25519PublicKeyFromHex(publicKeyHex) {
  if (typeof publicKeyHex !== 'string' || !/^[a-f0-9]{64}$/.test(publicKeyHex)) {
    throw new Error('无效的 X25519 公钥十六进制格式');
  }
  const der = Buffer.concat([X25519_SPKI_PREFIX, Buffer.from(publicKeyHex, 'hex')]);
  return createPublicKey({ key: der, format: 'der', type: 'spki' });
}

/**
 * 生成 Ed25519 密钥对（返回 64 位 hex 裸公钥 + PEM 私钥）。
 */
export function generateEd25519Keypair() {
  const { publicKey, privateKey } = generateKeyPairSync('ed25519');
  const spki = publicKey.export({ format: 'der', type: 'spki' });
  const rawPub = spki.subarray(spki.length - 32);
  const privateKeyPem = privateKey.export({ format: 'pem', type: 'pkcs8' });
  return {
    publicKeyHex: rawPub.toString('hex'),
    privateKeyPem,
  };
}

/**
 * 对任意字节/字符串执行 Ed25519 签名，返回 128 位小写 hex。
 * @param {string|Buffer|Uint8Array} message
 * @param {string} privateKeyPem
 * @returns {string}
 */
export function signBytes(message, privateKeyPem) {
  const keyObj = createPrivateKey(privateKeyPem);
  const buf = typeof message === 'string' ? Buffer.from(message, 'utf8') : Buffer.from(message);
  return cryptoSign(null, buf, keyObj).toString('hex');
}

/**
 * 校验 Ed25519 签名。
 * @param {string|Buffer|Uint8Array} message
 * @param {string} sigHex 128 位十六进制签名
 * @param {string} publicKeyHex 64 位十六进制裸公钥
 * @returns {boolean}
 */
export function verifyBytes(message, sigHex, publicKeyHex) {
  if (typeof sigHex !== 'string' || !/^[a-f0-9]{128}$/.test(sigHex)) {
    return false;
  }
  try {
    const pubObj = ed25519PublicKeyFromHex(publicKeyHex);
    const buf = typeof message === 'string' ? Buffer.from(message, 'utf8') : Buffer.from(message);
    return cryptoVerify(null, buf, pubObj, Buffer.from(sigHex, 'hex'));
  } catch {
    return false;
  }
}

/**
 * 对 JSON 对象做规范化签名（自动剔除签名字段本身）。
 * @param {object} obj
 * @param {string} privateKeyPem
 * @param {string} [sigField='ed25519_sig']
 * @returns {string}
 */
export function signObject(obj, privateKeyPem, sigField = 'ed25519_sig') {
  const copy = { ...obj };
  delete copy[sigField];
  return signBytes(canonicalJson(copy), privateKeyPem);
}

/**
 * 验证 JSON 对象上的 Ed25519 签名。
 * @param {object} obj
 * @param {string} publicKeyHex
 * @param {string} [sigField='ed25519_sig']
 * @returns {boolean}
 */
export function verifyObject(obj, publicKeyHex, sigField = 'ed25519_sig') {
  if (!obj || typeof obj !== 'object') return false;
  const sigHex = obj[sigField];
  const copy = { ...obj };
  delete copy[sigField];
  return verifyBytes(canonicalJson(copy), sigHex, publicKeyHex);
}

/**
 * 生成 X25519 密钥对用于对等端加密信封。
 */
export function generateX25519Keypair() {
  const { publicKey, privateKey } = generateKeyPairSync('x25519');
  const spki = publicKey.export({ format: 'der', type: 'spki' });
  const rawPub = spki.subarray(spki.length - 32);
  const privateKeyPem = privateKey.export({ format: 'pem', type: 'pkcs8' });
  return {
    publicKeyHex: rawPub.toString('hex'),
    privateKeyPem,
  };
}

/**
 * 通过 X25519 ECDH + HKDF-SHA256 派生 32 字节 AES-256-GCM 对称密钥。
 * @param {string} myPrivateKeyPem
 * @param {string} peerPublicKeyHex
 * @param {string} [info='humanwire-universe-v0.2']
 * @returns {Buffer}
 */
export function deriveSharedKey(myPrivateKeyPem, peerPublicKeyHex, info = 'humanwire-universe-v0.2') {
  const privObj = createPrivateKey(myPrivateKeyPem);
  const pubObj = x25519PublicKeyFromHex(peerPublicKeyHex);
  const shared = diffieHellman({ privateKey: privObj, publicKey: pubObj });
  return Buffer.from(hkdfSync('sha256', shared, Buffer.alloc(0), Buffer.from(info, 'utf8'), 32));
}

/**
 * 使用 AES-256-GCM 加密明文。
 * @param {string|Buffer} plaintext
 * @param {Buffer} key32
 * @param {string} [aad='']
 * @returns {{ iv_hex: string, ciphertext_hex: string, tag_hex: string }}
 */
export function encryptAes256Gcm(plaintext, key32, aad = '') {
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', key32, iv);
  if (aad) cipher.setAAD(Buffer.from(aad, 'utf8'));
  const encrypted = Buffer.concat([
    cipher.update(typeof plaintext === 'string' ? Buffer.from(plaintext, 'utf8') : plaintext),
    cipher.final(),
  ]);
  const tag = cipher.getAuthTag();
  return {
    iv_hex: iv.toString('hex'),
    ciphertext_hex: encrypted.toString('hex'),
    tag_hex: tag.toString('hex'),
  };
}

/**
 * 使用 AES-256-GCM 解密密文包。
 * @param {{ iv_hex: string, ciphertext_hex: string, tag_hex: string }} bundle
 * @param {Buffer} key32
 * @param {string} [aad='']
 * @returns {string}
 */
export function decryptAes256Gcm(bundle, key32, aad = '') {
  const decipher = createDecipheriv('aes-256-gcm', key32, Buffer.from(bundle.iv_hex, 'hex'));
  if (aad) decipher.setAAD(Buffer.from(aad, 'utf8'));
  decipher.setAuthTag(Buffer.from(bundle.tag_hex, 'hex'));
  const decrypted = Buffer.concat([
    decipher.update(Buffer.from(bundle.ciphertext_hex, 'hex')),
    decipher.final(),
  ]);
  return decrypted.toString('utf8');
}

/**
 * 一步完成 X25519 + AES-256-GCM 端到端封包。
 */
export function sealForPeer(plaintext, senderX25519PrivPem, peerX25519PubHex, aad = '') {
  const key = deriveSharedKey(senderX25519PrivPem, peerX25519PubHex);
  return encryptAes256Gcm(plaintext, key, aad);
}

/**
 * 一步完成 X25519 + AES-256-GCM 端到端解包。
 */
export function openFromPeer(bundle, receiverX25519PrivPem, senderX25519PubHex, aad = '') {
  const key = deriveSharedKey(receiverX25519PrivPem, senderX25519PubHex);
  return decryptAes256Gcm(bundle, key, aad);
}

/**
 * 计算前置血缘哈希 prev_trace_hash。
 * @param {string} prevHash 上一节点或创世哈希
 * @param {unknown} traceEvent 当前轨迹步骤摘要
 * @returns {string}
 */
export function computePrevTraceHash(prevHash, traceEvent) {
  return sha256Hex(canonicalJson({ prev: prevHash, event: traceEvent }));
}

/**
 * 计算盲审小法庭 Commit 阶段哈希：SHA256(canonicalJson({ verdict, salt_hex, evidence_quotes }))。
 * @param {string} verdict
 * @param {string} saltHex
 * @param {string[]} evidenceQuotes
 * @returns {string}
 */
export function computeCommitHash(verdict, saltHex, evidenceQuotes) {
  return sha256Hex(
    canonicalJson({
      verdict,
      salt_hex: saltHex,
      evidence_quotes: evidenceQuotes,
    })
  );
}
