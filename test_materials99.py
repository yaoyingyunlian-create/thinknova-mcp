import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import film_index
import film_materials as materials


class PreviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'library'
        self.root.mkdir()
        self.source = self.root / 'original.png'
        self.source.write_bytes(b'original')
        self.primary = self.root / '.film-previews'
        self.backup = self.root / '.film-previews-fallback'
        self.real_media = materials.media
        mock = patch.object(materials, 'media', return_value=b'\xff\xd8frame\xff\xd9')
        self.media = mock.start()
        self.addCleanup(mock.stop)

    def inspect(self):
        return film_index.run(self.root, preview=True, project_key='test')['materials']

    def preview(self):
        result = self.inspect()
        self.assertEqual(result['errors'], [])
        return result['frames'][0]

    def deny(self, *paths):
        original = Path.lstat

        def denied(path):
            if path in paths:
                raise PermissionError(path)
            return original(path)
        return patch.object(Path, 'lstat', denied)

    def test_inherited_creation(self):
        modes = {}
        mkdir = Path.mkdir

        def record(path, mode=0o777, **kwargs):
            modes[path] = mode
            return mkdir(path, mode, **kwargs)

        with patch.object(Path, 'mkdir', record):
            self.preview()
        self.assertEqual(modes[self.primary], 0o777 if os.name == 'nt' else 0o700)

    def test_rebuild_preserves_card_and_read_only_verification(self):
        original = self.preview()
        primary = self.root / original['preview']
        before = primary.read_bytes()
        card = original['card']
        card.update(authorized=True, authorization_source='customer', privacy_checked=True,
                    in_use=True, facts=dict.fromkeys(materials.FIELDS['product'], 'confirmed'))
        saved = self.root.parent / 'card.json'
        saved.write_text(json.dumps(card), encoding='utf-8')
        film_index.run(self.root, project_key='test', save_card=saved)
        draft = dict(material_root=self.root.name, project_key='test', material_refs=[card])
        with self.deny(self.primary), patch.object(os, 'chmod', side_effect=AssertionError):
            check = film_index.check_job_materials(draft, saved)
            self.assertEqual(check['missing_reason'], 'preview_unreadable')
            self.assertFalse(self.backup.exists())
            from film_handoff import preflight_materials
            self.assertEqual(preflight_materials(draft, saved)['status'], 'ready')
            self.assertTrue(self.backup.exists())
            recovered = self.preview()
            dest = self.root / recovered['preview']
            self.assertEqual(dest.parent, self.backup)
            self.assertEqual(materials.digest(dest), card['preview_sha256'])
            self.assertEqual(recovered['card'], card)
            self.media.side_effect = AssertionError('unexpected regeneration')
            self.assertEqual(self.preview(), recovered)
            film_index.run(self.root, project_key='test', save_card=saved)
            self.assertEqual(film_index.check_job_materials(draft, saved)['status'], 'ready')
            dest.write_bytes(b'tampered')
            self.assertEqual(film_index.check_job_materials(draft, saved)['missing_reason'], 'evidence_invalid')
        self.assertEqual(primary.read_bytes(), before)

    def test_different_rebuild_does_not_replace_proof(self):
        original = self.preview()
        card = original['card']
        card.update(authorized=True, authorization_source='customer', privacy_checked=True,
                    in_use=True, facts=dict.fromkeys(materials.FIELDS['product'], 'confirmed'))
        saved = self.root.parent / 'card.json'
        saved.write_text(json.dumps(card), encoding='utf-8')
        film_index.run(self.root, project_key='test', save_card=saved)
        draft = dict(material_root=self.root.name, project_key='test', material_refs=[card])
        original = self.preview()
        with self.deny(self.primary):
            self.media.return_value = b'\xff\xd8different\xff\xd9'
            self.assertEqual(film_index.check_job_materials(draft, saved)['missing_reason'], 'preview_unreadable')
            self.assertFalse(self.backup.exists())
            self.assertEqual(film_index.check_job_materials(draft, saved, repair=True)['status'], 'ready')
            rebuilt = self.preview()
            self.assertEqual(rebuilt['card'], card)
            dest = self.root / rebuilt['preview']
            self.assertEqual(dest.read_bytes(), self.media.return_value)
            self.assertNotEqual(materials.digest(dest), card['preview_sha256'])
            self.assertIn(materials.digest(dest), dest.name)
            self.assertEqual(film_index.check_job_materials(draft, saved)['status'], 'ready')
            second = self.media.return_value
            self.media.return_value = b'\xff\xd8third\xff\xd9'
            self.assertEqual(film_index.check_job_materials(draft, saved)['missing_reason'], 'preview_unreadable')
            self.assertEqual(film_index.check_job_materials(draft, saved, repair=True)['status'], 'ready')
            third = self.root / self.preview()['preview']
            self.assertNotEqual(third, dest)
            self.assertEqual(third.read_bytes(), self.media.return_value)
            self.assertEqual(dest.read_bytes(), second)
            self.media.return_value = second
            self.assertEqual(film_index.check_job_materials(draft, saved)['status'], 'ready')
            dest.write_bytes(b'\xff\xd8forged\xff\xd9')
            for repair in (False, True):
                self.assertEqual(film_index.check_job_materials(draft, saved, repair=repair)['missing_reason'],
                                 'evidence_invalid')
            self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
            self.assertEqual(dest.read_bytes(), b'\xff\xd8forged\xff\xd9')
        self.assertEqual(self.preview(), original)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires FFmpeg')
    def test_real_video_rebuild(self):
        self.source.unlink()
        video = self.root / 'clip.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=c=blue:s=96x80:d=4:r=5', str(video)], check=True)
        self.media.side_effect = self.real_media
        frames = self.inspect()['frames']
        self.assertEqual([f['card']['at_ms'] for f in frames], [0, 3000])
        with self.deny(self.primary):
            recovered = self.inspect()['frames']
            self.assertEqual([f['card'] for f in recovered], [f['card'] for f in frames])
            for frame in recovered:
                path = self.root / frame['preview']
                self.assertEqual(path.parent, self.backup)
                self.assertEqual(materials.digest(path), frame['card']['preview_sha256'])
            self.media.side_effect = AssertionError('unexpected regeneration')
            self.assertEqual(self.inspect()['frames'], recovered)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires FFmpeg')
    def test_real_jpeg_encoder_variants(self):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc=s=96x80', '-frames:v', '1', str(self.source)], check=True)
        self.media.side_effect = self.real_media
        card = self.preview()['card']
        with self.deny(self.primary):
            paths = []
            for quality in ('9', '17', '9'):
                def encode(tool, *args):
                    return self.real_media(tool, *args[:-1], '-q:v', quality, args[-1])
                self.media.side_effect = encode
                result = self.preview()
                self.assertEqual(result['card'], card)
                paths.append(self.root / result['preview'])
                self.assertIn(materials.digest(paths[-1]), paths[-1].name)
            self.assertNotEqual(paths[0], paths[1])
            self.assertEqual(paths[0], paths[2])

    def test_errors_are_distinct(self):
        self.preview()
        with self.deny(self.primary, self.backup):
            self.assertEqual(self.inspect()['errors'][0]['error'], 'preview_unreadable')
        with patch.object(materials, 'digest', side_effect=PermissionError):
            self.assertEqual(self.inspect()['errors'][0]['error'], 'source_unreadable')

    def test_write_denied_and_reuse(self):
        self.primary.mkdir()
        create = tempfile.NamedTemporaryFile

        def deny_primary(**kwargs):
            if kwargs['dir'] == self.primary:
                raise PermissionError
            return create(**kwargs)

        with patch.object(tempfile, 'NamedTemporaryFile', deny_primary):
            result = self.preview()
        self.assertEqual((self.root / result['preview']).parent, self.backup)
        self.assertEqual(result, self.preview())
        self.media.assert_called_once()

    def test_reparse_points_rejected_in_both_locations(self):
        original = Path.lstat
        for target in (self.primary, self.backup):
            def reparse(path):
                if path == target:
                    return SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return original(path)
            with patch.object(Path, 'lstat', reparse):
                self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
        self.media.assert_not_called()

    def test_hard_link_cannot_supply_evidence(self):
        frame = self.preview()
        dest = self.root / frame['preview']
        other = self.root.parent / 'outside.jpg'
        os.link(dest, other)
        self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
        self.assertEqual(materials.digest(other), frame['card']['preview_sha256'])

    def test_source_changed_during_extraction(self):
        def changed(*args):
            self.source.write_bytes(b'changed')
            return b'\xff\xd8frame\xff\xd9'
        self.media.side_effect = changed
        self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
        self.assertFalse(self.primary.exists())


if __name__ == '__main__':
    unittest.main()
