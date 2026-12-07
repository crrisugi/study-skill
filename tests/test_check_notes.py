import contextlib
import io
import pathlib
import tempfile
import unittest
from unittest import mock

import check_notes as cn


class CheckNotesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()
        self.notes = self.root / "中文笔记"
        self.notes.mkdir()
        self.temp = self.root / "临时图"
        self.temp.mkdir()
        self.md = self.notes / "第01课_向量.md"
        for name in ("urllib.request.urlopen", "urllib.request.build_opener"):
            patcher = mock.patch(name, side_effect=AssertionError("network forbidden"))
            patcher.start()
            self.addCleanup(patcher.stop)

    def check(self, text):
        self.md.write_text(text, encoding="utf-8")
        return cn.check_note_file(self.md, temp_dir=self.temp)

    def test_stage_default_temp_by_basename(self):
        (self.temp / "向量.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        self.md.write_text("![图](assets/向量.svg)", encoding="utf-8")
        with mock.patch.object(cn.tempfile, "gettempdir", return_value=str(self.temp)):
            errors, refs = cn.check_note_file(self.md)
        self.assertEqual(errors, [])
        target = self.notes / "assets" / "向量.svg"
        self.assertEqual(refs, {target.resolve()})
        self.assertEqual(target.read_bytes(), (self.temp / "向量.svg").read_bytes())

    def test_nested_assets_titles_and_fragments(self):
        (self.temp / "my graph.png").write_bytes(b"image")
        (self.temp / "diagram(1).svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        errors, refs = self.check('![图](<assets/sub/my graph.png#panel> "标题")\n![带括号](assets/diagram(1).svg)')
        self.assertEqual(errors, [])
        self.assertEqual(
            refs,
            {(self.notes / "assets/sub/my graph.png").resolve(), (self.notes / "assets/diagram(1).svg").resolve()},
        )
        self.assertEqual(cn._extract_image_target('assets/a.png?size=2#id "标题"'), "assets/a.png")

    def test_existing_asset_is_not_overwritten(self):
        (self.notes / "assets").mkdir()
        target = self.notes / "assets/a.png"
        target.write_bytes(b"original")
        (self.temp / "a.png").write_bytes(b"replacement")
        self.assertEqual(self.check("![](assets/a.png)")[0], [])
        self.assertEqual(target.read_bytes(), b"original")

    def test_empty_target_is_replaced(self):
        (self.notes / "assets").mkdir()
        (self.notes / "assets/a.png").write_bytes(b"")
        (self.temp / "a.png").write_bytes(b"replacement")
        self.assertEqual(self.check("![](assets/a.png)")[0], [])
        self.assertEqual((self.notes / "assets/a.png").read_bytes(), b"replacement")

    def test_missing_empty_and_unsupported_sources(self):
        (self.temp / "empty.png").write_bytes(b"")
        (self.temp / "document.txt").write_text("not an image", encoding="utf-8")
        for name in ("absent.png", "empty.png", "document.txt"):
            with self.subTest(name=name):
                errors, _ = self.check(f"![](assets/{name})")
                self.assertTrue(any("缺失或为空" in e for e in errors))
                self.assertFalse((self.notes / "assets" / name).exists())

    def test_relative_nonassets_file_remains_allowed_but_not_staged(self):
        (self.notes / "local.png").write_bytes(b"local")
        self.assertEqual(self.check("![](local.png)")[0], [])
        (self.temp / "other.png").write_bytes(b"temp")
        self.assertTrue(self.check("![](other.png)")[0])
        self.assertFalse((self.notes / "other.png").exists())

    def test_reject_absolute_drive_relative_and_traversal(self):
        outside = self.root / "outside.png"
        outside.write_bytes(b"private")
        targets = ["../outside.png", "assets/../../outside.png", "assets/../local.png",
                   str(outside), "C:/outside.png", "D:outside.png", r"\outside.png",
                   r"\\server\share\outside.png", "file:///outside.png", "assets/a.png:stream",
                   "assets/a\x00.png"]
        for target in targets:
            with self.subTest(target=target), mock.patch.object(cn, "_try_stage_from_temp") as stage:
                errors, refs = self.check(f"![]({target})")
                self.assertTrue(errors)
                self.assertEqual(refs, set())
                stage.assert_not_called()
        self.assertEqual(outside.read_bytes(), b"private")

    def test_windows_relative_separator(self):
        (self.temp / "a.png").write_bytes(b"image")
        self.assertEqual(self.check(r"![](assets\a.png)")[0], [])
        self.assertTrue((self.notes / "assets/a.png").is_file())

    def test_external_assets_link_is_not_staged(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.temp / "a.png").write_bytes(b"image")
        resolve = pathlib.Path.resolve
        assets = self.notes / "assets"

        def linked(path, *args, **kwargs):
            if path == assets:
                return outside.resolve()
            if path == assets / "a.png":
                return (outside / "a.png").resolve()
            return resolve(path, *args, **kwargs)

        with mock.patch.object(pathlib.Path, "resolve", linked), mock.patch.object(cn.shutil, "copy2") as copy:
            self.assertFalse(cn._try_stage_from_temp(assets / "a.png", self.notes, self.temp))
            self.assertTrue(self.check("![](assets/a.png)")[0])
            copy.assert_not_called()

    def test_linked_source_is_rejected(self):
        source = self.temp / "a.png"
        source.write_bytes(b"image")
        original = pathlib.Path.is_symlink
        with mock.patch.object(pathlib.Path, "is_symlink", lambda p: p == source or original(p)):
            self.assertFalse(cn._try_stage_from_temp(self.notes / "assets/a.png", self.notes, self.temp))

    def test_copy_error_becomes_diagnostic(self):
        (self.temp / "a.png").write_bytes(b"image")
        with mock.patch.object(cn.shutil, "copy2", side_effect=PermissionError("read only")):
            errors, _ = self.check("![](assets/a.png)")
        self.assertTrue(any("入库失败" in e for e in errors))

    def test_same_source_and_target_is_safe(self):
        assets = self.notes / "assets"
        assets.mkdir()
        target = assets / "a.png"
        target.write_bytes(b"image")
        self.assertTrue(cn._try_stage_from_temp(target, self.notes, assets))
        self.assertEqual(target.read_bytes(), b"image")

    def test_fenced_examples_never_stage_images(self):
        samples = [
            "```md\n![](assets/a.png)\n<agent-embed>\n```\n",
            "~~~~md\n~~~\n![](assets/a.png)\n    $x$\n~~~~\n",
            "````md\n```\n![](assets/a.png)\n    $x$\n````\n",
            "```md\n![](assets/a.png)\n\n    $x$\n",
            "- ```md\n\n      $x$\n  ![](assets/a.png)\n  ```\n",
            "  ```md\n  ![](assets/a.png)\n  ```\n",
        ]
        for sample in samples:
            with self.subTest(sample=sample), mock.patch.object(cn, "_try_stage_from_temp") as stage:
                errors, refs = self.check(sample)
                self.assertEqual(errors, [])
                self.assertEqual(refs, set())
                stage.assert_not_called()

    def test_indented_and_inline_code_examples_are_ignored(self):
        samples = ["    ![](assets/a.png)\n    <agent-embed>",
                   "\t![](assets/a.png)", "``literal ` ![](assets/a.png)``",
                   "`![](assets/a.png)`", "- example\n\n      ![](assets/a.png)"]
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(self.check(sample), ([], set()))

    def test_real_reference_after_closing_fence_is_checked(self):
        self.assertTrue(self.check("````md\n![](assets/example.png)\n`````\n![](assets/real.png)")[0])
        self.assertEqual(cn._strip_code("text ``` inline\n![](assets/real.png)"),
                         "text ``` inline\n![](assets/real.png)")

    def test_indented_paragraph_continuation_remains_prose(self):
        self.assertTrue(self.check("paragraph\n    ![](assets/a.png)")[0])
        self.assertEqual(cn._find_indented_math_lines("paragraph\n    $x$"), [])

    def test_indented_math_true_positives(self):
        for sample in ("    $x$", "\t$x$", "text\n\n    $$x$$", "# Heading\n    $x$",
                       "- item\n\n      $x$"):
            with self.subTest(sample=sample):
                self.assertTrue(cn._find_indented_math_lines(sample))
                self.assertTrue(any("缩进代码块" in e for e in self.check(sample)[0]))

    def test_indented_math_false_positives(self):
        for sample in ("#text\n    $x$", "---text\n    $x$", "- item\n\n  $x$",
                       "$$\n    x + y\n    $$", "    \\$HOME", "```\n\n    $x$\n```",
                       "- ```\n\n      $x$\n  ```", "- ```\n  code\n  ```\n\n    $x$"):
            with self.subTest(sample=sample):
                self.assertEqual(cn._find_indented_math_lines(sample), [])

    def test_bom_and_invalid_utf8_notes(self):
        self.assertEqual(self.check("\ufeff```\n\n    $x$\n```"), ([], set()))
        self.md.write_bytes(b"\xff")
        errors, refs = cn.check_note_file(self.md, self.temp)
        self.assertTrue(any("无法读取" in e for e in errors))
        self.assertEqual(refs, set())

    def test_svg_validation(self):
        assets = self.notes / "assets"
        assets.mkdir()
        target = assets / "a.svg"
        for payload in (b"<svg>", b"<html><svg/></html>", b"not svg", b"\xff",
                        b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///nonexistent">]><svg>&x;</svg>'):
            with self.subTest(payload=payload):
                target.write_bytes(payload)
                self.assertTrue(self.check("![](assets/a.svg)")[0])
        target.write_text('\ufeff<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        self.assertEqual(self.check("![](assets/a.svg)")[0], [])

    def test_empty_image_target_and_embed_diagnostic(self):
        for image in ("![](<> )", "![]()", "![]( )"):
            with self.subTest(image=image):
                errors, _ = self.check(image + "\n<agent-embed>")
                self.assertTrue(any("空路径" in e for e in errors))
                self.assertTrue(any("agent-embed" in e for e in errors))

    def test_card_names_and_order(self):
        for stem, expected in (("第01课", "01"), ("第 2 课_标题", "02"), ("卡03", "03"),
                               ("卡 4-标题", "04"), ("第01.2_0.3课_先修", "01.2_0.3"),
                               ("卡1.2_0.3_先修", "01.2_0.3")):
            with self.subTest(stem=stem):
                match = cn._CARD_FILE_RE.match(stem)
                self.assertIsNotNone(match)
                self.assertEqual(cn._normalize_card_id(match.group(1)), expected)
        ids = ["02", "01.2", "01_0.2", "01", "01_0.1", "01.2_0.3"]
        self.assertEqual(sorted(ids, key=cn._card_sort_key),
                         ["01_0.1", "01_0.2", "01", "01.2_0.3", "01.2", "02"])

    def test_blueprint_bom_invalid_encoding_and_sync(self):
        blueprint = self.notes / "00_伴学脉络蓝图.md"
        blueprint.write_text("\ufeff| 第01课 | A | B | 已学 |\n| 卡02 | A | B | 待学 |\n", encoding="utf-8")
        self.assertEqual(cn._parse_blueprint_cards(blueprint), ["01", "02"])
        self.assertEqual(cn._parse_unstudied_cards(blueprint), ({"02"}, True))
        blueprint.write_text("\ufeff## 已学主线\n- 第01课（未落盘）\n- 卡02（未落盘）\n", encoding="utf-8")
        self.assertEqual(cn._parse_skipped_cards(blueprint), {"01", "02"})
        self.assertEqual(cn._sync_blueprint_saved_tags(blueprint, {"01"}), 1)
        self.assertEqual(blueprint.read_text(encoding="utf-8"), "\ufeff## 已学主线\n- 第01课\n- 卡02（未落盘）\n")
        blueprint.write_bytes(b"\xff")
        self.assertEqual(cn._parse_blueprint_cards(blueprint), [])
        self.assertEqual(cn._parse_skipped_cards(blueprint), set())
        self.assertEqual(cn._parse_unstudied_cards(blueprint), (set(), False))
        self.assertEqual(cn._sync_blueprint_saved_tags(blueprint, {"01"}), 0)

    def test_directory_summary_and_duplicate_cards(self):
        (self.notes / "assets").mkdir()
        (self.notes / "assets/orphan.png").write_bytes(b"image")
        self.md.write_text("正文", encoding="utf-8")
        (self.notes / "卡01_副本.md").write_text("正文", encoding="utf-8")
        (self.notes / "卡02.md").write_text("正文", encoding="utf-8")
        (self.notes / "00_伴学脉络蓝图.md").write_text(
            "| 卡01 | A | B | 已学 |\n| 卡02 | A | B | 已学 |\n| 卡03 | A | B | 已学 |\n"
            "| 卡04 | A | B | 待学 |\n| 卡05 | A | B | 已学 |\n\n## 已学主线\n- 卡03（未落盘）\n",
            encoding="utf-8")
        errors, warnings, summary = cn.check_notes_dir(self.notes, self.temp)
        self.assertEqual(errors, [])
        self.assertEqual(summary["card_count"], 2)
        self.assertEqual(summary["skipped_count"], 1)
        self.assertEqual(summary["missing_cards"], ["05"])
        self.assertEqual(summary["latest_card"], "卡02.md")
        self.assertEqual(summary["orphan_asset_count"], 1)
        self.assertTrue(any("重号" in w for w in warnings))

    def test_cli_pass_fail_and_empty_directory(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cn.main([str(self.md)]), 1)
            self.assertEqual(cn.main([str(self.notes)]), 1)
            self.md.write_text("中文正文", encoding="utf-8")
            self.assertEqual(cn.main([str(self.md), "--temp-dir", str(self.temp)]), 0)
            self.assertEqual(cn.main([str(self.notes), "--temp-dir", str(self.temp)]), 0)

    def test_expect_cards_partial_export_and_strict_missing_failure(self):
        (self.notes / "00_伴学脉络蓝图.md").write_text(
            "# 00｜课题（已结课）\n\n## 二、动态教学计划\n"
            "| 课次 | 主题 | 备注 | 状态 |\n| :--- | :--- | :--- | :---: |\n"
            "| 第 1 课 | 基础 | 无 | 已完成 |\n"
            "| 第 2 课 | 核心 | 无 | 已完成 |\n\n"
            "## 三、各课关键结论留底\n- **第 2 课**：留底（未落盘）\n",
            encoding="utf-8",
        )
        self.md.write_text("# 第 01 课｜向量\n", encoding="utf-8")
        # 仅承诺导出第 1 课时：不误报第 2 课缺档
        errs_ok, warns_ok, _ = cn.check_notes_dir(self.notes, self.temp, expect_cards=["第 01 课"])
        self.assertEqual(errs_ok, [])
        self.assertEqual(warns_ok, [])
        # 承诺导出第 1、2 课但漏写第 2 课时：即使有（未落盘）或已完成，也必须作为 error 返回非零退出码
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cn.main([str(self.notes), "--expect-cards", "01,第2课", "--json"])
        self.assertEqual(rc, 1)
        self.assertIn("第 02 课 尚未落盘", buf.getvalue())

    def test_english_blueprint_lessons_and_unsaved_sync(self):
        en_dir = self.root / "guided_study_en"
        en_dir.mkdir()
        (self.temp / "topic_Lesson01_vec.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        bp = en_dir / "00_study_blueprint.md"
        bp.write_text(
            "# 00 | Fourier Optics (In Progress)\n\n"
            "## 1. Current Learner Snapshot\n- **Verified Foundations**: complex exponentials\n\n"
            "## 2. Dynamic Lesson Plan\n"
            "| Lesson | Topic & Core Question | Notes | Status |\n"
            "| :--- | :--- | :--- | :---: |\n"
            "| Lesson 1_0.1 | Spatial Frequency Intuition | bridge | Completed |\n"
            "| **Lesson 1** | Angular Spectrum Derivation | core | Completed |\n"
            "| Lesson 2 | Evanescent Cutoff | core | Completed |\n"
            "| Lesson 3 | Fresnel Approximation | next | Pending |\n"
            "| Lesson 4 | Fraunhofer Limit | later | Not started |\n\n"
            "## 3. Key Takeaways per Lesson\n"
            "- **Lesson 1_0.1**: spatial wavevector components (unsaved)\n"
            "- **Lesson 1**: propagation transfer function (unsaved)\n"
            "- **Lesson 2**: cutoff condition [not archived]\n",
            encoding="utf-8",
        )
        (en_dir / "Lesson01_0.1_Spatial_Frequency.md").write_text("# Lesson 01_0.1 | Prereq\n", encoding="utf-8")
        (en_dir / "Lesson01_Angular_Spectrum.md").write_text(
            "# Lesson 01 | Angular Spectrum\n\n![Vec](assets/topic_Lesson01_vec.svg)\n",
            encoding="utf-8",
        )
        errs, warns, summary = cn.check_notes_dir(en_dir, self.temp)
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])
        self.assertEqual(summary["planned_count"], 5)
        self.assertEqual(summary["card_count"], 2)
        self.assertEqual(summary["skipped_count"], 1)
        self.assertTrue((en_dir / "assets" / "topic_Lesson01_vec.svg").is_file())
        synced_bp = bp.read_text(encoding="utf-8")
        self.assertNotIn("(unsaved)", synced_bp)
        self.assertIn("[not archived]", synced_bp)

        # Decimal in English title (e.g. 0.5x) must not misparse as prerequisite 02_0.5
        m_dec = cn._CARD_FILE_RE.match("Lesson02_0.5x_Sampling")
        self.assertIsNotNone(m_dec)
        self.assertEqual(cn._normalize_card_id(m_dec.group(1)), "02")

        # Strict --expect-cards with English Lesson spec
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cn.main([str(en_dir), "--expect-cards", "Lesson 01, Lesson 2", "--json"])
        self.assertEqual(rc, 1)
        self.assertIn("Lesson 02 尚未落盘", buf.getvalue())

    def test_malformed_blueprint_warns_and_check_update_is_opt_in(self):
        bad_dir = self.root / "bad_bp_dir"
        bad_dir.mkdir()
        (bad_dir / "00_study_blueprint.md").write_text("# 00 | Empty Table\n\n| Step | Topic |\n|---|---|\n| A | B |\n", encoding="utf-8")
        (bad_dir / "Lesson01_Intro.md").write_text("# Intro\n", encoding="utf-8")
        errs, warns, _ = cn.check_notes_dir(bad_dir, self.temp)
        self.assertEqual(errs, [])
        self.assertTrue(any("未识别到有效计划课次行" in w for w in warns))

        with mock.patch.object(cn, "_notify_update") as notify, \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cn.main([str(bad_dir), "--temp-dir", str(self.temp)]), 0)
            notify.assert_not_called()
            self.assertEqual(cn.main([str(bad_dir), "--temp-dir", str(self.temp), "--check-update", "--json"]), 0)
            notify.assert_not_called()
            self.assertEqual(cn.main([str(bad_dir), "--temp-dir", str(self.temp), "--check-update"]), 0)
            notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
