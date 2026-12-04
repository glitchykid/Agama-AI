"""Pure checks for presentation presets, resource limits, HDR headers and visual regressions."""

import unittest

from addon.agama_ai.render_config import improved, radiance_size, validate


class PresentationTests(unittest.TestCase):
    def test_budget_includes_animation_samples(self):
        cfg = dict(
            width=640,
            height=480,
            frames=20,
            samples=8,
            detail=2,
            subdivision=1,
            micro=0.3,
            fstop=5,
            power=1,
            seconds=300,
            engine="CYCLES",
            style="STUDIO",
            finish="SOURCE",
        )
        validate(cfg)
        for changes in (
            dict(frames=96, samples=128),
            dict(detail=True),
            dict(engine="unknown"),
            dict(fstop=float("nan")),
            dict(finish="unknown"),
            dict(directory="private"),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(dict(cfg, **changes))

    def test_radiance_panorama_limits(self):
        header = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n"
        self.assertEqual(radiance_size(header + b"-Y 32 +X 64\n"), (64, 32))
        for bad in (
            header + b"-Y 4096 +X 8192\n",
            header + b"-Y 2 +X 2\n",
            b"not an image",
        ):
            with self.assertRaises(ValueError):
                radiance_size(bad)

    def test_visual_tradeoffs_and_noise_floor(self):
        before = dict(
            extent=0.5,
            offset=0,
            median=0.24,
            contrast=0.2,
            clipped=0.0,
            touches_border=False,
        )
        self.assertTrue(improved(before, dict(before, extent=0.71)))
        self.assertFalse(improved(before, dict(before, extent=0.71, contrast=0.10)))
        self.assertFalse(
            improved(before, dict(before, extent=0.71, touches_border=True))
        )
        self.assertFalse(improved(before, dict(before, extent=0.504)))
