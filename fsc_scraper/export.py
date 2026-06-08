"""把抓到的統計表格輸出成 CSV / Excel / JSON。"""

from __future__ import annotations

import re
import json
import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)


def _safe_name(name: str, maxlen: int = 80) -> str:
    """把報表名稱轉成合法檔名 / 工作表名。"""
    name = re.sub(r"[\\/:*?\"<>|\[\]]+", "_", name).strip("_ ")
    return (name or "report")[:maxlen]


def save_tables(
    tables: list[pd.DataFrame],
    name: str,
    out_dir: Path,
    formats: tuple[str, ...] = ("csv", "xlsx"),
    meta: dict | None = None,
) -> list[Path]:
    """將同一份報表的多個表格輸出成指定格式，回傳產生的檔案路徑。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = _safe_name(name)
    written: list[Path] = []

    if "csv" in formats:
        for i, df in enumerate(tables):
            suffix = f"_{i+1}" if len(tables) > 1 else ""
            path = out_dir / f"{base}{suffix}.csv"
            df.to_csv(path, index=False, encoding="utf-8-sig")  # 含 BOM，Excel 不亂碼
            written.append(path)

    if "xlsx" in formats:
        path = out_dir / f"{base}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            for i, df in enumerate(tables):
                sheet = _safe_name(f"{base}_{i+1}" if len(tables) > 1 else base, 31)
                df.to_excel(xw, sheet_name=sheet, index=False)
        written.append(path)

    if "json" in formats:
        path = out_dir / f"{base}.json"
        payload = {
            "name": name,
            "meta": meta or {},
            "tables": [df.to_dict(orient="records") for df in tables],
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        written.append(path)

    for p in written:
        log.info("已輸出 %s", p)
    return written
