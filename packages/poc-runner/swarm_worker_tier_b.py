"""蜂群专员 3 专属运行器：云端大参数 10B–32B 跨家族合议庭评测。"""

from __future__ import annotations

import json
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent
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
SESSION = "hw-swarm-b"
SLOTS = ["msft_phi4_14b", "mistral_24b", "qwen25_32b"]


def main() -> None:
    SHARDS_OUT.mkdir(parents=True, exist_ok=True)
    gpu_chain = [("A100", True), ("H100", False), ("A100", False), ("L4", False), ("G4", False), ("T4", True), ("T4", False)]
    create_session_with_fallback(ACCOUNT, SESSION, gpu_chain)

    try:
        files: list[tuple[Path, str]] = []
        for p in V2_DATASETS.glob("*.json"):
            files.append((p, f"datasets/{p.name}"))
        cbase = OUT_V2 / "customs_v2_baseline.json"
        if cbase.exists():
            files.append((cbase, "datasets/customs_v2_baseline.json"))
        files.append((BASE_DIR / "colab_v2_scaling_runner.py", "colab_v2_scaling_runner.py"))
        upload_bundle(ACCOUNT, SESSION, files, remote_root="/content/hw_v2")

        prep_code = """
import subprocess, sys
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "-q",
    "transformers>=4.46.0", "accelerate>=0.34.0", "bitsandbytes>=0.44.0",
    "huggingface_hub>=0.25.0", "sentencepiece", "protobuf", "scipy"
])
import torch
print("GPU_B:", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "None", flush=True)
if torch.cuda.is_available():
    print("VRAM_GB:", round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2), flush=True)
"""
        print(exec_script(ACCOUNT, SESSION, prep_code, timeout=600), flush=True)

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
            out = exec_script(ACCOUNT, SESSION, run_code, timeout=5400)
            print(out[-500:], flush=True)
            download_safe(ACCOUNT, SESSION, f"/content/hw_v2/shards/shard_{slot}.json", local_shard)
            json.loads(local_shard.read_text(encoding="utf-8"))
            print(f"[DOWNLOADED] {local_shard.name}", flush=True)
    finally:
        stop_session(ACCOUNT, SESSION)


if __name__ == "__main__":
    main()
