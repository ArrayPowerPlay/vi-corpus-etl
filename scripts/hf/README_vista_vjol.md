# Pipeline ETL của VJOL + VISTA

![Pipeline ETL VJOL + VISTA](https://huggingface.co/datasets/vi-corpus-etl/vi-scientific-corpus/resolve/main/assets/vista_vjol_pipeline.png)

*Bản vector: [`assets/vista_vjol_pipeline.svg`](https://huggingface.co/datasets/vi-corpus-etl/vi-scientific-corpus/resolve/main/assets/vista_vjol_pipeline.svg). Màu khối: xanh xám = đầu vào / số đo, xanh lá = bước xử lý CPU, vàng = rẽ nhánh, đỏ = loại, xanh dương = đầu ra, xám nét đứt = có code nhưng chưa chạy hoặc tắt ở bản v0.*

Hình trên là toàn bộ đường đi từ PDF thô tới hai config của kho (`vjol`, `vista`). Phần dưới giải thích từng mục theo số trong hình. Cột phải của hình ghi số đo thật và những thứ **chưa bật** ở bản này. Mô tả cột và cách dùng dữ liệu nằm ở [README.md](README.md).

> **Bản v0, chỉ chạy CPU.** Bước 3 (OCR bằng GPU) chưa chạy, nên các trang scan không có lớp chữ chưa có văn bản. Bản cuối sẽ chạy lại từ bước 1 sau khi OCR, nên số dòng, id đoạn và số token sẽ thay đổi.

## Tổng quan

- **Đầu vào**: PDF bài báo của hai cổng, kèm file metadata của từng cổng. PDF chỉ được **xử lý**, không thu thập lại ở đây.
- **Nguyên tắc**: mỗi trang đọc tối đa hai lần. Lần 1 (PyMuPDF, CPU) đọc mọi trang. Lần 2 (OCR bằng mô hình thị giác-ngôn ngữ, GPU) chỉ đọc trang là ảnh scan hoặc trang có lớp chữ không đáng tin.
- **Ba giai đoạn**: bước 1–3 trích chữ từ PDF (tốn nhất, làm một lần, lưu checkpoint); bước 4–5 dựng bản ghi và làm sạch ở mức bài báo (làm lúc đọc checkpoint, không lưu xuống đĩa nên sửa luật không phải trích lại); bước 6–12 pipeline chung (chuẩn hoá, ngôn ngữ, chất lượng, khử trùng lặp, xuất kết quả).
- **Chạy theo phần**: từ bước 6 trở đi, kho được chia thành 128 phần theo sha256 của PDF, mỗi phần là một lần chạy độc lập, chạy song song trên CPU (RAM đỉnh dưới 700 MB mỗi phần). Dedup vòng 2 (10) gộp lại để bắt trùng giữa các phần.

## 1. Kiểm kê và trích lớp chữ

PDF trùng nội dung được gom lại theo sha256 (VJOL: 201.826 file → 190.661 nội dung khác nhau; VISTA: 283.261 → 273.158). PyMuPDF đọc mọi trang và gán `method` cho từng trang:

| `method` | Ý nghĩa |
|---|---|
| `text` | có lớp chữ dùng được |
| `tcvn3` | font tiếng Việt đời cũ (TCVN3), đã đổi sang Unicode |
| `empty` | trang trắng |
| `needs_ocr` | ảnh scan hoặc không có lớp chữ, chờ OCR |

Kết quả ghi thành checkpoint JSON theo sha256 của PDF. Nhiều tiến trình chia việc bằng khoá file, nên bị ngắt giữa chừng thì chạy lại chỉ làm phần còn thiếu.

Số đo (2026-11-19): VJOL 1.509.757 trang, trong đó 76,5% là `text` và 12,5% (189.178 trang) là `needs_ocr`. VISTA 1.626.494 trang, trong đó 37,8% là `text` và **62,2% (1.011.191 trang) là `needs_ocr`**, vì nhiều bài VISTA là scan trước 2009 hoặc mang lớp chữ do phần mềm OCR đời cũ tạo (không dấu).

## 2. Dò trang và bài có chữ hỏng

Nhiều PDF có lớp chữ trông giống tiếng Việt nhưng sai (ví dụ "Baỷng, hieọu"), do font nhúng ánh xạ sai mã. Bộ dò dùng 7 tín hiệu trên từng trang; trang bị nghi nếu ít nhất một tín hiệu vượt ngưỡng:

| Tín hiệu | Bắt kiểu hỏng |
|---|---|
| ≥ 2 dấu thanh trong một từ (≥ 5% từ) | "Baỷng, hieọu" (âm tiết đúng chỉ có tối đa một dấu thanh) |
| chữ hoa chen sau chữ thường (≥ 5% từ) | font lệch mã ASCII |
| ñ ö ï ø å (≥ 0,3% chữ cái) | font VNI |
| từ Latinh ngoài tập âm tiết Việt (≥ 30%) | sai dấu kiểu Windows-1258 |
| từ không dấu (≥ 2%) | mất dấu từng phần |
| "-" thay ư / ơ ("đ-ợc", "th- viện") | font mất chữ có râu |
| ký tự điều khiển (≥ 10%) | font ghi mã glyph thành ký tự điều khiển |

Ngưỡng cố ý hơi nhạy: OCR thừa một trang sạch gần như vô hại, bỏ sót một trang hỏng thì chữ rác vào kho. Cả bài bị đưa đi OCR khi: ≥ 30% trang chữ bị nghi; hoặc PDF do phần mềm OCR đời cũ tạo (ABBYY FineReader, ScanGate, OCR Manager, ORPALIS, GdPicture); hoặc các lỗi `tone_shift` / `dropped_letters` (dấu bị lệch, chữ rơi mất) xuất hiện ở ≥ 15% trang chữ.

Số bài phải OCR **toàn bài** (2026-11-19): VJOL 19.970 bài (≈ 10%), VISTA 185.472 bài (68%); cộng thêm 14.005 (VJOL) và 9.211 (VISTA) bài chỉ cần OCR một phần.

## 3. OCR chuỗi VLM (GPU): chưa chạy ở bản v0

Thiết kế: trang đi qua một chuỗi engine, mỗi bước có "guard" bắt trang hỏng hẳn (bị cắt cụt, rỗng, lặp vô hạn, chèn ảnh base64, chữ tiếng Anh meta):

1. **Qwen3-VL-8B** chạy bằng vLLM (mỗi GPU một server), `temperature 0`, prompt chép nguyên văn, đọc từng cột, bảng ra HTML.
2. Trang bị guard báo chạy lại với `repetition_penalty 1,10`.
3. Vẫn lỗi thì dùng PaddleOCR (tìm dòng) + VietOCR (đọc dòng).
4. Vẫn lỗi thì bỏ trang (`flagged`, văn bản bị loại được giữ riêng để kiểm tra, không dùng).

Ước giờ GPU trên 4×A100: khoảng 8,5 giờ cho VJOL và khoảng 45 giờ cho VISTA (theo tốc độ đo trên một nguồn khác, chưa đo trên chính hai nguồn này).

**Hệ quả ở v0**: trang `needs_ocr` thành trang rỗng. Bài chỉ gồm trang scan gần như không còn chữ nên không đủ dài để vào kho; vì vậy VISTA (62% trang cần OCR) chỉ còn 37.972 bài trong kho, và cột `no_text_layer_pages` ghi số trang bị thiếu của từng bài. Cột phải của hình còn liệt kê những thứ khác chưa bật: chấm perplexity bằng Qwen3-0.6B, sửa "ư" mơ hồ bằng mô hình ngôn ngữ, embedding và bản đồ cụm, bộ lọc nhóm font xấu theo phần mềm tạo PDF.

## Checkpoint

`interim/{vjol,vista}_text/<sha256>.json` giữ từng trang (`text`, `method`, và với OCR còn có `tier`, `status`) cùng `extract_version`; đổi phiên bản thì checkpoint được làm lại. Mọi bước sau chỉ đọc file này.

## 4. Dựng bản ghi và làm sạch ở mức bài báo

Chạy trong bộ nhớ lúc đọc checkpoint, theo thứ tự:

| Việc | Chi tiết |
|---|---|
| Khôi phục "ư" | font cũ vẽ "ư" thành "-"; chỉ sửa khi kết quả là âm tiết Việt thật và có bằng chứng trong cả bài, chỗ mơ hồ ("ph-ơng") thì để nguyên |
| Bỏ bìa, mục lục, ban biên tập | trang đầu quá ngắn, trang mục lục |
| Bỏ tiêu đề tạp chí chạy | học từ chính bài, ở đầu và giữa trang, cắt ở mức dòng |
| Bỏ dòng rác | dòng dài gần như toàn từ không phải chữ Latinh hợp lệ |
| Bỏ phần Tài liệu tham khảo | có và không có tiêu đề mục; giữ tóm tắt tiếng Anh đứng sau |
| Bỏ dòng khuôn mẫu, khối tác giả | "Ngày nhận bài", "Received"... |
| Che thông tin cá nhân | email → `<EMAIL>`, số điện thoại → `<PHONE>` (chỉ che số có định dạng thật) |
| Bỏ tiêu đề / số trang lặp, ghép dòng | dòng lặp ≥ 3 trang, dòng chỉ có chữ số; ghép dòng xuyên ranh giới trang thành đoạn |

## 5. Nối metadata

Metadata được nối theo luồng một lượt: `article_id` (VJOL) hoặc `publication_id` (VISTA). Gắn tiêu đề, tạp chí, năm, DOI hoặc ISSN, từ khoá, lĩnh vực. Với VISTA, mỗi PDF là một bản ghi; PDF thuộc nhiều bài thì ghi `publication_ids` và `shared_pdf`. Cột `metadata_found` cho biết có nối được hay không. `rights_status = unknown` ở mọi bản ghi (xem README.md).

## 6. prepare: chuẩn hoá, xoá dòng lặp, cắt đoạn

- Chuẩn hoá Unicode NFC, bỏ ký tự vô hình, đổi ký tự font Symbol sang Unicode. Không sửa nội dung (không viết lại, không sửa số liệu hay tên).
- Xoá dòng lặp: dòng ngắn lặp từ 3 lần chỉ giữ lần đầu, bỏ dòng số trang.
- Cắt đoạn theo token Qwen3: mục tiêu 1.024 token, tối đa 2.048; đoạn cuối dưới 256 token gộp vào đoạn trước. Chỗ cắt ưu tiên dòng tiêu đề, rồi dòng trống, rồi hết câu.
- Mỗi đoạn mang hash của **cả bài gốc**, để khử trùng lặp theo bài chứ không theo đoạn riêng lẻ.

## 7. language: nhận diện ngôn ngữ

fastText `lid.176` chạy theo từng đoạn văn; `language` là ngôn ngữ chiếm nhiều chữ cái nhất, `lang_score` là độ tin cậy gộp theo chữ cái. Kho giữ **tiếng Việt và tiếng Anh**; đoạn thuộc ngôn ngữ khác bị loại (`lang_not_allowed`). Bài song ngữ nằm trong cùng đoạn và `language` là nhãn của cả đoạn.

## 8. quality: điểm 0–100, band, reason code

Điểm bắt đầu từ 100 và bị trừ theo lỗi. Lỗi cứng đẩy đoạn xuống band D (bị loại): `too_short` (dưới 80 từ), `low_alpha`, `garbled_font` (≥ 8% từ), `lost_diacritics`, `reversed_text`, `lost_letters`, `odd_words`, `private_use_chars`, `replacement_chars`, `repeated_ngrams`, `duplicate_lines`. Lỗi mềm chỉ trừ điểm: `repetitive`, `digit_heavy`, `symbol_heavy`, `low_diacritic`, `low_lang_score`... Một số nhãn chỉ ghi chú, không trừ điểm: `mixed_language`, `reference_list`.

| Band | Điểm | Trong kho |
|---|---|---|
| A | ≥ 85 | có |
| B | ≥ 70 | có |
| C | ≥ 55 | có (dùng thận trọng) |
| D | còn lại | không |

Bốn bộ đo `joined_words`, `gibberish`, `tone_shift`, `dropped_letters` mới chỉ ghi số đo, chưa dùng để loại đoạn (chờ ngưỡng từ bộ nhãn chuẩn). Mọi ngưỡng là bản đầu, chưa tinh chỉnh.

## 9. dedup vòng 1 (trong từng phần)

Khử trùng lặp theo **bài gốc**, lần lượt:

1. **Exact**: trùng sha256 văn bản.
2. **Fuzzy**: MinHash 128 hoán vị, shingle 5 từ, LSH 16 băng × 8 hàng, xác nhận Jaccard ước lượng ≥ 0,8.
3. **Bao hàm**: bài có ≥ 3 đoạn văn dài mà ≥ 80% nằm trong một bài lớn hơn.
4. **Đoạn y hệt**: đoạn có văn bản giống hệt một đoạn tốt hơn ở bài khác.

Mỗi họ trùng giữ một bản, ưu tiên VJOL hơn VISTA, rồi theo điểm chất lượng. Số đo của VISTA (2026-11-19): 471.778 đoạn vào, giữ 194.432, loại 269.848 do trùng và 7.498 do chất lượng. Tỉ lệ loại do trùng cao vì khoảng 20% tiêu đề VISTA cũng có ở VJOL và nhiều PDF VISTA dùng chung cho nhiều bài.

## 10. dedup vòng 2 toàn cục

`scripts/dedup_global.py` gộp "kho dấu vân tay" (MinHash và sha256, **không chứa văn bản**) của mọi phần và cả hai nguồn, rồi tính lại họ trùng toàn cục. Vòng này bắt trùng giữa các phần và giữa VJOL với VISTA, và gắn `dedup_family_id` cho mỗi họ. Kết quả là `verdict.parquet`, chỉ đánh dấu, chưa xoá gì.

## 11. finalize: áp verdict và xuất kết quả

Từng phần chạy lại với `--global-verdict` để áp kết quả vòng 2, rồi xuất:

- `clean.parquet`: chỉ các đoạn được giữ.
- `split_bucket = băm(dedup_family_id) % 100`: cắt train/val/test sau này theo họ trùng, để các bài gần trùng luôn rơi cùng một phía. Kho **không** chia sẵn train/val/test.
- Audit: tỉ lệ có đủ lineage (`source_key`, `source_path`, `source_sha256`), phễu theo nguồn, đếm email / số điện thoại còn sót (chỉ đếm, không sửa); `report.html`.

## 12. Kết quả trên Hugging Face

| config | số dòng | token (Qwen3) |
|---|---|---|
| `vjol` | 905.636 đoạn của 166.164 bài | 1.017.171.144 |
| `vista` | 194.432 đoạn của 37.972 bài | 216.990.130 |


## Những gì chưa làm

- OCR GPU các trang `needs_ocr` (bước 3), chấm perplexity, sửa "ư" bằng mô hình ngôn ngữ; bản cuối chạy lại từ bước 1.
- Công thức, bảng và bố cục nhiều cột chưa có bộ phân tích riêng.
- Ngưỡng cho bốn bộ đo chỉ-đo ở bước 8; lọc theo tỉ lệ âm tiết cho trang OCR dự phòng; bộ lọc nhóm font xấu.
- Embedding và dedup ngữ nghĩa.
