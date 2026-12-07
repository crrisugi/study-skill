# study-skill

**把公式截图、学术论文、专业教材与工程源码，拆解成“找准真实起点、免翻原件推透、配齐精确矢量图、可跨会话续学归档”的结构化伴学体验。**

本仓库提供三项彼此独立、**支持按需单装或自由组合**的结构化伴学技能：

| 技能 | 适用场景 | 蓝图与产物落盘 | 对目标目录写边界与执行授权 |
| :--- | :--- | :--- | :--- |
| **`study`**（通用推导伴学） | 数理公式截图、学术论文、专业教材、单段算法推导 | 工作区 `./学习伴学/<主题名>/`（结课可按需导出体检通过的独立 Markdown 讲义） | 只读原件不修改；在工作区伴学子目录维护蓝图与讲义 |
| **`study-repo`**（工程代码仓伴学） | 完整真实代码仓的运作机制、跨模块设计与受控实证 | **目标仓外** `~/.study/repos/<仓库名>/<课题名>/`（默认不导出独立讲义） | **目标仓零污染、默认严格只读**；运行构建/测试/改码实证须逐项明确授权 |
| **`study-feedback`**（可选反馈工具） | 采集伴学会话中的排课/跳步/交互失真现场并脱敏提报 | 本地预览四要素代码块，经明确确认后可私密发邮箱或提 GitHub Issue | 全程不改动伴学规程正文，未经确认绝不外发 |

---

## 一屏速览：从晦涩推导到直觉配图与高区分度核验

不同于纯追问式测验提示词或单轮泛泛总结，`study` 将**理解支持**与**掌握核验**合入同一闭环：

1. **前置摸底定起点（不盲猜、不跳步）**：开讲前先用简明定性题摸清本段推演依赖的先修底座，缺前置先排铺垫课，并将真实学情写入本地 `00_伴学脉络蓝图.md`，待确认学习计划后再开课。
2. **免翻原件自包含推导 + 防压线科学矢量图**：每课把用到的原件算式、符号定义与关键代码当场写全；纯算式难以立直觉时自动调用内置 `plot_helper.py` 由原式精确算值、执行像素级防压线自检并导出中英数学全转曲 `.svg`：

![欠采样混叠与频域折叠矢量示意图](assets/demo_nyquist_aliasing.svg)

3. **高区分度课后问题卡（严禁脑补代答）**：讲义轮与设题控件分轮呈现，留足消化与 `by the way` 随时追问空间；问题卡聚焦**条件扰动、似是而非误推辨析与代码输出预测**，只按学习者实际说出的内容判准，绝不用客套夸赞把未表达的前提计入“已验实底座”；未跟上时先自查讲解是否缺前置或跳步，再换角度拆透断点。
4. **跨会话无缝续学与独立讲义归档**：支持百页长教材建立 `00_全局伴学总图.md` 分单元推进；结课时可按需剥离问答寒暄痕迹，逐课整理为配图自动入库并通过语法与缩进公式体检的独立 Markdown 讲义。

---

## 30 秒快速上手

### 1. 安装与升级

**方式一：通过 `skills` CLI 按需自由选装（推荐）**

每项技能均可独立运行，不会强制全装：

```bash
# 按需单装：仅安装通用推导伴学 study
npx skills add crrisugi/study-skill --skill study

# 按需单装：仅安装工程代码仓伴学 study-repo
npx skills add crrisugi/study-skill --skill study-repo

# 自由组合（例如同时选装两项伴学技能）
npx skills add crrisugi/study-skill --skill study --skill study-repo

# 或不带 --skill 启动交互式多选列表，自由勾选需要的技能（含可选的 study-feedback）
npx skills add crrisugi/study-skill

# 后续检查与同步已安装技能更新
npx skills check
npx skills update
```

**方式二：Git 克隆 + 按需软链（一次拉取同步多宿主）**

克隆本仓库后，按需从 `skills/study`、`skills/study-repo`、`skills/study-feedback` 中挑选你需要的子目录软链至对应 Agent 宿主的技能目录，后续只需在克隆目录执行 `git pull --ff-only` 即可同步：

- **Claude Code**：`~/.claude/skills/`（或项目级 `.claude/skills/`）
- **Antigravity / Gemini**：`~/.gemini/config/skills/`（或工作区 `.agents/skills/`）
- **Codex / 通用工作区**：项目根目录 `.agents/skills/`

### 2. 启动伴学（开箱零手动配置）

三份技能均设有显式调用门禁，日常写代码与普通问答**不会误触发**；伴学蓝图与 `~/.study/` 记录均由 Agent 自动建目录维护，无需预先手建任何文件：

- **Claude Code / Antigravity / Gemini**：输入 `/study <目标>` 或 `/study-repo <学习目标>`
- **Codex CLI / IDE**：输入 `$study <目标>` 或 `$study-repo <学习目标>`
- **其他支持 `SKILL.md` 的 Agent 宿主**：在技能面板显式选用 `study` / `study-repo`，或点名开启对应伴学

```text
/study 帮我把这页论文推导（或截图）从头顺透：./paper_sec3.pdf
/study 我想系统学习这本教材目录，先建立全局总图：./book_notes/
/study 继续学习 ./book_notes/，在此之前先复习前面已学内容
/study-repo 我想搞懂当前仓库从请求入口到结果落盘的核心调用链与状态流转
/study-repo 继续上次的工程伴学，顺便验证一下缓存失效分支的真实行为
```

> **普通网页端 Chatbot 尝鲜边界说明**：若在无本地文件与命令执行权限的纯网页聊天框中直接粘贴 `skills/study/SKILL.md` 正文，仅可体验“前置摸底 + 连贯自包含拆解 + 课后问题卡”对话主循环，不含本地蓝图跨会话续学、Python 矢量绘图与讲义自动体检归档。

---

## 按能力分层的环境要求

核心推导伴学**不强制前置安装任何 Python 环境**；未安装绘图环境时会自动降级为原图引用、原生 `Mermaid` 结构图或数值小表继续授课，绝不中断学习流程：

| 功能模块 | 运行环境要求 |
| :--- | :--- |
| **核心分步推导、摸底/问题卡与蓝图续学** | **零额外运行时依赖**（仅需具备本地文件读写能力的 Agent 宿主） |
| **科学矢量绘图（`plot_helper.py`）** | 推荐安装 **[uv](https://docs.astral.sh/uv/)**（首次绘图自动隔离拉取锁定的 `Python >= 3.10` 与 `NumPy / Matplotlib / SciPy`；极简无头 Linux 容器建议可选安装 `fonts-noto-cjk` 消除字形测算告警） |
| **归档讲义体检与反馈外发（`check_notes.py` / `submit_feedback.py`）** | 纯 Python 标准库（系统自带 `python3` 或 `uv run --no-project` 秒开，全程纯离线体检；一键提报 GitHub Issue 通道可选依赖已登录的 `gh` CLI） |

---

## 进阶用法：本地认知画像与现场反馈

### 1. 可选：本地个人认知画像（`~/.study/profile.md`）

- 伴学开局若检测到 `~/.study/profile.md` 会静默只读一次，辅助拆课与铺垫直觉桥梁（不会跳过前置摸底）；课中暴露的具体理解偏差仅单向追加写入 `~/.study/friction_pool.md`，**全程纯本地存储、绝不外发**。
- **手写或维护 `profile.md` 参考样例**（建议保持 `3~5` 条去学科壳的认知卡点短句；**请勿写入**学历头衔、“某门课很熟不用测”等免测暗示，或“简单步骤直接略过”等易诱发跳步的语态指令）：
  ```markdown
  # 个人伴学认知画像

  1. 看含参积分或求和时，容易把内部消掉的哑变量误当成外层待求量；遇到积分变换或无量纲归一化记号时，脱离原变量的物理/几何尺度做纯符号代换容易发虚。
  2. 连续推导转离散实现、或多层矩阵变形套进多步算法时，若没先看清每层解决什么问题，容易“每步算式都认识，却看不清整段在干嘛”。
  ```
- **从卡点池定期提炼**：积累若干条 `~/.study/friction_pool.md` 后，可在任意**普通对话**（无需输入 `/study`）发送：
  > 请读取 `~/.study/friction_pool.md`，剥离具体题目名词，将反复出现的思维与表征卡点提炼合并为 3~5 条简明短句更新至 `~/.study/profile.md`（不写学历背景、免测背书或略步语态要求），完成后清空 `friction_pool.md` 中已提炼的条目。
- **自定义同步路径（`~/.study/config.json`）**：配置完全外置于用户目录（技能安装目录保持纯净零本地状态，软链或升级均不受影响），可按需新建 `~/.study/config.json`：
  ```json
  {
    "profile_path": "~/notes/study/profile.md",
    "friction_pool_path": "~/notes/study/friction_pool.md",
    "repo_study_dir": "~/.study/repos",
    "ledger_path": "~/notes/study/feedback_pool.md"
  }
  ```
  > 注：`repo_study_dir` 供 `study-repo` 存放代码仓伴学蓝图，缺省即为目标仓外的 `~/.study/repos`，通常保持仓外路径无需修改。

### 2. 记录伴学失真反馈（`/study-feedback`）

- 伴学过程中若遇到排课失当、跳步或摸底/问题卡跑偏等技能表现问题，显式调用 `/study-feedback`（Codex 下为 `$study-feedback`）。
- 工具先在**纯本地**回扫当前会话并生成脱敏后的四要素 Markdown 代码块供你审阅，**未经明确确认绝不外发**；审阅后可自选：① 经 Formspree 接口私密转发上方代码块至维护者邮箱；② 通过本机已登录的 `gh` 提交至本仓库公开 GitHub Issues；③ 仅保留本地代码块。
- 如遇安装、软链、环境或脚本报错（尚未进入伴学会话），请直接在 GitHub Issues 选择常规 **安装与运行问题反馈** 模板提交。

---

## 仓库结构与贡献门禁

<details>
<summary>展开查看：仓库目录分工与本地校验命令</summary>

```text
study-skill/
├── CHANGELOG.md                # 演进变更记录
├── assets/                     # 文档展示用公开矢量图样例（不打入技能安装目录）
├── scripts/
│   └── lint_study.py           # 仓库级静态门禁、全文件隐私扫描、绘图冒烟与单测总入口
├── tests/                      # 核心 Python 脚本离线回归单测套件（随三端 CI 运行）
├── skills/
│   ├── study/                  # 通用推导伴学技能（SKILL.md + 按需 workflows/ + 纯离线 scripts/）
│   ├── study-repo/             # 工程代码仓分步伴学技能（仓外存盘、默认只读与逐项授权实证，可独立单装）
│   └── study-feedback/         # 伴学现场反馈记录与提报技能（可选安装）
└── .github/
    ├── ISSUE_TEMPLATE/         # 伴学失真记录单 + 常规安装/运行问题双模板
    └── workflows/ci.yml        # 跨三端（Linux / macOS / Windows）静态门禁与绘图冒烟 CI
```

修改任何文档或脚本后，请执行仓库内置门禁脚本完成行数预算、双向工作流路由、防宿主耦合、全仓隐私零残留、离线回归单测与矢量绘图冒烟自检：

```bash
uv run scripts/lint_study.py --dist-check
```

</details>

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。
