"""
Bố cục dữ liệu `anle` cho bộ trích chữ PDF dùng chung với VJOL / VISTA (AL-03, NS-49).

PDF gốc nằm phẳng ở `raw/anle/pdf/<doc_name>.pdf` (tải bằng scripts/anle/download_pdf.py); nhãn và metadata nằm ở
`raw/anle/documents-00000-of-00001.parquet` (bản ViLA, nối theo `doc_name`, xem vi_corpus.anle.records). Checkpoint trích chữ ở
`interim/anle_text/<sha256>.json` (cùng khuôn VJOL: mỗi trang có `method` text | ocr_vlm | empty | needs_ocr).

Khác VJOL: không có thư mục năm, không có producer OCR cũ phải ép OCR cả bài, không có nhóm font xấu đã học (file không tồn tại = không nhóm nào).
"""

from pathlib import Path

from vi_corpus.anle.defects import doc_defect
from vi_corpus.vjol.layout import PaperLayout

TEXT_DIR = "interim/anle_text"
CLAIM_DIR = "state/anle_extract/claims"
OUT_PATH = "processed/anle/anle.parquet"
METADATA_REL = "documents-00000-of-00001.parquet"  # tương đối so với raw/anle
PDF_REL = "pdf"  # thư mục PDF, tương đối so với raw/anle
FONT_GROUPS_REL = "processed/anle_font_canary/font_groups_bad.json"  # chưa học; thiếu file thì không có nhóm nào


def path_meta(path: Path) -> dict:
    """Metadata suy ra từ đường dẫn: `doc_name` là tên file không đuôi (khoá nối với parquet ViLA)."""
    return {"doc_name": path.stem}


ANLE_LAYOUT = PaperLayout(key="anle", label="anle", text_dir=TEXT_DIR, claim_dir=CLAIM_DIR, out_path=OUT_PATH, metadata_rel=METADATA_REL,
                          font_groups_rel=FONT_GROUPS_REL, path_meta=path_meta, doc_defect=doc_defect,
                          # không PDF nào khớp (producer lạ): chỉ để băm vào extract_version, đổi chuỗi này thì checkpoint cũ bị làm lại (nâng khi đổi ngưỡng ở vi_corpus.anle.defects)
                          ocr_all_producers=(("anle-defect-v4", "~"),))
