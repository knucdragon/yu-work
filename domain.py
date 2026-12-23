"""YU Work. Validated, deterministic state transitions for local and shared workspaces."""
from __future__ import annotations

import copy
import datetime as dt
import re
from urllib.parse import urlsplit

KST = dt.timezone(dt.timedelta(hours=9))
ADMIN = {'member', 'status'}
OPS = ADMIN | {'newProject','new','ack','begin','change','toggle','submit','feedback','finish'}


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


def transition(original, address, op, a, at):
    """Copy first so failed validation never leaves a partial update."""
    check(isinstance(a,dict) and op in OPS)
    actor = identify(original, address)
    d = copy.deepcopy(original)
    d['rev'] += 1
    result = {}
    if op in ADMIN:
        check(actor == 0)
        result['member'] = edit_member(d, op, a, at)
        return d, result
    if op == 'newProject':
        label = text(a.get('label'), 40)
        check(label not in d['projects'], '이미 등록한 프로젝트입니다.')
        d['projects'].append(label)
        return d, result
    if op == 'new':
        p, r, person = (number(a.get(k)) for k in ('p','r','a'))
        check(0 <= p < len(d['projects']), '프로젝트를 확인해 주세요.')
        check(all(0 <= i < len(d['members']) and d['members'][i]['enabled'] for i in (person,r)),
              '사용 중인 직원을 선택하세요.')
        title = text(a.get('title'),90)
        body = text(a.get('body'))
        t = dict(id=1+len(d['tasks']),title=title,body=body,p=p,r=r,a=person,s=0,
                 due='',today='',feedback='',round=0,created=at,events=[],outputs=[],version=0)
        d['tasks'].insert(0,t)
    else:
        t = task(d,number(a.get('id')))
        check(t['version'] == a.get('version'), '다른 사용자가 업무를 변경했습니다. 상세 화면을 다시 열어 주세요.')
    t['version'] += 1
    result['id'] = t['id']
    s, assignee, requester = t['s'], actor == t['a'], actor == t['r']
    def log(what, detail=''):
        t['events'].append(dict(at=at,who=actor,what=what,detail=detail))
    if op == 'new':
        proxy = '' if requester else ' · 요청자 '+d['people'][t['r']]+' 대리 등록'
        log('업무 요청', d['people'][t['a']]+' 담당'+proxy)
        due(t,a.get('due',''),at,actor,'요청자',who=t['r'])
    elif op == 'ack':
        check(assignee and s == 0)
        t['s'] = 1
        log('내용 확인 완료')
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
        memo = text(a.get('memo',''),2500,False)
        check(memo,'상세 내용에 업무 처리 결과를 입력해 주세요.')
        link = folder(a.get('link',''))
        t['outputs'].append(dict(at=at,round=t['round'],link=link,memo=memo,due=t['due']))
        t.update(s=3,today='')
        log(f"업무 제출 · {t['round']+1}차", '상세 내용과 폴더 주소 등록' if link else '상세 내용 등록')
    elif op == 'feedback':
        check(requester and s == 3)
        t.update(s=0,round=t['round']+1,today='',feedback=text(a.get('feedback')),due='')
        log(f"피드백 {t['round']}회 · 재요청",t['feedback'])
        due(t,a.get('due',''),at,actor,'요청자')
    elif op == 'finish':
        check(requester and s == 3)
        t['s'] = 4
        log('최종 마감','검토 완료')
    return d, result


def notifications(d, me):
    return [dict(key=f"{t['id']}.{t['round']}", id=t['id'], title=t['title'], sender=d['people'][t['r']],
                 project=d['projects'][t['p']], due=t['due'], round=t['round'])
            for t in d['tasks'] if t['a']==me and t['r'] != me and t['s']==0]

