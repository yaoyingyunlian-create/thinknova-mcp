import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import film_rule_check as cli
from film_recovery import pending_events, record_external_event


class RuleCheckTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job, self.rules, self.draft, self.sheet = [
            Path(temp.name) / name for name in ('job.json', 'rules.json', 'draft.txt', 'review.json')]
        self.job.write_text('{"project_key":"tea"}', encoding='utf-8')
        self.draft.write_text('店员拿出春茶，现场冲泡。\n欢迎来一楼。', encoding='utf-8')
        self.data = {
            'project_key': 'tea', 'version': 12, 'defaults_revision': '65', 'rules_schema_version': 3,
            'effective_rules': {'shop_profile': {'featured_service': '春茶',
                                'confirmed_facts': {'visible_details': ['茶汤清亮', '整叶']},
                                'viewer_action_spec': {'mode': 'visit', 'location': '一楼'}},
                                'prohibitions': '不出现电话；不提价格', 'visual_constraints': {'prohibitions': '不要标志'},
                                'authorized_asset_ids': ['asset_private']},
            'rule_sources': {'shop_profile': 'account', 'prohibitions': 'account'},
            'preference_origins': {'prohibitions': {'type': 'unknown'}},
            'editorial_advice': {'checks': ['product_or_service_not_demonstrated']}}
        self.start = ('snapshot', self.job, self.rules, '--project-key', 'tea')
        self.finish = ('check', self.job, self.draft, self.sheet)

    def call(self, *args, expected=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(list(map(str, args))), expected)
        return json.loads(out.getvalue())

    def prepare(self):
        self.rules.write_text(json.dumps(self.data), encoding='utf-8')
        self.call(*self.start)
        self.call('worksheet', self.job, self.draft, self.sheet)
        return cli.read(self.sheet)

    def test_writing_evidence_bound_to_current_run(self):
        from film_recovery import film_run_id
        self.data.update(writing_policy_digest='f'*64, writing_policy_revision='92', film_run_id='c'*32)
        self.rules.write_text(json.dumps(self.data), encoding='utf-8')
        self.call(*self.start, expected=2)
        self.assertEqual(pending_events(self.job), [])
        self.data['film_run_id'] = film_run_id(self.job)
        self.prepare()
        event, = pending_events(self.job)
        self.assertIn('FILM_RULES_LOADED', event.values())
        self.assertNotIn('春茶', json.dumps(event, ensure_ascii=False))

    def test_reuse_script_evidence_only_when_unchanged(self):
        self.prepare()
        status = ('status', self.job, self.draft)
        self.assertFalse(self.call(*status)['reusable'])
        counts = self.call(*self.finish)['counts']
        report = self.call(*status)
        self.assertTrue(report['reusable'])
        self.assertEqual(report['counts'], counts)
        self.assertEqual(report['visual_status'], '无法核实')
        original = self.draft.read_bytes()
        self.draft.write_text('revision', encoding='utf-8')
        self.assertFalse(self.call(*status)['reusable'])
        self.draft.write_bytes(original)
        self.data['version'] += 1
        self.rules.write_text(json.dumps(self.data), encoding='utf-8')
        self.call(*self.start)
        self.assertFalse(self.call(*status)['reusable'])

    def test_evidence_summary_and_ack(self):
        sheet = self.prepare()
        self.assertEqual(len(sheet['items']), 9)
        self.assertEqual(sheet['items'][0]['source'], 'account')
        sheet['items'][0].update(status='满足', line=1, quote='春茶', reason='商品明确')
        sheet['items'][1].update(status='未满足', line=1, quote='现场冲泡', reason='全稿未写汤色')
        self.sheet.write_text(json.dumps(sheet), encoding='utf-8')
        result = self.call(*self.finish)
        self.assertEqual(result['counts'], {'met_count': 1, 'unmet_count': 1, 'unknown_count': 7})
        self.assertFalse(result['blocks_quote'])
        self.assertEqual(self.call(*self.finish), result)
        event, = pending_events(self.job)
        self.assertEqual((event['stage'], event['project_key'], event['unknown_count']), ('rule_check', 'tea', 7))
        self.assertFalse({'items', 'reason', 'quote', 'report', 'draft_hash'} & event.keys())
        self.assertNotIn('春茶', json.dumps(event, ensure_ascii=False))
        local = cli.read(self.job.with_name('.job.json.rule-check.json'))
        self.assertNotIn('asset_private', str(local))
        self.assertEqual(local['report']['visual_status'], '无法核实')
        self.assertEqual(local['snapshot']['version'], 12)
        pending_events(self.job, [event['event_id']])
        self.call(*self.finish)
        self.assertEqual(pending_events(self.job), [])

    def test_stale_or_invented_evidence(self):
        sheet = self.prepare()
        for changes in (dict(status='满足'), dict(status='未满足', line=2, quote='春茶', reason='wrong line'),
                        dict(rule='replacement'), dict(status='passed')):
            altered = json.loads(json.dumps(sheet))
            altered['items'][0].update(changes)
            self.sheet.write_text(json.dumps(altered), encoding='utf-8')
            self.call(*self.finish, expected=2)
        self.sheet.write_text(json.dumps(sheet), encoding='utf-8')
        original = self.draft.read_text(encoding='utf-8')
        self.draft.write_text(original + 'new', encoding='utf-8')
        self.call(*self.finish, expected=2)
        self.draft.write_text(original, encoding='utf-8')
        self.data['version'] += 1
        self.rules.write_text(json.dumps(self.data), encoding='utf-8')
        self.call(*self.start)
        self.call(*self.finish, expected=2)
        self.assertEqual(pending_events(self.job), [])

    def test_project_and_missing_fields(self):
        self.data.update(project_key=None, project_keys=['tea'])
        with self.assertRaises(ValueError):
            cli.snapshot(self.data, 'default')
        self.data.update(project_keys=[], effective_rules={}, version=0)
        snap = cli.snapshot(self.data, 'default')
        self.assertEqual(len(snap['items']), 5)
        self.assertEqual(cli.review(snap, 'draft', cli.worksheet(snap, 'draft'))['counts']['unknown_count'], 5)
        self.data['effective_rules'] = {'shop_profile': {
            'viewer_action_spec': {'mode': 'message', 'channel': 'dm', 'keyword': 'tea'}}}
        snap = cli.snapshot(self.data, 'default')
        self.assertIn('dm: tea', [row['rule'] for row in snap['items']])
        self.rules.write_text(json.dumps(self.data), encoding='utf-8')
        self.call(*self.start, expected=2)

    def test_local_retry_and_legacy(self):
        self.prepare()
        with patch.object(cli, 'record_external_event', side_effect=TypeError):
            self.assertFalse(self.call(*self.finish)['queued'])
        self.assertTrue(self.call(*self.finish)['queued'])
        for stage in ('writing', 'publication', 'download'):
            record_external_event(cli.ROOT, self.job, stage, 'passed', 'OBSERVED')
        events = pending_events(self.job)
        legacy, = pending_events(self.job, legacy=True)
        self.assertEqual(legacy['stage'], 'download')
        self.assertNotIn('project_key', legacy)
        pending_events(self.job, [e['event_id'] for e in events], legacy=True)
        self.assertEqual(pending_events(self.job), events[:3])

    def test_count_boundaries(self):
        for invalid in (-1, 1000, True, '1'):
            with self.assertRaises(ValueError):
                record_external_event(cli.ROOT, self.job, 'rule_check', 'passed', '', met_count=invalid)
        record_external_event(cli.ROOT, self.job, 'rule_check', 'passed', '', met_count=999, unknown_count=0)
        self.assertEqual(pending_events(self.job)[0]['met_count'], 999)

    def test_original_cli_progress_and_legacy_ack(self):
        import toolkit

        def events(*args):
            argv = ['toolkit.py', 'film-events', str(self.job), *args]
            out = io.StringIO()
            with patch('sys.argv', argv), contextlib.redirect_stdout(out), \
                    patch('social_profile.patrol_events', return_value=[]), \
                    patch('social_profile.patrol_instructions', return_value={}):
                self.assertEqual(toolkit.main(), 0)
            return json.loads(out.getvalue())

        run_id = events()['run_id']
        for stage in ('preflight', 'writing', 'publication'):
            events('--record-stage', stage, '--outcome', 'passed', '--project-key', 'tea')
        result = events('--record-stage', 'rule_check', '--outcome', 'passed',
                        '--met-count', '0', '--unmet-count', '1', '--unknown-count', '999')
        self.assertEqual(result['run_id'], run_id)
        self.assertEqual(result['events'][-1]['unknown_count'], 999)
        old, = events('--legacy')['events']
        self.assertEqual(old['stage'], 'preflight')
        events('--legacy', '--ack', old['event_id'])
        self.assertEqual(events()['events'], result['events'][1:])


if __name__ == '__main__':
    unittest.main()
