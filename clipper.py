#!/usr/bin/env python3
"""
Universal Clipper CLI
Unified toolkit for clipping, transcribing, and rendering 9:16 vertical reels.
Includes AMD AMF GPU hardware acceleration, fast preview snapshots, and flexible card layouts.
"""

import os
import sys
import json
import tempfile
import argparse
from clipper import (
    render_reel,
    probe_video,
    extract_audio,
    transcribe_audio,
    build_ass_script,
    is_amf_available,
    resolve_sfx_path,
    extract_censor_bleep_cues,
    run_ui,
    CANVAS_WIDTH,
    CANVAS_HEIGHT
)

def parse_time_slice(cut_str: str):
    """
    Parse time slice string into list of (start, duration).
    Supports single cut '0:15-0:45' or multi-cut '0:23-0:35,0:56-1:19'.
    """
    if not cut_str:
        return []

    def to_seconds(t_str):
        t_str = t_str.strip()
        if ":" in t_str:
            p = t_str.split(":")
            if len(p) == 2:
                return float(p[0]) * 60 + float(p[1])
            elif len(p) == 3:
                return float(p[0]) * 3600 + float(p[1]) * 60 + float(p[2])
        return float(t_str)

    cuts = []
    parts = cut_str.split(",")
    for p in parts:
        sub = p.strip().split("-")
        if len(sub) == 2:
            st = to_seconds(sub[0])
            en = to_seconds(sub[1])
            cuts.append((st, max(0.0, en - st)))
        else:
            raise ValueError(f"Invalid cut format '{p}'. Expected 'start-end' (e.g. 0:15-0:45)")
    return cuts

def parse_sticker_time(st_str: str):
    """Parse sticker time window like '23.0-27.5'."""
    if not st_str:
        return None
    p = st_str.split("-")
    if len(p) == 2:
        return (float(p[0]), float(p[1]))
    return None

def parse_zoom(z_str: str):
    """Parse zoom window string like '23.0-26.0:450:800:650:120'."""
    if not z_str:
        return None
    parts = z_str.split(":", 1)
    time_part = parts[0]
    crop_part = parts[1] if len(parts) > 1 else "450:800:650:120"
    st, en = time_part.split("-")
    return (float(st), float(en), crop_part)

def parse_punch_cues(pz_str: str):
    """Parse punch zoom cues string like '12.0-13.5' or '12.0-13.5:1.25,20.0-21.5:1.3'."""
    if not pz_str:
        return None
    cues = []
    for item in pz_str.split(","):
        parts = item.strip().split(":")
        t_range = parts[0].split("-")
        if len(t_range) == 2:
            st = float(t_range[0])
            en = float(t_range[1])
            factor = float(parts[1]) if len(parts) > 1 else 1.25
            cues.append((st, en, factor))
    return cues

def parse_box(box_str: str):
    """Parse bounding box 'x,y,w,h' into tuple (x, y, w, h)."""
    if not box_str:
        return None
    p = [int(v.strip()) for v in box_str.split(",")]
    if len(p) == 4:
        return (p[0], p[1], p[2], p[3])
    raise ValueError(f"Invalid box format '{box_str}'. Expected 'x,y,w,h' (e.g. 495,120,840,660)")

def parse_color(color_str: str):
    """Parse color string into RGBA tuple."""
    if not color_str:
        return None
    clean = color_str.strip().lstrip("#")
    if len(clean) == 6:
        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)
        return (r, g, b, 255)
    elif "," in color_str:
        p = [int(v.strip()) for v in color_str.split(",")]
        if len(p) == 3:
            return (p[0], p[1], p[2], 255)
        elif len(p) == 4:
            return (p[0], p[1], p[2], p[3])
    return None

def parse_sfx_cues(sfx_str: str):
    """
    Parse comma-separated SFX cues like:
    '8.0:vine_boom:0.4,25.8:vine_boom:1.0,30.0:chicken:0.75'
    Automatically resolves registered sound effect names.
    """
    if not sfx_str:
        return None
    cues = []
    for item in sfx_str.split(","):
        p = item.strip().split(":")
        if len(p) >= 2:
            t = float(p[0])
            sound_name = p[1].strip()
            vol = float(p[2]) if len(p) > 2 else 0.4
            cues.append((t, sound_name, vol))
    return cues

def parse_preview_times(pt_str: str):
    """Parse comma-separated preview timestamps '2.0,15.0,26.5'."""
    if not pt_str:
        return None
    return [float(v.strip()) for v in pt_str.split(",")]

def run_batch_file(config_path: str):
    """Process a batch of reels defined in a JSON file."""
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        reels_data = json.load(f)

    print(f"\n[Clipper Batch] Found {len(reels_data)} reels to render from {config_path}...\n")
    for idx, r in enumerate(reels_data, 1):
        print(f"🎬 Processing Reel {idx}/{len(reels_data)}: {r.get('title', r.get('name', f'Reel {idx}'))}")
        inp = r.get("source", r.get("input"))
        out = r.get("out")
        layout = r.get("layout", "center")
        cut = r.get("cut", None)
        subs = r.get("subs", None)
        header = r.get("top_header", r.get("top_banner", None))
        b_color = parse_color(r.get("banner_color", None))
        sticker = r.get("sticker", None)
        s_time = None
        if isinstance(sticker, dict):
            s_time = parse_sticker_time(sticker.get("time", None))
            sticker = sticker.get("name", None)
        elif r.get("sticker_time"):
            s_time = parse_sticker_time(r.get("sticker_time"))

        c_box = parse_box(r.get("box")) if r.get("box") else None

        sfx_raw = r.get("sfx")
        if isinstance(sfx_raw, list):
            sfx_c = []
            for item in sfx_raw:
                if isinstance(item, dict):
                    sfx_c.append((float(item["time"]), item["sound"], float(item.get("vol", 0.5))))
                elif isinstance(item, (list, tuple)):
                    sfx_c.append((float(item[0]), item[1], float(item[2]) if len(item) > 2 else 0.5))
        elif isinstance(sfx_raw, str):
            sfx_c = parse_sfx_cues(sfx_raw)
        else:
            sfx_c = None

        cuts = parse_time_slice(cut) if cut else []
        st, dur = cuts[0] if len(cuts) == 1 else (None, None)
        multi_segs = cuts if len(cuts) > 1 else None
        prefer_gpu = r.get("gpu", True)

        p_cues = parse_punch_cues(r.get("punch_zoom")) if r.get("punch_zoom") else None
        prog_bar = r.get("progress_bar", False)
        inj_emojis = r.get("emojis", False)
        pacing_m = r.get("pacing", "phrases")

        render_reel(
            input_video=inp,
            output_video=out,
            layout=layout,
            ass_subtitle_path=subs if subs != "auto" else None,
            start_time=st,
            duration=dur,
            segments=multi_segs,
            content_box=c_box,
            top_header=header,
            banner_color=b_color,
            sticker_path=sticker,
            sticker_time=s_time,
            punch_cues=p_cues,
            progress_bar=prog_bar,
            inject_emojis=inj_emojis,
            pacing_mode=pacing_m,
            sub_text=r.get("sub_text", None),
            sub_anim=r.get("sub_anim", "pop"),
            sfx_cues=sfx_c,
            prefer_gpu=prefer_gpu
        )
    print("\n🎉 [Clipper Batch] All reels completed successfully!\n")

def main():
    parser = argparse.ArgumentParser(description="Universal Clipper for Instagram Reels & TikTok Shorts")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. info command
    p_info = subparsers.add_parser("info", help="Probe video stream details and GPU acceleration")
    p_info.add_argument("input", help="Path to video file")

    # 2. transcribe command
    p_trans = subparsers.add_parser("transcribe", help="Extract audio and generate ASS subtitles")
    p_trans.add_argument("input", help="Path to video or audio file")
    p_trans.add_argument("--out", "-o", default="subtitles.ass", help="Output .ass path")
    p_trans.add_argument("--model", "-m", default="base", help="Whisper model (base, small, medium)")
    p_trans.add_argument("--margin-v", type=int, default=260, help="Bottom vertical margin in pixels")
    p_trans.add_argument("--anim", choices=["pop", "bounce", "shake", "none"], default="pop", help="Kinetic subtitle animation style (default: pop)")
    p_trans.add_argument("--emojis", action="store_true", help="Inject contextual emojis (🔥 💸 💀 🤣 🤡 🧢 🐐 💣) into subtitles")
    p_trans.add_argument("--pacing", choices=["phrases", "words", "rapid", "chunks"], default="phrases", help="Subtitle pacing mode")
    p_trans.add_argument("--censor-style", action="store_true", help="Highlight masked vulgarities in alert red")

    # 3. render command
    p_render = subparsers.add_parser("render", help="Render video into 9:16 vertical Reel")
    p_render.add_argument("input", help="Input video path or YouTube URL")
    p_render.add_argument("--out", "-o", required=True, help="Output reel .mp4 path")
    p_render.add_argument("--layout", "-l", choices=["center", "ambient", "ambient_card", "card", "split", "discord_game", "auto_discord"], default="center", help="Layout style")
    p_render.add_argument("--cut", "-c", help="Cut time slice e.g. 0:15-0:45 or multi-cut 0:23-0:35,0:56-1:19")
    p_render.add_argument("--box", help="Content bounding box for ambient_card layout: 'x,y,w,h' (e.g. 495,120,840,660)")
    p_render.add_argument("--subs", "-s", help="Path to existing .ass subtitle file")
    p_render.add_argument("--auto-subs", action="store_true", help="Auto-transcribe and burn subtitles")
    p_render.add_argument("--anim", choices=["pop", "bounce", "shake", "none"], default="pop", help="Subtitle animation style when auto-subs is enabled")
    p_render.add_argument("--emojis", action="store_true", help="Inject contextual emojis (🔥 💸 💀 🤣 🤡 🧢 🐐 💣) into subtitles")
    p_render.add_argument("--pacing", choices=["phrases", "words", "rapid", "chunks"], default="phrases", help="Subtitle pacing mode")
    p_render.add_argument("--punch-zoom", help="Punch zoom cues e.g. '12.0-13.5' or '12.0-13.5:1.25,20.0-21.5:1.3'")
    p_render.add_argument("--progress-bar", action="store_true", help="Add animated 60fps horizontal progress bar at bottom of reel")
    p_render.add_argument("--vibe", help="Visual aesthetic vibe preset (e.g. 'house_of_balloons' / 'hob')")
    p_render.add_argument("--beat-reactive", action="store_true", help="Enable audio-reactive beat zoom, sway, and flash lighting")
    p_render.add_argument("--censor-bleep", action="store_true", help="Auto-inject bleep sound effects on masked vulgarities")
    p_render.add_argument("--top-header", help="Text for top header banner")
    p_render.add_argument("--banner-color", help="Hex or RGB color for header banner (e.g. '#F57814' or '245,120,20')")
    p_render.add_argument("--sticker", help="Path or registered name of sticker image (e.g. modi, bonnie, mustang)")
    p_render.add_argument("--sticker-time", help="Time window for popping sticker (e.g. 25.8-33.0)")
    p_render.add_argument("--main-crop", default="640:480:320:160", help="Crop for main video in split layout (w:h:x:y)")
    p_render.add_argument("--main-scale", default="800:600", help="Scale for main video in split layout (w:h)")
    p_render.add_argument("--sec-crop", default="230:250:0:15", help="Crop for secondary video in split layout (w:h:x:y)")
    p_render.add_argument("--sec-scale", default="440:480", help="Scale for secondary video in split layout (w:h)")
    p_render.add_argument("--zoom", help="Zoom window e.g. '23.0-26.0:450:800:650:120'")
    p_render.add_argument("--sfx", help="SFX cues e.g. '25.8:vine_boom:1.0,30.0:chicken:0.75'")
    p_render.add_argument("--gpu", dest="gpu", action="store_true", default=True, help="Use AMD AMF GPU hardware encoder (default: enabled)")
    p_render.add_argument("--no-gpu", dest="gpu", action="store_false", help="Force CPU libx264 software encoder")
    p_render.add_argument("--preview", action="store_true", help="Generate snapshot preview frames in <1.5s instead of full video")
    p_render.add_argument("--preview-times", help="Comma-separated timestamps for snapshots (e.g. '2.0,15.0,26.5')")

    # 4. preview command (dedicated shortcut)
    p_prev = subparsers.add_parser("preview", help="Generate 3 snapshot preview frames in under 1 second to inspect framing")
    p_prev.add_argument("input", help="Input video path or YouTube URL")
    p_prev.add_argument("--out", "-o", default="preview.mp4", help="Base name or output reel path")
    p_prev.add_argument("--layout", "-l", choices=["center", "ambient", "ambient_card", "card", "split", "discord_game", "auto_discord"], default="center")
    p_prev.add_argument("--cut", "-c", help="Cut time slice e.g. 0:15-0:45")
    p_prev.add_argument("--box", help="Content bounding box 'x,y,w,h'")
    p_prev.add_argument("--top-header", help="Text for top header banner")
    p_prev.add_argument("--banner-color", help="Hex or RGB banner color")
    p_prev.add_argument("--sticker", help="Sticker image name or path")
    p_prev.add_argument("--sticker-time", help="Time window for popping sticker (e.g. 25.8-33.0)")
    p_prev.add_argument("--subs", "-s", help="Path to subtitle file")
    p_prev.add_argument("--times", help="Comma-separated timestamps for snapshots (e.g. '2.0,15.0,26.5')")

    # 5. batch command
    p_batch = subparsers.add_parser("batch", help="Batch render reels from a JSON configuration file")
    p_batch.add_argument("config", help="Path to JSON batch config file")

    # 6. ui command
    p_ui = subparsers.add_parser("ui", help="Launch interactive local visual web studio (scrubber, box cropper, live 9:16 simulator)")
    p_ui.add_argument("--port", "-p", type=int, default=8080, help="Port to run web server on (default: 8080)")
    p_ui.add_argument("--host", default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    p_ui.add_argument("--no-browser", action="store_true", help="Do not automatically open browser on launch")

    args = parser.parse_args()

    if args.command == "info":
        info = probe_video(args.input)
        amf_ok = is_amf_available()
        print("\n--- Video Details ---")
        print(f"File:           {args.input}")
        print(f"Resolution:     {info['width']}x{info['height']}")
        print(f"Duration:       {info['duration']:.2f}s")
        print(f"Has Audio:      {info['has_audio']}")
        print(f"Size:           {info['size_bytes'] / (1024*1024):.2f} MB")
        print(f"AMD AMF GPU:    {'AVAILABLE (Hardware Accelerated)' if amf_ok else 'Not Available (Using CPU)'}\n")

    elif args.command == "batch":
        run_batch_file(args.config)

    elif args.command == "transcribe":
        with tempfile.TemporaryDirectory() as temp_dir:
            audio_tmp = os.path.join(temp_dir, "temp_audio.wav")
            print(f"[Clipper] Extracting audio from {args.input}...")
            extract_audio(args.input, audio_tmp)
            print(f"[Clipper] Transcribing with Whisper '{args.model}' + Regional Slang Glossary...")
            chunks = transcribe_audio(audio_tmp, model_name=args.model)
            build_ass_script(
                chunks,
                args.out,
                margin_v=args.margin_v,
                anim_type=getattr(args, "anim", "pop"),
                highlight_censored=getattr(args, "censor_style", False),
                inject_emojis=getattr(args, "emojis", False),
                pacing_mode=getattr(args, "pacing", "phrases")
            )
            print(f"[Clipper Success] Saved subtitles to {args.out}")

    elif args.command in ("render", "preview"):
        is_preview = (args.command == "preview") or getattr(args, "preview", False)
        cuts = parse_time_slice(args.cut) if getattr(args, "cut", None) else []
        st, dur = cuts[0] if len(cuts) == 1 else (None, None)
        multi_segs = cuts if len(cuts) > 1 else None

        sub_file = getattr(args, "subs", None)
        s_time = parse_sticker_time(getattr(args, "sticker_time", None))
        z_win = parse_zoom(getattr(args, "zoom", None))
        p_cues = parse_punch_cues(getattr(args, "punch_zoom", None))
        prog_bar = getattr(args, "progress_bar", False)
        inj_emojis = getattr(args, "emojis", False)
        pacing_m = getattr(args, "pacing", "phrases")
        sfx_c = parse_sfx_cues(getattr(args, "sfx", None))
        c_box = parse_box(getattr(args, "box", None))
        b_color = parse_color(getattr(args, "banner_color", None))
        pt_times = parse_preview_times(getattr(args, "preview_times", None) or getattr(args, "times", None))
        prefer_gpu = getattr(args, "gpu", True)

        with tempfile.TemporaryDirectory() as temp_dir:
            if getattr(args, "auto_subs", False) and not sub_file:
                audio_tmp = os.path.join(temp_dir, "temp_render_audio.wav")
                print(f"[Clipper] Auto-transcribing audio from {args.input}...")
                extract_audio(args.input, audio_tmp)
                chunks = transcribe_audio(audio_tmp, model_name="base")
                sub_file = os.path.join(temp_dir, "temp_auto_subs.ass")
                anim_style = getattr(args, "anim", "pop")
                build_ass_script(
                    chunks,
                    sub_file,
                    margin_v=260,
                    anim_type=anim_style,
                    inject_emojis=inj_emojis,
                    pacing_mode=pacing_m
                )
                if getattr(args, "censor_bleep", False):
                    bleep_cues = extract_censor_bleep_cues(chunks)
                    if bleep_cues:
                        sfx_c = (sfx_c or []) + bleep_cues

            result = render_reel(
                input_video=args.input,
                output_video=args.out,
                layout=args.layout,
                ass_subtitle_path=sub_file,
                start_time=st,
                duration=dur,
                segments=multi_segs,
                content_box=c_box,
                main_crop=getattr(args, "main_crop", "640:480:320:160"),
                main_scale=getattr(args, "main_scale", "800:600"),
                sec_crop=getattr(args, "sec_crop", "230:250:0:15"),
                sec_scale=getattr(args, "sec_scale", "440:480"),
                top_header=getattr(args, "top_header", None),
                banner_color=b_color,
                sticker_path=getattr(args, "sticker", None),
                sticker_time=s_time,
                zoom_window=z_win,
                punch_cues=p_cues,
                progress_bar=prog_bar,
                vibe=getattr(args, "vibe", None),
                beat_reactive=getattr(args, "beat_reactive", False),
                inject_emojis=inj_emojis,
                pacing_mode=pacing_m,
                sfx_cues=sfx_c,
                prefer_gpu=prefer_gpu,
                preview_mode=is_preview,
                preview_times=pt_times
            )
            if is_preview:
                print(f"\n✨ [Clipper Preview] Generated snapshot frames:")
                for p in result:
                    print(f"   file:///{p.replace(os.sep, '/')}")
                print()

    elif args.command == "ui":
        run_ui(port=args.port, host=args.host, open_browser=not args.no_browser)

if __name__ == "__main__":
    main()
