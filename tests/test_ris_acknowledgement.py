import json
from pathlib import Path
import runpy
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
ris = runpy.run_path(str(SCRIPTS / "ris-demo.py"))


def element(vr, value):
    return {"vr": vr, "Value": [value]}


def reference(uid, **reasons):
    return {"00081155": element("UI", uid), "00081150": element("UI", "1.2.3"), **reasons}


class AcknowledgementTests(unittest.TestCase):
    def test_partial_results_keep_failure_warning_and_missing_separate(self):
        body = json.dumps({
            "00081190": element("UR", "http://archive/native/studies/2.25.0"),
            "00081199": {"vr": "SQ", "Value": [
                reference("2.25.1"),
                reference("2.25.2", **{"00081196": element("US", 45056)}),
                reference("2.25.5"),
            ]},
            "00081198": element("SQ", reference("2.25.3", **{"00081197": element("US", 43264)})),
        }).encode()
        expected = {f"2.25.{i}": {"sop_class": "1.2.3"} for i in range(1, 5)}
        result = ris["outcomes"](body, expected)
        self.assertEqual(result["successful"], {"2.25.1": None, "2.25.5": None})
        self.assertEqual(result["warned"], {"2.25.2": 45056})
        self.assertEqual(result["failed"], {"2.25.3": 43264})
        self.assertEqual(result["unknown"], ["2.25.4"])
        self.assertEqual(result["unexpected"], ["2.25.5"])
        self.assertEqual(result["retrieve_urls"], ["http://archive/native/studies/2.25.0"])
        self.assertFalse(ris["clean_ack"]({**result, "http_status": 200}))

    def test_non_dicom_response_cannot_acknowledge_instances(self):
        expected = {"2.25.1": {"sop_class": "1.2.3"}}
        result = ris["outcomes"](b"<html>Bad Gateway</html>", expected)
        self.assertEqual(result["unknown"], ["2.25.1"])
        self.assertIn("response_parse_error", result)
        self.assertFalse(ris["clean_ack"]({**result, "http_status": 502}))

    def test_duplicate_reference_is_ambiguous(self):
        expected = {"2.25.1": {"sop_class": "1.2.3"}}
        body = json.dumps({"00081199": {"vr": "SQ", "Value": [reference("2.25.1")] * 2}})
        result = ris["outcomes"](body, expected)
        self.assertEqual(result["unknown"], ["2.25.1"])
        self.assertEqual(result["successful"], {})
        self.assertEqual(result["unassigned"], [{"duplicate_acknowledgement": "2.25.1"}])
