"""Exercise the publication step with a local stand-in for GitHub CLI."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from textwrap import dedent
import unittest


@unittest.skipUnless(shutil.which('bash') and shutil.which('jq'), 'Requires Bash and jq like the release runner')
class PublishNightlyTests(unittest.TestCase):
    def publish(self, target, tag_commit=None):
        workflow = Path(__file__).resolve().parents[1] / 'workflows/release-packages.yml'
        script = dedent(workflow.read_text().split('      - name: Attach packages and publish nightly builds')[1]
                        .split('        run: |\n')[1])
        tag = 'v1.2.3-nightly.20261210'
        refs = [{'ref': 'refs/tags/' + tag, 'object': {'sha': tag_commit}}] if tag_commit else []
        env = dict(os.environ, RELEASE_TAG=tag, GITHUB_SHA='b' * 40, GITHUB_REF='refs/heads/develop',
                   GH_REPO='pymedusa/Medusa', REFS=json.dumps(refs),
                   DRAFT=json.dumps({'isDraft': True, 'targetCommitish': target}))
        stub = """
        gh() {
          case "$1 $2" in
            "release view") echo "$DRAFT" ;;
            "api "*) echo "$REFS" ;;
            "release upload"|"release edit") echo "$2" ;;
            *) exit 2 ;;
          esac
        }
        """
        with tempfile.TemporaryDirectory() as work:
            return subprocess.run(['bash', '-c', stub + script], env=env, cwd=work, capture_output=True, text=True)

    def test_retry_rejects_stale_draft_or_tag_before_upload(self):
        for target, tag_commit in [('a' * 40, None), ('b' * 40, 'a' * 40)]:
            with self.subTest(target=target, tag_commit=tag_commit):
                result = self.publish(target, tag_commit)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')

    def test_retry_same_commit_uploads_and_publishes(self):
        for tag_commit in (None, 'b' * 40):
            result = self.publish('b' * 40, tag_commit)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), ['upload', 'edit'])
