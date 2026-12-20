"""Contract tests for publishing exact verified artifacts without replacement."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / "scripts" / "publish-verified-release.sh"
MOCK = r"""
git() {
  if [[ "$1 $2 $3" != "ls-remote --tags origin" ]]; then
    printf 'unexpected git call: %s\n' "$*" >&2
    return 5
  fi
  if [[ -n "$STUB_TAG" ]]; then
    printf '%s\trefs/tags/v0.1.169\n' "$STUB_TAG"
  fi
}
gh() {
  if [[ "$1" == api ]]; then
    if [[ "$STUB_API_FAIL" == 1 ]]; then
      return 4
    fi
    printf '%s\n' "$STUB_RELEASES"
    return
  fi
  printf 'MUTATION %s\n' "$*" >&2
}
"""
SOURCE = "4da58ee082f8c3475914c1202e8c8ef49ca4d9fa"
OTHER = "123456789abcdef9999999987654321000000000"
TAG = "v0.1.169"


@unittest.skipUnless(os.name == "posix" and all(shutil.which(x) for x in ("bash", "jq", "sha256sum")),
                     "requires the release runner's shell tools")
class ReleasePublishingTest(unittest.TestCase):
    def run_publish(self, records, tag=SOURCE, api_fail=False, apk=True):
        self.setup = ROOT / "scripts" / "check-release-tag.sh"
        self.apk = ROOT / "scripts" / "release-notes.sh"
        notes = str(self.apk)
        result = subprocess.run(
            ["bash", "-c", MOCK + PUBLISH.read_text(), "--", TAG, SOURCE,
             str(self.setup), str(self.apk) if apk else "", notes],
            env={**os.environ, "GITHUB_REPOSITORY": "test/AtelIer",
                 "STUB_TAG": tag, "STUB_RELEASES": json.dumps([records]),
                 "STUB_API_FAIL": "1" if api_fail else "0"},
            text=True, capture_output=True, timeout=10,
        )
        return result, [line.removeprefix("MUTATION ") for line in result.stderr.splitlines()
                        if line.startswith("MUTATION ")]

    def record(self, draft=False, assets=None, target=SOURCE):
        return dict(tag_name=TAG, draft=draft, prerelease=False,
                    target_commitish=target, assets=assets or [])

    def test_existing_exact_tag_without_release_creates_verified_tag_release(self):
        result, writes = self.run_publish([])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(writes), 1)
        self.assertIn("release create " + TAG, writes[0])
        self.assertIn("--verify-tag", writes[0])
        self.assertNotIn("--target", writes[0])

    def test_release_without_apk_publishes_setup_only(self):
        # 決まった鍵で署名できなかった APK（debug の鍵）は前の版の上から入らないので、Release に付けない（B-425）
        result, writes = self.run_publish([], apk=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(writes), 1)
        self.assertIn(f"release create {TAG} {self.setup} --repo", writes[0])
        self.assertNotIn("release-notes.sh --repo", writes[0])

    def test_wrong_commit_blocks_writes(self):
        result, writes = self.run_publish([], tag=OTHER)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not tested commit", result.stderr)
        self.assertEqual(writes, [])

    def test_partial_public_release_uploads_only_missing_file(self):
        setup = ROOT / "scripts" / "check-release-tag.sh"
        digest = hashlib.sha256(setup.read_bytes()).hexdigest()
        result, writes = self.run_publish([self.record(assets=[
            dict(name=setup.name, state="uploaded", digest="sha256:" + digest),
        ])])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(writes, [f"release upload {TAG} {self.apk} --repo test/AtelIer"])

    def test_exact_draft_gets_missing_files_and_then_is_published(self):
        result, writes = self.run_publish([self.record(draft=True)], tag="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(writes, [
            f"release upload {TAG} {self.setup} {self.apk} --repo test/AtelIer",
            f"release edit {TAG} --repo test/AtelIer --draft=false --latest",
        ])

    def test_draft_without_tag_must_target_exact_commit(self):
        result, writes = self.run_publish([self.record(draft=True, target="main")], tag="")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(writes, [])

    def test_asset_conflict_or_api_error_never_writes(self):
        setup = ROOT / "scripts" / "check-release-tag.sh"
        for records, api_fail in [
            ([self.record(assets=[dict(name=setup.name, state="uploaded", digest="sha256:wrong")])], False),
            ([], True),
        ]:
            with self.subTest(records=records, api_fail=api_fail):
                result, writes = self.run_publish(records, api_fail=api_fail)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(writes, [])


if __name__ == "__main__":
    unittest.main()
