"""Offline tests. No production login, file opens or notification delivery."""
import copy
from pathlib import Path
import queue
import tempfile
import unittest
import urllib.request
from urllib.error import HTTPError
from unittest.mock import patch

from domain import Error, folder, identify, notifications, task, transition, visible
from storage import Firebase, Denied, Practice, dump
from service import Desktop,serve

OWNER='owner@example.org'
PERSON='member@example.org'
DATE='2031-03-18'
LATER='2031-03-20'
STAMP='2031-03-01T10:00:00.000+09:00'


class Team:
    """Simulate the atomic RTDB document boundary for two clients."""
    def __init__(self):
        self.head=None
        self.access={}
        self.events={}
        self.clock=1930093200000

    def endpoint(self,user):
        def send(path='',update=None,**kw):
            if user!=OWNER and not self.access.get(user.replace('.',',')):
                raise Denied('Not registered')
            if path=='/head':
                return copy.deepcopy(self.head)
            if path=='/events':
                return {k:copy.deepcopy(e) for k,e in self.events.items() if kw['startAt']<=e['seq']<=kw['endAt']}
            if path.startswith('/events/'):
                return copy.deepcopy(self.events[path.split('/')[-1]])
            h=update['head']
            if h['seq']!=(self.head['seq'] if self.head else 0)+1:
                raise Denied('Stale version')
            e=copy.deepcopy(update['events/'+h['key']])
            if e['actor']!=user or (e['op'] in ('init','status','member') and user!=OWNER):
                raise Denied('Not permitted')
            for k,v in update.items():
                if k.startswith('access/'):
                    self.access[k.split('/')[-1]]=v
            self.clock+=1000
            e['at']=self.clock
            self.head=h
            self.events[h['key']]=e
        return send

    def client(self,user):
        c=Firebase({'apiKey':'AIza'+'z'*35,'databaseURL':'https://example.firebaseio.com','ownerName':'Team owner'})
        c.db=self.endpoint(user)
        c.account=user
        return c


class TestShared(unittest.TestCase):
    def setUp(self):
        self.team=Team()
        self.a=self.team.client(OWNER)
        self.b=self.team.client(PERSON)
        self.a.sync()
        self.a.update('member',dict(i=-1,email=PERSON,personName='Team member'))
        self.a.update('newProject',dict(label='Test Project'))
        self.a.update('new',dict(r=0,a=1,p=1,title='Request',body='Check and report',due=DATE))
        self.b.sync()

    def act(self,client,op,**kw):
        client.sync()
        return client.update(op,dict(id=1,version=task(client.data,1)['version'],**kw))

    def test_profile_sync_replay_and_remove(self):
        import base64,json
        raw=base64.b64encode(bytes(range(243))*64).decode('ascii')
        prev=copy.deepcopy(self.b.data)
        self.b.update('profile',dict(profileVersion=0,nickname='  Pilot  ',photo=raw))
        event=self.team.events[self.team.head['key']]
        self.assertEqual(event['op'],'change')
        self.assertNotIn('id',json.loads(event['payload']))
        self.assertLess(len(event['payload']),24000)
        self.a.sync()
        self.assertEqual(self.a.data,self.b.data)
        m=self.a.data['members'][1]
        self.assertEqual(m['nickname'],'Pilot')
        self.assertEqual(m['version'],prev['members'][1]['version'])
        self.assertEqual(m['profileVersion'],1)
        self.assertEqual(prev['tasks'],self.a.data['tasks'])
        self.assertEqual(prev['people'],self.a.data['people'])
        self.assertEqual(prev['permissionEvents'],self.a.data['permissionEvents'])
        self.assertNotIn('email',visible(self.a.data,1)['members'][0])
        image=base64.b64decode(m['photo'])
        self.assertEqual(image[:8],b'\x89PNG\r\n\x1a\n')
        self.assertEqual(image[16:24],b'\x00\x00\x00H'*2)
        self.b.update('profile',dict(profileVersion=1,nickname='Other'))
        self.assertEqual(m['photo'],self.b.data['members'][1]['photo'])
        with self.assertRaises(Error):self.a.update('profile',dict(profileVersion=0,nickname='other'))
        self.b.update('profile',dict(profileVersion=2,nickname='',photo=''))
        c=self.team.client(OWNER)
        c.sync()
        self.assertEqual(c.data,self.b.data)
        self.assertNotIn('photo',c.data['members'][1])
        self.assertFalse(c.data['members'][1]['nickname'])

    def test_profile_rejects_spoofing_stale_and_invalid_edits(self):
        args=dict(profileVersion=0,nickname='Member')
        for changes in [dict(i=0),dict(id=1),dict(actor=OWNER),dict(email=OWNER),dict(enabled=True),
                        dict(nickname='team owner'),dict(nickname='A'*13),dict(nickname='a\u202eb'),
                        dict(photo='https://example.org/image'),dict(photo='#'*20736),
                        dict(profileVersion=False),dict(profileVersion=-1)]:
            with self.assertRaises(Error):self.b.update('profile',dict(args,**changes))
        self.b.update('profile',args)
        with self.assertRaises(Error):self.b.update('profile',args)
        self.a.update('profile',dict(profileVersion=0,nickname='Admin'))
        self.b.sync()
        self.assertEqual(notifications(self.b.data,1)[0]['sender'],'Admin (Team owner)')
        self.act(self.b,'ack')
        self.assertFalse(notifications(self.b.data,1))

    def test_start_and_popup_settings_are_independent(self):
        with tempfile.TemporaryDirectory() as base,patch('service.startup',return_value=False) as reg:
            desk=Desktop(Path(base),self.a.cfg)
            desk.start(self.a)
            def prefs(**values):
                return desk.dispatch('prefs',dict(session=desk.session,**values))
            with self.assertRaises(Error):prefs(startup=True)
            reg.assert_called_once_with()
            desk.keep=True
            reg.return_value=True
            self.assertTrue(prefs(startup=True)['startup'])
            reg.assert_called_with(True)
            state=prefs(popup=False)
            self.assertTrue(state['startup'])
            self.assertFalse(state['popup'])
            reg.return_value=False
            self.assertFalse(prefs(startup=False)['startup'])
            reg.assert_called_with(False)
            self.assertTrue(prefs(popup=True)['popup'])

    def test_registered_launcher_after_upgrade(self):
        import service,subprocess
        with tempfile.TemporaryDirectory() as base,patch.object(service.sys,'frozen',True,create=True):
            exe=Path(base)/'Old version'/'YUWork.exe'
            exe.parent.mkdir()
            exe.touch()
            value=subprocess.list2cmdline([str(exe),'--background'])
            self.assertTrue(service.registered_launcher(value))
            self.assertFalse(service.registered_launcher(value+' --other'))
            self.assertFalse(service.registered_launcher(value.replace('YUWork.exe','Unknown.exe')))
            exe.unlink()
            self.assertFalse(service.registered_launcher(value))

    def test_two_clients(self):
        a,b=self.a,self.b
        self.assertEqual(a.data,b.data)
        self.assertEqual(len(notifications(b.data,1)),1)
        self.assertEqual(notifications(a.data,0),[])
        self.assertEqual(task(b.data,1)['s'],0)
        with self.assertRaises(Error): self.act(a,'ack')
        self.act(b,'ack')
        self.act(b,'begin',due=DATE,today=True)
        self.assertEqual(task(b.data,1)['today'],task(b.data,1)['events'][-1]['at'][:10])
        self.assertEqual(len([x for x in task(b.data,1)['events'] if '마감일' in x['what']]),1)
        with self.assertRaises(Error): self.act(b,'change',due=LATER)
        self.act(a,'change',due=LATER,reason='Changed contract')
        self.assertEqual(task(a.data,1)['events'][-1]['before'],DATE)
        for memo,link in (('  ',''),('',r'W:\Folder'),('hello','javascript:0')):
            with self.assertRaises(Error): self.act(b,'submit',memo=memo,link=link)
        self.act(b,'submit',memo='Reported by email')
        self.assertEqual(task(b.data,1)['s'],3)
        with self.assertRaises(Error): self.act(b,'finish')
        self.act(a,'feedback',feedback='Revise')
        b.sync()
        item=task(b.data,1)
        self.assertEqual((item['s'],item['round'],item['due'],item['outputs'][0]['link']),(0,1,'',''))
        self.assertEqual(notifications(b.data,1)[0]['key'],'1.1')
        self.act(b,'ack')
        self.act(b,'change',due=DATE)
        self.act(b,'begin',due=LATER,reason='One more review')
        self.act(b,'submit',memo='Approval requested',link=r'W:\Team Files\보고서')
        self.act(a,'finish')
        self.assertEqual(len(task(a.data,1)['outputs']),2)
        self.assertEqual(task(a.data,1)['s'],4)
        with self.assertRaises(Error): self.act(b,'change',due=DATE)
        rebuilt=self.team.client(PERSON)
        rebuilt.sync()
        self.assertEqual(a.data,rebuilt.data)

    def test_roles_status_and_conflicts(self):
        a,b=self.a,self.b
        c=self.team.client('other@example.org')
        with self.assertRaises(Denied): c.sync()
        with self.assertRaises(Error): b.update('member',dict(i=-1,personName='Extra',email='other@example.org'))
        with self.assertRaises(Error): a.update('status',dict(i=0,version=1))
        with self.assertRaises(Error): a.update('member',dict(i=-1,email=PERSON.upper(),personName='Extra'))
        self.act(b,'ack')
        with self.assertRaises(Error): a.update('change',dict(id=1,version=1,due=LATER,reason='Stale edit'))
        a.update('status',dict(i=1,version=1))
        with self.assertRaises(Denied): b.sync()
        with self.assertRaises(Error): a.update('new',dict(r=0,a=1,p=0,title='New',body='Test'))
        a.update('status',dict(i=1,version=2))
        b.sync()
        self.assertEqual(task(b.data,1)['s'],1)
        self.assertNotIn('email',visible(b.data,1)['members'][0])
        self.assertEqual(len(a.data['permissionEvents']),3)

    def test_injected_transition_ignored(self):
        self.b.publish('finish',dict(id=1,version=1))
        self.b.sync()
        self.assertEqual(task(self.b.data,1)['s'],0)

    def test_unverified_email(self):
        c=self.a
        with patch('storage.auth_request',return_value={'id_token':'fake','refresh_token':'fake','expires_in':'3600'}), \
             patch.object(c,'auth',return_value={'users':[{'emailVerified':False}]}):
            with self.assertRaises(Denied): c.resume()

    def test_practice_isolation_and_folder(self):
        with tempfile.TemporaryDirectory() as p:
            desktop=Desktop(Path(p),{})
            desktop.start(self.b)
            self.assertEqual(desktop.mail.get(timeout=1)[0],'popup')
            desktop.notify()
            self.assertTrue(desktop.mail.empty())
            with self.assertRaises(Error): desktop.dispatch('switch',{'employee':0,'session':desktop.session})
            self.assertEqual(desktop.state()['data']['me'],1)
        for x in ['','https://example.org/share?q=abc',r'W:\보고 폴더\1.문서',r'\\server\shared\folder']:
            self.assertEqual(folder(x),x)
        for x in ['data:file','file:///tmp',r'W:\folder\..\other','C:/file.exe',r'\\?\etc',r'W:\x.bat']:
            with self.assertRaises(Error):folder(x)

    def test_loopback_access(self):
        with tempfile.TemporaryDirectory() as p:
            app=Desktop(Path(p),{})
            srv=serve(app)
            base='http://'+srv.host
            try:
                for url in ('/team.json','/../service.py'):
                    with self.assertRaises(HTTPError) as caught: urllib.request.urlopen(base+url)
                    caught.exception.close()
                for h in ({},{'Origin':base},{'Origin':'https://example.org','X-YU-Token':app.key}):
                    with self.assertRaises(HTTPError) as caught: urllib.request.urlopen(urllib.request.Request(base+'/api/state',b'{}',h))
                    caught.exception.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_local_persistence_and_proxy(self):
        with tempfile.TemporaryDirectory() as p:
            ws=Practice(Path(p))
            ws.update('member',dict(i=-1,personName='B',email=PERSON))
            ws.update('new',dict(r=1,a=0,p=0,title='T',body='Text',due=DATE))
            t=task(Practice(Path(p)).data,1)
            self.assertEqual(t['events'][1]['registeredBy'],0)
            self.assertEqual(t['events'][1]['who'],1)
            self.assertEqual(t['events'][1]['source'],'요청자')

class TestSignIn(unittest.TestCase):
    """Only the two remote transports are simulated. Never contact production."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg={'apiKey':'AIza'+'x'*35,'databaseURL':'https://example.firebaseio.com'}
        self.desktop=Desktop(Path(self.tmp.name),self.cfg)
        self.credentials=dict(idToken='token',refreshToken='refresh',expiresIn='3600')
        self.lookup={'users':[{'email':OWNER,'emailVerified':True}]}

    def login(self,method='login',**values):
        return self.desktop.dispatch('login',dict(session=self.desktop.session,method=method,email=OWNER,**values))

    def test_fresh_password_login_reaches_team(self):
        event=dict(seq=1,actor=OWNER,op='init',payload=dump(dict(name='Owner')))
        with patch('storage.auth_request',side_effect=[self.credentials,self.lookup]) as identity, \
             patch('http.client.HTTPSConnection') as https:
            conn=https.return_value
            reply=conn.getresponse.return_value
            reply.status=200
            reply.read.side_effect=[b'null',b'{}',b'{"seq":1}',dump({'e':event}).encode(),b'{"seq":1}']
            result=self.login(password='fake password')
            self.assertEqual(result['data']['me'],0)
            self.assertEqual(result['mode'],'team')
            self.assertNotIn('fake password',dump(result))
            self.assertEqual(identity.call_count,2)
            self.assertIn('signInWithPassword',identity.call_args_list[0].args[0])
            self.assertEqual(identity.call_args_list[1].args[1],{'idToken':'token'})
            self.desktop.synchronize()
            https.assert_called_once_with('example.firebaseio.com',timeout=12)
            calls=conn.request.call_args_list
            self.assertEqual([c.args[0] for c in calls],['GET','PATCH','GET','GET','GET'])
            self.assertEqual(calls[0].args[1],'/yu/head.json?auth=token')
            self.assertIn(b'"op":"init"',calls[1].args[2])
            self.assertIn('orderBy=%22seq%22',calls[3].args[1])
            self.desktop.end()
            conn.close.assert_called_once()

    def test_access_denial_is_distinct_from_login_failure(self):
        with patch('storage.auth_request',side_effect=[self.credentials,self.lookup]), \
             patch('http.client.HTTPSConnection') as https:
            https.return_value.getresponse.return_value.status=403
            with self.assertRaisesRegex(Error,'계정 인증 성공.*권한'):
                self.login(password='irrelevant')
            self.assertIsNone(self.desktop.db)

    def test_unverified_no_team_read(self):
        self.lookup['users'][0]['emailVerified']=False
        with patch('storage.auth_request',side_effect=[self.credentials,self.lookup]), \
             patch('http.client.HTTPSConnection') as https:
            with self.assertRaisesRegex(Error,'이메일 인증'):
                self.login(password='irrelevant')
            https.assert_not_called()
            self.assertIsNone(self.desktop.db)

    def test_reset_email_only_no_team_write(self):
        desktop=self.desktop
        desktop.ticket.write_bytes(b'old')
        desktop.prefs.write_bytes(b'{}')
        with patch('storage.auth_request',return_value={}) as identity,patch('http.client.HTTPSConnection') as https:
            result=self.login('recover')
            self.assertIn('가입한 주소',result['notice'])
            self.assertFalse(desktop.ticket.exists())
            self.assertEqual(desktop.prefs.read_bytes(),b'{}')
            self.assertIsNone(desktop.db)
            self.assertIn('sendOobCode',identity.call_args.args[0])
            self.assertEqual(identity.call_args.args[1],{'email':OWNER,'requestType':'PASSWORD_RESET'})
            with self.assertRaisesRegex(Error,'초 후'):
                self.login('recover')
            self.assertEqual(identity.call_count,1)
            https.assert_not_called()

    def test_forget_only_removes_saved_session(self):
        app=self.desktop
        app.ticket.write_bytes(b'old')
        with patch('storage.auth_request') as remote:
            result=app.dispatch('forget',dict(session=app.session))
            self.assertFalse(result['savedLogin'])
            remote.assert_not_called()

    def test_incorrect_password_and_unlisted_address(self):
        from io import BytesIO
        for reason,method in [('INVALID_LOGIN_CREDENTIALS','login'),('EMAIL_NOT_FOUND','recover')]:
            payload=dump({'error':{'message':reason}}).encode()
            failure=HTTPError('https://example.org',400,'Denied',{},BytesIO(payload))
            with patch('urllib.request.urlopen',side_effect=failure) as req:
                if method=='login':
                    with self.assertRaisesRegex(Denied,'비밀번호 완전 초기화'):
                        self.login(password='never save this')
                else:
                    self.assertIn('가입한 주소',self.login('recover')['notice'])
                self.assertEqual(req.call_args.args[0].get_header('X-firebase-locale'),'ko')
                self.assertIsNone(self.desktop.db)

    def test_refresh_and_identity_check(self):
        client=Firebase(self.cfg)
        client.account=OWNER
        client.refresh='old'
        packet=dict(access_token='new',refresh_token='updated',expires_in='3600')
        with patch('storage.auth_request',side_effect=[packet,self.lookup]):
            client.resume()
            self.assertEqual((client.token,client.refresh),('new','updated'))
        self.lookup['users'][0]['email']=PERSON
        with patch('storage.auth_request',side_effect=[packet,self.lookup]):
            with self.assertRaisesRegex(Error,'계정이 변경'):
                client.resume()
            self.assertEqual(client.account,OWNER)




class TestReviewAndProjects(unittest.TestCase):
    def setUp(self):
        self.team=Team()
        self.admin=self.team.client(OWNER)
        self.admin.sync()
        self.admin.update('member',dict(i=-1,email=PERSON,personName='Reviewer'))
        self.admin.update('member',dict(i=-1,email='other@example.org',personName='Other'))
        self.reviewer=self.team.client(PERSON)
        self.other=self.team.client('other@example.org')
        self.new=dict(p=0,r=0,a=0,title='Research',body='Test body',due=DATE)

    def act(self,client,op,**args):
        client.sync()
        return client.update(op,dict(id=1,version=task(client.data,1)['version'],**args))

    def test_required_reviewer(self):
        for candidate in [None,'',0,-1,42,True]:
            with self.assertRaises(Error):
                self.admin.update('new',dict(self.new,reviewer=candidate))
        self.admin.update('status',dict(i=1,version=1))
        with self.assertRaises(Error): self.admin.update('new',dict(self.new,reviewer=1))
        with self.assertRaises(Error): self.admin.update('new',dict(self.new,r=2,reviewer=2))
        self.assertEqual(self.admin.data['tasks'],[])

    def test_batch_independent_tasks_and_notifications(self):
        a,b,c=self.admin,self.reviewer,self.other
        a.update('newProject',dict(label='Calls',parent=0))
        seq=a.seq
        args=dict(p=0,child=0,r=0,assignees=['1','2'],title='Batch',body='Details',due=DATE)
        result=a.update('new',args)
        self.assertEqual(a.seq,seq+1)
        first,second=result['ids']
        self.assertEqual(first,result['id'])
        self.assertNotEqual(first,second)
        self.assertEqual([(v['a'],v['requestId'],v['child']) for v in a.data['tasks']],[(1,first,0),(2,first,0)])
        self.assertEqual(task(a.data,first)['created'],task(a.data,second)['created'])
        for i,client,tid in [(1,b,first),(2,c,second)]:
            client.sync()
            self.assertEqual(client.data,a.data)
            self.assertEqual([n['id'] for n in notifications(client.data,i)],[tid])
            with tempfile.TemporaryDirectory() as p:
                app=Desktop(Path(p),{})
                app.start(client)
                kind,item=app.mail.get(timeout=1)
                self.assertEqual((kind,item['id'],item['kind']),('popup',tid,'request'))
                app.notify()
                self.assertTrue(app.mail.empty())
        def step(client,tid,op,**changes):
            client.sync()
            return client.update(op,dict(id=tid,version=task(client.data,tid)['version'],**changes))
        with self.assertRaises(Error):step(b,second,'ack')
        before=copy.deepcopy(task(a.data,first))
        step(c,second,'ack')
        step(c,second,'begin',due=DATE,today=True)
        step(c,second,'change',due=LATER,reason='Changed for one recipient')
        step(c,second,'submit',memo='Report')
        a.sync()
        self.assertEqual([n['id'] for n in notifications(a.data,0)],[second])
        step(a,second,'feedback',feedback='Revise',due=LATER)
        self.assertEqual(task(a.data,first),before)
        self.assertEqual(task(a.data,second)['round'],1)
        self.assertEqual(notifications(a.data,2)[0]['kind'],'feedback')
        self.act(b,'ack')
        self.act(b,'begin',due=DATE)
        self.act(b,'submit',memo='Finished')
        self.act(a,'finish')
        self.assertEqual((task(a.data,first)['s'],task(a.data,second)['s']),(4,0))
        self.assertEqual(task(a.data,second)['outputs'][0]['memo'],'Report')
        self.assertEqual(task(a.data,first)['due'],DATE)
        a.update('new',dict(self.new,a=2))
        self.assertEqual(task(a.data,2)['a'],2)
        self.assertEqual(a.update('new',args)['id'],3)
        self.assertEqual(len({t['id'] for t in a.data['tasks']}),5)
        replay=self.team.client(OWNER)
        replay.sync()
        self.assertEqual(a.data,replay.data)

    def test_batch_validation_is_atomic(self):
        a=self.admin
        valid=dict(p=0,r=0,title='Test',body='Body')
        seq=a.seq
        for people in [[],[1,1],['1',1],[1,-1],[1,9],[1,False],[1,None],[1,'x'],[1,0],'1,2',None,{}]:
            with self.assertRaises(Error):
                a.update('new',dict(valid,assignees=people))
        for params in [dict(assignees=[1,2],reviewer=1),dict(assignees=[0,1],reviewer=0),
                       dict(assignees=[1,2],child=9),dict(assignees=[1,2],due='2020-01-01')]:
            with self.assertRaises(Error):a.update('new',dict(valid,**params))
        self.assertEqual(a.seq,seq)
        self.assertEqual(a.data['tasks'],[])
        a.update('status',dict(i=2,version=1))
        with self.assertRaises(Error):a.update('new',dict(valid,assignees=[1,2]))
        self.assertEqual(a.data['tasks'],[])
        self.assertEqual(a.seq,seq+1)

    def test_batch_includes_requester_and_proxy(self):
        a,b,c=self.admin,self.reviewer,self.other
        group=c.update('new',dict(r=1,p=0,assignees=[2,1,0],reviewer=0,title='Mixed',body='All',due=DATE))
        a.sync()
        by_person={t['a']:t for t in a.data['tasks']}
        self.assertEqual(len(by_person),3)
        self.assertEqual(group['id'],by_person[1]['id'])
        self.assertEqual(by_person[1]['reviewer'],0)
        self.assertTrue(all(v['r']==1 and v['events'][0]['who']==2 for v in by_person.values()))
        self.assertNotIn('reviewer',by_person[0])
        self.assertEqual(len(notifications(a.data,1)),0)
        self.assertEqual(notifications(a.data,0)[0]['id'],by_person[0]['id'])
        self.assertEqual(notifications(a.data,2)[0]['id'],by_person[2]['id'])
        self.act(b,'ack')
        self.act(b,'begin',due=DATE)
        self.act(b,'submit',memo='Self report')
        with self.assertRaises(Error):self.act(b,'finish')
        self.act(a,'finish')
        c.sync()
        self.assertEqual(c.data,a.data)
        self.assertEqual([v['s'] for v in a.data['tasks']],[4,0,0])

    def test_batch_practice_save_and_reload(self):
        with tempfile.TemporaryDirectory() as p:
            demo=Practice(Path(p))
            for i in range(1,10):
                demo.update('member',dict(i=-1,personName=f'Person {i}',email=f'member{i}@example.org'))
            ids=demo.update('new',dict(p=0,r=0,assignees=list(range(1,10)),title='Many',body='Body'))['ids']
            self.assertEqual(len(set(ids)),9)
            again=Practice(Path(p))
            self.assertEqual(demo.data,again.data)
            again.update('new',dict(p=0,r=0,a=1,title='Next',body='Body'))
            self.assertEqual(again.data['tasks'][0]['id'],2)

    def test_review_lifecycle_and_replay(self):
        a,b=self.admin,self.reviewer
        a.update('new',dict(self.new,reviewer='1'))
        self.assertEqual(notifications(a.data,0),[])
        t=task(a.data,1)
        self.assertEqual((t['a'],t['r'],t['reviewer']),(0,0,1))
        self.act(a,'ack')
        self.act(a,'begin',due=DATE)
        self.act(a,'submit',memo='Email')
        b.sync()
        self.assertEqual(notifications(b.data,1)[0]['kind'],'review')
        for who in (a,self.other):
            with self.assertRaises(Error): self.act(who,'finish')
            with self.assertRaises(Error): self.act(who,'feedback',feedback='not a reviewer')
        self.act(b,'feedback',feedback='Review',due=LATER)
        a.sync()
        note=notifications(a.data,0)[0]
        self.assertEqual((note['kind'],note['sender'],note['round']),('feedback','Reviewer',1))
        self.assertEqual(task(a.data,1)['events'][-1]['source'],'검토자')
        self.act(a,'ack')
        self.act(a,'begin',due=LATER)
        self.act(a,'submit',memo='Final')
        self.act(b,'finish')
        self.assertEqual(task(b.data,1)['s'],4)
        self.assertEqual(len(task(b.data,1)['outputs']),2)
        replay=self.team.client(OWNER)
        replay.sync()
        self.assertEqual(b.data,replay.data)

    def test_zero_reviewer_and_suspended_reviewer(self):
        a,b=self.admin,self.reviewer
        b.update('new',dict(self.new,r=1,a=1,reviewer='0'))
        self.assertEqual(task(b.data,1)['reviewer'],0)
        self.act(b,'ack')
        self.act(b,'begin',due=DATE)
        self.act(b,'submit',memo='Done')
        self.act(a,'finish')
        with self.assertRaises(Error): self.act(a,'change',reviewer=2)

    def test_reassign_after_suspension(self):
        a=self.admin
        a.update('new',dict(self.new,reviewer=1))
        with self.assertRaises(Error): self.act(a,'change',reviewer=2)
        a.update('status',dict(i=1,version=1))
        self.act(a,'ack')
        self.act(a,'begin',due=DATE)
        with self.assertRaises(Error): self.act(a,'submit',memo='Done')
        with self.assertRaises(Error): self.act(self.other,'change',reviewer=2)
        self.act(a,'change',reviewer='2')
        self.act(a,'submit',memo='Done')
        self.act(self.other,'finish')

    def test_legacy_task_preserves_id(self):
        a=self.admin
        a.publish('new',self.new)
        a.sync()
        t=task(a.data,1)
        self.assertIsNone(t['reviewer'])
        self.act(a,'change',reviewer=1)
        self.assertEqual(task(a.data,1)['reviewer'],1)

    def test_project_limits_move_and_replay(self):
        a=self.admin
        a.update('newProject',dict(label='Main'))
        a.update('newProject',dict(parent='1',label='Work A'))
        with self.assertRaises(Error): a.update('newProject',dict(parent=1,label='work a'))
        a.update('newProject',dict(parent=1,label='Work B'))
        for parent in [5,-1,'1/0']:
            with self.assertRaises(Error): a.update('newProject',dict(parent=parent,label='C'))
        a.update('newProject',dict(parent=0,label='C'))
        a.update('newProject',dict(label='Third'))
        self.assertEqual(len(a.data['projects']),3)
        for child in [2,-1,False]:
            with self.assertRaises(Error): a.update('new',dict(self.new,p=1,child=child,reviewer=1))
        a.update('new',dict(self.new,p=1,child='0',reviewer=1))
        with self.assertRaises(Error): self.act(self.other,'change',child='1')
        self.act(a,'change',child='1')
        t=task(a.data,1)
        self.assertEqual((t['child'],t['s'],t['due']),(1,0,DATE))
        self.assertIn('Work B',t['events'][-1]['detail'])
        self.act(a,'change',child='')
        self.assertIsNone(task(a.data,1)['child'])
        self.reviewer.sync()
        self.assertEqual(a.data,self.reviewer.data)


    def test_menu_order_and_tasks_across_projects(self):
        a,b=self.admin,self.reviewer
        a.update('newProject',dict(label='Other'))
        for i in range(18):
            a.update('newProject',dict(parent=0,label=f'Program {i}'))
        a.update('new',dict(self.new,child='17',reviewer=1))
        self.act(a,'ack')
        self.act(a,'begin',due=DATE)
        self.act(a,'submit',memo='Draft')
        self.act(b,'feedback',feedback='Review',due=LATER)
        self.act(a,'ack')
        self.act(a,'begin',due=LATER)
        self.act(a,'submit',memo='Final')
        self.act(b,'finish')
        a.update('new',dict(self.new,child='17',reviewer=1))
        a.update('new',dict(self.new,child='0',reviewer=1))
        history=task(a.data,1)
        info=dict(parent=0,target=0,child=17,position=0,menuRev=a.data['menuRev'])
        a.update('moveMenu',info)
        self.assertEqual(a.data['childOrders']['0'],[17,*range(17)])
        self.assertEqual(history,task(a.data,1))
        with self.assertRaises(Error): a.update('moveMenu',dict(info,position=1))
        a.update('moveMenu',dict(parent=1,target=1,child='',position=0,menuRev=a.data['menuRev']))
        self.assertEqual(a.data['projectOrder'],[1,0])
        a.update('newProject',dict(parent=1,label='Existing'))
        info=dict(info,target=1,menuRev=a.data['menuRev'],affected=1)
        with self.assertRaises(Error): a.update('moveMenu',info)
        result=b.update('moveMenu',dict(info,affected=2))
        self.assertEqual(result,dict(parent=1,child=1,affected=2))
        a.sync()
        self.assertEqual(a.data['childOrders']['1'],[1,0])
        self.assertEqual(a.data['childOrders']['0'],list(range(17)))
        moved=task(a.data,1)
        self.assertEqual(moved['events'][:-1],history['events'])
        self.assertEqual(moved['events'][-1]['what'],'하위 메뉴 이동')
        self.assertEqual(moved,dict(history,p=1,child=1,version=history['version']+1,events=moved['events']))
        self.assertEqual((task(a.data,2)['p'],task(a.data,2)['child']),(1,1))
        self.assertEqual((task(a.data,3)['p'],task(a.data,3)['child']),(0,0))
        with self.assertRaises(Error): a.update('new',dict(self.new,child=17,reviewer=1))
        a.update('newProject',dict(parent=0,label='Program 17'))
        a.update('new',dict(self.new,p=1,child=1,reviewer=1))
        self.assertEqual(task(a.data,4)['child'],1)
        with self.assertRaises(Error):
            a.update('moveMenu',dict(info,parent=1,target=0,child=1,menuRev=a.data['menuRev'],affected=3))
        self.other.sync()
        self.assertEqual(self.other.data,a.data)

    def test_navigation_is_per_account_and_persistent(self):
        import branding
        with tempfile.TemporaryDirectory() as p:
            desktop=Desktop(Path(p),{})
            self.assertEqual(desktop.state()['appName'],branding.NAME)
            self.assertEqual(desktop.state()['appSubtitle'],branding.SUBTITLE)
            desktop.start(self.admin)
            order=dict(work=['mine','sent','review','today','all'],groups=['staff','projects'])
            desktop.dispatch('prefs',dict(session=desktop.session,navigation=order))
            with self.assertRaises(Error):
                desktop.dispatch('prefs',dict(session=desktop.session,navigation=dict(order,work=['all'])))
            other=Desktop(Path(p),{})
            other.start(self.admin)
            self.assertEqual(other.state()['navigation'],order)
            self.reviewer.sync()
            other.start(self.reviewer)
            self.assertEqual(other.state()['navigation'],{})


class TestUpdates(unittest.TestCase):
    def setUp(self):
        import updates
        from zipfile import ZipFile
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.cfg={'databaseURL':'https://example.firebaseio.com','apiKey':'AIza'+'z'*35}
        self.file=self.home/'demo.zip'
        self.path=r'W:\Updates\YU_Work_Windows_9.0.0.zip'
        self.binary=b'MZfake-not-executable'
        with ZipFile(self.file,'w') as z:
            z.writestr('YUWork.exe',self.binary)
            z.writestr('release.json',dump(dict(team=updates.team_id(self.cfg),version='9.0.0',sha256=updates.digest(self.binary))))
        self.info=updates.release_info(self.path,updates.digest(self.file.read_bytes()))

    def test_pin_and_team(self):
        import updates
        self.assertEqual(updates.verified_binary(self.info,self.cfg,self.file),self.binary)
        with self.assertRaises(updates.UpdateError):
            updates.verified_binary(self.info,{'databaseURL':'https://other.firebaseio.com'},self.file)
        self.file.write_bytes(b'changed')
        with self.assertRaises(updates.UpdateError):
            updates.verified_binary(self.info,self.cfg,self.file)
        for path in [r'D:\Updates\YU_Work_Windows_9.0.0.zip',r'W:\..\YU_Work_Windows_9.0.0.zip',
                     r'W:\NotAnUpdate.exe',r'\\host\share\YU_Work_Windows_9.0.0.zip']:
            with self.assertRaises(updates.UpdateError):
                updates.release_info(path,'a'*64)

    def test_only_admin_can_pin_a_release(self):
        import updates
        team=Team()
        a=team.client(OWNER)
        a.sync()
        a.update('member',dict(i=-1,email=PERSON,personName='Staff'))
        b=team.client(PERSON)
        args=dict(kind='desktopRelease',**self.info)
        with self.assertRaises(Error): b.update('member',args)
        a.update('member',args)
        b.sync()
        self.assertEqual(b.data['release'],self.info)
        self.assertEqual(len(b.data['members']),2)
        with self.assertRaises(Error): a.update('member',args)
        desk=Desktop(self.home,self.cfg)
        desk.start(b)
        self.assertEqual(desk.mail.get(timeout=1)[0],'upgrade')
        desk.postpone()
        desk.dispatch('prefs',dict(session=desk.session,popup=False))
        desk.prompt_update()
        self.assertIsNone(desk.update_prompt)
        self.assertEqual(desk.state()['newVersion'],'9.0.0')
        desk.dispatch('checkUpdate',dict(session=desk.session))
        self.assertEqual(desk.update_prompt,self.info)
        with self.assertRaises(Error):desk.dispatch('deploy',dict(session=desk.session,**self.info))
        with self.assertRaises(Error):desk.dispatch('change',dict(op='member',session=desk.session,args=args))

    def test_probe_failure_and_safe_restart(self):
        import updates
        with patch('updates.subprocess.run') as probe:
            probe.return_value.returncode=1
            with self.assertRaises(updates.UpdateError):
                updates.stage(self.home,self.cfg,self.info,self.file)
            self.assertFalse((self.home/'current.json').exists())
            probe.return_value.returncode=0
            staged=updates.stage(self.home,self.cfg,self.info,self.file)
        with patch('updates.subprocess.Popen',side_effect=OSError):
            with self.assertRaises(OSError):updates.activate(self.home,self.cfg,staged)
        self.assertFalse((self.home/'current.json').exists())
        with patch('updates.subprocess.Popen') as launch:
            updates.activate(self.home,self.cfg,staged)
            self.assertTrue(updates.forward(self.home,self.cfg,[]))
            self.assertEqual(launch.call_count,2)
            updates.retained(self.home,self.cfg,staged).write_bytes(b'bad')
            self.assertFalse(updates.forward(self.home,self.cfg,[]))

    def test_busy_or_offline_does_not_exit(self):
        team=Team()
        a=team.client(OWNER)
        a.sync()
        a.update('member',dict(kind='desktopRelease',**self.info))
        desk=Desktop(self.home,self.cfg)
        desk.start(a)
        with patch('updates.stage',side_effect=OSError) as stage:
            desk.dispatch('state',dict(session=desk.session,view='A',editing=True))
            desk.install(desk.session,self.info)
            stage.assert_not_called()
            desk.dispatch('state',dict(session=desk.session,view='A',editing=False))
            desk.install(desk.session,self.info)
            self.assertEqual(stage.call_count,1)
            self.assertFalse(desk.restarting)
            self.assertIn('기존 버전',desk.update_notice)


if __name__=='__main__':
    unittest.main()

