import json
import tempfile
import unittest
from pathlib import Path
from film_writing import advance, check_ready
from quality91 import preflight
from test_quality91 import draft, bind


class WritingFlowTests(unittest.TestCase):
    def test_event_draw_and_delivery_history(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'.thinknova-toolkit.json').write_text('{}', encoding='utf-8')
            path = root/'job.json'
            job = draft('event_promo')
            job.update(project_key='arena', writing_sources=['event.txt'],
                       topic_hook_check=dict(used=False, source='weekly topics', reason='none current'),
                       writing_candidates=[dict(grid=i,audience='观众',scene=str(i),pain='紧张',
                                                opening_image=str(i),reason='赛场可见') for i in (1,2,3)])
            for card in job['knowledge_cards']:
                card['pain']='紧张'
            ledger = root/'.thinknova'/'creative-review'/(hashlib.sha256(b'arena').hexdigest()+'.json')
            ledger.parent.mkdir(parents=True)
            ledger.write_text(json.dumps({'history':[dict(card_id='card0', grid=1, scene='1',
                                  opening_image='1', opening_type='现场对决', story_structure='甲')]}),encoding='utf-8')
            path.write_text(json.dumps(job),encoding='utf-8')
            for n in (1,2,3):
                result = advance(path,n)
            self.assertEqual(result['selected_card_id'],'card1')
            self.assertEqual(result['choice']['grid'],2)
            self.assertEqual(result['structure'],'乙')
            self.assertNotEqual(result['opening_type'],'现场对决')
            self.assertEqual(result,advance(path,None))
            job=json.loads(path.read_text(encoding='utf-8'))
            job['writing_story']=dict(synopsis='赛前到当天',absurd_element='怪兽')
            path.write_text(json.dumps(job),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'events use none'):
                advance(path,4)

    def test_guided_resume_quote_and_invalidations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'job.json'
            job = draft('genre')
            job.update(project_key='fixture', writing_sources=['menu.txt'], topic_hook_check={
                       'source':'local topics file', 'used':False, 'reason':'no current hook'},
                       writing_story={'synopsis':'Customer saves the shoe', 'absurd_element':'shoe detective'},
                       writing_candidates=[dict(grid=i, audience='客人', scene='路上', pain='开胶',
                                                opening_image='掉鞋', reason='能看见') for i in (1,2,3)])
            for c in job['knowledge_cards']:
                c['pain']='开胶'
            path.write_text(json.dumps(job), encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED'):
                advance(path,2)
            for n in range(1,6):
                self.assertEqual(advance(path,n)['completed'],n)
            job=json.loads(path.read_text(encoding='utf-8'))
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED: 6'):
                preflight(job)
            path.write_text(json.dumps(bind(job)),encoding='utf-8')
            self.assertEqual(advance(path,6)['completed'],6)
            job=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(preflight(job)['status'],'ready')
            job['writing_candidates'][0]['scene']='changed'
            with self.assertRaisesRegex(ValueError,'STEP_REQUIRED: 3'):
                check_ready(job)
