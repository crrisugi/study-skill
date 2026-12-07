"""伴学落盘笔记自动入库配图、蓝图状态同步与完整度体检脚本（纯 Python 标准库，零外部依赖；支持中英双语归档协议）

用法：
  python check_notes.py "<单张笔记.md路径>"
  python check_notes.py "<笔记目录路径>" [--expect-cards "01,03"] [--temp-dir "<临时图目录>"] [--check-update] [--json]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_BLOCK_START_RE = re.compile(r"^(?:#{1,6}(?:\s|$)|(?:-{3,}|\*{3,}|_{3,})(?:\s|$)|\|)")
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_LIST_MARKER_RE = re.compile(r"^([ ]*)((?:[-*+]|\d{1,9}[.)])[ ]+)")
_INLINE_OR_DISPLAY_MATH_RE = re.compile(r"(?<!\\)\$\$|(?<!\\)\$[^$\n]+(?<!\\)\$")
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)")
_EMBED_TAG_RE = re.compile(r"<agent-embed\b", re.I)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\((<[^>\n]*>|(?:[^()\n]|\([^()\n]*\))*)\)")
_ABS_TARGET_RE = re.compile(r"^(?:file:|https?://|[A-Za-z]:|[/\\])", re.I)
_UNSAVED_TAG_RE = re.compile(
    r"\s*(?:[（(]\s*(?:未落盘|unsaved|not\s+archived)\s*[）)]|\[\s*(?:未落盘|unsaved|not\s+archived)\s*\])",
    re.I,
)
_CARD_ID_BODY = r"[0-9]+(?:\.[1-9][0-9]*)?_0\.[1-9][0-9]*|[0-9]+(?:\.[1-9][0-9]*)?"
_PLAN_ROW_RE = re.compile(
    rf"^\|\s*\**(?:第\s*(?=(?:{_CARD_ID_BODY})\s*课)|卡\s*|Lesson\s+)({_CARD_ID_BODY})(?:\s*课)?\**(?![\d.A-Za-z_])",
    re.I,
)
_CARD_FILE_RE = re.compile(
    rf"^(?:第\s*(?=(?:{_CARD_ID_BODY})\s*课(?:[_\-\s]|$))|卡\s*(?=(?:{_CARD_ID_BODY})(?:[_\-\s]|$))|Lesson(?:[_\s]+)?(?=(?:{_CARD_ID_BODY})(?:[_\-\s]|$)))({_CARD_ID_BODY})(?:\s*课)?(?:[_\-\s]|$)",
    re.I,
)
_PREREQ_RE = re.compile(r"^(\d+)(?:\.([1-9]\d*))?_0\.([1-9]\d*)$")
_MAIN_CARD_RE = re.compile(r"^(\d+)(?:\.([1-9]\d*))?$")
_IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
_BLUEPRINT_NAMES = ("00_伴学脉络蓝图.md", "00_study_blueprint.md")
_UNSTUDIED_STATUS_RE = re.compile(
    r"^(?:待|未|(?:pending|todo|upcoming|unstudied|not\s+started|planned)\b)",
    re.I,
)
_RECAP_HEADING_RE = re.compile(
    r"^##\s+.*(?:已学主线|各课关键结论|Key\s+Takeaways|Lesson\s+Takeaways|Key\s+Conclusions)",
    re.I,
)
_RECAP_ENTRY_CARD_RE = re.compile(
    rf"^\s*(?:[-*+]|\d+[.)])\s*\**(?:第\s*(?=(?:{_CARD_ID_BODY})\s*课)|卡\s*|Lesson\s+)({_CARD_ID_BODY})(?:\s*课)?(?![\d.A-Za-z_])",
    re.I,
)


def _strip_code(text: str) -> str:
    prose: list[str] = []
    fence_char = ""
    fence_len = fence_container = 0
    list_indents: list[int] = []
    can_start_indented_code = True
    for line in text.splitlines(keepends=True):
        expanded = line.expandtabs(4)
        stripped = expanded.strip()
        indent = len(expanded) - len(expanded.lstrip(" "))
        if fence_char:
            if indent <= fence_container + 3 and len(stripped) >= fence_len and set(stripped) == {fence_char}:
                fence_char = ""
                can_start_indented_code = True
            prose.append("\n")
            continue
        if not stripped:
            prose.append(line)
            can_start_indented_code = True
            continue
        while list_indents and indent < list_indents[-1]:
            list_indents.pop()
        active_indent = list_indents[-1] if list_indents else 0
        if can_start_indented_code and indent >= active_indent + 4:
            prose.append("\n")
            continue
        m_list = _LIST_MARKER_RE.match(expanded)
        if m_list:
            active_indent = m_list.end()
            list_indents.append(active_indent)
        rel = expanded[active_indent:]
        if m_fence := _FENCE_OPEN_RE.match(rel):
            marker = m_fence.group(1)
            if marker[0] == "~" or "`" not in rel[m_fence.end() :]:
                fence_char, fence_len, fence_container = marker[0], len(marker), active_indent
                prose.append("\n")
                continue
        prose.append(line)
        can_start_indented_code = not m_list and (stripped == ">" or bool(_BLOCK_START_RE.match(stripped)))
    return _INLINE_CODE_RE.sub("", "".join(prose))


def _parse_card_id(raw_id: str) -> tuple[str, tuple[int, int, int, int]]:
    if m := _PREREQ_RE.match(raw_id):
        main_num = int(m.group(1))
        sub_num = int(m.group(2)) if m.group(2) else 0
        prereq_num = int(m.group(3))
        base = f"{m.group(1).zfill(2)}.{sub_num}" if m.group(2) else m.group(1).zfill(2)
        return f"{base}_0.{prereq_num}", (main_num, sub_num, 0, prereq_num)
    if m := _MAIN_CARD_RE.match(raw_id):
        main_num = int(m.group(1))
        sub_num = int(m.group(2)) if m.group(2) else 0
        norm = f"{m.group(1).zfill(2)}.{sub_num}" if m.group(2) else m.group(1).zfill(2)
        return norm, (main_num, sub_num, 1, 0)
    return raw_id, (0, 0, 1, 0)


def _normalize_card_id(raw_id: str) -> str:
    return _parse_card_id(raw_id)[0]


def _normalize_expect_spec(spec: str) -> str:
    s = re.sub(r"\.md$", "", spec.strip(), flags=re.I).strip()
    if not s:
        return ""
    if m := _CARD_FILE_RE.match(s):
        return _normalize_card_id(m.group(1))
    m_lbl = re.match(
        rf"^(?:第\s*(?=(?:{_CARD_ID_BODY})\s*课)|卡\s*|Lesson[_\s]*)({_CARD_ID_BODY})(?:\s*课)?$",
        s,
        re.I,
    )
    if m_lbl:
        return _normalize_card_id(m_lbl.group(1))
    return _normalize_card_id(s)


def _card_sort_key(raw_id: str) -> tuple[int, int, int, int]:
    return _parse_card_id(raw_id)[1]


def _extract_image_target(raw_inside: str) -> str:
    s = raw_inside.strip()
    if s.startswith("<") and ">" in s:
        target = s[1 : s.index(">")].strip()
    else:
        m = re.match(r'^(\S+)(?:\s+(?:"[^"]*"|\'[^\']*\'))?$', s)
        target = m.group(1) if m else s
    return target.split("#", 1)[0].split("?", 1)[0].strip()


def _find_indented_math_lines(raw: str) -> list[tuple[int, int]]:
    """Scan Markdown lines for math expressions placed in 4+ space indented code blocks."""
    hits: list[tuple[int, int]] = []
    fence_char: str | None = None
    fence_len = 0
    fence_container = 0
    in_math = False
    list_indents: list[int] = []
    can_start_indented_code = True

    for lineno, line in enumerate(raw.splitlines(), start=1):
        expanded = line.expandtabs(4)
        stripped = expanded.strip()
        indent = len(expanded) - len(expanded.lstrip(" "))

        if fence_char is not None:
            if (
                indent <= fence_container + 3
                and len(stripped) >= fence_len
                and set(stripped) == {fence_char}
            ):
                fence_char = None
                fence_len = 0
                fence_container = 0
                can_start_indented_code = True
            continue

        if in_math:
            if re.search(r"(?<!\\)\$\$", stripped):
                in_math = False
                can_start_indented_code = True
            continue

        if not stripped:
            can_start_indented_code = True
            continue

        while list_indents and indent < list_indents[-1]:
            list_indents.pop()
        active_indent = list_indents[-1] if list_indents else 0

        if can_start_indented_code and indent >= active_indent + 4:
            if _INLINE_OR_DISPLAY_MATH_RE.search(stripped):
                hits.append((lineno, indent))
            can_start_indented_code = True
            continue

        m_list = _LIST_MARKER_RE.match(expanded)
        rel = expanded[m_list.end() if m_list else active_indent :]
        if m_fence := _FENCE_OPEN_RE.match(rel):
            marker = m_fence.group(1)
            rest_fence = rel[m_fence.end() :]
            if marker[0] == "~" or "`" not in rest_fence:
                fence_char = marker[0]
                fence_len = len(marker)
                fence_container = m_list.end() if m_list else active_indent
                if m_list:
                    list_indents.append(m_list.end())
                continue

        if stripped.startswith("$$"):
            rest_math = stripped[2:]
            if re.search(r"(?<!\\)\$\$", rest_math):
                in_math = False
                can_start_indented_code = True
            else:
                in_math = True
            continue

        if m_list := _LIST_MARKER_RE.match(expanded):
            marker_end = len(m_list.group(1)) + len(m_list.group(2))
            if not list_indents or marker_end > list_indents[-1]:
                list_indents.append(marker_end)
            else:
                list_indents[-1] = marker_end
            can_start_indented_code = False
            continue

        if stripped == ">" or _BLOCK_START_RE.match(stripped):
            can_start_indented_code = True
        else:
            can_start_indented_code = False

    return hits


def _iter_temp_dirs(
    temp_dir: pathlib.Path | list[pathlib.Path] | tuple[pathlib.Path, ...] | None,
) -> list[pathlib.Path]:
    if temp_dir is None:
        return [pathlib.Path(tempfile.gettempdir())]
    if isinstance(temp_dir, pathlib.Path):
        return [temp_dir]
    return [pathlib.Path(p) for p in temp_dir]


def _try_stage_from_temp(
    asset_path: pathlib.Path,
    root_dir: pathlib.Path,
    temp_dir: pathlib.Path | list[pathlib.Path] | tuple[pathlib.Path, ...] | None = None,
) -> bool:
    assets_root = (root_dir / "assets").resolve()
    asset_path = asset_path.resolve()
    try:
        assets_root.relative_to(root_dir.resolve())
        asset_path.relative_to(assets_root)
    except ValueError:
        return False
    if asset_path.suffix.lower() not in _IMAGE_EXTS:
        return False
    for raw_src in _iter_temp_dirs(temp_dir):
        if not raw_src.exists():
            continue
        src_dir = raw_src.resolve()
        cand = src_dir / asset_path.name
        if cand.is_symlink() or cand.resolve().parent != src_dir or not cand.is_file() or cand.stat().st_size == 0:
            continue
        if cand.resolve() == asset_path:
            return True
        asset_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cand, asset_path)
        return True
    return False


def check_note_file(
    md_path: pathlib.Path,
    temp_dir: pathlib.Path | list[pathlib.Path] | tuple[pathlib.Path, ...] | None = None,
) -> tuple[list[str], set[pathlib.Path]]:
    errors: list[str] = []
    referenced: set[pathlib.Path] = set()
    try:
        raw = md_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as err:
        return [f"无法读取笔记文件 {md_path.name}: {err}"], referenced

    prose = _strip_code(raw)
    name = md_path.name

    if _EMBED_TAG_RE.search(prose):
        errors.append(f"{name} 正文残留 <agent-embed> 标签（落盘笔记须改用相对 Markdown 图片引用）")

    for m in _MD_IMAGE_RE.finditer(prose):
        target = _extract_image_target(m.group(1))
        if not target:
            errors.append(f"{name} 存在空路径图片引用")
            continue
        if re.match(r"^https?://", target, re.I):
            continue
        if _ABS_TARGET_RE.match(target):
            errors.append(f"{name} 图片引用禁止绝对路径或 file:// 链接: {target}")
            continue

        try:
            rel_path = pathlib.PurePosixPath(target.replace("\\", "/"))
            if ".." in rel_path.parts or ":" in target or "\x00" in target:
                raise ValueError
            asset_path = (md_path.parent / pathlib.Path(*rel_path.parts)).resolve()
            asset_path.relative_to(md_path.parent.resolve())
        except (ValueError, OSError, RuntimeError):
            errors.append(f"{name} 图片引用路径越界或无效: {target}")
            continue
        referenced.add(asset_path)
        if not asset_path.is_file() or asset_path.stat().st_size == 0:
            try:
                _try_stage_from_temp(asset_path, md_path.parent.resolve(), temp_dir=temp_dir)
            except OSError as err:
                errors.append(f"{name} 配图入库失败 ({target}): {err}")
                continue
        if not asset_path.is_file() or asset_path.stat().st_size == 0:
            errors.append(f"{name} 引用的配图文件缺失或为空: {target}")
            continue
        if asset_path.suffix.lower() == ".svg":
            try:
                svg_raw = asset_path.read_text(encoding="utf-8")
                if "<svg" not in svg_raw.lower():
                    errors.append(f"{name} 引用的 SVG 缺少 <svg> 根节点: {target}")
                else:
                    if ET.fromstring(svg_raw).tag not in {"svg", "{http://www.w3.org/2000/svg}svg"}:
                        errors.append(f"{name} 引用的 SVG 根节点不是 <svg>: {target}")
            except (OSError, UnicodeDecodeError, ET.ParseError) as err:
                errors.append(f"{name} 引用的 SVG 无法解析 ({target}): {err}")

    indented_math = _find_indented_math_lines(raw)
    if indented_math:
        sample = "、".join(f"第 {ln} 行({ind} 空格)" for ln, ind in indented_math[:3])
        more = f" 等 {len(indented_math)} 处" if len(indented_math) > 3 else ""
        errors.append(
            f"{name} 存在会被 Markdown 误判为缩进代码块的含公式缩进行 ({sample}{more})，请改用顶格段落或 ### 小标题"
        )

    return errors, referenced


def _parse_blueprint_cards(blueprint_path: pathlib.Path) -> list[str]:
    planned: list[str] = []
    try:
        lines = blueprint_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return planned
    for line in lines:
        if m := _PLAN_ROW_RE.match(line.strip()):
            cid = _normalize_card_id(m.group(1))
            if cid not in planned:
                planned.append(cid)
    return planned


def _resolve_blueprint(dir_path: pathlib.Path) -> pathlib.Path:
    for name in _BLUEPRINT_NAMES:
        cand = dir_path / name
        if cand.is_file():
            return cand
    return dir_path / _BLUEPRINT_NAMES[0]


def _format_card_label(cid: str, label_mode: str) -> str:
    if label_mode == "en":
        return f"Lesson {cid}"
    if label_mode == "lesson":
        return f"第 {cid} 课"
    return f"卡 {cid}"


def _parse_unstudied_cards(blueprint_path: pathlib.Path) -> tuple[set[str], bool]:
    unstudied: set[str] = set()
    uses_lesson = False
    try:
        lines = blueprint_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return unstudied, uses_lesson
    for line in lines:
        s = line.strip()
        if m := _PLAN_ROW_RE.match(s):
            if re.match(r"^\|\s*\**(?:第\s*|Lesson\s+)", s, re.I):
                uses_lesson = True
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) >= 4 and _UNSTUDIED_STATUS_RE.match(cells[-1]):
                unstudied.add(_normalize_card_id(m.group(1)))
    return unstudied, uses_lesson


def _detect_label_mode(
    blueprint_path: pathlib.Path,
    disk_cards: dict[str, pathlib.Path],
    uses_lesson: bool,
) -> str:
    if blueprint_path.name.lower().startswith("00_study_blueprint") or any(
        p.stem.lower().startswith("lesson") for p in disk_cards.values()
    ):
        return "en"
    if blueprint_path.is_file():
        try:
            raw_bp = blueprint_path.read_text(encoding="utf-8-sig")
            if re.search(r"^\|\s*\**Lesson\s+", raw_bp, re.I | re.M):
                return "en"
        except (OSError, UnicodeError):
            pass
    if uses_lesson or any(p.stem.startswith("第") for p in disk_cards.values()):
        return "lesson"
    return "card"


def _parse_skipped_cards(blueprint_path: pathlib.Path) -> set[str]:
    skipped: set[str] = set()
    try:
        lines = blueprint_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return skipped
    in_recap = False
    for line in lines:
        stripped = line.strip()
        if not in_recap:
            if _RECAP_HEADING_RE.match(stripped):
                in_recap = True
            continue
        if re.match(r"^##\s+\S", stripped):
            break
        if not _UNSAVED_TAG_RE.search(stripped):
            continue
        if m := _RECAP_ENTRY_CARD_RE.match(line):
            skipped.add(_normalize_card_id(m.group(1)))
    return skipped


def _sync_blueprint_saved_tags(blueprint_path: pathlib.Path, archived_ids: set[str]) -> int:
    if not archived_ids or not blueprint_path.is_file():
        return 0
    try:
        raw = blueprint_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return 0
    lines = raw.splitlines(keepends=True)
    in_recap = False
    cleared = 0
    new_lines: list[str] = []
    for line in lines:
        stripped = line.lstrip("\ufeff").strip()
        if not in_recap:
            if _RECAP_HEADING_RE.match(stripped):
                in_recap = True
            new_lines.append(line)
            continue
        if re.match(r"^##\s+\S", stripped):
            in_recap = False
            new_lines.append(line)
            continue
        m = _RECAP_ENTRY_CARD_RE.match(line)
        if m and _normalize_card_id(m.group(1)) in archived_ids and _UNSAVED_TAG_RE.search(line):
            updated = _UNSAVED_TAG_RE.sub("", line)
            if updated != line:
                cleared += 1
                line = updated
        new_lines.append(line)
    if cleared > 0:
        blueprint_path.write_text("".join(new_lines), encoding="utf-8")
    return cleared


def check_notes_dir(
    dir_path: pathlib.Path,
    temp_dir: pathlib.Path | list[pathlib.Path] | tuple[pathlib.Path, ...] | None = None,
    expect_cards: list[str] | tuple[str, ...] | set[str] | None = None,
) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    md_files = sorted(p for p in dir_path.glob("*.md") if p.is_file())
    if not md_files:
        return [f"目录中未找到任何 .md 笔记文件: {dir_path}"], warnings, {}

    all_refs: set[pathlib.Path] = set()
    disk_cards: dict[str, pathlib.Path] = {}
    for md in md_files:
        f_errs, f_refs = check_note_file(md, temp_dir=temp_dir)
        errors.extend(f_errs)
        all_refs.update(f_refs)
        if cm := _CARD_FILE_RE.match(md.stem):
            cid, _ = _parse_card_id(cm.group(1))
            if cid in disk_cards:
                if md.stem.lower().startswith("lesson"):
                    dup_label = f"重号讲义 Lesson {cid}"
                elif md.stem.startswith("第"):
                    dup_label = f"重号讲义 第 {cid} 课"
                else:
                    dup_label = f"重号卡片 卡 {cid}"
                warnings.append(f"存在{dup_label}: {disk_cards[cid].name} 与 {md.name}")
            else:
                disk_cards[cid] = md

    blueprint = _resolve_blueprint(dir_path)
    if blueprint.is_file() and disk_cards:
        _sync_blueprint_saved_tags(blueprint, set(disk_cards))

    assets_dir = dir_path / "assets"
    orphans: list[pathlib.Path] = []
    if assets_dir.is_dir():
        for img in sorted(assets_dir.iterdir()):
            if img.is_file() and img.suffix.lower() in _IMAGE_EXTS and img.resolve() not in all_refs:
                orphans.append(img)
                warnings.append(f"assets/{img.name} 未被任何讲义 .md 引用（疑似孤儿图）")

    planned_ids = _parse_blueprint_cards(blueprint) if blueprint.is_file() else []
    if blueprint.is_file() and not planned_ids:
        warnings.append(f"{blueprint.name} 未识别到有效计划课次行（请核对表格首列 第XX课 / Lesson XX 格式）")
    skipped_ids = _parse_skipped_cards(blueprint) if blueprint.is_file() else set()
    unstudied_ids, uses_lesson = _parse_unstudied_cards(blueprint) if blueprint.is_file() else (set(), False)
    label_mode = _detect_label_mode(blueprint, disk_cards, uses_lesson)

    expected_list: list[str] = []
    if expect_cards is not None:
        for raw_item in expect_cards:
            for part in str(raw_item).split(","):
                norm = _normalize_expect_spec(part)
                if norm and norm not in expected_list:
                    expected_list.append(norm)

    missing_cards: list[str] = []
    if expect_cards is not None:
        for cid in expected_list:
            if cid not in disk_cards:
                missing_cards.append(cid)
                label = _format_card_label(cid, label_mode)
                errors.append(f"承诺导出的讲义 {label} 尚未落盘")
    else:
        for cid in planned_ids:
            if cid not in disk_cards and cid not in skipped_ids and cid not in unstudied_ids:
                missing_cards.append(cid)
                label = _format_card_label(cid, label_mode)
                warnings.append(f"蓝图计划项 {label} 尚未落盘")

    latest_card = (
        sorted(disk_cards.items(), key=lambda kv: (_card_sort_key(kv[0]), kv[1].name))[-1][1].name
        if disk_cards
        else ""
    )
    skipped_count = (
        len((skipped_ids & set(planned_ids)) - set(disk_cards))
        if planned_ids
        else len(skipped_ids - set(disk_cards))
    )
    summary = {
        "md_count": len(md_files),
        "card_count": len(disk_cards),
        "skipped_count": skipped_count,
        "latest_card": latest_card,
        "planned_count": len(planned_ids),
        "expected_count": len(expected_list) if expect_cards is not None else None,
        "missing_cards": missing_cards,
        "referenced_asset_count": len(all_refs),
        "orphan_asset_count": len(orphans),
    }
    return errors, warnings, summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="伴学落盘笔记自动入库配图、蓝图状态同步与体检工具")
    ap.add_argument("target", type=pathlib.Path, help="待检查的单张笔记 .md 文件或笔记目录路径")
    ap.add_argument("--temp-dir", type=pathlib.Path, action="append", default=None, help="可选指定临时配图源目录（可多次指定，默认取系统临时目录）")
    ap.add_argument("--expect-cards", action="append", default=None, help="显式指定本次承诺导出的课次列表（逗号分隔或重复传参；缺失按错误返回非零码）")
    ap.add_argument("--check-update", action="store_true", help="体检通过后按本地缓存低打扰检查一次新版本")
    ap.add_argument("--json", action="store_true", help="以结构化 JSON 输出体检结果")
    args = ap.parse_args(argv)
    target = args.target

    if not target.exists():
        msg = f"目标不存在: {target}"
        if args.json:
            print(json.dumps({"ok": False, "errors": [msg], "warnings": [], "summary": {}}, ensure_ascii=False))
        else:
            print(f"[FAIL] {msg}", file=sys.stderr)
        return 1

    if target.is_file():
        errors, refs = check_note_file(target, temp_dir=args.temp_dir)
        if not errors and (cm := _CARD_FILE_RE.match(target.stem)):
            cid, _ = _parse_card_id(cm.group(1))
            _sync_blueprint_saved_tags(_resolve_blueprint(target.parent), {cid})
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": not errors,
                        "errors": errors,
                        "warnings": [],
                        "summary": {"file": target.name, "referenced_asset_count": len(refs)},
                    },
                    ensure_ascii=False,
                )
            )
            return 0 if not errors else 1
        if errors:
            print("[FAIL] 笔记单卡体检未通过:\n- " + "\n- ".join(errors), file=sys.stderr)
            return 1
        print(f"[PASS] 单篇讲义体检通过: {target.name}（引用配图 {len(refs)} 张）")
        if args.check_update:
            _notify_update()
        return 0

    if target.is_dir():
        errors, warnings, summary = check_notes_dir(
            target,
            temp_dir=args.temp_dir,
            expect_cards=args.expect_cards,
        )
        if args.json:
            print(
                json.dumps(
                    {"ok": not errors, "errors": errors, "warnings": warnings, "summary": summary},
                    ensure_ascii=False,
                )
            )
            return 0 if not errors else 1
        if warnings:
            print("[WARN] 目录核对提醒:\n- " + "\n- ".join(warnings))
        if errors:
            print("[FAIL] 讲义目录体检未通过:\n- " + "\n- ".join(errors), file=sys.stderr)
            return 1
        latest = summary.get("latest_card") or "无"
        total_planned = summary.get("planned_count", 0) or summary.get("card_count", 0)
        print(
            f"[PASS] 讲义目录体检通过: {target.name} | 共 {summary.get('md_count', 0)} 份文档 | "
            f"已归档讲义 {summary.get('card_count', 0)}/{total_planned} 份 | "
            f"最新: {latest} | 引用配图 {summary.get('referenced_asset_count', 0)} 张"
        )
        if args.check_update:
            _notify_update()
        return 0

    msg = f"不支持的目标类型: {target}"
    if args.json:
        print(json.dumps({"ok": False, "errors": [msg], "warnings": [], "summary": {}}, ensure_ascii=False))
    else:
        print(f"[FAIL] {msg}", file=sys.stderr)
    return 1


def _notify_update() -> None:
    try:
        upd = pathlib.Path(__file__).with_name("check_update.py")
        if not upd.is_file():
            return
        prev_dont_write = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec = importlib.util.spec_from_file_location("_study_check_update", upd)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mod.maybe_notify(upd.resolve().parents[1])
        finally:
            sys.dont_write_bytecode = prev_dont_write
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
