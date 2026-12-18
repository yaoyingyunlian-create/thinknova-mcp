"""Exercise fresh CLI processes against a genuinely finalized local story."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_writing93_local
from film_writing import advance


class WorklistSessionTest(unittest.TestCase):
    def test_continue_then_new(self):
        fixture = test_writing93_local.Writing93Tests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        advance(fixture.path, 6)
        root = fixture.path.parent
        folder = root / '更早的停稿'
        folder.mkdir()
        (folder / 'job.json').write_text(json.dumps(dict(
            project_key='fixture', writing_rejected_drafts=['1'*64, '2'*64])), encoding='utf-8')
        toolkit = Path(__file__).resolve().parent
        def snapshot():
            return {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
        before = snapshot()
        for intent in ('continue', 'new'):
            out = subprocess.run([sys.executable, '-X', 'utf8', str(toolkit/'toolkit.py'),
                                  'film-worklist', '.', '--project-key', 'fixture', '--intent', intent],
                                 cwd=root, capture_output=True, encoding='utf-8', timeout=20,
                                 env=dict(os.environ, THINKNOVA_DISPATCHED_TOOLKIT=str(toolkit)))
            self.assertEqual(out.returncode, 0, out.stderr + out.stdout)
            data = json.loads(out.stdout)
            self.assertEqual({i['status'] for i in data['items']}, {'ready', 'stopped'}, data)
            self.assertEqual(data['candidates'], ['job.json'] if intent == 'continue' else [])
            self.assertEqual(data['next_action'], 'film-preflight' if intent == 'continue' else 'new_draft')
            self.assertFalse(data['allow_charge'] or data['allow_create'] or data['allow_overwrite'])
            self.assertEqual(snapshot(), before)
