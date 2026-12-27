#!/usr/bin/env bash
set -euo pipefail
umask 022
export LC_ALL=C TZ=UTC
export HOME=/work/home
export PKG_CONFIG_PATH= PKG_CONFIG_LIBDIR=/opt/ffbuild/lib/pkgconfig
export ZERO_AR_DATE=1
jobs=${VIXEN_BUILD_JOBS:-12}
mkdir -p "$HOME" /work/zlib /work/dav1d /work/ffmpeg /work/evidence
# /opt/ffbuild is a new tmpfs. The toolchain image's prebuilt libraries
# cannot satisfy configure or the link step.
[[ ! -e /opt/ffbuild/lib ]]
for component in zlib dav1d ffmpeg; do
    tar -xJf "/package/sources/$component.tar.xz" -C "/work/$component"
done
(
    cd /work/zlib
    ./configure --prefix=/opt/ffbuild --static
    make -j"$jobs"
    make install
)
# Cross compilation needs compiler checks, but does not need to run Windows
# test binaries. Preserve the effective file for the build record.
sed '/^exe_wrapper[[:space:]]*=/d' /package/toolchain/cross.meson > /work/evidence/cross.meson
meson setup /work/dav1d-build /work/dav1d --cross-file /work/evidence/cross.meson \
    --prefix /opt/ffbuild --libdir lib --buildtype release --default-library static \
    -Denable_tools=false -Denable_tests=false
ninja -C /work/dav1d-build -j "$jobs"
ninja -C /work/dav1d-build install
pkg-config --modversion zlib dav1d | tee /work/evidence/library-versions.txt
sha256sum /opt/ffbuild/lib/libz.a /opt/ffbuild/lib/libdav1d.a > /work/evidence/static-libraries.sha256
(
    cd /work/ffmpeg
    ./configure "$@" --logfile=/work/evidence/configure.log \
        --extra-ldexeflags=-Wl,-Map,/work/evidence/ffmpeg.map
    make -j"$jobs" ffmpeg.exe
    x86_64-w64-mingw32-objdump -f -p ffmpeg.exe > /work/evidence/pe.txt
    cp ffmpeg.exe /work/ffmpeg.exe
)
# Confirm the linked archives came from the source-built prefix.
grep -q '/opt/ffbuild/lib/libz\.a' /work/evidence/ffmpeg.map
grep -q '/opt/ffbuild/lib/libdav1d\.a' /work/evidence/ffmpeg.map
