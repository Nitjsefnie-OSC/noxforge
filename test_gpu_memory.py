import platform
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gpu_memory as gpu


class GPUCapacityTests(unittest.TestCase):
    def test_driver_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in (("card0", "0"), ("card1", "invalid"), ("card2", "-1"),
                                ("card3", "8589934592\n"), ("card3-HDMI-A-1", "123")):
                device = root / name / "device"
                device.mkdir(parents=True)
                (device / "mem_info_vram_total").write_text(value, encoding="ascii")
            self.assertEqual(gpu._linux(root), [
                dict(name="card0", dedicated=0, shared=None),
                dict(name="card3", dedicated=8 << 30, shared=None),
            ])

    def test_failed_probe(self):
        with patch("platform.system", return_value="Windows"), \
                patch.object(gpu, "_windows", side_effect=OSError):
            self.assertEqual(gpu.snapshot(), [])

    @unittest.skipUnless(platform.system() == "Windows", "DXGI requires Windows")
    def test_native_dxgi(self):
        # A headless runner may only expose a software adapter.
        for card in gpu._windows():
            self.assertTrue(card["name"])
            self.assertGreaterEqual(card["dedicated"], 0)
            self.assertGreaterEqual(card["shared"], 0)
