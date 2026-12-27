import json,glob,re,os
B=os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..'))+'/'
GERAK=set('''barang_datang.catat barang_datang.hitung barang_datang.terima barang_datang.tolak hasil_makloon.terima makloon.kirim makloon.terima susut_makloon.catat
perbaikan.kirim perbaikan.terima perbaikan.batal lot.tetapkan pindah_gudang.berangkatkan pindah_gudang.terima pindah_gudang.catat pindah_gudang.putuskan pindah_gudang.batal
pindah_antar_gudang_perintah.kirim pindah_antar_gudang_perintah.terima pindah_antar_gudang_perintah.batal penempatan_rak.tetapkan barang_keluar.ambil barang_keluar.periksa barang_keluar.muat
barang_keluar.pindai surat_jalan.terbitkan surat_jalan.batal perjalanan.berangkatkan kiriman.buat kiriman.catat kiriman.terima kiriman.gagal kiriman.kirim_ulang ambil_sendiri.selesaikan
bukti_terima.unggah_bukti pesanan.terima barang_retur.ambil barang_retur.terima barang_retur.kirim barang_retur.catat barang_retur.pindahkan barang_retur.putuskan kiriman_retur.buat kiriman_retur.muat
kiriman_retur.berangkatkan retur_beli.setujui retur_beli.kirim retur_beli.terima retur_beli.putuskan retur_antar_pt.kirim transaksi_antar_pt.kirim potong.potong potong.terima potong.selesaikan potong.periksa
roll.potong pesanan_contoh.potong contoh_rnd.ambil contoh_rnd.kirim contoh_rnd.terima contoh_rnd.serahkan barang_bs.terima barang_bs.hapus barang_keluar_manual.buat barang_keluar_manual.selesaikan
barang_masuk_manual.catat stok.catat gerbang.catat gerbang.putuskan gerbang.tutup produksi.terbitkan produksi.selesaikan stok.proses klaim_retur.kirim qc_kedatangan.putuskan'''.split())
A={}
for f in glob.glob(B+'hasil/A/*.aksi.jsonl'):
    for l in open(f):
        r=json.loads(l)
        if r['pekerjaan'] in GERAK or set(r.get('juga') or [])&GERAK: A[r['id']]={**r,'paket':f.split('/')[-1][:3]}
S={}
for l in open(B+'daftar/server_aksi.jsonl'):
    r=json.loads(l); S[r['id']]=r
def daftar():
    return [{"id":k,"pekerjaan":v['pekerjaan'],"kelas":v['kelas'],"alamat":f"{S.get(k,{}).get('metode','JOB')} {S.get(k,{}).get('alamat','')}","kode":S.get(k,{}).get('kode','')} for k,v in sorted(A.items())]
if __name__=='__main__':
    for d in daftar(): print(d['id'],d['pekerjaan'],d['kelas'],d['alamat'].replace('/api',''),'|',A[d['id']].get('ket','')[:90])
    print(len(A))
