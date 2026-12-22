"""
Gộp hai verdict dedup toàn cục của ccnews_vi (NS-127): verdict cũ (4 nguồn tin) và verdict mới (ccnews + SEA).

Một văn bản bị loại nếu verdict cũ HOẶC verdict mới nói trùng. Chỉ đọc các file `ccnews_vi_full_s*of64.parquet`.

    uv run --no-sync python scripts/ccnews/merge_verdict.py <thư mục verdict cũ> <thư mục verdict mới> <thư mục ra>
"""

import glob
import os
import sys

import pyarrow as pa
import pyarrow.parquet as pq


def merge(old_dir: str, new_dir: str, out_dir: str) -> dict[str, int]:
    """
    Ghi verdict gộp vào `out_dir`, mỗi phần một file cùng tên với phần của verdict cũ.

    Returns:
        Số văn bản: tổng (`docs`), trùng theo verdict cũ (`old_dup`), theo verdict mới (`new_dup`),
        và bị loại thêm nhờ verdict mới (`extra`).
    """
    os.makedirs(out_dir, exist_ok=True)
    total = {"docs": 0, "old_dup": 0, "new_dup": 0, "extra": 0}
    for path in sorted(glob.glob(f"{old_dir}/ccnews_vi_full_s*of64.parquet")):
        name = os.path.basename(path)
        old = pq.read_table(path)
        new = pq.read_table(os.path.join(new_dir, name))
        verdicts = dict(zip(new["doc_id"].to_pylist(),
                            zip(new["status"].to_pylist(), new["dup_kind"].to_pylist(), new["dup_of"].to_pylist())))
        status = old["status"].to_pylist()
        dup_kind = old["dup_kind"].to_pylist()
        dup_of = old["dup_of"].to_pylist()
        for i, doc_id in enumerate(old["doc_id"].to_pylist()):
            total["docs"] += 1
            if status[i] != "kept":
                total["old_dup"] += 1
            match = verdicts.get(doc_id)
            if match and match[0] != "kept":
                total["new_dup"] += 1
                if status[i] == "kept":
                    total["extra"] += 1
                    status[i], dup_kind[i], dup_of[i] = match
        columns = {column: old[column] for column in old.column_names}
        columns["status"] = pa.array(status)
        columns["dup_kind"] = pa.array(dup_kind)
        columns["dup_of"] = pa.array(dup_of)
        pq.write_table(pa.table(columns, schema=old.schema), os.path.join(out_dir, name))
    return total


if __name__ == "__main__":
    print(merge(*sys.argv[1:4]))
