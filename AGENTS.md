# Agent README (`AGENTS.md`) — `2.vst`

This repository is built to be operated directly by an **AI coding agent** (such as Google Antigravity, Gemini CLI, Claude Code, or Cursor) as well as humans via `index.html`.

Whenever a user asks you (the agent) to generate handwritten pages or mimic their handwriting using **`2.vst`**, follow this exact 3-step agent protocol:

---

## 1. Scan the User's Handwriting Photo (`156` Variants: `A-Z` × 3 & `a-z` × 3)

Ask the user for a photo of their handwriting if they haven't uploaded one yet, then run:

```bash
python scripts/scan_variants.py \
  --sample "<path_to_user_handwriting_photo>" \
  --out-json "<scratch_dir>/variants_pack.json" \
  --out-grid "<scratch_dir>/variants_grid.jpg"
```

- **What this produces**:
  - `variants_pack.json`: Contains measured stroke physics (`slant_deg`, `stroke_width_px`, `ink_rgb`, `is_cursive`) and **3 distinct organic variants (`v1`, `v2`, `v3`)** for every uppercase letter (`A–Z` = 78) and lowercase letter (`a–z` = 78) — **156 letter variants total** (plus digits and punctuation).
  - `variants_grid.jpg`: Visual proof chart of all 156 variants. Always inspect `variants_grid.jpg` with your image-reading tool to confirm quality.
- *(Optional)* If the user wants direct 1:1 contour extraction of their exact pen strokes for every letter, generate a blank 52-box capture sheet first via:
  `python scripts/scan_variants.py --make-template templates/alphabet_capture_sheet.png`

---

## 2. Prompt the User with the Live Noise & Imperfections Slider

**Never guess Noise or Imperfection levels silently.** Before exporting the final PDF:
1. Copy [`templates/agent_live_slider_widget.html`](./templates/agent_live_slider_widget.html) into your active conversation artifact directory as an HTML artifact (`UserFacing: true`).
2. Embed it inline in chat (`<agent-embed src="file:///<artifact_dir>/agent_live_slider_widget.html"></agent-embed>`) and ask the user to pick their preferred:
   - **Noise (`0%–100%`)**: Photocopy B&W thresholding, black toner dust specks, corner dust clusters, faded ruled lines, staple smudges, and scanner skew.
   - **Imperfections (`0%–100%`)**: Baseline wave bounce, margin drift, non-repeating `v1/v2/v3` variant cycling on consecutive identical letters (e.g., `mm`, `ee`, `SS`), `~~scratch-outs~~`, and `^caret` insertions.

The embedded widget displays **live `<canvas>` output** immediately as they drag both sliders, plus a `3x A-Z/a-z` toggle to inspect the 3 variants per character.

---

## 3. Render the Final Scanned PDF / Image

Once the user confirms their desired `--noise` and `--imperfections` percentages from the slider widget, run:

```bash
python scripts/render_document.py \
  --variants "<scratch_dir>/variants_pack.json" \
  --text "<text_or_path_to_txt_file>" \
  --noise <CHOSEN_NOISE_PCT> \
  --imperfections <CHOSEN_IMPERFECTIONS_PCT> \
  --paper ruled \
  --out "<output_path>.pdf"
```

### Inline Imperfection Markup Rules for Agent-Authored Text
- **Scratched-out mistake**: Wrap each single space-separated word in `~~...~~`, followed by the corrected word:
  - Correct: `"stored across ~~centrall~~ decentralized nodes"`
  - Avoid attaching punctuation to `~~` (write `"( ~~statik~~ static )"`, not `"(~~statik~~"`).
- **Caret superscript insertion**: Prefix a word with `^` (e.g., `"^mutual authentication"`) to draw a small hand-drawn `^` caret on the baseline with the word written above it.
