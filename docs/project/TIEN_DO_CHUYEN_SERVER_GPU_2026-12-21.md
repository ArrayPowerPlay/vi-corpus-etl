# Tiến độ 4 phiên cũ và việc còn dở, để chuyển sang server GPU (2026-12-21)

> Lập 2026-12-21 02:30 UTC bằng cách đọc 4 phiên Claude Code cũ (`Pipeline tmquan/cbba-toana`, `Pipeline TCVN/QCVN`, `Pipeline standford-oval`, `HPLT3.0`), rồi đối chiếu với đĩa thật. Mục "Đo trên đĩa" là số mình đếm lại hôm nay, không phải số trích từ phiên.
> Việc kiểm kê + đẩy MinIO nằm ở `docs/project/MINIO_KIEM_KE_2026-12-21.md` (subagent đang làm, xem mục 6).

## 0. Tóm tắt một dòng mỗi nguồn

| nguồn (phiên) | trạng thái | còn thiếu |
|---|---|---|
| `ccnews_vi` (Pipeline standford-oval) | **XONG và đã giao MinIO** 2026-12-18: 2.254.122 đoạn / 1,67 tỷ token | commit code; dedup với SEA; xoá file local (cần chủ dự án bảo) |
| `cbba_toaan` (Pipeline tmquan/cbba-toana) | 128/128 phần đã qua dedup vòng 1; **dedup toàn cục chết 2 lần ở bước ghép cặp, chưa có verdict** | dedup toàn cục, content (miễn), finalize, giao MinIO |
| `tcvn_qcvn` (Pipeline TCVN/QCVN) | 8/8 phần đã qua dedup vòng 1; **đang chờ verdict của cbba** (dùng chung chỉ mục) | dedup toàn cục, content (không miễn), finalize, giao MinIO; code chưa gộp vào `pipeline` |
| `hplt3_vi` (HPLT3.0) | **558/1.500 phần xong dedup vòng 1**; tiến trình chết | 942 phần còn lại, dedup toàn cục, content, finalize, giao MinIO |

Cả 4 tiến trình nền đều **đã chết** (không còn `run_pipeline` / `dedup_global_scale_seq` / `rclone` nào; chỉ còn tiến trình zombie). Container bị tạo lại làm mất tiến trình nền và `/var/tmp`. Máy hiện có 1 TB RAM, 256 lõi, nhưng load average ~70 do việc khác.

## 1. Cảnh báo chung trước khi chuyển server

1. **Code chưa commit hoặc chưa gộp, nằm rải ở 3 chỗ:**
   - nhánh `pipeline` (thư mục chính): `cbba_toaan` + `ccnews_vi` + sửa `vi_corpus/pipeline/config.py`, `CLAUDE.md`, `DECISION_LOG.md`, các test, `configs/ccnews/publisher_blocklist.json` **đều chưa commit**; thư mục `trial/` chưa theo dõi (git status đầu phiên này).
   - nhánh `tcvn_vi` (worktree `/home/jovyan/dinh/vi-corpus-etl-tcvn`): đã commit `65fbeed` nhưng **chưa gộp** vào `pipeline` (registry/config của `pipeline` không có chữ `tcvn`).
   - nhánh `hplt3_vi` (worktree `/home/jovyan/dinh/vi-corpus-etl-hplt3`): đã commit `1cef479`, **chưa gộp**.
   - Server mới chỉ lấy được những gì đã **push lên git remote**: cần commit, gộp và push trước, nếu không server kia không có code của 4 nguồn này. (Mình chưa commit gì; chờ anh bảo.)
2. **Đánh số NS trùng nhau**: `tcvn_vi` dùng NS-117 / NS-118 / NS-119, trong khi `pipeline` đã dùng NS-117 (cbba), NS-118..NS-120 (ccnews). Khi gộp `tcvn_vi` phải đánh lại số.
3. **`/var/tmp` và tiến trình nền không an toàn** (mất ít nhất 2 lần trong 1 ngày). Dữ liệu chạy phải để ở `/home/jovyan` hoặc `/home/jovyan/old-volume`, và dùng `setsid nohup`; mỗi lần quay lại phải kiểm tra tiến trình còn sống.
4. **Dedup toàn cục chung chỉ mục**: `cbba_toaan`, `tcvn_qcvn` và `hplt3_vi` đều cần `state/dedup_index/<nguồn đã giao>` của các nguồn trước. Muốn chạy bên server mới, phải kéo `state/` về cùng `raw/` và `processed/` (xem MinIO_KIEM_KE mục "state").
5. Không đẩy HF cho các nguồn này (NS-70, hết dung lượng private).

## 2. `ccnews_vi` (phiên "Pipeline standford-oval") — XONG

- Kết quả (theo phiên): 4.464.638 bài / 4.562.447 đoạn vào; giữ **2.254.122 đoạn / 1,67 tỷ token Qwen3**; loại 2.191.189 đoạn do trùng (48%, phần lớn trùng `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi`), 114.863 do quality, 2.273 do content.
- Đã đẩy MinIO: `processed/ccnews_vi/cpu/` 64 file `train-xxxxx-of-00064.parquet` (2,25 GiB, khớp từng file); `raw/ccnews_vi/` 479 file đã có sẵn, khớp kích thước.
- Dedup chéo **chỉ với 4 nguồn tin**; chưa với SEA (cần ~300 GB RAM cho 340 triệu văn bản). Bài ccnews trùng SEA còn lại.
- Rác nhẹ còn: ~20% bài còn 1–2 câu sapô / tiêu đề liên quan ở cuối; vài bài kenh14 còn "Video News ·" cụt.
- Tài liệu: `docs/sources/CCNEWS.md`; quyết định NS-118..NS-120 (NS-119 "chờ duyệt": ưu tiên 12, danh sách chặn 67 tên, dedup chéo 4 nguồn).
- **Việc còn lại**: (a) commit code + doc + `configs/ccnews/publisher_blocklist.json` (chờ anh bảo); (b) dedup với SEA khi có máy rảnh rồi finalize lại và đẩy bù (tuỳ anh); (c) xoá local `data/raw/ccnews_vi` (6,4 GB), `data/ccnews_run`, `data/ccnews_xdedup`, `/var/tmp/ccnews_export` khi anh cho phép.

## 3. `cbba_toaan` (phiên "Pipeline tmquan/cbba-toana") — dở ở dedup toàn cục

- Nguồn: HF `tmquan/cbba-toaan-gov-vn`, 1.542.247 bản án, cấu hình `documents`; raw ở `data/raw/cbba_toaan/` (16 parquet, 4,4 GB). Ước ~4,7 tỷ token. `SOURCE_PRIORITY` 14, miễn content (`CODE_EXEMPT`). 89% `anle` là tập con, bản `anle` thắng khi trùng. Làm sạch v9 sau 12 vòng mẫu. Tài liệu: `docs/sources/CBBA_TOAAN.md` (**dòng trạng thái đầu file còn ghi "chưa chạy cả kho", đã lỗi thời**; NS-117 chủ dự án đã duyệt chạy).
- Đo trên đĩa: `data/processed/pipeline_runs/cbba_toaan_full_s{0..127}of128/` có đủ **128/128** `05_dedup.parquet`; chỉ mục dedup `data/state/dedup_index/cbba_toaan/` có 128 file.
- Dedup toàn cục chạy lúc 2026-12-18 16:05 (lệnh bên dưới), ghi log đến băng LSH 16/16 lúc 21:58 rồi **tiến trình chết ngay sau đó, không có thư mục kết quả** `data/processed/dedup_global_scale_cbba/` (lần chạy trước cũng chết đúng chỗ này). Mỗi lần mất ~6 giờ. Lần chạy này đã gồm 8 phần của `tcvn_qcvn`.
- Chưa rõ nguyên nhân chết (log không có lỗi; nghi tiến trình bị tắt cùng container / phiên ở bước ghép cặp + ghi verdict, hoặc hết RAM; hiện RAM trống 569 GB nên khả năng hết RAM thấp). Chưa kiểm `dmesg`/OOM.
- Khoá `data/state/dedup_global_seq/.run.lock` (tạo 16:05, rỗng) còn đó; tiến trình đã chết thì khoá `flock` tự nhả, nhưng nên kiểm `pgrep` trước khi chạy.
- **Lệnh chạy lại** (từ thư mục chính, nhánh `pipeline`):

  ```bash
  setsid nohup uv run --no-sync python scripts/dedup_global_scale_seq.py --data-root data \
    --out data/processed/dedup_global_scale_cbba --workers 16 --interleave --no-thp \
    > data/logs/cbba_dedup_global.log 2>&1 < /dev/null & disown
  ```
  Ước ~6 giờ LSH, rồi bước ghép cặp + ghi verdict. Theo dõi **sát bước sau băng 16**; nếu chết lần nữa thì đọc `dmesg`, dùng `strace`/`py-spy` hoặc thêm log ở đoạn ghép cặp trước khi chạy tiếp (đã chết 2 lần, đừng chạy mù lần thứ 3).
- Sau khi có verdict: `make pipeline-cpu ROOT=data SOURCES=cbba_toaan SHARDS=128 STEP=finalize` với verdict mới (cú pháp `--global-verdict`, xem `docs/design/PIPELINE.md`), đọc kiểm mẫu, `summary`, rồi giao MinIO `processed/cbba_toaan/cpu/` (raw đã nằm local; raw MinIO phải kiểm).
- Chưa xong: đọc mẫu sau cả kho, chờ chủ dự án duyệt các mục "Claude chọn, chờ duyệt" trong doc, lỗi tồn đọng đã ghi nhận (~0,68% đoạn còn chữ lai TCVN3 kiểu "Sè", "Tù do").

## 4. `tcvn_qcvn` (phiên "Pipeline TCVN/QCVN") — chờ verdict

- Nguồn: phần TCVN/QCVN của HF `tmquan/thuvienphapluat-vn-vbpl` (NS-88). Raw `data/raw/tcvn_qcvn/` 196 MB. Ước cả kho **~160–166 triệu token Qwen3 (chưa đo)**. Hồ sơ `PROFILES["tcvn_qcvn"]` (`min_words=30`, vi+en, `take_all`), `SOURCE_PRIORITY` 12, **content chạy, không miễn** (NS-119 của nhánh tcvn). Dedup mờ theo số hiệu (`dedup_ident`). Tài liệu: `docs/sources/TCVN_QCVN.md` (có trong worktree `-tcvn`, chưa có trong thư mục chính).
- Đo trên đĩa: `data/processed/pipeline_runs/tcvn_qcvn_full_s{0..7}of8/` có `05_dedup.parquet` + `manifest.json` đủ 8/8 (mỗi phần ~2.353 bản ghi, ~23.000 đoạn sau prepare). Chưa có `05b_content`, `clean.parquet`, `audit`.
- Đang làm dở: phiên này chạy vòng `/loop` chờ `dedup_global_scale_cbba`; vòng lặp đã bị tắt khi phiên kết thúc.
- **Việc còn lại** (làm sau khi cbba có verdict): dùng verdict đó (`VERDICT=<thư mục>`), chạy `compare_verdicts.py`, rồi `STEP=content`, `STEP=finalize`, `STEP=summary` cho `tcvn_qcvn` **từ worktree `/home/jovyan/dinh/vi-corpus-etl-tcvn`**; giao MinIO. Nếu cbba chết mà không có thư mục kết quả thì phiên TCVN dặn "báo chủ dự án trước khi chạy dedup riêng". Còn lỗi cố ý chưa sửa (mục lục chưa sạch ~3,5% văn bản, bảng số liệu rã thành ô, ~1,8% văn bản có thể mất phần sau khung web).
- Worktree `-tcvn` chỉ còn `.venv` chưa theo dõi.

## 5. `hplt3_vi` (phiên "HPLT3.0") — dở giữa chừng shards

- Nguồn: HPLT 3.0 `vie_Latn`, 12 file WDS (234.491.065.661 byte), raw đã ở MinIO `raw/hplt3_vi/`. Mã ở nhánh `hplt3_vi` (commit `1cef479`, chưa gộp), luật spam riêng `vi_corpus/hplt3/spam.py` (SPAM_VERSION 5; nhãn MT-only là "Claude chọn, chờ duyệt"), `SOURCE_PRIORITY` 12, chia **1.500 phần**.
- Lịch sử: chạy 12-15 trong `/var/tmp/hplt3` → **mất sạch ~2,5 ngày khi container tạo lại** (cả khi đã có 1500 phần và dedup toàn cục gần xong) → khôi phục raw từ MinIO, chạy lại với root bền `/home/jovyan/old-volume/hplt3` từ 12-18 04:00; tới 16:05 có 315 phần; chạy lại lúc 16:05 với 32 luồng; rồi chết cùng phiên.
- Đo trên đĩa (`/home/jovyan/old-volume/hplt3`, 329 GB: interim 177 GB, processed 122 GB, state 30 GB): `processed/pipeline_runs/` có 590 thư mục phần, trong đó **558 có `05_dedup.parquet`** (xong); 32 phần dở (thư mục có nhưng chưa dedup xong, bị cắt khi chết). `logs/prep.status` = XONG (interim parquet 145,4 triệu dòng). Không có tiến trình nào chạy.
- **Lệnh chạy tiếp** (stage fingerprint tự bỏ qua phần đã xong; đĩa `old-volume` còn trống ~864 GB; ước ~45 phần/giờ trên máy này, ~21 giờ cho 942 phần còn lại, ngoại suy):

  ```bash
  cd /home/jovyan/dinh/vi-corpus-etl-hplt3   # nhánh hplt3_vi, không sửa code khi đang chạy
  source /home/jovyan/dinh/env.sh; export HF_HUB_OFFLINE=1
  UV_PROJECT_ENVIRONMENT=/home/jovyan/dinh/vi-corpus-etl/.venv \
  DATA_ROOT=/home/jovyan/old-volume/hplt3 JOBS=32 SHARDS=1500 SOURCES=hplt3_vi \
  setsid nohup ./scripts/run_pipeline_cpu.sh shards > /home/jovyan/old-volume/hplt3/logs/run_shards_resume.log 2>&1 < /dev/null & disown
  ```
  (đây là lệnh dựng lại từ log phiên cũ; kiểm `/home/jovyan/old-volume/hplt3/run_shards.sh` — script gốc — trước khi chạy.)
- Sau khi đủ 1.500 phần: (1) **dedup toàn cục** `scripts/dedup_global_scale_seq.py --interleave --no-thp`, RAM ước 500–650 GB, symlink `state/dedup_index/<nguồn khác>` vào root, cần HPLT 2.0 chung chỉ mục; (2) content + finalize qua `scripts/hf/stream_deliver.py --data-root ... --sources hplt3_vi --shards 1500 --verdict <dir> --jobs 20 --minio --free-stages` (**không** `--hf`); (3) cập nhật `docs/sources/HPLT3.md` (chưa có trong thư mục chính; xem worktree `-hplt3`) bằng số thật; (4) báo cáo chủ dự án.
- Việc dễ quên: máy ở server kia phải có bản sao `old-volume/hplt3` (hoặc kéo lại từ MinIO `interim/hplt3_vi`, `processed/hplt3_vi/pipeline_runs`, `state_backup/...` do subagent đang đẩy, xem mục 6).

## 6. Dữ liệu lên MinIO (subagent đang chạy)

- Một subagent kiểm kê raw / interim / processed của mọi nguồn (thư mục chính, `/home/jovyan/old-volume/hplt3`, các worktree `-hplt3 -medical -tcvn`) và **đẩy phần thiếu** của dữ liệu thuộc chủ dự án.
- **Worktree và dữ liệu của Tú (`vi-corpus-etl-tu`, nhánh `giao_trinh_pipeline-tu`): chỉ kiểm kê, không đẩy**, chờ anh quyết. Nhánh đó có nhiều file sửa chưa commit (`CLAUDE.md`, `vi_corpus/common/{garbled,ocr,ocr_cascade,pdf_text}.py`, `vi_corpus/giao_trinh/*`, `scripts/giao_trinh/*`, `vi_corpus/pipeline/ingest.py`, ...).
- Bố cục MinIO: `raw/<nguồn>/`, `processed/<nguồn>/cpu/`; phần interim đẩy vào prefix mới `interim/<tên>/` (chưa có trong quy ước CLAUDE.md, subagent đặt cho nhất quán; **anh duyệt tên prefix này**).
- Kết quả cuối ở `docs/project/MINIO_KIEM_KE_2026-12-21.md`.

## 7. Thứ tự khuyến nghị trên server GPU

1. Commit + push 3 nhánh (`pipeline`, `tcvn_vi`, `hplt3_vi`), gộp, đánh lại NS.
2. Kéo `raw/`, `processed/`, `interim/`, `state/` cần dùng từ MinIO về (lệnh trong MINIO_KIEM_KE).
3. Chạy tiếp `hplt3_vi` shards (nặng nhất, ~21 giờ) song song với dedup toàn cục cbba (~6 giờ + ghép cặp).
4. Khi cbba có verdict: finalize `cbba_toaan` và `tcvn_qcvn`; giao MinIO.
5. HPLT 3.0 xong shards: dedup toàn cục → content → finalize → giao MinIO.
6. Ghi quyết định mới vào `DECISION_LOG.md`, cập nhật dòng trạng thái đã lỗi thời của `CBBA_TOAAN.md`.

Lưu ý: các nguồn này gần như toàn **CPU** (dedup, shards); GPU chỉ cần cho việc OCR còn dở của VJOL / VISTA / giáo trình / stbook / tulieuvankien, không thuộc 4 phiên này.
