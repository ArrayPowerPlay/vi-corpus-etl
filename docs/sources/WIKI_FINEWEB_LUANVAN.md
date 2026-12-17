# Chiến lược lấy `wiki_vi`, `fineweb2_vi`, `luanvan_vnu`

> Viết 2026-12-08. **Đề xuất, chưa chốt, chưa có code, chưa tải cả kho.** Số đo lấy từ mẫu nhỏ trong ngày; chỗ nào ước tính hoặc chưa đo thì ghi rõ.
>
> **Cập nhật 2026-12-17**: phần đề xuất trên đã đổi. `wiki_vi` đã chốt là `finewiki_vi` (NS-75) và `fineweb2_vi` đã tải đủ; cả hai **đã chạy cả kho** (`finewiki_vi` 1.432.196 đoạn / 458,3M token; `fineweb2_vi` 55.187.917 đoạn / 53,79 tỉ) và giao MinIO (xem `SOURCES.md`). `luanvan_vnu` vẫn chưa có code, làm sau (NS-71). Các câu "chưa có code, chưa tải" bên dưới là tình trạng lúc viết.

## 0. Tóm tắt

| Nguồn | Cách lấy | Cần crawl web | Dung lượng | Token Qwen3 thô (ước tính) | Vướng |
|---|---|---|---|---|---|
| `wiki_vi` | tải parquet HF | không | ~2,2 GB | ~0,39 tỉ | chọn bản nào (mục 1) |
| `fineweb2_vi` | tải parquet HF | không | 130 GB | ~75 tỉ | đĩa, stage `content` |
| `luanvan_vnu` | REST API của DSpace | có | ~11 GB | ~0,2–0,4 tỉ | chỉ ~23% mục mở, phần lớn file ngắn |

Thứ tự đề xuất: `wiki_vi` → `luanvan_vnu` (tải nhẹ, chạy nền) → `fineweb2_vi` (sau khi giải quyết đĩa và `content`).

**Đĩa:** `/home/jovyan` còn 272 GB (đã dùng 95%); riêng `data/processed/pipeline_runs` chiếm 624 GB.

## 1. `wiki_vi`

> So sánh đầy đủ trên cả hai bộ: [`WIKI_SO_SANH.md`](WIKI_SO_SANH.md). Số đo đó thay cho ước tính từ mẫu ở dưới: FineWiki ~0,49 tỉ token (không phải 0,39), và cần bước làm sạch riêng (bài cụt, trùng `page_id`, sót `[n]`).

| Phương án | Ngày dữ liệu | Template (infobox, số liệu) | Công sức |
|---|---|---|---|
| A. `wikimedia/wikipedia`, `20231101.vi` (đang ghi trong SOURCES.md) | 2023-11 | parse từ wikitext, mất một phần | thấp |
| **B. `HuggingFaceFW/finewiki`, `data/viwiki/` (đề xuất)** | 2025-08 | đã render từ HTML | thấp |
| C. Dump `viwiki-20261201-pages-articles.xml.bz2` (1,17 GB), tự parse | 2026-12 | phải tự xử lý (`mwparserfromhell` bỏ template) | cao |

Dump HTML Enterprise công khai trên dumps.wikimedia.org dừng ở 2025-03 nên không dùng cho phương án C được.

Số đo bản B (2.000 bài): 1.279.087 bài, trung bình 301 token; 82% bài dưới 200 token nhưng chỉ chiếm 15% số token; ~71% mở đầu theo khuôn kiểu "là một loài / chi / xã / tiểu hành tinh" (đếm bằng regex, thô).

Việc làm:
1. Tải 2 file parquet vào `raw/wiki_vi/` bằng downloader SEA (`DatasetSpec` trong `OTHER_DATASETS`), ghim revision.
2. Thêm khoá `wiki_vi` vào `registry.py`, adapter (một bài = một bản ghi; giữ `title`, `url`, `wikidata_id`, `date_modified`), `rights_status=open`, CC BY-SA 4.0.
3. Chạy thử 10.000 bài: đo bao nhiêu bài khuôn bị quality loại, bao nhiêu bị dedup mờ gộp (MinHash có thể gộp các bài loài khác nhau chỉ khác tên). Sau đó mới đặt ngưỡng cho bài khuôn.

## 2. `fineweb2_vi`

Số đo: 30 file `train`, 130 GB, 61.064.248 văn bản, ~1.224 token/văn bản (mẫu 1 row group). Cột `text` chiếm ~97% dung lượng nên chỉ đọc vài cột không tiết kiệm được. Không lấy `vie_Latn_removed`.

**Trùng với SEA-PILE v2:** 15,2% URL của mẫu 20.000 văn bản có trong SEA-PILE v2 (so URL đã bỏ scheme và `www`). Đây chưa phải tỉ lệ trùng nội dung, và chưa so với SEA-PILE v1.

Cách tải: dùng lại downloader SEA (checkpoint theo file, kiểm sha256).

Cách xử lý khi đĩa chật:

| Phương án | Nội dung | Đánh đổi |
|---|---|---|
| **A. Theo lô (đề xuất)** | 3 lô × 10 file: tải → pipeline tới hết dedup → đẩy → xoá raw của lô | chạy lại một lô phải tải lại; vẫn cần thêm chỗ cho output |
| B. Dọn đĩa trước | xoá file trung gian / run đã đẩy xong | cần chủ dự án duyệt từng thư mục |
| C. Chỉ lấy một phần | ví dụ 10 file đầu (~25 tỉ token), đo tỉ lệ trùng thật rồi quyết | ít token hơn |

Nên làm C như bước đầu của A: chạy 1 file qua pipeline + dedup toàn cục với SEA, lấy số "còn bao nhiêu token mới" và dung lượng output, rồi mới tải tiếp. Dung lượng output và thời gian chạy **chưa đo**.

Lưu ý:
- Đặt `SOURCE_PRIORITY` sau SEA để trùng thì giữ bản SEA. Dedup bắc cầu vẫn có thể đổi verdict của vài văn bản SEA đã đẩy: phải so verdict cũ / mới.
- Mẫu cũ có 3–10% trang dính từ khoá cờ bạc và stage quality không bắt được. Nên code stage `content` (K-34 / K-35) trước khi chạy cả kho.
- Thêm ~75 tỉ token web sẽ làm tỉ trọng web càng lớn so với nguồn học thuật.

## 3. `luanvan_vnu` (repository.vnu.edu.vn, DSpace 7.4)

### 3.1 Số đo mới, khác với SOURCES.md

Mẫu 320 mục `Thesis` (40 trang kết quả ngẫu nhiên, 8 mục / trang):

- Mở ẩn danh: **74 / 320 = 23%** (trước: 31% trên 76 mục). Từ 2018 trở đi: 0 mục mở.
- 74 mục mở có 88 file PDF, tải được hết.
- **Trung vị 15 trang; 53 / 74 mục ≤ 30 trang; chỉ 20 mục ≥ 50 trang.** File ngắn có vẻ là tóm tắt hoặc trích đoạn (mới xem vài file).
- Trung bình ~24.000 token / mục. ~1% trang không có lớp chữ. 11 / 88 file nghi dùng font TCVN3 (dò thô); thấy 1 file khác mất chữ có dấu.

Ước tính cho ~50.400 mục luận văn / luận án: **~11.600 mục mở (khoảng 9.000–14.000), ~3.000 bản dài, ~0,2–0,4 tỉ token** (trước ghi ~15.700 mục, ~0,5 tỉ).

### 3.2 Chiến lược crawl

| # | Chiến lược | Kết quả kiểm | Vai trò |
|---|---|---|---|
| S1 | `GET /server/api/discover/search/objects?...&size=100&embed=accessStatus`: một request ra metadata + trạng thái mở của 100 mục | chạy được, ~6 s / request; ~505 request cho cả 50.400 mục | **chính** |
| S2 | S1 chia theo `f.itemtype` và khoảng năm, sắp theo ngày nhập kho | chưa thử | tránh phân trang sâu và lệch trang khi kho có mục mới |
| S3 | `sitemap_index.xml` (4 sitemap, file đầu 50.000 URL) | chạy được | đối chiếu độ đầy đủ với S1 |
| S4 | OAI-PMH `/server/oai/request` | chạy được, 100 bản ghi / 0,6 s, nhưng chỉ có **5.675** bản ghi | không dùng để lấy đủ; chỉ kiểm chéo |
| S5 | HTML render sẵn của trang mục | ~435 KB / trang | dự phòng khi API lỗi với một mục |
| S6 | Trình duyệt headless | không cần | bỏ |

Thêm `embed=bundles/bitstreams` vào S1 mất ~55 s / 100 mục, nên **không** nhúng bundles: gọi riêng `/core/items/<uuid>/bundles?embed=bitstreams` cho mục mở.

Luồng:
1. Liệt kê (S1 + S2) → lưu JSON nguyên byte vào `raw/luanvan_vnu/list/`.
2. Đối chiếu với S3; mục thiếu thì gọi lẻ.
3. Chỉ với mục `open.access`: lấy bundles → tải **mọi** file trong `ORIGINAL` (một luận văn có thể chia nhiều file) → kiểm `%PDF-`, kích thước, MD5 theo `checkSum`.
4. `manifest.jsonl` ghi mọi lần thử, ghi file nguyên tử; `kill -9` rồi chạy lại được (như `vi_corpus/vbpl/`).

### 3.3 Tốc độ

| Mức | Cấu hình | Thời gian ước tính | Ghi chú |
|---|---|---|---|
| Chậm | 1 kết nối, ≤ 2 req/s | ~4–5 giờ | mức đã ghi trong kế hoạch cũ |
| **Đề xuất** | 4 kết nối, trần chung 4 req/s; 1 kết nối cho request tìm kiếm | ~2–3 giờ | cần chủ dự án đồng ý nâng trần |

Nhanh hơn kế hoạch cũ (~12 giờ) chủ yếu nhờ S1, không phải nhờ bắn nhiều request.

Khi gặp trở ngại:

| Tình huống | Xử lý |
|---|---|
| Timeout, 5xx | thử lại sau 2 / 10 / 60 s, rồi ghi `persistent_error`, cuối đợt chạy lại |
| 429 | lùi theo `Retry-After`, giảm nửa tốc độ 5 phút |
| Trễ tăng gấp đôi | tự giảm số luồng; ưu tiên chạy ban đêm |
| 401 | mục bị hạn chế: ghi `restricted`, bỏ qua |
| 403 hàng loạt / bị chặn IP | dừng hẳn, liên hệ LIC |

### 3.4 Phần không làm

Không đăng nhập hay mượn tài khoản, không đoán URL file, không lấy bản dẫn xuất (`TEXT`, thumbnail) của mục bị hạn chế, không xoay IP hay giả trình duyệt để né chặn. NS-12 đã chốt chỉ lấy phần mở.

Muốn có thêm toàn văn thì đi đường hợp lệ:
1. Gửi LIC xin bộ dữ liệu hoặc quyền truy cập cho mục đích nghiên cứu (thư nháp chưa gửi). Đây là đường duy nhất tới ~77% còn lại.
2. Lấy thêm **loại tài liệu khác đang mở** trong cùng kho, cùng crawler (mẫu ~50 mục / loại):

| Loại | Tổng | Tỉ lệ mở | Mục mở (ước tính) |
|---|---|---|---|
| Article | 16.499 | 42 / 50 | ~13.800 |
| Conference Paper | 6.064 | 28 / 50 | ~3.400 |
| Working Paper | 1.546 | 33 / 50 | ~1.000 |
| Final Year Project | 3.622 | 13 / 50 | ~900 |
| Book | 18.393 | 1 / 50 | ~400 |

Token và độ trùng với VJOL của nhóm này **chưa đo**. Đây là mở rộng phạm vi so với NS-12, cần chủ dự án quyết.

### 3.5 Xử lý sau khi tải

- Dùng lại bộ xử lý PDF bài báo của VJOL / VISTA (`PaperLayout`), chạy `--no-ocr`; đổi TCVN3 bằng code của `tulieuvankien`; bộ dò chữ hỏng gắn `needs_ocr`.
- Gắn `meta.kind` (toàn văn / ngắn) theo số trang để sau này lọc.
- `rights_status=unknown` → quarantine. Chưa đọc được điều khoản sử dụng của kho.
- Che thông tin cá nhân (trang bìa, lời cảm ơn, lý lịch tác giả).

## 4. Cần chủ dự án quyết

1. `wiki_vi`: đổi sang FineWiki (B)? (đề xuất: có)
2. `fineweb2_vi`: chạy thử 1 file trước rồi quyết lượng lấy? (đề xuất: có) Có dọn đĩa không?
3. `luanvan_vnu`: trần 4 req/s? Lấy thêm Article / Conference / Working Paper mở?
4. Gửi thư cho LIC? User-Agent của crawler có kèm email liên hệ không, email nào?
