# TASKS: các điều cần chốt để chạy và chốt pipeline v2

> Đi kèm `docs/training/SUGGESTION_v2.md` (viết 2026-11-05). Ba loại việc:
> - **K-xx — cần chủ dự án chốt** (quyết định; không có thì không làm tiếp được).
> - **E-xx — cần đo** (số đo hoặc thí nghiệm; có số thì mới chốt được chỗ đang là "điểm xuất phát").
> - **L-xx — việc code** sau khi đã chốt.
>
> Mỗi dòng có: lựa chọn, **đề xuất của Claude** (chỉ là gợi ý), việc bị chặn, trạng thái (☐ chưa chốt / ☑ đã chốt). Khi chốt, ghi vào `docs/project/DECISION_LOG.md` rồi đổi ☐ thành ☑ kèm mã quyết định.
>
> **GPU-giờ là ước tính trên giấy, sai ±50%.**
>
> **Trạng thái 2026-11-19: chưa mục K / E / L nào được chốt, đo hay code** (cột TT còn ☐ hết). Từ 2026-11-05 chỉ có thay đổi liên quan gián tiếp: quyết định nguồn dữ liệu mới (NS-xx), chạy pipeline CPU cho VJOL + VISTA (PP-xx). Danh sách nguồn thay đổi nên E-01 (token sạch theo nguồn) sẽ phải gồm cả các nguồn mới khi chúng có adapter.
>
> **Cập nhật 2026-12-08**: E-01 đã làm một phần: có token raw và sau xử lý theo nguồn (`docs/project/BAO_CAO_TOKEN_2026-12-08.html`, `PROGRESS.md` mục 1a); chưa có bảng theo band / tầng. Chạy cả kho SEA (H-07) và FinePDFs (FP-11..FP-14) đã xong (NS-70); các dấu ☐ ở những mục đó chưa được rà lại từng dòng.
>
> **Cập nhật 2026-12-17** (đối chiếu `DECISION_LOG.md` tới NS-109, `git log`, `data/processed/*_full_summary.json`): đã chạy cả kho và giao MinIO thêm `fineweb2_vi` (mục L), `finewiki_vi` (mục K), `stbook` bản CPU (mục M), `bkai_news`, `tmnam20_news`, `hplt2_vi` (mục N mới); H-07 và các mục FP xong; `anle` đã đẩy HF + MinIO (K-42). Stage `content` (tầng từ khoá) đã chạy thật cho các nguồn web / báo, tầng mô hình chưa. Các mục K / E / L đầu file vẫn chưa chốt (cột TT còn ☐), vì chủ dự án đặt dựng dữ liệu huấn luyện (knowledge unit, SFT, CPT) **để sau** (NS-78): giờ chỉ xử lý dữ liệu.

> **Xử lý stbook?** Đọc thẳng [mục M](#stbook) ở cuối file: đó là việc đang chờ làm, kèm cách làm.

![Phụ thuộc giữa K, E, L](../diagrams/26_tasks_phu_thuoc.svg)

## 0. Thứ tự đề xuất

1. **Ngay, không tốn GPU:** K-14, K-15 (ngân sách, model), K-08 (số W3), K-01, K-02 (benchmark, nhóm giữ lại), K-03, K-04 (quyền, KU SFT); chạy E-01…E-05.
2. **Trước W4:** K-05, K-06, K-07, K-12 → judge 50k → L-05.
3. **Trước W5:** K-17, K-18, K-13, K-27 → L-03, L-04, (L-08).
4. **Trước W6:** K-19, K-21, K-25 → E-06, E-07 → K-11, K-22…K-24, K-26 → E-08…E-11 → K-20.
5. **W7–W8:** E-14 (P5) → chạy gói S / M / L.

---

## A. Cần chốt để chạy được pipeline (K)

### A1. Phạm vi, ngân sách, model

| Mã | Cần chốt | Lựa chọn | Claude đề xuất | Chặn | TT |
|---|---|---|---|---|---|
| K-14 | **Ngân sách GPU thật** cho W6–W8. R-06 ghi "khoảng 30 giờ GPU", nhưng riêng chạy thử đã ~45 GPU-giờ, gói nhỏ nhất ~950 | (a) ~30 GPU-giờ: chỉ làm dữ liệu + P0–P2; (b) ~400: chạy thử + thí nghiệm, không chạy chính; (c) ~950: gói S; (d) ~1.100: gói M; (e) ~1.800: gói L; cộng ~520–830 nếu sinh SFT | (c) hoặc (d); nếu chưa chắc thì duyệt trước (b) rồi quyết tiếp sau E-11 | mục 12–13, mọi E từ E-06 | ☐ |
| K-15 | **Model thí nghiệm và model đích** (R-21 còn mở) | Qwen3-0.6B / 1.7B / 4B / 8B (bản Base + bản instruct cùng họ); họ khác | Proxy: Qwen3-0.6B + 1.7B Base; so nhánh (E-11) trên ≥1.7B, tốt nhất 4B; chạy chính 1.7B (gói S) hoặc 8B (gói M). Model ~27B không CPT full được trên 4× 40GB | E-06…E-11, L-07, L-09 | ☐ |
| K-08 | **Xác nhận số W3** (raw ≥30B / clean ≥15B đọc từ ảnh nhỏ, R-10 / N-12) | đúng / sai / thay bằng số khác | Lấy W7 ≥10B token sạch làm quy mô làm việc tới khi xác nhận; sửa CLAUDE.md theo kết quả | quy mô gói CPT, tỉ lệ lặp | ☐ |
| K-19 | Cho phép **chạy thử + thí nghiệm** trên server (E-06…E-11, ~245 GPU-giờ) | có / chỉ E-06, E-07 / không | Có, theo thứ tự rẻ trước; dừng lại báo số sau E-07 | mục 12 | ☐ |
| K-25 | **Framework huấn luyện** | HF Transformers / TRL + DeepSpeed hoặc FSDP2; LLaMA-Factory; Megatron-Bridge | CPT: TRL + adapter `cpt_pack`; SFT: LLaMA-Factory; Megatron chỉ khi 8B ≥10B token và MFU HF < ~30% | L-07, E-06 | ☐ |
| K-21 | 8B trên 40GB: **AdamW 8-bit hay offload optimizer sang CPU** | 8-bit (nhanh, có thể lệch chất lượng); offload (chậm, cần RAM lớn); bỏ 8B | Quyết sau E-06 (đo RAM máy, NVLink / PCIe) | gói M / L | ☐ |

### A2. Eval, nhóm giữ lại, chống nhiễm (làm đầu tiên)

| Mã | Cần chốt | Lựa chọn | Claude đề xuất | Chặn | TT |
|---|---|---|---|---|---|
| K-01 | **Danh sách benchmark + chính sách khi nhiễm** (Q9, R-16; `configs/benchmarks/` đang rỗng) | danh sách mục 7.1 SUGGESTION_v2, thêm / bớt; khi nhiễm: gắn cờ / xoá đoạn train / chỉ báo điểm phần sạch | Lấy danh sách mục 7.1; **xoá đoạn train trùng với bộ dùng làm cổng**, chỉ gắn cờ với bộ khác, luôn báo điểm phần sạch; VMLU test chỉ nộp vmlu.ai ở mốc cuối | L-01, L-10, L-11, mọi việc sinh dữ liệu | ☐ |
| K-02 | **Nhóm giữ lại** H1 / H2 / H3 | chỉ H1 (đang có); H1 + H2; cả ba | Cả ba. H2: ~3–5% (một số cuốn stbook, một số môn giáo trình, một số tạp chí + năm VJOL mới nhất); H3: ngưỡng cosine τ chọn sau khi xem phân bố | L-02, Eval A / B, sinh dữ liệu | ☐ |
| K-16 | **Ngưỡng cổng "không tụt"** (W6 ghi ≤1 điểm; bộ nhỏ dao động ±3–7) | ≤1 điểm theo điểm thô; ≤2 điểm; cận dưới CI 95% của mức tụt ≤ ngưỡng | Cổng đỏ khi **cận dưới CI 95%** của mức tụt vượt 1 điểm trên bộ gộp (IFEval + SEA-IFEval, GSM8K, HumanEval+ gộp MBPP+) | L-10, W6 | ☐ |

### A3. Chất lượng

| Mã | Cần chốt | Lựa chọn | Claude đề xuất | Chặn | TT |
|---|---|---|---|---|---|
| K-05 | **Điểm chất lượng dùng để bỏ hay để xếp tầng** | bỏ cứng dưới ngưỡng; xếp tầng (lặp / 1 lần / dự phòng / bỏ) | Xếp tầng cho web (giữ ~70% token); sách / giáo trình / VJOL chỉ bỏ ~5% thấp nhất; rule lỗi font / OCR vẫn là cổng cứng; thêm cờ nội dung người lớn / độc hại vào judge (I-05) | L-05, L-06, E-09 | ☐ |
| K-06 | **Rubric của judge** (thay bản nháp thang điểm Q6) | rubric cộng dồn 5 tiêu chí + cờ (mục 8 SUGGESTION_v2); giữ thang cũ | Rubric cộng dồn + cờ `vn_specific`, `factual_news`, `domain`, lỗi, người lớn / độc hại; prompt tiếng Việt, kiểm bằng prompt tiếng Anh trên 1.000 mẫu | judge 50k, L-05 | ☐ |
| K-07 | **Bật lại bước nhúng cho bản full** (đang `--embedder none`, J-59) | bật trong pipeline; chạy riêng chỉ để chấm (512 token đầu); không nhúng (chỉ fastText) | Chạy riêng để chấm + dùng lại cho chọn đa dạng SFT, H3, RAG: ~18–35 GPU-giờ cho 10B token | L-05 đầu MLP, K-02 H3, chọn SFT | ☐ |
| K-12 | **Model judge / model sinh / model kiểm** (chạy nội bộ, T-02) | judge Qwen3.5-27B (R-12); sinh Qwen3.6-35B-A3B hoặc Qwen3.6-27B / Qwen3-32B; kiểm khác họ (Gemma 3 27B…) | Giữ Qwen3.5-27B cho judge; model kiểm dữ liệu sinh **khác họ** với model sinh; chọn BF16 hay 4-bit theo E-12 | judge 50k, L-08 | ☐ |

### A4. CPT

| Mã | Cần chốt | Lựa chọn | Claude đề xuất | Chặn | TT |
|---|---|---|---|---|---|
| K-11 | **Bộ replay + giấy phép** (~25–30% token; ở 10B token Việt là ~3–4B token ngoài) và sách tiếng Anh của giáo trình nằm ở đâu | bộ replay chung tiếng Anh / toán / code cụ thể (cần kiểm giấy phép từng bộ); sách tiếng Anh giáo trình tính vào replay hay vào phần Việt | Replay có toán + code ≥ một nửa, chỉ bộ giấy phép rõ; sách tiếng Anh giáo trình tính vào phần replay (không đếm vào KPI token Việt) | L-06, E-10 | ☐ |
| K-22 | **Có cần giữ ngữ cảnh 32K** của Qwen3 không | không; có (thêm ~5% chuỗi 16–32K ở pha cuối + đo RULER / HELMET rút gọn) | Không, trừ khi sản phẩm cần đọc tài liệu dài; RAG chunk 1–2K đủ cho T-04 | L-06 | ☐ |
| K-23 | **Dùng `text_md` cho CPT** và **OCR lại stbook** để có `text_md` | dùng / không; OCR lại stbook (~64 GPU-giờ) / không | Dùng `text_md` khi có (bộ lọc vẫn chạy trên `text`); OCR lại stbook chỉ sau khi E-08 cho thấy markdown có lợi | L-13 | ☐ |
| K-24 | **Định dạng chỉ thị khi trộn vào CPT** | bỏ template (nối "câu hỏi / trả lời" thô); dùng chat template của base | Bỏ template trong CPT (trung lập model); chat template chỉ dùng ở SFT | L-06 | ☐ |
| K-26 | **Lượt lặp nguồn tốt: nguyên văn hay khác dạng** (bằng chứng trái nhau, mục 15) | nguyên văn; xáo câu / viết lại (tốn GPU sinh); trộn | Mặc định nguyên văn, chỉ lặp phần sạch nhất, trần 4; khác dạng là biến của E-10 | L-06 | ☐ |
| K-10 | **Mở rộng từ vựng** | không; có | Không (Qwen3 ~1,37 token / âm tiết; bằng chứng: model đa ngữ tốt lỗ khi mở rộng; chat vector cần cùng từ vựng) | — | ☐ |
| K-09 | **KPI token đếm bằng gì** | chỉ token Qwen3 (R-35); thêm số âm tiết và byte trong report | Giữ R-35, thêm âm tiết + byte để KPI không phụ thuộc tokenizer | L-12 | ☐ |

### A5. SFT

| Mã | Cần chốt | Lựa chọn | Claude đề xuất | Chặn | TT |
|---|---|---|---|---|---|
| K-03 | **Chính sách quyền** cho dữ liệu SFT và corpus | mức xanh / vàng / đỏ (mục 10.2); câu trả lời của model đóng (GPT / Gemini); giấy phép NC; `rights_status = unknown` của stbook / giáo trình / VJOL | Xanh: phát hành + thí nghiệm; vàng (có output model đóng): chỉ thí nghiệm; đỏ: không dùng. Stbook / giáo trình / VJOL `unknown`: cần chủ dự án quyết riêng cho bản phát hành W8 | L-04, L-08, phát hành W8 | ☐ |
| K-04 | **KU SFT = một hội thoại nguyên vẹn** (đổi định nghĩa R-09) | giữ cặp hỏi–đáp rời; hội thoại nguyên vẹn (`messages`, `mode`, `loss_turns`, `task`, `origin`, `rights_tier`…) | Hội thoại nguyên vẹn; bản cặp hỏi–đáp cho CPT dựng lúc xuất | L-04, K-27 | ☐ |
| K-27 | **Cách đếm "≥2M instruction" của W5** | đếm hội thoại; đếm lượt trợ lý; chỉ đếm mẫu xanh; có tính SEA-Instruct không | Đếm hội thoại đã qua dedup + quét nhiễm, tách số theo mức quyền và theo `origin` | W5 | ☐ |
| K-17 | **Chế độ suy nghĩ** khi SFT | không suy nghĩ; giữ cả hai (thêm ~30–45% mẫu có suy luận cho toán / code / lập luận) | Không suy nghĩ cho bản đầu; xem lại nếu model đích là Qwen3 bản lai và cần giữ chế độ suy nghĩ | L-09 | ☐ |
| K-18 | **Có sinh SFT tổng hợp từ corpus không**, quy mô bao nhiêu | không; chỉ `grounded_open`; cả `closed_book`; quy mô: thử 1.000 → 30–50K → đủ W5 (~520–830 GPU-giờ) | Có, chỉ `grounded_open` trước, trần 10–25% ngân sách CPT; `closed_book` chỉ sau khi có Eval B; quyết quy mô sau E-11 | L-08, W5 | ☐ |
| K-13 | **Ai đọc tay và ngưỡng cổng** (200 mẫu mỗi nguồn, ≥90% bám nguồn) | người trong nhóm (ai, bao nhiêu giờ); ngưỡng 85 / 90 / 95% | ≥90%, ~200 mẫu × số nguồn; cần tên người đọc và lịch | L-08 chạy hàng loạt | ☐ |
| K-20 | **Có thử nhánh bắt đầu từ instruct** (N5) | có / không | Có, chỉ trong E-11 (bằng chứng Latxa-Instruct, EstLLM) | E-11 | ☐ |

---

## B. Cần đo để chốt pipeline (E)

| Mã | Đo gì | Cách | Chi phí | Để chốt | TT |
|---|---|---|---|---|---|
| E-01 | **Token sạch thật theo nguồn** sau dedup vòng 2, theo band / tầng | chạy full rồi `dedup_global.py`; report thêm bảng nguồn × band | CPU | K-08, K-11, tỉ lệ trộn, lặp | ☐ |
| E-02 | **Thống kê SEA-Instruct-2602 phần Việt**: số dòng / token, `source`, loại tác vụ, số lượt, tỉ lệ dịch, độ nhạy cảm | script đọc theo lô (đọc cả ~20 cột nhãn) | CPU, vài phút | K-27, phần chỉ thị của pha 2, K-18 | ☐ |
| E-03 | **Fertility trên toàn văn** từng nguồn (âm tiết / token, byte / token) | tokenizer Qwen3 trên mẫu lớn mỗi nguồn | CPU | K-09, K-10 | ☐ |
| E-04 | **Phân bố độ dài `cpt_segments`** (p50, p90, % > 4K / 8K / 32K) từ run không lấy mẫu | report | CPU | K-22, E-08 | ☐ |
| E-05 | **Khiếm khuyết VJOL** (S-21 / S-22: `tone_shift`, `dropped_letters`, font group xấu) | lệnh trong `docs/project/SERVER_TASK.md` | CPU + ít GPU OCR lại | K-05 (band nào được lặp) | ☐ |
| E-06 | **P0–P2**: NVLink / PCIe, RAM; test adapter trên CPU; 50–100 bước mỗi cỡ ở 8K (tốc độ, bộ nhớ đỉnh, MFU) | script trên server | ~4 GPU-giờ | K-21, K-25, sửa bảng GPU-giờ | ☐ |
| E-07 | **P3–P4 quét LR**: 0,6B 3 LR × 200M token; 1,7B LR tốt ±1 nấc | CPT ngắn + eval cloze | ~40 | LR (mâu thuẫn mục 15) | ☐ |
| E-08 | **Đóng gói**: A nối-cắt 4K / B best-fit + che attention 4K / C ở 8K / D + tiền tố metadata | proxy 0,6B / 1,7B | ~10–15 | T-09 có bật tiền tố không, K-23 | ☐ |
| E-09 | **Bộ lọc chất lượng**: ngẫu nhiên / chỉ rule / top 30% / xếp tầng, 2 seed, khớp số lần lặp | proxy | ~12–25 | K-05 | ☐ |
| E-10 | **Tỉ lệ trộn**: replay {10, 30%} × lặp nguồn tốt {1, 2, 4} + trộn đều không chia pha (+ biến K-26) | proxy | ~15–20 | K-11, K-26, tỉ lệ 2 pha | ☐ |
| E-11 | **So công bằng 5 nhánh** N1–N5 cùng GPU-giờ kể cả giờ sinh (T-03) | ≥1,7B; đo kiến thức Việt + cổng không tụt | ~150 | K-18, K-20, hướng CPT / SFT / lai | ☐ |
| E-12 | **Model sinh**: tốc độ thật, BF16 so với AWQ 4-bit trên ~1.000 đoạn | vLLM | ~5–10 | K-12, ngân sách sinh | ☐ |
| E-13 | **Kiểm judge** trên FineWeb-C tiếng Việt (2.869 nhãn người; kiểm giấy phép) và **bộ kiểm căn cứ** trên ViHallu | chấm lại, Spearman / độ chính xác theo nguồn | ~5 | tin judge không (K-06), L-08 | ☐ |
| E-14 | **P5**: 1B token trên cỡ đã chọn, eval mỗi ~200M token | CPT thật ngắn | ~40–170 | có lên 5B / 10B (gói S / M / L) | ☐ |

Quy tắc chung cho E-07…E-11: thu nhỏ bằng lấy mẫu con mọi nguồn theo họ trùng **và giữ đúng số lần lặp**; chạy 2 seed nhánh đối chứng để đo nhiễu trước; chỉ mang **thứ hạng** lên model lớn; không quyết chỉ từ 0,6B.

---

## C. Việc code sau khi chốt (L)

| Mã | Việc | Cần chốt / đo trước | Ước lượng | TT |
|---|---|---|---|---|
| L-01 | Viết lại `contamination.py`: quét theo **từng câu** benchmark (gồm đáp án), 8-gram, > 50% token trùng, đoạn khớp dài nhất, NFC, vòng ngữ nghĩa khác ngôn ngữ, chạy trên mọi dữ liệu train; ghi `contamination_items.parquet` | K-01, K-07 (vòng ngữ nghĩa) | vừa | ☐ |
| L-02 | Cột `holdout_group` (H1 / H2 / H3) cạnh `split_bucket`; mọi mẫu sinh thừa hưởng | K-02 | nhỏ | ☐ |
| L-03 | Đọc đủ ~20 cột nhãn SEA-Instruct vào `meta` (kèm parse `conversations` bằng `ast.literal_eval`) | — | nhỏ | ☐ |
| L-04 | KU SFT dạng hội thoại (thay `sft_pairs`), có `rights_tier`, `origin`, `mode`, `loss_turns`; dedup theo câu hỏi đầu | K-03, K-04 | vừa | ☐ |
| L-05 | Stage `quality_model` (sau `dedup`, trước `finalize`): fastText + đầu MLP trên embedding, ensemble phân vị trong nguồn, ghi `quality_tier`, `judge_flags`; segment mang `quality_tier` | K-05, K-06, K-07, judge 50k | lớn | ☐ |
| L-06 | Stage `cpt_mix`: chọn theo bucket / holdout, số lần lặp theo nguồn × tầng (trần 4), pha 1 / 2, replay + chỉ thị, tách validation theo họ, manifest | K-11, K-22, K-24, K-26, E-01, E-10 | lớn | ☐ |
| L-07 | Adapter `cpt_pack` → HF / TRL: gom `seq_id`, `position_ids` về 0 mỗi mảnh, label −100 trên prefix, EOS theo cờ, cắt / đệm đúng 8.192; **test loss chuỗi ghép = tổng loss từng mảnh** | K-25 | vừa | ☐ |
| L-08 | Luồng sinh SFT có căn cứ: chọn đoạn nguồn, sinh có điều kiện, lọc 4 tầng, cổng đọc tay, `sft_synth.parquet` đủ lineage | K-12, K-13, K-18, E-12, E-13 | lớn | ☐ |
| L-09 | Render SFT theo chat template của base (bẫy `<think>` của Qwen3; tách lượt hoặc loss lượt cuối); đếm token sau render | K-15, K-17 | nhỏ | ☐ |
| L-10 | Harness eval: cấu hình cố định, cloze cho base / sinh văn bản cho instruct, so cặp McNemar / bootstrap, CI 95%, điểm phần sạch, điểm theo vị trí đáp án | K-01, K-16 | vừa | ☐ |
| L-11 | Tải benchmark vào `configs/benchmarks/` (cả bản gốc tiếng Anh nếu là bản dịch), kiểm giấy phép | K-01 | nhỏ | ☐ |
| L-12 | Report: token theo nguồn × tầng, phân bố độ dài segment, số âm tiết + byte | K-09 | nhỏ | ☐ |
| L-13 | Đưa `text_md` vào segment (`text_format = md`), bộ lọc vẫn trên `text` | K-23 | nhỏ | ☐ |

---

## D. Ghi chú

- Các mã K / E / L ở đây là mã việc, không trùng hệ mã quyết định trong `DECISION_LOG.md` (T-xx, R-xx…). Khi chốt một K, ghi quyết định với mã mới trong DECISION_LOG và ghi mã đó vào cột TT.
- Đã chốt trước, không cần chốt lại: T-01…T-10 (xem `docs/project/DECISION_LOG.md`, phiên 2026-11-03 và 2026-11-04).

---

## E. Crawl `vbpl.vn` về `data/raw/vbpl/` (V)

> Thêm 2026-11-20. Căn cứ: `docs/sources/html/VBPL_CRAWL_REPORT.html` (khảo sát + số đo), quyết định NS-23 / NS-24 trong `DECISION_LOG.md`. Chủ dự án chốt: **dùng JSON gateway, không tuân thủ `robots.txt` để tối ưu thời gian**, viết một script tải toàn bộ raw. Phiên sau chạy crawl. Mã V-xx là mã việc, không trùng mã quyết định.
>
> Cập nhật 2026-11-25 (NS-33): code V-01…V-11, V-20, V-21, V-23 đã làm; V-12, V-13, V-14, V-23, V-25 đã chạy thật xong 2026-11-25 (NS-34); còn V-15…V-19, V-24, V-26.
>
> Cập nhật 2026-11-25 (NS-31): thêm kế hoạch gộp với dataset HF ở mục E0 và việc V-20…V-26 ở E5. Sitemap hôm nay có **174.777** ID (khảo sát 11-20 đo 174.674; site thêm ~900 văn bản/tháng).
>
> Số liệu cần nhớ: 174.674 văn bản (sitemap 36 file, đo 11-20); ≈ 0,6 tỷ token (CI 95%: 0,49–0,73); toàn văn ≈ 6 giờ ở 8 req/s; ≈ 11,1 nghìn văn bản chỉ có PDF; ≈ 63% trang PDF là bản quét (mẫu 22 file, chỉ tin bậc độ lớn).

### E0. Kế hoạch gộp `phap_luat` (HF) với `vbpl` (site), chốt 2026-11-25 (NS-31)

**Mục tiêu:** một bản văn bản pháp luật đầy đủ nhất, lấy dataset `th1nhng0/vietnamese-legal-documents` làm nền, crawl toàn bộ site rồi đắp lên (ID thiếu, nội dung thiếu, nội dung lệch). Chủ dự án chấp nhận crawl 6–8 giờ, không vội.

**Số đo đã có (ngày 2026-11-25, dataset cập nhật 2026-07-23, snapshot 8977887f):**

| Nhóm | Số văn bản | Xử lý |
|---|---|---|
| Sitemap vbpl.vn | 174.777 ID (155.454 số, 7.444 UUID, 10.953 `vbpqta_`, 746 `hhtquyetdinh_`, 180 `vbpqdinhchinh_`) | crawl hết |
| Dataset `metadata` | 171.556 ID (`content` có 170.824 dòng) | nền |
| Trùng ID | 170.795 | site đắp lên nếu có chữ |
| Chỉ có trên site | 3.982 (3.981 UUID + 1 số `140985`), tất cả 200, có toàn văn, ~552 triệu ký tự HTML, 3.771 cái ban hành 2026 | lấy site |
| Chỉ có trong dataset | 761 (733 số, 19 UUID, 9 `hhtquyetdinh_`); gateway trả 400 (759) hoặc 500 (2); dataset có content cho 739, có chữ thật ≥ 200 ký tự cho 667 | giữ dataset |
| Trùng ID nhưng dataset không có chữ (< 200 ký tự sau khi bỏ thẻ) | 13.939 (732 không có dòng content, ~12.200 khung HTML rỗng) | gọi lại site; còn rỗng thì PDF + OCR (mẫu: ~7.900 có PDF) |
| Trùng ID, chữ lệch từ 5% trở lên | ước ~3.300 (khoảng 2.300–4.700), từ mẫu 1.500; ~86% là site nhiều chữ hơn; ~450 là site ít chữ hơn | site đắp lên; xem quy tắc "site ngắn hơn" |

**Quy tắc gộp theo ID (đầu ra: một bảng `phap_luat_merged`, mỗi dòng ghi `source_used` = `site` / `hf` / `pdf_ocr` / `none`, kèm sha256 của cả hai bản):**

1. Site trả 200 và có chữ thật (≥ 200 ký tự sau khi bỏ thẻ, `<style>`, `<script>`, `<head>`) → dùng site.
2. Site lỗi 400/500 hoặc đã gỡ → dùng dataset nếu dataset có chữ thật.
3. Cả hai không có chữ, `hasOriginalPdf = true` → tải PDF (V-05) rồi OCR (V-17).
4. **Đề xuất của Claude, chủ dự án chưa xác nhận ngưỡng:** nếu chữ site ngắn hơn chữ dataset hơn 20% thì giữ bản dài hơn, gắn cờ `review_shorter_site`, lấy ~30 văn bản xem tay trước khi chốt.
5. Raw hai nguồn giữ nguyên (`data/raw/phap_luat/`, `data/raw/vbpl/`); gộp ở bước xử lý, không sửa raw.

**Bài học từ khảo sát 11-25 (đưa vào code):**
- Gateway có lúc đứng vài phút rồi chạy lại (nghi giới hạn tốc độ): cần backoff + checkpoint, không coi đứng là lỗi (V-06).
- Gateway 500 ở ~0,5% ID trong mẫu (ổn định, dataset vẫn có các ID đó). 400 `invalid.document.entity.not...` = văn bản đã gỡ, ghi `gone`, không thử lại.
- `updatedDate`, `lastmod` không dùng được để phát hiện đổi; chỉ so nội dung.
- So nội dung bằng **chữ đã chuẩn hóa**, không bằng HTML thô: HTML thô lệch ở ~21% văn bản, nhưng chỉ ~1,9% lệch chữ đáng kể (còn lại chỉ khác thẻ, dấu cách, xuống dòng, `&nbsp;`).
- Tiêu đề của dataset đã bỏ xuống dòng; so `title` bằng chuỗi đã gộp khoảng trắng.
- Không gọi catalog POST (`Next-Action`) của vbpl.vn: bị `robots.txt` cấm và hệ thống chặn (NS-32).
- Script thăm dò tạm đã dùng nằm ở thư mục scratchpad của phiên (có thể mất); V-20 viết lại thành script lưu trong repo.

### E1. Code crawler (làm trước khi chạy)

| Mã | Việc | Ghi chú | TT |
|---|---|---|---|
| V-01 | `vi_corpus/vbpl/` (docstring tiếng Việt): `sitemap.py` (tải 36 file, parse ID bằng `rpartition("--")`, đủ 5 dạng ID: số, UUID, `vbpqta_*`, `hhtquyetdinh_*`, `vbpqdinhchinh_*`), `client.py` (UA tự khai, token bucket, backoff), `crawler.py`, `manifest.py` | Lấy lại parser từ `experiments/vbpl/common.py`. **Bài học đã gặp:** regex chỉ nhận ID số bỏ sót 11% corpus; parser dòng RSC theo độ dài byte (cho đường SSR). Cả hai thành test | ☑ code 2026-11-25 (NS-33): `sitemap.py`, `client.py`, `manifest.py`, `storage.py`, `crawler.py` |
| V-02 | `scripts/vbpl/crawl.py` + khoá `vbpl` trong `vi_corpus/common/registry.py`; cờ `--data-root`, `--workers` (≤ 6), `--rps` (8), `--limit-docs`, `--status`, `--with-pdf`, `--refresh-sitemap` | Theo mẫu `scripts/sea/*.py` và `scripts/stbook/crawl.py`; `run_all.py` bỏ qua khi chưa có thư mục raw hoặc gọi được với `--status` | ☑ code 2026-11-25 (NS-33): `scripts/vbpl/crawl.py`, khoá `vbpl` + `phap_luat` trong registry, `run_all.py` có phần `vbpl` |
| V-03 | Đường chính: `GET vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/<id>`, ghi **nguyên byte** JSON vào `raw/vbpl/doc/<2 ký tự md5(id)>/<id>.json.gz`, ghi nguyên tử | Không chuyển đổi (raw = bản gốc). Không gửi `Origin`/`Referer`/cookie | ☑ code 2026-11-25, chạy thật 385 văn bản (NS-33) |
| V-04 | Đường dự phòng SSR (`vbpl.vn/van-ban/chi-tiet/<slug>--<id>`) cho ID số/UUID lỗi 500 dai dẳng, và đối chiếu 1% văn bản | SSR 404 với 11.879 ID kiểu cũ nên không thay được gateway; đã đo trùng 100% (160/160) | ☑ code 2026-11-25: `--mode ssr-fallback` / `ssr-check`; đối chiếu thật 36/36 trùng khớp, `ssr-fallback` mới test bằng dữ liệu giả (chưa gặp ID lỗi 5xx để thử thật) |
| V-05 | Tải PDF qua `/qtdc/public/doc/minio/buckets/vbpl/<id>/<file>/download` **chỉ khi** `hasOriginalPdf = true` và toàn văn rỗng (khung HTML < 120 ký tự); lưu `raw/vbpl/pdf/<2 ký tự>/<id>/<tên file>.pdf`; HTTP 400 = "file thiếu" | Endpoint PDF chưa đo ngưỡng riêng: bắt đầu 2–4 luồng. Tải PDF là lượt chạy riêng sau lượt JSON | ☑ code 2026-11-25, tải thật 6 PDF (NS-33) |
| V-06 | Giới hạn tốc độ: token bucket 8 req/s, tối đa 6 luồng. 429: ngủ 2→4→8… tối đa 60 giây (có jitter) và giảm nửa tốc độ trong 5 phút. 500: thử lại 2/10/60 giây rồi ghi `persistent_error`. **403 vượt 2%/100 request liền nhau: dừng cả lượt và báo** | Ngưỡng 429 đo được nằm ở 15–27 req/s; 8 req/s là mức an toàn có dư | ☑ code 2026-11-25 + test; 429 / 403 chưa gặp khi chạy thật (≈ 7 req/s, 0 lần 429) |
| V-07 | Checkpoint theo văn bản: `raw/vbpl/manifest.jsonl` (id, nguồn api/ssr, mã HTTP, sha256, byte, thời điểm, trạng thái, `lang`, loại ID, `has_pdf`) + `state/vbpl/` + khoá `.run.lock` (như SEA) | Resume sau `kill -9`; bỏ qua văn bản đã xong khi file còn đúng sha256 | ☑ code 2026-11-25. Khác mô tả: resume kiểm kích thước file gzip đã ghi (cờ `gz_bytes`), không tính lại sha256 (rẻ hơn khi 175k file) |
| V-08 | Kiểm hợp đồng gateway ở đầu mỗi lượt (1 văn bản mẫu: có đủ trường `docType`, `issueDate`, `hasContent`, `hasOriginalPdf`…); sai thì dừng | API không công bố, có thể đổi tên trường/đường dẫn | ☑ code 2026-11-25 (`verify_contract`; thoát mã 2 khi sai) |
| V-09 | Test không cần mạng (`tests/test_vbpl_*.py`): parser sitemap 5 dạng ID, parser JSON, parser RSC, token bucket, backoff, resume | Theo quy ước repo: `uv run pytest` không cần mạng | ☑ `tests/test_vbpl_crawler.py` + `tests/test_vbpl_merge.py` |
| V-10 | Theo `CLAUDE.md`, **thử thật trên `--data-root` tạm** với `--limit-docs` nhỏ và `kill -9` giữa chừng trước khi chạy cả kho | Không chạy thẳng 174k văn bản | ☑ 2026-11-25: `--limit-docs`, `kill -9` giữa chừng (85 dòng manifest, 85 file, không file tạm), chạy tiếp đúng; test tìm ra lỗi dòng cuối dở dính dòng mới, đã sửa |

### E2. Chạy crawl (phiên sau)

| Mã | Việc | Ước lượng | TT |
|---|---|---|---|
| V-11 | Chụp sitemap vào `raw/vbpl/sitemap/<ngày>/{1..36}.xml.gz` (nguyên bản), dựng danh sách ID | vài phút | ☑ 2026-11-25: chụp 36 file vào `data/raw/vbpl/sitemap/2026-11-25/` (174.777 ID, khớp bảng E0) |
| V-12 | Lượt 1: JSON toàn bộ 174.777 văn bản (sitemap 2026-11-25; NS-31 chốt crawl toàn bộ) (chạy bằng `nohup`/`tmux`, theo dõi bằng `--status`) | ≈ 6 giờ ở 8 req/s; ≈ 1,9 GB gzip | ☑ 2026-11-25 03:04–11:16 UTC (≈ 8 giờ, ≈ 6 req/s; NS-34): ok 174.317, gone 2, persistent_error 458 (HTTP 500), 0 lần 429, 0 lần 403 |
| V-13 | Lượt 2: PDF của ≈ 11,1 nghìn văn bản chỉ có PDF | ≈ 1–2 giờ; dung lượng chưa đo chắc | ☑ 2026-11-25 11:16–11:51 UTC: 9.100 văn bản, ok 8.788, not_pdf 169, http_404 107, file_missing 36 |
| V-14 | Kiểm sau crawl: đếm thành công / `persistent_error` / thiếu so với sitemap; thử lại phần lỗi; đối chiếu SSR 1% | — | ☑ 2026-11-25: 458 persistent_error = 234 ID số + 224 ID `vbpqta_`/`hhtquyetdinh_`. `ssr-fallback` (234 ID số): cả 234 `no_initial_doc` (SSR trả 200 nhưng không có văn bản); 224 ID tiền tố không có đường SSR. `ssr-check` 1.793 ID: match 1.669, ssr_404 124, mismatch 0. Không dùng `--retry-errors` (NS-34); 458 ID lỗi 500 bỏ qua hẳn (NS-35) |

### E3. Sau crawl (chưa làm ngay)

| Mã | Việc | Phụ thuộc | TT |
|---|---|---|---|
| V-15 | Gộp `phap_luat` (HF `content`, 170.824 văn bản) với `vbpl` theo **ID** (NS-31): site có chữ thì lấy site; site lỗi/đã gỡ thì lấy dataset; site ngắn hơn dataset nhiều thì giữ bản dài và gắn cờ; cả hai rỗng thì OCR PDF. Ghi nguồn đã chọn vào lineage. Phần `legacy_content` (400.211 ID không có trên site hiện tại) là quyết định riêng, chưa chốt | V-12 | ☐ |
| V-16 | Adapter ingest `vbpl` (HTML → văn bản, lineage URL + sha256, `lang`) + `PROFILES["vbpl"]` trong pipeline | V-12, V-15 | 🟡 2026-11-25: phần ingest làm trong V-26 (dùng bảng gộp thay adapter đọc JSON riêng) |
| V-17 | OCR các PDF không có toàn văn bằng cascade VLM (≈ 63% trang là bản quét; ≈ 3–4 giờ GPU, ước lượng thô) | V-13; GPU | ☐ |
| V-18 | Đo những điều khảo sát chưa kiểm chứng: chặn theo vùng địa lý (server chạy từ IP nào), ngưỡng riêng endpoint PDF, SSR chạy bền | V-10 | ☐ |
| V-19 | Cập nhật định kỳ: tải lại sitemap, so tập ID, phát hiện đổi nội dung bằng sha256 (`lastmod`/`updatedDate` không đáng tin) | V-12 | ☐ |

### E5. Việc thêm cho kế hoạch gộp (NS-31)

| Mã | Việc | Phụ thuộc | TT |
|---|---|---|---|
| V-20 | `scripts/vbpl/compare_hf.py` (code ở `vi_corpus/vbpl/compare.py`): đọc sitemap + `metadata.parquet` + `content.parquet` (theo lô `iter_batches`, không nạp hết RAM), ra đúng các số ở bảng E0 và `processed/vbpl_compare/{summary.json, sitemap_only.txt, hf_only.txt, hf_thin.txt}`; test không cần mạng bằng dữ liệu giả nhỏ | V-01 | ☑ 2026-11-25: `scripts/vbpl/compare_hf.py`; kết quả thật ở `data/processed/vbpl_compare/` (số khớp bảng E0, riêng `hf_thin` = 13.965 thay vì 13.939 do cách đo chữ khác chút) |
| V-21 | Tải HF `th1nhng0/vietnamese-legal-documents` về `data/raw/phap_luat/` (cấu hình `metadata`, `content`, `relationships`; **chưa tải** `legacy_*` vì K-30 chưa chốt). Theo mẫu `scripts/sea/*.py`: ghim revision, kiểm kích thước + sha256, `--status`. Thêm khoá `phap_luat` vào `registry.py` | — | ☑ 2026-11-25: tải xong 3 file (0,8 GB, revision 8977887f, kiểm sha256) bằng `scripts/phap_luat/download.py` |
| V-22 | Lượt crawl theo thứ tự ưu tiên để có kết quả sớm: (1) 3.982 ID chỉ có trên site, (2) 13.939 ID dataset không có chữ, (3) phần còn lại (~157.000). Dùng cùng crawler V-12, chỉ khác danh sách ID đầu vào (`--ids-file`) | V-12, V-20 | ☑ dùng `--ids-file processed/vbpl_compare/crawl_order.txt` cho V-12 (NS-34) |
| V-23 | Bước gộp `scripts/vbpl/merge_phap_luat.py` theo quy tắc E0, ghi `processed/phap_luat/phap_luat_merged.parquet` (cột `id`, `source_used`, `text`/`content_html`, `site_sha256`, `hf_sha256`, `site_chars`, `hf_chars`, `flag`) kèm báo cáo số liệu; test với cặp (site, dataset) giả cho cả 5 quy tắc | V-12, V-21 | ☑ code 2026-11-25: `scripts/vbpl/merge_phap_luat.py`; thử trên 385 văn bản đã crawl (gộp 175.538 ID ≈ 1 phút, 16 tiến trình), đã chạy thật 2026-11-25 14:12 UTC (175.538 ID, ≈ 4,5 phút, 16 tiến trình) |
| V-24 | Kiểm tay ~30 văn bản `review_shorter_site` và ~30 văn bản lệch ≥ 20% (site nhiều chữ hơn): xem đúng bản nào, chốt ngưỡng quy tắc 4 | V-23 | ☑ 2026-11-25: chốt ngưỡng 20% (K-31, NS-36); mẫu `review_sample.txt` giữ làm tư liệu |
| V-25 | Sau khi gộp, đếm lại: số ID mỗi `source_used`, số văn bản còn rỗng (không PDF), so với bảng E0; cập nhật `docs/project/PROGRESS.md` và `docs/sources/SOURCES.md` (dòng `phap_luat`: 174.777 site + 761 chỉ dataset) | V-23 | ☑ 2026-11-25: site 160.553 (không cờ 158.816 + site_longer 1.737), pdf_ocr 9.457 (chờ OCR GPU), hf 1.146, none 4.382 (no_text 4.288 + chưa crawl 94); cờ khác: site_error 386, site_not_crawled 761, review_shorter_site 87, site_empty 5, site_gone 1. Tổng 175.538 = 174.777 + 761 |
| V-26 | Ingest: một adapter `phap_luat` dùng bảng đã gộp (thay cho hai adapter riêng); lineage ghi `source_used` + URL site hoặc revision HF; xử lý HTML → văn bản bằng trafilatura | V-23; V-16 | ☑ 2026-11-25: `vi_corpus/vbpl/records.py` (adapter `phap_luat` = bảng gộp, chỉ dòng site/hf có chữ; `phap_luat_legacy` = legacy nối metadata); chữ đổi bằng `html_to_paragraphs` (lxml, giữ đoạn; chưa dùng trafilatura vì chưa cài); hồ sơ `PROFILES["phap_luat"]` (min_words 30, không xoá dòng lặp liên văn bản), ưu tiên giữ bản khi trùng: phap_luat 3 < legacy 4; chạy thử `run_pipeline.py --mix phap_luat=300,phap_luat_legacy=300 --until dedup` ok; ngưỡng chưa tinh chỉnh |

### E4. Còn chờ chủ dự án

| Mã | Cần chốt | Đề xuất của Claude | TT |
|---|---|---|---|
| K-28 | **Có gửi thư thông báo Bộ Tư pháp không** (mẫu ở `docs/sources/PERMISSION_EMAILS.md`) | Nên gửi (không chặn việc crawl) để có kênh liên hệ nếu bị chặn IP; ghi NS-24 | ☑ 2026-11-25: không gửi (NS-36) |
| K-29 | **Giữ hay lọc bản dịch tiếng Anh `vbpqta_*`** (10.953 văn bản, 0% ký tự tiếng Việt) | Vẫn tải raw (raw là bản gốc); lọc ở giai đoạn `language` của pipeline | ☑ 2026-11-28: bỏ khỏi corpus, giữ trong raw (NS-39) |
| K-30 | **`legacy_content` của dataset HF** (518.235 văn bản chữ thuần; 400.211 ID không có trên site hiện tại, trong đó chỉ 1 ID có trên sitemap): lấy hay bỏ | Chưa kiểm. Đo trước: so `document_number` với `so_ky_hieu` đã gộp, đọc ~30 văn bản xem là văn bản cũ hết hiệu lực hay rác, so trùng chữ với bản mới (dedup vòng 2 sẽ xử lý phần trùng) | ☑ 2026-11-25: chốt LẤY HẾT, dedup lọc sau (NS-38; trước đó NS-36); đã tải `legacy/` (`raw/phap_luat_legacy/legacy/`) và chạy `scripts/phap_luat/check_legacy.py` (kết quả `processed/phap_luat_legacy_check/`). Số đo: ID legacy KHÔNG cùng hệ với ID hiện tại (118.390 ID trùng nhưng chỉ 3 cùng số hiệu) nên không ghép theo ID; ghép theo số hiệu + ngày: 128.553 đã có bản hiện tại (mẫu 1.000: 47% gần như trùng, 19% trùng một phần, 27% khác hẳn, 7% bản hiện tại rỗng), 88.881 trùng số hiệu khác ngày, 301.167 chỉ có ở legacy (≈ 3,9 tỉ ký tự, 221 văn bản < 200 ký tự); trùng nội bộ legacy chỉ 118 văn bản. Adapter ingest xong (V-26). Thử dedup mờ của pipeline (`check_legacy.py --dedup-probe`, 1.000 cặp cùng số hiệu + ngày): 452 nối cùng họ (Jaccard ≥ 0,8), 209 ở 0,5–0,8, 74 ở 0,2–0,5, 265 < 0,2 (phần lớn là hai văn bản khác nhau trùng số hiệu + ngày); 794 cặp bao hàm ≥ 0,9 một chiều nào đó, trong đó 343 cặp fuzzy KHÔNG nối, chỉ L1 (bao hàm theo đoạn) có thể bắt, chưa đo L1 trên cặp thật |
| K-31 | **Ngưỡng "site ngắn hơn dataset"** của quy tắc 4 (đề xuất: 20%, giữ bản dài hơn + gắn cờ) | Chốt sau V-24 khi đã xem tay ~30 văn bản | ☑ 2026-11-25: chốt 20% (NS-36) |


### E6. Xử lý `phap_luat` qua pipeline chung: vòng lặp mẫu → report → chỉnh ngưỡng (NS-39…NS-43, 2026-11-28)

> Kế hoạch đầy đủ: `docs/sources/PHAP_LUAT.md` (số đo, 10 vướng G1–G10, runbook). Chủ dự án giao Claude **tự chốt ngưỡng chất lượng** theo vòng lặp dưới đây; các phiên sau tiếp tục vòng lặp này.
> Đã chốt (NS-39…NS-43): bỏ bản dịch tiếng Anh `vbpqta_*`; giữ mọi văn bản kể cả hết hiệu lực; **hướng (b)**: ghi tình trạng hiệu lực thành **tiền tố trong văn bản huấn luyện** (không chỉ nằm trong metadata); hoãn OCR PDF; Claude tự chốt ngưỡng.

**Cập nhật 2026-11-28 (phiên sau): V-27, V-28, V-37, V-44, V-43, V-45 đều xong (NS-47), xem từng dòng.** **Trạng thái 2026-11-28 (cuối phiên trước):** code đã sửa nhưng chưa commit: `vi_corpus/vbpl/records.py` (V-29, V-30, V-34), `SourceProfile.rep_soft/digit_soft/symbol_soft` + `quality.py` + `runner.py` (V-32), `INGEST_VERSION` 9, `tests/test_vbpl_records.py`; 15 test `vbpl` xanh (chạy cả bộ `uv run pytest` chưa xem kết quả). **Đã chạy vòng 1 và 2** (`phap_luat_it1`, `phap_luat_it2`; vòng 2 chép từ it1 để dùng lại stage ingest → language), vòng 3 chạy từ đầu (`phap_luat_it3`) và đã đọc tay (ghi chú: `data/processed/phap_luat_calib/it3/notes.md`). **Cập nhật cuối 2026-11-28: V-33 xong (NS-45), vòng lặp ĐÃ DỪNG, ngưỡng chốt; việc tiếp theo (NS-46, phiên sau): V-27 / V-28 / V-37 (chạy cả kho bằng CPU, không GPU) → V-44 (`README_vbpl.md` + sơ đồ) → V-43 (đẩy lên Hugging Face `vi-corpus-etl/vi-scientific-corpus`) → V-45 (đẩy lên MinIO `datacrawl/vbpl`).** Ngưỡng hiện tại của `PROFILES["phap_luat"]` (min_alpha 0,35; rep_soft 0,5; rep_hard 0,9; rep_raw_hard 0,9; digit_soft 0,45) là bản **tạm** tốt nhất sau 3 vòng. Bộ test đầy đủ 780 xanh (trước khi thêm `rep_hard`); chạy lại cuối vòng lặp.

**Giao thức một vòng (lặp đến khi đạt tiêu chí dừng):**

1. **Chạy** (cùng seed 42 mọi vòng, để chênh lệch chỉ do ngưỡng): `HF_HUB_OFFLINE=1 uv run --no-sync python scripts/run_pipeline.py --data-root data --mix phap_luat=5000,phap_luat_legacy=5000 --total 10000 --embedder none --run-name phap_luat_it<N>`. Vân tay stage chỉ chạy lại stage bị ảnh hưởng khi đổi ngưỡng (chỉnh quality không chạy lại prepare / language). Dùng `--lang-model fasttext:lid.176` (mặc định) chứ không dùng `heuristic` như smoke cũ.
2. **Xem report**: `report.html` + `manifest.json` của lần chạy: số đoạn mỗi band, mã `reason_codes` theo nguồn (`phap_luat` / `phap_luat_legacy`), token giữ / loại, RSS đỉnh.
3. **Inspect mẫu** (Claude đọc, lưu ghi chú ở `data/processed/phap_luat_calib/it<N>/notes.md`): ≥ 40 đoạn mỗi nhóm: (a) band D, (b) band B có `repetitive` / `digit_heavy` / `symbol_heavy`, (c) band A ngẫu nhiên, (d) đoạn có bảng (kiểm bảng giữ đủ ô, không còn dòng bị xoá nhầm), (e) đoạn legacy có `low_alpha` / `odd_word_length` / `lost_letters`. Với mỗi đoạn ghi: đúng / sai quyết định, vì sao.
4. **Chỉnh** trong `vi_corpus/pipeline/config.py` (`PROFILES["phap_luat"]`): `rep_soft`, `digit_soft`, `symbol_soft`, `min_words`, `min_alpha`, `min_lang_score`; mã cứng chỉ đổi khi có bằng chứng ở bước 3. Không sửa hằng số toàn cục (nguồn khác phải không đổi).
5. **Ghi** một dòng vào bảng "Nhật ký vòng" bên dưới (đổi gì, vì sao, số trước / sau), rồi quay lại bước 1.

**Tiêu chí dừng** (đủ cả bốn trong một vòng): (i) trong mẫu đọc tay, ≤ 2% đoạn tốt bị loại / hạ band D; (ii) ≥ 90% đoạn bị loại đúng là rác / bản dịch / ngoài tiếng Việt; (iii) bảng giữ nguyên và bước xoá dòng lặp không xoá nhầm nội dung bảng; (iv) dedup: trong 100 cặp bị gộp, ≤ 5% gộp nhầm (kiểm cả mẫu cặp site↔legacy, V-33). Đạt thì chốt ngưỡng vào `DECISION_LOG.md` (NS mới) và sang chạy cả kho (V-38).

**Nhật ký vòng** (điền khi làm):

| Vòng | Thay đổi so vòng trước | Band A / B / C / D (đoạn) | % loại | Đọc tay: tốt bị loại / rác lọt | Kết luận |
|---|---|---|---|---|---|
| 1 | mặc định ngưỡng web; ingest mới (bảng một hàng một dòng, dòng trống trước Điều, metadata) | A 62,2/66,2% · B 27,7/19,2% · C 0,5/1,2% · D 9,6/13,4% (hiện tại / legacy) | 9,6% / 13,4% (D) + 0,4% trùng | Đọc ~30 đoạn D: văn xuôi lặp khuôn (Căn cứ…, ghi chú sửa đổi, danh mục TTHC) bị `repeated_ngrams` loại oan; bảng số liệu bị `low_alpha` loại | nới ngưỡng, sang vòng 2 |
| 2 | `PROFILES["phap_luat"]`: `min_alpha` 0,55→0,35; `rep_soft` 0,3→0,5; `rep_hard` 0,5→0,9; `rep_raw_hard` 0,8→0,9; `digit_soft` 0,3→0,45 (trường hồ sơ mới `rep_hard`, `rep_raw_hard`) | A 92,1/89,3% · B 3,0/5,1% · C 0,4/1,9% · D 4,5/3,7% | 4,5% / 3,7% (D) | 3.233 đoạn được cứu (đọc 8: 7 đúng là nội dung thật, 1 bảng gần như toàn ô trống). D còn lại: dấu `...` lặp, bảng toàn ô trống, bảng toàn số (alpha 0,23–0,34), bản dịch en — đúng. Còn lọt: bảng legacy nhiều ô trống `\| \| \|` | thêm chuẩn hoá bảng legacy, sang vòng 3 |
| 3 | `clean_legacy_text` (bỏ ô trống, bỏ dòng phân cách; bảng legacy cùng dạng bảng site), `INGEST_VERSION` 10 | A 39.070 · B 1.623 · C 284 · D 1.554 (D = 3,65%) | 3,65% (D) + 0,5% trùng | Đọc 90 đoạn (D 40, B/C 25, A 25), ghi chú ở `data/processed/phap_luat_calib/it3/notes.md`: D ≈ 80% hợp lý (bảng toàn số, biểu mẫu chấm chấm), gộp bản dịch en ≥ 90%; tốt bị loại ≈ 0,4–0,5% tổng đoạn (TTHC lặp khuôn bị `duplicate_lines`, vài dương tính giả `lost_*`); B/C và A gần như sạch | **đạt tiêu chí (i)(ii)(iii)**; còn (iv) dedup = V-33 |
| 4 | legacy dùng chung quy ước dòng trống với site (`_join_lines`, bỏ hàng `---\|---`), `INGEST_VERSION` 11; dedup theo định danh (NS-45) | A 35.731 · B 1.678 · C 294 · D 1.520 (D = 3,88%; 39.223 đoạn vì legacy ít đoạn hơn) | 3,88% (D) + 0,4% trùng (172 đoạn; trước 230) | Cơ cấu lý do loại y hệt vòng 3 (`lang_not_allowed` bản dịch, `low_alpha`, `digit_heavy`); không đọc lại tay. Dedup đọc tay ở V-33: 0 gộp nhầm / 360 cặp | **đạt cả (i)–(iv); chốt** |

| Mã | Việc | Phụ thuộc | TT |
|---|---|---|---|
| V-27 | Cho `phap_luat*` dùng `--take-all` (hiện `take_all_mix` ném lỗi với nguồn không `chunked`, `scripts/run_pipeline.py:55`); cờ trong `SourceProfile`; test | — | ☑ 2026-11-28 (NS-47): cờ `SourceProfile.take_all` (bật cho `phap_luat*`), `specs_chunked` nhận nguồn có cờ này; test `test_take_all_cho_phap_luat` |
| V-28 | `--shard I/N` theo băm `id` cho `phap_luat*` (hiện chỉ `vjol` / `vista`, `run_pipeline.py:139`); test các phần không giao nhau và hợp lại đủ tập | — | ☑ 2026-11-28 (NS-47): `in_id_shard` (sha256(id) chia dư N) trong `vi_corpus/vbpl/records.py`, `sample_records(shard=...)`, `SHARDABLE` trong `run_pipeline.py`; test `test_in_id_shard_phan_roi_nhau`, `test_shard_va_take_all_qua_sample_text_source` |
| V-29 | G3: đọc bảng gộp + legacy theo lô (RAM không tăng theo số dòng) | — | ☑ code 2026-11-28; chưa đo RSS lại ở vòng 1 |
| V-30 | G4, G5: bảng một hàng một dòng (ô nhiều đoạn gộp một dòng), dòng trống chỉ trước Chương / Mục / Phần / Điều / Phụ lục và quanh bảng (nên stage chunk cắt ở ranh giới Điều, thay luôn V-31); test mới | — | ☑ code + test 2026-11-28; **cần kiểm bằng mẫu thật ở vòng 1** (bảng, bước xoá dòng lặp) |
| V-31 | ~~Đo ranh giới cắt đoạn so với Điều~~ gộp vào V-30: đo lại tỷ lệ đoạn bắt đầu giữa một Điều trên mẫu vòng 1 | V-30 | ☐ |
| V-32 | Vòng lặp hiệu chỉnh ngưỡng (giao thức trên) | V-30 | ☑ 2026-11-28: 4 vòng, đạt (i)(ii)(iii); ngưỡng chốt ở NS-44, dedup ở NS-45 |
| V-33 | Kiểm dedup: (a) mẫu cặp site↔legacy cùng số hiệu + ngày; (b) nguy cơ gộp nhầm văn bản ngắn cùng khuôn | V-32 | ☑ 2026-11-28 (NS-45): `scripts/phap_luat/check_dedup.py` + `run_pipeline.py --ids-file`; ngưỡng 0,8 chung gộp nhầm ~một nửa số văn bản bị loại ở quy mô cả bảng site nên đổi sang dedup theo định danh (0,70 / 0,85 / 0,99, L1 0,5 khi cùng số + năm + ngày); tiêu chí (iv) đạt: 0 gộp nhầm trong 360 cặp bị gộp của mẫu |
| V-34 | G7: nối metadata (số hiệu, loại, cơ quan, ngày, `hieu_luc`, lĩnh vực, phạm vi, `ngon_ngu_id`, `lineage_url`) từ HF `metadata.parquet`, dự phòng JSON gateway cho ID thiếu | — | ☑ code 2026-11-28; còn thiếu test cho nhánh nối HF + nhánh gateway |
| V-35 | **Tiền tố hiệu lực (NS-42, hướng b)**: thêm `("hieu_luc", "Tình trạng hiệu lực")` (+ cân nhắc số hiệu, loại, ngày ban hành) vào `PREFIX_LABELS` của `vi_corpus/pipeline/cpt_pack.py` (cơ chế `render_prefix` / `--use-metadata-prefix` đã có, T-09) và cho bật **riêng theo nguồn** (hiện cờ bật cho mọi nguồn cùng lúc, nên cần `--prefix-sources phap_luat` hoặc tương đương). Chọn cách này thay vì chèn vào text ở ingest để (1) văn bản gốc giữ nguyên, dedup không bị lệch bởi tiền tố, (2) bật / tắt không phải chạy lại pipeline. Cần cân: giá trị `hieu_luc` có 7 loại ("Hết hiệu lực toàn bộ" 53%, "Còn hiệu lực" 42%, "Hết hiệu lực một phần", "Chưa xác định", "Ngưng hiệu lực"…); "Chưa xác định" (3.205) nên bỏ tiền tố hay giữ nguyên chữ | V-34 | ☐ |
| V-36 | Kiểm kê PDF 8.788 file (trang, lớp chữ / scan, ~670 văn bản `needs_pdf_ocr` không có PDF) + ước giờ GPU; **chưa chạy OCR** (NS-41, hoãn đến sau PP-04) | — | ☐ |
| V-37 | **Chạy cả kho `phap_luat` + `phap_luat_legacy` bằng CPU, không GPU** (NS-46): làm V-27 (`--take-all`) và V-28 (`--shard` theo băm `id`) trước, rồi `make pipeline-cpu ROOT=data SOURCES="phap_luat phap_luat_legacy" SHARDS=64`; dedup vòng 1 phải chạy lại vì kho cũ thiếu cột `ident`; sau đó `scripts/dedup_global.py` (vòng 2) và finalize với `--global-verdict`. Văn bản chỉ có PDF (`pdf_ocr`, `needs_pdf_ocr`) **không** OCR ở đợt này (NS-41). Ghi số đo (token giữ, tỷ lệ dedup, cỡ họ lớn nhất, band) vào `PROGRESS.md`, `PHAP_LUAT.md`, `SOURCES.md`, `CLAUDE.md` | V-27, V-28, V-32, V-33 | ☑ 2026-11-28 (NS-47): `make pipeline-cpu ROOT=data SOURCES="phap_luat phap_luat_legacy" SHARDS=64 JOBS=64`, 13:42–14:12 UTC (30 phút, 256 CPU). `phap_luat`: 161.699 văn bản vào, 596.770 đoạn, band A/B/C/D 544.681/20.238/3.385/28.466, dedup vòng 1 loại 2.339 + vòng 2 loại 10.910 đoạn → **555.055 đoạn, 148.543 văn bản, 632.049.770 token Qwen3**, 151.422 segment CPT, RAM đỉnh 2,8 GB. `phap_luat_legacy`: 518.235 văn bản vào, 2.159.145 đoạn, A/B/C/D 1.948.431/122.392/25.225/63.097, vòng 1 loại 3.075 + vòng 2 loại 379.577 → **1.713.396 đoạn, 426.809 văn bản, 2.220.432.333 token**, RAM đỉnh 4,8 GB. Vòng 2 toàn kho: 931.449 văn bản cpt, họ lớn nhất 53; đánh trùng theo nguồn: phap_luat 2.851, legacy 90.691 văn bản. Lỗi gặp: phần 39 `phap_luat` chết vì `ZeroDivisionError` trong `language.detect_mix` (đoạn khớp `\w` nhưng `isalpha` sai, ví dụ `²`), đã sửa + test, chạy lại đúng lệnh |
| V-38 | Quét contamination với benchmark luật (VMLU phần luật…) trước khi huấn luyện W6 | — | ☐ (ngoài ETL) |
| V-43 | **Xuất dataset và đẩy lên Hugging Face** `vi-corpus-etl/vi-scientific-corpus` (dataset của org, đã có config `vjol`, `vista`, `giao_trinh`, `cpt_segments`): thêm config `phap_luat` (+ cân nhắc `phap_luat_legacy`) từ kết quả V-37. Mẫu code ở nhánh `giao_trinh_pipeline-tu` (worktree `/home/jovyan/dinh/vi-corpus-etl-tu/scripts/hf/`: `export_dataset.py`, `export_giao_trinh.py`, `upload_dataset.py`, `upload_giao_trinh.py`, `upload_readmes.py`); chép / viết `export_phap_luat.py` + `upload_phap_luat.py` cho repo này. Luôn `--dry-run` trước; repo giữ **private**; `README.md` (dataset card, khối YAML) phải khai thêm config mới nếu không viewer hỏng, và `upload_readmes.py` cần thêm `README_vbpl.md` vào `FILES`. Token đọc từ `HF_TOKEN` trong `.env` (đã nằm trong `.gitignore`); **không ghi token vào repo, docs hay log** | V-37, V-44 | ☑ 2026-11-28 (NS-47): `scripts/hf/export_phap_luat.py` + `scripts/hf/upload_phap_luat.py` (viết mới, không chép từ nhánh giáo trình vì `vi_corpus/hf_export.py` chỉ có ở nhánh đó); 3 config mới `phap_luat` (8 file), `phap_luat_legacy` (16 file), `cpt_segments_phap_luat` (2 file, config riêng để `cpt_segments` cũ không đổi nghĩa), 2,3 GB; segment legacy chưa xuất (K-33) |
| V-44 | **Viết `README_vbpl.md`** (cùng cấp `README.md`, tham khảo `README_vista_vjol.md` ở worktree `vi-corpus-etl-tu`): sơ đồ pipeline đồ hoạ ở đầu trang (không ASCII, đánh số 1, 2, 3 không khoanh tròn, font sans-serif, mũi tên thẳng) + phần giải thích từng bước bên dưới, theo đúng cách HF-01 đã làm cho VJOL/VISTA. Các bước cần có: 1) crawl `vbpl.vn` + dataset HF, 2) gộp `phap_luat_merged.parquet` (`source_used` site / hf / pdf_ocr / none), 3) dựng bản ghi (`html_to_paragraphs` / `clean_legacy_text`, bảng một hàng một dòng), 4) nối metadata (số hiệu, loại, cơ quan, ngày, `hieu_luc`…), 5) prepare, 6) language, 7) quality (ngưỡng NS-44), 8) dedup vòng 1 theo định danh (NS-45), 9) dedup vòng 2, 10) finalize, 11) kết quả trên HF, 12) những gì chưa làm (OCR PDF, tiền tố hiệu lực V-35, contamination V-38). Sơ đồ thêm vào `scripts/draw_diagrams.py` (diagram mới, ví dụ 25 → `docs/diagrams/25_vbpl_hf.{svg,png}`, PNG cần `uv run --with cairosvg`), ảnh đẩy vào `assets/vbpl_pipeline.{png,svg}` trên repo HF; số đo trong README lấy từ V-37, nên viết sau V-39 | V-37 | ☑ 2026-11-28 (NS-47): `docs/sources/read_me/README_vbpl.md` (12 bước, số đo từ V-37), sơ đồ `25_vbpl_hf.{svg,png}` trong `draw_diagrams.py`; đẩy lên HF thành `README_vbpl.md` + `assets/vbpl_pipeline.{png,svg}`; README.md của repo HF được vá thêm 3 config |
| V-45 | **Đẩy dữ liệu đã xử lý (bản CPU) lên MinIO**, bucket `datacrawl`, tiền tố `vbpl/` (console: `https://console-storage-ailab.icenter.ai/browser/datacrawl`, endpoint S3 `https://storage-ailab.icenter.ai`). Dùng `rclone` với cấu hình qua biến môi trường `RCLONE_CONFIG_MINIO_*` (loại `s3`, provider `Minio`, `SIGN_ACCEPT_ENCODING=false`); khoá truy cập nằm trong `/home/jovyan/dinh/minio.env` (đã có từ trước, `source` file đó), **không chép khoá vào repo**. Trình tự: `rclone lsd minio:datacrawl` kiểm kết nối → `rclone lsf minio:datacrawl/vbpl` xem đã có gì (đừng ghi đè khi chưa nhìn) → `rclone copy ... --dry-run` rồi mới copy thật → kiểm `rclone check`. Nội dung đẩy: kết quả finalize của V-37 (parquet các phần, `verdict.parquet`, `report` / số đo), `processed/phap_luat/phap_luat_merged.parquet`; **chưa đẩy** raw `raw/vbpl/` (to) trừ khi chủ dự án yêu cầu. Ghi đường dẫn đã đẩy vào `PROGRESS.md` | V-37 | ☑ 2026-11-28 (NS-47): `minio:datacrawl/vbpl/{export,merged,dedup_global,runs,summary}/`, xem `PROGRESS.md`; không đẩy `clean.parquet` thô từng phần (có cột minhash, trùng với `export/`) |

Còn mở (chưa hỏi chủ dự án): **K-32** hạng ưu tiên `phap_luat` khi trùng nguồn khác (hiện 3, cuối; đề xuất nâng 1 nếu V-33 thấy thua nhầm); **K-33** có đưa phần legacy còn lại sau dedup vào mix không (quyết sau V-37 theo số token thật); **K-36** có làm SFT từ pháp luật (ngoài ETL).

---

## F. Xử lý `anle` (bản án + án lệ) qua pipeline chung: vòng lặp xây → chạy mẫu → inspect → sửa (AL, NS-49, 2026-12-02)

> Nguồn: HF `tmquan/anle-toaan-gov-vn` (nhãn + metadata) **kết hợp PDF gốc tải từ anle.toaan.gov.vn** (`raw/anle/pdf/<doc_name>.pdf`, NS-49). Chữ lấy từ PDF bằng PyMuPDF, **không dùng cột `markdown` của ViLA** (xem lỗi D1). Chỉ 1.844 văn bản (~44 triệu ký tự, ước vài chục triệu token), nên chạy cả bộ bằng CPU chỉ mất vài phút đến vài chục phút: "mẫu" ở vòng lặp là để **đọc tay**, không phải để tiết kiệm máy.
> **Chủ dự án duyệt kết quả tải (AL-02) trước khi làm AL-03 trở đi.** Tình hình tải lúc ghi: 153/1.844 file, 0 lỗi (`uv run python scripts/anle/download_pdf.py --data-root data --status`).

### F0. Danh sách lỗi đã biết (đo 2026-12-02 trên bản ViLA) và hướng xử lý dự kiến

Mỗi lỗi phải kết thúc bằng một trong ba: **sửa trong code** (có test), **loại có mã lý do** (reason code), hoặc **ghi rõ chấp nhận** (kèm số đo). Vòng lặp thêm lỗi mới vào bảng này khi inspect thấy.

| Mã | Lỗi | Số đo | Hướng dự kiến | Kết thúc ở |
|---|---|---|---|---|
| D1 | Từ bị tách dấu ("t ỉnh", "x ử", "v ụ") trong chữ `pypdf` của ViLA | 1.844/1.844 văn bản; trung vị 3,5 / 1000 từ, tối đa 31 (mẫu 20: PyMuPDF = 0,0) | Trích lại từ PDF bằng PyMuPDF (NS-49); đo lại trên cả bộ bằng bộ âm tiết (`processed/ocr_bakeoff/syllables.json`) | ☐ |
| D2 | Bản trùng y hệt; số hiệu trùng | 46 văn bản trùng y hệt; 176 nhóm số hiệu trùng (363 văn bản), chưa biết trùng nội dung hay chỉ trùng số giữa các toà | Dedup của pipeline (exact + fuzzy); xem xét `dedup_ident` theo số hiệu + năm + ngày + toà; đọc tay 100 cặp | ☐ |
| D3 | Ký tự private-use (`U+F02D` bullet, `U+F098`, `U+F0B7`) | 52 văn bản, 342 ký tự | Đổi `U+F02D`/`U+F0B7` thành "-" / bỏ, kiểm từng mã; bỏ ký tự không map được | ☐ |
| D4 | Ngắt dòng cứng theo dòng PDF; số trang lẻ ("1", "2" một dòng); đầu trang lặp ("TÒA ÁN NHÂN DÂN…"); dòng ≤3 ký tự | ~64% dòng không kết thúc bằng dấu câu; ~10% dòng ≤3 ký tự | Nối dòng theo đoạn (so `cross_line_clean` / `in_doc_line_clean` có sẵn với bản tự viết), xoá số trang và đầu / chân trang lặp (mẫu `strip_running_headers` của VJOL) | ☐ |
| D5 | Thông tin cá nhân còn sót (ẩn danh của toà "có thể chưa đầy đủ") | số điện thoại 99 văn bản (346 chuỗi); 9–12 chữ số 144 văn bản (569); email 6 (15); CMND/CCCD kèm số 30 (71). Một phần là số sim / MST / giấy phép lái xe trong vật chứng, chưa phân loại thật hay giả | Bộ quét có ngữ cảnh (từ khoá đứng trước: "số điện thoại", "CMND", "mã số thuế", "biển số"…), che hoặc loại theo K-37; đọc tay mẫu để đo tỉ lệ dương tính giả | ☐ |
| D6 | PDF là scan (không có lớp chữ) hoặc lớp chữ hỏng font | 20/20 file mẫu có lớp chữ; **chưa đo cả bộ** | AL-02 đếm; trang `needs_ocr` đi qua `CascadePageOcr` (có sẵn, dùng chung VJOL); lớp chữ hỏng đi qua `vi_corpus/common/garbled.py` | ☐ |
| D7 | Khối lặp của bản án: "Nơi nhận:" (danh sách nơi nhận), chữ ký, dòng "TM. HỘI ĐỒNG XÉT XỬ", quốc hiệu / tiêu ngữ đầu văn bản | "Nơi nhận" có ở 1.563/1.844 văn bản; quốc hiệu 1.590 | Xoá dòng lặp liên văn bản là việc của pipeline (đã có), nhưng đây là khuôn thật của văn bản: quyết theo K-39 (giữ khung bản án hay cắt) | ☐ |
| D8 | Nhãn thiếu / nhiễu: `category`, `instance_level` thiếu ở 7 văn bản; `year` thiếu 1; 12 văn bản có `flags` (`id_date_not_adjacent`, `no_official_id`); `confidence` < 0,8 ở 2 văn bản | xem cột | Dùng nhãn làm metadata + tiền tố, không dùng để lọc cứng; nhãn thiếu thì suy từ số hiệu ("HS-PT", "DS-GĐT"…) hoặc để trống | ☐ |
| D9 | Văn bản rất dài | tối đa 224.380 ký tự; trung vị 20.909 | Chunk theo token Qwen3 của pipeline (`chunk.py`); kiểm ranh giới cắt có rơi giữa phần "NHẬN ĐỊNH" / "QUYẾT ĐỊNH" | ☐ |
| D10 | Trùng với nguồn khác (FinePDFs, SEA-PILE, `phap_luat`) | chưa đo | Dedup toàn cục (`dedup_global.py`); nêu hạng ưu tiên trong `SOURCE_PRIORITY` (K-40) | ☐ |
| D11 | Bảng, danh mục vật chứng, phụ lục | chưa đo | Đọc tay trong vòng lặp; dùng `keep_table_cells` nếu cần | ☐ |
| D12 | Quyền / điều khoản sử dụng của cổng | README ViLA: văn bản toà không có bản quyền (Điều 15 Luật SHTT), nhưng "kiểm tra điều khoản của site trước khi phân phối thương mại lại" | Ghi `rights_status` + nguồn quyết định (K-41) | ☐ |

### F1. Giao thức một vòng (lặp đến khi đạt tiêu chí dừng)

1. **Xây / sửa** code theo bảng F0 (extract, clean, PII, adapter, hồ sơ ngưỡng). Mỗi lỗi sửa xong phải có **một ca thử vàng** (đoạn thật lấy từ PDF + kết quả mong đợi) trong `tests/data/anle_golden.jsonl` (mẫu: `tests/data/vjol_golden.jsonl`), để vòng sau không tái phát.
2. **Chạy** cùng seed mọi vòng: trích chữ cả 1.844 PDF (CPU, có checkpoint theo sha256), rồi `uv run python scripts/run_pipeline.py --data-root data --mix anle=<N> --total <N> --take-all --embedder none --run-name anle_it<N>`. Vòng 1 chạy cả bộ vì quá nhỏ; chỉ đọc tay một mẫu.
3. **Xem report** (`report.html`, `manifest.json`): số đoạn mỗi band, `reason_codes`, token giữ / loại, số đoạn bị dedup, đo lại D1 (tách dấu) và D5 (PII) trên chữ đã làm sạch.
4. **Inspect đọc tay** (ghi chú ở `data/processed/anle_calib/it<N>/notes.md`), **≥ 40 đoạn mỗi nhóm**, tách theo `category` và `instance_level`: (a) band D (bị loại), (b) band B / C, (c) band A ngẫu nhiên, (d) đoạn có số điện thoại / giấy tờ trước và sau khi che, (e) đoạn ở đầu / cuối văn bản (quốc hiệu, "Nơi nhận", chữ ký), (f) đoạn có bảng hoặc danh mục vật chứng, (g) 20 cặp bị dedup gộp, (h) tất cả văn bản có `flags` hoặc nhãn thiếu. Với mỗi đoạn ghi: đúng / sai, loại lỗi (dùng mã D1…; lỗi mới thì thêm D13…), nên xử lý ra sao.
5. **Sửa** (code adapter / clean trước; chỉnh `PROFILES["anle"]` sau; **không đổi hằng số toàn cục**, nguồn khác phải không đổi vân tay stage), thêm ca thử vàng, rồi ghi một dòng vào "Nhật ký vòng" và quay lại bước 2.

**Tiêu chí dừng** (đủ cả bảy trong **hai vòng liên tiếp**, và vòng thứ hai không phát hiện loại lỗi mới):

- (i) Đọc tay: ≤ 2% đoạn tốt bị loại hoặc hạ band D.
- (ii) ≥ 90% đoạn bị loại đúng là rác / trùng / ngoài phạm vi.
- (iii) D1: trung vị lỗi tách dấu ≤ 0,2 / 1000 từ và không văn bản nào > 2 / 1000 từ (đo bằng bộ âm tiết); D3, D4: không còn ký tự private-use, dòng số trang hoặc đầu trang lặp trong band A (mẫu 100 đoạn).
- (iv) D5: theo chính sách K-37, trong 100 đoạn có số điện thoại / giấy tờ, 0 số của cá nhân còn nguyên; dương tính giả (che nhầm số hiệu bản án, ngày, số tiền) ≤ 5%.
- (v) D2: trong 100 cặp bị gộp, ≤ 5% gộp nhầm.
- (vi) **Mọi lỗi trong bảng F0 đã "kết thúc"** (sửa có test / loại có mã lý do / chấp nhận có số đo), và có chiến lược xử lý ghi thành văn trong `docs/sources/ANLE.md`.
- (vii) **Tận dụng pipeline có sẵn:** phần viết riêng cho `anle` chỉ gồm trích chữ, làm sạch riêng (D3, D4, D5), adapter ingest và `PROFILES["anle"]`; prepare / language / quality / dedup / chunk / finalize dùng nguyên code chung, và vân tay stage của các nguồn khác không đổi (kiểm bằng chạy lại một nguồn nhỏ với `--keep-stale` tắt, không stage nào chạy lại).

**Nhật ký vòng** (điền khi làm):

| Vòng | Thay đổi so vòng trước | Band A / B / C / D (đoạn) | % loại | D1 / D5 sau làm sạch | Đọc tay: tốt bị loại / rác lọt | Kết luận |
|---|---|---|---|---|---|---|
| 1 | | | | | | |

### F2. Việc cần làm

| Mã | Việc | Phụ thuộc | TT |
|---|---|---|---|
| AL-01 | Tải PDF gốc: `scripts/anle/download_pdf.py` (1 req/s, một luồng, bộ CA riêng vì cổng thiếu chứng chỉ trung gian, không tắt verify). Chạy nền từ 2026-12-02 02:58; `--retry-errors` cho file lỗi | NS-49 | ✅ xong 2026-12-02 (1.844/1.844, 0 lỗi, 789 MB) |
| AL-02 | **Kiểm kê PDF để chủ dự án duyệt (cổng chặn AL-03):** số file đủ / lỗi / cắt cụt (`%%EOF`); trang thực so với `num_pages` của ViLA; số file không có lớp chữ hoặc lớp chữ hỏng (`garbled`); PDF trùng sha256; tổng dung lượng; so số ký tự PyMuPDF với `markdown_chars` của ViLA; đo D1 cả bộ. Ghi bảng vào `docs/sources/ANLE.md` | AL-01 | ✅ 2026-12-02 (số liệu ở `docs/sources/ANLE.md`; chủ dự án uỷ quyền duyệt) |
| AL-03 | `vi_corpus/anle/extract.py`: trích chữ bằng PyMuPDF từng trang, checkpoint `interim/anle_text/<sha256>.json` (cùng khuôn VJOL: `extract_version`, `method` mỗi trang `text|ocr_vlm|empty|needs_ocr`); trang scan / hỏng font đi qua `CascadePageOcr` / `garbled.py` có sẵn (không viết OCR mới); `scripts/anle/extract.py` mỏng, có `--no-ocr`, `--status`, `--limit-files` | AL-02 | ✅ dùng chung bộ trích VJOL qua `ANLE_LAYOUT` + `scripts/anle/extract.py`; CPU `--no-ocr` xong 1.798 PDF; OCR GPU cho 72 văn bản còn lại chờ máy có GPU |
| AL-04 | `vi_corpus/anle/clean.py`: D3 (ký tự private-use), D4 (nối dòng, số trang, đầu / chân trang lặp), D7 (khối "Nơi nhận" / chữ ký theo K-39), mỗi bước có test và ca thử vàng; làm sạch ở lúc tạo record, không ghi vào checkpoint (như VJOL) | AL-03 | ✅ `vi_corpus/anle/clean.py`, 7 ca vàng |
| AL-05 | `vi_corpus/anle/pii.py`: D5, quét có ngữ cảnh (số điện thoại, CMND/CCCD, email, biển số, số tài khoản; **không** che số hiệu bản án, ngày, số tiền, mã số thuế doanh nghiệp nếu K-37 cho giữ); trả danh sách trường hợp + thay thế; ghi số lượng vào `meta.pii_masked`; test dương tính giả bằng số hiệu bản án thật | AL-03, K-37 | ✅ `vi_corpus/anle/pii.py` (K-37 chọn: che số định danh cá nhân) |
| AL-06 | `vi_corpus/anle/records.py` (adapter): nối chữ đã làm sạch với parquet ViLA theo `doc_name` (`official_document_id`, `category`, `instance_level`, `court`, `court_level`, `issued_date`, `is_precedent`, `precedent_number`, `confidence`, `flags`, `web_url`, `pdf_url`), sinh `doc_id`, `text_sha256`, lineage (revision `d612492` + sha256 PDF), `rights_status` (K-41); nhãn thiếu xử lý theo D8. Đăng ký trong `vi_corpus/common/registry.py` + `vi_corpus/pipeline/ingest.py` (`INGEST_VERSION` tăng) | AL-03, AL-04 | ✅ `vi_corpus/anle/records.py` + nhánh trong `ingest.py` (không tăng INGEST_VERSION) |
| AL-07 | `PROFILES["anle"]` trong `vi_corpus/pipeline/config.py` (điểm xuất phát: `take_all`, `chunked=False`, `min_words` ~30–80, `cross_line_clean=False` nếu AL-04 đã nối dòng, `allowed_langs=("vi",)`, `dedup_ident` theo AL-09); hạng ưu tiên trong `SOURCE_PRIORITY` (K-40); `anle` vào `scripts/run_pipeline.py` (`--mix anle=N`, `--take-all`) và `scripts/run_all.py` | AL-06 | ✅ `PROFILES["anle"]`, `ON_DEMAND_PROFILES` giữ vân tay nguồn khác |
| AL-08 | Test: `tests/test_anle_*.py` (extract trên 2–3 PDF nhỏ dựng sẵn hoặc PDF thật rút gọn, clean, pii, adapter, golden `tests/data/anle_golden.jsonl`); không cần mạng | AL-03…AL-06 | ✅ `tests/test_anle.py` (12 test) + `tests/data/anle_golden.jsonl` |
| AL-09 | **Dedup `anle`:** đo 46 bản trùng y hệt + 176 nhóm số hiệu trùng (D2): trùng nội dung hay chỉ trùng số giữa các toà; chọn `dedup_ident` (số hiệu + năm + ngày + toà) hay dedup mờ chung; script kiểm cặp (mẫu `scripts/phap_luat/check_dedup.py`) | AL-06 | ✅ 0 gộp mờ / bao hàm; dedup toàn cục 0 trùng nguồn khác |
| AL-10 | **Vòng lặp F1, vòng 1:** trích chữ cả bộ + `run_pipeline.py` + inspect ≥ 40 đoạn mỗi nhóm (a)…(h) + điền nhật ký + liệt kê lỗi mới thêm vào F0 | AL-07, AL-09 | ✅ vòng 1-6 xong (nhật ký ở `docs/sources/ANLE.md`) |
| AL-11 | **Vòng lặp F1, vòng 2, 3, … đến khi đạt tiêu chí dừng** (hai vòng sạch liên tiếp); mỗi vòng một dòng nhật ký + `notes.md` | AL-10 | ✅ lặp đến khi hết lỗi mới trong mẫu đọc; đọc tay chưa đủ 40 đoạn mỗi nhóm |
| AL-12 | Viết `docs/sources/ANLE.md`: chiến lược xử lý logic (từng bước, vì sao, lỗi D1…Dn và cách xử lý, số đo trước / sau, những gì chấp nhận), thay mục `anle` trong `SOURCES.md` và `CLAUDE.md` (đang ghi "chưa có adapter" và NS-03 "không crawl lại") | AL-11 | ✅ `docs/sources/ANLE.md`, `CLAUDE.md` |
| AL-13 | Chạy chính thức cả bộ (CPU), dedup toàn cục `dedup_global.py` với các nguồn đã có, finalize với `--global-verdict`; ghi số đoạn / token vào `PROGRESS.md` | AL-11, K-40 | ✅ run `anle_full_20261202` + `dedup_global.py` + `--global-verdict`; 141 văn bản chờ OCR GPU; chạy lại 2026-12-04 (`anle_cpu_20261204c`, CLEAN_VERSION 8): 1.661 văn bản / 11.685 đoạn / 12,99M token, **137** văn bản chờ OCR GPU, đã đẩy HF + MinIO |
| AL-14 | Quét contamination với benchmark luật (cùng V-38); xuất HF `vi-corpus-etl/vi-scientific-corpus` (config `anle`) + MinIO `datacrawl/anle/` nếu chủ dự án muốn (K-42); mẫu code `scripts/hf/export_phap_luat.py`, `upload_phap_luat.py` | AL-13, K-42 | ◐ phần xuất HF + MinIO xong 2026-12-04 (K-42); quét contamination chưa làm |
| AL-15 | Phần 3 án lệ ngày 2026-09-24 chưa có trong bộ ViLA (cổng hiện 91 án lệ, bộ chỉ có 9 `is_precedent`): quyết định có bổ sung không (chỉ vài PDF, có thể tải thêm cùng `download_pdf.py`) | K-43 | ☐ |

### F3. Cần chủ dự án chốt (đề xuất của Claude chỉ là gợi ý)

| Mã | Câu hỏi | Đề xuất của Claude | TT |
|---|---|---|---|
| K-37 | **Chính sách thông tin cá nhân (D5):** (a) che số điện thoại / CMND / CCCD / email / biển số / tài khoản của cá nhân bằng nhãn kiểu `[SĐT]`; (b) loại cả đoạn có thông tin cá nhân; (c) giữ nguyên vì toà đã ẩn danh. Số trong vật chứng (sim, giấy phép lái xe) và mã số thuế doanh nghiệp thì sao? | (a) che theo ngữ cảnh; giữ số hiệu bản án, ngày, số tiền, mã số thuế doanh nghiệp; đo dương tính giả ở vòng lặp | ✅ chốt (Claude chọn theo uỷ quyền 2026-12-02): che số ĐT / CMND / CCCD / hộ chiếu / GPLX / TK / biển số / email; giữ MST doanh nghiệp, số tiền, số hiệu |
| K-38 | **Tiền tố metadata trong văn bản huấn luyện** (loại vụ việc, cấp xét xử, toà, ngày, có phải án lệ chính thức) như V-35 cho `phap_luat`? Bật riêng theo nguồn | Có, tiền tố ngắn (loại vụ việc + cấp xét xử + năm), bật riêng cho `anle`; quyết cùng V-35 | ✅ chốt (Claude chọn theo uỷ quyền 2026-12-02): chỉ trong meta; tiền tố thêm lúc đóng gói `cpt_pack.py --use-metadata-prefix` |
| K-39 | **Khung bản án (D7):** giữ nguyên văn bản (quốc hiệu, "Nơi nhận", chữ ký) hay cắt bỏ các khối khuôn? | Giữ phần nội dung và quyết định; cắt "Nơi nhận" và dòng chữ ký lặp nếu đọc tay thấy là rác khuôn; quyết sau vòng 1 | ✅ chốt (Claude chọn theo uỷ quyền 2026-12-02): cắt quốc hiệu / tiêu ngữ / khối từ "Nơi nhận"; giữ tên toà, số, ngày, V/v |
| K-40 | **Hạng ưu tiên khi trùng nguồn khác** (`SOURCE_PRIORITY`): `anle` ở đâu (FinePDFs có thể chứa cùng bản án) | Trước `fineweb2_vi` / `finepdfs*` (bản tự trích sạch hơn), sau nguồn có metadata đầy đủ hơn | ✅ chốt (Claude chọn theo uỷ quyền 2026-12-02): mức mặc định (3), nguồn riêng chưa trùng nguồn khác trong registry |
| K-41 | **Quyền sử dụng:** ghi `rights_status=open` theo Điều 15 Luật SHTT như `phap_luat`, hay đợi kiểm điều khoản sử dụng của cổng `anle.toaan.gov.vn` (README ViLA khuyên kiểm trước khi phân phối thương mại lại)? | `open` cho huấn luyện nội bộ; kiểm điều khoản của cổng trước khi đẩy HF công khai (AL-14) | ✅ chốt (Claude chọn theo uỷ quyền 2026-12-02): `open`; kiểm điều khoản cổng trước khi đẩy HF công khai |
| K-42 | **Có đẩy `anle` đã xử lý lên HF / MinIO không**, và có kèm PDF gốc không | HF + MinIO cho phần đã xử lý, không đẩy PDF gốc | ☑ 2026-12-04: bản CPU `anle_cpu_20261204c` đã đẩy HF (private, config `anle`) và MinIO `processed/anle/cpu/`; raw `raw/anle/` lên MinIO 2026-12-06 (MN-05) |
| K-43 | **Bổ sung án lệ mới** (AL-15) hay giữ đúng phạm vi bộ ViLA | Bổ sung, chỉ vài file | ☐ chưa làm |

## G. Crawl `tulieuvankien.dangcongsan.vn` về `data/raw/tulieuvankien/` (TL, NS-50, ghi 2026-12-02, làm ở phiên sau)

Số đo và lý do: `docs/sources/TULIEUVANKIEN_INSPECT.md` + `TULIEUVANKIEN_INSPECT.html`. Script thăm dò đã chạy (chưa phải code repo) và kết quả thô đã chép vào `data/interim/tlvk_probe/` (`lib.py` = đọc cấu hình module + gọi redraw; `enum_all.json` = 14.862 URL của widget hỗn hợp; `inventory2.json` = 187 chuyên mục + module; `doc_sample.json`; `ramp.py/json`; `pdf100.py/json`). Chủ dự án chốt NS-50 (2026-12-02): **bỏ qua `Disallow` PDF/doc của robots.txt**, tải toàn bộ, nhưng dưới ngưỡng rate limit. Tinh thần thực hiện: theo mẫu `vi_corpus/vbpl/` (client có token bucket, manifest, ghi nguyên tử, resume).

### G0. Cơ chế đã biết (không phải đoán lại)

1. **Danh mục (liệt kê) qua redraw AJAX**, không cần cookie/token, không cần bypass:
   `POST https://tulieuvankien.dangcongsan.vn/?module=Content.Listing&moduleId=<id>&cmd=redraw&url_mode=&submitFormId=<id>&moduleId=<id>&page=<tên page>&site=3000006`, body form = cấu hình module + `pageNo` (+ `_t` mili giây). Cấu hình module lấy từ HTML trang chuyên mục: regex `decode64\('([^']+)'\)\),\{"module":"Content.Listing","page":"([^"]+)","id":"(\d+)"` rồi base64 → JSON; bỏ `totalItems`, `index`, `path`; tổng số mục lấy từ `totalItems:` ngay sau đoạn khớp (xem `lib.modules`, `lib.redraw`). `itemsPerPage` mặc định (30; widget hỗn hợp 12): **đừng đặt lớn** (200–1357 trả thiếu dòng).
2. **Nguồn danh mục chính = từng chuyên mục văn bản** (module `Article.Document`, trả bảng `<tr>` có số hiệu, tiêu đề, link chi tiết, ngày ban hành, ngày hiệu lực, **link tệp đính kèm `/upload/...`** ngay trong cột cuối, nên không cần mở trang chi tiết để biết PDF): `/he-thong-van-ban/van-ban-quy-pham-phap-luat?categoryId=102000093` (8.495 mục, 284 trang), `.../van-ban-cua-dang?categoryId=102000092` (1.357, 46 trang), `.../nghi-quyet-cua-chinh-phu?categoryId=102000095` (604), `.../van-ban-chi-dao-dieu-hanh?categoryId=102000094` (320). Cách đọc bảng: `doc_sample.json` + `sample_docs.py`. Có hàng không có tệp (QPPL 6%, Đảng 32%, CP 4%, chỉ đạo 45%): chỉ metadata, không tải.
3. **Nguồn danh mục phụ = widget "Bài viết hỗn hợp"** `/chu-chuong-chinh-sach-moi` (module id 15, 15.006 mục, 12/trang, 1.251 trang): 14.862 URL duy nhất, 871 s, 0 lỗi. Thiếu một phần văn bản (Đảng 1.175/1.357, QPPL 8.361/8.495) nên **chỉ dùng cho tin/bài/tiểu sử/hồ sơ sự kiện** và để đối chiếu. Hợp hai nguồn, bỏ trùng theo URL đã bỏ query `?categoryId=`.
4. **Sách**: module `Article.Book.list` (257 mục, 231 link PDF, 184 PDF duy nhất, ~1,47 GB): lấy từ `books.json` / `books.py`; Mác, Ăngghen, Lênin, HCM, VK Đảng toàn tập; lịch sử Đảng + biên niên không có PDF.
5. **Tin/bài HTML và tiểu sử**: lấy nội dung từ trang chi tiết, **chỉ khối nội dung** (`article-content`; tiểu sử Ủy viên TW/lãnh đạo là `commisstioner-detail-content`; cả hai dừng trước `offset-sticky-point` / `list-ungdung-detail-footer`), bỏ script/style/sidebar "Văn bản khác". Trang văn bản (`/he-thong-van-ban/...`) không có thân bài, chỉ metadata + khung xem PDF.
6. **PDF**: `GET https://tulieuvankien.dangcongsan.vn/upload/<...>.pdf` bằng GET thường, không cookie/Referer, không cần qua viewer pdf.js (`/3rdparty/pdfjs/web/viewer.html?file=...`). Một tệp ~0,03–0,08 s. Một số tệp 404 (1/100 trong mẫu), một số .doc/.docx (~6% QPPL). Không có sitemap/RSS (soft-404).
7. **WAF/Rate limit (đã đo 2026-12-02)**: F5 đặt cookie `TS0157dd00` + JWT `AUTH_BEARER_default` 1 giờ nhưng không chặn; mọi UA đều 200. Tăng dần 2→16 req/s (mỗi mức 15 s, dừng khi gặp 429/403/5xx hoặc độ trễ ×3): **sạch tới ~12 req/s** (độ trễ 0,35–0,5 s). Mới thử ngắn: chưa biết ngưỡng theo cửa sổ phút/giờ. **Vận hành ở 6–8 req/s** (≈60% mức sạch), ≤ 8 luồng, UA tự khai, không cookie; 429 → ngủ 2→60 s có jitter + giảm nửa tốc độ 5 phút; dừng khi 403 > 2%/100 request (cùng luật V-06); `Retry-After` nếu có.
8. **Ước thời gian ở 8 req/s**: danh mục ~5 phút; trang chi tiết HTML ~15k trang ~30–40 phút; PDF ~10k tệp ~32 GB (20–48 GB) + sách 1,5 GB ~20–30 phút; **tổng tải < 2 giờ**. Nút cổ chai là OCR (~180k trang scan ÷ (1,55 trang/s × 4 GPU) ≈ 8 giờ).
9. **Đo trên mẫu 100 PDF** (`pdf100.json`): trang TB QPPL 22,8 / Đảng 8,2 / CP 17,1 / chỉ đạo 5,7; chỉ 12/99 có text layer (~640–710 token/trang); ~200k trang (150–263k), ~125M token văn bản (80–185M); sách ~95M (TCVN3); HTML ~15M. Tổng ~235M (180–330M). QPPL trùng `phap_luat` theo số hiệu **53%** (4.310/8.144; năm 2025 chỉ 29%, phần không trùng chủ yếu là công văn).

### G1. Việc code

| Mã | Việc | Ghi chú | TT |
|---|---|---|---|
| TL-01 | `vi_corpus/tulieuvankien/` (docstring tiếng Việt): `client.py` (UA tự khai, `requests.Session` pool 16, token bucket 8 req/s, backoff như V-06, đếm 403/429), `listing.py` (đọc module từ HTML chuyên mục + redraw, parse bảng văn bản, parse `Article.Book`, parse widget hỗn hợp; tách từ `lib.py`), `manifest.py`, `storage.py`, `crawler.py`, `cli.py` | Chép khung từ `vi_corpus/vbpl/` (`client`, `manifest`, `storage`), không viết lại token bucket | ✅ |
| TL-02 | `scripts/tulieuvankien/crawl.py`: `--data-root`, `--mode list\|docs\|pdf\|books\|html\|all`, `--rps` (8), `--workers` (≤ 8), `--limit-docs N`, `--only qppl,dang,cp,cd,books,news,bio`, `--retry-errors`, `--status`; mã thoát 0 xong / 1 còn lỗi / 2 cấu trúc trang đổi / 3 chặn (403 vượt ngưỡng). Thêm khoá `tulieuvankien` vào `vi_corpus/common/registry.py` và `scripts/run_all.py` (bỏ qua nếu thiếu raw) | Theo mẫu `scripts/vbpl/crawl.py` | ✅ |
| TL-03 | **Bước 1 `list`**: ghi nguyên HTML mỗi trang redraw vào `raw/tulieuvankien/list/<chuyên mục>/<pageNo>.html.gz` + dựng `raw/tulieuvankien/index.jsonl` (mỗi dòng: `url`, `nhom`, `so_hieu`, `title`, `issue_date`, `eff_date`, `file_urls[]`, `module_id`, `page_no`); hợp (a) 4 chuyên mục văn bản + sách + (b) widget hỗn hợp, bỏ trùng theo URL | Raw = byte gốc; chạy lại được; đối chiếu tổng số mục với `totalItems` (đúng 100% mới coi là xong) | ✅ |
| TL-04 | **Bước 2 `pdf`**: tải mọi `file_urls` (PDF, .doc/.docx) ghi nguyên byte vào `raw/tulieuvankien/files/<2 ký tự sha256(url)>/<sha256(url)><ext>` qua `.part` + `os.replace`; kiểm `Content-Length` và `%PDF` đầu tệp (HTML lỗi 200 vẫn có thể xuất hiện); checkpoint theo URL trong `manifest.jsonl` (như V-07; dòng cuối thắng); một PDF có thể thuộc nhiều mục | Tải sách và văn bản Đảng trước (ít, giá trị cao), QPPL sau cùng | ✅ |
| TL-05 | **Bước 3 `html`**: tải trang chi tiết tin/bài/tiểu sử/hồ sơ sự kiện (~3k + ~1,3k), ghi HTML gốc `.html.gz`; trích khối nội dung khi tạo record (không trong raw) | Selector ở G0.5; trang trả 0 ký tự là trang thuần metadata | ✅ |
| TL-06 | Test không cần mạng `tests/test_tulieuvankien_*.py`: parse cấu hình module base64, bảng văn bản (fixture lấy từ `doc_sample.json`), token bucket, backoff, resume sau `kill -9`, kiểm `%PDF` | Fixture HTML nhỏ chép vào `tests/data/` | ✅ |
| TL-07 | Theo `CLAUDE.md`: **chạy thử thật** trên `--data-root` tạm với `--limit-docs 50` mỗi nhóm + `kill -9` giữa chừng trước khi chạy cả kho | | ✅ |

### G2. Chạy thật

| Mã | Việc | Ước lượng | TT |
|---|---|---|---|
| TL-10 | `--mode list` (toàn bộ), đối chiếu `totalItems` và `enum_all.json` | ~5 phút | ✅ |
| TL-11 | `--mode books` + `--only dang,cp,cd` PDF | ~1,5 GB + ~5 GB, vài phút | ✅ |
| TL-12 | `--mode html` (tin, tiểu sử) | ~30 phút | ✅ |
| TL-13 | `--only qppl` PDF (~28 GB). Ngưỡng dài hạn chưa biết: theo dõi 429/403 theo phút; nếu bị chặn thì giảm còn 4 req/s và chia nhiều đợt | ~20–30 phút ở 8 req/s | ✅ |
| TL-14 | Chạy `nohup`/`tmux`, theo dõi bằng `--status`; ghi giờ bắt đầu/kết thúc, số thành công / lỗi / thiếu tệp vào `PROGRESS.md` | | ✅ |

### G3. Xử lý sau crawl (TL-20 xong 2026-12-02; chạy cả kho CPU xong 2026-12-04, chưa OCR)

| Mã | Việc | Ghi chú | TT |
|---|---|---|---|
| TL-20 | `vi_corpus/tulieuvankien/records.py` + adapter ingest (khoá `tulieuvankien`, 1 bản ghi / văn bản, metadata số hiệu, ngày, loại, URL gốc; `rights_status=unknown`, ghi rõ bỏ qua robots, NS-50) và `PROFILES["tulieuvankien"]` | Theo `vi_corpus/vbpl/records.py`. Xong 2026-12-02 (NS-56): `vi_corpus/tulieuvankien/{extract,records}.py`, `scripts/tulieuvankien/extract.py`; run `tlvk_full_20261204`: 94.439 đoạn / 112,99M token | ✅ |
| TL-21 | **Sách**: `page_text(..., tcvn3_all=True)` + `tcvn3_to_unicode` (VK Đảng toàn tập không auto-detect được); gỡ số trang in đầu trang ("449 450") và header/footer lặp (`lines.py`); **kiểm trùng nội dung Mác/Ăngghen** (0 trùng tên tệp) | Đo 4 tập: 0,30–0,38 token/ký tự. `tcvn3_all` đã nối vào extract cho nhóm `books`; chưa đọc mẫu, chưa kiểm trùng | 🔶 |
| TL-22 | **PDF scan** (~90%): OCR bằng cascade VLM (`CascadePageOcr`, xem `scripts/giao_trinh/extract.py`); chú ý chữ ký số, tem, dấu đỏ, bảng, văn bản trước 2000; PDF có text layer (VGCA, Aspose.Words) lấy text thẳng | ~180k trang ≈ 8 giờ 4 GPU, **chờ GPU rảnh sau PP-04** | ☐ |
| TL-23 | **Dedup QPPL với `phap_luat`/`vbpl`** theo `dedup_ident` (số hiệu + năm + ngày); đo lại tỷ lệ trùng thật bằng `scripts/phap_luat/check_dedup.py` (con số 53% chỉ là so số hiệu với metadata HF) | Quyết định giữ phần trùng hay bỏ: K-xx mới nếu cần | ☐ |
| TL-24 | Đo lại token thật sau OCR (ước hiện tại ~125M văn bản, rất thô) và cập nhật `TULIEUVANKIEN_INSPECT.md/.html` + `PROGRESS.md`; xử lý .doc/.docx (~6% QPPL) | | ☐ |
| TL-25 | Bỏ hàng không có tệp (chỉ metadata) khỏi corpus; đẩy HF/MinIO sau khi kiểm (cần chủ dự án đồng ý như NS-47) | Đã đẩy bản CPU chưa OCR lên HF (private, config `tulieuvankien`) + MinIO `processed/tulieuvankien/cpu/` 2026-12-04 (MN-06); bản sau OCR sẽ đẩy lại. Bản ghi dựng theo mục có tệp nên hàng chỉ có metadata không vào corpus | 🔶 |

### G2b. Kết quả chạy thật (2026-12-02, 03:27–03:58 UTC, ~30 phút, `--mode all`, 8 req/s, 8 luồng)

Lệnh: `nohup uv run python scripts/tulieuvankien/crawl.py --data-root data --mode all`; log `data/logs/tlvk_nohup.log`; 14.181 request, **0 lần 429, 0 lần 403**. Raw `data/raw/tulieuvankien/` = 25 GB.

- **Danh mục**: 1.629 trang redraw, số dòng parse = `totalItems` đúng 100% (QPPL 8.495, Đảng 1.357, CP 604, chỉ đạo 320). Widget hỗn hợp 1.251/1.251 trang. `index.jsonl`: qppl 8.356, dang 1.348, cp 604, cd 320, books 439, news 2.928, bio 862, doc_extra 5 (bài trong widget hỗn hợp thuộc `he-thong-van-ban` mà bảng không có). QPPL/Đảng ít hơn tổng vì 139/9 dòng trùng URL chi tiết; tệp của các dòng trùng đã được gộp (5 URL có tệp khác nhau).
- **Sách**: 439 cuốn (257 ở 7 chuyên mục + 182 chỉ có trong widget hỗn hợp), 367 có PDF, 72 không PDF (lịch sử Đảng, biên niên).
- **Tệp**: 8.315 tệp, 26,1 GB: pdf 7.755, doc 429, docx 117, xlsx 1, 9 tệp không đuôi nhận dạng (`.bin`). 1 tệp 404 (Đảng), **3 tệp `bad_content`**: máy chủ trả trang HTML (`Object moved` / trang lỗi) cho `/upload/...pdf` (1 Đảng, 1 sách, 1 QPPL), thử lại vẫn vậy → coi là hỏng ở nguồn.
- **Tin/tiểu sử HTML**: 3.790 trang (bio 862 + news 2.928), 0 lỗi.
- **Hàng không có tệp**: QPPL **25%** (2.127/8.356, không phải 6% như ước tính mẫu), Đảng 25% (334/1.348), CP 16% (94), chỉ đạo 30% (96): ô tệp trống ngay trong bảng nguồn (đã kiểm), chỉ có metadata (TL-25).
- TL-07: chạy thử `--limit-docs 2` và `50` trên root tạm, `kill -9` giữa chừng rồi chạy lại: tiếp tục đúng, không tải lại việc đã xong.
- Chưa đo ngưỡng 429 dài hạn (cả lượt chỉ ~30 phút ở 8 req/s, sạch).

### G4. Cần chủ dự án chốt

| Mã | Câu hỏi | Đề xuất của Claude | TT |
|---|---|---|---|
| K-44 | Có giữ phần QPPL trùng `phap_luat` (~53% theo số hiệu) hay chỉ lấy phần chưa có | Lấy toàn bộ về raw, để dedup quyết định ở pipeline (không mất dữ liệu) | ☐ |
| K-45 | Có đẩy bản đã xử lý lên HF/MinIO không, `rights_status` nào, khi nguồn bỏ qua robots (NS-50) | Chỉ MinIO nội bộ cho tới khi kiểm pháp lý | ☐ |
| K-46 | Thứ tự OCR so với VJOL/VISTA (PP-04) | Sau PP-04; sách và văn bản Đảng trước QPPL | ☐ |


## H. Xử lý SEA (`sea_instruct_2602`, `sea_pile_v2`, `sea_lion_pile_v1`) qua pipeline chung trên cả kho (NS-51..NS-55, ghi 2026-12-02, code ở phiên sau)

### H0. Hiện trạng đã kiểm (không phải đoán lại)
- Code xử lý đã có: `registry.py`, `PROFILES` (`config.py`), adapter ingest `sea/reader.py`, SFT tách cặp hỏi - đáp (`knowledge.py`). **Mới chỉ chạy mẫu**: `run_10000_seed42` (cũ) và `sea_4k_it1`, `sea_4k_it2` (4.000 bản ghi, seed 7, `--embedder none`, CPU; máy không có GPU). Chưa có số token sạch thật của SEA (E-01) và chưa có run cả kho.
- Vòng 1 → 2 trên mẫu 4k (NS-51): SEA-Instruct bị loại nhầm ~1% hội thoại hợp lệ (chữ Thái / Sanskrit bị coi là `math_font_junk`, LaTeX / code bị `lang_not_allowed` hoặc `lost_diacritics`). Đã sửa bằng `SourceProfile.font_checks` (tắt cho `sea_instruct_2602`) + `allowed_langs=("vi","en")`, `QUALITY_VERSION` 9, `tests/test_quality.py`. Sau sửa: SEA-Instruct giữ 800/800; `sea_pile_v2` 1.744/1.765; `sea_lion_pile_v1` 1.582/1.721; lineage 100%. **Các thay đổi code này chưa commit** (`config.py`, `quality.py`, `tests/test_quality.py`, `scripts/draw_diagrams.py`, docs).
- Đã chốt: `too_short` của `sea_lion_pile_v1` giữ `min_words=50`, loại hết (NS-52); **không bật perplexity** Qwen3-0.6B cho SEA (NS-54: không tách được văn bản spin, CPU ~3,7 s/văn bản); lọc nội dung người lớn / thù ghét là stage `content` giữa dedup và finalize, làm sau cùng (NS-53, NS-55).
- Chưa kiểm chứng: dedup trên SEA (mẫu 4k không có cặp trùng nào, mẫu quá thưa; recall chỉ đo bằng `tests/test_dedup_recall.py`), cần chạy cả kho.

### H1. Quyết định đã chốt về cách chạy cả kho (2026-12-02, chủ dự án: "ok đồng ý")
Pipeline giữ cả lần chạy trong RAM (`list[dict]` giữa các stage, dedup vòng 1 cũng vậy), SEA ~240 GB nén nên phải chạy theo phần giống VJOL / VISTA: `--shard I/N` = N lần chạy độc lập, mỗi phần vừa RAM, chạy song song (256 CPU); dedup trong phần là vòng 1, rồi `dedup_global.py` gộp kho dấu vân tay mọi phần và `finalize` lại từng phần với `--global-verdict`.
**Cách chia phần cho SEA: mỗi file là một phần** (`sea_pile_v2` 253 parquet, `sea_lion_pile_v1` 329 jsonl.gz; `sea_instruct_2602` 12 parquet, đủ nhỏ để chạy một phần hoặc vài phần). Lý do: không phải quét trước, mỗi tiến trình chỉ đọc file của nó; dedup chéo giữa các phần đã có `dedup_global`. Số phần chạy song song (JOBS) chọn SAU khi đo thử 2-3 file (H-03).

### H2. Việc code (phiên sau)
| Mã | Việc | Ghi chú | TT |
|---|---|---|---|
| H-01 | Mở `--shard I/N` cho SEA, cắt theo file | `scripts/run_pipeline.py` (`SHARDABLE`, `parse_shard`; hiện chỉ vjol / vista / phap_luat*, băm sha256 PDF hoặc id), `vi_corpus/pipeline/ingest.py`. Phần I = một (hoặc vài) file theo chỉ số; thứ tự file cố định để chạy lại cùng phần. Tên run `_s<I>of<N>` như các nguồn khác | ☑ 2026-12-04: `shard_files` (file thứ k thuộc phần `k % N`, `ingest.py`), SEA vào `SHARDABLE`; vân tay đầu vào chỉ gồm file của phần; phần rỗng chạy sạch (`clean=0`) |
| H-02 | Chế độ lấy hết (`--take-all`) cho nguồn text SEA | Hiện `--take-all` chỉ cho nguồn sách (`chunked`) hoặc `take_all` (phap_luat*), còn SEA lấy mẫu `rows_per_file` = 250 (`ingest.py` `sample_text_source`). Phải đọc mọi dòng bằng `iter_batches` (parquet) và streaming (jsonl.gz), không nạp cả file; thêm `take_all` vào `PROFILES` của 3 khoá SEA hoặc cờ tương đương | ☑ 2026-12-04: `take_all=True` cho 3 khoá SEA, `iter_text_source` đọc hết bằng `iter_batches` / stream; `--take-all` nhận SEA |
| H-03 | Chạy thử 2-3 file mỗi bộ, đo `peak_rss_mb`, giây / file, token giữ / file | Rồi mới chọn JOBS và có gộp nhiều file / phần không. `--embedder none`, `--tokenizer hf:Qwen/Qwen3-0.6B`, `--lang-model fasttext:lid.176` đều chạy được trên CPU | ◐ 2026-12-04, phần `0/128` mỗi bộ (`h3_*_s0of128`): instruct 12 file → 1 file, 96.088 bản ghi, ~26 phút, RAM đỉnh 5,3 GB, giữ 96.009; `sea_pile_v2` 2 file, 496.547 đoạn, ~3 h, RAM đỉnh 11 GB, giữ 483.561 (loại trùng 11.088, chất lượng 1.898); `sea_lion_pile_v1` 3 file, 992.648 đoạn, ~3 h, RAM đỉnh **18,3 GB**, giữ 920.773 (`too_short` 63.404). **JOBS phải ≤ ~45** (128 x 18 GB vượt 1 TB RAM). Còn thiếu đo thêm 1-2 phần khác để lấy trung bình |
| H-04 | `make pipeline-cpu` / `pipeline-progress` / `summarize_runs.py` hỗ trợ SEA | `SOURCES="sea_pile_v2 ..."`; summary `processed/<nguồn>_full_summary.json` (lưu ý số `kept` của vjol / phap_luat trong summary hiện `None`, lấy từ parquet) | ☑ 2026-12-04: `make pipeline-cpu SOURCES="sea_pile_v2 ..."` dùng được; `summarize` lấy khoá nguồn theo tiền tố (hết `kept` None) |
| H-05 | Chốt cách tính xoá dòng lặp liên văn bản (`cross_line_clean`, `cross_line_min_docs` = 20, `cross_line_min_frac` = 1e-4) khi chạy theo phần | Hai nguồn web `sea_pile_v2`, `sea_lion_pile_v1` bật cờ này; ngưỡng tính trên số văn bản của MỘT phần nên kết quả khác khi chạy cả kho một lần; mẫu 4k xoá 0 dòng nên chưa đo được. Cần đo trên 2-3 phần thật (H-03) rồi chốt: tính trong phần, hay tính một lượt đếm dòng toàn cục | ☑ 2026-12-04 (NS-62): tắt `cross_line_clean` cho hai bộ web SEA |
| H-05a | Kết quả đo ở H-03: xoá dòng lặp liên văn bản trong phần = **0 dòng** ở cả hai bộ web (ngưỡng 44 / 93 văn bản trong một phần, `lines_flagged` 0); chỉ xoá dòng lặp trong văn bản (`sea_lion` 130 dòng). Tức là chạy theo phần thì bước này coi như tắt; cần chủ dự án chốt (H3.2): bỏ hẳn, hay một lượt đếm dòng toàn cục | | ☑ 2026-12-04 (NS-62): chọn bỏ hẳn |
| H-06 | Test: chia phần SEA theo file không bỏ sót / không trùng file; `kill -9` giữa chừng rồi chạy lại cùng lệnh làm tiếp được (quy ước repo cho bản sửa) | Dùng dữ liệu thật nhỏ trong `--data-root` tạm, không để dữ liệu thử trong repo | ☑ 2026-12-04: `tests/test_sea_shard.py` (3 test) + `kill -9` giữa `language` rồi chạy lại cùng lệnh: bỏ qua 3 stage đã có, xong `finalize` |
| H-07 | Chạy cả kho SEA: shards → `dedup_global.py` → finalize với verdict → summary; ghi số token sạch thật vào PROGRESS (E-01) | Sau H-01..H-05. Kiểm dung lượng `state/dedup_index/` trước (hàng trăm phần x kho dấu vân tay MinHash) | ☑ 2026-12-08 (NS-62, NS-64): cả 3 bộ chạy 128 phần theo file, dedup toàn cục, finalize; sau dedup `sea_instruct_2602` 1.150.205 đoạn / 1,23 tỷ token, `sea_pile_v2` 25.651.159 / 20,34 tỷ, `sea_lion_pile_v1` 100.968.653 / 70,18 tỷ; MinIO đủ, HF thiếu `sea_lion_pile_v1` (64/128 file, NS-70). Sau đó `05_dedup` / `clean.parquet` / raw SEA trên máy đã xoá (NS-77, NS-83); muốn chạy lại phải tải lại hoặc dùng `--keep-stale` |
| K-34 | **Bộ lọc nội dung người lớn / cờ bạc / thù ghét / công kích cho pipeline chung** (NS-53) | 3 tầng: từ khoá cứng (người lớn / cờ bạc, CPU, cả kho); bộ phân loại nhỏ cho thù ghét / công kích (cờ mềm lúc đầu, huấn luyện từ nhãn mô hình mạnh); LLM judge trên mẫu để đo chính xác (K-06). Mô hình tiếng Việt làm judge chưa chọn | ◐ 2026-12-08: **tầng 1 có code** (`vi_corpus/pipeline/content.py`, `configs/content/keywords.json` v1; ngưỡng chờ duyệt FW-C2, nguồn miễn FW-C3; số đo ở mục L, FW-06). Tầng 2 / 3 chưa code, chỉ có chỗ móc `content.TIERS` **[2026-12-17: tầng 1 đã chạy thật cho `fineweb2_vi`, `bkai_news`, `tmnam20_news`, `hplt2_vi` (và chạm stage ở `finewiki_vi`, `stbook`); tầng 2 / 3 (mô hình, NS-91) và lọc thù ghét / quảng cáo (NS-93, NS-94) chưa code; kế hoạch `docs/design/CONTENT_FILTER.md`]** |
| K-35 | **Stage `content` giữa dedup và finalize + chạy lại cho nguồn đã xong** (NS-55) | thêm vào `STAGES` của `runner.py` (5b, không đổi tên `06_embeddings`, `07_reduced`); sau đó chỉ `finalize` chạy lại. Mọi nguồn đã chạy full (vjol, vista, phap_luat, phap_luat_legacy, giao_trinh) chỉ chạy stage mới + finalize; `apply_verdict` chỉ đụng bản ghi `kept` nên không làm sống lại `rejected:content`; audit thêm dòng `rejected:content`; `phap_luat*` đã push HF / MinIO phải export + upload lại. **Làm sau cùng, phải xong trước xuất bản HF và CPT** | ◐ 2026-12-08: stage có code (`STAGES` thêm `content` sau `dedup`, file nhỏ `05b_content.parquet`, `make pipeline-cpu STEP=content`, audit / report có `rejected:content`, test `tests/test_content.py`; FW-C1). Vì nguồn tuyển chọn được miễn (FW-C3), vjol, vista, phap_luat*, giao_trinh, anle, tulieuvankien, FinePDFs **không đổi kết quả, không phải export / upload lại**; chỉ `sea_pile_v2`, `sea_lion_pile_v1` phải chạy content + finalize lại (`--keep-stale`, raw đã xoá) rồi giao lại. Chưa chạy cho nguồn nào **[2026-12-17: `content` đã vào `STAGES` và chạy trong các lần chạy cả kho từ `fineweb2_vi` trở đi; SEA chưa lọc lại (FW-09: hậu lọc trên parquet MinIO, NS-86)]** |

### H3. Cần chủ dự án chốt khi tới bước đó
1. Số phần song song và có gộp nhiều file / phần không (sau H-03).
2. Cách tính xoá dòng lặp liên văn bản khi chạy theo phần (H-05).
3. Mô hình tiếng Việt dùng làm judge cho K-34 tầng 3.
4. Spam / văn bản spin của mC4 còn lại sau lọc (~vài % theo mẫu 4k): chấp nhận cho tới K-34 hay thêm bước riêng.

## I. Xử lý FinePDFs (`finepdfs_edu_vi`, `finepdfs_vi`) qua pipeline chung (FP, NS-59, ghi 2026-12-03)

Thiết kế: `docs/design/FinePDFs.md` (mục 13 = code đã viết và số đo thật). Raw đã tải (NS-25).

### I1. Đã làm (2026-12-03)

| Mã | Việc | Trạng thái |
|---|---|---|
| FP-01 | F0 `check_raw.py`: số dòng, schema, cột điểm rỗng, độ lệch `page_ends`, Edu ⊂ đầy đủ, id lặp | ✅ chạy thật (1 phút) |
| FP-02 | F1 adapter `vi_corpus/finepdfs/{layout,pages,records}.py`, registry, `PROFILES`, `SOURCE_PRIORITY` 6, `--shard` theo row group, fingerprint không đổi cho nguồn khác | ✅ test + chạy thật trên Edu |
| FP-03 | F2 `catalog`, `sample`, `label` (4 server vLLM), `measure`, `features` (4 GPU), `train`, `score`, `adjudicate`, `select` + `gpu_pool.py` + `vllm_fleet.py` | ✅ code + test tổng hợp; chạy thật trên 4 GPU: `gpucheck`, `catalog`, `features`, và cả chuỗi `sample → label (Qwen3-8B) → measure → train → score → adjudicate → select` trên catalog thử 23.156 văn bản (số đo ở `FinePDFs.md` 13.4) |
| FP-04 | Test: `tests/test_finepdfs_{pages,records,gpu_pool,topic}.py` (không cần mạng / GPU) | ✅ |

### I2. Việc tiếp theo (cần chạy trên server)

| Mã | Việc | Ghi chú |
|---|---|---|
| FP-10 | F3a: chạy mẫu Edu 10.000 đoạn, đọc `report.html`, chỉnh ngưỡng (`min_words`, `min_lang_score`, `keep_table_cells`), kiểm bảng markdown / LaTeX của rolmOCR | Mẫu 3.000 đoạn đã chạy được (giữ 97%), chưa đọc tay |
| FP-11 | F4 cho Edu: `make pipeline-cpu SOURCES=finepdfs_edu_vi` (không chờ F2) rồi dedup vòng 2 chung | `SHARDS=128` cho 1-2 row group mỗi phần **[☑ xong 2026-12-04..07 (NS-64..NS-68): `finepdfs_edu_vi` 128 phần, 1.259.439 đoạn / 1,34 tỷ token; giao MinIO, không lên HF (NS-70)]** |
| FP-12 | F2 thật: `catalog` (cả kho, ~vài phút CPU) -> `sample` -> `label` (cần tải Qwen3-8B 16 GB) -> `measure` -> **cổng go/no-go** | cần chủ dự án quyết nếu phần thêm < 0,3 tỷ token **[☑ xong: catalog, sample, label (4 vLLM), measure; cổng go/no-go qua (NS-60, NS-69)]** |
| FP-13 | Gán nhãn tay ~200 mẫu (`hand_labels.csv`) để biết LLM đúng đến đâu; nếu thấp thì Qwen3-30B-A3B (`--model ... --gpus-per-server 2`) | NS-26 **[☑ xong: nhãn tay 100 mẫu (NS-69); Qwen3-30B-A3B adjudication đạt tiêu chí NS-60; chủ dự án duyệt bộ lọc 2026-12-08 (NS-78)]** |
| FP-14 | `features` cả kho (~40 phút ước trên 4 GPU) -> `train` -> `score` -> `adjudicate` -> `select`, rồi F4 cho `finepdfs_vi` | **[☑ xong: `finepdfs_vi` 73.745 tài liệu chọn -> 544.879 đoạn / 585M token; giao MinIO. Sau đó NS-92 đảo NS-18 / NS-20: FinePDFs lấy cả bộ, phần lọc chủ đề không còn là điều kiện; chưa chạy lại phần ngoài tập chọn]** |
| FP-15 | Stage `content` (NS-53/55, chưa code) và quét contamination áp cho FinePDFs; `topic` đã nằm trong meta để cắt sau (tôn giáo, biểu mẫu) | |

### I3. Cần chủ dự án chốt

| Mã | Câu hỏi | Mặc định của Claude |
|---|---|---|
| FP-K1 | Giữ trang nhãn `unknown` (quá ngắn để nhận diện)? | giữ (stage language chấm lại theo đoạn) |
| FP-K2 | `SOURCE_PRIORITY` của FinePDFs | 6 (thấp nhất, sau `tulieuvankien`) |
| FP-K3 | Mục tiêu precision 0,85 (giáo dục) / 0,75 (nghiên cứu) và vùng xám 5% (NS-29) | giữ như thiết kế, chỉnh theo số đo |

### I4. Vòng lặp mẫu → kiểm → chỉnh → chạy lại cho FinePDFs (chủ dự án chốt 2026-12-03, NS-60; **vòng A xong, vòng B dừng sau 5 vòng; 2026-12-04 chủ dự án chọn hướng (b): thử mô hình LLM lớn hơn, làm ở phiên khác, xem FP-B2 bên dưới**)

Chủ dự án: "ok đồng ý" với đề xuất dưới đây; tiêu chí dừng Claude được tinh chỉnh khi làm nhưng **phải hỏi lại chủ dự án trước khi đổi**; nhãn tay do **Claude** gán; tối đa **5 vòng mỗi loại** rồi báo lại.

**Vòng A: pipeline chung trên Edu (CPU)**
1. Chạy mẫu `finepdfs_edu_vi` 10.000 đoạn, mở `report.html`.
2. Đọc tay ~60-100 đoạn, phân theo `extractor` (docling / rolmOCR) và theo mã lý do (`garbled_font`, `repetitive`, `low_lang_score`, `mixed_language`). Tìm: bảng markdown / LaTeX của rolmOCR bị phá, tiêu đề chạy còn sót hoặc bị xoá nhầm, đoạn bị loại oan.
3. Sửa ngưỡng hoặc code (`vi_corpus/finepdfs/pages.py`, `PROFILES`), chạy lại.
4. **Dừng khi** một vòng đọc tay không còn lỗi hệ thống mới: >= 95% đoạn giữ lại đọc được, đoạn bị loại đa số là rác thật.

**Vòng B: bộ lọc chủ đề (GPU), làm TRƯỚC khi chạy `features` toàn bộ** (sửa prompt sau đó phải gán nhãn lại)
1. `catalog` đủ cả hai bộ, `sample`, `label` 15.000 mẫu eval (Qwen3-8B, 4 GPU).
2. Claude đọc và gán nhãn tay ~200 trích đoạn phân tầng theo nhãn LLM (`hand_labels.csv`), đo độ khớp với LLM, liệt kê các kiểu nhầm.
3. Sửa prompt (nâng `PROMPT_VERSION` trong `topic_labels.py`), gán lại đúng 200 mẫu đó (< 1 phút, chưa kể ~2 phút khởi động server). Vẫn thấp thì thử Qwen3-30B-A3B (`--model Qwen/Qwen3-30B-A3B --gpus-per-server 2`).
4. **Dừng khi** độ khớp giữ-vs-bỏ giữa LLM và nhãn tay >= 90% và precision nhóm giáo dục >= 85%, nghiên cứu >= 75% (NS-29).
5. Sau đó mới `measure` (cổng go/no-go, mục 5.7, cần chủ dự án quyết nếu dưới 0,3 tỷ token), rồi `features` (~40 phút), `train`, `score`, `adjudicate`, `select`.

**Cần để ý khi làm** (từ lần chạy thử 2026-12-03): nhóm giữ ra ~21% trên catalog thử so với giả định thiết kế ~6-8% (kiểm prompt có quá dễ dãi với `giao_duc` không, hoặc giả định sai); ca nhầm đã thấy: thông báo của tạp chí bị xếp `nghien_cuu`; lần khởi động vLLM lạnh đầu mất ~10 phút. Mỗi vòng ghi kết quả vào mục này (số đo, lỗi tìm được, đã sửa gì).

#### Việc làm tiếp cho vòng B (chủ dự án chốt 2026-12-04, NS-63)

| Mã | Việc | Ghi chú | TT |
|---|---|---|---|
| FP-B2 | **Thử mô hình gán nhãn lớn hơn** thay Qwen3-8B: `Qwen/Qwen3-30B-A3B` (`--model Qwen/Qwen3-30B-A3B --gpus-per-server 2`), gán lại đúng ~200 mẫu nhãn tay (`hand_labels.csv`) rồi đo lại độ khớp. Đạt (giữ-vs-bỏ >= 90%, `giao_duc` >= 85%, `nghien_cuu` >= 75%) thì gán lại 15.000 mẫu eval và đi tiếp `measure` -> `features` -> `train` -> `score` -> `adjudicate` -> `select`. Hiện số đo cuối với 8B: 86% / 83% / 75% | Phiên khác làm; cần 4 GPU rảnh (PP-04 đang chiếm GPU cho VJOL / VISTA) | **[☑ 2026-12-17: đã làm (Qwen3-30B-A3B + prompt v7, NS-69), không còn mở]** |
| FP-B3 | Định nghĩa nhóm đã chốt: khung chương trình đào tạo / đề cương môn học tính là `giao_duc`; văn bản hành chính của trường, danh sách, lịch, tin **không** tính. Ghi vào prompt và `hand_labels.csv` | Chủ dự án xác nhận 2026-12-04 | ✅ |

#### Kết quả thực hiện NS-60 (2026-12-03, Claude)

**Vòng A (pipeline chung trên Edu 10.000 đoạn): ĐẠT sau 2 lần sửa** (`finepdfs_edu_10k_a1` -> `a3`).
- Lần 1 đọc tay ~80 đoạn: giữ 9.474. Lỗi hệ thống tìm được: (1) font cũ VNI/VISCII ("löôïng phieàn", "Nhö naøy") lọt vào bản giữ, 90 đoạn / 10.000; (2) `ñ` thay `đ` ("ñược", "ñịnh") bị giữ nguyên; (3) `math_font_junk` loại nhầm sách Việt có trích Ả Rập / Thái (1 sách Hồi giáo chiếm 81/94 đoạn bị loại); (4) `lost_letters` loại nhầm nhãn danh sách "b- Trình bày" (4/10 đoạn bị cờ; chưa sửa vì chỉ ~0,05% đoạn và detector dùng chung, đổi sẽ đổi vân tay nguồn khác).
- Đã sửa: `vi_corpus/finepdfs/pages.py` bỏ nguyên trang VNI (`is_vni_page`: ö ï ø å >= 0,5% chữ cái và >= 5 chữ) và sửa ñ -> đ khi trang rõ là tiếng Việt, không có dấu Pali (`fix_enye`), `RECORDS_VERSION` 2; `SourceProfile.junk_min_share` (FinePDFs 0,15) + số đo `junk_share` trong quality (mặc định 0, nguồn khác không đổi vân tay). Test thêm: `tests/test_finepdfs_pages.py::test_fp_a_vni_va_enye`.
- Kết quả `a3`: giữ 9.619 / 10.000 (96,2%); đọc tay 40 đoạn giữ ngẫu nhiên: 38 đọc được (2 là công thức vật lý docling vỡ dòng, bảng thống kê song ngữ); đoạn bị loại đa số là rác thật (công thức vỡ, font hỏng, ngoại ngữ, bảng số). Nay hết lỗi hệ thống mới.

**Vòng B (bộ lọc chủ đề): CHƯA ĐẠT sau 5 vòng, dừng và báo lại.**
- `catalog` đủ cả hai bộ (1.361.390 văn bản, 1m52s), `sample`, `label` bằng Qwen3-8B (15.000 + 3.000 + 500, ~26 văn bản/giây trên 4 GPU), `measure`: cổng go/no-go **GO** (thêm ~1,42 tỷ token HF so với ngưỡng 0,3 tỷ).
- Claude gán tay 200 mẫu (phân tầng 40 / nhãn LLM, `hand_labels.csv`; định nghĩa của Claude: `giao_duc` = nội dung dạy-học kể cả khung chương trình / đề cương môn, KHÔNG gồm văn bản hành chính trường học, danh sách, lịch, tin; `nghien_cuu` = bài / báo cáo học thuật, KHÔNG gồm văn bản nói về hoạt động nghiên cứu). Prompt v1 (cũ): khớp giữ-vs-bỏ 79%, precision `giao_duc` 35%, `nghien_cuu` 63% (giữ ~19% mẫu, vì LLM xếp mọi tài liệu của trường vào `giao_duc`).
- Sửa prompt v2..v6 (`PROMPT_VERSION` 6); `scripts/finepdfs/hand_eval.py` đo lại phiếu nhãn tay trong vài chục giây trên server vLLM dựng sẵn. Qwen3-30B-A3B (TP2) thử ở v3: không tốt hơn 8B, bỏ. Trên 200 mẫu đã dùng để chỉnh: v5/v6 giữ-vs-bỏ 97,5%, `giao_duc` 94%, `nghien_cuu` 89%.
- **Tập kiểm độc lập** (100 mẫu mới, `hand_labels_heldout.csv`, 30 `giao_duc` + 30 `nghien_cuu` + 40 khác theo nhãn v5): v5 chỉ đạt precision 70% / 63% (overfit); v6 (đã chỉnh thêm sau khi xem tập này nên cũng không còn độc lập hoàn toàn): `giao_duc` 83%, `nghien_cuu` 75%, giữ-vs-bỏ 86% (không trọng số theo tỉ lệ nền). Sát nhưng chưa vượt `giao_duc` >= 85% và độ khớp >= 90%.
- Đã gán lại 18.500 mẫu bằng prompt **v5** (không phải v6): tỉ lệ giữ giảm từ 19,4% xuống 11,6% (v1 -> v5; thiết kế giả định 6-8%). Nhãn v1 cũ ở `labels_prompt_v1/`. Cần gán lại bằng v6 nếu chốt v6.
- Chưa chạy: `features`, `train`, `score`, `adjudicate`, `select`, F4 (`make pipeline-cpu`) cho Edu / `finepdfs_vi`.

## J. Cấu trúc lại MinIO `datacrawl` theo `raw/` + `processed/` và đẩy phần còn thiếu (ghi 2026-12-04, chủ dự án yêu cầu; **cấu trúc lại XONG 2026-12-04/05, còn việc đẩy phần thiếu MN-05..MN-07**)

### J0. Quy ước đích (chủ dự án chốt 2026-12-04; cũng ghi trong `CLAUDE.md` mục "Storage layout")

- `raw/<nguồn>/` = dữ liệu thô của mọi nguồn, tên thư mục giống `data/raw/` cục bộ (`raw/vjol`, `raw/vista`, `raw/anle`, `raw/sea_vi`, `raw/stbook`...).
- `processed/<nguồn>/cpu/` và `processed/<nguồn>/gpu/` khi nguồn có cả hai bản; nguồn không chia thì `processed/<nguồn>/`.
- Hugging Face chỉ chứa bản đã xử lý bằng CPU, không chứa raw; mỗi lần đẩy kèm một `README_<nguồn>.md` (vẽ pipeline + mô tả cách xử lý).
- Bucket `datacrawl` còn các thư mục không phải của repo này (`datasets/`, `iknown/`, `test/`): không đụng.

### J1. Hiện trạng đã kiểm trước khi di chuyển (rclone, `source /home/jovyan/dinh/minio.env`)

| Đường dẫn cũ | Nội dung | Đích |
|---|---|---|
| `vjol.info.vn/` | PDF thô VJOL `<năm>/` + `metadata/*.jsonl` | `raw/vjol/` |
| `sti.vista.gov.vn/` | PDF thô VISTA `<năm>/`, `unknown/`, `metadata/` (~234 GB) | `raw/vista/` |
| `transfer/raw/sea_vi/` | SEA tải về (1.788 object, 225 GiB) | `raw/sea_vi/` |
| `transfer/raw/stbook/` (+ `crawl.log`) | PDF stbook (715 object, 92,7 GiB) | `raw/stbook/` |
| `vbpl/{export,merged,dedup_global,runs,summary}` | bản CPU đã xử lý `phap_luat` + `phap_luat_legacy` (NS-47, V-45; 289 object, 3,25 GiB) | `processed/phap_luat/cpu/` |
| `giao_trinh/train-00000-of-00001.parquet` | 38.618 chunk giáo trình đã xử lý bằng CPU (GT-10) | `processed/giao_trinh/cpu/` |
| `vi-corpus/pdf_text_layer/{vjol,vista,manifest.jsonl}` | PDF 2 lớp gom bằng `scripts/collect_text_layer_pdfs.py` | `processed/pdf_text_layer/` (dùng chung 2 nguồn, không tách) |
| `transfer/{processed,interim,state,logs}` | rác thử tháng 10 (bakeoff, mẫu 10k, OCR cũ, log) | `archive/transfer_2026-10/` |

**Không thấy dữ liệu VJOL đã chạy GPU đầy đủ trên MinIO**: `vjol.info.vn/` chỉ có PDF thô + metadata, không có parquet đã xử lý. Chỉ có kết quả CPU của `phap_luat*` và `giao_trinh`. Chưa có `stbook`, `vjol`, `vista`, `anle`, `sea_*`, `tulieuvankien`, `finepdfs_*` đã xử lý.

### J2. Chuyện đã xảy ra khi di chuyển (2026-12-04 ~03:57–04:12 UTC)

Chạy 11 lệnh `rclone move minio:datacrawl/<cũ> minio:datacrawl/<đích>` song song (server-side copy rồi xoá nguồn). Giữa chừng MinIO bắt đầu trả `403` (HeadObject / CopyObject) và `504`, rồi **mọi lệnh liệt kê (`rclone lsd`, `lsf`) đều `AccessDenied` kể cả cấp bucket**. Nguyên nhân chưa rõ (nghi quá tải do 11 lệnh song song + 16 transfers, hoặc khoá bị chặn / hết hạn). Đã dừng, không thử lại dồn dập.

- rclone chỉ xoá nguồn sau khi copy thành công, nên **chưa mất dữ liệu nào**; trạng thái là *lẫn lộn*: một số file đã ở đích (và đã xoá ở nguồn), một số có ở cả hai nơi, phần lớn còn ở nguồn. Số file đã chuyển thành công theo log: giao_trinh 1/1 (xong), vbpl 36/289, sea_vi 17/1788, stbook 12/715, vjol 3, vista 3, pdf_text_layer 1, `transfer/{processed,interim,state,logs}` 32 / 25 / 49 / 23 (logs xong).
- Log nằm ở thư mục scratchpad của phiên (có thể mất); không cần để mà tiếp tục, vì `rclone move` chạy lại là idempotent.

### J2b. Lần chạy lại nối tiếp (2026-12-04 07:15–08:20 UTC, `--transfers 4`)

Khoá còn dùng được (liệt kê được). `vbpl` -> `processed/phap_luat/cpu` (exit 0, xong) và `giao_trinh` -> `processed/giao_trinh/cpu` (exit 0, xong). Bước `vi-corpus/pdf_text_layer` (10.012 file, 6,7 GiB) chạy hơn 1 giờ chỉ xoá nguồn được 57 file: 23.502 lần `HeadObject` 403 trên object nguồn, 23.638 lần "Failed to copy", sau đó cả `rclone lsl` một file cũng treo (MinIO quá tải / chặn). Đã dừng thủ công, **các bước sau (`transfer/*`, `stbook`, `sea_vi`, `vjol`, `vista`) chưa chạy**. Kết luận: 403 trên HeadObject/CopyObject xảy ra theo object, retry chỉ làm nặng thêm; server-side copy hàng loạt không đáng tin trên MinIO này. Hướng thử ở MN-02: kiểm 1 object (`rclone lsl`, `cat`, `copyto`) để biết 403 là chính sách theo object hay do giới hạn tốc độ; nếu theo object thì hỏi quản trị MinIO, nếu giới hạn tốc độ thì chạy `--tpslimit 5 --transfers 2`.

### J2c. Chuyển xong (2026-12-04 11:40 - 23:20 UTC)

Cấu trúc mới đã đủ: `datacrawl/` chỉ còn `raw/ processed/ archive/` + `datasets/ iknown/ test/`; các prefix cũ đã hết. `raw/{sea_vi,stbook,vista,vjol}`, `processed/{phap_luat/cpu,giao_trinh/cpu,pdf_text_layer}`, `archive/transfer_2026-10/{processed,interim,state,logs}` (`processed/{anle,tulieuvankien,sea_instruct_2602}` do phiên khác đẩy theo cùng quy ước). Cách làm được: `scripts/minio/move_prefix.py` (boto3 `copy_object` không HEAD, trang liệt kê <= 200 key, xoá theo lô kèm `Content-MD5`; chỉ xoá file server xác nhận đã copy). rclone server-side copy: 403 ở HeadObject; liệt kê 1.000 key/trang: 504.

Đối chiếu: `raw/stbook` (716 object = 715 + `crawl.log`), `raw/sea_vi` (1.788), `processed/phap_luat/cpu` (289), `processed/giao_trinh/cpu` (1): số object và byte khớp số đo trước khi chuyển. VJOL / VISTA không đo được tổng trước khi chuyển: so mẫu với `data/raw/` theo tên + cỡ, khớp 100% ở `vista/{2003,metadata,unknown}`, `vjol/{2012,2016,metadata}`; khớp số file ở `vista/{2003,2005,2008}`, `vjol/{1999,2000,2010,2016}`. **Chưa đối chiếu cả kho** (liệt kê rất chậm).

### J3. Việc làm ở phiên sau (theo thứ tự)

| Mã | Việc | TT |
|---|---|---|
| MN-01 | Tìm nguyên nhân 403: `rclone lsd minio:datacrawl` còn lỗi không, khoá trong `/home/jovyan/dinh/minio.env` còn hiệu lực không (hỏi chủ dự án / quản trị MinIO nếu bị chặn) | ☑ 403/504 do rclone + tải của MinIO, khoá vẫn tốt (J2c) |
| MN-02 | Chạy lại từng lệnh **nối tiếp, `--transfers 4 --checkers 8`**, bắt đầu từ cái nhỏ: `vbpl` -> `processed/phap_luat/cpu`, `transfer/{processed,interim,state}` -> `archive/transfer_2026-10/`, `vi-corpus/pdf_text_layer` -> `processed/pdf_text_layer`, rồi `vjol.info.vn` -> `raw/vjol`, `sti.vista.gov.vn` -> `raw/vista`, `transfer/raw/stbook` -> `raw/stbook` (+ `crawl.log`), `transfer/raw/sea_vi` -> `raw/sea_vi`. `rclone move` bỏ qua file đã copy giống hệt (chỉ xoá nguồn). Nếu server-side copy cứ lỗi thì dùng `rclone copy` rồi `rclone check` rồi mới `rclone delete` nguồn | ☑ bằng `scripts/minio/move_prefix.py` (J2c) |
| MN-03 | Sau khi xong: `rclone lsf minio:datacrawl --max-depth 1` phải còn `raw/ processed/ archive/` + 3 thư mục không phải của repo; không còn `vjol.info.vn/ sti.vista.gov.vn/ vbpl/ giao_trinh/ vi-corpus/ transfer/` | ☑ 2026-12-05 |
| MN-04 | **Sau MN-03** sửa đường dẫn MinIO trong tài liệu / code: `CLAUDE.md` (bảng VISTA, mục VJOL/VISTA/phap_luat), `docs/sources/VISTA.md`, `docs/design/VISTA.md`, `docs/project/SERVER_TASK.md` (S-23, VISTA), `vi_corpus/vista/layout.py`, `vi_corpus/common/registry.py`, `scripts/collect_text_layer_pdfs.py` (đầu ra), `TASKS.md` V-45 (`datacrawl/vbpl/` -> `datacrawl/processed/phap_luat/cpu/`). Chưa sửa vì dữ liệu chưa chuyển xong | ☑ 2026-12-05 (DECISION_LOG / PROGRESS giữ đường dẫn cũ vì là lịch sử) |
| MN-05 | (tuỳ chọn) đối chiếu cả kho `raw/vjol`, `raw/vista` với `data/raw/` theo tên + cỡ. Đẩy phần còn thiếu lên `raw/`: `raw/anle/` (1.844 PDF + `documents-*.parquet`), `raw/tulieuvankien/` (26,1 GB + `index.jsonl`; chờ K-45 vì robots), `raw/giao_trinh/` (rclone Drive, quyền chưa rõ: hỏi trước), `raw/vbpl/` (to; chỉ khi chủ dự án yêu cầu), `raw/phap_luat/`, `raw/finepdfs_*` (có thể tải lại từ HF, ưu tiên thấp) | ◐ 2026-12-06 (chủ dự án: chưa có giấy phép vẫn đẩy): đã đẩy `raw/{anle (1.847 file), giao_trinh (1.692), phap_luat, phap_luat_legacy, finepdfs_edu_vi, finepdfs_vi}`, số file khớp local. Cũng đã đẩy `raw/tulieuvankien` (24,45 GiB) và `raw/vbpl` (22,38 GiB), rclone báo thành công sau vài lần thử lại (403 HeadObject là nhiễu quen). Chưa đối chiếu số object trên MinIO (liệt kê quá chậm) và cả kho vjol/vista |
| MN-06 | Đẩy bản đã xử lý vào `processed/<nguồn>/cpu/` (parquet chunk, `cpt_segments`, `verdict`, `report`) cho: `anle` (K-42), `giao_trinh` (đã có parquet; thêm `cpt_segments`, report), `stbook`, `vjol`, `vista` (sau `make pipeline-cpu`), `sea_*` (sau H), `tulieuvankien` (TL-20+), `finepdfs_*`. Bản GPU (`processed/<nguồn>/gpu/`): `vjol` khi GPU OCR xong (PP-04), `stbook` / `giao_trinh` (OCR cascade đã chạy GPU, cần đẩy `interim/*_ocr` hoặc parquet sau OCR), `anle` (141 doc chờ OCR) | ◐ 2026-12-06: đã đẩy `processed/vjol/cpu/` (128 file, 1,09 GiB) và `processed/vista/cpu/` (128 file, 235 MiB) bằng `export_pipeline.py --minio` (HF đã có sẵn). Chưa: `sea_pile_v2`, `sea_lion_pile_v1`, `finepdfs_*` (xong dedup từng phần, chờ global dedup quy mô lớn + finalize), `stbook` (chưa chạy pipeline), bản GPU. đã xoá `cpt_segments` + `knowledge_units` khỏi `processed/tulieuvankien/cpu/` (chủ dự án xác nhận 2026-12-06), còn `clean.parquet` **[Cập nhật 2026-12-17: đã đẩy thêm `processed/` của `sea_*` (3 bộ, đủ), `finepdfs_edu_vi`, `finepdfs_vi`, `stbook` (16 file), `finewiki_vi` (32), `fineweb2_vi` (256), `bkai_news`, `tmnam20_news`, `hplt2_vi` (1.000 file + `interim/hplt2_vi/`), `anle`, `tulieuvankien`, `phap_luat*`, `giao_trinh`; `medical_vi` ở nhánh `medical_vi`. Chưa: bản GPU (VJOL / VISTA sau OCR), `giao_trinh_bo_sung_v1` (chưa có trên MinIO, NS-105)]** |
| MN-07 | Cập nhật `scripts/hf/upload_phap_luat.py`, `scripts/hf/export_phap_luat.py` và viết mẫu chung cho các nguồn khác theo quy ước HF (chỉ CPU, không raw, kèm `README_<nguồn>.md`); kiểm `docs/sources/read_me/README_vbpl.md` đã vẽ pipeline chưa | ☐ |

## K. `finewiki_vi` từ FineWiki (WK, NS-75, ghi 2026-12-08, **chạy cả kho xong 2026-12-10, giao MinIO**)

Số đo và ví dụ: `docs/sources/WIKI_SO_SANH.md` (do agent con đo trên cả hai bộ, bằng regex / so chuỗi nên là xấp xỉ).

### K0. Ghi chú đã có (gom 2026-12-08 từ `WIKI_SO_SANH.md`, `WIKI_FINEWEB_LUANVAN.md` mục 1, NS-71, NS-75)

- Bộ: `HuggingFaceFW/finewiki`, `data/viwiki/`, snapshot HTML 2025-08, revision ghim `8bd13e72e6a002407649b3e898535f42ceb1aeb9`. Giấy phép theo card: CC BY-SA 4.0 + GFDL → `rights_status=open`. Bỏ `wikimedia/wikipedia` (mất chữ do bản mẫu và công thức, NS-75); không tự parse dump `viwiki-20261201` (công lớn, lặp lỗi của bản wikimedia).
- Cột: `text, id, page_id, title, url, date_modified, wikidata_id, wikitext, infoboxes, has_math, version, bytes_html, ...`. Infobox **không** nằm trong `text` (cột `infoboxes` có cấu trúc, 1,19 triệu bài; chưa dùng).
- Cỡ: 1.279.087 dòng, 1.275.846 bài khác nhau, ~488,8 triệu token Qwen3 (478,0 không tính dòng tiêu đề); trung bình 383, trung vị 55 token. Bảng markdown ~130 triệu token (27%); bỏ bảng còn ~360 triệu token văn xuôi.
- Bài sơ khai theo khuôn ("là một loài / chi / xã..."): ~77,6% bài nhưng 14,4% token; câu đầu cùng khuôn với ≥ 1.000 bài khác: 65,6% bài, 8,9% token. Lo: dedup mờ gộp nhầm bài khuôn chỉ khác tên và số (WK-08).
- Bài cụt (chỉ còn đoạn mở đầu, `wikitext` vẫn đủ mục): 3,0% trong 165.008 bài có mục dài thiếu ≥ 1 mục, 1,4% thiếu hết (heuristic, chưa rà tay; nguyên nhân chưa biết; ví dụ "Ikan bakar", "Thái Lý Phật").
- Rác còn sót: `[n]` 33.729 bài (206.753 lần), số trang `:96` sau câu ~1.000 bài, `Bản mẫu:X` ~2.560 bài, tiêu đề mục rỗng 58.047 bài, dòng bảng lặp một giá trị 27.705 dòng, 1.713 `page_id` lặp (thừa 3.241 dòng, 11,7 triệu token).
- Chưa đo: trùng `finewiki_vi` với SEA-PILE (nhiều khả năng đáng kể), độ đúng số trong bảng / LaTeX, vì sao ~6.400 bài còn tồn tại mà FineWiki thiếu.
- Tải (WK-01): `DatasetSpec("finewiki_vi")` trong `OTHER_DATASETS` có trường mới `revision` (downloader dùng mã ghim thay vì commit mới nhất), lệnh `uv run --no-sync python scripts/finewiki/download.py --data-root data --verify-sha256`, log `data/logs/download_wiki_vi.out`.

### K1. Việc code

| Mã | Việc | Lưu ý | TT |
|---|---|---|---|
| WK-01 | Tải `HuggingFaceFW/finewiki`, `data/viwiki/` (2 file, ~2,2 GB) về `raw/finewiki_vi/`, **ghim revision `8bd13e72e6a002407649b3e898535f42ceb1aeb9`** | Thêm `DatasetSpec` vào `OTHER_DATASETS` + `scripts/finewiki/download.py` như `scripts/fineweb2/download.py`; downloader hiện lấy revision mới nhất nên cần thêm cách ghim | ☑ 2026-12-08: thêm `DatasetSpec.revision`, `scripts/finewiki/download.py`; tải 2 file về `data/raw/finewiki_vi/` |
| WK-02 | Khoá `finewiki_vi` trong `registry.py`, adapter ingest, `PROFILES`, `ON_DEMAND_PROFILES`, `SOURCE_PRIORITY` | `rights_status=open`; giữ `page_id`, `title`, `url`, `date_modified`, `version`, `wikidata_id` trong `meta` | ☑ 2026-12-08 (chưa commit): khoá `finewiki_vi` `fmt="finewiki"`, `vi_corpus/finewiki/records.py` (đọc theo row group, chỉ cột cần), hồ sơ + ưu tiên 0 chờ duyệt (DECISION_LOG WK-C1, WK-C2); `run_pipeline.py` cho `--shard`; meta thêm `has_math`, `finewiki_id` |
| WK-03 | Giữ **một dòng cho mỗi `page_id`** (`version` lớn nhất) | 1.713 `page_id` lặp, thừa 3.241 dòng, ~11,7 triệu token | ☑ 2026-12-08: `winner_rows` chọn trên cả kho trước khi chia phần; hoà `version` (5 lần) giữ dòng đứng trước (file, số dòng) (WK-C3) |
| WK-04 | **Phát hiện bài cụt** (chỉ còn đoạn mở đầu): mục có đoạn văn trong cột `wikitext` mà không có trong `text` | ~0,5–3% số bài có mục dài; nguyên nhân chưa biết; con số 3% chưa rà tay. Xem WK-Q1 | ☑ 2026-12-08: `vi_corpus/finewiki/truncation.py` (đoạn ≥ 200 ký tự, 5 cụm 6 từ), theo đề xuất WK-Q1 chỉ gắn cờ `meta.truncated`. Mẫu 30k: 97 bài cụt / 3.641 bài có mục dài (2,7%), 56 thiếu hết; chạy thử 10k: 25 / 1.197 (2,1%). Rà tay: Ikan bakar, Thái Lý Phật, Pixel 6 đúng; Hà Nội, Dòng điện không báo nhầm |
| WK-05 | Làm sạch: xoá `[n]`, `:số trang` sau dấu câu, dòng `Bản mẫu:...`, `{{#coordinates:}}`, tiêu đề mục rỗng, mục tham khảo còn sót; `\xa0` → khoảng trắng | `[n]` ở ~2,6% bài; tiêu đề rỗng 4,5% | ☑ 2026-12-08: `vi_corpus/finewiki/clean.py` (`CLEAN_VERSION` 4, vào vân tay ingest). Thêm: lỗi CS1 / Lua, thẻ HTML, `[en]` liên wiki, dòng `↑` thư mục (giữ ghi chú lời, WK-C4). Không xoá `[a]` và `Bản mẫu:X` giữa câu (WK-C5). Lỗ số liệu ("dân số người.") chỉ đếm (`value_holes`, 22/10.000 bài) |
| WK-06 | Đổi `{\displaystyle ...}` thành `$...$`; kiểm stage quality không coi `}}` của LaTeX là rác | 3.392 bài có `has_math` | ☑ 2026-12-08: `$...$` / `$$...$$`, ngoặc không cân thì để nguyên; quality đã bỏ qua `$..$` (`spans.strip_math_code`), không cần ngoại lệ (test) |
| WK-07 | Bảng markdown: bỏ khoảng trắng đệm cột, gộp ô lặp; bật `keep_table_cells` | bảng ~130 triệu token, riêng khoảng trắng đệm ~17 triệu. Xem WK-Q2 | ☑ 2026-12-08: bỏ đệm, rút dòng kẻ, dòng mọi ô giống nhau (có chữ) giữ ô đầu, bỏ dòng mọi ô rỗng (cây `{{clade}}`) (WK-C6); `keep_table_cells=True` |
| WK-08 | **Chạy thử 10.000 bài trước khi đặt ngưỡng**: quality loại bao nhiêu bài ngắn / nhiều bảng; dedup mờ có gộp nhầm bài khuôn chỉ khác tên và số không | ~58% bài dưới 50 token thân bài (chỉ ~5,6% số token). Xem WK-Q3 | ☑ 2026-12-08, run `wiki_vi_trial10k` (`--until dedup --no-dedup-index`): số đo ở K3 bên dưới. Tắt `font_checks` / `garbled_check` cho wiki (báo nhầm trên chữ Ả Rập, tên Séc; WK-C2) |
| WK-09 | Chạy cả kho, đo trùng với SEA-PILE qua dedup toàn cục, README nguồn, đẩy HF + MinIO | trùng với SEA chưa đo. Lệnh đề xuất: `make pipeline-cpu ROOT=data SOURCES="finewiki_vi" SHARDS=32 JOBS=32` (chia theo row group, 1.280 row group), WK-C1..WK-C6 và WK-Q1..WK-Q3 đã chốt (NS-80), sửa dedup bài khuôn đã xong (WK-10) | ◐ 2026-12-17: **chạy cả kho xong** (WK-C7..WK-C9 đã duyệt, NS-85 / NS-86): `finewiki_vi_full`, 32 phần, có stage `content`, dedup toàn cục + finalize: 1.434.575 đoạn, giữ **1.432.196 đoạn / 458,29M token** (loại 2.135 chất lượng, 244 trùng); giao MinIO `processed/finewiki_vi/cpu/` (32 file) + `raw/finewiki_vi/` khớp từng byte (NS-96). **Chưa**: đẩy HF (kho private hết dung lượng, NS-70), README nguồn, đo số đoạn SEA bị đổi verdict vì finewiki ưu tiên 0 (chưa có số) |
| WK-10 | **Sửa dedup mờ gộp nhầm bài khuôn** (NS-80) | Đo 1/8 kho (159.500 bài, MinHash 0,8): 560 bài gộp thành 167 họ (loại 393); 554 / 560 bài < 100 từ; đọc 25 họ: cả 25 là bài khác nhau cùng khuôn (xã Pháp cùng độ cao, dương xỉ cùng người mô tả + năm, đô thị Tây Ban Nha, ếch Haiti) | ☑ 2026-12-08: trường hồ sơ `fuzzy_min_words` (finewiki_vi = 150): bài dưới 150 từ không có chữ ký MinHash → chỉ dedup y hệt + bao hàm, ở cả vòng 1 và vòng 2 (`dedup_global`, `dedup_scale`); `unchain_sigless` chặn bắc cầu wiki A == web A ~ web B == wiki B. Bài dài vẫn dedup mờ (bản chép trên web gộp về bản wiki). Chạy lại 10k: 0 trùng (trước 5). Test `tests/test_finewiki.py`, `tests/test_dedup_scale.py` |
| WK-11 | Nhãn để cân ở bước trộn (NS-80): `meta.stub` (thân bài < 50 từ), `meta.body_words`, `meta.table_ratio` | Không loại gì | ☑ 2026-12-08 (`RECORDS_VERSION` 2): 10k mẫu: 7.593 / 9.830 bài giữ là sơ khai, 86 bài có ≥ 80% dòng là bảng |
| WK-12 | **Vòng đọc tay mẫu pipeline: rác còn sót trong chữ** (chủ dự án giao 2026-12-08) | 7 lần chạy mẫu 5.000-8.000 bài ở `data/scratch/finewiki_review/` (gốc riêng, `raw` symlink), CPU tới finalize | ☑ 2026-12-08 (`CLEAN_VERSION` 8, `vi_corpus/finewiki/residue.py`, DECISION_LOG WK-C7 duyệt 2026-12-09, NS-85): xem K4 |
| WK-13 | **Quality loại oan bảng / danh sách bách khoa** (~10% token mẫu) | `SourceProfile.prose_gate`, `vi_corpus/finewiki/gate.py` (`GATE_VERSION` 4); chỉ `finewiki_vi` bật, chỉ vào vân tay khi bật | ☑ 2026-12-08 (WK-C8 duyệt 2026-12-09, chỉ `finewiki_vi`, NS-86): xem K4 |
| WK-14 | Luật dòng ngắn lặp xoá mục danh sách thật | `in_doc_line_clean=False` cho `finewiki_vi` | ☑ 2026-12-08 (WK-C9 duyệt 2026-12-09, NS-85) |
| WK-15 | Thử `prose_gate` (WK-C8) cho nguồn khác: `giao_trinh`, `finepdfs_edu_vi` / `finepdfs_vi` (NS-86, phiên sau) | Chạy mẫu CPU ở data root riêng với `prose_gate=True`, đọc tay các đoạn được cứu (mã `structured_content`) và đoạn band D còn bị loại; chỉ bật khi đoạn được cứu phần lớn là văn bản tốt (bảng giáo trình thật), báo số cho chủ dự án. Bật thì nguồn đó phải chạy lại quality → finalize và giao lại | ⬜ |

Lỗi chấp nhận (cả hai bộ Wikipedia đều mắc): số mũ bị dẹp (`10⁶` thành `106`). FineWiki còn thiếu ~6.400 bài vẫn có trên Wikipedia (ngoại suy từ mẫu 1.000).

### K3. Kết quả chạy thử 10.000 bài (WK-08, 2026-12-08, CPU)

Run `data/processed/pipeline_runs/wiki_vi_trial10k/` (`--embedder none --no-knowledge --no-dedup-index --until dedup`, `CLEAN_VERSION` 5, ~1,5 phút). Mẫu: 40 row group, ≤ 250 bài mỗi group. Token Qwen3.

| Bước | Bài | Đoạn | Token |
|---|---|---|---|
| thô (FineWiki) | 10.000 | | 3.329.428 |
| sau làm sạch (ingest) | 10.000 | | 3.198.683 (-3,9%) |
| prepare (chia đoạn) | 10.000 | 10.985 | 3.175.851 |
| qua quality | 9.830 | 10.588 | 2.777.031 |
| giữ sau dedup trong lần chạy | 9.825 | 10.583 | 2.776.563 (83% thô) |

- Quality loại 397 đoạn / 251 bài (170 bài mất hết) / 398.820 token. Mã cứng (đoạn, token): `lang_not_allowed` 249 / 234.443, `repeated_ngrams` 107 / 137.162, `low_alpha` 97 / 105.476, `duplicate_lines` 8 / 8.174, `replacement_chars` 2 / 109 (một đoạn có thể nhiều mã). 361 / 397 đoạn bị loại là bảng / danh sách (bảng giải thưởng, đội hình, dân số xã, danh sách loài), 36 là văn xuôi (chủ yếu đoạn tiếng Anh dài). Không đoạn nào bị loại chỉ vì điểm.
- Trước khi tắt `font_checks` / `garbled_check` (WK-C2) quality loại thêm ~65 đoạn đúng: `math_font_junk` 43 (bài có chữ Ả Rập / Ấn), `lost_diacritics` 27 (tên Hàn / Nhật), `garbled_font` 7 (làng Séc / Hungary).
- Dedup trong lần chạy: 5 đoạn trùng mờ, một họ 6 bài `Conus` (melissae, yemenensis, stercusmuscarum, minnamurra, emersoni → giữ dusaveli): bài khác loài, cùng khuôn, chỉ khác tên = **gộp nhầm theo nghĩa nội dung**. Đo thêm (script ngoài pipeline, cùng MinHash 0,8) trên 120.000 bài ở 120 row group liền nhau: 246 bài bị gộp (0,2%), 120 họ; đọc 12 họ: 10 họ là bài khuôn chỉ khác tên / số (xã Pháp cùng độ cao, quận Hoa Kỳ còn lỗ số liệu, dương xỉ cùng người mô tả + năm, loài Asteraceae Ecuador), 2 họ là trùng thật (cùng tiêu đề "Nova Canaã Paulista", "Tư duy độc lập" ở 2 `page_id`). Chưa đổi gì; dedup toàn cục ở cả kho sẽ gộp nhiều hơn (họ khuôn lớn hàng trăm bài). Xem WK-Q3.
- Bài cụt: 25 / 1.197 bài có mục dài (2,1%), 14 thiếu hết các mục. Bảng: 581 bài có bảng; dòng bảng = 23% token trước quality, 17% token đoạn giữ. Bài có `has_math` 29. Lỗ số liệu (`value_holes`) 22 bài.
- Làm sạch (số chỗ): chú thích `[n]` 2.307, dòng `↑` thư mục 210 / ghi chú giữ 87, công thức inline 324 / dòng riêng 209, dòng bảng rút đệm 20.277, dòng bảng rỗng bỏ 875, dòng ô gộp 141, mục tham khảo 16, số trang 17, dòng `Bản mẫu:` 12, lỗi bản mẫu 12, `[[`/`]]` lẻ 9, tiêu đề rỗng 8.
- Đọc tay ~30 đoạn giữ: văn xuôi sạch; sửa thêm sau khi đọc: dòng kẻ bảng có ô `--` (CLEAN 4), dòng bảng mọi ô rỗng (CLEAN 2), `[[` / `]]` lẻ (CLEAN 5). Còn sót, chưa sửa: `Bản mẫu:Odn` giữa câu (8 chỗ trong đoạn giữ), dòng tham khảo "Truy cập ngày ..." nằm dưới tiêu đề không phải mục tham khảo, "Lưu trữ ... tại Wayback Machine" trong ô bảng, chú thích chữ `[f]`, `[1]` trong mã nguồn bị coi là chú thích.

### K4. Vòng lặp đọc tay mẫu pipeline (WK-12..WK-14, 2026-12-08, agent con; nhật ký `data/scratch/finewiki_review/PROGRESS.md`)

Cách chạy: `uv run --no-sync python scripts/run_pipeline.py --data-root data/scratch/finewiki_review --mix finewiki_vi=1 --total N --seed S --embedder none --no-knowledge --run-name rX` (gốc riêng, không ghi `data/state/dedup_index/` thật). 5 vòng, 7 lần chạy (seed 101, 202, 303, 404, 505, 606; 5.000-8.000 bài mỗi lần). Đọc tay ~180 đoạn giữ, ~85 đoạn bị loại, ~150 ví dụ diff trước / sau luật làm sạch trên cả kho; quét regex cả kho (1,28 triệu bài, ~30 giây / lượt, 48 tiến trình) để đếm mỗi lớp lỗi.

| Lớp lỗi (tìm khi đọc tay) | Số đo | Sửa |
|---|---|---|
| Quality loại oan bảng / danh sách (tiểu sử + bảng phim tên Anh, chi + danh sách loài Latinh, xã Pháp + bảng dân số, bảng khí hậu, "FCSB" danh sách năm) qua `lang_not_allowed` / `low_alpha` / `repeated_ngrams` | mẫu seed 101: ~225 nghìn / 2,35 triệu token (~10%) | WK-13 `prose_gate` |
| Bàn cờ "a8 black rook · ..." | 72 bài, 6,2 triệu ký tự | bỏ |
| Bảng lồng "\\| \\| \\|" (phả hệ, bảng trong bảng) | 1.560 bài | gộp " · " |
| Chú thích dân số "From the year 1962 on: No double counting..." | 5.147 bài | bỏ |
| "Lưu trữ ... tại Wayback Machine" | 4.074 bài | bỏ |
| Khối mã vỡ mỗi từ một dòng / cây MathML trải chữ | 269 bài | lấy lại từ `wikitext` (207 bài) / giữ LaTeX |
| Mã wiki sót: `{{Bảng phân loại` + "\| regnum =", "}}", `[[a\|b]]`, `'''`, `style="..."`, thẻ `id="mw.."` | ~900 bài | dựng thành chữ |
| Khối bảng lặp y hệt (cây `{{clade}}` bung, bảng LMHT) | 532 bài, 0,4 triệu ký tự sau các luật khác | bỏ bản lặp |
| "Upload image", "liên_kết=\|viền", "Tập tin:x.jpg", "không khung", "&0000…999", hộp đánh giá album rỗng, " ()", "Mount Ayr6.", "- - X", mục "External links" chưa dịch | 100-1.200 bài mỗi lớp | bỏ / sửa |
| "==Tham khảo==" mã wiki đặt sai chỗ làm mất cả thân bài khi đổi thành tiêu đề | phát hiện khi đọc diff ("Emiri Miyasaka") | chỉ bỏ dòng tiêu đề |
| Luật dòng ngắn lặp xoá mục danh sách | 29 dòng / mẫu 5.000 | WK-14 |

Kết quả: cả kho làm sạch: 17.017 bài đổi (1,33%), -13,0 triệu ký tự (-0,93%). Cùng mẫu seed 101 trước / sau: đoạn loại 417 -> 103 (101 là một bài rác thật: kết quả CKTG LMHT 2024, ô gộp bung), token loại ngoài bài đó 225.302 -> 5.495, token giữ 1.902.350 -> 2.109.872 (+10,9%). Hai mẫu mới chạy sau sửa cuối: seed 505: loại 5 / 9.466 đoạn (0,15% token), seed 606: 13 / 9.482 (0,43%); đọc tay đều là rác ô gộp bung (phả hệ, bảng cấp bậc), bài dịch dở nửa Anh nửa Việt, đoạn toàn chữ Hán, bài chỉ có tiêu đề, tên có ký tự U+FFFD. Dedup trong lần chạy: 0 gộp mờ, 0 trùng y hệt sau sửa (trước sửa 5 đoạn "trùng" là khối `{{clade}}` lặp).

Còn lại, không sửa (đo trên cả kho sau CLEAN 8):
- Ô gộp một phần lặp ("Tổng cộng sự nghiệp" x3, "Does not appear" x10, "Peak chart positions" x10): 1.550 bài có ô dài ≥ 15 ký tự lặp ≥ 6 lần liền (0,12%). Giữ theo WK-C6 (không phân biệt được với dữ liệu lặp thật); đoạn tệ nhất (≥ 40% ký tự lặp, ít văn xuôi) bị quality loại.
- Câu tiếng Anh / Tây Ban Nha chưa dịch lẫn trong bài Việt ("Además, protagonizó...", "They mine the leaves cũng như..."): không có luật an toàn; đoạn mà ngoại ngữ chiếm phần lớn văn xuôi bị loại (`lang_not_allowed`).
- Danh sách tài liệu dưới tiêu đề không phải mục tham khảo ("Sách", "Tác phẩm", "Ấn phẩm"): ~14.100 mục / 13,2 triệu ký tự (~0,95%) mà ≥ 70% dòng có dấu hiệu thư mục; giữ vì "Tác phẩm" của tác giả là nội dung.
- `Bản mẫu:X` giữa câu 561 bài (WK-C5), ô trích dẫn "\| “ \| ... \| ” \|" 3.072 bài, ký tự U+FFFD trong dữ liệu gốc 126 bài (đoạn bị `replacement_chars` loại), lỗ số liệu ("diện tích km²") chỉ đếm, bài cụt chỉ gắn cờ (WK-Q1).

### K2. Đã chốt (NS-80, 2026-12-08)

| Mã | Câu hỏi | Đề xuất / chốt |
|---|---|---|
| WK-Q1 | Bài cụt xử lý sao: bù từ `wikimedia/wikipedia`, parse `wikitext`, hay giữ đoạn mở đầu | ✅ giữ phần còn lại, gắn cờ `meta.truncated` (duyệt cùng WK-C4) |
| WK-Q2 | Giữ bảng danh sách rất dài hay đặt trần | Số WK-08 (K3): bảng = 23% token trước quality, 17% token đoạn giữ; 341 đoạn giữ (0,41 triệu token, 15% token giữ) có ≥ 80% dòng là bảng / danh sách; 361 / 397 đoạn bị quality loại là bảng / danh sách (65% token bị loại là dòng bảng), phần lớn qua `lang_not_allowed` (bảng toàn tên riêng Anh / Hàn). ✅ **giữ hết bảng**, không đặt trần; có nhãn `meta.table_ratio` (WK-11) |
| WK-Q3 | Bài sơ khai theo khuôn: giữ hết hay giới hạn | Số WK-08 (K3): bài < 20 / 30 / 50 / 80 từ = 20,5 / 62,0 / 75,4 / 78,7% số bài nhưng 2,1 / 8,9 / 11,7 / 12,9% token; `min_words` 50 mặc định sẽ loại 7.527 đoạn giữ (0,37 triệu token). Dedup mờ 0,8 gộp bài anh em cùng khuôn chỉ khác tên (Conus, xã Pháp, quận Hoa Kỳ): 0,05% bài trong mẫu 10k, 0,2% trong mẫu 120k row group liền nhau, sẽ cao hơn ở cả kho. ✅ **giữ hết** (`min_words=5`), gắn `meta.stub` để cân ở bước trộn (WK-11); sửa lỗi dedup gộp nhầm bài khuôn (WK-10) |

---

## L. `fineweb2_vi` chạy cả kho (FW, NS-72, NS-77, ghi 2026-12-08, **chạy cả kho xong 2026-12-11, giao MinIO; FW-09 / FW-10 còn mở**)

### L0. Hiện trạng

> **2026-12-17**: các dòng dưới là hiện trạng 2026-12-08 (trước khi chạy cả kho), giữ làm lịch sử. Hiện: chạy cả kho xong, 55.187.917 đoạn / 53,79 tỷ token, MinIO đủ (FW-03a); raw local đã xoá.


- Code xong (chưa commit): khoá `fineweb2_vi` (`fmt="parquet_rg"`, chia phần theo row group), `scripts/fineweb2/download.py`, `tests/test_fineweb2.py`.
- Thử 1/30 file (run `fineweb2_vi_trial1_s*of32`): 34 phút với 32 tiến trình; 2.319.000 văn bản → 2.810.941 đoạn, giữ 2.780.464 (loại 30.422 chất lượng, 55 trùng trong phần); ~6 GB `05_dedup` + 1,3 GB dấu vân tay.
- Dedup toàn cục của lần thử ghi vào `processed/dedup_trial_fineweb2/` (log `logs/dedup_trial_fineweb2.out`); xong khi có `_stats.json`.
- Ước tính cả kho: raw 130 GB, `05_dedup` + vân tay ~195 GB, `clean.parquet` ~100–150 GB. Sau khi xoá raw SEA còn trống ~480 GB.
- **Lần dedup toàn cục thử không xong**: log `logs/dedup_trial_fineweb2.out` dừng ở 07:47 (`[cpt] 151.025.025 văn bản sống, đã xếp ưu tiên`), không còn tiến trình, không có `_stats.json` (có lẽ bị dừng theo phiên). FW-01 vì vậy chưa có số.

### L0b. Ghi chú đã có (gom 2026-12-08 từ `WIKI_FINEWEB_LUANVAN.md` mục 2, NS-71..NS-73, NS-77)

- Bộ: `HuggingFaceFW/fineweb-2`, `data/vie_Latn/train`, 30 file, 130 GB, 61.064.248 văn bản, ~1.224 token / văn bản (mẫu 1 row group) → ~75 tỉ token thô (ước tính). **Không lấy `vie_Latn_removed`.** Cột `text` ~97% dung lượng nên đọc ít cột không tiết kiệm.
- Revision ghim `af9c13333eb981300149d5ca60a8e9d659b276b9` (`DatasetSpec.revision`, cùng bản với file thử `000_00000`).
- Hồ sơ như SEA-PILE (`web_checks=True`, `take_all=True`), `SOURCE_PRIORITY` = 7, thấp nhất (NS-73, Claude chọn, chờ duyệt): trùng thì giữ bản của nguồn khác.
- Trùng với SEA-PILE v2: 15,2% URL của mẫu 20.000 văn bản (bỏ scheme và `www`); chưa phải tỉ lệ trùng nội dung, chưa so với SEA-LION-Pile v1.
- Dedup bắc cầu có thể đổi verdict của vài văn bản SEA đã đẩy: phải so verdict cũ / mới (FW-01, FW-07).
- Mẫu cũ có 3–10% trang dính từ khoá cờ bạc mà stage quality không bắt → cần stage `content` (K-34 / K-35, NS-53 / NS-55) trước khi giao (FW-06).
- Thêm ~75 tỉ token web làm tỉ trọng web càng lớn so với nguồn học thuật (cân ở bước trộn, không ở pipeline).
- Đĩa: raw SEA trên máy đã xoá (NS-77) để có chỗ; trước khi chạy cả kho kiểm `df -h` (2026-12-08 còn ~486 GB trước khi tải đủ 30 file).

### ⚠️ L1. SEA: raw trên máy đã xoá (còn đúng 2026-12-17; `05_dedup` / `clean.parquet` SEA cũng đã xoá, NS-83)

**Không chạy `run_pipeline.py` / `make pipeline-cpu` cho 3 bộ SEA** khi chưa tải lại: vân tay đầu vào đổi sẽ làm kết quả stage cũ bị xoá và tính lại (trừ khi `--keep-stale`). Tải lại: `scripts/sea/download_all.py` hoặc chép từ MinIO `datacrawl/raw/sea_vi/`. Ngoài ra vân tay `quality` / `dedup` của `sea_pile_v2` đã lệch với code hiện tại từ trước (kiểm bằng `scripts/check_fingerprints.py`, chưa tìm nguyên nhân). `clean.parquet` và `05_dedup` của SEA vẫn còn.

### L2. Việc làm

| Mã | Việc | TT |
|---|---|---|
| FW-01 | Đọc `processed/dedup_trial_fineweb2/_stats.json`: bao nhiêu văn bản `fineweb2_vi` bị trùng; kiểm verdict SEA có đổi so với `dedup_global_scale` không | ⬜ bỏ: lần dedup thử không xong và thư mục `processed/dedup_trial_fineweb2/` không còn; thay bằng so verdict thật ở FW-03 bước (4) (chưa thấy số ghi lại; `data/processed/dedup_global_scale*` cũ đã xoá theo NS-105) |
| FW-02 | Tải đủ 30 file: `uv run --no-sync python scripts/fineweb2/download.py --data-root data --verify-sha256`. **Tải đủ rồi mới chạy** (phần nào nhận row group nào phụ thuộc tập file đang có) | ☑ 2026-12-08: `--status` 30/30 file, 130,1 GB, revision `af9c1333`, tải bằng `--verify-sha256` (sha256 LFS khớp từng file), 0 lỗi. Kiểm thô `scripts/fineweb2/check_raw.py` (chỉ đọc metadata pyarrow, `--ids` đọc thêm cột `id`) → `processed/fineweb2_check/check_raw.json`: 61.064.248 dòng = số của HF, 61.068 row group (~1.000 dòng / row group), schema đồng nhất 11 cột (`text, id, dump, url, date, file_path, language, language_score, language_script, minhash_cluster_size, top_langs`), 0 null; `id` 61.064.247 duy nhất (1 id lặp, không ảnh hưởng vì `doc_id` tính theo vị trí). Chia 256 phần: 238–239 row group, 237.533–239.000 văn bản mỗi phần, không phần rỗng (128 phần: ~477k; 512 phần: ~119k) |
| FW-03 | Chạy cả kho. **Không dùng `STEP=all`** (bước dedup của nó là `dedup_global.py` một tiến trình, không hợp cỡ >150 triệu văn bản). Thứ tự: (1) `make pipeline-cpu ROOT=data SOURCES=fineweb2_vi SHARDS=256 JOBS=96 STEP=shards`; (2) FW-04 + xoá run probe; (3) `uv run --no-sync python scripts/dedup_global_scale.py --data-root data --out data/processed/dedup_global_scale_fw --workers 16` (thư mục MỚI, giữ verdict cũ để so); (4) `uv run --no-sync python scripts/compare_verdicts.py --old data/processed/dedup_global_scale --new data/processed/dedup_global_scale_fw --sources sea_instruct_2602,sea_pile_v2,sea_lion_pile_v1 --jobs 16 --out data/processed/fineweb2_check/verdict_diff.json`; (5) `make pipeline-cpu ROOT=data SOURCES=fineweb2_vi SHARDS=256 JOBS=48 STEP=content`; (6) `VERDICT=data/processed/dedup_global_scale_fw make pipeline-cpu ROOT=data SOURCES=fineweb2_vi SHARDS=256 JOBS=48 STEP=finalize`, hoặc giao cuốn chiếu bằng `scripts/hf/stream_deliver.py --verdict data/processed/dedup_global_scale_fw ... --free-stages` (cần chủ dự án cho đẩy). Ước lượng (từ run thử 1 file, chưa kiểm ở cỡ 256 phần): ~2 giờ mỗi phần một tiến trình, bước shards ~6 giờ; content ~3,5 phút và finalize ~2 phút mỗi phần (RAM ~13 GB, suy từ 3,9 GB cho 88 nghìn đoạn); đĩa `05_dedup` ~166 GB + vân tay ~36 GB + `clean` ~160 GB, trong khi trống ~367 GB: **không đủ để giữ cả `05_dedup` lẫn `clean`**, phải giao cuốn chiếu hoặc làm FW-05 trước finalize (khi đó thêm `PIPE_ARGS="--keep-stale"`). Tên run `fineweb2_vi_full_*` khớp mẫu mặc định của `dedup_global_scale.py` | ⬜ chưa chạy. Probe một phần bị tắt theo chủ dự án (2026-12-08) khi mới xong `ingest` (239.000 văn bản, 50,6 s, RAM đỉnh 3,7 GB) và đang ở `prepare` (RSS ~5 GB): **RAM và giờ của cả bước shards chưa đo**; khi chạy thật theo dõi `peak_rss_mb` của các phần đầu, nếu > 8 GB thì hạ xuống `JOBS=64` **[2026-12-17: xong, xem FW-03a; kết quả 55.187.917 đoạn / 53,79 tỷ token]** |
| FW-03a | **Quyết định chạy cả kho đã chốt (NS-87, 2026-12-09; chủ dự án dặn ghi trước, chưa chạy)** — áp vào FW-03: (1) ưu tiên trùng `SOURCE_PRIORITY` 7 đã duyệt; (2) shards `JOBS=96` (hạ 64 nếu `peak_rss_mb` > 8 GB), **content / finalize `JOBS=32`**, không phải 48 (RAM đang bị job khác dùng ~370 GB); (3) **run này được ưu tiên đĩa**: phiên khác (tải HPLT / BKAI / tmnam20, NS-84) chờ run xong mới ghi dữ liệu lớn; chạy hết finalize trên máy rồi mới đẩy, **chỉ MinIO** `datacrawl/processed/fineweb2_vi/cpu/` (HF hết dung lượng, NS-70), kiểm `df -h` trước bước finalize; (4) verdict SEA đổi (bước 4 của FW-03) thì không giao lại SEA riêng, gộp vào FW-09; (5) FW-05 đã duyệt: **xoá raw `fineweb2_vi` sau khi đẩy MinIO xong** và đã kiểm đủ file / dung lượng trên MinIO | ☑ 2026-12-11 (NS-96, **đổi cách giao**: Cách A, `scripts/hf/stream_deliver.py --shards 256 --minio --free-stages --keep-stale`, finalize + đẩy cuốn chiếu, không chờ chạy hết). **Cả kho xong**: 256 phần, `fineweb2_vi` giao 256/256 file, **55.187.917 đoạn / 53,79 tỷ token Qwen3**, 74,4 GB, `datacrawl/processed/fineweb2_vi/cpu/train-<i>-of-00256.parquet`; raw 30 file khớp byte tại `datacrawl/raw/fineweb2_vi/`; chỉ MinIO, không HF |
| FW-04 | Xoá run thử (`pipeline_runs/fineweb2_vi_trial1_*`, `state/dedup_index/fineweb2_vi/fineweb2_vi_trial1_*`, `processed/dedup_trial_fineweb2/`) trước dedup toàn cục thật | ☑ (2026-12-17 kiểm: `pipeline_runs/` không còn `fineweb2_vi_trial1_*`, `processed/` không còn `dedup_trial_fineweb2/`) |
| FW-05 | Xoá raw `fineweb2_vi` **sau khi đẩy MinIO xong** (duyệt NS-87; kiểm đủ file trên MinIO trước khi xoá; muốn chạy lại stage nào sau đó phải tải lại raw hoặc dùng `--keep-stale`) | ☑ 2026-12-12 (NS-96): MinIO đủ 30 file khớp byte, raw local 122 GiB đã xoá |
| FW-06 | Stage `content` (K-34 / K-35, lọc cờ bạc / người lớn) trước finalize và đẩy HF / MinIO | ◐ 2026-12-08: **code tầng 1 xong, chưa chạy thật cho nguồn nào** (thiết kế: `docs/design/PIPELINE.md` mục 10; quyết định chờ duyệt FW-C1..FW-C3). Đo bằng cách gọi thẳng module trên `05_dedup` có sẵn (không qua `run_pipeline`, không sửa run nào): `fineweb2_vi_trial1_*` 2.780.464 đoạn kept → loại **113.847 (4,09%)**: cờ bạc 93.054, người lớn 21.016 (223 đoạn cả hai; ~270 đoạn bị loại chỉ vì văn bản chứa nó bị đánh dấu). SEA phần 0/128: `sea_pile_v2` 18.059 / 483.561 (3,73%), `sea_lion_pile_v1` 22.799 / 920.773 (2,48%). Nguồn tuyển chọn (anle, phap_luat*, vjol, vista, giao_trinh, tulieuvankien, FinePDFs, 332.843 đoạn mẫu): 49 đoạn bị đánh dấu nếu không miễn, đều là nhầm (42 bản án về tội đánh bạc) → miễn (FW-C3); `sea_instruct_2602` 12 / 96.009, phần lớn có ích (bài xác suất, câu từ chối) → miễn. **Đọc tay** theo luật cuối: 144 đoạn bị loại (60 cờ bạc + 40 người lớn + 20 do `min_score` 2 của fineweb2, 24 của SEA web): 137 đúng, 7 lưng chừng (3 tin / tiểu sử bóng đá chèn quảng cáo hoặc tỷ lệ của nhà cái, bài giải thích xổ số Vietlott, danh sách diễn viên phim người lớn, 2 trang gắn tên nhà cái nhưng nội dung khác), 0 nhầm rõ; 25 đoạn bị loại sát ngưỡng: 23 đúng, 2 lưng chừng (bài về ngành phim người lớn Nhật, bài quán ăn chèn quảng cáo Vietlott); 25 đoạn giữ sát ngưỡng: ~13 đáng loại mà sót (game bài đổi thưởng, review casino nước ngoài, truyện người lớn ít từ tục, trang mơ thấy gì đánh con gì) → **độ phủ chưa đủ, cần tầng 3 (LLM judge) đo**. Các vòng chỉnh trước đó: bỏ cụm khớp nhầm ("đề về", "cầu lô", "mông", "xuất tinh", "làm tình", "gái bao", "lộ hàng"...), thêm ngưỡng mật độ strong (bài nam khoa bị loại vì một cụm), thêm cụm ngữ cảnh (tin công an triệt phá đá gà bị loại). Còn: chạy thật cho `fineweb2_vi` (sau FW-03 / dedup toàn cục) và SEA web, export / đẩy lại SEA **[2026-12-17: `content` tầng từ khoá đã chạy thật cho `fineweb2_vi` trong lần chạy cả kho (có kèm lớp rác web FW-C6); số đoạn bị loại riêng của stage này chưa ghi lại ở đây, xem `manifest.json` từng phần; còn lại: SEA web (FW-09), tầng mô hình (NS-91)]** |
| FW-07 | Script so verdict dedup toàn cục của SEA trước / sau khi thêm `fineweb2_vi` (dedup bắc cầu, xem L0b) | ☑ 2026-12-08 (code): `scripts/compare_verdicts.py --old <verdict cũ> --new <verdict mới> [--sources sea_pile_v2,sea_lion_pile_v1,sea_instruct_2602] [--jobs 16] [--out x.json]`; nhận thư mục `dedup_global_scale` (so từng cặp file cùng tên) hoặc file `verdict.parquet` (đọc theo nguồn); in bảng kept / duplicate theo nguồn, kept→duplicate theo nguồn của bản giữ lại (`dup_of`), file chỉ có ở một bên, ví dụ. Test bằng dữ liệu giả (`tests/test_fineweb2.py`); chạy thật verdict hiện tại với chính nó: 256 cặp SEA trong 9 giây, 0 đổi. **Chưa có số thật**: cần verdict mới (dedup toàn cục có `fineweb2_vi`) ghi ra thư mục KHÁC thư mục cũ. Cũng dùng được cho `finewiki_vi` (ưu tiên 0, cao hơn SEA, nên chắc chắn đổi một phần SEA kept→duplicate) |
| FW-08 | Vòng soát tay `fineweb2_vi` trên mẫu (chạy mẫu CPU → đọc tay → sửa → chạy lại → mẫu mới), data root riêng `data/scratch/fineweb2_review/` (raw + file phụ trợ là symlink, không ghi `state/dedup_index/` thật); nhật ký từng vòng: `data/scratch/fineweb2_review/PROGRESS.md` | ☑ 2026-12-08 (code, FW-C6..FW-C8 duyệt 2026-12-09, NS-85; tin thật trên tên miền nhà cái vẫn loại): 4 vòng, 5 mẫu (`--shard 0, 6007, 3333, 9876, 1500 / 12000`; 32.230 đoạn), đọc tay ~900 đơn vị. **Lỗi tìm thấy và đã sửa (chỉ `fineweb2_vi`)**: (1) bài bị máy xào từ đồng nghĩa ("đơn giản và giản dị", "bạn dạng thân", "trường đoản cú", "tkhô", "nguim", "cthị trấn") được giữ → `content_spun`; (2) chữ giả bằng chữ Kirin / Armenia / Hy Lạp ("ռgười", "ᴠà") → đổi về Latinh lúc ingest khi nhẹ (`vi_corpus/fineweb2/clean.py`, 6 / 60.000 văn bản), loại khi dày (`content_homoglyph`); (3) trang cờ bạc / khiêu dâm dưới ngưỡng mật độ từ khoá nhưng tên miền / đường dẫn rõ (w88, sv388, phim-sex, porn) + >= 1 cụm strong → `content_gambling_url` / `content_adult_url`; (4) trang cửa sinh tự động ghép rác (đường dẫn "/nku/ff118cd0910.html", "/xml943503299.html", "/show/280Y0ad4.html", câu khuôn "结合多年的产业研究专业经验", "（www.x.com）" lặp) → `content_spam`; (5) `lost_diacritics` ngưỡng 0,02 loại oan trang có dấu lẫn vài cụm SEO không dấu → `SourceProfile.nodiac_hard` = 0,05 cho `fineweb2_vi`. Code: `vi_corpus/fineweb2/{clean,junk}.py`, `configs/content/web_junk_fineweb2.json` (v5), móc vào `vi_corpus/pipeline/content.py` (chỉ vào vân tay khi `--mix` có `fineweb2_vi`, SEA không đổi), `ingest.py`, `runner.py` (`fineweb2_clean` trong vân tay ingest), `quality.py` / `config.py` (`nodiac_hard`, trường tuỳ chọn, mặc định 0,02 nên nguồn khác không đổi); test `tests/test_fineweb2_junk.py`. **Số đo (5 mẫu, 32.230 đoạn)**: giữ 27.910 (86,6%); loại chất lượng 278; content 4.042 (từ khoá cũ 2.890 = 9,0%, lớp mới thêm 1.152 = 3,6%: spun 825, homoglyph 159, spam 231, URL cờ bạc / người lớn); 307 đoạn (0,95%) thoát lost_diacritics. Đọc tay loại mới: spun 107/110 đúng (3 lưng chừng: đoạn đọc được của văn bản bị xào), homoglyph 14/17, URL người lớn 11/11, URL cờ bạc 25/33 (8 lưng chừng: tin bóng đá / tin công an chép lại trên tên miền nhà cái), spam 25/25; 0 loại nhầm rõ. Đoạn giữ ngẫu nhiên: vòng 1 7/30 có dấu hiệu xào; vòng 4 (luật cuối trừ luật 2 cụm) 38/40 ổn. **Còn lại, không sửa bằng luật**: bài xào nhẹ chỉ 1 cụm dấu hiệu (0,86% đoạn giữ có đúng 1 cụm, phần lớn chưa rõ), trang sinh theo khuôn / mỏng (nhạc nhaccuatui, trang dịch vụ theo tỉnh), spam Binomo / ghép tin không có dấu hiệu URL (~2–3% đoạn giữ theo đọc tay 40 + 40), tin thể thao trên tên miền nhà cái (lưng chừng), trang dính chữ do nguồn ("ôngDi Lặc") bị garbled_font; độ phủ bộ lọc từ khoá (FW-C2) vẫn như cũ → cần LLM judge (K-06) hoặc perplexity để đo. Dòng boilerplate lặp liên trang ("Vui lòng đăng nhập...", "Kết luận") ~0,18% ký tự, không bật `cross_line_clean` (đổi hồ sơ NS-73, lợi ít). Dedup trong mẫu: 0 trùng (mẫu quá nhỏ để soát dedup; xem FW-01) |
| FW-09 | **Áp lớp lọc rác web (FW-C6: `content_spun`, `content_homoglyph`, `content_spam`, `content_gambling_url`, `content_adult_url`) và bộ từ khoá FW-C2 cho `sea_pile_v2` / `sea_lion_pile_v1`** (NS-85, làm sau khi xong `fineweb2_vi` cả kho). Cách làm: lọc này nằm trong stage `content` (sau dedup, trước finalize). `05_dedup` / `clean.parquet` của SEA trên máy đã xoá (NS-83) và raw SEA cũng không còn, nên **không chạy lại pipeline từ đầu**: lấy parquet đã giao trên MinIO `datacrawl/processed/<source>/` (đoạn kept sau dedup), chấm content trên đó như hậu lọc (gom theo `doc_id` vì văn bản bị đánh dấu thì loại mọi đoạn), ghi lại parquet, rồi giao lại MinIO + HF (README nguồn ghi thêm bước content). Trước đó: (1) mở `fineweb2_junk.SOURCES` cho 2 nguồn SEA (hiện chỉ `fineweb2_vi`); (2) **đọc tay riêng trên mẫu SEA** (vài nghìn đoạn mỗi nguồn, cả đoạn bị loại lẫn giữ) vì SEA có thể bị loại nhầm kiểu khác; (3) kiểm parquet đã giao có đủ `doc_id`, `source_key`, `meta.url` (luật URL cần URL); (4) báo số đoạn / token bị loại cho chủ dự án trước khi ghi đè dữ liệu đã giao. Cách làm đã duyệt (NS-86). Liên quan K-35 (dòng đó còn ghi "content + finalize `--keep-stale`", không còn làm được vì 05_dedup đã xoá) | ⬜ |
| FW-10 | **LLM judge đo phần rác còn lại sau luật** (NS-85, phiên sau). Sau FW-08 còn ~2–3% đoạn `fineweb2_vi` giữ là rác luật không bắt được (bài xào nhẹ, trang sinh theo khuôn / theo tỉnh, spam ghép tin), độ phủ bộ từ khoá FW-C2 cũng chưa đo. **Phiên sau làm (NS-87). Cần GPU: chạy trên server GPU của dự án (4× A100, như OCR / lọc chủ đề FinePDFs); máy CPU chạy pipeline không có GPU (2026-12-09 không có `nvidia-smi`); không gọi API ngoài (gửi dữ liệu ra ngoài, tốn phí).** Bước 1 (đã duyệt): cho LLM chạy GPU (vLLM, 4× A100) chấm một mẫu vài chục nghìn đoạn kept của `fineweb2_vi` (+ SEA nếu FW-09 đã có mẫu) theo rubric K-06, đo tỷ lệ rác theo loại và so với nhãn đọc tay của FW-08; bước 2 (chờ chủ dự án sau khi có số): chạy cả kho hoặc huấn luyện bộ phân loại nhỏ từ nhãn LLM. Dùng lại `scripts/make_judge_sample.py`; xem K-34 tầng 3 | ⬜ |

---

<a id="stbook"></a>
## M. stbook: sửa pipeline → chạy mẫu CPU → tự soát tay → lặp tới khi sạch (ST, ghi 2026-12-08)

### M0. Khi chủ dự án bảo "xử lý stbook" thì làm gì

Làm luôn, không cần hỏi lại: **sửa pipeline (ST-01..ST-05), chạy mẫu vài nghìn đoạn bằng CPU, tự đọc và tự so với ảnh trang, sửa, lặp lại cho tới khi đạt điều kiện dừng ở M4, rồi báo cáo bằng tiếng Việt, nói đơn giản.** Chủ dự án không soát giúp. Đừng dừng sau một vòng để hỏi "có làm tiếp không".

Giới hạn: chỉ CPU (GPU chưa có); không chạy cả kho, không commit, không đẩy HF / MinIO nếu chưa được bảo; không sửa file trong `data/interim/stbook_ocr/`. Cây mã đang có nhiều thay đổi chưa commit của việc khác: đừng revert.

### M1. Đã chốt với chủ dự án (DECISION_LOG, mục SB)

| Chốt | Nội dung |
|---|---|
| SB-01 | Mục tiêu: dữ liệu stbook thật sạch; Claude tự chạy mẫu, tự soát, tự sửa, lặp |
| SB-03 | **Bỏ cả trang** không phải nội dung: bìa, bản quyền, mục lục, quảng cáo, bảng tra cứu, trang chụp bản thảo, trang VLM lặp / bịa lời bình |
| SB-10 | **Bỏ chú thích cuối trang** và số đánh dấu trong thân bài (thay SB-04 "giữ"). Nhận diện bằng **gạch ngang trên ảnh trang**, đưa vào pipeline stbook |
| SB-08 | OCR làm lại khi có GPU theo `docs/sources/STBOOK_OCR.md` (bộ trang mẫu 478 trang đã tạo). **Không thuộc vòng lặp CPU này** |
| SB-11 | **Áp dụng luật `odd_words`** (SB-06): đoạn tiếng Việt có quá nhiều từ không phải âm tiết Việt bị loại; luật xét chữ, không phụ thuộc bộ OCR. Đã bật trong `PROFILES["stbook"]` |

**Để sau:** SB-05 (bỏ 922 trang chữ rác của OCR dự phòng) vì liên quan OCR, quyết khi làm lại OCR (`STBOOK_OCR.md`). Trong vòng CPU: giữ nguyên như code đang bật, **không cần hỏi lại**.

### M2. Hiện trạng (2026-12-08, **vòng lặp CPU đã xong**)

- Code: `vi_corpus/stbook/clean.py` (`CLEAN_VERSION = "18"`, **bỏ chú thích**, mục cuối sách theo SB-14), bố cục trang `vi_corpus/stbook/layout.py` (`LAYOUT_VERSION = "5"`, thay bản thử `footnote_rule.py`), `scripts/stbook/build_layout.py` (đã chạy cả 701 cuốn, `data/interim/stbook_layout/`), test `tests/test_stbook_clean.py`, `tests/test_stbook_layout.py`.
- Đo cả kho (chỉ đếm, 366.089 trang): 96.283 trang có gạch; bỏ chú thích ở 92.663 trang theo gạch + 597 trang theo luật chữ, khoảng 115.000 khối, 14,0 triệu ký tự (3,2% chữ OCR); 2.624 trang có gạch mà không cắt (phần lớn là viền bảng / hình); còn lại 406,6 triệu ký tự.
- Mẫu 5.000 đoạn cùng seed 2026, mốc `stbook_final2` -> `stbook_st2_s2026`: `footnote_cite` 440 -> 0, số mũ / số đánh dấu 1.532 -> 31, `url_mail` 141 -> 28, `st_logo` 6 -> 1, đoạn mở đầu chữ thường 384 -> 344, giữ 4.507 -> 4.483. Vòng 3 (seed 303, `stbook_st3`): `footnote_cite` 1, số đánh dấu 8 (đã vá tiếp ở bản 15, 16, mới kiểm bằng test và trang cụ thể).
- Soát ảnh: 50 trang ngẫu nhiên có phần bị bỏ, không trang nào mất thân bài; soát riêng hai luật mới thấy 2 trang bảng tiếng Khmer bị cắt một hàng, đã chặn (bản 15).
- **Còn sót** (chờ OCR lại hoặc quyết định): đuôi chú thích nối trang không có dấu; chú thích mà VLM bỏ mất số hoặc đọc sai thứ tự; khung trích dẫn nổi chen giữa câu; chữ rác từ biểu mẫu viết tay / hình.
- Mục cuối sách (SB-14, chủ dự án duyệt 2026-12-08): bỏ thư mục (4.400 trang cả kho + danh mục cuối bài ở 222 trang); giữ "Chú thích", "Chỉ dẫn tên người", đã cắt số trang tra cứu. Mẫu `stbook_st4` (seed 2026): dãy số trang 17 -> 3, số đánh dấu 31 -> 5, giữ 4.536 đoạn.
- SB-12, SB-13, SB-14 đã được chủ dự án duyệt (2026-12-09). **Việc tiếp theo: chạy pipeline cả kho stbook** (xem M5).

### M3. Việc cần làm

| Mã | Việc | Lưu ý (đề xuất của Claude, chưa đo trừ khi ghi số) | TT |
|---|---|---|---|
| ST-01 | Cải thiện `find_rule` để bắt cả gạch mờ, gạch dài hơn 35% bề ngang, trang khổ nhỏ | Đã đo: sách 1035 trang 156, 157 (từ 0) ra đúng 19 và 20 dòng; 585 trang ngẫu nhiên thấy gạch ở 133, soát 10 đúng 10; 10 trang nghi bị sót thì 3 có chú thích thật. Đo lại cả đúng nhầm (gạch bảng, gạch chân tiêu đề) và bỏ sót | ☑ 2026-12-08 |
| ST-02 | Chạy bộ dò một lần cho mọi trang, ghi ra file phụ (ví dụ `data/interim/stbook_layout/<slug>/<id>.json`), ingest chỉ đọc file đó | Mở PDF lớn trên đĩa mạng rất chậm (478 trang tuần tự mất hơn 20 phút): chạy song song theo sách, có checkpoint, không render trong ingest. Đưa phiên bản file phụ vào vân tay ingest (`runner.py`). Cho vòng mẫu chỉ cần chạy các sách trong mẫu | ☑ 2026-12-08 |
| ST-03 | Khớp vùng dưới gạch với chữ OCR rồi **bỏ** | Chữ OCR thường mỗi đoạn một dòng, chú thích là các khối cuối trang: ước lượng số ký tự = số dòng dưới gạch × ký tự mỗi dòng, kết hợp dấu chú (`split_footnotes`). Đuôi chú thích nối trang không có số vẫn nằm dưới gạch. **Rủi ro lớn nhất là xoá nhầm thân bài**: trang không thấy gạch thì chỉ bỏ khi chắc chắn (có dấu chú + trích dẫn ngắn kiểu Sđd / Nxb / tr.), còn lại giữ | ☑ 2026-12-08 |
| ST-04 | Xoá số đánh dấu chú thích trong thân bài | Chừa m², km², m³, số mũ; không xoá "(1)", "1)" đang đánh số ý trong câu | ☑ 2026-12-08 |
| ST-05 | Xoá chữ "ST" lạc do logo đè lên dòng chữ | Khoảng 78 chỗ cả kho. Không đoán chữ bị che | ☑ 2026-12-08 |
| ST-06 | Sửa test cũ (đang mong chú thích được giữ), thêm test cho ST-03..ST-05; chạy `uv run --no-sync pytest` | | ☑ 2026-12-08 |
| ST-07 | Vòng lặp M4 tới khi đạt | | ☑ 2026-12-08 |
| ST-08 | Chạy lại số đo cả kho của bộ làm sạch (ký tự còn lại, trang bỏ theo loại, số chú thích bỏ), cập nhật DECISION_LOG, PIPELINE.md, CLAUDE.md, rồi báo cáo | | ☑ 2026-12-08 |

**Không sửa trong vòng này** (chờ OCR lại, `STBOOK_OCR.md`): bảng mất hàng / cột, trang VLM bịa không có chú thích bản chụp, chữ bị logo che, lỗi chính tả do OCR, 43 cuốn chưa OCR. Mục "Chú thích" ở **cuối sách** (cả trang) không thuộc quyết định SB-10: giữ như hiện tại và hỏi chủ dự án trong báo cáo.

### M4. Một vòng lặp và điều kiện dừng

1. Chạy mẫu (đổi `<ten>` và `<seed>` mỗi vòng; dùng seed mới để không chỉ sửa đúng cho một mẫu):
   ```bash
   source /home/jovyan/dinh/env.sh && export HF_HUB_OFFLINE=1
   uv run --no-sync python scripts/run_pipeline.py --mix stbook=5000 --total 5000 --seed <seed> --run-name <ten> \
       --embedder none --no-knowledge --no-dedup-index
   ```
2. Soát bằng `scripts/stbook/review_run.py` (`stats`, `suspects`, `show`, `page`, `render`): đọc ít nhất 30 đoạn được giữ và 15 đoạn bị loại; xem các ví dụ của `suspects`; mỗi lỗi lạ thì tìm trang OCR gốc và **mở ảnh trang để so**.
3. **Riêng phần bỏ chú thích:** lấy ít nhất 50 trang ngẫu nhiên có phần bị bỏ, so với ảnh: không được mất thân bài. Lấy thêm trang có chú thích mà không bị bỏ để đo phần sót.
4. Sửa, tăng `CLEAN_VERSION`, thêm test, quay lại bước 1.

**Điều kiện dừng** (đề xuất của Claude): hai vòng liên tiếp với seed khác nhau mà đọc tay không thấy thêm lỗi có tính hệ thống; không trang nào trong 50 trang soát bị mất thân bài; số của `suspects` không tăng so với mốc; test đạt. Báo cáo phải nói rõ lỗi nào còn sót và mới chạy trên mẫu.

### M5. Chạy cả kho stbook (**xong 2026-12-10..11**; mọi quyết định SB-01..SB-14 đã chốt)

> **Trạng thái 2026-12-17**: bản CPU đã chạy cả kho, 16 phần, `processed/stbook_full_summary.json`: 134.008 đoạn, giữ **121.113 đoạn / 138,68M token** (loại 10.082 chất lượng, 2.813 trùng); đã giao MinIO `processed/stbook/cpu/` (16 file) + raw bổ sung (NS-96), chưa lên HF. Bước 4 dưới đây (đẩy) đã làm theo quy tắc raw + processed (NS-96); README `README_stbook.md` chưa có. Còn: 43 cuốn chưa OCR và OCR lại bằng cascade (`STBOOK_OCR.md`).


1. Kiểm bố cục trang còn đủ: `uv run --no-sync python scripts/stbook/build_layout.py --data-root data --status` (701 cuốn, `LAYOUT_VERSION` 5). Thiếu thì chạy lại không có `--status` (khoảng 6 phút, chạy tiếp được).
2. Chạy chia 16 phần theo cuốn (mỗi cuốn vào phần `sha256("<slug>/<product_id>.json") % 16`), CPU:
   `source /home/jovyan/dinh/env.sh && export HF_HUB_OFFLINE=1; make pipeline-cpu ROOT=data SOURCES=stbook SHARDS=16 JOBS=16`
   Lệnh tự chạy: từng phần (tới dedup vòng 1) -> `dedup_global.py` (vòng 2, so cả với các nguồn khác trong `state/dedup_index/`) -> content -> finalize (`--global-verdict`) -> bảng tổng hợp `processed/stbook_full_summary.json`. Kết quả từng phần ở `processed/pipeline_runs/stbook_full_s<i>of16/`.
   Đo thử 2026-12-09 (phần 0 và 1 trên 16, chạy song song): mỗi phần khoảng 40 cuốn, hết khoảng 5 phút, RAM đỉnh 1,5 GB, khoảng 7.500 đoạn trước lọc. Cả 16 phần song song ước khoảng 6 phút và khoảng 25 GB RAM (chưa đo, chỉ suy ra).
3. Sau khi chạy: `scripts/stbook/review_run.py stats|suspects <run>` so với mẫu `stbook_st4` (footnote_cite ~0, note_mark rất ít); đọc tay vài chục đoạn.
4. Dedup với các nguồn khác (`dedup_global.py`) và đẩy HF / MinIO **chỉ khi chủ dự án bảo** (README `docs/sources/read_me/README_stbook.md` cần viết khi đẩy HF).
5. Chưa làm được trên CPU: 43 cuốn chưa OCR; các lỗi còn sót ở M2 chờ OCR lại (`docs/sources/STBOOK_OCR.md`).


---

## N. Nguồn mới sau 2026-12-08: HPLT 2.0 / 3.0, `bkai_news`, `tmnam20_news`, `medical_vi`, `cbba`, `ccnews` (ghi 2026-12-17)

Quy trình mỗi nguồn: `docs/design/QUY_TRINH_XU_LY_NGUON.md` (NS-98). Số token Qwen3 sau dedup toàn cục, mọi ngôn ngữ. Các nguồn này **chưa** nằm trong tổng 97,74 tỷ của `BAO_CAO_TOKEN_2026-12-08.html`.

| Mã | Nguồn / việc | Trạng thái 2026-12-17 |
|---|---|---|
| N-01 | `bkai_news` (BKAINewsCorpus, NS-97; `docs/sources/BKAI_NEWS.md`): adapter, làm sạch (CLEAN_VERSION 4), ưu tiên 9, `min_words` 60, chia phần theo row group | ☑ chạy cả kho 2026-12-13: **10.733.366 đoạn / 7,45 tỷ token**; giao MinIO raw + `processed/bkai_news/cpu/` (khớp byte); không lên HF (NS-70); local đã dọn (NS-101) |
| N-02 | `tmnam20_news` (tmnam20/Vietnamese-News, NS-99; `docs/sources/TMNAM20_NEWS.md`): chỉ đọc 8 thư mục báo (`all/` là bản chép), ưu tiên 10, `fuzzy_min_words` 320 (CLEAN_VERSION 8) | ☑ chạy cả kho 2026-12-13: **864.853 đoạn / 0,67 tỷ token**; giao MinIO như N-01; dedup toàn cục chung 2 nguồn bằng `scripts/dedup_global_scale_seq.py --interleave --no-thp` (bản `dedup_global_scale.py` kẹt ở 228 triệu văn bản, NS-100); mức gộp nhầm fuzzy 3,3% trong tin tức được chủ dự án chấp nhận (NS-102) |
| N-03 | `hplt2_vi` (HPLT 2.0 `vie_Latn`, NS-81, NS-103, NS-104; `docs/sources/HPLT2.md`): làm sạch, cắt khối "Tin liên quan", che thông tin cá nhân, lọc trang cửa (`doorway`), ưu tiên 11 | ☑ chạy cả kho 2026-12-14..16 (1.000 phần): **57.546.648 đoạn / 50,23 tỷ token**; MinIO `processed/hplt2_vi/cpu/` (1.000 file, 62,2 GiB) + `interim/hplt2_vi/` (NS-109), raw lên MinIO (NS-106); `clean.parquet` còn giữ local chờ chủ dự án kiểm; chưa lên HF |
| N-04 | HPLT 3.0 `vie_Latn` (NS-81, NS-89; worktree `/home/jovyan/dinh/vi-corpus-etl-hplt3`, nhánh `hplt3_vi`, dữ liệu `/var/tmp/hplt3`) | ◐ đang chạy cả kho ở worktree riêng (chưa commit); còn dedup toàn cục và giao MinIO; chưa có số token |
| N-05 | `medical_vi` (`quannguyen204/vietnamese_medical_corpus_dataset`, NS-88; nhánh `medical_vi`, `docs/sources/MEDICAL_VI.md` ở nhánh đó) | ☑ trên nhánh: chạy cả kho 16 phần, **76.720 đoạn / 80,81 triệu token**, đã giao MinIO; **chưa merge vào `pipeline`**. Đã đánh lại số NS thành NS-112..NS-114 trên nhánh đó (trùng NS-109 / NS-110 của nhánh khác, 2026-12-17) |
| N-06 | `cbba` (`tmquan/cbba-toaan-gov-vn`, bản án congbobanan.toaan.gov.vn, NS-88): `scripts/cbba/download.py` (ghim revision, chỉ `documents-*`), `vi_corpus/cbba/` | ◐ chưa commit; `data/raw/cbba_toaan/` đã có 16 file `documents-*.parquet` (4,4 GB); chưa có adapter chạy / pipeline; cần đo trùng với `anle` và `phap_luat` |
| N-07 | `ccnews` (`stanford-oval/ccnews`, NS-88): `scripts/ccnews/download.py` | ◐ chưa commit; `data/raw/ccnews_vi/` đang tải (theo `SOURCES.md` 2026-12-17); chưa có adapter; ưu tiên dành sẵn 8 (NS-97) |
| N-08 | Các nguồn NS-88 / NS-89 chưa làm: TCVN / QCVN của `thuvienphapluat-vn-vbpl`, `thuvienphapluat-vn-hdpl`, `Symato/KB_tve-selected-books`, `thailevann/10000_Vietnamese_Books`, `VLUS06/VietOnlineNews`, FineWeb2-HQ, Viettel curated, binhvq (giả định `truongpdd/vietnews-dataset`, NS-92), OSCAR 23.01 (gated), `luanvan_vnu` (NS-71) | ⬜ chưa tải / chưa code; làm từng nguồn một theo NS-90 |
| N-09 | Stage `content` tầng mô hình (LLM gán nhãn mẫu -> huấn luyện bộ phân loại nhỏ -> chấm cả kho, NS-91; quảng cáo và thù ghét lọc luôn, NS-93 / NS-94; chạy thử 1 triệu đoạn, agent kiểm 1.000-5.000 đoạn, người kiểm 100 đoạn) | ⬜ chưa code; chưa chốt: lọc chính trị nhạy cảm, 1-2,5 ngày 4 GPU |
| N-10 | Log MLflow cho mọi training / thí nghiệm (NS-107, NS-108; `VNPTAI_CODE=vnptai-2026-cnai-llm-genai02`) | ☑ `vi_corpus/common/tracking.py`, gắn vào `scripts/finepdfs/filter.py --step train` và `scripts/ocr_bakeoff/score.py`; pipeline ETL không log |
