"""G1-F putaran 2 (P2, K1) — pembatalan & retur antar-PT: diperiksa di KEDUA PT sebelum apa pun berubah, dan yang terhenti
di tengah bisa dilanjutkan dari Posting Gagal.

Hitung tangan: transaksi 100 m × Rp 50.000 = 5.000.000, dikonfirmasi → 2 jurnal (penjual, pembeli). Dibatalkan → 2 jurnal
pembalik; neto tiap akun di kedua buku 0. Bulan berjalan dikunci di SALAH SATU PT → ditolak dan tidak ada yang berubah
(dulu: kedua dokumen "Batal", pembalik terbit di penjual saja, dan tidak bisa diulang). Retur 40 m = 2.000.000.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI, tutup_periode
from test_GB_G1F_antar_pt import KANDA, KSC, _asal, _pasangan, _retur, roll_pembeli

pytestmark = pytest.mark.anyio

JT = 1_000_000


class Mati(BaseException):
    """Proses mati di tengah: bukan `Exception`, jadi tidak tertangkap penanganan galat mana pun."""


async def _mati(*_a, **_k):
    raise Mati()


async def _neto(db, awalan):
    """Neto debit − kredit per (PT, akun) semua jurnal hidup transaksi itu, termasuk pembaliknya."""
    out = {}
    async for je in db.journal_entries.find({"source_id": {"$regex": f"^{awalan}:"}, "status": {"$ne": "void"}}):
        for ln in je["lines"]:
            k = (je["entity_id"], ln["account_code"])
            out[k] = round(out.get(k, 0) + float(ln.get("debit") or 0) - float(ln.get("credit") or 0), 2)
    return {k: v for k, v in out.items() if v}


async def _pembalik(db, pid):
    return await db.journal_entries.count_documents({"source_id": {"$regex": f"^{pid}:.*:reversal$"}})


def _pt(kepala, pt):
    return {**kepala, "X-Entity-Id": pt}


async def _panel(klien, kepala, jenis, dok):
    """Baris panel semua PT (panelnya sendiri hanya menampilkan PT yang sedang dibuka)."""
    r = await klien.get(f"/api/finance/posting-failures?kind={jenis}&page_size=200", headers=_pt(kepala, "all"))
    assert r.status_code == 200, r.text
    return [x for x in r.json()["items"] if x["id"] in dok]


async def _terkonfirmasi(db, pid, tugas=False):
    from services import interco_service as ics
    await db.interco_transactions.insert_many(_pasangan(pid, status="draft"))
    await ics.confirm(f"{pid}_s", AKTOR_UJI)
    if tugas:
        await db.warehouse_transfers.insert_one({"id": f"wt_{pid}", "code": f"WT-{pid}", "interco_pair_id": pid,
                                                 "status": "waiting_approval", "entity_id": KSC, "created_at": now_iso()})


@pytest.mark.parametrize("pt,nama", [(KSC, "penjual"), (KANDA, "pembeli")])
async def test_P2_bulan_terkunci_di_salah_satu_pt_ditolak_tanpa_perubahan(aplikasi, db, klien, kepala_admin, pt, nama):
    pid = f"p2_{nama}"
    await _terkonfirmasi(db, pid, tugas=True)
    sebelum = await db.interco_transactions.find({"pair_id": pid}, {"_id": 0}).sort("id", 1).to_list(2)
    jurnal = await db.journal_entries.count_documents({})
    tutup = await tutup_periode(pt, now_iso()[:7])
    try:
        r = await klien.post(f"/api/interco/transactions/{pid}_s/cancel", headers=kepala_admin,
                             json={"note": "salah pilih PT"})
    finally:
        await db.period_closings.delete_one({"id": tutup["id"]})
    assert r.status_code == 409, r.text
    assert "Tidak ada yang berubah" in r.text and "tutup" in r.text.lower(), r.text
    sesudah = await db.interco_transactions.find({"pair_id": pid}, {"_id": 0}).sort("id", 1).to_list(2)
    assert sesudah == sebelum                                                   # status, kunci, penanda: tetap
    assert await db.journal_entries.count_documents({}) == jurnal
    assert (await db.warehouse_transfers.find_one({"id": f"wt_{pid}"}))["status"] == "waiting_approval"
    # bulan dibuka → pembatalan yang sama berhasil, kedua buku kembali nol
    r = await klien.post(f"/api/interco/transactions/{pid}_s/cancel", headers=kepala_admin,
                         json={"note": "salah pilih PT"})
    assert r.status_code == 200, r.text
    assert r.json()["reversed_journals"] == 2 and await _neto(db, pid) == {}
    assert (await db.warehouse_transfers.find_one({"id": f"wt_{pid}"}))["status"] == "cancelled"


async def test_P2_akun_nonaktif_di_pembeli_ditolak_tanpa_perubahan(aplikasi, db, klien, kepala_admin, paksa_jurnal_gagal):
    await _terkonfirmasi(db, "p2akun")
    async with paksa_jurnal_gagal("akun", entity_id=KANDA, kode_akun="2-1250"):
        r = await klien.post("/api/interco/transactions/p2akun_s/cancel", headers=kepala_admin,
                             json={"note": "salah pilih PT"})
    assert r.status_code == 409 and "Tidak ada yang berubah" in r.text, r.text
    assert (await _asal(db, "p2akun"))["status"] == "confirmed" and await _pembalik(db, "p2akun") == 0


async def test_P2_pembalik_satu_pt_gagal_tampil_di_panel_lalu_diulang_sekali(aplikasi, db, klien, kepala_admin,
                                                                             paksa_jurnal_gagal):
    """Galat yang tidak terbaca pemeriksaan (mis. database putus sesudah pembalik penjual terbit)."""
    await _terkonfirmasi(db, "p2gagal")
    from services import interco_service as ics
    from services import gl_service as gl
    asli, n = gl._insert_entry, {"i": 0}

    async def putus(*a, **k):
        n["i"] += 1
        if n["i"] == 2:
            raise RuntimeError("koneksi putus")
        return await asli(*a, **k)
    gl._insert_entry = putus
    try:
        r = await klien.post("/api/interco/transactions/p2gagal_s/cancel", headers=kepala_admin,
                             json={"note": "salah pilih PT"})
    finally:
        gl._insert_entry = asli
    assert r.status_code == 200, r.text
    assert "Posting Gagal" in r.json()["warning"]
    baris = await _panel(klien, kepala_admin, "interco_cancel", ("p2gagal_s", "p2gagal_b"))
    assert [b["id"] for b in baris] == ["p2gagal_b"] and "koneksi putus" in baris[0]["error"]
    for kali in (200, 404):   # ulang kedua: sudah tidak ada di daftar
        u = await klien.post("/api/finance/posting-failures/interco_cancel/p2gagal_b/retry",
                             headers=_pt(kepala_admin, KANDA))
        assert u.status_code == kali, u.text
    assert await _pembalik(db, "p2gagal") == 2 and await _neto(db, "p2gagal") == {}
    assert (await _asal(db, "p2gagal"))["status"] == "cancelled"


async def test_P2_batal_mati_di_tengah_bisa_dilanjutkan(aplikasi, db, klien, kepala_admin, monkeypatch):
    from services import interco_service as ics
    from services import twin_journal as twin
    await _terkonfirmasi(db, "p2mati", tugas=True)
    await db.inventory_rolls.insert_one({
        "id": "roll_p2mati", "roll_no": "R-P2MATI", "status": "reserved", "owner_entity_id": KSC, "product_id": "prd_g1f",
        "warehouse_id": "wh_uji", "length_remaining": 100, "reserved_ref": {"type": "transfer", "id": "wt_p2mati"}})
    with monkeypatch.context() as m:
        m.setattr(twin, "post_twin", _mati)
        with pytest.raises(Mati):
            await ics.cancel("p2mati_s", "Finance", "salah pilih PT")
    assert (await _asal(db, "p2mati"))["status"] == "cancelled" and await _pembalik(db, "p2mati") == 0
    baris = await _panel(klien, kepala_admin, "interco_cancel", ("p2mati_s", "p2mati_b"))
    assert len(baris) == 2
    u = await klien.post("/api/finance/posting-failures/interco_cancel/p2mati_s/retry", headers=kepala_admin)
    assert u.status_code == 200, u.text
    assert await _neto(db, "p2mati") == {} and await _pembalik(db, "p2mati") == 2
    assert await _panel(klien, kepala_admin, "interco_cancel", ("p2mati_s", "p2mati_b")) == []
    assert (await db.inventory_rolls.find_one({"id": "roll_p2mati"}))["status"] == "available"
    assert (await _asal(db, "p2mati"))["warehouse_transfer_status"] == "cancelled"


async def test_P2_sisi_yang_jurnalnya_belum_pernah_terbit_tidak_dijurnal_sesudah_batal(aplikasi, db, klien, kepala_admin,
                                                                                     paksa_jurnal_gagal):
    """Konfirmasi gagal di PT pembeli lalu transaksinya dibatalkan: jurnal pembeli tidak boleh terbit belakangan."""
    from services import interco_service as ics
    await _terkonfirmasi(db, "p2sisi")
    await db.journal_entries.delete_one({"source_id": "p2sisi:buyer"})
    await db.interco_transactions.update_one({"id": "p2sisi_b"}, {"$set": {"gl_status": "failed", "gl_error": "uji"}})
    r = await klien.post("/api/interco/transactions/p2sisi_s/cancel", headers=kepala_admin, json={"note": "salah pilih PT"})
    assert r.status_code == 200, r.text
    assert await _panel(klien, kepala_admin, "interco_transaction", ("p2sisi_b",)) == []
    await ics.repost_gl("p2sisi", "Finance")
    assert await _neto(db, "p2sisi") == {}
    assert await db.journal_entries.count_documents({"source_id": "p2sisi:buyer"}) == 0


@pytest.mark.parametrize("pt", [KSC, KANDA])
async def test_P2_setuju_retur_dan_pelunasan_memeriksa_kedua_pt(aplikasi, db, klien, kepala_admin, pt):
    """Pembanding: pintu antar-PT lain yang berjurnal di dua buku sudah menolak sebelum menulis; dikunci di sini."""
    pid = f"p2cek{pt[-3:]}"
    await db.interco_transactions.insert_many(_pasangan(pid))
    await db.interco_returns.insert_many(_retur(f"{pid}_r", pid, qty=40))
    await db.bank_accounts.update_one({"id": f"rek_p2_{KANDA}"}, {"$setOnInsert": {
        "name": "Bank Kanda P2", "entity_id": KANDA, "account_type": "bank", "cash_type": "kas_besar", "is_active": True}},
        upsert=True)
    await db.bank_accounts.update_one({"id": f"rek_p2_{KSC}"}, {"$setOnInsert": {
        "name": "Bank KSC P2", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar", "is_active": True}},
        upsert=True)
    lunas = await db.interco_settlements.count_documents({})
    tutup = await tutup_periode(pt, now_iso()[:7])
    try:
        a = await klien.post(f"/api/interco/returns/{pid}_r_ret/approve", headers=kepala_admin, json={"note": ""})
        b = await klien.post("/api/interco/settlements", headers=kepala_admin, json={
            "payer_entity_id": KANDA, "payee_entity_id": KSC, "method": "transfer", "settle_date": now_iso()[:10],
            "transactions": [{"interco_id": f"{pid}_s"}]})
    finally:
        await db.period_closings.delete_one({"id": tutup["id"]})
    assert (a.status_code, b.status_code) == (409, 409), (a.text, b.text)
    o = await _asal(db, pid)
    assert o["status"] == "received" and not o["settled_amount"] and not o["returned_amount"]
    assert (await db.interco_returns.find_one({"id": f"{pid}_r_ret"}))["status"] == "draft"
    assert await db.interco_settlements.count_documents({}) == lunas


async def test_K1_setuju_retur_mati_sebelum_jurnal_tampil_dan_dilanjutkan(aplikasi, db, klien, kepala_admin, monkeypatch):
    from services import interco_return_service as icret
    await db.interco_transactions.insert_many(_pasangan("k1ret"))
    await db.interco_returns.insert_many(_retur("k1ret_r", "k1ret", qty=40))
    await roll_pembeli(db, 40, "k1ret")
    with monkeypatch.context() as m:
        m.setattr(icret, "repost_gl", _mati)
        with pytest.raises(Mati):
            await icret.approve("k1ret_r_ret", AKTOR_UJI)
    dok = ("k1ret_r_ret", "k1ret_r_rcv")
    baris = await _panel(klien, kepala_admin, "interco_return", dok)
    assert {b["id"] for b in baris} == set(dok), baris
    u = await klien.post("/api/finance/posting-failures/interco_return/k1ret_r_ret/retry",
                         headers=_pt(kepala_admin, KANDA))
    assert u.status_code == 200, u.text
    o = await _asal(db, "k1ret")
    assert o["returned_amount"] == 2 * JT and o["returned_qty"] == 40            # dulu tetap kosong
    assert await db.journal_entries.count_documents({"source_id": {"$regex": "^k1ret_r:"}}) == 2
    assert await _panel(klien, kepala_admin, "interco_return", dok) == []


async def test_K1_retur_yang_kuncinya_masih_terpasang_tidak_diulang_diam_diam(aplikasi, db, klien, kepala_admin):
    """Setuju yang masih berjalan (kunci terpasang): Ulang ditolak dengan arahan melepas kunci, tanpa jurnal."""
    await db.interco_transactions.insert_many(_pasangan("k1kunci"))
    r = _retur("k1kunci_r", "k1kunci", qty=40)
    for d in r:
        d.update(status="approved", gl_status="pending")
    r[0]["saga_lock"] = {"action": "interco_return_approve", "by": "Finance", "started_at": now_iso(), "token": "lk_x"}
    await db.interco_returns.insert_many(r)
    u = await klien.post("/api/finance/posting-failures/interco_return/k1kunci_r_ret/retry",
                         headers=_pt(kepala_admin, KANDA))
    assert u.status_code == 409 and "Kunci Saga" in u.text, u.text
    assert await db.journal_entries.count_documents({"source_id": {"$regex": "^k1kunci_r:"}}) == 0


async def test_K1_periksa_kunci_saga_menyebut_retur_dan_batal_yang_sudah_tertulis(aplikasi, db, klien, kepala_admin):
    kunci = {"action": "interco_return_approve", "by": "Finance", "started_at": "2026-01-01T00:00:00+00:00", "token": "lk_y"}
    await db.interco_transactions.insert_many(_pasangan("k1periksa"))
    r = _retur("k1periksa_r", "k1periksa", qty=40)
    for d in r:
        d.update(status="approved", gl_status="pending", approved_at=now_iso())
    r[0]["saga_lock"] = kunci
    await db.interco_returns.insert_many(r)
    p = await klien.get("/api/saga-locks/interco_returns/k1periksa_r_ret/inspect", headers=kepala_admin)
    assert p.status_code == 200 and p.json()["effects"], p.text
    assert p.json()["effects"][0]["collection"] == "interco_returns"
    await db.interco_transactions.update_many({"pair_id": "k1periksa"}, {"$set": {"status": "cancelled",
                                                                                  "cancelled_at": now_iso()}})
    await db.interco_transactions.update_one({"id": "k1periksa_s"}, {"$set": {"saga_lock": {**kunci,
                                                                                         "action": "interco_cancel"}}})
    p = await klien.get("/api/saga-locks/interco_transactions/k1periksa_s/inspect", headers=kepala_admin)
    assert p.status_code == 200 and p.json()["effects"], p.text
