#!/usr/bin/env python3
"""
HumanWire Universe — 文献零幻觉自动化核验脚本 (audit_citations.py)

功能：
1. 解析 BibTeX 文件（零外部解析库依赖，仅用 Python 3.12 标准库）。
2. 校验每条文献的必填字段完整性（author, title, year 及类型专属字段与外部锚点）。
3. 针对含 doi 的条目调用 CrossRef API（必要时回退 DataCite API）实时比对标题、年份与首作者。
4. 针对含 arXiv eprint 的条目调用 arXiv Atom API 批量校验标题、年份与首作者。
5. 针对仅含 url 的标准规范/技术报告条目校验 HTTP 可达性，拒绝 4xx/5xx 与错误页。
6. 输出清晰统计报告；若存在任何未核实或格式缺失条目，返回非零退出码（1）。
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import requests

USER_AGENT = "HumanWire-Citation-Auditor/1.0 (mailto:dangiakodi@gmail.com)"
CROSSREF_API = "https://api.crossref.org/works/{doi}"
DATACITE_API = "https://api.datacite.org/dois/{doi}"
ARXIV_API = "https://export.arxiv.org/api/query"

REQUIRED_BY_TYPE: Dict[str, Tuple[str, ...]] = {
    "article": ("author", "title", "journal", "year"),
    "inproceedings": ("author", "title", "booktitle", "year"),
    "conference": ("author", "title", "booktitle", "year"),
    "incollection": ("author", "title", "booktitle", "year"),
    "techreport": ("author", "title", "institution", "year"),
    "book": ("author", "title", "publisher", "year"),
    "misc": ("author", "title", "year"),
}


@dataclass
class BibEntry:
    entry_type: str
    key: str
    fields: Dict[str, str] = field(default_factory=dict)
    line: int = 1


@dataclass
class AuditResult:
    key: str
    entry_type: str
    anchor: str
    passed: bool
    source: str
    detail: str


def _strip_outer_delimiters(raw: str) -> str:
    s = raw.strip()
    while len(s) >= 2 and ((s[0] == "{" and s[-1] == "}") or (s[0] == '"' and s[-1] == '"')):
        # 仅当首尾括号成对匹配时才剥离
        if s[0] == "{":
            depth = 0
            matched = True
            for idx, ch in enumerate(s):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0 and idx != len(s) - 1:
                        matched = False
                        break
            if not matched:
                break
        s = s[1:-1].strip()
    return re.sub(r"\s+", " ", s).strip()


def _clean_latex(text: str) -> str:
    s = unicodedata.normalize("NFKD", text)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("\\&", " and ").replace("~", " ").replace("---", " ").replace("--", " ")
    s = re.sub(r"\\[a-zA-Z]+\s*", "", s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def _norm_title(text: str) -> str:
    s = _clean_latex(text).lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _title_similarity(a: str, b: str) -> float:
    na, nb = _norm_title(a), _norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(na.split()), set(nb.split())
    jaccard = len(ta & tb) / max(len(ta | tb), 1)
    return max(seq_ratio, jaccard)


def _extract_first_surname(author_field: str) -> str:
    cleaned = _clean_latex(author_field)
    first_author = re.split(r"\s+and\s+", cleaned, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    if "," in first_author:
        surname = first_author.split(",", 1)[0].strip()
    else:
        tokens = first_author.split()
        surname = tokens[-1] if tokens else ""
    return re.sub(r"[^a-z0-9]", "", surname.lower())


def parse_bibtex(text: str) -> List[BibEntry]:
    """解析 BibTeX 文本，保留所有词条并支持嵌套花括号与多行字段。"""
    entries: List[BibEntry] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if ch == "%":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch != "@":
            i += 1
            continue

        line_no = text.count("\n", 0, i) + 1
        i += 1
        m = re.match(r"([A-Za-z]+)\s*([{(])", text[i:])
        if not m:
            continue
        entry_type = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        i += m.end()

        # 跳过 @comment / @preamble / @string
        depth = 1
        body_start = i
        in_quote = False
        while i < n and depth > 0:
            c = text[i]
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"' and depth == 1:
                in_quote = not in_quote
            elif not in_quote:
                if c == open_ch:
                    depth += 1
                elif c == close_ch:
                    depth -= 1
            i += 1
        body = text[body_start : i - 1].strip()
        if entry_type in {"comment", "preamble", "string"}:
            continue

        comma_idx = body.find(",")
        if comma_idx == -1:
            entries.append(BibEntry(entry_type=entry_type, key=body.strip(), line=line_no))
            continue

        key = body[:comma_idx].strip()
        rest = body[comma_idx + 1 :]
        fields: Dict[str, str] = {}

        j = 0
        m_len = len(rest)
        while j < m_len:
            while j < m_len and rest[j] in " \t\r\n,":
                j += 1
            if j >= m_len:
                break
            fm = re.match(r"([A-Za-z0-9_\-]+)\s*=\s*", rest[j:])
            if not fm:
                break
            fname = fm.group(1).lower()
            j += fm.end()
            if j >= m_len:
                break

            val_start = j
            if rest[j] == "{":
                b_depth = 0
                while j < m_len:
                    if rest[j] == "\\" and j + 1 < m_len:
                        j += 2
                        continue
                    if rest[j] == "{":
                        b_depth += 1
                    elif rest[j] == "}":
                        b_depth -= 1
                        if b_depth == 0:
                            j += 1
                            break
                    j += 1
            elif rest[j] == '"':
                j += 1
                while j < m_len:
                    if rest[j] == "\\" and j + 1 < m_len:
                        j += 2
                        continue
                    if rest[j] == '"':
                        j += 1
                        break
                    j += 1
            else:
                while j < m_len and rest[j] not in ",\r\n":
                    j += 1

            raw_val = rest[val_start:j].strip()
            fields[fname] = _strip_outer_delimiters(raw_val)

        entries.append(BibEntry(entry_type=entry_type, key=key, fields=fields, line=line_no))

    return entries


def check_required_fields(entry: BibEntry) -> Optional[str]:
    req = REQUIRED_BY_TYPE.get(entry.entry_type, ("author", "title", "year"))
    missing = [f for f in req if not entry.fields.get(f)]
    if missing:
        return f"缺少必填字段: {', '.join(missing)}"

    year_val = entry.fields.get("year", "")
    if not re.fullmatch(r"\d{4}", year_val):
        return f"年份格式非法: {year_val!r}"

    has_anchor = any(entry.fields.get(k) for k in ("doi", "eprint", "url"))
    if not has_anchor:
        return "缺少可核验外部锚点 (doi / eprint / url)"

    if entry.entry_type == "misc":
        has_locator = any(entry.fields.get(k) for k in ("url", "howpublished", "eprint", "doi"))
        if not has_locator:
            return "@misc 条目缺少定位信息 (url/howpublished/eprint/doi)"

    return None


def _request_with_retry(
    session: requests.Session,
    url: str,
    params: Optional[Dict[str, str]] = None,
    timeout: int = 20,
    retries: int = 2,
) -> requests.Response:
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, params=params, timeout=timeout, allow_redirects=True)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.2 * (attempt + 1))
                continue
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(1.2 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def verify_doi(session: requests.Session, entry: BibEntry, timeout: int) -> AuditResult:
    doi = entry.fields["doi"].strip()
    try:
        resp = _request_with_retry(session, CROSSREF_API.format(doi=doi), timeout=timeout)
    except requests.RequestException as exc:
        return AuditResult(entry.key, entry.entry_type, f"doi:{doi}", False, "CrossRef", f"网络请求异常: {exc}")

    if resp.status_code == 404 and doi.lower().startswith("10.5281/zenodo."):
        return _verify_datacite(session, entry, doi, timeout)

    if resp.status_code != 200:
        return AuditResult(entry.key, entry.entry_type, f"doi:{doi}", False, "CrossRef", f"HTTP {resp.status_code}")

    msg = resp.json().get("message", {})
    raw_titles = msg.get("title") or []
    raw_subtitles = msg.get("subtitle") or []
    remote_title = raw_titles[0] if raw_titles else ""
    if raw_subtitles and raw_subtitles[0]:
        remote_title = f"{remote_title}: {raw_subtitles[0]}"

    sim = _title_similarity(entry.fields["title"], remote_title)
    if sim < 0.82:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"doi:{doi}",
            False,
            "CrossRef",
            f"标题不匹配 (相似度={sim:.2f}, 远端={remote_title!r})",
        )

    remote_years: Set[int] = set()
    for yk in ("published-print", "published-online", "issued", "created"):
        part = msg.get(yk, {}).get("date-parts")
        if part and part[0] and isinstance(part[0][0], int):
            remote_years.add(part[0][0])

    local_year = int(entry.fields["year"])
    if remote_years and local_year not in remote_years:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"doi:{doi}",
            False,
            "CrossRef",
            f"年份不一致 (本地={local_year}, 远端={sorted(remote_years)})",
        )

    remote_authors = [
        re.sub(r"[^a-z0-9]", "", _clean_latex(a.get("family", "")).lower())
        for a in msg.get("author", [])
        if a.get("family")
    ]
    local_surname = _extract_first_surname(entry.fields["author"])
    if remote_authors and local_surname and local_surname not in remote_authors:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"doi:{doi}",
            False,
            "CrossRef",
            f"第一作者姓氏不匹配 (本地={local_surname!r}, 远端={remote_authors[:4]})",
        )

    return AuditResult(
        entry.key,
        entry.entry_type,
        f"doi:{doi}",
        True,
        "CrossRef",
        f"匹配通过 (标题相似度={sim:.2f}, 年份={local_year})",
    )


def _verify_datacite(session: requests.Session, entry: BibEntry, doi: str, timeout: int) -> AuditResult:
    try:
        resp = _request_with_retry(session, DATACITE_API.format(doi=doi), timeout=timeout)
    except requests.RequestException as exc:
        return AuditResult(entry.key, entry.entry_type, f"doi:{doi}", False, "DataCite", f"网络请求异常: {exc}")

    if resp.status_code != 200:
        return AuditResult(entry.key, entry.entry_type, f"doi:{doi}", False, "DataCite", f"HTTP {resp.status_code}")

    attrs = resp.json().get("data", {}).get("attributes", {})
    titles = attrs.get("titles") or []
    remote_title = titles[0].get("title", "") if titles else ""
    sim = _title_similarity(entry.fields["title"], remote_title)
    pub_year = attrs.get("publicationYear")
    local_year = int(entry.fields["year"])
    if sim < 0.80:
        return AuditResult(
            entry.key, entry.entry_type, f"doi:{doi}", False, "DataCite", f"标题不匹配 (相似度={sim:.2f})"
        )
    if pub_year and int(pub_year) != local_year:
        return AuditResult(
            entry.key, entry.entry_type, f"doi:{doi}", False, "DataCite", f"年份不一致 ({local_year} != {pub_year})"
        )
    return AuditResult(
        entry.key, entry.entry_type, f"doi:{doi}", True, "DataCite", f"匹配通过 (标题相似度={sim:.2f}, 年份={local_year})"
    )


def fetch_arxiv_batch(session: requests.Session, arxiv_ids: List[str], timeout: int) -> Dict[str, dict]:
    records: Dict[str, dict] = {}
    if not arxiv_ids:
        return records

    chunk_size = 20
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for idx in range(0, len(arxiv_ids), chunk_size):
        chunk = arxiv_ids[idx : idx + chunk_size]
        resp = _request_with_retry(
            session, ARXIV_API, params={"id_list": ",".join(chunk), "max_results": str(len(chunk))}, timeout=timeout
        )
        if resp.status_code != 200:
            raise RuntimeError(f"arXiv API HTTP {resp.status_code}")

        root = ET.fromstring(resp.text)
        for node in root.findall("a:entry", ns):
            raw_id = node.findtext("a:id", "", ns)
            m = re.search(r"arxiv\.org/abs/([^\s/]+)", raw_id)
            if not m:
                continue
            base_id = re.sub(r"v\d+$", "", m.group(1))
            title = " ".join(node.findtext("a:title", "", ns).split())
            pub_str = node.findtext("a:published", "", ns)
            pub_year = int(pub_str[:4]) if len(pub_str) >= 4 and pub_str[:4].isdigit() else None
            authors = [a.findtext("a:name", "", ns) for a in node.findall("a:author", ns)]
            records[base_id] = {"title": title, "year": pub_year, "authors": authors}
    return records


def verify_arxiv(entry: BibEntry, arxiv_records: Dict[str, dict]) -> AuditResult:
    raw_ep = entry.fields["eprint"].strip()
    base_id = re.sub(r"v\d+$", "", raw_ep)
    rec = arxiv_records.get(base_id)
    if not rec:
        return AuditResult(entry.key, entry.entry_type, f"arXiv:{raw_ep}", False, "arXiv", "未在 arXiv API 中检索到该编号")

    sim = _title_similarity(entry.fields["title"], rec["title"])
    if sim < 0.85:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"arXiv:{raw_ep}",
            False,
            "arXiv",
            f"标题不匹配 (相似度={sim:.2f}, 远端={rec['title']!r})",
        )

    local_year = int(entry.fields["year"])
    pub_year = rec["year"]
    # 若标注了会议/期刊正式发表年份，允许比 arXiv 初版提交年份晚 0~1 年（如 NeurIPS/ICLR/AAAI 次年初录用）
    has_venue = bool(entry.fields.get("booktitle") or entry.fields.get("journal"))
    valid_year = (pub_year == local_year) or (has_venue and pub_year is not None and pub_year <= local_year <= pub_year + 1)
    if pub_year is not None and not valid_year:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"arXiv:{raw_ep}",
            False,
            "arXiv",
            f"年份不一致 (本地={local_year}, arXiv首发={pub_year})",
        )

    remote_surnames = [
        re.sub(r"[^a-z0-9]", "", _clean_latex(a).split()[-1].lower())
        for a in rec["authors"]
        if a.strip()
    ]
    local_surname = _extract_first_surname(entry.fields["author"])
    if remote_surnames and local_surname and local_surname not in remote_surnames:
        return AuditResult(
            entry.key,
            entry.entry_type,
            f"arXiv:{raw_ep}",
            False,
            "arXiv",
            f"第一作者姓氏不匹配 (本地={local_surname!r}, 远端={remote_surnames[:4]})",
        )

    return AuditResult(
        entry.key,
        entry.entry_type,
        f"arXiv:{raw_ep}",
        True,
        "arXiv",
        f"匹配通过 (标题相似度={sim:.2f}, 首发={pub_year}, 引用={local_year})",
    )


def verify_url(session: requests.Session, entry: BibEntry, timeout: int) -> AuditResult:
    url = entry.fields["url"].strip()
    try:
        resp = _request_with_retry(session, url, timeout=timeout)
    except requests.RequestException as exc:
        return AuditResult(entry.key, entry.entry_type, url, False, "HTTP", f"访问失败: {exc}")

    if resp.status_code >= 400:
        return AuditResult(entry.key, entry.entry_type, url, False, "HTTP", f"HTTP {resp.status_code}")

    ctype = resp.headers.get("Content-Type", "").lower()
    if "text/html" in ctype:
        head_text = resp.text[:4000]
        m = re.search(r"<title[^>]*>(.*?)</title>", head_text, re.IGNORECASE | re.DOTALL)
        page_title = " ".join(m.group(1).split()) if m else ""
        if page_title.lower().startswith("error"):
            return AuditResult(entry.key, entry.entry_type, url, False, "HTTP", f"页面返回错误标题: {page_title!r}")

    return AuditResult(entry.key, entry.entry_type, url, True, "HTTP", f"HTTP {resp.status_code} 可达")


def audit_bib_file(bib_path: Path, timeout: int = 20) -> Tuple[List[AuditResult], List[str]]:
    raw = bib_path.read_text(encoding="utf-8")
    entries = parse_bibtex(raw)
    errors: List[str] = []
    if not entries:
        return [], ["BibTeX 文件中未解析到任何文献条目"]

    seen_keys: Set[str] = set()
    dup_keys: Set[str] = set()
    for e in entries:
        if e.key in seen_keys:
            dup_keys.add(e.key)
        seen_keys.add(e.key)
    if dup_keys:
        errors.append(f"存在重复 BibTeX key: {', '.join(sorted(dup_keys))}")

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    # 预先批量查询所有 arXiv 条目
    arxiv_ids: List[str] = []
    for e in entries:
        if not e.fields.get("doi") and e.fields.get("eprint"):
            ap = e.fields.get("archiveprefix", "").lower()
            if not ap or ap == "arxiv":
                arxiv_ids.append(re.sub(r"v\d+$", "", e.fields["eprint"].strip()))

    arxiv_records: Dict[str, dict] = {}
    if arxiv_ids:
        try:
            arxiv_records = fetch_arxiv_batch(session, arxiv_ids, timeout=timeout)
        except Exception as exc:
            errors.append(f"arXiv 批量接口请求失败: {exc}")

    results: List[AuditResult] = []
    for e in entries:
        if e.key in dup_keys:
            results.append(AuditResult(e.key, e.entry_type, "-", False, "Schema", "重复 key"))
            continue

        field_err = check_required_fields(e)
        if field_err:
            results.append(AuditResult(e.key, e.entry_type, "-", False, "Schema", field_err))
            continue

        if e.fields.get("doi"):
            results.append(verify_doi(session, e, timeout))
        elif e.fields.get("eprint"):
            results.append(verify_arxiv(e, arxiv_records))
        else:
            results.append(verify_url(session, e, timeout))

    return results, errors


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="HumanWire Universe 自动化 BibTeX 零幻觉核验工具")
    parser.add_argument(
        "bib_file",
        nargs="?",
        default="paper/references.bib",
        help="待核验的 BibTeX 文件路径 (默认: paper/references.bib)",
    )
    parser.add_argument("--timeout", type=int, default=20, help="单次网络请求超时秒数 (默认: 20)")
    args = parser.parse_args(argv)

    bib_path = Path(args.bib_file)
    if not bib_path.is_file():
        print(f"[ERROR] 找不到 BibTeX 文件: {bib_path}", file=sys.stderr)
        return 1

    results, fatal_errors = audit_bib_file(bib_path, timeout=args.timeout)
    for err in fatal_errors:
        print(f"[FATAL] {err}", file=sys.stderr)

    print(f"=== Citation Audit Report: {bib_path} ===")
    for r in results:
        tag = "PASS" if r.passed else "FAIL"
        print(f"[{tag}] {r.key:<28} | {r.source:<8} | {r.anchor:<38} | {r.detail}")

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    print("-" * 96)
    print(f"Total: {total} | Passed: {passed} | Failed: {failed}")

    if fatal_errors or total == 0 or failed > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
