"""PLB-T5 — toko tanpa belanja: pengaturan per PT, hitungan tunggal (`customer_dormancy`), kasus
(`customer_dormancy_cases`) dan tugas harian (`customer_dormancy_job`). Lingkungan B (database tiruan).

"Hari ini" selalu disuntik (`hari_ini`) — tes tidak bergantung jam. Batas 60 hari kecuali disebut lain.
Belanja terakhir disisip langsung ke `customer_balances` (`last_order_at`, tanggal buku WIB) seperti hasil `compute`.
Tanggal `YYYY-MM-DD` di `owner_since`/`created_at` pembantu dibaca pukul 10.00 WIB hari itu.
"""
from __future__ import annotations

import asyncio
import itertools

import pytest

from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI = "2026-12-11"


_BAWAAN = {"pelanggan.tindakan_tanpa_belanja": "laporan", "pelanggan.hari_pengingat_sebelum": 0}
_URUT = itertools.count(1)


async def _setel(klien, h, key, value, scope_id):
    # Kunci bertanggal: tiap tulisan berlaku sejak tanggal yang makin baru (urutan menentukan pemenang), semuanya
    # sebelum "hari ini" uji (2026-12-11) — nilai pulih sesudah uji juga lewat tulisan baru, bukan cabut.
    r = await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": key, "value": value, "scope_type": "entity", "scope_id": scope_id, "reason": "uji PLB-T5",
         "effective_from": f"2026-02-{next(_URUT):02d}"}]})
    assert r.status_code == 200, r.text


async def _cabut(klien, h, key, scope_id):
    await _setel(klien, h, key, _BAWAAN[key], scope_id)


async def _belanja(db, cus, tanggal: str):
    await db.customer_balances.insert_one({"customer_id": cus["id"], "entity_id": cus["entity_id"],
                                           "last_order_at": tanggal, "first_order_at": tanggal})


async def _toko(db, nama, *, sales, ent=KSC, terakhir="2026-10-12", **kw):
    """Toko 60 hari (hari ini 2026-12-11) bila `terakhir` = 2026-10-12 (hitung tangan: 19 + 30 + 11)."""
    cus = await pelanggan(db, nama=nama, ent=ent, sales_id=sales["id"], created_at="2026-08-01",
                          owner_since="2026-09-01T03:00:00+00:00", **kw)
    if terakhir:
        await _belanja(db, cus, terakhir)
    return cus


async def _kasus(db, cid):
    return await db.customer_dormancy_cases.find({"customer_id": cid}, {"_id": 0}).to_list(None)


async def _notif(db, jenis, ref_awal):
    return await db.notifications.find({"type": jenis, "ref": {"$regex": f"^{ref_awal}"}}, {"_id": 0}).to_list(None)


@pytest.fixture(scope="module")
async def uji(akun, kepala_admin):
    return {"s1": await akun("sales", entitas=(KSC,)), "s2": await akun("sales", entitas=(KSC,)),
            "sk": await akun("sales", entitas=(KANDA,)), "adm": kepala_admin}


# ═══ U1 — hitungan hari ════════════════════════════════════════════════════════════════════════════════════════════
def test_PLB5_U1_hitung():
    from services.customer_dormancy import hari_tanpa_belanja, tanpa_belanja
    c = {"owner_since": "2026-09-01T03:00:00+00:00", "created_at": "2026-08-01T03:00:00+00:00"}
    # Hitungan tangan: patokan = max(2026-10-12, 2026-09-01) = 12 Okt; 12 Okt → 31 Okt = 19, + 30 (Nov) + 11 = 60.
    assert hari_tanpa_belanja(c, "2026-10-12", "2026-12-11") == 60
    assert tanpa_belanja(c, "2026-10-12", "2026-12-11", 60) is True
    assert tanpa_belanja(c, "2026-10-13", "2026-12-11", 60) is False   # 59 hari
    # owner_since 1 Nov > belanja 12 Okt → patokan tanggal pindah: 1 Nov → 11 Des = 30 + 10 = 40.
    c2 = {**c, "owner_since": "2026-11-01T03:00:00+00:00"}
    assert hari_tanpa_belanja(c2, "2026-10-12", "2026-12-11") == 40
    # Tanpa belanja, tanpa owner_since → created_at 1 Des → 10 hari.
    c3 = {"created_at": "2026-12-01T03:00:00+00:00"}
    assert hari_tanpa_belanja(c3, "", "2026-12-11") == 10
    assert hari_tanpa_belanja({}, "", "2026-12-11") == 0   # tanpa patokan apa pun
    # 00.30 WIB 2 Des = 17.30 UTC 1 Des → tanggal buku 2 Des (bukan 1 Des): 9 hari.
    assert hari_tanpa_belanja({"created_at": "2026-12-01T17:30:00+00:00"}, "", "2026-12-11") == 9


# ═══ U2 — keep_until menunda ═══════════════════════════════════════════════════════════════════════════════════════
def test_PLB5_U2_keep_until():
    from services.customer_dormancy import hari_tanpa_belanja, tanpa_belanja
    c = {"owner_since": "2026-08-01T03:00:00+00:00", "keep_until": "2026-12-20"}
    # Hitungan tangan: belanja terakhir 2 Okt → 11 Des = 29 + 30 + 11 = 70 hari ≥ 60.
    assert hari_tanpa_belanja(c, "2026-10-02", "2026-12-11") == 70
    assert tanpa_belanja(c, "2026-10-02", "2026-12-11", 60) is False   # 11 Des < keep_until 20 Des
    assert tanpa_belanja(c, "2026-10-02", "2026-12-20", 60) is True    # hari ini ≥ keep_until
    assert tanpa_belanja({**c, "keep_until": ""}, "2026-10-02", "2026-12-11", 60) is True


# ═══ U3 — mode laporan ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U3_laporan(db, uji, monkeypatch):
    from services import customer_activity
    from services.customer_dormancy_job import job_customer_dormancy_scan
    cus = await _toko(db, "Toko Laporan PLB5", sales=uji["s1"])
    panggilan = []
    asli = customer_activity.aktivitas_toko

    async def _hitung(ids, **kw):
        panggilan.append(list(ids))
        return await asli(ids, **kw)
    monkeypatch.setattr(customer_activity, "aktivitas_toko", _hitung)
    await job_customer_dormancy_scan(HARI)
    assert await _kasus(db, cus["id"]) == []
    assert panggilan == [], "mode laporan tanpa pengingat tidak boleh memindai toko"
    assert await db.notifications.count_documents(
        {"type": {"$in": ["customer_dormancy_case", "customer_dormancy_reminder"]},
         "recipient_user": uji["s1"]["id"]}) == 0
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == uji["s1"]["id"]


# ═══ U4 — antrean idempoten ════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U4_antrean_idempoten(klien, db, uji):
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "antrean", KSC)
    try:
        cus = await _toko(db, "Toko Antrean PLB5", sales=uji["s1"])
        await job_customer_dormancy_scan(HARI)
        kasus = await _kasus(db, cus["id"])
        # Hitungan tangan: 1 toko 60 hari ≥ batas 60 → 1 kasus terbuka.
        assert len(kasus) == 1, kasus
        k = kasus[0]
        assert k["id"].startswith("cdc_") and k["status"] == "terbuka" and k["decision"] is None
        assert (k["entity_id"], k["owner_sales_id"], k["days_without_order"], k["batas"], k["reference_date"]) == (
            KSC, uji["s1"]["id"], 60, 60, "2026-10-12")
        # Review akhir I7 — notifikasi RINGKAS per jalan per PT. S1 memegang dua toko 60 hari di KSC (Toko Laporan PLB5
        # dari U3 + toko ini) → satu notifikasi "2 toko Anda …" untuk S1.
        s1 = uji["s1"]["id"]
        (ke_s1,) = await db.notifications.find({"type": "customer_dormancy_case", "recipient_user": s1},
                                               {"_id": 0}).to_list(None)
        assert ke_s1["title"] == "2 toko Anda masuk antrean toko tanpa belanja" and ke_s1["ref"].startswith("dormancy-digest:")
        assert "Toko Antrean PLB5" in ke_s1["body"] and "Toko Laporan PLB5" in ke_s1["body"]
        assert ke_s1["body"].endswith("Manajer akan memutuskan: pertahankan, pindah sales/PT, atau lepas.")
        # Pemegang `sales_force.assign` (admin): satu notifikasi untuk SEMUA kasus baru KSC jalan ini.
        n_ksc = await db.customer_dormancy_cases.count_documents({"entity_id": KSC, "status": "terbuka"})
        adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
        (ke_adm,) = await db.notifications.find({"type": "customer_dormancy_case", "recipient_user": adm["id"],
                                                 "entity_id": KSC}, {"_id": 0}).to_list(None)
        assert ke_adm["title"] == f"{n_ksc} toko masuk antrean toko tanpa belanja" and n_ksc >= 2
        sebelum = await db.notifications.count_documents({"type": "customer_dormancy_case"})
        # Review Focus 2 — jalan kedua di hari yang sama: tak ada kasus/notifikasi baru.
        await job_customer_dormancy_scan(HARI)
        assert len(await _kasus(db, cus["id"])) == 1
        assert await db.notifications.count_documents({"type": "customer_dormancy_case"}) == sebelum
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KSC)


# ═══ U5 — lepas otomatis, idempoten ════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U5_lepas_idempoten(klien, db, uji):
    from pembantu_plg import riwayat
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "lepas", KANDA)
    try:
        cus = await _toko(db, "Toko Lepas PLB5", sales=uji["sk"], ent=KANDA)
        await job_customer_dormancy_scan(HARI)
        c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
        assert c["assigned_sales_id"] == ""
        kasus = await _kasus(db, cus["id"])
        assert len(kasus) == 1
        k = kasus[0]
        assert k["status"] == "dilepas" and k["decision"]["by_id"] == "system" and k["decision"]["aksi"] == "lepas"
        assert k["owner_sales_id"] == uji["sk"]["id"]
        # Hitungan tangan: belum ada riwayat → isi_awal (pemegang lama) + 1 baris `lepas` = 2; `ref` = id kasus.
        lepas = [b for b in await riwayat(db, cus["id"]) if b["kind"] == "lepas"]
        assert len(lepas) == 1 and lepas[0]["ref"] == k["id"]
        assert lepas[0]["reason"] == "Otomatis: 60 hari tanpa belanja (batas 60 hari)."
        total = len(await riwayat(db, cus["id"]))
        await job_customer_dormancy_scan(HARI)
        assert len(await _kasus(db, cus["id"])) == 1 and len(await riwayat(db, cus["id"])) == total
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KANDA)


# ═══ U6 — pengaturan per PT ════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U6_pt_lain(klien, db, uji):
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "antrean", KSC)
    try:
        a = await _toko(db, "Toko PT A PLB5", sales=uji["s2"])
        b = await _toko(db, "Toko PT B PLB5", sales=uji["sk"], ent=KANDA)   # KANDA tetap bawaan `laporan`
        await job_customer_dormancy_scan(HARI)
        assert len(await _kasus(db, a["id"])) == 1
        assert await _kasus(db, b["id"]) == []
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KSC)


# ═══ U7 — pengingat sebelum batas ══════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U7_pengingat(klien, db, uji):
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.hari_pengingat_sebelum", 7, KSC)
    try:
        # Hitungan tangan: belanja 17 Okt → 11 Des = 14 + 30 + 11 = 55 hari; 60 − 7 = 53 ≤ 55 < 60 → pengingat.
        cus = await _toko(db, "Toko Ingat PLB5", sales=uji["s1"], terakhir="2026-10-17")
        await job_customer_dormancy_scan(HARI)
        ref = f"dormancy-remind:{cus['id']}:2026-10-17"
        n = await _notif(db, "customer_dormancy_reminder", ref)
        assert [x["recipient_user"] for x in n] == [uji["s1"]["id"]]
        assert n[0]["title"] == "Toko hampir tanpa belanja: Toko Ingat PLB5"
        assert n[0]["body"] == "Toko Ingat PLB5 belum belanja 55 hari. Dalam 5 hari toko masuk daftar tanpa belanja."
        assert await _kasus(db, cus["id"]) == []   # mode laporan: hanya pengingat
        await job_customer_dormancy_scan(HARI)
        assert len(await _notif(db, "customer_dormancy_reminder", ref)) == 1
        # Belanja baru 20 Okt → patokan berubah; 20 Okt → 14 Des = 11 + 30 + 14 = 55 hari lagi → pengingat baru.
        await db.customer_balances.update_one({"customer_id": cus["id"]}, {"$set": {"last_order_at": "2026-10-20"}})
        await job_customer_dormancy_scan("2026-12-14")
        assert len(await _notif(db, "customer_dormancy_reminder", f"dormancy-remind:{cus['id']}:2026-10-20")) == 1
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.hari_pengingat_sebelum", KSC)


# ═══ U8 — kasus basi ditutup ═══════════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U8_tutup_basi(klien, db, uji):
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "antrean", KSC)
    try:
        belanja = await _toko(db, "Toko Basi Belanja PLB5", sales=uji["s1"])
        pindah = await _toko(db, "Toko Basi Pindah PLB5", sales=uji["s1"])
        mati = await _toko(db, "Toko Basi Mati PLB5", sales=uji["s1"])
        await job_customer_dormancy_scan(HARI)
        for c in (belanja, pindah, mati):
            assert [k["status"] for k in await _kasus(db, c["id"])] == ["terbuka"]
        await db.customer_balances.update_one({"customer_id": belanja["id"]}, {"$set": {"last_order_at": "2026-12-10"}})
        await db.customers.update_one({"id": pindah["id"]}, {"$set": {"assigned_sales_id": uji["s2"]["id"]}})
        await db.customers.update_one({"id": mati["id"]}, {"$set": {"status": "inactive"}})
        await job_customer_dormancy_scan(HARI)
        for c, alasan in ((belanja, "Toko belanja lagi"), (pindah, "Pemegang berubah"), (mati, "Toko nonaktif")):
            k = (await _kasus(db, c["id"]))[0]
            assert k["status"] == "batal" and k["closed_at"], k
            assert k["decision"]["reason"] == alasan and k["decision"]["by_id"] == "system", k
            assert k["decision"]["aksi"] == "batal"
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KSC)


# ═══ U9 — yang tidak dihitung ══════════════════════════════════════════════════════════════════════════════════════
async def test_PLB5_U9_tidak_dihitung(db, uji):
    from services.customer_dormancy import daftar_toko_pt
    s = uji["s1"]
    ok = await _toko(db, "Toko Sah PLB5 U9", sales=s)
    blok = await _toko(db, "Toko Blokir PLB5 U9", sales=s, status="blocked")
    lepas = await pelanggan(db, nama="Toko Lepas PLB5 U9", sales_id="", created_at="2026-08-01")
    walkin = await _toko(db, "Walk-in PLB5 U9", sales=s, shared_walk_in=True)
    mati = await _toko(db, "Toko Mati PLB5 U9", sales=s, status="inactive")
    gabung = await _toko(db, "Toko Gabung PLB5 U9", sales=s, status="merged", merged_into=ok["id"])
    ids = {r["customer_id"]: r for r in await daftar_toko_pt(KSC, HARI)}
    assert ok["id"] in ids and blok["id"] in ids
    for c in (lepas, walkin, mati, gabung):
        assert c["id"] not in ids, c["name"]
    r = ids[ok["id"]]
    assert (r["hari"], r["batas"], r["reference_date"], r["last_order_at"], r["sales_id"]) == (
        60, 60, "2026-10-12", "2026-10-12", s["id"])


# ═══ U10 — dua pemindaian berlomba melepas toko yang sama ══════════════════════════════════════════════════════════
async def test_PLB5_U10_lepas_balapan(klien, db, uji):
    from pembantu_plg import riwayat
    from services.customer_dormancy_job import job_customer_dormancy_scan
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "lepas", KANDA)
    try:
        cus = await _toko(db, "Toko Balap PLB5", sales=uji["sk"], ent=KANDA)
        # Balapan deterministik: kedua proses memotret toko lebih dulu (baris basi), lalu masing-masing melepas.
        from services.customer_dormancy import daftar_toko_pt
        from services.customer_dormancy_job import _lepas
        baris = next(r for r in await daftar_toko_pt(KANDA, HARI) if r["customer_id"] == cus["id"])
        assert [await _lepas(dict(baris)), await _lepas(dict(baris))] == [True, None]
        # ...dan dua pemindaian penuh bersamaan.
        await asyncio.gather(job_customer_dormancy_scan(HARI), job_customer_dormancy_scan(HARI))
        c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
        assert c["assigned_sales_id"] == ""
        # Hitungan tangan: satu toko, dua pemindaian bersamaan → tepat 1 baris `lepas` dan 1 kasus `dilepas`.
        assert len([b for b in await riwayat(db, cus["id"]) if b["kind"] == "lepas"]) == 1
        assert [k["status"] for k in await _kasus(db, cus["id"])] == ["dilepas"]
        assert await db.audit_logs.count_documents({"action": "customer_owner_changed", "entity_id": cus["id"]}) == 1
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KANDA)


async def test_PLB5_U10b_harap_sales_tidak_cocok(db, uji):
    from fastapi import HTTPException

    from pembantu_plg import riwayat
    from services.customer_ownership import pindah_pengelola
    from services.customer_dormancy_cases import SISTEM
    cus = await _toko(db, "Toko Harap PLB5", sales=uji["s1"])
    with pytest.raises(HTTPException) as e:
        await pindah_pengelola(cus["id"], to_sales_id="", kind="lepas", reason="uji harapan pemegang", actor=SISTEM,
                               harap_sales_id=uji["s2"]["id"])
    assert (e.value.status_code, e.value.detail["code"]) == (409, "GANTI_BERSAING")
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == uji["s1"]["id"] and await riwayat(db, cus["id"]) == []
    # harapan "" = kosong (sesudah `or ""`): pemegang ada → juga bentrok; harapan sama dengan pemegang → lolos.
    with pytest.raises(HTTPException):
        await pindah_pengelola(cus["id"], to_sales_id="", kind="lepas", reason="uji harapan kosong", actor=SISTEM,
                               harap_sales_id="")
    await pindah_pengelola(cus["id"], to_sales_id="", kind="lepas", reason="uji harapan cocok", actor=SISTEM,
                           harap_sales_id=uji["s1"]["id"])
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["assigned_sales_id"] == ""



# ═══ Review akhir I7 — hari pertama `antrean`: notifikasi ringkas, bukan satu per toko ══════════════════════════════
async def test_PLB5_U11_notifikasi_ringkas(klien, db, uji, akun):
    from services.customer_dormancy_job import job_customer_dormancy_scan
    sb = await akun("sales", entitas=(KANDA,))
    await _setel(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", "antrean", KANDA)
    try:
        for i in (1, 2, 3):
            await _toko(db, f"Toko Ringkas {i} PLB5", sales=sb, ent=KANDA)
        sebelum = {k["id"] async for k in db.customer_dormancy_cases.find({}, {"_id": 0, "id": 1})}
        await job_customer_dormancy_scan(HARI)
        baru = [k async for k in db.customer_dormancy_cases.find({"entity_id": KANDA, "id": {"$nin": list(sebelum)}},
                                                                 {"_id": 0})]
        milik = [k for k in baru if k["owner_sales_id"] == sb["id"]]
        assert len(milik) == 3, milik   # hitungan tangan: 3 toko 60 hari milik sales baru ini
        # Sales pemegang: tepat SATU notifikasi untuk tiga tokonya.
        (ke_sb,) = await db.notifications.find({"type": "customer_dormancy_case", "recipient_user": sb["id"]},
                                               {"_id": 0}).to_list(None)
        assert ke_sb["title"] == "3 toko Anda masuk antrean toko tanpa belanja", ke_sb
        assert ke_sb["body"] == ("Belum belanja sampai batas hari: Toko Ringkas 1 PLB5, Toko Ringkas 2 PLB5, "
                                 "Toko Ringkas 3 PLB5. Manajer akan memutuskan: pertahankan, pindah sales/PT, atau lepas.")
        # Tiap pemegang `sales_force.assign` di KANDA: tepat SATU notifikasi jalan ini (bukan satu per toko).
        ringkas = await db.notifications.find({"type": "customer_dormancy_case", "entity_id": KANDA,
                                               "ref": {"$regex": "^dormancy-digest:"},
                                               "recipient_user": {"$ne": sb["id"]}}, {"_id": 0}).to_list(None)
        penerima = [n["recipient_user"] for n in ringkas]
        adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
        assert adm["id"] in penerima and len(penerima) == len(set(penerima)), penerima
        assert all(n["title"] == f"{len(baru)} toko masuk antrean toko tanpa belanja" for n in ringkas), ringkas
        assert await db.notifications.count_documents({"type": "customer_dormancy_case", "recipient_user": adm["id"],
                                                       "entity_id": KANDA}) == 1
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.tindakan_tanpa_belanja", KANDA)
