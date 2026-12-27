# -*- coding: utf-8 -*-
"""Pre-publish check for a finished video. Exit code 0 = no FAIL, 2 = at least one FAIL.

    python check.py final.mp4
    python check.py final.mp4 --srt final.srt               # also check subtitle lines
    python check.py final.mp4 --sheet out_dir                # also write a 1-frame-per-second contact sheet
    python check.py final.mp4 --speech --lang en             # also transcribe and find long gaps without speech
    python check.py final.mp4 --film --outro-start 29 --lang zh

Options (defaults suit vertical short video):
    --width 1080 --height 1920   expected resolution (other vertical sizes = WARN, landscape = FAIL)
    --max-dur SEC                FAIL if longer (default: no limit; e.g. 60 / 180 for your platform)
    --store-film                 check store film speech pace, sentence pauses and required terms
    --shop-name NAME             required shop name for --store-film
    --featured-service NAME      required featured service for --store-film
    --min-fps 24
    --lufs -14 --lufs-tol 2      target integrated loudness (WARN outside the tolerance)
    --max-tp -1                  max true peak in dBTP (WARN above)
    --max-silence-pct 10         WARN if silent parts (< -40 dB for >= 0.6 s) exceed this share
    --min-cuts 3                 WARN if fewer scene changes are detected (0 disables)
    --max-chars N                subtitle: max characters per line (WARN above);
                                 default 16 for lines with CJK characters, 32 otherwise
    --max-lines 1                subtitle: max lines per cue (WARN above)
    --max-gap 3                  with --speech: WARN above this many seconds without speech
    --max-tail 4.5               with --speech: WARN above this many seconds after the last word
    --ffmpeg PATH                ffmpeg executable (default: "ffmpeg" on PATH or $FFMPEG)

What is checked:
  S1 spec        resolution, duration, frame rate, audio track present
  S2 opening     first 1.5 s is not a flat colour / near-black title card
  S3 audio       mean volume, share of silence, integrated loudness, true peak
  S4 cuts        number of scene changes (a single static shot is usually a weak short)
  S5 subtitles   (with --srt) characters per line, lines per cue
  S6 speech      (with --speech, needs faster-whisper) longest gap without speech, tail gap
  sheet          (with --sheet) contact sheet JPG for a quick visual review

FAIL (exit code 2) is reserved for technical problems: no video/audio stream, wrong
orientation, too long for --max-dur, frame rate too low, practically silent audio.
Everything about style (opening, cuts, silence share, subtitles, speech gaps) is only a WARN.
All thresholds are starting points. Tune them for your own platform and style.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

FAILS, WARNS, INFO = [], [], []
RELAXED = False
NATIVE = False
STANDARD_PRODUCTION = False
STANDARD_ADVISORIES = {'FILM_CAPTIONS_REQUIRED', 'FILM_DIALOGUE_CHECK_PENDING', 'FILM_SHOP_NAME_MISSING',
                       'FILM_FEATURED_SERVICE_MISSING', 'FILM_MOTION_CHECK_PENDING', 'FILM_STATIC_SCENE'}
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quality_policy import HARD_CODES, NATIVE_WARNINGS


def fail(code, msg):
    (WARNS if (STANDARD_PRODUCTION and code in STANDARD_ADVISORIES) or (NATIVE and code in NATIVE_WARNINGS) or (RELAXED and not NATIVE and code not in HARD_CODES) else FAILS).append((code, msg))


def warn(code, msg):
    WARNS.append((code, msg))


def run(cmd):
    p = subprocess.run(cmd, capture_output=True)
    return (p.stdout or b"").decode("utf-8", "replace"), (p.stderr or b"").decode("utf-8", "replace")


def find_tool(name, given):
    if given:
        return given
    env = os.environ.get(name.upper())
    if env:
        return env
    return shutil.which(name) or name


def get_opts(argv):
    o = {"--width": "1080", "--height": "1920", "--max-dur": None, "--min-fps": "24",
         "--lufs": "-14", "--lufs-tol": "2", "--max-tp": "-1", "--max-silence-pct": "10",
         "--min-cuts": "3", "--max-chars": None, "--max-lines": "1", "--max-gap": "3",
         "--max-tail": "4.5", "--ffmpeg": None, "--ffprobe": None, "--srt": None,
         "--sheet": None, "--lang": None, "--model": "small", "--outro-start": None, "--planned-film-seconds": None, "--expected-final-seconds": None, "--store-boundaries": None, "--shop-name": None, "--featured-service": None}
    flags = {"--speech", "--allow-silent", "--film", "--store-film", "--v3-dialogue", "--no-outro", "--explainer-preview", "--separate-end-card", "--quality-58", "--native-dialogue", "--dialogue-checked-per-clip", "--store-final-playback", "--standard-production", "--quality-91", "--music-brand"}
    o['--planned-silence'] = '[]'
    pos, on, i = [], set(), 0
    while i < len(argv):
        a = argv[i]
        if a in o and i + 1 < len(argv):
            o[a] = argv[i + 1]
            i += 2
            continue
        if a in flags:
            on.add(a)
        elif a.startswith("--"):
            raise SystemExit("Unknown option: %s" % a)
        else:
            pos.append(a)
        i += 1
    return pos, on, o


# S1 ---------------------------------------------------------------------------
def s1_spec(meta, o):
    v = [s for s in meta.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in meta.get("streams", []) if s.get("codec_type") == "audio"]
    if not v:
        fail("S1", "no video stream")
        return 0.0
    v = v[0]
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    dur = float(meta.get("format", {}).get("duration") or 0)
    try:
        num, den = v.get("r_frame_rate", "0/1").split("/")
        fps = float(num) / float(den or 1)
    except Exception:
        fps = 0.0
    INFO.append("resolution %dx%d | duration %.1fs | %.0f fps | audio %s" % (w, h, dur, fps, "yes" if a else "no"))
    ew, eh = int(o["--width"]), int(o["--height"])
    if o.get('--store-boundaries') is not None:
        ew, eh = 1080, 1920
    if (w, h) != (ew, eh):
        if o.get('--store-boundaries') is not None:
            fail('FILM_STORE_RESOLUTION', f'expected {ew}x{eh}; got {w}x{h}')
        elif (h > w) == (eh > ew):
            warn("S1a", "resolution %dx%d is not the expected %dx%d" % (w, h, ew, eh))
        else:
            fail("S1a", "orientation is wrong (%dx%d, expected %dx%d)" % (w, h, ew, eh))
    if o["--max-dur"] and dur > float(o["--max-dur"]):
        fail("S1b", "duration %.1fs exceeds the limit %ss" % (dur, o["--max-dur"]))
    if dur <= 0:
        fail("S1b", "duration could not be read")
    if fps < float(o["--min-fps"]):
        fail("S1c", "frame rate %.1f < %s fps" % (fps, o["--min-fps"]))
    if not a:
        fail("S1d", "no audio track")
    return dur


# S2 ---------------------------------------------------------------------------
def s2_opening(ff, path):
    """Pixel std-dev of 3 frames in the first 1.5 s. Flat colour -> low std-dev;
    a dark title card -> low brightness although white text raises the std-dev."""
    stats = []
    for t in (0.2, 0.7, 1.2):
        p = subprocess.run([ff, "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1",
                            "-vf", "scale=160:-1,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        raw = p.stdout or b""
        if not raw:
            continue
        vals = list(raw)
        mean = sum(vals) / float(len(vals))
        std = (sum((x - mean) ** 2 for x in vals) / float(len(vals))) ** 0.5
        stats.append((t, mean, std))
    if not stats:
        warn("S2", "could not read the opening frames")
        return
    INFO.append("opening frames brightness/std-dev: " +
                " ".join("%.1fs(%.0f/%.0f)" % s for s in stats))
    flat = [s for s in stats if s[2] < 18]
    dark = [s for s in stats if s[1] < 25 and s not in flat]
    if flat:
        warn("S2a", "flat colour screen in the first 1.5 s at %s - viewers decide in the first second"
             % ", ".join("%.1fs" % s[0] for s in flat))
    if dark:
        warn("S2b", "near-black frame with only text at %s (dark title card opening)"
             % ", ".join("%.1fs" % s[0] for s in dark))


def check_dialogue_motion(ff, path, opening_seconds):
    try:
        sampled = subprocess.run([ff, '-nostdin', '-v', 'error', '-i', path, '-t', str(opening_seconds),
                                  '-an', '-vf', 'fps=2,scale=64:64,format=gray', '-f', 'rawvideo', '-'],
                                 capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        fail('FILM_MOTION_CHECK_PENDING', 'visual sampling timed out')
        return
    frame_size = 64 * 64
    data = sampled.stdout
    if sampled.returncode or len(data) < frame_size * 2 or len(data) % frame_size:
        fail('FILM_MOTION_CHECK_PENDING', 'visual samples unavailable')
        return
    frames = [data[i:i + frame_size] for i in range(0, len(data), frame_size)]
    # Subtitles are rendered in the lower third; use the upper part to avoid counting them as scene motion.
    visible = 64 * 36
    if all(sum(abs(a - b) for a, b in zip(left[:visible], right[:visible])) < visible
           for left, right in zip(frames, frames[1:])):
        fail('FILM_STATIC_SCENE', 'no meaningful visual motion before the closing overlay')


# S3 ---------------------------------------------------------------------------
def s3_audio(ff, path, dur, o):
    _, err = run([ff, "-v", "info", "-i", path, "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", err)
    if m:
        mean = float(m.group(1))
        INFO.append("mean volume %.1f dB" % mean)
        if mean < -30:
            (warn if o.get("allow_silent") else fail)("S3a", "mean volume %.1f dB is below -30 dB (practically silent)" % mean)
    else:
        warn("S3a", "could not read the volume")

    _, err = run([ff, "-v", "info", "-i", path, "-af", "silencedetect=n=-40dB:d=0.6", "-f", "null", "-"])
    total = sum(float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", err))
    if dur > 0:
        pct = total / dur * 100.0
        INFO.append("silence %.1fs = %.1f%%" % (total, pct))
        if RELAXED and pct >= 95:
            fail("S3_NEAR_SILENT", "at least 95% of the film is silent below -40 dB")
        if pct >= float(o["--max-silence-pct"]):
            warn("S3b", "silence is %.1f%% of the video (limit %s%%)" % (pct, o["--max-silence-pct"]))

    _, err = run([ff, "-v", "info", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"])
    lu = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    if lu:
        i_lufs = float(lu[-1])
        INFO.append("integrated loudness %.1f LUFS%s" % (i_lufs, (" | true peak %s dBTP" % tp[-1]) if tp else ""))
        target, tol = float(o["--lufs"]), float(o["--lufs-tol"])
        if abs(i_lufs - target) > tol:
            warn("S3c", "loudness %.1f LUFS is outside %.0f +/- %.0f; run render/loudnorm.py" % (i_lufs, target, tol))
    if tp and float(tp[-1]) > float(o["--max-tp"]):
        warn("S3d", "true peak %s dBTP is above %s dBTP (risk of clipping after platform re-encode)"
             % (tp[-1], o["--max-tp"]))


# S4 ---------------------------------------------------------------------------
def s4_cuts(ff, path, dur, o):
    need = 0 if o.get("store_film") or o.get("explainer_preview") else 6 if o.get("film") else int(o["--min-cuts"])
    if need <= 0:
        return
    result = subprocess.run([ff, "-v", "info", "-i", path, "-vf", "select='gt(scene,0.3)',showinfo",
                             "-f", "null", "-"], capture_output=True)
    if result.returncode and o.get("film"):
        fail("FILM_CUT_CHECK_FAILED", "could not detect cuts")
        return
    err = result.stderr.decode("utf-8", "replace")
    cuts = err.count("pts_time:")
    INFO.append("scene changes detected: %d (threshold scene>0.3)" % cuts)
    if cuts < need:
        (fail if o.get("film") else warn)("S4", "only %d scene change(s); a single static shot rarely holds attention (min %d)" % (cuts, need))
    elif dur and cuts / dur < 0.12:
        warn("S4b", "low cut density %.2f per second" % (cuts / dur))


# S5 ---------------------------------------------------------------------------
def s5_subs(srt, o):
    try:
        txt = open(srt, "rb").read().decode("utf-8-sig", "replace")
    except Exception as e:
        warn("S5", "subtitle file unreadable: %s" % str(e)[:80])
        return
    max_lines = int(o["--max-lines"])
    cjk = re.compile(u"[぀-ヿ㐀-鿿가-힯]")

    def limit(line):
        if o["--max-chars"]:
            return int(o["--max-chars"])
        return 16 if cjk.search(line) else 32
    long_lines, multi = [], []
    for block in txt.replace("\r", "").split("\n\n"):
        lines = [x for x in block.split("\n") if x.strip()]
        body = [x.strip() for x in lines if "-->" not in x and not x.strip().isdigit()]
        if not body:
            continue
        if len(body) > max_lines:
            multi.append(" / ".join(body)[:40])
        for b in body:
            if len(b) > limit(b):
                long_lines.append("%d chars (limit %d): %s" % (len(b), limit(b), b[:30]))
    if multi:
        warn("S5a", "%d cue(s) have more than %d line(s), e.g. %s" % (len(multi), max_lines, multi[0]))
    if long_lines:
        warn("S5b", "%d subtitle line(s) too long (split the cue instead of wrapping), e.g. %s"
             % (len(long_lines), long_lines[0]))


# S6 ---------------------------------------------------------------------------
def speech_gaps(words, end):
    cursor = 0.0
    gaps = []
    for word in sorted(words, key=lambda word: word.start):
        if word.start >= end:
            break
        if word.end <= 0:
            continue
        if word.start > cursor:
            gaps.append((cursor, word.start))
        cursor = max(cursor, min(end, word.end))
    if end > cursor:
        gaps.append((cursor, end))
    return gaps


def s6_speech(ff, path, dur, o):
    from speech_review import recognize, speech_pace
    if RELAXED:
        from speech_recovery import recognize
    film = o.get("film")
    try:
        segments, info = recognize(path, o["--model"], o["--lang"], ff,
                                word_timestamps=True, vad_filter=True)
    except (RuntimeError, ImportError) as exc:
        (fail if film else warn)("SPEECH_CHECK_PENDING", str(exc))
        return
    words = [word for segment in segments for word in (segment.words or []) if word.word.strip()]
    INFO.append("speech: %d words transcribed" % len(words))
    if RELAXED and o.get('store_film') and not words:
        warn('SPEECH_CHECK_PENDING', 'recognition returned no dialogue timestamps; speech gaps and agreement could not be measured')
        return
    if o.get('store_film'):
        dialogue_film = o.get('--planned-film-seconds') is not None
        language = (o["--lang"] or info.language).split('-')[0]
        try:
            rate = speech_pace(segments, language, dur if dialogue_film else o["outro_start"])
            low, high = (4.0, 5.2) if language == 'zh' else (2.6, 3.0)
            INFO.append(f"speech pace: {rate:.2f} {'chars/s' if language == 'zh' else 'words/s'}")
            if not low <= rate <= high:
                fail('FILM_PACE_OUTSIDE_LIMIT', f'{rate:.2f} outside {low:.1f}–{high:.1f}')
        except RuntimeError as exc:
            fail('FILM_PACE_UNAVAILABLE', str(exc))
        if not words:
            fail('FILM_SPEECH_GAP', 'no recognized dialogue')
        for previous, following in zip(segments, segments[1:]):
            if not dialogue_film and following.start < o["outro_start"] and following.start - previous.end > 0.5:
                fail('FILM_SENTENCE_PAUSE', f'{previous.end:.2f}–{following.start:.2f}s exceeds 0.5s')
        boundaries = o.get('segment_boundaries', [])
        for start, end in speech_gaps(words, o["outro_start"]):
            if end - start > 1 and any(start <= cut <= end for cut in boundaries):
                fail('FILM_SEGMENT_SPEECH_GAP', f'{end - start:.2f}s silence across a segment boundary ({start:.2f}–{end:.2f}s)')
            elif end - start > (2 if dialogue_film else 1):
                fail('FILM_SPEECH_GAP', f'no recognized speech for {end - start:.2f}s ({start:.2f}–{end:.2f}s)')
        if o.get('v3_dialogue'):
            from captions import parse_srt
            from speech_review import caption_agreement, normalize
            captions = parse_srt(o['--srt']) if o['--srt'] else []
            expected = normalize(''.join(cue['text'] for cue in captions))
            transcript = normalize(''.join(word.word for word in words))
            if not expected:
                fail('FILM_DIALOGUE_CHECK_PENDING', 'expected dialogue subtitles are missing')
            elif RELAXED and not transcript:
                warn('SPEECH_CHECK_PENDING', 'recognition returned no dialogue; agreement could not be measured')
            else:
                coverage = caption_agreement(expected, transcript)
                INFO.append(f'dialogue ASR agreement: {coverage:.0%}')
                if RELAXED and coverage < 0.3:
                    fail("FILM_DIALOGUE_MISMATCH", "dialogue agreement is below 30%; wrong speech must be repaired")
                elif coverage < 0.8:
                    fail('FILM_DIALOGUE_REVIEW_REQUIRED', 'recognized speech differs from the script; review the local preview')
        return
    if film:
        worst = max(speech_gaps(words, o["outro_start"]), key=lambda gap: gap[1] - gap[0], default=(0, 0))
        if not words or worst[1] - worst[0] > 2:
            fail("FILM_SPEECH_GAP", "no recognized speech for %.2fs before outro (%.2f–%.2fs)" %
                 (worst[1] - worst[0], *worst))
        return
    if not words:
        warn("S6", "no speech detected")
        return
    spoken_end = max(word.end for word in words)
    worst = max(speech_gaps(words, spoken_end), key=lambda gap: gap[1] - gap[0], default=(0, 0))
    if worst[1] - worst[0] > float(o["--max-gap"]):
        warn("S6a", "%.2fs without speech at %.1f-%.1fs (limit %ss)" %
             (worst[1] - worst[0], *worst, o["--max-gap"]))
    if dur - spoken_end > float(o["--max-tail"]):
        warn("S6b", "%.2fs after the last spoken word (limit %ss)" % (dur - spoken_end, o["--max-tail"]))


def contact_sheet(ff, path, dur, out_dir):
    sheet = os.path.join(out_dir, os.path.splitext(os.path.basename(path))[0] + "_sheet.jpg")
    with tempfile.TemporaryDirectory(prefix='thinknova_frames_', dir=out_dir) as fr:
        n = max(1, int(dur))
        for i in range(n):
            position = min(i + 0.5, max(0, dur / 2 if dur < 1 else dur - 0.05))
            frame = os.path.join(fr, "%03d.jpg" % i)
            result = subprocess.run([ff, '-v', 'error', '-y', '-ss', str(position), '-i', path,
                                     '-frames:v', '1', '-vf', 'scale=216:-2', frame], capture_output=True)
            if result.returncode or not os.path.isfile(frame) or os.path.getsize(frame) == 0:
                fail('CONTACT_SHEET_FAILED', 'Could not extract review frame'); return
        result = subprocess.run([ff, '-v', 'error', '-y', '-i', os.path.join(fr, '%03d.jpg'),
                                 '-vf', 'tile=9x%d' % ((n + 8) // 9), '-frames:v', '1', sheet], capture_output=True)
        if result.returncode or not os.path.isfile(sheet) or not os.path.getsize(sheet):
            fail('CONTACT_SHEET_FAILED', 'Could not generate contact sheet'); return
    INFO.append('contact sheet: %s' % sheet)


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    global RELAXED, NATIVE
    FAILS.clear(); WARNS.clear(); INFO.clear()
    pos, on, o = get_opts(sys.argv[1:])
    NATIVE = "--native-dialogue" in on
    RELAXED = "--quality-58" in on or NATIVE
    if not pos:
        print(__doc__)
        return 1
    if o.get('--store-boundaries') is not None:
        try:
            boundaries = json.loads(o['--store-boundaries'])
            if not isinstance(boundaries, list) or any(
                type(cut) not in (int, float) or not 0 < cut < float('inf') for cut in boundaries
            ):
                raise ValueError
        except ValueError:
            print('FILM_SEGMENT_BOUNDARIES_INVALID: expected a JSON array of positive cut times')
            return 1
        o['segment_boundaries'] = boundaries
    path = pos[0]
    if not os.path.isfile(path):
        print("File not found: %s" % path)
        return 1
    ff = find_tool("ffmpeg", o["--ffmpeg"])
    fp = find_tool("ffprobe", o["--ffprobe"] or (os.path.join(os.path.dirname(ff), "ffprobe") if o["--ffmpeg"] else None))
    if not shutil.which(ff) and not os.path.isfile(ff):
        print("ffmpeg not found. Install it or pass --ffmpeg PATH.")
        return 1

    print("=" * 60)
    print("Pre-publish check: %s" % os.path.basename(path))
    print("=" * 60)
    out, _ = run([fp, "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    try:
        meta = json.loads(out)
    except Exception:
        print("ffprobe could not read the file.")
        return 1
    dur = s1_spec(meta, o)
    if '--quality-91' in on:
        from render.check_quality91 import final_check
        try:
            intervals = final_check(ff, path, dur, json.loads(o['--planned-silence']))
            INFO.append('revision 91: final -35dB silence checked, including head, tail and joins')
        except ValueError as exc:
            # Never downgrade revision 91 delivery guards under native/58 policy.
            code, _, message = str(exc).partition(':')
            FAILS.append((code, message.strip()))
    o["film"] = "--film" in on
    o["store_film"] = "--store-film" in on
    o["explainer_preview"] = "--explainer-preview" in on
    o["v3_dialogue"] = "--v3-dialogue" in on
    global STANDARD_PRODUCTION
    STANDARD_PRODUCTION = o["store_film"] and "--standard-production" in on
    if o["film"]:
        planned = o.get('--planned-film-seconds')
        if '--store-final-playback' in on and o['store_film']:
            if dur > 60:
                fail('FILM_DURATION', 'store film exceeds 60 seconds after final playback speed')
            elif '--quality-91' not in on and not 30 <= dur <= 40:
                warn('FILM_DURATION_TARGET', 'target 30–40 seconds after final playback speed')
            edited = o.get('--expected-final-seconds')
            if edited is not None:
                try:
                    expected = float(edited)
                except (TypeError, ValueError):
                    expected = 0
                if not 0 < expected < float('inf') or abs(dur - expected) > max(0.35, expected * 0.01):
                    fail('FILM_PLAYBACK_TIMELINE_MISMATCH', 'final duration differs from the edited timeline at 1.25x')
            elif planned is not None:
                try:
                    measured = float(o['--outro-start']) if '--separate-end-card' in on else dur
                    expected = int(planned) / 1.25
                except (TypeError, ValueError):
                    measured, expected = 0, 0
                if expected <= 0 or abs(measured - expected) > max(2, expected * 0.1):
                    fail('FILM_DURATION', 'final duration differs from the authorized clip length at 1.25x')
        elif planned is not None:
            allowed = range(45, 61) if o['explainer_preview'] else (*range(6, 16), 30)
            try:
                measured = float(o['--outro-start']) if '--separate-end-card' in on else dur
            except (TypeError, ValueError):
                measured = 0
            if not planned.isdecimal() or int(planned) not in allowed or abs(measured - int(planned)) > (max(2, int(planned) * 0.1) if RELAXED else 1):
                fail('FILM_DURATION', 'duration differs from the authorized short-film specification')
        elif o['explainer_preview']:
            if not 45 <= dur <= 60:
                fail('FILM_DURATION', 'explainer preview requires 45–60 seconds')
        elif '--quality-91' in on:
            if not 0 < dur <= 60:
                FAILS.append(('FILM_DURATION', 'revision 91 requires a positive film at most 60 seconds'))
        elif not 30 <= dur <= 40:
            fail("FILM_DURATION", "duration %.2fs is outside 30–40s" % dur)
        try:
            o["outro_start"] = float(o["--outro-start"])
        except (TypeError, ValueError):
            o["outro_start"] = 0
        if not 0 < o["outro_start"] < dur and not ((o["store_film"] or '--no-outro' in on) and abs(o["outro_start"] - dur) <= 0.15):
            fail("FILM_OUTRO_REQUIRED", "pass the actual outro start in seconds")
            o["outro_start"] = dur
    if RELAXED and dur > 0:
        try:
            decoded = subprocess.run([ff, '-nostdin', '-v', 'error', '-xerror', '-i', path,
                                      '-map', '0:v:0', '-map', '0:a:0?', '-f', 'null', '-'],
                                     capture_output=True, timeout=180)
            if decoded.returncode:
                fail('MEDIA_DECODE_FAILED', 'the film is not completely decodable')
            _, black = run([ff, '-nostdin', '-v', 'info', '-i', path,
                            '-vf', 'blackdetect=d=0.5:pix_th=0.1', '-an', '-f', 'null', '-'])
            black_seconds = sum(float(x) for x in re.findall(r'black_duration:([0-9.]+)', black))
            if black_seconds >= dur * 0.95:
                fail('MEDIA_BLACK', 'at least 95% of the film is black')
        except (OSError, subprocess.SubprocessError):
            fail('MEDIA_DECODE_FAILED', 'full media decoding did not complete')
    if NATIVE and not o['--srt']:
        candidate = os.path.splitext(path)[0] + '.srt'
        if os.path.isfile(candidate): o['--srt'] = candidate
        else: fail('FILM_CAPTIONS_REQUIRED', 'Add subtitles from the existing approved dialogue; no new generation is needed.')
    s2_opening(ff, path)
    if o.get('--planned-film-seconds') is not None and o['store_film']:
        check_dialogue_motion(ff, path, o["outro_start"])
    o["allow_silent"] = "--allow-silent" in on
    s3_audio(ff, path, dur, o)
    s4_cuts(ff, path, dur, o)
    if o["--srt"]:
        s5_subs(o["--srt"], o)
    if o["store_film"] and "--music-brand" not in on:
        from captions import parse_srt
        from speech_review import normalize
        captions = parse_srt(o["--srt"]) if o["--srt"] else []
        text = normalize(''.join(cue['text'] for cue in captions))
        for flag, code in (('--shop-name', 'FILM_SHOP_NAME_MISSING'),
                           ('--featured-service', 'FILM_FEATURED_SERVICE_MISSING')):
            if o.get('--planned-film-seconds') is not None:
                continue
            term = normalize(o[flag] or '')
            if not term or term not in text:
                fail(code, 'required confirmed term missing from subtitles')
    if "--music-brand" not in on and "--dialogue-checked-per-clip" not in on and ("--speech" in on or o["film"]):
        s6_speech(ff, path, dur, o)
    if o["--sheet"]:
        os.makedirs(o["--sheet"], exist_ok=True)
        contact_sheet(ff, path, dur, o["--sheet"])

    print("\n-- measured --")
    for i in INFO:
        print("  %s" % i)
    if WARNS:
        print("\n-- WARN (shown, does not block) --")
        for c, m in WARNS:
            print("  [%s] %s" % (c, m))
    print("\n-- also look with your own eyes --")
    print("  [ ] the first second shows something happening (not a still or a plain title card)")
    print("  [ ] key text is not hidden under the platform's buttons / caption area (bottom ~25%, right edge)")
    print("  [ ] subtitles match the voice and are readable on a phone")
    if FAILS:
        print("\n-- FAIL --")
        for c, m in FAILS:
            print("  [%s] %s" % (c, m))
        print("\nResult: %d FAIL(s). Fix before publishing." % len(FAILS))
        return 2
    print("\nResult: no FAIL.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
