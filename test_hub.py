import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ssd


class HubTests(unittest.TestCase):
    def setUp(self):
        self.repo = "Test/Model-GGUF"
        self.data = b"GGUFdata"
        self.row = dict(rfilename="chat-Q4_K_M.gguf", size=8,
                        lfs=dict(sha256=hashlib.sha256(self.data).hexdigest()))
        meta = dict(id=self.repo, sha="a"*40, siblings=[self.row], cardData={"license":"mit"})
        stub = patch.object(ssd, "_metadata", return_value=meta)
        self.meta = stub.start()
        self.addCleanup(stub.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "Models"

    def test_search(self):
        self.meta.return_value = [dict(id=self.repo), dict(id="../bad"), dict(id="x/y", gated=True)]
        self.assertEqual(ssd.hub_search("Qwen & code"), [self.repo])
        self.assertIn("Qwen+%26+code", self.meta.call_args.args[0])

    def test_filters(self):
        for name in ("../x.gguf", "model-00001-of-00002.gguf", "mmproj-a.gguf", "x.bin"):
            self.row["rfilename"] = name
            self.assertEqual(ssd.hub_files(self.repo, "Chat"), [])
        with self.assertRaises(ValueError):
            ssd.hub_files("bad/path/escape", "Code")

    def test_metadata_change(self):
        plan = ssd.hub_files(self.repo, "Code")[0]
        self.row["size"] += 1
        with self.assertRaisesRegex(ValueError, "Metadata"):
            ssd.hub_install(self.root, plan, print)
        self.assertFalse(self.root.exists())

    def test_resume_and_keep(self):
        plan = ssd.hub_files(self.repo, "Code")[0]
        with self.assertRaises(ValueError):
            ssd.hub_install(self.root, dict(plan, path="../escape"), print)
        def response(data, status):
            r = io.BytesIO(data)
            r.status = status
            r.headers = {"Content-Range":"bytes 4-7/8"}
            return r
        with patch.object(ssd, "fetch", side_effect=[response(b"GGUF",200), response(b"data",206)]) as fetch:
            with self.assertRaisesRegex(ValueError, "Interrupted"):
                ssd.hub_install(self.root, plan, lambda n: None)
            ssd.hub_install(self.root, plan, lambda n: None)
            self.assertEqual(fetch.call_args.args[1], 4)
            self.assertEqual((self.root.parent / plan["path"]).read_bytes(), self.data)
            with self.assertRaisesRegex(ValueError, "exists"):
                ssd.hub_install(self.root, plan, lambda n: None)
