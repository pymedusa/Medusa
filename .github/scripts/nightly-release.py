"""Select a dated nightly, skipping unchanged commits and published daily builds."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


NIGHTLY_TAG = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+-nightly\.[0-9]{8}')


def api(repository, path, token):
    request = Request(
        'https://api.github.com/repos/{0}/{1}'.format(repository, path),
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json'},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def complete(release):
    tag = release['tag_name']
    required = {'medusa-{0}.tar.gz'.format(tag), 'medusa-{0}.zip'.format(tag),
                'SHA256SUMS', 'attestation.jsonl'}
    uploaded = {asset['name'] for asset in release['assets'] if asset['state'] == 'uploaded'}
    return release['prerelease'] and required.issubset(uploaded)


def select_nightly(repository, commit, version, now, token):
    if not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('Expected the full develop commit SHA')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Expected an X.Y.Z application version')
    if now.tzinfo is None:
        raise ValueError('Build time must include a timezone')
    tag = 'v{0}-nightly.{1}'.format(version, now.astimezone(timezone.utc).strftime('%Y%m%d'))
    try:
        today = api(repository, 'releases/tags/' + tag, token)
    except HTTPError as error:
        if error.code != 404:
            raise
    else:
        if not today['draft']:
            if today['tag_name'] != tag or not complete(today):
                raise ValueError('Published nightly is incomplete; refusing to overwrite it')
            return tag, False

    # GitHub lists releases newest first. Paginate past stable releases/drafts
    # rather than treating an off-page nightly as a missing previous build.
    page = 1
    while True:
        releases = api(repository, 'releases?per_page=100&page={0}'.format(page), token)
        published = [release for release in releases
                     if not release['draft'] and NIGHTLY_TAG.fullmatch(release['tag_name'])]
        if published:
            latest = published[0]
            if not complete(latest):
                raise ValueError('Previous published nightly is incomplete')
            source = api(repository, 'commits/' + quote(latest['tag_name'], safe=''), token)
            if not re.fullmatch(r'[a-f0-9]{40}', source['sha']):
                raise ValueError('Invalid nightly source commit')
            return tag, source['sha'] != commit
        if len(releases) < 100:
            return tag, True
        page += 1


if __name__ == '__main__':
    common = Path('medusa/common.py').read_text(encoding='utf-8')
    version = re.search(r"^VERSION = ['\"]([^'\"]+)['\"]", common, re.MULTILINE).group(1)
    tag, build = select_nightly(os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_SHA'], version,
                                datetime.now(timezone.utc), os.environ['GH_TOKEN'])
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write('build={0}\nrelease_tag={1}\n'.format(str(build).lower(), tag))
