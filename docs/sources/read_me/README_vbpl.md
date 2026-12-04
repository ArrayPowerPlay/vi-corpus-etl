# Văn bản pháp luật Việt Nam: pipeline ETL từ vbpl.vn và dataset Hugging Face

![Pipeline ETL văn bản pháp luật](assets/vbpl_pipeline.png)

> **Bản chạy CPU (2026-11-28).** Văn bản chỉ có PDF (`pdf_ocr`, `none`) chưa có chữ vì chưa OCR; chưa có tiền tố tình trạng hiệu lực trong văn bản huấn luyện;
> chưa quét contamination với benchmark luật. Xem mục "Những gì chưa làm".

*English summary: ~2.85B Qwen3 tokens of Vietnamese legal text in two configs. `phap_luat` (632M tokens, 148,543 documents) merges a full crawl of
vbpl.vn with the HF dataset `th1nhng0/vietnamese-legal-documents`; `phap_luat_legacy` (2.22B tokens, 426,809 documents) is that dataset's
`legacy_content`. Text is cleaned, language-filtered (Vietnamese only), quality-scored and deduplicated with per-document legal metadata. Repository is private.*

Hai config này nằm trong repo `vi-corpus-etl/vi-scientific-corpus` cùng với các nguồn học thuật (xem [README.md](README.md)). Pipeline từ bước 5 trở đi là pipeline chung của
`vi-corpus-etl`; bước 1 đến 4 là phần riêng của văn bản pháp luật.

## Các config

| config | nguồn | số đoạn | số văn bản | token (Qwen3) |
|---|---|---|---|---|
| `phap_luat` | vbpl.vn gộp dataset HF (theo ID) | 555.055 | 148.543 | 632.049.770 |
| `phap_luat_legacy` | `legacy_content` của dataset HF | 1.713.396 | 426.809 | 2.220.432.333 |
| `cpt_segments_phap_luat` | các đoạn liền nhau của cùng văn bản nối thành segment | 151.422 segment | | 632.049.770 |

`cpt_segments_phap_luat` chứa lại đúng văn bản của `phap_luat` ở dạng nối liền, **không** cộng thêm vào tổng token; chỉ dùng một trong hai. Segment của `phap_luat_legacy`
chưa xuất (chưa chốt có đưa phần legacy vào cơ cấu huấn luyện hay không, K-33). Mọi đoạn đều tiếng Việt (`language = vi`); band A / B / C = 532.173 / 19.564 / 3.318 (`phap_luat`),
1.578.618 / 111.419 / 23.359 (`phap_luat_legacy`).

```python
from datasets import load_dataset
repo = "vi-corpus-etl/vi-scientific-corpus"
luat = load_dataset(repo, "phap_luat", split="train", streaming=True)
con_hieu_luc = luat.filter(lambda r: r["hieu_luc"] == "Còn hiệu lực")
```

## Giải thích từng bước

Số thứ tự khớp với sơ đồ ở đầu trang.

1. **Crawl `vbpl.vn` + tải dataset HF.** Crawl bằng JSON gateway của vbpl.vn (`scripts/vbpl/crawl.py`): tự khai User-Agent, không cookie, token bucket 8 req/s, tối đa 6 luồng,
   lùi khi gặp 429, dừng khi có hơn 2% lỗi 403 trong 100 yêu cầu. Lần crawl 2026-11-25 (~8 giờ) cho 174.317 văn bản tải xong, 2 văn bản đã gỡ, 458 văn bản lỗi 500 dai dẳng, 8.788 PDF.
   Raw giữ nguyên byte của gateway (gzip), nhật ký mọi lần gọi ở `manifest.jsonl`. Dataset HF `th1nhng0/vietnamese-legal-documents` tải bằng `scripts/phap_luat/download.py` (ghim revision, kiểm sha256).
   Quyết định dùng JSON gateway và không tuân thủ `robots.txt` để tối ưu thời gian là của chủ dự án (NS-23, NS-24).
2. **Gộp thành `phap_luat_merged.parquet`** theo ID (NS-31): site có chữ thì lấy site; site lỗi hoặc đã gỡ thì lấy dataset HF; site ngắn hơn dataset hơn 20% thì giữ bản dài hơn và gắn cờ
   `review_shorter_site` (ngưỡng chốt sau khi xem tay ~30 văn bản, NS-36); cả hai rỗng thì chờ OCR PDF. Cột `source_used`: `site` 160.553 · `hf` 1.146 · `pdf_ocr` 9.457 · `none` 4.382.
3. **Dựng bản ghi.** HTML đổi sang chữ giữ đoạn (`html_to_paragraphs`): mỗi hàng bảng một dòng, dòng trống chỉ đặt trước Chương / Mục / Phần / Điều / Phụ lục và quanh bảng, để bước cắt đoạn rơi ở ranh giới Điều.
   Legacy là chữ thuần, qua `clean_legacy_text` (bỏ ô trống, bỏ hàng phân cách `---|---`) để cùng quy ước dòng trống với bản site. Đọc theo lô nên RAM không tăng theo cỡ bảng.
   Chỉ dòng có chữ (`site`, `hf`) vào pipeline: 161.699 văn bản. Legacy: 518.235 văn bản.
4. **Nối metadata:** số hiệu, loại văn bản, cơ quan ban hành, ngày ban hành / có hiệu lực / hết hiệu lực, tình trạng hiệu lực, lĩnh vực, phạm vi, ngôn ngữ, `lineage_url`.
   Lấy từ metadata của dataset HF; ID chỉ có trên site (văn bản mới ban hành) lấy từ JSON gateway. `rights_status = open` vì là văn bản quy phạm pháp luật (không được bảo hộ quyền tác giả, Điều 15 Luật Sở hữu trí tuệ); cột `license` còn ghi dòng cũ "điều khoản của dataset chưa xem" (xem mục Bản quyền).
5. **prepare.** Chuẩn hoá Unicode NFC, bỏ ký tự vô hình, cắt đoạn theo token Qwen3 (mục tiêu 1.024, tối đa 2.048). Khác nguồn web: **không** xoá dòng lặp giữa các văn bản
   (điều luật khuôn mẫu là nội dung) và giữ ô bảng. Cả kho chạy bằng `run_pipeline.py --take-all --shard I/64` (chia theo `sha256(id)`), 64 phần song song trên CPU, RAM đỉnh 2,8 GB (`phap_luat`) và 4,8 GB (legacy) mỗi phần.
6. **language.** fastText `lid.176` theo đoạn; chỉ giữ tiếng Việt. Bản dịch tiếng Anh `vbpqta_*` và đoạn ngoài tiếng Việt bị loại (`lang_not_allowed`: 22.784 đoạn `phap_luat`, 20.523 đoạn legacy).
7. **quality.** Điểm 0–100, band A (từ 85) / B (từ 70) / C (từ 55) / D (loại), kèm reason code. Hồ sơ ngưỡng riêng cho pháp luật, chốt sau 4 vòng đọc tay (NS-44): `min_alpha` 0,35,
   `rep_soft` 0,5, `rep_hard` 0,9, `rep_raw_hard` 0,9, `digit_soft` 0,45, vì văn xuôi pháp luật lặp khuôn ("Căn cứ ...", ghi chú sửa đổi, danh mục thủ tục hành chính) và bảng số liệu là nội dung thật.
   Band D: 28.466 đoạn `phap_luat` (4,8%), 63.097 đoạn legacy (2,9%); lý do chính `repetitive`, `lang_not_allowed`, `low_alpha`, `digit_heavy`. Trong mẫu đọc tay, tốt bị loại khoảng 0,4–0,5% tổng đoạn.
8. **dedup vòng 1 theo định danh** (NS-45), trong từng phần: exact (sha256) → fuzzy MinHash → bao hàm → đoạn y hệt. Ngưỡng Jaccard phụ thuộc quan hệ định danh (số hiệu + năm + ngày ban hành):
   0,70 nếu cùng cả ba, 0,85 nếu cùng số hiệu + năm, 0,99 nếu khác; bao hàm 0,5 khi cùng cả ba. Lý do: văn bản khác nhau cùng khuôn (Lệnh công bố Luật X, quyết định chức năng Trường THPT X) có Jaccard 0,8–0,98
   mà không phải bản trùng; ở ngưỡng chung 0,8 khoảng một nửa số văn bản bị loại là gộp nhầm. Đọc tay 360 cặp bị gộp: 0 cặp gộp nhầm. Loại 2.339 đoạn (`phap_luat`) và 3.075 đoạn (legacy).
9. **dedup vòng 2 toàn cục** (`scripts/dedup_global.py`): gộp kho dấu vân tay của mọi phần và mọi nguồn, bắt trùng giữa các phần và giữa bản site với legacy; khi trùng giữ bản site (hạng ưu tiên 3) hơn legacy (hạng 4).
   Loại thêm 10.910 đoạn (2.851 văn bản) của `phap_luat` và 379.577 đoạn (90.691 văn bản) của legacy; họ trùng lớn nhất 53 văn bản.
10. **finalize.** Chạy lại từng phần với `--global-verdict`: `clean.parquet` (chỉ đoạn giữ), `cpt_segments`, `split_bucket = băm(dedup_family_id) % 100`, audit lineage, `report.html`. Không chia train / val / test ở tầng ngữ liệu.
11. **Kết quả:** phễu số đoạn qua pipeline và hai vòng dedup (cộng khớp với manifest của 128 phần):

    | | `phap_luat` | `phap_luat_legacy` |
    |---|---|---|
    | đoạn sau prepare (từ 161.699 / 518.235 văn bản) | 596.770 | 2.159.145 |
    | − band D (quality) | 28.466 | 63.097 |
    | − dedup vòng 1 (trong phần) | 2.339 | 3.075 |
    | = còn sau pipeline + vòng 1 | 565.965 | 2.092.973 |
    | − dedup vòng 2 (toàn cục) | 10.910 | 379.577 |
    | **= giữ trong `clean.parquet`** | **555.055** | **1.713.396** |
    | tỷ lệ giữ so với sau prepare | 93,0% | 79,4% |

    Bảng ở mục "Các config" là kết quả cuối. Theo tình trạng hiệu lực (`phap_luat`, số đoạn): hết hiệu lực toàn bộ 258.016 · còn hiệu lực 230.892 · hết hiệu lực một phần 41.629 · chưa xác định 13.987 · còn lại dưới 10.000. Giữ **mọi** văn bản kể cả hết hiệu lực (NS-39).
    Theo loại: Quyết định 284.721 đoạn, Thông tư 94.345, Nghị quyết 66.414, Nghị định 46.478, Luật 9.631.
12. **Hugging Face:** `data/phap_luat/*.parquet` (8 phần), `data/phap_luat_legacy/*.parquet` (16 phần), `data/cpt_segments_phap_luat/*.parquet` (2 phần). Repo private.

## Cột

Chung: `doc_id` (đoạn), `parent_doc_id` (văn bản; rỗng khi văn bản không bị cắt), `chunk_index`, `text`, `language`, `lang_score`, `token_count`, `char_count`, `word_count`, `quality_band`, `quality_score`,
`reason_codes`, `dedup_family_id`, `split_bucket` (0..99), `domain`, `rights_status`, `license`, `source_path`, `source_sha256`, `source_key`.

- `phap_luat`: `vbpl_id`, `source_used` (`site` / `hf`), `flag`, `so_hieu`, `loai_van_ban`, `co_quan_ban_hanh`, `ngay_ban_hanh`, `ngay_co_hieu_luc`, `ngay_het_hieu_luc`, `hieu_luc`, `linh_vuc`, `pham_vi`, `ngon_ngu_id`, `lineage_url`.
  Ngày ở dạng `dd/mm/yyyy`; nhiều trường có thể rỗng.
- `phap_luat_legacy`: `legacy_id`, `so_hieu`, `title`, `loai_van_ban`, `ngay_ban_hanh` (`yyyy-mm-dd`), `co_quan_ban_hanh`, `hieu_luc`, `lineage_url`. Giá trị `loai_van_ban` và `hieu_luc` của legacy bằng tiếng Anh
  (`Decision`, `In effect`, `Expired` ...), khác bản site; ID legacy **không cùng hệ** với ID của bản hiện hành, nên không ghép theo ID được.
- `cpt_segments_phap_luat`: như `cpt_segments` của các nguồn khác; `title`, `year`, `journal_title` để trống.

## Những gì chưa làm

- **OCR PDF:** 9.457 văn bản `pdf_ocr` và 4.382 văn bản `none` chưa có chữ nên chưa vào kho (hoãn, NS-41). Kiểm kê PDF (V-36) chưa làm.
- **Tiền tố tình trạng hiệu lực** trong văn bản huấn luyện (NS-42, hướng b, V-35): hiện chỉ có cột `hieu_luc`; mô hình huấn luyện trên chữ thuần sẽ không biết văn bản đã hết hiệu lực.
- **Contamination** với benchmark luật (VMLU phần luật ...) chưa quét (V-38); phải làm trước khi huấn luyện.
- **Legacy** chưa quyết định đưa vào cơ cấu huấn luyện (K-33); 90.691 văn bản legacy đã bị đánh trùng với bản site hoặc trong nội bộ legacy.
- Ngưỡng chất lượng chốt bằng mẫu đọc tay, chưa đo bằng nhãn chuẩn; bảng toàn số và biểu mẫu chấm chấm bị loại ở band D là có chủ ý.
- Văn bản trùng nội dung với nguồn khác (VJOL, VISTA) chỉ được dedup ở vòng 2 toàn cục, hạng ưu tiên của `phap_luat` thấp nhất sau VJOL / SEA / stbook.

## Bản quyền và cách dùng

Văn bản quy phạm pháp luật không thuộc đối tượng bảo hộ quyền tác giả (Điều 15 Luật Sở hữu trí tuệ). Theo bảng nguồn của dự án (`SOURCES.md`), bộ tổng hợp `th1nhng0/vietnamese-legal-documents` được khai là CC BY 4.0 (cần ghi nguồn: Thịnh Ngô, DOI 10.57967/hf/8598, dữ liệu gốc từ vbpl.vn của Bộ Tư pháp). Điều khoản sử dụng của chính `vbpl.vn` **chưa được xem xét** (crawl bằng JSON gateway, không tuân thủ `robots.txt`, quyết định của chủ dự án NS-24), và cột `license` của từng dòng vẫn ghi "điều khoản của dataset chưa xem" (chưa cập nhật theo bảng nguồn). Vì vậy repo giữ private và chỉ dùng cho nghiên cứu nội bộ. Gỡ một văn bản: mở thảo luận (Community) của repo kèm `vbpl_id` hoặc `legacy_id`.
