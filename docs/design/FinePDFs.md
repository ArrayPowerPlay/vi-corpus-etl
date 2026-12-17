# FinePDFs (`finepdfs_edu_vi`, `finepdfs_vi`): thiết kế pipeline xử lý

> **Cập nhật 2026-12-08**: **cả hai bộ đã chạy cả kho** (NS-64..NS-70): Edu 1.259.439 đoạn / 1,34 tỷ token, `finepdfs_vi` 73.745 văn bản → 544.879 đoạn / 585 triệu (mọi ngôn ngữ); đã đẩy MinIO, chưa lên HF. Bộ lọc chủ đề đổi prompt v7 + tầng kiểm Qwen3-30B-A3B (NS-69). Phần "chưa chạy cả kho" và các số ước tính bên dưới là lúc thiết kế.
>
> **Cập nhật 2026-12-17**: (1) NS-92 (2026-12-11) chủ dự án chọn **lấy cả bộ FinePDFs** (đảo NS-18 / NS-20, tức không còn giới hạn ở nhóm giáo dục + nghiên cứu); **chưa thấy lần chạy nào theo quyết định này**, số ở trên vẫn là bản đã lọc chủ đề (`finepdfs_vi` 73.745 văn bản được chọn). FinePDFs-Edu là tập con của FinePDFs, không cộng cả hai đủ. (2) Raw local `raw/finepdfs_vi` và `raw/finepdfs_edu_vi` đã xoá 2026-12-14 (NS-105), còn ở MinIO `datacrawl/raw/`; chạy lại cần tải về hoặc dùng `--keep-stale`. (3) Adapter bỏ dòng chỉ chứa chỗ giữ ảnh `![..](image)` (`RECORDS_VERSION` 5). (4) Có `README_finepdfs.md` trong `docs/sources/read_me/`. (5) Stage `content` chưa chạy cho FinePDFs (nguồn miễn, FW-C3).
>
> Lập 2026-11-20 sau khi chủ dự án chốt các quyết định NS-25 … NS-30 (`docs/project/DECISION_LOG.md`). **Trạng thái (2026-12-03, NS-59): code F0, F1, F2 và nối vào pipeline chung đã viết và thử trên dữ liệu thật ở quy mô nhỏ (xem mục 13); CHƯA chạy cả kho** (catalog, LLM gán nhãn, embedding toàn bộ, bộ phân loại, chạy chia phần đều chưa chạy). Mọi ngưỡng ở đây là điểm khởi đầu, chưa kiểm trên dữ liệu thật.
> Danh mục nguồn và lý do chọn: `docs/sources/SOURCES.md`, `docs/sources/SOURCE_CANDIDATES.md` (mục 6, số đo mẫu 300). Pipeline chung mà tài liệu này bám theo: `docs/design/PIPELINE.md`.

## 1. Tóm tắt

- **Hai bộ**, cùng nguồn gốc (PDF trên web, CommonCrawl; Hugging Face trích chữ bằng docling hoặc rolmOCR):
  - `finepdfs_edu_vi` = `HuggingFaceFW/finepdfs-edu`, config `vie_Latn`: **lấy toàn bộ** (NS-13), 131.190 văn bản.
  - `finepdfs_vi` = `HuggingFaceFW/finepdfs`, config `vie_Latn`: 1.229.248 văn bản, **chỉ lấy nhóm giáo dục + nghiên cứu** (NS-18, NS-20), qua một bước lọc chủ đề chạy **trước** pipeline.
- **Đã có chữ**, không có bước OCR hay trích PDF ở đây. Việc khó là (a) lọc chủ đề cho bộ đầy đủ, (b) tận dụng thông tin theo trang (`page_ends`, điểm từng trang) để làm sạch như sách / bài báo, (c) xếp thứ tự ưu tiên thấp nhất khi dedup (giữ bản tự trích nếu trùng).
- Quy mô dự kiến sau lọc: ~1,2 tỷ (Edu, ước từ mẫu 300, token Qwen3) + ~0,4 tỷ (phần thêm của bộ đầy đủ, **ước thô, sai số lớn**) ≈ 1,6 tỷ token trước dedup. Cổng go/no-go ở mục 5.7 sẽ thay con số 0,4 bằng số đo.
- Chạy toàn bộ bằng CPU theo kiểu chia phần (shard) như VJOL / VISTA; GPU chỉ cần cho bước lọc (gán nhãn LLM + embedding).

## 2. Quyết định đã chốt (chi tiết trong `DECISION_LOG.md`)

| Mã | Quyết định |
|---|---|
| NS-25 | Tải **cả hai** bộ về `data/raw/` nguyên bản (đã xong 2026-11-20). |
| NS-26 | LLM gán nhãn chủ đề chạy **local** trên 4×A100 bằng vLLM. Bản đầu dùng Qwen3-8B; đo độ khớp trên tập giữ riêng, nếu thấp thì lên Qwen3-30B-A3B (cần tensor parallel 2). |
| NS-27 | Áp bộ phân loại lên **cả Edu** để gắn nhãn `topic`, **không loại** (NS-13 vẫn là lấy toàn bộ Edu). |
| NS-28 | Giữ tiếng Anh / song ngữ (~10% Edu): `allowed_langs=("vi","en")`, nhất quán với giáo trình và VJOL. |
| NS-29 | Lọc **hai tầng** (bộ phân loại rẻ + LLM xử lý vùng xám); ngưỡng **theo nhóm** (giáo dục precision trước, nghiên cứu recall trước); tập đo 10–20 nghìn mẫu ngẫu nhiên; **cổng go/no-go** sau khi LLM gán nhãn xong mẫu đo. |
| NS-30 | Ghi thiết kế vào `docs/design/FinePDFs.md`, `VJOL.md`, `VISTA.md` (tài liệu này). |

## 3. Dữ liệu

### 3.1 Raw (đã đo 2026-11-20)

```
data/raw/finepdfs_edu_vi/data/vie_Latn/train/000_0000{0,1,2}.parquet   3 file, 2,8 GB, 131.190 dòng
data/raw/finepdfs_vi/data/vie_Latn/train/000_0000{0,1,2}.parquet       3 file, ~13 GB (4,4 GB / file)
data/raw/finepdfs_vi/data/vie_Latn/test/000_00000.parquet              952 dòng (tập test của HF, cũng lấy; xử lý như train)
```

Tải bằng `hf download --include "data/vie_Latn/*" --local-dir data/raw/<key>`; thư mục `.cache/huggingface/` do HF tạo, giữ nguyên (mọi code đọc file bỏ qua `.cache`). Nhật ký: `data/logs/finepdfs_download.log`.

### 3.2 Schema (đọc từ metadata parquet)

| Cột | Có ở | Ghi chú |
|---|---|---|
| `text` | cả hai | chữ đã trích, định dạng markdown (docling) hoặc text OCR (rolmOCR) |
| `id` | cả hai | dạng `<urn:uuid:…>`; **khoá nối giữa Edu và bộ đầy đủ** |
| `dump`, `url`, `date`, `file_path`, `offset` | cả hai | gốc CommonCrawl; `url` là bằng chứng nguồn |
| `token_count`, `language`, `full_doc_lid`, `page_average_lid(_score)`, `full_doc_lid_score` | cả hai | `token_count` theo tokenizer của HF, không phải Qwen3 |
| `per_page_languages` | cả hai | ngôn ngữ từng trang |
| `is_truncated` | cả hai | PDF dài bị cắt cụt |
| `extractor` | cả hai | `docling` (có lớp chữ) hoặc `rolmOCR` (OCR) |
| `page_ends` | cả hai | vị trí kết thúc từng trang trong `text` (xem 3.3) |
| `fw_edu_scores` | cả hai | điểm "giáo dục" của HF. **Đo 2026-12-03: KHÔNG theo từng trang** (chỉ 12-25% văn bản có số điểm bằng số trang; văn bản 752 trang chỉ có 2 điểm), nên chỉ dùng max / mean cả văn bản |
| `fw_edu_v2_scores`, `dclm_scores`, `ocr_quality_scores` | chỉ có ở lược đồ bộ đầy đủ | **Đo 2026-12-03: ba cột này rỗng (null) ở MỌI dòng của bộ đầy đủ đã tải** (1,23 triệu dòng), nên không có điểm OCR theo trang; chỉ còn `per_page_languages` và pipeline chung để lọc trang xấu |
| `minhash_cluster_size`, `duplicate_count` | cả hai | dedup của HF (tham khảo; dedup của ta mới là quyết định) |

### 3.3 Số đo trên Edu (quét cả 131.190 dòng, không dùng mẫu)

| Chỉ số | Giá trị |
|---|---|
| Tổng token (tokenizer HF) | 1,466 tỷ (ước Qwen3 ~1,2 tỷ từ mẫu trước) |
| `extractor` | docling 87.307 (66,5%), rolmOCR 43.883 (33,5%) |
| `is_truncated` | 21,0% (trong mẫu 2.000 dòng đầu, mọi bản cắt cụt đều là rolmOCR) |
| `duplicate_count > 0` | 18,7% |
| Số trang | trung vị 4, trung bình 20, lớn nhất 15.379 |
| `page_ends[-1] == len(text)` | ~83% (mẫu 2.000); 17% còn lại lệch nhỏ (vài ký tự đến ~2%, cả hai chiều) |

**Đo thêm 2026-12-03 (`check_raw.py`, mẫu 24 row group mỗi bộ):** `page_ends` và `per_page_languages` luôn cùng độ dài (100%); `page_ends[-1] − len(text)` từ −209 đến +65; Edu ⊂ bộ đầy đủ hoàn toàn (131.176 id duy nhất của Edu đều có trong bộ đầy đủ; **id HF không duy nhất**: 14 id lặp ở Edu, 313 ở bộ đầy đủ, là cùng một PDF / WARC offset tách thành nhiều phần văn bản khác nhau, nên `doc_id` thêm 8 ký tự sha256 văn bản); `id` có hai dạng (`<urn:uuid:…>` và trần), phải chuẩn hoá trước khi nối Edu với bộ đầy đủ; docling đã có dòng trống phân đoạn, rolmOCR có bảng markdown + LaTeX.

**Hệ quả cho thiết kế:** `page_ends` là vị trí ký tự **gần đúng**, không dùng làm ranh giới chính xác. Chẻ trang phải kẹp vào `[0, len(text)]`, snap về dấu xuống dòng gần nhất trong cửa sổ nhỏ, và trang cuối kéo tới hết văn bản. Độ lệch được đo ở bước F0 trên cả hai bộ trước khi code chẻ trang.

## 4. Sơ đồ tổng thể

```mermaid
flowchart TD
    HF1["HF finepdfs-edu\nvie_Latn"] -->|"hf download (NS-25)"| R1["raw/finepdfs_edu_vi/"]
    HF2["HF finepdfs\nvie_Latn"] -->|"hf download (NS-25)"| R2["raw/finepdfs_vi/"]
    R1 --> F0["F0 kiểm raw\nsize · schema · số dòng ·\nđộ lệch page_ends · Edu ⊂ đầy đủ?"]
    R2 --> F0
    F0 --> F2["F2 bộ lọc chủ đề\n(mục 5, chạy GPU)"]
    R2 --> F2
    R1 --> F2T["F2 áp lên Edu\nchỉ gắn nhãn topic, không loại (NS-27)"]
    F2 --> SEL["processed/finepdfs_filter/\nlabels.parquet · selected_ids.parquet"]
    F2T --> SEL
    SEL -->|"id nhóm giáo dục / nghiên cứu\ntrừ id đã có trong Edu"| ING2["F1 ingest finepdfs_vi\n(chẻ trang, làm sạch trang)"]
    R1 --> ING1["F1 ingest finepdfs_edu_vi\n(toàn bộ)"]
    SEL -->|"nhãn topic"| ING1
    ING1 --> PIPE["pipeline chung\nprepare → language → quality → dedup vòng 1\n→ content (kế hoạch NS-55)\n(--take-all --shard I/N, CPU)"]
    ING2 --> PIPE
    PIPE --> D2["dedup_global.py (vòng 2)\nchung với mọi nguồn khác"]
    D2 --> FIN["finalize\nclean · knowledge_units · cpt_segments\n(--global-verdict)"]
    FIN --> PACK["scripts/cpt_pack.py\nchuỗi 8.192 token"]
    classDef gpu fill:#fde7d0,stroke:#c77b2b
    classDef cpu fill:#dbe9f7,stroke:#3b77b5
    class F2,F2T gpu
    class F0,ING1,ING2,PIPE,D2,FIN,PACK cpu
```

Cam = cần GPU; xanh = chỉ CPU. Edu **không phải chờ** F2: ingest và pipeline của Edu chạy độc lập, nhãn `topic` chỉ được nối vào meta khi F2 xong (nối lại cần chạy lại từ ingest, nhờ vân tay stage).

## 5. F2: bộ lọc chủ đề (chỉ cho `finepdfs_vi`; áp lên Edu để gắn nhãn)

### 5.1 Vì sao phải có và vì sao khó

Dedup chỉ bỏ bản trùng, stage quality chỉ xét hình thức chữ, nên không bỏ được văn bản hành chính hay báo cáo tài chính sạch chữ (NS-20). Bộ lọc là cổng duy nhất quyết định corpus có lạc đề hay không.

**Tỷ lệ nền** khiến bài toán khó hơn vẻ ngoài: khoảng 92–94% bộ là "khác" (~6,8 tỷ token), phần thêm được chỉ ~0,4 tỷ. Một lỗi nhỏ trên số lớn các file "khác" tạo ra nhiều rác. Tính thô với recall 80% (giữ 0,32 tỷ token đúng):

| Tỷ lệ sai trên file "khác" | Rác lọt vào | Precision của phần thêm |
|---|---|---|
| 0,5% | ~0,035 tỷ | ~90% |
| 1% | ~0,07 tỷ | ~82% |
| 2% | ~0,14 tỷ | ~70% |
| 5% | ~0,34 tỷ | ~48% |

(Giữ file "khác" nhầm chỉ làm loãng corpus ~1–3%, mất recall 20% chỉ mất ~0,08 tỷ; xem 5.5 về cách chọn điểm làm việc.)

### 5.2 Hai thước đo

- **Precision** = trong số file được giữ, tỷ lệ thật sự là giáo dục hoặc nghiên cứu (đo rác lọt vào).
- **Recall** = trong số file giáo dục / nghiên cứu thật, tỷ lệ được giữ (đo dữ liệu tốt bị bỏ).
- Quyết định giữ là nhị phân trên **hợp** hai nhóm (nhầm giữa "giáo dục" và "nghiên cứu" không quan trọng vì cả hai đều giữ); báo cáo vẫn tách từng nhóm để theo dõi.

### 5.3 Nhãn

Năm nhãn (NS-21): `giao_duc`, `nghien_cuu`, `hanh_chinh_phap_luat`, `tai_chinh_doanh_nghiep`, `khac`.
Giữ: `giao_duc` (bài giảng, đề thi, giáo án, lời giải, giáo trình, tài liệu hướng dẫn học) và `nghien_cuu` (bài báo, luận văn, luận án, báo cáo khoa học). Hướng dẫn gán nhãn cho LLM ghi rõ ca biên: tài liệu hướng dẫn kỹ thuật → `khac` trừ khi là tài liệu dạy – học; báo cáo chuyên môn của cơ quan → `hanh_chinh_phap_luat`; tài liệu tôn giáo, thơ, hồi ký → `khac`. Bộ nhãn và prompt được lưu cùng `labels.parquet` (kèm hash) để tái lập.

### 5.4 Các bước

1. **Lấy mẫu** (`finepdfs_vi`, seed cố định, trải đều 4 file):
   - **Tập đo (unbiased)**: 10.000–20.000 file ngẫu nhiên (NS-29). Chỉ dùng để đo tỷ lệ nền và precision / recall, **không** dùng để huấn luyện.
   - **Tập huấn luyện bơm thêm**: ~2.000–4.000 file chọn theo tín hiệu rẻ để đủ ví dụ dương cho nhóm nghiên cứu: host `.edu.vn`, `.ac.*`, từ khoá "TÓM TẮT" / "Abstract" / "TÀI LIỆU THAM KHẢO" / "đề thi" / "giáo án" / "bài giảng", `fw_edu_scores` cao. Phần này **cộng** vào huấn luyện, tách khỏi tập đo.
   - Tập huấn luyện cuối = một nửa tập đo (chia theo hash `id`, nửa kia giữ nguyên làm kiểm) + phần bơm thêm.
2. **Gán nhãn bằng LLM** (NS-26): vLLM + Qwen3-8B trên 4 GPU (mỗi GPU một server, như `scripts/stbook/run_ocr_vlm.sh`), đầu vào = host của `url` + ~1.500 token đầu + ~300 token giữa + `token_count`; đầu ra = JSON `{"label": …, "confidence": …, "reason": …}`, `temperature=0`. Gán nhãn cả mẫu bơm thêm và tập đo. Lệch format → thử lại một lần, rồi nhãn `khac` + cờ `parse_error`.
3. **Đo độ khớp của LLM với nhãn tay**: tôi đọc ~200 trích đoạn (stratified theo nhãn LLM) và gán nhãn tay, đo độ khớp; đưa chủ dự án xem ~30 ca biên. Độ khớp thấp (ngưỡng đặt khi có số đầu tiên) → thử Qwen3-30B-A3B (TP2).
4. **Cổng go/no-go** (mục 5.7): sau khi có nhãn của tập đo, trước khi tốn công huấn luyện.
5. **Đặc trưng**: embedding `Qwen/Qwen3-Embedding-0.6B` của ~512 token đầu (dùng lại `vi_corpus/pipeline/embed.py`), host của `url` (bag of tokens của các nhãn tên miền), `fw_edu_scores` (max, mean), `token_count` (log), `is_truncated`, `extractor`, `ocr_quality_scores` (mean, chỉ bộ đầy đủ), tỷ lệ trang không phải tiếng Việt. Bộ phân loại: hồi quy logistic đa lớp (baseline); thử thêm LightGBM nếu hồi quy logistic yếu. Hiệu chỉnh xác suất (isotonic / Platt) trên nửa kiểm.
6. **Chạy cả 1,23 triệu file**: embed 512 token × 1,23 triệu ≈ 0,63 tỷ token qua mô hình 0,6B (ước vài chục phút đến ~1 giờ trên 4 GPU; chưa đo, R-06), ghi `scores.parquet` (xác suất 5 lớp mỗi `id`).
7. **Tầng 2: LLM xử lý vùng xám**: file có điểm giữ nằm giữa hai ngưỡng (xem 5.5; ước ~5% = ~60 nghìn file) gửi cho LLM bước 2 để quyết định. Ước chi phí ~90 triệu token đầu vào (vài chục phút đến vài giờ trên 4 GPU, chưa đo).
8. **Xuất kết quả**: nhãn cuối của mỗi `id` (từ bộ phân loại hoặc từ LLM, ghi rõ `tier`), `selected_ids.parquet` (nhãn giữ, trừ id đã có trong Edu), `report.json` (precision / recall theo nhóm trên nửa kiểm, ma trận nhầm lẫn, tỷ lệ nền, số token chọn được theo tokenizer HF).

### 5.5 Chính sách ngưỡng (NS-29)

Hai kiểu sai không đắt như nhau, và hai nhóm giữ không có giá trị như nhau:

| Nhóm | Vì sao | Thiên về | Mục tiêu ban đầu |
|---|---|---|---|
| `giao_duc` | ~60% đã nằm sẵn trong Edu; phần thêm chỉ là phần Edu bỏ sót, mất ít không đáng kể | **precision** | ≥ 85% |
| `nghien_cuu` | gần như chưa có trong Edu, đây là loại khan hiếm nhất (hướng STEM); rác lọt vào rẻ vì quality bắt thêm | **recall** | precision ≥ 75% |

- Mỗi nhóm có hai ngưỡng: `τ_cao` (xác suất ≥ → giữ luôn) và `τ_thấp` (xác suất < → bỏ luôn). Ở giữa là **vùng xám**, đưa LLM xét (tầng 2). Ngưỡng chọn trên nửa kiểm sao cho đạt mục tiêu precision của nhóm; `τ_thấp` chọn sao cho vùng xám khoảng 5% bộ.
- Con số mục tiêu là điểm khởi đầu; chỉnh theo số đo thật và báo cáo cho chủ dự án (không tự đặt lại).
- **Đảo ngược được**: `scores.parquet` lưu xác suất cho cả 1,23 triệu file nên đổi ngưỡng chỉ cần chạy lại bước chọn, không chạy lại GPU.
- Precision / recall tính **so với nhãn LLM** (và nhãn tay của ~200 mẫu để biết LLM đúng đến đâu); báo cáo nói rõ điều này.

### 5.6 Sơ đồ F2

```mermaid
flowchart TD
    A["raw/finepdfs_vi (1,23 triệu file)"] --> S1["lấy mẫu\ntập đo 10–20k ngẫu nhiên\n+ 2–4k bơm thêm (tín hiệu rẻ)"]
    S1 --> L1["LLM gán nhãn\nvLLM + Qwen3-8B, 4 GPU\n5 nhãn, temperature 0"]
    L1 --> H["kiểm tay ~200 trích đoạn\nđộ khớp LLM ↔ tay"]
    L1 --> GATE{"cổng go/no-go\n(mục 5.7)"}
    GATE -->|"phần thêm đủ lớn"| FEAT["đặc trưng\nembedding Qwen3-0.6B (512 token đầu)\n+ host URL + điểm HF"]
    GATE -->|"phần thêm nhỏ"| CHEAP["đường rẻ: luật host / từ khoá\n(không huấn luyện)"]
    FEAT --> CLF["hồi quy logistic 5 lớp\nhiệu chỉnh xác suất trên nửa kiểm"]
    CLF --> RUN["chạy cả 1,23 triệu file\nscores.parquet"]
    RUN --> T{"điểm giữ"}
    T -->|"≥ τ_cao"| KEEP["giữ"]
    T -->|"< τ_thấp"| DROP["bỏ"]
    T -->|"vùng xám ~5%"| L2["LLM xét lại\n(tầng 2)"]
    L2 --> KEEP
    L2 --> DROP
    KEEP --> SEL["selected_ids.parquet\n(trừ id đã có trong Edu)"]
    CHEAP --> SEL
    SEL --> REP["report.json\nprecision / recall theo nhóm,\ntỷ lệ nền, token chọn được"]
    classDef gpu fill:#fde7d0,stroke:#c77b2b
    class L1,FEAT,RUN,L2 gpu
```

### 5.7 Cổng go/no-go

Ước "~0,4 tỷ token thêm" đến từ mẫu 300 file, trong đó nhóm nghiên cứu chỉ khoảng 6 file: có thể là 0,2 hoặc 0,8 tỷ. Sau khi LLM gán nhãn xong tập đo:

| Phần thêm đo được | Việc làm |
|---|---|
| ≥ ~0,3 tỷ token (≥ ~3% mục tiêu 10 tỷ) | chạy tiếp đầy đủ F2 |
| < ~0,3 tỷ | đưa chủ dự án chọn: vẫn chạy đầy đủ, hoặc đường rẻ (chỉ lấy file có host `.edu.vn` / mẫu "Tóm tắt – Abstract – Tài liệu tham khảo", không huấn luyện bộ phân loại) |

Ngưỡng 0,3 tỷ là gợi ý để thảo luận, chủ dự án quyết khi có số.

### 5.8 Áp lên Edu (NS-27)

Chạy cùng bộ phân loại cho 131.190 file Edu (embedding + hồi quy logistic, không cần LLM tầng 2), ghi nhãn vào cột `topic` và `topic_prob` trong meta. **Không loại file nào.** Mục đích: sau này muốn cắt tôn giáo, biểu mẫu, bài phát biểu thì đã có nhãn; theo dõi tỷ lệ nhãn trong report. Edu được gán nhãn bằng bộ phân loại đã huấn luyện trên bộ đầy đủ; một mẫu ~500 file Edu cũng gán bằng LLM để kiểm bộ phân loại không lệch trên miền này.

### 5.9 Đầu ra trên đĩa

```
processed/finepdfs_filter/
├── samples/{eval,train_extra}.parquet     id, seed, cách chọn
├── labels_llm.parquet                     id, label, confidence, reason, model, prompt_hash, parse_error
├── hand_labels.csv                        ~200 nhãn tay + ghi chú
├── scores.parquet                         id, p_giao_duc, p_nghien_cuu, p_hanh_chinh, p_tai_chinh, p_khac (cả hai bộ)
├── classifier/                            mô hình, bảng ngưỡng, hiệu chỉnh
├── selected_ids.parquet                   id, label, tier (clf | llm), nguồn (full | edu_topic_only)
└── report.json                            số đo, ma trận nhầm lẫn, token chọn được
```

## 6. F1: adapter ingest (`vi_corpus/finepdfs/`, sẽ viết)

### 6.1 Đăng ký

Hai `SourceSpec` trong `registry.py`: `fmt="parquet"`, `path="raw/finepdfs_edu_vi/data/vie_Latn"` và `"raw/finepdfs_vi/data/vie_Latn"`, `owner="Hugging Face (từ CommonCrawl)"`, `license="ODC-By 1.0 + CommonCrawl ToU"`, `rights_status="unknown"` (PDF gốc có bản quyền của bên thứ ba; theo R-01 chỉ gắn nhãn), `domain` theo nguồn. Thêm vào `SOURCE_PRIORITY`: **4** (thấp hơn mọi nguồn khác, kể cả mức mặc định 3).

### 6.2 Bản ghi

- **Một bản ghi / văn bản.** `doc_id = "finepdfs_edu_vi:<uuid>"` hoặc `"finepdfs_vi:<uuid>"` (uuid trong `id` của HF), ổn định giữa các lần chạy, không phụ thuộc thứ tự dòng. `source_path` = đường dẫn parquet; `source_sha256` = sha256 của `text` gốc (đủ lineage).
- `meta`: `hf_id`, `url`, `host`, `dump`, `date`, `extractor`, `is_truncated`, `token_count_hf`, `n_pages`, `fw_edu_scores` (max, mean), `ocr_quality_mean` (bộ đầy đủ), `duplicate_count`, `topic`, `topic_prob`, `topic_tier`, và số đếm từng bước làm sạch trang (`page_lines_removed`, `pages_dropped_lang`, `pages_dropped_ocr`).
- Đọc theo lô (`iter_batches`, cột cần dùng), không nạp cả parquet vào RAM (văn bản dài tới hàng trăm nghìn ký tự).

### 6.3 Chẻ trang và làm sạch theo trang

Dùng cơ chế "nguồn sách đã có trang" (`chunked=True`, như giáo trình / VJOL):
1. Chẻ `text` thành các trang theo `page_ends` (kẹp, snap về `\n` gần nhất, trang cuối đến hết văn bản; xem 3.3).
2. Trang bị loại khỏi văn bản (thành trang rỗng, giữ chỉ số trang) nếu:
   - `per_page_languages[i]` không thuộc `{vie_Latn, eng_Latn}` (NS-28);
   - (bỏ mục `ocr_quality_scores`: cột rỗng, xem 3.2); trang nhãn `unknown` (quá ngắn để nhận diện: tiêu đề, mục lục) được GIỮ;
   - trang gần như rỗng chữ cái.
3. **Đã chốt khác thiết kế ban đầu (NS-59):** KHÔNG dùng `clean_pages` dùng chung, vì nó xoá dòng trống rồi ghép dòng theo dấu câu, phá cấu trúc đoạn của docling và bảng markdown của rolmOCR. Bộ làm sạch riêng `vi_corpus/finepdfs/pages.py` chỉ bỏ nguyên dòng ở mép trang: số trang (dòng chỉ chữ số) và tiêu đề / chân trang chạy (khoá lặp từ ≥ 3 trang và ≥ 20% số trang giữ lại; dòng bảng `|`, tiêu đề `#`, dòng đánh số có cấu trúc như "Câu 1.", "Bài 2:", "Điều 3" không bao giờ bị coi là tiêu đề chạy, vì đề thi nhiều trong Edu). Ghép lại không đổi gì khác (hai trang giữ liền nhau nối đúng như văn bản gốc).
4. Không sửa nội dung khác (giữ bảng markdown, LaTeX; `keep_table_cells=True` ở profile).

### 6.4 Lọc id và chia phần

- `finepdfs_vi`: chỉ phát bản ghi có `id` trong `selected_ids.parquet` (nạp vào một tập hợp; ~100 nghìn id, nhỏ) và **không** thuộc tập id của Edu (`edu_ids` đọc một lần, chỉ cột `id`). Bản ghi bị bỏ được đếm theo lý do (`not_selected`, `in_edu`) và ghi log.
- `finepdfs_edu_vi`: phát tất cả; nối `topic` từ `scores.parquet` nếu có.
- Chia phần: `--shard I/N` theo hash của `id` (như VJOL chia theo sha256), đọc từng file parquet rồi lọc dòng thuộc phần; mở rộng `--shard` / `--take-all` hiện chỉ chấp nhận vjol / vista.
- Vân tay đầu vào của ingest (`input_files`) = các file parquet + `selected_ids.parquet` + `scores.parquet`: đổi lựa chọn lọc → stage tự chạy lại.

## 7. F3: hồ sơ pipeline

```python
PROFILES["finepdfs_edu_vi"] = PROFILES["finepdfs_vi"] = SourceProfile(
    chunked=True, min_words=80, allowed_langs=("vi", "en"), min_lang_score=0.5,
    keep_table_cells=True,   # docling ra bảng markdown
)
SOURCE_PRIORITY["finepdfs_edu_vi"] = SOURCE_PRIORITY["finepdfs_vi"] = 4   # NS-06: trùng bản tự trích thì giữ bản tự trích
```

Các stage còn lại dùng nguyên pipeline chung; đặc điểm riêng của nguồn này:

| Stage | Lưu ý cho FinePDFs |
|---|---|
| prepare | NFC, xoá dòng lặp (24% bộ đầy đủ là `repetitive`, thường bảng biểu; `keep_table_cells` giữ ô bảng ngắn lặp cạnh nhau), cắt đoạn ~1.024 token Qwen3 (tối đa 2.048). Văn bản dài (sách, hàng nghìn trang) thành rất nhiều đoạn; cần kiểm RAM ở bước chạy mẫu. |
| language | fastText `lid.176` theo đoạn; giữ `vi` + `en`; đoạn ngôn ngữ khác bị loại (`lang_not_allowed`). |
| quality | Chưa bật `odd_words` / `perplexity` ở bản đầu. Theo dõi các mã: `repeated_ngrams`, `duplicate_lines`, `lost_diacritics`, `reversed_text`, `private_use_chars`, và LaTeX hỏng (7% mẫu Edu, ngưỡng chưa có; chỉ đo). Văn bản rolmOCR có thể có vòng lặp do mô hình sinh (đã có mã bắt). `is_truncated` không loại, chỉ ghi meta. |
| dedup | Vòng 1 + vòng 2. Độ ưu tiên 4: khi trùng với VJOL, VISTA, giáo trình, stbook, SEA thì giữ bản kia. Trùng giữa Edu và bộ đầy đủ đã được chặn từ ingest (theo `id`); dedup văn bản (exact + MinHash) bắt nốt bản gần trùng giữa hai bộ và với các nguồn khác. Ghi nhận: PDF của VJOL / VISTA gần như không xuất hiện trong FinePDFs (0/600 URL mẫu), nhưng giáo trình, luận văn có thể trùng. |
| embed + reduce | Tắt khi chạy toàn bộ (như VJOL); bật ở lần chạy mẫu để xem bản đồ. |
| finalize | `clean.parquet`, `knowledge_units.parquet`, `cpt_segments.parquet` như mọi nguồn; `topic` được giữ trong meta để cắt sau. |

## 8. Cách chạy (dự kiến)

```bash
# F0: kiểm raw (CPU, sẽ viết)
uv run python scripts/finepdfs/check_raw.py --data-root <root>
# F2: bộ lọc chủ đề (GPU, sẽ viết; từng bước chạy lại được)
uv run python scripts/finepdfs/filter.py --data-root <root> --step sample|label|measure|features|train|score|adjudicate|select
# F3: chạy mẫu 10.000 đoạn cho từng bộ, xem report.html và chỉnh ngưỡng
uv run python scripts/run_pipeline.py --data-root <root> --mix finepdfs_edu_vi=10000 --total 10000 --run-name finepdfs_edu_10k
# toàn bộ, chia phần, CPU (cùng lệnh với VJOL / VISTA)
make pipeline-cpu ROOT=<root> SOURCES="finepdfs_edu_vi finepdfs_vi" [JOBS=..] [SHARDS=..]
```

`make pipeline-cpu` cần chỉnh: `SOURCES` hiện được truyền cho `run_pipeline.py --shard`, vốn chỉ chấp nhận vjol / vista; `scripts/pipeline_progress.py` và `summarize_runs.py` cũng chỉ biết hai nguồn đó.

## 9. Thứ tự việc

| Bước | Việc | Máy | Phụ thuộc |
|---|---|---|---|
| **F0** | `check_raw.py`: size, số dòng, schema, độ lệch `page_ends`, Edu ⊂ đầy đủ?, số id trùng; bọc tải vào `DatasetSpec` / checkpoint (không để `download_all.py` tự tải hai bộ này) | CPU | raw (xong) |
| **F1** | registry + adapter ingest (chia trang, làm sạch trang, lọc id, chia phần) + test không mạng | local | F0 |
| **F3a** | chạy mẫu 10.000 đoạn cho Edu → xem `report.html`, chỉnh ngưỡng, kiểm ghép dòng với markdown | CPU | F1 |
| **F2** | bộ lọc chủ đề (lấy mẫu → nhãn LLM → go/no-go → bộ phân loại → vùng xám → chọn) | 4 GPU | F0 |
| **F3b** | chạy mẫu cho phần thêm của bộ đầy đủ, chỉnh ngưỡng | CPU | F1, F2 |
| **F4** | chạy toàn bộ chia phần + dedup vòng 2 chung với VJOL / VISTA + `cpt_pack` | CPU | F3 |
| **F5** | cập nhật `SOURCES.md`, `PROGRESS.md`, `CLAUDE.md`, `docs/README.md`, vẽ lại sơ đồ bằng `draw_diagrams.py`, thêm mục `S-xx` vào `SERVER_TASK.md` | local | mỗi bước |

F1 và F2 độc lập, làm song song được; Edu đi hết F1 → F3a → F4 mà không chờ F2.

## 10. Rủi ro và điểm mở

- **Số liệu mẫu nhỏ**: 0,4 tỷ token thêm dựa trên ~6 file nghiên cứu; cổng go/no-go (5.7) giải quyết.
- **Nhãn LLM không phải chân lý**: precision / recall đo so với nhãn LLM; có kiểm tay 200 mẫu nhưng đó chỉ cho thấy xu hướng.
- **`page_ends` gần đúng**: chẻ trang có thể lệch; ảnh hưởng chỉ ở bước loại trang / xoá tiêu đề lặp, không làm mất chữ (kẹp biên).
- **rolmOCR**: 33% Edu; có thể có vòng lặp, LaTeX hỏng, bảng hỏng; chưa có thước đo riêng. Nếu mẫu cho thấy nặng, cân nhắc ngưỡng riêng theo `extractor`.
- **Văn bản bị cắt cụt (21%)** vẫn vào corpus; đoạn cuối cụt giữa câu. Chấp nhận (chỉ ghi meta).
- **Bản quyền PDF bên thứ ba**: giấy phép ODC-By + CommonCrawl ToU chỉ phủ phần của HF; `rights_status=unknown`, chỉ gắn nhãn.
- **Bộ lọc áp lên Edu** có thể cho nhãn khác với kỳ vọng (Edu lọc bằng classifier giáo dục của HF, miền hơi khác); kiểm bằng ~500 file Edu gán LLM.
- **RAM khi chạy toàn bộ**: chưa đo; chia phần (`--shard`) giống VJOL / VISTA.

## 11. Mọi thứ nằm ở đâu trên đĩa

```
data/
├── raw/finepdfs_edu_vi/data/vie_Latn/train/*.parquet            nguyên bản, không sửa
├── raw/finepdfs_vi/data/vie_Latn/{train,test}/*.parquet         nguyên bản, không sửa
├── processed/finepdfs_filter/                                   kết quả F2 (mục 5.9)
├── processed/pipeline_runs/finepdfs_{edu_vi,vi}_full_s<i>of<N>/ kết quả pipeline từng phần
├── state/dedup_index/finepdfs_{edu_vi,vi}/<run>.parquet         dấu vân tay dedup (cho vòng 2)
└── logs/finepdfs_download.log, finepdfs_filter_*.log, finepdfs_{…}_pipe_s<i>of<N>.log
```

## 12. Code (bản thiết kế ban đầu; trạng thái thật ở mục 13)

| File | Việc |
|---|---|
| `vi_corpus/finepdfs/` (`records.py`, `pages.py`, `topic/…`) | adapter ingest, chẻ trang, bộ lọc chủ đề (lấy mẫu, gán nhãn qua vLLM, đặc trưng, huấn luyện, chọn) |
| `vi_corpus/common/registry.py` | hai `SourceSpec` |
| `vi_corpus/pipeline/config.py` | `PROFILES`, `SOURCE_PRIORITY` |
| `vi_corpus/pipeline/ingest.py` | nhánh `finepdfs_*` trong `iter_book_source`, `input_files`; nâng `INGEST_VERSION` |
| `scripts/run_pipeline.py`, `scripts/run_pipeline_cpu.sh`, `Makefile`, `scripts/pipeline_progress.py`, `scripts/vista/summarize_runs.py` | mở `--shard` / `--take-all` / `SOURCES` cho hai nguồn mới |
| `vi_corpus/sea/datasets.py` (hoặc registry tải riêng) + `scripts/finepdfs/download.py` | tải có checkpoint / `--status`, tách khỏi `download_all.py` |
| `scripts/finepdfs/{check_raw,filter}.py` | F0, F2 |
| `tests/test_finepdfs_*.py` | chẻ trang (kể cả `page_ends` lệch), lọc id, chia phần, bộ lọc chủ đề với dữ liệu giả |

Quy ước repo vẫn áp dụng: docstring đầu file và mọi hàm bằng tiếng Việt có dấu; ghi mọi quyết định mới vào `DECISION_LOG.md`.

## 13. Đã code (2026-12-03, NS-59): bản đồ code và cách chạy

### 13.1 Bản đồ file

| File | Việc |
|---|---|
| `vi_corpus/finepdfs/layout.py` | đường dẫn, `normalize_id`, đơn vị = row group, chia phần `shard_units`, tập id Edu, đọc `selected_ids` / `topics` |
| `vi_corpus/finepdfs/pages.py` | chẻ trang theo `page_ends` (kẹp, đẩy về đầu dòng, lossless), bỏ trang sai ngôn ngữ / trống, bỏ tiêu đề - số trang |
| `vi_corpus/finepdfs/records.py` | adapter ingest (F1): `iter_records(shard=, token_budget=)`, lọc `finepdfs_vi` theo `selected_ids` trừ Edu, nối `topic` |
| `vi_corpus/finepdfs/check.py`, `scripts/finepdfs/check_raw.py` | F0: kiểm raw (`processed/finepdfs_filter/check_raw.json`) |
| `vi_corpus/finepdfs/catalog.py` | một lượt quét CPU: đặc trưng rẻ + 5.000 ký tự đầu + 1.000 ký tự giữa của mọi văn bản, mỗi row group một file |
| `vi_corpus/finepdfs/gpu_pool.py` | chạy việc trên N GPU: mỗi GPU một tiến trình, hàng đợi chung (GPU nhanh làm nhiều hơn), việc lỗi không dừng việc khác, kill -9 rồi chạy lại làm nốt |
| `vi_corpus/finepdfs/vllm_fleet.py` | N server vLLM (mỗi GPU một server, hoặc TP2 cho mô hình lớn) + client chọn server rảnh nhất, server tự tắt khi tiến trình cha chết |
| `vi_corpus/finepdfs/topic_labels.py`, `topic_llm.py` | nhãn, prompt (có hash), gán nhãn bằng LLM trên đội server, ghi nối JSONL, chạy lại bỏ qua id đã có |
| `vi_corpus/finepdfs/topic_embed.py` | embedding Qwen3-Embedding-0.6B (gộp token cuối, ~512 token đầu) trên nhiều GPU qua `gpu_pool` |
| `vi_corpus/finepdfs/topic_sample.py`, `topic_model.py`, `topic_select.py` | lấy mẫu eval / bơm thêm / Edu, hồi quy logistic + isotonic + ngưỡng theo precision, đo tỷ lệ nền + cổng, phiếu nhãn tay, vùng xám, chọn cuối |
| `scripts/finepdfs/filter.py` | F2 theo bước `catalog, sample, label, measure, features, train, score, adjudicate, select`, `gpucheck`, `all` |
| `vi_corpus/pipeline/{config,ingest,runner}.py`, `scripts/run_pipeline.py`, `vi_corpus/common/registry.py` | hai nguồn trong registry, `PROFILES` (chunked + take_all), `SOURCE_PRIORITY` 6, `--shard` mở cho `finepdfs_*`; hồ sơ / hạng ưu tiên / phiên bản adapter chỉ vào vân tay khi nguồn có trong `--mix` (không đổi vân tay các lần chạy cũ) |

### 13.2 Quyết định thực thi (Claude chọn, chủ dự án chưa duyệt từng điểm)

- **Chia phần theo row group** (`k % N`), không theo băm id: mỗi phần chỉ đọc đúng các row group của mình (băm id bắt mọi phần đọc lại cả 16 GB). Edu có 132 row group, bộ đầy đủ 1.230: `SHARDS=128` cho phần 1-2 row group (Edu) và ~10 (bộ đầy đủ).
- **`doc_id` = `<nguồn>:<uuid>:<8 ký tự sha256 văn bản>`** (id HF lặp, xem 3.3). `source_sha256` = sha256 của `text` gốc.
- **`SOURCE_PRIORITY` = 6** (không phải 4 như mục 6.1): 4 và 5 đã dùng cho `phap_luat_legacy` / `tulieuvankien`; FinePDFs vẫn thấp nhất.
- **Mẫu chạy thử** (không `--take-all`): đọc row group theo thứ tự ngẫu nhiên, 50 văn bản ngẫu nhiên mỗi row group, dừng khi đủ 3× số token cần; stage chunk lấy mẫu xuống số đoạn yêu cầu.
- **Vùng xám**: ngưỡng thấp đặt để vùng xám chiếm 5% số văn bản chưa có trong Edu (chia đều hai nhóm); `finepdfs_vi` chưa có `selected_ids.parquet` thì ingest BÁO LỖI (không lặng lẽ nạp 1,23 triệu văn bản).
- **Chia dữ liệu huấn luyện theo băm id**: eval → train 50% / calib 25% (isotonic + ngưỡng) / test 25% (số đo báo cáo); mẫu bơm thêm chỉ vào train. Không để ngưỡng được chọn và đo trên cùng một tập.
- **Điểm nhóm giữ** = xác suất đã hiệu chỉnh isotonic của từng nhóm (`giao_duc`, `nghien_cuu`); ngưỡng cao là ngưỡng thấp nhất đạt precision mục tiêu (0,85 / 0,75) xét tại ranh giới giữa các giá trị điểm khác nhau (điểm isotonic có nhiều giá trị bằng nhau; chọn theo vị trí k làm precision thật tụt xuống ~0,18, test bắt được lỗi này).

### 13.3 Cách chạy (từ gốc repo, sau `source /home/jovyan/dinh/env.sh`)

```bash
R=<data-root>
uv run python scripts/finepdfs/check_raw.py --data-root $R                                  # F0 (1 phút)
# F1 + F3: Edu không phải chờ F2. Chạy mẫu, xem report.html, chỉnh ngưỡng:
uv run --no-sync python scripts/run_pipeline.py --data-root $R --mix finepdfs_edu_vi=10000 --total 10000 --embedder none --run-name finepdfs_edu_10k
# F2 (bộ lọc chủ đề), mỗi bước chạy lại được:
F="uv run --no-sync python scripts/finepdfs/filter.py --data-root $R"
$F --step gpucheck --gpus 0,1,2,3          # mỗi tiến trình thấy đúng 1 GPU
$F --step catalog --jobs 64                # CPU, ~vài phút (đo: 24 row group / 19 giây với 32 tiến trình)
$F --step sample                           # eval 15.000 + bơm thêm 3.000 + Edu 500
$F --step label --gpus 0,1,2,3             # 4 server vLLM Qwen3-8B song song
$F --step measure                          # tỷ lệ nền, cổng go/no-go, phiếu nhãn tay hand_labels.csv  -> DỪNG, hỏi chủ dự án nếu dưới ngưỡng
$F --step features --gpus 0,1,2,3          # embedding toàn bộ, 4 tiến trình GPU
$F --step train; $F --step score
$F --step adjudicate --gpus 0,1,2,3        # vùng xám -> LLM tầng 2
$F --step select                           # selected_ids.parquet + topics.parquet + report.json
# F4: cả kho, CPU, chia phần (sau F2 cho finepdfs_vi):
make pipeline-cpu ROOT=$R SOURCES="finepdfs_edu_vi finepdfs_vi" SHARDS=128 JOBS=128
```

### 13.4 Số đo thật lần đầu (2026-12-03, một phần dữ liệu)

| Việc | Kết quả |
|---|---|
| F0 `check_raw` | 1 phút; Edu 131.190 dòng (131.176 id duy nhất), bộ đầy đủ 1.230.200 dòng (1.229.887 id duy nhất); Edu ⊂ bộ đầy đủ |
| Ingest Edu phần 5/64 (2 row group) | 1.999 văn bản trong 7,7 giây; 42.249 trang, bỏ 756 trang sai ngôn ngữ (1,8%) + 150 trang trống, bỏ 7.670 dòng tiêu đề / số trang; chẻ trang lossless trên 1.000 văn bản |
| Pipeline chung trên mẫu Edu 3.000 đoạn (từ 900 văn bản, 9.200 đoạn) | giữ 2.906 / 3.000; band A 2.844; mã nhiều nhất: `low_lang_score` 139, `mixed_language` 121, `repetitive` 75, `garbled_font` 33; lineage 100%; 1,5 phút (CPU) |
| Catalog (24 row group, 23.156 văn bản) | 19 giây, 32 tiến trình; 47 MB |
| `gpucheck` 4 GPU | mỗi tiến trình thấy đúng 1 GPU, việc chia đều 4/4/4/4 |
| Embedding Qwen3-Embedding-0.6B (24 file catalog) | chia đều 6/6/6/6 việc cho 4 GPU; ~136-153 văn bản/giây mỗi GPU (~470 token/văn bản), ước ~40 phút cho 1,36 triệu văn bản trên 4 GPU (chưa chạy cả bộ); lần đầu khởi động mất ~6 phút do cache lạnh trên ổ mạng (nạp lại ~16 giây) |
| Đội vLLM 4 server (Qwen3-0.6B, 800 văn bản) | 4 server dựng song song, mỗi server nhận ~205 yêu cầu (đều); 92 văn bản/giây; server tắt sạch, GPU giải phóng; khởi động lạnh lần đầu 627 giây (4 server biên dịch cùng lúc) |
| **F2 trọn chuỗi trên catalog thử** (24 row group = 23.156 văn bản; Qwen3-8B thật, 4 GPU): `sample` → `label` → `measure` → `train` → `score` → `adjudicate` → `select` | chạy hết không lỗi trong ~9 phút. Gán nhãn 2.000 văn bản (eval 1.500 + bơm thêm 300 + Edu 200): **20-28 văn bản/giây trên 4×Qwen3-8B** (ước ~10 phút cho eval 15.000; ~40 phút cho ~60.000 văn bản vùng xám), `parse_error` 3/2.000; khởi động 4 server Qwen3-8B 150 giây (lần 1) và 105 giây (lần 2, có cache biên dịch). Tầng 2 gán 1.416 văn bản vùng xám |
| Tỷ lệ nhãn LLM trên eval 1.500 (catalog thử) | `hanh_chinh_phap_luat` 52%, `khac` 22%, `giao_duc` 14%, `nghien_cuu` 6,7%, `tai_chinh_doanh_nghiep` 5,5%: nhóm giữ ~21%, **cao hơn nhiều so với giả định thiết kế (~6-8%, mục 5.1)**; phải xem lại bằng số đo trên catalog đủ và nhãn tay ~200 mẫu trước khi tin |
| Bộ phân loại trên 1.797 nhãn (quá ít, chỉ để chạy thử) | `giao_duc` không đạt precision 0,85 trên tập hiệu chỉnh nên ngưỡng cao = 1,01 (mọi văn bản `giao_duc` vào vùng xám / LLM); `nghien_cuu`: precision 0,65, recall 0,85 trên test; độ khớp với nhãn LLM trên 200 văn bản Edu 73,5% (giữ / bỏ 80%). Số này sẽ khác khi có 15-18 nghìn nhãn |
| Cổng go/no-go trên catalog thử | **vô nghĩa** (catalog chỉ có ~12.000 / 1.230.200 văn bản, Edu chỉ phủ 9%); `measure` nay tự phát hiện catalog thiếu (< 99% số dòng raw) và trả `go: null` kèm lý do thay vì phán |

Việc chưa kiểm: chạy cả kho (catalog đủ, `label` 18.000 mẫu, `features` ~1,36 triệu văn bản), nhãn tay, chia phần `make pipeline-cpu` cho FinePDFs, dedup vòng 2 với các nguồn khác, vẽ lại sơ đồ (`scripts/draw_diagrams.py` chưa có FinePDFs F1/F2).
