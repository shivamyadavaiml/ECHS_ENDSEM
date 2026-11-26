import os
import cv2
import json
import shutil
import asyncio
import logging
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, UploadFile, File
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

logger = logging.getLogger("WebDashboard")

class DashboardServer:
    def __init__(self, main_pipeline=None):
        self.app = FastAPI(title="Smart City Streetlight Dimming Matrix - Jetson Orin Nano")
        self.pipeline = main_pipeline
        
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.static_dir = os.path.join(base_dir, "static")
        self.templates_dir = os.path.join(base_dir, "templates")
        
        self.app.mount("/static", StaticFiles(directory=self.static_dir), name="static")
        self.templates = Jinja2Templates(directory=self.templates_dir)
        
        self.active_websockets = []
        self._setup_routes()

    def set_pipeline(self, pipeline):
        self.pipeline = pipeline

    def _setup_routes(self):
        @self.app.get("/", response_class=HTMLResponse)
        async def get_index(request: Request):
            return self.templates.TemplateResponse(request=request, name="index.html")

        @self.app.get("/video_feed")
        def video_feed():
            return StreamingResponse(
                self._generate_frames(),
                media_type="multipart/x-mixed-replace; boundary=frame"
            )

        @self.app.post("/api/override")
        async def set_override(request: Request):
            body = await request.json()
            level = body.get("level") # float or None
            if self.pipeline:
                self.pipeline.dimming_engine.set_manual_override(level)
            return {"status": "ok", "override_level": level}

        @self.app.get("/api/clock")
        async def get_clock():
            if self.pipeline:
                return self.pipeline.dimming_engine.clock_manager.get_status()
            return {"status": "error", "message": "Pipeline offline"}

        @self.app.post("/api/clock")
        async def set_clock(request: Request):
            body = await request.json()
            mode = body.get("mode")
            time_val = body.get("time")
            if self.pipeline:
                # Clear manual override when user changes schedule clock
                self.pipeline.dimming_engine.set_manual_override(None)
                cm = self.pipeline.dimming_engine.clock_manager
                if mode:
                    cm.set_clock_mode(mode)
                if time_val:
                    cm.set_manual_time(time_val)
                return {"status": "ok", "clock": cm.get_status()}
            return {"status": "error", "message": "Pipeline offline"}

        @self.app.post("/api/video_source")
        async def switch_video_source(request: Request):
            body = await request.json()
            stream_type = body.get("stream_type", "synthetic")
            param = body.get("param")
            if self.pipeline:
                success = self.pipeline.camera.switch_source(stream_type, param)
                return {
                    "status": "ok" if success else "warning",
                    "current_stream_type": self.pipeline.camera.stream_type,
                    "active": success
                }
            return {"status": "error", "message": "Pipeline offline"}

        @self.app.post("/api/upload_video")
        async def upload_video(file: UploadFile = File(...)):
            try:
                upload_dir = "data/sample_videos"
                os.makedirs(upload_dir, exist_ok=True)
                clean_name = os.path.basename(file.filename)
                safe_filename = "".join(c for c in clean_name if c.isalnum() or c in "._-")
                if not safe_filename:
                    safe_filename = "uploaded_video.mp4"
                file_path = os.path.join(upload_dir, safe_filename)
                
                logger.info(f"Receiving uploaded video: {file.filename} -> {file_path}")
                with open(file_path, "wb") as buffer:
                    shutil.copyfileobj(file.file, buffer)
                
                logger.info(f"Video uploaded successfully ({os.path.getsize(file_path)} bytes)")
                
                # Automatically switch the live camera stream to this newly uploaded video
                if self.pipeline:
                    success = self.pipeline.camera.switch_source("file", file_path)
                    return {
                        "status": "ok",
                        "message": f"Successfully uploaded and loaded: {safe_filename}",
                        "file_path": file_path,
                        "active": success
                    }
                return {"status": "ok", "file_path": file_path}
            except Exception as e:
                logger.error(f"Error processing video upload: {e}")
                return {"status": "error", "message": str(e)}

        @self.app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket):
            await websocket.accept()
            self.active_websockets.append(websocket)
            try:
                while True:
                    data = await websocket.receive_text()
                    payload = json.loads(data)
                    action = payload.get("action")
                    if action == "set_override" and self.pipeline:
                        lvl = payload.get("level")
                        self.pipeline.dimming_engine.set_manual_override(lvl)
                    elif action == "set_clock" and self.pipeline:
                        cm = self.pipeline.dimming_engine.clock_manager
                        if payload.get("mode"):
                            cm.set_clock_mode(payload["mode"])
                        if payload.get("time"):
                            cm.set_manual_time(payload["time"])
                    elif action == "switch_source" and self.pipeline:
                        st = payload.get("stream_type", "synthetic")
                        p = payload.get("param")
                        self.pipeline.camera.switch_source(st, p)
            except WebSocketDisconnect:
                if websocket in self.active_websockets:
                    self.active_websockets.remove(websocket)
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
                if websocket in self.active_websockets:
                    self.active_websockets.remove(websocket)

    def _generate_frames(self):
        while True:
            if self.pipeline and self.pipeline.latest_annotated_frame is not None:
                frame = self.pipeline.latest_annotated_frame
                ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if ret:
                    frame_bytes = buffer.tobytes()
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
            asyncio.run(asyncio.sleep(0.033)) # ~30 FPS

    async def broadcast_state(self, telemetry_data: dict):
        if not self.active_websockets:
            return
        msg = json.dumps(telemetry_data)
        disconnected = []
        for ws in self.active_websockets:
            try:
                await ws.send_text(msg)
            except Exception:
                disconnected.append(ws)
        for ws in disconnected:
            if ws in self.active_websockets:
                self.active_websockets.remove(ws)
