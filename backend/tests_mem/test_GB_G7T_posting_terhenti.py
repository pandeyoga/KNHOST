"""G7-T (b) — layar Posting Gagal menampilkan juga dokumen yang prosesnya TERHENTI (status antara lebih tua dari 10 menit),
bukan hanya yang sempat ditandai gagal, dan melanjutkannya tepat sekali."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _lalu(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


def _kosong(spec):
    """Dokumen minimal jenis `spec` yang berhenti di status antara (dibangun dari saringannya sendiri)."""
    d = {"id": f"uji_{uuid.uuid4().hex[:10]}", "number": "UJI-G7T"}

    def isi(q):
        for f, v in q.items():
            if f == "$or":
                isi(v[0])
                continue
            if isinstance(v, dict):
                v = v["$in"][0] if "$in" in v else {} if v.get("$exists") else None
                if v is None:
                    continue
            pot, kini = f.split("."), d
            for p in pot[:-1]:
                kini = kini.setdefault(p, {})
            kini[pot[-1]] = v

    isi({spec["entity_field"]: KSC})
    return d, isi


async def test_semua_jenis_berstatus_antara_tampil_sesudah_10_menit(db):
    """Tiap jenis dokumen berjurnal: status antara 11 menit = tampil "terhenti"; 2 menit = belum (masih berjalan),
    kecuali jenis yang saringan gagalnya sendiri sudah memuat keadaan itu (antar-PT sejak G1-F, penghapusan BS)."""
    from services import posting_registry as reg
    lewat = []
    for kind, spec in reg.KINDS.items():
        coll = db[spec["collection"]]
        q = spec.get("terhenti") or reg._jadi_pending(spec["failed_query"])
        if spec.get("per_step"):
            arr = reg._items_field(spec)
            d, _ = _kosong(spec)
            d[arr] = [{"seq": 1, "gl_status": "pending"}, {"seq": 2, "gl_status": "posted"}]
        else:
            d, isi = _kosong(spec)
            isi(q)
        for umur in (11, 2):
            x = {**d, "id": f"{d['id']}_{umur}", "number": f"UJI-{d['id']}-{umur}", "created_at": _lalu(umur), "updated_at": _lalu(umur)}
            await coll.insert_one(dict(x))
            harap = umur == 11 or bool(await coll.find_one({"$and": [spec["failed_query"], {"id": x["id"]}]}))
            hasil = await coll.find({"$and": [reg.panel_query(kind), {"id": x["id"]}]}, {"_id": 0}).to_list(None)
            baris = [b for h in hasil for b in reg.rows_of(kind, h)]
            if bool(baris) != harap or (harap and not (len(baris) == 1 and baris[0]["terhenti"] and baris[0]["error"])):
                lewat.append((kind, umur, baris))
    assert not lewat, lewat


async def test_nota_batal_bukan_proses_terhenti(db):
    """Nota yang dibatalkan sebelum terbit tetap `gl_status: pending`. Dulu tampil selamanya di Posting Gagal, menahan tutup
    buku, dan dicoba lagi tiap 10 menit dengan jawaban "tidak ada efek yang bisa dituntaskan"."""
    from services import posting_registry as reg
    lama = {"gl_status": "pending", "entity_id": KSC, "created_at": _lalu(30), "updated_at": _lalu(30)}
    await db.credit_notes.insert_many([{"id": "cn_g7t_batal", "status": "void", **lama}, {"id": "cn_g7t_putus", "status": "issued", **lama}])
    try:
        ada = [d["id"] async for d in db.credit_notes.find({"$and": [reg.panel_query("credit_note"), {"id": {"$regex": "^cn_g7t_"}}]})]
    finally:
        await db.credit_notes.delete_many({"id": {"$regex": "^cn_g7t_"}})
    assert ada == ["cn_g7t_putus"]


async def _kas(db):
    from services import cash_ledger
    if not await db.bank_accounts.find_one({"id": "rek_g7t"}):
        await db.bank_accounts.insert_one({"id": "rek_g7t", "name": "Bank G7T", "entity_id": KSC, "account_type": "bank",
                                           "cash_type": "kas_besar", "status": "active", "created_at": now_iso()})
    return await cash_ledger.create_cash(
        entity_id=KSC, direction="in", amount=55_000, ref_type="manual", ref_id=f"uji_{uuid.uuid4().hex[:8]}",
        account_id="rek_g7t", txn_date=now_iso(), category="uji", description="uji",
        contra_account_code="6-1000", actor="uji")


async def _pembalik(db, kid):
    return await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kid})


async def test_batal_kas_terhenti_dilanjutkan_dan_yang_berjalan_tidak_disentuh(db):
    from services import niat
    from services import posting_registry as reg
    kas = await _kas(db)
    klaim = {"voiding": True, "voiding_niat": {"alasan": "salah catat", "tgl": now_iso(), "pelaku": {"name": "Rina"}}}
    await db.cash_transactions.update_one({"id": kas["id"]}, {"$set": {**klaim, "updated_at": now_iso()}})
    await niat.sapu()   # baru saja mulai: bukan urusan penyapu
    assert (await db.cash_transactions.find_one({"id": kas["id"]}))["status"] != "void"
    await db.cash_transactions.update_one({"id": kas["id"]}, {"$set": {"updated_at": _lalu(30), "created_at": _lalu(40)}})
    d = await db.cash_transactions.find_one({"id": kas["id"]}, {"_id": 0})
    assert reg.rows_of("cash_void", d)[0]["terhenti"]
    await niat.sapu()
    await niat.sapu()
    d = await db.cash_transactions.find_one({"id": kas["id"]}, {"_id": 0})
    assert d["status"] == "void" and "voiding" not in d and d["voided_by"] == "Rina" and d["void_reason"] == "salah catat"
    assert await _pembalik(db, kas["id"]) == 1


async def test_lebih_tua_dari_seminggu_hanya_ditampilkan(db):
    """Yang lama mungkin sudah dibereskan orang dengan cara lain: tidak dilanjutkan sendiri, tetap ada di layar."""
    from services import niat
    from services import posting_registry as reg
    kas = await _kas(db)
    await db.cash_transactions.update_one({"id": kas["id"]}, {"$set": {
        "voiding": True, "updated_at": _lalu(9 * 1440), "created_at": _lalu(9 * 1440)}})
    await niat.sapu()
    d = await db.cash_transactions.find_one({"$and": [reg.panel_query("cash_void"), {"id": kas["id"]}]}, {"_id": 0})
    assert d and d["voiding"]


async def test_pd_induk_ditutup_sebelum_lpj_selesai(db, monkeypatch):
    """GJ-07 — mati sesudah jurnal LPJ: LPJ yang belum selesai tetap terlihat, uang mukanya tidak menggantung."""
    import services.cash_advance_service as cas
    urutan = []

    class Koleksi:
        def __init__(self, nama):
            self.nama = nama

        async def find_one(self, *a, **k):
            return {"id": "ca1", "total_amount": 100}

        async def update_one(self, *a, **k):
            urutan.append(self.nama)

        async def find_one_and_update(self, *a, **k):
            urutan.append(self.nama)
            return {"id": "stl1"}

    class Db(dict):
        def __getitem__(self, nama):
            return Koleksi(nama)
        journal_entries = Koleksi("journal_entries")

    async def baris(doc):
        return [{"account_code": "6-1000", "amount": 100}]

    async def terbit(*a, **k):
        return {"gl_status": "posted", "journal": {"id": "je1", "number": "JE1"}}

    async def catat(*a, **k):
        return None
    monkeypatch.setattr(cas, "db", Db())
    monkeypatch.setattr(cas, "_settlement_lines", baris)
    monkeypatch.setattr(cas.gl_service, "post_durable", terbit)
    monkeypatch.setattr(cas, "audit", catat)
    await cas._post_and_finish({"id": "stl1", "number": "LPJ1", "entity_id": KSC, "cash_advance_id": "ca1",
                                "total_pengeluaran": 100}, {"name": "uji"})
    assert urutan == [cas.CA_COLL, cas.STL_COLL]
