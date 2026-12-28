"""PP-13 — NOTA DEBIT retur beli yang memotong hutang: satu pembaca yang masih tersedia, dan satu catatan pemakaian.

Retur beli yang disetujui potong hutang sudah mendebit akun hutang (`gl_service.post_purchase_return`). Memotongkannya ke tagihan hanya
menurunkan sisa tagihan: pelunasan non-kas TANPA jurnal. Pemakaiannya tercatat di dua tempat, dan keduanya selalu dibaca bersama (`pakaian`):

* `contra_bons.deductions` (`kind: "purchase_return"`): dipesan sejak ditambahkan, diterapkan saat kontrabonnya pertama kali dibayar;
* `nota_debit_pemakaian`: potongan saat tagihannya dibayar langsung (`ap_payment_service`). Bentuk: `{id (tetap, dari niat bayar), entity_id,
  supplier_id, dokumen_id, dokumen_nomor, nominal, sumber: [{id, nomor, nominal}], tanggal, status: dipesan → diterapkan | batal}`.

Memesan nota selalu di bawah kunci notanya (`purchase_returns`, aksi `contra_bon_deduction`), sama dengan kontrabon (G1-F, KB-01): dua
pembayaran bersamaan tidak pernah memotong nota yang sama melebihi nilainya."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db

COLL = "nota_debit_pemakaian"
METODE = "nota_debit:deduction"
KUNCI = "contra_bon_deduction"
EPS = 0.01
PESAN_BERUBAH = "Nota debit pemasok ini baru saja dipakai pembayaran lain sejak dihitung. Muat ulang lalu ulangi. Tidak ada uang yang bergerak."


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def nilai_nota(ret: Dict[str, Any]) -> float:
    """Nilai nota debit = DPP + PPN (`grand_total`), sama dengan yang didebit jurnal returnya ke hutang (A3 retur, pelatihan 18 Nov). Retur
    lama tanpa `grand_total` = DPP."""
    return _r(ret.get("grand_total") if ret.get("grand_total") not in (None, "") else ret.get("total_amount"))


async def pakaian(ref_ids: Optional[List[str]] = None, *, kecuali_cb: str = "") -> Dict[str, Dict[str, Any]]:
    """{id retur: {dipakai, diterapkan, di: [{jenis, id, nomor, nominal, status, diterapkan}]}}. `dipakai` = dipesan + diterapkan (tidak boleh
    dipakai dokumen lain); `diterapkan` = sudah menurunkan sisa tagihan (PG-523: sejak kontrabonnya pertama dibayar, bukan saat lunas)."""
    from services.contra_bon_service import COLL as KONTRABON, HOLDING_STATUSES, potongan_sudah_diterapkan
    out: Dict[str, Dict[str, Any]] = {}
    pilih = set(ref_ids) if ref_ids is not None else None

    def catat(rid: str, nominal: float, diterapkan: bool, asal: Dict[str, Any]) -> None:
        if pilih is not None and rid not in pilih:
            return
        x = out.setdefault(rid, {"dipakai": 0.0, "diterapkan": 0.0, "di": []})
        x["dipakai"] = _r(x["dipakai"] + nominal)
        x["diterapkan"] = _r(x["diterapkan"] + (nominal if diterapkan else 0))
        x["di"].append({**asal, "nominal": nominal, "diterapkan": diterapkan})
    q: Dict[str, Any] = {"status": {"$in": list(HOLDING_STATUSES)}, "deductions.kind": "purchase_return"}
    if pilih is not None:
        q["deductions.ref_id"] = {"$in": list(pilih)}
    if kecuali_cb:
        q["id"] = {"$ne": kecuali_cb}
    async for cb in db[KONTRABON].find(q, {"_id": 0, "id": 1, "number": 1, "status": 1, "deductions": 1, "potongan_diterapkan": 1, "payments": 1}):
        tutup = potongan_sudah_diterapkan(cb)
        for d in cb.get("deductions") or []:
            if d.get("kind") == "purchase_return" and d.get("ref_id"):
                catat(d["ref_id"], _r(d.get("amount")), bool(d.get("applied_at")) or (tutup and not d.get("sesudah_bayar")),
                      {"jenis": "kontrabon", "id": cb.get("id", ""), "nomor": cb.get("number", ""), "status": cb.get("status", "")})
    q = {"status": {"$in": ["dipesan", "diterapkan"]}, **({"sumber.id": {"$in": list(pilih)}} if pilih is not None else {})}
    async for p in db[COLL].find(q, {"_id": 0}):
        for s in p.get("sumber") or []:
            catat(s["id"], _r(s.get("nominal")), p["status"] == "diterapkan",
                  {"jenis": "tagihan", "id": p.get("dokumen_id", ""), "nomor": p.get("dokumen_nomor", ""), "status": p["status"]})
    return out


async def tersedia(supplier_id: str, entity_id: str = "", *, kecuali_cb: str = "", per_tanggal: str = "") -> Dict[str, Any]:
    """Nota debit pemasok yang masih bisa memotong tagihan: `{tersedia, sumber: [{id, nomor, tanggal, total, sisa, …}], ditahan, belum_berlaku}`.

    Retur yang disetujui potong hutang (`ap_credit`); yang terjadi sebelum tagihannya dibuat tidak ikut (P2-A), nilainya sudah mengurangi
    jumlah yang ditagih. `ditahan` = yang sedang dipegang kontrabon yang belum dibayar, dengan nomornya (PG-1123). `per_tanggal` = tanggal
    bayar: nota yang disetujui sesudahnya disebut di `belum_berlaku`."""
    from services.book_date import tanggal_buku
    from services.vendor_bill_service import retur_sebelum_ditagih
    q: Dict[str, Any] = {"supplier_id": supplier_id or "__none__", "status": "approved", "supplier_outcome": "ap_credit"}
    if entity_id and entity_id != "all":
        q["entity_id"] = entity_id
    nota = await db.purchase_returns.find(q, {"_id": 0}).sort("approved_at", 1).to_list(None)
    lewati = await retur_sebelum_ditagih(nota)
    nota = [r for r in nota if r["id"] not in lewati]
    dipakai = await pakaian([r["id"] for r in nota], kecuali_cb=kecuali_cb) if nota else {}
    out: Dict[str, Any] = {"tersedia": 0.0, "sumber": [], "ditahan": [], "belum_berlaku": []}
    for r in nota:
        x = dipakai.get(r["id"]) or {"dipakai": 0.0, "di": []}
        nomor, total = r.get("debit_note_number") or r.get("number", ""), nilai_nota(r)
        out["ditahan"] += [{"nomor": nomor, "nominal": d["nominal"], "kontrabon_id": d["id"], "kontrabon": d["nomor"], "status": d["status"], "jenis": "nota_debit"}
                           for d in x["di"] if d["jenis"] == "kontrabon" and not d["diterapkan"]]
        sisa = _r(total - x["dipakai"])
        if sisa <= EPS:
            continue
        saat = r.get("approved_at") or r.get("created_at", "")
        baris = {"id": r["id"], "nomor": nomor, "tanggal": saat, "total": total, "sisa": sisa, "po_number": r.get("po_number", ""),
                 "reason": r.get("reason", ""), "entity_id": r.get("entity_id", "")}
        if per_tanggal and saat and tanggal_buku(saat) > per_tanggal:
            out["belum_berlaku"].append(baris)
            continue
        out["sumber"].append(baris)
        out["tersedia"] = _r(out["tersedia"] + sisa)
    return out


def bagi(sumber: List[Dict[str, Any]], nominal: float) -> List[Dict[str, Any]]:
    """Nota yang tertua dipakai lebih dulu: `[{id, nomor, nominal}]`."""
    out, sisa = [], _r(nominal)
    for s in sumber:
        ambil = _r(min(sisa, _r(s["sisa"])))
        if ambil <= EPS:
            continue
        out.append({"id": s["id"], "nomor": s.get("nomor", ""), "nominal": ambil})
        sisa = _r(sisa - ambil)
    return out


async def ambil(pid: str) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one({"id": pid or "__none__"}, {"_id": 0})


async def dengan_kunci(ref_ids: List[str], actor_name: str, kerja: Any) -> Any:
    """Jalankan `kerja()` sambil memegang kunci setiap notanya, berurutan menurut id supaya dua pemesan tidak saling menunggu. Notanya sedang
    dipegang proses lain → 409 dari `atomic_claim`."""
    from services import atomic_claim as saga
    dipegang: List[tuple] = []
    try:
        for rid in sorted(set(ref_ids)):
            k = await saga.claim("purchase_returns", rid, KUNCI, actor=actor_name)
            dipegang.append((rid, k[saga.LOCK]["token"]))
        return await kerja()
    finally:
        for rid, token in dipegang:
            await saga.release("purchase_returns", rid, token)


async def pastikan_cukup(sumber: List[Dict[str, Any]], *, kecuali_cb: str = "") -> None:
    """Di bawah `dengan_kunci`: setiap notanya masih sah dan sisanya masih cukup, dibaca segar."""
    dipakai = await pakaian([s["id"] for s in sumber], kecuali_cb=kecuali_cb)
    async for r in db.purchase_returns.find({"id": {"$in": [s["id"] for s in sumber]}}, {"_id": 0}):
        minta = _r(sum(s["nominal"] for s in sumber if s["id"] == r["id"]))
        if r.get("status") != "approved" or r.get("supplier_outcome") != "ap_credit" or \
                minta > nilai_nota(r) - (dipakai.get(r["id"]) or {}).get("dipakai", 0.0) + EPS:
            raise HTTPException(status_code=409, detail=PESAN_BERUBAH)


async def pesan(*, pid: str, entity_id: str, supplier_id: str, dokumen_id: str, dokumen_nomor: str, nominal: float, sumber: List[Dict[str, Any]],
                actor: Dict[str, Any], tanggal: str = "", extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """NIAT pemakaian ber-id tetap. Yang sudah ada (kiriman ulang) dipakai apa adanya."""
    async def simpan() -> Dict[str, Any]:
        lama = await ambil(pid)
        if lama and lama.get("status") != "batal":
            return lama
        if lama:
            raise HTTPException(status_code=409, detail=PESAN_BERUBAH)
        await pastikan_cukup(sumber)
        now = now_iso()
        doc = {"id": pid, "entity_id": entity_id, "supplier_id": supplier_id, "dokumen_id": dokumen_id, "dokumen_nomor": dokumen_nomor,
               "nominal": _r(nominal), "sumber": list(sumber), "tanggal": tanggal or now, "status": "dipesan", "created_by": actor.get("name", ""),
               "created_by_id": actor.get("id", ""), "created_at": now, "updated_at": now, **(extra or {})}
        await db[COLL].insert_one(dict(doc))
        return doc
    return await dengan_kunci([s["id"] for s in sumber], actor.get("name", ""), simpan)


async def batal(pid: str, why: str) -> None:
    """Yang belum diterapkan dilepas (niat bayar dibatalkan). Yang sudah diterapkan tidak berubah."""
    await db[COLL].update_one({"id": pid, "status": "dipesan"}, {"$set": {"status": "batal", "batal_alasan": why[:300], "updated_at": now_iso()}})


async def terapkan(pid: str) -> None:
    """Sisa tagihannya sudah turun → `diterapkan` (idempoten)."""
    await db[COLL].update_one({"id": pid, "status": "dipesan"}, {"$set": {"status": "diterapkan", "diterapkan_at": now_iso(), "updated_at": now_iso()}})


async def batalkan_potongan(bill: Dict[str, Any], pay: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tarik SATU potongan nota debit dari tagihan yang dibayar langsung: tagihan terbuka lagi sebesar potongannya, notanya tersedia lagi. Tanpa
    jurnal, karena memotongnya juga tanpa jurnal. Pintunya `POST /vendor-bills/{id}/payments/{pid}/void`, yang sudah memeriksa izin,
    kontrabon, dan alasan (`bill_payment_void_service.periksa`)."""
    from pymongo import ReturnDocument

    from core_utils import rupiah, timeline_entry
    from dependencies import audit
    from services import atomic_claim as saga
    from services import bill_payment_void_service as bpv
    from services import uang_muka_mundur as umm
    nama, amount = actor.get("name", ""), _r(pay.get("amount"))
    p = await ambil(pay.get("nota_pemakaian_id") or "")
    lanjut = bool(p) and p.get("status") == "batal" and p.get("batal_pembayaran_id") == pay.get("id")
    if not p or p.get("dokumen_id") != bill.get("id") or (p.get("status") != "diterapkan" and not lanjut):
        raise HTTPException(status_code=409, detail="Potongan nota debit ini tidak bisa ditarik: catatan pemakaiannya tidak ditemukan atau belum "
                                                    "selesai diterapkan. Muat ulang.")
    klaim = await saga.claim("vendor_bills", bill["id"], "vendor_bill_payment_void", actor=nama, niat=bpv.niat_batal(pay, alasan, actor),
                             precondition={"payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}})
    token = klaim[saga.LOCK]["token"]
    try:   # P1-F — uang muka dari kelebihan pelunasan ini ditahan dulu; sudah dipakai → ditolak
        mundur = await umm.tahan({bill["id"]: amount}, pemilik=pay["id"], alasan=alasan, oleh=nama)
    except HTTPException:
        await saga.release("vendor_bills", bill["id"], token)
        raise
    now = now_iso()
    await db[COLL].update_one({"id": p["id"], "status": "diterapkan"}, {"$set": {
        "status": "batal", "batal_alasan": alasan[:300], "batal_pembayaran_id": pay["id"], "dibatalkan_oleh": nama, "dibatalkan_at": now, "updated_at": now}})
    ikut = await umm.tuntaskan(mundur, alasan=alasan, oleh=nama)
    baru = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"], "saga_lock.token": token, "payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}},
        {"$set": {"payments.$.voided": True, "payments.$.voided_at": now, "payments.$.voided_by": nama, "payments.$.void_reason": alasan,
                  "status": "posted", "payment_status": "partial", "updated_at": now},
         "$inc": {"amount_paid": -amount}, "$unset": umm.LEPAS_TAGIHAN,
         "$push": {"timeline": timeline_entry("payment_voided", "Potongan nota debit ditarik", nama, f"{rupiah(amount)} · nota debitnya tersedia lagi · {alasan}{ikut}")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Tagihan baru saja berubah. Muat ulang lalu tarik lagi.")
    from services.vendor_bill_service import bill_financials
    await db.vendor_bills.update_one({"id": bill["id"]}, {"$set": {"payment_status": bill_financials(baru)["payment_status"]}})
    await bpv.turunan(baru, pay, alasan, nama)
    await saga.release("vendor_bills", bill["id"], token)
    await audit(nama, "vendor_bill_payment_voided", "vendor_bill", bill["id"],
                {"payment_id": pay["id"], "amount": amount, "nota_pemakaian": p["id"], "metode": METODE}, reason=alasan)
    return await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0, saga.LOCK: 0})
