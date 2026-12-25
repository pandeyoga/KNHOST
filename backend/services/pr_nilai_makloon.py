"""G1-H (tinjauan 6) — nilai order makloon yang akan lahir dari PR, dan apakah persetujuan PR-nya mencakup nilai itu.

PO dinilai sendiri saat lahir; order makloon dari PR ditanggung persetujuan PR-nya. PR yang
dibuat sebelum rute atau bahannya ada, atau bertaksiran asal, dulu melahirkan order bernilai besar tanpa penyetuju. Karena itu
order dinilai dari isinya yang final tepat sebelum lahir (`pr_sourcing_service._lahirkan_mko`, satu-satunya jalan dari PR ke
order makloon), dan PR yang persetujuannya tidak mencakup nilai itu kembali menunggu persetujuan dengan nilai sebenarnya.

Nilai order = bahan (jumlah bahan × harganya menurut `hpp_perkiraan.biaya`) + jasa dan biaya tambahan semua langkah. Bahan yang
belum punya harga dari sumber mana pun = data kurang, bukan nol. Langkah yang mitra dan tarifnya memang belum dipilih (boleh, keputusan
pemilik 3b) terhitung tanpa jasa; yang diisi sesudah ordernya lahir, dan order tanpa PR, dinilai `makloon_persetujuan`."""
from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import now_iso, parse_decimal, rupiah, timeline_entry
from db import db
from services import atomic_claim as saga
from services import pintu_status, pr_persetujuan

SETUJU = ("approved", "converted")
#: Taksiran PR dibulatkan ke sen per satuan (bahan, jasa, lalu satuan dokumen); selisihnya bukan kenaikan nilai.
BULAT = 0.05


async def harga_bahan(product_id: str, entity_id: str, *, harga_beli: float = 0) -> float:
    """Harga bahan per satuan dasarnya (`hpp_perkiraan.biaya`). `harga_beli` = harga PO bahan yang ikut dibuat ordernya; yang
    tertinggi dipakai, supaya harga yang diketik asal tidak menurunkan nilainya."""
    from services import hpp_perkiraan as hpp
    from services.pr_sourcing_service import SourcingError
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    harga = max((await hpp.biaya(product_id, entity_id, prod))["harga"], float(harga_beli or 0))
    if harga <= 0:
        raise SourcingError(f"Harga pokok bahan {hpp.sebutan(prod)} belum ada, jadi nilai order makloonnya belum bisa dihitung. Isi HPP "
                            f"perkiraannya di Master Produk (bisa diisi {await hpp.pengisi()}), lalu ulangi.")
    return harga


def bahan_order(rencana: Dict[str, Any]) -> List[str]:
    """Yang dikirim ke mitra = bahan masuk langkah pertama; isiannya bisa berbeda dari kepala order."""
    return list(dict.fromkeys(x for x in (rencana.get("material_product_id"), (rencana.get("steps") or [{}])[0].get("input_product_id")) if x))


async def harga_bahan_order(rencana: Dict[str, Any]) -> float:
    """Harga bahan order per satuan dasarnya; bila bahannya disebut dua, yang tertinggi. Order jasa tanpa bahan (misalnya pembuatan kasa) = 0."""
    return max([await harga_bahan(x, rencana.get("entity_id") or "", harga_beli=rencana.get("material_price") or 0) for x in bahan_order(rencana)], default=0)


async def nilai_order(rencana: Dict[str, Any], harga: float) -> float:
    """Nilai order dari rencananya yang sudah dihitung (`makloon_order_service.create_makloon_order`) dan harga bahannya."""
    langkah, awal = rencana["steps"], rencana["steps"][0]
    jumlah = max(float(rencana["material_qty"] or 0), float(awal.get("input_qty") or 0))
    jasa = sum(parse_decimal(st.get("tariff"), 2) + parse_decimal(st.get("aux_cost"), 2) for st in langkah)
    return round(harga * jumlah + jasa, 2)


def _makloon(it: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [r for r in it.get("realizations") or [] if r.get("type") == "makloon_order" and not r.get("voided")]


def _nilai_baris(it: Dict[str, Any], *, tambah: float = 0, tercakup: float = 0) -> float:
    """Nilai satu baris: order makloon yang sudah lahir menurut nilainya (`est_value`; yang lahir sebelum aturan ini menurut
    taksirannya), sisanya menurut taksiran. `tambah`/`tercakup` = order yang akan lahir dan jumlah baris yang ditutupnya."""
    taksir, lahir = float(it.get("est_price") or 0), [r for r in _makloon(it) if r.get("est_value") is not None]
    sisa = max(float(it.get("quantity") or 0) - tercakup - sum(float(r.get("qty") or 0) for r in lahir), 0.0)
    return sum(float(r["est_value"]) for r in lahir) + tambah + sisa * taksir


async def _segarkan_nilai(prs: List[Dict[str, Any]]) -> None:
    """Nilai order yang sudah lahir dibaca dari ordernya sekarang (mitra, ongkos, atau bahannya bisa berubah sesudah lahir), hanya
    di salinan yang sedang dinilai. Yang belum bisa dihitung memakai nilai yang tercatat."""
    from services import makloon_persetujuan as mp
    lahir = {r["ref_id"]: r for p in prs for it in p.get("items") or [] for r in _makloon(it)}
    if not lahir:
        return
    for o in await db.makloon_orders.find({"id": {"$in": list(lahir)}}, {"_id": 0}).to_list(None):
        try:
            lahir[o["id"]]["est_value"] = max(await mp.nilai(o), float(o.get("approval_amount") or 0) if o.get("approval_status") == "approved" else 0)
        except HTTPException:
            continue


async def order_tercakup(order: Dict[str, Any], nilai: float) -> bool:
    """Persetujuan PR asal order ini masih mencakup ordernya bila nilainya menjadi `nilai`. PR yang tidak ditemukan atau sedang tidak
    disetujui: hanya bila nilai itu memang tidak wajib disetujui."""
    pr = await db.purchase_requisitions.find_one({"id": order["pr_id"]}, {"_id": 0})
    baris = next((it for it in (pr or {}).get("items") or [] for r in _makloon(it) if r.get("ref_id") == order["id"]), None)
    if not pr or baris is None or pr.get("status") not in SETUJU:
        return not (await pr_persetujuan.potret(nilai, order.get("entity_id") or ""))["approval_required"]
    lain = await _keluarga(pr)
    await _segarkan_nilai([pr, *lain])
    next(r for r in _makloon(baris) if r.get("ref_id") == order["id"])["est_value"] = nilai
    nilai_baris = _nilai_baris(baris)
    total = nilai_baris + sum(_nilai_baris(it) for p in (pr, *lain) for it in p.get("items") or [] if it is not baris)
    longgar = 1 + BULAT * sum(float(it.get("quantity") or 0) for it in pr["items"])
    return await _dalam_persetujuan(pr, lain, round(total, 2), longgar, baris=baris, nilai_baris=nilai_baris)


async def _keluarga(pr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """PR lain yang dipecah dari atau ke PR ini dan sudah disetujui: memecah permintaan tidak menurunkan syarat persetujuannya.
    Yang belum disetujui dinilai bersama yang lain saat gilirannya sendiri."""
    semua, antre = {pr["id"]: pr}, [pr]
    while antre:
        p = antre.pop()
        dekat = {(p.get("split_from") or {}).get("id"), *(x.get("id") for x in p.get("split_to") or [])} - {None, *semua}
        for x in await db.purchase_requisitions.find({"id": {"$in": sorted(dekat)}}, {"_id": 0}).to_list(None) if dekat else []:
            semua[x["id"]] = x
            antre.append(x)
    return [x for x in semua.values() if x["id"] != pr["id"] and x.get("status") in SETUJU]


async def _diberikan(pr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jenjang yang sudah ditandatangani di PR ini. PR yang belum diputus: semua jenjangnya, karena semuanya akan dijalankan."""
    chain = pr.get("approval_chain") or []
    if pr.get("status") not in SETUJU:
        return chain
    if not chain and pr.get("approval_required") and pr.get("approved_by"):   # disetujui sebelum PR menyimpan jenjangnya
        return (await pr_persetujuan.potret(pr_persetujuan.nilai(pr), pr.get("entity_id") or ""))["approval_chain"][:1]
    return [x for x in chain if x.get("status") == "approved"]


def _mencakup(butuh: Dict[str, Any], ada: List[Dict[str, Any]]) -> bool:
    peran = set(butuh.get("roles") or [])
    return any(x.get("level") == butuh["level"] and (not peran or bool(x.get("roles")) and set(x["roles"]) <= peran) for x in ada)


async def _dalam_persetujuan(pr: Dict[str, Any], lain: List[Dict[str, Any]], nilai: float, longgar: float, *, baris: Dict[str, Any], nilai_baris: float) -> bool:
    """Nilai itu masih dalam yang disetujui, atau memang tidak wajib disetujui. Dua syarat:

    * jenjang untuk nilai SELURUH permintaannya sudah ditandatangani;
    * nilai barisnya sendiri tidak melewati yang disetujui untuk baris itu lebih dari batas penyimpangan harga pembelian PT, supaya
      biaya rata-rata stok yang bergeser sedikit tidak meminta persetujuan berulang. Diukur dari barisnya: di PR gabungan 10 % dari
      total PR bisa lebih besar daripada seluruh order makloonnya, padahal penyetuju melihat angka kecil di baris itu."""
    from services.po_persetujuan import batas_penyimpangan
    ent = pr.get("entity_id") or ""
    potret = await pr_persetujuan.potret(nilai, ent)
    if not potret["approval_required"]:
        return True
    if nilai_baris > nilai_disetujui(baris) * (1 + await batas_penyimpangan(ent) / 100) + longgar:
        return False
    if nilai <= max(pr_persetujuan.nilai(p) for p in (pr, *lain)) + longgar:
        return True
    ada = [x for p in (pr, *lain) for x in await _diberikan(p)]
    return all(_mencakup(x, ada) for x in potret["approval_chain"])


def nilai_disetujui(it: Dict[str, Any]) -> float:
    """Nilai satu baris seperti yang tertulis di PR saat disetujui."""
    return float(it.get("quantity") or 0) * float(it.get("est_price") or 0)


async def tinjau(pr: Dict[str, Any], line_no: int, nilai: float, tercakup: float, actor: Dict[str, Any], *, token: str = "") -> str:
    """Order senilai `nilai` yang menutup `tercakup` (satuan baris) akan lahir dari baris ini. "" = persetujuan PR mencakupnya;
    selain itu PR sudah dikembalikan menunggu persetujuan dengan nilai sebenarnya, dan kalimatnya menyebut siapa yang ditunggu.
    `token` = kunci saga PR yang sedang dipegang pemanggil ("" = PR tidak boleh sedang dikunci siapa pun)."""
    lain = await _keluarga(pr)
    await _segarkan_nilai([pr, *lain])
    baris = next(it for it in pr["items"] if int(it.get("line_no") or 0) == int(line_no))
    luar = sum(_nilai_baris(it) for p in (pr, *lain) for it in p.get("items") or [] if it is not baris)
    longgar = 1 + BULAT * sum(float(it.get("quantity") or 0) for it in pr["items"])
    nilai_baris = _nilai_baris(baris, tambah=nilai, tercakup=tercakup)
    kini = round(luar + nilai_baris, 2)
    if await _dalam_persetujuan(pr, lain, kini, longgar, baris=baris, nilai_baris=nilai_baris):
        return ""
    lama = max(pr_persetujuan.nilai(p) for p in (pr, *lain))
    items = deepcopy(pr["items"])
    it = next(x for x in items if int(x.get("line_no") or 0) == int(line_no))
    jumlah = float(it["quantity"])
    # Taksiran baris = harga ordernya per satuan (sisa barisnya pun akan seharga itu), dibulatkan ke atas supaya order yang
    # sama tidak meminta persetujuan lagi.
    satuan = max(nilai_baris / jumlah, nilai / tercakup if tercakup > 0 else 0)
    it["est_price"] = math.ceil(round(satuan * 100, 4)) / 100
    it["est_price_source"], it["subtotal"] = "makloon_order", round(it["est_price"] * jumlah, 2)
    total = round(sum(float(x.get("subtotal") or 0) for x in items), 2)
    kini = max(kini, round(luar + _nilai_baris(it, tambah=nilai, tercakup=tercakup), 2))
    potret = await pr_persetujuan.potret(max(kini, total), pr.get("entity_id") or "")
    diulang = pr.get("status") in SETUJU
    isi = {"items": items, "total_est_amount": total, **potret, "approved_by": None, "approved_at": None, "updated_at": now_iso(),
           **({"approval_amount": kini} if kini > total or pr.get("approval_amount") else {}),
           **({"status": "pending_approval", "approval_status": "pending"} if diulang else {})}
    catatan = (f"Nilai dengan order makloonnya {rupiah(kini)}, sebelumnya {rupiah(lama)}"
               + (". Persetujuannya diulang dari awal" if diulang or any(x.get("status") == "approved" for x in pr.get("approval_chain") or [])
                  else ""))
    kunci = {f"{saga.LOCK}.token": token} if token else {saga.LOCK: {"$exists": False}}
    hasil = await pintu_status.tulis("purchase_requisitions", {"id": pr["id"], "status": pr["status"], "updated_at": pr.get("updated_at"), **kunci}, {
        "$set": isi, "$push": {"timeline": timeline_entry("makloon_revalued", catatan, actor.get("name", ""))}})
    from services.pr_sourcing_service import SourcingError
    if not hasil.matched_count:
        raise SourcingError(f"{pr.get('number')} baru saja diubah orang lain. Muat ulang lalu coba lagi.")
    from dependencies import audit
    from services import material_reservation_service as cadangan
    if diulang:
        await cadangan.release(pr["id"], "PR kembali menunggu persetujuan", actor.get("name", ""))
    await audit(actor.get("name", ""), "pr_makloon_revalued", "purchase_requisition", pr["id"],
                {"number": pr.get("number"), "from": lama, "to": kini, "status": isi.get("status") or pr["status"]})
    pr.update(isi)
    return (f"{pr.get('number')} {'kembali menunggu' if diulang else 'menunggu'} persetujuan {await pr_persetujuan.penunggu(pr)}: dengan order "
            f"makloonnya senilai {rupiah(kini)}, sedangkan yang {'disetujui' if diulang else 'tertulis'} senilai {rupiah(lama)}. "
            "Sesudah disetujui, ulangi realisasi.")
