"""Local-only ingest and semantic search. The user selects paths in the native picker."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from personal import ROOT,database,option,OWNER
from life import Life,SENSITIVE

def python(env):
    return str(ROOT/'runtime'/env/('Scripts/python.exe' if os.name=='nt' else 'bin/python'))

def read(m):
    import numpy as np
    from PIL import Image
    from library_store import pages
    engine=None
    def recognize(im):
        nonlocal engine
        from rapidocr_onnxruntime import RapidOCR
        if im.width*im.height>24000000:raise ValueError('图片过大')
        im.thumbnail((1800,1800))
        if engine is None:engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
        rows,_=engine(np.array(im.convert('RGB'))[:,:,::-1].copy())
        return ' '.join(r[1] for r in rows or [] if r[2]>.48)
    if m.get('pixels'):
        import io,base64
        im=Image.open(io.BytesIO(base64.b64decode(m['pixels'],validate=True)))
        return recognize(im)
    file=Path(m['file'])
    if not file.is_file() or not 0<file.stat().st_size<=8*1024**2:raise ValueError('只支持 8 MB 以内的本机文档和图片')
    ext=file.suffix.lower()
    raw=file.read_bytes()
    chunks=[]
    if ext in ('.jpeg','.jpg','.png','.webp','.bmp'):
        chunks=pages('image.txt',recognize(Image.open(file)).encode())
    else:
        chunks=pages(file.name,raw)
        if ext=='.pdf':
            import pypdfium2 as pdf
            doc=pdf.PdfDocument(raw)
            seen={p for p,_ in chunks}
            for i in range(min(16,len(doc))):
                if i+1 in seen:continue
                page=doc[i]
                scale=min(2,1800/max(page.get_size()))
                body=recognize(page.render(scale=scale).to_pil())
                chunks.extend((i+1,b) for _,b in pages('ocr.txt',body.encode()))
                page.close()
            doc.close()
    return dict(id=hashlib.sha256(raw).hexdigest(),name=file.name,chunks=[(p,b) for p,b in chunks if not SENSITIVE.search(b)][:120])

def vectors(m):
    import numpy as np
    from fastembed import TextEmbedding
    model=TextEmbedding('BAAI/bge-small-zh-v1.5',cache_dir=str(ROOT/'runtime/embeddings'),local_files_only=True,threads=3)
    db=database()
    try:
        if 'chunks' in m:
            chunks=m['chunks']
            if not chunks:raise ValueError('未提取到可索引的正文')
            rows=[(m['id'],p,b,v.astype('<f4').tobytes()) for (p,b),v in zip(chunks,model.embed([r[1] for r in chunks],batch_size=8))]
            with db:
                if db.execute('SELECT count(*) FROM documents').fetchone()[0]>=30:raise ValueError('最多 30 份本机资料')
                db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?)',(m['id'],m['name'],int(time.time())))
                db.executemany('INSERT INTO segments VALUES(?,?,?,?)',rows)
            return dict(indexed=len(rows))
        if m.get('agent') and not Life(db).prefs(OWNER)['model']:raise ValueError('工作台未授权模型检索')
        query=m['q'].strip()[:200]
        if not query:raise ValueError('查询不能为空')
        q=next(iter(model.query_embed(query)))
        hits=[]
        for name,p,b,v in db.execute('SELECT d.name,s.page,s.body,s.vec FROM documents d JOIN segments s ON s.doc=d.id'):
            score=float(q@np.frombuffer(v,dtype='<f4'))
            hits.append(dict(name=name,page=p,excerpt=b[:300],score=round(score,3)))
        return dict(hits=sorted(hits,key=lambda x:-x['score'])[:5])
    finally:db.close()

def child(env,mode,m):
    p=subprocess.run([python(env),'-B','-X','utf8',__file__,mode],input=json.dumps(m).encode(),capture_output=True,
        timeout=115,env=dict(os.environ,HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1'),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:raise ValueError('本机模型未就绪或资料读取失败')
    value=json.loads(p.stdout.splitlines()[-1])
    if isinstance(value,dict) and value.get('error'):raise ValueError(value['error'])
    return value

def run(m):
    if len(sys.argv)>1:return read(m) if sys.argv[1]=='read' else vectors(m)
    if 'pixels' in m:return dict(text=child('sense-env','read',m))
    if 'file' in m:m=child('sense-env','read',m)
    return child('memory-env','vectors',m)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    try:print(json.dumps(run(json.loads(sys.stdin.buffer.readline(16777216))),ensure_ascii=False))
    except Exception as ex:print(json.dumps(dict(error=str(ex) if type(ex)==ValueError and not str(ex).isascii() else '读取失败，请检查本机模型与文件')))
