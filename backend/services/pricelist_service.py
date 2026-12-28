"""F1a — Pricelist per-entitas (harga jual per-PT) dengan histori & tanggal efektif.

Model SILO multi-entity (F0): tiap entitas (PT/CV) boleh menetapkan harga jual
sendiri per produk. Bila entitas BELUM punya harga aktif untuk produk → fallback
ke harga global `products.price` (keputusan owner F1a-2a).

Koleksi: `entity_prices` (prefix `epr_`) — SCOPED via entity_id.
  {id, entity_id, product_id, sku, product_name, sell_price (per base unit),
   currency, valid_from (iso), valid_until (iso|""), is_listed, status (active|inactive),
   note, created_by, created_at, updated_at}

Resolusi (`resolve_sell_price`): di antara record aktif (status active, is_listed,
valid_from <= as_of, valid_until kosong / >= as_of) → `harga_masa.pilih`: hari mulai terbaru, lalu yang ditetapkan paling akhir.

PP-08 (A13) — SATU-SATUNYA PINTU mengganti harga jual barang yang sudah ada, untuk satu PT (`create_price`) atau semuanya sekaligus
(`tetapkan_semua`, ikut menulis harga umum lewat `_tulis_harga_umum`). Kartu barang hanya mengisi harga saat barangnya lahir.
"""
import csv
import io
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, rupiah, safe_doc
from services import harga_masa, simpan_usang
from services.baca_tanggal import batas_berlaku
from services.harga_masa import belum_mulai, sudah_berakhir   # noqa: F401 — dipakai juga pemanggil modul ini

PREFIX = "epr"


def _norm_dt(value: Optional[str], end_of_day: bool = False) -> str:
    """Isian masa berlaku → batas hari (`baca_tanggal.batas_berlaku`). Kosong → ''; tidak terbaca → `ValueError`."""
    return batas_berlaku(value, akhir_hari=end_of_day, nama="Tanggal berlaku sampai" if end_of_day else "Tanggal berlaku dari")


def effective_status(r: Dict[str, Any], now: Optional[str] = None) -> str:
    now = now or now_iso()
    if r.get("status") == "inactive":
        return "inactive"
    vf = r.get("valid_from") or ""
    vu = r.get("valid_until") or ""
    if belum_mulai(vf, now):
        return "scheduled"
    if sudah_berakhir(vu, now):
        return "expired"
    return "current"


def decorate(r: Dict[str, Any]) -> Dict[str, Any]:
    if not r:
        return r
    st = effective_status(r)
    r["effective_status"] = st
    r["is_current"] = st == "current"
    return r


def _active_candidates(records: List[Dict[str, Any]], as_of: str) -> List[Dict[str, Any]]:
    out = []
    for r in records:
        if r.get("status") == "inactive" or not r.get("is_listed", True):
            continue
        vf = r.get("valid_from") or ""
        vu = r.get("valid_until") or ""
        if belum_mulai(vf, as_of) or sudah_berakhir(vu, as_of):
            continue
        out.append(r)
    return out


pick_best = harga_masa.pilih   # SATU definisi "harga mana yang dipakai" untuk seluruh sistem


async def resolve_sell_price(entity_id: Optional[str], product_id: str,
                             product: Optional[Dict[str, Any]] = None,
                             as_of: Optional[str] = None) -> Dict[str, Any]:
    """Harga jual efektif (per base unit) untuk (entity, product). Fallback global."""
    as_of = as_of or now_iso()
    fallback = float((product or {}).get("price", 0) or 0)
    if not entity_id or entity_id == "all":
        return {"price": fallback, "source": "global", "record_id": None}
    recs = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"}, {"_id": 0}).to_list(300)
    cand = _active_candidates(recs, as_of)
    if not cand:   # VP-3 — harga dibaca per warna: belum diisi khusus untuk versi ini → ikut versi lainnya
        return (await resolve_many(entity_id, [product_id], {product_id: product or {}}, as_of))[product_id]
    best = pick_best(cand)
    return {"price": round(float(best["sell_price"]), 2), "source": "entity",
            "record_id": best["id"], "valid_until": best.get("valid_until", "")}


async def _ikut_versi_lain(kosong: List[str], ambil: Any, as_of: str) -> Dict[str, Dict[str, Any]]:
    """VP-3 — SATU aturan harga per warna (harga PT, harga pelanggan, dan harga khusus): barang yang harganya belum diisi sendiri memakai catatan
    versi lain dari warna dan mutu yang sama, mulai dari versi bernomor terkecil. `ambil(ids)` = pembaca catatannya. Tidak ada versi lain → {}."""
    from services.versi_warna import versi_lain
    lain = await versi_lain(kosong)
    if not lain:
        return {}
    per: Dict[str, List[Dict[str, Any]]] = {}
    for r in _active_candidates(await ambil(sorted({x for xs in lain.values() for x in xs})), as_of):
        per.setdefault(r["product_id"], []).append(r)
    return {pid: pick_best(per[asal]) for pid, xs in lain.items() if (asal := next((x for x in xs if x in per), None))}


async def resolve_many(entity_id: Optional[str], product_ids: List[str],
                       products_map: Optional[Dict[str, Any]] = None,
                       as_of: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Batch resolve harga jual efektif untuk banyak produk (1 query)."""
    as_of = as_of or now_iso()
    products_map = products_map or {}
    ids = list(dict.fromkeys(product_ids))
    base = {pid: float((products_map.get(pid) or {}).get("price", 0) or 0) for pid in ids}
    if not entity_id or entity_id == "all":
        return {pid: {"price": base.get(pid, 0.0), "source": "global", "record_id": None} for pid in ids}
    recs = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": {"$in": ids}, "status": "active"}, {"_id": 0}).to_list(None)
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    for r in _active_candidates(recs, as_of):
        by_pid.setdefault(r["product_id"], []).append(r)
    ikut = await _ikut_versi_lain([pid for pid in ids if pid not in by_pid], lambda lain: db.entity_prices.find(
        {"entity_id": entity_id, "product_id": {"$in": lain}, "status": "active"}, {"_id": 0}).to_list(None), as_of)
    out: Dict[str, Dict[str, Any]] = {}
    for pid in ids:
        cand = by_pid.get(pid)
        if cand:
            best = pick_best(cand)
            out[pid] = {"price": round(float(best["sell_price"]), 2), "source": "entity", "record_id": best["id"]}
        elif pid in ikut:
            out[pid] = {"price": round(float(ikut[pid]["sell_price"]), 2), "source": "entity", "record_id": ikut[pid]["id"], "ikut_barang": ikut[pid]["product_id"]}
        else:
            out[pid] = {"price": base.get(pid, 0.0), "source": "global", "record_id": None}
    return out


PESAN_KARTU = "Harga jual barang yang sudah ada diganti di Harga per PT, untuk satu PT atau semua PT sekaligus. Isian lain di sini tetap bisa disimpan."


def tolak_ganti_harga(ada: Dict[str, Any], isian: Dict[str, Any]) -> None:
    """A13 (pemilik) — kartu barang, Data SKU, dan impor barang hanya mengisi harga saat barangnya lahir."""
    from core_utils import parse_decimal
    if "price" not in isian:
        return
    try:
        baru = float(parse_decimal(isian["price"]) or 0)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"price: {exc}") from exc
    if abs(baru - float(ada.get("price") or 0)) >= 0.005:
        raise HTTPException(status_code=409, detail={"code": "HARGA_LEWAT_DAFTAR", "message": PESAN_KARTU, "product_id": ada.get("id")})


def _kunci(product_id: str, aksi: str):
    """Satu giliran per BARANG, di PT mana pun: "Semua PT" dan harga satu PT tidak saling menyelip."""
    from services.kunci_pesanan import kunci_pesanan
    return kunci_pesanan(f"harga-pt:{product_id}", aksi, sebutan="Harga barang ini")


async def _catatan_aktif(eid: str, product_id: str) -> List[Dict[str, Any]]:
    return await db.entity_prices.find({"entity_id": eid, "product_id": product_id, "status": "active"}, {"_id": 0}).to_list(None)


def penanda(rows: List[Dict[str, Any]]) -> str:
    """Penanda keadaan harga satu barang di satu PT: catatan yang ditetapkan paling akhir ("" = belum ada). Harga terjadwal ikut terbaca, jadi
    dua orang yang menjadwalkan tanggal yang sama juga ketahuan."""
    akhir = max(rows, key=lambda r: (harga_masa.ditetapkan(r), r.get("id") or ""), default=None)
    return (akhir or {}).get("id") or ""


async def _periksa_dilihat(entity_ids: List[str], product_id: str, dilihat: Optional[Dict[str, Any]], di: str, isian: Tuple[float, str, str]) -> None:
    """Harga yang tampil saat layarnya dibuka sudah diganti orang lain → 409 yang menyebut PT, pengganti, dan harganya. `di` = PT yang harganya
    diisi di layar (`sell_price`); `penanda` = {PT: penanda} semua PT yang tampil. PT yang harganya sudah sama dengan isiannya bukan bentrok, supaya
    simpanan yang terputus bisa diulang."""
    if dilihat is None:
        return
    lihat = dilihat.get("penanda") if isinstance(dilihat.get("penanda"), dict) else {}
    catatan = {e: await _catatan_aktif(e, product_id) for e in entity_ids if e in lihat or e == di}
    kini = {e: pick_best(_active_candidates(rows, now_iso())) for e, rows in catatan.items()}
    beda = {e: rows for e, rows in catatan.items() if e in lihat and penanda(rows) != lihat[e] and not _sudah_begitu(rows, *isian)}
    if not beda:
        if di in catatan and not _sudah_begitu(catatan[di], *isian):
            simpan_usang.periksa_berlaku(kini[di], dilihat)
        return
    from services.book_date import tanggal_panjang
    nama = {e["id"]: e.get("short_name") or e.get("legal_name") or e["id"] async for e in db.business_entities.find(
        {"id": {"$in": list(beda)}}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})}
    usang, terkini = [], {"penanda": {**lihat, **{e: penanda(rows) for e, rows in beda.items()}}}
    for e, rows in beda.items():
        akhir = next((r for r in rows if r["id"] == penanda(rows)), {})
        jadwal = f" mulai {tanggal_panjang(harga_masa.hari_buku(akhir['valid_from']))}" if akhir and belum_mulai(akhir.get("valid_from") or "", now_iso()) else ""
        usang.append({"field": f"harga_{e}", "label": f"Harga {nama.get(e, e)}{jadwal}", **simpan_usang.siapa(None, akhir.get("created_by"), akhir.get("created_at"))})
        terkini[f"harga_{e}"] = akhir.get("sell_price")
    if di in beda:
        terkini["sell_price"] = (kini.get(di) or {}).get("sell_price")
    raise simpan_usang.galat_usang(usang, terkini)


async def create_price(data: Dict[str, Any], entity_id: str, actor_name: str, *, dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`dilihat` = harga PT yang tampil saat layarnya dibuka (P1-C): sudah diganti orang lain → 409. Satu penetap per barang."""
    eid, pid = (data.get("entity_id") or "").strip() or entity_id, data.get("product_id") or ""
    async with _kunci(pid, "menetapkan harga"):
        await _periksa_dilihat([eid], pid, dilihat, eid, _harga_masuk(data) if dilihat is not None else (0, "", ""))
        baru = await _tetapkan(data, eid, actor_name)
        return {**baru, "sesudah": await sesudah_berakhir(eid, await _barang(pid), baru["valid_from"], baru["valid_until"])} if baru["valid_until"] else baru


async def _barang(product_id: Any) -> Dict[str, Any]:
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise ValueError("Produk tidak ditemukan")
    return product


def _harga_masuk(data: Dict[str, Any]) -> Tuple[float, str, str]:
    """(harga, mulai, sampai) yang sudah sah; selain itu `ValueError` berkalimat."""
    price = round(float(data.get("sell_price") or 0), 2)
    if price <= 0:
        raise ValueError("Harga jual harus lebih dari 0")
    vfrom = _norm_dt(data.get("valid_from")) or now_iso()
    vuntil = _norm_dt(data.get("valid_until"), end_of_day=True)
    if sudah_berakhir(vuntil, vfrom):   # G2-D — isian tanggal = hari WIB
        raise ValueError("Tanggal berakhir tidak boleh sebelum tanggal mulai")
    return price, vfrom, vuntil


async def _tetapkan(data: Dict[str, Any], eid: str, actor_name: str) -> Dict[str, Any]:
    from services.price_guard_service import alasan_di_bawah_modal
    product = await _barang(data.get("product_id"))
    price, vfrom, vuntil = _harga_masuk(data)
    alasan = await alasan_di_bawah_modal(price, eid, product, data.get("alasan"))   # C16 — di bawah harga pokok: wajib beralasan
    doc = {
        "id": new_id(PREFIX), "entity_id": eid, "product_id": product["id"],
        "sku": product.get("sku", ""), "product_name": product.get("name", ""),
        "sell_price": price, "currency": "IDR",
        "valid_from": vfrom, "valid_until": vuntil,
        "is_listed": bool(data.get("is_listed", True)), "status": "active",
        "note": (data.get("note") or "").strip(),
        **({"alasan_di_bawah_modal": alasan} if alasan else {}),
        **({"impor_id": data["impor_id"]} if data.get("impor_id") else {}),
        "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
    }
    ada = await db.entity_prices.find(
        {"entity_id": eid, "product_id": product["id"], "status": "active"}, {"_id": 0}).to_list(None)
    await db.entity_prices.insert_one(dict(doc))
    await harga_masa.tutup_yang_lama("entity_prices", ada, doc)   # sesudah harga barunya ada: tidak ada saat tanpa harga
    await _lepas_tanda_harga(product)
    return decorate(safe_doc(doc))


# ─── Semua PT sekaligus (A13) ─────────────────────────────────────────────────
async def pt_aktif() -> List[str]:
    from services.entity_context_service import all_active_entity_ids
    return sorted(await all_active_entity_ids())


async def sesudah_berakhir(eid: str, product: Dict[str, Any], mulai: str, sampai: str) -> Dict[str, Any]:
    """Harga yang dipakai SESUDAH harga bertanggal akhir ini habis: harga terjadwal berikutnya, selain itu harga umum. Harga PT sebelumnya ditutup
    pada hari mulainya, jadi tidak hidup lagi sendiri (kelakuan lama, sengaja tidak diubah). → {price, source, mulai}."""
    from datetime import date, timedelta
    besok = (date.fromisoformat(harga_masa.hari_buku(sampai)) + timedelta(days=1)).isoformat()
    nanti = [r for r in await _catatan_aktif(eid, product["id"]) if harga_masa.hari_buku(r.get("valid_from") or "") > harga_masa.hari_buku(mulai)]
    h = pick_best(_active_candidates(nanti, f"{besok}T05:00:00+00:00"))
    return {"price": round(float((h or {}).get("sell_price") or product.get("price") or 0), 2), "source": "entity" if h else "global", "mulai": besok}


async def harga_tiap_pt(product_id: str, entity_ids: List[str], mulai: str = "", sampai: str = "") -> Dict[str, Any]:
    """Harga umum satu barang dan harga yang dipakai di tiap PT: ditampilkan sebelum harganya diganti, supaya terlihat PT mana yang punya
    harga sendiri. `penanda` dikirim balik saat menyimpan. `mulai` dan `sampai` diisi = tiap PT juga menyebut harga sesudah tanggal akhir itu."""
    batas = _norm_dt(sampai, end_of_day=True) if sampai else ""
    dari = (_norm_dt(mulai) if mulai else "") or now_iso()
    p = await _barang(product_id)
    aktif = [e for e in await pt_aktif() if e in entity_ids]
    nama = {e["id"]: e.get("short_name") or e.get("legal_name") or e["id"] async for e in db.business_entities.find(
        {"id": {"$in": aktif}}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})}
    out = []
    for eid in aktif:
        h = await resolve_sell_price(eid, product_id, p)
        out.append({"entity_id": eid, "name": nama.get(eid, eid), "price": h["price"], "source": h["source"], "penanda": penanda(await _catatan_aktif(eid, product_id)),
                    **({"sesudah": await sesudah_berakhir(eid, p, dari, batas)} if batas else {})})
    return {"product_id": product_id, "sku": p.get("sku", ""), "product_name": p.get("name", ""), "base_unit": p.get("base_unit") or "",
            "global_price": round(float(p.get("price") or 0), 2), "pt": out}


#: Pesanan yang sudah selesai atau tidak jadi: harganya tidak perlu diingatkan lagi saat harga barangnya diganti.
SELESAI = ("cancelled", "expired", "rejected", "done", "delivered", "shipped")


async def pesanan_berjalan(product_id: str, entity_ids: List[str], batas: int = 20) -> Dict[str, Any]:
    """PP-09 (A13) — pesanan yang masih berjalan dan memuat barang ini, HANYA DIBACA. Mengganti harga barang tidak mengubah harga yang sudah
    disepakati di pesanan; yang memang harus ikut berubah diajukan lewat Ubah pesanan di pesanannya. Dulu Koreksi Harga menimpanya dari sini."""
    q = {"items.product_id": product_id, "entity_id": {"$in": entity_ids}, "status": {"$nin": list(SELESAI)}}
    rows = await db.sales_orders.find(q, {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "entity_id": 1, "status": 1, "created_at": 1,
                                          "items.product_id": 1, "items.price": 1, "items.unit": 1}).sort([("created_at", -1), ("id", 1)]).to_list(batas)   # daftar: pengingat di layar; jumlah semuanya ada di `total`
    items = [{**{k: o.get(k, "") for k in ("id", "number", "customer_name", "entity_id", "status", "created_at")},
              "price": it.get("price"), "unit": it.get("unit") or ""} for o in rows
             if (it := next((i for i in o.get("items") or [] if i.get("product_id") == product_id), None))]
    return {"items": items, "total": await db.sales_orders.count_documents(q)}


async def tetapkan_semua(data: Dict[str, Any], entity_ids: List[str], actor_name: str, *,
                         dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu harga untuk SEMUA PT di `entity_ids`: tiap PT mendapat harganya sendiri dengan masa berlaku yang sama. Bila itu semua PT yang aktif
    dan harganya mulai hari ini (atau sebelumnya) tanpa batas akhir, harga umumnya ikut diganti, jadi PT yang lahir kemudian memakai angka yang
    sama. Diulang sesudah terputus: PT yang harganya sudah sama dilewati. `dilihat` = harga dan penanda semua PT yang tampil di layar: satu saja sudah
    diganti orang lain → 409 sebelum ada yang tertulis. Semua PT ditulis dalam satu giliran, jadi hasilnya tidak pernah campuran dua orang."""
    from services.price_guard_service import alasan_di_bawah_modal
    product = await _barang(data.get("product_id"))
    price, vfrom, vuntil = _harga_masuk(data)
    for eid in entity_ids:   # diperiksa di semua PT dulu: tidak ada yang tertulis separuh karena alasan yang belum diisi
        await alasan_di_bawah_modal(price, eid, product, data.get("alasan"))
    berubah, tetap = [], []
    async with _kunci(product["id"], "menetapkan harga semua PT"):
        await _periksa_dilihat(entity_ids, product["id"], dilihat, data.get("entity_id") or "", (price, vfrom, vuntil))
        for eid in entity_ids:
            if _sudah_begitu(await _catatan_aktif(eid, product["id"]), price, vfrom, vuntil):
                tetap.append(eid)
                continue
            berubah.append(await _tetapkan(data, eid, actor_name))
        semua = set(await pt_aktif()) <= set(entity_ids)
        umum = semua and not vuntil and not belum_mulai(vfrom, now_iso())
        if umum:
            await _tulis_harga_umum(product, price)
    return {"product_id": product["id"], "product_name": product.get("name", ""), "sell_price": price, "valid_from": vfrom, "berubah": berubah,
            "tetap": tetap, "harga_umum_berubah": umum, "harga_umum_lama": round(float(product.get("price") or 0), 2)}


def _sudah_begitu(rows: List[Dict[str, Any]], price: float, vfrom: str, vuntil: str) -> bool:
    """Harga yang diminta sudah berlaku (atau sudah terjadwal pada hari yang sama) sampai batas akhir yang sama."""
    now = now_iso()
    kini = pick_best(_active_candidates(rows, now))
    calon = [r for r in rows if harga_masa.hari_buku(r.get("valid_from") or "") == harga_masa.hari_buku(vfrom)] if belum_mulai(vfrom, now) else [kini] if kini else []
    return any(abs(float(r.get("sell_price") or 0) - price) < 0.005 and (r.get("valid_until") or "")[:10] == vuntil[:10] and r.get("is_listed", True)
               for r in calon)


async def _tulis_harga_umum(product: Dict[str, Any], price: float) -> None:
    """Harga umum barang yang SUDAH ADA hanya ditulis dari sini (barang baru: `product_variant_service.save_product`)."""
    await db.products.update_one({"id": product["id"]}, {"$set": {"price": price, "updated_at": now_iso()}})
    await _lepas_tanda_harga({**product, "price": price}, umum=True)


async def _lepas_tanda_harga(product: Dict[str, Any], *, umum: bool = False) -> None:
    """G1-I (X1-18), PG-082 — harga sudah ditetapkan → alasan "harga jual belum ada" dilepas. Alasan "menunggu harga" varian grade dilepas begitu
    harga umum diganti atau SEMUA PT aktif punya harganya; sebelum itu varian ini hanya bisa dipesan di PT yang sudah mengisi harganya
    (`rnd_gate.assert_orderable`). Alasan lain tetap."""
    from domain_registry import ALASAN_HARGA_KOSONG
    from services.rnd_gate import HARGA_GRADE_PENANDA
    alasan = list(product.get("needs_review_reasons") or [])
    if ALASAN_HARGA_KOSONG not in alasan and not any(HARGA_GRADE_PENANDA in str(x) for x in alasan):
        return
    if not umum:
        punya = set(await db.entity_prices.distinct("entity_id", {"product_id": product["id"], "status": "active"}))
        umum = set(await pt_aktif()) <= punya
    sisa = [x for x in alasan if x != ALASAN_HARGA_KOSONG and not (umum and HARGA_GRADE_PENANDA in str(x))]
    if sisa != alasan:
        await db.products.update_one({"id": product["id"]}, {"$set": {"needs_review_reasons": sisa, "needs_review": bool(sisa), "updated_at": now_iso()}})


async def deactivate_price(price_id: str) -> Dict[str, Any]:
    """Harga yang salah dimatikan → harga yang ditutupnya berlaku lagi (PG-771, PG-747). `berikutnya` = harga yang dipakai sesudahnya."""
    rec = await db.entity_prices.find_one({"id": price_id}, {"_id": 0})
    if not rec:
        raise ValueError("Harga tidak ditemukan")
    async with _kunci(rec["product_id"], "menonaktifkan harga"):
        dibuka = await _matikan(rec)
    product = await db.products.find_one({"id": rec["product_id"]}, {"_id": 0}) or {}
    return {"deactivated": True, "id": price_id, "harga_dibuka_lagi": dibuka,
            "berikutnya": await resolve_sell_price(rec["entity_id"], rec["product_id"], product)}


async def _matikan(rec: Dict[str, Any]) -> int:
    if not (await db.entity_prices.update_one({"id": rec["id"], "status": "active"}, {"$set": {"status": "inactive", "updated_at": now_iso()}})).modified_count:
        return 0
    return await harga_masa.buka_yang_ditutup("entity_prices", await db.entity_prices.find_one({"id": rec["id"]}, {"_id": 0}) or rec)


async def get_record(price_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db.entity_prices.find_one({"id": price_id}, {"_id": 0}))


async def list_records(scope: Dict[str, Any], product_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = dict(scope or {})
    if product_id:
        q["product_id"] = product_id
    rows = await db.entity_prices.find(q, {"_id": 0}).sort(
        [("product_id", 1), ("valid_from", -1)]).to_list(None)
    return [decorate(safe_doc(r)) for r in rows]


async def barang_aktif(search: str = "", actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Kolom ringkas SEMUA barang aktif yang cocok pencarian, urut kategori lalu nama — dasar halaman, ringkasan, dan
    unduhan daftar harga. G5-D: dulu dibatasi 1.000 barang pertama, sehingga hitungan dan unduhannya ikut terpotong."""
    q: Dict[str, Any] = {"status": {"$ne": "inactive"}}
    if (search or "").strip():
        from services.katalog_service import lewat_cari
        q = await lewat_cari(q, search.strip(), actor or {})
    rows = [p async for p in db.products.find(q, {
        "_id": 0, "id": 1, "sku": 1, "name": 1, "category": 1, "base_unit": 1, "price": 1, "harga_pokok": 1})]
    rows.sort(key=lambda p: (p.get("category") or "", p.get("name") or "", p["id"]))
    return rows


async def daftar_harga(entity_id: str, *, search: str = "", actor: Optional[Dict[str, Any]] = None,
                       hanya_khusus: bool = False, skip: int = 0, limit: Optional[int] = None) -> Dict[str, Any]:
    """Satu baris per produk dengan **tiga angka + asal harga** (E4.7) → `{rows, total, summary}`.

    Kolom yang dipakai layar:
      `global_price`     harga master (dipakai semua badan usaha)
      `entity_price`     harga khusus badan usaha ini — `None` bila ikut global
      `effective_price`  yang benar-benar dipakai hari ini
      `price_source`     "entity" | "global"  → lencana asal harga di layar
      `ikut_versi`       VP-3: nomor versi warna yang harganya dipakai, bila versi ini belum diisi khusus (hanya ada bila ikut)

    Baris juga membawa **masa berlaku** record yang sedang berjalan dan jumlah
    record terjadwal, supaya pengguna tahu harga akan berubah minggu depan.

    `rows` = potongan `skip`/`limit`; `summary` dan `total` selalu atas SEMUA barang yang cocok (G5-D).
    """
    barang = await barang_aktif(search, actor)
    now = now_iso()
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    if entity_id and entity_id != "all":
        async for r in db.entity_prices.find({"entity_id": entity_id, "status": "active"}, {
                "_id": 0, "id": 1, "product_id": 1, "sell_price": 1, "valid_from": 1, "valid_until": 1, "status": 1,
                "is_listed": 1, "note": 1, "created_at": 1}):
            by_pid.setdefault(r["product_id"], []).append(r)

    ringkas = {"products": len(barang), "with_entity_price": 0, "following_global": 0, "higher_than_global": 0,
               "lower_than_global": 0, "scheduled": 0, "without_price": 0}
    berlaku: Dict[str, Dict[str, Any]] = {}
    terjadwal: Dict[str, int] = {}

    async def ambil(ids: List[str]) -> List[Dict[str, Any]]:
        return [r for i in ids for r in by_pid.get(i) or []]
    ikut = await _ikut_versi_lain([p["id"] for p in barang if not _active_candidates(by_pid.get(p["id"]) or [], now)], ambil, now) if by_pid else {}
    from services.versi_warna import nomor_versi
    versi = await nomor_versi(r["product_id"] for r in ikut.values())
    for p in barang:
        mine = by_pid.get(p["id"]) or []
        current = pick_best(_active_candidates(mine, now)) if mine else None
        glob = float(p.get("price") or 0)
        if mine:
            terjadwal[p["id"]] = sum(1 for r in mine if effective_status(r, now) == "scheduled")
            ringkas["scheduled"] += terjadwal[p["id"]]
        if current:
            berlaku[p["id"]] = current
            beda = round(float(current["sell_price"]) - glob, 2)
            ringkas["with_entity_price"] += 1
            ringkas["higher_than_global"] += beda > 0
            ringkas["lower_than_global"] += beda < 0
        ringkas["without_price"] += not (float((current or ikut.get(p["id"]) or {}).get("sell_price") or 0) or glob)
    ringkas["following_global"] = len(barang) - ringkas["with_entity_price"]

    dipilih = [p for p in barang if p["id"] in berlaku] if hanya_khusus else barang
    rows = []
    for p in dipilih[skip:None if limit is None else skip + limit]:
        glob = float(p.get("price") or 0)
        current = berlaku.get(p["id"])
        khusus = round(float(current["sell_price"]), 2) if current else None
        rows.append({
            "product_id": p["id"], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "category": p.get("category", ""), "base_unit": p.get("base_unit", "meter"),
            "global_price": glob,
            "entity_price": khusus,
            "effective_price": khusus if khusus is not None else round(float(ikut[p["id"]]["sell_price"]), 2) if p["id"] in ikut else glob,
            "price_source": "global" if khusus is None and p["id"] not in ikut else "entity",
            **({"ikut_versi": versi.get(ikut[p["id"]]["product_id"], 0)} if khusus is None and p["id"] in ikut else {}),
            "has_entity_price": khusus is not None,
            "record_id": (current or {}).get("id", ""),
            "valid_from": (current or {}).get("valid_from", ""),
            "valid_until": (current or {}).get("valid_until", ""),
            "note": (current or {}).get("note", ""),
            "scheduled_count": terjadwal.get(p["id"], 0),
            "history_count": len(by_pid.get(p["id"]) or []),
            "hpp_ref": round(float(p.get("harga_pokok") or 0), 2),
            "diff_vs_global": (round(float(current["sell_price"]) - glob, 2) if current else 0.0),
        })
    return {"rows": rows, "total": len(dipilih), "summary": ringkas}


async def remove_override(entity_id: str, product_id: str) -> Dict[str, Any]:
    """“Kembalikan ke harga global” — hentikan SEMUA harga khusus badan usaha ini
    untuk satu produk.

    Record TIDAK dihapus: dinonaktifkan, supaya riwayat harga (dan alasan pesanan
    lama memakai angka tertentu) tetap bisa dibaca.
    """
    rows = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"},
        {"_id": 0}).to_list(500)
    if not rows:
        raise ValueError("Produk ini sudah memakai harga global — tidak ada yang perlu dilepas.")
    await db.entity_prices.update_many(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"},
        {"$set": {"status": "inactive", "updated_at": now_iso()}})
    product = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    return {"reverted": True, "product_id": product_id, "deactivated": len(rows),
            "product_name": product.get("name", ""),
            "global_price": round(float(product.get("price", 0) or 0), 2)}


# ─── Ekspor / impor CSV (E4.7) ────────────────────────────────────────────────
CSV_HEADER = ("sku", "nama_produk", "harga_global", "harga_entitas",
              "berlaku_dari", "berlaku_sampai", "catatan")


async def export_csv(entity_id: str, only_with_price: bool = False) -> Tuple[bytes, str]:
    """CSV ber-BOM UTF-8 (Excel Windows membaca huruf Indonesia dengan benar).

    Kolom `harga_entitas` sengaja DIKOSONGKAN untuk produk yang ikut global —
    supaya file yang dikirim balik tidak diam-diam mengunci ribuan harga baru.
    """
    rows = (await daftar_harga(entity_id, hanya_khusus=only_with_price))["rows"]
    ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0}) or {}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(list(CSV_HEADER))
    for r in rows:
        w.writerow([r["sku"], r["product_name"], f"{r['global_price']:.2f}",
                    ("" if r["entity_price"] is None else f"{r['entity_price']:.2f}"),
                    (r["valid_from"] or "")[:10], (r["valid_until"] or "")[:10],
                    r["note"] or ""])
    name = (ent.get("short_name") or ent.get("legal_name") or entity_id).replace(" ", "-").lower()
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), f"harga-{name}.csv"


def parse_csv(text: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Baca CSV harga per badan usaha → baris {sku, sell_price, valid_from, ...}.

    Menerima berkas hasil ekspor sendiri (7 kolom) maupun berkas ringkas
    (`sku;harga`). Kolom harga yang KOSONG berarti “jangan diubah”, bukan nol —
    kalau tidak, sekali impor bisa menghapus seluruh harga khusus.
    """
    from services.csv_money import parse_money, sniff_delimiter
    body = (text or "").lstrip("\ufeff")
    if not body.strip():
        return [], ["Berkas kosong."]
    delim = sniff_delimiter(body.splitlines()[0])
    rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    reader = csv.reader(io.StringIO(body), delimiter=delim)
    for i, cells in enumerate(reader, start=1):
        if not cells or not any((c or "").strip() for c in cells):
            continue
        head = (cells[0] or "").strip().lower()
        if i == 1 and head in ("sku", "kode", "kode_sku"):
            continue                          # baris judul
        sku = (cells[0] or "").strip()
        if not sku:
            errors.append(f"Baris {i}: SKU kosong.")
            continue
        # Kolom harga: berkas ekspor kami = kolom ke-4 (harga_entitas);
        # berkas ringkas `sku;harga` = kolom ke-2.
        price_cell = ""
        if len(cells) >= 4 and (cells[3] or "").strip():
            price_cell = cells[3]
        elif len(cells) == 2 and (cells[1] or "").strip():
            price_cell = cells[1]
        elif len(cells) == 3 and (cells[2] or "").strip():
            price_cell = cells[2]
        if not str(price_cell).strip():
            continue                          # tanpa harga = tidak diubah
        try:
            price = parse_money(price_cell)
        except ValueError as exc:
            errors.append(f"Baris {i}: harga '{price_cell}' {exc}.")
            continue
        rows.append({"baris": i, "sku": sku, "sell_price": price,
                     "valid_from": (cells[4].strip() if len(cells) > 4 else ""),
                     "valid_until": (cells[5].strip() if len(cells) > 5 else ""),
                     "note": (cells[6].strip() if len(cells) > 6 else "")})
    return rows, errors


async def _tetapkan_impor(isi: Dict[str, Any], eid: str, actor_name: str, dilihat: str) -> None:
    """Satu baris impor. Harganya sudah diganti orang lain sejak berkasnya diperiksa → baris itu dilewati dan disebut, bukan ditimpa."""
    async with _kunci(isi["product_id"], "mengimpor harga"):
        rows = await _catatan_aktif(eid, isi["product_id"])
        akhir = next((r for r in rows if r["id"] == penanda(rows)), {})
        if penanda(rows) != dilihat and akhir.get("impor_id") != isi["impor_id"]:   # baris kedua barang yang sama di berkas ini bukan orang lain
            oleh, jadi = simpan_usang.siapa(None, akhir.get("created_by"), None)["oleh"], f" menjadi {rupiah(akhir['sell_price'])}" if akhir else ""
            raise ValueError(f"harganya baru saja diganti {oleh}{jadi}. Baris ini dilewati; periksa, lalu impor lagi.")
        await _tetapkan(isi, eid, actor_name)


async def import_rows(entity_id: str, rows: List[Dict[str, Any]], actor_name: str, *, pratinjau: bool = False, alasan: str = "",
                      tetap_lanjut: bool = False, dilihat: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Terapkan baris impor per SKU. Tidak menghapus apa pun: record lama ditutup
    otomatis oleh `create_price` sehingga riwayat harga tetap utuh.

    PG-769 — `pratinjau` = dihitung saja. Yang perlu dilihat orang disebut per baris: perubahan lebih dari `pricelist.batas_ubahan_wajar_pct`
    (`tak_wajar`) dan harga di bawah harga pokok (`di_bawah_modal`). Selama ada yang tak wajar, impor nyata berhenti sebelum menulis apa pun
    sampai `tetap_lanjut`. Semua harga satu impor membawa `impor_id` yang sama, jadi bisa dibatalkan sekaligus (`batalkan_impor`). Pratinjau menjawab
    `dilihat` {barang: penanda harganya}; dikirim balik saat diterapkan, dan barang yang di antaranya diganti orang lain dilewati."""
    from services.config_resolver import value_of
    from services.price_guard_service import di_bawah_modal
    batas = float(await value_of("pricelist.batas_ubahan_wajar_pct", {"entity_id": entity_id}) or 0)
    impor_id = new_id("himp")
    skus = [str(r.get("sku") or "").strip().upper() for r in rows if r.get("sku")]
    # KODE (Task 4) — SKU berkas lama yang sudah diganti kodenya tetap menemukan produknya lewat `kode_lama` (kode sekarang
    # menang): satu aturan `kode_produk_service.cari_per_kode`.
    from services import kode_produk_service as _kps
    by_sku = await _kps.cari_per_kode("products", "sku", skus)
    from services import impor_master as impor
    now, catat = now_iso(), impor.Catatan(impor.LABEL_HARGA, harga="sell_price")
    berjalan: Dict[str, List[Dict[str, Any]]] = {}
    async for h in db.entity_prices.find({"entity_id": entity_id, "status": "active",
                                          "product_id": {"$in": [p["id"] for p in by_sku.values()]}}, {"_id": 0}):
        berjalan.setdefault(h["product_id"], []).append(h)
    lihat = {p["id"]: penanda(berjalan.get(p["id"]) or []) for p in by_sku.values()}
    applied, errors = 0, []
    pakai = await resolve_many(entity_id, [p["id"] for p in by_sku.values()], {p["id"]: p for p in by_sku.values()}, now)
    tak_wajar, rugi = [], []
    for i, r in enumerate(rows, start=1):
        p = by_sku.get(str(r.get("sku") or "").strip().upper())
        lama, baru = float((pakai.get((p or {}).get("id")) or {}).get("price") or 0), float(r.get("sell_price") or 0)
        if not p or baru <= 0 or abs(baru - lama) < 0.005:
            continue
        baris = {"baris": r.get("baris") or i, "sku": p.get("sku", ""), "nama": p.get("name") or "", "lama": lama, "baru": baru}
        if batas > 0 and lama > 0 and abs(baru - lama) / lama * 100 > batas:
            tak_wajar.append(baris)
        if await di_bawah_modal(baru, entity_id, p):
            rugi.append(baris)
    periksa = {"tak_wajar": tak_wajar[:200], "jumlah_tak_wajar": len(tak_wajar), "di_bawah_modal": rugi[:200], "jumlah_di_bawah_modal": len(rugi),
               "batas_wajar_pct": batas, "pratinjau": pratinjau, **({"dilihat": lihat} if pratinjau else {})}
    if tak_wajar and not pratinjau and not tetap_lanjut:
        raise HTTPException(status_code=409, detail={"code": "HARGA_TAK_WAJAR", **periksa, "message": (
            f"{len(tak_wajar)} harga berubah lebih dari {batas:g}%. Periksa apakah kolomnya tertukar; belum ada harga yang disimpan.")})
    for i, r in enumerate(rows, start=1):
        sku = str(r.get("sku") or "").strip().upper()
        p = by_sku.get(sku)
        if not p:
            errors.append(f"SKU '{sku}' tidak ada di master produk — dilewati.")
            continue
        aktif = _active_candidates(berjalan.get(p["id"]) or [], now)
        kini = pick_best(aktif) if aktif else None
        try:
            ubah = impor.ubahan_harga(kini, r)
            if not ubah:   # G2-D — sama dengan yang berlaku (mis. ekspor diimpor balik): tidak membuat catatan harga baru
                catat.tetap()
                continue
            isi = {"product_id": p["id"], "sell_price": r.get("sell_price"), "valid_from": r.get("valid_from") or "",
                   "valid_until": r.get("valid_until") or "", "note": r.get("note") or "impor CSV", "impor_id": impor_id, "alasan": alasan,
                   **impor.warisan_harga(kini, r)}
            if pratinjau:
                _harga_masuk(isi)
            else:
                await _tetapkan_impor(isi, entity_id, actor_name, (dilihat or {}).get(p["id"], lihat[p["id"]]))
            applied += 1
            catat.ubah(r.get("baris") or i, sku, p.get("name") or "", kini or {}, ubah)
        except (ValueError, HTTPException) as exc:
            galat = getattr(exc, "detail", None) or str(exc)
            errors.append(f"Baris {r.get('baris') or i} (SKU '{sku}'): {galat.get('message') if isinstance(galat, dict) else galat}")
    return catat.ke({"applied": applied, "skipped": len(rows) - applied - catat.tidak_berubah, "errors": errors[:50], "total_rows": len(rows),
                     "impor_id": impor_id if applied and not pratinjau else "", **periksa})


async def daftar_impor(entity_id: str, n: int = 10) -> List[Dict[str, Any]]:
    """Impor harga terakhir di PT ini yang harganya masih ada yang berlaku, terbaru dulu."""
    return [{"impor_id": r["_id"], "price_id": r["contoh"], "jumlah": r["n"], "pada": r["pada"], "oleh": r["oleh"]} async for r in db.entity_prices.aggregate([
        {"$match": {"entity_id": entity_id, "status": "active", "impor_id": {"$nin": [None, ""]}}},
        {"$group": {"_id": "$impor_id", "n": {"$sum": 1}, "pada": {"$min": "$created_at"}, "oleh": {"$first": "$created_by"}, "contoh": {"$first": "$id"}}},
        {"$sort": {"pada": -1}}, {"$limit": n}])]   # daftar: impor terakhir untuk dipilih


async def batalkan_impor(entity_id: str, impor_id: str) -> Dict[str, Any]:
    """PG-769 — semua harga dari satu impor dimatikan dan harga sebelumnya berlaku lagi. Yang sudah diganti lagi sesudah impor tidak berubah
    harganya (hanya catatan impornya yang mati). Aman diulang."""
    rows = await db.entity_prices.find({"entity_id": entity_id, "impor_id": impor_id, "status": "active"}, {"_id": 0}).to_list(None) if impor_id else []
    if not rows:
        raise ValueError("Impor ini tidak punya harga yang masih berlaku.")
    dibuka = 0
    for r in rows:
        async with _kunci(r["product_id"], "membatalkan impor harga"):
            dibuka += await _matikan(await db.entity_prices.find_one({"id": r["id"]}, {"_id": 0}) or r)
    return {"impor_id": impor_id, "dibatalkan": len(rows), "harga_dibuka_lagi": dibuka}
