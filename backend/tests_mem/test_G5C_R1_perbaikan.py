"""G5-C putaran perbaikan 1 — temuan tinjauan per tugas (`c-review-1.md`, `c-review-2.md`). Probe peninjau P1–P4
(T1–T3) dan P1–P3 (T5) diangkat menjadi uji resmi: permintaan kedua disisipkan TEPAT di jendela antara langkah (selipan
deterministik lewat `monkeypatch`) sehingga balapan dua tab / dua orang bisa diulang di database tiruan.

PT uji sendiri `ent_uji_g5cr1` (+ `ent_uji_g5cr1b` untuk lintas PT).
"""
import itertools

import pytest
from fastapi import HTTPException

from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
PE = "/api/kas-kecil/pengeluaran"
RMB = "/api/kas-kecil/reimbursement"
BK = "/api/bukti-kas"
KK, KK2, BANK, BANK_B = "ba_g5cr1_kk", "ba_g5cr1_kk2", "ba_g5cr1_bank", "ba_g5cr1_bank_b"
HARI = tanggal_buku()
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5c_r1"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5CR1")
    eid_b = await pt_uji("G5CR1B")
    for rid, e, nama, at, ct, loc in ((KK, eid, "Kas Kecil R1", "cash", "kas_kecil", "loc_r1_a"),
                                      (KK2, eid, "Kas Kecil R1 Gudang", "cash", "kas_kecil", "loc_r1_b"),
                                      (BANK, eid, "BCA R1", "bank", "kas_besar", ""),
                                      (BANK_B, eid_b, "BCA R1B", "bank", "kas_besar", "")):
        await db.bank_accounts.insert_one({"id": rid, "name": nama, "account_type": at, "cash_type": ct,
                                           "entity_id": e, "location_id": loc, "is_active": True,
                                           "status": "active", "opening_balance": 20_000_000})
    await resolver.set_value("kontrol.pengeluaran_kas_kecil.batas_nominal", 300_000, scope_type="location",
                             scope_id=resolver.lokasi_scope_id(eid, "loc_r1_b"), actor="uji", reason="uji G5-C R1")
    return {"id": eid, "b": eid_b, "h": {**kepala_admin, "X-Entity-Id": eid},
            "hb": {**kepala_admin, "X-Entity-Id": eid_b}}


@pytest.fixture(scope="module")
async def kasir(pt, akun, sesi, peran_tanpa_acuan):
    """Pencatat kas kecil TANPA izin approve (tidak bisa menyetujui sendiri)."""
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "create"]}, label="Kasir R1 G5C")
    u = await akun(rid, entitas=(pt["id"],))
    return {"u": u, "aktor": {"id": u["id"], "name": u["name"]}, "h": await sesi(u, entitas=pt["id"])}


async def _draf_pe(klien, h, **kw):
    r = await klien.post(PE, headers={**h, "Idempotency-Key": f"g5cr1-pe-{next(_n)}"},
                         json={"tanggal": HARI, "account_id": KK, "category": "atk", "uraian": "Kertas R1",
                               "amount": 500_000, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def _kas_pe(db, doc_id):
    return await db.cash_transactions.find({"ref_type": "petty_expense", "ref_id": doc_id,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


# ── T2 C1 + T1 I1 — Catat memeriksa dokumen yang DIKLAIM; ubah/lampiran menolak dokumen yang sedang diklaim ───────────
async def test_R1_T2C1_patch_di_jendela_catat_ditolak_kas_sesuai_yang_diperiksa(klien, db, pt, kasir, monkeypatch):
    """Probe P1 peninjau: draf Rp 500.000, PATCH Rp 5.000.000 dari tab lain mendarat di antara PERIKSA dan kas. Dulu kas
    Rp 5.000.000 `posted` tanpa orang kedua (potret 500.000). Kini PATCH ditolak (dokumen sedang dicatat), kas = nominal
    yang diperiksa."""
    from services import petty_expense_service as pes
    d = await _draf_pe(klien, kasir["h"])
    asli = pes._periksa_catat
    patch: dict = {}

    async def periksa_lalu_patch(doc, actor, **kw):
        hasil = await asli(doc, actor, **kw)
        try:   # permintaan kedua (tab lain, pengaju yang sama) mendarat sekarang
            await pes.ubah(doc["id"], {"amount": 5_000_000}, kasir["aktor"])
            patch["status"] = 200
        except HTTPException as exc:
            patch["status"], patch["detail"] = exc.status_code, exc.detail
        return hasil
    monkeypatch.setattr(pes, "_periksa_catat", periksa_lalu_patch)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    monkeypatch.setattr(pes, "_periksa_catat", asli)
    assert r.status_code == 200, r.text
    j = r.json()
    kas = await _kas_pe(db, d["id"])
    assert patch["status"] == 409 and "sedang diproses" in patch["detail"], patch
    assert j["status"] == "dicatat" and j["amount"] == 500_000
    assert [k["amount"] for k in kas] == [500_000]
    assert j["kontrol_potret"]["nominal"] == 500_000 and j["kontrol_potret"]["dua_orang"] is False


async def test_R1_T2C1_patch_sebelum_klaim_dinilai_ulang_atas_dokumen_yang_diklaim(klien, db, pt, kasir, monkeypatch):
    """PATCH yang mendarat SEBELUM klaim (sesudah baca awal Catat) → keputusan orang kedua & PERIKSA memakai nominal
    BARU (dokumen yang diklaim) → di atas batas lokasi → menunggu orang kedua, tanpa kas."""
    from services import atomic_claim
    from services import petty_expense_service as pes
    d = await _draf_pe(klien, kasir["h"])
    asli = atomic_claim.claim

    async def patch_lalu_klaim(coll, doc_id, action, **kw):
        if action == "petty_expense_catat":
            await pes.ubah(doc_id, {"amount": 5_000_000}, kasir["aktor"])
        return await asli(coll, doc_id, action, **kw)
    monkeypatch.setattr(atomic_claim, "claim", patch_lalu_klaim)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    monkeypatch.setattr(atomic_claim, "claim", asli)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "menunggu_persetujuan" and j["kontrol_potret"]["nominal"] == 5_000_000, j
    assert j["kontrol_potret"]["dua_orang"] is True and await _kas_pe(db, d["id"]) == []


async def test_R1_T1I1_lampiran_ditolak_selama_klaim(klien, db, pt, kasir):
    d = await _draf_pe(klien, kasir["h"])
    await db.petty_expenses.update_one({"id": d["id"]}, {"$set": {"saga_lock": {"action": "petty_expense_catat",
                                                                                "by": "uji", "token": "lk_uji"}}})
    r = await klien.post(f"{PE}/{d['id']}/lampiran", headers=kasir["h"],
                         files={"file": ("nota.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")})
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text
    r = await klien.patch(f"{PE}/{d['id']}", headers=kasir["h"], json={"amount": 9_000})
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text
    await db.petty_expenses.update_one({"id": d["id"]}, {"$unset": {"saga_lock": ""}})
    r = await klien.post(f"{PE}/{d['id']}/lampiran", headers=kasir["h"],
                         files={"file": ("nota.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")})
    assert r.status_code == 200, r.text
    att = r.json()["id"]
    await db.petty_expenses.update_one({"id": d["id"]}, {"$set": {"saga_lock": {"action": "x", "token": "lk2"}}})
    r = await klien.delete(f"{PE}/{d['id']}/lampiran/{att}", headers=kasir["h"])
    assert r.status_code == 409, r.text
    await db.petty_expenses.update_one({"id": d["id"]}, {"$unset": {"saga_lock": ""}})


async def test_R1_T2M1_lokasi_dibaca_dari_rekening_saat_catat(klien, db, pt, kasir):
    """Rekening pindah lokasi sesudah draf: Catat menilai batas lokasi BARU (rekening dibaca saat Catat)."""
    d = await _draf_pe(klien, kasir["h"], amount=400_000)        # loc_r1_a (batas PT 1.000.000) saat draf
    await db.bank_accounts.update_one({"id": KK}, {"$set": {"location_id": "loc_r1_b"}})   # batas 300.000
    try:
        r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    finally:
        await db.bank_accounts.update_one({"id": KK}, {"$set": {"location_id": "loc_r1_a"}})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "menunggu_persetujuan", r.text
    assert j["kontrol_potret"]["location_id"] == "loc_r1_b" and j["kontrol_potret"]["batas_nominal"] == 300_000
    assert j["location_id"] == "loc_r1_b"
