# stbook: quy trình làm lại OCR khi có GPU

**Đọc file này trước khi làm bất cứ việc gì liên quan OCR stbook.** Chủ dự án duyệt hướng này ngày 2026-12-08 (SB-08 trong `docs/project/DECISION_LOG.md`).
Mục tiêu của chủ dự án: dữ liệu thật sạch, xử lý triệt để.

> **Trạng thái 2026-12-17**: OCR lại **chưa làm** (chưa có GPU cho việc này; bản OCR cũ 701/744 cuốn, 366.089 trang vẫn là bản dùng). Phần CPU đã xong: vòng bỏ chú thích cuối trang (SB-10, SB-12..SB-14; `CLEAN_VERSION` 18, `LAYOUT_VERSION` 5, bố cục dựng bằng `scripts/stbook/build_layout.py` cho cả 701 cuốn; `docs/project/TASKS.md` mục M). Pipeline chạy được theo phần: `make pipeline-cpu ROOT=data SOURCES=stbook SHARDS=16 JOBS=16` (`--shard` hỗ trợ stbook từ 2026-12-09, TASKS.md M5), đo thử 2 phần, **cả kho chưa chạy, chưa giao MinIO / HF**. `raw/stbook` local đã xoá 2026-12-14 (NS-105, còn trên MinIO `raw/stbook/`; OCR cũ ở `interim/` giữ). Token thô tiếng Việt 167,4M.

## 1. Vì sao làm lại

Bản OCR hiện có (Qwen3-VL-8B theo chuỗi O-20, 701 cuốn / 366.089 trang, `data/interim/stbook_ocr/`) còn các lỗi mà bước làm sạch trên CPU không sửa hết:

| Lỗi | Chi tiết | Số đo (2026-12-08) |
|---|---|---|
| VLM bịa chữ | Trang chụp bản thảo viết tay ra văn tiếng Việt trôi chảy không có trong sách; tầng chất lượng không bắt được | đã bỏ 170 trang có chú thích bản chụp; tỷ lệ trên các trang khác **chưa biết** |
| Bảng mất cấu trúc | Chỉ lưu chữ trơn, mỗi ô một dòng (`text_md` chưa được lưu ở lượt chạy 2026-10-16..18) | khoảng 4.800 trang giống bảng (ước lượng thô) |
| Chú thích không có nhãn | Đuôi chú thích nối trang không có số, chen vào giữa câu thân bài | chưa đếm được chính xác |
| Logo "ST" đè chữ | Logo nhà xuất bản đóng đè lên dòng cuối; chữ bị che **không đọc lại được** | khoảng 78 chỗ |
| Chưa OCR | 43 cuốn (15.060 trang) | |

## 2. Quy trình

Nguyên tắc: **lặp trên một bộ trang mẫu cố định, không chạy cả kho mỗi vòng.**

1. **Bộ trang mẫu (CPU)** — `scripts/stbook/select_ocr_pilot.py` → `data/processed/ocr_stbook_pilot/` (478 trang, seed 42; một số tầng không đủ chỉ tiêu vì mỗi sách chỉ góp tối đa 4 trang): `pages.jsonl`, `pages/`, `current_text/` (chữ OCR hiện tại để so), `selection.json`. Cờ `flags` của mỗi trang là tầng của nó. Tầng `random` (150 trang) dùng để ước lượng tỷ lệ lỗi cả kho.
2. **Chạy các mô hình ứng viên trên bộ đó (GPU)**:
   ```bash
   source /home/jovyan/dinh/env.sh
   uv run --no-sync python scripts/ocr_bakeoff/run_engine.py --data-root data --bakeoff-dir data/processed/ocr_stbook_pilot \
       --engine qwen3vl_8b_mt4k --gpu 0 --serve --vllm-bin <vllm>
   ```
   Ứng viên (thêm mục mới vào `configs/ocr_bakeoff/engines.json`):
   - `qwen3vl_8b_mt4k` như hiện tại (đối chứng);
   - Qwen3-VL với lời nhắc yêu cầu đánh dấu chú thích, tiêu đề chạy, bảng, hình;
   - `dots_ocr` / `dots.mocr` (trả nhãn từng vùng). Lần so trước thua: hay bỏ sót cả khối chữ, recall ký tự đặc biệt 89,5% so với 95%, cắt cụt 1,12%, giấy phép trọng số riêng (O-04: đọc kỹ và báo chủ dự án trước khi dùng);
   - mô hình mới hơn có tại thời điểm đó (kiểm giấy phép trước).
3. **Soát tay như vòng CPU đã làm**: Claude mở ảnh trang, so với đầu ra từng mô hình (bịa chữ, sót khối, bảng, chú thích, dấu tiếng Việt), sửa lời nhắc / cấu hình / hậu xử lý, chạy lại, lặp tới khi đạt.
4. **Xác nhận trên bộ mới** (seed khác, `--out` khác) để chắc rằng các sửa đổi không chỉ đúng riêng bộ đã lặp.
5. **Chốt với chủ dự án**: mô hình nào, hoặc giữ OCR cũ nếu không mô hình nào hơn rõ.
6. **Chạy cả kho một lần** (mô hình hiện tại khoảng 16 giờ trên 4 GPU, O-22), gồm cả 43 cuốn còn thiếu. **Không ghi đè bản cũ**: `ocr_vlm.py` hiện bỏ qua sách đã xong, nên trước khi chạy phải thêm cách ghi sang thư mục mới. Lần này giữ đầu ra gốc (`text_md`).
7. **Chạy lại vòng làm sạch CPU** (`vi_corpus/stbook/clean.py`, tăng `CLEAN_VERSION`; mẫu vài nghìn đoạn, soát tay, sửa, lặp) rồi mới chạy cả kho qua pipeline.

## 3. Chống bịa chữ

Đổi mô hình chưa chắc hết bịa. Cần **đối chiếu với một bộ OCR thứ hai** (ví dụ Paddle detect + VietOCR, chạy được trên CPU, tốc độ chưa đo) ở trang nghi ngờ (gần trang chụp bản thảo, trang chạy lại `rp110`, bộ sách toàn tập có bản chụp): hai bên lệch nhau nhiều thì bỏ trang. Đo tỷ lệ bịa trên tầng `random` trước để biết phải đối chiếu rộng đến đâu.

## 4. Tiêu chí đạt (đề xuất của Claude, chủ dự án chưa duyệt)

Trên bộ mẫu: không trang nào bịa chữ ở tầng `random`; không bỏ sót khối chữ; tách được chú thích và tiêu đề chạy; bảng giữ được hàng / cột. Hỏi chủ dự án khi bắt đầu bước 2.

## 5. Việc còn chờ quyết định

- Chú thích cuối trang: **đã chốt bỏ** (SB-10) và **đã làm trên CPU** (`docs/project/TASKS.md` mục M): gạch ngăn chú thích dò trên ảnh trang, không phụ thuộc mô hình OCR. OCR lại thì chạy lại `scripts/stbook/build_layout.py` (bố cục chỉ phụ thuộc PDF). Còn sót chủ yếu ở đuôi chú thích nối trang không có dấu: mô hình đánh dấu được chú thích sẽ giải quyết được phần này.
- SB-05 (bỏ trang chữ rác của OCR dự phòng, đang bật trong ingest): chủ dự án để sau, quyết khi làm lại OCR. Luật `odd_words` (SB-06) đã duyệt áp dụng (SB-11).
