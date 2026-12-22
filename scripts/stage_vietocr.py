"""
Đặt sẵn cấu hình + trọng số VietOCR (vgg_transformer) cho engine baseline của chuỗi OCR, để khỏi tải từ vocr.vn.

Lý do: chứng chỉ SSL của vocr.vn hết hạn (2026-12-09) nên vietocr không tải được base.yml, engine baseline không dựng được
và cả lượt OCR dừng (EngineUnavailable). Script này:
- tải base.yml và vgg-transformer.yml từ repo GitHub của vietocr (pbcquoc/vietocr, có kiểm tra chứng chỉ);
- chép file trọng số vgg_transformer.pth mà người chạy đưa vào (--weights, vd bản /tmp/vgg_transformer.pth còn trên server
  GPU từ lượt OCR trước), kiểm tra là file torch nguyên vẹn rồi in sha256.
Kết quả nằm trong vietocr_dir() (VIETOCR_DIR, mặc định <VI_CORPUS_MODEL_DIR hoặc ~/.cache/vi_corpus>/vietocr);
vi_corpus/common/ocr.py thấy đủ 3 file ở đó thì không tải gì từ mạng.

Dùng:
    uv run --no-sync python scripts/stage_vietocr.py --weights /tmp/vgg_transformer.pth
    uv run --no-sync python scripts/stage_vietocr.py --check      # chỉ kiểm tra đã đủ file chưa
"""

import argparse
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vi_corpus.common.ocr import REC_FILES, vietocr_dir  # noqa: E402

CONFIG_URL = "https://raw.githubusercontent.com/pbcquoc/vietocr/master/config/{}"


def sha256(path: Path) -> str:
    """Trả về sha256 của một file (đọc từng khối 1 MiB)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch_config(name: str, dest: Path) -> None:
    """Tải một file cấu hình yml của vietocr từ GitHub về dest (ghi .part rồi đổi tên)."""
    import requests
    import yaml

    r = requests.get(CONFIG_URL.format(name), timeout=60)
    r.raise_for_status()
    if not isinstance(yaml.safe_load(r.text), dict):
        raise RuntimeError(f"{name} tải về không phải cấu hình yml hợp lệ")
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_text(r.text, encoding="utf-8")
    part.replace(dest)


def check(d: Path) -> bool:
    """In tình trạng từng file trong thư mục d; trả về True khi đủ và trọng số nguyên vẹn."""
    ok = True
    for name in REC_FILES:
        p = d / name
        if not p.is_file():
            print(f"  THIẾU  {p}")
            ok = False
        elif name.endswith(".pth") and not zipfile.is_zipfile(p):
            print(f"  HỎNG   {p}")
            ok = False
        else:
            print(f"  có     {p} ({p.stat().st_size / 1e6:.1f} MB)")
    return ok


def main() -> int:
    """Đặt sẵn file VietOCR theo tham số dòng lệnh; mã thoát 0 khi đủ file."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weights", type=Path, default=None, help="File vgg_transformer.pth có sẵn để chép vào.")
    ap.add_argument("--check", action="store_true", help="Chỉ kiểm tra, không tải / chép gì.")
    args = ap.parse_args()

    d = vietocr_dir()
    if not args.check:
        d.mkdir(parents=True, exist_ok=True)
        for name in REC_FILES[:2]:
            if not (d / name).is_file():
                fetch_config(name, d / name)
                print(f"Đã tải {name} từ GitHub")
        if args.weights is not None:
            if not zipfile.is_zipfile(args.weights):
                print(f"{args.weights} không phải file trọng số torch hợp lệ")
                return 1
            shutil.copyfile(args.weights, d / REC_FILES[2])
            print(f"Đã chép trọng số, sha256 = {sha256(d / REC_FILES[2])}")
    print(f"Thư mục VietOCR: {d}")
    ok = check(d)
    print("ĐỦ: engine baseline sẽ nạp từ thư mục này." if ok else "CHƯA ĐỦ: engine baseline vẫn sẽ tải từ vocr.vn (đang lỗi).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
