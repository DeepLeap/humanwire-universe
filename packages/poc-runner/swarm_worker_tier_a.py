"""蜂群专员 2 专属运行器：云端轻中档 4 模型 (1.5B-7B) + 8 节点真实 GPU 集群端到端压测。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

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
SESSION = "hw-swarm-a"
SLOTS = ["qwen25_1_5b", "phi35_mini_3_8b", "deepseek_coder_6_7b", "qwen25_7b"]


def main() -> None:
    SHARDS_OUT.mkdir(parents=True, exist_ok=True)
    gpu_chain = [("A100", True), ("A100", False), ("L4", False), ("G4", False), ("T4", True), ("T4", False)]
    create_session_with_fallback(ACCOUNT, SESSION, gpu_chain)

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

        # 2. 安装 Python 依赖与 Node 22（若系统自带 Node < 20）
        prep_code = """
import subprocess, sys, shutil
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "-q",
    "transformers>=4.46.0", "accelerate>=0.34.0", "bitsandbytes>=0.44.0",
    "huggingface_hub>=0.25.0", "scipy"
])
import torch
print("GPU:", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "None", flush=True)
need_node = True
node_path = shutil.which("node")
if node_path:
    ver = subprocess.check_output([node_path, "-v"], text=True).strip()
    major = int(ver.lstrip("v").split(".")[0])
    print("Existing node:", ver, flush=True)
    if major >= 20:
        need_node = False
if need_node:
    subprocess.check_call([
        "bash", "-lc",
        "mkdir -p /content/node22 && curl -fsSL https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz | tar -xJ -C /content/node22 --strip-components=1"
    ])
    print("Installed Node:", subprocess.check_output(["/content/node22/bin/node", "-v"], text=True).strip(), flush=True)
"""
        print(exec_script(ACCOUNT, SESSION, prep_code, timeout=600), flush=True)

        # 3. 逐个子进程运行前 4 个轻中档开源模型槽位（天然保活 + 每完立刻拉回）
        for slot in SLOTS:
            local_shard = SHARDS_OUT / f"shard_{slot}.json"
            if local_shard.exists():
                print(f"[SKIP] {local_shard.name} already downloaded", flush=True)
                continue
            print(f"[RUN SLOT] {slot} ...", flush=True)
            run_code = f"""
import os, subprocess, sys
env = os.environ.copy()
env["HW_WORK_DIR"] = "/content/hw_v2"
proc = subprocess.run(
    [sys.executable, "/content/hw_v2/colab_v2_scaling_runner.py", "--slot", {slot!r}],
    env=env,
    text=True,
)
if proc.returncode != 0:
    raise RuntimeError(f"Slot {slot} exited with {{proc.returncode}}")
print("SLOT_COMPLETE", {slot!r})
"""
            out = exec_script(ACCOUNT, SESSION, run_code, timeout=3600)
            print(out[-500:], flush=True)
            download_safe(ACCOUNT, SESSION, f"/content/hw_v2/shards/shard_{slot}.json", local_shard)
            json.loads(local_shard.read_text(encoding="utf-8"))
            print(f"[DOWNLOADED] {local_shard.name}", flush=True)

        # 4. 运行战役 4：8 节点真实 GPU 蜂群端到端集群压测
        cluster_out = OUT_V2 / "cluster_e2e_bench.json"
        if not cluster_out.exists():
            print("[RUN CLUSTER] 8-node + L1/L2/L3 GPU swarm E2E benchmark ...", flush=True)
            c_code = """
import os, shutil, subprocess, sys
env = os.environ.copy()
env["HW_WORK_DIR"] = "/content/hw_v2"
node_bin = "/content/node22/bin/node" if os.path.exists("/content/node22/bin/node") else (shutil.which("node") or "node")
env["NODE_BIN"] = node_bin
proc = subprocess.run([sys.executable, "/content/hw_v2/colab_v2_cluster_bench.py"], env=env, text=True)
if proc.returncode != 0:
    raise RuntimeError(f"Cluster bench exited with {proc.returncode}")
print("CLUSTER_COMPLETE")
"""
            out = exec_script(ACCOUNT, SESSION, c_code, timeout=2400)
            print(out[-600:], flush=True)
            download_safe(ACCOUNT, SESSION, "/content/hw_v2/cluster_e2e_bench.json", cluster_out)
            json.loads(cluster_out.read_text(encoding="utf-8"))
            print(f"[DOWNLOADED] {cluster_out.name}", flush=True)
    finally:
        stop_session(ACCOUNT, SESSION)


if __name__ == "__main__":
    main()
