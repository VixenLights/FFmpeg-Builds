# Rebuild Vixen's Windows x64 FFmpeg

Use a Linux x86-64 environment with Bash, Python 3.11 or later, GNU tar and xz, and Docker. The version lock gives the exact Docker image ID and its recorded origin. The M2B prototype uses the locally built upstream Windows cross-toolchain image. If transferring to another machine, export it from the trusted producer with `docker image save IMAGE_ID -o toolchain.tar`, transfer `toolchain.tar` separately, and provision with `docker image load -i toolchain.tar`. Compare `docker image inspect --format '{{.Id}}' IMAGE_ID` with `toolchain.imageId` in the lock. Use the full ID for these commands. Do not rely on a rolling tag. This image is a separately provisioned prerequisite. Its `/opt/ffbuild` contents are hidden during the build so no prebuilt zlib or dav1d can be consumed. The build uses the compiler, Windows sysroot and build tools from the image.

From a fresh directory, verify the published archive's byte size and SHA-256 against the manifest, list its members, and unpack it with `tar -xJf ffmpeg-win64-corresponding-source.tar.xz -C source` after creating `source`. Then run:

    cd source
    bash verify-inventory.sh
    bash rebuild.sh

The result is `out/ffmpeg.exe`, with the linker map, configure log and PE inspection in `out/evidence/`. The container uses `--pull=never --network=none` and starts with empty work directories. It compiles zlib, dav1d and FFmpeg from the bundled input archives. Use a fresh extraction for each replay, or pass a new absolute output directory outside the extraction to `rebuild.sh` to keep the inventory unchanged. Compare results with `sha256sum` and `cmp` and test them on Windows.

## Build a local candidate

From the fork root, supply `sources/ffmpeg.tar.xz`, `sources/zlib.tar.xz`, `sources/dav1d.tar.xz` and `toolchain/cross.meson` in the input directory. Supply the other files listed in `toolchain.support` under `toolchain/`. They contain the compiler runtime source releases, applicable license texts in their source archives, the upstream toolchain recipes, the exact crosstool-NG tree with its GCC patch series, and the observed package inventory. Replay builds FFmpeg, zlib, and dav1d from source and uses the exact preprovisioned compiler and Windows sysroot. It does not compile the compiler. Each FFmpeg, zlib, or dav1d source archive is an LF checkout snapshot created with `git -c core.autocrlf=false archive --format=tar COMMIT | xz -T1` from the recorded Git origin and full commit. Check the commit, preserve any required submodule content and sources outside the Git tree explicitly, and match the compressed bytes against the reviewed lock before building. The Meson cross file comes from the pinned toolchain image's `/cross.meson`. The initial three source trees contain no submodules. There are no source patches in this recipe.

    python3 vixen/build_package.py check-lock 7.1
    bash vixen/build-release.sh 7.1 /absolute/inputs /absolute/new-dist

`new-dist` contains the three release assets and local build evidence. The manifest identifies any build from a dirty recipe checkout. Publish from a reviewed committed fork revision only.

## Add a version

Copy `vixen/locks/7.1.json` to a new file named for the target version, such as `vixen/locks/9.1.json` when that version is selected. Update the version, FFmpeg revision and source timestamp, dependency records, toolchain identifier, and configure options there. Generate and hash the new sources and cross file. Run `check-lock` with the new version, then build into a fresh output directory, perform archive-only offline replay, and repeat the Windows compatibility tests. The workflow should pass the selected version to the same entry point. Keep the 7.1 lock and its input files independently available. If a future release adds a dependency or patch, extend and test the shared build recipe for that new input and rerun the 7.1 checks.

The `licenses/` directory records the license texts and notices for the source sets and build scripts in the archive. Inspect `out/evidence/ffmpeg.map` to distinguish the rebuilt libraries from standard compiler runtime and Windows system inputs.
