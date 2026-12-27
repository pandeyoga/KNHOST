import json,re,os,collections
K=os.environ['KERJA']+'/L3/'
kot=json.load(open(K+'kotak.json'));pg=json.load(open(K+'pangg.json'));imp=json.load(open(K+'imp.json'))
sk={x['id']:x for x in json.load(open(K+'skema.json'))}
perb=collections.defaultdict(list)
for p in pg: perb[p['berkas']].append(p)
cb=collections.defaultdict(list)
for c in json.load(open(K+'cb.json')): cb[c['berkas']]+=c['kunci']
maju=collections.defaultdict(set)
for t,ds in imp.items():
    for d in ds: maju[d].add(t)
TEMBUS=re.compile(r'^(AppViewRouter|App|appViewImports|index|config/|context/|components/(ui|Command))')
AB=re.compile(r"^(true|false|null|undefined|e|v|x|r|s|Number|String|trim|value|target|useState|Math|Boolean|parseDecimal|parseFloat|toFixed|map|filter|length|id|form|f|row|item|data|state|d|i|it|l|line|a|b|n|t|o|p|c|g|k|m)$")
SETR=re.compile(r"""(?:set\w*|ubah\w*|upd\w*|patch\w*|change\w*|isi\w*|ganti\w*|tulis\w*|put\w*|on\w*|edit\w*|u|up|field|bind|h|s|S|F|setF)\(\s*(?:[\w.\[\]]+\s*,\s*)?["'](\w+)["']""")
OBJ=re.compile(r"[{,]\s*(\w+)\s*:")
def kunci(k):
    r=[]
    v=k['nilai']
    for m in re.finditer(r"([A-Za-z_$][\w$]*)((?:\??\.[A-Za-z_]\w*|\??\.?\[[^\]]*\])*)",v):
        akar,ek=m.group(1),m.group(2)
        ek=[x for x in re.findall(r"\.([A-Za-z_]\w*)",ek) if not re.match(r"^(trim|toString|length|join|map|filter|replace|includes|has|slice|find|get|value)$",x)]
        q=re.search(r"""\[["'](\w+)["']\]""",m.group(2) or '')
        if q: r.append(q.group(1))
        if ek: r.append(ek[-1])
        elif not AB.match(akar): r.append(akar)
        break_=False
    for m in SETR.finditer(k['ubah']): r.append(m.group(1))
    for m in OBJ.finditer(k['ubah']): r.append(m.group(1))
    m=re.match(r"^\s*set([A-Z]\w*)\s*$",k['ubah'])
    if m: r.append(m.group(1)[0].lower()+m.group(1)[1:])
    m=re.search(r"\bset([A-Z]\w*)\(\s*(?:e\.target|v|x|Number|String|val|e\b)",k['ubah'])
    if m: r.append(m.group(1)[0].lower()+m.group(1)[1:])
    out=[]
    for x in r:
        if x not in out and not re.match(r"^(e|v|x|r|s|id)$",x): out.append(x)
    return out
def ular(x): return re.sub(r'([a-z0-9])([A-Z])',lambda m:m.group(1)+'_'+m.group(2).lower(),x)
def perluas(keys,b):
    out=list(keys)
    for key in keys:
        u=ular(key)
        if u not in out: out.append(u)
        for q in cb.get(b,[]):
            if re.search(r'(^|[^\w.])'+re.escape(key)+r'($|\W)',q.get('v') or '') and q['k'] not in out: out.append(q['k'])
    return out
def tetangga(b):
    # tingkat 0: berkas; 1: hook/yang diimpor yang punya panggilan; 1..4: pengimpor
    yield [b]
    yield [t for t in maju[b] if perb.get(t) and re.search(r'(/use[A-Z]|\.js$)',t)]
    lap=[b];lihat={b}
    for _ in range(4):
        nx=[]
        for x in lap:
            for y in imp.get(x,[]):
                if y not in lihat and not TEMBUS.match(y): lihat.add(y);nx.append(y)
        if not nx: return
        yield nx
        ext=[t for y in nx for t in maju[y] if perb.get(t) and re.search(r'(/use[A-Z]|\.js$)',t) and t not in lihat]
        if ext: yield ext
        lap=nx
        if len(nx)>25: return
def cocok(keys,b):
    for lv,bs in enumerate(tetangga(b)):
        hit=[]
        for x in bs:
            for p in perb.get(x,[]):
                for q in p['kunci']:
                    for key in keys:
                        if q['k']==key or re.search(r'(^|[^\w.])'+re.escape(key)+r'($|\W)',q.get('v') or '') or re.search(r'\.'+re.escape(key)+r'($|\W)',q.get('v') or ''):
                            f=q['k']
                            for a in p['aksi']:
                                s=sk.get(a,{}).get('isian',{})
                                fs=[z for z in s if z.split('.')[-1]==f]
                                hit.append((a,fs[0] if fs else f,bool(fs) or any('ict' in str(m) for m in sk.get(a,{}).get('mode',[])),x,p['baris'],lv,key))
        ok=[h for h in hit if h[2]]
        if ok: return ok
        # lewat skema: nama kunci = isian server milik aksi di berkas ini
        for x in bs:
            for p in perb.get(x,[]):
                if p['kunci'] and len(p['aksi'])==1 and False: continue
                for a in p['aksi']:
                    for z in sk.get(a,{}).get('isian',{}):
                        if z.split('.')[-1] in keys and len(p['aksi'])<4: hit.append((a,z,True,x,p['baris'],lv,z.split('.')[-1]))
        ok=[h for h in hit if h[2]]
        if ok: return ok
    return []
n=0
for i,k in enumerate(kot):
    k['kunci']=perluas(kunci(k),k['berkas']); h=cocok(k['kunci'],k['berkas']) if k['kunci'] else []
    s={}
    for a,f,_,x,b,lv,key in h: s.setdefault(a,{'aksi':a,'isian':f,'dari':f'{x}:{b}','lv':lv,'via':key})
    k['kirim']=list(s.values()); n+=bool(s)
json.dump(kot,open(K+'kotak2.json','w'),ensure_ascii=False)
print(len(kot),'tersambung',n)
c=collections.Counter((k['jenis']) for k in kot if not k['kirim']);print(c.most_common(30))
