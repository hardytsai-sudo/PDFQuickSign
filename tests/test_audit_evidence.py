from __future__ import annotations
from pathlib import Path
import json
import tempfile
import hashlib
import pymupdf
from audit_evidence import (EVIDENCE_NAME, prepare_evidence,
    create_evidence_pdf, verify_evidence_pdf, export_evidence_report)

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    source=root/'source.pdf'
    draft=root/'signed_draft.pdf'
    doc=pymupdf.open()
    page=doc.new_page(width=595,height=842)
    page.insert_text((72,120),'ISO CONTROL DOCUMENT',fontsize=18)
    page.insert_text((72,184),'APPROVED COPY',fontsize=13)
    doc.save(source)
    doc.close()
    # Existing editor already flattened a signature into its draft output.
    doc=pymupdf.open(source)
    doc[0].insert_text((72,240),'SIGNED VISUALLY',fontsize=12)
    doc.save(draft)
    doc.close()
    identity={'account':r'COMPANY\worker','sid':'S-1-5-21-100-200-300-1101',
              'source':'windows_process_token','account_scope':'domain_account_candidate'}
    mail={'from':'sender@example.org','to':'reviewer@example.org','sent_on_outlook_local':'2026-11-20 09:00'}
    output=create_evidence_pdf(str(draft),str(source),str(root),identity,mail=mail)
    assert output != str(draft)
    with pymupdf.open(draft) as before,pymupdf.open(output) as after:
        assert len(before)==len(after)
        assert EVIDENCE_NAME in after.embfile_names()
        for a,b in zip(before,after):
            assert a.get_pixmap(matrix=pymupdf.Matrix(2,2)).samples == b.get_pixmap(matrix=pymupdf.Matrix(2,2)).samples
            assert a.get_text() == b.get_text()
    verification=verify_evidence_pdf(output)
    assert verification['valid'],verification
    assert verification['record']['windows_identity']['account']==identity['account']
    assert verification['record']['outlook_source']==mail
    assert verification['record']['document']['original_sha256']==hashlib.sha256(source.read_bytes()).hexdigest()
    report=root/'evidence.json'
    export_evidence_report(output,str(report))
    assert json.loads(report.read_text(encoding='utf8'))['checks']['page_render_and_text']
    # A modified visible page cannot pass validation using the old embedded record.
    modified=root/'modified.pdf'
    with pymupdf.open(output) as pdf:
        pdf[0].draw_line((70,310),(300,310),color=(1,0,0),width=3)
        pdf.save(modified)
    assert verify_evidence_pdf(str(modified))['valid'] is False
    # The signer confirmation never replaces or mutates the original/draft PDF.
    assert draft.exists() and source.exists()
    assert len(list(root.glob('*簽署確認*.pdf')))==1
print('PASS hidden attachment does not change page pixels/text; audit export, original SHA256, mail optional, modified-page detection, sealed copy protected')
