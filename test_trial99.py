import os
from pathlib import Path
import unittest
from unittest.mock import patch

import film_quotes98
import test_film_materials93
import trial99
from trial_material_codes import material_code


class Trial99(unittest.TestCase):
    def test_five_segments_usage_only_in_shop(self):
        fixture = test_film_materials93.Materials93()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        card = fixture.image()
        root = fixture.local.root.parent.resolve()
        original = root / '客户授权.md'
        original.write_text('authorized',encoding='utf-8')
        for folder, data in [('今日影片_重新开稿','authorized'),('续做_20261228','supplement')]:
            (root / folder).mkdir()
            (root / folder / '客户授权.md').write_text(data,encoding='utf-8')
        fixture.local.save(dict(card,authorization_source='../客户授权.md'))
        job = fixture.job
        job['material_refs'][0]['authorization_source']='../今日影片_重新开稿/客户授权.md；续做_20261228/客户授权.md'
        job['film_run_id'] = run = 'c' * 32
        job['segments'] = []
        fields, inputs = [], {}
        for i in range(1, 6):
            frame = 'asset_demo' if i == 3 else 'asset_frame' + str(i)
            job['segments'].append(dict(first_frame_asset_id=frame, reference_asset_ids=[frame],
                                        scene_scope='offsite' if i < 3 else 'store'))
            fields.append(dict(film_run_id=run, film_segment_number=i, film_segment_count=5,
                               film_form='shop', script_rules_revision='81', quality_policy_revision='91',
                               writing_draft_sha256='b'*64, duration_seconds=15))
            inputs[str(i)] = dict(prompt='Observe the actors.', continuity_asset_id='asset_scene',
                                  reference_asset_ids=[frame])
        # Synthetic reviewed script; exercise the real material and quote request paths.
        from film_handoff import preflight_materials
        preview = next((fixture.local.root / '.film-previews').glob('*.jpg'))
        scenarios = ['cached','deleted']
        if os.environ.get('TEST_FFMPEG_ALT'):
            scenarios.append('alternate')
        for scenario in scenarios:
            if scenario != 'cached':
                preview.unlink()
            env = {'FFMPEG':os.environ['TEST_FFMPEG_ALT']} if scenario=='alternate' else {}
            with self.subTest(scenario=scenario), patch.dict(os.environ,env), patch.object(Path,'cwd',return_value=root), \
                    patch('film_writing.require_new_quote'), patch('quality91.quote_fields', return_value=fields):
                result = preflight_materials(job,fixture.local.job)
                self.assertFalse(result['blocks_quote'],result)
                if scenario=='alternate':
                    self.assertTrue(preview.exists() or list(preview.parent.glob('*.rebuilt.jpg')))
                batch = film_quotes98.batch(job, fixture.local.job, fields, inputs, {})
                self.check_quotes(batch)

    def check_quotes(self,batch):
        self.assertEqual([c.get('error') for c in batch['segments']], [None]*5)
        self.assertEqual(batch['status'], 'needs_quote')
        self.assertFalse(batch['creates_task'] or batch['reserves_credits'] or batch['allow_charge'])
        for row in batch['segments']:
            self.assertIn('get_balance', row)
            self.assertEqual(row['segment_materials']['usage_segment'], 3)

    def test_local_only(self):
        for cmd in ('update','film-direct','film-recover','film','publication-handoff','film-preflight'):
            with patch('sys.argv', ['trial99.py',cmd]), patch.object(trial99.toolkit, 'main') as call:
                with self.assertRaises(SystemExit):
                    trial99.main()
                call.assert_not_called()

    def test_safe_diagnostic(self):
        self.assertEqual(material_code('authorization_mismatch'), 'FILM_AUTHORIZATION_MISMATCH')
        self.assertEqual(material_code('private/path'), 'FILM_MATERIAL_UNVERIFIED')
