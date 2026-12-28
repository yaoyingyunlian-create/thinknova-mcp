"""Local review only. Frames are evidence, never automatic consent or product claims."""
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import tempfile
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


def frame(db, root, path, sha, ms):
    folder = root / '.film-previews'
    folder.mkdir(mode=0o700, exist_ok=True)
    require(folder.resolve() == folder)
    dest = folder / f'{sha}-{ms}.jpg'
    require(not dest.is_symlink())
    row = db.execute('SELECT hash FROM previews WHERE sha=? AND ms=?', (sha, ms)).fetchone()
    if row and dest.is_file() and digest(dest) == row[0]:
        return dest, row[0]
    seek = ['-ss', str(ms / 1000)] if ms else []
    data = media('ffmpeg', *seek, '-i', str(path), '-map', '0:V:0',
                 '-frames:v', '1', '-vf', 'scale=640:640:force_original_aspect_ratio=decrease',
                 '-f', 'image2pipe', '-c:v', 'mjpeg', 'pipe:1')
    require(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'))
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, dest)
    value = hashlib.sha256(data).hexdigest()
    db.execute('INSERT OR REPLACE INTO previews VALUES (?,?,?)', (sha, ms, value))
    return dest, value


def binding(item):
    require(isinstance(item, dict) and text(item.get('source')) and text(item.get('sha256'))
            and type(item.get('at_ms')) is int and item['at_ms'] >= 0)
    return item['source'], item['sha256'], item['at_ms']


def verify(db, root, item, hashes):
    source, sha, ms = binding(item)
    path = local(root, source)
    if path not in hashes:
        hashes[path] = digest(path)
    require(hashes[path] == sha)
    row = db.execute('SELECT hash FROM previews WHERE sha=? AND ms=?', (sha, ms)).fetchone()
    preview = root / '.film-previews' / f'{sha}-{ms}.jpg'
    require(row and preview.resolve() == preview and digest(preview) == row[0]
            and item.get('preview_sha256') == row[0])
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


def usage_binding(card, ref, references):
    generated = card['image_origin'] == 'ai_generated'
    asset = card['asset_id']
    segment = card.get('segment', ref.get('segment'))
    if 'segment' in card or 'segment' in ref:
        require(type(segment) is int and segment in references and type(ref.get('segment', segment)) is int
                and ref.get('segment', segment) == segment)
    if not references:
        # Legacy writing checkpoints may not yet contain segment inputs.
        require(generated or not card['in_use'])
        return None
    for i, (first, ids) in references.items():
        if segment is not None and i != segment:
            continue
        if asset == first or (not generated and asset in ids):
            return i
    require(not generated and not card['in_use'])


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
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            errors.append(dict(source=name, error='preview_unavailable'))
    return dict(frames=results, errors=errors, fact_fields=FIELDS,
                fact_source_types=['own', 'public_peer'], public_peer_fields=['steps'],
                needs_review=bool(errors or not results or any(r['needs_review'] for r in results)))


def check_job_materials(draft, job_path, inputs=None):
    """Read only. Pass effective video arguments for a quote; None for script review.

    Each ref copies source, sha256 and at_ms from a saved card. Optional asset_id
    must also be recorded on its saved card after upload. This is a local receipt,
    not proof of remote ownership; server-side ownership checks still apply.
    """
    def result(status, reason=None, evidence=(), usage=(None, None)):
        return dict(status=status, blocks_quote=status == 'blocked', missing_reason=reason,
                    warnings=[reason] if reason else [], next_action=ACTIONS[status],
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
                kind = verify(db, root, card, hashes)
                reason = permission(card)
                if reason:
                    return result('blocked', reason)
                if strict:
                    require(kind == 'image' and card.get('kind') == draft['material_analysis']['kind']
                            and reviewed_usage(card, ref))
                    for field in ('project_key', 'authorized', 'privacy_checked', 'authorization_source',
                                  'in_use', 'preview_sha256', 'image_origin', 'generation_task_no', 'budget_source'):
                        if field in ref:
                            require(field in card and type(ref[field]) is type(card[field]) and ref[field] == card[field])
                    segment = usage_binding(card, ref, references)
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
