"""網站結構探勘工具。

因為開發環境（雲端沙箱）的網路白名單擋住了 survey.banking.gov.tw，無法在此
直接檢視頁面，所以先用這個模組在「能連到網站的環境」（你的本機）把實際的頁面
結構抓下來：
  * 所有超連結與 javascript:__doPostBack(...) 目標
  * 所有 <frame> / <iframe>
  * 所有 <form> 及其隱藏 / 可填欄位
  * 含「存款」「放款」字樣的節點

把產生的 discovery_report.json / 原始 HTML 回貼或 commit 上來，即可據以精準
完成第二階段的抓取邏輯。
"""

from __future__ import annotations

import re
import json
import logging
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

from bs4 import BeautifulSoup

from .aspnet import AspNetSession

log = logging.getLogger(__name__)

# 解析 href="javascript:__doPostBack('target','argument')"
_DOPOSTBACK_RE = re.compile(
    r"__doPostBack\(\s*['\"]([^'\"]*)['\"]\s*,\s*['\"]([^'\"]*)['\"]\s*\)"
)

KEYWORDS = ("存款", "放款", "授信", "存放")


def _qs(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def discover(start_url: str, out_dir: Path, session: AspNetSession | None = None) -> dict:
    """抓取 start_url 並輸出結構報告。"""
    session = session or AspNetSession()
    out_dir.mkdir(parents=True, exist_ok=True)

    resp = session.get(start_url)
    html = resp.text
    base = resp.url

    raw_path = out_dir / "entry_page.html"
    raw_path.write_text(html, encoding="utf-8")
    log.info("已將原始 HTML 存到 %s", raw_path)

    soup = BeautifulSoup(html, "lxml")

    # 1) frame / iframe ------------------------------------------------- #
    frames = []
    for tag in soup.find_all(["frame", "iframe"]):
        src = tag.get("src")
        if src:
            frames.append({"name": tag.get("name"), "src": urljoin(base, src)})

    # 2) 連結與 postback 目標 ------------------------------------------- #
    links, postbacks = [], []
    for a in soup.find_all("a"):
        text = a.get_text(strip=True)
        href = a.get("href", "") or ""
        onclick = a.get("onclick", "") or ""
        is_kw = any(k in text for k in KEYWORDS)

        m = _DOPOSTBACK_RE.search(href) or _DOPOSTBACK_RE.search(onclick)
        if m:
            postbacks.append({
                "text": text,
                "event_target": m.group(1),
                "event_argument": m.group(2),
                "keyword": is_kw,
            })
        elif href and not href.lower().startswith("javascript:"):
            full = urljoin(base, href)
            links.append({
                "text": text,
                "href": full,
                "query": _qs(full),
                "keyword": is_kw,
            })

    # 3) 表單 ----------------------------------------------------------- #
    forms = []
    for form in soup.find_all("form"):
        fields = []
        for inp in form.find_all(["input", "select", "textarea"]):
            fields.append({
                "tag": inp.name,
                "name": inp.get("name"),
                "type": inp.get("type"),
                "value": (inp.get("value") or "")[:80],
            })
        forms.append({
            "id": form.get("id"),
            "name": form.get("name"),
            "action": urljoin(base, form.get("action", "")),
            "method": (form.get("method") or "get").lower(),
            "fields": fields,
        })

    # 4) 含關鍵字的節點摘要 --------------------------------------------- #
    keyword_hits = sorted(
        {l["text"] for l in links if l["keyword"]}
        | {p["text"] for p in postbacks if p["keyword"]}
    )

    report = {
        "start_url": start_url,
        "final_url": base,
        "title": (soup.title.string if soup.title else None),
        "frames": frames,
        "links_total": len(links),
        "postbacks_total": len(postbacks),
        "keyword_hits": keyword_hits,
        "deposit_loan_links": [l for l in links if l["keyword"]],
        "deposit_loan_postbacks": [p for p in postbacks if p["keyword"]],
        "all_links": links,
        "all_postbacks": postbacks,
        "forms": forms,
    }

    report_path = out_dir / "discovery_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info("已將結構報告存到 %s", report_path)

    # 簡短摘要印到 console
    print("\n===== 探勘摘要 =====")
    print(f"標題          : {report['title']}")
    print(f"最終網址      : {report['final_url']}")
    print(f"frame/iframe  : {len(frames)}")
    print(f"連結數        : {report['links_total']}")
    print(f"postback 數   : {report['postbacks_total']}")
    print(f"存款/放款節點 : {len(keyword_hits)}")
    for kw in keyword_hits:
        print(f"   - {kw}")
    print(f"\n詳細內容 → {report_path}")
    print(f"原始 HTML → {raw_path}")
    if frames:
        print("\n注意：頁面包含 frame/iframe，真正的樹狀選單可能在子頁面裡，")
        print("可對下列 frame src 再各跑一次 discover：")
        for f in frames:
            print(f"   - {f['src']}")

    return report
