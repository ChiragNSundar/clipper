# 🎬 Universal Clipper Engine

A high-performance, modular CLI and Python framework designed for creating **Instagram Reels, TikToks, and YouTube Shorts (9:16 vertical video)** from gaming streams, podcasts, and video clips.

Built specifically to handle Indian regional slang (Kanglish/Hinglish), accurate acoustic micro-chunking, dynamic popping stickers, and 100% hang-proof FFmpeg rendering.

---

## 📁 Repository Structure

```
clipper/
│
├── clipper/                    # Core Python Engine
│   ├── __init__.py             # Public API exports
│   ├── config.py               # Paths, colors, font defaults, censorship, slang glossary
│   ├── engine.py               # Rendering pipeline, timeouts, -shortest guardrails
│   ├── layouts.py              # 9:16 layout generators (center, ambient, split)
│   ├── subtitles.py            # Micro-chunking, active pop highlight, ASS builder
│   └── transcribe.py           # Whisper wrapper with regional vocabulary priming
│
├── clipper.py                  # Unified CLI Tool
├── stickers/                   # 🎨 Dedicated folder for stickers, portraits & badges
│   ├── darshan_sticker.png     # Darshan Thoogudeepa smiling portrait card
│   ├── mustang_sticker.png     # Ford Mustang badge
│   ├── bonnie_sticker.png      # Bonnie Blue sticker card
│   └── chappar_sticker.png     # 100% Certified Chappar badge
│
├── reels/                      # 🎥 Output directory for completed .mp4 reels (gitignored)
├── CLIPPER_CONTEXT.md          # 📖 Single Source of Truth for slang glossary & rules
├── make_reels.py               # Legacy reference script
└── README.md                   # This documentation
```

---

## ⚡ Quick Start

Ensure you have Python 3.10+ and FFmpeg installed.

```bash
# Clone or navigate to the repository
cd e:\GitHub\clipper

# Test CLI help
python clipper.py --help
```

---

## 📖 CLI Commands & Usage

### 1. Inspect Video Details (`info`)
Quickly check resolution, duration, audio presence, and file size before processing.
```bash
python clipper.py info "your_video.mp4"
```

---

### 2. Transcribe Audio & Generate Subtitles (`transcribe`)
Extracts audio and produces tightly synced, micro-chunked ASS subtitles.
- Applies regional slang corrections automatically.
- Masks vulgarity (e.g., `DICK` $\rightarrow$ `D**K`, `FUCK` $\rightarrow$ `F**K`).
- Wraps emojis with `Segoe UI Emoji` glyph fallback.
```bash
python clipper.py transcribe "your_video.mp4" --out "subtitles.ass"
```

**Options:**
- `--model base` (default, fast on CPU) or `--model small` / `--model medium`
- `--margin-v 260` (bottom margin in pixels, clear of mobile UI)

---

### 3. Render 9:16 Vertical Reels (`render`)

The engine provides 3 standard layout templates designed for mobile short-form video:

#### Layout Mode A: `split` (Lobby + Discord Voice Overlay)
Perfect for multiplayer games where you want the **gameplay lobby** in the center and the **Discord voice chat overlay** prominent in the lower-middle with full profile pictures (pfps):
```bash
python clipper.py render "8mb.video-iaT-KJDaQyQ1.mp4" \
  --out "reels/bulbul_fans_reel.mp4" \
  --layout split \
  --top-header "BUL BUL FANS" \
  --sticker "darshan" \
  --subs "bulbul.ass"
```

#### Layout Mode B: `discord_game` (Top Gameplay + Center Discord Overlay Card)
Ideal for Discord calls + live gameplay (e.g. Brawlhalla / Valorant). Keeps the main game on top (`960x540` at `y:130`) and centers the enlarged Discord voice overlay card (`440x476` at `y:710`) with subtitles below in the safe zone:
```bash
python clipper.py render "Harish girl rekt.mp4" \
  --out "reels/harish_reel.mp4" \
  --layout discord_game \
  --cut 0:00-0:11,0:16-0:19,0:26-0:45 \
  --subs "subtitles.ass"
```

#### Layout Mode C: `center` (Direct 9:16 Center Crop)
Best for 1v1 fights, agent select screens, or action centered on screen:
```bash
python clipper.py render "gameplay.mp4" \
  --out "reels/clutch_reel.mp4" \
  --layout center \
  --cut 0:12-0:45 \
  --auto-subs
```

#### Layout Mode D: `ambient_card` (Mobile-Optimized Content Card + Ambient Blur)
Perfect for desktop games, Skribbl, GeoGuessr, or web browsers. Eliminates wide letterboxing by focusing on the game canvas with a crisp rounded border card, proportional background blur, and dedicated space for header banners, popping stickers, and subtitles:
```bash
python clipper.py render "stream.mp4" \
  --out "reels/skribbl_reel.mp4" \
  --layout ambient_card \
  --cut 1:31:49-1:32:22 \
  --box 495,120,840,660 \
  --top-header "SACHHA SANATANI" \
  --banner-color "#F57814" \
  --sticker "modi" \
  --sticker-time 25.8-33.0 \
  --sfx "25.8:vine_boom:1.0" \
  --subs "subtitles.ass" \
  --gpu
```

### 4. Interactive Local Visual Web Studio (`ui`)

Launch the local visual web companion directly in your browser:
```bash
python clipper.py ui
# Or custom port:
python clipper.py ui --port 8080
```
- **Precision Scrubber & NLE Range Trimmer**:
  - Press **`I`** to Mark In (Cut Start) and **`O`** to Mark Out (Cut End).
  - Press **`Spacebar`** to Play/Pause timeline preview.
  - Press **`←` / `→`** arrow keys to step frame-by-frame (0.1s / 1.0s with Shift).
  - Press **`[` / `]`** to jump playhead directly to In/Out points.
  - Visual highlighted band shows the selected cut range and exact duration in real-time.
- **Single & Dual-Box Visual Cropping**:
  - **Single Box Mode**: Visual `--box` control for `ambient_card`, `center`, and `auto_discord`.
  - **Dual Box Mode**: Simultaneously view and edit **Box 1 (Main Game 🟠)** and **Box 2 (Facecam / Discord 🟣)** for `split` and `discord_game` layouts.
- **Social Media Safe-Zone HUD Overlay**:
  - One-click toggle (`👁️ Safe-Zones`) displays Instagram Reels, TikTok, and YouTube Shorts UI danger zones (caption, audio disc, and action button areas).
- **Direct Drag-to-Position on Phone Mockup**:
  - Drag the subtitle text block vertically to dynamically adjust bottom margin (`--margin-v`).
  - Drag the meme sticker to position it anywhere on the canvas.
- **Multi-Clip Batch Queue**:
  - Click **"➕ Add to Queue"** as you scrub through a long stream to stack multiple clips.
  - **"🚀 Batch Render All (AMD GPU)"**: Background renders all queued reels consecutively with AMD AMF GPU hardware acceleration.
  - **"💾 Export reels.json"**: One-click download of the queue as a Clipper batch config file for terminal or headless server rendering.
- **One-Click AMD AMF GPU Render**: Instant snapshot preview generation (< 0.8s) and full reel renders.
- **Copy CLI Command**: Builds the exact `python clipper.py render ...` CLI command live as you interact with the UI.

---

### 5. Smart Discord Active-Speaker Tracker (`auto_discord`)

Automatically tracks and frames the person speaking in Discord voice chat:
```bash
python clipper.py render "stream.mp4" \
  --out "reels/discord_clip.mp4" \
  --layout auto_discord \
  --cut 0:15-0:45 \
  --auto-subs \
  --gpu
```
- Samples video frames to detect Discord's active speaker green outline ring (`#43B581` / `#57F287`).
- Clusters avatar positions and dynamically centers the secondary Discord card on whoever is talking.
- Falls back safely to standard voice chat framing if no voice activity is detected.

---

### 6. Dynamic Kinetic Subtitle Animations & Censor Bleeps

Bring subtitles to life with high-impact keyframe animations:
- `--anim pop` (default): Fast scale pop from 125% to 100% on dialogue entry.
- `--anim bounce`: Elastic rubber-band spring bounce (`135% -> 92% -> 100%`).
- `--anim shake`: Rotational vibration wobble on high-energy words and punchlines.
- `--censor-bleep`: Automatically scans for masked vulgarity (`D**K`, `F**K`, `S**T`) and synchronizes a 1000Hz censor bleep sound effect with audio ducking.

```bash
# Render with dynamic bounce animation & auto censor bleep:
python clipper.py render "stream.mp4" \
  --out "reels/animated_reel.mp4" \
  --cut 0:10-0:40 \
  --auto-subs \
  --anim bounce \
  --censor-bleep \
  --gpu
```

---

### 7. Fast Snapshot Preview Mode (`preview`)
Preview the exact visual framing, card bounding box, top banner, sticker placement, and subtitles in **< 1.5 seconds** without rendering the entire video:
```bash
python clipper.py preview "stream.mp4" \
  --out "reels/test_preview.mp4" \
  --layout ambient_card \
  --box 495,120,840,660 \
  --top-header "SACHHA SANATANI" \
  --sticker "modi" \
  --times "2.0,15.0,26.5"
```

---

### 5. AMD GPU Acceleration (`--gpu` / `--no-gpu`)
The engine automatically detects AMD Radeon GPUs (via FFmpeg AMF `h264_amf`) and accelerates rendering by **5× to 10×** compared to CPU encoding:
- Enabled by default when an AMD GPU is detected.
- Guarantees strict mobile aspect ratio (`setsar=1`, SAR 1:1, DAR 9:16) with zero horizontal stretching on Instagram/TikTok.
- Use `--no-gpu` if you wish to force CPU `libx264`.

---

### 6. Named Meme SFX Soundboard (`--sfx`)
Add synchronized sound effects by name directly from the CLI or batch config:
```bash
python clipper.py render "stream.mp4" --out "reels/punchline.mp4" \
  --cut 0:10-0:40 \
  --sfx "7.5:vine_boom:0.8,25.8:vine_boom:1.0,30.0:chicken:0.75"
```
Registered sounds: `vine_boom`, `chicken`, `metal_pipe`, `bruh`, `what` (or pass custom audio file paths).

#### Layout Mode C: `ambient` (Blurred Background + 16:9 Letterbox)
Best for widescreen comedy, podcasts, or two-person interviews spanning 16:9:
```bash
python clipper.py render "interview.mp4" \
  --out "reels/interview_reel.mp4" \
  --layout ambient \
  --cut 1:00-1:30 \
  --auto-subs
```

---

### 4. Advanced Features

#### 🌐 Direct YouTube URL Input (No full VOD download!)
Pass YouTube links directly as input. Using `yt-dlp`, the engine downloads **only the exact slice** requested:
```bash
python clipper.py render "https://www.youtube.com/watch?v=FsxbjwDg9vA" \
  --out "reels/randeep_reel.mp4" \
  --cut 0:23-0:35,0:56-1:19 \
  --auto-subs
```

#### ✂️ Multi-Segment Stitching
Combine multiple non-adjacent moments into 1 continuous reel:
```bash
# Slices 0:23-0:35 and 0:56-1:19, auto-concatenates them, and renders:
python clipper.py render "input.mp4" \
  --out "reels/highlights.mp4" \
  --cut 0:23-0:35,0:56-1:19
```

#### ⏱️ Dynamic Popping Stickers
Stickers can pop up for a specific duration instead of staying the whole time:
```bash
python clipper.py render "gameplay.mp4" \
  --out "reels/mustang_reel.mp4" \
  --sticker "mustang" \
  --sticker-time 23.0-27.5
```

#### 🔍 Dynamic Snap-Zoom & Comedic SFX Layering
Zoom into a funny character moment and layer meme sound effects (e.g. Vine Boom) with millisecond delays and non-clipping volume mixing:
```bash
python clipper.py render "harish shemale.mp4" \
  --out "reels/harish_shemale_reel.mp4" \
  --layout center \
  --cut 0:16-0:42 \
  --zoom "23.0-26.0:450:800:650:120" \
  --sfx "8.0:sfx/vine_boom.mp3:0.40,23.0:sfx/vine_boom.mp3:0.45" \
  --subs "subtitles.ass"
```

---

### 5. Batch Processing (`batch`)
Process multiple reels from a single JSON configuration file:
```bash
python clipper.py batch reels.json
```

**Example `reels.json`:**
```json
[
  {
    "name": "Bulbul Fans Reel",
    "input": "8mb.video-iaT-KJDaQyQ1.mp4",
    "out": "reels/bulbul_fans_reel.mp4",
    "layout": "split",
    "top_header": "BUL BUL FANS",
    "sticker": "darshan",
    "subs": "bulbul.ass"
  },
  {
    "name": "Bonnie Blue Roast",
    "input": "raw_stream.mp4",
    "out": "reels/bonnie_reel.mp4",
    "layout": "center",
    "cut": "0:12-0:50",
    "sticker": "bonnie",
    "sticker_time": "0.6-3.6",
    "subs": "bonnie.ass"
  }
]
```

---

## 🎨 Sticker Asset Management

All sticker overlays, character portraits, and badges live inside the [`stickers/`](stickers/) folder.

- **Auto-Resolution**: You don't need to type the full path or extension. The CLI automatically searches `stickers/`:
  - `--sticker darshan` resolves to `stickers/darshan_sticker.png`
  - `--sticker mustang` resolves to `stickers/mustang_sticker.png`
  - `--sticker bonnie` resolves to `stickers/bonnie_sticker.png`
  - `--sticker chappar` resolves to `stickers/chappar_sticker.png`
- **Adding New Stickers**: Simply drop any 360x360 PNG image (with transparency) into `stickers/`.

---

## 🛡️ Anti-Hang & Reliability Architecture

This engine enforces strict safety guardrails to ensure renders **never get stuck**:

1. **No Synthetic Unbounded Filters**: Never use `color=...` or synthetic audio generators in filter graphs. Background frames are drawn using native bounded `drawbox` operations on existing video frames.
2. **Mandatory `-shortest`**: Every multi-stream composite pipeline enforces `-shortest` and `:shortest=1` so image loops never run past the end of the video.
3. **Subprocess Timeout**: All render commands run with a hard 180-second timeout.
4. **Mobile Video Compatibility**: Encodes with `-pix_fmt yuv420p`, `setsar=1`, and `scale=...:flags=lanczos` to guarantee playback compatibility across all Android, iOS, and Instagram decoders.

---

## 📜 Context & Slang Rules

For detailed linguistic rules, Kanglish vocabulary mappings, and transcription guidelines, see:
👉 [CLIPPER_CONTEXT.md](CLIPPER_CONTEXT.md)
