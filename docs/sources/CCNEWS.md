# ccnews_vi: tin tức báo Việt từ Common Crawl News (HF `stanford-oval/ccnews`)

Trạng thái 2026-12-17: **đã tải raw, đã làm 7 vòng mẫu, đang chờ subagent soát lỗi (QUY_TRINH mục 6.4) rồi báo cáo xin chạy cả kho.** Chưa chạy cả kho, chưa đẩy MinIO, chưa commit.

## 1. Dữ liệu
- Repo HF `stanford-oval/ccnews`, revision ghim `d733e654c9a506df519e1a166a86c118c7657ce4`: 479 file parquet (~967 GB), 474.985.436 dòng, nhiều ngôn ngữ, không ghi giấy phép (bản quyền bài báo thuộc toà soạn).
- Cột: requested_url, plain_text, published_date, title, tags, categories, author, sitename, image_url, language, language_score, responded_url, publisher, warc_path, crawl_date. `plain_text` **không có tiêu đề** (tiêu đề là cột riêng); chỉ ~8% bài có xuống dòng.
- Dòng tiếng Việt (`language == "vi"`): **4.464.638** (0,94%), 344 toà soạn (40 toà đầu = 89%: vnexpress.net 385.935, plo.vn 378.897, afamily.vn 236.402, dantri, thanhnien...), 2017 → 2024-06. Văn bản đã NFC.
- Raw ở `data/raw/ccnews_vi/` = **bản lọc** (chỉ dòng `vi`, đủ 15 cột, zstd) của từng file gốc, 6,4 GB; file gốc 967 GB bị xoá sau khi tải và kiểm sha256 LFS + kích thước (`_manifest.jsonl` giữ sha256 gốc, số dòng, số dòng vi). Raw **không** giống từng byte với HF (lọc theo ngôn ngữ ngay lúc tải để khỏi giữ 967 GB): *Claude chọn, chờ duyệt*.
- Tải: `scripts/ccnews/download.py` (6 luồng, ~37 phút, 0 lỗi). Kiểm: `scripts/ccnews/check_raw.py` (479/479 file, 4.464.638 dòng khớp manifest, không URL trùng, không ô rỗng ở cột chính).

## 2. Quy trình (code)
- `vi_corpus/ccnews/clean.py` (`CLEAN_VERSION` 13): cắt đuôi theo toà soạn (chân trang bản quyền, nút chia sẻ, "Tin liên quan" ở đuôi, quảng cáo cuối bài...), bỏ khối chữ lặp liền và câu lặp, gắn tiêu đề lên đầu bài (bỏ hậu tố tên báo), trang tổng hợp tiêu đề ("Tin nhanh VnExpress"...) chỉ giữ tiêu đề để quality loại `too_short`.
- `vi_corpus/ccnews/templates.py` + `configs/ccnews/templates.json`: mẫu đầu / đuôi theo toà soạn **học từ chính dữ liệu** (`scripts/ccnews/learn_templates.py`, ~10 phút; 65 toà soạn, 353 mẫu, đã đọc duyệt; mẫu < 6 từ cần xuất hiện ≥ 300 lần; danh sách cấm cho mẫu giống nội dung thật).
- Hồ sơ: `PROFILES["ccnews_vi"]` (take_all, min_words 60, fuzzy_min_words 320, web_checks, `cross_line_clean=False`), `SOURCE_PRIORITY` **8** (giữa fineweb2_vi 7 và bkai_news 9; **thắng** bkai_news, tmnam20_news, hplt2_vi khi trùng nên dedup toàn cục có cả các nguồn đó sẽ đổi verdict đã giao của chúng; thua fineweb2_vi và SEA nên không đổi chúng; **chờ chủ dự án chốt**, theo NS-88 "chừa 8 cho CC-NEWS"), `SHARDABLE` (parquet_rg), khoá vân tay ingest `ccnews_clean` chỉ khi mix có ccnews_vi. Không đổi INGEST_VERSION / NORMALIZER_VERSION / LINES_VERSION. Stage `content` tự chấm (nguồn không nằm trong exempt).
- Test: `tests/test_ccnews.py` (16 test).

## 3. Nhật ký vòng (mẫu 7.200 bài / vòng, 60 file × 120 bài chia đều theo năm, seed khác nhau)
| Vòng | Seed | Kết quả chính | Sửa sau vòng |
|---|---|---|---|
| 1 | 11 | A 7172 / B 119 / D 92; content loại 8 | học mẫu đầu/đuôi theo báo, tiêu đề |
| 2 | 12 | A 7243 / B 89 / D 48; menu afamily gây `garbled_font` | bỏ menu, bỏ câu lặp |
| 3 | 13 | A 7246 / B 51 / D 76 | nút chia sẻ biến thể, "Tủ sách" znews, hậu tố www |
| 4 | 14 | A 7285 / B 51 / D 62 | soha ngày giờ + tiêu đề lặp, bản quyền giadinh, nld "Viết bình luận", ghi chú tít danviet |
| 5 | 15 | A 7230 / B 58 / D 73 | khối lặp liền (bài chép hai lần), mốc thời gian baothanhhoa, khuôn `{name} - {time}` |
| 6 | 16 | A 7200 / B 34 / D 156 (94 là trang "Tin nhanh VnExpress") | trang tổng hợp chỉ giữ tiêu đề, cắt dòng dẫn bài khác của vov |
| 7 | 17 | A 7167 / B 32 / D 158; 1 trùng mờ; content loại 1 | không (chỉ lỗi nhỏ đã chấp nhận) |

Đọc tay (Claude tự đọc, sai số mẫu lớn): mỗi vòng 22–30 bài band A (đầu + cuối), 12–16 bài B/C, các nhóm bị loại, biên bài của các báo lớn; vòng 6–7: band A sạch ~90% (lỗi còn là đuôi dẫn bài khác).

## 3b. Soát lỗi bằng subagent Sonnet 5.5 mức high (QUY_TRINH mục 6.4)

- **Lần 1**: không có lỗi chặn; 3 việc phải sửa (đuôi vov, đầu/đuôi soha, mẫu không `--take-all` bỏ qua làm sạch) và 4 việc nhỏ. Đã sửa hết (CLEAN 12).
- **Lần 2** (mẫu mới seed 202, đọc tay 40 bài giữ + 15 bài loại): kết luận "OK để chạy cả kho"; test qua, vân tay 11 mix nguồn đã giao không đổi so với HEAD (198 băm), chia `--shard` rời nhau và đủ. Phát hiện mức vừa đã sửa (CLEAN 13): đuôi kenh14 "<chuyên mục> · <sapô bài khác>" (60% bài kenh14 trên mẫu), trang thẻ dantri ("Tổng hợp tin tức, video hình ảnh về…", chỉ giữ tiêu đề rồi loại `too_short`), khối "Tags … Bạn đọc phản hồi" của thanhnien, ghi chú phunuvagiadinh biến thể, hotline soha không có "Tags", ngưỡng khoảng trắng dài hạ từ 50 xuống 15 (tránh regex chậm). Đo lại trên mẫu seed 203: kenh14 còn đuôi " · " ở 2/108 bài, thanhnien còn khối bình luận 0, trang thẻ dantri 0.
- Chưa sửa, chấp nhận: homify.vn (2.697 bài hồ sơ doanh nghiệp, một phần là spam) và vài tên spam lẻ chưa vào danh sách chặn; `gossipitaliano.net` + `syriamore.com` (khoảng 44 bài) trong danh sách chặn có thể là tin/blog thật, chờ chủ dự án duyệt; vov đuôi nhiều sapô (1%); footer nld/vnexpress/vietnamnet (<0,2% mỗi loại); họ `phunu.nld.com.vn` thiếu khuôn; email còn ở 0,8% bài.

## 4. Lỗi còn lại đã biết (chấp nhận, có số đo trên 1/8 kho = 514.117 bài)
"Tin liên quan" giữa bài 1,75% (khó biết ranh giới vì văn bản không xuống dòng); URL còn trong bài 1,96%; "Xem thêm:" 1,19% (vnexpress); hotline 0,9%; email 0,8%; ">>" 0,53%; đuôi "Nguồn tin / Tác giả"; đoạn dẫn bài khác cuối bài ở vài báo (vietnamnet, tuoitrexahoi, soha). Một số bài thường bị gắn `boilerplate` / `repetitive` / `repeated_ngrams` oan (bài thật chép lại sapô). Stage `content` loại nhầm vài bài tin về cờ bạc (đây là bộ lọc chung của cả pipeline, không sửa ở nguồn này). Trang cờ bạc / spam SEO ở đuôi dài: chủ dự án đồng ý lập danh sách chặn riêng (2026-12-17); `configs/ccnews/publisher_blocklist.json` có 63 tên (cờ bạc, link bóng lậu, spam SEO / crack game), soạn từ việc đọc tên + tiêu đề của cả 194 tên không đuôi `.vn`; **3.858 bài / 4.464.638 (0,086%)** bị chặn (chỉ giữ tiêu đề, quality loại `too_short`). Danh sách còn chờ chủ dự án duyệt từng tên; các tên lẻ 1–2 bài trên tên miền lạ chưa chặn hết được.

## 5. Ước lượng cả kho
~4,46 triệu bài ≈ 2,6 tỷ từ ≈ ~4 tỷ token Qwen3 (ước từ 1/8 kho). Mẫu 7.200 bài chạy ~1,4 phút / tiến trình, RAM ~1 GB ⇒ ~15 giờ CPU tổng, chia 64 phần (479 row group) là đủ. Đĩa: raw 6,4 GB; `05_dedup` ≈ 1,2–1,5× văn bản; chỉ mục dedup ≈ 0,3–0,4×; không cần GPU.

## 6. Chưa làm
Chạy cả kho, dedup toàn cục (nên dùng `scripts/dedup_global_scale_seq.py --interleave --no-thp` nếu quy mô lớn), kiểm contamination, đẩy MinIO (raw + processed/ccnews_vi/cpu/), HF (không đẩy khi chưa được bảo, NS-70).
