#!/usr/bin/env bash
# ==============================================================================
# Start Smart City Streetlight Dimming Matrix Service on Jetson Orin Nano
# ==============================================================================

pkill -9 -f "main.py" 2>/dev/null || true
sleep 1

cd /home/ayushpandey/ECHS_ENDSEM || exit 1

# Launch detached with /dev/null stdin so SSH logout cannot terminate it
nohup python3 main.py \
    --source file \
    --video-file data/sample_videos/real_night_traffic.mp4 \
    --backend ultralytics \
    --hardware jetson_gpio \
    --port 8000 </dev/null > /home/ayushpandey/ECHS_ENDSEM/app.log 2>&1 &
PID=$!
disown "$PID" 2>/dev/null || true

echo "Started Smart City Streetlight Matrix PID: $PID (Hardware: jetson_gpio)"
sleep 4

if ps -p "$PID" >/dev/null; then
    echo "Service is actively running on Jetson!"
else
    echo "Failed to start. Check /home/ayushpandey/ECHS_ENDSEM/app.log"
fi
