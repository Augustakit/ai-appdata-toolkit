---
name: ai-appdata-export
description: 跨平台 AI 会话导出：把 ZCode（zc）/ WorkBuddy（wb）/ DeepSeek Harness（dsh）的对话记录导出成 Markdown（含子代理、落盘文件清单、路径脱敏）。用户明确要求时使用（手动触发，不自动响应；用户说"导出对话/把那段对话出份 md/用 ai-appdata-export"等时按本技能执行）。不代写对话内容，不做云同步。同族技能：ai-appdata-migration（数据目录搬家，写入型）。
disable-model-invocation: true
compatibility: Windows; Python 3.14+ recommended (dsh export auto-falls back to the zstandard package on older Python); local read-only, no network required
---

# ai-appdata-export：三平台会话导出

**手动技能**：不自动触发，用户点名（"用 ai-appdata-export""导出那段对话"）才执行。在 DSH 里本技能不会出现在模型的技能清单里，属正常——用户提及名字时直接读本文件照做即可。注意：`disable-model-invocation` 字段 ZCode 3.17.2 未实现，ZCode 里仍会出现在技能列表，别依赖它屏蔽。

用户说"导出对话""把那段对话导出来""导出聊天记录""给 XX 对话出份 md""让别的 AI 读某段对话"等口语时触发（无斜杠命令）。

## 流程

0. **环境自检（先于一切）**：跑 `py -3 -c "import sys;print(sys.version)"`。分三种情况向用户说明，别甩原始报错：
   - `py` 不存在 / Python 未安装 → 告诉用户：本技能需要 Python（官方 python.org 或 `winget install Python.Python.3.14`，装完重开终端）；zc/wb 导出任何 3.x 都行，只有 dsh 建议 3.14+。用户不想装就到此为止，不硬来。
   - Python 3.14 以下 → zc/wb 照常；dsh 导出前提示一句"将尝试 zstandard 回退包，没有则需 `pip install zstandard`"，失败时把这句安装指引给用户。
   - 正常 → 继续。
0.5 **查找会话按三层递进**：① 标题 `list --filter`（标题是模型随改写的缓存，用户记的旧标题可能已不存在）；② 标题搜不到 → **正文级** `list --platform wb --contains 关键词`（扫用户原话原文）；③ 还不行 → 让用户给"最后更新时间"，按 list 的时间列（已按最后更新时间排序）锁定。找到的判据：更新时间与用户说法吻合、用户原话对题。禁止只在标题层搜不到就断言"没有这个对话"。
1. 用户没说清平台/哪段对话时，先问一句：哪个平台（zc=ZCode / wb=WorkBuddy / dsh=DeepSeek Harness）、标题关键词或 id 前缀。
2. **直接跑脚本，不要自己读数据库/解包文件**（省 token，也避免引号和编码坑）：
   ```
   py -3 -B <本技能目录>/scripts/ai_chat_export.py list --platform zc --filter 关键词
   py -3 -B <本技能目录>/scripts/ai_chat_export.py export "zc:关键词" -o exports/xxx
   ```
   - export 的 key 必须带平台前缀：`zc:` / `wb:` / `dsh:` + id 前缀或标题关键词；多命中会列清单退出，挑一条用更长前缀重跑。
3. 跑完把输出目录里的 `00_索引.md` 报给用户（标题/统计/子代理数/落盘清单），需要全文时让用户或代理去读 `主对话_*.md` 三件套（对话/用户原话/全量）。

## 参数

- `-o 目录`：输出目录（默认 `./exports/<平台>_<标题>_<id前8位>/`）。
- `--raw`：不脱敏，输出原文绝对路径（默认一定脱敏，见隐私）。
- `--artifacts`：zc 导出时附 artifacts 目录清单。
- `--no-subagents`：跳过子代理（默认自动关联并逐个导出为 `子代理NN_*.md`）。

## 产出结构

每个会话一个目录：`00_索引.md`（标题/统计/落盘文件清单）+ `主对话_{对话,用户原话,全量}.md` + `子代理NN_{对话,用户原话,全量}.md`。对话档按轮组织：用户原话 → 本轮工具/落盘摘要 → AI 收尾答复（超 3500 字截断）。

## 隐私红线（必守）

- 导出**默认脱敏**：绝对路径改写成 `%USERPROFILE%` 等环境变量形式，盘符兜底为 `<DRIVE>:`；平台数据根写 `<WB_DATA>`/`<DSH_DATA>`/`<ZCODE_DB>`。只有用户明说 `--raw` 才原文。
- 导出物如果要发给外部 AI 或别人，提醒用户：脱敏只处理路径，对话正文里的个人信息不在此技能的处理范围。
- 本技能目录与脚本内禁止写入任何具体路径/用户名；机器相关路径只允许存在用户本地配置 `%USERPROFILE%\.ai-export.json` 或环境变量。

## 路径发现（换机器可用）

环境变量 `AI_EXPORT_WB_ROOT` / `DSH_HOME` / `AI_EXPORT_ZCODE_DB` → 配置文件 `%USERPROFILE%\.ai-export.json` → 默认位置（用户主目录下的 `.workbuddy` / `.dsh` / `.zcode\cli\db\db.sqlite`，Junction 迁移不影响）→ 常见盘符有界探测（找到后自动写回配置）。

## 供其他技能调用（组合约定）

其他技能（如审阅/复盘/跨对话考证类）需要历史对话当素材时，不必整段读库：在其流程里声明"先按本技能导出，再读产物文件"。接口即上面两条命令：

1. 调用方先 `list --filter <关键词>` 拿到会话 id；
2. 再 `export "<平台>:<id前缀>" -o <工作目录>/素材` 导出；
3. 调用方之后只读产物 md（默认脱敏档即可，勿用 --raw），并把"来源：某平台会话 + 导出目录"写进自己的交付物说明。

这样组合的两个技能各管各的：本技能管"取料"，调用方管"用料"；若导出为空或找不到会话，如实报告，不要凭记忆编造对话内容。

## 坑（实测教训）

- **dsh 解包依赖 zstd**：优先用 Python 3.14+ 标准库 `compression.zstd`；旧版 Python 会自动回退第三方 `zstandard` 包，两者都没有则脚本报中文提示退出（先 `pip install zstandard`）。
- 平台差异：wb 用户原话包在 `<user_query>` 里、会重发消息（脚本已去重）；dsh 用户会话 id 带 `session-` 前缀、子代理是裸 uuid（按创建时间窗关联，10 分钟内）；zc 子代理会话就在 db 里（`parent_id` 关联），id 形如 `sess_subagent_agent_*`。
- dsh 大会话（几十 MB zstd）导出要一两分钟，属正常，别中途打断。
- 输出编码恒为 UTF-8；控制台打印中文乱码不影响写盘。
- 会话经过回溯时 zc 只导当前活跃分支由 db 顺序决定，如需废分支内容用 `--raw` 加手工查询。
