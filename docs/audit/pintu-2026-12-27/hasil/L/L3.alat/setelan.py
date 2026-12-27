import os,sys,json
sys.path.insert(0,'/home/user/KNHOST/backend')
for l in open(os.environ['KN_ENV']):
    if '=' in l and not l.startswith('#'):
        k,v=l.strip().split('=',1); os.environ.setdefault(k,v.strip('"'))
import server, config_registry as c
R=None
for n in dir(c):
    v=getattr(c,n)
    if n=="_REGISTRY": R=v
out=[]
for k,e in R.items():
    g=(lambda a: e.get(a) if isinstance(e,dict) else getattr(e,a,None))
    out.append({'key':k,'label':g('label'),'group':g('group'),'type':g('type'),'help':(g('help') or '')[:200]})
json.dump(out,open(os.environ['KERJA']+'/L3/setelan.json','w'),ensure_ascii=False)
print(len(out))
