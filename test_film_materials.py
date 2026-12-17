import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import film_index
from film_materials import FIELDS, MaterialError, positions


class MaterialTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = Path(temp.name) / 'job.json'
        self.root = self.job.parent / '机器人'
        self.root.mkdir()
        self.draft = dict(project_key='test', material_root=self.root.name, material_refs=[])

    def make(self, name, color='red'):
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('requires local FFmpeg')
        path = self.root / name
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        f'color=c={color}:s=96x80:d=7:r=5', *(
                            ['-frames:v', '1'] if name.endswith('.png') else []), str(path)], check=True)
        return path

    def preview(self, **kwargs):
        result = film_index.run(self.root, preview=True, project_key='test', **kwargs)['materials']
        self.assertFalse(result['errors'], result)
        return result['frames']

    def save(self, card):
        file = self.job.parent / 'card.json'
        file.write_text(json.dumps(card), encoding='utf-8')
        film_index.run(self.root, project_key='test', save_card=file)

    def select(self, card):
        self.draft['material_refs'].append({key: card[key] for key in ('source','sha256','at_ms')})

    def check(self, reason=None, blocked=False, inputs=None):
        result = film_index.check_job_materials(self.draft, self.job, inputs)
        self.assertEqual(result['missing_reason'], reason, result)
        self.assertEqual(result['blocks_quote'], blocked)
        return result

    def test_real_media_and_cache(self):
        self.make('产品.mp4')
        self.make('服务.png')
        refs = self.preview()
        self.assertEqual(sorted(r['card']['at_ms'] for r in refs), [0,0,3000,6000])
        self.assertTrue(all((self.root / r['preview']).is_file() for r in refs))
        for row in refs:
            card = row['card']
            if card['at_ms'] == 0:
                card.update(in_use=True, authorized=True, authorization_source='test', privacy_checked=True,
                            facts=dict.fromkeys(FIELDS['product'], 'observed'))
                self.select(card)
                self.save(card)
        with patch('film_materials.media', side_effect=AssertionError('reprocessed')):
            self.assertEqual(len(self.preview()), 4)
            result = self.check()
        self.assertEqual(result['material_types'], ['image','video'])
        self.assertTrue(result['in_use_image'])
        self.assertNotIn('产品', str(result))
        self.assertEqual(self.preview(source='产品.mp4', at=[1.75])[0]['card']['at_ms'], 1750)
        self.make('服务.png', 'blue')
        self.check('evidence_invalid', True)
        self.assertTrue(self.preview(source='服务.png')[0]['needs_review'])

    def test_policy(self):
        self.check('no_materials')
        self.make('图.png')
        frame = self.preview()[0]
        card = frame['card']
        self.select(card)
        self.check('authorization_missing', True)
        card.update(authorized=True, authorization_source='permission')
        self.save(card)
        self.check('privacy_unverified', True)
        card.update(privacy_checked=True)
        self.save(card)
        self.check('no_in_use_image')
        card.update(kind='service', facts={}, in_use=True)
        self.save(card)
        self.check('incomplete_facts')
        card.update(facts=dict.fromkeys(FIELDS['service'], 'verified'))
        self.save(card)
        self.check()
        self.draft['project_key'] = 'other'
        self.check('project_mismatch', True)
        self.draft['project_key'] = 'test'
        card.update(authorized=False)
        self.save(card)
        self.check('authorization_missing', True)
        (self.root / frame['preview']).write_bytes(b'changed')
        self.check('evidence_invalid', True)
        with self.assertRaises(MaterialError):
            self.save(card)

    def test_asset_binding(self):
        self.make('robot.png')
        card = self.preview()[0]['card']
        card.update(asset_id='asset_robot', authorized=True, authorization_source='customer',
                    privacy_checked=True, in_use=True, facts=dict.fromkeys(FIELDS['product'], 'ok'))
        self.save(card)
        self.select(card)
        self.check(inputs={'reference_asset_ids': ['asset_robot']})
        self.check('no_materials', inputs={'reference_asset_ids': ['asset_other']})
        self.draft['material_refs'][0]['asset_id'] = 'asset_other'
        self.check('evidence_invalid', True, inputs={'reference_asset_ids': ['asset_other']})

    def test_limits(self):
        with patch('film_materials.media', return_value=b'{"streams":[{"duration":"120"}]}'):
            self.assertEqual(positions(Path('a.mp4'), None), list(range(0,120000,10000)))
            with self.assertRaises(MaterialError):
                positions(Path('a.mp4'), [120])
        (self.root / 'bad.mp4').write_bytes(b'broken')
        data = film_index.run(self.root, preview=True, project_key='test')['materials']
        self.assertTrue(data['errors'])
        self.assertEqual(data['frames'], [])
        self.draft['material_refs'] = [None]
        self.check('evidence_invalid', True)


if __name__ == '__main__':
    unittest.main()
