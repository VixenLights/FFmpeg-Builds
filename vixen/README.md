# Rebuild Vixen's Windows x64 FFmpeg

Use a Linux x86-64 environment with Bash, Python 3.11 or later, GNU tar and xz, and Docker. The version lock records a publicly available upstream compiler image pinned to its Linux amd64 manifest digest and config digest. Provision it before disconnecting from the network. You can save the pulled image with `docker image save` and transfer it to an offline Docker installation with `docker image load`. The rebuild checks the manifest reference, local image ID, and architecture. The image's `/opt/ffbuild` contents are hidden during compilation so prebuilt zlib and dav1d libraries cannot be used.

From a fresh directory, verify the published archive's byte size and SHA-256 against the manifest, list its members, and unpack it with `tar -xJf ffmpeg-win64-corresponding-source.tar.xz -C source` after creating `source`. Then run:

    cd source
    bash verify-inventory.sh
    image=$(python3 -c 'import json; print(json.load(open("build.lock.json"))["toolchain"]["image"])')
    docker pull --platform linux/amd64 "$image"
    # The remaining build can run offline.
    bash rebuild.sh

The result is `out/ffmpeg.exe`, with the linker map, configure log and PE inspection in `out/evidence/`. The container uses `--pull=never --network=none` and starts with empty work directories. It compiles zlib, dav1d and FFmpeg from the bundled input archives. Use a fresh extraction for each replay, or pass a new absolute output directory outside the extraction to `rebuild.sh` to keep the inventory unchanged. Compare results with `sha256sum` and `cmp` and test them on Windows.

## Build a local candidate

From the fork root, supply `sources/ffmpeg.tar.xz`, `sources/zlib.tar.xz`, `sources/dav1d.tar.xz` and `toolchain/cross.meson` in the input directory. Supply the other files listed in `toolchain.support` under `toolchain/`. They contain the compiler runtime source releases, applicable license texts in their source archives, the upstream toolchain recipes, the exact crosstool-NG tree with its GCC patch series, and the observed package inventory. Replay builds the pinned MinGW headers, CRT and winpthreads in a disposable container, then builds FFmpeg, zlib and dav1d from the bundled sources. It uses the exact preprovisioned GCC and binutils programs. Each FFmpeg, zlib, or dav1d source archive is an LF checkout snapshot created with `git -c core.autocrlf=false archive --format=tar COMMIT | xz -T1` from the recorded Git origin and full commit. Check the commit, preserve any required submodule content and sources outside the Git tree explicitly, and match the compressed bytes against the reviewed lock before building. The Meson cross file comes from the pinned toolchain image's `/cross.meson`. The initial three source trees contain no submodules. There are no source patches in this recipe.

    python3 vixen/build_package.py check-lock 7.1
    PYTHONDONTWRITEBYTECODE=1 python3 vixen/provision_inputs.py 7.1 /absolute/inputs
    bash vixen/build-release.sh 7.1 /absolute/inputs /absolute/new-dist

`new-dist` contains the three release assets and local build evidence. The manifest identifies any build from a dirty recipe checkout. Publish from a reviewed committed fork revision only.

## Add a version

Copy `vixen/locks/7.1.json` to a new file named for the target version, such as `vixen/locks/9.1.json` when that version is selected. Update the version, FFmpeg revision and source timestamp, dependency records, toolchain identifier, and configure options there. Generate and hash the new sources and cross file. Run `check-lock` with the new version, then build into a fresh output directory, perform archive-only offline replay, and repeat the Windows compatibility tests. Record the Windows-validated executable SHA-256 in `validatedExecutableSha256`. The workflow expects the `VIXEN_FFMPEG_VERSION` repository variable and the `vixen-ffmpeg-<version>` tag to agree. Push the tag at the reviewed fork commit to build and publish the matched set. Use a new tag with a numeric suffix such as `-r2` when replacing an unsuccessful release attempt that requires a new commit. Release verification rejects a different executable digest. The release source archive comes from the workflow assets. Keep the 7.1 lock and its input files independently available. If a future release adds a dependency or patch, extend and test the shared build recipe for that new input and rerun the 7.1 checks.

The `licenses/` directory records the license texts and notices for the source sets and build scripts in the archive. Inspect `out/evidence/ffmpeg.map` to distinguish the rebuilt libraries from standard compiler runtime and Windows system inputs.
