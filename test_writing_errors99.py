import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import film_writing as writing
import toolkit
from story_plan import validate_story_plan
from test_film_materials93 import analysis
from test_quality91 import draft


class WritingErrors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'job.json'
        self.job = draft('genre')
        self.job.update(project_key='local', material_analysis=analysis(), writing_sources=['menu.txt'],
                        writing_policy_revision='92', writing_policy_digest='a' * 64)
        for card in self.job['knowledge_cards']:
            card['pain'] = 'test'

    def save(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def cli(self, command='film-preflight', *args):
        with patch.object(sys, 'argv', ['toolkit', command, str(self.path), *(args or ['--script-only'])]), \
                patch('film_recovery.record_external_event'), patch('toolkit.emit') as emit:
            self.assertEqual(toolkit.main(offline_trial=True), 2)
            return emit.call_args.args[0]

    def test_confirmed_aliases_and_fact_revalidated(self):
        shop = self.job['shop_profile']
        self.job['shop_name'] = shop.pop('name')
        self.job['featured_service'] = shop.pop('featured_service')
        fact = self.job['knowledge_cards'][0].pop('fact')
        self.save(self.job)
        self.assertEqual(writing.prepare(self.path)['step'], 3)
        saved = writing.read(self.path)
        self.assertEqual(saved['shop_profile']['name'], self.job['shop_name'])
        self.assertEqual(saved['shop_profile']['featured_service'], self.job['featured_service'])
        self.assertEqual(saved['knowledge_cards'][0]['fact'], fact)
        self.assertEqual(writing.completed(saved), 2)

    def test_missing_source_not_invented(self):
        self.job.pop('writing_sources')
        self.save(self.job)
        issue = self.cli('film-writing', '--complete', '1')
        self.assertEqual(issue['missing_fields'], ['writing_sources'])
        self.assertEqual(issue['error'], 'WRITING_FIELD_REQUIRED')
        self.assertIn('same_project', issue['next_action'])
        self.assertNotIn('writing_sources', writing.read(self.path))

    def test_no_project_no_recovery_and_no_partial_write(self):
        self.job.pop('project_key')
        self.job['shop_name'] = self.job['shop_profile'].pop('name')
        self.save(self.job)
        self.assertEqual(writing.prepare(self.path)['missing_fields'], ['shop_profile.name'])
        self.job.update(project_key='local')
        self.job.pop('writing_sources')
        self.save(self.job)
        self.assertEqual(writing.prepare(self.path)['missing_fields'], ['writing_sources'])
        self.assertNotIn('name', writing.read(self.path)['shop_profile'])

    def test_no_unbound_or_conflicting_recovery(self):
        shop = self.job['shop_profile']
        shop.pop('featured_service')
        self.job['featured_service'] = 'one'
        for project, products in [('other', None), ('local', 'two')]:
            shop.update(project_key=project, products=products)
            self.save(self.job)
            issue = writing.prepare(self.path)
            self.assertEqual(issue['missing_fields'], ['shop_profile.featured_service'])
            self.assertFalse(issue['creates_task'] or issue['reserves_credits'])
            self.assertNotIn('featured_service', writing.read(self.path)['shop_profile'])

    def test_bad_reference_stays_missing(self):
        card = self.job['knowledge_cards'][0]
        card.pop('fact')
        for ref in [dict(index=True), dict(index=-1), dict(project_key='elsewhere')]:
            card['fact_reference'] = dict(self.job['knowledge_cards'][1]['fact_reference'], **ref)
            self.save(self.job)
            self.assertEqual(writing.prepare(self.path)['missing_fields'], ['knowledge_cards.fact'])
            self.assertNotIn('fact', writing.read(self.path)['knowledge_cards'][0])

    def test_input_errors(self):
        self.assertEqual(self.cli()['error_kind'], 'file_path')
        self.path.write_text('{', encoding='utf-8')
        issue = self.cli()
        self.assertEqual((issue['error_kind'], issue['line'], issue['column']), ('json', 1, 2))
        self.save([])
        self.assertEqual(self.cli()['error_kind'], 'structure')

    def test_numbered_story(self):
        line = dict(kind='question', speaker='customer', text='Why?', visual='door')
        plan = dict(version=1, concern='test', beats=[],
                    segments=[dict(duration_seconds=12, dialogue=[line]) for _ in range(3)])
        self.assertEqual(validate_story_plan(plan)['source_seconds'], 36)
        for value, kind, field in [(dict(plan, segments={}), 'structure', 'segments'),
                                   (dict(plan, version=True), 'field', 'version'),
                                   (dict(plan, beats=[None]), 'structure', 'beats[0]'),
                                   (plan, 'field', 'segments[0].dialogue[0].visual')]:
            if value is plan:
                line.pop('visual')
            self.save(dict(script_rules_revision='65', story_plan=value))
            issue = self.cli()
            self.assertEqual(issue['error'], 'FILM_STORY_PLAN_INVALID', issue)
            self.assertEqual((issue['error_kind'], issue['field']), (kind, 'story_plan.' + field))
            self.assertIn('repeat_preflight', issue['next_action'])
