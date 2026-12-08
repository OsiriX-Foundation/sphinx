import os
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

from scripts import demo


class NativeReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = Path(__file__).resolve().parents[1] / "scripts" / "karnak-demo.py"
        scripts_path = [str(runner.parent), *sys.path]
        with patch.dict(os.environ), patch.dict(sys.modules, {"demo": demo}), patch.object(sys, "path", scripts_path):
            cls.check_report = staticmethod(runpy.run_path(str(runner))["check_report"])

    def test_requires_the_intended_finding_in_the_native_report(self):
        manifest = {
            "study": "1.2.3",
            "instances": {"1.2.3.4.5": {"series": "1.2.3.4"}},
            "missing_conversion_type": True,
        }
        html = """
        <table><tr><td><table>
          <tr><td>Study UID</td><td>1.2.3</td></tr>
          <tr><td>Content</td><td><b>1</b> series, <b>1</b> instance(s), modalities: OT</td></tr>
          <tr><td>1.2.3.4</td><td>OT</td><td>1.2.840.10008.5.1.4.1.1.7</td><td>1</td></tr>
          <tr><td>Explicit VR Little Endian</td><td>1.2.840.10008.1.2.1</td></tr>
          <tr>
            <td><table><tr><td>ERROR</td></tr></table></td>
            <td><table><tr><td>Type 1 missing</td></tr></table></td>
            <td>(0008,0064)</td><td>Conversion Type</td><td>Type 1</td><td>Missing</td><td>1</td>
          </tr>
        </table></td></tr></table>
        """
        message = {
            "Subject": "[Karnak] DICOM conformance report - FAILED (1 errors, 0 warnings) - Study 1.2.3",
            "From": {"Address": "karnak@sphinx.test"},
            "To": [{"Address": "validation@sphinx.test"}],
            "HTML": html,
        }
        with patch("builtins.print"):
            self.check_report(message, manifest)
        message["HTML"] = html.replace("(0008,0064)", "(0008,0060)")
        with self.assertRaisesRegex(ValueError, "intended missing Conversion Type"):
            self.check_report(message, manifest)
