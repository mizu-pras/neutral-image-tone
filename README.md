# neutral-image-tone

Agent skill, universal rule, and Python CLI tool to prevent and fix the default AI warm/yellow tint ("piss filter" / sepia cast) in 2D images, illustrations, icons, and UI assets.

Works with **Antigravity, Claude Code, Codex, Cursor, OpenCode, and Gemini CLI**—installable **per-project** or **globally**.

## Why This Exists

Most AI image generators default to a warm/yellowish cast due to RLHF aesthetic bias and "golden hour" dominance in web datasets. This package solves it at two levels:

1. **Before generation (Rule):** Enforces `neutral white balance`, `6500K natural daylight`, `true neutral whites`, and `#FFFFFF` / transparent backgrounds in prompts across any provider (built-in generators, OpenRouter, Fal, Replicate, ElevenLabs, MCP tools, or custom scripts).
2. **After generation (3-Tier Thresholds + CLI):** Analyzes the output in CIE LAB color space and recommends the right action:

| Action | Threshold | What to do |
| :--- | :--- | :--- |
| **`pass`** | `warm_score < 1.5` and `hi_b < 2.0` | Already neutral (within human JND). Use as-is. |
| **`correct`** | `warm_score 1.5–7.9` or `hi_b 2.0–6.9` | Fix directly with `neutralize_tone.py` (`auto` / `white-patch` / `clean-bg`). |
| **`regenerate_same_composition`** | `warm_score >= 8.0` or `hi_b >= 7.0` | Re-light via image-to-image edit using the image as reference, keeping all objects & composition unchanged while shifting lighting to 6500K daylight. |

> **Naturally warm or cool scenes:** The rule & skill automatically respect scenes whose lighting is naturally warm (sunset/dusk, candlelight, cozy tungsten, vintage) or cool (winter/snow, overcast, night). In addition, `neutralize_tone.py` is one-way (only reducing yellow `b* > 0` casts), so cool images always pass untouched.

---

## Installation

### Option 1: Install via `npx skills` (Project or Global)
```bash
# Specific project
npx skills add mizu-pras/neutral-image-tone

# Global
npx skills add mizu-pras/neutral-image-tone -g
```

### Option 2: Install via `install.sh` (Includes Skill + Rule + CLI)
Clone this repo, then run:

```bash
# Install into a specific project (all supported agents)
./install.sh --project /path/to/your-project

# Install into a specific project for chosen agents only
./install.sh --project /path/to/your-project --agents antigravity,claude,cursor

# Install skill only (without modifying AGENTS.md / CLAUDE.md)
./install.sh --project /path/to/your-project --skill-only

# Install globally for all agents + global `neutralize-tone` CLI
./install.sh --global

# Clean uninstall
./install.sh --project /path/to/your-project --uninstall
./install.sh --global --uninstall
```

> Rule injection uses idempotent markers (`<!-- neutral-image-tone:start -->` ... `<!-- neutral-image-tone:end -->`), so existing rules in `AGENTS.md`, `CLAUDE.md`, or `GEMINI.md` are never overwritten.

---

## CLI Usage (`neutralize_tone.py`)

Requires [`uv`](https://docs.astral.sh/uv/) (automatically installs `pillow` and `numpy` on first run):

```bash
# 1. Analyze an image and get recommended action (add --json for machine-readable output)
uv run skills/neutral-image-tone/scripts/neutralize_tone.py image.png --analyze --json

# 2. Gentle auto neutralization (protects vivid illustration/brand colors)
uv run skills/neutral-image-tone/scripts/neutralize_tone.py image.png --mode auto --strength 0.75

# 3. White-patch calibration (great for UI mockups & white highlights)
uv run skills/neutral-image-tone/scripts/neutralize_tone.py ui.png --mode white-patch --strength 0.7

# 4. Clean border-connected yellowish UI background to pure white or transparent PNG
#    (preserves interior whites; .jpg inputs are saved as .png when --transparent-bg is set)
uv run skills/neutral-image-tone/scripts/neutralize_tone.py icon.png --mode clean-bg --transparent-bg

# 5. Batch process an entire directory
uv run skills/neutral-image-tone/scripts/neutralize_tone.py ./assets -o ./assets_clean
```

## Repository Structure

```text
neutral-image-tone/
├── install.sh                                   # Project & global multi-agent installer
├── rules/
│   └── neutral-image-tone.md                    # Universal agent rule block
├── skills/
│   └── neutral-image-tone/
│       ├── SKILL.md                             # Standard Agent Skill definition
│       └── scripts/
│           └── neutralize_tone.py               # CIE LAB warm-cast analyzer & neutralizer
└── tests/
    └── test_neutralize_tone.py                  # Unit & CLI verification tests
```

## License

MIT
