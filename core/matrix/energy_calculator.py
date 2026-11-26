import time
import logging
from typing import Dict, Any

logger = logging.getLogger("EnergyCalculator")

class EnergyAnalytics:
    """
    Computes real-time energy savings, carbon footprint reduction,
    and operational cost economics for the smart streetlight matrix.
    """
    def __init__(self, config: dict, num_poles: int = 6):
        self.cfg = config.get("energy", {})
        self.num_poles = num_poles
        
        # Baselines
        self.baseline_hps_w = self.cfg.get("baseline_hps_wattage", 250.0) # Traditional 250W HPS
        self.baseline_led_w = self.cfg.get("baseline_led_wattage", 90.0)  # Unmanaged 100% LED
        self.max_led_w = self.cfg.get("luminaire_max_wattage", 90.0)
        self.driver_standby_w = self.cfg.get("driver_standby_overhead_w", 1.5)
        
        self.cost_per_kwh = self.cfg.get("cost_per_kwh", 0.15)
        self.co2_kg_per_kwh = self.cfg.get("co2_kg_per_kwh", 0.709)

        # Cumulative counters
        self.cum_kwh_smart = 0.0
        self.cum_kwh_baseline_led = 0.0
        self.cum_kwh_baseline_hps = 0.0
        
        self.last_update_time = time.time()

    def update(self, pole_dimmings: Dict[str, float]) -> Dict[str, Any]:
        """
        Updates instantaneous power consumption and accumulates energy metrics.
        pole_dimmings: { 'pole_01': 15.0, 'pole_02': 85.0, ... }
        """
        current_time = time.time()
        dt_hours = max(0.0001, (current_time - self.last_update_time) / 3600.0)
        self.last_update_time = current_time

        # Calculate instantaneous power
        active_poles_count = len(pole_dimmings) if pole_dimmings else self.num_poles
        
        # Smart LED Matrix Instantaneous Watts
        # Power(dim) = driver_standby + (max_w - driver_standby) * (dim / 100)^1.2 (LED driver curve)
        total_smart_watts = 0.0
        for pid, dim in pole_dimmings.items():
            power_factor = (dim / 100.0) ** 1.15
            pole_w = self.driver_standby_w + (self.max_led_w - self.driver_standby_w) * power_factor
            total_smart_watts += pole_w

        # Baselines Instantaneous Watts
        total_baseline_led_watts = self.baseline_led_w * active_poles_count
        total_baseline_hps_watts = self.baseline_hps_w * active_poles_count

        # Instantaneous Savings
        instant_savings_watts_vs_led = max(0.0, total_baseline_led_watts - total_smart_watts)
        instant_savings_percent_vs_led = (instant_savings_watts_vs_led / total_baseline_led_watts) * 100.0 if total_baseline_led_watts > 0 else 0.0

        instant_savings_watts_vs_hps = max(0.0, total_baseline_hps_watts - total_smart_watts)
        instant_savings_percent_vs_hps = (instant_savings_watts_vs_hps / total_baseline_hps_watts) * 100.0 if total_baseline_hps_watts > 0 else 0.0

        # Accumulate kWh
        self.cum_kwh_smart += (total_smart_watts / 1000.0) * dt_hours
        self.cum_kwh_baseline_led += (total_baseline_led_watts / 1000.0) * dt_hours
        self.cum_kwh_baseline_hps += (total_baseline_hps_watts / 1000.0) * dt_hours

        cum_saved_kwh_vs_led = max(0.0, self.cum_kwh_baseline_led - self.cum_kwh_smart)
        cum_saved_kwh_vs_hps = max(0.0, self.cum_kwh_baseline_hps - self.cum_kwh_smart)

        # Financial & Carbon Savings
        cost_saved_usd = cum_saved_kwh_vs_hps * self.cost_per_kwh
        co2_avoided_kg = cum_saved_kwh_vs_hps * self.co2_kg_per_kwh

        return {
            "instant_smart_watts": round(total_smart_watts, 1),
            "instant_baseline_led_watts": round(total_baseline_led_watts, 1),
            "instant_baseline_hps_watts": round(total_baseline_hps_watts, 1),
            "savings_percent_vs_led": round(instant_savings_percent_vs_led, 1),
            "savings_percent_vs_hps": round(instant_savings_percent_vs_hps, 1),
            "cum_kwh_consumed": round(self.cum_kwh_smart, 5),
            "cum_kwh_saved_vs_led": round(cum_saved_kwh_vs_led, 5),
            "cum_kwh_saved_vs_hps": round(cum_saved_kwh_vs_hps, 5),
            "financial_savings_usd": round(cost_saved_usd, 4),
            "co2_avoided_kg": round(co2_avoided_kg, 4)
        }
