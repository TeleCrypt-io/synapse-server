#!/usr/bin/env python3
"""Behavioral tests for retained image release controls."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import validate_release
import verify_base_provenance


RELEASE = "0.4.0"
ANNOTATED_TAG_SHA = "a" * 40
SOURCE_COMMIT = "b" * 40


def record(**changes: object) -> bytes:
    payload: dict[str, object] = {
        "annotated_tag_sha": ANNOTATED_TAG_SHA,
        "digest": "sha256:" + "c" * 64,
        "image": "ghcr.io/telecrypt-io/controlplane",
        "schema_version": 1,
        "source_commit": SOURCE_COMMIT,
        "tag": RELEASE,
    }
    payload.update(changes)
    return (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()


def synapse_record(tag: str = "1.159-tc3") -> bytes:
    payload = {
        "annotated_tag_sha": ANNOTATED_TAG_SHA,
        "digest": "sha256:" + "c" * 64,
        "image": "ghcr.io/telecrypt-io/telecrypt-synapse",
        "schema_version": 1,
        "source_commit": SOURCE_COMMIT,
        "tag": tag,
    }
    return (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()


class ReleaseTests(unittest.TestCase):


    def run_publish_release(
        self, record_bytes: bytes, **changes: str
    ) -> subprocess.CompletedProcess[str]:
        environment = {
            "GH_TOKEN": "offline-test-token",
            "GH_API_VERSION": "2026-03-10",
            "GITHUB_REPOSITORY": "TeleCrypt-io/synapse-server",
            "RELEASE_ASSET_NAME": f"telecrypt-synapse-{RELEASE}.digest.json",
            "EXPECTED_TAG": "1.159-tc3",
            "EXPECTED_SHA": SOURCE_COMMIT,
            "EXPECTED_ANNOTATED_TAG_SHA": ANNOTATED_TAG_SHA,
            "EXPECTED_DIGEST": "sha256:" + "c" * 64,
        }
        environment.update(changes)
        with tempfile.TemporaryDirectory() as directory:
            record_path = Path(directory) / "record.json"
            record_path.write_bytes(record_bytes)
            environment["RELEASE_RECORD"] = str(record_path)
            return subprocess.run(
                ["bash", ".github/publish_release.sh"],
                cwd=Path(__file__).resolve().parents[1],
                env={**os.environ, **environment},
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )


    def test_publish_release_rejects_noncanonical_record_before_network(self) -> None:
        publish_record = record(tag="1.159-tc3")
        for invalid in (
            record(tag="1.159-tc3", extra="unexpected"),
            publish_record[:-1] + b" ",
        ):
            result = self.run_publish_release(invalid)
            self.assertNotEqual(result.returncode, 0)

    def test_publish_release_rejects_noncanonical_tags_before_network(self) -> None:
        for tag in (
            "01.159-tc3",
            "1.0159-tc3",
            "1.159-tc0",
            "1.159-tc03",
            "1.159",
            "v1.159-tc3",
        ):
            result = self.run_publish_release(
                record(tag=tag), EXPECTED_TAG=tag
            )
            self.assertNotEqual(result.returncode, 0, tag)

    def test_release_record_rejects_noncanonical_tags(self) -> None:
        for tag in (
            "01.159-tc3",
            "1.0159-tc3",
            "1.159-tc0",
            "1.159-tc03",
            "1.159",
            "v1.159-tc3",
        ):
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "record.json"
                environment = {
                    **os.environ,
                    "RECORD_PATH": str(output),
                    "RECORD_IMAGE": "ghcr.io/telecrypt-io/telecrypt-synapse",
                    "RECORD_TAG": tag,
                    "RECORD_DIGEST": "sha256:" + "c" * 64,
                    "RECORD_SOURCE_SHA": SOURCE_COMMIT,
                    "RECORD_ANNOTATED_TAG_SHA": ANNOTATED_TAG_SHA,
                }
                result = subprocess.run(
                    ["python3", ".github/release_record.py"],
                    cwd=Path(__file__).resolve().parents[1],
                    env=environment,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0, tag)
                self.assertFalse(output.exists(), tag)

    def test_publish_release_requires_reviewed_github_api_version(self) -> None:
        result = self.run_publish_release(
            record(tag="1.159-tc3"), GH_API_VERSION="2025-01-01"
        )
        self.assertNotEqual(result.returncode, 0)

    def test_publish_release_refuses_a_preexisting_final_release(self) -> None:
        payload = record(tag="1.159-tc3", image="ghcr.io/telecrypt-io/telecrypt-synapse")
        digest = "sha256:" + __import__("hashlib").sha256(payload).hexdigest()
        release = {
            "id": 9,
            "tag_name": "1.159-tc3",
            "name": "1.159-tc3",
            "body": f"Exact Synapse release for source commit {SOURCE_COMMIT}.",
            "draft": False,
            "prerelease": False,
            "immutable": True,
            "assets": [{
                "id": 10,
                "name": "telecrypt-synapse-1.159-tc3.digest.json",
                "label": "",
                "state": "uploaded",
                "size": len(payload),
                "digest": digest,
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            fake_gh = directory_path / "gh"
            log = directory_path / "gh.log"
            response = directory_path / "release.json"
            response.write_text(json.dumps(release), encoding="utf-8")
            fake_gh.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$FAKE_GH_LOG\"\n"
                "if [ \"$1\" = api ]; then\n"
                "  printf 'HTTP/1.1 200 OK\\n\\n'\n"
                "  case \"$*\" in\n"
                "    *'releases?per_page=100&page=1'*) printf '['; cat \"$FAKE_GH_RESPONSE\"; printf ']\\n';;\n"
                "    *'releases/9'*) cat \"$FAKE_GH_RESPONSE\";;\n"
                "    *) exit 98;;\n"
                "  esac\n"
                "  exit 0\n"
                "fi\n"
                "exit 99\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            environment = {
                "PATH": f"{directory}:{os.environ['PATH']}",
                "FAKE_GH_LOG": str(log),
                "FAKE_GH_RESPONSE": str(response),
            }
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                **environment,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(), [
                "api --include --hostname github.com --header Accept: application/vnd.github+json "
                "--header X-GitHub-Api-Version: 2026-03-10 "
                "repos/TeleCrypt-io/synapse-server/releases?per_page=100&page=1",
                "api --include --hostname github.com --header Accept: application/vnd.github+json "
                "--header X-GitHub-Api-Version: 2026-03-10 "
                "repos/TeleCrypt-io/synapse-server/releases/9",
            ])

    def test_publish_release_reuses_numeric_draft_and_uses_numeric_mutations(self) -> None:
        payload = synapse_record()
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            fake_gh = directory_path / "gh"
            log = directory_path / "gh.log"
            state = directory_path / "state.json"
            state.write_text(json.dumps({"exists": True, "asset": False, "published": False}), encoding="utf-8")
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import hashlib, json, os, sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "with Path(os.environ['FAKE_GH_LOG']).open('a', encoding='utf-8') as output:\n"
                "    output.write(json.dumps(args) + '\\n')\n"
                "endpoint = next((value for value in args if value.startswith(('repos/', 'https://'))), '')\n"
                "state_path = Path(os.environ['FAKE_GH_STATE'])\n"
                "state = json.loads(state_path.read_text(encoding='utf-8'))\n"
                "record = Path(os.environ['RELEASE_RECORD']).read_bytes()\n"
                "asset = {'id': 321, 'name': os.environ['RELEASE_ASSET_NAME'], 'label': '',\n"
                "         'state': 'uploaded', 'size': len(record),\n"
                "         'digest': 'sha256:' + hashlib.sha256(record).hexdigest()}\n"
                "release = {'id': 123, 'tag_name': os.environ['EXPECTED_TAG'],\n"
                "           'name': os.environ['EXPECTED_TAG'],\n"
                "           'body': 'Exact Synapse release for source commit ' + os.environ['EXPECTED_SHA'] + '.',\n"
                "           'draft': not state['published'], 'prerelease': False,\n"
                "           'immutable': state['published'], 'assets': [asset] if state['asset'] else []}\n"
                "if endpoint.endswith('releases?per_page=100&page=1'):\n"
                "    delayed = os.environ.get('FAKE_CREATE_LIST_DELAY') and state.get('created')\n"
                "    response, status = ([release] if state['exists'] and not delayed else []), 200\n"
                "elif endpoint == 'repos/TeleCrypt-io/synapse-server/releases' and '--method' in args:\n"
                "    state['exists'] = True\n"
                "    state['created'] = True\n"
                "    state_path.write_text(json.dumps(state), encoding='utf-8')\n"
                "    response, status = release, 201\n"
                "elif endpoint == 'repos/TeleCrypt-io/synapse-server/releases/123' and '--method' in args:\n"
                "    if os.environ.get('FAKE_EDIT_COMMITTED_FAILURE'):\n"
                "        state['published'] = True\n"
                "        state_path.write_text(json.dumps(state), encoding='utf-8')\n"
                "        sys.stderr.write('fixture publish response lost\\n')\n"
                "        raise SystemExit(19)\n"
                "    if os.environ.get('FAKE_EDIT_FAILURE'):\n"
                "        sys.stderr.write('fixture publish rejected\\n')\n"
                "        raise SystemExit(18)\n"
                "    state['published'] = True\n"
                "    state_path.write_text(json.dumps(state), encoding='utf-8')\n"
                "    release['draft'] = False\n"
                "    release['immutable'] = True\n"
                "    response, status = release, 200\n"
                "elif endpoint == 'repos/TeleCrypt-io/synapse-server/releases/123':\n"
                "    response, status = release, 200\n"
                "elif endpoint == 'https://uploads.github.com/repos/TeleCrypt-io/synapse-server/releases/123/assets?name=' + os.environ['RELEASE_ASSET_NAME']:\n"
                "    if os.environ.get('FAKE_UPLOAD_FAILURE'):\n"
                "        sys.stderr.write('fixture upload rejected\\n')\n"
                "        raise SystemExit(17)\n"
                "    if not os.environ.get('FAKE_UPLOAD_NO_ASSET'):\n"
                "        state['asset'] = True\n"
                "        state_path.write_text(json.dumps(state), encoding='utf-8')\n"
                "    response, status = asset, 201\n"
                "elif endpoint == 'repos/TeleCrypt-io/synapse-server/releases/assets/321':\n"
                "    sys.stdout.buffer.write(record)\n"
                "    raise SystemExit(0)\n"
                "else:\n"
                "    raise SystemExit('unexpected endpoint: ' + endpoint)\n"
                "if '--include' in args:\n"
                "    sys.stdout.write('HTTP/1.1 ' + str(status) + ' OK\\n\\n')\n"
                "json.dump(response, sys.stdout, separators=(',', ':'))\n"
                "sys.stdout.write('\\n')\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
            )
            calls_text = log.read_text(encoding="utf-8") if log.exists() else "<no calls>"
            self.assertEqual(result.returncode, 0, result.stderr + "\n" + calls_text)
            calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            endpoints = [value for call in calls for value in call if value.startswith(("repos/", "https://"))]
            self.assertTrue(any("releases?per_page=100&page=1" in value for value in endpoints))
            self.assertTrue(any(value.endswith("releases/123") for value in endpoints))
            self.assertTrue(any(value == "https://uploads.github.com/repos/TeleCrypt-io/synapse-server/releases/123/assets?name=telecrypt-synapse-1.159-tc3.digest.json" for value in endpoints))
            self.assertFalse(any(value == "uploads.github.com" for call in calls for value in call))
            self.assertTrue(any(value.endswith("releases/assets/321") for value in endpoints))
            self.assertFalse(any("releases/tags/" in value for value in endpoints))
            self.assertFalse(any(value == "repos/TeleCrypt-io/synapse-server/releases" for value in endpoints))

            log.write_text("", encoding="utf-8")
            state.write_text(json.dumps({"exists": False, "asset": False, "published": False}), encoding="utf-8")
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
            )
            calls_text = log.read_text(encoding="utf-8") if log.exists() else "<no calls>"
            self.assertEqual(result.returncode, 0, result.stderr + "\n" + calls_text)
            calls = [json.loads(line) for line in calls_text.splitlines()]
            endpoints = [value for call in calls for value in call if value.startswith(("repos/", "https://"))]
            self.assertTrue(any(value == "repos/TeleCrypt-io/synapse-server/releases" for value in endpoints))
            self.assertTrue(any(value.endswith("releases/123") for value in endpoints))

            log.write_text("", encoding="utf-8")
            state.write_text(json.dumps({"exists": False, "asset": False, "published": False}), encoding="utf-8")
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
                FAKE_CREATE_LIST_DELAY="1",
            )
            calls_text = log.read_text(encoding="utf-8") if log.exists() else "<no calls>"
            self.assertEqual(result.returncode, 0, result.stderr + "\n" + calls_text)
            calls = [json.loads(line) for line in calls_text.splitlines()]
            list_calls = [
                call for call in calls
                if any("releases?per_page=100&page=1" in value for value in call)
            ]
            self.assertEqual(len(list_calls), 1)
            self.assertTrue(any("releases/123" in value for call in calls for value in call))

            log.write_text("", encoding="utf-8")
            state.write_text(
                json.dumps({"exists": True, "asset": False, "published": False}),
                encoding="utf-8",
            )
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
                FAKE_UPLOAD_FAILURE="1",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("fixture upload rejected", result.stderr)
            self.assertIn("release asset upload failed (status 17)", result.stderr)

            log.write_text("", encoding="utf-8")
            state.write_text(
                json.dumps({"exists": True, "asset": False, "published": False}),
                encoding="utf-8",
            )
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
                FAKE_UPLOAD_NO_ASSET="1",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("release draft does not contain the exact uploaded asset", result.stderr)

            log.write_text("", encoding="utf-8")
            state.write_text(
                json.dumps({"exists": True, "asset": True, "published": False}),
                encoding="utf-8",
            )
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
                FAKE_EDIT_FAILURE="1",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("fixture publish rejected", result.stderr)
            self.assertIn("release publication failed after PATCH (status 18)", result.stderr)

            log.write_text("", encoding="utf-8")
            state.write_text(
                json.dumps({"exists": True, "asset": True, "published": False}),
                encoding="utf-8",
            )
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
                FAKE_GH_STATE=str(state),
                FAKE_EDIT_COMMITTED_FAILURE="1",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("fixture publish response lost", result.stderr)
            self.assertIn("exact immutable readback resolved the outcome", result.stderr)

    def test_publish_release_fails_closed_on_duplicate_exact_tag_matches(self) -> None:
        payload = synapse_record()
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            fake_gh = directory_path / "gh"
            log = directory_path / "gh.log"
            fake_gh.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$FAKE_GH_LOG\"\n"
                "printf 'HTTP/1.1 200 OK\\n\\n'\n"
                "printf '[{\"id\":123,\"tag_name\":\"1.159-tc3\"},{\"id\":124,\"tag_name\":\"1.159-tc3\"}]\\n'\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            result = self.run_publish_release(
                payload,
                RELEASE_ASSET_NAME="telecrypt-synapse-1.159-tc3.digest.json",
                PATH=f"{directory}:{os.environ['PATH']}",
                FAKE_GH_LOG=str(log),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("releases/123", log.read_text(encoding="utf-8"))
            self.assertNotIn("releases/124", log.read_text(encoding="utf-8"))


    def test_synapse_release_contract_checks_identity_and_asset_digest(self) -> None:
        digest = "sha256:" + "d" * 64
        document = {
            "id": 7,
            "tag_name": "1.159-tc3",
            "name": "1.159-tc3",
            "body": f"Exact Synapse release for source commit {SOURCE_COMMIT}.",
            "draft": False,
            "prerelease": False,
            "immutable": True,
            "created_at": "2026-08-22T00:00:00Z",
            "published_at": "2026-08-23T00:00:00Z",
            "url": "https://api.github.com/repos/TeleCrypt-io/synapse-server/releases/7",
            "assets_url": "https://api.github.com/repos/TeleCrypt-io/synapse-server/releases/7/assets",
            "upload_url": "https://uploads.github.com/repos/TeleCrypt-io/synapse-server/releases/7/assets{?name,label}",
            "html_url": "https://github.com/TeleCrypt-io/synapse-server/releases/tag/1.159-tc3",
            "tarball_url": "https://api.github.com/repos/TeleCrypt-io/synapse-server/tarball/1.159-tc3",
            "zipball_url": "https://api.github.com/repos/TeleCrypt-io/synapse-server/zipball/1.159-tc3",
            "assets": [{
                "name": "telecrypt-synapse-1.159-tc3.digest.json",
                "id": 8,
                "label": "",
                "state": "uploaded",
                "size": 10,
                "url": "https://api.github.com/repos/TeleCrypt-io/synapse-server/releases/assets/8",
                "browser_download_url": "https://github.com/TeleCrypt-io/synapse-server/releases/download/1.159-tc3/telecrypt-synapse-1.159-tc3.digest.json",
                "digest": digest,
                "created_at": "2026-08-22T00:00:01Z",
                "updated_at": "2026-08-22T00:00:02Z",
            }],
        }
        validate_release.validate_release(
            document,
            tag="1.159-tc3",
            asset_name="telecrypt-synapse-1.159-tc3.digest.json",
            body=f"Exact Synapse release for source commit {SOURCE_COMMIT}.",
            record_digest=digest,
            record_size=10,
        )
        for changes in (
            {"digest": "sha256:" + "e" * 64},
            {"label": None},
            {"label": "unexpected"},
        ):
            invalid = dict(document)
            invalid["assets"] = [dict(document["assets"][0], **changes)]
            with self.assertRaises(SystemExit):
                validate_release.validate_release(
                    invalid,
                    tag="1.159-tc3",
                    asset_name="telecrypt-synapse-1.159-tc3.digest.json",
                    body=f"Exact Synapse release for source commit {SOURCE_COMMIT}.",
                    record_digest=digest,
                    record_size=10,
                )


    def test_build_provenance_binds_the_inspected_base_digest(self) -> None:
        digest = "sha256:" + "1" * 64
        metadata = {
            "buildx.build.provenance": {
                "materials": [
                    {
                        "uri": f"pkg:docker/ghcr.io/element-hq/synapse@{digest}",
                        "digest": {"sha256": "1" * 64},
                    }
                ]
            }
        }
        verify_base_provenance.validate_metadata(
            metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
        )
        invalid_metadata = dict(metadata)
        invalid_metadata["buildx.build.provenance"] = {"materials": []}
        with self.assertRaises(SystemExit):
            verify_base_provenance.validate_metadata(
                invalid_metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
            )

    def test_build_provenance_accepts_exact_tagged_amd64_material(self) -> None:
        digest = "sha256:" + "3" * 64
        metadata = {
            "buildx.build.provenance": {
                "materials": [
                    {
                        "uri": (
                            "pkg:docker/ghcr.io/element-hq/synapse@v1.159.0"
                            f"?digest={digest}&platform=linux%2Famd64"
                        ),
                        "digest": {"sha256": "3" * 64},
                    }
                ]
            }
        }
        verify_base_provenance.validate_metadata(
            metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
        )
        metadata["buildx.build.provenance"]["materials"][0]["digest"]["sha256"] = "4" * 64
        with self.assertRaises(SystemExit):
            verify_base_provenance.validate_metadata(
                metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
            )
        metadata["buildx.build.provenance"]["materials"][0]["digest"]["sha256"] = "3" * 64
        metadata["buildx.build.provenance"]["materials"][0]["uri"] = (
            "pkg:docker/ghcr.io/element-hq/synapse@v1.159.0"
            f"?digest={'sha256:' + '4' * 64}&platform=linux%2Famd64"
        )
        with self.assertRaises(SystemExit):
            verify_base_provenance.validate_metadata(
                metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
            )

    def test_build_provenance_accepts_v1_tagged_amd64_dependency(self) -> None:
        digest = "sha256:" + "2" * 64
        metadata = {
            "buildx.build.provenance": {
                "buildDefinition": {
                    "resolvedDependencies": [
                        {
                            "uri": "pkg:docker/ghcr.io/element-hq/synapse@v1.159.0?platform=linux%2Famd64",
                            "digest": {"sha256": "2" * 64},
                        }
                    ]
                }
            },
            "buildx.build.warnings": [],
        }
        verify_base_provenance.validate_metadata(
            metadata, "ghcr.io/element-hq/synapse:v1.159.0", digest
        )
        for invalid in (
            {
                **metadata,
                "buildx.build.provenance": {
                    "buildDefinition": {
                        "resolvedDependencies": [
                            {
                                "uri": "pkg:docker/ghcr.io/element-hq/synapse@v1.159.0?platform=linux%2Farm64",
                                "digest": {"sha256": "2" * 64},
                            }
                        ]
                    }
                },
            },
            {**metadata, "buildx.build.warnings": [{"message": "warning"}]},
        ):
            with self.assertRaises(SystemExit):
                verify_base_provenance.validate_metadata(
                    invalid, "ghcr.io/element-hq/synapse:v1.159.0", digest
                )


if __name__ == "__main__":
    unittest.main()
