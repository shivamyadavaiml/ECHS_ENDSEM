import numpy as np
import time
from typing import List, Dict, Any
from core.vision.detector import Detection

class TrackedObject:
    def __init__(self, track_id: int, detection: Detection):
        self.track_id = track_id
        self.class_name = detection.class_name
        self.class_id = detection.class_id
        self.confidence = float(detection.confidence)
        self.bbox = detection.bbox
        self.center = [detection.center_x, detection.center_y]
        self.history = [self.center]
        
        # Kinematics
        self.velocity_x = 0.0 # pixels per second
        self.velocity_y = 0.0
        self.speed_px_s = 0.0
        self.speed_kmh = 0.0 # Estimated real-world speed
        self.heading_degrees = 0.0 # 0 = East, 180 = West
        self.direction = "stationary" # "eastbound", "westbound", "stationary"
        
        self.last_update_time = time.time()
        self.disappeared_frames = 0
        self.hit_count = 1

    def update(self, detection: Detection, dt: float = 0.033):
        self.bbox = detection.bbox
        self.confidence = float(detection.confidence)
        new_center = [detection.center_x, detection.center_y]
        
        if dt > 0:
            vx = (new_center[0] - self.center[0]) / dt
            vy = (new_center[1] - self.center[1]) / dt
            
            # Exponential moving average filter for smooth velocity
            alpha = 0.6
            self.velocity_x = alpha * vx + (1 - alpha) * self.velocity_x
            self.velocity_y = alpha * vy + (1 - alpha) * self.velocity_y
            
            self.speed_px_s = float(np.hypot(self.velocity_x, self.velocity_y))
            # Rough conversion factor: 1280px ~ 150 meters -> ~0.117 meters/pixel
            # 1 pixel/sec ~ 0.117 m/s = 0.42 km/h
            self.speed_kmh = float(self.speed_px_s * 0.42)
            
            if abs(self.velocity_x) > 20.0:
                self.direction = "eastbound" if self.velocity_x > 0 else "westbound"
            else:
                self.direction = "stationary"
                
            self.heading_degrees = float((np.degrees(np.arctan2(self.velocity_y, self.velocity_x)) + 360) % 360)

        self.center = new_center
        self.history.append(self.center)
        if len(self.history) > 30:
            self.history.pop(0)

        self.disappeared_frames = 0
        self.hit_count += 1
        self.last_update_time = time.time()

    def mark_missed(self):
        self.disappeared_frames += 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "track_id": self.track_id,
            "class_name": self.class_name,
            "class_id": self.class_id,
            "bbox": [round(b, 1) for b in self.bbox],
            "center": [round(c, 1) for c in self.center],
            "velocity": [round(self.velocity_x, 1), round(self.velocity_y, 1)],
            "speed_px_s": round(self.speed_px_s, 1),
            "speed_kmh": round(self.speed_kmh, 1),
            "direction": self.direction,
            "heading_degrees": round(self.heading_degrees, 1),
            "hit_count": self.hit_count
        }

class ObjectTracker:
    """
    Real-time spatial tracker computing kinetic presence profiles
    (Velocity vectors, trajectory history, and speed estimation).
    """
    def __init__(self, config: dict):
        self.cfg = config.get("tracking", {})
        self.max_disappeared = self.cfg.get("max_disappeared_frames", 20)
        self.next_track_id = 1
        self.tracks: Dict[int, TrackedObject] = {}
        self.last_timestamp = time.time()

    def update(self, detections: List[Detection]) -> List[TrackedObject]:
        current_time = time.time()
        dt = max(0.001, current_time - self.last_timestamp)
        self.last_timestamp = current_time

        if len(self.tracks) == 0:
            for det in detections:
                self.tracks[self.next_track_id] = TrackedObject(self.next_track_id, det)
                self.next_track_id += 1
            return list(self.tracks.values())

        if len(detections) == 0:
            for track in list(self.tracks.values()):
                track.mark_missed()
                if track.disappeared_frames > self.max_disappeared:
                    del self.tracks[track.track_id]
            return list(self.tracks.values())

        # Associate existing tracks with detections based on Euclidean distance
        track_ids = list(self.tracks.keys())
        track_centers = [self.tracks[tid].center for tid in track_ids]
        det_centers = [[d.center_x, d.center_y] for d in detections]

        D = np.linalg.norm(np.array(track_centers)[:, np.newaxis] - np.array(det_centers), axis=2)

        rows = D.min(axis=1).argsort()
        cols = D.argmin(axis=1)[rows]

        assigned_tracks = set()
        assigned_dets = set()
        dist_threshold = 140.0 # Max pixel distance for same track across consecutive frames

        for row, col in zip(rows, cols):
            if row in assigned_tracks or col in assigned_dets:
                continue
            if D[row, col] > dist_threshold:
                continue

            tid = track_ids[row]
            self.tracks[tid].update(detections[col], dt=dt)
            assigned_tracks.add(row)
            assigned_dets.add(col)

        # Unassigned tracks
        for r, tid in enumerate(track_ids):
            if r not in assigned_tracks:
                self.tracks[tid].mark_missed()
                if self.tracks[tid].disappeared_frames > self.max_disappeared:
                    del self.tracks[tid]

        # New detections create new tracks
        for c, det in enumerate(detections):
            if c not in assigned_dets:
                self.tracks[self.next_track_id] = TrackedObject(self.next_track_id, det)
                self.next_track_id += 1

        return list(self.tracks.values())
