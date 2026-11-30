"""G5-C putaran susulan 2 — temuan baru tinjauan ulang putaran 1 (`c-rereview1-report.md` N1–N7). Probe peninjau c3
P1–P3 diangkat menjadi uji resmi; permintaan kedua disisipkan TEPAT di jendela lewat `monkeypatch` (balapan dua tab / dua
orang yang bisa diulang di database tiruan). PT uji sendiri `ent_uji_g5cr2` (+ `ent_uji_g5cr2s` untuk slip gaji).
"""
import itertools

import pytest
from fastapi import HTTPException

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
PE = "/api/kas-kecil/pengeluaran"
RMB = "/api/kas-kecil/reimbursement"
BK = "/api/bukti-kas"
HARI = tanggal_buku()
PERIODE = "2026-12"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5CR2")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _rekening(db, pt, rid, saldo, **kw):
    await db.bank_accounts.insert_one({"id": rid, "name": f"Kas Kecil {rid[-6:]}", "account_type": "cash",
                                       "cash_type": "kas_kecil", "entity_id": pt["id"], "location_id": "loc_r2",
                                       "is_active": True, "status": "active", "opening_balance": saldo, **kw})
    return rid


@pytest.fixture(scope="module")
async def kasir(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "create"]}, label="Kasir R2 G5C")
    u = await akun(rid, entitas=(pt["id"],))
    return {"u": u, "aktor": {"id": u["id"], "name": u["name"]}, "h": await sesi(u, entitas=pt["id"])}


@pytest.fixture(scope="module")
async def penyetuju(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "approve", "void"]}, label="Penyetuju R2 G5C")
    u = await akun(rid, entitas=(pt["id"],))
    return {"u": u, "aktor": {"id": u["id"], "name": u["name"]}, "h": await sesi(u, entitas=pt["id"])}


async def _draf(klien, h, rek, amount, **kw):
    r = await klien.post(PE, headers={**h, "Idempotency-Key": f"g5cr2-{next(_n)}"},
                         json={"tanggal": HARI, "account_id": rek, "category": "atk", "uraian": "uji R2",
                               "amount": amount, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def _kas(db, doc_id):
    return await db.cash_transactions.find({"ref_type": "petty_expense", "ref_id": doc_id,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _gagal_sesudah_kas(pes):
    asli = pes._terbitkan_kas

    async def terbit_lalu_gagal(doc, periksa, **kw):
        await asli(doc, periksa, **kw)
        raise RuntimeError("galat basis data sesudah kas terbit")
    return terbit_lalu_gagal


# ── N1 — Catat/Setujui ulang sesudah kas terbit: dituntaskan dari kas itu, tanpa cek saldo atas kas sendiri ──────────
async def test_R2_N1_catat_ulang_sesudah_kas_terbit(klien, db, pt, kasir, penyetuju, monkeypatch):
    """Probe c3 P1: proses mati sesudah kas terbit (sebelum SELESAI) → dulu Catat ulang ditolak "Saldo buku … tinggal
    Rp 0" (kas sendiri ikut dihitung), Batal 409, Anulir 409 → macet. Kini Catat ulang menuntaskan dari kas yang sama."""
    from services import petty_expense_service as pes
    kk = await _rekening(db, pt, "ba_g5cr2_kk_pas", 100_000)
    d = await _draf(klien, kasir["h"], kk, 100_000)
    monkeypatch.setattr(pes, "_terbitkan_kas", _gagal_sesudah_kas(pes))
    with pytest.raises(RuntimeError):
        await pes.catat(d["id"], kasir["aktor"])
    monkeypatch.undo()
    doc = await db.petty_expenses.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draf" and not doc.get("saga_lock") and len(await _kas(db, d["id"])) == 1
    # T1-I1(c) — draf yang kasnya sudah terbit tidak bisa diubah lagi
    r = await klien.patch(f"{PE}/{d['id']}", headers=kasir["h"], json={"amount": 5_000})
    assert r.status_code == 409 and "Catat lagi" in r.json()["detail"], r.text
    # Batal & Anulir menunjuk jalan keluarnya
    r = await klien.post(f"{PE}/{d['id']}/batal", headers=kasir["h"], json={"alasan": "tidak jadi R2"})
    assert r.status_code == 409 and "Catat lagi" in r.json()["detail"], r.text
    r = await klien.post(f"{PE}/{d['id']}/anulir", headers=penyetuju["h"], json={"alasan": "tidak jadi R2"})
    assert r.status_code == 409 and "Catat lagi" in r.json()["detail"], r.text
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    j = r.json()
    assert r.status_code == 200 and j["status"] == "dicatat", r.text
    kas = await _kas(db, d["id"])
    assert len(kas) == 1 and j["cash_id"] == kas[0]["id"] and j["account_code"] == "6-4100"
    r = await klien.post(f"{PE}/{d['id']}/anulir", headers=penyetuju["h"], json={"alasan": "tidak jadi R2"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir", r.text


async def test_R2_N1_setujui_ulang_sesudah_kas_terbit(klien, db, pt, kasir, penyetuju, monkeypatch):
    from services import petty_expense_service as pes
    kk = await _rekening(db, pt, "ba_g5cr2_kk_besar", 5_000_000)
    d = await _draf(klien, kasir["h"], kk, 1_500_000)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    assert r.json()["status"] == "menunggu_persetujuan", r.text
    monkeypatch.setattr(pes, "_terbitkan_kas", _gagal_sesudah_kas(pes))
    with pytest.raises(RuntimeError):
        await pes.setujui(d["id"], penyetuju["aktor"])
    monkeypatch.undo()
    r = await klien.post(f"{PE}/{d['id']}/batal", headers=kasir["h"], json={"alasan": "tidak jadi R2"})
    assert r.status_code == 409 and "Setujui lagi" in r.json()["detail"], r.text
    r = await klien.post(f"{PE}/{d['id']}/approve", headers=penyetuju["h"])
    j = r.json()
    assert r.status_code == 200 and j["status"] == "dicatat" and j["disetujui_oleh"] == penyetuju["u"]["name"], r.text
    assert len(await _kas(db, d["id"])) == 1


# ── N2 — cek saldo + penerbitan kas di bawah kunci per rekening kas kecil ────────────────────────────────────────────
async def test_R2_N2_dua_catat_bersamaan_tepat_satu_lolos(klien, db, pt, kasir, monkeypatch):
    """Probe c3 P2: dua Catat Rp 600.000 bersamaan dari rekening bersaldo Rp 1.000.000 → dulu keduanya dicatat (saldo
    −200.000). Kini Catat kedua yang mendarat di jendela pertama 409 (rekening sedang dipakai); diulang → 409 saldo."""
    from services import petty_expense_service as pes
    kk = await _rekening(db, pt, "ba_g5cr2_kk_dua", 1_000_000)
    d1 = await _draf(klien, kasir["h"], kk, 600_000)
    d2 = await _draf(klien, kasir["h"], kk, 600_000)
    asli = pes._terbitkan_kas
    kedua: dict = {}

    async def selip(doc, periksa, **kw):
        if not kedua:
            kedua["mulai"] = True
            try:   # permintaan kedua mendarat sesudah PERIKSA pertama, sebelum kas pertama terbit
                await pes.catat(d2["id"], kasir["aktor"])
                kedua["status"] = 200
            except HTTPException as exc:
                kedua["status"], kedua["detail"] = exc.status_code, exc.detail
        return await asli(doc, periksa, **kw)
    monkeypatch.setattr(pes, "_terbitkan_kas", selip)
    r = await klien.post(f"{PE}/{d1['id']}/catat", headers=kasir["h"])
    monkeypatch.undo()
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    assert kedua["status"] == 409 and "sedang dipakai" in kedua["detail"], kedua
    s2 = await db.petty_expenses.find_one({"id": d2["id"]}, {"_id": 0})
    assert s2["status"] == "draf" and not s2.get("saga_lock") and await _kas(db, d2["id"]) == []
    assert await pes.saldo_rekening(kk) == 400_000
    assert await db.petty_float_locks.count_documents({"_id": kk}) == 0   # kunci dilepas
    r = await klien.post(f"{PE}/{d2['id']}/catat", headers=kasir["h"])
    assert r.status_code == 409 and "Saldo buku" in r.json()["detail"], r.text


# ── N5 — aturan "saldo kas kecil tidak boleh minus" menjadi pengaturan per PT ────────────────────────────────────────
K_SALDO = "kas.kas_kecil_saldo_minus"


def test_R2_N5_kunci_pengaturan_terdaftar_lengkap():
    import config_registry as registry
    k = registry.require(K_SALDO)
    assert k["default"] == "tolak" and [o["value"] for o in k["options"]] == ["tolak", "peringatkan"]
    assert tuple(k["scopes"]) == ("global", "entity") and k["bertanggal"] is False
    assert tuple(k["permission"]) == ("settings", "manage")
    assert {c.split(":")[0] for c in k["consumers"]} == {"services/petty_expense_service.py",
                                                         "services/petty_float_service.py"}


async def test_R2_N5_peringatkan_boleh_minus_dengan_peringatan(klien, db, pt, kasir):
    from services import config_resolver as resolver
    from services import petty_float_service as pfs
    kk = await _rekening(db, pt, "ba_g5cr2_kk_minus", 50_000, dana_tetap=100_000)
    await resolver.set_value(K_SALDO, "peringatkan", scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G5-C R2 saldo minus")
    try:
        d = await _draf(klien, kasir["h"], kk, 80_000)
        r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
        j = r.json()
        assert r.status_code == 200 and j["status"] == "dicatat", r.text
        assert "minus" in j["saldo_peringatan"] and "Rp 50.000" in j["saldo_peringatan"]
        # usulan isi ulang kembali seperti sebelum putaran 1: dana tetap − saldo (−30.000) = 130.000 (> dana tetap)
        assert (await pfs.posisi(kk))["usulan_isi_ulang"] == 130_000
    finally:
        await resolver.clear_layer(K_SALDO, scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="uji G5-C R2 selesai")
    assert (await pfs.posisi(kk))["usulan_isi_ulang"] == 100_000   # bawaan `tolak`: dibatasi dana tetap
    d = await _draf(klien, kasir["h"], kk, 10_000)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    assert r.status_code == 409 and "Saldo buku" in r.json()["detail"], r.text
