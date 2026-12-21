# ai-appdata-toolkit

**Agent Skills for exporting & migrating local AI app data on Windows.**
**本地 AI 应用数据工具箱：跨平台对话导出 + 数据目录迁移（Windows）。**

For **ZCode / WorkBuddy / DeepSeek Harness (DSH)** — the three local-first AI agent platforms.

> 此仓库合并并取代 [Augustakit/ai-app-home-migration](https://github.com/Augustakit/ai-app-home-migration)（旧仓库将归档）。
> This repo merges and supersedes `Augustakit/ai-app-home-migration` (the old repo will be archived).

---

## What's inside / 包含的技能

| Skill | What it does / 功能 | Type |
|---|---|---|
| [`skills/ai-appdata-export`](skills/ai-appdata-export/) | Export conversations from ZCode / WorkBuddy / DSH to clean Markdown — main threads **and subagents**, with **automatic path anonymization**. / 三平台对话导出为 Markdown，含子代理、落盘文件清单，路径默认脱敏 | read-only 只读 |
| [`skills/ai-appdata-migration`](skills/ai-appdata-migration/) | Migrate app data homes (`.zcode` / `.dsh` / WorkBuddy) to another drive: whole-directory copy, Junction switch, staged verify, rollback-safe. / 数据目录搬家：整目录复制、Junction 切换、两阶段核验、可回滚 | write 写入型 |

## Why this toolkit / 为什么自建

Existing transcript exporters are single-platform and don't handle subagents or privacy. This toolkit is different:

- **Three platforms, one interface** — same `list` / `export` commands regardless of storage format (SQLite db, JSONL, zstd-compressed JSONL).
- **Subagents, precisely linked** — ZCode via `parent_id` in its session db; DSH via bare-uuid id + spawn-time window; WorkBuddy via the `subagents/` directory. Each subagent is exported as its own Markdown set.
- **Privacy by default** — absolute paths in exports are rewritten to `%USERPROFILE%`-style environment variables; drive roots fall back to `<DRIVE>:`; platform data roots become `<WB_DATA>` / `<DSH_DATA>` placeholders. See [docs/privacy.md](docs/privacy.md). Use `--raw` only if you truly want original paths.
- **No hardcoded machines** — data roots are discovered via env vars → a local config file → conventional default locations (Junction-aware) → a bounded drive probe. Nothing in the repo points at any specific machine.
- **Built & battle-tested on real sessions** — including a 77 MB WorkBuddy session and ZCode parent sessions with 6 subagents; zero personal-path residue verified by sweep.

## Install / 安装

Copy the skill folders into your agent's skills directory:

```bash
# Claude Code / WorkBuddy / DSH convention
cp -r skills/ai-appdata-export   ~/.agents/skills/
cp -r skills/ai-appdata-migration ~/.agents/skills/
```

Both skills are **invoked by conversation**（对话触发，无斜杠命令）. `ai-appdata-migration` auto-triggers on phrases like "数据搬家 / 迁移 .zcode"; `ai-appdata-export` is manual-only — say "用 ai-appdata-export 导出那段对话"（its `disable-model-invocation` field is honored by DSH; ZCode ≤3.17.2 ignores it and still lists it）.

## Requirements / 环境要求

- Windows 10/11. Export skill: Python 3.x (`py -3`); **Python 3.14+ recommended** for DSH exports (uses stdlib `compression.zstd`; older versions auto-fall back to the `zstandard` pip package, and a clear Chinese error message tells you what to install if neither exists). Migration skill: PowerShell 5.1 + `robocopy` only, no admin rights needed for Junctions.

## Repository layout / 目录结构

```
ai-appdata-toolkit/
├── README.md            ← you are here
├── LICENSE              # MIT
├── docs/privacy.md      # how the anonymization works / 脱敏机制说明
└── skills/
    ├── ai-appdata-export/      # SKILL.md + scripts/ai_chat_export.py
    └── ai-appdata-migration/   # SKILL.md + references/ + scripts/ + CI self-test
```

## Related / 相关

- [Augustakit/skill-smith](https://github.com/Augustakit/skill-smith) — the meta-skill used to audit & certify both skills in this repo (spec-checked against the Agent Skills specification).

## License / 许可

MIT
