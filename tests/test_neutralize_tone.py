#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy>=1.26",
#   "pillow>=10.0",
# ]
# ///
"""Unit and CLI tests for neutralize_tone.py."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "neutral-image-tone" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import neutralize_tone as nt  # noqa: E402


class TestColorConversion(unittest.TestCase):
    def test_rgb_lab_roundtrip(self) -> None:
        colors = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 1.0, 1.0],
                [0.5, 0.5, 0.5],
                [0.85, 0.2, 0.15],
                [0.15, 0.75, 0.3],
                [0.2, 0.35, 0.9],
                [0.98, 0.94, 0.80],
            ],
            dtype=np.float32,
        ).reshape(1, -1, 3)

        lab = nt.rgb_to_lab_approx(colors)
        reconstructed = nt.lab_to_rgb_approx(lab)
        np.testing.assert_allclose(reconstructed, colors, atol=1e-3)


class TestAnalyzeThresholds(unittest.TestCase):
    def test_neutral_image_passes(self) -> None:
        rgb = np.full((64, 64, 3), 0.92, dtype=np.float32)
        stats = nt.analyze_image(rgb, None)
        self.assertEqual(stats["action"], "pass")
        self.assertEqual(stats["severity"], "neutral_or_cool")
        self.assertLess(float(stats["warm_score"]), 1.5)

    def test_moderate_warm_cast_triggers_correct(self) -> None:
        # Mild-to-moderate warm/cream off-white cast (b* ~ 4.0)
        rgb = np.full((64, 64, 3), [0.96, 0.95, 0.91], dtype=np.float32)
        stats = nt.analyze_image(rgb, None)
        self.assertEqual(stats["action"], "correct")
        self.assertGreaterEqual(float(stats["warm_score"]), 1.5)
        self.assertLess(float(stats["warm_score"]), 8.0)

    def test_strong_warm_cast_triggers_regenerate(self) -> None:
        # Heavy "piss filter" amber/yellow tint
        rgb = np.full((64, 64, 3), [0.98, 0.91, 0.72], dtype=np.float32)
        stats = nt.analyze_image(rgb, None)
        self.assertEqual(stats["action"], "regenerate_same_composition")
        self.assertEqual(stats["severity"], "strong_warm_cast")

    def test_vivid_yellow_on_pure_black_does_not_false_positive(self) -> None:
        rgb = np.zeros((64, 64, 3), dtype=np.float32)
        rgb[16:48, 16:48] = [1.0, 0.86, 0.0]  # vivid yellow subject
        stats = nt.analyze_image(rgb, None)
        self.assertEqual(stats["action"], "pass")
        self.assertEqual(stats["severity"], "no_neutral_reference")


class TestNeutralizationModes(unittest.TestCase):
    def test_auto_reduces_warm_cast(self) -> None:
        rgb = np.full((64, 64, 3), [0.96, 0.95, 0.91], dtype=np.float32)
        before = nt.analyze_image(rgb, None)
        fixed = nt.neutralize_auto(rgb, None, strength=0.8)
        after = nt.analyze_image(fixed, None)
        self.assertLess(float(after["warm_score"]), float(before["warm_score"]))
        self.assertEqual(after["action"], "pass")

    def test_white_patch_ignores_vivid_yellow_highlight(self) -> None:
        # Neutral gray background + small bright vivid yellow patch
        rgb = np.full((100, 100, 3), 0.75, dtype=np.float32)
        rgb[10:25, 10:25] = [1.0, 0.95, 0.0]
        fixed = nt.neutralize_white_patch(rgb, None, strength=0.8)
        # Neutral gray region should stay neutral (not pushed blue)
        bg_sample = fixed[80, 80]
        self.assertAlmostEqual(float(bg_sample[0]), float(bg_sample[2]), delta=0.02)

    def test_clean_offwhite_bg_preserves_interior_white(self) -> None:
        # Yellowish off-white outer background + dark border ring + pure white interior
        rgb = np.full((64, 64, 3), [0.97, 0.95, 0.88], dtype=np.float32)
        rgb[12:52, 12:52] = [0.15, 0.2, 0.3]  # dark shape boundary
        rgb[20:44, 20:44] = [0.98, 0.98, 0.98]  # interior white (e.g. eye/card)

        _, out_alpha = nt.clean_offwhite_bg(rgb, None, threshold=0.88, transparent_bg=True)
        assert out_alpha is not None
        # Outer corner must be transparent
        self.assertEqual(float(out_alpha[0, 0]), 0.0)
        # Interior white must remain fully opaque
        self.assertEqual(float(out_alpha[32, 32]), 1.0)


class TestCLIAndLoading(unittest.TestCase):
    def test_exif_transpose_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "rotated.jpg"
            # Create 40x20 image with EXIF Orientation=6 (Rotate 90 CW -> 20x40)
            img = Image.new("RGB", (40, 20), color=(230, 230, 230))
            exif = img.getexif()
            exif[274] = 6  # Orientation tag
            img.save(p, exif=exif)

            rgb, _ = nt.load_image_srgb(p)
            self.assertEqual(rgb.shape[:2], (40, 20))

    def test_cli_analyze_json_and_clean_bg_jpg_to_png(self) -> None:
        script = SCRIPTS_DIR / "neutralize_tone.py"
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "warm.jpg"
            Image.new("RGB", (32, 32), color=(245, 242, 232)).save(src)

            res = subprocess.run(
                [sys.executable, str(script), str(src), "--analyze", "--json"],
                check=True,
                capture_output=True,
                text=True,
            )
            data = json.loads(res.stdout)
            self.assertEqual(data["action"], "correct")
            self.assertIn("warm_score", data)

            out_jpg = Path(tmp) / "out.jpg"
            res2 = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    str(src),
                    "-o",
                    str(out_jpg),
                    "--mode",
                    "clean-bg",
                    "--transparent-bg",
                    "--json",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            data2 = json.loads(res2.stdout)
            self.assertTrue(data2["output"].endswith(".png"))
            self.assertTrue(Path(data2["output"]).exists())


if __name__ == "__main__":
    unittest.main()
