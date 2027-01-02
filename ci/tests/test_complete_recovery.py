"""Exercise the production shell flow against files, never actual block devices."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PARTS = ('system_dlkm', 'vendor_dlkm', 'dtbo', 'vendor_boot', 'recovery', 'boot')

FAKE_TOOL = r'''#!/usr/bin/env python3
import hashlib,json,os,subprocess,sys
from pathlib import Path
root=Path(os.environ['FIXTURE_ROOT'])
state_file=root/'state.json'
state=json.loads(state_file.read_text())
mode=os.environ.get('FIXTURE_MODE','success')
def save(): state_file.write_text(json.dumps(state))
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
tool=Path(sys.argv[0]).name
args=sys.argv[1:]
if tool=='getprop':
    props={'ro.product.device':'wrong' if mode=='wrong_device' else 'onyx',
           'ro.vendor.product.device':'wrong' if mode=='wrong_device' else 'onyx',
           'ro.boot.flash.locked':'0','ro.boot.slot_suffix':'_a'}
    unlock_states={
        'unlocked_orange':('', '', 'orange'),
        'unlocked_vbmeta':('', 'unlocked', ''),
        'unlocked_consistent':('0', 'unlocked', 'orange'),
        'no_unlock_evidence':('', '', ''),
        'locked_flash_orange':('1', 'unlocked', 'orange'),
        'locked_vbmeta_orange':('0', 'locked', 'orange'),
        'verified_green':('0', 'unlocked', 'green'),
        'verified_yellow':('0', 'unlocked', 'yellow'),
        'verified_red':('0', 'unlocked', 'red'),
        'unknown_flash':('unknown', 'unlocked', 'orange'),
        'unknown_vbmeta':('0', 'unknown', 'orange'),
        'unknown_verified':('0', 'unlocked', 'unknown'),
    }
    if mode in unlock_states:
        props.update(zip(('ro.boot.flash.locked','ro.boot.vbmeta.device_state','ro.boot.verifiedbootstate'),unlock_states[mode]))
    print(props.get(args[0],''));sys.exit(0)
if tool=='bootctl':
    if not mode.startswith('slot_'): sys.exit(70)
    slots=state.setdefault('slots',{'active':0,'unbootable':[]})
    command=args[0]
    if command=='get-number-slots': print(3) # As OrangeFox answers on Onyx.
    elif command=='get-suffix': print('_a' if mode=='slot_wrong_names' else ('_a','_b')[int(args[1])])
    elif command=='get-current-slot': print(0)
    elif command=='get-active-boot-slot': print(1 if mode=='slot_already_switched' else slots['active'])
    elif command=='set-slot-as-unbootable':
        if mode=='slot_hal_failure': sys.exit(70)
        slots['unbootable']=[int(args[1])]
    elif command=='set-active-boot-slot':
        if mode=='slot_switch_failure' and args[1]=='1': slots['active']=1;save();sys.exit(70)
        if mode=='slot_switch_ignored' and args[1]=='1': sys.exit(0)
        slots['active']=int(args[1]);slots['unbootable']=[n for n in slots['unbootable'] if n!=int(args[1])]
        state['switched_after']=len(state['writes'])
    else: sys.exit(64)
    save();sys.exit(0)
if tool=='recovery-guard':
    if args[0]=='snapshot': sys.exit(1 if mode=='snapshot' else 0)
    if mode=='mapping_change' and state.get('prepared'): sys.exit(1)
    print('stable mapping '+args[1]);sys.exit(0)
if tool=='onyx-recovery':
    if args[0]=='check-layout':
        if mode=='shared_extents': print('shared inactive slot extent');sys.exit(1)
        print('layout baseline');sys.exit(0)
    if args[0]=='slot-check':
        if mode=='slot_layout_unsupported': print('the other slot still has a live mapping: system_b');sys.exit(1)
        sys.exit(0)
    if args[0]=='slot-plan':
        if mode=='slot_no_space': print('drivers need 9 bytes of free super storage but only 1 are available',file=sys.stderr);sys.exit(1)
        print('approved plan');sys.exit(0)
    if args[0]=='slot-apply':
        if Path(args[4]).read_text()!='approved plan\n': sys.exit(1)
        if state['ro'].get(args[1],1): print('super is read-only');sys.exit(1)
        if mode=='slot_apply_failure': print('readback verification failed: vendor_dlkm');sys.exit(1)
        with open(args[1],'ab') as f: f.write(b' plus new slot')
        state['writes'].append({'partition':'super','update':True})
        if mode=='slot_running_changed': (root/'devices/boot_a').write_bytes(b'damaged'.ljust(4096,b'.'))
        save();sys.exit(0)
    if args[0] not in ('prepare','prepare-slot'): sys.exit(2)
    state['prepare']=state.get('prepare',[])+[args[0]];save()
    if mode=='prepare_failure': print('incompatible ROM module');sys.exit(1)
    original,out=Path(args[2]),Path(args[3]);out.mkdir()
    rows=[]
    for part in ('system_dlkm','vendor_dlkm','dtbo','vendor_boot','recovery','boot'):
        old=(original/(part+'.img')).read_bytes()
        size=len(old)*3 if args[0]=='prepare-slot' and part.endswith('dlkm') else len(old)
        data=('updated '+part).encode().ljust(size,b'!')
        target=out/(part+'.img');target.write_bytes(data)
        if mode!='missing_image' or part!='recovery':
            rows.append(f'{part}\t{len(data)}\t{sha(target)}\t{sha(original/(part+".img"))}\n')
    (out/'prepared.tsv').write_text(''.join(rows))
    (out/'prepared.json').write_text('{}')
    if mode=='corrupt_prepared': (out/'boot.img').write_bytes(b'changed')
    state['prepared']=True;save();sys.exit(0)
if tool!='busybox': sys.exit(2)
command,args=args[0],args[1:]
if command=='sync': sys.exit(0)
if command=='df':
    available=0 if mode=='space' else 8_000_000
    print('Filesystem 1024-blocks Used Available Capacity Mounted-on')
    print(f'fixture 9000000 1 {available} 1% {args[-1]}');sys.exit(0)
if command=='blockdev':
    flag,path=args
    if flag=='--getsize64': print(Path(path).stat().st_size)
    elif flag=='--getro': print(state['ro'].get(path,1))
    elif flag=='--flushbufs': pass
    elif flag in ('--setrw','--setro'): state['ro'][path]=int(flag=='--setro');save()
    else: sys.exit(2)
    sys.exit(0)
if command=='dd':
    options=dict(v.split('=',1) for v in args if '=' in v)
    source,target=Path(options['if']),Path(options['of'])
    data=source.read_bytes()
    writing=target.parent==root/'devices'
    updating=writing and 'prepared' in source.parts
    if writing: state['writes'].append({'partition':target.name,'update':updating});save()
    if writing and target.name=='vendor_boot_b' and mode in ('slot_write_failure','slot_readback_failure'):
        target.write_bytes(b'partial'.ljust(len(data),b'?'));sys.exit(0 if mode=='slot_readback_failure' else 1)
    if updating and target.name=='dtbo_a' and mode in ('write_failure','readback_failure','rollback_failure') and not state.get('failed_once'):
        state['failed_once']=True;save();target.write_bytes(b'partial'.ljust(len(data),b'?'))
        sys.exit(0 if mode=='readback_failure' else 1)
    if writing and not updating and target.name=='dtbo_a' and mode=='rollback_failure': sys.exit(1)
    if not writing and mode=='backup_failure' and target.name=='vendor_boot.img': data=b'bad backup'
    target.write_bytes(data);sys.exit(0)
os.execvp(command,[command,*args])
'''


class CompleteInstaller(unittest.TestCase):
    def test_entry_cleanup_retains_originals_only_after_unverified_rollback(self):
        engine = r"""#!/usr/bin/env python3
import os,sys
from pathlib import Path
root=Path(os.environ['FIXTURE_ROOT'])
work=Path(os.environ['ONYX_WORK'])
(root/'work-path').write_text(str(work))
package=Path(sys.argv[3])
(package/'tools').mkdir(parents=True)
(package/'tools/busybox').write_text('#!/bin/sh\nexit 0\n')
guard='''#!/bin/sh
if [ "$FIXTURE_MODE" = retain ]; then
    mkdir "$ONYX_WORK/original"
    printf 'verified original' > "$ONYX_WORK/original/boot.img"
    : > "$ONYX_WORK/retain-originals"
    exit 1
fi
exit 0
'''
(package/'tools/recovery-guard').write_text(guard)
for p in (package/'tools').iterdir(): p.chmod(0o755)
"""
        for mode in ('success','retain'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix='onyx-entry-test-') as temp:
                root=Path(temp)
                archive=root/'fixture.zip'
                with zipfile.ZipFile(archive,'w') as package:
                    package.writestr('tools/onyx-recovery',engine)
                entry=root/'update-binary'
                source=(ROOT/'ci/recovery/update-binary.sh').read_text()
                source=source.replace('/tmp/onyx-install.',str(root/'onyx-install.'))
                entry.write_text(source)
                result=subprocess.run(['sh',str(entry),'3','1',str(archive)],
                    env=dict(os.environ,FIXTURE_ROOT=str(root),FIXTURE_MODE=mode),
                    text=True,capture_output=True,timeout=10)
                work=Path((root/'work-path').read_text())
                self.assertEqual(result.returncode,int(mode=='retain'),result.stdout+result.stderr)
                self.assertEqual(work.exists(),mode=='retain')
                if mode=='retain':
                    self.assertEqual((work/'original/boot.img').read_bytes(),b'verified original')

    def run_fixture(self, mode):
        with tempfile.TemporaryDirectory(prefix='onyx-installer-test-') as temp:
            root = Path(temp)
            package, work = root/'package', root/'work'
            for path in (package/'tools', work, root/'bin', root/'devices', root/'dev/block/by-name', root/'dev/block/mapper', root/'data'):
                path.mkdir(parents=True, exist_ok=True)
            baseline = {}
            for part in (*PARTS, 'vbmeta'):
                data = ('original '+part).encode().ljust(4096, b'.')
                path = root/'devices'/(part+'_a')
                path.write_bytes(data)
                baseline[path] = data
                folder = 'mapper' if part.endswith('dlkm') else 'by-name'
                (root/'dev/block'/folder/path.name).symlink_to(path)
            other = {}
            if mode.startswith('slot_'):
                for part in ('dtbo','vendor_boot','recovery','boot','vbmeta','init_boot','vbmeta_system','modem','xbl'):
                    if part in ('init_boot','vbmeta_system','modem','xbl'):
                        path=root/'devices'/(part+'_a');data=('original '+part).encode().ljust(4096,b'.')
                        path.write_bytes(data);baseline[path]=data
                        (root/'dev/block/by-name'/path.name).symlink_to(path)
                    if mode=='slot_partition_missing' and part=='recovery': continue
                    path=root/'devices'/(part+'_b')
                    firmware=part in ('modem','xbl')
                    data=(b'original '+part.encode() if firmware else b'older '+part.encode()).ljust(4096,b'.')
                    if mode=='slot_firmware_differs' and part=='modem': data=b'older modem'.ljust(4096,b'.')
                    path.write_bytes(data);other[path]=data
                    (root/'dev/block/by-name'/path.name).symlink_to(path)
            (root/'devices/super').write_bytes(b'super metadata')
            (root/'dev/block/by-name/super').symlink_to(root/'devices/super')
            # Successful installation must work with no persistent backup mount.
            (root/'mounts').write_text('')
            (root/'state.json').write_text(json.dumps({'writes': [], 'ro': {}}))
            for name in ('fake/busybox', 'recovery-guard', 'onyx-recovery'):
                p=package/'tools'/name;p.parent.mkdir(exist_ok=True);p.write_text(FAKE_TOOL);p.chmod(0o755)
            # Start Python only for the applets whose behaviour is simulated.
            p=package/'tools/busybox'
            p.write_text('#!/bin/sh\ncase "$1" in sync|df|blockdev|dd) exec "%s" "$@";; esac\nexec "$@"\n'%(package/'tools/fake/busybox'));p.chmod(0o755)
            for name in ('getprop','bootctl'):
                p=root/'bin'/name;p.write_text(FAKE_TOOL);p.chmod(0o755)
            source=(ROOT/'ci/recovery/install.sh').read_text()
            # The only device-type substitution lives in this test copy. The
            # shipped installer has no environment-controlled test bypass.
            old='is_block() { [ -b "$1" ]; }'
            self.assertEqual(source.count(old),1)
            source=source.replace(old,'is_block() { [ -f "$1" ]; }')
            source=source.replace('/dev/block',str(root/'dev/block')).replace('case "$source" in /dev/*)','case "$source" in '+str(root/'dev')+'/*)')
            source=source.replace('/proc/mounts',str(root/'mounts'))
            for name in ('data','cache','metadata'):
                source=source.replace('/'+name,str(root/name))
            script=package/'install.sh';script.write_text(source)
            (package/'kernel.json').write_text('{}')
            sums=''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(package).as_posix()+'\n' for p in sorted(package.rglob('*')) if p.is_file())
            (package/'SHA256SUMS').write_text(sums)
            env=dict(os.environ,ONYX_PACKAGE=str(package),ONYX_WORK=str(work),ONYX_BUSYBOX=str(package/'tools/busybox'),ONYX_GUARD_ACTIVE='1',OUTFD='1',FIXTURE_ROOT=str(root),FIXTURE_MODE=mode)
            env['PATH']=str(root/'bin')+':'+env['PATH']
            result=subprocess.run(['bash',str(script)],env=env,text=True,capture_output=True,timeout=45)
            state=json.loads((root/'state.json').read_text())
            if mode.startswith('slot_'):
                self.check_slot_result(mode,root,result,state,baseline,other)
                return
            if mode in ('success','unlocked_orange','unlocked_vbmeta','unlocked_consistent'):
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual([r['partition'] for r in state['writes']],[p+'_a' for p in PARTS])
                for path,data in baseline.items():
                    if path.name=='vbmeta_a': self.assertEqual(path.read_bytes(),data)
                    else: self.assertTrue(path.read_bytes().startswith(b'updated '))
                self.assertIn('No persistent backup was created',result.stdout)
                self.assertEqual(list((root/'data').iterdir()),[])
            elif mode=='rollback_failure':
                self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertIn('Rollback could not be fully verified',result.stdout)
                self.assertTrue((work/'retain-originals').is_file())
                for path,data in baseline.items():
                    self.assertEqual((work/'original'/(path.name[:-2]+'.img')).read_bytes(),data)
                    if path.name!='dtbo_a': self.assertEqual(path.read_bytes(),data)
                self.assertNotEqual((root/'devices/dtbo_a').read_bytes(),baseline[root/'devices/dtbo_a'])
            else:
                self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
                for path,data in baseline.items(): self.assertEqual(path.read_bytes(),data,result.stdout+result.stderr)
                if mode in ('write_failure','readback_failure'):
                    restored=[r['partition'] for r in state['writes'] if not r['update']]
                    self.assertEqual(restored,[p+'_a' for p in PARTS],result.stdout+result.stderr)
                    self.assertIn('Original images restored and verified',result.stdout)
                else: self.assertEqual(state['writes'],[],result.stdout+result.stderr)
            if mode!='rollback_failure': self.assertFalse((work/'retain-originals').exists())
            self.assertTrue(all(value==1 for value in state['ro'].values()))

    def check_slot_result(self,mode,root,result,state,baseline,other):
        text=result.stdout+result.stderr
        slots=state.get('slots',{})
        statics=('dtbo','vendor_boot','recovery','boot')
        in_place={'slot_firmware_differs':'firmware modem differs between slots','slot_partition_missing':'recovery_b is missing',
                  'slot_layout_unsupported':'live mapping: system_b','slot_no_space':'free super storage',
                  'slot_wrong_names':'did not confirm the running slot'}
        if mode in in_place:
            # The other slot is unusable: update the running one, as before.
            self.assertEqual(result.returncode,0,text)
            self.assertIn(in_place[mode],text)
            self.assertEqual([r['partition'] for r in state['writes']],[p+'_a' for p in PARTS])
            self.assertEqual(state['prepare'][-1],'prepare')
            self.assertEqual((slots['active'],slots['unbootable']),(0,[]))
            for path,data in other.items(): self.assertEqual(path.read_bytes(),data)
            return
        # Every slot installation leaves each running-slot byte alone.
        for path,data in baseline.items():
            if mode=='slot_running_changed' and path.name=='boot_a': continue
            self.assertEqual(path.read_bytes(),data,text)
        self.assertTrue(all(value==1 for value in state['ro'].values()),state['ro'])
        for name in ('modem_b','xbl_b'): self.assertEqual((root/'devices'/name).read_bytes(),other[root/'devices'/name])
        if mode=='slot_success':
            self.assertEqual(result.returncode,0,text)
            self.assertEqual(slots,{'active':1,'unbootable':[]})
            self.assertEqual([r['partition'] for r in state['writes']],
                [p+'_b' for p in ('vbmeta','init_boot','vbmeta_system',*statics)]+['super'])
            self.assertEqual(state['switched_after'],len(state['writes']))
            for part in statics: self.assertTrue((root/'devices'/(part+'_b')).read_bytes().startswith(b'updated '+part.encode()))
            for part in ('vbmeta','init_boot','vbmeta_system'): self.assertEqual((root/'devices'/(part+'_b')).read_bytes(),baseline[root/'devices'/(part+'_a')])
            self.assertIn('fastboot set_active a',text)
            self.assertEqual(state['prepare'],['prepare-slot'])
            return
        self.assertNotEqual(result.returncode,0,text)
        if mode in ('slot_already_switched','slot_hal_failure'):
            self.assertEqual(state['writes'],[])
            for path,data in other.items(): self.assertEqual(path.read_bytes(),data)
            return
        self.assertEqual(slots,{'active':0,'unbootable':[1]},text)
        self.assertIn('Slot _a was not changed and remains active',text)

    def test_slot_installation_switches_last_and_keeps_the_running_slot(self): self.run_fixture('slot_success')

    def test_unusable_other_slot_falls_back_without_touching_it(self):
        for mode in ('slot_firmware_differs','slot_partition_missing','slot_layout_unsupported','slot_no_space','slot_wrong_names'):
            with self.subTest(mode=mode): self.run_fixture(mode)

    def test_failed_slot_installation_keeps_the_running_slot_active(self):
        for mode in ('slot_already_switched','slot_hal_failure','slot_write_failure','slot_readback_failure','slot_apply_failure',
                     'slot_running_changed','slot_switch_failure','slot_switch_ignored'):
            with self.subTest(mode=mode): self.run_fixture(mode)

    def test_all_six_images_and_readback(self): self.run_fixture('success')

    def test_write_and_readback_failures_restore_the_complete_baseline(self):
        for mode in ('write_failure','readback_failure'):
            with self.subTest(mode=mode): self.run_fixture(mode)

    def test_failed_rollback_retains_verified_temporary_originals(self):
        self.run_fixture('rollback_failure')

    def test_explicit_unlocked_states_allow_installation(self):
        for mode in ('unlocked_orange','unlocked_vbmeta','unlocked_consistent'):
            with self.subTest(mode=mode): self.run_fixture(mode)

    def test_conflicting_missing_or_unknown_unlock_evidence_rejects_before_writes(self):
        for mode in ('no_unlock_evidence','locked_flash_orange','locked_vbmeta_orange',
                     'verified_green','verified_yellow','verified_red',
                     'unknown_flash','unknown_vbmeta','unknown_verified'):
            with self.subTest(mode=mode): self.run_fixture(mode)

    def test_preflight_failures_do_not_write_partitions(self):
        for mode in ('wrong_device','snapshot','space','shared_extents','prepare_failure','missing_image','corrupt_prepared','backup_failure','mapping_change'):
            with self.subTest(mode=mode): self.run_fixture(mode)


if __name__=='__main__': unittest.main()
