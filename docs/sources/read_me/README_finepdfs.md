# FinePDFs tiếng Việt (HuggingFaceFW), sau pipeline CPU

Hai config, mỗi dòng là một đoạn văn bản sạch ngay sau bước dedup (không có segment CPT, không có knowledge unit):

| config | nguồn gốc | phạm vi |
|---|---|---|
| `finepdfs_edu_vi` | `HuggingFaceFW/finepdfs-edu`, `vie_Latn` | toàn bộ 131.190 văn bản |
| `finepdfs_vi` | `HuggingFaceFW/finepdfs`, `vie_Latn` | chỉ nhóm giáo dục + nghiên cứu sau lọc chủ đề (73.745 văn bản được chọn) |

Văn bản trích sẵn (docling / rolmOCR), tách trang theo `page_ends`.

## Pipeline

```
raw (parquet gốc, giữ nguyên)
  -> lọc chủ đề (chỉ finepdfs_vi): nhãn LLM Qwen3 theo đoạn, bỏ 35 domain lạc đề, văn bản >= 30k token đi qua LLM
  -> ingest -> prepare (chuẩn hoá, xoá dòng lặp, cắt theo token Qwen3)
  -> language (fastText lid.176) -> quality (band D bị loại)
  -> dedup vòng 1 (trong phần) -> dedup vòng 2 (toàn cục, MinHash Jaccard >= 0,8; ưu tiên thấp nhất so với các nguồn khác)
  -> finalize -> clean.parquet
```

## Số đo (2026-12-06), 128 file mỗi config

| config | đoạn giữ lại | token Qwen3 | dung lượng |
|---|---|---|---|
| `finepdfs_edu_vi` | 1,26 triệu | 1,34 tỷ | 1,6 GB |
| `finepdfs_vi` | 0,54 triệu | 0,58 tỷ | 0,6 GB |

## Hạn chế

- Lọc chủ đề của `finepdfs_vi` chưa đạt hết tiêu chí đặt ra: mẫu 100 văn bản cho keep-vs-drop 92%, nhóm `giao_duc` và `nghien_cuu` 86,7%; khoảng một phần tư đoạn còn lạc đề trước khi bỏ domain.
- Các cột điểm OCR / DCLM trong nguồn gốc đều rỗng; `id` gốc không duy nhất.
- Chưa lọc nội dung người lớn / cờ bạc / thù ghét, chưa quét nhiễm benchmark, chưa che PII.
- Ngưỡng chất lượng và dedup chưa được kiểm chứng bằng nhãn tay trên toàn bộ dữ liệu.
- Trên Hugging Face chưa có file nào của hai config này vì kho đã đạt giới hạn lưu trữ private; dữ liệu đầy đủ nằm ở MinIO `datacrawl/processed/finepdfs_edu_vi/cpu/` và `.../finepdfs_vi/cpu/`.
