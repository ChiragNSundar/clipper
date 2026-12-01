"""
Visual Effects & Dynamic Filtergraph Generator for Universal Clipper.
Provides:
- Keyframe Punch-Zoom filter expression generator for dramatic 1.25x zooms
- Audio beat / bass onset analyzer (NumPy FFT) and beat-reactive motion filters
- House of Balloons (silver-halide B&W noir + film grain + vignette) post-processing
- Animated Reel Progress Bar filter generator (drawbox with t/duration expression)
"""

import subprocess
from typing import List, Tuple, Optional, Dict
import numpy as np
from .config import FFMPEG


def analyze_audio_beats(
    video_path: str,
    start_time: Optional[float] = None,
    duration: Optional[float] = None,
    min_gap_sec: float = 0.36,
    max_beats: int = 55
) -> Dict:
    """
    Extract mono 16kHz PCM audio via FFmpeg pipe and detect bass/snare beat onsets + BPM.
    Returns: {"bpm": float, "beats": [(t_sec, strength), ...]}
    """
    cmd = [FFMPEG, "-y"]
    if start_time is not None:
        cmd.extend(["-ss", str(start_time)])
    if duration is not None:
        cmd.extend(["-t", str(duration)])
    cmd.extend([
        "-i", video_path,
        "-vn", "-ac", "1", "-ar", "16000",
        "-f", "s16le", "pipe:1"
    ])
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    raw = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0

    if len(raw) < 2048:
        return {"bpm": 120.0, "beats": []}

    sr = 16000
    hop_sec = 0.02
    hop = int(sr * hop_sec)
    nfft = 1024
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    bass_mask = (freqs >= 30) & (freqs <= 190)
    mid_mask = (freqs >= 190) & (freqs <= 2800)
    window = np.hanning(nfft)

    bass_env = []
    mid_env = []
    for i in range(0, len(raw) - nfft, hop):
        spec = np.abs(np.fft.rfft(raw[i:i + nfft] * window))
        bass_env.append(float(np.sqrt(np.mean(spec[bass_mask] ** 2))))
        mid_env.append(float(np.sqrt(np.mean(spec[mid_mask] ** 2))))

    bass_arr = np.array(bass_env, dtype=np.float32)
    mid_arr = np.array(mid_env, dtype=np.float32)

    # Combine bass (70%) + snare/vocal punch (30%) for onset flux
    combined = 0.7 * (bass_arr / (np.max(bass_arr) + 1e-6)) + 0.3 * (mid_arr / (np.max(mid_arr) + 1e-6))
    diff = np.maximum(0.0, np.diff(combined))
    if len(diff) == 0:
        return {"bpm": 120.0, "beats": []}

    thr = float(np.percentile(diff, 80))
    candidates = []
    last_t = -min_gap_sec
    for idx, d in enumerate(diff):
        t = idx * hop_sec
        if d > thr and (t - last_t) >= min_gap_sec:
            strength = float(min(1.0, max(0.25, combined[idx + 1] * 1.15)))
            candidates.append((round(t, 2), round(strength, 2)))
            last_t = t

    # Estimate BPM from inter-beat intervals
    bpm = 120.0
    if len(candidates) >= 4:
        intervals = np.diff([b[0] for b in candidates])
        valid = intervals[(intervals >= 0.35) & (intervals <= 1.2)]
        if len(valid) >= 2:
            med_dt = float(np.median(valid))
            if med_dt > 0:
                bpm = round(60.0 / med_dt, 1)

    # Keep up to max_beats strongest hits, sorted chronologically
    if len(candidates) > max_beats:
        top = sorted(candidates, key=lambda x: x[1], reverse=True)[:max_beats]
        candidates = sorted(top, key=lambda x: x[0])

    return {"bpm": bpm, "beats": candidates}


def build_beat_pulse_expr(
    beat_peaks: List[Tuple[float, float]],
    decay_sec: float = 0.30
) -> str:
    """
    Build a flat additive FFmpeg expression evaluating to ~0.0..1.0 on each beat hit.
    """
    if not beat_peaks:
        return "0"
    terms = []
    for bt, strength in beat_peaks:
        end_t = bt + decay_sec
        terms.append(f"{strength:.2f}*between(t,{bt:.2f},{end_t:.2f})*(1-(t-{bt:.2f})/{decay_sec:.2f})")
    return "+".join(terms)


def build_beat_reactive_filter(
    card_w: int,
    card_h: int,
    beat_peaks: List[Tuple[float, float]],
    bpm: float = 120.0,
    zoom_base: float = 1.07,
    zoom_amp: float = 0.13
) -> str:
    """
    Build an audio-reactive scale + dynamic crop filter so the video card
    grooves smoothly at the track BPM and punches/sways on every bass hit.
    """
    # Use half-time sway for hypnotic smooth feel on fast BPMs (e.g. > 105 BPM)
    sway_hz = (bpm / 60.0) / (4.0 if bpm > 105 else 2.0)
    pulse = build_beat_pulse_expr(beat_peaks, decay_sec=0.30)

    zoom_expr = f"{zoom_base:.3f}+0.022*sin(2*PI*t*{sway_hz:.3f})+{zoom_amp:.3f}*({pulse})"
    scale_part = (
        f"scale=w='max({card_w},trunc({card_w}*({zoom_expr})/2)*2)'"
        f":h='max({card_h},trunc({card_h}*({zoom_expr})/2)*2)':eval=frame"
    )
    # Safe overscan camera float synced to beat phase
    crop_part = (
        f"crop=w={card_w}:h={card_h}"
        f":x='clip((iw-ow)/2+((iw-ow)*0.36)*sin(2*PI*t*{sway_hz:.3f}),0,iw-ow)'"
        f":y='clip((ih-oh)/2+((ih-oh)*0.36)*cos(2*PI*t*{sway_hz*2:.3f}),0,ih-oh)'"
    )
    return f"{scale_part},{crop_part}"


def build_beat_sendcmd_script(
    beat_peaks: List[Tuple[float, float]],
    out_path: str,
    target_filter: str = "eq@hob",
    base_contrast: float = 1.24,
    base_brightness: float = -0.04,
    min_strength: float = 0.45
) -> str:
    """
    Write an FFmpeg sendcmd timeline script that pulses contrast/brightness
    on strong bass drops for atmospheric House of Balloons halation flashes.
    """
    lines = []
    # Filter peaks with sufficient spacing (>= 0.4s) so enter/leave pairs never collide
    strong = [b for b in beat_peaks if b[1] >= min_strength]
    filtered = []
    for bt, st in strong:
        if not filtered or (bt - filtered[-1][0]) >= 0.40:
            filtered.append((bt, st))

    for bt, st in filtered:
        b_flash = min(0.06, base_brightness + 0.08 * st)
        c_flash = min(1.38, base_contrast + 0.12 * st)
        end_t = bt + 0.10
        lines.append(f"{bt:.3f} {target_filter} brightness {b_flash:.3f};")
        lines.append(f"{bt:.3f} {target_filter} contrast {c_flash:.3f};")
        lines.append(f"{end_t:.3f} {target_filter} brightness {base_brightness:.3f};")
        lines.append(f"{end_t:.3f} {target_filter} contrast {base_contrast:.3f};")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def build_vibe_filter(vibe: Optional[str], is_bg: bool = False) -> str:
    """
    Return color-grading and texture filter chain for named aesthetic vibes.
    Currently supports: 'house_of_balloons' / 'hob'.
    """
    if not vibe:
        return ""
    key = vibe.strip().lower().replace("-", "_").replace(" ", "_")
    if key in ("house_of_balloons", "hob", "trilogy"):
        if is_bg:
            # Deep silver-noir monochrome ambient blur + dark vignette
            return "hue=s=0,eq=contrast=1.20:brightness=-0.14:gamma=0.86,vignette=PI/3.5"
        # Foreground: high-contrast 35mm silver-halide B&W + film grain + atmospheric vignette
        return "hue=s=0,eq@hob=contrast=1.24:brightness=-0.04:gamma=0.90,noise=alls=4:allf=u,vignette=PI/4"
    return ""


def build_punch_zoom_filter(
    base_w: int,
    base_h: int,
    punch_cues: List[Tuple[float, float, float]]
) -> str:
    """
    Build an FFmpeg video filter expression that punches in (zooms) during given timestamp windows.
    punch_cues: list of (start_time, end_time, zoom_factor) e.g. [(12.5, 14.0, 1.25)]
    """
    if not punch_cues:
        return f"scale={base_w}:{base_h}"

    expr = "1.0"
    for start, end, factor in reversed(punch_cues):
        expr = f"if(between(t,{start:.2f},{end:.2f}),{factor:.2f},{expr})"

    filter_str = (
        f"scale=w='max({base_w},trunc({base_w}*{expr}/2)*2)':h='max({base_h},trunc({base_h}*{expr}/2)*2)':eval=frame,"
        f"crop=w={base_w}:h={base_h}:x='(iw-ow)/2':y='(ih-oh)/2'"
    )
    return filter_str


def build_progress_bar_filter(
    duration: float,
    height: int = 8,
    color: str = "0xff5e00@1.0"
) -> str:
    """
    Build an animated horizontal progress bar filter along the bottom of the video.
    Evaluates t / duration dynamically on every frame.
    """
    dur = max(0.5, float(duration))
    return (
        f"drawbox=x=0:y=ih-{height}:"
        f"w='iw*min(1.0,t/{dur:.2f})':"
        f"h={height}:color={color}:t=fill"
    )
