/**
 * @fileoverview Hypercore 风格随机字节偏移 BLAKE2b 抽检与 Tit-for-Tat 对称断流机制。
 */

import {
  GENESIS_HASH,
  blake2b256Hex,
  randomHex,
  sha256Hex,
  signObject,
  verifyObject,
  canonicalJson,
} from '../kernel-core/index.js';
import { SchemaRegistry } from '../kernel-core/schema-validator.js';

/**
 * 构建简易二叉树 Merkle 根与审计路径（使用 BLAKE2b-256）。
 */
export function buildMerkleTree(leavesHex) {
  if (leavesHex.length === 0) {
    return { root: blake2b256Hex('empty'), levels: [[blake2b256Hex('empty')]] };
  }
  const levels = [leavesHex.slice()];
  let cur = levels[0];
  while (cur.length > 1) {
    const next = [];
    for (let i = 0; i < cur.length; i += 2) {
      const left = cur[i];
      const right = i + 1 < cur.length ? cur[i + 1] : cur[i];
      next.push(blake2b256Hex(`${left}:${right}`));
    }
    levels.push(next);
    cur = next;
  }
  return { root: cur[0], levels };
}

export function getMerkleAuditPath(levels, index) {
  const path = [];
  let idx = index;
  for (let lvl = 0; lvl < levels.length - 1; lvl++) {
    const nodes = levels[lvl];
    const siblingIdx = idx % 2 === 0 ? idx + 1 : idx - 1;
    const sibling = siblingIdx < nodes.length ? nodes[siblingIdx] : nodes[idx];
    path.push(sibling);
    idx = Math.floor(idx / 2);
  }
  return path;
}

export function verifyMerkleAuditPath(leafHex, index, auditPath, expectedRoot) {
  let cur = leafHex;
  let idx = index;
  for (const sibling of auditPath) {
    cur = idx % 2 === 0 ? blake2b256Hex(`${cur}:${sibling}`) : blake2b256Hex(`${sibling}:${cur}`);
    idx = Math.floor(idx / 2);
  }
  return cur === expectedRoot;
}

export class StorageTitForTatNode {
  /**
   * @param {object} [options]
   */
  constructor(options = {}) {
    this.genesisHash = options.genesisHash ?? GENESIS_HASH;
    this.schemaRegistry = options.schemaRegistry ?? new SchemaRegistry();
    this.hypercoreKey = options.hypercoreKey ?? randomHex(32);
    this.maxConsecutiveFailures = options.maxConsecutiveFailures ?? 2;
    this.minReciprocityRatio = options.minReciprocityRatio ?? 0.4;

    /** @type {Buffer[]} */
    this.blocks = [];
    /** @type {string[]} */
    this.leafHashes = [];
    this.merkle = buildMerkleTree([]);

    /** @type {Map<string, { failures: number, choked: boolean, uploadedBytes: number, downloadedBytes: number }>} */
    this.peerStats = new Map();
    /** @type {Map<string, object>} */
    this.pendingChallenges = new Map();
  }

  appendBlock(data) {
    const buf = Buffer.isBuffer(data) ? data : Buffer.from(String(data), 'utf8');
    const idx = this.blocks.length;
    this.blocks.push(buf);
    this.leafHashes.push(blake2b256Hex(buf));
    this.merkle = buildMerkleTree(this.leafHashes);
    return { blockIndex: idx, merkleRoot: this.merkle.root, byteLength: buf.length };
  }

  getPeerStat(pubkey) {
    if (!this.peerStats.has(pubkey)) {
      this.peerStats.set(pubkey, { failures: 0, choked: false, uploadedBytes: 0, downloadedBytes: 0 });
    }
    return this.peerStats.get(pubkey);
  }

  isChoked(pubkey) {
    return this.getPeerStat(pubkey).choked;
  }

  /**
   * 发起随机字节偏移抽检请求 (CHALLENGE_REQ，v0.3 支持 seeder_tier 与 exchange_channel)。
   */
  issueChallenge({
    challengerKeys,
    seederPubkey,
    seederTier = 'L1',
    exchangeChannel = 'common_learning_pool',
    blockIndex,
    byteOffset,
    byteLength = 64,
    deadlineMs = 2000,
  }) {
    const unsigned = {
      genesis_hash: this.genesisHash,
      frame_type: 'CHALLENGE_REQ',
      challenger_pubkey: challengerKeys.publicKeyHex,
      seeder_pubkey: seederPubkey,
      seeder_tier: seederTier,
      exchange_channel: exchangeChannel,
      hypercore_key: this.hypercoreKey,
      block_index: blockIndex,
      byte_offset: byteOffset,
      byte_length: byteLength,
      nonce_hex: randomHex(16),
      deadline_ms: deadlineMs,
      proof_payload: null,
    };
    const challenge_id = sha256Hex(canonicalJson(unsigned));
    const req = { challenge_id, ...unsigned };
    req.ed25519_sig = signObject(req, challengerKeys.privateKeyPem);
    this.pendingChallenges.set(challenge_id, {
      req,
      issuedAtMs: Date.now(),
      expectedRoot: this.merkle.root,
    });
    return req;
  }

  /**
   * 托管节点响应随机字节偏移挑战 (CHALLENGE_PROOF)。
   */
  answerChallenge(req, seederKeys) {
    const block = this.blocks[req.block_index];
    if (!block) throw new Error(`区块不存在: ${req.block_index}`);
    const end = Math.min(block.length, req.byte_offset + req.byte_length);
    const slice = block.subarray(req.byte_offset, end);
    const sliceHash = blake2b256Hex(Buffer.concat([slice, Buffer.from(req.nonce_hex, 'hex')]));
    const auditPath = getMerkleAuditPath(this.merkle.levels, req.block_index);

    const proof = {
      challenge_id: req.challenge_id,
      genesis_hash: this.genesisHash,
      frame_type: 'CHALLENGE_PROOF',
      challenger_pubkey: req.challenger_pubkey,
      seeder_pubkey: seederKeys.publicKeyHex,
      seeder_tier: req.seeder_tier ?? 'L1',
      exchange_channel: req.exchange_channel ?? 'common_learning_pool',
      hypercore_key: req.hypercore_key,
      block_index: req.block_index,
      byte_offset: req.byte_offset,
      byte_length: req.byte_length,
      nonce_hex: req.nonce_hex,
      deadline_ms: req.deadline_ms,
      proof_payload: {
        slice_blake2b_with_nonce: sliceHash,
        merkle_audit_path: auditPath,
      },
    };
    proof.ed25519_sig = signObject(proof, seederKeys.privateKeyPem);
    return proof;
  }

  /**
   * 校验挑战响应并执行 Tit-for-Tat 断流决策。
   */
  verifyChallengeResponse(proof, { elapsedMs = 10 } = {}) {
    const stat = this.getPeerStat(proof.seeder_pubkey);
    const schemaRes = this.schemaRegistry.validate('storage-challenge', proof);
    if (!schemaRes.valid) {
      stat.failures += 1;
      stat.choked = true;
      return { ok: false, choked: true, reason: 'SCHEMA_INVALID' };
    }
    if (!verifyObject(proof, proof.seeder_pubkey, 'ed25519_sig')) {
      stat.failures += 1;
      stat.choked = true;
      return { ok: false, choked: true, reason: 'INVALID_SIGNATURE' };
    }

    const pending = this.pendingChallenges.get(proof.challenge_id);
    if (!pending) {
      return { ok: false, choked: stat.choked, reason: 'UNKNOWN_CHALLENGE' };
    }

    if (elapsedMs > proof.deadline_ms) {
      stat.failures += 1;
      if (stat.failures >= this.maxConsecutiveFailures) stat.choked = true;
      return { ok: false, choked: stat.choked, reason: 'DEADLINE_EXCEEDED' };
    }

    const block = this.blocks[proof.block_index];
    const slice = block.subarray(proof.byte_offset, Math.min(block.length, proof.byte_offset + proof.byte_length));
    const expectedSliceHash = blake2b256Hex(Buffer.concat([slice, Buffer.from(proof.nonce_hex, 'hex')]));
    const leafHash = this.leafHashes[proof.block_index];
    const merkleOk = verifyMerkleAuditPath(
      leafHash,
      proof.block_index,
      proof.proof_payload.merkle_audit_path,
      pending.expectedRoot
    );

    if (proof.proof_payload.slice_blake2b_with_nonce !== expectedSliceHash || !merkleOk) {
      stat.failures += 1;
      stat.choked = true; // 密码学造假或切片不匹配立即断流
      return { ok: false, choked: true, reason: 'SLICE_OR_MERKLE_MISMATCH' };
    }

    stat.failures = 0;
    stat.uploadedBytes += proof.byte_length;
    this.pendingChallenges.delete(proof.challenge_id);
    return { ok: true, choked: false, reason: 'VERIFIED' };
  }

  /**
   * 评估对称流量 Tit-for-Tat 白嫖断流（只下载不提供字节服务的节点触发断流）。
   */
  recordTransferAndEvaluateTitForTat(peerPubkey, { peerServedBytes = 0, peerRequestedBytes = 0 }) {
    const stat = this.getPeerStat(peerPubkey);
    stat.uploadedBytes += peerServedBytes;
    stat.downloadedBytes += peerRequestedBytes;

    if (stat.downloadedBytes >= 4096) {
      const ratio = stat.uploadedBytes / stat.downloadedBytes;
      if (ratio < this.minReciprocityRatio) {
        stat.choked = true;
      }
    }
    return {
      choked: stat.choked,
      uploadedBytes: stat.uploadedBytes,
      downloadedBytes: stat.downloadedBytes,
    };
  }
}
