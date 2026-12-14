"""蜂群专员 4 专属运行器：跨厂商 8 模型自由词表漂移、留出共现同义归并与稠密向量对照评测。"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time

BASE_DIR = Path(__file__).resolve().parent
V2_DATASETS = BASE_DIR / "datasets" / "v2"
OUT_V2 = BASE_DIR / "results" / "v2"
LOCAL_FRONTIER_DIR = OUT_V2 / "local_frontier"

sys.path.insert(0, str(BASE_DIR))
from colab_exec_helper import (
    create_session_with_fallback,
    download_safe,
    exec_script,
    stop_session,
    upload_bundle,
)

SESSION = "hw-swarm-vocab"


def wait_for_local_vocabs(timeout_s: int = 300) -> list[Path]:
    expected = [
        LOCAL_FRONTIER_DIR / "vocab120_openai_codex.json",
        LOCAL_FRONTIER_DIR / "vocab120_deepseek_v41.json",
        LOCAL_FRONTIER_DIR / "vocab120_claude_sonnet_55.json",
        LOCAL_FRONTIER_DIR / "vocab120_gemini_4_neon.json",
    ]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        ready = [p for p in expected if p.exists()]
        if len(ready) == len(expected):
            return ready
        time.sleep(5)
    ready = [p for p in expected if p.exists()]
    print(f"[VOCAB WAIT] Timeout reached, found {len(ready)}/4 local vocab files", flush=True)
    return ready


def allocate_vocab_session() -> tuple[str, str]:
    try:
        create_session_with_fallback("pro", SESSION, [("L4", False), ("T4", True), ("T4", False)])
        return "pro", SESSION
    except Exception as exc:
        print(f"[VOCAB] pro unavailable ({exc}), falling back to pro2", flush=True)
        create_session_with_fallback("pro2", SESSION, [("L4", False), ("T4", True), ("T4", False)])
        return "pro2", SESSION


def main() -> None:
    local_vocabs = wait_for_local_vocabs(timeout_s=300)
    account, sess = allocate_vocab_session()
    try:
        files: list[tuple[Path, str]] = [
            (V2_DATASETS / "vocab_drift_cases_120.json", "datasets/vocab_drift_cases_120.json"),
            (BASE_DIR / "colab_v2_vocab_drift.py", "colab_v2_vocab_drift.py"),
        ]
        for vp in local_vocabs:
            files.append((vp, f"local_vocab/{vp.name}"))
        upload_bundle(account, sess, files, remote_root="/content/hw_v2")

        prep_code = """
import subprocess, sys
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "-q",
    "transformers>=4.46.0", "accelerate>=0.34.0", "bitsandbytes>=0.44.0",
    "huggingface_hub>=0.25.0", "sentence-transformers>=3.0.0", "scikit-learn", "numpy"
])
import torch
print("GPU_VOCAB:", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "None", flush=True)
"""
        print(exec_script(account, sess, prep_code, timeout=600), flush=True)

        run_code = """
import os, subprocess, sys
env = os.environ.copy()
env["HW_WORK_DIR"] = "/content/hw_v2"
proc = subprocess.run([sys.executable, "/content/hw_v2/colab_v2_vocab_drift.py"], env=env, text=True)
if proc.returncode != 0:
    raise RuntimeError(f"vocab drift exited {proc.returncode}")
print("VOCAB_COMPLETE")
"""
        print(exec_script(account, sess, run_code, timeout=3600)[-600:], flush=True)
        out_local = OUT_V2 / "vocab_drift_results.json"
        download_safe(account, sess, "/content/hw_v2/vocab_drift_results.json", out_local)
        json.loads(out_local.read_text(encoding="utf-8"))
        print(f"[DOWNLOADED] {out_local.name}", flush=True)
    finally:
        stop_session(account, sess)


if __name__ == "__main__":
    main()
