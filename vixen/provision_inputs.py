"""Fetch only the source inputs and compiler image named by a version lock."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from build_package import RECIPE, capture, check_digest, run, verify_inputs, version_lock


PACKAGE_INVENTORY = """
cat /etc/os-release
x86_64-w64-mingw32-gcc -v 2>&1
x86_64-w64-mingw32-ld --version
nasm -v
meson --version
ninja --version
make --version
pkg-config --version
dpkg-query -W
"""


def git_snapshot(record, destination, scratch):
    repo = scratch / destination.name
    revision = record["revision"]
    run("git", "init", "--quiet", str(repo))
    run("git", "-C", str(repo), "fetch", "--quiet", "--depth=1", "--no-tags",
        record.get("fetchUrl", record["origin"]), revision)
    if capture("git", "-C", str(repo), "rev-parse", "FETCH_HEAD") != revision:
        raise ValueError(f"Git resolved a different revision for {destination.name}")
    tree = capture("git", "-C", str(repo), "ls-tree", "-r", revision)
    if any(line.startswith("160000 ") for line in tree.splitlines()):
        raise ValueError(f"submodule capture required for {destination.name}")
    tar = scratch / f"{destination.name}.tar"
    run("git", "-C", str(repo), "-c", "core.autocrlf=false", "archive", "--format=tar",
        f"--output={tar}", revision)
    with destination.open("wb") as output:
        run("xz", "-T1", "-c", str(tar), stdout=output)


def in_image(image, destination, *command):
    with destination.open("wb") as output:
        run("docker", "run", "--rm", "--pull=never", "--network=none", image,
            *command, stdout=output)


def copy_support(name, record, toolchain, scratch, image):
    destination = toolchain / name
    if name == "toolchain-packages.txt":
        in_image(image, destination, "bash", "-euc", PACKAGE_INVENTORY)
    elif "repositoryPath" in record:
        repo = RECIPE.parent
        path = (repo / record["repositoryPath"]).resolve()
        if not path.is_relative_to(repo):
            raise ValueError(f"toolchain recipe escaped repository: {path}")
        shutil.copy2(path, destination)
    elif name.endswith(".tar.xz") and record["origin"].endswith(".git"):
        git_snapshot(record, destination, scratch)
    else:
        run("curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
            "--proto", "=https", "--proto-redir", "=https", "--output", str(destination), record["origin"])
    check_digest(destination, record["sha256"])


def provision(version, output):
    _, lock = version_lock(version)
    if output.exists():
        raise ValueError(f"use a fresh input directory: {output}")
    with TemporaryDirectory(prefix="vixen-provision-") as temp:
        scratch = Path(temp)
        package = scratch / "inputs"
        sources = package / "sources"
        sources.mkdir(parents=True)
        for name, record in lock["sources"].items():
            destination = sources / f"{name}.tar.xz"
            git_snapshot(record, destination, scratch)
            check_digest(destination, record["sha256"])
        toolchain = package / "toolchain"
        toolchain.mkdir()
        image = lock["toolchain"]["image"]
        run("docker", "pull", "--platform", "linux/amd64", image)
        in_image(image, toolchain / "cross.meson", "cat", "/cross.meson")
        for name, record in lock["toolchain"]["support"].items():
            copy_support(name, record, toolchain, scratch, image)
        verify_inputs(package, lock)
        shutil.copytree(package, output)
    print(f"Provisioned and verified locked {version} inputs in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        provision(args.version, args.output.resolve())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
