# `anle`: bản án, quyết định, án lệ của Toà án nhân dân tối cao

Nguồn: cổng `anle.toaan.gov.vn`. Nhãn và metadata lấy từ bản ViLA (HF `tmquan/anle-toaan-gov-vn`, revision `d612492`), chữ lấy từ **PDF gốc tải lại** (NS-49), vì cột `markdown` của ViLA có từ bị tách dấu ("t ỉnh") ở 1.844/1.844 văn bản. Việc theo dõi: `docs/project/TASKS.md` mục F; quyết định: NS-49, NS-57.

> **Trạng thái hiện tại (2026-12-17)**: run hiện hành `anle_cpu_20261204c` (`CLEAN_VERSION` 8): 1.661 văn bản / 11.685 đoạn / 12,99M token Qwen3; đã đẩy HF (private, config `anle`) và MinIO `processed/anle/cpu/` (2026-12-04). Chưa chạy stage `content` (anle nằm trong `exempt_sources`, FW-C3), chưa quét contamination, chưa OCR GPU 137 văn bản. Số ở các mục "chính thức lần 1" (1.657 văn bản, 141 chờ OCR) là lịch sử. Raw local đã xoá 2026-12-14 (NS-105, bản MinIO `raw/anle/` còn).

## Luồng xử lý

| Bước | Code | Ghi chú |
|---|---|---|
| Tải PDF | `scripts/anle/download_pdf.py` | 1 req/s, một luồng; 1.844/1.844 file, 789 MB, 0 lỗi |
| Trích chữ | `scripts/anle/extract.py` (`vi_corpus/anle/layout.py` + bộ trích VJOL) | PyMuPDF từng trang, checkpoint `interim/anle_text/<sha256>.json`; trang scan / lớp chữ hỏng đi OCR VLM nếu bỏ `--no-ocr` |
| Kiểm kê (AL-02) | `scripts/anle/inventory.py` | ghi `processed/anle_inventory/inventory.json` |
| Làm sạch | `vi_corpus/anle/clean.py` | D3, D4, D7, lúc sinh bản ghi |
| Che PII | `vi_corpus/anle/pii.py` | D5 |
| Bản ghi | `vi_corpus/anle/records.py` | nối nhãn ViLA theo `doc_name`; meta dùng khoá `so_hieu`, `ngay_ban_hanh` để `dedup_ident` chạy |
| Pipeline chung | `scripts/run_pipeline.py --mix anle=1 --take-all --embedder none` | `PROFILES["anle"]`: nới ngưỡng như `phap_luat`, `dedup_ident`, không xoá dòng lặp liên văn bản |

## Kiểm kê PDF (AL-02, 2026-12-02)

- 1.844 file, 789 MB, 1.798 nội dung duy nhất (44 nhóm trùng byte, 90 file); 0 file cắt cụt, 0 lỗi mở; số trang khớp `num_pages` của ViLA ở mọi file.
- Số ký tự PyMuPDF / `markdown_chars` của ViLA: trung vị 0,995. Lỗi tách dấu D1 (mỗi 1.000 từ): PyMuPDF trung vị 0,0; ViLA trung vị 3,0 (1.047 văn bản > 2).
- **141 văn bản (7,8%) chờ OCR GPU** và chưa vào kho (xem "Lớp chữ hỏng" dưới đây). Máy đã dùng không có GPU: `uv run python scripts/anle/extract.py --data-root <root> --gpu G --serve --vllm-bin <vllm>` (đang có checkpoint `needs_ocr`; lệnh sẽ OCR đúng các trang đó), rồi chạy lại pipeline.

## Lớp chữ hỏng (đọc tay vòng 1-2)

Nhiều PDF của toà có font mất glyph nên lớp chữ rơi chữ: "sơ thẩm" thành "s thẩm", "phiên tòa" thành "phi n t a", quốc hiệu thành "CHỦ N VIỆT NAM". Bộ dò của VJOL không bắt hết, nên `vi_corpus/anle/defects.py` (hook `doc_defect` của `PaperLayout`) cho cả bài đi OCR khi:

1. một trang có >= 2 từ phụ âm đơn lẻ ("s", "b", "n" đứng giữa hai từ; loại "điểm b khoản", "a, b, c"), hoặc
2. cả bài có >= 2 từ chữ thường (<= 6 chữ cái) lạ trên 1.000 từ so với tập âm tiết (sau NFC; tập dựng bằng `scripts/ocr_bakeoff/build_syllables.py`, 35.042 âm tiết), hoặc
3. dòng quốc hiệu "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM" bị rơi chữ.

Cộng với tín hiệu có sẵn của VJOL (lệch dấu, rơi chữ, font hỏng), tổng 141 văn bản. Trang lẻ lệch dấu / rơi chữ còn lại bị bỏ ở lúc tạo bản ghi (`meta.defect_pages_dropped`, tổng 1 trang). Còn sót: chữ rơi lẻ tẻ (< 2 chỗ mỗi bài), chấp nhận.

## Lỗi đã biết và cách xử lý (bảng F0)

| Mã | Xử lý | Kết quả chạy chính thức `anle_full_20261202` |
|---|---|---|
| D1 tách dấu | trích lại từ PDF | 0,004 / 1.000 từ (ViLA 3,0) |
| D2 trùng | dedup chung + `dedup_ident` | 6 đoạn trùng chính xác, 0 gộp mờ / bao hàm; 0 trùng với nguồn khác (dedup toàn cục) |
| D3 private-use, ký tự font lạ | `U+F02D`, `U+F0B7` thành "-", ký tự khác bỏ, `ƣ` thành `ư`, `Ð` thành `Đ`; NFC | 0 ký tự private-use |
| D4 ngắt dòng, số trang, đầu / chân trang | bỏ số trang ở rìa trang, đầu / chân trang lặp >= 3 trang; ghép dòng thành đoạn, tách ở mục (1., 1.1., a), -) và tiêu đề chữ hoa | 0 dòng số trang; đọc mẫu 40 đoạn thấy đúng |
| D5 PII | che số điện thoại, giấy tờ (CMND 9-18 số, CCCD, hộ chiếu, GPLX), tài khoản, biển số, email | 547 điện thoại, 780 biển số, 500 tài khoản, 155 giấy tờ; còn 37 chuỗi 10 số bắt đầu 0, đã xem: đều là mã số doanh nghiệp / thuế (giữ có chủ ý) |
| D6 scan / hỏng font | OCR cascade có sẵn + `defects.py` | 141 văn bản chờ GPU |
| D7 khuôn bản án | cắt quốc hiệu / tiêu ngữ / "NHÂN DANH NƯỚC", khối "Nơi nhận" + chữ ký (cả khối giữa văn bản, dạng dính dòng) | còn 1 chỗ "Nơi nhận" trong 1.657 văn bản (khối dài hơn 45 dòng), chấp nhận |
| D8 nhãn thiếu | giữ làm metadata, không lọc cứng | 7 văn bản thiếu `category`; `meta.labels_found` |
| D9 dài | `chunk.py` cắt theo token Qwen3 | 1.657 văn bản thành 11.697 đoạn |
| D10 trùng nguồn khác | `dedup_global.py` | 0 |
| D11 bảng, phụ lục | đọc mẫu: không có bảng dạng cột trong chữ trích | chấp nhận |
| D12 quyền | `rights_status=open`; kiểm điều khoản cổng trước khi đẩy HF công khai | |
| D13 (mới) lớp chữ rơi chữ | xem mục trên | |
| D14 (mới) NFD, `ƣ`, `Ð` | NFC + `CHAR_FIX` | |

## Kết quả chạy chính thức (CPU, `--embedder none`)

Run `anle_full_20261202`, global verdict áp dụng: **1.657 văn bản, 11.697 đoạn, giữ 11.691 (band A 11.620 / B 74 / C 3), 12,97M token Qwen3, 1.663 đoạn CPT (không còn tạo, push rule 2026-12-04), lineage 100%**. 141 văn bản chờ OCR sẽ thêm khoảng 8% nữa.

## Nhật ký vòng (F1)

| Vòng | Thay đổi | Đoạn | Kết luận |
|---|---|---|---|
| 1 (`anle_it1`) | bản đầu | 12.274 giữ, 13,6M token | lỗi mới: "Nơi nhận" dính chữ ký / có dấu *, quốc hiệu dính hai cột, `NƯỚC` lẻ, chữ rơi lẻ (D13), NFD / `ƣ` (D14), CMND 18 số |
| 2-3 | sửa clean; dựng tập âm tiết; hook `doc_defect` | 11.801 | 125 văn bản chờ OCR; còn quốc hiệu rơi chữ |
| 4-5 | `Nơi nhận` giữa văn bản, dính dòng; CMND 18 số | 11.764 | còn quốc hiệu "VỆT NAM", "CHỦ N VIỆT" |
| 6 + chính thức | tín hiệu quốc hiệu hỏng | 11.691 | không còn lỗi mới trong mẫu đọc; D1 0,004, 0 private-use, 0 số trang |
| 7 (rà soát code; sau đó chạy lại trên dữ liệu thật ở run `anle_full_20261204`, `CLEAN_VERSION` 8, xem mục dưới) | `CLEAN_VERSION` 7, `anle-defect-v4`: quốc hiệu chỉ xoá khi viết hoa (trước đó 24 chỗ "nước Cộng hòa xã hội chủ nghĩa Việt Nam" trong thân văn bản bị xoá giữa câu); khối chữ ký chữ hoa ("CÁC THẨM PHÁN", "TM.HỘI ĐỒNG ...") cũng bị cắt khi không có hoặc còn sót cạnh "Nơi nhận" (bài còn sót ở cuối: 103 xuống 3); "Điều N" không tách đoạn giữa câu; PII: số tiền sau "tài khoản" không còn bị che thành số tài khoản (95 / 499 chỗ), biển số "24B1 - 738.55" (gạch có khoảng trắng) bị che (233 chỗ lọt), "08LC-2021" giữ; bộ dò rơi chữ không tính chữ cái điểm sau "và / hoặc" ("điểm a và g khoản 1": 4 bài sạch bị đẩy đi OCR) | số đo bằng cách chạy hàm làm sạch trong bộ nhớ trên checkpoint hiện có; cần chạy lại extract (checkpoint `anle-defect-v4` bị làm lại) + pipeline để có số chính thức | |

Đọc tay: 8 đầu văn bản, 10 cuối văn bản, 12 + 8 đoạn band B / C, 30 đoạn band A ngẫu nhiên, 40 ngữ cảnh che PII, 24 ngữ cảnh "Nơi nhận", 14 ngữ cảnh số 10 chữ số: ít hơn 40 mỗi nhóm theo tiêu chí gốc, đủ để loại hết các lớp lỗi thấy được; vòng đọc hai người vẫn nên làm khi có OCR GPU xong (xem dưới).

## Còn lại

1. OCR GPU 141 văn bản rồi chạy lại extract + pipeline (không cần sửa code).
2. Quét contamination với benchmark luật (AL-14) và 3 án lệ mới (AL-15): chưa làm. **Đã đẩy bản CPU lên HF và MinIO 2026-12-04** (xem mục dưới).
3. Đọc tay lại sau khi có văn bản OCR (chữ OCR có lỗi kiểu khác lớp chữ).

## Chạy chính thức lần 2 (2026-12-04, sau rà soát bằng agent con, CLEAN_VERSION 8)

Run `anle_full_20261204`, global verdict áp dụng: **1.661 văn bản, 11.691 đoạn, giữ 11.685 (A 11.617 / B 72 / C 2), lineage 100%, 0 đoạn trùng với nguồn khác, 137 văn bản chờ OCR GPU** (số liệu lần 1 ở trên là trước rà soát). Sửa thêm: số điện thoại nối bằng "/" hoặc "-" đều bị che; số đăng ký hộ kinh doanh / giấy chứng nhận không bị che như biển số; `doc_ident` nhận thêm `meta.ident_scope` (băm của toà + loại bản án, chỉ `anle` đặt) vì 17/29 nhóm cùng số + ngày là khác toà; các nguồn khác không có khoá này nên ident không đổi.

## Có cần GPU không

- **Chạy được hoàn toàn trên CPU:** trích chữ từ lớp chữ PDF (`--no-ocr`), làm sạch, che PII, pipeline (`--embedder none`), dedup, CPT segment. Chạy lần 2 mất khoảng 10 phút trên máy 256 nhân.
- **Cần GPU chỉ cho 137 văn bản (7,6%)** có lớp chữ hỏng: OCR bằng Qwen3-VL-8B qua vLLM (`--gpu G --serve --vllm-bin <vllm>`, 1 GPU A100 là đủ, khoảng 1.400 trang, vài chục phút). Không làm bước này thì pipeline vẫn chạy, chỉ thiếu 137 văn bản đó.
- Không cần GPU nếu không dùng embedding / bản đồ cụm (`--embedder none`).

## Đã đẩy HF / MinIO (2026-12-04, bản CPU, run `anle_cpu_20261204c`)

- Quy tắc của chủ dự án (2026-12-04): **chỉ đẩy data thuần ngay sau bước dedup** (sau này có bước lọc nội dung nhạy cảm thì đẩy ngay sau bước đó); không `cpt_segments`. **MinIO chỉ data thuần** (không README / report / audit / manifest); **HF luôn có `README_<nguồn>.md`** và README repo.
- HF `vi-corpus-etl/vi-scientific-corpus` (private): `data/anle/train-00000-of-00001.parquet` (11.685 đoạn / 1.661 văn bản / 12.988.851 token) + `README_anle.md` + README repo đã vá (config `anle`). Đã gỡ `cpt_segments_anle`; cũng gỡ mọi `data/cpt_segments*/` của nguồn khác và config tương ứng trong YAML README (theo yêu cầu).
- MinIO `datacrawl/processed/anle/cpu/export/data/anle/train-00000-of-00001.parquet` (quy ước `processed/<nguồn>/cpu/`, MN-06), `rclone check` khớp.
- Code: `scripts/hf/export_anle.py` + `scripts/hf/upload_anle.py` (chỉ parquet clean).
- Chưa quét contamination, chưa kiểm điều khoản cổng (D12), chưa có 137 văn bản chờ OCR GPU: giữ ở repo private.
