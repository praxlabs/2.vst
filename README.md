# `2.vst` — Handwriting Sample Scanner & 3× Letter Variant Engine

**`2.vst`** scans an uploaded photo of a user's handwriting, extracts stroke physics (slant angle, stroke width, ink color, cursive connectivity—or directly segments a 52-box `A–Z` / `a–z` capture grid), and generates **3 distinct organic variants (`v1`, `v2`, `v3`) for every uppercase (`A–Z` = 78) and lowercase (`a–z` = 78) letter (156 total letter variants)**.

It ships as **both**:
1. **An interactive Live Browser Studio (`index.html`)** with **Noise** & **Imperfections** sliders that render live scanned page output at 60fps.
2. **An AI Agent Skill (`SKILL.md` + Python CLI)** where the agent scans the user's handwriting photo, prompts the user with an inline **Noise & Imperfections slider widget** showing live output right inside chat, and renders multi-page scanned PDFs.

---

## Features

- **156 Letter Variants (`26 A–Z × 3` + `26 a–z × 3`)**: Consecutive identical letters (such as `mm` in *immutable* or `SS` in *ASSIGNMENT*) automatically cycle across distinct variants so two adjacent letters never look copy-pasted.
- **Dual-Mode Handwriting Scanner (`scripts/scan_variants.py`)**:
  - **Freeform Notes Photo**: Strips ruled notebook lines via horizontal morphological opening, measures slant angle via Sobel gradient orientation histograms, estimates pen thickness via distance transforms, and synthesizes 3 calibrated elastic variants per letter.
  - **Direct Alphabet Grid Sheet**: Run `--make-template templates/capture_sheet.png` to generate a 52-box `A–Z / a–z` sheet; scanning a filled sheet segments the user's real drawn pen contours directly.
- **Interactive Noise & Imperfections Sliders**:
  - **Noise (`0–100%`)**: Controls B&W photocopy adaptive thresholding, black toner dust specks, corner speckle clusters, faded ruled lines, staple smudges, and scanner perspective skew.
  - **Imperfections (`0–100%`)**: Controls baseline wave bounce, left-margin drift, word-level tilt/scale jitter, `~~scratch-out~~` mistakes, and `^caret` superscript insertions.

---

## Quick Start

### 1. Live Web Studio (Zero Backend)
Open `index.html` in any browser (or deploy directly via GitHub Pages):
- Upload any handwriting photo
- Inspect all **156 (`A–Z` & `a–z` × 3) variants**
- Drag the **Noise** and **Imperfections** sliders to preview live scanned output and export PNGs

### 2. Python CLI & Agent Workflow

```bash
pip install -r requirements.txt

# 1. Scan a handwriting photo & generate 3 variants per A-Z and a-z letter (156 variants)
python scripts/scan_variants.py \
  --sample my_notes.jpg \
  --out-json output/variants_pack.json \
  --out-grid output/variants_grid.jpg

# 2. Render a scanned PDF at chosen Noise & Imperfections slider levels
python scripts/render_document.py \
  --variants output/variants_pack.json \
  --text "Blockchain stores verified records across ~~centrall~~ decentralized nodes with ^mutual auth." \
  --noise 45 \
  --imperfections 42 \
  --paper ruled \
  --out output/scanned_assignment.pdf
```

### 3. Using as an Agent Skill (Antigravity / `.agents/skills`)
Clone `2.vst` into your workspace or skills directory (`~/.gemini/config/skills/2-vst` or `.agents/skills/2-vst`). When triggered, the agent follows [SKILL.md](./SKILL.md) to scan your handwriting sample, embed the live [agent_live_slider_widget.html](./templates/agent_live_slider_widget.html) slider in chat, and render your final PDF.

---

## License

MIT License (bundled base skeleton fonts under SIL Open Font License 1.1 / Apache 2.0).
