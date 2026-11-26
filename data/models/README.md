# Models Directory

Place your trained or pre-trained YOLO object detection models here:

- `yolov8n.onnx` - Standard ONNX format (cross-platform, works with OpenCV DNN or ONNX Runtime).
- `yolov8n.engine` - Optimized TensorRT engine compiled specifically for your Jetson Orin Nano GPU.
- `yolov8n.pt` - PyTorch / Ultralytics checkpoint weights (optional).

### Generating TensorRT Engine on Jetson Orin Nano:
To achieve 40-60+ FPS on Jetson Orin Nano Tensor Cores, run:
```bash
python3 scripts/export_tensorrt.py --onnx data/models/yolov8n.onnx --output data/models/yolov8n.engine --precision fp16
```
*(If no model is provided, the pipeline automatically falls back to the high-speed built-in Synthetic Vision Engine).*
