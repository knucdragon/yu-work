"""Validated, deterministic state transitions for local and shared workspaces."""
from __future__ import annotations

import base64
import binascii
import copy
import datetime as dt
import re
import struct
import unicodedata
import zlib
from urllib.parse import urlsplit

KST = dt.timezone(dt.timedelta(hours=9))
ADMIN = {'member', 'status'}
OPS = ADMIN | {'profile','newProject','moveMenu','new','ack','begin','change','toggle','submit','feedback','finish'}


class Error(ValueError):
    pass


def now():
    return dt.datetime.now(KST).isoformat(timespec='milliseconds')


def check(condition, message='이 작업을 수행할 권한이 없습니다.'):
    if not condition:
        raise Error(message)


def text(value, limit=2500, required=True):
    check(isinstance(value, str), '입력 형식을 확인하세요.')
    value = value.strip()
    check('\0' not in value and len(value) <= limit, f'{limit}자 이내로 입력해 주세요.')
    check(value or not required, '필수 항목을 입력해 주세요.')
    return value


def email(value):
    v = text(value, 254).lower()
    check(re.fullmatch(r'[a-z0-9_+.\-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+', v),
          '올바른 로그인 이메일을 입력하세요.')
    return v


def number(v):
    check(type(v) in (str, int) and re.fullmatch(r'-?[0-9]{1,10}', str(v)), '번호를 확인하세요.')
    return int(v)


def folder(value):
    v = text(value, 1600, False)
    if not v:
        return ''
    if v.startswith('"') and v.endswith('"'):
        v = v[1:-1].strip()
    msg = '올바른 탐색기 폴더 주소나 공유 링크를 입력하거나 비워 두세요.'
    check(not re.search(r'[\x00-\x1f]', v), msg)
    if re.match('^https?://', v, re.I):
        try:
            url = urlsplit(v)
            check(url.hostname and not url.username and not url.password and '\\' not in v
                  and not re.search(r'\s', url.netloc) and url.port != 0, msg)
        except ValueError as exc:
            raise Error(msg) from exc
        return v
    v = v.replace('/', '\\')
    m = re.fullmatch(r'([A-Za-z]:\\|\\\\[a-zA-Z0-9][a-zA-Z0-9._-]*\\)(.*)', v)
    check(m and '..' not in m[1] and not m[1].endswith('.\\'), msg)
    parts = [p for p in m[2].split('\\') if p]
    check(parts or not v.startswith('\\\\'), msg)
    for p in parts:
        check(not re.search(r'[<>:"|?*]|[. ]$', p)
              and not re.match(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)', p, re.I), msg)
    check(not parts or not re.search(r'\.(exe|msi|lnk|bat|cmd|ps1|vbs|com|url|scr|hta|reg|dll|js|jar|sh|scf|website)$', parts[-1], re.I), msg)
    return m[1] + '\\'.join(parts)


def fresh(name, address):
    return dict(people=[text(name, 24)], members=[dict(email=email(address),enabled=True,updated='',version=1)],
                projects=['일반 업무'], tasks=[], permissionEvents=[], rev=0)


def identify(d, address):
    for i, m in enumerate(d['members']):
        if m['email'] == address and m['enabled']:
            return i
    raise Error('등록되지 않았거나 사용이 중지된 계정입니다. 관리자에게 문의해 주세요.')


def thumbnail(rgb):
    """Accept only fixed-size pixels, never an uploaded file, URL or metadata."""
    size = 72
    stride = size * 3
    message = '프로필 사진을 다시 선택해 주세요.'
    check(isinstance(rgb,str) and len(rgb)==stride*size*4//3, message)
    try:
        pixels = base64.b64decode(rgb, validate=True)
    except (ValueError,binascii.Error):
        raise Error(message) from None
    check(len(pixels)==stride*size, message)
    def chunk(key, payload):
        return (struct.pack('>I',len(payload)) + key + payload +
                struct.pack('>I',zlib.crc32(key+payload)))
    header = struct.pack('>IIBBBBB',size,size,8,2,0,0,0)
    rows = b''.join(b'\0'+pixels[i:i+stride] for i in range(0,len(pixels),stride))
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR',header) +
           chunk(b'IDAT',zlib.compress(rows)) + chunk(b'IEND',b''))
    return base64.b64encode(png).decode('ascii')


def edit_profile(d, actor, a):
    check(set(a) <= {'nickname','photo','profileVersion'})
    member = d['members'][actor]
    revision = member.get('profileVersion',0)
    check(type(a.get('profileVersion')) is int and a['profileVersion']==revision,
          '다른 창에서 프로필이 변경되었습니다. 다시 열어 주세요.')
    nick = unicodedata.normalize('NFC',text(a.get('nickname'),12,False))
    check(nick.isprintable(), '닉네임에는 제어 문자를 사용할 수 없습니다.')
    if nick:
        key = nick.casefold()
        for i, other in enumerate(d['members']):
            if i != actor:
                check(key not in (d['people'][i].casefold(),other.get('nickname','').casefold()),
                      '다른 직원이 사용 중인 이름입니다.')
    if 'photo' in a:
        if a['photo']=='':
            member.pop('photo',None)
        else:
            member['photo'] = thumbnail(a['photo'])
    member.update(nickname=nick,profileVersion=revision+1)


def visible(d, actor):
    result = copy.deepcopy(d)
    if actor != 0:
        result['permissionEvents'] = []
        for i, m in enumerate(result['members']):
            if i != actor:
                m.pop('email', None)
    result['me'] = actor
    result['seen'] = {}
    return result


def task(d, tid):
    for t in d['tasks']:
        if t['id'] == tid:
            return t
    raise Error('업무를 찾을 수 없습니다.')


def due(t, value, date, actor, role, reason='', who=None):
    old = t['due']
    day = text(value, 10, False)
    if day == old:
        return
    try:
        check(dt.date.fromisoformat(day).isoformat() == day and day >= date[:10], '오늘 이후의 날짜를 선택하세요.')
    except ValueError as exc:
        raise Error('오늘 또는 그 이후 날짜를 선택해 주세요.') from exc
    if old:
        check(text(reason, 2500, False), '마감일을 변경하는 사유를 입력하세요.')
    else:
        reason = ''
    fmt = lambda d: d.replace('-', '. ')
    message = fmt(day) if not old else f'{fmt(old)} → {fmt(day)}\n{reason}'
    t['events'].append(dict(at=date,who=actor if who is None else who,registeredBy=actor,
                            what='예상 마감일 변경' if old else '예상 마감일 지정',
                            detail=message,source=role,before=old,after=day,reason=reason,round=t['round']))
    t['due'] = day


def edit_member(d, op, a, at):
    i = number(a.get('i'))
    changes = d['members']
    check(i != 0 and -1 <= i < len(changes))
    if i != -1:
        check(changes[i]['version'] == a.get('version'), '직원 정보가 변경되었습니다. 다시 열어 주세요.')
    if op == 'member':
        address = email(a.get('email'))
        name = text(a.get('personName'), 24)
        check(not any(j != i and m['email']==address for j,m in enumerate(changes)), '이미 등록된 이메일입니다.')
        check(not any(j != i and n==name for j,n in enumerate(d['people'])), '동명이인은 부서명을 함께 입력하세요.')
        if i == -1:
            i = len(changes)
            changes.append(dict(email=address,enabled=True,updated=at,version=1))
            d['people'].append(name)
            action = '사용 권한 추가'
        else:
            check(address == changes[i]['email'], '로그인 이메일은 바꿀 수 없습니다. 새 계정을 추가해 주세요.')
            check(name != d['people'][i], '변경한 내용이 없습니다.')
            d['people'][i] = name
            changes[i].update(updated=at,version=changes[i]['version']+1)
            action = '직원 정보 수정'
    else:
        check(i > 0)
        m = changes[i]
        m.update(enabled=not m['enabled'],updated=at,version=m['version']+1)
        action = '사용 재개' if m['enabled'] else '사용 중지'
    d['permissionEvents'].append(dict(person=d['people'][i],actor=d['people'][0],action=action,at=at))
    return i


def reviewer_id(t):
    """Ordinary tasks are reviewed by the requester. Self tasks need a separate person."""
    return t.get('reviewer') if t['r']==t['a'] else t['r']


def active_member(d, i):
    return type(i) is int and 0 <= i < len(d['members']) and d['members'][i]['enabled']


def selected_reviewer(d, value, assignee):
    check(value not in (None,''),'본인 업무를 검토할 직원을 선택하세요.')
    reviewer=number(value)
    check(reviewer!=assignee,'담당자는 본인 업무를 검토할 수 없습니다.')
    check(active_member(d,reviewer),'사용 중인 다른 직원을 검토자로 선택하세요.')
    return reviewer


def child_index(d, parent, raw):
    if raw in (None,''):
        return None
    index=number(raw)
    labels=d.get('subprojects',{}).get(str(parent),[])
    check(0<=index<len(labels) and labels[index] is not None,'하위 메뉴가 변경되었습니다. 다시 선택해 주세요.')
    return index


def project_label(d,t):
    base=d['projects'][t['p']]
    if t.get('child') is None:
        return base
    return base+' › '+d['subprojects'][str(t['p'])][t['child']]


def order_for(d, parent=None):
    if parent is None:
        return d.setdefault('projectOrder',list(range(len(d['projects']))))
    labels=d.get('subprojects',{}).get(str(parent),[])
    return d.setdefault('childOrders',{}).setdefault(str(parent),[i for i,v in enumerate(labels) if v is not None])


def check_label(d,parent,label):
    check(label not in ('전체','미분류') and label!=d['projects'][parent],
          '상위 프로젝트, 전체, 미분류와 다른 이름을 입력하세요.')
    labels=d.get('subprojects',{}).get(str(parent),[])
    check(not any(v and v.casefold()==label.casefold() for v in labels),'같은 이름의 하위 메뉴가 이미 있습니다.')


def move_menu(d,a,actor,at):
    check(a.get('menuRev')==d.get('menuRev',0),'메뉴 구성이 바뀌었습니다. 이동 창을 다시 열어 주세요.')
    src=number(a.get('parent'))
    dst=number(a.get('target'))
    pos=number(a.get('position'))
    check(all(0<=i<len(d['projects']) for i in (src,dst)),'프로젝트를 확인하세요.')
    child=child_index(d,src,a.get('child'))
    item=src if child is None else child
    count=0
    if child is None or src==dst:
        check(src==dst,'프로젝트는 다른 프로젝트 안으로 이동할 수 없습니다.')
        order=order_for(d,None if child is None else src)
        check(0<=pos<len(order) and item in order,'이동할 위치를 확인하세요.')
        check(order[pos]!=item,'현재와 다른 위치를 선택하세요.')
        order.remove(item)
        order.insert(pos,item)
    else:
        # Never recycle an index. An open task form must not silently switch to a different child.
        first=d['subprojects'][str(src)]
        label=first[child]
        check_label(d,dst,label)
        dest=d['subprojects'].setdefault(str(dst),[])
        target_order=order_for(d,dst)
        check(0<=pos<=len(target_order),'이동할 위치를 확인하세요.')
        linked=[t for t in d['tasks'] if t['p']==src and t.get('child')==child]
        count=len(linked)
        check(a.get('affected')==count,'연결된 업무 수가 달라졌습니다. 이동할 업무 수를 다시 확인하세요.')
        order_for(d,src).remove(child)
        first[child]=None
        d['movedBranches']=True
        item=len(dest)
        dest.append(label)
        target_order.insert(pos,item)
        for t in linked:
            t.update(p=dst,child=item,version=t['version']+1)
            t['events'].append(dict(at=at,who=actor,what='하위 메뉴 이동',
                detail=f"{d['projects'][src]} › {label} → {d['projects'][dst]} › {label}"))
    d['menuRev']=d.get('menuRev',0)+1
    return dict(parent=dst,child=None if child is None else item,affected=count)


def create_requests(d, actor, a, at, replay):
    """Commit one request event with independent tasks for every recipient."""
    p,r=number(a.get('p')),number(a.get('r'))
    check(0<=p<len(d['projects']),'프로젝트를 확인해 주세요.')
    raw=a.get('assignees',[a.get('a')] if 'a' in a else [])
    check(isinstance(raw,list) and raw,'담당자를 한 명 이상 선택하세요.')
    people=[number(i) for i in raw]
    check(len(set(people))==len(people),'같은 담당자를 두 번 지정할 수 없습니다.')
    check(active_member(d,r) and all(active_member(d,i) for i in people),
          '사용이 중지된 직원이 있습니다. 요청자와 담당자를 다시 확인하세요.')
    title,body=text(a.get('title'),90),text(a.get('body'))
    branch=child_index(d,p,a.get('child'))
    review=None
    if r in people:
        # Only replay historical single-person tasks that predate mandatory review.
        if not (replay and 'assignees' not in a and 'reviewer' not in a):
            review=selected_reviewer(d,a.get('reviewer'),r)
        people.remove(r)
        people.insert(0,r)
    else:
        check(a.get('reviewer') in (None,''),'요청 업무는 요청자가 검토합니다.')
    # Legacy clients allocate exactly one positive ID for every 'new' event.
    # Additional tasks use a separate ID space so future IDs never drift.
    extra=d.get('extraAssignments',0)
    request_id=len(d['tasks'])-extra+1
    batch=[]
    proxy='' if actor==r else ' · 요청자 '+d['people'][r]+' 대리 등록'
    for index,person in enumerate(people):
        tid=request_id if index==0 else -(extra+index)
        t=dict(id=tid,title=title,body=body,p=p,child=branch,r=r,a=person,s=0,
               due='',today='',feedback='',round=0,created=at,events=[],outputs=[],version=1)
        if len(people)>1:
            t.update(requestId=request_id,part=index+1,recipientCount=len(people))
        if r==person:
            t['reviewer']=review
        what='업무 요청'
        detail=d['people'][person]+' 담당'
        if r==person and review is not None:
            what='본인 업무 등록'
            detail+=' · '+d['people'][review]+' 검토'
        t['events'].append(dict(at=at,who=actor,what=what,detail=detail+proxy))
        due(t,a.get('due',''),at,actor,'요청자',who=r)
        batch.append(t)
    result={'id':request_id}
    if len(batch)>1:
        d['extraAssignments']=extra+len(batch)-1
        result['ids']=[t['id'] for t in batch]
    d['tasks'][:0]=batch
    return result


def transition(original, address, op, a, at, *, replay=False):
    """Copy first so failed validation never leaves a partial update."""
    check(isinstance(a,dict) and op in OPS)
    actor = identify(original, address)
    d = copy.deepcopy(original)
    d['rev'] += 1
    if replay and a.get('_format')==2:
        d['reviewRequired']=True
    result = {}
    if op=='member' and a.get('kind')=='desktopRelease':
        # This event shares the administrator-only channel already enforced in RTDB.
        from updates import release_info,version,UpdateError
        check(actor==0,'관리자만 업데이트를 배포할 수 있습니다.')
        try:
            release=release_info(a.get('path'),a.get('sha256'))
            check('release' not in d or version(release['version'])>version(d['release']['version']),
                  '이미 배포된 버전보다 높은 버전을 선택하세요.')
        except UpdateError as exc:
            raise Error(str(exc)) from None
        d['release']=release
        return d,dict(released=release['version'])
    if op in ADMIN:
        check(actor == 0)
        result['member'] = edit_member(d, op, a, at)
        return d, result
    if op=='profile':
        edit_profile(d,actor,a)
        return d,result
    if op=='moveMenu':
        return d,move_menu(d,a,actor,at)
    if op == 'newProject':
        d['menuRev']=d.get('menuRev',0)+1
        if 'parent' in a:
            parent=number(a['parent'])
            check(0<=parent<len(d['projects']),'상위 프로젝트를 확인하세요.')
            label=text(a.get('label'),30)
            children=d.setdefault('subprojects',{}).setdefault(str(parent),[])
            check_label(d,parent,label)
            order_for(d,parent).append(len(children))
            children.append(label)
            return d,dict(parent=parent,child=len(children)-1)
        label = text(a.get('label'), 40)
        check(label not in d['projects'], '이미 등록한 프로젝트입니다.')
        order_for(d).append(len(d['projects']))
        d['projects'].append(label)
        return d, result
    if op == 'new':
        return d,create_requests(d,actor,a,at,replay)
    t = task(d,number(a.get('id')))
    check(t['version'] == a.get('version'), '다른 사용자가 업무를 변경했습니다. 상세 화면을 다시 열어 주세요.')
    t['version'] += 1
    result['id'] = t['id']
    s, assignee, requester = t['s'], actor == t['a'], actor == t['r']
    reviewer=reviewer_id(t)
    personal=t['r']==t['a']
    # Only preserve historical completions from before the review requirement.
    historical=(replay and personal and reviewer is None and not d.get('reviewRequired'))
    may_review=(actor==reviewer and not assignee) or (historical and assignee)
    def log(what, detail=''):
        t['events'].append(dict(at=at,who=actor,what=what,detail=detail))
    if op == 'ack':
        check(assignee and s == 0)
        t['s'] = 1
        log('내용 확인 완료')
    elif op=='change' and 'child' in a:
        check(assignee or requester or actor==0,'담당자, 요청자, 관리자만 업무를 분류할 수 있습니다.')
        check('due' not in a and 'reviewer' not in a,'하위 메뉴는 별도로 변경하세요.')
        child=child_index(d,t['p'],a['child'])
        check(t.get('child')!=child,'현재와 다른 하위 메뉴를 선택하세요.')
        labels=d.get('subprojects',{}).get(str(t['p']),[])
        previous='미분류' if t.get('child') is None else labels[t['child']]
        t['child']=child
        log('하위 메뉴 변경',previous+' → '+('미분류' if child is None else labels[child]))
    elif op=='change' and 'reviewer' in a:
        check(personal and (assignee or actor==0) and s<4)
        check(not active_member(d,reviewer),'지정된 검토자가 사용 중입니다.')
        check('due' not in a,'마감일은 별도로 변경하세요.')
        t['reviewer']=selected_reviewer(d,a['reviewer'],t['a'])
        log('검토자 지정',d['people'][t['reviewer']])
    elif op in ('begin','change'):
        check((op == 'begin' and s == 1 and assignee) or
              (op == 'change' and s < 3 and (assignee or requester)))
        day = text(a.get('due'),10)
        check(op == 'begin' or day != t['due'], '기존과 다른 마감일을 선택하세요.')
        due(t,day,at,actor,'담당자' if assignee else '요청자',text(a.get('reason',''),2500,False))
        if op == 'begin':
            t.update(s=2,today=at[:10] if a.get('today') else '')
            log('업무 시작','오늘 수행 중' if t['today'] else '')
    elif op == 'toggle':
        check(assignee and s == 2)
        t['today'] = '' if t['today'] == at[:10] else at[:10]
        log('오늘 업무로 지정' if t['today'] else '오늘 업무에서 제외')
    elif op == 'submit':
        check(assignee and s == 2)
        check(not personal or active_member(d,reviewer) or historical,
              '검토자를 먼저 지정하세요. 사용 중인 다른 직원이 필요합니다.')
        memo = text(a.get('memo',''),2500,False)
        check(memo,'상세 내용에 업무 처리 결과를 입력해 주세요.')
        link = folder(a.get('link',''))
        t['outputs'].append(dict(at=at,round=t['round'],link=link,memo=memo,due=t['due'],reviewer=reviewer))
        t.update(s=3,today='')
        log(f"업무 제출 · {t['round']+1}차", '상세 내용과 폴더 주소 등록' if link else '상세 내용 등록')
    elif op == 'feedback':
        check(may_review and s == 3,'지정된 검토자만 피드백을 보낼 수 있습니다.')
        t.update(s=0,round=t['round']+1,today='',feedback=text(a.get('feedback')),due='')
        log(f"피드백 {t['round']}회 · 재요청",t['feedback'])
        due(t,a.get('due',''),at,actor,'검토자' if personal and reviewer is not None else '요청자')
    elif op == 'finish':
        check(may_review and s == 3,'지정된 검토자만 최종 마감할 수 있습니다.')
        t['s'] = 4
        log('최종 마감','검토 완료')
    return d, result


def notifications(d, me):
    items=[]
    for t in d['tasks']:
        review=reviewer_id(t)
        key=f"{t['id']}.{t['round']}"
        if t['s']==3 and me==review and me!=t['a']:
            kind='review'
            sender=t['a']
            key='review.'+key+'.'+str(me)
        elif t['s']==0 and t['a']==me and (t['r']!=me or t['round']>0):
            kind='feedback' if t['round'] else 'request'
            sender=next((e['who'] for e in reversed(t['events']) if e['what'].endswith('재요청')),t['r'])
        else:
            continue
        real=d['people'][sender]
        nick=d['members'][sender].get('nickname')
        label=f'{nick} ({real})' if nick and nick!=real else real
        items.append(dict(key=key,id=t['id'],kind=kind,title=t['title'],sender=label,
                          project=project_label(d,t),due=t['due'],round=t['round']))
    return items

