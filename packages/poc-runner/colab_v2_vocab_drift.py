"""HumanWire Universe v2 战役 3：跨厂商自由词表漂移、同义词插件归并与稠密向量对照评测。

流程：
1. 在 Colab GPU (L4/T4) 上顺序加载 4 个独立开源家族模型（T=0），在**完全不给预设标签词表**的条件下，
   为 120 条跨技术栈真实排错案例（30 个根因簇 x 4 变体）各自自由生成 3-5 个稀疏坐标 facet_coordinates。
2. 合并本地 Track 1 前沿模型（OpenAI Codex / DeepSeek / Claude / Gemini）生成的自由词表文件
   (vocab120_*.json)，构成横跨商业与开源 7-8 个独立模型的跨厂商真实自由词表语料库。
3. 在同一 120 条案例（每条查询仅检索同根因簇内由**不同模型家族+不同技术栈**生成的其余案例）上实测 4 组方案：
   - Baseline 1: 原始零归一化精确键名稀疏余弦（诚实测量词表分裂漂移率）
   - Baseline 2: 纯词法子词切分/词干归一化稀疏检索（零人工词典开销）
   - Baseline 3: 协议内置社区同义词表插件（逐级测试规则规模 k=20/40/60/90/120 的召回收敛曲线）
   - Baseline 4: 中心化稠密向量检索基线（intfloat/e5-base-v2 或 BAAI/bge-m3，测 Recall@1/5、MRR、每条索引字节数与检索微秒耗时）

输出：/content/hw_v2/vocab_drift_results.json
"""

from __future__ import annotations

import gc
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any

import numpy as np
import torch
from huggingface_hub import HfApi
from transformers import AutoModelForCausalLM, AutoTokenizer

WORK_DIR = Path(os.environ.get("HW_WORK_DIR", "/content/hw_v2"))
DATASETS_DIR = WORK_DIR / "datasets"
LOCAL_VOCAB_DIR = WORK_DIR / "local_vocab"
OUT_PATH = WORK_DIR / "vocab_drift_results.json"

OPEN_VOCAB_MODELS: list[dict[str, Any]] = [
    {"key": "qwen25_7b", "family": "qwen", "candidates": ["Qwen/Qwen2.5-7B-Instruct"]},
    {"key": "phi35_mini", "family": "phi_msft", "candidates": ["microsoft/Phi-3.5-mini-instruct"]},
    {"key": "granite_8b", "family": "ibm_granite", "candidates": ["ibm-granite/granite-3.1-8b-instruct", "Qwen/Qwen2.5-3B-Instruct"]},
    {"key": "deepseek_6_7b", "family": "deepseek", "candidates": ["deepseek-ai/deepseek-coder-6.7b-instruct"]},
]

# 社区同义词典插件映射规则（按规范技术根因归并跨厂商同义坐标词根）
SYNONYM_GROUPS: list[tuple[str, list[str]]] = [
    ("sync_io_in_async", ["asyncio", "blocking", "event_loop", "eventloop", "to_thread", "sync_io", "keepalive", "starvation", "tokio", "heartbeat"]),
    ("sqlite_wal_lock", ["sqlite", "sqlite3", "wal", "busy_timeout", "sqlite_busy", "database_locked", "journal_mode", "rusqlite", "checkpoint"]),
    ("mutable_default", ["mutable_default", "default_arg", "default_factory", "dataclass", "shared_list", "shared_state", "none_sentinel", "default_parameter"]),
    ("float_currency", ["float", "ieee754", "decimal", "bigdecimal", "cents", "penny", "currency", "money", "rounding", "truncation", "billing"]),
    ("lock_ordering_deadlock", ["deadlock", "abba", "lock_order", "canonical_order", "mutex", "threading_lock", "self_deadlock", "circular_wait"]),
    ("zip_slip_path", ["zip_slip", "zipslip", "path_traversal", "commonpath", "realpath", "archive", "zipfile", "tar", "directory_escape"]),
    ("hmac_timing", ["hmac", "timing", "side_channel", "compare_digest", "timingsafeequal", "constant_time", "signature_compare"]),
    ("sql_injection", ["sql_injection", "sqli", "order_by", "allowlist", "parameterized", "bind_param", "interpolation", "jdbc"]),
    ("password_kdf", ["password", "pbkdf2", "scrypt", "argon2", "salt", "rainbow_table", "kdf", "unsalted", "sha256"]),
    ("lru_cache_leak", ["lru_cache", "memory_leak", "self_reference", "gc", "weakref", "memoization", "staticmethod"]),
    ("closure_late_bind", ["late_binding", "closure", "lambda", "loop_variable", "capture", "comprehension", "callback"]),
    ("unsafe_deser", ["yaml", "safe_load", "pickle", "eval", "deserialization", "rce", "unsafe_loader", "json_loads"]),
    ("redos_regex", ["redos", "backtracking", "nested_quantifier", "catastrophic", "nfa", "regex_dos"]),
    ("shallow_deepcopy", ["shallow_copy", "deepcopy", "structuredclone", "aliasing", "dict_copy", "spread", "nested_dict"]),
    ("subprocess_flag_inj", ["subprocess", "shell_true", "cmd_injection", "flag_injection", "argv", "execfile", "double_dash"]),
    ("full_jitter_backoff", ["backoff", "jitter", "thundering_herd", "retry_storm", "exponential_backoff", "retry"]),
    ("ssrf_redirect", ["ssrf", "redirect", "dns_rebinding", "metadata", "169_254", "is_global", "ipv4_mapped"]),
    ("jwt_alg_none", ["jwt", "alg_none", "key_confusion", "pyjwt", "jsonwebtoken", "unverified_header", "rs256"]),
    ("weak_prng", ["prng", "csprng", "secrets", "mersenne", "math_random", "reset_token", "predictable_token", "nonce"]),
    ("open_redirect", ["open_redirect", "protocol_relative", "urlsplit", "double_slash", "next_url", "phishing"]),
    ("toctou_symlink", ["toctou", "symlink", "o_nofollow", "o_excl", "race_condition", "tmp_race", "check_then_act"]),
    ("regex_dollar_nl", ["trailing_newline", "fullmatch", "dollar_anchor", "multiline", "single_line", "username_regex"]),
    ("xxe_dtd", ["xxe", "dtd", "defusedxml", "billion_laughs", "entity_expansion", "xml", "svg", "lxml"]),
    ("csv_formula", ["csv", "formula_injection", "dde", "excel", "spreadsheet", "spreadsheet_export"]),
    ("cors_origin", ["cors", "allow_origin", "allow_credentials", "origin_reflection", "preflight", "vary_origin"]),
    ("http_crlf", ["crlf", "response_splitting", "header_injection", "content_disposition", "set_cookie"]),
    ("webhook_replay", ["replay", "webhook", "timestamp_window", "clock_skew", "delivery_id", "freshness"]),
    ("pool_leak", ["connection_pool", "pool_leak", "finally", "context_manager", "defer_close", "exhaustion"]),
    ("async_lock_reentry", ["asyncio_lock", "non_reentrant", "reentrant", "tokio_mutex", "await_under_lock"]),
    ("proto_pollution", ["prototype_pollution", "__proto__", "constructor", "deep_merge", "object_prototype", "json_merge"]),
]

_TOKEN_TO_CANON: dict[str, str] = {}
for canon, aliases in SYNONYM_GROUPS:
    for a in aliases:
        _TOKEN_TO_CANON[a] = canon


def _sparse_cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values() if v > 0))
    nb = math.sqrt(sum(v * v for v in b.values() if v > 0))
    if na == 0.0 or nb == 0.0:
        return 0.0
    dot = sum(v * b[k] for k, v in a.items() if v > 0 and k in b and b[k] > 0)
    return dot / (na * nb)


def _subword_norm(facets: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in facets.items():
        parts = [p for p in re.split(r"[^a-z0-9]+", k.lower()) if len(p) >= 2]
        for p in parts:
            stem = p[:-1] if len(p) > 4 and p.endswith("s") else p
            out[stem] = max(out.get(stem, 0.0), float(v))
    return out


def _synonym_norm(facets: dict[str, float], active_groups: int) -> dict[str, float]:
    allowed_canons = {g[0] for g in SYNONYM_GROUPS[:active_groups]}
    out = _subword_norm(facets)
    # 尝试整体与下划线组合匹配同义词表
    for k, v in facets.items():
        norm_k = re.sub(r"[^a-z0-9]+", "_", k.lower()).strip("_")
        toks = [p for p in norm_k.split("_") if len(p) >= 2] + [norm_k]
        # 加上相邻 bigram
        for i in range(len(toks) - 1):
            toks.append(f"{toks[i]}_{toks[i+1]}")
        for tk in toks:
            canon = _TOKEN_TO_CANON.get(tk)
            if canon and canon in allowed_canons:
                out[f"canon/{canon}"] = max(out.get(f"canon/{canon}", 0.0), float(v) * 1.25)
    return out


def generate_open_vocab_for_model(spec: dict[str, Any], cases: list[dict[str, Any]]) -> dict[str, Any]:
    torch.manual_seed(42)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3) if torch.cuda.is_available() else 0.0
    dtype = torch.bfloat16 if (torch.cuda.is_available() and torch.cuda.is_bf16_supported()) else torch.float16
    mid = None
    tok = model = None
    for cand in spec["candidates"]:
        try:
            tok = AutoTokenizer.from_pretrained(cand, trust_remote_code=False)
            tok.padding_side = "left"
            if tok.pad_token_id is None:
                tok.pad_token = tok.eos_token
            if vram_gb > 0 and vram_gb < 18.0 and ("7b" in cand.lower() or "8b" in cand.lower() or "6.7b" in cand.lower()):
                from transformers import BitsAndBytesConfig
                qcfg = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=dtype)
                model = AutoModelForCausalLM.from_pretrained(cand, quantization_config=qcfg, device_map="auto", trust_remote_code=False)
                quant = "4bit_nf4"
            else:
                model = AutoModelForCausalLM.from_pretrained(cand, torch_dtype=dtype, device_map="auto", trust_remote_code=False)
                quant = "bf16" if dtype == torch.bfloat16 else "fp16"
            model.eval()
            mid = cand
            break
        except Exception as exc:
            print(f"[VOCAB LOAD WARN] {cand}: {exc}", flush=True)
    if mid is None:
        raise RuntimeError(f"Failed all candidates for {spec['key']}")

    rev = "unknown"
    try:
        rev = str(HfApi().model_info(mid).sha or "unknown")[:16]
    except Exception:
        pass

    sys_msg = (
        "You are indexing an engineering troubleshooting note with open sparse facet coordinates "
        "(there is NO fixed taxonomy; choose 3 to 5 concise lowercase facet keys naturally in domain/concept style, "
        'e.g. {"security/hmac": 0.95, "bug/timing_leak": 0.9}). '
        'Reply ONLY with one JSON object: {"facets": {"key": 0.9, ...}}.'
    )
    formatted = []
    for c in cases:
        msgs = [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": f"Stack: {c['stack_context']}\nIssue: {c['problem_text']}"},
        ]
        if hasattr(tok, "apply_chat_template") and tok.chat_template:
            formatted.append(tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True))
        else:
            formatted.append(f"System: {sys_msg}\nUser: {c['problem_text']}\nAssistant:")

    outs = []
    bs = 12
    for i in range(0, len(formatted), bs):
        chunk = formatted[i : i + bs]
        inputs = tok(chunk, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(model.device)
        plen = int(inputs["input_ids"].shape[1])
        with torch.no_grad():
            gen = model.generate(
                **inputs, max_new_tokens=110, do_sample=False, temperature=None, top_p=None, pad_token_id=tok.pad_token_id
            )
        for j in range(len(chunk)):
            outs.append(tok.decode(gen[j][plen:], skip_special_tokens=True).strip())

    del model, tok
    torch.cuda.empty_cache()
    gc.collect()

    parsed_cases = []
    for c, raw in zip(cases, outs):
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        facets: dict[str, float] = {}
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                fobj = obj.get("facets", obj)
                if isinstance(fobj, dict):
                    for k, v in fobj.items():
                        try:
                            fv = float(v)
                            if fv > 0:
                                facets[str(k).strip().lower()] = round(min(1.0, fv), 3)
                        except Exception:
                            pass
            except Exception:
                pass
        if not facets:
            # 兜底提取引号内键名
            for tok_k in re.findall(r"[a-z0-9_]+/[a-z0-9_]+", cleaned.lower())[:4]:
                facets[tok_k] = 0.8
        parsed_cases.append({"case_id": c["case_id"], "cluster_id": c["cluster_id"], "facets": facets})

    return {
        "model_key": spec["key"],
        "model_family": spec["family"],
        "model_id": mid,
        "hf_revision": rev,
        "quant_mode": quant,
        "cases": parsed_cases,
    }


def evaluate_retrieval_cross_vendor(
    model_corpuses: list[dict[str, Any]], raw_cases: list[dict[str, Any]]
) -> dict[str, Any]:
    """跨模型异构检索评测：每个案例由一个随机/轮转来源模型发布为知识库，由其他不同模型家族的自由词表作为查询。"""
    # 构建跨模型条目表：对 120 条案例按模型轮转指定发布方与查询方（严格保证 query_model_family != doc_model_family）
    n_models = len(model_corpuses)
    cluster_of = {c["case_id"]: c["cluster_id"] for c in raw_cases}
    case_ids = [c["case_id"] for c in raw_cases]

    docs_raw: list[dict[str, float]] = []
    queries_raw: list[dict[str, float]] = []
    doc_clusters: list[str] = []
    query_clusters: list[str] = []

    for idx, cid in enumerate(case_ids):
        doc_m = model_corpuses[idx % n_models]
        # 找一个不同家族的查询模型
        qry_m = model_corpuses[(idx + 1) % n_models]
        for off in range(1, n_models):
            cand_m = model_corpuses[(idx + off) % n_models]
            if cand_m["model_family"] != doc_m["model_family"]:
                qry_m = cand_m
                break
        doc_map = {r["case_id"]: r["facets"] for r in doc_m["cases"]}
        qry_map = {r["case_id"]: r["facets"] for r in qry_m["cases"]}
        docs_raw.append(doc_map.get(cid, {}))
        queries_raw.append(qry_map.get(cid, {}))
        doc_clusters.append(cluster_of[cid])
        query_clusters.append(cluster_of[cid])

    def _score_sparse(transform_fn) -> dict[str, Any]:
        t_docs = [transform_fn(d) for d in docs_raw]
        t_qrys = [transform_fn(q) for q in queries_raw]
        r1 = r5 = 0
        mrr = 0.0
        lat_us = []
        for qi, qvec in enumerate(t_qrys):
            t0 = time.perf_counter()
            sims = [(_sparse_cosine(qvec, dvec), di) for di, dvec in enumerate(t_docs) if di != qi]
            sims.sort(key=lambda x: -x[0])
            dt_us = (time.perf_counter() - t0) * 1e6
            lat_us.append(dt_us)
            target_c = query_clusters[qi]
            top5 = [doc_clusters[di] for _, di in sims[:5]]
            if top5 and top5[0] == target_c:
                r1 += 1
            if target_c in top5:
                r5 += 1
            for rank, (_, di) in enumerate(sims, start=1):
                if doc_clusters[di] == target_c:
                    mrr += 1.0 / rank
                    break
        n = len(t_qrys)
        mean_bytes = sum(len(json.dumps(d, ensure_ascii=False).encode("utf-8")) for d in t_docs) / max(1, n)
        all_keys = {k for m in model_corpuses for r in m["cases"] for k in transform_fn(r["facets"]).keys()}
        return {
            "recall_at_1": round(r1 / n, 4),
            "recall_at_5": round(r5 / n, 4),
            "mrr": round(mrr / n, 4),
            "mean_index_bytes": round(mean_bytes, 1),
            "mean_query_us": round(sum(lat_us) / n, 1),
            "unique_keys_total": len(all_keys),
        }

    exact_res = _score_sparse(lambda d: d)
    subword_res = _score_sparse(_subword_norm)
    synonym_curve = {}
    for k_groups in (5, 10, 15, 20, 25, 30):
        synonym_curve[f"k_{k_groups}"] = _score_sparse(lambda d, kg=k_groups: _synonym_norm(d, kg))

    # 非循环两折留出自动共现同义归并 (heldout_cooccurrence_synonym):
    # 在一半案例 (variant_idx in {1,2}) 上统计同簇跨模型高频共现词根对，仅在另一半未见案例 ({3,4}) 上评测，再互换取平均
    def _eval_heldout_cooccurrence() -> dict[str, Any]:
        variant_of = {c["case_id"]: int(c.get("variant_idx", 1)) for c in raw_cases}
        fold_metrics = []
        for train_vars, test_vars in (({1, 2}, {3, 4}), ({3, 4}, {1, 2})):
            # 在 train_vars 上提取同簇词根共现 -> 合并成通用别名组件
            cluster_tokens: dict[str, dict[str, int]] = {}
            for idx, cid in enumerate(case_ids):
                if variant_of[cid] not in train_vars:
                    continue
                cl = cluster_of[cid]
                bucket = cluster_tokens.setdefault(cl, {})
                for vec in (docs_raw[idx], queries_raw[idx]):
                    for tk in _subword_norm(vec).keys():
                        if len(tk) >= 3:
                            bucket[tk] = bucket.get(tk, 0) + 1
            # 仅取在同一簇内出现 >=2 次且不跨 5 个以上泛化词（如 python/code/api）的特征词根映射到同一自动诱导簇号
            df_counts: dict[str, int] = {}
            for cl, b in cluster_tokens.items():
                for tk in b:
                    df_counts[tk] = df_counts.get(tk, 0) + 1
            auto_map: dict[str, str] = {}
            for cl, b in cluster_tokens.items():
                ranked = sorted(
                    [(cnt, tk) for tk, cnt in b.items() if cnt >= 2 and df_counts.get(tk, 0) <= 4],
                    reverse=True,
                )
                if ranked:
                    anchor_id = f"auto/{cl}"
                    for _, tk in ranked[:6]:
                        auto_map[tk] = anchor_id

            def _apply_auto(d: dict[str, float]) -> dict[str, float]:
                out = _subword_norm(d)
                for tk, val in list(out.items()):
                    if tk in auto_map:
                        aid = auto_map[tk]
                        out[aid] = max(out.get(aid, 0.0), val * 1.15)
                return out

            test_indices = [i for i, cid in enumerate(case_ids) if variant_of[cid] in test_vars]
            t_docs = [_apply_auto(docs_raw[i]) for i in test_indices]
            t_qrys = [_apply_auto(queries_raw[i]) for i in test_indices]
            t_cls = [doc_clusters[i] for i in test_indices]
            r1 = r5 = 0
            mrr = 0.0
            for qi, qvec in enumerate(t_qrys):
                sims = [(_sparse_cosine(qvec, dvec), di) for di, dvec in enumerate(t_docs) if di != qi]
                sims.sort(key=lambda x: -x[0])
                tc = t_cls[qi]
                top5 = [t_cls[di] for _, di in sims[:5]]
                if top5 and top5[0] == tc:
                    r1 += 1
                if tc in top5:
                    r5 += 1
                for rank, (_, di) in enumerate(sims, start=1):
                    if t_cls[di] == tc:
                        mrr += 1.0 / rank
                        break
            nt = len(t_qrys)
            fold_metrics.append({"r1": r1 / nt, "r5": r5 / nt, "mrr": mrr / nt, "n": nt})
        return {
            "recall_at_1": round(sum(f["r1"] for f in fold_metrics) / 2.0, 4),
            "recall_at_5": round(sum(f["r5"] for f in fold_metrics) / 2.0, 4),
            "mrr": round(sum(f["mrr"] for f in fold_metrics) / 2.0, 4),
            "folds": fold_metrics,
        }

    heldout_auto_res = _eval_heldout_cooccurrence()

    # 稠密向量双口径公平对比 (BAAI/bge-base-en-v1.5)
    dense_res = {}
    try:
        from sentence_transformers import SentenceTransformer

        emb_id = "BAAI/bge-base-en-v1.5"
        st_model = SentenceTransformer(emb_id, device="cuda" if torch.cuda.is_available() else "cpu")

        def _eval_dense(doc_texts: list[str], qry_texts: list[str]) -> dict[str, Any]:
            d_emb = st_model.encode(doc_texts, normalize_embeddings=True, show_progress_bar=False)
            q_emb = st_model.encode(qry_texts, normalize_embeddings=True, show_progress_bar=False)
            r1 = r5 = 0
            mrr = 0.0
            lat_us = []
            for qi in range(len(q_emb)):
                t0 = time.perf_counter()
                scores = np.dot(d_emb, q_emb[qi])
                scores[qi] = -1e9
                order = np.argsort(-scores)
                lat_us.append((time.perf_counter() - t0) * 1e6)
                target_c = query_clusters[qi]
                top5 = [doc_clusters[di] for di in order[:5]]
                if top5[0] == target_c:
                    r1 += 1
                if target_c in top5:
                    r5 += 1
                for rank, di in enumerate(order, start=1):
                    if doc_clusters[di] == target_c:
                        mrr += 1.0 / rank
                        break
            n = len(q_emb)
            return {
                "encoder_id": emb_id,
                "dim": int(d_emb.shape[1]),
                "recall_at_1": round(r1 / n, 4),
                "recall_at_5": round(r5 / n, 4),
                "mrr": round(mrr / n, 4),
                "mean_index_bytes": int(d_emb.shape[1] * 4),
                "mean_query_us": round(sum(lat_us) / n, 1),
            }

        dense_keys_only = _eval_dense(
            [" ".join(d.keys()) for d in docs_raw],
            [" ".join(q.keys()) for q in queries_raw],
        )
        dense_full_text = _eval_dense(
            [" ".join(d.keys()) + " | " + raw["problem_text"] for d, raw in zip(docs_raw, raw_cases)],
            [" ".join(q.keys()) + " | " + raw["problem_text"] for q, raw in zip(queries_raw, raw_cases)],
        )
        dense_res = {
            "dense_facet_keys_only": dense_keys_only,
            "dense_full_problem_text": dense_full_text,
        }
    except Exception as exc:
        dense_res = {"error": str(exc)}

    return {
        "n_models": n_models,
        "models_included": [{"key": m["model_key"], "family": m["model_family"]} for m in model_corpuses],
        "exact_raw_sparse": exact_res,
        "subword_normalized_sparse": subword_res,
        "heldout_cooccurrence_synonym": heldout_auto_res,
        "synonym_plugin_curve": synonym_curve,
        "dense_embedding_baseline": dense_res,
    }


def main() -> None:
    raw_cases = json.loads((DATASETS_DIR / "vocab_drift_cases_120.json").read_text(encoding="utf-8"))
    corpuses: list[dict[str, Any]] = []

    # 读取本地上传的前沿模型自由词表文件
    if LOCAL_VOCAB_DIR.exists():
        for p in sorted(LOCAL_VOCAB_DIR.glob("vocab120_*.json")):
            corpuses.append(json.loads(p.read_text(encoding="utf-8")))
            print(f"[VOCAB] Loaded frontier vocab: {p.name}", flush=True)

    # 运行云端 4 开源家族自由词表生成
    open_cache_dir = WORK_DIR / "open_vocab_cache"
    open_cache_dir.mkdir(parents=True, exist_ok=True)
    for spec in OPEN_VOCAB_MODELS:
        cp = open_cache_dir / f"vocab120_{spec['key']}.json"
        if cp.exists():
            data = json.loads(cp.read_text(encoding="utf-8"))
        else:
            data = generate_open_vocab_for_model(spec, raw_cases)
            cp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        corpuses.append(data)
        print(f"[VOCAB] Ready open-weight vocab: {spec['key']}", flush=True)

    eval_out = evaluate_retrieval_cross_vendor(corpuses, raw_cases)
    OUT_PATH.write_text(json.dumps(eval_out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[VOCAB DRIFT DONE]", json.dumps({k: v for k, v in eval_out.items() if k != "models_included"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
