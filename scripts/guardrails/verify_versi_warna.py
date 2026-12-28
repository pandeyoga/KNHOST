#!/usr/bin/env python3
"""INV-VP-03 — satu pesanan tidak mencampur versi warna tanpa persetujuan toko (VP-3; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §5).

Yang diperiksa (statik, tanpa server):
  A. pesanan hanya lahir di `routers/sales_orders.py`, sesudah `versi_warna.gerbang` dan `periksa_hasil` (didahului orang lain = ditanya lagi);
  B. barang pesanan hanya berubah lewat `permintaan_perubahan_service`, yang menanyakan `versi_warna.periksa_perubahan`;
  C. surat jalan melewati `versi_warna.pastikan_kirim`, untuk roll yang dipindai dan untuk barang yang diambil tanpa pindai;
  D. `versi_approvals` hanya ditulis pintunya;
  E. pengelompokan sewarna (`kelompok_jual`) hanya di tempatnya: di server `versi_warna`, `varian_pemasok_service`, dan pembuat varian; di layar
     `utils/variants.js` dan `catalog/varianBaris.js`. Kembar mutu tidak digabung lintas versi;
  F. layar tidak menjumlah stok lintas versi tanpa menyebutnya. Yang boleh hanya angka seluruh artikel di kartunya;
  G. `versi_warna` tidak membaca isian pemasok, jadi kalimatnya tidak bisa menyebut namanya.

Bagian datanya: `versi_warna.periksa_data` lewat `scripts/verify_data_integrity.py --only varian_pemasok`.

    python scripts/guardrails/verify_versi_warna.py
    python scripts/guardrails/verify_versi_warna.py --self-test
"""
import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, FRONTEND, Guard, B, G, R, X  # noqa: E402

PINTU, BUAT, UBAH = "services/versi_warna.py", "routers/sales_orders.py", "services/permintaan_perubahan_service.py"
MUAT, KIRIM = "services/roll_ditolak_pesanan.py", "services/shipment_service.py"
KARTU = "utils/variants.js"
WAJIB = {BUAT: ("versi_warna.gerbang(", ".periksa_hasil("), UBAH: ("versi_warna.periksa_perubahan(",), MUAT: ("versi_warna.pastikan_kirim(",), KIRIM: ("versi_warna.pastikan_kirim(",)}
LAHIR = re.compile(r"\bsales_orders\.insert_(?:one|many)\(")
TERAPKAN = re.compile(r"\b(?:mesin|so_override_service|_sov|_ubah)\.apply\(")
CATAT = re.compile(r"""\$(?:push|set|pull|unset|addToSet)["']?\s*:\s*\{[^\n]*["']versi_approvals""")
KELOMPOK_SERVER = {PINTU, "services/varian_pemasok_service.py", "services/varian_pemasok_migrasi.py", "services/product_template_service.py",
                   "services/product_variant_service.py", "services/ekatalog_barang.py",      # satu warna di halaman pelanggan, tanpa versi
                   "services/pos_recommendation_service.py", UBAH}                             # hanya memuat kolomnya
KELOMPOK_LAYAR = {KARTU, "features/catalog/varianBaris.js", "features/catalog/VarianDaftar.jsx"}
#: Angka seluruh artikel (semua warna, semua versi) di kartu katalog.
ANGKA_ARTIKEL = {KARTU, "components/StockFigures.jsx", "features/pos/PosProductCard.jsx", "features/pos/mobile/MobileProductCard.jsx", "features/pos/datangKartu.js"}
JUMLAH = re.compile(r"(?:semuaVersi\(|anggotaVarian|\.versi\b(?!_)|\.versions\b)[^;\n]*\.reduce\(")


def _kode(isi: str) -> List[str]:
    return [b.split("#", 1)[0] for b in isi.split("\n")]


def periksa(server: Dict[str, str], layar: Dict[str, str]) -> List[str]:
    out: List[str] = []
    for rel, isi in server.items():
        for w in WAJIB.get(rel, ()):
            if w not in isi:
                out.append(f"backend/{rel} — tidak lagi memanggil `{w}…)`: pesanan bisa mencampur versi warna tanpa persetujuan toko.")
        if rel == BUAT and LAHIR.search(isi) and all(w in isi for w in WAJIB[BUAT]):
            if not isi.index(WAJIB[BUAT][0]) < isi.index(WAJIB[BUAT][1]) < LAHIR.search(isi).start():
                out.append(f"backend/{rel} — urutannya harus gerbang, pencadangan, `periksa_hasil`, baru pesanannya disimpan.")
        for no, kode in enumerate(_kode(isi), 1):
            if rel != BUAT and LAHIR.search(kode):
                out.append(f"backend/{rel}:{no} — membuat pesanan sendiri. Pakai `routers.sales_orders.create_order`, supaya versi warnanya diperiksa.")
            if rel != UBAH and TERAPKAN.search(kode):
                out.append(f"backend/{rel}:{no} — mengubah barang pesanan di luar `permintaan_perubahan_service`, jadi versi warnanya tidak ditanyakan.")
            if rel not in (PINTU, UBAH) and CATAT.search(kode):
                out.append(f"backend/{rel}:{no} — menulis persetujuan toko sendiri. Pintunya `versi_warna`.")
            if rel not in KELOMPOK_SERVER and re.search(r"""["']kelompok_jual["']""", kode):
                out.append(f"backend/{rel}:{no} — mengelompokkan warna sendiri. Tanyakan `versi_warna` (kelompok_jual, tandai, satu_kartu).")
            if rel == PINTU and re.search(r"""["'](?:supplier|pemasok)(?:_id|_name)?["']""", kode):
                out.append(f"backend/{rel}:{no} — membaca pemasok. Berkas ini hanya mengenal nomor versi, karena jawabannya dibaca sales.")
    for rel, isi in layar.items():
        if "__tests__" in rel:
            continue
        if rel == KARTU:
            gabung = isi[isi.find("export function mergeHiddenTwins"):isi.find("export function satukanVersi")]
            satu = isi[isi.find("export function satukanVersi"):isi.find("export const semuaVersi")]
            if "versi_pemasok" not in gabung:
                out.append(f"frontend/src/{rel} — varian kembar digabung tanpa melihat versi pemasoknya: stok dua versi terjumlah diam-diam.")
            if "reduce(" in satu:
                out.append(f"frontend/src/{rel} — `satukanVersi` menjumlah stok lintas versi. Tiap versi menyebut jumlahnya sendiri.")
        for no, baris in enumerate(isi.split("\n"), 1):
            kode = baris.split("//", 1)[0]
            if rel not in KELOMPOK_LAYAR and re.search(r"\.kelompok_jual\b", kode):
                out.append(f"frontend/src/{rel}:{no} — mengelompokkan warna sendiri. Pakai `satukanVersi` atau `varianBaris`.")
            if rel not in ANGKA_ARTIKEL and JUMLAH.search(kode):
                out.append(f"frontend/src/{rel}:{no} — menjumlah stok lintas versi warna tanpa menyebutnya. Tampilkan jumlah tiap versi.")
    return out


def _baca(akar: Path, pola: List[str], suffix) -> Dict[str, str]:
    return {str(p.relative_to(akar)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="ignore")
            for d in pola for p in sorted(akar.glob(d)) if p.is_file() and p.suffix in suffix}


def scan() -> Guard:
    g = Guard("INV-VP-03", "satu pesanan tidak mencampur versi warna tanpa persetujuan toko")
    server = _baca(BACKEND, ["services/**/*.py", "routers/**/*.py"], (".py",))
    layar = _baca(FRONTEND / "src", ["**/*"], (".js", ".jsx"))
    g.bump(len(server) + len(layar))
    for wajib, isi in ((PINTU, server), *((w, server) for w in WAJIB), (KARTU, layar)):
        if wajib not in isi:
            g.add(f"{wajib} tidak ada, padahal menjadi pintunya.")
    for v in periksa(server, layar):
        g.add(v)
    return g


_BUAT = "versi = await versi_warna.gerbang(payload)\nawait versi.periksa_hasil(items)\nawait db.sales_orders.insert_one(order)\n"
_KARTU = "export function mergeHiddenTwins(p) { return p.versi_pemasok; }\nexport function satukanVersi(v) { return v; }\nexport const semuaVersi = 1;\n"


def self_test() -> int:
    merah = [
        ("gerbang dilepas", {BUAT: "await versi.periksa_hasil(items)\nawait db.sales_orders.insert_one(order)"}, {}),
        ("balapan tidak diperiksa", {BUAT: "await versi_warna.gerbang(p)\nawait db.sales_orders.insert_one(order)"}, {}),
        ("diperiksa sesudah disimpan", {BUAT: "await versi_warna.gerbang(p)\nawait db.sales_orders.insert_one(order)\nawait versi.periksa_hasil(items)"}, {}),
        ("pesanan lahir di tempat lain", {"services/x.py": "await db.sales_orders.insert_one(o)"}, {}),
        ("barang diubah di tempat lain", {"services/x.py": "await mesin.apply(oid, body, actor)"}, {}),
        ("ubah pesanan tidak bertanya", {UBAH: "await mesin.apply(oid)"}, {}),
        ("surat jalan tanpa pagar", {MUAT: "async def periksa_kirim(): ..."}, {}),
        ("menulis persetujuan sendiri", {"routers/x.py": 'await db.sales_orders.update_one(q, {"$push": {"versi_approvals": a}})'}, {}),
        ("mengelompokkan sendiri di server", {"services/x.py": 'k = p.get("kelompok_jual")'}, {}),
        ("menyebut pemasok", {PINTU: 'nama = p.get("supplier")'}, {}),
        ("kembar lintas versi", {}, {KARTU: _KARTU.replace("p.versi_pemasok", "p.name")}),
        ("satukanVersi menjumlah", {}, {KARTU: _KARTU.replace("return v;", "return v.reduce((a, b) => a + b.qty, 0);")}),
        ("layar menjumlah versi", {}, {"features/pos/x.jsx": "const n = varian.versi.reduce((s, v) => s + v.available_qty, 0);"}),
        ("layar mengelompokkan sendiri", {}, {"features/pos/x.jsx": "const k = p.kelompok_jual;"}),
    ]
    hijau = [
        ("pintu pesanan", {BUAT: _BUAT}, {}),
        ("pintu ubah pesanan", {UBAH: 'await versi_warna.periksa_perubahan(o)\nawait mesin.apply(o)\n{"$push": {"versi_approvals": x}}'}, {}),
        ("surat jalan berpagar", {MUAT: "await versi_warna.pastikan_kirim(o)", KIRIM: "await versi_warna.pastikan_kirim(o)"}, {}),
        ("membaca persetujuan", {"services/x.py": 'a = order.get("versi_approvals")'}, {}),
        ("komentar", {"services/x.py": '# "kelompok_jual" dipakai versi_warna'}, {}),
        ("kartunya", {}, {KARTU: _KARTU, "components/StockFigures.jsx": "semuaVersi(v).reduce((s, x) => s + x.qty, 0)"}),
        ("menyebut tiap versi", {}, {"components/x.jsx": "baris.versions.map((v) => v.siap)"}),
        ("uji", {}, {"x/__tests__/a.test.js": "p.kelompok_jual"}),
    ]
    gagal = [f"harus merah: {n}" for n, s, f in merah if not periksa(s, f)] + \
            [f"harus hijau: {n} → {periksa(s, f)}" for n, s, f in hijau if periksa(s, f)]
    for x in gagal:
        print(f"{R}✗{X} {x}")
    print(f"{G if not gagal else R}{B}SELF-TEST INV-VP-03: {len(merah) + len(hijau) - len(gagal)}/{len(merah) + len(hijau)}{X}")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else scan().finish())
