# Kế hoạch xử lý `phap_luat` (+ `phap_luat_legacy`) qua pipeline chung

> Viết 2026-11-28. Việc cụ thể và vòng lặp ngưỡng nay ở `docs/project/TASKS.md` mục E6 (NS-39…NS-43); mục 8 dưới đây đã chốt: K-29 bỏ, K-34 hoãn OCR, K-35 giữ hết + tiền tố hiệu lực (hướng b). Căn cứ: `docs/project/TASKS.md` mục E (V-xx), `DECISION_LOG.md` NS-01, NS-24, NS-31…NS-38, và số đo thật trong
> `data/processed/phap_luat/merge_report.json`, `data/processed/phap_luat_legacy_check/`, `data/processed/pipeline_runs/phap_luat_smoke/`
> (smoke 300 + 300 văn bản). Đây là **kế hoạch** (đã thực hiện: cả kho chạy 2026-11-28, kết quả ở mục 10, NS-47; quyết định từ NS-39 đã chốt); điểm cần chốt nằm ở mục 8.
> Mã việc mới đặt là `V-27…V-45` (tiếp V-26 của `TASKS.md`).
> **Trạng thái 2026-12-17**: cả kho đã chạy (2026-11-28, mục 10): `phap_luat` 555.055 đoạn / 632,05M token Qwen3, `phap_luat_legacy` 1.713.396 đoạn / 2,22B token; đã đẩy HF (config `phap_luat`, `phap_luat_legacy`, `README_vbpl.md`) và MinIO `processed/phap_luat/cpu/` (không còn `cpt_segments`, push rule 2026-12-04). Cả hai nguồn nằm trong `exempt_sources` của stage `content` (FW-C3). Raw local (`raw/phap_luat`, `raw/phap_luat_legacy`, `raw/vbpl` đã xoá theo NS-105 / NS-106, bản MinIO còn). Chưa làm: OCR 9.457 văn bản chỉ có PDF (mục 4, V-17/V-36), tiền tố hiệu lực (V-35), quét contamination (V-38), K-32/K-33. Mục 1-9 là kế hoạch viết trước khi chạy; "đã thực hiện" xem mục 10.

## 1. Hiện trạng (đã có, không làm lại)

| Thứ | Vị trí | Số đo |
|---|---|---|
| Raw HF `th1nhng0/vietnamese-legal-documents` | `raw/phap_luat/data/{metadata,content,relationships}.parquet` | 0,8 GB, 171.556 ID |
| Raw `legacy_content` | `raw/phap_luat_legacy/legacy/{content,metadata}.parquet` | 3,5 GB, 518.235 văn bản chữ thuần |
| Raw crawl vbpl.vn | `raw/vbpl/doc/**.json.gz`, `raw/vbpl/pdf/<2 ký tự>/<id>/*.PDF` (đuôi **viết hoa**), `manifest.jsonl` | 174.317 ok, 458 lỗi 500 bỏ qua (NS-35), 8.788 PDF |
| Bảng gộp | `processed/phap_luat/phap_luat_merged.parquet` | 175.538 ID: `site` 160.553 · `hf` 1.146 · `pdf_ocr` 9.457 (chưa có chữ) · `none` 4.382 |
| Adapter ingest | `vi_corpus/vbpl/records.py` (`phap_luat` = dòng `site`/`hf`; `phap_luat_legacy`) | đã test |
| Hồ sơ pipeline | `PROFILES["phap_luat"]` = `min_words=30, cross_line_clean=False`; `SOURCE_PRIORITY` phap_luat 3, legacy 4 | ngưỡng chưa kiểm |
| Smoke | `pipeline_runs/phap_luat_smoke` (đến hết dedup) | chạy được; 0 trùng vì chỉ 300 văn bản |

Quy mô ước (từ smoke, ~3,5 nghìn token / văn bản hiện tại, ~3,1 nghìn / văn bản legacy): hiện tại ≈ **0,6 tỷ token**, legacy ≈ **1,6 tỷ token**
trước dedup. Dedup sẽ cắt nhiều ở legacy (mục 5), nên đóng góp thật cho mốc W7 ≥ 10B clean khoảng **0,6–1,2 tỷ**; nguồn này nhỏ, giá trị là chất lượng
và tính "kiến thức có cấu trúc", không phải khối lượng.

## 2. Việc pipeline chung chưa làm được cho nguồn này (chặn chạy cả kho)

Smoke chỉ chạy được vì lấy mẫu. Chạy **toàn bộ** thì vướng:

| # | Vướng | Bằng chứng | Hướng xử lý |
|---|---|---|---|
| G1 | `--take-all` từ chối nguồn không chunked (`take_all_mix` ném `ValueError`) | `scripts/run_pipeline.py:55-65` | cho `phap_luat*` vào danh sách "lấy hết được" (cờ trong `SourceProfile`, vd `take_all_ok=True`), không dựa vào `chunked` |
| G2 | `--shard` chỉ cho `vjol`/`vista` (kiểm ở `run_pipeline.py:139` và `ingest.iter_book_source`) | cùng chỗ | thêm shard theo băm của `id` (như `in_shard` của VJOL, `vi_corpus/vjol/records.py:147`) vào `iter_records` / `sample_records` của `vbpl/records.py`; mở cổng ở `run_pipeline.py` |
| G3 | `_merged_records` đọc **nguyên cột** `content_html` (8,4 tỷ ký tự) mỗi lần gọi; smoke đo RSS đỉnh **20,6 GB** chỉ với 600 văn bản | `vbpl/records.py:_merged_records`, `manifest.json` `peak_rss_mb` | đọc theo `iter_batches` / row group, đổi HTML từng lô; legacy cũng vậy (`_legacy_table` nạp cả `content.parquet` 3,5 GB nén) |
| G4 | **HTML → chữ làm hỏng bảng**: ô bảng chứa `<p>` bị tách thành từng dòng, rồi `in_doc_line_clean` xoá các dòng ngắn lặp (“Đồng/cây” 701 lần, “cái”, “-”, số…): 114.393 ký tự bị xoá trên 300 văn bản (~2,2%) toàn là nội dung bảng (giá, mức phạt, biểu thuế) | `manifest.json` → `prepare.lines.per_source.phap_luat.top_removed` | (a) `html_to_paragraphs` dựng **một dòng một hàng bảng** (`ô | ô | ô`) kể cả khi ô chứa `<p>`; (b) `keep_table_cells=True` trong hồ sơ; (c) nâng `INGEST_VERSION` |
| G5 | Mỗi dòng cách nhau một dòng trống (`\n\n`, ~50% số `\n`), vì `<p>` lồng `<div>` cộng hai lần xuống dòng | đếm trên mẫu: 60.543 `\n\n` / 121.707 `\n` | gộp: đoạn = một `\n`; chỉ giữ dòng trống ở ranh giới Chương / Mục / Điều. Chỉ làm sau khi có test so trước-sau |
| G6 | Chưa có lấy chữ cho **9.457 văn bản `pdf_ocr`** (V-17 chưa làm) | `merge_report.json`; 8.788 PDF đã tải, ~670 văn bản không có PDF (404 / `file_missing` / `not_pdf`) | mục 4 |
| G7 | `meta` của `phap_luat` chỉ có `vbpl_id`, `source_used`, `flag`, hai sha256; **không có** số hiệu, loại văn bản, cơ quan ban hành, ngày, hiệu lực (legacy thì có) | `vbpl/records.py:_merged_records` | nối `raw/phap_luat/data/metadata.parquet` + trường từ JSON gateway (UUID chỉ có trên site) theo `id` |
| G8 | Ngưỡng chất lượng viết cho văn xuôi web: `repetitive` (`rep_trigram > 0.3`, −20 điểm) bắn **33%** đoạn pháp luật (smoke: 406/1.218), vì “Căn cứ … số …/…/NĐ-CP ngày …” là khuôn thật; band D 5,8% (site) và 10,1% (legacy) | `04_quality.parquet` | mục 3.4: hiệu chỉnh riêng cho pháp luật, không nới toàn cục |
| G9 | Smoke dùng `--lang-model heuristic`; chưa chạy fastText thật | `manifest.json` `language.model` | chạy `fasttext:lid.176` |
| G10 | Dedup chưa thử ở quy mô thật; ngưỡng fuzzy 0,8 có nguy cơ gộp nhầm các văn bản **khác nhau nhưng cùng khuôn** (quyết định bãi bỏ, công bố danh mục…) | `dedup_probe.json` cho legacy: 452/1.000 cặp ≥ 0,8 | **Đã đo và sửa (V-33, NS-45, 2026-11-28)**: ngưỡng 0,8 chung gộp nhầm ~50% văn bản bị loại trong riêng bảng site; thay bằng ngưỡng theo định danh, mục 3.5 |

## 3. Thiết kế từng stage

Luồng: `merge (đã có) → [OCR PDF] → ingest → prepare → language → quality → dedup vòng 1 → [content, kế hoạch NS-55] → dedup toàn cục → finalize (knowledge unit, cpt_segments, audit, report)`.
Mọi stage dùng nguyên khung `vi_corpus/pipeline/` (vân tay stage, chạy lại tự động khi đổi tham số).

### 3.1 Ingest (V-27, V-28, V-29)

- Hai nguồn riêng trong `cfg.mix`: `phap_luat` (bảng gộp) và `phap_luat_legacy`. Giữ riêng vì ID legacy không cùng hệ ID (NS-38).
- Sửa G1–G5, G7 như bảng trên. Bản ghi giữ lineage: `source_path` = bảng gộp / legacy, `meta` = `vbpl_id`, `source_used`, `flag`, `site_sha256`, `hf_sha256`
  + mới: `so_hieu`, `loai_van_ban`, `co_quan_ban_hanh`, `ngay_ban_hanh`, `hieu_luc` (còn / hết / chưa), `ngon_ngu_id` (`vbpqta_` = bản dịch), `url` (`https://vbpl.vn/van-ban/chi-tiet/<slug>--<id>` hoặc `hf@<revision>`).
- **Không loại văn bản hết hiệu lực** (NS-01 “dùng full”); chỉ gắn `hieu_luc` vào meta để cắt sau.
- Shard: 64 phần theo băm `id` (kích thước ≈ 2.700 văn bản hiện tại + 8.100 legacy mỗi phần). Dedup vòng 1 chỉ so trong phần, vòng 2 toàn cục lo phần còn lại, đúng như VJOL/VISTA.

### 3.2 Prepare

- Chuẩn hoá Unicode / khoảng trắng như mọi nguồn (`normalize.py`).
- `chunked=False, split_long=True`: văn bản > 2.048 token bị cắt theo quy tắc chung. Smoke: 300 văn bản hiện tại → 1.218 đoạn, 300 legacy → 904 đoạn (trung vị ~1.030 token / đoạn). Một Luật / Bộ luật dài 100k+ token thành hàng chục đoạn; `cpt_segments` nối lại theo `parent_doc_id` (T-07) nên không mất mạch cho huấn luyện.
- **Điểm cần kiểm**: chỗ cắt phải ưu tiên ranh giới “Điều …” / “Chương …” (xem `chunk.py`; hiện cắt theo đoạn + token). Việc này là V-31: đo tỷ lệ đoạn bắt đầu giữa một Điều trên mẫu 200 văn bản dài; nếu > 30% thì thêm ranh giới ưu tiên cho profile pháp luật.
- `in_doc_line_clean`: bật nhưng sau khi sửa G4 và `keep_table_cells=True`. Dòng tiêu ngữ lặp (“CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM / Độc lập – Tự do – Hạnh phúc”) mỗi văn bản một lần nên không bị xoá.
- `cross_line_clean=False` giữ nguyên (điều khoản lặp giữa văn bản là nội dung, không phải boilerplate web).

### 3.3 Language

- `fasttext:lid.176`, `allowed_langs=("vi",)`. Bản dịch tiếng Anh `vbpqta_*` (10.953 văn bản ≈ 6% corpus) tự bị `lang_not_allowed`, đúng NS-37 “tạm giữ trong raw, khả năng cao bỏ khỏi corpus”.
- Quyết định giữ / bỏ chính thức vẫn ở K-29 (mục 8). Nếu sau này muốn làm cặp Anh–Việt: các đoạn bị loại vẫn nằm trong `04_quality.parquet` kèm `reason_codes`, không cần chạy lại ingest.
- Nhiều văn bản pháp luật có bảng biểu mẫu và tên riêng nước ngoài nên `mixed_language` / `low_lang_score` dễ bắn nhầm; khi đã có fastText thật mới xét có hạ `min_lang_score` (dự kiến 0,5 như giáo trình) hay không.

### 3.4 Quality (V-32: hiệu chỉnh)

Hồ sơ `phap_luat` hiện dùng ngưỡng web. Đề xuất hiệu chỉnh **qua cờ trong `SourceProfile`** (không sửa hằng số toàn cục, để các nguồn khác không đổi):

1. `repetitive`: thêm trường `rep_trigram_soft` / `rep_trigram_hard` trong profile; pháp luật nâng ngưỡng mềm từ 0,3 lên mức đo được (đề xuất bắt đầu 0,45), ngưỡng cứng (vòng lặp thật do lỗi crawl, chữ lặp hàng trăm lần) giữ 0,5 / `RAW_REPEAT_HARD=0,8`.
2. `digit_heavy`, `symbol_heavy`, `low_alpha`: bảng giá, biểu thuế, danh mục mã số là nội dung. Đo phân bố trên mẫu 5.000 đoạn, đặt ngưỡng ở phân vị 99,5 của đoạn “sạch” chứ không dùng ngưỡng web.
3. Giữ nguyên mã cứng: `lang_not_allowed`, `replacement_chars`, `too_short` (30 từ), `empty`.
4. **Cách hiệu chỉnh** (theo R-11, không đoán): lấy 300 đoạn band D + 300 đoạn band B có `repetitive` của site và 300 của legacy; chủ dự án (hoặc LLM judge theo `scripts/make_judge_sample.py`) gắn nhãn “rác / dùng được”; chọn ngưỡng sao cho ≤ 2% đoạn dùng được bị loại. Kết quả ghi vào `DECISION_LOG`.
5. Legacy có thêm mã riêng cần xem: `low_alpha` (25/904), `odd_word_length`, `lost_letters`, và “ngày bị tách chữ số” (đã biết ở NS-38). Đây là lỗi crawl cũ của dataset; đo tỷ lệ rồi quyết sửa (nối lại chữ số) hay chỉ gắn nhãn.

`odd_words` và `perplexity`: tắt (dành cho OCR lỗi font của VJOL). Riêng `pdf_ocr` (mục 4) bật `odd_words` vì là OCR.

### 3.5 Dedup (V-33, V-34)

Pháp luật có ba kiểu trùng thật, và một kiểu **trông trùng mà không phải**:

| Kiểu | Ví dụ | Bắt bằng |
|---|---|---|
| Cùng văn bản, hai nguồn (site + legacy) | legacy 128.553 cặp cùng số hiệu + ngày | exact + fuzzy + L1 bao hàm |
| Bản hợp nhất / bản sửa đổi chứa lại nguyên văn bản gốc | Luật sửa đổi, VBHN | L1 bao hàm (một chiều ≥ 0,9) |
| Văn bản nằm trọn trong văn bản khác | probe legacy: 343 cặp chỉ bắt được bằng bao hàm | L1 bao hàm |
| **Không trùng, chỉ cùng khuôn** | “Quyết định bãi bỏ Quyết định số …”, “Công bố danh mục thủ tục hành chính …” | không được gộp |

- Giữ thứ tự ưu tiên `phap_luat (3) > phap_luat_legacy (4)` (đã có). Số liệu từ probe (mẫu 1.000 cặp B): 452 cặp Jaccard ≥ 0,8; 794 cặp bao hàm ≥ 0,9 một chiều; 343 cặp fuzzy bỏ sót nhưng bao hàm bắt được. Kỳ vọng: phần lớn nhóm B (128.553) và một phần nhóm C (88.881) bị loại; nhóm D (301.167 chỉ có ở legacy) hầu như còn.
- **Rủi ro G10**: dedup theo **đoạn** (sau chunk) ở nguồn có khuôn quá giống nhau có thể loại các văn bản ngắn thật. Cách kiểm trước khi tin kết quả: chạy dedup trên một shard, rồi lấy 100 cặp bị gộp có độ dài < 600 token và đọc tay; nếu > 5% là nhầm thì với `phap_luat*` nâng ngưỡng fuzzy (0,8 → 0,9) hoặc bắt buộc cùng `so_hieu` / cùng ngày mới được gộp bằng fuzzy.
- Dedup toàn cục (vòng 2) so với **mọi nguồn khác** (SEA, stbook, VJOL…). Văn bản pháp luật trích trong sách và SEA-PILE sẽ bị bắt ở mức đoạn; theo R-15 bản ưu tiên cao hơn thắng. Kết quả cần kiểm: pháp luật không được bị thua vô nghĩa vào bản trích dở của web (đoạn trong SEA-PILE thường thiếu số hiệu). Nếu xảy ra, đặt `phap_luat` ưu tiên 1 (cần chủ dự án chốt, mục 8).
- **Kết quả V-33 (2026-11-28, NS-45).** Đo ba việc, đều trên dữ liệu thật:
  1. *Mẫu 500 cặp site↔legacy cùng số hiệu + ngày* (+ 400 văn bản ngắn khuôn mẫu), chạy qua pipeline thật (`scripts/phap_luat/check_dedup.py`, `run_pipeline.py --ids-file`). Ngưỡng 0,8 chung gộp 268/500 cặp, đều đúng (đọc 17 cặp + kiểm hết 268 cặp theo độ bao hàm hai chiều ≥ 0,81), nhưng **bỏ sót** 131 cặp gần trùng.
  2. *Quét toàn bộ 161.699 văn bản site/hf* (MinHash cả văn bản, 30.764 cặp Jaccard ≥ 0,6). Mẫu 400 văn bản ngắn không thấy gộp nhầm vì quá nhỏ; ở quy mô đủ lớn, ngưỡng 0,8 loại **5.155 văn bản (3,19%, 19,4 triệu từ), họ lớn nhất 98 văn bản**, và đọc mẫu cho thấy ~90% cặp khác số hiệu ở J 0,8–0,9 là **văn bản khác nhau cùng khuôn**: "Lệnh công bố Luật X" (123 từ, chỉ khác tên luật), "quyết định thành lập Sở X", "danh mục địa danh tỉnh X", "bảng giá đất huyện X", hàng trăm "quy định chức năng Trường THPT X" của Vĩnh Long (J 0,96–0,98). Union-find còn nối chuỗi chúng thành một họ.
  3. *Nâng ngưỡng thuần túy không dùng được*: ở 0,95 chỉ còn 118/269 cặp site↔legacy đúng (mất 56%).
  
  **Chính sách đã chốt (ngưỡng theo định danh, `SourceProfile.dedup_ident`)**: mỗi văn bản mang `ident` = (số đầu tiên của số hiệu, năm, ngày ban hành) (`doc_ident`); ngưỡng Jaccard theo quan hệ giữa hai văn bản (`RunConfig.ident_thresholds`):

  | quan hệ | ngưỡng | cơ sở đo (toàn bộ 161.699 văn bản) |
  |---|---|---|
  | cùng số + năm + **đúng ngày** | 0,70 | cặp "khác địa phương" (cùng số, khác tỉnh): 2/27 ở J 0,60–0,65, 3/60 ở 0,70–0,75, 1/131 ở 0,75–0,80, 1/173 ở 0,80–0,85 |
  | cùng số + năm, **lệch ngày** | 0,85 | khác địa phương: 29/67 ở 0,75–0,80, 3/55 ở 0,80–0,85, 8/498 ở ≥ 0,85 (1,6%) |
  | khác số hoặc năm (kể cả ident chưa rõ) | 0,99 | 0,97–0,99 vẫn là bảng giá đất huyện khác nhau; ≥ 0,99 là chữ gần như giống hệt (bản đăng trùng sai số hiệu, nội dung trùng do lỗi dữ liệu) |

  Kèm hai thay đổi nhỏ: (a) ứng viên cho nhóm cùng (số, năm) được ghép trực tiếp (không chỉ qua LSH, vì LSH 16×8 chỉ bắt ~62% cặp ở Jaccard 0,7); (b) **L1 bao hàm dùng ngưỡng 0,5 thay 0,8 cho cặp cùng số + năm + ngày** (`ident_contained_frac`), vì đoạn bìa của site và legacy luôn khác định dạng nên bản site cụt (chỉ phần quyết định, thiếu phụ lục) chỉ khớp 1–2/3–6 đoạn dài. Để L1 so được hai nguồn, `clean_legacy_text` giờ dùng chung quy ước dòng trống với `html_to_paragraphs` (`_join_lines`; trước đó legacy có dòng trống giữa MỌI đoạn nên hash đoạn không bao giờ khớp và L1 luôn bằng 0).

  **Kết quả sau khi chỉnh** (cùng mẫu 500 cặp + 400 văn bản khuôn mẫu): 360/500 cặp được gộp (trước 268), 0 gộp nhầm (mọi cặp bị gộp cùng số hiệu + ngày; 0 trong 400 văn bản khuôn mẫu), 47 văn bản `contained` (42 bản site cụt nằm trong bản legacy đầy đủ, 5 chiều ngược lại; trung vị 98% shingle của bản bị loại nằm trong bản giữ). Trên toàn bảng site: loại **2.776 văn bản (1,72%, 8,6 triệu từ, họ lớn nhất 19)** thay vì 5.155; giữ lại 2.556 văn bản (11,1 triệu từ) mà ngưỡng 0,8 chung loại nhầm, loại thêm 177. Còn sót 58 cặp site↔legacy gần trùng (Jaccard 0,5–0,7 nhưng cùng số hiệu + ngày; hạ ngưỡng cùng-ngày xuống 0,65 chỉ thêm ~30 cặp và gộp nhầm ~9% nên không làm) và 61 cặp thật sự khác nhau (cùng số hiệu + ngày nhưng hai văn bản khác, đúng là không gộp). Hệ quả cho kỳ vọng ở trên: **~72% cặp nhóm B bị gộp trong mẫu (360/500; trước 54%)**; phần còn lại phần lớn là bản khác nhau thật hoặc gần trùng chưa đủ ngưỡng, cần đo lại trên cả kho (V-37).
- Họ trùng (`dedup_family_id`) giữ nguyên để chia train/val/test ở mức knowledge unit sau này.

### 3.6 Finalize

- Knowledge unit loại `cpt` cho mọi đoạn `kept`. Không sinh `sft` (không có cặp hỏi–đáp). Việc sinh SFT từ pháp luật (hỏi–đáp theo Điều) nằm ngoài kế hoạch này; ghi vào `docs/training/` nếu muốn.
- `cpt_segments.parquet` nối các đoạn liền nhau theo `parent_doc_id`; metadata (số hiệu, loại, cơ quan, ngày, hiệu lực) đi kèm ở cột riêng (T-09), **không** vào text (`cpt_pack.py` giữ `--use-metadata-prefix` tắt).
- **Contamination** (`contamination.py`): danh sách benchmark đang trống (R-16). Pháp luật là miền dễ rò vào các tập thi luật (phần luật của VMLU, ViLegal-style). Việc cần làm là nhớ quét trước khi huấn luyện W6; không thuộc phạm vi chạy ETL này.
- Audit / report: đủ cột lineage; nguồn này phải đạt ≥ 95% bản ghi có `source_path` + `source_sha256` + `meta.url` (mục tiêu W3).

## 4. OCR 9.457 văn bản chỉ có PDF (V-17, V-35…V-38) — chạy sau, độc lập

Không chặn phần còn lại: văn bản `site`/`hf` đi qua pipeline trước; `pdf_ocr` nối vào sau như một đợt bổ sung (cùng `source_key=phap_luat`, `source_used=pdf_ocr`; dedup vòng 2 lo trùng).

1. **Kiểm kê (CPU, vài phút)**: với 8.788 PDF, đếm trang (PyMuPDF), tách PDF có lớp chữ (khỏi OCR) và PDF scan; nhiều `VanBanGoc_*.PDF` là bản scan công báo. Ước giờ GPU bằng `scripts/count_ocr_pages.py` (mẫu có sẵn). Các văn bản `needs_pdf_ocr` mà **không có PDF** (≈ 669: 404, `file_missing`, `not_pdf`) → `source_used=none`, ghi vào báo cáo.
2. **Trích chữ**: dùng đúng đường của VJOL/VISTA (`vi_corpus/common/pdf_text.py` cho lớp chữ + `CascadePageOcr` trong `vi_corpus/common/ocr_cascade.py` cho trang scan; checkpoint theo sha256, flock theo file, 4 GPU `run_extract_vlm.sh`). Viết một lớp bọc mỏng `scripts/vbpl/extract_pdf.py` + `vi_corpus/vbpl/pdf_extract.py`: đầu vào `raw/vbpl/pdf/**/*.[Pp][Dd][Ff]` (**đuôi viết hoa**, glob phải không phân biệt hoa thường), đầu ra `interim/vbpl_pdf_text/<sha256>.json`. Không phát minh engine OCR mới.
3. Một văn bản có thể có nhiều PDF (`VanBanGoc_*`, `VBHN *`): lấy bản có nhiều chữ nhất, ghi tất cả vào `meta.pdf_files`.
4. **Điều kiện đã biết cần xử lý**: PDF scan văn bản pháp luật có con dấu, chữ ký, bảng, hai cột; trang đầu có quốc hiệu. Cổng chất lượng: dùng chung guard của cascade (`ocr_bakeoff/guard.py`) + `odd_words`; trang flagged → rỗng, không đưa chữ rác vào.
5. **Chi phí**: chưa đo; cổng go/no-go như FinePDFs (NS-29): nếu ước tính > 20 giờ GPU hoặc kỳ vọng < 0,05 tỷ token thì hỏi lại chủ dự án (mục 8). 9.457 văn bản ≈ 5,4% ID nhưng nhiều văn bản trong đó là văn bản cũ ngắn nên token thêm ít.
6. Sau OCR: cập nhật `phap_luat_merged.parquet` (`pdf_ocr` → có `content_text`; bảng hiện chỉ có `content_html`, nên thêm cột `content_text` để adapter không đổi HTML cho dòng này) hoặc đọc thẳng checkpoint ở adapter. **Đề xuất: cột mới trong bảng gộp, ghi lại bằng `merge_phap_luat.py --apply-ocr`** (một chỗ duy nhất làm nguồn sự thật, lineage thống nhất).

## 5. Số liệu cần đo để kết luận (đầu ra của lần chạy đầu)

| Số đo | Cách có | Dùng để |
|---|---|---|
| Số văn bản / đoạn / token sau từng stage, theo `source_used` | `manifest.json`, `summarize_runs.py` | đối chiếu 175.538 → ~161.700 văn bản có chữ → … |
| Tỷ lệ mã `reason_codes` theo nguồn và theo `loai_van_ban` | `quality_stats` | hiệu chỉnh 3.4 |
| Tỷ lệ đoạn bị loại vì trùng, theo cặp (hiện tại↔legacy, hiện tại↔SEA…) | `dedup` manifest | quyết định ưu tiên (mục 8) |
| Nhóm legacy-D còn lại bao nhiêu token | dedup toàn cục | quyết định có đưa legacy vào mix không |
| RSS đỉnh theo phần | `peak_rss_mb` | chọn số phần / JOBS |
| Tỷ lệ đoạn bắt đầu giữa Điều | script V-31 | quyết định ranh giới cắt |

## 6. Runbook (thứ tự chạy)

Không bước nào sửa raw. Dùng `--data-root /home/jovyan/dinh/vi-corpus-etl/data` (hoặc `$SEA_DATA_ROOT`).

```bash
# 0) Test + smoke sau mỗi sửa code (không mạng)
uv run pytest tests/test_vbpl_records.py tests/test_vbpl_merge.py tests/test_prepare_language.py
uv run python scripts/run_pipeline.py --data-root <root> --mix phap_luat=300,phap_luat_legacy=300 --total 600 \
  --tokenizer hf:Qwen/Qwen3-0.6B --lang-model fasttext:lid.176 --embedder none --run-name phap_luat_smoke2

# 1) Mẫu hiệu chỉnh (V-32): 5.000 đoạn mỗi nguồn, chạy tới quality, xem report + gắn nhãn
uv run python scripts/run_pipeline.py --data-root <root> --mix phap_luat=3000,phap_luat_legacy=3000 --total 6000 \
  --embedder none --until quality --run-name phap_luat_calib

# 2) Cả kho, CPU, 64 phần (sau khi G1–G3 xong)
make pipeline-cpu ROOT=<root> SOURCES="phap_luat phap_luat_legacy" SHARDS=64 JOBS=64 STEP=shards
make pipeline-cpu ROOT=<root> SOURCES="phap_luat phap_luat_legacy" SHARDS=64 STEP=dedup       # dedup toàn cục, chung với mọi nguồn đã có trong state/dedup_index/
make pipeline-cpu ROOT=<root> SOURCES="phap_luat phap_luat_legacy" SHARDS=64 JOBS=64 STEP=finalize
make pipeline-cpu ROOT=<root> SOURCES="phap_luat phap_luat_legacy" SHARDS=64 STEP=summary

# 3) OCR PDF (GPU, sau khi có 2), rồi gộp lại + chạy lại phần pdf_ocr
DATA_ROOT=<root> VLLM_BIN=<vllm> ./scripts/vbpl/run_extract_pdf_vlm.sh
uv run python scripts/vbpl/merge_phap_luat.py --data-root <root> --apply-ocr
# chạy lại bước 2: vân tay stage tự nhận ra input đổi, chỉ ingest + sau đó chạy lại
```

Thời gian ước: ingest + prepare + language + quality ≈ 10–15 phút / phần cho ~10.800 văn bản (smoke: 21 s ingest, 7 s prepare, 21 s quality cho 600 văn bản, trên 1 luồng) → ~1–2 giờ cả kho ở 64 song song, RAM mỗi phần vài GB sau khi sửa G3. Dedup toàn cục trên chỉ mục MinHash của mọi nguồn chạy nhanh nhất ở CPU nhiều lõi. OCR: đo ở bước 4.1 rồi mới ước.

## 7. Danh sách việc (đề xuất đưa vào `TASKS.md` mục E)

| Mã | Việc | Phụ thuộc | Cỡ |
|---|---|---|---|
| V-27 | G1: cho `phap_luat*` dùng `--take-all` (cờ hồ sơ); test | — | nhỏ |
| V-28 | G2: `--shard I/N` theo băm `id` cho `phap_luat*`; test hợp các phần = tập đầy đủ, không giao nhau | — | nhỏ |
| V-29 | G3: đọc bảng gộp + legacy theo lô; test RSS không tăng theo số dòng; `INGEST_VERSION` | — | trung bình |
| V-30 | G4, G5: dựng bảng thành `ô \| ô \| ô` một dòng, gộp dòng trống, `keep_table_cells=True`; test với HTML thật có bảng chứa `<p>` (lấy 20 văn bản từ `raw/vbpl` làm fixture) | — | trung bình |
| V-31 | Đo ranh giới cắt đoạn so với “Điều/Chương”, quyết có thêm ranh giới ưu tiên | V-29 | nhỏ |
| V-32 | Hiệu chỉnh quality cho pháp luật (3.4), thêm trường profile, ghi kết quả vào DECISION_LOG | V-30 | trung bình |
| V-33 | Chạy dedup một phần, kiểm tay 100 cặp bị gộp (G10); chốt ngưỡng pháp luật | V-28, V-32 | trung bình ☑ 2026-11-28 (NS-45) |
| V-34 | Nối metadata HF + JSON gateway vào `meta` (G7), cột `hieu_luc` | — | trung bình |
| V-35 | Kiểm kê PDF (trang, lớp chữ / scan, thiếu PDF) và ước giờ GPU | — | nhỏ |
| V-36 | `vi_corpus/vbpl/pdf_extract.py` + `scripts/vbpl/extract_pdf.py` + `run_extract_pdf_vlm.sh` trên `CascadePageOcr` | V-35 | trung bình |
| V-37 | `merge_phap_luat.py --apply-ocr` (cột `content_text`), adapter đọc cột này | V-36 | nhỏ |
| V-38 | Chạy cả kho (mục 6 bước 2), tổng hợp số đo (mục 5), cập nhật `PROGRESS.md`, `SOURCES.md`, `CLAUDE.md` | V-27…V-34 | chạy |
| V-39 | Chạy OCR thật + chạy lại pipeline phần `pdf_ocr` | V-36, V-37, cổng go/no-go | chạy GPU |
| V-40 | Cập nhật sơ đồ `docs/diagrams/` (sub-flow nguồn `phap_luat`) qua `scripts/draw_diagrams.py` | V-38 | nhỏ |

Test bắt buộc (theo quy ước repo, không mạng): `tests/test_vbpl_records.py` mở rộng cho bảng / shard / take-all; `tests/test_prepare_language.py` cho profile mới; test không giao nhau giữa các shard.
Theo CLAUDE.md, trước khi sửa lỗi G3/G4 phải **tái hiện bằng dữ liệu thật** trong một `--data-root` thử (không sửa raw), kể cả `kill -9` giữa chừng để thử chạy lại.

## 8. Điểm cần chủ dự án chốt (kèm đề xuất)

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| K-29 | Bỏ hẳn bản dịch tiếng Anh `vbpqta_*` khỏi corpus (NS-37 “khả năng cao bỏ”) | Bỏ khỏi corpus tiếng Việt (để `lang_not_allowed` tự lọc), giữ trong raw + bảng gộp |
| K-32 | Hạng ưu tiên khi trùng với SEA/VJOL/stbook: hiện `phap_luat` = 3 (cuối) | Đổi lên 1 (cùng SEA): bản chính thống có số hiệu + ngày + tiêu đề thắng bản trích của web. Chỉ đổi nếu đo ở V-33 cho thấy bản pháp luật thua nhầm |
| K-33 | Có đưa `legacy` vào hỗn hợp huấn luyện hay chỉ phần legacy-D (không trùng) | Đưa phần còn lại sau dedup; quyết sau V-38 theo số token thật (NS-38 đã chốt “lấy hết, dedup lọc”) |
| K-34 | Có OCR PDF (V-39) ngay hay hoãn | Hoãn đến khi 4 GPU rảnh sau PP-04 (VJOL/VISTA); quyết bằng số đo V-35 |
| K-35 | Giữ văn bản **hết hiệu lực** trong corpus huấn luyện | Giữ (NS-01), gắn `hieu_luc`; cắt khi dựng mix nếu cần |
| K-36 | Có sinh dữ liệu SFT từ pháp luật (hỏi–đáp theo Điều) | Ngoài phạm vi ETL này; mở mục riêng ở `docs/training/` khi cần |

Những mục trên chưa có trong `DECISION_LOG.md`; ghi vào khi chủ dự án trả lời (mã tiếp theo là NS-39).

## 9. Tiêu chí hoàn thành

1. `uv run pytest` xanh, có test mới cho G1–G5, G7.
2. Cả kho chạy hết bằng `make pipeline-cpu` (64 phần, 0 phần lỗi), báo cáo `summary` có số văn bản / đoạn / token theo `source_used`.
3. Đối chiếu số: ingest = số dòng `site` + `hf` có chữ của bảng gộp (≈ 161.700) + legacy có chữ (≈ 518.000); mỗi chênh lệch có giải thích.
4. ≥ 95% bản ghi `kept` có lineage đủ (`source_path`, `source_sha256`, `meta.url`, `meta.so_hieu` khi có).
5. Kiểm tay: 100 đoạn kept ngẫu nhiên (bảng giữ đủ ô, không còn dòng lặp bị xoá nhầm), 100 cặp trùng (≤ 5% nhầm), 100 đoạn bị loại (≥ 90% đúng là rác / bản dịch / ngoài tiếng Việt).
6. Cập nhật `PROGRESS.md` (mục nguồn mới), `SOURCES.md`, `TASKS.md` (V-27…), `DECISION_LOG.md` (quyết định đã chốt), `CLAUDE.md` (dòng `phap_luat`).

## 10. Kết quả chạy cả kho (V-37, 2026-11-28)

`make pipeline-cpu ROOT=data SOURCES="phap_luat phap_luat_legacy" SHARDS=64 JOBS=64` (256 CPU, không GPU, 30 phút từ 13:42 đến 14:12 UTC).

| | `phap_luat` | `phap_luat_legacy` |
|---|---|---|
| văn bản vào | 161.699 | 518.235 |
| đoạn sau prepare | 596.770 | 2.159.145 |
| band A / B / C / D | 544.681 / 20.238 / 3.385 / 28.466 | 1.948.431 / 122.392 / 25.225 / 63.097 |
| dedup vòng 1 loại (đoạn) | 2.339 | 3.075 |
| dedup vòng 2 loại (đoạn / văn bản) | 10.910 / 2.851 | 379.577 / 90.691 |
| **giữ** (đoạn / văn bản / token Qwen3) | **555.055 / 148.543 / 632.049.770** | **1.713.396 / 426.809 / 2.220.432.333** |
| segment CPT | 151.422 (không còn dùng, không đẩy) | chưa xuất (K-33) |
| RAM đỉnh mỗi phần | 2,8 GB | 4,8 GB |

Vòng 2 chạy trên toàn kho (931.449 văn bản nhóm cpt, họ lớn nhất 53). Điểm đáng chú ý: legacy bị đánh trùng nhiều (90.691 văn bản) vì 128.553 văn bản legacy đã có bản hiện hành (K-30); tỷ lệ band D thấp hơn dự kiến (4,8% / 2,9%) nhờ ngưỡng NS-44. Lỗi gặp khi chạy: `ZeroDivisionError` trong `language.detect_mix` (phần 39), đã sửa. Đã đẩy lên HF (`README_vbpl.md`) và MinIO (`datacrawl/processed/phap_luat/cpu/`). Chưa làm: OCR PDF, tiền tố hiệu lực (V-35), contamination (V-38), quyết định K-32 / K-33.
