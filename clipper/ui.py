#!/usr/bin/env python3
"""
Interactive Visual Web Cropper for Universal Clipper
Lightweight local single-page web app with real-time video scrubber,
draggable crop bounding box (--box), 9:16 mobile canvas simulator,
and one-click AMD AMF GPU accelerated rendering.
"""

import os
import sys
import json
import time
import uuid
import shutil
import urllib.parse
import threading
import subprocess
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from .config import (
    FFMPEG, FFPROBE, CANVAS_WIDTH, CANVAS_HEIGHT,
    STICKERS_DIR, SFX_DIR, SFX_REGISTRY,
    is_amf_available, resolve_sticker_path, resolve_sfx_path
)
from .engine import render_reel, probe_video
from .layouts import auto_detect_discord_crop_from_video

# In-memory storage for active render jobs
RENDER_JOBS = {}
CACHE_DIR = os.path.join(os.path.abspath(os.path.dirname(__file__)), "..", ".clipper_ui_cache")
os.makedirs(CACHE_DIR, exist_ok=True)
PREVIEWS_DIR = os.path.join(CACHE_DIR, "previews")
RENDERS_DIR = os.path.join(CACHE_DIR, "renders")
os.makedirs(PREVIEWS_DIR, exist_ok=True)
os.makedirs(RENDERS_DIR, exist_ok=True)

def extract_frame_jpeg(video_path: str, timestamp: float = 0.0) -> bytes:
    """Extract a single video frame as JPEG bytes via standard FFmpeg pipe in ~80ms."""
    cmd = [
        FFMPEG, "-y",
        "-ss", str(max(0.0, timestamp)),
        "-i", video_path,
        "-vframes", "1",
        "-f", "image2",
        "-q:v", "2",
        "pipe:1"
    ]
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
        return res.stdout
    except Exception as e:
        print(f"[Clipper UI Error] extract_frame_jpeg failed: {e}")
        return b""

class ClipperRequestHandler(BaseHTTPRequestHandler):
    """Zero-dependency HTTP request handler for the Clipper Visual Web UI."""

    def log_message(self, format, *args):
        # Silence routine HTTP access logs for clean console
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            html_content = get_ui_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_content)))
            self.end_headers()
            self.wfile.write(html_content)
            return

        elif path == "/api/hardware":
            amf_ok = is_amf_available()
            self.send_json({
                "amf_available": amf_ok,
                "gpu_name": "AMD Radeon RX 9060 XT (Hardware AMF & D3D11VA)" if amf_ok else "Software CPU (libx264)",
                "encoder": "h264_amf" if amf_ok else "libx264"
            })
            return

        elif path == "/api/info":
            video = query.get("video", [""])[0]
            if not video or not os.path.exists(video):
                self.send_json({"error": f"Video file not found: {video}"}, status=404)
                return
            try:
                info = probe_video(video)
                info["amf_available"] = is_amf_available()
                self.send_json(info)
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
            return

        elif path == "/api/frame":
            video = query.get("video", [""])[0]
            t = float(query.get("t", [0.0])[0])
            if not video or not os.path.exists(video):
                self.send_response(404)
                self.end_headers()
                return

            frame_data = extract_frame_jpeg(video, timestamp=t)
            if not frame_data:
                self.send_response(500)
                self.end_headers()
                return

            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(frame_data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(frame_data)
            return

        elif path == "/api/stickers":
            stickers = []
            if os.path.exists(STICKERS_DIR):
                for f in os.listdir(STICKERS_DIR):
                    if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                        name = os.path.splitext(f)[0].replace("_sticker", "")
                        stickers.append({
                            "name": name,
                            "filename": f,
                            "url": f"/stickers/{f}"
                        })
            self.send_json(stickers)
            return

        elif path == "/api/sfx":
            sfx_list = []
            for name, p in SFX_REGISTRY.items():
                if os.path.exists(p):
                    sfx_list.append({"name": name, "file": os.path.basename(p)})
            self.send_json(sfx_list)
            return

        elif path.startswith("/stickers/"):
            filename = urllib.parse.unquote(path[len("/stickers/"):])
            filepath = os.path.join(STICKERS_DIR, filename)
            if os.path.exists(filepath):
                self.serve_file(filepath, "image/png" if filepath.endswith(".png") else "image/jpeg")
            else:
                self.send_response(404)
                self.end_headers()
            return

        elif path.startswith("/previews/"):
            filename = urllib.parse.unquote(path[len("/previews/"):])
            filepath = os.path.join(PREVIEWS_DIR, filename)
            if os.path.exists(filepath):
                self.serve_file(filepath, "image/jpeg")
            else:
                self.send_response(404)
                self.end_headers()
            return

        elif path.startswith("/renders/"):
            filename = urllib.parse.unquote(path[len("/renders/"):])
            filepath = os.path.join(RENDERS_DIR, filename)
            if os.path.exists(filepath):
                self.serve_file(filepath, "video/mp4")
            else:
                self.send_response(404)
                self.end_headers()
            return

        elif path == "/api/status":
            job_id = query.get("id", [""])[0]
            if job_id in RENDER_JOBS:
                self.send_json(RENDER_JOBS[job_id])
            else:
                self.send_json({"status": "unknown"}, status=404)
            return

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            payload = json.loads(body)
        except Exception:
            payload = {}

        if path == "/api/preview":
            self.handle_preview(payload)
        elif path == "/api/render":
            self.handle_render(payload)
        else:
            self.send_response(404)
            self.end_headers()

    def handle_preview(self, payload):
        video = payload.get("video")
        if not video or not os.path.exists(video):
            self.send_json({"error": "Video file not found"}, status=404)
            return

        layout = payload.get("layout", "ambient_card")
        box = payload.get("box", None)  # [x, y, w, h]
        content_box = tuple(box) if box and len(box) == 4 else None
        top_header = payload.get("top_header", None)
        banner_color = payload.get("banner_color", None)
        if banner_color and isinstance(banner_color, str):
            from ..clipper import parse_color
            banner_color = parse_color(banner_color)

        sticker = payload.get("sticker", None)
        sticker_time = payload.get("sticker_time", None)
        if sticker_time and isinstance(sticker_time, list) and len(sticker_time) == 2:
            sticker_time = (float(sticker_time[0]), float(sticker_time[1]))

        c_start = float(payload.get("start_time", 0.0))
        c_dur = float(payload.get("duration", 30.0))

        job_prefix = f"prev_{int(time.time()*1000)}"
        out_base = os.path.join(PREVIEWS_DIR, f"{job_prefix}.mp4")

        try:
            preview_files = render_reel(
                input_video=video,
                output_video=out_base,
                layout=layout,
                content_box=content_box,
                start_time=c_start,
                duration=c_dur,
                top_header=top_header,
                banner_color=banner_color,
                sticker_path=sticker,
                sticker_time=sticker_time,
                prefer_gpu=True,
                preview_mode=True
            )
            urls = [f"/previews/{os.path.basename(f)}" for f in preview_files]
            self.send_json({"status": "ok", "previews": urls})
        except Exception as e:
            self.send_json({"error": str(e)}, status=500)

    def handle_render(self, payload):
        video = payload.get("video")
        if not video or not os.path.exists(video):
            self.send_json({"error": "Video file not found"}, status=404)
            return

        job_id = str(uuid.uuid4())[:8]
        out_name = f"reel_{job_id}.mp4"
        out_path = os.path.join(RENDERS_DIR, out_name)

        RENDER_JOBS[job_id] = {
            "status": "rendering",
            "progress": 10,
            "job_id": job_id,
            "out_file": out_name,
            "out_path": out_path,
            "start_time": time.time()
        }

        def worker():
            try:
                layout = payload.get("layout", "ambient_card")
                box = payload.get("box", None)
                content_box = tuple(box) if box and len(box) == 4 else None
                top_header = payload.get("top_header", None)
                banner_color = payload.get("banner_color", None)
                if banner_color and isinstance(banner_color, str):
                    from ..clipper import parse_color
                    banner_color = parse_color(banner_color)

                sticker = payload.get("sticker", None)
                sticker_time = payload.get("sticker_time", None)
                if sticker_time and isinstance(sticker_time, list) and len(sticker_time) == 2:
                    sticker_time = (float(sticker_time[0]), float(sticker_time[1]))

                c_start = float(payload.get("start_time", 0.0))
                c_dur = float(payload.get("duration", 30.0))

                sfx_cues = []
                sfx_raw = payload.get("sfx", None)
                if sfx_raw:
                    for item in sfx_raw:
                        sfx_cues.append((float(item["time"]), item["sound"], float(item.get("vol", 0.5))))

                render_reel(
                    input_video=video,
                    output_video=out_path,
                    layout=layout,
                    content_box=content_box,
                    start_time=c_start,
                    duration=c_dur,
                    top_header=top_header,
                    banner_color=banner_color,
                    sticker_path=sticker,
                    sticker_time=sticker_time,
                    sfx_cues=sfx_cues if sfx_cues else None,
                    prefer_gpu=True
                )

                size_mb = os.path.getsize(out_path) / (1024 * 1024)
                elapsed = time.time() - RENDER_JOBS[job_id]["start_time"]
                RENDER_JOBS[job_id]["status"] = "done"
                RENDER_JOBS[job_id]["progress"] = 100
                RENDER_JOBS[job_id]["size_mb"] = round(size_mb, 2)
                RENDER_JOBS[job_id]["elapsed"] = round(elapsed, 1)
                RENDER_JOBS[job_id]["download_url"] = f"/renders/{out_name}"
            except Exception as e:
                RENDER_JOBS[job_id]["status"] = "error"
                RENDER_JOBS[job_id]["error"] = str(e)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        self.send_json({"status": "started", "job_id": job_id})

    def serve_file(self, filepath, content_type):
        size = os.path.getsize(filepath)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(filepath, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

def get_ui_html() -> str:
    """Return single-page web UI client application with embedded CSS and modern JS."""
    return r"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Universal Clipper Studio | AMD GPU Accelerated</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-base: #0c0d10;
            --bg-surface: #14161b;
            --bg-card: #1c1e26;
            --border: #292d38;
            --border-focus: #6366f1;
            --primary: #f57814;
            --primary-glow: rgba(245, 120, 20, 0.25);
            --accent: #6366f1;
            --accent-glow: rgba(99, 102, 241, 0.25);
            --success: #10b981;
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
            --radius-md: 10px;
            --radius-lg: 14px;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-base);
            color: var(--text-main);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            overflow-x: hidden;
        }
        /* Top Navigation Header */
        header {
            background: rgba(20, 22, 27, 0.85);
            backdrop-filter: blur(12px);
            border-bottom: 1px solid var(--border);
            padding: 12px 24px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            position: sticky;
            top: 0;
            z-index: 100;
        }
        .brand {
            display: flex;
            align-items: center;
            gap: 12px;
            font-size: 1.2rem;
            font-weight: 800;
            letter-spacing: -0.5px;
        }
        .brand-badge {
            background: linear-gradient(135deg, #f57814, #e61e28);
            color: white;
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 0.75rem;
            font-weight: 800;
            text-transform: uppercase;
        }
        .gpu-badge {
            display: flex;
            align-items: center;
            gap: 8px;
            background: rgba(16, 185, 129, 0.12);
            border: 1px solid rgba(16, 185, 129, 0.3);
            color: #34d399;
            padding: 6px 14px;
            border-radius: 20px;
            font-size: 0.82rem;
            font-weight: 600;
        }
        .dot-pulse {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: #10b981;
            box-shadow: 0 0 10px #10b981;
            animation: pulse 1.8s infinite;
        }
        @keyframes pulse { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.85); } }

        /* Main Workspace Layout */
        .workspace {
            display: grid;
            grid-template-columns: 1.15fr 0.85fr;
            gap: 24px;
            padding: 24px;
            max-width: 1700px;
            margin: 0 auto;
            width: 100%;
            flex: 1;
        }
        @media (max-width: 1200px) {
            .workspace { grid-template-columns: 1fr; }
        }

        .panel {
            background: var(--bg-surface);
            border: 1px solid var(--border);
            border-radius: var(--radius-lg);
            padding: 20px;
            display: flex;
            flex-direction: column;
            gap: 18px;
        }
        .panel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 1px solid var(--border);
            padding-bottom: 12px;
        }
        .panel-title {
            font-size: 1.05rem;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        /* Form Controls */
        .input-group {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .input-label {
            font-size: 0.82rem;
            font-weight: 600;
            color: var(--text-muted);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        .row-flex {
            display: flex;
            gap: 12px;
            align-items: center;
        }
        input[type="text"], input[type="number"], select {
            background: var(--bg-card);
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 10px 14px;
            border-radius: var(--radius-md);
            font-family: inherit;
            font-size: 0.9rem;
            outline: none;
            transition: all 0.2s;
            width: 100%;
        }
        input[type="text"]:focus, select:focus {
            border-color: var(--border-focus);
            box-shadow: 0 0 0 3px var(--accent-glow);
        }
        .btn {
            background: var(--bg-card);
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 10px 18px;
            border-radius: var(--radius-md);
            font-weight: 600;
            font-size: 0.9rem;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            transition: all 0.15s ease-in-out;
            white-space: nowrap;
        }
        .btn:hover { background: #262933; border-color: #3e4453; }
        .btn-primary {
            background: linear-gradient(135deg, #f57814, #e61e28);
            border: none;
            color: white;
            font-weight: 700;
            box-shadow: 0 4px 14px var(--primary-glow);
        }
        .btn-primary:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 20px rgba(245, 120, 20, 0.4);
        }
        .btn-accent {
            background: var(--accent);
            border: none;
            color: white;
            font-weight: 700;
            box-shadow: 0 4px 14px var(--accent-glow);
        }
        .btn-accent:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 20px rgba(99, 102, 241, 0.4);
        }

        /* Visual Cropper Canvas */
        .crop-container {
            position: relative;
            width: 100%;
            background: #000;
            border-radius: var(--radius-md);
            overflow: hidden;
            border: 1px solid var(--border);
            user-select: none;
            cursor: crosshair;
            display: flex;
            align-items: center;
            justify-content: center;
            min-height: 380px;
        }
        #sourceCanvas {
            max-width: 100%;
            max-height: 520px;
            display: block;
            margin: 0 auto;
        }
        .crop-box {
            position: absolute;
            border: 2px solid #f57814;
            box-shadow: 0 0 0 9999px rgba(0, 0, 0, 0.65), 0 0 15px rgba(245, 120, 20, 0.5);
            cursor: move;
            display: none;
        }
        .crop-handle {
            position: absolute;
            width: 12px;
            height: 12px;
            background: #fff;
            border: 2px solid #f57814;
            border-radius: 2px;
        }
        .handle-nw { top: -6px; left: -6px; cursor: nw-resize; }
        .handle-ne { top: -6px; right: -6px; cursor: ne-resize; }
        .handle-sw { bottom: -6px; left: -6px; cursor: sw-resize; }
        .handle-se { bottom: -6px; right: -6px; cursor: se-resize; }

        /* Timeline Scrubber */
        .scrubber-wrap {
            display: flex;
            flex-direction: column;
            gap: 8px;
            background: var(--bg-card);
            padding: 12px 16px;
            border-radius: var(--radius-md);
            border: 1px solid var(--border);
        }
        .scrub-track {
            position: relative;
            width: 100%;
            height: 8px;
            background: #2b2e38;
            border-radius: 4px;
            cursor: pointer;
        }
        .scrub-progress {
            height: 100%;
            background: var(--primary);
            border-radius: 4px;
            width: 0%;
        }
        .scrub-thumb {
            position: absolute;
            top: -4px;
            left: 0%;
            width: 16px;
            height: 16px;
            background: #fff;
            border-radius: 50%;
            transform: translateX(-50%);
            box-shadow: 0 0 8px rgba(0,0,0,0.6);
            cursor: grab;
        }
        .preset-pills {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
        }
        .pill {
            background: var(--bg-card);
            border: 1px solid var(--border);
            padding: 6px 12px;
            border-radius: 20px;
            font-size: 0.78rem;
            font-weight: 600;
            color: var(--text-muted);
            cursor: pointer;
            transition: all 0.15s;
        }
        .pill:hover, .pill.active {
            background: var(--primary);
            color: white;
            border-color: var(--primary);
        }

        /* 9:16 Mobile Simulator Preview */
        .preview-pane {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 16px;
        }
        .phone-mockup {
            width: 270px;
            height: 480px;
            background: #000;
            border-radius: 28px;
            border: 5px solid #2d313d;
            box-shadow: 0 12px 40px rgba(0, 0, 0, 0.7);
            position: relative;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        .phone-bg {
            position: absolute;
            inset: 0;
            background-size: cover;
            background-position: center;
            filter: blur(14px) brightness(0.65);
            transform: scale(1.1);
        }
        .phone-banner {
            position: relative;
            z-index: 10;
            margin: 14px auto 0 auto;
            background: #f57814;
            color: #fff;
            font-weight: 800;
            font-size: 0.75rem;
            padding: 4px 12px;
            border-radius: 12px;
            border: 2px solid #fff;
            text-align: center;
            max-width: 85%;
            box-shadow: 0 4px 10px rgba(0,0,0,0.5);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .phone-card {
            position: relative;
            z-index: 5;
            width: 90%;
            height: 180px;
            margin: 12px auto;
            background: #111;
            border-radius: 12px;
            border: 2px solid rgba(255, 255, 255, 0.9);
            box-shadow: 0 8px 24px rgba(0,0,0,0.7);
            overflow: hidden;
            background-size: cover;
            background-position: center;
        }
        .phone-sticker {
            position: absolute;
            z-index: 15;
            top: 48px;
            left: 50%;
            transform: translateX(-50%);
            width: 72px;
            height: 72px;
            border-radius: 16px;
            border: 2px solid white;
            box-shadow: 0 6px 16px rgba(0,0,0,0.6);
            display: none;
            object-fit: cover;
        }
        .phone-subs {
            position: relative;
            z-index: 10;
            margin-top: auto;
            margin-bottom: 24px;
            text-align: center;
            font-family: Impact, sans-serif;
            font-size: 1.1rem;
            color: #fff;
            text-shadow: 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000;
            padding: 0 10px;
        }

        /* Snapshot Frame Gallery */
        .snapshot-gallery {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 10px;
            width: 100%;
        }
        .snapshot-card {
            background: #000;
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid var(--border);
            aspect-ratio: 9/16;
            cursor: pointer;
            transition: all 0.2s;
        }
        .snapshot-card:hover { transform: scale(1.03); border-color: var(--primary); }
        .snapshot-card img { width: 100%; height: 100%; object-fit: cover; }

        /* Status & Render Box */
        .render-status-box {
            background: var(--bg-card);
            border: 1px solid var(--border);
            padding: 16px;
            border-radius: var(--radius-md);
            display: none;
            flex-direction: column;
            gap: 10px;
        }
        .progress-bar {
            width: 100%;
            height: 8px;
            background: #2b2e38;
            border-radius: 4px;
            overflow: hidden;
        }
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #f57814, #10b981);
            width: 0%;
            transition: width 0.3s;
        }
        .cli-code {
            background: #090a0d;
            border: 1px solid var(--border);
            padding: 10px 14px;
            border-radius: var(--radius-md);
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.78rem;
            color: #38bdf8;
            word-break: break-all;
            user-select: all;
        }
    </style>
</head>
<body>
    <header>
        <div class="brand">
            <span>🎬</span>
            <span>Universal Clipper Studio</span>
            <span class="brand-badge">9:16 PRO</span>
        </div>
        <div class="gpu-badge" id="gpuStatusBadge">
            <span class="dot-pulse"></span>
            <span id="gpuStatusText">Detecting AMD AMF GPU...</span>
        </div>
    </header>

    <div class="workspace">
        <!-- LEFT PANEL: Visual Crop & Scrubber -->
        <div class="panel">
            <div class="panel-header">
                <span class="panel-title"><span>✂️</span> Source Video & Visual Crop Box (--box)</span>
                <span id="resBadge" style="font-size: 0.8rem; color: var(--text-muted);">1920x1080 • 60fps</span>
            </div>

            <div class="row-flex">
                <input type="text" id="videoPath" placeholder="Path to source MP4 e.g. E:\\Videos\\gameplay.mp4" value="">
                <button class="btn btn-accent" id="loadVideoBtn">Load Video</button>
                <button class="btn" id="demoVideoBtn" title="Load sample test video">Test Clip</button>
            </div>

            <!-- Interactive Cropper Canvas -->
            <div class="crop-container" id="cropContainer">
                <canvas id="sourceCanvas"></canvas>
                <div class="crop-box" id="cropBox">
                    <div class="crop-handle handle-nw" data-dir="nw"></div>
                    <div class="crop-handle handle-ne" data-dir="ne"></div>
                    <div class="crop-handle handle-sw" data-dir="sw"></div>
                    <div class="crop-handle handle-se" data-dir="se"></div>
                </div>
            </div>

            <!-- Scrubber -->
            <div class="scrubber-wrap">
                <div class="row-flex" style="justify-content: space-between; font-size: 0.82rem; font-weight: 600;">
                    <span id="currentTimeLabel">0:00.0</span>
                    <span id="durationLabel">0:00.0</span>
                </div>
                <div class="scrub-track" id="scrubTrack">
                    <div class="scrub-progress" id="scrubProgress"></div>
                    <div class="scrub-thumb" id="scrubThumb"></div>
                </div>
            </div>

            <!-- Presets & Coordinates -->
            <div class="row-flex" style="justify-content: space-between;">
                <div class="preset-pills">
                    <span class="pill" onclick="applyPreset('skribbl')">🎮 Skribbl Board (840x660)</span>
                    <span class="pill" onclick="applyPreset('discord')">💬 Discord Voice (360x390)</span>
                    <span class="pill" onclick="applyPreset('square')">🔲 1:1 Center (960x960)</span>
                    <span class="pill" onclick="applyPreset('full')">🔄 Full Screen</span>
                </div>
                <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; color: #f57814; font-weight: 700;" id="coordDisplay">
                    --box 495,120,840,660
                </div>
            </div>

            <!-- Cut Times -->
            <div class="row-flex">
                <div class="input-group" style="flex: 1;">
                    <span class="input-label">Cut Start (seconds or M:SS)</span>
                    <input type="text" id="cutStart" value="0:00">
                </div>
                <div class="input-group" style="flex: 1;">
                    <span class="input-label">Cut End / Duration</span>
                    <input type="text" id="cutEnd" value="0:30">
                </div>
                <div class="input-group" style="flex: 1;">
                    <span class="input-label">Layout Style</span>
                    <select id="layoutSelect">
                        <option value="ambient_card" selected>ambient_card (Mobile Card + Blur)</option>
                        <option value="auto_discord">auto_discord (Smart Discord Tracker)</option>
                        <option value="center">center (Direct 9:16 Crop)</option>
                        <option value="ambient">ambient (Proportional Ambient)</option>
                        <option value="split">split (Game + Facecam/Discord)</option>
                        <option value="discord_game">discord_game (Dual Stream)</option>
                    </select>
                </div>
            </div>
        </div>

        <!-- RIGHT PANEL: 9:16 Canvas Simulator & Reel Controls -->
        <div class="panel">
            <div class="panel-header">
                <span class="panel-title"><span>📱</span> 9:16 Mobile Canvas Simulator</span>
                <span style="font-size: 0.8rem; color: var(--text-muted);">Strict 1080x1920 • setsar=1</span>
            </div>

            <div class="row-flex" style="align-items: flex-start; gap: 20px;">
                <!-- Phone Mockup Preview -->
                <div class="phone-mockup" id="phoneMockup">
                    <div class="phone-bg" id="phoneBg"></div>
                    <div class="phone-banner" id="phoneBanner">It GETS WORSE AND WORSE</div>
                    <img class="phone-sticker" id="phoneSticker" src="" alt="sticker">
                    <div class="phone-card" id="phoneCard"></div>
                    <div class="phone-subs" id="phoneSubs">{\c&H002EFFFF&}SACHHA SANATANI{\c&H00FFFFFF&}</div>
                </div>

                <!-- Customizer Controls -->
                <div style="flex: 1; display: flex; flex-direction: column; gap: 14px;">
                    <div class="input-group">
                        <span class="input-label">Top Banner Header Text</span>
                        <input type="text" id="bannerText" value="It GETS WORSE AND WORSE" oninput="updatePhoneSimulator()">
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">Banner Color</span>
                            <div class="row-flex">
                                <input type="color" id="bannerColorPicker" value="#f57814" style="width: 44px; height: 38px; padding: 2px;" onchange="updatePhoneSimulator()">
                                <input type="text" id="bannerColorHex" value="#F57814" oninput="updatePhoneSimulator()">
                            </div>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">Subtitle Animation</span>
                            <select id="subAnimSelect">
                                <option value="pop" selected>Pop (Scale Pop)</option>
                                <option value="bounce">Bounce (Rubber-band)</option>
                                <option value="shake">Shake (Punchline Wobble)</option>
                                <option value="none">None (Static)</option>
                            </select>
                        </div>
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">Sticker Image</span>
                            <select id="stickerSelect" onchange="updateStickerPreview()">
                                <option value="" selected>None</option>
                                <option value="modi">Modi (modi_sticker.png)</option>
                            </select>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">Sticker Time Window</span>
                            <input type="text" id="stickerTime" placeholder="e.g. 23.0-27.5">
                        </div>
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">Sound Effect (SFX)</span>
                            <select id="sfxSelect">
                                <option value="" selected>None</option>
                                <option value="vine_boom">Vine Boom</option>
                                <option value="chicken">Screaming Chicken Meme</option>
                                <option value="metal_pipe">Metal Pipe</option>
                                <option value="bleep">Censor Bleep</option>
                            </select>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <span class="input-label">SFX Timestamp</span>
                            <input type="number" id="sfxTime" step="0.1" placeholder="e.g. 29.5">
                        </div>
                    </div>
                </div>
            </div>

            <!-- Action Buttons -->
            <div class="row-flex" style="margin-top: 6px;">
                <button class="btn btn-accent" id="previewBtn" style="flex: 1;">
                    <span>⚡</span> Instant Snapshot Preview (0.8s)
                </button>
                <button class="btn btn-primary" id="renderBtn" style="flex: 1;">
                    <span>🚀</span> Render Reel (AMD AMF GPU)
                </button>
            </div>

            <!-- Progress & Render Status -->
            <div class="render-status-box" id="renderStatusBox">
                <div class="row-flex" style="justify-content: space-between; font-size: 0.88rem; font-weight: 700;">
                    <span id="renderStatusTitle">Rendering on AMD Radeon RX 9060 XT...</span>
                    <span id="renderStatusPct">25%</span>
                </div>
                <div class="progress-bar">
                    <div class="progress-fill" id="progressFill"></div>
                </div>
                <div class="row-flex" id="renderDoneActions" style="display: none; justify-content: flex-end;">
                    <a id="downloadVideoBtn" class="btn btn-accent" href="" target="_blank">▶ Watch / Open Rendered Reel</a>
                </div>
            </div>

            <!-- Snapshots Result -->
            <div class="snapshot-gallery" id="snapshotGallery"></div>

            <!-- CLI Command Snippet -->
            <div class="input-group">
                <span class="input-label">Equivalent CLI Command</span>
                <div class="cli-code" id="cliCommandBox">python clipper.py render ... --gpu</div>
            </div>
        </div>
    </div>

    <script>
        // State variables
        let videoMeta = { width: 1920, height: 1080, duration: 30.0 };
        let currentTimestamp = 0.0;
        let cropState = { x: 495, y: 120, w: 840, h: 660 };
        let isDraggingCrop = false;
        let isResizingCrop = false;
        let activeHandle = null;
        let dragStart = { x: 0, y: 0 };
        let initialCrop = { x: 0, y: 0, w: 0, h: 0 };

        const canvas = document.getElementById("sourceCanvas");
        const ctx = canvas.getContext("2d");
        const cropBox = document.getElementById("cropBox");
        const cropContainer = document.getElementById("cropContainer");

        // Initialization
        window.addEventListener("DOMContentLoaded", async () => {
            fetchHardwareStatus();
            fetchStickers();
            initScrubber();
            initCropperEvents();
            updatePhoneSimulator();
            updateCliCommand();

            document.getElementById("loadVideoBtn").addEventListener("click", () => loadVideo());
            document.getElementById("demoVideoBtn").addEventListener("click", () => {
                document.getElementById("videoPath").value = "C:/Users/Chirag/.gemini/antigravity/brain/5b363e73-f1ad-4b52-ae54-78fe7f342ccc/scratch/test_setsar.mp4";
                loadVideo();
            });
            document.getElementById("previewBtn").addEventListener("click", () => triggerPreview());
            document.getElementById("renderBtn").addEventListener("click", () => triggerRender());
        });

        async function fetchHardwareStatus() {
            try {
                const res = await fetch("/api/hardware");
                const data = await res.json();
                const badge = document.getElementById("gpuStatusBadge");
                const text = document.getElementById("gpuStatusText");
                if (data.amf_available) {
                    text.innerText = "AMD Radeon RX 9060 XT (AMF Active)";
                } else {
                    text.innerText = "CPU Mode (libx264)";
                    badge.style.color = "#f59e0b";
                }
            } catch (e) {
                console.error("Hardware probe error:", e);
            }
        }

        async function fetchStickers() {
            try {
                const res = await fetch("/api/stickers");
                const list = await res.json();
                const sel = document.getElementById("stickerSelect");
                sel.innerHTML = '<option value="">None</option>';
                list.forEach(s => {
                    const opt = document.createElement("option");
                    opt.value = s.name;
                    opt.innerText = `${s.name} (${s.filename})`;
                    sel.appendChild(opt);
                });
            } catch (e) {}
        }

        async function loadVideo() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter a video file path");

            try {
                const res = await fetch(`/api/info?video=${encodeURIComponent(vpath)}`);
                if (!res.ok) {
                    const err = await res.json();
                    return alert("Error loading video: " + (err.error || "File not found"));
                }
                videoMeta = await res.json();
                document.getElementById("resBadge").innerText = `${videoMeta.width}x${videoMeta.height} • ${videoMeta.duration.toFixed(1)}s`;
                document.getElementById("durationLabel").innerText = formatTime(videoMeta.duration);
                document.getElementById("cutEnd").value = formatTime(Math.min(30.0, videoMeta.duration));

                // Load initial frame at t=0
                seekTimestamp(0.0);
            } catch (e) {
                alert("Failed to probe video: " + e.message);
            }
        }

        async function seekTimestamp(t) {
            currentTimestamp = Math.max(0.0, Math.min(videoMeta.duration, t));
            document.getElementById("currentTimeLabel").innerText = formatTime(currentTimestamp);
            const pct = (currentTimestamp / (videoMeta.duration || 1)) * 100;
            document.getElementById("scrubProgress").style.width = pct + "%";
            document.getElementById("scrubThumb").style.left = pct + "%";

            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return;

            const img = new Image();
            img.onload = () => {
                canvas.width = img.naturalWidth;
                canvas.height = img.naturalHeight;
                ctx.drawImage(img, 0, 0);
                cropBox.style.display = "block";
                updateCropBoxDOM();
                updatePhoneSimulator(img);
            };
            img.src = `/api/frame?video=${encodeURIComponent(vpath)}&t=${currentTimestamp}&_=${Date.now()}`;
        }

        function initScrubber() {
            const track = document.getElementById("scrubTrack");
            let isScrubbing = false;

            const onMove = (e) => {
                if (!isScrubbing) return;
                const rect = track.getBoundingClientRect();
                const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
                seekTimestamp(pos * videoMeta.duration);
            };

            track.addEventListener("mousedown", (e) => {
                isScrubbing = true;
                onMove(e);
                window.addEventListener("mousemove", onMove);
                window.addEventListener("mouseup", () => {
                    isScrubbing = false;
                    window.removeEventListener("mousemove", onMove);
                }, { once: true });
            });
        }

        // Cropper Drag & Resize Interactions
        function initCropperEvents() {
            cropBox.addEventListener("mousedown", (e) => {
                if (e.target.classList.contains("crop-handle")) {
                    isResizingCrop = true;
                    activeHandle = e.target.getAttribute("data-dir");
                } else {
                    isDraggingCrop = true;
                }
                dragStart = { x: e.clientX, y: e.clientY };
                initialCrop = { ...cropState };
                e.preventDefault();

                const onMouseMove = (ev) => {
                    const scaleX = canvas.width / canvas.clientWidth;
                    const scaleY = canvas.height / canvas.clientHeight;
                    const dx = (ev.clientX - dragStart.x) * scaleX;
                    const dy = (ev.clientY - dragStart.y) * scaleY;

                    if (isDraggingCrop) {
                        cropState.x = Math.max(0, Math.min(canvas.width - initialCrop.w, initialCrop.x + dx));
                        cropState.y = Math.max(0, Math.min(canvas.height - initialCrop.h, initialCrop.y + dy));
                    } else if (isResizingCrop) {
                        if (activeHandle === "se") {
                            cropState.w = Math.max(80, Math.min(canvas.width - initialCrop.x, initialCrop.w + dx));
                            cropState.h = Math.max(80, Math.min(canvas.height - initialCrop.y, initialCrop.h + dy));
                        } else if (activeHandle === "nw") {
                            const nw = Math.max(80, initialCrop.w - dx);
                            const nh = Math.max(80, initialCrop.h - dy);
                            cropState.x = initialCrop.x + (initialCrop.w - nw);
                            cropState.y = initialCrop.y + (initialCrop.h - nh);
                            cropState.w = nw;
                            cropState.h = nh;
                        } else if (activeHandle === "ne") {
                            cropState.w = Math.max(80, Math.min(canvas.width - initialCrop.x, initialCrop.w + dx));
                            const nh = Math.max(80, initialCrop.h - dy);
                            cropState.y = initialCrop.y + (initialCrop.h - nh);
                            cropState.h = nh;
                        } else if (activeHandle === "sw") {
                            const nw = Math.max(80, initialCrop.w - dx);
                            cropState.x = initialCrop.x + (initialCrop.w - nw);
                            cropState.w = nw;
                            cropState.h = Math.max(80, Math.min(canvas.height - initialCrop.y, initialCrop.h + dy));
                        }
                    }
                    updateCropBoxDOM();
                    updateCliCommand();
                };

                const onMouseUp = () => {
                    isDraggingCrop = false;
                    isResizingCrop = false;
                    window.removeEventListener("mousemove", onMouseMove);
                    window.removeEventListener("mouseup", onMouseUp);
                    updatePhoneSimulator();
                };

                window.addEventListener("mousemove", onMouseMove);
                window.addEventListener("mouseup", onMouseUp);
            });
        }

        function updateCropBoxDOM() {
            if (!canvas.clientWidth || !canvas.clientHeight) return;
            const scaleX = canvas.clientWidth / canvas.width;
            const scaleY = canvas.clientHeight / canvas.height;

            const cRect = canvas.getBoundingClientRect();
            const pRect = cropContainer.getBoundingClientRect();
            const offsetLeft = cRect.left - pRect.left;
            const offsetTop = cRect.top - pRect.top;

            cropBox.style.left = (offsetLeft + cropState.x * scaleX) + "px";
            cropBox.style.top = (offsetTop + cropState.y * scaleY) + "px";
            cropBox.style.width = (cropState.w * scaleX) + "px";
            cropBox.style.height = (cropState.h * scaleY) + "px";

            document.getElementById("coordDisplay").innerText =
                `--box ${Math.round(cropState.x)},${Math.round(cropState.y)},${Math.round(cropState.w)},${Math.round(cropState.h)}`;
        }

        function applyPreset(name) {
            const w = canvas.width || 1920;
            const h = canvas.height || 1080;
            if (name === "skribbl") {
                cropState = { x: 495, y: 120, w: 840, h: 660 };
            } else if (name === "discord") {
                cropState = { x: 15, y: 30, w: 360, h: 390 };
            } else if (name === "square") {
                const side = Math.min(w, h) * 0.85;
                cropState = { x: (w - side)/2, y: (h - side)/2, w: side, h: side };
            } else if (name === "full") {
                cropState = { x: 0, y: 0, w, h };
            }
            updateCropBoxDOM();
            updatePhoneSimulator();
            updateCliCommand();
        }

        function updatePhoneSimulator(sourceImg) {
            const bannerText = document.getElementById("bannerText").value;
            const colorHex = document.getElementById("bannerColorHex").value;
            const phoneBanner = document.getElementById("phoneBanner");
            phoneBanner.innerText = bannerText || "Universal Reel";
            phoneBanner.style.backgroundColor = colorHex;

            const phoneBg = document.getElementById("phoneBg");
            const phoneCard = document.getElementById("phoneCard");

            if (canvas.width > 0) {
                const fullDataUrl = canvas.toDataURL("image/jpeg", 0.7);
                phoneBg.style.backgroundImage = `url(${fullDataUrl})`;

                // Render cropped section to phoneCard
                const tempC = document.createElement("canvas");
                tempC.width = cropState.w;
                tempC.height = cropState.h;
                const tCtx = tempC.getContext("2d");
                tCtx.drawImage(canvas, cropState.x, cropState.y, cropState.w, cropState.h, 0, 0, cropState.w, cropState.h);
                phoneCard.style.backgroundImage = `url(${tempC.toDataURL("image/jpeg", 0.85)})`;
            }
        }

        function updateStickerPreview() {
            const sName = document.getElementById("stickerSelect").value;
            const stkImg = document.getElementById("phoneSticker");
            if (sName) {
                stkImg.src = `/stickers/${sName}_sticker.png`;
                stkImg.style.display = "block";
            } else {
                stkImg.style.display = "none";
            }
            updateCliCommand();
        }

        function updateCliCommand() {
            const vpath = document.getElementById("videoPath").value.trim() || "video.mp4";
            const layout = document.getElementById("layoutSelect").value;
            const bText = document.getElementById("bannerText").value;
            const bColor = document.getElementById("bannerColorHex").value;
            const stk = document.getElementById("stickerSelect").value;
            const stkTime = document.getElementById("stickerTime").value;

            let cmd = `python clipper.py render "${vpath}" --out reel.mp4 --layout ${layout} --box ${Math.round(cropState.x)},${Math.round(cropState.y)},${Math.round(cropState.w)},${Math.round(cropState.h)} --gpu`;
            if (bText) cmd += ` --top-header "${bText}"`;
            if (bColor) cmd += ` --banner-color "${bColor}"`;
            if (stk) cmd += ` --sticker ${stk}`;
            if (stkTime) cmd += ` --sticker-time ${stkTime}`;

            document.getElementById("cliCommandBox").innerText = cmd;
        }

        function formatTime(sec) {
            const m = Math.floor(sec / 60);
            const s = (sec % 60).toFixed(1);
            return `${m}:${s < 10 ? '0' : ''}${s}`;
        }

        async function triggerPreview() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter video path first");
            const btn = document.getElementById("previewBtn");
            btn.innerText = "⏳ Generating Previews (AMD GPU)...";
            btn.disabled = true;

            const payload = {
                video: vpath,
                layout: document.getElementById("layoutSelect").value,
                box: [Math.round(cropState.x), Math.round(cropState.y), Math.round(cropState.w), Math.round(cropState.h)],
                top_header: document.getElementById("bannerText").value,
                banner_color: document.getElementById("bannerColorHex").value,
                sticker: document.getElementById("stickerSelect").value || null,
                start_time: 0.0,
                duration: videoMeta.duration || 30.0
            };

            try {
                const res = await fetch("/api/preview", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (data.previews) {
                    const gallery = document.getElementById("snapshotGallery");
                    gallery.innerHTML = "";
                    data.previews.forEach((pUrl, idx) => {
                        const card = document.createElement("div");
                        card.className = "snapshot-card";
                        card.innerHTML = `<img src="${pUrl}" alt="Preview #${idx+1}">`;
                        gallery.appendChild(card);
                    });
                } else {
                    alert("Preview error: " + (data.error || "Unknown"));
                }
            } catch (e) {
                alert("Preview request failed: " + e.message);
            } finally {
                btn.innerHTML = "<span>⚡</span> Instant Snapshot Preview (0.8s)";
                btn.disabled = false;
            }
        }

        async function triggerRender() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter video path first");

            const box = document.getElementById("renderStatusBox");
            const fill = document.getElementById("progressFill");
            const title = document.getElementById("renderStatusTitle");
            const pct = document.getElementById("renderStatusPct");
            const doneActions = document.getElementById("renderDoneActions");
            const renderBtn = document.getElementById("renderBtn");

            box.style.display = "flex";
            doneActions.style.display = "none";
            fill.style.width = "15%";
            title.innerText = "Rendering on AMD Radeon RX 9060 XT (Hardware AMF)...";
            pct.innerText = "15%";
            renderBtn.disabled = true;

            const payload = {
                video: vpath,
                layout: document.getElementById("layoutSelect").value,
                box: [Math.round(cropState.x), Math.round(cropState.y), Math.round(cropState.w), Math.round(cropState.h)],
                top_header: document.getElementById("bannerText").value,
                banner_color: document.getElementById("bannerColorHex").value,
                sticker: document.getElementById("stickerSelect").value || null,
                start_time: 0.0,
                duration: videoMeta.duration || 30.0
            };

            try {
                const res = await fetch("/api/render", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload)
                });
                const initData = await res.json();
                const jobId = initData.job_id;

                // Poll status
                const pollInterval = setInterval(async () => {
                    const sRes = await fetch(`/api/status?id=${jobId}`);
                    const sData = await sRes.json();
                    if (sData.status === "rendering") {
                        fill.style.width = "65%";
                        pct.innerText = "65%";
                    } else if (sData.status === "done") {
                        clearInterval(pollInterval);
                        fill.style.width = "100%";
                        pct.innerText = "100%";
                        title.innerText = `🎉 Reel Rendered Successfully in ${sData.elapsed}s (${sData.size_mb} MB)`;
                        doneActions.style.display = "flex";
                        document.getElementById("downloadVideoBtn").href = sData.download_url;
                        renderBtn.disabled = false;
                    } else if (sData.status === "error") {
                        clearInterval(pollInterval);
                        title.innerText = "❌ Render failed: " + sData.error;
                        renderBtn.disabled = false;
                    }
                }, 800);
            } catch (e) {
                alert("Render call failed: " + e.message);
                renderBtn.disabled = false;
            }
        }
    </script>
</body>
</html>"""

def run_ui(port: int = 8080, host: str = "127.0.0.1", open_browser: bool = True):
    """Launch the Clipper Visual Web UI server."""
    server_address = (host, port)
    httpd = ThreadingHTTPServer(server_address, ClipperRequestHandler)
    url = f"http://{host}:{port}/"
    print("\n" + "=" * 64)
    print(f"🎬 Universal Clipper Studio: Web UI Running!")
    print(f"   Local URL:        {url}")
    print(f"   Hardware Encode:  {'AMD AMF H.264 (Active)' if is_amf_available() else 'CPU libx264'}")
    print(f"   Hardware Decode:  {'d3d11va (Active)' if is_amf_available() else 'CPU standard'}")
    print("=" * 64 + "\n")

    if open_browser:
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[Clipper UI] Server stopped by user.")
    finally:
        httpd.server_close()
