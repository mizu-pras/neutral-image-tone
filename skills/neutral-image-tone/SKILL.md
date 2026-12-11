---
name: neutral-image-tone
description: >-
  Use this skill whenever generating, reviewing, or post-processing 2D images,
  illustrations, icons, or UI assets to prevent and fix the default AI
  warm/yellow tint ("piss filter" / sepia cast), unless the user explicitly
  requests warm, sunset, golden-hour, or vintage lighting.
---

# Neutral Image Tone (2D / Illustration / UI)

AI image generators frequently default to an overly warm, yellow, or amber color
cast due to dataset and RLHF aesthetic bias. Follow this workflow to produce
color-accurate, neutral-toned 2D assets across any image generation provider
(built-in generators, OpenRouter, Fal, Replicate, ElevenLabs, MCP tools, or
custom API scripts).

## 1. Prompting Guidelines (Before Generation)

Unless the user explicitly asks for warm, golden-hour, candlelit, or vintage
tones, include explicit neutral color and lighting anchors in every 2D image
prompt:

* **General 2D / Photography / Hero Images**
  * Include: `neutral white balance, 6500K natural daylight, color-accurate, true neutral whites and grays, crisp modern color grading`
  * Avoid / Negative: `yellow tint, warm sepia wash, golden hour glow, amber filter, vintage yellow cast`
* **Illustrations / Editorial Art**
  * Include: `clean balanced color palette, pure white highlights, neutral cool-to-balanced shadows, modern crisp color rendering, no yellow overlay`
* **UI Assets / Icons / Product Mockups**
  * Include: `pure #FFFFFF white background (or transparent), neutral studio lighting, accurate brand colors, zero warm color cast, clean flat or soft neutral shadows`

## 2. Automated Detection & 3-Tier Decision Thresholds

After generating or receiving 2D images, run the bundled script
[neutralize_tone.py](./scripts/neutralize_tone.py) (self-contained `uv` script
with zero manual dependency setup):

```bash
uv run <skill-dir>/scripts/neutralize_tone.py path/to/image.png --analyze
```

*(If installed globally with CLI symlink, you can also run `neutralize-tone path/to/image.png --analyze`.)*

Follow the returned `action` threshold:

* **`pass`** (`warm_score < 1.5` and `hi_b < 2.0`):
  Already neutral (within human JND threshold). Use the image as-is.
* **`correct`** (`1.5 <= warm_score < 8.0` or `2.0 <= hi_b < 7.0`):
  Safe for direct mathematical post-processing without risking color distortion.
  Proceed to Step 3 below.
* **`regenerate_same_composition`** (`warm_score >= 8.0` or `hi_b >= 7.0`):
  Warm/yellow lighting is baked too deeply for pure math correction. **Do NOT
  over-correct with `gray-world`.** Instead, pass the generated image as an
  **image-to-image / edit reference** to re-light without altering any objects:
  > *"Keep the exact same composition, objects, characters, poses, layout, and fine details completely unchanged. Only adjust the lighting and color temperature to neutral 6500K natural daylight with accurate white balance, crisp neutral whites, and remove all yellow, amber, or golden-hour haze."*
  *(If the provider does not support image-to-image editing, regenerate using the same seed/prompt with stronger neutral color constraints, or fall back to `--mode auto --strength 0.85` as a conservative cap.)*

## 3. Post-Processing Commands (`action=correct`)

* **Balanced default (illustrations & photos — protects vivid colors):**
  ```bash
  uv run <skill-dir>/scripts/neutralize_tone.py image.png --mode auto --strength 0.75
  ```
* **UI / Product shots with off-white highlights:**
  ```bash
  uv run <skill-dir>/scripts/neutralize_tone.py ui.png --mode white-patch --strength 0.7
  ```
* **Icons / UI assets with yellowish background (snap to pure white or transparent):**
  ```bash
  uv run <skill-dir>/scripts/neutralize_tone.py icon.png --mode clean-bg --transparent-bg
  ```
* **Batch process a folder of assets:**
  ```bash
  uv run <skill-dir>/scripts/neutralize_tone.py ./assets --output ./assets_clean --mode auto --strength 0.75
  ```

## 4. Verification

Re-run `--analyze` on the output (or inspect the saved image) to verify that
`warm_score` and `hi_b` improved cleanly without introducing a harsh blue or
magenta cast.
