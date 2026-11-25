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

> Thêm 2026-11-20. Căn cứ: `docs/sources/VBPL_CRAWL_REPORT.html` (khảo sát + số đo), quyết định NS-23 / NS-24 trong `DECISION_LOG.md`. Chủ dự án chốt: **dùng JSON gateway, không tuân thủ `robots.txt` để tối ưu thời gian**, viết một script tải toàn bộ raw. Phiên sau chạy crawl. Mã V-xx là mã việc, không trùng mã quyết định.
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
| K-29 | **Giữ hay lọc bản dịch tiếng Anh `vbpqta_*`** (10.953 văn bản, 0% ký tự tiếng Việt) | Vẫn tải raw (raw là bản gốc); lọc ở giai đoạn `language` của pipeline | 🟡 2026-11-25: tạm giữ, chốt sau, khả năng cao là bỏ (NS-37) |
| K-30 | **`legacy_content` của dataset HF** (518.235 văn bản chữ thuần; 400.211 ID không có trên site hiện tại, trong đó chỉ 1 ID có trên sitemap): lấy hay bỏ | Chưa kiểm. Đo trước: so `document_number` với `so_ky_hieu` đã gộp, đọc ~30 văn bản xem là văn bản cũ hết hiệu lực hay rác, so trùng chữ với bản mới (dedup vòng 2 sẽ xử lý phần trùng) | ☑ 2026-11-25: chốt LẤY HẾT, dedup lọc sau (NS-38; trước đó NS-36); đã tải `legacy/` (`raw/phap_luat_legacy/legacy/`) và chạy `scripts/phap_luat/check_legacy.py` (kết quả `processed/phap_luat_legacy_check/`). Số đo: ID legacy KHÔNG cùng hệ với ID hiện tại (118.390 ID trùng nhưng chỉ 3 cùng số hiệu) nên không ghép theo ID; ghép theo số hiệu + ngày: 128.553 đã có bản hiện tại (mẫu 1.000: 47% gần như trùng, 19% trùng một phần, 27% khác hẳn, 7% bản hiện tại rỗng), 88.881 trùng số hiệu khác ngày, 301.167 chỉ có ở legacy (≈ 3,9 tỉ ký tự, 221 văn bản < 200 ký tự); trùng nội bộ legacy chỉ 118 văn bản. Adapter ingest xong (V-26). Thử dedup mờ của pipeline (`check_legacy.py --dedup-probe`, 1.000 cặp cùng số hiệu + ngày): 452 nối cùng họ (Jaccard ≥ 0,8), 209 ở 0,5–0,8, 74 ở 0,2–0,5, 265 < 0,2 (phần lớn là hai văn bản khác nhau trùng số hiệu + ngày); 794 cặp bao hàm ≥ 0,9 một chiều nào đó, trong đó 343 cặp fuzzy KHÔNG nối, chỉ L1 (bao hàm theo đoạn) có thể bắt, chưa đo L1 trên cặp thật |
| K-31 | **Ngưỡng "site ngắn hơn dataset"** của quy tắc 4 (đề xuất: 20%, giữ bản dài hơn + gắn cờ) | Chốt sau V-24 khi đã xem tay ~30 văn bản | ☑ 2026-11-25: chốt 20% (NS-36) |

