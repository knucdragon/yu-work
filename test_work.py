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
        with patch('storage.http',return_value={'id_token':'fake','refresh_token':'fake','expires_in':'3600'}), \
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

if __name__=='__main__':
    unittest.main()

