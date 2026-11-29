#!/usr/bin/env python3
"""
Interactive Visual Web Cropper & Reel Studio for Universal Clipper
Features:
- In-Studio HTML5 Video Player preview upon render completion with 1-click Download, Reveal in Explorer, and Play in Media Player
- Direct saves to project 'reels/' directory with clean sanitized filenames (e.g. sachha_sanatani_20261129_1512.mp4)
- Freeform 2D Canvas Dragging & Resizing (Move and scale Video Card, Sticker, Subtitle, and Banner anywhere like CapCut/Canva)
- Clean Subtitle Rendering (Zero ASS tag glitches, live text input, and yellow pop highlight)
- Precision timeline scrubber with I/O range trimming, hotkeys, and frame stepping
- Single-box and Dual-box cropping with strict boundary clamping (No negative coordinates)
- Social Media Safe-Zone HUD overlay (Instagram Reels / TikTok / Shorts)
- Multi-clip batch queue with one-click AMD AMF GPU batch rendering & reels.json export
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

# In-memory storage for active render and batch jobs
RENDER_JOBS = {}
BATCH_JOBS = {}
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CACHE_DIR = os.path.join(PROJECT_ROOT, ".clipper_ui_cache")
os.makedirs(CACHE_DIR, exist_ok=True)
PREVIEWS_DIR = os.path.join(CACHE_DIR, "previews")
RENDERS_DIR = os.path.join(PROJECT_ROOT, "reels")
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
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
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

        elif path == "/api/open":
            filename = query.get("file", [""])[0]
            filepath = os.path.join(RENDERS_DIR, filename)
            if os.path.exists(filepath):
                if sys.platform == "win32":
                    os.startfile(filepath)
                self.send_json({"status": "ok"})
            else:
                self.send_json({"error": "File not found"}, status=404)
            return

        elif path == "/api/reveal":
            filename = query.get("file", [""])[0]
            filepath = os.path.join(RENDERS_DIR, filename)
            if os.path.exists(filepath):
                if sys.platform == "win32":
                    subprocess.run(["explorer.exe", f"/select,{os.path.abspath(filepath)}"])
                self.send_json({"status": "ok"})
            else:
                self.send_json({"error": "File not found"}, status=404)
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

        elif path == "/api/batch_status":
            batch_id = query.get("id", [""])[0]
            if batch_id in BATCH_JOBS:
                self.send_json(BATCH_JOBS[batch_id])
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
        elif path == "/api/batch_render":
            self.handle_batch_render(payload)
        elif path == "/api/upload_sticker":
            self.handle_upload_sticker(payload)
        else:
            self.send_response(404)
            self.end_headers()

    def handle_upload_sticker(self, payload):
        import base64
        import re
        filename = payload.get("filename", "sticker.png")
        data_base64 = payload.get("data_base64", "")
        if not data_base64:
            self.send_json({"error": "No image data provided"}, status=400)
            return

        if "," in data_base64:
            data_base64 = data_base64.split(",", 1)[1]

        try:
            img_bytes = base64.b64decode(data_base64)
            clean_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", os.path.basename(filename))
            if not clean_name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                clean_name += ".png"
            os.makedirs(STICKERS_DIR, exist_ok=True)
            save_path = os.path.join(STICKERS_DIR, clean_name)
            with open(save_path, "wb") as f:
                f.write(img_bytes)
            name = os.path.splitext(clean_name)[0].replace("_sticker", "")
            self.send_json({
                "status": "ok",
                "filename": clean_name,
                "name": name,
                "url": f"/stickers/{clean_name}"
            })
        except Exception as e:
            self.send_json({"error": str(e)}, status=500)

    def handle_preview(self, payload):
        video = payload.get("video")
        if not video or not os.path.exists(video):
            self.send_json({"error": "Video file not found"}, status=404)
            return

        layout = payload.get("layout", "ambient_card")
        box = payload.get("box", None)
        content_box = tuple(box) if box and len(box) == 4 else None
        main_crop = payload.get("main_crop", "640:480:320:160")
        sec_crop = payload.get("sec_crop", "230:250:0:15")
        top_header = payload.get("top_header", None)
        banner_color = payload.get("banner_color", None)
        if banner_color and isinstance(banner_color, str):
            clean = banner_color.strip().lstrip("#")
            if len(clean) == 6:
                banner_color = (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), 255)

        sticker = payload.get("sticker", None)
        sticker_time = payload.get("sticker_time", None)
        if sticker_time and isinstance(sticker_time, list) and len(sticker_time) == 2:
            sticker_time = (float(sticker_time[0]), float(sticker_time[1]))

        c_start = float(payload.get("start_time", 0.0))
        c_dur = float(payload.get("duration", 30.0))

        # 2D Freeform transform coordinates
        card_pos = tuple(payload["card_pos"]) if payload.get("card_pos") and len(payload["card_pos"]) == 2 else None
        card_size = tuple(payload["card_size"]) if payload.get("card_size") and len(payload["card_size"]) == 2 else None
        sticker_pos = tuple(payload["sticker_pos"]) if payload.get("sticker_pos") and len(payload["sticker_pos"]) == 4 else None

        # Punch zoom cues
        punch_cues = []
        raw_punches = payload.get("punch_cues", [])
        if raw_punches:
            for p in raw_punches:
                if len(p) >= 2:
                    punch_cues.append((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 1.25))

        progress_bar = bool(payload.get("progress_bar", False))
        progress_bar_color = payload.get("progress_bar_color", "0xff5e00@1.0")

        # Subtitles & Emojis
        sub_text = payload.get("sub_text", None)
        sub_anim = payload.get("sub_anim", "pop")
        inject_emojis = bool(payload.get("inject_emojis", False))
        pacing_mode = payload.get("pacing_mode", "phrases")
        margin_v = int(payload.get("margin_v", 260))

        job_prefix = f"prev_{int(time.time()*1000)}"
        out_base = os.path.join(PREVIEWS_DIR, f"{job_prefix}.mp4")

        try:
            preview_files = render_reel(
                input_video=video,
                output_video=out_base,
                layout=layout,
                content_box=content_box,
                card_pos=card_pos,
                card_size=card_size,
                main_crop=main_crop,
                sec_crop=sec_crop,
                start_time=c_start,
                duration=c_dur,
                top_header=top_header,
                banner_color=banner_color,
                sticker_path=sticker,
                sticker_pos=sticker_pos,
                sticker_time=sticker_time,
                punch_cues=punch_cues if punch_cues else None,
                progress_bar=progress_bar,
                progress_bar_color=progress_bar_color,
                sub_text=sub_text,
                sub_anim=sub_anim,
                inject_emojis=inject_emojis,
                pacing_mode=pacing_mode,
                margin_v=margin_v,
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

        title_raw = (payload.get("top_header") or "reel").strip()
        title_slug = "".join([c if c.isalnum() else "_" for c in title_raw][:24]).strip("_").lower()
        if not title_slug:
            title_slug = "reel"
        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        out_name = f"{title_slug}_{timestamp_str}.mp4"
        out_path = os.path.join(RENDERS_DIR, out_name)
        job_id = str(uuid.uuid4())[:8]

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
                main_crop = payload.get("main_crop", "640:480:320:160")
                sec_crop = payload.get("sec_crop", "230:250:0:15")
                top_header = payload.get("top_header", None)
                banner_color = payload.get("banner_color", None)
                if banner_color and isinstance(banner_color, str):
                    clean = banner_color.strip().lstrip("#")
                    if len(clean) == 6:
                        banner_color = (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), 255)

                sticker = payload.get("sticker", None)
                sticker_time = payload.get("sticker_time", None)
                if sticker_time and isinstance(sticker_time, list) and len(sticker_time) == 2:
                    sticker_time = (float(sticker_time[0]), float(sticker_time[1]))

                c_start = float(payload.get("start_time", 0.0))
                c_dur = float(payload.get("duration", 30.0))

                # 2D Freeform transform coordinates
                card_pos = tuple(payload["card_pos"]) if payload.get("card_pos") and len(payload["card_pos"]) == 2 else None
                card_size = tuple(payload["card_size"]) if payload.get("card_size") and len(payload["card_size"]) == 2 else None
                sticker_pos = tuple(payload["sticker_pos"]) if payload.get("sticker_pos") and len(payload["sticker_pos"]) == 4 else None

                # Punch zoom cues
                punch_cues = []
                raw_punches = payload.get("punch_cues", [])
                if raw_punches:
                    for p in raw_punches:
                        if len(p) >= 2:
                            punch_cues.append((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 1.25))

                progress_bar = bool(payload.get("progress_bar", False))
                progress_bar_color = payload.get("progress_bar_color", "0xff5e00@1.0")

                # Subtitles & Emojis
                sub_text = payload.get("sub_text", None)
                sub_anim = payload.get("sub_anim", "pop")
                inject_emojis = bool(payload.get("inject_emojis", False))
                pacing_mode = payload.get("pacing_mode", "phrases")
                margin_v = int(payload.get("margin_v", 260))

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
                    card_pos=card_pos,
                    card_size=card_size,
                    main_crop=main_crop,
                    sec_crop=sec_crop,
                    start_time=c_start,
                    duration=c_dur,
                    top_header=top_header,
                    banner_color=banner_color,
                    sticker_path=sticker,
                    sticker_pos=sticker_pos,
                    sticker_time=sticker_time,
                    punch_cues=punch_cues if punch_cues else None,
                    progress_bar=progress_bar,
                    progress_bar_color=progress_bar_color,
                    sub_text=sub_text,
                    sub_anim=sub_anim,
                    inject_emojis=inject_emojis,
                    pacing_mode=pacing_mode,
                    margin_v=margin_v,
                    sfx_cues=sfx_cues if sfx_cues else None,
                    prefer_gpu=True
                )

                size_mb = os.path.getsize(out_path) / (1024 * 1024)
                elapsed = time.time() - RENDER_JOBS[job_id]["start_time"]
                RENDER_JOBS[job_id]["status"] = "done"
                RENDER_JOBS[job_id]["progress"] = 100
                RENDER_JOBS[job_id]["size_mb"] = round(size_mb, 2)
                RENDER_JOBS[job_id]["elapsed"] = round(elapsed, 1)
                RENDER_JOBS[job_id]["out_file"] = out_name
                RENDER_JOBS[job_id]["out_path"] = out_path
                RENDER_JOBS[job_id]["download_url"] = f"/renders/{out_name}"
            except Exception as e:
                RENDER_JOBS[job_id]["status"] = "error"
                RENDER_JOBS[job_id]["error"] = str(e)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        self.send_json({"status": "started", "job_id": job_id})

    def handle_batch_render(self, payload):
        reels = payload.get("reels", [])
        if not reels:
            self.send_json({"error": "No reels in batch queue"}, status=400)
            return

        batch_id = str(uuid.uuid4())[:8]
        BATCH_JOBS[batch_id] = {
            "status": "rendering",
            "batch_id": batch_id,
            "total_count": len(reels),
            "current_idx": 0,
            "completed": [],
            "errors": [],
            "start_time": time.time()
        }

        def batch_worker():
            for idx, r in enumerate(reels):
                BATCH_JOBS[batch_id]["current_idx"] = idx + 1
                BATCH_JOBS[batch_id]["current_title"] = r.get("title", f"Reel {idx+1}")

                title_raw = r.get("title", f"reel_{idx+1}").strip()
                title_slug = "".join([c if c.isalnum() else "_" for c in title_raw][:24]).strip("_").lower()
                if not title_slug:
                    title_slug = f"reel_{idx+1}"
                timestamp_str = time.strftime("%Y%m%d_%H%M%S")
                out_name = f"{title_slug}_{timestamp_str}.mp4"
                out_path = os.path.join(RENDERS_DIR, out_name)

                try:
                    box = r.get("box", None)
                    content_box = tuple(box) if box and len(box) == 4 else None
                    b_color = r.get("banner_color", None)
                    if b_color and isinstance(b_color, str):
                        clean = b_color.strip().lstrip("#")
                        if len(clean) == 6:
                            b_color = (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), 255)

                    s_time = r.get("sticker_time", None)
                    if s_time and isinstance(s_time, list) and len(s_time) == 2:
                        s_time = (float(s_time[0]), float(s_time[1]))

                    c_pos = tuple(r["card_pos"]) if r.get("card_pos") and len(r["card_pos"]) == 2 else None
                    c_size = tuple(r["card_size"]) if r.get("card_size") and len(r["card_size"]) == 2 else None
                    s_pos = tuple(r["sticker_pos"]) if r.get("sticker_pos") and len(r["sticker_pos"]) == 4 else None

                    p_cues = []
                    for p in r.get("punch_cues", []):
                        if len(p) >= 2:
                            p_cues.append((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 1.25))

                    render_reel(
                        input_video=r["video"],
                        output_video=out_path,
                        layout=r.get("layout", "ambient_card"),
                        content_box=content_box,
                        card_pos=c_pos,
                        card_size=c_size,
                        main_crop=r.get("main_crop", "640:480:320:160"),
                        sec_crop=r.get("sec_crop", "230:250:0:15"),
                        start_time=float(r.get("start_time", 0.0)),
                        duration=float(r.get("duration", 30.0)),
                        top_header=r.get("top_header", None),
                        banner_color=b_color,
                        sticker_path=r.get("sticker", None),
                        sticker_pos=s_pos,
                        sticker_time=s_time,
                        punch_cues=p_cues if p_cues else None,
                        progress_bar=bool(r.get("progress_bar", False)),
                        progress_bar_color=r.get("progress_bar_color", "0xff5e00@1.0"),
                        sub_text=r.get("sub_text", None),
                        sub_anim=r.get("sub_anim", "pop"),
                        inject_emojis=bool(r.get("inject_emojis", False)),
                        pacing_mode=r.get("pacing_mode", "phrases"),
                        margin_v=int(r.get("margin_v", 260)),
                        prefer_gpu=True
                    )
                    BATCH_JOBS[batch_id]["completed"].append({
                        "title": r.get("title", f"Reel {idx+1}"),
                        "file": out_name,
                        "url": f"/renders/{out_name}",
                        "size_mb": round(os.path.getsize(out_path) / (1024*1024), 2)
                    })
                except Exception as e:
                    BATCH_JOBS[batch_id]["errors"].append({
                        "title": r.get("title", f"Reel {idx+1}"),
                        "error": str(e)
                    })

            BATCH_JOBS[batch_id]["status"] = "done"
            BATCH_JOBS[batch_id]["elapsed"] = round(time.time() - BATCH_JOBS[batch_id]["start_time"], 1)

        thread = threading.Thread(target=batch_worker, daemon=True)
        thread.start()

        self.send_json({"status": "started", "batch_id": batch_id})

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
    <meta name="description" content="Universal Clipper Studio — Hardware-accelerated 9:16 vertical video cropper, subtitle editor, and reel studio for Instagram Reels, Shorts, and TikTok.">
    <meta name="theme-color" content="#0c0d10">
    <meta property="og:title" content="Universal Clipper Studio | AMD GPU Accelerated 9:16 Studio">
    <meta property="og:description" content="Precision cropper, subtitle animator, and 60fps AMD AMF hardware video rendering suite.">
    <meta property="og:type" content="website">
    <link rel="icon" href="data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><text y=%22.9em%22 font-size=%2290%22>🎬</text></svg>">
    <title>Universal Clipper Studio | AMD GPU Accelerated</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
    <style>
        :root {
            /* Obsidian Cinema Console Palette */
            --bg-canvas: #07080c;
            --bg-deck: #0d1017;
            --bg-surface: #131722;
            --bg-surface-hover: #1a2030;
            --bg-card: #10141f;
            
            --border-subtle: #1a1f2c;
            --border-medium: #272f42;
            --border-highlight: #3c4764;
            
            --accent-flame: #ff5e00;
            --accent-flame-glow: rgba(255, 94, 0, 0.32);
            --accent-amber: #f59e0b;
            --accent-cyan: #06b6d4;
            --accent-cyan-glow: rgba(6, 182, 212, 0.32);
            --accent-blurple: #5865f2;
            --accent-emerald: #10b981;
            --accent-emerald-glow: rgba(16, 185, 129, 0.28);
            --accent-rose: #f43f5e;
            
            --text-high: #f8fafc;
            --text-medium: #94a3b8;
            --text-low: #64748b;
            
            --radius-base: 6px;
            --radius-md: 10px;
            --radius-lg: 16px;
            --radius-full: 9999px;

            /* Backwards compatibility aliases */
            --bg-base: var(--bg-canvas);
            --primary: var(--accent-flame);
            --primary-glow: var(--accent-flame-glow);
            --accent: var(--accent-cyan);
            --accent-glow: var(--accent-cyan-glow);
            --border: var(--border-subtle);
            --border-focus: var(--accent-cyan);
            --text-main: var(--text-high);
            --text-muted: var(--text-medium);
            --discord: var(--accent-blurple);
            --success: var(--accent-emerald);
            --danger: var(--accent-rose);
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        /* Custom Obsidian Scrollbars */
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: var(--bg-canvas); }
        ::-webkit-scrollbar-thumb { background: var(--border-medium); border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: var(--border-highlight); }

        body {
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-canvas);
            background-image: 
                radial-gradient(ellipse 90% 40% at 50% -10%, rgba(255, 94, 0, 0.08), transparent 70%),
                radial-gradient(circle 1px at 20px 20px, rgba(255, 255, 255, 0.02) 1px, transparent 0);
            background-size: 100% 100%, 24px 24px;
            color: var(--text-high);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            overflow-x: hidden;
            letter-spacing: -0.01em;
        }

        /* Studio Command Rail (Top Navigation Header) */
        header {
            background: rgba(13, 16, 23, 0.88);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border-bottom: 1px solid var(--border-subtle);
            padding: 12px 28px;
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
            font-size: 1.15rem;
            font-weight: 800;
            letter-spacing: -0.03em;
            text-wrap: balance;
        }
        .brand-icon {
            font-size: 1.3rem;
            filter: drop-shadow(0 0 10px rgba(255, 94, 0, 0.5));
        }
        .brand-badge {
            background: linear-gradient(135deg, #ff5e00, #e11d48);
            color: #fff;
            padding: 3px 8px;
            border-radius: var(--radius-base);
            font-size: 0.7rem;
            font-weight: 800;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            box-shadow: 0 2px 10px rgba(255, 94, 0, 0.3);
        }
        .header-actions {
            display: flex;
            align-items: center;
            gap: 14px;
        }
        .gpu-badge {
            display: flex;
            align-items: center;
            gap: 8px;
            background: rgba(16, 185, 129, 0.08);
            border: 1px solid rgba(16, 185, 129, 0.28);
            color: #34d399;
            padding: 6px 14px;
            border-radius: var(--radius-full);
            font-size: 0.8rem;
            font-weight: 600;
            font-family: 'JetBrains Mono', monospace;
            box-shadow: 0 0 15px rgba(16, 185, 129, 0.1);
        }
        .dot-pulse {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: #10b981;
            box-shadow: 0 0 8px #10b981;
            animation: pulse 1.8s infinite;
        }
        @keyframes pulse { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.8); } }

        /* Workspace Console Grid */
        .workspace {
            display: grid;
            grid-template-columns: 1.2fr 0.8fr;
            gap: 22px;
            padding: 22px 28px;
            max-width: 1800px;
            margin: 0 auto;
            width: 100%;
            flex: 1;
        }
        @media (max-width: 1320px) {
            .workspace { grid-template-columns: 1fr; }
        }

        .panel {
            background: var(--bg-deck);
            border: 1px solid var(--border-subtle);
            border-radius: var(--radius-lg);
            padding: 20px;
            display: flex;
            flex-direction: column;
            gap: 18px;
            box-shadow: 0 16px 36px rgba(0, 0, 0, 0.45);
        }
        .panel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 1px solid var(--border-subtle);
            padding-bottom: 14px;
        }
        .panel-title {
            font-size: 1.05rem;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 10px;
            text-wrap: balance;
            letter-spacing: -0.02em;
        }
        .sr-only {
            position: absolute;
            width: 1px;
            height: 1px;
            padding: 0;
            margin: -1px;
            overflow: hidden;
            clip: rect(0, 0, 0, 0);
            white-space: nowrap;
            border: 0;
        }
        .tabular-nums {
            font-variant-numeric: tabular-nums;
            font-feature-settings: "tnum";
        }

        /* Form Controls & Inputs */
        .input-group {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .input-label {
            font-size: 0.76rem;
            font-weight: 700;
            color: var(--text-medium);
            text-transform: uppercase;
            letter-spacing: 0.06em;
            display: block;
        }
        .row-flex {
            display: flex;
            gap: 10px;
            align-items: center;
        }
        input[type="text"], input[type="number"], select {
            background: var(--bg-card);
            border: 1px solid var(--border-subtle);
            color: var(--text-high);
            padding: 10px 14px;
            border-radius: var(--radius-md);
            font-family: inherit;
            font-size: 0.88rem;
            outline: none;
            transition: border-color 0.15s ease-out, box-shadow 0.15s ease-out, background-color 0.15s ease-out;
            width: 100%;
        }
        input[type="text"]:focus-visible, input[type="number"]:focus-visible, select:focus-visible {
            border-color: var(--accent-cyan);
            box-shadow: 0 0 0 3px var(--accent-cyan-glow);
            outline: none;
        }
        input[type="text"]::placeholder, input[type="number"]::placeholder {
            color: var(--text-low);
        }

        /* Tactical Button Suite */
        .btn {
            background: var(--bg-surface);
            border: 1px solid var(--border-medium);
            color: var(--text-high);
            padding: 10px 18px;
            border-radius: var(--radius-md);
            font-weight: 600;
            font-size: 0.88rem;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            transition: transform 0.15s ease-out, background-color 0.15s ease-out, box-shadow 0.15s ease-out, border-color 0.15s ease-out;
            white-space: nowrap;
            letter-spacing: -0.01em;
            user-select: none;
        }
        .btn:hover {
            background: var(--bg-surface-hover);
            border-color: var(--border-highlight);
            transform: translateY(-1px);
        }
        .btn:active {
            transform: translateY(0);
        }
        .btn:focus-visible {
            outline: 2px solid var(--accent-cyan);
            outline-offset: 2px;
        }
        .btn-primary {
            background: linear-gradient(135deg, #ff5e00 0%, #ea1d45 100%);
            border: 1px solid rgba(255, 255, 255, 0.2);
            color: #fff;
            font-weight: 700;
            box-shadow: 0 4px 18px var(--accent-flame-glow);
        }
        .btn-primary:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 24px rgba(255, 94, 0, 0.45);
            background: linear-gradient(135deg, #ff6b14 0%, #f42c55 100%);
        }
        .btn-accent {
            background: rgba(6, 182, 212, 0.14);
            border: 1px solid rgba(6, 182, 212, 0.4);
            color: #22d3ee;
            font-weight: 700;
        }
        .btn-accent:hover {
            background: rgba(6, 182, 212, 0.24);
            border-color: #22d3ee;
            color: #fff;
            box-shadow: 0 4px 16px var(--accent-cyan-glow);
        }
        .btn-sm {
            padding: 6px 12px;
            font-size: 0.8rem;
            border-radius: var(--radius-base);
        }

        /* Dual-Box Segmented Mode Switcher */
        .box-mode-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: var(--bg-card);
            padding: 6px 10px;
            border-radius: var(--radius-md);
            border: 1px solid var(--border-subtle);
        }
        .mode-toggle-group {
            display: flex;
            gap: 6px;
        }
        .mode-btn {
            background: transparent;
            border: 1px solid transparent;
            color: var(--text-medium);
            padding: 6px 14px;
            border-radius: var(--radius-base);
            font-size: 0.8rem;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.15s ease-out;
        }
        .mode-btn:hover {
            color: var(--text-high);
        }
        .mode-btn.active {
            background: var(--bg-surface-hover);
            color: #fff;
            border-color: var(--border-medium);
            box-shadow: 0 2px 8px rgba(0,0,0,0.4);
        }
        .dual-tabs {
            display: none;
            gap: 8px;
        }
        .dual-tab {
            padding: 4px 12px;
            border-radius: var(--radius-base);
            font-size: 0.78rem;
            font-weight: 700;
            cursor: pointer;
            border: 1px solid transparent;
            transition: all 0.15s ease-out;
        }
        .dual-tab.tab-box1 { background: rgba(255, 94, 0, 0.15); color: #ff7824; border-color: rgba(255, 94, 0, 0.35); }
        .dual-tab.tab-box2 { background: rgba(88, 101, 242, 0.15); color: #818cf8; border-color: rgba(88, 101, 242, 0.35); }
        .dual-tab.active-tab { filter: brightness(1.3); box-shadow: 0 0 12px currentColor; }

        /* Cinema Source Monitor (16:9 Deck) */
        .crop-container {
            position: relative;
            width: 100%;
            background: #000;
            border-radius: var(--radius-md);
            overflow: hidden;
            border: 1px solid var(--border-medium);
            user-select: none;
            display: flex;
            align-items: center;
            justify-content: center;
            min-height: 400px;
            box-shadow: inset 0 0 40px rgba(0, 0, 0, 0.9);
        }
        #sourceCanvas {
            max-width: 100%;
            max-height: 520px;
            display: block;
            margin: 0 auto;
        }

        /* Crop Bounding Boxes on Source */
        .crop-box {
            position: absolute;
            cursor: move;
            display: none;
        }
        .crop-box-1 {
            border: 2px solid var(--accent-flame);
            box-shadow: 0 0 16px var(--accent-flame-glow);
        }
        .crop-box-2 {
            border: 2px dashed var(--accent-blurple);
            box-shadow: 0 0 16px rgba(88, 101, 242, 0.4);
            display: none;
        }
        .crop-box-2.active-edit {
            border-style: solid;
        }
        .crop-handle {
            position: absolute;
            width: 12px;
            height: 12px;
            background: #fff;
            border: 2px solid var(--accent-flame);
            border-radius: 2px;
            box-shadow: 0 0 6px rgba(0,0,0,0.8);
        }
        .crop-box-2 .crop-handle {
            border-color: var(--accent-blurple);
        }
        .handle-nw { top: -6px; left: -6px; cursor: nw-resize; }
        .handle-ne { top: -6px; right: -6px; cursor: ne-resize; }
        .handle-sw { bottom: -6px; left: -6px; cursor: sw-resize; }
        .handle-se { bottom: -6px; right: -6px; cursor: se-resize; }

        /* Tactical Timeline Scrubber */
        .scrubber-wrap {
            display: flex;
            flex-direction: column;
            gap: 12px;
            background: var(--bg-card);
            padding: 16px 18px;
            border-radius: var(--radius-md);
            border: 1px solid var(--border-subtle);
        }
        .scrub-track {
            position: relative;
            width: 100%;
            height: 14px;
            background: #141824;
            background-image: repeating-linear-gradient(90deg, #1f2538, #1f2538 1px, transparent 1px, transparent 20px);
            border-radius: var(--radius-base);
            cursor: pointer;
            border: 1px solid var(--border-medium);
        }
        .scrub-cut-range {
            position: absolute;
            top: 0;
            height: 100%;
            background: rgba(255, 94, 0, 0.35);
            border-left: 2px solid var(--accent-flame);
            border-right: 2px solid var(--accent-flame);
            border-radius: 2px;
            pointer-events: none;
        }
        .scrub-playhead {
            position: absolute;
            top: -5px;
            left: 0%;
            width: 14px;
            height: 24px;
            background: var(--accent-cyan);
            border-radius: 3px;
            transform: translateX(-50%);
            box-shadow: 0 0 12px var(--accent-cyan-glow), 0 2px 6px rgba(0,0,0,0.8);
            cursor: grab;
            z-index: 10;
        }

        .timeline-controls-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 0.84rem;
        }
        .hotkey-pill {
            background: #1a2030;
            border: 1px solid #2b354e;
            padding: 2px 6px;
            border-radius: 4px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.75rem;
            color: var(--accent-flame);
            font-weight: 700;
        }
        .cut-duration-pill {
            font-family: 'JetBrains Mono', monospace;
            font-weight: 700;
            color: #38bdf8;
            background: rgba(56, 189, 248, 0.12);
            padding: 4px 10px;
            border-radius: var(--radius-base);
            border: 1px solid rgba(56, 189, 248, 0.25);
        }
        .preset-pills {
            display: flex;
            gap: 6px;
            flex-wrap: wrap;
        }
        .preset-pills .pill {
            background: #151a28;
            border: 1px solid #262f46;
            color: var(--text-medium);
            padding: 6px 12px;
            border-radius: var(--radius-base);
            font-size: 0.78rem;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.15s ease-out, background-color 0.15s ease-out, border-color 0.15s ease-out;
            font-family: inherit;
        }
        .preset-pills .pill:hover {
            background: #1e263a;
            color: #fff;
            border-color: var(--border-highlight);
            transform: translateY(-1px);
        }
        .preset-pills .pill:focus-visible {
            outline: 2px solid var(--accent-cyan);
            outline-offset: 2px;
        }

        /* 9:16 Mobile Canvas Simulator (TITANIUM SMARTPHONE CHASSIS) */
        .phone-mockup {
            width: 270px;
            height: 480px;
            background: #000;
            border-radius: 36px;
            border: 6px solid #202636;
            box-shadow: 0 20px 50px rgba(0, 0, 0, 0.8), 0 0 0 1px rgba(255,255,255,0.06);
            position: relative;
            overflow: hidden;
            user-select: none;
            flex-shrink: 0;
        }
        /* Speaker slit */
        .phone-mockup::before {
            content: '';
            position: absolute;
            top: 8px;
            left: 50%;
            transform: translateX(-50%);
            width: 44px;
            height: 4px;
            background: #2b3246;
            border-radius: 2px;
            z-index: 95;
        }
        .phone-bg {
            position: absolute;
            inset: 0;
            background-size: cover;
            background-position: center;
            filter: blur(14px) brightness(0.65);
            transform: scale(1.1);
        }

        /* Canvas Interactive Elements (Card, Sticker, Banner, Subs) */
        .canvas-el {
            position: absolute;
            cursor: move;
            z-index: 10;
            box-sizing: border-box;
            user-select: none;
        }
        .canvas-el.selected-el {
            outline: 2px solid var(--accent-flame) !important;
            box-shadow: 0 0 16px var(--accent-flame-glow) !important;
        }
        .el-handle {
            position: absolute;
            width: 10px;
            height: 10px;
            background: #fff;
            border: 2px solid var(--accent-flame);
            border-radius: 2px;
            display: none;
            z-index: 50;
        }
        .canvas-el.selected-el .el-handle {
            display: block;
        }

        .phone-banner {
            left: 25px;
            top: 18px;
            width: 220px;
            background: var(--accent-flame);
            color: #fff;
            font-weight: 800;
            font-size: 0.72rem;
            padding: 6px 12px;
            border-radius: var(--radius-md);
            border: 2px solid #fff;
            text-align: center;
            box-shadow: 0 4px 14px rgba(0,0,0,0.6);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .phone-card {
            left: 15px;
            top: 135px;
            width: 240px;
            height: 188px;
            background: #111;
            border-radius: 12px;
            border: 2px solid rgba(255, 255, 255, 0.95);
            box-shadow: 0 10px 30px rgba(0,0,0,0.8);
            overflow: hidden;
            background-size: cover;
            background-position: center;
        }
        .phone-card-sec {
            left: 70px;
            top: 330px;
            width: 130px;
            height: 100px;
            background: #18191c;
            border-radius: 10px;
            border: 2px solid var(--accent-blurple);
            box-shadow: 0 8px 24px rgba(0,0,0,0.85);
            overflow: hidden;
            background-size: cover;
            background-position: center;
            display: none;
        }
        .phone-sticker-wrapper {
            position: absolute;
            left: 95px;
            top: 48px;
            width: 80px;
            height: 80px;
            display: none;
            cursor: move;
            z-index: 25;
            user-select: none;
            box-sizing: border-box;
        }
        .phone-sticker-wrapper .phone-sticker-img {
            width: 100%;
            height: 100%;
            object-fit: cover;
            border-radius: 16px;
            border: 2px solid white;
            box-shadow: 0 6px 20px rgba(0,0,0,0.7);
            display: block;
            pointer-events: none;
        }
        .phone-mockup.drag-over {
            border-color: var(--accent-flame) !important;
            box-shadow: 0 0 35px var(--accent-flame-glow) !important;
        }
        .phone-subs {
            left: 15px;
            top: 395px;
            width: 240px;
            text-align: center;
            font-family: Impact, -apple-system, sans-serif;
            font-size: 1.15rem;
            line-height: 1.25;
            color: #fff;
            text-shadow: 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000;
            padding: 4px;
        }

        /* Social Media Safe-Zone HUD Overlay */
        .safe-zone-overlay {
            position: absolute;
            inset: 0;
            pointer-events: none;
            z-index: 80;
            display: none;
        }
        .safe-zone-top {
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 42px;
            background: rgba(244, 63, 94, 0.22);
            border-bottom: 1px dashed #f43f5e;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.62rem;
            color: #fda4af;
            font-weight: 700;
        }
        .safe-zone-right {
            position: absolute;
            top: 44px;
            bottom: 96px;
            right: 0;
            width: 44px;
            background: rgba(244, 63, 94, 0.22);
            border-left: 1px dashed #f43f5e;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            gap: 12px;
            font-size: 0.7rem;
            color: #fff;
        }
        .safe-zone-bottom {
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            height: 96px;
            background: rgba(244, 63, 94, 0.26);
            border-top: 1px dashed #f43f5e;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.65rem;
            color: #fda4af;
            font-weight: 700;
            text-align: center;
            padding: 0 10px;
        }

        /* Render Master Deck & Theater Card */
        .render-card {
            background: #0b0d14;
            border: 1px solid var(--border-medium);
            border-radius: var(--radius-md);
            padding: 18px;
            margin-top: 8px;
            animation: fadeIn 0.3s ease-out;
            box-shadow: 0 12px 32px rgba(0,0,0,0.6);
        }
        .render-progress-track {
            width: 100%;
            height: 8px;
            background: #141824;
            border-radius: 4px;
            overflow: hidden;
            border: 1px solid var(--border-subtle);
        }
        .render-progress-bar {
            height: 100%;
            background: linear-gradient(90deg, #ff5e00, #06b6d4, #10b981);
            width: 0%;
            transition: width 0.3s ease-out;
        }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

        /* Bottom Multi-Clip Batch Queue */
        .batch-section {
            background: var(--bg-deck);
            border: 1px solid var(--border-subtle);
            border-radius: var(--radius-lg);
            padding: 22px;
            display: flex;
            flex-direction: column;
            gap: 16px;
            max-width: 1800px;
            margin: 0 auto 36px auto;
            width: calc(100% - 56px);
            box-shadow: 0 16px 36px rgba(0, 0, 0, 0.45);
        }
        .batch-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }
        .batch-table th, .batch-table td {
            padding: 12px 16px;
            text-align: left;
            border-bottom: 1px solid var(--border-subtle);
        }
        .batch-table th {
            color: var(--text-medium);
            text-transform: uppercase;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.05em;
        }
        .batch-table tr:hover { background: rgba(255, 255, 255, 0.02); }
        .badge-status {
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 700;
            font-family: 'JetBrains Mono', monospace;
        }
        .badge-queued { background: #1c2233; color: var(--text-medium); border: 1px solid var(--border-medium); }
        .badge-rendering { background: rgba(255, 94, 0, 0.18); color: #ff7824; border: 1px solid rgba(255, 94, 0, 0.35); }
        .badge-done { background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }

        /* Snapshot Gallery */
        .snapshot-gallery {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 10px;
            width: 100%;
        }
        .snapshot-card {
            background: #000;
            border-radius: var(--radius-md);
            overflow: hidden;
            border: 1px solid var(--border-subtle);
            aspect-ratio: 9/16;
            cursor: pointer;
            transition: all 0.2s ease-out;
        }
        .snapshot-card:hover { transform: scale(1.02); border-color: var(--accent-flame); box-shadow: 0 6px 20px rgba(0,0,0,0.8); }
        .snapshot-card img { width: 100%; height: 100%; object-fit: cover; }

        .cli-code {
            background: #07090f;
            border: 1px solid var(--border-subtle);
            padding: 10px 14px;
            border-radius: var(--radius-md);
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.78rem;
            color: #38bdf8;
            word-break: break-all;
            user-select: all;
        }

        @media (prefers-reduced-motion: reduce) {
            *, ::before, ::after {
                animation-duration: 0.01ms !important;
                animation-iteration-count: 1 !important;
                transition-duration: 0.01ms !important;
                scroll-behavior: auto !important;
            }
        }
    </style>
</head>
<body>
    <header>
        <div class="brand">
            <span class="brand-icon">🎬</span>
            <span>Universal Clipper</span>
            <span class="brand-badge">Obsidian Pro</span>
        </div>
        <div class="header-actions">
            <button class="btn btn-sm" id="safeZoneToggleBtn" aria-pressed="false" aria-label="Toggle Instagram and TikTok safe-zones overlay">👁️ Safe-Zones: OFF</button>
            <div class="gpu-badge" id="gpuStatusBadge" role="status" aria-label="GPU hardware acceleration status">
                <span class="dot-pulse" aria-hidden="true"></span>
                <span id="gpuStatusText">Detecting AMD AMF GPU...</span>
            </div>
        </div>
    </header>

    <div class="workspace">
        <!-- LEFT PANEL: Visual Crop & Scrubber -->
        <div class="panel">
            <div class="panel-header">
                <h2 class="panel-title"><span>📽️</span> Cinema Source Monitor & Precision Crop</h2>
                <span id="resBadge" class="tabular-nums" style="font-size: 0.78rem; color: var(--accent-cyan); font-family: 'JetBrains Mono', monospace; background: rgba(6, 182, 212, 0.1); border: 1px solid rgba(6, 182, 212, 0.25); padding: 3px 8px; border-radius: 4px;">1920x1080 • 60fps • AMF</span>
            </div>

            <div class="row-flex">
                <label for="videoPath" class="sr-only">Source Video File Path</label>
                <input type="text" id="videoPath" placeholder="Path to source MP4 e.g. E:\Videos\gameplay.mp4" value="" aria-label="Path to source MP4 video">
                <button class="btn btn-accent" id="loadVideoBtn" aria-label="Load video into studio">Load Video</button>
                <button class="btn" id="demoVideoBtn" title="Load sample test video" aria-label="Load sample test video">Test Clip</button>
            </div>

            <!-- Single Box / Dual Box Mode Switcher -->
            <div class="box-mode-bar" role="tablist" aria-label="Crop Mode">
                <div class="mode-toggle-group">
                    <button class="mode-btn active" id="singleBoxModeBtn" role="tab" aria-selected="true" onclick="setBoxMode('single')">🔲 Single Box (Card/Crop)</button>
                    <button class="mode-btn" id="dualBoxModeBtn" role="tab" aria-selected="false" onclick="setBoxMode('dual')">👥 Dual Box (Game + Discord/Facecam)</button>
                </div>
                <div class="dual-tabs" id="dualTabs" role="tablist" aria-label="Box Selector">
                    <button type="button" class="dual-tab tab-box1 active-tab" id="tabBox1" role="tab" aria-selected="true" onclick="selectEditBox(1)" aria-label="Edit crop box 1 (Game)">🟠 Box 1 (Game)</button>
                    <button type="button" class="dual-tab tab-box2" id="tabBox2" role="tab" aria-selected="false" onclick="selectEditBox(2)" aria-label="Edit crop box 2 (Facecam)">🟣 Box 2 (Facecam)</button>
                </div>
            </div>

            <!-- Interactive Cropper Canvas -->
            <div class="crop-container" id="cropContainer" aria-label="Video crop canvas">
                <canvas id="sourceCanvas" aria-label="Source video frame"></canvas>
                <!-- Crop Box 1 (Main Game / Card) -->
                <div class="crop-box crop-box-1" id="cropBox1" role="region" aria-label="Crop Box 1">
                    <div class="crop-handle handle-nw" data-box="1" data-dir="nw" role="separator" aria-label="Resize NW Box 1"></div>
                    <div class="crop-handle handle-ne" data-box="1" data-dir="ne" role="separator" aria-label="Resize NE Box 1"></div>
                    <div class="crop-handle handle-sw" data-box="1" data-dir="sw" role="separator" aria-label="Resize SW Box 1"></div>
                    <div class="crop-handle handle-se" data-box="1" data-dir="se" role="separator" aria-label="Resize SE Box 1"></div>
                </div>
                <!-- Crop Box 2 (Secondary Facecam / Discord) -->
                <div class="crop-box crop-box-2" id="cropBox2" role="region" aria-label="Crop Box 2">
                    <div class="crop-handle handle-nw" data-box="2" data-dir="nw" role="separator" aria-label="Resize NW Box 2"></div>
                    <div class="crop-handle handle-ne" data-box="2" data-dir="ne" role="separator" aria-label="Resize NE Box 2"></div>
                    <div class="crop-handle handle-sw" data-box="2" data-dir="sw" role="separator" aria-label="Resize SW Box 2"></div>
                    <div class="crop-handle handle-se" data-box="2" data-dir="se" role="separator" aria-label="Resize SE Box 2"></div>
                </div>
            </div>

            <!-- Precision Scrubber -->
            <div class="scrubber-wrap">
                <div class="row-flex" style="justify-content: space-between; font-size: 0.82rem; font-weight: 600;">
                    <div>
                        <span id="currentTimeLabel" class="tabular-nums" style="font-family: 'JetBrains Mono', monospace; font-size: 0.95rem; color: #fff;">0:00.0</span>
                        <span style="color: var(--text-muted); font-size: 0.8rem;"> / <span id="durationLabel" class="tabular-nums">0:00.0</span></span>
                    </div>
                    <div class="cut-duration-pill tabular-nums" id="cutDurationPill">Cut: 0:00.0 - 0:30.0 (30.0s)</div>
                </div>

                <div class="scrub-track" id="scrubTrack" role="slider" tabindex="0" aria-label="Video scrubber timeline" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
                    <div class="scrub-cut-range" id="scrubCutRange" aria-hidden="true"></div>
                    <div class="scrub-playhead" id="scrubPlayhead" aria-hidden="true"></div>
                </div>

                <!-- Precision Transport & Hotkey Controls -->
                <div class="timeline-controls-bar">
                    <div class="row-flex">
                        <button class="btn btn-sm" id="playBtn" onclick="togglePlayPreview()" aria-label="Play or pause video preview">▶ Play</button>
                        <button class="btn btn-sm" onclick="stepFrame(-0.1)" title="Step back 0.1s (Left Arrow)" aria-label="Step back 0.1 seconds (Left Arrow)">◀◀ 0.1s</button>
                        <button class="btn btn-sm" onclick="stepFrame(0.1)" title="Step forward 0.1s (Right Arrow)" aria-label="Step forward 0.1 seconds (Right Arrow)">0.1s ▶▶</button>
                    </div>
                    <div class="row-flex">
                        <button class="btn btn-sm" onclick="markIn()" title="Set Cut Start (Hotkey: I)" aria-label="Set cut start time (Hotkey: I)"><span class="hotkey-pill" aria-hidden="true">I</span> Mark In</button>
                        <button class="btn btn-sm" onclick="markOut()" title="Set Cut End (Hotkey: O)" aria-label="Set cut end time (Hotkey: O)"><span class="hotkey-pill" aria-hidden="true">O</span> Mark Out</button>
                        <button class="btn btn-sm" onclick="jumpToCut('in')" aria-label="Jump to cut start">[ Jump In</button>
                        <button class="btn btn-sm" onclick="jumpToCut('out')" aria-label="Jump to cut end">Jump Out ]</button>
                    </div>
                    <div class="row-flex" style="gap: 8px; align-items: center;">
                        <button type="button" class="btn btn-sm btn-accent" id="punchZoomBtn" onclick="addPunchZoomCue()" title="Punch in 1.25x camera zoom at current playhead (Hotkey: Z)" aria-label="Add punch zoom cue (Hotkey: Z)">
                            <span class="hotkey-pill" aria-hidden="true" style="background: rgba(0, 240, 255, 0.2); border-color: rgba(0, 240, 255, 0.4); color: #00f0ff;">Z</span> 🔍 Punch Zoom (1.25x)
                        </button>
                        <div id="punchZoomList" class="row-flex" style="flex-wrap: wrap; gap: 4px; align-items: center;"></div>
                    </div>
                </div>
            </div>

            <!-- Presets & Coordinates -->
            <div class="row-flex" style="justify-content: space-between;">
                <div class="preset-pills" role="toolbar" aria-label="Crop aspect presets">
                    <button type="button" class="pill" onclick="applyPreset('skribbl')">🎮 Skribbl (840x660)</button>
                    <button type="button" class="pill" onclick="applyPreset('square')">🔲 1:1 Square (800x800)</button>
                    <button type="button" class="pill" onclick="applyPreset('discord')">💬 Discord Voice (360x390)</button>
                    <button type="button" class="pill" onclick="applyPreset('full')">🔄 Reset Full</button>
                </div>
                <div class="tabular-nums" style="font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; color: #f57814; font-weight: 700;" id="coordDisplay">
                    --box 495,120,840,660
                </div>
            </div>

            <!-- Cut Times & Layout -->
            <div class="row-flex">
                <div class="input-group" style="flex: 1;">
                    <label for="cutStart" class="input-label">Cut Start (M:SS.cs)</label>
                    <input type="text" id="cutStart" class="tabular-nums" value="0:00.0" oninput="onCutInputChange()" aria-label="Cut start time">
                </div>
                <div class="input-group" style="flex: 1;">
                    <label for="cutEnd" class="input-label">Cut End (M:SS.cs)</label>
                    <input type="text" id="cutEnd" class="tabular-nums" value="0:30.0" oninput="onCutInputChange()" aria-label="Cut end time">
                </div>
                <div class="input-group" style="flex: 1;">
                    <label for="layoutSelect" class="input-label">Layout Style</label>
                    <select id="layoutSelect" onchange="onLayoutChange()" aria-label="Layout style selector">
                        <option value="ambient_card" selected>ambient_card (Mobile Card + Blur)</option>
                        <option value="auto_discord">auto_discord (Smart Discord Tracker)</option>
                        <option value="center">center (Direct 9:16 Crop)</option>
                        <option value="split">split (Game + Facecam/Discord)</option>
                        <option value="discord_game">discord_game (Dual Stream)</option>
                        <option value="ambient">ambient (Proportional Ambient)</option>
                    </select>
                </div>
            </div>
        </div>

        <!-- RIGHT PANEL: 9:16 Canvas Simulator (Freeform 2D Visual Editor) -->
        <div class="panel">
            <div class="panel-header">
                <h2 class="panel-title"><span>📱</span> 9:16 Mobile Canvas Simulator</h2>
                <span class="tabular-nums" style="font-size: 0.78rem; color: var(--accent-flame); font-family: 'JetBrains Mono', monospace; background: rgba(255, 94, 0, 0.1); border: 1px solid rgba(255, 94, 0, 0.25); padding: 3px 8px; border-radius: 4px;">WYSIWYG 1080x1920</span>
            </div>

            <div class="row-flex" style="align-items: flex-start; gap: 16px;">
                <!-- Freeform Phone Mockup Editor -->
                <div class="phone-mockup" id="phoneMockup" onclick="onPhoneCanvasClick(event)">
                    <div class="phone-bg" id="phoneBg"></div>

                    <!-- Top Banner (Draggable) -->
                    <div class="canvas-el phone-banner" id="phoneBanner" data-layer="banner">
                        It GETS WORSE AND WORSE
                        <div class="el-handle handle-nw" data-layer="banner" data-dir="nw"></div>
                        <div class="el-handle handle-ne" data-layer="banner" data-dir="ne"></div>
                        <div class="el-handle handle-sw" data-layer="banner" data-dir="sw"></div>
                        <div class="el-handle handle-se" data-layer="banner" data-dir="se"></div>
                    </div>

                    <!-- Meme Sticker (Freeform 2D Drag & Scale Wrapper) -->
                    <div class="canvas-el phone-sticker-wrapper" id="phoneStickerWrapper" data-layer="sticker">
                        <img class="phone-sticker-img" id="phoneSticker" src="" alt="sticker">
                        <div class="el-handle handle-nw" data-layer="sticker" data-dir="nw"></div>
                        <div class="el-handle handle-ne" data-layer="sticker" data-dir="ne"></div>
                        <div class="el-handle handle-sw" data-layer="sticker" data-dir="sw"></div>
                        <div class="el-handle handle-se" data-layer="sticker" data-dir="se"></div>
                    </div>

                    <!-- Main Video Content Card (Freeform Drag & Scale) -->
                    <div class="canvas-el phone-card" id="phoneCard" data-layer="card">
                        <div class="el-handle handle-nw" data-layer="card" data-dir="nw"></div>
                        <div class="el-handle handle-ne" data-layer="card" data-dir="ne"></div>
                        <div class="el-handle handle-sw" data-layer="card" data-dir="sw"></div>
                        <div class="el-handle handle-se" data-layer="card" data-dir="se"></div>
                    </div>

                    <!-- Secondary Discord / Facecam Card (Dual Mode) -->
                    <div class="canvas-el phone-card-sec" id="phoneCardSec" data-layer="card-sec">
                        <div class="el-handle handle-nw" data-layer="card-sec" data-dir="nw"></div>
                        <div class="el-handle handle-ne" data-layer="card-sec" data-dir="ne"></div>
                        <div class="el-handle handle-sw" data-layer="card-sec" data-dir="sw"></div>
                        <div class="el-handle handle-se" data-layer="card-sec" data-dir="se"></div>
                    </div>

                    <!-- Subtitles (Draggable & Tag-Free) -->
                    <div class="canvas-el phone-subs" id="phoneSubs" data-layer="subs">
                        <span style="color: #2effff;">SACHHA</span> <span style="color: #ffffff;">SANATANI</span>
                        <div class="el-handle handle-nw" data-layer="subs" data-dir="nw"></div>
                        <div class="el-handle handle-ne" data-layer="subs" data-dir="ne"></div>
                        <div class="el-handle handle-sw" data-layer="subs" data-dir="sw"></div>
                        <div class="el-handle handle-se" data-layer="subs" data-dir="se"></div>
                    </div>

                    <!-- Instagram / TikTok Safe-Zone Overlay HUD -->
                    <div class="safe-zone-overlay" id="safeZoneOverlay">
                        <div class="safe-zone-top">⚠️ Top UI Safe Zone</div>
                        <div class="safe-zone-right">
                            <span>❤️</span><span>💬</span><span>↗️</span><span>🎵</span>
                        </div>
                        <div class="safe-zone-bottom">⚠️ Caption & Audio Safe Margin (Keep Subtitles Above Here)</div>
                    </div>
                </div>

                <!-- Customizer Controls -->
                <div style="flex: 1; display: flex; flex-direction: column; gap: 12px;">
                    <div class="input-group">
                        <label for="bannerText" class="input-label">Top Banner Header Text</label>
                        <input type="text" id="bannerText" value="It GETS WORSE AND WORSE" oninput="updatePhoneSimulator()" aria-label="Top banner header text">
                    </div>

                    <div class="input-group">
                        <label for="subTextInput" class="input-label">Subtitle Text (Live Preview)</label>
                        <input type="text" id="subTextInput" value="SACHHA SANATANI" oninput="updateSubtitleDisplay()" aria-label="Subtitle text live preview">
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <label for="bannerColorHex" class="input-label">Banner Color</label>
                            <div class="row-flex">
                                <label for="bannerColorPicker" class="sr-only">Choose banner color</label>
                                <input type="color" id="bannerColorPicker" value="#f57814" style="width: 44px; height: 36px; padding: 2px;" onchange="updatePhoneSimulator()" aria-label="Choose banner color visually">
                                <input type="text" id="bannerColorHex" class="tabular-nums" value="#F57814" oninput="updatePhoneSimulator()" aria-label="Banner hex color code">
                            </div>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <label for="subAnimSelect" class="input-label">Subtitle Animation</label>
                            <select id="subAnimSelect" onchange="updateCliCommand()" aria-label="Subtitle animation style">
                                <option value="pop" selected>Pop (Scale Pop)</option>
                                <option value="hormozi">Hormozi (Neon Pop + Emojis)</option>
                                <option value="bounce">Bounce (Rubber-band)</option>
                                <option value="mrbeast">MrBeast (Elastic Pop)</option>
                                <option value="shake">Shake (Punchline Wobble)</option>
                                <option value="none">None (Static)</option>
                            </select>
                        </div>
                    </div>

                    <!-- Kinetic & Progress Bar Toggles -->
                    <div class="row-flex" style="flex-wrap: wrap; gap: 14px; margin-top: 2px;">
                        <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 0.82rem; font-weight: 600; color: var(--text-main);">
                            <input type="checkbox" id="injectEmojisCheck" checked onchange="updateCliCommand()">
                            <span>Contextual Emojis (🔥 💸 💀 🤣 🤡 🧢 🐐 💣)</span>
                        </label>
                        <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 0.82rem; font-weight: 600; color: var(--text-main);">
                            <input type="checkbox" id="progressBarCheck" checked onchange="updateCliCommand()">
                            <span>Animated Reel Progress Bar (60fps)</span>
                        </label>
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <label for="stickerSelect" class="input-label">Sticker Image</label>
                            <div class="row-flex" style="gap: 8px;">
                                <select id="stickerSelect" onchange="updateStickerPreview()" aria-label="Select sticker overlay" style="flex: 1;">
                                    <option value="" selected>None</option>
                                    <option value="modi">Modi (modi_sticker.png)</option>
                                </select>
                                <input type="file" id="stickerFileInput" accept="image/*" style="display: none;" onchange="onStickerFileSelected(this)">
                                <button type="button" class="btn btn-sm" onclick="document.getElementById('stickerFileInput').click()" style="padding: 6px 10px; font-size: 0.78rem;" title="Upload custom sticker from PC (or drag & drop directly onto phone simulator)">📁 Upload</button>
                            </div>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <label for="stickerTime" class="input-label">Sticker Time Window</label>
                            <input type="text" id="stickerTime" class="tabular-nums" placeholder="e.g. 23.0-27.5" aria-label="Sticker active timestamp window">
                        </div>
                    </div>

                    <div class="row-flex">
                        <div class="input-group" style="flex: 1;">
                            <label for="sfxSelect" class="input-label">Sound Effect (SFX)</label>
                            <select id="sfxSelect" aria-label="Select sound effect">
                                <option value="" selected>None</option>
                                <option value="vine_boom">Vine Boom</option>
                                <option value="chicken">Screaming Chicken Meme</option>
                                <option value="metal_pipe">Metal Pipe</option>
                                <option value="bleep">Censor Bleep</option>
                            </select>
                        </div>
                        <div class="input-group" style="flex: 1;">
                            <label for="sfxTime" class="input-label">SFX Timestamp</label>
                            <input type="number" id="sfxTime" class="tabular-nums" step="0.1" placeholder="e.g. 29.5" aria-label="Sound effect trigger timestamp">
                        </div>
                    </div>

                    <!-- Canvas Reset Controls -->
                    <div class="row-flex" style="margin-top: 4px;">
                        <button class="btn btn-sm" onclick="centerCanvasElement('card')" aria-label="Center video card on canvas">Center Card</button>
                        <button class="btn btn-sm" onclick="centerCanvasElement('sticker')" aria-label="Center sticker on canvas">Center Sticker</button>
                        <button class="btn btn-sm" onclick="centerCanvasElement('subs')" aria-label="Reset subtitles margin on canvas">Reset Subs Margin</button>
                    </div>
                </div>
            </div>

            <!-- Action Buttons -->
            <div class="row-flex" style="margin-top: 4px;">
                <button class="btn btn-accent" id="previewBtn" style="flex: 1;" aria-label="Trigger instant 0.8s snapshot preview">
                    <span aria-hidden="true">⚡</span> Instant Snapshot Preview (0.8s)
                </button>
                <button class="btn btn-primary" id="renderBtn" style="flex: 1;" aria-label="Render full vertical reel with AMD AMF GPU hardware acceleration">
                    <span aria-hidden="true">🚀</span> Render Reel (AMD AMF GPU)
                </button>
                <button class="btn" id="addToQueueBtn" onclick="addToBatchQueue()" style="flex: 0.9;" aria-label="Add current clip and crop to batch queue">
                    <span aria-hidden="true">➕</span> Add to Queue
                </button>
            </div>

            <!-- Render In-Progress & Result Card (Instant HTML5 Video Player) -->
            <div class="render-card" id="renderCard" style="display: none;" role="region" aria-label="Render output status and playback">
                <!-- Active Loading State -->
                <div id="renderLoadingState" style="display: none; flex-direction: column; gap: 10px;" role="status" aria-live="polite">
                    <div class="row-flex" style="justify-content: space-between; font-weight: 700; font-size: 0.9rem;">
                        <span>🚀 Rendering on AMD Radeon RX 9060 XT (Hardware AMF)...</span>
                        <span id="renderTimerText" class="tabular-nums" style="font-family: 'JetBrains Mono', monospace; color: var(--primary);">0.0s</span>
                    </div>
                    <div class="render-progress-track">
                        <div class="render-progress-bar" id="renderProgressBar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="10" aria-label="Render progress"></div>
                    </div>
                </div>

                <!-- Completed Reel Player & Actions -->
                <div id="renderSuccessState" style="display: none; flex-direction: column; gap: 14px;" role="status">
                    <div class="row-flex" style="justify-content: space-between; align-items: center;">
                        <div style="font-weight: 800; font-size: 1.05rem; color: #34d399; display: flex; align-items: center; gap: 8px;">
                            <span aria-hidden="true">🎉</span>
                            <span>Reel Rendered Successfully!</span>
                            <span class="tabular-nums" style="font-size: 0.75rem; font-weight: 600; color: var(--text-muted); font-family: 'JetBrains Mono', monospace;" id="renderStatsPill">2.1s • 0.34 MB</span>
                        </div>
                        <div class="gpu-badge" style="padding: 4px 10px; font-size: 0.75rem;">
                            <span class="dot-pulse" aria-hidden="true"></span>
                            <span>AMF HW Encoded</span>
                        </div>
                    </div>

                    <div style="display: flex; gap: 16px; align-items: center;">
                        <div style="width: 130px; height: 231px; background: #000; border-radius: 12px; overflow: hidden; border: 2px solid var(--primary); box-shadow: 0 8px 24px rgba(0,0,0,0.8); flex-shrink: 0;">
                            <video id="renderedPlayer" controls autoplay loop playsinline aria-label="Rendered reel video preview" style="width: 100%; height: 100%; object-fit: cover;"></video>
                        </div>
                        <div style="flex: 1; display: flex; flex-direction: column; gap: 10px;">
                            <div style="font-size: 0.85rem; color: var(--text-muted);">
                                File: <strong class="tabular-nums" style="color: #fff; font-family: 'JetBrains Mono', monospace;" id="renderedFileName">reel.mp4</strong>
                            </div>
                            <div style="font-size: 0.82rem; color: var(--text-muted);">
                                Saved in Project: <span class="tabular-nums" style="color: #38bdf8; font-family: 'JetBrains Mono', monospace;" id="renderedFileLoc">reels/reel.mp4</span>
                            </div>
                            <div class="row-flex" style="flex-wrap: wrap; gap: 8px; margin-top: 4px;">
                                <a id="downloadReelBtn" href="" download class="btn btn-primary" style="flex: 1;" aria-label="Download rendered MP4 video file">
                                    <span aria-hidden="true">📥</span> Download Reel (.mp4)
                                </a>
                                <button class="btn btn-accent" id="openPlayerBtn" aria-label="Open rendered video in default Windows media player">
                                    <span aria-hidden="true">▶</span> Play in Windows
                                </button>
                                <button class="btn" id="revealReelBtn" aria-label="Reveal rendered video in Windows File Explorer">
                                    <span aria-hidden="true">📂</span> Reveal in reels/
                                </button>
                            </div>
                        </div>
                    </div>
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

    <!-- BOTTOM BATCH QUEUE SECTION -->
    <div class="batch-section" id="batchSection">
        <div class="panel-header" style="border: none; padding: 0;">
            <div class="row-flex">
                <span class="panel-title"><span>📋</span> Multi-Clip Batch Queue</span>
                <span id="queueCountBadge" class="badge-status badge-queued">0 Clips Queued</span>
            </div>
            <div class="row-flex">
                <button class="btn btn-sm" onclick="exportBatchJson()">💾 Export reels.json</button>
                <button class="btn btn-sm btn-primary" id="startBatchBtn" onclick="startBatchRender()">🚀 Batch Render All (AMD GPU)</button>
            </div>
        </div>

        <table class="batch-table" id="batchTable">
            <thead>
                <tr>
                    <th>#</th>
                    <th>Clip Title</th>
                    <th>Cut Range</th>
                    <th>Layout</th>
                    <th>Box / Crop</th>
                    <th>Sticker / Header</th>
                    <th>Status</th>
                    <th>Action</th>
                </tr>
            </thead>
            <tbody id="batchTableBody">
                <tr>
                    <td colspan="8" style="text-align: center; color: var(--text-muted); padding: 20px;">
                        No clips queued yet. Set your cut range and click <strong>"➕ Add to Queue"</strong> to stack multiple reels.
                    </td>
                </tr>
            </tbody>
        </table>
    </div>

    <script>
        // State variables
        let videoMeta = { width: 1920, height: 1080, duration: 30.0 };
        let currentTimestamp = 0.0;
        let cutStart = 0.0;
        let cutEnd = 30.0;
        let isPlaying = false;
        let playInterval = null;

        // Box Cropping States on Source
        let boxMode = 'single'; // 'single' or 'dual'
        let activeEditBox = 1;  // 1 or 2
        let cropState1 = { x: 495, y: 120, w: 840, h: 660 }; // Box 1: Game / Card
        let cropState2 = { x: 15, y: 30, w: 360, h: 390 };   // Box 2: Discord / Facecam

        let isDraggingCrop = false;
        let isResizingCrop = false;
        let activeCropHandle = null;
        let dragBoxNum = 1;
        let cropDragStart = { x: 0, y: 0 };
        let initialCrop = { x: 0, y: 0, w: 0, h: 0 };

        // 2D Canvas Freeform Elements on 9:16 Phone Mockup
        // Coordinates normalized to 1080x1920 video canvas
        let canvasTransforms = {
            card: { x: 60, y: 540, w: 960, h: 750 },
            sticker: { x: 380, y: 180, w: 320, h: 320 },
            banner: { x: 100, y: 55, w: 880, h: 140 },
            subs: { x: 60, y: 1580, w: 960, h: 160 }
        };

        let selectedCanvasLayer = null;
        let isDraggingCanvasEl = false;
        let isResizingCanvasEl = false;
        let activeElHandle = null;
        let elDragStart = { x: 0, y: 0 };
        let elInitialPos = { x: 0, y: 0, w: 0, h: 0 };

        // Batch Queue List
        let batchQueue = [];

        const canvas = document.getElementById("sourceCanvas");
        const ctx = canvas.getContext("2d");
        const cropBox1 = document.getElementById("cropBox1");
        const cropBox2 = document.getElementById("cropBox2");
        const cropContainer = document.getElementById("cropContainer");
        const phoneMockup = document.getElementById("phoneMockup");

        // Initialization
        window.addEventListener("DOMContentLoaded", async () => {
            fetchHardwareStatus();
            fetchStickers();
            initScrubber();
            initSourceCropInteractions();
            initFreeformCanvasInteractions();
            initStickerDragAndDrop();
            initHotkeys();
            updateSubtitleDisplay();
            updatePhoneSimulator();
            updateCliCommand();

            document.getElementById("loadVideoBtn").addEventListener("click", () => loadVideo());
            document.getElementById("demoVideoBtn").addEventListener("click", () => {
                document.getElementById("videoPath").value = "C:/Users/Chirag/.gemini/antigravity/brain/5b363e73-f1ad-4b52-ae54-78fe7f342ccc/scratch/test_setsar.mp4";
                loadVideo();
            });
            document.getElementById("previewBtn").addEventListener("click", () => triggerPreview());
            document.getElementById("renderBtn").addEventListener("click", () => triggerRender());
            document.getElementById("safeZoneToggleBtn").addEventListener("click", toggleSafeZones);
        });

        async function fetchHardwareStatus() {
            try {
                const res = await fetch("/api/hardware");
                const data = await res.json();
                const text = document.getElementById("gpuStatusText");
                if (data.amf_available) {
                    text.innerText = "AMD Radeon RX 9060 XT (AMF Active)";
                } else {
                    text.innerText = "CPU Mode (libx264)";
                    document.getElementById("gpuStatusBadge").style.color = "#f59e0b";
                }
            } catch (e) {}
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

                cutStart = 0.0;
                cutEnd = Math.min(30.0, videoMeta.duration);
                document.getElementById("cutStart").value = formatTime(cutStart);
                document.getElementById("cutEnd").value = formatTime(cutEnd);
                updateCutRangeDOM();

                // If vertical video (1080x1920), start with a clean centered crop box so it can move anywhere
                if (videoMeta.width <= 1080) {
                    cropState1 = { x: 40, y: Math.round(videoMeta.height * 0.25), w: Math.min(1000, videoMeta.width - 80), h: 720 };
                } else {
                    cropState1 = { x: 495, y: 120, w: 840, h: 660 };
                }

                seekTimestamp(0.0);
            } catch (e) {
                alert("Failed to probe video: " + e.message);
            }
        }

        // Subtitle text live update (Strip raw ASS tags like {\c&H...&} so preview is clean)
        function updateSubtitleDisplay() {
            let text = document.getElementById("subTextInput").value || "SACHHA SANATANI";
            text = text.replace(/\{[^}]*\}/g, "").trim() || "SACHHA SANATANI";
            const words = text.split(/\s+/);
            let html = "";
            if (words.length > 0) {
                html += `<span style="color: #2effff;">${words[0]}</span> `;
                if (words.length > 1) {
                    html += `<span style="color: #ffffff;">${words.slice(1).join(" ")}</span>`;
                }
            }
            document.getElementById("phoneSubs").innerHTML = html;
        }

        // Precision Scrubber & Transport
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

            track.addEventListener("keydown", (e) => {
                if (e.key === "ArrowLeft") {
                    e.preventDefault();
                    stepFrame(e.shiftKey ? -1.0 : -0.1);
                } else if (e.key === "ArrowRight") {
                    e.preventDefault();
                    stepFrame(e.shiftKey ? 1.0 : 0.1);
                } else if (e.key === "Home") {
                    e.preventDefault();
                    seekTimestamp(0);
                } else if (e.key === "End") {
                    e.preventDefault();
                    seekTimestamp(videoMeta.duration);
                }
            });
        }

        async function seekTimestamp(t) {
            currentTimestamp = Math.max(0.0, Math.min(videoMeta.duration, t));
            document.getElementById("currentTimeLabel").innerText = formatTime(currentTimestamp);
            const pct = (currentTimestamp / (videoMeta.duration || 1)) * 100;
            document.getElementById("scrubPlayhead").style.left = pct + "%";
            const track = document.getElementById("scrubTrack");
            if (track) track.setAttribute("aria-valuenow", Math.round(pct));

            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return;

            const img = new Image();
            img.onload = () => {
                canvas.width = img.naturalWidth;
                canvas.height = img.naturalHeight;
                ctx.drawImage(img, 0, 0);
                cropBox1.style.display = "block";
                if (boxMode === 'dual') cropBox2.style.display = "block";
                updateCropBoxDOM();
                updatePhoneSimulator(img);
            };
            img.src = `/api/frame?video=${encodeURIComponent(vpath)}&t=${currentTimestamp}&_=${Date.now()}`;
        }

        function markIn() {
            cutStart = currentTimestamp;
            if (cutEnd <= cutStart) cutEnd = Math.min(videoMeta.duration, cutStart + 15.0);
            document.getElementById("cutStart").value = formatTime(cutStart);
            document.getElementById("cutEnd").value = formatTime(cutEnd);
            updateCutRangeDOM();
            updateCliCommand();
        }

        function markOut() {
            cutEnd = currentTimestamp;
            if (cutStart >= cutEnd) cutStart = Math.max(0.0, cutEnd - 15.0);
            document.getElementById("cutStart").value = formatTime(cutStart);
            document.getElementById("cutEnd").value = formatTime(cutEnd);
            updateCutRangeDOM();
            updateCliCommand();
        }

        function stepFrame(delta) {
            seekTimestamp(currentTimestamp + delta);
        }

        function jumpToCut(point) {
            seekTimestamp(point === 'in' ? cutStart : cutEnd);
        }

        function togglePlayPreview() {
            const btn = document.getElementById("playBtn");
            if (isPlaying) {
                isPlaying = false;
                clearInterval(playInterval);
                btn.innerText = "▶ Play";
            } else {
                isPlaying = true;
                btn.innerText = "⏸ Pause";
                playInterval = setInterval(() => {
                    let next = currentTimestamp + 0.25;
                    if (next > cutEnd) next = cutStart;
                    seekTimestamp(next);
                }, 250);
            }
        }

        function updateCutRangeDOM() {
            const dur = videoMeta.duration || 1;
            const startPct = (cutStart / dur) * 100;
            const widthPct = ((cutEnd - cutStart) / dur) * 100;
            const bar = document.getElementById("scrubCutRange");
            bar.style.left = startPct + "%";
            bar.style.width = widthPct + "%";

            const diff = Math.max(0, cutEnd - cutStart).toFixed(1);
            document.getElementById("cutDurationPill").innerText =
                `Cut: ${formatTime(cutStart)} - ${formatTime(cutEnd)} (${diff}s)`;
        }

        function onCutInputChange() {
            cutStart = parseTimeToSec(document.getElementById("cutStart").value);
            cutEnd = parseTimeToSec(document.getElementById("cutEnd").value);
            updateCutRangeDOM();
            updateCliCommand();
        }

        // Keyboard Shortcuts (Z for Punch Zoom, I/O for Mark In/Out, Space, Arrow keys)
        function initHotkeys() {
            window.addEventListener("keydown", (e) => {
                if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT") return;

                if (e.key === "z" || e.key === "Z") {
                    e.preventDefault();
                    addPunchZoomCue();
                } else if (e.key === "i" || e.key === "I") {
                    markIn();
                } else if (e.key === "o" || e.key === "O") {
                    markOut();
                } else if (e.code === "Space") {
                    e.preventDefault();
                    togglePlayPreview();
                } else if (e.key === "ArrowLeft") {
                    e.preventDefault();
                    if (selectedCanvasLayer && canvasTransforms[selectedCanvasLayer]) {
                        const step = e.shiftKey ? 16 : 4;
                        canvasTransforms[selectedCanvasLayer].x = Math.max(0, canvasTransforms[selectedCanvasLayer].x - step);
                        applyCanvasTransformsDOM();
                        updateCliCommand();
                    } else {
                        stepFrame(e.shiftKey ? -1.0 : -0.1);
                    }
                } else if (e.key === "ArrowRight") {
                    e.preventDefault();
                    if (selectedCanvasLayer && canvasTransforms[selectedCanvasLayer]) {
                        const step = e.shiftKey ? 16 : 4;
                        canvasTransforms[selectedCanvasLayer].x = Math.min(1080 - canvasTransforms[selectedCanvasLayer].w, canvasTransforms[selectedCanvasLayer].x + step);
                        applyCanvasTransformsDOM();
                        updateCliCommand();
                    } else {
                        stepFrame(e.shiftKey ? 1.0 : 0.1);
                    }
                } else if (e.key === "ArrowUp") {
                    if (selectedCanvasLayer && canvasTransforms[selectedCanvasLayer]) {
                        e.preventDefault();
                        const step = e.shiftKey ? 16 : 4;
                        canvasTransforms[selectedCanvasLayer].y = Math.max(0, canvasTransforms[selectedCanvasLayer].y - step);
                        applyCanvasTransformsDOM();
                        updateCliCommand();
                    }
                } else if (e.key === "ArrowDown") {
                    if (selectedCanvasLayer && canvasTransforms[selectedCanvasLayer]) {
                        e.preventDefault();
                        const step = e.shiftKey ? 16 : 4;
                        canvasTransforms[selectedCanvasLayer].y = Math.min(1920 - canvasTransforms[selectedCanvasLayer].h, canvasTransforms[selectedCanvasLayer].y + step);
                        applyCanvasTransformsDOM();
                        updateCliCommand();
                    }
                } else if (e.key === "[") {
                    jumpToCut('in');
                } else if (e.key === "]") {
                    jumpToCut('out');
                }
            });
        }

        // Dual-Box Mode Switching
        function setBoxMode(mode) {
            boxMode = mode;
            const singleBtn = document.getElementById("singleBoxModeBtn");
            const dualBtn = document.getElementById("dualBoxModeBtn");
            singleBtn.classList.toggle("active", mode === "single");
            dualBtn.classList.toggle("active", mode === "dual");
            singleBtn.setAttribute("aria-selected", mode === "single" ? "true" : "false");
            dualBtn.setAttribute("aria-selected", mode === "dual" ? "true" : "false");
            document.getElementById("dualTabs").style.display = mode === "dual" ? "flex" : "none";
            cropBox2.style.display = mode === "dual" ? "block" : "none";
            document.getElementById("phoneCardSec").style.display = mode === "dual" ? "block" : "none";

            if (mode === "dual") {
                document.getElementById("layoutSelect").value = "split";
            }
            updateCropBoxDOM();
            updatePhoneSimulator();
            updateCliCommand();
        }

        function selectEditBox(num) {
            activeEditBox = num;
            const t1 = document.getElementById("tabBox1");
            const t2 = document.getElementById("tabBox2");
            t1.classList.toggle("active-tab", num === 1);
            t2.classList.toggle("active-tab", num === 2);
            t1.setAttribute("aria-selected", num === 1 ? "true" : "false");
            t2.setAttribute("aria-selected", num === 2 ? "true" : "false");
            cropBox1.classList.toggle("active-edit", num === 1);
            cropBox2.classList.toggle("active-edit", num === 2);
        }

        // Source Canvas Cropper with Strict Boundary Clamping (Zero Negatives)
        function initSourceCropInteractions() {
            const handleMouseDown = (e, boxNum) => {
                dragBoxNum = boxNum;
                selectEditBox(boxNum);
                const curState = boxNum === 1 ? cropState1 : cropState2;

                if (e.target.classList.contains("crop-handle")) {
                    isResizingCrop = true;
                    activeCropHandle = e.target.getAttribute("data-dir");
                } else {
                    isDraggingCrop = true;
                }
                cropDragStart = { x: e.clientX, y: e.clientY };
                initialCrop = { ...curState };
                e.preventDefault();

                const onMove = (ev) => {
                    const scaleX = canvas.width / canvas.clientWidth;
                    const scaleY = canvas.height / canvas.clientHeight;
                    const dx = (ev.clientX - cropDragStart.x) * scaleX;
                    const dy = (ev.clientY - cropDragStart.y) * scaleY;
                    const target = dragBoxNum === 1 ? cropState1 : cropState2;

                    if (isDraggingCrop) {
                        const maxW = Math.min(canvas.width, target.w);
                        const maxH = Math.min(canvas.height, target.h);
                        target.x = Math.max(0, Math.min(canvas.width - maxW, initialCrop.x + dx));
                        target.y = Math.max(0, Math.min(canvas.height - maxH, initialCrop.y + dy));
                    } else if (isResizingCrop) {
                        if (activeCropHandle === "se") {
                            target.w = Math.max(60, Math.min(canvas.width - initialCrop.x, initialCrop.w + dx));
                            target.h = Math.max(60, Math.min(canvas.height - initialCrop.y, initialCrop.h + dy));
                        } else if (activeCropHandle === "nw") {
                            const nw = Math.max(60, Math.min(initialCrop.x + initialCrop.w, initialCrop.w - dx));
                            const nh = Math.max(60, Math.min(initialCrop.y + initialCrop.h, initialCrop.h - dy));
                            target.x = Math.max(0, initialCrop.x + (initialCrop.w - nw));
                            target.y = Math.max(0, initialCrop.y + (initialCrop.h - nh));
                            target.w = nw;
                            target.h = nh;
                        } else if (activeCropHandle === "ne") {
                            target.w = Math.max(60, Math.min(canvas.width - initialCrop.x, initialCrop.w + dx));
                            const nh = Math.max(60, initialCrop.h - dy);
                            target.y = Math.max(0, initialCrop.y + (initialCrop.h - nh));
                            target.h = nh;
                        } else if (activeCropHandle === "sw") {
                            const nw = Math.max(60, initialCrop.w - dx);
                            target.x = Math.max(0, initialCrop.x + (initialCrop.w - nw));
                            target.w = nw;
                            target.h = Math.max(60, Math.min(canvas.height - initialCrop.y, initialCrop.h + dy));
                        }
                    }
                    updateCropBoxDOM();
                    updateCliCommand();
                };

                const onUp = () => {
                    isDraggingCrop = false;
                    isResizingCrop = false;
                    window.removeEventListener("mousemove", onMove);
                    window.removeEventListener("mouseup", onUp);
                    updatePhoneSimulator();
                };

                window.addEventListener("mousemove", onMove);
                window.addEventListener("mouseup", onUp);
            };

            cropBox1.addEventListener("mousedown", (e) => handleMouseDown(e, 1));
            cropBox2.addEventListener("mousedown", (e) => handleMouseDown(e, 2));
        }

        function updateCropBoxDOM() {
            if (!canvas.clientWidth || !canvas.clientHeight) return;
            const scaleX = canvas.clientWidth / canvas.width;
            const scaleY = canvas.clientHeight / canvas.height;
            const cRect = canvas.getBoundingClientRect();
            const pRect = cropContainer.getBoundingClientRect();
            const offX = cRect.left - pRect.left;
            const offY = cRect.top - pRect.top;

            // Box 1
            cropBox1.style.left = Math.round(offX + cropState1.x * scaleX) + "px";
            cropBox1.style.top = Math.round(offY + cropState1.y * scaleY) + "px";
            cropBox1.style.width = Math.round(cropState1.w * scaleX) + "px";
            cropBox1.style.height = Math.round(cropState1.h * scaleY) + "px";

            // Box 2
            if (boxMode === "dual") {
                cropBox2.style.left = Math.round(offX + cropState2.x * scaleX) + "px";
                cropBox2.style.top = Math.round(offY + cropState2.y * scaleY) + "px";
                cropBox2.style.width = Math.round(cropState2.w * scaleX) + "px";
                cropBox2.style.height = Math.round(cropState2.h * scaleY) + "px";
                document.getElementById("coordDisplay").innerText =
                    `--main-crop ${Math.round(cropState1.w)}:${Math.round(cropState1.h)}:${Math.round(cropState1.x)}:${Math.round(cropState1.y)} --sec-crop ${Math.round(cropState2.w)}:${Math.round(cropState2.h)}:${Math.round(cropState2.x)}:${Math.round(cropState2.y)}`;
            } else {
                document.getElementById("coordDisplay").innerText =
                    `--box ${Math.round(cropState1.x)},${Math.round(cropState1.y)},${Math.round(cropState1.w)},${Math.round(cropState1.h)}`;
            }
        }

        // =========================================================================
        // FREEFORM 2D CANVAS TRANSFORMS ON 9:16 PHONE (ANYHOW I WANT LIKE AN EDITING APP)
        // =========================================================================
        function initFreeformCanvasInteractions() {
            const elements = document.querySelectorAll(".canvas-el");

            elements.forEach(el => {
                el.addEventListener("mousedown", (e) => {
                    e.stopPropagation();
                    const layer = el.getAttribute("data-layer");
                    selectCanvasLayer(layer);

                    if (e.target.classList.contains("el-handle")) {
                        isResizingCanvasEl = true;
                        activeElHandle = e.target.getAttribute("data-dir");
                    } else {
                        isDraggingCanvasEl = true;
                    }

                    elDragStart = { x: e.clientX, y: e.clientY };
                    const curT = canvasTransforms[layer] || { x: el.offsetLeft * 4.0, y: el.offsetTop * 4.0, w: el.offsetWidth * 4.0, h: el.offsetHeight * 4.0 };
                    elInitialPos = { ...curT };

                    const onMove = (ev) => {
                        const S = 1080 / phoneMockup.clientWidth; // ~4.0 scale factor
                        const dx = (ev.clientX - elDragStart.x) * S;
                        const dy = (ev.clientY - elDragStart.y) * S;
                        const t = canvasTransforms[layer];

                        if (isDraggingCanvasEl) {
                            t.x = Math.max(0, Math.min(1080 - t.w, elInitialPos.x + dx));
                            t.y = Math.max(0, Math.min(1920 - t.h, elInitialPos.y + dy));
                        } else if (isResizingCanvasEl) {
                            if (activeElHandle === "se") {
                                t.w = Math.max(100, Math.min(1080 - elInitialPos.x, elInitialPos.w + dx));
                                t.h = Math.max(60, Math.min(1920 - elInitialPos.y, elInitialPos.h + dy));
                            } else if (activeElHandle === "nw") {
                                const nw = Math.max(100, elInitialPos.w - dx);
                                const nh = Math.max(60, elInitialPos.h - dy);
                                t.x = Math.max(0, elInitialPos.x + (elInitialPos.w - nw));
                                t.y = Math.max(0, elInitialPos.y + (elInitialPos.h - nh));
                                t.w = nw;
                                t.h = nh;
                            } else if (activeElHandle === "ne") {
                                t.w = Math.max(100, Math.min(1080 - elInitialPos.x, elInitialPos.w + dx));
                                const nh = Math.max(60, elInitialPos.h - dy);
                                t.y = Math.max(0, elInitialPos.y + (elInitialPos.h - nh));
                                t.h = nh;
                            } else if (activeElHandle === "sw") {
                                const nw = Math.max(100, elInitialPos.w - dx);
                                targetX = elInitialPos.x + (elInitialPos.w - nw);
                                t.x = Math.max(0, targetX);
                                t.w = nw;
                                t.h = Math.max(60, Math.min(1920 - elInitialPos.y, elInitialPos.h + dy));
                            }
                        }
                        applyCanvasTransformsDOM();
                        updateCliCommand();
                    };

                    const onUp = () => {
                        isDraggingCanvasEl = false;
                        isResizingCanvasEl = false;
                        window.removeEventListener("mousemove", onMove);
                        window.removeEventListener("mouseup", onUp);
                    };

                    window.addEventListener("mousemove", onMove);
                    window.addEventListener("mouseup", onUp);
                });
            });
        }

        function onPhoneCanvasClick(e) {
            if (e.target === phoneMockup || e.target.id === "phoneBg") {
                selectCanvasLayer(null);
            }
        }

        function selectCanvasLayer(layer) {
            selectedCanvasLayer = layer;
            document.querySelectorAll(".canvas-el").forEach(el => {
                el.classList.toggle("selected-el", el.getAttribute("data-layer") === layer);
            });
        }

        function applyCanvasTransformsDOM() {
            const S = phoneMockup.clientWidth / 1080; // ~0.25 preview scale factor

            // Card
            const cEl = document.getElementById("phoneCard");
            const cT = canvasTransforms.card;
            cEl.style.left = Math.round(cT.x * S) + "px";
            cEl.style.top = Math.round(cT.y * S) + "px";
            cEl.style.width = Math.round(cT.w * S) + "px";
            cEl.style.height = Math.round(cT.h * S) + "px";

            // Sticker (2D Freeform Move & Resize Wrapper)
            const sWrapper = document.getElementById("phoneStickerWrapper");
            if (sWrapper) {
                const sT = canvasTransforms.sticker;
                sWrapper.style.left = Math.round(sT.x * S) + "px";
                sWrapper.style.top = Math.round(sT.y * S) + "px";
                sWrapper.style.width = Math.round(sT.w * S) + "px";
                sWrapper.style.height = Math.round(sT.h * S) + "px";
            }

            // Banner
            const bEl = document.getElementById("phoneBanner");
            const bT = canvasTransforms.banner;
            bEl.style.left = Math.round(bT.x * S) + "px";
            bEl.style.top = Math.round(bT.y * S) + "px";
            bEl.style.width = Math.round(bT.w * S) + "px";

            // Subtitles
            const subEl = document.getElementById("phoneSubs");
            const subT = canvasTransforms.subs;
            subEl.style.left = Math.round(subT.x * S) + "px";
            subEl.style.top = Math.round(subT.y * S) + "px";
            subEl.style.width = Math.round(subT.w * S) + "px";
        }

        // Punch Zoom State & Helpers
        let punchCues = [];

        function addPunchZoomCue() {
            const currT = Math.max(cutStart, Math.min(cutEnd, currentTimestamp));
            const startT = Math.round(currT * 10) / 10;
            const endT = Math.round(Math.min(cutEnd, startT + 1.5) * 10) / 10;
            if (endT <= startT) return;
            punchCues.push({
                id: Date.now(),
                start: startT,
                end: endT,
                factor: 1.25
            });
            renderPunchCues();
            updateCliCommand();
        }

        function removePunchCue(id) {
            punchCues = punchCues.filter(c => c.id !== id);
            renderPunchCues();
            updateCliCommand();
        }

        function renderPunchCues() {
            const list = document.getElementById("punchZoomList");
            if (!list) return;
            list.innerHTML = "";
            punchCues.forEach(c => {
                const chip = document.createElement("span");
                chip.style.cssText = "display: inline-flex; align-items: center; gap: 4px; background: rgba(0, 240, 255, 0.15); border: 1px solid rgba(0, 240, 255, 0.4); color: #00f0ff; border-radius: 4px; padding: 2px 6px; font-size: 0.72rem; font-family: 'JetBrains Mono', monospace;";
                chip.innerHTML = `🔍 ${c.start.toFixed(1)}s-${c.end.toFixed(1)}s <button type="button" onclick="removePunchCue(${c.id})" style="background:none; border:none; color:#ff4444; cursor:pointer; font-size:0.8rem; padding:0 2px; line-height:1;" aria-label="Remove cue">×</button>`;
                list.appendChild(chip);
            });
        }

        // Direct Desktop Drag-and-Drop Image Upload
        function initStickerDragAndDrop() {
            const mockup = document.getElementById("phoneMockup");
            if (!mockup) return;
            mockup.addEventListener("dragover", (e) => {
                e.preventDefault();
                e.stopPropagation();
                mockup.classList.add("drag-over");
            });
            mockup.addEventListener("dragleave", (e) => {
                e.preventDefault();
                e.stopPropagation();
                mockup.classList.remove("drag-over");
            });
            mockup.addEventListener("drop", (e) => {
                e.preventDefault();
                e.stopPropagation();
                mockup.classList.remove("drag-over");
                if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                    handleStickerUpload(e.dataTransfer.files[0]);
                }
            });
        }

        function onStickerFileSelected(input) {
            if (input.files && input.files.length > 0) {
                handleStickerUpload(input.files[0]);
            }
        }

        async function handleStickerUpload(file) {
            if (!file.type.startsWith("image/")) {
                alert("Please drop or select an image file (PNG, JPG, WEBP)");
                return;
            }
            const reader = new FileReader();
            reader.onload = async (e) => {
                const base64Data = e.target.result;
                try {
                    const res = await fetch("/api/upload_sticker", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            filename: file.name,
                            data_base64: base64Data
                        })
                    });
                    const data = await res.json();
                    if (data.status === "ok") {
                        const sel = document.getElementById("stickerSelect");
                        let opt = sel.querySelector(`option[value="${data.name}"]`);
                        if (!opt) {
                            opt = document.createElement("option");
                            opt.value = data.name;
                            opt.innerText = `${data.name} (${data.filename})`;
                            sel.appendChild(opt);
                        }
                        sel.value = data.name;
                        updateStickerPreview();
                    } else {
                        alert("Upload failed: " + (data.error || "Unknown error"));
                    }
                } catch (err) {
                    alert("Upload error: " + err);
                }
            };
            reader.readAsDataURL(file);
        }

        function centerCanvasElement(layer) {
            if (layer === "card") {
                canvasTransforms.card.x = (1080 - canvasTransforms.card.w) / 2;
                canvasTransforms.card.y = 540;
            } else if (layer === "sticker") {
                canvasTransforms.sticker.x = (1080 - canvasTransforms.sticker.w) / 2;
                canvasTransforms.sticker.y = 160;
            } else if (layer === "subs") {
                canvasTransforms.subs.x = (1080 - canvasTransforms.subs.w) / 2;
                canvasTransforms.subs.y = 1550;
            }
            applyCanvasTransformsDOM();
            updateCliCommand();
        }

        function toggleSafeZones() {
            const overlay = document.getElementById("safeZoneOverlay");
            const btn = document.getElementById("safeZoneToggleBtn");
            const isVisible = overlay.style.display === "block";
            overlay.style.display = isVisible ? "none" : "block";
            btn.innerText = isVisible ? "👁️ Safe-Zones: OFF" : "👁️ Safe-Zones: ON";
            btn.style.color = isVisible ? "var(--text-main)" : "#34d399";
            btn.setAttribute("aria-pressed", isVisible ? "false" : "true");
        }

        function applyPreset(name) {
            const w = canvas.width || 1920;
            const h = canvas.height || 1080;
            if (name === "skribbl") {
                cropState1 = { x: 495, y: 120, w: 840, h: 660 };
            } else if (name === "square") {
                const side = Math.min(w, h) * 0.8;
                cropState1 = { x: Math.round((w - side)/2), y: Math.round((h - side)/2), w: Math.round(side), h: Math.round(side) };
            } else if (name === "discord") {
                cropState1 = { x: 15, y: 30, w: 360, h: 390 };
            } else if (name === "full") {
                cropState1 = { x: 0, y: 0, w: w, h: h };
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
            const phoneCardSec = document.getElementById("phoneCardSec");

            if (canvas.width > 0) {
                const fullDataUrl = canvas.toDataURL("image/jpeg", 0.7);
                phoneBg.style.backgroundImage = `url(${fullDataUrl})`;

                // Render cropped section 1 (Game / Card)
                const c1 = document.createElement("canvas");
                c1.width = cropState1.w;
                c1.height = cropState1.h;
                c1.getContext("2d").drawImage(canvas, cropState1.x, cropState1.y, cropState1.w, cropState1.h, 0, 0, cropState1.w, cropState1.h);
                phoneCard.style.backgroundImage = `url(${c1.toDataURL("image/jpeg", 0.85)})`;

                // Render cropped section 2 (Discord / Facecam) if in dual mode
                if (boxMode === "dual") {
                    const c2 = document.createElement("canvas");
                    c2.width = cropState2.w;
                    c2.height = cropState2.h;
                    c2.getContext("2d").drawImage(canvas, cropState2.x, cropState2.y, cropState2.w, cropState2.h, 0, 0, cropState2.w, cropState2.h);
                    phoneCardSec.style.backgroundImage = `url(${c2.toDataURL("image/jpeg", 0.85)})`;
                }
            }
            applyCanvasTransformsDOM();
        }

        function updateStickerPreview() {
            const sName = document.getElementById("stickerSelect").value;
            const sWrapper = document.getElementById("phoneStickerWrapper");
            const stkImg = document.getElementById("phoneSticker");
            if (sName) {
                stkImg.src = sName.includes(".") ? `/stickers/${sName}` : `/stickers/${sName}_sticker.png`;
                stkImg.onerror = () => { stkImg.src = `/stickers/${sName}`; };
                if (sWrapper) sWrapper.style.display = "block";
            } else {
                if (sWrapper) sWrapper.style.display = "none";
            }
            applyCanvasTransformsDOM();
            updateCliCommand();
        }

        function updateCliCommand() {
            const vpath = document.getElementById("videoPath").value.trim() || "video.mp4";
            const layout = document.getElementById("layoutSelect").value;
            const bText = document.getElementById("bannerText").value;
            const bColor = document.getElementById("bannerColorHex").value;
            const stk = document.getElementById("stickerSelect").value;
            const stkTime = document.getElementById("stickerTime").value;
            const anim = document.getElementById("subAnimSelect").value;

            let cmd = `python clipper.py render "${vpath}" --out reel.mp4 --layout ${layout}`;
            if (boxMode === "dual") {
                cmd += ` --main-crop ${Math.round(cropState1.w)}:${Math.round(cropState1.h)}:${Math.round(cropState1.x)}:${Math.round(cropState1.y)}`;
                cmd += ` --sec-crop ${Math.round(cropState2.w)}:${Math.round(cropState2.h)}:${Math.round(cropState2.x)}:${Math.round(cropState2.y)}`;
            } else {
                cmd += ` --box ${Math.round(cropState1.x)},${Math.round(cropState1.y)},${Math.round(cropState1.w)},${Math.round(cropState1.h)}`;
            }
            cmd += ` --cut ${formatTime(cutStart)}-${formatTime(cutEnd)}`;
            if (bText) cmd += ` --top-header "${bText}"`;
            if (bColor) cmd += ` --banner-color "${bColor}"`;
            if (stk) cmd += ` --sticker ${stk}`;
            if (stkTime) cmd += ` --sticker-time ${stkTime}`;
            if (anim !== "pop") cmd += ` --anim ${anim}`;
            const punchStr = punchCues.map(c => `${c.start.toFixed(1)}-${c.end.toFixed(1)}`).join(",");
            if (punchStr) cmd += ` --punch-zoom "${punchStr}"`;
            if (document.getElementById("progressBarCheck") && document.getElementById("progressBarCheck").checked) {
                cmd += ` --progress-bar`;
            }
            if (document.getElementById("injectEmojisCheck") && document.getElementById("injectEmojisCheck").checked) {
                cmd += ` --emojis`;
            }
            cmd += ` --gpu`;

            document.getElementById("cliCommandBox").innerText = cmd;
        }

        function onLayoutChange() {
            const lay = document.getElementById("layoutSelect").value;
            if (lay === "split" || lay === "discord_game") {
                setBoxMode("dual");
            }
            updateCliCommand();
        }

        function formatTime(sec) {
            const m = Math.floor(sec / 60);
            const s = (sec % 60).toFixed(1);
            return `${m}:${s < 10 ? '0' : ''}${s}`;
        }

        function parseTimeToSec(tStr) {
            if (!tStr) return 0.0;
            if (tStr.includes(":")) {
                const parts = tStr.split(":");
                return parseFloat(parts[0]) * 60 + parseFloat(parts[1]);
            }
            return parseFloat(tStr) || 0.0;
        }

        // Snapshot Preview
        async function triggerPreview() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter video path first");
            const btn = document.getElementById("previewBtn");
            btn.innerText = "⏳ Generating (AMD GPU)...";
            btn.disabled = true;

            const payload = {
                video: vpath,
                layout: document.getElementById("layoutSelect").value,
                box: [Math.round(cropState1.x), Math.round(cropState1.y), Math.round(cropState1.w), Math.round(cropState1.h)],
                card_pos: [Math.round(canvasTransforms.card.x), Math.round(canvasTransforms.card.y)],
                card_size: [Math.round(canvasTransforms.card.w), Math.round(canvasTransforms.card.h)],
                sticker_pos: [Math.round(canvasTransforms.sticker.x), Math.round(canvasTransforms.sticker.y), Math.round(canvasTransforms.sticker.w), Math.round(canvasTransforms.sticker.h)],
                main_crop: `${Math.round(cropState1.w)}:${Math.round(cropState1.h)}:${Math.round(cropState1.x)}:${Math.round(cropState1.y)}`,
                sec_crop: `${Math.round(cropState2.w)}:${Math.round(cropState2.h)}:${Math.round(cropState2.x)}:${Math.round(cropState2.y)}`,
                top_header: document.getElementById("bannerText").value,
                banner_color: document.getElementById("bannerColorHex").value,
                sticker: document.getElementById("stickerSelect").value || null,
                start_time: cutStart,
                duration: Math.max(1.0, cutEnd - cutStart),
                punch_cues: punchCues.map(c => [c.start, c.end, c.factor]),
                progress_bar: document.getElementById("progressBarCheck") ? document.getElementById("progressBarCheck").checked : false,
                progress_bar_color: "0xff5e00@1.0",
                sub_text: document.getElementById("subTextInput").value.replace(/\{[^}]*\}/g, "").trim(),
                sub_anim: document.getElementById("subAnimSelect").value,
                inject_emojis: document.getElementById("injectEmojisCheck") ? document.getElementById("injectEmojisCheck").checked : false,
                pacing_mode: document.getElementById("subAnimSelect").value,
                margin_v: Math.max(40, Math.round(1920 - canvasTransforms.subs.y - canvasTransforms.subs.h))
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

        // Full AMD GPU Render with In-Studio Player Display
        async function triggerRender() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter video path first");

            const btn = document.getElementById("renderBtn");
            btn.innerHTML = `<span>⏳</span> Rendering...`;
            btn.disabled = true;

            const renderCard = document.getElementById("renderCard");
            const loadingState = document.getElementById("renderLoadingState");
            const successState = document.getElementById("renderSuccessState");
            const timerText = document.getElementById("renderTimerText");
            const progressBar = document.getElementById("renderProgressBar");

            renderCard.style.display = "block";
            loadingState.style.display = "flex";
            successState.style.display = "none";
            progressBar.style.width = "25%";

            const t0 = Date.now();
            const timerInterval = setInterval(() => {
                timerText.innerText = ((Date.now() - t0) / 1000).toFixed(1) + "s";
            }, 100);

            const payload = {
                video: vpath,
                layout: document.getElementById("layoutSelect").value,
                box: [Math.round(cropState1.x), Math.round(cropState1.y), Math.round(cropState1.w), Math.round(cropState1.h)],
                card_pos: [Math.round(canvasTransforms.card.x), Math.round(canvasTransforms.card.y)],
                card_size: [Math.round(canvasTransforms.card.w), Math.round(canvasTransforms.card.h)],
                sticker_pos: [Math.round(canvasTransforms.sticker.x), Math.round(canvasTransforms.sticker.y), Math.round(canvasTransforms.sticker.w), Math.round(canvasTransforms.sticker.h)],
                main_crop: `${Math.round(cropState1.w)}:${Math.round(cropState1.h)}:${Math.round(cropState1.x)}:${Math.round(cropState1.y)}`,
                sec_crop: `${Math.round(cropState2.w)}:${Math.round(cropState2.h)}:${Math.round(cropState2.x)}:${Math.round(cropState2.y)}`,
                top_header: document.getElementById("bannerText").value,
                banner_color: document.getElementById("bannerColorHex").value,
                sticker: document.getElementById("stickerSelect").value || null,
                start_time: cutStart,
                duration: Math.max(1.0, cutEnd - cutStart),
                punch_cues: punchCues.map(c => [c.start, c.end, c.factor]),
                progress_bar: document.getElementById("progressBarCheck") ? document.getElementById("progressBarCheck").checked : false,
                progress_bar_color: "0xff5e00@1.0",
                sub_text: document.getElementById("subTextInput").value.replace(/\{[^}]*\}/g, "").trim(),
                sub_anim: document.getElementById("subAnimSelect").value,
                inject_emojis: document.getElementById("injectEmojisCheck") ? document.getElementById("injectEmojisCheck").checked : false,
                pacing_mode: document.getElementById("subAnimSelect").value,
                margin_v: Math.max(40, Math.round(1920 - canvasTransforms.subs.y - canvasTransforms.subs.h))
            };

            try {
                const res = await fetch("/api/render", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload)
                });
                const initData = await res.json();
                const jobId = initData.job_id;

                const pollInterval = setInterval(async () => {
                    const sRes = await fetch(`/api/status?id=${jobId}`);
                    const sData = await sRes.json();

                    if (sData.status === "rendering") {
                        progressBar.style.width = "75%";
                    } else if (sData.status === "done") {
                        clearInterval(pollInterval);
                        clearInterval(timerInterval);
                        progressBar.style.width = "100%";

                        btn.innerHTML = "<span>🚀</span> Render Reel (AMD AMF GPU)";
                        btn.disabled = false;

                        loadingState.style.display = "none";
                        successState.style.display = "flex";

                        // Setup video player
                        const player = document.getElementById("renderedPlayer");
                        player.src = sData.download_url;
                        player.load();
                        player.play().catch(() => {});

                        document.getElementById("renderedFileName").innerText = sData.out_file;
                        document.getElementById("renderedFileLoc").innerText = `reels/${sData.out_file}`;
                        document.getElementById("renderStatsPill").innerText = `${sData.elapsed}s • ${sData.size_mb} MB`;

                        const dlBtn = document.getElementById("downloadReelBtn");
                        dlBtn.href = sData.download_url;
                        dlBtn.download = sData.out_file;

                        document.getElementById("revealReelBtn").onclick = () => {
                            fetch(`/api/reveal?file=${encodeURIComponent(sData.out_file)}`);
                        };
                        document.getElementById("openPlayerBtn").onclick = () => {
                            fetch(`/api/open?file=${encodeURIComponent(sData.out_file)}`);
                        };

                        renderCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    } else if (sData.status === "error") {
                        clearInterval(pollInterval);
                        clearInterval(timerInterval);
                        btn.innerHTML = "<span>🚀</span> Render Reel (AMD AMF GPU)";
                        btn.disabled = false;
                        loadingState.style.display = "none";
                        alert("❌ Render failed: " + sData.error);
                    }
                }, 600);
            } catch (e) {
                clearInterval(timerInterval);
                alert("Render error: " + e.message);
                btn.disabled = false;
            }
        }

        // Multi-Clip Batch Queue
        function addToBatchQueue() {
            const vpath = document.getElementById("videoPath").value.trim();
            if (!vpath) return alert("Please enter video path first");

            const title = document.getElementById("bannerText").value.trim() || `Reel ${batchQueue.length + 1}`;
            const item = {
                id: "q_" + Date.now(),
                title: title,
                video: vpath,
                layout: document.getElementById("layoutSelect").value,
                box: [Math.round(cropState1.x), Math.round(cropState1.y), Math.round(cropState1.w), Math.round(cropState1.h)],
                card_pos: [Math.round(canvasTransforms.card.x), Math.round(canvasTransforms.card.y)],
                card_size: [Math.round(canvasTransforms.card.w), Math.round(canvasTransforms.card.h)],
                sticker_pos: [Math.round(canvasTransforms.sticker.x), Math.round(canvasTransforms.sticker.y), Math.round(canvasTransforms.sticker.w), Math.round(canvasTransforms.sticker.h)],
                main_crop: `${Math.round(cropState1.w)}:${Math.round(cropState1.h)}:${Math.round(cropState1.x)}:${Math.round(cropState1.y)}`,
                sec_crop: `${Math.round(cropState2.w)}:${Math.round(cropState2.h)}:${Math.round(cropState2.x)}:${Math.round(cropState2.y)}`,
                cut_str: `${formatTime(cutStart)}-${formatTime(cutEnd)}`,
                start_time: cutStart,
                duration: Math.max(1.0, cutEnd - cutStart),
                top_header: title,
                banner_color: document.getElementById("bannerColorHex").value,
                sticker: document.getElementById("stickerSelect").value || null,
                sticker_time: document.getElementById("stickerTime").value ? document.getElementById("stickerTime").value.split("-").map(Number) : null,
                punch_cues: punchCues.map(c => [c.start, c.end, c.factor]),
                progress_bar: document.getElementById("progressBarCheck") ? document.getElementById("progressBarCheck").checked : false,
                progress_bar_color: "0xff5e00@1.0",
                sub_text: document.getElementById("subTextInput").value.replace(/\{[^}]*\}/g, "").trim(),
                sub_anim: document.getElementById("subAnimSelect").value,
                inject_emojis: document.getElementById("injectEmojisCheck") ? document.getElementById("injectEmojisCheck").checked : false,
                pacing_mode: document.getElementById("subAnimSelect").value,
                margin_v: Math.max(40, Math.round(1920 - canvasTransforms.subs.y - canvasTransforms.subs.h)),
                status: "Queued"
            };

            batchQueue.push(item);
            renderBatchTable();
            alert(`Added "${title}" (${item.cut_str}) to Batch Queue!`);
        }

        function removeQueueItem(id) {
            batchQueue = batchQueue.filter(q => q.id !== id);
            renderBatchTable();
        }

        function renderBatchTable() {
            const tbody = document.getElementById("batchTableBody");
            document.getElementById("queueCountBadge").innerText = `${batchQueue.length} Clips Queued`;

            if (batchQueue.length === 0) {
                tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; color: var(--text-muted); padding: 20px;">
                    No clips queued yet. Set your cut range and click <strong>"➕ Add to Queue"</strong> to stack multiple reels.
                </td></tr>`;
                return;
            }

            tbody.innerHTML = "";
            batchQueue.forEach((item, idx) => {
                const tr = document.createElement("tr");
                const statusBadge = item.status === "Done" ? '<span class="badge-status badge-done">Done</span>' :
                                   item.status === "Rendering" ? '<span class="badge-status badge-rendering">Rendering...</span>' :
                                   '<span class="badge-status badge-queued">Queued</span>';

                tr.innerHTML = `
                    <td>${idx + 1}</td>
                    <td><strong>${item.title}</strong></td>
                    <td style="font-family: 'JetBrains Mono', monospace;">${item.cut_str}</td>
                    <td>${item.layout}</td>
                    <td style="font-family: 'JetBrains Mono', monospace; font-size: 0.78rem;">${item.box.join(",")}</td>
                    <td>${item.sticker || 'None'} / ${item.top_header || '-'}</td>
                    <td>${statusBadge}</td>
                    <td>
                        ${item.url ? `<a href="${item.url}" target="_blank" class="btn btn-sm" style="color: #34d399;">▶ View</a>` : ''}
                        <button class="btn btn-sm" onclick="removeQueueItem('${item.id}')" style="color: #ef4444;">🗑️</button>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        }

        function exportBatchJson() {
            if (batchQueue.length === 0) return alert("Queue is empty");
            const dataStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(batchQueue, null, 2));
            const dlAnchor = document.createElement("a");
            dlAnchor.setAttribute("href", dataStr);
            dlAnchor.setAttribute("download", "reels_batch.json");
            dlAnchor.click();
        }

        async function startBatchRender() {
            if (batchQueue.length === 0) return alert("Queue is empty. Add clips first.");
            const btn = document.getElementById("startBatchBtn");
            btn.innerText = "⏳ Rendering Batch on AMD GPU...";
            btn.disabled = true;

            try {
                const res = await fetch("/api/batch_render", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ reels: batchQueue })
                });
                const initData = await res.json();
                const batchId = initData.batch_id;

                const pollInterval = setInterval(async () => {
                    const bRes = await fetch(`/api/batch_status?id=${batchId}`);
                    const bData = await bRes.json();

                    if (bData.status === "rendering") {
                        if (batchQueue[bData.current_idx - 1]) {
                            batchQueue[bData.current_idx - 1].status = "Rendering";
                        }
                        renderBatchTable();
                    } else if (bData.status === "done") {
                        clearInterval(pollInterval);
                        btn.innerHTML = "🚀 Batch Render All (AMD GPU)";
                        btn.disabled = false;

                        bData.completed.forEach((c, idx) => {
                            if (batchQueue[idx]) {
                                batchQueue[idx].status = "Done";
                                batchQueue[idx].url = c.url;
                            }
                        });
                        renderBatchTable();
                        alert(`🎉 All ${bData.total_count} reels rendered successfully on AMD GPU in ${bData.elapsed}s!`);
                    }
                }, 1000);
            } catch (e) {
                alert("Batch render error: " + e.message);
                btn.disabled = false;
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
