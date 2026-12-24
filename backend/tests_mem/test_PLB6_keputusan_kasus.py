"""PLB-T6 — keputusan kasus toko tanpa belanja (`customer_dormancy_cases.putuskan`), antrean Pusat Persetujuan
`customer_dormancy`, antrean meja Admin Sales `toko_tanpa_belanja`. Lingkungan B (database tiruan).

"Hari ini" disuntik lewat `hari_ini` untuk pemanggilan layanan (2026-12-11, batas 60). Tes lewat HTTP memakai tanggal
buku, yang dibekukan sepuluh hari sesudahnya (2026-12-21): "baru belanja 10 Des" tidak berubah jadi tanpa belanja, dan
hari yang dihitung saat dibaca (U8: 70) tetap berbeda dari angka saat kasus dibuka (60).
Tanggal `YYYY-MM-DD` di `owner_since`/`created_at` pembantu dibaca pukul 10.00 WIB hari itu.
"""
from __future__ import annotations

import itertools

import pytest

from pembantu import hari_ini_tetap
from pembantu_plg import pelanggan, riwayat

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI = "2026-12-11"
PETUGAS = {"id": "usr_mgr_plb6", "name": "Manajer PLB6"}
_URUT = itertools.count(30)


@pytest.fixture(scope="module", autouse=True)
def _hari_ini_tetap():
    with hari_ini_tetap("2026-12-21"):
        yield


async def _setel(klien, h, key, value, scope_id):
    r = await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": key, "value": value, "scope_type": "entity", "scope_id": scope_id, "reason": "uji PLB-T6",
         "effective_from": f"2026-03-{next(_URUT) - 29:02d}"}]})
    assert r.status_code == 200, r.text


async def _toko(db, nama, *, sales, ent=KSC, terakhir="2026-10-12"):
    """Hari ini 2026-12-11: belanja terakhir 2026-10-12 = 60 hari (19 + 30 + 11); owner_since 1 Sep lebih tua."""
    cus = await pelanggan(db, nama=nama, ent=ent, sales_id=sales["id"], created_at="2026-08-01",
                          owner_since="2026-09-01T03:00:00+00:00")
    if terakhir:
        await db.customer_balances.insert_one({"customer_id": cus["id"], "entity_id": ent,
                                               "last_order_at": terakhir, "first_order_at": terakhir})
    return cus


async def _buka(db, cus, hari=HARI):
    from services.customer_dormancy import daftar_toko_pt
    from services.customer_dormancy_cases import buka_kasus
    baris = next(r for r in await daftar_toko_pt(cus["entity_id"], hari) if r["customer_id"] == cus["id"])
    return await buka_kasus(baris)


async def _kasus(db, cid):
    return sorted(await db.customer_dormancy_cases.find({"customer_id": cid}, {"_id": 0}).to_list(None),
                  key=lambda k: k["created_at"])


async def _putus(klien, h, case_id, aksi, reason="keputusan manajer uji", **kw):
    return await klien.post(f"/api/customer-dormancy-cases/{case_id}/decide", headers=h,
                            json={"aksi": aksi, "reason": reason, **kw})


@pytest.fixture(scope="module")
async def uji(akun, kepala_admin):
    return {"s1": await akun("sales", entitas=(KSC,)), "s2": await akun("sales", entitas=(KSC,)),
            "sk": await akun("sales", entitas=(KANDA,)), "adm": kepala_admin}


# ═══ U1 — pertahankan ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U1_pertahankan(klien, db, uji):
    from services.customer_dormancy_cases import putuskan
    from services.customer_dormancy_job import job_customer_dormancy_scan
    s1 = uji["s1"]
    cus = await _toko(db, "Toko Tahan PLB6", sales=s1)
    kasus = await _buka(db, cus)
    hasil = await putuskan(kasus["id"], aksi="pertahankan", reason="toko musiman, ditunggu", actor=PETUGAS,
                           hari_ini=HARI)
    # Hitungan tangan: 11 Des + 60 hari = 20 (sisa Des) + 31 (Jan) + 9 = 2027-02-09.
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["keep_until"] == "2027-02-09"
    assert c["assigned_sales_id"] == s1["id"]
    assert hasil["status"] == "dipertahankan" and hasil["decision"]["aksi"] == "pertahankan"
    assert (hasil["decision"]["by_id"], hasil["decision"]["by_name"]) == (PETUGAS["id"], PETUGAS["name"])
    assert hasil["closed_at"]
    assert await riwayat(db, cus["id"]) == []   # tidak memutar kepemilikan
    jejak = await db.audit_logs.find_one({"action": "customer_dipertahankan", "entity_id": cus["id"]})
    assert jejak
    n = await db.notifications.find_one({"type": "customer_dormancy_kept", "recipient_user": s1["id"],
                                         "ref": {"$regex": f"^dormancy-kept:{kasus['id']}"}})
    assert n and n["body"] == "Toko Toko Tahan PLB6 dipertahankan sampai 2027-02-09."
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "antrean", KSC)
    try:
        await job_customer_dormancy_scan("2027-02-08")   # 1 hari sebelum keep_until
        assert [k["status"] for k in await _kasus(db, cus["id"])] == ["dipertahankan"]
        await job_customer_dormancy_scan("2027-02-09")   # hari ini ≥ keep_until → muncul lagi
        assert [k["status"] for k in await _kasus(db, cus["id"])] == ["dipertahankan", "terbuka"]
    finally:
        await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "laporan", KSC)


async def test_PLB6_U1b_pertahankan_gagal_dibalik_utuh(db, uji, monkeypatch):
    """Audit gagal sesudah klaim: kasus kembali `terbuka`, `keep_until` tidak tertulis, putus ulang berhasil."""
    import dependencies
    from services.customer_dormancy_cases import putuskan
    cus = await _toko(db, "Toko Tahan Gagal PLB6", sales=uji["s1"])
    kasus = await _buka(db, cus)
    asli = dependencies.audit

    async def _rusak(*a, **kw):
        raise RuntimeError("audit rusak")
    monkeypatch.setattr(dependencies, "audit", _rusak)
    with pytest.raises(RuntimeError):
        await putuskan(kasus["id"], aksi="pertahankan", reason="toko musiman", actor=PETUGAS, hari_ini=HARI)
    k = (await _kasus(db, cus["id"]))[0]
    assert k["status"] == "terbuka" and k["decision"] is None and k["closed_at"] is None
    assert not (await db.customers.find_one({"id": cus["id"]}, {"_id": 0})).get("keep_until")
    monkeypatch.setattr(dependencies, "audit", asli)
    hasil = await putuskan(kasus["id"], aksi="pertahankan", reason="toko musiman", actor=PETUGAS, hari_ini=HARI)
    assert hasil["status"] == "dipertahankan"
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["keep_until"] == "2027-02-09"


# ═══ U2 — pindah sales ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U2_pindah_sales(klien, db, uji):
    s1, s2 = uji["s1"], uji["s2"]
    cus = await _toko(db, "Toko Pindah Sales PLB6", sales=s1, terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    r = await _putus(klien, uji["adm"], kasus["id"], "pindah_sales", to_sales_id=s2["id"])
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == s2["id"]
    # Hitungan tangan: belum ada riwayat → `isi_awal` S1 + `pindah_sales` S2 = 2 baris; ref = id kasus.
    rows = await riwayat(db, cus["id"])
    assert [(b["kind"], b["sales_id"]) for b in rows] == [("isi_awal", s1["id"]), ("pindah_sales", s2["id"])]
    assert rows[-1]["ref"] == kasus["id"] and rows[-1]["reason"] == "keputusan manajer uji"
    k = (await _kasus(db, cus["id"]))[0]
    assert k["status"] == "dipindah" and k["decision"]["to_sales_id"] == s2["id"]
    assert r.json()["status"] == "dipindah"


# ═══ U3 — pindah PT, sales bukan daftar PT tujuan ═══════════════════════════════════════════════════════════════════
async def test_PLB6_U3_pindah_pt_sales_salah(klien, db, uji):
    s1 = uji["s1"]
    cus = await _toko(db, "Toko Pindah PT PLB6", sales=s1, terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    r = await _putus(klien, uji["adm"], kasus["id"], "pindah_pt", to_sales_id=s1["id"], to_entity_id=KANDA)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "SALES_BUKAN_DAFTAR", r.text
    k = (await _kasus(db, cus["id"]))[0]
    assert k["status"] == "terbuka" and k["decision"] is None and k["closed_at"] is None
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["entity_id"], c["assigned_sales_id"]) == (KSC, s1["id"])
    assert await riwayat(db, cus["id"]) == []
    # PT tujuan = PT asal → ditolak sebelum mengubah apa pun.
    r = await _putus(klien, uji["adm"], kasus["id"], "pindah_pt", to_sales_id=s1["id"], to_entity_id=KSC)
    assert r.status_code == 400, r.text
    assert (await _kasus(db, cus["id"]))[0]["status"] == "terbuka"
    # Alasan 4 huruf → 400 ALASAN_WAJIB, kasus tetap terbuka.
    r = await _putus(klien, uji["adm"], kasus["id"], "lepas", reason="abcd")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    # Pindah PT yang sah: sales Kanda.
    r = await _putus(klien, uji["adm"], kasus["id"], "pindah_pt", to_sales_id=uji["sk"]["id"], to_entity_id=KANDA)
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["entity_id"], c["assigned_sales_id"]) == (KANDA, uji["sk"]["id"])
    assert (await riwayat(db, cus["id"]))[-1]["kind"] == "pindah_pt"


# ═══ U4 — lepas ════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U4_lepas(klien, db, uji):
    from services import work_desk_service as wds
    cus = await _toko(db, "Toko Lepas PLB6", sales=uji["s1"], terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    r = await _putus(klien, uji["adm"], kasus["id"], "lepas")
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == "" and c["sales_team"] == []
    assert (await _kasus(db, cus["id"]))[0]["status"] == "dilepas"
    assert (await riwayat(db, cus["id"]))[-1]["kind"] == "lepas"
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    antre = next(q for q in (await wds.sales_admin_desk(adm, {"entity_id": KSC}, [KSC]))["queues"]
                 if q["id"] == "pelanggan_tanpa_sales")
    assert cus["id"] in [row["ref_id"] for row in antre["rows"]]


# ═══ U5 — dua keputusan ════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U5_dua_keputusan(klien, db, uji):
    cus = await _toko(db, "Toko Dua Putus PLB6", sales=uji["s1"], terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    r1 = await _putus(klien, uji["adm"], kasus["id"], "pertahankan")
    assert r1.status_code == 200, r1.text
    nama = r1.json()["decision"]["by_name"]
    r2 = await _putus(klien, uji["adm"], kasus["id"], "lepas")
    assert r2.status_code == 409 and r2.json()["detail"]["code"] == "KASUS_SUDAH_DIPUTUS", r2.text
    assert r2.json()["detail"]["message"] == f"Kasus ini sudah diputus oleh {nama}. Muat ulang daftar."
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == uji["s1"]["id"]   # keputusan kedua tidak melepas
    assert (await _kasus(db, cus["id"]))[0]["status"] == "dipertahankan"


# ═══ U6 — kasus basi (Review Focus 3) ══════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U6_kasus_basi(klien, db, uji):
    s1, s2 = uji["s1"], uji["s2"]
    belanja = await _toko(db, "Toko Basi Belanja PLB6", sales=s1)
    k1 = await _buka(db, belanja)
    await db.customer_balances.update_one({"customer_id": belanja["id"]}, {"$set": {"last_order_at": "2026-12-10"}})
    r = await _putus(klien, uji["adm"], k1["id"], "lepas")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KASUS_TIDAK_BERLAKU", r.text
    assert r.json()["detail"]["message"] == "Toko ini sudah belanja lagi atau pemegangnya sudah berubah, jadi kasus ditutup."
    k = (await _kasus(db, belanja["id"]))[0]
    assert k["status"] == "batal" and k["decision"]["reason"] == "Toko belanja lagi" and k["closed_at"]
    assert (await db.customers.find_one({"id": belanja["id"]}, {"_id": 0}))["assigned_sales_id"] == s1["id"]
    assert await riwayat(db, belanja["id"]) == []
    # Pemegang berubah lewat jalur lain sesudah kasus dibuka.
    pindah = await _toko(db, "Toko Basi Pindah PLB6", sales=s1, terakhir="2026-09-02")
    k2 = await _buka(db, pindah)
    await db.customers.update_one({"id": pindah["id"]}, {"$set": {"assigned_sales_id": s2["id"]}})
    r = await _putus(klien, uji["adm"], k2["id"], "pertahankan")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KASUS_TIDAK_BERLAKU", r.text
    assert (await _kasus(db, pindah["id"]))[0]["decision"]["reason"] == "Pemegang berubah"
    # Toko nonaktif.
    mati = await _toko(db, "Toko Basi Mati PLB6", sales=s1, terakhir="2026-09-02")
    k3 = await _buka(db, mati)
    await db.customers.update_one({"id": mati["id"]}, {"$set": {"status": "inactive"}})
    r = await _putus(klien, uji["adm"], k3["id"], "pertahankan")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KASUS_TIDAK_BERLAKU", r.text
    assert (await _kasus(db, mati["id"]))[0]["decision"]["reason"] == "Toko nonaktif"


async def test_PLB6_U6b_pemegang_berubah_di_pintu(db, uji, monkeypatch):
    """Pemegang berganti persis di antara pemeriksaan ulang dan pindah: pintu menjawab 409 `GANTI_BERSAING`; review akhir
    M3 — kasus ditutup `batal` "Pemegang berubah" dengan 409 `KASUS_TIDAK_BERLAKU` (bukan dibuka lagi), dan pemegang baru
    tidak tertimpa."""
    from fastapi import HTTPException

    from services import customer_ownership
    from services.customer_dormancy_cases import putuskan
    s1, s2 = uji["s1"], uji["s2"]
    cus = await _toko(db, "Toko Bersaing PLB6", sales=s1, terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    asli = customer_ownership.pindah_pengelola

    async def _sela(cid, **kw):
        await db.customers.update_one({"id": cid}, {"$set": {"assigned_sales_id": s2["id"]}})
        return await asli(cid, **kw)
    monkeypatch.setattr(customer_ownership, "pindah_pengelola", _sela)
    with pytest.raises(HTTPException) as e:
        await putuskan(kasus["id"], aksi="lepas", reason="uji bersaing", actor=PETUGAS, hari_ini=HARI)
    assert (e.value.status_code, e.value.detail["code"]) == (409, "KASUS_TIDAK_BERLAKU")
    assert e.value.detail["message"] == "Toko ini sudah belanja lagi atau pemegangnya sudah berubah, jadi kasus ditutup."
    k = (await _kasus(db, cus["id"]))[0]
    assert k["status"] == "batal" and k["decision"]["aksi"] == "batal" and k["decision"]["reason"] == "Pemegang berubah"
    assert k["decision"]["by_id"] == "system" and k["closed_at"]
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["assigned_sales_id"] == s2["id"]
    assert await riwayat(db, cus["id"]) == []   # pintu tidak menulis apa pun


# ═══ U7 — izin ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB6_U7_izin(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    cus = await _toko(db, "Toko Izin PLB6", sales=uji["s1"], terakhir="2026-09-02")
    kasus = await _buka(db, cus)
    h_sales = await sesi(uji["s1"], entitas=KSC)
    r = await _putus(klien, h_sales, kasus["id"], "lepas")
    assert r.status_code == 403, r.text
    assert (await klien.get("/api/customer-dormancy-cases", headers=h_sales)).status_code == 403
    pengatur = await peran_tanpa_acuan({"customer": ["view"], "sales_force": ["view", "assign"]},
                                       label="PLB6 Pengatur Kanda")
    h_kanda = await sesi(await akun(pengatur, entitas=(KANDA,)), entitas=KANDA)
    r = await _putus(klien, h_kanda, kasus["id"], "lepas")   # kasus ada di KSC
    assert r.status_code == 403, r.text
    daftar = await klien.get("/api/customer-dormancy-cases?status=terbuka", headers=h_kanda)
    assert daftar.status_code == 200 and cus["id"] not in [i["customer_id"] for i in daftar.json()["items"]]
    assert (await _kasus(db, cus["id"]))[0]["status"] == "terbuka"
    # Pengatur KSC boleh memutus, tetapi tidak boleh memindah ke PT yang tak bisa ia akses.
    h_ksc = await sesi(await akun(pengatur, entitas=(KSC,)), entitas=KSC)
    r = await _putus(klien, h_ksc, kasus["id"], "pindah_pt", to_sales_id=uji["sk"]["id"], to_entity_id=KANDA)
    assert r.status_code == 403, r.text
    assert (await _kasus(db, cus["id"]))[0]["status"] == "terbuka"
    daftar = await klien.get("/api/customer-dormancy-cases?status=terbuka&entity_id=ent_ksc", headers=h_ksc)
    j = daftar.json()
    assert daftar.status_code == 200 and cus["id"] in [i["customer_id"] for i in j["items"]]
    assert set(j) == {"items", "total", "page", "page_size", "has_more"}


# ═══ U8 — antrean Pusat Persetujuan + meja ═════════════════════════════════════════════════════════════════════════
async def test_PLB6_U8_antrean(db, uji):
    from services import approval_backlog_service as abl
    from services import work_desk_service as wds
    cus = await _toko(db, "Toko Antrean PLB6", sales=uji["sk"], ent=KANDA)
    kasus = await _buka(db, cus)
    papan = await abl.queue_detail("customer_dormancy", KANDA, limit=200)
    # Hitungan tangan: satu-satunya kasus terbuka di KANDA = 1 baris.
    assert papan["count"] == 1 and len(papan["rows"]) == 1, papan
    assert any(q[0] == "customer_dormancy" and q[2] == "sales-admin-desk" for q in abl.QUEUES)
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    meja = await wds.sales_admin_desk(adm, {"entity_id": KANDA}, [KANDA])
    antre = next(q for q in meja["queues"] if q["id"] == "toko_tanpa_belanja")
    assert antre["count"] == 1
    b = antre["rows"][0]
    assert (b["ref_type"], b["ref_id"], b["title"], b["action"], b["action_kind"]) == (
        "customer_dormancy_case", kasus["id"], "Toko Antrean PLB6", "Putuskan", "dormancy_decide")
    # Review akhir M7 — hari dihitung saat dibaca dari patokan kasus (2026-10-12) sampai hari ini sungguhan, bukan angka
    # beku 60 saat kasus dibuka (hari ini uji 2026-12-11).
    from datetime import date
    from services.book_date import tanggal_buku
    hari = (date.fromisoformat(tanggal_buku()) - date(2026, 10, 12)).days
    assert kasus["days_without_order"] == 60 and hari > 60
    assert b["subtitle"] == f"Dipegang {uji['sk']['name']} · {hari} hari tanpa belanja"
    assert b["days_without_order"] == hari
    assert b["entity_id"] == KANDA
    # Tanpa izin `sales_force.assign` antrean tidak dikirim (gagal-tertutup).
    perms = {"order": ["confirm"], "customer": ["view"]}
    meja = await wds.sales_admin_desk(adm, {"entity_id": KANDA}, [KANDA], perms)
    assert "toko_tanpa_belanja" not in [q["id"] for q in meja["queues"]]
    perms["sales_force"] = ["assign"]
    meja = await wds.sales_admin_desk(adm, {"entity_id": KANDA}, [KANDA], perms)
    assert "toko_tanpa_belanja" in [q["id"] for q in meja["queues"]]


# ═══ U9 — kasus terbuka untuk lencana kartu 360 ════════════════════════════════════════════════════════════════════
async def test_PLB6_U9_kasus_untuk_lencana(klien, db, uji, sesi):
    _h = lambda a: sesi(a, entitas=KSC)  # noqa: E731
    cus = await _toko(db, "Toko Lencana PLB6", sales=uji["s1"])
    r = await klien.get(f"/api/customers/{cus['id']}/dormancy-case", headers=await _h(uji["s1"]))
    assert r.status_code == 200 and r.json() is None
    kasus = await _buka(db, cus)
    r = await klien.get(f"/api/customers/{cus['id']}/dormancy-case", headers=await _h(uji["s1"]))
    j = r.json()
    assert r.status_code == 200 and j["id"] == kasus["id"] and j["days_without_order"] == 60 and j["batas"] == 60
    assert set(j) == {"id", "days_without_order", "batas", "reference_date", "created_at"}
    r = await klien.get(f"/api/customers/{cus['id']}/dormancy-case", headers=await _h(uji["s2"]))
    assert r.status_code == 403   # sales lain tidak melihat toko ini


# ═══ Review akhir M7 — hari tanpa belanja di baris meja dihitung saat dibaca ════════════════════════════════════════
async def test_PLB6_U10_hari_meja_saat_dibaca(db, uji):
    from services.customer_desk_queues import baris_toko_tanpa_belanja
    cus = await _toko(db, "Toko Hari Meja PLB6", sales=uji["sk"], ent=KANDA)
    kasus = await _buka(db, cus)
    assert kasus["days_without_order"] == 60 and kasus["reference_date"] == "2026-10-12"
    # Hitungan tangan dari patokan 2026-10-12: 2026-12-11 = 60; 2026-12-21 = 70; 2027-01-01 = 19 + 30 + 31 + 1 = 81.
    for hari, n in (("2026-12-11", 60), ("2026-12-21", 70), ("2027-01-01", 81)):
        baris = [b for b in await baris_toko_tanpa_belanja({"entity_id": KANDA}, hari) if b["ref_id"] == kasus["id"]]
        assert baris and baris[0]["subtitle"].endswith(f"· {n} hari tanpa belanja"), (hari, baris)
        assert baris[0]["days_without_order"] == n


# ═══ Review akhir I3 — gabung toko yang sama-sama punya kasus & permintaan pegang terbuka ═══════════════════════════
async def test_PLB6_U11_gabung_menutup_kasus_dan_permintaan_sumber(db, uji):
    """Sumber S dan target T (PT KSC) masing-masing punya satu kasus `terbuka` dan satu permintaan pegang `diajukan`.
    Gabung harus tuntas, dan sesudahnya paling banyak SATU kasus terbuka dan SATU permintaan terbuka per (toko, PT) —
    database tiruan tidak menegakkan indeks unik sebagian, jadi keunikannya dihitung di sini. Milik sumber ditutup dengan
    alasan "Toko digabung"; milik target tetap terbuka."""
    from services import customer_merge_service as cms
    from services.customer_claims import COLL as KLAIM
    from services.customer_dormancy_cases import COLL as KASUS, buka_kasus
    s1 = uji["s1"]
    T = await _toko(db, "Toko Target Gabung PLB6", sales=s1)
    S = await _toko(db, "Toko Sumber Gabung PLB6", sales=s1)
    kasus = {}
    for c in (S, T):
        kasus[c["id"]] = await buka_kasus({"customer_id": c["id"], "name": c["name"], "code": c["code"], "entity_id": KSC,
                                           "sales_id": s1["id"], "sales_name": s1["name"], "reference_date": "2026-10-12",
                                           "hari": 60, "batas": 60})
        await db[KLAIM].insert_one({"id": f"ccr_plb6_{c['id']}", "customer_id": c["id"], "customer_name": c["name"],
                                    "entity_id": KSC, "requested_by_id": uji["s2"]["id"], "requested_by_name": "S2",
                                    "reason": "uji gabung", "status": "diajukan", "decided_by_id": "", "decided_by_name": "",
                                    "decided_at": None, "decision_reason": "", "created_at": "2026-12-10T03:00:00+00:00"})
    src = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    tgt = await db.customers.find_one({"id": T["id"]}, {"_id": 0})
    hasil = await cms.merge(src, tgt, actor="Admin Uji", reason="toko yang sama didaftar dua kali")
    assert (hasil["kasus_ditutup"], hasil["permintaan_dibatalkan"]) == (1, 1), hasil
    assert (await db.customers.find_one({"id": S["id"]}, {"_id": 0}))["status"] == "merged"
    for coll, terbuka in ((KASUS, "terbuka"), (KLAIM, "diajukan")):
        per = {}
        async for d in db[coll].find({"status": terbuka}, {"_id": 0, "customer_id": 1, "entity_id": 1}):
            per[(d["customer_id"], d["entity_id"])] = per.get((d["customer_id"], d["entity_id"]), 0) + 1
        assert all(n == 1 for n in per.values()), (coll, per)   # invarian indeks unik sebagian
        assert per.get((T["id"], KSC)) == 1, (coll, per)        # milik target tetap terbuka
    ks = await db[KASUS].find_one({"id": kasus[S["id"]]["id"]}, {"_id": 0})
    assert ks["status"] == "batal" and ks["decision"]["reason"] == "Toko digabung" and ks["decision"]["by_id"] == "system"
    assert ks["customer_id"] == T["id"] and ks["merged_from_customer_id"] == S["id"]   # riwayat ikut sapuan gabung
    kl = await db[KLAIM].find_one({"id": f"ccr_plb6_{S['id']}"}, {"_id": 0})
    assert kl["status"] == "dibatalkan" and kl["decision_reason"] == "Toko digabung" and kl["decided_by_id"] == "system"
    assert (await db[KASUS].find_one({"id": kasus[T["id"]]["id"]}, {"_id": 0}))["status"] == "terbuka"
