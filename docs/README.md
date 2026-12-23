# vi-corpus-etl

ETL xây **corpus tiếng Việt cho LLM** từ nhiều nguồn, có truy vết nguồn gốc (provenance) cho từng bản ghi. Mục tiêu và quy mô: hàng tỷ token sạch (mức làm việc ≥10B, W7), ≥95% truy vết nguồn, dedup exact + fuzzy, knowledge unit cho CPT / SFT / Hybrid.

**Số token (đo 2026-12-08, token tiếng Việt Qwen3):** raw **139,36 tỷ** (14 nguồn), sau lọc ngôn ngữ / chất lượng / dedup **97,74 tỷ** (12 nguồn, ngoài SEA 5,98 tỷ); chưa qua stage `content`, chưa tính ~1,41 triệu trang chờ OCR. **Số đó là của 2026-12-08; các nguồn chạy sau đó (`fineweb2_vi` 53,79 tỷ, `bkai_news` 7,45 tỷ, `tmnam20_news` 0,67 tỷ, `hplt2_vi` 50,23 tỷ, `finewiki_vi` 0,46 tỷ, `stbook` 138,7M token, token mọi ngôn ngữ) chưa nằm trong báo cáo**, xem bảng dưới và [`sources/SOURCES.md`](sources/SOURCES.md). Chi tiết và cảnh báo (SEA chiếm ~94%, chất lượng SEA-LION-Pile v1): [`project/BAO_CAO_TOKEN_2026-12-08.html`](project/BAO_CAO_TOKEN_2026-12-08.html), [`project/PROGRESS.md`](project/PROGRESS.md) mục 1a.

| Nguồn | Nội dung | Trạng thái (2026-12-17) |
|---|---|---|
| SEA (3 bộ của AI Singapore) | Văn bản web + hội thoại instruct, phần tiếng Việt | **Tải** xong (Phần A); pipeline chung cả kho **xong** (127,8 triệu đoạn / 91,76 tỷ token); MinIO đủ, HF còn thiếu 64/128 file `sea_lion_pile_v1` |
| stbook.vn | Sách NXB Chính trị quốc gia Sự thật (PDF dạng ảnh) | Đã tải; **OCR** chuỗi VLM xong 701/744 sách (Phần B); pipeline CPU cả kho xong (16 phần, 121.113 đoạn / 138,7M token, đã đẩy MinIO; HF chưa); trước khi OCR lại đọc `docs/sources/STBOOK_OCR.md` |
| Giáo trình (Google Drive) | Giáo trình đại học 16 ngành (PDF, pptx, ...), tải bằng rclone | **Đợt 1 xong**: OCR GPU + pipeline CPU, giữ 54.650 đoạn / 63,33 triệu token (`docs/project/PROGRESS.md` mục 1c; code và GT-xx ở nhánh `giao_trinh_pipeline-tu`, đã merge vào `main`). Đợt 2 (`giao_trinh_bo_sung_v1`) đang làm ở phiên khác |
| VJOL | Bài báo khoa học (PDF theo năm + metadata tạp chí), chỉ xử lý | **Trích text + làm sạch** (Phần G); lớp chữ + pipeline CPU cả kho xong (905.636 đoạn / 1,02 tỷ token), OCR GPU chờ |
| VISTA | Bài báo khoa học (PDF), chỉ xử lý, dùng chung bộ xử lý với VJOL | Code xong, pipeline CPU cả kho xong (194.432 đoạn / ~217M token, Phần H); OCR GPU chờ |
| `phap_luat` + `vbpl` | Văn bản pháp luật: dataset HF + crawl vbpl.vn | **Xong bản CPU** (2026-11-28): 555.055 đoạn / 632M token; `phap_luat_legacy` 1,71 triệu đoạn / 2,22 tỉ token; đã đẩy HF + MinIO |
| `anle` | Bản án, án lệ (anle.toaan.gov.vn) | **Xong bản CPU** (2026-12-04): 11.685 đoạn / 1.661 văn bản / 12,99M token; 137 văn bản chờ OCR GPU |
| `tulieuvankien` | Văn kiện Đảng, pháp luật, sách, tin (tulieuvankien.dangcongsan.vn) | Crawl xong (2026-12-02); **xong bản CPU chưa OCR** (2026-12-04): 94.439 đoạn / 112,99M token; 130.805 trang scan chờ OCR GPU |
| `finepdfs_edu_vi`, `finepdfs_vi` | FinePDFs tiếng Việt (HF) | **Pipeline cả kho xong** (NS-59, NS-64..NS-70, `docs/design/FinePDFs.md` mục 13): 1,34 tỷ + 585 triệu token; đã đẩy MinIO, chưa lên HF |
| `fineweb2_vi` | FineWeb-2 tiếng Việt (HF) | **Pipeline cả kho xong** (256 phần, NS-96): 55,19 triệu đoạn / 53,79 tỷ token; đã đẩy MinIO (raw + processed), HF chưa |
| `finewiki_vi` | Wikipedia tiếng Việt (HF FineWiki) | **Xong** (32 phần): 1,43 triệu đoạn / 458,3M token; MinIO có, HF chưa |
| `bkai_news`, `tmnam20_news` | Tin báo tiếng Việt (HF BKAINewsCorpus, tmnam20/Vietnamese-News) | **Xong cả kho** (2026-12-13, dedup toàn cục chung): 10,73 triệu đoạn / 7,45 tỷ token và 864.853 đoạn / 0,67 tỷ; MinIO raw + processed, HF chưa |
| `hplt2_vi` | HPLT 2.0 `vie_Latn` (web, Common Crawl + Internet Archive) | **Xong cả kho** (1.000 phần, 2026-12-16, NS-106, NS-109): 57,55 triệu đoạn / 50,23 tỷ token (sau `content` + dedup toàn cục); MinIO raw + processed + interim, HF chưa; `docs/sources/HPLT2.md` |
| Nguồn đã chọn, chưa có pipeline | `luanvan_vnu` (NS-71), HPLT 3.0 (chưa tải), `cbba_toaan` + `ccnews_vi` (mới có script tải `scripts/cbba/`, `scripts/ccnews/`, NS-88) | Xem `docs/sources/SOURCES.md` |

Stage `content` (lọc từ khoá cờ bạc / người lớn, tầng 1) đã code và chạy cho `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi`; tầng mô hình (NS-91) chưa code: [`design/CONTENT_FILTER.md`](design/CONTENT_FILTER.md). Quy tắc đẩy (2026-12-04): chỉ đẩy đoạn sạch (parquet) sau dedup / `content`, không `cpt_segments`; MinIO chỉ data thuần, HF luôn có `README_<nguồn>.md`.

## Mục lục tài liệu (`docs/`)

| Thư mục | File | Nội dung |
|---|---|---|
| (gốc) | `README.md` | file này: hướng dẫn chạy từng phần + mục lục |
| `project/` | [`DECISION_LOG.md`](project/DECISION_LOG.md) | mọi quyết định của chủ dự án theo phiên (ngày, quyết định, lý do, trạng thái) |
| | [`PROGRESS.md`](project/PROGRESS.md) | tiến độ so với bảng Milestone W1–W8 |
| | [`ROADMAP.md`](project/ROADMAP.md) | lộ trình theo tuần + thứ tự triển khai code |
| | [`TASKS.md`](project/TASKS.md) | việc cần chốt (K), cần đo (E), cần code (L) cho pipeline CPT + SFT |
| | [`BAO_CAO_TOKEN_2026-12-08.html`](project/BAO_CAO_TOKEN_2026-12-08.html) | token tiếng Việt theo nguồn, raw và sau xử lý (số chuẩn của 14 nguồn tới 2026-12-08; mở bằng trình duyệt) |
| | [`DU_KIEN_TOKEN_2026-12-11.html`](project/DU_KIEN_TOKEN_2026-12-11.html) | báo cáo dự kiến token, phân loại nguồn, chất lượng A–D, pipeline chung + vòng lặp xử lý từng nguồn, stage `content` (NS-89..NS-95) |
| | [`BAO_CAO_TUAN_2026-12-04.html`](project/BAO_CAO_TUAN_2026-12-04.html) | báo cáo tuần 2026-12-04 |
| | [`SERVER_TASK.md`](project/SERVER_TASK.md) | việc phải chạy trên GPU server, lệnh + cách đọc kết quả (S-0 … S-29; S-31 của giáo trình, GT-15, nằm ở nhánh `giao_trinh_pipeline-tu`) |
| `design/` | [`PROJECT_ARCHITECTURE.md`](design/PROJECT_ARCHITECTURE.md) | cây thư mục code, cấu trúc `data/`, luồng từng nguồn |
| | [`PIPELINE.md`](design/PIPELINE.md) | thiết kế pipeline chung, sơ đồ, các đợt thay đổi |
| | [`CONTENT_FILTER.md`](design/CONTENT_FILTER.md) | ý tưởng + trạng thái stage `content` (lọc rác, nhạy cảm; tầng 1 từ khoá đã code, tầng mô hình chưa; NS-91, NS-93, NS-94) |
| | [`CONTENT_MODEL.html`](design/CONTENT_MODEL.html) | tầng mô hình của stage `content` (teacher + student), thiết kế và kế hoạch trong một file (NS-136..NS-140): sơ đồ pipeline 7 bước bấm được, chi phí và số ngày node 8× B300, trang chi tiết từng bước (bước 2 chọn teacher, bước 5 chọn student) |
| | [`QUY_TRINH_XU_LY_NGUON.md`](design/QUY_TRINH_XU_LY_NGUON.md) | **quy trình chuẩn xử lý một nguồn**: vòng lặp chạy mẫu - đọc kiểm - sửa, chạy cả kho, hỏi chủ dự án, đẩy raw + processed lên MinIO |
| | [`FinePDFs.md`](design/FinePDFs.md), [`VJOL.md`](design/VJOL.md), [`VISTA.md`](design/VISTA.md) | pipeline chi tiết từng nguồn PDF (có sơ đồ Mermaid): FinePDFs (thiết kế + code F0–F2, đã chạy cả kho), VJOL, VISTA (đã chạy cả kho bằng CPU) |
| `sources/` | [`SOURCES.md`](sources/SOURCES.md) | danh mục nguồn đã chọn (owner, license, domain, trạng thái) |
| | [`SOURCE_CANDIDATES.md`](sources/SOURCE_CANDIDATES.md) | khảo sát nguồn ứng viên + kiểm chất lượng trên mẫu |
| | [`WIKI_FINEWEB_LUANVAN.md`](sources/WIKI_FINEWEB_LUANVAN.md) | đề xuất cách lấy `finewiki_vi`, `fineweb2_vi`, `luanvan_vnu` (số đo 2026-12-08, chưa chốt) |
| | [`WIKI_SO_SANH.md`](sources/WIKI_SO_SANH.md) | so sánh `wikimedia/wikipedia` với FineWiki cho `finewiki_vi` |
| | [`BKAI_NEWS.md`](sources/BKAI_NEWS.md) | `bkai_news`: dữ liệu, cách làm, 4 vòng làm sạch, kế hoạch cả kho |
| | [`TMNAM20_NEWS.md`](sources/TMNAM20_NEWS.md) | `tmnam20_news`: dữ liệu, luật làm sạch 8 báo, nhật ký 4 vòng, đối chiếu tiêu chí dừng, còn lại |
| | [`HPLT2.md`](sources/HPLT2.md) | `hplt2_vi`: dữ liệu, luật làm sạch và lọc trang spam, nhật ký 5 vòng, việc chờ duyệt trước khi chạy cả kho |
| | [`GIAO_TRINH.md`](sources/GIAO_TRINH.md), [`VISTA.md`](sources/VISTA.md), [`PHAP_LUAT.md`](sources/PHAP_LUAT.md), [`ANLE.md`](sources/ANLE.md), [`TULIEUVANKIEN_INSPECT.md`](sources/TULIEUVANKIEN_INSPECT.md), [`STBOOK_OCR.md`](sources/STBOOK_OCR.md) | chiến lược / kế hoạch / khảo sát xử lý từng nguồn |
| | [`read_me/`](sources/read_me/) (`README_vbpl.md`, `README_anle.md`, `README_tulieuvankien.md`, `README_sea.md`, `README_finepdfs.md`, `README_giao_trinh.md`) | README từng nguồn đẩy kèm lên Hugging Face (sơ đồ pipeline + cách xử lý); `README_vista_vjol.md` đã đẩy lên HF nhưng **chưa có bản trong repo** |
| | [`PERMISSION_EMAILS.md`](sources/PERMISSION_EMAILS.md) | thư xin phép dữ liệu (bản nháp, chờ duyệt) |
| | [`NGUON_DU_LIEU.html`](sources/html/NGUON_DU_LIEU.html), [`TULIEUVANKIEN_INSPECT.html`](sources/html/TULIEUVANKIEN_INSPECT.html) | trang HTML tổng hợp nguồn dữ liệu và khảo sát tulieuvankien (mở bằng trình duyệt) |
| | [`VJOL_PIPELINE.html`](sources/html/VJOL_PIPELINE.html) | trang giải thích pipeline VJOL (mở bằng trình duyệt) |
| | [`VBPL_CRAWL_REPORT.html`](sources/html/VBPL_CRAWL_REPORT.html) | báo cáo thí nghiệm chiến lược crawl vbpl.vn: so sánh cách lấy dữ liệu, rate limit, chống crawl, quy mô, thời gian (NS-23; mở bằng trình duyệt) |
| | [`CC_C4_KHAO_SAT.html`](sources/html/CC_C4_KHAO_SAT.html) | khảo sát Common Crawl, C4/mC4 và các bộ tiếng Việt dẫn xuất (CC-100, OSCAR, CulturaX, MADLAD, HPLT, FineWeb-2, SEA, Viettel, BKAI...): nguồn gốc, hậu xử lý, quy mô (văn bản / GB / token), đo mẫu, có hợp huấn luyện LLM nội bộ không (2026-12-04; mở bằng trình duyệt) |
| `training/` | [`SUGGESTION_v2.md`](training/SUGGESTION_v2.md) | đề xuất pipeline CPT + SFT đầy đủ (bản hiện hành, chưa phải quyết định) |
| | [`SUGGESTION.md`](training/SUGGESTION.md) | bản đề xuất đầu tiên + thuật ngữ |
| `diagrams/` | `*.svg` | sơ đồ luồng chính và luồng con (`scripts/draw_diagrams.py` vẽ lại 00–08, 22, 23, 24, 25, 27) |

Quy ước: mọi file `.md` trừ `CLAUDE.md` nằm trong `docs/`; quyết định mới ghi vào `project/DECISION_LOG.md`.

Phần còn lại của README mô tả phần đã có code: **Phần A** tải dữ liệu SEA, **Phần B** OCR sách stbook, **Phần C** chạy tất cả bằng `scripts/run_all.py`, **Phần D** pipeline xử lý end-to-end trên N mẫu (có visualize, chạy nhiều GPU), **Phần E** công cụ hệ thống đọc .doc / .ppt / .djvu, **Phần F** so sánh engine OCR, **Phần G** trích text VJOL, **Phần H** VISTA và chạy cả kho VJOL + VISTA.

---

# Phần A — Tải dữ liệu SEA

Tải **phần tiếng Việt** của 3 bộ dữ liệu do AI Singapore công bố trên Hugging Face, giữ nguyên file gốc.
Có **checkpoint**: nếu bị crash, mất mạng hoặc máy khởi động lại, chỉ cần chạy lại đúng lệnh cũ là tải tiếp.

| Bộ dữ liệu | Repo trên Hugging Face | Thư mục tiếng Việt | Số file | Dung lượng | Định dạng |
|---|---|---|---|---|---|
| SEA-Instruct-2602 | [`aisingapore/SEA-Instruct-2602`](https://huggingface.co/datasets/aisingapore/SEA-Instruct-2602) (bị khoá, cần xin quyền) | `Vietnamese/` | 12 | ~2,7 GB | parquet |
| SEA-PILE-v2 | [`aisingapore/SEA-PILE-v2`](https://huggingface.co/datasets/aisingapore/SEA-PILE-v2) | `vi/` | 253 | ~132 GB | parquet |
| SEA-LION-Pile v1 | [`aisingapore/SEA-PILE-v1`](https://huggingface.co/datasets/aisingapore/SEA-PILE-v1) | `sea-pile-mc4/vi/` | 329 | ~107 GB | jsonl.gz |
| **Tổng** | | | **594** | **~242 GB** | |

> Bước tải **chỉ tải về, chưa lọc**. Thư mục tiếng Việt đã được tác giả chia sẵn theo ngôn ngữ.
> Nếu sau này cần lọc thì bước lọc sẽ đọc từ `data/raw/sea_vi/` và ghi ra một thư mục riêng, không phải tải lại.

---

## 1. Chuẩn bị (làm một lần)

### 1.1. Yêu cầu
- Linux (máy chủ Jupyter Lab) và [uv](https://docs.astral.sh/uv/) để cài thư viện. uv tự lo Python ≥ 3.10 nếu máy chưa có.
  Nếu máy chủ chưa có uv:
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh     # hoặc: pip install uv
  ```
- Ổ đĩa trống **≥ 260 GB** cho cả 3 bộ (242 GB dữ liệu + chỗ cho file đang tải dở).
- Tài khoản Hugging Face **đã được duyệt quyền** vào `aisingapore/SEA-Instruct-2602`:
  mở trang dataset, bấm đồng ý điều khoản.

### 1.2. Lấy code về máy chủ Jupyter
Mở **Terminal** trong Jupyter Lab (File → New → Terminal):
```bash
git clone https://github.com/ArrayPowerPlay/vi-corpus-etl.git
cd vi-corpus-etl
uv sync --no-dev     # tạo .venv và cài đúng phiên bản thư viện ghi trong uv.lock
```
- `uv sync --no-dev` chỉ cài thư viện cần để tải. Bỏ `--no-dev` nếu muốn chạy test.
- Mọi lệnh bên dưới đều chạy qua `uv run ...`, nên không cần tự kích hoạt `.venv`.

### 1.3. Khai báo token Hugging Face
```bash
cp .env.example .env
nano .env          # hoặc mở .env bằng trình soạn thảo của Jupyter
```
Nội dung file `.env`:
```
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxx
```
- `.env` đã nằm trong `.gitignore` nên **không bị đẩy lên git**.
- Nếu biến môi trường `HF_TOKEN` đã được đặt sẵn (ví dụ `export HF_TOKEN=...`) thì biến môi trường được ưu tiên hơn file `.env`.
- Tạo token tại https://huggingface.co/settings/tokens (quyền **Read** là đủ).

---

## 2. Chạy

### 2.1. Các script

| Script | Tải bộ nào |
|---|---|
| `scripts/sea/download_sea_instruct_2602.py` | SEA-Instruct-2602 |
| `scripts/sea/download_sea_pile_v2.py` | SEA-PILE-v2 |
| `scripts/sea/download_sea_lion_pile_v1.py` | SEA-LION-Pile v1 |
| `scripts/sea/download_all.py` | Cả 3 bộ, lần lượt: Instruct → v2 → v1 (bộ nhỏ trước) |

Cả 4 script dùng **chung một bộ tham số**.

### 2.2. Tham số

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--data-root ĐƯỜNG_DẪN` | biến `SEA_DATA_ROOT`, nếu không có thì `./data` | Thư mục lưu dữ liệu. **Nên trỏ tới ổ đĩa lớn nhất.** |
| `--workers N` | `8` | Số file tải cùng lúc. Mạng mạnh có thể tăng lên 12–16. Nếu hay bị lỗi 429 (HF chặn vì gọi quá nhiều) thì giảm xuống 4. |
| `--limit-files N` | không giới hạn | Chỉ tải N file đầu tiên, để **chạy thử**. |
| `--verify-sha256` | tắt | Sau khi tải, tính mã sha256 và so với HF để chắc chắn file không hỏng. Tốn thêm CPU/đọc đĩa, khoảng vài giây mỗi file. |
| `--max-retries N` | `5` | Số lần thử lại mỗi file khi lỗi mạng. Thời gian chờ tăng dần: 10s, 20s, 40s… tối đa 5 phút. |
| `--status` | tắt | Chỉ **xem tiến độ** rồi thoát, không tải gì. Không cần mạng, chạy được khi đang có tiến trình tải chạy nền. |
| `-h`, `--help` | | Xem hướng dẫn tham số. |

### 2.3. Chạy thử trước (khuyên làm)
```bash
uv run python scripts/sea/download_sea_instruct_2602.py --data-root /duong/dan/data --limit-files 1 --verify-sha256
uv run python scripts/sea/download_sea_instruct_2602.py --data-root /duong/dan/data --status
```
Nếu thấy `Xong 1/1 file` là token và mạng đều ổn.

### 2.4. Chạy thật (chạy nền, không sợ đóng trình duyệt)
**Chạy trong Terminal của Jupyter, không chạy trong ô notebook.** Nếu chạy trong notebook, kernel chết hoặc bấm Restart sẽ làm dừng việc tải.

```bash
cd vi-corpus-etl
nohup uv run python scripts/sea/download_all.py --data-root /duong/dan/data --workers 8 --verify-sha256 \
      > download_all.out 2>&1 &
```
- Sau lệnh này có thể đóng tab, tắt máy tính cá nhân; máy chủ vẫn tiếp tục tải.
- Muốn chỉ tải một bộ thì thay `download_all.py` bằng script của bộ đó.

Cách khác là dùng `tmux`, nếu máy chủ có sẵn:
```bash
tmux new -s sea
uv run python scripts/sea/download_all.py --data-root /duong/dan/data --workers 8
# Ctrl+B rồi D để thoát ra, tiến trình vẫn chạy. Quay lại: tmux attach -t sea
```

Nếu buộc phải chạy từ notebook, dùng ô sau. Nó khởi động tiến trình **tách rời** khỏi kernel:
```python
import subprocess
subprocess.Popen(
    "nohup uv run python scripts/sea/download_all.py --data-root /duong/dan/data --workers 8 > download_all.out 2>&1 &",
    shell=True, cwd="/duong/dan/vi-corpus-etl",
)
```

### 2.5. Theo dõi
```bash
uv run python scripts/sea/download_all.py --data-root /duong/dan/data --status   # tiến độ từng bộ
tail -f download_all.out                                              # log trực tiếp (Ctrl+C để thoát xem)
ls /duong/dan/data/logs/                                              # log chi tiết từng lần chạy
```
Ví dụ kết quả `--status`:
```
[sea_pile_v2] SEA-PILE-v2 (văn bản web, ~132 GB, 253 file parquet)
  Revision : 77573cc846
  Xong     : 120/253 file | 62.4/132.3 GB (47.2%)
  Lỗi      : 0 file
```
> `--status` báo theo danh sách file của **lần chạy gần nhất**. Nếu lần gần nhất là chạy thử với `--limit-files 1`
> thì nó sẽ báo `1/1`. Chạy thật một lần là con số được cập nhật đủ.

### 2.6. Dừng và chạy tiếp
- Dừng: `Ctrl+C` nếu đang chạy trực tiếp. Nếu đang chạy nền:
  ```bash
  pkill -f download_all.py
  ```
- Chạy tiếp: gõ lại **đúng lệnh cũ**. Chương trình sẽ:
  1. bỏ qua các file đã tải xong và đã kiểm tra;
  2. dọn các file tải dở còn sót từ lần trước;
  3. tải lại từ đầu những file đang tải dở lúc bị dừng;
  4. thử lại các file bị lỗi ở lần trước.

---

## 3. Checkpoint hoạt động thế nào

- **Đơn vị checkpoint là từng file** trên Hugging Face, mỗi file khoảng 200–500 MB. Tải xong một file thì kiểm tra kích thước (và sha256 nếu bật `--verify-sha256`), rồi ghi ngay một file đánh dấu vào `data/state/<bộ>/`.
- File đánh dấu được ghi theo kiểu an toàn: ghi ra file tạm rồi đổi tên. Vì vậy dù máy tắt đột ngột giữa lúc ghi, cũng không bao giờ có file đánh dấu bị hỏng.
- Khi crash, phần mất đi chỉ là **các file đang tải dở**, tối đa bằng `--workers` file (8 × ~500 MB ≈ 4 GB). Thư viện `huggingface_hub` không hỗ trợ tải tiếp một file dở, nên những file đó được tải lại từ đầu.
- **Chống chạy trùng:** nếu lỡ chạy hai lệnh cho cùng một bộ, lệnh thứ hai báo
  `Đang có một tiến trình khác tải bộ này` rồi thoát. Khoá tự nhả khi tiến trình kết thúc hoặc crash.
- **Cố định phiên bản:** mỗi lần chạy dùng một mã commit cố định của repo HF. Nếu tác giả cập nhật một file (đổi kích thước hoặc sha256), file đó được tự động tải lại ở lần chạy sau.

---

## 4. Dữ liệu được lưu ở đâu

```
<data-root>/
├── raw/sea_vi/                            # BẢN GỐC, giữ nguyên file và cấu trúc thư mục như trên HF
│   ├── sea_instruct_2602/Vietnamese/train-000xx-of-00012.parquet
│   ├── sea_pile_v2/vi/train-00xxx-of-00253.parquet
│   └── sea_lion_pile_v1/sea-pile-mc4/vi/mc4-vi-00xxx-00328.jsonl.gz
├── state/<bộ>/                            # checkpoint
│   ├── _manifest.json                     #   danh sách file cần tải (dùng cho --status)
│   └── <tên-file>.json                    #   trạng thái từng file: done / failed + kích thước, sha256, thời gian
└── logs/<bộ>_<ngày_giờ>.log               # log từng lần chạy
```
Mỗi `raw/sea_vi/<bộ>/` còn có thư mục ẩn `.cache/huggingface/` do thư viện HF tạo ra. Thư mục này nhỏ, **đừng xoá khi đang tải**.

### Đã tải theo cấu trúc cũ (`raw/<bộ>/`)? Chuyển sang cấu trúc mới, không phải tải lại
Trước đây dữ liệu nằm ở `raw/<bộ>/`. Trên máy chủ, chạy đúng các lệnh sau (thay đường dẫn cho đúng), **không cần di chuyển `state/`**:
```bash
cd /duong/dan/data/raw
mkdir -p sea_vi
mv sea_instruct_2602 sea_pile_v2 sea_lion_pile_v1 sea_vi/
```
`state/<bộ>/` chỉ lưu đường dẫn tương đối trong repo HF, kích thước và sha256, nên chạy lại lệnh tải cũ (hoặc `--status`) sẽ thấy `Xong N/N file` và không tải lại gì.
Chỉ chuyển các thư mục SEA; `raw/stbook/` giữ nguyên chỗ cũ.

### Cột dữ liệu
- **SEA-PILE-v2** (parquet): `text, dump, timestamp, url, warc-record-id`
- **SEA-LION-Pile v1** (jsonl.gz, mỗi dòng một JSON): `id, text`
- **SEA-Instruct-2602** (parquet): 23 cột metadata (`prompt_primary_language`, `prompt_primary_domain`, `prompt_complexity`, …) và `conversations`.
  Chú ý: `conversations` là **chuỗi** dạng Python (nháy đơn, `None`), phải đọc bằng `ast.literal_eval`, **không** dùng `json.loads`.

### Đọc dữ liệu đã tải
```python
from datasets import load_dataset   # cần thêm thư viện: uv add datasets

pile_v2 = load_dataset("parquet", data_files="/duong/dan/data/raw/sea_vi/sea_pile_v2/vi/*.parquet",
                       split="train", streaming=True)
pile_v1 = load_dataset("json", data_files="/duong/dan/data/raw/sea_vi/sea_lion_pile_v1/sea-pile-mc4/vi/*.jsonl.gz",
                       split="train", streaming=True)
instruct = load_dataset("parquet", data_files="/duong/dan/data/raw/sea_vi/sea_instruct_2602/Vietnamese/*.parquet",
                        split="train")

import ast
messages = ast.literal_eval(instruct[0]["conversations"])   # list[{"role": ..., "content": ...}]
```

---

## 5. Thời gian ước tính

Khi thử nghiệm, tốc độ tải từ Hugging Face là 16–34 MB/s. Thời gian thực tế phụ thuộc vào mạng của máy chủ:

| Tốc độ mạng | Cả 3 bộ (~242 GB) |
|---|---|
| 20 MB/s | ~3,4 giờ |
| 50 MB/s | ~1,3 giờ |
| 100 MB/s | ~40 phút |

---

## 6. Xử lý sự cố

| Hiện tượng | Nguyên nhân / cách xử lý |
|---|---|
| `Không tìm thấy HF_TOKEN` | Chưa tạo file `.env`, hoặc file `.env` không nằm ở thư mục gốc repo. Xem mục 1.3. |
| `GatedRepoError` / `401` / `403` với SEA-Instruct | Tài khoản chưa được duyệt quyền vào dataset, hoặc token sai hay hết hạn. |
| Nhiều cảnh báo `thử lại sau …s`, lỗi `429` | HF đang giới hạn tốc độ. Giảm `--workers` (ví dụ 4). |
| `Đang có một tiến trình khác tải bộ này` | Đã có một lệnh đang chạy. Xem bằng `ps aux | grep download_`, hoặc chờ nó xong. |
| `--status` báo có file lỗi | Chạy lại đúng lệnh cũ để thử lại. Nếu vẫn lỗi, xem chi tiết trong `logs/`. |
| Hết ổ đĩa | Chuyển sang ổ lớn hơn bằng `--data-root`. Có thể chép sẵn thư mục `data/` cũ sang ổ mới, checkpoint vẫn dùng tiếp được. |

---

# Phần B — OCR sách stbook.vn

Sách do repo [`stbook_crawler`](https://github.com/ArrayPowerPlay/stbook_crawler) tải về là **PDF dạng ảnh** (mỗi trang là một ảnh JPEG, không có chữ để copy).
Muốn đưa vào corpus thì phải **OCR** (nhận dạng chữ trong ảnh):

1. **PaddleOCR** tìm vị trí các dòng chữ trên trang.
2. **VietOCR** đọc chữ trong từng dòng. (Bộ đọc chữ của PaddleOCR làm mất dấu tiếng Việt nên không dùng.)

Kết quả thử trên sách thật: gần như đúng hoàn toàn, thỉnh thoảng sai chữ hoa/thường hoặc dấu câu.

## B1. Chuẩn bị

```bash
uv sync --group ocr     # cài thêm PaddleOCR, VietOCR, torch, PyMuPDF (vài GB, lần đầu hơi lâu)
```
Chép (hoặc tạo symlink) **nguyên thư mục `data/` của stbook-crawler** vào `<data-root>/raw/stbook/`, không sửa gì bên trong:
```bash
ln -s /duong/dan/stbook_crawler/data /duong/dan/data/raw/stbook
```
Hoặc để nguyên chỗ cũ và truyền `--stbook-root /duong/dan/stbook_crawler/data`.
Có thể tải sách ngay trong repo này: `uv run python scripts/stbook/crawl.py --download-pdf` (ghi vào `<data-root>/raw/stbook`).

Cấu trúc stbook-crawler tạo ra (chỉ đọc, không sửa):
```
raw/stbook/
├── <danh-mục>/books.json                 # metadata sách: tên, tác giả, năm XB, số trang, ...
├── <danh-mục>/content/<product_id>.pdf   # PDF sách miễn phí
├── <danh-mục>/content/<product_id>_pages/  # sách đang tải dở → bỏ qua
└── crawl.log
```

## B2. Chạy

```bash
# chạy thử 1 cuốn (máy không có GPU thì thêm --device cpu)
uv run python scripts/stbook/ocr.py --data-root /duong/dan/data --limit-books 1

# chạy thật, chạy nền trong Terminal của Jupyter
nohup uv run python scripts/stbook/ocr.py --data-root /duong/dan/data > ocr_stbook.out 2>&1 &

# xem tiến độ
uv run python scripts/stbook/ocr.py --data-root /duong/dan/data --status
```

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--data-root` | biến `SEA_DATA_ROOT`, nếu không có thì `./data` | Thư mục gốc dữ liệu (dùng chung với Phần A). |
| `--stbook-root` | `<data-root>/raw/stbook` | Thư mục `data/` của stbook-crawler. |
| `--device` | `cuda` | Chạy VietOCR trên GPU (`cuda`) hay CPU (`cpu`). |
| `--limit-books N` | không giới hạn | Chỉ OCR N cuốn, để chạy thử. |
| `--status` | tắt | Chỉ in số cuốn đã OCR xong / tổng số cuốn có PDF. |

- **Checkpoint theo cuốn**: xong cuốn nào ghi file kết quả cuốn đó ngay. Bị ngắt (kể cả `kill -9`) thì chạy lại đúng lệnh cũ,
  chỉ mất cuốn đang làm dở. Nếu PDF được tải lại (kích thước đổi) thì cuốn đó được OCR lại.
- **PDF hỏng** (stbook-crawler bị kill đúng lúc đang ghi PDF) được phát hiện và bỏ qua, log ghi
  `PDF hỏng, cần xoá và tải lại bằng stbook-crawler`. Xoá file PDF đó, chạy lại stbook-crawler rồi chạy lại lệnh OCR.
- Stbook-crawler vẫn đang tải thì vẫn OCR được: lần chạy sau sẽ làm tiếp các cuốn mới tải xong.
- Chống chạy trùng giống Phần A (khoá trong `state/stbook_ocr/`), log trong `logs/stbook_ocr_<ngày_giờ>.log`.
- Tốc độ: khi thử trên CPU là ~3,5 giây/trang. Trên GPU nhanh hơn nhiều. Bước tìm dòng chữ (PaddleOCR) mặc định chạy CPU;
  muốn nó chạy GPU thì cài thêm `paddlepaddle-gpu` theo [hướng dẫn của Paddle](https://www.paddlepaddle.org.cn/install/quick).
- Lần chạy đầu tự tải trọng số mô hình (~600 MB) về `~/.paddlex/` và `/tmp/`.

## B3. Kết quả

```
<data-root>/interim/stbook_ocr/<danh-mục>/<product_id>.json
```
Mỗi file gồm: `book` (metadata gốc trong `books.json`), `pdf_path`, `pdf_size`, `ocr` (tên mô hình), `created_at`,
và `pages` (danh sách text từng trang, giữ nguyên xuống dòng như trên trang sách).

Để đưa vào pipeline, `vi_corpus.stbook.ocr_books.iter_records` đọc các file này và sinh **mỗi cuốn một bản ghi** theo schema chung
(`source_key = "stbook"`, `source_path` trỏ về PDF gốc). Lưu ý:
- Text là **kết quả OCR thô**: còn số trang, chú thích cuối trang, trang bìa/trang ban biên tập. Làm sạch ở bước normalize/quality sau.
- Có vài sách tiếng Anh (vd bản dịch Cương lĩnh), bước nhận diện ngôn ngữ sẽ lọc.
- Sách có bản quyền của NXB (chỉ được đọc miễn phí online), nên `rights_status = "unknown"` → sẽ bị quarantine cho tới khi xác nhận quyền.

## B4. OCR bằng mô hình thị giác - ngôn ngữ (engine chính từ O-20)

Sau đợt so sánh engine (Phần F), engine OCR chính cho stbook là **chuỗi VLM**: mỗi trang đi qua Qwen3-VL-8B (`qwen3vl_8b_mt4k`, phục vụ bằng vLLM); trang bị
**bộ kiểm từng trang** báo lỗi (cắt cụt, rỗng, lặp, ảnh nhúng, lời tiếng Anh, quá dài) chạy lại bằng `qwen3vl_8b_rp110` (phạt lặp mạnh); còn bị báo thì
dùng OCR cũ (PaddleOCR + VietOCR); engine cuối vẫn bị báo thì trang bị **loại** (text rỗng, không vào kho, văn bản bị loại giữ để kiểm tay). Cần
`uv sync --group ocr` (engine OCR cũ) và vLLM cài riêng (`uv tool install vllm`, xem Phần F "Môi trường trên server Run:ai").

```bash
# chạy thử 1 cuốn trên GPU 0 (tự dựng server vLLM, chạy xong tự tắt)
uv run --no-sync python scripts/stbook/ocr_vlm.py --data-root /duong/dan/data --gpu 0 --serve --vllm-bin $(which vllm) --limit-books 1
# chạy thật trên 4 GPU (mỗi GPU một server vLLM + một tiến trình, tự chia cuốn), trong tmux
DATA_ROOT=/duong/dan/data VLLM_BIN=$(which vllm) CONCURRENCY=32 ./scripts/stbook/run_ocr_vlm.sh
# tiến độ + thống kê trang trắng / bị loại / chạy lại
uv run --no-sync python scripts/stbook/ocr_vlm.py --data-root /duong/dan/data --status
```

| Tham số (`ocr_vlm.py`) | Mặc định | Ý nghĩa |
|---|---|---|
| `--tiers` | `qwen3vl_8b_mt4k,qwen3vl_8b_rp110,baseline` | Chuỗi engine (tên trong `configs/ocr_bakeoff/engines.json`). Các engine VLM phải cùng mô hình, dùng chung một server. |
| `--gpu`, `--port` | không đặt | GPU và cổng của server (`run_ocr_vlm.sh` đặt cổng `8100 + số GPU`). |
| `--serve`, `--vllm-bin` | tắt | Tự dựng / tắt server vLLM bằng lệnh `serve` của engine VLM đầu. |
| `--gpu-mem` | `0,85` | `--gpu-memory-utilization` của server; chừa chỗ cho engine OCR cũ chạy cùng GPU (hết bộ nhớ thì thêm `--fallback-device cpu`). |
| `--concurrency` | `32` | Số trang của một cuốn gửi đồng thời cho server. Chọn theo bộ thử bên dưới (O-22): từ 32 trở lên server đã bão hoà, 64 chỉ nhanh hơn ~3% nhưng độ trễ gấp đôi. |
| `--redo` | tắt | OCR lại mọi cuốn, kể cả cuốn đã xong bằng chuỗi VLM. |

- Kết quả ghi vào **cùng thư mục** `interim/stbook_ocr/<danh-mục>/<product_id>.json` nên `iter_records` đọc như cũ. Thêm `ocr.engine = "vlm_cascade"`,
  `page_info` (mỗi trang: `status` = `ok` / `blank` (trang trắng thật) / `flagged` (bị loại), engine được chọn, `finish_reason`, mã lý do, các lần thử,
  `rejected_text` nếu bị loại) và `stats`.
- **Cuốn đã OCR bằng bộ cũ được làm lại** bằng chuỗi VLM; file cũ được chép sang `interim/stbook_ocr_baseline/` trước khi ghi đè.
- Checkpoint theo cuốn, `kill -9` rồi chạy lại đúng lệnh cũ là đủ. Nhiều tiến trình nhận cuốn bằng khoá nên không làm trùng.
- Server VLM chết giữa chừng (20 lượt gọi liên tiếp không kết nối được): dừng cả lượt, **không** ghi cuốn đang làm; dựng lại server rồi chạy lại.

**Bộ thử concurrency và tỷ lệ trang bị báo** (~1.000 trang stbook thật, mỗi mức concurrency một GPU chạy song song, cùng bộ trang):
```bash
DATA_ROOT=/duong/dan/data VLLM_BIN=$(which vllm) ./scripts/stbook/run_ocr_vlm_bench.sh 2>&1 | tee ocr_vlm_bench.log
# LEVELS="16 32 64 128" (mức → GPU 0..3), PAGES=1000, BOOKS=50, GPU_MEM=0.85; chạy lại được (chỉ làm trang còn thiếu)
```
Kết quả trong `<data-root>/processed/ocr_vlm_bench/`: `pages/` + `pages.jsonl` (mẫu), `runs/c<N>/outputs.jsonl`, `retry/runs/rp110/` (trang bị báo chạy lại), `report/summary.json`; bảng in cuối log
gồm trang/giây ổn định, độ trễ p50 / p95, token sinh ra, tỷ lệ trang bị báo theo lý do, giờ chạy cả kho (366.089 trang, 4 GPU, giả định tuyến tính theo GPU) và số trang còn bị báo sau khi chạy lại bằng `rp110`
(phần rơi xuống OCR cũ). Chọn mức concurrency nhanh nhất mà không có trang lỗi, rồi đặt `CONCURRENCY` cho `run_ocr_vlm.sh`.

**Bộ kiểm kết quả OCR sau khi chạy xong** (O-25 / O-28, CPU, không cần GPU hay vLLM):
```bash
uv run --no-sync python scripts/stbook/check_ocr_vlm.py --data-root /duong/dan/data      # fasttext và pymupdf có sẵn trong nhóm mặc định (`uv sync`)
tar czf ocr_vlm_check.tar.gz -C /duong/dan/data/processed ocr_vlm_check                  # chỉ cần tải gói này về
```
Nhận diện ngôn ngữ bằng `lid.176` (tải một lần vào `VI_CORPUS_MODEL_DIR`, cần mạng lần đầu); không nạp được thì tự dùng heuristic và ghi `lang_model` trong `summary.json`
(`--lang-model heuristic` để chọn chủ động). Tỷ lệ âm tiết thật dùng `processed/ocr_bakeoff/syllables.json` (từ `build_syllables.py`); thiếu thì bỏ phần này.
Kết quả trong `processed/ocr_vlm_check/`: `summary.json` (số đo theo engine, loại chữ viết, ngôn ngữ, sách ngoại ngữ, trang lạ trong sách tiếng Việt, phân bố tỷ lệ âm tiết thật của baseline),
`books.csv`, `suspect_pages.csv` (đủ mọi trang, không còn cắt 5.000 dòng), `foreign_books.csv`, `odd_pages_in_vi_books.csv`, `baseline_pages.csv`, `samples/` (ảnh + văn bản, gồm `odd_<engine>/` và `baseline_syllable_<từ>-<đến>/`), `logs/`.
Từ O-30 (4), `summary.json` có thêm `shape_metrics`: số trang theo engine và cuốn nhiều trang nhất cho hai chỉ số hình dạng chữ, `glued_text` (chữ không dấu dính liền: độ dài trung bình một cụm chữ cái > 9) và `long_word`
(có cụm chữ cái dài từ 18 chữ, vd "CONTRANSITIONALIZATION"); trang mẫu ở `samples/glued_text_<engine>/` và `samples/long_word_<engine>/`. Hai chỉ số này chỉ để chọn ngưỡng bằng mắt, **chưa** dùng lọc trang.

**Lọc trang OCR sau khi chạy xong** (O-30 mục 2 và 3, CPU, không chạy lại GPU; không chạy lúc đang OCR):
```bash
uv run --no-sync python scripts/stbook/filter_ocr_pages.py --data-root /duong/dan/data --dry-run   # xem trước, không sửa file
uv run --no-sync python scripts/stbook/filter_ocr_pages.py --data-root /duong/dan/data             # lọc thật, rồi chạy lại check_ocr_vlm.py để xem số mới
```
Hai loại trang chuyển sang `flagged` (văn bản giữ ở `page_info[i].rejected_text`, `pages[i] == ""`, thêm `page_info[i].post_filter` ghi lý do): (1) trang `baseline` có tỷ lệ âm tiết thật dưới `--min-real-rate`
(mặc định 0,85, nằm ở thung lũng của phân bố hai đỉnh đo ở O-29; trang dưới 30 từ giữ nguyên); (2) trang `rp110` bị fastText gắn ngôn ngữ khác tiếng Việt trong sách có từ 80% trang tiếng Việt.
Cần `processed/ocr_bakeoff/syllables.json` và fastText `lid.176` (không tự rơi về heuristic vì bộ lọc xoá dữ liệu). Chạy lại được và đổi ngưỡng được: mỗi lần chạy trả lại trang đã lọc trước rồi lọc lại,
cuốn nào kết quả không đổi thì không ghi lại file. Báo cáo ở `processed/ocr_page_filter/` (`summary.json`, `flagged_pages.csv`).

---

# Phần C — Chạy tất cả bằng `scripts/run_all.py`

Mỗi nguồn có một thư mục script riêng (`scripts/sea/`, `scripts/stbook/`, `scripts/giao_trinh/`, `scripts/vjol/`, `scripts/vista/`); `run_all.py` chạy lần lượt script của từng phần
(SEA tải → stbook OCR → giáo trình trích text → VJOL trích text → VISTA trích text), truyền `--data-root` cho từng script:

```bash
uv run python scripts/run_all.py --data-root /duong/dan/data                     # cả 5 phần
uv run python scripts/run_all.py --data-root /duong/dan/data --only sea,giao_trinh   # chọn phần
uv run python scripts/run_all.py --data-root /duong/dan/data --status            # xem tiến độ từng phần
```
- Phần xử lý (`stbook`, `giao_trinh`, `vjol`, `vista`) thiếu thư mục `raw/...` thì bị bỏ qua, có dòng log nói rõ. `sea` là bước tải nên luôn chạy.
- Một phần lỗi không làm dừng các phần sau; cuối cùng in tóm tắt và thoát với mã khác 0 nếu có phần lỗi.
- Tham số riêng của từng script (`--workers`, `--device cpu`, ...) không đi qua `run_all`; muốn dùng thì chạy trực tiếp script của phần đó.
- Giáo trình tải bằng `rclone` (xem `docs/sources/GIAO_TRINH.md`), không nằm trong `run_all`.
- `vjol` qua `run_all` xử lý **mọi** PDF với tham số mặc định (cần server VLM đã chạy sẵn nếu có trang scan); chạy mẫu hoặc nhiều GPU thì gọi thẳng script (Phần G).
- `stbook` qua `run_all` vẫn gọi bộ OCR cũ (`scripts/stbook/ocr.py`); engine chính là chuỗi VLM (Phần B4), chạy trực tiếp `scripts/stbook/ocr_vlm.py`. Pipeline chung (Phần D) không nằm trong `run_all`.

---

# Phần D — Pipeline xử lý end-to-end (thử trên N mẫu, có visualize, chạy nhiều GPU)

Lấy mẫu **N bản ghi** từ `raw/` (SEA, stbook, giáo trình, VJOL, VISTA; hai nguồn cuối xem thêm Phần G, H) rồi cho chạy qua toàn bộ pipeline, cuối cùng ra bộ sạch, knowledge unit, audit và **report.html** có bản đồ embedding.
Mục đích: kiểm tra pipeline và chất lượng dữ liệu trước khi chạy toàn bộ. Thiết kế từng stage: [`docs/design/PIPELINE.md`](design/PIPELINE.md).

| # | Stage (`--until`) | Làm gì | File kết quả trong thư mục run |
|---|---|---|---|
| 1 | `ingest` | Lấy mẫu từ `raw/` theo `--total` và `--mix` (stbook: nguyên cuốn đã OCR) | `01_ingest.parquet` |
| 2 | `prepare` | Chuẩn hóa Unicode, xoá dòng lặp, cắt đoạn theo token (~1.024, tối đa 2.048), đếm token bằng tokenizer Qwen3 | `02_prepare.parquet` |
| 3 | `language` | Nhận diện ngôn ngữ bằng fastText `lid.176` theo từng đoạn văn, ghi `lang_mix` — **song song CPU** | `03_language.parquet` |
| 4 | `quality` | Số đo, điểm 0–100, band A/B/C/D, reason code — **song song CPU** | `04_quality.parquet` |
| 5 | `dedup` | Trùng theo văn bản: chính xác + gần trùng (MinHash) + văn bản nằm trong văn bản lớn hơn, rồi trùng chính xác theo đoạn; cổng quyền chỉ gắn nhãn. Ghi kho dấu vân tay cho dedup vòng 2 | `05_dedup.parquet`, `<data-root>/state/dedup_index/<nguồn>/<run>.parquet` |
| 5b | `content` (K-34 / K-35, NS-53 / NS-55; **tầng 1 từ khoá đã code** `vi_corpus/pipeline/content.py`, cấu hình `configs/content/keywords.json`; tầng mô hình theo NS-91 chưa code, `docs/design/CONTENT_FILTER.md`) | Lọc nội dung người lớn / cờ bạc (thù ghét / công kích chưa): đổi `status` `kept` → `rejected:content`. Chen giữa `dedup` và `embed` / `finalize`, nên nguồn đã chạy full chỉ cần chạy stage này + `finalize` | file nhỏ `05b_content.parquet` (áp lên `05_dedup` khi đọc) |
| 6 | `embed` | Vector hóa văn bản — **song song nhiều GPU** | `06_embeddings.parquet` |
| 7 | `reduce` | Gom cụm HDBSCAN trên embedding gốc; PCA + UMAP xuống 2D chỉ để vẽ (cuML nếu có, không thì scikit-learn/umap-learn) | `07_reduced.parquet` |
| 8 | `finalize` | Áp verdict dedup toàn cục, bộ sạch, quét nhiễm benchmark, audit, bản đồ plotly, báo cáo; **knowledge unit + segment CPT chỉ sinh khi KHÔNG có `--no-knowledge`** (từ 2026-12-04 mặc định tắt trong `make pipeline-cpu`, không nguồn nào được dựng hay đẩy `cpt_segments`) | `clean.parquet`, `audit.json`, `report.html` (đã nhúng bản đồ); thêm `knowledge_units.parquet`, `cpt_segments.parquet` nếu không có `--no-knowledge` |

Mọi kết quả nằm ở `<data-root>/processed/pipeline_runs/<run-name>/` (mặc định `run_<total>_seed<seed>`). Mỗi stage có checkpoint kèm **vân tay** (tham số của stage + phiên bản code + dữ liệu đầu vào): chạy lại thì stage nào đã có file và vân tay khớp sẽ được bỏ qua; đổi tham số (tokenizer, ngưỡng, bộ nhúng...) hoặc dữ liệu `raw/` thì stage đó và các stage sau tự chạy lại (log ghi rõ). Muốn cố ý dùng lại kết quả cũ: thêm `--keep-stale`.

## D1. Chuẩn bị (làm một lần)

```bash
uv sync                                 # thư viện cơ bản
uv sync --group viz                     # bản đồ embedding: pandas, plotly, scikit-learn, umap-learn
uv sync --group curator                 # chạy song song: NeMo Curator + Ray + transformers + torch
# Server GPU: nên dùng bản CUDA của Curator (giống ViLA)
uv pip install "nemo-curator[text_cuda12]>=0.7"
# Muốn OCR sách còn chưa OCR:  uv sync --group ocr --group curator --group viz
```
Cần có sẵn `data/raw/sea_vi/...` (SEA đã tải, Phần A) và sách stbook đã OCR ở `data/interim/stbook_ocr/` (Phần B, hoặc `--ocr-books`). `--data-root` mặc định lấy từ biến môi trường `SEA_DATA_ROOT`, nếu không có thì `./data`.
Lần chạy đầu tải tokenizer Qwen3 (từ Hugging Face) và mô hình ngôn ngữ fastText `lid.176.bin` (~126 MB, vào `VI_CORPUS_MODEL_DIR`, mặc định `~/.cache/vi_corpus`); các lần sau dùng lại.
Không có GPU/mạng (thử trên máy nhỏ): dùng `--embedder tfidf --tokenizer words --lang-model heuristic` (CPU, không tải gì).

## D2. Chạy thử nhanh (khuyên làm trước)

```bash
uv run python scripts/run_pipeline.py --data-root /duong/dan/data --total 500 --run-name thu \
    --embedder tfidf                    # 500 mẫu, chạy tuần tự, không cần GPU
```
Xong thì mở `.../pipeline_runs/thu/report.html`.

## D3. Chạy toàn bộ

Tham số chọn số mẫu: **`--total`** (tổng số mẫu của mọi nguồn cộng lại; mặc định 10000), **`--mix`** (tỉ lệ giữa các nguồn, mặc định `sea_pile_v2=30,sea_lion_pile_v1=30,sea_instruct_2602=15,stbook=25`), `--seed` (đổi seed ra mẫu khác).

```bash
# 10.000 mẫu, tuần tự trong một tiến trình
uv run python scripts/run_pipeline.py --data-root /duong/dan/data --total 10000

# 2.000 mẫu, chỉ SEA-PILE-v2 và stbook, tỉ lệ 60/40
uv run python scripts/run_pipeline.py --data-root /duong/dan/data --total 2000 --mix sea_pile_v2=60,stbook=40

# 10.000 mẫu, song song trên 4 GPU A100 (Ray cục bộ, executor Xenna như ViLA)
uv run python scripts/run_pipeline.py --data-root /duong/dan/data --total 10000 --executor xenna --num-gpus 4
```
Với stbook, `--total` tính theo số **đoạn** (sách được cắt đoạn ~1.024 token), không phải số cuốn. Bài web dài hơn 2.048 token cũng bị cắt, nhưng `--total` của nguồn web vẫn tính theo số bài.
Chạy lâu thì chạy nền: `tmux new -s pipe` rồi chạy lệnh trong đó (Ctrl+B rồi D để thoát ra, `tmux attach -t pipe` để quay lại).

## D4. Chạy từng bước

Mỗi lệnh dừng sau stage chọn bằng `--until`; lệnh sau (cùng `--data-root`, `--total`, `--mix`, `--seed`) làm tiếp từ checkpoint:

```bash
R="--data-root /duong/dan/data --total 10000"
uv run python scripts/run_pipeline.py $R --until ingest       # 1. lấy mẫu
uv run python scripts/run_pipeline.py $R --until prepare      # 2. chuẩn hóa + cắt đoạn
uv run python scripts/run_pipeline.py $R --until language     # 3. ngôn ngữ
uv run python scripts/run_pipeline.py $R --until quality      # 4. chất lượng
uv run python scripts/run_pipeline.py $R --until dedup        # 5. loại trùng
uv run python scripts/run_pipeline.py $R --until content      # 5b. lọc nội dung (từ khoá cờ bạc / người lớn)
uv run python scripts/run_pipeline.py $R --until embed        # 6. embedding (GPU)
uv run python scripts/run_pipeline.py $R --until reduce       # 7. giảm chiều + gom cụm
uv run python scripts/run_pipeline.py $R                      # 8. finalize: bộ sạch + bản đồ + report
```
Đổi tham số thì không cần làm gì thêm (vân tay tự phát hiện). Sửa **code** của một stage mà chưa tăng hằng số phiên bản của nó, hoặc run cũ chưa có vân tay: thêm `--force-from quality` (xoá kết quả từ `quality` trở đi, giữ các stage trước).

Các tham số mới (đợt code 2026-10-08, chi tiết `docs/design/PIPELINE.md` mục 6):

| Tham số | Ý nghĩa |
|---|---|
| `--tokenizer hf:<repo>\|tiktoken:<enc>\|words` | Bộ đếm token (mặc định `hf:Qwen/Qwen3-0.6B`); `--compare-tokenizers a,b` ghi thêm tổng token theo tokenizer khác vào audit |
| `--lang-model fasttext:lid.176\|heuristic` | Bộ nhận diện ngôn ngữ (mặc định fastText) |
| `--embed-scope all\|kept` | Nhúng mọi bản ghi (để vẽ cả bản bị loại) hay chỉ bản giữ lại |
| `--cluster-space raw\|pca50\|umap10`, `--min-cluster-size N`, `--min-samples N` | Không gian và tham số HDBSCAN (mặc định embedding gốc, `max(2, min(20, n/10))`) |
| `--no-dedup-index` | Không ghi kho dấu vân tay dedup vòng 1 |
| `--global-verdict <verdict.parquet>` | Áp kết quả dedup vòng 2 trước khi dựng knowledge unit |
| `--keep-stale` | Dùng lại kết quả cũ dù vân tay lệch |

### Dedup vòng 2 (giữa các nguồn / các lần chạy)

Chạy từng nguồn xong (mỗi lần chạy ghi kho `state/dedup_index/`), gộp trùng toàn cục rồi áp lại:

```bash
uv run python scripts/dedup_global.py --data-root /duong/dan/data            # -> processed/dedup_global/verdict.parquet + verdict_stats.json
uv run python scripts/run_pipeline.py $R --global-verdict /duong/dan/data/processed/dedup_global/verdict.parquet
```
Thêm nguồn mới: chạy pipeline cho nguồn đó, rồi chạy lại `dedup_global.py` (chỉ đọc kho dấu vân tay, không đọc lại text).

Cờ của `dedup_global.py`: `--threshold` (mặc định = ngưỡng fuzzy của `RunConfig`, 0,8), `--priority stbook=0,sea_pile_v2=1` (đổi thứ tự giữ bản, mặc định R-15), `--rights-gate enforce` (văn bản quyền chưa rõ bị đánh `rights` → `rejected:rights` khi áp; mặc định `tag` chỉ gắn nhãn). Đổi ưu tiên hay rights gate chỉ cần chạy lại vòng 2 rồi áp lại `--global-verdict`. Mỗi văn bản lấy dòng kho ghi mới nhất; văn bản mà lần chạy gần nhất đã loại (bia mộ) không vào vòng 2 và có status `dropped` trong verdict. Chỉ nên áp `--global-verdict` cho lần chạy mới nhất của mỗi nguồn (lần chạy cũ hơn còn giữ văn bản `dropped` thì manifest đếm `superseded`).

### Lấy mẫu cho LLM chấm điểm

```bash
uv run python scripts/make_judge_sample.py --run-dir /duong/dan/data/processed/pipeline_runs/run_100000_seed42 \
    --n 50000 --out /duong/dan/data/processed/judge/sample_50k.parquet
```
Đọc `04_quality.parquet` (chạy tới `--until quality` là đủ), lấy ~10% hỏi-đáp SEA-Instruct, ~70% mẫu qua rule / ~30% bị rule loại, chia đều nguồn × khoảng độ dài. Script chấm bằng LLM chưa có (thang điểm chưa duyệt).

## D5. Chạy song song nhiều GPU

Dùng **NeMo Curator + Ray** như ViLA: mỗi stage nặng là một `ProcessingStage` khai báo tài nguyên, executor tạo nhiều actor và chia các phân vùng (mặc định 500 bản ghi) cho chúng.
Ở stage `embed` mỗi actor giữ một bản mô hình trên **một GPU riêng** (4 GPU = 4 actor chạy cùng lúc); `language`, `quality` chạy nhiều actor CPU. `dedup` và `reduce` cần nhìn toàn bộ corpus nên chạy trong tiến trình chính.

| Tham số | Ý nghĩa |
|---|---|
| `--executor xenna\|ray_actor_pool\|ray_data` | Bật chạy song song bằng executor này (không có = tuần tự). `xenna` là mặc định của ViLA |
| `--num-gpus N`, `--num-cpus N` | Số GPU / CPU Ray được dùng (mặc định tự phát hiện) |
| `--ray-address auto` | Nối vào cụm Ray có sẵn thay vì chạy Ray cục bộ |
| `--rows-per-task N` | Số bản ghi mỗi phân vùng (nhỏ = cân tải tốt hơn, nhiều overhead hơn) |
| `--gpus-per-worker 0.5` | Hai actor chia một GPU (mô hình nhỏ); mặc định 1.0 = một actor / GPU |
| `--embedder hf:<model>` | Mô hình nhúng HF, mặc định `hf:intfloat/multilingual-e5-base`; `--embed-prompt` đặt tiền tố (E5 cần `passage: `) |
| `--embed-batch-size N` | Số văn bản mỗi lần chạy mô hình (giảm nếu hết VRAM) |

OCR sách chưa OCR cũng chạy được nhiều GPU (mỗi GPU một cuốn): thêm `--ocr-books N --executor xenna --num-gpus 4` (cần `--group ocr`).
Kiểm tra GPU đang chạy bằng `nvidia-smi` ở terminal khác. Kết quả song song **giống hệt** chạy tuần tự (đã kiểm bằng test).

## D6. Xem kết quả

- `report.html`: số liệu từng stage, phân bố band/ngôn ngữ/điểm, lý do loại, mẫu văn bản, và mục **Bản đồ embedding** (chọn cách tô màu bằng các nút).
- Bản đồ embedding nằm **ngay trong `report.html`** (plotly.js và dữ liệu nhúng sẵn, ~vài MB, không cần mạng, không iframe): chỉ cần tải mỗi file `report.html` về rồi mở bằng trình duyệt. Bấm nút `<umap|pca>-<nguồn|trạng thái|band|ngôn ngữ|cụm>` để đổi cách vẽ / tô màu; rê chuột vào điểm để đọc đoạn đầu văn bản và reason code. Cách đọc: tô theo **nguồn** để xem các nguồn tách nhau thế nào; tô theo **trạng thái** để xem mẫu bị loại (chất lượng / trùng / quyền) nằm ở vùng nào, mẫu rác thường dồn thành cụm riêng.
- `audit.json`: tỉ lệ lineage, số trùng, số bị quarantine, tokenizer, token/từ, kết quả quét nhiễm benchmark (đặt file `*.txt` / `*.jsonl` vào `configs/benchmarks/`; hiện rỗng). `manifest.json`: cấu hình, vân tay, thời gian từng stage, tham số gom cụm, số candidate / instruction.
- `cpt_segments.parquet` (T-07): mỗi dòng là một đoạn văn bản liền mạch (không giới hạn độ dài) để làm dữ liệu CPT, kèm nguồn gốc, quyền, họ trùng, metadata (cột `title`, `meta_json`). Muốn có chuỗi huấn luyện độ dài cố định thì chạy bước đóng gói (CPU, đọc từng phần nên chạy được với hàng tỷ token):

  ```bash
  uv run python scripts/cpt_pack.py --segments <run_dir>/cpt_segments.parquet [<run_dir2>/cpt_segments.parquet ...] \
      --out <data-root>/processed/cpt_packed/train_8k.parquet --buckets 0-89      # 8.192 token mặc định (T-08)
  # thêm --use-metadata-prefix để có tiền tố tiêu đề / tạp chí / năm... ở cột prefix (mặc định TẮT, T-09)
  ```
  Đầu ra: mỗi dòng một mảnh, các mảnh cùng `seq_id` ghép theo `seq_pos` thành một chuỗi; `eos` = True thì thêm EOS sau mảnh (chỉ ở cuối thật của văn bản). Khi train phải che attention giữa các mảnh trong cùng chuỗi (reset `position_ids` / `cu_seqlens` ở đầu mỗi mảnh) và không tính loss trên `prefix`. Thống kê (số chuỗi, tỉ lệ lấp, mảnh quá dài) ở `<out>.stats.json`.

## D7. Xử lý sự cố

- `Không import được umap-learn` / `Chưa cài plotly`: chạy `uv sync --group viz`. Thiếu UMAP thì bản đồ vẫn có PCA.
- Hết VRAM ở `embed`: giảm `--embed-batch-size`; hoặc `--gpus-per-worker 1.0`.
- Ray báo nhiều cụm (`multiple Ray instances`): chạy `ray stop` rồi thử lại, hoặc nối cụm cố định bằng `--ray-address`.
- `ray_actor_pool`/`xenna` treo ở stage đầu: thử `--executor ray_actor_pool`, và kiểm tra `--num-gpus` không lớn hơn số GPU thật.
- Một run bị chặn "đã có tiến trình đang chạy": chỉ một lệnh được chạy cho mỗi `--run-name` cùng lúc.

---

# Phần E — Cài công cụ hệ thống để đọc .doc / .ppt / .djvu (giáo trình)

Giáo trình có một số file định dạng cũ mà thư viện Python không đọc được, cần hai phần mềm cài vào máy (không cài qua `uv`):

| Phần mềm | Dùng cho | Lệnh kiểm tra đã cài chưa |
|---|---|---|
| LibreOffice (chạy không giao diện) | đổi `.doc` / `.ppt` sang `.docx` / `.pptx` rồi đọc như file mới | `soffice --version` |
| djvulibre | lấy chữ từ `.djvu` (`djvutxt`), xuất ảnh trang để OCR (`ddjvu`) | `djvutxt --help` |

> Trạng thái: đã chốt cài (`docs/project/DECISION_LOG.md`, mục Q5); code đọc các định dạng này đã viết (D-05, `vi_corpus/common/parsers/`, chưa thử trên file thật của Drive). Thiếu
> công cụ thì file tương ứng được ghi `skipped` (`needs_libreoffice` / `needs_djvulibre`), lần chạy không bị hỏng; cài xong chạy lại với `--retry-skipped` để xử lý các file đó.

Đếm trước xem có bao nhiêu file mỗi định dạng (chạy ở thư mục gốc repo trên server):
```bash
find data/raw/giao_trinh -type f | sed 's/.*\.//' | tr 'A-Z' 'a-z' | sort | uniq -c | sort -rn
```

**Máy có quyền root (Ubuntu / Debian)**:
```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends libreoffice-writer libreoffice-impress djvulibre-bin
soffice --version && djvutxt --help | head -1     # kiểm tra
```

**Container không có root (vd Jupyter trên Run:ai)**: cài vào môi trường conda riêng rồi thêm vào `PATH`:
```bash
conda create -y -n tools -c conda-forge libreoffice djvulibre
export PATH="$(conda env list | awk '$1=="tools"{print $NF}')/bin:$PATH"   # thêm dòng này vào ~/.bashrc
soffice --version && djvutxt --help | head -1     # kiểm tra
```

Lưu ý:
- LibreOffice chạy không giao diện (`soffice --headless`) và cần thư mục HOME ghi được; nếu báo lỗi profile thì đặt `export HOME=/tmp/lohome` trước khi chạy.
- Hai tiến trình `soffice` dùng chung một profile sẽ khoá nhau; code sẽ dùng profile riêng cho mỗi tiến trình (`-env:UserInstallation=file:///tmp/lo_<pid>`).

---

# Phần F — So sánh engine OCR (F-11, chạy trên server GPU)

Engine OCR hiện tại (Paddle detect + VietOCR) không xuất được `² ³`, nháy cong, `– —` và trộn dòng ở trang hai cột. Trước
khi thay bằng mô hình thị giác - ngôn ngữ, chạy một đợt so sánh theo quy tắc chọn đã chốt trong `docs/project/DECISION_LOG.md`
(F-11, O-02). Ứng viên khai báo ở `configs/ocr_bakeoff/engines.json`: `baseline`, `dots_ocr`, `qwen3vl_8b`,
`qwen3vl_4b` (thêm engine = thêm một mục). `paddleocr_vl` đã bị loại sau lượt chạy đầu (CER tệ hơn baseline có ý nghĩa,
mất dấu thanh, perplexity 90; O-10, O-11): mục cấu hình và adapter còn trong code nhưng `run_bakeoff.sh` không chạy nó
nữa và không còn môi trường paddle-gpu riêng; cần thì chạy tay bằng `run_engine.py --engine paddleocr_vl`.

| Bước | Lệnh | Kết quả trong `<data-root>/processed/ocr_bakeoff/` |
|---|---|---|
| 1. Chọn trang (CPU) | `uv run python scripts/ocr_bakeoff/select_pages.py --data-root <root>` | `pages/`, `gt/`, `pages.jsonl`, `selection.json` (bộ A ~300 trang giáo trình có đáp án, bộ B ~40 trang stbook thật) |
| 2. Tập âm tiết (CPU) | `uv run python scripts/ocr_bakeoff/build_syllables.py --data-root <root>` | `syllables.json` (từ SEA-PILE v2) |
| 3. Chạy engine (GPU) | `uv run python scripts/ocr_bakeoff/run_engine.py --data-root <root> --engine <tên> --gpu <số> [--serve --vllm-bin <vllm>]` | `runs/<engine>/outputs.jsonl` (đầu ra thô từng trang), `run_info.json`, `server.log` |
| 4. Chấm điểm | `uv run python scripts/ocr_bakeoff/score.py --data-root <root> --ppl [--hour-budget N] [--hour-soft N]` | `report/summary.json`, `report/per_page.csv`, `report/hours.csv`, `report/report.html` |
| 5. Chẩn đoán đáp án bộ A (CPU) | `uv run python scripts/ocr_bakeoff/diagnose_gt.py --data-root <root>` | `report/gt_diag.json`, `report/gt_diag.csv` |

Chạy trọn các bước 1-4, mỗi engine một GPU (trong tmux; bước 5 chạy tay sau đó):
```bash
source /home/jovyan/dinh/env.sh       # mỗi lần mở server (xem "Môi trường trên server Run:ai" bên dưới)
VLLM_BIN=$(which vllm) HOUR_BUDGET=60 ./scripts/ocr_bakeoff/run_bakeoff.sh 2>&1 | tee bakeoff.log
# HOUR_BUDGET = trần số giờ đồng hồ OCR cả kho (mặc định 60, O-11); HOUR_SOFT = mức mềm (mặc định 30, N-02), vượt chỉ cảnh báo
# DATA_ROOT mặc định lấy SEA_DATA_ROOT (đặt trong env.sh); biến phải cùng dòng lệnh hoặc export
# script chạy `uv sync --group ocr` một lần rồi mọi lệnh dùng `uv run --no-sync` (chạy song song `uv run` và
# `uv run --group ocr` thì các tiến trình gỡ - cài torch của nhau); dừng nếu pages.jsonl không có trang bộ A;
# cuối bước chạy engine in engine nào lỗi kèm 15 dòng cuối log (mã thoát ở logs/status/<engine>)
```

Chuẩn bị môi trường:
- `baseline`: `uv sync --group ocr` (muốn phần detect chạy GPU thì cài thêm `paddlepaddle-gpu`).
- `dots_ocr`, `qwen3vl_*` (đợt chạy song song 4 engine: GPU 0 `baseline`, GPU 1 `qwen3vl_4b`, GPU 2 `dots_ocr`, GPU 3 `qwen3vl_8b`): cài vLLM (>= 0.11) bằng `uv tool install` (môi trường riêng do uv quản lý, không nằm trong `uv.lock` vì vLLM khoá cứng bản torch, dễ đụng torch của group `ocr` / `curator`) rồi trỏ `--vllm-bin`. `--serve` tự dựng server bằng lệnh `serve` trong cấu hình, chờ tải xong mô hình, chạy xong thì tắt. Không dùng `--serve` thì tự dựng server trước (cổng ở `base_url`).
- Thử nhanh một engine trước: `--limit 5`, rồi mở `runs/<engine>/outputs.jsonl` xem trường `text` và `error`.

Môi trường trên server Run:ai (kiểm 2026-10-11, DECISION_LOG O-06): `HOME=/home/runai-home` nằm trên ổ riêng của máy
vật lý và **bị xoá mỗi lần server tự tắt** (mất uv, công cụ `uv tool`, Python do uv tải, `~/.cache/huggingface`);
`/home/jovyan` là Lustre, còn nguyên (repo và `data/` ở `/home/jovyan/dinh/vi-corpus-etl`). Vì vậy mọi thứ cần giữ đặt
dưới `/home/jovyan/dinh/.tools` qua một file `env.sh`:

```bash
# làm một lần
P=/home/jovyan/dinh/.tools
mkdir -p $P/bin && cp ~/.local/bin/uv ~/.local/bin/uvx $P/bin/   # hoặc cài uv mới với UV_INSTALL_DIR=$P/bin
cat > /home/jovyan/dinh/env.sh <<'ENV'
P=/home/jovyan/dinh/.tools
export PATH=$P/bin:$PATH
export UV_INSTALL_DIR=$P/bin
export UV_TOOL_DIR=$P/uv-tools
export UV_TOOL_BIN_DIR=$P/bin
export UV_PYTHON_INSTALL_DIR=$P/uv-python
export UV_CACHE_DIR=$P/uv-cache
export HF_HOME=$P/hf-cache
export SEA_DATA_ROOT=/home/jovyan/dinh/vi-corpus-etl/data
ENV
source /home/jovyan/dinh/env.sh
uv tool install "vllm==0.31.0"   # bản đã cài trên server 2026-10-11 (O-06); đổi bản thì ghi lại vào DECISION_LOG
cd /home/jovyan/dinh/vi-corpus-etl && uv sync --group ocr   # .venv cũ có thể trỏ tới Python trong HOME đã mất

# mỗi lần mở server
source /home/jovyan/dinh/env.sh && cd /home/jovyan/dinh/vi-corpus-etl
```
Lustre còn ~335 GB (2026-10-11); vLLM ~10 GB, trọng số các mô hình so sánh ~35 GB. Lustre đọc nhiều file nhỏ chậm nên
vLLM khởi động lâu hơn vài chục giây.

Đọc kết quả:
- `summary.json` → `decision`: `winner` (engine chọn), `option_c` (có engine đủ chất lượng nhưng vượt trần số giờ chạy: chỉ chạy VLM cho trang bị nghi, nay chỉ là dự phòng, O-11), `no_candidate` (giữ baseline), `no_outputs` (engine không có trang nào). Số giờ cho cả kho có hai mức: `--hour-soft` (mặc định 30, mức mềm của chủ dự án: vượt chỉ cảnh báo, ô vàng, engine vẫn được chọn) và `--hour-budget` (trần, Claude đề xuất 60: vượt thì engine trượt cổng tốc độ). Chưa đặt `--hour-budget` thì kết luận chỉ là tạm.
- Cổng `bad_rate` tương đối so với baseline (O-11): ứng viên chỉ trượt nếu tỷ lệ trang hỏng cao hơn baseline quá `--bad-rate-excess-max` (mặc định 0,01 = 1 điểm %), vì baseline đã hỏng ~10% do cả đáp án. Recall ký tự đặc biệt tính theo lớp tương đương (nháy cong `“ ”` `‘ ’` và gạch dài `– —` đúng nếu engine ra `"` `'` `-`; `² ³ °` phải đúng chính xác; `…` đúng nếu engine ra `…` hoặc một dãy từ 3 dấu chấm trở lên, đếm theo dãy ở cả hai phía, O-14); `special_recall_strict` là bản đúng từng ký tự để đối chiếu với báo cáo cũ. `report.html` có thêm bảng trang hỏng theo lý do (`no_output` thiếu, `empty` rỗng, `too_short` / `too_long` độ dài, `loop` lặp), recall theo lớp, và 10 trang CER cao nhất mỗi engine (cũng ở `summary.json` → `worst_pages`).
- `diagnose_gt.py` (bước 5): kiểm đáp án bộ A xem CER cao do engine hay do đáp án. Đánh dấu trang ngang (phần lớn là slide 16:9, O-14), số trang lẫn giữa trang (vd "962" ở A0266), dòng đầu / cuối đáp án mà quá nửa số engine không đọc ra (tiêu đề, chân trang); in CER ba kiểu (nguyên đáp án, chỉ trang dọc, đã bỏ dòng nghi thừa trên cùng tập trang) và trang mà mọi engine đều CER cao. Chỉ là chẩn đoán dựa trên đồng thuận giữa các engine, không đổi cách chấm của `score.py`.
- Cổng sau O-16: `bad_rate` chỉ tính lỗi cứng của engine (`no_output`, `empty`, `loop`) so với baseline; `too_short_rate` (engine bỏ sót chữ) là cổng riêng, cũng so với baseline; `too_long_rate` chỉ báo (ô vàng khi cao hơn baseline), không loại, vì đáp án là lớp chữ của PDF nên thiếu chữ nằm trong hình mà VLM đọc được. Cổng thứ tự đọc hai cột (`order_gap_two_column`) chỉ cảnh báo vì bộ A chỉ có vài trang hai cột. `score.py` suy lại `text` từ `raw` bằng bộ chuyển đổi hiện hành (theo `run_info.json`), nên sửa `textnorm.py` có hiệu lực khi chấm lại mà không cần chạy lại engine.
- Thử giảm vòng lặp / cắt cụt của qwen3vl_8b (O-16): `DATA_ROOT=<root> VLLM_BIN=$(which vllm) ./scripts/ocr_bakeoff/run_qwen_variants.sh` chạy 3 biến thể song song trên GPU 1-3 rồi chấm lại cùng baseline. Lượt O-16 (`qwen3vl_8b_mt4k`, `_rp105`, `_rp110`: `max_tokens` 4096, thêm `repetition_penalty` 1,05 / 1,10) không giảm được cắt cụt vì nguyên nhân là VLM nhúng logo thành ảnh base64 (O-17); lượt O-17 (mặc định) thêm chuỗi dừng `<img` / `data:image` / `![` (`qwen3vl_8b_stop`, `_stop_rp105`, `_stop_rp110`). `textnorm.py` cũng bỏ dữ liệu base64 của ảnh nhúng.
- Bộ kiểm từng trang (O-18, `vi_corpus/ocr_bakeoff/guard.py`): nhận ra trang OCR bằng VLM hỏng hẳn mà không cần đáp án, qua các dấu hiệu `length` (cắt cụt hoặc chạm trần token), `empty`, `embedded_image` (base64), `english_meta` (lời suy nghĩ tiếng Anh), `loop` (đoạn ngắn lặp phủ phần lớn trang), `too_long`. Đo trên đầu ra thật: `uv run python scripts/ocr_bakeoff/eval_guard.py --data-root <root>` (CPU; ghi `report/guard_eval.json`, in số trang hỏng bắt được / bỏ sót và trang tốt bị báo nhầm, liệt kê từng trang). Bộ kiểm chỉ bắt lỗi hỏng hẳn, không bắt đọc sai lẻ tẻ hay đọc xen kẽ cột. `--cascade a,b,c` mô phỏng chuỗi engine a -> b -> c (mỗi trang lấy đầu ra của engine đầu tiên không bị báo) trên đầu ra có sẵn; `--show-missed N` ghi `report/guard_missed.html` với N trang mà mọi engine đều bị bỏ sót, để xem là lỗi đáp án / trang khó hay lỗi engine (O-19).
- Chuỗi engine (O-20, code ở O-21): `score.py --cascade qwen3vl_8b_mt4k,qwen3vl_8b_rp110,baseline` thêm engine ảo `cascade` vào bảng chấm: mỗi trang lấy đầu ra của engine đầu tiên không bị bộ kiểm báo (cùng quy tắc `cascade.pick_tier` với lúc chạy thật). Cổng cắt cụt `trunc_rate` và chỉ số `flagged_rate` (trang còn bị báo sau cả chuỗi; chỉ cảnh báo khi vượt 0,5%) tính SAU bước kiểm; số giờ cả kho = tổng giờ từng engine x tỷ lệ trang phải tới nó. Đây là cận gần đúng vì dùng lại đầu ra có sẵn của đợt so sánh. Cách chạy thật: Phần B, mục B4.
- Cách tính CER (O-14): lỗi mỗi trang bị chặn trần bằng số ký tự đáp án (CER trang tối đa 100%) nên vài trang vòng lặp không làm méo số gộp; `cer_raw` là CER thô, `pages_cer_raw_over_100` / `pages_loop` / `pages_truncated` đếm trang bất thường. Bộ A phần lớn là slide 16:9 nên **xếp hạng** (`cer_rank`, cổng `cer_vs_baseline`, `decide`, bootstrap) chỉ tính trên **trang dọc** (rộng ≤ 1,15 × cao); `cer_portrait` / `cer_landscape` và số trang dọc, trang hai cột dọc có trong `summary.json` và bảng "CER theo hướng trang" của `report.html`. `per_page.csv` có thêm cột `cer_capped` và `landscape` (cột `cer` vẫn là CER thô).
- `hours.csv` (cũng có trong `summary.json` → `hours` và bảng "Số giờ chạy" của `report.html`): mỗi engine một dòng, gồm số trang và số giờ đã chạy thật trong đợt so sánh, số giờ chờ server / nạp mô hình, trang/giây trên 1 GPU, số giờ để OCR cả kho khi 4 GPU cùng chạy (`corpus_hours`), số giờ GPU tương ứng (`corpus_gpu_hours` = × 4) và số giờ tách theo nguồn.
- `report.html`: bảng cổng loại (xanh qua, đỏ trượt, xám chưa kiểm), số đo bộ A theo tầng, bộ B (âm tiết lạ, perplexity, `?`), từng trang bộ B vài trang hai cột bộ A và 3 trang CER thô cao nhất mỗi engine (bỏ trùng; `summary.json` → `raw_cer_examples`) đặt cạnh nhau với ảnh gốc và đáp án.
- Chạy lại được ở mọi bước: `run_engine.py` chỉ làm trang còn thiếu / lỗi (`--redo` để làm lại), `score.py` chấm lại bao nhiêu lần cũng được. Chọn lại bộ trang (`select_pages.py --overwrite`) sẽ xoá kết quả engine cũ.

---

# Cấu trúc code

Xem chi tiết (cây thư mục, cấu trúc `data/`, luồng từng nguồn) trong [`docs/design/PROJECT_ARCHITECTURE.md`](design/PROJECT_ARCHITECTURE.md). Tóm tắt:

```
vi_corpus/
├── common/            # dùng chung: registry (sổ đăng ký nguồn), schema, state (checkpoint/khoá/log), ocr, pdf_text, parsers/ (docx, doc/ppt, djvu, html, epub)
├── sea/               # tải SEA (datasets, hub, checkpoint, downloader, cli) + reader về schema chung
├── stbook/            # crawler stbook.vn + ocr_books (OCR Paddle + VietOCR, đọc kết quả về schema chung) + ocr_vlm (OCR bằng chuỗi VLM)
├── giao_trinh/        # xử lý giáo trình: kiểm kê, trích text, bản ghi
├── pipeline/          # pipeline end-to-end: ingest…finalize, embed/reduce/viz, report, curator (chạy song song)
├── ocr_bakeoff/       # so sánh engine OCR (Phần F): chọn trang, engine, adapter văn bản, số đo, chấm điểm
└── vjol/, vista/      # xử lý bài báo PDF (vjol là bộ dùng chung, vista chỉ phần riêng); các gói nguồn khác xem PROJECT_ARCHITECTURE.md
scripts/
├── run_all.py         # chạy script của các phần theo thứ tự
├── run_pipeline.py    # pipeline end-to-end trên N mẫu (Phần D)
├── dedup_global.py    # dedup vòng 2 trên kho dấu vân tay
├── make_judge_sample.py  # mẫu phân tầng cho LLM chấm điểm
├── sea/               # 4 script tải, count_rows.py
├── stbook/            # crawl.py, ocr.py, ocr_vlm.py, run_ocr_vlm.sh, ocr_vlm_bench.py, run_ocr_vlm_bench.sh
├── giao_trinh/        # extract.py, survey.py
└── ocr_bakeoff/       # select_pages.py, build_syllables.py, run_engine.py, score.py, run_bakeoff.sh (Phần F)
tests/                 # test (không cần mạng): uv run pytest
pyproject.toml         # khai báo thư viện; uv.lock ghi phiên bản chính xác (commit cả hai)
```
Muốn thêm một bộ dữ liệu HF mới: thêm một `DatasetSpec` vào `vi_corpus/sea/datasets.py`, rồi tạo script mới theo mẫu của một script có sẵn.

---

# Phần G — Trích text VJOL (bài báo khoa học, J-01 ... J-06, J-10)

Dữ liệu: `<data-root>/raw/vjol/<năm>/<article_id>_<galley_id>.pdf` + `raw/vjol/metadata/vjol_merged.jsonl` (mỗi dòng một bài: tiêu đề, tạp chí, năm, ngôn ngữ, DOI, ...).
Chỉ **xử lý**, không crawl. Mỗi trang đọc tối đa 2 lần (R-26): lần 1 PyMuPDF cho mọi trang (lớp chữ Unicode, đổi font TCVN3), lần 2 chỉ cho **trang scan** và **trang lỗi font** (J-10, xem dưới), bằng chuỗi
engine VLM của stbook (O-20: `qwen3vl_8b_mt4k` → `qwen3vl_8b_rp110` → Paddle + VietOCR → bỏ trang). Các trang scan của một PDF được gửi song song (`--concurrency`, mặc định 32).

```bash
# thử nhanh không GPU: 20 bài chia đều theo năm, trang scan để needs_ocr
uv run python scripts/vjol/extract.py --data-root /duong/dan/data --sample-docs 20 --no-ocr
# một GPU, tự dựng server vLLM lúc gặp trang scan đầu tiên và tắt khi xong
uv run --no-sync python scripts/vjol/extract.py --data-root /duong/dan/data --sample-docs 3000 --seed 0 --gpu 0 --serve --vllm-bin $(which vllm)
# 4 GPU (mỗi GPU một server + một tiến trình, PDF chia nhau bằng khoá); xong tự xuất Parquet và in thống kê
DATA_ROOT=/duong/dan/data VLLM_BIN=$(which vllm) SAMPLE_DOCS=3000 ./scripts/vjol/run_extract_vlm.sh
uv run python scripts/vjol/extract.py --data-root /duong/dan/data --status        # tiến độ, trang theo method / engine / trạng thái, trang lỗi font, checkpoint cũ
# đo chữ hỏng do font trên checkpoint có sẵn (CPU, J-10): số trang / bài bị nghi, quét ngưỡng, phân bố theo năm, ví dụ
uv run python scripts/vjol/check_garbled.py --data-root /duong/dan/data      # -> processed/vjol_garbled_check/
# pipeline chung trên mẫu 10.000 đoạn VJOL
uv run python scripts/run_pipeline.py --data-root /duong/dan/data --mix vjol=10000 --total 10000 --run-name vjol_10k
```

- **Mẫu** (`--sample-docs N --seed S`): N bài chia đều theo thư mục năm (năm ít bài nhường chỗ cho năm khác). Mẫu nhỏ luôn nằm trong mẫu lớn (cùng seed), nên tăng N rồi chạy lại chỉ làm phần mới. Không có cờ này thì xử lý mọi PDF.
- **Kết quả**: `interim/vjol_text/<sha256>.json` (text từng trang, `method` = `text` / `tcvn3` / `ocr_vlm` / `empty` / `needs_ocr`; trang `ocr_vlm` có `tier` và `status` = `ok` / `blank` / `flagged`, trang `flagged` có text rỗng và `rejected_text`).
  Checkpoint theo PDF (sha256), bị ngắt thì chạy lại đúng lệnh cũ. `processed/vjol/vjol.parquet` để xem; pipeline đọc thẳng checkpoint.
- **Trang lỗi font (J-10)**: lớp chữ toàn chữ Latinh có dấu nhưng sai ("Baỷng, hieọu, ngửụứi"; không phải TCVN3, ~12% đoạn ở mẫu 3.000 bài đầu tiên). Dò theo từng trang, không phụ thuộc ngôn ngữ (`vi_corpus/common/garbled.py`), bốn tín hiệu, trang bị nghi nếu một tín hiệu vượt ngưỡng: **tone** (>= 10 từ và >= 5% từ mang từ hai dấu thanh trở lên; tiếng Việt đúng chỉ có tối đa một dấu thanh mỗi âm tiết; J-13), **case** (>= 5% từ >= 4 chữ cái có chữ hoa đứng sau chữ thường, "xuAáT", "7K{QJWLQYjJLảLSKiSNKRDKọFF", họ chữ lệch mã ASCII; J-16), **foreign** (>= 0,3% chữ cái là ñ ö ï ø å và có ít nhất 5 chữ cái như vậy, họ VNI; J-18), **unknown** (>= 30% từ Latinh không có trong `processed/ocr_bakeoff/syllables.json`, họ sai dấu kiểu Windows-1258; J-16). Ngưỡng case / foreign / unknown đã chỉnh theo số đo lần 3 (J-17, J-18). Thiếu `syllables.json` thì bỏ tín hiệu unknown (có cảnh báo; checkpoint ghi `extract_version` không có `+vocab`, lần chạy sau có file sẽ tự làm lại các bài đó; cờ `--syllables` / biến `SYLLABLES` đổi đường dẫn). Trang bị nghi đi OCR như trang scan, nhưng **vẽ lại cả trang** (200 dpi PNG) thay vì lấy ảnh nhúng; bài có >= 30% số trang có chữ bị nghi thì **cả bài** đi OCR. Mục trang ghi `reason` (`garbled_text_layer` | `garbled_doc`), `signals` (tín hiệu nào vượt ngưỡng) và `garbled_text` (chữ hỏng, giữ để kiểm tra, không dùng); OCR bị `flagged` thì trang rỗng, không quay lại dùng chữ hỏng; `--no-ocr` thì trang thành `needs_ocr`. Checkpoint ghi `extract_version`; checkpoint do bản cũ ghi (thiếu hoặc khác `EXTRACT_VERSION`) bị **làm lại** ở lần chạy sau. Lưới an toàn ở stage quality: mã cứng `garbled_font` (band D, ngưỡng đoạn văn 8%). Ngưỡng là điểm khởi đầu: chạy `check_garbled.py` trước khi tốn GPU để chỉnh (`GARBLED_RATIO`, `GARBLED_HARD_RATIO`, `GARBLED_MIN_WORDS`, `GARBLED_DOC_SHARE` trong `garbled.py`). Kết quả đo còn có `new_signals.txt` (trang chỉ một tín hiệu mới bắt, và trang sát dưới ngưỡng, để kiểm độ chính xác và độ sót bằng mắt) và `blind_spots.txt` (trang không bị nghi nhưng đáng xem); `summary.json` quét ngưỡng riêng cho từng tín hiệu (`sweep.by_signal`) và tone x ngưỡng cấp bài (`sweep.tone_x_doc_share`).
- **Làm sạch lúc sinh bản ghi** (`vi_corpus/vjol/clean.py`, không lưu vào interim): bỏ trang bìa (trang đầu < 40 từ, bài >= 3 trang), trang mục lục, phần Tài liệu tham khảo / References (từ tiêu đề đến Abstract / Phụ lục / Lời cảm ơn kế tiếp hoặc hết bài), rồi tiêu đề chạy và số trang như giáo trình. Ngưỡng là điểm khởi đầu.
- **Metadata**: `vjol_merged.jsonl` đọc theo luồng một lượt, chỉ giữ bài có trong mẫu, nối qua `article_id`; PDF không có dòng metadata vẫn thành bản ghi (thiếu trường). Có trong cột `meta` của pipeline: `journal_slug`, `journal_title`, `year`, `language`, `doi`, `title`, `keywords`, `article_id`, `galley_id`, và số trang lỗi font phải OCR lại, số trang / dòng bị bỏ.
- **Lỗi hệ thống** (`ServerDown`, `EngineUnavailable`) dừng cả lượt, không loại trang âm thầm (O-24); PDF đã xong vẫn nằm trong checkpoint. PDF hỏng chỉ tính một lỗi. Quyền `rights_status = unknown` (chỉ gắn nhãn, R-01).
- **Chưa làm ở bản đầu**: `cmap_healer` (V-10; chữ hỏng do font được xử lý bằng OCR, J-10), parser bố cục (GROBID / Marker / Docling), dedup VJOL với nguồn khác (chạy `scripts/dedup_global.py` sau), bộ lọc trang `baseline` theo tỷ lệ âm tiết (O-27 c, chưa có ngưỡng).

---

# Phần H — VISTA và chạy cả kho VJOL + VISTA

Dữ liệu VISTA: `<data-root>/raw/vista/<năm>/<publication_id>.pdf` (+ `unknown/<sha256>.pdf`) và `raw/vista/metadata/{vista_detail,vista_listing,pdf_download_log}.jsonl`; chép từ MinIO `datacrawl/raw/vista/` (VS-05). Dùng chung bộ xử lý bài báo PDF với VJOL (Phần G): cùng cờ, cùng cách trích 2 lượt, khác ở bố cục thư mục, nối metadata theo `publication_id` (một bản ghi / PDF, `meta.publication_ids`) và luật "PDF do phần mềm OCR đời cũ tạo thì OCR lại cả bài" (`OLD_OCR_PRODUCERS`). Kế hoạch và khảo sát: `docs/sources/VISTA.md`. Sơ đồ: `docs/diagrams/22_vjol_vista.svg`, `23_shard_run.svg`.

```bash
# trích text VISTA (cùng cờ với VJOL): thử không GPU, một GPU, 4 GPU
uv run python scripts/vista/extract.py --data-root /duong/dan/data --sample-docs 20 --no-ocr
DATA_ROOT=/duong/dan/data VLLM_BIN=$(which vllm) ./scripts/vista/run_extract_vlm.sh
uv run python scripts/vista/check_raw.py --data-root /duong/dan/data      # kiểm bản chép so với nhật ký tải
uv run python scripts/vista/producer_survey.py --data-root /duong/dan/data # producer PDF còn thiếu trong luật OCR cả bài

# cả đường đi của VISTA (kiểm, khảo sát, mẫu, cả kho, dedup, tổng hợp): từng bước chạy lại được (docs/project/SERVER_TASK.md S-26)
./scripts/vista/run_vista.sh check|survey|sample-extract|sample-pipeline|full-extract|full-pipeline|dedup|summary
```

**Đếm trang cần OCR (CPU)** của VJOL + VISTA: `make count-ocr ROOT=<data-root> [JOBS=16] [SOURCES="vjol vista"]` trích `--no-ocr` cho mọi PDF chưa có checkpoint rồi đếm; chỉ tin số khi "CHƯA quét", "bản trích cũ" và "lỗi" đều bằng 0; không chạy khi lượt GPU đang chạy (S-27).

**Pipeline chung trên cả kho, chỉ CPU, chia phần** (PP-01, PP-03; S-28):

```bash
make pipeline-cpu ROOT=<data-root> [JOBS=128] [SHARDS=128] [SOURCES="vjol vista"] [PIPE_ARGS="..."] [STEP=all|shards|dedup|content|finalize|summary]
make pipeline-progress ROOT=<data-root> [SHARDS=128]     # tiến độ + giờ dự kiến xong, chỉ đọc file
# tương đương từng phần: scripts/run_pipeline.py --mix vjol=... --take-all --shard I/N --until dedup; scripts/dedup_global.py; rồi --global-verdict
```
`--take-all` giữ mọi đoạn của nguồn sách (không lấy mẫu); `--shard I/N` (chỉ vjol, vista) chia PDF theo sha256 thành N lần chạy độc lập vừa RAM, kho dấu vân tay riêng từng phần, `dedup_global.py` gộp lại nên trùng giữa các phần và giữa VJOL với VISTA vẫn bị bắt. Bản này tắt perplexity, hyphen-lm và embed, bỏ qua trang `needs_ocr`: chỉ để đo giờ / RAM và xem sớm `report.html`; sau OCR GPU chạy lại từ ingest với `--perplexity-model` và `--hyphen-lm-model` bật. **Chưa chạy với dữ liệu thật** (PP-03).

**Các công cụ khác** (chạy ngoài pipeline):

| Việc | Lệnh | Ghi chú |
|---|---|---|
| Kiểm nhanh chất lượng nguồn ứng viên từ mẫu từ xa (NS-11) | `uv run --no-sync --with zstandard python scripts/source_probe/probe_hf.py --data-root <root> [--only a,b] [--n 300]` | không tải cả bộ; ghi `processed/source_probe/summary.json`; kết quả: `docs/sources/SOURCE_CANDIDATES.md` mục 6; thêm kind `jsonl_stream` / `txt_xz_stream` / `local_parquet` cho nhóm CC/C4 (kết quả: `docs/sources/html/CC_C4_KHAO_SAT.html`) |
| Tải án lệ (NS-03) | `uv run python scripts/anle/download.py --data-root <root>` | ghi `raw/anle/` |
| Thử OCR nội bộ VNPT trên 30 + 30 PDF (OI-01) | `uv run python scripts/ocr_internal/trial_vjol_vista.py --data-root <root> [--dry-run] [--limit-files N]`, rồi `scripts/ocr_internal/review_report.py` | cần khoá `ACCESS_TOKEN`, `TOKEN_ID`, `TOKEN_KEY` trong `.env`; chưa chạy thật |
| Vẽ lại sơ đồ pipeline | `uv run python scripts/draw_diagrams.py [--png]` | sửa nội dung trong file đó rồi chạy lại |

## Giấy phép dữ liệu
Các bộ SEA dùng giấy phép [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/), và người dùng cần tuân thủ [CommonCrawl ToU](https://commoncrawl.org/terms-of-use/).
Khi dùng dữ liệu, hãy trích dẫn AI Singapore theo hướng dẫn trên trang của từng dataset.
Sách stbook.vn thuộc bản quyền NXB Chính trị quốc gia Sự thật; chỉ dùng cho nghiên cứu cho tới khi xác nhận được quyền sử dụng.
