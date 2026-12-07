# Pipeline ETL của giáo trình đại học (`giao_trinh`)

![Pipeline ETL giáo trình](https://huggingface.co/datasets/vi-corpus-etl/vi-scientific-corpus/resolve/main/assets/giao_trinh_pipeline.png)

*Màu khối: xanh xám = đầu vào / số đo, xanh lá = bước xử lý, vàng = rẽ nhánh, đỏ = loại, xanh dương = đầu ra.*

Tài liệu này mô tả đường đi từ tệp giáo trình thô tới config `giao_trinh` của kho. Phần dưới đi theo số thứ tự các bước. Cách dùng dữ liệu, mô tả cột chung và bản quyền nằm ở [README.md](README.md); pipeline của hai nguồn bài báo (VJOL, VISTA) nằm ở [README_vista_vjol.md](README_vista_vjol.md). Giáo trình dùng **cùng pipeline chung** từ bước 6 trở đi; khác biệt chủ yếu ở bước trích chữ và làm sạch ở mức tài liệu.

> **Bản sau OCR GPU (2026-12-07).** Mọi trang scan và trang có lớp chữ hỏng do font đã được OCR bằng chuỗi VLM trên 4×A100 (bước 2–3), chữ `ñ` thay cho `đ` đã được sửa ở bước chuẩn hoá. Bản này **thay thế bản v0 chỉ lớp chữ** (run `giao_trinh_full_20261120`, 38.618 đoạn / 44,3 triệu token): số dòng, id đoạn và số token đều khác. Số liệu dưới đây là của run `giao_trinh_full_20261207`. Ngưỡng chất lượng vẫn là bản đầu chưa tinh chỉnh, chưa che thông tin cá nhân và chưa khử trùng lặp với VJOL / VISTA (xem "Những gì chưa làm").

## Tổng quan

- **Đầu vào**: thư mục "Tổng hợp giáo trình Đại học" trên Google Drive, 16 thư mục ngành (14 ngành có dữ liệu trong kho), khoảng 1,7 nghìn tệp, chủ yếu PDF, ngoài ra pptx, ppt, docx, djvu. Hầu hết là lối tắt tới tệp do nhiều người chia sẻ. Tệp được sao về máy bằng `rclone` rồi chỉ được **xử lý**. Sách tiếng Anh được **giữ** (chủ dự án quyết định).
- **Khác VJOL / VISTA**: sách và slide dài hàng trăm trang, không có metadata từng tài liệu (không có tiêu đề, năm, DOI). Chỉ có `nganh` và `mon` lấy từ cấu trúc thư mục `<ngành>/<môn>/<tệp>`.
- **Nguyên tắc**: mỗi trang đọc tối đa hai lần. Lần 1 (CPU) đọc mọi trang; lần 2 (OCR bằng mô hình thị giác-ngôn ngữ, GPU) chỉ đọc trang scan hoặc trang có lớp chữ không đáng tin.
- **Ba giai đoạn**: bước 1–3 trích chữ (tốn nhất, làm một lần, lưu checkpoint theo sha256 của tệp); bước 4–5 dựng bản ghi và làm sạch ở mức tài liệu (làm lúc đọc checkpoint, không lưu xuống đĩa); bước 6–10 pipeline chung (chuẩn hoá, ngôn ngữ, chất lượng, khử trùng lặp, xuất kết quả).
- **Không chạy theo phần**: toàn bộ giáo trình vừa trong một lần chạy trên một máy (khoảng 16 phút, RAM đỉnh 23,3 GB), nên không chia 128 phần như VJOL / VISTA.

Phễu của bản này:

| Bước | Số lượng |
|---|---|
| tệp đã trích chữ | 1.663 (1 PDF cắt cụt bị loại) |
| bản ghi (tài liệu có chữ) | 1.662 |
| đoạn sau khi cắt | 58.742 |
| bị loại do chất lượng (band D) | 2.495 |
| bị loại do trùng lặp | 1.597 |
| **đoạn giữ lại** | **54.650** (93,0%) của 1.569 tài liệu |

## 1. Kiểm kê và trích lớp chữ

Mỗi tệp được định danh bằng sha256; tệp trùng nội dung được gom lại (một checkpoint giữ mọi đường dẫn). Cách đọc theo định dạng:

| Định dạng | Cách đọc |
|---|---|
| PDF | PyMuPDF, từng trang |
| pptx, ppt | chuyển bằng LibreOffice (nếu cần) rồi đọc từng slide |
| docx | đọc từng đoạn văn |
| djvu | công cụ `djvulibre`, từng trang |

Mỗi trang được gán `method`:

| `method` | Ý nghĩa | Số trang |
|---|---|---:|
| `text` | có lớp chữ dùng được | 129.099 |
| `tcvn3` | font tiếng Việt đời cũ (TCVN3 / `.Vn*`), đã đổi sang Unicode | (gộp trong `text`) |
| `ocr_vlm` | trang scan hoặc lớp chữ không đáng tin, đã OCR ở bước 3 | 53.563 |
| `empty` | trang trắng | 294 |
| `pptx` / `djvu` / `docx` | slide, trang djvu, tệp Word | 3.319 / 820 / 1 |

Việc đổi TCVN3 được quyết **theo từng trang**: chỉ đổi khi trang có bằng chứng đó là TCVN3 (một font `.Vn*` không đủ để đổi cả cuốn). Một PDF bị cắt cụt bởi tiến trình tải bị ngắt được nhận ra và loại khỏi kho. Kết quả ghi thành checkpoint JSON `interim/giao_trinh_text/<sha256>.json`, nhiều tiến trình chia việc bằng khoá tệp nên bị ngắt giữa chừng thì chạy lại chỉ làm phần còn thiếu. **Không còn trang nào chờ OCR.**

## 2. Dò trang có chữ hỏng do font

Giống VJOL, nhiều PDF có lớp chữ trông giống tiếng Việt nhưng sai (font nhúng ánh xạ sai mã). Bộ dò dùng chung với VJOL (`garbled.py`) được chỉnh ngưỡng riêng cho giáo trình bằng cách OCR lại và so độ trùng từ (mẫu 750 rồi 920 trang), vì ngưỡng của VJOL báo nhầm nhiều trên sách tiếng Anh, mã nguồn và công thức. Giáo trình có thêm hai tín hiệu riêng: **từ có dấu nằm ngoài tập âm tiết tiếng Việt** (≥ 3% trên trang tiếng Việt, bắt lớp chữ của phần mềm OCR đời cũ như "dáiih ciâii", "cỏc trờn liờn") và **ký tự lạ** (≥ 5 ký tự vùng riêng, rác font toán, ký tự chưa gán mã hoặc U+FFFD). Khi ≥ 30% trang chữ của một cuốn bị nghi thì OCR cả cuốn.

Trang đi OCR theo lý do:

| Lý do OCR | Số trang |
|---|---:|
| scan thuần (không có lớp chữ) | 35.663 |
| `garbled_text_layer`: lớp chữ sai dấu, từ ngoài từ điển, ký tự lạ | 8.507 |
| `hidden_scan`: trang ảnh phủ kín, lớp chữ chỉ là watermark kiểu "CuuDuongThanCong.com" | 7.145 |
| `garbled_doc`: ≥ 30% trang chữ của cuốn bị nghi nên OCR cả cuốn | 1.769 |
| `forced_doc`: cuốn có dấu rời kiểu TeX ("C´ac h.ê thô´ng") | 479 |
| **cộng** | **53.563** |

Kiểm lại sau OCR: trong 4.340 trang được đưa đi OCR nhờ hai tín hiệu riêng của giáo trình, 93,7% không còn tín hiệu lỗi nào trên chữ OCR (phần còn lại chủ yếu là tên riêng, từ mượn, công thức).

## 3. OCR chuỗi VLM (GPU)

Thiết kế giống VJOL / VISTA: trang đi qua một chuỗi engine, mỗi bước có "guard" bắt trang hỏng hẳn (cắt cụt, rỗng, lặp vô hạn, chèn ảnh base64, chữ tiếng Anh meta):

1. **Qwen3-VL-8B** chạy bằng vLLM (mỗi GPU một server), `temperature 0`, prompt chép nguyên văn, công thức ra LaTeX thô, bảng ra từng ô.
2. Trang bị guard báo chạy lại với `repetition_penalty 1,10`.
3. Vẫn lỗi thì dùng PaddleOCR (tìm dòng) + VietOCR (đọc dòng).
4. Vẫn lỗi thì bỏ trang (`flagged`, văn bản bị loại được giữ riêng để kiểm tra, không dùng).

Trang nghi bị xoay được thử xoay lại trước khi OCR. Mỗi trang đã OCR được lưu cache, nên một cuốn scan dài bị ngắt giữa chừng không phải làm lại từ trang 1.

Kết quả (hai lượt trên 4×A100, 2026-11-23 khoảng 16,4 giờ và 2026-12-04 thêm 4.340 trang, khoảng 0,85 trang/giây cả 4 GPU):

| | Số trang |
|---|---:|
| đạt (`ok`) | 53.387 |
| trắng (`blank`) | 173 |
| bị loại (`flagged`) | 3 (0,01%) |
| đọc bởi Qwen3-VL-8B ngay lượt đầu | 51.826 (96,8%) |
| đọc lại với `repetition_penalty 1,10` | 1.130 |
| đọc bởi PaddleOCR + VietOCR | 607 |

## 4. Dựng bản ghi và làm sạch ở mức tài liệu

Mỗi tệp (một sha256) thành **một bản ghi**. Làm sạch chạy trong bộ nhớ lúc đọc checkpoint:

| Việc | Chi tiết |
|---|---|
| Bỏ trang hỏng | trang `flagged` (văn bản rỗng) không đưa vào bản ghi |
| Bỏ tiêu đề / số trang lặp | dòng lặp ở nhiều trang (tên sách, tên trường, số trang) |
| Ghép dòng thành đoạn | với sách PDF / djvu: nối các dòng ngắt cứng và ghép xuyên ranh giới trang |
| Slide và Word | mỗi dòng là một đoạn, giữ mọi dòng, không bỏ tiêu đề chạy (đây là cách slide thể hiện tiêu đề từng slide) |
| Bỏ bản ghi rỗng | tài liệu không còn chữ dùng được thì không có bản ghi |

Khác VJOL / VISTA: **chưa che email / số điện thoại** (xem "Những gì chưa làm"), và không có bước bỏ bìa / mục lục / tài liệu tham khảo riêng của bài báo (sách có cấu trúc khác).

## 5. Nối metadata

Không có tệp metadata. Các cột lấy từ đường dẫn và tệp:

| Cột | Nguồn |
|---|---|
| `nganh` | tên thư mục ngành cấp 1 |
| `mon` | tên thư mục môn cấp 2 (có thể rỗng nếu tệp nằm thẳng dưới thư mục ngành) |
| `format` | phần mở rộng tệp gốc |
| `pages` | số trang (PDF, djvu) hoặc số slide |
| `ocr_pages`, `ocr_flagged_pages` | số trang của tài liệu đã OCR ở bước 3, số trang OCR bị loại |
| `no_text_layer_pages` | số trang không có chữ (bằng 0 ở mọi tài liệu của bản này) |
| `source_path` | đường dẫn tệp gốc tương đối so với thư mục giáo trình |

`rights_status = quarantine`: bản quyền chưa rõ (xem README.md).

## 6. prepare: chuẩn hoá, xoá dòng lặp, cắt đoạn

- Chuẩn hoá Unicode NFC, bỏ ký tự vô hình, đổi ký tự font Symbol sang Unicode.
- Sửa `ñ` thành `đ` (một số font VNI ánh xạ `đ` thành `ñ`, ví dụ "Nồng ñộ hạt dẫn"): chỉ đổi `ñ` đứng đầu từ, trước nguyên âm, trong văn bản tiếng Việt, để không đổi tên riêng như Peña, señor. Bản này sửa 4.596 chỗ.
- Xoá dòng lặp: dòng ngắn lặp từ 3 lần chỉ giữ lần đầu, bỏ dòng số trang.
- Cắt đoạn theo token Qwen3: mục tiêu 1.024 token, tối đa 2.048; đoạn cuối dưới 256 token gộp vào đoạn trước. Chỗ cắt ưu tiên dòng tiêu đề, rồi dòng trống, rồi hết câu.
- Mỗi đoạn mang hash của **cả tài liệu gốc**, để khử trùng lặp theo tài liệu.

## 7. language: nhận diện ngôn ngữ

fastText `lid.176` chạy theo từng đoạn văn; `language` là ngôn ngữ chiếm nhiều chữ cái nhất. Giáo trình giữ **tiếng Việt và tiếng Anh** (đoạn thuộc ngôn ngữ khác, như Pháp, Đức, Trung với ~280 đoạn, bị loại). Sau OCR, tiếng Việt chiếm 55% token của kho giáo trình, tiếng Anh 45%; lọc theo cột `language` nếu chỉ cần tiếng Việt. Nhiều tài liệu là slide hoặc sách song ngữ, nên 1.144 đoạn (2%) có nhãn `mixed_language`.

## 8. quality: điểm 0–100, band, reason code

Dùng chung bộ chấm của VJOL / VISTA: điểm bắt đầu từ 100 và bị trừ theo lỗi; lỗi cứng (`too_short`, `low_alpha`, `garbled_font`, `private_use_chars`, `replacement_chars`, `repeated_ngrams`, ...) đẩy đoạn xuống band D và bị loại; lỗi mềm chỉ trừ điểm.

| Band | Điểm | Trong kho | Số đoạn giữ |
|---|---|---|---:|
| A | ≥ 85 | có | 52.690 |
| B | ≥ 70 | có | 1.381 |
| C | ≥ 55 | có (dùng thận trọng) | 579 |
| D | còn lại | không | (2.495 đoạn bị loại) |

Mã hay gặp nhất ở bản này (tính trên mọi đoạn trước khi loại): `repetitive` (2.750, lỗi mềm: bảng, mục lục, slide có cấu trúc lặp), `odd_word_length` (1.936), `low_lang_score` (1.779), `low_alpha` (1.558, đoạn toàn công thức, bảng số, mã nguồn), `mixed_language` (1.144, chỉ ghi chú), `digit_heavy` (867), `repeated_ngrams` (575). Nhờ OCR, `garbled_font` không còn đoạn nào (bản v0: 1.553), `private_use_chars` giảm từ 963 xuống 20 và `math_font_junk` từ 169 xuống 51. Ngưỡng là bản đầu, chưa tinh chỉnh riêng cho sách; một số đoạn công thức hoặc bảng số hợp lệ có thể bị loại, và một số đoạn rác ký hiệu vẫn lọt qua.

## 9. dedup (nội bộ giáo trình)

Khử trùng lặp theo **tài liệu gốc**: exact (sha256 văn bản), fuzzy (MinHash 128 hoán vị, shingle 5 từ, LSH, Jaccard ước lượng ≥ 0,8), bao hàm (bài có ≥ 3 đoạn dài mà ≥ 80% nằm trong tài liệu lớn hơn), rồi đoạn y hệt. Mỗi họ trùng giữ một bản.

Ở bản này đã loại **1.597 đoạn** (exact 268, fuzzy 998, bao hàm 314, đoạn y hệt 17); có 33 nhóm trùng nhiều tài liệu, nhóm lớn nhất 35 tài liệu. **Chưa có vòng 2 toàn cục với VJOL / VISTA**: `dedup_family_id` của giáo trình chỉ có nghĩa trong giáo trình, và giáo trình chưa được khử trùng lặp với hai nguồn bài báo.

## 10. finalize: xuất kết quả

- `clean.parquet`: chỉ các đoạn được giữ (đoạn sạch ngay sau bước dedup), đây là config `giao_trinh`. Muốn ghép lại thành tài liệu liền mạch thì nối các đoạn cùng `parent_doc_id` theo `chunk_index`.
- `split_bucket = băm(dedup_family_id) % 100`: cắt train/val/test sau này theo họ trùng. Kho **không** chia sẵn train/val/test.
- Audit: lineage đầy đủ (`source_key`, `source_path`, `source_sha256`) đạt 100% (mục tiêu 95%); quét nhiễm benchmark có chạy nhưng danh sách benchmark còn rỗng.

## Kết quả trên Hugging Face

| | |
|---|---|
| số đoạn / số tài liệu | 54.650 đoạn / 1.569 tài liệu |
| token (Qwen3) | 63.326.666 (vi 34.611.146, en 28.715.520) |
| band chất lượng (số đoạn) | A: 52.690, B: 1.381, C: 579 |
| trang đã OCR trong các tài liệu này | 52.190 |

So với bản v0 chỉ lớp chữ: đoạn giữ +41,5%, token +42,9%, token tiếng Việt +77,0%.

**Theo ngành:**

| ngành | tài liệu | đoạn | token (Qwen3) | % token tiếng Việt |
|---|---:|---:|---:|---:|
| Điện - Điện tử | 317 | 16.403 | 19.083.828 | 41% |
| Kỹ thuật điện | 560 | 15.799 | 18.446.159 | 58% |
| Lịch sử - Chính trị | 21 | 4.956 | 5.728.531 | 100% |
| Giáo trình y học | 18 | 4.523 | 5.168.996 | 98% |
| Logistic | 59 | 4.122 | 4.700.891 | 0% |
| Công nghệ thông tin | 284 | 3.713 | 4.222.926 | 68% |
| Du lịch | 6 | 1.861 | 2.158.891 | 0% |
| Vật lý | 113 | 1.075 | 1.232.653 | 65% |
| Kinh tế công nghiệp | 55 | 721 | 838.086 | 98% |
| Toán | 30 | 541 | 633.374 | 99% |
| Hóa học | 5 | 439 | 574.884 | 19% |
| Truyền thông số và kỹ thuật đa phương tiện | 91 | 246 | 259.839 | 33% |
| Tiếng Anh trong KHKT | 4 | 194 | 215.472 | 0% |
| Tài nguyên và môi trường | 6 | 57 | 62.136 | 85% |

**Theo định dạng tệp gốc:**

| định dạng | tài liệu | đoạn | token (Qwen3) | % token tiếng Việt |
|---|---:|---:|---:|---:|
| pdf | 1.505 | 53.962 | 62.560.887 | 55% |
| djvu | 1 | 379 | 449.426 | 0% |
| pptx | 44 | 247 | 252.466 | 91% |
| ppt | 18 | 61 | 62.630 | 22% |
| docx | 1 | 1 | 1.257 | 0% |

Cột riêng của giáo trình: `format`, `nganh`, `mon`, `pages`, `ocr_pages`, `ocr_flagged_pages`, `no_text_layer_pages`.

## Những gì chưa làm

- **Sách scan mang lớp chữ của phần mềm OCR đời cũ**: khoảng 207 tài liệu (18,4 nghìn trang) là ảnh scan có sẵn lớp chữ do phần mềm khác tạo (ABBYY FineReader, chủ yếu bộ "Lịch sử Việt Nam" 15 tập; slide, tệp Quartz, TeX, máy scan văn phòng). Lớp chữ trông bình thường nên được đọc thẳng, không OCR lại; độ chính xác của nó đang được đo trên mẫu 562 trang (chưa có kết quả). Nếu sai nhiều, nhóm này sẽ được OCR lại trong bản sau.
- **Che thông tin cá nhân**: 769 tài liệu có email (756 đoạn) và 62 tài liệu có số điện thoại; email thường là của giảng viên. Chưa che (khác VJOL / VISTA).
- Ký tự vùng riêng còn trong ~130 đoạn giữ lại (thường là mảnh ngoặc lớn của công thức) và dòng giữ chỗ của slide ("The picture can't be displayed.", 5 đoạn).
- Công thức, bảng, sơ đồ và slide đọc từ lớp chữ thường ra chữ rời rạc hoặc thứ tự đọc bị đảo; chưa có bộ phân tích bố cục riêng (trang đã OCR thì công thức ra LaTeX).
- Dedup vòng 2 toàn cục với VJOL / VISTA; embedding và dedup ngữ nghĩa.
- **Bản quyền**: chưa được làm rõ, chờ xác nhận của cấp có thẩm quyền; xem README.md.
