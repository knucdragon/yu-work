"""SQLite practice workspace and Firebase Auth / Realtime Database client."""
import datetime
from contextlib import closing
import json
import http.client
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import branding
from domain import KST, Error, check, email, fresh, identify, now, text, transition

def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',',':'))


class Practice:
    mode = 'practice'
    def __init__(self, directory, owner='관리자'):
        self.path = directory / 'practice.sqlite3'
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute('CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, value TEXT NOT NULL)')
            seed = fresh(owner,'owner@example.org')
            c.execute('INSERT OR IGNORE INTO workspace VALUES (1,?)',(dump(seed),))
            self.data = json.loads(c.execute('SELECT value FROM workspace WHERE id=1').fetchone()[0])
        self.account = self.data['members'][0]['email']

    def sync(self):
        with closing(sqlite3.connect(self.path)) as c, c:
            self.data = json.loads(c.execute('SELECT value FROM workspace WHERE id=1').fetchone()[0])
        identify(self.data,self.account)

    def update(self, op, args):
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute('BEGIN IMMEDIATE')
            state = json.loads(c.execute('SELECT value FROM workspace WHERE id=1').fetchone()[0])
            data,out = transition(state,self.account,op,args,now())
            c.execute('UPDATE workspace SET value=? WHERE id=1',(dump(data),))
        self.data = data
        return out


class Offline(Error):
    pass


class Denied(Error):
    pass


def validate_config(cfg):
    check(isinstance(cfg, dict) and re.fullmatch(r'https://[a-z0-9-]+(?:\.[a-z0-9-]+)?\.(?:firebasedatabase\.app|firebaseio\.com)',cfg.get('databaseURL',''))
          and re.fullmatch(r'AIza[\w-]{35}',cfg.get('apiKey','')), 'Firebase 연결 파일을 확인하세요.')


def auth_request(url, body, form=False):
    data = None
    if body is not None:
        data = (urllib.parse.urlencode(body) if form else dump(body)).encode('utf-8')
    headers = {'Content-Type':'application/x-www-form-urlencoded' if form else 'application/json'}
    headers['X-Firebase-Locale']='ko'
    req = urllib.request.Request(url, data=data, method='POST', headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=12) as r:
            result=json.load(r)
            if not isinstance(result,dict):
                raise ValueError('response')
            return result
    except urllib.error.HTTPError as exc:
        try:
            code = json.load(exc)['error']['message'].split(' :')[0]
        except (KeyError,TypeError,ValueError,AttributeError,OSError,http.client.HTTPException):
            code = ''
        finally:
            exc.close()
        if code=='EMAIL_NOT_FOUND' and body.get('requestType')=='PASSWORD_RESET':
            return {}
        credentials=f'이메일 또는 {branding.NAME} 비밀번호가 맞지 않습니다. 비밀번호를 잊었다면 ‘비밀번호 완전 초기화’를 선택하세요.'
        errors = {'EMAIL_EXISTS':'가입된 이메일입니다. 로그인해 주세요.',
          'TOO_MANY_ATTEMPTS_TRY_LATER':'시도 횟수를 초과했습니다. 잠시 후 다시 시도하세요.',
          'INVALID_LOGIN_CREDENTIALS':credentials,
          'INVALID_PASSWORD':credentials,
          'EMAIL_NOT_FOUND':credentials,
          'INVALID_EMAIL':'올바른 이메일을 입력하세요.',
          'WEAK_PASSWORD':'비밀번호가 너무 약합니다. 다른 비밀번호를 설정해 주세요.',
          'QUOTA_EXCEEDED':'인증 요청 한도에 도달했습니다. 나중에 다시 시도하세요.',
          'OPERATION_NOT_ALLOWED':'이메일 로그인이 꺼져 있습니다. 관리자에게 문의하세요.',
          'API_KEY_INVALID':'팀 인증 설정을 확인해 주세요. 관리자에게 최신 프로그램을 요청하세요.',
          'USER_DISABLED':'비활성화된 계정입니다.',
          'INVALID_GRANT':'로그인이 만료되었습니다. 다시 로그인하세요.',
          'TOKEN_EXPIRED':'로그인이 만료되었습니다. 다시 로그인하세요.',
          'INVALID_REFRESH_TOKEN':'로그인이 만료되었습니다. 다시 로그인하세요.'}
        if exc.code >= 500:
            raise Offline('Firebase 응답이 지연되고 있습니다.') from None
        raise Denied(errors.get(code,'서버에서 요청을 거부했습니다. 계정과 연결 설정을 확인하세요.')) from None
    except (ValueError, OSError, http.client.HTTPException):
        raise Offline('인증 서버에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도하세요.') from None


class Firebase:
    mode = 'team'
    def __init__(self, cfg):
        validate_config(cfg)
        self.cfg = cfg
        self.data = None
        self.token = self.refresh = self.account = ''
        self.expires = 0
        self.seq = 0
        self.connection = None

    def auth(self, method, **values):
        url='https://identitytoolkit.googleapis.com/v1/accounts:'+method+'?key='+self.cfg['apiKey']
        return auth_request(url, values)

    def login(self, method, address, password):
        address = email(address)
        if method == 'recover':
            self.auth('sendOobCode',requestType='PASSWORD_RESET',email=address)
            return '가입한 주소라면 비밀번호 재설정 메일이 도착합니다.'
        check(method in ('signup','login','verify'))
        check(isinstance(password,str) and 1 <= len(password) <= 256,'비밀번호를 입력하세요.')
        if method == 'signup':
            check(len(password)>=10,'새 비밀번호는 10자 이상으로 설정하세요.')
        credentials=self.auth('signUp' if method=='signup' else 'signInWithPassword',
                              email=address,password=password,returnSecureToken=True)
        token=credentials.get('idToken')
        check(token,'인증 서버에서 로그인 정보를 받지 못했습니다. 다시 시도하세요.')
        if method in ('signup','verify'):
            self.auth('sendOobCode',requestType='VERIFY_EMAIL',idToken=token)
            return '인증 메일을 보냈습니다. 받은 편지함이나 스팸함에서 링크를 누른 후 로그인하세요.'
        self.use_session(token,credentials.get('refreshToken'),credentials.get('expiresIn'),address)
        return ''

    def resume(self):
        r=auth_request('https://securetoken.googleapis.com/v1/token?key='+self.cfg['apiKey'],
               {'grant_type':'refresh_token','refresh_token':self.refresh},form=True)
        self.use_session(r.get('id_token') or r.get('access_token'),r.get('refresh_token'),r.get('expires_in'),self.account)

    def use_session(self,token,refresh,lifetime,expected):
        try:
            ttl=int(lifetime)
        except (ValueError,TypeError,OverflowError):
            ttl=0
        check(token and refresh and ttl>90,'로그인 정보가 유효하지 않습니다. 다시 로그인하세요.')
        records=self.auth('lookup',idToken=token).get('users')
        check(isinstance(records,list) and len(records)==1 and isinstance(records[0],dict),
              '계정 정보를 확인하지 못했습니다. 다시 로그인하세요.')
        record=records[0]
        if record.get('emailVerified') is not True:
            raise Denied('이메일 인증이 필요합니다. 가입 메일을 확인하거나 인증 메일 재발송을 선택하세요.')
        account=email(record.get('email'))
        check(not expected or expected==account,'계정이 변경되었습니다. 다시 로그인하세요.')
        self.token,self.refresh,self.account=token,refresh,account
        self.expires=time.monotonic()+min(3300,ttl-90)

    def db(self, path='', update=None, **query):
        if time.monotonic()>=self.expires:
            self.resume()
        params=urllib.parse.urlencode(dict(auth=self.token,**query))
        host=urllib.parse.urlsplit(self.cfg['databaseURL']).hostname
        resource='/yu'+path+'.json?'+params
        # Reuse the TLS connection across polls. Never replay a write on an ambiguous failure.
        read=update is None
        for attempt in range(2):
            try:
                if self.connection is None:
                    self.connection=http.client.HTTPSConnection(host,timeout=12)
                self.connection.request('GET' if read else 'PATCH',resource,
                                        None if read else dump(update).encode('utf-8'),
                                        {'Content-Type':'application/json','Connection':'keep-alive'})
                response=self.connection.getresponse()
                raw=response.read()
                if response.status in (401,403):
                    raise Denied('팀 업무에 접근할 권한이 없습니다. 관리자에게 등록 이메일과 사용 권한을 확인해 주세요.')
                if response.status!=200:
                    raise Offline('데이터베이스 연결 설정을 확인하세요. 응답 코드 '+str(response.status))
                return json.loads(raw)
            except (OSError,http.client.HTTPException,json.JSONDecodeError):
                if self.connection:
                    self.connection.close()
                self.connection=None
                if not read or attempt:
                    if read:
                        raise Offline('업무 서버와 연결하지 못했습니다. 네트워크를 확인하고 다시 시도하세요.') from None
                    raise Offline('저장 중 연결이 끊어졌습니다. 다시 제출하기 전에 저장 여부를 확인하세요.') from None

    def apply_remote(self,event):
        accepted=True
        n=event['seq']
        check(n==self.seq+1,'동기화 순서를 확인할 수 없습니다. 다시 로그인하세요.')
        if self.seq==0:
            check(event['op']=='init','초기 관리자 설정을 확인하세요.')
            self.data=fresh(json.loads(event['payload'])['name'],event['actor'])
            self.data['rev']=1
        else:
            try:
                when=datetime.datetime.fromtimestamp(event['at']/1000,KST).isoformat(timespec='milliseconds')
                obj=json.loads(event['payload'])
                if event['op']=='new' and isinstance(obj,dict) and obj.get('selfAssigned') is True:
                    check(obj.get('reviewer') is not None and obj['r']==obj['reviewer'])
                    obj['r']=obj['a']
                op=event['op']
                if op=='change' and isinstance(obj,dict) and obj.get('kind')=='profile' and 'id' not in obj:
                    op='profile'
                    obj.pop('kind')
                    obj.pop('_format',None)
                if op=='change' and isinstance(obj,dict) and obj.get('kind')=='addChild' and 'parent' in obj and 'id' not in obj:
                    op='newProject'
                if op=='change' and isinstance(obj,dict) and obj.get('kind')=='moveMenu' and 'id' not in obj:
                    op='moveMenu'
                if op=='new' and isinstance(obj,dict) and 'branchIndex' in obj:
                    obj['child']=obj['branchIndex']
                self.data,_=transition(self.data,event['actor'],op,obj,when,replay=True)
            except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
                # Invalid submissions never change accepted tasks or authorizations.
                self.data['rev']=n
                accepted=False
        self.seq=n
        return accepted

    def sync(self):
        head=self.db('/head')
        if head is None and self.seq==0:
            self.publish('init',{'name':self.cfg.get('ownerName','관리자')})
            head=self.db('/head')
        check(isinstance(head,dict) and type(head.get('seq')) is int and head['seq']>=max(self.seq,1),
              '업무공간의 초기 정보를 읽지 못했습니다. 다시 로그인하세요.')
        if head['seq'] > self.seq:
            events=self.db('/events',orderBy='"seq"',startAt=self.seq+1,endAt=head['seq']) or {}
            for event in sorted(events.values(),key=lambda e:e['seq']):
                self.apply_remote(event)
            check(self.seq==head['seq'],'동기화가 완료되지 않았습니다. 다시 시도해 주세요.')
        identify(self.data,self.account)

    def publish(self, op, args, access=None):
        key='e'+secrets.token_hex(16)
        seq=self.seq+1
        packet={'seq':seq,'actor':self.account,'op':op,'payload':dump(args),'at':{'.sv':'timestamp'}}
        patch={'head':{'seq':seq,'key':key},'events/'+key:packet}
        if access:
            patch['access/'+access['email'].replace('.',',')]=access['enabled']
        try:
            self.db(update=patch)
        except Denied:
            other=self.db('/head')
            if other and other['seq'] > self.seq:
                raise Error('다른 변경 사항이 먼저 저장되었습니다. 내용을 확인하고 다시 시도하세요.') from None
            raise
        return key

    def update(self,op,args):
        self.sync()
        if op=='new':
            check(isinstance(args,dict) and 'branchIndex' not in args and 'selfAssigned' not in args)
        prospective,out=transition(self.data,self.account,op,args,now())
        access=prospective['members'][out['member']] if 'member' in out else None
        packet=args
        if op=='profile':
            # No task id. Earlier clients ignore this event without allocating a task.
            op='change'
            packet=dict(args,kind='profile')
        if op=='new' and 'assignees' in args:
            # Previous readers still see one normal task, even if it is a self-task.
            packet=dict(args,a=prospective['tasks'][0]['a'])
        if op=='new' and prospective['tasks'][0].get('reviewer') is not None:
            # Older clients route review using r. New clients restore the actual requester.
            reviewer=prospective['tasks'][0]['reviewer']
            packet=dict(packet,r=reviewer,reviewer=reviewer,selfAssigned=True)
        if op=='newProject' and 'parent' in args:
            # Keep top-level project indexes stable in pre-1.1 readers.
            op='change'
            packet=dict(kind='addChild',parent=args['parent'],label=args['label'])
        if op=='moveMenu':
            op='change'
            packet=dict(args,kind='moveMenu')
            packet.pop('id',None)
        if op=='new' and prospective['tasks'][0].get('child') is not None:
            # Readers limited to two submenus still need every task to keep its original ID.
            index=prospective['tasks'][0]['child']
            if index>=2 or self.data.get('movedBranches'):
                packet=dict(packet,branchIndex=index,child='')
        key=self.publish(op,dict(packet,_format=2),access)
        event=self.db('/events/'+key)
        check(self.apply_remote(event),'저장 시점에 업무 조건이 달라졌습니다. 날짜와 상태를 다시 확인하세요.')
        return out

