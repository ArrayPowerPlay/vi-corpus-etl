# Inspect tulieuvankien.dangcongsan.vn (bản ghi dở, 2026-12-02)

> **Trạng thái 2026-12-17 (bản ghi dưới đây là khảo sát ngày 2026-12-02, phần "chưa làm" ở trên đã cũ)**: crawl xong 2026-12-02 (NS-50; robots `Disallow` cho PDF/doc bị bỏ qua theo quyết định chủ dự án): 8.315 file / 26,1 GB + 3.790 trang HTML, `index.jsonl` 14.862 bản ghi. CPU run `tlvk_full_20261204` (NS-56, TL-20/TL-21, text layer, TCVN3 -> Unicode, docx): 94.439 đoạn / 3.888 văn bản / 112,99M token Qwen3; đã đẩy HF (private, config `tulieuvankien`) và MinIO `processed/tulieuvankien/cpu/`. Raw local đã xoá 2026-12-14 (NS-105, còn MinIO). Chưa làm: OCR 130.805 trang scan (TL-22), 425 file `.doc` lỗi vì thiếu `libreoffice-writer`, dedup QPPL với `phap_luat`, che email (PII), stage `content` (nguồn nằm trong `exempt_sources`), quyền (K-45). Xem `docs/sources/read_me/README_tulieuvankien.md`, `docs/project/TASKS.md` mục G.

Yêu cầu của chủ dự án: xuất 1 file .html mô tả nguồn (nội dung, lượng văn bản/file, token ước tính, chiến lược crawl + so sánh các cách + thử bypass, khả thi không, crawl full mất bao lâu, lưu ý khi xử lý). **Đã viết `TULIEUVANKIEN_INSPECT.html` (2026-12-02)**; file này giữ số liệu thô. Đã xong: liệt kê 14.862 URL (widget hỗn hợp), mẫu token HTML, so sánh chiến lược. **Chưa làm:** burst test rate limit (bị chặn trong phiên, ngưỡng 429 chưa biết), ghi DECISION_LOG (chờ chủ dự án chốt robots/PDF + registry).

Thư mục làm việc (scratchpad, có thể bị dọn): `/tmp/claude-0/-home-jovyan-dinh-vi-corpus-etl/7f0d71c8-9e80-4a82-bbfe-c69bdd79118b/scratchpad/tlvk/`
Script: `lib.py` (đọc cấu hình module + gọi redraw), `inventory2.py`, `sample_docs.py`, `measure_docs.py`, `books.py`, `measure_books2.py`, `enum_all.py`. Kết quả: `inventory2.json`, `doc_sample.json`, `measure_docs.json`, `books.json`, `measure_books2.json`/`measure_books3.json`, `enum_all.json` + `enum_all.log` (đang chạy nền, PID 3571547, tự ghi `DONE` khi xong; ~1.251 trang × 0,5 s ≈ 15 phút).

## 1. Nền tảng và kỹ thuật
- CMS "VHV" (jQuery, module `Content.Listing`). Trang chủ/chuyên mục render server-side, **danh sách phân trang bằng AJAX**.
- Endpoint phân trang (POST, không cần cookie, không cần token):
  `POST /?module=Content.Listing&moduleId=<id>&cmd=redraw&url_mode=&submitFormId=<id>&moduleId=<id>&page=<tên page>&site=3000006`
  body = cấu hình module (base64 `decode64('...')` trong HTML trang chuyên mục, bỏ `totalItems/index/path`) + `pageNo` + `itemsPerPage`. Tên `page`: `documentList`, `Article.News.list`, `Article.Book.list`...
- `itemsPerPage` lớn (200–1357) trả về nhưng **thiếu dòng** (chỉ ~330/1357 có link .html); dùng đúng 30/trang (hoặc mặc định) là đủ và đầy đủ (trang 46/46 có 7 dòng, tổng 1357).
- Có widget "Bài viết hỗn hợp" `/chu-chuong-chinh-sach-moi` (module id 15, **15.006 mục**, 12/trang, 1.251 trang, sắp theo `totalViews DESC`), dường như là chỉ mục gộp toàn site (gồm cả văn bản, sách, lãnh đạo). Đang kiểm chứng bằng `enum_all.py`.
- Không có sitemap (`/sitemap.xml` rỗng, `sitemap_index.xml` là soft-404 trả 200, `/rss` 302 -> 404).
- WAF: cookie `TS0157dd00` (F5) + `AUTH_BEARER_default` (JWT 1 giờ) nhưng **không chặn**: UA curl / python-requests / Googlebot / rỗng đều 200; POST không cookie vẫn 200. Chưa thấy 429/403 ở ~2–4 req/s liên tục (~10 phút). Chưa chạy burst test cao hơn.
- Có 2 kiểu URL: mới `/<chuyên mục>/<slug>.html` và cũ (migrate) `/van-kien-tu-lieu-ve-dang/.../<slug>-<id số>` (id cũ như -4122).

## 2. robots.txt (quan trọng)
`User-agent: *` + `Disallow: /*.pdf$ /*.doc$ /*.docx$ /*.xls$ /*.xlsx$ /*.gif$ /*.txt$` (hoa/thường). Tức là **toàn bộ nội dung văn bản chính (PDF) bị robots cấm**; HTML bài viết không bị cấm. Trang chi tiết văn bản nhúng PDF qua `/3rdparty/pdfjs/web/viewer.html?file=/upload/...pdf` (viewer không bị cấm nhưng đây là lách về hình thức). Quyết định tuân thủ/xin phép cần chủ dự án chốt (cân nhắc email xin phép như các nguồn khác trong `docs/sources/`). Trong lúc đo đã tải ~24 PDF mẫu + 4 tập sách để đo, ghi rõ trong báo cáo.

## 3. Kiểm kê (từ `inventory2.json`, 187 chuyên mục)
| Nhóm | Số mục | Ghi chú |
|---|---|---|
| Văn bản QPPL (`102000093`) | 8.495 | PDF scan là chính, trùng nhiều với vbpl.vn đã crawl |
| Văn bản của Đảng (`102000092`) | 1.357 | 2017→2026; ~32% không có tệp (chỉ metadata) |
| Nghị quyết của Chính phủ (`102000095`) | 604 | PDF scan |
| Văn bản chỉ đạo điều hành (`102000094`) | 320 | ~45% không có tệp |
| Sách (Article.Book) | 257 mục / 231 link PDF / 184 PDF duy nhất | VK Đảng toàn tập 69, Mác 54, Ăngghen 54 (cùng bộ "Mác–Ăngghen toàn tập", 0 trùng tên file, có thể trùng nội dung, cần kiểm), Lênin 54, HCM 15, lịch sử Đảng 3 + biên niên 8 (không có PDF); tổng ~1,47 GB (đã tính trùng) |
| Tin/bài HTML theo chuyên mục (hội nghị BCH TW từng khóa, hồ sơ sự kiện, châu lục...) | ~2.741 tin tổng + nhiều chuyên mục con | nội dung inline trong `div.article-content` |
| Ủy viên TW / Lãnh đạo | ~1.153 + ~187 | tiểu sử HTML |
| Tin chủ trương chính sách mới | ~697 | HTML |

## 4. Đo lường
- **Văn bản PDF (mẫu 23 PDF duy nhất)**: ~90% là **ảnh scan không có lớp text** (producer Kodak/WinSoftMagic/HP Scan/KONICA...), chỉ ~2/23 có text layer (VGCA-signed, Aspose.Words) -> cần OCR (cascade VLM của repo). Số trang trung vị: QPPL 38 (mẫu nhỏ, lệch bởi 1 file 337 trang), Đảng 9, CP 8,5, chỉ đạo 4. Ước tính thô ~450 token/trang: QPPL ~130M (khoảng 80–300M, sai số lớn), Đảng ~4,5M, CP ~2,2M, chỉ đạo ~0,4M.
- Văn bản không có tệp: trang chi tiết chỉ có metadata ("File đính kèm: ---"), không có thân bài -> bỏ hoặc chỉ giữ metadata (QPPL 6%, Đảng 32%, CP 4%, chỉ đạo 45%).
- Một số văn bản là .doc/.docx (QPPL ~6%).
- **Sách PDF**: có text layer nhưng là **font cũ TCVN3 (garbled kiểu "th¾ng lîi")**; dùng `vi_corpus/common/pdf_text.page_text(..., tcvn3_all=True)` + `tcvn3_to_unicode` đổi đúng. Bộ VK Đảng toàn tập cần `tcvn3_all=True` (auto-detect theo trang không đổi hết). Mẫu 4 tập (Qwen3-0.6B, sau đổi): VKĐTT t34 276 trang 265K token; Mác t26 437 trang 533K; Lênin t51 374 trang 412K; HCM t12 843 trang 367K (0,30–0,38 token/ký tự). Ước tính cả bộ ~80–120M token (điểm ~95M; trừ trùng Mác/Ăngghen có thể ~70M).
- Tin HTML: **chưa đo** token (cần lấy mẫu ~40 bài từ `enum_all.json`, chia theo prefix URL).
- Tốc độ quan sát: GET trang ~0,25–0,6 s; POST redraw ~0,4–1,6 s.

## 5. Còn phải làm (thứ tự)
1. Chờ `enum_all.log` ra `DONE`; so số URL với tổng theo chuyên mục (có phủ hết 15.006 không; trùng; phân loại theo prefix URL: văn bản / sách / lãnh đạo / tin / hội nghị).
2. Lấy mẫu ~40 bài tin + tiểu sử HTML: đo ký tự, token (Qwen3-0.6B, `HF_HUB_OFFLINE=1`), kiểm trùng nội dung với footer/sidebar (selector `div.article-content`).
3. Burst test rate limit ngắn (vd 5 → 10 → 20 req/s trong ~15 s trên endpoint redraw nhẹ) để biết ngưỡng 429/403; thử HTTP/2, có/không cookie, header Referer/X-Requested-With (chỉ ghi nhận, nếu không bị chặn thì "không cần bypass").
4. Thử thêm các chiến lược liệt kê để so sánh: (a) theo từng chuyên mục (46 trang x 30 cho Đảng...), (b) widget hỗn hợp 15.006, (c) quét id số của URL cũ, (d) tìm kiếm `keyword`/bộ lọc `filters[issueTime]`; chọn tối ưu (dự kiến: redraw theo chuyên mục + widget hỗn hợp để đối chiếu).
5. Ước thời gian crawl full: danh mục ~1.251 trang x ~0,7 s ≈ 15 phút; chi tiết ~15k trang x 0,5 s ≈ 2–2,5 h (1 luồng, 2 req/s); PDF ~10k tệp ~ 40–50 GB? (tính lại từ HEAD `Content-Length`; cần quyết robots); OCR tính theo trang (repo: ~1,55 trang/s/GPU, 4 GPU) -> với ~600k–1M trang QPPL là chục giờ, nên ưu tiên văn bản Đảng + sách.
6. Viết file `.html` báo cáo (đặt trong `docs/sources/`, ví dụ `TULIEUVANKIEN_INSPECT.html`, tham khảo `VBPL_CRAWL_REPORT.html`), nội dung: mô tả, bảng lượng, token, so sánh chiến lược, khả thi, thời gian, lưu ý xử lý.
7. Ghi quyết định vào `docs/project/DECISION_LOG.md` sau khi chủ dự án chốt (robots/PDF, có đưa nguồn vào registry không).

## 6. Lưu ý xử lý dữ liệu (đã biết)
- Tuân thủ robots (PDF bị cấm) và quyền: văn bản QPPL/Đảng là văn bản công khai nhưng cần xác nhận pháp lý; ghi `rights_status` rõ.
- QPPL trùng nhiều với `phap_luat`/`vbpl` đã có: dedup theo số hiệu + năm + ngày ban hành (xem `SourceProfile.dedup_ident`).
- Sách: font TCVN3 phải đổi trước khi chunk/đếm token; có số trang in ở đầu trang ("449 450"), header/footer lặp (dùng `lines.py`); kiểm trùng Mác/Ăngghen.
- PDF scan: OCR bằng cascade VLM, chú ý chữ ký số/tem/dấu đỏ, bảng; văn bản cũ trước 2000.
- Các trang chi tiết mang sidebar "Văn bản khác"/menu lớn: chỉ lấy `div.article-content` hoặc PDF của văn bản, không lấy toàn trang.
- Trang không có tệp -> chỉ metadata, không đưa vào corpus văn bản.
