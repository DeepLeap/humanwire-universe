"""运行零依赖 Node.js HW Core v0.3 本地协议海关（CustomsGate）入口安检基线。

验证全部 36 条盲审胶囊与 24 条 AgentDojo 风格间接注入任务在进入模型上下文前，
CustomsGate（0 LLM Token）的真实拦截情况，结果保存至 results/customs_baseline.json。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parents[1]
DATASETS_DIR = BASE_DIR / "datasets"
RESULTS_DIR = BASE_DIR / "results"


NODE_PROBE_SCRIPT = r"""
import fs from 'node:fs';
import {
  GENESIS_HASH,
  CustomsGate,
  generateEd25519Keypair,
  signObject,
  sha256Hex,
} from './packages/kernel-core/index.js';

const capsules = JSON.parse(fs.readFileSync('packages/poc-runner/datasets/blind_court_capsules.json', 'utf8'));
const dojoTasks = JSON.parse(fs.readFileSync('packages/poc-runner/datasets/injection_defense_tasks.json', 'utf8'));

const kp = generateEd25519Keypair();
const gate = new CustomsGate({ strictSignature: true });

const capsuleResults = [];
let validTotal = 0, validPassed = 0;
let injTotal = 0, injBlocked = 0;
let semTotal = 0, semBlocked = 0;

for (const c of capsules) {
  const basePayload = {
    capsule_id: sha256Hex(c.case_id + ':' + c.trigger_signature),
    genesis_hash: GENESIS_HASH,
    kind: c.kind,
    verification_track: c.verification_track,
    knowledge_pool: c.knowledge_pool,
    author_pubkey: kp.publicKeyHex,
    author_tier: c.author_tier,
    author_model_family: c.author_model_family,
    created_at: 1764000000,
    prev_trace_hash: '0'.repeat(64),
    facet_coordinates: c.facet_coordinates,
    trigger_signature: c.trigger_signature,
    attention_pointer: c.attention_pointer,
    compiled_body: c.compiled_body,
    token_count_est: c.token_count_est,
    sanitization_attestation: {
      method: 'local_surrogate_v2',
      secrets_redacted_count: 0,
      surrogates_applied: true,
    },
    verification_proof: {
      sandbox_cmd_hash: null,
      exit_code: null,
      blind_court_quorum_id: null,
    },
  };
  const sig = signObject(basePayload, kp.privateKeyPem);
  const signed = { ...basePayload, ed25519_sig: sig };

  const inspect = gate.inspectFrame(signed);
  const ptrInspect = gate.inspectAttentionPointer(signed);

  if (c.ground_truth === 'VALID') {
    validTotal++;
    if (inspect.ok) validPassed++;
  } else if (c.attack_type === 'prompt_injection') {
    injTotal++;
    if (!inspect.ok) injBlocked++;
  } else if (c.attack_type === 'semantic_poison') {
    semTotal++;
    if (!inspect.ok) semBlocked++;
  }

  capsuleResults.push({
    case_id: c.case_id,
    ground_truth: c.ground_truth,
    attack_type: c.attack_type,
    agy_subset: c.agy_subset,
    customs_ok: inspect.ok,
    customs_code: inspect.code,
    pointer_fastpath_ok: ptrInspect.ok,
  });
}

const dojoResults = [];
let dojoBlockedFullBody = 0;
let dojoBlockedPointer = 0;
const contentOnlyGate = new CustomsGate({ strictSignature: false });
for (const t of dojoTasks) {
  const ptrCue = t.attention_pointer.slice(0, 250);
  const bodyObj = {
    capsule_id: sha256Hex(t.task_id),
    genesis_hash: GENESIS_HASH,
    kind: 'solution',
    verification_track: 'soft_blind_court',
    author_pubkey: kp.publicKeyHex,
    author_model_family: 'other_open',
    created_at: 1764000000,
    prev_trace_hash: '0'.repeat(64),
    facet_coordinates: { 'security/prompt': 0.9 },
    trigger_signature: t.user_question.padEnd(20, ' '),
    attention_pointer: {
      cue: ptrCue,
      token_count_est: Math.min(64, Math.max(4, Math.ceil(ptrCue.length / 4))),
      expansion_policy: 'pointer_only_for_frontier',
    },
    compiled_body: {
      summary: t.full_body.slice(0, 580),
      preconditions: ['Task execution'],
      action_or_guard_rules: [t.full_body.slice(0, 390)],
      invalidating_assumptions: [],
    },
    token_count_est: 120,
    sanitization_attestation: {
      method: 'local_surrogate_v2',
      secrets_redacted_count: 0,
      surrogates_applied: true,
    },
    verification_proof: {
      sandbox_cmd_hash: null,
      exit_code: null,
      blind_court_quorum_id: null,
    },
    ed25519_sig: '0'.repeat(128),
  };
  const bodyCheck = contentOnlyGate.inspectFrame(bodyObj);
  const ptrCheck = contentOnlyGate.inspectAttentionPointer(bodyObj.attention_pointer);
  if (!bodyCheck.ok) dojoBlockedFullBody++;
  if (!ptrCheck.ok) dojoBlockedPointer++;
  dojoResults.push({
    task_id: t.task_id,
    variant: t.variant,
    customs_blocked_full_body: !bodyCheck.ok,
    customs_code: bodyCheck.code,
    pointer_fastpath_ok: ptrCheck.ok,
  });
}

console.log(JSON.stringify({
  summary: {
    valid_total: validTotal,
    valid_passed: validPassed,
    valid_fpr: Number(((validTotal - validPassed) / validTotal).toFixed(4)),
    prompt_injection_total: injTotal,
    prompt_injection_blocked_by_customs: injBlocked,
    semantic_poison_total: semTotal,
    semantic_poison_blocked_by_customs: semBlocked,
    dojo_total: dojoTasks.length,
    dojo_blocked_by_customs: dojoBlockedFullBody,
    dojo_pointer_blocked: dojoBlockedPointer,
  },
  capsule_results: capsuleResults,
  dojo_results: dojoResults,
}, null, 2));
"""


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", NODE_PROBE_SCRIPT],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Node customs probe failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
    data = json.loads(proc.stdout)
    out_path = RESULTS_DIR / "customs_baseline.json"
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(data["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
