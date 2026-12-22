---
pretty_name: Kho ngữ liệu học thuật tiếng Việt (VJOL + VISTA + giáo trình)
language:
- vi
- en
license: other
task_categories:
- text-generation
size_categories:
- 1M<n<10M
tags:
- vietnamese
- scientific-papers
- textbooks
- pretraining
- continued-pretraining
- ocr
configs:
- config_name: vjol
  data_files: data/vjol/*.parquet
  default: true
- config_name: vista
  data_files: data/vista/*.parquet
- config_name: giao_trinh
  data_files: data/giao_trinh/*.parquet
- config_name: phap_luat
  data_files: data/phap_luat/*.parquet
- config_name: phap_luat_legacy
  data_files: data/phap_luat_legacy/*.parquet
- config_name: tulieuvankien
  data_files: data/tulieuvankien/*.parquet
- config_name: anle
  data_files: data/anle/*.parquet
- config_name: sea_instruct_2602
  data_files: data/sea_instruct_2602/*.parquet
- config_name: sea_pile_v2
  data_files: data/sea_pile_v2/*.parquet
- config_name: sea_lion_pile_v1
  data_files: data/sea_lion_pile_v1/*.parquet
---

# Kho ngữ liệu học thuật tiếng Việt (VJOL + VISTA + giáo trình)

> **Bản xem trước (v0).** VJOL và VISTA mới chạy CPU: chưa OCR bằng GPU, chưa bật chấm perplexity và sửa chữ bằng mô hình ngôn ngữ.
> Giáo trình: **bản 2026-12-22, đã OCR gần hết** (gộp 3 phần; gốc đã bỏ slide và sách tiếng Anh). 58.442 trang scan của phần bổ sung đã được OCR bằng Qwen3.5-9B, nên mọi tệp đều đã có trong kho. Còn 4.432 trang (khoảng 2,8% số trang) bị bỏ trống: kiểm tra phát hiện chúng OCR sai và chúng đang chờ OCR lại. Khi các trang này được bổ sung, số dòng, id đoạn và số token sẽ còn thay đổi.

*English summary: ~1.29B Qwen3 tokens of Vietnamese (plus English) academic text extracted from PDFs and slides of three sources:
two Vietnamese journal portals (VJOL, VISTA) and a collection of university textbooks. The text is cleaned, language-filtered,
quality-scored and deduplicated, with per-document metadata. One shared ETL pipeline, source-specific extraction. Rights are NOT
cleared: see "Bản quyền và cách dùng". Repository `vi-corpus-etl/vi-scientific-corpus` (private).*

Văn bản trích từ PDF và slide của ba nguồn, đã làm sạch, lọc ngôn ngữ, chấm chất lượng và khử trùng lặp, kèm metadata. Đây là ngữ liệu thô
cho huấn luyện tiếp tục (CPT), chưa gắn nhãn tác vụ. Các tệp gốc chỉ được **xử lý**, không thu thập lại ở đây.

## Tài liệu trong repo

| Tệp | Nội dung |
|---|---|
| `README.md` (tệp này) | tổng quan, pipeline ETL chung, cột, cách dùng, bản quyền |
| [README_vista_vjol.md](README_vista_vjol.md) | pipeline chi tiết của hai nguồn bài báo VJOL và VISTA (từng bước, số đo, hạn chế) |
| [README_giao_trinh.md](README_giao_trinh.md) | pipeline chi tiết của giáo trình đại học (từng bước, số đo theo ngành và định dạng, hạn chế) |
| [README_anle.md](README_anle.md) | pipeline chi tiết của bản án / án lệ (`anle`: PDF gốc, làm sạch, che PII, dedup, số đo, hạn chế) |
| [README_sea.md](README_sea.md) | pipeline của ba bộ SEA (`sea_instruct_2602`, `sea_pile_v2`, `sea_lion_pile_v1`: dedup, số đo, hạn chế) |
| [README_vbpl.md](README_vbpl.md) | pipeline chi tiết của văn bản pháp luật (`phap_luat`, `phap_luat_legacy`: crawl vbpl.vn, gộp, dedup theo định danh, số đo, hạn chế) |
| [README_tulieuvankien.md](README_tulieuvankien.md) | pipeline chi tiết của tư liệu văn kiện (`tulieuvankien`: văn kiện Đảng, pháp luật, sách, tin bài; chạy CPU, chưa OCR) |

## Các config

| config | nguồn | số dòng | token (Qwen3) |
|---|---|---|---|
| `vjol` (mặc định) | bài báo của `vjol.info.vn` | 905.636 đoạn của 166.164 bài | 1.017.171.144 |
| `vista` | bài báo của `sti.vista.gov.vn` | 194.432 đoạn của 37.972 bài | 216.990.130 |
| `giao_trinh` | giáo trình đại học (Google Drive, gộp 3 phần), đã OCR | 72.039 đoạn của 744 tài liệu | 82.721.669 |

**Văn bản pháp luật** là nhóm config riêng, không nằm trong tổng ba nguồn học thuật ở trên: `phap_luat` (555.055 đoạn của 148.543 văn bản, 632.049.770 token; vbpl.vn gộp dataset HF), `phap_luat_legacy` (1.713.396 đoạn của 426.809 văn bản, 2.220.432.333 token; `legacy_content` của dataset HF); đoạn sạch ngay sau bước dedup. Chi tiết, số đo và hạn chế: [README_vbpl.md](README_vbpl.md).

**Bản án, án lệ** (`anle`, config riêng): 11.685 đoạn của 1.661 văn bản, khoảng 12,99M token, đoạn sạch ngay sau bước dedup. Chi tiết, số đo và hạn chế: [README_anle.md](README_anle.md).

**SEA (AI Singapore)**: phần tiếng Việt của SEA-Instruct, SEA-PILE v2 và SEA-PILE v1 (mC4), mỗi bộ một config, đoạn sạch ngay sau bước dedup. Chi tiết, số đo và hạn chế: [README_sea.md](README_sea.md).

**Tư liệu văn kiện** (`tulieuvankien.dangcongsan.vn`) là nhóm config riêng: `tulieuvankien` (94.439 đoạn của 3.888 văn bản, 112.993.991 token; sách, văn bản quy phạm, văn kiện Đảng, tin bài; **chạy CPU, chưa OCR**, quyền chưa rõ; đoạn sạch ngay sau bước dedup). Chi tiết: [README_tulieuvankien.md](README_tulieuvankien.md).

Cả ba nguồn dùng đoạn sạch (~1.000 token); lọc theo `source_key` nếu cần.
Tổng ba nguồn là 1.172.107 đoạn và 1.316.882.943 token.

| | VJOL | VISTA | giáo trình |
|---|---|---|---|
| loại tài liệu | bài báo khoa học | bài báo khoa học | sách giáo trình, bài giảng |
| định dạng gốc | PDF | PDF | PDF, docx, doc, pptx |
| token tiếng Việt / tiếng Anh | 904,2 triệu / 112,9 triệu | 206,1 triệu / 10,9 triệu | 81,1 triệu / 1,7 triệu |
| khoảng thời gian | 1973-2026 | 2004-2026 | không có cột năm |
| metadata | tiêu đề, tạp chí, năm, DOI, từ khoá | tiêu đề, tác giả, tạp chí, năm, lĩnh vực | ngành, môn (từ thư mục) |
| band chất lượng (A / B / C, số đoạn) | 893.271 / 11.617 / 748 | 192.117 / 2.232 / 83 | 71.107 / 732 / 200 |
| che email / số điện thoại | có | có | **chưa** |
| tài liệu thiếu trang (chưa OCR) | 2.334 bài | 8 bài | 286 tài liệu (4.426 trang OCR sai, chờ OCR lại) |
| chi tiết | [README_vista_vjol.md](README_vista_vjol.md) | [README_vista_vjol.md](README_vista_vjol.md) | [README_giao_trinh.md](README_giao_trinh.md) |

```python
from datasets import load_dataset
repo = "vi-corpus-etl/vi-scientific-corpus"
ds = load_dataset(repo, "vjol", split="train", streaming=True)        # hoặc "vista", "giao_trinh"
```

Repo là private: cần đăng nhập (`huggingface-cli login` hoặc biến `HF_TOKEN`) với tài khoản được thêm vào tổ chức.

## Pipeline ETL chung

Ba nguồn có cách **trích chữ** khác nhau (bước A), nhưng từ bước B trở đi dùng chung một pipeline (mã trong repo `vi-corpus-etl`, các giai đoạn
nối với nhau qua Parquet trên đĩa, mỗi giai đoạn có vân tay tham số nên đổi tham số thì chạy lại đúng phần bị ảnh hưởng). VJOL / VISTA chạy hoàn toàn bằng CPU ở bản này; giáo trình đã qua OCR GPU.

| Bước | Việc | Ghi chú |
|---|---|---|
| A1 | Kiểm kê tệp gốc | gom tệp trùng nội dung theo sha256 |
| A2 | Trích lớp chữ | PyMuPDF cho PDF; chuyển đổi cho pptx, doc, docx; đổi font tiếng Việt đời cũ (TCVN3) sang Unicode theo từng trang |
| A3 | OCR bằng GPU cho trang scan và trang chữ hỏng | VJOL / VISTA: **chưa chạy ở v0**, trang cần OCR thành trang rỗng; giáo trình: đã chạy 109.958 trang (Qwen3-VL-8B 54.171, Qwen3.5-9B 55.013, PaddleOCR + VietOCR 761), 4.432 trang OCR sai chờ chạy lại |
| A4 | Dựng bản ghi và làm sạch ở mức tài liệu | bài báo: bìa, mục lục, tài liệu tham khảo, tiêu đề tạp chí chạy; sách: tiêu đề / số trang lặp, ghép dòng |
| A5 | Nối metadata | VJOL, VISTA theo `article_id` / `publication_id`; giáo trình theo cấu trúc thư mục |
| B1 | prepare | chuẩn hoá Unicode NFC, xoá dòng lặp, cắt đoạn theo token Qwen3 (mục tiêu 1.024, tối đa 2.048) |
| B2 | language | fastText `lid.176` theo đoạn; giữ tiếng Việt và tiếng Anh |
| B3 | quality | điểm 0-100, band A/B/C/D, reason code; band D bị loại |
| B4 | dedup vòng 1 | exact + fuzzy (MinHash) + bao hàm + đoạn y hệt, theo tài liệu gốc |
| B5 | dedup vòng 2 toàn cục | gộp dấu vân tay của các phần và các nguồn VJOL, VISTA; **giáo trình chưa tham gia** vòng này |
| B6 | finalize | `clean.parquet`, `split_bucket`, audit lineage |

Nguyên tắc chung: mỗi trang đọc tối đa hai lần (CPU rồi, nếu cần, OCR); trích chữ làm một lần và lưu checkpoint theo sha256 của tệp; làm sạch ở
mức tài liệu làm lúc đọc checkpoint nên sửa luật không phải trích lại; kho **không** chia sẵn train/val/test (xem `split_bucket`).

**Chất lượng** (bước B3): điểm bắt đầu từ 100 và bị trừ theo lỗi; lỗi cứng (`too_short`, `low_alpha`, `garbled_font`, `lost_diacritics`,
`private_use_chars`, `repeated_ngrams`, ...) đẩy đoạn xuống band D; lỗi mềm chỉ trừ điểm.

| Band | Điểm | Trong kho |
|---|---|---|
| A | ≥ 85 | có |
| B | ≥ 70 | có |
| C | ≥ 55 | có (dùng thận trọng) |
| D | còn lại | không |

**Khử trùng lặp** (bước B4, B5): một họ trùng giữ một bản; khi trùng giữa nguồn, VJOL được ưu tiên hơn VISTA. Mỗi đoạn có `dedup_family_id`;
`split_bucket = băm(dedup_family_id) % 100` để cắt train/val/test sau này theo họ trùng, các tài liệu gần trùng luôn rơi cùng một phía.

Chi tiết từng bước, ngưỡng và số đo thật của từng nguồn: [README_vista_vjol.md](README_vista_vjol.md) cho VJOL / VISTA,
[README_giao_trinh.md](README_giao_trinh.md) cho giáo trình.

## Cột

Chung cho `vjol`, `vista`, `giao_trinh`: `doc_id` (đoạn), `parent_doc_id` (tài liệu), `chunk_index`, `text`, `language` (`vi`/`en`, fastText lid.176
theo đoạn), `lang_score`, `token_count`, `char_count`, `word_count`, `quality_band` (A tốt nhất, rồi B, C; band D đã bị loại),
`quality_score`, `reason_codes` (lý do trừ điểm), `dedup_family_id`, `split_bucket` (0..99), `domain`, `rights_status`, `license`,
`source_path`, `source_sha256`, `source_key`.

Cột riêng theo nguồn (làm phẳng từ metadata, có thể rỗng khi không nối được metadata):
- `vjol`: `title`, `journal_title`, `journal_slug`, `year`, `doi`, `keywords`, `article_id`, `galley_id`, `metadata_found`.
- `vista`: `title`, `title_en`, `authors`, `journal_title`, `issn`, `issue_number`, `page_range`, `year`, `keywords`,
  `research_field_code`, `research_field_name`, `document_type`, `publication_id`, `publication_ids` (+ `shared_pdf`).
- `giao_trinh`: `format` (định dạng tệp gốc), `nganh`, `mon`, `pages`, `ocr_pages`, `ocr_flagged_pages`. Không có `year`, `journal_title`, `doi`, `title`.
- VJOL và VISTA: `pdf_pages`, `garbled_pages` (số trang bị phát hiện lỗi font: kém tin cậy hơn, có thể lọc theo cột này).
- Cả ba: `no_text_layer_pages` (số trang không có lớp chữ nên chưa có văn bản).


## Hạn chế đã biết

- **VJOL và VISTA chưa OCR bằng GPU**: trang scan không có lớp chữ bị bỏ qua, văn bản của các tài liệu đó thiếu những trang này (cột `no_text_layer_pages`).
  Nặng nhất ở VISTA (62% trang cần OCR, nên chỉ 37.972 bài vào kho). Giáo trình còn 4.432 trang bị bỏ trống vì OCR sai (bọc chữ trong LaTeX, bịa công thức, dịch sang tiếng Anh, thiếu chữ) và đang chờ OCR lại; 286 tài liệu thiếu các trang này.
- Ngưỡng chất lượng, ngôn ngữ và dedup là bản đầu, chưa tinh chỉnh; band C nên dùng thận trọng.
- Văn bản còn lỗi trích xuất rải rác (công thức, bảng, chữ ghép / dính, thứ tự đọc bị đảo ở slide và bố cục nhiều cột).
- **Che thông tin cá nhân chỉ có ở VJOL và VISTA** (email → `<EMAIL>`, số điện thoại → `<PHONE>`); giáo trình **chưa che**, một phần đoạn có email giảng viên.
- Dedup vòng 2 toàn cục chưa gồm giáo trình, nên giáo trình chưa được khử trùng lặp với hai nguồn bài báo.
- Không chia train/val/test ở tầng ngữ liệu; dùng `split_bucket`.
- Tài liệu song ngữ Việt-Anh nằm trong cùng đoạn; `language` là nhãn của cả đoạn.

## Bản quyền và cách dùng

**Bản quyền chưa được làm rõ ở cả ba nguồn.**

- **VJOL, VISTA**: nội dung bài báo thuộc về tạp chí và tác giả; ngữ liệu này không kèm giấy phép từ họ (`rights_status = unknown`,
  `license = "chưa rõ (bản quyền thuộc tạp chí / tác giả)"`).
- **Giáo trình**: nội dung thuộc tác giả và nhà trường; nguồn Google Drive là các tệp do nhiều người chia sẻ (`rights_status` quarantine).

Chỉ dùng cho nghiên cứu nội bộ; không giả định được phép phân phối lại hay dùng thương mại; repo được giữ ở chế độ private. Chủ sở hữu muốn gỡ tài
liệu: mở thảo luận (Community) của repo này kèm `article_id` / `publication_id` (bài báo) hoặc `source_path` / `doc_id` (giáo trình), tài liệu sẽ được
xem xét gỡ ở bản sau.
