# medical_vi: bài y tế `quannguyen204/vietnamese_medical_corpus_dataset`

Trạng thái (2026-12-16): code + 6 vòng mẫu + subagent soát xong; chủ dự án duyệt chạy cả kho (NS-113); **đã chạy cả kho** (16 shard CPU, dedup toàn cục, finalize): `medical_vi_full_s{0..15}of16`, **76.720 đoạn / 80,81 triệu token Qwen3, 100% tiếng Việt, mọi doc_id duy nhất, lineage 100%**, band A 75.967 / B 742 / C 11. Chưa đẩy MinIO (chờ chủ dự án xác nhận), không đẩy HF.

## 1. Nguồn

- HF `quannguyen204/vietnamese_medical_corpus_dataset`, bản ghim `c935989c8d40523e052ebcbcbad4717576e1105f` (sửa lần cuối 2025-11-19). Không có giấy phép, không có thẻ dữ liệu. `rights_status` = `unknown`.
- 3 file parquet (178,7 / 176,2 / 99,6 MB, đã kiểm sha256), cột `title`, `content`. 151.622 dòng (50.541 / 50.541 / 50.540), 51 row group mỗi file. Không có giá trị rỗng. 11.019 `content` và 205 `title` chưa ở dạng NFC.
- Tải: `scripts/medical_vi/download.py` (kiểm sha256, trạng thái ở `state/medical_vi/`); kiểm: `scripts/medical_vi/check_raw.py` -> `processed/medical_vi_check/check_raw.json`. Raw ở `data/raw/medical_vi/`.

## 2. Số đo khác với bản khảo sát

| | khảo sát (`CC_C4_KHAO_SAT.html`) | đo thật |
|---|---|---|
| dòng | 151.622 | 151.622 |
| `content` khác nhau | "0 trùng" | **87.574** (64.048 dòng lặp nội dung, tối đa 38 lần) |
| ký tự | 829,8 triệu | 817,3 triệu cả bộ, **399,6 triệu** sau khi bỏ nội dung lặp |

`title` là một **câu hỏi kiểu FAQ gắn vào bài** (63% kết thúc bằng "?"), không phải tiêu đề bài; cùng một bài xuất hiện dưới nhiều câu hỏi. Cặp (title, content) không lặp, nên khảo sát đếm không ra. Hệ quả: số token ước tính trong `DU_KIEN_TOKEN` (~0,25 tỷ) **quá cao khoảng gấp đôi**; đo trên mẫu: ~9,1 triệu token giữ lại trên mỗi 1/17 bộ (xem mục 5), tức khoảng 0,15 tỷ trước dedup toàn cục với nguồn khác.

Thành phần (trên 87.574 bài khác nhau): Vinmec ~26 nghìn bài nhắc tên, Long Châu ~13,3 nghìn, BookingCare ~3,3 nghìn; 27% có câu mời đặt lịch / hotline; 1.064 hồ sơ bác sĩ; 3.379 bài Long Châu còn chân trang; 6.408 bài dưới 300 ký tự.

## 3. Các bước xử lý (code ở `vi_corpus/medical_vi/`)

Văn bản của bản ghi = cột `content`; `title` giữ trong `meta`. Ingest `parquet_rg` chia theo row group (`k % N`), `doc_id` theo số dòng trong file.

1. `clean.py` (`CLEAN_VERSION` 9), theo thứ tự: NFC -> `reflow` (nối dòng bị ngắt quanh liên kết, nối chữ cái đầu từ bị tách sang dòng riêng: "m" + "áy") -> `cut_longchau_footer` (menu, "Đã kiểm duyệt nội dung", danh sách "Các bài viết liên quan") -> `drop_cta_and_repeats` (hai mẫu mời đặt lịch của Vinmec, câu có dấu hiệu mạnh như HOTLINE / MyVinmec / "tải ứng dụng", câu lặp liền nhau) -> `drop_see_more` (đuôi "XEM THÊM", khối "XEM THÊM:<tiêu đề>" chen giữa bài, dòng "Xem thêm: ...") -> `drop_credits` (dòng "Bài viết được tư vấn / tham vấn chuyên môn bởi <bác sĩ ... Vinmec>" và "Được giải đáp bởi Bác sĩ ..."; chủ dự án chốt bỏ vì không giúp việc huấn luyện) -> `drop_asker` (tên + năm sinh người hỏi trước "Trả lời") -> `split_glued` -> che thông tin cá nhân dùng chung với HPLT 2.0 (`hplt2.pii`).
2. `glue.py` (`GLUE_VERSION` 5): tách chữ dính ("thainhững" -> "thai những", "virusviêm" -> "virus viêm"). Chỉ tách khi cách tách duy nhất và mọi mảnh là âm tiết tiếng Việt hợp lệ (kiểm theo phụ âm đầu + vần + phụ âm cuối + thanh), hoặc khi một mảnh nằm trong danh sách đóng `FOREIGN_TERMS` (thuật ngữ / tên nước ngoài hay gặp). Lần thử đầu đoán "từ nước ngoài" theo hình dạng chữ sai nhiều ("vàinsulin" -> "vài nsulin"), nên bỏ. Sau soát (NS-112): chỉ nhận cách tách 2 mảnh, mảnh không dấu dài >= 3 chữ, không lẫn hoa thường giữa mảnh, và danh sách `KEEP_WHOLE` (magiê, nitơ, nơron, sôcôla, canxi...); trước đó "magiê" -> "ma giê", "Khốiu" -> "Khố iu". Mức sửa ~3,9 lần / 1.000 từ.
3. `page_kind()` đọc chữ gốc (trước khi làm sạch), ghi `meta.page_kind`: `profile` (hồ sơ bác sĩ / chuyên gia "(Tư vấn từ xa)"), `clinic` (trang cơ sở, bài liệt kê cơ sở kèm "Địa chỉ: / Giờ làm việc:", trang gói khám, lời mời đặt lịch BookingCare) hoặc rỗng.
4. Profile `PROFILES["medical_vi"]`: `web_checks`, `take_all`, `cross_line_clean=False` (**bắt buộc**: 42% dòng là nội dung lặp, xoá dòng lặp xuyên văn bản sẽ xoá nhầm), `nodiac_hard` 0,05. `SOURCE_PRIORITY` 13.
5. Stage `content` (`vi_corpus/medical_vi/provider.py`, `PROVIDER_VERSION` 1): đoạn của bài `profile` / `clinic` bị loại với mã `content_provider_ad`. Nguồn này được **miễn** chấm từ khoá người lớn / cờ bạc (`EXTRA_EXEMPT` trong `content.py`) vì bài sức khỏe sinh sản dính từ khoá.
6. Vân tay: khoá `medical_clean` (ingest) và `medical_provider` (content) chỉ xuất hiện khi mix có `medical_vi`. Đã so `stage_params` của 9 mix khác (SEA, phap_luat, vjol, bkai, tmnam20, hplt2, finepdfs, giao_trinh, anle) giữa cây mã `pipeline` và cây này: **giống hệt**. `keywords.json` không sửa.

Subagent soát độc lập (Sonnet 5.5, high, 2026-12-16) kết luận **ĐẠT CÓ ĐIỀU KIỆN**: vân tay 19 mix x 7 stage không đổi, test đạt; lỗi vừa đã sửa ("Xem thêm:<Tiêu đề>" dính liền ở 1,1% đoạn, tách chữ dính nhầm từ phiên âm, nối nhầm dòng đánh số vào chú thích ảnh, `page_kind` chưa NFC). Các lỗi nhẹ cố ý không sửa: câu có "HOTLINE 115" / "bấm số cấp cứu" bị xoá cùng khuôn CTA (20 câu / 3.000 bài, đa số là khuôn Vinmec thật); "Bệnh viện Chợ Rẫy (2019) Trả lời" mất tên; dòng "Xem thêm" đứng riêng xoá luôn dòng ngắn sau nó; bài có hai bản lặp trong cùng `content` bị loại `repetitive` (~0,3% đoạn loại chất lượng).

Chạy: `scripts/run_pipeline.py --mix medical_vi=1 --take-all --shard I/N --embedder none --no-knowledge --until content`; cả kho: `make pipeline-cpu ROOT=data SOURCES=medical_vi SHARDS=N`.

## 4. Lỗi tìm thấy và cách xử lý

| lỗi | xử lý |
|---|---|
| nội dung lặp tới 38 lần dưới các câu hỏi khác nhau | dedup chính xác bắt (khoảng 1.700-1.800 đoạn / 12.500 mỗi phần mẫu); `cross_line_clean=False` |
| câu mời đặt lịch / hotline (27% bài) | `drop_cta_and_repeats` |
| chân trang Long Châu | `cut_longchau_footer` |
| khối "XEM THÊM" (cuối bài và chen giữa bài) | `drop_see_more` |
| tên + năm sinh người hỏi ("Trần Hằng(1986) Trả lời") | `drop_asker` (regex ban đầu chậm thảm hoạ, đã viết lại theo từng token) |
| chữ dính ("bịrung nhĩ", "Vinmecđể") | `glue.py` |
| chữ bị ngắt giữa từ ("m\náy") | `reflow` |
| hồ sơ bác sĩ, trang cơ sở, bài "Top N phòng khám" | `page_kind` + `content_provider_ad` |
| bài tiếng Anh / phần tài liệu tham khảo tiếng Anh | stage language (`lang_not_allowed`) |

## 5. Các vòng mẫu (shard khác nhau, seed khác nhau, thư mục `data/scratch/medical_review/`)

| vòng | shard / seed | đoạn | giữ cuối | trùng | loại chất lượng | loại content |
|---|---|---|---|---|---|---|
| 1 | 3/17, 11 | 13.135 | 9.367 | 2.473 | 189 | 1.106 |
| 2 | 8/17, 12 | 12.311 | 7.694 | 1.745 | 314 | 2.558 |
| 3 | 13/17, 13 | 12.433 | 7.595 | 1.777 | 385 | 2.676 |
| 4 | 5/17, 14 | 12.644 | 7.208 | 1.831 | 864 | 2.741 |
| 5 | 5/17, 14 (kiểm luật XEM THÊM mới) | 12.643 | 7.207 | 1.831 | 864 | 2.741 |
| 6 | 10/17, 15 (sau các sửa của soát) | 12.565 | 7.577 | 1.864 | 340 | 2.784 |

Ghi chú đọc kiểm (Claude đọc tay; mẫu nhỏ, sai số lớn, không phải số đo toàn kho):
- `too_short` (đoạn dưới ngưỡng từ): vòng 3-4 phần lớn là câu trả lời Q&A một vài câu thật (30-50 từ, nội dung y khoa đúng) và loạt câu trả lời một câu về nuôi dạy con trông như văn bản sinh tự động ("Dạy con ..."). Loại đúng theo luật chung; **câu hỏi cho chủ dự án**: có nới ngưỡng cho Q&A ngắn không.
- `lang_not_allowed`: bản tiếng Anh của bài BookingCare và đuôi tài liệu tham khảo tiếng Anh; đúng, nhưng một đoạn tiếng Việt có đuôi tiếng Anh dài bị loại theo.
- `content_provider_ad`: đa số đúng (hồ sơ bác sĩ, trang cơ sở, bài liệt kê cơ sở). Khoảng 10% mẫu đọc ở vòng 4 là đoạn có thông tin y khoa thật nằm trong bài liệt kê cơ sở (mất vì loại theo cả bài, không theo đoạn).
- Dedup chính xác: 28/28 cặp đọc ở vòng 1 giống hệt; trùng gần đúng (fuzzy) rất ít (~50 / vòng), chưa đọc đủ 20 cặp.
- Còn sót trong đoạn giữ (vòng 5, 7.207 đoạn): "XEM THÊM" 6 (0,08%), đoạn có "Quý khách" 52 (0,72%, phần lớn quảng cáo dịch vụ trong thân bài; cố ý giữ), dòng lẻ phụ âm 2 (0,03%), HOTLINE 0, tên người hỏi 0.
- Vòng 6 (mã đã sửa theo soát, 7.577 đoạn giữ, 8,12 triệu token): "Xem thêm:" 10 (0,13%), "XEM THÊM" 8 (0,11%), "Quý khách" 33 (0,44%), HOTLINE 0, dòng lẻ phụ âm 2. Dòng "Được giải đáp bởi / tư vấn chuyên môn bởi <tên bác sĩ>" (tên bác sĩ công khai, không che) ở 3,2% đoạn giữ.
- Đọc kiểm độc lập của subagent (mẫu nhỏ, sai số lớn): 40 đoạn giữ -> 35 tốt, 5 (12%, khoảng thô 4-26%) còn quảng cáo cơ sở / tiểu sử; 25 đoạn `content_provider_ad` -> 25/25 đúng loại (oan 0-2/25); 25 đoạn loại chất lượng -> chủ yếu `too_short` (câu trả lời ngắn). Claude đọc 40 đoạn giữ vòng 6: cũng ~5/40 quảng cáo / tiểu sử. Cặp fuzzy: subagent đọc 24 cặp ở vòng 5, toàn trang hồ sơ / gói khám gộp nhầm (Nam/Nữ, Gold/Platinum) nhưng đều thuộc loại bị `content_provider_ad` loại sau đó, nên hậu quả lên bản giữ gần bằng 0; vòng 6 chỉ có 2 cặp fuzzy.
- Token: tỉ lệ nội dung khác nhau toàn bộ là 57,8% (87.574 / 151.622), mẫu trong shard chỉ thấy ~14% đoạn trùng vì cùng nội dung rải ở các shard khác; dedup toàn cục sẽ bỏ thêm, nên ~0,15 tỷ là **cận trên**, ước còn ~0,10 tỷ sau dedup toàn cục (chưa đo).
- Chưa bắt được: quảng cáo cơ sở viết thành bài (vd "Niềng răng tại ..."), hồ sơ chuyên gia tâm lý không có "(... từ xa)", vài đoạn giữa của bài liệt kê.

## 6. Chưa làm / chờ quyết định

Xem báo cáo cuối vòng gửi chủ dự án. Mục "*Claude chọn, chờ duyệt*" ghi ở `DECISION_LOG.md` (NS-112).

## 7. Chạy cả kho (2026-12-16)

- Shards: 16 phần theo row group (`k % 16`), `--until dedup`, ~5 phút; đỉnh RAM mỗi phần ~1,5 GB; không phần nào lỗi.
- Dedup toàn cục: `scripts/dedup_global_scale_seq.py --interleave --no-thp --out data/processed/dedup_global_scale_medical` trên 2.603 file (340,5 triệu văn bản sống), ~6 giờ 20 phút, RSS đỉnh ~430 GB. Phần `medical_vi` bị loại do trùng: 55.089 văn bản. Mọi phần khác trong `duplicates_by_source` giống lần chạy hplt2 trước, **trừ** fineweb2_vi +200, hplt2_vi +44, sea_pile_v2 +11 (do văn bản y tế làm cầu nối giữa hai nhóm trùng gần đúng, hoặc kho đổi giữa hai lần chạy; chưa phân biệt). SEA đã giao dùng verdict cũ, không chạy lại.
- Finalize: `clean.parquet` ở `data/processed/pipeline_runs/medical_vi_full_s{i}of16/` (16 x ~33 MB). Kết quả: 76.720 đoạn, 80.813.201 token; `rights_status` unknown.
- Số token thấp hơn ước ~0,10-0,15 tỷ vì dedup toàn cục + loại quảng cáo cơ sở; con số thật ~0,08 tỷ.

## 8. Giao MinIO (2026-12-16)

Chủ dự án xác nhận ok. Đã đẩy bằng rclone (`--transfers 4 --checkers 8 --s3-upload-cutoff 20M --s3-chunk-size 16M`), đích trống từ trước, chạy `--dry-run` trước:

- `minio:datacrawl/raw/medical_vi/`: `README.md`, `.gitattributes`, 3 file `data/train-0000X-of-00003.parquet` (433 MiB), bỏ `.cache`.
- `minio:datacrawl/processed/medical_vi/cpu/`: 16 file `train-0000I-of-00016.parquet` (mỗi file là `clean.parquet` của shard I).
- Kiểm `rclone check --size-only`: 0 khác biệt (5 và 16 file khớp). Không đẩy HF (NS-70). Không xoá dữ liệu local.
