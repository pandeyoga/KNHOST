"""G4-B T2 (keputusan pemilik D3, 29 Nov: "Larang satu orang melapor bayar sekaligus menerima laporannya sendiri? Ya";
dibaca bersama M7 a — Lapor Bayar termasuk paket "longgar" — dan O0-1 — ≥ 2 pemegang izin terima di PT → wajib orang
kedua; hanya 1 → boleh sendiri, tercatat).

Wujudnya aksi kontrol dua orang `lapor_bayar` (`kontrol_aksi.py`; pintu satu `services/dual_control.py`):
* bawaan `kontrol.lapor_bayar.min_orang` = "2" (keputusan pemilik; menyimpang dari bawaan satu orang `02_STANDAR.md`
  §2.3 karena D3 memutuskan larangan), bisa diatur per PT; `batas_nominal` bawaan 0;
* TIDAK di daftar selalu-dua-orang (M7 a): izin `putus_sendiri.lapor_bayar` (bawaan Admin) dan satu-satunya pemegang
  `payment_report.decide` di PT boleh menerima laporannya sendiri — tercatat di jejak persetujuan;
* potret keputusan disimpan laporan saat dibuat (`kontrol_potret`); mengubah pengaturan sesudahnya tidak menggeser laporan
  yang sudah menunggu;
* yang dijaga: Terima (juga "Terima + kelebihan jadi titipan"). Tolak tidak (tanpa uang; keputusan pelaksana).

Persiapan (pola `test_G4B_T1_kelebihan_titipan.py`): pesanan CBD Rp 1.000.000 tertahan bayar di `ent_ksc`. Seed memuat
beberapa pemegang `payment_report.decide` aktif di `ent_ksc` (Admin, Manajer, Finance) → pelapor Finance punya rekan.
"Satu-satunya pemegang" dibuat dengan menonaktifkan sementara pemegang lain (FIXTURE, pola G2-C1 T2).

    python -m pytest backend/tests_mem/test_G4B_T2_empat_mata.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import pytest

from services import config_resolver as resolver
from test_G4B_T1_kelebihan_titipan import KSC, PDF, _id, _isi, _kwitansi, _laporan, _pesan, _rekening

pytestmark = pytest.mark.anyio
KUNCI = "kontrol.lapor_bayar.min_orang"
PESAN = ("Terima lapor bayar harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. "
         "Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang.")


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g4b_t2"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    A = await _rekening(klien, kepala_admin, name="BCA Penerimaan G4B2", account_number="424-555-6662",
                        show_on_documents=True)
    cus, adr, prd = _id("cus"), _id("adr"), _id("prd")
    await db.customers.insert_one({"id": cus, "name": "Toko G4B-2", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 42", "recipient_name": "Bu Uji",
                                                  "phone": "081200000042"}]})
    await db.products.insert_one({"id": prd, "sku": "G4B2-KAIN", "name": "Kain G4B-2", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_g4b1", "name": "Gudang G4B-2", "entity_id": KSC, "city": "Bandung"})
    sales, sa = await akun("sales"), await akun("sales_admin")
    fin, fin2 = await akun("finance"), await akun("finance")
    return {"h": kepala_admin, "A": A, "cus": cus, "adr": adr, "prd": prd, "sales": sales, "fin": fin, "fin2": fin2,
            "h_sa": await sesi(sa), "h_fin": await sesi(fin), "h_fin2": await sesi(fin2)}


async def _lapor(klien, siap, oid: str, amount: float = 1_000_000, *, h, konfirmasi: bool = False) -> dict:
    isi = _isi(siap, amount, **({"lebih_sisa_dikonfirmasi": True} if konfirmasi else {}))
    r = await klien.post(f"/api/sales-orders/{oid}/payment-reports", headers=h, json=isi)
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=h,
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


async def _terima(klien, lid: str, h, *, titipan: bool = False):
    return await klien.post(f"/api/payment-reports/{lid}/terima", headers=h,
                            json={"kelebihan_titipan": True} if titipan else None)


async def _atur(nilai: str, ent: str = KSC) -> None:
    await resolver.set_value(KUNCI, nilai, scope_type="entity", scope_id=ent, reason="uji G4-B T2", actor="uji")


async def _cabut(ent: str = KSC) -> None:
    await resolver.clear_layer(KUNCI, scope_type="entity", scope_id=ent, actor="uji", reason="uji G4-B T2")


@asynccontextmanager
async def sendirian(db, kecuali_id):
    """FIXTURE — akun aktif lain pemegang izin memutus `lapor_bayar` dinonaktifkan sementara, lalu dipulihkan."""
    from config_catalog_kontrol import izin_putus
    from dependencies import permission_matrix
    m = await permission_matrix()
    roles = [r for r, p in m.items() if any(a in ((p or {}).get(res) or []) for res, a in izin_putus("lapor_bayar"))]
    rows = await db.users.find({"role": {"$in": roles}, "status": "active", "id": {"$ne": kecuali_id}},
                               {"_id": 0, "id": 1}).to_list(5000)
    ids = [x["id"] for x in rows]
    await db.users.update_many({"id": {"$in": ids}}, {"$set": {"status": "nonaktif_uji"}})
    try:
        yield ids
    finally:
        await db.users.update_many({"id": {"$in": ids}}, {"$set": {"status": "active"}})


# ── U1/U2 — pelapor Finance tidak menerima laporannya sendiri; Finance lain boleh ───────────────────────────────────
async def test_G4B_T2_U1_pelapor_tidak_menerima_sendiri_rekan_boleh(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], h=siap["h_fin"])
    lap = await _laporan(db, rep["id"])
    assert (lap["kontrol_potret"]["aksi"], lap["kontrol_potret"]["dua_orang"], lap["kontrol_potret"]["sebab"]) == (
        "lapor_bayar", True, "jumlah_orang"), lap["kontrol_potret"]
    r = await _terima(klien, rep["id"], siap["h_fin"])
    assert r.status_code == 403 and r.json()["detail"] == PESAN, r.text
    lap = await _laporan(db, rep["id"])
    assert lap["status"] == "menunggu" and "claim" not in lap and await _kwitansi(db, rep["id"]) == []
    r = await _terima(klien, rep["id"], siap["h_fin2"])
    assert r.status_code == 200 and r.json()["report"]["status"] == "diterima", r.text


# ── U3 — Admin (izin putus sendiri bawaan, M7 a) boleh menerima laporannya sendiri, tercatat ────────────────────────
async def test_G4B_T2_U3_admin_putus_sendiri_tercatat(klien, db, siap):
    from services.dual_control import OUTCOME_IZIN
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], h=siap["h"])
    r = await _terima(klien, rep["id"], siap["h"])
    assert r.status_code == 200, r.text
    log = await db.approval_matrix_log.find_one({"doc_id": rep["id"]}, {"_id": 0})
    assert log and (log["outcome"], log["reasons"], log["stage"]) == (OUTCOME_IZIN, ["izin_putus_sendiri"],
                                                                       "lapor_bayar"), log


# ── U4 — satu-satunya pemegang `payment_report.decide` di PT boleh menerima sendiri, tercatat (O0-1) ───────────────
async def test_G4B_T2_U4_satu_satunya_pemegang_boleh_sendiri(klien, db, siap):
    from services.dual_control import OUTCOME_SATU
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], h=siap["h_fin"])
    async with sendirian(db, siap["fin"]["id"]):
        r = await _terima(klien, rep["id"], siap["h_fin"])
    assert r.status_code == 200, r.text
    log = await db.approval_matrix_log.find_one({"doc_id": rep["id"]}, {"_id": 0})
    assert log and (log["outcome"], log["reasons"]) == (OUTCOME_SATU, ["satu_pemegang"]), log


# ── U5 — PT diatur satu orang → pelapor boleh menerima; PT lain tetap dua orang ──────────────────────────────────────
async def test_G4B_T2_U5_pengaturan_per_pt(klien, db, siap):
    from services.dual_control import butuh_orang_kedua
    await _atur("1")
    try:
        so = await _pesan(klien, db, siap)
        rep = await _lapor(klien, siap, so["id"], h=siap["h_fin"])
        assert (await _laporan(db, rep["id"]))["kontrol_potret"]["dua_orang"] is False
        r = await _terima(klien, rep["id"], siap["h_fin"])
        assert r.status_code == 200, r.text
        assert await butuh_orang_kedua("lapor_bayar", "ent_kanda", 1_000_000) is True
    finally:
        await _cabut()


# ── U6 — potret: aturan diubah SESUDAH laporan dibuat tidak menggeser laporan itu ───────────────────────────────────
async def test_G4B_T2_U6_potret_saat_dibuat(klien, db, siap):
    so = await _pesan(klien, db, siap)
    dua = await _lapor(klien, siap, so["id"], 600_000, h=siap["h_fin"])     # dibuat saat bawaan "2"
    await _atur("1")
    try:
        r = await _terima(klien, dua["id"], siap["h_fin"])
        assert r.status_code == 403 and r.json()["detail"] == PESAN, r.text
        satu = await _lapor(klien, siap, so["id"], 400_000, h=siap["h_fin"])   # dibuat saat "1"
    finally:
        await _cabut()
    r = await _terima(klien, satu["id"], siap["h_fin"])                       # aturan kembali "2" — potret "1" berlaku
    assert r.status_code == 200, r.text


# ── U7 — daftar laporan membawa penilaian Terima untuk pemutus (tombol mati beralasan) ──────────────────────────────
async def test_G4B_T2_U7_daftar_membawa_penilaian_terima(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], h=siap["h_fin"])
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert baris["terima_kontrol"] == {"ditolak": True, "pesan": PESAN}, baris
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin2"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert baris["terima_kontrol"] == {"ditolak": False, "pesan": ""}, baris
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_sa"])
    assert "terima_kontrol" not in next(x for x in r.json()["items"] if x["id"] == rep["id"])   # bukan pemutus


# ── U8 — Tolak laporan sendiri tetap boleh (tanpa uang) ─────────────────────────────────────────────────────────────
async def test_G4B_T2_U8_tolak_laporan_sendiri_boleh(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], h=siap["h_fin"])
    r = await klien.post(f"/api/payment-reports/{rep['id']}/tolak", headers=siap["h_fin"],
                         json={"reason": "Salah pesanan, lapor ulang"})
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text


# ── U9 — katalog: bawaan dua orang, bukan "selalu dua orang", izin putus sendiri bawaan Admin ───────────────────────
def test_G4B_T2_U9_katalog_aksi_lapor_bayar():
    import config_registry as registry
    from config_catalog_kontrol import AKSI_BY_ID, K_ADMIN_TETAP, izin_putus
    from permissions_config import DEFAULT_PERMISSIONS
    a = AKSI_BY_ID["lapor_bayar"]
    assert (a["label"], a["kelompok"], a["awal"], a["punya_nominal"]) == ("Terima lapor bayar", "B", "2", True)
    assert "services/payment_report_service.py:terima" in a["titik"]
    assert izin_putus("lapor_bayar") == (("payment_report", "decide"),)
    e = registry.require(KUNCI)
    assert (e["default"], e["scopes"], e["permission"]) == ("2", ["global", "entity"], ["settings", "manage"])
    assert {"permission", "scopes", "bertanggal"} <= set(registry.eksplisit(KUNCI))
    b = registry.require("kontrol.lapor_bayar.batas_nominal")
    assert (b["default"], b["unit"]) == (0, "Rp") and {"bertanggal"} <= set(registry.eksplisit(b["key"]))
    assert "lapor_bayar" not in registry.require(K_ADMIN_TETAP)["default"]   # M7 a — longgar
    assert "lapor_bayar" in DEFAULT_PERMISSIONS["admin"]["putus_sendiri"]
    assert not [r for r, m in DEFAULT_PERMISSIONS.items() if r != "admin" and "lapor_bayar" in (m.get("putus_sendiri") or [])]


# ── U10 — "Terima + kelebihan jadi titipan" juga dijaga empat mata ───────────────────────────────────────────────────
async def test_G4B_T2_U10_terima_titipan_juga_dijaga(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], 1_200_000, h=siap["h_fin"], konfirmasi=True)
    r = await _terima(klien, rep["id"], siap["h_fin"], titipan=True)
    assert r.status_code == 403 and r.json()["detail"] == PESAN, r.text
    r = await _terima(klien, rep["id"], siap["h_fin2"], titipan=True)
    assert r.status_code == 200 and r.json()["lebih_bayar_titipan"] == 200_000, r.text


# ── U11 — peran kustom Tanpa Acuan berizin terima menerima laporan orang lain; laporannya sendiri ditolak ────────────
async def test_G4B_T2_U11_peran_tanpa_acuan(klien, db, siap, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view"], "payment_report": ["create", "decide"],
                                   "nominal": ["harga_jual"]}, label=f"Kasir Lapor {uuid.uuid4().hex[:4]}")
    h = await sesi(await akun(rid))
    so = await _pesan(klien, db, siap)
    milik_sa = await _lapor(klien, siap, so["id"], 600_000, h=siap["h_sa"])
    sendiri = await _lapor(klien, siap, so["id"], 400_000, h=h)
    r = await _terima(klien, sendiri["id"], h)
    assert r.status_code == 403 and r.json()["detail"] == PESAN, r.text
    r = await _terima(klien, milik_sa["id"], h)
    assert r.status_code == 200, r.text
