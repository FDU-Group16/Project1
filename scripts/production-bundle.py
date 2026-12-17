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


MANIFEST_TYPES = {"application/vnd.oci.image.manifest.v1+json",
                  "application/vnd.docker.distribution.manifest.v2+json"}
INDEX_TYPES = {"application/vnd.oci.image.index.v1+json",
               "application/vnd.docker.distribution.manifest.list.v2+json"}
CONFIG_TYPES = {"application/vnd.oci.image.config.v1+json",
                "application/vnd.docker.container.image.v1+json"}
ATTESTATION_TYPE = "application/vnd.docker.attestation.manifest.v1+json"
EMPTY_CONFIG = "sha256:" + hashlib.sha256(b"{}").hexdigest()
BLOB_PATH = re.compile(r"blobs/sha256/([0-9a-f]{64})|([0-9a-f]{64})\.json")
MAX_METADATA = 4 * 1024 * 1024


def read_archive(path):
    # Classic Docker calls a config digest the image ID. Containerd uses the
    # manifest or index digest. Collect their content-addressed metadata in one pass.
    metadata, files, sizes, documents = {}, {}, {}, {}
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            name = member.name
            if name.startswith("/") or ".." in Path(name).parts or not (member.isdir() or member.isfile()):
                raise ValueError("Unexpected Docker archive member")
            if not member.isfile():
                continue
            if name in files:
                raise ValueError("Repeated Docker archive member")
            files[name] = None
            stream = archive.extractfile(member)
            if name in ("manifest.json", "index.json"):
                if member.size > MAX_METADATA:
                    raise ValueError("Invalid Docker save manifest")
                documents[name] = json.load(stream)
                continue
            match = BLOB_PATH.fullmatch(name)
            if not match:
                continue
            digest = "sha256:" + (match.group(1) or match.group(2))
            hasher = hashlib.sha256()
            if member.size <= MAX_METADATA:
                raw = stream.read()
                hasher.update(raw)
                if raw.lstrip().startswith(b"{"):
                    try:
                        obj = json.loads(raw)
                    except (ValueError, UnicodeError):
                        pass  # A small layer may contain arbitrary binary data.
                    else:
                        if isinstance(obj, dict):
                            metadata[digest] = obj
            else:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(block)
            if "sha256:" + hasher.hexdigest() != digest:
                raise ValueError("Docker archive content digest mismatch")
            sizes[digest] = member.size
            files[name] = digest
    return documents, files, sizes, metadata


def verify_archive(path, images):
    expected = set(images.values())
    documents, files, sizes, metadata = read_archive(path)
    manifests = documents.get("manifest.json")
    if not isinstance(manifests, list) or len(manifests) != len(expected):
        raise ValueError("Docker archive does not contain the expected four images")
    layers_by_config = {}
    for item in manifests:
        if item.get("RepoTags"):
            raise ValueError("Named Docker images are not permitted")
        digest = files.get(item["Config"])
        config = metadata.get(digest, {})
        if config.get("os") != "linux" or config.get("architecture") != "amd64":
            raise ValueError("Production requires linux/amd64 images")
        if digest in layers_by_config:
            raise ValueError("Duplicate Docker image config")
        layers_by_config[digest] = [files[layer] for layer in item.get("Layers") or []]

    def checked_digest(descriptor):
        digest = descriptor["digest"]
        if not ID.fullmatch(digest) or sizes.get(digest) != descriptor["size"]:
            raise ValueError("Missing or mismatched OCI descriptor")
        annotations = descriptor.get("annotations", {})
        for key in ("io.containerd.image.name", "org.opencontainers.image.ref.name"):
            if annotations.get(key) and annotations[key] not in expected:
                raise ValueError("Named OCI images are not permitted")
        return digest

    image_manifests = set()

    def verify_attestation(descriptor, document):
        if (descriptor["mediaType"] != "application/vnd.oci.image.manifest.v1+json"
                or document["mediaType"] != descriptor["mediaType"] or document["schemaVersion"] != 2):
            raise ValueError("Invalid OCI attestation manifest")
        subject = document["subject"]
        if (checked_digest(subject), subject["mediaType"]) not in image_manifests:
            raise ValueError("Attestation does not reference a release image manifest")
        config = document["config"]
        # OCI permits the canonical two-byte empty config to be embedded inline.
        if (config["mediaType"] != "application/vnd.oci.empty.v1+json"
                or config["digest"] != EMPTY_CONFIG or config["size"] != 2
                or ("data" in config and config["data"] != "e30=")):
            raise ValueError("Invalid OCI attestation config")
        if "data" not in config or EMPTY_CONFIG in sizes:
            checked_digest(config)
        if not document["layers"]:
            raise ValueError("Missing attestation layers")
        for layer in document["layers"]:
            if layer["mediaType"] != "application/vnd.in-toto+json" or "data" in layer:
                raise ValueError("Unexpected attestation layer type")
            checked_digest(layer)

    def inspect_root(descriptor):
        chain = []
        while True:
            root = checked_digest(descriptor)
            if root in chain:
                raise ValueError("Invalid OCI index chain")
            chain.append(root)
            document = metadata[root]
            if document.get("schemaVersion") != 2:
                raise ValueError("Invalid OCI image descriptor")
            media_type = descriptor["mediaType"]
            if media_type in INDEX_TYPES:
                children = document["manifests"]
                if len(children) != 1:
                    raise ValueError("Expected a single-platform production image")
                descriptor = children[0]
                continue
            if media_type not in MANIFEST_TYPES or document["config"]["mediaType"] not in CONFIG_TYPES:
                raise ValueError("Unexpected OCI image manifest type")
            config = checked_digest(document["config"])
            layer_digests = [checked_digest(layer) for layer in document["layers"]]
            if config not in layers_by_config or layer_digests != layers_by_config[config]:
                raise ValueError("OCI manifest differs from Docker save manifest")
            image_manifests.add((root, media_type))
            return [*chain, config]

    chains = []
    if "index.json" in documents:
        index = documents["index.json"]
        if index.get("schemaVersion") != 2 or not isinstance(index["manifests"], list):
            raise ValueError("Invalid OCI index")
        # Docker save can list referrers before their subjects in index.json.
        attestations = []
        for entry in index["manifests"]:
            document = metadata[entry["digest"]]
            if document.get("artifactType") == ATTESTATION_TYPE:
                checked_digest(entry)
                attestations.append((entry, document))
            else:
                chains.append(inspect_root(entry))
        for entry, document in attestations:
            verify_attestation(entry, document)
        if len({chain[-1] for chain in chains}) != len(chains):
            raise ValueError("Repeated OCI image")
    # Some classic engines write all four entries into manifest.json but
    # advertise just one in index.json. A classic ID directly pins its config.
    indexed = {chain[-1] for chain in chains}
    chains.extend([digest] for digest in layers_by_config if digest not in indexed)
    alternatives = {}
    for chain in chains:
        matches = expected.intersection(chain)
        if len(matches) != 1:
            raise ValueError("Docker archive image IDs differ from the release record")
        recorded = matches.pop()
        alternatives[recorded] = chain
    if alternatives.keys() != expected or {chain[-1] for chain in chains} != layers_by_config.keys():
        raise ValueError("Docker archive image IDs differ from the release record")
    return alternatives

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
    alternatives = verify_archive(archive, images)
    subprocess.run(["docker", "image", "load", "-i", str(archive)], check=True)
    loaded = {}
    for kind, recorded in images.items():
        # The source and target engines can expose different IDs for identical
        # archive bytes. Try only the root, manifest and config that we verified.
        for candidate in dict.fromkeys([recorded, *alternatives[recorded]]):
            try:
                actual = inspect(candidate)
            except subprocess.CalledProcessError:
                continue
            if actual in alternatives[recorded]:
                loaded[kind] = actual
                break
        else:
            raise ValueError("Could not resolve the loaded " + kind + " image")
    if any(inspect(loaded[kind], "revision") != sha for kind in ("api", "web")):
        raise ValueError("Loaded Web/API images are for a different revision")
    restore_aliases(loaded, sha)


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
