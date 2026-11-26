"""
Performance Benchmarking Script for Jetson Orin Nano.
Measures End-to-End Latency (ms), Pipeline Stage Breakdown, and Throughput (FPS).
"""

import os
import sys
import time
import argparse
import yaml
import numpy as np

# Ensure repository root is in python path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.vision.camera_stream import CameraStream
from core.vision.detector import ObjectDetector
from core.vision.tracker import ObjectTracker
from core.vision.zone_mapper import ZoneMapper
from core.matrix.dimming_engine import DimmingMatrixEngine
from core.matrix.energy_calculator import EnergyAnalytics

def run_benchmark(num_frames: int = 300, config_path: str = "config/default_config.yaml"):
    print("=" * 60)
    print("SMART STREETLIGHT MATRIX - JETSON ORIN NANO BENCHMARK")
    print("=" * 60)

    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    camera = CameraStream(config)
    detector = ObjectDetector(config)
    tracker = ObjectTracker(config)
    zone_mapper = ZoneMapper("config/matrix_layout.json")
    dimming_engine = DimmingMatrixEngine(config)
    dimming_engine.register_poles(zone_mapper.pole_order)
    energy_calc = EnergyAnalytics(config)

    print(f"Vision Backend: {detector.active_backend.upper()}")
    print(f"Benchmarking across {num_frames} frames...\n")

    latencies_ingest = []
    latencies_detect = []
    latencies_track = []
    latencies_zone = []
    latencies_dimming = []
    latencies_total = []

    dimmings = {pid: 15.0 for pid in zone_mapper.pole_order}

    # Warmup
    for _ in range(20):
        ret, frame, syn = camera.read(dimmings)
        dets = detector.detect(frame, syn)
        trks = tracker.update(dets)

    for i in range(num_frames):
        t0 = time.time()
        
        # 1. Ingest
        t_ingest_start = time.time()
        ret, frame, syn = camera.read(dimmings)
        t_ingest = (time.time() - t_ingest_start) * 1000.0

        # 2. Detect
        t_det_start = time.time()
        dets = detector.detect(frame, syn)
        t_det = (time.time() - t_det_start) * 1000.0

        # 3. Track
        t_trk_start = time.time()
        trks = tracker.update(dets)
        t_trk = (time.time() - t_trk_start) * 1000.0

        # 4. Zone Mapping
        t_zone_start = time.time()
        pmap = zone_mapper.map_presence(trks)
        t_zone = (time.time() - t_zone_start) * 1000.0

        # 5. Dimming & Energy
        t_dim_start = time.time()
        dimmings = dimming_engine.update(pmap)
        energy_calc.update(dimmings)
        t_dim = (time.time() - t_dim_start) * 1000.0

        total_t = (time.time() - t0) * 1000.0

        latencies_ingest.append(t_ingest)
        latencies_detect.append(t_det)
        latencies_track.append(t_trk)
        latencies_zone.append(t_zone)
        latencies_dimming.append(t_dim)
        latencies_total.append(total_t)

    fps = 1000.0 / np.mean(latencies_total)

    print("-" * 60)
    print("BENCHMARK RESULTS SUMMARY:")
    print("-" * 60)
    print(f"Overall Throughput:      {fps:.2f} FPS")
    print(f"Total Mean Latency:      {np.mean(latencies_total):.2f} ms (p95: {np.percentile(latencies_total, 95):.2f} ms)")
    print(f"  ├─ Frame Ingestion:    {np.mean(latencies_ingest):.2f} ms")
    print(f"  ├─ Object Detection:   {np.mean(latencies_detect):.2f} ms")
    print(f"  ├─ Spatial Tracking:   {np.mean(latencies_track):.2f} ms")
    print(f"  ├─ Zone Mapping:       {np.mean(latencies_zone):.2f} ms")
    print(f"  └─ Dimming & Energy:   {np.mean(latencies_dimming):.2f} ms")
    print("=" * 60)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=300)
    args = parser.parse_args()
    run_benchmark(num_frames=args.frames)
