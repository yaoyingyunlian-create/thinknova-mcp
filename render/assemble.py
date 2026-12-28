# -*- coding: utf-8 -*-
"""Assemble finished shots into one vertical video with one command.
Same spec for every shot, joined, subtitled, loudness-normalised, then checked by check.py.

    python assemble.py job.json
    python assemble.py --clips s1.mp4 s2.mp4 s3.mp4 --out final.mp4

Do not write your own rendering code for this. Only ffmpeg (with ffprobe) and the scripts in
this folder are needed. Copy assemble.example.json, change the file names and lines, run it.

job.json fields (paths are relative to job.json):
  out            output file (required)
  clips          list of shots (required), each one:
    file           video or image (required)
    start          seconds to skip at the start of the file (default 0)
    dur            seconds to use (default: rest of the video / voice length + tail / 3 s for an image)
    audio          "keep" the clip's own sound (default) or "mute"
    voice          audio file to use as this shot's sound instead (replaces the clip's sound)
    tail           seconds to hold after the voice file ends (default 0.3)
    fit            "cover" crops to fill the frame (default); "contain" keeps the whole picture on a blurred background
    subs           subtitle lines for this shot, one per screen, e.g. ["Line one", "Line two"]
    text           or one string, split at punctuation into lines automatically
  music          background music file (optional; without it the video simply has no music)
  music_db       music level in dB (default -22)
  end_card       {"lines": ["ThinkNova", "..."], "dur": 2.2, "color": "F3ECDF"} plain closing card (optional)
  badge          small text at the top left, e.g. "AI generated" (optional)
  font           font name (optional; default picked for this system and language)
  font_size      subtitle size in pixels (default 72)
  subtitle_bottom  subtitle height from the bottom edge in % (default 28)
  max_dur        check.py fails if the video is longer than this many seconds (optional)

Exit code: 0 = done and check.py found no FAIL; 1 = bad input; 2 = check.py FAIL; 3 = ffmpeg failed.
"""
import io
import hashlib
import math
import contextlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from functools import lru_cache
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quality_policy

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STAGE = 'input'
REPORT_STREAM = sys.stdout
def emit(value):
    checkpoint = os.environ.get('THINKNOVA_RENDER_CHECKPOINT')
    if checkpoint:
        target = Path(checkpoint)
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, target)
    print(json.dumps(value, ensure_ascii=False), file=REPORT_STREAM)


HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from captions import ass_time, write_srt, parse_srt, safe_subtitle_text  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
CJK = re.compile(u"[぀-ヿ㐀-鿿가-힯]")
SPLIT = re.compile(u"(?<=[，。！？；、,.!?;])\\s*")
STRIP = u"，。、,.!?！？；;：:"
MAX_CJK, MAX_LATIN = 14, 30
FONTS = {"Windows": ("Microsoft YaHei", "Arial"), "Darwin": ("PingFang SC", "Helvetica"), "Linux": ("Noto Sans CJK SC", "DejaVu Sans")}


class Stop(Exception):
    def __init__(self, msg, code=1, **details):
        Exception.__init__(self, msg)
        self.code = code
        self.details = details


def tool(name):
    p = os.environ.get(name.upper()) or shutil.which(name)
    if not p:
        raise Stop("%s not found. Install ffmpeg (includes ffprobe) and make sure it is on PATH." % name)
    return p


def run_ff(ff, args, what, cwd=None):
    global STAGE
    STAGE = what
    p = subprocess.run([ff, "-hide_banner", "-y"] + args, capture_output=True, cwd=cwd, timeout=600)
    err = (p.stderr or b"").decode("utf-8", "replace")
    if p.returncode != 0:
        raise Stop("ffmpeg failed at: %s\n%s" % (what, err[-1200:]), 3)
    return err


def probe(fp, path):
    p = subprocess.run([fp, "-v", "error", "-show_streams", "-show_format", "-of", "json", path], capture_output=True, timeout=30)
    try:
        m = json.loads((p.stdout or b"").decode("utf-8", "replace"))
        has_v = any(s.get("codec_type") == "video" for s in m.get("streams", []))
        has_a = any(s.get("codec_type") == "audio" for s in m.get("streams", []))
        return float(m.get("format", {}).get("duration") or 0), has_v, has_a
    except Exception:
        raise Stop("Cannot read this file (is it a real video, image or audio file?): %s" % path)


def check_store_source(ff, fp, source, clip_number):
    measured = subprocess.run([fp, '-v', 'error', '-select_streams', 'v:0',
                               '-show_entries', 'stream=width,height', '-of', 'json', source],
                              capture_output=True, check=True, timeout=30)
    dimensions = (json.loads(measured.stdout).get('streams') or [{}])[0]
    width, height = dimensions.get('width', 0), dimensions.get('height', 0)
    # Encoding alignment can produce near-portrait dimensions such as 768x1344.
    # Allow at most 2% relative drift; the existing cover step crops to 9:16.
    if not 0 < width < height or abs(width * 16 / (height * 9) - 1) > 0.02:
        raise Stop(f'FILM_SOURCE_NOT_PORTRAIT: clip {clip_number} ({width}x{height})', 2)
    if not source.lower().endswith(IMAGE_EXT):
        sample = subprocess.run([ff, '-nostdin', '-v', 'info', '-i', source, '-t', '3',
                                 '-vf', 'fps=2,cropdetect=limit=16:round=2', '-an', '-f', 'null', '-'],
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        if sample.returncode:
            raise Stop(f'FILM_SOURCE_CHECK_FAILED: clip {clip_number}', 2)
        crops = re.findall(r'crop=(\d+):(\d+):(-?\d+):(-?\d+)', sample.stderr)
        # Reject a stable dark border on two opposite edges. A single dark
        # frame or one-sided shadow is not enough to classify padding.
        if len(crops) >= 3 and len(set(crops[-3:])) == 1:
            inner_w, inner_h, left, top = map(int, crops[-1])
            if (min(left, width - left - inner_w) > width * 0.025
                    or min(top, height - top - inner_h) > height * 0.025):
                raise Stop(f'FILM_SOURCE_BLACK_BARS: clip {clip_number}', 2)


def resolve(base, path):
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(base, path))


def split_text(text, cjk_limit=MAX_CJK, protected=()):
    """One string -> short one-line subtitles, cut at punctuation, then by length."""
    out = []
    for part in SPLIT.split(text.strip()):
        part = part.strip().rstrip(STRIP).strip()
        limit = cjk_limit if CJK.search(part) else MAX_LATIN
        while len(part) > limit:
            cut = part.rfind(" ", 0, limit + 1)
            cut = cut if cut > 0 else limit
            for term in protected:
                for match in re.finditer(re.escape(term), part):
                    if match.start() < cut < match.end():
                        if match.start() == 0:
                            raise Stop('FILM_SUBTITLE_BRAND_TOO_WIDE: ' + term, 2)
                        cut = match.start()
                        break
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


def speech_chunks(ff, audio_path, dur):
    """Stretches of sound in this shot, so subtitles follow the voice instead of running over pauses."""
    p = subprocess.run([ff, "-hide_banner", "-i", audio_path, "-af", "silencedetect=n=-38dB:d=0.25", "-f", "null", "-"], capture_output=True)
    err = (p.stderr or b"").decode("utf-8", "replace")
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)", err)]
    chunks, pos = [], 0.0
    for i, st in enumerate(starts):
        if st > pos + 0.05:
            chunks.append((pos, st))
        pos = ends[i] if i < len(ends) else dur
    if pos < dur - 0.05:
        chunks.append((pos, dur))
    return chunks or [(0.0, dur)]


def time_subs(lines, chunks, offset):
    """Share the sound time between the lines by character count; each line stays up until the next one."""
    speech = sum(b - a for a, b in chunks)
    total = float(sum(max(1, len(x)) for x in lines))

    def at(frac):
        left = frac * speech
        for a, b in chunks:
            if left <= b - a:
                return a + left
            left -= b - a
        return chunks[-1][1]
    out, done = [], 0.0
    for ln in lines:
        st = at(done / total)
        done += max(1, len(ln))
        out.append({"start": offset + st, "end": offset + at(done / total), "text": ln.rstrip(STRIP)})
    for i in range(len(out) - 1):
        out[i]["end"] = out[i + 1]["start"]
    return out


def align_captions(lines, spoken, offset):
    from speech_review import caption_chars, caption_match

    actual, timings = [], []
    for span in spoken:
        for word in span.words or []:
            chars = caption_chars(word.word)
            start, end = word.start, word.end
            if (chars and isinstance(start, (int, float)) and isinstance(end, (int, float))
                    and math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
                step = (end - start) / len(chars)
                actual.extend(chars)
                timings.extend((start + i * step, start + (i + 1) * step) for i in range(len(chars)))
    expected = [caption_chars(line) for line in lines]
    if not actual or not all(expected):
        return None
    match = caption_match([char for line in expected for char in line], actual)
    if match.ratio() < 0.8:
        return None
    positions = {a + i: b + i for a, b, size in match.get_matching_blocks() for i in range(size)}
    cursor, cues = 0, []
    for line, normalized in zip(lines, expected):
        end_cursor = cursor + len(normalized)
        matched = [positions[index] for index in range(cursor, end_cursor) if index in positions]
        if not matched:
            return None
        start, end = timings[matched[0]][0], timings[matched[-1]][1]
        if not start < end or (cues and start + offset < cues[-1]['end'] - 0.02):
            return None
        cues.append({'text': line, 'start': start + offset, 'end': end + offset})
        cursor = end_cursor
    return cues


def recognized_caption_windows(spoken, duration):
    windows = []
    for span in spoken:
        for word in span.words or []:
            start, end = word.start, word.end
            if not (isinstance(start, (int, float)) and isinstance(end, (int, float))
                    and math.isfinite(start) and math.isfinite(end)):
                continue
            start, end = max(0, start), min(duration, end)
            if start < end and word.word.strip():
                if windows and start <= windows[-1][1]:
                    windows[-1] = (windows[-1][0], max(end, windows[-1][1]))
                else:
                    windows.append((start, end))
    return windows


def asr_stop(stage, current, source, reason, **details):
    from render.check_quality91 import ASR_ACTIONS
    fault = dict(code='FILM_91_ASR_UNVERIFIED', cause=reason, **details)
    fault['task_no'] = current.get('task_id', current.get('task_no'))
    # No stitched file exists yet. Keep the actual source available without issuing a delivery receipt.
    preview = {}
    if os.environ.get('THINKNOVA_REVIEW_PREVIEW') == '1' and Path(source).is_file():
        preview = dict(preview=str(source), preview_kind='source_clip')
    return Stop(f'FILM_91_ASR_UNVERIFIED: {stage}: {reason}', 2, stage=stage, diagnostics=[fault],
                asr_reason=reason, preview_only=True, allow_delivery=False, allow_publish=False,
                creates_task=False, next_action=ASR_ACTIONS[reason] + ' Run film --recheck.', **preview)


def norm_shot(ff, fp, base, c, idx, wk):
    """One shot -> 1080x1920, 30 fps, 48 kHz stereo, exact length."""
    if not c.get("file"):
        raise Stop("Shot %d has no \"file\"." % (idx + 1))
    src = resolve(base, c["file"])
    if not os.path.isfile(src):
        raise Stop("Shot %d: file not found: %s" % (idx + 1, src))
    image = src.lower().endswith(IMAGE_EXT)
    voice = resolve(base, c["voice"]) if c.get("voice") else None
    if voice and not os.path.isfile(voice):
        raise Stop("Shot %d: voice file not found: %s" % (idx + 1, voice))
    start = float(c.get("start") or 0)
    sdur, has_v, has_a = (0.0, True, False) if image else probe(fp, src)
    if not has_v:
        raise Stop("Shot %d has no picture: %s" % (idx + 1, src))
    vdur = probe(fp, voice)[0] if voice else 0.0
    if c.get("dur"):
        dur = float(c["dur"])
    elif voice:
        dur = vdur + float(c.get("tail", 0.3))
    elif image:
        dur = 3.0
    else:
        dur = sdur - start
    if dur <= 0.1:
        raise Stop("Shot %d: length %.2fs is too short (check start and dur)." % (idx + 1, dur))
    if not image and start >= sdur:
        raise Stop("Shot %d: start %.2fs is past the end of the %.2fs file." % (idx + 1, start, sdur))

    inp = ["-loop", "1", "-t", "%.3f" % dur, "-i", src] if image else ["-ss", "%.3f" % start, "-i", src]
    if c.get("fit") == "contain":
        pic = ("[0:v]split=2[bg][fg];[bg]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=30:2[b];"
               "[fg]scale=%d:%d:force_original_aspect_ratio=decrease[f];[b][f]overlay=(W-w)/2:(H-h)/2" % (W, H, W, H, W, H))
    else:
        pic = "[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (W, H, W, H)
    if not image and dur > sdur - start + 0.001:
        raise Stop("SHOT_TOO_SHORT: shot %d requests %.3fs; available %.3fs. Do not freeze the last frame." % (idx + 1, dur, sdur - start))
    pic += ",setsar=1,fps=%d,trim=duration=%.3f,setpts=PTS-STARTPTS,format=yuv420p[v]" % (FPS, dur)

    if voice:
        inp += ["-i", voice]
        snd = "[1:a]"
    elif has_a and c.get("audio", "keep") != "mute":
        snd = "[0:a]"
    else:
        inp += ["-f", "lavfi", "-t", "%.3f" % dur, "-i", "anullsrc=r=%d:cl=stereo" % SR]
        snd = "[1:a]"
    aud = "%saresample=%d,aformat=channel_layouts=stereo,apad,atrim=duration=%.3f,asetpts=PTS-STARTPTS[a]" % (snd, SR, dur)

    out = os.path.join(wk, "s%03d.mp4" % idx)
    run_ff(ff, inp + ["-filter_complex", pic + ";" + aud, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18",
                      "-preset", "veryfast", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), out], "shot %d" % (idx + 1))
    return out, dur


def apply_product_overlays(ff, base, shot, source, overlays, raw_start, cut_start, cut_end, removals, index, work, report):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    source_sha = file_digest(source) if overlays else None
    for number, item in enumerate(overlays, 1):
        finding = {'clip': index + 1, 'overlay': number, 'status': 'skipped'}
        report.append(finding)
        start, end = item['start_seconds'] - raw_start, item['end_seconds'] - raw_start
        review = item.get('placement_review') or {}
        protected = review.get('occupied_regions')
        # The review covers the entire proposed interval and uses output-frame coordinates.
        if (not isinstance(protected, list) or review.get('source_sha256') != source_sha
                or review.get('start_seconds') != item['start_seconds']
                or review.get('end_seconds') != item['end_seconds']
                or any(not isinstance(box, list) or len(box) != 4
                       or any(type(value) is not int for value in box)
                       or not (0 <= box[0] < box[2] <= W and 0 <= box[1] < box[3] <= H) for box in protected)):
            finding['reason'] = 'placement_review_unavailable'
            continue
        start, end = max(start, cut_start), min(end, cut_end)
        start, end = edited_timestamp(start, cut_start, removals), edited_timestamp(end, cut_start, removals)
        if end - start < 0.1:
            finding['reason'] = 'interval_trimmed'
            continue
        placement = None
        for width in (item['width'], item['width'] * 2 // 3):
            for corner in (item['corner'], item['corner'].replace('left', 'right')
                           if 'left' in item['corner'] else item['corner'].replace('right', 'left')):
                x = 48 if 'left' in corner else W - width - 48
                y = 210 if 'top' in corner else H - width - 630
                if all(right <= x or x + width <= left or bottom <= y or y + width <= top
                       for left, top, right, bottom in protected):
                    placement = width, x, y
                    break
            if placement:
                break
        if placement is None:
            finding['reason'] = 'occupied'
            continue
        width, x, y = placement
        badge = os.path.join(work, f'product_{index}_{number}.png')
        try:
            with Image.open(resolve(base, item['file'])) as original:
                if item['shape'] == 'original':
                    mark = ImageOps.contain(original.convert('RGBA'), (width, width))
                    image = Image.new('RGBA', (width, width))
                    image.alpha_composite(mark, ((width - mark.width) // 2, (width - mark.height) // 2))
                else:
                    image = ImageOps.fit(original.convert('RGBA'), (width, width))
                    alpha = Image.new('L', image.size)
                    mask = ImageDraw.Draw(alpha)
                    if item['shape'] == 'circle':
                        mask.ellipse((0, 0, width - 1, width - 1), fill=255)
                    else:
                        mask.rounded_rectangle((0, 0, width - 1, width - 1), radius=width // 10, fill=255)
                    image.putalpha(alpha)
            if item.get('text'):
                font_path = store_font_path(store_caption_font())
                if font_path is None:
                    finding['reason'] = 'overlay_font_unavailable'
                    continue
                font = ImageFont.truetype(str(font_path), max(18, width // 13))
                if font.getlength(item['text']) > width * 0.8:
                    finding['reason'] = 'overlay_text_too_wide'
                    continue
                ImageDraw.Draw(image).text((width // 2, width * 3 // 4), item['text'], font=font,
                                           anchor='mm', fill='white', stroke_width=2, stroke_fill='black')
            image.save(badge)
        except (OSError, ValueError):
            finding['reason'] = 'overlay_image_unavailable'
            continue
        output = os.path.join(work, f'product_{index}_{number}.mp4')
        graph = f"[0:v][1:v]overlay={x}:{y}:enable='gte(t,{start:.6f})*lt(t,{end:.6f})'[v]"
        run_ff(ff, ['-i', shot, '-i', badge, '-filter_complex', graph, '-map', '[v]', '-map', '0:a',
                    '-c:v', 'libx264', '-crf', '18', '-preset', 'fast', '-c:a', 'copy', output], 'product overlay')
        shot = output
        finding.update(status='applied', x=x, y=y, width=width, start_seconds=start, end_seconds=end)
    return shot


def apply_cutaway(ff, fp, base, shot, duration, cutaway, index, work):
    if not isinstance(cutaway, dict) or set(cutaway) != {'file', 'start', 'dur', 'at'}:
        raise Stop(f'FILM_CUTAWAY_INVALID: clip {index + 1}', 2)
    start, length, at = (cutaway[key] for key in ('start', 'dur', 'at'))
    if (not isinstance(cutaway['file'], str) or not cutaway['file'].strip()
            or any(type(value) not in (int, float) or not math.isfinite(value) for value in (start, length, at))
            or start < 0 or length <= 0.1 or at < 0 or at + length > duration):
        raise Stop(f'FILM_CUTAWAY_RANGE_INVALID: clip {index + 1}', 2)
    insert, _ = norm_shot(ff, fp, base, {'file': cutaway['file'], 'start': start, 'dur': length,
                                        'audio': 'mute'}, 1000 + index, work)
    output = os.path.join(work, f'cutaway_{index:03d}.mp4')
    filters = (f'[1:v]setpts=PTS+{at:.6f}/TB[insert];'
               f'[0:v][insert]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at:.6f})[picture]')
    run_ff(ff, ['-i', shot, '-i', insert, '-filter_complex', filters, '-map', '[picture]', '-map', '0:a:0',
                '-t', f'{duration:.6f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                '-c:a', 'copy', output], f'cutaway {index + 1}')
    return output


def trim_store_blank(ff, shot, duration, work, index, count, max_trim=None):
    windows = speech_chunks(ff, shot, duration)
    if not windows:
        return shot, duration, None
    start = max(0, windows[0][0] - 0.25) if index > 0 else 0
    end = min(duration, windows[-1][1] + 0.25) if index + 1 < count else duration
    if start <= 0.02 and duration - end <= 0.02:
        return shot, duration, None
    if end - start < 0.5:
        return shot, duration, None
    if max_trim is not None and duration - (end - start) > max_trim:
        return shot, duration, None
    target = trim_dialogue_shot(ff, shot, start, end, work, index)
    return target, end - start, {'clip':index + 1,'start_trim':start,'end_trim':duration - end}


def trim_dialogue_shot(ff, shot, start, end, work, index):
    target = os.path.join(work, f'trimmed_{index:03d}.mp4')
    run_ff(ff, ['-i', shot, '-filter_complex',
                f'[0:v]trim=start={start}:end={end},setpts=PTS-STARTPTS[v];'
                f'[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a]',
                '-map','[v]','-map','[a]','-c:v','libx264','-preset','veryfast','-crf','18',
                '-c:a','aac',target], f'trim boundary blanks for clip {index + 1} ({start:.2f}–{end:.2f}s)')
    return target


def plan_dialogue_cuts(durations, windows, budget):
    """Allocate safe boundary trims across the whole film, preserving 0.2s either side of each line."""
    starts = [0.0] * len(durations)
    ends = list(durations)
    gaps = []
    for index, (left, right) in enumerate(zip(windows, windows[1:])):
        if left and right:
            tail, head = durations[index] - left[-1][1], right[0][0]
            gaps.append((tail + head, index, max(0.0, tail - 0.2), max(0.0, head - 0.2)))
    low, high = 0.5, max((item[0] for item in gaps), default=0.5)
    for _ in range(32):
        target = (low + high) / 2
        needed = sum(min(tail + head, max(0.0, gap - target)) for gap, _, tail, head in gaps)
        if needed > budget:
            low = target
        else:
            high = target
    for gap, index, tail, head in gaps:
        available = tail + head
        take = min(available, max(0.0, gap - high))
        if take < 0.04:
            continue
        ends[index] -= take * tail / available
        starts[index + 1] += take * head / available
    return list(zip(starts, ends))



def plan_store_dialogue_edits(durations, windows, budget, *, trim_opening=False):
    """Share the cut budget across verified gaps, preserving dialogue and its immediate reactions."""
    starts, ends = [0.0] * len(durations), list(durations)
    cuts = [[] for _ in durations]
    gaps = [[] for _ in durations]
    candidates = []
    for index, points in enumerate(windows):
        for (_, left), (right, _) in zip(points, points[1:]):
            if right - left > 1:
                candidates.append((right - left, index, left, right, False))
        if index and points and windows[index - 1]:
            left, right = windows[index - 1][-1][1], points[0][0]
            gap = durations[index - 1] - left + right
            if gap > 1:
                candidates.append((gap, index, left, right, True))

    if trim_opening and windows[0] and windows[0][0][0] > 0.5:
        start = windows[0][0][0]
        candidates.append((start, 0, 0.0, start, True))

    def available(left, right, index, boundary):
        if boundary and index == 0:
            return max(0.0, right - 0.2)
        return (max(0.0, durations[index - 1] - left - 0.2) + max(0.0, right - 0.2)
                if boundary else max(0.0, right - left - 0.4))

    lo, hi = 1.0, max((entry[0] for entry in candidates), default=1.0)
    for _ in range(32):
        mid = (lo + hi) / 2
        if sum(min(gap - mid, available(left, right, index, boundary))
               for gap, index, left, right, boundary in candidates if gap > mid) > budget:
            lo = mid
        else:
            hi = mid
    for gap, index, left, right, boundary in candidates:
        room = available(left, right, index, boundary)
        removed = min(room, max(0.0, gap - hi))
        if removed < 0.04:
            removed = 0.0
        if boundary and index == 0:
            starts[0] += removed
        elif boundary and removed:
            tail = max(0.0, durations[index - 1] - left - 0.2)
            ends[index - 1] -= removed * tail / room
            starts[index] += removed * (room - tail) / room
        elif removed:
            middle = (left + right) / 2
            cuts[index].append((middle - removed / 2, middle + removed / 2))
        gaps[index].append({'kind': ('opening' if index == 0 else 'boundary') if boundary else 'internal', 'start': left, 'end': right,
                            'source_seconds': round(gap, 3), 'remaining_seconds': round(gap - removed, 3)})
    return list(zip(starts, ends)), cuts, gaps


def low_level_intervals(ff, path, minimum):
    cmd = [ff, '-nostdin', '-hide_banner', '-i', str(path), '-map', '0:a:0',
           '-af', f'silencedetect=noise=-35dB:d={minimum}', '-f', 'null', '-']
    try:
        probe = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if probe.returncode:
        return None
    log = probe.stderr.decode('utf-8', 'replace')
    return [(max(0.0, float(end) - float(duration)), float(end))
            for end, duration in re.findall(r'silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)', log)
            if float(duration) > minimum]


def plan_quiet_edits(intervals, clip, speech, budget, speed):
    """Only remove a verified blank inside a disposable visual beat."""
    cuts, report = [], []
    if intervals is None:
        return cuts, [{'reason': 'audio_probe_unavailable'}]
    for left, right in intervals:
        record = {'start': left, 'end': right, 'final_seconds_before': round((right-left)/speed, 3)}
        report.append(record)
        if clip.get('start') or clip.get('speed', 1) != 1:
            record['reason'] = 'preserve_existing_edit'
            continue
        if not speech:
            record['reason'] = 'speech_alignment_unavailable'
            continue
        if clip.get('cutaway') or clip.get('action_window') or clip.get('product_overlays'):
            record['reason'] = 'preserve_action_or_pause'
            continue
        available = []
        for shot in clip.get('storyboard', []):
            if shot.get('trim_silence') is not True:
                continue
            begin = max(left + 0.2, shot['start_seconds'] + 0.2)
            finish = min(right - 0.2, shot['end_seconds'] - 0.2)
            if begin < finish:
                available.append((begin, finish))
        if not available:
            record['reason'] = 'preserve_action_or_pause'
            continue
        if any(left + 0.2 < b and a < right - 0.2 for a, b in speech):
            record['reason'] = 'protect_dialogue'
            continue
        # Keep a margin around adjacent words, even when ASR and the acoustic
        # detector differ slightly about the beginning or end of a pause.
        after_word = max((b + 0.2 for a, b in speech if a < left + 0.2), default=left)
        before_word = min((a - 0.2 for a, b in speech if b > right - 0.2), default=right)
        available = [(max(a, after_word), min(b, before_word)) for a, b in available]
        begin, finish = max(available, key=lambda pair: pair[1] - pair[0])
        remove = min(budget, finish - begin, right - left - 1.2 * speed)
        if remove < 0.04:
            record['reason'] = 'protect_duration_or_word_boundary'
            continue
        middle = (begin + finish) / 2
        cuts.append((middle - remove/2, middle + remove/2))
        budget -= remove
        record.update(reason='trimmed', removed_seconds=remove)
    return cuts, report


def edited_timestamp(timestamp, start, removals):
    return timestamp - start - sum(max(0, min(timestamp, right) - max(start, left)) for left, right in removals)


def primary_caption_end(job, cue, card_span):
    lines = job.get('closing_overlay')
    if not lines or not card_span or not quality_policy.silence91(job):
        return cue['end']
    def key(text):
        return ''.join(text.split()).casefold().rstrip('。.!！?？')
    if cue['end'] <= card_span[1] and key(cue['text']) in map(key, lines):
        return min(card_span[0], cue['end'])
    return cue['end']


def trim_store_dialogue(ff, shot, start, end, removals, work, index):
    if not removals:
        return trim_dialogue_shot(ff, shot, start, end, work, index)
    ranges = list(zip([start, *(right for _, right in removals)], [*(left for left, _ in removals), end]))
    filters = []
    for number, (begin, finish) in enumerate(ranges):
        filters += [f'[0:v]trim=start={begin}:end={finish},setpts=PTS-STARTPTS[v{number}]',
                    f'[0:a]atrim=start={begin}:end={finish},asetpts=PTS-STARTPTS[a{number}]']
    inputs = ''.join(f'[v{number}][a{number}]' for number in range(len(ranges)))
    filters.append(f'{inputs}concat=n={len(ranges)}:v=1:a=1[v][a]')
    target = os.path.join(work, f'trimmed_{index:03d}.mp4')
    run_ff(ff, ['-i', shot, '-filter_complex', ';'.join(filters), '-map', '[v]', '-map', '[a]',
                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-c:a', 'aac', target],
           f'trim verified dialogue pauses in clip {index + 1}')
    return target


def dialogue_pace_adjustment(rate, language, duration, intervals, max_duration=None):
    """Prefer exact duration, then use a bounded amount of the film duration tolerance."""
    high = 5.2 if language == 'zh' else 3.0
    if rate <= high or not intervals:
        return None
    factor = max(0.8, (high - 0.05) / rate)
    if rate * factor > high:
        return None
    head = max(0.0, intervals[0][0] - 0.15)
    tail = max(0.0, duration - intervals[-1][1] - 0.15)
    trim = duration * (1 - factor)
    if head + tail < trim:
        if max_duration is None:
            return None
        # Leave one hundredth below the measured limit and a frame of duration headroom.
        factor = max(factor, (duration - head - tail) / max_duration)
        if factor >= 1 or rate * factor > high - 0.01:
            return None
        trim = min(head + tail, max(0.0, duration - max_duration * factor))
    start = max(0.0, trim - tail)
    return start, duration - (trim - start), factor


def adjust_store_pace(ff, fp, shot, language, wk, index, keep_dialogue_duration=False, planned_seconds=None):
    from speech_review import pace_factor, recognize, speech_intervals, speech_pace

    try:
        segments, info = recognize(shot, 'small', language, ff, word_timestamps=True, vad_filter=True)
        detected = (language or info.language).split('-')[0]
        rate = speech_pace(segments, detected)
    except (RuntimeError, ImportError) as exc:
        raise Stop(f'FILM_PACE_UNAVAILABLE: clip {index + 1}: {exc}', 2) from exc
    duration = probe(fp, shot)[0]
    intervals = speech_intervals(segments, duration)
    removed = []
    factor = pace_factor(rate, detected)
    previous = 0.0
    for position, (start, stop) in enumerate([*intervals, (duration, duration)]):
        gap = start - previous
        edge_margin = min(0.12, 0.12 * factor)
        if position == 0:
            if gap > edge_margin:
                removed.append((0.0, start - edge_margin))
        elif position == len(intervals):
            if gap > edge_margin:
                removed.append((previous + edge_margin, duration))
        elif gap > 0.45:
            margin = min(0.15, 0.15 * factor)
            removed.append((previous + margin, start - margin))
        previous = stop
    if keep_dialogue_duration:
        max_duration = max(duration, planned_seconds + 0.45) if planned_seconds is not None else None
        adjustment = dialogue_pace_adjustment(rate, detected, duration, intervals, max_duration)
        if adjustment is None:
            report = {'clip': index + 1, 'before': round(rate, 3), 'after': round(rate, 3), 'factor': 1.0}
            if rate > (5.2 if detected == 'zh' else 3.0):
                report['status'] = 'insufficient_safe_timing_margin'
            return shot, duration, report
        start, stop, factor = adjustment
        keep = [(start, stop)]
    else:
        if not removed and factor == 1.0:
            return shot, duration, {'clip': index + 1, 'before': round(rate, 3), 'after': round(rate, 3), 'factor': 1.0}
        keep = list(zip([0.0, *(stop for _, stop in removed)], [*(start for start, _ in removed), duration]))
    out = os.path.join(wk, f'paced_{index:03d}.mp4')
    filters = []
    keep = [(start, stop) for start, stop in keep if stop > start]
    for n, (start, stop) in enumerate(keep):
        filters.extend([
            f'[0:v]trim=start={start:.6f}:end={stop:.6f},setpts=PTS-STARTPTS[v{n}]',
            f'[0:a]atrim=start={start:.6f}:end={stop:.6f},asetpts=PTS-STARTPTS[a{n}]',
        ])
    inputs = ''.join(f'[v{n}][a{n}]' for n in range(len(keep)))
    filters.append(f'{inputs}concat=n={len(keep)}:v=1:a=1[v][a]')
    filters.extend([f'[v]setpts=PTS/{factor:.8f}[video]', f'[a]atempo={factor:.8f}[audio]'])
    run_ff(ff, ['-i', shot, '-filter_complex', ';'.join(filters), '-map', '[video]', '-map', '[audio]',
                '-r', str(FPS), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                '-c:a', 'aac', '-ar', str(SR), out], 'store speech pace')
    # Measure the transformed audio rather than assuming the encoder achieved the target.
    try:
        checked, _ = recognize(out, 'small', detected, ff, word_timestamps=True, vad_filter=True)
        measured = speech_pace(checked, detected)
    except (RuntimeError, ImportError) as exc:
        raise Stop(f'FILM_PACE_UNAVAILABLE: clip {index + 1}: {exc}', 2) from exc
    return out, probe(fp, out)[0], {'clip': index + 1, 'before': round(rate, 3), 'after': round(measured, 3), 'factor': factor}


def end_card(ff, card, idx, wk):
    color = str(card.get("color") or "F3ECDF").lstrip("#")
    dur = float(card.get("dur") or 2.2)
    out = os.path.join(wk, "s%03d.mp4" % idx)
    run_ff(ff, ["-f", "lavfi", "-t", "%.3f" % dur, "-i", "color=c=0x%s:s=%dx%d:r=%d" % (color, W, H, FPS),
                "-f", "lavfi", "-t", "%.3f" % dur, "-i", "anullsrc=r=%d:cl=stereo" % SR, "-c:v", "libx264", "-crf", "18",
                "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out], "end card")
    return out, dur


def add_music(ff, joined, music, db, total, wk):
    out = os.path.join(wk, "with_music.mp4")
    fc = ("[1:a]aresample=%d,aformat=channel_layouts=stereo,volume=%sdB,afade=t=out:st=%.3f:d=0.8[m];"
          "[0:a][m]amix=inputs=2:duration=first:normalize=0[a]" % (SR, db, max(0.0, total - 0.8)))
    run_ff(ff, ["-i", joined, "-stream_loop", "-1", "-i", music, "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", "%.3f" % total, out], "mixing music")
    return out


@lru_cache(maxsize=1)
def store_caption_font():
    windows_fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    if platform.system() == 'Windows' and (windows_fonts / 'msyh.ttc').is_file():
        return 'Microsoft YaHei'
    fc_list = shutil.which('fc-list')
    families = ''
    if fc_list:
        try:
            families = subprocess.run([fc_list, '--format', '%{family}\\n'], capture_output=True,
                                      text=True, encoding='utf-8', errors='replace', timeout=6).stdout
        except (OSError, subprocess.SubprocessError):
            pass
    if 'Microsoft YaHei' in families:
        return 'Microsoft YaHei'
    if 'Noto Sans SC' in families or any(
        path.is_file() for directory in (windows_fonts, Path.home() / 'Library/Fonts', Path('/Library/Fonts'))
        for path in directory.glob('NotoSansSC*')
    ):
        return 'Noto Sans SC'
    if platform.system() == 'Windows':
        return 'Microsoft JhengHei' if (windows_fonts / 'msjh.ttc').is_file() else 'Arial'
    return FONTS.get(platform.system(), FONTS['Linux'])[0]


def pick_font(job, text):
    if job.get('script_rules_revision') in ('64', '65', '81', quality_policy.EXP_SCRIPT) and not quality_policy.ordinary_fiction(job):
        return store_caption_font()
    if job.get("font"):
        return job["font"]
    cjk, latin = FONTS.get(platform.system(), FONTS["Linux"])
    return cjk if CJK.search(text) else latin


def store_caption_layout(text, font='Microsoft YaHei', *, measure=None):
    """Pure single-line check. Optional measure(family, size, bold) returns a width function."""
    line = ass_escape(' '.join(text.splitlines())).strip()
    if not line:
        raise ValueError('SUBTITLE_LAYOUT_INVALID: empty store caption')
    latin = not CJK.search(line) and bool(re.search('[A-Za-z]', line))
    family = 'Arial' if latin else font
    room = W - 2 * (42 + 4 + 1)
    for size in ((37,) if latin else range(57, 48, -1)):
        getlength = measure(family, size, not latin) if measure else None
        if getlength:
            width = getlength(line)
        else:
            width = size * sum(.35 if c.isspace() else .65 if c.isascii() and c.islower() and c not in 'mw'
                               else 1 for c in line)
        if width <= room:
            return {'text': line, 'font': family, 'size': size, 'bold': not latin}
    raise ValueError(f'FILM_SUBTITLE_SPLIT_REQUIRED: {family} {size}px 单行超宽，请精简字幕，保留原时间轴')


def store_caption_preflight(text, font=None):
    """Use the renderer's local font metrics without producing ASS or changing the cue."""
    return store_caption_layout(text, font or store_caption_font(), measure=store_font_measure)


def store_script_caption(text, font, bottom=271):
    layout = store_caption_preflight(text, font)
    if not 0 <= bottom < H - layout['size']:
        raise ValueError('SUBTITLE_LAYOUT_INVALID: invalid store caption')
    bold = 1 if layout['bold'] else 0
    return rf"{{\q2\fn{layout['font']}\fs{layout['size']}\b{bold}}}" + layout['text']


@lru_cache(maxsize=8)
def store_font_path(font, bold=True):
    windows_fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    paths = {'Microsoft YaHei': windows_fonts / 'msyhbd.ttc', 'Microsoft JhengHei': windows_fonts / 'msjhbd.ttc',
             'Arial': windows_fonts / ('arialbd.ttf' if bold else 'arial.ttf'),
             'PingFang SC': Path('/System/Library/Fonts/PingFang.ttc')}
    candidate = paths.get(font)
    if not candidate or not candidate.is_file():
        fontconfig = shutil.which('fc-match')
        if not fontconfig:
            return None
        try:
            style = 'Bold' if bold else 'Regular'
            candidate = Path(subprocess.run([fontconfig, '--format', '%{file}', f'{font}:style={style}'],
                                            capture_output=True, text=True, encoding='utf-8', errors='replace',
                                            check=True, timeout=6).stdout.strip())
        except (OSError, subprocess.SubprocessError):
            return None
    return candidate


@lru_cache(maxsize=24)
def store_font_measure(font, size=87, bold=True):
    candidate = store_font_path(font, bold)
    if candidate is None:
        return None
    try:
        from PIL import ImageFont
        return ImageFont.truetype(str(candidate), size).getlength
    except (OSError, ImportError):
        return None


def ass_escape(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def write_ass(path, job, cues, card_span, font):
    size = int(job.get("font_size") or 72)
    bottom = int(H * float(job.get("subtitle_bottom") or 28) / 100.0)
    fmt = ("Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
           "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")
    style = u"Style: %s,{f},%d,%s,%s,%s,&H00000000,-1,0,0,0,100,100,0,0,1,%d,0,%d,60,60,%d,1\n"
    head = u"[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\n\n[V4+ Styles]\nFormat: Name, %s\n" % (W, H, fmt)
    revision64 = job.get('script_rules_revision') in ('64', '65', '81', quality_policy.EXP_SCRIPT)
    store_film = job.get('film_profile') == 'store_v2' or (revision64 and not quality_policy.ordinary_fiction(job))
    if store_film:
        font, bottom = store_caption_font(), 271
    boxed = not store_film and job.get('subtitle_style') == 'box'
    size2 = max(24, round(size * 0.72))
    box = ("Style: %s,{f},%d,%s,%s,&H50141414,&H00000000,-1,0,0,0,100,100,0,0,"
           "3,16,0,2,60,60,%d,1\n")
    if store_film:
        for label, family, pixels, bold in [('Sub', font, 57, -1), ('Sub2', 'Arial', 37, 0)]:
            head += (f'Style: {label},{family},{pixels},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,'
                     f'{bold},0,0,0,100,100,0,0,1,4,1,2,42,42,{bottom},1\n')
    for label, pixels, colour, outline in ([] if store_film else [
            ('Sub', size, '&H00FFFFFF', 7), ('Sub2', size2, '&H008AE0F5', 6)]):
        row = box % (label, pixels, colour, colour, bottom) if boxed else (
            style % (label, pixels, colour, colour, '&H00000000' if store_film else '&H00141414', outline, 2, bottom))
        head += row.replace("{f}", font)
    head += (style % ("Badge", 30, "&H00FFFFFF", "&H00FFFFFF", "&H00141414", 3, 7, 60)).replace("{f}", font)
    head += (style % ("Card", 110, "&H00232D3C", "&H00232D3C", "&H00FFFFFF", 0, 5, 0)).replace("{f}", font)
    closing = ("Style: Closing,{f},80,&H00FFFFFF,&H00FFFFFF,&H50141414,&H00000000,"
               "-1,0,0,0,100,100,0,0,3,16,0,8,60,60,%d,1\n")
    top = job.get('closing_overlay_top', 220)
    if store_film:
        closing = style % ("Closing", 80, "&H00FFFFFF", "&H00FFFFFF", "&H00000000", 8, 8, top)
    else:
        closing %= top
    head += closing.replace("{f}", font)
    head += u"\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    rows = []
    for index, cue in enumerate(cues, 1):
        start, end = ass_time(cue['start']), ass_time(cue['end'])
        upper = bottom
        if store_film:
            try:
                if cue.get('text2'):
                    lower = store_script_caption(cue['text2'], font, bottom)
                    rows.append(f'Dialogue: 0,{start},{end},Sub2,,0,0,{bottom},,{lower}')
                    upper += (57 if CJK.search(cue['text2']) else 37) + 16
                primary_end = primary_caption_end(job, cue, card_span)
                if primary_end > cue['start']:
                    primary = store_script_caption(cue['text'], font, upper)
                    rows.append(f'Dialogue: 0,{start},{ass_time(primary_end)},Sub,,0,0,{upper},,{primary}')
            except ValueError as exc:
                raise Stop(f'{exc} (cue {index})', 2) from exc
            continue
        padding = 16 if boxed else 7
        if cue.get('text2'):
            second = cue['text2'].strip()
            if len(re.sub(r'\s+', '', second)) > 26 or len(second.splitlines()) != 1:
                raise Stop(f'SUBTITLE_SECONDARY_SPLIT_REQUIRED: cue {index} exceeds 26 characters or one line', 2)
            try:
                lower_text = safe_subtitle_text(second, W, H, size2, bottom, padding, max_lines=1)
            except ValueError as exc:
                raise Stop(f'SUBTITLE_SECONDARY_SPLIT_REQUIRED: cue {index} exceeds safe width', 2) from exc
            rows.append(f'Dialogue: 0,{start},{end},Sub2,,0,0,{bottom},,{lower_text}')
            upper += size2 + 56
        primary_end = primary_caption_end(job, cue, card_span)
        if primary_end <= cue['start']:
            continue
        end = ass_time(primary_end)
        primary = safe_subtitle_text(cue['text'], W, H, size, upper, padding)
        rows.append(f'Dialogue: 0,{start},{end},Sub,,0,0,{upper},,{primary}')
    legacy_brand_badge = job.get('script_rules_revision') in ('81', quality_policy.EXP_SCRIPT) and job.get('badge') == 'ThinkNova 生成 · Made with ThinkNova'
    if job.get("badge") and not legacy_brand_badge:
        rows.append(u"Dialogue: 0,%s,%s,Badge,,0,0,0,,%s" % (ass_time(0), ass_time(card_span[0] if card_span else job["_total"]), ass_escape(job["badge"])))
    if card_span:
        overlay = job.get('closing_overlay')
        card_style = 'Closing' if overlay else 'Card'
        if overlay:
            try:
                story_overlay = (job.get('script_rules_revision') in ('81', quality_policy.EXP_SCRIPT)
                                 or (job.get('script_rules_revision') == '65' and job.get('story_narrative') is True))
                lines = [safe_subtitle_text(x, W, H, 80, job.get('closing_overlay_top', 220), 16,
                                            max_lines=2 if story_overlay else 1, allow_shrink=False,
                                            measure=store_font_measure(font) if story_overlay else None)
                         for x in overlay]
            except ValueError as exc:
                raise Stop('FILM_CLOSING_OVERLAY_INVALID: shorten the closing text', 2) from exc
        else:
            lines = [ass_escape(x) for x in job.get('end_card', {}).get('lines', [])]
        if lines:
            rows.append(u"Dialogue: 0,%s,%s,%s,,0,0,0,,%s" % (ass_time(card_span[0]), ass_time(card_span[1]), card_style, u"\\N".join(lines)))
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(head + u"\n".join(rows) + u"\n")


def burn(ff, src, wk, font):
    """Run inside the work folder with a bare file name: avoids escaping drive letters in the filter string."""
    out = os.path.join(wk, "burned.mp4")
    err = run_ff(ff, ["-v", "info", "-i", src, "-vf", "ass=subs.ass", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                      "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", out], "burning subtitles (needs ffmpeg built with libass)", cwd=wk)
    used = sorted(set(re.findall(r"fontselect: \(([^,)]+)", err)))
    if used:
        print("  fonts used: %s (asked for %s). Look at the contact sheet to confirm the text is readable." % (", ".join(used), font))
    return out


def load_job(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        raise SystemExit(0 if argv else 1)
    if argv[0] == "--clips":
        if "--out" not in argv:
            raise Stop("--clips needs --out final.mp4")
        k = argv.index("--out")
        files = argv[1:k]
        if not files or k + 1 >= len(argv):
            raise Stop("Usage: python assemble.py --clips a.mp4 b.mp4 --out final.mp4")
        return {"out": argv[k + 1], "clips": [{"file": f} for f in files]}, os.getcwd()
    path = argv[0]
    if not os.path.isfile(path):
        raise Stop("Job file not found: %s" % path)
    try:
        job = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise Stop("job file is not valid JSON: %s" % e)
    return job, os.path.dirname(os.path.abspath(path))


def validate_job(job):
    if not isinstance(job, dict) or not isinstance(job.get('out'), str) or not job['out']:
        raise Stop('INVALID_JOB: out must be a nonempty file path')
    if not isinstance(job.get('clips'), list) or not job['clips']:
        raise Stop('INVALID_JOB: clips must be a nonempty array')
    def number(value, field, minimum=0):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
            raise Stop('INVALID_JOB: %s must be a finite number >= %s' % (field, minimum))
    if 'film' in job and not isinstance(job['film'], bool):
        raise Stop('INVALID_JOB: film must be boolean')
    if job.get('explainer_preview') and (not job.get('film') or job.get('film_profile')
            or not 3 <= len(job.get('clips', [])) <= 5):
        raise Stop('FILM_EXPLAINER_PREVIEW_INVALID: use film=true with three to five clips', 2)
    if job.get('film_type') == 'explainer':
        from store_film import validate_explainer_durations
        durations = [clip.get('planned_seconds', clip.get('dur')) if isinstance(clip, dict) else None
                     for clip in job['clips']]
        try:
            validate_explainer_durations(durations, minimum=30 if job.get('story_narrative') is True else 45)
        except ValueError as exc:
            raise Stop(str(exc), 2) from exc
        if job.get('short_dialogue_seconds', sum(durations)) != sum(durations):
            raise Stop('FILM_EXPLAINER_DURATION_INVALID: total differs from segment plan', 2)
        if sum(isinstance(clip, dict) and 'cutaway' in clip for clip in job['clips']) > 1:
            raise Stop('FILM_EXPLAINER_CUTAWAY_LIMIT: use one lifestyle cutaway at most', 2)
    if 'closing_overlay' in job and not (quality_policy.silence91(job) and job['closing_overlay'] == []):
        lines = job['closing_overlay']
        top = job.get('closing_overlay_top', 220)
        if (job.get('end_card') or not isinstance(lines, list) or not 1 <= len(lines) <= 3
                or not all(isinstance(line, str) and line.strip()
                           and len(line) <= (120 if job.get('story_narrative') is True or job.get('script_rules_revision') in ('81', quality_policy.EXP_SCRIPT) else 24) for line in lines)
                or type(top) is not int or not 150 <= top <= 380):
            raise Stop('FILM_CLOSING_OVERLAY_INVALID: use short lines in the upper safe area', 2)
    if 'speech_language' in job and not isinstance(job['speech_language'], str):
        raise Stop('INVALID_JOB: speech_language must be text')
    for index, clip in enumerate(job['clips']):
        prefix = 'clips[%d]' % index
        if not isinstance(clip, dict) or not isinstance(clip.get('file'), str) or not clip['file']:
            raise Stop('INVALID_JOB: %s.file must be a nonempty file path' % prefix)
        if job.get('film_rules_revision') == '2.4' and 'cutaway' in clip:
            cutaway = clip['cutaway']
            limit = cutaway.get('dur') if isinstance(cutaway, dict) else None
            max_duration = 3 if job.get('film_type') == 'explainer' else 2
            if type(limit) not in (int, float) or not math.isfinite(limit) or not 0.1 < limit <= max_duration:
                raise Stop(f'FILM_DIALOGUE_CUTAWAY_DURATION: detail cutaway may last at most {max_duration} seconds', 2)
        for key in ('start', 'tail', 'dur'):
            if key in clip: number(clip[key], prefix + '.' + key, 0.101 if key == 'dur' else 0)
        if clip.get('fit', 'cover') not in ('cover', 'contain') or clip.get('audio', 'keep') not in ('keep', 'mute'):
            raise Stop('INVALID_JOB: %s fit/audio is unsupported' % prefix)
        for key in ('voice', 'text'):
            if key in clip and not isinstance(clip[key], str): raise Stop('INVALID_JOB: %s.%s must be text' % (prefix, key))
        if 'subs' in clip and (not isinstance(clip['subs'], list) or not all(isinstance(x, str) and x.strip() for x in clip['subs'])):
            raise Stop('INVALID_JOB: %s.subs must contain nonempty text' % prefix)
    for key in ('font_size', 'subtitle_bottom', 'max_dur'):
        if key in job: number(job[key], key, 0.01)
    if job.get('subtitle_bottom', 28) >= 100: raise Stop('INVALID_JOB: subtitle_bottom must be below 100')
    if 'music_db' in job: number(job['music_db'], 'music_db', -100)
    for key in ('music', 'font', 'badge', 'srt'):
        if key in job and not isinstance(job[key], str): raise Stop('INVALID_JOB: %s must be text' % key)
    if 'end_card' in job:
        card = job['end_card']
        if not isinstance(card, dict) or not isinstance(card.get('lines', []), list) or not all(isinstance(x, str) for x in card.get('lines', [])):
            raise Stop('INVALID_JOB: invalid end_card')
        number(card.get('dur', 2.2), 'end_card.dur', 0.101)
        if not re.fullmatch(r'#?[0-9A-Fa-f]{6}', str(card.get('color', 'F3ECDF'))): raise Stop('INVALID_JOB: invalid end_card.color')


def delivery_targets(output):
    stem = os.path.splitext(output)[0]
    return output, stem + '.srt', stem + '_sheet.jpg', output + '.film.json', output + '.check.txt'


def ensure_output_available(output, overwrite):
    if not overwrite and any(os.path.exists(path) for path in delivery_targets(output)):
        raise Stop('OUTPUT_EXISTS: use --overwrite to replace existing artifacts')


def playback_matches_timeline(measured, source_seconds, speed):
    expected = source_seconds / speed
    return abs(measured - expected) <= max(0.35, expected * 0.01)


def render_final_playback(ff, source, output, speed, source_seconds=None):
    if speed == 1.0:
        return source
    limit = ['-t', str(source_seconds / speed)] if source_seconds is not None else []
    run_ff(ff, ['-nostdin', '-i', source, *limit, '-filter:v', f'settb=AVTB,setpts=(PTS-STARTPTS)/{speed},fps={FPS}',
                '-filter:a', f'atempo={speed}',
                '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-movflags', '+faststart', output], 'final playback speed')
    return output


def run_delivery_check(ff, fp, video, srt, options):
    folder = os.path.dirname(video)
    cmd = [sys.executable, os.path.join(HERE, 'check.py'), video, '--sheet', folder,
           '--ffmpeg', ff, '--ffprobe', fp, '--allow-silent']
    if quality_policy.silence91(options):
        cmd += ['--quality-91']
        if options.get('planned_silence'):
            cmd += ['--planned-silence', json.dumps(options['planned_silence'])]
    if options['outro_start'] is not None:
        cmd += ['--film', '--outro-start', str(options['outro_start'])]
        if options.get('short_dialogue_seconds'):
            cmd += ['--planned-film-seconds', str(options['short_dialogue_seconds'])]
        if options.get('final_playback_rate') == 1.25:
            cmd += ['--store-final-playback']
            if options.get('expected_final_seconds') is not None:
                cmd += ['--expected-final-seconds', str(options['expected_final_seconds'])]
        if options.get('separate_end_card'):
            cmd += ['--separate-end-card']
        if options.get('explainer_preview'):
            cmd += ['--explainer-preview']
        if options.get('no_outro'):
            cmd += ['--no-outro']
        if 'segment_boundaries' in options:
            cmd += ['--store-boundaries', json.dumps(options['segment_boundaries'])]
        if options.get('film_schema_version') == 3:
            cmd += ['--v3-dialogue']
        if options.get('film_profile') == 'store_v2':
            cmd += ['--store-film', '--shop-name', options['shop_name'], '--featured-service', options['featured_service']]
        if options['speech_language']:
            cmd += ['--lang', options['speech_language']]
    if options.get('film_form') == 'music_brand':
        cmd += ['--music-brand', '--quality-58']
    elif quality_policy.enabled(options.get('quality_policy')):
        cmd += ['--native-dialogue' if quality_policy.native(options.get('quality_policy')) else '--quality-58']
    if srt:
        cmd += ['--srt', srt]
    if options['max_dur']:
        cmd += ['--max-dur', str(options['max_dur'])]
    if options.get('standard_production'):
        cmd += ['--standard-production']
    if options.get('dialogue_checked_per_clip'):
        cmd += ['--dialogue-checked-per-clip']
    try:
        checked = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
        report = checked.stdout + '\n' + checked.stderr
        code = checked.returncode
    except subprocess.TimeoutExpired:
        report, code = '  [FILM_CHECK_TIMEOUT] Film check timed out.', 2
    print(report, file=sys.stderr)
    diagnostics = []
    severity = 'error'
    for line in report.splitlines():
        if line.startswith('-- '):
            severity = 'warning' if line.startswith('-- WARN') else 'error'
        match = re.fullmatch(r'  \[([A-Za-z0-9_]+)\] (.+)', line)
        if match:
            diagnostics.append({'code': match[1], 'message': match[2], 'severity': severity})
    sheet = os.path.splitext(video)[0] + '_sheet.jpg'
    if code == 0 and not os.path.isfile(sheet):
        code = 0 if quality_policy.enabled(options.get('quality_policy')) else 2
        diagnostics.append({'code': 'CONTACT_SHEET_FAILED', 'message': 'No visual review artifact.'})
    if code and not diagnostics:
        diagnostics.append({'code': 'CHECK_FAILED', 'message': f'Film check exited with code {code}.'})
    return code == 0, diagnostics, sheet, report


def file_digest(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(stream.read()).hexdigest()


@contextlib.contextmanager
def staged_artifact(source, target):
    if os.name != 'nt':
        yield source
        return
    # A same-volume move from a private mkdtemp directory retains its ACL.
    # Create the file in the delivery directory so Windows inherits its ACL.
    staging = None
    try:
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(target)),
                                         prefix='.delivery-', delete=False) as output:
            staging = output.name
            with open(source, 'rb') as original:
                shutil.copyfileobj(original, output)
        if file_digest(source) != file_digest(staging):
            raise Stop('Delivery copy failed integrity verification')
        yield staging
    finally:
        if staging and os.path.exists(staging):
            os.unlink(staging)


def deliver(video, srt, sheet, output, options, result, warnings, overwrite, report=''):
    ensure_output_available(output, overwrite)
    _, target_srt, target_sheet, target_receipt, target_report = delivery_targets(output)
    film = options['outro_start'] is not None
    receipt = os.path.join(os.path.dirname(video), 'delivery-receipt.json')
    if film:
        try:
            quality_policy.check_playback_receipt(options.get('script_rules_revision'), result)
        except ValueError as exc:
            raise Stop(str(exc), 2) from exc
        report_file = os.path.join(os.path.dirname(video), 'delivery-check.txt')
        with open(report_file, 'w', encoding='utf-8') as stream:
            stream.write(report)
        with open(receipt, 'w', encoding='utf-8') as stream:
            json.dump({'sha256': file_digest(video), 'state': 'awaiting_review',
                       'machine_check': 'pass', 'outro_start': options['outro_start'],
                       **{key: result[key] for key in ('source_review93_sha256', 'script_rules_revision', 'story_narrative', 'toolkit_version',
                                                          'final_playback_rate', 'source_edit_seconds', 'duration_seconds', 'story_cadence', 'story_timing') if key in result},
                       **({key: result[key] for key in ('quality_policy_revision', 'silence_edit', 'final_quiet_intervals', 'privacy_source_binding', 'confirmed_dialogue')
                           if key in result} if quality_policy.silence91(options) else {}),
                       **quality_policy.receipt(options.get('quality_policy', {}), warnings),
                       **({'film_form': 'music_brand', 'speech_status': 'not_applicable',
                           'music_sha256': options['music_sha256']} if options.get('film_form') == 'music_brand' else {})}, stream)
    artifacts = [(video, output)]
    if srt:
        artifacts.append((srt, target_srt))
    if os.path.isfile(sheet):
        artifacts.append((sheet, target_sheet))
    if film:
        artifacts.extend([(report_file, target_report), (receipt, target_receipt)])
    with contextlib.ExitStack() as stack:
        ready = [(stack.enter_context(staged_artifact(src, dst)), dst) for src, dst in artifacts]
        if overwrite and os.path.isfile(target_receipt):
            os.remove(target_receipt)
        if not srt and overwrite and os.path.isfile(target_srt):
            os.remove(target_srt)
        if not film and overwrite and os.path.isfile(target_report):
            os.remove(target_report)
        # Publish the matching receipt last, only after every artifact is ready.
        for staged, destination in ready:
            os.replace(staged, destination)
    if film:
        result.update(delivery_state='awaiting_review', film_receipt=target_receipt, check_report=target_report)
    emit(dict(result, status='succeeded', output=output, machine_check='pass', visual_review='pending',
              warnings=warnings, contact_sheet=target_sheet))
    return 0


def save_pending(ff, video, srt, sheet, output, options, result, diagnostics, report):
    decoded = subprocess.run([ff, '-nostdin', '-v', 'error', '-xerror', '-i', video,
                              '-map', '0:v:0', '-map', '0:a:0?', '-f', 'null', '-'],
                             capture_output=True, timeout=180)
    if decoded.returncode:
        raise Stop('CHECK_FAILED: preview is not decodable', 2)
    folder = tempfile.mkdtemp(prefix='film_pending_', dir=os.path.dirname(output))
    preview = os.path.join(folder, 'preview.mp4')
    shutil.copyfile(video, preview)
    if srt:
        shutil.copyfile(srt, os.path.join(folder, 'preview.srt'))
    if os.path.isfile(sheet):
        shutil.copyfile(sheet, os.path.join(folder, 'preview_sheet.jpg'))
    receipt = preview + '.film.json'
    record = {'sha256': file_digest(preview), 'subtitle_sha256': file_digest(srt) if srt else None,
              'state': 'pending_check', 'machine_check': 'failed',
              'output': os.path.basename(output), 'options': options, 'result': result}
    with open(receipt, 'w', encoding='utf-8') as stream:
        json.dump(record, stream, ensure_ascii=False)
    return report_pending(preview, receipt, diagnostics, report, options.get('film_profile') == 'store_v2', result)


def report_pending(preview, receipt, diagnostics, report, diagnostics_only=False, details=None):
    log = os.path.join(os.path.dirname(preview), 'check.log')
    with open(log, 'w', encoding='utf-8') as stream:
        stream.write(report)
    sheet = os.path.splitext(preview)[0] + '_sheet.jpg'
    result = {'status': 'failed', 'delivery_state': 'pending_check', 'machine_check': 'failed',
          'exit_code': 2, 'error': 'CHECK_FAILED', 'preview': preview, 'pending_receipt': receipt,
          'diagnostic_log': log, 'diagnostics': diagnostics,
                    'contact_sheet': sheet if os.path.isfile(sheet) else None}
    if details and details.get('native_dialogue'):
        result['native_dialogue'] = details['native_dialogue']
    if details and details.get('source_dialogue_timing'):
        result['source_dialogue_timing'] = details['source_dialogue_timing']
    if details and details.get('missing_caption_lines'):
        result.update(missing_caption_lines=details['missing_caption_lines'], subtitle_timing='review_required',
                      next_action='Restore speech recognition and reassemble using the original clips.')
    if details and details.get('native_audio_issues'):
        result.update(native_audio_issues=details['native_audio_issues'],
                      next_action='Check the original ThinkNova result for the affected clip and retain its native audio.')
    if details and details.get('silence_edit'):
        for key in ('silence_edit', 'final_quiet_intervals', 'silence_review'):
            if key in details:
                result[key] = details[key]
        if details.get('silence_review'):
            result['next_action'] = 'Inspect silence_review and protected actions. Correct only verified timing or action errors, then run film --recheck.'
    if details and details.get('dialogue_review'):
        item = details['dialogue_review']
        result['dialogue_reviews'] = details.get('dialogue_reviews', [item])
        result.update(dialogue_review=item, stage=f"shot {item['clip']} line {item['line']}",
                      next_action='Listen to the original clip. Run python -m render.review_dialogue "<pending_receipt>" then film --recheck. Do not publish the preview.')
    if diagnostics_only and os.environ.get('THINKNOVA_REVIEW_PREVIEW') != '1':
        for key in ('preview', 'pending_receipt', 'contact_sheet'):
            result.pop(key)
        result.setdefault('next_action', 'Resolve the film check findings and ask support to recheck the local pending file.')
    emit(result)
    return 2


def pending_media(receipt):
    receipt = os.path.abspath(receipt)
    folder = os.path.dirname(receipt)
    if os.path.basename(receipt) != 'preview.mp4.film.json' or not os.path.basename(folder).startswith('film_pending_'):
        raise Stop('INVALID_PENDING_RECEIPT')
    with open(receipt, encoding='utf-8') as stream:
        record = json.load(stream)
    if record.get('state') != 'pending_check' or record.get('machine_check') != 'failed':
        raise Stop('INVALID_PENDING_RECEIPT')
    preview = os.path.join(folder, 'preview.mp4')
    srt = os.path.join(folder, 'preview.srt')
    if not os.path.isfile(preview) or file_digest(preview) != record.get('sha256'):
        raise Stop('PREVIEW_DIGEST_MISMATCH', 2)
    if record.get('subtitle_sha256'):
        if not os.path.isfile(srt) or file_digest(srt) != record['subtitle_sha256']:
            raise Stop('SUBTITLE_DIGEST_MISMATCH', 2)
    else:
        srt = None
    return record, preview, srt


def recheck(receipt, overwrite):
    receipt = os.path.abspath(receipt)
    folder = os.path.dirname(receipt)
    record, preview, srt = pending_media(receipt)
    name = record.get('output', '')
    options = record.get('options', {})
    outro = options.get('outro_start')
    if not name or os.path.basename(name) != name or name in ('.', '..') or not isinstance(outro, (int, float)) or not math.isfinite(outro) or outro <= 0:
        raise Stop('INVALID_PENDING_RECEIPT')
    if options.get('native_audio_issues'):
        issues = options['native_audio_issues']
        return report_pending(preview, receipt, issues, '\n'.join(item['message'] for item in issues),
                              options.get('film_profile') == 'store_v2', record['result'])
    output = os.path.join(os.path.dirname(folder), name)
    ensure_output_available(output, overwrite)
    ff, fp = tool('ffmpeg'), tool('ffprobe')
    # Validate a private copy so later edits cannot change what gets delivered.
    with tempfile.TemporaryDirectory(prefix='film_recheck_', dir=os.path.dirname(folder)) as work:
        video = os.path.join(work, 'delivery.mp4')
        shutil.copyfile(preview, video)
        if file_digest(video) != record['sha256']:
            raise Stop('PREVIEW_DIGEST_MISMATCH', 2)
        if srt:
            temp_srt = os.path.join(work, 'delivery.srt')
            shutil.copyfile(srt, temp_srt)
            if file_digest(temp_srt) != record['subtitle_sha256']:
                raise Stop('SUBTITLE_DIGEST_MISMATCH', 2)
        else:
            temp_srt = None
        if options.get('film_profile') == 'store_v2':
            options['quality_policy'] = quality_policy.store_policy(options.get('quality_policy'))
            source_seconds = record['result'].get('source_edit_seconds')
            speed = options.get('final_playback_rate', 1.0)
            if (type(source_seconds) in (int, float) and source_seconds > 0 and speed in (1.0, 1.25)
                    and not playback_matches_timeline(probe(fp, video)[0], source_seconds, speed)):
                raise Stop('FILM_PLAYBACK_TIMELINE_MISMATCH: reassemble the original clips with the current toolkit', 2)
        if record['result'].get('silence_review'):
            raise Stop('FILM_91_SILENCE_REMAINS: reassemble the original clips', 2)
        if record['result'].get('dialogue_review') or (options.get('caption_alignment_pending') and (options.get('require_caption_alignment') or not quality_policy.enabled(options.get('quality_policy')))):
            raise Stop('FILM_CAPTION_ALIGNMENT_PENDING: reassemble with verified subtitle timing', 2)
        passed, diagnostics, sheet, report = run_delivery_check(ff, fp, video, temp_srt, options)
        if options.get('caption_alignment_pending') and quality_policy.native(options.get('quality_policy')):
            diagnostics.append({'code':'FILM_CAPTION_ALIGNMENT_PENDING', 'message':'Existing subtitle timing remains estimated.'})
            record['result']['subtitle_timing'] = 'estimated_unverified'
        if not passed:
            if os.path.isfile(sheet):
                shutil.copyfile(sheet, os.path.splitext(preview)[0] + '_sheet.jpg')
            return report_pending(preview, receipt, diagnostics, report, options.get('film_profile') == 'store_v2', record['result'])
        return deliver(video, temp_srt, sheet, output, options, record['result'], diagnostics, overwrite, report)



def main():
    global STAGE
    argv = [a for a in sys.argv[1:] if a != '--json']
    overwrite = '--overwrite' in argv
    if overwrite: argv.remove('--overwrite')
    if argv[:1] == ['--recheck']:
        STAGE = 'check'
        if len(argv) != 2:
            raise Stop('Usage: assemble.py --recheck <preview.mp4.film.json> [--json] [--overwrite]')
        return recheck(argv[1], overwrite)
    job, base = load_job(argv)
    from source_review93 import verify
    try:
        review93 = verify(job, base)
    except (ValueError, OSError, TypeError) as exc:
        raise Stop('FILM_SOURCE_REVIEW_93_REQUIRED: retain originals; run film-source-review', 2) from exc
    privacy91_state = None
    if quality_policy.silence91(job):
        import privacy91
        privacy91_state = privacy91.validate(job, media=True, base=base)
        if privacy91_state is not None and (not isinstance(privacy91_state, dict)
                                           or privacy91_state.get('status') != 'ready'):
            code = (privacy91_state.get('error', 'FILM_PRIVACY_REVIEW_REQUIRED')
                    if isinstance(privacy91_state, dict) else 'FILM_PRIVACY_REVIEW_REQUIRED')
            raise Stop(code, 2)
    try:
        from store_storyboard import resolve_film_profile
        resolve_film_profile(job)
        quality_policy.check_film_audio_inputs(job)
    except ValueError as exc:
        raise Stop(str(exc), 2) from exc
    store_film = quality_policy.store_job(job)
    if store_film:
        job['film_profile'] = 'store_v2'
    revision64 = store_film and job.get('script_rules_revision') in ('64', '65', '81', quality_policy.EXP_SCRIPT)
    revision65 = store_film and job.get('script_rules_revision') == '65'
    story_narrative = revision65 and job.get('story_narrative') is True
    storyboard81 = store_film and job.get('script_rules_revision') in ('81', quality_policy.EXP_SCRIPT)
    silence91 = quality_policy.silence91(job)
    if silence91 and (not store_film or not (story_narrative or storyboard81)):
        raise Stop('FILM_91_PROFILE_REQUIRED: use the native 65 story or 81 storyboard profile', 2)
    music_brand = job.get('film_form') == 'music_brand'
    if music_brand:
        from music_brand import validate as validate_music
        try:
            validate_music(job, base)
        except ValueError as exc:
            raise Stop(str(exc), 2) from exc
    if silence91 and ((job.get('music') and not music_brand) or job.get('ambience') or job.get('srt')):
        raise Stop('FILM_91_NATIVE_TIMELINE_REQUIRED: no masking audio or external subtitle timeline', 2)
    if storyboard81:
        from store_storyboard import add_event_logo, validate_film, validate_overlays
        overlay_report = []
        try:
            if not music_brand:
                if review93:
                    from quality91 import reviewed_render_clips
                    job['clips'] = reviewed_render_clips(job)
                from store_storyboard import render_validation_clips
                validate_film(render_validation_clips(job), job.get('speech_language'), job.get('reversals'),
                              experimental=quality_policy.experimental_store(job))
            add_event_logo(job, overlay_report)
            validate_overlays(job['clips'])
        except ValueError as exc:
            raise Stop(str(exc), 2) from exc
        if not music_brand and (job.get('music') or job.get('end_card') or (not silence91 and not job.get('closing_overlay'))):
            raise Stop('FILM_81_CLOSING_OR_AUDIO_INVALID: use closing_overlay and optional ambience', 2)
        if any(clip.get('cutaway') for clip in job['clips']):
            raise Stop('FILM_81_USE_PRODUCT_OVERLAYS', 2)
        job['quality_policy'] = quality_policy.store_policy()
    if store_film:
        from render.native_dialogue import inspect_store_clip, script_lines
    thermal_warnings = []
    speech_warnings = []
    for index, clip in enumerate(job.get('clips', []), 1):
        if not isinstance(clip.get('shot_review'), dict) or clip['shot_review'].get('scope') != 'thermal':
            continue
        source = resolve(base, clip.get('file', ''))
        decision = quality_policy.thermal_review_decision(clip, file_digest(source) if os.path.isfile(source) else None)
        if decision and decision['status'] == 'hold_segment':
            raise Stop(quality_policy.thermal_review_failure(index, decision), 2)
        if decision and decision['status'] == 'needs_recheck':
            thermal_warnings.append({'code': 'FILM_THERMAL_REVIEW_PENDING', 'severity': 'warning',
                                     'clip': index, 'task_no': clip.get('task_id'),
                                     'message': str(decision['reason'])})
    story_timing = None
    if 'story_plan' in job and not story_narrative:
        raise Stop('FILM_STORY_PLAN_INVALID: use the revision 65 story profile for this plan', 2)
    if story_narrative:
        from store_editorial import validate_story_turns
        from story_plan import check_story_segments, validate_story_plan
        try:
            if 'story_plan' in job:
                story_timing = validate_story_plan(job['story_plan'], (job.get('closing_overlay') or None)
                                                   if silence91 else job.get('closing_overlay', []))
                check_story_segments(job['story_plan'], job['clips'])
            else:
                validate_story_turns(job['clips'])
        except ValueError as exc:
            raise Stop(str(exc), 2) from exc
    standard_production = revision64 and not story_narrative and job.get('require_caption_alignment') is not True
    if revision64:
        if job.get('srt'):
            raise Stop('FILM_STORE_USE_SCRIPT_DIALOGUE: store subtitles are derived from dialogue', 2)
        max_lines = 15 if storyboard81 else (8 if revision65 or standard_production else 6)
        minimum_lines = 0 if music_brand or story_narrative else (1 if standard_production or storyboard81 else 4)
        for index, clip in enumerate(job.get('clips', []), 1):
            lines = [] if music_brand else clip.get('dialogue')
            if story_narrative:
                review = clip.get('segment_review') or {}
                source = resolve(base, clip.get('file', ''))
                if review.get('status') != 'pass' or not clip.get('task_id') or review.get('task_id') != clip['task_id'] \
                        or not os.path.isfile(source) or review.get('source_sha256') != file_digest(source):
                    raise Stop(f'FILM_SEGMENT_REVIEW_REQUIRED: clip {index} needs its approved original', 2)
            if not isinstance(lines, list) or not minimum_lines <= len(lines) <= max_lines or any(
                not isinstance(line, dict) or not isinstance(line.get('text'), str) or not line['text'].strip()
                for line in lines
            ):
                raise Stop(f'FILM_STORE_USE_SCRIPT_DIALOGUE: clip {index} requires {minimum_lines}–{max_lines} lines', 2)
            clip['subs'] = [line['text'] for line in lines]
            for cue, text in enumerate(clip['subs'], 1):
                try:
                    store_script_caption(text, pick_font(job, text))
                except ValueError as exc:
                    raise Stop(f'{exc} (clip {index}, line {cue})', 2) from exc
    verified_srt = bool(job.get('film_rules_revision') == '2.4' and job.get('srt'))
    if store_film and job.get('srt') and not verified_srt:
        raise Stop('FILM_STORE_USE_CLIP_CAPTIONS: use subs/subs2 so captions follow speech edits', 2)
    if store_film:
        job['quality_policy'] = quality_policy.store_policy(None if story_timing is not None else job.get('quality_policy'))
    relaxed = quality_policy.enabled(job.get('quality_policy'))
    if store_film:
        job.update(film=True, font_size=90, subtitle_bottom=12, subtitle_style='outline')
        from store_film import validate_beats
        if not storyboard81:
            if job.get('film_schema_version') == 3:
                counts = (3, 4) if job.get('film_type') == 'explainer' else (1, 2)
                if not job.get('short_dialogue_seconds') or job.get('dialogue_segment_count') not in counts:
                    raise Stop('FILM_DIALOGUE_SEGMENTS_INVALID', 2)
            else:
                try:
                    validate_beats(job.get('clips', []), job.get('film_type'))
                except ValueError as exc:
                    raise Stop(str(exc), 2) from exc
        for key in (('featured_service',) if job.get('script_rules_revision') in ('59', '60', '64', '65', '81', quality_policy.EXP_SCRIPT) else ('shop_name', 'featured_service')):
            if not isinstance(job.get(key), str) or not job[key].strip():
                raise Stop(f'FILM_PROFILE_REQUIRED: {key}', 2)
    validate_job(job)
    if not job.get("out") or not job.get("clips"):
        raise Stop("job needs \"out\" and at least one entry in \"clips\".")
    ff, fp = tool("ffmpeg"), tool("ffprobe")
    out = resolve(base, job["out"])
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    targets = delivery_targets(out)
    ensure_output_available(out, overwrite)
    for clip in job['clips']:
        for key in ('file', 'voice'):
            if clip.get(key) and os.path.normcase(os.path.realpath(resolve(base, clip[key]))) in [os.path.normcase(os.path.realpath(p)) for p in targets]: raise Stop('OUTPUT_IS_INPUT: source must not be overwritten')
    music = resolve(base, job["music"]) if job.get("music") else None
    if music and not os.path.isfile(music):
        raise Stop("Music file not found: %s (remove \"music\" to make the video without music)" % music)
    wk = tempfile.mkdtemp(prefix="assemble_", dir=os.path.dirname(os.path.abspath(out)))
    repair_marker = os.path.join(base, 'speech-runtime-recovery.json')
    if relaxed and os.path.isfile(repair_marker):
        shutil.copyfile(repair_marker, os.path.join(wk, 'speech-runtime-recovery.json'))
    final_out = out
    out = os.path.join(wk, 'delivery.mp4')
    try:
        parts, cues, t = [], [], 0.0
        pace_report = []
        native_edit = store_film and not music_brand and quality_policy.native(job.get('quality_policy')) and not job.get('srt')
        if silence91 and not native_edit and not music_brand:
            raise Stop('FILM_91_NATIVE_TIMELINE_REQUIRED', 2)
        segment_boundaries = []
        protected_names = ()
        if job.get('film_rules_revision') == '2.4':
            names = (job.get('shop_name'), job.get('brand_name'), job.get('featured_service'))
            protected_names = tuple(dict.fromkeys(name.strip() for name in names if isinstance(name, str) and name.strip()))
        caption_alignment_pending = False
        caption_alignment_used = False
        caption_alignment_estimated = False
        missing_caption_lines = []
        review_gaps, human_reviews = [], []
        review_input = json.loads(os.environ.get('THINKNOVA_DIALOGUE_REVIEW') or 'null') or []
        if isinstance(review_input, dict):
            review_input = [review_input]
        prepared = []
        native_issues = []
        native_reports = []
        source_reports = {}
        transcripts = {}
        for i, c in enumerate(job["clips"]):
            print("Shot %d/%d: %s" % (i + 1, len(job["clips"]), os.path.basename(c.get("file", "?"))))
            if ((not store_film or (revision64 and not story_narrative))
                    and c.get('dialogue') and not c.get('voice') and c.get('audio') != 'mute'):
                from render.shot_dialogue import inspect_source, protect_cut, reviewed_source
                source = Path(resolve(base, c['file']))
                if source.is_file() and not str(source).lower().endswith(IMAGE_EXT):
                    duration, _, has_audio = probe(fp, str(source))
                    lines = c['dialogue']
                    if not isinstance(lines, list) or any(not isinstance(line, dict)
                            or not isinstance(line.get('text'), str) or not line['text'].strip() for line in lines):
                        raise Stop(f'FILM_DIALOGUE_INVALID: clip {i + 1}', 2)
                    try:
                        verified = reviewed_source(job, base, i, review93, source, duration)
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        raise asr_stop(f'shot {i + 1}', c, source, 'evidence_invalid', clip=i + 1) from exc
                    if verified:
                        report, transcripts[i] = verified
                        if not has_audio:
                            raise asr_stop(f'shot {i + 1}', c, source, 'evidence_invalid', clip=i + 1)
                    else:
                        report = inspect_source(source, lines, job.get('speech_language'), ff, duration, has_audio,
                                                Path(base) / '.native-dialogue', c.get('task_id'),
                                                c.get('dialogue_critical_terms') or job.get('dialogue_critical_terms') or (),
                                                resume=os.environ.get('THINKNOVA_RESUME_CAPTIONS') == '1', offline=silence91)
                    protect_cut(dict(c, trim_opening_dialogue=False) if verified else c, duration, report,
                                require_complete=store_film)
                    if silence91 and store_film and not verified:
                        from render.review_dialogue import gaps as bounded_gaps
                        if (not report.get('retried_missing') and not report.get('retry_unavailable')
                                and bounded_gaps(report, i + 1)):
                            report = inspect_source(source, lines, job.get('speech_language'), ff, duration, has_audio,
                                                    Path(base) / '.native-dialogue', c.get('task_id'),
                                                    c.get('dialogue_critical_terms') or job.get('dialogue_critical_terms') or (),
                                                    resume=True, offline=True)
                            protect_cut(c, duration, report, require_complete=True)
                    source_reports[i] = {'clip': i + 1, **report}
            if store_film:
                if c.get('fit', 'cover') != 'cover':
                    raise Stop(f'FILM_SOURCE_FILL_UNSUPPORTED: clip {i + 1}', 2)
                source = resolve(base, c['file'])
                try:
                    check_store_source(ff, fp, source, i + 1)
                except Stop as error:
                    if not relaxed or not str(error).startswith(('FILM_SOURCE_NOT_PORTRAIT', 'FILM_SOURCE_BLACK_BARS')):
                        raise
                    pace_report.append({'clip':i + 1,'status':'portrait_reframed','reason':str(error)})
            if music_brand:
                native_reports.append({})
            elif store_film:
                source = Path(resolve(base, c['file']))
                if not str(source).lower().endswith(IMAGE_EXT):
                    duration, _, has_audio = probe(fp, str(source))
                    native = inspect_store_clip(source, c, job.get('speech_language'), ff, duration, has_audio,
                                                Path(base) / '.native-dialogue', source_reports.get(i),
                                                resume=os.environ.get('THINKNOVA_RESUME_CAPTIONS') == '1', offline=silence91)
                    if i in transcripts:
                        native.update(timing_source='local_transcript', transcript_sha256=source_reports[i]['transcript_sha256'])
                    if (not story_narrative or script_lines(c)) and native['status'] in ('missing_audio', 'silent_audio', 'dialogue_mismatch'):
                        native_issues.append({'code': native['code'], 'clip': i + 1, 'task_no': native['task_id'],
                                              'message': f"Clip {i + 1}: {native['status']}." +
                                              (f" Evidence: {native['evidence']}." if native.get('evidence') else '')})
                    native_reports.append(native)
                else:
                    native_reports.append({})
            shot, dur = norm_shot(ff, fp, base, c, i, wk)
            if not relaxed and job.get('explainer_preview') and not 9.95 <= dur <= 15.05:
                raise Stop(f'FILM_EXPLAINER_SEGMENT_DURATION: clip {i + 1} is outside 10-15 seconds', 2)
            planned_clip = c.get('planned_seconds', c.get('dur')) if job.get('film_type') == 'explainer' else None
            if not relaxed and planned_clip is not None and abs(dur - planned_clip) > 0.1:
                raise Stop(f'FILM_EXPLAINER_SEGMENT_DURATION: clip {i + 1} measured {dur:.2f}s, planned {planned_clip}s', 2)
            if not relaxed and job.get('dialogue_segment_count') == 2 and abs(dur - 15) > 0.5:
                raise Stop(f'FILM_DIALOGUE_SEGMENT_DURATION: clip {i + 1} is {dur:.2f}s; expected 15s', 2)
            if relaxed and not quality_policy.native(job.get('quality_policy')):
                shot, dur, trimming = trim_store_blank(ff, shot, dur, wk, i, len(job['clips']))
                if trimming:
                    pace_report.append({'status':'boundary_trimmed', **trimming})
            prepared.append((shot, dur))
        windows = [[] for _ in prepared]
        reliable = [[] for _ in prepared]
        cuts = [(0, duration) for _, duration in prepared]
        edit_report = []
        internal_cuts = [[] for _ in prepared]
        planned_silence = []
        gap_report = [[] for _ in prepared]
        visual_windows = {}
        if native_edit:
            for i, (shot, dur) in enumerate(prepared):
                windows[i] = sorted(native_reports[i].get('cues', {}).values())
                if native_reports[i].get('status') == 'aligned' and 'cutaway' not in job['clips'][i]:
                    reliable[i] = windows[i]
            if story_narrative:
                for index, clip in enumerate(job['clips']):
                    if script_lines(clip):
                        continue
                    duration = prepared[index][1]
                    action = clip.get('action_window', [0, duration])
                    if (not isinstance(action, list) or len(action) != 2
                            or any(type(value) not in (int, float) or not math.isfinite(value) for value in action)
                            or not 0 <= action[0] < action[1] <= duration):
                        raise Stop(f'FILM_STORY_ACTION_WINDOW_INVALID: clip {index + 1}', 2)
                    visual_windows[index] = tuple(action)
                    reliable[index] = [tuple(action)]
            planned = job.get('short_dialogue_seconds')
            minimum = planned - max(2, planned * 0.1) if planned else (45 if job.get('film_type') == 'explainer' else 30)
            if not planned and job.get('end_card'):
                minimum -= float(job['end_card'].get('dur') or 2.2)
            budget = max(0.0, sum(dur for _, dur in prepared) - minimum - 0.08)
            if story_narrative or storyboard81:
                source_seconds = sum(dur for _, dur in prepared)
                budget = source_seconds if silence91 else max(0.0, source_seconds - 37.5 - 0.08)
            if silence91:
                from render.check_quality91 import asr_reason, detect, speech_windows, protected_windows, plan_edits
                for i, (shot, duration) in enumerate(prepared):
                    STAGE = f'shot {i + 1}'
                    native = native_reports[i]
                    current = job['clips'][i]
                    original = resolve(base, current['file'])
                    candidates, pending_windows, confirmed_windows = [], [], []
                    try:
                        if script_lines(job['clips'][i]) and native.get('status') != 'aligned':
                            from render.review_dialogue import gaps as bounded_gaps, confirmed_cue
                            source_report = source_reports.get(i, {})
                            candidates = bounded_gaps(source_report, i + 1)
                            missing = native.get('missing_lines') or []
                            if missing:
                                STAGE += ' line ' + ','.join(map(str, missing))
                            if (not candidates or native.get('status') != 'timing_pending'
                                    or missing != [item['line'] for item in candidates] or not source_report.get('retried_missing')):
                                cause = native.get('cause') or source_report.get('cause') or source_report.get('reason')
                                reason = asr_reason(cause) if cause else 'dialogue_mismatch'
                                raise asr_stop(STAGE, current, original, reason, clip=i + 1, lines=missing)
                            offset = source_report['applied_cut'][0]
                            for item in candidates:
                                a, b = item['candidate_source_seconds']
                                if b > offset + duration + 0.001:
                                    raise ValueError('FILM_91_ASR_UNVERIFIED: candidate outside rendered clip')
                                if review_input:
                                    approval = next((r for r in review_input if r.get('gap') == item), None)
                                    a, b = confirmed_cue(item, approval)
                                    native['cues'][str(item['line'] - 1)] = [a - offset, b - offset]
                                    confirmed_windows.append((a - offset, b - offset))
                                    human_reviews.append(approval)
                                else:
                                    review_gaps.append(item)
                                    pending_windows.append((a - offset, b - offset))
                            if confirmed_windows:
                                native.update(status='aligned', missing_lines=[], code='', timing_source='human_review')
                                windows[i] = reliable[i] = sorted(native['cues'].values())
                        speech = speech_windows(shot, duration, ff, job.get('speech_language'),
                                                aligned=bool(script_lines(job['clips'][i])) and (native.get('status') == 'aligned' or bool(candidates)),
                                                warnings=speech_warnings, clip=i + 1, transcript=transcripts.get(i),
                                                offset=float(current.get('start') or 0))
                        quiet = detect(ff, shot, duration)
                        protected = protected_windows(job['clips'][i], duration)
                        if storyboard81 and job.get('film_form') in ('shop', 'genre'):
                            offset = float(current.get('start') or 0)
                            for row in current['storyboard']:
                                if row['dialogue_indexes'] == []:
                                    left = max(0, row['start_seconds'] - offset)
                                    right = min(duration, row['end_seconds'] - offset)
                                    if left < right:
                                        protected.append([left, right])
                                        planned_silence.append((i, left, right))
                        if i in transcripts:
                            if file_digest(original) != native['source_sha256']:
                                raise asr_stop(STAGE, current, original, 'evidence_invalid', clip=i + 1)
                            if any(x <= a and b <= y for a, b in speech for x, y in quiet):
                                raise asr_stop(STAGE, current, original, 'dialogue_mismatch', clip=i + 1)
                            protected.extend(windows[i])
                        for a, b in pending_windows + confirmed_windows:
                            if not any(x < b and y > a for x, y in speech) or any(
                                    x <= a and b <= y for x, y in quiet):
                                raise ValueError('FILM_91_ASR_UNVERIFIED: no speech evidence in candidate interval')
                        if i in visual_windows:
                            protected.append(visual_windows[i])
                        internal_cuts[i], gap_report[i] = plan_edits(quiet, duration, speech, protected, 1.25,
                            pending=pending_windows, confirmed=confirmed_windows)
                        for interval in gap_report[i]:
                            origin = float(job['clips'][i].get('start') or 0)
                            interval.update(clip=i + 1, source_start=origin + interval['start'],
                                            source_end=origin + interval['end'])
                    except ValueError as exc:
                        if str(exc).startswith('FILM_91_ASR_UNVERIFIED:'):
                            reason = asr_reason(exc) if ': clip ' in str(exc) else 'timestamp_invalid'
                            raise asr_stop(STAGE, current, original, reason, clip=i + 1, gaps=candidates) from exc
                        diagnostic = dict(code=str(exc).split(':', 1)[0], clip=i + 1,
                                          task_no=job['clips'][i].get('task_id'))
                        if candidates:
                            diagnostic['gaps'] = candidates
                        raise Stop(str(exc), 2, diagnostics=[diagnostic],
                                   next_action='Check the original audio and run film --recheck.') from exc
                if len(human_reviews) != len(review_input):
                    raise Stop('FILM_DIALOGUE_REVIEW_MISMATCH', 2)
            elif storyboard81:
                for i, (shot, _) in enumerate(prepared):
                    quiet = low_level_intervals(ff, shot, 1.2 * 1.25)
                    internal_cuts[i], gap_report[i] = plan_quiet_edits(quiet, job['clips'][i], reliable[i], budget, 1.25)
                    budget -= sum(b-a for a, b in internal_cuts[i])
            elif revision65:
                cuts, internal_cuts, gap_report = plan_store_dialogue_edits(
                    [dur for _, dur in prepared], reliable, budget, trim_opening=story_narrative)
            else:
                cuts = plan_dialogue_cuts([dur for _, dur in prepared], reliable, budget)
        for i, (c, (shot, dur), (start, end)) in enumerate(zip(job['clips'], prepared, cuts)):
            if native_edit:
                points = windows[i]
                preceding = windows[i - 1] if i else []
                gap = original_gap = None
                if preceding and points:
                    gap = cuts[i - 1][1] - preceding[-1][1] + points[0][0] - start
                    original_gap = prepared[i - 1][1] - preceding[-1][1] + points[0][0]
                edit_report.append({'clip': i + 1, 'source': c['file'], 'source_in': c.get('start', 0) + start,
                                    'source_out': c.get('start', 0) + end, 'timeline_start': t,
                                    'speech_start': points[0][0] if points else None,
                                    'speech_end': points[-1][1] if points else None,
                                    'original_gap_seconds': original_gap, 'gap_before_seconds': gap,
                                    'status': 'checked' if reliable[i] else
                                    ('speech_alignment_uncertain' if points else 'speech_unavailable')})
                if revision65 or storyboard81:
                    edit_report[-1].update(internal_cuts=internal_cuts[i], dialogue_gaps=gap_report[i])
                if i in visual_windows:
                    edit_report[-1].update(status='protected_visual_action', action_window=visual_windows[i])
                if start or end < dur or internal_cuts[i]:
                    shot = trim_store_dialogue(ff, shot, start, end, internal_cuts[i], wk, i)
                    dur = edited_timestamp(end, start, internal_cuts[i])
            if storyboard81 and c.get('product_overlays'):
                shot = apply_product_overlays(ff, base, shot, resolve(base, c['file']), c['product_overlays'],
                                              c.get('start', 0), start, end, internal_cuts[i], i, wk, overlay_report)
            if 'cutaway' in c:
                cutaway = c['cutaway']
                if silence91:
                    cutaway = {**cutaway, 'at': edited_timestamp(cutaway['at'], start, internal_cuts[i])}
                shot = apply_cutaway(ff, fp, base, shot, dur, cutaway, i, wk)
            parts.append(shot)
            lines = c.get("subs") or (split_text(c["text"]) if c.get("text") else [])
            if not lines and quality_policy.native(job.get("quality_policy")):
                lines = [line["text"] for line in c.get("dialogue", []) if isinstance(line, dict) and isinstance(line.get("text"), str) and line["text"].strip()]
            source_captions = i in source_reports and not job.get('srt')
            if revision64:
                lines = script_lines(c)
            elif source_captions:
                lines = [line['text'] for line in c['dialogue']]
            secondary = c.get('subs2')
            if secondary is not None and (
                job.get('srt') or not isinstance(secondary, list) or len(secondary) != len(lines)
                or any(not isinstance(line, str) or not line.strip() for line in secondary)
            ):
                raise Stop('SUBTITLE_SECONDARY_COUNT_MISMATCH: subs2 must match subs', 2)
            if store_film and secondary is None and not revision64:
                lines = [fragment for line in lines for fragment in split_text(line, cjk_limit=8, protected=protected_names)]
            if revision64:
                report = native_reports[i]
                timings = sorted(report.get('cues', {}).items(), key=lambda item: item[1][0])
                for line_index, (begin, finish) in timings:
                    index = int(line_index)
                    cue = {'text': lines[index], 'start': t + max(0, edited_timestamp(begin, start, internal_cuts[i])),
                           'end': t + min(dur, edited_timestamp(finish, start, internal_cuts[i]))}
                    if cue['end'] > cue['start']:
                        if secondary is not None:
                            cue['text2'] = secondary[index]
                        cues.append(cue)
                        if source_captions:
                            source_reports[i]['lines'][index].update(film_start=cue['start'], film_end=cue['end'])
                missing = report.get('missing_lines') or (
                    list(range(1, len(lines) + 1)) if report.get('status') != 'aligned' else [])
                if missing and lines:
                    caption_alignment_pending = True
                    missing_caption_lines.append({'clip': i + 1, 'lines': missing, 'task_no': c.get('task_id'),
                                                  'reason': report.get('code') or 'FILM_CAPTION_ALIGNMENT_PENDING'})
                elif lines:
                    caption_alignment_used = True
                lines = []
            if source_captions and not store_film:
                report = source_reports[i]
                offset = report['applied_cut'][0]
                located = sorted((row for row in report['lines'] if row['status'] == 'located'),
                                 key=lambda row: row['source_start'])
                for row in located:
                    begin, finish = row['source_start'] - offset, row['source_end'] - offset
                    if 0 <= begin < finish <= dur + 0.001:
                        cue = {'text': row['text'], 'start': t + begin, 'end': t + min(dur, finish)}
                        if secondary is not None:
                            cue['text2'] = secondary[row['line'] - 1]
                        cues.append(cue)
                        row.update(film_start=cue['start'], film_end=cue['end'])
                        caption_alignment_used = True
                if len(located) != len(lines):
                    caption_alignment_pending = True
                    known = {row['line'] for row in located}
                    missing_caption_lines.append({'clip': i + 1, 'task_no': c.get('task_id'),
                                                  'lines': [line for line in range(1, len(lines) + 1) if line not in known],
                                                  'reason': report['status']})
                lines = []
            if lines and not verified_srt:
                shot_cues = None
                if native_edit or job.get('film_rules_revision') == '2.4' or job.get('align_subtitles'):
                    try:
                        from speech_review import recognize
                        if relaxed:
                            from speech_recovery import recognize
                        spoken = recognize(shot, 'small', job.get('speech_language'), ff, word_timestamps=True, vad_filter=True)[0]
                        shot_cues = align_captions(lines, spoken, t)
                        if shot_cues is None:
                            windows = recognized_caption_windows(spoken, dur)
                            if windows:
                                shot_cues = time_subs(lines, windows, t)
                                for cue, line in zip(shot_cues, lines):
                                    cue['text'] = line
                                caption_alignment_estimated = True
                        elif shot_cues is not None:
                            caption_alignment_used = True
                    except (RuntimeError, ImportError):
                        pass
                    caption_alignment_pending |= shot_cues is None
                if shot_cues is None:
                    shot_cues = time_subs(lines, speech_chunks(ff, shot, dur), t)
                if secondary is not None:
                    if len(shot_cues) != len(secondary):
                        raise Stop('SUBTITLE_SECONDARY_TIMELINE_MISMATCH', 2)
                    for cue, translation in zip(shot_cues, secondary):
                        cue['text2'] = translation
                cues.extend(shot_cues)
            if silence91 and not music_brand:
                # Concat advances by encoded duration, not the planned cut length.
                measured = probe(fp, shot)[0]
                if abs(measured - dur) > 0.3:
                    raise Stop(f'FILM_PLAYBACK_TIMELINE_MISMATCH: clip {i + 1} encoded duration drift', 2)
                dur = measured
            t += dur
            if i + 1 < len(job['clips']):
                segment_boundaries.append(t)
        card_span = None
        if job.get("end_card"):
            shot, dur = end_card(ff, job["end_card"], len(parts), wk)
            parts.append(shot)
            card_span = (t, t + dur)
            t += dur
        if job.get('short_dialogue_seconds') and not storyboard81:
            planned = job['short_dialogue_seconds']
            count = job.get('dialogue_segment_count', 1)
            explainer = job.get('film_type') == 'explainer'
            minimum = 30 if job.get('story_narrative') is True else 45
            valid = (count in (3, 4) and minimum <= planned <= 60) if explainer else (
                (count == 1 and 6 <= planned <= 15) or (count == 2 and planned == 30))
            if (type(count) is not int or len(job['clips']) != count or type(planned) is not int or not valid
                    or not (silence91 or job.get('end_card') or job.get('closing_overlay'))):
                raise Stop('FILM_DIALOGUE_SEGMENTS_INVALID', 2)
            if card_span is None and job.get('closing_overlay'):
                card_span = (max(0, t - 2.5), t)
        elif job.get('closing_overlay'):
            card_span = (max(0.1, t - 2.5), t)
        job["_total"] = t
        if job.get('srt'):
            cues=parse_srt(resolve(base,job['srt']))
            if not cues or any(not (0 <= c['start'] < c['end'] <= t + 0.05) for c in cues):
                raise Stop('INVALID_SUBTITLE_TIMELINE: cues must fit the finished video')

        if job.get('film') and job.get('font_size') == 90 and not revision64 and not store_film:
            for index, cue in enumerate(cues, 1):
                if len(re.sub(r'\s+', '', cue['text'])) > 9:
                    raise Stop(f'FILM_SUBTITLE_SPLIT_REQUIRED: cue {index} exceeds 9 characters', 2)

        print("Joining %d parts, %.1f s ..." % (len(parts), t))
        lst = os.path.join(wk, "list.txt")
        with io.open(lst, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(u"file '%s'\n" % os.path.basename(p))
        joined = os.path.join(wk, "joined.mp4")
        run_ff(ff, ["-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "joined.mp4"], "joining", cwd=wk)
        cur = joined
        if music and not music_brand:
            print("Adding music ...")
            cur = add_music(ff, cur, music, job.get("music_db", -22), t, wk)
        if storyboard81 and job.get('ambience'):
            ambience = resolve(base, job['ambience'])
            if not os.path.isfile(ambience):
                raise Stop('FILM_81_AMBIENCE_MISSING', 2)
            cur = add_music(ff, cur, ambience, -32, t, wk)
        media_speed = 1.25 if story_narrative or storyboard81 else 1.0
        source_edit_seconds = probe(fp, cur)[0] if storyboard81 else t
        if media_speed != 1.0:
            cur = render_final_playback(ff, cur, os.path.join(wk, 'final-playback.mp4'), media_speed, source_edit_seconds if storyboard81 else None)
            t /= media_speed
            job['_total'] = t
            for cue in cues:
                cue['start'] /= media_speed
                cue['end'] /= media_speed
            if card_span:
                card_span = tuple(value / media_speed for value in card_span)
            segment_boundaries = [value / media_speed for value in segment_boundaries]
            for edit in edit_report:
                edit['final_timeline_start'] = round(edit['timeline_start'] / media_speed, 3)
            if storyboard81:
                for overlay in overlay_report:
                    if overlay['status'] == 'applied':
                        boundary = segment_boundaries[overlay['clip'] - 2] if overlay['clip'] > 1 else 0
                        for edge in ('start', 'end'):
                            overlay[f'film_{edge}_seconds'] = round(boundary + overlay[f'{edge}_seconds'] / media_speed, 3)
        if music_brand:
            from music_brand import verify_track
            try:
                verify_track(ff, music, t, job.get('music_db', -6))
            except ValueError as exc:
                raise Stop(str(exc), 2) from exc
            cur = add_music(ff, cur, music, job.get('music_db', -6), t, wk)
        if silence91:
            from render.check_quality91 import detect, long_pauses
            try:
                edited_quiet = detect(ff, cur, probe(fp, cur)[0])
            except ValueError as exc:
                raise Stop(str(exc), 2) from exc
        srt = None
        words = u"".join(c["text"] for c in cues) + u"".join(job.get("end_card", {}).get("lines", [])) + (job.get("badge") or u"")
        if job.get('closing_overlay'):
            words += ' '.join(job['closing_overlay'])
        if words:
            font = pick_font(job, words)
            print("Subtitles, font %s ..." % font)
            write_ass(os.path.join(wk, "subs.ass"), job, cues, card_span, font)
            cur = burn(ff, cur, wk, font)
            if cues:
                srt = os.path.splitext(out)[0] + ".srt"
                write_srt(cues, srt)

        STAGE = "loudness"
        print("Loudness ...")
        p = subprocess.run([sys.executable, os.path.join(HERE, "loudnorm.py"), cur, out, "--ffmpeg", ff,
                            *(["--end-seconds", str(source_edit_seconds / media_speed)] if storyboard81 else [])], stdout=sys.stderr)
        if p.returncode != 0:
            raise Stop("loudnorm.py failed (see above).", 3)
        STAGE = "check"
        print("Checking ...")
        options = {'outro_start': (card_span[0] if card_span else t) if job.get('film') else None,
                   'speech_language': job.get('speech_language'), 'max_dur': 60 if storyboard81 else job.get('max_dur'),
                   'no_outro': bool(job.get('film') and not card_span),
                   'explainer_preview': bool(job.get('explainer_preview') or job.get('film_type') == 'explainer'),
                   'separate_end_card': bool(job.get('end_card'))}
        if music_brand:
            options.update(film_form='music_brand', music_sha256=job['music_license']['sha256'])
        if silence91:
            options['quality_policy_revision'] = job['quality_policy_revision']
            options['planned_silence'] = []
            for index, left, right in planned_silence:
                start, end = cuts[index]
                if max(left, start) < min(right, end):
                    base_time = segment_boundaries[index-1] if index else 0
                    options['planned_silence'].append([
                        base_time + edited_timestamp(t0, start, internal_cuts[index]) / media_speed
                        for t0 in (max(left, start), min(right, end))])
        if job.get('short_dialogue_seconds'):
            options.update(short_dialogue_seconds=job['short_dialogue_seconds'], outro_start=card_span[0] if card_span else t,
                           film_schema_version=job.get('film_schema_version'))
        if job.get('film_rules_revision') == '2.4':
            options['segment_boundaries'] = segment_boundaries
        if store_film:
            options.update(film_profile='store_v2', shop_name=job.get('shop_name',''), featured_service=job['featured_service'], quality_policy=job.get('quality_policy', {}))
            options['script_rules_revision'] = job.get('script_rules_revision')
            options['final_playback_rate'] = media_speed
            options['expected_final_seconds'] = t
        if revision64:
            options['dialogue_checked_per_clip'] = relaxed
            options['standard_production'] = standard_production
        result = {'duration_seconds': t, 'width': W, 'height': H, 'fps': FPS,
                  'subtitle_timing': ('estimated_unverified' if relaxed and caption_alignment_pending else 'review_required' if caption_alignment_pending else 'asr_estimated' if caption_alignment_estimated
                                      else 'aligned' if caption_alignment_used
                                      else 'provided' if job.get('srt') else 'estimated' if cues else 'not_applicable')}
        if silence91:
            original = sum(duration for _, duration in prepared)
            removed = sum(b - a for spans in internal_cuts for a, b in spans)
            result.update(quality_policy_revision=job['quality_policy_revision'], silence_edit={
                'original_seconds': original, 'removed_seconds': removed,
                'edited_source_seconds': original - removed,
                'actual_final_seconds': probe(fp, out)[0], 'clips': gap_report})
            if privacy91_state is not None:
                result['privacy_source_binding'] = privacy91_state
        if review93:
            result['source_review93_sha256'] = review93
        if storyboard81:
            result.update(product_overlays=overlay_report, source_storyboard_revision=job['script_rules_revision'])
        if store_film:
            result.update(duration_seconds=probe(fp, out)[0], final_playback_rate=media_speed,
                          source_edit_seconds=round(source_edit_seconds, 3))
            result['speech_pace'] = pace_report
            result['native_dialogue'] = [
                {key: report[key] for key in ('task_id', 'source_sha256', 'status', 'code', 'missing_lines', 'cause',
                                              'evidence', 'timing_source', 'transcript_sha256') if key in report}
                for report in native_reports
            ]
        if music_brand:
            result.update(film_form='music_brand', music_sha256=options['music_sha256'],
                          native_dialogue=[], speech_status='not_applicable')
        if native_edit:
            result['edit_timeline'] = edit_report
        if source_reports:
            for source_report in source_reports.values():
                source_report['subtitle_timeline'] = 'final_film'
                for row in source_report['lines']:
                    for field in ('film_start', 'film_end'):
                        if field in row:
                            row[field] = round(row[field] / media_speed, 3)
            result['source_dialogue_timing'] = list(source_reports.values())
        if story_narrative:
            first_speech = next((edit['timeline_start'] + edited_timestamp(points[0][0], cuts[i][0], internal_cuts[i])
                                 for i, (edit, points) in enumerate(zip(edit_report, windows)) if points), None)
            cadence = []
            for index, gaps in enumerate(gap_report):
                for gap in gaps:
                    cadence.append({**gap, 'segment': index + 1,
                                    'final_seconds': round(gap['remaining_seconds'] / media_speed, 3)})
            result['story_cadence'] = {'first_speech_seconds': None if first_speech is None else round(first_speech / media_speed, 3),
                                       'gaps': cadence, 'protected_action_segments': [index + 1 for index in visual_windows]}
            if story_timing is not None:
                result['story_timing'] = story_timing
        if store_film:
            result.update(script_rules_revision=job.get('script_rules_revision'), story_narrative=story_narrative,
                          toolkit_version=json.loads((Path(HERE).parent / 'manifest.json').read_text(encoding='utf-8'))['version'])
        if silence91:
            from render.check_quality91 import detect
            try:
                quiet = detect(ff, out, result['duration_seconds'])
            except ValueError as exc:
                raise Stop(str(exc), 2) from exc
            result['final_quiet_intervals'] = {'threshold_db': -35, 'minimum_seconds': 1.2,
                                               'status': 'measured', 'intervals': quiet}
            result['silence_edit']['edited_intervals'] = edited_quiet
            from render.check_quality91 import unplanned_silence
            try:
                pauses = [pause for label, spans in [('edited', edited_quiet), ('final', quiet)]
                          for pause in long_pauses(unplanned_silence(spans, options['planned_silence'], t),
                                                   segment_boundaries, label)]
            except ValueError as exc:
                raise Stop(str(exc), 2) from exc
            if pauses:
                result['silence_review'] = pauses
        elif storyboard81:
            quiet = low_level_intervals(ff, out, 1.2)
            result['final_quiet_intervals'] = {'threshold_db': -35, 'minimum_seconds': 1.2,
                'status': 'measured' if quiet is not None else 'unavailable', 'intervals': quiet}
        if missing_caption_lines:
            result.update(subtitle_timing='review_required', missing_caption_lines=missing_caption_lines)
        if review_gaps:
            result.update(dialogue_review=review_gaps[0], dialogue_reviews=review_gaps)
        if human_reviews:
            result.update(confirmed_dialogue=human_reviews[0] if len(human_reviews) == 1 else human_reviews,
                          subtitle_timing='human_reviewed')
        passed, diagnostics, sheet, report = run_delivery_check(ff, fp, out, srt, options)
        if result.get('silence_review'):
            passed = False
            if not any(d.get('code') == 'FILM_91_SILENCE_REMAINS' for d in diagnostics):
                diagnostics.append(dict(code='FILM_91_SILENCE_REMAINS', message='Silence exceeds 1.2s. See silence_review.'))
            report += '\n  [FILM_91_SILENCE_REMAINS] ' + json.dumps(result['silence_review'])
        if review_gaps:
            service = re.sub(r'\W+', '', job.get('featured_service', '')).casefold()
            for diagnostic in diagnostics:
                if diagnostic.get('code') == 'FILM_FEATURED_SERVICE_MISSING' and service:
                    diagnostic['possible_caption_gaps'] = [
                        {'clip': item['clip'], 'line': item['line']} for item in review_gaps
                        if service in re.sub(r'\W+', '', item['text']).casefold()]
        diagnostics.extend(thermal_warnings)
        diagnostics.extend(speech_warnings)
        for source_report in source_reports.values():
            if source_report.get('out_of_order'):
                diagnostics.append({'code': 'FILM_SOURCE_DIALOGUE_OUT_OF_ORDER', 'severity': 'warning',
                                    'clip': source_report['clip'], 'task_no': source_report['task_id'],
                                    'message': 'Native speech is out of script order. Picture and audio remain together.'})
        if store_film and job.get('writing_review_revision') == '96':
            seconds = result['duration_seconds']
            if seconds > 60:
                passed = False
                diagnostics.append({'code': 'FILM_DELIVERY_TOO_LONG', 'message': 'Final film exceeds 60 seconds; revise the edit.'})
                report += '\n  [FILM_DELIVERY_TOO_LONG] Final film exceeds 60 seconds.'
            elif not 38 <= seconds <= 42:
                diagnostics.append({'code': 'FILM_DURATION_TARGET', 'severity': 'warning',
                                    'message': 'Final film is outside 38–42 seconds; aim for 40 seconds.'})
        if store_film and not playback_matches_timeline(result['duration_seconds'], source_edit_seconds, media_speed):
            passed = False
            message = 'Rendered media duration does not match the edited timeline and recorded playback speed. Reassemble the original clips.'
            diagnostics.append({'code': 'FILM_PLAYBACK_TIMELINE_MISMATCH', 'message': message})
            report += '\n  [FILM_PLAYBACK_TIMELINE_MISMATCH] ' + message
        if native_issues:
            passed = False
            options['native_audio_issues'] = native_issues
            result['native_audio_issues'] = native_issues
            diagnostics.extend(native_issues)
            report += '\n' + '\n'.join(item['message'] for item in native_issues)
        if revision65:
            for index, gaps in enumerate(gap_report):
                remaining = [{**gap, 'final_seconds': round(gap['remaining_seconds'] / media_speed, 3)}
                             for gap in gaps if gap['remaining_seconds'] / media_speed > 1.5]
                if remaining:
                    diagnostics.append({'code': 'FILM_DIALOGUE_GAP_REVIEW', 'severity': 'warning', 'clip': index + 1,
                                        'task_no': job['clips'][index].get('task_id'), 'gaps': remaining,
                                        'message': f'Clip {index + 1}: review dialogue pauses longer than 1.5 seconds.'})
        if relaxed and caption_alignment_pending:
            diagnostics.append({'code': 'SPEECH_CHECK_PENDING', 'severity': 'warning',
                                'message': 'Some subtitle timings could not be verified.'})
        if caption_alignment_pending and job.get('film'):
            options['caption_alignment_pending'] = True
        if review_gaps or (caption_alignment_pending and job.get('film') and not standard_production and (revision64 or not relaxed or job.get('require_caption_alignment'))):
            passed = False
            message = 'The spoken words could not be matched to the reviewed captions; reassemble with verified timing.'
            if missing_caption_lines:
                diagnostics.extend({'code': 'FILM_CAPTION_ALIGNMENT_PENDING', 'clip': item['clip'],
                                    'task_no': item['task_no'], 'message': message} for item in missing_caption_lines)
            else:
                diagnostics.append({'code': 'FILM_CAPTION_ALIGNMENT_PENDING', 'message': message})
            report += '\n  [FILM_CAPTION_ALIGNMENT_PENDING] ' + message
            options['require_caption_alignment'] = revision64 or bool(job.get('require_caption_alignment'))
        if not passed:
            if job.get('film'):
                return save_pending(ff, out, srt, sheet, final_out, options, result, diagnostics, report)
            raise Stop('CHECK_FAILED: do not publish this file', 2)
        return deliver(out, srt, sheet, final_out, options, result, diagnostics, overwrite, report)

    finally:
        shutil.rmtree(wk, ignore_errors=True)



def cli():
    try:
        with contextlib.redirect_stdout(sys.stderr) if '--json' in sys.argv else contextlib.nullcontext():
            code = main()
        return code
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as e:
        emit({"status": "failed", "error": "LOCAL_RENDER_FAILED", "failure": type(e).__name__, "stage": STAGE, "exit_code": 3})
        return 3
    except Stop as e:
        emit({"status": "failed", "error": str(e), "stage": STAGE, "exit_code": e.code, **e.details})
        return e.code


if __name__ == "__main__":
    checkpoint = os.environ.get('THINKNOVA_RENDER_CHECKPOINT')
    if checkpoint:
        from local_state import LocalStateBusy, state_lock
        try:
            with state_lock(checkpoint, timeout=0):
                sys.exit(cli())
        except LocalStateBusy:
            print(json.dumps({'error': 'FILM_RUN_BUSY'}))
            sys.exit(2)
    sys.exit(cli())
