"""Plan or publish a GitHub release from a clean main branch using only Python and Git."""

import argparse
import os
import re
import subprocess
from pathlib import Path

VERSION = Path('steam_saver/__init__.py')
NOTES = Path('docs/releases')
DRAFT = NOTES / 'next.md'
TEMPLATE = '## Features\n\n\n## Bug fixes\n'
NUMBER = r'(?:0|[1-9][0-9]*)'
SEMVER = rf'{NUMBER}\.{NUMBER}\.{NUMBER}'
ASSIGNMENT = re.compile(rf"""^__version__ = ['"]({SEMVER})['"]$""", re.MULTILINE)


def git(*args):
    return subprocess.run(['git', *args], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def version():
    matches = ASSIGNMENT.findall(VERSION.read_text(encoding='utf-8'))
    if len(matches) != 1:
        raise ValueError(f'Expected one X.Y.Z version in {VERSION}.')
    return matches[0]


def notes(path, tag):
    body = path.read_text(encoding='utf-8').strip()
    if body.startswith('<!-- Release ') and body.splitlines()[0] != f'<!-- Release {tag} -->':
        raise ValueError(f'The release version in {path} does not match {tag}.')
    for title in ('Features', 'Bug fixes'):
        headings = re.findall(rf'^## {title}$', body, re.MULTILINE)
        if len(headings) != 1:
            raise ValueError(f'Expected one "## {title}" heading in {path}.')
    if not re.search(r'^- \S', body, re.MULTILINE):
        raise ValueError(f'Add at least one release note as a Markdown bullet in {path}.')
    return body


def check_tag(tag):
    if tag != 'v' + version():
        raise ValueError(f'Expected v{version()}, got {tag}.')
    notes(NOTES / f'{tag}.md', tag)


def remote_version():
    if git('remote', 'get-url', '--push', '--all', 'origin') != git('remote', 'get-url', 'origin'):
        raise ValueError('Use a single matching fetch and push URL for origin.')
    refs = {}
    for line in git('ls-remote', '--refs', 'origin', 'refs/heads/main', 'refs/tags/v*').splitlines():
        sha, ref = line.split()
        refs[ref] = sha
    if (
        'refs/heads/main' not in refs
        or subprocess.run(
            ['git', 'merge-base', '--is-ancestor', refs['refs/heads/main'], 'HEAD'], check=False
        ).returncode
    ):
        raise ValueError('Fetch origin and integrate its main branch before releasing.')
    versions = [
        tuple(map(int, ref.removeprefix('refs/tags/v').split('.')))
        for ref in refs
        if re.fullmatch('refs/tags/v' + SEMVER, ref)
    ]
    if not versions:
        raise ValueError('No published vX.Y.Z tags found on origin. Check the remote.')
    return max(versions)


def release(request, publish):
    if git('branch', '--show-current') != 'main' or git(
        'status', '--porcelain', '--untracked-files=normal'
    ):
        raise ValueError('Start from a clean main branch. Commit or set aside local changes first.')
    major, minor, patch = remote_version()
    previous = f'{major}.{minor}.{patch}'
    choices = {
        'major': f'{major + 1}.0.0',
        'minor': f'{major}.{minor + 1}.0',
        'patch': f'{major}.{minor}.{patch + 1}',
    }
    target = choices.get(request, request.removeprefix('v'))
    if target not in choices.values():
        raise ValueError(f'After v{previous}, choose one of {", ".join(choices.values())}.')
    tag = 'v' + target
    if git('tag', '--list', tag):
        raise ValueError(f'Local tag {tag} already exists.')
    archive = NOTES / f'{tag}.md'
    message = f'Release {tag}'
    # A rejected atomic push leaves the release commit intact for a retry.
    retry = version() == target and git('log', '-1', '--format=%s') == message
    if retry:
        check_tag(tag)
    elif version() != previous or archive.exists():
        raise ValueError(f'Expected source version {previous} and no existing {archive}.')
    body = notes(archive if retry else DRAFT, tag)
    print(f'origin/main   v{previous} -> {tag}\n\n{body}')
    if not publish:
        print('\nDry run. Add --publish to commit and push main and the tag together.')
        return
    if not retry:
        # Fail before touching tracked files if the checkout cannot author commits.
        git('var', 'GIT_AUTHOR_IDENT')
        git('var', 'GIT_COMMITTER_IDENT')
        source = VERSION.read_text(encoding='utf-8')
        VERSION.write_text(ASSIGNMENT.sub(f"__version__ = '{target}'", source), encoding='utf-8')
        archive.write_text(body + '\n', encoding='utf-8')
        DRAFT.write_text(TEMPLATE, encoding='utf-8')
        git('add', '--', VERSION, archive, DRAFT)
        git('commit', '-m', message, '--', VERSION, archive, DRAFT)
    check_tag(tag)
    if git('status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('Working tree changed during release preparation. Inspect it before retrying.')
    commit = git('rev-parse', 'HEAD')
    git(
        'push',
        '--atomic',
        '--no-follow-tags',
        'origin',
        f'{commit}:refs/heads/main',
        f'{commit}:refs/tags/{tag}',
    )
    git('tag', '--no-sign', tag, commit)
    print(f'Pushed {tag}. Follow Build installers in GitHub Actions for tests and publication.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('version', nargs='?', help='patch, minor, major or the next X.Y.Z')
    parser.add_argument('--publish', action='store_true', help='commit and push (default is a dry run)')
    parser.add_argument('--check-tag', help='validate an existing CI tag and its notes only')
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    try:
        if args.check_tag and not (args.version or args.publish):
            check_tag(args.check_tag)
        elif args.version and not args.check_tag:
            release(args.version, args.publish)
        else:
            parser.error('Supply a release version, or use --check-tag TAG alone.')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
