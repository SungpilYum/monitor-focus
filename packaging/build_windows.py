"""Build a clean committed Windows release. Run using the build environment's Python."""
import hashlib
import importlib.metadata as metadata
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build():
    if sys.platform != 'win32':
        raise SystemExit('Build on Windows using Python 3.12 x64.')
    commit = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    # Export committed files only: never include local profiles, images, or uncommitted work.
    source = ROOT/'build'/f'release-source-{commit[:12]}'
    source.mkdir(parents=True,exist_ok=True)
    archive = subprocess.check_output(['git','archive','--format=zip','HEAD'],cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        z.extractall(source)
    version = __import__('tomllib').loads((source/'pyproject.toml').read_text())['project']['version']
    output = ROOT/'dist'/f'windows-{commit[:12]}'
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',
        '--windowed','--name','Monitor Focus','--icon',str(source/'assets'/'monitor-focus.ico'),
        '--paths',str(source),'--distpath',str(output),'--workpath',str(ROOT/'build'/'pyinstaller'),
        '--specpath',str(ROOT/'build'),'--collect-data','eye_tracker',
        '--collect-submodules','eye_tracker.platform','--hidden-import','eye_tracker.vision.backends.lite_backend',
        '--hidden-import','eye_tracker.vision.backends.facemesh_backend',
        '--exclude-module','pytest','--exclude-module','tkinter',
        str(source/'packaging'/'launcher.py')],cwd=source,check=True)
    bundle = output/'Monitor Focus'
    (bundle/'START HERE.txt').write_text(
        'Monitor Focus — Windows 10/11 x64\n\n'
        '1. Extract the entire ZIP.\n2. Double-click Monitor Focus.exe.\n'
        '3. Choose Recalibrate, then LOCK IN.\n\n'
        'Do not move the EXE away from the _internal folder.\n'
        'No Python, Git, or administrator installation is needed.\n'
        'Closing the window keeps the app in the tray. Use tray > Quit to exit.\n\n'
        '1. ZIP 전체를 압축 해제하세요.\n2. Monitor Focus.exe를 더블클릭하세요.\n'
        '3. 재보정을 한 뒤 LOCK IN을 누르세요.\n\n'
        'EXE와 _internal 폴더는 함께 두세요. Python/Git 설치는 필요 없습니다.\n'
        '설정에서 한국어/영어를 선택할 수 있습니다. 종료는 트레이 메뉴에서 하세요.\n'
        'https://github.com/SungpilYum/monitor-focus\n',encoding='utf-8-sig')
    licenses = bundle/'Licenses'
    licenses.mkdir(exist_ok=True)
    for name in ('LICENSE','THIRD_PARTY_NOTICES.md'):
        shutil.copy2(source/name,licenses/name)
    python_license = Path(sys.base_prefix)/'LICENSE.txt'
    if not python_license.is_file():
        raise RuntimeError('Python runtime LICENSE.txt is required for distribution')
    shutil.copy2(python_license,licenses/'Python-LICENSE.txt')
    for package in ('eye-tracker','numpy','opencv-python-headless','PySide6-Essentials','shiboken6','platformdirs','psutil'):
        dist = metadata.distribution(package)
        for file in dist.files or []:
            if any(word in str(file).lower() for word in ('license','copying','notice')):
                src = Path(dist.locate_file(file))
                if src.is_file():
                    dest = licenses/package/str(file).replace('..','_')
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(src,dest)
    (bundle/'BUILD.json').write_text(json.dumps(dict(version=version,commit=commit,
        dependencies={p:metadata.version(p) for p in ('eye-tracker','numpy','opencv-python-headless','PySide6-Essentials','platformdirs','psutil','pyinstaller')}),indent=2))
    name = f'Monitor-Focus-{version}-Windows-x64'
    zip_path = Path(shutil.make_archive(str(ROOT/'dist'/name),'zip',output))
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (ROOT/'dist'/'SHA256SUMS.txt').write_text(f'{digest}  {zip_path.name}\n')
    print(json.dumps(dict(zip=str(zip_path),exe=str(bundle/'Monitor Focus.exe'),sha256=digest)))


if __name__ == '__main__':
    build()
