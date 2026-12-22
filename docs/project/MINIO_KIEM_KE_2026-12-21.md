# Kiểm kê và đẩy dữ liệu lên MinIO cho server GPU mới (2026-12-21)

Mục tiêu: mọi dữ liệu raw / interim / processed (kể cả state dedup cần để chạy tiếp) của mọi nguồn có trên bucket `datacrawl`, để server GPU mới kéo về. Chủ dự án cho phép đẩy cả worktree và dữ liệu của Tú (giao_trinh_*, `trial/`), cùng quy tắc dry-run, không ghi đè, kiểm kích thước. Không đẩy HF, không xoá gì ở local lẫn MinIO.

## 1. Quy ước prefix trên MinIO (đã có sẵn từ các đợt trước, thêm vài prefix mới)

| prefix | nội dung |
|---|---|
| `raw/<nguồn>/` | dữ liệu gốc (đã đủ cho mọi nguồn, xem mục 2) |
| `processed/<nguồn>/cpu/` | parquet thuần sau dedup (+content) đã giao |
| `interim/<nguồn>/<tên chạy>/` | trung gian: thư mục chạy pipeline (`<nguồn>_full_sNofM/`: `clean.parquet`, `05_dedup.parquet`, `audit.json`, `manifest.json`), checkpoint OCR / text (`giao_trinh_text`, `stbook_ocr`, ...) |
| `interim/hplt3_vi/converted/` | HPLT 3.0 sau `scripts/hplt3/convert.py` (jsonl.zst -> parquet), 12 file, 190 GB (**mới**) |
| `interim/giao_trinh_bo_sung/trial/<run>/` | 3 thư mục `trial/` của giáo trình bổ sung (**mới**; symlink bên trong trỏ vào `data/raw/...`, rclone bỏ qua, dữ liệu thật nằm ở `raw/giao_trinh_bo_sung_v1/`) |
| `interim/_aux/<tên>/` | thư mục phụ trong `data/processed/` (audit OCR, bakeoff, kiểm tra, mẫu...) (**mới**) |
| `state_backup/dedup_index/<nguồn>/` | chỉ mục dedup toàn cục của từng nguồn (**mới**) |
| `state_backup/<nguồn>/state/` | state chạy pipeline (**mới**) |
| `state_backup/processed/dedup_global*` | verdict dedup toàn cục (**mới**) |
| `state_backup/_overwritten_20261221/` | bản cũ của file bị thay thế (rclone `--backup-dir`) |

Quy ước ghi vào CLAUDE.md: "`interim/<tên>/` do chủ dự án duyệt 2026-12-21; `state_backup/` chứa state dedup".

## 2. Bảng kiểm kê

Cỡ MinIO đo bằng `rclone size` (byte -> GiB). "Local" = còn trong `/home/jovyan/dinh/vi-corpus-etl/data` (nhiều raw đã xoá local sau khi giao).

### 2.1 raw/

| nguồn | MinIO | local | kết luận |
|---|---|---|---|
| anle | 1.847 file, 0,75 GiB | không còn | đủ |
| bkai_news | 31 file, 26,7 GiB | không còn | đủ |
| cbba_toaan | 18 file, 4,39 GiB | 4,39 GiB | đủ (local chỉ thừa `.cache/huggingface`) |
| ccnews_vi | 480 file, 6,32 GiB | 6,32 GiB | khớp 480/480 |
| finepdfs_edu_vi / finepdfs_vi | 2,78 / 12,15 GiB | không còn | đủ |
| fineweb2_vi | 30 file, 121,2 GiB | không còn | đủ |
| finewiki_vi | 2,08 GiB | không còn | đủ |
| giao_trinh (Tú) | 1.692 file, 12,97 GiB | 52 file (3,5 GiB) | local là tập con, 52/52 khớp |
| giao_trinh_bo_sung_v1 (Tú) | 497 file, 8,39 GiB | 280 file | 280/280 khớp |
| giao_trinh_bo_sung_v2 (Tú) | 21 file, 1,33 GiB | 16 file | 16/16 khớp |
| hplt2_vi | 1.136 file, 251,2 GiB | không còn | đủ |
| hplt3_vi | 12 file, 218,4 GiB | không có (`old-volume/hplt3/raw` rỗng) | đủ |
| medical_vi | 5 file, 433 MiB | 433 MiB | khớp |
| phap_luat / phap_luat_legacy | 0,77 / 3,32 GiB | không còn | đủ |
| sea_vi (3 bộ) | 1.788 file, 225,0 GiB | không còn | đủ |
| stbook | 761 file, 96,8 GiB | không còn | đủ |
| tcvn_qcvn | 3 file, 196 MiB | 196 MiB | khớp |
| tmnam20_news | 101 file, 20,5 GiB | không còn | đủ |
| tulieuvankien | 14.183 file, 24,45 GiB | không còn | đủ |
| vbpl, vista, vjol | có prefix (không đo lại cỡ) | không còn | đủ theo đợt giao trước |

=> **raw đã đầy đủ cho mọi nguồn, không phải đẩy thêm.**

### 2.2 interim/ và processed/

| nguồn | local | trên MinIO trước đợt này | việc làm đợt này |
|---|---|---|---|
| hplt3_vi | `old-volume/hplt3`: interim 189,8 GB (12 parquet), processed/pipeline_runs 130,9 GB (590 phần, mới tới `05_dedup.parquet`), state 31,6 GB (590 state + `dedup_index`), logs 3 MB | không có gì (chỉ raw) | đẩy cả ba (mục 3, 5) |
| cbba_toaan | runs 4,7 GB (128 phần, tới `05_dedup.parquet`, chưa finalize), `state/dedup_index/cbba_toaan` 0,93 GB, state 128 phần | chỉ raw | đẩy runs, state, dedup_index |
| tcvn_qcvn | runs 0,21 GB (8 phần, tới dedup), dedup_index 11 MB, `scratch/tcvn_dl` 2,96 GB | chỉ raw | đẩy |
| medical_vi | runs 0,55 GB, dedup_index 76 MB | có processed/cpu | đẩy runs + dedup_index |
| bkai_news, tmnam20_news, fineweb2_vi, sea_* | runs chỉ còn `audit/manifest` (+clean.parquet với tmnam20) | có processed/cpu, interim một phần | đẩy bổ sung (copy bỏ qua file đã đủ) |
| hplt2_vi | runs 112,7 GB | `interim/hplt2_vi/hplt2_vi_full_s*of1000` (1000 phần) | chưa kiểm khớp từng file (xem mục 6) |
| ccnews_vi | `ccnews_run` 16 GB (runs 13,5 GB, state 2,5 GB), `ccnews_xdedup` 3 GB (verdict dedup với SEA) | processed/cpu + raw | đẩy runs, state, verdict |
| giao_trinh (Tú) | `interim/giao_trinh_text` 0,48 GB, `giao_trinh_ocr_cache` 0,23 GB, `processed/giao_trinh` 0,34 GB (3 parquet), các thư mục audit/OCR phụ | `interim/giao_trinh/{giao_trinh_text,giao_trinh_ocr_cache,giao_trinh_merged_20261215}`: lệch 348 + 351 file (local mới hơn: 74 file khác cỡ, phần còn lại thiếu); 3 parquet bảng trung gian thiếu | đẩy, bản cũ bị thay giữ ở `state_backup/_overwritten_20261221/` |
| giao_trinh_bo_sung (Tú) | `trial/` 1,5 GB (3 thư mục) | không có | đẩy vào `interim/giao_trinh_bo_sung/trial/` |
| các nguồn còn lại (anle, finepdfs_*, finewiki_vi, phap_luat*, stbook, tulieuvankien, vista, vjol) | pipeline_runs | `interim/<nguồn>/` đã có từ các đợt trước | không đụng |

## 3. Đã đẩy (xem log nền ở mục 5; số liệu so kích thước ở mục 4)

Tại thời điểm viết (03:19 UTC 2026-12-21), đã xong (rc=0, chưa chạy `minio_verify_gpu.sh`): `interim/giao_trinh/{giao_trinh_ocr_cache,giao_trinh_text,processed_tables}`, 3 thư mục `trial/`, runs của cbba_toaan + tcvn_qcvn, state của cbba_toaan + tcvn_qcvn, dedup_index nhỏ (đang chạy tới cbba_toaan). Runs của bkai/tmnam20/sea/fineweb2/medical báo rc=1 chỉ vì file `.html` bị MinIO từ chối. Còn chạy nền: HPLT 3.0 converted (luồng A, ~31/177 GiB), HPLT 3.0 runs + state (luồng B, tới phần ~244/590), luồng C (dedup_index nhỏ, verdicts, ccnews, misc, aux). Phải chạy `minio_verify_gpu.sh` sau khi cả 3 luồng in `ALLDONE`.

## 4. Kết quả đẩy và so kích thước

Kết quả `rclone check --one-way --size-only` (local -> MinIO), chạy tự động bởi `minio_supervisor.sh`; chi tiết `/home/jovyan/dinh/minio_verify_gpu.log`. Cột "lệch" > 0 thường do file `.html` (MinIO từ chối) hoặc file chưa lên, xem log.

| đích | khớp | lệch/thiếu |
|---|---|---|
| /home/jovyan/old-volume/hplt3/interim/hplt3_vi -> interim/hplt3_vi/converted | 12 | 0 |
| /home/jovyan/old-volume/hplt3/processed/pipeline_runs -> interim/hplt3_vi | 1183 | 0 |
| /home/jovyan/old-volume/hplt3/state -> state_backup/hplt3_vi/state | 1148 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/interim/giao_trinh_ocr_cache -> interim/giao_trinh/giao_trinh_ocr_cache | 351 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/interim/giao_trinh_text -> interim/giao_trinh/giao_trinh_text | 766 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/giao_trinh -> interim/giao_trinh/processed_tables | 3 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/cbba_toaan | 256 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/tcvn_qcvn | 16 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/medical_vi | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/bkai_news | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/tmnam20_news | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/fineweb2_vi | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/sea_pile_v2 | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/sea_lion_pile_v1 | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/pipeline_runs -> interim/sea_instruct_2602 | 0 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state -> state_backup/cbba_toaan/state | 128 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state -> state_backup/tcvn_qcvn/state | 8 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/anle -> state_backup/dedup_index/anle | 2 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/cbba_toaan -> state_backup/dedup_index/cbba_toaan | 128 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/finepdfs_edu_vi -> state_backup/dedup_index/finepdfs_edu_vi | 136 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/finepdfs_vi -> state_backup/dedup_index/finepdfs_vi | 131 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/finewiki_vi -> state_backup/dedup_index/finewiki_vi | 32 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/giao_trinh -> state_backup/dedup_index/giao_trinh | 6 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/medical_vi -> state_backup/dedup_index/medical_vi | 16 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/phap_luat -> state_backup/dedup_index/phap_luat | 68 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/phap_luat_legacy -> state_backup/dedup_index/phap_luat_legacy | 68 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/sea_instruct_2602 -> state_backup/dedup_index/sea_instruct_2602 | 131 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/stbook -> state_backup/dedup_index/stbook | 17 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/tcvn_qcvn -> state_backup/dedup_index/tcvn_qcvn | 8 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/tmnam20_news -> state_backup/dedup_index/tmnam20_news | 128 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/tulieuvankien -> state_backup/dedup_index/tulieuvankien | 4 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/vista -> state_backup/dedup_index/vista | 128 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/state/dedup_index/vjol -> state_backup/dedup_index/vjol | 139 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/dedup_global -> state_backup/processed/dedup_global | 2 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/dedup_global_scale_hplt2 -> state_backup/processed/dedup_global_scale_hplt2 | 2588 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/dedup_global_scale_medical -> state_backup/processed/dedup_global_scale_medical | 2604 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/processed/dedup_global_scale_news_seq -> state_backup/processed/dedup_global_scale_news_seq | 1588 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/ccnews_xdedup -> state_backup/ccnews_xdedup | 1581 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/ccnews_run/state -> state_backup/ccnews_vi/state | 131 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/trial/gtbs_full_cpu_20261209 -> interim/giao_trinh_bo_sung/trial/gtbs_full_cpu_20261209 | 1794 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/trial/gtbs_sample_20261209 -> interim/giao_trinh_bo_sung/trial/gtbs_sample_20261209 | 171 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/trial/gtbs_sample_q35_20261210 -> interim/giao_trinh_bo_sung/trial/gtbs_sample_q35_20261210 | 120 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/backup -> state_backup/_misc/backup | 2926 | 0 |
| /home/jovyan/dinh/vi-corpus-etl/data/removed -> state_backup/_misc/removed | 1415 | 0 |
| dedup_index bkai_news | 128 | 0 |
| dedup_index fineweb2_vi | 256 | 0 |
| dedup_index sea_pile_v2 | 130 | 0 |
| dedup_index sea_lion_pile_v1 | 130 | 0 |
| dedup_index hplt2_vi | 1000 | 0 |

## 5. Lệnh nền

- `/home/jovyan/dinh/minio_push_gpu.sh <bước...>`: các bước `hplt3_converted`, `hplt3_runs`, `hplt3_state`, `hplt3_misc`, `gtinterim`, `trial`, `gtproc`, `runsmeta`, `state_new`, `dedup_index_small`, `verdicts`, `ccnews`, `misc`, `aux`. `rclone copy --size-only` nên chạy lại bao nhiêu lần cũng được, chỉ gửi phần thiếu.
- Luồng A: `./minio_push_gpu.sh hplt3_converted` log `/home/jovyan/dinh/push_hplt3_a.log`
- Luồng B: `./minio_push_gpu.sh hplt3_misc hplt3_runs hplt3_state` log `/home/jovyan/dinh/push_hplt3_b.log`
- Luồng C: `./minio_push_gpu.sh gtinterim trial gtproc runsmeta state_new dedup_index_small verdicts misc ccnews aux` log `/home/jovyan/dinh/push_c.log`
- Luồng E: `./minio_push_gpu2.sh dedup_index_big` log `/home/jovyan/dinh/push_e_dedupbig.log`; `./minio_push_gpu2.sh hplt2_check` đã chạy xong.
- Nếu container khởi động lại: chạy lại đúng các lệnh trên (nền bằng `setsid nohup ... &`), sau đó `./minio_verify_gpu.sh > minio_verify_gpu.log`.
- Lưu ý rclone: lệnh `runsmeta` có `--include` rồi `--exclude "*.html"` nên file `.html` vẫn bị thử và MinIO từ chối (báo `sizes differ ... vs 0`, rc=1); không tạo object nào, parquet/json vẫn lên đủ. Đã kiểm trên `interim/tmnam20_news/...` và `interim/hplt3_vi/...`.
- File thử `interim/_aux/_test_audit/audit.json` (1 KB) là của tôi khi thử; không xoá được theo quy tắc, có thể bỏ qua.

## 6. Chưa đẩy, cần hỏi chủ dự án

1. (ĐÃ DUYỆT, đang đẩy) `state/dedup_index/` của 5 nguồn lớn: hplt2_vi 58,6 GB, sea_lion_pile_v1 55,7 GB, fineweb2_vi 35,8 GB, sea_pile_v2 32,1 GB, bkai_news 8,9 GB (~191 GB) vào `state_backup/dedup_index/<nguồn>/`, luồng E: `./minio_push_gpu2.sh dedup_index_big`, log `push_e_dedupbig.log`. Các nguồn nhỏ (dưới 1,2 GB) đã đẩy ở luồng C.
2. (ĐÃ DUYỆT: bỏ qua, không đẩy) **`data/scratch/*_review`** (mẫu đọc kiểm, dựng lại được): hplt3_vi_review 8,2 GB, hplt2_vi_review 3,2 GB, medical_review 1,0, tcvn_review 1,0, cbba_review 1,0, ccnews_review 1,0, fineweb2_review 0,4, finepdfs_rest_review, finewiki_review. Đã đẩy `tcvn_dl`, `cbba_anle_dedup`, `anle_ref`.
3. (XONG) `interim/hplt2_vi` vs `pipeline_runs/hplt2_vi_full_s*` local: so từng file, không có file nào lệch cỡ. 1000/1000 `manifest.json` khớp; 3000 file chỉ có ở local: `audit.json` (đã đẩy bổ sung 1000 file), `clean.parquet` (112 GB, KHÔNG đẩy vì đã có đúng nội dung giao ở `processed/hplt2_vi/cpu/train-*-of-01000.parquet`, 1000 file; MinIO interim giữ `05_dedup`/`05b_content`), `report.html` (MinIO từ chối .html). Danh sách: `/home/jovyan/dinh/hplt2_check_combined.txt`.
4. Worktree: `-hplt3`, `-medical`, `-tcvn`, `-tu` không có thư mục `data/` có dữ liệu (tu: `data/logs` rỗng); `-tu` có `vi-corpus-etl-tu.zip` 38 MB + 2 PNG (artefact code, không đẩy); `-tcvn` có `.venv`. File chưa commit chỉ là code (nhánh tu có ~15 file sửa, xem `git status` trong worktree); chưa commit thì server mới sẽ không có code đó.
5. `cbba_toaan`, `tcvn_qcvn` mới chạy tới dedup (`05_dedup.parquet`), **chưa có `clean.parquet` / chưa giao `processed/<nguồn>/cpu/`**; HPLT 3.0 mới 558/1500 phần xong dedup (590 thư mục chạy, một số dở). Server mới phải chạy tiếp: dedup toàn cục, finalize, content.
6. Dữ liệu ngoài dự án (chỉ báo, không đẩy): `old-volume/data` (download_model, pretrained, vnpt_verl), `old-volume/dat` (uv-cache, uv-python, vivrc), `old-volume/vlm` (AICity, megatron-swift...), `verl-training`, `villm-service`, `kaniko-test`, `venv`; `/tmp`, `/var/tmp` không có dữ liệu dự án.

## 7. Lệnh kéo về server mới

```bash
source <file env có khoá MinIO>   # remote `minio:`, endpoint https://storage-ailab.icenter.ai
F="--transfers 4 --checkers 8 --s3-chunk-size 16M --s3-list-chunk 200 --size-only"
rclone copy minio:datacrawl/raw/<nguồn>/ data/raw/<nguồn>/ $F
rclone copy minio:datacrawl/processed/<nguồn>/cpu/ data/processed/<nguồn>/cpu/ $F
# interim: thư mục chạy pipeline và checkpoint
rclone copy minio:datacrawl/interim/<nguồn>/ data/processed/pipeline_runs/ $F      # các thư mục *_full_sNofM
rclone copy minio:datacrawl/interim/giao_trinh/giao_trinh_text/ data/interim/giao_trinh_text/ $F
rclone copy minio:datacrawl/interim/giao_trinh/giao_trinh_ocr_cache/ data/interim/giao_trinh_ocr_cache/ $F
# state dedup
rclone copy minio:datacrawl/state_backup/dedup_index/<nguồn>/ data/state/dedup_index/<nguồn>/ $F
rclone copy minio:datacrawl/state_backup/processed/dedup_global_scale_hplt2/ data/processed/dedup_global_scale_hplt2/ $F
```

Khôi phục HPLT 3.0 (data root `R=/path/hplt3`):

```bash
rclone copy minio:datacrawl/interim/hplt3_vi/converted/ $R/interim/hplt3_vi/ $F
# 590 thư mục hplt3_vi_full_sNof1500: copy cả prefix interim/hplt3_vi nhưng loại converted/ và _logs/ _scripts/
rclone copy minio:datacrawl/interim/hplt3_vi/ $R/processed/pipeline_runs/ $F --exclude "converted/**" --exclude "_logs/**" --exclude "_scripts/**"
rclone copy minio:datacrawl/state_backup/hplt3_vi/state/ $R/state/ $F      # có dedup_index/ và pipeline_hplt3_vi_full_s*
rclone copy minio:datacrawl/interim/hplt3_vi/_scripts/ $R/                # prep_raw.sh, run_shards.sh
```
rồi `STEP=shards` (tiếp các phần còn thiếu) -> dedup toàn cục -> `content` -> `finalize` bằng `run_shards.sh` / `make pipeline-cpu ROOT=$R SOURCES=hplt3_vi SHARDS=1500`.
