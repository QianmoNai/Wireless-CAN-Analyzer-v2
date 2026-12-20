"""Black-box build-script checks with fake tools; no signing key or SDK changes."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
# Installing a v2 build must leave the v1 application and its data in place.
manifest = ET.parse(ROOT / 'android/app/src/main/AndroidManifest.xml').getroot()
assert manifest.get('package') == 'dev.qianmo.canview.v2'

with tempfile.TemporaryDirectory(prefix='can-build-check-') as temp:
    base=Path(temp);project=base/'中文工程';project.mkdir()
    firmware=project/'firmware';firmware.mkdir();shutil.copy(ROOT/'firmware/idf.sh',firmware/'idf.sh')
    tools=base/'tools';tools.mkdir()
    idf=tools/'idf.py';idf.write_text('#!/usr/bin/env python3\nimport json,os,sys\nopen(os.environ["CAN_TEST_RECORD"],"w").write(json.dumps(sys.argv[1:]))\n');idf.chmod(0o755)
    record=base/'record.json';env={**os.environ,'PATH':str(tools)+os.pathsep+os.environ['PATH'],'XDG_CACHE_HOME':str(base/'cache'),'CAN_TEST_RECORD':str(record)}
    for key in ['CAN_IDF_BUILD_DIR','CAN_IDF_TARGET','CAN_ANDROID_BUILD_DIR']:
        env.pop(key,None)
    (firmware/'build').mkdir();legacy=firmware/'build/esp32c5.sdkconfig';legacy.write_text('CONFIG_SAVED_SETTING=42\n')
    def idf_run():return subprocess.run(['bash',str(firmware/'idf.sh'),'build'],env=env,capture_output=True,text=True)
    assert idf_run().returncode==0
    args=json.loads(record.read_text());build=Path(args[args.index('-B')+1]);assert str(build).isascii();assert build.name=="esp32c5";assert "IDF_TARGET=esp32c5" in args
    alias=base/'alias';alias.symlink_to(project,target_is_directory=True)
    assert subprocess.run(['bash',str(alias/'firmware/idf.sh'),'build'],env=env,capture_output=True).returncode==0
    alias_args=json.loads(record.read_text());assert alias_args[alias_args.index('-B')+1]==str(build)
    saved=Path(str(build)+'.sdkconfig');assert saved.read_text()==legacy.read_text()
    legacy.write_text('CONFIG_SAVED_SETTING=99\n');assert idf_run().returncode==0;assert '42' in saved.read_text()
    with Path(str(build)+'.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        shutil.rmtree(build)  # fullclean must not delete the lock's inode.
        assert idf_run().returncode!=0
    env['XDG_CACHE_HOME']=str(base/'中文缓存');assert idf_run().returncode==0
    args=json.loads(record.read_text());fallback=Path(args[args.index('-B')+1]);assert str(fallback).isascii()
    # Remove only this disposable project's fallback cache, retaining shared cache roots.
    shutil.rmtree(fallback.parent);Path(str(fallback)+'.sdkconfig').unlink(missing_ok=True)

    android=project/'android';android.mkdir();shutil.copy(ROOT/'android/build.sh',android/'build.sh')
    java=android/'app/src/main/java';java.mkdir(parents=True);(java/'Example.java').write_text('class Example {}')
    sdk=base/'sdk';sdktools=sdk/'build-tools/35.0.0';sdktools.mkdir(parents=True)
    fake=tools/'fake-tool';fake.write_text('''#!/usr/bin/env python3
import json,os,sys,shutil,zipfile
from pathlib import Path
name=Path(sys.argv[0]).name;a=sys.argv[1:]
def value(flag):return a[a.index(flag)+1]
if name=='aapt2':
    with zipfile.ZipFile(value('-o'),'w'):pass
elif name=='javac':Path(value('-d'),'Fresh.class').write_bytes(b'fresh')
elif name=='jar':
    with zipfile.ZipFile(a[1],'w'):pass
elif name=='d8':Path(value('--output'),'classes.dex').write_bytes(b'fresh-dex')
elif name=='zipalign':shutil.copyfile(a[-2],a[-1])
elif name=='keytool':
    Path(value('-keystore')).write_text(value('-dname'))
    # Remember the key password beside the fake keystore, so a signer given the wrong one fails.
    Path(value('-keystore')+'.keypass').write_text(value('-keypass'))
elif name=='apksigner':
    if a[0]=='verify' and os.environ.get('CAN_TEST_BAD_SIGNATURE'):sys.exit(1)
    if a[0]=='sign':
        if os.environ.get('CAN_TEST_SIGN_RECORD'):Path(os.environ['CAN_TEST_SIGN_RECORD']).write_text(json.dumps(a))
        if any(arg.startswith('env:') and os.environ.get(arg[4:])=='wrong' for arg in a):sys.exit(1)
        for i,arg in enumerate(a):
            if arg!='--ks':continue
            saved=Path(a[i+1]+'.keypass')
            if not saved.exists():continue
            rest=a[i+1:];end=rest.index('--next-signer') if '--next-signer' in rest else len(rest);signer=rest[:end]
            given=signer[signer.index('--key-pass')+1]
            secret=os.environ.get(given[4:]) if given.startswith('env:') else given[5:]
            if secret!=saved.read_text():sys.exit(1)
        # The signed file carries the certificate names (the fake keystores hold only their dname).
        certs=[Path(a[i+1]).read_text(errors='replace') for i,arg in enumerate(a) if arg=='--ks']
        Path(value('--out')).write_bytes(Path(a[-1]).read_bytes()+('\\n'+'\\n'.join(certs)+('\\nv3' if '--lineage' in a else '')).encode())
    elif a[0]=='verify':
        text=Path(a[-1]).read_bytes().decode('latin-1');print(text)
        if 'v3' in text.split('\\n'):print('Verified using v3 scheme (APK Signature Scheme v3): true')
    elif a[0]=='lineage':print(Path(value('--in')).read_bytes().decode('latin-1'))
    elif a[0]=='rotate':Path(value('--out')).write_text('lineage')
''');fake.chmod(0o755)
    for name in ['javac','jar','keytool']:(tools/name).symlink_to(fake)
    # The debug keystore goes under HOME: keep it inside this temp folder.
    env['HOME']=str(base/'home')
    for name in ['aapt2','d8','zipalign','apksigner']:(sdktools/name).symlink_to(fake)
    build=base/'android-build';(build/'classes').mkdir(parents=True);(build/'dex').mkdir()
    (build/'classes/Stale.class').write_bytes(b'stale');(build/'dex/classes2.dex').write_bytes(b'stale')
    env.update(ANDROID_HOME=str(sdk),CAN_ANDROID_BUILD_DIR=str(build))
    def android_run():return subprocess.run(['bash',str(android/'build.sh')],env=env,capture_output=True,text=True)
    result=android_run();assert result.returncode==0,result.stderr
    assert not (build/'classes/Stale.class').exists() and not (build/'dex/classes2.dex').exists()
    apk=android/'dist/CAN-Scope-v2-debug.apk';before=apk.read_bytes();assert before
    env['CAN_TEST_BAD_SIGNATURE']='1';assert android_run().returncode!=0;assert apk.read_bytes()==before
    with (build/'build.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);assert android_run().returncode!=0
    # Release signing reads the owner's key from the environment and never creates one.
    env.pop('CAN_TEST_BAD_SIGNATURE')
    (android/'app/src/main/AndroidManifest.xml').write_text('<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="dev.qianmo.canview.v2" android:versionCode="20014" android:versionName="2.0.14"/>')
    keys=base/'keys';keys.mkdir();release_ks=keys/'release.jks';release_ks.write_bytes(b'fake');old_ks=keys/'old.jks';old_ks.write_bytes(b'fake')
    lineage=keys/'lineage.bin';lineage.write_bytes(b'fake');sign_record=base/'sign.json'
    env.update(CAN_TEST_SIGN_RECORD=str(sign_record),CAN_ANDROID_RELEASE_KEYSTORE=str(release_ks),CAN_ANDROID_RELEASE_KEY_ALIAS='canscope',CAN_ANDROID_RELEASE_STORE_PASS='secret-store')
    result=android_run();assert result.returncode==0,result.stderr
    release_apk=android/'dist/CAN-Scope-v2-2.0.14.apk';assert release_apk.read_bytes()
    sign=json.loads(sign_record.read_text())
    assert sign[sign.index('--ks')+1]==str(release_ks) and sign[sign.index('--ks-key-alias')+1]=='canscope'
    assert sign[sign.index('--ks-pass')+1]=='env:CAN_ANDROID_RELEASE_STORE_PASS' and sign[sign.index('--key-pass')+1]=='env:CAN_ANDROID_RELEASE_STORE_PASS'
    assert 'secret-store' not in sign and not any(arg.startswith('pass:') for arg in sign) and '--lineage' not in sign
    env['CAN_ANDROID_RELEASE_KEY_PASS']='secret-key';assert android_run().returncode==0
    assert json.loads(sign_record.read_text()).count('env:CAN_ANDROID_RELEASE_KEY_PASS')==1
    env['CAN_ANDROID_SIGNING_LINEAGE']=str(lineage);assert android_run().returncode!=0
    env.update(CAN_ANDROID_OLD_KEYSTORE=str(old_ks),CAN_ANDROID_OLD_STORE_PASS='android')
    result=android_run();assert result.returncode==0,result.stderr
    sign=json.loads(sign_record.read_text());assert sign[sign.index('--lineage')+1]==str(lineage)
    assert sign.index(str(old_ks))<sign.index('--next-signer')<sign.index(str(release_ks))
    assert 'android' not in sign and not any(arg.startswith('pass:') for arg in sign)
    old_signer=sign[:sign.index('--next-signer')];assert old_signer[old_signer.index('--key-pass')+1]=='env:CAN_ANDROID_OLD_STORE_PASS'
    # An old JKS whose key password differs: CAN_ANDROID_OLD_KEY_PASS goes to the old signer only.
    env['CAN_ANDROID_OLD_KEY_PASS']='old-key';result=android_run();assert result.returncode==0,result.stderr
    sign=json.loads(sign_record.read_text());old_signer=sign[:sign.index('--next-signer')];new_signer=sign[sign.index('--next-signer'):]
    assert old_signer[old_signer.index('--ks-pass')+1]=='env:CAN_ANDROID_OLD_STORE_PASS' and old_signer[old_signer.index('--key-pass')+1]=='env:CAN_ANDROID_OLD_KEY_PASS'
    assert 'env:CAN_ANDROID_OLD_KEY_PASS' not in new_signer and 'old-key' not in sign
    env.pop('CAN_ANDROID_OLD_KEY_PASS')
    env.pop('CAN_ANDROID_RELEASE_KEY_ALIAS');assert android_run().returncode!=0
    env['CAN_ANDROID_RELEASE_KEY_ALIAS']='canscope';release_ks.unlink();assert android_run().returncode!=0
    for key in ['CAN_TEST_SIGN_RECORD','CAN_ANDROID_RELEASE_KEYSTORE','CAN_ANDROID_RELEASE_KEY_ALIAS','CAN_ANDROID_RELEASE_STORE_PASS','CAN_ANDROID_RELEASE_KEY_PASS','CAN_ANDROID_SIGNING_LINEAGE','CAN_ANDROID_OLD_KEYSTORE','CAN_ANDROID_OLD_STORE_PASS']:env.pop(key)
    assert not list(keys.glob('*.keystore')) and (android/'dist/CAN-Scope-v2-debug.apk').read_bytes()==before
    # CAN_ANDROID_DIST_DIR publishes elsewhere: an APK already in android/dist stays as it is.
    owner_apk=android/'dist/CAN-Scope-v2-2.0.14.apk';owner_apk.write_bytes(b'owner release build');owner=owner_apk.read_bytes()
    elsewhere=base/'elsewhere';env.update(CAN_ANDROID_DIST_DIR=str(elsewhere),CAN_ANDROID_RELEASE_KEYSTORE=str(old_ks),CAN_ANDROID_RELEASE_KEY_ALIAS='canscope',CAN_ANDROID_RELEASE_STORE_PASS='secret-store')
    result=android_run();assert result.returncode==0,result.stderr
    assert (elsewhere/'CAN-Scope-v2-2.0.14.apk').read_bytes() and owner_apk.read_bytes()==owner
    env['CAN_TEST_BAD_SIGNATURE']='1';assert android_run().returncode!=0;assert owner_apk.read_bytes()==owner
    for key in ['CAN_TEST_BAD_SIGNATURE','CAN_ANDROID_DIST_DIR','CAN_ANDROID_RELEASE_KEYSTORE','CAN_ANDROID_RELEASE_KEY_ALIAS','CAN_ANDROID_RELEASE_STORE_PASS']:env.pop(key)
    # The signing self-test itself, with fake tools: it passes, and a same-named APK in
    # android/dist keeps its exact bytes whether the self-test passes or fails.
    (project/'scripts').mkdir();shutil.copy(ROOT/'scripts/android-signing-check.sh',project/'scripts/android-signing-check.sh')
    def signing_check():return subprocess.run(['bash',str(project/'scripts/android-signing-check.sh')],env=env,capture_output=True,text=True)
    result=signing_check();assert result.returncode==0,result.stdout+result.stderr
    assert 'Key rotation signing OK' in result.stdout and 'Wrong password fails' in result.stdout
    assert owner_apk.read_bytes()==owner and sorted(p.name for p in (android/'dist').iterdir())==['CAN-Scope-v2-2.0.14.apk','CAN-Scope-v2-debug.apk']
    env['CAN_TEST_BAD_SIGNATURE']='1';result=signing_check();assert result.returncode!=0
    assert owner_apk.read_bytes()==owner and sorted(p.name for p in (android/'dist').iterdir())==['CAN-Scope-v2-2.0.14.apk','CAN-Scope-v2-debug.apk']
    env.pop('CAN_TEST_BAD_SIGNATURE')
    # Without an APK there the self-test also leaves none behind.
    owner_apk.unlink();assert signing_check().returncode==0;assert not owner_apk.exists()
print('PASS: ASCII firmware cache, saved sdkconfig migration, concurrent build exclusion, stale class/DEX removal, publish only after signature verification, release signing from the environment (with key rotation), and a signing self-test that never touches android/dist.')

# Launcher black box: no real Python environment, Qt process or installer runs.
with tempfile.TemporaryDirectory(prefix='can-launch-check-') as temp:
    base=Path(temp);desktop=base/'v2 desktop';desktop.mkdir()
    shutil.copy(ROOT/'desktop/start.sh',desktop/'start.sh')
    record=base/'launch.json'
    env={**os.environ,'XDG_DATA_HOME':str(base/'data'),'CAN_LAUNCH_RECORD':str(record)}
    env.pop('CAN_SCOPE_VENV',None)
    def fake_venv(path):
        (path/'bin').mkdir(parents=True)
        qt=path/'Qt';(qt/'libexec').mkdir(parents=True)
        for name in ('lib','resources','translations'):(qt/name).mkdir()
        (qt/'libexec/QtWebEngineProcess').write_text('helper')
        python=path/'bin/python'
        python.write_text('''#!/usr/bin/env python3
import sys,os,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
if sys.argv[1]=='-c':print(root/'Qt')
else:Path(os.environ['CAN_LAUNCH_RECORD']).write_text(json.dumps(dict(python=str(root),args=sys.argv[1:],helper=os.environ['QTWEBENGINEPROCESS_PATH'],cwd=os.getcwd())))
''');python.chmod(0o755)
        return qt
    def launch():return subprocess.run(['bash',str(desktop/'start.sh'),'--title','含 空格'],env=env,capture_output=True,text=True)
    assert launch().returncode!=0 and not record.exists()
    local=desktop/'.venv';fake_venv(local);assert launch().returncode==0
    first=json.loads(record.read_text());assert first['python']==str(local)
    external=base/'explicit env';qt=fake_venv(external);env['CAN_SCOPE_VENV']=str(external)
    assert launch().returncode==0
    second=json.loads(record.read_text());assert second['python']==str(external)
    assert second['args']==['main.py','--title','含 空格'] and second['cwd']==str(desktop)
    helper=Path(second['helper']);assert helper!=Path(first['helper']) and os.access(helper,os.X_OK)
    for name in ('lib','resources','translations'):assert (helper.parents[1]/name).resolve()==qt/name
    (qt/'libexec/QtWebEngineProcess').write_text('new helper');assert launch().returncode==0
    assert json.loads(record.read_text())['helper']!=second['helper']
    env['CAN_SCOPE_VENV']=str(base/'missing');assert launch().returncode!=0
    assert 'BLE-CAN-Scope' not in (ROOT/'desktop/start.sh').read_text()
    bat=(ROOT/'desktop/start.bat').read_text()
    assert 'CAN_TEST_NO_KEY_FILES' not in bat and 'CAN_SCOPE_VENV' in bat
print('PASS: repository/default and explicit launch environments, fail-closed invalid path, Qt cache isolation and argument forwarding; Windows execution requires Windows.')
