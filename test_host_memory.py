import ctypes
import unittest
from unittest.mock import Mock, mock_open, patch

import local_tools


class HostMemoryTests(unittest.TestCase):
    @patch("platform.system", return_value="Linux")
    def test_linux(self, _):
        for raw, expected in [("0", 0), ("6", 6144), ("20", None), ("bad", None)]:
            data = f"MemTotal: 10 kB\nMemFree: 1 kB\nMemAvailable: {raw} kB\n"
            with patch("builtins.open", mock_open(read_data=data)):
                self.assertEqual(local_tools.host_memory(), dict(total=10240, available=expected))

    @patch("platform.system", return_value="Windows")
    def test_windows(self, _):
        def fill(pointer):
            status = pointer._obj
            self.assertEqual(status.length, 64)
            status.total, status.available = 24 << 30, 8 << 30
            return 1

        dll = Mock()
        dll.kernel32.GlobalMemoryStatusEx.side_effect = fill
        with patch.object(ctypes, "windll", dll, create=True):
            self.assertEqual(local_tools.host_memory(), dict(total=24 << 30, available=8 << 30))

    @patch("platform.system", return_value="Darwin")
    def test_mac_total_only(self, _):
        with patch("local_tools.run", return_value="17179869184"):
            self.assertEqual(local_tools.host_memory(), dict(total=16 << 30, available=None))

    @patch("platform.system", return_value="Linux")
    def test_unavailable(self, _):
        with patch("builtins.open", side_effect=PermissionError):
            self.assertEqual(local_tools.host_memory(), dict(total=None, available=None))
