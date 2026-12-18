"""
Kiểm thô `raw/medical_vi/` (chỉ đọc): số dòng, schema, row group, null / rỗng, chưa NFC, dòng trùng nguyên văn (theo băm nội dung), độ dài.

Ghi kết quả vào `<data-root>/processed/medical_vi_check/check_raw.json`. Số dòng phải khớp 151.622 của nhà phát hành.

Ví dụ: uv run --no-sync python scripts/medical_vi/check_raw.py --data-root data
"""

import argparse
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

import pyarrow.parquet as pq

EXPECTED_ROWS = 151_622  # theo thẻ dataset trên Hugging Face


def main() -> int:
    """Đọc từng row group, đếm số liệu, ghi JSON; trả 1 nếu số dòng lệch hoặc schema khác (title, content)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--data-root", type=Path, default=Path("data"))
    args = ap.parse_args()
    files = sorted((args.data_root / "raw" / "medical_vi" / "data").glob("*.parquet"))
    out = {"files": [], "rows": 0, "null_title": 0, "empty_title": 0, "null_content": 0, "empty_content": 0, "not_nfc_content": 0,
           "not_nfc_title": 0, "dup_content": 0, "dup_title_content": 0, "chars_content": 0, "short_lt300": 0, "schemas": set()}
    seen, seen_tc = set(), set()
    for path in files:
        pf = pq.ParquetFile(path)
        out["schemas"].add(str([(f.name, str(f.type)) for f in pf.schema_arrow]))
        out["files"].append({"name": path.name, "rows": pf.metadata.num_rows, "row_groups": pf.metadata.num_row_groups})
        for g in range(pf.metadata.num_row_groups):
            for row in pf.read_row_group(g).to_pylist():
                out["rows"] += 1
                t, c = row.get("title"), row.get("content")
                out["null_title"] += t is None
                out["empty_title"] += bool(t is not None and not t.strip())
                out["null_content"] += c is None
                out["empty_content"] += bool(c is not None and not c.strip())
                if c:
                    out["chars_content"] += len(c)
                    out["short_lt300"] += len(c) < 300
                    out["not_nfc_content"] += not unicodedata.is_normalized("NFC", c)
                    h = hashlib.md5(c.encode()).digest()
                    out["dup_content"] += h in seen
                    seen.add(h)
                    h2 = hashlib.md5(((t or "") + "\x00" + c).encode()).digest()
                    out["dup_title_content"] += h2 in seen_tc
                    seen_tc.add(h2)
                if t:
                    out["not_nfc_title"] += not unicodedata.is_normalized("NFC", t)
    out["schemas"] = sorted(out["schemas"])
    out["rows_match_publisher"] = out["rows"] == EXPECTED_ROWS
    dest = args.data_root / "processed" / "medical_vi_check"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "check_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["rows_match_publisher"] and len(out["schemas"]) == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
