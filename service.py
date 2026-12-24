"""One desktop process per Windows profile; no listening port on the LAN."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
import updates
import branding
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from domain import Error, check, email, folder, identify, notifications, task, text, visible
from storage import Denied, Firebase, Offline, Practice, dump

BASE=Path(__file__).resolve().parent
WEB=BASE/'web' if (BASE/'web').is_dir() else BASE
HOME=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'YUWork'
EXE_DIR=Path(sys.executable).parent if getattr(sys,'frozen',False) else BASE


def load_config():
    for file in (EXE_DIR/'team.json', BASE/'team.json', HOME/'team.json'):
        if file.is_file():
            return json.loads(file.read_text(encoding='utf-8-sig'))
    return {}


def dpapi(raw, protect):
    """Windows DPAPI, CurrentUser. No password written to disk."""
    from ctypes import wintypes as w
    class Blob(ctypes.Structure):
        _fields_=[('cb',w.DWORD),('pb',ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    inp=Blob(len(raw),ctypes.addressof(buf))
    out=Blob()
    api=ctypes.windll.crypt32
    fn=api.CryptProtectData if protect else api.CryptUnprotectData
    if not fn(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)):
        raise OSError('DPAPI')
    try:
        return ctypes.string_at(out.pb,out.cb)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.pb))


def open_folder(value):
    link=folder(value)
    check(link,'등록된 폴더 주소가 없습니다.')
    if urlsplit(link).scheme.lower() in ('https','http'):
        webbrowser.open(link,new=2)
        return
    check(sys.platform=='win32','탐색기 경로는 Windows에서 열 수 있습니다.')
    check(os.path.isdir(link),'해당 폴더가 없습니다. 드라이브 연결과 클라우드 권한을 확인하세요.')
    os.startfile(os.path.normpath(link),'explore')


def start_command():
    if getattr(sys,'frozen',False):
        return [sys.executable,'--background']
    return [str(Path(sys.executable).with_name('pythonw.exe')),str(BASE/'main.py'),'--background']


def registered_launcher(value):
    if value==subprocess.list2cmdline(start_command()):
        return True
    # After an update the original launcher still forwards --background.
    if not (getattr(sys,'frozen',False) and isinstance(value,str) and value.endswith(' --background')):
        return False
    exe=Path(value.removesuffix(' --background').strip('"'))
    return (exe.is_absolute() and exe.name.lower()=='yuwork.exe' and
            subprocess.list2cmdline([str(exe),'--background'])==value and exe.is_file())


def startup(enable=None):
    if sys.platform!='win32':
        return False
    import winreg
    key=r'Software\Microsoft\Windows\CurrentVersion\Run'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key,0,winreg.KEY_READ|(winreg.KEY_SET_VALUE if enable is not None else 0)) as h:
        if enable is True:
            winreg.SetValueEx(h,'YUWork',0,winreg.REG_SZ,subprocess.list2cmdline(start_command()))
        if enable is False:
            try:
                winreg.DeleteValue(h,'YUWork')
            except FileNotFoundError:
                pass
        try:
            return registered_launcher(winreg.QueryValueEx(h,'YUWork')[0])
        except FileNotFoundError:
            return False


class Desktop:
    def __init__(self, directory, cfg):
        self.path=directory
        self.path.mkdir(parents=True,exist_ok=True)
        self.cfg=cfg
        self.db=None
        self.lock=threading.RLock()
        self.key=secrets.token_urlsafe(32)
        self.session=secrets.token_hex(12)
        self.mail=queue.Queue()
        self.focus=None
        self.ping=0
        self.warning=''
        self.last_ok=0
        self.ticket=self.path/'login.bin'
        self.prefs=self.path/'prefs.json'
        try:
            self.pref=json.loads(self.prefs.read_text('utf-8'))
        except (ValueError,OSError):
            self.pref={}
        self.auto=startup()
        self.checked_auto=time.monotonic()
        self.keep=False
        self.session_note=''
        self.reset_sent={}
        self.editors={}
        self.update_prompt=None
        self.update_busy=False
        self.restarting=False
        self.next_update=0
        self.update_notice=''
        self.stop=threading.Event()

    def save(self):
        tmp=self.prefs.with_suffix('.tmp')
        tmp.write_text(dump(self.pref),encoding='utf-8')
        tmp.replace(self.prefs)

    def user_key(self):
        return self.db.mode+':'+self.db.account

    def current(self):
        return self.pref.setdefault(self.user_key(),{'popup':True,'seen':'','shown':[]})

    def remember(self):
        if self.keep and isinstance(self.db,Firebase):
            try:
                payload=dump([self.cfg['databaseURL'],self.db.refresh]).encode()
                tmp=self.ticket.with_suffix('.tmp')
                tmp.write_bytes(dpapi(payload,True))
                tmp.replace(self.ticket)
            except OSError:
                self.keep=False
                self.ticket.unlink(missing_ok=True)
                self.session_note='Windows 보안 저장소를 사용할 수 없어 이번에만 로그인합니다.'

    def forget(self):
        try:
            self.ticket.unlink(missing_ok=True)
            self.ticket.with_suffix('.tmp').unlink(missing_ok=True)
        except OSError:
            raise Error('이 PC에 저장된 로그인 정보를 지울 수 없습니다. 파일 접근 권한을 확인해 주세요.') from None
        self.warning=''

    def restore(self):
        if self.ticket.exists() and self.cfg:
            try:
                u,r=json.loads(dpapi(self.ticket.read_bytes(),False))
                if u!=self.cfg['databaseURL']:
                    return
                client=Firebase(self.cfg)
                client.refresh=r
                client.resume()
                client.sync()
                self.start(client,True)
            except Error as exc:
                self.warning='자동 로그인 실패 · '+str(exc)
            except (OSError,ValueError,KeyError):
                self.warning='자동 연결에 실패했습니다. 다시 로그인해 주세요.'

    def start(self,db,keep=False):
        self.session_note=''
        if not keep:
            self.ticket.unlink(missing_ok=True)
        self.db=db
        self.keep=keep
        self.session=secrets.token_hex(12)
        self.warning=''
        self.last_ok=time.monotonic()
        self.remember()
        self.notify()

    def end(self,message=''):
        if isinstance(self.db,Firebase) and self.db.connection:
            self.db.connection.close()
        self.session=secrets.token_hex(12)
        self.warning=message
        self.session_note=''
        self.db=None
        self.focus=None
        self.keep=False
        self.update_prompt=None
        self.editors.clear()
        self.update_notice=''
        self.next_update=0
        self.ticket.unlink(missing_ok=True)
        self.mail.put(('clear',None))

    def available(self):
        if not self.db or self.db.mode!='team':
            return None
        info=self.db.data.get('release')
        if info and updates.version(info['version'])>updates.version(updates.VERSION):
            return info

    def editing(self):
        return any(until>time.monotonic() for until in self.editors.values())

    def prompt_update(self,force=False):
        info=self.available()
        if (not info or self.warning or self.update_busy or self.restarting or
            self.editing() or (not force and time.monotonic()<self.next_update)):
            return
        if self.update_prompt!=info:
            self.update_prompt=info
            self.mail.put(('upgrade',(self.session,info)))

    def postpone(self,seconds=3600):
        self.next_update=time.monotonic()+seconds
        self.update_prompt=None

    def install(self,session,info):
        with self.lock:
            if (self.session!=session or info!=self.available() or self.update_busy or
                self.editing() or self.warning or self.stop.is_set()):
                self.postpone(60)
                return
            self.update_busy=True
            self.update_notice='새 버전의 팀 정보와 파일을 확인하고 있습니다.'
        try:
            manifest=updates.stage(self.path,self.cfg,info)
            with self.lock:
                if (session!=self.session or self.editing() or self.stop.is_set() or self.warning or
                    info!=self.available() or time.monotonic()-self.last_ok>30):
                    self.postpone(60)
                    self.update_notice=''
                    return
                updates.activate(self.path,self.cfg,manifest)
                self.restarting=True
                self.mail.put(('restart',None))
        except Exception as exc:
            with self.lock:
                self.postpone(1800)
                if self.session==session:
                    self.update_notice=(str(exc) if isinstance(exc,updates.UpdateError) else
                                        '새 버전을 실행하지 못했습니다.')+' 기존 버전을 유지하며 30분 후 다시 시도합니다.'
        finally:
            self.update_busy=False

    def notify(self):
        db=self.db
        me=identify(db.data,db.account)
        self.prompt_update()
        prefs=self.current()
        if not prefs['popup']:
            return
        for n in reversed(notifications(db.data,me)):
            if n['key'] not in prefs['shown']:
                prefs['shown']=(prefs['shown']+[n['key']])[-2000:]
                self.save()
                self.mail.put(('popup',dict(n,session=self.session)))

    def synchronize(self):
        if not self.db:
            return
        try:
            before=getattr(self.db,'refresh','')
            self.db.sync()
            if before!=getattr(self.db,'refresh',''):
                self.remember()
            self.last_ok=time.monotonic()
            self.warning=''
            self.notify()
        except Offline as exc:
            self.warning=str(exc)
            if time.monotonic()-self.last_ok>90:
                self.end('연결이 끊겨 화면을 잠갔습니다. 다시 로그인하세요.')
        except (Error,KeyError,ValueError):
            self.end('계정 또는 사용 권한을 확인한 후 다시 로그인하세요.')

    def loop(self):
        while not self.stop.wait(4):
            with self.lock:
                try:
                    self.synchronize()
                except Exception:
                    self.end('동기화 오류가 발생했습니다. 다시 로그인하세요.')

    def state(self, rev=None, session=''):
        out=dict(session=self.session,mode=self.db.mode if self.db else '',warning=self.warning or self.update_notice or self.session_note,
                 appName=branding.NAME,appSubtitle=branding.SUBTITLE,
                 appVersion=updates.VERSION,newVersion=(self.available() or {}).get('version',''),
                 configured=bool(self.cfg),startup=self.auto,keep=self.keep,savedLogin=self.ticket.is_file())
        if self.db:
            i=identify(self.db.data,self.db.account)
            prefs=self.current()
            out.update(popup=prefs['popup'],seen=prefs['seen'],revision=self.db.data['rev'],
                       navigation=prefs.get('navigation',{}))
            if session!=self.session or rev!=self.db.data['rev']:
                out['data']=visible(self.db.data,i)
            if self.focus is not None:
                out['focus']=self.focus
        return out

    def dispatch(self, path, values):
        if path=='deploy':
            with self.lock:
                check(self.db and self.db.mode=='team' and values.get('session')==self.session
                      and identify(self.db.data,self.db.account)==0,'관리자만 배포할 수 있습니다.')
                check(values.get('confirmed') is True,'팀 전체 배포에 동의해 주세요.')
            try:
                info=updates.release_info(values.get('path'),values.get('sha256'))
                check(updates.version(info['version'])>=updates.version(updates.VERSION),'이전 버전은 배포할 수 없습니다.')
                updates.verified_binary(info,self.cfg)
            except updates.UpdateError as exc:
                raise Error(str(exc)) from None
            with self.lock:
                check(self.db and values.get('session')==self.session and not self.restarting)
                result=self.db.update('member',dict(kind='desktopRelease',**info))
                self.notify()
                return dict(self.state(),result=result)
        with self.lock:
            if self.restarting and path=='state':
                return {'restarting':True}
            check(not self.restarting,'업데이트를 적용합니다. 다시 열린 프로그램을 이용하세요.')
            if path=='state':
                self.ping=time.monotonic()
                if self.db and self.db.mode=='team' and self.ping-self.checked_auto>15:
                    self.checked_auto=self.ping
                    try:
                        self.auto=startup()
                    except OSError:
                        pass
                if values.get('session')==self.session and isinstance(values.get('view'),str):
                    key=values['view'][:64]
                    self.editors={k:v for k,v in self.editors.items() if v>self.ping}
                    if values.get('editing'):
                        self.editors[key]=self.ping+180
                    else:
                        self.editors.pop(key,None)
                return self.state(values.get('rev'),values.get('session'))
            if path=='activate':
                self.mail.put(('launch',None))
                return {}
            check(values.get('session')==self.session,'계정이 바뀌었습니다. 창을 다시 열어 주세요.')
            if path=='forget':
                check(not self.db)
                self.forget()
                return self.state()
            if path=='login':
                check(not self.db)
                method=values.get('method')
                if method=='practice':
                    self.start(Practice(self.path,self.cfg.get('ownerName','관리자')))
                else:
                    check(self.cfg,'팀 연결 설정이 없습니다. 관리자에게 문의하세요.')
                    client=Firebase(self.cfg)
                    if method=='recover':
                        address=email(values.get('email'))
                        clock=time.monotonic()
                        self.reset_sent={k:v for k,v in self.reset_sent.items() if v>clock}
                        if address in self.reset_sent:
                            raise Error(f'이미 요청했습니다. {int(self.reset_sent[address]-clock)+1}초 후 다시 요청하세요.')
                        self.forget()
                        notice=client.login('recover',address,None)
                        self.reset_sent[address]=time.monotonic()+60
                        return dict(self.state(),notice=notice)
                    notice=client.login(method,values.get('email'),values.get('password'))
                    if notice:
                        return {'notice':notice}
                    try:
                        client.sync()
                    except Error as exc:
                        raise Error('계정 인증 성공 · '+str(exc)) from None
                    except Exception:
                        raise Error('계정 인증은 완료됐지만 업무공간을 열지 못했습니다. 관리자에게 오류 코드 SYNC-01을 알려 주세요.') from None
                    self.start(client,values.get('keep') is True)
                return self.state()
            if path=='quit':
                self.mail.put(('quit',None))
                return {}
            check(self.db,'다시 로그인하세요.')
            if path=='checkUpdate':
                self.synchronize()
                check(self.db and not self.warning,'팀에 연결한 다음 다시 시도하세요.')
                self.update_notice=''
                self.prompt_update(force=True)
                return self.state()
            if path=='logout':
                self.end()
                return self.state()
            if path=='switch':
                check(self.db.mode=='practice')
                index=values.get('employee')
                check(type(index) is int and 0<=index<len(self.db.data['members']))
                m=self.db.data['members'][index]
                check(m['enabled'])
                self.mail.put(('clear',None))
                self.db.account=m['email']
                self.focus=None
                self.start(self.db)
                return self.state()
            if path=='read':
                self.current()['seen']=values.get('at','')[:40]
                self.save()
                return {}
            if path=='focus':
                if values.get('id')==self.focus:
                    self.focus=None
                return {}
            if path=='prefs':
                if 'navigation' in values:
                    order=values['navigation']
                    defaults={'work':['all','today','mine','sent','review'],'groups':['projects','staff']}
                    check(isinstance(order,dict) and order.keys()==defaults.keys() and
                          all(isinstance(order[k],list) and all(type(v) is str for v in order[k]) and
                              sorted(order[k])==sorted(ids) for k,ids in defaults.items()),'메뉴 순서를 확인하세요.')
                    self.current()['navigation']=order
                    self.save()
                if 'startup' in values:
                    check(self.db.mode=='team' and type(values['startup']) is bool and
                          (not values['startup'] or self.keep))
                    self.auto=startup(values['startup'] is True)
                if 'popup' in values:
                    self.current()['popup']=values['popup'] is True
                    self.save()
                    if not self.current()['popup']:
                        self.mail.put(('clear',None))
                return self.state()
            if path=='preview':
                i=identify(self.db.data,self.db.account)
                available=notifications(self.db.data,i)
                n=available[0] if available else dict(id=0,title='업무 요청 알림 미리보기',sender='요청자',project='일반 업무',due='',round=0)
                self.mail.put(('popup',dict(n,session=self.session,preview=True)))
                return {}
            if path=='change':
                check(not (isinstance(values.get('args'),dict) and values['args'].get('kind')=='desktopRelease'))
                try:
                    response=self.db.update(values.get('op'),values.get('args',{}))
                except (Denied,Offline):
                    self.synchronize()
                    raise
                self.last_ok=time.monotonic()
                self.warning=''
                self.notify()
                return dict(self.state(),result=response)
            if path=='folder':
                t=task(self.db.data,values.get('id'))
                round_id=values.get('round')
                link=next((item['link'] for item in t['outputs'] if item['round']==round_id),'')
            else:
                raise Error('알 수 없는 요청입니다.')
        open_folder(link)
        return {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,code,body,mime='application/json; charset=utf-8'):
        raw=body if isinstance(body,bytes) else dump(body).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; font-src 'self' https://cdn.jsdelivr.net; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get('Host')!=self.server.host:
            return self.reply(403,{})
        route=urlsplit(self.path).path
        name='index.html' if route=='/' else route[1:]
        types={'index.html':'text/html; charset=utf-8','style.css':'text/css; charset=utf-8',
               'app.js':'text/javascript; charset=utf-8','icons.js':'text/javascript; charset=utf-8',
               'yu-mark.png':'image/png','PretendardVariable.ttf':'font/ttf'}
        if name not in types or not (WEB/name).is_file():
            return self.reply(404,{})
        self.reply(200,(WEB/name).read_bytes(),types[name])

    def do_POST(self):
        app=self.server.app
        try:
            if (self.headers.get('Host')!=self.server.host or
                self.headers.get('Origin')!='http://'+self.server.host or
                not secrets.compare_digest(self.headers.get('X-YU-Token',''),app.key)):
                return self.reply(403,{'error':'창을 다시 열어 주세요.'})
            length=int(self.headers.get('Content-Length','0'))
            check(0<length<=65536 and self.path.startswith('/api/'))
            payload=json.loads(self.rfile.read(length))
            check(isinstance(payload,dict))
            self.reply(200,app.dispatch(self.path[5:],payload))
        except Error as exc:
            self.reply(400,{'error':str(exc)})
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception:
            message='로그인 처리 중 오류가 발생했습니다. 프로그램을 종료하고 다시 열어 주세요. (AUTH-01)' if self.path=='/api/login' else '작업을 처리하지 못했습니다. 연결 상태와 입력 내용을 확인하세요.'
            self.reply(500,{'error':message})


def serve(app, port=0):
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.app=app
    server.host='127.0.0.1:'+str(server.server_port)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server

