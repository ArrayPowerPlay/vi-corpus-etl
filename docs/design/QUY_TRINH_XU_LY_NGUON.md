# Quy trình xử lý một nguồn dữ liệu (vòng lặp thử – đọc – sửa, rồi chạy cả kho, rồi đẩy MinIO)

> Tạo 2026-12-12 theo yêu cầu của chủ dự án. Nguồn gốc: mục 2 của `docs/project/DU_KIEN_TOKEN_2026-12-11.html` ("Pipeline và cách làm từng nguồn", "Vòng lặp thử và sửa cho mỗi nguồn", NS-90, NS-92) cộng các vòng lặp đã làm thật cho `phap_luat` (`TASKS.md` E6), `anle` (F1), FinePDFs (I4), `finewiki_vi` (K4), `fineweb2_vi` (FW-08), `stbook` (M4), `bkai_news` (`docs/sources/BKAI_NEWS.md`), và các quy tắc giao hàng NS-70, NS-87, NS-96.
>
> **File này là quy trình chuẩn.** Khi chủ dự án bảo "xử lý nguồn X" (X là nguồn mới hoặc nguồn đang làm dở), đọc file này trước, rồi làm theo từng pha. Số đo, lệnh và tên file ở đây lấy từ repo tại ngày ghi; nếu thấy lệch với code thì tin code và sửa file này.

---

## 0. Ba luật cứng (đọc trước khi làm gì)

1. **Không tự quyết điều chưa rõ hoặc quan trọng: hỏi chủ dự án.** Trong lúc xử lý, phần nào chưa rõ, hoặc quyết định quan trọng, thì dừng đúng chỗ đó, nêu câu hỏi bằng tiếng Việt đơn giản kèm đề xuất của Claude, đợi trả lời. Đề xuất của Claude chỉ là gợi ý, không phải quyết định. Danh sách việc phải hỏi: mục 11. Việc nhỏ có mặc định rõ (đặt tên run, chọn seed, sửa lỗi chính tả trong luật làm sạch) thì tự làm, ghi vào báo cáo cuối vòng. Chỗ nào Claude đã tự chọn theo uỷ quyền thì ghi "*Claude chọn, chờ duyệt*" trong `DECISION_LOG.md` (như NS-73, WK-C8).
2. **Khi mọi thứ đã ổn, hỏi lại chủ dự án một lần cuối, rồi tự động đẩy toàn bộ `raw/` và `processed/` của nguồn đó lên MinIO.** Không đẩy khi chưa hỏi. Sau khi chủ dự án đồng ý thì làm hết các bước đẩy và kiểm, không hỏi lại từng bước (trừ khi gặp bất thường, mục 9.5). Chi tiết: mục 9.
3. **Làm từng nguồn một, không đụng nguồn khác.** Sửa pipeline cho nguồn này không được làm đổi kết quả hoặc vân tay stage của nguồn đã giao (sự cố NS-96, mục 12). Mọi thay đổi chung phải qua trường hồ sơ riêng theo nguồn hoặc khoá vân tay riêng.

Quy ước kèm theo (từ `CLAUDE.md`): code, docstring, log, README viết bằng **tiếng Việt có dấu**; mỗi file có docstring đầu file, mỗi class / hàm có docstring; mọi file `.md` (trừ `CLAUDE.md`) nằm trong `docs/`; commit **không** có dòng co-author của Claude; mọi quyết định của chủ dự án ghi vào `docs/project/DECISION_LOG.md` (ngày, quyết định, lý do, trạng thái); báo cáo cho chủ dự án bằng tiếng Việt, nói đơn giản, nêu số cụ thể.

---

## 1. Bức tranh tổng

Mọi nguồn đi qua **các bước chung giống nhau**, cộng **phần viết riêng** của nguồn (vì mỗi nguồn hỏng một kiểu: PDF scan cần OCR, văn bản luật có nhiều bản của cùng một văn bản, báo có khối "Tin liên quan"...).

```
Tải raw của nguồn ──► Xử lý riêng của nguồn (lấy chữ ra, dọn lỗi đặc thù)
        │
        ▼  CÁC BƯỚC CHUNG (vi_corpus/pipeline/, chạy bằng scripts/run_pipeline.py)
 1. ingest + prepare   chuẩn hoá (NFC, sửa mã chữ), xoá dòng lặp, cắt đoạn theo token Qwen3
 2. language           fastText lid.176 theo đoạn, bỏ tiếng không cần
 3. quality            điểm 0–100, band A / B / C / D, reason code; D bị loại
 4. dedup vòng 1       trong cùng một nguồn: trùng y hệt + gần trùng (MinHash) + bao hàm (L1)
 5. dedup vòng 2       toàn cục giữa mọi nguồn (scripts/dedup_global.py hoặc dedup_global_scale.py), theo SOURCE_PRIORITY
 6. content            lọc cờ bạc / người lớn / quảng cáo / rác (stage 5b), chỉ chấm các nguồn web
        │
        ▼
 finalize → clean.parquet (đoạn sạch) + audit + report.html
        │
        ▼  (sau khi chủ dự án đồng ý)
 Đẩy MinIO: raw/<nguồn>/ và processed/<nguồn>/cpu/
```

Bảng các bước chung (từ báo cáo 2026-12-11):

| Bước | Làm gì | Ví dụ thứ bị sửa hoặc bỏ |
|---|---|---|
| 1. Chuẩn hoá | Sửa lỗi mã chữ, bỏ dòng lặp, cắt văn bản dài thành các đoạn vài trăm từ | Dòng tiêu đề lặp ở đầu mọi trang sách |
| 2. Nhận ngôn ngữ | Máy xác định mỗi đoạn viết bằng tiếng gì | Đoạn tiếng Trung lẫn trong trang web |
| 3. Lọc chất lượng | Bỏ đoạn hỏng hoặc không đủ nội dung | Chữ lỗi phông, mất hết dấu, một câu bị lặp hàng chục lần |
| 4. Bỏ trùng trong nguồn | Bài giống hệt hoặc gần giống chỉ giữ một | Một bài đăng lại ba lần trên cùng một bộ |
| 5. Bỏ trùng toàn cục | So tất cả nguồn với nhau, mỗi bài giữ một bản (theo thứ tự ưu tiên đặt sẵn). Thêm nguồn mới thì chạy lại bước này | Một bài báo vừa có trong BKAI vừa có trong SEA |
| 6. Lọc nội dung | Bỏ nội dung rác hoặc nhạy cảm (mục 8) | Trang quảng cáo cờ bạc |

**Vòng lặp cho mỗi nguồn** (sơ đồ trong báo cáo): *Chọn một nguồn, viết quy trình cho nó → Chạy thử vài nghìn bài → Đọc kiểm bài giữ và bài bỏ → Đã ổn? Chưa → Sửa quy trình theo lỗi tìm được → chạy thử lại. Ổn → Chạy toàn bộ dữ liệu nguồn đó → bỏ trùng với các nguồn đã có → sang nguồn tiếp theo.* Mục tiêu của vòng lặp: "bao giờ data ok thì thôi" (NS-90).

Các pha dưới đây:

| Pha | Việc | Cần hỏi chủ dự án? |
|---|---|---|
| 0 | Chuẩn bị: đọc tài liệu có sẵn, kiểm hiện trạng, đĩa, tải và kiểm raw | Khi thiếu quyền / dữ liệu chưa tải được / chưa rõ nguồn |
| 1 | Viết quy trình cho nguồn (code riêng + hồ sơ + test + tài liệu nguồn) | Ngưỡng, ưu tiên, giữ / bỏ loại nội dung mới |
| 2 | Chạy thử vài nghìn bài | Không |
| 3 | Đọc kiểm bài giữ và bài bỏ | Không (nhưng ghi lại mọi điểm nghi ngờ) |
| 4 | Sửa và lặp tới khi ổn | Khi lỗi cần quyết định giữ / bỏ kiểu dữ liệu |
| 4b | **Subagent soát lỗi** (mục 6.4): khi các vòng đã ổn, gọi một subagent Sonnet 5.5 mức `high` soát code, luật làm sạch, test và quy trình; chưa OK thì sửa rồi lặp lại | Không (kết quả soát đưa vào báo cáo pha 5) |
| 5 | **Báo cáo cuối vòng lặp, xin chạy cả kho** (chỉ sau khi subagent soát OK) | **Có, bắt buộc** |
| 6 | Chạy cả kho + dedup toàn cục + content + finalize | Khi bất thường (đĩa, RAM, verdict của nguồn đã giao đổi) |
| 7 | Kiểm kết quả cả kho, báo cáo | Có, xin xác nhận "ok hết" |
| 8 | **Đẩy raw + processed lên MinIO, ghi tài liệu** | **Hỏi một lần trước khi đẩy**, rồi tự làm |

---

## 2. Pha 0: Chuẩn bị

### 2.1 Đọc những gì có sẵn (không đoán lại)
- `CLAUDE.md` (bảng "Data sources", mục Storage layout), `docs/sources/SOURCES.md` (trạng thái nguồn), `docs/sources/SOURCE_CANDIDATES.md` và `docs/sources/html/CC_C4_KHAO_SAT.html` (khảo sát nguồn web), file riêng của nguồn trong `docs/sources/` nếu có (`ANLE.md`, `GIAO_TRINH.md`, `PHAP_LUAT.md`, `VISTA.md`, `STBOOK_OCR.md`, `BKAI_NEWS.md`...), các dòng NS-xx của nguồn trong `docs/project/DECISION_LOG.md` (tìm bằng tên nguồn), mục của nguồn trong `docs/project/TASKS.md`.
- `docs/design/PIPELINE.md` (luồng, mục 10 về stage `content`) và `docs/design/CONTENT_FILTER.md`.
- Số đo của nguồn trong `docs/project/DU_KIEN_TOKEN_2026-12-11.html` (dòng "Trước xử lý" / "Đóng góp sau xử lý", hạng A–D) để biết kỳ vọng. Nếu số đo thật lệch nhiều so với kỳ vọng thì báo chủ dự án, vì báo cáo cấp trên dùng các số này.
- Nhánh git: nhiều nguồn mới được code ở nhánh riêng (`bkai_news`, `giao_trinh_pipeline-tu`...), có thể ở worktree riêng (`/home/jovyan/dinh/vi-corpus-etl-*`). Kiểm `git branch -a` và `git worktree list` xem đã có code chưa, tránh viết lại. Khi một nguồn khác đang chạy cả kho thì **không sửa code dùng chung** trong cây đang chạy: tiến trình con nạp code mới nhất (làm ở worktree riêng, gộp sau).

### 2.2 Kiểm hiện trạng máy
- `df -h /home/jovyan` (đĩa trống thường chỉ vài trăm GB, ngày 2026-12-12 là 307 GB / 94% đã dùng); RAM (`free -g`); số CPU (`nproc`); tiến trình đang chạy của phiên khác (`ps aux | grep -E "run_pipeline|dedup_global|stream_deliver|rclone"`). Không bắt đầu việc nặng khi một run khác đang được ưu tiên đĩa (NS-87).
- Ước đĩa cho nguồn: raw + `05_dedup` (≈ 1,2–1,5 × raw văn bản) + chỉ mục dedup (`state/dedup_index/`, ≈ 0,3–0,4 × `05_dedup`) + `clean.parquet` (≈ 0,5–1 × `05_dedup`). Trong lúc xử lý tốn chỗ gấp 2,5–3 lần raw. Nguồn lớn (cỡ FineWeb-2, HPLT) phải **giao cuốn chiếu** (mục 7.4) hoặc tải từng phần.
- GPU chỉ dùng khi nguồn cần OCR hoặc bộ lọc chủ đề / LLM judge. Máy CPU không có `nvidia-smi`; **không gọi API ngoài** để gán nhãn (gửi dữ liệu ra ngoài, tốn phí). Nếu bước cần GPU mà máy không có, ghi vào báo cáo là việc chờ GPU, không tự bỏ qua.

### 2.3 Tải raw và kiểm raw
- Raw nằm ở `data/raw/<khoá nguồn>/`, giữ nguyên bản gốc, **không sửa**. Tên thư mục khớp tên trên MinIO (`raw/<khoá nguồn>/`).
- Bộ Hugging Face: ghim `revision` trong `DatasetSpec.revision` (`vi_corpus/sea/datasets.py`), tải bằng script của nguồn (`scripts/<nguồn>/download.py`, mẫu `scripts/fineweb2/download.py`, `scripts/web_news/download.py`) với `--verify-sha256`; **tải đủ rồi mới chạy** pipeline (phần nào nhận row group nào phụ thuộc tập file đang có). Cần `HF_TOKEN` trong `.env` (đã nằm trong `.gitignore`), không ghi token vào repo, docs hay log.
- Kiểm thô bằng script `check_raw.py` của nguồn (chỉ đọc metadata): số dòng khớp số của nhà phát hành, schema đồng nhất, null, id trùng, cỡ row group. Ghi kết quả vào `data/processed/<nguồn>_check/`.
- Crawl (nguồn tự thu thập): theo mẫu `vi_corpus/vbpl/`, `vi_corpus/tulieuvankien/`: UA tự khai, token bucket, backoff, ghi manifest từng lần gọi, ghi atomic, resume `kill -9`-safe. **Mọi quyết định về robots.txt, tốc độ, bản quyền là việc của chủ dự án: hỏi.** (NS-74: bản quyền / pháp lý không phải tiêu chí chọn nguồn, nhưng phải ghi `rights_status` và nêu trong báo cáo.)
- Nếu raw của nguồn đã có trên MinIO mà không còn trên máy (như `sea_vi`, `fineweb2_vi`), tải lại từ `minio:datacrawl/raw/<nguồn>/` rồi mới chạy, hoặc dùng `--keep-stale` khi chỉ cần chạy stage sau (mục 12).

---

## 3. Pha 1: Viết quy trình cho nguồn

Mục tiêu: nguồn có thể chạy `scripts/run_pipeline.py --mix <khoá>=N`. Danh sách việc (đánh dấu cái nào đã có sẵn cho nguồn đang làm thì bỏ qua):

| # | Việc | Ở đâu |
|---|---|---|
| 1 | Đăng ký nguồn: khoá, định dạng (`parquet_rg` = chia theo row group, `jsonl`, thư mục PDF...), `rights_status`, lineage | `vi_corpus/common/registry.py` |
| 2 | Adapter ingest: đọc raw thành bản ghi theo schema chung (`doc_id`, `source_key`, `source_path`, `source_sha256`, `text`, `meta`...). Giữ lineage đủ để truy nguồn (KPI ≥ 95% có `source_key`, `source_path`, `source_sha256`; nếu nguồn không có link gốc thì ghi rõ trong báo cáo) | `vi_corpus/<nguồn>/records.py` hoặc nhánh trong `vi_corpus/pipeline/ingest.py` |
| 3 | Làm sạch riêng của nguồn (khối "Tin liên quan", widget, tiêu đề lặp, số trang, chú thích, mã wiki sót, lỗi font...). Làm lúc tạo bản ghi, không ghi vào raw. Mỗi luật có test + ca vàng | `vi_corpus/<nguồn>/clean.py`, test `tests/test_<nguồn>*.py`, ca vàng `tests/data/<nguồn>_golden.jsonl` |
| 4 | Hồ sơ nguồn `PROFILES["<khoá>"]`: `take_all`, `chunked`, `min_words`, `min_alpha`, `allowed_langs`, `web_checks`, `cross_line_clean`, `nodiac_hard`, `dedup_ident`, `fuzzy_min_words`, `prose_gate`... Chỉ đặt trường riêng cho nguồn; **không sửa hằng số toàn cục** | `vi_corpus/pipeline/config.py` |
| 5 | `SOURCE_PRIORITY` (khi trùng giữa nguồn thì giữ bản của nguồn có số nhỏ hơn): nguồn tự thu thập / có metadata đầy đủ thấp số, web crawl cao số (hiện `fineweb2_vi` 7; `bkai_news` đề xuất 9) | `vi_corpus/pipeline/config.py` |
| 6 | Cho phép chia phần: thêm khoá vào `SHARDABLE` và viết `in_shard` theo đơn vị hợp lý (row group, sha256 PDF, cuốn sách, băm `id`) | `scripts/run_pipeline.py`, adapter |
| 7 | Stage `content`: nguồn web thì tự được chấm; nguồn đã biên soạn (luật, bản án, khoa học, giáo trình, sách, Wikipedia, FinePDFs, SEA-Instruct) thêm vào `exempt_sources` (chỉ che thông tin cá nhân khi cần). Lớp lọc riêng cho một nguồn web (như `fineweb2_junk`) chỉ khi đọc tay thấy cần | `configs/content/keywords.json`, `vi_corpus/pipeline/content.py` |
| 8 | Vân tay stage: thêm khoá riêng của nguồn vào vân tay ingest (như `bkai_clean`, `fineweb2_clean`) và `CLEAN_VERSION` của nguồn. **Không** nâng `INGEST_VERSION` / `NORMALIZER_VERSION` / `LINES_VERSION` chung | `vi_corpus/pipeline/runner.py` |
| 9 | Nếu nguồn có PDF scan / ảnh: OCR bằng chuỗi VLM đã có (`vi_corpus/common/ocr_cascade.py`, `CascadePageOcr`; `docs/sources/STBOOK_OCR.md`), không viết OCR mới. Chạy OCR trên GPU là bước riêng, cần máy có GPU; bản CPU chạy `--no-ocr` trước, trang `needs_ocr` bỏ qua | `scripts/<nguồn>/extract.py` |
| 10 | Tài liệu nguồn `docs/sources/<TÊN>.md`: dữ liệu (số đo), các bước, lỗi đã biết và cách xử lý, số đo trước / sau, những gì chấp nhận và những gì chưa làm, bảng "Nhật ký vòng". Mẫu: `ANLE.md`, `BKAI_NEWS.md` | `docs/sources/` |
| 11 | Test: `uv run --no-sync pytest tests/test_<nguồn>*.py`, rồi cả bộ `uv run --no-sync pytest` (không cần mạng) | `tests/` |

Hỏi chủ dự án khi: ưu tiên `SOURCE_PRIORITY`; ngưỡng chất lượng khác mặc định; giữ hay bỏ một loại nội dung (bảng, sơ khai, danh sách, thông tin cá nhân, bài PR); dùng phần nào của bộ (như "chỉ education + research" hay "cả bộ"); có miễn `content` không.

---

## 4. Pha 2: Chạy thử vài nghìn bài

- Dùng **data root riêng** cho chạy thử để không ghi `state/dedup_index/` thật: `data/scratch/<tên>_review/` (raw và file phụ trợ là symlink về `data/`), hoặc thêm `--no-dedup-index`. Chạy thật vào dedup index chung chỉ khi đã đạt tiêu chí dừng.
- Lệnh mẫu (từ `TASKS.md` M4 / FW-08 / BKAI):
  ```bash
  source /home/jovyan/dinh/env.sh && export HF_HUB_OFFLINE=1
  uv run --no-sync python scripts/run_pipeline.py --data-root data/scratch/<tên>_review \
      --mix <khoá>=1 --take-all --shard <I>/<N lớn> --seed <seed> --embedder none --no-knowledge \
      --run-name <tên>_it<k>
  # hoặc lấy mẫu theo số lượng: --mix <khoá>=5000 --total 5000
  ```
  `--shard I/N` với N lớn (vd 1678) lấy một phần nhỏ rải đều. **Mỗi vòng dùng seed / phần mới** để không chỉ sửa đúng cho một mẫu; khi so trước / sau một luật thì dùng cùng mẫu.
- Mẫu cỡ vài nghìn tới ~10.000 bài / đoạn. Mẫu đủ rộng: cả đầu, giữa, cuối kho; nhiều năm, nhiều thể loại, nhiều tên miền nếu có.
- Chạy đến hết `content` hoặc `dedup` (`--until content`). Vân tay stage chỉ chạy lại stage bị ảnh hưởng khi đổi ngưỡng; `--force-from <stage>` ép chạy lại. `HF_HUB_OFFLINE=1` để không tải mô hình lại; `lid.176.bin` ở `VI_CORPUS_MODEL_DIR` hoặc `~/.cache/vi_corpus`. Mặc định `--lang-model fasttext:lid.176`, không dùng `heuristic` ngoài lúc smoke test.
- Mở `report.html` + `manifest.json` của run: số đoạn mỗi band, `reason_codes` theo nguồn, token giữ / loại, số đoạn bị dedup, RSS đỉnh, thời gian. Ghi các số này (vào nhật ký vòng, mục 6).
- Suy ra thời gian và đĩa cả kho từ mẫu (như BKAI: 2,5 phút / 11.000 bài, RAM 0,45 GB → cả kho ≈ 60 giờ CPU). Nói rõ là suy ra, chưa đo.

---

## 5. Pha 3: Đọc kiểm (Claude tự đọc, chủ dự án không soát giúp)

Trợ lý đọc **trực tiếp** kết quả: bài được giữ còn rác không, bài bị bỏ có bị bỏ oan không. (Chỉ giao agent con đọc khi chủ dự án bảo, như NS-79; mặc định tự làm. Báo cáo ghi rõ ai đọc.)

### 5.1 Cỡ mẫu tối thiểu mỗi vòng (lấy theo các nguồn đã làm)
| Nhóm | Số lượng | Tìm gì |
|---|---|---|
| (a) đoạn band D / bị loại, theo từng reason code | ≥ 40 (stbook: ≥ 15; FinePDFs: 60–100 tổng) | loại oan (nội dung tốt bị loại), loại đúng (rác thật), mã lý do sai |
| (b) band B / C, nhất là `repetitive`, `digit_heavy`, `symbol_heavy`, `lost_*` | ≥ 25–40 | dương tính giả của detector |
| (c) band A ngẫu nhiên | ≥ 25–40 (stbook: ≥ 30) | rác lọt qua: quảng cáo, khối khuôn, đoạn dán thêm, chữ "xào", mã wiki, HTML, JS |
| (d) đoạn có bảng / danh sách / công thức / số liệu | ≥ 20 | bảng giữ đủ ô, bước xoá dòng lặp không xoá nhầm |
| (e) đoạn ở đầu / cuối văn bản | ≥ 20 | khuôn quốc hiệu, "Nơi nhận", chữ ký, "Xem thêm", dòng nguồn |
| (f) cặp bị dedup gộp | ≥ 20 cặp (phap_luat: 360 cặp; mục tiêu ≤ 5% gộp nhầm / 100 cặp) | gộp nhầm bài khuôn chỉ khác tên / số |
| (g) đoạn bị `content` loại | ≥ 25–60 (cả sát ngưỡng) | loại nhầm tin pháp luật / y tế / bóng đá nói về cờ bạc |
| (h) phần bị làm sạch cắt bỏ (diff trước / sau luật) | ≥ 2–6 ví dụ mỗi luật | mất thân bài, cắt nhầm chữ thật |
| (i) nếu nguồn là PDF / ảnh: so với **ảnh trang gốc** | ≥ 50 trang (stbook) | mất thân bài; lỗi OCR hệ thống |

Quét thống kê cả kho (regex, đếm dòng lặp, đếm mẫu rác) để biết mỗi lớp lỗi chiếm bao nhiêu, chạy song song nhiều tiến trình (FineWiki: ~30 giây / lượt cho 1,28 triệu bài, 48 tiến trình). Chỉ sửa lớp lỗi có số đo đủ lớn hoặc có hại rõ; lớp nhỏ (< ~0,05% đoạn) mà luật có nguy cơ xoá nhầm thì ghi vào "còn lại, cố ý không sửa".

### 5.2 Cách ghi
- Ghi chú đọc tay vào `data/processed/<nguồn>_calib/it<k>/notes.md` (hoặc `data/scratch/<nguồn>_review/PROGRESS.md`): với mỗi đoạn ghi **đúng / sai** của quyết định (giữ hay bỏ), loại lỗi, nên xử lý ra sao. Lỗi mới thì đặt mã mới (D13, D14...), như `anle`.
- Phân loại lỗi: (1) lỗi hệ thống có thể sửa bằng luật; (2) lỗi chỉ sửa được khi OCR lại / có GPU; (3) lỗi chấp nhận (nêu số đo); (4) lỗi cần chủ dự án quyết định (giữ hay bỏ kiểu dữ liệu).
- Mỗi lỗi hệ thống tìm thấy phải kết thúc bằng **một trong ba**: sửa có test + ca vàng; loại có mã lý do; chấp nhận có số đo (tiêu chí (vi) của `anle`).
- Luôn nói rõ trong báo cáo: số đoạn đã đọc, cách chọn mẫu, **sai số của mẫu nhỏ**. Không nêu kết luận mạnh từ mẫu vài chục bài (bài học SEA-LION-Pile: 18 bài, một nửa bị dán đoạn lạ, chưa kết luận được).

---

## 6. Pha 4: Sửa, ghi nhật ký, lặp

### 6.1 Một vòng
1. Chạy mẫu (pha 2) → 2. Xem report → 3. Đọc kiểm (pha 3) → 4. **Sửa** (code adapter / clean trước; chỉnh `PROFILES[...]` sau; hằng số toàn cục chỉ đổi khi có bằng chứng và phải hỏi chủ dự án, vì đổi sẽ đổi kết quả mọi nguồn) → 5. Thêm test + ca vàng, **tăng `CLEAN_VERSION`** (sửa luật mà không tăng thì pipeline không chạy lại) → 6. Ghi một dòng vào "Nhật ký vòng" → quay lại 1.

Mẫu bảng nhật ký (đặt trong `docs/sources/<TÊN>.md`):

| Vòng | Thay đổi so vòng trước | Band A / B / C / D (đoạn) | % loại | Đọc tay: tốt bị loại / rác lọt | Kết luận |
|---|---|---|---|---|---|

### 6.2 Quy tắc khi sửa
- Chỉ đổi trường hồ sơ **riêng nguồn**; trường mới của `SourceProfile` phải có mặc định không đổi vân tay nguồn khác (mẫu: `nodiac_hard`, `junk_min_share`, `prose_gate`, `fuzzy_min_words`).
- Sau mỗi thay đổi chạy lại một nguồn nhỏ đã giao với `--keep-stale` **tắt** và xác nhận không stage nào chạy lại (tiêu chí (vii) của `anle`); hoặc dùng `scripts/check_fingerprints.py`. Tính vân tay lệch là dấu hiệu sửa nhầm chỗ chung.
- Không sửa file trong `data/raw/` hay `data/interim/<ocr>/` đang là kết quả OCR đã chạy (OCR làm lại thì ghi ra thư mục mới, giữ bản cũ).
- Ca vàng: đoạn thật lấy từ dữ liệu + kết quả mong đợi, để vòng sau không tái phát.
- Bug sửa lỗi: tái hiện end-to-end trên dữ liệu thật trong data root scratch, thử `kill -9` giữa chừng để kiểm resume (quy ước `CLAUDE.md`).

### 6.3 Tiêu chí dừng (gom từ các nguồn đã làm; đề xuất, **hỏi chủ dự án trước khi đổi**)
Dừng vòng lặp khi **hai vòng liên tiếp, seed / phần khác nhau**, đều đạt cả:
- (i) trong mẫu đọc tay, ≤ 2% đoạn tốt bị loại hoặc hạ band D;
- (ii) ≥ 90% đoạn bị loại đúng là rác / trùng / ngoài tiếng Việt / ngoài phạm vi;
- (iii) ≥ 95% đoạn giữ đọc được; không còn lớp lỗi hệ thống mới (số mẫu rác đã biết về ~0: ví dụ `footnote_cite`, ">>", "Tin liên quan", HTML, `{{`);
- (iv) dedup: trong 100 cặp bị gộp, ≤ 5% gộp nhầm;
- (v) `content`: trong số đoạn bị loại, ≥ 95% đúng là rác (đo ở bước thử 1 triệu đoạn, mục 8);
- (vi) nếu có phần bỏ cắt (chú thích, khung văn bản): 50 trang soát với ảnh gốc, không trang nào mất thân bài;
- (vii) mọi lỗi trong danh sách đã "kết thúc" (sửa có test / loại có mã / chấp nhận có số đo); test đạt; vân tay các nguồn khác không đổi.

### 6.4 Subagent soát lỗi trước khi chạy cả kho (chủ dự án yêu cầu 2026-12-17)
Khi pipeline của nguồn đã sửa qua các vòng và đạt tiêu chí dừng (6.3), **trước khi báo cáo cuối vòng và trước khi chạy cả kho**, Claude gọi **một** subagent (công cụ Agent, `model: "sonnet"` = Sonnet 5.5, mức suy luận `high`) để soát lỗi độc lập. Quy tắc:
- Prompt đưa đủ ngữ cảnh vì subagent bắt đầu từ đầu: nguồn, các file đã thêm / sửa (danh sách đường dẫn), số đo mẫu cuối, luật làm sạch đã học, các lỗi chấp nhận, mục tiêu "không làm đổi kết quả / vân tay nguồn đã giao". Yêu cầu soát: (a) lỗi logic và trường hợp biên trong code mới (ranh giới, Unicode, regex quá rộng cắt nhầm nội dung thật, mất dữ liệu im lặng); (b) test có thực sự kiểm điều cần kiểm; (c) có chỗ nào làm đổi vân tay / kết quả nguồn khác (INGEST_VERSION, khoá vân tay, SOURCE_PRIORITY); (d) shard, resume, ghi file nguyên tử, RAM; (e) tuân thủ quy ước (docstring tiếng Việt, không lộ khoá, không đẩy gì ra ngoài); (f) đọc thêm một mẫu bài giữ / bỏ ở seed chưa dùng và báo lỗi nội dung còn sót. Subagent **chỉ đọc và báo cáo**, không sửa file, không chạy cả kho, không đẩy gì.
- Kết quả soát: Claude kiểm từng phát hiện (đúng / sai / chấp nhận), sửa những cái đúng, thêm test, tăng `CLEAN_VERSION` nếu luật đổi, chạy lại mẫu với seed mới.
- **Chỉ khi soát xong "OK" (không còn phát hiện nghiêm trọng chưa xử lý) mới được sang pha 5 và xin chạy cả kho.** Chưa OK thì sửa rồi gọi soát lại (lặp, mỗi lần một subagent mới, ghi từng lần vào nhật ký vòng). Không bỏ qua bước này để "cho nhanh"; không dùng kết quả soát thay cho việc xin phép chủ dự án ở pha 5.
- Ghi trong báo cáo cuối vòng: số lần soát, các phát hiện, xử lý từng cái.

Giới hạn vòng: nếu **5 vòng** (theo NS-60) mà chưa đạt thì **dừng và báo chủ dự án** nêu số đo, lỗi còn lại, các hướng khác. Không kéo dài vô hạn, không hạ tiêu chí để "cho qua". Nhóm dữ liệu không chắc chắn thì giữ ở mức chấp nhận được rồi hỏi (nguyên tắc của báo cáo: "sót rác ít hại hơn xoá mất bài tốt").

---

## 7. Pha 5–6: Xin chạy cả kho và chạy cả kho

### 7.1 Báo cáo cuối vòng lặp (bắt buộc, trước khi chạy cả kho)
Gửi chủ dự án một báo cáo ngắn bằng tiếng Việt đơn giản gồm:
- nguồn, số bản ghi / đoạn mẫu, các vòng đã làm và đổi gì;
- số đo mẫu cuối: giữ / loại theo band và lý do, token giữ, tỷ lệ dedup, tỷ lệ `content`;
- số mẫu đã đọc tay, kết quả đúng / sai, **lỗi còn sót** và lỗi cố ý không sửa;
- **những điều Claude đã tự chọn** (kèm lý do) và **những điều cần chủ dự án chốt** (mục 11);
- ước tài nguyên cả kho: giờ CPU, RAM đỉnh mỗi phần, đĩa (raw, `05_dedup`, chỉ mục, `clean`), đĩa trống hiện có, có cần giao cuốn chiếu không;
- tác động tới nguồn đã giao (dedup bắc cầu có thể đổi verdict của vài nguồn đã giao);
- đề xuất kế hoạch chạy cả kho.

**Đợi chủ dự án đồng ý rõ ràng** rồi mới chạy cả kho.

### 7.2 Chạy cả kho (CPU, theo phần)
Chia phần độc lập, mỗi phần chạy một tiến trình, kết quả ở `data/processed/pipeline_runs/<khoá>_full_s<i>of<N>/`.

```bash
source /home/jovyan/dinh/env.sh && export HF_HUB_OFFLINE=1
# nguồn cỡ vừa (≤ vài chục GB): đủ cả chuỗi bằng một lệnh
make pipeline-cpu ROOT=data SOURCES=<khoá> SHARDS=<N> JOBS=<J>            # STEP=all: shards → dedup → content → finalize → summary
# chạy từng bước (nguồn lớn hoặc cần dừng giữa chừng)
make pipeline-cpu ROOT=data SOURCES=<khoá> SHARDS=<N> JOBS=<J> STEP=shards     # ingest → dedup vòng 1 (--until dedup)
make pipeline-cpu ROOT=data SOURCES=<khoá> SHARDS=<N> JOBS=<J2> STEP=content   # lọc nội dung (--until content)
make pipeline-cpu ROOT=data SOURCES=<khoá> SHARDS=<N> JOBS=<J2> STEP=finalize  # áp verdict, ghi clean.parquet (--no-knowledge)
make pipeline-progress ROOT=data SOURCES=<khoá> SHARDS=<N>                    # tiến độ + giờ dự kiến (chỉ đọc)
```
- `PIPE_ARGS` phải **giống nhau** giữa các lần chạy; chạy lại đúng lệnh thì dùng lại stage đã xong; phần lỗi ghi ở `data/logs/pipe_failed_<bước>.txt`, nhật ký từng phần ở `data/logs/<khoá>_pipe_s<i>of<N>.log`.
- Cỡ phần: nguồn nhỏ 16–64 phần (stbook 16, phap_luat 64); nguồn lớn 128–256 (SEA 128, FineWeb-2 256). `JOBS` theo RAM: đo `peak_rss_mb` của các phần đầu; nếu > 8 GB thì hạ `JOBS`. Bước content / finalize dùng ít tiến trình hơn bước shards khi RAM đang bị việc khác chiếm.
- Chạy nền bằng `nohup` hoặc `tmux` từ Jupyter Terminal, không từ ô notebook. Cần giữ GPU workload sống khi chạy CPU lâu: `./scripts/run_with_gpu_keepalive.sh ...`.
- `--no-knowledge` là mặc định của `make pipeline-cpu` (quy tắc 2026-12-04): **không sinh `cpt_segments` / knowledge unit** cho bất kỳ nguồn nào; pipeline chỉ chạy tới hết dedup rồi hết `content`.

### 7.3 Dedup vòng 2 toàn cục
- Nguồn nhỏ / vừa: `STEP=dedup` (gọi `scripts/dedup_global.py`, một tiến trình, gộp mọi phần của mọi nguồn trong `state/dedup_index/`).
- Quy mô > ~150 triệu văn bản (có FineWeb-2, HPLT, BKAI...): `scripts/dedup_global_scale.py --data-root data --out data/processed/dedup_global_scale_<nguồn> --workers 16` (thư mục **mới**, giữ verdict cũ để so). Tên run `<khoá>_full_*` khớp mẫu mặc định.
- **Dedup bắc cầu có thể đổi verdict của văn bản đã giao** (SEA, FineWeb-2...). Luôn so verdict cũ / mới:
  `uv run --no-sync python scripts/compare_verdicts.py --old data/processed/dedup_global_scale_<cũ> --new data/processed/dedup_global_scale_<mới> --sources <các nguồn đã giao> --jobs 16 --out data/processed/<nguồn>_check/verdict_diff.json`
  Số thay đổi đáng kể thì **hỏi chủ dự án** có giao lại nguồn cũ không (NS-87 (D)). Với `SOURCE_PRIORITY` đặt thấp thì nguồn mới chỉ góp phần mới, nguồn đã giao thắng khi trùng, thường không phải giao lại.
- **Bản tuần tự cho kho ~228 triệu văn bản (2026-12-12, NS-100)**: `scripts/dedup_global_scale.py` đứng yên trong nhân ở quy mô này (nguyên nhân chưa rõ); dùng `scripts/dedup_global_scale_seq.py --data-root data --out data/processed/dedup_global_scale_<nguồn> --workers 16 --interleave --no-thp` (đã chạy cho `bkai_news` + `tmnam20_news` ~3 giờ, và cho `hplt2_vi` với kho 340 triệu văn bản; `docs/sources/TMNAM20_NEWS.md` mục 10).
- Cần chạy dedup toàn cục lại mỗi khi thêm nguồn mới. Nên chạy shards của các nguồn web mới liên tiếp rồi dedup toàn cục một lần (như gợi ý cho `bkai_news` + `tmnam20_news`).

### 7.4 Finalize và giao cuốn chiếu khi thiếu đĩa
- Đủ đĩa: `STEP=finalize` (`--global-verdict`, ghi `clean.parquet`), rồi giao ở pha 8.
- **Thiếu đĩa** (không giữ nổi cả `05_dedup` lẫn `clean`): giao cuốn chiếu bằng `scripts/hf/stream_deliver.py`, mỗi phần được finalize, xuất, đẩy MinIO, kiểm cỡ file trên đích, rồi xoá `05_dedup` của phần đó:
  ```bash
  source /home/jovyan/dinh/env.sh; source /home/jovyan/dinh/minio.env
  uv run --no-sync python scripts/hf/stream_deliver.py --data-root data --out /var/tmp/export --sources <khoá> --shards <N> \
      --verdict data/processed/dedup_global_scale_<nguồn> --jobs 24 --minio --free-stages --keep-stale [--only 0,1]
  ```
  Thử 2 phần trước (`--only 0,1`, bỏ `--minio --free-stages`, giữ `clean.parquet` để kiểm). Trạng thái ở `data/state/deliver/<khoá>.json`, chạy lại thì làm tiếp. Chạy hết `content` trước (hoặc để finalize tự chạy). `--min-free-gb` mặc định 80.
  **Cách này đẩy `processed/` lên MinIO ngay trong lúc chạy, nên nó thuộc phạm vi "đẩy MinIO": phải được chủ dự án đồng ý trước khi chạy** (NS-96 Cách A do chủ dự án chọn). Raw vẫn đẩy ở pha 8.
- HF: đang hết dung lượng private (NS-70); **không đẩy HF** trừ khi chủ dự án bảo. Khi đẩy HF thì kèm `README_<nguồn>.md` (đặt ở `docs/sources/read_me/`) vẽ pipeline và nêu bước xử lý, ngưỡng, dedup, cái bị bỏ; dùng `--dry-run` trước; repo giữ private.

### 7.5 Khi chạy cả kho
- Theo dõi: `peak_rss_mb`, `df -h`, `pipe_failed_*.txt`, `make pipeline-progress`. Có phần lỗi: đọc log phần đó, sửa nguyên nhân, **chạy lại đúng lệnh cũ** (làm tiếp phần lỗi). Lỗi lạ trên dữ liệu thật (như `ZeroDivisionError` ở `detect_mix` khi gặp `²`) thì sửa + thêm test + chạy lại.
- Đĩa sắp hết: dừng sạch, báo chủ dự án, không xoá file khi chưa xin phép (mục 9.6).
- Chạy tiếp một nguồn đã có kết quả sau khi code chung đổi: dùng `PIPE_ARGS="--keep-stale"` hoặc `--keep-stale` (NS-96).

---

## 8. Stage `content` (lọc nội dung) trong quy trình

Trạng thái 2026-12-17:
- **Đã có code (tầng 1)**: lọc theo mật độ cụm từ cờ bạc / người lớn (`vi_corpus/pipeline/content.py`, `configs/content/keywords.json`), chỉ chấm nguồn web (`fineweb2_vi`, `sea_pile_v2`, `sea_lion_pile_v1`, `bkai_news`, `tmnam20_news`, `hplt2_vi`; nguồn biên soạn miễn). **Đã chạy thật** trong lần chạy cả kho của `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi` (lớp lọc rác web `vi_corpus/fineweb2/junk.py` với `content_spun` v.v. dùng chung; `hplt2_vi` thêm `content_doorway`, `vi_corpus/hplt2/doorway.py`); nguồn đã giao trước đó (SEA, FinePDFs, phap_luat...) chưa qua `content`. Độ phủ thấp (đọc tay: ~13 / 25 đoạn sát ngưỡng đáng loại mà sót).
- **Cách làm đã chốt, chưa code** (NS-91, NS-93, NS-94; `docs/design/CONTENT_FILTER.md`): mô hình lớn (Qwen3-30B) chấm ~150.000 đoạn mẫu → người đọc 300–500 đoạn, phải đúng ≥ 90% → dạy mô hình nhỏ (mmBERT) → chạy thử 1 triệu đoạn → chạy cả kho (1–2,5 ngày 4 GPU). Cần GPU.
- Loại nội dung: cờ bạc, người lớn, **quảng cáo (lọc hết, kể cả bài PR còn thông tin thật; tin chỉ nhắc sản phẩm / doanh nghiệp thì giữ)**, trang không có nội dung (menu, danh sách link), chữ vô nghĩa (bài máy xào), **thù ghét / chửi bới (lọc luôn; tin thuật lại vụ xúc phạm thì giữ)** → xoá; thông tin cá nhân (số điện thoại, email, số căn cước) → che riêng, giữ phần còn lại; **chính trị nhạy cảm: chưa chốt, bản đầu không tự động xoá**.
- **Kiểm bước chạy thử 1 triệu đoạn (NS-94)**: agent đọc 1.000–5.000 đoạn ngẫu nhiên (cả bị xoá lẫn được giữ); **người đọc 100 đoạn bị xoá**; yêu cầu ≥ 95% đoạn bị xoá đúng là rác (ví dụ 97 / 100 đạt, 85 / 100 không đạt thì chỉnh cho bộ lọc chỉ xoá khi rất chắc rồi thử lại; chấp nhận sót một ít rác).

Trong quy trình từng nguồn:
- Nguồn web mới: chạy `content` tầng 1 ở mọi vòng mẫu và đọc tay đoạn bị loại (nhóm (g) mục 5). Báo rõ phần chưa lọc được (bài dán đoạn lạ, bài xào nhẹ, quảng cáo ghép tin), vì đó là lỗi pipeline hiện **chưa có cách xử lý đã thử nghiệm**.
- Nguồn đã biên soạn: thêm vào `exempt_sources`, hỏi chủ dự án nếu nghi ngờ.
- Khi bộ lọc mô hình (tầng 2/3) có rồi, mọi nguồn web đã giao cần chạy hậu lọc; **chưa có thì không đẩy dữ liệu kèm lời hứa "đã lọc nội dung"**: README / báo cáo ghi đúng trạng thái.
- Việc cần chốt vẫn mở (mục 11): chính trị nhạy cảm; có dành 4 GPU 1–2,5 ngày không.

---

## 9. Pha 7–8: Kiểm kết quả, xin xác nhận, đẩy MinIO

### 9.1 Kiểm kết quả cả kho (trước khi hỏi)
- Bảng tổng: `data/processed/<khoá>_full_summary.json` (`summarize_runs.py`): số văn bản vào, đoạn, band A/B/C/D, dedup vòng 1 / vòng 2, token Qwen3 giữ (tổng và tiếng Việt), RAM đỉnh, giây; đếm phần rỗng.
- Đối chiếu kỳ vọng ở `DU_KIEN_TOKEN_2026-12-11.html` và số đo mẫu; lệch lớn thì tìm nguyên nhân.
- Đọc tay thêm vài chục đoạn của kết quả cuối (cả giữ và loại) so với mẫu cuối của vòng lặp; chạy `review_run.py`-kiểu thống kê nếu nguồn có. Số mã lỗi đã biết phải ≈ 0.
- Kiểm `clean.parquet`: schema đủ cột (`doc_id`, `source_key`, `source_path`, `source_sha256`, `meta`...), không phần rỗng bất thường, `doc_id` duy nhất, tỷ lệ lineage ≥ 95% (nếu không, ghi rõ).
- So verdict dedup (mục 7.3).
- Cập nhật số vào tài liệu nguồn.

### 9.2 Hỏi chủ dự án xác nhận "ok hết"
Gửi bản tóm tắt (số token giữ, band, lỗi còn sót, chưa làm gì, quyết định đã tự chọn) và hỏi: "Dữ liệu `<nguồn>` đã ổn chưa? Nếu ổn, tôi sẽ đẩy `raw/` và `processed/` lên MinIO". Đây là hỏi **một lần** và cũng là lúc chủ dự án có thể sửa tiếp. Nếu chủ dự án nói chưa ổn thì quay về pha 4.

### 9.3 Đích đẩy (quy ước NS-96, MinIO)
Bucket `datacrawl`, endpoint `https://storage-ailab.icenter.ai`, rclone remote `minio:` (cấu hình qua `source /home/jovyan/dinh/minio.env`, **không chép khoá vào repo, docs hay log**).

| Local | Đích MinIO | Nội dung |
|---|---|---|
| `data/raw/<khoá>/` | `minio:datacrawl/raw/<khoá>/` | **toàn bộ raw** (tên thư mục giống nhau), giữ cấu trúc con |
| clean parquet (`train-<i>-of-<N>.parquet` xuất từ `clean.parquet` bằng `scripts/hf/export_pipeline.py` hoặc `export_<nguồn>.py`) | `minio:datacrawl/processed/<khoá>/cpu/` | **chỉ parquet đoạn sạch** sau dedup (sau này sau `content`); nguồn có GPU thì `.../gpu/`; nguồn không chia CPU / GPU dùng `processed/<khoá>/` |
- **Không đẩy**: `cpt_segments`, knowledge unit, README, `report.html`, `audit.json`, `manifest.json`, `hf_export/` (MinIO nhận data thuần; `.html` còn bị proxy từ chối). Báo cáo và README của nguồn nằm trong repo (`docs/`) và, khi đẩy HF, ở `README_<nguồn>.md`.
- Không đẩy `data/interim/`, `data/state/`, `data/logs/`, `data/scratch/`, và phần rác của raw: `.cache/huggingface/`, `*.incomplete`, `.run.lock`. (Chủ dự án nói "toàn bộ raw/ và processed/": nếu nguồn có file lạ trong raw hoặc file `interim` OCR cần giữ để tái tạo — như `interim/stbook_ocr/`, `interim/giao_trinh_text/` — thì **liệt kê và hỏi**, vì chúng nằm ngoài `raw/` và `processed/`.)

### 9.4 Trình tự đẩy (sau khi chủ dự án đồng ý)
```bash
source /home/jovyan/dinh/minio.env          # khoá rclone; không in ra, không chép
R=minio:datacrawl
# 1. nhìn đích trước, không ghi đè cái chưa xem
rclone lsf $R/raw/<khoá> --max-depth 1 ; rclone lsf $R/processed/<khoá>/cpu --max-depth 1
# 2. thử khô
rclone copy data/raw/<khoá> $R/raw/<khoá> --dry-run --exclude ".cache/**" --exclude "*.incomplete" --exclude ".run.lock" \
      --transfers 4 --checkers 8 --s3-upload-cutoff 20M --s3-chunk-size 16M
# 3. copy thật (cùng cờ, bỏ --dry-run); processed: export_pipeline.py --minio hoặc rclone copy tương tự
# 4. kiểm: số file và dung lượng từng file khớp local
rclone check data/raw/<khoá> $R/raw/<khoá> --size-only --one-way --exclude ".cache/**" --exclude "*.incomplete" --exclude ".run.lock"
rclone size $R/raw/<khoá>; rclone size $R/processed/<khoá>/cpu
```
- Cờ rclone: `--transfers 4 --checkers 8` (11 luồng song song từng gây lỗi); `--s3-upload-cutoff 20M --s3-chunk-size 16M` (PUT một lần ~200 MB bị 413).
- Liệt kê thư mục rất lớn có thể trả 504 (đã gặp với boto3 `MaxKeys` 1.000); thử `--s3-list-chunk 200`. Server-side copy / `moveto` giữa tiền tố bị 403 ở HeadObject: dùng `scripts/minio/move_prefix.py` (boto3 `copy_object`, `list_objects_v2` `MaxKeys` ≤ 200, `delete_objects` có `Content-MD5`) nếu cần chuyển chỗ; đẩy mới từ máy lên thì không cần.
- Kiểm bằng **kích thước từng file** (như NS-96 "khớp từng byte"); sau đó ghi số file và tổng byte đã đẩy.
- Chưa có file nào được xoá ở local trong pha này.

### 9.5 Bất thường thì dừng và hỏi (không tự xử)
- File đích đã có nhưng **khác kích thước** (như `crawl.log`, `books.json` của stbook): không ghi đè; liệt kê file, kích thước hai bên, bản nào lớn / đầy đủ hơn, hỏi chủ dự án (lần stbook chủ dự án chọn ghi đè bằng bản local lớn hơn, kiểm khớp byte).
- Đích đã có nhiều file lạ không phải của mình trong cùng tiền tố; lỗi 403 / 413 / 504 lặp lại sau retry; local thiếu file so với manifest; `clean.parquet` còn phần rỗng bất thường; `datasets/`, `iknown/`, `test/` trên bucket thuộc việc khác: **không đụng**.

### 9.6 Sau khi đẩy
1. Báo chủ dự án: số file / byte đã đẩy ở `raw/` và `processed/`, kết quả kiểm khớp, đường dẫn đích.
2. Ghi tài liệu (cùng một commit nếu được): `DECISION_LOG.md` (dòng NS mới: các quyết định đã chốt, ngày đẩy, số đo), `docs/project/PROGRESS.md` (số token), `docs/sources/SOURCES.md` (trạng thái nguồn), `docs/sources/<TÊN>.md` (kết quả cả kho, những gì còn chưa làm), `CLAUDE.md` bảng "Data sources" (dòng của nguồn), và đề nghị cập nhật báo cáo token khi số đo thật khác dự kiến.
3. **Không xoá dữ liệu local** (raw hoặc stage) khi chủ dự án chưa bảo; được xoá khi chủ dự án cho phép **và** đã kiểm MinIO khớp từng file (NS-77, NS-96 FW-05). Trước khi xoá nhìn lại danh sách đích; chỉ xoá nhóm file an toàn đã kiểm.
4. Commit lên nhánh `pipeline` (quy ước mục 10).

---

## 10. Git và tài liệu

- Làm trên nhánh `pipeline` (nhánh chính của việc này; `main` là nhánh PR). Bắt đầu phiên bằng `git pull origin pipeline`; nguồn mới code ở nhánh riêng thì gộp vào `pipeline` khi các run đang chạy xong.
- Chỉ commit khi chủ dự án bảo hoặc đã được dặn "commit lên pipeline". Thông điệp commit tiếng Việt, ngắn, theo kiểu `docs: ...`, `bkai_news: ...`, `finepdfs: ...`; **không** có dòng co-author của Claude. Không commit dữ liệu (`data/`, `trial/`, parquet lớn), `.env`, khoá.
- Tài liệu phải theo thực tế: sau khi xong một vòng hoặc một mốc thì cập nhật `docs/sources/<TÊN>.md`, `DECISION_LOG.md`, `PROGRESS.md`, `CLAUDE.md` (bảng nguồn). Sơ đồ chỉ sửa trong `scripts/draw_diagrams.py` rồi chạy lại, không sửa SVG bằng tay.
- Test: `uv run --no-sync pytest` xanh trước khi báo "xong".

---

## 11. Danh sách việc phải hỏi chủ dự án (không tự quyết)

| # | Việc | Khi nào |
|---|---|---|
| 1 | Dùng nguồn nào, phần nào của bộ, revision nào; có thêm nguồn ngoài danh sách không | pha 0 |
| 2 | Crawl: tốc độ, robots, quyền sử dụng; `rights_status` | pha 0–1 |
| 3 | `SOURCE_PRIORITY` của nguồn; đảo thứ tự ưu tiên nguồn đã giao | pha 1 |
| 4 | Ngưỡng chất lượng riêng, `min_words`, giữ hay bỏ: bảng, bài sơ khai, danh sách, bài PR, bản dịch, nội dung thuộc nhóm nhạy cảm | pha 1–4 |
| 5 | Đổi hằng số toàn cục / code chung (ảnh hưởng nguồn khác); nâng `INGEST_VERSION` / `NORMALIZER_VERSION` | bất cứ lúc nào |
| 6 | Che thông tin cá nhân (loại thông tin, nhãn thay thế) | pha 1 |
| 7 | Tiêu chí dừng khác đề xuất; dừng sau 5 vòng chưa đạt | pha 4 |
| 8 | Chạy cả kho (xin phép sau báo cáo cuối vòng); số phần, số tiến trình, giờ chạy; dùng GPU / 4 GPU nhiều ngày | pha 5 |
| 9 | Dedup toàn cục đổi verdict nguồn đã giao: có giao lại không | pha 6 |
| 10 | Chính trị nhạy cảm có lọc không và định nghĩa; chuẩn bộ lọc mô hình | stage `content` |
| 11 | Xoá file local để lấy chỗ (raw, `05_dedup`, run cũ) | khi thiếu đĩa |
| 12 | Đẩy HF (README, config, hết dung lượng); giao cuốn chiếu `stream_deliver.py` | pha 7–8 |
| 13 | **Đẩy MinIO raw + processed** (hỏi một lần, rồi tự làm); file đích khác kích thước; file ngoài `raw/` + `processed/` cần giữ | pha 8 |
| 14 | Mọi điều khác chưa rõ, hoặc số đo mâu thuẫn với tài liệu / báo cáo cấp trên | bất cứ lúc nào |

Cách hỏi: nêu **(1)** câu hỏi một dòng, **(2)** số đo hoặc ví dụ làm căn cứ, **(3)** vài phương án và đề xuất của Claude kèm hệ quả (đĩa, giờ, độ sót rác), **(4)** việc gì dừng chờ câu trả lời. Dùng `AskUserQuestion` khi là lựa chọn rời rạc; nếu cần đọc ví dụ thì viết ví dụ trong câu hỏi.

---

## 12. Bài học và bẫy đã gặp (đọc kỹ)

- **Vân tay stage** (`runner.py`): mỗi stage có vân tay theo tham số + đầu vào; đổi tham số chung thì stage và stage sau **tự chạy lại và xoá** kết quả cũ. Sự cố NS-96: merge nâng `NORMALIZER_VERSION` 4→5 làm bước `content` của ba nguồn tự chạy lại dedup và xoá `05_dedup` + chỉ mục của 32 phần `fineweb2_vi` (tính lại ~7,5 giờ). Quy tắc: nguồn riêng thì khoá vân tay riêng; chạy tiếp nguồn đã có kết quả dùng `--keep-stale`; trước khi merge nhánh vào `pipeline`, kiểm vân tay các nguồn đã giao không đổi (`scripts/check_fingerprints.py`).
- **Raw đã xoá khỏi máy** (SEA, `fineweb2_vi`): không chạy `run_pipeline.py` / `make pipeline-cpu` từ đầu cho nguồn đó khi chưa tải lại raw. Hậu lọc nguồn đã giao làm trên parquet đã đẩy MinIO (FW-09).
- **Không tải cả parquet / jsonl vào RAM**: dùng metadata pyarrow / `iter_batches`. Mỗi tiến trình một luồng (`OMP_NUM_THREADS=1`...).
- **Mọi lần loại đều có reason code**; không sửa nội dung ngoài chuẩn hoá Unicode / định dạng (không paraphrase, dịch, sửa số liệu / tên / DOI).
- **Không chia train / val / test ở tầng corpus** (chia ở tầng knowledge unit theo `dedup_family_id`, để sau; NS-78).
- **Quy ước mẫu**: `finewiki_vi` NS-80: giữ bài sơ khai và bảng, gắn nhãn `meta.stub`, `meta.table_ratio` thay vì loại; dedup mờ bài ngắn dễ gộp nhầm bài khuôn → `fuzzy_min_words`.
- **MinIO**: xem 9.4. Không đụng `datasets/`, `iknown/`, `test/`. Mọi push: liệt kê đích trước, `--dry-run`, không ghi đè cái chưa xem.
- **Hugging Face**: kho private hết dung lượng (NS-70, `sea_lion_pile_v1` mới 64/128 file); chỉ đẩy dữ liệu CPU, không đẩy raw; luôn kèm `README_<nguồn>.md`.
- **Ray / Curator**: `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0`; không trộn `uv run` và `uv run --group ocr` song song (uninstall nhóm ocr khi tiến trình khác đang dùng); dùng `uv run --no-sync`.
- **OCR**: chuỗi VLM `qwen3vl_8b_mt4k` → `rp110` → baseline Paddle + VietOCR → bỏ trang; `EngineUnavailable` / `ServerDown` dừng cả run (không bỏ trang âm thầm); đọc `docs/sources/STBOOK_OCR.md` trước khi OCR; không ghi đè OCR cũ.
- **Mẫu nhỏ không đủ kết luận**: nêu sai số; trước khi báo "ổn" phải có hai vòng sạch liên tiếp.
- **Thứ đã từng nhầm khi lọc**: bản án tội đánh bạc, tin triệt phá cờ bạc, bài y học sinh sản, luật xổ số bị coi là cờ bạc / người lớn → nguồn biên soạn miễn `content`, nguồn web đọc tay đoạn sát ngưỡng.
- **Số liệu báo cáo cấp trên** (`DU_KIEN_TOKEN_2026-12-11.html`): "đo thật / ước từ mẫu / phỏng đoán" phải ghi đúng mức chắc chắn; khi có số đo thật cho một nguồn đang là "ước", báo chủ dự án để cập nhật báo cáo.

---

## 13. Ví dụ đã làm (xem cách làm cụ thể)

| Nguồn | Vòng lặp / chiến lược | Số vòng, tiêu chí dừng |
|---|---|---|
| `phap_luat` + `phap_luat_legacy` | `TASKS.md` E6 (giao thức 5 bước, nhật ký vòng), `docs/sources/PHAP_LUAT.md` | 4 vòng, 4 tiêu chí (i)–(iv), dedup theo định danh (NS-45) |
| `anle` | `TASKS.md` F1 (đọc tay 8 nhóm a–h, lỗi D1…Dn, ca vàng), `docs/sources/ANLE.md` | 6 vòng, 7 tiêu chí, hai vòng sạch liên tiếp |
| FinePDFs | `TASKS.md` I4 (vòng A pipeline chung, vòng B bộ lọc chủ đề GPU) | A đạt sau 2 lần; B dừng sau 5 vòng, báo lại (NS-60, NS-63) |
| `finewiki_vi` | `TASKS.md` K4 (agent con đọc tay, quét regex cả kho, diff trước / sau) | 5 vòng, 7 lần chạy; `prose_gate` |
| `fineweb2_vi` | `TASKS.md` L, FW-08 (4 vòng, 5 mẫu, lớp lọc rác web), NS-87, NS-96 (giao cuốn chiếu) | đọc tay ~900 đơn vị |
| `stbook` | `TASKS.md` M4 (so với ảnh trang, 50 trang), `docs/sources/STBOOK_OCR.md` | hai vòng liên tiếp seed khác nhau không lỗi mới |
| `bkai_news` | `docs/sources/BKAI_NEWS.md`: chiến lược, 4 vòng làm sạch, kế hoạch 7 bước cả kho | chạy cả kho xong 2026-12-13 (10,73 triệu đoạn / 7,45 tỷ token), giao MinIO raw + processed |
| `tmnam20_news` | `docs/sources/TMNAM20_NEWS.md`: 8 báo, nhật ký 4 vòng, đối chiếu tiêu chí dừng; NS-99..NS-102 | chạy cả kho xong 2026-12-13 (864.853 đoạn / 0,67 tỷ), đo lại gộp nhầm fuzzy 280 cặp (NS-102) |
| `hplt2_vi` | `docs/sources/HPLT2.md`: 7 vòng mẫu, lớp lọc rác web dùng lại của `fineweb2_vi`, cắt khối "Tin liên quan", che thông tin cá nhân, `content_doorway`; NS-103..NS-109 | chạy cả kho xong 2026-12-16 (1.000 phần, 57,55 triệu đoạn / 50,23 tỷ token), giao MinIO raw + processed + interim |

Các nguồn còn lại cần làm theo quy trình này (theo `DU_KIEN_TOKEN_2026-12-11.html`, NS-88, NS-89): HPLT 3.0 (đang chạy ở phiên khác, chưa giao), binhvq, Viettel curated, FineWeb2-HQ, `cbba_toaan` + `ccnews_vi` (mới có script tải `scripts/cbba/`, `scripts/ccnews/`, chưa thấy đăng ký trong `registry.py`), giáo trình đợt 2, stbook (OCR lại, STBOOK_OCR.md), cùng OCR GPU cho VJOL / VISTA / tulieuvankien / anle.

---

## 14. Checklist một lần xử lý nguồn (rút gọn)

```
[ ] 0  Pull pipeline; đọc SOURCES.md, DECISION_LOG (NS của nguồn), TASKS, tài liệu nguồn; kiểm đĩa / RAM / tiến trình khác
[ ] 0  Raw đủ, ghim revision, kiểm thô (check_raw), không sửa raw
[ ] 1  registry + adapter + clean + PROFILES + SOURCE_PRIORITY + SHARDABLE + exempt_sources + khoá vân tay riêng + test + docs/sources/<TÊN>.md
[ ] 2  Chạy mẫu (data root scratch, seed mới mỗi vòng), xem report.html / manifest.json
[ ] 3  Đọc kiểm nhóm a–i, ghi notes.md, phân loại lỗi
[ ] 4  Sửa + test + ca vàng + tăng CLEAN_VERSION + nhật ký vòng; lặp tới hai vòng sạch (tối đa 5 vòng rồi báo)
[ ] 4b Gọi 1 subagent Sonnet 5.5 high soát lỗi (mục 6.4); sửa; lặp tới khi soát OK
[ ] 5  Báo cáo cuối vòng (kèm kết quả soát) → HỎI chủ dự án xin chạy cả kho
[ ] 6  make pipeline-cpu (shards → dedup toàn cục → content → finalize), so verdict, theo dõi RAM / đĩa; bất thường thì hỏi
[ ] 7  Kiểm kết quả cả kho, cập nhật tài liệu → HỎI "ok hết chưa? đẩy MinIO được chưa?"
[ ] 8  Được đồng ý → rclone raw + processed (lsf → dry-run → copy → check --size-only), báo số file / byte
[ ] 8  Ghi DECISION_LOG, PROGRESS, SOURCES, CLAUDE.md; commit lên pipeline; xoá local chỉ khi chủ dự án bảo
```
