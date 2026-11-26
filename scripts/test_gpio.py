#!/usr/bin/env python3
"""
==============================================================================
Smart City Streetlight Matrix - Jetson Orin Nano 6-Pole LED Diagnostic Tool
==============================================================================
Tests physical LED actuation on the Jetson Orin Nano 40-Pin Expansion Header.

40-PIN HEADER PINOUT MAPPING:
  Pole 1 (Zone 1): Board Pin 32 (PWM0 / GPIO07) | GND: Pin 34
  Pole 2 (Zone 2): Board Pin 33 (PWM2 / GPIO13) | GND: Pin 34
  Pole 3 (Zone 3): Board Pin 15 (PWM3 / GPIO12) | GND: Pin 14
  Pole 4 (Zone 4): Board Pin 29 (GPIO05)        | GND: Pin 30
  Pole 5 (Zone 5): Board Pin 31 (GPIO06)        | GND: Pin 30
  Pole 6 (Zone 6): Board Pin 37 (GPIO26)        | GND: Pin 39
==============================================================================
"""

import os
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.matrix.hardware_controller import HardwareController

# Default Pin Mapping matching config/default_config.yaml
POLE_PINS = {
    "pole_01": 32, # Hardware PWM
    "pole_02": 33, # Hardware PWM
    "pole_03": 15, # Hardware PWM
    "pole_04": 29, # Software PWM
    "pole_05": 31, # Software PWM
    "pole_06": 37  # Software PWM
}

def print_pinout_diagram():
    print("""
================================================================================
   NVIDIA JETSON ORIN NANO 40-PIN HEADER WIRING DIAGRAM (6 STREETLIGHT POLES)
================================================================================
  Connect each LED with a 220-330 ohm resistor in series:
  Jetson Pin (+) ---> [220-330 Ohm] ---> LED Anode (+) | LED Cathode (-) ---> Jetson GND (-)

     3.3V Power [ 1] [ 2] 5V Power
   I2C_2_SDA    [ 3] [ 4] 5V Power
   I2C_2_SCL    [ 5] [ 6] GND
   AUD_MCLK     [ 7] [ 8] UART1_TX
   GND          [ 9] [10] UART1_RX
   UART2_RTS    [11] [12] I2S0_SCLK
   SPI1_SCK     [13] [14] GND <----------------- POLE 3 GND
   POLE 3 (+)   [15] [16] SPI1_CS1 (Pin 15: HW PWM)
   3.3V Power   [17] [18] SPI1_CS0
   SPI0_MOSI    [19] [20] GND
   SPI0_MISO    [21] [22] GPIO17
   SPI0_CLK     [23] [24] SPI0_CS0
   GND          [25] [26] SPI0_CS1
   I2C_1_SDA    [27] [28] I2C_1_SCL
   POLE 4 (+)   [29] [30] GND <----------------- POLE 4 & 5 GND (Pin 29: GPIO)
   POLE 5 (+)   [31] [32] POLE 1 (+) <---------- POLE 1 (Pin 32: HW PWM)
   POLE 2 (+)   [33] [34] GND <----------------- POLE 1 & 2 GND (Pin 33: HW PWM)
   I2S0_FS      [35] [36] UART2_CTS
   POLE 6 (+)   [37] [38] I2S0_DIN (Pin 37: GPIO)
   GND <--------[39] [40] I2S0_DOUT (Pin 39: POLE 6 GND)
================================================================================
""")

def main():
    print_pinout_diagram()
    
    cfg = {
        "hardware": {
            "mode": "jetson_gpio",
            "pwm_frequency_hz": 1000,
            "gpio_pins": POLE_PINS
        }
    }
    
    print("[1/4] Initializing Jetson.GPIO controller...")
    hw = HardwareController(cfg)
    
    if hw.active_mode != "jetson_gpio":
        print("[WARN] Jetson.GPIO mode not active. Running in simulation mock mode.")
        print("       Check permissions: sudo usermod -a -G gpio $USER")
    else:
        print("[SUCCESS] All 6 Pole GPIO pins active!")
    
    try:
        # TEST 1: Sequential Blink (Walk along the street)
        print("\n[TEST 1] Sequential Pole Verification (One by One at 100%):")
        for pid in sorted(POLE_PINS.keys()):
            pin = POLE_PINS[pid]
            print(f"  -> Activating {pid.upper()} (Board Pin {pin})...")
            levels = {p: 0.0 for p in POLE_PINS}
            levels[pid] = 100.0
            hw.apply_dimming(levels)
            time.sleep(0.8)
        
        # Turn all off
        hw.apply_dimming({p: 0.0 for p in POLE_PINS})
        time.sleep(0.5)

        # TEST 2: Smooth Dimming Sweep on All Poles Together
        print("\n[TEST 2] Synchronized Smooth Dimming Sweep (0% -> 100% -> 15% Standby):")
        print("  Ramping UP...")
        for duty in range(0, 101, 5):
            hw.apply_dimming({p: float(duty) for p in POLE_PINS})
            print(f"  Brightness: {duty:3d}%", end="\r")
            time.sleep(0.05)
        print("\n  Holding at 100% for 1 second...")
        time.sleep(1.0)
        
        print("  Ramping DOWN to Standby (15%)...")
        for duty in range(100, 14, -5):
            hw.apply_dimming({p: float(duty) for p in POLE_PINS})
            print(f"  Brightness: {duty:3d}%", end="\r")
            time.sleep(0.05)
        print("\n  Holding at Standby (15%) for 1 second...")
        time.sleep(1.0)

        # TEST 3: Predictive Leading Wave Simulation
        print("\n[TEST 3] Simulating Vehicle Transit with Predictive Leading Wave:")
        print("  A vehicle travels from Pole 1 -> Pole 6 at 40 km/h...")
        poles = sorted(POLE_PINS.keys())
        for i in range(len(poles)):
            current = poles[i]
            ahead = poles[i + 1] if i + 1 < len(poles) else None
            
            wave = {p: 15.0 for p in poles} # Standby
            wave[current] = 100.0           # Vehicle direct illumination
            if ahead:
                wave[ahead] = 75.0          # Forward predictive wave!
            
            ahead_text = f" & {ahead.upper()} (75% Forward Wave)" if ahead else ""
            print(f"  Vehicle at {current.upper()} (100%){ahead_text}")
            hw.apply_dimming(wave)
            time.sleep(1.2)
            
        print("\n  Vehicle exited road. Ramping back to standby (15%)...")
        hw.apply_dimming({p: 15.0 for p in POLE_PINS})
        time.sleep(1.0)
        
        print("\n[COMPLETE] All GPIO hardware tests completed successfully!")
        
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        print("Shutting down GPIO pins safely...")
        hw.cleanup()
        print("Done.")

if __name__ == "__main__":
    main()
