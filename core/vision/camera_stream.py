import cv2
import time
import numpy as np
import logging
from typing import Optional, Tuple, Any

logger = logging.getLogger("CameraStream")

def build_jetson_gstreamer_pipeline(
    sensor_id: int = 0,
    capture_width: int = 1280,
    capture_height: int = 720,
    framerate: int = 30,
    flip_method: int = 0
) -> str:
    """
    Constructs hardware-accelerated GStreamer pipeline for Jetson Orin Nano CSI camera.
    Uses nvarguscamerasrc -> nvvidconv for zero-copy memory to CPU.
    """
    return (
        f"nvarguscamerasrc sensor-id={sensor_id} ! "
        f"video/x-raw(memory:NVMM), width=(int){capture_width}, height=(int){capture_height}, "
        f"format=(string)NV12, framerate=(fraction){framerate}/1 ! "
        f"nvvidconv flip-method={flip_method} ! "
        f"video/x-raw, width=(int){capture_width}, height=(int){capture_height}, format=(string)BGRx ! "
        f"videoconvert ! "
        f"video/x-raw, format=(string)BGR ! appsink drop=1"
    )

class SyntheticTrafficSimulator:
    """
    Generates a realistic night-time city road frame with moving cars,
    pedestrians, cyclist, road lanes, and streetlight cast areas.
    Guarantees the system works out-of-the-box on Jetson or PC without external assets.
    """
    def __init__(self, width: int = 1280, height: int = 720, fps: int = 30):
        self.width = width
        self.height = height
        self.fps = fps
        self.frame_idx = 0
        
        # Simulated traffic actors: [type, x, y, vx, vy, color, width, height, id]
        self.actors = [
            # Fast car moving West to East (Lane 1)
            {"id": 101, "type": "car", "x": -100, "y": 480, "vx": 8.5, "vy": 0, "w": 110, "h": 50, "color": (40, 140, 240)},
            # Slower delivery truck moving West to East (Lane 2)
            {"id": 102, "type": "truck", "x": -450, "y": 550, "vx": 5.0, "vy": 0, "w": 160, "h": 65, "color": (180, 120, 50)},
            # Car moving East to West (Lane 3)
            {"id": 103, "type": "car", "x": 1380, "y": 380, "vx": -7.2, "vy": 0, "w": 100, "h": 48, "color": (60, 200, 100)},
            # Pedestrian crossing or walking on sidewalk
            {"id": 104, "type": "person", "x": 320, "y": 320, "vx": 1.2, "vy": 0.4, "w": 26, "h": 60, "color": (220, 200, 40)},
            # Second pedestrian further down
            {"id": 105, "type": "person", "x": 950, "y": 340, "vx": -0.8, "vy": 0, "w": 24, "h": 58, "color": (230, 150, 230)},
            # Bicycle on bike lane
            {"id": 106, "type": "bicycle", "x": -250, "y": 340, "vx": 3.8, "vy": 0, "w": 45, "h": 40, "color": (50, 220, 220)}
        ]

    def render_frame(self, pole_dimmings: Optional[dict] = None, is_day: bool = False) -> Tuple[np.ndarray, list]:
        """
        Renders synthetic frame and returns: (cv2_frame, ground_truth_boxes).
        Supports Day (bright ambient, lights OFF) and Night (dark ambient, matrix active).
        """
        self.frame_idx += 1
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)

        if is_day:
            # 1. Daytime ambient: Bright asphalt, clear daylight sidewalk and sky
            frame[:] = (120, 125, 130) # Daytime road base
            # Sidewalk
            cv2.rectangle(frame, (0, 250), (self.width, 360), (170, 175, 175), -1)
            # Curb line
            cv2.line(frame, (0, 360), (self.width, 360), (130, 130, 135), 2)
            # Roadway
            cv2.rectangle(frame, (0, 360), (self.width, 680), (85, 90, 95), -1)
            # Lane divider dashed lines (Crisp white in day)
            dash_len = 30
            dash_gap = 25
            for x in range(0, self.width, dash_len + dash_gap):
                cv2.line(frame, (x, 460), (x + dash_len, 460), (240, 240, 245), 2)
                cv2.line(frame, (x, 570), (x + dash_len, 570), (240, 240, 245), 2)
            # Crosswalks
            for cw_x in [280, 310, 340, 370, 900, 930, 960, 990]:
                cv2.rectangle(frame, (cw_x, 360), (cw_x + 18, 680), (230, 230, 235), -1)
            # Streetlights are OFF during daytime! No light pools drawn.
        else:
            # 1. Dark night background / asphalt road
            frame[:] = (20, 20, 25) # Dark night ambient
            
            # Sidewalk (top)
            cv2.rectangle(frame, (0, 250), (self.width, 360), (45, 45, 50), -1)
            # Curb line
            cv2.line(frame, (0, 360), (self.width, 360), (80, 80, 80), 2)
            
            # Roadway
            cv2.rectangle(frame, (0, 360), (self.width, 680), (30, 30, 35), -1)
            
            # Lane divider dashed lines
            dash_len = 30
            dash_gap = 25
            for x in range(0, self.width, dash_len + dash_gap):
                cv2.line(frame, (x, 460), (x + dash_len, 460), (160, 160, 160), 2)
                cv2.line(frame, (x, 570), (x + dash_len, 570), (180, 180, 180), 2)

            # Crosswalk markings (around Pole 2 and Pole 5)
            for cw_x in [280, 310, 340, 370]:
                cv2.rectangle(frame, (cw_x, 360), (cw_x + 18, 680), (140, 140, 140), -1)
            for cw_x in [900, 930, 960, 990]:
                cv2.rectangle(frame, (cw_x, 360), (cw_x + 18, 680), (140, 140, 140), -1)

            # 2. Draw Streetlight Luminaire Cones on the ground based on dimming levels!
            if pole_dimmings:
                pole_x_coords = [120, 325, 530, 740, 950, 1160]
                light_overlay = np.zeros_like(frame)
                for idx, px in enumerate(pole_x_coords):
                    pid = f"pole_0{idx+1}"
                    dim = pole_dimmings.get(pid, 15.0)
                    if dim > 0.5:
                        radius_x = int(100 + dim * 0.4)
                        radius_y = int(140 + dim * 0.6)
                        intensity = int(15 + (dim / 100.0) * 85)
                        cv2.ellipse(
                            light_overlay,
                            (px, 490),
                            (radius_x, radius_y),
                            0, 0, 360,
                            (intensity, intensity + 8, intensity + 15),
                            -1
                        )
                frame = cv2.add(frame, light_overlay)

        # 3. Update & render actors
        gt_boxes = []
        for actor in self.actors:
            actor["x"] += actor["vx"]
            actor["y"] += actor["vy"]

            # Reverse or wrap actors
            if actor["vx"] > 0 and actor["x"] > self.width + 150:
                actor["x"] = -150
                if actor["type"] == "person":
                    actor["y"] = np.random.randint(300, 350)
            elif actor["vx"] < 0 and actor["x"] < -150:
                actor["x"] = self.width + 150
                if actor["type"] == "person":
                    actor["y"] = np.random.randint(300, 350)

            # Keep pedestrians bound to road/sidewalk
            if actor["type"] == "person" and (actor["y"] > 520 or actor["y"] < 300):
                actor["vy"] *= -1

            x = int(actor["x"])
            y = int(actor["y"])
            w = actor["w"]
            h = actor["h"]

            # Only render if within frame
            if -w < x < self.width and -h < y < self.height:
                # Vehicle body
                if actor["type"] in ["car", "truck"]:
                    cv2.rectangle(frame, (x, y), (x + w, y + h), actor["color"], -1)
                    # Windshield
                    ws_w = int(w * 0.35)
                    ws_x = x + int(w * 0.45) if actor["vx"] > 0 else x + int(w * 0.2)
                    cv2.rectangle(frame, (ws_x, y + 4), (ws_x + ws_w, y + h - 8), (40, 50, 60), -1)
                    # Headlights / Taillights
                    if actor["vx"] > 0:
                        cv2.rectangle(frame, (x + w - 4, y + 4), (x + w, y + 14), (220, 255, 255), -1)
                        cv2.rectangle(frame, (x, y + 4), (x + 4, y + 14), (0, 0, 255), -1)
                    else:
                        cv2.rectangle(frame, (x, y + 4), (x + 4, y + 14), (220, 255, 255), -1)
                        cv2.rectangle(frame, (x + w - 4, y + 4), (x + w, y + 14), (0, 0, 255), -1)
                elif actor["type"] == "person":
                    # Head
                    cv2.circle(frame, (x + w // 2, y + 10), 8, (210, 190, 160), -1)
                    # Body
                    cv2.rectangle(frame, (x + 4, y + 18), (x + w - 4, y + h), actor["color"], -1)
                elif actor["type"] == "bicycle":
                    # Wheels & frame
                    cv2.circle(frame, (x + 10, y + h - 10), 10, (180, 180, 180), 2)
                    cv2.circle(frame, (x + w - 10, y + h - 10), 10, (180, 180, 180), 2)
                    cv2.line(frame, (x + 10, y + h - 10), (x + w // 2, y + 12), actor["color"], 2)
                    cv2.line(frame, (x + w - 10, y + h - 10), (x + w // 2, y + 12), actor["color"], 2)
                    # Rider head
                    cv2.circle(frame, (x + w // 2, y + 8), 6, (220, 180, 150), -1)

                # Record detection box: [x1, y1, x2, y2, confidence, class_name]
                cls_name = actor["type"]
                gt_boxes.append([max(0, x), max(0, y), min(self.width, x + w), min(self.height, y + h), 0.94, cls_name])

        return frame, gt_boxes

class CameraStream:
    """
    Unified Real-Time Camera Stream Ingestion for NVIDIA Jetson Orin Nano and Host PC.
    Supports CSI, USB V4L2/Webcam, RTSP/HTTP Stream, Video File, and Synthetic Simulator.
    Allows dynamic runtime switching between sources.
    """
    def __init__(self, config: dict):
        self.config = config.get("camera", {})
        self.stream_type = self.config.get("stream_type", "synthetic").lower()
        self.width = self.config.get("width", 1280)
        self.height = self.config.get("height", 720)
        self.fps = self.config.get("fps", 30)
        self.cap = None
        self.synthetic_sim = None
        self.last_frame_ts = time.time()
        self._init_source()

    def _init_source(self):
        logger.info(f"Initializing camera stream of type: '{self.stream_type}'")

        if self.stream_type == "csi":
            sensor_id = self.config.get("csi_sensor_id", 0)
            pipeline = build_jetson_gstreamer_pipeline(
                sensor_id=sensor_id,
                capture_width=self.width,
                capture_height=self.height,
                framerate=self.fps
            )
            logger.info(f"Opening Jetson CSI camera with pipeline: {pipeline}")
            self.cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)

        elif self.stream_type in ["usb", "webcam"]:
            dev = self.config.get("usb_device_index", 0)
            try:
                dev_idx = int(dev)
            except (ValueError, TypeError):
                dev_idx = dev
            logger.info(f"Opening USB / V4L2 Webcam: device {dev_idx}")
            self.cap = cv2.VideoCapture(dev_idx)
            # Use CAP_DSHOW on Windows if available for low-latency direct capture
            if not self.cap.isOpened() and isinstance(dev_idx, int):
                self.cap = cv2.VideoCapture(dev_idx, cv2.CAP_DSHOW)
            if self.cap.isOpened():
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                self.cap.set(cv2.CAP_PROP_FPS, self.fps)
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1) # Low latency

        elif self.stream_type in ["rtsp", "network", "http"]:
            url = self.config.get("rtsp_url", "")
            logger.info(f"Opening live network video stream (RTSP/HTTP): {url}")
            self.cap = cv2.VideoCapture(url)
            if self.cap.isOpened():
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        elif self.stream_type in ["file", "video"]:
            file_path = self.config.get("file_path", "")
            logger.info(f"Opening real-time playback of video file: {file_path}")
            self.cap = cv2.VideoCapture(file_path)

        elif self.stream_type == "synthetic":
            self.synthetic_sim = SyntheticTrafficSimulator(self.width, self.height, self.fps)

        else:
            logger.warning(f"Unknown stream type '{self.stream_type}'. Defaulting to synthetic.")
            self.synthetic_sim = SyntheticTrafficSimulator(self.width, self.height, self.fps)

        if self.cap is not None and not self.cap.isOpened():
            logger.error(f"Failed to open video source '{self.stream_type}'. Falling back to synthetic traffic simulator.")
            self.synthetic_sim = SyntheticTrafficSimulator(self.width, self.height, self.fps)
            self.stream_type = "synthetic"

    def switch_source(self, stream_type: str, source_param: Any = None) -> bool:
        """
        Dynamically switches live video source (e.g. from synthetic to webcam, file, or RTSP).
        """
        logger.info(f"Switching video source to '{stream_type}' with param: {source_param}")
        self.release()
        self.stream_type = stream_type.lower()
        
        if self.stream_type in ["usb", "webcam"]:
            if source_param is not None:
                self.config["usb_device_index"] = source_param
        elif self.stream_type in ["rtsp", "network", "http"]:
            if source_param is not None:
                self.config["rtsp_url"] = str(source_param)
        elif self.stream_type in ["file", "video"]:
            if source_param is not None:
                self.config["file_path"] = str(source_param)
        elif self.stream_type == "csi":
            if source_param is not None:
                self.config["csi_sensor_id"] = int(source_param)

        self._init_source()
        return (self.cap is not None and self.cap.isOpened()) or (self.synthetic_sim is not None)

    def read(self, pole_dimmings: Optional[dict] = None, is_day: bool = False) -> Tuple[bool, np.ndarray, list]:
        """
        Reads next real-time frame.
        Returns: (success: bool, frame: np.ndarray, synthetic_detections: list)
        """
        if self.synthetic_sim is not None:
            frame, gt_boxes = self.synthetic_sim.render_frame(pole_dimmings, is_day=is_day)
            return True, frame, gt_boxes

        if self.cap is not None and self.cap.isOpened():
            ret, frame = self.cap.read()
            if not ret:
                # If reading video file, loop back to start seamlessly
                if self.stream_type in ["file", "video"]:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ret, frame = self.cap.read()
                if not ret:
                    return False, np.zeros((self.height, self.width, 3), dtype=np.uint8), []

            # Real-time frame pacing for video files (so it plays at target FPS)
            if self.stream_type in ["file", "video"]:
                target_dt = 1.0 / max(1, self.fps)
                elapsed = time.time() - self.last_frame_ts
                if elapsed < target_dt:
                    time.sleep(target_dt - elapsed)
                self.last_frame_ts = time.time()

            if frame.shape[1] != self.width or frame.shape[0] != self.height:
                frame = cv2.resize(frame, (self.width, self.height))
            return True, frame, []

        return False, np.zeros((self.height, self.width, 3), dtype=np.uint8), []

    def release(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        self.synthetic_sim = None
