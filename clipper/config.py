import os
import shutil
import subprocess

# FFmpeg Configuration
GYAN_FFMPEG_DIR = r"C:\Users\Chirag\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin"
if os.path.exists(GYAN_FFMPEG_DIR):
    os.environ["PATH"] = GYAN_FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

FFMPEG = os.path.join(GYAN_FFMPEG_DIR, "ffmpeg.exe") if os.path.exists(GYAN_FFMPEG_DIR) else (shutil.which("ffmpeg") or "ffmpeg")
FFPROBE = os.path.join(GYAN_FFMPEG_DIR, "ffprobe.exe") if os.path.exists(GYAN_FFMPEG_DIR) else (shutil.which("ffprobe") or "ffprobe")

# Canvas Dimensions
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920

# Colors (ASS format &H00BBGGRR&)
COLOR_WHITE = "&H00FFFFFF&"
COLOR_YELLOW_POP = "&H002EFFFF&"
COLOR_CYAN_POP = "&H00FFFF00&"
COLOR_BLACK_OUTLINE = "&H00000000&"
COLOR_SHADOW = "&H80000000&"

# Font Settings
DEFAULT_FONT = "Impact"
EMOJI_FONT = "Segoe UI Emoji"
DEFAULT_FONT_SIZE = 74
DEFAULT_OUTLINE = 8
DEFAULT_SHADOW = 3

# Directory for sticker images
STICKERS_DIR = "stickers"

def resolve_sticker_path(name: str) -> str:
    """Resolve sticker name or path to an absolute/relative path within stickers/."""
    if not name:
        return None
    candidates = [
        name,
        os.path.join(STICKERS_DIR, name),
        os.path.join(STICKERS_DIR, f"{name}.png"),
        os.path.join(STICKERS_DIR, f"{name}_sticker.png")
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return name

# Directory and Registry for sound effects (SFX)
SFX_DIR = "sfx"

SFX_REGISTRY = {
    "vine_boom": os.path.join(SFX_DIR, "vine_boom.mp3"),
    "boom": os.path.join(SFX_DIR, "vine_boom.mp3"),
    "chicken": os.path.join(SFX_DIR, "chicken_user.mp3"),
    "screaming_chicken": os.path.join(SFX_DIR, "chicken_user.mp3"),
    "metal_pipe": os.path.join(SFX_DIR, "metal_pipe.mp3"),
    "bruh": os.path.join(SFX_DIR, "bruh.mp3"),
    "what": os.path.join(SFX_DIR, "what.mp3"),
    "bleep": os.path.join(SFX_DIR, "bleep.mp3"),
    "censor_bleep": os.path.join(SFX_DIR, "bleep.mp3"),
}

def resolve_sfx_path(name: str) -> str:
    """Resolve sound effect name or path to an absolute/relative audio file."""
    if not name:
        return None
    clean = name.strip()
    # Check registry first
    if clean.lower() in SFX_REGISTRY and os.path.exists(SFX_REGISTRY[clean.lower()]):
        return SFX_REGISTRY[clean.lower()]
    # Check direct path or within sfx/
    candidates = [
        clean,
        os.path.join(SFX_DIR, clean),
        os.path.join(SFX_DIR, f"{clean}.mp3"),
        os.path.join(SFX_DIR, f"{clean}.wav")
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return clean

# Hardware Acceleration & Encoder Configuration (AMD GPU AMF support)
DEFAULT_CPU_ENCODER = "libx264"
DEFAULT_AMD_ENCODER = "h264_amf"

def is_amf_available() -> bool:
    """Check if AMD AMF H.264 encoder is supported by FFmpeg."""
    try:
        res = subprocess.run([FFMPEG, "-encoders"], capture_output=True, text=True, timeout=5)
        return "h264_amf" in res.stdout
    except Exception:
        return False

def get_hwaccel_args(prefer_gpu: bool = True) -> list:
    """Return hardware decode acceleration input flags (AMD VCN via d3d11va on Windows)."""
    if prefer_gpu and is_amf_available():
        return ["-hwaccel", "d3d11va"]
    return []

def get_best_encoder(prefer_gpu: bool = True) -> tuple:
    """
    Return (encoder_name, encoder_extra_args).
    If prefer_gpu and AMD AMF is available, returns ('h264_amf', [...]),
    otherwise falls back cleanly to ('libx264', [...]).
    """
    if prefer_gpu and is_amf_available():
        return (
            "h264_amf",
            ["-quality", "speed", "-rc", "cqp", "-qp_i", "19", "-qp_p", "19", "-pix_fmt", "yuv420p"]
        )
    return (
        "libx264",
        ["-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p"]
    )

# Vulgarity / Censorship Filter
CENSOR_DICT = {
    "NIGGA": "N***A",
    "NIGGER": "N***A",
    "FUCK": "F**K",
    "FUCKING": "F*****G",
    "FUCKED": "F***ED",
    "DICK": "D**K",
    "SHIT": "S**T",
    "BITCH": "B***H",
    "RETARDED": "R******D",
    "CUNT": "C**T",
}

# Regional Slang & Phonetic Auto-Correction Glossary
# Standard Whisper phonetic mishearings -> Regional/Gaming context
SLANG_CORRECTIONS = {
    "mute made": "mute mado",
    "4 mutes": "mute mado",
    "be muted": "mute mado",
    "raised": "Raze",
    "into your mouth": "into your mom",
    "in your mouth": "into your mom",
    "cowed": "KO'd",
    "carr": "car",
    "chappri": "chappar",
    "bul bul": "Bulbul",
    "mathad kilva": "mathadakkilva",
    "mathadkilva": "mathadakkilva",
    "mathadkiva": "mathadakkilva",
    "olle hudga": "olle hudga",
    "nodak chandag": "nodak chandag",
    "preethi madak": "preethi madak",
    "lucy": "Lucid",
    "ididyhalla": "idyella",
    "iddidhyalla": "idyella",
    "yaaro iddidhyalla": "yaaro idyella",
    "yaaro idyella": "yaaro idyella",
    "nim aji": "nim ajji",
    "nim ajee": "nim ajji",
    "nange ishta": "nange ishta",
    "yaro ivnu": "yaaro ivnu",
}

# Regional vocabulary initial prompt for Whisper
WHISPER_REGIONAL_PROMPT = (
    "Kannada, Kanglish, Hinglish, gaming slang. "
    "Mute mado, chappar, gothaa, anthe, sumne iri, maga, macha, bro, da. "
    "Lucid, idyella, yaaro idyella, nim ajji, nim ajji nange, ishta, yaaro ivnu. "
    "Valorant, Brawlhalla, Raze, ults, lock-in, clutch. "
    "Bulbul mathadakkilva, naa olle hudga alva, naa nodak chandag ilva, nan preethi madak ilva."
)
