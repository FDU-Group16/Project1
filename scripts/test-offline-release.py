#!/usr/bin/env python3
"""Exercise the production bundle CLI with tiny, offline linux/amd64 Docker images."""

import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

HELPER = Path(__file__).resolve().with_name("production-bundle.py")
KINDS = {"api": "d", "web": "web", "postgres": "postgres", "mailpit": "mailpit"}
ALIASES = {"m1": "api", "m2": "api", "m3": "api", "d": "api", "web": "web",
           "postgres": "postgres", "mailpit": "mailpit"}


def image_tag(service, sha):
    return f"campus-resource-{service}:{sha}"


def fixture_tar(text):
    encoded = text.encode()
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        entry = tarfile.TarInfo("offline-release-fixture")
        entry.size = len(encoded)
        tar.addfile(entry, io.BytesIO(encoded))
    return archive.getvalue()


class SyntheticArchiveTests(unittest.TestCase):
    """Verify archives from both Docker stores without invoking a daemon."""

    def verify_fixture(self, layout, *, platform="linux/amd64", corrupt=None,
                       repo_tag=None, oci_name=None, attestation=None):
        sha = "1" * 40
        media = "application/vnd.oci.image."
        files = {}
        ids = {}
        manifests = []
        docker_manifest = []

        def blob(document, media_type):
            raw = json.dumps(document).encode()
            digest = hashlib.sha256(raw).hexdigest()
            path = f"blobs/sha256/{digest}"
            files[path] = raw
            return {"mediaType": media + media_type, "digest": "sha256:" + digest,
                    "size": len(raw)}, path

        for kind in KINDS:
            system, architecture = (platform if kind == "api" else "linux/amd64").split("/")
            config, config_path = blob({
                "architecture": architecture, "os": system,
                "config": {"Env": [f"KIND={kind}"]}, "rootfs": {"type": "layers", "diff_ids": []},
            }, "config.v1+json")
            if layout == "classic":
                filename = config["digest"].split(":")[1] + ".json"
                files[filename] = files.pop(config_path)
                config_path = filename
                target = config
            else:
                target, manifest_path = blob({
                    "schemaVersion": 2, "mediaType": media + "manifest.v1+json",
                    "config": config, "layers": [],
                }, "manifest.v1+json")
                if kind == "api" and corrupt == "manifest":
                    files[manifest_path] = files[manifest_path].replace(b": ", b":\t", 1)
                if layout == "index":
                    target["platform"] = {"os": "linux", "architecture": "amd64"}
                    target, index_path = blob({
                        "schemaVersion": 2, "mediaType": media + "index.v1+json", "manifests": [target],
                    }, "index.v1+json")
                    if kind == "api" and corrupt == "index":
                        files[index_path] = files[index_path].replace(b": ", b":\t", 1)
                if kind == "api" and oci_name:
                    target["annotations"] = {"io.containerd.image.name": oci_name}
                manifests.append(target)
            if kind == "api" and corrupt == "config":
                files[config_path] = files[config_path].replace(b": ", b":\t", 1)
            ids[kind] = target["digest"]
            tags = [repo_tag.format(id=ids[kind])] if kind == "api" and repo_tag else None
            docker_manifest.append({"Config": config_path, "RepoTags": tags, "Layers": []})

        if attestation:
            # Docker 29 exports Mailpit's build proof alongside the image roots.
            subject = manifests[-1].copy()
            if attestation == "unrelated":
                subject, _ = blob({"schemaVersion": 2}, "manifest.v1+json")
            if attestation == "config-subject":
                subject = config
            empty, empty_path = blob({}, "empty.v1+json")
            empty["mediaType"] = "application/vnd.oci.empty.v1+json"
            empty["data"] = "e30="
            if attestation == "inline":
                del files[empty_path]
            if attestation == "invalid-config":
                empty["data"] = "W10="
            layer, layer_path = blob({"predicate": {}}, "layer.v1.tar")
            layer["mediaType"] = "application/vnd.in-toto+json"
            if attestation == "missing-layer":
                del files[layer_path]
            if attestation == "wrong-size":
                layer["size"] += 1
            if attestation == "image-layer":
                layer["mediaType"] = media + "layer.v1.tar"
            proof, _ = blob({
                "schemaVersion": 2, "mediaType": media + "manifest.v1+json",
                "artifactType": "application/vnd.docker.attestation.manifest.v1+json",
                "config": empty, "layers": [layer], "subject": subject,
            }, "manifest.v1+json")
            if attestation == "named":
                proof["annotations"] = {"org.opencontainers.image.ref.name": "unexpected:tag"}
            manifests.insert(0, proof)

        files["manifest.json"] = json.dumps(docker_manifest).encode()
        if layout != "classic":
            files["oci-layout"] = b'{"imageLayoutVersion":"1.0.0"}'
            files["index.json"] = json.dumps({
                "schemaVersion": 2, "mediaType": media + "index.v1+json", "manifests": manifests,
            }).encode()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "images.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                for name, value in files.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(value)
                    tar.addfile(member, io.BytesIO(value))
            (root / "release.json").write_text(json.dumps({
                "schema": 1, "sha": sha, "images": ids,
                "archiveSha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            }))
            return subprocess.run([sys.executable, str(HELPER), "verify", sha, temp], text=True,
                                  env=dict(os.environ, PATH=""), capture_output=True)

    def test_verifies_classic_config_and_containerd_manifest_or_index_ids(self):
        for layout in ("classic", "manifest", "index"):
            with self.subTest(layout=layout):
                result = self.verify_fixture(layout)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_E_06_mailpit_attestation_is_not_a_fifth_image(self):
        for case in ("attached", "inline"):
            with self.subTest(case=case):
                result = self.verify_fixture("manifest", attestation=case)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_E_06_rejects_unrelated_or_invalid_attestations(self):
        for case in ("unrelated", "config-subject", "invalid-config", "missing-layer",
                     "wrong-size", "image-layer", "named"):
            with self.subTest(case=case):
                result = self.verify_fixture("manifest", attestation=case)
                self.assertNotEqual(result.returncode, 0)

    def test_rejects_wrong_platform_corrupt_content_and_embedded_names(self):
        cases = [
            ("classic", {"platform": "linux/arm64"}), ("index", {"platform": "linux/arm64"}),
            ("manifest", {"platform": "windows/amd64"}),
            ("classic", {"corrupt": "config"}), ("index", {"corrupt": "config"}),
            ("index", {"corrupt": "manifest"}), ("index", {"corrupt": "index"}),
            ("manifest", {"repo_tag": "fixture:latest"}),
            ("index", {"repo_tag": "{id}"}),
            ("index", {"oci_name": "docker.io/library/fixture:latest"}),
        ]
        for layout, changes in cases:
            with self.subTest(layout=layout, changes=changes):
                result = self.verify_fixture(layout, **changes)
                self.assertNotEqual(result.returncode, 0, "invalid production bundle passed verification")


DOCKER_WRAPPER = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with Path(os.environ["DOCKER_CALL_LOG"]).open("a") as log:
    print(json.dumps(args), file=log)
if args[:1] == ["image"]:
    args = args[1:]
if not args or args[0] not in ("inspect", "save", "load", "tag"):
    sys.exit("Offline production attempted an unexpected Docker command: " + str(args))
if "LEGACY_DOCKER_CACHE" in os.environ:
    cache = json.loads(os.environ["LEGACY_DOCKER_CACHE"])
    if args[0] == "inspect":
        value = cache.get(args[-1], args[-1] if args[-1] in cache.values() else None)
        if value is None:
            sys.exit(1)
        print(value)
    elif args[0] != "tag" or args[1] not in cache.values():
        sys.exit("Unexpected legacy operation: " + str(args))
else:
    os.environ["HOME"] = os.environ["FIXTURE_DOCKER_HOME"]
    os.execv(os.environ["FIXTURE_DOCKER"], [os.environ["FIXTURE_DOCKER"], *sys.argv[1:]])
"""


class ProductionBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docker = shutil.which("docker")
        if not cls.docker:
            raise RuntimeError("This offline test requires a local Docker daemon.")
        cls.sha = secrets.token_hex(20)
        storage = tempfile.TemporaryDirectory(prefix="project1-offline-release-")
        cls.addClassCleanup(storage.cleanup)
        cls.root = Path(storage.name)
        wrapper = cls.root / "docker"
        wrapper.write_text(DOCKER_WRAPPER)
        wrapper.chmod(0o755)
        cls.log = cls.root / "docker-calls.jsonl"
        cls.env = dict(os.environ, PATH=f"{cls.root}:{os.environ['PATH']}",
                       DOCKER_CALL_LOG=str(cls.log), FIXTURE_DOCKER=cls.docker,
                       FIXTURE_DOCKER_HOME=os.environ["HOME"])
        cls.original = cls.root / "original"
        cls.ids = {}
        cls.addClassCleanup(cls.remove_fixtures)
        for kind, service in KINDS.items():
            tag = image_tag(service, cls.sha)
            cmd = [cls.docker, "image", "import", "--platform", "linux/amd64",
                   "--change", f"LABEL org.opencontainers.image.revision={cls.sha}", "-", tag]
            proc = subprocess.run(cmd, input=fixture_tar(f"{kind} {cls.sha}"),
                                  capture_output=True, check=True)
            cls.ids[kind] = proc.stdout.decode().strip()
        creation = cls.cli("create", cls.sha, cls.original)
        if creation.returncode:
            raise RuntimeError(creation.stderr or creation.stdout)

    @classmethod
    def remove_fixtures(cls):
        # Every ID contains unique per-test filesystem data. Removing by ID cleans generated aliases.
        if cls.ids:
            subprocess.run([cls.docker, "image", "rm", "--force", *cls.ids.values()],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @classmethod
    def cli(cls, *args, **env):
        return subprocess.run([sys.executable, str(HELPER), *map(str, args)], text=True,
                              capture_output=True, env=dict(cls.env, **env))

    def setUp(self):
        storage = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(storage.cleanup)
        self.release = Path(storage.name)
        shutil.copytree(self.original, self.release, dirs_exist_ok=True)
        self.log.write_text("")

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def assert_no_install(self):
        for args in self.calls():
            self.assertFalse(any(word in ("load", "tag", "pull", "login", "build") for word in args), args)

    def manifest(self):
        return json.loads((self.release / "release.json").read_text())

    def write_manifest(self, manifest):
        (self.release / "release.json").write_text(json.dumps(manifest))

    def test_round_trip_on_empty_target_restores_all_seven_release_aliases(self):
        manifest = self.manifest()
        self.assertEqual(manifest["sha"], self.sha)
        self.assertEqual(manifest["images"], self.ids)
        self.assertEqual(manifest["archiveSha256"],
                         hashlib.sha256((self.release / "images.tar.gz").read_bytes()).hexdigest())
        self.remove_fixtures()
        for ref in self.ids.values():
            probe = subprocess.run([self.docker, "image", "inspect", ref], capture_output=True)
            self.assertNotEqual(probe.returncode, 0)
        result = self.cli("install", self.sha, self.release)
        self.assertEqual(result.returncode, 0, result.stderr)
        for alias, kind in ALIASES.items():
            actual = subprocess.check_output([self.docker, "image", "inspect", "--format",
                                              "{{.Id}}", image_tag(alias, self.sha)], text=True).strip()
            self.assertEqual(actual, self.ids[kind], alias)

    def test_existing_bundle_is_reused_and_a_damaged_bundle_is_never_rebuilt(self):
        manifest = self.release / "release.json"
        original = manifest.read_bytes()
        retry = self.cli("create", self.sha, self.release)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(manifest.read_bytes(), original)
        self.assertEqual(self.calls(), [])
        archive = self.release / "images.tar.gz"
        archive.write_bytes(b"incomplete transfer")
        self.assertNotEqual(self.cli("create", self.sha, self.release).returncode, 0)
        self.assertEqual(manifest.read_bytes(), original)
        self.assertEqual(archive.read_bytes(), b"incomplete transfer")
        self.assertEqual(self.calls(), [])

    def test_a_valid_docker_export_with_embedded_tags_is_rejected_before_load(self):
        # Saving the same four images by name creates a valid, tagged Docker archive.
        names = [image_tag(service, self.sha) for service in KINDS.values()]
        tagged = subprocess.check_output([self.docker, "image", "save", *names])
        archive = gzip.compress(tagged)
        (self.release / "images.tar.gz").write_bytes(archive)
        self.write_manifest(dict(self.manifest(), archiveSha256=hashlib.sha256(archive).hexdigest()))
        self.assertNotEqual(self.cli("install", self.sha, self.release).returncode, 0)
        self.assert_no_install()

    def test_corrupt_or_missing_archive_stops_before_load_or_retag(self):
        archive = self.release / "images.tar.gz"
        with archive.open("ab") as stream:
            stream.write(b"unexpected data")
        for condition in ("damaged", "missing"):
            with self.subTest(condition=condition):
                if condition == "missing":
                    archive.unlink()
                self.assertNotEqual(self.cli("install", self.sha, self.release).returncode, 0)
                self.assert_no_install()

    def test_wrong_commit_and_missing_or_wrong_image_id_stop_before_load(self):
        base = self.manifest()
        variants = [
            ("other revision", dict(base, sha="0" * 40)),
            ("missing mailpit", dict(base, images={k: v for k, v in self.ids.items() if k != "mailpit"})),
            ("unknown image", dict(base, images=dict(self.ids, api="sha256:" + "0" * 64))),
        ]
        for reason, manifest in variants:
            with self.subTest(reason=reason):
                self.write_manifest(manifest)
                self.assertNotEqual(self.cli("install", self.sha, self.release).returncode, 0)
                self.assert_no_install()

    def test_production_install_preserves_the_original_release_record(self):
        home = self.release / "host"
        root = home / "campus-resource-production"
        root.mkdir(parents=True)
        (root / "deployments.log").write_text(f"earlier {self.sha}\n")
        immutable = root / "releases" / self.sha
        incoming = self.release / "incoming"
        shutil.copytree(self.original, incoming)
        (incoming / "scripts").mkdir()
        shutil.copy(HELPER, incoming / "scripts")
        (incoming / "compose.staging.yaml").write_text("services: {}\n")
        install = HELPER.with_name("install-production-release.sh")
        args = ["bash", str(install), self.sha, str(incoming)]

        def try_install():
            return subprocess.run(args, env=dict(self.env, HOME=str(home)), capture_output=True)

        self.assertNotEqual(try_install().returncode, 0)
        self.assertFalse(immutable.exists())
        self.assert_no_install()
        shutil.copytree(incoming, immutable)
        (root / "current").symlink_to(immutable)
        original_record = (immutable / "release.json").read_bytes()
        # A second, independently valid gzip stream for the same images is still a different publication.
        archive = incoming / "images.tar.gz"
        repacked = gzip.compress(gzip.decompress(archive.read_bytes()), mtime=17)
        archive.write_bytes(repacked)
        manifest = json.loads(original_record)
        manifest["archiveSha256"] = hashlib.sha256(repacked).hexdigest()
        (incoming / "release.json").write_text(json.dumps(manifest))
        self.assertEqual(self.cli("verify", self.sha, incoming).returncode, 0)
        self.assertNotEqual(try_install().returncode, 0)
        self.assertEqual((immutable / "release.json").read_bytes(), original_record)
        self.assertEqual((root / "current").resolve(), immutable.resolve())
        self.assertEqual((root / "deployments.log").read_text(), f"earlier {self.sha}\n")
        self.assert_no_install()

    def test_production_install_publishes_once_and_rejects_compose_or_legacy_replacements(self):
        real_home = self.release / "host"
        real_home.mkdir()
        home = self.release / "linked-home"
        home.symlink_to(real_home, target_is_directory=True)
        root = home / "campus-resource-production"
        root.mkdir(parents=True)
        target = root / "releases" / self.sha
        incoming = self.release / "incoming"
        install = HELPER.with_name("install-production-release.sh")
        env = dict(self.env, HOME=str(home))

        def prepare():
            shutil.copytree(self.original, incoming)
            (incoming / "compose.staging.yaml").write_text("services: {}\n")
            scripts = incoming / "scripts"
            scripts.mkdir()
            shutil.copy(HELPER, scripts)
            (scripts / "activate-staging.sh").write_text(
                'printf "%s %s\\n" "$DEPLOY_ENVIRONMENT" "$*" >> "$HOME/activation"\n')

        def run():
            return subprocess.run(["bash", str(install), self.sha, str(incoming)],
                                  env=env, capture_output=True, text=True)

        prepare()
        original = (incoming / "release.json").read_bytes()
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(incoming.exists())
        self.assertEqual((target / "release.json").read_bytes(), original)
        self.assertEqual((home / "activation").read_text().splitlines(), [f"production {self.sha}"])
        (root / "current").symlink_to(target)
        (root / "deployments.log").write_text(f"earlier {self.sha}\n")
        prepare()
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr)
        accepted = [f"production {self.sha}", f"production {self.sha} --check"]
        self.assertEqual((home / "activation").read_text().splitlines(), accepted)
        self.log.write_text("")
        (incoming / "compose.staging.yaml").write_text("services: {web: {image: other}}\n")
        self.assertNotEqual(run().returncode, 0)
        self.assertEqual((target / "compose.staging.yaml").read_text(), "services: {}\n")
        self.assert_no_install()
        (target / "release.json").unlink()
        original_legacy = b"legacy record kept for previous publication\n"
        (target / "images.env").write_bytes(original_legacy)
        self.assertNotEqual(run().returncode, 0)
        self.assertFalse((target / "release.json").exists())
        self.assertEqual((target / "images.env").read_bytes(), original_legacy)
        self.assertEqual((home / "activation").read_text().splitlines(), accepted)
        self.assert_no_install()

    def test_rollback_requires_success_record_and_uses_current_main_controller(self):
        home = self.release / "host"
        root = home / "campus-resource-production"
        archived = root / "releases" / self.sha
        shutil.copytree(self.original, archived)
        (archived / "compose.staging.yaml").write_text("services: {}\n")
        # Deliberately keep historical controller scripts absent.
        controller = self.release / "approved-main"
        controller.mkdir()
        for name in ("deploy-rollback-images.sh", "production-bundle.py"):
            shutil.copy(HELPER.with_name(name), controller)
        (controller / "activate-staging.sh").write_text(
            'printf "%s %s %s\\n" "$DEPLOY_ENVIRONMENT" "$1" "$2" > "$HOME/activation"\n')
        args = ["bash", str(controller / "deploy-rollback-images.sh"), self.sha, "v1.0.0", "Example/Campus"]
        env = dict(self.env, HOME=str(home))
        self.assertNotEqual(subprocess.run(args, env=env, capture_output=True).returncode, 0)
        self.assertFalse((home / "activation").exists())
        self.assert_no_install()
        (root / "deployments.log").write_text(f"earlier {self.sha}\n")
        result = subprocess.run(args, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((home / "activation").read_text().strip(), f"production {self.sha} --rollback")
        self.assertTrue(any("load" in call for call in self.calls()))

    def test_legacy_release_needs_each_recorded_registry_digest_in_local_cache(self):
        packages = ("api", "web", "postgres")
        refs = {kind: f"ghcr.io/example/campus-{kind}@sha256:" + str(i) * 64
                for i, kind in enumerate(packages, start=1)}
        (self.release / "release.json").unlink()
        (self.release / "images.tar.gz").unlink()
        (self.release / "images.env").write_text("".join(f"{k.upper()}_IMAGE={v}\n" for k, v in refs.items()))
        cache = {ref: self.ids[k] for k, ref in refs.items()}
        for missing in packages:
            with self.subTest(missing=missing):
                partial = {ref: value for ref, value in cache.items() if ref != refs[missing]}
                result = self.cli("legacy", self.sha, self.release, "Example/Campus",
                                  LEGACY_DOCKER_CACHE=json.dumps(partial))
                self.assertNotEqual(result.returncode, 0)
                self.assert_no_install()
        self.log.write_text("")
        result = self.cli("legacy", self.sha, self.release, "Example/Campus",
                          LEGACY_DOCKER_CACHE=json.dumps(cache))
        self.assertEqual(result.returncode, 0, result.stderr)
        tags = {args[-1]: args[-2] for args in self.calls() if "tag" in args}
        for alias, kind in ALIASES.items():
            if kind != "mailpit":
                self.assertEqual(tags[image_tag(alias, self.sha)], self.ids[kind])


if __name__ == "__main__":
    unittest.main(verbosity=2)
