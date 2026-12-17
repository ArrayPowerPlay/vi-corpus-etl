# `wiki_vi`: giữ `wikimedia/wikipedia` hay đổi sang `HuggingFaceFW/finewiki`?

Ngày đo: 2026-12-08. Đo trên toàn bộ bản tiếng Việt của cả hai (không lấy mẫu, trừ chỗ ghi rõ). Không sửa gì trong repo.

> **Cập nhật 2026-12-17**: kết luận đã được chủ dự án chốt (NS-75, 2026-12-08): dùng FineWiki (B) cho `finewiki_vi`; đã có adapter + làm sạch (`vi_corpus/finewiki/`) và đã chạy cả kho (32 phần, 1.432.196 đoạn / 458,3M token Qwen3), giao MinIO `processed/finewiki_vi/cpu/`, chưa lên HF. Chi tiết xử lý: `SOURCES.md` mục "Xử lý `finewiki_vi`".

- A = `wikimedia/wikipedia`, `20231101.vi`, revision `b04c8d1ceb2f5cd4588862100d08de323dccfbaa`
- B = `HuggingFaceFW/finewiki`, `data/viwiki/`, revision `8bd13e72e6a002407649b3e898535f42ceb1aeb9`

## 1. Khuyến nghị

**Đổi sang FineWiki (B)**, kèm một bước làm sạch riêng khi ingest (mục 7). Không nạp B nguyên trạng.

Lý do chính: A xoá mọi thứ do bản mẫu (template) sinh ra và mọi công thức, để lại câu cụt kiểu "mọc cao đến , đôi khi tới ,". Loại lỗi này làm sai kiến thức và pipeline hiện tại khó phát hiện để loại. Lỗi của B phần lớn là thừa (sửa được bằng luật), trừ một lỗi mất nội dung ở một số ít bài (mục 4.2).

## 2. Hai bộ khác nhau ở đâu (theo dataset card)

| | A (wikimedia) | B (FineWiki) |
|---|---|---|
| Ngày dữ liệu | dump 2023-11-01 | snapshot HTML 2025-08 |
| Cách trích chữ | đọc **mã nguồn wikitext** bằng `mwparserfromhell` | đọc **HTML đã render** (Wikimedia Enterprise), datatrove + `mwparserfromhtml` sửa lại |
| Bản mẫu (template) | bị bỏ | đã được bung ra thành chữ |
| Bảng, công thức | card FineWiki nói A bỏ cả hai (đo thấy đúng) | giữ (bảng markdown, LaTeX, cờ `has_math`) |
| Mục Tham khảo / Liên kết ngoài | card nói đã bỏ; thực tế **còn tiêu đề và dòng thể loại** | bỏ |
| Bộ lọc | "cleaning to strip markdown and unwanted sections" | bỏ trang đổi hướng, định hướng, trang chủ yếu tiếng Anh, sai hệ chữ, trang cực ngắn không có infobox |
| Cột | `id, url, title, text` | `text, id, page_id, title, url, date_modified, wikidata_id, wikitext, infoboxes, has_math, version, bytes_html, ...` |
| Giấy phép (theo card) | CC BY-SA **3.0** + GFDL | CC BY-SA 4.0 + GFDL |

Hiểu đơn giản: wikitext là "bản thảo có chỗ điền tự động" (`{{convert|30|m}}`). A xoá luôn chỗ điền đó. B lấy trang như người đọc nhìn thấy, nên có "30 m (98 ft)".

## 3. Cả bộ

| | A | B (đã bỏ trùng `page_id`) |
|---|---|---|
| Số dòng | 1.288.680 | 1.279.087 (chỉ **1.275.846** bài khác nhau) |
| Token Qwen3 | **379,8 triệu** | **488,8 triệu** (478,0 không tính dòng tiêu đề) |
| Trung bình / trung vị token | 295 / 70 | 383 / 55 |
| p90 / p99 | 575 / 4.127 | 727 / 6.201 |

Phân bố độ dài (token thân bài; % số bài / % số token):

| Khoảng | A | B |
|---|---|---|
| < 50 | 20,5 / 2,7 | 58,2 / 5,6 |
| 50–100 | 49,9 / 11,5 | 17,1 / 2,9 |
| 100–200 | 10,7 / 5,0 | 5,2 / 2,0 |
| 200–500 | 7,8 / 8,5 | 6,7 / 5,9 |
| 500–1.000 | 5,1 / 12,3 | 4,9 / 9,3 |
| 1.000–3.000 | 4,4 / 24,9 | 5,2 / 23,8 |
| >= 3.000 | 1,6 / 35,1 | 2,6 / 50,4 |

Bài ngắn của A "dài hơn" chỉ vì còn rác ở đuôi (ví dụ ở 4.4).

**Con số lớn hơn của B không phải toàn là văn xuôi:**
- Bảng trong B: 82.578 bài, **~130 triệu token (27%)**. Chỉ riêng khoảng trắng đệm cột đã ~17 triệu token.
- Đuôi rác của A (từ tiêu đề Tham khảo / Chú thích / Liên kết ngoài... đến hết bài; cắt thô): ~44 triệu token (12%).
- Bỏ cả hai thứ trên: A ~335 triệu, B ~360 triệu. Văn xuôi tương đương nhau.
- Ước tính 0,39 tỉ trước đây (mẫu 2.000 bài) thấp hơn thực tế: B là ~0,49 tỉ.

**Bài sơ khai theo khuôn** (không xác định được bài nào do bot; đây là đo theo khuôn câu):

| | A | B |
|---|---|---|
| Mở đầu "là một loài / chi / xã / tiểu hành tinh..." (regex thô) | 77,2% bài, 22,7% token | 77,6% bài, 14,4% token |
| Câu đầu cùng khuôn (che tên riêng và số) với >= 1.000 bài khác | 65,4% bài, 15,1% token | 65,6% bài, 8,9% token |

Hai bộ giống nhau về điểm này.

**Bài chỉ có ở một bên** (khớp theo `page_id`; chung 1.260.631 bài):
- Chỉ ở B: 15.215 bài, 25,8 triệu token; 14.990 là trang tạo sau (do **ngày dữ liệu**), dài (trung vị 724 token).
- Chỉ ở A: 28.049 bài, 7,5 triệu token. Mẫu 1.000 bài, hỏi API Wikipedia (trạng thái **hôm nay**): 44% trang định hướng, 25% đã thành đổi hướng, 8% đã xoá, **23% vẫn là bài** (ngoại suy ~6.400 bài B bị thiếu; trong ví dụ có nhiều trang bốc thăm giải quần vợt). Không biết thiếu do bộ lọc hay do snapshot.

## 4. So trên cùng bài

Để tách khác biệt do **cách trích chữ** khỏi do **ngày dữ liệu**: chỉ lấy bài chung mà `date_modified` < 2023-11-01, tức không ai sửa sau dump của A. Có **881.478 bài** như vậy (379.153 bài đã sửa).

| Token thân bài | A | B | B/A |
|---|---|---|---|
| Không sửa (chỉ do cách trích) | 122,1 tr | 128,8 tr | 1,06 |
| Đã sửa (cách trích + nội dung mới) | 250,3 tr | 323,5 tr | 1,29 |

### 4.1 Số và chữ do bản mẫu sinh ra (bài không sửa, phần văn xuôi)

| Bản mẫu trong wikitext | Số lần | A còn giá trị | B còn giá trị |
|---|---|---|---|
| `{{convert}}` / `{{chuyển đổi}}` | 13.145 | 23% (gồm cả trùng số tình cờ) | **99,7%** |
| `{{formatnum:}}` | 365 | 0,5% | 97,5% |
| `{{val}}` | 146 | 17% | 91% |
| `{{lang}}` (chữ nước ngoài) | 656 | 6% | 95% |
| `{{nowrap}}` | 89 | 11% | 99% |

**Cặp 1, "Abies amabilis":**

> A: `Là loài cây lá kim thường xanh mọc cao đến , đôi khi tới , với đường kính thân cây đạt , đôi khi tới .`
>
> B: `Là loài cây lá kim thường xanh mọc cao đến 30–45 m (98–148 ft), đôi khi tới 72 m (236 ft), với đường kính thân cây đạt 1,2 m (3 ft 11 in), đôi khi tới 2,3 m (7 ft 7 in).`

**Cặp 2, "Phương trình bậc hai"** (bài này B mới hơn, nhưng lỗi của A là do cách trích):

> A: `Phương trình bậc hai  có thể viết được thành .`
>
> B: `Phương trình bậc hai ax2 + bx + c = 0 có thể viết được thành (px + q)(rx + s) = 0.`

Công thức: A mất sạch. B giữ LaTeX (`{\displaystyle c^{2}=a^{2}+b^{2};}`), 3.392 bài có cờ `has_math`.

**Lỗi cả hai đều mắc:** số mũ bị dẹp (`x²` thành `x2`, `10<sup>6</sup>` thành `106`). Trong 37 bài thử có `10<sup>n</sup>`: A dẹp 23, B dẹp 26, không bài nào của B giữ dấu `^`.

### 4.2 Chỗ B tệ hơn: một số bài bị cụt, chỉ còn đoạn mở đầu

**Cặp 3, "Ikan bakar"** (không sửa từ 2023-05):

> A (4.128 ký tự), sau đoạn mở đầu còn: `Nguồn gốc và tính đại chúng ⏎ Nướng là một trong những phương pháp nấu ăn lâu đời nhất và sớm nhất để chế biến cá.` ...
>
> B (356 ký tự): hết ngay sau `...được gói trong lá chuối và nướng trên bếp than hồng.`

`wikitext` trong chính B vẫn có đủ các mục. "Thái Lý Phật" cũng bị như vậy. Chưa tìm ra nguyên nhân.

Mức độ:
- Bài không sửa có đoạn văn dài (99.418 bài): 0,7% mất ít nhất một đoạn, **0,5% mất hơn nửa**; tổng 1,2% số ký tự của các đoạn đó.
- Toàn bộ B, so `text` với `wikitext` (đo bằng heuristic, có thể báo thừa): trong 165.008 bài có mục chứa đoạn >= 200 ký tự, **4.935 bài (3,0%) thiếu ít nhất một mục**, 2.329 bài (1,4%) thiếu hết.

### 4.3 Rác và lỗi khác (% số bài có ít nhất một lần)

Cột "cùng bài" = 881.478 bài không sửa; "cả bộ" = toàn bộ.

| Loại | A cùng bài | B cùng bài | A cả bộ | B cả bộ |
|---|---|---|---|---|
| Còn tiêu đề Tham khảo / Chú thích / Liên kết ngoài... | **99,86** | 0,06 | 99,09 | 0,17 |
| Ngoặc rỗng `()` | 0,31 | 0,03 | 3,45 | 0,06 |
| Ngoặc cụt `(; ` `, )` | 0,22 | 0,01 | 1,55 | 0,04 |
| Khoảng trắng trước dấu câu (dấu hiệu mất chữ) | 1,21 | 0,44 | 2,61 | 1,19 |
| Sót cú pháp bảng wiki (`colspan=`...) | 0,25 | 0,01 | 0,41 | 0,01 |
| Thẻ HTML | 0,24 | 0,02 | 0,36 | 0,03 |
| Chú thích `[1]` còn trong câu | 0,07 | **0,97** | 0,16 | **2,60** |
| Thông báo lỗi / `Bản mẫu:X` | ~0 | 0,11 | ~0 | 0,20 |
| Đoạn lặp trong cùng bài | 0,02 | 0,02 | 0,07 | 0,09 |

Riêng B:
- `[n]`: 33.729 bài, 206.753 lần.
- Số trang trích dẫn dính sau câu (`...Bắc Kỳ, Liên bang Đông Dương.:96`): ~1.000 bài.
- `Bản mẫu:X` (bản mẫu không tồn tại): ~2.560 bài.
- Tiêu đề mục rỗng: 58.047 bài (4,5%).
- Dòng bảng lặp một giá trị ở mọi ô (do ô gộp): 27.705 dòng.
- **Trùng dòng:** 1.713 `page_id` xuất hiện nhiều lần (ví dụ "Hà Nội" 3 lần), thừa 3.241 dòng, **11,7 triệu token**.

### 4.4 Bảng, infobox, đuôi bài

- Bảng: A bỏ gần hết (0,06% bài có dòng kiểu bảng). B giữ (6,4% bài), ví dụ bảng khí hậu, diện tích và dân số phường của Hà Nội.
- Infobox: **không nằm trong `text` của cả hai**. B có thêm cột `infoboxes` có cấu trúc (1,19 triệu bài); muốn dùng phải tự ghép.
- Đuôi bài ngắn điển hình, "Rhionaeschna demarmelsi":

> A: `...mô tả khoa học đầu tiên năm 2003.\n\nChú thích\n\nTham khảo\n\nRhionaeschna\nĐộng vật được mô tả năm 2003`
>
> B: `...mô tả khoa học đầu tiên năm 2003.`

## 5. Khác biệt do ngày dữ liệu

- B thêm 14.990 trang mới (25,4 triệu token) và nhiều bài được viết thêm.
- Nội dung cập nhật hơn: "Hà Nội" A ghi "một trong năm thành phố trực thuộc trung ương", B ghi "sáu" (thêm Huế).
- 2025-08 vẫn là ngay sau đợt sáp nhập hành chính, bài có thể còn lẫn số liệu cũ và mới (thấy "63 tỉnh, thành" còn trong bài Hà Nội của B).

## 6. Phương án C: tự parse dump `viwiki-20261201`

`viwiki-20261201-pages-articles.xml.bz2` (~1,1 GB) đang có trên dumps.wikimedia.org (chỉ xem danh mục, chưa tải). Đây là wikitext, nên:
- Parse bằng `mwparserfromhell` sẽ lặp lại đúng lỗi của A.
- Muốn đúng phải tự bung bản mẫu và mô-đun Lua (dựng MediaWiki hoặc công cụ tương đương): công lớn, chưa thử.
- Được thêm ~16 tháng nội dung; ước đoán thô cỡ 10% token trở xuống, chưa đo.

Không đáng làm lúc này.

## 7. Nhược điểm của B và việc cần làm khi ingest

Nhược điểm: bài bị cụt (4.2); trùng `page_id`; sót `[n]`, `Bản mẫu:`, số trang; bảng chiếm tỉ trọng lớn; thiếu ~6.000 bài còn tồn tại; phụ thuộc một bản dựng của bên thứ ba (2025-08, không biết có cập nhật không); số mũ bị dẹp.

Việc cần làm (đề xuất, chưa code):
1. Giữ một dòng cho mỗi `page_id` (`version` lớn nhất).
2. Phát hiện bài cụt: mục có đoạn văn trong `wikitext` mà không có trong `text`. Bài bị: lấy bản A cùng `page_id` nếu chưa sửa (cắt đuôi), hoặc parse `wikitext`, hoặc chấp nhận chỉ giữ đoạn mở đầu.
3. Xoá `[n]`, `:số trang` sau dấu câu, dòng `Bản mẫu:...`, `{{#coordinates:}}`, tiêu đề mục rỗng, mục tham khảo còn sót; đổi `\xa0` thành khoảng trắng.
4. Đổi `{\displaystyle ...}` thành `$...$`. Cẩn thận: ngoặc `}}` trong LaTeX không phải template, bộ lọc quality không được tính là rác.
5. Bảng: bỏ khoảng trắng đệm, gộp ô lặp. Chủ dự án quyết giữ hay giới hạn bảng danh sách rất dài.
6. Chạy thử 10.000 bài: xem stage quality loại bao nhiêu bài ngắn / bài nhiều bảng, và dedup mờ có gộp nhầm các bài khuôn chỉ khác tên và số không. Sau đó mới đặt ngưỡng.
7. Ghim revision `8bd13e72...`.

## 8. Chưa kiểm được

- Nguyên nhân bài cụt; con số 3,0% theo `wikitext` chưa được rà tay.
- Độ đúng của số trong bảng markdown và của LaTeX (chỉ xem vài bài).
- Bài chỉ có ở A: vì sao B không có; phía "chỉ có ở B" chưa hỏi API (bị 429), chỉ dựa vào `page_id` mới.
- Trùng giữa `wiki_vi` với SEA-PILE (nhiều khả năng đáng kể, chưa đo).
- Chưa chạy B qua pipeline của dự án.
- Các phép đo dùng regex và so chuỗi con, là xấp xỉ; không đánh giá độ đúng sự thật của nội dung.

## 9. Tái lập

Script ở `/tmp/claude-0/s/617621692719/scratchpad/wiki_compare/scripts/` (`dl.py`, `scan.py`, `stats.py`, `same.py`, `trunc.py`, `fw.py`, `tail.py`, `misc.py`, `api.py`, `pairs.py`); dữ liệu tải về ở `.../wiki_compare/downloads/` (~3 GB); kết quả trung gian ở `.../wiki_compare/out/`.
