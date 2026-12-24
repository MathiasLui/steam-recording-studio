# Releasing Steam Recording Studio

Both installers build on x86-64 Linux. The Linux installer bundles the Python and Qt runtime with PyInstaller. The Windows build uses NSIS, the Windows embeddable Python distribution and Windows Qt wheels. The build verifies those Windows downloads against pinned SHA-256 digests. Both installers are unsigned. The optional FFmpeg command-line download happens on the user's machine.

## Publish to GitHub

Keep [docs/releases/next.md](docs/releases/next.md) up to date as changes land. Keep both **Features** and **Bug fixes** headings. To reserve the draft for a specific version, put `<!-- Release v0.6.0 -->` on the first line with the intended tag. The script will reject a different version. Add Markdown bullets for users. If a section has no entries, write “None this time.” Check the [README](README.md) and [guide](docs/guide.md) before publishing.

Before publishing, compare the finished editor with the previous public release. List only changes people will notice when upgrading. Include a bug fix only if the bug affected the previous release. Describe a new feature once, leaving out problems found and fixed while developing it.

Commit the work on `main` and check that GitHub is your `origin`. Configure your Git author name and email before publishing. Leave [the current version](steam_saver/__init__.py) unchanged. The commands below use Git and Python 3.11+ and work from the repository root.

| Action | Bash | PowerShell |
| --- | --- | --- |
| Preview | `bash release.sh minor` | `.\release.ps1 minor` |
| Publish after review | `bash release.sh minor --publish` | `.\release.ps1 minor --publish` |

Choose `patch`, `minor`, `major` or the exact corresponding version. For example, after `v0.5.0` the choices are `0.5.1`, `0.6.0` and `1.0.0`. The preview reads the remote and prints the target version and release notes without writing anything. A dirty checkout, missing notes, conflicting tag, stale main branch or unexpected version stops the command.

With `--publish`, the script updates the version, archives the notes as `docs/releases/vX.Y.Z.md`, resets the draft and commits those files. Git [pushes main and the tag together](https://git-scm.com/docs/git-push#Documentation/git-push.txt---atomic). If the push is rejected, inspect the local commit and the remote. After resolving the issue, rerun the same command to retry that commit. Never move a published tag.

The [Build installers workflow](.github/workflows/release.yml) checks the version and notes, builds both installers on Linux and tests the Windows package on a Windows runner. After the tests pass it publishes the installers and checksums with the archived Markdown as [the release description](https://cli.github.com/manual/gh_release_create). Follow progress under **Actions**. Editing an archived file later does not change an existing GitHub release.

For a test build, choose **Actions → Build installers → Run workflow** and select a branch. Download the **installers** artifact from the completed run. Manual runs skip publication.

## Local build

On an x86-64 Linux machine with Git, Bash, Python 3, tar, sha256sum and rootless Podman, run this as your regular user.

```bash
bash packaging/release.sh
```

The first run downloads the build image, Qt, Python, FFmpeg and packaging dependencies. Allow several GB of free space. Later runs reuse the local Podman image and verified Windows downloads under `build/downloads/`. The script stages a clean copy of the commit, runs tests using generated footage, builds and checks the Linux installer in a temporary data directory, then builds the Windows installer. Your installed app and settings stay in place. Nothing is published.

Find four files in `dist/` with the same version prefix. The `.run` is the Linux installer, the `.exe` is the Windows installer, the `-source.zip` contains the Git snapshot and `-SHA256SUMS` covers the other three. Rebuilding the same version replaces that version's local output files. To verify them together, run

```bash
tag=$(python3 -c 'from steam_saver import __version__; print("v" + __version__)')
(cd dist && sha256sum -c "Steam-Recording-Studio-$tag-SHA256SUMS")
```

Before distributing, close the previous app and try the installers on your target systems. In particular, check opening a recording, audio playback, export and uninstall on Windows. The Linux and GitLab builds cross-package Windows and do not run the Windows executable.

### Native Linux alternative

For a prepared build host without Podman, install the system packages listed in [prepare-debian.sh](packaging/prepare-debian.sh) using your distribution's package manager. That script targets disposable containers. Ensure `makensis`, `desktop-file-validate`, `ffmpeg` and `ffprobe` are on PATH and that the desktop audio service is available. Use a complete Python 3.13 installation including its license file. The installer inherits the build host's glibc requirements.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python3 -m pip install PySide6==6.10.2 pyinstaller==6.19.0 Pillow
bash packaging/release.sh native
```

For just one installer, use `bash packaging/release.sh linux` or `bash packaging/release.sh windows` in that environment. After building both from the same commit, `bash packaging/release.sh bundle` creates the source ZIP and checksums.

## GitLab

### First push

1. Create an empty GitLab project. If you have already pushed this repository, skip the remote setup below.
2. Enable CI/CD and the package registry. Provide an x86-64 Linux [runner that accepts untagged jobs](https://docs.gitlab.com/ci/runners/configure_runners/) and supports Docker images with root inside the container. A compatible hosted Linux runner works. It needs network access to the image registry, Debian, PyPI, python.org and GitLab. The pipeline uses GitLab's built-in job token. No personal token or Windows runner is needed.
3. Push the branch containing [the pipeline](.gitlab-ci.yml). Replace the example URL with your project's clone URL. If `origin` already points elsewhere, add a remote named `gitlab` and use that name in both push commands.

```bash
git remote -v
git remote add origin git@gitlab.com:GROUP/PROJECT.git
git push -u origin HEAD
```

A normal branch push skips the release pipeline. You can restrict creation of `v*` tags to maintainers in the project's protected tag settings.

### Build without publishing

In GitLab open [Build → Pipelines → New pipeline](https://docs.gitlab.com/ci/pipelines/), select your branch and start the pipeline. No variables are required. Get the Linux and Windows installers from the separate `linux` and `windows` jobs and the source ZIP and checksums from `bundle` under [Build → Artifacts](https://docs.gitlab.com/ci/jobs/job_artifacts/). Extract the three artifact archives into the same directory. The configured artifact retention is 14 days. Manually running a pipeline against a tag also skips publication.

### Publish a version

Check that the current commit is the one you want to distribute. Push the branch and then the matching tag. The tag push triggers a fresh build. You can skip the local build entirely.

```bash
git log -1 --oneline
git push origin HEAD
tag=$(python3 -c 'from steam_saver import __version__; print("v" + __version__)')
git tag "$tag"
git push origin "refs/tags/$tag"
```

Only pushes of tags like `v0.4.3` trigger publication. A numeric tag that disagrees with the source version fails the build. After both installers and the bundle succeed, the publish job verifies checksums, uploads the four files to the [generic package registry](https://docs.gitlab.com/user/packages/generic_packages/) and creates a [GitLab release](https://docs.gitlab.com/user/project/releases/) under **Deploy → Releases**. Keep the corresponding package files there so the download links keep working. Private projects require appropriate access to download them.

### If a build fails

- **No pipeline** — check the tag spelling and the presence of `.gitlab-ci.yml` at that commit. For a branch build use New pipeline.
- **Pending** — check runner availability, untagged job settings and any compute quota.
- **Artifact upload rejected** — allow at least 100 MB per installer archive in GitLab and any reverse proxy. Check the package registry's individual file limit too.
- **Hash mismatch** — remove only the failed download named in the error from `build/downloads/` and retry. If it persists, verify the upstream file before changing a pinned digest.
- **Publish failed** — check package permissions, protected tags, existing releases and any partially uploaded files. Retry the failed job after correcting access or connectivity. Use a new version if the files have changed.
