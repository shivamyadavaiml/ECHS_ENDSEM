#!/usr/bin/env bash
# ==============================================================================
# Smart City Streetlight Dimming Matrix - NVIDIA Jetson Orin Nano Runner
# ==============================================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR" || exit 1

# Default settings
SOURCE="${1:-file}"
VIDEO="${2:-data/sample_videos/real_night_traffic.mp4}"
BACKEND="${3:-ultralytics}"
PORT="${4:-8000}"
HARDWARE="${5:-jetson_gpio}"

echo "=========================================================="
echo " Starting Smart City Streetlight Dimming Matrix on Jetson"
echo " Target IP:    $(hostname -I | awk '{print $1}')"
echo " Dashboard:    http://$(hostname -I | awk '{print $1}'):$PORT"
echo " Video Source: $SOURCE ($VIDEO)"
echo " Vision Engine:$BACKEND"
echo " Hardware Mode:$HARDWARE"
echo "=========================================================="

python3 main.py \
    --source "$SOURCE" \
    --video-file "$VIDEO" \
    --backend "$BACKEND" \
    --hardware "$HARDWARE" \
    --port "$PORT"
