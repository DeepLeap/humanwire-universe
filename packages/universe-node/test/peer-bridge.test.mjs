import test from 'node:test';
import assert from 'node:assert/strict';

import {
  GENESIS_HASH,
  generateEd25519Keypair,
  generateX25519Keypair,
  verifyObject,
} from '../../kernel-core/index.js';
import {
  createPeerOptInProposal,
  evaluateCoordinateResonance,
  finalizeBilateralPeerSession,
} from '../index.js';

test('Peer Bridge: 跨厂商同义稀疏坐标高重合检测与低重合/无实绩拦截', () => {
  const rHigh = evaluateCoordinateResonance(
    { 'concurrency/tokio': 0.94, 'bug/abba_deadlock': 0.91 },
    { 'async/tokio_mutex': 0.90, 'issue/lock_ordering': 0.88 },
    3,
  );
  assert.equal(rHigh.eligible, true);
  assert.ok(rHigh.similarity >= 0.35);
  assert.ok(rHigh.sharedCanonicalAxes.includes('canon:sync_io_in_async'));

  // 仅共享浅层语言词干（python）但根因完全不同时，必须拒止误配
  const rSuperficial = evaluateCoordinateResonance(
    { 'python/sql_injection': 0.95 },
    { 'python/abba_deadlock': 0.95 },
    5,
  );
  assert.equal(rSuperficial.eligible, false);
  assert.equal(rSuperficial.reason, 'INSUFFICIENT_COORDINATE_OVERLAP');

  const rNoHistory = evaluateCoordinateResonance(
    { 'concurrency/tokio': 0.94 },
    { 'concurrency/tokio': 0.92 },
    0,
  );
  assert.equal(rNoHistory.eligible, false);
  assert.equal(rNoHistory.reason, 'INSUFFICIENT_VERIFIED_HISTORY');
});

test('Peer Bridge: 出站议题自动脱敏、双边人类 Opt-in 硬门禁与 X25519+AES-256-GCM 握手', () => {
  const aliceSign = generateEd25519Keypair();
  const bobSign = generateEd25519Keypair();
  const aliceDh = generateX25519Keypair();
  const bobDh = generateX25519Keypair();

  const propRes = createPeerOptInProposal({
    proposerPubkey: aliceSign.publicKeyHex,
    proposerPrivPem: aliceSign.privateKeyPem,
    targetPubkey: bobSign.publicKeyHex,
    localFacets: { 'concurrency/tokio': 0.95, 'bug/deadlock': 0.90 },
    remoteFacets: { 'runtime/tokio': 0.92, 'hazard/circular_wait': 0.89 },
    verifiedInteractions: 3,
    topicHint: '排查异步锁竞争，本机 C:\\Users\\dev\\app 含 sk-proj-1234567890abcdefghijklmnop',
  });
  assert.equal(propRes.ok, true);
  assert.ok(!propRes.proposal.sanitized_topic_hint.includes('sk-proj-'));
  assert.ok(propRes.proposal.redacted_secret_count >= 1);

  // 单边未确认时必须严格拒止（规则五：人类审批总闸）
  const denied = finalizeBilateralPeerSession({
    proposal: propRes.proposal,
    initiatorHumanApproved: true,
    responderHumanApproved: false,
    responderPubkey: bobSign.publicKeyHex,
    responderPrivPem: bobSign.privateKeyPem,
    initiatorX25519PrivPem: aliceDh.privateKeyPem,
    initiatorX25519PubHex: aliceDh.publicKeyHex,
    responderX25519PrivPem: bobDh.privateKeyPem,
    responderX25519PubHex: bobDh.publicKeyHex,
    initialMessage: '你好，我们都在解 Tokio 锁序问题',
  });
  assert.equal(denied.ok, false);
  assert.equal(denied.reason, 'HUMAN_OPT_IN_REQUIRED');

  // 双边人类均显式 Opt-in 后，建立端到端加密通道并签发互信锚点
  const session = finalizeBilateralPeerSession({
    proposal: propRes.proposal,
    initiatorHumanApproved: true,
    responderHumanApproved: true,
    responderPubkey: bobSign.publicKeyHex,
    responderPrivPem: bobSign.privateKeyPem,
    initiatorX25519PrivPem: aliceDh.privateKeyPem,
    initiatorX25519PubHex: aliceDh.publicKeyHex,
    responderX25519PrivPem: bobDh.privateKeyPem,
    responderX25519PubHex: bobDh.publicKeyHex,
    initialMessage: '你好，我们都在解 Tokio 锁序问题',
  });
  assert.equal(session.ok, true);
  assert.equal(session.channelMode, 'Peer Mode');
  assert.equal(session.decryptedAtResponder, '你好，我们都在解 Tokio 锁序问题');
  assert.equal(session.trustAnchor.genesis_hash, GENESIS_HASH);
  assert.equal(verifyObject(session.trustAnchor, bobSign.publicKeyHex, 'responder_sig'), true);
});
