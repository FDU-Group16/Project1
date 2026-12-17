#!/usr/bin/env python3
"""Exercise the real staging scripts at their Docker, SSH, and Git boundaries."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40
API = "ghcr.io/example/campus-api@sha256:" + "1" * 64
WEB = "ghcr.io/example/campus-web@sha256:" + "2" * 64
POSTGRES = "ghcr.io/example/campus-postgres@sha256:" + "3" * 64
TOKEN = "fixture-token-must-stay-on-stdin"
MIRROR = "cache.example.test"


FAKE_SYSTEM = r'''import fcntl
import hashlib
import subprocess
import json
import os
from pathlib import Path
import sys

state_file = Path(os.environ["FAKE_STATE"])
with state_file.open() as handle:
    fcntl.flock(handle, fcntl.LOCK_SH)
    state = json.load(handle)
program = Path(sys.argv[0]).name
args = sys.argv[1:]
entry = {"program": program, "args": args}
if program == "docker":
    entry["config"] = os.environ.get("DOCKER_CONFIG", "")
    if entry["config"]:
        auth_file = Path(entry["config"]) / "config.json"
        auths = json.loads(auth_file.read_text()).get("auths", {}) if auth_file.is_file() else {}
        entry["signed_in"] = sorted(key for key, value in auths.items() if value.get("auth"))
        entry["ambient_auth"] = bool(os.environ.get("DOCKER_AUTH_CONFIG"))

def image_id(ref):
    return "sha256:" + hashlib.sha256(ref.encode()).hexdigest()

def finish(code=0, output=""):
    with state_file.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        current = json.load(handle)
        current["calls"].append(entry)
        if program == "docker":
            current["local"] = state["local"]
            current["registry"] = state["registry"]
        handle.seek(0)
        json.dump(current, handle)
        handle.truncate()
    if output:
        print(output)
    sys.exit(code)

if program == "docker":
    if args[:3] == ["buildx", "imagetools", "inspect"]:
        digest = state["registry"].get(args[3])
        finish(0 if digest else 1, digest or "")
    if args[:1] == ["build"]:
        dockerfile = args[args.index("--file") + 1]
        if state.get("failed_build") == dockerfile:
            finish(1)
        ref = image_id(dockerfile)
        Path(args[args.index("--iidfile") + 1]).write_text(ref)
        state["local"].append(ref)
        finish()
    if args[:1] == ["login"]:
        received = sys.stdin.read().rstrip("\n")
        entry["token_via_stdin"] = received == os.environ["FAKE_TOKEN"]
        config = Path(entry["config"])
        if not entry["config"] or not config.is_dir():
            finish(97, "login requires a private Docker config directory")
        (config / "config.json").write_text('{"auths":{"ghcr.io":{"auth":"fixture-auth"}}}')
        finish(1 if state.get("login_failure") else 0, "Login Succeeded")
    if args[:2] == ["image", "inspect"]:
        ref = args[-1]
        known_ids = {image_id(local_ref) for local_ref in state["local"]}
        if ref not in state["local"] and ref not in known_ids:
            finish(1)
        if "--format" in args and ref in known_ids:
            finish(output=ref)
        if "--format" in args:
            finish(output=state.get("invalid_id", {}).get(ref, image_id(ref)))
        finish()
    if args[:1] == ["pull"]:
        ref = args[-1]
        if ref == state.get("fail_pull") or ref in state.get("failed_pulls", []):
            finish(1, "fixture registry unavailable: " + ref)
        if ref not in state["local"]:
            state["local"].append(ref)
        finish()
    if args[:1] == ["tag"]:
        if args[1] not in state["local"] and not any(image_id(ref) == args[1] for ref in state["local"]):
            finish(98, "attempted to tag an unavailable image")
        state["local"].append(args[2])
        finish()
    if args[:1] == ["push"]:
        state["registry"][args[1]] = state["published_digest"]
        finish()
    if args[:1] == ["compose"]:
        entry["app_env"] = os.environ.get("D_APP_ENV")
        entry["test_accounts"] = os.environ.get("D_TEST_ACCOUNTS_ENABLED")
        if args[-4:] == ["pull", "--policy", "missing", "mailpit"]:
            finish(1 if state.get("mailpit_unavailable") else 0)
        if args[-2:] == ["config", "--services"]:
            finish(output="postgres\nd-api\nm1-api\nm2-api\nm3-api\nd-worker\nm2-worker\nmailpit\nweb")
        if "ps" in args and "--format" in args:
            finish(output="unhealthy" if state.get("failed_worker") == args[-1] else "healthy")
        if args[-1].endswith("/provision-service-databases.py"):
            sys.stdin.read()
            finish()
        if "config" in args and "--environment" in args:
            finish(output=Path(args[args.index("--env-file") + 1]).read_text())
        if "run" in args and "-m" in args:
            module = args[args.index("-m") + 1]
            finish(1 if state.get("failed_module") == module else 0)
        if "exec" in args and "d-api" in args:
            passed = subprocess.run(args[args.index("d-api") + 1:],
                                    env=state["running_environment"]).returncode
            finish(passed)
        if "port" in args:
            finish(output="127.0.0.1:" + args[-1])
        finish()
    if args[:1] == ["info"]:
        finish()
    finish(99, "unexpected Docker operation: " + repr(args))

if program == "curl":
    if any(arg.endswith("/version") for arg in args):
        url = next(arg for arg in args if arg.endswith("/version"))
        port = url.split(":")[-1].split("/")[0]
        sha = state.get("version_by_port", {}).get(port, state["head"])
        finish(output=json.dumps({"gitSha": sha, "version": state.get("api_version", "dev")}))
    finish()

if program == "git":
    if args == ["rev-parse", "HEAD"]:
        finish(output=state["head"])
    if args[:2] == ["cat-file", "-e"]:
        finish(0 if state.get("current_known") else 1)
    if args[:2] == ["merge-base", "--is-ancestor"]:
        finish(0 if state.get("is_ancestor") else 1)
    if args[:1] == ["archive"]:
        finish(output="fixture-release-archive")
    finish(99, "unexpected Git operation: " + repr(args))

if program == "ssh":
    command = args[-1]
    if "readlink" in command:
        finish(output=state.get("current_sha", ""))
    if "--check" in command:
        finish(0 if state.get("healthy") else 1)
    if "build-dev-images.sh" in command:
        finish(1 if state.get("remote_build_failure") else 0)
    if "tests/integration/run.py" in command:
        finish(1 if state.get("failed_integration") else 0)
    if "pull-staging-images.sh" in command:
        entry["token_via_stdin"] = sys.stdin.read().rstrip("\n") == os.environ["FAKE_TOKEN"]
        finish(1 if state.get("remote_pull_failure") else 0)
    if "tar -xf" in command:
        entry["archive_received"] = "fixture-release-archive" in sys.stdin.read()
    if "images.env" in command:
        entry["images_env"] = sys.stdin.read()
    finish()

finish(99, "unexpected fake executable")
'''


class StagingImagesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="staging-images-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
        self.home = self.root / "home"
        self.tmp = self.root / "tmp"
        for directory in (self.repo / "scripts", self.repo / "docker", self.bin,
                          self.home / ".ssh", self.tmp):
            directory.mkdir(parents=True)
        for name in ("publish-staging-postgres.sh", "pull-staging-images.sh", "build-dev-images.sh",
                     "production-bundle.py", "deploy-staging-upload.sh", "deploy-rollback-images.sh", "init-staging-env.sh", "activate-staging.sh"):
            source = ROOT / "scripts" / name
            if source.exists():
                shutil.copyfile(source, self.repo / "scripts" / name)
        # The deployed script always reads /etc. Mount the test equivalent in its copy.
        self.mirror_file = self.root / "ghcr-pull-mirror"
        pull_script = self.repo / "scripts" / "pull-staging-images.sh"
        source_text = pull_script.read_text()
        config_line = "mirror_file=/etc/project1/ghcr-pull-mirror"
        self.assertEqual(source_text.count(config_line), 1)
        pull_script.write_text(source_text.replace(config_line, "mirror_file=" + shlex.quote(str(self.mirror_file))))
        source = ROOT / "docker" / "staging-postgres-image.txt"
        if source.exists():
            shutil.copyfile(source, self.repo / "docker" / source.name)
        for name in (".env.example", "compose.staging.yaml"):
            shutil.copyfile(ROOT / name, self.repo / name)
        for name in ("staging_key", "known_hosts"):
            (self.home / ".ssh" / name).write_text("fixture\n")
        for name in ("docker", "git", "ssh", "curl"):
            executable = self.bin / name
            executable.write_text(f"#!{sys.executable}\n" + FAKE_SYSTEM)
            executable.chmod(0o755)
        self.state_file = self.root / "state.json"
        self.output = self.root / "github-output"
        self.state = {
            "calls": [], "registry": {}, "local": [], "head": SHA,
            "published_digest": "sha256:" + "3" * 64,
        }
        self.save_state()
        self.env = os.environ | {
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "HOME": str(self.home), "TMPDIR": str(self.tmp),
            "FAKE_STATE": str(self.state_file), "FAKE_TOKEN": TOKEN,
            "GITHUB_SHA": SHA, "GITHUB_OUTPUT": str(self.output),
            "STAGING_IMAGE_PREFIX": "ghcr.io/example/campus",
            "STAGING_SSH_HOST": "staging.example.test", "STAGING_SSH_USER": "deploy",
            "STAGING_REGISTRY_USER": "fixture-user", "STAGING_REGISTRY_TOKEN": TOKEN,
            "STAGING_API_IMAGE": API, "STAGING_WEB_IMAGE": WEB,
            "STAGING_POSTGRES_IMAGE": POSTGRES,
        }
        self.env.pop("DOCKER_CONFIG", None)

    def save_state(self) -> None:
        self.state_file.write_text(json.dumps(self.state))

    def read_state(self) -> dict:
        self.state = json.loads(self.state_file.read_text())
        return self.state

    def run_script(self, name: str, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        result = subprocess.run(
            ["bash", str(self.repo / "scripts" / name), *args], cwd=self.repo,
            env=self.env, input=stdin, capture_output=True, text=True, timeout=20,
        )
        self.read_state()
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assertNotIn(MIRROR, result.stdout + result.stderr)
        self.assertNotIn(TOKEN, json.dumps(self.state["calls"]))
        return result

    def docker_calls(self, *prefix: str) -> list[dict]:
        return [call for call in self.state["calls"] if call["program"] == "docker"
                and call["args"][:len(prefix)] == list(prefix)]

    def assert_success(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_auth_cleaned(self) -> None:
        logins = self.docker_calls("login")
        self.assertEqual(len(logins), 1)
        self.assertTrue(logins[0]["token_via_stdin"])
        configs = {call["config"] for call in self.docker_calls() if call["config"]}
        self.assertEqual(len(configs), 1)
        config = Path(configs.pop())
        self.assertEqual(config.parent.resolve(), self.tmp.resolve())
        self.assertFalse(config.exists(), "temporary Docker credentials survived the script")
        self.assertEqual(list(self.tmp.iterdir()), [])

    def pull_images(self) -> subprocess.CompletedProcess:
        return self.run_script("pull-staging-images.sh", SHA, "fixture-user", API, WEB,
                               POSTGRES, stdin=TOKEN + "\n")

    def test_E_05_AC1_dev_build_shares_versioned_api_and_pins_postgres(self) -> None:
        postgres = (self.repo / "docker/staging-postgres-image.txt").read_text().strip()
        self.assert_success(self.run_script("build-dev-images.sh", SHA))
        builds = self.docker_calls("build")
        self.assertEqual([r["args"][r["args"].index("--file") + 1] for r in builds],
                         ["docker/api.Dockerfile", "docker/web.Dockerfile"])
        api_args = builds[0]["args"]
        metadata = dict(api_args[i + 1].split("=", 1)
                        for i, arg in enumerate(api_args) if arg == "--build-arg")
        self.assertEqual(metadata["GIT_SHA"], SHA)
        self.assertEqual(metadata["APP_VERSION"], "dev")
        self.assertRegex(metadata["BUILT_AT"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual([r["args"][-1] for r in self.docker_calls("pull")], [postgres])
        tags = {r["args"][2]: r["args"][1] for r in self.docker_calls("tag")}
        api = tags[f"campus-resource-m1:{SHA}"]
        self.assertEqual(len(tags), 6)
        for svc in ("m2", "m3", "d"):
            self.assertEqual(tags[f"campus-resource-{svc}:{SHA}"], api)
        self.assertNotEqual(tags[f"campus-resource-web:{SHA}"], api)
        self.assertEqual(tags[f"campus-resource-postgres:{SHA}"], postgres)

    def test_failed_dev_build_preserves_release_tags(self) -> None:
        self.state["failed_build"] = "docker/web.Dockerfile"
        self.save_state()
        self.assertNotEqual(self.run_script("build-dev-images.sh", SHA).returncode, 0)
        self.assertEqual(self.docker_calls("tag"), [])

    def test_dev_upload_gates_activation_and_needs_no_registry_credentials(self) -> None:
        for key in ("STAGING_REGISTRY_USER", "STAGING_REGISTRY_TOKEN", "STAGING_API_IMAGE",
                    "STAGING_WEB_IMAGE", "STAGING_POSTGRES_IMAGE"):
            self.env.pop(key)
        for failure in (True, False):
            with self.subTest(build_fails=failure):
                self.state.update(remote_build_failure=failure, calls=[])
                self.save_state()
                result = self.run_script("deploy-staging-upload.sh", "--build-on-dev")
                self.assertEqual(result.returncode == 0, not failure, result.stderr)
                commands = [r["args"][-1] for r in self.state["calls"] if r["program"] == "ssh"]
                self.assertTrue(any("build-dev-images.sh" in cmd for cmd in commands))
                self.assertFalse(any("pull-staging-images.sh" in cmd for cmd in commands))
                self.assertEqual(any("activate-staging.sh" in cmd for cmd in commands), not failure)
        self.env["DEPLOY_ENVIRONMENT"] = "production"
        self.assertNotEqual(self.run_script("deploy-staging-upload.sh", "--build-on-dev").returncode, 0)

    def test_postgres_second_publish_reuses_registry_image(self) -> None:
        self.assert_success(self.run_script("publish-staging-postgres.sh"))
        self.assertEqual(len(self.docker_calls("pull")), 1)
        self.assertEqual(self.docker_calls("pull")[0]["args"][1:3],
                         ["--platform", "linux/amd64"])
        self.assertEqual(len(self.docker_calls("push")), 1)
        first_output = self.output.read_text()
        self.assertIn("image=" + POSTGRES + "\n", first_output)
        self.assert_success(self.run_script("publish-staging-postgres.sh"))
        self.assertEqual(len(self.docker_calls("pull")), 1)
        self.assertEqual(len(self.docker_calls("tag")), 1)
        self.assertEqual(len(self.docker_calls("push")), 1)

    def test_existing_local_digests_are_reused(self) -> None:
        self.state["local"] = [API, WEB, POSTGRES]
        self.save_state()
        self.assert_success(self.pull_images())
        self.assertEqual(self.docker_calls("pull"), [])
        aliases = {call["args"][2]: call["args"][1] for call in self.docker_calls("tag")}
        expected = {f"campus-resource-{service}:{SHA}": API
                    for service in ("m1", "m2", "m3", "d")}
        expected |= {f"campus-resource-web:{SHA}": WEB,
                     f"campus-resource-postgres:{SHA}": POSTGRES}
        self.assertEqual(aliases, expected)
        self.assertEqual(self.docker_calls("login"), [])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_only_missing_local_digest_is_pulled(self) -> None:
        self.state["local"] = [API, POSTGRES]
        self.save_state()
        self.assert_success(self.pull_images())
        self.assertEqual([call["args"] for call in self.docker_calls("pull")],
                         [["pull", "--platform", "linux/amd64", WEB]])
        self.assertEqual(len(self.docker_calls("tag")), 6)
        self.assert_auth_cleaned()

    def test_anonymous_mirror_pull_and_digest_cache_reuse(self) -> None:
        self.mirror_file.write_text(MIRROR + "\n")
        mirror_api = API.replace("ghcr.io", MIRROR)
        mirror_pg = POSTGRES.replace("ghcr.io", MIRROR)
        self.state["local"] = [mirror_api, WEB]
        self.save_state()
        self.assert_success(self.pull_images())
        self.assert_success(self.pull_images())
        self.assertEqual([c["args"] for c in self.docker_calls("pull")],
                         [["pull", "--platform", "linux/amd64", mirror_pg]])
        self.assertEqual(self.docker_calls("login"), [])
        tags = self.docker_calls("tag")
        self.assertEqual(len(tags), 12)
        for service, expected in (("m1", mirror_api), ("web", WEB), ("postgres", mirror_pg)):
            source = next(c["args"][1] for c in tags if c["args"][2] == f"campus-resource-{service}:{SHA}")
            if expected == WEB:
                self.assertEqual(source, WEB)
            else:
                self.assertEqual(source, "sha256:" + hashlib.sha256(expected.encode()).hexdigest())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_mirror_miss_falls_back_with_isolated_ghcr_credentials(self) -> None:
        self.mirror_file.write_text(MIRROR)
        self.env["DOCKER_AUTH_CONFIG"] = '{"auths":{"cache.example.test":{"auth":"ambient"}}}'
        mirror_web = WEB.replace("ghcr.io", MIRROR)
        self.state.update(local=[API], fail_pull=mirror_web)
        self.save_state()
        self.assert_success(self.pull_images())
        pulls = self.docker_calls("pull")
        self.assertEqual([c["args"][-1] for c in pulls],
                         [mirror_web, POSTGRES.replace("ghcr.io", MIRROR), WEB])
        login, = self.docker_calls("login")
        self.assertEqual(login["args"][1], "ghcr.io")
        self.assertTrue(login["token_via_stdin"])
        for call in pulls[:-1]:
            self.assertNotEqual(call["config"], login["config"])
            self.assertEqual(call["signed_in"], [])
            self.assertFalse(call["ambient_auth"])
        self.assertEqual(pulls[-1]["config"], login["config"])
        self.assertEqual(pulls[-1]["signed_in"], ["ghcr.io"])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_postgres_prefetch_is_optional_and_always_checks_the_ghcr_digest(self) -> None:
        self.mirror_file.write_text(MIRROR)
        upstream = (self.repo / "docker" / "staging-postgres-image.txt").read_text().strip()
        mirror_ref = POSTGRES.replace("ghcr.io", MIRROR)
        for cached, available in ((False, True), (True, True), (False, False)):
            with self.subTest(cached=cached, available=available):
                self.state.update(calls=[], local=[API, WEB] + ([upstream] if cached else []),
                                  failed_pulls=[mirror_ref] + ([] if available else [upstream]))
                self.save_state()
                self.assert_success(self.pull_images())
                pulls = self.docker_calls("pull")
                expected = [mirror_ref] + ([] if cached else [upstream]) + [POSTGRES]
                self.assertEqual([c["args"][-1] for c in pulls], expected)
                self.assertEqual(pulls[-1]["signed_in"], ["ghcr.io"])
                for call in pulls[:-1]:
                    self.assertEqual(call["signed_in"], [])
                    self.assertNotEqual(call["config"], pulls[-1]["config"])
                postgres_tag, = [c for c in self.docker_calls("tag")
                                 if c["args"][2] == f"campus-resource-postgres:{SHA}"]
                self.assertEqual(postgres_tag["args"][1], POSTGRES)
                self.assertEqual(list(self.tmp.iterdir()), [])

    def test_unverified_mirror_image_and_failed_origin_do_not_change_aliases(self) -> None:
        self.mirror_file.write_text(MIRROR)
        ref = POSTGRES.replace("ghcr.io", MIRROR)
        self.state.update(local=[API, WEB], invalid_id={ref: "unverified"}, fail_pull=POSTGRES)
        self.save_state()
        self.assertNotEqual(self.pull_images().returncode, 0)
        upstream = (self.repo / "docker" / "staging-postgres-image.txt").read_text().strip()
        self.assertEqual([c["args"][-1] for c in self.docker_calls("pull")], [ref, upstream, POSTGRES])
        self.assertEqual(self.docker_calls("tag"), [])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_failed_third_pull_does_not_tag_any_release_alias(self) -> None:
        self.state["fail_pull"] = POSTGRES
        self.save_state()
        result = self.pull_images()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([call["args"][-1] for call in self.docker_calls("pull")],
                         [API, WEB, POSTGRES])
        self.assertEqual(self.docker_calls("tag"), [])
        self.assert_auth_cleaned()

    def test_failed_login_removes_temporary_credentials(self) -> None:
        self.state["login_failure"] = True
        self.save_state()
        self.assertNotEqual(self.pull_images().returncode, 0)
        self.assertEqual(self.docker_calls("pull"), [])
        self.assertEqual(self.docker_calls("tag"), [])
        self.assert_auth_cleaned()

    def test_mutable_image_tag_is_rejected_before_login(self) -> None:
        result = self.run_script("pull-staging-images.sh", SHA, "fixture-user", API,
                                 "ghcr.io/example/campus-web:latest", POSTGRES,
                                 stdin=TOKEN + "\n")
        self.assertNotEqual(result.returncode, 0)
        for operation in ("login", "pull", "tag"):
            self.assertEqual(self.docker_calls(operation), [])

    def test_upload_healthy_newer_release_skips_publication(self) -> None:
        self.state |= {"current_sha": "b" * 40, "current_known": True,
                       "is_ancestor": True, "healthy": True}
        self.save_state()
        self.assert_success(self.run_script("deploy-staging-upload.sh", "--build-on-dev"))
        ssh_commands = [call["args"][-1] for call in self.state["calls"]
                        if call["program"] == "ssh"]
        self.assertEqual(len(ssh_commands), 2)
        self.assertIn("--check", ssh_commands[1])
        self.assertFalse(any(call["program"] == "git" and call["args"][0] == "archive"
                             for call in self.state["calls"]))
        self.assertEqual([call["args"][0] for call in self.docker_calls()], ["compose"])

    def test_E_08_AC2_failed_check_of_newer_release_never_redeploys_old_sha(self) -> None:
        self.state.update(current_sha="b" * 40, current_known=True, is_ancestor=True, healthy=False)
        self.save_state()
        self.assertNotEqual(self.run_script("deploy-staging-upload.sh", "--build-on-dev").returncode, 0)
        commands = [c["args"][-1] for c in self.state["calls"] if c["program"] == "ssh"]
        self.assertEqual(len(commands), 2)
        self.assertIn("--check", commands[-1])

    def test_E_05_AC2_integration_checks_revision_and_propagates_failure(self) -> None:
        for revision, failed in ((SHA, False), (SHA, True), ("b" * 40, False)):
            with self.subTest(revision=revision, failed=failed):
                self.state.update(current_sha=revision, failed_integration=failed, calls=[])
                self.save_state()
                result = self.run_script("deploy-staging-upload.sh", "--run-integration")
                self.assertEqual(result.returncode == 0, revision == SHA and not failed)
                commands = [c["args"][-1] for c in self.state["calls"] if c["program"] == "ssh"]
                self.assertEqual(len(commands), 2 if revision == SHA else 1)
                if revision == SHA:
                    self.assertIn(f"releases/{SHA}", commands[-1])
                    self.assertIn(f"tests/integration/run.py --release-sha {SHA}", commands[-1])
                self.assertFalse(any("activate-staging.sh" in cmd for cmd in commands))

    def test_production_cannot_use_the_staging_upload(self):
        self.env["DEPLOY_ENVIRONMENT"] = "production"
        self.assertNotEqual(self.run_script("deploy-staging-upload.sh", "--build-on-dev").returncode, 0)
        self.assertNotEqual(self.run_script("deploy-staging-upload.sh", "--run-integration").returncode, 0)
        self.assertFalse(any(call["program"] == "ssh" for call in self.state["calls"]))

    def test_new_environment_web_port_defaults_to_80_and_allows_an_override(self) -> None:
        self.env.pop("STAGING_WEB_PORT", None)
        for environment, expected_port in (("staging", "80"), ("production", "9080")):
            with self.subTest(environment=environment):
                self.env["DEPLOY_ENVIRONMENT"] = environment
                if environment == "production":
                    self.env["STAGING_WEB_PORT"] = expected_port
                self.assert_success(self.run_script("init-staging-env.sh"))
                env_file = self.home / f"campus-resource-{environment}" / ".env"
                settings = dict(line.split("=", 1) for line in env_file.read_text().splitlines())
                self.assertEqual(settings["STAGING_WEB_PORT"], expected_port)

    def test_E_05_AC3_existing_private_env_upgrades_without_rotating_credentials(self) -> None:
        root = self.home / "campus-resource-staging"
        root.mkdir()
        env_file = root / ".env"
        env_file.write_text("POSTGRES_PASSWORD=fixture-db\nD_M1_TOKEN=fixture-m1\nCUSTOM=fixture-custom\n")
        self.assert_success(self.run_script("init-staging-env.sh"))
        initial = env_file.read_bytes()
        settings = dict(line.split("=", 1) for line in initial.decode().splitlines())
        self.assertEqual(settings["POSTGRES_PASSWORD"], "fixture-db")
        self.assertEqual(settings["CUSTOM"], "fixture-custom")
        for key in ("D_M1_TOKEN", "D_NOTIFICATION_TOKEN", "D_AUDIT_TOKEN"):
            self.assertEqual(settings[key], "fixture-m1")
        tokens = [settings[k] for k in ("D_M2_TOKEN", "D_M3_TOKEN", "M1_M2_TOKEN")]
        self.assertTrue(all(tokens))
        self.assertEqual(len(set(tokens + ["fixture-m1"])), 4)
        self.assert_success(self.run_script("init-staging-env.sh"))
        self.assertEqual(env_file.read_bytes(), initial)
        self.assertEqual(env_file.stat().st_mode & 0o777, 0o600)

    def test_production_check_rejects_running_test_accounts(self) -> None:
        self.assert_success(self.run_script("init-staging-env.sh"))
        staging_env = self.home / "campus-resource-staging" / ".env"
        original = staging_env.read_bytes()
        self.env.update(DEPLOY_ENVIRONMENT="production", D_APP_ENV="staging",
                        D_TEST_ACCOUNTS_ENABLED="1")
        self.assert_success(self.run_script("init-staging-env.sh"))
        production = self.home / "campus-resource-production"
        self.assertTrue((production / ".env").is_file())
        self.assertEqual(staging_env.read_bytes(), original)
        release = production / "releases" / SHA
        release.mkdir()
        shutil.copyfile(ROOT / "compose.staging.yaml", release / "compose.staging.yaml")
        for running_env, flag, expected in (("production", "0", True), ("production", "1", False),
                                            ("staging", "0", False)):
            with self.subTest(running_env=running_env, flag=flag):
                self.state["running_environment"] = {"APP_ENV": running_env,
                                                     "D_TEST_ACCOUNTS_ENABLED": flag}
                self.state["calls"] = []
                self.save_state()
                result = self.run_script("activate-staging.sh", SHA, "--check")
                self.assertEqual(result.returncode == 0, expected, result.stderr)
                calls = self.docker_calls("compose")
                self.assertTrue(calls)
                for call in calls:
                    self.assertIn("campus-resource-production", call["args"])
                    self.assertEqual(call["app_env"], "production")
                    self.assertEqual(call["test_accounts"], "0")
                    self.assertIn(str((production / ".env").resolve()), call["args"])

    def test_E_05_AC3_upgrade_preserves_running_release_if_mailpit_unavailable(self) -> None:
        for environment in ("staging", "production"):
            with self.subTest(environment=environment):
                self.env["DEPLOY_ENVIRONMENT"] = environment
                root = self.home / f"campus-resource-{environment}"
                release = root / "releases" / SHA
                (release / "scripts").mkdir(parents=True)
                previous = root / "releases" / ("b" * 40)
                previous.mkdir()
                for directory in (previous, release):
                    shutil.copyfile(self.repo / "compose.staging.yaml", directory / "compose.staging.yaml")
                shutil.copyfile(self.repo / "scripts/init-staging-env.sh", release / "scripts/init-staging-env.sh")
                (root / "current").symlink_to(previous)
                self.state.update(mailpit_unavailable=True, calls=[])
                self.save_state()
                # A missing private configuration must still block deployment.
                env_file = root / ".env"
                self.assertNotEqual(self.run_script("activate-staging.sh", SHA).returncode, 0)
                self.assertFalse(env_file.exists())
                self.assertEqual(self.docker_calls(), [])
                env_file.write_text("POSTGRES_PASSWORD=existing-synthetic-password\n")
                env_file.chmod(0o600)
                self.assertNotEqual(self.run_script("activate-staging.sh", SHA).returncode, 0)
                values = dict(line.split("=", 1) for line in env_file.read_text().splitlines()
                              if line and not line.startswith("#"))
                self.assertEqual(values["POSTGRES_PASSWORD"], "existing-synthetic-password")
                self.assertTrue(values["D_M2_TOKEN"])
                calls = [call["args"] for call in self.docker_calls("compose")]
                if environment == "staging":
                    self.assertEqual(calls[-1][-4:], ["pull", "--policy", "missing", "mailpit"])
                else:
                    self.assertFalse(any("pull" in args for args in calls))
                self.assertFalse(any("up" in args or "down" in args for args in calls))
                self.assertEqual((root / "current").resolve(), previous.resolve())
                self.assertFalse((root / ".current-next").exists())

    def prepare_activation(self, environment):
        self.env["DEPLOY_ENVIRONMENT"] = environment
        self.assert_success(self.run_script("init-staging-env.sh"))
        root = self.home / f"campus-resource-{environment}"
        current = root / "current"
        for sha in (SHA, "b" * 40):
            release = root / "releases" / sha
            release.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / "compose.staging.yaml", release / "compose.staging.yaml")
            for name in ("scripts", "docker"):
                if not (release / name).exists():
                    (release / name).symlink_to(ROOT / name)
        if not current.exists():
            current.symlink_to(root / "releases" / ("b" * 40))
        self.state["running_environment"] = {"APP_ENV": "production", "D_TEST_ACCOUNTS_ENABLED": "0"}
        self.state["local"].append("axllent/mailpit:v1.34.1")
        self.state["calls"] = []
        self.save_state()
        return root

    def test_E_07_AC1_migrations_and_seed_before_application_switch(self):
        expected = [f"services.{name}.migrate" for name in ("d", "m1", "m2", "m3")]
        for environment, profile in (("staging", "demo"), ("production", "prod")):
            with self.subTest(environment=environment):
                root = self.prepare_activation(environment)
                self.assert_success(self.run_script("activate-staging.sh", SHA))
                commands = [call["args"] for call in self.docker_calls("compose")]
                work = [args for args in commands if "run" in args and "-m" in args]
                self.assertEqual([args[args.index("-m") + 1] for args in work], expected + ["services.d.seed"])
                self.assertEqual(work[-1][-2:], ["--profile", profile])
                switch = next(args for args in commands if "up" in args and "--remove-orphans" in args)
                self.assertLess(commands.index(work[-1]), commands.index(switch))
                self.assertEqual((root / "current").resolve().name, SHA)

    def test_E_07_AC1_failed_preflight_leaves_previous_application_running(self):
        root = self.prepare_activation("staging")
        for module in ("services.d.migrate", "services.m1.migrate", "services.m2.migrate",
                       "services.m3.migrate", "services.d.seed"):
            with self.subTest(failed_module=module):
                self.state.update(failed_module=module, calls=[])
                self.save_state()
                result = self.run_script("activate-staging.sh", SHA)
                self.assertNotEqual(result.returncode, 0)
                commands = [call["args"] for call in self.docker_calls("compose")]
                self.assertTrue(any("run" in args and module in args for args in commands))
                self.assertFalse(any("down" in args or ("up" in args and args[-1] != "postgres")
                                     for args in commands))
                self.assertEqual((root / "current").resolve().name, "b" * 40)

    def test_E_06_AC2_one_wrong_service_sha_fails_production_version_check(self):
        self.prepare_activation("production")
        self.state["version_by_port"] = {"3103": "b" * 40}
        self.save_state()
        self.assertNotEqual(self.run_script("activate-staging.sh", SHA, "--check").returncode, 0)
        self.state["version_by_port"] = {}
        self.save_state()
        self.assert_success(self.run_script("activate-staging.sh", SHA, "--check"))

    def test_E_05_AC3_unhealthy_worker_fails_release_check(self):
        self.prepare_activation("staging")
        for worker in ("m2-worker", "d-worker"):
            with self.subTest(worker=worker):
                self.state["failed_worker"] = worker
                self.save_state()
                self.assertNotEqual(self.run_script("activate-staging.sh", SHA, "--check").returncode, 0)

    def test_E_06_AC2_rollback_requires_a_successful_deployment_and_immutable_images(self):
        root = self.prepare_activation("production")
        images = root / "releases" / SHA / "images.env"
        log = root / "deployments.log"
        record = f"API_IMAGE={API}\nWEB_IMAGE={WEB}\nPOSTGRES_IMAGE={POSTGRES}\n"
        previous = (root / "current").resolve()
        for recorded_sha, manifest in (("b" * 40, record),
                                       (SHA, record.replace(WEB, "ghcr.io/example/campus-web:latest")),
                                       (SHA, record.replace("example/campus-api", "elsewhere/api"))):
            with self.subTest(recorded_sha=recorded_sha, manifest=manifest):
                log.write_text(f"2026-12-11T01:00:00Z {recorded_sha}\n")
                images.write_text(manifest)
                result = self.run_script("deploy-rollback-images.sh", SHA, "v1.0.0", "example/campus")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.docker_calls(), [])
                self.assertEqual((root / "current").resolve(), previous)

        images.write_text(record)
        self.state.update(api_version="v1.0.0", local=[API, WEB, POSTGRES, "axllent/mailpit:v1.34.1"])
        self.save_state()
        result = self.run_script("deploy-rollback-images.sh", SHA, "v1.0.0", "example/campus")
        self.assert_success(result)
        self.assertEqual((root / "current").resolve().name, SHA)
        self.assertFalse(any("run" in call["args"] for call in self.docker_calls("compose")))
        version_urls = {arg for call in self.state["calls"] if call["program"] == "curl"
                        for arg in call["args"] if arg.endswith("/version")}
        self.assertEqual(version_urls, {f"http://127.0.0.1:{port}/version"
                                        for port in (3101, 3102, 3103, 3104)})

if __name__ == "__main__":
    unittest.main(verbosity=2)
