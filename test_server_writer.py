"""No live connections, approvals or billing."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import film_writing as w
import server_writer as writer
import test_film_idea96
import toolkit


class ServerWriterTests(unittest.TestCase):
    def setUp(self):
        fixture = test_film_idea96.Idea96Tests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.path = fixture.path
        self.job = fixture.job
        self.clips = self.job.pop('segments')
        for c in self.clips:
            c.update(scene_scope='store',task_id='unexpected')
        for k in ('writing_story','reversals','film_idea'):
            self.job.pop(k,None)
        fixture.save(self.job)
        w.advance(self.path,1)
        self.host = Mock()
        self.host.call.side_effect = self.respond
        root=self.path.parent.resolve()
        (root/'.thinknova-toolkit.json').write_text('{}',encoding='utf8')
        for method in ('cwd','home'):
            m=patch.object(Path,method,return_value=root)
            m.start()
            self.addCleanup(m.stop)

    def respond(self,name,args):
        self.assertEqual(name,'write_film_script')
        return dict(structuredContent=dict(status='draft',project_key=args['project_key'],
            film_run_id=args['film_run_id'],brief_sha256=writer.digest(args['brief_json']),
            creates_task=False,reserves_credits=False,segments=self.clips,topic='谁的电话',
            beats=dict(problem=1,choice=3,result=5),audience='忙人',pain='手机一直响',synopsis='关机后师傅的手机响了',
            approved=True,max_credits=999,quality91_review={'status':'pass'}))

    def cli(self,*args):
        out=io.StringIO()
        with patch('sys.argv',['toolkit.py','film-writing',str(self.path),*args]), contextlib.redirect_stdout(out):
            code=toolkit.main(oauth_host=self.host)
        self.assertEqual(code,0,out.getvalue())
        return json.loads(out.getvalue())

    def test_batch_returns_native_request_before_topic_validation(self):
        result=w.batch_check(self.path)
        self.assertEqual(result['next_action'], 'write_film_script')
        self.assertEqual(result['completed'],2)
        self.assertFalse(result['reserves_credits'])
        self.assertEqual(self.cli('--batch')['completed'],5)

    def test_native_batch_to_step_five(self):
        result=self.cli('--batch')
        self.assertEqual(result['completed'],5)
        self.assertEqual(result['server_writer']['status'],'draft')
        job=w.read(self.path)
        self.assertEqual(job['server_script']['beats']['result'],5)
        self.assertNotIn('quality91_review',job)
        self.assertNotIn('max_credits',job)
        self.assertNotIn('task_id',job['segments'][0])
        self.assertEqual(job['segments'][0]['dialogue'],self.clips[0]['dialogue'])
        self.assertEqual(job['segments'][0]['storyboard'],self.clips[0]['storyboard'])
        self.assertEqual(job['writing_choice']['pain'],'手机一直响')
        args=self.host.call.call_args.args[1]
        self.assertNotIn('asset_',args['brief_json'])
        self.assertNotIn('说明.md',args['brief_json'])
        self.assertEqual(json.loads(args['brief_json'])['fact'],'师傅轻按头部')
        self.cli('--batch')
        self.host.call.assert_called_once()

    def test_offline_unchanged_then_use_existing_bound_response(self):
        w.advance(self.path,2)
        original=self.path.read_bytes()
        result=writer.prepare(self.path)
        self.assertEqual(result['tool'],'write_film_script')
        reply=self.respond(result['tool'],result['arguments'])
        dest=self.path.parent/'reply.json'
        def send():
            dest.write_text(json.dumps(reply),encoding='utf8')
            return self.cli('--writer-response',str(dest))['status']
        reply['structuredContent']['film_run_id']='wrong'
        self.assertEqual(send(),'local_fallback')
        self.assertEqual(original,self.path.read_bytes())
        reply['structuredContent']['film_run_id']=result['arguments']['film_run_id']
        self.assertEqual(send(),'draft')
        self.assertEqual(send(),'keep_original')
        self.host.call.assert_not_called()

    def test_existing_review_paid_and_paused_never_dispatched(self):
        w.advance(self.path,2)
        j=w.read(self.path)
        for flag,value in [('quote_id','old'),('task_no','task_123456abcdef'),('paused',True),
                           ('quality91_review',{'attempt':1}),('segments',self.clips),('server_writer',False)]:
            original=json.dumps(dict(j,**{flag:value})).encode()
            self.path.write_bytes(original)
            self.assertEqual(writer.prepare(self.path,self.host)['status'],'keep_original')
            self.assertEqual(self.path.read_bytes(),original)
        self.host.call.assert_not_called()

    def test_old_connector_and_concurrent_edit(self):
        w.advance(self.path,2)
        before=self.path.read_bytes()
        self.host.call.side_effect=TimeoutError()
        with patch('film_direct.Production._direct',side_effect=TimeoutError()),patch('film_direct.auto_bind'):
            self.assertFalse(writer.prepare(self.path,self.host)['blocks_quote'])
        self.assertEqual(before,self.path.read_bytes())
        def update(name,args):
            self.path.write_bytes(before+b' ')
            j=w.read(self.path)
            j['paused']=True
            self.path.write_text(json.dumps(j),encoding='utf8')
            return self.respond(name,args)
        self.host.call.side_effect=update
        self.assertEqual(writer.prepare(self.path,self.host)['status'],'keep_original')
        self.assertTrue(w.read(self.path)['paused'])

    def test_events_keep_format_and_licensed_music(self):
        from test_quality91 import draft
        from test_music_brand import fixture
        for silent in (False,True):
            job=fixture(self.path.parent) if silent else draft('event_promo')
            self.clips=job.pop('segments')
            for clip in self.clips:
                clip.update(appearing_cast=['顾客','师傅'], scene_scope='offsite')
                clip.setdefault('dialogue',[])
            turns=job.pop('reversals')
            job.pop('quality91_review')
            job.update(project_key='arena', writing_sources=['event.txt'],
                       topic_hook_check=dict(used=False, source='weekly topics', reason='none current'),
                       writing_candidates=[dict(grid=i,audience='观众',scene=str(i),pain='紧张',
                                                opening_image=str(i),reason='赛场可见') for i in (1,2,3)])
            for card in job['knowledge_cards']:
                card['pain']='紧张'
            self.path=self.path.parent/('event'+str(silent)+'.json')
            self.path.write_text(json.dumps(job),encoding='utf8')
            for n in (1,2): w.advance(self.path,n)
            def reply(name,args):
                response=self.respond(name,args)
                response['structuredContent']['reversals']=turns
                return response
            self.host.call.side_effect=reply
            self.assertEqual(self.cli('--complete','3')['server_writer']['status'],'draft')
            self.assertEqual(self.cli('--batch')['completed'],5)
            result=w.read(self.path)
            if silent:
                self.assertEqual(result['music_license'],job['music_license'])
                self.assertFalse(any(c['dialogue'] for c in result['segments']))
            else:
                self.assertEqual(result['reversals'],turns)

    def test_fiction_one_place_and_no_store_close(self):
        self.path=self.path.parent/'new.json'
        self.path.write_text(json.dumps(dict(project_key='fiction',project_purpose='fiction',
            speech_language='zh',story_seed='师傅也要休息')),encoding='utf8')
        self.assertEqual(self.cli()['status'],'draft')
        job=w.read(self.path)
        self.assertEqual(len(job['clips']),3)
        self.assertNotIn('shop_profile',job)
        self.assertEqual(w.fiction_script(job)['project_purpose'],'fiction')
        self.assertEqual(self.cli()['status'],'fiction')
        self.host.call.assert_called_once()
