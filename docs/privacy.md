# Privacy design / 隐私设计

This toolkit reads **local conversation databases** — the most sensitive data on the machine. Its privacy rules are built-in, not bolted on.

本工具箱读取的是本地对话库——机器上最敏感的数据之一。隐私规则是内建的，不是事后补的。

## 1. Exports are anonymized by default / 导出默认脱敏

`ai-appdata-export` rewrites every absolute path it outputs:

| Original / 原文 | In export / 导出后 |
|---|---|
| `C:\Users\<you>\...` | `%USERPROFILE%\...` |
| `%APPDATA%`, `%LOCALAPPDATA%`, `%TEMP%` roots | kept as `%VAR%` form / 保留 `%变量%` 形态 |
| platform data roots / 平台数据根 | `<WB_DATA>` / `<DSH_DATA>` / `<ZCODE_DB>` |
| any other drive path / 其他盘符路径 | `<DRIVE>:\...` |

Rules are derived at runtime from environment variables and `realpath`-resolved data roots (junction targets and their parent directories included), so they keep working after a data migration or on a new machine. To output original paths you must pass `--raw` explicitly.

## 2. No machine specifics in the repo / 仓库不含任何本机信息

- Data roots are discovered at runtime: environment variable → local config file (`%USERPROFILE%\.ai-export.json`, never committed) → conventional default locations → bounded drive probe.
- The skill documents and this repo contain no real usernames, absolute paths, session ids, or dates tied to real activity. Privacy sweeps (`grep`) are run over the whole tree before every release.

## 3. Read-only by construction / 构造上只读

The export script opens its sources read-only (SQLite `mode=ro`, streaming decompression) and never writes to the platforms' data directories. The migration skill is the only component that moves data, and it stages every operation: whole-directory copy → per-file verify → Junction switch → backup kept until verify passes → explicit rollback script.

## 4. What anonymization does NOT cover / 脱敏不覆盖的内容

The conversation **text itself** is exported as-is. If a chat contains personal information in its prose, that stays in the export. Treat exported Markdown as you would any sensitive document — check before sharing. The `00_索引.md` manifest helps you see at a glance which files a session touched.

对话**正文**按原样导出：如果聊天文字里本身含有个人信息，脱敏不会处理它。导出的 Markdown 请当作敏感文档对待，分享前先检查。
