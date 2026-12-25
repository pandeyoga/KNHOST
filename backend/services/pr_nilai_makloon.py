"""G1-H (tinjauan 6) — nilai order makloon yang akan lahir dari PR, dan apakah persetujuan PR-nya mencakup nilai itu.

PO dinilai sendiri saat lahir; order makloon tidak punya persetujuan sendiri, jadi persetujuan PR-nya yang menanggung. PR yang
dibuat sebelum rute atau bahannya ada, atau bertaksiran asal, dulu melahirkan order bernilai besar tanpa penyetuju. Karena itu
order dinilai dari isinya yang final tepat sebelum lahir (`pr_sourcing_service._lahirkan_mko`, satu-satunya jalan dari PR ke
order makloon), dan PR yang persetujuannya tidak mencakup nilai itu kembali menunggu persetujuan dengan nilai sebenarnya.

Nilai order = bahan (jumlah bahan × biaya rata-rata stoknya, atau harga pokoknya) + jasa dan biaya tambahan semua langkah.
Harga pokok bahan yang kosong = data kurang, bukan nol. Langkah yang mitra dan tarifnya memang belum dipilih (boleh, keputusan
pemilik 3b) terhitung tanpa jasa; tarif yang diisi sesudah ordernya lahir (`set_step_partner`) belum dinilai ulang."""
from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, List

from core_utils import now_iso, parse_decimal, rupiah, timeline_entry
from db import db
from services import atomic_claim as saga
from services import pintu_status, pr_persetujuan

SETUJU = ("approved", "converted")
#: Taksiran PR dibulatkan ke sen per satuan (bahan, jasa, lalu satuan dokumen); selisihnya bukan kenaikan nilai.
BULAT = 0.05


async def harga_bahan(product_id: str, entity_id: str, sebutan: str = "", *, harga_beli: float = 0) -> float:
    """Biaya bahan per satuan dasarnya. `harga_beli` = harga PO bahan yang ikut dibuat ordernya; yang tertinggi dipakai, supaya
    harga yang diketik asal tidak menurunkan nilainya."""
    from services import costing_service as cost
    from services.pr_sourcing_service import SourcingError
    harga = max(float((await cost.wac_for_product(product_id, entity_id)).get("wac") or 0), float(harga_beli or 0))
    if harga <= 0:
        raise SourcingError(f"Harga pokok bahan {sebutan or 'order ini'} belum ada, jadi nilai order makloonnya belum bisa dihitung. Isi HPP "
                            "perkiraannya di Master Produk, atau terima stoknya dengan biaya, lalu ulangi.")
    return harga


async def nilai_order(rencana: Dict[str, Any]) -> float:
    """Nilai order dari rencananya yang sudah dihitung (`makloon_order_service.create_makloon_order`)."""
    langkah, awal = rencana["steps"], rencana["steps"][0]
    # Yang dikirim ke mitra = bahan dan jumlah masuk langkah pertama; isiannya bisa berbeda dari kepala order → yang tertinggi.
    bahan = dict.fromkeys(x for x in (rencana["material_product_id"], awal.get("input_product_id")) if x)
    harga = max([await harga_bahan(x, rencana["entity_id"], rencana.get("material_label") or "", harga_beli=rencana.get("material_price") or 0)
                 for x in bahan])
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


async def _dalam_persetujuan(pr: Dict[str, Any], lain: List[Dict[str, Any]], nilai: float, longgar: float) -> bool:
    """Nilai itu masih dalam yang disetujui, atau memang tidak wajib disetujui. Kenaikan di jenjang yang sama masih tercakup
    selama tidak melewati batas penyimpangan harga pembelian PT, supaya biaya rata-rata stok yang bergeser sedikit tidak meminta
    persetujuan berulang."""
    from services.config_service import get_effective_settings
    dasar = max(pr_persetujuan.nilai(p) for p in (pr, *lain))
    if nilai <= dasar + longgar:
        return True
    ent = pr.get("entity_id") or ""
    potret = await pr_persetujuan.potret(nilai, ent)
    if not potret["approval_required"]:
        return True
    ada = [x for p in (pr, *lain) for x in await _diberikan(p)]
    persen = float(((await get_effective_settings(ent)).get("purchasing") or {}).get("price_deviation_approval_percent", 10.0) or 0)
    return nilai <= dasar * (1 + persen / 100) and all(_mencakup(x, ada) for x in potret["approval_chain"])


async def tinjau(pr: Dict[str, Any], line_no: int, nilai: float, tercakup: float, actor: Dict[str, Any], *, token: str = "") -> str:
    """Order senilai `nilai` yang menutup `tercakup` (satuan baris) akan lahir dari baris ini. "" = persetujuan PR mencakupnya;
    selain itu PR sudah dikembalikan menunggu persetujuan dengan nilai sebenarnya, dan kalimatnya menyebut siapa yang ditunggu.
    `token` = kunci saga PR yang sedang dipegang pemanggil ("" = PR tidak boleh sedang dikunci siapa pun)."""
    lain = await _keluarga(pr)
    baris = next(it for it in pr["items"] if int(it.get("line_no") or 0) == int(line_no))
    luar = sum(_nilai_baris(it) for p in (pr, *lain) for it in p.get("items") or [] if it is not baris)
    longgar = 1 + BULAT * sum(float(it.get("quantity") or 0) for it in pr["items"])
    kini = round(luar + _nilai_baris(baris, tambah=nilai, tercakup=tercakup), 2)
    if await _dalam_persetujuan(pr, lain, kini, longgar):
        return ""
    lama = max(pr_persetujuan.nilai(p) for p in (pr, *lain))
    items = deepcopy(pr["items"])
    it = next(x for x in items if int(x.get("line_no") or 0) == int(line_no))
    jumlah = float(it["quantity"])
    # Taksiran baris = harga ordernya per satuan (sisa barisnya pun akan seharga itu), dibulatkan ke atas supaya order yang
    # sama tidak meminta persetujuan lagi.
    satuan = max(_nilai_baris(baris, tambah=nilai, tercakup=tercakup) / jumlah, nilai / tercakup if tercakup > 0 else 0)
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
