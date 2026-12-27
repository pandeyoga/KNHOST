import json,re,os,collections,glob
K=os.environ['KERJA']+'/L3/';O=os.environ['AUDIT']+'/hasil/L/'
exec(open(K+'putusan.py').read())
kot=json.load(open(K+'kotak6.json'));sk={x['id']:x for x in json.load(open(K+'skema.json'))}
pg=json.load(open(K+'pangg.json'));setel=json.load(open(K+'setelan.json'))
kunci_ada=set()
for g in glob.glob(os.environ['AUDIT']+'/hasil/[ACD]/*.temuan.jsonl')+[O+'L3.temuan.jsonl']:
    for l in open(g): kunci_ada.add(json.loads(l)['kunci'])
RR=[(re.compile(a),re.compile(b,re.I),h,ks,ket) for a,b,h,ks,ket in R]
for r in RR:
    for q in r[3]: assert q in kunci_ada,q
HP=re.compile(r'features/mobile/|features/sales/mobile/')
AW={'kosong':'mulai kosong','hari_ini':'terisi tanggal hari ini','tetap':'terisi pilihan bawaan','dokumen':'terisi dari dokumen atau data yang dibuka','dari_induk':'nilainya dikelola layar pemanggil','?':'nilai awal tidak terbaca skrip'}
items=[];rows=[];n=0;dipakai=collections.Counter()
g=[k for k in kot if k['gol']!='tampilan'];g.sort(key=lambda k:(k['berkas'],k['baris']))
per=collections.defaultdict(list)
for k in g:
    n+=1;i=f'I{n:04d}';lab=(k['label'] or k['aria'] or k['ph'] or '').strip()
    kr=k['kirim'];f=kr[0]['isian'] if kr else (k['kunci'][0] if k['kunci'] else '')
    aw=(k.get('awal') or '?');a0=aw.split(':')[0]
    arti=k['arti'];item={'id':i,'berkas':'frontend/src/'+k['berkas'],'baris':k['baris'],'label':lab or f'(tanpa label) {f}','isian_server':f,'aksi':[x['aksi'] for x in kr],'arti':arti,'awal':aw[:90],'diisi_kode_lain':bool(k.get('diisi_kode')),'layar':'hp' if HP.search(k['berkas']) else 'komputer','kotak':k['jenis'],'terhubung':'ya' if kr else 'berkas dan pola saja'}
    if 'LoginScreen' in k['berkas']: item['awal']='tetap:(akun contoh)'
    items.append(item)
    teks=' '.join([lab,f,' '.join(k['kunci'][:2])]);h=ks=None;ket=''
    for x in RR:
        if x[0].search(k['berkas'].replace('features/','')) and x[1].search(teks): h,ks,ket=x[2],x[3],x[4];break
    A=ARTI.get(arti)
    if h is None:
        if arti.startswith('khusus_') or A is None: h,ks,ket=T,[],'Hanya ditanya di modul ini'
        elif A[1]==T: h,ks,ket=T,[],A[6] or 'Tidak ada tempat lain yang menanyakan hal yang sama'
        else:
            # arti ini diminta di beberapa tempat, tetapi kotak ini sendiri tidak punya beda yang ditemukan
            if a0 in('dokumen','dari_induk') or k.get('diisi_kode'): h,ks,ket=S,[],'Terisi dari dokumen atau layar asalnya'
            elif A[1]==S: h,ks,ket=S,[],A[6] or 'Isiannya memang milik dokumen ini'
            else: h,ks,ket=S,[],'Ditanya di sini saja untuk pekerjaan ini; tidak ditemukan beda dengan tempat lain'
    dibaca='features/' in k['berkas'] and k['berkas'] in DIBACA or k['berkas'] in DIBACA
    dibaca=dibaca or (k['berkas'].replace('features/','')+':'+str(k['baris'])) in BARIS_DIBACA
    if h==S and arti in('nominal_uang','jumlah_barang','barang','pelanggan','pilih_roll') and a0=='?' : h=S;ket='Kotak per baris; daftarnya datang dari dokumen atau stok yang dibuka' if not re.search('settings/|/rfid/Handheld|ReconFormats|export/',k['berkas']) else ket;h=T if re.search('settings/|/rfid/Handheld|ReconFormats|export/',k['berkas']) else S;ket=ket if h==S else 'Milik pengaturan ini saja'
    for q in ks: dipakai[q]+=1
    ket=(ket+'. ' if ket else '')+AW.get(a0,'').capitalize()+(', dan ada kode lain yang mengisinya' if k.get('diisi_kode') and a0!='dokumen' else '')
    per[arti].append((item,h,ks))
    kerja=ks[0].split('|')[0] if ks else (arti if not arti.startswith('khusus_') else arti)
    rows.append({'id':i,'item':f"{lab or f or k['jenis']} ({k['berkas'].split('/')[-1].rsplit('.',1)[0]})",'pekerjaan':kerja,'dibandingkan_dengan':[],'hasil':h,'ket':ket.strip(),'kunci':ks[0] if ks else '',**({'kunci_lain':ks[1:]} if len(ks)>1 else {}),'cara':'kode dibaca' if dibaca else 'skrip dan arti','bukti':[f"frontend/src/{k['berkas']}:{k['baris']}"]})
# pembanding: tempat lain dengan arti yang sama
tempat={a:[x[0]['id'] for x in v] for a,v in per.items()}
ix={r['id']:r for r in rows};ai={i['id']:i for i in items}
for r in rows:
    a=ai[r['id']]['arti']
    if r['hasil'] in(S,B) and a in ARTI: r['dibandingkan_dengan']=[f'arti:{a}']
# setelan
for x in setel:
    items.append({'id':'S-'+x['key'],'label':x['label'],'isian_server':x['key'],'aksi':['A0154'],'arti':'pengaturan','layar':'komputer','kotak':x['type']})
    h,ks,ket=T,'','Satu kunci di Pusat Pengaturan'
    if x['key']=='hr.overtime.work_days_per_week': h,ks,ket=B,'jadwal_kerja.tetapkan|A0490~A0480~A0466|aturan_beda','Hari kerja juga diisi di Shift; gaji hanya membaca yang ini'
    if x['key'] in('notif.wa_pic_number',): h,ks,ket=B,'pemberitahuan.tetapkan|ringkasan_harian~A0154|hasil_beda','Nomor PIC juga diisi di WhatsApp; ringkasan harian hanya membaca yang umum'
    if x['key']=='payment.default_dp_percent': h,ks,ket=B,'termin_pelanggan.tetapkan|A0214~A0179|aturan_beda','DP juga diisi di profil pelanggan, yang tidak dipakai'
    if x['key'] in('returns.perkiraan_hari_ekspedisi','returns.perkiraan_hari_antar_gudang'): h,ks,ket=S,'','Daftar ekspedisi juga punya perkiraan sampai per layanan, hanya untuk dibaca orang'
    assert not ks or ks in kunci_ada,ks
    rows.append({'id':'S-'+x['key'],'item':x['label'],'pekerjaan':'pengaturan.ubah','dibandingkan_dengan':[],'hasil':h,'ket':ket,'kunci':ks,'cara':'skrip dan arti','bukti':['backend/config_registry.py:1']})
# baris per arti
LY=[]
for a,A in ARTI.items():
    v=per.get(a,[])
    if a=='pengaturan': v=[]
    fs=sorted({x[0]['berkas'] for x in v});c=collections.Counter(x[1] for x in v)
    kk=collections.Counter(q for x in v for q in x[2])
    for q in ARTI_KUNCI.get(a,[]): assert q in kunci_ada,q; kk[q]+=99
    aw=collections.Counter(x[0]['awal'].split(':')[0] for x in v)
    rows.append({'id':'ARTI-'+a,'item':A[0],'pekerjaan':(kk.most_common(1)[0][0].split('|')[0] if kk else a),'dibandingkan_dengan':[x[0]['id'] for x in v],'hasil':(B if kk else (A[1] if A[1]!=B else S)),
      'ket':f"Diminta di {len(v)} kotak pada {len(fs)} berkas layar ({sum(1 for x in v if x[0]['layar']=='hp')} khusus HP). Tahu sejak: {A[2]}. Terisi sendiri: {A[3]}. Nilai berbeda ditegur: {A[4]}. Yang menang: {A[5]}. {A[6]}".strip(),
      'kunci':(kk.most_common(1)[0][0] if kk else ''),'semua_kunci':[q for q,_ in kk.most_common()],'awal':dict(aw),'bukti':[f"{x[0]['berkas']}:{x[0]['baris']}" for x in v if x[2]][:12] or [f"{x[0]['berkas']}:{x[0]['baris']}" for x in v][:4]})
exec(open(K+'kerja.py').read())
for w in KERJA:
    for q in w['kunci']: assert q in kunci_ada,q
    rows.append({'id':w['id'],'item':w['nama'],'pekerjaan':w['pekerjaan'],'dibandingkan_dengan':[x[0] for x in w['jendela']],'hasil':B if w['kunci'] else S,
      'ket':f"{len(w['jendela'])} jendela di {w['menu']} menu: "+' → '.join(x[0] for x in w['jendela'])+'. '+w['ket'],'kunci':w['kunci'][0] if w['kunci'] else '','semua_kunci':w['kunci'],'cara':w.get('cara','kode dibaca sebagian'),'bukti':['frontend/src/features/'+x[1] for x in w['jendela']]})
    for x in w['jendela']: assert os.path.exists('/home/user/KNHOST/frontend/src/features/'+x[1].rsplit(':',1)[0]),x[1]
# isian server yang dikirim layar tanpa kotak
aks={a for p in pg for a in p['aksi']};pk=collections.defaultdict(set);kk=collections.defaultdict(set)
for p in pg:
    for a in p['aksi']: pk[a]|={q['k'] for q in p['kunci']}
for k in g:
    for x in k['kirim']: kk[x['aksi']].add(x['isian'].split('.')[-1])
tot=ko=otom=lain=0;tanpa=[]
for a in aks:
    for z in sk.get(a,{}).get('isian',{}):
        q=z.split('.')[-1];tot+=1
        if q in kk[a]: ko+=1
        elif q in pk[a]: otom+=1
        else: lain+=1;tanpa.append(a+':'+z)
daftar={'cara':'''Penyebut lensa L3: setiap kotak isian di formulir dan jendela (komputer dan HP) yang nilainya ikut terkirim ke server.

Skrip pembuatnya ada di hasil/L/L3.alat/ (urut): skema.py (isian permintaan tiap rute dari aplikasi yang dirakit) → isian.js (semua kotak isian di pohon JSX, muatan tiap panggilan simpan, pembungkus api) → sambung.py + sambung2.py (menghubungkan kotak ke isian server) → golong.py (memisahkan kotak saringan dan tampilan) → luas.js (kotak yang kuncinya dirakit, dipecah menurut pemakaiannya) → ulang.py → arti.py (mengelompokkan menurut arti) → awal.js (nilai awal tiap kotak) → setelan.py (kunci Pusat Pengaturan) → bangun.py (menulis berkas ini dan L3.jsonl).

Batas: 147 kotak saringan, cari, dan tampilan dikeluarkan. 'terhubung: ya' = skrip menemukan isian server dan aksinya; 'berkas dan pola saja' = kotaknya dikirim lewat muatan bebas (pengaturan, templat PDF, data pajak) atau keadaan yang diteruskan antar berkas, sehingga aksinya tidak terbaca skrip. Satu komponen yang dipakai di beberapa layar dihitung sekali di berkasnya, kecuali yang labelnya ditentukan pemakainya.
Kode L3.jsonl: I… = satu kotak isian; S-… = satu kunci pengaturan; ARTI-… = satu arti dengan jawaban lima pertanyaan; KERJA-… = jumlah jendela satu pekerjaan. cara 'kode dibaca' = berkasnya saya buka; 'skrip dan arti' = dinilai dari hasil skrip dan kelompok artinya.''',
'jumlah':{'kotak_isian':len(g),'berkas_layar':len({k['berkas'] for k in g}),'khusus_hp':sum(1 for k in g if HP.search(k['berkas'])),'terhubung_ke_isian_server':sum(1 for k in g if k['kirim']),'kunci_pengaturan':len(setel),'arti':len(ARTI)-1,'saringan_dan_tampilan_dikeluarkan':sum(1 for k in kot if k['gol']=='tampilan')},
'sisi_server':{'rute_simpan':len(sk),'terjangkau_layar':len(aks),'isian_pada_rute_terjangkau':tot,'punya_kotak':ko,'diisi_layar_tanpa_kotak':otom,'tidak_terlihat_dikirim_skrip':lain},
'per_arti':{a:len(v) for a,v in sorted(per.items(),key=lambda t:-len(t[1]))},'items':items}
json.dump(daftar,open(O+'L3.daftar.json','w'),ensure_ascii=False,indent=0)
open(O+'L3.jsonl','w').write('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows)+'\n')
print(daftar['jumlah'],daftar['sisi_server']);c=collections.Counter((r['id'].split('-')[0][0] if r['id'][0]!='A' else 'A',r['hasil']) for r in rows);print(c)
print('cara',collections.Counter(r.get('cara') for r in rows if r['id'][0]=='I'))
