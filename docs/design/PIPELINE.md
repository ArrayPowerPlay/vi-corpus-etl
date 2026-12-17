# Chiến lược xử lý dữ liệu (vi-corpus-etl)

> **Cập nhật 2026-12-17** (thay các câu về trạng thái nguồn bên dưới; đoạn "Chưa có: adapter ingest cho ..." ở dòng sau đã lỗi thời): mọi nguồn trong `registry.py` đều có adapter ingest và hồ sơ `PROFILES`. Đã chạy cả kho qua pipeline chung: SEA (3 bộ), VJOL, VISTA, `phap_luat*`, `anle`, `tulieuvankien`, giáo trình đợt 1, `stbook`, `finepdfs_*`, `fineweb2_vi`, `finewiki_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi`. Chưa có pipeline: `luanvan_vnu`, HPLT 3.0 (đang chạy ở phiên khác), `cbba_toaan` / `ccnews_vi` (mới có script tải). Từ 2026-12-04 không dựng knowledge unit / segment CPT (`--no-knowledge`). Stage `content` tầng 1 có code và đã chạy cho 4 nguồn web mới (mục 10, 11). Trạng thái từng nguồn: `docs/sources/SOURCES.md`; số token: `docs/project/PROGRESS.md` mục 1a.
>
> Trạng thái (2026-11-19): **đã có code** ở `vi_corpus/pipeline/` (ingest, prepare [normalize, xoá dòng lặp, cắt đoạn theo token], language, quality, dedup 2 vòng, embed, reduce, finalize [knowledge unit, segment CPT, quét nhiễm, audit, report]) chạy bằng `scripts/run_pipeline.py`; `scripts/cpt_pack.py` đóng gói segment thành chuỗi 8.192 token. Nguồn đã có adapter ingest: SEA (3 bộ), stbook, giáo trình, VJOL, VISTA. Chạy được trên mẫu N bản ghi và, cho VJOL / VISTA, trên cả kho theo từng phần (`--take-all --shard I/N`, `make pipeline-cpu`). Ngưỡng chất lượng vẫn là điểm khởi đầu, cần chỉnh sau khi xem `report.html` trên dữ liệu thật. Chưa có: adapter ingest cho các nguồn mới chọn (`phap_luat`, `anle`, `fineweb2_vi`...), bộ chấm chất lượng bằng mô hình, semantic dedup, `cpt_mix`, benchmark để quét nhiễm, adapter Curator cho fuzzy dedup (danh sách việc: `docs/project/TASKS.md`). Tham khảo `paper-data-etl` và `ViLA`, đã rà soát và điều chỉnh (xem mục 5). Lộ trình theo tuần: `docs/project/ROADMAP.md`; tiến độ: `docs/project/PROGRESS.md`.

## 1. Nguyên tắc
- **Disk-chained**: mỗi stage đọc Parquet của stage trước, ghi Parquet + manifest mới; chạy lại từng stage độc lập, có checkpoint theo file (dùng lại cơ chế `vi_corpus/sea/checkpoint.py` và `vi_corpus/common/state.py`).
- **Raw-first**: dữ liệu gốc giữ nguyên, mọi bước xử lý ghi ra thư mục riêng (`data/raw/` không bị sửa).
- **Kiến trúc lai**: stage tự viết (Python + Parquet/DuckDB, chạy được trên Jupyter). Stage nặng (fuzzy dedup, quality filter) có adapter NeMo Curator, chỉ bật khi có Ray/GPU.
- **Không sửa nội dung**: chỉ chuẩn hóa Unicode/định dạng; không paraphrase, dịch, hay sửa số liệu/tên/DOI.
- **Mọi lần loại bỏ đều có reason code**; chất lượng kỹ thuật và quyền sử dụng là hai trục tách biệt.
- **Không chia train/val/test ở tầng corpus**; việc chia (CPT/SFT/Hybrid) làm ở tầng knowledge unit, luôn chia theo `dedup_family_id`.

## 2. Luồng xử lý
Sơ đồ theo code hiện tại (nguồn SVG: [diagrams/00_pipeline.svg](../diagrams/00_pipeline.svg), bản PNG: [diagrams/00_pipeline.png](../diagrams/00_pipeline.png)):

![Luồng xử lý vi-corpus-etl](../diagrams/00_pipeline.svg)

Luồng con của từng module (cùng thư mục `docs/diagrams/`). **Các sơ đồ 00–08, 22, 23 (và 24, 25) được vẽ lại ngày 2026-11-19 theo code hiện tại bằng `scripts/draw_diagrams.py`** (sửa nội dung trong file đó rồi chạy lại, không sửa SVG bằng tay); khung nét đứt là phần chưa có code. Sơ đồ 09–13 vẽ tay, vẫn khớp code.

| Sơ đồ | Module | Nội dung |
|---|---|---|
| [01_runner](../diagrams/01_runner.svg) | `pipeline/runner.py` | checkpoint theo stage, `--force-from`, `--until`, manifest |
| [02_ingest](../diagrams/02_ingest.svg) | `pipeline/ingest.py` | lấy mẫu parquet / jsonl.gz, nguồn sách nguyên cuốn |
| [03_prepare](../diagrams/03_prepare.svg) | `pipeline/normalize.py`, `lines.py`, `chunk.py`, `tokens.py` | chuẩn hoá Unicode, xoá dòng lặp, cắt đoạn theo token, lấy mẫu đoạn, đếm token |
| [04_language](../diagrams/04_language.svg) | `pipeline/language.py` | fastText `lid.176` theo đoạn văn, `lang_mix` (heuristic cũ vẫn chọn được) |
| [05_quality](../diagrams/05_quality.svg) | `pipeline/quality.py` | số đo, lỗi cứng / mềm, band |
| [06_dedup](../diagrams/06_dedup.svg) | `pipeline/dedup.py`, `dedup_global.py` | cổng quyền, exact / MinHash-LSH theo văn bản, L1 bao hàm, exact theo đoạn, họ trùng, kho dấu vân tay + vòng 2 |
| [07_embed_reduce](../diagrams/07_embed_reduce.svg) | `pipeline/embed.py`, `reduce.py`, `viz.py` | embedding, PCA / UMAP / HDBSCAN, bản đồ |
| [08_finalize](../diagrams/08_finalize.svg) | `pipeline/knowledge.py`, `contamination.py`, `audit.py`, `report.py` | verdict vòng 2, clean, knowledge unit, segment CPT, quét nhiễm benchmark, audit, report |
| [09_curator](../diagrams/09_curator.svg) | `pipeline/curator.py` | chạy song song NeMo Curator + Ray |
| [10_sea_download](../diagrams/10_sea_download.svg) | `vi_corpus/sea/` | tải SEA có khoá, checkpoint từng file |
| [11_stbook_ocr](../diagrams/11_stbook_ocr.svg) | `vi_corpus/stbook/`, `common/ocr.py` | OCR sách bằng bộ cũ Paddle + VietOCR (nay là tầng dự phòng của chuỗi VLM), `clean_pages` |
| [12_giao_trinh](../diagrams/12_giao_trinh.svg) | `vi_corpus/giao_trinh/`, `common/batch_extract.py`, `pdf_text.py` | kiểm kê, trích text theo trang |
| [13_stbook_ocr_vlm](../diagrams/13_stbook_ocr_vlm.svg) | `vi_corpus/stbook/ocr_vlm.py`, `ocr_bakeoff/cascade.py`, `guard.py` | OCR sách bằng chuỗi VLM (O-20): kiểm từng trang, chạy lại, dự phòng |
| [22_vjol_vista](../diagrams/22_vjol_vista.svg) | `vi_corpus/vjol/`, `vi_corpus/vista/` | VJOL / VISTA từ PDF tới bản ghi: lớp chữ, dò trang hỏng, OCR VLM, sinh bản ghi |
| [23_shard_run](../diagrams/23_shard_run.svg) | `scripts/run_pipeline_cpu.sh`, `dedup_global.py`, `summarize_runs.py` | chạy cả kho VJOL / VISTA chia phần (shard) rồi dedup toàn cục |

Luồng tổng quát bằng chữ (phần nét đứt là thiết kế chưa code). **Stage `content` (5b, NS-53 / NS-55, tầng 1 có code 2026-12-08) chen giữa `dedup` và `embed` / `finalize`**, xem mục 10:
```mermaid
flowchart TD
    R["Source registry\n(owner, license, domain, path, format)"] --> X["Trích text theo nguồn\nSEA: đọc thẳng · stbook: OCR VLM · giáo trình: PyMuPDF / parser / OCR\nVJOL, VISTA: lớp chữ + OCR VLM (sơ đồ 22)"]
    X --> I["1. ingest\nschema chung, giữ source_path + sha256"]
    I --> P["2. prepare\nNFC, xoá dòng lặp, cắt đoạn theo token Qwen3"]
    P --> L["3. language\nfastText lid.176 theo đoạn"]
    L --> Q["4. quality\nđiểm, band A/B/C/D, reason code"]
    Q --> D1["5. dedup vòng 1\nexact + MinHash cả văn bản + L1 bao hàm"]
    D1 --> C["5b. content (tầng 1: mật độ cụm từ cờ bạc / người lớn)\nkept → rejected:content, file nhỏ 05b_content.parquet"]
    C --> E
    C --> F
    C -.-> CT["content tầng 2 (thù ghét) / tầng 3 (LLM judge)"]:::todo
    E["6-7. embed + reduce (tuỳ chọn)"]
    D1 --> D2["dedup vòng 2 toàn cục\nscripts/dedup_global.py"]
    D2 --> F["8. finalize\nclean, knowledge unit, cpt_segments, audit, report"]
    E --> F
    F --> K["scripts/cpt_pack.py\nchuỗi 8.192 token"]
    Q -.-> QM["quality_model (L-05)"]:::todo
    D1 -.-> SD["semantic dedup (L3)"]:::todo
    F -.-> MIX["cpt_mix (L-06)"]:::todo
    classDef todo stroke-dasharray: 5 5,fill:#f5f5f5
```

## 3. Schema chung của clean corpus
`doc_id, source_key, source_path, source_sha256, text, language, domain, license, owner, rights_status, quality_band, reason_codes[], token_count, dedup_family_id, parser, normalizer_version, created_at`

KPI "≥95% truy vết nguồn" = tỷ lệ bản ghi có đủ `source_key`, `source_path`, `source_sha256`.

## 4. Quy tắc theo nguồn
| Nguồn | Điểm cần nhớ |
|---|---|
| SEA | Đã là text nên bỏ bước parse. `conversations` của SEA-Instruct-2602 là chuỗi Python-repr → `ast.literal_eval`, không dùng `json.loads`. |
| stbook | PDF toàn ảnh (mỗi trang 1 JPEG) nên bỏ triage, OCR thẳng: PaddleOCR detect + VietOCR nhận dạng (`vi_corpus/common/ocr.py`), kết quả ở `interim/stbook_ocr/`. Mỗi cuốn một bản ghi; ingest làm sạch theo trang bằng `vi_corpus/stbook/clean.py` (bỏ trang không phải nội dung, số trang / tiêu đề chạy, nối câu vắt trang; SB-02 ... SB-06) và **bỏ chú thích cuối trang** cùng số đánh dấu (SB-10, SB-12): gạch ngăn chú thích dò trên ảnh trang (`vi_corpus/stbook/layout.py`, tính một lần bằng `scripts/stbook/build_layout.py`, lưu ở `interim/stbook_layout/`), điểm cắt chọn theo lượng chữ dưới gạch; trang không thấy gạch chỉ bỏ khi là trích dẫn rõ ràng. Mục cuối sách (SB-14): bỏ thư mục; giữ "Chú thích" và "Chỉ dẫn tên người", cắt số trang tra cứu. |
| Giáo trình (Drive) | PDF/pptx, phần lớn có lớp chữ; trích bằng `vi_corpus/common/pdf_text.py`, làm sạch theo trang (header/footer, ghép dòng) trước khi ghép văn bản. Giữ sách tiếng Anh. Chi tiết: `docs/sources/GIAO_TRINH.md`. |
| VISTA / VJOL | Chỉ **xử lý**, không crawl; dùng chung một bộ xử lý bài báo PDF (`vi_corpus/vjol/`, VISTA chỉ thêm bố cục / nối metadata riêng). Trích lớp chữ bằng PyMuPDF cho mọi trang, trang scan và trang lỗi font OCR bằng chuỗi VLM, làm sạch lúc sinh bản ghi (bỏ bìa, mục lục, tài liệu tham khảo, tiêu đề chạy; khôi phục chữ ư / ơ; che email, số điện thoại), checkpoint theo sha256 nội dung. Stage quality có các mã chữ hỏng riêng. Sơ đồ 22; chi tiết `docs/README.md` Phần G, `docs/sources/VISTA.md`. Quyền chưa rõ → `rights_quarantine` (chỉ gắn nhãn). |

## 5. Điểm đã điều chỉnh so với repo tham khảo
1. Split train/val/test chuyển xuống tầng knowledge unit (ảnh yêu cầu ma trận CPT/SFT/Hybrid).
2. Reducer/visualize: một `cluster_id` chung, HDBSCAN chạy một lần **trên ma trận embedding gốc** như ViLA (`--cluster-space raw`, mặc định; `pca50` / `umap10` là bước trung gian khi vector nhiều chiều quá nặng), không chạy trên toạ độ 2D (R-28). PCA 2D và UMAP 2D chỉ để vẽ, cùng tô theo nhãn đó. `min_cluster_size` mặc định theo ViLA `max(2, min(20, n // 10))`, `min_samples` chỉ truyền khi đặt rõ; tham số, số chiều, số cụm, tỉ lệ nhiễu ghi vào `manifest["reduce"]["cluster"]` và nhãn bản đồ (R-29, R-30). **Chưa làm**: fit trên mẫu phân tầng và dùng Datashader khi trên 100k điểm (`reduce.py` đang fit toàn bộ, `viz.py` vẽ plotly WebGL).
3. Dedup viết mới (ViLA chưa có): theo văn bản (R-19), exact + fuzzy MinHash cấu hình A (R-34) + L1 bao hàm + exact theo đoạn, nhóm `cpt` / `sft` (Q4), ưu tiên nguồn VJOL → SEA → stbook → khác (R-15), 2 vòng (D-09), gán `dedup_family_id`.
4. Không dùng normalizer/NER pháp lý của ViLA cho văn bản khoa học hoặc SEA.
5. Rights gate cấu hình trong source registry, mặc định `unknown -> quarantine`, **hiện chỉ gắn nhãn** (R-01): không loại, không ảnh hưởng dedup / knowledge unit.
6. Chỉ dùng uv + `pyproject.toml` (không còn `requirements.txt`).

## 6. Đợt code 2026-10-08 (các quyết định không cần chạy server)
Theo `docs/project/DECISION_LOG.md` (mục "Phiên 2026-10-08 (code)"). Mọi số ngưỡng dưới đây là giá trị khởi điểm đã chốt, **chưa hiệu chỉnh** trên dữ liệu thật.

| Stage | Thay đổi | Quyết định |
|---|---|---|
| mọi stage | **Vân tay stage**: băm(tham số stage + phiên bản code + vân tay stage trước; ingest dùng danh sách file đầu vào + kích thước). Mỗi stage chỉ băm các trường hồ sơ nguồn nó đọc (`runner.PROFILE_FIELDS`): chỉnh ngưỡng chất lượng chỉ chạy lại từ quality. Chỉ băm hồ sơ / ưu tiên của nguồn trong `--mix` và chỉ tên + kích thước file phụ trợ (không phải đường dẫn), nên sửa nguồn khác hay đổi cách viết `--data-root` không làm lệch; vân tay ghi theo cách băm cũ vẫn được nhận và tự đổi sang cách mới (`runner.match_fingerprints`, FP-01). Dữ liệu thô của nguồn không còn thì dừng, không xoá / tính lại gì; `--keep-stale` để finalize từ kết quả đã có (FP-03). Kiểm trước khi chạy lại: `scripts/check_fingerprints.py` (chỉ đọc). Lệch thì xoá stage đó và các stage sau rồi chạy lại; `--keep-stale` cố ý dùng kết quả cũ; run cũ chưa có vân tay: cảnh báo. | G-02 |
| prepare | Đếm token bằng tokenizer thật (`--tokenizer`, mặc định `hf:Qwen/Qwen3-0.6B`; `tiktoken:<enc>`, `words`). | D-01, R-35 |
| prepare | Normalize giữ khoảng trắng đầu dòng cho văn bản có code (`has_code` nhận diện trên text còn thụt lề; chỉ gộp khoảng trắng giữa dòng), văn bản khác vẫn bỏ; manifest đếm `indent_kept_docs` (C-09). Xoá dòng lặp (`lines.py`): A trong văn bản (dòng giống liền nhau, dòng ngắn < 10 từ lặp ≥ 3 lần, dòng số trang; văn bản có code / bảng được miễn, C-07); B `clean_pages` có sẵn, nay đếm số dòng bỏ (`meta.page_lines_removed`); C liên văn bản chỉ cho nguồn web (dòng có ở ≥ max(20; 0,01% số văn bản)). Cột `lines_removed`, `chars_removed`; report liệt kê dòng bị xoá nhiều nhất. | D-04 |
| prepare | Cắt đoạn theo token: mục tiêu 1.024, tối đa 2.048, đoạn cuối < 256 gộp vào trước (gộp sẽ vượt 2.048 thì mượn các đoạn văn cuối của đoạn trước); chỗ cắt: dòng tiêu đề → dòng trống → hết câu (mảnh gom tới 1.024) → cắt cứng (chia đều). Bài web chỉ cắt khi > 2.048 token; SEA-Instruct không cắt. Mỗi đoạn mang `doc_sha256`, `doc_minhash` của cả văn bản gốc. | D-10 |
| language | fastText `lid.176` theo đoạn văn (tối đa 50 đoạn rải đều), `lang_mix` JSON, trọng số theo số chữ cái, bỏ đoạn < 10 chữ cái (trừ khi mọi đoạn đều ngắn), `lang_score` = phần chữ cái × độ tin cậy của ngôn ngữ chính; SEA-Instruct bỏ lượt `system` và tiền tố vai. Mô hình tải một lần vào `VI_CORPUS_MODEL_DIR` (mặc định `~/.cache/vi_corpus`). `--lang-model heuristic` giữ cách cũ. | D-02, R-20 |
| quality | Mã mới: `low_lang_score` (< `min_lang_score` của nguồn, 0,65; giáo trình 0,5; −10), `mixed_language` (chỉ gắn nhãn, R-33), `low_diacritic` (tiếng Việt không dấu, −15). Mã cứng `garbled_font` (band D): >= 8% từ (>= 10 từ) có >= 2 dấu thanh, tức chữ hỏng do font PDF (`vi_corpus/common/garbled.py`); lưới an toàn cho J-10. | D-02, R-33, J-10 |
| dedup | Theo văn bản (gom đoạn theo `parent_doc_id`), nhóm `cpt` dedup chung mọi nguồn, `sft` (SEA-Instruct) riêng; giữ bản theo ưu tiên nguồn → điểm rule trung bình → doc_id. MinHash băm **cả văn bản** (theo khối 8.192 shingle, không cắt 20.000 từ đầu như trước). L1 bao hàm: văn bản có ≥ 80% đoạn văn dài nằm trong một văn bản lớn hơn bị loại `contained`. Exact theo đoạn sau cùng. LSH vector hoá theo băng. Thống kê và report.html (mục "Họ trùng") in số trùng theo loại và cỡ họ lớn nhất theo nhóm. | D-03, R-15, R-19, Q4, G-05 bước 3 |
| dedup | Vòng 1 ghi kho dấu vân tay `state/dedup_index/<nguồn>/<run>.parquet` (không có text) cho **mọi** văn bản của lần chạy: văn bản bị loại ghi thành bia mộ (`alive=False`), mỗi dòng có `written_at` và `rights_status`; file của lần chạy được ghi đè cho mọi nguồn trong mix (kể cả rỗng), file cùng tên lần chạy của nguồn đã bỏ khỏi mix bị xoá. Kho gắn với vân tay của `05_dedup.parquet`: `05_dedup` bị xoá hay dedup chạy lại với `--no-dedup-index` thì kho của lần chạy bị xoá, kho lệch thì ghi lại. Vòng 2 `scripts/dedup_global.py` lấy dòng **mới nhất theo `written_at`** của mỗi văn bản (bia mộ ra status `dropped`; áp vào lần chạy cũ hơn thì đếm `superseded`, chỉ nên finalize lần chạy mới nhất của nguồn), tính lại ưu tiên từ `source_key` (`--priority`), `--rights-gate enforce` đánh `rights` cho văn bản quyền chưa rõ; ghi `processed/dedup_global/verdict.parquet`. `--global-verdict` áp verdict trước khi dựng knowledge unit (`rights` → `rejected:rights`). | D-09, R-01, R-15 |
| reduce | HDBSCAN trên không gian gốc, tham số cấu hình được (xem mục 5.2). `--embed-scope kept` chỉ nhúng bản giữ lại. | G-01, R-05 |
| finalize | `cpt_segments.parquet` (T-07): nối MỌI đoạn CPT liền nhau còn giữ của cùng văn bản thành một segment, không giới hạn độ dài, kèm lineage, quyền, họ trùng, số token và vị trí từng đoạn, cờ đầu/cuối văn bản, metadata ở cột riêng (T-09). Cắt theo ngữ cảnh 8.192 token (T-08) + best-fit packing + EOS chỉ ở cuối thật là việc của `scripts/cpt_pack.py` (`vi_corpus/pipeline/cpt_pack.py`), tiền tố metadata tắt mặc định (`--use-metadata-prefix`). Manifest đếm candidate (KU CPT) và instruction (KU SFT). Quét nhiễm benchmark 13-gram với `configs/benchmarks/*.txt|*.jsonl` (danh sách hiện rỗng). `--compare-tokenizers` ghi tổng token theo tokenizer khác. | R-09, R-16, D-01 |
| giáo trình | Parser theo magic bytes (`vi_corpus/common/parsers/`): pdf, docx, pptx, doc / ppt (LibreOffice), djvu (djvulibre + OCR trang không chữ), html (trafilatura), epub (ebooklib); thiếu công cụ thì `skipped`, chạy lại bằng `--retry-skipped`. | D-05, R-14 |
| VJOL | `scripts/vjol/extract.py`: mẫu chia đều theo năm (`--sample-docs`, mẫu nhỏ nằm trong mẫu lớn), PyMuPDF cho mọi trang, trang scan OCR song song bằng chuỗi VLM (O-20) rồi bỏ bìa / mục lục / tài liệu tham khảo và nối metadata tạp chí khi sinh bản ghi; hồ sơ `PROFILES["vjol"]` giữ vi + en. Trang lỗi font (chữ hỏng, J-10) đi OCR VLM vẽ lại cả trang; chưa có `cmap_healer` / parser bố cục. | J-01 ... J-06, R-26 |
| ngoài pipeline | `scripts/make_judge_sample.py`: mẫu chấm LLM (~10% SFT, ~70% qua rule, phân tầng nguồn × độ dài, water-filling). | G-06, R-11 |

**Chưa code (cần server hoặc số đo trước)**: G-05 bước 2 (đọc 50 cặp Jaccard [0,7; 0,8), S-11), G-07 shard / Arrow (D-06, đo trước), G-08 / D-11 / R-04 Qwen3-Embedding (đọc model card, S-6), L3 semantic dedup (R-03, sau G-08), script chấm LLM (thang Q6 chưa duyệt), lưới tham số HDBSCAN của G-01 (chạy trên run 10.000 ở server).

**Giới hạn đã biết**: MinHash cả văn bản làm đổi chữ ký của sách dài > 20.000 từ so với run cũ (`MINHASH_VERSION` 2, vân tay tự chạy lại từ prepare). File kho của run cũ (trước bia mộ) không có `written_at` nên luôn thua dòng mới. L1 bao hàm chỉ trong phạm vi một lần chạy (kho vòng 2 chưa có hash đoạn văn). Recall MinHash cấu hình A đo bằng bản cấy (`tests/test_dedup_recall.py`): sửa 1% → 1,0; 2% → 0,875; 5% → 0; cắt 10% hai đầu → 0,5. Tokenizer Qwen3 thật và fastText thật chưa chạy trong test tự động (không mạng); test fastText tự bật khi có `lid.176.bin`.

## 7. Đợt code 2026-10-09 (F-01, F-03, F-04, F-07)
Theo `docs/project/DECISION_LOG.md` (mục "Phiên 2026-10-09 (rà run 10.000 mẫu…)" và O-01 của phiên code cùng ngày). Ngưỡng là khởi điểm, chưa chạy lại run 10.000 mẫu để so.

| Stage | Thay đổi | Quyết định |
|---|---|---|
| ingest | `INGEST_VERSION` (2) nằm trong vân tay stage: đổi `iter_records` / `row_to_record` thì nâng số này để chạy lại từ ingest. | F-04 |
| prepare | `SourceProfile.in_doc_line_clean` (False cho `sea_instruct_2602`): SFT không qua xoá dòng mục A. Dòng dẫn kết thúc bằng `:` không bị luật "dòng ngắn lặp". `top_removed` thống kê theo nguồn. `LINES_VERSION` 5. | F-01 |
| language, quality | `vi_corpus/pipeline/spans.py`: `strip_math_code` bỏ khối ``` ```, `$$…$$`, `\[…\]`, `\(…\)` và `$…$` có ký hiệu toán. Language đo trên phần còn lại; hội thoại SFT đo `language` / `lang_score` trên lượt người dùng (≥ 20 chữ cái, không thì mọi lượt), `lang_mix` trên mọi lượt, cột mới `lang_answer`; không còn chữ cái thì `language="und"` (mã mềm `lang_unknown`, không trừ điểm). Quality đo `rep_trigram`, `alpha`, `symbol`, `digit`, `upper`, `mean_word_len`, `vi_diacritic` trên văn xuôi; thêm `prose_words`, `math_share`, `rep_trigram_raw`; văn bản gần như toàn công thức được miễn các mã hình dạng, trừ vòng lặp (`rep_trigram_raw` ≥ 0,8). `dup_line` bỏ dòng không có chữ cái. `LANG_VERSION` 3, `QUALITY_VERSION` 3. Report thêm mục "Công thức / code và hội thoại SFT". | F-03, F-07, F-01 |

## 8. Sửa sau run 10.000 mẫu lần 2 (2026-10-12, I-01…I-04)

| Stage | Thay đổi | Quyết định |
|---|---|---|
| language | Trọng số `lang_mix` / `lang_score` theo số chữ cái thay vì số ký tự; đoạn < `SEGMENT_MIN_LETTERS` (10) chữ cái không đưa vào fastText trừ khi mọi đoạn đều ngắn; công thức / code bỏ theo từng lượt thoại. `LANG_VERSION` 4. | I-01 |
| language, quality | `strip_math_code`: số `$$` (ngoài khối code) lẻ thì không bỏ vùng `$$` nào. `SPANS_VERSION` 2. | I-02 |
| prepare | Đoạn văn > 2.048 token gom mảnh tới 1.024 (không tới 2.048); cắt cứng chia đều; đoạn đuôi < 256 không gộp được thì mượn đoạn văn cuối của đoạn trước. `CHUNK_VERSION` 4. | I-03 |
| report | Biểu đồ số token: ghi cận dưới dưới từng cột, cột cuối "≥4096", bỏ chữ "thang log" (các khoảng rộng không đều nhưng vẽ đều). | I-04 |

**Chưa code**: F-02 (thứ tự đọc OCR nhiều cột) tạm dừng chờ kết quả so sánh engine OCR (F-11, công cụ ở `scripts/ocr_bakeoff/`, README Phần F).

## 9. Đợt thay đổi 10-11/2026 (VJOL / VISTA, chạy cả kho, đóng gói CPT)

Chi tiết quyết định ở `docs/project/DECISION_LOG.md` (mã J-xx, VS-xx, T-xx, PP-xx); sơ đồ 22 và 23.

| Phần | Thay đổi | Quyết định |
|---|---|---|
| ingest, quality | Nguồn VJOL (từ 10/2026) và VISTA (11/2026): `PROFILES["vjol"]` (chunked, vi + en), `PROFILES["vista"]` dùng lại hồ sơ VJOL; stage quality thêm mã cứng `garbled_font`, `private_use_chars`, `math_font_junk`, `lost_diacritics`, `reversed_text`, `lost_letters`, `odd_words`, số đo `tone_shift` / `dropped_letters` / `gibberish` / `joined_words` (chỉ đo, chưa loại); perplexity Qwen3-0.6B tuỳ chọn (`--perplexity-model`); sửa "ph-ơng / l-ơng" bằng mô hình ngôn ngữ nhỏ (`--hyphen-lm-model`). | J-xx, VS-04, PP-01 |
| ingest, runner | `--take-all` (giữ mọi đoạn của nguồn sách, không lấy mẫu) và `--shard I/N` (chỉ vjol / vista; PDF chia theo sha256 thành N lần chạy độc lập vừa RAM); manifest ghi `peak_rss_mb`. | VS-06 |
| ngoài pipeline | `scripts/dedup_global.py` gộp kho dấu vân tay của mọi phần; `make pipeline-cpu` (shards → dedup → finalize → summary, 128 phần song song), `make pipeline-progress`, `scripts/vista/summarize_runs.py`, `scripts/vista/run_vista.sh`. | PP-03, VS-06 |
| finalize | `cpt_segments.parquet` thay `cpt_blocks` (nối mọi đoạn liền nhau, không giới hạn độ dài); `scripts/cpt_pack.py` cắt theo 8.192 token, best-fit, EOS chỉ ở cuối văn bản thật, tiền tố metadata tắt mặc định. | T-07..T-09 |
| OCR | Lưu `text_md` (markdown gốc của OCR VLM) cạnh `text`; pipeline chưa đọc (`text_format` luôn "plain"). | T-06 |
| ngoài pipeline | `vi_corpus/source_probe/` + `scripts/source_probe/probe_hf.py`: kiểm nhanh chất lượng nguồn ứng viên từ mẫu từ xa bằng stage language + quality. | NS-11 |

**Giới hạn đã biết**: mọi stage vẫn giữ cả lần chạy trong RAM (chưa có shard / Arrow theo D-06 cho SEA); `make pipeline-cpu` đã chạy thật cả kho cho VJOL, VISTA, `phap_luat*`, `anle`, `tulieuvankien` (RAM mỗi phần vài trăm MB tới ~55 GB tuỳ nguồn); SEA và FinePDFs cũng đã chạy xong cả kho (NS-62, NS-70); embedder mặc định vẫn là `multilingual-e5-base`, chưa chuyển sang Qwen3-Embedding (K-07).

## 10. Stage `content`: lọc nội dung người lớn / cờ bạc / thù ghét / công kích (NS-53, NS-55, K-34, K-35; tầng 1 có code 2026-12-08, FW-06)

Trước stage này pipeline không có cơ chế nào cho nhóm nội dung này: đo trên mẫu SEA 4.000 bản ghi (NS-54), đoạn khiêu dâm thô và spam "nhà cái, game bài" vẫn được giữ với `quality_score` 100.

- **Vị trí**: `runner.STAGES` = ingest, prepare, language, quality, dedup, **content**, embed, reduce, finalize (đánh số 5b, tên file `06_embeddings`, `07_reduced` giữ nguyên). Thêm / sửa stage này chỉ đổi vân tay của content, embed, reduce; ingest → dedup giữ nguyên, nên nguồn đã chạy full chỉ chạy content + finalize.
- **File**: stage KHÔNG ghi lại bản ghi. Nó ghi file nhỏ `05b_content.parquet` (`doc_id`, `parent_doc_id`, `source_key`, `flags`, `scores` JSON) cho các đoạn có khớp từ khoá; mỗi lần runner đọc `05_dedup.parquet` thì áp file đó lên bản ghi (`kept` → `rejected:content`, thêm reason code `content_gambling` / `content_adult`). Không nhân đôi `05_dedup`, và `--drop-intermediate` không xoá `05_dedup` vì stage này. `apply_verdict` (dedup vòng 2) chỉ đụng bản ghi `kept` nên không làm sống lại `rejected:content` (test `tests/test_content.py`).
- **Tầng 1 (code: `vi_corpus/pipeline/content.py`, cấu hình `configs/content/keywords.json`, có `version`; nội dung file được băm vào vân tay)**: danh sách cụm `strong` (trọng số 1: "nhà cái", "soi kèo", "nổ hũ", tên nhà cái, từ tục) và `medium` (0,5: "cá độ", "casino", "xổ số", "dương vật"...), khớp chữ thường theo ranh giới từ, cụm dài nhất thắng. Không có từ đơn mơ hồ ("lô", "đề", "kèo", "cược", "chơi"); đã bỏ các cụm khớp nhầm khi đọc ngữ cảnh: "đề về" ("vấn đề về"), "cầu lô" ("yêu cầu lô"), "mông" (Mông Cổ), "xuất tinh" ("sản xuất tinh gọn"), "làm tình" ("làm tình trạng"), "gái bao" ("con gái bao giờ"), "lộ hàng" ("hối lộ hàng").
  - Một đơn vị (đoạn, hoặc cả văn bản = mọi đoạn cùng `parent_doc_id`) bị đánh dấu nhóm X khi đủ cả: điểm ≥ `min_score`; số cụm khác nhau ≥ `min_distinct` (2); số cụm strong khác nhau ≥ `min_strong` (1); mật độ = điểm × 1000 / max(số từ, `word_floor` 150) ≥ `density`; mật độ riêng cụm strong ≥ `strong_density` (3). Đoạn bị loại khi chính nó hoặc văn bản chứa nó bị đánh dấu.
  - Ngưỡng hiện tại (*Claude chọn, chờ duyệt*, FW-C2): cờ bạc `density` 6, `min_score` 3; người lớn `density` 4,5, `min_score` 2.
  - Cụm ngữ cảnh: có ≥ 2 lần khớp cụm ngữ cảnh của nhóm ("công an", "khởi tố", "xét xử"... cho cờ bạc; "bác sĩ", "điều trị", "bệnh"... cho người lớn) **và** mật độ cụm ngữ cảnh ≥ 2 / 1000 từ thì hai ngưỡng mật độ nhân 2. Tin triệt phá đường dây cá độ, bài sức khoẻ sinh sản được dễ hơn.
  - `exempt_sources`: nguồn tuyển chọn không bị chấm (sea_instruct_2602: bài xác suất roulette, câu trả lời từ chối là dữ liệu có ích; anle, phap_luat, phap_luat_legacy, vjol, vista, giao_trinh, tulieuvankien, stbook, finepdfs_edu_vi, finepdfs_vi, finewiki_vi). Đo trên phần mẫu: bản án về tội đánh bạc (anle) dày "cá độ bóng đá", "tiền cược" không kém trang cá cược (42 / 11.685 đoạn bị đánh dấu); luật về xổ số, bài xã hội học về tệ nạn lô đề, bài về poker của von Neumann cũng bị đánh dấu nếu không miễn. Thực chất stage nhắm 3 nguồn web: `fineweb2_vi`, `sea_pile_v2`, `sea_lion_pile_v1`.
- **Đã chạy cả kho (tới 2026-12-16)**: `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi` (hplt2: loại 5,63 triệu / 120,81 triệu đoạn, gồm `content_spun`, gambling, adult, doorway). SEA và nguồn giao trước 2026-12-08 chưa qua `content` (SEA cần `--keep-stale` vì raw đã xoá, hoặc hậu lọc parquet, NS-86). Tầng mô hình chưa code: `docs/design/CONTENT_FILTER.md`.
- **Số đo tầng 1 (2026-12-08, quét trực tiếp `05_dedup` không qua `run_pipeline`)**: xem `docs/project/TASKS.md` mục L (FW-06) cho tỉ lệ loại theo nguồn và kết quả đọc tay.
- **Chạy**: `make pipeline-cpu ... STEP=content` (`--until content`, từng phần, không cần verdict), hoặc để `finalize` tự chạy content. `scripts/hf/stream_deliver.py` gọi finalize nên cũng tự chạy content; với SEA (raw đã xoá) dùng `--keep-stale`, content chỉ đọc `05_dedup`. `--content-keywords <file>` đổi file danh sách.
- **Tầng 2 / 3 (chưa code)**: (2) bộ phân loại nhỏ cho thù ghét / công kích (cờ mềm lúc đầu), huấn luyện từ nhãn của mô hình mạnh; (3) LLM judge trên mẫu (K-06) để đo độ chính xác, độ phủ và gán nhãn. Chỗ móc: `content.TIERS` (thêm hàm `(rows, cfg) -> (dòng file phụ, thống kê)`; `flags` của nhiều tầng được gộp). Mô hình tiếng Việt làm judge chưa chọn.
- **Lưu ý**: họ trùng có đại diện bị lọc thì mất cả họ (bản sao của trang spam cũng là spam). `state/dedup_index/` vẫn chứa đoạn bị lọc. Verdict dedup vòng 2 áp SAU content trong finalize, nên đoạn vừa bị content loại vừa trùng toàn cục được đếm là `rejected:content`; tập `kept` cuối không đổi theo thứ tự này. Audit có mục `content` (số đoạn / từ / token bị loại theo nguồn và reason code); report thêm cột "Loại: nội dung" và mẫu đọc bằng mắt.


## 11. Đợt thay đổi 12/2026 (nguồn web mới, kho lớn, giao dữ liệu)

Chi tiết quyết định ở `docs/project/DECISION_LOG.md` (NS-72..NS-109); thiết kế từng nguồn ở `docs/sources/`.

| Phần | Thay đổi | Quyết định |
|---|---|---|
| ingest, hồ sơ nguồn | Nguồn mới: `fineweb2_vi`, `finewiki_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi` (đều `take_all`, chia phần theo row group parquet, `SourceSpec` kiểu `parquet_rg` hoặc `finewiki`). Mỗi nguồn có khoá vân tay riêng (`CLEAN_VERSION` của `vi_corpus/<nguồn>/clean.py`) để sửa luật nguồn này không đổi vân tay nguồn khác. `SOURCE_PRIORITY`: finewiki_vi 0, fineweb2_vi 7, bkai_news 9, tmnam20_news 10, hplt2_vi 11 (nguồn web mới thấp nhất, trùng thì giữ bản nguồn đã giao). | NS-73, NS-75, NS-87, NS-97, NS-99, NS-103 |
| quality | Trường hồ sơ mới: `fuzzy_min_words` (văn bản ngắn không dự dedup mờ; finewiki 150, tmnam20_news 320), `nodiac_hard` 0,05 cho nguồn web, `junk_min_share` (hplt2 0,05), `prose_gate` (chỉ `finewiki_vi`, chấm lại đoạn bảng / danh sách trên phần văn xuôi), `min_words` 60 cho `bkai_news` / `tmnam20_news`. | NS-80, NS-85, NS-86, NS-97, NS-103 |
| ingest (nguồn web) | Lớp lọc rác web dùng chung `vi_corpus/fineweb2/junk.py` + `configs/content/web_junk_fineweb2.json` (reason `content_spun`...), luật `content_doorway` của HPLT (`vi_corpus/hplt2/doorway.py`), che thông tin cá nhân của HPLT (`vi_corpus/hplt2/pii.py`: `[SỐ ĐIỆN THOẠI]`, `[EMAIL]`), cắt khối "Tin liên quan". | NS-85, NS-103, NS-104 |
| dedup vòng 2 | Kho lớn (> ~150 triệu văn bản): `scripts/dedup_global_scale.py` (bản mảng, `vi_corpus/pipeline/dedup_scale.py`) và `scripts/dedup_global_scale_seq.py` (LSH tuần tự, `--interleave --no-thp`, vì bản có `fork` đứng yên ở 228 triệu văn bản); `scripts/compare_verdicts.py` so verdict cũ / mới. Verdict gần nhất tính trên 340.391.103 văn bản của mọi nguồn. | NS-87, NS-100, NS-106 |
| content | Tầng 1 từ khoá + lớp rác web đã chạy cả kho cho 4 nguồn (mục 10); `make pipeline-cpu STEP=content`. | NS-55, NS-96, NS-99 |
| giao dữ liệu | `scripts/hf/stream_deliver.py` (finalize + đẩy MinIO cuốn chiếu khi thiếu đĩa), `scripts/hf/export_pipeline.py --minio --delete-after` (parquet sạch lên `processed/<nguồn>/cpu/`), file trung gian `05_dedup` + `05b_content` lên `interim/<nguồn>/` để dọn đĩa mà không phải chạy lại. MinIO nhận cả raw lẫn processed. | NS-96, NS-98, NS-109 |
| NORMALIZER | `NORMALIZER_VERSION` 5 (đổi "ñ" đầu từ thành "đ"): đổi vân tay dedup, nguồn đã chạy phải dùng `--keep-stale` khi chạy lại một phần. | GT-10, NS-96 |
| tracking | `vi_corpus/common/tracking.py` (MLflow) chỉ cho training / thí nghiệm, ETL pipeline không log. | NS-107, NS-108 |

**Còn mở**: tầng mô hình của `content` (NS-91), quét nhiễm benchmark (`configs/benchmarks/` còn rỗng, K-01), dedup ngữ nghĩa, kiểm lại SEA qua `content`.

## Quy tắc chạy và đẩy dữ liệu (2026-12-04)

Pipeline chỉ chạy tới **xong dedup** (sau này tới xong bước `content` lọc nội dung nhạy cảm), và chỉ đẩy đoạn sạch ở thời điểm đó lên HF / MinIO. **Không sinh và không đẩy `cpt_segments` / knowledge unit cho bất kỳ nguồn nào**: `run_pipeline.py --no-knowledge` (mặc định trong `make pipeline-cpu`; `KNOWLEDGE=1` bật lại) làm finalize chỉ ghi `clean.parquet` (sau khi áp verdict dedup vòng 2), audit và report. MinIO chỉ nhận data thuần; HF luôn có `README_<nguồn>.md`.
