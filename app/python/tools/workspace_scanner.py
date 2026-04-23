"""
workspace_scanner
-----------------
掃描專案資料夾，找出所有 Excel 檔並回傳基本 metadata。
這是 agent「看到這個專案有什麼」的第一個工具。
"""
from pathlib import Path
from datetime import datetime


IGNORE_DIRS = {".venv", "venv", "node_modules", ".git", "__pycache__", "dist", ".DS_Store"}
EXCEL_EXTS = {".xlsx", ".xlsm"}


def list_project_excels(path: str) -> dict:
    """
    Args:
        path: 專案資料夾絕對路徑

    Returns:
        {
            "root": str,
            "files": [
                {
                    "path": str,           # 絕對路徑
                    "relative": str,       # 相對於 root
                    "name": str,           # 檔名
                    "size_kb": float,
                    "modified": str,       # ISO 格式
                },
                ...
            ],
            "count": int,
        }
    """
    root = Path(path)
    if not root.exists():
        raise FileNotFoundError(f"資料夾不存在：{path}")
    if not root.is_dir():
        raise NotADirectoryError(f"不是資料夾：{path}")

    files = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in EXCEL_EXTS:
            continue
        # 跳過隱藏檔、暫存檔、IGNORE_DIRS
        if p.name.startswith("~$") or p.name.startswith("."):
            continue
        if any(part in IGNORE_DIRS for part in p.parts):
            continue
        stat = p.stat()
        files.append({
            "path": str(p),
            "relative": str(p.relative_to(root)),
            "name": p.name,
            "size_kb": round(stat.st_size / 1024, 1),
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        })

    files.sort(key=lambda f: f["relative"])
    return {
        "root": str(root),
        "files": files,
        "count": len(files),
    }
