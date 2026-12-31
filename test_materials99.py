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
            self.assertTrue(dest.name.endswith('.' + materials.digest(dest)[:16] + '.rebuilt.jpg'))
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
                self.assertTrue(paths[-1].name.endswith('.' + materials.digest(paths[-1])[:16] + '.rebuilt.jpg'))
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

    def test_long_windows_rebuild_and_full_digest(self):
        base = self.root.parent
        for length in (104, 133, 150, 200):
            with self.subTest(length=length):
                self.root = base / ('x' * (length - len(str(base)) - 1))
                self.root.mkdir()
                (self.root / 'x.png').write_bytes(b'original')
                self.media.return_value = b'\xff\xd8first\xff\xd9'
                frame = self.preview()
                dest = self.root / frame['preview']
                dest.unlink()
                self.media.return_value = b'\xff\xd8second\xff\xd9'
                rebuilt = self.preview()
                self.assertEqual(frame['card'], rebuilt['card'])
                path = self.root / rebuilt['preview']
                self.assertLess(len(str(path)), 260)
                self.assertTrue(path.resolve().is_relative_to(self.root))
                self.assertEqual(path.parent.name == '.fp', length >= 150)
                self.assertEqual(self.preview(), rebuilt)
                actual = materials.digest(path)
                real = materials.digest
                with patch.object(materials, 'digest', side_effect=lambda p:
                                  actual[:16] + '0'*48 if p == path else real(p)):
                    self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
                self.assertEqual(materials.digest(path), actual)

    def test_short_cache_guards(self):
        with self.assertRaises(materials.MaterialError):
            list(materials._preview_paths(self.root, '../outside', 0))
        with self.assertRaises(materials.MaterialError):
            list(materials._preview_paths(self.root / ('x'*240), 'a'*64, 0))
        folder = self.root / '.fp'
        folder.mkdir()
        outside = self.root.parent / 'other.jpg'
        outside.write_bytes(b'outside')
        target = materials._short_preview(self.root, 'a'*64, 0)
        os.link(outside, target)
        with self.assertRaises(materials.MaterialError):
            materials._write_preview(target, b'new', 'b'*64)
        self.assertEqual(outside.read_bytes(), b'outside')

    def test_privacy_candidates_only_before_quote(self):
        def add(name, **extra):
            (self.root / name).write_bytes(name.encode())
            card = film_index.run(self.root, preview=True, project_key='test',
                                  source=name)['materials']['frames'][0]['card']
            card.update(authorized=True, authorization_source='customer', privacy_checked=True,
                        image_origin='own', visual_observation='in use', in_use=True,
                        reference_role='subject', asset_id='asset_' + Path(name).stem)
            card.update(extra)
            saved = self.root.parent / 'card.json'
            saved.write_text(json.dumps(card), encoding='utf-8')
            film_index.run(self.root, project_key='test', save_card=saved)
            return card

        original = add('original.png', privacy_checked=False)
        good = add('good.png')
        add('wrong.png', reference_role='scene')
        add('private.png', privacy_checked=False)
        add('rights.png', authorized=False)
        add('expired.png', privacy_review=dict(status='pass', expires_at=1))
        add('changed.png')
        (self.root / 'changed.png').write_bytes(b'tampered')
        job = dict(project_key='test', material_root=self.root.name, material_refs=[original])
        path = self.root.parent / 'job.json'
        raw = json.dumps(job)
        path.write_text(raw, encoding='utf-8')
        report = materials.check_job_materials(job, path)
        self.assertTrue(report['blocks_quote'])
        self.assertFalse(report['replacement_applied'])
        self.assertEqual([c['asset_id'] for c in report['replacement_candidates']], [good['asset_id']])
        self.assertNotIn('good.png', json.dumps(report))
        self.assertNotIn('replacement_candidates', materials.check_job_materials(job, path, {}))
        for override in (dict(customer_specified=True), dict(privacy_review_required=True)):
            self.assertEqual(materials.check_job_materials(dict(job, **override), path)['replacement_candidates'], [])
        self.assertEqual(json.dumps(job), raw)
        self.assertEqual(path.read_text(encoding='utf-8'), raw)

    def test_first_frame_receipt_is_not_portable(self):
        import privacy91
        import time
        rules = dict(version=1, rules=[dict(role='customer', appearance='grey',
                     restriction='no_front_face', original='no face', source_reference='owner')])
        draft = dict(project_key='shop', film_run_id='a'*32, privacy_requirements=rules)
        report = dict(status='pass', stage='first_frame', review_source='managed_engine',
                      task_id='task_frame', project_key='shop', film_run_id='a'*32,
                      asset_id='asset_frame', source_sha256='b'*64, receipt_id='c'*48,
                      expires_at=time.time()+300, requirements_sha256=privacy91.digest(rules))
        card = dict(generation_task_no='task_frame', asset_id='asset_frame', sha256='b'*64)
        self.assertTrue(materials._frame_receipt(dict(card, privacy_review=report), draft))
        for key, value in dict(stage='video', task_id='task_other', film_run_id='d'*32,
                               project_key='other', asset_id='asset_other', source_sha256='e'*64,
                               requirements_sha256='f'*64, receipt_id='', expires_at=1,
                               blocks_delivery=True, review_source='manual').items():
            bad = dict(report, **{key: value})
            self.assertFalse(materials._frame_receipt(dict(card, privacy_review=bad), draft), key)

    def test_new_writing_step_binds_only_uncommitted_frame(self):
        import film_writing as writer
        import privacy91
        import time
        from test_writing92 import Writing92Tests
        from test_film_materials93 import analysis
        case = Writing92Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.snapshot()
        path = case.path
        root = path.parent / 'library'
        root.mkdir()
        rules = dict(version=1, rules=[dict(role='customer', appearance='grey',
                     restriction='no_front_face', original='no face', source_reference='owner')])
        job = dict(writer.read(path), film_run_id=case.run_id, material_analysis=analysis(),
                   privacy_requirements=rules, segments=[{}], material_root='library')
        def save(card):
            file = path.parent / 'card.json'
            file.write_text(json.dumps(card), encoding='utf-8')
            film_index.run(root, project_key='fixture', save_card=file)
        for name in ('old', 'new'):
            source = name + '.png'
            (root / source).write_bytes(name.encode())
            card = film_index.run(root, preview=True, project_key='fixture',
                                  source=source)['materials']['frames'][0]['card']
            card.update(authorized=True, authorization_source='customer', privacy_checked=name == 'new',
                        image_origin='own', visual_observation='in use', in_use=True,
                        reference_role='first_frame', asset_id='asset_' + name)
            if name == 'old':
                job['material_input'] = dict(source=source, sha256=card['sha256'], at_ms=0,
                    asset_id=card['asset_id'], segment=1, reference_role='first_frame',
                    specified=False, allow_replacement=True)
            save(card)
        def unchanged(data):
            case.save(data)
            raw = path.read_bytes()
            self.assertFalse(writer.advance(path, 1).get('replacement_applied'))
            self.assertEqual(path.read_bytes(), raw)
        unchanged(job)
        report = dict(status='pass', stage='first_frame', review_source='managed_engine',
                      task_id=None, project_key='fixture', film_run_id=case.run_id,
                      asset_id='asset_new', source_sha256=card['sha256'], receipt_id='c'*48,
                      expires_at=time.time()+300, requirements_sha256=privacy91.digest(rules))
        for key, value in dict(task_id='task_paid', project_key='other', film_run_id='d'*32,
                               asset_id='asset_other', source_sha256='e'*64, requirements_sha256='f'*64,
                               expires_at=1, blocks_delivery=True).items():
            save(dict(card, privacy_review=dict(report, **{key:value})))
            unchanged(job)
        save(dict(card, privacy_review=report))
        for delta in (dict(quote_id='q'), dict(segments=[dict(task_no='task_paid')]),
                      dict(paid=True), dict(spent_credits=5), dict(segments=[dict(privacy_receipt_id='c'*48)]),
                      dict(segments=[dict(reference_asset_ids=['asset_old'])]), dict(material_refs=[card]),
                      dict(material_input=dict(job['material_input'], specified=True))):
            unchanged(dict(job, **delta))
        checkpoint = path.with_name('.job.json.film-handoff.json')
        checkpoint.write_bytes(b'{}')
        unchanged(job)
        checkpoint.unlink()
        journal = path.with_name('.job.json.film-state.json')
        before = journal.read_bytes()
        journal.write_text(json.dumps(dict(run_id=case.run_id, events=[dict(stage='quote')])), encoding='utf-8')
        unchanged(job)
        journal.write_bytes(before)
        raw = path.read_bytes()
        result = writer.advance(path, 1)
        self.assertTrue(result.get('replacement_applied'), result)
        self.assertEqual(next(path.parent.glob('*.bak')).read_bytes(), raw)
        updated = writer.read(path)
        self.assertEqual(updated['segments'][0]['first_frame_asset_id'], 'asset_new')
        self.assertEqual(updated['segments'][0]['privacy_receipt_id'], report['receipt_id'])
        self.assertEqual(updated['material_refs'][0]['asset_id'], 'asset_new')
        self.assertEqual(materials.check_job_materials(updated, path)['status'], 'ready')
        self.assertEqual(writer.advance(path, 1)['completed'], 1)
        self.assertEqual(writer.read(path), updated)
        inputs = updated['segments'][0]
        self.assertEqual(materials.check_job_materials(updated, path, inputs)['status'], 'ready')
        self.assertTrue(materials.check_job_materials(updated, path, dict(inputs, privacy_receipt_id='d'*48))['blocks_quote'])
        for change in ({}, dict(privacy_review=dict(report, receipt_id='e'*48)),
                       dict(privacy_review=dict(report, expires_at=1))):
            save(dict(card, **change))
            self.assertTrue(materials.check_job_materials(updated, path)['blocks_quote'])
        self.assertEqual(writer.read(path), updated)

    def test_source_changed_during_extraction(self):
        def changed(*args):
            self.source.write_bytes(b'changed')
            return b'\xff\xd8frame\xff\xd9'
        self.media.side_effect = changed
        self.assertEqual(self.inspect()['errors'][0]['error'], 'evidence_invalid')
        self.assertFalse(self.primary.exists())


if __name__ == '__main__':
    unittest.main()
