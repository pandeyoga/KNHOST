"""PLB-T11 (Tahap 2, T5 spec §6.8) — laporan pergerakan pelanggan: siapa memegang berapa toko, siapa yang belanja, siapa
yang tanpa belanja, siapa yang menambah toko baru, dan toko mana berpindah.

* `ringkasan` — satu baris per sales (ditambah baris "Lepas" yang hanya mengisi `dipegang`). Review akhir I6 (KP-2: angka
  masa lalu milik sales masa itu): `dipegang` dan `tanpa_belanja` = pemegang PADA tanggal acuan `min(akhir periode, hari
  ini)` (riwayat `customer_owner_history`, sekali baca per 1.000 toko), `belanja_periode` = toko yang belanja di periode
  menurut sales PESANAN (potret atribusi, sama dengan `pelanggan_baru`). Daftar toko memakai pemegang yang sama (saringan
  Sales + kolom Sales), jadi daftar cocok dengan baris ringkasan yang diklik.
* `daftar_toko` — halaman toko (amplop `pagination.envelope`) dengan `status` menurut urutan prioritas
  `lepas` > `baru` > `aktif` > `tanpa_belanja` > `diam`.
* `riwayat_pindah` — peralihan riwayat pemilik (`customer_owner_history`) yang berlaku di periode.
* `toko_tanpa_belanja` — pembaca Tanya KN (`inactive_customers`, kartu tindak lanjut).

Tidak ada hitungan baru: hari/ambang tanpa belanja = `customer_dormancy` (SATU hitungan); belanja = `customer_activity`
(`saring_belanja`, `aktivitas_toko`, `pelanggan_baru`); nilai belanja = ekspresi bersih laporan top pelanggan
(`routers.reporting.NET_EXPR`, `grand_total` − PPN); pindah = baris riwayat pemilik. Tanggal = tanggal buku WIB
`YYYY-MM-DD`; "hari ini" disuntik lewat `hari_ini` (None = `tanggal_buku()`). Toko dibaca per kelompok 1.000 lewat kursor.
Pindah sales/PT dihitung dari peralihan baris riwayat yang sales atau PT-nya berbeda dari baris sebelumnya; baris pertama toko
(buat, isi awal, impor, lead) tidak dihitung; pindah PT dengan sales yang sama tidak menambah masuk/keluar.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from pagination import envelope
from services import customer_dormancy as dorm
from services.book_date import tanggal_buku

_BATCH = 1000
STATUS_TOKO = ("lepas", "baru", "aktif", "tanpa_belanja", "diam")
LEPAS = "Lepas"
_PROYEKSI = {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "entity_id": 1, "assigned_sales_id": 1,
             "assigned_sales_name": 1, "owner_since": 1, "created_at": 1, "keep_until": 1}


# ── Periode ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def periode(date_from: Optional[str], date_to: Optional[str], hari_ini: Optional[str] = None) -> Tuple[str, str]:
    """(awal, akhir) tanggal buku inklusif. Kosong dua-duanya = bulan berjalan; satu kosong = ujung bulan tanggal yang
    ada. Tanggal tak sah atau awal > akhir → ValueError (router: 400)."""
    from services.customer_activity import rentang_periode
    a, z = (date_from or "").strip()[:10], (date_to or "").strip()[:10]
    for t in (a, z):
        if t:
            date.fromisoformat(t)
    if not a and not z:
        return rentang_periode(dorm.hari_ini_atau(hari_ini)[:7])
    awal, akhir = rentang_periode((a or z)[:7])
    a, z = a or awal, z or akhir
    if a > z:
        raise ValueError("Tanggal awal periode melewati tanggal akhir.")
    return a, z


def _batas_utc(a: str, z: str) -> Tuple[str, str]:
    """Rentang waktu UTC `[awal, akhir)` untuk tanggal buku WIB `a`..`z` inklusif (sama dengan `Period.mongo_range`)."""
    from services.analytics_time import wib_midnight_utc
    return (wib_midnight_utc(date.fromisoformat(a)), wib_midnight_utc(date.fromisoformat(z) + timedelta(days=1)))


def _cari(q: str) -> Optional[Dict[str, Any]]:
    q = (q or "").strip()
    if not q:
        return None
    from services.customer_picker import saring_nama
    pilihan: List[Dict[str, Any]] = [{"code": {"$regex": "^" + re.escape(q), "$options": "i"}},
                                     {"city": {"$regex": "^" + re.escape(q), "$options": "i"}}, *saring_nama(q)]
    return {"$or": pilihan}


# ── Pembacaan toko (kursor, kelompok 1.000) ─────────────────────────────────────────────────────────────────────────
async def _nama_pt(ids: Iterable[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    pilih = [i for i in dict.fromkeys(ids) if i]
    if pilih:
        async for e in db.business_entities.find({"id": {"$in": pilih}}, {"_id": 0, "id": 1, "short_name": 1,
                                                                          "name": 1, "legal_name": 1}):
            out[e["id"]] = e.get("short_name") or e.get("name") or e.get("legal_name") or e["id"]
    return out


async def _nilai_belanja(ids: List[str], entity_ids: List[str], a: str, z: str) -> Dict[str, float]:
    """customer_id → Σ nilai bersih pesanan BELANJA berumur buku dalam [a, z] di PT cakupan (ekspresi top pelanggan)."""
    from routers.reporting import NET_EXPR   # satu ekspresi nilai dengan laporan top pelanggan (impor ditunda: tanpa siklus)
    from services.customer_activity import saring_belanja
    awal, akhir = _batas_utc(a, z)
    pipa = [{"$match": saring_belanja({"customer_id": {"$in": ids}, "entity_id": {"$in": entity_ids},
                                       "created_at": {"$gte": awal, "$lt": akhir}})},
            {"$group": {"_id": "$customer_id", "v": {"$sum": NET_EXPR}}}]
    return {r["_id"]: round(float(r["v"] or 0), 2) async for r in db.sales_orders.aggregate(pipa)}


async def _kasus_terbuka(ids: List[str]) -> Dict[str, str]:
    from services.customer_dormancy_cases import COLL
    return {k["customer_id"]: k["status"] async for k in db[COLL].find(
        {"customer_id": {"$in": ids}, "status": "terbuka"}, {"_id": 0, "customer_id": 1, "status": 1})}


def _status(pegang: str, baru: bool, belanja: bool, tanpa: bool) -> str:
    if not pegang:
        return "lepas"
    if baru:
        return "baru"
    if belanja:
        return "aktif"
    return "tanpa_belanja" if tanpa else "diam"


def tanggal_acuan(z: str, hari_ini: str) -> str:
    """Tanggal keadaan toko untuk periode yang berakhir `z`: akhir periode, atau hari ini bila periode belum berakhir."""
    return min(z[:10], hari_ini[:10])


async def _calon_pindahan(entity_ids: List[str], t: str, sales_id: str) -> List[str]:
    """Toko yang PADA `t` dipegang di PT cakupan (oleh `sales_id` bila disaring) tetapi kini tidak lagi: baris riwayat
    TERTUTUP di PT itu yang masih berlaku sesudah `t`. Keputusan akhir tetap baris pemegang pada `t` (`_baca_toko`)."""
    from services.customer_ownership import COLL
    _, akhir = _batas_utc(t, t)
    q: Dict[str, Any] = {"entity_id": {"$in": entity_ids}, "terbuka": False, "valid_to": {"$gte": akhir}}
    if sales_id:
        q["sales_id"] = sales_id
    return sorted(c for c in await db[COLL].distinct("customer_id", q) if c)


async def _belanja_terakhir_sampai(ids: List[str], t: str) -> Dict[str, str]:
    """customer_id → tanggal belanja terakhir (lintas PT, `saring_belanja`) ≤ `t`. Hanya untuk toko yang belanja lagi
    SESUDAH `t` (belanja terakhir tersimpan `customer_balances` lebih baru dari tanggal acuan); satu agregasi per kelompok
    toko, dibatasi pesanan sebelum akhir hari `t` WIB (tidak memuat seluruh riwayat pesanan)."""
    from services.customer_activity import saring_belanja
    out: Dict[str, str] = {}
    if not ids:
        return out
    _, akhir = _batas_utc(t, t)
    pipa = [{"$match": saring_belanja({"customer_id": {"$in": ids}, "created_at": {"$lt": akhir}})},
            {"$group": {"_id": "$customer_id", "m": {"$max": "$created_at"}}}]
    async for r in db.sales_orders.aggregate(pipa):
        try:
            tgl = tanggal_buku(r["m"]) if r.get("m") else ""
        except ValueError:
            continue
        if tgl:
            out[r["_id"]] = min(tgl, t)
    return out


async def _baca_toko(entity_ids: List[str], a: str, z: str, hari_ini: str, *, sales_id: str = "",
                     q: str = "") -> List[Dict[str, Any]]:
    """Toko `active`/`blocked` bukan walk-in yang PADA tanggal acuan `t = min(z, hari_ini)` terdaftar dan dikelola PT
    cakupan (pemegang apa pun, termasuk lepas), lengkap dengan hari tanpa belanja, nilai belanja periode, status, dan
    status kasus. Dibaca per 1.000 toko lewat kursor.

    Review akhir I6 — pemegang, PT, dan tanggal serah = baris riwayat pemilik pada `t` (`baris_pemilik_pada_banyak`);
    `hari_tanpa_belanja`/`tanpa_belanja` dihitung pada `t` dengan belanja terakhir ≤ `t` dan batas PT pada `t`. Untuk
    periode berjalan `t` = hari ini → sama persis dengan `customer_dormancy` (baris riwayat terbuka = pemegang kini; tanggal
    serah dokumen toko dipakai apa adanya). Pendekatan yang disengaja untuk periode lampau: status toko (aktif/nonaktif)
    dan `keep_until` dibaca keadaan kini (riwayatnya tidak disimpan). `sales_id` menyaring pemegang pada `t`."""
    from services.customer_activity import aktivitas_toko
    from services.customer_ownership import baris_pemilik_pada_banyak
    ents = list(entity_ids)
    t = tanggal_acuan(z, hari_ini)
    kini: Dict[str, Any] = {"entity_id": {"$in": ents}}
    if sales_id:
        kini["assigned_sales_id"] = sales_id
    pindahan = await _calon_pindahan(ents, t, sales_id)
    saring: Dict[str, Any] = {"status": {"$in": list(dorm.STATUS_DIHITUNG)}, "shared_walk_in": {"$ne": True},
                              **({"$or": [kini, {"id": {"$in": pindahan}}]} if pindahan else kini)}
    cari = _cari(q)
    if cari:
        saring = {"$and": [saring, cari]}
    batas: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []
    grup: List[Dict[str, Any]] = []

    async def _proses() -> None:
        ids = [c["id"] for c in grup]
        pemegang = await baris_pemilik_pada_banyak((cid, t) for cid in ids)
        akt = await aktivitas_toko(ids, gabungan=False)   # sama dengan `pelanggan_baru` (belanja pertama toko asal)
        sesudah = [cid for cid in ids if ((akt.get(cid) or {}).get("last_order_at") or "") > t]
        sampai_t = await _belanja_terakhir_sampai(sesudah, t)
        nilai = await _nilai_belanja(ids, ents, a, z)
        kasus = await _kasus_terbuka(ids)
        for c in grup:
            try:
                daftar = tanggal_buku(c["created_at"]) if c.get("created_at") else ""
            except ValueError:
                daftar = ""
            if daftar > t:
                continue   # belum terdaftar pada tanggal acuan
            b = pemegang.get((c["id"], t))
            if b is None or b.get("terbuka") or b.get("kind") == "kini":
                pt, pegang = c.get("entity_id") or "", c.get("assigned_sales_id") or ""
                nama_pegang, ct = c.get("assigned_sales_name") or "", c
            else:   # pemegang pada t sudah berganti sesudahnya → baris riwayat itu yang berlaku
                pt, pegang = b.get("entity_id") or c.get("entity_id") or "", b.get("sales_id") or ""
                nama_pegang = b.get("sales_name") or ""
                ct = {**c, "owner_since": b.get("valid_from") or c.get("created_at")}
            if pt not in ents or (sales_id and pegang != sales_id):
                continue
            if pt not in batas:
                batas[pt] = await dorm.batas_hari(pt, t)
            ak = akt.get(c["id"]) or {}
            terakhir = ak.get("last_order_at") or ""
            if terakhir > t:
                terakhir = sampai_t.get(c["id"], "")
            tanpa = dorm.tanpa_belanja(ct, terakhir, t, batas[pt])
            baru = bool(ak.get("first_order_at")) and a <= ak["first_order_at"] <= z
            out.append({"customer_id": c["id"], "name": c.get("name") or "", "code": c.get("code") or "",
                        "city": c.get("city") or "", "entity_id": pt, "entity_name": "", "sales_id": pegang,
                        "sales_name": nama_pegang, "last_order_at": terakhir,
                        "hari_tanpa_belanja": dorm.hari_tanpa_belanja(ct, terakhir, t), "batas": batas[pt],
                        "nilai_belanja_periode": nilai.get(c["id"], 0.0),
                        "status": _status(pegang, baru, c["id"] in nilai, tanpa),
                        "kasus_status": kasus.get(c["id"], ""), "_tanpa": tanpa, "_belanja": c["id"] in nilai})
        grup.clear()

    async for c in db.customers.find(saring, _PROYEKSI).sort("id", 1):
        grup.append(c)
        if len(grup) >= _BATCH:
            await _proses()
    if grup:
        await _proses()
    nama = await _nama_pt({r["entity_id"] for r in out})
    for r in out:
        r["entity_name"] = nama.get(r["entity_id"], "")
    return out


_PROYEKSI_ATRIBUSI = {"_id": 0, "id": 1, "customer_id": 1, "created_at": 1, "sales_attribution": 1, "sales_team": 1,
                      "sales_id": 1, "created_by": 1, "merged_from_customer_id": 1}


async def _belanja_per_sales(entity_ids: List[str], a: str, z: str) -> Dict[str, int]:
    """sales_id → banyaknya toko (aktif/diblokir, bukan walk-in) yang belanja di periode [a, z] di PT cakupan, menurut
    sales PESANAN (`atribusi_pesanan` → `sales_utama`, potret saat pesanan dibuat — sama dengan `pelanggan_baru`). Toko
    yang dibeli dua sales di periode dihitung untuk keduanya; pesanan tanpa sales tidak dihitung."""
    from services.atribusi_sales import atribusi_pesanan, sales_utama
    from services.customer_activity import saring_belanja
    awal, akhir = _batas_utc(a, z)
    orders = [o async for o in db.sales_orders.find(saring_belanja(
        {"entity_id": {"$in": entity_ids}, "created_at": {"$gte": awal, "$lt": akhir}}), _PROYEKSI_ATRIBUSI)]
    cids = sorted({o["customer_id"] for o in orders if o.get("customer_id")})
    dihitung: set = set()
    for i in range(0, len(cids), _BATCH):
        dihitung |= {c["id"] async for c in db.customers.find(
            {"id": {"$in": cids[i:i + _BATCH]}, "status": {"$in": list(dorm.STATUS_DIHITUNG)},
             "shared_walk_in": {"$ne": True}}, {"_id": 0, "id": 1})}
    orders = [o for o in orders if o.get("customer_id") in dihitung]
    atr = await atribusi_pesanan(orders)
    out: Dict[str, int] = {}
    for sid, _cid in {(sales_utama(atr.get(o["id"]) or []), o["customer_id"]) for o in orders}:
        if sid:
            out[sid] = out.get(sid, 0) + 1
    return out


async def daftar_toko(entity_ids: List[str], *, date_from: Optional[str] = None, date_to: Optional[str] = None,
                      sales_id: str = "", status: str = "", q: str = "", page: int = 1, page_size: int = 50,
                      hari_ini: Optional[str] = None) -> Dict[str, Any]:
    """Halaman toko laporan pergerakan (keadaan pada `min(akhir periode, hari ini)`, lihat `_baca_toko`); urutan bawaan =
    hari tanpa belanja menurun (lalu nama)."""
    if status and status not in STATUS_TOKO:
        raise ValueError(f"Status toko tidak dikenal: {status}")
    hari_ini = dorm.hari_ini_atau(hari_ini)
    a, z = periode(date_from, date_to, hari_ini)
    page, page_size = max(1, int(page)), max(1, min(int(page_size), 200))
    rows = [r for r in await _baca_toko(list(entity_ids), a, z, hari_ini, sales_id=sales_id, q=q)
            if not status or r["status"] == status]
    rows.sort(key=lambda r: (-r["hari_tanpa_belanja"], r["name"].lower(), r["customer_id"]))
    potong = [{k: v for k, v in r.items() if not k.startswith("_")}
              for r in rows[(page - 1) * page_size:page * page_size]]
    return envelope(potong, len(rows), page, page_size)


# ── Riwayat pindah ──────────────────────────────────────────────────────────────────────────────────────────────────
def _nama_sales(b: Dict[str, Any]) -> str:
    return (b.get("sales_name") or b["sales_id"]) if b.get("sales_id") else LEPAS


def _urut(b: Dict[str, Any]) -> Tuple[str, bool]:
    return (str(b.get("valid_from") or ""), bool(b.get("terbuka")))   # baris tertutup lebih dulu bila waktunya sama


async def _peralihan(entity_ids: List[str], a: str, z: str) -> List[Dict[str, Any]]:
    """Semua peralihan (sales atau PT berbeda dari baris sebelumnya) yang `valid_from`-nya ada di [a, z] dan menyentuh PT
    cakupan, urut waktu. Pelengkap tanpa penyaringan sales (pemanggil menyaring)."""
    from services.customer_ownership import COLL
    awal, akhir = _batas_utc(a, z)
    baru: Dict[str, List[Dict[str, Any]]] = {}
    async for b in db[COLL].find({"valid_from": {"$gte": awal, "$lt": akhir}}, {"_id": 0}).sort("valid_from", 1):
        baru.setdefault(b["customer_id"], []).append(b)
    cids = sorted(baru)
    hasil: List[Dict[str, Any]] = []
    toko: Dict[str, str] = {}
    for i in range(0, len(cids), _BATCH):
        potong = cids[i:i + _BATCH]
        urut: Dict[str, List[Dict[str, Any]]] = {}
        async for b in db[COLL].find({"customer_id": {"$in": potong}, "valid_from": {"$lt": akhir}}, {"_id": 0}):
            urut.setdefault(b["customer_id"], []).append(b)
        async for c in db.customers.find({"id": {"$in": potong}}, {"_id": 0, "id": 1, "name": 1}):
            toko[c["id"]] = c.get("name") or ""
        for cid in potong:
            rows = sorted(urut.get(cid, []), key=_urut)
            ada = {b["id"] for b in baru[cid]}
            for n, b in enumerate(rows):
                if b["id"] not in ada or n == 0:   # baris pertama toko bukan peralihan
                    continue
                p = rows[n - 1]
                if (p.get("sales_id") or "") == (b.get("sales_id") or "") and \
                        (p.get("entity_id") or "") == (b.get("entity_id") or ""):
                    continue
                if not {p.get("entity_id") or "", b.get("entity_id") or ""} & set(entity_ids):
                    continue
                hasil.append({"valid_from": b["valid_from"], "tanggal": tanggal_buku(b["valid_from"]),
                              "customer_id": cid, "name": toko.get(cid, ""),
                              "dari_sales_id": p.get("sales_id") or "", "ke_sales_id": b.get("sales_id") or "",
                              "dari_sales": _nama_sales(p), "ke_sales": _nama_sales(b),
                              "dari_pt_id": p.get("entity_id") or "", "ke_pt_id": b.get("entity_id") or "",
                              "kind": b.get("kind") or "", "reason": b.get("reason") or "",
                              "by_name": b.get("by_name") or ""})
    hasil.sort(key=lambda r: (r["valid_from"], r["name"], r["customer_id"]))
    nama = await _nama_pt({x for r in hasil for x in (r["dari_pt_id"], r["ke_pt_id"])})
    for r in hasil:
        r["dari_pt"] = nama.get(r["dari_pt_id"], r["dari_pt_id"])
        r["ke_pt"] = nama.get(r["ke_pt_id"], r["ke_pt_id"])
    return hasil


async def riwayat_pindah(entity_ids: List[str], *, date_from: Optional[str] = None, date_to: Optional[str] = None,
                         sales_id: str = "", page: int = 1, page_size: int = 50,
                         hari_ini: Optional[str] = None) -> Dict[str, Any]:
    """Halaman peralihan pemilik toko di periode; `sales_id` = peralihan yang melibatkan sales itu (asal atau tujuan)."""
    a, z = periode(date_from, date_to, hari_ini)
    page, page_size = max(1, int(page)), max(1, min(int(page_size), 200))
    rows = [r for r in await _peralihan(list(entity_ids), a, z)
            if not sales_id or sales_id in (r["dari_sales_id"], r["ke_sales_id"])]
    potong = [{k: v for k, v in r.items() if k != "valid_from"}
              for r in rows[(page - 1) * page_size:page * page_size]]
    return envelope(potong, len(rows), page, page_size)


# ── Ringkasan per sales ─────────────────────────────────────────────────────────────────────────────────────────────
async def ringkasan(entity_ids: List[str], *, date_from: Optional[str] = None, date_to: Optional[str] = None,
                    sales_id: str = "", hari_ini: Optional[str] = None) -> List[Dict[str, Any]]:
    """Satu baris per sales `{sales_id, sales_name, dipegang, belanja_periode, tanpa_belanja, baru, pindah_masuk,
    pindah_keluar}`, urut nama; baris `sales_id=""` "Lepas" hanya `dipegang` (toko aktif tanpa pemegang) — tidak ada
    bila `sales_id` disaring. `dipegang`/`tanpa_belanja` = pemegang pada `min(akhir periode, hari ini)`; `belanja_periode`
    = sales pesanan; `baru` = sales pesanan pertama; pindah = riwayat pemilik (lihat kepala modul)."""
    from services.customer_activity import pelanggan_baru
    hari_ini = dorm.hari_ini_atau(hari_ini)
    a, z = periode(date_from, date_to, hari_ini)
    ents = list(entity_ids)
    baris: Dict[str, Dict[str, Any]] = {}

    def _slot(sid: str, nama: str = "") -> Dict[str, Any]:
        r = baris.setdefault(sid, {"sales_id": sid, "sales_name": nama, "dipegang": 0, "belanja_periode": 0,
                                   "tanpa_belanja": 0, "baru": 0, "pindah_masuk": 0, "pindah_keluar": 0})
        r["sales_name"] = r["sales_name"] or nama
        return r

    for t in await _baca_toko(ents, a, z, hari_ini, sales_id=sales_id):
        r = _slot(t["sales_id"], t["sales_name"])
        r["dipegang"] += 1
        if t["sales_id"]:   # baris Lepas hanya mengisi `dipegang`
            r["tanpa_belanja"] += 1 if t["_tanpa"] else 0
    for sid, n in (await _belanja_per_sales(ents, a, z)).items():   # KP-2: milik sales pesanan, bukan pemegang kini
        if not sales_id or sid == sales_id:
            _slot(sid)["belanja_periode"] += n
    for pt in dict.fromkeys(ents):   # `pelanggan_baru` = satu PT; belanja pertama jatuh di tepat satu PT → tanpa ganda
        for sid, n in (await pelanggan_baru(pt, a, z)).items():
            if sid and (not sales_id or sid == sales_id):
                _slot(sid)["baru"] += n
    for p in await _peralihan(ents, a, z):
        dari, ke = p["dari_sales_id"], p["ke_sales_id"]
        if dari == ke:
            continue   # pindah PT dengan sales sama bukan pindah sales
        if dari and p["dari_pt_id"] in ents and (not sales_id or dari == sales_id):
            _slot(dari, p["dari_sales"])["pindah_keluar"] += 1
        if ke and p["ke_pt_id"] in ents and (not sales_id or ke == sales_id):
            _slot(ke, p["ke_sales"])["pindah_masuk"] += 1
    if sales_id:
        _slot(sales_id)
    else:
        _slot("", LEPAS)
    kosong = [s for s, r in baris.items() if s and not r["sales_name"]]
    if kosong:
        async for u in db.users.find({"id": {"$in": kosong}}, {"_id": 0, "id": 1, "name": 1}):
            baris[u["id"]]["sales_name"] = u.get("name") or ""
    for r in baris.values():
        r["sales_name"] = r["sales_name"] or r["sales_id"]
    return sorted(baris.values(), key=lambda r: (r["sales_id"] == "", r["sales_name"].lower(), r["sales_id"]))


# ── Pembaca Tanya KN ────────────────────────────────────────────────────────────────────────────────────────────────
async def toko_tanpa_belanja(entity_ids: List[str], *, hari_ini: Optional[str] = None, days: Optional[int] = None,
                             sales_id: str = "", customer_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Toko tanpa belanja untuk Tanya KN (`inactive_customers`, kartu tindak lanjut): `{customer_id, name, city,
    entity_id, sales_id, sales_name, last_order_at, hari, batas}`, hari terbanyak dahulu.

    * `days` kosong = batas PT (`customer_dormancy.tanpa_belanja`, termasuk penundaan `keep_until`); `days` diisi =
      ambang yang diminta pengguna (hari ≥ days).
    * Penyisiran otomatis hanya toko `active` bukan walk-in bersama (`blocked` tidak ditagih tindak lanjut);
      `customer_ids` eksplisit = toko itu semuanya dimuat tanpa ambang (status apa pun, selain digabung)."""
    from services.customer_activity import aktivitas_toko
    hari_ini = dorm.hari_ini_atau(hari_ini)
    saring: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids)}}
    if customer_ids:
        saring["id"] = {"$in": list(customer_ids)}   # diminta eksplisit: status apa pun tetap dimuat
    else:
        saring.update(status="active", shared_walk_in={"$ne": True})
    if sales_id:
        saring["assigned_sales_id"] = sales_id
    batas: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []
    grup: List[Dict[str, Any]] = []

    async def _proses() -> None:
        akt = await aktivitas_toko([c["id"] for c in grup])
        for c in grup:
            pt = c.get("entity_id") or ""
            if pt not in batas:
                batas[pt] = await dorm.batas_hari(pt, hari_ini)
            terakhir = (akt.get(c["id"]) or {}).get("last_order_at") or ""
            hari = dorm.hari_tanpa_belanja(c, terakhir, hari_ini)
            if customer_ids:
                masuk = True
            elif days:
                masuk = hari >= int(days)
            else:
                masuk = dorm.tanpa_belanja(c, terakhir, hari_ini, batas[pt])
            if masuk:
                out.append({"customer_id": c["id"], "name": c.get("name") or "", "city": c.get("city") or "",
                            "entity_id": pt, "sales_id": c.get("assigned_sales_id") or "",
                            "sales_name": c.get("assigned_sales_name") or "", "last_order_at": terakhir,
                            "hari": hari, "batas": int(days) if days else batas[pt]})
        grup.clear()

    async for c in db.customers.find(saring, _PROYEKSI).sort("id", 1):
        grup.append(c)
        if len(grup) >= _BATCH:
            await _proses()
    if grup:
        await _proses()
    out.sort(key=lambda r: (-r["hari"], r["name"].lower(), r["customer_id"]))
    return out
