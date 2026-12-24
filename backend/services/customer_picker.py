"""PLB-T2 (Tahap 2, T1 spec §6.3-§6.4) — pemilih toko di server.

Sales mencari toko dan langsung melihat pemegang + belanja terakhirnya. Toko milik sales lain tetap MUNCUL (baris
terkunci, supaya sales tahu siapa pemegangnya) tetapi tanpa HP, alamat, tim, segmen, piutang, atau harga: field
rincian ringkas untuk checkout (phone, addresses, wilayah, sales_team, segment, status, shared_walk_in, tax_profile) hanya dibawa baris yang `bisa_pilih`.

Halaman dihitung di server: toko dikelompokkan menurut `relasi` (urutan milik < tim < akses < umum < lepas < lain),
tiap kelompok dihitung dan dibaca per halaman (skip/limit) — tidak memuat semua toko lalu memotong.
"""
import re
from typing import Any, Dict, List, Optional

from db import db
from pagination import envelope
from services.customer_identity import kunci_nama, phone_baku, status_verifikasi
from services.wilayah_service import LOCATION_KEYS

#: Urutan relasi pada daftar (juga urutan kelompok baca).
URUTAN_RELASI = ("milik", "tim", "akses", "umum", "lepas", "lain")
BISA_PILIH = {"milik", "tim", "akses", "umum"}
_KUNCI = {"lepas": "TOKO_LEPAS", "lain": "TOKO_SALES_LAIN"}
_MIN_ANGKA_HP = 6
_PROYEKSI = {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "entity_id": 1, "assigned_sales_id": 1,
             "assigned_sales_name": 1, "sales_team": 1, "shared_walk_in": 1, "pic_name": 1, "phone": 1, "addresses": 1,
             "segment": 1, "status": 1, "tax_profile": 1, "verification": 1, **{k: 1 for k in LOCATION_KEYS}}


def saring_nama(q: str) -> List[Dict[str, Any]]:
    """Cabang pencarian NAMA toko (dipakai juga laporan pergerakan): `name_key` (kunci baku), ditambah cadangan untuk toko
    yang belum punya `name_key` (data sebelum Tahap 1 / sebelum `pelanggan_rapikan.py --terapkan` langkah `kunci`):
    `name` mengandung `q`, tanpa beda huruf besar-kecil, regex di-escape (review akhir I5)."""
    q = (q or "").strip()
    if not q:
        return []
    pilihan: List[Dict[str, Any]] = []
    kunci = kunci_nama(q)
    if kunci:
        pilihan.append({"name_key": {"$regex": re.escape(kunci)}})
    pilihan.append({"name_key": {"$in": [None, ""]}, "name": {"$regex": re.escape(q), "$options": "i"}})
    return pilihan


def _filter_cari(q: str) -> Optional[Dict[str, Any]]:
    """Saringan pencarian `q` (OR): nama (`saring_nama`), awalan kode, awalan kota, HP (≥ 6 angka); regex selalu di-escape.
    Kosong → None (tanpa saringan)."""
    q = (q or "").strip()
    if not q:
        return None
    pilihan: List[Dict[str, Any]] = saring_nama(q)
    pilihan.append({"code": {"$regex": "^" + re.escape(q), "$options": "i"}})
    pilihan.append({"city": {"$regex": "^" + re.escape(q), "$options": "i"}})
    if sum(ch.isdigit() for ch in q) >= _MIN_ANGKA_HP:
        try:
            from services.customer_write_service import _bentuk_hp
            pilihan.append({"phone": {"$in": _bentuk_hp(phone_baku(q))}})
        except ValueError:
            pass
    return {"$or": pilihan}


async def _filter_akses(actor: Dict[str, Any]) -> Dict[str, Any]:
    """Toko berpemegang lain yang boleh dibuka aktor (`can_access_customer`, tujuan UBAH): dipakai untuk memisah
    kelompok `akses` dari `lain`. Baris halaman tetap diputus per baris oleh `can_access_customer`."""
    from role_registry import CROSS_ENTITY_ROLES
    from services.customer_service import _pt_pengguna
    from services.data_scope import own_scoped, owner_ids
    if actor.get("role") in CROSS_ENTITY_ROLES:
        return {}
    pt = _pt_pengguna(actor)
    pagar: Dict[str, Any] = {"$or": [{"entity_id": {"$in": pt}}, {"entity_id": {"$in": ["", None]}}]} if pt else {}
    if own_scoped(actor):
        ids = list(await owner_ids(actor) or [])
        pemilik = {"$or": [{"assigned_sales_id": {"$in": ids}}, {"sales_team.sales_id": {"$in": ids}}]}
        return {"$and": [pagar, pemilik]} if pagar else pemilik
    return pagar


async def _kelompok(actor: Dict[str, Any]) -> List[tuple]:
    """[(relasi, saringan)] saling lepas, berurutan menurut `URUTAN_RELASI`."""
    uid = actor.get("id") or "__tanpa_aktor__"
    bukan_umum = {"shared_walk_in": {"$ne": True}}
    milik = {"assigned_sales_id": uid}
    tim = {"sales_team.sales_id": uid}
    tanpa = {"$or": [{"assigned_sales_id": ""}, {"assigned_sales_id": None},
                     {"assigned_sales_id": {"$exists": False}}]}
    akses = await _filter_akses(actor)
    sisa = {"$nor": [milik, tim, tanpa]}
    return [
        ("milik", {"$and": [bukan_umum, milik]}),
        ("tim", {"$and": [bukan_umum, {"assigned_sales_id": {"$ne": uid}}, tim]}),
        ("akses", {"$and": [bukan_umum, sisa, {"sales_team.sales_id": {"$ne": uid}}, akses]}),
        ("umum", {"shared_walk_in": True}),
        ("lepas", {"$and": [bukan_umum, tanpa, {"sales_team.sales_id": {"$ne": uid}}]}),
        ("lain", {"$and": [bukan_umum, sisa, {"sales_team.sales_id": {"$ne": uid}}, {"$nor": [akses]} if akses
                           else {"_tak_ada_": 1}]}),
    ]


async def _nama_pt_banyak(ids: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    async for e in db.business_entities.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "legal_name": 1, "name": 1,
                                                                    "short_name": 1}):
        out[e["id"]] = e.get("legal_name") or e.get("name") or e.get("short_name") or e["id"]
    return out


def _hari_sejak(awal: str, hari_ini: str) -> Optional[int]:
    from datetime import date
    if not awal:
        return None
    return (date.fromisoformat(hari_ini) - date.fromisoformat(awal)).days


def _baris(c: Dict[str, Any], relasi: str, aktivitas: Dict[str, str], pt: Dict[str, str], hari_ini: str,
           akses_pt: bool = False, permintaan: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """SATU tempat membangun baris pemilih (tugas berikutnya menambah field di sini)."""
    terakhir = (aktivitas.get(c["id"]) or {}).get("last_order_at") or ""
    # Toko lepas tetap berlabel `lepas`, tetapi pengguna PT (admin/kasir: `can_access_customer` UBAH) boleh memesannya
    # — sama dengan penjaga pesanan; hanya sales (cakupan sendiri) terkunci.
    bisa = relasi in BISA_PILIH or (relasi == "lepas" and akses_pt)
    baris = {"id": c["id"], "name": c.get("name") or "", "code": c.get("code") or "", "city": c.get("city") or "",
             "entity_id": c.get("entity_id") or "", "entity_name": pt.get(c.get("entity_id") or "", ""),
             "assigned_sales_id": c.get("assigned_sales_id") or "",
             "assigned_sales_name": c.get("assigned_sales_name") or "",
             "relasi": relasi, "bisa_pilih": bisa, "kunci": "" if bisa else _KUNCI.get(relasi, ""),
             "last_order_at": terakhir, "hari_sejak_belanja": _hari_sejak(terakhir, hari_ini),
             "verification_status": status_verifikasi(c)}
    if relasi == "lepas":   # PLB-T8 — permintaan pegang terbuka toko ini (`None` = belum ada → tombol "Ajukan pegang")
        baris["permintaan_pegang"] = permintaan
    if bisa:
        baris.update(pic_name=c.get("pic_name") or "", phone=c.get("phone") or "", addresses=c.get("addresses") or [],
                     sales_team=c.get("sales_team") or [], segment=c.get("segment") or "",
                     status=c.get("status") or "", shared_walk_in=bool(c.get("shared_walk_in")),
                     tax_profile={"always_tax_invoice": bool((c.get("tax_profile") or {}).get("always_tax_invoice"))},
                     **{k: c.get(k) or "" for k in LOCATION_KEYS})   # G2-A: alamat pertama terisi kota pendaftaran
    return baris


def _milik(p: Optional[Dict[str, str]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Permintaan pegang terbuka + `milik_anda` (pengajunya aktor ini → layar menampilkan "Batalkan permintaan")."""
    return {**p, "milik_anda": p["requested_by_id"] == actor.get("id")} if p else None


async def cari_toko(actor: Dict[str, Any], entity_ids: List[str], *, q: str = "", page: int = 1,
                    page_size: int = 30, hari_ini: Optional[str] = None, toko_id: str = "") -> Dict[str, Any]:
    """Halaman toko untuk pemilih pesanan (amplop `pagination.envelope`). Lihat kepala modul untuk bentuk baris."""
    from services.book_date import tanggal_buku
    from services.customer_activity import aktivitas_toko
    from services.customer_service import UBAH, can_access_customer
    from services.reminder_policy import active_entity_ids
    hari_ini = hari_ini or tanggal_buku()
    page, page_size = max(1, int(page)), max(1, min(int(page_size), 200))
    aktif = set(await active_entity_ids())
    pt_ids = [e for e in dict.fromkeys(entity_ids or []) if e in aktif]
    dasar: Dict[str, Any] = {"entity_id": {"$in": pt_ids}, "status": {"$nin": ["inactive", "merged"]}}
    if toko_id:
        dasar["id"] = toko_id
    cari = _filter_cari(q)
    if cari:
        dasar = {"$and": [dasar, cari]}
    kelompok = await _kelompok(actor)
    jumlah = [await db.customers.count_documents({"$and": [dasar, f]}) for _, f in kelompok]
    total = sum(jumlah)
    lewati, sisa = (page - 1) * page_size, page_size
    hasil: List[tuple] = []
    for (relasi, f), n in zip(kelompok, jumlah):
        if sisa <= 0:
            break
        if lewati >= n:
            lewati -= n
            continue
        rows = await db.customers.find({"$and": [dasar, f]}, _PROYEKSI).sort([("name", 1), ("id", 1)]) \
            .skip(lewati).limit(sisa).to_list(sisa)
        lewati, sisa = 0, sisa - len(rows)
        hasil += [(relasi, c) for c in rows]
    aktivitas = await aktivitas_toko([c["id"] for _, c in hasil])
    pt = await _nama_pt_banyak(list({c.get("entity_id") or "" for _, c in hasil} - {""}))
    from services.customer_claims import permintaan_terbuka
    permintaan = await permintaan_terbuka(c["id"] for r, c in hasil if r == "lepas")   # satu kueri per halaman
    items = []
    for relasi, c in hasil:
        if relasi in ("akses", "lain"):   # kata akhir: `can_access_customer` (tujuan UBAH, R-T10a)
            relasi = "akses" if await can_access_customer(actor, c, untuk=UBAH) else "lain"
        akses_pt = relasi == "lepas" and await can_access_customer(actor, c, untuk=UBAH)
        items.append(_baris(c, relasi, aktivitas, pt, hari_ini, akses_pt, _milik(permintaan.get(c["id"]), actor)))
    return envelope(items, total, page, page_size)
