# study-skill

[中文](README.md) ｜ **English**

**Turn dense math screenshots, research papers, textbooks, and production source code into structured, self-contained guided study — with diagnostic placement, collision-checked vector figures, rigorous comprehension checks, and resumable study blueprints.**

This repository provides **`study`** (a standalone guided-study Agent Skill with zero external skill dependencies) and **`study-feedback`** (an optional session-fidelity feedback reporter).

---

## At a Glance: How `study` Works

Unlike pure Socratic quiz loops that leave you guessing when prerequisites are missing — or one-shot LLM summaries that gloss over hard steps — `study` combines **guided comprehension** with **evidence-based verification**:

1. **Diagnostic Placement Before Teaching**: Probes only the foundational prerequisites needed for the material, schedules bridge lessons automatically when gaps appear, writes a local blueprint (`00_study_blueprint.md`), and waits for your confirmation before starting Lesson 1.
2. **Self-Contained Derivations & Collision-Checked Vector Figures**: Writes out every required equation, symbol convention, and code snippet inline so you never have to flip back and forth through the source PDF or repo. When algebra alone hides the intuition, `plot_helper.py` computes exact coordinates, audits label/curve collisions at the pixel level, and exports path-outlined `.svg` figures:

![Sub-Nyquist Aliasing & Spectral Folding Vector Figure](assets/demo_nyquist_aliasing.svg)

3. **High-Signal Post-Lesson Question Cards (No Flattery, No Hallucinated Credit)**: Decouples lectures from interactive question turns so you can digest the derivation or ask `by the way` side questions first. Question cards target **condition perturbation, plausible-flaw spotting, and code/formula outcome prediction** — crediting only insights you actually expressed, while auditing instructor omissions first whenever you get stuck.
4. **Cross-Session Continuity & Clean Lecture Archiving**: Scales to full textbooks via unit master maps (`00_master_map.md`), and optionally distills completed lessons into standalone, lint-verified Markdown notes (`Lesson01_...md`) with staged local `assets/`.

---

## 30-Second Quick Start

### 1. Install

**Option A: Via `skills` CLI (Recommended)**

```bash
# Install the core study skill only (fastest start)
npx skills add crrisugi/study-skill --skill study

# Or install both study and the optional study-feedback tool
npx skills add crrisugi/study-skill
```

**Option B: Git Clone + Symlink**

Clone this repository and symlink `skills/study` (plus optional `skills/study-feedback`) into your agent's skill directory (`git pull --ff-only` updates all hosts at once):

- **Claude Code**: `~/.claude/skills/` (or project `.claude/skills/`)
- **Antigravity / Gemini**: `~/.gemini/config/skills/` (or workspace `.agents/skills/`)
- **Codex / Generic Agent Workspaces**: `.agents/skills/`

### 2. Start a Session (Zero Manual Setup)

Both skills enforce explicit invocation guards so everyday coding chats are never hijacked. Blueprints and `~/.study/` state files are created automatically:

- **Claude Code / Antigravity / Gemini**: `/study <path or topic>`
- **Codex CLI / IDE**: `$study <path or topic>`
- **Other `SKILL.md`-compatible hosts**: Select `study` from the host skill picker or explicitly ask to start a `study` guided session

```text
/study Walk me through Section 3's derivation from scratch: ./paper_sec3.pdf
/study Build a master study map for this textbook directory first: ./book_notes/
/study Resume ./guided-study/fourier-optics/ and review prior prerequisites first
/study Review my completed notes in ./guided-study/attention-kernels/
```

> **Plain Web Chatbot Trial Boundary**: Pasting `skills/study/SKILL.md` into a browser-only chatbot lets you try the core conversational loop (diagnostic placement + self-contained explanations + question cards), without local blueprint persistence, Python SVG plotting, or automated note linting.

---

## Environment Requirements (Tiered by Capability)

Core guided study **never blocks if Python or `uv` is absent** — if `uv` is unavailable when a diagram would help, `study` degrades gracefully to source figures, native `Mermaid` flow diagrams, or exact numerical mini-tables:

| Capability | Requirement |
| :--- | :--- |
| **Core Guided Derivations, Question Cards & Resumable Blueprints** | **Zero extra runtime dependencies** (any file-capable Agent host; full English & Chinese support) |
| **Scientific Vector Plotting (`plot_helper.py`)** | Recommended: **[uv](https://docs.astral.sh/uv/)** (auto-provisions isolated `Python >= 3.10` + `NumPy / Matplotlib / SciPy` on first plot; install `fonts-noto-cjk` on minimal headless Linux if rendering CJK labels) |
| **Archived Note Linting & Feedback CLI (`check_notes.py` / `submit_feedback.py`)** | Python 3 standard library only (`python3` or `uv run --no-project`; GitHub Issue submission optionally uses authenticated `gh` CLI) |

---

## Optional: Local Cognitive Profile & Session Feedback

- **Local Cognitive Profile (`~/.study/profile.md`)**: If present, `study` reads `~/.study/profile.md` silently once at session start to anticipate recurring mental friction points (never to skip diagnostics). Concrete misconceptions uncovered during side questions are appended locally to `~/.study/friction_pool.md` and **never leave your machine**. Keep `profile.md` to 3–5 domain-agnostic habits (avoid degree titles or "skip easy steps" instructions).
- **Session Fidelity Feedback (`/study-feedback`)**: If lesson pacing, diagnostics, or question cards misfire, invoke `/study-feedback` (`$study-feedback` in Codex). It first generates a sanitized 4-part Markdown code block **locally** for your inspection; nothing is sent unless you explicitly pick **(1)** private maintainer inbox delivery via Formspree (sends only the displayed code block) or **(2)** public GitHub Issue creation via `gh`. For installation or setup bugs before a session runs, open a standard **Bug / Setup Issue** on GitHub.

---

## Maintenance, Upgrades & Repository Checks

- **Upgrading**: Run `npx skills update` (if installed via `skills` CLI) or `git pull --ff-only` (if symlinked from a clone).
- **Offline-First Scripts**: `plot_helper.py` and default `check_notes.py` make **zero** background network calls. Update checks against GitHub Releases redirect headers run only when `--check-update` is explicitly passed during archiving or when invoking `check_update.py` directly (`STUDY_NO_UPDATE_CHECK=1` disables all checks).

```bash
# Manual-copy installations: check or upgrade safely with automatic backup
uv run --no-project skills/study/scripts/check_update.py --check
uv run --no-project skills/study/scripts/check_update.py --upgrade

# Contributors: run static gates, privacy scan, unit tests, and SVG smoke suite
uv run scripts/lint_study.py --dist-check
```

## License

Released under the [MIT License](LICENSE).
