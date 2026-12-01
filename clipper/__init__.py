"""
Universal Clipper Engine for Instagram Reels & TikTok Shorts.
Built with regional slang accuracy, acoustic micro-chunking, and hang-proof FFmpeg pipelines.
"""

from .config import (
    FFMPEG, FFPROBE, CANVAS_WIDTH, CANVAS_HEIGHT, CENSOR_DICT, SLANG_CORRECTIONS,
    is_amf_available, get_best_encoder, resolve_sfx_path, resolve_sticker_path
)
from .subtitles import build_ass_script, censor_text, correct_slang, extract_censor_bleep_cues, get_animation_tags
from .transcribe import extract_audio, transcribe_audio
from .emojis import KEYWORD_EMOJI_MAP, find_keyword_emoji, build_kinetic_ass_dialogues
from .effects import (
    build_punch_zoom_filter,
    build_progress_bar_filter,
    analyze_audio_beats,
    build_beat_reactive_filter,
    build_vibe_filter
)
from .layouts import (
    create_banner_and_sticker_template,
    create_ambient_card_template,
    create_rounded_sticker_image,
    create_discord_game_template,
    detect_discord_speaker_crop,
    auto_detect_discord_crop_from_video
)
from .engine import render_reel, probe_video
from .ui import run_ui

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
    "extract_censor_bleep_cues",
    "get_animation_tags",
    "extract_audio",
    "transcribe_audio",
    "create_banner_and_sticker_template",
    "create_ambient_card_template",
    "create_rounded_sticker_image",
    "render_reel",
    "probe_video",
    "KEYWORD_EMOJI_MAP",
    "find_keyword_emoji",
    "build_kinetic_ass_dialogues",
    "build_punch_zoom_filter",
    "build_progress_bar_filter",
    "run_ui"
]
