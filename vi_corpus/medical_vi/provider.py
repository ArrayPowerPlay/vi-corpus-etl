"""
Luật stage content riêng của medical_vi (reason `content_provider_ad`): trang giới thiệu cơ sở / hồ sơ bác sĩ.

`vi_corpus/medical_vi/clean.py` gắn `meta.page_kind` ("profile" = hồ sơ bác sĩ, "clinic" = giới thiệu phòng khám / bệnh viện) từ chữ gốc khi ingest.
Hai loại trang này là quảng cáo của cơ sở y tế (địa chỉ, giờ làm việc, bảng giá, quá trình công tác, thẻ chuyên gia in lặp), không phải kiến thức; quy tắc loại quảng cáo
của dự án (NS-93, `docs/design/CONTENT_FILTER.md`) bắt loại hết. Tách khỏi bài kiến thức / hỏi đáp (`page_kind` rỗng) nên bài y học nhắc tên bệnh viện không bị đụng.
"""

import json

PROVIDER_VERSION = "1"  # đổi luật thì nâng số này (vào vân tay stage content, chỉ khi mix có medical_vi)
SOURCES = frozenset({"medical_vi"})
KINDS = frozenset({"profile", "clinic"})
FLAG = "provider_ad"  # reason code ra ngoài: content_provider_ad


def scan(rows: list[dict]) -> list[dict]:
    """Dòng file phụ (cùng dạng SIDE_SCHEMA của content) cho mọi đoạn `kept` của medical_vi có `meta.page_kind` thuộc KINDS."""
    out = []
    for r in rows:
        if r["status"] != "kept" or r["source_key"] not in SOURCES:
            continue
        try:
            meta = json.loads(r.get("meta") or "{}")
        except (json.JSONDecodeError, TypeError):
            continue
        kind = meta.get("page_kind") if isinstance(meta, dict) else None
        if kind in KINDS:
            out.append({"doc_id": r["doc_id"], "parent_doc_id": r.get("parent_doc_id"), "source_key": r["source_key"],
                        "flags": [FLAG], "scores": json.dumps({"page_kind": kind}, ensure_ascii=False)})
    return out
