"""Pending isolated regression suite. All turns, choices and owners are synthetic.

No real Codex process, desktop window or user question is required by these tests.
"""
import unittest
from unittest.mock import patch
import test_workspace as tw
from question_codec import extract_questions,parse_replies,render_reply,question_key
from questions import Questions
from watch_mobile import alerts_payload
from native_bridge import BridgeFault,visible
from inbox import final_stamp

def user(text):
    return dict(type='userMessage',id=tw.uid(),content=[dict(type='text',text=text)])

def prompt(call='call_synthetic'):
    return dict(type='agentMessage',id=call,phase='final_answer',delivery='async',
      text='synthetic question',completedAtMs=120000,
      questions=[dict(title='哪一种格式？',options=['甲','乙']),dict(title='另附说明？',options=None)])

def reply(item,answers):
    return user(render_reply(item['id'],extract_questions(item),answers))

class Codec(unittest.TestCase):
    def test_keys_and_multiline_free_text(self):
        q=prompt()
        self.assertEqual(question_key(q['id'],0),'["request_user_input_async","call_synthetic",0]')
        r=reply(q,{0:'乙',1:'line 1\nline 2'})
        self.assertEqual(parse_replies(r)[1],(q['id'],1,'另附说明？','line 1\nline 2'))
    def test_not_general_text_or_system_approvals(self):
        self.assertFalse(parse_replies(user('甲')))
        q=prompt()
        self.assertFalse(extract_questions(dict(q,delivery=None)))
        self.assertFalse(extract_questions(dict(q,type='requestApproval')))
        self.assertFalse(extract_questions(dict(q,type='toolRequestUserInput')))
        self.assertFalse(extract_questions(dict(q,questions=[dict(title='x',options=[2])])))
        r=reply(q,{0:'甲'})
        self.assertFalse(parse_replies(user('Example: '+r['content'][0]['text'])))
        self.assertFalse(parse_replies(dict(r,type='agentMessage')))
    def test_hidden_envelope_does_not_duplicate_final(self):
        q=prompt()
        row=dict(id=tw.uid(),status='completed',completedAt=200,items=[user('demo'),q,reply(q,{0:'甲'})])
        self.assertIsNone(final_stamp(row))
        self.assertEqual([x['role'] for x in visible(row)['messages']],['user'])
    def test_invalid_index_or_tag_rejected(self):
        q=prompt();body=reply(q,{0:'甲'})['content'][0]['text']
        self.assertFalse(parse_replies(user(body.replace('request_user_input_async','other'))))
        self.assertFalse(parse_replies(user(body.replace(',0]',',false]'))))

class MobileQuestions(unittest.IsolatedAsyncioTestCase):
    asyncTearDown=tw.Workspace.asyncTearDown
    post=tw.Workspace.post
    async def asyncSetUp(self):
        await tw.Workspace.asyncSetUp(self)
        self.turn=tw.uid()
        self.ask=prompt();self.items=[user('synthetic'),self.ask]
        self.raw_calls=[];self.actions=[];self.loaded=True;self.ended=False;self.unsupported=False;self.timeout=False
        self.rpc.rows[0]['status']=dict(type='active',activeFlags=[])
        original=self.rpc.rpc
        def mock(op,p):
            if op=='thread/turns/list':
                row=dict(id=self.turn,startedAt=100,status='completed' if self.ended else 'interrupted',
                         completedAt=199 if self.ended else None)
                row['items']=self.items[:] if p.get('itemsView')=='full' else [self.items[0]]
                return dict(data=[row])
            if op=='thread/items/list':
                self.raw_calls.append(dict(p))
                if self.unsupported:raise BridgeFault('ITEMS_UNSUPPORTED')
                rows=list(self.items);cur=p.get('cursor')
                if p.get('sortDirection')=='desc':rows.reverse()
                if isinstance(cur,dict):
                    i=next((i for i,r in enumerate(rows) if r['id']==cur.get('itemId')),None)
                    if i is None:raise BridgeFault('REJECTED')
                    rows=rows[i+1:]
                elif cur:rows=rows[int(cur):]
                count=p['limit']
                return dict(data=[dict(item=x,turnId=self.turn) for x in rows[:count]],
                    nextCursor=str((int(cur) if isinstance(cur,str) else 0)+count) if len(rows)>count else None)
            if op=='thread/items/read':
                return dict(data=[dict(turnId=self.turn,item=r) for r in self.items if r['id'] in p['itemIds']])
            if op=='thread/loaded/list':return dict(data=[self.tid] if self.loaded else [])
            if op=='turn/steer':
                self.actions.append(p)
                if self.timeout:raise BridgeFault('TIMEOUT')
                return {'turnId':self.turn}
            if op in ('thread/resume','turn/start','thread/queue/start','thread/inject_items'):
                raise AssertionError('question flow must not acquire or restart a conversation')
            return original(op,p)
        self.rpc.rpc=mock
        self.track=self.desktop.questions
        # No test may ever invoke the installed UI Automation client.
        self.relay=patch.object(self.track.bridge,'answer',side_effect=AssertionError('unexpected native relay'))
        self.relay.start();self.addCleanup(self.relay.stop)
    def due(self):
        self.track.index[(self.tid,self.turn)].next_read=0
        self.desktop.cache.clear()
    async def view(self):
        return await self.post('questions',id=self.tid,turn=self.turn)
    async def payload(self):
        data=await self.view();q=data['groups'][0]
        return dict(id=self.tid,turn=self.turn,key=q['key'],revision=q['revision'],request=tw.uid(),route=data['route'],
                    answers=[dict(index=0,value='乙'),dict(index=1,value='free')])
    async def test_summary_missing_questions_and_privacy(self):
        chat=await self.post('messages',id=self.tid)
        self.assertEqual(chat['turns'][0]['questions'][0]['state'],'pending')
        self.assertEqual(chat['activity']['questionCount'],1)
        self.assertNotIn('synthetic question',str(chat['turns'][0]['messages']))
        info=await self.post('list')
        alerts=alerts_payload(info)
        row=alerts['items'][0]
        self.assertEqual(row['problem'],'question')
        self.assertEqual(set(row),{'id','reply','problem','event'})
        for hidden in ['synthetic','哪一种格式','甲','乙',self.ask['id']]:
            self.assertNotIn(hidden,str(alerts))
    async def test_poll_is_incremental(self):
        await self.view();await self.view()
        self.assertEqual(len(self.raw_calls),1)
        self.due();self.items.append(prompt('call_after'))
        view=await self.view()
        self.assertEqual(len(view['groups']),2)
        last=self.raw_calls[-1]
        self.assertEqual(last['cursor'],{'type':'item','itemId':self.ask['id']})
        self.assertTrue(last['deferImages'] and last['deferOutput']['commandExecution'])
        self.assertEqual(last['turnId'],self.turn)
    async def test_turn_specific_fallback(self):
        self.unsupported=True
        result=await self.view()
        self.assertEqual(result['groups'][0]['fields'][0]['title'],'哪一种格式？')
        self.assertEqual(result['route'],'owner')
    async def test_answer_is_not_a_chat_or_queue_message(self):
        data=await self.payload()
        r=await self.post('questions/answer',**data)
        self.assertEqual(r['state'],'accepted')
        r=await self.post('questions/answer',**data)
        self.assertTrue(r['duplicate'])
        await self.post('questions/answer',409,**dict(data,request=tw.uid()))
        self.assertEqual(len(self.actions),1)
        self.assertEqual(self.actions[0]['expectedTurnId'],self.turn)
        self.assertFalse(self.rpc.sent)
        self.assertEqual((await self.view())['groups'][0]['state'],'checking')
        self.items.append(user(self.actions[0]['input'][0]['text']));self.due()
        q=(await self.view())['groups'][0]
        self.assertEqual(q['state'],'answered')
        self.assertEqual(q['fields'][1]['answer'],'free')
        persisted=str([tuple(r) for r in self.desktop.db.execute('SELECT * FROM question_attempts')])
        self.assertNotIn('哪一种格式',persisted);self.assertNotIn('free',persisted)
    async def test_terminal_and_wrong_turn(self):
        form=await self.payload()
        await self.post('questions/answer',409,**dict(form,turn=tw.uid()))
        self.ended=True
        await self.post('questions/answer',409,**form)
        self.assertFalse(self.actions)
        self.assertEqual((await self.view())['groups'][0]['state'],'ended')
    async def test_other_device_won_race(self):
        form=await self.payload()
        self.items.append(reply(self.ask,{0:'甲',1:'done'}))
        result=await self.post('questions/answer',409,**form)
        self.assertEqual(result['error'],'QUESTION_CHANGED')
        self.assertFalse(self.actions)
    async def test_unknown_response_never_resubmits_or_requeues(self):
        form=await self.payload()
        self.timeout=True
        self.assertEqual((await self.post('questions/answer',409,**form))['error'],'QUESTION_CHECK')
        self.desktop.questions=Questions(self.desktop)
        self.assertEqual((await self.post('questions/answer',**form))['state'],'unknown')
        self.assertEqual((await self.view())['groups'][0]['state'],'checking')
        await self.post('questions/answer',409,**dict(form,request=tw.uid()))
        self.assertEqual(len(self.actions),1);self.assertFalse(self.rpc.sent)
    async def test_window_off_and_invalid_requests(self):
        p=await self.payload()
        self.loaded=False
        self.assertEqual((await self.view())['route'],'desktop')
        for changed in (dict(route='window'),dict(route='owner'),dict(answers=[]),dict(answers=p['answers']*2),
                        dict(answers=[dict(index=5,value='x')]),dict(id=tw.uid()),dict(key='x'*32),dict(prompt='bad')):
            await self.post('questions/answer',409,**{**p,**changed})
        self.assertFalse(self.rpc.sent or self.actions)
    async def test_unmatched_plain_chat_does_not_answer(self):
        self.items.append(user('允许发送'))
        q=await self.view()
        self.assertEqual(q['groups'][0]['state'],'pending')
        response=await self.post('send',409,id=self.tid,mid=self.mid,text='允许发送')
        self.assertEqual(response['error'],'QUESTION_PENDING')
        self.assertFalse(self.rpc.sent)
        event=self.track.summary(self.tid)['questionEvent']
        await self.post('send',id=self.tid,mid=self.mid,text='另外一条普通指令',questionAck=event)
        self.assertEqual(len(self.rpc.sent),1)
        self.assertEqual((await self.view())['groups'][0]['state'],'pending')
    async def test_backfill_older_question_and_later_response(self):
        self.items.extend(user(str(i)) for i in range(60))
        self.items.append(reply(self.ask,{0:'甲',1:'desktop'}))
        self.ended=True
        page=await self.view()
        self.assertTrue(page['more'])
        more=await self.post('questions',id=self.tid,turn=self.turn,history=True)
        self.assertEqual(more['groups'][0]['state'],'answered')
    async def test_login_required(self):
        self.a.headers['X-Session']=''
        await self.post('questions',401,id=self.tid,turn=self.turn)
        await self.post('questions/answer',401,id=self.tid,request=tw.uid())

    async def test_device_scope_membership_changes_and_revocation(self):
        from desktop_questions import POLICY,relay_enabled
        from private_store import read,stamp,write
        phone='phone-'+tw.ps.sha('synthetic-device')
        write(POLICY,dict(scope='selected',owner=phone,revoked=stamp('revoked.dat'),login=stamp('login.dat')))
        self.assertTrue(relay_enabled(self.tid,phone))
        self.assertFalse(relay_enabled(self.tid,'phone-other'))
        self.assertFalse(relay_enabled(tw.uid(),phone))
        self.assertFalse(relay_enabled(self.tid,tw.ps.sha('browser')))
        original=read('threads.dat')
        write('threads.dat',[])
        self.assertFalse(relay_enabled(self.tid,phone))
        write('threads.dat',original)
        write('revoked.dat',{'generation':2})
        self.assertFalse(relay_enabled(self.tid,phone))
    async def test_window_revalidates_before_commit(self):
        self.loaded=False
        self.ask['questions']=self.ask['questions'][:1]
        with patch('questions.relay_enabled',return_value=True):
            form=await self.payload()
            form['answers']=form['answers'][:1]
            self.assertEqual(form['route'],'window')
            def swap(meta,group,answers,gate):
                gate(False)
                self.ended=True
                gate(True)
            with patch.object(self.track.bridge,'answer',side_effect=swap):
                result=await self.post('questions/answer',409,**form)
                self.assertEqual(result['error'],'QUESTION_EXPIRED')
            row=self.desktop.db.execute("SELECT state FROM question_attempts WHERE request=?",(form['request'],)).fetchone()
            self.assertEqual(row[0],'not_sent');self.assertFalse(self.actions or self.rpc.sent)
    async def test_window_unique_confirmation_after_network_loss(self):
        self.loaded=False
        self.ask['questions']=self.ask['questions'][:1]
        with patch('questions.relay_enabled',return_value=True):
            form=await self.payload()
            form['answers']=form['answers'][:1]
            def interrupted(meta,group,answers,gate):
                gate(False);gate(True);raise TimeoutError()
            with patch.object(self.track.bridge,'answer',side_effect=interrupted) as relay:
                result=await self.post('questions/answer',409,**form)
                self.assertEqual(result['error'],'QUESTION_CHECK')
                self.assertEqual((await self.post('questions/answer',**form))['state'],'unknown')
                await self.post('questions/answer',409,**dict(form,request=tw.uid()))
                self.assertEqual(relay.call_count,1)
            self.assertFalse(self.rpc.sent)
