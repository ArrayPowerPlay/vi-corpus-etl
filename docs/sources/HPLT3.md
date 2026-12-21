# HPLT 3.0 `vie_Latn` (`hplt3_vi`): dữ liệu, cách xử lý, nhật ký vòng

> Trạng thái 2026-12-15: code + test xong, xong 5 vòng mẫu và một lượt soát độc lập, chờ chủ dự án duyệt. **Chưa chạy cả kho, chưa tải đủ raw, chưa đẩy gì.**
> Quy trình: [`../design/QUY_TRINH_XU_LY_NGUON.md`](../design/QUY_TRINH_XU_LY_NGUON.md). Số ở đây là **đo trên mẫu**.

## 1. Dữ liệu

- Bản phát hành: `https://data.hplt-project.org/three/sorted/vie_Latn/` (HF `HPLT/HPLT3.0` chỉ có README). 12 file `jsonl.zst`, **234,5 GB nén**, có md5 từng file. Theo nhà phát hành: 145,4 triệu văn bản, 475,6 tỷ ký tự.
- File chia theo điểm web-docs-scorer (WDS), mỗi file một khung zstd (muốn đọc giữa file phải giải nén từ đầu).
- Cột: `text`, `xml`, `u`, `ts`, `crawl_id`, `id`, `doc_scores`, `web-register` (nhãn thể loại), `cluster_size` (số bản gần trùng đã gộp), `pii` (chỉ email / IP), `filter` (mẫu 1,1 triệu bài đầu file: toàn bộ `keep`).
- Nhà phát hành đã bỏ trùng toàn cục và lọc; crawl 2012-2024 (Common Crawl, Internet Archive).
- Mẫu kiểm: 160 MB đầu của mỗi file (1,14 triệu bài, 12 dải điểm), rồi rút ngẫu nhiên 18.001 bài mỗi vòng. **Đầu file không đại diện cho cả file** (một số file đầu nghiêng về vài đợt crawl).

## 2. Đi qua pipeline

`download.py -> convert.py (jsonl.zst -> parquet) -> ingest -> prepare -> language -> quality -> dedup (vòng 1) -> dedup toàn cục -> content -> finalize --no-knowledge`. Không OCR, không GPU.

| Chỗ | Làm gì |
|---|---|
| `scripts/hplt3/download.py` | tải 12 file về `raw/hplt3_vi/`, tải tiếp được, kiểm md5 |
| `scripts/hplt3/convert.py` | đổi sang `interim/hplt3_vi/*.parquet`, **giữ nguyên thứ tự và đủ mọi dòng**, bỏ `xml`, `pii`, `seg_langs`, cột WARC. Raw không sửa |
| `registry.py` | `hplt3_vi`, `parquet_rg`, `interim/hplt3_vi` |
| ingest | `vi_corpus/hplt3/clean.py` (dùng lại luật của HPLT 2.0 + luật riêng); vân tay khoá riêng `hplt3_clean` |
| hồ sơ | như `hplt2_vi` |
| `SOURCE_PRIORITY` | **12**, thấp nhất (*Claude chọn, chờ duyệt*): trùng với nguồn nào cũng giữ bản của nguồn đó |
| chia phần | `SHARDABLE`; row group thứ k thuộc phần k % N |
| `content` | lọc từ khoá chung + lớp rác web FineWeb-2 + luật trang cửa của HPLT 2.0 + `vi_corpus/hplt3/spam.py` |

Vân tay mọi stage của 27 nguồn khác không đổi (so 135 cặp nguồn / stage giữa cây `pipeline` và nhánh `hplt3_vi`).

## 3. Luật riêng cho HPLT 3.0

| Luật | Làm gì | Vì sao (đo trên mẫu vòng 1) |
|---|---|---|
| dòng khung bình luận / đánh giá, chỗ trống `{{...}}` | bỏ nguyên dòng | "Chưa có đánh giá nào", "0 nhận xét" có ở 1,4% đoạn giữ |
| `[email protected]` | đổi thành `[EMAIL]` | 0,5% đoạn |
| chữ giả dày (`ɡ ɳ ᥒ ɦ Ꭵ զ ո`) | đổi về chữ Latinh khi văn bản có ≥ 3 từ bị thay | truyện, báo chép lại |
| chèn từ khoá (`content_spam`) | ≥ 3 chỗ `.,từ` và có từ khoá xổ số / bóng đá / việc làm... | truyện dịch máy nhét từ khoá trên tên miền hết hạn, ~0,7% đoạn còn giữ; đọc 60 đoạn đều đúng |
| đuôi thương hiệu chèn (`content_spam`) | "...câu.-MB66 ưu đãi" dính sau câu; trang `/show-N/M.html`, `/list-N/M.html` có dấu cờ bạc; `redirect.aspx?url=` | agent soát tìm ra; 156 / 56.229 đoạn giữ (0,28%) của vòng 1, 3, 4 có đuôi chèn, mọi đoạn đều ở trang `/show-` `/list-` |
| trang tag (`content_tag_page`) | URL có `/tag/`, `/tags/`, `/tag-x`, `?tag=` | chủ dự án chốt bỏ (2026-12-15); ~4% đoạn giữ cũ |
| trang chỉ nhãn dịch máy (`content_machine_translated`) | nhãn `web-register` của HPLT chỉ có `MT` | *Claude chọn, chờ duyệt*: đọc 40 trang, ~60% là rác hoặc dịch máy kém; ~8% đoạn |
| chuỗi rác chống chép (`content_spam`) | ≥ 12% từ có chữ hoa sau chữ thường (≥ 30 từ) | gacsach.com, tunghoanh.com; 189 / 110.000 đoạn, văn thật dưới 11% |
| chữ Việt mã cũ bị đọc sai (`content_spam`) | ≥ 1% chữ cái là ñ ö ï ø å (≥ 10 chữ) | scribd, issuu, tailieu*; 0,33% đoạn |
| tên miền nhà cái (`content_gambling_url`) | số + `win` / `bet` trong tên miền | trang tin giả chèn thương hiệu |

## 4. Nhật ký vòng

| Vòng | Đoạn | Band D | `content` loại | Trùng | Thấy gì, sửa gì |
|---|---|---|---|---|---|
| 1 | 21.613 | 388 (1,8%) | 2.689 (12,4%) | 4 | spam chèn từ khoá lọt, khung bình luận, email bị che kiểu Cloudflare -> luật mục 3 |
| 2 | 22.155 | 427 (1,9%) | 2.763 (12,5%) | 3 | chạy với code vòng 1, dùng để kiểm luật spam trên mẫu khác |

| 3 | 22.262 | 428 (1,9%) | 2.943 (13,2%), trong đó `spam` 223 | 6 | luật spam mới bắt đúng; không thấy lỗi nặng mới |
| 4 | 21.975 | 390 (1,8%) | 2.769 (12,6%), trong đó `spam` 241 | 4 | không thấy lỗi nặng mới |
| 5 | 22.324 | 418 (1,9%) | 2.929 (13,1%), trong đó `spam` 535 | 3 | thêm luật đuôi thương hiệu chèn (từ soát của agent); giữ 18.974 đoạn, 17,19 triệu token; còn 1 đoạn trang `/show-`, 0 đoạn đuôi chèn; đọc 45 đoạn giữ không thấy lỗi nặng mới |
| 6 | 22.2k | ~1,9% | 4.021 (18%), có `tag_page` 727, `machine_translated` 1.352 | 5 | thêm luật trang tag (chủ dự án) và trang chỉ nhãn MT; giữ 17.576 đoạn; còn lọt: truyện gacsach chèn chuỗi rác |
| 7 | 22.1k | ~1,9% | 4.074 | 3 | như vòng 6, giữ 17.444 đoạn |
| 8-9 | ~22k | ~1,9% | ~4.100 | 3 | vòng đọc cho thấy còn mã VNI sai (scribd) và gacsach chưa bị bắt hết |
| 10 | 22,1k | ~1,9% | 4.034 (18%) | 3 | thêm luật chuỗi rác và mã VNI; giữ 17.626 đoạn / 15,78 triệu token; 0 đoạn rác chống chép, 0 đoạn mã VNI còn lại; đọc 40 đoạn giữ: không thấy lỗi nặng |
| 11 | 22,4k | ~1,9% | 4.289 (19%) | 4 | như vòng 10: giữ 17.568 đoạn / 15,63 triệu token; không thấy lỗi nặng |

Vòng 10 và 11 là hai vòng sạch liên tiếp trên hai mẫu khác nhau sau lần sửa cuối (*Claude đánh giá*).


Đoạn giữ / token: vòng 1: 18.532 / 16,35 triệu; vòng 3: 18.885 / 17,06 triệu; vòng 4: 18.812 / 16,90 triệu. Vòng 3 và 4 dùng cùng một bộ code, hai seed khác nhau: coi là hai vòng sạch liên tiếp (*Claude đánh giá*). Sau đó agent soát tìm ra họ đuôi chèn mà hai vòng đọc này bỏ sót; sau khi thêm luật mới chỉ có **một** vòng sạch (vòng 5). Đã đủ 5 vòng tối đa của quy trình nên dừng để báo cáo.

**Điểm WDS không phản ánh độ sạch**: tỷ lệ bị `content` loại theo dải điểm (vòng 1): WDS 5-7: 10-12%; 8: 15%; **9: 38%; 10: 49%** (phần lớn trang cờ bạc và bài máy xào).

## 4b. Quyết định về dải điểm WDS (chủ dự án giao nghiên cứu, 2026-12-15)

Đo trên 4-6 mẫu (khoảng 70.000 bài), theo từng file:

| File (WDS) | bài (triệu) | `content` loại | band D | token / đoạn giữ | MT-only trong đoạn giữ |
|---|---|---|---|---|---|
| 5_1 - 7_3 (5,9-7,6) | 6-20 mỗi file | 2-10% | 1,5-4% | ~750 | 2-4% |
| 8_1 - 8_4 (7,9-8,9) | 11-17 | 2-17% | 0,1-2% | 700-1.200 | 2-4% |
| 9_1, 9_2 (9,1 và 9,9) | 4,5-4,8 | 25-34% | 0,3-0,7% | 1.200-1.500 | 7-17% |
| 10_1 (10) | 0,05 | 45% | 0,9% | 1.460 | 8% |

Kết quả: điểm WDS **không** phải thước đo độ sạch. Dải cao (9-10) có nhiều trang bài dài hơn nhưng cũng nhiều spam hơn (bị `content` loại 25-45%, nhiều trang dịch máy). Dải thấp (5-7) ít spam nhưng nhiều trang tag và tiếng Việt không dấu hơn. Phần còn sót sau lọc, đo bằng từ khoá cờ bạc và chữ vỡ, **ngang nhau giữa các dải** (cờ bạc còn 2,4-4,5%, phần lớn là nhắc đến hợp lệ). **Quyết định: giữ cả 12 file**, không cắt theo điểm; để các luật lọc theo nội dung quyết định. Lý do: cắt theo điểm sẽ bỏ ~25% token tốt của dải thấp hoặc ~8% token tốt của dải cao mà không giảm rác sót; các luật mới (tag, MT, chèn từ khoá) đã loại phần rác tập trung ở dải cao. Chưa đo được độ trùng với HPLT 2.0 và SEA theo từng dải (sẽ có sau dedup toàn cục).

## 5. Đọc kiểm

Số là số đoạn đã đọc (đọc đầu và cuối đoạn, không đọc hết đoạn dài).

| Nhóm | Vòng 1 | Vòng 3-4 | Kết quả |
|---|---|---|---|
| đoạn giữ (ngẫu nhiên) | 40 | 65 | đa số đọc được; còn trang bán hàng, rao vặt, dòng khung web, trang tag |
| band D | 30 | 30 | chủ yếu chữ không dấu, tiếng Anh: đúng; vài bài có dấu nghi bị loại oan |
| cờ bạc / máy xào / người lớn / trang cửa | 25 / 20 / 10 / 10 | 15 / 8 / 6 / 5 | đúng cả |
| spam chèn từ khoá | (chưa có luật) | 8, cộng 14 đoạn khi dựng luật | đúng cả; cả 400 đoạn khớp ở vòng 3-4 đều chứa dấu hiệu của họ spam này |
| cặp trùng | 4 | 10 | chữ giống hệt nhau |

Spam chèn từ khoá còn lọt (dính dưới 3 chỗ): truyện "Mordred" còn 7 đoạn ở vòng 3, 9 đoạn ở vòng 4 (~0,04-0,05% đoạn giữ).

## 6. Còn lại, cố ý không sửa

- Trang tag (~3,5% đoạn giữ) và trang kết quả tìm kiếm (~0,7%): danh sách tiêu đề kèm sapô; bỏ hay giữ là việc chủ dự án quyết.
- Trang bán hàng / quảng cáo: nhãn `IP` của HPLT ở ~1/3 đoạn giữ (nhãn này rộng hơn "quảng cáo"). Theo NS-91 chỉ bỏ bằng mô hình ở stage `content`, chưa có code.
- Bài máy xào nhẹ còn lọt; một trang truyện bị chèn chữ rác chống chép (`smywJupM`, ~0,03%).
- Vài bài báo có dấu bị band D `lost_diacritics` vì phần bình luận không dấu phía dưới.

## 7. Cả kho: đĩa, RAM, thời gian, lệnh (chưa được duyệt)

Mọi số ở mục này là **ngoại suy**, chưa đo trên cả kho.

| Khoản | Ước lượng |
|---|---|
| số bài / token sau `content`, trước dedup toàn cục | ~136 triệu bài, ~120 tỷ token |
| raw | 234 GB |
| interim parquet (zstd mức 6) | ~200-270 GB (file `10_1` đầy đủ: 266 MB cho 295 MB raw) |
| `05_dedup` / `clean` / chỉ mục dedup | ~370 / ~300 / ~90 GB |
| tải | ~8 giờ ở 8 MB/s một luồng |
| pipeline từng phần (1.500 phần, 20 phần song song) | ~2-4 ngày (suy từ số đo HPLT 2.0) |
| dedup toàn cục | chưa biết; ~500 triệu đơn vị, có thể cần ~650 GB RAM nếu tăng tuyến tính từ lần 228 triệu (~300 GB). Máy 1.007 GB, lúc đo trống 451 GB |

**Hai chỗ chặn, phải chốt trước khi chạy:**

1. **Đĩa.** `/home` còn 337 GB, riêng raw + interim đã vượt. Chạy cuốn chiếu theo file raw **không** giải phóng được interim (mỗi phần đọc row group của mọi file, vân tay ingest gồm mọi file). Lựa chọn: (a) chờ HPLT 2.0 giao xong và dọn; (b) đặt data root ở `/var/tmp` (còn 1,2 TB, nhưng mất khi tạo lại container); (c) chia HPLT 3.0 thành nhiều đợt theo file, mỗi đợt một data root riêng, chung chỉ mục dedup (chưa thử).
2. **RAM dedup toàn cục.** Cần đo `dedup_global_scale_seq.py` trên kho hiện có + HPLT 2.0 trước, hoặc dedup HPLT 3.0 thành đợt.

Lệnh dưới đây chạy ở cây chính **sau khi** gộp nhánh `hplt3_vi` (gộp khi HPLT 2.0 đã chạy xong, quy trình mục 2.1). Không đẩy MinIO trong các lệnh này; đẩy là bước sau, khi chủ dự án đã kiểm.

```bash
uv run --no-sync python scripts/hplt3/download.py --data-root data --jobs 4
uv run --no-sync python scripts/hplt3/convert.py --data-root data --jobs 12
make pipeline-cpu ROOT=data SOURCES=hplt3_vi SHARDS=1500 JOBS=20 STEP=shards
make pipeline-cpu ROOT=data SOURCES=hplt3_vi SHARDS=1500 JOBS=20 STEP=content
uv run --no-sync python scripts/dedup_global_scale_seq.py --data-root data --out data/processed/dedup_global_scale_hplt3 --workers 16 --interleave --no-thp
uv run --no-sync python scripts/hf/stream_deliver.py --data-root data --out /var/tmp/export --sources hplt3_vi --shards 1500 \
    --verdict data/processed/dedup_global_scale_hplt3 --jobs 20
```
