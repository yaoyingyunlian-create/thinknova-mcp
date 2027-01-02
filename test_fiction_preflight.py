"""Local fiction scripts, no network or paid production."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import creative_review
import film_worklist
import film_rule_check
import toolkit
from quality_policy import ordinary_fiction


class FictionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root/'.thinknova-toolkit.json').write_text('{}',encoding='utf-8')
        self.path = self.root/'job.json'
        place = '阳新白杨转盘'
        self.job = dict(project_key='fiction-demo',project_purpose='fiction',film_profile='standard',
            rules_version=56,script_rules_revision='64',
            creative_record=dict(work_id='fiction1',date='2026-12-28',locations=[place]),
            clips=[dict(location=place,duration_seconds=10,dialogue=[dict(speaker='甲',text='空的也算吗？')],
                        storyboard=[dict(framing='近景',action='女孩提起空袋',dialogue_indexes=[1])])
                   for _ in range(4)])

    def cli(self,cmd,*flags,code=0):
        raw = json.dumps(self.job,ensure_ascii=False).encode()
        self.path.write_bytes(raw)
        out = io.StringIO()
        with patch.object(sys,'argv',['toolkit.py',cmd,str(self.path),*flags]), \
             patch('film_sync.after_stage'),contextlib.redirect_stdout(out):
            actual = toolkit.main()
        self.assertEqual(actual,code,out.getvalue())
        self.assertEqual(raw,self.path.read_bytes())
        return json.loads(out.getvalue())

    def test_one_location_reviews_and_delivery(self):
        digest = hashlib.sha256('\n'.join(['空的也算吗？']*4).encode()).hexdigest()
        self.job.update(blind_dialogue_review=dict(status='failed',issues=['revise'],sha256=digest),
                        independent_review=dict(status='failed'),writing_rejected_drafts=['a','b'])
        result = self.cli('film-preflight','--script-only')
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['next_action'],'quote_standard_video')
        self.assertEqual(result['blind_review'],'advisory')
        self.assertEqual(result['independent_review'],'advisory')
        self.assertTrue(result['reviews_advisory_only'])
        self.assertNotIn('video_quote_fields',result)
        self.assertEqual(len(self.cli('film-audience-context')['shots']),4)
        creative_review.review(self.path,self.job,'97',delivered=True)
        self.job['creative_record'].update(work_id='fiction2',locations=['阳新白杨转盘']*4)
        result = self.cli('film-preflight','--script-only')
        self.assertTrue(result['creative_review']['repeated'])
        self.assertEqual(result['status'],'ready')
        self.assertEqual(film_worklist.classify(self.path,self.job,self.path.read_bytes(),{},'fiction-demo',None,None),'ready')

    def test_ready_resumes_sources_not_a_new_review(self):
        self.job['independent_review'] = dict(status='failed', issues=['rewrite'])
        for i, clip in enumerate(self.job['clips']):
            clip.update(file=f'{i}.mp4', task_id=f'task_{i:012x}')
            (self.root/clip['file']).write_bytes(b'fixture')
        result = self.cli('film-preflight','--script-only')
        self.assertEqual(result['next_action'],'resume_assembly')
        policy = result['post_preflight']
        self.assertFalse(policy['allow_charge'] or policy['repeat_review'] or policy['retake_for_opinion'])
        self.job['automation_paused'] = True
        self.assertEqual(self.cli('film-preflight','--script-only')['next_action'],'paused')

    def test_partial_and_unknown_submissions_never_start_over(self):
        self.job['clips'][0]['client_request_id']='pending'
        result=self.cli('film-preflight','--script-only')
        self.assertEqual(result['next_action'],'verify_submission')
        self.job['clips'][0]['task_id']='task_123456abcdef'
        result=self.cli('film-preflight','--script-only')
        self.assertEqual(result['next_action'],'use_original_snapshot')
        self.assertEqual(result['post_preflight']['task_batches'],[['task_123456abcdef']])

    def test_legacy_daily_fiction_does_not_run_store_review(self):
        import automation
        self.job['independent_review']=dict(status='failed')
        with patch('automation.inspect_store_dialogue') as review:
            automation.preflight_store_script(self.job,{},self.root,{})
            review.assert_not_called()
        self.assertEqual(self.job['independent_review']['status'],'failed')

    def test_no_store_writing_or_review_template(self):
        for cmd in ('film-writing','film-step-context','film-review-context','film-review-template'):
            self.assertTrue(self.cli(cmd)['reviews_advisory_only'])
        self.assertEqual(self.cli('film-writing','--complete','1')['status'],'fiction')
        self.assertFalse(list(self.root.glob('*.before-writing-*')))
        self.assertEqual(self.cli('film-preflight','--script-only')['blind_review'],'not_checked')

    def test_standard_without_revision_and_silent_shot(self):
        self.job.pop('script_rules_revision')
        self.job.pop('creative_record')
        self.job['clips'][0]['dialogue']=[]
        self.job['clips'][0]['storyboard'][0]['dialogue_indexes']=[]
        self.assertEqual(self.cli('film-preflight','--script-only')['status'],'ready')
        self.job['clips'][1]['dialogue'][0]['text']='太长'*80
        self.assertIn('CAPACITY',self.cli('film-preflight','--script-only',code=2)['error'])

    def test_rule_snapshot_no_store_checklist(self):
        rules = dict(project_purpose='fiction',project_key='fiction-demo',version=56,defaults_revision='64',
                     writing_policy=dict(applicable=False),store_film_defaults=dict(applies_to_project=False),
                     effective_rules=dict(prohibitions=['不虚构真实事件'],editorial_instructions='保留方言'),rule_sources={})
        snapshot = film_rule_check.snapshot(rules,'fiction-demo')
        self.assertEqual([x['rule'] for x in snapshot['items']],['不虚构真实事件','保留方言'])
        self.job.pop('project_purpose')
        self.job.update(content_rules=rules)
        self.assertEqual(self.cli('film-preflight','--script-only')['status'],'ready')
        rules['writing_policy']['applicable']=True
        self.assertFalse(ordinary_fiction(self.job))

    def test_integral_float_no_rewrite_or_dual_pass(self):
        for clip in self.job['clips']:
            clip['duration_seconds'] = 8.0
        self.job['independent_review'] = dict(status='failed')
        result = self.cli('film-preflight','--script-only')
        self.assertEqual(result['status'],'ready')
        self.assertFalse(result['requires_dual_pass'] or result['repeat_review'])
        self.assertEqual(result['quote_duration_seconds'],[8]*4)
        self.assertIs(type(result['quote_duration_seconds'][0]),int)
        self.job['clips'][1]['duration_seconds'] = 8.5
        self.assertEqual(self.cli('film-preflight','--script-only',code=2)['error'],'FILM_SCRIPT_SEGMENT_INVALID')

    def test_snapshot_and_scope(self):
        self.job['clips'][0]['task_id']='task_123456789abc'
        self.assertEqual(self.cli('film-writing')['status'],'resume_original')
        self.assertEqual(self.cli('film-preflight','--script-only')['next_action'],'use_original_snapshot')
        for extra in [dict(film_profile='store_v2'),dict(project_purpose='store_marketing'),
                      dict(film_form='music_brand'),dict(story_narrative=True),dict(event_promo=True),
                      dict(content_rules=dict(project_purpose='store_marketing')),
                      dict(quality_policy_revision='91'),dict(script_rules_revision='81')]:
            self.assertFalse(ordinary_fiction(dict(self.job,**extra)))
        self.job.pop('project_purpose')
        self.assertFalse(ordinary_fiction(self.job))
        with self.assertRaisesRegex(ValueError,'FILM_CREATIVE_RECORD_INVALID'):
            creative_review.review(self.path,self.job,'97')

    def test_location_only_no_invented_history(self):
        self.job['creative_record'] = dict(locations=['阳新白杨转盘'])
        result = self.cli('film-preflight','--script-only')
        self.assertEqual(result['status'],'ready')
        checked = creative_review.review(self.path,self.job,'97',delivered=True)
        self.assertEqual(checked['record_status'],'untracked_missing_identity')
        self.assertEqual(checked['recent_deliveries'],[])

    def test_input_and_history_validation(self):
        self.job['creative_record']['locations']=['']
        result = self.cli('film-preflight','--script-only',code=2)
        self.assertEqual(result['detail'],'FILM_CREATIVE_RECORD_INVALID')
        self.job['clips'][0]['duration_seconds']=False
        self.assertEqual(self.cli('film-preflight','--script-only',code=2)['error'],'FILM_SCRIPT_SEGMENT_INVALID')
