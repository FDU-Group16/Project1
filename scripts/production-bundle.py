#!/usr/bin/env python3
"""Build and restore a production Docker save archive by content ID, without a registry."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

KINDS = ("api", "web", "postgres", "mailpit")
ID = re.compile(r"sha256:[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
FORMATS = {"id": "{{.Id}}", "revision": '{{index .Config.Labels "org.opencontainers.image.revision"}}'}


def inspect(ref, field="id"):
    value = subprocess.check_output(["docker", "image", "inspect", "--format", FORMATS[field], ref], text=True).strip()
    if field == "id" and not ID.fullmatch(value):
        raise ValueError("Docker returned an invalid local image ID")
    return value


def tag(service, sha):
    return "campus-resource-{}:{}".format(service, sha)


def checksum(path):
    hasher = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def record(directory, sha):
    path = directory / "release.json"
    if path.is_symlink() or (directory / "images.tar.gz").is_symlink():
        raise ValueError("Expected regular release artifacts")
    data = json.loads(path.read_text())
    if set(data) != {"schema", "sha", "images", "archiveSha256"} or data["schema"] != 1 or data["sha"] != sha:
        raise ValueError("Release identity does not match the checked commit")
    images = data["images"]
    if set(images) != set(KINDS) or len(set(images.values())) != len(KINDS) or not all(ID.fullmatch(v) for v in images.values()):
        raise ValueError("Missing or invalid production image IDs")
    if not re.fullmatch(r"[0-9a-f]{64}", data["archiveSha256"]) or checksum(directory / "images.tar.gz") != data["archiveSha256"]:
        raise ValueError("Production archive checksum mismatch")
    return images


def verify_archive(path, images):
    # Docker load also installs any tags embedded in an archive. Only accept the
    # four untagged configs that this build exported by ID.
    expected = set(images.values())
    configs = {}
    manifest = None
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            name = member.name
            if name.startswith("/") or ".." in Path(name).parts or not (member.isdir() or member.isfile()):
                raise ValueError("Unexpected Docker archive member")
            if not member.isfile():
                continue
            if name == "manifest.json":
                if manifest is not None or member.size > 1024 * 1024:
                    raise ValueError("Invalid Docker save manifest")
                manifest = json.load(archive.extractfile(member))
            elif name == "index.json":
                if member.size > 1024 * 1024:
                    raise ValueError("Invalid OCI index")
                index = json.load(archive.extractfile(member))
                for entry in index.get("manifests", []):
                    annotations = entry.get("annotations", {})
                    for key in ("io.containerd.image.name", "org.opencontainers.image.ref.name"):
                        if annotations.get(key) and annotations[key] not in expected:
                            raise ValueError("Named OCI images are not permitted")
            elif "sha256:" + Path(name).name.split(".")[0] in expected:
                if name in configs or member.size > 4 * 1024 * 1024:
                    raise ValueError("Invalid Docker image config")
                raw = archive.extractfile(member).read()
                config = json.loads(raw)
                if config.get("os") != "linux" or config.get("architecture") != "amd64":
                    raise ValueError("Production requires linux/amd64 images")
                configs[name] = "sha256:" + hashlib.sha256(raw).hexdigest()
    if not isinstance(manifest, list) or len(manifest) != len(expected):
        raise ValueError("Docker archive does not contain the expected four images")
    if any(item.get("RepoTags") for item in manifest) or {configs.get(item.get("Config")) for item in manifest} != expected:
        raise ValueError("Docker archive image IDs or tags differ from the release record")


def create(directory, sha):
    if directory.exists():
        images = record(directory, sha)
        verify_archive(directory / "images.tar.gz", images)
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as work:
        output = Path(work) / "bundle"
        output.mkdir()
        images = {kind: inspect(tag("d" if kind == "api" else kind, sha)) for kind in KINDS}
        if len(set(images.values())) != len(KINDS) or any(inspect(images[kind], "revision") != sha for kind in ("api", "web")):
            raise ValueError("Production Web/API images must come from the checked commit")
        path = output / "images.tar.gz"
        with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, mtime=0) as zipped:
            with subprocess.Popen(["docker", "image", "save", *(images[k] for k in KINDS)], stdout=subprocess.PIPE) as saving:
                shutil.copyfileobj(saving.stdout, zipped, 1024 * 1024)
                if saving.wait():
                    raise ValueError("Docker image export failed")
        verify_archive(path, images)
        (output / "release.json").write_text(json.dumps({"schema":1, "sha":sha, "images":images, "archiveSha256":checksum(path)}, sort_keys=True) + "\n")
        output.rename(directory)


def restore_aliases(images, sha):
    # Resolve everything before publishing any tag. The applications keep their
    # running image IDs while tags are being reconstructed.
    for kind, ref in images.items():
        if inspect(ref) != ref:
            raise ValueError("Could not resolve the recorded " + kind + " image")
    for kind, ref in images.items():
        aliases = ("m1", "m2", "m3", "d") if kind == "api" else (kind,)
        for alias in aliases:
            subprocess.run(["docker", "tag", ref, tag(alias, sha)], check=True)


def install(directory, sha):
    images = record(directory, sha)
    archive = directory / "images.tar.gz"
    verify_archive(archive, images)
    subprocess.run(["docker", "image", "load", "-i", str(archive)], check=True)
    if any(inspect(images[kind], "revision") != sha for kind in ("api", "web")):
        raise ValueError("Loaded Web/API images are for a different revision")
    restore_aliases(images, sha)


def legacy(directory, sha, repository):
    if not repository or not re.fullmatch(r"[\w.-]+/[\w.-]+", repository, re.ASCII):
        raise ValueError("Expected original GitHub repository name")
    lines = (directory / "images.env").read_text().splitlines()
    if len(lines) != 3:
        raise ValueError("Expected the three recorded legacy package references")
    refs = {}
    for kind, line in zip(KINDS[:3], lines):
        prefix = kind.upper() + "_IMAGE=ghcr.io/" + repository.lower() + "-" + kind + "@"
        if not line.startswith(prefix) or not ID.fullmatch(line[len(prefix):]):
            raise ValueError("Invalid historical immutable package reference")
        refs[kind] = line.split("=", 1)[1]
    images = {kind: inspect(ref) for kind, ref in refs.items()}
    restore_aliases(images, sha)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("create", "install", "verify", "legacy"))
    parser.add_argument("sha")
    parser.add_argument("directory", type=Path)
    parser.add_argument("repository", nargs="?")
    args = parser.parse_args()
    if not REVISION.fullmatch(args.sha):
        parser.error("Expected a full commit SHA")
    try:
        if args.operation == "legacy":
            legacy(args.directory, args.sha, args.repository)
        elif args.operation == "verify":
            verify_archive(args.directory / "images.tar.gz", record(args.directory, args.sha))
        else:
            {"create": create, "install": install}[args.operation](args.directory, args.sha)
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
