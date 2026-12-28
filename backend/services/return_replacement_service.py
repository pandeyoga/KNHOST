"""LN-090 T02/T03 — pesanan pengganti nyata untuk retur tukar barang (KLR-03/04/05, owner 2026-10-19).

- Kewajiban pengganti = qty AKTUAL hasil QC (accepted_qty) dalam yard (yard = source of truth).
- Retur diselesaikan dulu sebagai Store Credit (Credit Note harga transaksi awal) → saldo customer.
- Pesanan pengganti = SO biasa (alokasi, QC, picking, SJ, POD memakai alur yang sama) dengan harga yang sama
  dengan nilai returnya (`harga_berlaku`; harga khusus sekali pakai yang tertaut ke retur), pajak dan flag QC mengikuti SO awal.
- Saldo retur dipakai ke SO pengganti: pengganti LEBIH → selisih tetap ditagih; KURANG → sisa saldo
  tetap milik customer (boleh dipakai atau di-refund lewat alur saldo).
"""
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import atomic_claim as saga
from services import baris_pesanan
from services import price_approval_service as pas
from services import return_state as st
from services.book_date import hari_ini
from services.kunci_uang_retur import klaim_uang, terputus, uang_retur_terkunci
from services.niat import _pesan

QC_UNIT = "yard"
AKSI = "sales_return_replacement_order"
logger = logging.getLogger(__name__)


async def _yard_factor(prod: Dict[str, Any]) -> float:
    """Qty satuan dasar per 1 yard."""
    from services.roll_service import to_base_qty
    if (prod.get("base_unit") or "").lower() == QC_UNIT:
        return 1.0
    return float(await to_base_qty(prod, 1.0, QC_UNIT))


async def _sold_grade(it: Dict[str, Any], return_id: str = "") -> str:
    """Grade saat dijual. UAT 23 Okt — penyelesaian Store Credit menurunkan grade roll ke hasil QC (mis. A→B) tanpa
    `regraded_from`, sehingga pengganti dulu mencari stok grade B (tidak ada) padahal pelanggan membeli grade A.
    Urutan sumber: `return_history[retur ini].grade_before` → `regraded_from` → grade roll (`return_restore` tidak dipakai:
    tidak menyebut retur mana, bisa milik retur lain atas roll yang sama)."""
    ids = it.get("roll_ids") or []
    async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "grade": 1, "regraded_from": 1, "return_history": 1}):
        hist = next((h for h in reversed(r.get("return_history") or [])
                     if return_id and h.get("return_id") == return_id), None) or {}
        g = hist.get("grade_before") or r.get("regraded_from") or r.get("grade") or ""
        if g:
            return g
    return it.get("grade") or ""


def _exchange_rolls(ret: Dict[str, Any]) -> Dict[str, float]:
    """UAT 23 Okt — penyelesaian per roll: roll Tukar Barang yang BELUM dibuatkan pengganti → qty aktual QC."""
    menunggu = set(st.roll_menunggu_pengganti(ret))   # G6-C — satu arti dengan antrean meja
    out: Dict[str, float] = {}
    for it in ret.get("items", []):
        res = (it.get("inspection") or {}).get("roll_results") or {}
        for rid in it.get("roll_ids") or []:
            if rid in menunggu:
                o = ret["roll_outcomes"][rid]
                out[rid] = float(o.get("qty_stock") or (res.get(rid) or {}).get("actual_qty") or 0)
    return out


async def _nilai_dikreditkan(ret: Dict[str, Any]) -> Dict[str, List[float]]:
    """{produk: [jumlah, nilai tanpa PPN, nilai termasuk PPN]} barang tukar yang SUDAH dikreditkan nota returnya. Kosong bila
    notanya belum terbit."""
    out: Dict[str, List[float]] = {}

    def tambah(pid: str, qty: float, net: float, cn: Dict[str, Any]) -> None:
        gross = float(cn.get("gross_amount") or 0)
        dasar = gross - float(cn.get("ppn_amount") or 0)
        x = out.setdefault(pid, [0.0, 0.0, 0.0])
        for i, v in enumerate((qty, net, net * gross / dasar if dasar > 0 else net)):
            x[i] += v

    nota = [c async for c in db.credit_notes.find({"return_id": ret.get("id"), "status": {"$ne": "void"}}, {"_id": 0})]
    if ret.get("roll_outcomes"):
        per = {c.get("settlement_id"): c for c in nota}
        ex = _exchange_rolls(ret)
        for it in ret.get("items") or []:
            for rid in it.get("roll_ids") or []:
                o = ret["roll_outcomes"].get(rid) or {}
                if rid in ex and per.get(o.get("settlement_id")):
                    tambah(it.get("product_id"), ex[rid], float(o.get("credit_amount") or 0), per[o["settlement_id"]])
        return out
    for cn in nota:
        if not cn.get("settlement_id"):
            for ln in cn.get("lines") or []:
                tambah(ln.get("product_id"), float(ln.get("quantity") or 0), float(ln.get("line_total") or 0), cn)
    return out


async def obligation(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Barang yang wajib diganti beserta harganya (`unit_price_base`: per satuan dasar, tanpa PPN). Harganya = nilai yang
    dikreditkan ke pelanggan untuk barang itu (`harga_berlaku`, dipakai nota returnya); bila harga pesanan asal turun lagi
    sesudah itu, harga yang sekarang. Barang yang sama tidak pernah menimbulkan tagihan."""
    from services import harga_berlaku as hb
    order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
    per_roll = await hb.harga_pesanan(order) if baris_pesanan.ada_kembar(order) else {}
    tertinggi = {pid: max(b[1] for b in isi) for pid, isi in hb.baris_berlaku(await hb.pesanan_berlaku(order)).items()}
    kredit = await _nilai_dikreditkan(ret)
    ex = _exchange_rolls(ret) if ret.get("roll_outcomes") else None
    rows = []
    for it in ret.get("items", []):
        pid, insp = it.get("product_id"), it.get("inspection") or {}
        if ex is not None:   # per roll: hanya roll Tukar Barang (qty aktual QC) yang menjadi kewajiban pengganti
            rids = [r for r in it.get("roll_ids") or [] if r in ex]
            if not rids:
                continue
            base_qty, res = sum(ex[r] for r in rids), insp.get("roll_results") or {}
            isi = {"grade": "/".join(sorted({(res.get(r) or {}).get("grade", "") for r in rids} - {""})), "roll_ids": rids,
                   "sold_grade": await _sold_grade({**it, "roll_ids": rids}, ret.get("id", ""))}
        else:
            if it.get("settle_outcome") == "reject":
                continue
            base_qty = float(insp.get("accepted_qty", it.get("quantity_returned", 0)) or 0)
            isi = {"grade": insp.get("grade", ""), "sold_grade": await _sold_grade(it, ret.get("id", ""))}
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
        try:
            f, conv_err = await _yard_factor(prod), ""
        except Exception as e:  # noqa: BLE001 — faktor yard belum ada di master produk/UoM
            f, conv_err = 0.0, str(getattr(e, "detail", e))
        rids = isi.get("roll_ids") or it.get("roll_ids") or []
        price = hb.harga_item(per_roll, {"product_id": pid, "roll_ids": rids}) if any(r in per_roll for r in rids) else tertinggi.get(pid, 0.0)
        qty_k, net_k, _g = kredit.get(pid) or (0.0, 0.0, 0.0)
        if qty_k > 0:
            price = min(price, net_k / qty_k) if price > 0 else net_k / qty_k
        rows.append({"product_id": pid, "product_name": it.get("product_name", ""), "unit_base": prod.get("base_unit", ""),
                     "qty_base": round(base_qty, 4), "qty_yard": round(base_qty / f, 2) if f else None,
                     "conversion_error": conv_err, **isi, "unit_price_base": round(price, 4), "value": round(base_qty * price, 2)})
    return rows


def _pajak_asal(order: Dict[str, Any]) -> Dict[str, Any]:
    """Pengganti memakai pajak pesanan asal: dengan aturan yang berbeda, barang yang sama kembali menimbulkan tagihan."""
    from services.tax_config_service import potret_dokumen
    return {**{k: order.get(k) or "" for k in ("tax_override", "tax_override_reason", "tax_override_by")},
            "tax_snapshot": potret_dokumen(order)}


async def _harga_pengganti(ret: Dict[str, Any], order: Dict[str, Any], obl: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
    """{produk: harga di pesanan pengganti}. Harga pesanan dua angka di belakang koma dan PPN-nya dibulatkan; bila untuk
    jumlah yang sama totalnya masih melewati nilai yang dikreditkan, harganya diturunkan sampai tidak melewati."""
    from services import harga_berlaku as hb
    from services.config_service import compute_order_pricing
    termasuk = 1 + hb.rasio_ppn(order) if order.get("ppn_mode") == "included" else 1.0
    harga = {pid: round(x["unit_price_base"] * termasuk, 2) for pid, x in obl.items()}
    kredit = await _nilai_dikreditkan(ret)
    qty = {pid: round(float(x.get("qty_base") or 0), 2) for pid, x in obl.items()}
    if not all(kredit.get(pid, [0.0])[0] > 0 and q > 0 for pid, q in qty.items()):
        return harga
    batas = sum(g if abs(q - qty[pid]) <= 0.01 else g / q * qty[pid] for pid, (q, _n, g) in kredit.items() if pid in qty)
    pajak, terbanyak = _pajak_asal(order), max(qty, key=qty.get)
    for _ in range(5):
        hitung = await compute_order_pricing([{"product_id": p, "price": harga[p], "quantity": qty[p]} for p in qty],
                                             ret.get("entity_id", ""), 0, tax_override=pajak["tax_override"] or None,
                                             snapshot=pajak["tax_snapshot"])
        lebih = round(hitung["grand_total"] - batas, 2)
        if lebih <= 0.01:
            break
        harga[terbanyak] = round(harga[terbanyak] - max(math.ceil(lebih / qty[terbanyak] * 90) / 100, 0.01), 2)
    return harga


def _periksa(ret: Dict[str, Any]) -> None:
    if ret.get("roll_outcomes"):   # UAT 23 Okt — penyelesaian per roll: roll Tukar Barang yang belum dibuatkan pengganti
        if not st.menunggu_pengganti(ret):
            raise ValueError("Tidak ada roll Tukar Barang yang menunggu pesanan pengganti.")
        return
    if ret.get("return_type") != "penggantian":
        raise ValueError("Pesanan pengganti hanya untuk retur jenis 'penggantian' (tukar barang).")
    if ret.get("status") != "credit_settled":
        raise ValueError("Selesaikan retur sebagai Saldo pelanggan dulu (QC selesai); nilainya dipakai pesanan pengganti.")
    if ret.get("replacement_order_id"):
        raise ValueError(f"Pesanan pengganti sudah dibuat: {ret.get('replacement_order_number')}")


@uang_retur_terkunci
async def buat(return_id: str, items: List[Dict[str, Any]], request, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pintu tombol "Buat pesanan pengganti". Id pesanannya ditetapkan sebelum apa pun ditulis dan ikut di niat kunci retur
    (`services/niat.py`), jadi pembuatan yang servernya mati bisa diteruskan penyapu, tombol Lanjutkan, atau tombol yang
    sama: pesanan yang sudah lahir dipakai lagi, bukan dibuat kedua kali."""
    ret = await _teruskan(return_id, actor)
    if ret.get("_pengganti"):
        return ret["_pengganti"]
    _periksa(ret)
    syarat = {"exchange_pending": True} if ret.get("roll_outcomes") else {"replacement_order_id": {"$in": [None, ""]}}
    order_id = new_id("so")
    kunci = await klaim_uang(return_id, AKSI, niat={"order_id": order_id, "pelaku": _ringkas(actor)},
                             actor=actor.get("name", ""), precondition=syarat)
    return await _jaga(kunci, order_id, lambda: create(kunci, items, request, actor, order_id=order_id))


def _ringkas(actor: Dict[str, Any]) -> Dict[str, Any]:
    return {k: actor.get(k) for k in ("id", "name", "role") if actor.get(k)}


async def _jaga(ret: Dict[str, Any], order_id: str, kerja) -> Dict[str, Any]:
    """Kerjakan di bawah klaim yang sudah dipegang. Gagal sebelum pesanannya lahir → kuncinya dilepas (tidak ada yang
    terjadi); gagal sesudahnya → kuncinya tertahan beserta sebabnya, supaya diteruskan, bukan dibuat lagi."""
    token = (ret.get(saga.LOCK) or {}).get("token", "")
    try:
        out = await kerja()
    except Exception as exc:
        if await db.sales_orders.find_one({"id": order_id}, {"_id": 1}):
            await saga.mark_failed("sales_returns", ret["id"], _pesan(exc))
        else:
            await saga.release("sales_returns", ret["id"], token)
        raise
    await saga.release("sales_returns", ret["id"], token)
    return out


async def lanjutkan(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: pembuatan pengganti yang servernya mati di tengah."""
    pelaku = ((doc.get(saga.LOCK) or {}).get("niat") or {}).get("pelaku") or {}
    return await _lanjutkan(doc["id"], {**aktor, **pelaku})


@uang_retur_terkunci
async def _lanjutkan(return_id: str, aktor: Dict[str, Any]) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
    if not terputus(ret, (AKSI,)):
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau sudah tuntas. Muat ulang sebentar lagi.")
    return await _teruskan(return_id, aktor)


async def _teruskan(return_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tuntaskan pembuatan pengganti retur ini yang terputus (di bawah kunci pesanan asal, jadi prosesnya pasti sudah mati),
    juga bila kuncinya sudah dilepas orang. Mengembalikan returnya; `_pengganti` = hasil bila pesanannya ternyata sudah
    lahir. Belum lahir → roll yang sempat dicadangkan dilepas, kuncinya dibuka, dan penggantinya boleh dibuat lagi."""
    from services import niat as _niat
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
    kunci = (ret.get(saga.LOCK) or {}) if terputus(ret, (AKSI,)) else {}
    async for n in db[_niat.COLL].find({"jenis": "sales_order", "gl_status": {"$in": ["pending", "failed"]},
                                        "isi.pengganti_retur": return_id}, {"_id": 0, "id": 1}):
        await _niat.lanjutkan(n["id"], paksa=True)
    so = await _yang_sudah_lahir(ret, (kunci.get("niat") or {}).get("order_id") or "")
    if so:
        pelaku = _ringkas(actor)
        dok = await klaim_uang(return_id, AKSI, niat={"order_id": so["id"], "pelaku": pelaku}, actor=actor.get("name", ""))
        ret["_pengganti"] = await _jaga(dok, so["id"], lambda: _tuntaskan(dok, so["id"], actor))
        return {**(await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}), "_pengganti": ret["_pengganti"]}
    if kunci:
        await _tutup_izin_harga(return_id)
        await saga.release("sales_returns", return_id, kunci.get("token") or "")
        ret.pop(saga.LOCK, None)
    return ret


MATI = {"$nin": ["cancelled", "expired", "rejected"]}


async def pengganti_hidup(ret: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pesanan pengganti retur ini yang masih berjalan: selama ada, returnya tidak boleh dibalik (toko akan memegang roll lama
    sekaligus menerima penggantinya). Saldonya saja tidak cukup diperiksa: nota Tukar Barang bisa habis memotong tagihan."""
    return await db.sales_orders.find_one({"replacement_for_return.return_id": ret["id"], "status": MATI}, {"_id": 0, "id": 1, "number": 1})


async def _yang_sudah_lahir(ret: Dict[str, Any], order_id: str) -> Optional[Dict[str, Any]]:
    """Pesanan pengganti retur ini yang sudah tersimpan tetapi belum tuntas: yang disebut niatnya, atau yang membawa tautan
    / izin harga retur ini tetapi belum tercatat di returnya (kuncinya sempat dilepas, atau lahir sebelum niat dicatat)."""
    if order_id:
        so = await db.sales_orders.find_one({"id": order_id, "status": MATI}, {"_id": 0})
        if so:
            return so
    if not st.menunggu_pengganti(ret):
        return None
    tercatat = [ret.get("replacement_order_id") or "", *(x.get("order_id") for k in ("replacement_orders", "replacement_history")
                                                         for x in ret.get(k) or [])]
    izin = await db.price_approvals.distinct("id", {"customer_id": ret.get("customer_id"), "replacement_return_id": ret["id"]})
    return await db.sales_orders.find_one(
        {"customer_id": ret.get("customer_id"), "id": {"$nin": tercatat}, "status": MATI,
         "$or": [{"replacement_for_return.return_id": ret["id"]}, {"items.price_approval_id": {"$in": izin}}]}, {"_id": 0})


async def _tutup_izin_harga(return_id: str) -> None:
    """Harga khusus pengganti sekali pakai: tidak boleh dipakai pesanan lain."""
    await db.price_approvals.update_many({"replacement_return_id": return_id, "scope": {"$ne": "order"}},
                                         {"$set": {"scope": "order", "valid_until": now_iso()}})


async def create(ret: Dict[str, Any], items: List[Dict[str, Any]], request, actor: Dict[str, Any],
                 order_id: str = "") -> Dict[str, Any]:
    """Isi pembuatan pengganti; pemanggilnya (`buat`) memegang kunci pesanan asal dan klaim returnya."""
    from routers.sales_orders import create_order
    from schemas import SalesOrderCreate
    from services import versi_warna
    _periksa(ret)
    order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
    customer = await db.customers.find_one({"id": ret.get("customer_id")}, {"_id": 0}) or {}
    obl = {r["product_id"]: r for r in await obligation(ret)}
    harga = await _harga_pengganti(ret, order, obl)
    lines, approvals = [], []
    until = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    for it in items or []:
        pid, qty_yard = it.get("product_id"), float(it.get("qty_yard") or 0)
        if pid not in obl:
            raise ValueError("Pengganti wajib artikel/warna yang sama dengan barang yang diretur.")
        if qty_yard <= 0:
            raise ValueError("Qty pengganti (yard) harus > 0")
        if obl[pid]["conversion_error"]:
            raise ValueError(obl[pid]["conversion_error"])
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
        # Jumlah yang ditawarkan layar (dibulatkan ke yard) = jumlah yang diretur, bukan hasil konversi bolak-balik.
        sama = abs(qty_yard - float(obl[pid].get("qty_yard") or 0)) < 0.005 and obl[pid].get("qty_base")
        qty_base = round(float(obl[pid]["qty_base"]) if sama else qty_yard * await _yard_factor(prod), 2)
        appr = pas.build_doc(customer=customer, product=prod, entity_id=ret.get("entity_id", ""),
                             requested_price=harga[pid], requester=actor, status="approved",
                             reason=f"Harga transaksi asal untuk pengganti retur {ret.get('number', '')}",   # KLR-05 — kode keputusan tidak tampil
                             valid_until=until, source="return_replacement",
                             extra={"replacement_return_id": ret["id"], "approved_by_name": "Sistem (harga transaksi asal)",
                                    "decided_at": now_iso()})
        approvals.append(appr)
        lines.append({"product_id": pid, "quantity": qty_base, "unit": prod.get("base_unit") or "yard",
                      "price_approval_id": appr["id"], "required_grade": obl[pid].get("sold_grade", "")})
    if not lines:
        raise ValueError("Minimal satu baris pengganti")
    qc_mode = (order.get("qc_request") or {}).get("mode") or "none"
    method = (order.get("fulfillment_method") or "kirim").strip().lower()
    # Cek UI UAT v3 (S15) — SO asal tunai: saldo retur tak bisa dipakai di order tanpa piutang → pelanggan ditagih ulang
    # penuh untuk barang tukar. Pengganti memakai CBD: saldo retur melunasi di muka, selisih dibayar sebelum kirim.
    from services.customer_service import NON_AR_METHODS, order_payment_method
    term = "CBD" if order_payment_method(order) in NON_AR_METHODS else order.get("payment_term_code", "")
    payload = SalesOrderCreate(customer_id=ret["customer_id"], shipping_address_id=order.get("shipping_address_id", ""),
                               items=lines, entity_id=ret.get("entity_id", ""), qc_request=qc_mode,
                               qc_sample_pct=float((order.get("qc_request") or {}).get("sample_pct") or 10),
                               fulfillment_method=method,
                               # G1-D — kota & tempat ambil pesanan asal ikut; dulu jatuh ke lokasi bawaan PT.
                               fulfillment_city=order.get("fulfillment_city") or "",
                               fulfillment_site_id=order.get("fulfillment_site_id") or "",
                               # Cek UI UAT v3 (S15) — SO asal "ambil sendiri": pengganti dulu gagal (tanggal ambil kosong).
                               pickup_date=(hari_ini() + timedelta(days=1)).isoformat() if method == "ambil" else "",
                               payment_term_code=term,
                               lot_choice="split",   # G1-D — toko wajib satu lot: sisanya menunggu persetujuan toko
                               versi_approval=versi_warna.penyetuju_asal(order))   # VP-3 — versinya sama dengan barang yang diretur
    # PLG-T10 (KP-5, Review Focus 2) — pengganti = LANJUTAN pesanan asal: penjaga pesanan tidak memeriksa PT pengelola
    # dan pemegang toko (toko yang sudah pindah PT/sales tetap mendapat penggantinya di PT pesanan asal).
    from services.customer_order_guard import PENGGANTI_RETUR, pesanan_lanjutan
    warisan = {"id": order_id, "pajak": _pajak_asal(order), "niat": {"pengganti_retur": ret["id"]},
               "isi": await _tautan(ret, order, list(obl.values()))}
    try:
        for appr in approvals:
            await pas.insert(appr)
        with pesanan_lanjutan(PENGGANTI_RETUR, warisan):
            so = await create_order(payload, request)
    finally:   # harga khusus sekali pakai: tak bisa dipakai SO lain
        await _tutup_izin_harga(ret["id"])
    return await _tuntaskan(ret, so["id"], actor)


async def _tautan(ret: Dict[str, Any], order: Dict[str, Any], obl: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"replacement_for_return": {"return_id": ret["id"], "return_number": ret.get("number", ""), "obligation": obl},
            **await _pemilik_asal(order)}


async def _tuntaskan(ret: Dict[str, Any], so_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah sesudah pesanan penggantinya tersimpan: izin harganya ditutup, saldo retur dipakai, returnya mencatat
    penggantinya. Aman diulang: tiap langkah melihat dulu yang sudah tertulis."""
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0}) or {}
    izin = [it["price_approval_id"] for it in so.get("items") or [] if it.get("price_approval_id")]
    await _tutup_izin_harga(ret["id"])
    await db.price_approvals.update_many({"id": {"$in": izin}}, {"$set": {"so_id": so_id}})
    if not so.get("replacement_for_return"):   # lahir sebelum tautannya ikut tersimpan
        asal = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
        await db.sales_orders.update_one({"id": so_id}, {"$set": {**await _tautan(ret, asal, await obligation(ret)),
                                                                  "updated_at": now_iso()}})
    from services.customer_activity import segarkan_pesanan   # PLG-T6 — pengganti retur bukan belanja
    await segarkan_pesanan(so_id)
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0}) or so
    obl = (so.get("replacement_for_return") or {}).get("obligation") or []
    summary = ret.get("replacement_summary") or {}
    if so_id not in (ret.get("replacement_order_id"), *(x.get("order_id") for x in ret.get("replacement_orders") or [])):
        applied = await _apply_credit(ret, so, actor)
        summary = _summary(obl, so, applied)
        nomor = so.get("number", "")
        upd: Dict[str, Any] = {"replacement_order_id": so_id, "replacement_order_number": nomor,
                               "replacement_summary": summary, "updated_at": now_iso()}
        push: Dict[str, Any] = {}
        if ret.get("roll_outcomes"):
            diganti = [r for x in obl for r in x.get("roll_ids") or []]
            sisa = {**ret, "replaced_roll_ids": [*(ret.get("replaced_roll_ids") or []), *diganti]}
            upd.update({"exchange_pending": bool(st.roll_menunggu_pengganti(sisa)),
                        "exchange_credit_open": round(max(float(ret.get("exchange_credit_open") or 0) - float(applied.get("applied") or 0), 0.0), 2)})
            push = {"$addToSet": {"replaced_roll_ids": {"$each": diganti}},
                    "$push": {"replacement_orders": {"order_id": so_id, "order_number": nomor, "at": now_iso(),
                                                     "credit_applied": applied.get("applied", 0.0)}}}
        from dependencies import audit   # sebelum returnya mencatat: mati di antaranya = jejak dobel, bukan jejak hilang
        await audit((actor or {}).get("name", "") or "system", "sales_return_replacement_order", "sales_return", ret["id"],
                    {"order": {"id": so_id, "number": nomor}, "summary": summary})
        await db.sales_returns.update_one({"id": ret["id"]}, {"$set": upd, **push})
    from services import doc_refs_service as refs
    await refs.safe_link(("sales_order", so_id), ("sales_return", ret["id"]), "parent", note="pesanan pengganti retur")
    return {"order": {"id": so_id, "number": so.get("number", "")}, "summary": summary}


async def _pemilik_asal(order: Dict[str, Any]) -> Dict[str, Any]:
    """PLG-T10 (Review Focus 2) — pemilik angka pesanan pengganti = pesanan ASAL: tim, sales pesanan, nama sales, dan
    potret atribusi (pesanan asal tanpa potret → rantai dengan pemilik toko pada tanggal pesanan asal,
    `atribusi_sales.atribusi_pesanan`). Dulu pengganti mewarisi tim pemegang toko SEKARANG, jadi toko yang sudah pindah
    sales/PT memindahkan pengganti ke pemegang baru."""
    if not order.get("id"):
        return {}
    from services.atribusi_sales import atribusi_pesanan
    atr = (await atribusi_pesanan([order]))[order["id"]]
    return {"sales_team": order.get("sales_team") or [], "sales_id": order.get("sales_id"),
            "sales_name": order.get("sales_name") or "",
            "sales_attribution": [{"sales_id": sid, "split": round(sp, 6)} for sid, sp in atr]}


async def _apply_credit(ret: Dict[str, Any], so: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Saldo retur → pesanan pengganti (otomatis, tanpa klik). R18-a (pengendali, 26 Nov): penebusan ini memakai sumber
    `SUMBER_RETUR_PENGGANTI` — dikecualikan dari pagar lapor bayar B3 (saldo milik pelanggan dari retur yang sudah diputus,
    bukan klaim bayar sales), dan `store_credit_service.redeem` memeriksa ulang tahan bayar pesanan sesudahnya
    (`clear_if_paid`, R4). Gagal → SO tetap sah, saldo bisa dipakai manual; galatnya dicatat (log + jejak audit retur
    `sales_return_replacement_credit_failed`) dan tampil di ringkasan pengganti."""
    from services import store_credit_service as sc
    if ret.get("roll_outcomes"):   # per roll: saldo yang terbit dari roll Tukar Barang (bukan saldo cutloss/diskon)
        info = {"issued": float(ret.get("exchange_credit_open") or 0), "basis": "per_roll",
                "balance": await sc.balance(ret["customer_id"], ret.get("entity_id", ""))}
    else:
        info = await sc.issued_from_return(ret["id"])
    dasar = {"issued": float(info.get("issued") or 0), "basis": info.get("basis", "")}

    async def dipakai() -> Optional[Dict[str, Any]]:
        return await db.store_credit_redemptions.find_one(
            {"ref_type": "sales_return_replacement", "ref_id": ret["id"], "allocations.order_id": so["id"],
             "status": {"$ne": "void"}}, {"_id": 0})

    lama, pesan, r = await dipakai(), "", {}   # pemakaian yang servernya mati di tengah: diteruskan, bukan diulang
    amount = float((lama or {}).get("requested_amount") or 0) or round(
        min(dasar["issued"], float(info.get("balance") or 0), float(so.get("grand_total") or 0)), 2)
    if amount <= 0:
        return {"applied": 0.0, **dasar,
                "error": "Saldo retur tidak tersedia" + (" — nilai tukar sudah memotong tagihan SO asal yang belum lunas"
                                                         if info.get("basis") == "per_roll" else "")}
    try:
        r = await sc.lanjutkan_tebus(lama["id"], actor) if lama else await sc.redeem(
            customer_id=ret["customer_id"], entity_id=ret.get("entity_id"), amount=amount,
            allocations=[{"order_id": so["id"], "amount": amount}], actor=actor,
            note=f"Saldo retur {ret.get('number', '')} untuk pesanan pengganti",
            ref_type="sales_return_replacement", ref_id=ret["id"], ref_number=ret.get("number", ""),
            sumber=sc.SUMBER_RETUR_PENGGANTI)
    except Exception as e:  # noqa: BLE001 — SO tetap sah; saldo dapat dipakai manual
        pesan = str(getattr(e, "detail", None) or e)
        logger.warning("[pengganti retur] saldo retur %s ke pesanan pengganti %s gagal diterapkan: %s",
                       ret.get("number") or ret.get("id"), so.get("number") or so.get("id"), pesan)
        try:
            from dependencies import audit
            await audit((actor or {}).get("name", "") or "system", "sales_return_replacement_credit_failed",
                        "sales_return", ret["id"], {"order_id": so.get("id", ""), "order_number": so.get("number", ""),
                                                    "amount": amount, "error": pesan[:500]})
        except Exception as err:  # noqa: BLE001 — jejak gagal tidak boleh menggagalkan pengganti
            logger.error("[pengganti retur] jejak audit galat saldo retur %s gagal ditulis: %s", ret.get("id"), err)
        r = await dipakai() or {}   # saldonya bisa sudah terpakai walau langkah sesudahnya gagal
        if r.get("status") != "posted":
            return {"applied": 0.0, **dasar, "error": pesan}
    return {"applied": round(float(r.get("applied_amount") or amount), 2), **dasar, "redemption_number": r.get("number", ""),
            "released_order_ids": r.get("released_order_ids") or [], **({"error": pesan} if pesan else {})}


async def _pakai_saldo(order_id: str) -> List[Dict[str, Any]]:
    """Pemakaian saldo pelanggan yang masih berlaku dan seluruhnya untuk pesanan ini. Pemakaian yang juga membayar pesanan
    lain tidak ikut: membatalkannya akan membuka lagi tagihan pesanan lain itu."""
    return [r async for r in db.store_credit_redemptions.find(
        {"allocations.order_id": order_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "allocations.order_id": 1})
        if {a.get("order_id") for a in r.get("allocations") or []} == {order_id}]


async def kembalikan_saldo(so: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> None:
    """G6-C — pesanan pengganti AKAN dibatalkan/kedaluwarsa: saldo retur yang dipakainya dikembalikan dulu, selagi
    pesanannya masih hidup dan sebelum roll atau statusnya disentuh. Sesudah batal terlambat: uang di pesanan mati menjadi
    titipan (`uang_muka_pesanan_batal_ke_titipan`), bukan saldo yang bisa dipakai pengganti berikutnya. Gagal → 409,
    pesanannya tidak jadi dibatalkan dan bisa diulang. Uang selain saldo tidak disentuh. Aman diulang."""
    from fastapi import HTTPException
    from services import store_credit_service as sc
    if not so.get("replacement_for_return"):
        return
    for red in await _pakai_saldo(so["id"]):
        try:
            await sc.reverse_redemption(red["id"], reason=f"SO pengganti {so.get('number', '')} {alasan}", actor=actor)
        except Exception as exc:  # noqa: BLE001 — satu galat yang bisa dibaca; rinciannya di log
            d = getattr(exc, "detail", "")
            if isinstance(d, dict):   # mis. saldo pelanggan sedang dipakai proses lain: jawaban sementara diteruskan
                raise
            logger.error("[pengganti retur] saldo pesanan %s gagal dikembalikan: %s", so.get("number") or so["id"], exc)
            raise HTTPException(status_code=409, detail=(
                f"Pesanan {so.get('number', '')} belum dibatalkan karena saldo retur yang dipakainya belum bisa "
                f"dikembalikan. {d or 'Coba lagi; bila tetap gagal, hubungi Finance.'}")) from exc


async def on_replacement_cancelled(so: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """SO pengganti SUDAH batal/kedaluwarsa (saldonya sudah dikembalikan `kembalikan_saldo`) → tautannya dilepas dan retur
    boleh membuat pengganti baru. Aman diulang."""
    rid = (so.get("replacement_for_return") or {}).get("return_id")
    if rid:
        ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0, "roll_outcomes": 1, "replacement_orders": 1,
                                                            "replaced_roll_ids": 1, "exchange_credit_open": 1,
                                                            "replacement_history": 1, "replacement_order_id": 1}) or {}
        # G6-C — tukar bertahap: pengganti lain yang masih hidup tetap tertaut
        tertaut = ret.get("replacement_orders") or []
        if so["id"] not in {ret.get("replacement_order_id"), *(x.get("order_id") for x in tertaut)}:
            return
        batal = {so["id"], *(x.get("order_id") for x in ret.get("replacement_history") or [])}
        sisa = next((x for x in reversed(tertaut) if x.get("order_id") not in batal), {})
        per_roll: Dict[str, Any] = {}
        if ret.get("roll_outcomes"):   # UAT 23 Okt — roll Tukar Barang kembali menunggu pengganti, saldo tukar pulih
            rep = next((x for x in ret.get("replacement_orders") or [] if x.get("order_id") == so["id"]), {})
            pulih = 0.0 if await _pakai_saldo(so["id"]) else float(rep.get("credit_applied") or 0)
            obl_rolls = [r for r in (so.get("replacement_for_return") or {}).get("roll_ids") or []] or \
                [r for x in (so.get("replacement_for_return") or {}).get("obligation") or [] for r in x.get("roll_ids") or []]
            per_roll = {"exchange_pending": True,
                        "exchange_credit_open": round(float(ret.get("exchange_credit_open") or 0) + pulih, 2),
                        "replaced_roll_ids": [r for r in ret.get("replaced_roll_ids") or [] if r not in set(obl_rolls)]}
        await db.sales_returns.update_one({"id": rid, "replacement_history.order_id": {"$ne": so["id"]}}, {
            "$set": {"replacement_order_id": sisa.get("order_id") or "", "replacement_order_number": sisa.get("order_number") or "",
                     "updated_at": now_iso(), **per_roll},
            "$unset": {"replacement_summary": ""},
            "$push": {"replacement_history": {"order_id": so["id"], "order_number": so.get("number", ""),
                                              "cancelled_at": now_iso(), "by": actor.get("name", "")}}})


def _summary(obl: List[Dict[str, Any]], so: Dict[str, Any], applied: Dict[str, Any]) -> Dict[str, Any]:
    issued = float(applied.get("issued") or 0)
    # Per roll: saldo tukar bisa memang 0 (nilai tukar memotong tagihan SO asal) — jangan jatuh ke nilai kewajiban.
    credit = round(issued if applied.get("basis") == "per_roll" else (issued or sum(r["value"] for r in obl)), 2)
    total = round(float(so.get("grand_total") or 0), 2)
    diff = round(total - float(applied.get("applied") or 0), 2)
    return {"obligation_yard": round(sum(r["qty_yard"] or 0 for r in obl), 2), "obligation_value": credit,
            "replacement_total": total, "credit_applied": applied.get("applied", 0.0),
            "to_bill": max(diff, 0.0), "remaining_credit": round(max(credit - float(applied.get("applied") or 0), 0.0), 2),
            "credit_error": applied.get("error", ""), "redemption_number": applied.get("redemption_number", ""),
            "rule": "Lebih → selisih ditagih (harga asal); kurang → sisa saldo customer (pakai/refund)."}
