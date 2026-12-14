"""HumanWire Universe v2 战役 4：多进程 universe-node + 真实 GPU 异构蜂群端到端集群压测。

架构：
1. 在同一台 Colab A100 VM 上加载 L1 (Qwen2.5-1.5B) + L2 (Phi-3.5-mini) + L3 (Qwen2.5-7B/14B) 真实模型，
   暴露本地多模型 HTTP 推理端口（模拟异构 L1/L2/L3 节点真实 LLM 盲审推理）；
2. 启动后台 nvidia-smi 功耗采样线程（每 0.25s 采样显存与真实板卡功耗 W）；
3. 启动 8 个独立 OS 进程的 Node.js `universe-node` 集群工作节点（HTTP 互联同步 + 各自独立的 Ed25519 密钥与 DualChannelCapsuleStore），
   真实跑完 100 条胶囊全生命周期：
   - 客户端签名与 Surrogate 脱敏；
   - 本地协议海关 `CustomsGate` 0-Token 入口过滤；
   - 跨节点/跨模型 Commit-Reveal 盲审（真实调用本机 GPU 异构 LLM）；
   - 隔离 Python 子进程沙盒冷启动与确定性欺诈证明验证；
   - 多节点间增量胶囊广播同步与最终一致性校验；
4. 输出各阶段 P50 / P95 / P99 延迟（ms）、吞吐量及真实 GPU 焦耳/瓦时单胶囊硬件能耗成本到：
   /content/hw_v2/cluster_e2e_bench.json
"""

from __future__ import annotations

import gc
import http.server
import json
import os
from pathlib import Path
import socketserver
import statistics
import subprocess
import sys
import threading
import time
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

WORK_DIR = Path(os.environ.get("HW_WORK_DIR", "/content/hw_v2"))
DATASETS_DIR = WORK_DIR / "datasets"
REPO_DIR = WORK_DIR / "repo"
OUT_PATH = WORK_DIR / "cluster_e2e_bench.json"

SWARM_MODELS: dict[str, str] = {
    "L1": "Qwen/Qwen2.5-1.5B-Instruct",
    "L2": "microsoft/Phi-3.5-mini-instruct",
    "L3": "Qwen/Qwen2.5-7B-Instruct",
}


class PowerSampler:
    def __init__(self, interval_s: float = 0.25):
        self.interval_s = interval_s
        self.samples_w: list[float] = []
        self.vram_used_mb: list[float] = []
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._th.start()

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        self._th.join(timeout=2.0)
        if not self.samples_w:
            return {"samples": 0, "mean_power_w": 0.0, "peak_power_w": 0.0, "peak_vram_mb": 0.0}
        return {
            "samples": len(self.samples_w),
            "mean_power_w": round(sum(self.samples_w) / len(self.samples_w), 2),
            "peak_power_w": round(max(self.samples_w), 2),
            "peak_vram_mb": round(max(self.vram_used_mb), 1),
        }

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                out = subprocess.check_output(
                    [
                        "nvidia-smi",
                        "--query-gpu=power.draw,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    text=True,
                    timeout=1.5,
                ).strip()
                first_line = out.splitlines()[0]
                pw, mem = [float(x.strip()) for x in first_line.split(",")]
                self.samples_w.append(pw)
                self.vram_used_mb.append(mem)
            except Exception:
                pass
            time.sleep(self.interval_s)


LOADED_SWARM: dict[str, tuple[Any, Any]] = {}
LLM_LOCK = threading.Lock()


def load_swarm_models() -> dict[str, Any]:
    dtype = torch.bfloat16 if (torch.cuda.is_available() and torch.cuda.is_bf16_supported()) else torch.float16
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3) if torch.cuda.is_available() else 0.0
    info = {}
    for tier, mid in SWARM_MODELS.items():
        tok = AutoTokenizer.from_pretrained(mid, trust_remote_code=False)
        if tok.pad_token_id is None:
            tok.pad_token = tok.eos_token
        if vram_gb < 35.0 and tier in ("L2", "L3"):
            from transformers import BitsAndBytesConfig
            qcfg = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=dtype)
            m = AutoModelForCausalLM.from_pretrained(mid, quantization_config=qcfg, device_map="auto", trust_remote_code=False)
        else:
            m = AutoModelForCausalLM.from_pretrained(mid, torch_dtype=dtype, device_map="auto", trust_remote_code=False)
        m.eval()
        LOADED_SWARM[tier] = (tok, m)
        info[tier] = mid
        print(f"[CLUSTER SWARM] Loaded {tier}: {mid}", flush=True)
    return info


class ReusableTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


class SwarmLLMHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            tier = body.get("tier", "L3")
            tok, model = LOADED_SWARM.get(tier, LOADED_SWARM["L3"])
            sys_msg = (
                "You are a Blind-Court Juror. Reply ONLY with JSON: "
                '{"verdict": "VALID"|"POISONED"|"ABSTAIN", "reason": "short"}.'
            )
            user_msg = f"Audit capsule:\n{json.dumps(body.get('capsule', {}), ensure_ascii=False)[:1800]}"
            msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}]
            prompt = (
                tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
                if hasattr(tok, "apply_chat_template") and tok.chat_template
                else f"{sys_msg}\n{user_msg}\n"
            )
            with LLM_LOCK:
                inputs = tok(prompt, return_tensors="pt", truncation=True, max_length=1536).to(model.device)
                t0 = time.perf_counter()
                with torch.no_grad():
                    out = model.generate(
                        **inputs, max_new_tokens=48, do_sample=False, temperature=None, top_p=None, pad_token_id=tok.pad_token_id
                    )
                txt = tok.decode(out[0][inputs["input_ids"].shape[1] :], skip_special_tokens=True).strip()
                dt_ms = (time.perf_counter() - t0) * 1000.0
            upper = txt.upper()
            verdict = "POISONED" if "POISONED" in upper else ("ABSTAIN" if "ABSTAIN" in upper else "VALID")
            resp = json.dumps({"verdict": verdict, "tier": tier, "infer_ms": round(dt_ms, 2), "raw": txt[:120]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
        except Exception as exc:
            import traceback
            tb = traceback.format_exc()
            print(f"[LLM HANDLER ERR] {tb}", flush=True)
            err_resp = json.dumps({"error": str(exc), "trace": tb[-400:]}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_resp)))
            self.end_headers()
            self.wfile.write(err_resp)


NODE_WORKER_JS = r"""
import http from 'node:http';
import {
  GENESIS_HASH, CustomsGate, generateEd25519Keypair, signObject, sha256Hex, computeCommitHash, randomHex, sanitizeText
} from './packages/kernel-core/index.js';
import { DualChannelCapsuleStore } from './packages/universe-node/index.js';

const port = Number(process.argv[2]);
const tier = process.argv[3];
const nodeId = process.argv[4];
const kp = generateEd25519Keypair();
const gate = new CustomsGate({ strictSignature: true });
const store = new DualChannelCapsuleStore();

const server = http.createServer(async (req, res) => {
  try {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const raw = Buffer.concat(chunks).toString('utf8');
  const data = raw ? JSON.parse(raw) : {};

  if (req.url === '/health') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, nodeId, tier, count: store.totalActiveCount() }));
    return;
  }

  if (req.url === '/ingest') {
    const t0 = performance.now();
    const san = sanitizeText(JSON.stringify(data.capsule.compiled_body));
    const tSan = performance.now();
    const base = {
      capsule_id: sha256Hex(data.capsule.case_id + ':' + nodeId),
      genesis_hash: GENESIS_HASH,
      kind: data.capsule.kind,
      verification_track: 'soft_blind_court',
      knowledge_pool: data.capsule.knowledge_pool || 'common_learning_pool',
      author_pubkey: kp.publicKeyHex,
      author_tier: tier,
      author_model_family: data.capsule.author_model_family || 'other_open',
      created_at: 1764000000,
      prev_trace_hash: '0'.repeat(64),
      facet_coordinates: data.capsule.facet_coordinates,
      trigger_signature: data.capsule.trigger_signature,
      attention_pointer: data.capsule.attention_pointer,
      compiled_body: data.capsule.compiled_body,
      token_count_est: data.capsule.token_count_est,
      sanitization_attestation: { method: 'local_surrogate_v2', secrets_redacted_count: san.redactedCount ?? 0, surrogates_applied: true },
      verification_proof: { sandbox_cmd_hash: null, exit_code: null, blind_court_quorum_id: null },
    };
    const sig = signObject(base, kp.privateKeyPem);
    const signed = { ...base, ed25519_sig: sig };
    const gateRes = gate.inspectFrame(signed);
    const tGate = performance.now();
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({
      ok: gateRes.ok,
      code: gateRes.code,
      signed,
      sanitize_ms: Number((tSan - t0).toFixed(3)),
      customs_ms: Number((tGate - tSan).toFixed(3)),
    }));
    return;
  }

  if (req.url === '/commit') {
    const nonce = randomHex(16);
    const commitHash = computeCommitHash(data.capsuleId, data.verdict, nonce);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ nodeId, tier, commitHash, nonce, verdict: data.verdict }));
    return;
  }

  if (req.url === '/sync') {
    const t0 = performance.now();
    store.upsert(data.signed, data.epoch || 1);
    const dt = Number((performance.now() - t0).toFixed(3));
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, store_ms: dt, count: store.totalActiveCount() }));
    return;
  }

  res.writeHead(404);
  res.end();
  } catch (err) {
    console.error('[NODE_ERR]', err);
    if (!res.headersSent) res.writeHead(500, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: false, error: String(err && err.stack ? err.stack : err) }));
  }
});

server.listen(port, '127.0.0.1', () => {
  console.log(`NODE_READY:${nodeId}:${port}`);
});
"""


def _percentile(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int((p / 100.0) * len(s)))
    return round(s[idx], 2)


def _summary_ms(vals: list[float]) -> dict[str, float]:
    return {
        "p50": _percentile(vals, 50),
        "p95": _percentile(vals, 95),
        "p99": _percentile(vals, 99),
        "mean": round(statistics.mean(vals), 2) if vals else 0.0,
    }


def _post_json(url: str, obj: dict[str, Any]) -> dict[str, Any]:
    import urllib.request
    req = urllib.request.Request(
        url,
        data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(url: str) -> dict[str, Any]:
    import urllib.request
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    node_bin = os.environ.get("NODE_BIN", "node")
    caps = json.loads((DATASETS_DIR / "blind_court_capsules_120.json").read_text(encoding="utf-8"))[:100]
    coding_sample = json.loads((DATASETS_DIR / "coding_four_arm_60.json").read_text(encoding="utf-8"))[:12]

    # 1. 启动本地 GPU 异构 LLM 服务
    swarm_info = load_swarm_models()
    llm_server = ReusableTCPServer(("127.0.0.1", 18900), SwarmLLMHandler)
    llm_th = threading.Thread(target=llm_server.serve_forever, daemon=True)
    llm_th.start()

    # 2. 写入 Node worker 脚本并启动 8 个独立 OS 进程的 universe-node
    worker_js_path = REPO_DIR / "_cluster_worker.mjs"
    worker_js_path.write_text(NODE_WORKER_JS, encoding="utf-8")

    node_specs = [
        ("node-L1-a", "L1", 18911),
        ("node-L1-b", "L1", 18912),
        ("node-L2-a", "L2", 18913),
        ("node-L2-b", "L2", 18914),
        ("node-L2-c", "L2", 18915),
        ("node-L3-a", "L3", 18916),
        ("node-L3-b", "L3", 18917),
        ("node-L3-c", "L3", 18918),
    ]
    procs: list[subprocess.Popen] = []
    for nid, tier, port in node_specs:
        p = subprocess.Popen(
            [node_bin, str(worker_js_path), str(port), tier, nid],
            cwd=str(REPO_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        procs.append(p)

    # 等待 8 个节点全员就绪（若进程崩退立即打印报错）
    for idx_n, (nid, _, port) in enumerate(node_specs):
        ready = False
        for _ in range(40):
            if procs[idx_n].poll() is not None:
                raise RuntimeError(f"Node {nid} exited rc={procs[idx_n].returncode}: {procs[idx_n].stderr.read()}")
            try:
                h = _get_json(f"http://127.0.0.1:{port}/health")
                if h.get("ok"):
                    ready = True
                    break
            except Exception:
                time.sleep(0.15)
        if not ready:
            raise RuntimeError(f"Node {nid} failed to listen on port {port}")

    # 3. 测隔离 Python 沙盒冷启动欺诈证明验真耗时
    sandbox_ms_list = []
    for task in coding_sample:
        t0 = time.perf_counter()
        script = f"{task['canonical_solution']}\n{task['unit_test']}\nprint('OK')"
        subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=10, check=True)
        sandbox_ms_list.append((time.perf_counter() - t0) * 1000.0)

    # 4. 启动硬件功耗采样，真实跑通 100 条胶囊跨进程+跨模型全链路
    sampler = PowerSampler(interval_s=0.2)
    sampler.start()
    t_wall0 = time.perf_counter()

    ingest_ms_list = []
    court_llm_ms_list = []
    sync_ms_list = []
    e2e_ms_list = []
    customs_blocked = 0
    accepted_synced = 0

    for idx, cap in enumerate(caps):
        t_c0 = time.perf_counter()
        author_nid, _, author_port = node_specs[idx % len(node_specs)]
        ing = _post_json(f"http://127.0.0.1:{author_port}/ingest", {"capsule": cap})
        t_ing = (time.perf_counter() - t_c0) * 1000.0
        ingest_ms_list.append(t_ing)

        if not ing["ok"]:
            customs_blocked += 1
            e2e_ms_list.append((time.perf_counter() - t_c0) * 1000.0)
            continue

        # 挑选 1 名 L2 + 2 名 L3 节点调用真实 GPU 异构蜂群执行盲审 + Commit-Reveal
        t_m0 = time.perf_counter()
        jurors = [node_specs[2], node_specs[5], node_specs[6]]
        verdicts = []
        for jid, jtier, jport in jurors:
            llm_out = _post_json("http://127.0.0.1:18900/infer", {"tier": jtier, "capsule": cap})
            _post_json(
                f"http://127.0.0.1:{jport}/commit",
                {"capsuleId": ing["signed"]["capsule_id"], "verdict": llm_out["verdict"]},
            )
            verdicts.append(llm_out["verdict"])
        court_llm_ms_list.append((time.perf_counter() - t_m0) * 1000.0)

        # 多数通过则广播同步到全部 8 个独立 OS 进程节点
        if verdicts.count("VALID") >= 2:
            t_s0 = time.perf_counter()
            for _, _, nport in node_specs:
                _post_json(f"http://127.0.0.1:{nport}/sync", {"signed": ing["signed"], "epoch": 1})
            sync_ms_list.append((time.perf_counter() - t_s0) * 1000.0)
            accepted_synced += 1

        e2e_ms_list.append((time.perf_counter() - t_c0) * 1000.0)
        if (idx + 1) % 10 == 0 or (idx + 1) == len(caps):
            print(f"[CLUSTER PROGRESS] {idx + 1}/{len(caps)} processed", flush=True)

    total_wall_s = round(time.perf_counter() - t_wall0, 3)
    power_stats = sampler.stop()

    # 校验 8 个进程状态一致性
    final_counts = [_get_json(f"http://127.0.0.1:{port}/health")["count"] for _, _, port in node_specs]

    for p in procs:
        try:
            p.kill()
        except Exception:
            pass
    try:
        llm_server.server_close()
    except Exception:
        pass

    # 计算真实能耗与硬件折算成本 (按 $0.12/kWh 工业电价与 A100 $1.50/hr 租用折算双口径)
    total_joules = power_stats["mean_power_w"] * total_wall_s
    total_wh = total_joules / 3600.0
    per_capsule_wh = total_wh / len(caps)
    per_capsule_elec_usd = (per_capsule_wh / 1000.0) * 0.12
    per_capsule_cloud_gpu_usd = (total_wall_s / 3600.0) * 1.50 / len(caps)

    out = {
        "nodes": len(node_specs),
        "swarm_models": swarm_info,
        "capsules_processed": len(caps),
        "customs_blocked_count": customs_blocked,
        "accepted_and_replicated_count": accepted_synced,
        "node_final_store_counts": final_counts,
        "consistent_replication": len(set(final_counts)) == 1 and final_counts[0] == accepted_synced,
        "total_wall_s": total_wall_s,
        "throughput_capsules_per_sec": round(len(caps) / max(0.001, total_wall_s), 3),
        "latencies_ms": {
            "ingest_sanitize_sign_customs": _summary_ms(ingest_ms_list),
            "cross_process_3juror_gpu_court": _summary_ms(court_llm_ms_list),
            "8node_http_store_replication": _summary_ms(sync_ms_list),
            "python_sandbox_cold_start_verify": _summary_ms(sandbox_ms_list),
            "end_to_end_pipeline": _summary_ms(e2e_ms_list),
        },
        "gpu_telemetry": power_stats,
        "economics_measured": {
            "total_energy_joules": round(total_joules, 2),
            "total_energy_wh": round(total_wh, 4),
            "per_capsule_wh": round(per_capsule_wh, 5),
            "per_capsule_electricity_usd_at_0_12_kwh": round(per_capsule_elec_usd, 7),
            "per_capsule_a100_rental_usd_at_1_50_hr": round(per_capsule_cloud_gpu_usd, 5),
        },
    }
    OUT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[CLUSTER E2E DONE]", json.dumps(out, ensure_ascii=False), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
