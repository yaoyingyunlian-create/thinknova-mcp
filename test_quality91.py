"""Synthetic local contracts only: no independent reviewer or platform proof."""
import copy
import io
import json
import sys
import tempfile
import time
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch, Mock

import quality91 as q
import privacy91 as actual_privacy91
from quality90 import preflight as preflight90
from test_quality90 import draft as draft90


def bind(job):
    report = q.review_template(job)
    report.update(reviewer='synthetic-reviewer-not-authenticated')
    report['independent_context'].update(isolated=True, evidence=['synthetic separate-context transcript#1'])
    report['checks'] = {key: dict(status='pass', evidence=['synthetic segment/line proof']) for key in q.CHECKS}
    report['event_checks'] = {key: dict(status='pass', evidence=['synthetic event proof']) for key in q.EVENT_CHECKS}
    report['fact_evidence'] = [dict(group=group, index=index, text=text, source='fixture.txt#' + str(index),
                                    confirmed=True, public=True)
                               for group, values in job['shop_profile']['confirmed_facts'].items()
                               for index, text in enumerate(values)]
    closing = [job['segments'][-1]['dialogue'][-1]['text']]
    report['action_evidence'] = dict(text=job['shop_profile']['viewer_action'], source='fixture-confirmation#1',
                                     confirmed=True, closing_lines=closing)
    job['quality91_review'] = report
    return job


def draft(mode='shop', five=False):
    job = draft90(False)
    job.pop('quality90_review')
    job.update(quality_policy_revision='91', film_form=mode, closing_overlay=[],
               review_context_sources=[dict(source='synthetic-fixture.txt', sha256='a' * 64)])
    job.pop('confirmed_closing_lines')
    facts = dict(methods_and_reasons=['清理旧胶层', '按原鞋形定位'], visible_details=['保留原鞋底', '当面检查鞋边'],
                 customer_situations=['鞋底开胶可送检'])
    job['shop_profile']['confirmed_facts'] = facts
    job['knowledge_cards'] = []
    for group, values in facts.items():
        for offset, text in enumerate(values):
            job['knowledge_cards'].append(dict(id='card' + str(len(job['knowledge_cards'])), fact=text,
                fact_reference=dict(group=group, index=offset), audience='旧鞋主人', situation='鞋边开胶',
                visible_action='师傅按住鞋边', visible_result='开胶处对齐', limitations=[], source='synthetic-fixture.txt'))
    job.update(selected_card_id='card0', selection_reason='合成测试：可见修补过程', restrictions=[])
    count = 5 if five else 4
    for index, segment in enumerate(job['segments']):
        segment.update(duration_seconds=15, planned_seconds=15,
                       location='same_place' if mode == 'genre' else 'place' + str(index))
        texts = ['鞋怎么又坏了？', '先别急着丢。', '这边能修吗？', '先看看鞋边。', '原来还留着。'][:count]
        if index == 2:
            texts[-1] = '榆木修鞋店，带旧鞋来。'
        segment['dialogue'] = [dict(speaker='顾客' if n % 2 == 0 else '师傅', text=text)
                               for n, text in enumerate(texts)]
        segment['storyboard'] = [dict(start_seconds=n * 15 / count, end_seconds=(n + 1) * 15 / count,
                                     framing='frame' + str(n), action='可见动作' + str(n), sound='店内声',
                                     dialogue_indexes=[n + 1]) for n in range(count)]
    job['reversals'] = [dict(shot=2, result='原来不是鞋底坏'), dict(shot=7, result='修补位置重新对齐')]
    if mode == 'event_promo':
        job['shop_profile'].update(category='event_promo', viewer_action='关注这场比赛')
        job['event_profile'] = dict(name='虚构街坊赛', type='篮球赛', source='fictional-event.txt', confirmed=True,
                                    action='follow', action_text='关注这场比赛', action_source='fixture-confirmation#2',
                                    action_confirmed=True)
        job['segments'][-1]['dialogue'][-1]['text'] = '榆木修鞋店，关注这场比赛。'
    return bind(job)


def publication(platform='youtube'):
    copy = dict(title='Why did this old shoe come back?', body='The sole was still there. Old shoe owners, would you keep it?',
                topics=['#shoeowners', '#plottwist', '#repairs', '#AIvideo'])
    if platform == 'facebook':
        copy['topics'] = ['#repairs', '#AIvideo']
    package = dict(quality_policy_revision='91', video='synthetic.mp4', asset_sha256='a' * 64,
                   task_sha256='b' * 64, platforms={platform: copy})
    bind_publication(package, platform)
    return package


def bind_publication(package, platform):
    package['platforms'][platform]['quality91_publication_review'] = dict(
        publication_sha256=q.publication_sha256(package, platform), fact_evidence=[],
        checks={key: dict(status='pass', evidence=['synthetic copy check']) for key in q.PUBLICATION_CHECKS})


class Quality91Tests(unittest.TestCase):
    def setUp(self):
        self.helper = types.SimpleNamespace(validate=lambda job: None, digest=actual_privacy91.digest)
        self.modules = patch.dict(sys.modules, privacy91=self.helper)
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_90_and_history_unchanged(self):
        self.assertIsNone(preflight90({}))
        for story in (False, True):
            self.assertEqual(preflight90(draft90(story))['status'], 'ready')
        for mode in ('shop', 'genre', 'event_promo'):
            for five in (False, True):
                with self.subTest(mode=mode, five=five):
                    self.assertEqual(q.review_status(draft(mode, five))['status'], 'ready')

    def test_saved_checklist_only_hard_failures_block(self):
        self.assertEqual(len(q.CHECKS), 11)
        for key in q.CHECKS:
            for attempt, expected in ((0, 'revise_once'), (1, 'stop_quote')):
                job = draft()
                job['quality91_review']['checks'][key]['status'] = 'fail'
                job['quality91_review']['attempt'] = attempt
                hard = key in ('single_selling_card', 'factual_integrity')
                self.assertEqual(q.review_status(job)['next_action'], expected if hard else 'quote_same_draft')
            job['quality91_review']['checks'][key]['status'] = 'unknown'
            self.assertEqual(q.review_status(job)['next_action'], 'review_required' if hard else 'quote_same_draft')

    def test_story_checks_optional_for_saved_and_current_drafts(self):
        for revision in ('93', '94', '95', '96'):
            with self.subTest(revision=revision):
                job = draft('genre')
                job.update(writing_policy_revision='92', writing_checks_revision='93')
                if revision != '93':
                    job['writing_review_revision'] = revision
                if revision == '96':
                    job.pop('reversals')
                    board = job['segments'][0]['storyboard']
                    board[0]['start_seconds'] = 1
                    board.insert(0, dict(board[0], start_seconds=0, end_seconds=1, dialogue_indexes=[]))
                else:
                    job['reversals'] = [dict(shot=i, result='旧稿') for i in range(1, 5)]
                for segment in job['segments']:
                    for line in segment['dialogue']:
                        if line['speaker'] == '顾客':
                            line['speaker'] = '学徒'
                job['segments'][-1]['dialogue'][-1]['text'] = '明天见。'
                report = bind(job)['quality91_review']
                report['action_evidence']['closing_lines'] = []
                for key in q.checks(job):
                    if key not in ('single_selling_card', 'factual_integrity'):
                        report['checks'][key] = dict(status='fail', evidence=['未安排反转'])
                report['attempt'] = 1
                proof = report['writing_checks'] = dict(draft_sha256=report['draft_sha256'])
                if revision == '96':
                    budget = dict(video=180, reference_images=10, first_frames=0, retries=0,
                                  authorized_credits=190, authorization_source='fixture#1', reason='按三段及参考图核价')
                    proof['standards'] = dict(budget=budget)
                before = copy.deepcopy(job)
                result = q.review_status(job)
                self.assertEqual(result['status'], 'ready', result)
                self.assertNotIn('writing_fixes', result)
                self.assertEqual(job, before)
                report['checks'] = {key: report['checks'][key] for key in q.required_checks(job)}
                self.assertEqual(q.review_status(job)['status'], 'ready')
                if revision == '96':
                    budget['authorized_credits'] = 189
                    self.assertEqual(q.review_status(job)['error'], 'BUDGET_CONFIRMATION_REQUIRED')
                    budget['authorized_credits'] = 190
                    budget['video'] = True
                    self.assertEqual(q.review_status(job)['status'], 'blocked')
                    proof.pop('standards')
                    self.assertEqual(q.review_status(job)['status'], 'blocked')
                    job['segments'][0]['dialogue'][0]['text'] = '鞋' * 100
                    with self.assertRaisesRegex(ValueError, 'CAPACITY'):
                        q.check_structure(job)

    def test_no_identity_claim_and_context_missing_is_pending(self):
        job = draft()
        result = q.review_status(job)
        for key in ('reviewer_identity_verified', 'semantic_understanding_verified', 'independent_context_verified'):
            self.assertFalse(result[key])
        for mutate in (lambda r: r.pop('independent_context'),
                       lambda r: r.update(provenance='self_reported'),
                       lambda r: r['independent_context'].update(isolated=False),
                       lambda r: r['independent_context'].update(evidence=[]),
                       lambda r: r['independent_context'].update(sources=[])):
            job = draft()
            mutate(job['quality91_review'])
            self.assertEqual(q.review_status(job)['next_action'], 'review_required')

    def test_context_does_not_include_creation_history(self):
        job = draft()
        job.update(creation_history='DO_NOT_SEND', previous_drafts='DO_NOT_SEND', creative_record={'history': 'DO_NOT_SEND'})
        job['shop_profile']['background_sources'] = ['UNNECESSARY_SOURCE_HISTORY']
        context = json.dumps(q.review_context(job))
        self.assertNotIn('DO_NOT_SEND', context)
        self.assertNotIn('UNNECESSARY_SOURCE_HISTORY', context)
        self.assertNotIn('card4', context)
        self.assertIn('card0', context)

    def test_all_sources_constraints_and_privacy_bound(self):
        original = draft()
        for field, value in (('film_form', 'genre'), ('selected_card_id', 'card1'),
                             ('privacy_requirements', {'version': 1, 'rules': []}),
                             ('constraints', ['do not show a face']), ('topic_card', {'id': 'changed'}),
                             ('characters', [{'role': '顾客', 'appearance': 'changed'}]),
                             ('review_context_sources', [{'source': 'new.txt', 'sha256': 'b' * 64}])):
            job = copy.deepcopy(original)
            job[field] = value
            self.assertNotEqual(q.draft_sha256(job), q.draft_sha256(original))
            self.assertEqual(q.review_status(job)['status'], 'blocked')
        self.assertEqual(q.draft_sha256(original), q.draft_sha256(dict(original, quality91_review={})))

    def test_structure_strict_without_keyword_rejection(self):
        for mutate, code in (
            (lambda j: j['segments'][0].update(duration_seconds=10), 'DURATION_INVALID'),
            (lambda j: j['segments'][0]['dialogue'].pop(), 'DIALOGUE_INVALID'),
            (lambda j: j['segments'][0]['storyboard'].pop(), 'SHOTS_INVALID'),
            (lambda j: j['segments'][1].update(location=''), 'LOCATIONS_INVALID'),
            (lambda j: j['segments'][0]['storyboard'][1].update(start_seconds=5), 'INVALID')):
            job = draft()
            mutate(job)
            with self.assertRaisesRegex(ValueError, code):
                q.review_status(bind(job))
        job = draft()
        job['segments'][1]['location'] = 'place0'
        job['segments'][0]['dialogue'][0]['text'] = '拍照角度怎么选？'
        self.assertEqual(q.review_status(bind(job))['status'], 'ready')

    def test_materials_no_padding_and_exact_fact_references(self):
        for mutate in (lambda j: j.update(selected_card_id=['card0', 'card1']),
                       lambda j: j['knowledge_cards'].pop(),
                       lambda j: j['knowledge_cards'][0].update(visible_action=''),
                       lambda j: j['knowledge_cards'][0].update(fact='虚构价格'),
                       lambda j: j['knowledge_cards'][0].update(fact_reference={'group': 'visible_details', 'index': True}),
                       lambda j: j.update(restrictions=[{'original': '禁令，没有来源'}])):
            job = draft()
            mutate(job)
            self.assertEqual(q.review_status(bind(job))['status'], 'blocked')
        job = draft()
        job['knowledge_cards'][1].update(fact=job['knowledge_cards'][0]['fact'],
                                        fact_reference=job['knowledge_cards'][0]['fact_reference'])
        self.assertEqual(q.review_status(bind(job))['status'], 'blocked')
        job = draft()
        job['quality91_review']['fact_evidence'] = job['quality91_review']['fact_evidence'][:2]
        self.assertEqual(q.review_status(job)['status'], 'blocked')

    def test_event_three_checks_and_no_invented_registration(self):
        for key in q.EVENT_CHECKS:
            job = draft('event_promo')
            job['quality91_review']['event_checks'][key]['status'] = 'fail'
            self.assertEqual(q.review_status(job)['next_action'], 'revise_once')
        job = draft('event_promo')
        job['event_profile']['action'] = 'register'
        self.assertEqual(q.review_status(bind(job))['status'], 'blocked')
        job['event_profile']['registration_source'] = 'fictional-event.txt#explicit-registration'
        self.assertEqual(q.review_status(bind(job))['status'], 'ready')

    def test_privacy_helper_mandatory_and_blocked_propagates(self):
        for response in ({'status': 'blocked', 'error': 'MISSING_MANAGED_RECEIPT'}, {}, True):
            self.helper.validate = lambda job, response=response: response
            self.assertEqual(q.review_status(draft())['error'], 'FILM_PRIVACY_REVIEW_REQUIRED')
        self.helper.validate = lambda job: {'status': 'ready', 'sampled_review': True, 'every_frame_verified': False}
        self.assertEqual(q.review_status(draft())['status'], 'ready')
        with patch.dict(sys.modules, privacy91=None):
            self.assertEqual(q.review_status(draft())['status'], 'blocked')

    def test_real_privacy_helper_typing_unknown_role_and_no_media_claim(self):
        self.helper.validate = actual_privacy91.validate
        job = draft()
        job['privacy_requirements'] = dict(version=1, rules=[dict(role='顾客', appearance='灰衣背影',
            restriction='no_identifiable_face', original='不拍顾客的脸', source_reference='owner#original')])
        result = q.review_status(bind(job))
        self.assertEqual(result['status'], 'ready')
        self.assertNotIn('source_binding_checked', result['privacy'])
        job['privacy_requirements']['rules'][0]['role'] = 'unknown-extra-role'
        self.assertEqual(q.review_status(bind(job))['status'], 'blocked')
        job['privacy_requirements']['rules'][0]['restriction'] = 'invented-expansion'
        self.assertEqual(q.review_status(bind(job))['status'], 'blocked')

    def test_v2_no_default_overlay_and_stale_plan_rejected(self):
        job = draft()
        job.update(script_rules_revision='65', story_narrative=True)
        for clip in job['segments']:
            for line in clip['dialogue']:
                line.update(kind='statement', visual='可见动作')
        job['story_plan'] = dict(version=2, concern='旧鞋是否还能穿',
            segments=[dict(duration_seconds=15, dialogue=copy.deepcopy(clip['dialogue'])) for clip in job['segments']],
            beats=[dict(type='concern', segment=1, line=1, visual='顾客拿旧鞋'),
                   dict(type='result', segment=3, line=2, visual='鞋边对齐'),
                   dict(type='action', segment=3, line=4, visual='顾客拿起鞋')])
        self.assertEqual(q.review_status(bind(job))['status'], 'ready')
        job['story_plan']['segments'][0]['dialogue'][0]['text'] = '不同计划'
        with self.assertRaisesRegex(ValueError, 'STORY_PLAN_INVALID'):
            q.review_status(bind(job))

    def test_bad_overlays_block_before_quote(self):
        job = draft()
        job['segments'][1]['product_overlays'] = [{'kind': 'closing'}]
        with self.assertRaisesRegex(ValueError, 'FILM_81_OVERLAY_INVALID: segment 2'):
            q.check_structure(job)
        with self.assertRaisesRegex(ValueError, 'FILM_CLOSING_OVERLAY_INVALID'):
            q.check_structure(dict(draft(), closing_overlay=['']))
        with self.assertRaisesRegex(ValueError, 'FILM_91_NATIVE_TIMELINE_REQUIRED'):
            q.check_structure(dict(draft(), ambience='mask.wav'))

    def test_no_forced_overlay_and_explicit_closing_preserved(self):
        job = draft()
        self.assertEqual(q.review_status(job)['status'], 'ready')
        closing = job['quality91_review']['action_evidence']['closing_lines']
        job['closing_overlay'] = closing
        self.assertEqual(q.review_status(bind(job))['status'], 'ready')
        job['closing_overlay'] = ['silent replacement']
        self.assertEqual(q.review_status(bind(job))['status'], 'blocked')

    def test_publication_five_platforms_and_no_self_proof(self):
        for platform in ('youtube', 'rednote', 'tiktok', 'instagram', 'facebook'):
            package = publication(platform)
            if platform == 'rednote':
                package['platforms'][platform]['title'] = '这双旧鞋怎么又回来了？'
                package['platforms'][platform]['body'] = '鞋底居然还留着。穿旧鞋的你会留吗？'
                package['platforms'][platform]['topics'] = ['#旧鞋主人', '#反转', '#修鞋', '#AI']
                bind_publication(package, platform)
            package['native_ai_label'] = True
            result = q.publication_preflight(package, platform)
            self.assertEqual(result['status'], 'ready_for_handoff', result)
            self.assertFalse(result['native_ai_label_verified'])
            self.assertEqual(result['native_ai_label_status'], 'pending_manual')
        package = publication()
        original = q.publication_sha256(package, 'youtube')
        package['platforms']['youtube']['quality91_publication_review']['note'] = 'not circular'
        self.assertEqual(original, q.publication_sha256(package, 'youtube'))
        package['platforms']['youtube']['title'] = 'Changed six words in this title today?'
        self.assertEqual(q.publication_preflight(package, 'youtube')['status'], 'blocked')

    def test_publication_rewrite_or_confirm_never_deletes(self):
        for mutate in (lambda p: p['platforms']['youtube'].update(body='Comment below!'),
                       lambda p: p['platforms']['youtube'].update(topics=['#one']),
                       lambda p: p.update(asset_sha256=''),
                       lambda p: p['platforms']['youtube'].update(caption='unreviewed replacement'),
                       lambda p: p['platforms']['youtube']['quality91_publication_review'].update(fact_evidence=None)):
            package = publication()
            mutate(package)
            before = copy.deepcopy(package)
            self.assertEqual(q.publication_preflight(package, 'youtube')['status'], 'blocked')
            self.assertEqual(package, before)

    def test_handoff91_blocks_before_reservation(self):
        import toolkit
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = root / 'plan.json'
            package = root / 'package.json'
            plan.write_text(json.dumps({'quality_policy_revision': '91'}), encoding='utf-8')
            data = publication()
            data['platforms']['youtube']['body'] = 'Comment below!'
            package.write_text(json.dumps(data), encoding='utf-8')
            args = ['toolkit.py', 'publication-handoff', str(root), str(plan), '--package', str(package), '--platform', 'youtube']
            output = io.StringIO()
            with patch('sys.argv', args), patch('publication_handoff.reserve', side_effect=AssertionError('no reserve')), redirect_stdout(output):
                self.assertEqual(toolkit.main(), 2)
            self.assertEqual(json.loads(output.getvalue())['status'], 'blocked')

    def test_genre_creative_record_allows_same_scene_only_in91(self):
        from creative_review import review
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
            job = draft('genre')
            job.update(project_key='synthetic-genre', creative_record=dict(
                date='2026-12-07', work_id='synthetic-only', locations=['same', 'same', 'same'],
                customer_type='guest', opening_line='旧鞋还能修吗'))
            self.assertEqual(review(root / 'job.json', job, 'test')['record_status'], 'provided')
            for field, value in (('quality_policy_revision', '90'), ('film_form', 'shop')):
                changed = dict(job, **{field: value})
                with self.assertRaisesRegex(ValueError, 'CREATIVE_RECORD_INVALID'):
                    review(root / 'job.json', changed, 'test')

    def test_actual_quote_payload_carries_form_and_first_frame_receipt(self):
        from automation import quoted_generation_args
        with self.assertRaisesRegex(ValueError, '96_REQUIRED'):
            q.generation_arguments(draft('genre'), {}, {})
        job = dict(draft('shop'), customer_intro_request='请介绍门店')
        job['privacy_requirements'] = dict(version=1, rules=[dict(role='顾客', appearance='灰衣背影',
            restriction='no_identifiable_face', original='不拍顾客的脸', source_reference='owner#1')])
        segment = dict(privacy_receipt_id='c' * 48)
        args = q.generation_arguments(job, segment, {'client_request_id': 'unchanged-request'})
        client = Mock()
        client.tool.return_value = {'generation_quote': dict(quote_only=True, creates_task=False,
            reserves_credits=False, estimated_credits=60)}
        created = quoted_generation_args(client, 'animate_image', args, {'quote_mode_supported': True})
        payload = client.tool.call_args.args[1]['quote_request']['arguments']
        self.assertEqual(payload['quality_policy_revision'], '91')
        self.assertEqual(payload['film_form'], 'shop')
        self.assertEqual(payload['privacy_receipt_id'], 'c' * 48)
        self.assertEqual(payload['privacy_requirements'], job['privacy_requirements'])
        self.assertEqual(created['film_form'], 'shop')
        self.assertEqual(created['privacy_receipt_id'], 'c' * 48)
        with self.assertRaisesRegex(ValueError, 'FIRST_FRAME_RECEIPT_REQUIRED'):
            q.generation_arguments(job, {}, {})
        client.tool.reset_mock()
        with self.assertRaisesRegex(ValueError, 'FIRST_FRAME_RECEIPT_REQUIRED'):
            quoted_generation_args(client, 'animate_image', dict(args, privacy_receipt_id=''), {'quote_mode_supported': True})
        client.tool.assert_not_called()
        self.assertEqual(q.generation_arguments({'quality_policy_revision': '90'}, {}, {'old': 1}), {'old': 1})

    def test_live_privacy_get_result_required_no_cached_boolean(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.mp4'
            source.write_bytes(b'synthetic source binding, not real media')
            from file_integrity import sha256
            requirements = dict(version=1, rules=[dict(role='顾客', appearance='灰衣背影',
                restriction='no_identifiable_face', original='不拍顾客的脸', source_reference='owner#1')])
            package = publication()
            package.update(privacy_requirements=requirements, film_run_id='a' * 32, project_key='fixture',
                source_clips=[dict(task_id='task_original', asset_id='asset_original', file=str(source), source_sha256=sha256(source))])
            report = dict(status='pass', stage='video', task_id='task_original', asset_id='asset_original',
                source_sha256=sha256(source), film_run_id='a' * 32, project_key='fixture',
                requirements_sha256=actual_privacy91.digest(requirements), expires_at=time.time() + 60,
                receipt_id='e' * 48, review_source='managed_engine', sampled_review=True, every_frame_verified=False)
            package['privacy_review_verified'] = True
            self.assertEqual(q.publication_privacy_recheck(package)['status'], 'blocked')
            read = Mock(return_value={'privacy_review': report})
            for _ in range(2):
                self.assertEqual(q.publication_privacy_recheck(package, read)['status'], 'ready')
            self.assertEqual(read.call_count, 2)
            self.assertEqual(read.call_args.args[0], {'task_id': 'task_original'})
            for field, value in (('status', 'needs_review'), ('task_id', 'task_other'),
                                  ('asset_id', 'asset_other'), ('requirements_sha256', 'f' * 64),
                                  ('source_sha256', 'f' * 64), ('expires_at', 0), ('every_frame_verified', True)):
                changed = dict(report, **{field: value})
                self.assertEqual(q.publication_privacy_recheck(package, lambda args: {'privacy_review': changed})['status'], 'blocked')
            source.write_bytes(b'changed source bytes')
            self.assertEqual(q.publication_privacy_recheck(package, read)['error'], 'FILM_PRIVACY_SOURCE_CHANGED')

    def test_handoff_live_oauth_hook_runs_before_reserve(self):
        import toolkit
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, path = root / 'plan.json', root / 'package.json'
            plan.write_text('{}', encoding='utf-8')
            package = publication()
            package['privacy_requirements'] = {'version': 1, 'rules': []}
            bind_publication(package, 'youtube')
            path.write_text(json.dumps(package), encoding='utf-8')
            args = ['toolkit.py', 'publication-handoff', str(root), str(plan), '--package', str(path), '--platform', 'youtube']
            read = Mock()
            output = io.StringIO()
            with patch('sys.argv', args), patch('quality91.publication_privacy_recheck', return_value={
                    'status': 'blocked', 'error': 'FILM_PRIVACY_AUTHENTICATED_RECHECK_REQUIRED'}) as guard, \
                    patch('publication_handoff.reserve', side_effect=AssertionError('must not reserve')), redirect_stdout(output):
                self.assertEqual(toolkit.main(oauth_get_result=read), 2)
                self.assertIs(guard.call_args.args[1], read)

    def test_film_package_preserves91_instead_of_downgrading(self):
        from toolkit import film_review
        from file_integrity import sha256
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / 'film.mp4'
            video.write_bytes(b'synthetic media binding only')
            Path(str(video) + '.film.json').write_text(json.dumps(dict(machine_check='pass',
                sha256=sha256(video), speech_status='checked')), encoding='utf-8')
            path = root / 'job.json'
            job = publication()
            job.update(out='film.mp4', project_key='fixture')
            path.write_text(json.dumps(job), encoding='utf-8')
            with patch('film_recovery.delivery_context', return_value=('synthetic-run', [])), \
                    patch('toolkit.shutil.which', return_value=None):
                result = film_review(path, existing=True)
            self.assertEqual(result['quality_policy_revision'], '91')
            self.assertEqual(result['task_sha256'], job['task_sha256'])
            self.assertIn('quality91_publication_review', result['platforms']['youtube'])
            self.assertEqual(result['platforms']['youtube']['topics'], job['platforms']['youtube']['topics'])

    def test_cli_dispatch_and_no_media_network(self):
        import toolkit
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'job.json'
            job = draft()
            job['customer_intro_request'] = '请直接介绍这家店'
            path.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')
            for command in ('film-review-context', 'film-review-template', 'film-preflight'):
                args = ['toolkit.py', command, str(path)] + (['--script-only'] if command == 'film-preflight' else [])
                output = io.StringIO()
                with patch('sys.argv', args), patch('render.preflight.film_preflight', side_effect=AssertionError('no media')), \
                        redirect_stdout(output):
                    self.assertEqual(toolkit.main(), 0)
                result = json.loads(output.getvalue())
                if command == 'film-preflight':
                    self.assertIn('quality91', result)
            package = publication()
            package['platforms']['youtube']['body'] = 'Comment below!'
            path.write_text(json.dumps(package), encoding='utf-8')
            output = io.StringIO()
            with patch('sys.argv', ['toolkit.py', 'publication-preflight', str(path), '--platform', 'youtube']), redirect_stdout(output):
                self.assertEqual(toolkit.main(), 2)

    def test_automation_gate_uses91_and_does_not_repair_bound_draft(self):
        from automation import preflight_store_script
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            job = draft()
            job['customer_intro_request'] = '请直接介绍这家店'
            before = copy.deepcopy(job)
            preflight_store_script(job, {}, root, {})
            self.assertEqual(job, before)
            self.assertTrue((root / 'quality91-preflight.json').is_file())
            job['quality91_review']['checks']['spoken_instructions']['status'] = 'fail'
            job['quality91_review']['attempt'] = 1
            preflight_store_script(job, {}, root, {})
            job['quality91_review']['checks']['factual_integrity']['status'] = 'fail'
            with self.assertRaisesRegex(RuntimeError, 'stop_quote'):
                preflight_store_script(job, {}, root, {})
            # Existing paid work remains recoverable.
            preflight_store_script(job, {}, root, {'task_1': 'task_existing'})


if __name__ == '__main__':
    unittest.main()
