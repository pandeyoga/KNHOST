"""PP-15 (PG-367) — ongkir retur yang dibayar dari kas atau bank selalu punya transaksi kasnya.

Jurnalnya tetap milik dokumennya (ongkir retur `return_logistics`, kiriman retur `return_manifest`); kasnya lahir lewat pembuat kas satu pintu,
satu per jurnal (`ref_id` = id jurnal), dan batal bersama jurnal itu. Jadi saldo kas di layar, opname, dan buku besar turun bersama."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException

from db import db

KATEGORI = "ongkir retur"


async def rekening(entity_id: str, kode: str, account_id: str, nominal: float, actor: Dict[str, Any], dok: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan: rekening yang membayar dan akun kasnya. {} = tidak ada kas yang dicatat: dibayar lewat hutang, atau PT ini tidak
    punya satu pun rekening jenis itu (jurnalnya bertanda `kas_belum_tertaut`, seperti sebelumnya). Beberapa rekening dan belum dipilih, atau
    butuh orang kedua → `ValueError` berkalimat."""
    from services import bank_service as bs
    from services import cash_account_mode, cash_ledger, uang_keluar
    from services import gl_mapping_service as glm
    kode = kode or await glm.account_for("retur.ongkir_pembayaran", entity_id or None) or ""
    if not kode.startswith("1-11"):
        return {}
    jenis = await cash_ledger.jenis_kas_akun(entity_id, kode)
    if not account_id and not [a async for a in db.bank_accounts.find({"entity_id": entity_id}, {"_id": 0}) if bs._aktif(a) and bs.account_cash_type(a) == jenis]:   # noqa: SLF001
        return {}
    try:
        rek = await cash_ledger.periksa_rekening(entity_id, account_id, jenis)
        await uang_keluar.periksa_langsung(actor, entity_id=entity_id, nominal=nominal, dok=dok,
                                           ganti="Catat ongkirnya lewat Tagihan Biaya ke ekspedisinya, supaya disetujui rekan Anda sebelum dibayar")
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from exc
    per_rekening = await cash_account_mode.aktif(entity_id)   # akun jurnalnya ikut rekeningnya
    return {"account_id": rek["account_id"], "cash_type": rek["cash_type"], "kode": rek["account_code"] if per_rekening else kode, "per_rekening": per_rekening}


def akun_jurnal(rek: Dict[str, Any], pilihan: str) -> str:
    """Kode akun kas untuk jurnalnya; "" = lawan bawaan dari Pemetaan Akun."""
    return rek["kode"] if (rek or {}).get("per_rekening") else pilihan


async def catat(jenis: str, je: Dict[str, Any], rek: Dict[str, Any], keterangan: str, actor_name: str) -> None:
    """Kas keluar untuk jurnal `je`; aman diulang (satu kas per jurnal)."""
    from services import cash_ledger
    nominal = round(sum(float(b.get("credit") or 0) for b in je.get("lines") or [] if b.get("account_code") == rek.get("kode")), 2)
    if not rek.get("account_id") or not je.get("id") or nominal <= 0:
        return
    await cash_ledger.create_cash(entity_id=je["entity_id"], direction="out", amount=nominal, ref_type=jenis, ref_id=je["id"], account_id=rek["account_id"],
                                  cash_type=rek["cash_type"], txn_date=je.get("date") or "", category=KATEGORI, description=keterangan, actor=actor_name or "system",
                                  journal_by_parent=je["id"])


async def _hidup(jenis: str, je_ids: List[str]) -> List[Dict[str, Any]]:
    return await db.cash_transactions.find({"ref_type": jenis, "ref_id": {"$in": je_ids}, "status": {"$ne": "void"}}, {"_id": 0}).to_list(50)


async def periksa_batal(jenis: str, je_ids: List[str]) -> None:
    """Kasnya sudah dicocokkan dengan mutasi bank → `ValueError`, sebelum ada yang dibalik."""
    if kas := next((k for k in await _hidup(jenis, je_ids) if float(k.get("reconciled_amount") or 0) > 0), None):
        raise ValueError(f"Kas ongkir {kas.get('number') or ''} sudah dicocokkan dengan mutasi bank. Lepaskan pencocokannya di Rekonsiliasi Bank dulu.")


async def batalkan(jenis: str, je_ids: List[str], alasan: str, oleh: str) -> None:
    """Jurnalnya sudah dibalik → kasnya ikut batal; aman diulang."""
    from services import kas_void_klaim as kvk
    for k in await _hidup(jenis, je_ids):
        try:
            await kvk.void_dokumen(k["id"], alasan=alasan[:200], oleh=oleh or "system")
        except kvk.KasTidakDibatalkan as exc:
            raise ValueError(str(exc)) from exc
