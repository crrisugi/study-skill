# study-skill

**中文** ｜ [English](README_EN.md)

**把公式截图、学术论文、专业教材与工程源码，拆解成“找准真实起点、免翻原件推透、配齐精确矢量图、可跨会话续学归档”的结构化伴学体验。**

本仓库包含独立运行的理工与技术通用伴学主技能 **`study`**（零外部技能依赖）与可选的现场失真反馈记录工具 **`study-feedback`**。

---

## 一屏速览：从晦涩推导到直觉配图与高区分度核验

区别于纯追问式测验提示词或单轮泛泛总结，`study` 将**理解支持**与**掌握核验**合入同一闭环：

1. **前置摸底定起点（不盲猜、不跳步）**：开讲前先用简明定性题确认本段推演依赖的先修底座，缺前置先排铺垫课，并将真实学情写入本地蓝图（`00_伴学脉络蓝图.md` / `00_study_blueprint.md`）经你确认后再开课。
2. **免翻原件自包含推导 + 防压线科学矢量图**：每课把用到的原件算式、符号定义与关键代码当场写全；纯算式难以立直觉时自动调用内置 `plot_helper.py` 从原式精确计算坐标、执行像素级防压线自检并导出文字转曲 `.svg`：

![欠采样混叠与频域折叠矢量示意图](assets/demo_nyquist_aliasing.svg)

3. **高区分度课后问题卡（严禁顺坡脑补代答）**：讲义轮与设题控件物理分轮，留足消化与 `by the way` 随时追问空间；问题卡聚焦**条件扰动预测、似是而非错解辨析与源码输出预测**，只按学习者实际说出的因果判准，绝不用客套夸赞把未表达的前提混入“已验实底座”；答卡壳时先自查漏讲或超纲再拆透断点。
4. **跨会话无缝续学与独立讲义归档**：支持百页长教材建立全局总图分单元推进；结课时可按需剥离问答寒暄痕迹，逐课整理为配图自动入库并通过语法/公式缩进体检的独立 Markdown 讲义。

---

## 30 秒快速上手

### 1. 安装技能

**方式一：通过 `skills` CLI 安装（推荐）**

```bash
# 仅安装核心伴学主技能 study（最快体验）
npx skills add crrisugi/study-skill --skill study

# 或同时安装 study 与可选反馈工具 study-feedback
npx skills add crrisugi/study-skill
```

**方式二：Git 克隆 + 软链（一次拉取同步多宿主）**

克隆本仓库后，将 `skills/study`（及可选 `skills/study-feedback`）软链至对应 Agent 宿主的技能目录，后续 `git pull --ff-only` 即可同步：

- **Claude Code**：`~/.claude/skills/`（或项目级 `.claude/skills/`）
- **Antigravity / Gemini**：`~/.gemini/config/skills/`（或工作区 `.agents/skills/`）
- **Codex / 通用工作区**：项目根目录 `.agents/skills/`

### 2. 启动伴学（开箱零手动配置）

日常写代码与单次问答**不会误触发**（设有显式调用门禁；蓝图与 `~/.study/` 记录均由 Agent 自动建目录维护，无需预先手建任何文件）：

- **Claude Code / Antigravity / Gemini**：输入 `/study <学习目标或材料路径>`
- **Codex CLI / IDE**：输入 `$study <学习目标或材料路径>`
- **其他支持 `SKILL.md` 的 Agent 宿主**：在技能菜单显式选用 `study`，或点名要求“使用 `study` 技能带我系统伴学……”

```text
/study 帮我把这页论文推导（或截图）从头顺透：./paper_sec3.pdf
/study 我想系统学习这本教材目录，先建立全局总图：./book_notes/
/study 继续学习 ./book_notes/，在此之前先复习前面已学内容
/study 重温一下已结课的 ./学习伴学/傅里叶光学基础/
```

> **普通网页端 Chatbot 尝鲜边界说明**：若在无本地文件与命令执行权限的纯网页聊天框中直接粘贴 `skills/study/SKILL.md` 正文，仅可体验“前置摸底 + 连贯自包含拆解 + 课后问题卡”对话主循环，不包含本地蓝图跨会话续学、Python 矢量绘图与讲义自动体检归档。

---

## 按能力分层的环境要求

核心推导伴学**不强制前置安装任何 Python 环境**；未安装绘图环境时会自动优雅降级为原图引用、原生 `Mermaid` 结构图或数值算例继续授课，绝不卡死学习流程：

| 功能模块 | 运行环境要求 |
| :--- | :--- |
| **核心分步推导、摸底/问题卡与蓝图续学** | **零额外运行时依赖**（仅需具备本地文件读写能力的 Agent 宿主；中英文双语授课与归档均原生支持） |
| **科学矢量绘图（`plot_helper.py`）** | 推荐安装 **[uv](https://docs.astral.sh/uv/)**（首次绘图自动隔离拉取锁定的 `Python >= 3.10` 与 `NumPy / Matplotlib / SciPy`；极简无头 Linux 容器建议可选安装 `fonts-noto-cjk` 消除字形测算告警） |
| **归档讲义体检与反馈外发（`check_notes.py` / `submit_feedback.py`）** | 纯 Python 标准库（系统自带 `python3` 或 `uv run --no-project` 秒开；一键提报 GitHub Issue 通道可选依赖已登录的 `gh` CLI） |

---

## 进阶用法：本地认知画像与现场反馈

### 1. 可选：本地个人认知画像（`~/.study/profile.md`）

- 伴学开局若检测到 `~/.study/profile.md` 会静默只读一次，用于辅助拆课与铺垫直觉桥梁（不会跳过前置摸底）；课中暴露的具体理解偏差仅单向追加写入 `~/.study/friction_pool.md`，**全程纯本地存储、绝不外发**。
- **手写或维护 `profile.md` 参考样例**（建议保持 `3~5` 条去学科壳的认知卡点短句；**请勿写入**学历头衔、“某门课很熟不用测”等免测暗示，或“简单步骤直接略过”等易诱发跳步的语态指令）：
  ```markdown
  # 个人伴学认知画像

  1. 看含参积分或求和时，容易把内部消掉的哑变量误当成外层待求量；遇到积分变换或无量纲归一化记号时，脱离原变量的物理/几何尺度做纯符号代换容易发虚。
  2. 连续推导转离散实现、或多层矩阵变形套进多步算法时，若没先看清每层解决什么问题，容易“每步算式都认识，却看不清整段在干嘛”。
  ```
- **从卡点池定期提炼**：积累若干条 `~/.study/friction_pool.md` 后，可在任意**普通对话**（无需输入 `/study`）发送：
  > 请读取 `~/.study/friction_pool.md`，剥离具体题目名词，将反复出现的思维与表征卡点提炼合并为 3~5 条简明短句更新至 `~/.study/profile.md`（不写学历背景、免测背书或略步语态要求），完成后清空 `friction_pool.md` 中已提炼的条目。
- **自定义同步路径（`<技能目录>/local_config.json`）**：已被 `.gitignore` 忽略、升级不会覆盖，可按需在 `skills/study/` 下新建：
  ```json
  {
    "profile_path": "~/notes/study/profile.md",
    "friction_pool_path": "~/notes/study/friction_pool.md",
    "feedback_pool_path": "~/notes/study/feedback_pool.md"
  }
  ```

### 2. 记录伴学失真反馈（`/study-feedback`）

- 伴学过程中若遇到排课失当、跳步或摸底/问题卡跑偏等技能表现问题，显式调用 `/study-feedback`（Codex 下为 `$study-feedback`）。
- 工具先在**纯本地**回扫当前会话并生成脱敏后的四要素 Markdown 代码块供你审阅，**未经明确确认绝不外发**；审阅后可自选：① 经 Formspree 接口私密转发上方代码块至维护者邮箱；② 通过本机已登录的 `gh` 提交至本仓库公开 GitHub Issues；③ 仅保留本地代码块。
- 如遇安装、环境或脚本报错（尚未进入伴学会话），请直接在 GitHub Issues 选择常规 **Bug / 安装与运行问题** 模板反馈。

---

## 升级维护、仓库结构与本地门禁

- **常规升级**：使用 `npx skills` 安装时直接运行 `npx skills check` 与 `npx skills update`；Git 克隆软链方式运行 `git pull --ff-only`。
- **手动复制目录升级与更新检查控制**：绘图模块与默认笔记体检均为纯离线运行；仅在归档显式传入 `--check-update` 或手动运行 `check_update.py` 时，才通过 GitHub Releases 重定向头探测新版（不上传任何本地内容）。

<details>
<summary>展开查看：手动目录升级命令、离线提醒开关与仓库目录树</summary>

```bash
# 手动复制目录用户：检查最新版本 / 一键拉取对应 Release Tag 升级（自动备份旧目录并保护 local_config.json）
uv run --no-project skills/study/scripts/check_update.py --check
uv run --no-project skills/study/scripts/check_update.py --upgrade

# 暂缓提醒 7 天 / 忽略特定版本 / 永久关闭更新检查（亦支持环境变量 STUDY_NO_UPDATE_CHECK=1 或 NO_UPDATE_NOTIFIER=1）
uv run --no-project skills/study/scripts/check_update.py --snooze 7
uv run --no-project skills/study/scripts/check_update.py --ignore-version 0.8.0
uv run --no-project skills/study/scripts/check_update.py --disable
```

```text
study-skill/
├── VERSION                     # 单一版本真源（与 skills/study/VERSION 同步）
├── CHANGELOG.md                # 版本变更记录
├── README.md / README_EN.md    # 中英文使用文档
├── assets/                     # 文档展示用公开矢量图样例（不打入技能安装目录）
├── scripts/
│   └── lint_study.py           # 仓库级静态门禁、全文件隐私扫描、绘图冒烟与单测总入口
├── tests/                      # 核心 Python 脚本离线回归单测套件（随三端 CI 运行）
└── skills/
    ├── study/                  # 独立伴学主技能（SKILL.md + 按需 workflows/ + scripts/）
    └── study-feedback/         # 伴学现场反馈记录与提报技能（可选安装）
```

修改任何文档或脚本后，请执行仓库内置门禁脚本完成版本号对齐、行数预算、双向工作流路由、防宿主耦合、全仓隐私零残留、离线回归单测与矢量绘图冒烟自检：

```bash
uv run scripts/lint_study.py --dist-check
```

</details>

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。
