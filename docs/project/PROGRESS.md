# Tiến độ so với bảng Milestone Tracker (W1-W8)

> File này đối chiếu từng mục của bảng mục tiêu (ảnh Milestone Tracker, phần việc xử lý dữ liệu) với code và tài liệu hiện có trong repo.
> Cập nhật tay mỗi khi hoàn thành một mục. **Số token lấy từ [`BAO_CAO_TOKEN_2026-12-08.html`](BAO_CAO_TOKEN_2026-12-08.html)** (bảng đối chiếu ở mục 1a); số đoạn lấy từ `audit.json` các lần chạy trong `data/processed/pipeline_runs/`; còn lại theo `docs/project/DECISION_LOG.md` (đến NS-75, 2026-12-08). Số ứng viên knowledge unit, F1... vẫn chưa đo.
> Cập nhật tay mỗi khi hoàn thành một mục. Đánh giá dựa trên code, test (882 test thu thập được ngày 2026-12-04, `uv run pytest`), `docs/project/DECISION_LOG.md` (đến NS-62, 2026-12-04) và lịch sử git. **Các con số mục tiêu (token, số ứng viên, F1...) vẫn chưa được đo trên dữ liệu thật ở quy mô đầy đủ**: kết quả chạy trên server chỉ được ghi vào tài liệu khi chủ dự án báo lại (bảng cuối `docs/project/SERVER_TASK.md`), và bảng đó hiện còn trống.
> Cột "Actual Result" ở ngoài cùng bên phải của bảng gốc bị cắt khỏi ảnh nên chưa được đưa vào đây.
> Cập nhật lần cuối: **2026-12-08** (đưa số token đã đo vào, sửa trạng thái SEA / FinePDFs / giáo trình / `fineweb2_vi`; các bản cập nhật trước: 2026-12-04, 2026-11-26).

Quy ước: ✅ xong | 🟡 mới làm một phần (bản tạm, chưa đạt yêu cầu mở rộng) | ⬜ chưa làm

## 1. Đang ở giai đoạn nào

**Về khối lượng token đã vượt xa mốc W2; W2 vẫn chưa đóng được vì các mục không phải token** (knowledge candidate, quét nhiễm benchmark). Đã làm trước một phần W3 / W4 / W6.

- **W1 (Kiểm kê nguồn + thiết kế)**: gần xong. `docs/sources/SOURCES.md` có bảng "nguồn nào đã xây xong pipeline và xử lý xong" cộng danh sách nguồn đã chọn; ứng viên đã khảo sát ở `docs/sources/SOURCE_CANDIDATES.md`. Còn thiếu: nhóm social (coding / standards đã quyết không lấy), nhiều ô license còn "chưa rõ". Thư xin phép các nguồn có bản quyền đã soạn nháp (`docs/sources/PERMISSION_EMAILS.md`), để sau (NS-63).
- **W2 (Ingestion PoC)**: 12 khoá nguồn đã chạy cả kho qua pipeline chung tới hết dedup (3 SEA, 2 `phap_luat*`, 2 FinePDFs, VJOL, VISTA, giáo trình, `anle`, `tulieuvankien`). Đạt raw ≥1B và sạch ≥300M token, truy vết nguồn 100% (mục 1a). **Chưa đạt**: đếm ≥100k knowledge candidate trên tổng các nguồn, quét nhiễm benchmark (danh sách rỗng), stage `content` chưa code.
- **W3 trở đi**: có các mầm khá xa: heuristic chất lượng đã khá dày cho VJOL, bản đồ embedding, `scripts/cpt_pack.py`, `split_bucket` theo họ trùng, chạy song song Ray, chia phần theo shard. Chưa có: bộ chấm chất lượng bằng mô hình, semantic dedup, atomization, mini-model.
- **Việc đang chờ**: các điểm mở của pipeline v2 (`docs/project/TASKS.md`), OCR GPU (~1,41 triệu trang), đẩy nốt phần còn thiếu lên HF, xin phép các nguồn có bản quyền.

| Tuần | Trọng tâm | Trạng thái |
|---|---|---|
| W1 | Kiểm kê nguồn + thiết kế ingestion | 🟡 gần xong |
| W2 | Ingestion PoC | 🟡 **đang làm (hiện tại)**: token và truy vết đạt; candidate và quét nhiễm chưa |
| W3 | Filtering pipeline v1 | 🟡 có heuristic chất lượng, quét nhiễm chưa có benchmark; semantic dedup chưa làm |
| W4 | Quality model | ⬜ (có mầm: embedding map, mẫu chấm LLM, perplexity tuỳ chọn) |
| W5 | Knowledge atomization | ⬜ (có thiết kế: `docs/training/SUGGESTION_v2.md` mục 10) |
| W6 | Mini-model injection | ⬜ (có mầm: `cpt_segments`, `cpt_pack`, split theo họ trùng) |
| W7 | Scale experiment | ⬜ (có mầm: Ray, chia phần theo shard, `make pipeline-cpu`) |
| W8 | Release + decision | ⬜ |

## 1a. Số token đã đo (2026-12-08) so với bảng mục tiêu

Nguồn: [`BAO_CAO_TOKEN_2026-12-08.html`](BAO_CAO_TOKEN_2026-12-08.html). Token tiếng Việt, tokenizer Qwen3. **Raw** = chữ đọc được trước lọc và dedup; **sau xử lý** = đoạn còn lại sau lọc ngôn ngữ, chất lượng và dedup, **chưa qua stage `content`**.

| Nhóm | Raw | Sau xử lý |
|---|---|---|
| SEA (3 bộ) | 125,97 tỷ | 91,76 tỷ |
| Pháp luật và văn kiện (`phap_luat`, `phap_luat_legacy`, `tulieuvankien`, `anle`) | 3,54 tỷ | 2,98 tỷ |
| Khoa học và giáo dục (FinePDFs ×2, VJOL, VISTA, giáo trình ×2 đợt) | 9,69 tỷ | 3,00 tỷ |
| Sách (`stbook`) | 167,4 triệu | chưa chạy cả kho |
| **Tổng** | **139,36 tỷ** (14 nguồn) | **97,74 tỷ** (12 nguồn) |
| Trong đó ngoài SEA | 13,39 tỷ | 5,98 tỷ |

Chưa nằm trong "sau xử lý": `stbook` và giáo trình đợt 2 (mới có raw). Chưa nằm trong cả hai cột: 1.413.979 trang PDF chờ OCR (ước tính thô thêm ~1,30 tỷ token raw). `fineweb2_vi` (mới chạy thử 1/30 file) không có trong báo cáo.

| Mốc | Chỉ tiêu token | Đối chiếu | Kết luận |
|---|---|---|---|
| W2 | raw ≥1B, sạch ≥300M | 139,36 tỷ / 97,74 tỷ (ngoài SEA 13,39 / 5,98 tỷ) | ✅ đạt, kể cả không tính SEA |
| W3 | raw ≥30B, sạch ≥15B (**cách đọc chưa kiểm chứng**, R-10, K-08) | đủ số chỉ khi tính SEA (ngoài SEA 13,39 / 5,98 tỷ) | 🟡 chưa kết luận |
| W4 | raw ≥5B, sạch ≥1,5B | 139,36 / 97,74 tỷ | ✅ đủ khối lượng; các mục khác của W4 chưa làm |
| W5 | raw ≥7B, sạch ≥2B | như trên | ✅ đủ khối lượng; các mục khác của W5 chưa làm |
| W6 | sạch ≥3B | 97,74 tỷ (ngoài SEA 5,98 tỷ) | ✅ đủ khối lượng; các mục khác của W6 chưa làm |
| W7 | sạch ≥10B | 97,74 tỷ, **nhưng ngoài SEA chỉ 5,98 tỷ** | 🟡 phụ thuộc chất lượng SEA và định nghĩa "sạch" |

**Đọc các con số này kèm cảnh báo:**

- SEA chiếm ~94% số sau xử lý, riêng SEA-LION-Pile v1 ~70 tỷ. Đọc tay 18 văn bản mẫu của SEA-LION-Pile v1 ([`CC_C4_KHAO_SAT.html`](../sources/html/CC_C4_KHAO_SAT.html)) thấy khoảng một nửa bị chắp đoạn lạ, và có chữ "xào" máy; pipeline không bắt cả hai. Mẫu nhỏ, chưa đo diện rộng.
- Chưa có stage `content` (K-34 / K-35), chưa quét nhiễm benchmark, ngưỡng chất lượng chưa kiểm chứng bằng judge.
- Tổng là phép cộng theo nguồn: dedup chéo nguồn chưa phủ giáo trình và án lệ; raw giữa các nguồn có thể trùng nhau; `phap_luat_legacy` có thể còn trùng một phần với `phap_luat`.
- FinePDFs-Edu là tập con của FinePDFs đầy đủ: **không cộng hai lần** (raw FinePDFs trong báo cáo đã trừ phần Edu).
- Token **không** giải quyết các chỉ tiêu khác (≥100k knowledge candidate, ≥2M instruction, contamination scan, KPI huấn luyện).

## 1b. Bảng Milestone Tracker đầy đủ (sheet `01_Knowledge_Injection`)

Nguồn: ảnh chụp bảng chủ dự án gửi 2026-10-08 (luồng: Raw sources → clean corpus → knowledge units → SFT injection; đo knowledge gain và capability retention). Chép lại nguyên văn tiếng Anh.

| Week | Focus / Milestone | Source & Collection Target | Raw Data Target | Clean Data Target | Technical / Pipeline Target | Train-ready Data Target | Experiment / Eval Target | Acceptance / KPI |
|---|---|---|---|---|---|---|---|---|
| W1 | Source inventory + ingestion design | ≥20 candidate sources; books/textbooks, VJOL/VISTA, social, coding, standards | Inventory baseline + source volume estimates | Define clean corpus schema | NeMo Curator design; PDF/DOCX/HTML/EPUB parsing; provenance/license | Define knowledge unit + instruction schema; CPT/SFT/Hybrid matrix | List sources data | Every source has owner, provenance/license, domain |
| W2 | Ingestion PoC | ≥10 high-value sources; ≥3 academic domains | ≥1B raw tokens or equivalent | ≥300M clean tokens | Parse → language → boilerplate → exact/fuzzy dedup PoC | ≥100k knowledge candidates | Clean quality audit + contamination scan | ≥95% traceable source lineage |
| W3 | Filtering pipeline v1 | Expand books + scientific + technical | ≥30B cumulative raw (*) | ≥15B cumulative clean (*) | Add semantic dedup + contamination + quality heuristics | ≥500k train candidates | Retention/quality curve after filtering | Clear quality vs retention trade-off |
| W4 | Quality model | ≥20 more sources; labeled pool | ≥5B cumulative raw | ≥1.5B cumulative clean | Label ≥50k; train quality filter v1; score corpus; embedding map v1 | ≥1.2M candidates | F1/precision; cluster/domain coverage | Filter correlates with judge; sparse domains identified |
| W5 | Knowledge atomization | Fill missing academic domains | ≥7B raw | ≥2B clean | Section → facts/concepts/relations; knowledge density analysis | ≥2M instructions across ≥3 depths | Atomicity/novelty/factual grounding audit | Low redundancy; strong provenance |
| W6 | Mini-model injection | High-depth academic sources | (trống) | ≥3B clean | Finalize filters + mixture builder | CPT vs SFT vs Hybrid datasets | Mini model: VMLU/History/Geography/General | Positive knowledge gain with ≤1 pt general drop target |
| W7 | Scale experiment | Freeze production-grade source set | (trống) | ≥10B clean | Throughput/cost optimization + dataset versioning | Large-scale train package + replay mixture | Data size/mix/stage ablations | Reproducible quality-cost frontier |
| W8 | Release + decision | Final source catalog + gap analysis | (trống) | Final approved clean release | Freeze configs + provenance + versioned dataset | Final Knowledge SFT package + recipe | Full knowledge gain + forgetting analysis | Go/no-go for production-scale injection |

(*) **Cần kiểm lại với bảng gốc**: số W3 (≥30B raw, ≥15B clean) đọc từ ảnh chụp nhỏ, không khớp dãy tăng dần của các tuần khác (raw: 1B → ? → 5B → 7B; clean: 0,3B → ? → 1,5B → 2B → 3B → 10B). Có thể là ≥3B / ≥1,5B hoặc số nhỏ hơn. Chưa dùng số W3 làm mục tiêu cho tới khi chủ dự án xác nhận (DECISION_LOG R-10).

**Cách hiểu các chỉ tiêu "candidate" / "instruction"** (DECISION_LOG R-09): candidate = một đoạn ~1.024 token (D-10) còn sống sau lọc và dedup; instruction = một cặp hỏi-đáp. Kiểm tính hợp lý: 1,2M candidate ≈ 1,2B token, khớp "≥1,5B clean" của W4.

**Lưu ý rút ra từ bảng**: mốc cuối ở W7 là **≥10B clean token**, nên tỉ lệ giữ lại sau lọc quan trọng (không chỉ chất lượng); W6 đánh giá bằng VMLU nên cần quét rò rỉ VMLU trước khi huấn luyện nếu muốn kết quả tin cậy (danh sách benchmark hiện để trống theo R-16).

## 1c. Giáo trình: tiến độ theo từng bước (cập nhật 2026-12-08)

Số liệu lấy từ log và file kết quả trên server (`$SEA_DATA_ROOT/logs/`, `processed/pipeline_runs/giao_trinh_full_20261207/`, `processed/giao_trinh_*/`, `processed/hf_export_giao_trinh/`). Chi tiết từng mục: `DECISION_LOG.md` GT-01..GT-18 trên nhánh `giao_trinh_pipeline-tu` (worktree `/home/jovyan/dinh/vi-corpus-etl-tu`), đã merge vào `main` ngày 2026-12-07 nhưng **chưa vào nhánh `pipeline`**.

| Bước | Trạng thái | Kết quả / còn thiếu |
|---|---|---|
| 1. Tải về (rclone, thư mục Drive) | ✅ | 1.687 file, 1.663 nội dung duy nhất (16 ngành, 14 ngành có dữ liệu), ~187.000 trang |
| 2. Trích lớp chữ, CPU (`--no-ocr`) | ✅ | 2026-11-20. `ppt` / `djvu` đọc nhờ LibreOffice + djvulibre (GT-04; container khởi động lại thì phải cài lại 2 gói apt). 1 PDF cắt cụt bị loại có chủ ý. |
| 3. Chọn trang phải OCR | ✅ | Bộ dò chữ hỏng do font siết riêng cho giáo trình bằng OCR đối chứng (GT-06, GT-07), thêm trang scan bị lọt và sách dấu rời kiểu TeX (GT-08): **49.223 trang** = scan thuần 35.663 + `hidden_scan` 7.228 + `garbled_text_layer` 5.331 + `garbled_doc` 522 + `forced_doc` 479 |
| 4. OCR GPU bằng chuỗi VLM | ✅ | 2026-11-23, ~16,4 giờ trên 4 × A100 (~0,85 trang/giây cả 4 GPU), GT-09: 49.223 trang `ocr_vlm`, **0 trang còn chờ**; ok 49.047 / trắng 173 / flagged 3 (0,01%); `qwen3vl_8b_mt4k` 47.585, `rp110` 1.075, baseline 563. `giao_trinh.parquet` 1.497 → **1.662 bản ghi**. |
| 5. Pipeline chung trên cả kho, CPU | ✅ số tạm | Run hiện hành `giao_trinh_full_20261207` (GT-16): 58.742 đoạn vào, **giữ 54.650 của 1.569 tài liệu, 63,33 triệu token Qwen3 (tiếng Việt ~34,6 triệu, tiếng Anh ~28,7 triệu)**; lineage 100%. Run trước `giao_trinh_full_20261125b` (GT-10): 53.720 đoạn / 62,15 triệu. Ngưỡng chất lượng vẫn là bản đầu chưa kiểm chứng. |
| 6. Kiểm chất lượng sau OCR | 🟡 | Xếp hạng theo tài liệu (GT-12): tỷ lệ âm tiết lạ của sách đọc bằng lớp chữ (median 0,023) không cao hơn sách đã OCR (0,027), nên chỉ số này không tách được sách hỏng. Khảo sát sách scan mang lớp chữ của phần mềm OCR đời cũ (GT-13): đã chọn mẫu 574 trang theo tầng `producer` (ABBYY, Quartz, slide, TeX, scan khác, đối chứng) và dựng trang xem bằng mắt; **chưa OCR mẫu và chưa chấm**. |
| 6b. OCR thêm: từ ngoài từ điển, ký tự lạ (GT-15) | ✅ | **4.340 trang / 314 tài liệu** OCR GPU xong 2026-12-04 (S-31, GT-16); 4.066 trang (93,7%) sạch theo bộ dò. |
| 7. Đăng Hugging Face (`vi-corpus-etl/vi-scientific-corpus`, private) | ✅ | Bản sau OCR (54.650 dòng) đã đăng, thay bản v0 chỉ lớp chữ (GT-18). `README_giao_trinh.md` có trên `main`, chưa có ở nhánh `pipeline`. |
| 8. Dedup toàn cục với nguồn khác, PII, quyền | ⬜ | Dedup mới chạy trong nội bộ giáo trình. PII: 769 tài liệu có email, 62 có số điện thoại, chưa xử lý. `rights_status` `unknown`. |
| 9. Đợt 2 (`raw/giao_trinh_bo_sung_v1/`) | 🟡 đang làm ở phiên khác | Mới trích lớp chữ 712 tệp (19,9 triệu token tiếng Việt raw), 81.439 trang chờ OCR; chưa chạy pipeline, chưa dedup với đợt 1. |

## 1d. tulieuvankien: crawl xong (2026-12-02)

`data/raw/tulieuvankien/` (25 GB): 8.315 tệp PDF/doc (26,1 GB), 3.790 trang HTML tin/tiểu sử, 439 sách (367 có PDF), `index.jsonl` 14.862 bản ghi (khớp đúng 14.862 URL của lần thăm dò); chạy 03:27–03:58 UTC ở 8 req/s, 0 lần 429/403. 3 tệp `bad_content` (nguồn trả HTML) và 1 tệp 404. Việc còn lại là xử lý sau crawl (TL-20..TL-25: ingest adapter, TCVN3 cho sách, OCR PDF scan chờ GPU sau PP-04, dedup QPPL với `phap_luat`). Chi tiết: `docs/project/TASKS.md` mục G2b.

## 1f. Tổng hợp theo nguồn (2026-12-08)

Bảng đầy đủ (code, đã chạy cả kho, kết quả, đã đẩy HF / MinIO, còn thiếu) nằm ở đầu [`docs/sources/SOURCES.md`](../sources/SOURCES.md). Tóm tắt:

- **Đã chạy cả kho tới hết dedup**: 3 SEA, `phap_luat`, `phap_luat_legacy`, `anle`, `tulieuvankien`, `vjol`, `vista`, `giao_trinh` (đợt 1), `finepdfs_edu_vi`, `finepdfs_vi`.
- **Đẩy HF chưa đủ**: `sea_lion_pile_v1` mới 64/128 file; 2 bộ FinePDFs mới có trên MinIO (kho HF private hết dung lượng, NS-70).
- **Đã chạy cả kho + giao MinIO (2026-12-13)**: `bkai_news` (7,45 tỷ token Qwen3 sau dedup toàn cục) và `tmnam20_news` (0,67 tỷ), xem `docs/sources/BKAI_NEWS.md` mục 8, `TMNAM20_NEWS.md` mục 7.
- **Chưa chạy cả kho**: `stbook` (OCR 701/744 sách, pipeline mới chạy mẫu), giáo trình đợt 2, `fineweb2_vi` (thử 1/30 file, NS-72).
- **Chưa có code**: `finewiki_vi` (FineWiki, NS-75), `luanvan_vnu` (làm sau, NS-71).
- Chưa nguồn nào qua stage `content` (chưa code) hay quét contamination.

## 2. Chi tiết từng tuần

### W1: Source inventory + ingestion design

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| ≥20 nguồn ứng viên (sách, VJOL/VISTA, social, coding, standards) | 🟡 | `docs/sources/SOURCES.md` có 16 dòng nguồn đã chọn (gồm `tulieuvankien`); `docs/sources/SOURCE_CANDIDATES.md` khảo sát thêm hàng chục ứng viên (đã chọn / không dùng / còn mở). Thiếu social; coding và standards đã quyết không lấy. |
| Mỗi nguồn có owner, license, domain (KPI) | 🟡 | Đủ cột owner / license / domain / nội dung, nhưng các nguồn PDF tự thu (stbook, giáo trình, VJOL, VISTA, luận văn) còn license "chưa rõ → quarantine". |
| Raw: kiểm kê nền + ước lượng khối lượng nguồn | ✅ | Token raw đã đo cho 14 nguồn (mục 1a), kèm số trang chờ OCR. Chưa đo: `fineweb2_vi` cả bộ, `finewiki_vi`, `luanvan_vnu` (mới có ước tính). |
| Định nghĩa clean corpus schema | ✅ | `vi_corpus/common/schema.py`, `docs/design/PIPELINE.md` mục 3. |
| Thiết kế NeMo Curator | 🟡 | Kiến trúc lai đã chốt. Adapter `vi_corpus/pipeline/curator.py` bọc language, quality, embed, OCR; fuzzy dedup chưa có adapter. Ray mới kiểm trên CPU, chưa thử nhiều GPU thật. |
| Parse PDF / DOCX / HTML / EPUB, provenance / license | 🟡 | PDF (PyMuPDF, TCVN3, OCR VLM), pptx, và theo D-05 docx / doc / ppt / djvu / html / epub (`vi_corpus/common/parsers/`; ppt / djvu / docx đã chạy trên file thật của giáo trình, GT-04; html / epub chưa thử trên file thật). VJOL / VISTA: bộ xử lý bài báo riêng. Provenance có (`source_path`, `source_sha256`); license mặc định `unknown`. |
| Định nghĩa knowledge unit + instruction schema; ma trận CPT/SFT/Hybrid | 🟡 | `KU_SFT` / `KU_CPT` trong `pipeline/knowledge.py`; `cpt_segments.parquet`. Hybrid chưa sinh. Đề xuất KU SFT dạng hội thoại nguyên vẹn (K-04, L-04) chưa chốt. |
| Thí nghiệm: liệt kê dữ liệu nguồn | ✅ | `docs/sources/SOURCES.md`. |

### W2: Ingestion PoC (hiện tại)

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| ≥10 nguồn giá trị cao, ≥3 domain học thuật | 🟡 | 12 khoá nguồn đã chạy cả kho (mục 1f), gồm pháp luật, bài báo khoa học đa ngành, giáo trình, tài liệu giáo dục. Đếm theo khoá, trong đó 3 SEA, 2 `phap_luat*`, 2 FinePDFs cùng gốc; chưa chấm "giá trị cao" và chưa phân tích độ phủ domain. |
| ≥1B raw token | ✅ | 139,36 tỷ token tiếng Việt (ngoài SEA 13,39 tỷ), đo 2026-12-08 (mục 1a). |
| ≥300M clean token | ✅ | 97,74 tỷ sau lọc ngôn ngữ, chất lượng, dedup (ngoài SEA 5,98 tỷ), đo 2026-12-08. "Sạch" ở đây chưa qua stage `content`; xem cảnh báo mục 1a. W2 chỉ là mức sàn (T-10). |
| Parse: PDF → text | 🟡 | Lớp chữ đã trích cho các nguồn PDF; stbook và giáo trình đợt 1 đã OCR GPU (stbook còn 43 sách). **Còn 1.413.979 trang chờ OCR** (VISTA 1.011.191, VJOL 189.178, `tulieuvankien` 130.805, giáo trình đợt 2 81.439, `anle` 1.366). |
| Language id | ✅ | `pipeline/language.py`: fastText `lid.176` theo đoạn, `lang_mix` (D-02). Heuristic cũ vẫn chọn được. |
| Boilerplate | ✅ | `pipeline/lines.py`: xoá dòng lặp trong văn bản, qua trang, giữa văn bản (web); VJOL còn bỏ bìa / mục lục / tài liệu tham khảo / tiêu đề chạy (D-04, J-xx). Ngưỡng chưa chỉnh trên dữ liệu thật. |
| Exact dedup | ✅ | sha256 text đã chuẩn hóa (`pipeline/dedup.py`), theo văn bản + theo đoạn. |
| Fuzzy dedup | 🟡 | MinHash-LSH theo văn bản (CPU), L1 bao hàm, 2 vòng; vòng 2 ở cỡ SEA dùng `scripts/dedup_global_scale.py` (NS-68, NS-70: 1.027 lần chạy, 159 triệu dòng). Chưa phủ chéo giáo trình và án lệ. Chưa có adapter Curator. |
| ≥100k knowledge candidates | 🟡 | Chưa đếm trên tổng các nguồn: từ 2026-12-04 không dựng knowledge unit (`--no-knowledge`). Nếu đếm theo R-09 (candidate = đoạn còn sống sau lọc và dedup) thì số đoạn giữ đã vượt rất xa, nhưng chủ dự án chưa xác nhận lấy cách đếm đó để đóng mục này. Số token ở mục 1a không giải quyết mục này. |
| Audit chất lượng + contamination scan | 🟡 | `audit.json`: lineage, phễu, token, PII. Quét nhiễm 13-gram có code nhưng `configs/benchmarks/` rỗng; viết lại theo từng câu benchmark là L-01 (chưa làm, chờ K-01). Audit VJOL riêng: `scripts/vjol/audit_run.py`, `groundtruth.py`. Giáo trình: kiểm lớp chữ bằng OCR đối chứng theo mẫu (GT-06..GT-08), xếp hạng chất lượng theo tài liệu (GT-12), khảo sát sách scan mang lớp chữ OCR đời cũ (GT-13, chưa chấm). |
| ≥95% truy vết nguồn (KPI) | ✅ | `lineage_rate_kept` = 100% trong `audit.json` của cả 12 khoá nguồn đã chạy cả kho (kiểm 2026-12-08). `stbook`, giáo trình đợt 2, `fineweb2_vi` chưa chạy cả kho. |

### W3: Filtering pipeline v1

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| Mở rộng nguồn: sách + khoa học + kỹ thuật | 🟡 | FinePDFs-Edu và nhóm giáo dục + nghiên cứu của FinePDFs đã chạy cả kho (NS-64..NS-69), đã đẩy MinIO, chưa lên HF. Luận văn ĐHQGHN làm sau (NS-71). |
| ≥30B raw / ≥15B clean tích lũy | 🟡 | Đo được 139,36 / 97,74 tỷ, nhưng chỉ đủ khi tính SEA; số W3 chưa xác nhận (R-10, K-08). |
| Semantic dedup | ⬜ | Đã có embedding (chỉ để vẽ bản đồ) nhưng chưa dùng để loại trùng ngữ nghĩa (D-03 L3, chờ đo embedding). |
| Contamination scan | 🟡 | Có code; chưa có danh sách benchmark (K-01, L-01, L-11). |
| Quality heuristics | 🟡 | `pipeline/quality.py`: điểm 0-100, band A/B/C/D, reason code, ngưỡng theo nguồn; mã cứng `garbled_font`, `lost_letters`, `high_perplexity` (tuỳ chọn), bộ đo khiếm khuyết VJOL (`vi_corpus/common/defects.py`). **Ngưỡng chưa chốt hết** (HARD_DETECTOR_THRESHOLDS chờ số đo, PP-02). |
| ≥500k train candidates | ⬜ | Chưa đo. |
| Đường cong retention / chất lượng sau lọc | 🟡 | `report.html`: phễu và phân phối band theo nguồn; chưa có đường cong theo ngưỡng. |
| Chốt trade-off chất lượng và tỷ lệ giữ lại | ⬜ | K-05 (bỏ cứng hay xếp tầng) chưa chốt. |

### W4: Quality model

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| ≥20 nguồn nữa; pool có nhãn | ⬜ | Pool nhãn: `scripts/make_judge_sample.py` (mẫu 50k phân tầng) đã có, chưa có nhãn. Bộ đọc tay VJOL (`review_sample.py`, `groundtruth.py`) là nhãn riêng cho VJOL. |
| Gán nhãn ≥50k, huấn luyện quality filter v1, chấm điểm corpus | ⬜ | Chưa có judge (cần vLLM, S-7) và mô hình. Thiết kế: `docs/training/SUGGESTION_v2.md` mục 8, L-05. |
| Embedding map v1 | 🟡 | `embed` + `reduce` + plotly; đã chạy trên mẫu 10.000 đoạn VJOL (bản đồ trong `report.html`). Chưa fit trên mẫu phân tầng, chưa Datashader cho >100k điểm; bản full tắt embed (`--embedder none`, K-07 chờ chốt). |
| ≥1,2M candidates | ⬜ | Chưa đo. |
| F1 / precision + độ phủ cluster / domain | ⬜ | Có `cluster_id`, chưa phân tích theo domain. |
| Bộ lọc tương quan với judge; tìm domain thưa | ⬜ | Chưa có judge. |

### W5: Knowledge atomization

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| Bổ sung các domain học thuật còn thiếu; ≥7B raw / ≥2B clean | 🟡 | Khối lượng đủ (mục 1a); chưa phân tích domain thiếu. |
| Tách section → facts / concepts / relations; phân tích mật độ tri thức | ⬜ | KU hiện là cả văn bản / cả đoạn (CPT) hoặc hội thoại có sẵn của SEA-Instruct (SFT). Thiết kế SFT tổng hợp có căn cứ: `SUGGESTION_v2` mục 10.6, L-08. |
| ≥2M instruction ở 3 mức độ sâu | ⬜ | Cách đếm chưa chốt (K-27). |
| Audit tính nguyên tử, tính mới, căn cứ sự thật | ⬜ | Chưa có. |
| Ít dư thừa, provenance mạnh (KPI) | ⬜ | Provenance mức bản ghi đã có; mức từng fact thì chưa. |

### W6: Mini-model injection

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| Chốt bộ lọc + mixture builder | 🟡 | `cpt_segments.parquet` + `scripts/cpt_pack.py` (cắt 8.192 token, best-fit, EOS chỉ cuối văn bản thật; T-07..T-09) đã code. Bộ trộn tỉ lệ nguồn `cpt_mix` (L-06) chưa. `split_bucket` (băm theo `dedup_family_id`) sẵn để chia sau. |
| Dataset CPT vs SFT vs Hybrid | 🟡 | `knowledge_units.parquet` có CPT và SFT. Hybrid chưa có. |
| Mini model: VMLU / Lịch sử / Địa lý / Tổng hợp | ⬜ | Chưa có. Thí nghiệm E-06..E-11 chờ ngân sách GPU (K-14) và model (K-15). |
| ≥3B clean | ✅ khối lượng | 97,74 tỷ (ngoài SEA 5,98 tỷ), cảnh báo ở mục 1a. |
| Tăng kiến thức, tụt năng lực chung ≤1 điểm (KPI) | ⬜ | Ngưỡng cổng chưa chốt (K-16). |

### W7: Scale experiment

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| Chốt bộ nguồn chuẩn production | ⬜ | Chưa có. |
| ≥10B clean | 🟡 | 97,74 tỷ, nhưng ngoài SEA chỉ 5,98 tỷ; chưa qua stage `content`, SEA-LION-Pile v1 có lỗi pipeline không bắt (mục 1a). |
| Tối ưu throughput / chi phí | 🟡 | Ray (`--executor`, `--num-gpus`) kiểm trên CPU; `--shard I/N` + `--take-all` + `make pipeline-cpu` (128 phần song song, PP-03) + `make pipeline-progress`; manifest ghi `peak_rss_mb`. Đã chạy thật cả kho cho VJOL / VISTA (128 phần, RAM đỉnh ~0,5 GB / phần, ~1,3–1,7 giờ / phần), `phap_luat*` (64 phần, 30 phút), tulieuvankien (RAM đỉnh 55 GB), SEA (RAM đỉnh 18 GB / phần web, JOBS ≤ ~45, NS-62; SEA-LION ~5 giờ với JOBS=60, NS-70), FinePDFs. |
| Versioning dataset | 🟡 | `manifest.json` mỗi lần chạy ghi cấu hình + thống kê; vân tay stage. Chưa có quy trình phát hành có version. |
| Gói huấn luyện lớn + replay mixture | ⬜ | Chưa có (L-06, K-11). |
| Ablation kích thước / tỷ lệ / giai đoạn | ⬜ | Thiết kế ở `SUGGESTION_v2` mục 12 (E-06..E-14). |

### W8: Release + decision

| Mục (theo bảng) | Trạng thái | Hiện có / còn thiếu |
|---|---|---|
| Danh mục nguồn cuối + phân tích khoảng trống | ⬜ | `docs/sources/SOURCES.md` + `SOURCE_CANDIDATES.md` là bản đầu. |
| Clean release đã duyệt | ⬜ | Chưa có; chính sách quyền cho bản phát hành chưa chốt (K-03). |
| Đóng băng cấu hình + provenance + dataset có version | 🟡 | `manifest.json` ghi cấu hình từng lần chạy; chưa có quy trình đóng băng. |
| Gói Knowledge SFT cuối + công thức | ⬜ | Chưa có. |
| Phân tích knowledge gain + forgetting; go/no-go | ⬜ | Chưa có. |

## 3. Việc nên làm tiếp

Các quyết định đã chốt nằm ở `docs/project/DECISION_LOG.md`; việc phải chạy trên server ở `docs/project/SERVER_TASK.md`; việc cần chốt / đo / code cho pipeline CPT + SFT ở `docs/project/TASKS.md`.

1. **OCR GPU cho VJOL + VISTA** (thứ tự theo PP-01 / PP-04; pipeline CPU cả kho đã chạy): `font_canary` theo thiết kế (mẫu, GPU) và chốt ngưỡng; OCR GPU các trang `needs_ocr` (S-23 / S-24 cho VJOL, S-26 cho VISTA); rồi chạy lại pipeline từ ingest với `--perplexity-model` và `--hyphen-lm-model` bật.
2. **Giao nốt dữ liệu và kiểm chất lượng SEA**: đẩy 64 file `sea_lion_pile_v1` và 2 bộ FinePDFs lên HF (cần xử lý giới hạn dung lượng, NS-70); đo trên mẫu lớn lỗi chắp đoạn / chữ "xào" của SEA-LION-Pile v1; code stage `content`.
3. **Đo / chốt ngay không tốn GPU** (`docs/project/TASKS.md` mục 0): K-14, K-15 (ngân sách, model), K-08 (số W3), K-01, K-02 (benchmark, nhóm giữ lại), K-03, K-04 (quyền, KU SFT); E-01..E-05.
4. **Thêm nguồn đã chọn**: `phap_luat` + `vbpl` đã có code crawl / so sánh / gộp (NS-33, 2026-11-25) và **crawl cả kho xong 2026-11-25 (NS-34): 174.317 / 174.777 ID ok, 458 lỗi 500 dai dẳng, 8.788 PDF; bảng gộp `phap_luat_merged.parquet` 175.538 ID (site 160.553, hf 1.146, pdf_ocr 9.457 chờ OCR, none 4.382)**; K-31 chốt 20%; đã có adapter ingest `phap_luat` + `phap_luat_legacy` (V-26, lấy hết legacy theo NS-38, chạy thử `--until dedup` ok); **đã chạy cả kho 2026-11-28 (NS-47, V-37): `phap_luat` 555.055 đoạn / 148.543 văn bản / 632,0M token, `phap_luat_legacy` 1.713.396 đoạn / 426.809 văn bản / 2,22 tỉ token (Qwen3), đã đẩy lên HF `vi-corpus-etl/vi-scientific-corpus` (config `phap_luat`, `phap_luat_legacy`, `README_vbpl.md`) và MinIO (nay ở `datacrawl/processed/phap_luat/cpu/`, đã chuyển chỗ theo MN-02, 2026-12-05)**; còn OCR PDF (V-17, 13.839 văn bản chưa có chữ), tiền tố hiệu lực (V-35), contamination (V-38), K-33. Adapter ingest + registry của `anle` (NS-49), `tulieuvankien` (NS-56) và `finepdfs_*` + bộ lọc chủ đề (NS-59) **đã xong** (FinePDFs đã chạy cả kho, NS-64..NS-70); `fineweb2_vi` đã có adapter, mới chạy thử 1 file (NS-72); còn viết adapter cho `finewiki_vi` (TASKS mục K) và `luanvan_vnu` (làm sau, NS-71). Chờ duyệt thư xin phép cho VOER, Tia Sáng, NXB Giáo dục, bách khoa (NS-08).
5. **Chấm 50.000 mẫu bằng LLM** (R-11, R-12, K-06, K-12) trước khi chốt ngưỡng rule; cần dựng vLLM trên server (S-7).
6. **Contamination scan**: chọn danh sách benchmark (K-01) rồi viết lại `contamination.py` theo từng câu (L-01).
7. Điền license / owner còn "chưa rõ" trong `docs/sources/SOURCES.md`; OCR nội bộ VNPT (S-29, OI-01) nếu có khoá.
8. **Giáo trình (phần còn lại)**: OCR mẫu GT-13 (562 trang, S-32 trên nhánh `giao_trinh_pipeline-tu`, GT-17) rồi chấm; xử lý đợt 2 (`giao_trinh_bo_sung_v1`); dedup toàn cục cùng các nguồn khác; xử lý PII.

## 1e. tulieuvankien: xử lý thô + pipeline mẫu lần 1 (2026-12-02, NS-56, TL-20/TL-21)

Code: `vi_corpus/tulieuvankien/{extract,records}.py`, `scripts/tulieuvankien/extract.py` (khung `batch_extract` của giáo trình/VJOL, 8 tiến trình CPU chia file bằng khoá, ~25 phút cho cả kho).

- **`--no-ocr` toàn kho** (8.311 file): 8.261 checkpoint; trang `tcvn3` 122.000 (sách, đã đổi Unicode), `text` 32.767, `docx` 120, `empty` 608, **`needs_ocr` 118.055** (~5,3 giờ trên 4 GPU theo 1,55 trang/s/GPU). Lỗi 440: 425 `.doc` (server thiếu `libreoffice-writer`, cài rồi chạy lại đúng lệnh cũ), 14 PDF cắt cụt, 1 docx hỏng; bỏ qua 10 (9 `.bin`, 1 xlsx).
- **Nhóm `bio` bị loại**: chỉ 8/862 trang có `article-content` (còn lại ~300 ký tự + menu lặp). Tin: 2.733 trang có chữ.
- **Pipeline mẫu `tlvk_sample1`** (`--take-all`, `--embedder none`, chưa OCR; 5.420 bản ghi -> 126.494 chunk; ingest 152 s, prepare 853 s, quality 1.076 s, RAM đỉnh 50 GB): giữ 94.992 chunk, loại chất lượng 10.276, trùng 21.226. Token giữ: sách 90,4M, QPPL 12,8M, tin 9,6M, Đảng 0,94M, CP 0,05M, chỉ đạo 0,03M.
- **Vấn đề 1**: PDF văn bản (QPPL/Đảng/CP/chỉ đạo) có lớp chữ do OCR đời cũ (mất dấu, sai ký tự) nên bị loại hàng loạt (`lost_diacritics`, `low_lang_score`): QPPL 6.835/17.185 chunk, CP 221/263, chỉ đạo 33/59. Cần coi các lớp chữ này là rác và OCR lại (cơ chế `detect_garbled` + producer cũ của VJOL/VISTA), chưa làm.
- **Vấn đề 2**: sách trùng 20.686/100.386 chunk (21%) khi dedup; chưa xem là trùng Mác/Ăngghen hay cùng sách ở nhiều URL (TL-21).

### 1e-bis. Vòng lặp mẫu cố định (2026-12-04): chạy mẫu -> đọc lỗi -> sửa -> chạy lại

Mẫu cố định 228 mục (`data/processed/tlvk_loop/sample_ids.txt`: QPPL 120, Đảng 40, tin 30, CP 20, chỉ đạo 10, sách 8; hạt giống 7), chạy `run_pipeline.py --ids-file ... --take-all --embedder none --run-name tlvk_loop_rN`, thống kê bằng `data/processed/tlvk_loop/round_stats.py`.

| Vòng | Thay đổi | QPPL giữ | Đảng giữ | Sách | Tin |
|---|---|---|---|---|---|
| r1 | nền (chưa dò chữ hỏng) | 106/181 (59%) | 70/126 (56%) | 1.510/1.525 | 52/55 |
| r2 | `EXTRACT_VERSION` 2: PDF văn bản dò chữ hỏng + ép OCR cả tệp theo producer (PaperPort, Advanced PDF Compressor, OmniPage, KONICA MINOLTA, Kodak) | 106/112 (95%) | 70/71 (99%) | như r1 | như r1 |

- Token giữ lại không đổi (QPPL 119.864, Đảng 85.119): sửa chỉ bỏ chunk rác, không mất chữ tốt. Đọc tay chunk điểm thấp nhất và ngẫu nhiên: sạch, đủ dấu, còn cấu trúc Điều / khoản. **Dừng vòng lặp sau r2.**
- Chunk của PDF bị ép OCR chuyển thành `needs_ocr` nên chỉ quay lại sau OCR GPU (CP, chỉ đạo gần như toàn bộ chờ OCR).
- Chưa kiểm: sách trùng (21% chunk khi chạy mẫu lớn, mẫu 8 cuốn không đại diện), trùng QPPL với `phap_luat`.

### 1e-ter. Chạy cả kho tulieuvankien trên CPU, chưa OCR (2026-12-04, run `tlvk_full_20261204`, NS-56)

`EXTRACT_VERSION` 2 làm lại toàn kho (8 tiến trình CPU, ~30 phút): trang `tcvn3` 122.000, `text` 20.609, `docx` 120, `empty` 608, **`needs_ocr` 130.805** (~6 giờ trên 4 GPU theo 1,55 trang/s/GPU). Pipeline (`--take-all --embedder none`, CPU, ~45 phút, RAM đỉnh 55 GB): 4.531 bản ghi -> 119.212 chunk, **giữ 94.439 chunk (~113M token Qwen3)**, trùng 21.221 (exact 21.108, mờ 95, bao hàm 18; dedup do pipeline lo, không đo riêng với `phap_luat`).

| Nhóm | Giữ / tổng chunk | Token giữ |
|---|---|---|
| Sách | 77.200 / 100.386 (77%) | 90,38M |
| QPPL | 9.613 / 10.790 (89%) | 12,05M |
| Tin | 6.723 / 7.085 (95%) | 9,55M |
| Đảng | 835 / 883 (95%) | 0,93M |
| CP | 42 / 42 | 0,05M |
| Chỉ đạo | 26 / 26 | 0,03M |

Phần QPPL / Đảng / CP / chỉ đạo còn thiếu nhiều (chờ OCR 130.805 trang). `.doc` 425 tệp lỗi do thiếu `libreoffice-writer`. Máy chạy không có GPU nên OCR chưa chạy (TL-22).

**Đẩy lên MinIO + HF (2026-12-04, MN-06)**: `scripts/hf/export_tulieuvankien.py` + `upload_tulieuvankien.py`, `docs/sources/read_me/README_tulieuvankien.md`. HF `vi-corpus-etl/vi-scientific-corpus` (private): config `tulieuvankien` (94.439 đoạn, 3.888 văn bản, 112.993.991 token). *(Lần đẩy đầu có thêm `cpt_segments_tulieuvankien` 4.475 segment và MinIO có cpt_segments, knowledge_units, audit, `report.html.gz`, `hf_export/`; cả hai đã gỡ theo quy tắc 2026-12-04, chỉ còn parquet đoạn sạch.)* Gotcha: proxy MinIO trả 413 với PUT một lần ~200 MB (dùng `--s3-upload-cutoff 20M --s3-chunk-size 16M`) và từ chối `.html` (gửi `.gz`). Quyền `unknown`, raw chưa đẩy (chờ K-45).

