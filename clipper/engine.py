import os
import sys
import json
import tempfile
import subprocess
from .config import (
    FFMPEG, FFPROBE, CANVAS_WIDTH, CANVAS_HEIGHT, GYAN_FFMPEG_DIR,
    resolve_sticker_path, resolve_sfx_path, get_best_encoder, get_hwaccel_args, is_amf_available
)
from .layouts import (
    create_banner_and_sticker_template,
    create_ambient_card_template,
    create_rounded_sticker_image,
    create_discord_game_template
)
from .subtitles import build_ass_script
from .effects import (
    build_punch_zoom_filter,
    build_progress_bar_filter,
    analyze_audio_beats,
    build_beat_pulse_expr,
    build_beat_reactive_filter,
    build_beat_sendcmd_script,
    build_vibe_filter
)

def probe_video(video_path: str) -> dict:
    """Probe video file and return stream details."""
    cmd = [
        FFPROBE, "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    v_stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    a_stream = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {
        "duration": float(data["format"].get("duration", 0)),
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "has_audio": a_stream is not None,
        "size_bytes": int(data["format"].get("size", 0))
    }

def download_youtube_section(url: str, start_time: float, duration: float, out_path: str) -> str:
    """
    Directly download only the required section from a YouTube stream via yt-dlp.
    Handles both regular VODs (--download-sections) and post-live DASH fragment streams.
    """
    import urllib.request
    end_time = start_time + duration
    print(f"[Clipper] Probing stream section {start_time}s to {end_time}s from {url}...")

    try:
        info_raw = subprocess.check_output(
            [sys.executable, "-m", "yt_dlp", "--no-warnings", "-J", url],
            text=True
        )
        info = json.loads(info_raw)
        if info.get("live_status") == "post_live":
            fmts = info.get("formats", [])
            v_fmt = next((f for f in fmts if f.get("format_id") == "299" and f.get("fragments")), None)
            if not v_fmt:
                v_fmt = next((f for f in reversed(fmts) if f.get("vcodec", "none") != "none" and (f.get("height") or 0) <= 1080 and f.get("fragments")), None)
            a_fmt = next((f for f in fmts if f.get("format_id") == "140" and f.get("fragments")), None)
            if not a_fmt:
                a_fmt = next((f for f in reversed(fmts) if f.get("acodec", "none") != "none" and f.get("vcodec", "none") == "none" and f.get("fragments")), None)

            if v_fmt and a_fmt:
                total_dur = float(info.get("duration") or 3600.0)
                n_frags = len(v_fmt["fragments"])
                frag_sec = max(1.0, total_dur / n_frags)
                s_idx = max(0, int(start_time / frag_sec) - 1)
                e_idx = min(n_frags, int(end_time / frag_sec) + 2)
                local_ss = max(0.0, start_time - (s_idx * frag_sec))
                print(f"[Clipper] Post-live DASH stream detected; fetching fragments {s_idx}..{e_idx - 1}...")
                with tempfile.TemporaryDirectory() as dl_tmp:
                    vp = os.path.join(dl_tmp, "v.mp4")
                    ap = os.path.join(dl_tmp, "a.m4a")
                    with open(vp, "wb") as fv:
                        for frag in v_fmt["fragments"][s_idx:e_idx]:
                            fv.write(urllib.request.urlopen(frag["url"]).read())
                    with open(ap, "wb") as fa:
                        for frag in a_fmt["fragments"][s_idx:e_idx]:
                            fa.write(urllib.request.urlopen(frag["url"]).read())
                    subprocess.run([
                        FFMPEG, "-y", "-i", vp, "-i", ap,
                        "-ss", str(local_ss), "-t", str(duration),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                        "-c:a", "aac", "-b:a", "192k", out_path
                    ], check=True, capture_output=True)
                return out_path
    except Exception as e:
        print(f"[Clipper Warning] Post-live DASH check fell back to yt-dlp sections: {e}")

    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--ffmpeg-location", GYAN_FFMPEG_DIR,
        "--download-sections", f"*{start_time}-{end_time}",
        "-f", "bv*[height<=1080]+ba/b",
        "--merge-output-format", "mp4",
        "-o", out_path,
        url
    ]
    print(f"[Clipper] Downloading stream section {start_time}s to {end_time}s from {url}...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed: {res.stderr}")
    return out_path

def concat_segments(segment_files: list, out_path: str, prefer_gpu: bool = True) -> str:
    """Concatenate multiple video files seamlessly using FFmpeg filter complex."""
    inputs = []
    fc_parts = []
    for i, seg in enumerate(segment_files):
        inputs.extend(["-i", seg])
        fc_parts.append(f"[{i}:v][{i}:a]")
    fc = "".join(fc_parts) + f"concat=n={len(segment_files)}:v=1:a=1[v][a]"
    enc_name, enc_args = get_best_encoder(prefer_gpu=prefer_gpu)
    cmd = [
        FFMPEG, "-y",
        *inputs,
        "-filter_complex", fc,
        "-map", "[v]", "-map", "[a]",
        "-c:v", enc_name, *enc_args,
        "-c:a", "aac", "-b:a", "192k",
        out_path
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_path

def render_reel(
    input_video: str,
    output_video: str,
    layout: str = "center",
    ass_subtitle_path: str = None,
    start_time: float = None,
    duration: float = None,
    segments: list = None,
    # For split / multi-crop layout:
    main_crop: str = "640:480:320:160",
    main_scale: str = "800:600",
    main_pos: tuple = (140, 450),
    sec_crop: str = "230:250:0:15",
    sec_scale: str = "440:480",
    sec_pos: tuple = (320, 1080),
    sec_bg_box: tuple = (305, 1065, 470, 510),
    content_box: tuple = None,  # (x, y, w, h) for ambient_card / custom crop
    card_pos: tuple = None,     # (x, y) on 1080x1920 canvas
    card_size: tuple = None,    # (w, h) on 1080x1920 canvas
    top_header: str = None,
    banner_color: tuple = None,
    sticker_path: str = None,
    sticker_pos: tuple = None,  # (x, y, w, h) on 1080x1920 canvas
    sticker_time: tuple = None,  # (start_t, end_t) for dynamic popping stickers
    sticker_pos_y: int = 160,
    sub_text: str = None,        # Custom subtitle text string (burned directly if no ass file)
    sub_anim: str = "pop",       # Subtitle animation style
    inject_emojis: bool = False, # Inject contextual emojis into subtitles
    pacing_mode: str = "phrases",# Subtitle pacing: phrases, words, rapid, chunks
    margin_v: int = 260,         # Subtitle bottom vertical margin
    zoom_window: tuple = None,   # (start_t, end_t, crop_str) e.g. (23.0, 26.0, "450:800:650:120")
    punch_cues: list = None,     # list of (start_t, end_t, zoom_factor) for punch-in keyframes
    progress_bar: bool = False,  # Animated bottom progress bar across clip duration
    progress_bar_color: str = "0xff5e00@1.0", # Color of animated progress bar
    vibe: str = None,            # Visual color/grain aesthetic preset (e.g. 'house_of_balloons')
    beat_reactive: bool = False, # Audio-reactive zoom/sway/flash synced to music beats
    sfx_cues: list = None,       # list of (timestamp_sec, sfx_name_or_path, volume)
    prefer_gpu: bool = True,     # Enable AMD GPU AMF hardware encoder
    preview_mode: bool = False,  # Generate preview snapshot frames instead of full render
    preview_times: list = None,  # Timestamps for preview snapshots
    crf: int = 19,
    preset: str = "fast",
    timeout_sec: int = 180
) -> str:
    """
    Universally render an Instagram / TikTok 9:16 Reel.
    Guarantees strict 9:16 mobile canvas via setsar=1, flags=lanczos, pix_fmt yuv420p,
    AMD GPU hardware acceleration via h264_amf, and hang prevention via -shortest.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_video)), exist_ok=True)
    if not preview_mode and os.path.exists(output_video):
        try:
            os.remove(output_video)
        except Exception:
            pass

    with tempfile.TemporaryDirectory() as temp_dir:
        source_to_use = input_video
        sticker_path = resolve_sticker_path(sticker_path)

        # Check if input is a YouTube URL
        is_url = input_video.startswith("http://") or input_video.startswith("https://")
        if is_url:
            temp_dl = os.path.join(temp_dir, "temp_ytdlp_cut.mp4")
            st = start_time or 0.0
            dur = duration or 30.0
            download_youtube_section(input_video, st, dur, temp_dl)
            source_to_use = temp_dl
            start_time, duration = None, None

        # Handle multi-segment cuts
        if segments and len(segments) > 1:
            seg_files = []
            for idx, (s_start, s_dur) in enumerate(segments):
                seg_path = os.path.join(temp_dir, f"temp_seg_{idx}.mp4")
                cmd_cut = [
                    FFMPEG, "-y",
                    "-ss", str(s_start), "-t", str(s_dur),
                    "-i", source_to_use,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                    "-c:a", "aac", "-b:a", "192k",
                    seg_path
                ]
                subprocess.run(cmd_cut, check=True, capture_output=True)
                seg_files.append(seg_path)

            temp_concat = os.path.join(temp_dir, "temp_combined.mp4")
            concat_segments(seg_files, temp_concat, prefer_gpu=prefer_gpu)
            source_to_use = temp_concat
            start_time, duration = None, None

        # Build input args with hardware decode acceleration
        hw_args = get_hwaccel_args(prefer_gpu=prefer_gpu)
        input_args = [*hw_args]
        if start_time is not None:
            input_args.extend(["-ss", str(start_time)])
        if duration is not None:
            input_args.extend(["-t", str(duration)])
        input_args.extend(["-i", source_to_use])

        # Auto-generate inline subtitles if custom text was provided without an ASS file
        if not ass_subtitle_path and sub_text and sub_text.strip():
            auto_ass = os.path.join(temp_dir, "temp_inline_subs.ass")
            eff_dur = float(duration) if duration else 30.0
            clean_sub = sub_text.strip()
            events = [{"start": 0.0, "end": eff_dur, "text": clean_sub}]
            build_ass_script(
                events=events,
                out_path=auto_ass,
                margin_v=margin_v,
                anim_type=sub_anim,
                inject_emojis=inject_emojis,
                pacing_mode=pacing_mode
            )
            ass_subtitle_path = auto_ass

        # Windows safe path for subtitles in filtergraph
        safe_ass = ""
        if ass_subtitle_path and os.path.exists(ass_subtitle_path):
            safe_ass = os.path.abspath(ass_subtitle_path).replace("\\", "/").replace(":", "\\:")

        # Prepare SFX inputs if provided
        sfx_inputs = []
        if sfx_cues:
            for _, sfx_raw, _ in sfx_cues:
                sfx_file = resolve_sfx_path(sfx_raw)
                if not os.path.exists(sfx_file):
                    print(f"[Clipper Warning] SFX file not found: {sfx_file}")
                sfx_inputs.extend(["-i", sfx_file])

        extra_inputs = []
        encoder_name, encoder_args = get_best_encoder(prefer_gpu=prefer_gpu)
        video_codec_args = ["-c:v", encoder_name, *encoder_args]

        if layout == "center":
            # Direct 9:16 center crop with optional dynamic zoom & banner/sticker
            has_static_overlay = bool(top_header or (sticker_path and os.path.exists(sticker_path) and not sticker_time))
            has_timed_sticker = bool(sticker_path and os.path.exists(sticker_path) and sticker_time)

            fc_parts = []
            if zoom_window:
                z_st, z_en, z_crop = zoom_window
                tot_d = duration or z_en
                fc_parts.append(
                    f"[0:v]trim=0:{z_st},setpts=PTS-STARTPTS,crop=ih*9/16:ih:(iw-ow)/2:0,scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:flags=lanczos,setsar=1[v_pre];"
                    f"[0:v]trim={z_st}:{z_en},setpts=PTS-STARTPTS,crop={z_crop},scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:flags=lanczos,setsar=1[v_zoom];"
                )
                if z_en < tot_d:
                    fc_parts.append(
                        f"[0:v]trim={z_en}:{tot_d},setpts=PTS-STARTPTS,crop=ih*9/16:ih:(iw-ow)/2:0,scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:flags=lanczos,setsar=1[v_post];"
                        f"[v_pre][v_zoom][v_post]concat=n=3:v=1:a=0[v_base]"
                    )
                else:
                    fc_parts.append(f"[v_pre][v_zoom]concat=n=2:v=1:a=0[v_base]")
            else:
                fc_parts.append(f"[0:v]crop=ih*9/16:ih:(iw-ow)/2:0,scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:flags=lanczos,setsar=1[v_base]")

            curr_v = "[v_base]"
            next_in_idx = 1

            if has_static_overlay:
                template_png = os.path.join(temp_dir, "temp_center_template.png")
                create_banner_and_sticker_template(
                    out_path=template_png,
                    top_title=top_header,
                    banner_color=banner_color,
                    sticker_path=sticker_path if not sticker_time else None,
                    sticker_pos=sticker_pos,
                    main_border_box=None,
                    sec_border_box=None
                )
                extra_inputs.extend(["-loop", "1", "-i", template_png])
                template_in_idx = next_in_idx
                next_in_idx += 1
                fc_parts.append(f";{curr_v}[{template_in_idx}:v]overlay=0:0:shortest=1[v_template]")
                curr_v = "[v_template]"

            if has_timed_sticker:
                stk_w = sticker_pos[2] if (sticker_pos and len(sticker_pos) > 2) else 360
                stk_h = sticker_pos[3] if (sticker_pos and len(sticker_pos) > 3) else 360
                stk_x = sticker_pos[0] if sticker_pos else (CANVAS_WIDTH - stk_w) // 2
                stk_y = sticker_pos[1] if sticker_pos else sticker_pos_y

                stk_custom = os.path.join(temp_dir, "temp_center_sticker.png")
                create_rounded_sticker_image(sticker_path, stk_custom, size=(stk_w, stk_h))
                extra_inputs.extend(["-i", stk_custom])
                timed_in_idx = next_in_idx
                next_in_idx += 1
                o_start, o_end = sticker_time
                fc_parts.append(f";{curr_v}[{timed_in_idx}:v]overlay={stk_x}:{stk_y}:enable='between(t,{o_start},{o_end})'[v_pop]")
                curr_v = "[v_pop]"

            if progress_bar:
                eff_dur = float(duration) if duration else 30.0
                pb_col = "0xeaeae6@0.85" if (vibe and vibe.lower() in ("house_of_balloons", "hob", "trilogy") and progress_bar_color == "0xff5e00@1.0") else progress_bar_color
                fc_parts.append(f";{curr_v}{build_progress_bar_filter(eff_dur, height=8, color=pb_col)}[v_pb]")
                curr_v = "[v_pb]"

            if safe_ass:
                fc_parts.append(f";{curr_v}subtitles='{safe_ass}',setsar=1,fps=60[v_out]")
                map_v = "[v_out]"
            else:
                fc_parts.append(f";{curr_v}setsar=1,fps=60[v_out]")
                map_v = "[v_out]"

            if sfx_cues:
                a_parts = ["[0:a]volume=1.0[a0]"]
                mix_ins = ["[a0]"]
                sfx_base_idx = next_in_idx
                for idx, (cue_t, _, cue_vol) in enumerate(sfx_cues):
                    inp_i = sfx_base_idx + idx
                    cue_ms = int(cue_t * 1000)
                    a_parts.append(f"[{inp_i}:a]adelay={cue_ms}|{cue_ms},volume={cue_vol}[sfx_{idx}]")
                    mix_ins.append(f"[sfx_{idx}]")
                a_parts.append(f"{''.join(mix_ins)}amix=inputs={len(mix_ins)}:duration=first:normalize=0[a_out]")
                fc_parts.append(";" + ";".join(a_parts))
                map_a = "[a_out]"
            else:
                map_a = "0:a?"

            fc = "".join(fc_parts)
            cmd = [
                FFMPEG, "-y",
                *input_args,
                *extra_inputs,
                *sfx_inputs,
                "-filter_complex", fc,
                "-map", map_v, "-map", map_a,
                *video_codec_args,
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                output_video
            ]

        elif layout in ("ambient_card", "card"):
            # Mobile-optimized card layout: Proportional ambient blur background + content card
            has_static_overlay = bool(top_header or (sticker_path and os.path.exists(sticker_path) and not sticker_time))
            has_timed_sticker = bool(sticker_path and os.path.exists(sticker_path) and sticker_time)

            if content_box:
                cx, cy, cw, ch = content_box
                crop_expr = f"{cw}:{ch}:{cx}:{cy}"
                if card_size:
                    card_w, card_h = card_size
                else:
                    card_w = min(1040, CANVAS_WIDTH - 40)
                    card_h = int(ch * (card_w / cw))
            else:
                crop_expr = main_crop if main_crop != "640:480:320:160" else "840:660:495:120"
                if card_size:
                    card_w, card_h = card_size
                else:
                    card_w = 1040
                    card_h = 817

            if card_pos:
                card_x, card_y = card_pos
            else:
                card_x = (CANVAS_WIDTH - card_w) // 2
                card_y = main_pos[1] if main_pos != (140, 450) else 550

            card_box = (card_x, card_y, card_w, card_h)

            beat_data = None
            if beat_reactive:
                print("[Clipper] Analyzing audio beats for beat-reactive motion & lighting...")
                beat_data = analyze_audio_beats(source_to_use, start_time=start_time, duration=duration)
                print(f"[Clipper] Detected BPM: {beat_data['bpm']} ({len(beat_data['beats'])} beat hits)")

            has_floating_sticker = bool(beat_reactive and sticker_path and os.path.exists(sticker_path) and not sticker_time)

            template_png = os.path.join(temp_dir, "temp_ambient_card_template.png")
            create_ambient_card_template(
                out_path=template_png,
                top_title=top_header,
                banner_color=banner_color or ((18, 18, 22, 245) if (vibe and vibe.lower() in ("house_of_balloons", "hob", "trilogy")) else (245, 120, 20, 255)),
                card_box=card_box,
                sticker_path=None if (sticker_time or has_floating_sticker) else sticker_path,
                sticker_pos=sticker_pos
            )
            extra_inputs.extend(["-loop", "1", "-i", template_png])

            fg_chain = [f"[0:v]crop={crop_expr},scale={card_w}:{card_h}:flags=lanczos"]
            if beat_reactive and beat_data and beat_data["beats"]:
                fg_chain.append(build_beat_reactive_filter(card_w, card_h, beat_data["beats"], beat_data["bpm"]))
            elif punch_cues:
                fg_chain.append(build_punch_zoom_filter(card_w, card_h, punch_cues))

            if vibe:
                fg_vibe = build_vibe_filter(vibe, is_bg=False)
                if fg_vibe:
                    if beat_reactive and beat_data and beat_data["beats"] and "eq@hob" in fg_vibe:
                        sendcmd_path = os.path.join(temp_dir, "beat_sendcmd.txt")
                        build_beat_sendcmd_script(beat_data["beats"], sendcmd_path, target_filter="eq@hob")
                        safe_sendcmd = os.path.abspath(sendcmd_path).replace("\\", "/").replace(":", "\\:")
                        fg_chain.append(f"sendcmd=f='{safe_sendcmd}'")
                    fg_chain.append(fg_vibe)

            fg_chain.append("setsar=1[fg];")
            fg_filter = ",".join(fg_chain)

            bg_vibe = build_vibe_filter(vibe, is_bg=True) if vibe else ""
            bg_grade = bg_vibe if bg_vibe else f"drawbox=c=black@0.4:w={CANVAS_WIDTH}:h={CANVAS_HEIGHT}:t=fill"

            fc_parts = [
                f"[0:v]scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={CANVAS_WIDTH}:{CANVAS_HEIGHT},boxblur=28:5,{bg_grade},setsar=1[bg];",
                fg_filter,
                f"[bg][fg]overlay={card_x}:{card_y}[v_game];",
                f"[v_game][1:v]overlay=0:0:shortest=1[v_tmpl]"
            ]
            curr_v = "[v_tmpl]"
            next_in_idx = 2

            if has_floating_sticker:
                stk_w = sticker_pos[2] if (sticker_pos and len(sticker_pos) > 2) else 360
                stk_h = sticker_pos[3] if (sticker_pos and len(sticker_pos) > 3) else 360
                stk_x = sticker_pos[0] if sticker_pos else (CANVAS_WIDTH - stk_w) // 2
                stk_y = sticker_pos[1] if sticker_pos else sticker_pos_y

                stk_float_png = os.path.join(temp_dir, "temp_sticker_float.png")
                create_rounded_sticker_image(sticker_path, stk_float_png, size=(stk_w, stk_h))
                extra_inputs.extend(["-loop", "1", "-i", stk_float_png])
                float_in_idx = next_in_idx
                next_in_idx += 1

                if beat_data and beat_data["beats"]:
                    pulse_expr = build_beat_pulse_expr(beat_data["beats"], decay_sec=0.30)
                    sway_hz = (beat_data["bpm"] / 60.0) / (4.0 if beat_data["bpm"] > 105 else 2.0)
                    y_expr = f"{stk_y - 20}-14*({pulse_expr})-6*sin(2*PI*t*{sway_hz:.3f})"
                    fc_parts.append(f";{curr_v}[{float_in_idx}:v]overlay={stk_x - 20}:'{y_expr}':eval=frame:shortest=1[v_stk]")
                else:
                    fc_parts.append(f";{curr_v}[{float_in_idx}:v]overlay={stk_x - 20}:{stk_y - 20}:shortest=1[v_stk]")
                curr_v = "[v_stk]"

            if has_timed_sticker:
                stk_w = sticker_pos[2] if (sticker_pos and len(sticker_pos) > 2) else 360
                stk_h = sticker_pos[3] if (sticker_pos and len(sticker_pos) > 3) else 360
                stk_x = sticker_pos[0] if sticker_pos else (CANVAS_WIDTH - stk_w) // 2
                stk_y = sticker_pos[1] if sticker_pos else sticker_pos_y

                stk_custom = os.path.join(temp_dir, "temp_sticker_custom.png")
                create_rounded_sticker_image(sticker_path, stk_custom, size=(stk_w, stk_h))
                extra_inputs.extend(["-i", stk_custom])
                timed_in_idx = next_in_idx
                next_in_idx += 1
                o_start, o_end = sticker_time
                fc_parts.append(f";{curr_v}[{timed_in_idx}:v]overlay={stk_x}:{stk_y}:enable='between(t,{o_start},{o_end})'[v_pop]")
                curr_v = "[v_pop]"

            if progress_bar:
                eff_dur = float(duration) if duration else 30.0
                pb_col = "0xeaeae6@0.85" if (vibe and vibe.lower() in ("house_of_balloons", "hob", "trilogy") and progress_bar_color == "0xff5e00@1.0") else progress_bar_color
                fc_parts.append(f";{curr_v}{build_progress_bar_filter(eff_dur, height=8, color=pb_col)}[v_pb]")
                curr_v = "[v_pb]"

            if safe_ass:
                fc_parts.append(f";{curr_v}subtitles='{safe_ass}',setsar=1,fps=60[v_out]")
                map_v = "[v_out]"
            else:
                fc_parts.append(f";{curr_v}setsar=1,fps=60[v_out]")
                map_v = "[v_out]"

            if sfx_cues:
                a_parts = ["[0:a]volume=1.0[a0]"]
                mix_ins = ["[a0]"]
                sfx_base_idx = next_in_idx
                for idx, (cue_t, _, cue_vol) in enumerate(sfx_cues):
                    inp_i = sfx_base_idx + idx
                    cue_ms = int(cue_t * 1000)
                    a_parts.append(f"[{inp_i}:a]adelay={cue_ms}|{cue_ms},volume={cue_vol}[sfx_{idx}]")
                    mix_ins.append(f"[sfx_{idx}]")
                a_parts.append(f"{''.join(mix_ins)}amix=inputs={len(mix_ins)}:duration=first:normalize=0[a_out]")
                fc_parts.append(";" + ";".join(a_parts))
                map_a = "[a_out]"
            else:
                map_a = "0:a?"

            fc = "".join(fc_parts)
            fc_script_path = os.path.join(temp_dir, "filter_complex.txt")
            with open(fc_script_path, "w", encoding="utf-8") as f_fc:
                f_fc.write(fc)

            cmd = [
                FFMPEG, "-y",
                *input_args,
                *extra_inputs,
                *sfx_inputs,
                "-/filter_complex", fc_script_path,
                "-map", map_v, "-map", map_a,
                *video_codec_args,
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                output_video
            ]

        elif layout == "ambient":
            has_header_or_sticker = bool(top_header or (sticker_path and os.path.exists(sticker_path)))
            fg_w = 1000
            fg_scale = main_scale if main_scale != "800:600" else f"{fg_w}:-1"
            fg_pos_y = main_pos[1] if main_pos != (140, 450) else 500

            if has_header_or_sticker:
                template_png = os.path.join(temp_dir, "temp_ambient_template.png")
                fg_h = int(fg_w * 720 / 1560)
                create_banner_and_sticker_template(
                    out_path=template_png,
                    top_title=top_header,
                    banner_color=banner_color,
                    sticker_path=sticker_path if not sticker_time else None,
                    main_border_box=((CANVAS_WIDTH - fg_w) // 2, fg_pos_y, fg_w, fg_h),
                    sec_border_box=None
                )
                extra_inputs = ["-loop", "1", "-i", template_png]
                fc = (
                    f"[0:v]scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=increase,"
                    f"crop={CANVAS_WIDTH}:{CANVAS_HEIGHT},boxblur=20:4,eq=brightness=-0.1:contrast=1.05,setsar=1[bg];"
                    f"[0:v]scale={fg_scale}:flags=lanczos,setsar=1[fg];"
                    f"[bg][fg]overlay=(W-w)/2:{fg_pos_y}[v_tmp];"
                    f"[v_tmp][1:v]overlay=0:0:shortest=1[v_comp]"
                )
            else:
                fc = (
                    f"[0:v]scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=increase,"
                    f"crop={CANVAS_WIDTH}:{CANVAS_HEIGHT},boxblur=20:4,eq=brightness=-0.1:contrast=1.05,setsar=1[bg];"
                    f"[0:v]scale={CANVAS_WIDTH}:-1:flags=lanczos,setsar=1[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v_comp]"
                )

            if safe_ass:
                fc += f";[v_comp]subtitles='{safe_ass}',setsar=1,fps=60[v_out]"
                map_v = "[v_out]"
            else:
                fc += f";[v_comp]setsar=1,fps=60[v_out]"
                map_v = "[v_comp]"

            if sfx_cues:
                a_parts = ["[0:a]volume=1.0[a0]"]
                mix_ins = ["[a0]"]
                sfx_base_idx = 1 + len(extra_inputs)
                for idx, (cue_t, _, cue_vol) in enumerate(sfx_cues):
                    inp_i = sfx_base_idx + idx
                    cue_ms = int(cue_t * 1000)
                    a_parts.append(f"[{inp_i}:a]adelay={cue_ms}|{cue_ms},volume={cue_vol}[sfx_{idx}]")
                    mix_ins.append(f"[sfx_{idx}]")
                a_parts.append(f"{''.join(mix_ins)}amix=inputs={len(mix_ins)}:duration=first:normalize=0[a_out]")
                fc += ";" + ";".join(a_parts)
                map_a = "[a_out]"
            else:
                map_a = "0:a?"

            cmd = [
                FFMPEG, "-y",
                *input_args,
                *extra_inputs,
                *sfx_inputs,
                "-filter_complex", fc,
                "-map", map_v, "-map", map_a,
                *video_codec_args,
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                output_video
            ]

        elif layout == "split":
            template_png = os.path.join(temp_dir, "temp_overlay_template.png")
            create_banner_and_sticker_template(
                out_path=template_png,
                top_title=top_header,
                banner_color=banner_color,
                sticker_path=sticker_path if not sticker_time else None,
                main_border_box=(main_pos[0], main_pos[1], int(main_scale.split(':')[0]), int(main_scale.split(':')[1])),
                sec_border_box=sec_bg_box
            )
            extra_inputs = ["-loop", "1", "-i", template_png]

            fc_parts = [
                f"[0:v]scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={CANVAS_WIDTH}:{CANVAS_HEIGHT},boxblur=20:4,eq=brightness=-0.1:contrast=1.05,setsar=1[bg];",
                f"[0:v]crop={main_crop},scale={main_scale}:flags=lanczos,setsar=1[main];",
                f"[0:v]crop={sec_crop},scale={sec_scale}:flags=lanczos,setsar=1[sec];",
                f"[bg][main]overlay={main_pos[0]}:{main_pos[1]}[tmp1];",
                f"[tmp1]drawbox=x={sec_bg_box[0]}:y={sec_bg_box[1]}:w={sec_bg_box[2]}:h={sec_bg_box[3]}:color=0x2B2D31@1.0:t=fill[tmp_box];",
                f"[tmp_box][sec]overlay={sec_pos[0]}:{sec_pos[1]}[tmp2];",
                f"[tmp2][1:v]overlay=0:0:shortest=1[v_comp]"
            ]
            curr_split_v = "[v_comp]"
            if progress_bar:
                eff_dur = float(duration) if duration else 30.0
                fc_parts.append(f";{curr_split_v}{build_progress_bar_filter(eff_dur, height=8, color=progress_bar_color)}[v_pb]")
                curr_split_v = "[v_pb]"

            if safe_ass:
                fc_parts.append(f";{curr_split_v}subtitles='{safe_ass}',setsar=1,fps=60[v_out]")
                map_v = "[v_out]"
            else:
                fc_parts.append(f";{curr_split_v}setsar=1,fps=60[v_out]")
                map_v = "[v_out]"

            fc = "".join(fc_parts)
            cmd = [
                FFMPEG, "-y",
                *input_args,
                *extra_inputs,
                "-filter_complex", fc,
                "-map", map_v, "-map", "0:a?",
                *video_codec_args,
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                output_video
            ]

        elif layout in ("discord_game", "discord_split"):
            template_png = os.path.join(temp_dir, "temp_discord_game_template.png")
            g_crop = main_crop if main_crop != "640:480:320:160" else "1920:1080:0:60"
            g_scale = main_scale if main_scale != "800:600" else "960:540"
            g_pos = main_pos if main_pos != (140, 450) else (60, 130)

            d_crop = sec_crop if sec_crop != "230:250:0:15" else "360:390:15:30"
            d_scale = sec_scale if sec_scale != "440:480" else "440:476"
            d_pos = sec_pos if sec_pos != (320, 1080) else (320, 710)
            d_bg = sec_bg_box if sec_bg_box != (305, 1065, 470, 510) else (305, 695, 470, 506)

            create_discord_game_template(
                out_path=template_png,
                game_box=(g_pos[0], g_pos[1], int(g_scale.split(':')[0]), int(g_scale.split(':')[1])),
                discord_box=d_bg
            )
            extra_inputs = ["-loop", "1", "-i", template_png]

            fc_parts = [
                f"[0:v]scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={CANVAS_WIDTH}:{CANVAS_HEIGHT},boxblur=20:4,eq=brightness=-0.1:contrast=1.05,setsar=1[bg];",
                f"[0:v]crop={g_crop},scale={g_scale}:flags=lanczos,setsar=1[main];",
                f"[0:v]crop={d_crop},scale={d_scale}:flags=lanczos,setsar=1[disc];",
                f"[bg][main]overlay={g_pos[0]}:{g_pos[1]}[tmp1];",
                f"[tmp1]drawbox=x={d_bg[0]}:y={d_bg[1]}:w={d_bg[2]}:h={d_bg[3]}:color=0x2B2D31@1.0:t=fill[tmp_box];",
                f"[tmp_box][disc]overlay={d_pos[0]}:{d_pos[1]}[tmp2];",
                f"[tmp2][1:v]overlay=0:0:shortest=1[v_comp]"
            ]
            curr_split_v = "[v_comp]"
            if progress_bar:
                eff_dur = float(duration) if duration else 30.0
                fc_parts.append(f";{curr_split_v}{build_progress_bar_filter(eff_dur, height=8, color=progress_bar_color)}[v_pb]")
                curr_split_v = "[v_pb]"

            if safe_ass:
                fc_parts.append(f";{curr_split_v}subtitles='{safe_ass}',setsar=1,fps=60[v_out]")
                map_v = "[v_out]"
            else:
                fc_parts.append(f";{curr_split_v}setsar=1,fps=60[v_out]")
                map_v = "[v_out]"

            fc = "".join(fc_parts)
            cmd = [
                FFMPEG, "-y",
                *input_args,
                *extra_inputs,
                "-filter_complex", fc,
                "-map", map_v, "-map", "0:a?",
                *video_codec_args,
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                output_video
            ]

        else:
            raise ValueError(f"Unknown layout: {layout}")

        # If preview mode, extract snapshot frames instead of rendering full video!
        if preview_mode:
            preview_dir = os.path.dirname(os.path.abspath(output_video))
            base_name = os.path.splitext(os.path.basename(output_video))[0]
            dur_total = duration or 30.0
            times = preview_times or [max(0.5, dur_total * 0.15), dur_total * 0.5, max(1.0, dur_total * 0.85)]
            saved_previews = []
            print(f"[Clipper Preview] Generating {len(times)} snapshot previews for {base_name}...")
            # Strip audio filter complex branches for pure visual frame extraction
            vf_clean = ";".join([part for part in fc.split(";") if not (":a" in part or "[a" in part or "amix" in part or "adelay" in part)])
            vf_script_path = os.path.join(temp_dir, "preview_fc.txt")
            with open(vf_script_path, "w", encoding="utf-8") as f_vf:
                f_vf.write(vf_clean)
            for idx, pt in enumerate(times):
                prev_img = os.path.join(preview_dir, f"{base_name}_preview_{idx+1}.jpg")
                seek_t = (start_time or 0.0) + pt
                p_cmd = [
                    FFMPEG, "-y",
                    "-ss", str(seek_t),
                    "-i", source_to_use,
                    *extra_inputs,
                    "-/filter_complex", vf_script_path,
                    "-map", map_v,
                    "-vframes", "1",
                    prev_img
                ]
                p_res = subprocess.run(p_cmd, capture_output=True, text=True, timeout=15)
                if p_res.returncode == 0 and os.path.exists(prev_img):
                    saved_previews.append(prev_img)
                    print(f"  [+] Preview #{idx+1} at {pt:.1f}s: {prev_img}")
                else:
                    print(f"  [-] Failed preview at {pt:.1f}s: {p_res.stderr[-200:]}")
            return saved_previews

        print(f"[Clipper] Executing FFmpeg ({layout} mode with encoder {encoder_name})...")
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        if res.returncode != 0:
            print(f"[Clipper Error] FFmpeg failed:\n{res.stderr}")
            raise RuntimeError(f"FFmpeg error: {res.stderr}")

    size_mb = os.path.getsize(output_video) / (1024 * 1024)
    print(f"[Clipper Success] Generated {output_video} ({size_mb:.2f} MB)")
    return output_video
