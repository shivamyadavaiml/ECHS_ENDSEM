import os
import sys
import time
import yaml
import argparse
import asyncio
import threading
import logging
import cv2
import numpy as np

from core.vision.camera_stream import CameraStream
from core.vision.detector import ObjectDetector
from core.vision.tracker import ObjectTracker
from core.vision.zone_mapper import ZoneMapper
from core.matrix.dimming_engine import DimmingMatrixEngine
from core.matrix.energy_calculator import EnergyAnalytics
from core.matrix.hardware_controller import HardwareController
from core.telemetry.metrics_logger import MetricsLogger
from web_dashboard.app import DashboardServer

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("SmartStreetlightMatrix")

class SmartStreetlightPipeline:
    def __init__(self, config_path: str, matrix_path: str, args):
        self.config_path = config_path
        self.matrix_path = matrix_path
        self.args = args

        # 1. Load Configurations
        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        # Apply CLI overrides if provided
        if args.source:
            self.config["camera"]["stream_type"] = args.source
        if args.camera_idx is not None:
            self.config["camera"]["usb_device_index"] = args.camera_idx
        if args.rtsp_url:
            self.config["camera"]["rtsp_url"] = args.rtsp_url
        if args.video_file:
            self.config["camera"]["file_path"] = args.video_file

        if args.backend:
            self.config["vision"]["backend"] = args.backend
        if args.hardware:
            self.config["hardware"]["mode"] = args.hardware

        if args.clock:
            self.config["schedule"]["clock_mode"] = args.clock
        if args.time:
            self.config["schedule"]["manual_time"] = args.time

        # 2. Initialize Subsystems
        logger.info("Initializing Vision & Dimming Subsystems...")
        self.camera = CameraStream(self.config)
        self.detector = ObjectDetector(self.config)
        self.tracker = ObjectTracker(self.config)
        self.zone_mapper = ZoneMapper(matrix_path)
        
        self.dimming_engine = DimmingMatrixEngine(self.config)
        self.dimming_engine.register_poles(self.zone_mapper.pole_order)
        
        self.energy_calc = EnergyAnalytics(self.config, num_poles=len(self.zone_mapper.pole_order))
        self.hardware = HardwareController(self.config)
        self.telemetry = MetricsLogger() if self.config.get("system", {}).get("enable_telemetry", True) else None

        # State tracking
        self.is_running = False
        self.fps = 0.0
        self.current_dimmings = {pid: 15.0 for pid in self.zone_mapper.pole_order}
        self.latest_annotated_frame = None
        self.latest_telemetry_packet = {}
        self.server = None

    def run(self):
        self.is_running = True
        logger.info("=" * 65)
        logger.info("SMART CITY STREETLIGHT DIMMING MATRIX RUNNING")
        logger.info(f"Target Platform: NVIDIA Jetson Orin Nano | Mode: {self.config['hardware']['mode']}")
        logger.info(f"Camera Stream:   {self.camera.stream_type}")
        logger.info(f"Vision Backend:  {self.detector.active_backend.upper()}")
        logger.info(f"Web Dashboard:   http://0.0.0.0:{self.args.port}")
        logger.info("=" * 65)

        # Start Web Dashboard in async thread if not headless
        if not self.args.headless:
            self.server = DashboardServer(self)
            dashboard_thread = threading.Thread(target=self._start_dashboard_server, daemon=True)
            dashboard_thread.start()

        frame_count = 0
        start_time = time.time()
        loop_interval = 1.0 / self.config["camera"].get("fps", 30)

        try:
            while self.is_running:
                t0 = time.time()

                # 1. Acquire Frame (with ground truth detections if synthetic)
                is_day = self.dimming_engine.clock_manager.is_daytime()
                ret, frame, synthetic_dets = self.camera.read(self.current_dimmings, is_day=is_day)
                if not ret:
                    time.sleep(0.01)
                    continue

                # 2. Object Detection (TensorRT / ONNX / Synthetic)
                detections = self.detector.detect(frame, synthetic_dets)

                # 3. Kinetic Tracking & Velocity Vector Estimation
                tracks = self.tracker.update(detections)

                # 4. Spatial Zone Mapping & Arrival Projection
                presence_map = self.zone_mapper.map_presence(tracks)

                # 5. Dimming Engine (Smooth Slew-Rate Ramping & Safety Hold)
                self.current_dimmings = self.dimming_engine.update(presence_map)

                # 6. Apply to Hardware / PWM / Serial / MQTT
                self.hardware.apply_dimming(self.current_dimmings)

                # 7. Energy Economics & Carbon Analytics
                energy_stats = self.energy_calc.update(self.current_dimmings)

                # 8. Render Visual Overlays
                annotated_frame = self._render_annotations(frame.copy(), tracks, presence_map)
                self.latest_annotated_frame = annotated_frame

                # 9. FPS Calculation
                frame_count += 1
                elapsed = time.time() - start_time
                if elapsed >= 1.0:
                    self.fps = frame_count / elapsed
                    frame_count = 0
                    start_time = time.time()

                # 10. Prepare Telemetry Payload
                pole_status = self.dimming_engine.get_matrix_status()
                tracks_dict = [t.to_dict() for t in tracks]
                clock_status = self.dimming_engine.clock_manager.get_status()
                
                self.latest_telemetry_packet = {
                    "timestamp": time.time(),
                    "fps": round(self.fps, 1),
                    "backend": self.detector.active_backend,
                    "stream_type": self.camera.stream_type,
                    "clock": clock_status,
                    "dimmings": self.current_dimmings,
                    "poles": pole_status,
                    "energy": energy_stats,
                    "tracks": tracks_dict,
                    "active_tracks_count": len(tracks)
                }

                # Periodic CSV telemetry logging
                if self.telemetry and frame_count % 30 == 0:
                    self.telemetry.log({
                        "fps": self.fps,
                        "active_tracks": len(tracks),
                        "dimmings": self.current_dimmings,
                        "energy": energy_stats
                    })

                # Broadcast via WebSockets
                if self.server and self.server.active_websockets:
                    asyncio.run(self.server.broadcast_state(self.latest_telemetry_packet))

                # Rate limiting to camera FPS
                compute_time = time.time() - t0
                sleep_needed = max(0.0, loop_interval - compute_time)
                if sleep_needed > 0:
                    time.sleep(sleep_needed)

        except KeyboardInterrupt:
            logger.info("User interrupt received. Shutting down pipeline...")
        finally:
            self.stop()

    def _render_annotations(self, frame: np.ndarray, tracks: list, presence_map: dict) -> np.ndarray:
        # 1. Render Streetlight Spatial Matrix Zones
        frame = self.zone_mapper.draw_zones_overlay(frame, self.current_dimmings)

        # 2. Render Tracked Objects & Kinematic Vectors (YOLO Detections)
        for t in tracks:
            x1, y1, x2, y2 = [int(v) for v in t.bbox]
            
            # Distinct colors: Pedestrian (Cyan/SkyBlue), Vehicle (Gold/Yellow), Bicycle (Emerald Green)
            if t.class_name == "person":
                color = (248, 189, 56) # Sky Blue BGR
            elif t.class_name in ["car", "truck", "bus"]:
                color = (36, 191, 251) # Gold/Amber BGR
            else:
                color = (129, 185, 16) # Emerald Green BGR

            # Draw primary bounding box
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            
            # Draw corner reticle accents (Tech AI HUD style)
            c_len = min(14, int((x2 - x1) * 0.25), int((y2 - y1) * 0.25))
            # Top-Left
            cv2.line(frame, (x1, y1), (x1 + c_len, y1), color, 3)
            cv2.line(frame, (x1, y1), (x1, y1 + c_len), color, 3)
            # Top-Right
            cv2.line(frame, (x2, y1), (x2 - c_len, y1), color, 3)
            cv2.line(frame, (x2, y1), (x2, y1 + c_len), color, 3)
            # Bottom-Left
            cv2.line(frame, (x1, y2), (x1 + c_len, y2), color, 3)
            cv2.line(frame, (x1, y2), (x1, y2 - c_len), color, 3)
            # Bottom-Right
            cv2.line(frame, (x2, y2), (x2 - c_len, y2), color, 3)
            cv2.line(frame, (x2, y2), (x2, y2 - c_len), color, 3)

            # Draw ground contact point (where zone polygon intersection is evaluated)
            cv2.circle(frame, (int(t.center[0]), y2), 4, color, -1)

            # Draw velocity vector arrow if in motion
            if t.speed_px_s > 10.0:
                cx, cy = int(t.center[0]), int(t.center[1])
                vx_proj = int(cx + (t.velocity_x * 0.35))
                vy_proj = int(cy + (t.velocity_y * 0.35))
                cv2.arrowedLine(frame, (cx, cy), (vx_proj, vy_proj), (0, 255, 255), 2, tipLength=0.3)

            # YOLO Classification Label Badge with Confidence % & Speed
            conf_pct = int(getattr(t, 'confidence', 0.92) * 100)
            label = f"YOLO: {t.class_name.upper()} {conf_pct}% [#{t.track_id}] | {t.speed_kmh:.0f}km/h"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
            
            # Badge background
            badge_y1 = max(0, y1 - 22)
            badge_y2 = max(th + 4, y1)
            cv2.rectangle(frame, (x1, badge_y1), (x1 + tw + 8, badge_y2), color, -1)
            cv2.putText(frame, label, (x1 + 4, badge_y2 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (0, 0, 0), 1, cv2.LINE_AA)

        # 3. Top HUD Banner
        hud_h = 42
        hud_bg = frame[:hud_h, :].copy()
        cv2.rectangle(hud_bg, (0, 0), (frame.shape[1], hud_h), (10, 13, 20), -1)
        frame[:hud_h, :] = cv2.addWeighted(hud_bg, 0.85, frame[:hud_h, :], 0.15, 0)
        
        clock_info = self.dimming_engine.clock_manager.get_status()
        time_tag = f"{clock_info['current_time']} ({clock_info['phase']})"
        hud_text = (
            f"JETSON ORIN NANO | CLOCK: {time_tag} | "
            f"STREAM: {self.camera.stream_type.upper()} | "
            f"FPS: {self.fps:.1f} | "
            f"SAVINGS: {self.latest_telemetry_packet.get('energy', {}).get('savings_percent_vs_hps', 78.5):.1f}%"
        )
        cv2.putText(frame, hud_text, (20, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
        
        return frame

    def _start_dashboard_server(self):
        import uvicorn
        port = int(self.args.port)
        host = self.config["dashboard"].get("host", "0.0.0.0")
        logger.info(f"Starting Web Dashboard server on {host}:{port}")
        uvicorn.run(self.server.app, host=host, port=port, log_level="warning")

    def stop(self):
        self.is_running = False
        self.hardware.cleanup()
        self.camera.release()
        logger.info("Pipeline stopped cleanly.")

def main():
    parser = argparse.ArgumentParser(description="Smart City Streetlight Dimming Matrix on Jetson Orin Nano")
    parser.add_argument("--config", default="config/default_config.yaml", help="Path to config YAML")
    parser.add_argument("--matrix", default="config/matrix_layout.json", help="Path to spatial matrix JSON")
    parser.add_argument("--source", choices=["synthetic", "file", "csi", "usb", "rtsp"], help="Override camera source")
    parser.add_argument("--camera-idx", type=int, default=None, help="USB / V4L2 device index (e.g. 0 or 1)")
    parser.add_argument("--rtsp-url", default=None, help="RTSP / HTTP stream URL for live IP camera")
    parser.add_argument("--video-file", default=None, help="Path to input video file for real-time playback")
    parser.add_argument("--clock", choices=["manual", "system"], default=None, help="Clock mode ('manual' slider or 'system' wall clock)")
    parser.add_argument("--time", default=None, help="Initial manual time in HH:MM (e.g. 12:00 for Day, 21:30 for Night)")
    parser.add_argument("--backend", choices=["auto", "tensorrt", "onnx", "opencv_dnn", "ultralytics", "synthetic"], help="Override vision backend")
    parser.add_argument("--hardware", choices=["mock", "jetson_gpio", "gpio", "serial", "mqtt"], help="Override hardware controller mode")
    parser.add_argument("--port", default=8000, type=int, help="Web dashboard port")
    parser.add_argument("--headless", action="store_true", help="Run without web dashboard")
    args = parser.parse_args()

    pipeline = SmartStreetlightPipeline(args.config, args.matrix, args)
    pipeline.run()

if __name__ == "__main__":
    main()
