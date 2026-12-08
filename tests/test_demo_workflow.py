import contextlib
import io
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import demo


class SeedWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = Path(__file__).resolve().parents[1] / "scripts" / "demo-workflow.py"
        with patch.dict(sys.modules, {"demo": demo}), patch.object(sys, "path", [str(runner.parent), *sys.path]):
            cls.seed = staticmethod(runpy.run_path(str(runner))["seed"])

    def test_seed_reuses_uid_and_refuses_to_resend_partial_archive(self):
        manifest = {"study": "1.2.3", "instances": {}}
        selected = Path("generated-run")
        namespace = self.seed.__globals__
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            fixture = Mock(return_value=(selected, manifest))
            ingest = Mock(side_effect=RuntimeError("interrupted upload"))
            karnak = {"make_fixture": None, "send": None}
            with contextlib.redirect_stdout(io.StringIO()), \
                 patch.dict(namespace, {"KINDS": ("mr",), "fixture": fixture, "ingest": ingest}), \
                 patch.object(demo, "qido", side_effect=[[], [{}], [{}]]), \
                 patch.object(demo, "load_run", return_value=(selected, manifest)), \
                 patch.object(demo, "search", side_effect=[ValueError("incomplete instance set"), None]):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    self.seed(state, karnak, "http://viewer")
                self.assertEqual((state / "seed-mr").read_text().strip(), str(selected))
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    self.seed(state, karnak, "http://viewer")
                self.seed(state, karnak, "http://viewer")
            fixture.assert_called_once()
            ingest.assert_called_once()
