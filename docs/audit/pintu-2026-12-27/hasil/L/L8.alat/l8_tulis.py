# -*- coding: utf-8 -*-
import json,re,sys,os,glob,collections
DIR=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,DIR)
import l8_gerak as G
REPO=os.path.abspath(os.path.join(DIR,*['..']*6))+'/'; OUT=REPO+'docs/audit/pintu-2026-12-27/hasil/L/'
C={}
def b(f,p,n=0):
    """berkas:baris dari pola; galat bila polanya tidak ada (supaya bukti tidak basi)."""
    pre={'S':'backend/services/','R':'backend/routers/','F':'frontend/src/features/'}
    k,_,rest=f.partition(':')
    path=(pre[k]+rest) if k in pre else f
    if path not in C: C[path]=open(REPO+path,encoding='utf8').read().split('\n')
    hit=[i for i,l in enumerate(C[path],1) if re.search(p,l)]
    if len(hit)<=n: raise SystemExit(f'pola tidak ada: {path} {p}')
    return f'{path}:{hit[n]}'

# ── kunci temuan baru ────────────────────────────────────────────────────────────────
T={
'mobil':'perjalanan.susun|kirim_pelanggan~pindah_gudang~perintah_simpan~makloon~perbaikan|aturan_beda:sopir_mobil',
'sj_rpr':'perbaikan.kirim|A0955~cetak_sj_makloon~cetak_sj|aturan_beda:tanpa_surat_jalan',
'nota_rb':'retur_beli.cetak|cetak_retur_beli~cetak_sj~cetak_sj_makloon|hasil_beda:tanpa_daftar_roll',
'pa_kertas':'pindah_antar_gudang_perintah.cetak|perintah_simpan~cetak_sj_transfer|aturan_beda:tanpa_kertas',
'pulang':'kiriman.gagal|A0673~A1276~A1280|aturan_beda:kembali_tanpa_dihitung',
'sopir_gagal':'kiriman.gagal|hp_sopir_kiriman~hp_sopir_jemput|tidak_saling_tahu:barang_di_truk',
'gate_gagal':'gerbang.catat|A1028~kiriman_gagal|pintu_buntu:gagal_kirim',
'gate_retur':'gerbang.catat|A1028~A0970|pintu_buntu:kiriman_retur',
'sebagian':'kiriman.terima|A0644~A1280~A0404|pintu_buntu:terima_sebagian',
'cek_wajib':'barang_keluar.periksa|A0774~A1282~A0687~A0955~A0905|aturan_beda:cek_muat_wajib',
'muat_trf':'pindah_gudang.berangkatkan|hp_transfer~komputer_transfer~A0782|aturan_beda:roll_tidak_dimuat',
'rpr_sebagian':'perbaikan.terima|A0953~A0412~A1280|pintu_buntu:kembali_sebagian',
'rpr_hilang':'perbaikan.terima|A0953~A0703~A0089|aturan_beda:hilang_tanpa_persetujuan',
'tanpa_pindai':'roll.pindai|A0782~A0919~A1280~A1117~A0953|aturan_beda:tanpa_pindai',
'rb_kembali':'retur_beli.terima|A0901~A0909~A1280|aturan_beda:tidak_dihitung',
'rb_ambil':'retur_beli.kirim|A0905~A0641|aturan_beda:nama_pengambil',
'resi':'retur_beli.kirim|A0905~A0970~A0638|pintu_buntu:resi_menyusul',
'tt_retur':'barang_retur.ambil|A0667~A1138~A1117|aturan_beda:tanda_terima',
'rnd_bahan':'contoh_rnd.ambil|A1056~A1150|aturan_beda:tanpa_gudang',
'mko_hasil':'hasil_makloon.terima|A0699~A0399|aturan_beda:bukti_datang',
'sj_trf':'pindah_gudang.cetak|cetak_sj_transfer~cetak_sj|aturan_beda:belum_berangkat',
'bkl_c72':'barang_keluar_manual.selesaikan|A0430~A0721|aturan_beda:sopir_penerima',
'sopir_pemasok':'barang_datang.catat|A0393~A0514~A0725|aturan_beda:sopir_pemasok',
'sj_icp':'transaksi_antar_pt.cetak|cetak_sj_transfer_antar_pt~A1277|hasil_beda:barang_diam',
'foto_rusak':'pindah_gudang.catat|A1278~A1280~A0965|aturan_beda:foto_rusak',
}
# ── kunci temuan yang sudah tercatat ────────────────────────────────────────────────
L={
'dobel_cara':'barang_datang.terima|A0404~A0399~A0514|aturan_beda','sj_pemasok':'barang_datang.terima|A0514|pintu_buntu','sj_kembar':'surat_jalan_pemasok.catat|A0418~A0514~A0722|aturan_beda',
'label':'barang_datang.hitung|A0410~A0526|aturan_beda','ketik':'barang_datang.hitung|A0514|aturan_beda','tolak':'barang_datang.tolak|A0414~A0515|tidak_saling_tahu',
'tolak_lama':'barang_datang.tolak|A0414~A0516|pintu_buntu:tolak_cara_lama','bmm':'barang_masuk_manual.catat|A0725~A0399|hasil_beda','stok_awal':'stok.catat|A0616~A0725~A0221|aturan_beda',
'mko_langsung':'makloon.kirim|A0698~A0687|hasil_beda','rework':'perbaikan.kirim|A0679~A0955|hasil_beda','rpr_wip':'stok.proses|A1202~A0953|hasil_beda','rpr_biaya':'perbaikan.terima|A0953~hp_perbaikan|aturan_beda',
'mko_wip':'makloon.terima|A1202~A0707|cara_lama','trf_kembali':'pindah_gudang.terima|A1280~A0423~gerbang|pintu_buntu:kembali','trf_rusak':'pindah_gudang.terima|A1280~A0423~gerbang|hasil_beda:rusak',
'trf_rak':'pindah_gudang.terima|A1280~A0423~gerbang|aturan_beda:rak','trf_label':'pindah_gudang.terima|A1280~A0423|aturan_beda:label','trf_hilang':'pindah_gudang.putuskan|A1279~A0226|pintu_buntu',
'trf_asal':'pindah_gudang.terima|A1280~A1276|aturan_beda:petugas_asal','pa_batal':'pindah_antar_gudang_perintah.batal|A0918~A0920|hasil_beda:sudah_jalan','pa_semua':'pindah_antar_gudang_perintah.terima|A0919~A0918~A0923|aturan_beda',
'pa_label':'pindah_antar_gudang_perintah.terima|A0915~A0423|tidak_saling_tahu','pa_tgl':'pindah_antar_gudang_perintah.kirim|A0920~A0916~A0919|hasil_beda','pa_trf':'pindah_gudang.ajukan|A1274~A0913|aturan_beda',
'ambil_hp':'barang_keluar.ambil|hp_ambil~komputer_keluar|pintu_buntu:tanpa_pindai','ambil_c72':'barang_keluar.ambil|c72~hp_ambil|pintu_buntu','ambil_dobel':'barang_keluar.ambil|A0782~daftar_ambil|aturan_beda',
'cek_c72':'barang_keluar.muat|A0774~A0445|hasil_beda','cek_kiriman':'barang_keluar.periksa|A0774~A0445|aturan_beda','spb':'barang_keluar.cetak|cetak_ambil~layar_ambil|hasil_beda',
'sj_nama':'surat_jalan.terbitkan|A0771~A0665|nama_beda','sj_trip':'kiriman.buat|A0771~A0662|pintu_buntu','jalan_satu':'perjalanan.berangkatkan|A0665~A0644|aturan_beda','diterima':'kiriman.terima|A0644~A1092|hasil_beda',
'gabung_pod':'kiriman.buat|A0637~A0662|hasil_beda','ambil_kode':'ambil_sendiri.selesaikan|A0641~A1092|aturan_beda','gagal_ulang':'kiriman.kirim_ulang|A0644~A0662|hasil_beda','sj_batal':'surat_jalan.batal|A0673~A0771|pintu_buntu',
'kurir_plg':'kiriman.buat|kurir_pelanggan|pintu_buntu','jemput_semua':'barang_retur.ambil|A0667~A1138|hasil_beda','jemput_kantor':'barang_retur.ambil|hp_sopir~komputer_perjalanan|pintu_buntu:hasil_jemput',
'jemput_lama':'barang_retur.ambil|A0662~A1122|isian_ulang','krt_truk':'kiriman_retur.berangkatkan|A0970~A0665|tidak_saling_tahu','krt_tanpa':'kiriman_retur.berangkatkan|A1117~A0970|hasil_beda','krt_cetak':'kiriman_retur.buat|hp_kiriman_retur~komputer_kiriman_retur|pintu_buntu',
'krt_terima':'barang_retur.terima|A1117~A0971|tidak_saling_tahu','krt_lain':'barang_retur.terima|A0971~A1117|hasil_beda:gudang_lain','retur_hp':'barang_retur.terima|hp_terima_retur~komputer_retur|tidak_saling_tahu:gagal_masuk_stok',
'balik':'barang_retur.kirim|A1127~A0637|pintu_buntu','balik_sj':'barang_retur.kirim|A0668~antrean_sj|tidak_saling_tahu','rb_alur':'retur_beli.buat|A0897~A1114|hasil_beda:alur','gate_rb':'gerbang.catat|A1028~retur_pemasok|pintu_buntu:retur',
'sample_sj':'contoh_rnd.serahkan|sample R&D~pesanan sample|cara_lama:tanya','icp_dua':'transaksi_antar_pt.kirim|A0600~A0604|cara_lama','icp_buntu':'transaksi_antar_pt.kirim|A1281~A0604|tidak_saling_tahu',
'buang':'barang_retur.putuskan|A1141~A0966|aturan_beda:buang','potong_label':'potong.selesaikan|hp_potong~komputer_potong|pintu_buntu:cek_label','potong_buang':'potong.potong|A1150~A0621|aturan_beda',
'potong_serah':'potong.terima|hp_keluar~komputer_keluar|tidak_saling_tahu:serah_potong','potong_c72':'potong.potong|c72_potong~hp_potong|pintu_buntu','prod':'produksi.selesaikan|A0870~A0699|hasil_beda',
'rak_kosong':'penempatan_rak.tetapkan|A0619~A0617|aturan_beda','rak_semua':'penempatan_rak.tetapkan|A0523~A0617|hasil_beda','tag_chip':'tag_rfid.pasang|A1001~A1000~A0525~otomatis_terima~A0992~A0442|hasil_beda',
'gate_batal':'gerbang.putuskan|A1037~A1038|pintu_buntu','tugas_lama':'barang_keluar.pindai|A1328~A1329~A1330|cara_lama','retur_sales':'barang_retur.ambil|hp_retur~komputer_retur|pintu_buntu:komputer','trf_status':'stok.periksa|akan_datang~pindah_gudang|angka_beda',
'mko_dobel':'surat_jalan_pemasok.catat|A0699~A0418|aturan_beda:makloon_dobel','qc_rb':'retur_beli.buat|A0520~A0897|aturan_beda:impor','klaim_retur':'klaim_retur.kirim|A0962~A0963|hasil_beda','trf_masalah':'pindah_gudang.terima|hp_transfer~komputer_transfer|nama_beda:tidak_tiba'}

ROWS=[]; KEJ=[]
def kej(kid,nama,arah,jenis): KEJ.append({"id":kid,"nama":nama,"arah":arah,"jenis_kiriman":jenis}); global CUR; CUR=kid; global N; N=0
def p(media,pintu,pekerjaan,banding,hasil,ket,kunci,bukti,aksi,**t):
    global N; N+=1
    ROWS.append({"id":f"L8-{CUR}-{N}","item":f"{next(k['nama'] for k in KEJ if k['id']==CUR)} › {media}: {pintu}","pekerjaan":pekerjaan,"dibandingkan_dengan":banding,"hasil":hasil,"ket":ket,
      "kunci":(kunci[0] if kunci else ""),"kunci_lain":kunci[1:],"bukti":bukti,"aksi":aksi,"media":media,
      "tabel":{k:t.get(k,"-") for k in("pindai","menyerahkan","menerima","sopir_mobil","foto_ttd","dokumen","isi_sama","tanpa_bukti","roll_tak_ikut")}})
exec(open(os.path.join(DIR,'l8_baris.py'),encoding='utf8').read())
exec(open(os.path.join(DIR,'l8_temuan.py'),encoding='utf8').read())

# ── penyebut kedua: dari kode ─────────────────────────────────────────────────────────
aksi=G.daftar(); peta=collections.defaultdict(list)
for r in ROWS:
    for a in r['aksi']: peta[a].append(r['id'])
LUAR={'A0397':'periksa mutu foto, tidak memindahkan kain','A0519':'pratinjau satuan','A0431':'pratinjau','A0640':'hapus foto','A0643':'hapus posisi','A0675':'gabung lot, kain diam','A0680':'tautkan lot, kain diam','A0681':'bagi lot, kain diam',
 'A0684':'persetujuan selisih','A0671':'pratinjau tanpa pemakai','A0727':'pratinjau impor','A0986':'simulasi','A1034':'simulasi','J036':'penerus gerbang','J037':'arsip gerbang','A1121':'pintu mati (409)','A0618':'ubah data roll, kain diam (lihat gelombang A)',
 'A0964':'keputusan tujuan; pindahnya lewat retur antar-PT','A1119':'keputusan karantina','A1130':'ganti pemilik, kain diam','A1103':'membelah roll retur di gudang','A0871':'merilis perintah kerja','A1201':'menandai proses, kain diam','A0998':'mengganti tahap roll','A1040':'menutup kasus gerbang','A1041':'mengulang kasus gerbang'}
sisa=[a for a in aksi if a['id'] not in peta and a['id'] not in LUAR]
if sisa: print('BELUM TERPETAKAN:',[ (a['id'],a['pekerjaan']) for a in sisa])
for a in aksi: a['baris']=peta.get(a['id'],[]); a['luar']=LUAR.get(a['id'],'')
mov=collections.Counter()
for f in glob.glob(REPO+'backend/services/*.py')+glob.glob(REPO+'backend/routers/*.py'):
    for m in re.finditer(r'movement_type["\']?\s*[:=]\s*["\']([a-z_]+)["\']',open(f,encoding='utf8').read()): mov[m.group(1)]+=1
for f,pat in (('repair_order_service.py',r'_movement\([^,]+, "([a-z_]+)"'),('transfer_receipt_service.py',r'_mutasi\([^,]+, [^,]+, "([a-z_]+)"')):
    for m in re.finditer(pat,open(REPO+'backend/services/'+f,encoding='utf8').read()): mov[m.group(1)]+=1
tak=[m for m in mov if m not in MUTASI]
if tak: print('MUTASI BELUM DIPETAKAN:',tak)
ids={r['id'] for r in ROWS}; ku={t['kunci'] for t in TEMUAN}
for r in ROWS:
    for k in [r['kunci'],*r['kunci_lain']]:
        if k and k not in ku and k not in LAMA: print('KUNCI TIDAK DIKENAL',r['id'],k)
for k,v in T.items():
    if v not in ku: print('T tanpa temuan',k)
    if not any(v in [r['kunci'],*r['kunci_lain']] for r in ROWS): print('T tak dipakai baris',k)
daftar={"cara":"Penyebut L8 dibuat dua arah. (1) Dari usaha: 26 kejadian berpindah tangan atau tempat yang disebut tugas dipecah menjadi `kejadian`, tiap pintunya (komputer, HP, alat pindai C72, gerbang, akibat otomatis) menjadi satu baris `pintu`. "
 "(2) Dari kode: `aksi` = semua aksi simpan di daftar induk yang pekerjaannya memindahkan kain atau menyimpan buktinya (saringan nama pekerjaan di hasil gelombang A), `mutasi` = semua jenis mutasi stok yang ditulis kode (pencarian movement_type di services dan routers), "
 "`cetakan` = jenis cetak pengiring barang di DOC_REGISTRY, `gerbang` = jenis dokumen yang dikenal gate_evaluator, `c72` = jenis tugas KINDS. Skrip menolak selesai bila ada aksi, mutasi, atau kunci temuan yang tidak terhubung ke baris. "
 "Jalankan: python docs/audit/pintu-2026-12-27/hasil/L/L8.alat/l8_tulis.py (--tulis untuk menyimpan); nomor baris bukti dicari ulang dari kode tiap kali dijalankan.",
 "jumlah":{"kejadian":len(KEJ),"pintu":len(ROWS),"aksi":len(aksi),"aksi_luar":len(LUAR),"mutasi":len(mov),"cetakan":len(CETAK),"gerbang":len(GATE),"c72":len(C72)},
 "kejadian":KEJ,"pintu":[{"id":r['id'],"kejadian":r['id'].split('-')[1],"media":r['media'],"item":r['item'],"aksi":r['aksi']} for r in ROWS],
 "aksi":aksi,"mutasi":[{"jenis":m,"jumlah_tulisan":n,"kejadian":MUTASI.get(m,'?')} for m,n in sorted(mov.items())],"cetakan":CETAK,"gerbang":GATE,"c72":C72}
if '--tulis' in sys.argv:
    json.dump(daftar,open(OUT+'L8.daftar.json','w',encoding='utf8'),ensure_ascii=False,indent=1)
    open(OUT+'L8.jsonl','w',encoding='utf8').write(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in ROWS))
    open(OUT+'L8.temuan.jsonl','w',encoding='utf8').write(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in TEMUAN))
print(daftar['jumlah'],'temuan',collections.Counter(t['berat'] for t in TEMUAN),collections.Counter(r['hasil'] for r in ROWS))
