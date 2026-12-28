"""Verify the executable, source archive and manifest from one Actions run."""

import json
import os
from pathlib import Path
import re
import sys
import tarfile
from tempfile import TemporaryDirectory

from build_package import ARCHIVE, INVENTORY, MANIFEST, check_digest, digest, verify_inventory, version_lock


BINARY = "ffmpeg.exe"


def verify(directory, version):
    lock_file, lock = version_lock(version)
    tag = os.environ["GITHUB_REF_NAME"]
    if not re.fullmatch(rf"vixen-ffmpeg-{re.escape(version)}(?:-r[1-9][0-9]*)?", tag):
        raise ValueError("release tag does not match the selected version")
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    expected_fields = {
        "version": version,
        "forkRecipeWorkingTreeDirty": False,
        "forkRevision": os.environ["GITHUB_SHA"],
        "releaseTag": os.environ["GITHUB_REF_NAME"],
        "buildRunUrl": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
                        f"/actions/runs/{os.environ['GITHUB_RUN_ID']}"),
        "lockSha256": digest(lock_file),
        "ffmpegRevision": lock["sources"]["ffmpeg"]["revision"],
    }
    for name, value in expected_fields.items():
        if manifest.get(name) != value:
            raise ValueError(f"manifest {name} differs from the selected lock or Actions run")
    outputs = manifest["outputs"]
    if len(outputs) != 2 or {item["path"] for item in outputs} != {BINARY, ARCHIVE}:
        raise ValueError("manifest must identify exactly the executable and source archive")
    if {path.name for path in directory.iterdir()} != {BINARY, ARCHIVE, MANIFEST}:
        raise ValueError("release staging must contain exactly the three release assets")
    for item in outputs:
        path = directory / item["path"]
        check_digest(path, item["sha256"])
        if path.stat().st_size != item["bytes"]:
            raise ValueError(f"incorrect byte size for {path}")
    check_digest(directory / BINARY, lock["validatedExecutableSha256"])
    with TemporaryDirectory(prefix="vixen-verify-release-") as temp:
        root = Path(temp)
        with tarfile.open(directory / ARCHIVE, "r:xz") as archive:
            names = set()
            for member in archive:
                name = Path(member.name)
                if (name.is_absolute() or ".." in name.parts or name in names
                        or not (member.isdir() or member.isfile())):
                    raise ValueError(f"unexpected archive member: {member.name}")
                names.add(name)
            archive.extractall(root, filter="data")
        check_digest(root / INVENTORY, manifest["inventorySha256"])
        check_digest(root / "build.lock.json", manifest["lockSha256"])
        verify_inventory(root)
    print("Verified the three matched release assets")


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]), sys.argv[2])
    except (KeyError, OSError, ValueError, tarfile.TarError) as error:
        sys.exit(str(error))
