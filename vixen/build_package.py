"""Build and verify the Vixen Windows x64 FFmpeg source package."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory


RECIPE = Path(__file__).resolve().parent
COMPONENTS = {"ffmpeg", "dav1d", "zlib"}
INVENTORY = "inventory.sha256"
ARCHIVE = "ffmpeg-win64-corresponding-source.tar.xz"
MANIFEST = "ffmpeg-win64-manifest.json"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def capture(*command):
    return run(*command, text=True, stdout=subprocess.PIPE).stdout.strip()


def check_digest(path, expected):
    if not path.is_file():
        raise ValueError(f"missing input: {path}")
    if digest(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def read_lock(path, version=None):
    if not path.is_file():
        raise ValueError(f"unknown version or missing lock: {path.name}")
    lock = json.loads(path.read_text(encoding="utf-8-sig"))
    if (lock["schemaVersion"] != 1 or lock["target"] != "win64" or lock["variant"] != "gpl"
            or version is not None and lock["version"] != version
            or set(lock["sources"]) != COMPONENTS):
        raise ValueError(f"unsupported or inconsistent lock: {path}")
    for component in lock["sources"].values():
        if (not re.fullmatch(r"[0-9a-f]{40}", component["revision"])
                or not re.fullmatch(r"[0-9a-f]{64}", component["sha256"])):
            raise ValueError("a component has an invalid revision or SHA-256")
    toolchain = lock["toolchain"]
    if (not all(re.fullmatch(r"sha256:[0-9a-f]{64}", toolchain[key])
                for key in ("imageId", "configDigest"))
            or not toolchain["image"].endswith("@" + toolchain["imageId"])):
        raise ValueError("toolchain must pin a Docker manifest and config digest")
    for name, record in lock["toolchain"]["support"].items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or name == "cross.meson":
            raise ValueError(f"invalid toolchain support path: {name}")
        if not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
            raise ValueError(f"invalid toolchain support hash: {name}")
    flags = lock["configure"]
    required = {"--disable-autodetect", "--enable-static", "--disable-shared", "--enable-gpl",
                "--enable-version3", "--enable-zlib", "--enable-libdav1d"}
    if not required.issubset(flags) or "--enable-nonfree" in flags:
        raise ValueError("lock does not describe the supported static GPL build")
    return lock


def version_lock(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", version):
        raise ValueError(f"invalid version: {version}")
    path = RECIPE / "locks" / f"{version}.json"
    return path, read_lock(path, version)


def files(root):
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"unsupported package entry: {path}")
        name = path.relative_to(root).as_posix()
        if path.is_file() and name != INVENTORY:
            result[name] = path
    return result


def write_inventory(root):
    text = "".join(f"{digest(path)}  {name}\n" for name, path in sorted(files(root).items()))
    (root / INVENTORY).write_text(text, encoding="utf-8")


def verify_inventory(root):
    inventory = root / INVENTORY
    if not inventory.is_file() or inventory.is_symlink():
        raise ValueError(f"missing or invalid inventory: {inventory}")
    expected = {}
    for line in inventory.read_text(encoding="utf-8").splitlines():
        checksum, separator, name = line.partition("  ")
        if not separator or not re.fullmatch(r"[0-9a-f]{64}", checksum) or name in expected:
            raise ValueError(f"invalid or duplicate inventory entry: {line}")
        expected[name] = checksum
    actual = files(root)
    if actual.keys() != expected.keys():
        raise ValueError(f"inventory mismatch: missing={sorted(expected.keys() - actual.keys())}; "
                         f"unexpected={sorted(actual.keys() - expected.keys())}")
    for name, checksum in expected.items():
        check_digest(actual[name], checksum)
    print(f"Verified {len(expected)} inventory entries", flush=True)


def verify_inputs(root, lock):
    for name, source in lock["sources"].items():
        check_digest(root / "sources" / f"{name}.tar.xz", source["sha256"])
    check_digest(root / "toolchain/cross.meson", lock["toolchain"]["crossFileSha256"])
    for name, record in lock["toolchain"]["support"].items():
        check_digest(root / "toolchain" / name, record["sha256"])


def build_binary(package, output, lock):
    verify_inputs(package, lock)
    toolchain = lock["toolchain"]
    image = toolchain["image"]
    info = json.loads(capture("docker", "image", "inspect", "--format", "{{json .}}", image))
    # Classic and containerd image stores expose the config or manifest digest.
    if (image not in (info.get("RepoDigests") or [])
            or info["Id"] not in {toolchain["imageId"], toolchain["configDigest"]}
            or (info["Os"], info["Architecture"]) != ("linux", "amd64")):
        raise ValueError(f"incorrect local toolchain image: {info['Id']}")
    if output.exists():
        raise ValueError(f"use a fresh output directory: {output}")
    with TemporaryDirectory(prefix="vixen-build-") as temp:
        work = Path(temp)
        run("docker", "run", "--rm", "--pull=never", "--network=none",
            "--user", "0:0", "--env", f"VIXEN_BUILD_UID={os.getuid()}",
            "--env", f"VIXEN_BUILD_GID={os.getgid()}",
            "--tmpfs", "/tmp:exec,mode=1777", "--tmpfs", "/opt/ffbuild:exec,mode=1777",
            "--env", f"SOURCE_DATE_EPOCH={lock['sourceDateEpoch']}",
            "--volume", f"{package}:/package:ro", "--volume", f"{work}:/work",
            image, "bash", "/package/container-build.sh", *lock["configure"])
        output.mkdir(parents=True)
        shutil.copy2(work / "ffmpeg.exe", output / "ffmpeg.exe")
        shutil.copytree(work / "evidence", output / "evidence")


def copy_licenses(archive_path, license_paths, destination, prefix):
    with tarfile.open(archive_path, "r:*") as archive:
        for path in license_paths:
            member = archive.getmember(path)
            if not member.isfile():
                raise ValueError(f"invalid license entry: {path}")
            flattened = path.replace("/", "-")
            with archive.extractfile(member) as stream:
                (destination / f"{prefix}-{flattened}").write_bytes(stream.read())


def stage_package(package, inputs, lock_path, lock):
    verify_inputs(inputs, lock)
    for name in ("build_package.py", "container-build.sh", "provision_inputs.py", "rebuild.sh", "verify-inventory.sh"):
        shutil.copy2(RECIPE / name, package / name)
    shutil.copy2(RECIPE / "README.md", package / "README-rebuild.md")
    shutil.copy2(lock_path, package / "build.lock.json")
    (package / "sources").mkdir()
    (package / "toolchain").mkdir()
    shutil.copy2(inputs / "toolchain/cross.meson", package / "toolchain/cross.meson")
    (package / "licenses").mkdir()
    shutil.copy2(RECIPE.parent / "LICENSE", package / "licenses/fork-LICENSE.txt")
    for name, source in lock["sources"].items():
        archive_path = package / "sources" / f"{name}.tar.xz"
        shutil.copy2(inputs / "sources" / archive_path.name, archive_path)
        copy_licenses(archive_path, source["licenses"], package / "licenses", name)
    for name, record in lock["toolchain"]["support"].items():
        item = package / "toolchain" / name
        shutil.copy2(inputs / "toolchain" / name, item)
        if record.get("licenses"):
            copy_licenses(item, record["licenses"], package / "licenses", name)
    write_inventory(package)
    verify_inventory(package)


def package_release(version, inputs, output):
    lock_path, lock = version_lock(version)
    if output.exists():
        raise ValueError(f"use a fresh output directory: {output}")
    repository = RECIPE.parent
    revision = capture("git", "-C", str(repository), "rev-parse", "HEAD")
    dirty = bool(capture("git", "-C", str(repository), "status", "--porcelain", "--", "vixen"))
    with TemporaryDirectory(prefix="vixen-release-") as temp:
        staging = Path(temp)
        package = staging / "package"
        package.mkdir()
        stage_package(package, inputs, lock_path, lock)
        binaries = staging / "binaries"
        build_binary(package, binaries, lock)
        archive = binaries / ARCHIVE
        run("tar", "--sort=name", f"--mtime=@{lock['sourceDateEpoch']}", "--owner=0",
            "--group=0", "--numeric-owner", "-I", "xz -T1", "-cf", str(archive),
            "-C", str(package), ".")
        manifest = {
            "schemaVersion": 1,
            "version": version,
            "releaseTag": os.environ.get("GITHUB_REF_NAME") if os.environ.get("GITHUB_REF_TYPE") == "tag" else None,
            "upstreamBuildRevision": lock["upstreamBuildRevision"],
            "forkRevision": revision,
            "forkRecipeWorkingTreeDirty": dirty,
            "buildRunUrl": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
                            f"/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                            if os.environ.get("GITHUB_RUN_ID") else None),
            "ffmpegRevision": lock["sources"]["ffmpeg"]["revision"],
            "lockSha256": digest(lock_path),
            "inventorySha256": digest(package / INVENTORY),
            "configuration": {"target": lock["target"], "variant": lock["variant"],
                              "configure": lock["configure"] + ["--logfile=/work/evidence/configure.log",
                                  "--extra-ldexeflags=-Wl,-Map,/work/evidence/ffmpeg.map"],
                              "sourceDateEpoch": lock["sourceDateEpoch"]},
            "toolchain": lock["toolchain"],
            "runner": {"os": os.environ.get("RUNNER_OS"), "arch": os.environ.get("RUNNER_ARCH"),
                       "image": os.environ.get("ImageOS"), "imageVersion": os.environ.get("ImageVersion")},
            "patches": [],
            "inputs": [{"name": name, "path": f"sources/{name}.tar.xz", **source}
                       for name, source in lock["sources"].items()],
            "outputs": [{"path": path.name, "bytes": path.stat().st_size, "sha256": digest(path)}
                        for path in (binaries / "ffmpeg.exe", archive)],
        }
        (binaries / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(binaries, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check-lock")
    check.add_argument("version")
    release = commands.add_parser("release")
    release.add_argument("version")
    release.add_argument("inputs", type=Path)
    release.add_argument("output", type=Path)
    for command in ("verify", "rebuild"):
        operation = commands.add_parser(command)
        operation.add_argument("package", type=Path)
        if command == "rebuild":
            operation.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "check-lock":
        path, lock = version_lock(args.version)
        print(f"{lock['version']}: {path.name} {digest(path)}")
    elif args.command == "release":
        package_release(args.version, args.inputs.resolve(), args.output.resolve())
    else:
        package = args.package.resolve()
        verify_inventory(package)
        if args.command == "rebuild":
            build_binary(package, args.output.resolve(), read_lock(package / "build.lock.json"))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
