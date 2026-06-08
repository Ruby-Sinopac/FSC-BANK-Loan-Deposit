"""ASP.NET WebForms 連線輔助工具。

survey.banking.gov.tw 是傳統的 ASP.NET WebForms 網站，每一次與伺服器互動
（例如展開樹狀節點、送出查詢條件）都是一個 postback：瀏覽器會把整個 <form>
的隱藏欄位（__VIEWSTATE、__EVENTVALIDATION 等）連同 __EVENTTARGET /
__EVENTARGUMENT 一起 POST 回去。

這個模組封裝了該行為：
  * 自動在每次 GET / POST 後擷取頁面上的隱藏狀態欄位。
  * 提供 doPostBack() 模擬 JavaScript 的 __doPostBack(target, argument)。
"""

from __future__ import annotations

import time
import logging
from dataclasses import dataclass, field
from typing import Optional

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

# ASP.NET WebForms 常見的隱藏狀態欄位，postback 時需原封不動帶回去。
_STATE_FIELDS = (
    "__VIEWSTATE",
    "__VIEWSTATEGENERATOR",
    "__VIEWSTATEENCRYPTED",
    "__EVENTVALIDATION",
    "__PREVIOUSPAGE",
    "__LASTFOCUS",
    "__SCROLLPOSITIONX",
    "__SCROLLPOSITIONY",
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}


@dataclass
class AspNetSession:
    """維護單一瀏覽 session 的 ASP.NET 狀態。"""

    base_url: str = "https://survey.banking.gov.tw/statis/"
    delay: float = 1.0          # 每次請求之間的禮貌延遲（秒）
    timeout: int = 30
    max_retries: int = 4
    session: requests.Session = field(default_factory=requests.Session)
    _state: dict[str, str] = field(default_factory=dict)
    last_html: str = ""
    last_url: str = ""

    def __post_init__(self) -> None:
        self.session.headers.update(DEFAULT_HEADERS)

    # ------------------------------------------------------------------ #
    # 內部工具
    # ------------------------------------------------------------------ #
    def _capture_state(self, html: str) -> None:
        """從回應 HTML 擷取 __VIEWSTATE 等隱藏欄位，供下一次 postback 使用。"""
        soup = BeautifulSoup(html, "lxml")
        for name in _STATE_FIELDS:
            el = soup.find("input", {"name": name})
            if el is not None:
                self._state[name] = el.get("value", "")

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        """帶指數退避重試的請求。"""
        backoff = 2.0
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.request(
                    method, url, timeout=self.timeout, **kwargs
                )
                resp.raise_for_status()
                # 該網站使用 Big5 / UTF-8 混用，讓 requests 自行偵測編碼
                if resp.encoding is None or resp.encoding.lower() == "iso-8859-1":
                    resp.encoding = resp.apparent_encoding
                self.last_html = resp.text
                self.last_url = resp.url
                self._capture_state(resp.text)
                if self.delay:
                    time.sleep(self.delay)
                return resp
            except requests.RequestException as exc:  # 含逾時、連線錯誤、5xx
                last_exc = exc
                log.warning(
                    "請求失敗 (%s/%s) %s %s：%s",
                    attempt, self.max_retries, method, url, exc,
                )
                if attempt < self.max_retries:
                    time.sleep(backoff)
                    backoff *= 2
        assert last_exc is not None
        raise last_exc

    def _abs(self, url: str) -> str:
        if url.startswith("http"):
            return url
        return requests.compat.urljoin(self.base_url, url)

    # ------------------------------------------------------------------ #
    # 對外 API
    # ------------------------------------------------------------------ #
    def get(self, url: str) -> requests.Response:
        """GET 一個頁面，並擷取其 ASP.NET 狀態。"""
        full = self._abs(url)
        log.info("GET %s", full)
        return self._request("GET", full)

    def doPostBack(
        self,
        event_target: str,
        event_argument: str = "",
        extra: Optional[dict[str, str]] = None,
        url: Optional[str] = None,
    ) -> requests.Response:
        """模擬瀏覽器的 __doPostBack(eventTarget, eventArgument)。

        參數
        ----
        event_target / event_argument:
            對應 JavaScript 中 __doPostBack('target','argument') 的兩個引數。
            可從頁面上的 href="javascript:__doPostBack('...','...')" 解析取得。
        extra:
            其他要一併送出的表單欄位（例如查詢條件下拉選單的值）。
        url:
            postback 的目標 URL（即表單的 action）。預設沿用上一次造訪的頁面。
        """
        target_url = self._abs(url) if url else self.last_url
        if not target_url:
            raise RuntimeError("尚未造訪任何頁面，無法執行 postback；請先呼叫 get()。")

        data = dict(self._state)
        data["__EVENTTARGET"] = event_target
        data["__EVENTARGUMENT"] = event_argument
        if extra:
            data.update(extra)

        log.info("POSTBACK target=%r argument=%r -> %s",
                 event_target, event_argument, target_url)
        return self._request(
            "POST",
            target_url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    def submit_form(
        self,
        form_values: dict[str, str],
        url: Optional[str] = None,
    ) -> requests.Response:
        """送出一般表單（在已擷取的狀態欄位之上加入指定的查詢值）。"""
        target_url = self._abs(url) if url else self.last_url
        data = dict(self._state)
        data.update(form_values)
        log.info("SUBMIT FORM -> %s (%s 個欄位)", target_url, len(data))
        return self._request("POST", target_url, data=data)
