"""Static checks on the project files. These catch mismatches that only showed
up at runtime before: a setting named one way in the config and another way in
the code, the README or the compose file."""
import fnmatch
import os
import py_compile
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

from support import CalDAVTestCase  # must come first: it sets up sys.path

import settings  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = ("settings.py", "render_config.py", "list_calendars.py", "clear_calendar.py", "backup.py", "notify.py",
           "run_vdirsyncer.py", "icloud_items.py")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class SettingsFilesTests(unittest.TestCase):
    def test_example_config_has_every_section_with_safe_defaults(self):
        config = yaml.safe_load(read("config/example.config.yaml"))
        self.assertEqual(set(config["accounts"]), {"fastmail", "icloud"})
        self.assertIn("calendars", config)
        self.assertEqual(config["sync"]["conflict_resolution"], "fastmail")
        self.assertIs(config["sync"]["metadata"], True)
        self.assertIs(config["backup"]["enabled"], True)
        self.assertIn("ping_url", config["monitoring"])

    def test_example_config_uses_https_only(self):
        for account in yaml.safe_load(read("config/example.config.yaml"))["accounts"].values():
            self.assertTrue(account["url"].startswith("https://"), account["url"])

    def test_example_config_holds_no_usernames_or_passwords(self):
        settings_lines = [l for l in read("config/example.config.yaml").splitlines() if not l.lstrip().startswith("#")]
        text = "\n".join(settings_lines).lower()
        self.assertNotIn("@", text)
        self.assertNotIn("password", text)

    def test_readme_shows_the_credentials_file_layout(self):
        readme = read("README.md")
        self.assertIn("config/credentials.yaml", readme)
        for key in ("fastmail:", "icloud:", "username:", "app_password:", "monitoring:", "ping_url:"):
            self.assertIn(key, readme)

    def test_monitoring_url_lives_in_the_config_file_not_the_credentials(self):
        self.assertIn("load_config().ping_url", read("scripts/notify.py"))
        self.assertNotIn("monitoring", read("scripts/settings.py").split("def load_credentials")[1].split("def ")[0])

    def test_readme_documents_every_command(self):
        readme = read("README.md")
        for command in ("list-calendars", "clear-calendar", "--allow-fastmail", "--force",
                        "sync backup", "unit-tests", "tests/integration/run.sh"):
            self.assertIn(command, readme)

    def test_render_script_reads_both_yaml_files_through_settings(self):
        self.assertIn("from settings import", read("scripts/render_config.py"))
        self.assertIn("/config/credentials.yaml", read("scripts/settings.py"))
        self.assertIn("/config/config.yaml", read("scripts/settings.py"))

    def test_entrypoint_renders_config_into_tmpfs_and_uses_it(self):
        entrypoint = read("entrypoint.sh")
        self.assertIn("/app/render_config.py", entrypoint)
        self.assertIn("RENDERED=/tmp/vdirsyncer.config", entrypoint)
        self.assertIn('python3 /app/run_vdirsyncer.py --config "$RENDERED" discover', entrypoint)
        self.assertIn('python3 /app/run_vdirsyncer.py --config "$RENDERED" sync', entrypoint)

    def test_everything_that_syncs_goes_through_the_icloud_aware_wrapper(self):
        # The rendered config names the "icloud_caldav" storage, which only
        # run_vdirsyncer.py provides: plain `vdirsyncer` would refuse the config.
        self.assertIn('STORAGE_TYPE = "icloud_caldav"', read("scripts/run_vdirsyncer.py"))
        for name in ("entrypoint.sh", "tests/integration/run.sh", "README.md"):
            self.assertNotRegex(read(name), r"(?<![\w/_])vdirsyncer (-v\w+ )?--config", name)

    def test_entrypoint_backs_up_before_it_syncs(self):
        entrypoint = read("entrypoint.sh")
        self.assertLess(entrypoint.index("backup.py --if-due"), entrypoint.index('"$RENDERED" sync'))

    def test_a_failed_backup_skips_the_sync(self):
        entrypoint = read("entrypoint.sh")
        failed = entrypoint.index("if ! out=$(python3 /app/backup.py --if-due")
        branch = entrypoint[failed:entrypoint.index("elif", failed)]
        self.assertIn("continue", branch)

    def test_sync_interval_comes_from_config_yaml_not_the_environment(self):
        entrypoint = read("entrypoint.sh")
        self.assertIn("python3 /app/settings.py sync-interval", entrypoint)
        self.assertNotIn("SYNC_INTERVAL_SECONDS", read("docker-compose.yml"))
        self.assertEqual(yaml.safe_load(read("config/example.config.yaml"))["sync"]["interval_seconds"], 900)

    def test_healthcheck_reads_the_interval_the_loop_saves(self):
        line = 'SYNC_INTERVAL_FILE:-/tmp/sync-interval'
        self.assertIn(line, read("entrypoint.sh"))
        self.assertIn(line, read("healthcheck.sh"))

    def test_healthcheck_reads_the_stamp_the_loop_writes(self):
        self.assertIn('STAMP="${HEALTH_STAMP_FILE:-/tmp/last-sync-ok}"', read("entrypoint.sh"))
        self.assertIn('STAMP="${HEALTH_STAMP_FILE:-/tmp/last-sync-ok}"', read("healthcheck.sh"))


class ExampleFilesTests(CalDAVTestCase):
    """The example files are the only settings files in the repository, so they
    must show the whole layout and hold nothing real."""

    def test_example_config_loads_and_is_refused_until_the_ids_are_filled_in(self):
        os.environ["CALDAV_CONFIG_FILE"] = os.path.join(ROOT, "config", "example.config.yaml")
        config = settings.load_config()
        self.assertEqual(set(config.urls), {"fastmail", "icloud"})
        self.assertIsNone(config.ping_url)
        with self.assertRaises(settings.SettingsError) as raised:
            settings.check_calendars(config.calendars)
        self.assertIn("REPLACE", raised.exception.problem)

    def test_example_credentials_have_both_accounts_and_only_placeholders(self):
        data = yaml.safe_load(read("config/example.credentials.yaml"))
        self.assertEqual(set(data), {"fastmail", "icloud"})
        for account in data.values():
            self.assertEqual(set(account), {"username", "app_password"})
            for value in account.values():
                self.assertIsInstance(value, str)
                self.assertTrue(value.startswith("REPLACE-"), value)

    def test_example_credentials_are_refused_as_they_stand(self):
        os.environ["CALDAV_CREDENTIALS_FILE"] = os.path.join(ROOT, "config", "example.credentials.yaml")
        with self.assertRaises(settings.SettingsError) as raised:
            settings.load_credentials()
        self.assertIn("REPLACE", raised.exception.problem)

    def test_missing_settings_files_point_to_the_examples(self):
        for variable, example in (("CALDAV_CONFIG_FILE", "example.config.yaml"),
                                  ("CALDAV_CREDENTIALS_FILE", "example.credentials.yaml")):
            os.environ[variable] = os.path.join(self.tmp, "missing.yaml")
            loader = settings.load_config if variable == "CALDAV_CONFIG_FILE" else settings.load_credentials
            with self.assertRaises(settings.SettingsError) as raised:
                loader()
            self.assertIn("config/" + example, raised.exception.fix)

    def test_readme_tells_you_to_copy_both_examples(self):
        readme = read("README.md")
        self.assertIn("cp config/example.config.yaml config/config.yaml", readme)
        self.assertIn("cp config/example.credentials.yaml config/credentials.yaml", readme)


class GitignoreTests(unittest.TestCase):
    def test_settings_credentials_and_backups_are_never_committed(self):
        lines = read(".gitignore").splitlines()
        self.assertIn("config/credentials.*", lines)
        self.assertIn("config/config.yaml", lines)
        self.assertIn("backups/", lines)
        self.assertIn("logs/", lines)

    def test_the_example_files_are_not_ignored(self):
        patterns = [l for l in read(".gitignore").splitlines() if l and not l.startswith("#")]
        for name in ("config/example.config.yaml", "config/example.credentials.yaml"):
            for pattern in patterns:
                self.assertFalse(fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(name, pattern.rstrip("/") + "/*"),
                                 f"{pattern} would hide {name}")


class ComposeAndDockerfileTests(unittest.TestCase):
    def setUp(self):
        self.compose = yaml.safe_load(read("docker-compose.yml"))
        self.sync = self.compose["services"]["sync"]

    def test_config_logs_and_backups_are_bind_mounted_from_the_project(self):
        volumes = self.sync["volumes"]
        self.assertIn("./config:/config:ro", volumes)
        self.assertIn("./logs:/logs", volumes)
        self.assertIn("./backups:/backups", volumes)
        self.assertNotIn("secrets", read("docker-compose.yml"))

    def test_container_is_hardened(self):
        self.assertIs(self.sync["read_only"], True)
        self.assertEqual(self.sync["cap_drop"], ["ALL"])
        self.assertIn("no-new-privileges:true", self.sync["security_opt"])

    def test_docker_log_size_is_capped(self):
        options = self.sync["logging"]["options"]
        self.assertIn("max-size", options)
        self.assertIn("max-file", options)

    def test_unit_test_service_only_runs_on_request(self):
        tests = self.compose["services"]["unit-tests"]
        self.assertEqual(tests["profiles"], ["test"])
        self.assertIn(".:/src:ro", tests["volumes"])

    def test_container_runs_as_an_unprivileged_fixed_uid(self):
        dockerfile = read("Dockerfile")
        # Alpine's adduser takes -u, Debian's useradd takes --uid. Either way the uid is fixed.
        self.assertRegex(dockerfile, r"(--uid|-u) 10001 ")
        self.assertIn("USER caldav", dockerfile)

    def test_base_image_is_pinned_by_digest(self):
        self.assertRegex(read("Dockerfile"), r"(?m)^FROM python:[\w.-]+@sha256:[0-9a-f]{64}$")

    def test_readme_update_steps_use_the_dockerfile_base_image(self):
        base = re.search(r"(?m)^FROM (python:[\w.-]+)@", read("Dockerfile")).group(1)
        section = read("README.md").split("## Updating the software", 1)[1].split("\n## ", 1)[0]
        named = set(re.findall(r"python:[\w.-]+", section))
        self.assertTrue(named, "README 'Updating the software' names no python image")
        self.assertEqual(named, {base})

    def test_every_dependency_is_pinned_with_hashes(self):
        self.assertIn("--require-hashes -r /tmp/requirements.txt", read("Dockerfile"))
        requirements = read("requirements.txt")
        packages = re.findall(r"(?m)^([A-Za-z0-9_.-]+)==[\w.]+ \\$", requirements)
        self.assertIn("vdirsyncer", packages)
        self.assertIn("pyyaml", packages)
        blocks = re.split(r"(?m)^(?=[A-Za-z])", requirements)
        for block in filter(str.strip, blocks):
            if block.startswith("#"):  # the pip-compile header, which has no package
                continue
            self.assertIn("--hash=sha256:", block, block.splitlines()[0])

    def test_requirements_lock_matches_requirements_in(self):
        wanted = dict(l.split("==") for l in read("requirements.in").split() if "==" in l)
        locked = dict(re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([\w.]+) \\$", read("requirements.txt")))
        for package, version in wanted.items():
            self.assertEqual(locked.get(package), version, package)

    def test_readme_lock_command_keeps_pip_and_setuptools(self):
        # pip-compile drops pip and setuptools unless told to allow them, and
        # then the lock test above fails for both. The README command must pass
        # the flag, so a regenerated lock keeps them.
        command = re.search(r"pip-compile [^\n']*requirements\.in", read("README.md"))
        self.assertIsNotNone(command, "README names no pip-compile command")
        self.assertIn("--allow-unsafe", command.group(0))

    def test_image_ships_every_script_and_a_healthcheck(self):
        dockerfile = read("Dockerfile")
        for name in SCRIPTS:
            self.assertIn(f"scripts/{name}", dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("healthcheck.sh", dockerfile)


class ScriptSyntaxTests(unittest.TestCase):
    def test_shell_scripts_pass_a_syntax_check(self):
        # Each script is checked with the shell its shebang names. The two
        # runtime scripts are POSIX sh, so they're checked with sh, which the
        # Alpine test image has. The integration script is bash-only, so it is
        # checked with bash, and skipped where bash isn't installed.
        checks = (("sh", "entrypoint.sh"), ("sh", "healthcheck.sh"), ("bash", "tests/integration/run.sh"))
        for shell, name in checks:
            if shutil.which(shell) is None:
                continue
            result = subprocess.run([shell, "-n", os.path.join(ROOT, name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")

    def test_python_scripts_compile(self):
        # Compile into a temporary folder: the source may be read-only (it is in
        # `docker compose run unit-tests`), and this leaves no __pycache__ behind.
        with tempfile.TemporaryDirectory() as tmp:
            for name in SCRIPTS:
                py_compile.compile(os.path.join(ROOT, "scripts", name),
                                   cfile=os.path.join(tmp, name + "c"), doraise=True)

    def test_ci_workflow_runs_both_suites(self):
        workflow = yaml.safe_load(read(".github/workflows/tests.yml"))
        steps = str(workflow["jobs"])
        self.assertIn("unittest discover -s tests/unit", steps)
        self.assertIn("tests/integration/run.sh", steps)


class HubInstallTests(unittest.TestCase):
    def test_hub_compose_matches_the_build_file_except_for_the_image(self):
        built = yaml.safe_load(read("docker-compose.yml"))["services"]["sync"]
        hub = yaml.safe_load(read("docker-compose.hub.yml"))["services"]["sync"]
        self.assertEqual(hub["image"], "awdevopscom/caldav-sync:latest")
        self.assertNotIn("build", hub)
        for key in set(built) - {"build", "image"}:
            self.assertEqual(hub.get(key), built[key], key)
        self.assertEqual(set(hub) - {"image"}, set(built) - {"build", "image"})

    def test_readme_gives_the_hub_install_first(self):
        readme = read("README.md")
        self.assertIn("COMPOSE_FILE=docker-compose.hub.yml", readme)
        self.assertLess(readme.index("From Docker Hub (recommended)"), readme.index("Build from source (for developers)"))
        self.assertLess(readme.index("Get the image."), readme.index("Create the app passwords"))


class ReleaseWorkflowTests(unittest.TestCase):
    def test_release_runs_the_same_tests_before_publishing(self):
        release = yaml.safe_load(read(".github/workflows/release.yml"))
        self.assertEqual(release["jobs"]["test"]["uses"], "./.github/workflows/tests.yml")
        self.assertIn("test", release["jobs"]["publish"]["needs"])
        self.assertIn("workflow_call", yaml.safe_load(read(".github/workflows/tests.yml"))[True])

    def test_release_works_out_the_version_and_refuses_an_existing_tag(self):
        release = read(".github/workflows/release.yml")
        self.assertIn('python3 .github/scripts/next_version.py "$BUMP"', release)
        self.assertIn('git ls-remote --tags origin "refs/tags/v$VERSION"', release)

    def test_existing_tags_are_never_replaced(self):
        # Final releases can't be replaced, so the workflow never forces a tag or a push.
        release = read(".github/workflows/release.yml")
        self.assertNotIn("--force", release)
        self.assertNotIn("git tag -f", release)

    def test_releases_come_only_from_main(self):
        release = read(".github/workflows/release.yml")
        self.assertIn('if [ "$BRANCH" != "main" ]', release)

    def test_release_only_pushes_the_version_and_latest(self):
        release = read(".github/workflows/release.yml")
        self.assertIn("tags: ${{ env.IMAGE }}:${{ env.VERSION }},${{ env.IMAGE }}:latest", release)

    def test_rc_runs_on_every_merge_to_main_and_tests_first(self):
        rc = yaml.safe_load(read(".github/workflows/rc.yml"))
        self.assertEqual(rc[True]["push"]["branches"], ["main"])
        self.assertEqual(rc["jobs"]["test"]["uses"], "./.github/workflows/tests.yml")
        self.assertIn("test", rc["jobs"]["publish"]["needs"])

    def test_rc_never_moves_latest_or_makes_a_git_tag_or_release(self):
        rc = read(".github/workflows/rc.yml")
        self.assertNotIn(":latest", rc)
        self.assertNotIn("git tag -", rc)  # the comments may say "git tag"; the commands mustn't
        self.assertNotIn("git push", rc)
        self.assertNotIn("gh release", rc)

    def test_release_and_rc_share_one_docker_hub_queue(self):
        for name in ("release", "rc"):
            self.assertIn("group: docker-hub", read(f".github/workflows/{name}.yml"))

    def test_readme_documents_the_release_secrets_and_variable(self):
        readme = read("README.md")
        for name in ("release", "DOCKERHUB_USERNAME", "DOCKERHUB_TOKEN", "DOCKERHUB_IMAGE"):
            self.assertIn(name, readme)

    def test_readme_explains_the_release_notes(self):
        readme = read("README.md")
        self.assertIn("summary", readme)
        self.assertIn("Releases page", readme)

    def test_release_workflow_has_no_notes_pr_or_token(self):
        release = read(".github/workflows/release.yml")
        self.assertNotIn("notes-pr", release)
        self.assertNotIn("RELEASE_NOTES_TOKEN", release)
        self.assertNotIn("security_versions", release)

    def test_readme_says_when_to_update_security_md_by_hand(self):
        readme = read("README.md")
        self.assertIn("SECURITY.md", readme)
        self.assertIn("by hand", readme)


if __name__ == "__main__":
    unittest.main()
