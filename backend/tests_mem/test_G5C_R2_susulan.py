"""G5-C putaran susulan 2 — temuan baru tinjauan ulang putaran 1 (`c-rereview1-report.md` N1–N7). Probe peninjau c3
P1–P3 diangkat menjadi uji resmi; permintaan kedua disisipkan TEPAT di jendela lewat `monkeypatch` (balapan dua tab / dua
orang yang bisa diulang di database tiruan). PT uji sendiri `ent_uji_g5cr2` (+ `ent_uji_g5cr2s` untuk slip gaji).

Putaran susulan 3 (`c-rereview2-report.md` R2-B1, R2-n1…n5) di bagian akhir berkas; probe c4 P1/P2 diangkat di sana.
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


# ── slip gaji (N3, N4) ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def slip(pt, db, akun, sesi, peran_tanpa_acuan):
    from pembantu import pt_uji
    from services import hr_pay_components as comps
    eid = await pt_uji("G5CR2S")
    await comps.create_component(eid, {"code": "REIMBURSE", "name": "Reimbursement", "kind": "pendapatan",
                                       "calc": "masukan", "bucket": "other_earnings", "taxable": False,
                                       "account_code": "2-1650"}, {"name": "uji"})
    r_k = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Slip R2 G5C")
    r_f = await peran_tanpa_acuan({"reimbursement": ["view", "create", "approve", "pay", "void"],
                                   "payroll": ["approve"], "accounting": ["view", "manage"]}, label="Finance Slip R2 G5C")
    k = await akun(r_k, entitas=(eid,))
    f = await akun(r_f, entitas=(eid,))
    await db.hr_employees.insert_one({"id": "emp_g5cr2s", "code": "EMP-R2S", "name": k["name"], "entity_id": eid,
                                      "status": "active", "user_id": k["id"], "base_salary": 5_000_000})
    await db.bank_accounts.insert_one({"id": "ba_g5cr2s_bank", "name": "BCA Slip R2", "account_type": "bank",
                                       "cash_type": "kas_besar", "entity_id": eid, "is_active": True,
                                       "status": "active", "opening_balance": 5_000_000})
    return {"id": eid, "k": k, "f": f, "hk": await sesi(k, entitas=eid), "hf": await sesi(f, entitas=eid)}


async def _klaim_slip_disetujui(klien, slip, amount=60_000):
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr2-slip-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai slip R2",
                                          "amount": amount}], "cara_bayar": "slip_gaji", "periode_gaji": PERIODE})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert (await klien.post(f"{RMB}/{cid}/ajukan", headers=slip["hk"])).status_code == 200
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "lewat_gaji", r.text
    return r.json()


async def _jurnal_klaim(db, cid):
    akui = await db.journal_entries.count_documents({"source_type": "reimbursement_claim", "source_id": cid,
                                                     "status": {"$ne": "void"}})
    balik = await db.journal_entries.count_documents({"source_type": "reimbursement_claim_reversal",
                                                      "source_id": cid})
    return akui, balik


# ── N3 — Anulir: masukan gaji dibatalkan DULU (atomik bersyarat), lalu jurnal pembalik tahan-gagal ──────────────────
async def test_R2_N3_masukan_terambil_penggajian_di_jendela_409_tanpa_pembalik(klien, db, slip, monkeypatch):
    """Jendela peninjau: proses gaji berpindah draf → diajukan tepat sesudah pemeriksaan Anulir. Urutan lama yang
    dipulihkan: pembatalan masukan yang bersyarat gagal LEBIH DULU → 409 "keluarkan dulu dari penggajian", tanpa jurnal
    pembalik, klaim utuh (tidak ada uang keluar dua kali)."""
    from services import hr_pay_inputs
    c = await _klaim_slip_disetujui(klien, slip, amount=45_000)
    cid, pid = c["id"], c["hutang"]["pay_input_id"]
    await db.hr_payroll_runs.insert_one({"id": "run_g5cr2", "number": "UJI/PAY-R2", "entity_id": slip["id"],
                                         "period": PERIODE, "run_type": "regular", "status": "draft"})
    asli = hr_pay_inputs.cancel_input

    async def diajukan_dulu(source_key, **kw):   # proses gaji mengambil masukan & diajukan di jendela ini
        await db.hr_pay_inputs.update_one({"id": pid}, {"$set": {"status": "used", "used_run_id": "run_g5cr2",
                                                                 "used_run_number": "UJI/PAY-R2"}})
        await db.hr_payroll_runs.update_one({"id": "run_g5cr2"}, {"$set": {"status": "submitted"}})
        return await asli(source_key, **kw)
    monkeypatch.setattr(hr_pay_inputs, "cancel_input", diajukan_dulu)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    monkeypatch.undo()
    assert r.status_code == 409, r.text
    assert "sudah masuk penggajian UJI/PAY-R2" in r.json()["detail"] and "keluarkan dulu" in r.json()["detail"]
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    assert (d["status"], d["hutang"]["status"]) == ("disetujui", "lewat_gaji") and not d.get("saga_lock")
    assert await _jurnal_klaim(db, cid) == (1, 0)
    assert (await db.hr_pay_inputs.find_one({"id": pid}))["status"] == "used"


async def test_R2_N3_pembalik_gagal_tampil_di_posting_gagal_dan_bisa_diulang(klien, db, slip, monkeypatch):
    """Masukan dibatalkan dulu; jurnal pembalik gagal → klaim `dianulir` dengan `anulir_gl_status=failed` yang tampil di
    Posting Gagal; diulang dari Posting Gagal / Anulir lagi → satu jurnal pembalik (idempoten)."""
    from services import gl_service as gl
    c = await _klaim_slip_disetujui(klien, slip, amount=40_000)
    cid, pid = c["id"], c["hutang"]["pay_input_id"]

    async def pembalik_gagal(*a, **kw):
        raise RuntimeError("akun beban dinonaktifkan")
    monkeypatch.setattr(gl, "reverse_document", pembalik_gagal)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    monkeypatch.undo()
    j = r.json()
    assert r.status_code == 200 and (j["status"], j["anulir_gl_status"]) == ("dianulir", "failed"), r.text
    assert (await db.hr_pay_inputs.find_one({"id": pid}))["status"] == "cancelled"
    assert await _jurnal_klaim(db, cid) == (1, 0)
    h = {**slip["hf"]}
    r = await klien.get("/api/finance/posting-failures", headers=h, params={"kind": "reimbursement_claim_anulir"})
    assert r.status_code == 200 and any(x["id"].startswith(cid) for x in r.json()["items"]), r.text
    r = await klien.post(f"/api/finance/posting-failures/reimbursement_claim_anulir/{cid}/retry", headers=h)
    assert r.status_code == 200, r.text
    assert await _jurnal_klaim(db, cid) == (1, 1)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    assert r.status_code == 200 and r.json()["anulir_gl_status"] == "posted" and await _jurnal_klaim(db, cid) == (1, 1)


async def test_R2_N3_anulir_lagi_menuntaskan_pembalik_yang_gagal(klien, db, slip, monkeypatch):
    from services import gl_service as gl
    c = await _klaim_slip_disetujui(klien, slip, amount=30_000)

    async def pembalik_gagal(*a, **kw):
        raise RuntimeError("periode sedang ditutup")
    monkeypatch.setattr(gl, "reverse_document", pembalik_gagal)
    await klien.post(f"{RMB}/{c['id']}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    monkeypatch.undo()
    r = await klien.post(f"{RMB}/{c['id']}/anulir", headers=slip["hf"], json={"alasan": "ulang pembalik"})
    assert r.status_code == 200 and r.json()["anulir_gl_status"] == "posted", r.text
    assert await _jurnal_klaim(db, c["id"]) == (1, 1)


# ── N4 — "Kirim ulang ke slip gaji" yang gagal tidak menutup jalan Bayar Finance ─────────────────────────────────────
async def test_R2_N4_kirim_ulang_gagal_karyawan_keluar_lalu_bayar(klien, db, slip, akun, sesi, peran_tanpa_acuan):
    """Probe c3 P3: HR membatalkan masukan karena karyawan keluar; Kirim ulang → dulu hutang kembali `open` + galat dan
    Bayar 409 (jalan buntu). Kini Kirim ulang 409 berkalimat Indonesia dengan sebabnya, hutang tetap bisa dibayar."""
    rid = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Keluar R2 G5C")
    u = await akun(rid, entitas=(slip["id"],))
    await db.hr_employees.insert_one({"id": "emp_g5cr2_keluar", "code": "EMP-R2K", "name": u["name"],
                                      "entity_id": slip["id"], "status": "active", "user_id": u["id"]})
    c = await _klaim_slip_disetujui(klien, {**slip, "hk": await sesi(u, entitas=slip["id"])}, amount=60_000)
    cid, pid = c["id"], c["hutang"]["pay_input_id"]
    r = await klien.post(f"/api/hr/payroll/inputs/{pid}/cancel", headers=slip["hf"], json={"reason": "karyawan keluar"})
    assert r.status_code == 200, r.text
    await db.hr_employees.update_one({"id": "emp_g5cr2_keluar"}, {"$set": {"status": "resigned"}})
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])   # tombol "Kirim ulang ke slip gaji"
    assert r.status_code == 409, r.text
    assert "belum bisa dikirim ke slip gaji" in r.json()["detail"] and "sudah tidak aktif" in r.json()["detail"]
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    assert d["hutang"]["status"] == "lewat_gaji" and not d.get("saga_lock")
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=slip["hf"], json={"account_id": "ba_g5cr2s_bank", "tanggal": HARI})
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "paid", r.text


async def test_R2_N4_kiriman_awal_gagal_masih_bisa_dibayar_finance(klien, db, slip, monkeypatch):
    """Kiriman ke slip gaji yang gagal saat disetujui (hutang `open` + galat, belum pernah ada masukan) → Bayar Finance
    boleh; Setujui lagi yang tetap gagal → 409 menyebut sebabnya."""
    from services import hr_pay_inputs
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr2-slip-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai", "amount": 25_000}],
                               "cara_bayar": "slip_gaji", "periode_gaji": PERIODE})
    cid = r.json()["id"]
    assert (await klien.post(f"{RMB}/{cid}/ajukan", headers=slip["hk"])).status_code == 200

    async def gagal(**kw):
        raise ValueError("Karyawan tidak ditemukan di PT ini.")
    monkeypatch.setattr(hr_pay_inputs, "enqueue_input", gagal)
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "open" and r.json()["hutang"]["gaji_error"], r.text
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    assert r.status_code == 409 and "Karyawan tidak ditemukan" in r.json()["detail"], r.text
    monkeypatch.undo()
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=slip["hf"], json={"account_id": "ba_g5cr2s_bank", "tanggal": HARI})
    assert r.status_code == 200 and r.json()["hutang"]["dialihkan_finance"] is True, r.text


# ── N6 — Setujui lagi → repost: klaim yang berubah di antara dua baca → 409 berkalimat (bukan 500) ───────────────────
async def test_R2_N6_setujui_lagi_klaim_berubah_di_antara_baca_409(klien, db, slip, monkeypatch):
    from services import reimbursement_service as rms
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr2-n6-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai", "amount": 15_000}],
                               "cara_bayar": "finance"})
    cid = r.json()["id"]
    assert (await klien.post(f"{RMB}/{cid}/ajukan", headers=slip["hk"])).status_code == 200
    await db.reimbursement_claims.update_one({"id": cid}, {"$set": {"status": "disetujui", "gl_status": "failed",
                                                                     "tanggal_jurnal": HARI}})
    asli = rms._ambil
    sekali: dict = {}

    async def baca_lalu_dianulir(doc_id):
        doc = await asli(doc_id)
        if not sekali:   # Anulir orang lain selesai tepat sesudah Setujui membaca dokumen
            sekali["ya"] = True
            await db.reimbursement_claims.update_one({"id": doc_id}, {"$set": {"status": "dianulir"}})
        return doc
    monkeypatch.setattr(rms, "_ambil", baca_lalu_dianulir)
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    monkeypatch.undo()
    assert r.status_code == 409 and "sudah berubah" in r.json()["detail"] and "dianulir" in r.json()["detail"], r.text


# ── N7 — upsert bukti kas: hanya tabrakan id yang ditelan; tabrakan nomor → nomor berikutnya ────────────────────────
def _dup(pola):
    from pymongo.errors import DuplicateKeyError
    nama = "uq_number" if "number" in pola else "uq_id"
    return DuplicateKeyError(f"E11000 duplicate key error collection: cash_vouchers index: {nama}",
                             11000, {"keyPattern": pola})


async def _kas_bank(klien, pt, amount):
    r = await klien.post("/api/cash-transactions", headers={**pt["h"], "Idempotency-Key": f"g5cr2-k-{next(_n)}"},
                         json={"cash_type": "kas_besar", "direction": "in", "amount": amount, "category": "lain",
                               "description": f"uji R2 {amount}", "account_id": "ba_g5cr2_bank", "txn_date": HARI})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
async def bank(pt, db):
    await db.bank_accounts.insert_one({"id": "ba_g5cr2_bank", "name": "BCA R2", "account_type": "bank",
                                       "cash_type": "kas_besar", "entity_id": pt["id"], "is_active": True,
                                       "status": "active", "opening_balance": 1_000_000})


async def test_R2_N7_tabrakan_nomor_memakai_nomor_berikutnya(klien, db, pt, bank, monkeypatch):
    from services import cash_voucher_service as cvs
    k = await _kas_bank(klien, pt, 21_000)
    kelas = type(db.cash_vouchers)
    asli = kelas.update_one
    nomor_dicoba: list = []

    async def nomor_bentrok_sekali(self, flt, upd, *a, **kw):
        if self.name == "cash_vouchers" and "$setOnInsert" in upd:
            nomor_dicoba.append(upd["$setOnInsert"]["number"])
            if len(nomor_dicoba) == 1:
                raise _dup({"number": 1})   # nomor sudah dipakai bukti lain (deret tergeser)
        return await asli(self, flt, upd, *a, **kw)
    monkeypatch.setattr(kelas, "update_one", nomor_bentrok_sekali)
    b = await cvs.buat([k["id"]], {"id": "uji", "name": "Uji"}, [pt["id"]])
    monkeypatch.undo()
    assert len(nomor_dicoba) == 2 and nomor_dicoba[0] != nomor_dicoba[1] and b["number"] == nomor_dicoba[1]
    kas = await db.cash_transactions.find_one({"id": k["id"]}, {"_id": 0})
    assert (kas["bukti_kas_id"], kas["bukti_kas_number"]) == (b["id"], b["number"])


async def test_R2_N7_tabrakan_nomor_terus_menerus_409_kas_dilepas(klien, db, pt, bank, monkeypatch):
    from services import cash_voucher_service as cvs
    k = await _kas_bank(klien, pt, 22_000)
    kelas = type(db.cash_vouchers)
    asli = kelas.update_one

    async def selalu_bentrok(self, flt, upd, *a, **kw):
        if self.name == "cash_vouchers" and "$setOnInsert" in upd:
            raise _dup({"number": 1})
        return await asli(self, flt, upd, *a, **kw)
    monkeypatch.setattr(kelas, "update_one", selalu_bentrok)
    with pytest.raises(HTTPException) as exc:
        await cvs.buat([k["id"]], {"id": "uji", "name": "Uji"}, [pt["id"]])
    monkeypatch.undo()
    assert exc.value.status_code == 409 and "Nomor bukti kas" in exc.value.detail
    assert not (await db.cash_transactions.find_one({"id": k["id"]})).get("bukti_kas_id")


# ══ Putaran susulan 3 ══════════════════════════════════════════════════════════════════════════════════════════════
# ── R2-B1 — Bayar Finance ditolak selama klaim slip masih punya masukan gaji hidup (probe c4 P2) ────────────────────
async def _klaim_slip_diajukan(klien, slip, amount):
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr3-slip-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai R3", "amount": amount}],
                               "cara_bayar": "slip_gaji", "periode_gaji": PERIODE})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert (await klien.post(f"{RMB}/{cid}/ajukan", headers=slip["hk"])).status_code == 200
    return cid


async def _mati_sesudah_masukan_terbit(slip, cid, monkeypatch):
    """Probe c4 P2: Setujui → masukan gaji terbit (`enqueue_input` asli) lalu galat SEBELUM hutang ditandai
    `lewat_gaji` → klaim `disetujui`, hutang `open` tanpa `pay_input_id`, masukan `approved`."""
    from services import hr_pay_inputs
    from services import reimbursement_service as rms
    asli = hr_pay_inputs.enqueue_input

    async def terbit_lalu_mati(**kw):
        await asli(**kw)
        raise RuntimeError("galat basis data sesudah masukan gaji terbit")
    monkeypatch.setattr(hr_pay_inputs, "enqueue_input", terbit_lalu_mati)
    with pytest.raises(RuntimeError):
        await rms.setujui(cid, {"id": slip["f"]["id"], "name": slip["f"]["name"]})
    monkeypatch.undo()


async def _kas_klaim(db, cid):
    return await db.cash_transactions.count_documents({"ref_type": "reimbursement_claim", "ref_id": cid})


async def test_R3_B1_bayar_ditolak_saat_masukan_gaji_hidup_lalu_kirim_ulang_menyambung(klien, db, slip, monkeypatch):
    cid = await _klaim_slip_diajukan(klien, slip, 70_000)
    await _mati_sesudah_masukan_terbit(slip, cid, monkeypatch)
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    inp = await db.hr_pay_inputs.find_one({"source_ref.id": cid}, {"_id": 0})
    assert (d["status"], d["gl_status"], d["hutang"]["status"], d["hutang"].get("pay_input_id", "")) == \
        ("disetujui", "posted", "open", "") and not d.get("saga_lock") and inp["status"] == "approved"
    r = await klien.get(f"{RMB}/{cid}", headers=slip["hf"])   # keadaan setengah jalan terlihat di rincian
    assert r.status_code == 200 and (r.json().get("gaji") or {}).get("status") == "approved", r.text
    assert r.json()["gaji"]["tersambung"] is False
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=slip["hf"], json={"account_id": "ba_g5cr2s_bank", "tanggal": HARI})
    assert r.status_code == 409, r.text
    assert "masih punya masukan gaji" in r.json()["detail"] and "Kirim ulang ke slip gaji" in r.json()["detail"]
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    assert d["hutang"]["status"] == "open" and not d.get("saga_lock") and await _kas_klaim(db, cid) == 0
    assert (await db.hr_pay_inputs.find_one({"id": inp["id"]}))["status"] == "approved"
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])   # "Kirim ulang ke slip gaji" menyambungkan
    assert r.status_code == 200, r.text
    assert (r.json()["hutang"]["status"], r.json()["hutang"]["pay_input_id"]) == ("lewat_gaji", inp["id"])
    assert await db.hr_pay_inputs.count_documents({"source_ref.id": cid}) == 1


async def test_R3_B1_masukan_terbit_di_jendela_bayar_ditolak_di_bawah_klaim(klien, db, slip, monkeypatch):
    """Pemeriksaan pertama lolos (kiriman awal gagal, belum ada masukan); masukan terbit di antara pemeriksaan dan klaim
    Bayar → pemeriksaan ulang DI BAWAH klaim menolak, tanpa kas, klaim dilepas."""
    from services import cash_ledger
    from services import hr_pay_inputs
    cid = await _klaim_slip_diajukan(klien, slip, 35_000)

    async def gagal(**kw):
        raise ValueError("Karyawan tidak ditemukan di PT ini.")
    monkeypatch.setattr(hr_pay_inputs, "enqueue_input", gagal)
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    monkeypatch.undo()
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "open" and r.json()["hutang"]["gaji_error"], r.text
    asli = cash_ledger.periksa_rekening
    doc = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})

    async def masukan_terbit_di_jendela(*a, **kw):
        await hr_pay_inputs.enqueue_input(
            entity_id=slip["id"], employee_id="emp_g5cr2s", pay_period=PERIODE, component_code="REIMBURSE",
            label=f"Reimbursement {doc['number']}", amount=35_000, source_type="reimbursement",
            source_key=f"reimbursement:{cid}", source_ref={"type": "reimbursement_claim", "id": cid}, actor={"name": "x"})
        return await asli(*a, **kw)
    monkeypatch.setattr(cash_ledger, "periksa_rekening", masukan_terbit_di_jendela)
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=slip["hf"], json={"account_id": "ba_g5cr2s_bank", "tanggal": HARI})
    monkeypatch.undo()
    assert r.status_code == 409 and "masih punya masukan gaji" in r.json()["detail"], r.text
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    assert d["hutang"]["status"] == "open" and not d.get("saga_lock") and await _kas_klaim(db, cid) == 0


async def test_R3_B1_anulir_membatalkan_masukan_yang_belum_tersambung(klien, db, slip, monkeypatch):
    """Pengamatan peninjau (jendela yang sama): Anulir pada klaim setengah jalan ikut membatalkan masukan gajinya
    (dicari dari kunci sumber), jadi gaji tidak membayar klaim yang sudah dianulir."""
    cid = await _klaim_slip_diajukan(klien, slip, 55_000)
    await _mati_sesudah_masukan_terbit(slip, cid, monkeypatch)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda setengah jalan"})
    assert r.status_code == 200 and (r.json()["status"], r.json()["anulir_gl_status"]) == ("dianulir", "posted"), r.text
    assert (await db.hr_pay_inputs.find_one({"source_ref.id": cid}))["status"] == "cancelled"


# ── R2-n1 — pembalik Anulir yang tertinggal `pending` (proses mati di antara NIAT dan jurnal) tampil di Posting Gagal ──
async def test_R3_n1_pembalik_pending_tanpa_klaim_tampil_di_posting_gagal(klien, db, slip, monkeypatch):
    from services import reimbursement_service as rms
    c = await _klaim_slip_disetujui(klien, slip, amount=20_000)
    cid = c["id"]

    async def mati(*a, **kw):   # proses mati sesudah NIAT `dianulir` + `anulir_gl_status=pending`, sebelum jurnal
        raise RuntimeError("proses berhenti")
    monkeypatch.setattr(rms, "_jurnal_pembalik", mati)
    with pytest.raises(RuntimeError):
        await rms.anulir(cid, "klaim ganda pending", {"id": slip["f"]["id"], "name": slip["f"]["name"]})
    monkeypatch.undo()
    d = await db.reimbursement_claims.find_one({"id": cid}, {"_id": 0})
    assert (d["status"], d["anulir_gl_status"], bool(d.get("saga_lock"))) == ("dianulir", "pending", False)
    pf = "/api/finance/posting-failures"
    await db.reimbursement_claims.update_one({"id": cid}, {"$set": {"saga_lock": {"token": "t", "op": "x"}}})
    r = await klien.get(pf, headers=slip["hf"], params={"kind": "reimbursement_claim_anulir"})
    assert not any(x["id"].startswith(cid) for x in r.json()["items"]), "pending yang masih diproses bukan gagal"
    await db.reimbursement_claims.update_one({"id": cid}, {"$unset": {"saga_lock": ""}})
    r = await klien.get(pf, headers=slip["hf"], params={"kind": "reimbursement_claim_anulir"})
    assert r.status_code == 200 and any(x["id"].startswith(cid) for x in r.json()["items"]), r.text
    r = await klien.post(f"{pf}/reimbursement_claim_anulir/{cid}/retry", headers=slip["hf"])
    assert r.status_code == 200, r.text
    assert await _jurnal_klaim(db, cid) == (1, 1)


# ── R2-n2 — yang kalah rebutan kunci rekening diberi tahu pemegang kunci yang sebenarnya (probe c4 P1) ────────────────
async def test_R3_n2_pesan_kalah_kunci_menyebut_pemegang(klien, db, pt, kasir, monkeypatch):
    from services import petty_expense_service as pes
    from services import petty_float_service as pfs
    rek = await _rekening(db, pt, "ba_g5cr3_kk_n2", 500_000)
    asli = pes._terbitkan_kas
    tangkap: dict = {}

    async def isi_ulang_menyelip(doc, periksa, **kw):   # isi ulang datang saat Catat memegang kunci rekening
        try:
            await pfs._kunci(rek, "Kas Kecil N2", {"name": "Bendahara"})
            tangkap["detail"] = "lolos"
        except HTTPException as exc:
            tangkap["detail"] = exc.detail
        return await asli(doc, periksa, **kw)
    monkeypatch.setattr(pes, "_terbitkan_kas", isi_ulang_menyelip)
    d = await _draf(klien, kasir["h"], rek, 10_000)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    monkeypatch.undo()
    assert r.status_code == 200, r.text
    assert f"pengeluaran {d['number']}" in tangkap["detail"] and "Isi ulang" not in tangkap["detail"], tangkap
    tok = await pfs._kunci(rek, "Kas Kecil N2", {"name": "Bendahara"})   # pengeluaran yang kalah dari isi ulang
    try:
        d = await _draf(klien, kasir["h"], rek, 10_000)
        r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    finally:
        await pfs._lepas(rek, tok)
    assert r.status_code == 409 and r.json()["detail"].startswith("Isi ulang rekening"), r.text


# ── R2-n3 — dokumen yang dituntaskan dari kas yang sudah terbit berisi sama dengan jalur normal ──────────────────────
async def test_R3_n3_catat_ulang_mengisi_field_seperti_jalur_normal(klien, db, pt, kasir, monkeypatch):
    from services import petty_expense_service as pes
    kk = await _rekening(db, pt, "ba_g5cr3_kk_n3", 300_000)
    normal = await _draf(klien, kasir["h"], kk, 10_000)
    n = (await klien.post(f"{PE}/{normal['id']}/catat", headers=kasir["h"])).json()
    d = await _draf(klien, kasir["h"], kk, 20_000)
    monkeypatch.setattr(pes, "_terbitkan_kas", _gagal_sesudah_kas(pes))
    with pytest.raises(RuntimeError):
        await pes.catat(d["id"], kasir["aktor"])
    monkeypatch.undo()
    j = (await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])).json()
    assert j["status"] == "dicatat", j
    assert (j.get("account_code"), j.get("account_code_name"), j.get("location_id")) == \
        (n["account_code"], n["account_code_name"], n["location_id"]) and j["location_id"] == "loc_r2"
    assert (j.get("kontrol_potret") or {}).get("dua_orang") is False and (j.get("budget_check") or {}).get("checks")
    assert "niat_kas" not in await db.petty_expenses.find_one({"id": d["id"]}, {"_id": 0})


async def test_R3_n3_setujui_ulang_mengisi_field_dan_penyetuju_kas(klien, db, pt, kasir, penyetuju, akun, sesi,
                                                                   peran_tanpa_acuan, monkeypatch):
    from services import petty_expense_service as pes
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "approve"]}, label="Penyetuju Kedua R3 G5C")
    u2 = await akun(rid, entitas=(pt["id"],))
    h2 = await sesi(u2, entitas=pt["id"])
    kk = await _rekening(db, pt, "ba_g5cr3_kk_n3b", 5_000_000)
    d = await _draf(klien, kasir["h"], kk, 1_200_000)
    assert (await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])).json()["status"] == "menunggu_persetujuan"
    monkeypatch.setattr(pes, "_terbitkan_kas", _gagal_sesudah_kas(pes))
    with pytest.raises(RuntimeError):
        await pes.setujui(d["id"], penyetuju["aktor"])
    monkeypatch.undo()
    r = await klien.post(f"{PE}/{d['id']}/approve", headers=h2)   # orang lain menuntaskan
    j = r.json()
    assert r.status_code == 200 and j["status"] == "dicatat", r.text
    kas = (await _kas(db, d["id"]))[0]
    assert (j["disetujui_oleh"], j["disetujui_oleh_id"]) == (penyetuju["u"]["name"], penyetuju["u"]["id"]) == \
        (kas["disetujui_oleh"], kas["disetujui_oleh_id"])
    assert j.get("account_code_name") and (j.get("budget_check_setuju") or {}).get("checks")


# ── R2-n4 — pelepasan kunci rekening yang galat tidak meninggalkan klaim dokumen ─────────────────────────────────────
async def test_R3_n4_lepas_kunci_rekening_galat_klaim_dokumen_tetap_dilepas(klien, db, pt, kasir, penyetuju, monkeypatch):
    """Jalur gagal (409 saldo sesudah kunci rekening diambil) + pelepasan kunci rekening yang melempar: klaim dokumen
    tetap dilepas, jadi dokumen bisa diproses lagi tanpa admin membuka Kunci Saga."""
    from services import petty_expense_service as pes

    async def galat(*a, **kw):
        raise RuntimeError("basis data putus saat melepas kunci rekening")
    kk = await _rekening(db, pt, "ba_g5cr3_kk_n4", 5_000)
    d = await _draf(klien, kasir["h"], kk, 10_000)   # di atas saldo → 409 sesudah kunci rekening diambil
    monkeypatch.setattr(pes, "_lepas_rekening", galat)
    with pytest.raises(RuntimeError):
        await pes.catat(d["id"], kasir["aktor"])
    monkeypatch.undo()
    doc = await db.petty_expenses.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draf" and not doc.get("saga_lock"), doc.get("saga_lock")
    kk2 = await _rekening(db, pt, "ba_g5cr3_kk_n4b", 5_000_000)
    d2 = await _draf(klien, kasir["h"], kk2, 1_300_000)
    assert (await klien.post(f"{PE}/{d2['id']}/catat", headers=kasir["h"])).json()["status"] == "menunggu_persetujuan"
    await db.bank_accounts.update_one({"id": kk2}, {"$set": {"opening_balance": 1_000}})   # saldo habis sebelum disetujui
    monkeypatch.setattr(pes, "_lepas_rekening", galat)
    with pytest.raises(RuntimeError):
        await pes.setujui(d2["id"], penyetuju["aktor"])
    monkeypatch.undo()
    doc = await db.petty_expenses.find_one({"id": d2["id"]}, {"_id": 0})
    assert doc["status"] == "menunggu_persetujuan" and not doc.get("saga_lock"), doc.get("saga_lock")
