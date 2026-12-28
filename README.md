# FFmpeg builds for Vixen

This repository builds the Windows x64 FFmpeg executable intended for use by [Vixen](https://github.com/VixenLights/Vixen), including the Video effect's media probing and frame extraction. It is a fork of [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds), adapted to publish versioned, reproducible Vixen releases with their corresponding source. Replacing the executable in Vixen and verifying its installer are separate integration steps; a release here is not automatically included in Vixen.

Each [Vixen FFmpeg release](https://github.com/VixenLights/FFmpeg-Builds/releases) contains a matched set:

- `ffmpeg.exe` — the Windows x64 executable.
- `ffmpeg-win64-corresponding-source.tar.xz` — the source inputs, build scripts, version lock, inventory, and license materials needed for replay.
- `ffmpeg-win64-manifest.json` — the build provenance, configuration, input identities, and output sizes and SHA-256 hashes.

The Vixen recipe builds a static GPL version 3-or-later variant with zlib and dav1d. It uses a pinned Linux amd64 compiler image, builds the required MinGW runtime and libraries from the recorded sources, and compiles with container networking disabled. Automatic external-library detection is disabled; the published configuration does not include every capability of the upstream project's builds. The `vixen/locks/` directory contains independent locks for the supported FFmpeg versions; the `VIXEN_FFMPEG_VERSION` GitHub repository variable selects a lock for the release workflow.

To verify and rebuild a published release, follow the instructions in [vixen/README.md](vixen/README.md), which are also included in the source archive as `README-rebuild.md`. The published archive, not GitHub's generated source snapshot of this fork, contains the corresponding build inputs. The fork's own license is in [LICENSE](LICENSE); each release archive contains the applicable component licenses and notices.

## Build a local candidate

Use Linux x86-64 with Bash, Git, Python 3.11 or later, GNU tar, xz, curl, and Docker. Debian WSL is suitable. Run the following from the fork root, substituting an existing lock version and fresh absolute input and output directories:

```bash
FFMPEG_VERSION=9.1
python3 vixen/build_package.py check-lock "$FFMPEG_VERSION"
PYTHONDONTWRITEBYTECODE=1 python3 vixen/provision_inputs.py "$FFMPEG_VERSION" /absolute/new-inputs
PYTHONDONTWRITEBYTECODE=1 bash vixen/build-release.sh "$FFMPEG_VERSION" /absolute/new-inputs /absolute/new-dist
```

Provisioning fetches the locked source inputs and compiler image and verifies their hashes. Both directories must not already exist. The build then runs offline and writes the three release assets and local compiler/linker evidence to the output directory. A local build made from an uncommitted recipe is a candidate, not a publishable release. See [vixen/README.md](vixen/README.md) for the input layout and rebuild details.

## Update to an upstream FFmpeg release

Carry out the following steps from a clean checkout of this fork on Linux. Review the [upstream FFmpeg release](https://ffmpeg.org/download.html) and choose the release to support. Keep existing locks and tags unchanged so earlier releases remain independently reproducible.

1. **Create a separate lock.** Copy a reviewed lock, for example `vixen/locks/9.1.json`, to `vixen/locks/<version>.json`. Change `version`, `sources.ffmpeg.revision`, `sources.ffmpeg.sha256`, and `sourceDateEpoch` to the selected upstream release. Review the dependency revisions, compiler image and support records, licenses, and configure flags for the new release rather than assuming they are compatible. Set `validatedExecutableSha256` to 64 zeroes temporarily; do not publish with this placeholder.

2. **Resolve and hash the exact upstream source.** The following example uses FFmpeg's usual `n<version>` tag; confirm the actual upstream tag and replace it if needed. It fetches the tag in a temporary repository and creates the same LF source archive used by provisioning:

   ```bash
   FFMPEG_VERSION=9.1                    # Replace with the new release
   UPSTREAM_TAG="n${FFMPEG_VERSION}"
   SCRATCH_DIR="$(mktemp -d)"
   git init --quiet "$SCRATCH_DIR/ffmpeg"
   git -C "$SCRATCH_DIR/ffmpeg" fetch --depth=1 https://github.com/FFmpeg/FFmpeg.git "refs/tags/$UPSTREAM_TAG"
   FFMPEG_COMMIT="$(git -C "$SCRATCH_DIR/ffmpeg" rev-parse 'FETCH_HEAD^{commit}')"
   git -C "$SCRATCH_DIR/ffmpeg" show -s --format='%H %ct' "$FFMPEG_COMMIT"
   git -C "$SCRATCH_DIR/ffmpeg" ls-tree -r "$FFMPEG_COMMIT" | awk '$1 == "160000" {print}'
   git -C "$SCRATCH_DIR/ffmpeg" -c core.autocrlf=false archive --format=tar --output="$SCRATCH_DIR/ffmpeg.tar" "$FFMPEG_COMMIT"
   xz -T1 -c "$SCRATCH_DIR/ffmpeg.tar" > "$SCRATCH_DIR/ffmpeg.tar.xz"
   sha256sum "$SCRATCH_DIR/ffmpeg.tar.xz"
   ```

   Record the full commit as `sources.ffmpeg.revision`, the commit timestamp as `sourceDateEpoch`, and the archive digest as `sources.ffmpeg.sha256`. If the tree contains submodules or required sources outside the Git tree, capture and verify them explicitly and update the recipe before proceeding. If other dependency or toolchain inputs change, record and verify their exact origins, versions, digests, and licenses too. The current recipe supports the three source components named in the existing locks; adding a dependency or patch requires a reviewed recipe change and regression checks for existing versions.

3. **Provision and build a candidate.** After updating the lock, run the candidate commands above with the new version and fresh absolute directories. `check-lock` validates the lock's structure; provisioning independently obtains and verifies its inputs. If a hash or toolchain check fails, investigate the input rather than bypassing verification.

4. **Replay and validate.** Verify the candidate manifest's asset sizes and hashes, extract its corresponding-source archive into a fresh directory, and follow its `verify-inventory.sh` and `rebuild.sh` instructions using the pinned compiler image. Compare the rebuilt executable with the candidate using `sha256sum` and `cmp`. On Windows, compare the shipped Vixen executable and the candidate against representative Video effect fixtures, including supported containers and codecs, metadata, BMP and PNG frames, scaling, crop, rotation, seeking, and timing. Exercise the candidate in a disposable Vixen profile with a fresh cache. Investigate and document any differences before accepting the candidate.

5. **Lock the tested executable.** Set `validatedExecutableSha256` in the new lock to the SHA-256 of the Windows-tested candidate. Check the lock again and review the lock, source closure, notices, build evidence, replay result, and Windows results. The release verification step rejects an executable whose digest differs from this value. Commit the reviewed changes before publishing; the workflow rejects a dirty recipe or mismatched commit.

6. **Publish the versioned release.** Confirm no other release workflow is using the shared version variable, then set the `VIXEN_FFMPEG_VERSION` repository variable to the new version. Create and push `vixen-ffmpeg-<version>` at the reviewed fork commit. The tag triggers `.github/workflows/vixen-release.yml`, which provisions the locked inputs, builds offline, verifies the tested executable digest and source package, and publishes the three assets together. A manual workflow dispatch must also target the release tag. For a corrected release that needs a new commit, use a new tag such as `vixen-ffmpeg-<version>-r2`; do not replace an already published asset set.

7. **Verify as a recipient.** Download all three assets from the published tag into a fresh directory, verify their sizes and hashes against the manifest, verify the archive inventory, and rebuild from the released source with the documented toolchain. Compare the published and rebuilt executable bytes and repeat the Windows compatibility checks. Record the release links, commit, workflow run, hashes, replay result, and any compatibility differences. Keep Vixen's later binary replacement, license notices, installer verification, and exact-byte CI check in its integration work.
