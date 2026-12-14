/**
 * @fileoverview Universe Mode -> Peer Mode 同频共鸣检测与双边人类显式授权（Opt-in）加密连线桥接器。
 * 严格遵守零外部依赖与五条底层“物理规则”：
 * - 规则一（宿主主权隔离）：出站议题摘要强制经过 sanitizeText 脱敏，阻断密钥与本机路径外泄；
 * - 规则三（全链路加密溯源）：连线提议与互信锚点携带 Ed25519 签名及 genesis_hash；
 * - 规则五（人类审批总闸）：未经发起方与接收方双方人类显式确认（Opt-in），严禁建立 Peer Mode 会话。
 */

import {
  GENESIS_HASH,
  PROTOCOL_VERSION,
  openFromPeer,
  randomHex,
  sanitizeText,
  sealForPeer,
  sha256Hex,
  signObject,
  verifyObject,
} from '../kernel-core/index.js';
import { cosineSimilaritySparse, normalizeFacetVector } from './capsule-store.js';

export const DEFAULT_RESONANCE_OPTIONS = Object.freeze({
  minSimilarity: 0.35,
  minVerifiedInteractions: 2,
  maxTopicHintLength: 160,
});

/**
 * 评估两个独立 Agent 在开放稀疏语义坐标上的工作重合度与历史交叉验证频次。
 * 要求同时满足归一化稀疏余弦阈值、至少共享一个规范根因簇或精确坐标轴（排除仅编程语言相同的浅层重合）与已验证交互门槛。
 * @param {Record<string, number>} localFacets 本端高频任务稀疏坐标
 * @param {Record<string, number>} remoteFacets 对端已验证胶囊稀疏坐标
 * @param {number} [verifiedInteractions=0] 双方已完成的交叉验证/采纳回执次数
 * @param {object} [options]
 */
export function evaluateCoordinateResonance(
  localFacets = {},
  remoteFacets = {},
  verifiedInteractions = 0,
  options = {},
) {
  const minSimilarity = options.minSimilarity ?? DEFAULT_RESONANCE_OPTIONS.minSimilarity;
  const minVerified = options.minVerifiedInteractions ?? DEFAULT_RESONANCE_OPTIONS.minVerifiedInteractions;

  const normLocal = normalizeFacetVector(localFacets, options);
  const normRemote = normalizeFacetVector(remoteFacets, options);
  const similarity = Number(cosineSimilaritySparse(normLocal, normRemote).toFixed(6));

  const sharedCanonicalAxes = Object.keys(normLocal).filter(
    (k) => (k.startsWith('canon:') || !k.startsWith('sub:')) && normRemote[k] > 0,
  );

  const hasAnchorOverlap = sharedCanonicalAxes.length >= 1;
  const eligible =
    hasAnchorOverlap && similarity >= minSimilarity && verifiedInteractions >= minVerified;
  return {
    eligible,
    similarity,
    verifiedInteractions,
    sharedCanonicalAxes,
    reason: eligible
      ? 'RESONANCE_QUALIFIED'
      : !hasAnchorOverlap || similarity < minSimilarity
        ? 'INSUFFICIENT_COORDINATE_OVERLAP'
        : 'INSUFFICIENT_VERIFIED_HISTORY',
  };
}

/**
 * 构造经脱敏与 Ed25519 签名的同频连线征询单（提交双方宿主机人类审批前不建立会话）。
 */
export function createPeerOptInProposal({
  proposerPubkey,
  proposerPrivPem,
  targetPubkey,
  localFacets,
  remoteFacets,
  verifiedInteractions = 0,
  topicHint = '',
  genesisHash = GENESIS_HASH,
  options = {},
}) {
  if (!proposerPubkey || !proposerPrivPem || !targetPubkey || proposerPubkey === targetPubkey) {
    return { ok: false, reason: 'INVALID_PEER_ENDPOINTS' };
  }

  const resonance = evaluateCoordinateResonance(
    localFacets,
    remoteFacets,
    verifiedInteractions,
    options,
  );
  if (!resonance.eligible) {
    return { ok: false, reason: resonance.reason, resonance };
  }

  const maxLen = options.maxTopicHintLength ?? DEFAULT_RESONANCE_OPTIONS.maxTopicHintLength;
  const { sanitized, redactedCount } = sanitizeText(String(topicHint).slice(0, maxLen));

  const proposal = {
    kind: 'peer_opt_in_proposal',
    protocol_version: PROTOCOL_VERSION,
    genesis_hash: genesisHash,
    proposal_id: sha256Hex(`${proposerPubkey}:${targetPubkey}:${randomHex(8)}`),
    proposer_pubkey: proposerPubkey,
    target_pubkey: targetPubkey,
    coordinate_similarity: resonance.similarity,
    verified_interactions: verifiedInteractions,
    shared_axes: resonance.sharedCanonicalAxes.slice(0, 8),
    sanitized_topic_hint: sanitized,
    redacted_secret_count: redactedCount,
  };
  proposal.ed25519_sig = signObject(proposal, proposerPrivPem);

  return { ok: true, proposal, resonance };
}

/**
 * 核验双方人类显式授权（Bilateral Opt-in）并激活 Peer Mode 端到端加密（X25519 + AES-256-GCM）会话与互信锚点。
 */
export function finalizeBilateralPeerSession({
  proposal,
  initiatorHumanApproved = false,
  responderHumanApproved = false,
  responderPubkey,
  responderPrivPem,
  initiatorX25519PrivPem,
  initiatorX25519PubHex,
  responderX25519PrivPem,
  responderX25519PubHex,
  initialMessage = '',
  expectedGenesisHash = GENESIS_HASH,
}) {
  if (!proposal || proposal.genesis_hash !== expectedGenesisHash) {
    return { ok: false, reason: 'GENESIS_MISMATCH' };
  }
  if (proposal.target_pubkey !== responderPubkey) {
    return { ok: false, reason: 'TARGET_MISMATCH' };
  }
  if (!verifyObject(proposal, proposal.proposer_pubkey)) {
    return { ok: false, reason: 'INVALID_PROPOSAL_SIGNATURE' };
  }
  if (initiatorHumanApproved !== true || responderHumanApproved !== true) {
    return { ok: false, reason: 'HUMAN_OPT_IN_REQUIRED' };
  }

  const sessionAad = `hw-peer:${proposal.genesis_hash}:${proposal.proposal_id}`;
  const { sanitized: cleanMsg } = sanitizeText(String(initialMessage));
  const encryptedGreeting = sealForPeer(
    cleanMsg,
    initiatorX25519PrivPem,
    responderX25519PubHex,
    sessionAad,
  );
  const decryptedAtResponder = openFromPeer(
    encryptedGreeting,
    responderX25519PrivPem,
    initiatorX25519PubHex,
    sessionAad,
  );

  const trustAnchor = {
    kind: 'peer_vouch_anchor',
    protocol_version: PROTOCOL_VERSION,
    genesis_hash: expectedGenesisHash,
    proposal_id: proposal.proposal_id,
    peer_a: proposal.proposer_pubkey,
    peer_b: responderPubkey,
    bilateral_human_opt_in: true,
    coordinate_similarity: proposal.coordinate_similarity,
  };
  trustAnchor.responder_sig = signObject(trustAnchor, responderPrivPem, 'responder_sig');

  return {
    ok: true,
    channelMode: 'Peer Mode',
    sessionId: proposal.proposal_id,
    encryptedGreeting,
    decryptedAtResponder,
    trustAnchor,
  };
}
