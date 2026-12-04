"""
FinePDFs (`finepdfs_edu_vi`, `finepdfs_vi`): adapter ingest, chẻ trang và bộ lọc chủ đề (F2, chạy 4 GPU).

Thiết kế: docs/design/FinePDFs.md. Phần ingest (layout, pages, records) chỉ cần CPU và pyarrow; phần lọc chủ đề
(catalog, topic_*, vllm_fleet, gpu_pool) nhập torch / vLLM muộn nên import gói này không tốn thời gian.
"""
