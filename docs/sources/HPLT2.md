# HPLT 2.0 `vie_Latn` (`hplt2_vi`): dữ liệu, cách xử lý, nhật ký vòng

> Trạng thái 2026-12-14: code và test xong, đã lặp 7 vòng mẫu (vòng 6-7 do chủ dự án duyệt thêm), được một subagent soát lại (mục 4b); **chưa chạy cả kho, chưa đẩy đi đâu** (mục 7).
> Quy trình: [`../design/QUY_TRINH_XU_LY_NGUON.md`](../design/QUY_TRINH_XU_LY_NGUON.md). Số ở đây là **đo trên mẫu**, không phải cả kho.

## 1. Dữ liệu

- HPLT 2.0 "cleaned", `vie_Latn_1..5`, tải 2026-12-08 (NS-84) về `data/raw/hplt2_vi/`: 1.136 file parquet, 100.746.136 bài, 101.092 row group, 269,7 GB (252 GB trên đĩa), một schema.
- Cột dùng: `text` (chữ), `u`, `ts`, `collection`, `id`, `doc_scores` (vào `meta` thành `url`, `date`, `dump`, `id`, `wds`).
- Crawl 2012-2023 (Common Crawl và Internet Archive). Mẫu 281 nghìn bài: mọi bài `filter=keep`, robots cho phép, `lang=vie_Latn`, điểm WDS 5-10, gần như không bài nào dưới 60 từ.
- Thông tin cá nhân: cột `pii` của HPLT chỉ đánh dấu email và IP, không đánh dấu số điện thoại. **Chủ dự án chốt che** (2026-12-14): `vi_corpus/hplt2/pii.py` che email, số điện thoại, số giấy tờ, tài khoản, biển số ở ingest; mã số thuế / doanh nghiệp được giữ. Còn sót một phần nhỏ số viết lạ và số nước ngoài.
- Row group gom nhiều trang cùng một site, nên `--shard` cho mẫu rất lệch. Mẫu kiểm dùng `scripts/hplt2/make_sample.py` (lấy dòng ngẫu nhiên từ 200 file ngẫu nhiên).

## 2. Đi qua pipeline chung

`ingest -> prepare -> language -> quality -> dedup (vòng 1) -> dedup vòng 2 toàn cục -> content -> finalize --no-knowledge`. Không OCR, không GPU.

| Chỗ | Làm gì |
|---|---|
| `registry.py` | `hplt2_vi`, `parquet_rg`, `raw/hplt2_vi`; gói dữ liệu CC0, chữ gốc thuộc bên thứ ba |
| ingest | `vi_corpus/hplt2/clean.py`; vân tay khoá riêng `hplt2_clean` |
| hồ sơ | `web_checks=True`, `cross_line_clean=False`, `take_all=True`, `nodiac_hard=0,05`, `junk_min_share=0,05` |
| `SOURCE_PRIORITY` | **11**, thấp nhất (*Claude chọn, chờ duyệt*): trùng thì giữ bản của nguồn khác, nên verdict của nguồn đã giao không đổi vì ưu tiên |
| chia phần | thêm vào `SHARDABLE`; row group thứ k thuộc phần k % N |
| `content` | lọc từ khoá người lớn / cờ bạc chung, lớp rác web của FineWeb-2 (`vi_corpus/fineweb2/junk.py`), và luật trang cửa sinh tự động chỉ cho HPLT (`vi_corpus/hplt2/doorway.py`) |

Vân tay các nguồn khác không đổi (so tham số mọi stage trước và sau khi sửa).

## 3. Luật thêm cho HPLT

| Luật | Làm gì | Vì sao |
|---|---|---|
| `clean_hplt2` | khôi phục chữ giả; bỏ gạch đầu dòng rỗng và dòng giao diện diễn đàn / trang web còn sót (dòng ≤ 90 ký tự, khớp trọn dòng); che thông tin cá nhân | 8,7% bài có dòng `- ` rỗng; ô quyền đăng bài, "Đang tải...", "[ad_1]" |
| khối liên quan (`drop_related`) | bỏ tiêu đề "Tin liên quan" / "Bài viết cùng chuyên mục"... và chuỗi dòng tiêu đề ngay sau (dừng ở câu văn đầu tiên, tối đa 40 dòng); bỏ dòng ">> <tiêu đề>", "Xem thêm: ..." | bỏ khoảng 0,7% số chữ; tiêu đề khối trong đoạn giữ từ khoảng 1,6% còn 0,14% |
| `junk_min_share=0,05` | chỉ loại `math_font_junk` khi chữ lạ ≥ 5% | bài thật có tên tiếng Thái, Ả Rập (Wikipedia) bị loại oan |
| lớp rác web | dùng lại của `fineweb2_vi`: bài bị máy thay từ, chữ giả, trang spam, trang cờ bạc / khiêu dâm theo URL | trên mẫu HPLT các đoạn bị gắn đều đúng |
| `content_doorway` | loại URL do máy sinh trên tên miền Âu (không phải blogspot / wordpress): đường dẫn chỉ gồm số và tên tháng / thứ (đuôi `.html`, hoặc có số 4-10 chữ số không phải năm), dạng `/vnN/.../N.html`, trang gốc `?p=N` (chỉ .pl .nl .be) | trang spam trên tên miền hết hạn (máy nghiền đá, găng tay, bỉm, bài cóp): khoảng 0,8% đoạn còn giữ; đoạn đọc tay đều đúng là trang loại này |

## 4. Nhật ký vòng

Mỗi vòng là khoảng 17.700 bài ngẫu nhiên (seed khác nhau).

| Vòng | Đoạn | Band D | `content` loại | Trùng | Thấy gì, sửa gì |
|---|---|---|---|---|---|
| 1 | 21.846 | 484 | 491 | 2 | dòng giao diện, `math_font_junk` oan, rác web lọt -> thêm ba luật đầu ở mục 3 |
| 2 | 21.737 | 371 | 680 | 7 | đạt tiêu chí trên phần đã đọc |
| 3 | 21.530 | 389 | 870 | 4 | phát hiện lớp trang cửa sinh tự động -> thêm `content_doorway` (chạy lại `content` cả 3 mẫu: 952 / 830 / 1.006) |
| 4 | 21.519 | 355 | 1.098 | 3 | đạt |
| 5 | 21.812 | 405 | 1.026 | 2 | đạt (hai vòng liên tiếp cùng một code) |

Lần chạy thử một phần liền nhau (100.965 bài, `--shard 5/1000`): 124.120 đoạn; band D 2.384 (1,9%), trùng 81 (0,07%), `content` 5.334 (4,3%), **giữ 116.321 (93,7%), 109,1 triệu token**.
Suy ra cả kho khoảng **109 tỷ token trước dedup toàn cục** (một phần nhân lên, sai số chưa biết).

## 4b. Soát lại bởi subagent (Sonnet 5.5, effort high) và phần sửa sau đó

Không thấy lỗi code làm sai dữ liệu; vân tay nguồn khác khớp 20/20; chia phần không sót, không trùng. Đã sửa sau soát:

- `content_doorway` sót khoảng 0,16% đoạn (`?p=N`, `/vnN/`, đường dẫn số ngắn) -> `DOORWAY_VERSION` 2; đọc 40 đoạn mới bị bắt đều là trang spam.
- Dòng quyền diễn đàn còn lọt -> thêm mẫu, `CLEAN_VERSION` 3.
- Sửa các chỗ sai trong tài liệu: thông tin cá nhân (mục 1), ước đĩa (mục 7).

Các số ở bảng mục 4 là của code trước khi sửa. Số với code cuối:

- Mẫu mới seed 6: 22.096 đoạn, band D 387, trùng 3, `content` 924 (doorway 129), giữ 20.782 (94,1%).
- Phần 100.965 bài: giữ 116.177 đoạn (93,6%), `content` 5.478 (doorway 1.046), 108,9 triệu token (tính lại luật doorway trên kết quả cũ; chưa chạy lại luật làm sạch `CLEAN_VERSION` 3 trên phần này).

Vòng 6-7 (chủ dự án duyệt thêm): cắt khối liên quan và che thông tin cá nhân (`CLEAN_VERSION` 6). Vòng 7, seed 7: 21.637 đoạn, band D 408 (1,9%), trùng 7, `content` 922, **giữ 20.300 (93,8%)**, 18,9 triệu token.
Trong đoạn giữ: tiêu đề khối liên quan 0,14% (biến thể lạ), dòng ">>" 0,15%, dòng quyền diễn đàn 0,04%, HTML 0, email 0, số di động chưa che 0,22% (đọc 20 chỗ đều là mã số thuế / đăng ký kinh doanh, cố ý giữ), dấu chú thích `[n]` 1,4% (trích dẫn kiểu Wikipedia, giữ). Thời gian ingest tăng từ khoảng 80 giây lên khoảng 200 giây mỗi 100 nghìn bài.

## 5. Đọc kiểm (vòng 4, 5, 7, cộng các vòng trước)

| Nhóm | Đã đọc (vòng 4 + 5) | Kết quả |
|---|---|---|
| band D | 60 | phần lớn đúng (không dấu, lặp khuôn, ngoài tiếng Việt); nghi oan 1-2 |
| `content_doorway` | 40 | đều là trang cửa sinh tự động |
| gambling / adult / spun | khoảng 50 | đúng, 1 bài lịch sử gà chọi trên diễn đàn trường bị tính cờ bạc (ở mức ranh giới) |
| band A | 50 | đọc được; 2 đoạn rác nhẹ còn lọt (một bài máy xào, một trang thống kê SEO) |
| cặp trùng (lần 100 nghìn bài) | 45 | 44 đúng, 1 nghi ngờ (hai trang sản phẩm áo cưới cùng khuôn) |

Vòng 7: đọc 30 đoạn band D (khoảng 3 nghi oan: một nghị định lặp khuôn, một bài kinh, một bài thuốc hỏi đáp), 30 đoạn `content` (1-2 ở mức ranh giới: tin bóng rổ / soi kèo của báo thể thao), 45 đoạn giữ.

Mẫu đọc nhỏ (vài chục mỗi nhóm), đọc đoạn đầu và cuối mỗi bản ghi chứ không đọc trọn.

## 6. Còn lại, cố ý không sửa

- Trang đồ chơi tình dục, cờ bạc, truyện khiêu dâm dưới ngưỡng từ khoá: trong đoạn giữ, 0,15% nằm trên tên miền gợi ý rõ (phimsex, casino, kèo...), trong đó một phần là bài bình thường.
- Trang spam trên tên miền ngoài danh sách (`.com`, `.biz`), `?p=N` trên `.de` / `.fr`, và `id.html` có chữ trong đường dẫn: luật URL không bắt để tránh xoá trang thật.
- Khối liên quan còn sót biến thể lạ (0,14%); trang danh sách kết quả tìm kiếm / trang tag (khối đầu đề kèm sapô) không cắt được bằng luật dòng.
- Quảng cáo, trang sản phẩm, trang danh sách / tag / menu: subagent đọc 50 đoạn giữ thấy khoảng 1/3 thuộc loại này (mẫu nhỏ, đánh giá chủ quan). Theo NS-91 chỉ bỏ trang thuần bán hàng / quảng cáo bằng mô hình ở stage `content`, mô hình chưa có code.
- `content_gambling` loại oan một số tin công an và bản án về đánh bạc (khoảng 0,25% đoạn bị gắn cờ bạc; luật từ khoá dùng chung).
- Văn bản luật bị ngắt dòng cứng đôi khi bị `repeated_ngrams` loại.
- Bài "xào" bằng tiếng Anh theo khuôn (~0,01%), chân trang lời mời theo dõi.
- Chưa đo mức trùng với SEA, FineWeb-2 (dedup theo văn bản sẽ loại một phần khi chạy toàn cục).

## 7. Chờ chủ dự án trước khi chạy cả kho

1. Duyệt chạy cả kho.
2. Đĩa (ngoại suy từ mẫu; trống 207 GB): `05_dedup.parquet` cả kho khoảng 260 GB, chỉ mục dedup thêm khoảng 70 GB, `clean.parquet` khoảng 240 GB.
   Giữ hết ở local cần khoảng 570 GB, thiếu khoảng 360 GB. Giao cuốn chiếu (`scripts/hf/stream_deliver.py --minio --free-stages`) chỉ đỡ được pha finalize;
   trước dedup toàn cục đã cần khoảng 330 GB, **thiếu khoảng 120-150 GB**. Đề xuất: chạy `content` ngay cho từng phần rồi đẩy tạm `05_dedup` lên MinIO và xoá local,
   tải lại khi finalize (**chưa có code cho việc đẩy / tải tạm này**); hoặc chủ dự án cho xoá bớt dữ liệu local.
3. Dedup toàn cục: thêm khoảng 99 triệu văn bản vào 228 triệu đang có. Lần trước 228 triệu cần khoảng 300 GB RAM và treo nhiều lần (`TMNAM20_NEWS.md` mục 10);
   ngoại suy lần này khoảng 430 GB trên khoảng 500 GB đang trống. **Rủi ro thật**, chưa thử.
4. `SOURCE_PRIORITY` 11, `junk_min_share` 0,05, luật `content_doorway` (gồm `?p=N` trên .pl .nl .be).
5. Đã chốt: che thông tin cá nhân; làm thêm luật cắt khối liên quan.

Lệnh chạy (không dùng `STEP=all`: bước `dedup` trong đó gọi `dedup_global.py` bản cũ, và `VERDICT` mặc định trỏ về verdict cũ):

```bash
make pipeline-cpu ROOT=data SOURCES=hplt2_vi SHARDS=1000 JOBS=20 STEP=shards
make pipeline-cpu ROOT=data SOURCES=hplt2_vi SHARDS=1000 JOBS=20 STEP=content
uv run --no-sync python scripts/dedup_global_scale_seq.py --data-root data --out data/processed/dedup_global_scale_hplt2 --workers 16 --interleave --no-thp
make pipeline-cpu ROOT=data SOURCES=hplt2_vi SHARDS=1000 JOBS=20 STEP=finalize VERDICT=data/processed/dedup_global_scale_hplt2
```

Ước thời gian: phần 100 nghìn bài mất khoảng 42 phút (đo khi máy đang chạy việc khác), đỉnh 6,5 GB RAM; 1.000 phần, 20 phần song song thì khoảng 35 giờ, chưa tính dedup toàn cục (lần trước khoảng 3 giờ cho phần LSH) và finalize. Chạy 20 phần song song **chưa đo**.
