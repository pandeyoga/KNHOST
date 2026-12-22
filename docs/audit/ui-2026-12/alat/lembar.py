import json, sys, collections as C
from PIL import Image, ImageDraw, ImageFont
SP='/tmp/claude-0/s/750330381627/scratchpad/ukur/'
d=[x for x in json.load(open(SP+'admin1366.json')) if not x.get('gagal')]
F=lambda s,b=False: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf'%('-Bold' if b else ''),s)
def kelompok(nama,get,filt=lambda i:True):
    g=C.defaultdict(list)
    for x in d:
        for i in x[nama]:
            if filt(i): g[get(i)].append((x,i))
    return sorted(g.items(), key=lambda kv:-len({a['view'] for a,_ in kv[1]}))
def lembar(nama,judul,grup,maks,pad,ukur,keluar,kol=2,lebar=860):
    rows=[]
    for k,v in grup[:maks]:
        crops=[]; vs=set()
        for x,i in v:
            bx,by,bw,bh=i['box']; 
            if x['view'] in vs or by<60 or by+bh>845 or bx<200: continue
            im=Image.open(f"{SP}foto/{x['nama']}.jpg"); w,h=ukur(bw,bh); crops.append(im.crop((max(0,bx-pad),by-pad,min(1366,bx+w+pad),min(850,by+h+pad)))); vs.add(x['view'])
            if len(crops)>=kol: break
        if crops: rows.append((k,len({a['view'] for a,_ in v}),len(v),crops,list(vs)))
    H=sum(max(c.height for c in r[3])+46 for r in rows)+50; W=lebar*1 if kol==1 else max(sum(c.width+14 for c in r[3]) for r in rows)+20; W=max(W,900)
    S=Image.new('RGB',(W,H),'white'); g=ImageDraw.Draw(S); g.text((10,10),judul,font=F(18,True),fill='black'); y=46
    for n,(k,l,t,cr,vs) in enumerate(rows,1):
        g.text((10,y),f"{n}. {l} layar, {t}x — {k}",font=F(13,True),fill='#0b3d91'); g.text((10,y+16),', '.join(vs)[:140],font=F(10),fill='#666'); x0=10; y+=32
        for c in cr: S.paste(c,(x0,y)); g.rectangle((x0-1,y-1,x0+c.width,y+c.height),outline='#cccccc'); x0+=c.width+14
        y+=max(c.height for c in cr)+14
    S.save(SP+keluar); print(keluar,S.size,'rupa',len(grup))
lembar('kartu','KARTU ANGKA yang tampil',kelompok('kartu',lambda i:i['f']),14,6,lambda w,h:(min(w,300),h),'lembar_kartu.png',3)
lembar('th','KEPALA TABEL yang tampil',kelompok('th',lambda i:i['f']+' '+i['pad']),12,2,lambda w,h:(min(w,560),min(h,120)),'lembar_tabel.png',2)
lembar('lencana','LENCANA yang tampil',kelompok('lencana',lambda i:i['f']),16,6,lambda w,h:(w,h),'lembar_lencana.png',6)
