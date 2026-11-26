#!/usr/bin/env python3
import time
import sys

def main():
    try:
        import Jetson.GPIO as GPIO
    except ImportError:
        print("[ERROR] Jetson.GPIO is not installed!")
        sys.exit(1)

    GPIO.setmode(GPIO.BOARD)
    GPIO.setwarnings(False)

    # Pins connected by user
    pins = [32, 33, 15, 29, 31, 37]

    print("==================================================", flush=True)
    print("  JETSON ORIN NANO STATIC LED DEBUGGER (CONSTANT 3.3V)", flush=True)
    print("==================================================", flush=True)
    print("Setting Pins 32, 33, 15, 29, 31, 37 to CONSTANT HIGH (3.3V)...", flush=True)
    
    for pin in pins:
        try:
            GPIO.setup(pin, GPIO.OUT)
            GPIO.output(pin, GPIO.HIGH)
            print(f"  [PIN {pin:2d}] -> SET TO 3.3V HIGH", flush=True)
        except Exception as e:
            print(f"  [PIN {pin:2d}] -> Error: {e}", flush=True)

    print("\n--------------------------------------------------", flush=True)
    print("All pins are now continuously OUTPUTTING 3.3V DC.", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    print("--------------------------------------------------", flush=True)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nTurning pins OFF and cleaning up...")
        for pin in pins:
            try:
                GPIO.output(pin, GPIO.LOW)
            except Exception:
                pass
        GPIO.cleanup()
        print("Done.")

if __name__ == "__main__":
    main()
