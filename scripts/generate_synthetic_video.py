import os
import sys

# Ensure repository root is in python path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import cv2
import numpy as np
import logging
from core.vision.camera_stream import SyntheticTrafficSimulator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("SyntheticVideoGen")

def generate_video(
    output_path: str = "data/sample_videos/synthetic_street.mp4",
    duration_seconds: int = 25,
    fps: int = 30,
    width: int = 1280,
    height: int = 720
):
    """
    Renders and encodes a realistic synthetic night-time street video
    with vehicles, pedestrians, crosswalks, and streetlight poles.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
    
    if not out.isOpened():
        # Fallback codec
        fourcc = cv2.VideoWriter_fourcc(*'XVID')
        output_path = output_path.replace(".mp4", ".avi")
        out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    sim = SyntheticTrafficSimulator(width, height, fps)
    total_frames = duration_seconds * fps
    
    logger.info(f"Generating {total_frames} frames ({duration_seconds}s) of synthetic street video...")
    
    # Simulate gentle wave of illumination
    for i in range(total_frames):
        # Generate dynamic test dimming wave
        phase = (i / 40.0)
        pole_dimmings = {
            f"pole_0{k+1}": max(15.0, 15.0 + 75.0 * np.sin(phase - k * 0.8)**2)
            for k in range(6)
        }
        frame, _ = sim.render_frame(pole_dimmings)
        out.write(frame)
        
        if (i + 1) % 150 == 0:
            logger.info(f"Rendered {i + 1}/{total_frames} frames ({((i+1)/total_frames)*100:.0f}%)")

    out.release()
    logger.info(f"Successfully generated synthetic video saved to: {output_path}")

if __name__ == "__main__":
    generate_video()
