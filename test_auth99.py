import unittest
import os
from pathlib import Path
from unittest.mock import patch

import test_film_materials93


class Auth99(unittest.TestCase):
    def setUp(self):
        fixture = test_film_materials93.Materials93()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.local = fixture.local
        self.card = fixture.image()
        self.ref = fixture.job['material_refs'][0]
        self.job = fixture.job
        self.job['segments'] = [dict(first_frame_asset_id='asset_other'),
                                dict(first_frame_asset_id='asset_demo')]

    def test_unassigned_ai_is_not_usage(self):
        self.local.save(dict(self.card, in_use=False))
        self.job['segments'].pop()
        report = self.local.check('no_in_use_image')
        self.assertEqual(report['status'], 'degraded')
        self.assertIsNone(report['usage_asset_id'])
        self.assertIsNone(report['usage_segment'])
        self.ref['in_use'] = True
        self.local.check('usage_binding_mismatch', True)
        self.ref.pop('in_use')
        self.local.save(self.card)
        self.local.check('usage_binding_mismatch', True)
        self.job['segments'].clear()
        self.local.check('usage_binding_mismatch', True)

    def test_explicit_segment(self):
        for used in (False, True):
            self.local.save(dict(self.card, in_use=used))
            for number in (1, 3, True, None, '2'):
                self.ref['segment'] = number
                self.local.check('usage_binding_mismatch', True)
            self.ref['segment'] = 2
            self.local.check(None if used else 'no_in_use_image')
            self.local.save(dict(self.card, in_use=used, segment=1))
            self.local.check('usage_binding_mismatch', True)

    def test_authorization_record(self):
        root = self.local.root
        original = root / 'rights.txt'
        copy = root / 'copy.txt'
        original.write_text('A: approved for test', encoding='utf-8')
        copy.write_bytes(original.read_bytes())
        self.local.save(dict(self.card, authorization_source='rights.txt#A'))
        for source in (str(original) + '#A', 'copy.txt#A'):
            self.ref['authorization_source'] = source
            self.assertEqual(self.local.check()['usage_segment'], 2)
        outside = root.parent / 'outside.txt'
        outside.write_bytes(original.read_bytes())
        for source in ('copy.txt#B', 'copy.txt', str(outside) + '#A', '../outside.txt#A',
                       'missing.txt#A', 'other approval', '', None, True):
            self.ref['authorization_source'] = source
            self.local.check('authorization_mismatch', True)
        self.ref['authorization_source'] = 'copy.txt#A'
        copy.write_text('A: revoked', encoding='utf-8')
        self.local.check('authorization_mismatch', True)
        copy.write_bytes(original.read_bytes())
        original.unlink()
        self.local.check('authorization_mismatch', True)
        self.ref['authorization_source'] = 'rights.txt#A'
        self.local.check('authorization_mismatch', True)

    def test_job_relative_parent_and_ambiguous_location(self):
        workspace = self.local.root.parent.resolve()
        jobs = workspace / 'runs' / 'current'
        jobs.mkdir(parents=True)
        self.local.job = jobs / 'job.json'
        self.job['material_root'] = '../../' + self.local.root.name
        (self.local.root / 'proof.txt').write_bytes(b'approved')
        (jobs.parent / 'proof.txt').write_bytes(b'approved')
        self.local.save(dict(self.card, authorization_source='proof.txt#A'))
        self.ref['authorization_source'] = '../proof.txt#A'
        with patch.object(Path, 'cwd', return_value=workspace):
            self.local.check()
            (workspace / 'proof.txt').write_bytes(b'approved')
            self.local.check('authorization_mismatch', True)

    def test_workspace_record_aliases(self):
        root = self.local.root
        workspace = root.parent.resolve()
        original = workspace / 'approval.txt'
        original.write_bytes(b'approved')
        copy = root / 'copy.txt'
        copy.write_bytes(original.read_bytes())
        (workspace / 'extra.txt').write_bytes(b'additional authorization')
        saved = '../approval.txt#A'
        self.local.save(dict(self.card, authorization_source=saved))
        with patch.object(Path, 'cwd', return_value=workspace):
            for source in (saved, 'copy.txt#A', str(original) + '#A', 'approval.txt#A',
                           'extra.txt#B;copy.txt#A', 'approval.txt#A\nextra.txt',
                           '../approval.txt#A； copy.txt#A', 'copy.txt#A | ../approval.txt#A'):
                self.ref['authorization_source'] = source
                self.local.check()
            for source in ('../approval.txt#B', 'extra.txt#A;../approval.txt#B',
                           'copy.txt#A;missing.txt', 'copy.txt#A;../../outside.txt',
                           '../../' + workspace.name + '/approval.txt#A',
                           '../missing#A', 'copy.txt#A;', '../approval.txt:stream#A'):
                self.ref['authorization_source'] = source
                self.local.check('authorization_mismatch', True)
            self.ref['authorization_source'] = 'copy.txt#A'
            (workspace / 'copy.txt').write_bytes(b'ambiguous')
            self.local.check('authorization_mismatch', True)
            (workspace / 'copy.txt').unlink()
            copy.write_bytes(b'revoked')
            self.local.check('authorization_mismatch', True)
            copy.unlink()
            os.link(original, copy)
            self.local.check('authorization_mismatch', True)

    def test_identity_and_permission(self):
        self.ref.update(authorization_source='fixture rights')
        self.local.check()
        for field, value, reason in [('authorized', 1, 'authorization_mismatch'),
                                     ('project_key', 'other', 'project_mismatch'),
                                     ('asset_id', 'asset_other', 'evidence_invalid'),
                                     ('sha256', '0' * 64, 'authorization_missing'),
                                     ('generation_task_no', 'task_other', 'evidence_invalid'),
                                     ('privacy_checked', False, 'privacy_unverified')]:
            self.job['material_refs'] = [dict(self.ref, **{field: value})]
            self.local.check(reason, True)
        self.job['material_refs'] = [self.ref]
        self.local.save(dict(self.card, authorized=False))
        self.local.check('authorization_missing', True)
