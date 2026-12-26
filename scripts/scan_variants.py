#!/usr/bin/env python3
"""
2.vst — Handwriting Sample Scanner & 3x (A-Z, a-z) Variant Generator.

Scans an uploaded photo of a user's handwriting:
1. Isolates ink strokes from ruled lines and paper lighting using OpenCV.
2. Measures stroke width, dominant slant angle, ink RGB color, and cursive connectivity
   (or directly segments 52 drawn characters if an A-Z / a-z alphabet grid sheet is uploaded).
3. Generates 3 distinct organic variants (v1, v2, v3) for every uppercase (A-Z = 78)
   and lowercase (a-z = 78) letter (156 letter variants total + digits/symbols),
   exporting both a portable JSON glyph atlas and a visual inspection sheet.
"""
import argparse
import base64
import io
import json
import math
import os
import random
import string
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS_DIR = os.path.join(REPO_ROOT, "assets", "fonts")

UPPER = list(string.ascii_uppercase)  # A-Z (26)
LOWER = list(string.ascii_lowercase)  # a-z (26)
EXTRA = list("0123456789.,:;!?()-/&+='\"")


def extract_ink_and_metrics(image_path):
    bgr = cv2.imread(image_path)
    if bgr is None:
        raise FileNotFoundError(f"Could not read handwriting sample: {image_path}")

    h, w, _ = bgr.shape
    y0, y1 = int(h * 0.10), int(h * 0.90)
    x0, x1 = int(w * 0.10), int(w * 0.90)
    roi = bgr[y0:y1, x0:x1]

    scale = 1100.0 / max(1, roi.shape[1])
    roi_s = cv2.resize(roi, (1100, max(120, int(roi.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(roi_s, cv2.COLOR_BGR2GRAY)

    # Suppress paper lighting and horizontal ruled notebook lines
    bg = cv2.GaussianBlur(gray, (0, 0), 21)
    diff = np.clip(bg.astype(np.float32) - gray.astype(np.float32), 0, 255).astype(np.uint8)
    _, mask = cv2.threshold(diff, 24, 255, cv2.THRESH_BINARY)

    horiz_k = cv2.getStructuringElement(cv2.MORPH_RECT, (48, 1))
    ruled = cv2.morphologyEx(mask, cv2.MORPH_OPEN, horiz_k)
    ink_mask = cv2.subtract(mask, ruled)
    ink_mask = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    # 1. Dominant ink color
    ink_pts = roi_s[ink_mask > 0]
    ink_rgb = [28, 28, 32]
    ink_name = "black"
    if len(ink_pts) > 50:
        med = np.median(ink_pts, axis=0)
        b_v, g_v, r_v = float(med[0]), float(med[1]), float(med[2])
        if b_v - r_v > 18 and b_v > g_v + 8:
            ink_name = "blue"
            ink_rgb = [24, 46, 108]

    # 2. Stroke thickness via distance transform
    dist = cv2.distanceTransform(ink_mask, cv2.DIST_L2, 3)
    fg = dist[dist > 0.5]
    stroke_px = round(float(np.percentile(fg, 65)) * 2.0, 2) if len(fg) > 30 else 3.2

    # 3. Dominant slant angle via Sobel gradient orientation
    gx = cv2.Sobel(diff, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(diff, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    strong = (mag > 45) & (ink_mask > 0)
    slant_deg = 0.0
    if np.count_nonzero(strong) > 100:
        tx, ty = -gy[strong], gx[strong]
        ux = np.where(ty < 0, -tx, tx)
        uy = np.where(ty < 0, -ty, ty)
        angles = np.degrees(np.arctan2(ux, np.maximum(1e-3, uy)))
        valid = angles[(angles > -28) & (angles < 35)]
        if len(valid) > 50:
            hist, bins = np.histogram(valid, bins=36, range=(-28, 35))
            idx = int(np.argmax(hist))
            slant_deg = round(float(0.5 * (bins[idx] + bins[idx + 1])), 1)

    # 4. Connectedness & character aspect ratio
    num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(ink_mask)
    boxes = []
    ratios = []
    for i in range(1, num_lbl):
        bx, by, bw, bh, area = (
            int(stats[i, cv2.CC_STAT_LEFT]),
            int(stats[i, cv2.CC_STAT_TOP]),
            int(stats[i, cv2.CC_STAT_WIDTH]),
            int(stats[i, cv2.CC_STAT_HEIGHT]),
            int(stats[i, cv2.CC_STAT_AREA]),
        )
        if 10 <= bh <= 110 and area >= 20 and bw <= 420:
            ratios.append(bw / float(bh))
            boxes.append((bx, by, bw, bh))

    connected_frac = float(np.mean([r > 1.65 for r in ratios])) if ratios else 0.1
    med_aspect = round(float(np.median(ratios)), 2) if ratios else 0.68
    is_cursive = connected_frac > 0.28

    if is_cursive:
        base_font = "Caveat.ttf"
    elif slant_deg >= 6.0:
        base_font = "Kalam.ttf"
    elif stroke_px < 2.9:
        base_font = "ComingSoon.ttf"
    elif med_aspect > 0.74:
        base_font = "ShortStack.ttf"
    elif stroke_px > 4.0:
        base_font = "PatrickHand.ttf"
    else:
        base_font = "Handlee.ttf"

    metrics = {
        "ink_color": ink_name,
        "ink_rgb": ink_rgb,
        "stroke_width_px": stroke_px,
        "slant_deg": slant_deg,
        "connected_fraction": round(connected_frac, 3),
        "median_aspect_ratio": med_aspect,
        "is_cursive": bool(is_cursive),
        "matched_skeleton": base_font,
        "detected_components": len(boxes),
    }
    return metrics, diff, ink_mask, boxes


def try_segment_alphabet_grid(diff_img, ink_mask, boxes):
    """
    If the user uploaded a clean 52-letter A-Z + a-z alphabet sample sheet
    (52 separated glyph contours arranged in ordered rows), extract their real ink patches!
    """
    # Filter medium single-letter-sized boxes
    cand = [b for b in boxes if 14 <= b[3] <= 95 and 8 <= b[2] <= 95]
    if not (50 <= len(cand) <= 58):
        return None
    # Sort top-to-bottom by row band (45px tolerance), then left-to-right
    cand.sort(key=lambda b: (round(b[1] / 50.0), b[0]))
    if len(cand) < 52:
        return None
    selected = cand[:52]
    chars = UPPER + LOWER
    extracted = {}
    for ch, (bx, by, bw, bh) in zip(chars, selected):
        patch = diff_img[max(0, by - 4) : by + bh + 4, max(0, bx - 4) : bx + bw + 4]
        extracted[ch] = patch
    return extracted


def deform_glyph_variant(alpha_arr, ch, variant_idx, metrics, rng, np_rng):
    """
    Produces 1 of 3 distinct organic human variants (v1, v2, v3) for a character:
    - Variant 0 (v1): Upright/calibrated stroke with gentle C-curve stem bow
    - Variant 1 (v2): Slight S-curve stem + asymmetric arch/bowl fullness
    - Variant 2 (v3): Faster stroke with subtle tilt shift & soft corner rounding
    """
    H_c, W_c = alpha_arr.shape
    arr = alpha_arr.astype(np.float32)

    # Match user's measured stroke thickness
    sw = metrics["stroke_width_px"]
    if sw > 3.9:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
        arr = cv2.dilate(arr, k, iterations=1)

    # Soften overly sharp geometric vertices (especially M, N, W, V, A)
    blur_r = 1.25 if (ch in "MNWVAwvmkxzZ" or variant_idx == 2) else 0.80
    arr = cv2.GaussianBlur(arr, (0, 0), blur_r)
    arr = np.clip((arr - 88.0) * (255.0 / (168.0 - 88.0)), 0, 255)

    yy, xx = np.mgrid[0:H_c, 0:W_c].astype(np.float32)
    nx = xx / max(1.0, float(W_c))
    ny = yy / max(1.0, float(H_c))

    # Smooth 2D elastic field unique to (ch, variant_idx)
    amp = 0.80 if ch.isdigit() else 1.35
    cdx = np_rng.normal(0, amp, (4, 4)).astype(np.float32)
    cdy = np_rng.normal(0, amp, (4, 4)).astype(np.float32)
    dx = cv2.resize(cdx, (W_c, H_c), interpolation=cv2.INTER_CUBIC)
    dy = cv2.resize(cdy, (W_c, H_c), interpolation=cv2.INTER_CUBIC)

    if variant_idx == 0:
        dx += rng.uniform(0.9, 2.1) * np.sin(math.pi * ny)
        dy += rng.uniform(-1.4, 1.2) * np.sin(math.pi * nx)
        sx, sy, d_ang = rng.uniform(0.96, 1.03), rng.uniform(0.97, 1.03), rng.uniform(-1.8, 1.4)
    elif variant_idx == 1:
        dx += rng.uniform(-2.1, -0.7) * np.sin(math.pi * ny)
        dy += rng.uniform(0.9, 2.3) * nx * (1.0 - ny)
        sx, sy, d_ang = rng.uniform(1.01, 1.08), rng.uniform(0.93, 0.99), rng.uniform(0.8, 3.0)
    else:
        dx += rng.uniform(-1.4, 1.6) * np.cos(math.pi * ny) * 0.7
        dy += rng.uniform(-2.0, 1.4) * nx * ny
        sx, sy, d_ang = rng.uniform(0.92, 0.99), rng.uniform(1.01, 1.07), rng.uniform(-3.0, -0.6)

    # Soften top peaks on pointy arches
    if ch in "MNAVWmnw":
        dy += rng.uniform(1.0, 2.3) * np.sin(math.pi * nx) * ((1.0 - ny) ** 1.6)

    # Apply calibrated user slant + per-variant micro-angle
    slant_rad = math.radians(metrics["slant_deg"] * 0.55)
    dx += math.tan(slant_rad) * (H_c * 0.5 - yy)

    ang = math.radians(d_ang)
    cx0, cy0 = W_c * 0.5, H_c * 0.5
    rx = (xx - cx0) * math.cos(ang) - (yy - cy0) * math.sin(ang) + cx0
    ry = (xx - cx0) * math.sin(ang) + (yy - cy0) * math.cos(ang) + cy0

    warped = cv2.remap(arr, (rx + dx).astype(np.float32), (ry + dy).astype(np.float32), interpolation=cv2.INTER_LINEAR, borderValue=0)
    nw, nh = max(4, int(round(W_c * sx))), max(4, int(round(H_c * sy)))
    warped = cv2.resize(warped, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return np.clip(warped, 0, 255).astype(np.uint8), sx, sy


def build_3x_variants(metrics, extracted_grid=None, base_size=56, seed=2026):
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed + 101)
    fpath = os.path.join(FONTS_DIR, metrics["matched_skeleton"])
    if not os.path.exists(fpath):
        fpath = os.path.join(FONTS_DIR, "Handlee.ttf")
    font = ImageFont.truetype(fpath, base_size)
    ascent, descent = font.getmetrics()

    all_chars = UPPER + LOWER + EXTRA
    atlas = {}

    for ch in all_chars:
        n_vars = 3 if ch in (UPPER + LOWER) else 2
        variants_list = []

        if extracted_grid and ch in extracted_grid:
            raw_patch = extracted_grid[ch]
            pad = 14
            H_c, W_c = raw_patch.shape[0] + pad * 2, raw_patch.shape[1] + pad * 2
            base_arr = np.zeros((H_c, W_c), dtype=np.uint8)
            base_arr[pad : pad + raw_patch.shape[0], pad : pad + raw_patch.shape[1]] = raw_patch
            base_adv = raw_patch.shape[1] + 4
            base_top_off = -raw_patch.shape[0]
        else:
            bbox = font.getbbox(ch)
            if not bbox:
                continue
            pad = 16
            gw = max(4, bbox[2] - bbox[0])
            gh = max(4, bbox[3] - bbox[1])
            W_c, H_c = gw + pad * 2, gh + pad * 2
            canvas = Image.new("L", (W_c, H_c), 0)
            ImageDraw.Draw(canvas).text((pad - bbox[0], pad - bbox[1]), ch, font=font, fill=255)
            base_arr = np.array(canvas, dtype=np.uint8)
            base_adv = float(font.getlength(ch))
            base_top_off = float(bbox[1] - ascent - pad)

        for v_i in range(n_vars):
            v_arr, sx, sy = deform_glyph_variant(base_arr, ch, v_i, metrics, rng, np_rng)
            # Encode alpha mask as compact grayscale PNG in base64
            pil_g = Image.fromarray(v_arr, mode="L")
            buf = io.BytesIO()
            pil_g.save(buf, format="PNG", optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            variants_list.append({
                "variant": v_i + 1,
                "w": int(v_arr.shape[1]),
                "h": int(v_arr.shape[0]),
                "adv": round(base_adv * sx, 2),
                "top_offset": round(base_top_off * sy, 2),
                "left_pad": round(16 * sx, 2),
                "png_b64": b64,
            })

        atlas[ch] = variants_list

    return {
        "generator": "2.vst",
        "base_size": base_size,
        "uppercase_variants_count": 26 * 3,
        "lowercase_variants_count": 26 * 3,
        "total_letter_variants": 156,
        "metrics": metrics,
        "glyphs": atlas,
    }


def render_variants_sheet(pack, out_jpg):
    """Renders a clean visual proof chart showing all 26 Uppercase x 3 and 26 Lowercase x 3 variants."""
    W_s, H_s = 1420, 1060
    sheet = Image.new("RGB", (W_s, H_s), (248, 247, 243))
    draw = ImageDraw.Draw(sheet)
    f_hdr = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 22) if os.path.exists(r"C:\Windows\Fonts\arialbd.ttf") else ImageFont.load_default()
    f_lbl = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 14) if os.path.exists(r"C:\Windows\Fonts\arial.ttf") else ImageFont.load_default()

    m = pack["metrics"]
    draw.text(
        (28, 18),
        f"2.vst Scanned Handwriting Variant Atlas — 156 Variants (26 Uppercase x 3  +  26 Lowercase x 3)",
        fill=(24, 26, 32),
        font=f_hdr,
    )
    draw.text(
        (28, 48),
        f"Detected Slant: {m['slant_deg']} deg  |  Stroke Width: {m['stroke_width_px']} px  |  Ink: {m['ink_color']}  |  Matched Skeleton: {m['matched_skeleton']}",
        fill=(90, 94, 105),
        font=f_lbl,
    )

    def draw_section(title, chars, y_start):
        draw.text((28, y_start), title, fill=(30, 50, 110), font=f_hdr)
        cols = 7
        cell_w, cell_h = 194, 102
        for idx, ch in enumerate(chars):
            col = idx % cols
            row = idx // cols
            cx = 28 + col * cell_w
            cy = y_start + 34 + row * cell_h
            draw.rounded_rectangle([cx, cy, cx + cell_w - 10, cy + cell_h - 10], radius=6, fill=(255, 255, 255), outline=(212, 214, 220), width=1)
            draw.text((cx + 8, cy + 6), f"'{ch}' (v1, v2, v3)", fill=(120, 124, 135), font=f_lbl)
            draw.line([(cx + 10, cy + 74), (cx + cell_w - 20, cy + 74)], fill=(225, 226, 232), width=1)

            v_list = pack["glyphs"].get(ch, [])
            gx_pos = cx + 18
            for v in v_list:
                raw = base64.b64decode(v["png_b64"])
                g_im = Image.open(io.BytesIO(raw)).convert("L")
                # Scale down slightly to fit 3 variants cleanly in card
                sc = 0.72
                gw_s, gh_s = max(2, int(g_im.width * sc)), max(2, int(g_im.height * sc))
                g_im = g_im.resize((gw_s, gh_s), resample=Image.BICUBIC)
                ink_rgba = Image.new("RGBA", (gw_s, gh_s), (22, 24, 28, 0))
                ink_rgba.putalpha(g_im)
                py = int(cy + 74 + v["top_offset"] * sc)
                px = int(gx_pos - v["left_pad"] * sc * 0.5)
                sheet.paste(ink_rgba, (max(cx + 2, px), max(cy + 16, py)), ink_rgba)
                gx_pos += 52

    draw_section("Uppercase Variants (A - Z  x  3 Variants = 78 Glyphs)", UPPER, 82)
    draw_section("Lowercase Variants (a - z  x  3 Variants = 78 Glyphs)", LOWER, 565)

    os.makedirs(os.path.dirname(os.path.abspath(out_jpg)), exist_ok=True)
    sheet.save(out_jpg, quality=90)


def generate_blank_alphabet_template(out_png):
    """Generates a printable/fillable A-Z & a-z sample grid template for direct contour scanning."""
    W_t, H_t = 1400, 1000
    im = Image.new("RGB", (W_t, H_t), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f_t = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 22) if os.path.exists(r"C:\Windows\Fonts\arialbd.ttf") else ImageFont.load_default()
    f_s = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 14) if os.path.exists(r"C:\Windows\Fonts\arial.ttf") else ImageFont.load_default()
    d.text((40, 24), "2.vst Handwriting Capture Sheet — Write each letter inside its box (A-Z, then a-z)", fill=(30, 30, 35), font=f_t)
    chars = UPPER + LOWER
    cols = 13
    bw, bh = 98, 180
    for i, ch in enumerate(chars):
        c, r = i % cols, i // cols
        x1, y1 = 40 + c * (bw + 4), 80 + r * (bh + 32)
        d.rectangle([x1, y1, x1 + bw, y1 + bh], outline=(200, 205, 215), width=2)
        d.line([(x1 + 6, y1 + 132), (x1 + bw - 6, y1 + 132)], fill=(230, 232, 238), width=1)
        d.text((x1 + 6, y1 - 20), ch, fill=(130, 135, 145), font=f_s)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    im.save(out_png)


def main():
    ap = argparse.ArgumentParser(description="2.vst Handwriting Scanner & 3x (A-Z, a-z) Variant Builder")
    ap.add_argument("--sample", help="Path to user's uploaded handwriting photo.")
    ap.add_argument("--out-json", default="variants_pack.json", help="Output JSON glyph variant pack.")
    ap.add_argument("--out-grid", default="", help="Optional output JPG showing all 156 A-Z & a-z variants.")
    ap.add_argument("--make-template", default="", help="Optional output PNG for a blank fillable A-Z/a-z capture template.")
    args = ap.parse_args()

    if args.make_template:
        generate_blank_alphabet_template(args.make_template)
        print(f"Generated blank alphabet capture template -> {args.make_template}")
        if not args.sample:
            return

    if not args.sample:
        ap.error("--sample is required unless --make-template is used.")

    metrics, diff_img, ink_mask, boxes = extract_ink_and_metrics(args.sample)
    grid_patches = try_segment_alphabet_grid(diff_img, ink_mask, boxes)
    metrics["scan_mode_used"] = "direct_alphabet_grid" if grid_patches else "calibrated_freeform_notes"

    pack = build_3x_variants(metrics, extracted_grid=grid_patches)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(pack, f, indent=2)
    print(f"Saved 156-variant A-Z/a-z pack -> {args.out_json}")
    print(json.dumps(metrics, indent=2))

    if args.out_grid:
        render_variants_sheet(pack, args.out_grid)
        print(f"Saved visual 156-variant proof grid -> {args.out_grid}")


if __name__ == "__main__":
    main()
