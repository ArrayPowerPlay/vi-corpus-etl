# Pipeline ETL của giáo trình đại học (`giao_trinh`)

![Pipeline ETL giáo trình](https://huggingface.co/datasets/vi-corpus-etl/vi-scientific-corpus/resolve/main/assets/giao_trinh_pipeline.png)

*Màu khối: xanh xám = đầu vào / số đo, xanh lá = bước xử lý, vàng = rẽ nhánh, đỏ = loại, xanh dương = đầu ra.*

Tài liệu này mô tả đường đi từ tệp giáo trình thô tới config `giao_trinh` của kho. Phần dưới đi theo số thứ tự các bước. Cách dùng dữ liệu, mô tả cột chung và bản quyền nằm ở [README.md](README.md); pipeline của hai nguồn bài báo (VJOL, VISTA) nằm ở [README_vista_vjol.md](README_vista_vjol.md). Giáo trình dùng **cùng pipeline chung** từ bước 6 trở đi; khác biệt chủ yếu ở bước trích chữ và làm sạch ở mức tài liệu.

> **Bản 2026-12-22: đã OCR gần hết.** Bản này **thay thế bản 2026-12-17** (run `giao_trinh_merged_20261215`, 50.058 đoạn / 57,1 triệu token). Số dòng, id đoạn và số token đều khác. 58.442 trang scan còn chờ ở hai phần bổ sung đã được OCR bằng **Qwen3.5-9B** (2026-12-18), nên 225 tệp toàn scan đã vào kho. Sau đó toàn bộ trang OCR được kiểm lại bằng CPU (mục 3b). **4.432 trang OCR sai được bỏ trống** và đang chờ OCR lại với prompt mới, nên 286 tài liệu tạm thiếu các trang này. Số liệu dưới đây là của run `giao_trinh_merged_20261222`. Ngưỡng chất lượng vẫn là bản đầu chưa tinh chỉnh. Bản này chưa che thông tin cá nhân và chưa khử trùng lặp với VJOL / VISTA (xem "Những gì chưa làm").

## Tổng quan

- **Đầu vào**: ba thư mục Google Drive, sao về máy bằng `rclone` (giữ nguyên cây thư mục) rồi chỉ được **xử lý**:

  | Phần | Thư mục Drive | Cây thư mục | Tệp đã trích |
  |---|---|---|---:|
  | `giao_trinh` (gốc) | "Tổng hợp giáo trình Đại học" | `<ngành>/<môn>/<tệp>` | 248 |
  | `giao_trinh_bo_sung_v1` | "Tài liệu đại cương" (môn đại cương, lý luận chính trị, khoa học xã hội, kỹ thuật môi trường) | `<số. môn>/<…>/<tệp>` | 496 |
  | `giao_trinh_bo_sung_v2` | 21 giáo trình chia theo môn (CNTT, luật, hoá, dược thư) | `<môn>/<tệp>` | 21 |
  | **cộng** | | | **765** |

- **Lọc trước khi trích chữ** (duyệt tay theo từng thư mục, tệp bị bỏ được chuyển sang chỗ khác, không xoá): slide ít chữ, khổ ngang hoặc nhiều slide trên một trang; tệp trắc nghiệm, đề thi ngắn; sách tiếng Anh; bản trùng (giữ một bản); văn bản hành chính, khung chương trình; tệp có dữ liệu cá nhân. Phần gốc từ khoảng 1,7 nghìn tệp còn 248; 21 tệp của v2 đều giữ (đều là giáo trình văn xuôi).
- **Khác VJOL / VISTA**: sách dài hàng trăm trang, không có metadata từng tài liệu (không có tiêu đề, năm, DOI). Chỉ có `nganh` và `mon` lấy từ cấu trúc thư mục.
- **Nguyên tắc**: mỗi trang đọc tối đa hai lần. Lần 1 (CPU) đọc mọi trang; lần 2 (OCR bằng mô hình thị giác-ngôn ngữ, GPU) chỉ đọc trang scan hoặc trang có lớp chữ không đáng tin.
- **Ba giai đoạn**: bước 1–3 trích chữ (tốn nhất, làm một lần, lưu checkpoint theo sha256 của tệp); bước 4–5 dựng bản ghi và làm sạch ở mức tài liệu (làm lúc đọc checkpoint, không lưu xuống đĩa); bước 6–10 pipeline chung (chuẩn hoá, ngôn ngữ, chất lượng, khử trùng lặp, xuất kết quả). Ba phần dùng chung một thư mục checkpoint và chạy chung một lần pipeline, nên khử trùng lặp làm trên cả ba.
- **Không chạy theo phần**: toàn bộ giáo trình vừa trong một lần chạy trên một máy (khoảng 21 phút, RAM đỉnh 31,7 GB).

Phễu của bản này:

| Bước | Số lượng |
|---|---|
| tệp đã trích chữ | 765 |
| bản ghi (tài liệu có chữ) | 765 |
| đoạn sau khi cắt | 74.746 |
| bị loại do chất lượng (band D) | 1.640 |
| bị loại do trùng lặp | 1.067 |
| **đoạn giữ lại** | **72.039** (96,4%) của 744 tài liệu |

## 1. Kiểm kê và trích lớp chữ

Mỗi tệp được định danh bằng sha256; tệp trùng nội dung được gom lại (một checkpoint giữ mọi đường dẫn). Cách đọc theo định dạng:

| Định dạng | Cách đọc |
|---|---|
| PDF | PyMuPDF, từng trang |
| pptx | đọc từng slide (còn 7 tệp sau khi lọc slide) |
| docx, doc | đọc từng đoạn văn (doc chuyển sang docx bằng LibreOffice) |

Mỗi trang được gán `method` (đếm trên cả 765 tệp):

| `method` | Ý nghĩa | gốc | v1 | v2 | cộng |
|---|---|---:|---:|---:|---:|
| `text` | có lớp chữ dùng được | 26.629 | 17.332 | 2.983 | 46.944 |
| `tcvn3` / `vni` | font tiếng Việt đời cũ, đã đổi sang Unicode | 0 | 27 / 919 | 0 / 1 | 947 |
| `ocr_vlm` | trang scan hoặc lớp chữ không đáng tin, đã OCR ở bước 3 | 31.637 | 74.573 | 3.748 | 109.958 |
| `needs_ocr` | trang OCR sai, đã bỏ trống, **chờ OCR lại** (không vào bản này, mục 3b) | 308 | 3.361 | 763 | 4.432 |
| `empty` | trang trắng | 58 | 80 | 2 | 140 |
| `pptx` / `docx` | slide, tệp Word | 588 / 0 | 0 / 94 | 0 | 682 |

Việc đổi TCVN3 được quyết **theo từng trang**: chỉ đổi khi trang có bằng chứng đó là TCVN3 (một font `.Vn*` không đủ để đổi cả cuốn). Kết quả ghi thành checkpoint JSON `interim/giao_trinh_text/<sha256>.json`, nhiều tiến trình chia việc bằng khoá tệp nên bị ngắt giữa chừng thì chạy lại chỉ làm phần còn thiếu. **Mọi trang scan đã được OCR ít nhất một lần.** Còn 4.432 trang OCR sai đang chờ OCR lại, nằm ở 288 tệp.

## 2. Dò trang có chữ hỏng do font

Giống VJOL, nhiều PDF có lớp chữ trông giống tiếng Việt nhưng sai (font nhúng ánh xạ sai mã). Bộ dò dùng chung với VJOL (`garbled.py`) được chỉnh ngưỡng riêng cho giáo trình bằng cách OCR lại và so độ trùng từ (mẫu 750 rồi 920 trang), vì ngưỡng của VJOL báo nhầm nhiều trên sách tiếng Anh, mã nguồn và công thức. Giáo trình có thêm hai tín hiệu riêng: **từ có dấu nằm ngoài tập âm tiết tiếng Việt** (≥ 3% trên trang tiếng Việt, bắt lớp chữ của phần mềm OCR đời cũ như "dáiih ciâii", "cỏc trờn liờn") và **ký tự lạ** (≥ 5 ký tự vùng riêng, rác font toán, ký tự chưa gán mã hoặc U+FFFD). Khi ≥ 30% trang chữ của một cuốn bị nghi thì OCR cả cuốn.

Trang đã OCR theo lý do:

| Lý do OCR | Số trang |
|---|---:|
| scan thuần (không có lớp chữ) | 98.653 |
| `garbled_text_layer`: lớp chữ sai dấu, từ ngoài từ điển, ký tự lạ | 5.019 |
| `forced_doc`: OCR lại cả cuốn có lớp chữ OCR đời cũ sai nhiều hoặc dấu rời kiểu TeX | 2.838 |
| `garbled_doc`: ≥ 30% trang chữ của cuốn bị nghi nên OCR cả cuốn | 1.803 |
| `hidden_scan`: trang ảnh phủ kín, lớp chữ chỉ là watermark kiểu "CuuDuongThanCong.com" | 1.645 |
| **cộng** | **109.958** |

Kiểm lại sau OCR ở phần gốc: trong 4.340 trang được đưa đi OCR nhờ hai tín hiệu riêng của giáo trình, 93,7% không còn tín hiệu lỗi nào trên chữ OCR (phần còn lại chủ yếu là tên riêng, từ mượn, công thức).

## 3. OCR chuỗi VLM (GPU)

Thiết kế giống VJOL / VISTA: trang đi qua một chuỗi engine, mỗi bước có "guard" bắt trang hỏng hẳn (cắt cụt, rỗng, lặp vô hạn, chèn ảnh base64, chữ tiếng Anh meta):

1. Mô hình thị giác-ngôn ngữ chạy bằng vLLM (mỗi GPU một server), `temperature 0`, prompt chép nguyên văn, bảng ra HTML. Phần gốc và một phần v1 dùng **Qwen3-VL-8B** (2026-11-23, 2026-12-04). 58.442 trang còn lại của v1 và v2 dùng **Qwen3.5-9B**, tắt chế độ suy nghĩ (2026-12-18, 12,5 giờ trên 4×A100). Prompt của lượt Qwen3.5 yêu cầu viết công thức toán bằng LaTeX (`$...$` trong dòng, `$$...$$` dòng riêng).
2. Trang bị guard báo chạy lại với `repetition_penalty 1,10`.
3. Vẫn lỗi thì dùng PaddleOCR (tìm dòng) + VietOCR (đọc dòng).
4. Vẫn lỗi thì bỏ trang (`flagged`). Văn bản bị loại được giữ riêng để kiểm tra, không dùng.

Trang nghi bị xoay được thử xoay lại trước khi OCR. Mỗi trang đã OCR được lưu cache, nên một cuốn scan dài bị ngắt giữa chừng không phải làm lại từ trang 1.

Kết quả trên 109.958 trang đã OCR (4×A100):

| | Số trang |
|---|---:|
| đạt (`ok`) | 109.809 |
| trắng (`blank`) | 133 |
| bị loại (`flagged`) | 16 (0,01%) |
| Qwen3-VL-8B, lượt đầu / chạy lại với `repetition_penalty 1,10` | 53.209 / 962 |
| Qwen3.5-9B, lượt đầu / chạy lại với `repetition_penalty 1,10` | 53.917 / 1.096 |
| PaddleOCR + VietOCR | 761 |
| không cần engine (trang trắng nhận ra trước khi OCR) | 13 |

### 3b. Kiểm lại trang OCR bằng CPU, bỏ trang OCR sai

Prompt LaTeX làm Qwen3.5-9B đọc sai một phần trang. Kiểu lỗi gồm: bọc cả câu văn trong `$$\text{...}$$`; viết chữ rời không dấu trong `\mathrm{t r e n}`; thay cả trang chữ dày bằng một công thức bịa; dịch trang sang tiếng Anh. Guard không bắt được các trang này vì chúng không rỗng và không lặp. Vì vậy, sau lượt OCR toàn bộ 114.241 trang OCR được kiểm lại trên CPU, mỗi trang theo năm nhóm dấu hiệu:

| Dấu hiệu | Cách đo |
|---|---|
| thiếu chữ so với ảnh | đếm dòng chữ trên ảnh trang (chiếu ngang, 100 dpi) rồi chia số từ OCR cho số dòng: trang tốt khoảng 11 từ/dòng, trang công thức bịa khoảng 0,05 |
| cấu trúc LaTeX | chữ thường bị bọc trong `\text{}` / `$$`, chữ rời kiểu `\mathrm{}`, trang chỉ có công thức, mẫu công thức bịa |
| chất lượng chữ | chữ hỏng, mất dấu trong sách tiếng Việt (bắt cả trang bị dịch sang tiếng Anh), bỏ chân trang |
| lệch so với cả cuốn | trang ít chữ bất thường so với các trang khác cùng cuốn, trang ngắn lặp lại nhiều lần |

Kết quả: 4.432 trang "hỏng chắc" ở 288 tệp (Qwen3.5-9B 4.059, Qwen3-VL-8B 356, PaddleOCR 17) được đặt lại thành `needs_ocr`, văn bản rỗng, nên **không vào bản này**. Chúng sẽ được OCR lại với prompt tiếng Việt chặt hơn: chỉ dùng LaTeX cho công thức thật, cấm dịch và cấm bịa; lượt chạy lại không dùng LaTeX. Guard cũng có thêm bốn luật bắt LaTeX rác. 3.263 trang chỉ có dấu hiệu nhẹ (thường là tên riêng phiên âm, danh mục thuốc, trang nhiều công thức thật) được giữ.

Trong dữ liệu đã đăng, 7.666 đoạn có công thức `$...$` (2.386 đoạn có `$$...$$`). Bộ dò LaTeX rác chạy trên mọi đoạn đã đăng chỉ báo 52 đoạn (0,07%), phần lớn là bảng hoặc đơn vị viết bằng LaTeX hợp lệ.

## 4. Dựng bản ghi và làm sạch ở mức tài liệu

Mỗi tệp (một sha256) thành **một bản ghi**. Làm sạch chạy trong bộ nhớ lúc đọc checkpoint:

| Việc | Chi tiết |
|---|---|
| Bỏ trang hỏng | trang `flagged` (văn bản rỗng) không đưa vào bản ghi |
| Bỏ tiêu đề / số trang lặp | dòng lặp ở nhiều trang (tên sách, tên trường, số trang) |
| Ghép dòng thành đoạn | với sách PDF: nối các dòng ngắt cứng và ghép xuyên ranh giới trang |
| Slide và Word | mỗi dòng là một đoạn, giữ mọi dòng, không bỏ tiêu đề chạy |
| Bỏ trang chưa có chữ | trang `needs_ocr` (OCR sai, chờ OCR lại) không đưa vào bản ghi; tài liệu không còn chữ dùng được thì không có bản ghi |

Khác VJOL / VISTA: **chưa che email / số điện thoại** (xem "Những gì chưa làm"), và không có bước bỏ bìa / mục lục / tài liệu tham khảo riêng của bài báo (sách có cấu trúc khác).

## 5. Nối metadata

Không có tệp metadata. Các cột lấy từ đường dẫn và tệp:

| Cột | Nguồn |
|---|---|
| `nganh` | tên thư mục cấp 1: ngành (phần gốc, ví dụ "Kỹ thuật điện") hoặc môn (bổ sung, ví dụ "18. Tâm lý học đại cương", "Luật") |
| `mon` | tên thư mục cấp 2 (có thể rỗng nếu tệp nằm thẳng dưới thư mục cấp 1) |
| `format` | phần mở rộng tệp gốc |
| `pages` | số trang (PDF) hoặc số slide |
| `ocr_pages`, `ocr_flagged_pages` | số trang của tài liệu đã OCR ở bước 3, số trang OCR bị loại |
| `no_text_layer_pages` | số trang chưa có chữ (trang OCR sai chờ OCR lại); khác 0 ở 286 tài liệu, cộng 4.426 trang |
| `source_path` | đường dẫn tệp gốc, bắt đầu bằng `raw/giao_trinh/`, `raw/giao_trinh_bo_sung_v1/` hoặc `raw/giao_trinh_bo_sung_v2/` (cho biết phần) |

`rights_status = quarantine`: bản quyền chưa rõ (xem README.md).

## 6. prepare: chuẩn hoá, xoá dòng lặp, cắt đoạn

- Chuẩn hoá Unicode NFC, bỏ ký tự vô hình, đổi ký tự font Symbol sang Unicode.
- Sửa `ñ` thành `đ` (một số font VNI ánh xạ `đ` thành `ñ`, ví dụ "Nồng ñộ hạt dẫn"): chỉ đổi `ñ` đứng đầu từ, trước nguyên âm, trong văn bản tiếng Việt, để không đổi tên riêng như Peña, señor. Bản này sửa 3.740 chỗ.
- Xoá dòng lặp: dòng ngắn lặp từ 3 lần chỉ giữ lần đầu, bỏ dòng số trang.
- Cắt đoạn theo token Qwen3: mục tiêu 1.024 token, tối đa 2.048; đoạn cuối dưới 256 token gộp vào đoạn trước. Chỗ cắt ưu tiên dòng tiêu đề, rồi dòng trống, rồi hết câu.
- Mỗi đoạn mang hash của **cả tài liệu gốc**, để khử trùng lặp theo tài liệu.

## 7. language: nhận diện ngôn ngữ

fastText `lid.176` chạy theo từng đoạn văn; `language` là ngôn ngữ chiếm nhiều chữ cái nhất. Giáo trình giữ **tiếng Việt và tiếng Anh** (đoạn thuộc ngôn ngữ khác như Pháp, Nga, Đức, 208 đoạn, bị loại). Vì sách tiếng Anh đã bị bỏ ở bước lọc, tiếng Việt chiếm **98,0% token**; tiếng Anh còn lại chủ yếu là đoạn trích, thuật ngữ và vài chương song ngữ (nhiều nhất ở "10. Xã hội học đại cương" 67% tiếng Việt, "12. Thống kê cho khoa học xã hội" 72%). 796 đoạn (1,1%) có nhãn `mixed_language`.

## 8. quality: điểm 0–100, band, reason code

Dùng chung bộ chấm của VJOL / VISTA: điểm bắt đầu từ 100 và bị trừ theo lỗi; lỗi cứng (`too_short`, `low_alpha`, `garbled_font`, `private_use_chars`, `replacement_chars`, `repeated_ngrams`, ...) đẩy đoạn xuống band D và bị loại; lỗi mềm chỉ trừ điểm.

| Band | Điểm | Trong kho | Số đoạn giữ |
|---|---|---|---:|
| A | ≥ 85 | có | 71.107 |
| B | ≥ 70 | có | 732 |
| C | ≥ 55 | có (dùng thận trọng) | 200 |
| D | còn lại | không | (1.640 đoạn bị loại) |

Mã hay gặp nhất ở bản này (tính trên mọi đoạn trước khi loại): `repetitive` (1.224, lỗi mềm: bảng, mục lục), `low_alpha` (1.156, đoạn toàn công thức, bảng số, mã nguồn), `low_lang_score` (911), `odd_word_length` (809), `mixed_language` (796, chỉ ghi chú), `digit_heavy` (656), `symbol_heavy` (440), `lost_diacritics` (234), `lang_not_allowed` (208), `repeated_ngrams` (205). Lỗi do font hầu như không còn: `garbled_font` 1 đoạn, `private_use_chars` 2, `math_font_junk` 3. Ngưỡng là bản đầu, chưa tinh chỉnh riêng cho sách; một số đoạn công thức hoặc bảng số hợp lệ có thể bị loại, và một số đoạn rác ký hiệu vẫn lọt qua.

## 9. dedup (nội bộ giáo trình)

Khử trùng lặp theo **tài liệu gốc**: exact (sha256 văn bản), fuzzy (MinHash 128 hoán vị, shingle 5 từ, LSH, Jaccard ước lượng ≥ 0,8), bao hàm (bài có ≥ 3 đoạn dài mà ≥ 80% nằm trong tài liệu lớn hơn), rồi đoạn y hệt. Mỗi họ trùng giữ một bản.

Khử trùng lặp làm **chung cho cả ba phần** (gốc, v1, v2). Ở bản này đã loại **1.067 đoạn** (exact 236, fuzzy 644, bao hàm 120, đoạn y hệt 67); có 9 nhóm trùng nhiều tài liệu, nhóm lớn nhất 8 tài liệu. **Chưa có vòng 2 toàn cục với VJOL / VISTA**: `dedup_family_id` của giáo trình chỉ có nghĩa trong giáo trình, và giáo trình chưa được khử trùng lặp với hai nguồn bài báo.

## 10. finalize: xuất kết quả

- `clean.parquet`: chỉ các đoạn được giữ (đoạn sạch ngay sau bước dedup), đây là config `giao_trinh`. Muốn ghép lại thành tài liệu liền mạch thì nối các đoạn cùng `parent_doc_id` theo `chunk_index`.
- `split_bucket = băm(dedup_family_id) % 100`: cắt train/val/test sau này theo họ trùng. Kho **không** chia sẵn train/val/test.
- Audit: lineage đầy đủ (`source_key`, `source_path`, `source_sha256`) đạt 100% (mục tiêu 95%); quét nhiễm benchmark có chạy nhưng danh sách benchmark còn rỗng.

## Kết quả trên Hugging Face

| | |
|---|---|
| số đoạn / số tài liệu | 72.039 đoạn / 744 tài liệu |
| token (Qwen3) | 82.721.669 (vi 81.052.951, en 1.668.718) |
| band chất lượng (số đoạn) | A: 71.107, B: 732, C: 200 |
| trang đã OCR trong các tài liệu này | 108.675 |
| trang còn thiếu chữ trong các tài liệu này | 4.426 (286 tài liệu), đều là trang OCR sai chờ OCR lại |

So với bản 2026-12-17: số đoạn giữ tăng 43,9% (50.058 → 72.039), token tăng 44,8% (57,14 → 82,72 triệu), token tiếng Việt tăng 45,7% (55,64 → 81,05 triệu), số tài liệu từ 515 lên 744. Phần tăng đến từ 58.442 trang vừa OCR ở hai phần bổ sung. Phần gốc gần như không đổi: chỉ bớt 308 trang OCR sai.

**Theo phần:**

| phần | tài liệu | đoạn | token (Qwen3) | % token tiếng Việt |
|---|---:|---:|---:|---:|
| `giao_trinh` (gốc) | 228 | 24.735 | 28.498.576 | 99% |
| `giao_trinh_bo_sung_v1` | 495 | 42.439 | 48.721.443 | 97% |
| `giao_trinh_bo_sung_v2` | 21 | 4.865 | 5.501.650 | 97% |

**Theo ngành / môn** (cột `nganh`):

| ngành / môn | phần | tài liệu | đoạn | token (Qwen3) | % token tiếng Việt |
|---|---|---:|---:|---:|---:|
| Kỹ thuật điện | gốc | 80 | 7.072 | 8.165.860 | 100% |
| 18. Tâm lý học đại cương | v1 | 42 | 6.875 | 7.965.078 | 100% |
| 24. Báo chí | v1 | 83 | 6.275 | 7.226.083 | 100% |
| Điện - Điện tử | gốc | 68 | 5.911 | 6.832.665 | 99% |
| Lịch sử - Chính trị | gốc | 19 | 4.709 | 5.443.161 | 100% |
| 30. Kỹ thuật môi trường | v1 | 119 | 4.493 | 5.033.027 | 100% |
| Giáo trình y học | gốc | 17 | 4.406 | 4.995.118 | 98% |
| 6. Lịch sử văn minh thế giới | v1 | 26 | 3.398 | 3.886.163 | 93% |
| Dược thư | v2 | 1 | 2.756 | 3.020.988 | 94% |
| 7. Cơ sở văn hóa Việt Nam | v1 | 23 | 2.049 | 2.443.268 | 100% |
| 10. Xã hội học đại cương | v1 | 12 | 1.952 | 2.233.474 | 67% |
| 20. Tiến trình lịch sử Việt Nam | v1 | 9 | 1.609 | 1.883.457 | 99% |
| 13. Logic học đại cương | v1 | 15 | 1.546 | 1.789.285 | 100% |
| Công nghệ thông tin | gốc | 29 | 1.507 | 1.740.992 | 99% |
| 19. Tôn giáo học | v1 | 12 | 1.390 | 1.615.606 | 100% |
| 1. Triết học Mác - Lênin | v1 | 13 | 1.226 | 1.408.057 | 100% |
| 4. Lịch sử Đảng Cộng sản Việt Nam | v1 | 11 | 1.149 | 1.291.068 | 100% |
| 21. Mỹ học đại cương | v1 | 10 | 1.058 | 1.220.257 | 100% |
| 9. Pháp luật đại cương_ | v1 | 13 | 989 | 1.049.484 | 100% |
| 11. Phương pháp nghiên cứu khoa học | v1 | 9 | 860 | 980.718 | 99% |
| 28. Chính trị học – Quan hệ quốc tế | v1 | 7 | 783 | 920.937 | 100% |
| 5. Tư tưởng Hồ Chí Minh | v1 | 15 | 806 | 913.475 | 100% |
| 2. Kinh tế chính trị học Mác Lênin | v1 | 12 | 764 | 854.466 | 100% |
| Luật | v2 | 5 | 721 | 853.146 | 100% |
| 23. PR | v1 | 9 | 735 | 849.529 | 100% |
| 17. Kinh tế học đại cương | v1 | 4 | 699 | 799.948 | 100% |
| 3. Chủ nghĩa xã hội khoa học | v1 | 13 | 705 | 795.342 | 100% |
| 25. Nghiệp vụ thư ký văn phòng | v1 | 7 | 645 | 726.986 | 93% |
| 14. Nhân học đại cương | v1 | 6 | 594 | 694.007 | 100% |
| 16. Dẫn luận ngôn ngữ học | v1 | 9 | 496 | 592.111 | 99% |
| 12. Thống kê cho khoa học xã hội | v1 | 4 | 497 | 577.214 | 72% |
| Toán | gốc | 5 | 374 | 449.822 | 99% |
| Vật lý | gốc | 3 | 391 | 447.644 | 100% |
| 8. Môi trường và phát triển | v1 | 5 | 377 | 428.074 | 100% |
| 22. Tổ chức sự kiện | v1 | 2 | 306 | 357.082 | 100% |
| Mạng máy tính | v2 | 3 | 294 | 336.938 | 100% |
| Kinh tế công nghiệp | gốc | 4 | 237 | 274.019 | 100% |
| Hóa đại cương | v2 | 2 | 196 | 252.467 | 99% |
| Hệ điều hành | v2 | 2 | 204 | 232.794 | 100% |
| Nhập môn lập trình | v2 | 2 | 187 | 222.695 | 100% |
| Tin học | v2 | 2 | 182 | 202.790 | 100% |
| Kỹ thuật lập trình | v2 | 2 | 172 | 201.467 | 100% |
| Phương pháp lập trình hướng đối tượng | v2 | 1 | 98 | 111.461 | 100% |
| 26. Tin học đại cương | v1 | 1 | 97 | 109.785 | 100% |
| Hóa học | gốc | 2 | 91 | 108.042 | 99% |
| 15. Thực hành văn bản Tiếng Việt | v1 | 3 | 60 | 70.773 | 100% |
| Cơ sở dữ liệu | v2 | 1 | 55 | 66.904 | 100% |
| Truyền thông số và kỹ thuật đa phương tiện | gốc | 1 | 37 | 41.253 | 100% |
| 29. Đông Nam Á học | v1 | 1 | 6 | 6.689 | 100% |

**Theo định dạng tệp gốc:**

| định dạng | tài liệu | đoạn | token (Qwen3) | % token tiếng Việt |
|---|---:|---:|---:|---:|
| pdf | 643 | 69.069 | 79.657.617 | 98% |
| docx | 70 | 1.963 | 2.043.653 | 100% |
| doc | 24 | 896 | 902.310 | 99% |
| pptx | 7 | 111 | 118.089 | 97% |

Cột riêng của giáo trình: `format`, `nganh`, `mon`, `pages`, `ocr_pages`, `ocr_flagged_pages`, `no_text_layer_pages`.

## Những gì chưa làm

- **OCR lại 4.432 trang OCR sai** (mục 3b) bằng Qwen3.5-9B với prompt tiếng Việt mới, sau đó kiểm lại bằng CPU, chạy lại pipeline và thay bản này. Khi đó 286 tài liệu đang thiếu trang sẽ đủ trang.
- **LaTeX rác còn sót**: 52 đoạn bị bộ dò LaTeX rác báo. Phần lớn là bảng hoặc đơn vị hợp lệ, nhưng vẫn có vài chỗ chữ thường bị bọc trong `$$\text{}$$`. Ngoài ra, 3.263 trang chỉ có dấu hiệu nhẹ được giữ nguyên, chưa ai xem lại bằng tay.
- **Sách scan mang lớp chữ của phần mềm OCR đời cũ**: lớp chữ trông bình thường nên được đọc thẳng, không OCR lại. Một vài cuốn sai nhiều (ví dụ mất chữ "ư").
- **Che thông tin cá nhân**: 212 tài liệu có email (278 đoạn), email thường là của giảng viên; một số đoạn có số điện thoại. Các thông tin này chưa được che (khác VJOL / VISTA).
- Một số giáo trình có **câu hỏi trắc nghiệm tự kiểm tra cuối chương** (ví dụ tài liệu Luật kinh doanh của ĐH Mở TP.HCM, 19/205 trang). Tệp chỉ gồm trắc nghiệm đã bị bỏ, còn phần trắc nghiệm cuối chương thì vẫn giữ. Danh sách benchmark để quét nhiễm đề hiện còn rỗng.
- Ký tự vùng riêng còn trong 24 đoạn giữ lại (thường là mảnh ngoặc lớn của công thức).
- Công thức, bảng và sơ đồ đọc từ lớp chữ thường ra chữ rời rạc hoặc sai thứ tự đọc. Chưa có bộ phân tích bố cục riêng. Trang đã OCR bằng Qwen3.5-9B thì công thức ra LaTeX; trang Qwen3-VL-8B có thể có hoặc không.
- Dedup vòng 2 toàn cục với VJOL / VISTA; embedding và dedup ngữ nghĩa.
- **Bản quyền**: chưa được làm rõ, chờ xác nhận của cấp có thẩm quyền; xem README.md.
