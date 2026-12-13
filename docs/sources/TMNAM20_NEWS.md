# tmnam20/Vietnamese-News (`tmnam20_news`): dữ liệu, cách xử lý, nhật ký vòng

> Trạng thái 2026-12-12: code + test xong, đã soát tay và sửa luật làm sạch qua 6 vòng mẫu (`CLEAN_VERSION` 8); **đã chạy cả kho và đẩy MinIO** (raw + processed, 2026-12-13; mục 7). Chủ dự án duyệt `SOURCE_PRIORITY` 10, `min_words=60`, chấp nhận đánh đổi của stage `content` (NS-99).
> Quy trình: [`../design/QUY_TRINH_XU_LY_NGUON.md`](../design/QUY_TRINH_XU_LY_NGUON.md). Số đo "cả kho" ở mục 1 là đo thật (đọc metadata / cột `text` toàn bộ); số ở mục 5 là **đo trên mẫu**, không phải cả kho.

## 1. Dữ liệu

- HF `tmnam20/Vietnamese-News`, revision `a5a26c8bf7c36ccb0870e9bb94474c021fcfd757`, tải 2026-12-08 (NS-84) bằng `scripts/web_news/download.py` về `data/raw/tmnam20_news/` (101 file, 21,96 GB, sha256 từng file LFS đã kiểm).
- Adapter chỉ đọc **8 thư mục báo** (51 file parquet, 11,0 GB); thư mục `all/` (48 file) là bản chép đúng bằng tổng 8 thư mục (2.421.826 dòng, `scripts/tmnam20_news/check_raw.py` kiểm, mã loại trừ `EXCLUDE_DIRS` trong `vi_corpus/sea/reader.py`).
- Cột: `title`, `description`, `content`, `text`, `url`. **Lấy cột `text`** = `title` + "\n" + `description` + "\n" + `content` (đúng ở 2.421.716 dòng; 87 dòng `text` rỗng; 23 dòng vnexpress lệch). Không có cột ngày.
- 2.421.826 bài, 2.440 row group, ~9,57 tỷ ký tự. Không null.

| Báo | Bài | Ký tự (triệu) | `url` rỗng | < 60 từ |
|---|---:|---:|---:|---:|
| vietnamnet | 1.444.898 | 5.774 | 1.444.861 (còn 37 bài `text` rỗng) | 59.101 |
| laodong | 392.668 | 1.178 | 0 | 15.690 |
| qdnd | 259.691 | 1.104 | 259.691 | 2.620 |
| vnexpress | 133.438 | 501 | 0 | 13.032 |
| dantri | 100.396 | 517 | 0 | 413 |
| baochinhphu | 58.400 | 297 | 58.400 | 304 |
| zingnews | 21.895 | 109 | 21.895 | 44 |
| vtc | 10.440 | 93 | 0 | 29 |

- `url` rỗng ở 4 báo (74% số bài): truy nguồn bằng `source_path` + `source_sha256` + `meta.site` (tên báo); **không có link gốc** cho 74% bài (ghi trong báo cáo).
- **Raw không ở dạng NFC**: 98–99,9% bài mỗi báo có chữ có dấu tách rời. Hậu quả: mọi regex tiếng Việt chạy trên raw không khớp. `clean_tmnam20` chuẩn hoá NFC trước mọi luật (stage `prepare` cũng chuẩn hoá NFC nên các stage sau không đổi). Vòng 1 chạy khi chưa chuẩn hoá nên gần như chưa áp được luật có chữ có dấu.
- Trùng nguyên văn trong từng file (đếm theo file, thấp hơn mức trùng toàn bộ): qdnd 37%, dantri 31%, vnexpress 31%, vtc 14%, zingnews 15%, baochinhphu 13%, vietnamnet 12%, laodong 3%.

## 2. Đi qua pipeline chung

`ingest -> prepare -> language -> quality -> dedup (vòng 1) -> dedup vòng 2 toàn cục -> content -> finalize --no-knowledge`. Không OCR, không GPU.

| Chỗ | Làm gì |
|---|---|
| `registry.py` | `tmnam20_news`, `parquet_rg`, `raw/tmnam20_news`, `rights_status=unknown` (bản quyền thuộc toà soạn, chỉ ghi nhận, NS-74) |
| ingest | `vi_corpus/tmnam20_news/clean.py` (mục 3); `meta` = `url` + `site` (tên thư mục báo) |
| vân tay | khoá riêng `tmnam20_clean` = [`CLEAN_VERSION` của tmnam20, `CLEAN_VERSION` của bkai_news] (vì `clean_tmnam20` gọi `clean_news` của bkai_news); **không** nâng `INGEST_VERSION` / `NORMALIZER_VERSION` / `LINES_VERSION` |
| hồ sơ | `web_checks=True`, `cross_line_clean=False`, `take_all=True`, `min_words=60`, `nodiac_hard=0,05`, `fuzzy_min_words=320` |
| `SOURCE_PRIORITY` | **10** (dưới `bkai_news` 9, dưới `fineweb2_vi` 7); trùng thì giữ bản nguồn đã giao |
| chia phần | thêm vào `SHARDABLE`; row group thứ k (đếm liên tục qua 51 file) thuộc phần k % N; 64 / 128 / 256 phần đều không có phần rỗng |
| `content` | không thuộc `exempt_sources` nên tự được chấm (mục 6) |

`fuzzy_min_words=320` (ban đầu 200): gộp mờ nhầm các bản tin dựng theo khuôn, chỉ khác ngày / số / chuyến bay. Vòng 2: 6/17 cặp là bản tin "Cập nhật giá Bitcoin… ngày X" của laodong (149–155 từ). Vòng 3–6: ~5/51 cặp là bản tin "Đưa hơn 230 / 240 công dân Việt Nam từ Singapore về nước" của baochinhphu (237–316 từ). Văn bản dưới 320 từ không có chữ ký MinHash (cả ở dedup toàn cục) nên chỉ bị loại khi trùng **y hệt**. Đánh đổi: bài ngắn gần trùng giữa các nguồn không bị gộp (đo được vài cặp trùng thật từ 285 từ trở xuống).

## 3. Luật làm sạch (`vi_corpus/tmnam20_news/clean.py`)

Chuẩn hoá NFC và gộp khoảng trắng (như stage `prepare`, thêm NBSP: raw có `Mời  bạn đọc` hai dấu cách và `Mời\xa0 bạn`) rồi áp, theo thứ tự: luật riêng, rồi `clean_news` của bkai_news (khối "Tin liên quan", dòng `>>`, "Xem thêm:", HTML, sapô lặp).

| Báo | Rác | Luật |
|---|---|---|
| vnexpress | cặp `Hope` / `End Hope` (84% bài); mỗi đoạn ảnh bị chép lặp (15% bài); thẻ `<div id="_detail_topic">`; câu mời gửi bài + tiêu đề bài liên quan ngay trên nó | bỏ cặp, bỏ dòng dài trùng nguyên văn, bỏ câu mời + tối đa 6 tiêu đề liền trên |
| vtc | thân bài chép hai lần (một bản dán liền một dòng, câu dính nhau, một bản chia đoạn): ~50% ký tự; "(VTC News) -"; khối "Thêm thông tin … 0 … 0" | bỏ dòng ≥ 600 ký tự có ≥ 75% cụm 6 từ đã có ở dòng khác; bỏ dòng khuôn |
| baochinhphu | widget `bonewsrelation … GMT+0700 (…)` (13,8% bài); "Tham khảo thêm<tiêu đề>…" luôn ở cuối (17%); "TIN LIÊN QUAN‘…" dính liền | bỏ dòng |
| dantri | hai đoạn khuôn của chuyên mục "Chuyện của tôi" | bỏ dòng |
| qdnd | "* Mời bạn đọc vào chuyên mục X xem các tin, bài liên quan" (~9–13% bài), kể cả biến thể ngắt 3 dòng | bỏ |
| vietnamnet | "Play", "VIDEO NỔI BẬT", "Video liên quan nhất", "Xem bài khác trên Vef.vn"; tiêu đề bài liên quan trên "Play"; sapô ngắt dòng rồi lặp lại; tiêu đề bài liên quan sau dòng "Theo X"; lời kêu gọi ủng hộ của quỹ từ thiện; khối điều kiện IE / Word và CSS dán vào bài | bỏ / cắt (điều kiện chặt, xem test) |
| laodong | "Xem bài viết về … tại đây" | bỏ dòng |
| dantri (thêm) | bảng "Danh sách ủng hộ tuần …" (tên người + số tiền, 160–213 đoạn mỗi bài) | giữ tiêu đề + câu giới thiệu tổng số tiền, bỏ bảng |
| tất cả | **dòng bị ngắt cứng giữa câu** (vietnamnet 18% bài, ~10% ngắt từ ba chỗ trở lên; các báo khác ≤ 2%; ở bài cũ thường chép hai lần: một bản ngắt dòng, một bản đầy đủ) | nối khi dòng trước ≥ 30 ký tự không kết thúc bằng dấu câu **và** dòng sau mở bằng chữ thường (`str.islower()`); loại trừ mục liệt kê `b. …` và tên riêng `iPhone` / `eBay`; sau khi nối, bản chép trở thành dòng giống hệt và bị gộp |
| zingnews (thêm) | widget "Podcast Team / Podcast TLDR"; "Mời độc giả đón đọc …" (Tủ sách) | cắt / bỏ |
| zingnews | khối cuối bài từ "Đọc được sách hay, hãy gửi review cho ZNews…"; dòng giờ cuối bài | cắt khi còn ≤ 15 dòng |

Không sửa chữ trong dòng khác; `source_sha256` vẫn là băm của chữ gốc. 31 test (`tests/test_tmnam20_news.py`) kèm ca không-được-cắt (qdnd "Nguồn: …" đầu bài, "Theo Bộ Y tế" mở đầu đoạn, "Tin liên quan đến vụ việc…", dòng giống CSS trong bài không có dấu hiệu CSS).

Công cụ: `scripts/tmnam20_news/` `check_raw.py` (kiểm raw), `make_sample.py` (mẫu cân bằng 8 báo, mỗi vòng một seed), `review_run.py` (bảng theo báo, mẫu để đọc tay, `--show`), `diff_clean.py` (diff trước / sau luật: % bài đổi, % ký tự bỏ, dòng bị bỏ nhiều nhất, bài cắt quá nửa).

## 4. Nhật ký vòng

Mẫu mỗi vòng ~30.000 bài, cân bằng theo báo (3.000 bài mỗi báo, laodong và vietnamnet 6.000), seed khác nhau; chạy đến hết `content` trong data root riêng (`/var/tmp/tmnam20_trial/itN`, không ghi `state/dedup_index/` thật).

| Vòng | Bản / seed | Đoạn | Giữ | Band D | Trùng | `content` loại | Token giữ | Đọc tay và kết luận |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | v1 / 11 | 34.638 | 30.493 (88,0%) | 3.773 (10,9%) | 357 | 15 | 88,3% | `lang_not_allowed` 2.680: bảng sao kê chuyển khoản của quỹ từ thiện (một bài > 130 đoạn), loại đúng. vtc `repeated_ngrams` 263: **thân bài chép hai lần**. Phát hiện raw không NFC (luật có chữ có dấu chưa chạy) |
| 2 | v2 / 22 | 31.090 | 29.826 (95,9%) | 911 (2,9%) | 328 | 25 | 98,3% | Thêm NFC + luật vtc / vnexpress / baochinhphu. Còn sót: widget GMT+07:00, TIN LIÊN QUAN dính liền, `>>` mở bằng số, khối "Thêm thông tin … 0" ngắn (34), rác Word (2). 6/17 cặp fuzzy là bản tin Bitcoin |
| 3 | v3 / 33 | 31.526 | 30.110 (95,5%) | 675 (2,1%) | 729 | 12 | 96,9% | `fuzzy_min_words=320`; 0/17 cặp fuzzy gộp nhầm; lớp rác đã biết còn ≤ 0,05% mỗi lớp; còn CSS Word, `>>` dài |
| 4 | v4 / 44 | 31.355 | 30.013 (95,7%) | 663 (2,1%) | 668 | 11 | 97,3% | Band A 40 đoạn: 0 dính rác đã biết; band B/C 30 đoạn: đúng loại. 2/17 cặp fuzzy gộp nhầm. Còn qdnd câu mời ngắt 3 dòng |
| 5 | v6 / 55 | 33.777 | 30.116 (89,2%) | 2.537 (7,5%) | 1.104 | 20 | 87,7% | Thêm nối dòng ngắt cứng. Phát hiện: (a) **bảng "Danh sách ủng hộ tuần" của dantri** (4 bài = 800 đoạn, 1.594 `lang_not_allowed`); (b) câu mời qdnd còn 67 đoạn vì raw có **hai dấu cách / NBSP** trong câu và biến thể tên chuyên mục ở dòng sau (vòng 4 chỉ thấy 2); sửa gốc: chuẩn hoá khoảng trắng |
| 6 | v8 / 66 | 31.043 | 29.385 (94,7%) | 1.341 (4,3%) | 290 | 27 | 98,3% | Câu mời qdnd 67 → 0, "Tin liên quan" 0, `>>` 3, "Xem thêm" 11 (≤ 0,04% mỗi lớp). vnexpress `too_short` 880 đoạn: **mẫu rơi nhiều vào bài video / câu đố chỉ có tiêu đề + 1 câu** ("Mộc Trà (st)", "Xuka (st)"), không phải lỗi luật. 3/17 cặp fuzzy gộp nhầm (bản tin đưa công dân về nước) → `fuzzy_min_words` 320 |

Hai lỗi do chính tôi gây ra, bắt được nhờ đọc mẫu trước khi tin: (1) bộ dò nối dòng đầu tiên dùng regex `[a-zà-ỹ]` nên khớp cả `Đ`, `Ạ`, `Ế` (nối nhầm đoạn mới), đổi sang `str.islower()`; (2) luật mới gây lỗi, bắt được nhờ `diff_clean.py` ở vòng 1→2: `cut_after_source` cắt theo "Nguồn: …" ở đầu bài làm mất thân bài qdnd (1.465 → 217 ký tự); đã sửa (chỉ "Theo X", ở nửa sau bài, phần sau giống tiêu đề) và có test.

**Đã đọc tay (mẫu nhỏ, sai số lớn)**: vòng 1: ~100 đoạn bị loại (các mã `lang_not_allowed`, `repeated_ngrams`, `too_short`, `lost_letters`, `bullet_heavy`), 30 cặp dedup, đầu / cuối bài 7 bài mỗi báo, 10 đoạn `content`. Vòng 2: 25 đoạn `content`, ~70 đoạn bị loại, 17 cặp fuzzy. Vòng 3: 12 đoạn `content`, ~20 đoạn bị loại, 17 cặp fuzzy. Vòng 4: 40 band A, 30 band B/C, 17 cặp fuzzy, ~40 đoạn bị loại. Vòng 5–6: các nhóm bất thường (dantri bảng ủng hộ, qdnd câu mời, vnexpress `too_short`), 34 cặp fuzzy, mẫu bài vietnamnet trước / sau khi nối dòng. Kèm quét regex toàn bộ ~30.000 đoạn được giữ mỗi vòng (mẫu rác đã biết). Do Claude tự đọc, không giao agent con.

## 5. Đối chiếu tiêu chí dừng (mục 6.3 của quy trình)

| Tiêu chí | Kết quả |
|---|---|
| (i) ≤ 2% đoạn tốt bị loại | đạt: đoạn tốt bị loại do detector chung ≈ 0,3% (vtc `repeated_ngrams` ~0,3% vì chú thích ảnh lặp cụm; dantri `math_font_junk` 0,1% vì trích bình luận tiếng Thái; baochinhphu `lost_letters` ~0,1% vì số hiệu văn bản bị dời chỗ). `too_short` (~2%) là chính sách `min_words=60` đã duyệt |
| (ii) ≥ 90% đoạn bị loại là rác / trùng / ngoài phạm vi | đạt (không tính `content`) |
| (iii) ≥ 95% đoạn giữ đọc được, rác đã biết ~0 | đạt: mỗi lớp còn ≤ 0,05% đoạn |
| (iv) ≤ 5% gộp nhầm / 100 cặp | **đo lại trên lần chạy cả kho (2026-12-13, mục 7b)**: cặp trong cùng nguồn tin tức 4/120 nhầm rõ (3,3%; thêm 4 cặp lưng chừng → tối đa 6,7%), cặp với nguồn khác 0/160. Trước sửa (`fuzzy_min_words=200`, mẫu chạy thử) ~10%. Đạt về tổng thể; riêng tmnam20 với tmnam20 là 3/60 (5%), mẫu nhỏ |
| (v) `content`: ≥ 95% đoạn bị loại là rác | **không đạt** (mục 6) |
| (vi) so ảnh trang gốc | không áp dụng (không OCR) |
| (vii) test, vân tay | 31 test của nguồn đạt, cả bộ test 1.076/1.076 (một test vista lỗi do môi trường worktree, đạt khi trỏ đúng môi trường); vân tay `phap_luat`, `phap_luat_legacy`, `finepdfs_edu_vi` giống hệt giữa `pipeline` và nhánh này (các nguồn khác không so được: không chia phần được hoặc mất raw) |

## 6. Stage `content` (tầng 1, từ khoá) trên nguồn này

Tầng 1 loại 11–25 đoạn mỗi vòng (0,04–0,08%). **Đọc tay: gần như toàn bộ là tin báo về cờ bạc / xét xử, loại nhầm.** Vòng 3: 0/12 đoạn là rác thật. Vòng 2: ~2 đoạn soi kèo là rác thật, ~4 đoạn người lớn / tiểu sử diễn viên ở ranh giới, ~19 đoạn là tin triệt phá đường dây cá độ, phản ánh quảng cáo web cờ bạc, đề xuất tăng thuế xổ số. Chủ dự án chấp nhận đánh đổi này (NS-99) vì khối lượng rất nhỏ; khi có bộ lọc mô hình (tầng 2/3, `docs/design/CONTENT_FILTER.md`) thì chạy hậu lọc. Phần chưa lọc được: bài PR / quảng cáo thật (ví dụ bài phòng gym kèm hotline).

## 7. Kết quả chạy cả kho (2026-12-12 / 13, đo thật)

- **Phần 1: 128 phần** (`make pipeline-cpu SOURCES=tmnam20_news SHARDS=128 JOBS=48 STEP=shards`): 48 phút (11:47 → 12:35), không phần nào lỗi, vân tay 128/128 khớp. RAM đỉnh một phần ~3 GB.
- **Dedup toàn cục** (chung với `bkai_news` và mọi nguồn đã giao, 240,8 triệu dòng kho, 228 triệu văn bản sống): `scripts/dedup_global_scale_seq.py --interleave --no-thp`, xong 2026-12-12 19:02 (xem mục 10). Verdict ở `data/processed/dedup_global_scale_news_seq/`. Bị loại ở bước này: **`tmnam20_news` 1.429.305 / 2.421.826 văn bản (59%)**, `bkai_news` 4.681.175 / 16.762.024 (28%).
- **Đổi verdict của nguồn đã giao** (`compare_verdicts.py`, so với lần dedup 2026-12-10): `fineweb2_vi` 66.323 / 51,37 triệu bài giữ (0,13%), `sea_pile_v2` 19.563 / 23,48 triệu (0,08%), `phap_luat_legacy` 43, `sea_lion_pile_v1` 548, còn lại ≤ 29; **không có thay đổi nào do bản giữ lại thuộc `bkai_news` / `tmnam20_news`** (bản giữ lại luôn là nguồn cũ), nên không cần giao lại nguồn nào.
- **Finalize** (2026-12-13 05:35, giữ stage): 128/128 `clean.parquet`.
- **Kết quả**: 864.853 đoạn, **670,97 triệu token Qwen3**, 0,82 GB parquet (đo cả đoạn tiếng Việt lẫn khác, chưa tách riêng tiếng Việt). So báo cáo `CC_C4_KHAO_SAT.html` (~1,5 tỷ token trước xử lý; phần mới dự kiến 0,4–0,6 tỷ): đo thật 0,67 tỷ sau xử lý, **cao hơn khoảng dự kiến** (đề nghị cập nhật `DU_KIEN_TOKEN_2026-12-11.html`).
- **MinIO**: `raw/tmnam20_news/` 101 file / 21.961.960.997 byte (cả `all/`, theo "toàn bộ raw"), khớp từng file; `processed/tmnam20_news/cpu/train-00000…00127-of-00128.parquet` 128 file / 815.693.760 byte, `rclone check` 0 khác biệt. Không đẩy HF (hết dung lượng, NS-70).
- **Chưa xoá gì ở local** (raw, stage `05_dedup`, `clean.parquet`, `/var/tmp/export`).

## 7b. Đo lại tỉ lệ gộp nhầm (fuzzy) trên lần chạy cả kho (2026-12-13)

Lấy ngẫu nhiên cặp "bài bị loại -> bài được giữ" (`dup_kind=fuzzy`) trong verdict `dedup_global_scale_news_seq`, tải đúng các file raw cần từ MinIO, đọc tay hai văn bản đã làm sạch cạnh nhau. Mẫu chỉ lấy từ một số file ngẫu nhiên (28 file tin tức; 2 file fineweb2_vi; 3 file sea_pile_v2; 4 file sea_lion_pile_v1), nên không phải ngẫu nhiên hoàn toàn trên cả kho. Tiêu chí nhầm: hai bài nói về hai sự việc / hai ngày / hai địa phương khác nhau.

| loại cặp | số cặp thật | mẫu | nhầm rõ | lưng chừng |
|---|---|---|---|---|
| tmnam20 -> tmnam20 | 2.513 | 60 | 3 (COVID hằng ngày ×2, điểm thi tỉnh khác) | 3 (danh sách "cập nhật" ghép dần) |
| bkai -> bkai | 1.356 | 60 | 1 (ảnh làm việc với hai Ủy ban khác nhau) | 1 (lịch xét xử và cáo trạng cùng vụ án) |
| tmnam20 -> bkai | 204.174 | 40 | 0 | 0 |
| bkai / tmnam20 -> fineweb2_vi | 2,66 triệu | 50 | 0 | 0 |
| bkai / tmnam20 -> sea_pile_v2, sea_lion_pile_v1 | 2,47 triệu | 70 | 0 | 0 |

Kết luận: nhầm tập trung ở bản tin khuôn dài ≥ 320 từ **trong cùng một nguồn**; cặp với nguồn khác (phần lớn khối lượng) là cùng một bài chép. Ước tính tổng khoảng vài trăm bài mất oan trên ~5 triệu cặp (0/160 cặp khác nguồn chỉ cho cận trên ~2%, nên chưa loại trừ được vài chục nghìn). Chủ dự án đã chốt chấp nhận mức này (2026-12-13, NS-102). Không sửa thêm: hạ ngưỡng không chặn được lỗi này, vì các bài nhầm dài hàng nghìn từ; muốn chặn cần luật riêng cho bản tin có ngày trong tiêu đề.

## 8. Còn lại, cố ý không sửa (số đo trên mẫu)

- **Content tầng 1 loại nhầm tin về cờ bạc** (mục 6).
- **Ngắt dòng cứng**: đã nối (mục 3). Còn lại: dòng sau mở bằng chữ hoa (tên riêng, số) thì không nối được; không đo được tỷ lệ.
- Bản tin thời tiết / chú thích ảnh lặp cụm bị detector `repeated_ngrams` loại (vtc ~0,3–0,5%), bài dantri trích bình luận tiếng Thái bị `math_font_junk` (0,1%), bài baochinhphu có số hiệu văn bản dời chỗ bị `lost_letters` (~0,1%): luật chung, không sửa.
- Tiêu đề mục dính liền câu đầu đoạn kế (`Kẹt cứng vì lục bìnhLà tuyến sông…` của laodong, ~mọi bài): không tách được an toàn (nhầm với từ ghép viết hoa như `iPhone`); không ảnh hưởng nội dung.
- Widget podcast zingnews (1/3.094 đoạn), bài PR / quảng cáo, `>>` giữa dòng (vietnamnet, ~0,02%), khối từ thiện còn lại, dòng URL đứng riêng (giữ có chủ đích).
- Trùng mờ: còn gộp nhầm bản tin dựng theo khuôn dài ≥ 320 từ (đã gặp, mục 7b: bản tin COVID hằng ngày, điểm thi theo tỉnh, ảnh làm việc với hai ủy ban khác nhau); bài ngắn gần trùng giữa các nguồn không bị gộp.
- 74% bài không có link gốc; `rights_status=unknown`.

## 9. Việc tiếp theo

1. (Xong 2026-12-13, mục 7b) đo lại tiêu chí (iv) trên cặp gộp mờ của lần chạy cả kho.
2. Xoá local khi chủ dự án bảo (đã kiểm MinIO khớp từng file); cập nhật `DU_KIEN_TOKEN_2026-12-11.html` bằng số đo thật.
3. Khi có bộ lọc mô hình cho stage `content` (tầng 2/3): chạy hậu lọc trên parquet đã đẩy.

## 10. Sự cố dedup toàn cục (giải thích đơn giản)

Dedup toàn cục so mọi văn bản của mọi nguồn với nhau để bỏ bài trùng. Nó phải nạp 228 triệu văn bản vào RAM cùng lúc (~300 GB) trong một tiến trình. Bốn lần chạy đầu (của phiên khác 6 giờ 45 phút, rồi ba lần của tôi) **đứng yên**: CPU người dùng không tăng, gần như toàn bộ thời gian nằm trong nhân hệ điều hành, không đọc / ghi, không ghi file nào; tiến trình đó còn làm chậm cả các tiến trình khác trên máy (tắt nó thì tiến trình khác nhanh trở lại ngay). Lần thứ tư chạy bằng `dedup_global_scale_seq.py --interleave --no-thp` (bộ nhớ xen kẽ giữa 8 nút NUMA, tắt trang lớn trong suốt, LSH chạy tuần tự) thì xong sau ~3 giờ. **Nguyên nhân gốc chưa xác định**: giả thuyết "THP" của tôi đã kiểm và sai; ba biện pháp (xen kẽ NUMA, tắt THP, bỏ `fork`) được đổi cùng lúc nên chưa biết biện pháp nào có tác dụng. Lần sau gặp kẹt: chạy bản `_seq` với hai cờ trên, đừng chờ quá 1 giờ kể từ dòng "đã xếp ưu tiên" nếu thời gian CPU người dùng của tiến trình không tăng (`ps`, `/proc/<pid>/stat`).
