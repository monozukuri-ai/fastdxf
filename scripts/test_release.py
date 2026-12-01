"""Regression checks for release identity and retries, with no external writes."""

import json
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

import release


class ReleaseTests(unittest.TestCase):
    def test_tag_and_package_versions(self):
        self.assertEqual(
            release.release_identity("0.1.0-rc.1", "v0.1.0-rc.1"),
            ("v0.1.0-rc.1", "0.1.0rc1", True),
        )
        self.assertEqual(
            release.release_identity("0.1.0", None), ("v0.1.0", "0.1.0", False)
        )
        with self.assertRaisesRegex(ValueError, "Expected tag"):
            release.release_identity("0.1.0-rc.1", "v0.1.0")

    def test_remote_file_comparison(self):
        expected = {"wheel": "abc", "sdist": "def"}
        self.assertEqual(release.missing_files(expected, {"wheel": "abc"}), ["sdist"])
        self.assertEqual(release.missing_files(expected, expected), [])
        for remote in ({"wheel": "other"}, {"extra": "abc"}):
            with self.assertRaisesRegex(ValueError, "differs"):
                release.missing_files(expected, remote)

    def test_pypi_resume_and_index_propagation(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            release.DIST.mkdir(parents=True)
            (release.DIST / "source").write_bytes(b"archive")
            files = {"wheel": "abc", "source": release.sha256(release.DIST / "source")}
            partial = {"wheel": "abc"}
            with (
                patch.dict(os.environ, RELEASE_TAG="v1.0.0", RELEASE_VERSION="1.0.0"),
                patch.object(release, "verified_files", return_value=files),
                patch.object(
                    release, "pypi_files", side_effect=[partial, partial, files]
                ),
                patch.object(release.time, "sleep") as sleep,
            ):
                with patch("sys.argv", ["release.py", "stage-pypi"]):
                    release.main()
                self.assertEqual(
                    list(Path("upload").iterdir()), [Path("upload/source")]
                )
                self.assertEqual(Path("upload/source").read_bytes(), b"archive")
                with patch("sys.argv", ["release.py", "verify-pypi"]):
                    release.main()
                sleep.assert_called_once()

    def test_draft_resumes_with_matching_wheel_and_publishes_after_digest_check(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            release.DIST.mkdir(parents=True)
            wheel = release.DIST / "test.whl"
            wheel.write_bytes(b"wheel")
            files = {wheel.name: release.sha256(wheel)}
            sums = release.BUNDLE / "SHA256SUMS"
            sums.write_text(release.checksums(files))
            state = {
                "isDraft": True,
                "isPrerelease": True,
                "assets": [
                    {"name": wheel.name, "digest": "sha256:" + files[wheel.name]}
                ],
            }

            def gh(args, **kwargs):
                if args[2] == "upload":
                    self.assertEqual(args[4:], [sums])
                    state["assets"].append(
                        {"name": sums.name, "digest": "sha256:" + release.sha256(sums)}
                    )
                return subprocess.CompletedProcess(args, 0, json.dumps(state), "")

            with patch.object(release.subprocess, "run", side_effect=gh) as run:
                release.publish_github("v1.0.0-rc.1", files, True)
                self.assertEqual(
                    [call.args[0][2] for call in run.call_args_list],
                    ["view", "upload", "view", "edit"],
                )
                state["isDraft"] = False
                run.reset_mock()
                release.publish_github("v1.0.0-rc.1", files, True)
                run.assert_called_once()
