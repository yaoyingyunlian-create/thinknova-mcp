import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from film_direct import generate, collect, Production


class DirectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = Mock(project='shop', directory=Path(tmp.name))
        self.request = dict(tool='generate_video',arguments=dict(client_request_id='test',ratio='9:16',duration_seconds=10))
        self.quote = dict(available_credits=100,daily_used_or_reserved=100,daily_limit=200,
            generation_quote=dict(quote_id='1'*48,quote_only=True,creates_task=False,reserves_credits=False,
                specification=dict(duration_seconds=10,ratio='9:16'),estimated_credits=60))
        self.task = dict(task_id='task_111111111111',status='queued')

    def test_plain_continuation_quote_and_replay(self):
        run = 'd'*32
        self.client.key.exists.return_value = True
        args = dict(self.request['arguments'],film_segment_number=2,film_segment_count=4,film_run_id=run)
        req = dict(tool='animate_image',arguments=args)
        row = dict(task_id='task_previous',segment=1,segment_count=4,status='succeeded')
        history = dict(recovery=dict(run_id=run,project_key='shop',tasks=[row]))
        tail = dict(status='ready',asset_id='asset_tail_first',source_task='task_previous',
                    film_run_id=run,source_segment=1,ordinary_count=4,project_key='shop')
        self.quote['generation_quote']['applied_reference_asset_ids'] = [tail['asset_id']]
        missing = dict(status='not_found')
        self.client.call.side_effect = [missing,history,dict(film_tail=tail),self.quote]
        self.assertEqual(generate(self.client,req,0,False)['tail_asset_id'],tail['asset_id'])
        self.assertNotIn('reference_asset_ids',args)
        history['recovery']['tasks'].append(dict(row,task_id='task_second'))
        self.client.call.side_effect = [missing,history]
        with self.assertRaisesRegex(RuntimeError,'FILM_PREVIOUS_TASK_REQUIRED'):
            generate(self.client,req,60,True)
        req.update(previous_task_id='task_previous',previous_client_request_id='old')
        self.client.call.side_effect = [missing,dict(film_tail=tail),self.quote,self.task]
        self.assertEqual(generate(self.client,req,60,True)['task_id'],self.task['task_id'])
        self.assertEqual(self.client.call.call_args_list[-3].args[1]['tail_context']['client_request_id'],'old')
        self.assertEqual(generate(self.client,req,60,True)['task_id'],self.task['task_id'])
        self.assertEqual(sum(c.args[0]=='animate_image' for c in self.client.call.call_args_list),1)

    def test_plain_original_request_recovers_before_billing(self):
        self.client.key.exists.return_value = True
        self.request['arguments'].update(film_segment_number=1,film_segment_count=4,film_run_id='c'*32)
        self.client.call.return_value = dict(self.task,status='succeeded')
        self.assertTrue(generate(self.client,self.request,60,True)['recovered'])
        self.client.call.assert_called_once_with('get_task',dict(client_request_id='test'))

    def test_original_one_of_three_without_local_binding(self):
        client = self.routed()
        client._direct.return_value = dict(self.task,status='succeeded')
        run = 'b'*32
        self.request['arguments'].update(film_segment_number=1,film_segment_count=3,film_run_id=run)
        from film_direct import run as direct_run
        from types import SimpleNamespace
        request = self.client.directory/'first.json'
        request.write_text(json.dumps(self.request),encoding='utf-8')
        options = SimpleNamespace(job=None,task=None,request=request,wait=0,limit=None,execute=False,
                                  folder=self.client.directory)
        original = dict(self.task,status='succeeded')
        video = dict(asset_id='asset_original',type='video',download_url='fixture')
        self.host.call.side_effect = [original,dict(original,assets=[video],film_tail=dict(status='ready'))]
        with patch('film_direct.auto_bind'), patch.object(client,'bind',return_value={}) as bind, \
                patch('film_direct.download',side_effect=lambda url,path,**k: path.write_bytes(b'fixture')):
            self.assertEqual(direct_run(options,client)['asset_id'],'asset_original')
        bind.assert_called_once_with(0)
        client._direct.assert_called_once_with('get_task',dict(client_request_id='test'))
        self.assertEqual([c.args[0] for c in self.host.call.call_args_list],['get_task','get_result'])
        self.assertEqual(self.host.call.call_args.args[1]['tail_context'],dict(client_request_id='test',
                         project_key='shop',film_run_id=run,film_segment_number=1,film_segment_count=3))

    def test_conflicting_original_never_requotes(self):
        self.request['arguments'].update(film_segment_number=1,film_segment_count=3,film_run_id='b'*32)
        for prior in (dict(self.task,film_run_id='a'*32),dict(self.task,project_key='other'),
                      dict(status='not_found',task_id='invalid')):
            self.client.call.reset_mock()
            self.client.call.return_value = prior
            with self.assertRaisesRegex(RuntimeError,'FILM_REQUEST_UNCERTAIN'):
                generate(self.client,self.request,60,True)
            self.client.call.assert_called_once_with('get_task',dict(client_request_id='test'))

    def test_continuation_keeps_explicit_anchor_and_run(self):
        run = 'b'*32
        args = dict(self.request['arguments'],film_segment_number=2,film_segment_count=3,film_run_id=run,
                    continuity_asset_id='asset_cast',reference_asset_ids=['asset_cast'])
        req = dict(tool='animate_image',arguments=args,previous_task_id='task_first',previous_client_request_id='first')
        tail = dict(status='ready',asset_id='asset_tail_one',source_task='task_first',film_run_id=run,
                    project_key='shop',source_segment=1,ordinary_count=3)
        applied = ['asset_tail_one','asset_cast']
        self.quote['generation_quote']['applied_reference_asset_ids'] = applied
        for change in (dict(film_run_id='a'*32),dict(source_segment=True),{}):
            self.client.call.side_effect = [dict(status='not_found'),dict(film_tail=dict(tail,**change)),self.quote]
            if change:
                with self.assertRaisesRegex(ValueError,'FILM_TAIL_SCOPE_MISMATCH'):
                    generate(self.client,req,None,False)
                continue
            generate(self.client,req,None,False)
            self.assertEqual(self.client.call.call_args_list[-2].args[1]['tail_context']['film_run_id'],run)
            quoted = self.client.call.call_args.args[1]['quote_request']['arguments']
            self.assertEqual(quoted,dict(args,project_key='shop',reference_asset_ids=applied))

    def test_continuity_block_preserves_only_server_fields(self):
        client = self.routed()
        self.host.call.return_value = dict(isError=True,structuredContent=dict(
            reason_code='MCP_STORE_CONTINUITY_REQUIRED',missing_fields=['authorized_asset_ids','private']))
        with self.assertRaisesRegex(RuntimeError,'MCP_STORE_CONTINUITY_REQUIRED') as error:
            client.call('get_balance',{})
        self.assertEqual(error.exception.missing_fields,['authorized_asset_ids'])
        client._direct.assert_not_called()

    def test_direct_continuity_error_is_blocked_without_retry(self):
        import io
        from film_direct import main
        code = 'MCP_STORE_CONTINUITY_REQUIRED'
        reply = dict(isError=True,structuredContent=dict(reason_code=code,
                     missing_fields=['film_run_id','continuity_asset_id'],message='private'))
        with patch('film_direct.Path.home',return_value=self.client.directory), \
                patch('film_direct.secure_state.load',return_value=dict(secret='fixture')), \
                patch('urllib.request.build_opener') as http, patch('film_direct.emit') as out:
            client = self.routed()
            del client._direct
            client.key.touch()
            http.return_value.open.return_value = io.BytesIO(json.dumps(reply).encode())
            with patch('film_direct.Production',return_value=client):
                self.assertEqual(main(['--project-key','shop']),2)
            http.return_value.open.assert_called_once()
            out.assert_called_once_with(dict(status='blocked',error=code,
                                        missing_fields=['film_run_id','continuity_asset_id']))

    def test_payment_gate_runs_only_on_new_orders(self):
        gate = Mock(side_effect=ValueError('FILM_FIRST_SEGMENT_REVIEW_REQUIRED'))
        self.client.call.return_value = self.quote
        generate(self.client,self.request,None,False,before_video=gate)
        gate.assert_not_called()
        with self.assertRaisesRegex(ValueError,'FIRST_SEGMENT_REVIEW_REQUIRED'):
            generate(self.client,self.request,60,True,before_video=gate)
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list], ['get_balance','get_balance'])
        self.assertFalse(list(self.client.directory.glob('*.json')))
        self.client.call.side_effect = [self.quote,self.task]
        generate(self.client,self.request,60,True,before_video=lambda: None)
        self.assertEqual(generate(self.client,self.request,60,True,before_video=gate)['task_id'], self.task['task_id'])
        gate.assert_called_once()

    def test_daily_usage_does_not_override_account_cap(self):
        def row(s,r=0):
            return dict(settled_credits=s,reserved_credits=r,used_or_reserved=s+r)
        usage = dict(status='ready', project_key='shop', account=row(286,4),
                     current_project=row(216), other_projects=row(70), unattributed=row(0,4))
        self.quote.update(daily_used_or_reserved=290,daily_limit=300,daily_usage=usage)
        self.client.call.return_value = self.quote
        result = generate(self.client,self.request,None,False)
        self.assertEqual(result['daily_usage'],usage)
        with self.assertRaisesRegex(RuntimeError, 'FILM_BUDGET_INSUFFICIENT'):
            generate(self.client,self.request,60,True)
        self.assertTrue(all(c.args[0]=='get_balance' for c in self.client.call.call_args_list))

    def test_old_or_mismatched_usage_is_unknown(self):
        from film_direct import project_usage
        self.assertEqual(project_usage(self.quote,'shop')['status'],'unavailable')
        self.quote.update(daily_usage=dict(project_key='other',status='ready'))
        self.assertEqual(project_usage(self.quote,'shop'),dict(status='unavailable',project_key='shop'))
        row = dict(settled_credits=100,reserved_credits=0,used_or_reserved=100)
        self.quote.update(daily_usage=dict(project_key='shop',status='ready',account=row,current_project=row,
                                           other_projects=row,unattributed=row))
        self.assertEqual(project_usage(self.quote,'shop')['status'],'unreconciled')

    def test_quote_only(self):
        self.client.call.return_value = self.quote
        self.assertFalse(generate(self.client,self.request,None,False)['creates_task'])
        self.assertEqual(self.client.call.call_count,1)
        self.assertEqual(self.client.call.call_args.args[0],'get_balance')

    def test_recovery(self):
        self.client.call.side_effect = [self.quote, TimeoutError(), self.task]
        with self.assertRaises(TimeoutError):
            generate(self.client,self.request,60,True)
        for _ in range(2):
            self.assertEqual(generate(self.client,self.request,60,True)['task_id'],self.task['task_id'])
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list],['get_balance','generate_video','get_task'])
        self.assertEqual(self.client.call.call_args_list[1].args[1],dict(quote_id='1'*48,client_request_id='test',max_credits=60))
        self.request['arguments']['prompt']='changed'
        with self.assertRaisesRegex(ValueError,'REQUEST_CHANGED'):
            generate(self.client,self.request,60,True)

    def test_budget_spec_and_scope(self):
        self.client.call.return_value=self.quote
        with self.assertRaisesRegex(RuntimeError,'BUDGET'):
            generate(self.client,self.request,59,True)
        self.quote['daily_limit']=159
        with self.assertRaisesRegex(RuntimeError,'BUDGET'):
            generate(self.client,self.request,60,True)
        self.quote['generation_quote']['specification']['duration_seconds']=5
        with self.assertRaisesRegex(RuntimeError,'DURATION'):
            generate(self.client,self.request,60,True)
        self.request['arguments']['project_key']='other'
        with self.assertRaisesRegex(ValueError,'PROJECT'):
            generate(self.client,self.request,60,True)
        self.assertTrue(all(c.args[0]=='get_balance' for c in self.client.call.call_args_list))

    def test_retrieve(self):
        task=self.task['task_id']
        self.client.call.return_value=self.task
        self.assertEqual(collect(self.client,task,0,self.client.directory)['status'],'queued')
        self.client.call.return_value=dict(self.task,status='succeeded',assets=[dict(type='video',asset_id='asset_123',download_url='private')])
        with patch('film_direct.download', side_effect=lambda url,path,**kw:path.write_bytes(b'test')) as download:
            item=collect(self.client,task,0,self.client.directory)
            download.assert_called_once()
            self.assertNotIn('private',json.dumps(item))
            self.assertEqual(item['task_id'],task)

    def test_old_auxiliary_review_does_not_retry_or_overwrite_receipt(self):
        task = self.task['task_id']
        review = dict(status='needs_review', code='FILM_REVIEW_ENGINE_NOT_CONFIGURED', task_id=task)
        self.client.call.return_value = dict(self.task, status='succeeded', shot_review=review,
            assets=[dict(type='video', asset_id='asset_123', download_url='private')])
        with patch('film_direct.download', side_effect=lambda url,path,**kw:path.write_bytes(b'test')):
            item = collect(self.client, task, 0, self.client.directory)
        self.assertEqual(item['shot_review'], review)
        self.assertFalse(item['shot_review_advice']['blocks_assembly'])
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list], ['get_task', 'get_result'])

    def test_render_preserves_reviewed_draft(self):
        from film_direct import attach, run
        from types import SimpleNamespace
        base = self.client.directory
        job = base/'draft.json'
        original = json.dumps(dict(project_key='shop',segments=[{},{}])).encode()
        job.write_bytes(original)
        a = SimpleNamespace(job=job,segment=1,execute=True,limit=None,task=None)
        with patch('film_direct.local') as render:
            for segment in [1,2]:
                a.segment = segment
                result = attach(a,original,dict(type='video',file=str(base/f'{segment}.mp4'),
                    asset_id=f'asset_{segment}',task_id=f'task_{segment}'))
                self.assertEqual(job.read_bytes(),original)
                self.assertEqual(run(a,self.client)['status'],'reuse_local')
            render.assert_called_once_with('film',Path(result['edit_job']))
            self.client.call.assert_not_called()
            self.assertEqual(len(json.loads(Path(result['edit_job']).read_text())['clips']),2)

    @unittest.skipUnless(__import__('os').name=='nt','Windows DPAPI')
    def test_managed_workspace_no_native_tools(self):
        from film_direct import main
        from contextlib import chdir
        import io
        home = self.client.directory
        (home/'.thinknova-toolkit.json').write_text('{}')
        request = home/'input.json'
        request.write_text(json.dumps(self.request))
        cmd = ['--project-key','shop','--max-credits','60','--execute','--request',str(request),'--wait','0']
        with chdir(home), patch.object(Path,'home',return_value=home), patch('film_direct.emit') as emit, \
                patch('urllib.request.build_opener') as http:
            self.assertEqual(main(cmd),2)
            binding = emit.call_args.args[0]
            self.assertEqual(binding['tool'],'bind_film_production')
            self.assertNotIn('mfp_',json.dumps(binding))
            self.assertNotIn(b'mfp_',Production('shop').key.read_bytes())
            http.assert_not_called()
            calls=[]
            replies=iter([self.quote,self.task,self.task])
            def response(req,timeout):
                calls.append(json.loads(req.data)['name'])
                self.assertEqual(req.full_url.split('/')[-1],'film-production')
                if json.loads(req.data)['name'] == 'get_balance':
                    self.assertEqual(json.loads(req.data)['arguments']['project_key'],'shop')
                from film_direct import digest
                self.assertEqual(digest(req.get_header('Authorization')[7:].encode()),
                                 binding['arguments']['production_challenge'])
                return io.BytesIO(json.dumps(dict(structuredContent=next(replies))).encode())
            http.return_value.open.side_effect=response
            self.assertEqual(main(cmd),0)
            self.assertEqual(calls,['get_balance','generate_video','get_task'])
            self.assertEqual(emit.call_args.args[0]['status'],'queued')

    def routed(self, executing=False):
        root = self.client.directory
        (root/'.thinknova-toolkit.json').write_text('{}')
        with patch.object(Path,'cwd',return_value=root), patch.object(Path,'home',return_value=root):
            self.host = Mock()
            client = Production('shop',self.host,executing=executing)
        client._direct = Mock()
        return client

    def test_stripped_legacy_context_retries_only_result(self):
        client = self.routed()
        client.key.touch()
        query = dict(task_id=self.task['task_id'],include_film_tail=True,tail_context=dict(client_request_id='original'))
        self.host.call.return_value = dict(self.task,status='succeeded',film_tail=dict(reason_code='MCP_FILM_TAIL_CONTEXT_REQUIRED'))
        client._direct.return_value = dict(self.task,status='succeeded',film_tail=dict(status='ready'))
        self.assertEqual(client.call('get_result',query)['film_tail']['status'],'ready')
        client._direct.assert_called_once_with('get_result',query)

    def test_collect_extracts_only_nonfinal_tail(self):
        task = self.task['task_id']
        video = dict(task_id=task,status='succeeded',assets=[dict(asset_id='asset_test',type='video',download_url='fixture')])
        context = dict(film_segment_number=1,film_segment_count=4,film_run_id='c'*32,client_request_id='original')
        self.client.call.side_effect = [video,dict(video,film_tail=dict(status='ready')),video,video]
        with patch('film_direct.download',side_effect=lambda url,path,**k: path.write_bytes(b'local fixture')) as fetch:
            result = collect(self.client,task,0,self.client.directory,context)
            self.assertEqual(result['film_tail']['status'],'ready')
            self.assertEqual(self.client.call.call_args.args[1]['tail_context'],context)
            collect(self.client,task,0,self.client.directory,dict(context,film_segment_number=4))
            self.assertEqual(self.client.call.call_args.args[1],dict(task_id=task))
            fetch.assert_called_once()

    def test_native_without_local_binding(self):
        client = self.routed()
        self.host.call.return_value = dict(structuredContent=self.quote)
        with patch('film_direct.secure_state.load',side_effect=AssertionError('no local lookup')):
            self.assertEqual(client.call('get_balance',{})['available_credits'],100)
            self.assertEqual(generate(client,self.request,None,False)['estimated_credits'],60)
        self.assertFalse(client.key.exists())
        client._direct.assert_not_called()

    def test_native_auth_refresh_then_success(self):
        client = self.routed()
        self.host.call.side_effect = [dict(isError=True,structuredContent=dict(reason_code='MCP_AUTH_REQUIRED')),
                                      dict(project_key='shop',rules={})]
        client.call('get_content_rules',dict(project_key='shop'))
        self.host.refresh_if_needed.assert_called_once()
        client._direct.assert_not_called()

    def test_direct_on_connector_outage_only_until_next_invocation(self):
        client = self.routed()
        client.key.touch()
        def unavailable(name,args):
            args.clear()
            raise RuntimeError('CONNECTOR_PROXY_500')
        self.host.call.side_effect = unavailable
        client._direct.return_value = self.quote
        for _ in range(2):
            client.call('get_balance',{})
        self.host.call.assert_called_once()
        client._direct.assert_called_with('get_balance',dict(project_key='shop'))
        self.assertEqual(client._direct.call_count,2)

    def test_business_error_and_wrong_project_never_switch(self):
        client = self.routed()
        self.host.call.return_value = dict(isError=True,structuredContent=dict(reason_code='MCP_PROJECT_NOT_FOUND'))
        with self.assertRaisesRegex(RuntimeError,'MCP_PROJECT_NOT_FOUND'):
            client.call('get_content_rules',dict(project_key='shop'))
        self.host.call.return_value = dict(rules={},project_key='other')
        with self.assertRaisesRegex(ValueError,'PROJECT_MISMATCH'):
            client.call('get_content_rules',dict(project_key='shop'))
        with self.assertRaisesRegex(ValueError,'PROJECT_MISMATCH'):
            client.call('get_balance',dict(quote_request=dict(arguments=dict(project_key='other'))))
        client._direct.assert_not_called()

    def test_uncertain_paid_order_only_looked_up_by_original_id(self):
        client = self.routed(executing=True)
        client.key.touch()
        client._direct.side_effect = [self.quote, TimeoutError(), self.task]
        with self.assertRaises(TimeoutError):
            generate(client,self.request,60,True)
        self.assertEqual(generate(client,self.request,60,True)['task_id'],self.task['task_id'])
        self.assertEqual([c.args[0] for c in client._direct.call_args_list],
                         ['get_balance','generate_video','get_task'])
        client._direct.assert_called_with('get_task',dict(client_request_id='test'))
        self.host.call.assert_not_called()

    def test_missing_native_tool_auto_binds_only_read_scope(self):
        client = self.routed()
        self.host.call.side_effect = [dict(error=dict(code=-32601)),dict(
            production_bound=True,project_key='shop',max_credits=0)]
        client._direct.return_value = self.task
        with patch('film_direct.secure_state.save'), patch('film_direct.secure_state.load',return_value=dict(secret='test')):
            self.assertEqual(client.call('get_task',dict(task_id=self.task['task_id'])),self.task)
        self.assertEqual(self.host.call.call_args.args[0],'bind_film_production')
        self.assertEqual(self.host.call.call_args.args[1]['max_credits'],0)

    def test_current_oauth_refresh_and_binding(self):
        from film_direct import main
        host = Mock()
        challenge=dict(status='bind_via_current_oauth',arguments=dict(project_key='shop',max_credits=60,
                       production_challenge='f'*64))
        host.call.side_effect=[RuntimeError('HTTP_401'),dict(structuredContent=dict(
            project_key='shop',max_credits=60,production_bound=True))]
        with patch('film_direct.Production'), patch('film_direct.run',side_effect=[challenge,self.quote]), \
                patch('film_direct.emit') as out:
            self.assertEqual(main(['--project-key','shop','--max-credits','60'],host=host),0)
            host.refresh_if_needed.assert_called_once()
            out.assert_called_once_with(self.quote)
            self.assertEqual(host.call.call_count,2)
            self.assertEqual(host.call.call_args.args,('bind_film_production',challenge['arguments']))
