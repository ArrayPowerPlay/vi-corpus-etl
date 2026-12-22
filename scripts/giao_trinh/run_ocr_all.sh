#!/usr/bin/env bash
# OCR toàn bộ trang còn chờ của giáo trình bổ sung (v1 rồi v2) bằng Qwen3.5-9B trên 4 GPU, tự chạy lại khi một lượt hỏng (GB-17).
#
# Mỗi lượt gọi scripts/giao_trinh/run_extract_vlm.sh cho từng thư mục raw. Cơ chế giữ tiến độ có sẵn:
#   - file đã có checkpoint (interim/giao_trinh_text/<sha256>.json) và không còn trang needs_ocr thì bỏ qua;
#   - trang đã OCR được ghi vào interim/giao_trinh_ocr_cache/ sau mỗi 32 trang hoặc 60 giây, nên cuốn dài bị ngắt chỉ mất tối đa chừng ấy;
#   - server vLLM chết giữa chừng thì tiến trình của GPU đó dừng (không bỏ trang âm thầm), các GPU khác chạy tiếp.
# Script này thêm: lượt nào có tiến trình lỗi thì dọn server vLLM còn sót của chính lượt đó (cổng 8100 + số GPU), chờ một chút rồi chạy lại,
# tối đa MAX_ROUNDS lượt cho mỗi thư mục. Cả máy / workload bị tắt thì chạy lại đúng lệnh cũ: phần đã làm được giữ nguyên.
#
# Dùng (từ gốc repo, trong tmux hoặc nohup):
#   DATA_ROOT=/duong/dan/data VLLM_BIN=/duong/dan/vllm ./scripts/giao_trinh/run_ocr_all.sh
# GB-20: thêm phần giao_trinh (raw gốc đã xoá ở máy, NS-105; chỉ tải lại các file có trang cần OCR lại, thư mục không có thì bỏ qua).
# Biến tuỳ chọn: PARTS (mặc định "giao_trinh giao_trinh_bo_sung_v1 giao_trinh_bo_sung_v2"), MAX_ROUNDS (mặc định 5), SERVER_TIMEOUT (mặc định 7200),
# FORCE_OCR_LIST_V1 (mặc định $DATA_ROOT/state/giao_trinh_bo_sung_v1/force_ocr_list.txt nếu có), cùng mọi biến của run_extract_vlm.sh (GPUS, TIERS, ...).
set -uo pipefail

DATA_ROOT="${DATA_ROOT:-${SEA_DATA_ROOT:-data}}"
PARTS="${PARTS:-giao_trinh giao_trinh_bo_sung_v1 giao_trinh_bo_sung_v2}"
MAX_ROUNDS="${MAX_ROUNDS:-5}"
GPUS="${GPUS:-0 1 2 3}"
export SERVER_TIMEOUT="${SERVER_TIMEOUT:-7200}"
FORCE_V1="${FORCE_OCR_LIST_V1:-$DATA_ROOT/state/giao_trinh_bo_sung_v1/force_ocr_list.txt}"
HERE="$(cd "$(dirname "$0")" && pwd)"

cleanup_servers() {
  # Dọn server vLLM còn sót của lượt vừa rồi: chỉ tiến trình "vllm serve" lắng nghe đúng các cổng 8100 + số GPU của script này.
  for g in $GPUS; do
    for pid in $(pgrep -f "vllm serve .*--port $((8100 + g))( |$)" || true); do
      echo "  dọn server vLLM còn sót: pid $pid (cổng $((8100 + g)))"
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null
    done
  done
  sleep 20
  for g in $GPUS; do pkill -KILL -f "vllm serve .*--port $((8100 + g))( |$)" 2>/dev/null; done
}

overall=0
for part in $PARTS; do
  root="$DATA_ROOT/raw/$part"
  [ -d "$root" ] || { echo "### Bỏ qua $part: không có $root"; continue; }
  unset FORCE_OCR_LIST
  if [ "$part" = giao_trinh_bo_sung_v1 ] && [ -f "$FORCE_V1" ]; then export FORCE_OCR_LIST="$FORCE_V1"; fi
  ok=0
  for round in $(seq 1 "$MAX_ROUNDS"); do
    echo "### $(date '+%F %T') $part: lượt $round/$MAX_ROUNDS (FORCE_OCR_LIST=${FORCE_OCR_LIST:-không})"
    ROOT="$root" "$HERE/run_extract_vlm.sh"
    rc=$?
    if [ "$rc" = 0 ]; then ok=1; echo "### $(date '+%F %T') $part: xong"; break; fi
    echo "### $(date '+%F %T') $part: lượt $round lỗi (mã $rc); dọn server rồi chạy lại (phần đã OCR nằm trong cache, không làm lại)"
    cleanup_servers
    sleep 60
  done
  if [ "$ok" != 1 ]; then overall=1; echo "!!! $part vẫn lỗi sau $MAX_ROUNDS lượt: xem $DATA_ROOT/logs/giao_trinh_extract_gpu*.out"; fi
done
exit $overall
