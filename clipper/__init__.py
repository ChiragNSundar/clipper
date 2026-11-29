"""
Universal Clipper Engine for Instagram Reels & TikTok Shorts.
Built with regional slang accuracy, acoustic micro-chunking, and hang-proof FFmpeg pipelines.
"""

from .config import (
    FFMPEG, FFPROBE, CANVAS_WIDTH, CANVAS_HEIGHT, CENSOR_DICT, SLANG_CORRECTIONS,
    is_amf_available, get_best_encoder, resolve_sfx_path, resolve_sticker_path
)
from .subtitles import build_ass_script, censor_text, correct_slang
from .transcribe import extract_audio, transcribe_audio
from .layouts import (
    create_banner_and_sticker_template,
    create_ambient_card_template,
    create_rounded_sticker_image
)
from .engine import render_reel, probe_video

__all__ = [
    "FFMPEG",
    "FFPROBE",
    "CANVAS_WIDTH",
    "CANVAS_HEIGHT",
    "CENSOR_DICT",
    "SLANG_CORRECTIONS",
    "is_amf_available",
    "get_best_encoder",
    "resolve_sfx_path",
    "resolve_sticker_path",
    "build_ass_script",
    "censor_text",
    "correct_slang",
    "extract_audio",
    "transcribe_audio",
    "create_banner_and_sticker_template",
    "create_ambient_card_template",
    "create_rounded_sticker_image",
    "render_reel",
    "probe_video"
]
