"""
TensorRT Exporter and Engine Optimizer for NVIDIA Jetson Orin Nano.
Transforms YOLOv8 ONNX models into high-throughput FP16/INT8 TensorRT .engine
leveraging the 1024 Ampere CUDA cores and 32 Tensor Cores of the Orin Nano.
"""

import os
import sys

# Ensure repository root is in python path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import subprocess
import argparse
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("TRT-Exporter")

def check_trtexec() -> str:
    """Finds trtexec binary in Jetson JetPack environment."""
    paths = [
        "trtexec",
        "/usr/src/tensorrt/bin/trtexec",
        "/usr/local/cuda/bin/trtexec"
    ]
    for p in paths:
        try:
            res = subprocess.run([p, "--help"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0 or "Usage" in res.stdout.decode("utf-8", errors="ignore"):
                return p
        except Exception:
            continue
    return ""

def export_with_trtexec(onnx_path: str, engine_path: str, precision: str = "fp16", workspace_mb: int = 2048):
    trtexec_bin = check_trtexec()
    if not trtexec_bin:
        logger.error("trtexec binary not found. Ensure TensorRT is installed (comes preinstalled with JetPack 5/6).")
        return False

    os.makedirs(os.path.dirname(os.path.abspath(engine_path)), exist_ok=True)
    
    cmd = [
        trtexec_bin,
        f"--onnx={onnx_path}",
        f"--saveEngine={engine_path}",
        f"--memPoolSize=workspace:{workspace_mb}",
        "--verbose"
    ]
    if precision.lower() == "fp16":
        cmd.append("--fp16")
    elif precision.lower() == "int8":
        cmd.append("--int8")

    logger.info(f"Executing command: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    if result.returncode == 0:
        logger.info(f"Successfully compiled TensorRT engine: {engine_path}")
        return True
    else:
        logger.error("trtexec compilation failed. Review the log above.")
        return False

def export_with_python_api(onnx_path: str, engine_path: str, precision: str = "fp16"):
    try:
        import tensorrt as trt
    except ImportError:
        logger.error("TensorRT python package is not installed. Run on Jetson Orin Nano with JetPack.")
        return False

    TRT_LOGGER = trt.Logger(trt.Logger.INFO)
    builder = trt.Builder(TRT_LOGGER)
    config = builder.create_builder_config()
    
    # 2GB workspace pool
    config.set_memory_pool_limit(trt.MemoryPoolType.WORKSPACE, 2 * 1024 * 1024 * 1024)
    
    if precision == "fp16" and builder.platform_has_fast_fp16:
        config.set_flag(trt.BuilderFlag.FP16)
        logger.info("FP16 precision enabled for Jetson Orin Nano Tensor Cores.")

    network_flags = 1 << int(trt.NetworkDefinitionCreationFlag.EXPLICIT_BATCH)
    network = builder.create_network(network_flags)
    parser = trt.OnnxParser(network, TRT_LOGGER)

    logger.info(f"Parsing ONNX model from {onnx_path}...")
    with open(onnx_path, "rb") as model:
        if not parser.parse(model.read()):
            for error in range(parser.num_errors):
                logger.error(parser.get_error(error))
            return False

    logger.info("Building TensorRT CUDA serialized network (this may take 2-5 minutes on Orin Nano)...")
    serialized_engine = builder.build_serialized_network(network, config)
    if serialized_engine is None:
        logger.error("Failed to build TensorRT engine.")
        return False

    os.makedirs(os.path.dirname(os.path.abspath(engine_path)), exist_ok=True)
    with open(engine_path, "wb") as f:
        f.write(serialized_engine)

    logger.info(f"TensorRT engine saved to: {engine_path}")
    return True

def main():
    parser = argparse.ArgumentParser(description="Export YOLO ONNX to TensorRT on Jetson Orin Nano")
    parser.add_argument("--onnx", default="data/models/yolov8n.onnx", help="Path to input ONNX")
    parser.add_argument("--output", default="data/models/yolov8n.engine", help="Path to output .engine")
    parser.add_argument("--precision", choices=["fp16", "fp32", "int8"], default="fp16", help="Compute precision")
    args = parser.parse_args()

    logger.info("Starting TensorRT optimization...")
    if not os.path.exists(args.onnx):
        logger.warning(f"ONNX model '{args.onnx}' not found. Please provide an ONNX model or use Ultralytics exporter.")
        # Attempt to export from ultralytics if available
        try:
            from ultralytics import YOLO
            logger.info("Ultralytics detected. Exporting YOLOv8n to ONNX first...")
            model = YOLO("yolov8n.pt")
            model.export(format="onnx", imgsz=640, half=True)
            args.onnx = "yolov8n.onnx"
        except Exception as e:
            logger.error(f"Cannot auto-export ONNX: {e}")
            return

    # Try trtexec first, then python API
    success = export_with_trtexec(args.onnx, args.output, args.precision)
    if not success:
        logger.info("Attempting export via TensorRT Python API...")
        export_with_python_api(args.onnx, args.output, args.precision)

if __name__ == "__main__":
    main()
