# SEA (AI Singapore): phần tiếng Việt, sau pipeline CPU

Ba config, mỗi config là các đoạn / văn bản **sạch ngay sau bước dedup** (không có segment CPT, không có knowledge unit):

| config | repo gốc trên Hugging Face | thư mục lấy | đơn vị một dòng |
|---|---|---|---|
| `sea_instruct_2602` | `aisingapore/SEA-Instruct-2602` | `Vietnamese/` (12 parquet) | một hội thoại (SFT) |
| `sea_pile_v2` | `aisingapore/SEA-PILE-v2` | `vi/` (253 parquet) | một văn bản web / sách, văn bản dài được cắt đoạn |
| `sea_lion_pile_v1` | `aisingapore/SEA-PILE-v1` | `sea-pile-mc4/vi/` (329 jsonl.gz, phần mC4) | như trên |

Kết quả sau dedup toàn cục (2026-12-06), mỗi config 128 file `train-XXXXX-of-00128.parquet`:

| config | đoạn / hội thoại giữ lại | token Qwen3 | dung lượng |
|---|---|---|---|
| `sea_instruct_2602` | 1.150.205 hội thoại | 1,23 tỷ | 2,95 GB |
| `sea_pile_v2` | 25,65 triệu đoạn | 20,34 tỷ | 29,0 GB |
| `sea_lion_pile_v1` | 100,97 triệu đoạn | 70,18 tỷ | 102,7 GB |

`sea_pile_v2` giữ lại chỉ khoảng 41-43% số đoạn đầu vào: dedup toàn cục loại 30,4 triệu văn bản trùng (chính xác hoặc gần trùng) trong nhóm `cpt`. `sea_lion_pile_v1` giữ khoảng 92,7%.

**Tình trạng trên Hugging Face:** kho đạt giới hạn lưu trữ private của tổ chức nên `sea_lion_pile_v1` mới có 64/128 file ở đây; đủ 128/128 file của cả ba config nằm ở MinIO `datacrawl/processed/<config>/cpu/`.

## Pipeline

```
raw (giữ nguyên byte gốc)
  -> ingest          đưa về schema chung; chia 128 phần theo file
  -> prepare         chuẩn hoá Unicode / khoảng trắng; xoá dòng lặp; cắt văn bản dài theo token Qwen3 (hội thoại không cắt)
  -> language        fastText lid.176 theo đoạn
  -> quality         chấm điểm, gắn mã lý do; band D bị loại
  -> dedup vòng 1    trong từng phần: trùng chính xác + gần trùng (MinHash)
  -> dedup vòng 2    giữa mọi phần, mọi nguồn cùng nhóm: sha256 + MinHash 128 hoán vị, 16 băng, Jaccard >= 0,8
  -> finalize        áp kết quả dedup vòng 2 -> clean.parquet
```

- Nhóm dedup: `sea_instruct_2602` thuộc nhóm `sft` (chỉ so với nhau); hai bộ pretrain thuộc nhóm `cpt` cùng VJOL, VISTA, pháp luật, giáo trình... Khi trùng giữa các nguồn, giữ bản theo thứ tự ưu tiên VJOL, rồi SEA, rồi các nguồn khác.
- Hội thoại (`sea_instruct_2602`): giữ tiếng Việt và tiếng Anh, tối thiểu 5 từ, không cắt đoạn, không xoá dòng lặp trong văn bản.
- Hai bộ pretrain: thêm các dấu hiệu rác web.
- Ngưỡng chất lượng và dedup chưa được kiểm chứng bằng nhãn tay trên toàn bộ dữ liệu.

## Số đo

### `sea_instruct_2602`

| bước | số lượng |
|---|---|
| hội thoại đầu vào | 1.153.050 |
| loại vì chất lượng | 2.812 |
| loại vì trùng (vòng 1 + vòng 2) | 33 |
| **giữ lại** | **1.150.205** |
| token Qwen3 giữ lại | 1,234 tỷ |

PII chỉ được đếm, chưa che: 3.249 hội thoại có chuỗi giống email, 202 có chuỗi giống số điện thoại.

## Cột

`doc_id`, `parent_doc_id`, `chunk_index`, `source_key`, `text`, `language`, `lang_score`, `token_count`, `char_count`, `word_count`, `quality_band`, `quality_score`, `reason_codes`, `dedup_family_id`, `split_bucket` (0..99, ổn định theo họ trùng, dùng để tự chia train / val / test), `domain`, `rights_status`, `license`, `source_path`, `source_sha256`, `meta` (JSON; hội thoại có `turns`).

## Hạn chế

- `rights_status` là `unknown` (chỉ gắn nhãn, không lọc); xem điều khoản của từng bộ gốc trước khi dùng.
- Chưa lọc nội dung người lớn / cờ bạc / thù ghét.
- Chưa quét nhiễm benchmark đầy đủ.
