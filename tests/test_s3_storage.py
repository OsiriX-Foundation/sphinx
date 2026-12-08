import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import demo

with patch.dict("sys.modules", {"demo": demo}):
    from scripts import s3_verify


ROOT = Path(__file__).resolve().parents[1]
SOS = {
    "SPHINX_SOS_REGION": "ch-dk-2",
    "SPHINX_SOS_ENDPOINT": "https://sos-ch-dk-2.exo.io",
    "SPHINX_SOS_BUCKET": "sphinx-sos-test-ci",
    "SPHINX_SOS_ACCESS_KEY": "test-key",
    "SPHINX_SOS_SECRET_KEY": "test+/secret=",
}


class StorageDescriptorTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ldif = self.root / "written.ldif"
        for name, body in (
            ("ldapsearch", 'printf "%s\\n" "$EXISTING_DESCRIPTOR"'),
            ("ldapmodify", 'cat > "$CAPTURE_LDIF"'),
        ):
            stub = self.root / name
            stub.write_text(f"#!/bin/sh\n{body}\n")
            stub.chmod(0o700)
        self.env = {
            "PATH": f"{self.root}:{os.defpath}",
            "LDAP_ROOTPASS": "test",
            "CAPTURE_LDIF": str(self.ldif),
            "EXISTING_DESCRIPTOR": "dcmURI: file:///storage/fs1/",
            **{name.replace("SPHINX_SOS_", "SPHINX_S3_"): value for name, value in SOS.items()},
            "SPHINX_S3_BACKEND": "sos",
        }

    def initialize(self, **overrides):
        return subprocess.run(
            ["sh", str(ROOT / "config/dcm4chee/s3-storage.sh")],
            env=self.env | overrides, text=True, capture_output=True, timeout=5,
        )

    def test_sos_uses_existing_bucket_and_verified_tls(self):
        result = self.initialize(SPHINX_S3_ACCESS_MODE="virtual", SPHINX_S3_PREFIX="phase1/demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        ldif = self.ldif.read_text()
        for value in (
            "jclouds:s3:https://sos-ch-dk-2.exo.io",
            "container=sphinx-sos-test-ci",
            "containerExists=true",
            "jclouds.s3.virtual-host-buckets=true",
            "jclouds.s3.signer-version=2",
            "jclouds.relax-hostname=false",
            "jclouds.trust-all-certs=false",
            "dcmStoragePathFormat: phase1/demo/{now,date,yyyy/MM/dd}/",
        ):
            self.assertIn(value, ldif)

    def test_refuses_insecure_or_unrelated_targets_before_mutation(self):
        for overrides in (
            {"SPHINX_S3_TLS_VERIFY": "false"},
            {"SPHINX_S3_ENDPOINT": "http://sos-ch-dk-2.exo.io"},
            {"SPHINX_S3_ENDPOINT": "https://sos-ch-gva-2.exo.io"},
            {"SPHINX_S3_BUCKET": "shared-bucket"},
            {"SPHINX_S3_BUCKET": "shared-bucket", "SPHINX_S3_CONFIRMED_BUCKET": "different-bucket",
             "SPHINX_S3_PREFIX": "phase1/demo"},
            {"SPHINX_S3_BUCKET": "shared-bucket", "SPHINX_S3_CONFIRMED_BUCKET": "shared-bucket"},
            {"SPHINX_S3_PREFIX": "../other/objects"},
            {"SPHINX_S3_PREFIX": "valid\ndcmProperty: extra=value"},
            {"EXISTING_DESCRIPTOR": "dcmURI: jclouds:s3:http://s3:9000"},
            {"EXISTING_DESCRIPTOR": "dcmURI: jclouds:s3:https://sos-ch-dk-2.exo.io\n"
                                    "dcmProperty: container=sphinx-sos-test-other"},
        ):
            with self.subTest(overrides=overrides):
                result = self.initialize(**overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.ldif.exists())

    def test_existing_bucket_requires_exact_confirmation_and_prefix(self):
        for confirmation, prefix in (("", "phase1/demo"), ("osirix-sphinx", "")):
            with self.subTest(confirmation=confirmation, prefix=prefix):
                result = self.initialize(SPHINX_S3_BUCKET="osirix-sphinx",
                                         SPHINX_S3_CONFIRMED_BUCKET=confirmation,
                                         SPHINX_S3_PREFIX=prefix)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.ldif.exists())
        result = self.initialize(SPHINX_S3_BUCKET="osirix-sphinx",
                                 SPHINX_S3_CONFIRMED_BUCKET="osirix-sphinx",
                                 SPHINX_S3_PREFIX="phase1/demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("container=osirix-sphinx", self.ldif.read_text())

    def test_upgrades_only_the_native_path_attribute_on_matching_legacy_descriptor(self):
        prefix = {"SPHINX_S3_PREFIX": "phase1/demo"}
        fresh = self.initialize(**prefix)
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        previous = "\n".join(line for line in self.ldif.read_text().splitlines()
                             if line.startswith(("dcmURI: ", "dcmProperty: ")))
        upgraded = self.initialize(EXISTING_DESCRIPTOR=previous, **prefix)
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        change = self.ldif.read_text()
        self.assertIn("add: dcmStoragePathFormat", change)
        self.assertNotIn("replace:", change)
        self.ldif.unlink()
        drift = self.initialize(EXISTING_DESCRIPTOR=previous + "\ndcmStoragePathFormat: other", **prefix)
        self.assertNotEqual(drift.returncode, 0)
        self.assertFalse(self.ldif.exists())


class SosDownloadTests(unittest.TestCase):
    def test_get_uses_explicit_endpoint_region_and_private_environment(self):
        with patch.dict(os.environ, SOS | {"AWS_PROFILE": "unrelated", "AWS_SESSION_TOKEN": "unrelated",
                                          "SPHINX_SOS_ACCESS_MODE": "virtual"}, clear=True):
            with patch.object(s3_verify.subprocess, "run") as run:
                s3_verify.download_sos(["object-key"], Path("/tmp/synthetic"))
        args, kwargs = run.call_args
        self.assertIn("get-object", args[0])
        self.assertIn(SOS["SPHINX_SOS_ENDPOINT"], args[0])
        self.assertIn(SOS["SPHINX_SOS_REGION"], args[0])
        self.assertIn(SOS["SPHINX_SOS_BUCKET"], args[0])
        self.assertNotIn("--no-verify-ssl", args[0])
        self.assertNotIn("AWS_PROFILE", kwargs["env"])
        self.assertNotIn("AWS_SESSION_TOKEN", kwargs["env"])

    def test_refuses_catalogue_key_outside_the_test_prefix(self):
        with patch.dict(os.environ, SOS | {"SPHINX_SOS_PREFIX": "phase1/demo"}, clear=True):
            with patch.object(s3_verify.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "outside the configured SOS prefix"):
                    s3_verify.download_sos(["other/key"], Path("/tmp/synthetic"))
        run.assert_not_called()
