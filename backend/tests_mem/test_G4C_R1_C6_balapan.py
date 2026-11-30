"""G4-C putaran perbaikan 1 — C6-1 (Critical) + M6-1/M6-2/M6-3/M6-5: keputusan kontrol dua orang TERIKAT isi tagihan.

Diangkat dari probe peninjau P1 & P6 (`probe-c2`). Pola: monkeypatch titik await di tengah ajukan/setujui, lalu draf diubah
lewat jalur `ebs.ubah` asli. Perpindahan status (dan posting) memakai SATU tulisan bersyarat berversi (`updated_at` bacaan):
isi yang berubah di sela → 409, tidak ada jurnal, tidak ada potret/kolom setuju basi.
Hitungan tangan: P1 draf Rp 777.000 (≤ batas Rp 1.000.000) diubah jadi Rp 5.000.000 → tidak boleh terposting;
P6 Rp 1.500.000 disetujui orang kedua, di sela ditolak + diubah jadi Rp 50.000.000 → tidak boleh terposting.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]
BESAR = [{"description": "Sewa gedung setahun", "expense_account_code": "6-4100", "amount": 5000000}]
SEJUTA_SETENGAH = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 1500000}]


@pytest.fixture(scope="module", autouse=True)
def _unggahan(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("g4c_r1_c6"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa R1"})).json()["id"]
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update", "approve", "reject"]}, label="Staf R1")
    ua, ub, uc = await akun(rid), await akun(rid), await akun(rid)
    return {"vid": vid, "a": await sesi(ua), "b": await sesi(ub), "c": await sesi(uc), "ub": ub}


async def _draf(klien, h, vid, lines, inv, ppn=0):
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": vid, "supplier_invoice_no": inv, "bill_date": now_iso()[:10], "lines": lines,
        "tax_mode": "ppn" if ppn else "non_ppn", "ppn_amount": ppn})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _isi(vid, inv, lines):
    return {"vendor_id": vid, "supplier_invoice_no": inv, "bill_date": now_iso()[:10], "lines": lines,
            "tax_mode": "non_ppn", "ppn_amount": 0}


async def test_G4C_R1_C6_P1_ajukan_balapan_ubah_ditolak(klien, db, siap, monkeypatch):
    from services import dual_control as dc
    from services import expense_bill_service as ebs
    bid = await _draf(klien, siap["a"], siap["vid"], BARIS, "INV-R1-P1", ppn=77000)
    asli = dc.potret_keputusan

    async def potret_lalu_ubah(*a, **k):
        hasil = await asli(*a, **k)
        await ebs.ubah(await ebs.ambil(bid), _isi(siap["vid"], "INV-R1-P1", BESAR), siap["ub"])
        return hasil
    monkeypatch.setattr(dc, "potret_keputusan", potret_lalu_ubah)
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=siap["a"])
    assert r.status_code == 409 and "berubah" in r.text, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["grand_total"]) == ("draft", 5000000)
    assert "kontrol_potret" not in b and not b.get("submitted_by_id")        # M6-1 — tanpa potret/pengaju basi
    assert await jumlah("journal_entries", {"source_type": "vendor_bill", "source_id": bid}) == 0
    # diajukan ulang dengan isi baru → dinilai ulang: di atas batas → orang kedua
    monkeypatch.setattr(dc, "potret_keputusan", asli)
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=siap["a"])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert r.json()["kontrol_potret"]["nominal"] == 5000000 and r.json()["kontrol_potret"]["dua_orang"] is True


async def test_G4C_R1_C6_P6_setujui_balapan_tolak_ubah_ditolak(klien, db, siap, monkeypatch):
    from services import book_date
    from services import expense_bill_service as ebs
    bid = await _draf(klien, siap["a"], siap["vid"], SEJUTA_SETENGAH, "INV-R1-P6")
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=siap["a"])
    assert r.json()["status"] == "pending_approval", r.text
    asli = book_date.periksa_periode_dokumen_409
    sudah = {"x": False}

    async def periode_lalu_tolak_ubah(*a, **k):
        if not sudah["x"]:
            sudah["x"] = True
            await ebs.tolak(await ebs.ambil(bid), "nominal salah, perbaiki", siap["ub"])
            await ebs.ubah(await ebs.ambil(bid), _isi(siap["vid"], "INV-R1-P6", [
                {"description": "Sewa", "expense_account_code": "6-4100", "amount": 50000000}]), siap["ub"])
        return await asli(*a, **k)
    monkeypatch.setattr(book_date, "periksa_periode_dokumen_409", periode_lalu_tolak_ubah)
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=siap["c"])
    assert r.status_code == 409 and "berubah" in r.text, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["grand_total"]) == ("draft", 50000000)
    assert not b.get("approved_by_id") and b.get("approval_status") == "rejected"   # M6-2 — tanpa kolom setuju basi
    assert await jumlah("journal_entries", {"source_type": "vendor_bill", "source_id": bid}) == 0


async def test_G4C_R1_M6_3_pengunggah_lampiran_bukan_pemutus(klien, siap):
    bid = await _draf(klien, siap["a"], siap["vid"], SEJUTA_SETENGAH, "INV-R1-M63")
    r = await klien.post(f"/api/expense-bills/{bid}/attachments", headers=siap["b"],
                         files={"file": ("faktur.pdf", b"%PDF-1.4 uji", "application/pdf")})
    assert r.status_code == 200, r.text
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=siap["a"])).json()["status"] == "pending_approval"
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=siap["b"])   # B mengganti bukti = pengubah draf
    assert r.status_code == 403, r.text
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=siap["c"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    assert r.json()["approved_by_id"] and r.json()["approval_status"] == "approved"


async def test_G4C_R1_M6_5_putus_sendiri_tercatat(klien, kepala_admin, db, siap):
    bid = await _draf(klien, kepala_admin, siap["vid"], SEJUTA_SETENGAH, "INV-R1-M65")
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)).json()["status"] == \
        "pending_approval"
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=kepala_admin)   # izin putus sendiri (M7 a)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    jejak = await db.approval_matrix_log.find_one({"stage": "tagihan_biaya", "doc_id": bid}, {"_id": 0})
    assert jejak and "sendiri" in jejak.get("note", ""), jejak
