import json,re,os,collections
K=os.environ['KERJA']+'/L3/'
kot=json.load(open(K+'kotak3.json'))
f2=lambda x: bool(re.search(r'^(filter\w*|flt|facets|h\.f)\.|filter|saring|search|cari|sort|setQ\b|setF\w*ilter',x['nilai']+' '+x['ubah'],re.I)) or bool(re.match(r'(Cari |Saring|Rentang|Urut|Filter|Tampilan|Bandingkan)',x['label'] or x['aria'] or x['ph'] or ''))
PRIM=re.compile(r'^(components/(KNSelect|MoneyInput|DecimalInput|FilterSelect|CashAccountField|BinSelect|SiteSelect|KotaSelect|UomInputConvert|PaginationBar|DateRangeFilter|NotificationCenter|SavedViewsMenu|EntitySwitcher|AuditHistoryPanel|QcRequestPicker)|App\.js|features/wms/formParts|features/mobile/(OfflineBanner|MobileAppSwitch|gudang/PilihGudang|bersama/TombolFoto)|features/export/|features/purchasing/daftarBagian|features/hr/PayrollRem|features/designer/DesignerKpiTrend|features/design/(MyDesignerReport|DesignerReport)|features/rnd/design/DateQuickNav|features/rnd/SampleGalleryPanel|features/finance/(FinancialStatements|GeneralLedgerTabs|buktikas|cards)|features/purchasing/(GrIr|InputTaxView|SupplierStatement|SupplierPriceList|makloon/MakloonEstimate)|features/wms/(SaringanKerja|inventory/(Movement|Saringan))|features/crm/CustomerStatement|features/sales/(DaftarPesanan|CutlossSim|PenjualanSaya|CustomerPricelistView|CustomerColorsTab|SalesPortal|mobile/MobileTokoPicker)|features/orders/OrdersView|features/settings/config/(ConfigDrawers|ImpactPicker|PriceCorr|LocationRulesPanel)|features/settings/ApprovalPoliciesView|features/rfid/(RfidGateMonitor|RfidLocations|GateReviewQueue|HandheldRadioModal)|features/kunjungan/RiwayatKunjungan|features/admin/scheduler/SchedulerPolicy|features/documents/DocumentCenter|features/catalog/(MasterCleanupPreview|MasterDataTools))')
TAMPIL=re.compile(r'^(start|end|onlyChanges|onlyViolations|onlyIssues|month|months|bulan|period|asOf|compareAsOf|comparative|fStart|fEnd|fOverdue|unverified|showZero|showInactive|tampil|tampilan|from|to|dari|sampai|view|tab|docType|arah|jenis|per|status|stage|subStatus|tahap|asal|onlySite|pilihOut|semua|adaAngka|kumulatif|whId|scenario|f\.useDraft|useDraft|lokasi|coll|pilih|scope)$')
PILIH=re.compile(r'(pick|chosen|selected|isPicked|selPos|pilih\[|Boolean\(pilih|picked|includes\(|\.has\(|^on$|dipilih|semuaDipilih|semuaHalaman)')
def key(k): return k['kunci'][0] if k['kunci'] else ''
c=collections.Counter()
for k in kot:
    lab=k['label'] or k['aria'] or k['ph']
    if k['kirim']: k['gol']='kirim'
    elif PRIM.match(k['berkas']) or f2(k): k['gol']='tampilan'
    elif k['tipe']=='file' or re.search(r'Foto|Upload|PhotoPicker',k['jenis']): k['gol']='kirim';k['jenisisi']='berkas'
    elif PILIH.search(k['nilai']) and re.search('checkbox|radio',k['tipe']) or k['jenis'] in('RollPicker','MkoIssueRollPicker','RollStockPicker','ReconPayablePicker'): k['gol']='kirim';k['jenisisi']='pilih_baris'
    elif TAMPIL.match(k['nilai'].strip()) and re.search('View|List|Panel|Report|Trend',k['berkas']): k['gol']='tampilan'
    elif re.search(r'^(scan|kode|epc|teks$|code$|ketik|scanInput|text$)',k['nilai']) or re.search('Pindai',lab): k['gol']='kirim';k['jenisisi']='pindai'
    else: k['gol']='kirim_tanpa_alamat'
    c[k['gol']]+=1
json.dump(kot,open(K+'kotak4.json','w'),ensure_ascii=False)
print(c)
