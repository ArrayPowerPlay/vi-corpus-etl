"""
Crawl `vbpl.vn` (CSDL quốc gia về văn bản pháp luật) về `<data-root>/raw/vbpl/` và gộp với dataset HF `phap_luat`.

Căn cứ: NS-23 / NS-24 / NS-31 trong `docs/project/DECISION_LOG.md`, danh sách việc V-01…V-26 trong `docs/project/TASKS.md`,
khảo sát `docs/sources/VBPL_CRAWL_REPORT.html`.

Các module:
    sitemap   tải + đọc sitemap (36 file), danh sách ID
    client    HTTP client: UA tự khai, token bucket, backoff, chốt chặn 403 (WAF)
    manifest  `raw/vbpl/manifest.jsonl`: nhật ký từng văn bản, đọc lại để chạy tiếp
    ssr       parser trang chi tiết SSR (luồng RSC của Next.js) cho đường dự phòng / đối chiếu
    crawler   các bước tải: JSON gateway, PDF, SSR dự phòng, đối chiếu SSR
    reader    đọc lại raw (JSON, HTML) và đổi HTML thành chữ để so sánh
    compare   V-20: so sitemap với dataset HF
    merge     V-23: gộp site + dataset HF theo quy tắc NS-31
    cli       tham số dòng lệnh của `scripts/vbpl/crawl.py`
"""
