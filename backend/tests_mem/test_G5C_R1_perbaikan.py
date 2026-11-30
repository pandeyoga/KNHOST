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


# ── T3 M1 — Ajukan klaim: klaim dulu, potret & periksa dokumen yang diklaim; ubah/lampiran menolak klaim ──────────────
@pytest.fixture(scope="module")
async def karyawan(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Klaim R1 G5C")
    u = await akun(rid, entitas=(pt["id"],))
    return {"u": u, "aktor": {"id": u["id"], "name": u["name"]}, "h": await sesi(u, entitas=pt["id"])}


async def _klaim(klien, h, amount=200_000, **kw):
    r = await klien.post(RMB, headers={**h, "Idempotency-Key": f"g5cr1-rmb-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai R1",
                                          "amount": amount}], "cara_bayar": "finance", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _baris(amount):
    return {"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai R1", "amount": amount}]}


async def test_R1_T3M1_ubah_di_jendela_ajukan_ditolak_potret_dari_dokumen_diklaim(klien, db, pt, karyawan,
                                                                                 monkeypatch):
    from services import atomic_claim
    from services import dual_control
    from services import reimbursement_service as rms
    await resolver.set_value("kontrol.reimbursement.batas_nominal", 300_000, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C R1")
    try:
        c = await _klaim(klien, karyawan["h"])
        asli = dual_control.potret_keputusan
        ubah: dict = {}

        async def potret_lalu_ubah(aksi, eid, nominal, **kw):
            if aksi == "reimbursement":
                try:
                    await rms.ubah(c["id"], _baris(900_000), karyawan["aktor"])
                    ubah["status"] = 200
                except HTTPException as exc:
                    ubah["status"], ubah["detail"] = exc.status_code, exc.detail
            return await asli(aksi, eid, nominal, **kw)
        monkeypatch.setattr(dual_control, "potret_keputusan", potret_lalu_ubah)
        r = await klien.post(f"{RMB}/{c['id']}/ajukan", headers=karyawan["h"])
        monkeypatch.setattr(dual_control, "potret_keputusan", asli)
        assert r.status_code == 200, r.text
        j = r.json()
        assert ubah["status"] == 409 and "sedang diproses" in ubah["detail"], ubah
        assert j["status"] == "diajukan" and j["total"] == 200_000 and j["kontrol_potret"]["nominal"] == 200_000

        # ubah yang mendarat SEBELUM klaim → potret dinilai atas total baru
        c2 = await _klaim(klien, karyawan["h"])
        asli_klaim = atomic_claim.claim

        async def ubah_lalu_klaim(coll, doc_id, action, **kw):
            if action == "reimbursement_ajukan":
                await rms.ubah(doc_id, _baris(900_000), karyawan["aktor"])
            return await asli_klaim(coll, doc_id, action, **kw)
        monkeypatch.setattr(atomic_claim, "claim", ubah_lalu_klaim)
        r = await klien.post(f"{RMB}/{c2['id']}/ajukan", headers=karyawan["h"])
        monkeypatch.setattr(atomic_claim, "claim", asli_klaim)
        j = r.json()
        assert r.status_code == 200 and j["total"] == 900_000, r.text
        assert j["kontrol_potret"]["nominal"] == 900_000 and j["kontrol_potret"]["dua_orang"] is True
    finally:
        await resolver.clear_layer("kontrol.reimbursement.batas_nominal", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="uji G5-C R1 selesai")


async def test_R1_T3M1_lampiran_dan_ubah_klaim_ditolak_selama_klaim(klien, db, pt, karyawan):
    c = await _klaim(klien, karyawan["h"])
    await db.reimbursement_claims.update_one({"id": c["id"]}, {"$set": {"saga_lock": {"action": "x", "token": "lk"}}})
    r = await klien.post(f"{RMB}/{c['id']}/lampiran", headers=karyawan["h"],
                         files={"file": ("nota.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")})
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text
    r = await klien.patch(f"{RMB}/{c['id']}", headers=karyawan["h"], json={"catatan": "ubah saat diklaim"})
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text
    await db.reimbursement_claims.update_one({"id": c["id"]}, {"$unset": {"saga_lock": ""}})


# ── T3 C1 — Anulir klaim memakai klaim atomik; Setujui memegang klaim sampai jurnal & hutang selesai ──────────────────
FIN = {"id": "uji_fin_r1", "name": "Finance R1"}
VOID = {"id": "uji_void_r1", "name": "Penganulir R1"}


async def _klaim_diajukan(klien, h, amount=200_000):
    c = await _klaim(klien, h, amount=amount)
    r = await klien.post(f"{RMB}/{c['id']}/ajukan", headers=h)
    assert r.status_code == 200, r.text
    return c["id"]


async def _hitung_jurnal(db, cid):
    akui = await db.journal_entries.count_documents({"source_type": "reimbursement_claim", "source_id": cid,
                                                     "status": {"$ne": "void"}})
    balik = await db.journal_entries.count_documents({"source_type": "reimbursement_claim_reversal",
                                                      "source_id": cid})
    kas = await db.cash_transactions.count_documents({"ref_type": "reimbursement_claim", "ref_id": cid,
                                                      "status": {"$ne": "void"}})
    return akui, balik, kas


async def test_R1_T3C1_bayar_di_jendela_anulir_ditolak_hutang_tidak_terbalik_dua_kali(klien, db, pt, monkeypatch):
    """Probe P2 peninjau: Bayar selesai di jendela Anulir → dulu pembalik terbit walau klaim dibayar (2-1650 dari
    +200.000 ke −200.000). Kini Anulir memegang klaim: Bayar di jendela 409, Anulir tuntas, saldo hutang kembali nol."""
    from pembantu import saldo_akun
    from services import gl_service as gl
    from services import reimbursement_service as rms
    cid = await _klaim_diajukan(klien, pt["h"])
    r = await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "open", r.text
    h0 = await saldo_akun("2-1650", pt["id"])
    asli = gl.reverse_document
    bayar: dict = {}

    async def bayar_dulu_lalu_balik(*a, **kw):
        try:
            await rms.bayar(cid, {"account_id": BANK, "tanggal": HARI}, FIN)
            bayar["status"] = 200
        except HTTPException as exc:
            bayar["status"] = exc.status_code
        return await asli(*a, **kw)
    monkeypatch.setattr(gl, "reverse_document", bayar_dulu_lalu_balik)
    res = await rms.anulir(cid, "klaim ganda R1", VOID)
    monkeypatch.setattr(gl, "reverse_document", asli)
    akui, balik, kas = await _hitung_jurnal(db, cid)
    assert bayar["status"] == 409 and res["status"] == "dianulir", (bayar, res.get("status"))
    assert (balik, kas) == (1, 0) and res["hutang"]["status"] == "batal"
    assert await saldo_akun("2-1650", pt["id"]) == h0 - 200_000


async def test_R1_T3C1_anulir_di_jendela_bayar_ditolak(klien, db, pt, monkeypatch):
    """Arah sebaliknya: Anulir mendarat saat Bayar memegang klaim → 409; Bayar tuntas, tanpa pembalik."""
    from services import cash_ledger
    from services import reimbursement_service as rms
    cid = await _klaim_diajukan(klien, pt["h"])
    assert (await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])).status_code == 200
    asli = cash_ledger.create_cash
    anulir: dict = {}

    async def anulir_lalu_kas(**kw):
        try:
            await rms.anulir(cid, "klaim ganda R1", VOID)
            anulir["status"] = 200
        except HTTPException as exc:
            anulir["status"] = exc.status_code
        return await asli(**kw)
    monkeypatch.setattr(cash_ledger, "create_cash", anulir_lalu_kas)
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=pt["h"], json={"account_id": BANK, "tanggal": HARI})
    monkeypatch.setattr(cash_ledger, "create_cash", asli)
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "paid", r.text
    assert anulir["status"] == 409 and await _hitung_jurnal(db, cid) == (1, 0, 1)


async def test_R1_T3C1_anulir_saat_jurnal_pengakuan_terbit_ditolak(klien, db, pt, monkeypatch):
    """Probe P3 peninjau: Anulir saat Setujui sedang menerbitkan jurnal pengakuan → dulu jurnal yatim (klaim dianulir,
    jurnal pengakuan aktif, tanpa pembalik). Kini Setujui memegang klaim → Anulir 409; sesudahnya Anulir membalik."""
    from services import gl_service as gl
    from services import reimbursement_service as rms
    cid = await _klaim_diajukan(klien, pt["h"], amount=70_000)
    asli = gl.post_reimbursement_claim
    anulir: dict = {}

    async def anulir_dulu(**kw):
        try:
            await rms.anulir(cid, "batal R1 di jendela", VOID)
            anulir["status"] = 200
        except HTTPException as exc:
            anulir["status"] = exc.status_code
        return await asli(**kw)
    monkeypatch.setattr(gl, "post_reimbursement_claim", anulir_dulu)
    r = await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])
    monkeypatch.setattr(gl, "post_reimbursement_claim", asli)
    j = r.json()
    assert r.status_code == 200 and anulir["status"] == 409, (r.text[:200], anulir)
    assert (j["status"], j["gl_status"], j["hutang"]["status"]) == ("disetujui", "posted", "open")
    assert not (await db.reimbursement_claims.find_one({"id": cid})).get("saga_lock")
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=pt["h"], json={"alasan": "batal sesudah disetujui"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir", r.text
    assert await _hitung_jurnal(db, cid) == (1, 1, 0)


async def test_R1_T3C1_anulir_ditolak_bila_jurnal_pengakuan_masih_pending(klien, db, pt):
    cid = await _klaim_diajukan(klien, pt["h"], amount=50_000)
    assert (await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])).status_code == 200
    await db.reimbursement_claims.update_one({"id": cid}, {"$set": {"gl_status": "pending"}})
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=pt["h"], json={"alasan": "pending tidak boleh"})
    assert r.status_code == 409 and "sedang terbit" in r.json()["detail"], r.text
    await db.reimbursement_claims.update_one({"id": cid}, {"$set": {"gl_status": "posted"}})


async def test_R1_T3C1_setujui_lagi_menuntaskan_jurnal_tertinggal(klien, db, pt):
    """Setujui yang mati sesudah NIAT (`gl_status` pending, klaim dilepas admin) → Setujui lagi meneruskan JURNAL."""
    cid = await _klaim_diajukan(klien, pt["h"], amount=40_000)
    await db.reimbursement_claims.update_one({"id": cid}, {"$set": {"status": "disetujui", "gl_status": "pending",
                                                                     "tanggal_jurnal": HARI}})
    r = await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])
    j = r.json()
    assert r.status_code == 200 and (j["gl_status"], j["hutang"]["status"]) == ("posted", "open"), r.text
    assert await _hitung_jurnal(db, cid) == (1, 0, 0)


# ── T5 I-1 — bukti gabungan yang dibatalkan tidak hidup lagi; kas tidak terkunci ke bukti batal ──────────────────────
async def _kas_manual(klien, h, amount, *, arah="in", rek=BANK, ct="kas_besar", kategori="lain"):
    r = await klien.post("/api/cash-transactions", headers={**h, "Idempotency-Key": f"g5cr1-k-{next(_n)}"},
                         json={"cash_type": ct, "direction": arah, "amount": amount, "category": kategori,
                               "description": f"uji R1 {amount}", "account_id": rek, "txn_date": HARI})
    assert r.status_code == 200, r.text
    return r.json()


async def test_R1_T5I1_mutasi_gabung_batal_lalu_buat_lagi(klien, db, pt):
    """Probe P1 peninjau: baris mutasi tercocok ke 2 kas → bukti gabungan → batal → Bukti kas lagi. Dulu: kunci tetap
    menghidupkan id bukti yang batal, kas terkunci ke bukti batal, nomor terbakar, per transaksi 409."""
    k1 = await _kas_manual(klien, pt["h"], 100_000)
    k2 = await _kas_manual(klien, pt["h"], 50_000)
    lid = "stl_g5cr1_gab"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BANK, "entity_id": pt["id"], "stmt_date": HARI, "amount": 150_000.0,
        "direction": "in", "description": "setoran", "status": "matched", "match_type": "n:1",
        "allocations": [{"txn_id": k1["id"], "amount": 100_000.0}, {"txn_id": k2["id"], "amount": 50_000.0}],
        "matched_txn_ids": [k1["id"], k2["id"]], "created_at": "2026-11-10T03:00:00+00:00"})
    r = await klien.post(f"{BK}/mutasi/{lid}", headers={**pt["h"], "Idempotency-Key": "g5cr1-m1"})
    assert r.status_code == 200, r.text
    b1 = r.json()["bukti"][0]
    r = await klien.post(f"{BK}/{b1['id']}/batal", headers={**pt["h"], "Idempotency-Key": "g5cr1-b1"},
                         json={"alasan": "salah gabung, ulang"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{BK}/mutasi/{lid}", headers={**pt["h"], "Idempotency-Key": "g5cr1-m2"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["bukti"]) == 1 and j["bisa_buat"] is False, j
    b2 = j["bukti"][0]
    assert b2["id"] != b1["id"] and b2["status"] == "aktif" and sorted(b2["cash_ids"]) == sorted([k1["id"], k2["id"]])
    assert int(b2["number"].rsplit("-", 1)[1]) == int(b1["number"].rsplit("-", 1)[1]) + 1   # tanpa nomor terbakar
    c1 = await db.cash_transactions.find_one({"id": k1["id"]}, {"_id": 0})
    assert (c1["bukti_kas_id"], c1["bukti_kas_number"]) == (b2["id"], b2["number"])
    assert (await db.cash_vouchers.find_one({"id": b1["id"]}))["status"] == "batal"
    # batal bukti kedua → kas bebas: per transaksi boleh
    r = await klien.post(f"{BK}/{b2['id']}/batal", headers={**pt["h"], "Idempotency-Key": "g5cr1-b2"},
                         json={"alasan": "dipisah per transaksi"})
    assert r.status_code == 200, r.text
    r = await klien.post(BK, headers={**pt["h"], "Idempotency-Key": "g5cr1-p1"}, json={"cash_ids": [k1["id"]]})
    assert r.status_code == 200 and r.json()["mode"] == "per_transaksi", r.text


async def test_R1_T5I1_gabung_berkunci_sama_sesudah_batal_membuat_bukti_baru(klien, db, pt):
    ka = await _kas_manual(klien, pt["h"], 11_000)
    kb = await _kas_manual(klien, pt["h"], 12_000)
    h = {**pt["h"], "Idempotency-Key": "g5cr1-gabung-sama"}
    b1 = (await klien.post(BK, headers=h, json={"cash_ids": [ka["id"], kb["id"]]})).json()
    assert (await klien.post(f"{BK}/{b1['id']}/batal", headers=pt["h"], json={"alasan": "ulang gabung"})).status_code \
        == 200
    from services import cash_voucher_service as cvs   # kunci yang sama dipakai lagi (mis. sesudah TTL idempotensi)
    b2 = await cvs.buat([ka["id"], kb["id"]], {"id": "uji", "name": "Uji"}, [pt["id"]], idem_key="g5cr1-gabung-sama")
    assert b2["id"] != b1["id"] and b2["status"] == "aktif"


async def test_R1_T5I1_klaim_kas_ke_bukti_batal_dianggap_bebas(klien, db, pt):
    """Penanda kas yang menunjuk bukti yang sudah batal (data lama / proses mati) tidak mengunci kas."""
    k = await _kas_manual(klien, pt["h"], 13_000)
    await db.cash_vouchers.insert_one({"id": "bkv_r1_batal", "number": "X/BKM-0000", "status": "batal",
                                       "entity_id": pt["id"], "cash_ids": [k["id"]], "mode": "gabung"})
    await db.cash_transactions.update_one({"id": k["id"]}, {"$set": {"bukti_kas_id": "bkv_r1_batal",
                                                                     "bukti_kas_number": "X/BKM-0000"}})
    r = await klien.post(BK, headers={**pt["h"], "Idempotency-Key": "g5cr1-bebas"}, json={"cash_ids": [k["id"]]})
    assert r.status_code == 200 and r.json()["status"] == "aktif", r.text

# ── T5 I-2 — bukti yang sudah ada tidak dikembalikan ke pengguna PT lain ──────────────────────────────────────────────
async def test_R1_T5I2_lintas_pt_lewat_bukti_yang_sudah_ada_404(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    """Probe P2 peninjau: kas PT A sudah berbukti; pengguna yang hanya ber-PT B mengirim id kas itu → dulu 200 berisi bukti
    PT A. Kini 404 (sama dengan GET rincian)."""
    k = await _kas_manual(klien, pt["h"], 77_000)
    b = (await klien.post(BK, headers={**pt["h"], "Idempotency-Key": "g5cr1-x1"}, json={"cash_ids": [k["id"]]})).json()
    rid = await peran_tanpa_acuan({"cash_voucher": ["view", "create"], "cash": ["view"]}, label="Kasir PT B R1")
    u = await akun(rid, entitas=(pt["b"],))
    h = await sesi(u, entitas=pt["b"])
    r = await klien.post(BK, headers={**h, "Idempotency-Key": "g5cr1-x2"}, json={"cash_ids": [k["id"]]})
    assert r.status_code == 404 and b["number"] not in r.text, r.text
    assert (await klien.get(f"{BK}/{b['id']}", headers=h)).status_code == 404
    from services import cash_voucher_service as cvs   # cabang gabungan berkunci: bukti PT A tidak bocor ke PT B
    ka = await _kas_manual(klien, pt["h"], 78_000)
    kb = await _kas_manual(klien, pt["h"], 79_000)
    g = await cvs.buat([ka["id"], kb["id"]], {"id": "uji", "name": "Uji"}, [pt["id"]], idem_key="g5cr1-x3")
    with pytest.raises(HTTPException) as exc:
        await cvs.buat([ka["id"], kb["id"]], {"id": "uji", "name": "Uji"}, [pt["b"]], idem_key="g5cr1-x3")
    assert exc.value.status_code == 404 and g["number"] not in str(exc.value.detail)


# ── T1 M1 — kirim ulang draf berkunci sama dikenali SEBELUM isian divalidasi ulang ────────────────────────────────────
async def test_R1_T1M1_kirim_ulang_draf_sesudah_rekening_dinonaktifkan(klien, db, pt, kasir):
    from services import petty_expense_service as pes
    isi = {"tanggal": HARI, "account_id": KK2, "category": "atk", "uraian": "Kertas ulang R1", "amount": 10_000}
    d = await pes.buat(isi, kasir["aktor"], pt["id"], idem_key="g5cr1-ulang")
    await db.bank_accounts.update_one({"id": KK2}, {"$set": {"is_active": False}})
    try:
        d2 = await pes.buat(isi, kasir["aktor"], pt["id"], idem_key="g5cr1-ulang")
    finally:
        await db.bank_accounts.update_one({"id": KK2}, {"$set": {"is_active": True}})
    assert d2["id"] == d["id"] and d2["number"] == d["number"]


# ── T1 M2 — saldo kas kecil tidak boleh negatif; usulan isi ulang tidak melebihi dana tetap ───────────────────────────
async def test_R1_T1M2_pengeluaran_melebihi_saldo_ditolak(klien, db, pt, kasir, akun, sesi, peran_tanpa_acuan):
    kk3 = "ba_g5cr1_kk3"
    await db.bank_accounts.insert_one({"id": kk3, "name": "Kas Kecil Tipis", "account_type": "cash",
                                       "cash_type": "kas_kecil", "entity_id": pt["id"], "location_id": "loc_r1_a",
                                       "is_active": True, "status": "active", "opening_balance": 100_000})
    d = await _draf_pe(klien, kasir["h"], account_id=kk3, amount=150_000)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    assert r.status_code == 409 and "Saldo buku Kas Kecil Tipis" in r.json()["detail"], r.text
    assert "Rp 100.000" in r.json()["detail"] and await _kas_pe(db, d["id"]) == []
    assert (await db.petty_expenses.find_one({"id": d["id"]}))["status"] == "draf"
    assert not (await db.petty_expenses.find_one({"id": d["id"]})).get("saga_lock")
    d = await _draf_pe(klien, kasir["h"], account_id=kk3, amount=100_000)   # pas saldo → boleh (saldo 0)
    r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    # Setujui memeriksa saldo lagi: pengajuan di atas batas, saldo habis sebelum disetujui → tetap menunggu
    await db.bank_accounts.update_one({"id": kk3}, {"$set": {"opening_balance": 2_100_000}})
    d = await _draf_pe(klien, kasir["h"], account_id=kk3, amount=1_500_000)
    assert (await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])).json()["status"] == "menunggu_persetujuan"
    await db.bank_accounts.update_one({"id": kk3}, {"$set": {"opening_balance": 1_000_000}})
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "approve"]}, label="Penyetuju R1 G5C")
    h2 = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{PE}/{d['id']}/approve", headers=h2)
    assert r.status_code == 409 and "tetap menunggu" in r.json()["detail"] and "Saldo buku" in r.json()["detail"], r.text


async def test_R1_T1M2_usulan_isi_ulang_tidak_melebihi_dana_tetap(db, pt):
    from services import petty_float_service as pfs
    dt = "ba_g5cr1_dt"
    await db.bank_accounts.insert_one({"id": dt, "name": "Kas Kecil Minus", "account_type": "cash",
                                       "cash_type": "kas_kecil", "entity_id": pt["b"], "location_id": "",
                                       "is_active": True, "status": "active", "opening_balance": -200_000,
                                       "dana_tetap": 1_000_000})
    pos = await pfs.posisi(dt)
    assert pos["saldo_buku"] == -200_000 and pos["usulan_isi_ulang"] == 1_000_000, pos


# ── T1 M4 — realisasi kategori tidak menghitung pengeluaran yang jurnal kasnya gagal ─────────────────────────────────
async def test_R1_T1M4_realisasi_kategori_menunggu_jurnal_kas(klien, db, pt, kasir, paksa_jurnal_gagal):
    from services import budget_service as bs
    tahun = int(HARI[:4])
    sc = {"entity_id": pt["id"]}
    awal = sum((await bs._actual_by_category(sc, tahun)).get("transportasi", {}).values())
    d = await _draf_pe(klien, kasir["h"], category="transportasi", amount=12_345)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await klien.post(f"{PE}/{d['id']}/catat", headers=kasir["h"])
    assert r.status_code == 200 and r.json()["kas"]["gl_status"] == "failed", r.text
    assert sum((await bs._actual_by_category(sc, tahun)).get("transportasi", {}).values()) == awal
    kas = (await _kas_pe(db, d["id"]))[0]
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert sum((await bs._actual_by_category(sc, tahun)).get("transportasi", {}).values()) == awal + 12_345


# ── T2 M3 — batas per lokasi menunjuk tempat yang bisa mengubah lapisan lokasi ───────────────────────────────────────
async def test_R1_T2M3_batas_lokasi_menunjuk_panel_per_lokasi(klien, pt):
    import config_registry as registry
    k = registry.require("kontrol.pengeluaran_kas_kecil.batas_nominal")
    assert k["edit_at"]["view"] == "settings-dual-control" and "per lokasi" in k["edit_at"]["label"]
    assert "per lokasi" not in registry.require("kontrol.kas_keluar_manual.batas_nominal")["edit_at"]["label"]
    r = await klien.get("/api/kontrol/aturan", headers=pt["h"], params={"entity_id": pt["id"]})
    baris = {x["aksi"]: x for x in r.json()["rows"]}
    assert baris["pengeluaran_kas_kecil"]["batas_per_lokasi"] is True
    assert baris["kas_keluar_manual"]["batas_per_lokasi"] is False and baris["reimbursement"]["batas_per_lokasi"] is False


# ── T3 M3 — tanggal bayar klaim lewat tanggal buku WIB ───────────────────────────────────────────────────────────────
async def test_R1_T3M3_tanggal_bayar_dinormalisasi(klien, db, pt):
    cid = await _klaim_diajukan(klien, pt["h"], amount=30_000)
    assert (await klien.post(f"{RMB}/{cid}/approve", headers=pt["h"])).status_code == 200
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=pt["h"], json={"account_id": BANK, "tanggal": "30-11-2026"})
    assert r.status_code == 400 and "Tanggal bayar tidak dikenali" in r.json()["detail"], r.text
    assert await _hitung_jurnal(db, cid) == (1, 0, 0)
    # ISO ber-zona UTC 30 Nov 20.00 = 1 Des WIB → tanggal kas 1 Des (tanggal buku WIB, bukan teks klien apa adanya)
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=pt["h"],
                         json={"account_id": BANK, "tanggal": f"{HARI}T20:00:00+00:00"})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "reimbursement_claim", "ref_id": cid}, {"_id": 0})
    assert kas["txn_date"] == tanggal_buku(f"{HARI}T20:00:00+00:00")


# ── T4 — reimbursement lewat slip gaji ───────────────────────────────────────────────────────────────────────────────
PERIODE = "2026-12"


@pytest.fixture(scope="module")
async def slip(pt, db, akun, sesi, peran_tanpa_acuan):
    """PT slip gaji sendiri (komponen pendapatan berakun hutang reimburse) + karyawan HR yang bertaut akun pengaju."""
    from pembantu import pt_uji
    from services import hr_pay_components as comps
    eid = await pt_uji("G5CR1S")
    await comps.create_component(eid, {"code": "REIMBURSE", "name": "Reimbursement", "kind": "pendapatan",
                                       "calc": "masukan", "bucket": "other_earnings", "taxable": False,
                                       "account_code": "2-1650"}, {"name": "uji"})
    r_k = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Slip R1 G5C")
    r_f = await peran_tanpa_acuan({"reimbursement": ["view", "create", "approve", "pay", "void"],
                                   "payroll": ["approve"]}, label="Finance Slip R1 G5C")
    k = await akun(r_k, entitas=(eid,))
    f = await akun(r_f, entitas=(eid,))
    await db.hr_employees.insert_one({"id": "emp_g5cr1s", "code": "EMP-R1S", "name": k["name"], "entity_id": eid,
                                      "status": "active", "user_id": k["id"], "base_salary": 5_000_000})
    await db.bank_accounts.insert_one({"id": "ba_g5cr1s_bank", "name": "BCA Slip R1", "account_type": "bank",
                                       "cash_type": "kas_besar", "entity_id": eid, "is_active": True,
                                       "status": "active", "opening_balance": 5_000_000})
    return {"id": eid, "k": k, "hk": await sesi(k, entitas=eid), "hf": await sesi(f, entitas=eid),
            "h": {**pt["h"], "X-Entity-Id": eid}}


async def _klaim_slip(klien, slip, amount=60_000, **kw):
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr1-slip-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai slip",
                                          "amount": amount}], "cara_bayar": "slip_gaji", "periode_gaji": PERIODE,
                               **kw})
    assert r.status_code == 200, r.text
    c = r.json()
    r = await klien.post(f"{RMB}/{c['id']}/ajukan", headers=slip["hk"])
    assert r.status_code == 200, r.text
    return c["id"]


async def test_R1_T4M1_masukan_dibatalkan_hr_dikirim_ulang(klien, db, slip):
    """Probe T4 P1 peninjau: HR membatalkan masukan reimbursement → klaim macet (Setujui lagi tidak mengirim, Bayar 409).
    Kini Setujui lagi mengirim ulang (kunci sumber generasi berikutnya → masukan baru disahkan)."""
    cid = await _klaim_slip(klien, slip)
    c = (await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])).json()
    pid = c["hutang"]["pay_input_id"]
    r = await klien.post(f"/api/hr/payroll/inputs/{pid}/cancel", headers=slip["hf"], json={"reason": "dikira dobel HR"})
    assert r.status_code == 200, r.text
    j = (await klien.get(f"{RMB}/{cid}", headers=slip["hf"])).json()
    assert j["gaji"]["status"] == "cancelled" and j["hutang"]["status"] == "lewat_gaji"
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    j = r.json()
    assert r.status_code == 200 and j["hutang"]["status"] == "lewat_gaji", r.text
    assert j["hutang"]["pay_input_id"] != pid and j["gaji"]["status"] == "approved"
    baru = await db.hr_pay_inputs.find_one({"id": j["hutang"]["pay_input_id"]}, {"_id": 0})
    assert baru["source_key"] == f"reimbursement:{cid}#1" and baru["amount"] == 60_000
    assert await db.hr_pay_inputs.count_documents({"source_ref.id": cid, "status": {"$ne": "cancelled"}}) == 1


async def test_R1_T4M1_masukan_dibatalkan_hr_dibayar_finance(klien, db, slip):
    cid = await _klaim_slip(klien, slip, amount=70_000)
    c = (await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])).json()
    await klien.post(f"/api/hr/payroll/inputs/{c['hutang']['pay_input_id']}/cancel", headers=slip["hf"],
                     json={"reason": "dibayar tunai saja"})
    r = await klien.post(f"{RMB}/{cid}/bayar", headers=slip["hf"],
                         json={"account_id": "ba_g5cr1s_bank", "tanggal": HARI})
    j = r.json()
    assert r.status_code == 200 and j["hutang"]["status"] == "paid" and j["hutang"]["dialihkan_finance"] is True, r.text
    assert await db.cash_transactions.count_documents({"ref_type": "reimbursement_claim", "ref_id": cid}) == 1
    # masukan gaji yang masih hidup → Bayar Finance tetap 409 (uang tidak keluar dua kali)
    cid2 = await _klaim_slip(klien, slip, amount=20_000)
    assert (await klien.post(f"{RMB}/{cid2}/approve", headers=slip["hf"])).status_code == 200
    r = await klien.post(f"{RMB}/{cid2}/bayar", headers=slip["hf"],
                         json={"account_id": "ba_g5cr1s_bank", "tanggal": HARI})
    assert r.status_code == 409 and "slip gaji" in r.json()["detail"], r.text


async def test_R1_T4M2_anulir_pembalik_dulu_masukan_sesudahnya(klien, db, slip, monkeypatch):
    """Pembalik gagal → masukan gaji TIDAK dibatalkan (klaim utuh, bisa diulang). Pembalik berhasil → masukan dibatalkan."""
    from services import gl_service as gl
    cid = await _klaim_slip(klien, slip, amount=40_000)
    c = (await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])).json()
    pid = c["hutang"]["pay_input_id"]

    async def pembalik_gagal(*a, **kw):
        raise RuntimeError("akun beban dinonaktifkan")
    monkeypatch.setattr(gl, "reverse_document", pembalik_gagal)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    monkeypatch.undo()
    assert r.status_code == 409 and "Klaim tidak dianulir" in r.json()["detail"], r.text
    assert (await db.hr_pay_inputs.find_one({"id": pid}))["status"] == "approved"
    d = await db.reimbursement_claims.find_one({"id": cid})
    assert (d["status"], d["hutang"]["status"]) == ("disetujui", "lewat_gaji") and not d.get("saga_lock")
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir", r.text
    assert (await db.hr_pay_inputs.find_one({"id": pid}))["status"] == "cancelled"


async def test_R1_T4M2_masukan_terpakai_di_jendela_ditandai(klien, db, slip, monkeypatch):
    """Masukan terambil penggajian yang sudah diajukan TEPAT sesudah pembalik terbit → klaim tetap dianulir (jurnalnya
    sudah dibalik) dengan peringatan yang terlihat di rincian & jejak (HR mengeluarkan masukan itu dari penggajian)."""
    from services import gl_service as gl
    cid = await _klaim_slip(klien, slip, amount=45_000)
    c = (await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])).json()
    pid = c["hutang"]["pay_input_id"]
    await db.hr_payroll_runs.insert_one({"id": "run_g5cr1", "number": "UJI/PAY-R1", "entity_id": slip["id"],
                                         "period": PERIODE, "run_type": "regular", "status": "submitted"})
    asli = gl.reverse_document

    async def balik_lalu_terpakai(*a, **kw):
        hasil = await asli(*a, **kw)
        await db.hr_pay_inputs.update_one({"id": pid}, {"$set": {"status": "used", "used_run_id": "run_g5cr1",
                                                                 "used_run_number": "UJI/PAY-R1"}})
        return hasil
    monkeypatch.setattr(gl, "reverse_document", balik_lalu_terpakai)
    r = await klien.post(f"{RMB}/{cid}/anulir", headers=slip["hf"], json={"alasan": "klaim ganda slip"})
    monkeypatch.undo()
    j = r.json()
    assert r.status_code == 200 and j["status"] == "dianulir", r.text
    assert "UJI/PAY-R1" in j["anulir_gaji_peringatan"] and j["jejak"][-1]["aksi"] == "anulir"


@pytest.mark.parametrize("tanda", ["in_overtime_base", "prorate"])
async def test_R1_T4M3_komponen_dasar_lembur_atau_prorata_ditolak(db, tanda):
    """Komponen reimbursement yang ikut dasar upah lembur / potongan harian (prorata) → 409, seperti kena pajak/BPJS."""
    from pembantu import pt_uji
    from services import hr_pay_components as comps
    from services import reimbursement_service as rms
    eid = await pt_uji(f"G5CR1{'L' if tanda == 'in_overtime_base' else 'P'}")
    await comps.create_component(eid, {"code": "REIMB", "name": "Reimbursement", "kind": "pendapatan", "calc": "masukan",
                                       "bucket": "other_earnings", "taxable": False, "account_code": "2-1650",
                                       tanda: True}, {"name": "uji"})
    with pytest.raises(HTTPException) as exc:
        await rms.komponen_gaji(eid)
    assert exc.value.status_code == 409 and "REIMB" in exc.value.detail and "lembur" in exc.value.detail


async def test_R1_T4M4_karyawan_lewat_penugasan_pt_dan_status_keluar(klien, db, pt, slip, akun, sesi,
                                                                      peran_tanpa_acuan):
    """Karyawan yang tercatat di PT klaim lewat PENUGASAN (master di PT lain) diterima — sama dengan `enqueue_input`;
    karyawan berstatus keluar ditolak sebelum diajukan."""
    rid = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Tugas R1 G5C")
    u1 = await akun(rid, entitas=(slip["id"],))
    await db.hr_employees.insert_one({"id": "emp_g5cr1_tugas", "code": "EMP-R1T", "name": u1["name"],
                                      "entity_id": pt["b"], "status": "active", "user_id": u1["id"]})
    await db.hr_employee_assignments.insert_one({"id": "hasg_g5cr1", "employee_id": "emp_g5cr1_tugas",
                                                 "entity_id": slip["id"], "status": "approved"})
    h1 = await sesi(u1, entitas=slip["id"])
    cid = await _klaim_slip(klien, {**slip, "hk": h1})
    r = await klien.post(f"{RMB}/{cid}/approve", headers=slip["hf"])
    assert r.status_code == 200 and r.json()["hutang"]["status"] == "lewat_gaji", r.text
    inp = await db.hr_pay_inputs.find_one({"id": r.json()["hutang"]["pay_input_id"]}, {"_id": 0})
    assert inp["employee_id"] == "emp_g5cr1_tugas"
    # karyawan dipilih lewat form (jenis karyawan) juga boleh lewat penugasan
    r = await klien.post(RMB, headers={**slip["hk"], "Idempotency-Key": f"g5cr1-tugas-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai", "amount": 5_000}],
                               "cara_bayar": "finance", "karyawan": {"jenis": "karyawan", "id": "emp_g5cr1_tugas"}})
    assert r.status_code == 200 and r.json()["karyawan"]["id"] == "emp_g5cr1_tugas", r.text

    u2 = await akun(rid, entitas=(slip["id"],))
    await db.hr_employees.insert_one({"id": "emp_g5cr1_keluar", "code": "EMP-R1K", "name": u2["name"],
                                      "entity_id": slip["id"], "status": "resigned", "user_id": u2["id"]})
    h2 = await sesi(u2, entitas=slip["id"])
    r = await klien.post(RMB, headers={**h2, "Idempotency-Key": f"g5cr1-keluar-{next(_n)}"},
                         json={"lines": [{"tanggal": HARI, "category": "atk", "uraian": "Materai", "amount": 5_000}],
                               "cara_bayar": "slip_gaji", "periode_gaji": PERIODE})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{RMB}/{r.json()['id']}/ajukan", headers=h2)
    assert r.status_code == 400 and "tidak aktif" in r.json()["detail"], r.text


# ── T5 minor ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_R1_T5M3_baris_mutasi_tidak_ada_404(klien, pt):
    """Probe T5 P3 peninjau: baris mutasi yang tidak ada → dulu 500 (ValueError tak tertangkap)."""
    r = await klien.get(f"{BK}/mutasi/tidak_ada_r1", headers=pt["h"])
    assert r.status_code == 404 and "tidak ditemukan" in r.json()["detail"], r.text
    r = await klien.post(f"{BK}/mutasi/tidak_ada_r1", headers=pt["h"])
    assert r.status_code == 404, r.text


async def test_R1_T5M4_cetak_tidak_menjumlah_kas_batal(klien, db, pt):
    from services import pdf_resolvers as pr
    from services.pdf_resolvers import fmt_rp
    k1 = await _kas_manual(klien, pt["h"], 30_000)
    k2 = await _kas_manual(klien, pt["h"], 20_000)
    b = (await klien.post(BK, headers={**pt["h"], "Idempotency-Key": "g5cr1-cetak"},
                          json={"cash_ids": [k1["id"], k2["id"]]})).json()
    r = await klien.post(f"/api/cash-transactions/{k2['id']}/void", headers=pt["h"], json={"reason": "salah input kas"})
    assert r.status_code == 200, r.text
    out = await pr.resolve_cash_voucher(await db.cash_vouchers.find_one({"id": b["id"]}, {"_id": 0}), db)
    assert out["totals"][0] == {"label": "Total", "value": fmt_rp(30_000), "strong": True}
    assert out["totals"][1]["value"] == fmt_rp(20_000) and "batal" in out["totals"][1]["label"]
    assert out["_amount"] == 30_000 and "tiga puluh ribu" in out["terbilang"].lower()


async def test_R1_T5M5_nomor_bukti_memakai_tanggal_bukti(klien, db, pt):
    """Penomoran BKK diganti sisipan YYYYMM → bukti untuk kas bulan lalu bernomor bulan kas itu, bukan bulan ini."""
    from datetime import date, timedelta
    lalu = (date.fromisoformat(HARI).replace(day=1) - timedelta(days=1)).replace(day=15).isoformat()
    put = {"entity_id": "all", "width": 4, "reset": "bulanan", "reason": "uji G5-C R1 sisipan tanggal"}
    r = await klien.put("/api/doc-numbering/bkk", headers=pt["h"], json={**put, "prefix": "BKK-", "date_token": "YYYYMM"})
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/cash-transactions", headers={**pt["h"], "Idempotency-Key": f"g5cr1-k-{next(_n)}"},
                             json={"cash_type": "kas_kecil", "direction": "out", "amount": 9_000,
                                   "category": "operasional", "description": "kas bulan lalu", "account_id": KK,
                                   "txn_date": lalu})
        assert r.status_code == 200, r.text
        b = (await klien.post(BK, headers={**pt["h"], "Idempotency-Key": "g5cr1-tgl"},
                              json={"cash_ids": [r.json()["id"]]})).json()
        assert f"BKK-{lalu[:4]}{lalu[5:7]}-" in b["number"], b["number"]
    finally:
        await klien.put("/api/doc-numbering/bkk", headers=pt["h"], json={**put, "prefix": "BKK-", "date_token": "YYMM"})


async def test_R1_T5M8_upsert_bersamaan_membaca_pemenang(klien, db, pt, monkeypatch):
    """Dua klik bersamaan pada kas yang sama: upsert yang kalah (indeks unik `uq_id`) → DuplicateKeyError ditangkap,
    bukti pemenang dikembalikan (bukan 500)."""
    from pymongo.errors import DuplicateKeyError
    from services import cash_voucher_service as cvs
    k = await _kas_manual(klien, pt["h"], 14_000)
    kelas = type(db.cash_vouchers)
    asli = kelas.update_one
    sekali = {"n": 0}

    async def kalah_balapan(self, flt, upd, *a, **kw):
        if self.name == "cash_vouchers" and "$setOnInsert" in upd and not sekali["n"]:
            sekali["n"] = 1
            menang = {**upd["$setOnInsert"], "number": upd["$setOnInsert"]["number"] + "-menang"}
            await self.insert_one(menang)   # pemenang menyimpan lebih dulu
            raise DuplicateKeyError("E11000 duplicate key uq_id")
        return await asli(self, flt, upd, *a, **kw)
    monkeypatch.setattr(kelas, "update_one", kalah_balapan)
    b = await cvs.buat([k["id"]], {"id": "uji", "name": "Uji"}, [pt["id"]])
    monkeypatch.undo()
    assert b["number"].endswith("-menang") and b["status"] == "aktif"
    assert (await db.cash_transactions.find_one({"id": k["id"]}))["bukti_kas_number"] == b["number"]

