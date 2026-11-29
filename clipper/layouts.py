import os
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .config import CANVAS_WIDTH, CANVAS_HEIGHT, DEFAULT_FONT, FFMPEG

def create_banner_and_sticker_template(
    out_path: str,
    top_title: str = None,
    banner_color: tuple = (230, 30, 40, 255),
    sticker_path: str = None,
    sticker_pos: tuple = None,
    main_border_box: tuple = None,
    sec_border_box: tuple = None
) -> str:
    """
    Generate an RGBA overlay template containing top banner, rounded sticker,
    and optional frame borders with 100% transparent cutouts for live video streams.
    """
    overlay = Image.new('RGBA', (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    py2 = 0
    # 1. Top Banner
    if top_title:
        font_candidates = [
            r"C:\Windows\Fonts\impact.ttf",
            "impact.ttf",
            f"{DEFAULT_FONT}.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "arialbd.ttf"
        ]
        font_title = None
        for fpath in font_candidates:
            try:
                font_title = ImageFont.truetype(fpath, 88)
                break
            except Exception:
                continue

        if not font_title:
            font_title = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), top_title, font=font_title)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        pill_w = tw + 120
        pill_h = th + 40
        px1 = (CANVAS_WIDTH - pill_w) // 2
        py1 = 50
        px2 = px1 + pill_w
        py2 = py1 + pill_h

        # Drop shadow behind banner
        draw.rounded_rectangle([px1 + 4, py1 + 6, px2 + 4, py2 + 6], radius=28, fill=(0, 0, 0, 190))
        # Banner pill with solid white outline
        b_color = banner_color or (230, 30, 40, 255)
        draw.rounded_rectangle([px1, py1, px2, py2], radius=28, fill=b_color, outline=(255, 255, 255, 255), width=7)
        tx = (CANVAS_WIDTH - tw) // 2
        ty = py1 + (pill_h - th) // 2 - 6
        draw.text((tx + 3, ty + 3), top_title, font=font_title, fill=(0, 0, 0, 220))
        draw.text((tx, ty), top_title, font=font_title, fill=(255, 255, 255, 255))

    # 2. Sticker
    if sticker_path and os.path.exists(sticker_path):
        if sticker_pos is None:
            sw, sh = 380, 380
            sx = (CANVAS_WIDTH - sw) // 2
            sy = (py2 + 20) if top_title else 120
            sticker_pos = (sx, sy, sw, sh)
        else:
            sx, sy, sw, sh = sticker_pos

        sticker = Image.open(sticker_path).convert("RGBA")
        sticker = sticker.resize((sw, sh), Image.Resampling.LANCZOS)
        
        # Rounded corners mask
        mask = Image.new('L', (sw, sh), 0)
        draw_m = ImageDraw.Draw(mask)
        draw_m.rounded_rectangle([(0, 0), (sw, sh)], radius=45, fill=255)

        # Soft drop shadow
        shadow = Image.new('RGBA', (sw + 30, sh + 30), (0, 0, 0, 0))
        draw_s = ImageDraw.Draw(shadow)
        draw_s.rounded_rectangle([(10, 15), (sw + 20, sh + 25)], radius=50, fill=(0, 0, 0, 190))
        overlay.paste(shadow, (sx - 10, sy - 10), mask=shadow)
        
        # Rounded sticker
        overlay.paste(sticker, (sx, sy), mask=mask)

        # White border around sticker card
        draw.rounded_rectangle([sx - 3, sy - 3, sx + sw + 3, sy + sh + 3], radius=48, outline=(255, 255, 255, 240), width=7)

    # 3. Main Video Border (e.g. Valorant Cards)
    if main_border_box:
        mx, my, mw, mh = main_border_box
        draw.rounded_rectangle([mx - 3, my - 3, mx + mw + 3, my + mh + 3],
                               radius=18, outline=(255, 255, 255, 220), width=6)

    # 4. Secondary Video Border (e.g. Discord Voice Chat)
    if sec_border_box:
        bx, by, bw, bh = sec_border_box
        draw.rounded_rectangle([bx - 3, by - 3, bx + bw + 3, by + bh + 3],
                               radius=20, outline=(88, 101, 242, 255), width=6)

    overlay.save(out_path)
    return out_path

def create_ambient_card_template(
    out_path: str,
    top_title: str = None,
    banner_color: tuple = (230, 30, 40, 255),
    card_box: tuple = (20, 550, 1040, 817),
    card_radius: int = 26,
    border_color: tuple = (255, 255, 255, 255),
    border_width: int = 6,
    sticker_path: str = None,
    sticker_pos: tuple = None
) -> str:
    """
    Generate an overlay template for ambient card layout:
    - Top header banner pill with drop shadow
    - Optional static sticker
    - Outer glow/shadow and rounded crisp border for the foreground content card
    """
    overlay = Image.new('RGBA', (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    py2 = 0
    # 1. Top Banner
    if top_title:
        font_candidates = [
            r"C:\Windows\Fonts\impact.ttf",
            "impact.ttf",
            f"{DEFAULT_FONT}.ttf",
            r"C:\Windows\Fonts\arialbd.ttf"
        ]
        font_title = None
        for fpath in font_candidates:
            try:
                font_title = ImageFont.truetype(fpath, 86)
                break
            except Exception:
                continue

        if not font_title:
            font_title = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), top_title, font=font_title)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        pill_w = tw + 120
        pill_h = th + 40
        px1 = (CANVAS_WIDTH - pill_w) // 2
        py1 = 45
        px2 = px1 + pill_w
        py2 = py1 + pill_h

        # Shadow
        draw.rounded_rectangle([px1 + 4, py1 + 6, px2 + 4, py2 + 6], radius=28, fill=(0, 0, 0, 190))
        # Pill
        b_color = banner_color or (230, 30, 40, 255)
        draw.rounded_rectangle([px1, py1, px2, py2], radius=28, fill=b_color, outline=(255, 255, 255, 255), width=7)

        tx = (CANVAS_WIDTH - tw) // 2
        ty = py1 + (pill_h - th) // 2 - 6
        draw.text((tx + 3, ty + 3), top_title, font=font_title, fill=(0, 0, 0, 220))
        draw.text((tx, ty), top_title, font=font_title, fill=(255, 255, 255, 255))

    # 2. Static Sticker (if not timed)
    if sticker_path and os.path.exists(sticker_path):
        if sticker_pos is None:
            sw, sh = 360, 360
            sx = (CANVAS_WIDTH - sw) // 2
            sy = (py2 + 15) if top_title else 120
            sticker_pos = (sx, sy, sw, sh)
        else:
            sx, sy, sw, sh = sticker_pos

        sticker = Image.open(sticker_path).convert("RGBA").resize((sw, sh), Image.Resampling.LANCZOS)
        mask = Image.new('L', (sw, sh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (sw, sh)], radius=45, fill=255)

        shadow = Image.new('RGBA', (sw + 30, sh + 30), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([(10, 15), (sw + 20, sh + 25)], radius=50, fill=(0, 0, 0, 190))
        overlay.paste(shadow, (sx - 10, sy - 10), mask=shadow)
        overlay.paste(sticker, (sx, sy), mask=mask)
        draw.rounded_rectangle([sx - 3, sy - 3, sx + sw + 3, sy + sh + 3], radius=48, outline=(255, 255, 255, 240), width=7)

    # 3. Card Border Box
    if card_box:
        gx, gy, gw, gh = card_box
        # Shadow
        draw.rounded_rectangle([gx - border_width, gy - border_width, gx + gw + border_width, gy + gh + border_width],
                               radius=card_radius + 2, outline=(0, 0, 0, 180), width=border_width)
        # Outline
        draw.rounded_rectangle([gx - border_width // 2, gy - border_width // 2, gx + gw + border_width // 2, gy + gh + border_width // 2],
                               radius=card_radius, outline=border_color, width=border_width)

    overlay.save(out_path)
    return out_path

def create_rounded_sticker_image(
    input_path: str,
    out_path: str,
    size: tuple = (360, 360),
    radius: int = 45,
    border_width: int = 6
) -> str:
    """Helper to convert any square or portrait photo into a rounded sticker with drop shadow."""
    img = Image.open(input_path).convert("RGBA")
    w, h = img.size
    side = min(w, h)
    cx, cy = w // 2, h // 2
    # Center square crop
    cropped = img.crop((cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2))
    cropped = cropped.resize(size, Image.Resampling.LANCZOS)

    sw, sh = size
    total_w = sw + 40
    total_h = sh + 40
    card = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))

    # Mask
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), size], radius=radius, fill=255)

    # Drop shadow
    shadow = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([(15, 22), (total_w - 15, total_h - 10)], radius=radius + 10, fill=(0, 0, 0, 180))
    card.paste(shadow, (0, 0), mask=shadow)

    # Paste image
    card.paste(cropped, (20, 20), mask=mask)

    # Outline
    ImageDraw.Draw(card).rounded_rectangle([(18, 18), (20 + sw + 2, 20 + sh + 2)], radius=radius + 2, outline=(255, 255, 255, 255), width=border_width)
    card.save(out_path)
    return out_path

def create_discord_game_template(
    out_path: str,
    game_box: tuple = (60, 130, 960, 540),
    discord_box: tuple = (305, 695, 470, 506)
) -> str:
    """
    Generate an overlay template for a dual-stream layout:
    - Main game frame on top (with rounded white border)
    - Discord voice overlay card in center (with Discord blurple border)
    """
    overlay = Image.new('RGBA', (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Main game border
    gx, gy, gw, gh = game_box
    draw.rounded_rectangle([gx - 3, gy - 3, gx + gw + 3, gy + gh + 3],
                           radius=18, outline=(255, 255, 255, 220), width=6)

    # Discord card border
    dx, dy, dw, dh = discord_box
    draw.rounded_rectangle([dx - 3, dy - 3, dx + dw + 3, dy + dh + 3],
                           radius=20, outline=(88, 101, 242, 255), width=6)

    overlay.save(out_path)
    return out_path

def detect_discord_speaker_crop(
    image_or_path,
    search_region: tuple = (0, 0, 720, 1080),
    crop_size: tuple = (360, 390),
    fallback_crop: str = "360:390:15:30"
) -> str:
    """
    Detect the active speaking Discord user (green outline #43B581 / #57F287)
    and compute an optimal crop string 'w:h:x:y' centered on that speaker.
    """
    try:
        if isinstance(image_or_path, str):
            img = Image.open(image_or_path).convert("RGB")
        else:
            img = image_or_path.convert("RGB")

        orig_w, orig_h = img.size
        sx1, sy1, sx2, sy2 = search_region
        sx2 = min(sx2, orig_w)
        sy2 = min(sy2, orig_h)

        cropped_region = img.crop((sx1, sy1, sx2, sy2))
        arr = np.array(cropped_region)

        r = arr[:, :, 0].astype(int)
        g = arr[:, :, 1].astype(int)
        b = arr[:, :, 2].astype(int)

        # Discord green speaking ring mask: G >= 110, G dominant over R & B
        mask = (g >= 110) & (g > r * 1.35) & (g > b * 1.25) & (r < 185) & (b < 195)
        ys, xs = np.where(mask)

        if len(xs) < 25:
            return fallback_crop

        # Group vertical clusters into separate speakers
        points = sorted(zip(xs, ys), key=lambda p: p[1])
        clusters = []
        for p in points:
            if not clusters or abs(p[1] - clusters[-1][-1][1]) > 55:
                clusters.append([p])
            else:
                clusters[-1].append(p)

        # Find largest cluster of green pixels (most prominent active speaker ring)
        best_cluster = max(clusters, key=len)
        if len(best_cluster) < 25:
            return fallback_crop

        c_xs = [pt[0] for pt in best_cluster]
        c_ys = [pt[1] for pt in best_cluster]
        cx = int(np.mean(c_xs)) + sx1
        cy = int(np.mean(c_ys)) + sy1

        cw, ch = crop_size
        crop_x = max(0, min(orig_w - cw, cx - cw // 3))  # slightly bias right to capture username
        crop_y = max(0, min(orig_h - ch, cy - ch // 2))

        return f"{cw}:{ch}:{crop_x}:{crop_y}"
    except Exception as e:
        print(f"[Clipper Warning] Speaker detection fallback: {e}")
        return fallback_crop

def auto_detect_discord_crop_from_video(
    video_path: str,
    start_time: float = 0.0,
    sample_count: int = 5,
    fallback_crop: str = "360:390:15:30"
) -> str:
    """
    Sample video frames across a clip to detect active speaking Discord avatar ring,
    returning the most confident crop string.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_dir:
        detected_crops = {}
        for i in range(sample_count):
            t = (start_time or 0.0) + (i * 1.5) + 0.5
            out_img = os.path.join(tmp_dir, f"frame_{i}.jpg")
            cmd = [
                FFMPEG, "-y",
                "-ss", str(t),
                "-i", video_path,
                "-vframes", "1",
                "-q:v", "2",
                out_img
            ]
            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0 and os.path.exists(out_img):
                crop_res = detect_discord_speaker_crop(out_img, fallback_crop=fallback_crop)
                if crop_res != fallback_crop:
                    detected_crops[crop_res] = detected_crops.get(crop_res, 0) + 1

        if detected_crops:
            # Return most frequent active speaker crop
            best_crop = max(detected_crops.items(), key=lambda item: item[1])[0]
            print(f"[Clipper Smart Tracker] Detected active Discord speaker: {best_crop}")
            return best_crop

    return fallback_crop

