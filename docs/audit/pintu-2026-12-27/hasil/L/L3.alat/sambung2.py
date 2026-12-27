import json,re,os,collections
exec(open(os.environ['KERJA']+'/L3/sambung.py').read().split("n=0\nfor i,k")[0])
# alamat dirakit saat berjalan: dipetakan tangan
TAMB={'features/hr/AttendanceSetupView.jsx':[r'/api/hr/attendance/(shifts|holidays|geofences|devices)'],
'features/finance/recurring/RecurringTemplateModal.jsx':[r'/api/recurring-(bills|journals)'],
'hooks/useAppActions.js':[r'^/api/(products|warehouses|uoms|categories|users)(/\{\w+\})?$'],
'features/kunjungan/RencanaMinggu.jsx':[r'/api/.*(visit|kunjungan)'],'features/marketing/PostDetailModal.jsx':[r'/api/marketing/posts'],
'features/wms/manual/ManualReceiptForm.jsx':[r'/api/inventory/manual-receipts'],'features/wms/manual/ManualIssueForm.jsx':[r'/api/inventory/manual-issues'],
'features/finance/FixedAssetMethodParts.jsx':[r'/api/.*fixed-assets'],'features/inventory/lots/LotsView.jsx':[r'/api/.*lots'],
'features/wms/grn/GrnOcrSampleEditor.jsx':[r'/api/.*ocr'],'features/crm/alamat/AlamatForm.jsx':[r'/customers/\{\w+\}/addresses'],
'features/pdf/PdfTemplateDesigner.jsx':[r'/api/pdf/templates'],'features/settings/masters/EntityMasterKindPanel.jsx':[r'/api/entity-masters']}
for b,ps in TAMB.items():
    for i,s in sk.items():
        if any(re.search(p,s['alamat']) for p in ps): perb[b].append({'berkas':b,'baris':0,'aksi':[i],'kunci':[]})
kot=json.load(open(K+'kotak2.json'))
def naik(b):
    lihat={b};lap=[b];out=[[b]]
    for _ in range(7):
        nx=[]
        for x in lap:
            for y in imp.get(x,[]):
                if y not in lihat and not TEMBUS.match(y): lihat.add(y);nx.append(y)
        if not nx: break
        out.append(nx+[t for y in nx for t in maju[y] if perb.get(t) and t.endswith('.js')])
        lap=nx
    return out
n=0
for k in kot:
    if k['kirim']: continue
    ks=[ular(x) for x in k['kunci']]+k['kunci']
    if not ks: continue
    for lv,bs in enumerate(naik(k['berkas'])):
        s={}
        for x in bs:
            for p in perb.get(x,[]):
                for a in p['aksi']:
                    for z in sk.get(a,{}).get('isian',{}):
                        if z.split('.')[-1] in ks and len(z.split('.')[-1])>2: s.setdefault(a,{'aksi':a,'isian':z,'dari':f"{x}:{p['baris']}",'lv':lv,'via':'nama'})
        if s: k['kirim']=list(s.values())[:12]; n+=1; break
json.dump(kot,open(K+'kotak3.json','w'),ensure_ascii=False)
print('tambahan',n,'belum',sum(1 for k in kot if not k['kirim']))
