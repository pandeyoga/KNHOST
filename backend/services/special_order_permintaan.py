"""G1-H — semua permintaan pembelian (PR) sebuah barang pesanan khusus, dari pintu mana pun lahirnya.

* `nilai(od)`: tiap barang pesanan beserta PR-nya, yang masih diminta, yang belum diminta, dan kelebihannya. Panel pemenuhan,
  tombol "Buat PR", dan pembuatan PO membaca hitungan yang sama.
* Membeli lebih dari kebutuhan boleh, tetapi beralasan: `buat_pr` (PR manual) dan `periksa_po` (PR menjadi PO) menahan yang
  belum beralasan. Keduanya memegang kunci barang pesanan (`terkunci`), jadi dua pembelian bersamaan tidak sama-sama lolos.
* G7-T3 — yang dibeli tanpa PR (PO yang diketik, PO yang dinaikkan di atas PR-nya, RFQ) ikut terhitung dan memakai aturan yang sama:
  `beli_langsung`, `di_luar_pr`; alasannya tersimpan di PO itu (`over_need`).
* `lepaskan` dan `khusus_barang`: hanya baris milik barang itu yang dibatalkan atau disetujui; barang lain di PR yang sama tetap
  berjalan (`pr_pisah_service`)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import DEFAULT_ENTITY_ID, now_iso
from db import db
from services import atomic_claim as saga
from services import special_order_fulfillment as ful
from services import uom_rules_service as uomr

logger = logging.getLogger(__name__)
MATI = ("cancelled", "rejected")
ALASAN_MINIMAL = 5
BEDA = 0.01   # selisih pembulatan konversi satuan
JEDA_KUNCI = (0.15, 0.3, 0.6, 1.0, 1.0, 1.5)   # detik; menunggu pembelian lain untuk barang yang sama selesai
KODE = "LEBIH_KEBUTUHAN"


def _angka(x: float) -> str:
    from services.special_order_status import angka
    return angka(x)


# ─── Kunci barang pesanan ────────────────────────────────────────────────────
@asynccontextmanager
async def terkunci(barang: Iterable[Tuple[str, str]], pelaku: str) -> AsyncIterator[None]:
    """Kunci (pesanan khusus, barang) yang sama dengan tombol Realisasi. Menunggu sebentar bila sedang dipakai orang lain."""
    dipegang: List[Tuple[str, str, str]] = []
    try:
        for od_id, key in sorted(set(barang)):
            for jeda in (*JEDA_KUNCI, None):
                try:
                    dipegang.append((od_id, key, await ful._claim(od_id, key, pelaku)))   # noqa: SLF001
                    break
                except ful.FulfillmentConflict:
                    if jeda is None:
                        raise
                    await saga._jeda(jeda)   # noqa: SLF001
        yield
    finally:
        for od_id, key, token in dipegang:
            await ful._release(od_id, key, token)   # noqa: SLF001


# ─── Hitungan per barang ─────────────────────────────────────────────────────
async def ke_satuan(n: Dict[str, Any], it: Dict[str, Any], q: float) -> Optional[float]:
    """Jumlah `q` dalam satuan baris PR → satuan barang pesanan. None = tidak bisa disamakan, tidak ditebak 1:1."""
    if not q or (it.get("unit") or n["unit"]) == n["unit"]:
        return float(q or 0)
    if not n.get("quantity_base"):
        return None
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0}) or {}
    try:
        return await uomr.jumlah_dasar(it, prod, q) * n["quantity"] / n["quantity_base"]
    except uomr.UomRuleError:
        return None


def baris_barang(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris PR milik satu barang pesanan; kosong = PR itu bukan untuk barang ini."""
    kunci, semua = pr.get("source_item_key") or "", pr.get("items") or []
    sama = [it for it in semua if n["product_id"] and it.get("product_id") == n["product_id"]]
    if kunci.endswith("#retired"):
        return []
    if pr.get("source") == "special_order" and pr.get("source_ref_id"):
        if pr["source_ref_id"] != od["id"]:   # pesanan lain yang memesan SKU yang sama
            return []
        if kunci:
            return (sama or semua) if kunci == n["key"] else []
        return sama or (semua if len(od.get("items") or []) <= 1 else [])   # PR lama belum mencatat barangnya
    return sama if n.get("sku_khusus") == od["id"] or pr["id"] == n["state"].get("pr_id") else []


async def _semua_pr(od: Dict[str, Any], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    khusus = [n["product_id"] for n in rows if n["product_id"] and n.get("sku_khusus") == od["id"]]
    ids = [n["state"]["pr_id"] for n in rows if n["state"].get("pr_id")]
    return await db.purchase_requisitions.find(
        {"status": {"$nin": list(MATI)}, "$or": [{"source": "special_order", "source_ref_id": od["id"]}, {"id": {"$in": ids}},
                                                 {"items.product_id": {"$in": khusus}}]}, {"_id": 0}).sort("created_at", 1).to_list(None)


async def _dokumen_mati(prs: List[Dict[str, Any]]) -> set:
    """PO dan order makloon yang sudah batal tetapi catatan realisasinya di PR belum dilepas (data lama)."""
    refs = list({r.get("ref_id") for p in prs for it in p.get("items") or [] for r in it.get("realizations") or [] if not r.get("voided")})
    if not refs:
        return set()
    return {*await db.purchase_orders.distinct("id", {"id": {"$in": refs}, "status": {"$in": list(ful.PO_DEAD)}}),
            *await db.makloon_orders.distinct("id", {"id": {"$in": refs}, "status": {"$in": list(ful.MKO_DEAD)}})}


async def _ringkas_pr(n: Dict[str, Any], pr: Dict[str, Any], baris: List[Dict[str, Any]], docs: Dict[str, Dict[str, Any]], mati: set) -> Dict[str, Any]:
    """Satu PR untuk satu barang: jumlahnya, yang belum menjadi dokumen barang ini (`terbuka`), dan yang sudah menjadi dokumen
    tetapi belum tercatat di pesanan (`lain`)."""
    jumlah, lain = 0.0, 0.0
    rekam: Dict[str, float] = {}
    izin, alasan = 0.0, []
    for it in baris:
        jumlah += await ke_satuan(n, it, float(it.get("quantity") or 0)) or 0.0
        for r in it.get("realizations") or []:
            if not r.get("voided") and r.get("ref_id") not in mati:
                rekam[r.get("ref_id")] = rekam.get(r.get("ref_id"), 0.0) + (await ke_satuan(n, it, float(r.get("qty") or 0)) or 0.0)
        for h in it.get("qty_history") or []:   # menaikkan jumlah baris selalu beralasan
            naik = await ke_satuan(n, it, float(h["lebih"] if "lebih" in h else float(h.get("to") or 0) - float(h.get("from") or 0))) or 0.0
            izin += naik
            alasan += [h.get("reason") or ""] if naik > BEDA else []
    for d in docs.values():   # PR lama tanpa catatan realisasi, atau dokumennya baru tercatat di pesanan
        if d["id"] not in rekam and pr["id"] == d.get("pr_id") or (not rekam and d["id"] == pr.get("po_id")):
            rekam[d["id"]] = float(d.get("quantity") or jumlah)
    tutup = 0.0
    for ref, q in rekam.items():
        d = docs.get(ref)
        if not d:
            lain += q
        else:   # order makloon dianggap memenuhi seluruh barisnya; kekurangan hasilnya diperingatkan tersendiri
            tutup += jumlah if d.get("type") == "mko" else min(q, float(d["quantity"]) if d.get("quantity") is not None else q)
    terbuka = round(max(jumlah - tutup, 0.0), 3)
    lebih = [x for x in pr.get("over_need") or [] if x.get("product_id") == n["product_id"]]
    return {"id": pr["id"], "number": pr.get("number", ""), "status": pr.get("status", ""), "jumlah": round(jumlah, 3),
            "terbuka": terbuka if terbuka > BEDA else 0.0, "lain": round(lain, 3), "jalur": baris[0].get("fulfillment_mode") or "purchase",
            "barang_lain": len(pr.get("items") or []) - len(baris), "izin_lebih": round(max(izin + sum(float(x.get("lebih") or 0) for x in lebih), 0.0), 3),
            "alasan_lebih": [x for x in dict.fromkeys([*(x.get("reason") or "" for x in lebih), *alasan]) if x]}


async def _jumlah_po(n: Dict[str, Any], po: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """(jumlah barang ini di PO yang masih berlaku, bagiannya yang dipesan untuk PR), satuan barang pesanan. None = tidak bisa disamakan."""
    from services.pr_sourcing_service import jumlah_berlaku
    berlaku = alokasi = 0.0
    for it in [i for i in po.get("items") or [] if i.get("product_id") == n["product_id"]]:
        b = await ke_satuan(n, it, jumlah_berlaku(po, it))
        if b is None:
            return None
        berlaku += b
        alokasi += await ke_satuan(n, it, sum(float(a.get("qty") or 0) for a in it.get("pr_allocations") or [])) or 0.0
    return round(berlaku, 3), round(alokasi, 3)


async def di_luar_pr(od: Dict[str, Any], n: Dict[str, Any], po_id: str, tercatat: float) -> float:
    """G7-T3 — jumlah barang ini di satu PO yang tidak berasal dari PR mana pun (PO-nya dinaikkan di atas PR-nya). `tercatat` =
    yang sudah diketahui tercatat di PR. Hanya untuk pesanan pemilik SKU khususnya."""
    if n.get("sku_khusus") != od["id"]:
        return 0.0
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}
    jumlah = await _jumlah_po(n, po)
    if not jumlah or jumlah[0] <= max(tercatat, jumlah[1]) + BEDA:
        return 0.0
    semua = 0.0
    async for p in db.purchase_requisitions.find({"items.realizations.ref_id": po_id}, {"_id": 0, "items": 1}):
        for it in p.get("items") or []:
            if it.get("product_id") == n["product_id"]:
                semua += await ke_satuan(n, it, sum(float(r.get("qty") or 0) for r in it.get("realizations") or []
                                                    if r.get("ref_id") == po_id and not r.get("voided"))) or 0.0
    dasar = max(semua, tercatat, jumlah[1])
    # PO dari PR lama tanpa catatan realisasi: jumlahnya milik PR itu, bukan tambahan.
    return round(jumlah[0] - dasar, 3) if dasar > 0 and jumlah[0] - dasar > BEDA else 0.0


async def _samakan_dok_gabungan(od: Dict[str, Any], n: Dict[str, Any], mati: set) -> None:
    """PO gabungan beberapa PR untuk barang ini: dulu pesanan hanya mencatat jumlah PR pertama, sehingga sisanya tampak belum
    dibeli. Yang dihitung = yang tercatat di semua PR-nya, tidak melebihi jumlah PO yang masih berlaku. G7-T3 — ditambah yang
    dibeli di luar PR; PO tanpa PR dihitung sebesar jumlahnya sekarang."""
    for d in n["active_docs"]:
        if d.get("type") != "po" or d.get("berlaku") is None or d["id"] in mati:
            continue
        tercatat = 0.0
        for _p, baris in n["prs_dok"]:
            for it in baris:
                q = sum(float(r.get("qty") or 0) for r in it.get("realizations") or [] if r.get("ref_id") == d["id"] and not r.get("voided"))
                tercatat += await ke_satuan(n, it, q) or 0.0
        if d.get("pr_id") == "":
            tercatat = d["berlaku"]
        elif d["berlaku"] > tercatat + BEDA:
            d["di_luar_pr"] = await di_luar_pr(od, n, d["id"], tercatat)
            tercatat += d["di_luar_pr"]
        if tercatat > float(d["quantity"] or 0) + BEDA:
            d["quantity"] = round(max(min(tercatat, d["berlaku"]), float(d["quantity"] or 0)), 3)


async def hitung(od: Dict[str, Any], rows: List[Dict[str, Any]], *, timpa: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
    """Isi tiap barang (`rows` = `ful.needs` yang dokumennya sudah diisi). `timpa` = PR yang sedang ditulis, belum tersimpan."""
    semua = [(timpa or {}).get(p["id"], p) for p in await _semua_pr(od, rows)]
    mati = await _dokumen_mati(semua)
    kelompok: Dict[str, List[Dict[str, Any]]] = {}
    for n in rows:
        docs = {d["id"]: d for d in n["active_docs"]}
        n["prs_dok"] = [(p, b) for p, b in ((p, baris_barang(od, n, p)) for p in semua) if b]
        await _samakan_dok_gabungan(od, n, mati)
        n["prs"] = [await _ringkas_pr(n, p, b, docs, mati) for p, b in n["prs_dok"]]
        kelompok.setdefault(n["product_id"] or n["key"], []).append(n)
    tutup_sisa = {ln.get("item_id") for ln in (od.get("closed_short") or {}).get("lines") or []}
    for grup in kelompok.values():   # dua barang ber-SKU sama berbagi PR manual yang sama
        prs = {p["id"]: p for n in grup for p in n["prs"]}
        docs = {d["id"]: d for n in grup for d in n["active_docs"]}
        tanpa_pr = {d["id"]: float(d["quantity"] if d.get("quantity") is not None else grup[0]["quantity"])
                    if d.get("pr_id") not in prs and not any(p.get("po_id") == d["id"] for n in grup for p, _b in n["prs_dok"])
                    else float(d.get("di_luar_pr") or 0) for d in docs.values()}
        lepas = sum(tanpa_pr.values())
        izin_po = {d["id"]: round(min(sum(float(x.get("lebih") or 0) for x in d["over_need"]), tanpa_pr[d["id"]]), 3)
                   for d in docs.values() if d.get("over_need")}
        izin = {**{p["id"]: p["izin_lebih"] for p in prs.values()}, **izin_po}
        ditolak = sum(float(d.get("ditolak") or 0) for d in docs.values())
        butuh = sum(n["quantity"] for n in grup)
        dibeli = sum(p["jumlah"] - p["terbuka"] + p["lain"] for p in prs.values()) + lepas - ditolak
        total = sum(p["jumlah"] for p in prs.values()) + lepas - ditolak
        ditutup = any(x in ("", None) or x in {n["item_id"] for n in grup} for x in tutup_sisa)
        bersama = sum(p["terbuka"] for p in prs.values() if not _milik_sendiri(p["id"], grup))
        for n in grup:
            n["sisa_beli"] = ful._sisa_beli(od, n)   # noqa: SLF001
            kurang = n["sisa_beli"] if n["active_docs"] else n["quantity"]
            sendiri = sum(p["terbuka"] for p in n["prs"] if _milik_sendiri(p["id"], grup))
            ambil = min(bersama, max(kurang - sendiri, 0.0))
            bersama -= ambil
            belum = round(kurang - sendiri - ambil, 3)
            lebih = round(total - butuh, 3)
            n.update({"diminta": round(sendiri + ambil, 3), "belum_diminta": belum if belum > BEDA else 0.0,
                      "lebih": lebih if lebih > BEDA and not ditutup else 0.0,
                      "pengganti": round(min(n["sisa_beli"], sum(float(d.get("ditolak") or 0) for d in n["active_docs"])), 3),
                      "hitungan": {"kebutuhan": butuh, "dibeli": round(dibeli, 3), "total": round(total, 3),
                                   "izin_lebih": round(sum(izin.values()), 3),
                                   "izin_dibeli": [*(p["id"] for p in prs.values() if p["jumlah"] - p["terbuka"] + p["lain"] > BEDA), *izin_po],
                                   "izin_per_pr": {k: v for k, v in izin.items() if v},
                                   "alasan": list(dict.fromkeys([*(a for p in prs.values() for a in p["alasan_lebih"]),
                                                                 *(x.get("reason") or "" for d in docs.values() if izin_po.get(d["id"])
                                                                   for x in d["over_need"])]))}})


def _milik_sendiri(pr_id: str, grup: List[Dict[str, Any]]) -> bool:
    return sum(any(p["id"] == pr_id for p in n["prs"]) for n in grup) == 1


async def nilai(od: Dict[str, Any], *, timpa: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    rows = await ful.needs(od)
    await ful.isi_dokumen(od, rows)
    await hitung(od, rows, timpa=timpa)
    return rows


def kalimat_lebih(n: Dict[str, Any]) -> str:
    """Peringatan di panel pemenuhan dan sesudah PO dibuat; "" = tidak berlebih."""
    if not n.get("lebih"):
        return ""
    h, sat = n["hitungan"], n["unit"]
    belum = round(n["lebih"] - h["izin_lebih"], 3)
    cara = "batalkan PR yang tidak perlu, atau tulis alasannya saat PO dibuat."
    return (f"Dibeli dan diminta {_angka(h['total'])} {sat}, lebih {_angka(n['lebih'])} {sat} dari kebutuhan {_angka(h['kebutuhan'])} {sat}. "
            + (f"Belum ada alasan tertulis: {cara}" if not h["alasan"] else f"Alasan: {'; '.join(h['alasan'])}"
               + (f". {_angka(belum)} {sat} di antaranya belum ada alasannya: {cara}" if belum > BEDA else "")))


# ─── Membeli lebih dari kebutuhan ────────────────────────────────────────────
async def _barang_kena(baris: Iterable[Tuple[str, Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """{pesanan khusus yang masih berjalan: baris yang membeli SKU-nya}. `baris` = (pesanan yang sudah pasti atau "", baris)."""
    from services.special_order_beli import BERJALAN
    out: Dict[str, List[Dict[str, Any]]] = {}
    daftar = list(baris)
    pids = list({it.get("product_id") for od_id, it in daftar if it.get("product_id") and not od_id})
    milik = {p["id"]: p.get("special_order_id") or "" for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "special_order_id": 1}).to_list(None)} if pids else {}
    for od_id, it in daftar:
        od_id = od_id or milik.get(it.get("product_id"), "")
        if od_id and it.get("product_id"):
            out.setdefault(od_id, []).append(it)
    jalan = set(await db.special_orders.distinct("id", {"id": {"$in": list(out)}, "status": {"$in": list(BERJALAN)}})) if out else set()
    return {k: v for k, v in out.items() if k in jalan}


async def _kunci_barang(kena: Dict[str, List[Dict[str, Any]]]) -> List[Tuple[str, str]]:
    out = []
    for od_id, baris in kena.items():
        od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
        produk = {it.get("product_id") for it in baris}
        out += [(od_id, n["key"]) for n in await ful.needs(od) if n["product_id"] in produk]
    return out


def _tolak(od: Dict[str, Any], n: Dict[str, Any], sudah: float, tambah: float, lebih: float, sebutan: str) -> str:
    sat, nama = n["unit"], n["description"] or n["product_name"] or n["product_sku"]
    return (f"{od.get('number')} · {nama}: kebutuhannya {_angka(n['hitungan']['kebutuhan'])} {sat} dan {_angka(sudah)} {sat} {sebutan}. "
            f"Dengan {_angka(tambah)} {sat} ini pembeliannya lebih {_angka(lebih)} {sat}.")


async def _nilai_lebih(kena: Dict[str, List[Dict[str, Any]]], alasan: str, pelaku: str, *, po: bool,
                       dari_pesanan: bool = False) -> List[Dict[str, Any]]:
    """Catatan membeli lebih (`over_need`) untuk baris-baris ini; 409 bila berlebih tanpa alasan. `po`: dibandingkan dengan yang
    sudah menjadi PO dan kelebihan yang sudah beralasan (di PR itu dan di PR yang sudah dibeli); selain itu dengan semua yang sudah dibeli dan diminta."""
    from services.pr_sourcing_service import SourcingError
    alasan, out, tolak = (alasan or "").strip(), [], []
    for od_id, baris in kena.items():
        od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
        rows = {n["product_id"]: n for n in reversed(await nilai(od)) if n["product_id"]}
        for pid in dict.fromkeys(it.get("product_id") for it in baris):
            n = rows.get(pid)
            if not n:
                continue
            tambah = luar = 0.0
            for it in [x for x in baris if x.get("product_id") == pid]:   # negatif = jumlah lama yang digantikan (PO diubah)
                q = await ke_satuan(n, it, abs(float(it["jumlah"]))) or 0.0
                tambah += q if float(it["jumlah"]) >= 0 else -q
                luar += q if it.get("luar") else 0.0
            tambah = round(tambah, 3)
            if tambah <= BEDA:
                continue
            h = n["hitungan"]
            sudah = h["dibeli"] if po else h["total"]
            ikut = {*h["izin_dibeli"], *(it.get("pr_id") for it in baris)}   # alasan di PR yang belum dibeli tidak dipakai PR lain
            lebih = round(sudah + tambah - h["kebutuhan"] - (sum(q for p, q in h["izin_per_pr"].items() if p in ikut) if po else 0.0), 3)
            if lebih <= BEDA:
                continue
            lebih = round(min(lebih, tambah), 3)
            tolak.append(_tolak(od, n, sudah, tambah, lebih, "sudah dibeli" if po else "sudah dibeli atau diminta"))
            out.append({"product_id": pid, "special_order_id": od_id, "special_order_item_key": n["key"], "need": h["kebutuhan"], "unit": n["unit"],
                        "lebih": lebih, "reason": alasan, "by": pelaku, "at": now_iso(), **({"_luar": luar} if luar else {})})
    if out and dari_pesanan:
        raise SourcingError(" ".join(tolak) + " Kurangi jumlah di PR-nya, atau buat PO dari Permintaan Pembelian dengan alasan.")
    if out and len(alasan) < ALASAN_MINIMAL:
        raise HTTPException(status_code=409, detail={
            "code": KODE, "message": " ".join(tolak) + f" Tulis alasan membeli lebih (minimal {ALASAN_MINIMAL} huruf)."})
    return out


async def buat_pr(payload: Any, *, created_by: str, created_by_id: str = "") -> Dict[str, Any]:
    """PR dari halaman Permintaan Pembelian. Barang yang SKU khusus sebuah pesanan: dinilai, dibuat, dan ditautkan selagi barang
    pesanannya terkunci."""
    from services import purchase_requisition_service as pr_svc
    from services import special_order_beli as beli
    baris = [{"product_id": (it.product_id or "").strip(), "unit": (it.unit or "").strip(), "jumlah": float(it.quantity or 0)} for it in payload.items]
    kena = await _barang_kena(("", it) for it in baris)
    if not kena:
        return await pr_svc.create_requisition(payload, created_by=created_by, created_by_id=created_by_id)
    dasar = {p["id"]: p.get("base_unit") for p in await db.products.find(
        {"id": {"$in": [it["product_id"] for it in baris]}}, {"_id": 0, "id": 1, "base_unit": 1}).to_list(None)}
    for it in baris:   # satuan kosong = satuan dasar barang, sama dengan `create_requisition`
        it["unit"] = it["unit"] or dasar.get(it["product_id"]) or ""
    try:
        async with terkunci(await _kunci_barang(kena), created_by):
            lebih = await _nilai_lebih(kena, payload.over_reason, created_by, po=False)
            doc = await pr_svc.create_requisition(payload, created_by=created_by, created_by_id=created_by_id,
                                                  tambahan={"over_need": lebih} if lebih else None)
            await beli.tautkan_pr(doc)
            return doc
    except ful.FulfillmentConflict as exc:
        raise HTTPException(status_code=409, detail="Barang pesanan khusus ini sedang dibeli orang lain. Tunggu sebentar, muat ulang, lalu coba lagi.") from exc


async def _baris_pr(pr_refs: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    out = []
    for ref in pr_refs:
        pr = await db.purchase_requisitions.find_one({"id": ref.get("pr_id")}, {"_id": 0}) or {}
        asal = pr.get("source_ref_id") if pr.get("source") == "special_order" else ""
        pilih = {int(x) for x in ref.get("line_nos") or []}
        out += [(asal or "", {**it, "pr_id": pr["id"], "jumlah": max(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0), 0.0)})
                for k, it in enumerate(pr.get("items") or [], start=1)
                if (it.get("fulfillment_mode") or "purchase") == "purchase" and (not pilih or int(it.get("line_no") or k) in pilih)]
    return out


@asynccontextmanager
async def kunci_beli(pr_refs: List[Dict[str, Any]], pelaku: str, *, dari_pesanan: bool, lain: Iterable[Dict[str, Any]] = ()) -> AsyncIterator[None]:
    """Selama PR menjadi PO: barang pesanan khususnya terkunci (tombol di pesanan sudah memegangnya sendiri). `lain` = barang lain di PO itu."""
    kena = {} if dari_pesanan else await _barang_kena([*await _baris_pr(pr_refs), *(("", it) for it in lain)])
    if not kena:
        yield
        return
    try:
        async with terkunci(await _kunci_barang(kena), pelaku):
            yield
    except ful.FulfillmentConflict as exc:
        raise HTTPException(status_code=409, detail="Barang pesanan khusus ini sedang dibeli orang lain. Tunggu sebentar, muat ulang, lalu coba lagi.") from exc


async def periksa_po(prs: List[Dict[str, Any]], lines_by_pr: Dict[str, List[Dict[str, Any]]], isian: List[Dict[str, Any]], alasan: str, pelaku: str,
                     *, dari_pesanan: bool) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """Dipanggil SEBELUM PO dibuat, dengan jumlah yang benar-benar dibeli (`isian` dari `_lebur`). → ({id PR: catatan membeli lebih yang
    ditulis di PR itu}, catatan milik PO-nya: bagian yang dibeli di atas atau di luar permintaannya)."""
    asal = {p["id"]: p.get("source_ref_id") if p.get("source") == "special_order" else "" for p in prs}
    garis = {(p["id"], it.get("line_no")): it for p in prs for it in lines_by_pr[p["id"]]}
    baris: List[Tuple[str, Dict[str, Any]]] = []
    for m in isian:
        for a in m["pr_allocations"]:
            baris.append((asal[a["pr_id"]] or "", {**garis[(a["pr_id"], a["line_no"])], "pr_id": a["pr_id"], "jumlah": a["qty"]}))
        luar = float(m["quantity"] if m.get("tambahan") else m.get("lebih") or 0)
        if luar > 0:
            induk = next((asal[a["pr_id"]] for a in m["pr_allocations"] if asal[a["pr_id"]]), "")
            baris.append((induk, {k: m.get(k) for k in ("product_id", "unit", "unit_factor", "unit_factor_to")} | {"jumlah": luar, "luar": True}))
    kena = await _barang_kena(baris)
    per_pr: Dict[str, List[Dict[str, Any]]] = {}
    milik_po: List[Dict[str, Any]] = []
    for x in await _nilai_lebih(kena, alasan, pelaku, po=True, dari_pesanan=dari_pesanan) if kena else []:
        di_po = round(min(x.pop("_luar", 0.0), x["lebih"]), 3)
        if di_po > BEDA:
            milik_po.append({**x, "lebih": di_po})
        if x["lebih"] - di_po > BEDA:
            pr_id = next(it["pr_id"] for it in reversed(kena[x["special_order_id"]]) if it.get("product_id") == x["product_id"] and it.get("pr_id"))
            per_pr.setdefault(pr_id, []).append({**x, "lebih": round(x["lebih"] - di_po, 3)})
    return per_pr, milik_po


@asynccontextmanager
async def beli_langsung(baris: List[Tuple[str, Dict[str, Any]]], alasan: str, pelaku: str, *, po: bool = False) -> AsyncIterator[List[Dict[str, Any]]]:
    """G7-T3 — PO yang jumlahnya tidak datang dari tombol PR: selama PO-nya ditulis, barang pesanan khususnya terkunci. Yang
    diberikan = catatan membeli lebih (`over_need`) untuk PO itu; berlebih tanpa alasan ditolak dengan kalimat yang sama dengan PR."""
    kena = await _barang_kena(baris)
    if not kena:
        yield []
        return
    try:
        async with terkunci(await _kunci_barang(kena), pelaku):
            yield await _nilai_lebih(kena, alasan, pelaku, po=po)
    except ful.FulfillmentConflict as exc:
        raise HTTPException(status_code=409, detail="Barang pesanan khusus ini sedang dibeli orang lain. Tunggu sebentar, muat ulang, lalu coba lagi.") from exc


async def lebih_dari_kenaikan(pr: Dict[str, Any], line: Dict[str, Any], tambah: float) -> float:
    """Jumlah baris PR diubah sebesar `tambah` (satuan baris): bagian yang melebihi kebutuhan pesanan khususnya (negatif =
    kelebihan yang dilepas lagi). Alasannya sudah wajib di perubahan itu sendiri."""
    asal = pr.get("source_ref_id") if pr.get("source") == "special_order" else ""
    for od_id in await _barang_kena([(asal or "", line)]):
        od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
        n = next((r for r in await nilai(od) if r["product_id"] == line.get("product_id")), None)
        per = await ke_satuan(n, line, 1.0) if n else None
        if per:
            h = n["hitungan"]
            sebelum, sesudah = h["total"] - h["kebutuhan"], h["total"] + tambah * per - h["kebutuhan"]
            return round((max(sesudah, 0.0) - max(sebelum, 0.0)) / per, 3)
    return 0.0


# ─── Alasan jalur ────────────────────────────────────────────────────────────
async def cek_jalur(od: Dict[str, Any], n: Dict[str, Any], route: str) -> Tuple[str, str]:
    """(alasan yang masih harus ditulis, penghalang yang tidak selesai dengan alasan) untuk memakai `route`, menurut pemeriksaan
    yang sama dengan saat PR dibuat. ("", "") = bisa langsung dipakai."""
    from services import restock_source_service as rss
    if not n.get("product_id") or route not in ful.ROUTES:
        return "", ""
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0}) or {}

    async def coba(alasan: str) -> str:
        try:
            await rss.check_lines([(prod, route)], reason=alasan, entity_id=od.get("entity_id") or DEFAULT_ENTITY_ID, where="PR")
            return ""
        except rss.RestockRouteError as exc:
            return str(exc).removeprefix("PR: ")
    dipakai = (n["state"].get("reason") or "") if (n["state"].get("route") or route) == route else ""
    pesan = await coba(dipakai or ful._alasan_bawaan(n, route))   # noqa: SLF001
    if not pesan:
        return "", ""
    tetap = await coba("alasan percobaan")
    return ("", tetap) if tetap else (pesan, "")


# ─── Hanya baris barang itu ──────────────────────────────────────────────────
async def _isian(od: Dict[str, Any], n: Dict[str, Any], *, pensiun: bool) -> Dict[str, Any]:
    from services import special_order_brief as brief_svc
    item = next((i for i in od.get("items") or [] if i.get("id") == n["item_id"]), None) if n["item_id"] else None
    return {"source": "special_order", "source_ref_id": od["id"], "source_item_key": n["key"] + ("#retired" if pensiun else ""),
            "special_order_item_id": n["item_id"], "special_order_ids": [od["id"]], "order_briefs": [await brief_svc.susun_brief(od, item)]}


async def _pisah(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any], baris: List[Dict[str, Any]], pelaku: str, alasan: str,
                 *, batal: bool) -> Optional[Dict[str, Any]]:
    from services import pr_pisah_service as pisah
    baru = await pisah.pisahkan(pr, [it["line_no"] for it in baris], await _isian(od, n, pensiun=batal), actor_name=pelaku, alasan=alasan, batal=batal)
    if baru and not await db.purchase_requisitions.find_one({"id": pr["id"], "special_order_ids": od["id"]}, {"_id": 1}):
        await db.special_orders.update_one({"id": od["id"], "linked_pr_id": pr["id"]},
                                           {"$set": {"linked_pr_id": baru["id"], "linked_pr_number": baru["number"]}})
    return baru


async def khusus_barang(od: Dict[str, Any], n: Dict[str, Any], pr: Dict[str, Any], pelaku: str) -> Dict[str, Any]:
    """PR yang akan disetujui dari tombol di pesanan: bila memuat barang lain, baris barang ini dipisah dulu ke PR-nya sendiri."""
    baris = baris_barang(od, n, pr)
    if len(baris) == len(pr.get("items") or []):
        return pr
    baru = await _pisah(od, n, pr, baris, pelaku, f"Dibeli dari {od.get('number')}; barang lain tetap di {pr.get('number')}", batal=False)
    return baru or pr


async def _lepas_penyamaan_terhenti(pr_id: str) -> None:
    """Server mati selagi menyamakan catatan PR dengan PO-nya: kuncinya dilepas. Aman karena `segarkan_realisasi` sesudah ini
    menyamakannya lagi dari awal; kunci yang prosesnya masih berjalan dan kunci pekerjaan lain tidak disentuh."""
    kunci = (await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0, saga.LOCK: 1}) or {}).get(saga.LOCK) or {}
    if kunci.get("action") == "pr_sesuaikan_realisasi" and saga.terhenti(kunci):
        await saga.release("purchase_requisitions", pr_id, kunci["token"])


async def lepaskan(od: Dict[str, Any], n: Dict[str, Any], pelaku: str, alasan: str, *, hanya: Optional[Iterable[str]] = None,
                   kecuali_jalur: str = "") -> List[Dict[str, Any]]:
    """Batalkan permintaan barang ini di PR-nya (semua, atau `hanya` id itu; `kecuali_jalur` = PR yang sudah sesuai jalur baru
    tetap dipakai). Barang lain di PR yang sama dan jumlah yang sudah dibeli tidak tersentuh. Mengembalikan arsip untuk riwayat."""
    from services import purchase_requisition_service as pr_svc
    from services.pr_sourcing_service import EPS, segarkan_realisasi
    pilih, arsip = None if hanya is None else set(hanya), []
    for ring in n["prs"]:
        if (pilih is not None and ring["id"] not in pilih) or (kecuali_jalur and ring["jalur"] == kecuali_jalur):
            continue
        await _lepas_penyamaan_terhenti(ring["id"])
        pr = await segarkan_realisasi(ring["id"])
        if pr.get(saga.LOCK):   # jumlah terbelinya belum tentu benar selagi PR ini diproses orang lain
            raise ful.FulfillmentConflict(f"{pr.get('number')} sedang diproses. Tunggu sebentar, muat ulang, lalu coba lagi.")
        baris = baris_barang(od, n, pr)
        terbuka = [it for it in baris if float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0) > EPS]
        utuh = len(terbuka) == len(pr.get("items") or []) and all(float(it.get("realized_qty") or 0) <= EPS for it in terbuka)
        catat = {"type": "pr", "id": pr["id"], "number": pr.get("number", ""), "archived_at": now_iso()}
        if terbuka and not utuh:
            baru = await _pisah(od, n, pr, terbuka, pelaku, alasan, batal=True)
            catat.update({"id": baru["id"], "number": baru["number"], "split_from": pr.get("number", "")} if baru else {})
        else:
            if terbuka:
                try:
                    await pr_svc.cancel_requisition(pr["id"], reason=alasan, actor_name=pelaku)
                except ValueError as exc:
                    logger.info("[permintaan.lepaskan] %s tidak dibatalkan: %s", pr.get("number"), exc)
            if len(baris) == len(pr.get("items") or []):
                await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"source_item_key": f"{n['key']}#retired"}})
        arsip.append(catat)
    return arsip
