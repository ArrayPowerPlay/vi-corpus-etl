# Tư liệu văn kiện (tulieuvankien.dangcongsan.vn): pipeline ETL

> **Bản chạy CPU (2026-12-04, run `tlvk_full_20261204`).** Chưa OCR: 130.805 trang PDF scan (phần lớn văn bản quy phạm pháp luật, Chính phủ, chỉ đạo) chưa có chữ nên các nhóm đó còn thiếu nhiều;
> chưa có bước lọc nội dung (người lớn / cờ bạc / thù ghét), chưa quét contamination, chưa che email. Bản cuối sẽ chạy lại sau OCR GPU nên số dòng, id đoạn và token sẽ đổi.

*English summary: ~113M Qwen3 tokens of Vietnamese text from `tulieuvankien.dangcongsan.vn` (Party documents, legal texts, books, news and biographies): 94,439 chunks of 3,888 documents,
CPU-only extraction (text layer, TCVN3 font conversion, docx), no OCR yet. Cleaned, language-filtered, quality-scored and deduplicated. Rights are NOT cleared. Repository is private.*

Hai config này nằm trong repo `vi-corpus-etl/vi-scientific-corpus` (xem [README.md](README.md)). Pipeline từ bước 4 trở đi là pipeline chung của `vi-corpus-etl`.

## Các config

| config | nội dung | số đoạn / segment | số văn bản | token (Qwen3) |
|---|---|---|---|---|
| `tulieuvankien` | đoạn sạch (chỉ đoạn giữ) | 94.439 | 3.888 | 112.993.991 |
| `cpt_segments_tulieuvankien` | các đoạn liền nhau của cùng văn bản nối thành segment | 4.475 segment | | 112.993.991 |

`cpt_segments_tulieuvankien` chứa lại đúng văn bản của `tulieuvankien` ở dạng nối liền, **không** cộng thêm token; chỉ dùng một trong hai. Cột `nhom`:

| nhom | nghĩa | đoạn | văn bản | token |
|---|---|---|---|---|
| `books` | sách (Mác, Ăngghen, Lênin, Hồ Chí Minh, ...) | 77.200 | 293 | 90.378.561 |
| `qppl` | văn bản quy phạm pháp luật | 9.613 | 788 | 12.054.222 |
| `news` | tin bài, tiểu sử (HTML) | 6.723 | 2.643 | 9.550.102 |
| `dang` | văn kiện Đảng | 835 | 151 | 928.602 |
| `cp` | văn bản Chính phủ | 42 | 6 | 51.312 |
| `cd` | chỉ đạo | 26 | 7 | 31.192 |

Band chất lượng A / B / C = 93.693 / 623 / 123. Định dạng nguồn: pdf 86.401 đoạn, docx 1.315, html 6.723.

```python
from datasets import load_dataset
repo = "vi-corpus-etl/vi-scientific-corpus"
tl = load_dataset(repo, "tulieuvankien", split="train", streaming=True)
dang = tl.filter(lambda r: r["nhom"] == "dang")
```

## Pipeline

```
crawl (8 req/s)            raw/tulieuvankien: 8.315 tệp PDF/doc (26,1 GB) + 3.790 trang HTML, index.jsonl 14.862 bản ghi
   |
extract (CPU, 8 tiến trình)  lớp chữ PDF -> trang `text` | font TCVN3 đổi sang Unicode -> `tcvn3` | docx -> `docx` | scan -> `needs_ocr` (chờ GPU)
   |                          PDF có producer scan (PaperPort, OmniPage, KONICA MINOLTA, ...) hoặc chữ hỏng: ép OCR cả tệp
records                     1 bản ghi / văn bản (4.531), metadata: nhom, so_hieu, title, ngày ban hành / hiệu lực
   |
prepare                     NFC, bỏ ký tự vô hình, xoá dòng lặp (đầu/cuối trang, mẫu thư), cắt đoạn theo token Qwen3 -> 119.212 đoạn
language                    fastText lid.176 theo đoạn, chỉ giữ tiếng Việt
quality                     điểm 0-100, band A/B/C/D, loại D (3.552 đoạn)
dedup                       exact + MinHash + bao hàm (21.221 đoạn trùng: exact 21.108, mờ 95, bao hàm 18)
finalize                    clean.parquet (94.439 đoạn giữ), cpt_segments, audit lineage, report.html
```

## Giải thích từng bước

1. **Crawl** (`scripts/tulieuvankien/crawl.py`, NS-50): 14.862 URL, 8 req/s, 0 lần 429/403. `robots.txt` có `Disallow` cho PDF / doc; **chủ dự án quyết định bỏ qua** (NS-50).
2. **Trích chữ** (`scripts/tulieuvankien/extract.py`, ~30 phút cho cả kho): trang PDF có lớp chữ giữ nguyên (`text` 20.609), 122.000 trang dùng font TCVN3 được đổi sang Unicode (`tcvn3`), 120 trang docx,
   608 trang rỗng. **130.805 trang là bản scan chưa OCR** (`needs_ocr`, ~6 giờ trên 4 GPU): chúng không có trong dữ liệu này. 425 tệp `.doc` lỗi do thiếu `libreoffice-writer`.
3. **Dựng bản ghi**: một bản ghi mỗi văn bản, nối metadata theo `index.jsonl`.
4. **prepare, language, quality, dedup, finalize**: pipeline chung (`scripts/run_pipeline.py --take-all --embedder none`, CPU, ~45 phút, RAM đỉnh 55 GB). Ngôn ngữ ngoài tiếng Việt (ru, fr, de, bg, en) bị loại. Dedup trong nội bộ nguồn,
   chưa đối chiếu riêng với `phap_luat`. Lineage 100% (đích 95%).

## Bản quyền và cách dùng

`rights_status = unknown`, `license = chưa rõ`. Tải bỏ qua `robots.txt` theo quyết định chủ dự án; sách và tin bài có thể còn bản quyền của nhà xuất bản / toà soạn. Repo là **private**; không công bố hay dùng
huấn luyện mô hình phát hành trước khi chốt quyền.

## Những gì chưa làm

- OCR 130.805 trang scan (nhóm `qppl`, `cp`, `cd`, `dang` thiếu nhiều nhất) và tệp `.doc`.
- Bước lọc nội dung (người lớn, cờ bạc, thù ghét) và quét contamination (danh sách benchmark rỗng).
- Che email: 208 văn bản có email, 1 văn bản có số điện thoại, chưa che.
- Dedup riêng giữa `qppl` với `phap_luat`; kiểm sách trùng nhiều URL.
