#!/usr/bin/env python3
"""INV-KIRIM-01 sampai INV-KIRIM-04 — barang pesanan hanya punya satu jalan: picking list, Transit, pengiriman, berangkat.

KENAPA. Surat jalan dulu bisa terbit dari empat tempat (layar Kirim, HP gudang, rincian perjalanan, Serahkan) dengan syarat yang tidak sama, dan
pengirimannya dari tiga tempat. Pemilik menetapkan satu alur (29 Des 2026): barang dari gudang penyimpanan dibawa ke Transit, dibuatkan pengiriman,
lalu Berangkat. Pintu lama ditutup; pemeriksa ini menjaga supaya tidak lahir lagi.

APA YANG DIPERIKSA (statik), di `backend/services` dan `backend/routers`:
  INV-KIRIM-01, surat jalan hanya berlaku dari Berangkat, Diserahkan ke kurir, atau Serahkan:
    1. `berlakukan` (terbit_sj) hanya dipanggil `perjalanan_service`; `dispatch_task` dan `create_delivery` hanya dipanggil `terbit_sj`;
    2. catatan `shipments` hanya dibuat `shipment_service`, dan surat jalan kirim balik retur oleh tiga berkas returnya;
    3. lima alamat lama terdaftar di `backend/alamat_ditutup.py` dan tidak hidup lagi di rute mana pun.
  INV-KIRIM-02, barang pesanan hanya sampai di Transit lewat picking list gudangnya:
    4. `bawa` (bawa_transit) hanya dipanggil `routers/alur_kirim.py`;
    5. dokumen `jenis: bawa_transit` dan tanda `asal_bawaan` hanya ditulis `bawa_transit`;
    6. Pindah Gudang menolak barang pesanan yang tujuannya Transit gudang itu (`pindah_gudang.buat`);
    7. gudang asal bawaan tidak bisa dibuatkan pengiriman: `perjalanan_service.simpan` menanyakan `jalur_kirim` (`periksa_tempat`).
  INV-KIRIM-03, "dipesan, terkirim, sisa" satu perhitungan (`services/posisi_kirim.py`) dan satu tampilan (`PosisiPesanan.jsx`):
    8. daftar pesanan, rincian, perjalanan pesanan, kartu pelanggan, dan rincian pengiriman membacanya;
    9. layar tidak menampilkan `fulfillment.shipped_qty` dan saudaranya: angka itu milik mesin status pesanan (surat jalan terbit, bukan truk berangkat).
  INV-KIRIM-04, kiriman yang dibawa ekspedisi (C4):
    10. nomor resi satu pengiriman hanya ditulis `kirim_ekspedisi`, selain dikosongkan `perjalanan_service` saat ekspedisinya diganti; isian resi dan biaya
        kirim di rincian pengiriman tetap tertutup (`PINDAH_PINTU`), dan alamat umum tidak menandai kiriman ekspedisi sampai;
    11. ongkir yang dibayar pelanggan langsung disaring `ongkir_service.catat`, jadi tidak pernah menjadi biaya atau tagihan.

Pakai: python scripts/guardrails/verify_alur_kirim.py [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Dict, List, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, G, Guard, R, X  # noqa: E402

#: (modul, fungsi) → berkas yang boleh memanggilnya
PEMANGGIL: Dict[tuple, Set[str]] = {
    ("terbit_sj", "berlakukan"): {"services/perjalanan_service.py"},
    ("shipment_service", "dispatch_task"): {"services/terbit_sj.py"},
    ("logistics_service", "create_delivery"): {"services/terbit_sj.py"},
    ("bawa_transit", "bawa"): {"routers/alur_kirim.py"},
}
PENULIS_SJ = {"services/shipment_service.py", "services/jemput_niat.py", "services/return_roll_settlement_service.py", "services/return_cutloss_split_service.py"}
BAWAAN = "services/bawa_transit.py"
LAHIR = {"insert_one", "insert_many", "bulk_write"}
DITUTUP = ("/outbound/so/{order_id}/dispatch-batch", "/outbound/so/{order_id}/kabari-logistik", "/logistics/deliveries",
           "/logistics/perjalanan/{perjalanan_id}/surat-jalan", "/logistics/surat-jalan/{order_id}/terbit")
PENULIS_RESI = {"services/kirim_ekspedisi.py", "services/perjalanan_service.py"}
KOLEKSI_KIRIM = re.compile(r"(\.logistics_deliveries|\[(COLL|lg\.COLL)\])$")
RUTE = re.compile(r"""@router\.post\(\s*["']([^"']+)["']""")


#: tempat yang menjawab "sudah dikirim berapa" → panggilan yang harus ada di sana
PEMBACA_POSISI = {"routers/rencana_kirim.py": "posisi_kirim.rinci(", "routers/sales_orders_extra.py": "posisi_kirim.tandai(", "services/order_journey_service.py": "posisi_kirim.rinci(",
                  "services/party_card_lists.py": "posisi_kirim.banyak(", "services/perjalanan_service.py": "posisi_kirim.banyak(", "routers/logistics.py": "posisi_kirim.per_pesanan("}
ANGKA_STATUS = re.compile(r"\bfulfillment\s*(?:\|\|\s*\{\}\s*\))?\??\.(?:total|shipped|picked|remaining|backorder)_qty|=\s*\w+\??\.fulfillment\b")
LAYAR = BACKEND.parent / "frontend" / "src"


def posisi(baca) -> List[str]:
    return [f"INV-KIRIM-03 {n} tidak lagi membaca {p[:-1]}: angka terkirimnya bisa berbeda dari rincian pesanan" for n, p in PEMBACA_POSISI.items() if p not in baca(n)]


def layar_posisi(nama: str, isi: str) -> List[str]:
    return [f"INV-KIRIM-03 {nama}:{isi[:m.start()].count(chr(10)) + 1} menampilkan angka mesin status ({m.group(0).strip()}); pakai PosisiPesanan atau TandaKirim" for m in ANGKA_STATUS.finditer(isi)
            if "/__tests__/" not in nama and "SpecialOrder" not in nama and "OrderJourneyPanel" not in nama]


def _alias(pohon: ast.AST) -> Dict[str, tuple]:
    """Nama di berkas ini → (modul, fungsi) yang ditunjuknya, termasuk `import … as`."""
    out: Dict[str, tuple] = {}
    for n in ast.walk(pohon):
        if not isinstance(n, ast.ImportFrom):
            continue
        modul = (n.module or "").rsplit(".", 1)[-1]
        for a in n.names:
            for m, f in PEMANGGIL:
                if a.name == m:
                    out[f"{a.asname or a.name}.{f}"] = (m, f)
                elif modul == m and a.name == f:
                    out[a.asname or a.name] = (m, f)
    return out


def _rantai(n: ast.AST) -> str:
    if isinstance(n, ast.Attribute):
        return f"{_rantai(n.value)}.{n.attr}"
    return n.id if isinstance(n, ast.Name) else ""


def periksa(nama: str, isi: str) -> List[str]:
    pohon, salah = ast.parse(isi), []
    alias = _alias(pohon)
    for n in ast.walk(pohon):
        if isinstance(n, ast.Call):
            f = _rantai(n.func)
            if f in alias and nama not in PEMANGGIL[alias[f]]:
                m, fungsi = alias[f]
                salah.append(f"INV-KIRIM-0{2 if m == 'bawa_transit' else 1} {nama}:{n.lineno} memanggil {m}.{fungsi}; pintunya hanya {', '.join(sorted(PEMANGGIL[alias[f]]))}")
            tulis = f.endswith(tuple(f".shipments.{x}" for x in LAHIR)) or f.endswith(".shipments.update_one") and any(k.arg == "upsert" for k in n.keywords)
            if tulis and nama not in PENULIS_SJ:
                salah.append(f"INV-KIRIM-01 {nama}:{n.lineno} membuat catatan surat jalan sendiri; lewat Berangkat (terbit_sj)")
        if isinstance(n, ast.Dict) and nama != BAWAAN:
            for k, v in zip(n.keys, n.values):
                teks = str(getattr(k, "value", "")) if isinstance(k, ast.Constant) else ""
                if teks == "$set" and isinstance(v, ast.Dict) and any(isinstance(x, ast.Constant) and x.value == "asal_bawaan" for x in v.keys):
                    salah.append(f"INV-KIRIM-02 {nama}:{n.lineno} menulis asal_bawaan di luar {BAWAAN}")
        if isinstance(n, ast.Call) and _rantai(n.func).endswith(tuple(f".warehouse_transfers.{x}" for x in LAHIR)) and nama != BAWAAN:
            for d in ast.walk(n):
                if isinstance(d, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "jenis" for k in d.keys):
                    salah.append(f"INV-KIRIM-02 {nama}:{n.lineno} membuat dokumen bawaan di luar {BAWAAN}")
        if isinstance(n, ast.Call) and nama not in PENULIS_RESI and isinstance(n.func, ast.Attribute) and n.func.attr in ("update_one", "update_many", "find_one_and_update") \
                and KOLEKSI_KIRIM.search(ast.unparse(n.func.value)) and _menyetel(n, "tracking_no") and (nama.startswith("services/logistics") or "logistics_deliveries" in ast.unparse(n.func.value) or "lg.COLL" in ast.unparse(n.func.value)):
            salah.append(f"INV-KIRIM-04 {nama}:{n.lineno} menulis nomor resi pengiriman sendiri; lewat kirim_ekspedisi.isi_resi, supaya isian orang lain tidak tertimpa")
    if nama.startswith("routers/"):
        for m in RUTE.finditer(isi):
            alamat = re.sub(r"\{[a-z_]+\}", "{}", m.group(1).removeprefix("/api"))
            for t in DITUTUP:
                if alamat and re.sub(r"\{[a-z_]+\}", "{}", t).endswith(alamat) and alamat.count("/") >= t.count("/") - 1 and _awalan(isi) + alamat == re.sub(r"\{[a-z_]+\}", "{}", t):
                    salah.append(f"INV-KIRIM-01 {nama} alamat lama POST {t} hidup lagi; barang keluar lewat Berangkat atau Serahkan")
    return salah


def _menyetel(n: ast.Call, kolom: str) -> bool:
    """Panggilan tulis ini menyebut `kolom` di `$set`-nya."""
    return any(isinstance(d, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "$set" and isinstance(v, ast.Dict) and any(isinstance(x, ast.Constant) and x.value == kolom for x in v.keys)
                                               for k, v in zip(d.keys, d.values)) for d in ast.walk(n))


def _fungsi(isi: str, nama: str) -> str:
    return isi.split(f"async def {nama}(", 1)[-1].split("\nasync def ", 1)[0]


def _awalan(isi: str) -> str:
    m = re.search(r"""APIRouter\([^)]*prefix\s*=\s*["']([^"']*)["']""", isi)
    return (m.group(1) if m else "").removeprefix("/api")


def pintu(baca) -> List[str]:
    """Yang harus ada: alamat lama terdaftar ditutup, dan tempat muat ditanyakan saat Buat pengiriman."""
    out = []
    tutup = re.sub(r"\{[a-z_]+\}", "{}", baca("alamat_ditutup.py"))
    out += [f"INV-KIRIM-01 alamat_ditutup.py tidak menyebut {t}: antrean HP lama tidak mendapat petunjuk jalan barunya" for t in DITUTUP if re.sub(r"\{[a-z_]+\}", "{}", t) not in tutup]
    pj = baca("services/perjalanan_service.py")
    if "terbit_sj.berlakukan(" not in pj:
        out.append("INV-KIRIM-01 services/perjalanan_service.py tidak lagi memberlakukan surat jalan: namanya berubah, sesuaikan pemeriksa ini")
    if "_bukan_ke_transitnya(" not in baca("services/pindah_gudang.py").split("async def buat(", 1)[-1].split("\nasync def ", 1)[0]:
        out.append("INV-KIRIM-02 pindah_gudang.buat tidak menolak barang pesanan ke Transitnya: ada jalan kedua ke Transit di luar picking list")
    if "periksa_tempat(" not in pj.split("async def simpan(", 1)[-1].split("\nasync def ", 1)[0]:
        out.append("INV-KIRIM-02 perjalanan_service.simpan tidak menanyakan tempat muatnya: barang gudang penyimpanan bisa naik truk tanpa lewat Transit")
    if "bawa_transit.bawa(" not in baca("routers/alur_kirim.py"):
        out.append("INV-KIRIM-02 routers/alur_kirim.py tidak lagi memanggil bawa_transit.bawa: namanya berubah, sesuaikan pemeriksa ini")
    lg, tutup_ = baca("services/logistics_service.py"), re.search(r"PINDAH_PINTU = \{(.*?)\n\n", baca("services/logistics_service.py"), re.S)
    for k in ("tracking_no", "shipping_cost"):
        if f'"{k}"' not in (tutup_.group(1) if tutup_ else "") or f'"{k}"' in lg.split("UPDATABLE = (", 1)[-1].split(")", 1)[0]:
            out.append(f"INV-KIRIM-04 logistics_service: isian {k} di rincian pengiriman terbuka lagi; resi lewat kirim_ekspedisi, biaya lewat Catat ongkir")
    if 'payload.to == "delivered" and before.get("mode") == "expedition"' not in _fungsi(baca("routers/logistics.py"), "transition"):
        out.append("INV-KIRIM-04 routers/logistics.py: alamat transition menandai kiriman ekspedisi sampai; pintunya kirim_ekspedisi.sampai")
    if 'r["ditanggung"] != rk.LANGSUNG' not in _fungsi(baca("services/ongkir_service.py"), "catat"):
        out.append("INV-KIRIM-04 ongkir_service.catat tidak menyaring ongkir yang dibayar pelanggan langsung: tercatat sebagai biaya kita")
    return out


def self_test() -> int:
    merah = [
        ("routers/lain.py", "from services import terbit_sj\nawait terbit_sj.berlakukan(p, k, aktor, tahap='berangkat')"),
        ("routers/lain.py", "from services.terbit_sj import berlakukan as jadi\nawait jadi(p, k, aktor, tahap='berangkat')"),
        ("services/lain.py", "from services.shipment_service import dispatch_task\nawait dispatch_task(t, None, 'x')"),
        ("services/lain.py", "from services import logistics_service as lg\nawait lg.create_delivery({}, aktor, 'e')"),
        ("services/lain.py", "await db.shipments.insert_one(doc)"),
        ("services/lain.py", "await db.shipments.update_one({'id': i}, {'$setOnInsert': d}, upsert=True)"),
        ("routers/lain.py", "router = APIRouter(prefix='/api')\n@router.post('/outbound/so/{so}/dispatch-batch')\nasync def kirim(so): ..."),
        ("routers/logistics.py", "router = APIRouter(prefix='/api/logistics')\n@router.post('/deliveries')\nasync def buat(): ..."),
        ("services/lain.py", "from services import bawa_transit\nawait bawa_transit.bawa(w, o, r, ids, aktor)"),
        ("services/lain.py", "await db.warehouse_transfers.insert_one({'id': i, 'jenis': 'bawa_transit'})"),
        ("services/lain.py", "await db.wms_tasks.update_one({'id': i}, {'$set': {'asal_bawaan': [w]}})"),
        ("services/lain.py", "await db.logistics_deliveries.update_one({'id': i}, {'$set': {'tracking_no': r}})"),
        ("services/logistics_lain.py", "await db[COLL].update_one({'id': i}, {'$set': {'tracking_no': r, 'updated_at': x}})")]
    hijau = [
        ("services/perjalanan_service.py", "from services import terbit_sj\nawait terbit_sj.berlakukan(p, k, aktor, tahap='berangkat')"),
        ("services/customer_price_service.py", "async def _berlakukan(a): ...\nawait _berlakukan(1)"),
        ("services/lain.py", "await db.shipments.update_one({'id': i}, {'$set': {'gl_status': 'posted'}})"),
        ("routers/logistics.py", "router = APIRouter(prefix='/api/logistics')\n@router.post('/deliveries/{delivery_id}/transition')\nasync def ubah(delivery_id): ..."),
        ("routers/alur_kirim.py", "from services import bawa_transit\nawait bawa_transit.bawa(w, o, r, ids, aktor)"),
        ("services/pindah_gudang.py", "await db.warehouse_transfers.insert_one(dict(doc))"),
        ("services/kirim_ekspedisi.py", "await db[COLL].update_one({'id': i}, {'$set': {'tracking_no': r}})"),
        ("services/purchase_return_service.py", "await db[COLL].update_one({'id': i}, {'$set': {'tracking_no': r}})"),
        ("services/lain.py", "await db.logistics_deliveries.update_one({'id': i}, {'$set': {'eta': t}})")]
    gagal = [f"tidak tertangkap: {s}" for n, s in merah if not periksa(n, s)] + [f"salah tuduh: {s} → {p}" for n, s in hijau if (p := periksa(n, s))]
    sungguhan = {n: (BACKEND / n).read_text(encoding="utf-8") for n in ("alamat_ditutup.py", "services/perjalanan_service.py", "services/pindah_gudang.py", "routers/alur_kirim.py",
                                                                             "services/logistics_service.py", "routers/logistics.py", "services/ongkir_service.py")}
    rusak = [("services/pindah_gudang.py", "_bukan_ke_transitnya("), ("services/perjalanan_service.py", "periksa_tempat("), ("alamat_ditutup.py", "dispatch-batch"), ("routers/alur_kirim.py", "bawa_transit.bawa("),
             ("services/logistics_service.py", 'PINDAH_PINTU = {"tracking_no"'), ("services/logistics_service.py", '"shipping_cost": "Biaya'), ("routers/logistics.py", 'before.get("mode") == "expedition"'),
             ("services/ongkir_service.py", '!= rk.LANGSUNG]\n    if not rows')]
    gagal += [f"tidak tertangkap: {n} tanpa {x}" for n, x in rusak if not pintu(lambda b, n=n, x=x: sungguhan[b].replace(x, "_") if b == n else sungguhan[b])]
    gagal += [f"tidak tertangkap: {n} tanpa posisi_kirim" for n in PEMBACA_POSISI if not posisi(lambda b, n=n: "" if b == n else "".join(PEMBACA_POSISI.values()))]
    gagal += [f"tidak tertangkap: {s}" for s in ("const ff = sel.fulfillment || {};", "formatQty(o.fulfillment?.shipped_qty)", "(o.fulfillment || {}).remaining_qty") if not layar_posisi("features/a.jsx", s)]
    gagal += [f"salah tuduh: {s}" for s in ("order.fulfillment_method === 'ambil'", "onDone(r.fulfillment)", "o.fulfillment_decision?.summary") if layar_posisi("features/a.jsx", s)]
    for g in gagal:
        print(f"{R}✗{X} {g}")
    print(f"{R}SELF-TEST GAGAL{X}" if gagal else f"{G}[SELF-TEST PASS]{X} {len(merah) + len(rusak)} pelanggaran tertangkap, {len(hijau)} bentuk sah lolos.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-KIRIM-01..04", "Barang pesanan: picking list, Transit, pengiriman, Berangkat, dan satu hitungan terkirim, satu pintu resi ekspedisi")
    for folder in ("services", "routers"):
        for f in sorted((BACKEND / folder).rglob("*.py")):
            g.bump()
            for x in periksa(f.relative_to(BACKEND).as_posix(), f.read_text(encoding="utf-8")):
                g.add(x)
    for x in pintu(lambda n: (BACKEND / n).read_text(encoding="utf-8")):
        g.add(x)
    for x in posisi(lambda n: (BACKEND / n).read_text(encoding="utf-8")):
        g.add(x)
    for f in sorted([*LAYAR.rglob("*.jsx"), *LAYAR.rglob("*.js")]):
        g.bump()
        for x in layar_posisi(f.relative_to(LAYAR.parent).as_posix(), f.read_text(encoding="utf-8")):
            g.add(x)
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
