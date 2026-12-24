"""Build a self-contained Windows binary. Team configuration is opt-in."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
from branding import NAME, SUBTITLE
from updates import VERSION,version

here=Path(__file__).resolve().parent
web=here/'web' if (here/'web').is_dir() else here

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path)
    a=parser.parse_args()
    info=Path('build/version-info.txt').resolve()
    info.parent.mkdir(exist_ok=True)
    values={'FileDescription':NAME,'ProductName':NAME,'Comments':SUBTITLE,
            'ProductVersion':VERSION,'FileVersion':VERSION,'OriginalFilename':'YUWork.exe'}
    entries=','.join(f'StringStruct({k!r},{v!r})' for k,v in values.items())
    numeric=(*version(VERSION),0)
    info.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeric},prodvers={numeric},mask=0x3f,"
                    f"flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo(["
                    f"StringTable('041204B0',[{entries}])]),VarFileInfo([VarStruct('Translation',[1042,1200])])])",
                    encoding='utf8')
    cmd=[sys.executable,'-m','PyInstaller','--noconfirm','--onefile','--windowed',
         '--name','YUWork','--version-file',str(info),'--noupx','--log-level','WARN']
    for name in ('app.js','index.html','icons.js','style.css','PretendardVariable.ttf',
                 'Pretendard-LICENSE.txt','Lucide-LICENSE.txt','yu-mark.png'):
        if (web/name).is_file():
            cmd+=['--add-data',str(web/name)+';web']
    logo=web/'yu-mark.png'
    if logo.is_file():
        pixels=logo.read_bytes()
        width,height=struct.unpack('>II',pixels[16:24])
        if 0<width<=256 and 0<height<=256:
            icon=Path('build/work.ico').resolve()
            icon.parent.mkdir(exist_ok=True)
            icon.write_bytes(struct.pack('<HHHBBBBHHII',0,1,1,width%256,height%256,0,0,1,32,len(pixels),22)+pixels)
            cmd+=['--icon',str(icon),'--add-data',str(icon)+';.']
    if a.config:
        from storage import validate_config
        import json
        if a.config.name!='team.json':
            raise ValueError('The private configuration file must be named team.json')
        obj=json.loads(a.config.read_text(encoding='utf-8-sig'))
        validate_config(obj)
        if set(obj)-{'databaseURL','apiKey','ownerName'}:
            raise ValueError('Unexpected fields in client configuration')
        cmd+=['--add-data',str(a.config.resolve())+';.']
    subprocess.run(cmd+[str(here/'main.py')],check=True)
    subprocess.run([str(Path('dist/YUWork.exe').resolve()),'--self-test'],check=True)
    print('Executable passed the offline self-test.')

