import json
import numpy as np
import cv2
import logging
from typing import List, Dict, Any, Optional
from core.vision.tracker import TrackedObject

logger = logging.getLogger("ZoneMapper")

class StreetlightZone:
    def __init__(self, zone_def: dict):
        self.pole_id = zone_def["pole_id"]
        self.name = zone_def.get("name", self.pole_id)
        self.position_meters = zone_def.get("position_meters", 0.0)
        self.nominal_power_w = zone_def.get("nominal_power_w", 90.0)
        self.forward_pole = zone_def.get("forward_pole")
        self.reverse_pole = zone_def.get("reverse_pole")
        self.hardware_channel = zone_def.get("hardware_channel", 1)
        
        # Polygon ROI [ [x1, y1], [x2, y2], ... ]
        self.polygon = np.array(zone_def["roi_polygon"], dtype=np.int32)
        
        # Calculate centroid & bounding box for fast spatial tests
        self.centroid = self.polygon.mean(axis=0)
        self.min_x = self.polygon[:, 0].min()
        self.max_x = self.polygon[:, 0].max()
        self.min_y = self.polygon[:, 1].min()
        self.max_y = self.polygon[:, 1].max()

    def contains_point(self, point: List[float]) -> bool:
        """
        Tests whether (x, y) coordinates reside within the streetlight zone's ROI polygon.
        """
        x, y = point[0], point[1]
        # Fast bounding box check
        if not (self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y):
            return False
        # Exact point-in-polygon check using cv2
        result = cv2.pointPolygonTest(self.polygon, (float(x), float(y)), False)
        return result >= 0

class ZoneMapper:
    """
    Maps detected and tracked road users (pedestrians, vehicles, cyclists)
    to physical streetlight illumination zones and computes predictive zone arrival.
    """
    def __init__(self, matrix_layout_path: str):
        self.zones: Dict[str, StreetlightZone] = {}
        self.pole_order: List[str] = []
        self._load_layout(matrix_layout_path)

    def _load_layout(self, path: str):
        logger.info(f"Loading streetlight spatial matrix layout from {path}")
        with open(path, "r") as f:
            data = json.load(f)
            
        for p_def in data.get("poles", []):
            zone = StreetlightZone(p_def)
            self.zones[zone.pole_id] = zone
            self.pole_order.append(zone.pole_id)
            
        logger.info(f"Loaded {len(self.zones)} streetlight zones into spatial matrix.")

    def map_presence(self, tracks: List[TrackedObject]) -> Dict[str, Dict[str, Any]]:
        """
        Analyzes active tracks against all streetlight zones.
        Returns presence mapping for each pole:
        {
          "pole_01": {
             "occupied": bool,
             "occupants": [ { "class": "car", "speed_kmh": 45.0, ... } ],
             "anticipatory_trigger": bool,
             "trigger_reason": "direct_presence" | "forward_wave" | "standby"
          }, ...
        }
        """
        presence_map = {}
        for pid in self.pole_order:
            presence_map[pid] = {
                "occupied": False,
                "occupants": [],
                "highest_priority_class": None,
                "max_speed_kmh": 0.0,
                "anticipatory_trigger": False,
                "wave_source_pole": None
            }

        # 1. Direct Occupancy Mapping
        for track in tracks:
            # Check bottom center of bounding box (where tyres or feet touch ground)
            ground_point = [track.center[0], track.bbox[3]]
            
            for pid, zone in self.zones.items():
                if zone.contains_point(ground_point):
                    p_info = presence_map[pid]
                    p_info["occupied"] = True
                    p_info["occupants"].append({
                        "track_id": track.track_id,
                        "class_name": track.class_name,
                        "speed_kmh": track.speed_kmh,
                        "speed_px_s": track.speed_px_s,
                        "direction": track.direction
                    })
                    p_info["max_speed_kmh"] = max(p_info["max_speed_kmh"], track.speed_kmh)
                    
                    # Determine priority class (pedestrian has highest safety priority)
                    if track.class_name == "person":
                        p_info["highest_priority_class"] = "person"
                    elif p_info["highest_priority_class"] != "person":
                        p_info["highest_priority_class"] = track.class_name

                    # 2. Predictive Wave Projection: If vehicle is traveling fast,
                    # pre-illuminate the NEXT pole along its velocity trajectory!
                    if track.speed_px_s > 60.0: # Significant motion
                        target_next_pole = None
                        if track.direction == "eastbound" and zone.forward_pole:
                            target_next_pole = zone.forward_pole
                        elif track.direction == "westbound" and zone.reverse_pole:
                            target_next_pole = zone.reverse_pole
                            
                        if target_next_pole and target_next_pole in presence_map:
                            presence_map[target_next_pole]["anticipatory_trigger"] = True
                            presence_map[target_next_pole]["wave_source_pole"] = pid

        return presence_map

    def draw_zones_overlay(self, frame: np.ndarray, dimming_levels: Dict[str, float]) -> np.ndarray:
        """
        Renders the spatial streetlight matrix zones and their live illuminance levels on frame.
        """
        overlay = frame.copy()
        
        for pid, zone in self.zones.items():
            dim = dimming_levels.get(pid, 15.0)
            
            # Color gradient: Blue (Standby) -> Yellow/White (Full 100% Light)
            # Standby (15%): Low alpha cyan/blue (180, 100, 20)
            # Active (100%): Bright amber/gold (0, 215, 255)
            ratio = min(1.0, max(0.0, (dim - 15.0) / 85.0))
            b = int(180 * (1 - ratio))
            g = int(100 + 115 * ratio)
            r = int(20 + 235 * ratio)
            color = (b, g, r)

            # Draw polygon zone outline
            cv2.polylines(frame, [zone.polygon], isClosed=True, color=color, thickness=2)
            
            # Fill with subtle semi-transparent tint
            cv2.fillPoly(overlay, [zone.polygon], color=color)

            # Draw Pole Name and Dimming Percentage
            cx, cy = int(zone.centroid[0]), int(zone.centroid[1])
            text_label = f"{zone.name.split(' ')[0]}: {dim:.0f}%"
            cv2.putText(frame, text_label, (cx - 45, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        # Blend semi-transparent polygon zones
        alpha = 0.25
        frame = cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0)
        return frame
