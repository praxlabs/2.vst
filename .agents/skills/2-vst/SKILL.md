---
name: 2-vst
description: >-
  Scans a user's uploaded handwriting sample photo, generates 3 distinct variants
  of every lowercase (a-z) and uppercase (A-Z) letter (156 variants), and prompts
  the user with an interactive slider for Noise and Imperfections with live
  handwritten page output before exporting scanned PDFs.
---

# 2.vst — Handwriting Scanner, 3x Letter Variant Engine & Live Noise Slider

Follow this 3-step workflow whenever a user uploads a handwriting sample and wants handwritten pages generated in their style:

## Step 1: Scan the Handwriting Sample & Build 3x (`A-Z`, `a-z`) Variants

Run [scan_variants.py](./scripts/scan_variants.py) on the user's uploaded handwriting photo to extract ink color, stroke thickness, and slant angle (or segment an `A-Z` / `a-z` capture grid directly) and create **3 distinct organic variants (`v1, v2, v3`) for every uppercase (`A-Z` = 78) and lowercase (`a-z` = 78) letter**:

```bash
python scripts/scan_variants.py \
  --sample "<path_to_user_handwriting.jpg>" \
  --out-json "<work_dir>/variants_pack.json" \
  --out-grid "<work_dir>/variants_grid.jpg"
```

Inspect `<work_dir>/variants_grid.jpg` via `read_file` to verify the 156 letter variants match the user's slant and stroke weight.

## Step 2: Ask How Much Noise & Imperfections via a Live Output Slider

Before rendering the final PDF, **always present an interactive inline slider widget** (copy/adapt [templates/agent_live_slider_widget.html](./templates/agent_live_slider_widget.html) into your conversation's artifact directory and embed it with `<agent-embed>`) so the user can drag:
- **Noise (`0%–100%`)**: Photocopy B&W thresholding, black toner dust specks, faded ruled lines, corner smudges, and scan skew.
- **Imperfections (`0%–100%`)**: Baseline bounce, margin drift, non-repeating `v1/v2/v3` letter selection, `~~scratch-outs~~`, and `^caret` insertions.

The widget renders **live handwritten `<canvas>` output** in real time as the user adjusts both sliders.

## Step 3: Render Final PDF at the User's Chosen Slider Values

Once the user confirms their preferred Noise % and Imperfections % from the live preview, run [render_document.py](./scripts/render_document.py):

```bash
python scripts/render_document.py \
  --variants "<work_dir>/variants_pack.json" \
  --text "<path_to_text_or_inline_string>" \
  --noise 45 \
  --imperfections 42 \
  --paper ruled \
  --out "<output_path>.pdf"
```
