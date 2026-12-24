"""Opt-in team deployment. The administrator pins the ZIP digest independently in Firebase."""
import hashlib
import io
import json
import os
from pathlib import Path
import ntpath
import re
import subprocess
import sys
import tempfile
import zipfile

VERSION='1.1.1'
LIMIT=96*1024*1024


class UpdateError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise UpdateError(message)


def version(value):
    require(isinstance(value,str) and re.fullmatch(r'(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}',value,re.ASCII),
            '버전 형식이 올바르지 않습니다.')
    return tuple(map(int,value.split('.')))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def team_id(cfg):
    return digest(cfg['databaseURL'].encode())


def release_info(path,checksum):
    require(isinstance(path,str) and isinstance(checksum,str),'배포 파일과 검증값을 확인하세요.')
    path=path.strip().strip('"').replace('/','\\')
    checksum=checksum.strip().lower()
    parts=path[3:].split('\\')
    require(path[:3].upper()=='W:\\' and len(path)<700 and all(
        p and not p.endswith((' ','.')) and not re.search(r'[\x00-\x1f:<>?"|*]',p) and
        not ntpath.isreserved(p) for p in parts),
        '공유 드라이브 W:에 있는 팀 배포 ZIP의 전체 경로를 입력하세요.')
    match=re.fullmatch(r'YU_Work_Windows_([0-9.]+)\.zip',parts[-1])
    require(match,'받은 ZIP의 파일 이름을 그대로 사용하세요.')
    version(match[1])
    require(re.fullmatch('[0-9a-f]{64}',checksum),'배포 시 제공받은 SHA-256 검증값 64자리를 입력하세요.')
    return dict(version=match[1],path=path,sha256=checksum)


def verified_binary(info,cfg,source=None):
    expected=release_info(info['path'],info['sha256'])
    require(expected==info,'배포 정보가 일치하지 않습니다.')
    src=Path(info['path']) if source is None else source
    try:
        with src.open('rb') as stream:
            raw=stream.read(LIMIT+1)
        require(0<len(raw)<=LIMIT and digest(raw)==info['sha256'],
                '관리자가 승인한 파일과 다릅니다. 원본 ZIP과 검증값을 확인하세요.')
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names=archive.namelist()
            require(names.count('release.json')==names.count('YUWork.exe')==1,'팀 업데이트 전용 ZIP을 선택하세요.')
            require(archive.getinfo('release.json').file_size<4096 and
                    archive.getinfo('YUWork.exe').file_size<=LIMIT,'배포 파일 크기를 확인하세요.')
            spec=json.loads(archive.read('release.json'))
            binary=archive.read('YUWork.exe')
            require(isinstance(spec,dict) and spec.get('version')==info['version'] and
                    spec.get('team')==team_id(cfg) and spec.get('sha256')==digest(binary) and
                    binary.startswith(b'MZ'),'팀 또는 버전이 다르거나 실행 파일이 손상되었습니다.')
            return binary
    except UpdateError:
        raise
    except OSError:
        raise UpdateError('W: 드라이브와 공유 폴더의 읽기 권한을 확인하세요.') from None
    except (KeyError,ValueError,zipfile.BadZipFile,RuntimeError):
        raise UpdateError('업데이트 ZIP의 형식을 확인하세요.') from None


def write_atomic(dest,raw):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as stream:
        temp=Path(stream.name)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(temp,dest)
    finally:
        temp.unlink(missing_ok=True)


def target(home,ver,sha):
    version(ver)
    require(re.fullmatch('[0-9a-f]{64}',sha),'실행 파일 검증값을 확인하세요.')
    return home/'releases'/(ver+'-'+sha[:16])/'YUWork.exe'


def run_env():
    return dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT='1')


def stage(home,cfg,info,source=None):
    require(version(info['version'])>version(VERSION),'이미 최신 버전입니다.')
    binary=verified_binary(info,cfg,source)
    sha=digest(binary)
    exe=target(home,info['version'],sha)
    write_atomic(exe,binary)
    require(digest(exe.read_bytes())==sha,'저장한 프로그램을 확인할 수 없습니다.')
    result=subprocess.run([str(exe),'--update-probe',info['version'],team_id(cfg)],env=run_env(),
                          cwd=exe.parent,timeout=90,check=False)
    require(result.returncode==0,'새 프로그램이 실행 검사를 통과하지 못했습니다.')
    return dict(version=info['version'],sha256=sha,team=team_id(cfg))


def retained(home,cfg,manifest):
    require(cfg and manifest['team']==team_id(cfg) and version(manifest['version'])>version(VERSION),
            '이 팀의 새 버전이 아닙니다.')
    exe=target(home,manifest['version'],manifest['sha256'])
    require(exe.is_file() and exe.stat().st_size<=LIMIT and digest(exe.read_bytes())==manifest['sha256'],
            '저장한 프로그램이 변경되었습니다.')
    return exe


def forward(home,cfg,argv):
    """The original shortcut stays usable. Keep the old EXE as a fallback."""
    try:
        pointer=json.loads((home/'current.json').read_text('utf-8'))
        exe=retained(home,cfg,pointer)
        subprocess.Popen([str(exe),*argv],cwd=exe.parent,env=run_env())
        return True
    except (KeyError,TypeError,OSError,ValueError):
        return False


def activate(home,cfg,manifest):
    exe=retained(home,cfg,manifest)
    pointer=home/'current.json'
    old=pointer.read_bytes() if pointer.exists() else None
    write_atomic(pointer,json.dumps(manifest).encode())
    try:
        return subprocess.Popen([str(exe),'--after-update'],cwd=exe.parent,env=run_env())
    except OSError:
        if old is None:
            pointer.unlink(missing_ok=True)
        else:
            write_atomic(pointer,old)
        raise

