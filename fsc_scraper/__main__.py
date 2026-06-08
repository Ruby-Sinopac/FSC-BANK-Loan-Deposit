"""命令列進入點。

用法：
  python -m fsc_scraper discover            # 探勘網站結構（先跑這個）
  python -m fsc_scraper crawl               # 抓取存款/放款報表
  python -m fsc_scraper discover --url ...  # 指定起始網址（例如某個 frame 子頁）
"""

from __future__ import annotations

import sys
import logging
import argparse
from pathlib import Path

from .aspnet import AspNetSession
from . import discover as discover_mod
from . import crawl as crawl_mod

DEFAULT_URL = "https://survey.banking.gov.tw/statis/webMain.aspx?k=defjsp"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fsc_scraper",
        description="FSC 銀行局金融統計（存款 / 放款）爬蟲",
    )
    parser.add_argument(
        "command", choices=["discover", "crawl"],
        help="discover=探勘結構；crawl=抓取資料",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="起始網址")
    parser.add_argument("--out", default="output", help="輸出資料夾")
    parser.add_argument(
        "--format", default="csv,xlsx",
        help="輸出格式，逗號分隔：csv,xlsx,json（僅 crawl 使用）",
    )
    parser.add_argument("--delay", type=float, default=1.0,
                        help="每次請求間的延遲秒數（禮貌爬取）")
    parser.add_argument("--no-auto-submit", action="store_true",
                        help="進入查詢頁後不自動送出預設條件")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    out_dir = Path(args.out)
    session = AspNetSession(delay=args.delay)

    if args.command == "discover":
        discover_mod.discover(args.url, out_dir, session=session)
        return 0

    formats = tuple(f.strip() for f in args.format.split(",") if f.strip())
    results = crawl_mod.crawl(
        args.url, out_dir, formats=formats, session=session,
        auto_submit=not args.no_auto_submit,
    )
    print("\n===== 抓取結果 =====")
    ok = sum(1 for r in results if r.get("tables"))
    for r in results:
        if r.get("error"):
            print(f"  ✗ {r['node']}：{r['error']}")
        elif r.get("tables"):
            print(f"  ✓ {r['node']}：{r['tables']} 個表格")
        else:
            print(f"  - {r['node']}：{r.get('note', '無資料')}")
    print(f"\n成功 {ok}/{len(results)} 個節點，輸出於 {out_dir}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
