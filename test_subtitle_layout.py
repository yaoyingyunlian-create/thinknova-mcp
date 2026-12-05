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
        from PIL import Image
        phrases = ['每天现烤，七点出第一炉。', 'Baked fresh every morning.', '毎朝焼きたてです。',
                   '매일 아침 갓 구운 빵입니다.', 'Roti segar setiap pagi.', 'ขนมปังอบใหม่ทุกเช้า',
                   'Ba\u0301nh mi\u0300 mới mỗi ngày.', 'Pan recién hecho cada día.']
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            cues = [{'start':i, 'end':i+1, 'text':phrase} for i, phrase in enumerate(phrases)]
            assemble.write_ass(str(folder/'subs.ass'), {'film_profile':'store_v2','script_rules_revision':'81'},
                               cues, None, 'Microsoft YaHei')
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=black:s=1080x1920:r=1:d=8',
                            '-vf','ass=subs.ass','-frames:v','8','frame-%d.png'],cwd=folder,check=True,timeout=40)
            for i in range(1,9):
                with Image.open(folder/f'frame-{i}.png') as frame:
                    bounds = frame.convert('L').point(lambda value: 255 if value > 120 else 0).getbbox()
                    self.assertIsNotNone(bounds, phrases[i-1])
                    self.assertGreaterEqual(bounds[0], 55)
                    self.assertLessEqual(bounds[2], 1025)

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
