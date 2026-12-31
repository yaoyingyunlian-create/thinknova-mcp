"""Local review only. Frames are evidence, never automatic consent or product claims."""
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

VIDEO = {'.mp4', '.mov', '.webm'}
IMAGE = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
MAX_FRAMES = 12
FIELDS = {'product': ('user', 'scene', 'steps', 'working_state', 'visible_change'),
          'service': ('venue', 'method', 'steps', 'visible_result')}
ACTIONS = {
    'ready': 'continue / 继续',
    'degraded': 'Check library; use confirmed facts only, omit unsupported steps / 回查资料库，仅用已确认事实，不虚构步骤',
    'blocked': 'Remove the affected reference or verify rights and evidence before quoting / 移除问题素材或复核授权及证据后再报价',
}


class MaterialError(ValueError):
    pass


def require(ok, reason='evidence_invalid'):
    if not ok:
        raise MaterialError(reason)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def digest(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def local(root, source):
    require(text(source))
    path = root / source
    require(path.is_relative_to(root) and path.resolve() == path and path.is_file()
            and path.relative_to(root).as_posix() == source
            and all(not part.startswith('.') for part in Path(source).parts)
            and path.suffix.lower() in VIDEO | IMAGE)
    require(path.stat().st_nlink == 1)
    return path


def media(tool, *args):
    executable = os.environ.get(tool.upper()) or tool
    cmd = [executable, '-v', 'error', '-protocol_whitelist', 'file',
           '-format_whitelist', 'mov,matroska_webm,matroska,image2,jpeg_pipe,png_pipe,webp_pipe,gif',
           *args]
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=25).stdout


def positions(path, at):
    if path.suffix.lower() in IMAGE:
        require(not at)
        return [0]
    raw = media('ffprobe', '-select_streams', 'V:0', '-show_entries',
                'stream=duration,index:format=duration', '-of', 'json', str(path))
    info = json.loads(raw)
    require(info.get('streams'))
    seconds = float(info['streams'][0].get('duration') or info.get('format', {}).get('duration', 0))
    require(math.isfinite(seconds) and seconds > 0)
    if at:
        require(len(at) <= MAX_FRAMES and all(0 <= x < seconds for x in at))
        return sorted({int(x * 1000) for x in at})
    interval = max(3.0, seconds / MAX_FRAMES)
    return [int(i * interval * 1000) for i in range(MAX_FRAMES) if i * interval < seconds]


def _preview_node(path, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    require(not (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    require(stat.S_ISDIR(info.st_mode) if directory else
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    require(path.resolve(strict=True) == path)
    return True


def _fits_preview(path):
    # MAX_PATH includes the terminating NUL and counts UTF-16 code units.
    return len(str(path).encode('utf-16-le')) < 520


def _short_preview(root, sha, ms, value=''):
    key = hashlib.sha256(f'{sha}:{ms}:{value}'.encode('ascii')).hexdigest()
    dest = root / '.fp' / (key[:24] + '.jpg')
    require(_fits_preview(dest), 'preview_unreadable')
    return dest


def _preview_paths(root, sha, ms):
    require(type(ms) is int and ms >= 0 and re.fullmatch('[0-9a-f]{64}', sha))
    for name in ('.film-previews', '.film-previews-fallback'):
        dest = root / name / f'{sha}-{ms}.jpg'
        if not _fits_preview(dest):
            yield _short_preview(root, sha, ms)
            break
        yield dest


def _find_preview(root, sha, ms, proof):
    writable = []
    mismatch = False
    for dest in _preview_paths(root, sha, ms):
        try:
            if not _preview_node(dest.parent, directory=True) or not _preview_node(dest):
                writable.append(dest)
            elif proof:
                if digest(dest) == proof:
                    return dest, writable, None
                mismatch = True
        except OSError:
            continue
    return None, writable, 'evidence_invalid' if mismatch else 'preview_unreadable'


def _write_preview(dest, data, proof):
    folder = dest.parent
    if not _preview_node(folder, directory=True):
        # On Windows 0700 creates a private ACL instead of inheriting the library ACL.
        folder.mkdir(mode=0o777 if os.name == 'nt' else 0o700, exist_ok=True)
    require(_preview_node(folder, directory=True) and not _preview_node(dest))
    tmp = tempfile.NamedTemporaryFile(dir=folder, delete=False)
    try:
        with tmp:
            tmp.write(data)
        require(_preview_node(folder, directory=True) and _preview_node(Path(tmp.name)))
        require(not _preview_node(dest))
        if os.name == 'nt':
            os.rename(tmp.name, dest)  # Windows refuses to overwrite a racing writer.
        else:
            os.link(tmp.name, dest)
    finally:
        if _preview_node(folder, directory=True):
            Path(tmp.name).unlink(missing_ok=True)
    require(_preview_node(folder, directory=True) and _preview_node(dest) and digest(dest) == proof)


def _extract_preview(root, path, sha, ms):
    seek = ['-ss', str(ms / 1000)] if ms else []
    data = media('ffmpeg', *seek, '-i', str(path), '-map', '0:V:0',
                 '-frames:v', '1', '-vf', 'scale=640:640:force_original_aspect_ratio=decrease',
                 '-f', 'image2pipe', '-c:v', 'mjpeg', 'pipe:1')
    require(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'))
    value = hashlib.sha256(data).hexdigest()
    require(digest(local(root, path.relative_to(root).as_posix())) == sha)
    return data, value


def frame(db, root, path, sha, ms, *, repair=True):
    row = db.execute('SELECT hash FROM previews WHERE sha=? AND ms=?', (sha, ms)).fetchone()
    proof = row and row[0]
    dest, writable, reason = _find_preview(root, sha, ms, proof)
    if dest:
        return dest, proof
    require(writable and reason != 'evidence_invalid', reason)
    # An encoder-specific JPEG is a cache, not a replacement for the reviewed
    # receipt. Verify it against fresh extraction, never a sidecar or filename.
    require(repair or any(_preview_node(target.parent, directory=True) for target in writable)
            or _preview_node(root / '.fp', directory=True), reason)
    data, value = _extract_preview(root, path, sha, ms)
    if row and proof != value:
        variants = []
        for target in writable:
            variant = target.with_suffix(f'.{value[:16]}.rebuilt.jpg')
            if not _fits_preview(variant) or target.parent.name == '.fp':
                variant = _short_preview(root, sha, ms, value)
            variants.append(variant)
            # Older installations used the entire second hash. Read, never rewrite.
            legacy = target.with_suffix(f'.{value}.rebuilt.jpg')
            for saved in (variant, legacy):
                if saved == legacy and not _fits_preview(saved):
                    continue
                try:
                    if _preview_node(saved.parent, directory=True) and _preview_node(saved):
                        require(digest(saved) == value)
                        return saved, proof
                except OSError:
                    continue
        writable = list(dict.fromkeys(variants))
    require(repair, reason)
    for dest in writable:
        try:
            _write_preview(dest, data, value)
        except OSError:
            continue
        if not row:
            db.execute('INSERT INTO previews VALUES (?,?,?)', (sha, ms, value))
        return dest, proof if row else value
    raise MaterialError('preview_unreadable')


def binding(item):
    require(isinstance(item, dict) and text(item.get('source')) and text(item.get('sha256'))
            and type(item.get('at_ms')) is int and item['at_ms'] >= 0)
    return item['source'], item['sha256'], item['at_ms']


def verify(db, root, item, hashes, *, repair=False):
    source, sha, ms = binding(item)
    try:
        path = local(root, source)
        if path not in hashes:
            hashes[path] = digest(path)
    except OSError:
        raise MaterialError('source_unreadable') from None
    require(hashes[path] == sha)
    row = db.execute('SELECT hash FROM previews WHERE sha=? AND ms=?', (sha, ms)).fetchone()
    require(row and item.get('preview_sha256') == row[0])
    try:
        frame(db, root, path, sha, ms, repair=repair)
    except (OSError, subprocess.SubprocessError):
        raise MaterialError('preview_unreadable') from None
    return 'image' if path.suffix.lower() in IMAGE else 'video'


def permission(card):
    if card.get('authorized') is not True or not text(card.get('authorization_source')):
        return 'authorization_missing'
    if card.get('privacy_checked') is not True:
        return 'privacy_unverified'


def complete(card):
    facts = card['facts']
    return all(text(facts.get(key)) for key in FIELDS[card['kind']])


def requires_material_analysis(job):
    if job.get('writing_policy_revision') != '92' or job.get('writing_checks_revision') != '93':
        return False
    from quality91 import writing93
    return writing93(job)


def analysis_gaps(analysis):
    """Only local provenance, never a semantic judgement about the supplied text."""
    if not isinstance(analysis, dict) or analysis.get('kind') not in ('product', 'service'):
        return ['kind']
    fields = FIELDS[analysis['kind']]
    facts, sources = analysis.get('facts'), analysis.get('fact_sources')
    if not isinstance(facts, dict) or not isinstance(sources, dict):
        return ['facts', 'fact_sources']
    gaps = []
    if (facts.keys() | sources.keys()) - set(fields):
        gaps.append('unsupported_fields')
    for key in fields:
        if not text(facts.get(key)):
            gaps.append('facts.' + key)
        ref = sources.get(key)
        if not isinstance(ref, dict) or not text(ref.get('source')):
            gaps.append('fact_sources.' + key)
            continue
        if ref.get('type') == 'own':
            continue
        if key == 'steps' and ref.get('type') == 'public_peer' and text(ref.get('own_gap')):
            try:
                url = urlsplit(ref['source'])
                if url.scheme in ('https', 'http') and url.hostname and not url.username:
                    continue
            except ValueError:
                pass
        gaps.append('fact_sources.' + key)
    return gaps


def check_material_analysis(job):
    if requires_material_analysis(job):
        gaps = analysis_gaps(job.get('material_analysis'))
        if gaps:
            raise MaterialError('material_analysis: ' + ', '.join(gaps))


def reviewed_usage(card, ref):
    from store_film import ASSET
    asset = card.get('asset_id')
    if not (text(asset) and ASSET.fullmatch(asset) and ref.get('asset_id') == asset
            and type(card.get('in_use')) is bool and text(card.get('visual_observation'))):
        return False
    generated = card.get('image_origin') == 'ai_generated'
    if generated:
        if not (text(card.get('generation_task_no')) and re.fullmatch(r'task_[a-zA-Z0-9_-]{1,59}', card['generation_task_no'])
                and text(card.get('budget_source'))):
            return False
    elif card.get('image_origin') != 'own':
        return False
    return True


def film_references(draft, inputs):
    from store_film import ASSET
    clips = draft.get('segments', draft.get('clips', []))
    require(isinstance(clips, list))
    if inputs is not None:
        require(isinstance(inputs, dict))
        number = inputs.get('film_segment_number', 1 if len(clips) <= 1 else None)
        if number is None:
            ids = inputs.get('reference_asset_ids', [])
            require(isinstance(ids, list))
            frame = inputs.get('first_frame_asset_id') or (ids[0] if ids else None)
            matches = [i for i, (first, _) in film_references(draft, None).items() if first and first == frame]
            require(len(matches) == 1)
            number = matches[0]
        require(type(number) is int and 1 <= number <= max(1, len(clips)))
        clips = list(clips) or [{}]
        clips[number - 1] = inputs
    result = {}
    for i, clip in enumerate(clips, 1):
        require(isinstance(clip, dict))
        ids = clip.get('reference_asset_ids', [])
        require(isinstance(ids, list) and all(text(a) and ASSET.fullmatch(a) for a in ids))
        first = clip.get('first_frame_asset_id') or (ids[0] if ids else None)
        if first is not None:
            require(text(first) and ASSET.fullmatch(first) and first not in ids[1:])
        result[i] = first, ids
    return result


def usage_binding(card, ref, references, *, legacy_draft=False):
    generated = card['image_origin'] == 'ai_generated'
    asset = card['asset_id']
    segment = card.get('segment', ref.get('segment'))
    if 'segment' in card or 'segment' in ref:
        require(type(segment) is int and segment in references and type(ref.get('segment', segment)) is int
                and ref.get('segment', segment) == segment, 'usage_binding_mismatch')
    elif generated and not card['in_use']:
        # Unassigned portraits and storefronts are not proof of product use.
        return None
    if not references:
        # A pre-board writing checkpoint can retain the card but cannot yet prove usage.
        require(not card['in_use'] or (legacy_draft and generated), 'usage_binding_mismatch')
        return None
    for i, (first, ids) in references.items():
        if segment is not None and i != segment:
            continue
        if asset == first or (not generated and asset in ids):
            return i
    require(not generated and not card['in_use'] and segment is None, 'usage_binding_mismatch')


def _authorization_path(boundary, base, name):
    relative = Path(name)
    if relative.anchor:
        require(relative.is_absolute() and relative.is_relative_to(boundary))
        path = boundary
        relative = relative.relative_to(boundary)
    else:
        path = base
    parts = relative.parts
    require(parts)
    for i, part in enumerate(parts):
        if part == '..':
            if path == boundary:
                return None
            require(i < len(parts) - 1)
            path = path.parent
            continue
        require(':' not in part and not part.endswith((' ', '.')) and not Path(part).is_reserved())
        path /= part
        if not _preview_node(path, directory=i < len(parts) - 1):
            return None
    require(path.stat().st_size)
    return path


def same_authorization_source(root, saved, supplied, job_dir=None):
    """Only after project, asset, source, frame and content verification."""
    if not text(saved) or not text(supplied):
        return False
    if saved == supplied and not re.search(r'[/\\|;；\r\n]', saved) and not Path(saved.partition('#')[0]).suffix:
        return True
    try:
        # Only the launcher's cwd can widen the library boundary, never a job field.
        workspace = Path.cwd().resolve(strict=True)
        boundary = workspace if workspace.parent != workspace and root.is_relative_to(workspace) else root
        bases = {root}
        if job_dir is not None:
            job_dir = Path(job_dir).resolve(strict=True)
            if job_dir.is_relative_to(boundary):
                bases.add(job_dir)

        def record(value):
            name, separator, selector = value.strip().partition('#')
            require(text(name) and (not separator or text(selector)))
            paths = {_authorization_path(boundary, base, name) for base in bases}
            paths.discard(None)
            require(len(paths) == 1)
            return selector, digest(paths.pop())

        original = record(saved)
        # Evaluate every additional source, including those after a match.
        records = [record(part) for part in re.split(r'[|;；\n]', supplied)]
        return original in records
    except (OSError, RuntimeError, ValueError):
        return False


def needs_review(card):
    if permission(card):
        return True
    if 'image_origin' in card:
        return (Path(card['source']).suffix.lower() not in IMAGE
                or not reviewed_usage(card, card))
    return not complete(card)


def inspect_media(db, root, project, query, limit, source, at, save_card):
    require(text(project) and (not at or source), 'project_or_source_required')
    db.execute('CREATE TABLE IF NOT EXISTS material_project(id INTEGER PRIMARY KEY, name TEXT)')
    db.execute('INSERT OR IGNORE INTO material_project VALUES (1,?)', (project,))
    require(db.execute('SELECT name FROM material_project WHERE id=1').fetchone()[0] == project,
            'project_mismatch')
    db.execute('CREATE TABLE IF NOT EXISTS previews(sha TEXT,ms INTEGER,hash TEXT,PRIMARY KEY(sha,ms))')
    db.execute('CREATE TABLE IF NOT EXISTS samples(sha TEXT PRIMARY KEY,times TEXT)')
    db.execute('''CREATE TABLE IF NOT EXISTS cards(source TEXT,sha TEXT,ms INTEGER,body TEXT,
                  PRIMARY KEY(source,sha,ms))''')
    db.execute('DELETE FROM cards WHERE source NOT IN (SELECT source FROM files)')
    if save_card:
        card = json.loads(Path(save_card).read_text(encoding='utf-8-sig'))
        key = binding(card)
        require(card.get('project_key') == project, 'project_mismatch')
        verify(db, root, card, {})
        require(card.get('kind') in ('product', 'service') and isinstance(card.get('facts'), dict)
                and ('asset_id' not in card or text(card['asset_id']))
                and all(type(card.get(k)) is bool for k in ('authorized', 'privacy_checked', 'in_use'))
                and isinstance(card.get('authorization_source'), str)
                and all(k in FIELDS[card['kind']] and isinstance(v, str) for k,v in card['facts'].items()))
        db.execute('INSERT OR REPLACE INTO cards VALUES (?,?,?,?)', (*key, json.dumps(card)))
        return dict(saved=True, needs_review=needs_review(card))
    names = [source] if source else [name for name, in db.execute(
        'SELECT source FROM files ORDER BY mtime_ns DESC,source')
        if Path(name).suffix.lower() in VIDEO | IMAGE and query.lower() in name.lower()][:limit]
    results = []
    errors = []
    for name in names:
        try:
            path = local(root, name)
            sha = digest(path)
            db.execute('DELETE FROM cards WHERE source=? AND sha<>?', (name, sha))
            saved = db.execute('SELECT times FROM samples WHERE sha=?', (sha,)).fetchone()
            times = json.loads(saved[0]) if saved and not at else positions(path, at)
            if not saved and not at:
                db.execute('INSERT INTO samples VALUES (?,?)', (sha, json.dumps(times)))
            for ms in times:
                dest, proof = frame(db, root, path, sha, ms)
                old = db.execute('SELECT body FROM cards WHERE source=? AND sha=? AND ms=?',
                                 (name, sha, ms)).fetchone()
                card = json.loads(old[0]) if old else {}
                if card.get('preview_sha256') != proof:
                    card = dict(project_key=project, source=name, sha256=sha, at_ms=ms,
                                preview_sha256=proof, authorized=False, authorization_source='',
                                privacy_checked=False, in_use=False, kind='product',
                                facts=dict.fromkeys(FIELDS['product'], ''))
                results.append(dict(preview=dest.relative_to(root).as_posix(), card=card,
                                    needs_review=needs_review(card)))
        except MaterialError as exc:
            errors.append(dict(source=name, error=str(exc)))
        except OSError:
            errors.append(dict(source=name, error='source_unreadable'))
        except (subprocess.SubprocessError, ValueError, TypeError):
            errors.append(dict(source=name, error='preview_unavailable'))
    return dict(frames=results, errors=errors, fact_fields=FIELDS,
                fact_source_types=['own', 'public_peer'], public_peer_fields=['steps'],
                needs_review=bool(errors or not results or any(r['needs_review'] for r in results)))


def _frame_receipt(card, draft):
    """Local binding only. Never transfer the original frame's receipt to a candidate."""
    import privacy91
    report = card.get('privacy_review')
    if not isinstance(report, dict) or not draft.get('privacy_requirements'):
        return False
    expiry = report.get('expires_at')
    task = card.get('generation_task_no')
    return (report.get('status') == 'pass' and report.get('stage') == 'first_frame'
            and report.get('review_source') == 'managed_engine' and report.get('blocks_delivery', False) is False
            and 'task_id' in report and (report['task_id'] is None or (
                text(task) and re.fullmatch(r'task_[A-Za-z0-9_-]{1,59}', task)
                and report['task_id'] == task))
            and text(draft.get('project_key')) and report.get('project_key') == draft['project_key']
            and text(draft.get('film_run_id')) and report.get('film_run_id') == draft['film_run_id']
            and report.get('requirements_sha256') == privacy91.digest(draft['privacy_requirements'])
            and text(card.get('asset_id')) and report.get('asset_id') == card['asset_id']
            and report.get('source_sha256') == card['sha256']
            and text(report.get('receipt_id')) and re.fullmatch('[a-f0-9]{48}', report['receipt_id'])
            and type(expiry) in (int, float) and time.time() < expiry < math.inf
            and report.get('blocks_quote', False) is False)


def _privacy_candidates(db, root, draft, ref, original, job_dir, *, for_binding=False):
    """Suggest reviewed inputs only; this layer cannot prove an existing JOB is unpaid."""
    import privacy91
    project = draft.get('project_key')
    role = original.get('reference_role', ref.get('reference_role'))
    segment = original.get('segment', ref.get('segment'))
    policy = privacy91.validate(draft)
    if (not text(project) or (policy and policy['status'] != 'ready')
            or not reviewed_usage(original, ref) or original.get('kind') not in FIELDS
            or not (text(role) or original['in_use'])
            or (role in ('cast', 'customer', 'staff') and not text(original.get('character')))
            or (segment is not None and (type(segment) is not int or segment < 1))
            or any(ref.get(k, original.get(k)) != original.get(k)
                   for k in ('character', 'purpose', 'image_origin', 'in_use'))
            or ref.get('reference_role', role) != role or ref.get('segment', segment) != segment
            or any(obj.get(key) for obj in (draft, ref, original)
                   for key in ('specified', 'customer_specified', 'pinned', 'locked', 'specified_asset_id',
                               'owner_specified', 'user_specified', 'specified_material'))
            or any(obj.get('allow_replacement') is False for obj in (draft, ref, original))):
        return []
    used = {r.get('asset_id') for r in draft['material_refs']}
    excluded = {r.get('sha256') for r in draft['material_refs']}
    candidates = []
    for source, sha, ms, body in db.execute(
            'SELECT source,sha,ms,body FROM cards ORDER BY source,sha,ms'):
        try:
            card = json.loads(body)
            if (sha in excluded or ms != 0 or binding(card) != (source, sha, ms)
                    or card.get('project_key') != project or permission(card)
                    or not reviewed_usage(card, card) or card['asset_id'] in used
                    or card.get('film_run_id', draft.get('film_run_id')) != draft.get('film_run_id')
                    or card.get('segment', segment) != segment or card.get('reference_role') != role
                    or any(card.get(k) != original.get(k) for k in
                           ('kind', 'in_use', 'image_origin', 'character', 'purpose'))
                    or any(card.get(k) for k in ('restricted', 'revoked', 'local_only'))
                    or not same_authorization_source(root, card['authorization_source'],
                                                     card['authorization_source'], job_dir)):
                continue
            if (policy or 'privacy_requirements' in draft or draft.get('privacy_review_required')
                    or any(c.get('privacy_receipt_id') for c in draft.get('segments', draft.get('clips', [])))
                    or 'privacy_review' in original or 'privacy_review' in card):
                if not _frame_receipt(card, draft):
                    continue
            if verify(db, root, card, {}) == 'image':
                if for_binding:
                    candidates.append(card)
                else:
                    candidates.append(dict(asset_id=card['asset_id'], sha256=sha, at_ms=ms))
                    used.add(card['asset_id'])
                if len(candidates) == 5:
                    break
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            continue
    return candidates


def select_new_frame(draft, path):
    """Build a detached proposal. Only the locked writing step may persist it."""
    ref = draft['material_input']
    require(isinstance(ref, dict) and ref.get('allow_replacement') is True
            and ref.get('specified') is False and ref.get('reference_role') == 'first_frame'
            and set(ref) == {'source', 'sha256', 'at_ms', 'asset_id', 'segment',
                             'reference_role', 'allow_replacement', 'specified'})
    segment = ref['segment']
    rows = draft['segments']
    require(type(segment) is int and 1 <= segment <= len(rows) and not draft.get('material_refs')
            and draft.get('privacy_requirements') and requires_material_analysis(draft))
    base = path.parent.resolve(strict=True)
    relative = Path(draft['material_root'])
    require(not relative.anchor and '..' not in relative.parts and relative.parts)
    root = base
    for part in relative.parts:
        root /= part
        require(_preview_node(root, directory=True))
    index = root / '.film-index.sqlite3'
    require(_preview_node(index))
    with closing(sqlite3.connect(index.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        project = draft['project_key']
        require(db.execute('SELECT name FROM material_project WHERE id=1').fetchone() == (project,))
        key = binding(ref)
        row = db.execute('SELECT body FROM cards WHERE source=? AND sha=? AND ms=?', key).fetchone()
        require(row)
        old = json.loads(row[0])
        require(binding(old) == key and old.get('project_key') == project
                and old.get('film_run_id', draft['film_run_id']) == draft['film_run_id']
                and old.get('kind') == draft['material_analysis']['kind'] and old.get('in_use') is True
                and old.get('authorized') is True and text(old.get('authorization_source'))
                and verify(db, root, old, {}) == 'image'
                and (old.get('privacy_checked') is False or not _frame_receipt(old, draft)))
        choices = _privacy_candidates(db, root, dict(draft, material_refs=[ref]), ref, old,
                                      base, for_binding=True)
        require(len(choices) == 1)
        card = choices[0]
        report = card['privacy_review']
        require(report['task_id'] is None and card.get('privacy_receipt_id', report['receipt_id']) == report['receipt_id']
                and card.get('allow_replacement', True) is True
                and report['receipt_id'] != old.get('privacy_receipt_id')
                and card.get('segment', segment) == segment and type(card.get('segment', segment)) is int
                and not any(card.get(k) for k in ('specified', 'customer_specified', 'pinned', 'locked'))
                and report['receipt_id'] != (old.get('privacy_review') or {}).get('receipt_id'))
    asset = card['asset_id']
    bound = {k: card[k] for k in ('source', 'sha256', 'at_ms', 'asset_id', 'preview_sha256',
                                  'project_key', 'authorized', 'authorization_source', 'privacy_checked',
                                  'in_use', 'image_origin', 'reference_role')}
    bound.update(segment=segment, film_run_id=draft['film_run_id'], auto_selected=True)
    clips = list(rows)
    clips[segment-1] = dict(rows[segment-1], first_frame_asset_id=asset, reference_asset_ids=[asset],
                            reference_roles=['first_frame'], privacy_receipt_id=report['receipt_id'])
    candidate = dict(draft, segments=clips, material_refs=[bound])
    candidate.pop('material_input')
    require(check_job_materials(candidate, path)['status'] == 'ready')
    return candidate


def check_job_materials(draft, job_path, inputs=None, *, repair=False):
    """Read only by default. Repair can recreate a verified local preview, never its receipt.

    Each ref copies source, sha256 and at_ms from a saved card. Optional asset_id
    must also be recorded on its saved card after upload. This is a local receipt,
    not proof of remote ownership; server-side ownership checks still apply.
    """
    def result(status, reason=None, evidence=(), usage=(None, None)):
        action = {
            'preview_unreadable': 'Check library access and rebuild the preview only / 检查素材目录权限并重建预览，不换图',
            'source_unreadable': 'Check original file permissions / 检查原件读取权限',
            'authorization_mismatch': 'Verify authorization identity / 核对原授权记录',
            'usage_binding_mismatch': 'Verify segment and opening frame / 核对段号和首帧',
        }.get(reason, ACTIONS[status])
        return dict(status=status, blocks_quote=status == 'blocked', missing_reason=reason,
                    warnings=[reason] if reason else [], next_action=action,
                    material_types=sorted({e['type'] for e in evidence}),
                    in_use_image=any(e['in_use'] for e in evidence), evidence=list(evidence),
                    usage_segment=usage[0], usage_asset_id=usage[1])

    strict = requires_material_analysis(draft)

    if strict:
        gaps = analysis_gaps(draft.get('material_analysis'))
        if gaps:
            return dict(result('blocked', 'incomplete_facts'), missing_fields=gaps,
                        next_action='Return to material analysis / 退回资料分析，逐项补齐事实和出处')
    refs = draft.get('material_refs', [])
    if refs == []:
        return result('degraded', 'no_in_use_image' if strict else 'no_materials')
    try:
        require(isinstance(refs, list) and text(draft.get('material_root')))
        root = (Path(job_path).parent / draft['material_root']).resolve(strict=True)
        db_path = root / '.film-index.sqlite3'
        require(db_path.is_file() and not db_path.is_symlink() and db_path.stat().st_nlink == 1)
        evidence = []
        usages = []
        if strict:
            references = film_references(draft, inputs)
        hashes = {}
        with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            project = draft.get('project_key') or 'default'
            require(text(project) and db.execute('SELECT name FROM material_project WHERE id=1').fetchone()
                    == (project,), 'project_mismatch')
            linked = {}
            for ref in refs:
                key = binding(ref)
                row = db.execute('SELECT body FROM cards WHERE source=? AND sha=? AND ms=?', key).fetchone()
                require(row, 'authorization_missing')
                card = json.loads(row[0])
                require(binding(card) == key and card.get('project_key') == project)
                if 'asset_id' in ref or 'asset_id' in card:
                    asset = card.get('asset_id')
                    require(text(asset) and ref.get('asset_id', asset) == asset)
                    require(not strict or asset not in linked)
                    require(linked.setdefault(asset, key) == key)
                    if not strict and inputs is not None and 'reference_asset_ids' in inputs:
                        require(isinstance(inputs['reference_asset_ids'], list))
                        if asset not in inputs['reference_asset_ids'] and asset != inputs.get('first_frame_asset_id'):
                            continue
                kind = verify(db, root, card, hashes, repair=repair)
                reason = permission(card)
                if ref.get('auto_selected') is True:
                    segment = ref['segment']
                    require(strict and type(segment) is int and 1 <= segment <= len(draft['segments'])
                            and ref.get('film_run_id') == draft.get('film_run_id')
                            and card.get('film_run_id', draft['film_run_id']) == draft['film_run_id']
                            and card.get('reference_role') == 'first_frame'
                            and not any(card.get(k) for k in ('restricted', 'revoked', 'local_only')))
                    clip = draft['segments'][segment-1]
                    report = card.get('privacy_review')
                    require(_frame_receipt(card, draft) and report['task_id'] is None
                            and clip.get('first_frame_asset_id') == card['asset_id']
                            and clip.get('privacy_receipt_id') == report['receipt_id']
                            and card.get('privacy_receipt_id', report['receipt_id']) == report['receipt_id'],
                            'privacy_unverified')
                    if inputs is not None and inputs.get('film_segment_number', segment) == segment:
                        require(inputs.get('privacy_receipt_id') == report['receipt_id'],
                                'privacy_unverified')
                if not reason and 'privacy_review' in card and not _frame_receipt(card, draft):
                    reason = 'privacy_unverified'
                if not reason and ref.get('privacy_checked', True) is not True:
                    reason = 'privacy_unverified'
                if reason == 'privacy_unverified' and inputs is None and kind == 'image':
                    choices = _privacy_candidates(db, root, draft, ref, card, Path(job_path).parent)
                    return dict(result('blocked', reason), replacement_candidates=choices,
                                replacement_applied=False,
                                next_action=('Review candidate before binding / 绑定前复核候选素材'
                                             if choices else 'Review original privacy / 复核原素材隐私'))
                if reason:
                    return result('blocked', reason)
                if strict:
                    require(kind == 'image' and card.get('kind') == draft['material_analysis']['kind']
                            and reviewed_usage(card, ref))
                    if 'authorization_source' in ref:
                        require(same_authorization_source(root, card['authorization_source'], ref['authorization_source'],
                                                          Path(job_path).parent),
                                'authorization_mismatch')
                    for field in ('project_key', 'authorized', 'privacy_checked',
                                  'in_use', 'preview_sha256', 'image_origin', 'generation_task_no', 'budget_source'):
                        if field in ref:
                            reason = {'authorized': 'authorization_mismatch', 'in_use': 'usage_binding_mismatch',
                                      'project_key': 'project_mismatch', 'privacy_checked': 'privacy_unverified'}
                            require(field in card and type(ref[field]) is type(card[field]) and ref[field] == card[field],
                                    reason.get(field, 'evidence_invalid'))
                    segment = usage_binding(card, ref, references, legacy_draft=(
                        inputs is None and 'segments' not in draft and 'clips' not in draft))
                    if card['in_use'] and segment is not None:
                        usages.append((segment, card['asset_id']))
                evidence.append(dict(type=kind, sha256=key[1], at_ms=key[2],
                                     preview_sha256=card['preview_sha256'],
                                     in_use=card['in_use'] is True, complete=strict or complete(card)))
        if not evidence:
            return result('degraded', 'no_materials')
        if not any(e['in_use'] for e in evidence):
            return result('degraded', 'no_in_use_image', evidence)
        if not any(e['complete'] and e['in_use'] for e in evidence):
            return result('degraded', 'incomplete_facts', evidence)
        return result('ready', evidence=evidence, usage=min(usages, default=(None, None)))
    except MaterialError as exc:
        return result('blocked', str(exc))
    except (OSError, sqlite3.Error, TypeError, KeyError, ValueError, AttributeError):
        return result('blocked', 'evidence_invalid')
