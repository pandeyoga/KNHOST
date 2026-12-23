"""PLG-T6 — SATU definisi "belanja" dan turunan aktivitas toko (belanja pertama/terakhir, kirim terakhir).

Definisi belanja (spec §5.4), persis: status ∉ `customer_service.DEAD_STATUSES` (`cancelled`, `draft`, `expired`,
`rejected`), `order_type != "sample"`, `replacement_for_return` kosong (pesanan pengganti retur bukan belanja baru), dan
pelanggannya bukan `shared_walk_in`. Tanggal belanja = `book_date.tanggal_buku(created_at)` (WIB).

* `saring_belanja` / `adalah_belanja` — kueri Mongo dan padanan Python-nya (satu definisi, dua bentuk).
* `hitung_aktivitas(customer_id, entity_id)` — murni dari dokumen, satu pasangan (pelanggan, PT); dipakai
  `customer_balance_service.compute` sehingga tersimpan di `customer_balances` dan dijaga INV-BAL-01.
* `aktivitas_toko(customer_ids)` — tingkat toko lintas PT, dari baris tersimpan (tanpa hitung ulang).
* `pelanggan_baru(entity_id, date_from, date_to)` — PLG-T9 (KP-3): "pelanggan baru" = toko yang BELANJA PERTAMA-nya
  (tingkat toko) jatuh dalam rentang, per sales pesanan pertama itu (Capaian, KPI sales, bonus pelanggan baru).

PLG-T12 (ruling perbaikan 1, KP-2) — gabung pelanggan tidak mengubah hitungan pelanggan baru bulan lalu. Belanja PERTAMA
ditentukan per TOKO ASAL pesanan (`merged_from_customer_id` atau `customer_id`): `hitung_aktivitas` mengambil
`first_order_*` hanya dari pesanan yang dibuat untuk pelanggan itu (`last_*` tetap dari semua pesanannya); sumber gabung
membekukan belanja pertama asalnya saat gabung (`beku_gabung` → `customers.aktivitas_gabung`) dan tetap dihitung
`pelanggan_baru` walau berstatus `merged`. Toko yang belanja pertama asalnya terjadi SESUDAH ia menyerap toko lain yang
sudah pernah belanja bukan pelanggan baru (toko gabungannya sudah belanja). `aktivitas_toko` (tampilan) tetap menampilkan
belanja pertama tingkat toko gabungan (termasuk toko yang diserap).
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services.book_date import tanggal_buku

#: Isi kosong aktivitas pasangan (pelanggan `shared_walk_in`, atau belum ada belanja).
KOSONG = {"first_order_at": "", "first_order_id": "", "last_order_at": "", "last_order_id": "",
          "last_order_number": "", "last_shipped_at": ""}


def _mati() -> List[str]:
    from services.customer_service import DEAD_STATUSES
    return sorted(DEAD_STATUSES)


def saring_belanja(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kueri Mongo pesanan yang dihitung belanja. `replacement_for_return: None` cocok untuk kolom kosong maupun tak ada
    (pengganti retur diberi tautan dict SESUDAH `create_order`, lihat `return_replacement_service.create`)."""
    return {"status": {"$nin": _mati()}, "order_type": {"$ne": "sample"}, "replacement_for_return": None,
            **(extra or {})}


def adalah_belanja(order: Dict[str, Any]) -> bool:
    """Padanan Python `saring_belanja` untuk satu dokumen pesanan."""
    return (order.get("status") not in set(_mati()) and order.get("order_type") != "sample"
            and not order.get("replacement_for_return"))


def tanggal_belanja(order: Dict[str, Any]) -> str:
    return tanggal_buku(order["created_at"])


def _urut(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(orders, key=lambda o: (tanggal_belanja(o), str(o["created_at"]), o["id"]))


async def beku_gabung(customer_id: str) -> Dict[str, str]:
    """PLG-T12 — dibekukan pada sumber saat gabung: belanja pertama TOKO ASAL (pesanan yang dibuat untuknya, di mana pun
    sekarang) `first_order_at/_id`, `first_entity_id`, dan `toko_first_order_at` = belanja pertama tingkat toko termasuk
    toko yang dulu ia serap (dasar aturan "sudah pernah belanja" di `pelanggan_baru`)."""
    cus = await db.customers.find_one({"id": customer_id}, {"_id": 0, "shared_walk_in": 1, "merged_customers": 1}) or {}
    out = {"first_order_at": "", "first_order_id": "", "first_entity_id": "", "toko_first_order_at": ""}
    if cus.get("shared_walk_in"):
        return out
    baris = [o async for o in db.sales_orders.find(
        saring_belanja({"$or": [{"merged_from_customer_id": customer_id},
                                {"customer_id": customer_id, "merged_from_customer_id": {"$in": [None, ""]}}]}),
        {"_id": 0, "id": 1, "created_at": 1, "entity_id": 1}) if o.get("created_at")]
    if baris:
        awal = _urut(baris)[0]
        out.update(first_order_at=tanggal_belanja(awal), first_order_id=awal["id"],
                   first_entity_id=awal.get("entity_id") or "")
    toko = [out["first_order_at"]] + [(await _beku(x)).get("toko_first_order_at") or ""
                                      for x in await _serapan(cus)]
    out["toko_first_order_at"] = min([t for t in toko if t] or [""])
    return out


async def _serapan(cus: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dokumen toko yang pernah diserap `cus` (`merged_customers`), dengan waktu gabungnya (`_at`)."""
    at = {m.get("id"): m.get("at") or "" for m in cus.get("merged_customers") or [] if m.get("id")}
    if not at:
        return []
    return [{**x, "_at": at[x["id"]]} async for x in db.customers.find(
        {"id": {"$in": sorted(at)}}, {"_id": 0, "id": 1, "aktivitas_gabung": 1, "merged_customers": 1,
                                      "shared_walk_in": 1})]


async def _beku(x: Dict[str, Any]) -> Dict[str, str]:
    """Belanja pertama beku toko yang sudah digabung; gabung lama tanpa bekuan → dihitung dari dokumen (`beku_gabung`)."""
    return x.get("aktivitas_gabung") or await beku_gabung(x["id"])


async def _sudah_belanja_lewat_serapan(cus: Optional[Dict[str, Any]], created_at: Any) -> bool:
    """Belanja pertama asal `cus` terjadi SESUDAH `cus` menyerap toko yang sudah pernah belanja → bukan pelanggan baru."""
    from services.customer_ownership import _iso   # noqa: SLF001 — satu normalisasi waktu ISO UTC
    waktu = _iso(created_at) or ""
    for x in await _serapan(cus or {}):
        if (_iso(x["_at"]) or "") <= waktu and (await _beku(x)).get("toko_first_order_at"):
            return True
    return False


async def hitung_aktivitas(customer_id: str, entity_id: str) -> Dict[str, str]:
    """Aktivitas satu pasangan (pelanggan, PT): tanggal `YYYY-MM-DD` WIB; kosong = `""`. `last_shipped_at` = tanggal buku
    surat jalan terakhir milik pesanan BELANJA pasangan itu (lewat `order_id`; surat jalan retur ber-`order_id` kosong)."""
    cus = await db.customers.find_one({"id": customer_id}, {"_id": 0, "shared_walk_in": 1}) or {}
    if cus.get("shared_walk_in"):
        return dict(KOSONG)
    baris = [o async for o in db.sales_orders.find(
        saring_belanja({"customer_id": customer_id, "entity_id": entity_id}),
        {"_id": 0, "id": 1, "number": 1, "created_at": 1, "merged_from_customer_id": 1}) if o.get("created_at")]
    if not baris:
        return dict(KOSONG)
    urut = _urut(baris)
    akhir = urut[-1]
    # PLG-T12 — belanja pertama per toko ASAL: pesanan yang pindah karena gabung tetap milik toko asalnya
    asal = [o for o in urut if (o.get("merged_from_customer_id") or customer_id) == customer_id]
    awal = asal[0] if asal else {"id": "", "created_at": ""}
    from services import report_basis as rb
    ids = [o["id"] for o in baris]
    kirim = ""
    for i in range(0, len(ids), rb.KELOMPOK):
        async for s in db.shipments.find({"order_id": {"$in": ids[i:i + rb.KELOMPOK]}}, {"_id": 0, "created_at": 1}) \
                .sort("created_at", -1).limit(1):
            if s.get("created_at"):
                kirim = max(kirim, tanggal_buku(s["created_at"]))
    return {"first_order_at": tanggal_belanja(awal) if awal["id"] else "", "first_order_id": awal["id"],
            "last_order_at": tanggal_belanja(akhir), "last_order_id": akhir["id"],
            "last_order_number": akhir.get("number") or "", "last_shipped_at": kirim}


async def segarkan_pesanan(order_id: str) -> None:
    """Segarkan saldo/aktivitas pasangan pesanan itu (kait tambahan: tautan pengganti retur, surat jalan terbit).
    Tidak pernah melempar."""
    try:
        o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "customer_id": 1, "entity_id": 1})
        if o and o.get("customer_id") and o.get("entity_id"):
            from services import customer_balance_service as _cbs
            await _cbs.refresh_safe(o["customer_id"], o["entity_id"])
    except Exception:  # noqa: BLE001
        pass


async def aktivitas_toko(customer_ids: Iterable[str], *, gabungan: bool = True) -> Dict[str, Dict[str, str]]:
    """Aktivitas tingkat toko (lintas PT) dari baris `customer_balances` tersimpan, TANPA hitung ulang: belanja pertama =
    terkecil, terakhir dan kirim terakhir = terbesar. Pelanggan tanpa baris/aktivitas → semua `""`. PLG-T12 — baris
    menyimpan belanja pertama per toko ASAL; `gabungan` (bawaan, untuk tampilan) menurunkannya ke belanja pertama toko
    yang pernah diserap bila lebih awal (bekuan `aktivitas_gabung`); `pelanggan_baru` memakai `gabungan=False`."""
    from services.customer_balance_service import COLL
    ids = [c for c in dict.fromkeys(customer_ids) if c]
    out: Dict[str, Dict[str, str]] = {c: {"first_order_at": "", "first_order_id": "", "first_entity_id": "",
                                          "last_order_at": "", "last_order_id": "", "last_order_number": "",
                                          "last_entity_id": "", "last_shipped_at": ""} for c in ids}
    if not ids:
        return out
    async for r in db[COLL].find({"customer_id": {"$in": ids}}, {"_id": 0}):
        o = out[r["customer_id"]]
        f, l = r.get("first_order_at") or "", r.get("last_order_at") or ""
        if f and (not o["first_order_at"] or f < o["first_order_at"]):
            o.update(first_order_at=f, first_order_id=r.get("first_order_id") or "", first_entity_id=r["entity_id"])
        if l and (not o["last_order_at"] or l > o["last_order_at"]):
            o.update(last_order_at=l, last_order_id=r.get("last_order_id") or "",
                     last_order_number=r.get("last_order_number") or "", last_entity_id=r["entity_id"])
        k = r.get("last_shipped_at") or ""
        if k > o["last_shipped_at"]:
            o["last_shipped_at"] = k
    if gabungan:
        async for c in db.customers.find({"id": {"$in": ids}, "merged_customers.0": {"$exists": True}},
                                         {"_id": 0, "id": 1, "merged_customers": 1}):
            o = out[c["id"]]
            for x in await _serapan(c):
                b = await _beku(x)
                if b.get("first_order_at") and (not o["first_order_at"] or b["first_order_at"] < o["first_order_at"]):
                    o.update(first_order_at=b["first_order_at"], first_order_id=b.get("first_order_id") or "",
                             first_entity_id=b.get("first_entity_id") or "")
    return out


async def _toko_dan_serapan(customer_id: str) -> List[str]:
    """`customer_id` + semua toko yang (berantai) digabung ke dalamnya."""
    out, baru = [customer_id], [customer_id]
    while baru and len(out) < 1000:
        baru = [c["id"] async for c in db.customers.find({"merged_into": {"$in": baru}}, {"_id": 0, "id": 1})
                if c["id"] not in out]
        out += baru
    return out


_KELOMPOK = 1000
#: Kolom pesanan pertama untuk atribusi (potret / rantai bertanggal, `atribusi_sales.atribusi_pesanan`).
_PROYEKSI_ATRIBUSI = {"_id": 0, "id": 1, "customer_id": 1, "created_at": 1, "sales_attribution": 1, "sales_team": 1,
                      "sales_id": 1, "created_by": 1, "merged_from_customer_id": 1}   # PLG-T12 — toko asal gabung


async def pelanggan_baru(entity_id: Optional[str], date_from: str, date_to: str, *,
                         customer_id: str = "") -> Dict[str, int]:
    """PLG-T9 (KP-3) — `sales_id` → banyaknya pelanggan baru: toko yang belanja pertamanya TINGKAT TOKO (lintas PT,
    `aktivitas_toko`) bertanggal dalam [`date_from`, `date_to`] (WIB, `YYYY-MM-DD`) DAN terjadi di PT `entity_id`
    (kosong/"all" = PT mana pun). Toko yang sekadar dibuat, atau sudah belanja sebelum rentang (di PT mana pun), tidak
    dihitung; toko `merged` tidak dihitung.

    Satu toko = 1, BULAT, untuk `sales_utama(atribusi pesanan pertama)` (potret, atau rantai dengan pemilik toko pada
    tanggal pesanan) — tidak dibagi porsi, supaya KPI tetap bilangan bulat dan `bonus_new_customer × new_customers`
    bermakna. Pindah sales sesudahnya tidak memindahkan hitungan (pesanan pertama tidak berubah). Sumber = baris
    `customer_balances` tersimpan (dijaga INV-BAL-01). `customer_id` = saring satu toko (Capaian; termasuk toko yang
    digabung ke dalamnya).

    PLG-T12 (KP-2) — belanja pertama per TOKO ASAL (lihat kepala modul): toko yang sudah digabung tetap dihitung dari
    bekuan `aktivitas_gabung`; toko yang belanja pertama asalnya terjadi sesudah ia menyerap toko yang sudah pernah
    belanja tidak dihitung."""
    from services.atribusi_sales import atribusi_pesanan, sales_utama
    from services.customer_balance_service import COLL
    if not date_from or not date_to or date_from > date_to:
        return {}
    satu_pt = bool(entity_id) and entity_id != "all"
    saring_toko = await _toko_dan_serapan(customer_id) if customer_id else None
    q: Dict[str, Any] = {"first_order_at": {"$gte": date_from, "$lte": date_to}}
    if satu_pt:
        q["entity_id"] = entity_id
    if saring_toko:
        q["customer_id"] = {"$in": saring_toko}
    calon = sorted({r["customer_id"] async for r in db[COLL].find(q, {"_id": 0, "customer_id": 1})
                    if r.get("customer_id")})
    hidup: List[str] = []
    for i in range(0, len(calon), _KELOMPOK):
        hidup += [c["id"] async for c in db.customers.find(
            {"id": {"$in": calon[i:i + _KELOMPOK]}, "status": {"$ne": "merged"}}, {"_id": 0, "id": 1})]
    pertama = {cid: a["first_order_id"] for cid, a in (await aktivitas_toko(hidup, gabungan=False)).items()
               if a["first_order_id"] and date_from <= a["first_order_at"] <= date_to
               and (not satu_pt or a["first_entity_id"] == entity_id)}
    qb: Dict[str, Any] = {"status": "merged", "aktivitas_gabung.first_order_at": {"$gte": date_from, "$lte": date_to}}
    if satu_pt:
        qb["aktivitas_gabung.first_entity_id"] = entity_id
    if saring_toko:
        qb["id"] = {"$in": saring_toko}
    async for c in db.customers.find(qb, {"_id": 0, "id": 1, "aktivitas_gabung": 1}):   # toko yang sudah digabung
        if (c.get("aktivitas_gabung") or {}).get("first_order_id"):
            pertama[c["id"]] = c["aktivitas_gabung"]["first_order_id"]
    ids = sorted(set(pertama.values()))
    by_id: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(ids), _KELOMPOK):
        by_id.update({o["id"]: o async for o in db.sales_orders.find({"id": {"$in": ids[i:i + _KELOMPOK]}},
                                                                     _PROYEKSI_ATRIBUSI)})
    toko = {c["id"]: c async for c in db.customers.find(
        {"id": {"$in": sorted(pertama)}, "merged_customers.0": {"$exists": True}}, {"_id": 0, "id": 1,
                                                                                    "merged_customers": 1})}
    orders: List[Dict[str, Any]] = []
    for cid, oid in sorted(pertama.items()):
        o = by_id.get(oid)
        if o and not await _sudah_belanja_lewat_serapan(toko.get(cid), o.get("created_at")):
            orders.append(o)
    atr = await atribusi_pesanan(orders)
    out: Dict[str, int] = {}
    for o in orders:
        sid = sales_utama(atr[o["id"]])
        out[sid] = out.get(sid, 0) + 1
    return out


def rentang_periode(period: Optional[str]) -> Tuple[str, str]:
    """Periode KPI sales (`YYYY-MM`, `YYYY-Qn`, `YYYY`; kosong = seluruh waktu) → (awal, akhir) tanggal WIB kalender,
    sama dengan `sales_force_service._in_period`. Tidak dikenali → `("", "")` (tidak ada yang cocok)."""
    if not period:
        return "0000-01-01", "9999-12-31"
    p = str(period).strip().upper()
    try:
        if "-Q" in p:
            th, kw = p.split("-Q")
            y, q = int(th), int(kw)
            if not 1 <= q <= 4:
                return "", ""
            m0, m1 = (q - 1) * 3 + 1, q * 3
        elif len(p) == 4:
            y, m0, m1 = int(p), 1, 12
        else:
            y, m0 = int(p[:4]), int(p[5:7])
            m1 = m0
        date(y, m0, 1)
        return f"{y:04d}-{m0:02d}-01", f"{y:04d}-{m1:02d}-{monthrange(y, m1)[1]:02d}"
    except (TypeError, ValueError):
        return "", ""
