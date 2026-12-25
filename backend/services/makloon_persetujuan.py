"""G1-H (tinjauan 7, F4) — persetujuan order makloon, dengan batas dan jenjang Permintaan Pembelian (PR).

Order makloon dari PR ditanggung persetujuan PR-nya saat lahir. Dua hal dulu lolos dari batas itu: order yang dibuat langsung di
Wizard tanpa PR, dan ongkos, mitra, atau jumlah bahan yang diisi sesudah ordernya lahir. Keduanya kini dinilai dengan aturan
yang sama (`pr_persetujuan`). Yang melewati jenjang membuat order MENUNGGU: bahan belum bisa dikirim, jasa belum bisa dicatat,
dan hasil belum bisa diterima sampai disetujui. Langkah yang sudah berjalan tidak dimundurkan.

Keadaannya disimpan di order, bukan sebagai status baru:

* `approval_status`  "" (tidak perlu) · `pending` · `approved` · `rejected` (order baru yang ditolak, ikut dibatalkan)
* `approval_amount`  nilai yang terakhir tercakup persetujuan; pembanding kenaikan berikutnya
* `approval_request` pengajuan terakhir: nilainya, sebabnya, jenjangnya, dan (untuk mitra/ongkos) isi langkah sebelumnya

Ditolak tidak pernah buntu: order baru dibatalkan dengan alasannya; perubahan mitra kembali ke isi sebelumnya; ongkos atau jumlah
yang diketik tidak dipakai, dan ordernya berjalan seperti semula."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, parse_decimal
from db import db
from services import atomic_claim as saga
from services import pintu_status, pr_persetujuan

COLL = "makloon_orders"
MENUNGGU = "pending"
#: Prasyarat klaim dan tulisan perbuatan yang ditahan selama menunggu (dicek lagi di tulisannya, bukan hanya saat dibaca).
TIDAK_MENUNGGU = {"approval_status": {"$ne": MENUNGGU}}
AKSI_SETUJU = "mko_setujui"
#: Isian langkah yang diubah saat mitranya diganti; dikembalikan bila ditolak.
KOLOM_MITRA = ("makloon_id", "makloon_name", "contract_id", "contract_number", "tariff_basis", "tariff_rate", "tariff_plan",
               "tariff_original", "tariff_base_equivalent", "tariff", "tariff_note", "borongan_contract_id", "borongan_billed_at_seq")
LAHIR, MITRA, ONGKOS, JUMLAH, KONTRAK = "order_baru", "mitra", "ongkos", "jumlah_bahan", "ongkos_kontrak"


# ── Nilai order ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _jasa(st: Dict[str, Any]) -> float:
    """Jasa satu langkah: yang sudah diterima menurut tagihannya, selain itu menurut rencananya."""
    if st.get("status") == "received" and parse_decimal(st.get("service_value"), 2) > 0:
        return float(parse_decimal(st["service_value"], 2))
    return float(parse_decimal(st.get("tariff"), 2) + parse_decimal(st.get("aux_cost"), 2))


async def _harga_bahan(rencana: Dict[str, Any]) -> float:
    """Harga bahan per satuan dasar; tanpa harga dari sumber mana pun → 400 yang menyebut barang dan siapa yang mengisinya."""
    from services import hpp_perkiraan as hpp
    from services import pr_nilai_makloon as pnm
    try:
        return await pnm.harga_bahan_order(rencana)
    except ValueError as exc:
        kosong = [x for x in [await hpp.tanpa_harga(p, rencana["entity_id"]) for p in pnm.bahan_order(rencana)] if x]
        raise HTTPException(status_code=400, detail={"code": "HPP_KOSONG", "message": str(exc), "bahan": kosong[:1]}) from exc


async def nilai(order: Dict[str, Any], *, jumlah_awal: float = 0, tanpa_harga: bool = False) -> float:
    """Nilai order sekarang: bahan menurut harganya saat lahir × jumlah terbanyak (rencana atau yang dikirim) + jasa semua
    langkah. Order yang lahir sebelum aturan ini dihitung dari harga bahan sekarang; `tanpa_harga` = bila harganya tidak ada di
    mana pun, yang dinilai jasanya saja."""
    langkah = order.get("steps") or []
    harga = float(order.get("material_est_price") or 0)
    if harga <= 0:
        try:
            harga = await _harga_bahan(order)
        except HTTPException:
            if not tanpa_harga:
                raise
    jumlah = max(float(order.get("material_qty") or 0), float((langkah[0] if langkah else {}).get("input_qty") or 0), jumlah_awal)
    return round(harga * jumlah + sum(_jasa(st) for st in langkah), 2)


def _berjalan(order: Dict[str, Any]) -> bool:
    """Bahannya sudah bergerak: order lama begini tidak dihentikan hanya karena harga bahannya belum pernah diisi."""
    return order.get("status") not in ("draft", None)


async def _tercakup(order: Dict[str, Any], jumlah: float) -> bool:
    """Persetujuan yang sudah diberikan mencakup nilai itu, atau nilainya memang tidak wajib disetujui."""
    from services import pr_nilai_makloon as pnm
    from services.po_persetujuan import batas_penyimpangan
    ent = order.get("entity_id") or ""
    ditandatangani = [x for x in order.get("approval_chain") or [] if x.get("status") == "approved"]
    if order.get("pr_id") and not ditandatangani:
        return await pnm.order_tercakup(order, jumlah)
    potret = await pr_persetujuan.potret(jumlah, ent)
    if not potret["approval_required"]:
        return True
    dasar = float(order.get("approval_amount") or 0)
    if not ditandatangani or jumlah > dasar * (1 + await batas_penyimpangan(ent) / 100) + 1:
        return False
    return jumlah <= dasar + 1 or all(pnm._mencakup(x, ditandatangani) for x in potret["approval_chain"])


# ── Pengajuan ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pelaku(actor: Optional[Dict[str, Any]], nama: str = "") -> Dict[str, str]:
    from request_context import get_actor
    a = actor or get_actor() or {}
    return {"id": a.get("id") or "", "name": nama or a.get("name") or ""}


async def _pengajuan(order: Dict[str, Any], jumlah: float, *, jenis: str, seq: int, uraian: str, actor: Dict[str, str],
                     sebelum: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Isian order yang membuatnya menunggu persetujuan senilai `jumlah`."""
    lama = order.get("approval_request") or {}
    menunggu = order.get("approval_status") == MENUNGGU
    if menunggu and lama.get("kind") == LAHIR:
        jenis = LAHIR   # order yang belum pernah berlaku tetap diputus sebagai order baru
    potret = await pr_persetujuan.potret(jumlah, order.get("entity_id") or "")
    chain = potret["approval_chain"] or (await pr_persetujuan.rantai({"entity_id": order.get("entity_id"), "approval_amount": jumlah}))
    return {"approval_status": MENUNGGU, "approval_request": {
        "id": new_id("apr"), "kind": jenis, "seq": int(seq or 0), "amount": jumlah,
        "from_amount": float(order.get("approval_amount") or 0), "note": uraian, "by": actor["name"], "by_id": actor["id"], "at": now_iso(),
        "chain": chain, "level": chain[0]["level"], "required_role": potret["required_approval_role"] or "",
        "before_status": lama.get("before_status", "") if menunggu else order.get("approval_status") or "",
        "before_steps": (lama.get("before_steps") if menunggu and lama.get("before_steps") else sebelum) or [],
        **({"material_po": lama["material_po"]} if menunggu and lama.get("material_po") else {})}}


def _potret_mitra(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [{"seq": st.get("seq"), **{k: deepcopy(st[k]) for k in KOLOM_MITRA if k in st}} for st in order.get("steps") or []]


async def isian_lahir(rencana: Dict[str, Any], actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Penilai order dari Wizard (`create_makloon_order(penilai=…)`): di bawah batas persetujuan langsung berjalan, di atasnya
    lahir menunggu. Bahan tanpa harga dari sumber mana pun ditolak, sama seperti order dari PR."""
    harga = await _harga_bahan(rencana)
    order = {"entity_id": rencana["entity_id"], "steps": rencana["steps"], "material_qty": rencana["material_qty"], "material_est_price": harga}
    jumlah = await nilai(order)
    isi: Dict[str, Any] = {"approval_amount": jumlah, "material_est_price": harga}
    if not await _tercakup(order, jumlah):
        isi.update(await _pengajuan(order, jumlah, jenis=LAHIR, seq=0, uraian="Order baru dari Wizard, tanpa permintaan pembelian",
                                    actor=_pelaku(actor)), approval_amount=0.0)
    return isi


def penilai_wizard(actor: Dict[str, Any]):
    async def _nilai(rencana: Dict[str, Any]) -> Dict[str, Any]:
        return await isian_lahir(rencana, actor)
    return _nilai


async def tunggu(order: Dict[str, Any]) -> str:
    """Siapa yang ditunggu, untuk kalimat di layar."""
    return await pr_persetujuan.penunggu(sebagai_permintaan(order))


async def tolak_bila_menunggu(order: Dict[str, Any], perbuatan: str) -> None:
    """409 selama order menunggu persetujuan. `perbuatan` = yang bisa dilakukan sesudahnya, mis. "Bahan bisa dikirim"."""
    if order.get("approval_status") == MENUNGGU:
        raise HTTPException(status_code=409, detail=f"{order.get('mko_number')} menunggu persetujuan {await tunggu(order)}. {perbuatan} "
                                                    "sesudah disetujui.")


async def nilai_mitra(sebelum: Dict[str, Any], sesudah: Dict[str, Any], *, seq: int, uraian: str, actor_name: str) -> Dict[str, Any]:
    """Mitra atau ongkos langkah diganti (`set_step_partner`): isian persetujuan untuk tulisan yang sama. {} = tidak berubah."""
    jumlah, lama = [await nilai(x, tanpa_harga=_berjalan(sebelum)) for x in (sesudah, sebelum)]
    menunggu = sebelum.get("approval_status") == MENUNGGU
    if jumlah <= lama + 1 and not menunggu:
        return {}
    if await _tercakup(sesudah, jumlah):
        if not menunggu or (sebelum.get("approval_request") or {}).get("kind") == LAHIR:
            return {}   # order baru yang kini di bawah batas dilepas `lepas_bila_tercakup`, karena PO bahan dan cadangannya ikut
        return _tarik(sebelum)
    minta = sebelum.get("approval_request") or {}
    if menunggu and minta.get("kind") == LAHIR and abs(jumlah - float(minta.get("amount") or 0)) <= 1:
        return {}   # sudah diajukan senilai itu; jenjang yang sudah menyetujui tidak diulang
    return await _pengajuan(sebelum, jumlah, jenis=MITRA, seq=seq, uraian=uraian, actor=_pelaku(None, actor_name),
                            sebelum=_potret_mitra(sebelum))


def _tarik(order: Dict[str, Any], sebab: str = "ditarik") -> Dict[str, Any]:
    minta = order["approval_request"]
    return {"approval_status": minta.get("before_status") or "", "approval_request": {**minta, "decision": sebab, "decided_at": now_iso()}}


async def lepas_bila_tercakup(order: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """Order baru yang menunggu, lalu mitranya diganti sehingga nilainya tidak lagi wajib disetujui → langsung berlaku."""
    if order.get("approval_status") != MENUNGGU or (order.get("approval_request") or {}).get("kind") != LAHIR:
        return order
    jumlah = await nilai(order)
    if not await _tercakup(order, jumlah):
        return order
    return await _berlakukan(order, {"approval_status": "", "approval_amount": jumlah,
                                     "approval_request": {**order["approval_request"], "decision": "tidak_perlu", "decided_at": now_iso()}},
                             {"name": actor_name}, "Nilainya di bawah batas persetujuan")


async def tahan_langkah(order: Dict[str, Any], seq: int, perbuatan: str) -> None:
    """Penahan di awal kirim, catat jasa, dan terima. Pengajuan dari nilai yang diketik di langkah yang sama dibiarkan lewat:
    `periksa_ketikan` yang menilainya, supaya salah ketik bisa dibetulkan dengan mengulang langkahnya."""
    r = order.get("approval_request") or {}
    if r.get("kind") not in (ONGKOS, JUMLAH, KONTRAK) or int(r.get("seq") or 0) != int(seq):
        await tolak_bila_menunggu(order, perbuatan)


async def jasa_kontrak(order: Dict[str, Any], step: Dict[str, Any], *, hasil: float, bahan: float, roll: int = 0, lain: Any = None) -> Optional[float]:
    """Jasa langkah menurut kontraknya sekarang (atau tarif satuannya bila tanpa kontrak), yang dipakai menagih saat hasilnya
    diterima. Bisa lebih besar daripada rencananya: ongkos di order diketik lebih rendah, tarif kontraknya naik, atau hasilnya
    lebih banyak. `lain` = bahan pembantu. None = borongan, atau belum bisa dihitung."""
    from services import contract_service as cs
    from services import uom_rules_service as uomr
    kontrak = await cs.get_contract(step.get("contract_id")) if step.get("contract_id") else None
    if step.get("borongan_contract_id") or not kontrak and parse_decimal(step.get("tariff_rate"), 4) <= 0:
        return None
    dari_bahan = (kontrak or {}).get("tariff_qty_source") == "input"
    produk = await db.products.find_one({"id": step.get("input_product_id" if dari_bahan else "output_product_id")}, {"_id": 0}) or {}
    ketikan = {} if kontrak else {"tariff_basis": step.get("tariff_basis") or "lumpsum", "tariff_rate": step["tariff_rate"]}
    try:
        tarif = await cs.compute_tariff(product=produk, qty_base=bahan if dari_bahan else hasil, contract=kontrak, override=ketikan, roll_count=roll,
                                        label=f"step{step.get('seq')}-nilai")
    except (cs.ContractError, uomr.UomRuleError):
        return None
    return float(parse_decimal(tarif.get("amount"), 2) + parse_decimal(step.get("aux_cost") if lain is None else lain, 2))


async def periksa_ketikan(order: Dict[str, Any], seq: int, *, jenis: str, jasa: Optional[float] = None, jumlah_awal: float = 0,
                          kontrak: Optional[float] = None, actor_name: str = "") -> Dict[str, Any]:
    """Nilai yang diketik saat mengirim atau menerima (`jasa` = ongkos + biaya lain langkah itu, `jumlah_awal` = bahan yang
    dikirim), dan ongkos menurut hitungan tarifnya (`kontrak`, hanya bila lewat dari rencana + batas penyimpangan PT), diperiksa
    sesudah semua pemeriksaan lain dan sebelum tulisan apa pun. `order` = seperti yang dibaca. Melewati persetujuan → order menunggu
    dan 409. Pengajuan ketikan yang salah ditarik sendiri begitu langkah yang sama diulang dengan nilai yang masih tercakup.
    → isian persetujuan order yang berubah."""
    menunggu = order.get("approval_status") == MENUNGGU
    step = next(st for st in order["steps"] if int(st.get("seq") or 0) == int(seq))
    bahan_lebih = jumlah_awal > float(step.get("input_qty") or 0) + 0.01
    if kontrak is not None and kontrak > (jasa or 0):
        from services.po_persetujuan import batas_penyimpangan
        if kontrak > _jasa(step) * (1 + await batas_penyimpangan(order.get("entity_id") or "") / 100) + 1:
            jasa, jenis = kontrak, jenis if bahan_lebih else KONTRAK
    lebih = jasa is not None and jasa > _jasa(step) + 1 or bahan_lebih
    if not menunggu and not lebih:
        return {}
    await tahan_langkah(order, seq, "Lanjutkan langkah ini")
    minta, dasar = order.get("approval_request") or {}, await nilai(order, tanpa_harga=_berjalan(order))
    jumlah = round(await nilai(order, jumlah_awal=jumlah_awal, tanpa_harga=_berjalan(order)) + max((jasa or 0) - _jasa(step), 0), 2)
    if jumlah <= dasar + 1 or await _tercakup(order, jumlah):
        if not menunggu:
            return {}
        baru = await _tulis(order, _tarik(order), "approval_withdrawn", "Pengajuan persetujuan ditarik: langkahnya diulang dengan nilai yang sudah tercakup", actor_name)
        return {k: baru.get(k) for k in ("approval_status", "approval_request", "updated_at")}
    if menunggu and abs(jumlah - float(minta.get("amount") or 0)) <= 1:
        await tolak_bila_menunggu(order, "Ulangi langkah ini")
    uraian = f"Langkah {seq}: " + {ONGKOS: "ongkos yang diketik melebihi yang sudah disetujui", JUMLAH: "bahan yang akan dikirim lebih banyak daripada rencana",
                                   KONTRAK: f"ongkos menurut {'kontrak ' + step['contract_number'] if step.get('contract_number') else 'tarif dan hasilnya'} "
                                            "lebih besar daripada yang tercatat di order"}[jenis]
    order = await _tulis(order, await _pengajuan(order, jumlah, jenis=jenis, seq=seq, uraian=uraian, actor=_pelaku(None, actor_name)),
                         "approval_requested", f"{uraian}. Menunggu persetujuan", actor_name)
    raise HTTPException(status_code=409, detail=f"{uraian}, jadi {order.get('mko_number')} menunggu persetujuan {await tunggu(order)}. "
                                                "Sesudah disetujui, ulangi langkah ini." + ("" if jenis == KONTRAK else " Bila salah ketik, ulangi dengan nilai yang benar."))


def baris_riwayat(kejadian: str, catatan: str, aktor: str) -> Dict[str, Any]:
    return {"at": now_iso(), "event": kejadian, "note": f"{catatan} oleh {aktor}" if aktor else catatan}


async def _tulis(order: Dict[str, Any], isi: Dict[str, Any], kejadian: str, catatan: str, aktor: str) -> Dict[str, Any]:
    """Tulisan bersyarat: order masih seperti yang dibaca dan tidak sedang diproses orang lain."""
    hasil = await pintu_status.tulis(COLL, {
        "id": order["id"], "status": order.get("status"), "updated_at": order.get("updated_at"), "approval_status": order.get("approval_status"),
        "approval_request.id": (order.get("approval_request") or {}).get("id"), saga.LOCK: {"$exists": False}},
        {"$set": {**isi, "updated_at": now_iso()}, "$push": {"timeline": baris_riwayat(kejadian, catatan, aktor)}})
    if not hasil.matched_count:
        await saga.tolak_kalah(COLL, order["id"])
    return await db[COLL].find_one({"id": order["id"]}, {"_id": 0})


# ── Putusan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def sebagai_permintaan(order: Dict[str, Any]) -> Dict[str, Any]:
    """Pengajuan order dalam bentuk yang dibaca `pr_persetujuan`: aturan jenjang, dua orang, dan jejaknya jadi satu."""
    r = order.get("approval_request") or {}
    return {"id": order["id"], "number": order.get("mko_number") or "", "entity_id": order.get("entity_id") or "", "status": "pending_approval",
            "total_est_amount": float(r.get("amount") or 0), "approval_chain": r.get("chain") or [], "approval_level_current": r.get("level") or 0,
            "created_by": r.get("by") or "", "created_by_id": r.get("by_id") or "", "created_at": r.get("at") or ""}


async def _muat(mko_id: str) -> Dict[str, Any]:
    order = await db[COLL].find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    if order.get("approval_status") != MENUNGGU or order.get("status") == "cancelled":
        raise HTTPException(status_code=409, detail=f"{order.get('mko_number')} sudah tidak menunggu persetujuan. Muat ulang untuk melihat keadaannya.")
    return order


async def keputusan(order: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Blok persetujuan untuk layar order: nilainya, sebabnya, dan tombol putusan bagi pengguna ini."""
    r = order.get("approval_request") or {}
    if not r or order.get("approval_status") != MENUNGGU:
        return None
    return {**{k: r.get(k) for k in ("kind", "seq", "amount", "from_amount", "note", "by", "at")},
            **(await pr_persetujuan.keputusan(sebagai_permintaan(order), actor) or {})}


async def _catat(order: Dict[str, Any], minta: Dict[str, Any], actor: Dict[str, Any], ev: Dict[str, Any], aksi: str, notes: str, peristiwa: str) -> None:
    from dependencies import audit
    from services import approval_matrix_service as amx
    await amx.record(stage=pr_persetujuan.TAHAP, action=aksi, actor=actor, doc=minta, entity_id=minta["entity_id"], level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""), outcome="disetujui" if aksi == "approve" else "ditolak", note=notes or "",
                     enforced=ev.get("enforced", True))
    await audit(actor.get("name", ""), peristiwa, "makloon_order", order["id"],
                {"mko_number": order.get("mko_number"), "kind": order["approval_request"].get("kind"), "level": ev.get("level", 1), "notes": notes or ""})


async def setujui(mko_id: str, actor: Dict[str, Any], notes: str = "") -> Dict[str, Any]:
    """Setujui jenjang yang sedang berjalan; sesudah jenjang terakhir ordernya berlaku dan yang ditahan bisa dijalankan."""
    order = await _muat(mko_id)
    minta, oleh = sebagai_permintaan(order), actor.get("name", "")
    ev = await pr_persetujuan.jaga(minta, actor, "approve")
    chain, kini, sisa = await pr_persetujuan.tandatangani(minta, actor)
    r = {**order["approval_request"], "chain": chain, "decision_note": notes or ""}
    if sisa:
        r.update({"level": sisa[0]["level"], "required_role": sisa[0].get("required_role") or ""})
        nama = [x.get("label") or f"Jenjang {x['level']}" for x in (kini, sisa[0])]
        order = await _tulis(order, {"approval_request": r}, "approved_level", f"{nama[0]} disetujui. Berikutnya {nama[1]}", oleh)
        await _catat(order, minta, actor, ev, "approve", notes, "makloon_order_approved_level")
        return order
    r.update({"decision": "approved", "decided_by": oleh, "decided_at": now_iso(), "level": 0})
    order = await _berlakukan(order, {"approval_status": "approved", "approval_amount": r["amount"], "approval_chain": chain, "approval_request": r},
                              actor, "Disetujui" + (f": {notes}" if notes else ""))
    await _catat(order, minta, actor, ev, "approve", notes, "makloon_order_approved")
    return order


async def _berlakukan(order: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any], catatan: str) -> Dict[str, Any]:
    """Tulisan akhir persetujuan di bawah kunci order; order baru sekalian menjalankan yang ditahan saat lahir (PO bahan, cadangan
    bahan). Mati di tengah → diteruskan `lanjutkan_setujui` dari niatnya."""
    lk = await saga.claim(COLL, order["id"], AKSI_SETUJU, actor=actor.get("name", ""),
                          precondition={"approval_status": MENUNGGU, "approval_request.id": order["approval_request"]["id"],
                                        "approval_request.level": order["approval_request"].get("level"), "status": order.get("status")},
                          niat={"isi": isi, "catatan": catatan, "pelaku": actor.get("name", "")})
    return await _jalankan(lk)


async def lanjutkan_setujui(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — persetujuan yang prosesnya mati sesudah kuncinya terpasang."""
    from services import niat
    return await _jalankan(await niat.ambil_kunci(COLL, doc, AKSI_SETUJU))


async def _jalankan(lk: Dict[str, Any]) -> Dict[str, Any]:
    from services import makloon_order_service as mos
    from services import material_reservation_service as cadangan
    kunci = lk[saga.LOCK]
    n, isi, tambah = kunci["niat"], dict(kunci["niat"]["isi"]), []
    minta = lk.get("approval_request") or {}
    try:
        if minta.get("kind") == LAHIR:
            if minta.get("material_po"):
                po = await mos.po_bahan_tertunda(lk, minta["material_po"], minta.get("by") or n["pelaku"])
                if po.get("id"):
                    isi.update({"po_id": po["id"], "po_number": po["po_number"]})
                    tambah.append(baris_riwayat("material_po_created", f"PO bahan {po['po_number']} dibuat", n["pelaku"]))
                else:
                    tambah.append(baris_riwayat("material_po_failed", "PO bahan belum bisa dibuat otomatis. Buat PO bahannya di Pesanan Pembelian", n["pelaku"]))
            await cadangan.reserve_for_mko(lk, n["pelaku"])
            if isi.get("po_id"):   # aman diulang; di dalam kunci supaya ikut diteruskan bila prosesnya mati
                await mos.taut_dokumen_order({**lk, "po_id": isi["po_id"]})
    except Exception as exc:
        await saga.mark_failed(COLL, lk["id"], str(getattr(exc, "detail", None) or exc))
        raise
    await pintu_status.tulis(COLL, {"id": lk["id"], f"{saga.LOCK}.token": kunci["token"]}, {
        "$set": {**isi, "updated_at": now_iso()}, "$unset": {saga.LOCK: ""},
        "$push": {"timeline": {"$each": [baris_riwayat("approved", n["catatan"], n["pelaku"]), *tambah]}}})
    return await db[COLL].find_one({"id": lk["id"]}, {"_id": 0})


async def tolak(mko_id: str, actor: Dict[str, Any], notes: str = "") -> Dict[str, Any]:
    """Tolak pengajuan. Order baru dibatalkan; perubahan pada order yang sudah berlaku dikembalikan dan ordernya berjalan lagi."""
    order = await _muat(mko_id)
    if not notes.strip():
        raise HTTPException(status_code=400, detail="Isi alasan penolakannya, supaya pembuat order tahu apa yang harus diubah.")
    minta, r = sebagai_permintaan(order), order["approval_request"]
    ev = await pr_persetujuan.jaga(minta, actor, "reject")
    putusan = {**r, "decision": "rejected", "decided_by": actor.get("name", ""), "decided_at": now_iso(), "decision_note": notes or ""}
    if r.get("kind") == LAHIR:
        from services.makloon_order_service import cancel_order
        order = await cancel_order(mko_id, reason=f"Tidak disetujui: {notes}" if notes else "Tidak disetujui", actor_name=actor.get("name", ""),
                                   prasyarat={"approval_status": MENUNGGU, "approval_request.id": r["id"]},
                                   tambahan={"approval_status": "rejected", "approval_request": putusan})
        pesan = f"{order.get('mko_number')} ditolak dan dibatalkan."
    else:
        isi: Dict[str, Any] = {"approval_status": r.get("before_status") or "", "approval_request": putusan}
        if r.get("before_steps"):
            isi.update(_kembali(order, r["before_steps"]))
        akibat = "Mitra dan ongkos langkah kembali seperti sebelumnya" if r.get("before_steps") else {
            KONTRAK: "Ongkos menurut kontraknya tidak dipakai: " + (
                "terima hasilnya dengan mengetik ongkos yang disepakati" if _status_langkah(order, r.get("seq")) == "issued" else "ganti mitra atau kontrak langkahnya"),
        }.get(r.get("kind"), "Nilai yang diketik tidak dipakai")
        order = await _tulis(order, isi, "change_rejected", f"Perubahan ditolak{': ' + notes if notes else ''}. {akibat}", actor.get("name", ""))
        pesan = f"Perubahan {order.get('mko_number')} ditolak. {akibat}, dan ordernya bisa dilanjutkan."
    await _catat(order, minta, actor, ev, "reject", notes, "makloon_order_rejected" if r.get("kind") == LAHIR else "makloon_order_change_rejected")
    return {**order, "pesan": pesan}


def _status_langkah(order: Dict[str, Any], seq: Any) -> str:
    return next((st.get("status") or "" for st in order.get("steps") or [] if st.get("seq") == seq), "")


def _kembali(order: Dict[str, Any], semula: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Isi langkah sebelum mitranya diganti; langkah yang sudah berjalan tidak disentuh."""
    from services.makloon_order_service import _recompute_status_and_costing
    baru = deepcopy(order)
    dulu = {int(x["seq"]): x for x in semula}
    for st in baru["steps"]:
        s = dulu.get(int(st.get("seq") or 0))
        if s and st.get("status") == "pending":
            for k in KOLOM_MITRA:
                st.pop(k, None)
            st.update({k: v for k, v in s.items() if k != "seq"})
    baru["planned_service_cost"] = round(sum(parse_decimal(st.get("tariff"), 2) for st in baru["steps"]), 2)
    _recompute_status_and_costing(baru)
    return {"steps": baru["steps"], "costing": baru.get("costing"), "planned_service_cost": baru["planned_service_cost"]}
