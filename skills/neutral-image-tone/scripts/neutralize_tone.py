#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy>=1.26",
#   "pillow>=10.0",
# ]
# ///
"""Neutralize AI warm/yellow tint in 2D images, illustrations, and UI assets.

Usage examples:
  # Analyze an image for warm/yellow cast
  uv run neutralize_tone.py input.png --analyze

  # Auto-neutralize warm tint (writes input_neutral.png)
  uv run neutralize_tone.py input.png

  # Stronger neutralization with white-patch calibration (good for UI / white backgrounds)
  uv run neutralize_tone.py input.png --mode white-patch --strength 0.7

  # Snap off-white/yellowish UI background to pure white or transparent
  uv run neutralize_tone.py icon.png --mode clean-bg --transparent-bg

  # Batch process a directory
  uv run neutralize_tone.py ./assets --output ./assets_clean --strength 0.6
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageCms, ImageOps

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def rgb_to_lab_approx(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB float32 [0, 1] to CIE LAB (D65)."""
    # sRGB to linear RGB
    mask = rgb > 0.04045
    lin = np.where(mask, ((rgb + 0.055) / 1.055) ** 2.4, rgb / 12.92)

    # Linear RGB to XYZ (D65)
    x = lin[..., 0] * 0.4124564 + lin[..., 1] * 0.3575761 + lin[..., 2] * 0.1804375
    y = lin[..., 0] * 0.2126729 + lin[..., 1] * 0.7151522 + lin[..., 2] * 0.0721750
    z = lin[..., 0] * 0.0193339 + lin[..., 1] * 0.1191920 + lin[..., 2] * 0.9503041

    # Normalize by D65 reference white
    x /= 0.95047
    z /= 1.08883

    eps = 0.008856
    kappa = 903.3

    def f(t: np.ndarray) -> np.ndarray:
        return np.where(t > eps, np.cbrt(np.maximum(t, 0.0)), (kappa * t + 16.0) / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b = 200.0 * (fy - fz)
    return np.stack([L, a, b], axis=-1)


def lab_to_rgb_approx(lab: np.ndarray) -> np.ndarray:
    """Convert CIE LAB (D65) to sRGB float32 [0, 1]."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    fy = (L + 16.0) / 116.0
    fx = a / 500.0 + fy
    fz = fy - b / 200.0

    eps = 0.008856
    kappa = 903.3

    def finv(t: np.ndarray) -> np.ndarray:
        t3 = t ** 3
        return np.where(t3 > eps, t3, (116.0 * t - 16.0) / kappa)

    x = finv(fx) * 0.95047
    y = np.where(L > kappa * eps, ((L + 16.0) / 116.0) ** 3, L / kappa)
    z = finv(fz) * 1.08883

    # XYZ to linear RGB
    r = x * 3.2404542 + y * -1.5371385 + z * -0.4985314
    g = x * -0.9692660 + y * 1.8760108 + z * 0.0415560
    bl = x * 0.0556434 + y * -0.2040259 + z * 1.0572252

    lin = np.clip(np.stack([r, g, bl], axis=-1), 0.0, 1.0)
    srgb = np.where(lin > 0.0031308, 1.055 * (lin ** (1.0 / 2.4)) - 0.055, 12.92 * lin)
    return np.clip(srgb, 0.0, 1.0)


def load_image_srgb(src: Path, require_alpha: bool = False) -> tuple[np.ndarray, np.ndarray | None]:
    """Load an image with EXIF orientation applied and ICC profile converted to sRGB."""
    img = Image.open(src)
    img = ImageOps.exif_transpose(img)
    has_alpha = img.mode in ("RGBA", "LA") or ("transparency" in img.info)
    target_mode = "RGBA" if (has_alpha or require_alpha) else "RGB"

    icc = img.info.get("icc_profile")
    if icc:
        try:
            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            srgb_profile = ImageCms.createProfile("sRGB")
            converted = ImageCms.profileToProfile(img, src_profile, srgb_profile, outputMode=target_mode)
            if converted is not None:
                img = converted
        except Exception:
            img = img.convert(target_mode)
    else:
        img = img.convert(target_mode)

    if img.mode != target_mode:
        img = img.convert(target_mode)

    arr = np.asarray(img, dtype=np.float32) / 255.0
    rgb = arr[..., :3]
    alpha = arr[..., 3] if arr.shape[-1] == 4 else None
    return rgb, alpha


def analyze_image(rgb: np.ndarray, alpha: np.ndarray | None) -> dict[str, float | str]:
    """Measure warm/yellow color cast on visible pixels."""
    if alpha is not None:
        mask = alpha > 0.1
        pixels = rgb[mask] if np.any(mask) else rgb.reshape(-1, 3)
    else:
        pixels = rgb.reshape(-1, 3)

    r_mean, g_mean, b_mean = pixels.mean(axis=0)
    lab = rgb_to_lab_approx(pixels.reshape(-1, 1, 3)).reshape(-1, 3)
    l_mean, a_mean, b_lab_mean = lab.mean(axis=0)

    # Inspect near-neutral highlight pixels (top 15% luminance, L >= 30, chroma < 30).
    # Chroma < 30 accommodates strong yellow casts on white surfaces while excluding
    # vivid yellow/orange artwork objects.
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    l_thresh = max(30.0, float(np.percentile(lab[:, 0], 85)))
    hi_mask = (lab[:, 0] >= l_thresh) & (chroma < 30.0)
    has_neutral_ref = True

    if np.any(hi_mask):
        hi_b = float(lab[hi_mask, 2].mean())
    else:
        # Fallback for dark-mode UIs or low-key scenes: look for midtone near-neutrals
        mid_neutral = (lab[:, 0] >= 15.0) & (chroma < 25.0)
        if np.any(mid_neutral):
            hi_b = float(lab[mid_neutral, 2].mean())
        else:
            # No neutral reference pixels at all (e.g., vivid yellow subject on pure black)
            hi_b = 0.0
            has_neutral_ref = False

    # Warmth index: positive b* means yellow bias; highlight b* separates lighting tint from natural scene colors
    if not has_neutral_ref:
        warm_score = 0.0
        severity = "no_neutral_reference"
        action = "pass"
    else:
        warm_score = max(0.0, 0.6 * hi_b + 0.4 * float(b_lab_mean))
        if warm_score >= 8.0 or hi_b >= 7.0:
            severity = "strong_warm_cast"
            action = "regenerate_same_composition"
        elif warm_score >= 1.5 or hi_b >= 2.0:
            severity = "moderate_warm_cast" if warm_score >= 4.5 else "mild_warm_cast"
            action = "correct"
        else:
            severity = "neutral_or_cool"
            action = "pass"

    return {
        "r_mean": float(r_mean * 255.0),
        "g_mean": float(g_mean * 255.0),
        "b_mean": float(b_mean * 255.0),
        "lab_L": float(l_mean),
        "lab_a": float(a_mean),
        "lab_b": float(b_lab_mean),
        "highlight_lab_b": hi_b,
        "warm_score": float(warm_score),
        "severity": severity,
        "action": action,
    }


def neutralize_auto(rgb: np.ndarray, alpha: np.ndarray | None, strength: float) -> np.ndarray:
    """Gentle LAB b* warm-cast removal + highlight white-balance blend.

    Only cools down positive (yellow) b* casts so already-neutral or cool images
    are not over-corrected.
    """
    stats = analyze_image(rgb, alpha)
    b_shift = max(0.0, float(stats["highlight_lab_b"]))
    global_b = max(0.0, float(stats["lab_b"]))

    # Target shift: prioritize removing yellow cast from highlights/midtones
    effective_b_shift = min(18.0, (0.65 * b_shift + 0.35 * global_b)) * strength
    if effective_b_shift < 0.3:
        return rgb

    lab = rgb_to_lab_approx(rgb)
    # Slightly stronger correction on low-chroma / neutral regions so vivid yellows stay natural
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    weight = np.clip(1.0 - (chroma / 65.0) * 0.45, 0.55, 1.0)

    lab[..., 2] = lab[..., 2] - effective_b_shift * weight
    # Subtle green/magenta balance if a* also drifted warm-red in highlights
    if float(stats["lab_a"]) > 3.0:
        lab[..., 1] = lab[..., 1] - min(4.0, float(stats["lab_a"]) * 0.25) * strength * weight

    return lab_to_rgb_approx(lab)


def neutralize_white_patch(rgb: np.ndarray, alpha: np.ndarray | None, strength: float) -> np.ndarray:
    """Calibrate RGB gains using the brightest near-neutral pixels (98th percentile)."""
    if alpha is not None:
        mask = alpha > 0.1
        pixels = rgb[mask] if np.any(mask) else rgb.reshape(-1, 3)
    else:
        pixels = rgb.reshape(-1, 3)

    # Filter to near-neutral pixels first so vivid colored highlights do not skew white estimation
    lab = rgb_to_lab_approx(pixels.reshape(-1, 1, 3)).reshape(-1, 3)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    neutral_pixels = pixels[chroma < 30.0]
    candidates = neutral_pixels if len(neutral_pixels) > 0 else pixels

    # Pick brightest 2% near-neutral pixels (98th percentile) to estimate illuminant white
    lum = 0.2126 * candidates[:, 0] + 0.7152 * candidates[:, 1] + 0.0722 * candidates[:, 2]
    thresh = np.percentile(lum, 98)
    bright = candidates[lum >= thresh]
    white_est = np.maximum(bright.mean(axis=0), 1e-4)

    target = float(white_est.mean())
    gains = np.clip(target / white_est, 0.75, 1.35)
    blended_gains = 1.0 + (gains - 1.0) * strength
    return np.clip(rgb * blended_gains[None, None, :], 0.0, 1.0)


def neutralize_gray_world(rgb: np.ndarray, alpha: np.ndarray | None, strength: float) -> np.ndarray:
    """Classic gray-world white balance blended by strength."""
    if alpha is not None:
        mask = alpha > 0.1
        pixels = rgb[mask] if np.any(mask) else rgb.reshape(-1, 3)
    else:
        pixels = rgb.reshape(-1, 3)

    means = np.maximum(pixels.mean(axis=0), 1e-4)
    gray = float(means.mean())
    gains = np.clip(gray / means, 0.75, 1.35)
    blended_gains = 1.0 + (gains - 1.0) * strength
    return np.clip(rgb * blended_gains[None, None, :], 0.0, 1.0)


def _border_connected_mask(candidate_mask: np.ndarray) -> np.ndarray:
    """Return subset of candidate_mask connected to any outer image border (4-connected)."""
    h, w = candidate_mask.shape
    if h == 0 or w == 0 or not np.any(candidate_mask):
        return np.zeros((h, w), dtype=bool)

    cand = candidate_mask.tolist()
    visited = [[False] * w for _ in range(h)]
    stack: list[tuple[int, int]] = []

    # Seed from all 4 outer borders
    for x in range(w):
        if cand[0][x]:
            stack.append((0, x))
        if h > 1 and cand[h - 1][x]:
            stack.append((h - 1, x))
    for y in range(1, h - 1):
        if cand[y][0]:
            stack.append((y, 0))
        if w > 1 and cand[y][w - 1]:
            stack.append((y, w - 1))

    # Iterative scanline flood fill (fast, deterministic, no recursion limit)
    while stack:
        y, x = stack.pop()
        if visited[y][x] or not cand[y][x]:
            continue

        row_cand = cand[y]
        row_vis = visited[y]
        x0 = x
        while x0 > 0 and row_cand[x0 - 1] and not row_vis[x0 - 1]:
            x0 -= 1
        x1 = x
        while x1 + 1 < w and row_cand[x1 + 1] and not row_vis[x1 + 1]:
            x1 += 1

        for cx in range(x0, x1 + 1):
            row_vis[cx] = True

        for ny in (y - 1, y + 1):
            if 0 <= ny < h:
                nrow_cand = cand[ny]
                nrow_vis = visited[ny]
                in_span = False
                for cx in range(x0, x1 + 1):
                    if nrow_cand[cx] and not nrow_vis[cx]:
                        if not in_span:
                            stack.append((ny, cx))
                            in_span = True
                    else:
                        in_span = False

    return np.asarray(visited, dtype=bool)


def _dilate_mask(mask: np.ndarray, radius: int = 2) -> np.ndarray:
    """Dilate a boolean mask by `radius` pixels using pure NumPy."""
    out = mask.copy()
    for _ in range(radius):
        padded = np.pad(out, 1, mode="constant", constant_values=False)
        out = (
            padded[1:-1, 1:-1]
            | padded[:-2, 1:-1]
            | padded[2:, 1:-1]
            | padded[1:-1, :-2]
            | padded[1:-1, 2:]
        )
    return out


def clean_offwhite_bg(
    rgb: np.ndarray,
    alpha: np.ndarray | None,
    threshold: float = 0.88,
    transparent_bg: bool = False,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Snap border-connected near-white/yellowish off-white background pixels to pure white or transparent."""
    lab = rgb_to_lab_approx(rgb)
    L = lab[..., 0] / 100.0
    chroma = np.hypot(lab[..., 1], lab[..., 2])

    # Off-white / yellowish background: high lightness + low-to-moderate warm chroma,
    # restricted to regions connected to the outer border so interior whites stay intact.
    warm_neutral = (chroma <= 18.0) & (lab[..., 2] >= -3.0)
    candidate_bg = (L >= threshold) & warm_neutral
    bg_mask = _border_connected_mask(candidate_bg)

    out_rgb = rgb.copy()
    out_alpha = alpha.copy() if alpha is not None else np.ones(rgb.shape[:2], dtype=np.float32)

    if transparent_bg:
        # Soft feathering only on border-adjacent pixels matching the same off-white/warm criteria
        edge_zone = _dilate_mask(bg_mask, radius=2) & ~bg_mask
        soft = np.clip((L - (threshold - 0.05)) / 0.05, 0.0, 1.0)
        feather_mask = edge_zone & warm_neutral & (L > threshold - 0.05)
        fade = np.where(bg_mask, 0.0, np.where(feather_mask, 1.0 - soft, 1.0))
        out_alpha = np.minimum(out_alpha, fade)
        return out_rgb, out_alpha
    else:
        out_rgb[bg_mask] = 1.0
        return out_rgb, alpha


def process_file(
    src: Path,
    dst: Path | None,
    mode: str,
    strength: float,
    analyze_only: bool,
    bg_threshold: float,
    transparent_bg: bool,
    json_output: bool = False,
) -> dict[str, object]:
    rgb, alpha = load_image_srgb(src, require_alpha=transparent_bg)

    before = analyze_image(rgb, alpha)
    if analyze_only:
        record: dict[str, object] = {
            "file": str(src),
            "action": before["action"],
            "severity": before["severity"],
            "warm_score": round(float(before["warm_score"]), 4),
            "lab_L": round(float(before["lab_L"]), 4),
            "lab_a": round(float(before["lab_a"]), 4),
            "lab_b": round(float(before["lab_b"]), 4),
            "highlight_lab_b": round(float(before["highlight_lab_b"]), 4),
            "rgb_mean": [
                round(float(before["r_mean"]), 2),
                round(float(before["g_mean"]), 2),
                round(float(before["b_mean"]), 2),
            ],
        }
        if not json_output:
            print(
                f"{src.name}: action={before['action']} severity={before['severity']} "
                f"(warm_score={before['warm_score']:.2f}, lab_b={before['lab_b']:.2f}, "
                f"hi_b={before['highlight_lab_b']:.2f}, "
                f"RGB_mean=[{before['r_mean']:.1f}, {before['g_mean']:.1f}, {before['b_mean']:.1f}])"
            )
        return record

    if mode == "auto":
        out_rgb = neutralize_auto(rgb, alpha, strength)
        out_alpha = alpha
    elif mode == "white-patch":
        out_rgb = neutralize_white_patch(rgb, alpha, strength)
        out_alpha = alpha
    elif mode == "gray-world":
        out_rgb = neutralize_gray_world(rgb, alpha, strength)
        out_alpha = alpha
    elif mode == "clean-bg":
        neutral = neutralize_auto(rgb, alpha, strength)
        out_rgb, out_alpha = clean_offwhite_bg(neutral, alpha, bg_threshold, transparent_bg)
    else:
        raise ValueError(f"Unknown mode: {mode}")

    after = analyze_image(out_rgb, out_alpha)

    if out_alpha is not None:
        out_arr = np.concatenate([out_rgb, out_alpha[..., None]], axis=-1)
        out_img = Image.fromarray(np.round(np.clip(out_arr, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGBA")
    else:
        out_img = Image.fromarray(np.round(np.clip(out_rgb, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")

    assert dst is not None
    dst.parent.mkdir(parents=True, exist_ok=True)
    if transparent_bg and dst.suffix.lower() in {".jpg", ".jpeg"}:
        dst = dst.with_suffix(".png")
    out_img.save(dst)

    record = {
        "file": str(src),
        "output": str(dst),
        "mode": mode,
        "strength": strength,
        "before": {
            "action": before["action"],
            "severity": before["severity"],
            "warm_score": round(float(before["warm_score"]), 4),
            "highlight_lab_b": round(float(before["highlight_lab_b"]), 4),
        },
        "after": {
            "action": after["action"],
            "severity": after["severity"],
            "warm_score": round(float(after["warm_score"]), 4),
            "highlight_lab_b": round(float(after["highlight_lab_b"]), 4),
        },
    }
    if not json_output:
        print(
            f"Saved {dst} | warm_score: {before['warm_score']:.2f} ({before['severity']}) "
            f"-> {after['warm_score']:.2f} ({after['severity']})"
        )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze and neutralize AI warm/yellow tint in 2D images, illustrations, and UI assets."
    )
    parser.add_argument("input", type=Path, help="Input image file or directory")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output file or directory")
    parser.add_argument(
        "-m",
        "--mode",
        choices=["auto", "white-patch", "gray-world", "clean-bg"],
        default="auto",
        help="Neutralization mode (default: auto)",
    )
    parser.add_argument(
        "-s",
        "--strength",
        type=float,
        default=0.75,
        help="Correction strength from 0.0 to 1.0 (default: 0.75)",
    )
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="Analyze warm/yellow cast without modifying or writing files",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Overwrite input files in place",
    )
    parser.add_argument(
        "--suffix",
        default="_neutral",
        help="Filename suffix when --output and --in-place are omitted (default: _neutral)",
    )
    parser.add_argument(
        "--bg-threshold",
        type=float,
        default=0.88,
        help="Lightness threshold [0-1] for clean-bg mode (default: 0.88)",
    )
    parser.add_argument(
        "--transparent-bg",
        action="store_true",
        help="In clean-bg mode, make off-white/yellowish background transparent PNG",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output machine-readable JSON",
    )

    args = parser.parse_args()
    strength = max(0.0, min(1.0, args.strength))

    if not args.input.exists():
        print(f"Error: path not found: {args.input}", file=sys.stderr)
        return 1

    if args.input.is_file():
        files = [args.input]
        is_dir = False
    else:
        files = sorted(p for p in args.input.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
        is_dir = True

    if not files:
        print(f"No supported image files found in {args.input}", file=sys.stderr)
        return 1

    results: list[dict[str, object]] = []
    for src in files:
        if args.analyze:
            dst = None
        elif args.in_place:
            dst = src
        elif args.output is not None:
            if is_dir:
                dst = args.output / src.relative_to(args.input)
            else:
                dst = args.output
        else:
            dst = src.with_name(f"{src.stem}{args.suffix}{src.suffix}")

        record = process_file(
            src=src,
            dst=dst,
            mode=args.mode,
            strength=strength,
            analyze_only=args.analyze,
            bg_threshold=args.bg_threshold,
            transparent_bg=args.transparent_bg,
            json_output=args.json_output,
        )
        results.append(record)

    if args.json_output:
        payload: object = results if is_dir else results[0]
        print(json.dumps(payload, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
