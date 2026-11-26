import os
import csv
import json
import time
import logging
from typing import Dict, Any

logger = logging.getLogger("TelemetryLogger")

class MetricsLogger:
    """
    Logs high-frequency operational telemetry for audit trails,
    smart city compliance, and energy savings verification.
    """
    def __init__(self, log_dir: str = "data/logs"):
        os.makedirs(log_dir, exist_ok=True)
        self.timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        self.csv_path = os.path.join(log_dir, f"telemetry_{self.timestamp_str}.csv")
        self._init_csv()

    def _init_csv(self):
        with open(self.csv_path, mode="w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp", "fps", "active_tracks", "pole_01_dim", "pole_02_dim",
                "pole_03_dim", "pole_04_dim", "pole_05_dim", "pole_06_dim",
                "smart_watts", "baseline_hps_watts", "instant_savings_percent",
                "cum_kwh_saved", "financial_savings_usd"
            ])

    def log(self, metrics: Dict[str, Any]):
        try:
            dimmings = metrics.get("dimmings", {})
            energy = metrics.get("energy", {})
            with open(self.csv_path, mode="a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                    metrics.get("fps", 0.0),
                    metrics.get("active_tracks", 0),
                    dimmings.get("pole_01", 0.0),
                    dimmings.get("pole_02", 0.0),
                    dimmings.get("pole_03", 0.0),
                    dimmings.get("pole_04", 0.0),
                    dimmings.get("pole_05", 0.0),
                    dimmings.get("pole_06", 0.0),
                    energy.get("instant_smart_watts", 0.0),
                    energy.get("instant_baseline_hps_watts", 0.0),
                    energy.get("savings_percent_vs_hps", 0.0),
                    energy.get("cum_kwh_saved_vs_hps", 0.0),
                    energy.get("financial_savings_usd", 0.0)
                ])
        except Exception as e:
            logger.error(f"Failed to log metrics: {e}")
