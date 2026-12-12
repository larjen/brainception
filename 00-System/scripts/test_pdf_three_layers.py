import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from bank_schema import term
from text_check import digest
from pdf_three_layers import apply_review,build,dump,prepare,record_failure
from ocr_image import offline,model_files

class PDFTests(unittest.TestCase):
    def review(self,text,**kw):
        return dict(source_sha256='s',raw_text_sha256=digest(text),page=1,reviewer='Tester',date='2026-11-02',status=term('checked'),issues=[],changes=[],reading_sha256=digest(text),**kw)
    def test_false_or_stale_reviews_rejected(self):
        text='Not 15, but −1.5 %.';r=self.review(text)
        for key,bad in [('source_sha256','x'),('raw_text_sha256','x'),('reading_sha256','x'),('page',2)]:
            with self.assertRaises(ValueError):apply_review(text,{**r,key:bad},'s',digest(text),1)
        with self.assertRaises(ValueError):apply_review(text,{**r,'issues':['Unresolved table']},'s',digest(text),1)
    def test_ambiguous_removal_rejected(self):
        text='Footnote\nFootnote';r=self.review(text)
        r['changes']=[dict(before='Footnote',after='',reason='Repeated')]
        with self.assertRaises(ValueError):apply_review(text,r,'s',digest(text),1)
    def test_exact_correction_preserves_raw_and_negation(self):
        raw='Running header\nNot 15, but −1.5 %.\nFootnote: n=63.';r=self.review(raw)
        r['changes']=[dict(before='Running header\n',after='',reason='Repeated, kept as metadata')]
        after=raw.replace('Running header\n','');r['reading_sha256']=digest(after)
        text,_,_,_=apply_review(raw,r,'s',digest(raw),1)
        self.assertEqual(text,'Not 15, but −1.5 %.\nFootnote: n=63.')
        self.assertTrue(raw.startswith('Running header'))
    def test_drafts_and_partial_documents_are_never_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'original.pdf').write_bytes(b'fake-PDF');sh=digest(b'fake-PDF')
            dump(p/'raw-pdf.json',dict(source_sha256=sh,pages=[dict(page=1,text='Text'),dict(page=2,text='Other')]))
            before=(p/'raw-pdf.json').read_bytes()
            _,m=build(p,[1]);self.assertEqual(m['coverage'],term('excerpt'));self.assertEqual(m['not_in_reading'],[2])
            _,m=build(p,[1,2]);self.assertEqual(m['coverage'],term('partial'))
            self.assertEqual((p/'raw-pdf.json').read_bytes(),before)
            (p/'original.pdf').write_bytes(b'changed')
            with self.assertRaises(ValueError):build(p,[1])
    def test_models_missing_fails_before_any_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):model_files([Path(tmp)/'missing.onnx'])
    def test_python_network_block_restores_socket(self):
        original=socket.create_connection
        with offline():
            with self.assertRaises(RuntimeError):socket.create_connection(('example.org',443))
        self.assertIs(socket.create_connection,original)
    def test_crash_keeps_incomplete_raw_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'ocr.json';p.write_bytes(b'{partial raw')
            record_failure(p,{'error':'process-exit-139'})
            self.assertEqual((p.parent/'ocr.json.incomplete').read_bytes(),b'{partial raw')
            self.assertEqual(json.loads(p.read_text(encoding='utf-8'))['error'],'process-exit-139')

    def test_output_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'raw.json';dump(p,{'raw':'original'})
            with self.assertRaises(FileExistsError):dump(p,{'raw':'changed'})
            self.assertEqual(json.loads(p.read_text(encoding='utf-8')),{'raw':'original'})
    def test_model_setup_does_not_download_without_permission(self):
        from ocr_model_check import ensure
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);manifest=p/'models.json'
            dump(manifest,{'files':[dict(language='eng',sha256=digest(b'model'),url='https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/pin/eng.traineddata')]})
            with patch('urllib.request.urlopen') as network:
                with self.assertRaises(ValueError):ensure(manifest,p/'models')
                network.assert_not_called()
            (p/'models').mkdir();target=p/'models/eng.traineddata';target.write_bytes(b'wrong')
            with self.assertRaises(ValueError):ensure(manifest,p/'models',True)
            self.assertEqual(target.read_bytes(),b'wrong')

    def test_prepare_preserves_pdf_and_handles_whole_document(self):
        try:
            from pypdf import PdfWriter
        except ImportError:self.skipTest('PDF dependencies not installed')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);pdf=p/'test.pdf';writer=PdfWriter();writer.add_blank_page(100,100);writer.add_blank_page(100,100)
            with pdf.open('wb') as f:writer.write(f)
            before=pdf.read_bytes();prepare(pdf,p/'out',[2],{},72)
            self.assertEqual(before,(p/'out/original.pdf').read_bytes())
            self.assertEqual(len(json.loads((p/'out/raw-pdf.json').read_text(encoding='utf-8'))['pages']),2)
            with self.assertRaises(FileExistsError):prepare(pdf,p/'out',[2],{},72)
            self.assertEqual(before,pdf.read_bytes())

if __name__=='__main__':unittest.main()
