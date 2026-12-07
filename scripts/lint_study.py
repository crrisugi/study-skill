"""study、study-repo 与 study-feedback 三技能静态门禁、防耦合红线、隐私零残留与离线单测总入口

用法：
  uv run scripts/lint_study.py
  uv run scripts/lint_study.py --static-only
  uv run scripts/lint_study.py --dist-check
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
STUDY_DIR = pathlib.Path(os.environ.get("STUDY_DIR") or (REPO_ROOT / "skills" / "study"))
STUDY_REPO_DIR = pathlib.Path(os.environ.get("STUDY_REPO_DIR") or (REPO_ROOT / "skills" / "study-repo"))
FEEDBACK_DIR = pathlib.Path(os.environ.get("FEEDBACK_DIR") or (REPO_ROOT / "skills" / "study-feedback"))
STUDY_MD = STUDY_DIR / "SKILL.md"
STUDY_REPO_MD = STUDY_REPO_DIR / "SKILL.md"
FEEDBACK_MD = FEEDBACK_DIR / "SKILL.md"
REFS_DIR = STUDY_DIR / "references"
WORKFLOWS_DIR = STUDY_DIR / "workflows"
SCRIPTS_DIR = STUDY_DIR / "scripts"
PLOT_HELPER = SCRIPTS_DIR / "plot_helper.py"
CHECK_NOTES = SCRIPTS_DIR / "check_notes.py"
SUBMIT_FEEDBACK = FEEDBACK_DIR / "scripts" / "submit_feedback.py"
STUDY_MAX_LINES = 200
STUDY_MAX_CHARS = 12500

ALLOWED_SLASH_TOKENS = {
    "study",
    "study-repo",
    "study-feedback",
    "tmp",
    "home",
    "users",
    "usr",
    "etc",
    "var",
    "dev",
    "bin",
}
SLASH_CMD_RE = re.compile(r"(?<![A-Za-z0-9_.:/<>\\~-])/(?P<cmd>[a-z][a-z0-9_-]{2,})(?![A-Za-z0-9_-])")
EXT_SKILL_RE = re.compile(r"(?<![A-Za-z0-9_-])([a-zA-Z0-9_-]+[-_]skill)(?![A-Za-z0-9_-])", re.I)
COUPLED_TOOL_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:ask_question|write_file|AskUserQuestion|request_user_input|ArtifactMetadata)(?![A-Za-z0-9_])"
    r"|<Artifact\s+Directory>|<agent-embed\b)"
)
CI_DEFAULT_USERS = {"runner", "ubuntu", "root", "admin", "administrator", "codespace", "git", "user", "default"}
BLUEPRINT_SCHEMA_HEADERS: tuple[tuple[str, str], ...] = (
    ("蓝图第一节标题", "## 一、当前学情快照"),
    ("蓝图第二节标题", "## 二、动态教学计划"),
    ("蓝图第三节标题", "## 三、各课关键结论留底"),
)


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


def check_blueprint_schema_headers(study_raw: str, repo_raw: str) -> list[str]:
    errs: list[str] = []
    for label, header in BLUEPRINT_SCHEMA_HEADERS:
        in_study = header in study_raw
        in_repo = header in repo_raw
        if not in_study or not in_repo:
            errs.append(
                f"00_伴学脉络蓝图 机器解析标题缺失 [{label}] ({header!r}): study={in_study}, study-repo={in_repo}"
            )
    return errs


def check_docs_and_assets() -> list[str]:
    errs: list[str] = []
    if not STUDY_DIR.exists() or not STUDY_MD.exists():
        return [f"未找到 study 技能目录（可通过 STUDY_DIR 环境变量指定）: {STUDY_DIR}"]
    if not STUDY_REPO_DIR.exists() or not STUDY_REPO_MD.exists():
        return [f"未找到 study-repo 技能目录（可通过 STUDY_REPO_DIR 环境变量指定）: {STUDY_REPO_DIR}"]
    if not FEEDBACK_DIR.exists() or not FEEDBACK_MD.exists():
        return [f"未找到 study-feedback 技能目录（可通过 FEEDBACK_DIR 环境变量指定）: {FEEDBACK_DIR}"]

    study_raw = STUDY_MD.read_text(encoding="utf-8")
    study_lines = study_raw.splitlines()
    study_chars = sum(len(line) for line in study_lines)
    if len(study_lines) > STUDY_MAX_LINES:
        errs.append(f"study/SKILL.md 行数超限: {len(study_lines)} > {STUDY_MAX_LINES}")
    if study_chars > STUDY_MAX_CHARS:
        errs.append(f"study/SKILL.md 总字数超限: {study_chars} > {STUDY_MAX_CHARS}")

    repo_raw = STUDY_REPO_MD.read_text(encoding="utf-8")
    repo_lines = repo_raw.splitlines()
    repo_chars = sum(len(line) for line in repo_lines)
    if len(repo_lines) > STUDY_MAX_LINES:
        errs.append(f"study-repo/SKILL.md 行数超限: {len(repo_lines)} > {STUDY_MAX_LINES}")
    if repo_chars > STUDY_MAX_CHARS:
        errs.append(f"study-repo/SKILL.md 总字数超限: {repo_chars} > {STUDY_MAX_CHARS}")

    fb_lines = FEEDBACK_MD.read_text(encoding="utf-8").splitlines()
    if len(fb_lines) > 85:
        errs.append(f"study-feedback/SKILL.md 行数超限: {len(fb_lines)} > 85")

    errs.extend(check_blueprint_schema_headers(study_raw, repo_raw))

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

    for req_asset in (PLOT_HELPER, CHECK_NOTES, SCRIPTS_DIR / "pyproject.toml", SCRIPTS_DIR / "uv.lock"):
        if not req_asset.exists():
            errs.append(f"缺失 study/scripts 核心运行资产: {req_asset.name}")
    for retired in ("check_svg.py", "check_update.py"):
        if (SCRIPTS_DIR / retired).exists():
            errs.append(f"{retired} 已裁撤归位，不应残留在 study/scripts/")
    if (STUDY_DIR / "VERSION").exists() or (REPO_ROOT and (REPO_ROOT / "VERSION").exists()):
        errs.append("VERSION 文件已随去 Release 化一并裁撤，不应残留")
    if not SUBMIT_FEEDBACK.exists():
        errs.append(f"缺失 study-feedback/scripts 核心运行资产: {SUBMIT_FEEDBACK.name}")

    study_gitignore = STUDY_DIR / ".gitignore"
    if not study_gitignore.exists() or "local_config.json" not in study_gitignore.read_text(encoding="utf-8"):
        errs.append("study/.gitignore 必须包含 local_config.json 隐私隔离项")

    fb_gitignore = FEEDBACK_DIR / ".gitignore"
    if not fb_gitignore.exists() or "local_config.json" not in fb_gitignore.read_text(encoding="utf-8"):
        errs.append("study-feedback/.gitignore 必须包含 local_config.json 隐私隔离项")

    wf_files = sorted(WORKFLOWS_DIR.glob("*.md")) if WORKFLOWS_DIR.exists() else []
    base_dir = REPO_ROOT or STUDY_DIR.parent
    spec_docs = [STUDY_MD, STUDY_REPO_MD, FEEDBACK_MD, *wf_files]
    for doc in spec_docs:
        raw_doc = doc.read_text(encoding="utf-8")
        rel = doc.relative_to(base_dir) if doc.is_relative_to(base_dir) else f"{doc.parent.name}/{doc.name}"
        if ext_sk := find_external_skill_mention(raw_doc):
            errs.append(f"{rel} 违规点名外部技能或命令: {ext_sk}")
        if m_tl := COUPLED_TOOL_RE.search(raw_doc):
            errs.append(f"{rel} 违规写死特定宿主私有工具名或微件协议: {m_tl.group(0)}")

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


def _find_git_root(start: pathlib.Path) -> pathlib.Path | None:
    cur = start.resolve()
    while True:
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent


def check_dist_isolation(scan_root: pathlib.Path | None = None) -> list[str]:
    errs: list[str] = []
    targets = [scan_root] if scan_root else ([REPO_ROOT] if REPO_ROOT else [STUDY_DIR, STUDY_REPO_DIR, FEEDBACK_DIR])
    base = scan_root or REPO_ROOT or STUDY_DIR.parent
    skip_walk_dirs = {".git", ".venv", "__pycache__", "node_modules"}
    for root in targets:
        if not root or not root.exists():
            continue
        git_root = _find_git_root(root)
        git_tracked_or_unignored: list[pathlib.Path] | None = None
        if git_root is not None:
            proc = subprocess.run(
                ["git", "-C", str(git_root), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", str(root.resolve())],
                capture_output=True,
                timeout=15,
            )
            if proc.returncode == 0:
                raw_entries = [e for e in proc.stdout.decode("utf-8", errors="replace").split("\0") if e]
                git_tracked_or_unignored = [git_root / rel for rel in raw_entries]

        if git_tracked_or_unignored is not None:
            for dirpath, dirnames, filenames in os.walk(root):
                dp = pathlib.Path(dirpath)
                kept: list[str] = []
                for d in sorted(dirnames):
                    cand = dp / d
                    if d in {"evals"} or "golden_cases" in d:
                        errs.append(f"发版目录残留本地私有文件或缓存产物: {cand.relative_to(base)}")
                    elif d not in skip_walk_dirs:
                        kept.append(d)
                dirnames[:] = kept
                for fn in sorted(filenames):
                    if fn == "local_config.json" or "golden_cases" in fn:
                        errs.append(f"发版目录残留本地私有文件或缓存产物: {(dp / fn).relative_to(base)}")
            seen_rel: set[str] = set()
            for gp in sorted(git_tracked_or_unignored):
                bad_part = next((part for part in gp.parts if part in {".venv", "__pycache__", "evals", "local_config.json"}), None)
                if bad_part or gp.suffix in {".pyc", ".pyo"} or "golden_cases" in gp.name:
                    rel_str = str(gp.relative_to(base))
                    if rel_str not in seen_rel:
                        seen_rel.add(rel_str)
                        errs.append(f"发版目录存在未忽略或被追踪的私有/缓存产物: {rel_str}")
        else:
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
    """端到端 uv 子进程绘图转曲冒烟测试（细粒度防撞与边界断言由 tests/test_plot_helper.py 覆盖）。"""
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
            "    axes[0].plot([0, 1, 2, 3], [1.0, 0.75, 0.4, 0.2])\n"
            "    ph.vec2d(axes[0], (2.0, 1.5), label='v')\n"
            "    ph.note_box(axes[0], '说明', loc='auto')\n"
            "    ph.label_point(axes[0], (1.0, 0.75), r'点 $P_1$')\n"
            "    ph.heatmap(axes[1], [[1.0, -np.inf], [-0.5, 0.0]])\n"
            f"    s1 = ph.save_svg(fig, {out_svg.as_posix()!r}, html_path={out_html.as_posix()!r}, preview_png={out_png.as_posix()!r})\n"
            "assert '[plot_helper 自检提示]' not in buf.getvalue(), buf.getvalue()\n"
            "assert '<path' in s1 and '<text' not in s1 and len(s1.encode('utf-8')) < 65000\n"
            f"assert '<svg' in pathlib.Path({out_html.as_posix()!r}).read_text(encoding='utf-8')\n"
            f"assert pathlib.Path({out_png.as_posix()!r}).stat().st_size > 1000\n",
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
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


def run_repo_unit_tests() -> list[str]:
    tests_dir = REPO_ROOT / "tests"
    if not tests_dir.is_dir() or not any(tests_dir.glob("test_*.py")):
        return ["缺失仓库级回归单测目录 tests/test_*.py"]
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["PYTHONPATH"] = os.pathsep.join([str(SCRIPTS_DIR), str(FEEDBACK_DIR / "scripts")])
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
    ap.add_argument("--static-only", action="store_true", help="仅运行纯静态文档、蓝图契约与隐私检查（不拉起绘图与单测子进程）")
    ap.add_argument("--dist-check", action="store_true", help="检查发布目录是否零私有配置与零缓存残留")
    args = ap.parse_args()

    errors = check_docs_and_assets()
    if not args.static_only:
        errors.extend(smoke_test_plot() + run_repo_unit_tests())
    if args.dist_check:
        errors.extend(check_dist_isolation())
    if errors:
        print("[FAIL] 门禁未通过:\n- " + "\n- ".join(errors))
        sys.exit(1)

    wf_cnt = len(list(WORKFLOWS_DIR.glob("*.md"))) if WORKFLOWS_DIR.exists() else 0
    study_lines = STUDY_MD.read_text(encoding="utf-8").splitlines()
    study_chars = sum(len(line) for line in study_lines)
    repo_lines = STUDY_REPO_MD.read_text(encoding="utf-8").splitlines()
    repo_chars = sum(len(line) for line in repo_lines)
    mode_tag = (
        "纯静态与隐私检查通过"
        if args.static_only
        else "蓝图契约、防耦合、隐私零残留、全套回归单测与统一绘图冒烟全部通过"
    )
    print(
        f"[PASS] study={len(study_lines)}行/{study_chars}字 | "
        f"study-repo={len(repo_lines)}行/{repo_chars}字 | "
        f"workflows={wf_cnt}份双向对齐 | "
        f"study-feedback={len(FEEDBACK_MD.read_text(encoding='utf-8').splitlines())}行 | "
        f"plot_helper={len(PLOT_HELPER.read_text(encoding='utf-8').splitlines())}行 | "
        f"check_notes={len(CHECK_NOTES.read_text(encoding='utf-8').splitlines())}行 | "
        f"submit_feedback={len(SUBMIT_FEEDBACK.read_text(encoding='utf-8').splitlines())}行 | "
        f"{mode_tag}"
    )


if __name__ == "__main__":
    main()
