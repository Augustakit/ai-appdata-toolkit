# -*- coding: utf-8 -*-
"""ai_chat_export.py —— 三平台（zc=ZCode / wb=WorkBuddy / dsh=DeepSeek Harness）会话导出工具。

仅用标准库，只读不改任何源文件。隐私默认档：输出里所有本机绝对路径改写成
%USERPROFILE% 等环境变量形式（平台数据根写成 <WB_DATA>/<DSH_DATA>/<ZCODE_DB> 占位符），
加 --raw 才输出原文路径。

用法：
  py -3 ai_chat_export.py list [--platform zc|wb|dsh] [--filter 关键词]
  py -3 ai_chat_export.py export <zc|wb|dsh>:<id前缀或标题关键词> [-o 输出目录]
      [--users|--turns|--full] [--raw] [--artifacts] [--no-subagents]

路径发现优先级：环境变量（AI_EXPORT_WB_ROOT / DSH_HOME / AI_EXPORT_ZCODE_DB /
AI_EXPORT_CONFIG）→ 用户配置 %USERPROFILE%\\.ai-export.json → 默认约定位置。
约定位置也找不到时，在常见盘符做一次有界探测，找到后写回配置文件。
"""
import sys, os, json, re, sqlite3, datetime, collections, argparse

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

CONFIG_NAME = '.ai-export.json'

# ---------------------------------------------------------------- 路径发现
def config_path():
    p = os.environ.get('AI_EXPORT_CONFIG')
    if p:
        return p
    return os.path.join(os.path.expanduser('~'), CONFIG_NAME)


def load_config():
    try:
        with open(config_path(), 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(config_path(), 'w', encoding='utf-8') as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=2)
        print(f'[配置] 已把探测到的路径写入 {config_path()}')
    except Exception as e:
        print(f'[配置] 写配置失败：{e}')


def _default(name):
    return os.path.join(os.path.expanduser('~'), name)


def _bounded_probe(rel_markers, max_depth=5):
    """在常见盘符根下做有界探测：找包含任一标记子目录/文件的目录。"""
    roots = []
    for d in 'CDEFG':
        p = f'{d}:\\'
        if os.path.isdir(p):
            roots.append(p)
    hits = []
    for root in roots:
        try:
            entries = os.listdir(root)
        except OSError:
            continue
        for e in entries:
            if any(m.lower() in e.lower() for m in rel_markers):
                hits.append(os.path.join(root, e))
    return hits


def discover(platform):
    """返回该平台数据根；找不到返回 None。"""
    cfg = load_config()
    key = {'wb': 'wb_root', 'dsh': 'dsh_root', 'zc': 'zcode_db'}[platform]
    envk = {'wb': 'AI_EXPORT_WB_ROOT', 'dsh': 'DSH_HOME', 'zc': 'AI_EXPORT_ZCODE_DB'}[platform]

    def valid(v):
        if not v or not os.path.exists(v):
            return False
        if platform == 'zc':
            return os.path.isfile(v)
        return os.path.isdir(v)

    # 1) 环境变量  2) 配置文件  3) 默认约定位置
    candidates = [os.environ.get(envk), cfg.get(key)]
    if platform == 'wb':
        candidates.append(_default('.workbuddy'))
    elif platform == 'dsh':
        candidates.append(_default('.dsh'))
    elif platform == 'zc':
        candidates.append(os.path.join(_default('.zcode'), 'cli', 'db', 'db.sqlite'))
    for c in candidates:
        if valid(c):
            return c

    # 4) 有界探测（仅目录型平台；zcode 库太小众，直接报错）
    if platform == 'zc':
        return None
    markers = ['.workbuddy'] if platform == 'wb' else ['.dsh', 'DeepSeek Harness']
    for hit in _bounded_probe(markers):
        base = hit if platform == 'wb' or os.path.isdir(
            os.path.join(hit, 'sessions')) else os.path.join(hit, '.dsh')
        if valid(base):
            cfg[key] = base
            save_config(cfg)
            return base
    return None


# ---------------------------------------------------------------- 隐私脱敏
class Sanitizer:
    def __init__(self):
        self.rules = []  # (原文绝对路径, 占位符)，长路径优先
        for var in ('USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP',
                    'ProgramFiles', 'ProgramData', 'HOMEDRIVE', 'HOMEPATH'):
            v = os.environ.get(var)
            if v and len(v) > 3:
                self.rules.append((v, f'%{var}%'))
        # 平台数据根：配置显式指定的优先，再叠加 discover() 实际解析到的（含 junction 真实目标及其父目录）
        cfg = load_config()
        root_rules = []
        for tag, key, plat in (('<WB_DATA>', 'wb_root', 'wb'), ('<DSH_DATA>', 'dsh_root', 'dsh')):
            found = set()
            if cfg.get(key):
                found.add(os.path.abspath(cfg[key]))
            r = discover(plat)
            if r:
                found.add(os.path.abspath(r))
            for f in list(found):
                real = os.path.realpath(f)
                found.add(real)
                parent = os.path.dirname(real)
                if len(parent) > 3:  # 根目录的父目录也纳入（数据根常以子目录形式藏在命名目录下）
                    found.add(parent)
            for f in found:
                root_rules.append((f, tag))
        zdb = discover('zc')
        if zdb:
            root_rules.append((os.path.dirname(os.path.realpath(zdb)), '<ZCODE_DB>'))
        self.rules.extend(root_rules)
        self.rules.sort(key=lambda r: -len(r[0]))
        # 双反斜杠变体（消息文本里常见 C:\\Users\\... 转义形态），与单反斜杠一样长优先
        for raw, tag in list(self.rules):
            if '\\' in raw:
                self.rules.append((raw.replace('\\', '\\\\'), tag))
        self.rules.sort(key=lambda r: -len(r[0]))

    def path(self, s):
        """对一段文本做路径脱敏。"""
        if s is None:
            return s
        s = str(s)
        for raw, tag in self.rules:
            if raw in s:
                s = s.replace(raw, tag)
        # 兜底：仍残留的 X:\ 盘符路径 → <DRIVE>:
        s = re.sub(r'(?<![A-Za-z0-9%<])[A-Z]:\\', lambda m: '<DRIVE>:' + os.sep, s)
        return s


# ---------------------------------------------------------------- 通用构建器
SYS_RE = re.compile(r'<system-reminder.*?</system-reminder>', re.S)
UQ_RE = re.compile(r'<user_query>(.*?)</user_query>', re.S)
WRITE_TOOLS = {'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'write', 'edit',
               'apply_patch', 'str_replace_editor'}


def ms2local(ms):
    if not ms:
        return '?'
    try:
        ms = float(ms)
        if ms > 1e12:  # 毫秒
            return datetime.datetime.fromtimestamp(ms / 1000).strftime('%Y-%m-%d %H:%M:%S')
        return datetime.datetime.fromtimestamp(ms).strftime('%Y-%m-%d %H:%M:%S')  # 秒
    except Exception:
        return '?'


def brief_args(raw, cap=170):
    if raw is None:
        return ''
    if isinstance(raw, (dict, list)):
        a, s = raw, json.dumps(raw, ensure_ascii=False)
    else:
        s = str(raw)
        try:
            a = json.loads(s)
        except Exception:
            a = None
    if isinstance(a, dict):
        for k in ('file_path', 'path', 'filePath', 'target_file', 'fileName', 'filename'):
            if k in a and isinstance(a[k], str):
                extra = ''
                if 'old_string' in a or 'new_string' in a:
                    extra = f"  [old {len(str(a.get('old_string', '')))} → new {len(str(a.get('new_string', '')))} 字]"
                elif isinstance(a.get('content'), str):
                    extra = f"  [content {len(a['content'])} 字]"
                return (a[k] + extra)[-cap:]
        for k in ('skill', 'command', 'pattern', 'query', 'url', 'description', 'question', 'prompt', 'title'):
            if k in a and isinstance(a[k], str) and a[k].strip():
                return f'{k}={a[k].replace(chr(10), " ⏎ ")[:cap]}'
        return s.replace('\n', ' ⏎ ')[:cap]
    return s.replace('\n', ' ⏎ ')[:cap]


class Builder:
    """按轮次汇总一个会话（主对话或子代理），输出 markdown 三档。"""

    def __init__(self, title, sanitizer=None, raw=False):
        self.title = title
        self.san = sanitizer
        self.raw = raw
        self.users, self.full, self.turns = [], [], []
        self.n_user = self.n_asst = self.n_tool = 0
        self.seen = {}
        self.tool_names = collections.Counter()
        self.file_hits = collections.Counter()  # 落盘文件清单
        self.cur = None
        self.first = self.last = None

    def _ts(self, ms):
        t = ms2local(ms)
        if t != '?':
            if self.first is None:
                self.first = t
            self.last = t
        return t

    def _p(self, s):
        return s if (self.raw or self.san is None) else self.san.path(s)

    def _flush(self):
        c = self.cur
        if not c:
            return
        files = '；'.join(self._p(k) for k in c['files']) or '（未改文件）'
        body = f"\n## 用户 {c['uid']}（{c['ts']}）\n\n{c['text']}\n\n"
        body += f"> 本轮工具 {c['ntool']} 次 / 助手正文 {c['nai']} 条；落盘：{files}\n"
        if c['ai_last']:
            a = c['ai_last'][1]
            if len(a) > 3500:
                a = a[:3500] + f'\n…（收尾答复共 {len(c["ai_last"][1])} 字，已截断）'
            body += f"\n**AI 收尾**（{c['ai_last'][0]}）：\n\n{a}\n"
        else:
            body += '\n**AI 收尾**：（本轮无正文，只有工具调用或被中断）\n'
        self.turns.append(body)

    def user(self, ts, text, tag=''):
        text = (text or '').strip()
        if not text:
            return
        key = re.sub(r'\s+', ' ', text)[:400]
        if key in self.seen:
            self.seen[key] += 1
            self.full.append(f'\n[{ts}] USER（重发第{self.seen[key]}次，已去重）\n')
            return
        self.seen[key] = 1
        self._flush()
        self.n_user += 1
        self.cur = {'uid': f'U{self.n_user:03d}', 'ts': ts, 'text': text,
                    'files': [], 'ntool': 0, 'nai': 0, 'ai_last': None}
        head = f'\n## {self._p(tag + " ") if tag else ""}[U{self.n_user:03d}] {ts}\n\n'
        self.users.append(head + text + '\n')
        self.full.append(head + text + '\n')

    def compact(self, ts, text, cap=400):
        self.full.append(f'\n[{ts}] 【上下文压缩摘要】（自动生成，非用户原话）\n'
                         + (text or '').strip()[:cap] + '\n')

    def asst(self, ts, text, cap=6000):
        text = (text or '').strip()
        if not text:
            return
        self.n_asst += 1
        if self.cur is not None:
            self.cur['nai'] += 1
            self.cur['ai_last'] = (ts, text)
        if len(text) > cap:
            text = text[:cap] + f'\n…（本条共 {len(text)} 字，已截断）'
        self.full.append(f'\n[{ts}] AI：\n{text}\n')

    def tool(self, ts, name, args):
        self.n_tool += 1
        self.tool_names[name or '?'] += 1
        fp = None
        if isinstance(args, dict):
            for k in ('file_path', 'path', 'filePath', 'target_file'):
                if isinstance(args.get(k), str):
                    fp = args[k]
                    break
        if name in WRITE_TOOLS and fp:
            fp = self._p(fp)
            self.file_hits[fp] += 1
            if self.cur is not None and fp not in self.cur['files']:
                self.cur['files'].append(fp)
        self.full.append(f'  - ⚙ `{name}`: {self._p(brief_args(args))}\n')

    def done(self, outdir, slug, meta_lines):
        self._flush()
        os.makedirs(outdir, exist_ok=True)

        def fin(t):
            return t if self.raw or self.san is None else self.san.path(t)

        stat = (f'- 用户原话 {self.n_user} 条 / 助手正文 {self.n_asst} 条 / 工具调用 {self.n_tool} 次\n'
                f'- 首条：{self.first or "?"}　末条：{self.last or "?"}\n'
                f'- 工具分布：{json.dumps(dict(self.tool_names.most_common(25)), ensure_ascii=False)}\n')
        with open(os.path.join(outdir, f'{slug}_对话.md'), 'w', encoding='utf-8') as fh:
            fh.write(fin(f'# {self.title}\n\n' + '\n'.join(meta_lines) + '\n\n' + stat + '\n---\n'
                     + ''.join(self.turns)))
        with open(os.path.join(outdir, f'{slug}_用户原话.md'), 'w', encoding='utf-8') as fh:
            fh.write(fin(f'# {self.title} —— 用户原话全文\n\n' + '\n'.join(meta_lines) + '\n' + stat
                     + '\n---\n' + ''.join(self.users)))
        with open(os.path.join(outdir, f'{slug}_全量.md'), 'w', encoding='utf-8') as fh:
            fh.write(fin(f'# {self.title} —— 全量流水（含工具）\n\n' + '\n'.join(meta_lines) + '\n'
                     + stat + '\n---\n' + ''.join(self.full)))
        return stat


def slugify(s, cap=40):
    s = re.sub(r'[\\/:*?"<>|\s]+', '_', (s or 'untitled')).strip('_')
    return s[:cap] or 'untitled'


# ---------------------------------------------------------------- ZCode
def zcode_sessions(db):
    con = sqlite3.connect('file:' + db.replace('\\', '/') + '?mode=ro', uri=True)
    cols = [r[1] for r in con.execute('PRAGMA table_info(session)')]
    pick = [c for c in ('id', 'title', 'directory', 'parent_id', 'task_type',
                        'time_created', 'time_updated') if c in cols]
    rows = con.execute(f"SELECT {','.join(pick)} FROM session ORDER BY rowid DESC").fetchall()
    con.close()
    out = []
    for r in rows:
        d = dict(zip(pick, r))
        out.append({'platform': 'zc', 'id': d.get('id'), 'title': d.get('title') or '(无标题)',
                    'directory': d.get('directory'),
                    'parent': d.get('parent_id') or None,
                    'subagent': (d.get('task_type') == 'subagent_child') or bool(d.get('parent_id')),
                    'time': ms2local(d.get('time_created') or d.get('time_updated'))})
    return out


def do_export_zcode(sid, outdir, b, artifacts=False):
    root = discover('zc')
    con = sqlite3.connect('file:' + root.replace('\\', '/') + '?mode=ro', uri=True)
    rows = con.execute('SELECT id, data, sequence, time_created FROM message WHERE session_id=? ORDER BY sequence',
                       (sid,)).fetchall()
    parts = collections.defaultdict(list)
    for mid, data, seq in con.execute('SELECT message_id, data, sequence FROM part WHERE session_id=? ORDER BY sequence, id',
                                      (sid,)).fetchall():
        parts[mid].append(json.loads(data))
    for mid, data, seq, tc in rows:
        env = json.loads(data)
        role = env.get('role')
        ts = b._ts(tc)
        if role == 'user':
            txt = '\n'.join(p['text'] for p in parts.get(mid, [])
                            if p.get('type') == 'text' and p.get('text'))
            clean = SYS_RE.sub('', txt).strip()
            if clean and not clean.startswith('<total_tokens>') \
                    and 'This session is being continued' not in clean[:80] \
                    and not clean.startswith('# Environment') \
                    and not clean.startswith('<system-reminder'):
                b.user(ts, clean)
            elif 'This session is being continued' in clean[:200]:
                b.compact(ts, clean, 600)
        elif role == 'assistant':
            for p in parts.get(mid, []):
                pt = p.get('type')
                if pt == 'text' and p.get('text'):
                    b.asst(ts, p['text'])
                elif pt == 'tool':
                    st = p.get('state') or {}
                    b.tool(ts, p.get('tool'), st.get('input'))
                    if p.get('tool') and re.search(r'ask|question', p['tool'], re.I):
                        b.full.append('     ↳ 【用户对提问工具的回答】'
                                      + str(st.get('output')).replace('\n', ' ⏎ ')[:2500] + '\n')
    con.close()
    if artifacts:
        art = os.path.join(os.path.dirname(root), '..', 'artifacts', sid)
        for base in (art,):
            base = os.path.normpath(base)
            if os.path.isdir(base):
                b.full.append(f'\n【artifacts 目录】{b._p(base)}\n')
                for dp, dn, fn in os.walk(base):
                    for f in fn:
                        b.full.append(f'  - {b._p(os.path.join(dp, f))}\n')


# ---------------------------------------------------------------- WorkBuddy
def wb_root():
    r = discover('wb')
    if not r:
        sys.exit('[wb] 未找到 WorkBuddy 数据根；设环境变量 AI_EXPORT_WB_ROOT 或配置文件后重试。')
    return os.path.join(r, 'projects') if os.path.isdir(os.path.join(r, 'projects')) else r


def wb_find(sid8):
    hits = []
    for dp, dn, fn in os.walk(wb_root()):
        if os.sep + 'subagents' in dp:
            continue
        for f in fn:
            if f.startswith(sid8) and f.endswith('.jsonl'):
                hits.append(os.path.join(dp, f))
    return hits


def wb_title_of(path, cap=65536):
    """快速在 jsonl 里找 aiTitle（大文件只扫尾部 cap 字节内，找不到再全扫）。"""
    size = os.path.getsize(path)
    for chunk_off in (max(0, size - cap), 0):
        with open(path, 'rb') as fh:
            fh.seek(chunk_off)
            blob = fh.read(cap + 4096).decode('utf-8', 'replace')
        m = re.search(r'"aiTitle":"((?:[^"\\]|\\.)*)"', blob)
        if m:
            return json.loads('"' + m.group(1) + '"')
        if chunk_off == 0:
            break
    return None


def wb_sessions():
    out = []
    for dp, dn, fn in os.walk(wb_root()):
        if os.sep + 'subagents' in dp:
            continue
        for f in fn:
            if f.endswith('.jsonl'):
                p = os.path.join(dp, f)
                out.append({'platform': 'wb', 'id': f[:36], 'title': wb_title_of(p) or '(无标题)',
                            'directory': dp, 'time': ms2local(os.path.getctime(p))})
    return out


def _wb_iter(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def do_export_workbuddy(path, outdir, b, sub=True):
    pending_call = {}
    compact_n = 0
    for d in _wb_iter(path):
        t = d.get('timestamp')
        ts = b._ts(t)
        typ = d.get('type')
        if typ == 'ai-title':
            continue
        if typ == 'message':
            txt = '\n'.join(c.get('text', '') for c in (d.get('content') or [])
                            if isinstance(c, dict) and c.get('text'))
            if d.get('role') == 'user':
                if '<conversation_history_summary>' in txt:
                    compact_n += 1
                    b.compact(ts, txt)
                    continue
                m = UQ_RE.search(txt)
                if m:
                    b.user(ts, m.group(1))
                else:
                    clean = SYS_RE.sub('', txt).strip()
                    if clean and not clean.startswith('<'):
                        b.user(ts, clean, '[非user_query包裹]')
            elif d.get('role') == 'assistant':
                b.asst(ts, txt)
        elif typ == 'function_call':
            b.tool(ts, d.get('name'), d.get('arguments'))
            cid = d.get('callId')
            if d.get('name') and re.search(r'ask|question|popup|confirm', d['name'], re.I):
                pending_call[cid] = ts
        elif typ == 'function_call_result':
            cid = d.get('callId')
            if cid in pending_call:
                o = d.get('output') or {}
                ot = o.get('text') if isinstance(o, dict) else str(o)
                b.full.append('     ↳ 【用户对提问工具的回答】'
                              + str(ot).replace('\n', ' ⏎ ')[:2500] + '\n')
    if sub:
        sub_dir = os.path.join(os.path.dirname(path), 'subagents')
        return sorted(glob_iglob(sub_dir)) if os.path.isdir(sub_dir) else []
    return []


def glob_iglob(sub_dir):
    import glob
    return sorted(glob.glob(os.path.join(sub_dir, 'agent-*.jsonl')))


# ---------------------------------------------------------------- DSH
def dsh_base():
    r = discover('dsh')
    if not r:
        sys.exit('[dsh] 未找到 DSH 数据根；设环境变量 DSH_HOME 后重试。')
    return r


def dsh_sessions():
    base = dsh_base()
    cache = os.path.join(base, 'storages', 'session_projcache', 'sessions')
    out = []
    if os.path.isdir(cache):
        for f in os.listdir(cache):
            if not f.endswith('.json'):
                continue
            sid = f[:-5]
            try:
                with open(os.path.join(cache, f), 'r', encoding='utf-8') as fh:
                    d = json.load(fh)
                rec = d.get('record') or {}
                rows = rec.get('rows') or {}
                title = ((rows.get('title') or {}).get('val')) or '(无标题)'
                created = ((rec.get('identity') or {}).get('createdAt')) or 0
            except Exception:
                title, created = '(读取失败)', 0
            # DSH 约定：用户会话 id 带 session- 前缀；裸 uuid 一律是子代理
            is_sub = not sid.startswith('session-')
            out.append({'platform': 'dsh', 'id': sid, 'title': title,
                        'parent': None, 'subagent': is_sub, 'created': created,
                        'directory': base,
                        'time': ms2local(created) if created else ms2local(os.path.getctime(os.path.join(cache, f)))})
    return out


def dsh_find_session_file(sid):
    base = os.path.join(dsh_base(), 'sessions')
    for dp, dn, fn in os.walk(base):
        if os.path.basename(dp) == sid:
            for f in fn:
                if f.startswith('session.') and f.endswith('.jsonl.zstd'):
                    return os.path.join(dp, f)
    return None


def do_export_dsh(sid, outdir, b, sub=True):
    try:
        import compression.zstd  # Python 3.14+ 标准库
    except ImportError:
        compression = None
        try:
            import zstandard
        except ImportError:
            sys.exit('[dsh] 需要 Python 3.14+（内置 compression.zstd），或先 pip install zstandard 再重试。')

    def _zopen(path):
        if compression is not None:
            return compression.zstd.open(path, 'rb')
        return zstandard.ZstdDecompressor().stream_reader(open(path, 'rb'))

    path = dsh_find_session_file(sid)
    if not path:
        print(f'[dsh] 找不到会话文件：{sid}')
        return []
    spawn_times = []
    with _zopen(path) as fh:
        for raw in fh:
            line = raw.decode('utf-8', 'replace').strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            typ, data = d.get('type'), d.get('data') or {}
            ts = b._ts(d.get('time'))
            if typ == 'session/title':
                continue
            elif typ == 'user/message':
                if (data.get('source') or {}).get('kind') != 'user':
                    continue
                txt = '\n'.join(c.get('text', '') for c in (data.get('content') or [])
                                if isinstance(c, dict) and c.get('text'))
                b.user(ts, txt)
            elif typ == 'assistant/message':
                for c in ((data.get('message') or {}).get('content') or []):
                    if isinstance(c, dict) and c.get('type') == 'text' and c.get('text'):
                        b.asst(ts, c['text'])
            elif typ == 'tool/call':
                b.tool(ts, data.get('name'), data.get('arguments'))
                if (data.get('name') or '') in ('subagent', 'agent', 'spawn_agent'):
                    spawn_times.append(d.get('time') or 0)
            elif typ == 'tool/result':
                msg = data.get('message') or {}
                if (msg.get('source') or {}).get('kind') in ('user', 'question', 'ask'):
                    txt = '\n'.join(c.get('text', '') for c in (msg.get('content') or [])
                                    if isinstance(c, dict) and c.get('text'))
                    b.full.append('     ↳ 【用户对提问工具的回答】'
                                  + txt.replace('\n', ' ⏎ ')[:2500] + '\n')
            elif typ == 'compaction/summary':
                b.compact(ts, json.dumps(data, ensure_ascii=False))
            elif typ in ('subagent/start', 'agent/start') or 'subagent' in typ:
                ps = data.get('sessionID') or data.get('sessionId') or data.get('id')
                if ps:
                    spawn_times.append((d.get('time') or 0, ps))
    subs = []
    if sub:
        # 子代理会话：裸 uuid 且创建时间落在任一次 subagent 调用前后 10 分钟内
        subs = _dsh_children(s['id'] if False else sid, spawn_times)
    return subs


def _dsh_children(sid, spawn_times, window_ms=600_000):
    hits = []
    for s in dsh_sessions():
        if not s.get('subagent'):
            continue
        if spawn_times:
            ok = any(abs((s.get('created') or 0) - (t[0] if isinstance(t, tuple) else t)) <= window_ms
                     for t in spawn_times)
            if not ok:
                continue
        hits.append(s['id'])
    return hits


# ---------------------------------------------------------------- 导出主流程
def find_sessions(key):
    """key 形如 zc:xxx / wb:xxx / dsh:xxx；xxx 为 id 前缀或标题关键词。"""
    plat, _, kw = key.partition(':')
    plat = plat.lower()
    if plat not in ('zc', 'wb', 'dsh'):
        print('平台前缀必须是 zc: / wb: / dsh:')
        sys.exit(2)
    if plat == 'zc':
        all_s = zcode_sessions(discover('zc'))
    elif plat == 'wb':
        all_s = wb_sessions()
    else:
        all_s = [s for s in dsh_sessions() if not s.get('subagent')]
    if plat == 'zc':  # 子代理不混进主列表
        all_s = [s for s in all_s if not s.get('subagent')]
    if not kw:
        return plat, all_s
    low = kw.lower()
    by_id = [s for s in all_s if s['id'].lower().startswith(low)]
    if by_id:
        return plat, by_id
    return plat, [s for s in all_s if low in s['title'].lower()]


def cmd_list(args):
    if args.platform:
        plat, all_s = find_sessions(args.platform + ':')
    else:
        all_s = []
        for p in ('zc', 'wb', 'dsh'):
            try:
                all_s += find_sessions(p + ':')[1]
            except SystemExit:
                pass
        all_s.sort(key=lambda s: s.get('time') or '', reverse=True)
    if args.filter:
        low = args.filter.lower()
        all_s = [s for s in all_s if low in s['title'].lower() or low in s['id'].lower()]
    for s in all_s:
        mark = '[子代理] ' if s.get('parent') else ''
        print(f"{s['platform']}\t{s['id']}\t{s.get('time') or '?'}\t{mark}{s['title'][:70]}")
    print(f'-- 共 {len(all_s)} 条', file=sys.stderr)


def cmd_export(args):
    san = None if args.raw else Sanitizer()
    plat, hits = find_sessions(args.key)
    if not hits:
        sys.exit('没有匹配的会话；用 list --filter 先查标题。')
    if len(hits) > 1 and not args.yes:
        print(f'匹配到 {len(hits)} 条，请用更长的 id 前缀或标题关键词：')
        for s in hits[:30]:
            print(f"  {s['platform']}:{s['id'][:40]}\t{s['title'][:60]}")
        sys.exit(2)
    s = hits[0]
    print(f"[导出] {s['platform']}:{s['id']}  {s['title']}")
    b = Builder(s['title'], san, args.raw)
    outdir = args.output or os.path.join('exports', f"{plat}_{slugify(s['title'])}_{s['id'][:8]}")
    meta = [f"- 平台：{plat}　会话 id：`{s['id']}`", f"- 机器标题：{s['title']}"]
    if plat == 'zc':
        do_export_zcode(s['id'], outdir, b, artifacts=args.artifacts)
        subs = [x for x in zcode_sessions(discover('zc'))
                if x.get('parent') == s['id']] if not args.no_subagents else []
        for i, x in enumerate(subs, 1):
            sb = Builder(f"{s['title']} · 子代理{i}", san, args.raw)
            do_export_zcode(x['id'], outdir, sb)
            sb.done(outdir, f'子代理{i:02d}', [f'- 子代理 id：`{x["id"]}`'])
            print(f'  [子代理{i}] 用户 {sb.n_user} / 工具 {sb.n_tool}')
        meta.append(f'- 子代理：{len(subs)} 个')
    elif plat == 'wb':
        paths = wb_find(s['id'][:8])
        if not paths:
            sys.exit('找不到 wb 会话文件。')
        subs = do_export_workbuddy(paths[0], outdir, b, sub=not args.no_subagents)
        meta.append(f"- 源文件：{b._p(paths[0])}")
        for i, sp in enumerate(subs, 1):
            sb = Builder(f"{s['title']} · 子代理{i}（{os.path.basename(sp)[:20]}）", san, args.raw)
            do_export_workbuddy(sp, outdir, sb, sub=False)
            sb.done(outdir, f'子代理{i:02d}', [f'- 来源：{b._p(sp)}'])
            print(f'  [子代理{i}] 用户 {sb.n_user} / 工具 {sb.n_tool}')
        meta.append(f'- 子代理：{len(subs)} 个')
    else:
        subs = do_export_dsh(s['id'], outdir, b, sub=not args.no_subagents)
        for i, cid in enumerate(subs, 1):
            sb = Builder(f"{s['title']} · 子代理{i}", san, args.raw)
            do_export_dsh(cid, outdir, sb, sub=False)
            sb.done(outdir, f'子代理{i:02d}', [f'- 子代理 id：`{cid}`'])
            print(f'  [子代理{i}] 用户 {sb.n_user} / 工具 {sb.n_tool}')
        meta.append(f'- 子代理：{len(subs)} 个')
    stat = b.done(outdir, '主对话', meta)
    # 落盘文件清单并入索引
    idx = [f'# 导出索引：{s["title"]}', ''] + meta + ['', '## 统计', stat]
    if b.file_hits:
        idx += ['', '## 落盘文件清单（写入/编辑过的文件，按次数）']
        idx += [f'- {k}（{v} 次）' for k, v in b.file_hits.most_common(200)]
    with open(os.path.join(outdir, '00_索引.md'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(idx) + '\n')
    print(f'[完成] 输出目录：{outdir if args.raw else san.path(outdir)}')
    print(stat)


def main():
    ap = argparse.ArgumentParser(description='三平台 AI 会话导出（默认路径脱敏）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    lp = sub.add_parser('list', help='列出会话')
    lp.add_argument('--platform', choices=['zc', 'wb', 'dsh'])
    lp.add_argument('--filter')
    lp.set_defaults(fn=cmd_list)
    ep = sub.add_parser('export', help='导出会话')
    ep.add_argument('key', help='形如 zc:关键词 / wb:id前缀 / dsh:标题关键词')
    ep.add_argument('-o', '--output')
    g = ep.add_mutually_exclusive_group()
    g.add_argument('--users', action='store_true', help='只看用户原话（仍是三件套之一，默认全生成）')
    g.add_argument('--full', action='store_true', help='提示输出全量档')
    ep.add_argument('--raw', action='store_true', help='不脱敏，输出原文路径')
    ep.add_argument('--artifacts', action='store_true', help='并列出 zc artifacts 目录清单')
    ep.add_argument('--no-subagents', action='store_true')
    ep.add_argument('--yes', action='store_true', help='多命中时直接取第一条')
    ep.set_defaults(fn=cmd_export)
    args = ap.parse_args()
    args.fn(args)


if __name__ == '__main__':
    main()
