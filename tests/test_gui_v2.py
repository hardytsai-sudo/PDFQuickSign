"""GUI integration tests: real PDF UI with explicitly mocked Windows credentials."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
import pymupdf
from PIL import Image, ImageDraw
from signoff_v2 import verify_evidence_pdf

class GUIADBackend:
    def eligibility(self): return {'status':'no_certificate'}
    def verify(self,payload,cms): return {'valid':False}


def test_first_and_second_gui_sequential(monkeypatch):
    from quick_sign import QuickSign
    import windows_ca
    with tempfile.TemporaryDirectory() as td:
        rootdir=Path(td)
        monkeypatch.setenv('APPDATA',td)
        src=rootdir/'iso.pdf'
        with pymupdf.open() as pdf:
            pdf.new_page(width=595,height=842).insert_text((60,80),'ISO TEST DOCUMENT',fontsize=14)
            pdf.save(src)
        sign=rootdir/'signature.png'
        im=Image.new('RGBA',(330,140),(255,255,255,0))
        ImageDraw.Draw(im).line((20,70,280,100),fill=(0,0,0,255),width=8)
        im.save(sign)
        monkeypatch.setattr(windows_ca,'WindowsCertificateBackend',GUIADBackend)
        root=tk.Tk()
        try:
            app=QuickSign(root,dnd_available=False)
            app.output_dir.set(td)
            app.signature_path.set(str(sign))
            app.profiles[app.profile_choice.get()]['signature_path']=str(sign)
            app.restore_signature()
            assert app.signature is not None
            assert app.add_file(str(src))
            item=app.files[str(src)]
            item['positions'][0]=[{'sx':.42,'sy':.54,'profile':app.profile_choice.get()}]
            identity={'source':'windows_process_token','account':'COMPANY\\first',
                      'sid':'S-1-5-21-1-2-3-1001','upn':'first@company.example'}
            with patch('audit_evidence.windows_logon_identity',return_value=identity),\
                 patch('quick_sign.messagebox.askyesno',return_value=True),\
                 patch('quick_sign.simpledialog.askstring',return_value='審閱'),\
                 patch('quick_sign.messagebox.showinfo') as info,\
                 patch('quick_sign.messagebox.showerror') as err:
                app.confirm_document_signoff()
            assert not err.called, err.call_args
            sealed=app.confirmed_outputs[str(src)][0]
            assert verify_evidence_pdf(sealed,ca_backend=GUIADBackend())['valid']
            # Outlook should attach the confirmed evidence PDF, never the
            # unsigned autosave draft (and must never send automatically).
            app.outlook_session=('entry-id','store-id',[str(src)])
            with patch('outlook_bridge.create_reply_draft') as reply, \
                 patch('quick_sign.messagebox.showerror') as reply_error:
                app.save_and_reply(False)
            assert not reply_error.called, reply_error.call_args
            assert reply.call_args.args[2] == [sealed]
            app.reply_draft_opened=False
            item['positions'][0][0]['sx'] += .04
            with patch('outlook_bridge.create_reply_draft') as blocked, \
                 patch('quick_sign.messagebox.showerror') as rejection:
                app.save_and_reply(False)
            assert not blocked.called and rejection.called
            item['positions'][0][0]['sx'] -= .04
            assert app.add_file(sealed)
            item2=app.files[sealed]
            item2['positions'][0]=[{'sx':.6,'sy':.62,'profile':app.profile_choice.get()}]
            assert app.save_one(sealed) is not None  # Formal evidence must not vanish.
            identity2={'source':'windows_process_token','account':'COMPANY\\second',
                       'sid':'S-1-5-21-1-2-3-1002','upn':'second@company.example'}
            with patch('audit_evidence.windows_logon_identity',return_value=identity2),\
                 patch('quick_sign.messagebox.askyesno',return_value=True),\
                 patch('quick_sign.simpledialog.askstring',return_value='核准'),\
                 patch('quick_sign.messagebox.showinfo'),\
                 patch('quick_sign.messagebox.showerror') as err2:
                app.confirm_document_signoff()
            assert not err2.called, err2.call_args
            sealed2=app.confirmed_outputs[sealed][0]
            check=verify_evidence_pdf(sealed2,ca_backend=GUIADBackend())
            assert check['valid'] and len(check['events'])==2
            assert check['events'][0]['account']=='COMPANY\\first'
            assert check['events'][1]['account']=='COMPANY\\second'
            assert app._signoff_revision(sealed)==app.confirmed_outputs[sealed][1]
        finally:
            root.destroy()


def test_gui_auto_adobe_first_ca_then_second_ca_incremental(monkeypatch):
    """Real Tk operations, real detached RSA CMS, simulated Windows identity only."""
    from quick_sign import QuickSign
    from test_adobe_signature import LocalTestCertificate
    from adobe_signature import count_adobe_signatures, _verify_structure
    import windows_ca
    from unittest.mock import patch

    class GUICertificate(LocalTestCertificate):
        def verify(self, payload, signature):
            report = super().verify(payload, signature)
            report.update({'upn': self.upn, 'thumbprint': 'localtest'})
            return report

    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        monkeypatch.setenv('APPDATA', td)
        src = folder / 'iso-ca.pdf'
        with pymupdf.open() as doc:
            doc.new_page().insert_text((60, 80), 'ISO document multi CA')
            doc.save(src)
        signature = folder / 'signature.png'
        im = Image.new('RGBA', (300, 120), (255, 255, 255, 0))
        ImageDraw.Draw(im).line((30, 40, 240, 95), fill=(0, 0, 0, 255), width=8)
        im.save(signature)
        backend = GUICertificate()
        monkeypatch.setattr(windows_ca, 'WindowsCertificateBackend', lambda: backend)
        identity = {'source': 'windows_process_token', 'account': 'COMPANY\\signer',
                    'sid': 'S-1-5-21-1-2-3-2021', 'upn': backend.upn}
        root = tk.Tk()
        try:
            app = QuickSign(root, dnd_available=False)
            app.output_dir.set(td)
            app.signature_path.set(str(signature))
            app.profiles[app.profile_choice.get()]['signature_path'] = str(signature)
            app.restore_signature()
            assert app.add_file(str(src))
            app.files[str(src)]['positions'][0] = [
                {'sx': .4, 'sy': .6, 'profile': app.profile_choice.get()}]
            with patch('audit_evidence.windows_logon_identity', return_value=identity), \
                 patch('quick_sign.messagebox.askyesno', return_value=True), \
                 patch('quick_sign.simpledialog.askstring', return_value='審閱'), \
                 patch('quick_sign.messagebox.showinfo'), \
                 patch('quick_sign.messagebox.showerror') as failed:
                app.confirm_document_signoff()
            assert not failed.called, failed.call_args
            signed_first = app.confirmed_outputs[str(src)][0]
            assert count_adobe_signatures(signed_first) == 1
            assert verify_evidence_pdf(signed_first, ca_backend=backend)['valid']
            assert app.add_file(signed_first)
            # Original page stamps are intentionally absent: add a new approval
            # signature without re-rendering the previously signed PDF.
            assert not any(app.files[signed_first]['positions'].values())
            with patch('audit_evidence.windows_logon_identity', return_value=identity), \
                 patch('quick_sign.messagebox.askyesno', return_value=True), \
                 patch('quick_sign.simpledialog.askstring', return_value='核准'), \
                 patch('quick_sign.messagebox.showinfo'), \
                 patch('quick_sign.messagebox.showerror') as failed:
                app.confirm_document_signoff()
            assert not failed.called, failed.call_args
            final_files = list(folder.glob('*_Adobe_CA.pdf'))
            second_files = [f for f in final_files if f.name != Path(signed_first).name]
            assert second_files, [f.name for f in final_files]
            signed_second = second_files[-1]
            assert signed_second.read_bytes().startswith(Path(signed_first).read_bytes())
            assert _verify_structure(signed_second.read_bytes(), ca_backend=backend)['count'] == 2
            assert '不可' in app.save_one(signed_first)
        finally:
            root.destroy()
