"""抓取「存款」「放款」相關報表。

⚠️ 重要：此模組的抓取流程是依據 ASP.NET WebForms 統計查詢網站的「常見」結構
所寫的「最佳推測」版本。由於開發環境無法連到 survey.banking.gov.tw，尚未對實際
頁面驗證過。請先跑 `python -m fsc_scraper discover`，把 discovery_report.json
的內容對照下方標了 # TODO 的選擇器後再調整。

典型流程：
  1. 進入網站 → 解析左側樹狀選單，找出「存款」「放款」分類底下的報表節點。
  2. 點擊報表節點 → 進入「查詢條件設定」頁。
  3. 設定條件（期間、項目…）→ 送出。
  4. 結果頁是 HTML 表格 → 用 pandas.read_html 解析後輸出。
"""

from __future__ import annotations

import re
import logging
from pathlib import Path
from io import StringIO
from urllib.parse import urljoin, urlparse, parse_qs

import pandas as pd
from bs4 import BeautifulSoup

from .aspnet import AspNetSession
from .export import save_tables

log = logging.getLogger(__name__)

KEYWORDS = ("存款", "放款", "授信", "存放")
_DOPOSTBACK_RE = re.compile(
    r"__doPostBack\(\s*['\"]([^'\"]*)['\"]\s*,\s*['\"]([^'\"]*)['\"]\s*\)"
)


def find_report_nodes(html: str, base_url: str) -> list[dict]:
    """從頁面找出與存款/放款相關的報表節點。

    回傳每個節點的識別資訊：可能是一般連結（href + query），
    或 ASP.NET 的 postback（event_target / event_argument）。
    """
    soup = BeautifulSoup(html, "lxml")
    nodes: list[dict] = []

    # TODO: 確認樹狀選單真正的容器。常見可能是 id 含 'tree' 的 <div>/<table>，
    #       或一個獨立的 frame。先掃全頁所有 <a>，再用關鍵字過濾。
    for a in soup.find_all("a"):
        text = a.get_text(strip=True)
        if not any(k in text for k in KEYWORDS):
            continue
        href = a.get("href", "") or ""
        onclick = a.get("onclick", "") or ""

        m = _DOPOSTBACK_RE.search(href) or _DOPOSTBACK_RE.search(onclick)
        if m:
            nodes.append({
                "text": text,
                "kind": "postback",
                "event_target": m.group(1),
                "event_argument": m.group(2),
            })
        elif href and not href.lower().startswith("javascript:"):
            full = urljoin(base_url, href)
            nodes.append({
                "text": text,
                "kind": "link",
                "url": full,
                "query": {k: v[0] for k, v in parse_qs(urlparse(full).query).items()},
            })
    return nodes


def parse_result_tables(html: str) -> list[pd.DataFrame]:
    """從結果頁解析 HTML 表格。"""
    try:
        # 用 StringIO 包起來避免 pandas 對字串路徑的 FutureWarning
        tables = pd.read_html(StringIO(html))
    except ValueError:
        return []  # 頁面中沒有可解析的 <table>
    # 過濾掉純版面用的小表格（欄列太少）
    return [t for t in tables if t.shape[0] >= 2 and t.shape[1] >= 2]


def crawl(
    start_url: str,
    out_dir: Path,
    formats: tuple[str, ...] = ("csv", "xlsx"),
    session: AspNetSession | None = None,
    auto_submit: bool = True,
) -> list[dict]:
    """主流程：找節點 → 取結果 → 輸出。回傳每個節點的處理結果摘要。"""
    session = session or AspNetSession()
    out_dir.mkdir(parents=True, exist_ok=True)

    resp = session.get(start_url)
    nodes = find_report_nodes(resp.text, resp.url)
    log.info("找到 %d 個存款/放款相關節點", len(nodes))
    if not nodes:
        log.warning(
            "沒有在進入頁找到節點。樹狀選單很可能在 frame/iframe 子頁，"
            "或需要先 postback 展開。請參考 discover 報告調整 find_report_nodes()。"
        )

    results: list[dict] = []
    for node in nodes:
        label = node["text"]
        log.info("處理節點：%s", label)
        try:
            if node["kind"] == "link":
                page = session.get(node["url"])
            else:
                page = session.doPostBack(
                    node["event_target"], node["event_argument"]
                )

            # 進入查詢條件頁後，若有 form 就送出（取預設/全部條件）。
            html = page.text
            if auto_submit and _looks_like_query_form(html):
                html = _submit_default_query(session, html).text

            tables = parse_result_tables(html)
            if tables:
                written = save_tables(tables, label, out_dir, formats,
                                      meta={"source_url": session.last_url})
                results.append({"node": label, "tables": len(tables),
                                "files": [str(p) for p in written]})
            else:
                results.append({"node": label, "tables": 0, "files": [],
                                "note": "結果頁未解析到表格"})
        except Exception as exc:  # noqa: BLE001 — 單一節點失敗不應中斷整批
            log.exception("處理節點 %s 失敗：%s", label, exc)
            results.append({"node": label, "error": str(exc)})

    return results


def _looks_like_query_form(html: str) -> bool:
    """粗略判斷頁面是否為查詢條件設定頁（含送出鈕的表單）。"""
    soup = BeautifulSoup(html, "lxml")
    for inp in soup.find_all("input"):
        if inp.get("type") in ("submit", "image", "button"):
            return True
    return bool(soup.find("select"))  # 有下拉條件通常代表查詢頁


def _submit_default_query(session: AspNetSession, html: str):
    """在查詢條件頁送出預設條件。

    TODO: 依實際頁面調整。這裡的策略是：
      * 保留所有 <select> 目前選定的 option（即網站預設值）。
      * 觸發第一個送出按鈕。
    若需要「查全部期間 / 全部項目」，請在這裡覆寫對應欄位的值。
    """
    soup = BeautifulSoup(html, "lxml")
    values: dict[str, str] = {}

    for sel in soup.find_all("select"):
        name = sel.get("name")
        if not name:
            continue
        opt = sel.find("option", selected=True) or sel.find("option")
        if opt is not None:
            values[name] = opt.get("value", opt.get_text(strip=True))

    for inp in soup.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "text").lower()
        if itype in ("text", "hidden"):
            values.setdefault(name, inp.get("value", ""))
        elif itype in ("radio", "checkbox") and inp.has_attr("checked"):
            values[name] = inp.get("value", "on")

    # 帶上第一個送出按鈕的 name/value（ASP.NET 用它判斷觸發了哪顆按鈕）
    submit = soup.find("input", {"type": ["submit", "image"]})
    if submit and submit.get("name"):
        values[submit["name"]] = submit.get("value", "查詢")

    return session.submit_form(values)
