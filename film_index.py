"""Local, per-project incremental film reference index."""
import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from film_materials import MaterialError, check_job_materials, check_material_analysis, inspect_media


LABELS = {
    '禁令': ('禁令', '禁止', '禁忌', '禁用', '不得', '严禁', '不要', '不允许', 'prohibition', 'forbidden', 'do not'),
    '授权': ('授权', '肖像权', '版权', '许可', 'consent', 'license', 'permission', 'authorization'),
    '卖点': ('卖点', '优势', 'selling point', 'selling_point'),
    '案例': ('案例', '客户故事', 'case study', 'case'),
    '人物': ('人物', '角色', '人设', 'person', 'character'),
    '商品': ('商品', '产品', '服务项目', 'product'),
    '素材': ('素材', '图片', '视频', 'asset', 'media'),
}
REQUIRED = ('禁令', '授权')
TEXT = {'.txt', '.md', '.markdown', '.json', '.jsonl', '.csv', '.tsv', '.srt', '.yaml', '.yml'}
MEDIA = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.mp4', '.mov', '.mp3', '.wav', '.m4a', '.webm'}
CACHE = '.film-index.sqlite3'


def labels(value):
    value = value.lower()
    return [key for key, aliases in LABELS.items() if any(a in value for a in aliases)]


def sections(source, body):
    defaults = labels(source)
    if not body.strip():
        yield defaults or ['素材'], ''
        return
    # Keep policy sections intact, including continuation lines without keywords.
    parents = {}
    for block in re.split(r'(?m)(?=^#{1,6}\s+|^(?:商品|产品|卖点|案例|人物|素材|禁令|授权)[：:])', body):
        if not block.strip():
            continue
        first = block.splitlines()[0]
        if first.startswith('#') or re.match(r'^\w+[：:]', first):
            level = len(first) - len(first.lstrip('#')) or 7
            parents = {k: v for k, v in parents.items() if k < level}
            parents[level] = labels(re.split(r'[：:]', first)[0])
        inherited = defaults + [tag for group in parents.values() for tag in group]
        tags = list(dict.fromkeys(inherited + labels(block)))
        if any(tag in REQUIRED for tag in tags):
            yield tags, block.strip()
        else:
            for paragraph in re.split(r'\n[ \t]*\n+', block.strip()):
                yield list(dict.fromkeys(inherited + labels(paragraph))) or ['素材'], paragraph


def fail_scan(error):
    raise error


def refresh(db, root):
    previous = {name: (mtime, size) for name, mtime, size in
                db.execute('SELECT source,mtime_ns,size FROM files')}
    changed = 0
    for base, dirs, names in os.walk(root, onerror=fail_scan):
        dirs[:] = [d for d in dirs if not d.startswith('.') and
                   Path(base, d).resolve() == Path(base, d)]
        for name in names:
            path = Path(base, name)
            if name.startswith('.') or path.is_symlink() or not path.is_file():
                continue
            source = path.relative_to(root).as_posix()
            ext = path.suffix.lower()
            stat = path.stat()
            signature = stat.st_mtime_ns, stat.st_size
            if previous.pop(source, None) == signature:
                continue
            readable = ext in TEXT
            try:
                body = path.read_text(encoding='utf-8-sig') if readable else ''
            except UnicodeError:
                body = ''
            db.execute('DELETE FROM entries WHERE source=?', (source,))
            db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?)', (source, *signature))
            for pos, (tags, content) in enumerate(sections(source, body)):
                if ext in MEDIA and '素材' not in tags:
                    tags.append('素材')
                required = any(tag in REQUIRED for tag in tags)
                missing = not content and (required or ext not in MEDIA)
                db.execute('INSERT INTO entries VALUES (?,?,?,?,?,?)',
                           (source, pos, ','.join(tags), content, required, missing))
            changed += 1
    for source in previous:
        db.execute('DELETE FROM entries WHERE source=?', (source,))
        db.execute('DELETE FROM files WHERE source=?', (source,))
    return {'updated': changed, 'removed': len(previous),
            'files': db.execute('SELECT count(*) FROM files').fetchone()[0]}


def select(db, required, query='', categories=(), limit=-1):
    sql = '''SELECT source,mtime_ns,size,pos,tags,content,missing FROM entries
             JOIN files USING(source) WHERE required=?'''
    params = [required]
    if query:
        sql += " AND instr(lower(source || char(10) || content), lower(?))>0"
        params.append(query)
    if categories:
        sql += ' AND (' + ' OR '.join('instr(tags,?)>0' for _ in categories) + ')'
        params.extend(categories)
    sql += ' ORDER BY mtime_ns DESC,source,pos LIMIT ?'
    rows = db.execute(sql, [*params, limit])
    return [dict(source=name, mtime_ns=mtime, size=size, section=pos, locator=f'{name}#section={pos}',
                 categories=tags.split(','), summary=' '.join(content.split())[:160] or name,
                 content=content, needs_review=bool(missing))
            for name, mtime, size, pos, tags, content, missing in rows]


def run(root, query='', categories=(), limit=5, *, preview=False, project_key=None,
        source=None, at=None, save_card=None):
    root = Path(root).resolve(strict=True)
    cache = root / CACHE
    if cache.is_symlink() or (cache.exists() and cache.stat().st_nlink != 1):
        raise ValueError('Unsafe index')
    with closing(sqlite3.connect(cache)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS files(source TEXT PRIMARY KEY,mtime_ns INTEGER,size INTEGER)')
        db.execute('''CREATE TABLE IF NOT EXISTS entries(source TEXT,pos INTEGER,tags TEXT,
                      content TEXT,required INTEGER,missing INTEGER,PRIMARY KEY(source,pos))''')
        stats = refresh(db, root)
        required = select(db, True)
        query = query.strip()
        items = select(db, False, query, categories, limit) if query or categories else []
        missing = [tag for tag in REQUIRED if not any(tag in r['categories'] and r['content'] for r in required)]
        unread = [row[0] for row in db.execute('SELECT DISTINCT source FROM entries WHERE missing=1 ORDER BY source')]
        result = dict(stats=stats, required=required, items=items, missing_required=missing,
                      unreadable=unread, needs_review=bool(missing or unread))
        if preview or save_card:
            result['materials'] = inspect_media(db, root, project_key, query, limit, source, at, save_card)
            result['needs_review'] |= result['materials']['needs_review']
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='film-index')
    parser.add_argument('root', type=Path)
    parser.add_argument('--query', default='')
    parser.add_argument('--category', action='append', choices=LABELS, default=[])
    parser.add_argument('--limit', type=int, default=5)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--preview', action='store_true', help='Local thumbnails and evidence / 本地预览与底卡')
    mode.add_argument('--save-card', type=Path, help='Import reviewed card JSON / 保存复核底卡')
    parser.add_argument('--project-key')
    parser.add_argument('--source', help='Exact relative media path / 指定素材')
    parser.add_argument('--at', type=float, action='append', help='Video position in seconds / 补抽秒数')
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error('--limit must be nonnegative')
    try:
        if (args.source or args.at) and not args.preview:
            parser.error('--source/--at require --preview')
        print(json.dumps(run(args.root, args.query, args.category, args.limit, preview=args.preview,
                             project_key=args.project_key, source=args.source, at=args.at,
                             save_card=args.save_card), ensure_ascii=True))
    except MaterialError as exc:
        print(json.dumps(dict(error=str(exc), needs_review=True)))
        return 2
    except (OSError, ValueError, sqlite3.Error):
        print('{"error":"LOCAL_FILM_INDEX_UNAVAILABLE","needs_review":true}')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
