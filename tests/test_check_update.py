import http.client
import io
import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock
import urllib.error

import check_update


def write_files(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def contents(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def archive_bytes(files=None, members=()):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, text in (files or {}).items():
            data = text.encode("utf-8")
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        for member in members:
            archive.addfile(member)
    return buffer.getvalue()


@contextmanager
def directory_link(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        link.mkdir()
        real_resolve, real_is_symlink = Path.resolve, Path.is_symlink

        def resolve(path, *args, **kwargs):
            if path == link or link in path.parents:
                path = target / path.relative_to(link)
            return real_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, "resolve", autospec=True, side_effect=resolve), \
             mock.patch.object(Path, "is_symlink", autospec=True,
                               side_effect=lambda p: p == link or real_is_symlink(p)):
            yield
    else:
        yield


class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.skill = self.root / "study"
        write_files(self.skill, {"VERSION": "1.0.0"})
        self.cache = self.root / "cache.json"
        self.now = 1_000_000.0
        self.unexpected = []
        self.addCleanup(self.assertEqual, self.unexpected, [])

        def forbidden(*args, **kwargs):
            self.unexpected.append((args, kwargs))
            raise AssertionError("Unexpected network or subprocess call")

        self.build_opener = self.enterContext(mock.patch.object(
            check_update.urllib.request, "build_opener", side_effect=forbidden))
        self.urlopen = self.enterContext(mock.patch.object(
            check_update.urllib.request, "urlopen", side_effect=forbidden))
        self.popen = self.enterContext(mock.patch.object(
            check_update.subprocess, "Popen", side_effect=forbidden))
        self.enterContext(mock.patch.dict(os.environ, {
            "STUDY_UPDATE_CACHE_PATH": str(self.cache)}, clear=True))
        self.enterContext(mock.patch.object(check_update, "get_cache_path", return_value=self.cache))
        self.enterContext(mock.patch.object(Path, "home", return_value=self.root / "home"))
        self.enterContext(mock.patch.object(check_update.time, "time", return_value=self.now))
        self.channel = self.enterContext(mock.patch.object(check_update, "detect_install_channel",
            return_value={"channel": "manual-copy", "upgrade_cmd": "manual", "alt_upgrade_cmd": "local"}))
        self.stdout = self.enterContext(mock.patch.object(check_update.sys, "stdout", new=io.StringIO()))
        self.stderr = self.enterContext(mock.patch.object(check_update.sys, "stderr", new=io.StringIO()))


class SemverTests(SandboxTest):
    def test_standard_precedence_and_build_equality(self):
        versions = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
                    "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.1.0", "2.0.0"]
        for i, current in enumerate(versions):
            for j, candidate in enumerate(versions):
                with self.subTest(current=current, candidate=candidate):
                    self.assertEqual(check_update.is_strictly_newer(candidate, current), j > i)
        for version in ("1.2.3", "1.2.3-alpha.1"):
            for left, right in ((version, version + "+build.01"),
                                (version + "+one", version + "+two")):
                self.assertEqual(check_update.parse_semver(left), check_update.parse_semver(right))
                self.assertFalse(check_update.is_strictly_newer(left, right))
                self.assertFalse(check_update.is_strictly_newer(right, left))

    def test_compatible_prefix_short_version_and_identifiers(self):
        for version in ("1.2", "v1.2.0", "V1.2", " V1.2.0 "):
            with self.subTest(version=version):
                self.assertEqual(check_update.parse_semver(version), (1, 2, 0, ()))
        for version in ("0.0.0", "1.2.3-0", "1.2.3-01a", "1.2.3-a-b+001.x-Y"):
            self.assertIsNotNone(check_update.parse_semver(version))
        self.assertTrue(check_update.is_strictly_newer("1.2.3-a", "1.2.3-999"))

    def test_invalid_versions_are_not_comparable(self):
        versions = ("", "1", "01.2.3", "1.02.3", "1.2.03", "1.2.3-01", "1.2.3-a.00",
                    "1.2.3-", "1.2.3+", "1.2.3-.a", "1.2.3-a.", "1.2.3-a..b",
                    "1.2.3+.a", "1.2.3+a.", "1.2.3+a..b", "1.2.3-a_b", "1.2.3+é",
                    "１.2.3", "1.٢.3", "1.2.３", "1.2.3-١", "vv1.2.3", "1.2.3.4")
        for version in versions:
            with self.subTest(version=version):
                self.assertIsNone(check_update.parse_semver(version))
                self.assertFalse(check_update.is_strictly_newer(version, "1.0.0"))
                self.assertFalse(check_update.is_strictly_newer("2.0.0", version))


class CacheTests(SandboxTest):
    def test_missing_corrupt_and_non_object_cache(self):
        self.assertEqual(check_update.load_cache(self.cache), {})
        for data in (b"{", b"", b"\xff\xfe", b'"text"', b"[]", b"null", b"42"):
            with self.subTest(data=data):
                self.cache.write_bytes(data)
                self.assertEqual(check_update.load_cache(self.cache), {})

    def test_dirty_timestamps_in_valid_json_are_removed(self):
        keys = ("last_checked_at", "refresh_started_at", "snooze_until")
        bad_values = (None, "bad", "", [], {}, -1, "-0.5", "NaN", "Infinity", "-Infinity", "1e999", 10 ** 400)
        for bad in bad_values:
            with self.subTest(value=bad):
                payload = dict.fromkeys(keys, bad)
                payload["latest_version"] = "2.0.0"
                self.cache.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
                self.assertEqual(check_update.load_cache(self.cache), {"latest_version": "2.0.0"})
        for token in ("NaN", "Infinity", "-Infinity"):
            self.cache.write_text("{" + ",".join(f'"{key}":{token}' for key in keys) + "}", encoding="utf-8")
            self.assertEqual(check_update.load_cache(self.cache), {})
        self.cache.write_text(json.dumps(dict(zip(keys, (0, "123.5", 456)))), encoding="utf-8")
        self.assertEqual(check_update.load_cache(self.cache), dict(zip(keys, (0.0, 123.5, 456.0))))

    def test_future_check_times_recover_without_discarding_snooze(self):
        future = self.now + 72 * 3600
        check_update.save_cache(self.cache, dict.fromkeys(
            ("last_checked_at", "refresh_started_at", "snooze_until"), future))
        self.assertEqual(check_update.load_cache(self.cache), {"snooze_until": future})
        with mock.patch.object(check_update, "_refresh_cache_now", return_value={}) as refresh:
            self.assertFalse(check_update.maybe_notify_sync(self.skill))
        refresh.assert_called_once_with(self.skill, timeout=2.0)

    def test_save_replaces_atomically(self):
        self.cache.write_bytes(b'{"old": true}')
        real_replace = os.replace

        def replace(source, target):
            self.assertEqual(Path(source).parent, self.root)
            self.assertNotEqual(Path(source), target)
            self.assertEqual(self.cache.read_bytes(), b'{"old": true}')
            self.assertEqual(json.loads(Path(source).read_text(encoding="utf-8")), {"new": "新版"})
            real_replace(source, target)

        with mock.patch.object(check_update.os, "replace", side_effect=replace) as replaced:
            check_update.save_cache(self.cache, {"new": "新版"})
        replaced.assert_called_once()
        self.assertEqual(check_update.load_cache(self.cache), {"new": "新版"})
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_atomic_failure_keeps_old_file_and_removes_temporary_files(self):
        old = b'{"old": true}'
        self.cache.write_bytes(old)
        before = set(self.root.iterdir())
        for error in (OSError("replace denied"), ValueError("invalid replace")):
            with self.subTest(error=error), mock.patch.object(check_update.os, "replace", side_effect=error):
                check_update.save_cache(self.cache, {"new": True})
                self.assertEqual(self.cache.read_bytes(), old)
                self.assertEqual(set(self.root.iterdir()), before)
        circular = {}
        circular["self"] = circular
        for payload in ({"bad": object()}, circular, {"bad": "\ud800"}):
            with self.subTest(payload=repr(payload)):
                check_update.save_cache(self.cache, payload)
                self.assertEqual(self.cache.read_bytes(), old)
                self.assertEqual(set(self.root.iterdir()), before)

    def test_refresh_preserves_preferences_and_cached_release_on_failure(self):
        check_update.save_cache(self.cache, {"disabled": True, "ignored_version": "2.0.0"})
        with mock.patch.object(check_update, "fetch_latest_release", return_value=("2.0.0", "v2.0.0")) as fetch:
            success = check_update._refresh_cache_now(self.skill, timeout=0.75)
        fetch.assert_called_once_with(timeout=0.75)
        self.assertEqual(success, {"disabled": True, "ignored_version": "2.0.0", "last_checked_at": self.now,
                                  "current_version": "1.0.0", "last_status": "ok",
                                  "latest_version": "2.0.0", "latest_tag": "v2.0.0"})
        with mock.patch.object(check_update, "fetch_latest_release", return_value=(None, None)):
            failed = check_update._refresh_cache_now(self.skill)
        self.assertEqual(failed, {**success, "last_status": "error"})
        self.assertEqual(check_update.load_cache(self.cache), failed)


class NotificationTests(SandboxTest):
    def test_success_and_failure_ttl_boundaries_for_both_modes(self):
        for status, ttl in (("ok", 72 * 3600), ("error", 6 * 3600)):
            for age in (ttl - 0.01, ttl, ttl + 0.01, self.now):
                for synchronous in (False, True):
                    with self.subTest(status=status, age=age, synchronous=synchronous):
                        cache = {"last_status": status, "last_checked_at": self.now - age}
                        check_update.save_cache(self.cache, cache)
                        with mock.patch.object(check_update, "_spawn_background_refresh") as spawn, \
                             mock.patch.object(check_update, "_refresh_cache_now", return_value=cache) as refresh:
                            if synchronous:
                                self.assertFalse(check_update.maybe_notify_sync(self.skill))
                            else:
                                check_update.maybe_notify(self.skill)
                        self.assertEqual(spawn.call_count, int(not synchronous and age >= ttl))
                        self.assertEqual(refresh.call_count, int(synchronous and age >= ttl))
                        if refresh.called:
                            refresh.assert_called_once_with(self.skill, timeout=2.0)
                        if spawn.called:
                            spawn.assert_called_once_with(self.cache, cache)

    def test_background_refresh_debounce_boundary(self):
        self.popen.side_effect = None
        for age in (59.99, 60, 60.01, self.now):
            with self.subTest(age=age):
                self.popen.reset_mock()
                cache = {"refresh_started_at": self.now - age}
                check_update.save_cache(self.cache, cache)
                check_update._spawn_background_refresh(self.cache, cache)
                self.assertEqual(self.popen.call_count, int(age >= 60))
                expected = self.now if age >= 60 else self.now - age
                self.assertEqual(check_update.load_cache(self.cache)["refresh_started_at"], expected)
                if self.popen.called:
                    args, kwargs = self.popen.call_args
                    self.assertEqual(args[0][0], check_update.sys.executable)
                    self.assertEqual(args[0][-1], "--refresh-cache")
                    for stream in ("stdin", "stdout", "stderr"):
                        self.assertEqual(kwargs[stream], subprocess.DEVNULL)
                    self.assertTrue(kwargs["close_fds"])

    def test_disabled_snooze_ignore_and_notice_boundaries(self):
        cases = (({}, True), ({"disabled": True}, False), ({"snooze_until": self.now + 0.01}, False),
                 ({"snooze_until": self.now}, True), ({"snooze_until": self.now - 0.01}, True),
                 ({"ignored_version": "2.0.0"}, False), ({"ignored_version": "1.9.0"}, True),
                 ({"latest_version": "1.0.0"}, False), ({"latest_version": "invalid"}, False))
        for preferences, show in cases:
            for synchronous in (False, True):
                with self.subTest(preferences=preferences, synchronous=synchronous):
                    cache = {"last_status": "ok", "last_checked_at": 1, "latest_version": "2.0.0", **preferences}
                    check_update.save_cache(self.cache, cache)
                    self.stderr.seek(0)
                    self.stderr.truncate()
                    output = io.StringIO()
                    with mock.patch.object(check_update, "_spawn_background_refresh") as spawn, \
                         mock.patch.object(check_update, "_refresh_cache_now", return_value=cache) as refresh:
                        if synchronous:
                            self.assertEqual(check_update.maybe_notify_sync(self.skill, stream=output), show)
                        else:
                            check_update.maybe_notify(self.skill)
                    notice = output.getvalue() if synchronous else self.stderr.getvalue()
                    self.assertEqual(bool(notice), show)
                    if show:
                        self.assertIn("v2.0.0", notice)
                        self.assertIn("v1.0.0", notice)
                    self.assertEqual(spawn.call_count + refresh.call_count, int(not preferences.get("disabled", False)))

    def test_environment_opt_out_blocks_both_modes(self):
        for variable in check_update.OPT_OUT_ENV_VARS:
            for value in ("1", "TRUE", " yes ", "On"):
                with self.subTest(variable=variable, value=value), mock.patch.dict(os.environ, {variable: value}):
                    self.assertTrue(check_update.is_env_disabled())
                    self.assertFalse(check_update.maybe_notify_sync(self.skill))
                    check_update.maybe_notify(self.skill)
        self.assertEqual(self.stdout.getvalue(), "")
        self.assertEqual(self.stderr.getvalue(), "")
        self.assertFalse(self.cache.exists())
        self.build_opener.assert_not_called()
        self.popen.assert_not_called()

    def test_preference_commands_only_touch_sandbox_cache(self):
        self.assertEqual(check_update.main(["--disable"]), 0)
        self.assertTrue(check_update.load_cache(self.cache)["disabled"])
        self.assertEqual(check_update.main(["--ignore-version", "V2.0.0"]), 0)
        self.assertEqual(check_update.load_cache(self.cache)["ignored_version"], "2.0.0")
        for days, expected in (("3", 3), ("0", 1), ("-1", 1)):
            self.assertEqual(check_update.main(["--snooze", days]), 0)
            self.assertEqual(check_update.load_cache(self.cache)["snooze_until"], self.now + expected * 86400)
        self.assertEqual(check_update.main(["--enable"]), 0)
        self.assertEqual(check_update.load_cache(self.cache), {})


class FetchTests(SandboxTest):
    def setUp(self):
        super().setUp()
        self.build_opener.side_effect = None
        self.opener = self.build_opener.return_value

    def assert_requests(self, methods, timeout):
        self.assertEqual([call.args[0].get_method() for call in self.opener.open.call_args_list], methods)
        for call in self.opener.open.call_args_list:
            self.assertEqual(call.args[0].full_url, check_update.RELEASES_LATEST_URL)
            self.assertEqual(call.kwargs, {"timeout": timeout})
        self.urlopen.assert_not_called()

    def test_head_redirect_codes_close_http_errors(self):
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code):
                self.opener.reset_mock()
                body = io.BytesIO(b"redirect")
                error = urllib.error.HTTPError(check_update.RELEASES_LATEST_URL, code, "redirect",
                    {"Location": "https://github.com/crrisugi/study-skill/releases/tag/V2.3.4+build.01"}, body)
                self.opener.open.side_effect = error
                with mock.patch.object(error, "close", wraps=error.close) as close:
                    self.assertEqual(check_update.fetch_latest_release(timeout=0.875), ("2.3.4+build.01", "V2.3.4+build.01"))
                close.assert_called_once()
                self.assertTrue(body.closed)
                self.assert_requests(["HEAD"], 0.875)
        self.assertIsInstance(self.build_opener.call_args.args[0], check_update._NoRedirectHandler)

    def test_head_405_falls_back_to_get_with_same_timeout(self):
        body = io.BytesIO(b"method not allowed")
        error = urllib.error.HTTPError(check_update.RELEASES_LATEST_URL, 405, "method", {}, body)
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Location": "/crrisugi/study-skill/releases/tag/v2.0.0"}
        self.opener.open.side_effect = [error, response]
        self.assertEqual(check_update.fetch_latest_release(timeout=1.25), ("2.0.0", "v2.0.0"))
        self.assertTrue(body.closed)
        response.__exit__.assert_called_once()
        self.assert_requests(["HEAD", "GET"], 1.25)

    def test_normal_response_and_invalid_locations(self):
        for location, expected in (("/releases/tag/v1.2", ("1.2", "v1.2")), ("", (None, None)),
                                   ("/releases/tag/01.2.3", (None, None)), ("/releases/latest", (None, None))):
            with self.subTest(location=location):
                self.opener.reset_mock()
                response = mock.MagicMock()
                response.__enter__.return_value = response
                response.headers = {"Location": location}
                self.opener.open.return_value = response
                self.assertEqual(check_update.fetch_latest_release(), expected)
                response.__exit__.assert_called_once()
                self.assert_requests(["HEAD"], 2.5)

    def test_network_and_http_protocol_errors_are_silent(self):
        errors = (TimeoutError("timeout"), urllib.error.URLError("offline"), OSError("socket"),
                  ValueError("URL"), http.client.BadStatusLine("broken"), http.client.IncompleteRead(b"partial", 10))
        for error in errors:
            with self.subTest(error=error):
                self.opener.reset_mock()
                self.opener.open.side_effect = error
                self.assertEqual(check_update.fetch_latest_release(timeout=0.5), (None, None))
                self.assert_requests(["HEAD"], 0.5)

    def test_http_errors_without_valid_redirect_are_closed(self):
        for code in (302, 404, 500):
            with self.subTest(code=code):
                self.opener.reset_mock()
                body = io.BytesIO(b"error")
                self.opener.open.side_effect = urllib.error.HTTPError("https://example.invalid", code, "error", {}, body)
                self.assertEqual(check_update.fetch_latest_release(), (None, None))
                self.assertTrue(body.closed)
                self.assert_requests(["HEAD"], 2.5)


class ArchiveTests(SandboxTest):
    def setUp(self):
        super().setUp()
        self.destination = self.root / "extracted"
        self.destination.mkdir()

    def test_normal_archive_extracts_files_and_directories(self):
        directory = tarfile.TarInfo("release/empty")
        directory.type = tarfile.DIRTYPE
        files = {"release/skills/study/VERSION": "2.0.0", "release/skills/study/SKILL.md": "new skill"}
        result = check_update._safe_extract_tar_gz(archive_bytes(files, [directory]), self.destination)
        self.assertEqual(result, self.destination.resolve() / "release")
        self.assertTrue((result / "empty").is_dir())
        self.assertEqual(contents(self.destination), {name: text.encode() for name, text in files.items()})

    def test_rejects_unsafe_paths_before_extracting_any_files(self):
        names = ("../escape", "release/../escape", "/escape", "C:/escape", "//server/share/escape",
                 "release\\escape", "release/a:b", "release/a/../../escape")
        for name in names:
            with self.subTest(name=name):
                data = archive_bytes({"release/safe.txt": "safe", name: "unsafe"})
                with self.assertRaises(ValueError):
                    check_update._safe_extract_tar_gz(data, self.destination)
                self.assertEqual(list(self.destination.iterdir()), [])

    def test_rejects_links_and_special_members(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE, tarfile.FIFOTYPE):
            with self.subTest(kind=kind):
                member = tarfile.TarInfo("release/special")
                member.type = kind
                member.linkname = "release/safe.txt"
                data = archive_bytes({"release/safe.txt": "safe"}, [member])
                with self.assertRaises(ValueError):
                    check_update._safe_extract_tar_gz(data, self.destination)
                self.assertEqual(list(self.destination.iterdir()), [])

    def test_rejects_preexisting_directory_link_escape(self):
        outside = self.root / "outside"
        outside.mkdir()
        with directory_link(self.destination / "release", outside):
            with self.assertRaises(ValueError):
                check_update._safe_extract_tar_gz(archive_bytes({"release/escape": "unsafe"}), self.destination)
        self.assertEqual(list(outside.iterdir()), [])

    def test_rejects_empty_and_multiple_roots(self):
        with self.assertRaises(ValueError):
            check_update._safe_extract_tar_gz(archive_bytes(), self.destination)
        with self.assertRaises(ValueError):
            check_update._safe_extract_tar_gz(archive_bytes({"one/file": "1", "two/file": "2"}), self.destination)


class SyncTests(SandboxTest):
    def test_sync_preserves_whitelist_and_removes_obsolete_files(self):
        source = self.root / "source"
        preserved = {"local_config.json": "private", ".venv/keep": "root env", "__pycache__/keep": "root cache",
                     "scripts/.venv/keep": "script env", "scripts/__pycache__/keep": "script cache"}
        incoming = {"VERSION": "2.0.0", "scripts/tool.py": "new", "assets/new": "new asset"}
        write_files(self.skill, {**preserved, "VERSION": "1.0.0", "obsolete": "old", "assets/old": "old",
                                "scripts/obsolete.py": "old"})
        write_files(source, {**{name: "do not install" for name in preserved}, **incoming})
        check_update._sync_skill_tree(source, self.skill, {".venv", "__pycache__", "local_config.json"})
        self.assertEqual(contents(self.skill), {name: text.encode() for name, text in {**preserved, **incoming}.items()})

    def test_rejects_linked_source_or_destination_root(self):
        real = self.root / "real"
        write_files(real, {"VERSION": "untouched"})
        before = contents(real)
        with directory_link(self.root / "link", real):
            for source, destination in ((self.root / "link", self.skill), (self.skill, self.root / "link")):
                with self.subTest(source=source), self.assertRaises(OSError):
                    check_update._sync_skill_tree(source, destination, set())
        self.assertEqual(contents(real), before)
        self.assertEqual(contents(self.skill), {"VERSION": b"1.0.0"})

    def test_rejects_existing_linked_targets(self):
        source, outside = self.root / "source", self.root / "outside"
        write_files(source, {"assets/new": "new"})
        write_files(outside, {"keep": "untouched"})
        with directory_link(self.skill / "assets", outside):
            with self.assertRaises(OSError):
                check_update._sync_skill_tree(source, self.skill, set())
        self.assertEqual(contents(outside), {"keep": b"untouched"})

    def test_rejects_resolved_escape_even_without_symlink_flag(self):
        source, outside = self.root / "source", self.root / "outside"
        write_files(source, {"assets/new": "new"})
        write_files(outside, {"keep": "untouched"})
        (self.skill / "assets").mkdir()
        real_resolve = Path.resolve
        for target in (self.skill, self.skill / "assets"):
            with self.subTest(target=target):
                def resolve(path, *args, **kwargs):
                    return outside if path == target else real_resolve(path, *args, **kwargs)
                with mock.patch.object(Path, "resolve", autospec=True, side_effect=resolve):
                    with self.assertRaises(OSError):
                        check_update._sync_skill_tree(source, self.skill, set())
        self.assertEqual(contents(outside), {"keep": b"untouched"})


class UpgradeTests(SandboxTest):
    def setUp(self):
        super().setUp()
        real_tempdir, real_mkdtemp = tempfile.TemporaryDirectory, tempfile.mkdtemp
        self.enterContext(mock.patch.object(check_update.tempfile, "TemporaryDirectory",
            side_effect=lambda **kwargs: real_tempdir(**{**kwargs, "dir": self.root})))
        self.enterContext(mock.patch.object(check_update.tempfile, "mkdtemp",
            side_effect=lambda suffix=None, prefix=None, dir=None:
                real_mkdtemp(suffix=suffix, prefix=prefix, dir=self.root)))
        self.feedback = self.root / "study-feedback"
        for directory in (self.skill, self.feedback):
            write_files(directory, {"VERSION": "1.0.0", "SKILL.md": "old " + directory.name,
                "local_config.json": '{"private": "' + directory.name + '"}', "obsolete": "old",
                ".venv/keep": "env", "__pycache__/keep": "cache", "scripts/.venv/keep": "script env",
                "scripts/__pycache__/keep": "script cache", "scripts/tool.py": "old tool"})
        files = {}
        for name in ("study", "study-feedback"):
            files.update({f"release/skills/{name}/{path}": text for path, text in {
                "SKILL.md": "new " + name, "VERSION": "2.0.0", "new": "new file",
                "local_config.json": "must not overwrite", "scripts/tool.py": "new tool"}.items()})
        self.build_opener.side_effect = None
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Location": "/crrisugi/study-skill/releases/tag/v2.0.0"}
        self.build_opener.return_value.open.return_value = response
        self.urlopen.side_effect = None
        self.urlopen.return_value = io.BytesIO(archive_bytes(files))
        self.addCleanup(self.urlopen.return_value.close)

    def test_managed_installs_are_refused_before_network(self):
        before = contents(self.root)
        for channel in ("plugin-managed", "npx-skills", "git-clone"):
            with self.subTest(channel=channel):
                self.channel.return_value = {"channel": channel, "upgrade_cmd": "managed update"}
                self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 1)
        self.build_opener.assert_not_called()
        self.urlopen.assert_not_called()
        self.assertEqual(contents(self.root), before)

    def test_cancel_does_not_change_installations_or_create_backup(self):
        before = contents(self.root)
        with mock.patch.object(check_update.sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", return_value="n") as answer:
            self.assertEqual(check_update.run_upgrade(self.skill), 0)
        answer.assert_called_once()
        self.assertEqual(contents(self.root), before)
        self.assertEqual(list(self.root.glob("study-skill-bak-*")), [])
        self.assertEqual(list(self.root.glob("study-upg-*")), [])

    def test_noninteractive_upgrade_requires_confirmation(self):
        before = contents(self.root)
        with mock.patch.object(check_update.sys.stdin, "isatty", return_value=False):
            self.assertEqual(check_update.run_upgrade(self.skill), 1)
        self.assertEqual(contents(self.root), before)
        self.assertEqual(list(self.root.glob("study-skill-bak-*")), [])

    def test_success_upgrades_both_skills_preserves_config_and_refreshes_cache(self):
        originals = {directory.name: contents(directory) for directory in (self.skill, self.feedback)}
        self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 0)
        for directory in (self.skill, self.feedback):
            actual = contents(directory)
            expected = {name: data for name, data in originals[directory.name].items()
                        if name == "local_config.json" or ".venv" in name or "__pycache__" in name}
            expected.update({"VERSION": b"2.0.0", "SKILL.md": ("new " + directory.name).encode(),
                             "new": b"new file", "scripts/tool.py": b"new tool"})
            self.assertEqual(actual, expected)
        backups = list(self.root.glob("study-skill-bak-*"))
        self.assertEqual(len(backups), 1)
        for name in originals:
            self.assertEqual((backups[0] / name / "VERSION").read_text(encoding="utf-8"), "1.0.0")
            self.assertFalse((backups[0] / name / "local_config.json").exists())
        self.assertEqual(list(self.root.glob("study-upg-*")), [])
        cache = check_update.load_cache(self.cache)
        self.assertEqual((cache["current_version"], cache["latest_version"], cache["last_status"]), ("2.0.0", "2.0.0", "ok"))
        calls = self.build_opener.return_value.open.call_args_list
        self.assertEqual([call.kwargs for call in calls], [{"timeout": 10.0}, {"timeout": 2.5}])
        self.urlopen.assert_called_once()
        request = self.urlopen.call_args.args[0]
        self.assertEqual(request.full_url, check_update.ARCHIVE_URL_TMPL.format(tag="v2.0.0"))
        self.assertEqual(self.urlopen.call_args.kwargs, {"timeout": 20.0})

    def test_feedback_write_failure_rolls_back_both_skills_and_preserves_config(self):
        before = {directory.name: contents(directory) for directory in (self.skill, self.feedback)}
        real_copy2 = shutil.copy2
        failed = False

        def copy2(source, target, *args, **kwargs):
            nonlocal failed
            result = real_copy2(source, target, *args, **kwargs)
            if Path(target) == self.feedback / "VERSION" and not failed:
                failed = True
                self.assertEqual((self.skill / "VERSION").read_text(encoding="utf-8"), "2.0.0")
                self.assertEqual((self.feedback / "VERSION").read_text(encoding="utf-8"), "2.0.0")
                raise OSError("simulated feedback write failure")
            return result

        with mock.patch.object(check_update.shutil, "copy2", side_effect=copy2):
            self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 1)
        self.assertTrue(failed)
        for directory in (self.skill, self.feedback):
            self.assertEqual(contents(directory), before[directory.name])
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.build_opener.return_value.open.call_count, 1)
        self.assertEqual(list(self.root.glob("study-upg-*")), [])

    def test_persistent_write_error_reports_backup_without_traceback(self):
        before = {directory.name: contents(directory) for directory in (self.skill, self.feedback)}
        with mock.patch.object(check_update, "_sync_skill_tree", side_effect=OSError("read only")):
            self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 1)
        self.assertIn("自动还原失败", self.stderr.getvalue())
        backups = list(self.root.glob("study-skill-bak-*"))
        self.assertEqual(len(backups), 1)
        for directory in (self.skill, self.feedback):
            self.assertEqual(contents(directory), before[directory.name])
            self.assertEqual((backups[0] / directory.name / "VERSION").read_bytes(), b"1.0.0")

    def test_already_current_does_not_download_archive(self):
        (self.skill / "VERSION").write_text("2.0.0", encoding="utf-8")
        before = contents(self.root)
        self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 0)
        self.urlopen.assert_not_called()
        self.assertEqual(contents(self.root), before)

    def test_archive_protocol_error_leaves_installations_untouched(self):
        before = contents(self.root)
        self.urlopen.side_effect = http.client.IncompleteRead(b"partial", 10)
        self.assertEqual(check_update.run_upgrade(self.skill, yes=True), 1)
        self.assertEqual(contents(self.root), before)
        self.assertEqual(self.urlopen.call_args.kwargs, {"timeout": 20.0})


class ChannelDetectionTests(unittest.TestCase):
    def test_manual_copy_under_home_is_not_hijacked_by_global_npx_lock(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        home = root / "home"
        write_files(home, {".agents/.skill-lock.json": '{"version":3,"skills":{"study":{}}}'})
        manual_in_home = home / "Downloads" / "study"
        write_files(manual_in_home, {"VERSION": "1.0.0"})
        global_managed = home / ".agents" / "skills" / "study"
        write_files(global_managed, {"VERSION": "1.0.0"})
        proj_unmanaged = root / "proj" / ".agents" / "skills" / "study"
        write_files(proj_unmanaged, {"VERSION": "1.0.0"})

        self.assertEqual(
            check_update.detect_install_channel(manual_in_home, cwd=home, home_dir=home)["channel"],
            "manual-copy",
        )
        glob_info = check_update.detect_install_channel(global_managed, cwd=home, home_dir=home)
        self.assertEqual(glob_info["channel"], "npx-skills")
        self.assertEqual(glob_info["scope"], "global")
        self.assertEqual(
            check_update.detect_install_channel(proj_unmanaged, cwd=root / "proj", home_dir=home)["channel"],
            "manual-copy",
        )


if __name__ == "__main__":
    unittest.main()
