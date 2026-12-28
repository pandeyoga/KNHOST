"""F1b (D-14) — **Daftar Harga per Pelanggan** (customer pricelist) dengan histori,
tanggal efektif, dan **penjagaan harga** yang menyatu dengan fitur Harga Khusus.

Mengapa ada: `entity_prices` (F1a) menjawab “harga jual PT ini berapa”, dan
`price_approvals` menjawab “boleh turun harga untuk SATU order ini?”. Yang belum ada:
**harga langganan** — kesepakatan harga tetap untuk SATU pelanggan atas SATU produk
(mis. reseller besar) yang berlaku otomatis di setiap pesanan tanpa persetujuan ulang.

URUTAN RESOLUSI HARGA (keputusan pemilik):
    harga khusus disetujui  →  harga pelanggan  →  harga PT (entity_prices)  →  harga global
Harga khusus (`price_approvals`) tetap di puncak karena itu keputusan sadar yang
disetujui manajemen; `include_special=True` dipakai layar POS/keranjang & grid agar
angka di layar SAMA dengan angka yang tersimpan di pesanan.

PP-08 (A14) — SATU-SATUNYA PINTU harga seterusnya untuk satu toko. Harga untuk satu pesanan: "Ajukan harga khusus" di pesanannya. Yang hanya
berizin mengajukan (`price_approval.create`) mengajukan dari layar yang sama dan selalu diputus manajer. Harga khusus seterusnya dari jalur
lama tetap berlaku sampai digantikan harga dari sini; tidak ada data lama yang ditulis ulang.

PENJAGAAN HARGA (keputusan pemilik 2026-08-10):
    Harga langganan yang jatuh **di bawah harga PT / biaya pokok** tidak langsung
    berlaku. Record disimpan `pending_approval` dan sebuah pengajuan **Harga Khusus**
    dibuka di koleksi `price_approvals` (mesin persetujuan yang SUDAH ADA, bukan alur
    baru). Saat manajer menyetujui → record diaktifkan; ditolak → record ditandai
    ditolak. Batas bawahnya dihitung `price_guard_service` — SATU definisi untuk
    seluruh sistem.

Koleksi: `customer_prices` (prefix `cpr_`) — SCOPED via `entity_id`.
  {id, entity_id, customer_id, customer_name, product_id, sku, product_name,
   sell_price (per base unit), currency, valid_from, valid_until, is_listed,
   status (active|pending_approval|rejected|inactive), price_approval_id, guard,
   harga_saat_diajukan ({id, sell_price} harga pelanggan yang berlaku saat pengajuannya dibuat; {} = belum ada),
   note, created_by, created_at, updated_at}

Helper tanggal/status SENGAJA dipakai ulang dari `pricelist_service` supaya aturan
“mana yang berlaku hari ini” hanya punya SATU definisi di seluruh sistem.
"""
import csv
import io
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, safe_doc
from db import db
from services import harga_masa, pintu_status, simpan_usang
from services import price_approval_service as pas
from services import price_guard_service as guard
from services import pricelist_service as ep

PREFIX = "cpr"
COLL = "customer_prices"

STATUS_ACTIVE = "active"
STATUS_PENDING = "pending_approval"
STATUS_REJECTED = "rejected"
STATUS_INACTIVE = "inactive"

CSV_COLUMNS = ("sku", "product_name", "sell_price", "valid_from", "valid_until", "note")

STATUS_LABEL = {
    STATUS_ACTIVE: "Berlaku",
    STATUS_PENDING: "Menunggu persetujuan",
    STATUS_REJECTED: "Ditolak",
    STATUS_INACTIVE: "Nonaktif",
}


def decorate(r: Dict[str, Any]) -> Dict[str, Any]:
    """Field turunan untuk layar. Status persetujuan TIDAK boleh menyamar sebagai
    'berlaku' — record yang menunggu keputusan ditulis apa adanya."""
    if not r:
        return r
    r = ep.decorate(dict(r))
    st = r.get("status")
    if st == STATUS_PENDING:
        r["effective_status"] = STATUS_PENDING
        r["is_current"] = False
    elif st == STATUS_REJECTED:
        r["effective_status"] = STATUS_REJECTED
        r["is_current"] = False
    r["status_label"] = STATUS_LABEL.get(r.get("effective_status") or st or "", "")
    return r


# ─── Resolusi harga ────────────────────────────────────────────────
async def _customer_candidates(entity_id: str, customer_id: str,
                               product_ids: List[str], as_of: str) -> Dict[str, Dict[str, Any]]:
    """Record harga pelanggan yang BERLAKU per produk (valid_from terbesar)."""
    if not (entity_id and entity_id != "all") or not customer_id or not product_ids:
        return {}
    async def ambil(ids: List[str]) -> List[Dict[str, Any]]:
        return await db[COLL].find({"entity_id": entity_id, "customer_id": customer_id, "product_id": {"$in": ids}, "status": STATUS_ACTIVE},
                                   {"_id": 0}).to_list(10000)
    ids = list(dict.fromkeys(product_ids))
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    for r in ep._active_candidates(await ambil(ids), as_of):  # noqa: SLF001 — satu definisi "berlaku"
        by_pid.setdefault(r["product_id"], []).append(r)
    out: Dict[str, Dict[str, Any]] = {}
    for pid, cand in by_pid.items():
        # SATU definisi "harga mana yang menang" (`harga_masa.pilih`): hari mulai terbaru → yang ditetapkan paling akhir.
        out[pid] = ep.pick_best(cand)
    # VP-3 — harga toko berlaku untuk warnanya: versi yang belum diisi khusus memakai catatan versi lainnya
    return {**await ep._ikut_versi_lain([p for p in ids if p not in out], ambil, as_of), **out}  # noqa: SLF001


async def _pending_candidates(entity_id: str, customer_id: str,
                              product_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Record yang MENUNGGU persetujuan (untuk ditampilkan jujur di grid)."""
    if not (entity_id and customer_id and product_ids):
        return {}
    rows = await db[COLL].find(
        {"entity_id": entity_id, "customer_id": customer_id,
         "product_id": {"$in": list(dict.fromkeys(product_ids))}, "status": STATUS_PENDING},
        {"_id": 0}).sort("created_at", -1).to_list(None)
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        out.setdefault(r["product_id"], r)
    return out


async def resolve_many(entity_id: Optional[str], customer_id: Optional[str],
                       product_ids: List[str],
                       products_map: Optional[Dict[str, Any]] = None,
                       as_of: Optional[str] = None, *,
                       include_special: bool = False,
                       quantity: Optional[float] = None,
                       quantity_map: Optional[Dict[str, float]] = None,
                       ) -> Dict[str, Dict[str, Any]]:
    """Harga jual EFEKTIF per produk untuk satu pelanggan (rantai penuh).

    Return per product_id:
      {price, source: 'special_approval'|'customer'|'entity'|'global', record_id,
       global_price, entity_price, customer_price, special_price, price_approval_id,
       min_quantity, valid_until}

    `include_special=False` = harga tokonya tanpa harga khusus. Harga yang ditulis ke pesanan selalu lewat `untuk_pesanan`.
    """
    as_of = as_of or now_iso()
    products_map = products_map or {}
    ids = list(dict.fromkeys(product_ids or []))
    base = await ep.resolve_many(entity_id, ids, products_map, as_of)   # PT → global
    cust = await _customer_candidates(entity_id or "", customer_id or "", ids, as_of)
    spec: Dict[str, Dict[str, Any]] = {}
    if include_special:
        qmap = dict(quantity_map or {})
        if quantity is not None:
            for pid in ids:
                qmap.setdefault(pid, float(quantity))
        spec = await pas.standing_for(entity_id or "", customer_id or "", ids,
                                     as_of=as_of, quantity_map=qmap)
    out: Dict[str, Dict[str, Any]] = {}
    for pid in ids:
        b = base.get(pid) or {}
        glob = float((products_map.get(pid) or {}).get("price", 0) or 0)
        row: Dict[str, Any] = {
            "price": float(b.get("price", glob) or 0),
            "source": b.get("source", "global"),
            "record_id": b.get("record_id"),
            "global_price": glob,
            "entity_price": (float(b["price"]) if b.get("source") == "entity" else None),
            "customer_price": None,
            "special_price": None,
            "price_approval_id": "",
            "min_quantity": 0.0,
        }
        ikut = {"entity_price": b["ikut_barang"]} if b.get("ikut_barang") else {}   # VP-3 — {isian: barang} yang harganya dibaca dari versi lain
        c = cust.get(pid)
        if c:
            row.update({"price": round(float(c["sell_price"]), 2), "source": "customer",
                        "record_id": c["id"], "customer_price": round(float(c["sell_price"]), 2),
                        "valid_until": c.get("valid_until", "")})
            ikut.update({"customer_price": c["product_id"]} if c["product_id"] != pid else {})
        s = spec.get(pid)
        if s:
            row.update({"price": round(float(s["requested_price"]), 2),
                        "source": "special_approval",
                        "special_price": round(float(s["requested_price"]), 2),
                        "price_approval_id": s.get("id", ""),
                        "min_quantity": float(s.get("min_quantity", 0) or 0),
                        "valid_until": s.get("valid_until", "")})
            ikut.update({"special_price": s["product_id"]} if s["product_id"] != pid else {})
        out[pid] = {**row, "ikut": ikut} if ikut else row
    return out


async def resolve_one(entity_id: Optional[str], customer_id: Optional[str], product_id: str,
                      product: Optional[Dict[str, Any]] = None,
                      as_of: Optional[str] = None, **kw) -> Dict[str, Any]:
    res = await resolve_many(entity_id, customer_id, [product_id],
                             {product_id: product or {}}, as_of, **kw)
    return res.get(product_id) or {"price": 0.0, "source": "global", "record_id": None}


def harga_biasa(r: Dict[str, Any]) -> float:
    """Harga toko itu TANPA harga khusus: pembanding harga khusus di semua pintu (PG-014)."""
    return float(next((r[k] for k in ("customer_price", "entity_price", "global_price") if r.get(k) is not None), r.get("price") or 0) or 0)


async def untuk_pesanan(entity_id: str, customer_id: str, jumlah: Dict[str, float], products: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """PP-08 — harga yang dipakai SEMUA pintu yang menulis harga ke pesanan (checkout, HP, antrean luring, pesan ulang, pesanan khusus, BS, sample,
    Ubah pesanan): urutan penuh termasuk harga khusus yang masih berlaku. `jumlah` = {barang: jumlah dalam satuan dasar} untuk syarat minimumnya."""
    return await resolve_many(entity_id, customer_id, list(jumlah), products, include_special=True, quantity_map=dict(jumlah))


def faktor_jual(product: Dict[str, Any], unit: str, faktor: Dict[str, float]) -> float:
    """Pengali harga per satuan dasar menjadi harga per satuan jual, enam angka di belakang koma."""
    from services.uom_service import to_base
    return to_base(product, 1.0, unit or product.get("base_unit") or "meter", faktor, precision=6)


def jumlah_dasar(baris: List[Tuple[str, float, str]], products: Dict[str, Any], faktor: Dict[str, float], kelompok: Any = ()) -> Dict[str, float]:
    """{barang: jumlah dalam satuan dasar} untuk syarat minimum harga khusus: semua baris barang itu, dan semua versi warnanya (VP-3).
    `baris` = [(product_id, jumlah, satuan)]; `kelompok` = kelompok versi (`versi_warna.kelompok_jual`)."""
    from services.uom_service import to_base
    out: Dict[str, float] = {}
    for pid, qty, unit in baris:
        if pid in products:
            out[pid] = round(out.get(pid, 0.0) + to_base(products[pid], float(qty or 0), unit or products[pid].get("base_unit") or "meter", faktor), 4)
    for g in kelompok:
        total = round(sum(out.get(p, 0.0) for p in g.barang), 4)
        out.update({p: total for p in g.barang if p in out})
    return out


async def harga_baris(entity_id: str, customer_id: str, baris: List[Tuple[str, float, str]], products: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Harga tiap barang untuk JUMLAH dan SATUAN yang dipesan, dihitung sama dengan saat pesanannya disimpan. Dipakai layar yang menampilkan harga
    sebelum memesan (keranjang, Jual BS), supaya yang dilihat = yang ditulis. Tambahan per barang: `harga_satuan` (per satuan jual) dan
    `khusus_menunggu` {harga, min_quantity} bila ada harga khusus yang jumlah minimumnya belum tercapai."""
    from services.uom_service import load_fixed_factors
    from services.versi_warna import kelompok_jual
    faktor = await load_fixed_factors()
    kelompok = (await kelompok_jual([products[p] for p, *_ in baris if p in products], customer_id)).values()
    jumlah = jumlah_dasar(baris, products, faktor, kelompok)
    harga = await untuk_pesanan(entity_id, customer_id, jumlah, products)
    bersyarat = await pas.standing_for(entity_id, customer_id, [p for p, h in harga.items() if not h.get("price_approval_id")])
    satuan = {p: u for p, _, u in baris}
    for pid, h in harga.items():
        h["harga_satuan"] = round(float(h.get("price") or 0) * faktor_jual(products[pid], satuan[pid], faktor), 2)
        s = bersyarat.get(pid)
        if s:
            h["khusus_menunggu"] = {"harga": round(float(s["requested_price"]), 2), "min_quantity": float(s.get("min_quantity") or 0)}
    return harga


# ─── CRUD ──────────────────────────────────────────────────────
async def _customer(entity_id: str, customer_id: str) -> Dict[str, Any]:
    cust = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not cust:
        raise ValueError("Pelanggan tidak ditemukan")
    cent = cust.get("entity_id") or ""
    if cent and entity_id and cent != entity_id:
        raise ValueError(f"Pelanggan {cust.get('name')} bukan milik entitas ini "
                         "— pilih entitas yang sesuai.")
    return cust


async def _berlakukan(rec: Dict[str, Any], pelaku: str) -> None:
    """Harga ini mulai berlaku (langsung, atau baru disetujui): harga pelanggan sebelumnya ditutup menurut satu aturan (`harga_masa`), dan harga
    khusus toko itu untuk barang yang sama digantikan (A14: satu harga tetap per toko dan barang). Bukan saat pengajuan dibuat, supaya harga
    lama tetap dipakai selama penggantinya menunggu keputusan."""
    ada = await db[COLL].find({"entity_id": rec["entity_id"], "customer_id": rec["customer_id"], "product_id": rec["product_id"],
                               "status": STATUS_ACTIVE}, {"_id": 0}).to_list(None)
    await harga_masa.tutup_yang_lama(COLL, ada, rec)
    await pas.gantikan_aturan(rec["entity_id"], rec["customer_id"], rec["product_id"], oleh=rec["id"], mulai=rec.get("valid_from") or "",
                              harga=float(rec.get("sell_price") or 0), pelaku=pelaku, kecuali=rec.get("price_approval_id") or "")


def _actor_of(actor: Any) -> Dict[str, Any]:
    """Terima dict user ATAU nama (kompatibilitas pemanggil lama)."""
    if isinstance(actor, dict):
        return actor
    return {"id": "", "name": str(actor or "")}


def _giliran(entity_id: str, customer_id: str, product_id: str, aksi: str):
    """Satu orang pada satu waktu yang menetapkan, mengubah, atau menyetujui harga satu barang untuk satu pelanggan."""
    from services.kunci_pesanan import kunci_pesanan
    return kunci_pesanan(f"harga-pelanggan:{entity_id}:{customer_id}:{product_id}", aksi, sebutan="Harga pelanggan ini")


async def _harga_berubah(rec: Dict[str, Any]) -> Optional[Tuple[Optional[float], Dict[str, Any]]]:
    """P1-C (R2-5) — seseorang mengganti, mengubah, atau menonaktifkan harga pelanggan yang berlaku sesudah pengajuan `rec` dibuat →
    (harga saat diajukan, catatan yang berlaku sekarang atau `{}`); selain itu None. Harga yang habis masa berlakunya sendiri atau
    yang sudah dijadwalkan sebelum pengajuan dibuat bukan perubahan: pengajunya sudah tahu."""
    milik = (rec.get("entity_id") or "", rec.get("customer_id") or "", [rec.get("product_id")])
    kini = (await _customer_candidates(*milik, now_iso())).get(rec.get("product_id")) or {}
    sesudah = (kini.get("approved_at") or kini.get("created_at") or "") > (rec.get("created_at") or "")
    awal = rec.get("harga_saat_diajukan")
    if awal is None:   # pengajuan dari sebelum isian ini ada: harga yang ditutup oleh harga sekarang
        awal = kini if not sesudah else await db[COLL].find_one(
            {"entity_id": milik[0], "customer_id": milik[1], "product_id": rec.get("product_id"), "status": STATUS_ACTIVE,
             "id": {"$ne": kini["id"]}, "valid_until": kini.get("valid_from")}, {"_id": 0}, sort=[("created_at", -1)]) or {}
    lama = awal.get("sell_price")
    if kini:
        berubah = (sesudah or kini["id"] == awal.get("id")) and not simpan_usang.sama(kini.get("sell_price"), lama)
    else:
        berubah = bool(awal.get("id")) and (await get_record(awal["id"]) or {}).get("status") != STATUS_ACTIVE
    return (lama, kini) if berubah else None


@asynccontextmanager
async def giliran_setuju(approval: Dict[str, Any]):
    """P1-C (R2-5) — selama harga pelanggan disetujui: tidak ada yang mengganti harganya di sela-sela, dan pengajuan yang dibuat dari
    harga yang sudah berubah ditolak (409) menyebut harga dulu dan sekarang. Persetujuan harga lain lewat begitu saja."""
    cp_id = (approval or {}).get("customer_price_id") or ""
    rec = await get_record(cp_id) if cp_id else None
    if not rec or rec.get("status") != STATUS_PENDING:
        yield
        return
    async with _giliran(rec.get("entity_id", ""), rec.get("customer_id", ""), rec.get("product_id", ""), "menyetujui harga"):
        basi = await _harga_berubah(rec)
        if basi:
            lama, kini = basi
            dulu = f"dulu {rupiah(lama)}" if lama is not None else "dulu belum ada harga pelanggan"
            skrg = f"sekarang {rupiah(kini['sell_price'])}" if kini else "sekarang tidak ada harga pelanggan lagi"
            raise HTTPException(status_code=409, detail=(
                f"Harga {rec.get('product_name')} untuk {rec.get('customer_name')} sudah berubah sejak pengajuan ini dibuat: {dulu}, {skrg}. "
                f"Pengajuan {rupiah(rec.get('sell_price'))} belum disetujui supaya harga yang lebih baru tidak tertimpa. "
                "Tolak pengajuan ini, lalu ajukan lagi bila masih diperlukan."))
        yield


async def _sudah_diajukan(entity_id: str, customer_id: str, product_id: str, baris: Dict[str, Any]) -> bool:
    """P1-C (R2-5) — baris impor ini sama persis dengan pengajuan yang masih menunggu dan masih bisa disetujui."""
    from services import impor_master as impor
    async for r in db[COLL].find({"entity_id": entity_id, "customer_id": customer_id, "product_id": product_id, "status": STATUS_PENDING}, {"_id": 0}):
        if not impor.ubahan_harga(r, baris) and await pas.pending_for_customer_price(r["id"]) and not await _harga_berubah(r):
            return True
    return False


async def create_price(data: Dict[str, Any], entity_id: str, actor: Any, *, dilihat: Optional[Dict[str, Any]] = None,
                       baris: Optional[Dict[str, Any]] = None, diajukan: bool = False) -> Dict[str, Any]:
    """Tetapkan harga langganan. `diajukan` = pelakunya hanya boleh mengajukan (A14): selalu menunggu manajer, dan masuk antreannya sesudah bukti
    dilampirkan. Bila di bawah batas bawah → menunggu persetujuan. `dilihat` = harga pelanggan yang tampil saat
    layarnya dibuka (P1-C): sudah diganti orang lain → 409. Satu penetap per pelanggan dan barang. `baris` = baris berkas impor:
    sama persis dengan pengajuan yang menunggu → tidak diajukan lagi (`{"sudah_diajukan": True}`)."""
    cid, pid = (data.get("customer_id") or "").strip(), (data.get("product_id") or "").strip()
    async with _giliran(entity_id, cid, pid, "menetapkan harga"):
        if baris is not None and await _sudah_diajukan(entity_id, cid, pid, baris):
            return {"sudah_diajukan": True}
        if dilihat is not None:
            simpan_usang.periksa_berlaku((await _customer_candidates(entity_id, cid, [pid], now_iso())).get(pid), dilihat)
        return await _tetapkan(data, entity_id, actor, diajukan)


async def _tetapkan(data: Dict[str, Any], entity_id: str, actor: Any, diajukan: bool = False) -> Dict[str, Any]:
    who = _actor_of(actor)
    cust = await _customer(entity_id, (data.get("customer_id") or "").strip())
    product = await db.products.find_one({"id": (data.get("product_id") or "").strip()},
                                         {"_id": 0})
    if not product:
        raise ValueError("Produk tidak ditemukan")
    price = round(float(data.get("sell_price") or 0), 2)
    if price <= 0:
        raise ValueError("Harga jual harus lebih dari 0")
    vfrom = ep._norm_dt(data.get("valid_from")) or now_iso()      # noqa: SLF001
    vuntil = ep._norm_dt(data.get("valid_until"), end_of_day=True)  # noqa: SLF001
    if ep.sudah_berakhir(vuntil, vfrom):   # G2-D — isian tanggal = hari WIB
        raise ValueError("Tanggal berakhir tidak boleh sebelum tanggal mulai")

    # SATU sumber penilaian "harga terlalu murah" (dipakai juga layar Harga Khusus).
    verdict = await guard.evaluate(price, entity_id, product)
    needs = bool(verdict.get("needs_approval")) or diajukan
    alasan = "" if needs else await guard.alasan_di_bawah_modal(price, entity_id, product, data.get("alasan"))   # C16 — penjagaannya dimatikan

    doc = {
        "id": new_id(PREFIX), "entity_id": entity_id,
        "customer_id": cust["id"], "customer_name": cust.get("name", ""),
        "product_id": product["id"], "sku": product.get("sku", ""),
        "product_name": product.get("name", ""),
        "base_unit": product.get("base_unit", "meter"),
        "sell_price": price, "currency": "IDR",
        "valid_from": vfrom, "valid_until": vuntil,
        "is_listed": bool(data.get("is_listed", True)),
        "status": STATUS_PENDING if needs else STATUS_ACTIVE,
        "note": (data.get("note") or "").strip(),
        **({"alasan_di_bawah_modal": alasan} if alasan else {}),
        "price_approval_id": "",
        "guard": {k: verdict.get(k) for k in
                  ("floor", "floor_from", "threshold", "basis", "basis_label",
                   "entity_reference", "has_entity_price", "hpp", "global_price",
                   "below_floor", "gap", "gap_pct", "margin_pct", "reasons", "summary",
                   "tolerance_pct", "guard_on")},
        "created_by": who.get("name", ""), "created_by_id": who.get("id", ""),
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    if needs:   # P1-C (R2-5) — pembanding saat disetujui
        kini = (await _customer_candidates(entity_id, cust["id"], [product["id"]], doc["created_at"])).get(product["id"]) or {}
        doc["harga_saat_diajukan"] = {k: kini[k] for k in ("id", "sell_price") if k in kini}
    await db[COLL].insert_one(dict(doc))
    if needs:
        appr = await pas.open_for_customer_price(customer_price=doc, customer=cust,
                                                product=product, guard=verdict, requester=who, draf=diajukan,
                                                harga_toko=(await resolve_one(entity_id, cust["id"], product["id"], product))["price"])
        doc["price_approval_id"] = appr["id"]
        await db[COLL].update_one({"id": doc["id"]},
                                  {"$set": {"price_approval_id": appr["id"],
                                            "updated_at": now_iso()}})
    else:
        await _berlakukan(doc, who.get("name", ""))
    out = decorate(safe_doc(doc))
    out["approval_required"], out["perlu_bukti"] = needs, diajukan   # A14 — pengajuannya masih draf sampai buktinya dilampirkan
    out["guard_verdict"] = verdict
    return out


async def apply_approval_decision(cp_id: str, decision: str, approval: Dict[str, Any],
                                  actor: Dict[str, Any]) -> Dict[str, Any]:
    """Efek keputusan Harga Khusus terhadap record harga langganan (dipanggil
    `price_approval_service.after_decision`).

    G2-C — hanya berlaku sekali: disetujui/ditolak dari `pending_approval`, diakhiri dari `active`. Harga yang keadaannya sudah
    lain dibiarkan (keputusan kembar, atau sudah dinonaktifkan)."""
    rec = await db[COLL].find_one({"id": cp_id}, {"_id": 0})
    if not rec:
        return {}
    who = _actor_of(actor)
    now = now_iso()
    if decision == "approved":
        vfrom = rec.get("valid_from") or now
        # Harga baru mulai berlaku SEKARANG bila tanggal mulainya sudah lewat saat
        # menunggu keputusan — kalau tidak, harga akan tampak "berlaku surut".
        if vfrom < now:
            vfrom = now
        dari = STATUS_PENDING
        upd = {"status": STATUS_ACTIVE, "valid_from": vfrom,
               "approved_by": who.get("name", ""), "approved_at": now, "updated_at": now}
    elif decision == "revoked":
        # Aturan penopangnya diakhiri approver → harga langganan ikut berhenti
        # (dinonaktifkan), BUKAN ditandai "ditolak": ia pernah sah berlaku.
        dari = STATUS_ACTIVE
        upd = {"status": STATUS_INACTIVE, "revoked_by": who.get("name", ""),
               "revoked_at": now, "updated_at": now,
               "revoke_note": (approval or {}).get("decision_notes", "")}
    else:
        dari = STATUS_PENDING
        upd = {"status": STATUS_REJECTED, "rejected_by": who.get("name", ""),
               "rejected_at": now, "updated_at": now,
               "rejection_note": (approval or {}).get("decision_notes", "")}
    menang = (await pintu_status.tulis(COLL, {"id": cp_id, "status": dari}, {"$set": upd})).matched_count
    if menang and decision == "approved":   # sesudah harga barunya berlaku, supaya tidak ada saat tanpa harga
        await _berlakukan({**rec, **upd}, who.get("name", ""))
    elif menang and decision == "revoked":
        await _pulihkan_sebelumnya({**rec, **upd})
    return {"customer_price_id": cp_id, "status": upd["status"] if menang else rec.get("status"),
            "product_name": rec.get("product_name", ""),
            "customer_name": rec.get("customer_name", "")}


async def _pulihkan_sebelumnya(rec: Dict[str, Any]) -> int:
    """PG-771 — harga yang salah dimatikan → harga pelanggan yang ditutupnya dan harga khusus yang digantikannya berlaku lagi."""
    return await harga_masa.buka_yang_ditutup(COLL, rec) + await pas.hidupkan_yang_digantikan(rec["id"])


def _tolak_nonaktif(status: str, oleh: str = "") -> None:
    kata = {STATUS_ACTIVE: "disetujui dan sudah berlaku", STATUS_REJECTED: "ditolak"}.get(status, "berubah")
    raise HTTPException(status_code=409, detail=f"Harga ini baru saja {kata}{' (' + oleh + ')' if oleh else ''}, jadi tidak dinonaktifkan. "
                                                "Muat ulang untuk melihat keadaannya.")


async def deactivate_price(price_id: str, actor: Any = "", dilihat: str = "") -> Dict[str, Any]:
    """Nonaktifkan harga pelanggan. G2-C — harga yang masih menunggu ditentukan pengajuannya: pengajuan itu yang dibatalkan lebih
    dulu, bersyarat masih menunggu. Manajer sudah memutus → putusannya yang berlaku (sekalian dituntaskan bila harganya belum
    ikut) dan penonaktifannya 409. `dilihat` = status di layar pemakai; sudah berubah → 409."""
    rec = await db[COLL].find_one({"id": price_id}, {"_id": 0})
    if not rec:
        raise ValueError("Harga pelanggan tidak ditemukan")
    kini, who = rec.get("status"), _actor_of(actor)
    if kini == STATUS_INACTIVE:   # P17 COMM-05 — sudah nonaktif (hapus ganda/bersamaan): tanpa efek kedua
        return {"deactivated": False, "already_inactive": True, "id": price_id, "approval_cancelled": 0}
    if kini not in (STATUS_ACTIVE, STATUS_PENDING) or (dilihat and dilihat != kini):
        _tolak_nonaktif(kini, rec.get("approved_by" if kini == STATUS_ACTIVE else "rejected_by") or "")
    cancelled = 0
    if kini == STATUS_PENDING:
        cancelled = await pas.cancel_for_customer_price(price_id, who.get("name", ""))
        putusan = None if cancelled else await pas.putusan_harga_pelanggan(price_id)
        if putusan:
            pemutus = {"id": putusan.get("approved_by") or "", "name": putusan.get("approved_by_name") or ""}
            hasil = await apply_approval_decision(price_id, putusan["status"], putusan, pemutus)
            _tolak_nonaktif(hasil.get("status"), pemutus["name"])
    await pintu_status.tulis(COLL, {"id": price_id}, {"$set": {"status": STATUS_INACTIVE, "updated_at": now_iso()}}, hanya_dari=kini)
    dibuka = 0
    if kini == STATUS_ACTIVE:
        dibuka = await _pulihkan_sebelumnya(await get_record(price_id) or rec)
        await pas.akhiri_dari_harga_pelanggan(price_id, who, "Harga pelanggannya dinonaktifkan.")
    milik = (rec.get("entity_id"), rec.get("customer_id"), rec["product_id"])
    kini_dipakai = await resolve_one(*milik, await db.products.find_one({"id": milik[2]}, {"_id": 0}), include_special=True)
    return {"deactivated": True, "id": price_id, "approval_cancelled": cancelled, "harga_dibuka_lagi": dibuka,
            "berikutnya": {k: kini_dipakai.get(k) for k in ("price", "source")}}


async def get_record(price_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db[COLL].find_one({"id": price_id}, {"_id": 0}))


async def list_records(scope: Dict[str, Any], customer_id: Optional[str] = None,
                       product_id: Optional[str] = None,
                       status: Optional[str] = None) -> List[Dict[str, Any]]:
    q = dict(scope or {})
    if customer_id:
        q["customer_id"] = customer_id
    if product_id:
        q["product_id"] = product_id
    if status:
        q["status"] = status
    rows = await db[COLL].find(q, {"_id": 0}).sort(
        [("product_id", 1), ("valid_from", -1)]).to_list(None)
    return [decorate(safe_doc(r)) for r in rows]


def _sendiri(r: Dict[str, Any]) -> Dict[str, Any]:
    """Harga satu barang untuk layar pengaturnya: isian yang dibaca dari versi lain dikosongkan, harga yang dipakai tetap. `ikut_berlaku` = barang
    yang harganya sedang dipakai."""
    ikut = r.get("ikut") or {}
    if not ikut:
        return r
    asal = ikut.get({"entity": "entity_price", "customer": "customer_price", "special_approval": "special_price"}.get(r.get("source") or "", ""), "")
    return {**r, **{k: None for k in ikut}, **({"record_id": "", "price_approval_id": ""} if asal else {}), "ikut_berlaku": asal}


async def grid(entity_id: str, customer_id: str, search: str = "", *, actor: Optional[Dict[str, Any]] = None,
               hanya_berharga: bool = False, hanya_khusus: bool = False, skip: int = 0, limit: Optional[int] = None) -> Dict[str, Any]:
    """Satu baris per produk: harga global · PT · pelanggan · harga khusus · efektif.

    `hpp_ref` memakai HPP tersimpan pada master produk (murah, tanpa query per
    produk). Batas bawah presisi (WAC berjalan) dihitung saat membuka form harga
    lewat `/api/customer-prices/floor` — supaya grid tetap ringan.

    G5-D — `rows` = potongan `skip`/`limit`, tetapi `count` dan hitungan lain selalu atas SEMUA barang yang cocok
    (dulu daftar barangnya terpotong di 1.000). `hanya_berharga` = yang punya harga pelanggan atau sedang diajukan; `hanya_khusus` =
    yang harga khususnya sedang berlaku.
    """
    cust = await _customer(entity_id, customer_id)
    barang = await ep.barang_aktif(search, actor)
    ada = {p["id"] for p in barang}
    # Hanya barang yang memang punya catatan untuk pelanggan ini yang perlu diperiksa; sisanya mengikuti harga PT/umum.
    milik = {"entity_id": entity_id, "customer_id": cust["id"]}
    terkait = sorted(ada & {*await db[COLL].distinct("product_id", milik),
                            *await db[pas.COLL].distinct("product_id", {**milik, "status": "approved"})})
    peta = {p["id"]: p for p in barang}
    harga = await resolve_many(entity_id, cust["id"], terkait, peta, include_special=True)
    pending = await _pending_candidates(entity_id, cust["id"], terkait)
    # VP-3 — harga yang ikut versi lain dipakai, tetapi bukan catatan barang ini: mengubahnya berarti mengisi khusus untuk versi ini
    harga = {pid: _sendiri(r) for pid, r in harga.items()}
    if hanya_berharga:
        barang = [p for p in barang if p["id"] in pending or (harga.get(p["id"]) or {}).get("customer_price") is not None]
    elif hanya_khusus:
        barang = [p for p in barang if (harga.get(p["id"]) or {}).get("special_price") is not None]
    hal = barang[skip:None if limit is None else skip + limit]
    harga_hal = await resolve_many(entity_id, cust["id"], [p["id"] for p in hal], peta, include_special=True)
    from services.versi_warna import nomor_versi
    versi = await nomor_versi(i for r in harga_hal.values() for i in (r.get("ikut") or {}).values())
    harga_hal = {pid: _sendiri(r) for pid, r in harga_hal.items()}
    draf = set(await db[pas.COLL].distinct("customer_price_id", {"customer_price_id": {"$in": [x["id"] for x in pending.values()]}, "status": "draft"})) if pending else set()
    rows: List[Dict[str, Any]] = []
    for p in hal:
        r = harga_hal.get(p["id"], {})
        pend = pending.get(p["id"])
        rows.append({
            "product_id": p["id"], "sku": p.get("sku", ""),
            "product_name": p.get("name", ""), "category": p.get("category", ""),
            "base_unit": p.get("base_unit", "meter"),
            "global_price": r.get("global_price", 0.0),
            "entity_price": r.get("entity_price"),
            "customer_price": r.get("customer_price"),
            "special_price": r.get("special_price"),
            "price_approval_id": r.get("price_approval_id", ""),
            "min_quantity": r.get("min_quantity", 0.0),
            "hpp_ref": round(float(p.get("harga_pokok") or 0), 2),
            "effective_price": r.get("price", 0.0),
            "price_source": r.get("source", "global"),
            **({"ikut_versi": versi.get(r["ikut_berlaku"], 0)} if r.get("ikut_berlaku") else {}),
            "record_id": r.get("record_id"),
            "has_customer_price": r.get("customer_price") is not None,
            "pending_price": (round(float(pend["sell_price"]), 2) if pend else None),
            "pending_id": (pend or {}).get("id", ""), "pending_draf": bool(pend) and pend["id"] in draf,   # belum ada buktinya, belum masuk antrean
            "pending_approval_id": (pend or {}).get("price_approval_id", ""),
        })
    return {"entity_id": entity_id, "customer_id": cust["id"],
            "customer_name": cust.get("name", ""), "rows": rows, "total": len(barang), "count": len(ada),
            "with_customer_price": sum(1 for r in harga.values() if r["customer_price"] is not None),
            "with_special_price": sum(1 for r in harga.values() if r["special_price"] is not None),
            "pending_count": len(pending),
            "guard": await guard.settings_for(entity_id)}


async def pelanggan_berharga(pagar: Dict[str, Any], *, actor: Optional[Dict[str, Any]] = None,
                             search: str = "", skip: int = 0, limit: int = 25) -> Dict[str, Any]:
    """PRODUK-1 (T-17) — pelanggan yang sudah punya harga sendiri, untuk layar yang dulu terbuka kosong: berapa barang yang berlaku,
    menunggu persetujuan, terjadwal, berharga khusus, dan kapan terakhir berubah. Terbaru di atas.

    `pagar` = saringan PT dan pemegang toko dari router; berlaku untuk harga pelanggan dan harga khususnya. Hitungan per
    pelanggan memakai aturan yang sama dengan `grid`: barang aktif saja, satu barang dihitung sekali, "berlaku" menurut
    `pricelist_service._active_candidates`, "khusus" menurut `price_approval_service.STANDING`."""
    kini = now_iso()
    ada = {p["id"] for p in await ep.barang_aktif("", actor)}
    kolom = {"_id": 0, "customer_id": 1, "customer_name": 1, "product_id": 1, "status": 1, "is_listed": 1, "valid_from": 1,
             "valid_until": 1, "updated_at": 1, "created_at": 1, "decided_at": 1}
    baris: Dict[str, Dict[str, Any]] = {}

    def milik(r: Dict[str, Any]) -> Dict[str, Any]:
        b = baris.setdefault(r["customer_id"], {"customer_id": r["customer_id"], "name": r.get("customer_name") or "", "terakhir": "",
                                                **{k: set() for k in ("berlaku", "menunggu", "terjadwal", "khusus")}})
        b["terakhir"] = max(b["terakhir"], str(r.get("updated_at") or r.get("decided_at") or r.get("created_at") or ""))
        return b
    async for r in db[COLL].find({**pagar, "status": {"$in": [STATUS_ACTIVE, STATUS_PENDING]}}, kolom):
        if r.get("product_id") not in ada or not r.get("customer_id"):
            continue
        if r["status"] == STATUS_PENDING:
            milik(r)["menunggu"].add(r["product_id"])
        elif ep._active_candidates([r], kini):  # noqa: SLF001 — satu definisi "berlaku"
            milik(r)["berlaku"].add(r["product_id"])
        elif r.get("is_listed", True) and ep.belum_mulai(r.get("valid_from") or "", kini):
            milik(r)["terjadwal"].add(r["product_id"])
    async for r in db[pas.COLL].find({"$and": [pagar, pas.STANDING]}, kolom):
        if r.get("product_id") in ada and r.get("customer_id") and pas.is_active(r, kini):
            milik(r)["khusus"].add(r["product_id"])
    async for c in db.customers.find({"id": {"$in": list(baris)}}, {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "status": 1}):
        baris[c["id"]].update(name=c.get("name") or baris[c["id"]]["name"], code=c.get("code") or "", city=c.get("city") or "")
    kata = (search or "").strip().lower()
    semua = [{**b, **{k: len(b[k]) for k in ("berlaku", "menunggu", "terjadwal", "khusus")}} for b in baris.values()
             if not kata or kata in f"{b['name']} {b.get('code', '')} {b.get('city', '')}".lower()]
    semua.sort(key=lambda b: (b["terakhir"], b["name"]), reverse=True)
    return {"rows": semua[skip:skip + limit], "total": len(semua), "menunggu": sum(1 for b in semua if b["menunggu"])}


# ─── Ekspor / impor CSV ───────────────────────────────────────────
async def export_csv(entity_id: str, customer_id: str,
                     only_with_price: bool = False) -> Tuple[bytes, str]:
    """CSV ber-BOM UTF-8 (Excel Windows membaca huruf Indonesia dengan benar)."""
    data = await grid(entity_id, customer_id)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["sku", "nama_produk", "harga_pelanggan", "berlaku_dari",
                "berlaku_sampai", "catatan"])
    recs = {r["product_id"]: r for r in await list_records({"entity_id": entity_id},
                                                          customer_id=customer_id)
            if r.get("effective_status") == "current"}
    for row in data["rows"]:
        if only_with_price and not row["has_customer_price"]:
            continue
        rec = recs.get(row["product_id"]) or {}
        w.writerow([row["sku"], row["product_name"],
                    (f"{float(row['customer_price']):.2f}"
                     if row["customer_price"] is not None else ""),
                    (rec.get("valid_from") or "")[:10], (rec.get("valid_until") or "")[:10],
                    rec.get("note", "")])
    content = "\ufeff" + buf.getvalue()
    fname = f"harga-pelanggan-{data['customer_name'].replace(' ', '-').lower()}.csv"
    return content.encode("utf-8"), fname


def _parse_money(text: str) -> float:
    """Angka rupiah dari CSV — SATU definisi di `services/csv_money.py`.

    Nama lama dipertahankan agar pemanggil & uji yang sudah ada tidak berubah.
    Kasus yang dijaga (termasuk bug pertama POC: 126540.0 terbaca 1.265.400)
    ditulis lengkap di modul itu.
    """
    from services.csv_money import parse_money
    return parse_money(text)


def parse_csv(text: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Baca CSV (pemisah ';' atau ',') → baris {sku, sell_price, valid_from, ...}."""
    body = (text or "").lstrip("\ufeff")
    if not body.strip():
        return [], ["Berkas kosong."]
    first = body.splitlines()[0]
    delim = ";" if first.count(";") >= first.count(",") else ","
    rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    reader = csv.reader(io.StringIO(body), delimiter=delim)
    for i, cells in enumerate(reader, start=1):
        if not cells or not any((c or "").strip() for c in cells):
            continue
        head = (cells[0] or "").strip().lower()
        if i == 1 and head in ("sku", "kode", "kode_sku"):
            continue                      # baris judul
        if len(cells) < 3:
            errors.append(f"Baris {i}: kolom kurang (minimal sku;nama;harga).")
            continue
        sku = (cells[0] or "").strip()
        if not sku:
            errors.append(f"Baris {i}: SKU kosong.")
            continue
        if not (cells[2] or "").strip():
            continue                      # tanpa harga = tidak diubah
        try:
            price = _parse_money(cells[2])
        except ValueError as exc:
            errors.append(f"Baris {i}: harga '{cells[2]}' {exc}.")
            continue
        rows.append({"baris": i, "sku": sku, "sell_price": price,
                     "valid_from": (cells[3].strip() if len(cells) > 3 else ""),
                     "valid_until": (cells[4].strip() if len(cells) > 4 else ""),
                     "note": (cells[5].strip() if len(cells) > 5 else "")})
    return rows, errors


async def import_rows(entity_id: str, customer_id: str, rows: List[Dict[str, Any]],
                      actor: Any) -> Dict[str, Any]:
    """Terapkan baris impor (per SKU). Tidak menghapus apa pun — hanya menambah
    record harga baru (histori tetap utuh, record lama ditutup otomatis).

    Baris yang jatuh di bawah batas bawah TIDAK diterapkan diam-diam: ia masuk
    antrean Persetujuan Harga dan dilaporkan terpisah pada `pending`. Yang sama persis dengan pengajuan yang masih menunggu
    tidak diajukan lagi (`sudah_diajukan`).
    """
    await _customer(entity_id, customer_id)
    skus = [str(r.get("sku") or "").strip().upper() for r in rows if r.get("sku")]
    # KODE (Task 4) — SKU berkas lama yang sudah diganti kodenya tetap menemukan produknya lewat `kode_lama` (kode sekarang
    # menang): satu aturan `kode_produk_service.cari_per_kode`.
    from services import kode_produk_service as _kps
    by_sku = await _kps.cari_per_kode("products", "sku", skus)
    from services import impor_master as impor
    catat = impor.Catatan(impor.LABEL_HARGA, harga="sell_price")
    berjalan = {r["product_id"]: r for r in await list_records({"entity_id": entity_id}, customer_id=customer_id)
                if r.get("effective_status") == "current"}
    applied, pending, sudah, errors = 0, 0, 0, []
    for i, r in enumerate(rows, start=1):
        sku = str(r.get("sku") or "").strip().upper()
        p = by_sku.get(sku)
        if not p:
            errors.append(f"SKU '{sku}' tidak ada di master produk — dilewati.")
            continue
        kini = berjalan.get(p["id"])
        try:
            ubah = impor.ubahan_harga(kini, r)
            if not ubah:   # G2-D — sama dengan yang berlaku: tidak membuat catatan harga baru
                catat.tetap()
                continue
            rec = await create_price({"customer_id": customer_id, "product_id": p["id"],
                                      "sell_price": r.get("sell_price"),
                                      "valid_from": r.get("valid_from") or "",
                                      "valid_until": r.get("valid_until") or "",
                                      "note": r.get("note") or "impor CSV", **impor.warisan_harga(kini, r)},
                                     entity_id, actor, baris=r)
            if rec.get("sudah_diajukan"):
                sudah += 1
                errors.append(f"SKU '{sku}': harga ini sudah diajukan dan masih menunggu persetujuan, jadi tidak diajukan lagi.")
                continue
            catat.ubah(r.get("baris") or i, sku, p.get("name") or "", kini or {}, ubah)
            if rec.get("approval_required"):
                pending += 1
                errors.append(f"SKU '{sku}': harga di bawah batas → menunggu persetujuan "
                              "manajer (belum berlaku).")
            else:
                applied += 1
        except ValueError as exc:
            errors.append(f"Baris {r.get('baris') or i} (SKU '{sku}'): {exc}")
    return catat.ke({"applied": applied, "pending": pending, "sudah_diajukan": sudah,
                     "skipped": len(rows) - applied - pending - sudah - catat.tidak_berubah, "errors": errors[:50],
                     "total_rows": len(rows)})
