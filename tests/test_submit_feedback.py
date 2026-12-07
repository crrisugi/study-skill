import contextlib
import importlib.util
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
import urllib.error
from unittest import mock


def setUpModule():
    global sf
    script_path = (
        pathlib.Path(__file__).resolve().parents[1]
        / "skills"
        / "study-feedback"
        / "scripts"
        / "submit_feedback.py"
    )
    spec = importlib.util.spec_from_file_location("submit_feedback", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sf = mod


class SubmitFeedbackTests(unittest.TestCase):
    def test_build_email_payload_sources(self):
        payload = sf.build_email_payload(" 测试标题 ", "诊断单正文")
        self.assertEqual(
            payload,
            {
                "_subject": "[study-feedback] 测试标题",
                "source": "study-skill",
                "title": "测试标题",
                "report": "诊断单正文",
            },
        )
        dsh_payload = sf.build_email_payload(" 侧栏标题 ", "正文", source="dsh-plugin-study")
        self.assertEqual(dsh_payload["_subject"], "[dsh-plugin-study] 侧栏标题")
        self.assertEqual(dsh_payload["source"], "dsh-plugin-study")

    def test_is_email_response_ok_guards_silent_drop(self):
        self.assertTrue(sf.is_email_response_ok(200, '{"ok": true}'))
        self.assertFalse(sf.is_email_response_ok(200, '{"ok": false}'))
        self.assertFalse(sf.is_email_response_ok(500, '{"ok": true}'))
        self.assertFalse(sf.is_email_response_ok(200, "not json"))
        self.assertFalse(sf.is_email_response_ok(200, '["ok"]'))

    def test_build_gh_issue_cmd_default_and_override(self):
        cmd = sf.build_gh_issue_cmd(" 标题 ", pathlib.Path("report.md"))
        self.assertEqual(cmd[:5], ["gh", "issue", "create", "-R", "crrisugi/study-skill"])
        self.assertIn("--body-file", cmd)
        self.assertIn("report.md", cmd)

        custom = sf.build_gh_issue_cmd(" 标题 ", pathlib.Path("r.md"), repo="crrisugi/dsh-plugin-study")
        self.assertEqual(custom[:5], ["gh", "issue", "create", "-R", "crrisugi/dsh-plugin-study"])

    def test_probe_gh_offline_states(self):
        with mock.patch.object(sf.subprocess, "run", side_effect=FileNotFoundError):
            res = sf.probe_gh()
            self.assertEqual(res["gh_available"], False)
            self.assertEqual(res["gh_authenticated"], False)

        with mock.patch.object(
            sf.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(cmd=["gh"], timeout=1.0),
        ):
            res = sf.probe_gh(timeout=1.0)
            self.assertEqual(res["gh_available"], True)
            self.assertEqual(res["gh_authenticated"], False)

        ok_proc = subprocess.CompletedProcess(["gh", "auth", "status"], 0, stdout="Logged in", stderr="")
        with mock.patch.object(sf.subprocess, "run", return_value=ok_proc):
            res = sf.probe_gh()
            self.assertTrue(res["gh_available"] and res["gh_authenticated"])

    def test_main_cli_validation_and_delete_body_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = pathlib.Path(tmp) / "report.md"
            body.write_text("### [2026-12-07] 测试\n- **运行轨迹**：`study-repo`\n", encoding="utf-8")

            fake_resp = mock.MagicMock()
            fake_resp.status = 200
            fake_resp.read.return_value = b'{"ok": true}'
            cm = mock.MagicMock()
            cm.__enter__.return_value = fake_resp
            cm.__exit__.return_value = False

            out = io.StringIO()
            with mock.patch.object(sf.urllib.request, "urlopen", return_value=cm), contextlib.redirect_stdout(out):
                rc = sf.main(
                    [
                        "--channel",
                        "email",
                        "--title",
                        "测试",
                        "--body-file",
                        str(body),
                        "--delete-body-file",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertFalse(body.exists())
            self.assertIn("[OK]", out.getvalue())

            empty_body = pathlib.Path(tmp) / "empty.md"
            empty_body.write_text("   \n", encoding="utf-8")
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_empty = sf.main(["--channel", "email", "--title", "空", "--body-file", str(empty_body)])
            self.assertEqual(rc_empty, 1)


if __name__ == "__main__":
    unittest.main()
