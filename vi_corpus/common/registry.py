"""
Sổ đăng ký nguồn (source registry): owner, license, domain, định dạng, đường dẫn.

Đáp ứng KPI W1 "mỗi nguồn có owner, provenance/license, domain". Đường dẫn có thể ghi đè
bằng file JSON cấu hình (configs/sources.json) thay vì sửa code.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class SourceSpec:
    """
    Mô tả một nguồn dữ liệu.

    Attributes:
        key:      Mã nguồn (vd "sea_pile_v2").
        fmt:      Định dạng file: "parquet", "jsonl.gz", "pdf", "stbook_pdf" (thư mục của stbook-crawler), "giao_trinh"
                  "vjol" (PDF theo thư mục năm + metadata jsonl), "finepdfs" (parquet HF đã có chữ, chẻ trang theo page_ends), "vbpl" (JSON gateway nén gzip), "phap_luat" (bảng gộp) / "phap_luat_legacy" (parquet HF), "finewiki" (parquet FineWiki, finewiki_vi) hoặc "vista" (PDF theo thư mục năm đặt tên theo mã bài + metadata jsonl).
        path:     Thư mục chứa dữ liệu, tương đối so với data_root (hoặc tuyệt đối).
        owner:    Chủ sở hữu dữ liệu.
        license:  Giấy phép / điều khoản sử dụng.
        domain:   Lĩnh vực nội dung.
        text_col: Tên cột chứa text (bỏ trống với nguồn PDF hoặc dạng hội thoại).
        rights_status: Trạng thái quyền; mặc định "unknown" (sẽ bị quarantine).
    """

    key: str
    fmt: str
    path: str
    owner: str
    license: str
    domain: str
    text_col: str = "text"
    rights_status: str = "unknown"


SOURCES: dict[str, SourceSpec] = {
    s.key: s
    for s in (
        SourceSpec("sea_instruct_2602", "parquet", "raw/sea_vi/sea_instruct_2602/Vietnamese",
                   "AI Singapore", "ODC-By 1.0", "instruction", text_col="conversations"),
        SourceSpec("sea_pile_v2", "parquet", "raw/sea_vi/sea_pile_v2/vi",
                   "AI Singapore", "ODC-By 1.0 + CommonCrawl ToU", "web"),
        SourceSpec("sea_lion_pile_v1", "jsonl.gz", "raw/sea_vi/sea_lion_pile_v1/sea-pile-mc4/vi",
                   "AI Singapore", "ODC-By 1.0 + CommonCrawl ToU", "web"),
        # fineweb2_vi: parquet của HF (HuggingFaceFW/fineweb-2, vie_Latn), tải bằng scripts/fineweb2/download.py. "parquet_rg" = chia phần theo row group.
        SourceSpec("fineweb2_vi", "parquet_rg", "raw/fineweb2_vi/data/vie_Latn/train", "Hugging Face (từ CommonCrawl)",
                   "ODC-By 1.0 + CommonCrawl ToU", "web"),
        SourceSpec("stbook", "stbook_pdf", "raw/stbook", "NXB Chính trị quốc gia Sự thật",
                   "bản quyền NXB (đọc miễn phí online, chưa rõ quyền tái sử dụng)",
                   "sách chính trị - xã hội", text_col=""),
        SourceSpec("giao_trinh", "giao_trinh", "raw/giao_trinh", "nhiều tác giả / trường / NXB (tổng hợp từ Google Drive)",
                   "chưa rõ (có sách từ PDFDrive, z-lib)", "giáo trình đại học đa ngành", text_col=""),
        # vista: raw/vista/<năm>/<publication_id>.pdf + raw/vista/unknown/<sha256>.pdf + raw/vista/metadata/*.jsonl (VS-01, VS-02), chép từ MinIO datacrawl/raw/vista/
        SourceSpec("vista", "vista", "raw/vista", "các tạp chí / tác giả (sti.vista.gov.vn)",
                   "chưa rõ (bản quyền thuộc tạp chí / tác giả)", "bài báo khoa học", text_col=""),
        # vjol: raw/vjol/<năm>/<article_id>_<galley_id>.pdf + raw/vjol/metadata/*.jsonl (J-01, J-02)
        SourceSpec("vjol", "vjol", "raw/vjol", "các tạp chí / tác giả (vjol.info.vn)",
                   "chưa rõ (bản quyền thuộc tạp chí / tác giả)", "bài báo khoa học", text_col=""),
        # vbpl: raw/vbpl/doc/<2 ký tự>/<id>.json.gz (JSON gateway nguyên byte) + manifest.jsonl, crawl bằng scripts/vbpl/crawl.py (NS-24).
        # Không có adapter ingest riêng: pipeline đọc bảng đã gộp qua nguồn `phap_luat` (V-26, vi_corpus/vbpl/records.py).
        SourceSpec("vbpl", "vbpl", "raw/vbpl", "Bộ Tư pháp (CSDL quốc gia về văn bản pháp luật, vbpl.vn)",
                   "văn bản quy phạm pháp luật (NS-01: Điều 15 Luật SHTT, không được bảo hộ); metadata / bản dịch tiếng Anh chưa xem điều khoản",
                   "pháp luật", text_col="", rights_status="open"),
        # phap_luat: bảng đã gộp site vbpl + dataset HF (NS-31), ghi bởi scripts/vbpl/merge_phap_luat.py; adapter vi_corpus/vbpl/records.py (V-26).
        # Raw gốc của dataset HF (V-21) nằm ở raw/phap_luat/data/{metadata,content,relationships}.parquet.
        SourceSpec("phap_luat", "phap_luat", "processed/phap_luat", "Bộ Tư pháp (vbpl.vn) + Thịnh Ngô (dataset HF, DOI 10.57967/hf/8598)",
                   "văn bản quy phạm pháp luật (NS-01); điều khoản của dataset chưa xem", "pháp luật", text_col="content_html", rights_status="open"),
        # phap_luat_legacy: legacy_content của dataset HF (NS-38: lấy hết, dedup lọc sau); chữ thuần, ID không cùng hệ với phap_luat.
        SourceSpec("phap_luat_legacy", "phap_luat_legacy", "raw/phap_luat_legacy/legacy", "Thịnh Ngô (dataset HF, DOI 10.57967/hf/8598; legacy_content)",
                   "văn bản quy phạm pháp luật (NS-01); điều khoản của dataset chưa xem", "pháp luật", text_col="content", rights_status="open"),
        # tulieuvankien: raw/tulieuvankien/{list,html,files}/ + index.jsonl + manifest.jsonl, crawl bằng scripts/tulieuvankien/crawl.py
        # (NS-50: bỏ qua Disallow PDF/doc của robots.txt). Xử lý: scripts/tulieuvankien/extract.py (checkpoint interim/tulieuvankien_text) + adapter vi_corpus/tulieuvankien/records.py (TL-20).
        SourceSpec("tulieuvankien", "tulieuvankien", "raw/tulieuvankien", "chưa xác định (cổng tulieuvankien.dangcongsan.vn)",
                   "chưa rõ (NS-50: tải bỏ qua robots.txt; văn bản Đảng, văn bản pháp luật, sách, tin bài)", "văn kiện Đảng, pháp luật, chính trị",
                   text_col=""),
        # anle: raw/anle/pdf/<doc_name>.pdf (tải bằng scripts/anle/download_pdf.py) + raw/anle/documents-*.parquet (nhãn ViLA, HF tmquan/anle-toaan-gov-vn). NS-49, AL-06.
        # K-41: văn bản của toà không phải đối tượng bảo hộ (Điều 15 Luật SHTT) nên `open` cho huấn luyện nội bộ; kiểm điều khoản cổng trước khi đẩy HF công khai.
        # finepdfs_*: parquet của HF (HuggingFaceFW/finepdfs-edu, HuggingFaceFW/finepdfs; config vie_Latn), chữ đã trích sẵn (docling / rolmOCR). NS-25..30, docs/design/FinePDFs.md.
        # rights_status=unknown: PDF gốc của bên thứ ba (R-01: chỉ gắn nhãn). Adapter vi_corpus/finepdfs/records.py; finepdfs_vi cần selected_ids.parquet của bộ lọc chủ đề F2.
        SourceSpec("finepdfs_edu_vi", "finepdfs", "raw/finepdfs_edu_vi/data/vie_Latn", "Hugging Face (từ CommonCrawl)",
                   "ODC-By 1.0 + CommonCrawl ToU (PDF gốc thuộc bên thứ ba)", "PDF web giáo dục (lọc bằng bộ phân loại giáo dục của HF)"),
        SourceSpec("finepdfs_vi", "finepdfs", "raw/finepdfs_vi/data/vie_Latn", "Hugging Face (từ CommonCrawl)",
                   "ODC-By 1.0 + CommonCrawl ToU (PDF gốc thuộc bên thứ ba)", "PDF web (chỉ nhóm giáo dục + nghiên cứu sau bộ lọc chủ đề)"),
        # finewiki_vi: Wikipedia tiếng Việt, bản dựng HuggingFaceFW/finewiki (data/viwiki/, revision ghim 8bd13e72..., NS-75), tải bằng scripts/finewiki/download.py.
        # "finewiki" = adapter vi_corpus/finewiki/records.py (một dòng mỗi page_id, làm sạch, dò bài cụt; chia phần theo row group). Giấy phép theo card: CC BY-SA 4.0 + GFDL.
        SourceSpec("finewiki_vi", "finewiki", "raw/finewiki_vi/data/viwiki", "cộng đồng biên tập viên Wikipedia tiếng Việt (bản dựng: Hugging Face FineWiki)",
                   "CC BY-SA 4.0 + GFDL (ghi công, chia sẻ tương tự)", "bách khoa toàn thư", rights_status="open"),
        # bkai_news: parquet của HF (bkai-foundation-models/BKAINewsCorpus, 29 file, revision ghim trong scripts/web_news/download.py), tin báo crawl trực tiếp (không từ CommonCrawl).
        # Cột id / link / publish / text; link là đường dẫn tương đối kiểu Baomoi, không có tên báo (CC_C4_KHAO_SAT). Adapter: vi_corpus/bkai_news/clean.py. Bản quyền thuộc toà soạn, chỉ ghi nhận (NS-74).
        SourceSpec("bkai_news", "parquet_rg", "raw/bkai_news/data", "BKAI (Đại học Bách khoa Hà Nội); bài báo thuộc các toà soạn",
                   "không ghi giấy phép (bản quyền bài báo thuộc toà soạn; tác giả binhvq đã ngừng phân phối)", "tin tức"),
        # tmnam20_news: parquet của HF (tmnam20/Vietnamese-News, revision ghim trong scripts/web_news/download.py), tin của 8 báo (mỗi báo một thư mục: baochinhphu, dantri, laodong,
        # qdnd, vietnamnet, vnexpress, vtc, zingnews). Cột text = tiêu đề + sapô + thân bài; không có cột ngày. Thư mục `all/` là bản chép đủ của 8 thư mục kia nên KHÔNG đọc
        # (vi_corpus.sea.reader.EXCLUDE_DIRS). Adapter: vi_corpus/tmnam20_news/clean.py. Bản quyền thuộc toà soạn, chỉ ghi nhận (NS-74).
        SourceSpec("tmnam20_news", "parquet_rg", "raw/tmnam20_news", "8 toà soạn báo Việt Nam (bản dựng: Hugging Face tmnam20/Vietnamese-News)",
                   "không ghi giấy phép (bản quyền bài báo thuộc toà soạn)", "tin tức"),
        # ccnews_vi: phần tiếng Việt (language == "vi") của HF stanford-oval/ccnews (CC-NEWS 2016 → 06/2024, revision ghim trong scripts/ccnews/download.py), tải + lọc bằng
        # scripts/ccnews/download.py thành 479 file parquet (mỗi file một row group). Cột plain_text (thân bài, không có tiêu đề) + title / publisher / published_date / requested_url...
        # Adapter: vi_corpus/ccnews/clean.py. Bản quyền bài báo thuộc toà soạn, chỉ ghi nhận (NS-74); thẻ dữ liệu không ghi giấy phép.
        SourceSpec("ccnews_vi", "parquet_rg", "raw/ccnews_vi", "các toà soạn báo (Common Crawl News; bản dựng: Hugging Face stanford-oval/ccnews)",
                   "không ghi giấy phép (bản quyền bài báo thuộc toà soạn)", "tin tức", text_col="plain_text"),
        # hplt2_vi: parquet của HF (HPLT/HPLT2.0_cleaned, vie_Latn_1..5), đã tải về raw/hplt2_vi (NS-84). Web từ Common Crawl và Internet Archive 2012-2023.
        # Cột u / ts / collection / id / doc_scores (điểm web-docs-scorer). "parquet_rg" = chia phần theo row group. Adapter: vi_corpus/hplt2/clean.py.
        SourceSpec("hplt2_vi", "parquet_rg", "raw/hplt2_vi", "HPLT project (từ Common Crawl + Internet Archive)",
                   "CC0 cho phần đóng gói (chữ gốc thuộc bên thứ ba)", "web"),
        # cbba_toaan: bản án của congbobanan.toaan.gov.vn, cấu hình `documents` của HF tmquan/cbba-toaan-gov-vn (16 file, 1.542.247 bản án có lớp chữ gốc của PDF; revision ghim trong
        # scripts/cbba/download.py, tải bằng script đó về raw/cbba_toaan/). Cột `markdown` = chữ trích PDF chia trang bằng "## Page N". Adapter: vi_corpus/cbba/records.py (CB-02). NS-88.
        SourceSpec("cbba_toaan", "cbba", "raw/cbba_toaan", "Toà án nhân dân tối cao (congbobanan.toaan.gov.vn); bản tổng hợp: tmquan (ViLA, HF tmquan/cbba-toaan-gov-vn)",
                   "bản án, quyết định (NS-01: Điều 15 Luật SHTT); bản tổng hợp CC BY 4.0; điều khoản của cổng chưa xem (K-41)", "pháp luật, bản án", text_col="markdown",
                   rights_status="open"),
        # medical_vi: parquet của HF (quannguyen204/vietnamese_medical_corpus_dataset, revision ghim trong scripts/medical_vi/download.py), bài y tế của bệnh viện / nhà thuốc
        # (Vinmec, Long Châu, BookingCare...). Cột `title` là câu hỏi gắn với bài (không phải tiêu đề), `content` là bài; chữ của bản ghi chỉ lấy `content`. Adapter: vi_corpus/medical_vi/clean.py.
        # Tác giả không ghi nguồn, cách thu thập, giấy phép; bản quyền bài thuộc bệnh viện / nhà thuốc, chỉ ghi nhận (NS-74).
        SourceSpec("medical_vi", "parquet_rg", "raw/medical_vi/data", "bệnh viện / nhà thuốc (Vinmec, Nhà thuốc Long Châu, BookingCare...); bản dựng: Hugging Face quannguyen204/vietnamese_medical_corpus_dataset",
                   "không ghi giấy phép (bản quyền bài thuộc bệnh viện / nhà thuốc)", "y tế", text_col="content"),
        # tcvn_qcvn: tiêu chuẩn / quy chuẩn kỹ thuật, phần section=TCVN của HF tmquan/thuvienphapluat-vn-vbpl (18.944 văn bản, revision ghim trong scripts/tcvn/download.py, tải về
        # raw/tcvn_qcvn/ đã lọc dòng). Adapter: vi_corpus/tcvn/records.py (TV-02). NS-88.
        SourceSpec("tcvn_qcvn", "tcvn", "raw/tcvn_qcvn", "cơ quan ban hành tiêu chuẩn (Bộ KH&CN, Bộ ngành); bản tổng hợp: thuvienphapluat.vn qua tmquan (ViLA, HF tmquan/thuvienphapluat-vn-vbpl)",
                   "tiêu chuẩn kỹ thuật; thẻ HF CC BY 4.0 chỉ cho metadata, README ghi nội dung (c) thuvienphapluat.vn; bản quyền TCVN chưa xác minh (NS-74: chỉ ghi nhận)",
                   "tiêu chuẩn, quy chuẩn kỹ thuật", text_col="vn_text", rights_status="unknown"),
        # hplt3_vi: HPLT 3.0 `vie_Latn` (data.hplt-project.org/three, 12 file jsonl.zst, scripts/hplt3/download.py). Pipeline đọc bản parquet do
        # scripts/hplt3/convert.py đổi từ raw/hplt3_vi (cùng thứ tự dòng, bỏ cột xml) nên đường dẫn là interim. Adapter: vi_corpus/hplt3/clean.py.
        SourceSpec("hplt3_vi", "parquet_rg", "interim/hplt3_vi", "HPLT project (từ Common Crawl + Internet Archive)",
                   "CC0 cho phần đóng gói (chữ gốc thuộc bên thứ ba)", "web"),
        SourceSpec("anle", "anle", "raw/anle", "Toà án nhân dân tối cao (anle.toaan.gov.vn); nhãn: ViLA (HF tmquan/anle-toaan-gov-vn)",
                   "bản án, quyết định, án lệ (NS-01: Điều 15 Luật SHTT); điều khoản của cổng chưa xem (K-41)", "pháp luật, bản án", text_col="",
                   rights_status="open"),
    )
}


def load_sources(config_path: Path | None = None) -> dict[str, SourceSpec]:
    """
    Trả về SOURCES, có ghi đè từ file JSON nếu tồn tại.

    File JSON có dạng {"vista": {"path": "/mnt/vista", "license": "..."}, ...};
    một nguồn chưa có trong SOURCES (vd "drive_books") sẽ được thêm mới và phải đủ
    các trường bắt buộc của SourceSpec.

    Raises:
        TypeError: nếu nguồn mới thiếu trường bắt buộc.
    """
    sources = dict(SOURCES)
    if config_path is None or not config_path.exists():
        return sources
    overrides = json.loads(config_path.read_text(encoding="utf-8"))
    for key, fields in overrides.items():
        sources[key] = replace(sources[key], **fields) if key in sources else SourceSpec(key=key, **fields)
    return sources
