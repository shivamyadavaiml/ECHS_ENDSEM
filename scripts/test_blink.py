#!/usr/bin/env python3
"""
6-Pole LED Blink Test using raw GPIO Digital HIGH/LOW.
Visually confirms LEDs turn ON and OFF on the Jetson Orin Nano.
"""
import time
import sys

def main():
    try:
        import Jetson.GPIO as GPIO
    except ImportError:
        print("[ERROR] Jetson.GPIO not installed!", flush=True)
        sys.exit(1)

    pins = [32, 33, 15, 29, 31, 37]
    names = ["Pole 1", "Pole 2", "Pole 3", "Pole 4", "Pole 5", "Pole 6"]

    GPIO.setmode(GPIO.BOARD)
    GPIO.setwarnings(False)

    for p in pins:
        GPIO.setup(p, GPIO.OUT)
        GPIO.output(p, GPIO.LOW)

    print("==================================================", flush=True)
    print("   6-POLE LED BLINK TEST (GPIO HIGH / LOW)", flush=True)
    print("==================================================", flush=True)
    print("All LEDs should be OFF right now.\n", flush=True)
    time.sleep(1)

    try:
        # Test 1: Synchronized blink
        for cycle in range(1, 6):
            print(f"Cycle {cycle}/5: ALL ON  (HIGH 3.3V)", flush=True)
            for p in pins:
                GPIO.output(p, GPIO.HIGH)
            time.sleep(1.5)

            print(f"Cycle {cycle}/5: ALL OFF (LOW 0V)", flush=True)
            for p in pins:
                GPIO.output(p, GPIO.LOW)
            time.sleep(1.5)

        # Test 2: Sequential walk
        print("\nSequential walk (one LED at a time):", flush=True)
        for i, p in enumerate(pins):
            print(f"  {names[i]} (Pin {p}) ON", flush=True)
            GPIO.output(p, GPIO.HIGH)
            time.sleep(0.8)
            GPIO.output(p, GPIO.LOW)
            time.sleep(0.3)

        print("\n[SUCCESS] Blink test complete!", flush=True)

    except KeyboardInterrupt:
        print("\nInterrupted.", flush=True)
    finally:
        for p in pins:
            GPIO.output(p, GPIO.LOW)
        GPIO.cleanup()
        print("GPIO cleaned up.", flush=True)

if __name__ == "__main__":
    main()
