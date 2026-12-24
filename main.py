"""Windows desktop launcher and notification area. All Tk calls run on the UI thread."""
import ctypes as ct
from ctypes import wintypes as w
import json
import os
import queue
from pathlib import Path
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import urllib.request
import webbrowser
import updates
import branding

from service import BASE, WEB, HOME, Desktop, load_config, serve


def focus_app():
    if sys.platform!='win32':
        return False
    user=ct.windll.user32
    found=[]
    @ct.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd,param):
        text=ct.create_unicode_buffer(512)
        user.GetWindowTextW(w.HWND(hwnd),text,512)
        if user.IsWindowVisible(w.HWND(hwnd)) and ('· '+branding.NAME) in text.value:
            found.append(hwnd)
            return False
        return True
    user.EnumWindows(visit,0)
    if not found:
        return False
    h=w.HWND(found[0])
    if user.IsIconic(h):
        user.ShowWindow(h,9)
    user.SetForegroundWindow(h)
    return True


class Tray:
    def __init__(self,root,callback):
        self.root=root
        self.ready=False
        if sys.platform!='win32':
            return
        class NID(ct.Structure):
            _fields_=[('cbSize',w.DWORD),('hWnd',w.HWND),('uID',w.UINT),('uFlags',w.UINT),
                      ('uCallbackMessage',w.UINT),('hIcon',w.HICON),('szTip',w.WCHAR*128),
                      ('dwState',w.DWORD),('dwStateMask',w.DWORD),('szInfo',w.WCHAR*256),
                      ('uTimeout',w.UINT),('szInfoTitle',w.WCHAR*64),('dwInfoFlags',w.DWORD),
                      ('guidItem',ct.c_ubyte*16),('hBalloonIcon',w.HICON)]
        root.update_idletasks()
        u=ct.windll.user32
        h=w.HWND(root.winfo_id())
        u.LoadImageW.restype=w.HANDLE
        ico=u.LoadImageW(None,str(BASE/'work.ico'),1,32,32,0x10)
        if not ico:
            u.LoadIconW.restype=w.HICON
            ico=u.LoadIconW(None,32512)
        self.nid=NID(ct.sizeof(NID),h,1,7,0x8051,ico,branding.TITLE)
        self.shell=ct.windll.shell32.Shell_NotifyIconW
        self.proc=ct.WINFUNCTYPE(ct.c_ssize_t,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
        self.setproc=u.SetWindowLongPtrW
        self.setproc.restype=ct.c_void_p
        self.setproc.argtypes=[w.HWND,ct.c_int,ct.c_void_p]
        u.CallWindowProcW.restype=ct.c_ssize_t
        u.CallWindowProcW.argtypes=[ct.c_void_p,w.HWND,w.UINT,w.WPARAM,w.LPARAM]
        taskbar=u.RegisterWindowMessageW('TaskbarCreated')
        def proc(hwnd,msg,wp,lp):
            if msg==0x8051:
                if lp in (0x202,0x205):
                    callback('launch' if lp==0x202 else 'menu')
                return 0
            if msg==taskbar:
                self.shell(0,ct.byref(self.nid))
            return u.CallWindowProcW(self.original,hwnd,msg,wp,lp)
        self.fn=self.proc(proc)
        self.original=self.setproc(h,-4,ct.cast(self.fn,ct.c_void_p))
        self.ready=bool(self.original and self.shell(0,ct.byref(self.nid)))

    def close(self):
        if self.ready:
            self.shell(2,ct.byref(self.nid))
        if getattr(self,'original',None):
            self.setproc(self.nid.hWnd,-4,self.original)


class Shell:
    def __init__(self,app,server,root):
        self.root,self.app,self.server=root,app,server
        self.active=None
        self.pending=[]
        self.upgrade=None
        root.withdraw()
        root.title(branding.TITLE)
        root.configure(bg='white')
        if (BASE/'work.ico').exists() and sys.platform=='win32':
            root.iconbitmap(default=str(BASE/'work.ico'))
        try:
            self.tray=Tray(root,lambda a:app.mail.put((a,None)))
        except Exception:
            self.tray=None
        tk.Label(root,text=branding.NAME,font=('Malgun Gothic',15,'bold'),bg='white',fg='#153974').pack(padx=36,pady=(12,1))
        tk.Label(root,text=branding.SUBTITLE,font=('Malgun Gothic',10),bg='white',fg='#53647c').pack(padx=22,pady=(0,12))
        self.button(root,'업무 열기',self.launch).pack(fill='x',padx=24,pady=(0,6))
        self.button(root,'프로그램 종료',self.close,True).pack(fill='x',padx=24,pady=(0,16))
        self.menu=tk.Menu(root,tearoff=False)
        self.menu.add_command(label=branding.NAME+' 열기',command=self.launch)
        self.menu.add_separator()
        self.menu.add_command(label='프로그램 종료',command=self.close)
        if self.tray and self.tray.ready:
            root.protocol('WM_DELETE_WINDOW',root.withdraw)
        else:
            root.deiconify()
            root.protocol('WM_DELETE_WINDOW',root.iconify)
        root.after(80,self.pump)

    def button(self,win,title,fn,light=False):
        return tk.Button(win,text=title,command=fn,bg='#edf3fc' if light else '#153974',
                         fg='#153974' if light else 'white',relief='flat',cursor='hand2',padx=15,pady=7,
                         font=('Malgun Gothic',10,'bold'),bd=0,highlightthickness=0)

    def launch(self):
        if time.monotonic()-self.app.ping<6 and focus_app():
            return
        url='http://'+self.server.host+'/#'+self.app.key
        for folder in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
            for suffix in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
                exe=Path(os.environ.get(folder,''))/suffix
                if exe.is_file():
                    subprocess.Popen([str(exe),'--user-data-dir='+str(self.app.path/'view'),
                                      '--no-first-run','--no-default-browser-check','--app='+url])
                    return
        webbrowser.open(url)

    def dismiss(self):
        if self.active:
            self.active.destroy()
            self.active=None

    def popup(self,item):
        if item['session']!=self.app.session:
            return
        top=self.active=tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes('-topmost',True)
        top.configure(bg='#d7e1f0')
        panel=tk.Frame(top,bg='white',padx=18,pady=12)
        panel.pack(fill='both',expand=True,padx=1,pady=1)
        def label(parent,value,color,size=10,bold=False):
            return tk.Label(parent,text=value,bg='white',fg=color,font=('Malgun Gothic',size,'bold' if bold else 'normal'),anchor='w',justify='left',wraplength=334)
        head=tk.Frame(panel,bg='white')
        head.pack(fill='x')
        heading=('알림 미리보기' if item.get('preview') else
                 '결과물 검토 요청' if item.get('kind')=='review' else
                 '새 업무 요청' if not item['round'] else f"피드백 {item['round']}회 · 수정 요청")
        label(head,branding.NAME+'  ·  '+heading,'#153974',10,True).pack(side='left')
        label(panel,branding.SUBTITLE,'#62758e',9).pack(fill='x')
        tk.Button(head,text='×',command=self.dismiss,width=2,font=('Arial',15),fg='#64768e',bg='white',relief='flat',bd=0).pack(side='right')
        label(panel,item['title'],'#172842',12,True).pack(fill='x',pady=(8,4))
        label(panel,item['sender']+'   ·   '+item['project'],'#485e78').pack(fill='x')
        label(panel,'예상 마감일   '+(item['due'] or '미정'),'#62758e',9).pack(fill='x',pady=(3,13))
        def open_detail():
            self.dismiss()
            if item['session']==self.app.session:
                self.app.focus=item['id']
                self.launch()
        self.button(panel,'세부내용 확인하기',open_detail).pack(anchor='e')
        top.update_idletasks()
        x,y=top.winfo_screenwidth(),top.winfo_screenheight()-50
        if sys.platform=='win32':
            rect=w.RECT()
            if ct.windll.user32.SystemParametersInfoW(48,0,ct.byref(rect),0):
                x,y=rect.right,rect.bottom
        width=max(370,top.winfo_reqwidth())
        height=top.winfo_reqheight()
        top.geometry(f'{width}x{height}+{max(0,x-width-18)}+{max(0,y-height-18)}')
        top.after(18000,lambda: self.dismiss() if self.active==top else None)

    def show_upgrade(self,session,info):
        if session!=self.app.session or self.app.update_prompt!=info:
            return
        if self.upgrade:
            self.upgrade.destroy()
        box=self.upgrade=tk.Toplevel(self.root)
        box.title(branding.NAME+' 업데이트')
        box.configure(bg='white',padx=22,pady=18)
        box.attributes('-topmost',True)
        box.resizable(False,False)
        tk.Label(box,text='새 버전이 준비되었습니다',fg='#153974',bg='white',
                 font=('Malgun Gothic',13,'bold')).pack(anchor='w')
        tk.Label(box,text=f"{branding.NAME}  {updates.VERSION}  →  {info['version']}",fg='#364761',bg='white',
                 font=('Malgun Gothic',10)).pack(anchor='w',pady=(7,0))
        status=tk.Label(box,bg='white',fg='#506681',justify='left',font=('Malgun Gothic',10))
        status.pack(anchor='w',pady=(9,17))
        buttons=tk.Frame(box,bg='white')
        buttons.pack(fill='x')
        def finish(now):
            if not box.winfo_exists():
                return
            box.destroy()
            self.upgrade=None
            if session!=self.app.session or info!=self.app.update_prompt:
                return
            if now:
                threading.Thread(target=self.app.install,args=(session,info),daemon=True).start()
            else:
                self.app.postpone()
        self.button(buttons,'1시간 후',lambda:finish(False),True).pack(side='left')
        install=self.button(buttons,'지금 업데이트',lambda:finish(True))
        install.pack(side='right',padx=(14,0))
        box.protocol('WM_DELETE_WINDOW',lambda:finish(False))
        def tick(seconds):
            if session!=self.app.session or info!=self.app.update_prompt:
                finish(False)
                return
            if self.app.editing() or self.app.warning:
                status.configure(text='입력 중이거나 연결이 불안정하여 기다립니다.')
                install.configure(state='disabled')
                seconds=31
            elif seconds<=0:
                finish(True)
                return
            else:
                install.configure(state='normal')
                status.configure(text=f'{seconds}초 후 자동으로 업데이트하고 다시 시작합니다.\n작성 중인 업무가 있으면 설치를 기다립니다.')
            box.after(1000,lambda:tick(seconds-1))
        tick(30)

    def pump(self):
        while not self.app.mail.empty():
            act,value=self.app.mail.get()
            if act=='clear':
                self.pending.clear()
                self.dismiss()
            elif act=='popup':
                self.pending.append(value)
            elif act=='upgrade':
                self.show_upgrade(*value)
            elif act=='restart':
                self.root.after(2600,self.close)
            elif act=='launch':
                self.launch()
            elif act=='menu':
                self.menu.tk_popup(*self.root.winfo_pointerxy())
            elif act=='quit':
                self.close()
                return
        if self.pending and not self.active:
            self.popup(self.pending.pop(0))
        self.root.after(100,self.pump)

    def close(self):
        self.app.stop.set()
        if self.tray:
            self.tray.close()
        self.root.destroy()


def main():
    if sys.platform=='win32':
        ct.windll.user32.SetProcessDPIAware()
    HOME.mkdir(parents=True,exist_ok=True)
    import msvcrt
    lock=(HOME/'lock').open('a+b')
    marker=HOME/'instance.json'
    try:
        if '--after-update' in sys.argv:
            for _ in range(120):
                try:
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise OSError('update restart timeout')
        else:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        for _ in range(16):
            try:
                port,token=json.loads(marker.read_text('utf-8'))
                base='http://127.0.0.1:'+str(int(port))
                req=urllib.request.Request(base+'/api/activate',b'{}',{'X-YU-Token':token,'Origin':base})
                with urllib.request.urlopen(req,timeout=2):
                    return
            except Exception:
                time.sleep(.2)
        return
    app=Desktop(HOME,load_config())
    server=serve(app)
    marker.write_text(json.dumps([server.server_port,app.key]),encoding='utf-8')
    root=tk.Tk()
    ui=Shell(app,server,root)
    def boot():
        with app.lock:
            app.restore()
        if not app.db or '--background' not in sys.argv:
            app.mail.put(('launch',None))
        app.loop()
    threading.Thread(target=boot,daemon=True).start()
    try:
        root.mainloop()
    finally:
        app.stop.set()
        server.shutdown()
        marker.unlink(missing_ok=True)
        lock.close()


def self_test():
    """Offline checks for the packaged program. No real team login or registry edits."""
    import tempfile
    from unittest.mock import patch
    from storage import validate_config
    cfg=load_config()
    if cfg:
        validate_config(cfg)
    with tempfile.TemporaryDirectory() as p:
        app=Desktop(Path(p),cfg)
        srv=serve(app)
        base='http://'+srv.host
        def post(path,**fields):
            raw=json.dumps(dict(session=app.session,**fields)).encode()
            req=urllib.request.Request(base+'/api/'+path,raw,{'X-YU-Token':app.key,'Origin':base})
            with urllib.request.urlopen(req,timeout=5) as resp:
                return json.load(resp)
        for item in ('/','/style.css','/app.js','/icons.js','/PretendardVariable.ttf'):
            with urllib.request.urlopen(base+item,timeout=5) as r:
                assert r.status==200 and len(r.read())>100
        # Exercise the packaged HTTP handler, authentication and first RTDB sync.
        # Substitute only the external endpoints, leaving Firebase.db intact.
        if cfg:
            demo='owner@example.org'
            auth=[dict(idToken='test',refreshToken='test',expiresIn='3600'),
                  dict(users=[dict(email=demo,emailVerified=True)]),{}]
            event=dict(seq=1,op='init',actor=demo,payload=json.dumps(dict(name='Admin')))
            with patch('storage.auth_request',side_effect=auth), patch('http.client.HTTPSConnection') as https:
                reply=https.return_value.getresponse.return_value
                reply.status=200
                reply.read.side_effect=[b'null',b'{}',b'{"seq":1}',json.dumps({'e':event}).encode()]
                state=post('login',method='login',email=demo,password='offline-test')
                assert state['mode']=='team' and state['data']['me']==0
                assert [c.args[0] for c in https.return_value.request.call_args_list]==['GET','PATCH','GET','GET']
                post('logout')
                assert post('login',method='recover',email=demo)['notice']
        post('login',method='practice')
        post('change',op='member',args=dict(i=-1,personName='Test',email='test@example.org'))
        post('change',op='new',args=dict(p=0,r=0,a=1,title='Notification',body='Test'))
        post('switch',employee=1)
        while True:
            tag,item=app.mail.get(timeout=2)
            if tag=='popup':
                break
        assert item['id']==1 and item['round']==0
        root=tk.Tk()
        shell=Shell(app,srv,root)
        assert root.title()==branding.TITLE and shell.menu.entrycget(0,'label')==branding.NAME+' 열기'
        shell.launch=lambda:None
        shell.popup(item)
        shell.active.withdraw()
        panel=shell.active.winfo_children()[0]
        assert any(isinstance(w,tk.Label) and w.cget('text')==branding.SUBTITLE for w in panel.winfo_children())
        actions=[b for b in panel.winfo_children() if isinstance(b,tk.Button)]
        assert [b.cget('text') for b in actions]==['세부내용 확인하기']
        actions[0].invoke()
        state=post('state')
        assert state['focus']==1 and state['data']['tasks'][0]['s']==0
        post('switch',employee=0)
        post('change',op='member',args=dict(i=-1,personName='Second',email='second@example.org'))
        batch=post('change',op='new',args=dict(p=0,r=0,assignees=[1,2],title='Team notice',body='Test'))
        ids=batch['result']['ids']
        assert len(set(ids))==2
        post('switch',employee=2)
        while True:
            kind,message=app.mail.get(timeout=2)
            if kind=='popup':
                break
        assert message['id']==ids[1] and message['kind']=='request'
        shell.popup(message)
        shell.active.withdraw()
        panel=shell.active.winfo_children()[0]
        [action]=[b for b in panel.winfo_children() if isinstance(b,tk.Button)]
        assert action.cget('text')=='세부내용 확인하기'
        action.invoke()
        state=post('state')
        assert state['focus']==ids[1] and all(t['s']==0 for t in state['data']['tasks'] if t['id'] in ids)
        sample=dict(version='9.0.0')
        app.update_prompt=sample
        shell.show_upgrade(app.session,sample)
        shell.upgrade.withdraw()
        shell.upgrade.update_idletasks()
        choices=[child for f in shell.upgrade.winfo_children() for child in f.winfo_children()
                 if isinstance(child,tk.Button)]
        assert [b.cget('text') for b in choices]==['1시간 후','지금 업데이트']
        choices[0].invoke()
        assert app.update_prompt is None and app.next_update>time.monotonic()
        shell.close()
        srv.shutdown()
        srv.server_close()


if __name__=='__main__':
    if '--self-test' in sys.argv or '--update-probe' in sys.argv:
        try:
            if '--update-probe' in sys.argv:
                if sys.argv[2:]!=[updates.VERSION,updates.team_id(load_config())]:
                    sys.exit(3)
            self_test()
        except Exception:
            import traceback
            Path('self-test-failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
            sys.exit(2)
    elif not (getattr(sys,'frozen',False) and updates.forward(HOME,load_config(),sys.argv[1:])):
        main()

