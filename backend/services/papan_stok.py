"""Layar Stok per halaman (G5-D, STOK-1) — hitungan kartu dan saringan untuk semua barang, dan pencarian di server.

Dulu layar menerima semua barang (37 MB di data besar) lalu menyaring sendiri. Barisnya dari `fulfillment_service.status_board`, angkanya dari
`stock_figures.BahanStok`; di sini hanya dijumlahkan per satuan dan disaring.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from core_utils import DEFAULT_ENTITY_ID
from db import db


def _habis(r: Dict[str, Any], cakupan: str) -> bool:
    return ((r.get("stock_figures") or {}).get(cakupan) or {}).get("state") == "habis"


def _ada(r: Dict[str, Any]) -> bool:
    """Barang yang berurusan dengan gudang yang dilihat: ada fisiknya, dipesan, ditunggu pesanan, atau akan datang."""
    return any(abs(float(r.get(k) or 0)) > 0.001 for k in ("total_on_hand", "total_reserved", "total_incoming", "total_pending_demand"))


def _kartu(k: str) -> Callable[[Dict[str, Any]], bool]:
    return lambda r: abs(float(r["kartu"][k]["qty"])) > 0.001 or bool(r["kartu"][k]["rolls"])


#: kunci saringan layar → aturan barisnya ("" = semua). Ketujuh kartu menyaring barang yang kartunya berisi. `ada` = bawaan menu Gudang &
#: Logistik, `kosong` lawannya; `tertahan` = keadaan baris (`stock_figures.keadaan_stok`), sama dengan lencananya.
TAB = {
    **{k: _kartu(k) for k in ("tersedia", "dipesan", "keep", "disisihkan", "di_jalan", "ke_transit", "akan_datang")},
    "belum_bisa": lambda r: bool(r["sisa"]),
    "menipis": lambda r: r.get("state") == "rendah",
    "ada": _ada,
    "kosong": lambda r: not _ada(r),
    "tertahan": lambda r: r.get("state") == "tertahan",
    "empty": lambda r: _habis(r, "local"),
    "empty_global": lambda r: _habis(r, "global"),
    "short": lambda r: r["total_atp"] < 0 or r["total_pending_demand"] > 0,
    "incoming": lambda r: r["total_incoming"] > 0,
    "interco": lambda r: bool(r["has_intercompany_opportunity"]),
}


def _per_satuan(rows: List[Dict[str, Any]], ambil: Any) -> Dict[str, float]:
    """Kg dan yard tidak dijumlahkan menjadi satu angka."""
    out: Dict[str, float] = {}
    for r in rows:
        u = r.get("unit") or "meter"
        out[u] = out.get(u, 0.0) + float(ambil(r) or 0)
    return {u: round(q, 2) for u, q in out.items()}


def ringkas(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Angka kartu dan lencana tab untuk SEMUA barang di cakupan (tidak ikut pencarian)."""
    milik = any(r.get("detail_scope") == "own_entity" for r in rows)
    from services.stock_figures import KARTU

    def jumlah(ambil: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]) -> Dict[str, Any]:
        isi = [(r, x) for r in rows if (x := ambil(r))]
        banyak = [x["rolls"] for _, x in isi]
        return {"rolls": sum(n or 0 for n in banyak), "per_satuan": {u: q for u, q in _per_satuan([r for r, _ in isi], lambda r: ambil(r)["qty"]).items() if q},
                **({"kira": True} if any(x.get("kira") for _, x in isi) or None in banyak else {})}
    return {"kartu": {k: jumlah(lambda r, k=k: r["kartu"][k]) for k in KARTU}, "di_gudang": jumlah(lambda r: r["di_gudang"]),
            "sisa": {k: {**jumlah(lambda r, k=k: r["sisa"].get(k)), "label": label} for k, label in {k: v["label"] for r in rows for k, v in r["sisa"].items()}.items()},
            "tab": {"": len(rows), **{k: sum(1 for r in rows if f(r)) for k, f in TAB.items()}},
            "atp": _per_satuan(rows, lambda r: r["total_atp"]), "incoming": _per_satuan(rows, lambda r: r["total_incoming"]),
            "atp_grup": _per_satuan(rows, lambda r: r["global_total"]["atp"]) if milik else None}


#: Hitungan tab per cakupan pembaca: (berlaku sampai, isi). Isinya angka dan id barang saja, bukan baris papannya.
_SIMPAN: Dict[tuple, tuple] = {}
_LAMA = 60.0


async def angka_tab(kunci: tuple, baris: Callable[[], Awaitable[List[Dict[str, Any]]]], segar: bool = False) -> Dict[str, Any]:
    """`{ringkas, id: {tab: [id barang]}}` untuk semua barang. Disimpan sebentar supaya membalik halaman dan berpindah tab tidak
    menghitung ulang semua barang; angka di tiap baris selalu dihitung baru."""
    ada = _SIMPAN.get(kunci)
    if ada and not segar and ada[0] > time.monotonic():
        return ada[1]
    rows = await baris()
    isi = {"ringkas": ringkas(rows), "id": {k: [r["product_id"] for r in rows if f(r)] for k, f in TAB.items()}}
    for k in [k for k, v in _SIMPAN.items() if v[0] <= time.monotonic()]:
        _SIMPAN.pop(k, None)
    _SIMPAN[kunci] = (time.monotonic() + _LAMA, isi)
    return isi


async def nilai(kunci: tuple, cakupan: Dict[str, Any], segar: bool = False) -> Dict[str, Any]:
    """`stock_figures.nilai_stok` untuk semua barang di cakupan, disimpan selama hitungan saringannya."""
    from services.stock_figures import nilai_stok
    kunci = (*kunci, "nilai")
    ada = _SIMPAN.get(kunci)
    if ada and not segar and ada[0] > time.monotonic():
        return ada[1]
    isi = await nilai_stok(cakupan)
    _SIMPAN[kunci] = (time.monotonic() + _LAMA, isi)
    return isi


async def _versi_sewarna(saring: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, List[str]]:
    """V1 — {barang yang tampil: semua versi warnanya} bagi pelaku yang tidak melihat pemasok; yang lain melihat tiap versi sebagai barisnya sendiri."""
    from services import versi_warna
    from services.field_visibility import hidden_for_user
    tutup = await hidden_for_user(actor)
    return {} if "supplier" not in tutup else await versi_warna.sewarna(saring, "grade" not in tutup)


def satukan(rows: List[Dict[str, Any]], gabung: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """Baris versi-versi satu warna menjadi satu baris, semua angkanya dijumlah."""
    from services import stock_figures as sf
    per = {r["product_id"]: r for r in rows}
    ikut = {x: p for p, xs in gabung.items() if p in per for x in xs}
    out = []
    for r in rows:
        if ikut.get(r["product_id"], r["product_id"]) != r["product_id"]:
            continue
        xs = [per[x] for x in gabung.get(r["product_id"], ()) if x in per]
        if len(xs) > 1:
            jumlah = {k: round(sum(float(x.get(k) or 0) for x in xs), 2) for k in r if k.startswith("total_") or k == "other_entities_available"}
            r = {**r, **jumlah, **sf.gabung_kartu(xs), "siap": sf.gabung_siap([x["siap"] for x in xs]), "versi": len(xs), "versi_ids": [x["product_id"] for x in xs],
                 "has_intercompany_opportunity": jumlah["other_entities_available"] > 0}
        out.append(r)
    return out


async def _dari_nomor_roll(cari: str) -> List[str]:
    """Barang yang salah satu rollnya bernomor itu. Hanya untuk teks yang memuat angka, supaya cari nama barang tidak membaca roll."""
    from pagination import search_pattern
    if len(cari) < 4 or not any(c.isdigit() for c in cari):
        return []
    return sorted(x for x in await db.inventory_rolls.distinct("product_id", {"roll_no": {"$regex": f"^{search_pattern(cari)}", "$options": "i"}}) if x)


async def roll_dicari(cari: str, barang: List[str], gabung: Dict[str, List[str]]) -> Optional[Dict[str, str]]:
    """Roll yang nomornya persis `cari` dan barangnya tampil di halaman itu: {id, roll_no, product_id yang tampil}. Layar langsung membuka jendelanya."""
    cari = (cari or "").strip()
    if len(cari) < 4 or not any(c.isdigit() for c in cari):
        return None
    ikut = {x: p for p in barang for x in gabung.get(p, [p])}
    rolls = await db.inventory_rolls.find({"roll_no": {"$in": list({cari, cari.upper()})}, "product_id": {"$in": list(ikut)}},
                                          {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1}).to_list(2)
    return {**rolls[0], "product_id": ikut[rolls[0]["product_id"]]} if len(rolls) == 1 else None


async def saring_pelaku(actor: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan barang untuk pelaku berkategori kerja sales: sama dengan katalognya, supaya setiap barang di papan bisa dibuka.
    Kategori lain → `{}` (semua barang, seperti semula)."""
    from services import catalog_access, product_exclusivity
    if not product_exclusivity.is_restricted_role(actor):
        return {}
    await product_exclusivity.refresh_hidden_stages()
    return catalog_access.visible_query(actor)


async def barang_halaman(cari: str, hanya: Optional[List[str]], page: int, page_size: int, actor: Dict[str, Any]) -> Tuple[List[str], int, Dict[str, List[str]]]:
    """Id barang satu halaman (urut nama; nama kembar menurut id), jumlah semuanya, dan versi yang disatukan (`_versi_sewarna`). `hanya` = isi
    saringan yang dipilih. Pencariannya sama dengan katalog (kode dan nama seperti yang terlihat oleh `actor`), ditambah nomor roll."""
    from services.katalog_service import lewat_cari
    saring: Dict[str, Any] = {"id": {"$in": hanya}} if hanya is not None else {}
    batas = await saring_pelaku(actor)
    if batas:
        saring = {"$and": [saring, batas]} if saring else batas
    if cari.strip():
        dasar, roll = saring, await _dari_nomor_roll(cari.strip())
        saring = await lewat_cari(saring, cari.strip(), actor)
        saring = {"$or": [saring, {"$and": [dasar, {"id": {"$in": roll}}]}]} if roll else saring
    gabung = await _versi_sewarna(saring, actor)
    if gabung:
        saring = {"$and": [saring, {"id": {"$nin": [x for p, xs in gabung.items() for x in xs if x != p]}}]}
    total, rows = await asyncio.gather(
        db.products.count_documents(saring),
        db.products.find(saring, {"_id": 0, "id": 1}).sort([("name", 1), ("id", 1)]).skip(
            (page - 1) * page_size).limit(page_size).to_list(page_size))
    return [r["id"] for r in rows], total, gabung


async def segmen_tanpa_saldo() -> List[Dict[str, Any]]:
    """Baris tambahan unduhan "Saldo Stok per Gudang" (`export_engine`, `tambahan`): barang yang di satu gudang baru di jalan atau akan datang, jadi
    belum punya baris saldo di sana. Gudang kosong = tujuannya belum ditentukan di dokumennya. Isinya tetap dihitung `isi_unduhan`."""
    from services import keadaan_roll as kr
    from services.stock_figures import bahan
    b = await bahan()
    perlu = {(pid, r["owner_entity_id"], r.get("warehouse_id") or "") for pid, rows in b.datang.items() for r in rows if r["qty"] > 0}
    for pid, isi in b.isi.items():
        for r, k in isi:
            if k.utama in (kr.DI_JALAN, kr.KE_TRANSIT):
                perlu.add((pid, r.get("owner_entity_id") or DEFAULT_ENTITY_ID, k.tujuan or ""))
    ada = {(d.get("product_id"), d.get("owner_entity_id") or DEFAULT_ENTITY_ID, d.get("warehouse_id") or "") async for d in db.inventory_balances.find(
        {}, {"_id": 0, "product_id": 1, "owner_entity_id": 1, "warehouse_id": 1})}
    return [{"_id": kunci, "id": kunci, "product_id": pid, "owner_entity_id": pt, "warehouse_id": wh}
            for pid, pt, wh in sorted(perlu - ada) for kunci in [f"tanpa_saldo:{pid}:{pt}:{wh}"]]


async def isi_unduhan(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kait baris unduhan "Saldo Stok per Gudang" (`export_registry_more.KOLOM_SALDO`): satu barang di satu gudang milik satu PT, angkanya sama dengan
    layar Stok yang disaring ke gudang dan PT itu."""
    from services.stock_figures import bahan
    b = await bahan({d.get("product_id") for d in docs} - {None})
    per: Dict[Tuple[str, str], Dict[str, Any]] = {}
    out = []
    for d in docs:
        pid, pt, wh = d.get("product_id") or "", d.get("owner_entity_id") or "", d.get("warehouse_id") or ""
        k, siap = b.kartu(pid, {pt}, {wh}), b.siap(pid, {pt}, {wh})
        if (pid, pt) not in per:
            per[(pid, pt)] = b.siap(pid, {pt})
        kartu, belum = k["kartu"], list(k["sisa"].values())
        isi = {"on_hand": k["di_gudang"], "committed": kartu["dipesan"], "keep": kartu["keep"], "disisihkan": kartu["disisihkan"], "in_transit": kartu["di_jalan"],
               "ke_transit": kartu["ke_transit"], "incoming": kartu["akan_datang"],
               "hold": {"rolls": sum(x["rolls"] or 0 for x in belum), "qty": round(sum(x["qty"] for x in belum), 2)}}
        # baris tanpa gudang: pesanan yang gudangnya juga belum ditentukan dikurangkan di sini
        lepas = 0.0 if wh else ((siap.get("tanpa_gudang") or {}).get("menunggu") or {}).get("qty", 0.0)
        out.append({**d, "roll_count": kartu["tersedia"]["rolls"], "available_qty": kartu["tersedia"]["qty"], "damaged_qty": (k["sisa"].get("rusak") or {}).get("qty", 0.0),
                    "atp_qty": round(siap["qty"] - lepas, 2), "siap_dijanjikan_barang": per[(pid, pt)]["qty"], "siap_dijanjikan_rolls": per[(pid, pt)]["rolls"],
                    **{f"{x}_{u}": v[u] for x, v in isi.items() for u in ("rolls", "qty")}})
    return out
