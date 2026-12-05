"""study 与 study-feedback 双技能静态门禁、防耦合红线、隐私零残留与绘图库冒烟自检脚本

用法：
  uv run scripts/lint_study.py
  uv run scripts/lint_study.py --dist-check
"""
from __future__ import annotations
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
STUDY_DIR = pathlib.Path(os.environ.get("STUDY_DIR") or (REPO_ROOT / "skills" / "study"))
FEEDBACK_DIR = REPO_ROOT / "skills" / "study-feedback"
STUDY_MD = STUDY_DIR / "SKILL.md"
STUDY_VERSION = STUDY_DIR / "VERSION"
FEEDBACK_MD = FEEDBACK_DIR / "SKILL.md"
REFS_DIR = STUDY_DIR / "references"
WORKFLOWS_DIR = STUDY_DIR / "workflows"
SCRIPTS_DIR = STUDY_DIR / "scripts"
PLOT_HELPER = SCRIPTS_DIR / "plot_helper.py"
CHECK_NOTES = SCRIPTS_DIR / "check_notes.py"
CHECK_UPDATE = SCRIPTS_DIR / "check_update.py"
SUBMIT_FEEDBACK = FEEDBACK_DIR / "scripts" / "submit_feedback.py"
STUDY_MAX_LINES = 200
STUDY_MAX_CHARS = 12500
SEMVER_RE = re.compile(r"^[vV]?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")

ALLOWED_SLASH_TOKENS = {"study", "study-feedback", "tmp", "home", "users", "usr", "etc", "var", "dev", "bin"}
SLASH_CMD_RE = re.compile(r"(?<![A-Za-z0-9_.:/<>\\~-])/(?P<cmd>[a-z][a-z0-9_-]{2,})(?![A-Za-z0-9_-])")
EXT_SKILL_RE = re.compile(r"(?<![A-Za-z0-9_-])([a-zA-Z0-9_-]+[-_]skill)(?![A-Za-z0-9_-])", re.I)
COUPLED_TOOL_RE = re.compile(r"(?<![A-Za-z0-9_])(?:ask_question|write_file|AskUserQuestion|request_user_input)(?![A-Za-z0-9_])")
CI_DEFAULT_USERS = {"runner", "ubuntu", "root", "admin", "administrator", "codespace", "git", "user", "default"}


def find_external_skill_mention(raw_text: str) -> str | None:
    cleaned = re.sub(r"\]\(https?://[^)\s]+\)", "]()", raw_text)
    cleaned = re.sub(r"https?://[^\s)>\]\"'`]+", "", cleaned)
    for m in SLASH_CMD_RE.finditer(cleaned):
        cmd = m.group("cmd")
        if cmd.lower() not in ALLOWED_SLASH_TOKENS:
            return f"/{cmd}"
    for m in EXT_SKILL_RE.finditer(cleaned):
        tok = m.group(1)
        if tok.lower() not in {"study-skill", "study_skill"}:
            return tok
    extra = [s.strip() for s in os.environ.get("EXTRA_FORBIDDEN_SKILLS", "").split(",") if s.strip()]
    if extra:
        extra_re = re.compile(r"(?<![A-Za-z0-9_/-])(?:" + "|".join(re.escape(s) for s in extra) + r")(?![A-Za-z0-9_-])")
        if m := extra_re.search(cleaned):
            return m.group(0)
    return None


def check_docs_and_assets() -> list[str]:
    errs: list[str] = []
    if not STUDY_DIR.exists() or not STUDY_MD.exists():
        return [f"未找到同级 study 技能目录（可通过 STUDY_DIR 环境变量指定）: {STUDY_DIR}"]

    study_raw = STUDY_MD.read_text(encoding="utf-8")
    study_lines = study_raw.splitlines()
    study_chars = sum(len(line) for line in study_lines)
    if len(study_lines) > STUDY_MAX_LINES:
        errs.append(f"study/SKILL.md 行数超限: {len(study_lines)} > {STUDY_MAX_LINES}")
    if study_chars > STUDY_MAX_CHARS:
        errs.append(f"study/SKILL.md 总字数超限: {study_chars} > {STUDY_MAX_CHARS}")

    fb_lines = FEEDBACK_MD.read_text(encoding="utf-8").splitlines()
    if len(fb_lines) > 85:
        errs.append(f"study-feedback/SKILL.md 行数超限: {len(fb_lines)} > 85")

    disk_refs = {p.name for p in REFS_DIR.glob("*.md")} if REFS_DIR.exists() else set()
    linked_refs = set(re.findall(r"\(references/([a-zA-Z0-9_-]+\.md)\)", study_raw))
    if disk_refs or linked_refs:
        errs.append(f"references/ 已裁撤归位，不应残留表征子文件或链接: disk={sorted(disk_refs)}, linked={sorted(linked_refs)}")

    disk_wfs = {p.name for p in WORKFLOWS_DIR.glob("*.md")} if WORKFLOWS_DIR.exists() else set()
    linked_wfs = set(re.findall(r"\(workflows/([a-zA-Z0-9_-]+\.md)\)", study_raw))
    if disk_wfs != linked_wfs:
        missing_wfs = sorted(linked_wfs - disk_wfs)
        unregistered_wfs = sorted(disk_wfs - linked_wfs)
        if missing_wfs:
            errs.append(f"SKILL.md 流程链接存在断链文件: {missing_wfs}")
        if unregistered_wfs:
            errs.append(f"workflows/ 存在未注册到 SKILL.md 的孤儿文件: {unregistered_wfs}")
    for wf in sorted(WORKFLOWS_DIR.glob("*.md")) if WORKFLOWS_DIR.exists() else []:
        wn = len(wf.read_text(encoding="utf-8").splitlines())
        if wn > 80:
            errs.append(f"workflows/{wf.name} 行数超限: {wn} > 80")

    for req_asset in (PLOT_HELPER, CHECK_NOTES, CHECK_UPDATE, SCRIPTS_DIR / "pyproject.toml", SCRIPTS_DIR / "uv.lock"):
        if not req_asset.exists():
            errs.append(f"缺失 study/scripts 核心运行资产: {req_asset.name}")
    if (SCRIPTS_DIR / "check_svg.py").exists():
        errs.append("check_svg.py 已裁撤归位，不应残留在 study/scripts/")
    if not SUBMIT_FEEDBACK.exists():
        errs.append(f"缺失 study-feedback/scripts 核心运行资产: {SUBMIT_FEEDBACK.name}")

    if not STUDY_VERSION.exists():
        errs.append("缺失 study/VERSION 版本号文件")
    else:
        study_ver = STUDY_VERSION.read_text(encoding="utf-8").strip()
        if not SEMVER_RE.match(study_ver):
            errs.append(f"study/VERSION 非法 semver 格式: {study_ver!r}")
        elif REPO_ROOT and (REPO_ROOT / "VERSION").exists():
            root_ver = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
            if root_ver != study_ver:
                errs.append(f"仓库根目录 VERSION ({root_ver}) 与 study/VERSION ({study_ver}) 不一致")

    study_gitignore = STUDY_DIR / ".gitignore"
    if not study_gitignore.exists() or "local_config.json" not in study_gitignore.read_text(encoding="utf-8"):
        errs.append("study/.gitignore 必须包含 local_config.json 隐私隔离项")

    fb_gitignore = FEEDBACK_DIR / ".gitignore"
    if not fb_gitignore.exists() or "local_config.json" not in fb_gitignore.read_text(encoding="utf-8"):
        errs.append("study-feedback/.gitignore 必须包含 local_config.json 隐私隔离项")

    wf_files = sorted(WORKFLOWS_DIR.glob("*.md")) if WORKFLOWS_DIR.exists() else []
    base_dir = REPO_ROOT or STUDY_DIR.parent
    spec_docs = [STUDY_MD, FEEDBACK_MD, *wf_files]
    for doc in spec_docs:
        raw_doc = doc.read_text(encoding="utf-8")
        rel = doc.relative_to(base_dir)
        if ext_sk := find_external_skill_mention(raw_doc):
            errs.append(f"{rel} 违规点名外部技能或命令: {ext_sk}")
        if m_tl := COUPLED_TOOL_RE.search(raw_doc):
            errs.append(f"{rel} 违规写死特定宿主私有工具名: {m_tl.group(0)}")

    raw_user = os.environ.get("USERNAME") or os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    username = "" if raw_user.lower() in CI_DEFAULT_USERS else raw_user
    skip_dirs = {".git", ".venv", "__pycache__", "node_modules", "evals"}
    text_exts = {".md", ".py", ".toml", ".lock", ".json", ".yml", ".yaml", ".txt", ".gitignore", ".gitattributes"}
    public_files: list[pathlib.Path] = []
    for p in sorted(REPO_ROOT.rglob("*")):
        if not p.is_file() or any(part in skip_dirs for part in p.parts):
            continue
        if p.name == "local_config.json" or p.suffix in {".pyc", ".pyo"}:
            continue
        if p.suffix.lower() in text_exts or p.name in {"VERSION", "LICENSE", ".gitignore", ".gitattributes"}:
            public_files.append(p)

    priv_re = re.compile(
        r"(?:[A-Za-z]:(?:[/\\]|\\\\)(?:Users|DESKTOP)(?:[/\\]|\\\\)|/(?:Users|home)/[^/\s\"'`<>|]+)",
        re.I,
    )
    user_re = None
    if username and len(username) >= 2:
        if username.isascii() and len(username) < 4:
            user_re = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(username) + r"(?![A-Za-z0-9_])")
        else:
            user_re = re.compile(re.escape(username))
    for pf in public_files:
        try:
            raw = pf.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if (user_re and user_re.search(raw)) or priv_re.search(raw):
            errs.append(f"公开文件含本地私人路径或用户名残留: {pf.relative_to(base_dir)}")

    return errs


def check_dist_isolation(scan_root: pathlib.Path | None = None) -> list[str]:
    errs: list[str] = []
    targets = [scan_root] if scan_root else ([REPO_ROOT] if REPO_ROOT else [STUDY_DIR, FEEDBACK_DIR])
    base = scan_root or REPO_ROOT or STUDY_DIR.parent
    for root in targets:
        if not root or not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if ".git" in p.parts:
                continue
            if p.name in {"local_config.json", ".venv", "__pycache__", "evals"} or p.suffix in {".pyc", ".pyo"} or "golden_cases" in p.name:
                errs.append(f"发版目录残留本地私有文件或缓存产物: {p.relative_to(base)}")
    if scan_root or REPO_ROOT:
        repo = scan_root or REPO_ROOT
        for req in ("README.md", "LICENSE", ".gitignore", ".gitattributes"):
            if not (repo / req).exists():
                errs.append(f"开源合仓根目录缺失工程文件: {req}")
    return errs


def smoke_test_plot() -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        test_py = pathlib.Path(tmp) / "smoke.py"
        out_svg = pathlib.Path(tmp) / "out.svg"
        out_html = pathlib.Path(tmp) / "out.html"
        out_png = pathlib.Path(tmp) / "out.png"
        test_py.write_text(
            "import contextlib, io, pathlib, numpy as np, plot_helper as ph\n"
            "buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(buf):\n"
            "    fig, axes = ph.new_subplots(1, 2)\n"
            "    assert fig.get_size_inches()[0] >= 8.5\n"
            "    axes[0].plot([0, 1, 2, 3], [1.0, 0.75, 0.4, 0.2])\n"
            "    ph.vec2d(axes[0], (2.0, 1.5), label='v')\n"
            "    assert axes[0].get_xlim()[1] > 2.0 and axes[0].get_ylim()[1] > 1.5\n"
            "    ph.note_box(axes[0], '说明', loc='auto')\n"
            "    ph.label_point(axes[0], (1.0, 0.75), r'点 $P_1$')\n"
            "    ph.heatmap(axes[1], [[1.0, -np.inf], [-0.5, 0.0]])\n"
            f"    s1 = ph.save_svg(fig, {out_svg.as_posix()!r}, html_path={out_html.as_posix()!r}, preview_png={out_png.as_posix()!r})\n"
            "assert '[plot_helper 自检提示]' not in buf.getvalue(), buf.getvalue()\n"
            "assert '<path' in s1 and '<text' not in s1 and len(s1.encode('utf-8')) < 65000\n"
            f"assert '<svg' in pathlib.Path({out_html.as_posix()!r}).read_text(encoding='utf-8')\n"
            f"assert pathlib.Path({out_png.as_posix()!r}).stat().st_size > 1000\n"
            "fig_neg, ax_neg = ph.new_fig()\n"
            "im_neg = ph.heatmap(ax_neg, [[-10.0, -5.0, -1.0]], vcenter_zero=False)\n"
            "assert im_neg.norm.vmin == -10.0 and im_neg.norm.vmax == -1.0\n"
            "neg_colors = {t.get_text(): t.get_color() for t in ax_neg.texts}\n"
            "assert neg_colors['-10'] == '#0F172A' and neg_colors['-1'] == 'white', neg_colors\n"
            "ph.save_svg(fig_neg)\n"
            "fig_b, ax_b = ph.new_fig()\n"
            "tt = ax_b.set_title('系数 $a_1$', weight='bold')\n"
            "ph.save_svg(fig_b)\n"
            "assert tt.get_fontweight() == 'normal'\n"
            "try:\n"
            "    fig_u, ax_u = ph.new_fig()\n"
            "    ax_u.text(0.5, 0.5, 'N₂')\n"
            "    ph.save_svg(fig_u)\n"
            "    raise AssertionError('未拦截裸 Unicode 下标')\n"
            "except ValueError:\n"
            "    pass\n"
            "dbuf = io.StringIO()\n"
            "with contextlib.redirect_stderr(dbuf):\n"
            "    fig_d, ax_d = ph.new_fig()\n"
            "    ax_d.text(0.5, 0.5, '重甲')\n"
            "    ax_d.text(0.51, 0.51, '重乙')\n"
            "    ph.save_svg(fig_d)\n"
            "assert '文字重叠' in dbuf.getvalue(), dbuf.getvalue()\n"
            "fig3, ax3 = ph.new_3d_fig()\n"
            "ph.vec3d_drop(ax3, (3, 0, 4), label='k')\n"
            "y0, y1 = ax3.get_ylim3d()\n"
            "assert (y1 - y0) > 1.0\n"
            "s2 = ph.save_svg(fig3)\n"
            "assert '<svg' in s2\n"
            "fig_l, ax_l = ph.new_fig()\n"
            "ax_l.plot([0, 1, 2, 3], [0.2, 0.3, 0.5, 0.9], label='曲线甲')\n"
            "ax_l.legend(loc='upper left')\n"
            "ph.note_box(ax_l, '空角说明', loc='auto')\n"
            "ph.label_point(ax_l, (1.5, 0.4), '关键点')\n"
            "lbuf = io.StringIO()\n"
            "with contextlib.redirect_stderr(lbuf):\n"
            "    ph.save_svg(fig_l)\n"
            "assert '[plot_helper 自检提示]' not in lbuf.getvalue(), lbuf.getvalue()\n"
            "fig_lb, ax_lb = ph.new_fig()\n"
            "ax_lb.plot([0, 1, 2], [0.0, 0.5, 1.0], label='压线图例')\n"
            "ax_lb.legend(loc='center')\n"
            "ax_lb.text(0.5, 0.5, '重叠文字', transform=ax_lb.transAxes, ha='center', va='center')\n"
            "lbbuf = io.StringIO()\n"
            "with contextlib.redirect_stderr(lbbuf):\n"
            "    ph.save_svg(fig_lb)\n"
            "assert '图例框' in lbbuf.getvalue(), lbbuf.getvalue()\n"
            "fig_dg, ax_dg = ph.new_diagram()\n"
            "b1 = ph.draw_box(ax_dg, (2.5, 2.4), '纵向消元\\n' + r'$\\frac{\\partial E_x}{\\partial z}$')\n"
            "b2 = ph.draw_box(ax_dg, (7.5, 2.4), r'块矩阵 $\\mathbf{A}^\\top$ 与 $\\mathcal{F}_k[\\mathcal{E}]$', size=(2.9, 1.1), color=ph.COLORS['green'])\n"
            "ph.flow_arrow(ax_dg, b1, b2, label=r'消去 $E_z$')\n"
            "dg_buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(dg_buf):\n"
            "    s_dg = ph.save_svg(fig_dg)\n"
            "assert '[plot_helper 自检提示]' not in dg_buf.getvalue(), dg_buf.getvalue()\n"
            "assert '<svg' in s_dg and '#f8fafc' in s_dg.lower()\n"
            "for bad_txt in (r'$\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}$', r'$\\text{中文}$'):\n"
            "    try:\n"
            "        fig_bad, ax_bad = ph.new_diagram()\n"
            "        ph.draw_box(ax_bad, (5.0, 2.4), bad_txt)\n"
            "        ph.save_svg(fig_bad)\n"
            "        raise AssertionError(f'未拦截非法图内文本: {bad_txt}')\n"
            "    except ValueError:\n"
            "        pass\n"
            "fig_mc, ax_mc = ph.new_diagram()\n"
            "for idx, col in enumerate((ph.COLORS['blue'], ph.COLORS['red'], ph.COLORS['green'], ph.COLORS['orange'], '#7C3AED')):\n"
            "    ph.draw_box(ax_mc, (1.0 + idx * 2.0, 2.4), f'阶段{idx}', color=col)\n"
            "mc_buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(mc_buf):\n"
            "    ph.save_svg(fig_mc)\n"
            "assert '[plot_helper 自检提示]' not in mc_buf.getvalue(), mc_buf.getvalue()\n"
            "fig_ov, ax_ov = ph.new_diagram()\n"
            "ph.draw_box(ax_ov, (5.0, 2.4), r'过长公式 $\\frac{\\partial E_x}{\\partial z} + \\frac{\\partial H_y}{\\partial x}$', size=(0.6, 0.3))\n"
            "ov_buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(ov_buf):\n"
            "    ph.save_svg(fig_ov)\n"
            "assert '撑出固定框体' in ov_buf.getvalue(), ov_buf.getvalue()\n"
            "fig_dl, ax_dl = ph.new_diagram()\n"
            "ph.draw_box(ax_dl, (3.0, 2.4), '读取 $HOME 与 $PATH')\n"
            "ph.draw_box(ax_dl, (7.2, 2.4), r'金额 \\$100 与公式 $a_1$')\n"
            "ax_dl.set_title(r'固定 $I_0/I_{\\mathrm{th}} = 1.15$：提高阶数 $K$ 不缩小 $a_{\\mathrm{th}}$')\n"
            "ax_dl.text(5.0, 0.8, '目标 $25\\\\,\\\\mathrm{nm}$ ($I_0/I_{\\\\mathrm{th}}\\\\approx 1.005$)\\n$\\\\pm 1\\\\%$ 抖动 $\\\\Rightarrow$ 跳至 $43\\\\,\\\\mathrm{nm}$', ha='center')\n"
            "ax_dl.text(5.0, 4.1, r'预算 $100，满足 $I_0/I_{\\mathrm{th}} = 1.15$', ha='center')\n"
            "dl_buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(dl_buf):\n"
            "    s_dl = ph.save_svg(fig_dl)\n"
            "assert '[plot_helper 自检提示]' not in dl_buf.getvalue() and 'I_{\\\\mathrm{th}}' not in s_dl, dl_buf.getvalue()\n"
            "try:\n"
            "    fig_odd, ax_odd = ph.new_fig()\n"
            "    ax_odd.set_title(r'未闭合公式 $I_0/I_{\\mathrm{th}} = 1.15')\n"
            "    ph.save_svg(fig_odd)\n"
            "    raise AssertionError('未拦截单侧未闭合 $ 符号')\n"
            "except ValueError:\n"
            "    pass\n"
            "fig_pierce, ax_pierce = ph.new_diagram()\n"
            "bp1 = ph.draw_box(ax_pierce, (1.8, 2.4), '起点')\n"
            "bp_mid = ph.draw_box(ax_pierce, (5.0, 2.4), '中间阻挡框')\n"
            "bp2 = ph.draw_box(ax_pierce, (8.2, 2.4), '终点')\n"
            "ph.flow_arrow(ax_pierce, bp1, bp2)\n"
            "pr_buf = io.StringIO()\n"
            "with contextlib.redirect_stderr(pr_buf):\n"
            "    ph.save_svg(fig_pierce)\n"
            "assert '穿过框体' in pr_buf.getvalue(), pr_buf.getvalue()\n"
            f"wrap_html = pathlib.Path({(pathlib.Path(tmp) / 'wrapped.html').as_posix()!r})\n"
            f"ph.wrap_image_html({out_png.as_posix()!r}, wrap_html)\n"
            "w_txt = wrap_html.read_text(encoding='utf-8')\n"
            "assert 'data:image/png;base64,' in w_txt and 'background:transparent' in w_txt\n",
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["STUDY_NO_UPDATE_CHECK"] = "1"
        if not (SCRIPTS_DIR / ".venv").exists():
            env["UV_PROJECT_ENVIRONMENT"] = str(pathlib.Path(tmp) / "venv")
        try:
            proc = subprocess.run(
                ["uv", "run", "--project", str(SCRIPTS_DIR), str(test_py)],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except FileNotFoundError:
            return ["未检测到 uv 命令，请先安装 uv: https://docs.astral.sh/uv/"]
        except subprocess.TimeoutExpired:
            return ["plot_helper 冒烟测试超时 (>120s)"]
        if proc.returncode != 0:
            return [f"plot_helper 冒烟测试失败:\n{proc.stderr or proc.stdout}"]
    return []


def _load_module(mod_name: str, file_path: pathlib.Path):
    import importlib.util

    prev_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(mod_name, file_path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_dont_write


def smoke_test_check_notes() -> list[str]:
    if not CHECK_NOTES.exists():
        return []
    mod = _load_module("study_check_notes_test", CHECK_NOTES)
    if mod is None:
        return ["无法加载 check_notes.py 进行离线自检"]

    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            assets = root / "assets"
            assets.mkdir()
            valid_svg = '<svg viewBox="0 0 100 60"><rect x="0" y="0" width="100" height="60" fill="#f4f6f8"/></svg>'
            (assets / "卡01_示例.svg").write_text(valid_svg, encoding="utf-8")
            (assets / "卡01_原图.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            (assets / "孤儿图.svg").write_text(valid_svg, encoding="utf-8")
            (assets / "孤儿原图.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            (root / "00_伴学脉络蓝图.md").write_text(
                "| 顺序 | 主题 | 说明 |\n| :--- | :--- | :--- |\n| 卡 01 | 示例一（第 3.2 节） | 测 |\n| 卡 02 | 示例二 | 测 |\n",
                encoding="utf-8",
            )
            good_card = root / "卡01_示例.md"
            good_card.write_text(
                "# 卡 01｜示例（原位置：第 3.2 节）\n\n算例阶乘 `5!`、高亮 $\\textcolor{red}{x}$ 与推导 $n! = n(n-1)!$，对应 Eq. (3)！\n\n"
                "![图注](assets/卡01_示例.svg)\n![原图](assets/卡01_原图.png)\n\n"
                "```html\n<agent-embed src=\"demo.html\"></agent-embed>\n```\n",
                encoding="utf-8",
            )
            errs_good, refs_good = mod.check_note_file(good_card)
            assert errs_good == [] and len(refs_good) == 2, errs_good

            bad_card = root / "卡99_脏稿.md"
            bad_card.write_text(
                '<agent-embed src="bad.html"></agent-embed>\n'
                "![坏图1](D:/abs/bad.svg)\n"
                "![坏图2](assets/不存在.svg)\n",
                encoding="utf-8",
            )
            errs_bad, _ = mod.check_note_file(bad_card)
            assert len(errs_bad) >= 3, errs_bad
            bad_card.unlink()

            indent_bad = root / "卡98_缩进公式.md"
            indent_bad.write_text(
                "1. **步骤**：\n   - 子项：\n\n$$\na = b\n$$\n\n     这里有公式 $x$。\n",
                encoding="utf-8",
            )
            errs_indent, _ = mod.check_note_file(indent_bad)
            assert any("缩进代码块" in e for e in errs_indent), errs_indent
            assert mod._find_indented_math_lines("$$\na = b\n$$\n     续行 $x$\n") == [(4, 5)]
            assert mod._find_indented_math_lines("正常段落。\n\n    $$\n    a = b\n    $$\n") == [(3, 4), (5, 4)]
            indent_bad.unlink()

            indent_ok = root / "卡97_合法公式.md"
            indent_ok.write_text(
                "$$\n    \\begin{aligned}\n    a &= b + $c$\n    \\end{aligned}\n$$\n\n"
                "```markdown\n    code $x$\n```\n\n"
                "1. a\n   - b\n\n     c $x$\n",
                encoding="utf-8",
            )
            errs_indent_ok, _ = mod.check_note_file(indent_ok)
            assert errs_indent_ok == [], errs_indent_ok
            indent_ok.unlink()

            d_errs, d_warns, d_sum = mod.check_notes_dir(root)
            assert d_errs == [] and d_sum["card_count"] == 1
            assert any("孤儿图.svg" in w for w in d_warns)
            assert any("孤儿原图.png" in w for w in d_warns)
            assert any("卡 02" in w for w in d_warns)

            std_dir = pathlib.Path(tmp) / "std_prereq"
            std_dir.mkdir()
            (std_dir / "00_伴学脉络蓝图.md").write_text(
                "| 顺序 | 主题 | 说明 |\n| :--- | :--- | :--- |\n"
                "| 卡 01_0.1 | 先修零 | 测 |\n"
                "| 卡 01 | 首卡 | 测 |\n"
                "| 卡 02_0.1 | 先修一 | 测 |\n"
                "| 卡 02_0.2 | 先修二 | 测 |\n"
                "| 卡 02（核心） | 目标卡 | 测 |\n"
                "| 卡 03.1 | 子卡一 | 测 |\n"
                "| 卡 10 | 十号卡 | 测 |\n",
                encoding="utf-8",
            )
            planned_std = mod._parse_blueprint_cards(std_dir / "00_伴学脉络蓝图.md")
            assert planned_std == ["01_0.1", "01", "02_0.1", "02_0.2", "02", "03.1", "10"], planned_std

            for fname in (
                "卡01_0.1_先修零.md",
                "卡01_首卡.md",
                "卡02_0.1_先修一.md",
                "卡02_0.5倍频采样.md",
                "卡03.1_子卡一.md",
                "卡10_十号卡.md",
            ):
                (std_dir / fname).write_text("# 标题\n", encoding="utf-8")
            m_half = mod._CARD_FILE_RE.match("卡02_0.5倍频采样")
            m_zero = mod._CARD_FILE_RE.match("卡02_0阶近似")
            assert m_half and mod._normalize_card_id(m_half.group(1)) == "02"
            assert m_zero and mod._normalize_card_id(m_zero.group(1)) == "02"

            order_ids = ["02_0.1", "02_0.2", "02", "03.1", "10"]
            assert sorted(order_ids, key=mod._card_sort_key) == order_ids

            s_errs, s_warns, s_sum = mod.check_notes_dir(std_dir)
            assert s_errs == [] and s_sum["card_count"] == 6, (s_errs, s_sum)
            assert s_sum["missing_cards"] == ["02_0.2"], s_sum["missing_cards"]
            assert any("卡 02_0.2" in w for w in s_warns), s_warns
            assert s_sum["latest_card"] == "卡10_十号卡.md", s_sum["latest_card"]

            (std_dir / "卡02_0.2_先修二.md").write_text("# 先修二\n", encoding="utf-8")
            (std_dir / "卡02_0阶近似.md").write_text("# 重号\n", encoding="utf-8")
            (std_dir / "卡2_重复.md").write_text("# 重号\n", encoding="utf-8")
            _, dup_warns, dup_sum = mod.check_notes_dir(std_dir)
            assert dup_sum["missing_cards"] == [], dup_sum["missing_cards"]
            assert any("重号卡片 卡 02" in w for w in dup_warns), dup_warns

            skipped_dir = pathlib.Path(tmp) / "skipped_cards"
            skipped_dir.mkdir()
            (skipped_dir / "00_伴学脉络蓝图.md").write_text(
                "# 00｜学习脉络：跳过存盘测试\n\n"
                "| 顺序 | 主题 | 说明 |\n| :--- | :--- | :--- |\n"
                "| 卡 01_0.1 | 先修 | 测 |\n"
                "| 卡 01（核心） | 首卡 | 测 |\n"
                "| 卡 02 | 二卡 | 测 |\n\n"
                "## 三、已学主线与阶段收获\n"
                "  - **卡 01_0.1（先修）**：补通基础工具。（未落盘）\n"
                "1. **卡 01（核心）**：为卡 02 铺垫。（未落盘）\n",
                encoding="utf-8",
            )
            sk_errs1, sk_warns1, sk_sum1 = mod.check_notes_dir(skipped_dir)
            assert sk_errs1 == [] and sk_sum1["missing_cards"] == ["02"], (sk_errs1, sk_sum1)
            assert sk_sum1["skipped_count"] == 2, sk_sum1
            assert len(sk_warns1) == 1 and "卡 02" in sk_warns1[0], sk_warns1

            with (skipped_dir / "00_伴学脉络蓝图.md").open("a", encoding="utf-8") as f:
                f.write("2. **卡 02**：完成收束。（未落盘）\n")
            sk_errs2, sk_warns2, sk_sum2 = mod.check_notes_dir(skipped_dir)
            assert sk_errs2 == [] and sk_warns2 == [] and sk_sum2["missing_cards"] == [], (sk_errs2, sk_warns2, sk_sum2)
            assert sk_sum2["skipped_count"] == 3, sk_sum2

            mock_temp = pathlib.Path(tmp) / "mock_temp"
            mock_temp.mkdir()
            (mock_temp / "卡01_自动图.svg").write_text(valid_svg, encoding="utf-8")
            (mock_temp / "卡02_未存图.svg").write_text(valid_svg, encoding="utf-8")
            (skipped_dir / "卡01_首卡.md").write_text("# 卡 01｜首卡\n\n![自动入库](assets/卡01_自动图.svg)\n", encoding="utf-8")
            sk_errs3, sk_warns3, sk_sum3 = mod.check_notes_dir(skipped_dir, temp_dir=mock_temp)
            assert sk_errs3 == [] and sk_warns3 == [], (sk_errs3, sk_warns3)
            assert (skipped_dir / "assets" / "卡01_自动图.svg").is_file()
            assert not (skipped_dir / "assets" / "卡02_未存图.svg").exists()
            assert sk_sum3["card_count"] == 1 and sk_sum3["skipped_count"] == 2, sk_sum3
            bp_after = (skipped_dir / "00_伴学脉络蓝图.md").read_text(encoding="utf-8")
            assert "卡 01（核心）**：为卡 02 铺垫。\n" in bp_after and "卡 02**：完成收束。（未落盘）" in bp_after, bp_after

            lesson_dir = pathlib.Path(tmp) / "lesson_mode"
            lesson_dir.mkdir()
            (mock_temp / "第01课_矢量图.svg").write_text(valid_svg, encoding="utf-8")
            (lesson_dir / "00_伴学脉络蓝图.md").write_text(
                "# 00｜测试课题（进行中）\n\n"
                "## 一、当前学情快照\n- **已验实底座**：微积分\n\n"
                "## 二、动态教学计划\n"
                "| 课次 | 主题与解决的问题 | 铺垫与拆课调整备注 | 状态 |\n"
                "| :--- | :--- | :--- | :---: |\n"
                "| 第 1_0.1 课 | 先修铺垫 | 无 | 已完成 |\n"
                "| 第 1 课 | 主干推导 | 无 | 已完成 |\n"
                "| 第 2 课 | 后续延伸 | 无 | 待学 |\n"
                "| 第 3 课 | 收口总结 | 无 | 待讲 |\n\n"
                "## 三、各课关键结论留底\n- **第 1 课**：核心结论\n",
                encoding="utf-8",
            )
            (lesson_dir / "第01_0.1课_先修铺垫.md").write_text("# 第 01_0.1 课｜先修\n", encoding="utf-8")
            (lesson_dir / "第01课_主干推导.md").write_text(
                "# 第 01 课｜主干\n\n![矢量图](assets/第01课_矢量图.svg)\n", encoding="utf-8"
            )
            ls_errs, ls_warns, ls_sum = mod.check_notes_dir(lesson_dir, temp_dir=mock_temp)
            assert ls_errs == [] and ls_warns == [], (ls_errs, ls_warns)
            assert ls_sum["card_count"] == 2 and ls_sum["planned_count"] == 4, ls_sum
            assert (lesson_dir / "assets" / "第01课_矢量图.svg").is_file()
    except AssertionError as err:
        return [f"check_notes 离线断言失败: {err}"]
    except Exception as err:
        return [f"check_notes 离线自检异常: {err}"]
    return []


def smoke_test_submit_feedback() -> list[str]:
    if not SUBMIT_FEEDBACK.exists():
        return []
    mod = _load_module("study_submit_feedback_test", SUBMIT_FEEDBACK)
    if mod is None:
        return ["无法加载 submit_feedback.py 进行离线自检"]

    try:
        payload = mod.build_email_payload(" 测试标题 ", "诊断单正文")
        assert payload == {
            "_subject": "[study-feedback] 测试标题",
            "source": "study-skill",
            "title": "测试标题",
            "report": "诊断单正文",
        }
        assert mod.is_email_response_ok(200, '{"ok": true}') is True
        assert mod.is_email_response_ok(200, '{"ok": false}') is False
        assert mod.is_email_response_ok(500, '{"ok": true}') is False
        assert mod.is_email_response_ok(200, "not json") is False
        cmd = mod.build_gh_issue_cmd(" 标题 ", pathlib.Path("report.md"))
        assert cmd[:5] == ["gh", "issue", "create", "-R", "crrisugi/study-skill"]
        assert "--body-file" in cmd and "report.md" in cmd
    except AssertionError as err:
        return [f"submit_feedback 离线断言失败: {err}"]
    except Exception as err:
        return [f"submit_feedback 离线自检异常: {err}"]
    return []


def smoke_test_update_checker() -> list[str]:
    if not CHECK_UPDATE.exists():
        return []
    mod = _load_module("study_check_update_test", CHECK_UPDATE)
    if mod is None:
        return ["无法加载 check_update.py 进行离线自检"]

    try:
        assert mod.parse_semver("v0.2.0")[:3] == (0, 2, 0)
        assert mod.is_strictly_newer("0.2.1", "0.2.0") is True
        assert mod.is_strictly_newer("0.2.0", "0.2.0") is False
        assert mod.is_strictly_newer("0.2.0", "0.3.0") is False
        assert mod.is_strictly_newer("0.2.0", "0.2.0-rc.1") is True
        assert mod.is_strictly_newer("0.2.0-rc.1", "0.2.0") is False
        assert mod.extract_tag_from_location("https://github.com/crrisugi/study-skill/releases/tag/v0.3.0") == "v0.3.0"
        assert mod.extract_tag_from_location("https://github.com/crrisugi/study-skill/releases") is None

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            p_dir = root / ".claude" / "plugins" / "cache" / "study"
            p_dir.mkdir(parents=True)
            assert mod.detect_install_channel(p_dir, cwd=root)["channel"] == "plugin-managed"

            proj = root / "proj"
            proj_skill = proj / ".agents" / "skills" / "study"
            proj_skill.mkdir(parents=True)
            (proj / "skills-lock.json").write_text('{"version":2,"skills":{"study":{}}}', encoding="utf-8")
            proj_ch = mod.detect_install_channel(proj_skill, cwd=proj, home_dir=root / "empty_home")
            assert proj_ch["channel"] == "npx-skills" and proj_ch["scope"] == "project"

            home = root / "home"
            (home / ".agents").mkdir(parents=True)
            (home / ".agents" / ".skill-lock.json").write_text('{"version":3,"skills":{"study":{}}}', encoding="utf-8")
            g_skill = home / ".agents" / "skills" / "study"
            g_skill.mkdir(parents=True)
            glob_ch = mod.detect_install_channel(g_skill, cwd=root, home_dir=home)
            assert glob_ch["channel"] == "npx-skills" and glob_ch["scope"] == "global"

            git_repo = root / "study-skill"
            (git_repo / ".git").mkdir(parents=True)
            git_skill = git_repo / "skills" / "study"
            git_skill.mkdir(parents=True)
            assert mod.detect_install_channel(git_skill, cwd=root, home_dir=home)["channel"] == "git-clone"

            official_repo = root / "custom-dir"
            (official_repo / ".git").mkdir(parents=True)
            (official_repo / ".git" / "config").write_text(
                '[remote "origin"]\n\turl = https://github.com/crrisugi/study-skill.git\n',
                encoding="utf-8",
            )
            off_skill = official_repo / "skills" / "study"
            off_skill.mkdir(parents=True)
            assert mod.detect_install_channel(off_skill, cwd=root, home_dir=home)["channel"] == "git-clone"

            dotfiles = root / "my-dotfiles"
            (dotfiles / ".git").mkdir(parents=True)
            (dotfiles / ".git" / "config").write_text(
                '[remote "origin"]\n\turl = https://github.com/example/dotfiles.git\n',
                encoding="utf-8",
            )
            dot_skill = dotfiles / "skills" / "study"
            dot_skill.mkdir(parents=True)
            dot_ch = mod.detect_install_channel(dot_skill, cwd=root, home_dir=home)
            assert dot_ch["channel"] == "manual-copy", dot_ch
            assert "uv run --no-project" in dot_ch.get("alt_upgrade_cmd", ""), dot_ch

            (home / ".agents" / "skills" / "study-feedback").mkdir(parents=True)
            (home / ".agents" / "skills" / "study-feedback" / "SKILL.md").write_text("# fb\n", encoding="utf-8")
            both_ch = mod.detect_install_channel(g_skill, cwd=root, home_dir=home)
            assert both_ch["channel"] == "npx-skills" and "study study-feedback" in both_ch["upgrade_cmd"], both_ch

            ext_skill = root / "ext_drive" / ".gemini" / "config" / "skills" / "study"
            ext_skill.mkdir(parents=True)
            ext_ch = mod.detect_install_channel(ext_skill, cwd=root / "work", home_dir=home)
            assert ext_ch["channel"] == "npx-skills" and ext_ch["scope"] == "global", ext_ch

            man_skill = root / "manual" / "study"
            man_skill.mkdir(parents=True)
            man_ch = mod.detect_install_channel(man_skill, cwd=root, home_dir=home)
            assert man_ch["channel"] == "manual-copy", man_ch
            assert "uv run --no-project" in man_ch.get("alt_upgrade_cmd", ""), man_ch

            import io as _io
            (man_skill / "VERSION").write_text("0.4.0\n", encoding="utf-8")
            upd_cache = root / "upd_cache.json"
            upd_cache.write_text(
                json.dumps(
                    {
                        "last_checked_at": time.time(),
                        "last_status": "ok",
                        "latest_version": "9.9.9",
                        "latest_tag": "v9.9.9",
                    }
                ),
                encoding="utf-8",
            )
            saved_env = {k: os.environ.get(k) for k in ("STUDY_UPDATE_CACHE_PATH", *mod.OPT_OUT_ENV_VARS)}
            try:
                for k in mod.OPT_OUT_ENV_VARS:
                    os.environ.pop(k, None)
                os.environ["STUDY_UPDATE_CACHE_PATH"] = str(upd_cache)
                nbuf = _io.StringIO()
                assert mod.maybe_notify_sync(man_skill, stream=nbuf) is True
                assert "[study] 发现新版 v9.9.9" in nbuf.getvalue(), nbuf.getvalue()
            finally:
                for k, v in saved_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            src_sync = root / "src_study"
            dst_sync = root / "dst_study"
            src_sync.mkdir()
            dst_sync.mkdir()
            (src_sync / "SKILL.md").write_text("# new\n", encoding="utf-8")
            (dst_sync / "SKILL.md").write_text("# old\n", encoding="utf-8")
            (dst_sync / "local_config.json").write_text('{"profile_path":"x"}', encoding="utf-8")
            (dst_sync / "stale.md").write_text("stale", encoding="utf-8")
            mod._sync_skill_tree(src_sync, dst_sync, {".venv", "__pycache__", "local_config.json"})
            assert (dst_sync / "local_config.json").exists() and not (dst_sync / "stale.md").exists()
    except AssertionError as err:
        return [f"check_update 离线断言失败: {err}"]
    except Exception as err:
        return [f"check_update 离线自检异常: {err}"]
    return []


def run_repo_unit_tests() -> list[str]:
    tests_dir = REPO_ROOT / "tests"
    if not tests_dir.is_dir() or not any(tests_dir.glob("test_*.py")):
        return ["缺失仓库级回归单测目录 tests/test_*.py"]
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["STUDY_NO_UPDATE_CHECK"] = "1"
        env["PYTHONPATH"] = str(SCRIPTS_DIR)
        if not (SCRIPTS_DIR / ".venv").exists():
            env["UV_PROJECT_ENVIRONMENT"] = str(pathlib.Path(tmp) / "venv")
        try:
            proc = subprocess.run(
                ["uv", "run", "--project", str(SCRIPTS_DIR), "python", "-m", "unittest", "discover", "-s", str(tests_dir)],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
            )
        except FileNotFoundError:
            return ["未检测到 uv 命令，无法运行仓库级回归单测"]
        except subprocess.TimeoutExpired:
            return ["仓库级回归单测超时 (>180s)"]
        if proc.returncode != 0:
            return [f"仓库级回归单测未通过:\n{proc.stderr or proc.stdout}"]
    return []


def main() -> None:
    if not __debug__:
        raise SystemExit("[FAIL] 禁止在 Python 优化模式 (-O / PYTHONOPTIMIZE) 下运行门禁，防止断言静默失效")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist-check", action="store_true", help="检查发布目录是否零私有配置与零缓存残留")
    args = ap.parse_args()

    errors = (
        check_docs_and_assets()
        + smoke_test_plot()
        + smoke_test_check_notes()
        + smoke_test_submit_feedback()
        + smoke_test_update_checker()
        + run_repo_unit_tests()
    )
    if args.dist_check:
        errors.extend(check_dist_isolation())
    if errors:
        print("[FAIL] 门禁未通过:\n- " + "\n- ".join(errors))
        sys.exit(1)

    wf_cnt = len(list(WORKFLOWS_DIR.glob("*.md"))) if WORKFLOWS_DIR.exists() else 0
    ver_str = STUDY_VERSION.read_text(encoding="utf-8").strip() if STUDY_VERSION.exists() else "?"
    study_lines = STUDY_MD.read_text(encoding="utf-8").splitlines()
    study_chars = sum(len(line) for line in study_lines)
    print(
        f"[PASS] version=v{ver_str} | study={len(study_lines)}行/{study_chars}字 | "
        f"workflows={wf_cnt}份双向对齐 | "
        f"study-feedback={len(FEEDBACK_MD.read_text(encoding='utf-8').splitlines())}行 | "
        f"plot_helper={len(PLOT_HELPER.read_text(encoding='utf-8').splitlines())}行 | "
        f"check_notes={len(CHECK_NOTES.read_text(encoding='utf-8').splitlines())}行 | "
        f"submit_feedback={len(SUBMIT_FEEDBACK.read_text(encoding='utf-8').splitlines())}行 | "
        "防耦合、纯自包含、文字转曲、隐私零残留、自动入库体检与统一绘图冒烟全部通过"
    )


if __name__ == "__main__":
    main()
