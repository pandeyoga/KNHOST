"""PLB-T8 — permintaan pegang toko lepas (`customer_claims`), antrean Pusat Persetujuan `customer_claim`, antrean meja
Admin Sales `permintaan_pegang`. Lingkungan B (database tiruan; indeks unik sebagian tidak ditegakkan di sini, jadi
`PERMINTAAN_PEGANG_ADA` dijaga juga oleh pemeriksaan baca sebelum sisip).

Data: PT ent_ksc dengan sales S1, S2, admin; PT ent_kanda dengan sales SK. Tiap tes membuat toko lepas sendiri.
"""
from __future__ import annotations

import pytest

from pembantu_plg import pelanggan, riwayat

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin):
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    sk = await akun("sales", entitas=(KANDA,))
    return {"s1": s1, "s2": s2, "sk": sk, "adm": kepala_admin, "h1": await sesi(s1), "h2": await sesi(s2),
            "hk": await sesi(sk, entitas=KANDA)}


async def _lepas(db, nama, ent=KSC):
    return await pelanggan(db, nama=nama, ent=ent)


async def _ajukan(klien, h, cid, reason="ingin melayani toko ini"):
    return await klien.post(f"/api/customers/{cid}/claim-requests", headers=h, json={"reason": reason})


async def _putus(klien, h, rid, aksi, reason="keputusan admin uji"):
    return await klien.post(f"/api/customer-claims/{rid}/decide", headers=h, json={"aksi": aksi, "reason": reason})


async def _req(db, cid):
    return await db.customer_claim_requests.find({"customer_id": cid}, {"_id": 0}).to_list(None)


# ═══ U1 — ajukan ═══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U1_ajukan(klien, db, uji):
    cus = await _lepas(db, "Toko Lepas U1 PLB8")
    r = await _ajukan(klien, uji["h1"], cus["id"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "diajukan" and j["requested_by_id"] == uji["s1"]["id"] and j["entity_id"] == KSC
    assert j["customer_name"] == "Toko Lepas U1 PLB8" and j["reason"] == "ingin melayani toko ini"
    assert j["id"].startswith("ccr_")
    # Hitungan tangan: satu permintaan baru = satu baris; admin memegang sales_force.assign → minimal 1 notifikasi.
    assert len(await _req(db, cus["id"])) == 1
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    notes = await db.notifications.find({"type": "customer_claim_request", "recipient_user": adm["id"],
                                         "ref": {"$regex": j["id"]}}, {"_id": 0}).to_list(None)
    assert len(notes) == 1
    assert notes[0]["title"] == "Permintaan pegang toko: Toko Lepas U1 PLB8"
    assert notes[0]["body"] == f"{uji['s1']['name']} ingin memegang Toko Lepas U1 PLB8. Alasan: ingin melayani toko ini"
    # Pemilih menandai baris lepas dengan permintaannya.
    from services import customer_picker as pk
    baris = next(b for b in (await pk.cari_toko(uji["s2"], [KSC], q="Toko Lepas U1 PLB8"))["items"] if b["id"] == cus["id"])
    assert baris["relasi"] == "lepas"
    assert baris["permintaan_pegang"] == {"id": j["id"], "requested_by_id": uji["s1"]["id"],
                                          "requested_by_name": uji["s1"]["name"], "milik_anda": False}
    punya = next(b for b in (await pk.cari_toko(uji["s1"], [KSC], q="Toko Lepas U1 PLB8"))["items"] if b["id"] == cus["id"])
    assert punya["permintaan_pegang"]["milik_anda"] is True
    kosong = await _lepas(db, "Toko Lepas Kosong U1 PLB8")
    baris = next(b for b in (await pk.cari_toko(uji["s2"], [KSC], q="Toko Lepas Kosong U1 PLB8"))["items"]
                 if b["id"] == kosong["id"])
    assert baris["permintaan_pegang"] is None


# ═══ U2 — satu terbuka ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U2_satu_terbuka(klien, db, uji):
    cus = await _lepas(db, "Toko Lepas U2 PLB8")
    assert (await _ajukan(klien, uji["h1"], cus["id"])).status_code == 200
    r = await _ajukan(klien, uji["h2"], cus["id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PERMINTAAN_PEGANG_ADA", r.text
    assert r.json()["detail"]["message"] == (f"Toko ini sudah diajukan pegang oleh {uji['s1']['name']}. "
                                             "Tunggu keputusan Admin Sales/manajer.")
    assert len(await _req(db, cus["id"])) == 1


# ═══ U3 — syarat ═══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U3_syarat(klien, db, uji):
    dipegang = await pelanggan(db, nama="Toko Dipegang U3 PLB8", sales_id=uji["s2"]["id"])
    r = await _ajukan(klien, uji["h1"], dipegang["id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "TOKO_SUDAH_DIPEGANG", r.text
    assert r.json()["detail"]["message"] == (f"Toko Toko Dipegang U3 PLB8 sudah dipegang {uji['s2']['name']}. "
                                             "Permintaan pegang ditutup.")
    lepas = await _lepas(db, "Toko Lepas U3 PLB8")
    # Sales PT Kanda bukan daftar sales KSC → ditolak di akses PT (403) bila lewat HTTP; lewat layanan = SALES_BUKAN_DAFTAR.
    from fastapi import HTTPException
    from services import customer_claims as klaim
    with pytest.raises(HTTPException) as e:
        await klaim.ajukan(lepas["id"], "ingin melayani toko ini", uji["sk"])
    assert e.value.status_code == 400 and e.value.detail["code"] == "SALES_BUKAN_DAFTAR"
    # Admin bukan sales sah di PT → SALES_BUKAN_DAFTAR lewat HTTP.
    r = await _ajukan(klien, uji["adm"], lepas["id"])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "SALES_BUKAN_DAFTAR", r.text
    r = await _ajukan(klien, uji["h1"], lepas["id"], reason="ok")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    assert await _req(db, lepas["id"]) == []


# ═══ U4 — setujui ══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U4_setujui(klien, db, uji):
    from services import customer_picker as pk
    s1 = uji["s1"]
    cus = await _lepas(db, "Toko Lepas U4 PLB8")
    rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
    r = await _putus(klien, uji["adm"], rid, "setujui")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "disetujui" and r.json()["decision_reason"] == "keputusan admin uji"
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == s1["id"] and c["assigned_sales_name"] == s1["name"]
    # Hitungan tangan: belum ada riwayat → `isi_awal` (pemegang kosong) + `ambil` = 2 baris; ref = id permintaan.
    rows = await riwayat(db, cus["id"])
    assert [(b["kind"], b["sales_id"]) for b in rows][-1] == ("ambil", s1["id"])
    assert rows[-1]["ref"] == rid
    note = await db.notifications.find_one({"type": "customer_claim_decided", "recipient_user": s1["id"]}, {"_id": 0})
    assert note["title"] == "Permintaan pegang Toko Lepas U4 PLB8 disetujui"
    assert note["body"] == "Permintaan pegang Toko Lepas U4 PLB8 disetujui: keputusan admin uji"
    baris = next(b for b in (await pk.cari_toko(s1, [KSC], q="Toko Lepas U4 PLB8"))["items"] if b["id"] == cus["id"])
    assert baris["relasi"] == "milik" and baris["bisa_pilih"] is True
    # Diputus dua kali → 409 KASUS_SUDAH_DIPUTUS (R-P2) dengan nama pemutus.
    r2 = await _putus(klien, uji["adm"], rid, "tolak")
    assert r2.status_code == 409 and r2.json()["detail"]["code"] == "KASUS_SUDAH_DIPUTUS", r2.text
    assert r2.json()["detail"]["message"] == f"Kasus ini sudah diputus oleh {r.json()['decided_by_name']}. Muat ulang daftar."


# ═══ U5 — toko sudah dipegang (Review Focus 4) ═════════════════════════════════════════════════════════════════════
async def test_PLB8_U5_sudah_dipegang(klien, db, uji):
    s1, s2 = uji["s1"], uji["s2"]
    cus = await _lepas(db, "Toko Lepas U5 PLB8")
    rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
    pindah = await klien.post(f"/api/customers/{cus['id']}/reassign", headers=uji["adm"],
                              json={"assigned_sales_id": s2["id"], "reason": "diberi pemegang lewat meja"})
    assert pindah.status_code == 200, pindah.text
    r = await _putus(klien, uji["adm"], rid, "setujui")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "TOKO_SUDAH_DIPEGANG", r.text
    pesan = f"Toko Toko Lepas U5 PLB8 sudah dipegang {s2['name']}. Permintaan pegang ditutup."
    assert r.json()["detail"]["message"] == pesan
    (req,) = await _req(db, cus["id"])
    assert req["status"] == "dibatalkan" and req["decision_reason"] == pesan
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == s2["id"] and s1["id"] not in [m["sales_id"] for m in c["sales_team"]]
    assert "ambil" not in [b["kind"] for b in await riwayat(db, cus["id"])]
    # Balapan di pintu: pemegang muncul SESUDAH pemeriksaan baca → pintu 409 GANTI_BERSAING diperlakukan sama.
    from services import customer_claims as klaim
    from services import customer_ownership as own
    cus2 = await _lepas(db, "Toko Lepas U5b PLB8")
    rid2 = (await _ajukan(klien, uji["h1"], cus2["id"])).json()["id"]
    asli = own.pindah_pengelola

    async def _bersaing(customer_id, **kw):
        await db.customers.update_one({"id": customer_id}, {"$set": {"assigned_sales_id": s2["id"],
                                                                      "assigned_sales_name": s2["name"]}})
        return await asli(customer_id, **kw)
    own.pindah_pengelola = _bersaing
    try:
        with pytest.raises(Exception) as e:
            await klaim.putuskan(rid2, aksi="setujui", reason="keputusan admin uji", actor={"id": "adm", "name": "Adm"})
    finally:
        own.pindah_pengelola = asli
    assert e.value.status_code == 409 and e.value.detail["code"] == "TOKO_SUDAH_DIPEGANG"
    assert (await _req(db, cus2["id"]))[0]["status"] == "dibatalkan"


# ═══ U6 — tolak, batal ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U6_tolak_batal(klien, db, uji):
    cus = await _lepas(db, "Toko Lepas U6 PLB8")
    rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
    r = await _putus(klien, uji["adm"], rid, "tolak", reason="")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    assert (await _req(db, cus["id"]))[0]["status"] == "diajukan"
    r = await klien.post(f"/api/customer-claims/{rid}/cancel", headers=uji["h2"])
    assert r.status_code == 403, r.text
    r = await klien.post(f"/api/customer-claims/{rid}/cancel", headers=uji["h1"])
    assert r.status_code == 200 and r.json()["status"] == "dibatalkan", r.text
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["assigned_sales_id"] == ""
    # Sesudah dibatalkan, sales lain boleh mengajukan (tidak ada lagi permintaan terbuka).
    r = await _ajukan(klien, uji["h2"], cus["id"])
    assert r.status_code == 200, r.text
    # Tolak: toko tetap lepas, pengaju diberi tahu.
    r = await _putus(klien, uji["adm"], r.json()["id"], "tolak", reason="sudah ada rencana pembagian")
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["assigned_sales_id"] == ""
    note = await db.notifications.find_one({"type": "customer_claim_decided", "recipient_user": uji["s2"]["id"]},
                                           {"_id": 0})
    assert note["body"] == "Permintaan pegang Toko Lepas U6 PLB8 ditolak: sudah ada rencana pembagian"
    # Sales tidak boleh memutus; daftar `mine=1` hanya miliknya.
    assert (await _putus(klien, uji["h1"], rid, "setujui")).status_code == 403
    mine = await klien.get("/api/customer-claims?mine=1", headers=uji["h1"])
    assert mine.status_code == 200 and {i["requested_by_id"] for i in mine.json()["items"]} == {uji["s1"]["id"]}
    assert (await klien.get("/api/customer-claims", headers=uji["h1"])).status_code == 403
    semua = await klien.get("/api/customer-claims?status=diajukan", headers=uji["adm"])
    assert semua.status_code == 200 and set(semua.json()) == {"items", "total", "page", "page_size", "has_more"}


# ═══ U7 — antrean ══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB8_U7_antrean(klien, db, uji):
    from services import approval_backlog_service as abl
    from services import work_desk_service as wds
    cus = await _lepas(db, "Toko Lepas U7 PLB8", ent=KANDA)
    rid = (await _ajukan(klien, uji["hk"], cus["id"])).json()["id"]
    papan = await abl.queue_detail("customer_claim", KANDA, limit=200)
    # Hitungan tangan: satu-satunya permintaan terbuka di KANDA = 1 baris.
    assert papan["count"] == 1 and len(papan["rows"]) == 1, papan
    assert any(q[0] == "customer_claim" and q[2] == "sales-admin-desk" for q in abl.QUEUES)
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    meja = await wds.sales_admin_desk(adm, {"entity_id": KANDA}, [KANDA])
    antre = next(q for q in meja["queues"] if q["id"] == "permintaan_pegang")
    assert antre["count"] == 1
    b = antre["rows"][0]
    assert (b["ref_type"], b["ref_id"], b["title"], b["action"], b["action_kind"]) == (
        "customer_claim_request", rid, "Toko Lepas U7 PLB8", "Putuskan", "claim_decide")
    assert b["entity_id"] == KANDA and b["subtitle"].startswith(f"Diajukan {uji['sk']['name']}")


# ═══ U8 — revert aman saat pintu gagal (perbaikan putaran 1, M1) & ajukan bentrok (M2) ═════════════════════════════
class _KoleksiTabrak:
    """Pembungkus koleksi: `update_one` yang mengembalikan status `diajukan` bentrok (meniru indeks unik sebagian)."""
    def __init__(self, asli):
        self._asli = asli

    def __getattr__(self, nama):
        return getattr(self._asli, nama)

    async def update_one(self, filt, upd, *a, **kw):
        from pymongo.errors import DuplicateKeyError
        if (upd.get("$set") or {}).get("status") == "diajukan":
            raise DuplicateKeyError("dup", 11000, {"keyPattern": {"customer_id": 1}})
        return await self._asli.update_one(filt, upd, *a, **kw)


class _DbTabrak:
    def __init__(self, asli):
        self._asli = asli

    def __getitem__(self, nama):
        k = self._asli[nama]
        return _KoleksiTabrak(k) if nama == "customer_claim_requests" else k

    def __getattr__(self, nama):
        return getattr(self._asli, nama)


async def test_PLB8_U8_revert_pintu_gagal(klien, db, uji, monkeypatch):
    from fastapi import HTTPException
    from services import customer_claims as klaim
    from services import customer_ownership as own
    adm = {"id": "adm_u8", "name": "Adm U8"}

    async def _gagal(customer_id, **kw):
        raise HTTPException(status_code=400, detail={"code": "SALES_BUKAN_DAFTAR", "message": "bukan daftar"})
    monkeypatch.setattr(own, "pindah_pengelola", _gagal)
    # Kasus normal: pintu gagal -> permintaan kembali `diajukan`, galat asli terlempar.
    cus = await _lepas(db, "Toko Lepas U8a PLB8")
    rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
    with pytest.raises(HTTPException) as e:
        await klaim.putuskan(rid, aksi="setujui", reason="keputusan admin uji", actor=adm)
    assert e.value.detail["code"] == "SALES_BUKAN_DAFTAR"
    (req,) = await _req(db, cus["id"])
    assert req["status"] == "diajukan" and req["decided_at"] is None and req["decision_reason"] == ""
    # Permintaan baru disisip di sela (indeks unik menolak revert): permintaan lama `dibatalkan`, galat asli tetap terlempar.
    monkeypatch.setattr(klaim, "db", _DbTabrak(klaim.db))
    with pytest.raises(HTTPException) as e:
        await klaim.putuskan(rid, aksi="setujui", reason="keputusan admin uji", actor=adm)
    assert e.value.detail["code"] == "SALES_BUKAN_DAFTAR"
    (req,) = await _req(db, cus["id"])
    assert req["status"] == "dibatalkan" and req["decision_reason"] == "Ada permintaan pegang baru untuk toko ini."


async def test_PLB8_U9_ajukan_bentrok_lawan_keburu_diputus(klien, db, uji, monkeypatch):
    from pymongo.errors import DuplicateKeyError
    from fastapi import HTTPException
    from services import customer_claims as klaim
    cus = await _lepas(db, "Toko Lepas U9 PLB8")

    class _Koleksi(_KoleksiTabrak):
        async def insert_one(self, doc, *a, **kw):   # selalu bentrok, tetapi tak ada permintaan terbuka saat dibaca ulang
            raise DuplicateKeyError("dup", 11000, {"keyPattern": {"customer_id": 1}})

    class _Db(_DbTabrak):
        def __getitem__(self, nama):
            return _Koleksi(self._asli[nama]) if nama == "customer_claim_requests" else self._asli[nama]
    monkeypatch.setattr(klaim, "db", _Db(klaim.db))
    with pytest.raises(HTTPException) as e:
        await klaim.ajukan(cus["id"], "ingin melayani toko ini", uji["s1"])
    assert e.value.status_code == 409 and e.value.detail["code"] == "PERMINTAAN_PEGANG_ADA"
    assert await _req(db, cus["id"]) == []
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    assert await db.notifications.count_documents({"type": "customer_claim_request", "recipient_user": adm["id"],
                                                   "title": "Permintaan pegang toko: Toko Lepas U9 PLB8"}) == 0


# ═══ Review akhir M4 — permintaan pada toko digabung / nonaktif ditutup, tidak berputar kembali `diajukan` ═════════
async def test_PLB8_U10_toko_basi_menutup_permintaan(klien, db, uji, monkeypatch):
    from fastapi import HTTPException
    from services import customer_claims as klaim
    from services import customer_ownership as own
    adm = {"id": "adm_u10", "name": "Adm U10"}
    tujuan = await pelanggan(db, nama="Toko Tujuan Gabung U10 PLB8", sales_id=uji["s2"]["id"])
    for status, kode, pesan in (
            ("merged", "PELANGGAN_DIGABUNG",
             f"Pelanggan ini sudah digabung ke Toko Tujuan Gabung U10 PLB8 ({tujuan['code']}). Pakai pelanggan itu."),
            ("inactive", "PELANGGAN_NONAKTIF",
             "Pelanggan Toko Lepas U10 inactive PLB8 nonaktif. Aktifkan dulu di CRM & Pelanggan.")):
        cus = await _lepas(db, f"Toko Lepas U10 {status} PLB8")
        rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
        await db.customers.update_one({"id": cus["id"]}, {"$set": {"status": status, "merged_into": tujuan["id"]}
                                                          if status == "merged" else {"status": status}})
        r = await _putus(klien, uji["adm"], rid, "setujui")
        assert r.status_code == 409 and r.json()["detail"] == {"code": kode, "message": pesan}, r.text
        (req,) = await _req(db, cus["id"])
        assert req["status"] == "dibatalkan" and req["decision_reason"] == pesan, req
        r = await _putus(klien, uji["adm"], rid, "setujui")   # diputus lagi → sudah diputus, bukan putaran baru
        assert r.status_code == 409 and r.json()["detail"]["code"] == "KASUS_SUDAH_DIPUTUS", r.text
        assert "ambil" not in [b["kind"] for b in await riwayat(db, cus["id"])]
    # Toko dinonaktifkan di sela pemeriksaan: pintu menjawab PELANGGAN_NONAKTIF → permintaan ditutup juga.
    cus = await _lepas(db, "Toko Lepas U10 sela PLB8")
    rid = (await _ajukan(klien, uji["h1"], cus["id"])).json()["id"]
    asli = own.pindah_pengelola

    async def _sela(customer_id, **kw):
        await db.customers.update_one({"id": customer_id}, {"$set": {"status": "inactive"}})
        return await asli(customer_id, **kw)
    monkeypatch.setattr(own, "pindah_pengelola", _sela)
    with pytest.raises(HTTPException) as e:
        await klaim.putuskan(rid, aksi="setujui", reason="keputusan admin uji", actor=adm)
    assert (e.value.status_code, e.value.detail["code"]) == (409, "PELANGGAN_NONAKTIF")
    (req,) = await _req(db, cus["id"])
    assert req["status"] == "dibatalkan" and req["decision_reason"] == e.value.detail["message"]
