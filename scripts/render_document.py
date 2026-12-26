#!/usr/bin/env python3
"""
2.vst — Multi-Variant Document Renderer with Noise & Imperfections Controls.

Renders handwritten pages using the 3 scanned variants (v1, v2, v3) per letter
from `variants_pack.json`, modulated by user-chosen `--noise` (0-100) and
`--imperfections` (0-100) slider values. Never repeats the exact same variant
back-to-back on double letters (e.g. 'mm', 'll', 'ee', 'SS').
"""
import argparse
import base64
import io
import json
import math
import os
import random
import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFilter

W, H = 1400, 1860
MARGIN_X = 176
HEADER_Y = 170
LINE_START_Y = 232
LINE_STEP = 58
NUM_LINES = 26


def decode_atlas(pack):
    decoded = {}
    for ch, vlist in pack["glyphs"].items():
        items = []
        for v in vlist:
            raw = base64.b64decode(v["png_b64"])
            mask = Image.open(io.BytesIO(raw)).convert("L")
            items.append({**v, "mask": mask})
        decoded[ch] = items
    return decoded


def render_page(pack, atlas, text_lines, noise_pct=45.0, imperf_pct=40.0, paper="ruled", bw_scan=True, seed=101):
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed + 500)
    n_lvl = max(0.0, min(1.5, noise_pct / 100.0))
    i_lvl = max(0.0, min(1.5, imperf_pct / 100.0))

    # 1. Paper layer
    paper_arr = np.full((H, W), 236.0, dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for _ in range(3):
        cx, cy = rng.uniform(0.15, 0.85) * W, rng.uniform(0.15, 0.85) * H
        rad = rng.uniform(0.30, 0.65) * W
        amp = rng.uniform(-22.0, 24.0) * (0.35 + 0.85 * n_lvl)
        paper_arr += amp * np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad ** 2)))
    paper_arr += np_rng.normal(0, 1.5 + 4.0 * n_lvl, (H, W)).astype(np.float32)
    pil_sheet = Image.fromarray(np.clip(paper_arr, 0, 255).astype(np.uint8), mode="L").convert("RGBA")

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    if paper == "ruled":
        for r in range(NUM_LINES):
            ly = LINE_START_Y + r * LINE_STEP
            od.line([(0, ly), (W, ly)], fill=(95, 95, 95, int(rng.uniform(46, 68))), width=2)
        od.line([(0, HEADER_Y), (W, HEADER_Y)], fill=(58, 58, 58, 145), width=2)
        od.line([(0, HEADER_Y + 7), (W, HEADER_Y + 7)], fill=(58, 58, 58, 145), width=2)
        od.line([(MARGIN_X, 0), (MARGIN_X, H)], fill=(58, 58, 58, 145), width=2)
        od.line([(MARGIN_X + 7, 0), (MARGIN_X + 7, H)], fill=(58, 58, 58, 145), width=2)
    elif paper == "plain_margin":
        od.line([(0, HEADER_Y), (W, HEADER_Y)], fill=(35, 35, 38, 210), width=3)
        od.line([(MARGIN_X, 0), (MARGIN_X, H)], fill=(35, 35, 38, 210), width=3)

    sheet_rgba = Image.alpha_composite(pil_sheet, ov)
    ink_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ink_draw = ImageDraw.Draw(ink_layer)
    ink_col = tuple(pack["metrics"].get("ink_rgb", [24, 24, 28]))

    scale = 0.76
    base_sz = pack["base_size"] * scale
    space_w = base_sz * 0.60

    # Word-wrap paragraphs across ruled lines
    wrapped_rows = []
    max_line_w = W - MARGIN_X - 110
    for para in text_lines:
        if not para.strip():
            wrapped_rows.append([])
            continue
        words = para.strip().split(" ")
        cur, cw = [], 0.0
        for w in words:
            clean = w.replace("~~", "").lstrip("^")
            ww = sum(atlas.get(c, [{"adv": 26}])[0]["adv"] * scale for c in clean)
            if cur and (cw + space_w + ww > max_line_w + rng.uniform(-35 * i_lvl, 20 * i_lvl)):
                wrapped_rows.append(cur)
                cur, cw = [w], ww
            else:
                cw = ww if not cur else cw + space_w + ww
                cur.append(w)
        if cur:
            wrapped_rows.append(cur)

    last_variant_for_char = {}

    for row_idx, lwords in enumerate(wrapped_rows[:NUM_LINES]):
        if not lwords:
            continue
        by = LINE_START_Y + row_idx * LINE_STEP - 3 + rng.uniform(-4.5 * i_lvl, 4.5 * i_lvl)
        cx = MARGIN_X + 28 + rng.uniform(-12 * i_lvl, 18 * i_lvl)
        phase = rng.uniform(0, 6.28)
        slope = rng.uniform(-0.006 * i_lvl, 0.005 * i_lvl)

        for raw_w in lwords:
            is_strike = raw_w.startswith("~~") and raw_w.endswith("~~") and len(raw_w) > 4
            word = raw_w[2:-2] if is_strike else raw_w
            is_sup = word.startswith("^") and len(word) > 1
            if is_sup:
                word = word[1:]

            wy = by + (4.2 * i_lvl) * math.sin((cx / 210.0) + phase) + slope * (cx - MARGIN_X) + rng.uniform(-2.8 * i_lvl, 2.8 * i_lvl)
            w_sc = scale * rng.uniform(1.0 - 0.08 * i_lvl, 1.0 + 0.08 * i_lvl)

            if is_sup:
                ink_draw.line([(cx - 3, wy + 1), (cx + 3, wy - 9), (cx + 9, wy + 1)], fill=(*ink_col, 230), width=2)
                wy -= 22
                w_sc *= 0.80

            w_start_x = cx
            for ch in word:
                vlist = atlas.get(ch)
                if not vlist:
                    cx += base_sz * 0.42
                    continue
                # Cycle/randomize across the 3 variants, guaranteeing consecutive identical letters never use the same variant!
                prev_v = last_variant_for_char.get(ch, -1)
                choices = [idx for idx in range(len(vlist)) if idx != prev_v] or [0]
                chosen_idx = rng.choice(choices)
                last_variant_for_char[ch] = chosen_idx
                v = vlist[chosen_idx]

                gw = max(2, int(round(v["w"] * w_sc)))
                gh = max(2, int(round(v["h"] * w_sc)))
                mask_s = v["mask"].resize((gw, gh), resample=Image.BICUBIC)
                # Modulate ink alpha slightly with imperfection level
                alpha_mult = rng.uniform(max(0.68, 0.94 - 0.25 * i_lvl), 1.0)
                if alpha_mult < 0.99:
                    mask_s = Image.fromarray((np.array(mask_s, dtype=np.float32) * alpha_mult).astype(np.uint8), mode="L")

                g_rgba = Image.new("RGBA", (gw, gh), (*ink_col, 0))
                g_rgba.putalpha(mask_s)
                px = int(round(cx - v["left_pad"] * w_sc))
                py = int(round(wy + v["top_offset"] * w_sc + rng.uniform(-2.4 * i_lvl, 2.4 * i_lvl)))
                ink_layer.alpha_composite(g_rgba, (max(0, px), max(0, py)))
                cx += v["adv"] * w_sc + rng.uniform(-1.0 * i_lvl, 2.2 * i_lvl)

            if is_strike:
                ym = wy - base_sz * 0.24
                ink_draw.line([(w_start_x - 4, ym + 3), (cx + 4, ym - 4)], fill=(*ink_col, 235), width=3)
                ink_draw.line([(w_start_x - 2, ym - 4), (cx + 3, ym + 3)], fill=(*ink_col, 230), width=2)

            cx += space_w * rng.uniform(max(0.65, 0.90 - 0.25 * i_lvl), 1.05 + 0.45 * i_lvl)

    merged = Image.alpha_composite(sheet_rgba, ink_layer)

    if not bw_scan:
        return merged.convert("RGB")

    # Photocopy B&W threshold + noise specks controlled by noise_pct!
    gray = np.array(merged.convert("L"), dtype=np.float32)
    bg = cv2.GaussianBlur(gray, (0, 0), sigmaX=40, sigmaY=40)
    norm = (gray / (bg + 1e-4)) * 255.0
    out_u8 = np.clip((norm - 172.0) * (255.0 / (238.0 - 172.0)), 0, 255).astype(np.uint8)

    num_dots = int(round(95 * n_lvl))
    for _ in range(num_dots):
        dx = rng.randint(8, W - 8)
        dy = rng.randint(8, H - 8)
        cv2.circle(out_u8, (dx, dy), rng.choice([1, 1, 2, 2, 3]), rng.randint(10, 85), -1)
        if rng.random() < 0.25 * n_lvl:
            for _ in range(rng.randint(2, 5)):
                ox, oy = dx + rng.randint(-15, 15), dy + rng.randint(-15, 15)
                if 0 <= ox < W and 0 <= oy < H:
                    cv2.circle(out_u8, (ox, oy), 1, rng.randint(20, 95), -1)

    if n_lvl > 0.12:
        skew = n_lvl * 9.0
        dx1, dy1 = rng.uniform(-skew, skew), rng.uniform(-skew, skew)
        M = cv2.getPerspectiveTransform(
            np.float32([[0, 0], [W, 0], [W, H], [0, H]]),
            np.float32([[dx1, dy1], [W - dx1 * 0.6, -dy1 * 0.5], [W - dx1, H + dy1], [dx1 * 0.5, H - dy1 * 0.5]]),
        )
        out_u8 = cv2.warpPerspective(out_u8, M, (W, H), borderMode=cv2.BORDER_CONSTANT, borderValue=30)

    pil_out = Image.fromarray(out_u8, mode="L")
    if n_lvl > 0.2:
        pil_out = pil_out.filter(ImageFilter.GaussianBlur(radius=0.25 + 0.45 * n_lvl))
    return pil_out.convert("RGB")


def main():
    ap = argparse.ArgumentParser(description="Render handwritten PDF/PNG from 2.vst 3-variant glyph pack.")
    ap.add_argument("--variants", required=True, help="Path to variants_pack.json.")
    ap.add_argument("--text", default="Emerging Technologies Assignment\nBlockchain stores transaction records across ~~centrall~~ decentralized peer nodes.\nData Science extracts ^actionable insights from large-scale unstructured datasets.", help="Text or path to .txt file.")
    ap.add_argument("--noise", type=float, default=45.0, help="Noise percentage (0-100).")
    ap.add_argument("--imperfections", type=float, default=40.0, help="Imperfections percentage (0-100).")
    ap.add_argument("--paper", choices=["ruled", "plain_margin", "blank"], default="ruled")
    ap.add_argument("--color", action="store_true", help="Keep color scan instead of B&W photocopy.")
    ap.add_argument("--out", required=True, help="Output .pdf or .jpg/.png path.")
    args = ap.parse_args()

    with open(args.variants, "r", encoding="utf-8") as f:
        pack = json.load(f)
    atlas = decode_atlas(pack)

    raw_txt = open(args.text, "r", encoding="utf-8").read() if os.path.exists(args.text) else args.text.replace("\\n", "\n")
    lines = raw_txt.splitlines()

    img = render_page(pack, atlas, lines, noise_pct=args.noise, imperf_pct=args.imperfections, paper=args.paper, bw_scan=not args.color)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)

    if args.out.lower().endswith(".pdf"):
        jpg_q = max(30, int(88 - args.noise * 0.48))
        doc = pymupdf.open()
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpg_q)
        pw, ph = 595.0, 595.0 * (H / W)
        page = doc.new_page(width=pw, height=ph)
        page.insert_image(pymupdf.Rect(0, 0, pw, ph), stream=buf.getvalue())
        doc.save(args.out)
        doc.close()
    else:
        img.save(args.out, quality=max(35, int(90 - args.noise * 0.45)))
    print(f"Rendered output (noise={args.noise}%, imperfections={args.imperfections}%) -> {args.out}")


if __name__ == "__main__":
    main()
