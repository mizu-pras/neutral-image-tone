# Neutral Image Tone Rule (2D / Illustration / UI)

When generating images, writing prompts, or implementing image-generation API/tool calls (across **any** provider or tool—including built-in image generators, OpenRouter, Fal, Replicate, ElevenLabs, MCP tools, or custom scripts) for 2D images, illustrations, icons, or UI assets—**unless the user requests or the scene naturally calls for a specific lighting mood** (e.g., sunset/dusk, golden hour, sunrise, candlelight/campfire, warm tungsten indoor lighting, vintage/sepia, or cool winter/snow/night):

1. **Always enforce neutral color temperature in prompts:**
   * Explicitly specify `neutral white balance`, `6500K natural daylight`, `true neutral whites`, and `no yellow/sepia tint`.
   * For UI assets and icons, specify `pure #FFFFFF white background` (or transparent) and `neutral studio lighting`.
2. **Respect naturally warm or cool scenes:**
   * For naturally warm scenes (sunset, dusk, candlelight, warm indoor lamp), keep the authentic warm lighting and skip neutralization—do not force `6500K daylight`.
   * For naturally cool scenes (winter/snow, overcast, night/blue hour), preserve the natural cool tones (`neutralize_tone.py` is one-way and never warms up cool images).
3. **Post-check & 3-tier threshold action (for neutral-intent images):**
   * Activate the `neutral-image-tone` skill and run `scripts/neutralize_tone.py --analyze`:
     * `action=pass` (`warm_score < 1.5` and `hi_b < 2.0`): Keep as-is.
     * `action=correct` (`warm_score 1.5–7.9` or `hi_b 2.0–6.9`): Fix directly with `neutralize_tone.py` (`--mode auto` / `white-patch` / `clean-bg`).
     * `action=regenerate_same_composition` (`warm_score >= 8.0` or `hi_b >= 7.0`): Re-light via image-to-image edit using the image as reference, strictly keeping all objects, poses, and composition unchanged while shifting only the lighting to neutral 6500K daylight.
