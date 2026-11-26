import time
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger("DimmingEngine")

class ScheduleClockManager:
    """
    Manages Day / Night schedule and manual / system clock.
    - Day (e.g. 06:00 - 18:30): Streetlights OFF (0.0% brightness, saving 100% lighting power).
    - Night (e.g. 18:30 - 06:00): Smart Vision Automation ACTIVE (Pedestrian halos & vehicle waves).
    - Supports interactive manual time scrubbing (00:00 - 23:59) or system wall-clock sync.
    """
    def __init__(self, schedule_cfg: dict):
        self.clock_mode = schedule_cfg.get("clock_mode", "manual").lower()
        self.manual_time_str = schedule_cfg.get("manual_time", "21:30")
        self.day_start_str = schedule_cfg.get("day_start_time", "06:00")
        self.night_start_str = schedule_cfg.get("night_start_time", "18:30")
        self.day_mode_level = schedule_cfg.get("day_mode_level", 0.0)
        self.auto_advance = schedule_cfg.get("auto_advance_clock", False)

    def _parse_minutes(self, time_str: str) -> int:
        try:
            parts = time_str.strip().split(":")
            h, m = int(parts[0]), int(parts[1])
            return (h * 60 + m) % 1440
        except Exception:
            return 1290 # 21:30 default

    def get_current_time_str(self) -> str:
        if self.clock_mode == "system":
            return time.strftime("%H:%M")
        return self.manual_time_str

    def is_daytime(self) -> bool:
        curr_mins = self._parse_minutes(self.get_current_time_str())
        day_start_mins = self._parse_minutes(self.day_start_str)
        night_start_mins = self._parse_minutes(self.night_start_str)
        
        if day_start_mins < night_start_mins:
            return day_start_mins <= curr_mins < night_start_mins
        else:
            return curr_mins >= day_start_mins or curr_mins < night_start_mins

    def set_manual_time(self, time_str: str) -> bool:
        try:
            parts = time_str.strip().split(":")
            h, m = int(parts[0]), int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                self.manual_time_str = f"{h:02d}:{m:02d}"
                self.clock_mode = "manual"
                phase = "DAY [OFF]" if self.is_daytime() else "NIGHT [ACTIVE]"
                logger.info(f"Manual clock set to {self.manual_time_str} | Phase: {phase}")
                return True
        except Exception as e:
            logger.error(f"Invalid time format '{time_str}': {e}")
        return False

    def set_clock_mode(self, mode: str):
        if mode in ["system", "manual"]:
            self.clock_mode = mode
            logger.info(f"Clock mode switched to: {self.clock_mode.upper()}")

    def get_status(self) -> dict:
        is_day = self.is_daytime()
        curr_time = self.get_current_time_str()
        return {
            "clock_mode": self.clock_mode,
            "current_time": curr_time,
            "is_day": is_day,
            "phase": "DAY" if is_day else "NIGHT",
            "day_start": self.day_start_str,
            "night_start": self.night_start_str,
            "status_text": "DAYTIME: Streetlights OFF" if is_day else "NIGHTTIME: Smart AI Automation Active"
        }

class PoleState:
    def __init__(self, pole_id: str, standby_level: float = 15.0):
        self.pole_id = pole_id
        self.current_level = float(standby_level)
        self.target_level = float(standby_level)
        self.standby_level = float(standby_level)
        
        # State machine: "STANDBY", "RAMP_UP", "SUSTAIN", "HOLD", "RAMP_DOWN", "DAY_OFF"
        self.state = "STANDBY"
        self.active_trigger = "standby"
        self.last_occupied_time = 0.0
        self.hold_duration = 3.0

class DimmingMatrixEngine:
    """
    Intelligent Dimming Matrix Controller.
    Dynamically adjusts street illumination levels across spatial zones
    based on real-time pedestrian and vehicle kinetic presence profiles.
    Complies with road lighting safety standards (EN 13201 / IESNA).
    """
    def __init__(self, config: dict):
        self.cfg = config.get("dimming", {})
        self.standby_level = self.cfg.get("standby_level", 15.0)
        self.pedestrian_target = self.cfg.get("pedestrian_target_level", 85.0)
        self.vehicle_target = self.cfg.get("vehicle_target_level", 100.0)
        self.bicycle_target = self.cfg.get("bicycle_target_level", 75.0)
        
        self.ramp_up_speed = self.cfg.get("ramp_up_speed", 120.0) # % per second
        self.ramp_down_speed = self.cfg.get("ramp_down_speed", 18.0) # % per second
        
        self.ped_hold_time = self.cfg.get("pedestrian_hold_time_s", 8.0)
        self.veh_hold_time = self.cfg.get("vehicle_hold_time_s", 3.0)
        self.forward_wave_intensity = self.cfg.get("forward_wave_intensity", 75.0)
        self.wave_enabled = self.cfg.get("wave_anticipation_enabled", True)

        # Day / Night Astronomical Schedule & Clock Controller
        self.clock_manager = ScheduleClockManager(config.get("schedule", {}))

        self.poles: Dict[str, PoleState] = {}
        self.manual_override: Optional[float] = None # When set, overrides all poles (e.g. 100% emergency)
        self.last_update_time = time.time()

    def register_poles(self, pole_ids: list):
        for pid in pole_ids:
            if pid not in self.poles:
                self.poles[pid] = PoleState(pid, self.standby_level)

    def set_manual_override(self, level: Optional[float]):
        """Sets a manual override percentage (0-100) or None to return to autonomous AI mode."""
        self.manual_override = level
        logger.info(f"Manual dimming override set to: {level}")

    def update(self, presence_map: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
        """
        Updates target brightness for each pole based on Day/Night schedule,
        real-time presence profiles, and smooth slew-rate ramping.
        """
        current_time = time.time()
        dt = max(0.001, current_time - self.last_update_time)
        self.last_update_time = current_time

        is_day = self.clock_manager.is_daytime()
        output_dimmings = {}

        for pid, pstate in self.poles.items():
            if self.manual_override is not None:
                # Emergency Manual Override takes precedence even during day
                pstate.target_level = float(self.manual_override)
                pstate.active_trigger = "manual_override"
            elif is_day:
                # DAYTIME: Streetlights are completely OFF (0.0% brightness)
                pstate.target_level = self.clock_manager.day_mode_level
                pstate.active_trigger = "daytime_off"
            else:
                # NIGHTTIME: Smart Automation Active!
                p_info = presence_map.get(pid, {})
                occupied = p_info.get("occupied", False)
                pri_class = p_info.get("highest_priority_class")
                wave_trigger = p_info.get("anticipatory_trigger", False) and self.wave_enabled

                if occupied:
                    pstate.last_occupied_time = current_time
                    if pri_class == "person":
                        pstate.target_level = self.pedestrian_target
                        pstate.hold_duration = self.ped_hold_time
                        pstate.active_trigger = "pedestrian"
                    elif pri_class in ["car", "truck", "bus", "motorcycle"]:
                        pstate.target_level = self.vehicle_target
                        pstate.hold_duration = self.veh_hold_time
                        pstate.active_trigger = "vehicle"
                    elif pri_class == "bicycle":
                        pstate.target_level = self.bicycle_target
                        pstate.hold_duration = 5.0
                        pstate.active_trigger = "bicycle"
                    else:
                        pstate.target_level = self.vehicle_target
                        pstate.hold_duration = self.veh_hold_time
                        pstate.active_trigger = "vehicle"
                elif wave_trigger:
                    # Predictive wave: Pre-illuminate pole before vehicle arrives!
                    pstate.target_level = max(pstate.standby_level, self.forward_wave_intensity)
                    pstate.active_trigger = "forward_wave"
                else:
                    # Zone not currently occupied: Check if within safety hold duration
                    time_since_occupied = current_time - pstate.last_occupied_time
                    if time_since_occupied < pstate.hold_duration:
                        # Keep holding high illuminance for safety
                        pstate.state = "HOLD"
                    else:
                        # Return to energy-conserving standby baseline
                        pstate.target_level = pstate.standby_level
                        pstate.active_trigger = "standby"

            # Apply smooth Slew Rate Ramping (eliminates abrupt flicker)
            down_speed = (self.ramp_down_speed * 3.0) if is_day else self.ramp_down_speed
            if pstate.current_level < pstate.target_level:
                pstate.current_level = min(pstate.target_level, pstate.current_level + self.ramp_up_speed * dt)
                pstate.state = "SUSTAIN" if pstate.current_level == pstate.target_level else "RAMP_UP"
            elif pstate.current_level > pstate.target_level:
                pstate.current_level = max(pstate.target_level, pstate.current_level - down_speed * dt)
                if pstate.current_level == pstate.target_level:
                    pstate.state = "DAY_OFF" if (is_day and self.manual_override is None) else "STANDBY"
                else:
                    pstate.state = "RAMP_DOWN"
            else:
                if is_day and self.manual_override is None:
                    pstate.state = "DAY_OFF"
                elif pstate.current_level > pstate.standby_level:
                    pstate.state = "SUSTAIN"
                else:
                    pstate.state = "STANDBY"

            output_dimmings[pid] = round(pstate.current_level, 2)

        return output_dimmings

    def get_matrix_status(self) -> Dict[str, Dict[str, Any]]:
        status = {}
        for pid, pstate in self.poles.items():
            status[pid] = {
                "current_level": round(pstate.current_level, 1),
                "target_level": round(pstate.target_level, 1),
                "state": pstate.state,
                "trigger": pstate.active_trigger
            }
        return status
