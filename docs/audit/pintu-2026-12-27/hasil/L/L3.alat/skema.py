import os,sys,json,inspect
sys.path.insert(0,'/home/user/KNHOST/backend')
for l in open(os.environ['KN_ENV']):
    if '=' in l and not l.startswith('#'):
        k,v=l.strip().split('=',1); os.environ.setdefault(k,v.strip('"'))
os.chdir('/home/user/KNHOST/backend')
import server
from fastapi.routing import APIRoute
from pydantic import BaseModel
import typing
aksi={(json.loads(l)['metode'],json.loads(l)['alamat']):json.loads(l) for l in open(os.environ['AUDIT']+'/daftar/server_aksi.jsonl')}
def urai(t,d=0):
    out={}
    def model_of(a):
        o=typing.get_origin(a)
        if inspect.isclass(a) and not o:
            try:
                if issubclass(a,BaseModel): return a
            except TypeError: pass
            return None
        for x in typing.get_args(a):
            m=model_of(x)
            if m: return m
    m=model_of(t)
    if not m: return {}
    for n,f in m.model_fields.items():
        al=f.alias or n
        out[al]={'wajib':f.is_required(),'tipe':str(f.annotation)[:80],'bawaan':None if f.is_required() else repr(f.default)[:40]}
        if d<3:
            s=urai(f.annotation,d+1)
            for k,v in s.items(): out[al+'[].'+k]=v
    return out
hasil=[];nob=0
for r in server.app.routes:
    if not isinstance(r,APIRoute): continue
    for me in r.methods:
        if me=='GET' : continue
        a=aksi.get((me,r.path))
        if not a: print('??',me,r.path); continue
        f={}; mode=[]
        dep=r.dependant
        for p in dep.body_params:
            ann=p.field_info.annotation if hasattr(p,'field_info') else p.type_
            cls=type(p.field_info).__name__
            u=urai(ann)
            if u:
                emb=len(dep.body_params)>1
                for k,v in u.items(): f[(p.alias+'.' if emb else '')+k]=v
                mode.append('model')
            else:
                f[p.alias]={'wajib':p.required,'tipe':(cls+':'+str(ann))[:80],'bawaan':None}
                mode.append(cls+':'+str(ann)[:30])
        for p in dep.query_params:
            f[p.alias]={'wajib':p.required,'tipe':'query','bawaan':None if p.required else repr(p.default)[:40]}
        hasil.append({'id':a['id'],'metode':me,'alamat':r.path,'kode':a['kode'],'mode':mode,'isian':f})
json.dump(hasil,open(os.environ['KERJA']+'/L3/skema.json','w'),ensure_ascii=False,indent=0)
print(len(hasil),sum(len(h['isian']) for h in hasil),sum(1 for h in hasil if any('dict' in m.lower() for m in h['mode'])), sum(1 for h in hasil if not h['isian']))
