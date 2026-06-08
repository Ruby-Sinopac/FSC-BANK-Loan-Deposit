# FSC-BANK-Loan-Deposit

抓取**金管會銀行局「金融統計資料庫動態查詢系統」**（<https://survey.banking.gov.tw/statis/webMain.aspx?k=defjsp>）
左側樹狀選單中**存款、放款**相關統計資料的爬蟲工具。

---

## ⚠️ 重要：開發環境的網路限制

這支爬蟲是在 Claude Code 的雲端執行環境中開發的，而該環境的**網路白名單擋住了
`survey.banking.gov.tw`**（實測回傳 `403 host_not_allowed`，`github.com`、`pypi.org`
則可正常連線）。

因此：

- 程式中與 ASP.NET WebForms 互動（樹狀展開、查詢條件 postback）的部分，是依據這類
  政府統計查詢網站的**常見結構所寫的「最佳推測」版本，尚未對實際頁面驗證過**。
- 解析、輸出等不依賴網路的邏輯，已用合成 HTML 做過離線單元測試。
- **請在你的本機（網路可連到該網站）執行**，並依下方流程校正抓取邏輯。

> 若希望我在雲端環境直接驗證，請把 `survey.banking.gov.tw` 加入該 web 環境的網路
> 允許清單（或改用無限制的網路政策），再重跑一次 session。
> 參考：<https://code.claude.com/docs/en/claude-code-on-the-web>

---

## 安裝

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 使用方式

建議**兩階段**進行：

### 第 1 階段　探勘網站結構（先跑這個）

```bash
python -m fsc_scraper discover
```

它會：

- 把進入頁原始 HTML 存到 `output/entry_page.html`
- 把結構分析存到 `output/discovery_report.json`，內容包含：
  - 所有 `frame` / `iframe`（此類網站的樹狀選單常放在子框架裡）
  - 所有連結與 `javascript:__doPostBack(...)` 目標
  - 所有表單及其欄位
  - 含「存款 / 放款 / 授信 / 存放」字樣的節點清單

若進入頁包含 frame，console 會提示子頁網址，可再對子頁探勘：

```bash
python -m fsc_scraper discover --url "https://survey.banking.gov.tw/statis/<子頁網址>"
```

> 把 `discovery_report.json` 回貼或 commit 上來，我就能據以**精準完成抓取邏輯**。

### 第 2 階段　抓取存款 / 放款報表

```bash
python -m fsc_scraper crawl --format csv,xlsx
```

流程：找出存款/放款節點 → 進入查詢條件頁 → 送出預設條件 → 解析結果表格 → 輸出到 `output/`。

常用參數：

| 參數 | 說明 | 預設 |
|------|------|------|
| `--url` | 起始網址 | 系統進入頁 |
| `--out` | 輸出資料夾 | `output` |
| `--format` | `csv` / `xlsx` / `json`，逗號分隔 | `csv,xlsx` |
| `--delay` | 每次請求間延遲秒數（禮貌爬取） | `1.0` |
| `--no-auto-submit` | 進查詢頁後不自動送出 | 關閉 |
| `-v` | 詳細 log | 關閉 |

## 專案結構

```
fsc_scraper/
├── __main__.py   # CLI 進入點（discover / crawl）
├── aspnet.py     # ASP.NET WebForms session：自動處理 __VIEWSTATE 等 postback
├── discover.py   # 第 1 階段：探勘頁面結構
├── crawl.py      # 第 2 階段：抓取存款/放款報表
└── export.py     # 輸出 CSV / Excel / JSON
```

## 需要依實際頁面校正的地方（程式中標 `# TODO`）

ASP.NET 查詢網站的細節高度依賴實際 HTML，下列三處最可能需要依
`discovery_report.json` 調整：

1. **`crawl.find_report_nodes()`** — 樹狀選單真正的容器、節點如何展開
   （直接連結？postback？或在 frame 子頁）。
2. **`crawl._submit_default_query()`** — 查詢條件頁要送哪些欄位、按鈕的 `name`，
   以及若要「查全部期間／全部項目」時各欄位該帶的值。
3. **`crawl.parse_result_tables()`** — 結果頁表格的版面（多半 `pandas.read_html`
   即可，必要時再加表頭/合併儲存格處理）。

## 注意事項

- 此為公開統計資料；請遵守網站使用規範，保留 `--delay` 做禮貌爬取，勿高頻請求。
- `output/` 下的下載與產出檔已被 `.gitignore` 排除，不會進版控。
