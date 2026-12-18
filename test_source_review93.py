import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import quality91
import source_review93 as review
from file_integrity import sha256


class SourceReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.source = self.base / 'original.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x120:rate=25', '-f', 'lavfi', '-i',
                        'sine=frequency=440', '-t', '1', str(self.source)], check=True)
        self.job = dict(project_key='shop', writing_policy_revision='92', writing_checks_revision='93',
                        quality_policy_revision='91', first_film93=True, script_rules_revision='81',
                        clips=[dict(task_no='t1', file=self.source.name, start=.1, dur=.8)])
        self.path = self.base / 'job.json'
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.job), encoding='utf-8')

    def test_exempt(self):
        for changes in [dict(writing_checks_revision=None), dict(writing_policy_revision='91'),
                        dict(film_form='shop'), dict(shop_profile=dict(category='event_promo')),
                        dict(film_form='music_brand'), dict(story_narrative=True),
                        dict(script_rules_revision='81-exp1', quality_policy_revision='91-exp1')]:
            self.assertIsNone(review.verify({**self.job, **changes}, self.base))

    def test_gate(self):
        original = sha256(self.source)
        cmd = [sys.executable, '-X', 'utf8', '-B']
        blocked = subprocess.run(cmd + ['render/assemble.py', str(self.path), '--json'], capture_output=True)
        self.assertEqual(blocked.returncode, 2)
        self.assertIn(review.ERROR.encode(), blocked.stdout)
        # Bypass the workspace updater; exercise only the local command registry.
        result = json.loads(subprocess.check_output(cmd + [
            '-c', 'import toolkit; raise SystemExit(toolkit.main())', 'film-source-review', str(self.path)]))
        self.assertEqual(len(list(Path(result['samples']).glob('*.png'))), 3)
        report = self.job['source_review93'] = result['source_review93']
        row = report['clips'][0]
        with self.assertRaises(ValueError):
            review.verify(self.job, self.base)
        for key, check in row['checks'].items():
            check.update(status='first_film' if key == 'previous_similarity' else 'pass', evidence='fixture')
        self.save()
        proof = review.verify(self.job, self.base)
        for target, key, value in [(row, 'task_id', 'other'), (row, 'end', .8),
                                   (row['frames'][0], 'sha256', '0'*64), (report, 'project_key', 'other'),
                                   (row['checks']['audio_video_sync'], 'status', 'fail'),
                                   (row['checks']['product_use'], 'evidence', '')]:
            before = target[key]
            target[key] = value
            with self.assertRaises(ValueError):
                review.verify(self.job, self.base)
            target[key] = before
        video = self.base / 'delivery.mp4'
        video.write_bytes(self.source.read_bytes())
        receipt = self.base / 'receipt.json'
        receipt.write_text(json.dumps(dict(machine_check='pass', sha256=original,
                                           source_review93_sha256=proof)), encoding='utf-8')
        copy = dict(title='今天谁拿错了杯子？', body='你也遇过吗？', topics=['#AI', '#shop', '#tea'])
        package = dict(platforms=dict(tiktok=copy), video=str(video), sha256=original,
                       film_receipt=str(receipt), source_job93=str(self.path), source_review93_sha256=proof,
                       quality_policy_revision='91', writing_policy_revision='92', writing_checks_revision='93',
                       project_key='shop', asset_sha256=original, task_sha256=original,
                       source_clips=quality91.source_clips(self.job, self.base))
        copy['quality91_publication_review'] = dict(
            publication_sha256=quality91.publication_sha256(package, 'tiktok'), fact_evidence=[],
            checks={key: dict(status='pass', evidence=['fixture']) for key in quality91.PUBLICATION_CHECKS})
        self.assertEqual(quality91.publication_preflight(package, 'tiktok')['status'], 'ready_for_handoff')
        self.assertEqual(sha256(self.source), original)
        for bad in [dict(project_key='other'), dict(source_review93_sha256=''), dict(source_clips=[])]:
            self.assertEqual(quality91.publication_preflight({**package, **bad}, 'tiktok')['error'], review.ERROR)
        self.source.write_bytes(b'changed')
        self.assertEqual(quality91.publication_preflight(package, 'tiktok')['error'], review.ERROR)

    def test_previous(self):
        previous = self.base / 'previous.mp4'
        previous.write_bytes(self.source.read_bytes())
        self.job.update(first_film93=False, previous_video93=previous.name)
        report = self.job['source_review93'] = review.sample(self.job, self.base)
        for item in report['clips'][0]['checks'].values():
            item.update(status='pass', evidence='fixture')
        self.assertTrue(review.verify(self.job, self.base))
        previous.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            review.verify(self.job, self.base)


if __name__ == '__main__':
    unittest.main()
