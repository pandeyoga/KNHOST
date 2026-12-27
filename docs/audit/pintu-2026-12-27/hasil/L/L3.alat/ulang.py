import os,json,re
src=open(os.environ['KERJA']+'/L3/sambung2.py').read().split("kot=json.load(open(K+'kotak2.json'))")[0]
exec(src)
exec("def naik"+open(os.environ['KERJA']+'/L3/sambung2.py').read().split("def naik")[1].split("\nn=0\n")[0])
kot=json.load(open(K+'kotak4b.json'));n=0
for k in kot:
    if k['gol']=='tampilan' or k['kirim']: continue
    if not k.get('kunciPasti'): k['kunci']=perluas(kunci(k),k['berkas'])
    h=cocok(k['kunci'],k['berkas']) if k['kunci'] else []
    s={}
    for a,f,_,x,b,lv,key in h: s.setdefault(a,{'aksi':a,'isian':f,'dari':f'{x}:{b}','lv':lv,'via':key})
    if not s:
        ks=k['kunci']
        for lv,bs in enumerate(naik(k['berkas'])):
            for x in bs:
                for p in perb.get(x,[]):
                    for a in p['aksi']:
                        for z in sk.get(a,{}).get('isian',{}):
                            if z.split('.')[-1] in ks and len(z.split('.')[-1])>2: s.setdefault(a,{'aksi':a,'isian':z,'dari':f"{x}:{p['baris']}",'lv':lv,'via':'nama'})
            if s: break
    if s: k['kirim']=list(s.values())[:12];k['gol']='kirim';n+=1
json.dump(kot,open(K+'kotak4.json','w'),ensure_ascii=False)
import collections;print(n,collections.Counter(k['gol'] for k in kot))
