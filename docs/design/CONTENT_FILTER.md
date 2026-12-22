# Bước `content`: lọc dữ liệu rác và nhạy cảm (ý tưởng chính)

Ngày 2026-12-11 (cập nhật trạng thái 2026-12-17). **Chủ dự án đã đồng ý cách làm (NS-91); tầng mô hình (mục 3) chưa viết code.** Còn 2 điểm chưa chốt (mục 6). Liên quan: K-34, K-35, FW-09, FW-10. **2026-12-22:** phân tích tổng quan cho tầng mô hình (danh mục mở rộng, nhãn loại × mức độ, vòng lặp chọn mô hình theo thang bậc, 8 điểm chờ chốt): [`CONTENT_MODEL_TONG_QUAN.html`](CONTENT_MODEL_TONG_QUAN.html) (NS-129).

**Trạng thái thực tế 2026-12-17:** chỉ có **tầng 1 luật** (`vi_corpus/pipeline/content.py`, `configs/content/keywords.json`: mật độ cụm từ cờ bạc / người lớn, ra file `05b_content.parquet`, reason `content_gambling` / `content_adult`; thêm lớp lọc rác web `configs/content/web_junk_fineweb2.json` + `vi_corpus/fineweb2/junk.py` cho nguồn web, `vi_corpus/hplt2/doorway.py` cho trang spam của HPLT). Tầng này đã chạy trong lần chạy cả kho của `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi` (hplt2: `content` loại 5,63 triệu đoạn trên 120,81 triệu, 4,7%). SEA và các nguồn đã giao trước 2026-12-08 chưa qua `content`. Chưa có: mô hình nhỏ, nhãn LLM, lọc thù ghét / quảng cáo bằng mô hình, kiểm 1 triệu đoạn. Chi tiết tầng 1: `docs/design/PIPELINE.md` mục 10.

**Đề xuất ngắn gọn:** cho một LLM chấm khoảng 150.000 đoạn mẫu, dùng các nhãn đó dạy một mô hình nhỏ (kiểu BERT), rồi mô hình nhỏ chấm cả kho. Các luật từ khoá đang có vẫn giữ.

## 1. Bỏ cái gì

| Loại | Ví dụ | Bắt bằng | Xử lý |
|---|---|---|---|
| Cờ bạc | nhà cái, soi kèo | luật (đã có) + mô hình | bỏ |
| Người lớn | truyện, phim khiêu dâm | luật (đã có) + mô hình | bỏ |
| Quảng cáo / SEO | trang bán hàng, mọi bài PR, rao vặt | mô hình | bỏ hết |
| Trang rỗng nội dung | menu, trang tag, danh sách link | mô hình | bỏ |
| Chữ vô nghĩa | bài máy "xào" từ, chữ giả, spam tự sinh | luật (đã có) + mô hình | bỏ |
| Thù ghét / chửi bới | công kích cá nhân, nhóm người | mô hình | bỏ (NS-94) |
| Thông tin cá nhân | số điện thoại, email, số CCCD | **chỉ luật** | che, không bỏ cả đoạn |
| Chính trị nhạy cảm | | **chủ dự án quyết** (mục 6) | |

Bài **nói về** một chủ đề (tin công an phá sòng bạc, bài y học về tình dục) phải được giữ. Chỉ bỏ bài **quảng bá** hoặc phục vụ nó.

**Những thứ mô hình phân loại khó bắt:**
- **Chắp đoạn** (bài y tế, cuối bài dính tin bóng đá; đọc tay SEA-LION-Pile v1 thấy khoảng một nửa trong 18 bài). Nhìn tổng thể đoạn vẫn "bình thường". Cần tín hiệu riêng, ví dụ so độ giống chủ đề giữa các phần liền nhau rồi cắt phần lạc. Ý này **chưa thử**; nên đo tỷ lệ trên mẫu lớn trước rồi mới làm.
- **Xào nhẹ** (chỉ vài từ bị thay). Luật bắt được bài xào nặng. Đo perplexity đã thử và không tách được (NS-54). Mô hình mới có thể bắt thêm một phần, không nên hứa trước.
- Thông tin sai nhưng viết trôi chảy: không bắt được.

## 2. Ba cách làm

Giả định: 100–250 tỷ token, khoảng 140–350 triệu đoạn (SEA đang là ~718 token/đoạn). Máy 4 GPU A100.
**Mọi tốc độ dưới đây là ước tính, chưa đo.**

| Cách | Phép tính | Giờ GPU | Trên 4 GPU | Ưu / nhược |
|---|---|---|---|---|
| A. LLM cỡ 8B đọc tất cả | (100–250 tỷ) ÷ 15.000 token/giây ÷ 3600 | ~1.900–4.600 | 19–48 ngày | Hiểu ngữ cảnh tốt nhất; quá đắt, đổi tiêu chí là chạy lại cả tháng |
| **B. Mô hình nhỏ kiểu BERT, học từ nhãn LLM** | (100–250 tỷ) ÷ 300.000 token/giây ÷ 3600 | **~90–230** | **1–2,5 ngày** | Đủ hiểu ngữ cảnh, rẻ; phải tốn công làm nhãn |
| C. fastText (CPU) | đếm từ, không cần GPU | 0 | dưới 1 ngày CPU | Rẻ nhất; hay nhầm "bài nói về cờ bạc" với "trang cờ bạc" |

- Biến thể của C: embedding `Qwen3-Embedding-0.6B` + một lớp phân loại (dự án đã làm cho FinePDFs). Giả định 100.000 token/giây: ~280–700 giờ GPU, đắt hơn B.
- Tốc độ của B được đối chiếu với FineWeb-Edu: 15.000 tỷ token hết 6.000 giờ H100 (~700.000 token/giây); A100 tạm tính bằng một nửa.
- Người khác làm giống B / C: **FineWeb-Edu** (LLM chấm ~450.000 trang, dạy mô hình nhỏ), **DCLM** (fastText), **Nemotron-CC** (gộp fastText với hai bộ phân loại nhỏ). Họ lọc theo *chất lượng* tiếng Anh; ta áp cùng cách cho *loại rác* tiếng Việt.

## 3. Đề xuất: cách B

```
parquet sau dedup (kể cả bản đã giao trên MinIO; chỉ cần cột doc_id, text)
        |
 [1] Luật đang có (CPU): từ khoá cờ bạc/người lớn, chữ xào, chữ giả, URL spam
        |
 [2] Mô hình nhỏ (GPU): cho mỗi đoạn một điểm 0..1 theo từng loại
        |
 file phụ: doc_id + điểm      <- giữ lại, đổi ngưỡng không phải chạy lại GPU
        |
 [3] Áp ngưỡng theo nguồn  ->  parquet sạch mới
        |
 [4] Đọc tay mẫu bị bỏ và mẫu được giữ
```

**Bước làm:**
1. **Làm nhãn.** Lấy ~150.000 đoạn từ các nguồn web: một nửa ngẫu nhiên, một nửa là đoạn nghi ngờ (dính từ khoá, điểm chất lượng thấp) để đủ ví dụ rác. LLM `Qwen3-30B-A3B` (Apache 2.0, đã dùng ở FinePDFs, dùng lại được code chạy 4 GPU) gán nhãn, được chọn nhiều loại. Ước ~5–20 giờ GPU.
2. **Kiểm LLM trước khi tin.** Người đọc tay 300–500 đoạn. LLM khớp dưới 90% thì sửa câu hướng dẫn rồi chấm lại.
3. **Huấn luyện** `jhu-clsp/mmBERT-base` (giấy phép MIT, có dữ liệu tiếng Việt, đọc được tới 8.192 token nên thấy cả đuôi đoạn). Dự phòng: `xlm-roberta-base` (MIT, có tiếng Việt, chỉ 512 token). Ước vài giờ GPU.
4. **Chọn ngưỡng riêng cho từng loại**, sao cho trong số đoạn bị bỏ có ít nhất 95% bỏ đúng (thà sót còn hơn bỏ nhầm).
5. **Chạy thử 1 triệu đoạn**, đo tốc độ thật và tỷ lệ bị bỏ, báo chủ dự án, rồi mới chạy cả kho.

**Đo bằng đọc mẫu** (NS-94): agent đọc 1.000–5.000 đoạn ngẫu nhiên, người đọc 100 đoạn bị bỏ.
- Đoạn **bị bỏ** → tỷ lệ bỏ đúng (precision).
- Đoạn **được giữ** → tỷ lệ rác còn sót.
- Rác bắt được (recall) ≈ số bỏ đúng ÷ (số bỏ đúng + số rác còn sót ước cho cả phần giữ).
- Mẫu cỡ này sai số vài phần trăm; loại hiếm thì sai số lớn hơn.

## 4. Áp theo nguồn

| Nguồn | Lọc gì |
|---|---|
| Web: SEA-LION-Pile v1, SEA-PILE v2, FineWeb-2, FineWeb2-HQ, HPLT 3.0, Viettel curated | tất cả các loại |
| Báo: BKAI, tmnam20, binhvq | cờ bạc, người lớn, quảng cáo, trang rỗng, chữ vô nghĩa (không lọc thù ghét: báo thường trích lại lời) |
| Tuyển chọn: luật, bản án, văn kiện, bài báo khoa học, giáo trình, sách, wiki, hội thoại SEA-Instruct, FinePDFs | miễn như hiện nay (FW-C3); chỉ che thông tin cá nhân khi cần |

Lý do miễn: đã đo, bản án về tội đánh bạc bị bộ lọc coi là trang cờ bạc.

## 5. Mô hình đã xét nhưng không chọn làm chính

- **PhoBERT-v2**: giấy phép AGPL-3.0, chỉ đọc 256 token, phải tách từ tiếng Việt trước (rất tốn ở quy mô này).
- **ViDeBERTa**: chưa xác minh được giấy phép.
- **Qwen3Guard** (0.6B / 4B / 8B, Apache 2.0, 119 ngôn ngữ): làm để kiểm duyệt hội thoại, không có nhãn quảng cáo / SEO / chữ xào; trang giới thiệu không nêu riêng chất lượng tiếng Việt. Có thể dùng làm ý kiến thứ hai khi làm nhãn người lớn / thù ghét.
- **Llama Guard 3 / 4**: danh sách ngôn ngữ hỗ trợ tìm được không có tiếng Việt.

## 6. Quyết định của chủ dự án (2026-12-11, NS-91)

**Đã chốt:**
- **Quảng cáo / SEO**: bỏ hết, kể cả bài PR còn có thông tin thật (NS-93). Tin tức chỉ nhắc tới sản phẩm / doanh nghiệp thì giữ.
- **Thù ghét, chửi bới**: bỏ luôn (NS-94, thay cách "gắn cờ trước" của NS-91).
- **Kiểm khi chạy thử 1 triệu đoạn** (NS-94): agent đọc 1.000–5.000 đoạn ngẫu nhiên (cả bị bỏ và được giữ), người đọc 100 đoạn bị bỏ.

**Cần chốt:**
1. **Chính trị nhạy cảm**: có lọc không? Nếu có, định nghĩa là gì và vài ví dụ bỏ / giữ? Gợi ý: bản đầu **không tự động bỏ**, vì kho có nhiều sách và văn kiện chính trị hợp lệ, ranh giới phải do chủ dự án đặt.
2. **Có dành được 1–2,5 ngày của 4 GPU không?** Nếu không thì dùng cách C (CPU), chấp nhận nhầm nhiều hơn.

## Tham khảo

[FineWeb (bài báo)](https://arxiv.org/pdf/2406.17557) · [FineWeb-Edu classifier](https://huggingface.co/HuggingFaceFW/fineweb-edu-classifier) · [DCLM](https://arxiv.org/html/2406.11794v4) · [Nemotron-CC](https://arxiv.org/html/2412.02595v1) · [mmBERT](https://arxiv.org/html/2509.06888v1) · [XLM-R](https://huggingface.co/FacebookAI/xlm-roberta-base) · [PhoBERT-v2](https://huggingface.co/vinai/phobert-base-v2) · [Qwen3Guard](https://huggingface.co/Qwen/Qwen3Guard-Gen-0.6B) · [Qwen3-30B-A3B](https://huggingface.co/Qwen/Qwen3-30B-A3B)
