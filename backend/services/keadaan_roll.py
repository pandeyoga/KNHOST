"""STOK-1 — satu roll, satu keadaan (keputusan pemilik W10 sampai W13, 29 Des 2026).

Tiap roll masuk tepat satu kartu di layar Stok. Kartu, daftar roll, jendela barang, HP, unduhan, dan angka Tersedia
(`stock_figures.segments`) memakai aturan di berkas ini, jadi jumlah di kartu selalu sama dengan isi daftarnya.

  tersedia     bisa dipesan toko mana pun sekarang tanpa memilih roll
  dipesan      dipegang pesanan yang sudah jalan
  keep         dipegang pesanan yang belum jalan (arti "belum jalan" dari `keep_pending.BELUM_JALAN`)
  disisihkan   dipatok untuk satu toko (`earmarked_for`), belum ada pesanannya
  di_jalan     sudah berupa roll, belum sampai di gudang tujuannya: pindah gudang, antar-PT, barang masuk yang sudah jadi roll
  ke_transit   barang pesanan yang dibawa ke Transit (`warehouse_transfers.jenis = bawa_transit`), termasuk yang sedang kembali
  belum_bisa   ada di gudang tetapi belum bisa dipakai; sebabnya di `SEBAB`

Roll yang sebagian dipesan untuk dipotong dihitung satu roll, di Tersedia, selama masih ada panjang bebasnya; `bagian` menyebut pembagian
panjangnya. Roll yang seluruh panjangnya dipesan masuk kartu pemegangnya. Roll yang sudah berangkat ke pelanggan atau di mitra makloon bukan
stok di layar ini.

  bagi(roll, kx)         keadaan satu roll. Satu-satunya tempat aturannya ditulis
  baca(...)              roll yang keadaannya bukan sekadar "tersedia", beserta keadaannya
  di_luar_tersedia(...)  bagian roll berstatus tersedia yang tidak boleh ikut angka Tersedia
  klausa(keadaan, ...)   saringan daftar roll menurut keadaannya
  tandai(rolls, ...)     untuk layar: `keadaan`, `keadaan_label`, `untuk`, `bagian`, `sebagian`
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from core_utils import DEFAULT_ENTITY_ID
from db import db

EPS = 0.001
TERSEDIA, DIPESAN, KEEP, DISISIHKAN, DI_JALAN, KE_TRANSIT, BELUM_BISA = (
    "tersedia", "dipesan", "keep", "disisihkan", "di_jalan", "ke_transit", "belum_bisa")
#: Kartu yang rollnya ada di gudang, dan yang belum sampai. "Akan datang" belum berupa roll, jadi tidak ada di sini.
DI_GUDANG = (TERSEDIA, DIPESAN, KEEP, DISISIHKAN)
BELUM_SAMPAI = (DI_JALAN, KE_TRANSIT)
LABEL = {TERSEDIA: "Tersedia", DIPESAN: "Dipesan", KEEP: "Keep", DISISIHKAN: "Disisihkan", DI_JALAN: "Di jalan", KE_TRANSIT: "Dibawa ke Transit",
         BELUM_BISA: "Belum bisa dipakai"}
#: sebab → (lencana di barisnya, kata di kalimat "3 roll belum bisa dipakai: 2 sedang diperiksa, 1 mutunya di bawah kodenya").
SEBAB: Dict[str, Tuple[str, str]] = {
    "diperiksa": ("Sedang diperiksa", "sedang diperiksa"),
    "di_bawah_kode": ("Mutu di bawah kodenya", "mutunya di bawah kodenya"),
    "bs": ("Barang BS", "Barang BS"),
    "ditahan": ("Ditahan", "ditahan"),
    "diproses": ("Sedang dikerjakan", "sedang dikerjakan"),
    "rusak": ("Rusak", "rusak"),
    "retur": ("Di gudang retur", "di gudang retur"),
    "makloon": ("Untuk makloon", "disiapkan untuk makloon"),
    "pt_lain": ("Untuk PT lain", "disiapkan untuk PT lain"),
    "pindah": ("Akan dipindah", "akan dipindah ke gudang lain"),
    "draf": ("Akan diperbaiki", "tertulis di draf perbaikan"),
    "dokumen": ("Dipakai dokumen lain", "dipakai dokumen lain"),
}
_DIPEGANG = ("reserved", "committed", "picked", "packed")
_TERTAHAN = {"quarantine": "diperiksa", "blocked": "ditahan", "hold": "ditahan", "wip": "diproses", "damaged": "rusak"}
_JALAN = ("in_transit_transfer", "in_transit_intercompany", "in_transit_inbound")
#: Semua status yang rollnya dihitung di layar Stok.
STATUS = ("available", *_DIPEGANG, *_TERTAHAN, *_JALAN)
KOLOM = {"_id": 0, **dict.fromkeys(("id", "roll_no", "product_id", "owner_entity_id", "warehouse_id", "status", "unit", "length_remaining", "length_reserved",
                                    "length_reservations", "reserved_ref", "transfer_ref", "earmarked_for", "active_movement", "grade", "bentuk", "bin_id",
                                    "inspection.hold.held", "tahanan_aktif", "qc_hold_pending", "unit_cost", "base_unit_cost"), 1)}


class Bagian(NamedTuple):
    """Sepotong panjang roll: masuk kartu mana, sebabnya bila belum bisa dipakai, panjangnya (satuan dasar), dan pesanan pemegangnya."""
    kartu: str
    sebab: str
    qty: float
    pesanan: str = ""


class Keadaan(NamedTuple):
    utama: str                 # kartu tempat rollnya dihitung
    sebab: str
    bagian: List[Bagian]
    bebas: float = 0.0         # panjang yang tidak dipegang pesanan atau dokumen mana pun
    asal: str = ""
    tujuan: str = ""
    pindah: str = ""           # dokumen perpindahannya


class Konteks:
    """Dokumen yang menentukan keadaan sekumpulan roll, dibaca sekali."""

    def __init__(self) -> None:
        self.barang: Dict[str, Dict[str, Any]] = {}
        self.pesanan: Dict[str, Dict[str, Any]] = {}
        self.pindah: Dict[str, Dict[str, Any]] = {}
        self.draf: Dict[str, str] = {}
        self.retur: frozenset = frozenset()
        self.dihitung: frozenset = frozenset()
        self.faktor: Dict[str, float] = {}
        self.hak: Any = None

    def panjang(self, r: Dict[str, Any], n: Any) -> Optional[float]:
        """Jumlah `n` (satuan roll) dalam satuan dasar barangnya; None = satuannya tidak bisa diubah."""
        p = self.barang.get(r.get("product_id") or "") or {}
        dasar, satuan = (p.get("base_unit") or "meter").lower(), (r.get("unit") or "").lower()
        n = float(n or 0)
        if not satuan or satuan == dasar or n == 0:
            return round(n, 4)
        from services import uom_service as u
        try:
            return round(float(u.convert(p, n, u._norm(satuan), u._norm(dasar), self.faktor, precision=4)), 4)
        except Exception:  # noqa: BLE001 — satuan tak terkonversi juga dilewati saldo (`rebuild_balance`)
            return None


def id_pindah(r: Dict[str, Any]) -> str:
    """Dokumen perpindahan roll ini. Roll pesanan mencatatnya di `transfer_ref`; roll yang dipindah tanpa pesanan di `reserved_ref`."""
    ref = r.get("reserved_ref") or {}
    return str((r.get("transfer_ref") or {}).get("id") or (ref.get("id") if ref.get("type") in ("wh_transfer", "transfer") else "") or "")


def pesanan_pindah(t: Dict[str, Any]) -> str:
    """Pesanan yang meminta perpindahan ini, bila ada."""
    return str(t.get("sales_order_id") or t.get("linked_order_id") or "")


def untuk_pesanan(status: Any) -> str:
    """Kartu roll yang dipegang pesanan berstatus `status`. Yang tidak dikenal dianggap sudah jalan: rollnya memang dipegang."""
    from services.keep_pending import BELUM_JALAN
    return KEEP if status in BELUM_JALAN else DIPESAN


def _pemegang(ref: Dict[str, Any], kx: Konteks) -> Tuple[str, str, str]:
    """(kartu, sebab, pesanan) menurut rujukan pemegang rollnya."""
    jenis, did = ref.get("type") or "", str(ref.get("id") or "")
    if jenis in ("transfer", "wh_transfer"):
        t = kx.pindah.get(did) or {}
        if so := pesanan_pindah(t):
            return untuk_pesanan((kx.pesanan.get(so) or {}).get("status")), "", so
        return BELUM_BISA, "pt_lain" if jenis == "transfer" or t.get("transfer_kind") == "inter_entity" else "pindah", ""
    if jenis == "makloon":
        return BELUM_BISA, "makloon", ""
    if jenis in ("", "sales_order", "order") or did in kx.pesanan:
        return untuk_pesanan((kx.pesanan.get(did) or {}).get("status")), "", did
    return BELUM_BISA, "dokumen", ""


def sebab_bebas(r: Dict[str, Any], kode: Any, *, draf: Iterable[str] = (), retur: Iterable[str] = ()) -> Tuple[str, str]:
    """(kartu, sebab) panjang bebas satu roll berstatus tersedia. Sama dengan yang boleh dicadangkan pesanan baru dari toko mana pun
    (`alokasi_pesanan.stok_layak`); perubahan di sana wajib ikut ke sini, dan sebaliknya."""
    from services.bs_nilai import GRADE_BS
    from services.bs_penjualan import BENTUK_KARUNG
    from services.stok_pilih_roll import terpisah
    mutu = str(r.get("grade") or "").strip().upper()
    if (r.get("earmarked_for") or {}).get("id"):
        return DISISIHKAN, ""
    if ditahan(r):
        return BELUM_BISA, "ditahan"
    if mutu == GRADE_BS or r.get("bentuk") == BENTUK_KARUNG:
        return BELUM_BISA, "bs"
    if terpisah(kode, mutu):
        return BELUM_BISA, "di_bawah_kode"
    if r.get("id") in draf:
        return BELUM_BISA, "draf"
    if r.get("warehouse_id") in retur:
        return BELUM_BISA, "retur"
    return TERSEDIA, ""


def ditahan(r: Dict[str, Any]) -> bool:
    """Roll berstatus tersedia yang masih menyimpan tahanan (`roll_state.ADA_TAHANAN`)."""
    return bool(((r.get("inspection") or {}).get("hold") or {}).get("held") is True or r.get("tahanan_aktif") or "reason" in (r.get("qc_hold_pending") or {}))


def bagi(r: Dict[str, Any], kx: Konteks) -> Optional[Keadaan]:
    """Keadaan satu roll. None = bukan stok di layar ini (terkirim, habis, di mitra), atau satuannya tidak bisa diubah."""
    st, n = r.get("status") or "", kx.panjang(r, r.get("length_remaining"))
    if st not in STATUS or n is None or n <= EPS:
        return None
    pesan = [(x.get("ref") or {}, kx.panjang(r, x.get("qty")) or 0.0) for x in r.get("length_reservations") or []]
    if not pesan and float(r.get("length_reserved") or 0) > 0:
        pesan = [({}, kx.panjang(r, r["length_reserved"]) or 0.0)]
    if st in _JALAN:
        return _di_jalan(r, st, n, pesan, kx)
    if st in _DIPEGANG:
        kartu, sebab, so = _pemegang(r.get("reserved_ref") or {}, kx)
        return Keadaan(kartu, sebab, [Bagian(kartu, sebab, n, so)])
    if st in _TERTAHAN:
        return Keadaan(BELUM_BISA, _TERTAHAN[st], [Bagian(BELUM_BISA, _TERTAHAN[st], n)])
    if (r.get("active_movement") or {}).get("id"):          # sedang berpindah rak: fisiknya ada, tidak bisa diambil
        return Keadaan(BELUM_BISA, "ditahan", [Bagian(BELUM_BISA, "ditahan", n)])
    out: List[Bagian] = []
    for ref, q in pesan:
        if q > EPS:
            kartu, sebab, so = _pemegang(ref, kx)
            out.append(Bagian(kartu, sebab, min(q, n), so))
            n = round(n - min(q, n), 4)
    for b in (kx.hak.di_roll(r["id"]) if kx.hak and n > EPS else ()):      # sudah tiba untuk pesanan yang menunggu (`hak_roll`)
        q = min(kx.panjang(r, b["qty"]) or 0.0, n)
        if q > EPS:
            out.append(Bagian(untuk_pesanan((kx.pesanan.get(b["so_id"]) or {}).get("status")), "", q, b["so_id"]))
            n = round(n - q, 4)
    if n > EPS:
        kartu, sebab = sebab_bebas(r, (kx.barang.get(r.get("product_id") or "") or {}).get("grade"), draf=kx.draf, retur=kx.retur)
        out.insert(0, Bagian(kartu, sebab, n))
        return Keadaan(kartu, sebab, out, n)
    besar = max(out, key=lambda b: b.qty)
    return Keadaan(besar.kartu, besar.sebab, out)


def _di_jalan(r: Dict[str, Any], st: str, n: float, pesan: List[Tuple[Dict[str, Any], float]], kx: Konteks) -> Keadaan:
    from services.bawa_transit import BAWA
    ref, tid = r.get("reserved_ref") or {}, id_pindah(r)
    t = kx.pindah.get(tid) or {}
    kartu = KE_TRANSIT if t.get("jenis") == BAWA else DI_JALAN
    so = pesanan_pindah(t) if ref.get("type") in ("wh_transfer", "transfer") else str(ref.get("id") or "")
    dipesan = n if so or (r.get("earmarked_for") or {}).get("id") else min(sum(q for _, q in pesan), n)
    asal = t.get("source_warehouse_id") or r.get("warehouse_id") or ""
    tujuan = asal if t.get("status") == "returning" else t.get("dest_warehouse_id") or ("" if st == "in_transit_transfer" else r.get("warehouse_id") or "")
    return Keadaan(kartu, "", [Bagian(kartu, "", n, so)], 0.0 if kartu == KE_TRANSIT else round(n - dipesan, 4), asal, tujuan, tid)


# ── membaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _draf(ids: Optional[List[str]]) -> Dict[str, str]:
    from services.repair_order_service import draf_barang
    return await draf_barang(ids)


async def konteks(rolls: Iterable[Dict[str, Any]], *, hak: Any = None, draf: Optional[Dict[str, str]] = None, satuan: Optional[Dict[str, Any]] = None) -> Konteks:
    """Semua dokumen yang disebut `rolls`, sekali baca. `hak` = `hak_roll.hitung` barang-barang itu."""
    from services import uom_service
    from services.stock_figures import warehouse_map
    from services.stok_pilih_roll import KOLOM_SATUAN
    rolls, kx = list(rolls), Konteks()
    pids = sorted({r["product_id"] for r in rolls if r.get("product_id")})
    kx.barang = satuan if satuan is not None else {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, KOLOM_SATUAN)}
    kx.faktor = await uom_service.load_fixed_factors()
    kx.draf = draf if draf is not None else await _draf(pids)
    kx.dihitung = frozenset(w for w, x in (await warehouse_map()).items() if x["counted"])
    kx.retur = frozenset(await db.warehouses.distinct("id", {"roles": "return"}))
    kx.hak = hak
    pindah = sorted({x for r in rolls if (x := id_pindah(r))} | {str((x.get("ref") or {}).get("id") or "") for r in rolls for x in r.get("length_reservations") or []
                                                                 if (x.get("ref") or {}).get("type") in ("transfer", "wh_transfer")})
    if pindah:
        kx.pindah = {t["id"]: t async for t in db.warehouse_transfers.find({"id": {"$in": pindah}}, {
            "_id": 0, "id": 1, "code": 1, "number": 1, "jenis": 1, "status": 1, "transfer_kind": 1, "source_warehouse_id": 1, "dest_warehouse_id": 1,
            "sales_order_id": 1, "linked_order_id": 1, "expected_arrival_date": 1, "eta": 1})}
    so = {str((ref or {}).get("id") or "") for r in rolls for ref in (r.get("reserved_ref"), *((x.get("ref") for x in r.get("length_reservations") or [])))}
    so |= {pesanan_pindah(t) for t in kx.pindah.values()} | {b["so_id"] for b in (hak.bagian if hak else ())}
    if so - {""}:
        kx.pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": sorted(so - {""})}}, {
            "_id": 0, "id": 1, "number": 1, "status": 1, "customer_id": 1, "customer_name": 1, "created_by": 1, "sales_id": 1, "sales_team": 1,
            "entity_id": 1, "reservation_expires_at": 1, "pay_hold": 1})}
    return kx


def _rendah() -> List[str]:
    import domain_registry as dr
    return [g["value"] for g in dr.GRADES if int(g["rank"]) > 1]


async def _cabang_khusus(draf: Dict[str, str], hak: Any) -> List[Dict[str, Any]]:
    """Roll berstatus tersedia yang keadaannya mungkin bukan "tersedia". Selebihnya pasti tersedia, jadi cukup dihitung saldonya."""
    from services.bs_nilai import GRADE_BS
    from services.bs_penjualan import BENTUK_KARUNG
    from services.roll_state import ADA_TAHANAN
    retur = await db.warehouses.distinct("id", {"roles": "return"})
    ids = sorted({*draf, *(b["roll_id"] for b in (hak.bagian if hak else ()))})
    return [{"grade": {"$in": sorted({*_rendah(), GRADE_BS})}}, {"earmarked_for.id": {"$gt": ""}}, {"length_reserved": {"$gt": 0}},
            {"active_movement.id": {"$gt": ""}}, {"bentuk": BENTUK_KARUNG}, *ADA_TAHANAN,
            *([{"warehouse_id": {"$in": retur}}] if retur else []), *([{"id": {"$in": ids}}] if ids else [])]


async def baca(product_ids: Optional[Iterable[str]] = None, *, hak: Any = None, status: Iterable[str] = STATUS,
               saring: Optional[Dict[str, Any]] = None) -> Tuple[List[Tuple[Dict[str, Any], Keadaan]], Konteks]:
    """([(roll, keadaannya)], konteksnya) untuk semua roll yang perlu dilihat satu per satu. Roll biasa yang tersedia seluruhnya tidak ada di
    sini. `product_ids` None = semua barang; `saring` = saringan roll tambahan (satu gudang). Hanya gudang yang dihitung (`stock_figures.warehouse_map`)."""
    from services.stock_figures import counted_warehouse_ids
    ids = None if product_ids is None else [p for p in dict.fromkeys(product_ids) if p]
    if ids == []:
        return [], Konteks()
    draf, status = await _draf(ids), list(status)
    dasar: Dict[str, Any] = {**(saring or {}), **({"product_id": {"$in": ids}} if ids is not None else {}), "length_remaining": {"$gt": EPS}}
    lain = [s for s in status if s != "available"]
    # Satu cabang satu indeks: `$or` di akar dan tiap cabang membawa saringan dasarnya, jadi yang dibaca hanya roll yang memang khusus (ratusan
    # sampai ribuan), bukan semua roll tersedia.
    khusus = {"$or": [{**dasar, "status": "available", "$and": [c]} for c in await _cabang_khusus(draf, hak)]}
    baca_ = [db.inventory_rolls.find(q, KOLOM).to_list(None) for q in ([khusus] if "available" in status else []) + ([{**dasar, "status": {"$in": lain}}] if lain else [])]
    dihitung = await counted_warehouse_ids()
    rolls = [r for bagian in await asyncio.gather(*baca_) for r in bagian if r.get("warehouse_id") in dihitung]
    kx = await konteks(rolls, hak=hak, draf=draf)
    return [(r, k) for r in rolls if (k := bagi(r, kx))], kx


async def di_luar_tersedia(product_ids: Optional[Iterable[str]] = None, hak: Any = None, dibaca: Optional[tuple] = None) -> List[Dict[str, Any]]:
    """Panjang bebas roll berstatus tersedia yang TIDAK ikut Tersedia, satu baris per roll: `{roll_id, product_id, warehouse_id, owner_entity_id,
    kartu, sebab, qty, grade, kode, pemilik_sisihan, bisa_pemiliknya, draf}` (`bisa_pemiliknya` = pesanan toko yang disisihkan bisa memakainya). Dipotong sekali di `stock_figures.segments`; pembaca lain tidak mengurangi lagi."""
    isi, kx = dibaca or await baca(product_ids, hak=hak, status=("available",))
    out = []
    for r, k in isi:
        if r["status"] == "available" and k.bebas > EPS and k.utama != TERSEDIA:
            out.append({"roll_id": r["id"], "product_id": r["product_id"], "warehouse_id": r["warehouse_id"], "owner_entity_id": r.get("owner_entity_id") or DEFAULT_ENTITY_ID,
                        "kartu": k.utama, "sebab": k.sebab, "qty": k.bebas, "grade": str(r.get("grade") or "").strip().upper(),
                        "kode": (kx.barang.get(r["product_id"]) or {}).get("grade") or "",
                        "pemilik_sisihan": str((r.get("earmarked_for") or {}).get("id") or ""), "draf": kx.draf.get(r["id"], ""),
                        "bisa_pemiliknya": k.utama == DISISIHKAN and sebab_bebas({**r, "earmarked_for": None}, (kx.barang.get(r["product_id"]) or {}).get("grade"),
                                                                                 draf=kx.draf, retur=kx.retur)[0] == TERSEDIA})
    return out


async def pilihan_saringan(keadaan: str, actor: Optional[Dict[str, Any]] = None) -> Tuple[str, ...]:
    """Keadaan yang dijawab saringan daftar roll bagi pembacanya; () = tidak dikenal. Yang disembunyikan `tandai` juga tidak dijawab di sini: sebabnya
    bagi yang tidak melihat mutu, dan bedanya Dipesan, Keep, dan Disisihkan bagi yang hanya memegang pesanannya sendiri."""
    from services import sales_ownership
    from services.field_visibility import hidden_for_user
    dipegang = (DIPESAN, KEEP, DISISIHKAN)
    if keadaan in SEBAB:
        return () if actor and "grade" in await hidden_for_user(actor) else (keadaan,)
    if keadaan in dipegang and actor and sales_ownership.is_owner_locked(actor):
        return dipegang
    return (keadaan,) if keadaan in LABEL else ()


async def klausa(keadaan: Iterable[str], product_ids: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Saringan `inventory_rolls` untuk satu atau beberapa keadaan (`LABEL`, atau sebab di `SEBAB`), aturan yang sama dengan kartunya."""
    keadaan = {keadaan} if isinstance(keadaan, str) else set(keadaan)
    from services import hak_roll
    ids = None if product_ids is None else [p for p in product_ids if p]
    hak = await hak_roll.hitung(ids)
    isi, kx = await baca(ids, hak=hak)
    cocok = sorted(r["id"] for r, k in isi if keadaan & {k.utama, k.sebab})
    if TERSEDIA not in keadaan:
        return {"id": {"$in": cocok}}
    return {"$or": [{"id": {"$in": cocok}}, {"status": "available", "$nor": await _cabang_khusus(kx.draf, hak)}]}


async def klausa_cakupan(cakupan: Dict[str, Any], product_ids: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Saringan roll layar Stok menurut `stock_figures.cakupan_stok`: PT pemilik, dan gudang yang dilihat. Yang di jalan milik gudang tujuannya, yang
    dibawa ke Transit terlihat di gudang asal dan tujuannya (`BahanStok._cocok`), jadi daftarnya sama dengan kartunya."""
    from services.stock_figures import BahanStok, batas, counted_warehouse_ids
    pts, whs = batas(cakupan)
    dihitung = await counted_warehouse_ids()
    pt = {"owner_entity_id": {"$in": sorted(pts)}, "length_remaining": {"$gt": EPS}}
    if whs is None:
        return {**pt, "status": {"$in": list(STATUS)}, "warehouse_id": {"$in": sorted(dihitung)}}
    isi, _ = await baca(product_ids, status=_JALAN)
    jalan = sorted(r["id"] for r, k in isi if BahanStok._cocok(r, k, pts, whs))
    return {**pt, "$or": [{"status": {"$in": [s for s in STATUS if s not in _JALAN]}, "warehouse_id": {"$in": sorted(whs & dihitung)}}, {"id": {"$in": jalan}}]}


# ── untuk layar ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def tanggal(iso: Any) -> str:
    """"31 Des"; batas tahan disimpan dalam UTC, dibaca dalam hari WIB."""
    from services.analytics_time import _BULAN
    from services.book_date import tanggal_buku
    try:
        h = tanggal_buku(datetime.fromisoformat(str(iso).replace("Z", "+00:00"))) if "T" in str(iso) else str(iso)[:10]
        return f"{int(h[8:10])} {_BULAN[int(h[5:7]) - 1]}"
    except (ValueError, IndexError):
        return ""


async def tandai(rolls: List[Dict[str, Any]], actor: Optional[Dict[str, Any]] = None, *, hak: Any = None) -> None:
    """Isi baris roll untuk layar. Pembaca yang hanya memegang pesanannya sendiri (`sales_ownership`) tidak menerima nama toko atau nomor pesanan
    milik orang lain: keadaannya ditulis "Sudah dipesan". Yang tidak melihat mutu tidak diberi tahu sebab mutunya."""
    from services import hak_roll, sales_ownership
    from services.field_visibility import hidden_for_user
    from services.special_order_status import angka
    hak = hak or await hak_roll.hitung(sorted({r["product_id"] for r in rolls if r.get("product_id")}))
    kx = await konteks(rolls, hak=hak)
    terbatas = sales_ownership.is_owner_locked(actor) if actor else False
    tanpa_mutu = bool(actor) and "grade" in await hidden_for_user(actor)
    sebab = {} if terbatas else await _sebab_belum(rolls, kx)
    tokonya = await _toko_sendiri([r for r in rolls if (r.get("earmarked_for") or {}).get("id")], actor) if terbatas else None
    for r in rolls:
        k = bagi(r, kx) if r.get("warehouse_id") in kx.dihitung else None
        r.update(keadaan="", keadaan_label="", sebab="", untuk="", bagian={}, sebagian="")
        if not k:
            continue
        so = next((kx.pesanan[b.pesanan] for b in k.bagian if b.pesanan in kx.pesanan and b.kartu == k.utama), None) or next(
            (kx.pesanan[b.pesanan] for b in k.bagian if b.pesanan in kx.pesanan), None)
        sisih, boleh = r.get("earmarked_for") or {}, True
        if terbatas:
            boleh = sales_ownership.owns(so, actor) if so else (sisih["id"] in tokonya if sisih.get("id") else True)
        r["keadaan"], r["sebab"] = k.utama, "" if tanpa_mutu else k.sebab
        r["keadaan_label"] = (SEBAB[k.sebab][0] if k.sebab and not tanpa_mutu else LABEL[k.utama])
        for b in k.bagian:
            r["bagian"][b.kartu] = round(r["bagian"].get(b.kartu, 0.0) + b.qty, 2)
        dipesan = round(sum(b.qty for b in k.bagian if b.kartu in (DIPESAN, KEEP)), 2)
        if k.utama not in (DIPESAN, KEEP, *BELUM_SAMPAI) and dipesan > EPS:
            satuan = (kx.barang.get(r["product_id"]) or {}).get("base_unit") or ""
            r["sebagian"] = f"{angka(dipesan)} dari {angka(round(sum(b.qty for b in k.bagian), 2))} {satuan} dipesan"
        if not boleh and k.utama in (DIPESAN, KEEP, DISISIHKAN):
            # sales tidak perlu tahu roll itu dipegang siapa atau untuk apa; satu kata untuk ketiganya
            r["bagian"], r["keadaan"], r["keadaan_label"] = {DIPESAN: round(sum(r["bagian"].values()), 2)}, DIPESAN, "Sudah dipesan"
            continue
        r["untuk"] = sebab.get(r["id"]) or _untuk(k, so if boleh else None, sisih if boleh else {}, kx, terbatas)


async def _sebab_belum(rolls: List[Dict[str, Any]], kx: Konteks) -> Dict[str, str]:
    """{id roll: "Perbaikan KSC/RPR-0001" · "QC 4 poin: Bolong"} untuk roll yang belum bisa dipakai: semua yang memegangnya (`pemegang_roll`), dan cara
    melepasnya bila masih memakai cara lama (PP-06)."""
    from services import pemegang_roll
    from services.roll_hold_service import cara_lama
    belum = [r for r in rolls if (k := bagi(r, kx)) and k.utama == BELUM_BISA and k.sebab in ("ditahan", "diproses", "diperiksa", "dokumen", "makloon", "draf")]
    pegang = await pemegang_roll.sebab_ditahan(belum) if belum else {}
    out = {}
    for r in belum:
        ref = r.get("bucket_ref") or {}
        kata = [f"Perbaikan {ref['number']}" if ref.get("type") == "repair" and ref.get("number") else "", ref.get("reason") or "",
                "" if ref.get("type") == "repair" else pegang.get(r["id"], ""), f"draf perbaikan {kx.draf[r['id']]}" if r["id"] in kx.draf else "",
                "cara lama, lepas dari kartu rollnya" if cara_lama(r) else ""]
        out[r["id"]] = ", ".join(dict.fromkeys(k for k in kata if k))
    return out


def _untuk(k: Keadaan, so: Optional[Dict[str, Any]], sisih: Dict[str, Any], kx: Konteks, terbatas: bool) -> str:
    """"SO-00118, Toko Mawar, sampai 31 Des" · "Toko Anggrek, belum ada pesanan" · "TRF-00031, tiba 31 Des"."""
    from services.keep_pending import batas_pesanan
    kata: List[str] = []
    t = kx.pindah.get(k.pindah) or {}
    if so:
        kata = [so.get("number") or "", so.get("customer_name") or ""]
        if k.utama == KEEP and (akhir := tanggal(batas_pesanan(so)[0])):
            kata.append(f"sampai {akhir}")
    elif sisih.get("id"):
        kata = [sisih.get("name") or "", "belum ada pesanan" if sisih.get("type") == "customer" else ""]
    elif t and not terbatas:
        eta = tanggal(t.get("expected_arrival_date") or t.get("eta"))
        kata = [t.get("code") or t.get("number") or "", f"tiba {eta}" if eta else ""]
    if t.get("status") == "returning":
        kata.append("sedang kembali")
    return ", ".join(x for x in kata if x)


async def _toko_sendiri(rolls: List[Dict[str, Any]], actor: Dict[str, Any]) -> set:
    """Id sisihan yang boleh dibaca: pelanggan atau pesanan milik pembaca."""
    from services import owner_scope, sales_ownership
    ids = sorted({str(r["earmarked_for"]["id"]) for r in rolls})
    if not ids:
        return set()
    return {*(await owner_scope.toko_saya(actor)), *await db.sales_orders.distinct("id", {"$and": [{"id": {"$in": ids}}, sales_ownership.owner_clause(actor)]})}


#: Isi satu roll bagi pembaca tanpa `field_visibility.rak` (bawaan: sales). Daftar ini tertutup: kolom roll yang baru tidak ikut terkirim sendiri.
UNTUK_SALES = ("id", "roll_no", "product_id", "sku", "product_name", "status", "unit", "length_initial", "length_remaining", "length_reserved", "owner_entity_id",
               "owner_entity_name", "warehouse_city", "keadaan", "keadaan_label", "untuk", "bagian", "sebagian", "bentuk", "grade", "lot", "created_at",
               "ditemukan_lewat", "grade_belum_diisi")


async def untuk_sales(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris roll yang sudah ditandai (`tandai`), hanya isi yang boleh dilihat; tempatnya disebut kotanya. Grade dan lot masih melewati saringannya
    sendiri (`field_visibility`)."""
    from services.stock_figures import warehouse_map
    from services.kota import nama_kota
    wm = await warehouse_map()
    return [{**{k: r[k] for k in UNTUK_SALES if k in r}, "warehouse_city": nama_kota((wm.get(r.get("warehouse_id") or "") or {}).get("kota") or "") or r.get("warehouse_city") or ""}
            for r in rolls]
