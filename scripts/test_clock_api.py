#!/usr/bin/env python3
"""Test clock API - switch between night and day modes."""
import urllib.request
import json
import time
import sys

BASE = "http://localhost:8000"

def set_clock(time_str):
    data = json.dumps({"time": time_str}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/clock",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        resp = urllib.request.urlopen(req)
        print(f"  Response: {resp.read().decode()}", flush=True)
    except Exception as e:
        print(f"  Error: {e}", flush=True)

print("=" * 50, flush=True)
print("CLOCK API TEST", flush=True)
print("=" * 50, flush=True)

print("\n[1] Setting NIGHT mode (21:30) - LEDs should turn ON", flush=True)
set_clock("21:30")
print("   Waiting 5 seconds for LEDs to respond...", flush=True)
time.sleep(5)

print("\n[2] Setting DAY mode (12:00) - LEDs should turn OFF", flush=True)
set_clock("12:00")
print("   Waiting 5 seconds for LEDs to respond...", flush=True)
time.sleep(5)

print("\n[3] Setting NIGHT mode back (22:00) - LEDs should turn ON", flush=True)
set_clock("22:00")
print("   Waiting 3 seconds...", flush=True)
time.sleep(3)

print("\n[DONE] Check LEDs visually!", flush=True)
