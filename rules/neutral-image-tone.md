# Neutral Image Tone Rule (2D / Illustration / UI)

When generating images, writing prompts, or implementing image-generation API/tool calls (across **any** provider or tool—including built-in image generators, OpenRouter, Fal, Replicate, ElevenLabs, MCP tools, or custom scripts) for 2D images, illustrations, icons, or UI assets—unless the user explicitly requests warm, sunset, golden-hour, candlelit, or vintage tones:

1. **Always enforce neutral color temperature in prompts:**
   * Explicitly specify `neutral white balance`, `6500K natural daylight`, `true neutral whites`, and `no yellow/sepia tint`.
   * For UI assets and icons, specify `pure #FFFFFF white background` (or transparent) and `neutral studio lighting`.
2. **Post-check & 3-tier threshold action when needed:**
   * Activate the `neutral-image-tone` skill and run `scripts/neutralize_tone.py --analyze`:
     * `action=pass` (`warm_score < 3.0` and `hi_b < 4.0`): Keep as-is.
     * `action=correct` (`warm_score 3.0–9.9` or `hi_b 4.0–8.9`): Fix directly with `neutralize_tone.py` (`--mode auto` / `white-patch` / `clean-bg`).
     * `action=regenerate_same_composition` (`warm_score >= 10.0` or `hi_b >= 9.0`): Re-light via image-to-image edit using the image as reference, strictly keeping all objects, poses, and composition unchanged while shifting only the lighting to neutral 6500K daylight.
