"""PLB-T9 — verifikasi toko: foto depan toko + lokasi, keputusan Admin Sales (izin `customer.verify`), pengunci pesanan
opsional (`pelanggan.verifikasi_sebelum_order`), antrean `customer_verification`. Lingkungan B (database tiruan).

Data: PT ent_ksc dengan sales S1 (pemegang) dan S2 (bukan pemegang), SV = peran kustom pemegang `customer.verify` tanpa izin
putus sendiri, admin bawaan. Tiap tes membuat toko sendiri.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
JPG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + bytes(range(64))
PESAN_FOTO = "Ambil foto depan toko dan izinkan lokasi HP dulu."


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin, peran_tanpa_acuan):
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    rid = await peran_tanpa_acuan({"customer": ["view", "update", "verify"]}, label="Verifikator Uji PLB9")
    sv = await akun(rid, entitas=(KSC,))
    biasa = await peran_tanpa_acuan({"customer": ["view", "update"]}, label="Tanpa Verify PLB9")
    tv = await akun(biasa, entitas=(KSC,))
    return {"s1": s1, "s2": s2, "sv": sv, "tv": tv, "adm": kepala_admin, "h1": await sesi(s1), "h2": await sesi(s2),
            "hv": await sesi(sv), "ht": await sesi(tv)}


async def _kirim(klien, h, cid, *, lat="-6.9", lng="107.6", acc="12.5", isi=JPG, nama="depan.jpg", tipe="image/jpeg",
                 tanpa_file=False):
    data = {"captured_at": "2026-12-13T08:00:00+07:00"}
    if lat != "":
        data.update({"lat": lat, "lng": lng, "accuracy_m": acc})
    return await klien.post(f"/api/customers/{cid}/verification", headers=h, data=data,
                            files=None if tanpa_file else {"file": (nama, isi, tipe)})


async def _putus(klien, h, cid, hasil, note="foto sesuai toko"):
    return await klien.post(f"/api/customers/{cid}/verification/decide", headers=h, json={"hasil": hasil, "note": note})


async def _nyalakan(klien, h, kunci, nilai, *, dari=""):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": kunci, "value": nilai, "scope_type": "entity", "scope_id": KSC, "reason": "uji PLB9",
        "effective_from": dari}]})
    assert r.status_code == 200, r.text


async def _bersihkan(db, kunci):
    """Hapus baris pengaturan uji (nilai bertanggal masa depan tidak bisa dicabut lewat `clear`: ia berlaku sejak hari ini)."""
    await db.config_values.delete_many({"key": kunci, "scope_type": "entity", "scope_id": KSC})


# ═══ U1 — kirim ════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U1_kirim(klien, db, uji):
    from services import storage_service as st
    cus = await pelanggan(db, nama="Toko Kirim U1 PLB9", sales_id=uji["s1"]["id"])
    r = await _kirim(klien, uji["h1"], cus["id"])
    assert r.status_code == 200, r.text
    # Review akhir M6 — jawaban POST = bentuk metadata GET (tanpa jalur berkas / id pengambil).
    j = r.json()
    assert set(j) == {"status", "lat", "lng", "accuracy_m", "captured_at", "captured_by_name", "submitted_at",
                      "decided_by_name", "decided_at", "note", "has_photo", "pengambil_adalah_anda"}, j
    assert "path" not in str(j) and j["has_photo"] is True and j["pengambil_adalah_anda"] is True
    assert j["status"] == "menunggu" and j["lat"] == -6.9 and j["lng"] == 107.6 and j["accuracy_m"] == 12.5
    v = (await db.customers.find_one({"id": cus["id"]}, {"_id": 0, "verification": 1}))["verification"]
    assert v["status"] == "menunggu" and v["lat"] == -6.9 and v["lng"] == 107.6 and v["accuracy_m"] == 12.5
    assert v["captured_by_id"] == uji["s1"]["id"] and v["captured_by_name"] == uji["s1"]["name"]
    assert v["captured_at"] == "2026-12-13T08:00:00+07:00" and v["submitted_at"]
    assert v["photo"]["id"].startswith("cvp_") and v["photo"]["content_type"] == "image/jpeg"
    assert v["photo"]["size"] == len(JPG) and v["photo"]["path"].startswith("kn7/customer-verification/")
    data, ct = await st.get_object(v["photo"]["path"])
    assert data == JPG and ct == "image/jpeg"
    # Hitungan tangan: admin memegang customer.verify → tepat 1 notifikasi untuknya; pengirim (sales) tidak menerima.
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    notes = await db.notifications.find({"type": "customer_verification_request", "recipient_user": adm["id"],
                                         "title": "Verifikasi toko: Toko Kirim U1 PLB9"}, {"_id": 0}).to_list(None)
    assert len(notes) == 1
    assert not await db.notifications.find_one({"type": "customer_verification_request",
                                                "recipient_user": uji["s1"]["id"]})
    # Sudah terverifikasi → tidak bisa kirim ulang; PDF ditolak (hanya gambar).
    pdf = await pelanggan(db, nama="Toko Pdf U1 PLB9", sales_id=uji["s1"]["id"])
    r = await _kirim(klien, uji["h1"], pdf["id"], isi=b"%PDF-1.4 x", nama="a.pdf", tipe="application/pdf")
    assert r.status_code == 400, r.text
    assert not (await db.customers.find_one({"id": pdf["id"]})).get("verification")
    ok = await pelanggan(db, nama="Toko Sudah U1 PLB9", sales_id=uji["s1"]["id"], verification={"status": "terverifikasi"})
    r = await _kirim(klien, uji["h1"], ok["id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SUDAH_TERVERIFIKASI", r.text
    assert r.json()["detail"]["message"] == "Toko ini sudah terverifikasi."


# ═══ U2 — wajib foto + lokasi ══════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U2_wajib_foto_lokasi(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Wajib U2 PLB9", sales_id=uji["s1"]["id"])
    await _nyalakan(klien, uji["adm"], "pelanggan.wajib_foto_lokasi", True)
    try:
        r = await _kirim(klien, uji["h1"], cus["id"], lat="")
        assert r.status_code == 400 and r.json()["detail"]["code"] == "FOTO_LOKASI_WAJIB", r.text
        assert r.json()["detail"]["message"] == PESAN_FOTO
        assert not (await db.customers.find_one({"id": cus["id"]})).get("verification")
        assert (await _kirim(klien, uji["h1"], cus["id"])).status_code == 200
    finally:
        r = await klien.post("/api/config/values/clear", headers=uji["adm"], json={
            "key": "pelanggan.wajib_foto_lokasi", "scope_type": "entity", "scope_id": KSC, "reason": "pulihkan uji PLB9"})
        assert r.status_code == 200, r.text
    lain = await pelanggan(db, nama="Toko Tak Wajib U2 PLB9", sales_id=uji["s1"]["id"])
    r = await _kirim(klien, uji["h1"], lain["id"], lat="")
    assert r.status_code == 200, r.text
    assert r.json()["lat"] is None and r.json()["status"] == "menunggu"


# ═══ U3 — pelaku beda ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U3_pelaku_beda(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Beda U3 PLB9", sales_id=uji["sv"]["id"])
    assert (await _kirim(klien, uji["hv"], cus["id"])).status_code == 200
    r = await _putus(klien, uji["hv"], cus["id"], "terverifikasi")
    assert r.status_code == 403, r.text   # pengambil foto tidak memutus fotonya sendiri (dual control)
    assert (await db.customers.find_one({"id": cus["id"]}))["verification"]["status"] == "menunggu"
    r = await _putus(klien, uji["adm"], cus["id"], "terverifikasi")
    assert r.status_code == 200, r.text
    v = r.json()   # metadata (review akhir M6)
    assert v["status"] == "terverifikasi" and v["decided_by_name"] and v["decided_at"] and v["note"] == "foto sesuai toko"
    assert "path" not in str(v) and v["has_photo"] is True
    # Pengambil foto diberi tahu; audit tercatat.
    assert await db.notifications.find_one({"type": "customer_verification_decided", "recipient_user": uji["sv"]["id"]})
    assert await db.audit_logs.find_one({"action": "customer_verification_terverifikasi", "entity_id": cus["id"]})
    # Sudah diputus → tidak menunggu lagi.
    r = await _putus(klien, uji["adm"], cus["id"], "terverifikasi")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "VERIFIKASI_TIDAK_MENUNGGU", r.text
    assert r.json()["detail"]["message"] == "Verifikasi toko ini tidak sedang menunggu keputusan."
    # Kirim ulang sesudah ditolak mengosongkan isian keputusan lama.
    dit = await pelanggan(db, nama="Toko Ulang U3 PLB9", sales_id=uji["s1"]["id"])
    assert (await _kirim(klien, uji["h1"], dit["id"])).status_code == 200
    assert (await _putus(klien, uji["adm"], dit["id"], "ditolak", "foto buram sekali")).status_code == 200
    assert (await _kirim(klien, uji["h1"], dit["id"])).status_code == 200
    v = (await db.customers.find_one({"id": dit["id"]}, {"_id": 0, "verification": 1}))["verification"]
    assert v["status"] == "menunggu" and not v.get("decided_by_id") and not v.get("note") and not v.get("decided_at")


# ═══ U4 — tolak butuh alasan ═══════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U4_tolak_alasan(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Tolak U4 PLB9", sales_id=uji["s1"]["id"])
    assert (await _kirim(klien, uji["h1"], cus["id"])).status_code == 200
    r = await _putus(klien, uji["adm"], cus["id"], "ditolak", "x")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    assert (await db.customers.find_one({"id": cus["id"]}))["verification"]["status"] == "menunggu"
    r = await _putus(klien, uji["adm"], cus["id"], "ditolak", "foto bukan depan toko")
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text


# ═══ U5 — pengunci pesanan (Review Focus 5) ════════════════════════════════════════════════════════════════════════
async def test_PLB9_U5_verifikasi_sebelum_order(klien, db, uji):
    from services.customer_order_guard import periksa_pelanggan_pesanan as periksa
    s1 = uji["s1"]
    await _nyalakan(klien, uji["adm"], "pelanggan.verifikasi_sebelum_order", True, dari="2026-12-15")
    try:
        lama = await pelanggan(db, nama="Toko Lama U5 PLB9", sales_id=s1["id"], created_at="2026-12-10")
        baru = await pelanggan(db, nama="Toko Baru U5 PLB9", sales_id=s1["id"], created_at="2026-12-16")
        await periksa(lama, s1, KSC)   # didaftarkan sebelum tanggal berlaku (10 < 15) → tidak terkunci
        with pytest.raises(HTTPException) as e:
            await periksa(baru, s1, KSC)   # didaftarkan 16 ≥ 15 dan belum terverifikasi → 409
        assert e.value.status_code == 409 and e.value.detail["code"] == "TOKO_BELUM_TERVERIFIKASI"
        assert e.value.detail["message"] == ("Toko Toko Baru U5 PLB9 belum terverifikasi. Kirim foto depan toko dan "
                                             "lokasinya, lalu tunggu persetujuan Admin Sales.")
        await periksa(baru, s1, KSC, pengganti_retur=True)   # pesanan lanjutan lolos
        await periksa({**baru, "shared_walk_in": True}, s1, KSC)   # walk-in tidak pernah dikunci
        await periksa({**baru, "verification": {"status": "terverifikasi"}}, s1, KSC)
        # Lewat HTTP: pemutus (admin) memverifikasi → pesanan lolos; menunggu/ditolak tetap terkunci.
        assert (await _kirim(klien, uji["h1"], baru["id"])).status_code == 200
        menunggu = await db.customers.find_one({"id": baru["id"]}, {"_id": 0})
        with pytest.raises(HTTPException):
            await periksa(menunggu, s1, KSC)
        assert (await _putus(klien, uji["adm"], baru["id"], "terverifikasi")).status_code == 200
        await periksa(await db.customers.find_one({"id": baru["id"]}, {"_id": 0}), s1, KSC)
    finally:
        await _bersihkan(db, "pelanggan.verifikasi_sebelum_order")
    # Pengaturan dibersihkan (mati) → toko baru yang belum terverifikasi lolos.
    mati = await pelanggan(db, nama="Toko Mati U5 PLB9", sales_id=s1["id"], created_at="2026-12-16")
    await periksa(mati, s1, KSC)


# ═══ U6 — izin ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U6_izin(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Izin U6 PLB9", sales_id=uji["s1"]["id"])
    assert (await _kirim(klien, uji["h1"], cus["id"])).status_code == 200
    r = await _putus(klien, uji["ht"], cus["id"], "terverifikasi")   # customer.update tanpa customer.verify
    assert r.status_code == 403, r.text
    r = await _putus(klien, uji["h1"], cus["id"], "terverifikasi")   # sales pemegang tanpa customer.verify
    assert r.status_code == 403, r.text
    assert (await db.customers.find_one({"id": cus["id"]}))["verification"]["status"] == "menunggu"
    # Bawaan: Admin dan Manajer memegang customer.verify (setiap peran pemegang sales_force.assign).
    from permissions_config import DEFAULT_PERMISSIONS
    for peran in ("admin", "manager", "sales_admin"):   # spec §6.7: "Admin Sales / manajer"
        assert "verify" in DEFAULT_PERMISSIONS[peran]["customer"], peran
    for peran in ("admin", "manager"):
        assert "assign" in DEFAULT_PERMISSIONS[peran]["sales_force"], peran
    assert "assign" not in DEFAULT_PERMISSIONS["sales_admin"].get("sales_force", [])
    assert "verify" not in DEFAULT_PERMISSIONS["sales"]["customer"]


# ═══ U7 — akses foto ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U7_foto_akses(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Foto U7 PLB9", sales_id=uji["s1"]["id"])
    assert (await _kirim(klien, uji["h1"], cus["id"])).status_code == 200
    url = f"/api/customers/{cus['id']}/verification/photo"
    r = await klien.get(url, headers=uji["h1"])   # pemegang
    assert r.status_code == 200 and r.content == JPG and r.headers["content-type"] == "image/jpeg", r.text
    r = await klien.get(url, headers=uji["adm"])   # customer.verify + PT
    assert r.status_code == 200 and r.content == JPG
    r = await klien.get(url, headers=uji["h2"])   # sales lain: tanpa customer.verify
    assert r.status_code == 403, r.text
    # Toko yang belum punya foto → 404.
    kosong = await pelanggan(db, nama="Toko Kosong U7 PLB9", sales_id=uji["s1"]["id"])
    r = await klien.get(f"/api/customers/{kosong['id']}/verification/photo", headers=uji["h1"])
    assert r.status_code == 404, r.text


async def test_PLB9_U7_metadata_tanpa_path(klien, db, uji):
    """PLB-T10 — `GET .../verification`: pemegang 200, tanpa `photo.path` (jalur berkas); sales lain 403."""
    cus = await pelanggan(db, nama="Toko Metadata U7 PLB9", sales_id=uji["s1"]["id"])
    assert (await _kirim(klien, uji["h1"], cus["id"])).status_code == 200
    url = f"/api/customers/{cus['id']}/verification"
    r = await klien.get(url, headers=uji["h1"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "menunggu" and j["has_photo"] is True and j["lat"] == -6.9 and j["lng"] == 107.6, j
    assert "photo" not in j and "path" not in str(j) and "captured_by_id" not in j, j
    assert j["pengambil_adalah_anda"] is True, j   # pemegang = pengirim foto
    r2 = await klien.get(url, headers=uji["hv"])   # verifikator lain (customer.verify)
    assert r2.status_code == 200 and r2.json()["pengambil_adalah_anda"] is False, r2.text
    assert (await klien.get(url, headers=uji["h2"])).status_code == 403


# ═══ U8 — antrean ══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB9_U8_antrean(klien, db, uji, akun, sesi):
    from services import approval_backlog_service as abl
    from services import work_desk_service as wds
    cus = await pelanggan(db, nama="Toko Antre U8 PLB9", sales_id=uji["s1"]["id"], ent="ent_kanda")
    # Hanya ent_kanda dihitung: toko ini satu-satunya yang `menunggu` di sana (tes lain memakai ent_ksc).
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"verification": {
        "status": "menunggu", "submitted_at": "2026-12-12T01:00:00+00:00", "captured_by_name": "Sales Uji"}}})
    papan = await abl.queue_detail("customer_verification", "ent_kanda", limit=200)
    assert papan["count"] == 1 and len(papan["rows"]) == 1, papan   # hitungan tangan: satu toko menunggu di PT Kanda
    assert papan["rows"][0]["id"] == cus["id"] and papan["rows"][0]["title"] == "Toko Antre U8 PLB9"
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    desk = await wds.sales_admin_desk(adm, {"entity_id": "ent_kanda"}, ["ent_kanda"])
    q = next(x for x in desk["queues"] if x["id"] == "verifikasi_toko")
    assert len(q["rows"]) == 1 and q["rows"][0]["action_kind"] == "verify_decide"
    assert q["rows"][0]["ref_id"] == cus["id"] and q["rows"][0]["entity_id"] == "ent_kanda"
    # Admin Sales bawaan melihat antrean ini di mejanya (butuh order.confirm + customer.view + customer.verify).
    sa = await akun("sales_admin", entitas=(KSC,))
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(sa))
    assert r.status_code == 200, r.text
    assert "verifikasi_toko" in [x["id"] for x in r.json()["queues"]]
    assert "toko_tanpa_belanja" not in [x["id"] for x in r.json()["queues"]]   # tetap butuh sales_force.assign
    from approval_kinds import APPROVAL_KINDS
    assert APPROVAL_KINDS["customer_verification"]["permissions"] == ("customer.verify",)
    # Pembangun baris desk tidak membocorkan foto/lokasi; sesudah diputus antrean kosong.
    assert not {"photo", "lat", "lng", "verification"} & set(q["rows"][0])
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"verification.status": "terverifikasi"}})
    papan = await abl.queue_detail("customer_verification", "ent_kanda", limit=200)
    assert papan["count"] == 0


# ═══ U9 — perbaikan putaran 1 (M3, M4, M1, M6) ═════════════════════════════════════════════════════════════════════
async def test_PLB9_U9_toko_tanpa_tanggal_tidak_terkunci(klien, db, uji):
    from services.customer_order_guard import periksa_pelanggan_pesanan as periksa
    s1 = uji["s1"]
    await _nyalakan(klien, uji["adm"], "pelanggan.verifikasi_sebelum_order", True, dari="2026-01-01")
    try:
        lama = await pelanggan(db, nama="Toko Tanpa Tanggal U9 PLB9", sales_id=s1["id"])
        await db.customers.update_one({"id": lama["id"]}, {"$unset": {"created_at": ""}})
        c = await db.customers.find_one({"id": lama["id"]}, {"_id": 0})
        assert "created_at" not in c
        await periksa(c, s1, KSC)   # tanpa tanggal daftar → tidak terkunci walau pengaturan menyala
        await periksa({**c, "created_at": "bukan tanggal"}, s1, KSC)   # tak terbaca → tidak terkunci
        baru = await pelanggan(db, nama="Toko Bertanggal U9 PLB9", sales_id=s1["id"], created_at="2026-12-16")
        with pytest.raises(HTTPException) as e:
            await periksa(baru, s1, KSC)   # pembanding: toko bertanggal tetap terkunci
        assert e.value.detail["code"] == "TOKO_BELUM_TERVERIFIKASI"
    finally:
        await _bersihkan(db, "pelanggan.verifikasi_sebelum_order")


async def test_PLB9_U9_lokasi_divalidasi(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Lokasi U9 PLB9", sales_id=uji["s1"]["id"])
    pesan = "Lokasi dari HP tidak terbaca dengan benar. Coba ambil lokasi lagi."
    for lat, lng, acc in (("nan", "107.6", "5"), ("-6.9", "inf", "5"), ("91", "107.6", "5"), ("-6.9", "181", "5"),
                          ("-6.9", "107.6", "-1"), ("abc", "107.6", "5")):
        r = await _kirim(klien, uji["h1"], cus["id"], lat=lat, lng=lng, acc=acc)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "LOKASI_TIDAK_SAH", (lat, lng, acc, r.text)
        assert r.json()["detail"]["message"] == pesan
    assert not (await db.customers.find_one({"id": cus["id"]})).get("verification")   # tidak ada tulisan
    import os
    from services import storage_service as st
    folder = st.STORAGE_DIR / "kn7" / "customer-verification"
    sebelum = set(os.listdir(folder)) if folder.exists() else set()
    await _kirim(klien, uji["h1"], cus["id"], lat="nan")
    assert (set(os.listdir(folder)) if folder.exists() else set()) == sebelum   # tidak ada objek foto baru
    r = await _kirim(klien, uji["h1"], cus["id"], lat="90", lng="-180", acc="0")   # batas sah
    assert r.status_code == 200, r.text


async def test_PLB9_U9_foto_wajib_ada(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Tanpa Foto U9 PLB9", sales_id=uji["s1"]["id"])
    for kw in ({"tanpa_file": True}, {"isi": b""}):   # tidak ada berkas · berkas 0 byte (pengaturan wajib lokasi mati)
        r = await _kirim(klien, uji["h1"], cus["id"], **kw)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "FOTO_LOKASI_WAJIB", (kw, r.text)
        assert r.json()["detail"]["message"] == PESAN_FOTO
    assert not (await db.customers.find_one({"id": cus["id"]})).get("verification")


async def test_PLB9_U9_ekstensi_dari_tipe(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Ekstensi U9 PLB9", sales_id=uji["s1"]["id"])
    r = await _kirim(klien, uji["h1"], cus["id"], nama="x.y/../z", tipe="image/jpeg")
    assert r.status_code == 200, r.text
    path = (await db.customers.find_one({"id": cus["id"]}, {"_id": 0, "verification": 1}))["verification"]["photo"]["path"]
    assert path.startswith("kn7/customer-verification/") and path.endswith(".jpg") and path.count("/") == 2, path


# ═══ Review akhir I4 — pengunci = menyala saat toko didaftarkan DAN hari ini ═════════════════════════════════════════
async def test_PLB9_U10_mati_melepas_kunci(klien, db, uji, monkeypatch):
    """Menyala sejak 15 Des, mati sejak 10 Jan. Toko 16 Des: terkunci pada 9 Jan (menyala saat daftar dan hari itu), lepas
    pada 10 Jan (mati hari itu). Toko 14 Des: tidak pernah terkunci (mati saat daftar). Walk-in dan pesanan lanjutan
    tidak berubah. `pembantu_plg` membaca `created_at` tanggal saja sebagai pukul 10.00 WIB."""
    from services import customer_verification as cv
    from services.customer_order_guard import periksa_pelanggan_pesanan as periksa
    s1 = uji["s1"]
    await _nyalakan(klien, uji["adm"], "pelanggan.verifikasi_sebelum_order", True, dari="2026-12-15")
    await _nyalakan(klien, uji["adm"], "pelanggan.verifikasi_sebelum_order", False, dari="2027-01-10")
    try:
        baru = await pelanggan(db, nama="Toko Enam Belas U10 PLB9", sales_id=s1["id"], created_at="2026-12-16")
        lama = await pelanggan(db, nama="Toko Empat Belas U10 PLB9", sales_id=s1["id"], created_at="2026-12-14")
        assert await cv.wajib_terverifikasi(baru, "2027-01-09") is True
        assert await cv.wajib_terverifikasi(baru, "2027-01-10") is False
        assert await cv.wajib_terverifikasi(lama, "2027-01-09") is False
        assert await cv.wajib_terverifikasi(lama, "2026-12-20") is False
        assert await cv.wajib_terverifikasi({**baru, "shared_walk_in": True}, "2027-01-09") is False
        # Saat daftar = detik itu: toko yang didaftarkan 15 Des 06.00 WIB terkunci (berlaku sejak 15 Des 00.00 WIB),
        # yang didaftarkan 14 Des 23.00 WIB tidak.
        assert await cv.wajib_terverifikasi({**baru, "created_at": "2026-12-14T23:00:00+00:00"}, "2027-01-09") is True
        assert await cv.wajib_terverifikasi({**baru, "created_at": "2026-12-14T16:00:00+00:00"}, "2027-01-09") is False
        # Lewat penjaga pesanan dengan "hari ini" disuntik (penjaga memanggil tanpa `hari_ini` = jam sungguhan, jadi uji
        # tidak boleh bergantung pada tanggal jalan): 9 Jan → toko 16 Des terkunci, pesanan lanjutan & walk-in lolos,
        # toko 14 Des lolos; 10 Jan → pengaturan mati, toko 16 Des lolos.
        asli = cv.wajib_terverifikasi
        for hari, terkunci in (("2027-01-09", True), ("2027-01-10", False)):
            monkeypatch.setattr(cv, "wajib_terverifikasi", lambda c, hari_ini=None, _h=hari: asli(c, hari_ini or _h))
            if terkunci:
                with pytest.raises(HTTPException) as e:
                    await periksa(baru, s1, KSC)
                assert e.value.detail["code"] == "TOKO_BELUM_TERVERIFIKASI"
            else:
                await periksa(baru, s1, KSC)
            await periksa(baru, s1, KSC, pengganti_retur=True)
            await periksa({**baru, "shared_walk_in": True}, s1, KSC)
            await periksa(lama, s1, KSC)
    finally:
        await _bersihkan(db, "pelanggan.verifikasi_sebelum_order")


# ═══ Review akhir M5 — antrean verifikasi tanpa toko digabung / nonaktif ════════════════════════════════════════════
async def test_PLB9_U11_antrean_tanpa_toko_mati(db, uji):
    from services import approval_backlog_service as abl
    from services import work_desk_service as wds
    menunggu = {"status": "menunggu", "submitted_at": "2026-12-12T02:00:00+00:00", "captured_by_name": "Sales Uji",
                "photo": {"id": "cvp_u11", "path": "kn7/customer-verification/rahasia.jpg"}, "lat": -6.9}
    ids = {}
    for status in ("active", "merged", "inactive"):
        c = await pelanggan(db, nama=f"Toko {status} U11 PLB9", sales_id=uji["s1"]["id"], ent="ent_mrt",
                            status=status, verification=menunggu)
        ids[status] = c["id"]
    # Hitungan tangan: tiga toko `menunggu` di ent_mrt, hanya yang aktif dihitung → 1.
    papan = await abl.queue_detail("customer_verification", "ent_mrt", limit=200)
    assert papan["count"] == 1 and [r["id"] for r in papan["rows"]] == [ids["active"]], papan
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    desk = await wds.sales_admin_desk(adm, {"entity_id": "ent_mrt"}, ["ent_mrt"])
    q = next(x for x in desk["queues"] if x["id"] == "verifikasi_toko")
    assert [r["ref_id"] for r in q["rows"]] == [ids["active"]]
    b = q["rows"][0]
    assert b["subtitle"] == "Foto dari Sales Uji" and b["has_location"] is True
    assert "rahasia" not in str(q["rows"])
