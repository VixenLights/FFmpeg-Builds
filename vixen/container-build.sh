#!/usr/bin/env bash
set -euo pipefail
umask 022
export LC_ALL=C TZ=UTC
# The public compiler image supplies GCC and binutils. Its MinGW startup
# objects differ from the reviewed checkout, so install that CRT and headers
# into this disposable container before linking the candidate.
if [[ $EUID -eq 0 && ${VIXEN_RUNTIME_READY:-0} != 1 ]]; then
    (
        export TARGET=win64 SOURCE_DATE_EPOCH=0
        COMPILER_SYSROOT=$(realpath "$(x86_64-w64-mingw32-gcc -print-sysroot)/mingw")
        export COMPILER_SYSROOT
        test -d "$COMPILER_SYSROOT/lib"
        mkdir /tmp/vixen-mingw
        tar -xJf /package/toolchain/mingw-w64.tar.xz -C /tmp/vixen-mingw
        cd /tmp/vixen-mingw
        source /package/toolchain/10-mingw.sh
        ffbuild_dockerbuild
        cp -a /opt/mingw/. /
    )
    export VIXEN_RUNTIME_READY=1
    exec setpriv --reuid "${VIXEN_BUILD_UID:?}" --regid "${VIXEN_BUILD_GID:?}" \
        --clear-groups bash "$0" "$@"
fi
export HOME=/work/home
export PKG_CONFIG_PATH= PKG_CONFIG_LIBDIR=/opt/ffbuild/lib/pkgconfig
export ZERO_AR_DATE=1
jobs=${VIXEN_BUILD_JOBS:-12}
mkdir -p "$HOME" /work/zlib /work/dav1d /work/ffmpeg /work/evidence
sha256sum "$(x86_64-w64-mingw32-gcc -print-file-name=crt2.o)" \
    "$(x86_64-w64-mingw32-gcc -print-file-name=libmingw32.a)" \
    "$(x86_64-w64-mingw32-gcc -print-file-name=libmingwex.a)" > /work/evidence/mingw-runtime.sha256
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
