"""G5-B T2 (E7 + VB-4; keputusan E7, F5, M7 a, M25 a, O0-1) — dokumen Uang Muka Pemasok (UMP-): draf, ajukan, setujui,
tolak, batal; izin per jenis hutang; kontrol dua orang `kontrol.uang_muka_pemasok_langsung`; antrean Pusat Persetujuan.

Alur lewat API. Fixture disisipkan langsung (dicatat sebagai fixture): pemasok produk `sup_g5b2`, mitra makloon
`mk_g5b2`; pemasok non-produk dibuat lewat `/api/expense-vendors`.
"""
import pytest

from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.suppliers.insert_one({"id": "sup_g5b2", "code": "SUP-G5B2", "name": "Pabrik Benang G5B2",
                                   "entity_id": KSC, "status": "active"})
    await db.makloons.insert_one({"id": "mk_g5b2", "code": "MAK-G5B2", "name": "Tenun Mitra G5B2", "entity_id": KSC,
                                  "status": "active"})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Ruko G5B2"})).json()["id"]
    return {"vid": vid}


def _isi(pihak_id, amount=2 * JT, **kw):
    return {"pihak_jenis": kw.pop("pihak_jenis", "pemasok"), "pihak_id": pihak_id, "amount": amount,
            "alasan": kw.pop("alasan", "DP benang musim depan"), **kw}


async def _peran(peran_tanpa_acuan, akun, sesi, izin, label):
    return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))


async def test_G5B_T2_U1_buat_draf_pemasok_produk_dan_makloon(klien, kepala_admin, db, siap):
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=_isi("sup_g5b2"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "draft" and d["ledger"] == "usaha" and d["jenis"] == "uang_muka"
    assert d["entity_id"] == KSC and "UMP-" in d["number"] and d["vendor_kind"] == "produk"
    assert set(d["aksi"]) >= {"ubah", "ajukan", "batal"}
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin,
                         json=_isi("mk_g5b2", pihak_jenis="makloon", amount=JT))
    assert r.status_code == 200 and r.json()["ledger"] == "usaha" and r.json()["pihak_nama"] == "Tenun Mitra G5B2", r.text
    for salah, pesan in ((_isi("sup_g5b2", jenis="jaminan"), "Jaminan hanya untuk pemasok non-produk"),
                         (_isi("sup_g5b2", alasan="DP"), "Alasan uang muka wajib"),
                         (_isi("sup_g5b2", amount=0), "harus lebih dari 0"),
                         (_isi("tidak_ada"), "pemasok yang terdaftar")):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=salah)
        assert r.status_code == 400 and pesan in r.text, (salah, r.text)
    # "Semua PT" → ditolak (uang wajib satu PT)
    r = await klien.post("/api/supplier-prepayments", headers={**kepala_admin, "X-Entity-Id": "all"},
                         json=_isi("sup_g5b2"))
    assert r.status_code == 409, r.text


async def test_G5B_T2_U2_non_produk_hanya_di_pt_tagihan_biaya_aktif(klien, kepala_admin, db, siap):
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=_isi(siap["vid"], jenis="jaminan"))
    assert r.status_code == 409 and "tagihan biaya" in r.text, r.text
    assert await db.supplier_prepayments.count_documents({"pihak_id": siap["vid"]}) == 0
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T2")
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=_isi(siap["vid"], jenis="jaminan"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["ledger"], d["jenis"], d["vendor_kind"]) == ("biaya", "jaminan", "non_produk")


async def test_G5B_T2_U3_ajukan_setujui_dua_orang(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    izin = {"supplier_prepayment": ["view", "create", "approve", "reject"]}
    h1 = await _peran(peran_tanpa_acuan, akun, sesi, izin, "UMP Pembuat G5B2")
    d = (await klien.post("/api/supplier-prepayments", headers=h1, json=_isi("sup_g5b2"))).json()
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/submit", headers=h1)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "submitted" and j["kontrol_potret"]["dua_orang"] is True   # bawaan 2 orang
    assert j["kontrol_potret"]["aksi"] == "uang_muka_pemasok_langsung"
    # ubah saat diajukan → 409
    r = await klien.patch(f"/api/supplier-prepayments/{d['id']}", headers=h1, json=_isi("sup_g5b2", amount=3 * JT))
    assert r.status_code == 409, r.text
    # pengaju menyetujui sendiri → 403 (ada pemegang izin lain di PT: Admin)
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/approve", headers=h1)
    assert r.status_code == 403, r.text
    # orang lain (Admin) → disetujui
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/approve", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    # Admin membuat & menyetujui sendiri → lolos lewat izin putus sendiri (M7 a: bukan daftar selalu-dua-orang)
    d2 = (await klien.post("/api/supplier-prepayments", headers=kepala_admin, json=_isi("sup_g5b2"))).json()
    await klien.post(f"/api/supplier-prepayments/{d2['id']}/submit", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{d2['id']}/approve", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    # G5-B putaran 1 (butir 3; ruling pemimpin) — jumlah orang 1: Ajukan TETAP menunggu; pemegang izin `approve`
    # boleh menyetujui ajuannya sendiri lewat pintu Setujui (Aturan Persetujuan tetap berlaku).
    await resolver.set_value("kontrol.uang_muka_pemasok_langsung.min_orang", "1", scope_type="entity", scope_id=KSC,
                             reason="uji G5-B T2")
    try:
        d3 = (await klien.post("/api/supplier-prepayments", headers=h1, json=_isi("sup_g5b2"))).json()
        r = await klien.post(f"/api/supplier-prepayments/{d3['id']}/submit", headers=h1)
        assert r.status_code == 200 and r.json()["status"] == "submitted", r.text
        assert r.json()["kontrol_potret"]["dua_orang"] is False and not r.json().get("approved_by_id")
        r = await klien.post(f"/api/supplier-prepayments/{d3['id']}/approve", headers=h1)
        assert r.status_code == 200 and r.json()["status"] == "approved", r.text
        assert r.json()["approved_by_id"] == r.json()["submitted_by_id"]
    finally:
        await resolver.clear_layer("kontrol.uang_muka_pemasok_langsung.min_orang", scope_type="entity", scope_id=KSC,
                                   reason="uji G5-B T2 selesai")


async def test_G5B_T2_U3b_satu_orang_tanpa_izin_setujui_tetap_menunggu(klien, kepala_admin, akun, sesi,
                                                                       peran_tanpa_acuan, db, siap):
    """G5-B putaran 1 (butir 3; probe P5 tinjauan) — jumlah orang 1 dan pengaju hanya memegang `create`: Ajukan tidak
    pernah menyetujui (dulu Rp 500 jt langsung `approved`); Setujui oleh dirinya → 403 (tanpa izin approve)."""
    h = await _peran(peran_tanpa_acuan, akun, sesi, {"supplier_prepayment": ["view", "create"]}, "UMP Buat Saja G5B2")
    await resolver.set_value("kontrol.uang_muka_pemasok_langsung.min_orang", "1", scope_type="entity", scope_id=KSC,
                             reason="uji G5-B putaran 1")
    try:
        d = (await klien.post("/api/supplier-prepayments", headers=h, json=_isi("sup_g5b2", amount=500 * JT))).json()
        r = await klien.post(f"/api/supplier-prepayments/{d['id']}/submit", headers=h)
        assert r.status_code == 200 and r.json()["status"] == "submitted", r.text
        r = await klien.post(f"/api/supplier-prepayments/{d['id']}/approve", headers=h)
        assert r.status_code == 403, r.text
        assert (await db.supplier_prepayments.find_one({"id": d["id"]}))["status"] == "submitted"
    finally:
        await resolver.clear_layer("kontrol.uang_muka_pemasok_langsung.min_orang", scope_type="entity", scope_id=KSC,
                                   reason="uji G5-B putaran 1 selesai")


async def test_G5B_T2_U4_tolak_ubah_ajukan_batal(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    izin = {"supplier_prepayment": ["view", "create"]}
    h1 = await _peran(peran_tanpa_acuan, akun, sesi, izin, "UMP Pembuat 2 G5B2")
    d = (await klien.post("/api/supplier-prepayments", headers=h1, json=_isi("sup_g5b2"))).json()
    await klien.post(f"/api/supplier-prepayments/{d['id']}/submit", headers=h1)
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/reject", headers=kepala_admin, json={"notes": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/reject", headers=kepala_admin,
                         json={"notes": "nominal kebesaran"})
    assert r.status_code == 200 and r.json()["status"] == "rejected" and "kontrol_potret" not in r.json(), r.text
    r = await klien.patch(f"/api/supplier-prepayments/{d['id']}", headers=h1, json=_isi("sup_g5b2", amount=1_500_000))
    assert r.status_code == 200 and r.json()["amount"] == 1_500_000, r.text
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/submit", headers=h1)
    assert r.status_code == 200 and r.json()["status"] == "submitted", r.text
    # sedang diklaim (mis. diproses pintu lain) → batal & ubah ditolak tanpa tulisan
    await db.supplier_prepayments.update_one({"id": d["id"]}, {"$set": {"saga_lock": {"token": "uji", "by": "uji"}}})
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/cancel", headers=h1, json={"notes": "tidak jadi beli"})
    assert r.status_code == 409, r.text
    await db.supplier_prepayments.update_one({"id": d["id"]}, {"$unset": {"saga_lock": ""}})
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/cancel", headers=h1, json={"notes": "tidak jadi beli"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    r = await klien.post(f"/api/supplier-prepayments/{d['id']}/submit", headers=h1)
    assert r.status_code == 409, r.text


async def test_G5B_T2_U5_izin_per_jenis_hutang(klien, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                               peran_manajer_kosong, db, siap):
    h_produk = await _peran(peran_tanpa_acuan, akun, sesi, {"supplier_prepayment": ["view", "create"]}, "UMP Produk")
    h_biaya = await _peran(peran_tanpa_acuan, akun, sesi, {"expense_bill": ["view", "create"]}, "UMP Biaya")
    r = await klien.post("/api/supplier-prepayments", headers=h_produk, json=_isi(siap["vid"]))
    assert r.status_code == 403 and "pemasok non-produk" in r.text and "expense_bill" not in r.text, r.text
    r = await klien.post("/api/supplier-prepayments", headers=h_biaya, json=_isi("sup_g5b2"))
    assert r.status_code == 403 and "pemasok produk" in r.text, r.text
    r = await klien.post("/api/supplier-prepayments", headers=h_biaya, json=_isi(siap["vid"]))
    assert r.status_code == 200 and r.json()["ledger"] == "biaya", r.text
    biaya_id = r.json()["id"]
    # daftar: hanya jenis hutang yang boleh dilihat
    r = await klien.get("/api/supplier-prepayments", headers=h_produk)
    assert r.status_code == 200 and r.json()["items"] and {x["ledger"] for x in r.json()["items"]} == {"usaha"}
    r = await klien.get(f"/api/supplier-prepayments/{biaya_id}", headers=h_produk)
    assert r.status_code == 403, r.text
    h_kosong = await sesi(await akun(await peran_manajer_kosong()))
    for cara, jalur in (("get", "/api/supplier-prepayments"), ("post", "/api/supplier-prepayments")):
        r = await getattr(klien, cara)(jalur, headers=h_kosong, **({"json": _isi("sup_g5b2")} if cara == "post" else {}))
        assert r.status_code == 403, (jalur, r.text)


async def test_G5B_T2_U6_antrean_pusat_persetujuan_dan_registri(klien, kepala_admin, db, siap):
    from approval_kinds import APPROVAL_KINDS
    from nominal_registry import JALUR, PAPAN_SETUJU
    from services import approval_backlog_service as abs_
    import re
    assert APPROVAL_KINDS["supplier_prepayment"]["queue_key"] == "supplier_prepayment"
    assert APPROVAL_KINDS["supplier_prepayment.biaya"]["permissions"] == ("expense_bill.approve",)
    assert PAPAN_SETUJU["supplier_prepayment"] == ("hutang",)
    assert next(j for pola, j in JALUR if re.match(pola, "/api/supplier-prepayments/ump_x")) == "uang_muka_pemasok"
    n = await db.supplier_prepayments.count_documents({"status": "submitted", "entity_id": KSC})
    hasil = await abs_.backlog(KSC)
    baris = next(x for x in hasil["all_items"] if x["key"] == "supplier_prepayment")
    assert baris["count"] == n


async def test_G5B_T2_U7_penjaga_antrean_dan_pengaturan():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for berkas in ("verify_config_convention.py", "verify_config_text.py"):
        out = subprocess.run([sys.executable, str(root / "scripts/guardrails" / berkas)], capture_output=True, text=True)
        assert out.returncode == 0, berkas + out.stdout[-3000:] + out.stderr[-2000:]
