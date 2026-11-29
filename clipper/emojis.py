"""
Contextual Keyword-to-Emoji and Kinetic Typography Engine for Universal Clipper.
Provides:
- Keyword-to-Emoji dictionary and matching logic
- ASS subtitle generation with floating emoji tags and kinetic animation styles (Hormozi, MrBeast, Shake)
- Pacing controls: rapid single-word flash vs rhythmic phrases
"""

import re
from typing import List, Dict, Tuple, Optional

# Curated High-Energy Keyword to Emoji Mappings (Gaming, Memes, Emotions, Actions)
KEYWORD_EMOJI_MAP = {
    # High energy / Wins / Loss
    "fire": "🔥",
    "lit": "🔥",
    "money": "💸",
    "cash": "💰",
    "rich": "🤑",
    "dead": "💀",
    "die": "💀",
    "skull": "💀",
    "rip": "⚰️",
    "laugh": "🤣",
    "funny": "😂",
    "lol": "🤣",
    "lmao": "😭",
    "clown": "🤡",
    "joke": "🤡",
    "cap": "🧢",
    "nocap": "🚫🧢",
    "goat": "🐐",
    "king": "👑",
    "win": "🏆",
    "winner": "🏆",
    "gg": "🏆",
    "fail": "❌",
    "trash": "🗑️",
    "sus": "📮",
    "impostor": "🔪",
    "kill": "⚔️",
    "shot": "🎯",
    "aim": "🎯",
    "headshot": "💥",
    "bomb": "💣",
    "explode": "💥",
    "boom": "💥",
    "rage": "😡",
    "angry": "🤬",
    "wtf": "⁉️",
    "what": "❓",
    "heart": "❤️",
    "love": "💖",
    "crying": "😭",
    "screaming": "😱",
    "scary": "👻",
    "fast": "⚡",
    "speed": "⚡",
    "brain": "🧠",
    "hack": "💻",
    "bot": "🤖",
    "modi": "🚩",
    "modiji": "🚩",
    "sanatan": "🕉️",
    "sanatani": "🕉️",
    "paisa": "💰",
    "bhagwan": "🙏",
    "bhai": "🤝",
    "dost": "🤝",
}


def find_keyword_emoji(word: str) -> Optional[str]:
    """Find contextual emoji for a given word."""
    clean = re.sub(r"[^\w]", "", word.lower())
    if clean in KEYWORD_EMOJI_MAP:
        return KEYWORD_EMOJI_MAP[clean]
    # Check partial / stem match
    for k, emoji in KEYWORD_EMOJI_MAP.items():
        if len(k) >= 4 and (k in clean or clean in k):
            return emoji
    return None


def format_ass_time(seconds: float) -> str:
    """Format seconds into ASS timestamp format: H:MM:SS.cs"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_kinetic_ass_dialogues(
    chunks: List[Dict],
    anim_style: str = "hormozi",
    inject_emojis: bool = True,
    pacing_mode: str = "phrases",  # 'single_word' or 'phrases'
    margin_v: int = 260
) -> List[str]:
    """
    Generate Advanced ASS Dialogue lines with kinetic animation tags and contextual emojis.
    
    Animation Styles:
    - 'hormozi': High-contrast neon pop (yellow/white) with thick outline, scaling pop \\t(0, 100, \\fscx115\\fscy115)
    - 'mrbeast': Bouncy rubber-band comic pop with scale overshoot and snap back
    - 'shake': Punchline wobble / earthquake effect
    - 'none': Static clean subtitle
    """
    lines = []
    
    for chunk in chunks:
        text = chunk.get("text", "").strip()
        words = chunk.get("words", [])
        start = float(chunk.get("start", 0.0))
        end = float(chunk.get("end", start + 2.0))
        
        if not words:
            # Fallback if Whisper word-level timestamps are not present
            words = [{"word": w, "start": start, "end": end} for w in text.split()]
            
        if not words:
            continue
            
        if pacing_mode == "single_word":
            # 1 word at a time, rapid-fire TikTok style
            for w_info in words:
                w_str = w_info.get("word", "").strip()
                if not w_str:
                    continue
                w_start = format_ass_time(float(w_info.get("start", start)))
                w_end = format_ass_time(float(w_info.get("end", end)))
                
                emoji = find_keyword_emoji(w_str) if inject_emojis else None
                emoji_tag = f"{emoji} " if emoji else ""
                
                if anim_style == "hormozi":
                    # Instant scale pop up to 120% then settling
                    styled = r"{\c&H002EFFFF&\t(0,80,\fscx120\fscy120)\t(80,180,\fscx100\fscy100)}" + emoji_tag + w_str.upper()
                elif anim_style == "mrbeast":
                    # Rubber-band bounce overshoot
                    styled = r"{\c&H00F0FF00&\t(0,100,\fscx130\fscy130)\t(100,200,\fscx95\fscy95)\t(200,280,\fscx100\fscy100)}" + emoji_tag + w_str.upper()
                elif anim_style == "shake":
                    # Rapid shake angle
                    styled = r"{\c&H002EFFFF&\t(0,50,\frz-4)\t(50,100,\frz4)\t(100,150,\frz0)}" + emoji_tag + w_str.upper()
                else:
                    styled = r"{\c&H00FFFFFF&}" + emoji_tag + w_str.upper()
                    
                lines.append(f"Dialogue: 0,{w_start},{w_end},Default,,0,0,{margin_v},,{styled}")
        else:
            # 2-4 words phrase chunks with active neon highlight on the current word
            chunk_size = 3
            for i in range(0, len(words), chunk_size):
                sub_slice = words[i:i + chunk_size]
                chunk_start = float(sub_slice[0].get("start", start))
                chunk_end = float(sub_slice[-1].get("end", end))
                
                # Active word highlight progression within the chunk
                for active_idx, target_word in enumerate(sub_slice):
                    t_start = float(target_word.get("start", chunk_start))
                    t_end = float(target_word.get("end", chunk_end))
                    if t_start >= t_end:
                        t_end = t_start + 0.3
                        
                    formatted_words = []
                    for idx, w in enumerate(sub_slice):
                        w_text = w.get("word", "").strip().upper()
                        emoji = find_keyword_emoji(w_text) if inject_emojis else None
                        emoji_prefix = f"{emoji} " if (emoji and idx == active_idx) else ""
                        
                        if idx == active_idx:
                            if anim_style == "hormozi":
                                formatted_words.append(r"{\c&H002EFFFF&\fscx112\fscy112}" + emoji_prefix + w_text + r"{\fscx100\fscy100}")
                            elif anim_style == "mrbeast":
                                formatted_words.append(r"{\c&H00F0FF00&\t(0,70,\fscx120\fscy120)\t(70,140,\fscx100\fscy100)}" + emoji_prefix + w_text)
                            elif anim_style == "shake":
                                formatted_words.append(r"{\c&H002EFFFF&\t(0,40,\frz-3)\t(40,80,\frz3)\t(80,120,\frz0)}" + emoji_prefix + w_text)
                            else:
                                formatted_words.append(r"{\c&H002EFFFF&}" + emoji_prefix + w_text)
                        else:
                            formatted_words.append(r"{\c&H00FFFFFF&}" + w_text)
                            
                    dialogue_text = " ".join(formatted_words)
                    lines.append(
                        f"Dialogue: 0,{format_ass_time(t_start)},{format_ass_time(t_end)},Default,,0,0,{margin_v},,{dialogue_text}"
                    )
                    
    return lines
