# Bản án công bố (`cbba_toaan`): chiến lược và nhật ký chạy pipeline

> Trạng thái 2026-12-21: **chạy cả kho xong và giao MinIO** (NS-117). Dedup toàn cục `dedup_global_scale_seq.py --interleave --no-thp` xong lần thứ 3 (2026-12-21 20:10, 5,75 giờ từ lúc xếp ưu tiên): 342.071.073 văn bản của 2.731 file kho, 46,8 triệu trùng y hệt + 48,4 triệu trùng mờ; trong đó 66.615 bản án `cbba_toaan` bị loại, **không có bản `anle` nào bị loại** (bản `anle` thắng khi trùng). Finalize 128 phần: 3.920.953 đoạn vào, **3.716.569 đoạn giữ** (191.269 trùng, 13.115 chất lượng), **3,909 tỷ token Qwen3**, 2,6 GB parquet. Verdict: `data/processed/dedup_global_scale_cbba/`. Hai lần chết 2026-12-18 (SIGKILL ngay sau băng 16, không traceback): nghi hết RAM ở bước tính độ giống 303,8 triệu cặp ứng viên (gather một lần ~2 x 155 GB trên 167 GB ma trận chữ ký); đã sửa tính theo khối trong `vi_corpus/pipeline/dedup_scale.py` (kết quả không đổi), lần 3 đỉnh RSS ~460 GB. Các mục "*Claude chọn*" ở mục 2 vẫn chờ chủ dự án duyệt.

## 1. Dữ liệu

- HF `tmquan/cbba-toaan-gov-vn` (bản tổng hợp bản án từ congbobanan.toaan.gov.vn, CC BY 4.0), revision `8ace3afc9c974afd51e12dccbefd4b3ba54ce1ec`. Tải bằng `scripts/cbba/download.py` về `data/raw/cbba_toaan/` chỉ các file `documents-*.parquet` (16 file, ~4,6 GB, kiểm kích thước + sha256) cùng `README.md`, `manifest.json`. Các file embedding / reduce **không** tải.
- 1.542.247 bản án (không trùng `doc_name`), cột `markdown` 13,28 tỷ ký tự (trung vị 5.323, p99 40.049 ký tự); ước ~4,7 tỷ token Qwen3.
- Năm chủ yếu 2014–2026 (2022: 214 nghìn; cột `year` còn ~60 dòng rác kiểu 1022 / 3022). Cấp tòa: huyện 1,11 triệu, tỉnh 229 nghìn, cấp cao 28 nghìn, tối cao 4 nghìn, không rõ 166 nghìn. Loại: hôn nhân gia đình 719 nghìn, dân sự 300 nghìn, hình sự 279 nghìn, thương mại 24,6 nghìn.
- Chồng lấn với `anle` (đã giao): 1.602 trong 1.797 cặp (số hiệu, ngày) của `anle` có trong cbba; 88% cặp khớp cùng `ident_scope`. Chạy thử dedup toàn cục trên 1.921 bản án cbba trùng khoá với anle: 1.486 bị loại là trùng (11 exact + 1.475 fuzzy) và **luôn giữ bản `anle`** (ưu tiên 3 so với 14).

## 2. Đi qua pipeline chung

`ingest (vi_corpus/cbba/records.py + clean.py) -> prepare -> language -> quality -> dedup vòng 1 -> dedup vòng 2 toàn cục -> content (miễn) -> finalize --no-knowledge`. Không OCR.

| Chỗ | Quyết định | Ghi chú |
|---|---|---|
| `registry.py` | `cbba_toaan`, fmt `cbba`, `rights_status=open` | NS-01 (Điều 15 Luật SHTT: bản án không là đối tượng bảo hộ); điều khoản cổng chưa xem (K-41) |
| ingest | đơn vị chia phần = lô 2.000 dòng, `k % N`; `meta` có `doc_name`, `so_hieu`, `ngay_ban_hanh`, `court`, `category`, `ident_scope`, URL gốc, `hf_revision`, `clean_version` | `--ids-file` dùng `doc_name` trần |
| làm sạch | `vi_corpus/cbba/clean.py` (`CLEAN_VERSION` 9), rồi dùng lại `anle.clean.clean_anle_pages` (đầu trang / chữ ký / "Nơi nhận") và `anle.pii.mask_pii` | mục 3 |
| vân tay | khoá `cbba_clean` chỉ thêm vào vân tay ingest khi mix có `cbba_toaan` | nguồn khác không đổi vân tay |
| hồ sơ | giống `anle`: `min_words=30`, `cross_line_clean=False`, `min_alpha=0.35`, `dedup_ident=True`, `take_all=True` | |
| `SOURCE_PRIORITY` | **14** (thấp nhất; không trùng `hplt3_vi` 12, `ccnews_vi` 12, `medical_vi` 13) | *Claude chọn, chờ duyệt*: bản `anle` (đã giao, text từ PDF gốc) thắng khi trùng, không đổi verdict đã giao |
| content | miễn (`CODE_EXEMPT` trong `content.py`) | *Claude chọn, chờ duyệt*; không sửa `configs/content/keywords.json` vì hash file nằm trong vân tay content của mọi nguồn (sự cố NS-96) |
| `run_pipeline.py` | thêm vào `SHARDABLE` và `ON_DEMAND_PROFILES` | |

## 3. Lỗi của cột `markdown` và cách xử lý

| Lỗi | Cách xử lý | Mã |
|---|---|---|
| dấu `## Page N`, ngắt dòng cứng | tách trang, bỏ dấu trang | `split_pages` |
| chữ rời khỏi âm tiết ("Biên b ản", "đ ồng/tháng"; ~88–91% bản án có ≥1 chỗ, 26% có ≥20 chỗ) | ghép lại khi bản ghép là âm tiết có trong tập và ≥1 mảnh hiếm (bảng tần suất `configs/cbba/token_freq.json`); không ghép chữ hoa đơn đứng riêng (tên ẩn danh "Thị T") | `join_split_letters` |
| số năm / ngày bị tách ("năm 20 21", "201 8", "ngày 0 6") ~28% bản án có ≥1 chỗ (đo trên 640 bản án) | nối lại | `fix_split_dates` |
| số điều luật bị tách ("Điều 2 17") ~2% đoạn | nối lại | `fix_split_articles` |
| font TCVN3 cả trang | đổi sang Unicode, nếu không đổi được thì bỏ trang | `fix_tcvn3` |
| đoạn TCVN3 lẫn trong dòng Unicode ("Toµ ¸n nh©n d©n") | đổi từng từ, từ nhập nhằng chỉ đổi khi nằm sát từ đã đổi | `fix_tcvn3_fragments` |
| font VNI | bỏ trang | `is_vni_page` |
| mất chữ, lệch dấu ("Quảng nh", "ph c") | bỏ trang bị `dropped_letters` / `tone_shift` (như `anle`) | `page_defects` |
| chữ dính không dấu cách ("Saukhinghiêncứu") | **không sửa**, đoạn bị quality loại (`garbled_font`) | quality |
| chữ đôi ("TTÒÒAA") | quality loại | quality |
| biểu mẫu trống toàn dấu chấm | quality loại (`symbol_heavy`) | quality |

Bỏ trang để lại "lỗ" trong văn bản (3,0% bản án có ≥1 trang bị bỏ; 1,0% số trang, đo ở it8); cùng chính sách với `anle`.

## 4. Nhật ký các vòng chạy mẫu (6.000 bản án mỗi vòng, `--until content`)

| Vòng | Làm sạch | Seed | Đoạn | A | B | C | D | Việc phát hiện / sửa |
|---|---|---|---|---|---|---|---|---|
| it1 | v1 | 11 | 15.813 | 15.671 | 81 | 3 | 58 | chữ rời, trang TCVN3 / VNI, mất chữ |
| it3 | v3 | 13 | 15.288 | 15.209 | 43 | 3 | 33 | đọc 22 đoạn D: đều hỏng thật; thấy số năm / ngày bị tách |
| it4 | v4 | 14 | 15.405 | 15.297 | 52 | 3 | 53 | đọc 16 đoạn A sạch |
| it5 | v4 | dày, 1 phần | 8.718 | 8.694 | 10 | 3 | 11 | 254 đoạn còn TCVN3 lẫn trong dòng -> `fix_tcvn3_fragments` (v5) |
| it6 | v5 | 16 | 15.102 | 14.983 | 39 | 2 | 78 | "đ ồng/tháng" chưa ghép, "Nơi nhận" dính dòng -> v6 |
| it7 | v6 | 17 | 15.769 | 15.647 | 61 | 4 | 57 | "Điều 2 17" chưa nối (2,4% đoạn) -> v7 |
| it8 | v7 | 18 | 14.996 | 14.904 | 62 | 1 | 29 | mẫu sạch theo đọc tay; subagent soát (Sonnet 5.5) **không đạt**: ghép nhầm tên ẩn danh / từ viết tắt (4,3% lần ghép), PII lọt (~0,4% bản án), số ngày / năm / số hiệu còn tách (~4-5% đoạn), dấu nặng tách rời (1,4%) -> v8 |
| it9 | v8 | 19 | 14.684 | 14.571 | 43 | 1 | 69 | mẫu đo bằng đếm lỗi đã biết; subagent soát lần 2 **không đạt**: số định danh cá nhân (CCCD 12 số) và "Số …, hạng FC" vẫn lộ (~0,2% bản án cả kho), ngày / năm tách còn ~1,6% bản án vì nối trước khi gộp hai dấu cách, vân tay ingest thiếu bảng âm tiết (mã chết) -> v9 |
| it10 | v8 | 20 | 15.789 | 15.641 | 71 | 7 | 70 | như it9 (số liệu "lộ 0" / "lệch ngày 1-2" ghi trước đó sai, đã bỏ) |
| it11 | v9 | 21 | 15.476 | 15.360 | 70 | 3 | 43 | sửa 3 lỗi của soát lần 2; còn "Mã định danh" và ngày kiểu "tháng 1 4 ngày" -> thêm luật |
| it12 | v9 | 22 | 15.340 | 15.229 | 72 | 2 | 37 | đếm: số giấy tờ lộ 0 (còn mã BHXH, không phải giấy tờ), ngày tách 1 đoạn (các ca còn lại mất hẳn chữ số, không nối được), điều tách 2, "Nơi nhận" dính 14 (0,09%), dấu thanh rời 1; kiểm độc lập 640 bản án làm sạch lại: lộ 0, ngày tách 1; subagent soát lần 3 **đạt** (không còn lỗi quan trọng; đo thêm ghép nhầm "UBND TP" / "THÀNH PHỐ T" ~0,8% bản án -> sửa trong v9) |

Đoạn band D đã đọc đều hỏng thật (chữ dính, chữ đôi, mã hoá CP1258, biểu mẫu trống). Band B / C chủ yếu `repetitive` ở các bản án đánh bạc liệt kê nhiều lần cùng khuôn: giữ hợp lý.

Chưa sửa (ghi nhận; số đo của subagent soát lần 3 trên 4.800 bản án): ~0,68% đoạn band A còn chữ lai TCVN3 hợp lệ kiểu "Sè", "Tù do", "Q§ST" (~1,6% bản án) nên không tự đổi được; số định danh còn lộ ~150 bản án cả kho (~0,01%: raw hỏng chữ như "chứng minh nhân số", "Căncướccôngdânsố"); số tài khoản / số thẻ ngân hàng không có chữ "tài khoản" sát trước lọt ~0,1% bản án (bản `anle` đã giao có thể giống); ngày tách hiếm (~0,1–0,3% bản án: "29-12-202 3", "2 5/3/2022"); "Nơi nhận" dính ~0,2% bản án; ~5,8% dòng không có `year`, ~100 dòng `year` ngoài 2000–2030; ~0,2% đoạn còn từ dính nhiều chữ nhưng chưa đủ nặng để bị loại; lỗi mất chữ lẻ ("Chic ục") còn trong đoạn A; dòng lặp thật ("Tiền án, tiền sự: Không.") bị xoá bởi bước xoá dòng lặp chung (~0,03% ký tự).

## 5. Việc còn lại (mục 1-2 đã xong: chủ dự án duyệt NS-117, đã chạy cả kho đến dedup vòng 1)

1. Chủ dự án duyệt hai mục *Claude chọn* (ưu tiên 14, miễn content).
2. Chạy cả kho: `make pipeline-cpu ROOT=data SOURCES=cbba_toaan SHARDS=128`; ước ~14 giờ CPU (33 ms/bản án) làm sạch, dùng SHARDS=128 (mỗi phần ~12.000 bản án, RAM đỉnh mẫu 6.000 bản án là 2,8 GB, đo lại RSS khi chạy); dedup vòng 2 ở quy mô 1,5 triệu bản án / ~3,9 triệu đoạn (2,5 đoạn mỗi bản án, ~4 tỷ token) chỉ thêm một phần nhỏ so với 228 triệu tài liệu đã xử lý, dùng `scripts/dedup_global_scale_seq.py`.
3. So verdict sau dedup toàn cục với bản đã giao (`compare_verdicts.py`): nguồn khác không được đổi.
4. Giao MinIO `raw/cbba_toaan/` và `processed/cbba_toaan/cpu/` sau khi chủ dự án hỏi "ok hết chưa". Không đẩy HF (NS-70).


## 6. Kết quả chạy cả kho (2026-12-21)

- Lệnh finalize: `make pipeline-cpu ROOT=data SOURCES=cbba_toaan SHARDS=128 JOBS=32 STEP=finalize VERDICT=$PWD/data/processed/dedup_global_scale_cbba`; `STEP=summary` cho số tổng. Miễn content (`CODE_EXEMPT`), không chạy bước content.
- Giao MinIO: `raw/cbba_toaan/` đã có sẵn, khớp kích thước 16 parquet + README; `processed/cbba_toaan/cpu/train-xxxxx-of-00128.parquet` (xuất bằng `scripts/hf/export_pipeline.py`, 128 file). Không đẩy HF (NS-70).
- Lưu ý: lượt dedup toàn cục này KHÔNG chứa `tcvn_qcvn` (chỉ mục tcvn bị ghi lại lúc khởi động), nên verdict này không dùng cho tcvn.