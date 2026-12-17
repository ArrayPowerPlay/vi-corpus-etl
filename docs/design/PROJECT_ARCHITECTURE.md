# Kiến trúc dự án vi-corpus-etl

Tài liệu mô tả **cấu trúc repo và cấu trúc dữ liệu**. Thiết kế các bước xử lý (parse → language → normalize → quality → dedup → knowledge unit) nằm ở [`docs/design/PIPELINE.md`](PIPELINE.md); danh mục nguồn ở [`docs/sources/SOURCES.md`](../sources/SOURCES.md); chiến lược giáo trình ở [`docs/sources/GIAO_TRINH.md`](../sources/GIAO_TRINH.md); các quyết định đã chốt ở [`docs/project/DECISION_LOG.md`](../project/DECISION_LOG.md).

Nguyên tắc chung:
- **Mỗi nguồn dữ liệu có gói code riêng (`vi_corpus/<nguồn>/`) và thư mục script riêng (`scripts/<nguồn>/`)**; phần dùng chung nằm ở `vi_corpus/common/`.
- **Raw-first**: `data/raw/` là bản gốc, không bao giờ bị sửa. Mọi bước xử lý đọc `raw/` và ghi ra `interim/` hoặc `processed/`.
- **Checkpoint theo đơn vị nhỏ** (file / cuốn sách), ghi nguyên tử; crash thì chạy lại đúng lệnh cũ.
- Một script tổng, `scripts/run_all.py`, chạy lần lượt script của từng nguồn.

## 1. Cây thư mục code

```
vi-corpus-etl/
├── CLAUDE.md                        # file .md duy nhất ở gốc repo; mọi tài liệu khác nằm trong docs/
├── Makefile                         # make count-ocr, make pipeline-cpu, make pipeline-progress (chạy cả kho bằng CPU, chia phần: VJOL, VISTA, phap_luat*, anle, tulieuvankien, SEA, FinePDFs, stbook, fineweb2_vi, finewiki_vi, bkai_news, tmnam20_news, hplt2_vi; thêm STEP=content)
├── pyproject.toml, uv.lock          # thư viện quản lý bằng uv (nhóm ocr: uv sync --group ocr; curator, viz)
├── .env                             # HF_TOKEN, khoá OCR nội bộ (không đưa lên git)
├── docs/
│   ├── README.md                    # hướng dẫn sử dụng từng phần + mục lục toàn bộ tài liệu
│   ├── project/                     # quản lý dự án: DECISION_LOG, PROGRESS, ROADMAP, TASKS, SERVER_TASK
│   ├── design/                      # thiết kế: PROJECT_ARCHITECTURE (file này), PIPELINE, CONTENT_FILTER, QUY_TRINH_XU_LY_NGUON, FinePDFs, VJOL, VISTA
│   ├── sources/                     # nguồn dữ liệu: SOURCES, SOURCE_CANDIDATES, GIAO_TRINH, VISTA, PHAP_LUAT, ANLE, TULIEUVANKIEN_INSPECT, STBOOK_OCR, WIKI_FINEWEB_LUANVAN, WIKI_SO_SANH, BKAI_NEWS, TMNAM20_NEWS, HPLT2, PERMISSION_EMAILS; html/ (VJOL_PIPELINE, VBPL_CRAWL_REPORT, CC_C4_KHAO_SAT, NGUON_DU_LIEU, ...); read_me/ (README_<nguồn>.md đẩy kèm HF)
│   ├── training/                    # đề xuất CPT + SFT: SUGGESTION (bản đầu), SUGGESTION_v2 (bản hiện hành)
│   └── diagrams/                    # SVG: 00 (luồng chính), 01..08 + 22..25 + 27 (vẽ bằng scripts/draw_diagrams.py), 09..13 (luồng con khác), 14..18 (SUGGESTION), 19..21 (SUGGESTION_v2), 26 (phụ thuộc task)
├── configs/
│   ├── ocr_bakeoff/engines.json     # cấu hình engine OCR cho đợt so sánh (lệnh dựng server, lời nhắc, giấy phép)
│   ├── content/                     # keywords.json (stage content tầng 1), web_junk_fineweb2.json (lớp lọc rác web)
│   └── benchmarks/                  # benchmark để quét nhiễm (hiện rỗng, K-01)
├── scripts/
│   ├── run_all.py                   # script tổng: chạy script con của từng nguồn
│   ├── run_pipeline.py              # pipeline chung (ingest → finalize) trên mẫu N hoặc cả kho (--take-all, --shard I/N)
│   ├── run_pipeline_cpu.sh          # chạy pipeline chung chỉ bằng CPU, chia phần, tới hết dedup, `--no-knowledge` mặc định (gọi qua make pipeline-cpu)
│   ├── pipeline_progress.py         # tiến độ + giờ dự kiến xong của make pipeline-cpu
│   ├── dedup_global.py              # dedup vòng 2 toàn cục trên kho dấu vân tay
│   ├── dedup_global_scale.py, dedup_global_scale_seq.py  # dedup vòng 2 cho kho lớn (> ~150 triệu văn bản; _seq = LSH tuần tự, dùng --interleave --no-thp)
│   ├── compare_verdicts.py, check_fingerprints.py        # so verdict cũ / mới; kiểm vân tay stage
│   ├── cpt_pack.py                  # cắt + ghép segment CPT thành chuỗi 8.192 token
│   ├── make_judge_sample.py         # mẫu 50k phân tầng cho LLM chấm
│   ├── count_ocr_pages.py           # đếm trang cần OCR của VJOL / VISTA (make count-ocr)
│   ├── build_unaccented.py          # sinh danh sách từ không dấu từ kho chữ sạch
│   ├── draw_diagrams.py             # vẽ lại sơ đồ docs/diagrams/00..08, 22..25
│   ├── bench_embed.py, head_clean.py  # đo tốc độ embed; xem đầu văn bản đã làm sạch
│   ├── sea/                         # download_all.py, download_sea_*.py (3 bộ), count_rows.py
│   ├── stbook/                      # crawl.py, ocr.py (Paddle + VietOCR), ocr_vlm.py + run_ocr_vlm.sh (chuỗi VLM, O-20), ocr_vlm_bench*, check_ocr_vlm.py, filter_ocr_pages.py (O-30)
│   ├── giao_trinh/                  # extract.py (xử lý thô giáo trình), survey.py (khảo sát)
│   ├── vjol/                        # extract.py + run_extract_vlm.sh (trích text), check_garbled*.py, audit_run.py, groundtruth.py, compare_runs.py, font_canary.py, plan_reocr.py, ...
│   ├── vista/                       # extract.py + run_extract_vlm.sh, run_vista.sh (cả đường đi), check_raw.py, producer_survey.py, summarize_runs.py
│   ├── anle/                        # download.py (nhãn ViLA), download_pdf.py (PDF gốc), extract.py (trích chữ, NS-49), inventory.py
│   ├── phap_luat/, vbpl/            # phap_luat/download.py (dataset HF); vbpl/crawl.py, compare_hf.py, merge_phap_luat.py (NS-24, NS-31)
│   ├── tulieuvankien/               # crawl.py (NS-50), extract.py (trích chữ + TCVN3, NS-56)
│   ├── finepdfs/                    # check_raw.py (F0), filter.py (F2: lọc chủ đề, 4 GPU), hand_eval.py (NS-59)
│   ├── fineweb2/, finewiki/         # download.py (+ check_raw.py): tải HF FineWeb-2 `vie_Latn`, FineWiki `viwiki`
│   ├── web_news/, tmnam20_news/, hplt2/  # web_news/download.py (BKAINewsCorpus + tmnam20/Vietnamese-News); tmnam20_news/ check_raw, make_sample, review_run, diff_clean; hplt2/ make_sample, check_run
│   ├── cbba/, ccnews/               # (chưa commit, 2026-12-17) download.py: tải `tmquan/cbba-toaan-gov-vn` (bản án) và phần tiếng Việt của `stanford-oval/ccnews`; chưa có adapter / registry
│   ├── hf/                          # export_*.py + upload_*.py: xuất parquet đoạn sạch và đẩy lên HF; export_pipeline.py (--minio) + stream_deliver.py: giao MinIO / HF cuốn chiếu cho mọi nguồn
│   ├── minio/                       # move_prefix.py: chuyển prefix MinIO bằng boto3 (rclone bị 403/504)
│   ├── ocr_bakeoff/                 # so sánh engine OCR (F-11): select_pages, build_syllables, run_engine, score, diagnose_gt, eval_guard, run_bakeoff.sh
│   ├── ocr_internal/                # thử OCR nội bộ VNPT trên mẫu VJOL + VISTA (OI-01): trial_vjol_vista.py, review_report.py
│   ├── source_probe/                # probe_hf.py: kiểm nhanh chất lượng nguồn ứng viên (NS-11)
│   ├── gpu_keepalive.py             # giữ GPU trên Run:ai không bị tự dừng khi job chỉ dùng CPU
│   └── run_with_gpu_keepalive.sh    # chạy một script bất kỳ kèm gpu_keepalive, chạy nền
├── vi_corpus/
│   ├── common/                      # dùng chung cho mọi nguồn
│   │   ├── registry.py, schema.py, state.py    # sổ đăng ký nguồn; schema + KPI truy vết; ghi JSON nguyên tử, khoá, log
│   │   ├── ocr.py, ocr_cascade.py, ocr_cache.py  # OCR một trang (Paddle + VietOCR); chuỗi VLM theo trang; bộ nhớ đệm OCR
│   │   ├── pdf_text.py, batch_extract.py, parsers/  # trích text PDF / pptx / docx / doc / ppt / djvu / html / epub; vòng xử lý theo lô có checkpoint
│   │   ├── garbled.py, defects.py, unaccented.py, unicode_clean.py, references.py, ocr_noise.py  # bộ dò chữ hỏng, khiếm khuyết, làm sạch
│   │   └── parquet_export.py
│   ├── sea/                         # nguồn SEA: datasets, hub, checkpoint, downloader, cli, reader
│   ├── stbook/                      # crawler/ (crawl PDF), ocr_books.py, ocr_vlm.py, ocr_parallel.py, ocr_check.py, ocr_filter.py
│   ├── giao_trinh/                  # extract.py (kiểm kê + trích text), records.py (bản ghi + Parquet)
│   ├── vjol/                        # bộ xử lý bài báo PDF dùng chung VJOL + VISTA: layout, extract, cli, records, clean, hyphen_fix, hyphen_lm, reocr, font_canary, audit, ...
│   ├── vista/                       # phần riêng của VISTA: layout, records, raw_check, producer_survey, summary
│   ├── anle/                        # clean, pii, defects, layout, records (NS-49, NS-57)
│   ├── vbpl/                        # sitemap, client, crawler, storage, reader, ssr, compare, merge, records (adapter phap_luat + phap_luat_legacy), dedup_check
│   ├── tulieuvankien/               # crawler, extract, records (NS-50, NS-56)
│   ├── finepdfs/                    # records, pages, catalog, topic_* (lọc chủ đề), vllm_fleet, gpu_pool (NS-59)
│   ├── fineweb2/                    # clean, junk (lớp lọc rác web dùng chung cho nguồn web mới)
│   ├── finewiki/                    # records, clean, gate (prose_gate), residue, truncation (bài cụt)
│   ├── bkai_news/, tmnam20_news/    # clean (làm sạch tin báo; CLEAN_VERSION riêng)
│   ├── hplt2/                       # clean, doorway (trang spam), pii (che thông tin cá nhân)
│   ├── cbba/                        # (chưa commit) clean.py cho bản án cbba_toaan, chưa nối vào registry
│   ├── hf_export.py                 # xuất parquet đoạn sạch theo schema giao dữ liệu
│   ├── pipeline/                    # pipeline chung: config, runner, ingest, normalize, lines, chunk, tokens, language, spans, quality, perplexity, dedup, dedup_global, dedup_scale, content, embed, reduce, viz, knowledge, cpt_pack, contamination, audit, report, curator, judge_sample, io
│   ├── ocr_bakeoff/                 # so sánh engine OCR + cascade, guard, metrics, scoring
│   ├── source_probe/                # specs, sample, measure: kiểm nhanh nguồn ứng viên
│   └── __init__.py
├── third_party/                     # opencv-contrib-python-shim: gói giả để paddlex không kéo opencv-contrib-python (J-31)
├── reports/                         # báo cáo nghiên cứu (hiện: Knowledge injection cho SFT tiếng Việt.md)
└── tests/                           # ~880 test không cần mạng: uv run pytest; tests/data/ = ca thử vàng VJOL
```

## 2. Cấu trúc thư mục dữ liệu

`--data-root` (mặc định biến `SEA_DATA_ROOT`, nếu không có thì `./data`). Mọi đường dẫn bên dưới tính từ đó; đường dẫn ghi trong state/kết quả đều là **tương đối**, nên chuyển cả thư mục sang ổ khác vẫn chạy tiếp được.

```
data/
├── raw/                                   # BẢN GỐC, không sửa
│   ├── sea_vi/                            #   nguồn SEA, giữ nguyên cấu trúc thư mục như trên HF
│   │   ├── sea_instruct_2602/Vietnamese/*.parquet          (12 file, ~2,7 GB)
│   │   ├── sea_pile_v2/vi/*.parquet                        (253 file, ~132 GB)
│   │   └── sea_lion_pile_v1/sea-pile-mc4/vi/*.jsonl.gz     (329 file, ~107 GB)
│   │       (mỗi bộ có thêm .cache/huggingface/ do thư viện HF tạo, đừng xoá khi đang tải)
│   ├── stbook/<danh-mục>/books.json, content/<product_id>.pdf   # đúng cấu trúc của crawler
│   ├── giao_trinh/<ngành>/<môn>/<file>    #   bản sao từ Google Drive bằng rclone (16 ngành)
│   ├── vjol/<năm>/<article_id>_<galley_id>.pdf, metadata/*.jsonl   # bài báo VJOL (chữ thường, J-02)
│   ├── vista/<năm>/<publication_id>.pdf, unknown/, metadata/*.jsonl  # bài báo VISTA (chép từ MinIO, VS-05)
│   ├── anle/{pdf/,documents-*.parquet}    #   PDF gốc (scripts/anle/download_pdf.py) + nhãn ViLA (download.py)
│   ├── phap_luat/data/*.parquet           #   dataset HF th1nhng0/vietnamese-legal-documents (0,8 GB)
│   ├── vbpl/doc/<md5[:2]>/<id>.json.gz, manifest.jsonl   # crawl vbpl.vn (JSON gateway)
│   ├── tulieuvankien/{list,html,files}/, index.jsonl, manifest.jsonl   # crawl tulieuvankien.dangcongsan.vn
│   ├── finepdfs_edu_vi/, finepdfs_vi/     #   parquet HF HuggingFaceFW/finepdfs(-edu), config vie_Latn (data/vie_Latn/)
│   ├── fineweb2_vi/, finewiki_vi/         #   parquet HF HuggingFaceFW/fineweb-2 (vie_Latn, 30 file) và finewiki (data/viwiki/)
│   ├── bkai_news/, tmnam20_news/          #   parquet HF BKAINewsCorpus và tmnam20/Vietnamese-News (8 thư mục báo; `all/` là bản sao, bị bỏ)
│   ├── hplt2_vi/                          #   parquet HF HPLT/HPLT2.0_cleaned, vie_Latn_1..5
│   └── giao_trinh_bo_sung_v1/, cbba_toaan/, ccnews_vi/   #   giáo trình đợt 2; bản án cbba và CC-NEWS tiếng Việt (script tải đã có, chưa có adapter)
├── interim/                               # kết quả trung gian của từng nguồn
│   ├── stbook_ocr/<danh-mục>/<product_id>.json     # text từng trang + metadata sách (chuỗi VLM: thêm page_info, stats)
│   ├── stbook_ocr_baseline/<danh-mục>/             # bản kết quả của bộ OCR cũ, chép sang trước khi chuỗi VLM ghi đè
│   ├── giao_trinh_text/<sha256>.json               # text từng trang + method, khoá theo sha256 file
│   ├── vjol_text/<sha256>.json, vista_text/<sha256>.json  # checkpoint trích text bài báo (method, tier, status, extract_version)
│   ├── anle_text/, tulieuvankien_text/             # checkpoint trích chữ PDF/doc/docx theo sha256
│   └── vjol_ocr_cache/, giao_trinh_ocr_cache/      # bộ nhớ đệm OCR theo trang (dùng lại khi trích lại)
├── processed/                             # kết quả cuối của từng nguồn (theo schema chung)
│   ├── giao_trinh/giao_trinh.parquet, vjol/vjol.parquet, vista/vista.parquet
│   ├── phap_luat/phap_luat_merged.parquet   # bảng gộp site vbpl + dataset HF (V-23)
│   ├── pipeline_runs/<tên lần chạy>/        # 01_ingest … 05_dedup, 05b_content (… 07_reduced), clean, audit, manifest, report.html; knowledge_units + cpt_segments chỉ khi không có --no-knowledge. Cả kho chia phần: <nguồn>_full_s<I>of<N>
│   ├── dedup_global_scale*/                 # verdict dedup vòng 2 cho kho lớn (…_fw, …_news_seq, …_hplt2)
│   ├── dedup_global/verdict.parquet         # kết quả dedup vòng 2
│   ├── ocr_count/, ocr_bakeoff/, source_probe/, ...  # kết quả các công cụ đo
├── state/                                 # checkpoint + khoá chống chạy trùng
│   ├── sea_instruct_2602/, sea_pile_v2/, sea_lion_pile_v1/   # <tên-file>.json + _manifest.json + .run.lock
│   ├── stbook_ocr/                        # .run.lock
│   ├── stbook_ocr_vlm/<worker>/, claims/  # .run.lock từng tiến trình + khoá nhận từng cuốn
│   ├── dedup_index/<nguồn>/<run>.parquet  # kho dấu vân tay dedup vòng 1
│   └── ...                                # giao_trinh, vjol_extract, vista_extract, ocr_count: do các bước tương ứng tạo
└── logs/<việc>_<ngày_giờ>.log             # log từng lần chạy
```

Ghi chú: state của SEA nằm ở `state/<bộ>/` (không nằm trong `raw/sea_vi/`) và chỉ lưu đường dẫn tương đối trong repo HF, kích thước, sha256, nên di chuyển `raw/` không làm mất checkpoint.

## 3. Luồng từng nguồn

| Nguồn | Tải về | raw | Bước xử lý | interim | processed |
|---|---|---|---|---|---|
| SEA | `scripts/sea/download_all.py` (Hugging Face, có checkpoint) | `raw/sea_vi/<bộ>/` | `vi_corpus/sea/reader.py` đọc thẳng về schema chung (đã là text, bỏ bước parse) | (không cần) | kế hoạch: các stage chung |
| stbook | `scripts/stbook/crawl.py` | `raw/stbook/` | `scripts/stbook/ocr_vlm.py` (chuỗi VLM Qwen3-VL-8B + bộ kiểm + OCR cũ dự phòng, O-20; `scripts/stbook/ocr.py` = bộ OCR cũ, checkpoint theo cuốn) | `interim/stbook_ocr/` | `ocr_books.iter_records`: mỗi cuốn một bản ghi |
| giáo trình | `rclone copy` từ Google Drive (chạy tay, xem `docs/sources/GIAO_TRINH.md`) | `raw/giao_trinh/` | `scripts/giao_trinh/extract.py`: kiểm kê sha256, trích text PDF/pptx, OCR trang scan (xuất Parquet tự động cuối lần chạy) | `interim/giao_trinh_text/<sha256>.json` | `processed/giao_trinh/giao_trinh.parquet` |
| VJOL | không crawl trong repo này | `raw/vjol/` | `scripts/vjol/extract.py`: PyMuPDF cho mọi trang; trang scan và trang lỗi font (J-10) OCR bằng chuỗi VLM (`run_extract_vlm.sh` cho 4 GPU); bài có lỗi nặng OCR lại cả bài; `--no-ocr` cho bản CPU (trang scan để `needs_ocr`); xem sơ đồ 22 | `interim/vjol_text/<sha256>.json` | `vjol/records.iter_records`: bỏ bìa / mục lục / tài liệu tham khảo / tiêu đề chạy, nối metadata tạp chí; `processed/vjol/vjol.parquet` |
| VISTA | không crawl trong repo này; đã chép từ MinIO về `raw/vista/` (VS-05) | `raw/vista/` | `scripts/vista/extract.py` (dùng chung bộ xử lý của VJOL; luật producer OCR đời cũ); `run_vista.sh` chạy cả đường đi | `interim/vista_text/<sha256>.json` | `vista/records.iter_records`: một bản ghi / PDF, `meta.publication_ids`; `processed/vista/vista.parquet` |
| phap_luat + vbpl | `scripts/phap_luat/download.py` (dataset HF) + `scripts/vbpl/crawl.py` (JSON gateway, NS-24) | `raw/phap_luat/`, `raw/vbpl/` | `scripts/vbpl/merge_phap_luat.py` gộp site + HF (NS-31); adapter `vbpl/records.py` (`phap_luat`, `phap_luat_legacy`) | (không cần) | `processed/phap_luat/phap_luat_merged.parquet`; pipeline chung chia 64 phần theo sha256(id) |
| anle | `scripts/anle/download.py` (nhãn ViLA) + `download_pdf.py` (PDF gốc) | `raw/anle/` | `scripts/anle/extract.py` (lớp chữ PDF, NS-49), `anle/clean.py`, `pii.py`, adapter `anle/records.py` | `interim/anle_text/<sha256>.json` | pipeline chung, `PROFILES["anle"]` |
| tulieuvankien | `scripts/tulieuvankien/crawl.py` (8 req/s, NS-50) | `raw/tulieuvankien/` | `scripts/tulieuvankien/extract.py` (lớp chữ, TCVN3, docx; trang scan chờ OCR), adapter `tulieuvankien/records.py` (NS-56) | `interim/tulieuvankien_text/<sha256>.json` | pipeline chung, `PROFILES["tulieuvankien"]` |
| FinePDFs | tải bằng HF (NS-25) | `raw/finepdfs_edu_vi/`, `raw/finepdfs_vi/` | `scripts/finepdfs/filter.py` (lọc chủ đề cho `finepdfs_vi`, 4 GPU), adapter `finepdfs/records.py` (chia trang theo `page_ends`) | `processed/finepdfs_filter/` | pipeline chung, `PROFILES["finepdfs_*"]`; đã chạy cả kho (NS-70) |
| fineweb2_vi, finewiki_vi | `scripts/fineweb2/download.py`, `scripts/finewiki/download.py` (HF, ghim revision) | `raw/fineweb2_vi/`, `raw/finewiki_vi/` | adapter parquet_rg / `finewiki/records.py` + `fineweb2/clean.py`, `junk.py`; stage `content` | (không cần) | pipeline chung, 256 và 32 phần; giao MinIO (NS-96) |
| bkai_news, tmnam20_news | `scripts/web_news/download.py` (HF) | `raw/bkai_news/`, `raw/tmnam20_news/` | `bkai_news/clean.py`, `tmnam20_news/clean.py` (nối dòng ngắt cứng, bỏ khuôn báo), stage `content` | (không cần) | pipeline chung 128 phần, dedup toàn cục chung (`dedup_global_scale_seq.py`); giao MinIO (NS-100) |
| hplt2_vi | HF `HPLT/HPLT2.0_cleaned` `vie_Latn_1..5` (NS-84) | `raw/hplt2_vi/` | `hplt2/clean.py` (cắt khối "Tin liên quan"), `pii.py`, `doorway.py`, lớp rác web chung, stage `content` | (không cần) | pipeline chung 1.000 phần (NS-106); giao MinIO processed + interim (NS-109) |

Sau khi mỗi nguồn ra bản ghi theo `vi_corpus/common/schema.py`, các stage chung (prepare, language, quality, dedup, finalize; stage `content` tầng 1 từ khoá giữa dedup và finalize, `05b_content.parquet`, NS-55; tầng mô hình chưa có) xử lý giống nhau cho mọi nguồn (`scripts/run_pipeline.py`; thiết kế và sơ đồ ở `docs/design/PIPELINE.md`). Nguồn đã có adapter ingest (registry 19 khoá): SEA (3 bộ), stbook, giáo trình, VJOL, VISTA, `phap_luat` + `phap_luat_legacy`, `anle`, `tulieuvankien`, `finepdfs_edu_vi`, `finepdfs_vi`, `fineweb2_vi`, `finewiki_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi`; đã chạy cả kho qua pipeline chung tất cả các nguồn đó (bản CPU; xem `docs/sources/SOURCES.md` cho số đoạn / token và nơi đã giao). Chưa có adapter: `luanvan_vnu`, HPLT 3.0, `cbba_toaan`, `ccnews_vi`.

## 4. Vai trò từng gói

- **`vi_corpus/common/`**: không biết gì về một nguồn cụ thể. `registry.py` là nơi duy nhất khai báo đường dẫn raw của từng nguồn (`raw/sea_vi/...`, `raw/stbook`, `raw/vjol`, ...) và thông tin owner/license/rights; `state.py` cung cấp cơ chế checkpoint/khoá/log mà mọi bước chạy lâu dùng chung.
- **`vi_corpus/sea/`**: tải phần tiếng Việt của 3 bộ SEA và đọc lại về schema chung. Đường dẫn raw dựng trong `downloader.DatasetPaths` (`raw/sea_vi/<bộ>`), state ở `state/<bộ>`.
- **`vi_corpus/stbook/`**: crawler lấy sách từ stbook.vn (chép từ repo `stbook-crawler`, mặc định ghi vào `raw/stbook`) `ocr_books.py` OCR PDF dạng ảnh bằng Paddle + VietOCR và `ocr_vlm.py` OCR bằng chuỗi VLM (engine chính từ O-20).
- **`vi_corpus/giao_trinh/`**: kiểm kê file theo sha256, trích text theo định dạng, làm sạch theo trang (`clean_pages` khi sinh bản ghi), sinh bản ghi schema chung (chưa phân loại sách/slide, ngôn ngữ, chất lượng). Đầu ra: `interim/giao_trinh_text/<sha256>.json` và `processed/giao_trinh/giao_trinh.parquet`.
- **`vi_corpus/vjol/`** là bộ xử lý bài báo PDF dùng chung (`layout.py`, `records.py`, `cli.py`, `extract.py`, `clean.py` ...); **`vi_corpus/vista/`** chỉ chứa phần riêng của VISTA (bố cục, nối metadata, kiểm bản chép).

## 5. `scripts/run_all.py` nối các phần

`run_all.py` chỉ có một bảng `PARTS` (phần → thư mục raw cần có, script) và chạy từng script bằng tiến trình con, truyền `--data-root`:

| Phần | Script | Điều kiện chạy |
|---|---|---|
| `sea` | `scripts/sea/download_all.py` | luôn chạy (là bước tải, tự tạo `raw/sea_vi`) |
| `stbook` | `scripts/stbook/ocr.py` | có `raw/stbook` |
| `giao_trinh` | `scripts/giao_trinh/extract.py` | có `raw/giao_trinh` |
| `vjol` | `scripts/vjol/extract.py` | có `raw/vjol` (xử lý MỌI PDF với tham số mặc định) |
| `vista` | `scripts/vista/extract.py` | có `raw/vista` |

```bash
uv run python scripts/run_all.py --data-root /duong/dan/data                    # cả 5 phần theo thứ tự trên
uv run python scripts/run_all.py --data-root /duong/dan/data --only sea,giao_trinh
uv run python scripts/run_all.py --data-root /duong/dan/data --status           # chuyển --status cho từng script
```

- Phần nào thiếu thư mục raw thì bị bỏ qua và in một dòng log nói rõ.
- Một phần lỗi không làm dừng các phần sau; cuối cùng in tóm tắt (`sea: ok | stbook: bỏ qua | giao_trinh: lỗi (mã 1)`) và thoát với mã khác 0 nếu có phần lỗi.
- Muốn chạy nền trên Run:ai: `./scripts/run_with_gpu_keepalive.sh scripts/run_all.py --data-root /duong/dan/data`.
- Tham số riêng của từng script (ví dụ `--device cpu` của OCR, `--workers` của SEA) không đi qua `run_all`; cần thì chạy trực tiếp script của phần đó.
- Lưu ý: phần `stbook` của `run_all` vẫn gọi `scripts/stbook/ocr.py` (bộ OCR cũ Paddle + VietOCR), không phải chuỗi VLM đang là engine chính (O-20); chạy `scripts/stbook/ocr_vlm.py` / `run_ocr_vlm.sh` trực tiếp. Pipeline chung (`run_pipeline.py`) không nằm trong `run_all`.
- Thêm nguồn mới: tạo `vi_corpus/<nguồn>/`, `scripts/<nguồn>/`, thêm một dòng vào `PARTS` và một `SourceSpec` vào `registry.py`.
