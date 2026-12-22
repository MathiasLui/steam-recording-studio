"""Publish the tested artifacts from a matching GitLab tag pipeline."""

import json
import os
import runpy
import subprocess
import urllib.request
from pathlib import Path


def main():
    version = runpy.run_path('steam_saver/__init__.py')['__version__']
    tag = f'v{version}'
    if os.environ.get('CI_PIPELINE_SOURCE') != 'push' or os.environ.get('CI_COMMIT_TAG') != tag:
        raise SystemExit(f'Expected a tag push for {tag}')
    api = f'{os.environ["CI_API_V4_URL"]}/projects/{os.environ["CI_PROJECT_ID"]}'
    headers = {'JOB-TOKEN': os.environ['CI_JOB_TOKEN']}
    base = f'Steam-Recording-Studio-{tag}'
    sums = f'{base}-SHA256SUMS'
    subprocess.run(['sha256sum', '-c', sums], cwd='dist', check=True)
    links = []
    for suffix in ('linux-x86_64.run', 'windows-x64.exe', 'source.zip', 'SHA256SUMS'):
        path = Path('dist') / f'{base}-{suffix}'
        url = f'{api}/packages/generic/steam-recording-studio/{version}/{path.name}'
        with path.open('rb') as stream:
            request = urllib.request.Request(url, data=stream, headers=headers, method='PUT')
            request.add_header('Content-Length', str(path.stat().st_size))
            request.add_header('Content-Type', 'application/octet-stream')
            with urllib.request.urlopen(request, timeout=300) as response:
                if response.status != 201:
                    raise RuntimeError(f'Upload failed for {path.name}: {response.status}')
        links.append({'name': path.name, 'url': url, 'link_type': 'package'})
    release = {
        'tag_name': tag,
        'name': f'Steam Recording Studio {tag}',
        'description': 'Download the installer for your platform. SHA-256 checksums are included.',
        'assets': {'links': links},
    }
    request = urllib.request.Request(
        f'{api}/releases', data=json.dumps(release).encode(), headers=headers, method='POST'
    )
    request.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(request, timeout=60) as response:
        if response.status != 201:
            raise RuntimeError(f'Could not create {tag}: {response.status}')
        print(f'Published {tag}')


if __name__ == '__main__':
    main()
