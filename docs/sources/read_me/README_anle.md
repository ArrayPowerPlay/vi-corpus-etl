# anle: bản án và án lệ (Tòa án nhân dân tối cao)

Config `anle`: đoạn văn bản sạch ngay sau bước dedup (1.661 văn bản, 11.685 đoạn, khoảng 12,99M token Qwen3), metadata làm phẳng.

**Nguồn**: cổng `anle.toaan.gov.vn`. Nhãn (loại án, cấp xét xử, toà, án lệ) lấy từ bản ViLA (HF `tmquan/anle-toaan-gov-vn`, revision `d612492`). **Chữ được trích lại từ PDF gốc** (lớp chữ PDF, không OCR), vì cột `markdown` của ViLA có từ bị tách dấu.

**Xử lý** (pipeline chung `vi-corpus-etl`, run `anle_cpu_20261204c`, chỉ CPU): trích chữ, làm sạch (quốc hiệu, "Nơi nhận", chữ ký, số trang), che thông tin cá nhân (số điện thoại, CMND/CCCD, biển số, tài khoản), chia đoạn theo token Qwen3, nhận diện ngôn ngữ, chấm chất lượng (band A/B/C), dedup exact + fuzzy theo định danh (số hiệu, ngày, toà), dedup toàn cục với các nguồn khác (0 đoạn trùng).

**Hạn chế**
- 137 văn bản (khoảng 7,6%) có lớp chữ PDF hỏng nên **chưa có** trong dữ liệu, chờ OCR GPU.
- Chưa quét contamination với benchmark luật; chưa lọc nội dung nhạy cảm.
- Chưa kiểm điều khoản sử dụng của cổng trước khi công khai; repo đang private.
- Che PII dựa trên quy tắc, có thể còn sót.

Cột metadata: `doc_name`, `so_hieu`, `ngay_ban_hanh`, `year`, `category`, `instance_level`, `court`, `court_level`, `is_precedent`, `precedent_number`, `label_confidence`, `pages`, `pdf_sha256`, `lineage_url`, `pdf_url` (mọi cột là chuỗi). `quality_band` A là tốt nhất.
