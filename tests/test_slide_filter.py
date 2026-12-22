"""Kiểm tra lọc slide giáo trình (GT-19): chuyển file ra removed/, ghi moves.csv, gỡ checkpoint, chạy lại an toàn."""

import csv
import json
from pathlib import Path

from vi_corpus.giao_trinh import slide_filter as sf


def _make(root: Path, sha: str, paths: list[str]) -> None:
    """Tạo file raw giả và checkpoint giả cho một sha."""
    for p in paths:
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_bytes(b"x")
    ck = root / sf.TEXT_DIR / f"{sha}.json"
    ck.parent.mkdir(parents=True, exist_ok=True)
    ck.write_text(json.dumps({"sha256": sha, "format": "pptx", "paths": paths,
                              "pages": [{"text": "Tiêu đề\n- ý một"}, {"text": "a" * 900}]}), encoding="utf-8")


def test_chuyen_file_va_go_checkpoint(tmp_path: Path) -> None:
    """File chỉ nằm trong ngành bị chuyển cả checkpoint; file trùng ở ngành khác chỉ bị bỏ đường dẫn; chạy lại không đổi gì."""
    a, b = "a" * 64, "b" * 64
    _make(tmp_path, a, ["raw/giao_trinh/CNTT/OOP/bai1.pptx"])
    _make(tmp_path, b, ["raw/giao_trinh/CNTT/X/s.pptx", "raw/giao_trinh/Toán/s.pptx"])
    feats = sf.features(tmp_path, "CNTT")
    assert [r["sha"] for r in feats] == [a[:12], b[:12]] and feats[0]["landscape"] == 1.0 and feats[0]["short_frac"] == 0.5 and feats[0]["vi_ratio"] > 0.3
    rows = [{"sha": a[:12], "verdict": "drop", "reason": "slide thưa"}, {"sha": b[:12], "verdict": "review", "reason": "x"}]
    assert sf.apply_moves(tmp_path, "CNTT", rows, dry_run=True)["moved"] == 2
    assert (tmp_path / "raw/giao_trinh/CNTT/OOP/bai1.pptx").exists()
    st = sf.apply_moves(tmp_path, "CNTT", rows)
    assert st == {"moved": 2, "already": 0, "missing": 0, "ckpt_removed": 1, "ckpt_trimmed": 1}
    assert (tmp_path / "removed/giao_trinh/CNTT/OOP/bai1.pptx").exists()
    assert not (tmp_path / sf.TEXT_DIR / f"{a}.json").exists()
    assert (tmp_path / "removed/giao_trinh_text" / f"{a}.json").exists()
    assert json.loads((tmp_path / sf.TEXT_DIR / f"{b}.json").read_text())["paths"] == ["raw/giao_trinh/Toán/s.pptx"]
    with (tmp_path / sf.MOVES_CSV).open(encoding="utf-8") as f:
        log = list(csv.reader(f))
    assert log[0] == ["old_path", "new_path", "action"] and len(log) == 3 and "GT-19" in log[1][2]
    # chạy lại: checkpoint a đã dời đi nên chỉ còn b (không còn đường dẫn trong ngành) -> không chuyển gì thêm
    assert sf.apply_moves(tmp_path, "CNTT", rows[1:])["moved"] == 0
