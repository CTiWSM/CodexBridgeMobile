import unittest, tempfile, uuid, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import output_files as of

class TestResults(unittest.TestCase):
    def test_drive_aliases(self):
        for link in [r'file:///D:/A%20B/report.html#plot',r'D:\A B\report.html',r'sandbox:/D:/A%20B/report.html',r'\\?\D:\A B\report.html',r'/D:/A B/report.html:42:3']:
            self.assertEqual(of.local_target(link,r'D:\A B'),r'D:\A B\report.html')
        self.assertEqual(of.references('[A](A B/report.html)',r'D:\qa')[0]['path'],r'D:\qa\A B\report.html')
        self.assertEqual(of.references('Report: [web](https://site.invalid/a.html)',r'D:\qa'),[])
        self.assertIsNone(of.local_target(r'file://otherhost/share/abc.html',r'D:\qa'))
        self.assertIsNone(of.local_target(r'sandbox:/mnt/data/x.html',r'D:\qa'))
        self.assertIsNone(of.local_target(r'../dir/x.md',r'D:\qa'))

    def test_lost_key_and_moved_file(self):
        tid=str(uuid.uuid4())
        class Desk:
            def allowed(self,t):
                if t!=tid:raise of.BridgeFault('DENIED')
        with tempfile.TemporaryDirectory() as d:
            from unittest.mock import patch
            with patch.object(of,'HOME',Path(d)):
                folder=Path(d)/'Attachments';folder.mkdir()
                f=folder/'report.html';f.write_text('OK')
                first=of.Outputs(Desk());second=of.Outputs(Desk())
                entry=lambda store:store.add(tid,'turn1','answer',path=str(f))
                original=entry(first);renew=entry(second)
                self.assertNotEqual(original['key'],renew['key'])
                self.assertEqual(original['ref'],renew['ref'])
                with self.assertRaisesRegex(of.BridgeFault,'OUTPUT_EXPIRED'):second.resolve(tid,original['key'])
                with self.assertRaisesRegex(of.BridgeFault,'DENIED'):second.resolve(str(uuid.uuid4()),renew['key'])
                self.assertEqual(second.preview(tid,renew['key'],'text',0)[0],b'OK')
                f.write_text('UPDATED')
                with self.assertRaisesRegex(of.BridgeFault,'OUTPUT_CHANGED'):second.preview(tid,renew['key'],'text',0)
                replacement=entry(second)
                self.assertEqual(renew['ref'],replacement['ref'])
                self.assertNotEqual(renew['version'],replacement['version'])
                f.unlink()
                self.assertEqual(entry(second)['issue'],'OUTPUT_MISSING')
