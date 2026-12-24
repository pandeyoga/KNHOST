"""G7-T (a) — klaim pembalik jurnal yang tertinggal (`reversed_by_entry_id: "pending"`) karena proses mati bisa dilanjutkan.

Dulu: klaim tertinggal → tiap percobaan berikutnya mengembalikan "tidak ada jurnal", dan dokumennya ditandai "tidak perlu
jurnal". Pembatalan kas/kwitansi terlihat selesai, padahal jurnal pembaliknya tidak pernah ada.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _lalu(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _jurnal(db, **klaim):
    from services import gl_service as gl
    sid = f"uji_{uuid.uuid4().hex[:8]}"
    je = await gl._insert_entry(lines=[{"account_code": "6-1000", "debit": 75_000, "credit": 0},
                                       {"account_code": "2-1900", "debit": 0, "credit": 75_000}],
                                description="uji", date=now_iso(), source_type="uji_g7t", source_id=sid,
                                entity_id=KSC, created_by="uji")
    if klaim:
        await db.journal_entries.update_one({"id": je["id"]}, {"$set": klaim})
    return await db.journal_entries.find_one({"id": je["id"]}, {"_id": 0}), sid


async def _balik(je, sid):
    from services import gl_service as gl
    return await gl._reverse_once_ex(je, source_type="uji_g7t_reversal", source_id=sid, date=now_iso(),
                                     description="balik uji", created_by="uji")


async def _pembalik(db, je):
    return await db.journal_entries.find({"ref.reverses_entry_id": je["id"]}, {"_id": 0}).to_list(None)


@pytest.mark.parametrize("klaim", [
    {"reversed_by_entry_id": "pending", "reversed_claim_at": None, "updated_at": None},   # klaim dengan waktu
    {"reversed_by_entry_id": "pending", "updated_at": None},                              # klaim data lama
])
async def test_klaim_basi_dilanjutkan_sekali(db, klaim):
    klaim = {k: (_lalu(30) if v is None else v) for k, v in klaim.items()}
    je, sid = await _jurnal(db, **klaim)
    rev, baru = await _balik(je, sid)
    assert rev and baru
    rev2, baru2 = await _balik(je, sid)
    assert rev2["id"] == rev["id"] and not baru2
    assert len(await _pembalik(db, je)) == 1
    asal = await db.journal_entries.find_one({"id": je["id"]})
    assert asal["reversed_by_entry_id"] == rev["id"] and asal["reversed"] is True
    assert "reversed_claim_at" not in asal


async def test_klaim_masih_jalan_ditolak_bukan_dianggap_selesai(db):
    je, sid = await _jurnal(db, reversed_by_entry_id="pending", reversed_claim_at=now_iso(), updated_at=now_iso())
    with pytest.raises(ValueError, match="sedang dibalik"):
        await _balik(je, sid)
    assert await _pembalik(db, je) == []


async def test_dokumen_tidak_ditandai_tidak_perlu_jurnal(db):
    """`post_durable` atas klaim yang masih jalan → "gagal" (terlihat di Posting Gagal), bukan "tidak perlu jurnal"."""
    from services import gl_service as gl
    je, sid = await _jurnal(db, reversed_by_entry_id="pending", reversed_claim_at=now_iso(), updated_at=now_iso())
    await db.cash_transactions.insert_one({"id": sid, "entity_id": KSC})
    r = await gl.post_durable("cash_transactions", sid, lambda: _balik(je, sid), source_type="uji_g7t_reversal",
                              source_id=sid, field="void_gl_status")
    assert r["gl_status"] == "failed"


async def test_pembalik_sudah_ada_penanda_dirapikan(db):
    """Mati sesudah pembalik tersimpan, sebelum jurnal asal ditandai: ulang → pembalik yang sama, penandanya lengkap."""
    je, sid = await _jurnal(db)
    rev, _ = await _balik(je, sid)
    await db.journal_entries.update_one({"id": je["id"]}, {
        "$set": {"reversed_by_entry_id": "pending"},
        "$unset": {"reversed": "", "reversal_id": "", "reversed_at": "", "reversed_by_entry_number": ""}})
    je = await db.journal_entries.find_one({"id": je["id"]}, {"_id": 0})
    lagi, baru = await _balik(je, sid)
    assert lagi["id"] == rev["id"] and not baru
    asal = await db.journal_entries.find_one({"id": je["id"]})
    assert asal["reversed_by_entry_id"] == rev["id"] and asal["reversed"] is True
    assert len(await _pembalik(db, je)) == 1
