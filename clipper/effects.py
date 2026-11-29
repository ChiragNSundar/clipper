"""
Visual Effects & Dynamic Filtergraph Generator for Universal Clipper.
Provides:
- Keyframe Punch-Zoom filter expression generator for dramatic 1.25x zooms
- Animated Reel Progress Bar filter generator (drawbox with t/duration expression)
- Audio ducking and filtergraph utilities
"""

from typing import List, Tuple, Optional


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

    # Build nested between(t, s, e) condition for zoom factor
    # e.g. if(between(t, 12.5, 14.0), 1.25, if(between(t, 20.0, 21.5), 1.25, 1.0))
    expr = "1.0"
    for start, end, factor in reversed(punch_cues):
        expr = f"if(between(t,{start:.2f},{end:.2f}),{factor:.2f},{expr})"

    # Scale dynamically then center crop back to base_w x base_h
    # Notice: we ensure dimensions never drop below base_w/base_h and round to even for H.264
    filter_str = (
        f"scale=w='max({base_w},trunc({base_w}*{expr}/2)*2)':h='max({base_h},trunc({base_h}*{expr}/2)*2)':eval=frame,"
        f"crop=w={base_w}:h={base_h}:x='(iw-ow)/2':y='(ih-oh)/2'"
    )
    return filter_str


def build_progress_bar_filter(
    duration: float,
    height: int = 8,
    color: str = "0xff5e00@1.0"  # Flame orange
) -> str:
    """
    Build an animated horizontal progress bar filter along the bottom of the video.
    Evaluates t / duration dynamically on every frame.
    """
    dur = max(0.5, float(duration))
    # FFmpeg drawbox with dynamic width based on time
    # min(1, t / dur) prevents overflow beyond canvas width
    return (
        f"drawbox=x=0:y=ih-{height}:"
        f"w='iw*min(1.0,t/{dur:.2f})':"
        f"h={height}:color={color}:t=fill"
    )
