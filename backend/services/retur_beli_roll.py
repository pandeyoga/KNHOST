"""P2-A (temuan 4 dan 5) — roll yang DIPEGANG retur lewat pemasok, dari diajukan sampai rollnya keluar atau kembali.

Dulu persetujuan retur lewat pemasok tidak menahan apa pun. Roll yang sama bisa diretur lagi lewat retur lain (kainnya sudah pergi,
lalu "barang kembali" membuatnya tersedia lagi), atau dipesan pelanggan dan kemudian dilepas oleh retur itu. Sekarang:

  * Disetujui = semua rollnya ditahan, atau returnya tidak jadi disetujui dan disebut roll mana, dipakai dokumen apa (`tahan`).
  * Yang ditahan berstatus karantina dan bertanda `supplier_return_ref` {id, no, asal}. Hanya retur pemegangnya yang boleh
    memindahkan statusnya; pintu lain ditolak di satu tempat, `roll_state.transition` (`pemegang_lain`).
  * Dilepas (`lepas`) = kembali ke status asalnya: retur dibatalkan sebelum dikirim, persetujuannya tidak jadi, atau sisa roll yang
    hanya diretur sebagian.

PP-06 (PG-849) — ditahannya sejak returnya DIAJUKAN (`ajukan`), bukan menunggu disetujui: di sela itu rollnya dijual, lalu returnya tidak bisa
disetujui dan klaim ke pemasoknya hangus. Ditolak atau dihapus → dilepas ke keadaan asalnya. Retur yang sudah menunggu dari sebelum aturan ini
ditahan saat disetujui, seperti dulu.

Retur dari sebelum aturan P2-A: rollnya ditahan saat dikirim. Penanda lama di roll yang returnya sudah selesai tidak menghalangi siapa pun."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from db import db
from services import hak_roll
from services import purchase_return_state as prs
from services import roll_state as _rs

KELUAR = "returned_supplier"
BELUM_SELESAI = (prs.REQUESTED, prs.SHIPPED, prs.REJECTED)
AKSI_TAHAN, AKSI_LEPAS = "purchase_return_hold", "purchase_return_release"
SARAN = "Lepas dulu dari dokumen itu, atau batalkan retur ini."


def roll_ids(ret: Dict[str, Any]) -> List[str]:
    return list(dict.fromkeys(r for it in ret.get("items") or [] for r in it.get("roll_ids") or []))


def dipegang(roll: Optional[Dict[str, Any]], return_id: str) -> bool:
    return ((roll or {}).get("supplier_return_ref") or {}).get("id") == return_id


async def yang_dipegang(ret: Dict[str, Any]) -> List[str]:
    return sorted([r["id"] async for r in db.inventory_rolls.find({"id": {"$in": roll_ids(ret)}, "status": "quarantine", "supplier_return_ref.id": ret["id"]},
                                                                  {"_id": 0, "id": 1})])


def _rujukan(ret: Dict[str, Any]) -> Dict[str, str]:
    return {"type": "purchase_return", "id": ret["id"], "no": ret.get("number", "")}


def _masih_memegang(ret: Dict[str, Any], roll_id: str = "") -> bool:
    if ret.get("saga_lock"):   # sedang disetujui, dikirim, atau diterima
        return True
    if ret.get("status") == "pending_approval":
        return bool(ret.get("supplier_flow"))
    if ret.get("status") != "approved":
        return False
    if ret.get("supplier_status") in BELUM_SELESAI:
        return True
    return any(not e.get("goods_back_at") and roll_id in ("", e.get("roll_id")) for e in ret.get("supplier_rejected_rolls") or [])


async def yang_masih_memegang(return_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """Dari id retur yang tertulis di roll: yang benar-benar masih memegang barangnya."""
    return {r["id"]: r async for r in db.purchase_returns.find({"id": {"$in": list(return_ids)}}, {
        "_id": 0, "id": 1, "number": 1, "status": 1, "supplier_flow": 1, "supplier_status": 1, "saga_lock": 1, "supplier_rejected_rolls": 1}) if _masih_memegang(r)}


async def penanda_boleh(pilih: Dict[str, Any], return_id: str = "") -> Dict[str, Any]:
    """Syarat tulis: penanda retur di roll `pilih` boleh kosong, milik `return_id` sendiri, atau penanda lama yang returnya sudah
    selesai. Karena menjadi syarat tulisnya, tahanan yang dipasang tepat di antara membaca dan menulis tetap menang."""
    ada = [x for x in await db.inventory_rolls.distinct("supplier_return_ref.id", {
        "$and": [pilih, {"supplier_return_ref.id": {"$nin": [None, "", return_id]}}]}) if x]
    memegang = await yang_masih_memegang(ada) if ada else {}
    boleh = ["", *([return_id] if return_id else []), *(x for x in ada if x not in memegang)]
    return {"$or": [{"supplier_return_ref": None}, {"supplier_return_ref.id": None}, {"supplier_return_ref.id": {"$in": boleh}}]}


async def sebab(roll_id: str, ret: Dict[str, Any]) -> str:
    """Nomor roll dan kenapa retur ini tidak bisa memegangnya, menyebut dokumen yang memakainya."""
    from services.manual_issue_service import alasan_tidak_tersedia
    r = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not r:
        return f"{roll_id} (tidak ditemukan)"
    no, lain = r.get("roll_no") or roll_id, (r.get("supplier_return_ref") or {}).get("id") or ""
    if lain and lain != ret["id"] and (p := (await yang_masih_memegang([lain])).get(lain)):
        return f"{no} (sudah dipegang retur {p.get('number', '')})"
    if r.get("status") == KELUAR:
        dok = await db.purchase_returns.find_one({"id": (r.get("returned_ref") or {}).get("id") or "-"}, {"_id": 0, "number": 1}) or {}
        return f"{no} (sudah keluar lewat retur {dok.get('number', '')})" if dok else f"{no} (sudah diretur ke pemasok)"
    if r.get("status") == "quarantine":
        return f"{no} (sedang diubah orang lain)"
    from services import pemegang_roll
    kata = await pemegang_roll.inti(r) or (await alasan_tidak_tersedia(r, entity_id=ret.get("entity_id") or "")).split(" — ")[0].rstrip(".")
    return f"{no} ({kata or 'sedang diubah orang lain'})"


async def tahan(ret: Dict[str, Any], actor: str) -> None:
    """Pegang semua roll retur ini (aman diulang). Ada yang tidak bisa → `ValueError` yang menyebut roll dan dokumen pemakainya;
    yang sempat ditahan tetap ditahan, pemanggil yang memutuskan melepasnya."""
    gagal = []
    for rid in roll_ids(ret):
        for _ in range(_rs.ULANG_TAHANAN):
            roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}) or {}
            asal, panjang = roll.get("status"), roll.get("length_remaining") or 0
            jadi = dipegang(roll, ret["id"]) and asal == "quarantine"
            if jadi or asal not in ("available", "quarantine") or panjang <= 0:
                break
            jadi = await _rs.transition(
                rid, "quarantine", from_=asal, actor=actor, action=AKSI_TAHAN, ref=_rujukan(ret),
                reason=f"ditahan untuk retur beli {ret.get('number', '')} ke pemasok",
                extra_filter={"owner_entity_id": ret.get("entity_id"), "length_remaining": panjang, "length_reserved": {"$not": {"$gt": 0}},
                              "$and": [await penanda_boleh({"id": rid}, ret["id"])],
                              **({"active_movement": None} if asal == "available" else {})},
                extra_set={"supplier_return_ref": {**_rujukan(ret), "asal": asal}}, rebuild=False)
            if jadi or not await db.inventory_rolls.count_documents({"id": rid, "status": asal, "length_remaining": {"$ne": panjang}}):
                break      # selain panjang yang keburu dipotong orang, dibaca lagi tidak mengubah jawabannya
        if not jadi:
            gagal.append(rid)
    await hak_roll.sesudah_fakta(await saldo(ret))
    if gagal:
        raise ValueError(f"Roll {', '.join([await sebab(r, ret) for r in gagal])} tidak bisa ditahan untuk retur "
                         f"{ret.get('number', '')}. {SARAN}")


async def ajukan(ret: Dict[str, Any], actor: str) -> None:
    """Retur lewat pemasok yang baru diajukan memegang rollnya. Ada yang tidak bisa → semuanya dilepas lagi dan `ValueError` menyebut sebabnya;
    pemanggil mengurungkan pengajuannya. Aman diulang."""
    if ret.get("supplier_flow") and ret.get("status") == "pending_approval" and roll_ids(ret):
        if ret.get("dampak_diajukan") is None:   # penyetuju tetap melihat pesanan yang kehilangan barang, walau rollnya sudah ditahan
            from services.purchase_return_service import janji_terdampak
            await db.purchase_returns.update_one({"id": ret["id"], "dampak_diajukan": {"$exists": False}}, {"$set": {"dampak_diajukan": await janji_terdampak(ret)}})
        try:
            await tahan(ret, actor)
        except ValueError:
            await lepas(ret, actor, f"pengajuan retur {ret.get('number', '')} tidak jadi")
            raise
        if ubah := await ikuti_panjang(ret):
            await db.purchase_returns.update_one({"id": ret["id"], "status": "pending_approval"}, {"$set": ubah})
            ret.update(ubah)


async def _panjang(ret: Dict[str, Any]) -> Dict[str, float]:
    return {r["id"]: round(float(r.get("length_remaining") or 0), 2) async for r in db.inventory_rolls.find(
        {"id": {"$in": roll_ids(ret)}}, {"_id": 0, "id": 1, "length_remaining": 1})}


async def ikuti_panjang(ret: Dict[str, Any]) -> Dict[str, Any]:
    """PP-06 — jumlah dan nilai baris mengikuti panjang roll yang benar-benar ditahan: selagi diajukan, rollnya bisa keburu dipotong. Baris yang
    meretur rollnya utuh tetap utuh; yang sebagian paling banyak sepanjang rollnya. → kolom retur yang berubah ({} = tidak ada)."""
    from services.purchase_return_service import _retotal
    kini, items, catatan = await _panjang(ret), [], []
    for it in ret.get("items") or []:
        lama = {k: round(float(v or 0), 2) for k, v in (it.get("roll_qtys") or {}).items() if k in kini}
        beda = [r for r in lama if abs(lama[r] - kini[r]) > 0.005]
        if not beda:
            items.append(it)
            continue
        jumlah, total = float(it.get("quantity") or 0), round(sum(kini[r] for r in lama), 2)
        nomor = {m["roll_id"]: m.get("roll_no") or m["roll_id"] for m in it.get("rolls") or []}
        catatan += [f"{nomor.get(r, r)} dari {lama[r]:g} menjadi {kini[r]:g} {it.get('unit') or ''}".strip() for r in beda]
        items.append({**{k: v for k, v in it.items() if k not in ("quantity_input", "unit_input")},
                      "quantity": total if jumlah >= sum(lama.values()) - 0.01 else min(jumlah, total), "roll_qtys": {**it["roll_qtys"], **{r: kini[r] for r in lama}},
                      "rolls": [{**m, "length_remaining": kini.get(m["roll_id"], m.get("length_remaining"))} for m in it.get("rolls") or []]})
    return {**await _retotal(ret, items), "panjang_disesuaikan": catatan} if catatan else {}


async def saldo(ret: Dict[str, Any], ids: Optional[Iterable[str]] = None) -> List[Dict[str, str]]:
    """Saldo barang roll retur ini sesudah status rollnya berubah. → barangnya, untuk menghitung ulang janji pesanannya."""
    seg: Set[Tuple[str, str, str]] = set()
    async for r in db.inventory_rolls.find({"id": {"$in": list(ids if ids is not None else roll_ids(ret))}},
                                           {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1}):
        seg.add((r.get("product_id") or "", r.get("warehouse_id") or "", r.get("owner_entity_id") or ""))
    await _rs.rebuild_segments(seg)
    return [{"product_id": p, "owner_entity_id": e} for p, _, e in seg]


def status_asal(roll: Dict[str, Any], ret: Dict[str, Any], jenis: str = "") -> str:
    """G7-T2 (B1) — status roll sebelum retur ini menyentuhnya. Tahanan selama retur berjalan bukan status asal; potongan tidak
    mewarisi riwayat induknya, jadi dibaca dari penanda dan catatan yang disalin saat dipotong."""
    jejak = [h["from"] for h in roll.get("status_history") or [] if h.get("ref_id") == ret["id"] and h.get("from")]
    if dipegang(roll, ret["id"]):
        return roll["supplier_return_ref"].get("asal") or (jejak[0] if jejak else "available")
    if jejak:
        return jejak[0]
    if roll.get("status") != KELUAR:   # belum pernah keluar untuk retur ini
        return roll.get("status") or "available"
    return "quarantine" if jenis == "qc_reject_return" else roll.get("returned_from_status") or "available"


async def lepas(ret: Dict[str, Any], actor: str, alasan: str, ids: Optional[Iterable[str]] = None) -> int:
    """Lepas roll yang dipegang retur ini ke status asalnya (aman diulang). `ids` kosong = semuanya. Yang masih ditahan pihak lain
    (mutu, gudang) mendarat di `blocked`, seperti pelepasan lain."""
    from services.roll_hold_service import aktif, selaraskan
    ids = list(ids if ids is not None else roll_ids(ret))
    n = 0
    async for r in db.inventory_rolls.find({"id": {"$in": ids}, "status": "quarantine", "supplier_return_ref.id": ret["id"]}, {"_id": 0}):
        n += await _rs.transition(r["id"], status_asal(r, ret), from_="quarantine", actor=actor, action=AKSI_LEPAS, reason=alasan,
                                  ref=_rujukan(ret), extra_filter={"supplier_return_ref.id": ret["id"]},
                                  extra_set={"supplier_return_ref": None}, rebuild=False)
        if aktif(r):   # ditahan mutu selagi dipegang retur: yang kembali ke karantina pun tetap tertahan
            await selaraskan(r["id"])
    await hak_roll.sesudah_fakta(await saldo(ret, ids))
    return n


async def wajib_pilih_roll(items: Iterable[Dict[str, Any]], entity_id: str) -> None:
    """Temuan 13 — retur lewat pemasok menahan, mengirim, dan menerima kembali ROLL. Per jumlah tidak ada yang bisa ditahan, jadi
    barang yang punya roll harus dipilih rollnya."""
    for it in items:
        if not it.get("roll_ids") and float(it.get("quantity") or 0) > 0 and await db.inventory_rolls.find_one(
                {"product_id": it.get("product_id"), "owner_entity_id": entity_id}, {"_id": 1}):
            raise ValueError(f"Pilih rollnya untuk {it.get('sku') or it.get('product_name') or it.get('product_id')}. Retur lewat pemasok "
                             "menahan roll itu sampai pemasok menjawab, jadi tidak bisa per jumlah.")


async def dipakai_retur_lain(ids: Iterable[str]) -> Dict[str, str]:
    """`{roll: nomor retur}` untuk roll yang sudah ada di retur beli lain yang belum selesai (daftar pilihan roll)."""
    ids, out = set(ids), {}
    if not ids:
        return out
    async for r in db.purchase_returns.find({"items.roll_ids": {"$in": list(ids)}, "stock_adjusted": {"$ne": True}, "$or": [
            {"status": {"$in": ["draft", "pending_approval"]}}, {"status": "approved", "supplier_status": {"$in": list(BELUM_SELESAI)}}]},
            {"_id": 0, "number": 1, "items.roll_ids": 1}):
        out.update({x: r.get("number", "") for x in roll_ids(r) if x in ids})
    return out


async def tolak_bila_dipegang(rolls: Iterable[Dict[str, Any]], kecuali: str = "") -> None:
    """Untuk pintu lain yang hendak memindahkan roll karantina: sebut retur yang memegangnya sebelum apa pun ditulis."""
    rolls = list(rolls)
    penanda = {r["id"]: (r.get("supplier_return_ref") or {}).get("id") or "" for r in rolls}
    pegang = await yang_masih_memegang({x for x in penanda.values() if x and x != kecuali})
    kena = [(r.get("roll_no") or r["id"], pegang[penanda[r["id"]]].get("number", "")) for r in rolls if penanda[r["id"]] in pegang]
    if kena:
        raise ValueError(f"Roll {', '.join(f'{no} (retur {dok})' for no, dok in kena)} sedang dipegang retur ke pemasok. Selesaikan atau "
                         "batalkan retur itu dulu.")
