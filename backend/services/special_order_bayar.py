"""PP-10 — syarat bayar dan PPN sebuah Pesanan Khusus: ditentukan saat pesanan khususnya dibuat, terlihat sejak awal, dan dibawa ke pesanan
penjualannya. Dulu pesanan khusus selalu memakai termin bawaan PT tanpa menyebutnya: toko yang hanya boleh bayar di muka baru berhenti sesudah
desain, sample, dan harganya selesai.

`potret`          isian yang tersimpan di pesanan khusus (`cara_bayar_toko` yang menentukan bawaannya)
`keadaan`         yang tampil di layar: termin, PPN, dan apakah kredit tokonya sedang menahan. Tanpa angka uang: dibaca juga oleh desain dan R&D
`periksa_kunci`   sebelum harga dikunci: pesanan penjualannya pasti ditolak → ditolak sekarang, beserta jalannya
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException

from db import db
from services import cara_bayar_toko as cbt

#: Pesanan khusus lama belum menyimpan isian ini: terminnya diambil dari toko saat pesanan penjualannya dibuat.
ISIAN = ("payment_term_code", "payment_term_name", "payment_term_source", "payment_term_note", "tax_override", "tax_override_reason",
         "tax_override_by", "tax_source")


def kalimat(detail: Any) -> str:
    """Sebab penolakan yang bisa dibaca orang; dulu tersimpan apa adanya berisi kode program."""
    if isinstance(detail, dict):
        return str(detail.get("message") or detail.get("detail") or "Pesanan penjualannya belum bisa dibuat.")
    return str(detail or "Pesanan penjualannya belum bisa dibuat.")


async def _termin(customer: Dict[str, Any], entity_id: str, code: str) -> Dict[str, Any]:
    from services import credit_profile_service as cps
    if not code:
        t = await cbt.bawaan(customer, entity_id, khusus=True)
        return {"payment_term_code": t["code"], "payment_term_name": t["name"], "payment_term_source": t["sumber"], "payment_term_note": t["catatan"]}
    pilih = next((t for t in await cps.term_options(entity_id) if t["code"] == code), None)
    if not pilih:
        raise HTTPException(status_code=400, detail="Termin yang dipilih tidak ada atau sudah tidak dipakai. Pilih termin lain.")
    izin = (await cps.effective(customer["id"], entity_id, customer=customer)).get("allowed_term_codes") or []
    if izin and code not in izin:
        raise HTTPException(status_code=400, detail=f"Termin {pilih['name']} tidak diizinkan untuk {customer.get('name') or 'toko ini'}. Pilih termin lain.")
    await cbt.periksa_uang_muka(customer, entity_id, code)
    return {"payment_term_code": code, "payment_term_name": pilih["name"], "payment_term_source": "dipilih",
            "payment_term_note": cbt.di_luar_kartu(customer.get("payment_profile"), pilih)}


async def potret(customer: Dict[str, Any], entity_id: str, *, term_code: str, mode: str, alasan: str, pelaku: str) -> Dict[str, Any]:
    return {**await _termin(customer, entity_id, (term_code or "").strip()), **await cbt.pajak_pesanan(customer, entity_id, mode, alasan, pelaku)}


async def periksa_dilihat(dilihat: Any, entity_id: str, syarat: Dict[str, Any]) -> None:
    """Kartu tokonya diubah selagi formulirnya terbuka → ditanyakan dulu, sama dengan checkout."""
    beda = await cbt.beda_dilihat(dilihat.model_dump(), entity_id, syarat["payment_term_code"], syarat["tax_override"] == "non_ppn") if dilihat else None
    if beda:
        raise HTTPException(status_code=409, detail={"code": "SYARAT_BERUBAH", "items": [], "syarat": beda, "message": f"{beda['kalimat']} Pesanan khusus belum dibuat; periksa dulu yang baru."})


def warisan(od: Dict[str, Any]) -> Dict[str, Any]:
    """Pajak yang sudah diputus di pesanan khususnya dibawa ke pesanan penjualan: pengunci harganya tidak perlu izin tanpa PPN lagi."""
    if "tax_override" not in od:
        return {}
    return {"pajak": {k: od.get(k) or "" for k in ("tax_override", "tax_override_reason", "tax_override_by", "tax_source")}}


async def _gerbang(od: Dict[str, Any], code: str, nilai: float) -> Dict[str, Any]:
    from services import credit_gate as cg
    return await cg.evaluate(customer_id=od["customer_id"], entity_id=od.get("entity_id") or "", checkpoint=cg.PESANAN_DIBUAT,
                             order_amount=nilai, term_code=code)


async def _kini(od: Dict[str, Any]) -> tuple:
    customer = await db.customers.find_one({"id": od.get("customer_id")}, {"_id": 0}) or {"id": od.get("customer_id") or ""}
    code = od.get("payment_term_code") or ""
    if code:
        return customer, {k: od.get(k) or "" for k in ISIAN}
    return customer, await potret(customer, od.get("entity_id") or "", term_code="", mode="", alasan="", pelaku="")


def _sebab(g: Dict[str, Any]) -> str:
    """Yang menahan, tanpa angka uang."""
    from services.syarat_kirim import JUDUL
    kode = [r["code"] for r in g["reasons"] if r["result"] in ("tahan", "tolak")]
    if "TERMIN_TIDAK_DIIZINKAN" in kode:
        return "Terminnya tidak diizinkan untuk toko ini."
    return next((f"{JUDUL[k]}." for k in kode if k in JUDUL), "")


async def keadaan(od: Dict[str, Any]) -> Dict[str, Any]:
    """{termin…, ppn…, uang_muka_wajib, kredit: {tertahan, sebab}} untuk layar pesanan khusus."""
    customer, isi = await _kini(od)
    out = {**isi, "uang_muka_wajib": await cbt.uang_muka_khusus(customer["id"], od.get("entity_id") or ""), "kredit": {"tertahan": False, "sebab": ""}}
    if od.get("linked_sales_order_id") or od.get("status") in ("cancelled", "rejected", "completed", "delivered"):
        return out
    from services import credit_gate as cg
    g = await _gerbang(od, isi["payment_term_code"], float(od.get("total_amount") or 0))
    if g["result"] in (cg.TAHAN, cg.TOLAK):
        out["kredit"] = {"tertahan": True, "sebab": _sebab(g)}
    return out


async def periksa_kunci(od: Dict[str, Any], nilai: float) -> None:
    """Harga tidak dikunci bila pesanan penjualannya pasti ditolak (termin tidak diizinkan, uang muka kurang, kredit tertahan)."""
    from services import credit_gate as cg
    customer, isi = await _kini(od)
    await cbt.periksa_uang_muka(customer, od.get("entity_id") or "", isi["payment_term_code"])
    g = await _gerbang(od, isi["payment_term_code"], nilai)
    if g["result"] == cg.TOLAK:
        raise HTTPException(status_code=409, detail={"code": "TERMIN_KHUSUS", "message": (
            f"Harga belum dikunci: termin {isi['payment_term_name'] or isi['payment_term_code']} tidak diizinkan untuk {customer.get('name') or 'toko ini'}. "
            "Ganti terminnya di sini, lalu kunci lagi.")})
    if g["result"] == cg.TAHAN:
        raise HTTPException(status_code=409, detail={"code": "KREDIT_TERTAHAN", "message": (
            f"Harga belum dikunci: {_sebab(g) or 'Kredit toko ini tertahan.'} Pilih termin bayar di muka, tunggu pembayarannya dicatat, atau minta "
            "Finance memberi izin kredit, lalu kunci lagi.")})


async def ubah(od: Dict[str, Any], *, term_code: str, mode: Optional[str], alasan: str, pelaku: Dict[str, Any]) -> Dict[str, Any]:
    """Ganti termin atau PPN selama pesanan penjualannya belum lahir. `mode=None` = PPN-nya tetap."""
    from core_utils import now_iso
    if od.get("linked_sales_order_id"):
        raise HTTPException(status_code=409, detail="Pesanan penjualannya sudah dibuat. Termin dan PPN diubah lewat Ubah pesanan di pesanan itu.")
    customer = await db.customers.find_one({"id": od["customer_id"]}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    isi = await potret(customer, od.get("entity_id") or "", term_code=term_code, mode=mode or "", alasan=alasan, pelaku=pelaku.get("name") or "")
    if mode is None:
        isi.update(warisan(od).get("pajak") or {})
    r = await db.special_orders.update_one({"id": od["id"], "linked_sales_order_id": {"$in": [None, ""]}, "payment_term_code": od.get("payment_term_code")}, {"$set": {**isi, "updated_at": now_iso()}})
    if not r.matched_count:
        raise HTTPException(status_code=409, detail="Pesanan khusus ini baru saja diubah orang lain atau pesanan penjualannya baru dibuat. Muat ulang, lalu coba lagi.")
    return isi
