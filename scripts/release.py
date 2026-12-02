"""Assemble the tested distributions and resume publication by SHA-256."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

BUNDLE = Path("bundle")
DIST = BUNDLE / "dist"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(files):
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(files.items()))


def release_identity(cargo_version, tag):
    from packaging.version import Version

    expected_tag = f"v{cargo_version}"
    if tag and tag != expected_tag:
        raise ValueError(f"Expected tag {expected_tag}, got {tag}")
    version = Version(cargo_version)
    if version.local is not None:
        raise ValueError("PyPI requires a public version without local build metadata")
    return expected_tag, str(version), version.is_prerelease


def check_license(path, version, metadata):
    if metadata.get("license_expression") != "MIT" or "LICENSE" not in (
        metadata.get("license_files") or []
    ):
        raise ValueError(f"Missing MIT license metadata in {path.name}")
    if path.suffix == ".whl":
        with ZipFile(path) as archive:
            data = archive.read(f"fastdxf-{version}.dist-info/licenses/LICENSE")
    else:
        with tarfile.open(path, "r:gz") as archive:
            member = archive.getmember(f"fastdxf-{version}/LICENSE")
            if not member.isfile():
                raise ValueError(f"Expected a regular LICENSE file in {path.name}")
            data = archive.extractfile(member).read()
    if (
        data.decode("utf-8").splitlines()
        != Path("LICENSE").read_text(encoding="utf-8").splitlines()
    ):
        raise ValueError(f"License text differs from the repository in {path.name}")


def collect():
    from twine.package import PackageFile

    cargo = tomllib.loads(Path("Cargo.toml").read_text())
    tag, version, prerelease = release_identity(
        cargo["workspace"]["package"]["version"], os.environ.get("RELEASE_TAG")
    )
    name = "fastdxf-" + re.escape(version)
    platforms = {
        "Linux-X64": r"manylinux_2_28_x86_64",
        "Linux-ARM64": r"manylinux_2_28_aarch64",
        "Windows-X64": r"win_amd64",
        "Windows-ARM64": r"win_arm64",
        "macOS-ARM64": r"macosx_\d+_\d+_arm64",
    }
    expected = {
        f"fastdxf-{abi}-{platform}": rf"{name}-{abi}-{abi}-{pattern}\.whl"
        for abi in ("cp312", "cp313")
        for platform, pattern in platforms.items()
    }
    expected["fastdxf-sdist"] = name + r"\.tar\.gz"
    artifacts = Path("artifacts")
    received = {entry.name for entry in artifacts.iterdir()}
    if received != expected.keys():
        raise ValueError(
            f"Release artifact set differs: {sorted(received ^ expected.keys())}"
        )
    files = []
    for folder, pattern in expected.items():
        entries = list((artifacts / folder).iterdir())
        if (
            len(entries) != 1
            or not entries[0].is_file()
            or not re.fullmatch(pattern, entries[0].name)
        ):
            raise ValueError(f"Unexpected distributions in {folder}: {entries}")
        path = entries[0]
        metadata = PackageFile.from_filename(str(path), comment=None).metadata
        if (metadata["name"], metadata["version"]) != ("fastdxf", version):
            raise ValueError(f"Incorrect package identity inside {path.name}")
        check_license(path, version, metadata)
        files.append(path)
    DIST.mkdir(parents=True)
    for source in files:
        shutil.copyfile(source, DIST / source.name)
    (BUNDLE / "SHA256SUMS").write_text(
        checksums({p.name: sha256(p) for p in DIST.iterdir()})
    )
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    outputs = f"tag={tag}\nversion={version}\nprerelease={str(prerelease).lower()}\ncommit={commit}\n"
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as stream:
        stream.write(outputs)
    print(outputs, (BUNDLE / "SHA256SUMS").read_text(), sep="")


def verified_files(tag):
    ref = f"refs/tags/{tag}"
    refs = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", "origin", ref, ref + "^{}"], text=True
    )
    targets = {name: sha for sha, name in (line.split() for line in refs.splitlines())}
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if targets.get(ref + "^{}", targets[ref]) != commit:
        raise ValueError(f"Remote tag {tag} no longer points to {commit}")
    files = {p.name: sha256(p) for p in DIST.iterdir()}
    if checksums(files) != (BUNDLE / "SHA256SUMS").read_text():
        raise ValueError("Downloaded release bundle differs from SHA256SUMS")
    return files


def missing_files(expected, remote):
    for name, digest in remote.items():
        if expected.get(name) != digest:
            raise ValueError(f"Published file differs from this bundle: {name}")
    return sorted(expected.keys() - remote.keys())


def pypi_files(version):
    url = f"https://pypi.org/pypi/fastdxf/{version}/json?check={time.time_ns()}"
    try:
        with urlopen(url, timeout=30) as response:
            release = json.load(response)
    except HTTPError as exc:
        if exc.code == 404:
            return {}
        raise
    return {item["filename"]: item["digests"]["sha256"] for item in release["urls"]}


def publish_github(tag, files, prerelease):
    def view():
        result = subprocess.run(
            ["gh", "release", "view", tag, "--json", "isDraft,isPrerelease,assets"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode and result.stderr.strip() == "release not found":
            return None
        result.check_returncode()
        return json.loads(result.stdout)

    state = view()
    if state is None:
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                "--verify-tag",
                "--draft",
                "--generate-notes",
                "--title",
                tag,
                f"--prerelease={str(prerelease).lower()}",
            ],
            check=True,
        )
        state = view()
    if state is None or state["isPrerelease"] != prerelease:
        raise ValueError(f"Unexpected GitHub release state for {tag}")
    paths = [DIST / name for name in files] + [BUNDLE / "SHA256SUMS"]
    expected = {p.name: "sha256:" + sha256(p) for p in paths}

    def missing_assets(release):
        return missing_files(
            expected,
            {
                a["name"]: a["digest"]
                for a in release["assets"]
                if a["name"] in expected
            },
        )

    missing = missing_assets(state)
    if missing:
        subprocess.run(
            ["gh", "release", "upload", tag, *(p for p in paths if p.name in missing)],
            check=True,
        )
        if missing_assets(view()):
            raise ValueError(f"Missing assets after upload to {tag}")
    if state["isDraft"]:
        subprocess.run(["gh", "release", "edit", tag, "--draft=false"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["collect", "stage-pypi", "verify-pypi", "github"]
    )
    command = parser.parse_args().command
    if command == "collect":
        collect()
        return
    tag = os.environ["RELEASE_TAG"]
    files = verified_files(tag)
    if command == "github":
        publish_github(tag, files, os.environ["PRERELEASE"] == "true")
        return
    version = os.environ["RELEASE_VERSION"]
    if command == "stage-pypi":
        destination = Path("upload")
        destination.mkdir()
        for name in missing_files(files, pypi_files(version)):
            shutil.copyfile(DIST / name, destination / name)
    else:
        for attempt in range(12):
            missing = missing_files(files, pypi_files(version))
            if not missing:
                return
            if attempt < 11:
                time.sleep(5)
        raise ValueError(f"Missing files on PyPI after publication: {missing}")


if __name__ == "__main__":
    main()
