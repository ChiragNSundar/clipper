import re
from .config import (
    COLOR_WHITE, COLOR_YELLOW_POP, COLOR_BLACK_OUTLINE, COLOR_SHADOW,
    DEFAULT_FONT, EMOJI_FONT, DEFAULT_FONT_SIZE, DEFAULT_OUTLINE,
    DEFAULT_SHADOW, CENSOR_DICT, SLANG_CORRECTIONS
)
from .emojis import build_kinetic_ass_dialogues, find_keyword_emoji

COLOR_ALERT_RED = "&H000022FF&"

EMOJI_REGEX = re.compile(
    r"[\U00010000-\U0010ffff]|[\u2600-\u27ff]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]"
)

def censor_text(text: str, highlight_red: bool = False) -> str:
    """Mask vulgarity with first letter, last letter, and asterisks."""
    words = text.split()
    censored = []
    for w in words:
        clean = w.strip(".,?!\"'():;~[]")
        upper = clean.upper()
        if upper in CENSOR_DICT:
            masked = w.replace(clean, CENSOR_DICT[upper])
            if highlight_red:
                masked = f"{{\\c{COLOR_ALERT_RED}\\b1}}{masked}{{\\c{COLOR_WHITE}\\b0}}"
            censored.append(masked)
        else:
            censored.append(w)
    return " ".join(censored)

def extract_censor_bleep_cues(events: list, default_vol: float = 0.5) -> list:
    """Scan transcript events for vulgarity and return (timestamp, 'bleep', volume) SFX cues."""
    cues = []
    for ev in events:
        if isinstance(ev, dict):
            start = ev["start"]
            text = ev["text"]
        else:
            start = ev[0]
            text = ev[2]
        words = text.split()
        for w in words:
            clean = w.strip(".,?!\"'():;~[]").upper()
            if clean in CENSOR_DICT:
                cues.append((float(start), "bleep", float(default_vol)))
                break
    return cues

def get_animation_tags(anim_type: str = "pop", is_punchline: bool = False) -> str:
    """Return ASS animation override tags for dynamic kinetic subtitle entry."""
    if is_punchline:
        # Punchline shake + scale bounce
        return r"{\t(0,50,\fscx130\fscy130\frz4)\t(50,100,\frz-4)\t(100,150,\frz2)\t(150,200,\frz0\fscx100\fscy100)}"
    if anim_type == "pop":
        # Rapid kinetic scale pop
        return r"{\t(0,60,\fscx125\fscy125)\t(60,140,\fscx100\fscy100)}"
    elif anim_type == "bounce":
        # Elastic rubber-band bounce
        return r"{\t(0,70,\fscx135\fscy135)\t(70,130,\fscx92\fscy92)\t(130,190,\fscx100\fscy100)}"
    elif anim_type == "shake":
        # High energy screen-shake wobble
        return r"{\t(0,40,\frz3)\t(40,80,\frz-3)\t(80,120,\frz2)\t(120,160,\frz-2)\t(160,200,\frz0)}"
    return ""

def correct_slang(text: str) -> str:
    """Apply regional and gaming slang phonetic corrections."""
    lower_text = text.lower()
    for bad, good in SLANG_CORRECTIONS.items():
        if bad in lower_text:
            # Case-insensitive replacement preserving casing if possible
            pattern = re.compile(re.escape(bad), re.IGNORECASE)
            text = pattern.sub(good, text)
    return text

def format_emoji_text(text: str) -> str:
    """Wrap emojis with fallback Segoe UI Emoji font tags for ASS."""
    def replace_emoji(match):
        emoji_char = match.group(0)
        return f"{{\\fn{EMOJI_FONT}}}{emoji_char}{{\\fn{DEFAULT_FONT}}}"
    return EMOJI_REGEX.sub(replace_emoji, text)

def format_timestamp(seconds: float) -> str:
    """Format seconds into ASS timestamp H:MM:SS.cs"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def build_ass_script(
    events: list,
    out_path: str,
    margin_v: int = 260,
    font_size: int = DEFAULT_FONT_SIZE,
    anim_type: str = "pop",
    highlight_censored: bool = False,
    inject_emojis: bool = False,
    pacing_mode: str = "phrases",
    top_caption: str = None,
    top_caption_duration: float = 60.0,
    top_caption_margin_v: int = 105
) -> str:
    """
    Build a complete ASS subtitle file with dynamic kinetic animations.
    Supports kinetic pop, bounce, screen-shake punchlines, constant top caption, and emoji fallbacks.
    """
    header = f"""[Script Info]
Title: Universal Reel Subtitles
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.601
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{DEFAULT_FONT},{font_size},{COLOR_WHITE},&H000000FF,{COLOR_BLACK_OUTLINE},{COLOR_SHADOW},-1,0,0,0,100,100,0,0,1,{DEFAULT_OUTLINE},{DEFAULT_SHADOW},2,40,40,{margin_v},1
Style: Punchline,{DEFAULT_FONT},{font_size + 8},{COLOR_YELLOW_POP},&H000000FF,{COLOR_BLACK_OUTLINE},{COLOR_SHADOW},-1,0,0,0,100,100,0,0,1,{DEFAULT_OUTLINE + 1},{DEFAULT_SHADOW + 1},2,40,40,{margin_v},1
Style: Accent,{DEFAULT_FONT},{font_size + 12},&H0014B4FF,&H000000FF,{COLOR_BLACK_OUTLINE},{COLOR_SHADOW},-1,0,0,0,100,100,0,0,1,{DEFAULT_OUTLINE + 2},{DEFAULT_SHADOW + 2},2,40,40,{margin_v},1
Style: TopCaption,{DEFAULT_FONT},{font_size + 8},{COLOR_WHITE},&H000000FF,{COLOR_BLACK_OUTLINE},{COLOR_SHADOW},-1,0,0,0,100,100,0,0,1,{DEFAULT_OUTLINE + 1},{DEFAULT_SHADOW + 1},8,40,40,{top_caption_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    if inject_emojis or anim_type in ("hormozi", "mrbeast") or pacing_mode == "single_word":
        dialogue_lines = build_kinetic_ass_dialogues(
            events,
            anim_style=anim_type,
            inject_emojis=inject_emojis,
            pacing_mode=pacing_mode,
            margin_v=margin_v
        )
    else:
        dialogue_lines = []
        for ev in events:
            style_name = "Default"
            if isinstance(ev, dict):
                start = ev["start"]
                end = ev["end"]
                text = ev["text"]
                highlight = ev.get("highlight", None)
                style_name = ev.get("style", "Default")
                ev_anim = ev.get("anim", anim_type)
            else:
                start, end, text = ev[0], ev[1], ev[2]
                highlight = None
                ev_anim = anim_type
                if len(ev) > 3:
                    style_name = ev[3]

            text = censor_text(text, highlight_red=highlight_censored)
            text = correct_slang(text)

            anim_prefix = get_animation_tags(ev_anim, is_punchline=(style_name == "Punchline"))

            # Handle active word pop highlight if specified
            if highlight:
                words = text.split()
                formatted_words = []
                for w in words:
                    if highlight.upper() in w.upper():
                        formatted_words.append(f"{{\\fscx120\\fscy120\\c{COLOR_YELLOW_POP}}}{w}{{\\fscx100\\fscy100\\c{COLOR_WHITE}}}")
                    else:
                        formatted_words.append(w)
                body = anim_prefix + " ".join(formatted_words)
            else:
                if "\\c&H" not in text and "\\fscx" not in text:
                    body = f"{anim_prefix}{{\\c{COLOR_YELLOW_POP}}}{text}{{\\c{COLOR_WHITE}}}"
                else:
                    body = f"{anim_prefix}{text}"

            body = format_emoji_text(body)
            start_ts = format_timestamp(start)
            end_ts = format_timestamp(end)
            dialogue_lines.append(f"Dialogue: 0,{start_ts},{end_ts},{style_name},,0,0,{margin_v},,{body}")

    if top_caption:
        top_body = format_emoji_text(top_caption)
        top_end = format_timestamp(top_caption_duration)
        dialogue_lines.insert(0, f"Dialogue: 1,0:00:00.00,{top_end},TopCaption,,0,0,{top_caption_margin_v},,{top_body}")

    full_content = header + "\n".join(dialogue_lines) + "\n"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(full_content)

    return out_path
