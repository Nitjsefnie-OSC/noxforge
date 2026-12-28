import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import engines


class RuntimePackages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manager = engines.Manager()
        self.addCleanup(self.manager.close)
        for obj in (patch.object(engines, "supported", return_value=True),
                    patch.dict(engines.PACKAGES, {}, clear=True)):
            obj.start()
            self.addCleanup(obj.stop)
        self.folder = self.root / "Engines" / engines.TAG
        self.folder.mkdir(parents=True)
        self.archive = self.folder / "build.zip"

    def fixture(self, name="bin/llama-server.exe"):
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(name.replace("\\\\", "/"), b"fixture")
        # Windows ZipInfo normalizes backslashes on write. Preserve raw names for this test.
        if "\\" in name:
            encoded = name.encode()
            self.archive.write_bytes(self.archive.read_bytes().replace(encoded.replace(b"\\", b"/"), encoded))
        data = self.archive.read_bytes()
        engines.PACKAGES["CPU"] = [("build.zip", hashlib.sha256(data).hexdigest())]
        return data

    def test_cached_no_network_or_execution(self):
        self.fixture()
        with patch("urllib.request.build_opener") as network, patch("subprocess.Popen") as run:
            binary = self.manager.install(self.root, "CPU", True)
            self.assertEqual(binary.read_bytes(), b"fixture")
            self.assertEqual(binary, self.manager.install(self.root, "CPU", True))
            self.manager.close()
            self.assertFalse(binary.exists())
            self.assertTrue(self.archive.exists())
            network.assert_not_called()
            run.assert_not_called()

    def test_corrupted_cache_and_changed_plan(self):
        self.fixture()
        self.archive.write_bytes(b"wrong")
        with patch("urllib.request.build_opener") as network:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.manager.install(self.root, "CPU", True)
            self.archive.unlink()
            with self.assertRaisesRegex(ValueError, "Rescan"):
                self.manager.install(self.root, "CPU", True)
            network.assert_not_called()

    def test_incomplete_download_is_not_published(self):
        data = self.fixture()
        self.archive.unlink()
        for body in (data[:-1], data+b"x", b"x"*len(data)):
            response = io.BytesIO(body)
            response.headers = {"Content-Length": str(len(data))}
            with patch("urllib.request.build_opener") as opener:
                opener.return_value.open.return_value = response
                with self.assertRaises(ValueError):
                    self.manager.install(self.root, "CPU", False)
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_unsafe_members(self):
        for name in ("../llama-server.exe", "C:/bad", "/absolute", "bin\\bad", "NUL"):
            with self.subTest(name=name):
                self.fixture(name)
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    self.manager.install(self.root, "CPU", True)

    def test_reject_arbitrary_package(self):
        with self.assertRaises(ValueError):
            self.manager.install(self.root, "https://example.com/tool.zip", False)

    def test_redirect(self):
        with self.assertRaises(ValueError):
            engines.Redirect().redirect_request(None, None, 302, "", {}, "https://example.com/x")
