"""纯 Python 无截断 Colab CLI 安全调度辅助模块。

彻底规避 PowerShell 5.1 中 `2>&1 | Select-Object` 引发的 stderr RemoteException 与断管误判。
提供：
- create_session_with_fallback(account, session, gpu_chain)
- colab_cmd(account, args, timeout)
- upload_dir_as_zip / exec_python_inline / download_file / stop_session
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

USERPROFILE = Path(os.environ["USERPROFILE"])
COLAB_EXE = USERPROFILE / ".local" / "bin" / "colab.exe"
COLAB_CFG_DIR = USERPROFILE / ".config" / "colab-cli"


def colab_cmd(
    account: str,
    args: list[str],
    *,
    timeout: int = 1800,
    assign_retries: int = 1,
    check: bool = True,
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["COLAB_CLI_ASSIGN_RETRIES"] = str(assign_retries)
    env["COLAB_CLI_RETRY_BACKOFF"] = "2"

    base_args = [str(COLAB_EXE)]
    if account == "pro2":
        base_args += [
            "--auth=adc",
            "--config",
            str(COLAB_CFG_DIR / "sessions-pro2.json"),
        ]
        env["GOOGLE_APPLICATION_CREDENTIALS"] = str(COLAB_CFG_DIR / "adc-pro2.json")
    elif account == "pro":
        base_args += [
            "--auth=oauth2",
            "--config",
            str(COLAB_CFG_DIR / "sessions.json"),
        ]
    else:
        raise ValueError(f"Unknown account: {account}")

    proc = subprocess.run(
        base_args + args,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"colab ({account}) {' '.join(args)} failed rc={proc.returncode}:\n"
            f"STDOUT:\n{proc.stdout[-800:]}\nSTDERR:\n{proc.stderr[-800:]}"
        )
    return proc


def create_session_with_fallback(
    account: str,
    session_name: str,
    gpu_chain: list[tuple[str, bool]],
) -> str:
    """按 (gpu_name, high_mem) 优先级顺序安全创建 GPU 会话。"""
    # 若该会话已存在且存活直接复用（注意 colab status 在未找到时也可能返回 rc=0）
    st = colab_cmd(account, ["status", "-s", session_name], timeout=30, check=False)
    st_txt = (st.stdout + "\n" + st.stderr).lower()
    if st.returncode == 0 and ("not found" not in st_txt) and ("no active" not in st_txt) and ("hardware:" in st_txt or "endpoint:" in st_txt or "status:" in st_txt):
        print(f"[{account}] Reusing active session {session_name}", flush=True)
        return "REUSED"

    last_err = ""
    for gpu, hm in gpu_chain:
        args = ["new", "-s", session_name, "--gpu", gpu]
        if hm:
            args.append("--high-mem")
        print(f"[{account}] Trying {session_name} -> {gpu} (high_mem={hm}) ...", flush=True)
        res = colab_cmd(account, args, timeout=90, assign_retries=1, check=False)
        if res.returncode == 0:
            print(f"[{account}] Allocated {session_name} with {gpu}!", flush=True)
            return gpu
        last_err = (res.stderr or res.stdout)[-400:]
        print(f"[{account}] {gpu} unavailable: {last_err.splitlines()[-1] if last_err else 'err'}", flush=True)
        time.sleep(1.5)
    raise RuntimeError(f"[{account}] All GPUs failed for {session_name}: {last_err}")


def upload_bundle(account: str, session_name: str, local_files: list[tuple[Path, str]], remote_root: str = "/content/hw_v2") -> None:
    """把多个本地文件打包为单个 zip 上传并在远端解压，速度提升 10 倍。"""
    with tempfile.TemporaryDirectory() as td:
        zpath = Path(td) / "bundle.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for src, rel in local_files:
                zf.write(src, arcname=rel)
        colab_cmd(account, ["upload", "-s", session_name, str(zpath), "/content/_hw_bundle.zip"], timeout=300)

    unpack_py = Path(tempfile.gettempdir()) / f"_unpack_{session_name}.py"
    unpack_py.write_text(
        f"import zipfile, pathlib\n"
        f"root = pathlib.Path({remote_root!r})\n"
        f"root.mkdir(parents=True, exist_ok=True)\n"
        f"with zipfile.ZipFile('/content/_hw_bundle.zip') as z:\n"
        f"    z.extractall(root)\n"
        f"print('UNPACK_OK', len(list(root.rglob('*'))))\n",
        encoding="utf-8",
    )
    res = colab_cmd(account, ["exec", "--timeout", "300", "-s", session_name, "-f", str(unpack_py)], timeout=180)
    print(res.stdout.strip(), flush=True)


def exec_script(account: str, session_name: str, script_text: str, timeout: int = 5400) -> str:
    tmp = Path(tempfile.gettempdir()) / f"_exec_{session_name}_{int(time.time()*1000)}.py"
    tmp.write_text(script_text, encoding="utf-8")
    try:
        res = colab_cmd(account, ["exec", "--timeout", "300", "-s", session_name, "-f", str(tmp)], timeout=timeout)
        return res.stdout
    finally:
        tmp.unlink(missing_ok=True)


def download_safe(account: str, session_name: str, remote_path: str, local_path: Path) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    colab_cmd(account, ["download", "-s", session_name, remote_path, str(local_path)], timeout=300)


def stop_session(account: str, session_name: str) -> None:
    res = colab_cmd(account, ["stop", "-s", session_name], timeout=60, check=False)
    print(f"[{account}] stop {session_name} rc={res.returncode} {res.stdout.strip()}", flush=True)
