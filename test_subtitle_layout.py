"""Subtitle safety tests; no accounts, generation or publishing."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / 'render'))
from captions import safe_subtitle_text
import assemble
import tempfile

class SubtitleLayoutTests(unittest.TestCase):
    def test_cjk_wrap_and_long_tokens(self):
        for text in ['这是一条较长的中文字幕需要自动换行显示', 'W' * 28, '这是 English mixed 混合文本测试']:
            result = safe_subtitle_text(text, 1080, 1920, 72, 537)
            self.assertIn(r'\N', result)
            self.assertLessEqual(result.count(r'\N'), 1)
    def test_balanced_localized_lines_keep_script_graphemes(self):
        import unicodedata
        examples = ['每天现烤，七点出第一炉。', '每天現烤，七點出第一爐。', '毎日焼きたてのパンです。',
                    '오늘 아침에 구운 빵입니다.', 'Fresh bread every day.', 'Pain frais chaque jour.',
                    'Pan del di\u0301a a diario.', 'Frisches Brot am Morgen.', 'Roti segar setiap pagi.',
                    'Ba\u0301nh mi\u0300 mới mỗi ngày.', 'ขนมปังอบใหม่ทุกเช้า']
        for sentence in examples:
            def measure(line):
                return sum(0 if unicodedata.combining(c) else 2 if ord(c)>255 else 1 for c in line)
            room = measure(sentence)-3
            rendered = safe_subtitle_text(sentence, room+136, 1920, 60, 350, measure=measure)
            rows = rendered.split('}',1)[1].split(r'\N')
            self.assertEqual(len(rows), 2, sentence)
            self.assertEqual(''.join(rows).replace(' ', ''), sentence.replace(' ', ''))
            for row in rows:
                self.assertLessEqual(measure(row), room)
                self.assertGreater(sum(c.isalnum() for c in row), 1)
                self.assertFalse(unicodedata.combining(row[0]))

    @unittest.skipUnless(__import__('shutil').which('ffmpeg'), 'FFmpeg required for frame inspection')
    def test_localized_render_stays_inside_frame(self):
        import subprocess
        import re
        phrases = ['每天现烤，七点出第一炉。', 'Baked fresh every morning.', '毎朝焼きたてです。',
                   '매일 아침 갓 구운 빵입니다.', 'Roti segar setiap pagi.', 'ขนมปังอบใหม่ทุกเช้า',
                   'Ba\u0301nh mi\u0300 mới mỗi ngày.', 'Pan recién hecho cada día.']
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            cues = [{'start':i, 'end':i+1, 'text':phrase} for i, phrase in enumerate(phrases)]
            assemble.write_ass(str(folder/'subs.ass'), {'film_profile':'store_v2','script_rules_revision':'81'},
                               cues, None, 'Microsoft YaHei')
            frames = subprocess.check_output(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
                    'color=black:s=1080x1920:r=1:d=8','-vf','ass=subs.ass','-frames:v','8',
                    '-pix_fmt','gray','-f','rawvideo','-'], cwd=folder, timeout=40)
            area = 1080 * 1920
            for i, phrase in enumerate(phrases):
                xs = [p.start() % 1080 for p in re.finditer(b'[\x79-\xff]', frames[i*area:(i+1)*area])]
                self.assertTrue(xs, phrase)
                self.assertGreaterEqual(min(xs), 42)
                self.assertLess(max(xs), 1038)

    def test_store_bilingual_long_lines_preserve_actual_windows(self):
        zh = '今天刚刚出炉的面包您可以先尝一尝再决定哦'
        en = 'Fresh bread from our oven every morning.'
        cues = [dict(start=.37, end=2.61, text=zh, text2=en),
                dict(start=3.14, end=5.82, text=en, text2=zh)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'subs.ass'
            assemble.write_ass(path, {'film_profile':'store_v2'}, cues, None, 'Microsoft YaHei')
            data = path.read_text(encoding='utf-8')
            self.assertIn('Style: Sub2,Arial,37,', data)
            self.assertNotIn(r'\N', data)
            self.assertNotIn(r'\fscx', data)
            rows = [row for row in data.splitlines() if row.startswith('Dialogue:')]
            self.assertEqual(len(rows), 4)
            for i, cue in enumerate(cues):
                for row, text in zip(rows[2*i:2*i+2], (cue['text2'], cue['text'])):
                    self.assertEqual(row.split(',')[1:3], [assemble.ass_time(cue[k]) for k in ('start','end')])
                    self.assertTrue(row.endswith(text))
                    self.assertIn(r'\fs49\b1' if text == zh else r'\fnArial\fs37\b0', row)
                    self.assertIn(r'\q2', row)

    def test_store_writing_preflight_width_boundary(self):
        def measure(font, size, bold):
            self.assertEqual((font, bold), ('Arial', False) if size == 37 else ('Microsoft YaHei', True))
            return lambda text: len(text) * size
        for text, expected in [('茶', 57), ('茶'*18, 54), ('茶'*20, 49), ('W'*26, 37)]:
            layout = assemble.store_caption_layout(text, measure=measure)
            self.assertEqual(layout['size'], expected)
            self.assertEqual(layout['text'], text)
        for text in ('茶'*21, 'W'*27):
            with self.assertRaisesRegex(ValueError, 'FILM_SUBTITLE_SPLIT_REQUIRED.*精简'):
                assemble.store_caption_layout(text, measure=measure)

    def test_store_oversize_fails_without_writing_or_retiming(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'subs.ass'
            for key, text in [('text', '茶'*35), ('text2', 'W'*60)]:
                cue = {'start': .37, 'end': 2.61, 'text': '一杯茶', 'text2': 'Tea'}
                cue[key] = text
                original = cue.copy()
                with self.assertRaisesRegex(ValueError, 'FILM_SUBTITLE_SPLIT_REQUIRED.*精简'):
                    assemble.store_caption_preflight(text)
                with self.assertRaisesRegex(assemble.Stop, 'FILM_SUBTITLE_SPLIT_REQUIRED.*精简.*cue 1'):
                    assemble.write_ass(path, {'film_profile':'store_v2'}, [cue], None, 'Microsoft YaHei')
                self.assertEqual(cue, original)
                self.assertFalse(path.exists())

    def test_quiet_edits_protect_story_and_budget(self):
        clip = {'storyboard':[{'start_seconds':0,'end_seconds':15,'trim_silence':True}]}
        speech = [(0,1), (7,9)]
        cuts, report = assemble.plan_quiet_edits([(2,6)], clip, speech, .8, 1.25)
        self.assertAlmostEqual(cuts[0][1]-cuts[0][0], .8)
        for changed, words in [({'storyboard':[]},speech), (clip,[(4,5)]), (clip,[])]:
            self.assertFalse(assemble.plan_quiet_edits([(2,6)], changed, words, 2, 1.25)[0])

    def test_unrenderable_text_rejected(self):
        with self.assertRaisesRegex(ValueError, 'SUBTITLE_TOO_LONG'):
            safe_subtitle_text('字' * 1000, 1080, 1920, 72, 537)
    def test_explicit_lines_and_override_safety(self):
        result = safe_subtitle_text('{bad}第一行\n第二行', 1080, 1920, 72, 537)
        self.assertIn(r'\N', result)
        self.assertNotIn('{bad}', result)
    def test_assemble_uses_safe_layout(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'captions.ass')
            assemble.write_ass(path, {}, [{'start':0,'end':3,'text':'长字幕' * 8}], None, 'Arial')
            data = Path(path).read_text(encoding='utf-8')
            self.assertIn('WrapStyle: 0',data)
            self.assertIn(r'\N',data)

    def test_store_subtitles_override_legacy_box_for_both_languages(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'captions.ass'
            cues = [{'start': 0, 'end': 2, 'text': '一杯茶', 'text2': 'A cup of tea'}]
            for revision in (None, '64', '65'):
                job = {'film_profile': 'store_v2', 'script_rules_revision': revision, 'subtitle_style': 'box'}
                assemble.write_ass(str(path), job, cues, None, 'Microsoft YaHei')
                styles = {row.split(',')[0]: row.split(',')
                          for row in path.read_text(encoding='utf-8').splitlines() if row.startswith('Style: ')}
                self.assertEqual(styles['Style: Sub'][7], '-1')
                self.assertEqual(styles['Style: Sub2'][7], '0')
                for name in ('Sub', 'Sub2', 'Closing'):
                    with self.subTest(revision=revision, name=name):
                        style = styles[f'Style: {name}']
                        self.assertEqual(style[3], '&H00FFFFFF')
                        self.assertEqual(style[5], '&H00000000')
                        self.assertEqual(style[15], '1')

    def test_closing_overlay_has_a_box_and_rejects_unsafe_width(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'closing.ass')
            job = {'closing_overlay': ['二楼 23 号档'], '_total': 30}
            assemble.write_ass(path, job, [], (27.5, 30), 'Microsoft YaHei')
            data = Path(path).read_text(encoding='utf-8')
            self.assertIn('Style: Closing,Microsoft YaHei,80', data)
            self.assertIn('&H50141414', data)
            self.assertIn('100,100,0,0,3,16,0,8,60,60,220', data)
            job['closing_overlay'] = ['楼' * 24]
            with self.assertRaisesRegex(assemble.Stop, 'FILM_CLOSING_OVERLAY_INVALID'):
                assemble.write_ass(path, job, [], (27.5, 30), 'Microsoft YaHei')
