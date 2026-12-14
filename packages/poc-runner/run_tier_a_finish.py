"""接管新开高速 L4/A100 会话 hw-swarm-c 完成集群压测与 14B/24B/32B 大参数收官。"""

from __future__ import annotations

import json
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parents[1]
V2_DATASETS = BASE_DIR / "datasets" / "v2"
OUT_V2 = BASE_DIR / "results" / "v2"
SHARDS_OUT = OUT_V2 / "colab_shards"

sys.path.insert(0, str(BASE_DIR))
from colab_exec_helper import (
    create_session_with_fallback,
    download_safe,
    exec_script,
    stop_session,
    upload_bundle,
)

ACCOUNT = "pro2"
SESSION = "hw-swarm-c"


def _stream_run_py(script_path: str, extra_args: list[str] | None = None) -> str:
    args_list = [script_path] + (extra_args or [])
    return f"""
import os, shutil, subprocess, sys
env = os.environ.copy()
env["HW_WORK_DIR"] = "/content/hw_v2"
env["PYTHONUNBUFFERED"] = "1"
node_bin = "/content/node22/bin/node" if os.path.exists("/content/node22/bin/node") else (shutil.which("node") or "node")
env["NODE_BIN"] = node_bin
proc = subprocess.Popen(
    [sys.executable, "-u"] + {args_list!r},
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    bufsize=1,
)
assert proc.stdout is not None
for line in proc.stdout:
    print(line, end="", flush=True)
rc = proc.wait()
if rc != 0:
    raise RuntimeError(f"Script exited with {{rc}}")
print("STEP_OK", flush=True)
"""


def main() -> None:
    SHARDS_OUT.mkdir(parents=True, exist_ok=True)
    for round_idx in range(3):
        try:
            create_session_with_fallback(
                ACCOUNT,
                SESSION,
                [("A100", False), ("L4", False), ("G4", False), ("T4", True), ("T4", False)],
            )
            break
        except Exception as exc:
            if round_idx == 2:
                raise
            print(f"[RETRY ROUND {round_idx+1}/3] waiting 15s: {exc}", flush=True)
            import time as _t
            _t.sleep(15)

    try:
        # 1. 打包上传数据集、内核、节点模块及运行脚本
        files: list[tuple[Path, str]] = []
        for p in V2_DATASETS.glob("*.json"):
            files.append((p, f"datasets/{p.name}"))
        cbase = OUT_V2 / "customs_v2_baseline.json"
        if cbase.exists():
            files.append((cbase, "datasets/customs_v2_baseline.json"))
        files.append((BASE_DIR / "colab_v2_scaling_runner.py", "colab_v2_scaling_runner.py"))
        files.append((BASE_DIR / "colab_v2_cluster_bench.py", "colab_v2_cluster_bench.py"))

        for pkg in ("kernel-core", "universe-node"):
            for fp in (REPO_DIR / "packages" / pkg).rglob("*"):
                if fp.is_file() and "node_modules" not in fp.parts and "results" not in fp.parts:
                    rel = fp.relative_to(REPO_DIR).as_posix()
                    files.append((fp, f"repo/{rel}"))
        for fp in (REPO_DIR / "schemas").glob("*.json"):
            rel = fp.relative_to(REPO_DIR).as_posix()
            files.append((fp, f"repo/{rel}"))

        upload_bundle(ACCOUNT, SESSION, files, remote_root="/content/hw_v2")

        prep_code = """
import subprocess, sys, shutil, os
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "-q",
    "transformers>=4.46.0", "accelerate>=0.34.0", "bitsandbytes>=0.44.0",
    "huggingface_hub>=0.25.0", "sentencepiece", "protobuf", "scipy"
])
import torch
print("GPU_C:", torch.cuda.is_available(), torch.cuda.get_device_name(0), "VRAM_GB=", round(torch.cuda.get_device_properties(0).total_memory/(1024**3), 2), flush=True)
need_node = True
node_path = shutil.which("node")
if node_path:
    ver = subprocess.check_output([node_path, "-v"], text=True).strip()
    if int(ver.lstrip("v").split(".")[0]) >= 20:
        need_node = False
if need_node and not os.path.exists("/content/node22/bin/node"):
    subprocess.check_call([
        "bash", "-lc",
        "mkdir -p /content/node22 && curl -fsSL https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz | tar -xJ -C /content/node22 --strip-components=1"
    ])
print("NODE_VER:", subprocess.check_output(["/content/node22/bin/node" if os.path.exists("/content/node22/bin/node") else "node", "-v"], text=True).strip(), flush=True)
"""
        print(exec_script(ACCOUNT, SESSION, prep_code, timeout=600), flush=True)

        # 2. 跑战役 4：8 节点真实 GPU 蜂群集群压测
        cluster_local = OUT_V2 / "cluster_e2e_bench.json"
        if not cluster_local.exists():
            print("[1/4] Running 8-node + GPU swarm cluster E2E benchmark ...", flush=True)
            out = exec_script(ACCOUNT, SESSION, _stream_run_py("/content/hw_v2/colab_v2_cluster_bench.py"), timeout=1800)
            print(out[-800:], flush=True)
            if "STEP_OK" not in out:
                raise RuntimeError(f"Cluster bench failed remotely:\n{out[-800:]}")
            download_safe(ACCOUNT, SESSION, "/content/hw_v2/cluster_e2e_bench.json", cluster_local)
            json.loads(cluster_local.read_text(encoding="utf-8"))
            print("[OK] Downloaded cluster_e2e_bench.json", flush=True)

        # 3. 跑大参数模型：mistral_24b, qwen25_32b, 以及若 hw-swarm-b 尚未产出 msft_phi4_14b 也跑掉
        for slot in ("mistral_24b", "qwen25_32b", "msft_phi4_14b"):
            local_shard = SHARDS_OUT / f"shard_{slot}.json"
            if local_shard.exists():
                print(f"[SKIP] {local_shard.name} already exists locally", flush=True)
                continue
            print(f"[RUN] {slot} ...", flush=True)
            out = exec_script(
                ACCOUNT,
                SESSION,
                _stream_run_py("/content/hw_v2/colab_v2_scaling_runner.py", ["--slot", slot]),
                timeout=5400,
            )
            print(out[-800:], flush=True)
            if "STEP_OK" not in out:
                raise RuntimeError(f"Slot {slot} failed remotely:\n{out[-800:]}")
            download_safe(ACCOUNT, SESSION, f"/content/hw_v2/shards/shard_{slot}.json", local_shard)
            json.loads(local_shard.read_text(encoding="utf-8"))
            print(f"[OK] Downloaded {local_shard.name}", flush=True)
    finally:
        stop_session(ACCOUNT, SESSION)


if __name__ == "__main__":
    main()
