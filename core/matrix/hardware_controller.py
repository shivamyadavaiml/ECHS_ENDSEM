import time
import logging
import threading
from typing import Dict, Any, Optional

logger = logging.getLogger("HardwareController")


class HardwareController:
    """
    Manages physical or simulated hardware actuation of the streetlight matrix.
    Uses simple GPIO Digital HIGH/LOW output for LED control on the Jetson Orin Nano.
    
    With standard LEDs and 1kΩ resistors on 3.3V GPIO, PWM-based dimming is not
    visually perceptible. Instead, we use a threshold approach:
      - duty >= 50% → GPIO HIGH (LED fully ON)
      - duty < 50%  → GPIO LOW  (LED fully OFF)
    
    This gives clear, visible ON/OFF switching per pole that responds to the
    dimming engine's presence detection and day/night schedule.
    
    Supports:
      1. 'jetson_gpio' / 'gpio': Digital ON/OFF on Jetson Orin Nano 40-pin header
      2. 'mock': Software simulation with hardware state logging
      3. 'serial': Transmits dimming packets over UART/RS-485
      4. 'mqtt': Publishes real-time dimming telemetry to MQTT broker
    """
    # Threshold: above this duty cycle → LED ON, below → LED OFF
    ON_THRESHOLD = 10.0

    def __init__(self, config: dict):
        self.cfg = config.get("hardware", {})
        self.mode = self.cfg.get("mode", "mock").lower()
        if self.mode == "gpio":
            self.mode = "jetson_gpio"
        self.pins_map = self.cfg.get("gpio_pins", {})

        self.gpio_module = None      # Reference to Jetson.GPIO
        self.pin_states = {}         # Current HIGH/LOW state per pole_id
        self.serial_conn = None
        self.mqtt_client = None
        self.active_mode = "mock"

        self._init_hardware()

    def _init_hardware(self):
        logger.info(f"Initializing hardware controller in '{self.mode}' mode...")

        if self.mode in ["jetson_gpio", "gpio"]:
            try:
                import Jetson.GPIO as GPIO
                self.gpio_module = GPIO
                GPIO.setmode(GPIO.BOARD)
                GPIO.setwarnings(False)

                ok_count = 0
                for pid, pin in self.pins_map.items():
                    try:
                        GPIO.setup(pin, GPIO.OUT)
                        GPIO.output(pin, GPIO.LOW)
                        self.pin_states[pid] = False
                        ok_count += 1
                        logger.info(f"Configured GPIO Digital OUT on Pin {pin} for {pid}")
                    except Exception as e:
                        logger.warning(f"Failed to setup Pin {pin} for {pid}: {e}")

                if ok_count > 0:
                    self.active_mode = "jetson_gpio"
                    logger.info(f"Jetson GPIO controller ready: {ok_count} LED pole outputs (Digital ON/OFF)")
                    return
                else:
                    logger.warning("No GPIO pins configured. Falling back to mock.")
            except Exception as e:
                logger.warning(f"Jetson.GPIO unavailable ({e}). Falling back to 'mock' mode.")

        elif self.mode == "serial":
            try:
                import serial
                port = self.cfg.get("serial_port", "/dev/ttyTHS1")
                baud = self.cfg.get("serial_baud", 115200)
                self.serial_conn = serial.Serial(port, baud, timeout=0.1)
                self.active_mode = "serial"
                logger.info(f"Serial controller connected on {port} @ {baud}")
                return
            except Exception as e:
                logger.warning(f"Serial port unavailable ({e}). Falling back to 'mock'.")

        elif self.mode == "mqtt":
            try:
                import paho.mqtt.client as mqtt
                broker = self.cfg.get("mqtt_broker", "localhost")
                port = self.cfg.get("mqtt_port", 1883)
                self.mqtt_client = mqtt.Client()
                self.mqtt_client.connect(broker, port, 60)
                self.mqtt_client.loop_start()
                self.active_mode = "mqtt"
                logger.info(f"Connected to MQTT broker at {broker}:{port}")
                return
            except Exception as e:
                logger.warning(f"MQTT connection failed ({e}). Falling back to 'mock'.")

        self.active_mode = "mock"
        logger.info("Hardware controller initialized in MOCK simulation mode.")

    def apply_dimming(self, pole_dimmings: Dict[str, float]):
        """
        Applies target dimming levels (0.0 to 100.0) to hardware outputs.
        For GPIO mode: duty >= ON_THRESHOLD → LED ON, duty < ON_THRESHOLD → LED OFF.
        """
        if self.active_mode == "jetson_gpio" and self.gpio_module:
            GPIO = self.gpio_module
            for pid, duty in pole_dimmings.items():
                if pid not in self.pins_map:
                    continue
                pin = self.pins_map[pid]
                should_be_on = float(duty) >= self.ON_THRESHOLD

                # Only toggle the pin if state actually changed (avoid bus chatter)
                if self.pin_states.get(pid) != should_be_on:
                    try:
                        GPIO.output(pin, GPIO.HIGH if should_be_on else GPIO.LOW)
                        self.pin_states[pid] = should_be_on
                    except Exception as e:
                        logger.error(f"GPIO output error on Pin {pin}: {e}")

        elif self.active_mode == "serial" and self.serial_conn:
            packet = bytearray([0xAA, len(pole_dimmings)])
            for idx, (pid, duty) in enumerate(pole_dimmings.items()):
                packet.append(idx + 1)
                packet.append(int(round(duty)))
            checksum = sum(packet) & 0xFF
            packet.append(checksum)
            try:
                self.serial_conn.write(packet)
            except Exception as e:
                logger.error(f"Serial write error: {e}")

        elif self.active_mode == "mqtt" and self.mqtt_client:
            import json
            topic = self.cfg.get("mqtt_topic", "smartcity/streetlights/matrix")
            payload = json.dumps(pole_dimmings)
            self.mqtt_client.publish(topic, payload)

    def cleanup(self):
        logger.info("Cleaning up hardware controller...")
        if self.active_mode == "jetson_gpio" and self.gpio_module:
            try:
                GPIO = self.gpio_module
                for pid, pin in self.pins_map.items():
                    try:
                        GPIO.output(pin, GPIO.LOW)
                    except Exception:
                        pass
                GPIO.cleanup()
            except Exception:
                pass
        elif self.serial_conn:
            try:
                self.serial_conn.close()
            except Exception:
                pass
        elif self.mqtt_client:
            try:
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
            except Exception:
                pass
