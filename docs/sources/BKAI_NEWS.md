# BKAINewsCorpus (`bkai_news`): chiến lược chạy pipeline

> Trạng thái 2026-12-11: chủ dự án duyệt chiến lược và hai đề xuất (ưu tiên 9, `min_words=60`; NS-97). **Code xong, đã soát tay và sửa luật làm sạch qua 4 vòng (mục 7, `CLEAN_VERSION` 4).**
> **Cập nhật 2026-12-13**: đã chạy cả kho và giao MinIO (raw + `processed/bkai_news/cpu/`): **10.733.366 đoạn / 7,45 tỷ token Qwen3** (mục 8, NS-100); không đẩy HF (NS-70); file local đã dọn (NS-101). Các mục 4-6 viết trước khi chạy, là ước tính.
> Số đo toàn bộ lấy từ [`html/CC_C4_KHAO_SAT.html`](html/CC_C4_KHAO_SAT.html); ước tính tài nguyên suy từ một phần (`s40of256`) của `fineweb2_vi`.

## 1. Dữ liệu

- HF `bkai-foundation-models/BKAINewsCorpus`, revision `783321886d11abffe99316606f21d68cbfd973be`, tải 2026-12-08 (NS-84) bằng `scripts/web_news/download.py` về `data/raw/bkai_news/`: 31/31 file, 28,7 GB, sha256 file LFS đã kiểm.
- 29 file parquet, 16.762.024 bài, 16.786 row group (~1.000 dòng mỗi nhóm). Cột: `id`, `link`, `publish.$date`, `text`.
- 41,5 tỷ ký tự, ~12,4 tỷ token Qwen3 (ước tính). 99,97% tiếng Việt, đã NFC, trùng nguyên văn trong bộ chỉ 72 bài.
- Lỗi đã thấy: 11% bài dưới 300 ký tự; widget "Sự kiện… Cập nhật NaN-NaN-NaN" (49 bài trên cả kho); khối "Tin liên quan" và dòng khuôn của trang (~1,2% bài); tiêu đề lặp ở dòng đầu.
- `link` gần như toàn đường dẫn tương đối (`...r46591870.epi`), không biết bài của báo nào.
- Trùng: chỉ ~30–36% câu chưa có trong SEA + FineWeb-2 (ước tính trên mẫu).

## 2. Đi qua pipeline chung

Dùng đường của nguồn web (`fineweb2_vi`): `ingest -> prepare -> language -> quality -> dedup (vòng 1) -> dedup vòng 2 toàn cục -> content -> finalize --no-knowledge`. Không OCR, không GPU, không cpt_segments.

| Chỗ | Đề xuất | Lý do |
|---|---|---|
| `registry.py` | `bkai_news`, fmt `parquet_rg`, `rights_status=unknown` | chia phần theo row group có sẵn |
| ingest | adapter nhỏ `vi_corpus/bkai_news/clean.py`: bỏ widget NaN, khối "Tin liên quan", biểu mẫu bình luận, dòng khuôn; `meta` = `id`, `link`, `date` (giữ nguyên, không tự ghép tên miền) | `iter_row_group_source` hiện chỉ giữ `url`, `date`, `dump` |
| vân tay | khoá riêng `bkai_clean` trong vân tay ingest; **không** nâng `INGEST_VERSION` / `NORMALIZER_VERSION` / `LINES_VERSION` | tránh các nguồn đã chạy bị tính lại (sự cố NS-96) |
| hồ sơ | `web_checks=True`, `cross_line_clean=False`, `take_all=True`, `min_words=60`, `nodiac_hard=0.05` | `min_words=60` xấp xỉ ngưỡng 300 ký tự, mất tối đa ~0,16 tỷ token |
| content | chạy (nguồn không nằm trong `exempt_sources` nên tự được chấm); không thêm lớp rác web của `fineweb2_vi` | ước loại ~0,1% bài; chữ "xào" gần như không có |
| `SOURCE_PRIORITY` | **9**, chừa 8 cho CC-NEWS, tmnam20 = 10 (thấp hơn `fineweb2_vi` = 7) | các nguồn đã giao thắng khi trùng, không phải giao lại; BKAI chỉ góp phần mới |
| `run_pipeline.py` | thêm `bkai_news` vào `SHARDABLE` | |

Đánh đổi của ưu tiên 9: bản BKAI sạch hơn bản web crawl nhưng vẫn bị bỏ khi trùng. Dedup bắc cầu vẫn có thể đổi một ít văn bản đã giao, nên phải so verdict.

## 3. Thứ tự chạy

1. Viết adapter + test (làm ở worktree riêng khi `fineweb2_vi` còn đang chạy, vì tiến trình con của nó nạp code mới nhất).
2. Chạy mẫu 10.000 bài (`--mix bkai_news=10000 --total 10000`), đọc tay đoạn bị loại và đoạn giữ, chỉnh luật.
3. Chờ `fineweb2_vi` giao xong (NS-87: được ưu tiên đĩa).
4. `make pipeline-cpu ROOT=data SOURCES=bkai_news SHARDS=128 JOBS=64 STEP=shards`, theo dõi `peak_rss_mb` và `df -h`.
5. Dedup vòng 2: `dedup_global_scale.py --out data/processed/dedup_global_scale_bkai`, rồi `compare_verdicts.py` với `dedup_global_scale_fw`.
6. Finalize + đẩy cuốn chiếu: `stream_deliver.py --sources bkai_news --shards 128 --verdict data/processed/dedup_global_scale_bkai --minio --free-stages --keep-stale`.
7. MinIO: `processed/bkai_news/cpu/` và `raw/bkai_news/` (NS-96). HF đang hết dung lượng (NS-70).

Nên chạy shards của `tmnam20_news` trước bước 5 để chỉ phải dedup toàn cục một lần.

## 4. Ước tính tài nguyên (chưa đo trên BKAI)

- `05_dedup` ~27 GB, chỉ mục dedup ~10 GB, đỉnh đĩa khoảng 70 GB. Đĩa trống 129 GB ngày 2026-12-11, đang dùng chung với `fineweb2_vi`.
- Bước shards: khoảng 4 giờ với `JOBS=64` (sai số lớn).
- Dedup vòng 2 chạy trên ~237 triệu văn bản (220 triệu cũ + 16,8 triệu).
- Token mới còn lại sau dedup: ước ~2–4 tỷ theo đo trùng câu. Dedup của pipeline làm ở mức văn bản / đoạn nên số token giữ được có thể cao hơn.

## 5. Kết quả chạy mẫu (2026-12-11)

Lệnh: `run_pipeline.py --data-root /var/tmp/bkai_trial --mix bkai_news=1 --take-all --shard 0/1678 --embedder none --no-knowledge --until content` (11 row group rải đều).

- 11.000 bài -> 11.461 đoạn; sau quality + dedup vòng 1 giữ 10.053 đoạn, 7,69 / 7,79 triệu token (98,7%).
- Loại: `too_short` 1.394 đoạn (12% số đoạn, chỉ 1,1% token; đọc 6: chỉ tiêu đề + sapô), 13 đoạn lỗi chất lượng khác, 1 trùng.
- Đọc tay 8 đoạn bị loại khác `too_short`: có báo nhầm (bài luật đất đai, tín dụng bị `repeated_ngrams`; danh sách người ủng hộ bị `lost_diacritics`). Số rất nhỏ nên không nới ngưỡng.
- Stage content loại 6 đoạn: 2 bài soi kèo (đúng), 4 tin thời sự / pháp luật về đánh bạc (**nhầm**). Chiếm ~0,05% đoạn.
- Thời gian ~2,5 phút một tiến trình, RAM đỉnh 0,45 GB; `05_dedup` 19 MB. Suy ra cả kho: ~60 giờ CPU (khoảng 1–2 giờ với 64 tiến trình), `05_dedup` ~29 GB, ~11,7 tỷ token sau dedup vòng 1 (chưa trừ trùng với nguồn khác).

## 6. Còn lại

Số ở mục 5 đo với bản làm sạch đầu tiên; số mới ở mục 7.


Code ở nhánh `bkai_news` (commit `fecb3bd`), đã gộp vào `pipeline` cùng `tmnam20_news` ngày 2026-12-12 theo lệnh của chủ dự án (NS-99; kiểm vân tay `phap_luat`, `phap_luat_legacy`, `finepdfs_edu_vi` giống hệt trước / sau khi gộp). Còn các bước 3–7 của mục 3 (chạy cả kho, cần chủ dự án đồng ý). `tmnam20_news` dùng lại `clean_news` của file này: đổi luật ở `vi_corpus/bkai_news/clean.py` thì vân tay ingest của **cả hai** nguồn đổi (khoá `tmnam20_clean` chứa `CLEAN_VERSION` của bkai_news).

## 7. Soát tay và sửa luật làm sạch (2026-12-11)

Cách làm: chạy mẫu, đọc tay đoạn giữ / loại, thống kê dòng lặp trên 87.000 bài, đọc các dòng bị luật xoá, sửa, chạy lại trên phần khác của kho.

| Vòng | Lỗi tìm thấy | Sửa |
|---|---|---|
| 1 | sapô / tiêu đề lặp trong thân bài (~3,3% bài); dòng ">> ...", "Xem thêm: ...", "Mời độc giả xem video ..."; JavaScript, thẻ HTML, "Từ khóa:" cuối bài; sửa rule không nâng `CLEAN_VERSION` nên pipeline không chạy lại | bản 2 |
| 2 | "Nguồn: http://...", khối "Xem thêm chủ đề ..."; câu thơ trích bị coi là tiêu đề lặp | bản 3 |
| 3 | dòng giờ tường thuật, khối mời gửi tin + địa chỉ toà soạn, form đăng nhập, "Flash Player", "Nhấp chuột để xem kích thước chuẩn" | bản 3 |
| 4 | mã `{{currentAudio}}`, câu mời theo dõi SAOstar | bản 4 |

Trên 87.000 bài, bản 3 đổi 7,4% số bài và bỏ 0,47% ký tự (bản 4 chỉ thêm hai mẫu dòng nhỏ).

Chạy kiểm bản 4 trên phần `911/1678` (10.000 bài): 10.286 đoạn, giữ 8.726 sau quality + dedup vòng 1, 6,34 / 6,46 triệu token (98,2%); stage content loại thêm 10 đoạn. Các mẫu rác đã sửa (">>", "Xem thêm:", "Tin liên quan", "Mời độc giả xem video", thẻ HTML, JavaScript, NaN, `{{`): 0 đoạn.

Còn lại, cố ý không sửa: chú thích ảnh, "Clip: ..." (thường là tiêu đề), tên tác giả, thông tin tài khoản trong bài kêu gọi từ thiện; vài khối tiêu đề video không có dòng dẫn; stage content loại nhầm tin pháp luật về đánh bạc (~0,05% đoạn, luật chung của mọi nguồn web).

## 8. Kết quả chạy cả kho (2026-12-11 → 2026-12-13, đo thật)

- 128 phần chạy tới hết dedup vòng 1 ngày 2026-12-11 / 12 (phiên khác, mã ở nhánh `bkai_news`). Dedup toàn cục chung với `tmnam20_news` xong 2026-12-12 19:02 (`dedup_global_scale_seq.py`, xem `TMNAM20_NEWS.md` mục 10; các lần `dedup_global_scale.py` trước đó đứng yên trong nhân). Verdict: `data/processed/dedup_global_scale_news_seq/`. **Bị loại ở dedup toàn cục: 4.681.175 / 16.762.024 văn bản (28%).**
- Finalize: 96 phần (0–47, 80–127) bởi `make pipeline-cpu STEP=finalize KEEP_STAGES=1` (2026-12-13 05:35); 32 phần (48–79) bởi `stream_deliver.py` của phiên khác chạy cùng lúc (cùng verdict, `--drop-intermediate`, đã xoá `05_dedup` / `clean` của 32 phần đó sau khi đẩy). Hai tiến trình tranh khoá của từng phần nên `make` báo 32 phần lỗi; **không mất dữ liệu**: MinIO có đủ 128 file.
- **Kết quả: 10.733.366 đoạn, 7,451 tỷ token Qwen3**, 9,87 GB parquet. (Dự kiến trước: ~11,7 tỷ token sau dedup vòng 1, phần mới ~2–4 tỷ theo đo trùng câu; đo thật sau dedup toàn cục 7,45 tỷ, vì dedup ở mức văn bản giữ lại nhiều hơn dedup ở mức câu.)
- **MinIO**: `raw/bkai_news/` 31 file / 28.652.194.822 byte, khớp từng file; `processed/bkai_news/cpu/train-00000…00127-of-00128.parquet` 128 file / 9.872.142.757 byte. Không đẩy HF (NS-70).
- Verdict của nguồn đã giao đổi ≤ 0,13% và không do `bkai_news` (xem `TMNAM20_NEWS.md` mục 7): không cần giao lại.
- Chưa xoá gì ở local ngoài 32 phần phiên khác đã xoá stage (chỉ tính lại được bằng chạy lại phần đó từ raw).
- Một lần chạy tay phần 48 của tôi (2026-12-13 05:41) đã tính lại phần đó từ đầu và xoá `state/dedup_index/bkai_news/bkai_news_full_s48of128.parquet`; đã khôi phục bằng `run_pipeline.py --shard 48/128 --until dedup` (06:42, cùng số liệu: giữ 123.486, loại chất lượng 12.860, trùng 1). Bài học: khi một phần báo "đang có tiến trình khác", **không chạy tay phần đó**; kiểm `ps` và `data/logs/*deliver*.out` trước.
