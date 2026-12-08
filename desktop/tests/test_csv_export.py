"""Export maximum CAN histories without truncating or accepting malformed data."""
import csv
import io
import json
import unittest
from can_scope.csv_export import HEADER, MAX_BRIDGE_PAYLOAD, MAX_ROWS, rows


class CsvExportTests(unittest.TestCase):
    def frame(self, **changes):
        result = dict(kind=1, id=0x1fffffff, flags=1, ext=True, rtr=False,
                      dlc=8, data=[255]*8, receivedAt=2**53-1, seq=0xffffffff)
        result.update(changes)
        return result

    def test_maximum_history_fits_bridge_and_exports_every_row(self):
        payload = json.dumps([self.frame()]*MAX_ROWS, separators=(',', ':'))
        bridge = json.dumps([payload], separators=(',', ':'))
        self.assertGreater(len(bridge), 2_000_000)  # Previous bridge rejected it.
        self.assertLessEqual(len(bridge), MAX_BRIDGE_PAYLOAD)
        stream = io.StringIO(newline='')
        writer = csv.writer(stream); writer.writerow(HEADER); writer.writerows(rows(payload))
        stream.seek(0); exported = list(csv.reader(stream))
        self.assertEqual(len(exported), MAX_ROWS+1)
        self.assertEqual(exported[0], HEADER)
        self.assertEqual(exported[-1], ['1', '1', '0x1fffffff', '1', '0', '0', '0', '0', '8',
                                      'FF FF FF FF FF FF FF FF', str(2**53-1), str(0xffffffff)])

    def test_remote_and_failure_frames_preserve_fields(self):
        remote = self.frame(kind=2, id=0x7ff, ext=False, rtr=True, dlc=8, data=[])
        failed = self.frame(kind=3, id=0, ext=False, dlc=0, data=[])
        result = rows(json.dumps([remote, failed]))
        self.assertEqual(result[0][:9], [2, 1, '0x7ff', 0, 1, 0, 0, 0, 8])
        self.assertEqual(result[1][:9], [3, 1, '0x0', 0, 0, 0, 0, 0, 0])
        self.assertEqual(rows(json.dumps([dict(failed, channel=None)]))[0][1], '')
        self.assertEqual(rows('[]'), [])

    def test_oversize_and_malformed_histories_fail(self):
        invalid = [None, '{}', json.dumps([self.frame()]*(MAX_ROWS+1)),
                   '[null]', json.dumps([self.frame(id=0x800, ext=False)]),
                   json.dumps([self.frame(data=[256]*8)]),
                   json.dumps([self.frame(data=[True]*8)]),
                   json.dumps([self.frame(data=[])]),
                   json.dumps([self.frame(dlc=9)]),
                   json.dumps([self.frame(seq=-1)]),
                   json.dumps([self.frame(receivedAt='=formula')]),
                   json.dumps([self.frame(ext=1)])]
        for payload in invalid:
            with self.subTest(payload_type=type(payload).__name__):
                with self.assertRaises(ValueError): rows(payload)

class CompactExportTests(unittest.TestCase):
    def payload(self):
        return dict(format='can-scope-csv',version=1,rows=[[0x1d,None,0x1fffffff,1,0,1,1,1,15,'ff'*64,2**53-1,0xffffffff]])

    def test_real_js_outer_bridge_to_python_csv_20000_fd_rows(self):
        import subprocess
        from pathlib import Path
        source = Path(__file__).resolve().parents[1]/'can_scope/desktop.js'
        # Execute the production encoder, onclick and the actual WebChannel Proxy.
        app = source.with_name('app.py').read_text(encoding='utf-8')
        proxy = next(line.strip() for line in app.splitlines() if 'window.CanAndroid=new Proxy' in line)
        script = r"""
const fs=require('fs'),vm=require('vm');
const source=fs.readFileSync(process.argv[1],'utf8');
const frame={kind:29,channel:null,id:0x1fffffff,ext:true,rtr:false,fd:true,brs:true,esi:true,dlc:15,data:Array(64).fill(255),receivedAt:Number.MAX_SAFE_INTEGER,seq:0xffffffff};
const button={};global.window=global;global.$=()=>button;global.frames=Array(20000).fill(frame);
global.desktopNative={call:(name,payload)=>process.stdout.write(payload)};
vm.runInThisContext(process.argv[2]);
global.invoke=(name,...args)=>window.CanAndroid[name](...args);
vm.runInThisContext(source.slice(0,source.indexOf('// Desktop-only additions.')));
vm.runInThisContext(source.split('\n').find(line=>line.includes("$('desktopCsv').onclick=")));
button.onclick();
"""
        wire = subprocess.check_output(['node','-e',script,str(source),proxy],text=True,encoding='utf-8')
        self.assertLess(len(wire.encode()),MAX_BRIDGE_PAYLOAD)
        value, = json.loads(wire)
        decoded = rows(value)
        self.assertEqual(len(decoded),MAX_ROWS)
        expected=[29,'','0x1fffffff',1,0,1,1,1,15,' '.join(['FF']*64),2**53-1,0xffffffff]
        self.assertTrue(all(row==expected for row in decoded))
        output=io.StringIO(newline='');writer=csv.writer(output);writer.writerow(HEADER);writer.writerows(decoded)
        output.seek(0);exported=list(csv.reader(output))
        self.assertEqual(len(exported),20001);self.assertEqual(exported[-1],list(map(str,expected)))
        print('Compact 20k x 64B FD full bridge bytes:',len(wire.encode()))

    def test_strict_compact_validation(self):
        import copy
        good=self.payload()
        self.assertEqual(rows(good)[0][1],'')
        for index,value in [(0,True),(1,0),(2,0x20000000),(3,True),(4,2),(5,'1'),(8,16),
                            (9,'gg'),(9,'f'),(9,'ff '*64),(10,None),(10,float('inf')),(11,-1)]:
            bad=copy.deepcopy(good);bad['rows'][0][index]=value
            with self.subTest(index=index,value=value),self.assertRaises(ValueError):rows(bad)
        for changes in [dict(version=True),dict(version=2),dict(format='other'),dict(rows=[[]]),dict(rows=good['rows']*(MAX_ROWS+1))]:
            with self.assertRaises(ValueError):rows(dict(good,**changes))
        for index in (4,):
            bad=copy.deepcopy(good);bad['rows'][0][index]=1
            with self.assertRaises(ValueError):rows(bad)

    def test_atomic_write_retains_destination_on_failure(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from can_scope.csv_export import write_atomic
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'out.csv';target.write_text('original',encoding='utf-8')
            with patch('can_scope.csv_export.os.replace',side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):write_atomic(target,self.payload())
            self.assertEqual(target.read_text(encoding='utf-8'),'original');self.assertEqual(list(Path(folder).iterdir()),[target])
            with self.assertRaises(ValueError):write_atomic(target,{'version':9})
            self.assertEqual(target.read_text(encoding='utf-8'),'original')
            write_atomic(target,self.payload())
            with target.open(encoding='utf-8-sig',newline='') as stream:
                self.assertEqual(list(csv.reader(stream))[1][1],'')

    def test_worker_bounded_and_close_suppresses_callback(self):
        import threading
        from unittest.mock import patch
        from can_scope.csv_export import ExportWorker
        entered,release=threading.Event(),threading.Event();calls=[]
        def write(*args):entered.set();release.wait(3)
        worker=ExportWorker()
        self.assertFalse(worker.busy)
        with patch('can_scope.csv_export.write_atomic',side_effect=write):
            future=worker.submit('unused',self.payload(),lambda *args:calls.append(args))
            self.assertTrue(entered.wait(1))
            self.assertTrue(worker.busy)
            with self.assertRaises(ValueError):worker.submit('other',self.payload(),lambda *_:None)
            worker.close();release.set();future.result(3)
            worker._pool.shutdown(wait=True)
        self.assertEqual(calls,[])
        self.assertTrue(worker.busy)
        with self.assertRaises(ValueError):worker.submit('other',self.payload(),lambda *_:None)

    def test_busy_or_closed_export_never_opens_save_dialog(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from can_scope import app
        from can_scope.csv_export import ExportWorker
        worker=ExportWorker();window=SimpleNamespace(csv_worker=worker)
        try:
            with patch.object(app.QFileDialog,'getSaveFileName',return_value=('','')) as dialog:
                app.Window.file_action(window,1,'exportCsv',[self.payload()])
                self.assertEqual(dialog.call_count,1);dialog.reset_mock()
                worker._active=True
                with self.assertRaises(ValueError):app.Window.file_action(window,1,'exportCsv',[self.payload()])
                worker._active=False;worker.close()
                with self.assertRaises(ValueError):app.Window.file_action(window,1,'exportCsv',[self.payload()])
                dialog.assert_not_called()
        finally:worker.close()

    def test_worker_accepts_next_export_after_completion(self):
        import threading
        from unittest.mock import patch
        from can_scope.csv_export import ExportWorker
        worker=ExportWorker();done=threading.Event()
        try:
            with patch('can_scope.csv_export.write_atomic'):
                for _ in range(2):
                    done.clear()
                    worker.submit('unused',self.payload(),lambda *_:done.set())
                    self.assertTrue(done.wait(1));self.assertFalse(worker.busy)
        finally:worker.close()

    def test_production_onclick_reports_encoder_failure_once(self):
        import subprocess
        from pathlib import Path
        source=Path(__file__).resolve().parents[1]/'can_scope/desktop.js'
        script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(process.argv[1],'utf8'),button={},messages=[];
global.$=()=>button;global.frames=null;
global.invoke=()=>{throw Error('unexpected bridge call')};global.toast=m=>messages.push(m);
vm.runInThisContext(source.slice(0,source.indexOf('// Desktop-only additions.')));
vm.runInThisContext(source.split('\n').find(line=>line.includes("$('desktopCsv').onclick=")));
button.onclick();assert.equal(messages.length,1);assert(messages[0]);
assert.notEqual(messages[0],'unexpected bridge call');
"""
        subprocess.run(['node','-e',script,str(source)],check=True)
