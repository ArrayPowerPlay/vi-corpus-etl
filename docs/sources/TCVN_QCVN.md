# TCVN / QCVN (`tcvn_qcvn`): tiêu chuẩn và quy chuẩn kỹ thuật

> Trạng thái 2026-12-17: chủ dự án chốt lấy phần này của `tmquan/thuvienphapluat-vn-vbpl` (NS-88). Code xong, lặp 6 vòng mẫu (3.000 văn bản mỗi vòng, seed khác nhau); agent soát lại (Sonnet) lần 1 báo CHƯA OK (4 lỗi bắt buộc, sửa ở vòng 6), lần 2 báo OK (6 vòng, vượt giới hạn 5 vòng của quy trình vì vòng 6 sửa lỗi do soát phát hiện). Chưa chạy cả kho.
> Số đo toàn bộ nguồn lấy từ raw đã tải (2026-12-17); số đo "mẫu" là từ các vòng chạy `--mix tcvn_qcvn=3000`.

## 1. Dữ liệu

- HF `tmquan/thuvienphapluat-vn-vbpl`, config `documents`, revision `705ade585384108ded5fc30f40a06fe110bdff22` (ghim 2026-12-17). Cả bộ 573.851 văn bản; **chỉ lấy `section == "TCVN"`**: 18.944 văn bản, 597,66 triệu ký tự (`vn_chars`), trung vị 13.189 ký tự, p99 ~270 nghìn, lớn nhất ~10 triệu (một QCVN gộp). 18.625 dòng không có `doc_type`, 300 `TCVN`, 19 "Quy chuẩn"; không có dòng tiếng Anh (`is_english` = 0).
- Tải bằng `scripts/tcvn/download.py`: tải 96 file `documents-*.parquet` (~2 GB, HF không lọc dòng được ở máy chủ) vào thư mục tạm, kiểm kích thước + sha256, lọc dòng TCVN, ghi **một file** `data/raw/tcvn_qcvn/tcvn-00000-of-00001.parquet` (205 MB, đủ 40 cột) + `manifest.json` + `README.md` của bộ gốc. Raw chỉ giữ phần đã lọc để đẩy MinIO không kéo theo 97% văn bản luật không dùng.
- Metadata có ích: `id` (mã trên thuvienphapluat.vn), `title` (không dấu, kiểu "TCVN 6044 2013 Mo dong vat"), `url`, `legal_area` (không dấu), `year` / `doc_number` (suy từ slug, không đáng tin), `status` gần như trống.
- Bản quyền: thẻ HF CC BY 4.0 chỉ cho metadata, README ghi nội dung (c) thuvienphapluat.vn; bản quyền TCVN chưa xác minh. `rights_status = unknown` (NS-74: chỉ ghi nhận, không phải tiêu chí chọn nguồn).

## 2. Lỗi của dữ liệu (đo trên toàn bộ raw hoặc mẫu, cách xử lý ở `vi_corpus/tcvn/clean.py`)

| Mã | Lỗi | Số đo | Xử lý |
|---|---|---|---|
| TV-D1 | Dính chữ khung trang web thuvienphapluat.vn (hộp đăng nhập, "Văn bản liên quan", nút bấm, bản sao thân bài kèm khung lặp) | ~335 / 18.944 văn bản (1,8%) có dấu hiệu khung; 295 có `Lưu trữ Ghi chú Ý kiến...` / `Bạn Chưa Đăng Nhập...` | cắt từ dấu hiệu khung đầu tiên tới hết; văn bản giữ trung vị ~40% chữ gốc, không văn bản nào về rỗng (120 văn bản thử) |
| TV-D2 | Câu mời đăng nhập chen giữa thân bài, kể cả số điện thoại của trang | 8.656 lần "Hãy đăng nhập hoặc đăng ký Thành viên Pro..." | xoá câu |
| TV-D3 | Dòng `...` thay cho hình / bảng bị mất; chấm dẫn của mục lục | 18.264 văn bản có dòng `...`; 930 có chấm dẫn | bỏ dòng chấm lửng và dòng mục lục có chấm dẫn; chấm dẫn của chỗ điền biểu mẫu đổi thành "…" |
| TV-D4 | Mục lục | 3.691 văn bản có "MỤC LỤC" | bỏ tiêu đề và các mục liền sau |
| TV-D5 | Chữ tách ("v ớ i", "Ph ươ ng", "ti ê u"); dấu gạch nối mềm U+00AD chen giữa | cả kho sau khi ghép: 1.319 / 18.458 văn bản (7,1%) còn >= 1 mảnh sót, 77 văn bản (0,4%) còn >= 5 mảnh | ghép bằng quy hoạch động, chỉ ghép khi kết quả là âm tiết có trong tập tham chiếu **và** đúng cấu trúc âm tiết, ít nhất một mảnh không phải âm tiết (không ghép "o C", "cóthể") |
| TV-D6 | Ngắt dòng cứng theo khổ giấy (trung vị dòng 17 ký tự), bảng rã thành từng ô một dòng | cả bộ | ghép dòng thành đoạn; đề mục đánh số, danh sách đứng riêng; ô số liệu / ký hiệu liền nhau nối bằng "\n" thành một khối để bước `prepare` nhận ra bảng và không xoá dòng số trơn (A2: trước khi sửa prepare xoá 218.725 dòng / 615.709 ký tự ở vòng 5; sau khi sửa 22.642 dòng / 78.526 ký tự ở vòng 6; văn bản được miễn từ 11 lên 1.281) |
| TV-D7 | Font cũ giải mã sai ("ð ýờ ng" = "đường", chữ "ð") | 6 văn bản bị bỏ theo luật hiện hành (>= 20 chữ "ð" và > 0,2% ký tự); "Ð" (U+00D0, font cũ thay "Đ") có 732 chữ ở 86 văn bản trước khi sửa | bỏ cả văn bản font hỏng; đổi "Ð" thành "Đ" ("Ðiều" -> "Điều") |
| — | Bảng số liệu rã thành chuỗi số | phổ biến | không sửa; bị stage quality loại (`low_alpha`, `digit_heavy`) |
| — | Phần tiếng Anh / ba thứ tiếng của tiêu chuẩn dịch | một phần nhỏ | để stage language / quality xử lý |

## 3. Đi qua pipeline chung

| Chỗ | Chọn | Ghi chú |
|---|---|---|
| `registry.py` | khoá `tcvn_qcvn`, fmt `tcvn`, `rights_status=unknown`, `text_col=vn_text` | adapter `vi_corpus/tcvn/records.py`, chia phần theo lô 200 dòng (`k % N`), thêm vào `SHARDABLE` |
| Hồ sơ `PROFILES["tcvn_qcvn"]` | `min_words=30`, `keep_table_cells`, `digit_soft=0.45`, `rep_soft=0.5`, `rep_hard=0.9`, `rep_raw_hard=0.9`, `take_all`, `allowed_langs=("vi","en")` | *Claude chọn, chờ duyệt*. `vi + en`: vòng 3 thấy fastText gọi đoạn tiếng Việt chen nhiều thuật ngữ tiếng Anh là "en" và loại oan |
| `SOURCE_PRIORITY` | **12** (thấp nhất) | *Claude chọn, chờ duyệt*: phần lớn không trùng nguồn nào; QCVN in kèm Thông tư thì giữ bản `phap_luat` |
| stage `content` | **chạy, không miễn** (NS-123, chủ dự án: mọi nguồn đều qua `content`) | mẫu vòng 6: 112 đoạn khớp từ khoá, loại 0 |
| Vân tay | khoá riêng `tcvn_clean` = `CLEAN_VERSION` ở `vi_corpus/tcvn/clean.py` | không nâng `INGEST_VERSION` / `NORMALIZER_VERSION` / `LINES_VERSION`; `scripts/check_fingerprints.py` cho `phap_luat`, `finepdfs_vi` ra cùng kết quả khi có và khi không có thay đổi này (lệch có từ trước) |
| Dedup | `dedup_ident=True` (NS-121, chủ dự án chọn): định danh `số~phần|năm|` từ `title` (`tcvn_ident`); khác số / phần / năm thì ngưỡng 0,99, cùng số + phần + năm thì 0,70 | dedup chính xác + MinHash + bao hàm; dedup toàn cục sẽ gộp phần QCVN in kèm Thông tư với `phap_luat` |

## 4. Nhật ký vòng (mẫu 3.000 văn bản mỗi vòng, đọc tay bởi Claude)

| Vòng (seed) | Thay đổi so vòng trước | Đoạn | Band A / B / C / D | % D | Đoạn giữ / token | Kết luận |
|---|---|---|---|---|---|---|
| 1 (11) | luật TV-D1..D6 bản đầu | 27.211 | 25.458 / 183 / 31 / 1.539 | 5,7 | 25.598 / 27,08M | còn câu đăng nhập sót ("TVPL Pro..."); ghép chữ tham lam ra "cóthể", "sửdụng" |
| 2 (12) | sửa regex câu đăng nhập; cấu trúc âm tiết chặn ghép dính; luật "o C" | 26.933 | 25.502 / 136 / 35 / 1.260 | 4,7 | 25.647 / 27,25M | thấy 2 đoạn font hỏng "ð ýờ ng" lọt band A |
| 3 (13) | TV-D7 font hỏng; quy hoạch động thay ghép tham lam | 26.938 | 25.428 / 188 / 43 / 1.279 | 4,7 | 25.652 / 27,17M | `lang_not_allowed` loại oan đoạn tiếng Việt chen thuật ngữ Anh (342 đoạn); gạch nối mềm U+00AD cản ghép |
| 4 (14) | `allowed_langs vi+en`; bỏ U+00AD và ký tự vô hình | 26.645 | 25.391 / 156 / 50 / 1.048 | 3,9 | 25.551 / 27,06M | đạt |
| 5 (15) | không đổi (vòng xác nhận) | 25.471 | 24.348 / 174 / 32 / 917 | 3,6 | 24.506 / 25,84M | agent soát lại: CHƯA OK (A1 dedup mờ gộp nhầm 9 / 11 cặp cả kho; A2 prepare xoá số trơn trong bảng; A3 "Ð"; A4 `--ids-file` lọc ra 0 bản ghi) |
| 6 (16) | CLEAN_VERSION 7: nối ô bảng bằng "\n", "Ð" -> "Đ", định danh dedup theo số hiệu (NS-121), sửa `--ids-file` | 26.803 | 25.468 / 142 / 33 / 1.160 | 4,3 | 25.581 / 27,05M | số đoạn D tăng vì bảng số không còn bị xoá số trơn mà bị quality loại (đọc 6 đoạn D có chữ nhiều: cả 6 là bảng rã ô); 0 cặp mờ bị gộp (62 cặp chính xác); "Ð" trong đoạn giữ = 0 |

(Đoạn giữ và token là của stage dedup vòng 1 trong mẫu 3.000 văn bản. Ước cả kho **~160–166 triệu token Qwen3 (chưa đo)**: 480 trong 18.944 dòng có `vn_text` rỗng, 18.464 có chữ, 18.458 qua được làm sạch; dedup cả kho sẽ bớt thêm (>= 131 cặp văn bản trùng chữ y hệt). Không nhân đơn giản theo số văn bản.)

## 5. Còn lại, cố ý không sửa

(Số đo của agent soát lại trên cả kho 18.944 văn bản, 37 giây với 32 tiến trình; `clean_tcvn` không có backtracking bất thường: văn bản 10 triệu ký tự mất 3,9 giây.)

- **Phần bị cắt sau khung web (TV-D1)**: phần lớn là bản sao thân bài và khung lặp; chỉ ~29 / 335 văn bản có > 1.500 5-gram mới. Mất thật: TCVN 8243-1 (917947) mất ~17.000 ký tự phụ lục L; 918577 mất ~2,78 triệu ký tự (bản tiếng Anh sau khung).
- **Mục lục xoá chưa sạch (TV-D4)**: còn phần đuôi mục lục khi dòng đầu không khớp mẫu mục, và "Mục\nlục" xuống dòng giữa chừng không khớp tiêu đề (42 / 1.200 văn bản thử); 2 / 30 đoạn band A đọc có đuôi mục lục.
- **Chữ tách còn sót**: token có dấu gạch / xéo ("bạc-đ ồng", "dầu/m ỡ") không khớp `_TOKEN`; "lư ờng", "l ượng" (cả hai mảnh đều là âm tiết) không ghép vì luật đòi ít nhất một mảnh không phải âm tiết.
- **Dòng số trơn vẫn bị xoá ở văn bản không nhận ra bảng**: 22.642 dòng / 78.526 ký tự trên mẫu 3.000 văn bản (trước: 218.725 / 615.709); chủ yếu "-", "x", "1", "2", "3".

- **Ghép chữ tách còn sót**: đoạn giữ còn >= 5 mẫu chữ tách: 5 / 24.506 đoạn ở vòng 5 (0,02%); phần lớn là ký hiệu biến số ("l D n", "W j") chứ không phải lỗi chữ.
- **Bảng số liệu**: ô bảng rã thành dòng ngắn; đoạn thuần số bị loại, nhưng bảng xen văn bản vẫn nằm trong đoạn giữ dạng "ô một dòng". Không dựng lại bảng.
- **Đoạn tiếng Việt có dòng lặp bị loại oan** (`duplicate_lines` / `dup_lines_some`): ước ~0,25% số đoạn (2 trong 7 mẫu đọc ở vòng 4).
- **Câu mở đầu chuẩn của tiêu chuẩn** ("Các tài liệu viện dẫn sau rất cần thiết...", "Tiêu chuẩn này được chuyển đổi năm 2008...") lặp ở ~30% văn bản; là chữ thật, không xoá (nguồn không bật `cross_line_clean`).
- **Phần bị cắt sau khung web** (TV-D1): có thể mất đoạn thân bài nằm sau khung đầu tiên ở ~1,8% văn bản.
- Bản quyền TCVN chưa xác minh; contamination chưa quét (danh sách benchmark rỗng).
