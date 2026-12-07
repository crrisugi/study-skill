import atexit
import base64
import contextlib
import io
import os
import pathlib
import re
import runpy
import tempfile
import unittest
import warnings
import xml.etree.ElementTree as ET
from unittest import mock


def setUpModule():
    global ph, _mpl_temp, _env
    _mpl_temp = tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent)
    unittest.addModuleCleanup(_mpl_temp.cleanup)
    _env = mock.patch.dict(os.environ, {"MPLCONFIGDIR": _mpl_temp.name})
    _env.start()
    unittest.addModuleCleanup(_env.stop)
    import plot_helper
    ph = plot_helper
    assert not hasattr(ph, "_notify_update")


class PlotHelperTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.addCleanup(ph.plt.close, "all")
        for name in ("urllib.request.urlopen", "urllib.request.build_opener", "subprocess.Popen"):
            patcher = mock.patch(name, side_effect=AssertionError("external call forbidden"))
            patcher.start()
            self.addCleanup(patcher.stop)
        capture = contextlib.redirect_stderr(io.StringIO())
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def text_figure(self, text):
        fig, ax = ph.new_diagram()
        artist = ax.text(5, 2.4, text, ha="center")
        return fig, artist

    def test_svg_html_preview_utf8_and_outlines(self):
        fig, ax = ph.new_fig()
        ax.plot([0, 1], [0, 1])
        ax.set_title("中文标注 $x^2$")
        svg = self.root / "子目录/向量.svg"
        html = self.root / "子目录/向量.html"
        png = self.root / "预览/向量.png"
        result = ph.save_svg(fig, svg, html, png)
        self.assertEqual(ET.fromstring(result).tag, "{http://www.w3.org/2000/svg}svg")
        self.assertNotIn("<text", result)
        self.assertNotIn("<metadata", result)
        self.assertNotIn("<!--", result)
        self.assertEqual(svg.read_text(encoding="utf-8"), result + "\n")
        self.assertIn(result, html.read_text(encoding="utf-8"))
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertFalse(ph.plt.fignum_exists(fig.number))

    def test_fonttype_is_enforced_locally(self):
        fig, _ = self.text_figure("plain $x$")
        with ph.matplotlib.rc_context({"svg.fonttype": "none"}):
            result = ph.save_svg(fig)
            self.assertEqual(ph.plt.rcParams["svg.fonttype"], "none")
        self.assertNotIn("<text", result)
        self.assertIn("<path", result)

    def test_missing_primary_font_falls_back(self):
        fig, artist = self.text_figure("ABC $x$")
        artist.set_fontfamily(["StudyFontThatDoesNotExist", "DejaVu Sans"])
        self.assertIn("<path", ph.save_svg(fig))

    def test_empty_figure_and_zero_range(self):
        fig = ph.plt.figure()
        self.assertTrue(ph.save_svg(fig).startswith("<svg"))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            fig, ax = ph.new_diagram(xlim=(0, 0), ylim=(0, 0))
        ph.vec2d(ax, (0, 0), label="$0$")
        self.assertIn("<svg", ph.save_svg(fig))

    def test_nan_inf_lines_and_heatmaps(self):
        fig, axes = ph.new_subplots()
        axes[0].plot([0, 1, 2], [float("nan"), float("inf"), -float("inf")])
        image = ph.heatmap(axes[1], [[float("nan"), float("inf")], [-float("inf"), 0]], mask=True)
        self.assertTrue(ph.np.isfinite(image.get_array()).all())
        self.assertEqual(len(axes[1].patches), 4)
        self.assertIn("<svg", ph.save_svg(fig))

    def test_heatmap_zero_and_signed_ranges(self):
        for data in ([[0, 0]], [[-1, 2]], [[float("nan"), float("inf")]]):
            with self.subTest(data=data):
                fig, ax = ph.new_fig()
                image = ph.heatmap(ax, data)
                self.assertLess(image.norm.vmin, image.norm.vmax)
                self.assertIn("<svg", ph.save_svg(fig))

    def test_heatmap_uncentered_negative_ranges_and_contrast_text(self):
        fig, ax = ph.new_fig()
        image = ph.heatmap(ax, [[-10.0, -2.8, -1.0]], vcenter_zero=False)
        self.assertEqual(image.norm.vmin, -10.0)
        self.assertEqual(image.norm.vmax, -1.0)
        cell_colors = {t.get_text(): t.get_color() for t in ax.texts}
        # -10 maps to white lower bound (#FFFFFF) -> must use dark text (#0F172A), NOT invisible white!
        self.assertEqual(cell_colors["-10"], "#0F172A")
        # -2.8 maps to ~80% blue / 20% white mid-light tint -> WCAG contrast with #0F172A (~4.95:1) beats white (~3.62:1)
        self.assertEqual(cell_colors["-2.8"], "#0F172A")
        # -1 maps to dark blue upper bound (#2563EB) -> must use white text!
        self.assertEqual(cell_colors["-1"], "white")
        self.assertIn("<svg", ph.save_svg(fig))

        fig_const, ax_const = ph.new_fig()
        img_const = ph.heatmap(ax_const, [[-5.0, -5.0]], vcenter_zero=False)
        self.assertLess(img_const.norm.vmin, img_const.norm.vmax)
        self.assertIn("<svg", ph.save_svg(fig_const))

    def test_3d_vectors_and_note(self):
        fig, ax = ph.new_3d_fig()
        ph.vec3d_drop(ax, (1, 2, 3), "$v$")
        ph.vec3d_drop(ax, (0, 0, 0))
        note = ph.note_box(ax, "三维说明")
        self.assertIs(note.get_transform(), ax.transAxes)
        self.assertIn("<svg", ph.save_svg(fig))

    def test_polar_and_single_subplot(self):
        fig, ax = ph.new_fig(projection="polar")
        ax.plot([0, 1], [1, 2])
        self.assertIn("<svg", ph.save_svg(fig))
        fig, ax = ph.new_subplots(1, 1)
        self.assertEqual(ax.name, "rectilinear")
        self.assertIn("<svg", ph.save_svg(fig))

    def test_paired_math_is_preserved(self):
        for text in ("$ABC$", "$100$", "$2 + 3$", "$x$ 与 $y$", "$HOME$", "$ 2 + 3 $"):
            with self.subTest(text=text):
                fig, artist = self.text_figure(text)
                ph._check_texts_and_sanitize(fig)
                self.assertEqual(artist.get_text(), text)
                self.assertIn("<svg", ph.save_svg(fig))

    def test_escaped_dollars_remain_ascii_without_missing_glyphs(self):
        text = r"\$HOME / \$100 with $x$"
        fig, artist = self.text_figure(text)
        artist.set_fontfamily("DejaVu Sans")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = ph.save_svg(fig)
        self.assertEqual(artist.get_text(), text)
        self.assertNotIn("＄", artist.get_text())
        self.assertFalse(any("Glyph" in str(w.message) and "missing" in str(w.message) for w in caught))
        self.assertIn("<svg", result)

    def test_literal_dollar_repair_does_not_consume_math_openers(self):
        for text, expected in (("$2 + 3$，价格 $100", r"$2 + 3$，价格 \$100"),
                               ("$HOME 与 $x$", r"\$HOME 与 $x$"),
                               ("$x$ and $HOME", r"$x$ and \$HOME"),
                               ("$HOME before $x$", r"\$HOME before $x$"),
                               ("$2 + 3 $ and $100", r"$2 + 3 $ and \$100"),
                               ("$2 + 3$kg and $100", r"$2 + 3$kg and \$100"),
                               ("cost $100", r"cost \$100"),
                               ("$100 和 $x$", r"\$100 和 $x$")):
            with self.subTest(text=text):
                fig, artist = self.text_figure(text)
                ph._check_texts_and_sanitize(fig)
                self.assertEqual(artist.get_text(), expected)
                self.assertIn("<svg", ph.save_svg(fig))

    def test_invalid_math_and_bare_subscripts_close_figure(self):
        for text in ("$x", "$x\ny$", "$中文$", r"$\begin{matrix}x\end{matrix}$", "N₂", "10⁻⁸"):
            with self.subTest(text=text):
                fig, _ = self.text_figure(text)
                with self.assertRaises(ValueError):
                    ph.save_svg(fig)
                self.assertFalse(ph.plt.fignum_exists(fig.number))

    def test_math_weight_is_normalized_but_literal_weight_stays(self):
        for text, expected in (("$x$", "normal"), (r"\$100", "bold"), ("中文", "bold")):
            with self.subTest(text=text):
                fig, artist = self.text_figure(text)
                artist.set_fontweight("bold")
                ph._check_texts_and_sanitize(fig)
                self.assertEqual(artist.get_fontweight(), expected)

    def test_draw_failure_closes_figure(self):
        fig, _ = ph.new_fig()
        with mock.patch.object(fig.canvas, "draw", side_effect=RuntimeError("draw failed")):
            with self.assertRaises(RuntimeError):
                ph.save_svg(fig)
        self.assertFalse(ph.plt.fignum_exists(fig.number))

    def test_invalid_mathtext_closes_figure(self):
        fig, _ = self.text_figure(r"$\nonexistentcommand{x}$")
        with self.assertRaises(ValueError):
            ph.save_svg(fig)
        self.assertFalse(ph.plt.fignum_exists(fig.number))

    def test_savefig_failure_closes_figure_and_keeps_existing_files(self):
        for preview in (False, True):
            with self.subTest(preview=preview):
                fig, _ = self.text_figure("text")
                svg = self.root / "old.svg"
                svg.write_text("original", encoding="utf-8")
                with mock.patch.object(fig, "savefig", side_effect=OSError("disk full")):
                    with self.assertRaises(OSError):
                        ph.save_svg(fig, svg, preview_png=self.root / "a.png" if preview else None)
                self.assertFalse(ph.plt.fignum_exists(fig.number))
                self.assertEqual(svg.read_text(encoding="utf-8"), "original")

    def test_output_directory_error_closes_figure(self):
        blocker = self.root / "file"
        blocker.write_bytes(b"not a directory")
        fig, _ = ph.new_fig()
        with self.assertRaises(OSError):
            ph.save_svg(fig, preview_png=blocker / "a.png")
        self.assertFalse(ph.plt.fignum_exists(fig.number))

    def test_nan_break_is_not_interpolated(self):
        fig, ax = ph.new_fig()
        ax.plot([0, float("nan"), 1], [0, float("nan"), 1])
        fig.canvas.draw()
        points = ph._sample_lines_display(ax)
        self.assertEqual(points.shape, (2, 2))
        ph.np.testing.assert_allclose(points, ax.transData.transform([[0, 0], [1, 1]]))

    def test_marker_only_plot_has_no_phantom_segments(self):
        fig, ax = ph.new_fig()
        ax.plot([0, 1], [0, 1], linestyle="None", marker="o")
        fig.canvas.draw()
        self.assertEqual(ph._sample_lines_display(ax).shape, (2, 2))

    def test_line_sampling_honors_artist_transform(self):
        fig, ax = ph.new_fig()
        ax.set_xlim(100, 200)
        ax.set_ylim(100, 200)
        line, = ax.plot([0, 1], [0, 1], transform=ax.transAxes)
        fig.canvas.draw()
        points = ph._sample_lines_display(ax)
        ph.np.testing.assert_allclose(points[:2], line.get_transform().transform([[0, 0], [1, 1]]))

    def test_masked_scatter_offsets_are_excluded(self):
        fig, ax = ph.new_fig()
        ax.scatter([0, 1], ph.np.ma.array([0, 1], mask=[False, True]))
        fig.canvas.draw()
        points = ph._collect_scatter_display(ax)
        self.assertEqual(points.shape, (1, 2))
        ph.np.testing.assert_allclose(points, ax.transData.transform([[0, 0]]))

    def test_chinese_annotations_do_not_overlap(self):
        fig, ax = ph.new_fig(figsize=(8, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.plot([0, 10], [2, 2])
        first = ph.label_point(ax, (4, 5), "中文标注甲")
        second = ph.label_point(ax, (4.2, 5), "中文标注乙")
        ph.note_box(ax, "中文说明框")
        fig.canvas.draw()
        ph._resolve_auto_notes(fig)
        ph._resolve_auto_annotations(fig)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        a = ph._text_bbox_px(first, renderer)
        b = ph._text_bbox_px(second, renderer)
        self.assertEqual(ph._rect_overlap_area((a.x0, a.y0, a.x1, a.y1), (b.x0, b.y0, b.x1, b.y1)), 0)
        self.assertFalse(any("文字重叠" in issue for issue in ph._audit_figure(fig)))
        self.assertIn("<svg", ph.save_svg(fig))

    def test_flow_arrows_fixed_boxes_and_explicit_offset(self):
        fig, ax = ph.new_diagram()
        first = ph.draw_box(ax, (2, 2), "$x$", size=(2, 1))
        second = ph.draw_box(ax, (7, 2), "结果")
        arrow = ph.flow_arrow(ax, first, second, label="映射")
        ann = ph.label_point(ax, (5, 4), "显式位置", offset=(10, 5), dot=False)
        self.assertEqual(ann.get_position(), (10, 5))
        self.assertIsNotNone(arrow)
        self.assertIn("<svg", ph.save_svg(fig))

    def test_legend_avoidance_and_legend_overlap_audit(self):
        fig_ok, ax_ok = ph.new_fig()
        ax_ok.plot([0, 1, 2, 3], [0.2, 0.3, 0.5, 0.9], label="曲线甲")
        ax_ok.legend(loc="upper left")
        ph.note_box(ax_ok, "空角说明", loc="auto")
        ph.label_point(ax_ok, (1.5, 0.4), "关键点")
        ok_buf = io.StringIO()
        with contextlib.redirect_stderr(ok_buf):
            ph.save_svg(fig_ok)
        self.assertNotIn("[plot_helper 自检提示]", ok_buf.getvalue())

        fig_bad, ax_bad = ph.new_fig()
        ax_bad.plot([0, 1, 2], [0.0, 0.5, 1.0], label="压线图例")
        ax_bad.legend(loc="center")
        ax_bad.text(0.5, 0.5, "重叠文字", transform=ax_bad.transAxes, ha="center", va="center")
        bad_buf = io.StringIO()
        with contextlib.redirect_stderr(bad_buf):
            ph.save_svg(fig_bad)
        self.assertIn("图例框", bad_buf.getvalue())

    def test_draw_box_rejects_pmatrix_and_detects_overflow_and_piercing(self):
        for bad_txt in (r"$\begin{pmatrix} a & b \\ c & d \end{pmatrix}$", r"$\text{中文}$"):
            with self.subTest(bad_txt=bad_txt):
                fig_bad, ax_bad = ph.new_diagram()
                ph.draw_box(ax_bad, (5.0, 2.4), bad_txt)
                with self.assertRaises(ValueError):
                    ph.save_svg(fig_bad)
                self.assertFalse(ph.plt.fignum_exists(fig_bad.number))

        fig_ov, ax_ov = ph.new_diagram()
        ph.draw_box(
            ax_ov,
            (5.0, 2.4),
            r"过长公式 $\frac{\partial E_x}{\partial z} + \frac{\partial H_y}{\partial x}$",
            size=(0.6, 0.3),
        )
        ov_buf = io.StringIO()
        with contextlib.redirect_stderr(ov_buf):
            ph.save_svg(fig_ov)
        self.assertIn("撑出固定框体", ov_buf.getvalue())

        fig_pierce, ax_pierce = ph.new_diagram()
        bp1 = ph.draw_box(ax_pierce, (1.8, 2.4), "起点")
        ph.draw_box(ax_pierce, (5.0, 2.4), "中间阻挡框")
        bp2 = ph.draw_box(ax_pierce, (8.2, 2.4), "终点")
        ph.flow_arrow(ax_pierce, bp1, bp2)
        pr_buf = io.StringIO()
        with contextlib.redirect_stderr(pr_buf):
            ph.save_svg(fig_pierce)
        self.assertIn("穿过框体", pr_buf.getvalue())

    def test_wrap_raster_bytes_and_escaped_filename(self):
        src = self.root / "中文&图.png"
        data = b"\x89PNG\r\n\x1a\n\x00\xff"
        src.write_bytes(data)
        dst = self.root / "网页/图片.html"
        ph.wrap_image_html(src, dst)
        text = dst.read_text(encoding="utf-8")
        self.assertIn("alt=\"中文&amp;图\"", text)
        payload = re.search(r"base64,([^\"]+)", text).group(1)
        self.assertEqual(base64.b64decode(payload), data)
        self.assertIn('charset="utf-8"', text)
        self.assertIn("background:#f8fafc", text)

    def test_wrap_svg_is_inert_image_and_preserves_source_encoding(self):
        for encoding in ("utf-8-sig", "utf-16"):
            with self.subTest(encoding=encoding):
                src = self.root / "原图.svg"
                src.write_text(f'<?xml version="1.0" encoding="{encoding.replace("-sig", "")}"?>'
                               '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">'
                               '<script>alert(1)</script><text>中文</text></svg>', encoding=encoding)
                dst = self.root / "svg.html"
                ph.wrap_image_html(src, dst)
                text = dst.read_text(encoding="utf-8")
                self.assertNotIn("<script", text)
                self.assertNotIn("onload=", text)
                self.assertIn("data:image/svg+xml;base64,", text)
                self.assertEqual(base64.b64decode(re.search(r"base64,([^\"]+)", text).group(1)), src.read_bytes())

    def test_wrap_missing_or_empty_image_does_not_create_html(self):
        src = self.root / "image.png"
        dst = self.root / "out.html"
        for empty in (False, True):
            if empty:
                src.write_bytes(b"")
            with self.assertRaises(FileNotFoundError):
                ph.wrap_image_html(src, dst)
            self.assertFalse(dst.exists())

    def test_wrap_cli_uses_same_offline_path_without_atexit_hook(self):
        src = self.root / "图.png"
        src.write_bytes(b"png")
        dst = self.root / "图.html"
        with mock.patch("sys.argv", ["plot_helper.py", "--wrap-html", str(src), str(dst)]), \
                mock.patch.object(atexit, "register") as reg, contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(ph.__file__, run_name="__main__")
        reg.assert_not_called()
        self.assertIn("data:image/png;base64,", dst.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
