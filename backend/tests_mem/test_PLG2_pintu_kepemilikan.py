"""PLG-T2 — pintu kepemilikan tunggal `customer_ownership.pindah_pengelola` + riwayat pemilik bertanggal
(`customer_owner_history`). Lingkungan B (database tiruan); keunikan baris terbuka di MongoDB asli diuji lapis A
`backend/tests/test_bp_PLG2_riwayat_unik.py`.

Fixture: toko disisip langsung (`pembantu_plg.pelanggan`, tanpa baris riwayat seperti data lama); pindah lewat API
`POST /api/customers/{id}/reassign` (Admin seed, izin `sales_force.assign`, lintas PT). Sales = akun peran `sales`
yang ditugaskan di PT (`incentive_targets.sales_roster`: akun aktif penerima komisi yang ditugaskan di PT itu).
"""
from __future__ import annotations

import pytest

from pembantu_plg import pelanggan, riwayat
from services.book_date import tanggal_buku

KSC, KANDA = "ent_ksc", "ent_kanda"
PESAN_ALASAN = "Tulis alasan pindah (minimal 5 huruf)."


@pytest.fixture(scope="module")
async def uji(akun, kepala_admin):
    s1 = await akun("sales", entitas=(KSC,))
    s2 = await akun("sales", entitas=(KSC,))
    s3 = await akun("sales", entitas=(KSC,))
    sk = await akun("sales", entitas=(KANDA,))   # sales Kanda — bukan daftar sales KSC
    return {"s1": s1, "s2": s2, "s3": s3, "sk": sk, "adm": kepala_admin}


async def _pindah(klien, h, cid: str, sales_id: str, reason: str = "wilayah sales berubah", **kw):
    return await klien.post(f"/api/customers/{cid}/reassign", headers=h,
                            json={"assigned_sales_id": sales_id, "reason": reason, **kw})


async def _pt(db, eid: str) -> str:
    e = await db.business_entities.find_one({"id": eid}, {"_id": 0}) or {}
    return e.get("legal_name") or e.get("name") or e.get("short_name") or eid


# ═══ U1 — pindah sales menulis riwayat ═════════════════════════════════════════════════════════════════════════════
async def test_PLG2_U1_pindah_sales_menulis_riwayat(klien, db, uji):
    from services.customer_ownership import pemilik_pada
    s1, s2 = uji["s1"], uji["s2"]
    cus = await pelanggan(db, nama="Toko Satu PLG2", sales_id=s1["id"], created_at="2026-10-01",
                          sales_pic=s1["name"])
    r = await _pindah(klien, uji["adm"], cus["id"], s2["id"])
    assert r.status_code == 200, r.text
    rows = await riwayat(db, cus["id"])
    # Hitungan tangan: belum ada riwayat → baris isi_awal S1 [2026-10-01, saat pindah) tertutup (R2) + baris
    # pindah_sales S2 [saat pindah, —) terbuka = 2 baris.
    assert [(b["kind"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("isi_awal", s1["id"], False), ("pindah_sales", s2["id"], True)], rows
    assert rows[0]["valid_to"] and rows[0]["valid_to"] == rows[1]["valid_from"]
    assert rows[1]["valid_to"] is None
    assert tanggal_buku(rows[0]["valid_from"]) == "2026-10-01"
    assert rows[1]["reason"] == "wilayah sales berubah" and rows[1]["entity_id"] == KSC
    assert rows[1]["id"].startswith("coh_") and rows[1]["by_name"]
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["assigned_sales_id"], c["assigned_sales_name"]) == (s2["id"], s2["name"])
    assert [(m["sales_id"], m["role"], m["split_pct"]) for m in c["sales_team"]] == [(s2["id"], "pic", 100.0)]
    assert c["owner_since"] == rows[1]["valid_from"]
    assert "sales_pic" not in c
    hari_ini = tanggal_buku(None)
    assert (await pemilik_pada(cus["id"], "2026-10-15"))["sales_id"] == s1["id"]
    assert (await pemilik_pada(cus["id"], hari_ini))["sales_id"] == s2["id"]
    # R3 — tanggal sebelum baris paling awal → baris paling awal (bukan None)
    assert (await pemilik_pada(cus["id"], "2026-09-01"))["sales_id"] == s1["id"]
    jejak = await db.audit_logs.find_one({"action": "customer_owner_changed", "entity_id": cus["id"]}, {"_id": 0})
    assert jejak, "jejak customer_owner_changed tidak ada"
    assert (jejak["before"]["assigned_sales_id"], jejak["after"]["assigned_sales_id"]) == (s1["id"], s2["id"])


# ═══ U2 — alasan wajib ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG2_U2_alasan_wajib(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Dua PLG2", sales_id=uji["s1"]["id"])
    r = await _pindah(klien, uji["adm"], cus["id"], uji["s2"]["id"], reason="ok")   # 2 huruf < 5
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == {"code": "ALASAN_WAJIB", "message": PESAN_ALASAN}
    r = await _pindah(klien, uji["adm"], cus["id"], uji["s2"]["id"], reason="1234 !")   # 0 huruf
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "ALASAN_WAJIB")
    assert await riwayat(db, cus["id"]) == []
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == uji["s1"]["id"]


# ═══ U3 — sales tujuan bukan daftar sales PT ═══════════════════════════════════════════════════════════════════════
async def test_PLG2_U3_sales_bukan_daftar_pt(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Tiga PLG2", sales_id=uji["s1"]["id"])
    sk = uji["sk"]
    r = await _pindah(klien, uji["adm"], cus["id"], sk["id"])
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == {"code": "SALES_BUKAN_DAFTAR",
                                  "message": f"{sk['name']} bukan sales aktif di {await _pt(db, KSC)}."}
    assert await riwayat(db, cus["id"]) == []


# ═══ U4 — pelanggan digabung ditolak ═══════════════════════════════════════════════════════════════════════════════
async def test_PLG2_U4_pelanggan_digabung_ditolak(klien, db, uji):
    tujuan = await pelanggan(db, nama="Toko Induk PLG2", sales_id=uji["s1"]["id"], code="CUS-INDUK-PLG2")
    cus = await pelanggan(db, nama="Toko Gabung PLG2", sales_id=uji["s1"]["id"], status="merged",
                          merged_into=tujuan["id"])
    r = await _pindah(klien, uji["adm"], cus["id"], uji["s2"]["id"])
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "PELANGGAN_DIGABUNG"
    assert "Toko Induk PLG2 (CUS-INDUK-PLG2)" in r.json()["detail"]["message"]
    assert await riwayat(db, cus["id"]) == []


# ═══ U5 — pindah PT: titipan lama tetap di buku PT lama ════════════════════════════════════════════════════════════
async def test_PLG2_U5_pindah_pt_titipan_ikut(klien, db, uji):
    sk = uji["sk"]
    cus = await pelanggan(db, nama="Toko Lima PLG2", sales_id=uji["s1"]["id"], deposit_balance=50_000.0)
    r = await _pindah(klien, uji["adm"], cus["id"], sk["id"], to_entity_id=KANDA)
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["entity_id"] == KANDA
    assert (c["assigned_sales_id"], [m["sales_id"] for m in c["sales_team"]]) == (sk["id"], [sk["id"]])
    # Hitungan tangan: titipan lama = deposit_balance 50.000 − Σ titipan_per_pt 0 = 50.000, dibaca milik PT pemilik
    # data (KSC) → `ganti_pemilik` memindahkannya ke buku KSC di tulisan yang sama; jumlah semua PT tetap 50.000.
    assert c["titipan_per_pt"] == {KSC: 50_000.0}
    assert c["deposit_balance"] == 50_000.0
    rows = await riwayat(db, cus["id"])
    assert [(b["kind"], b["entity_id"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("isi_awal", KSC, uji["s1"]["id"], False), ("pindah_pt", KANDA, sk["id"], True)]
    assert await db.audit_logs.find_one({"action": "titipan_pindah_pemilik", "entity_id": cus["id"]})


# ═══ U6 — izin dan akses PT ════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG2_U6_izin_dan_pt(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    cus = await pelanggan(db, nama="Toko Enam PLG2", sales_id=uji["s1"]["id"])
    tanpa = await peran_tanpa_acuan({"customer": ["view"]}, label="PLG2 Tanpa Assign")
    h = await sesi(await akun(tanpa, entitas=(KSC,)), entitas=KSC)
    r = await _pindah(klien, h, cus["id"], uji["s2"]["id"])
    assert r.status_code == 403, r.text
    pengatur = await peran_tanpa_acuan({"customer": ["view"], "sales_force": ["view", "assign"]},
                                       label="PLG2 Pengatur KSC")
    h = await sesi(await akun(pengatur, entitas=(KSC,)), entitas=KSC)
    r = await _pindah(klien, h, cus["id"], uji["sk"]["id"], to_entity_id=KANDA)   # tidak ditugaskan di Kanda
    assert r.status_code == 403, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["entity_id"], c["assigned_sales_id"]) == (KSC, uji["s1"]["id"])
    assert await riwayat(db, cus["id"]) == []
    r = await _pindah(klien, h, cus["id"], uji["s2"]["id"])   # PT sendiri → boleh
    assert r.status_code == 200, r.text


# ═══ U7 — pemilik pada tanggal tanpa riwayat = pemilik kini ════════════════════════════════════════════════════════
async def test_PLG2_U7_pemilik_pada_tanpa_riwayat(db, uji):
    from services.customer_ownership import pemilik_pada, pemilik_pada_banyak
    cus = await pelanggan(db, nama="Toko Tujuh PLG2", sales_id=uji["s3"]["id"], created_at="2026-11-01")
    hasil = await pemilik_pada(cus["id"], "2026-01-01")
    assert (hasil["kind"], hasil["sales_id"]) == ("kini", uji["s3"]["id"])
    assert await pemilik_pada("cus_tidak_ada_plg2", "2026-11-01") is None
    assert await pemilik_pada_banyak([(cus["id"], "2026-11-05")]) == {(cus["id"], "2026-11-05"): uji["s3"]["id"]}


# ═══ U8 — notifikasi ke sales lama dan baru ════════════════════════════════════════════════════════════════════════
async def test_PLG2_U8_notifikasi(klien, db, uji):
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    cus = await pelanggan(db, nama="Toko Delapan PLG2", sales_id=s1)
    r = await _pindah(klien, uji["adm"], cus["id"], s2)
    assert r.status_code == 200, r.text
    for sid in (s1, s2):
        n = await db.notifications.count_documents({"type": "customer_owner_changed", "recipient_user": sid,
                                                    "ref": {"$regex": f"^{cus['id']}:"}})
        assert n == 1, (sid, n)


# ═══ U9 — lepas dari sales ═════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG2_U9_lepas(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Sembilan PLG2", sales_id=uji["s1"]["id"])
    r = await _pindah(klien, uji["adm"], cus["id"], "", reason="toko lama tidak dikunjungi")
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["assigned_sales_id"], c["assigned_sales_name"], c["sales_team"]) == ("", "", [])
    rows = await riwayat(db, cus["id"])
    assert [(b["kind"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("isi_awal", uji["s1"]["id"], False), ("lepas", "", True)]


# ═══ U10 — tim sesudah pindah: PIC = pemegang baru dengan porsi PIC lama ═══════════════════════════════════════════
async def test_PLG2_U10_tim_sesudah_pindah(klien, db, uji):
    s1, s2, s3, sk = (uji[k] for k in ("s1", "s2", "s3", "sk"))

    def tim(*anggota):
        return [{"sales_id": u["id"], "name": u["name"], "role": peran, "split_pct": porsi}
                for u, peran, porsi in anggota]

    # (a) pendamping S3 aktif di daftar KSC → tetap; PIC S2 mewarisi porsi PIC lama 60.
    a = await pelanggan(db, nama="Toko Tim A PLG2", sales_id=s1["id"], team=tim((s1, "pic", 60.0), (s3, "co", 40.0)))
    # (b) pendamping SK bukan daftar KSC → gugur, porsinya ke PIC: 60 + 40 = 100.
    b = await pelanggan(db, nama="Toko Tim B PLG2", sales_id=s1["id"], team=tim((s1, "pic", 60.0), (sk, "co", 40.0)))
    # (c) pemegang baru = pendamping lama → tidak dobel; porsinya ke PIC: 70 + 30 = 100.
    c = await pelanggan(db, nama="Toko Tim C PLG2", sales_id=s1["id"], team=tim((s1, "pic", 70.0), (s2, "co", 30.0)))
    for cus in (a, b, c):
        r = await _pindah(klien, uji["adm"], cus["id"], s2["id"])
        assert r.status_code == 200, r.text

    async def hasil(cus):
        doc = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
        return [(m["sales_id"], m["role"], m["split_pct"]) for m in doc["sales_team"]]
    assert await hasil(a) == [(s2["id"], "pic", 60.0), (s3["id"], "co", 40.0)]
    assert await hasil(b) == [(s2["id"], "pic", 100.0)]
    assert await hasil(c) == [(s2["id"], "pic", 100.0)]


# ═══ U11 — riwayat lewat rute + pemilik pada banyak tanggal ════════════════════════════════════════════════════════
async def test_PLG2_U11_rute_riwayat_dan_banyak(klien, db, uji):
    from services.customer_ownership import pemilik_pada_banyak, riwayat_pemilik
    s1, s2, s3 = uji["s1"]["id"], uji["s2"]["id"], uji["s3"]["id"]
    cus = await pelanggan(db, nama="Toko Sebelas PLG2", sales_id=s1, created_at="2026-10-01")
    assert (await _pindah(klien, uji["adm"], cus["id"], s2)).status_code == 200
    assert (await _pindah(klien, uji["adm"], cus["id"], s3, reason="pindah lagi hari ini")).status_code == 200
    rows = await riwayat_pemilik(cus["id"])
    # isi_awal S1 (tertutup) → pindah_sales S2 (tertutup, hari yang sama) → pindah_sales S3 (terbuka)
    assert [(b["kind"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("isi_awal", s1, False), ("pindah_sales", s2, False), ("pindah_sales", s3, True)]
    r = await klien.get(f"/api/customers/{cus['id']}/owner-history", headers=uji["adm"])
    assert r.status_code == 200, r.text
    assert [b["sales_id"] for b in r.json()] == [s1, s2, s3]
    hari_ini = tanggal_buku(None)
    # Dua pindah di hari yang sama: S2 berlaku [hari ini, hari ini) → tidak pernah pemilik satu hari penuh;
    # hari ini = S3.
    assert await pemilik_pada_banyak([(cus["id"], "2026-10-02"), (cus["id"], hari_ini)]) == {
        (cus["id"], "2026-10-02"): s1, (cus["id"], hari_ini): s3}


# ═══ U13 — pindah PT: sales lama tetap melihat notifikasinya (cap PT per penerima) ═════════════════════════════════
async def test_PLG2_U13_notifikasi_pindah_pt_terlihat_sales_lama(klien, db, uji, sesi):
    s1, sk = uji["s1"], uji["sk"]
    cus = await pelanggan(db, nama="Toko Tiga Belas PLG2", sales_id=s1["id"])
    r = await _pindah(klien, uji["adm"], cus["id"], sk["id"], to_entity_id=KANDA)
    assert r.status_code == 200, r.text

    async def kotak(siapa, pt):
        h = await sesi(siapa, entitas=pt)
        x = await klien.get("/api/notifications", headers=h)
        assert x.status_code == 200, x.text
        return [n for n in x.json() if n.get("type") == "customer_owner_changed"
                and str(n.get("ref") or "").startswith(f"{cus['id']}:")]
    # S1 hanya ditugaskan di KSC (PT lama) → notifikasi dicap KSC; SK hanya di Kanda (PT baru) → dicap Kanda.
    lama, baru = await kotak(s1, KSC), await kotak(sk, KANDA)
    assert [(n["recipient_user"], n["entity_id"]) for n in lama] == [(s1["id"], KSC)], lama
    assert [(n["recipient_user"], n["entity_id"]) for n in baru] == [(sk["id"], KANDA)], baru


# ═══ U14 — riwayat terikat CAS: pindah B berjalan utuh di antara CAS dan tulisan riwayat pindah A ══════════════════
async def test_PLG2_U14_riwayat_terikat_cas_saat_berselang(db, uji, monkeypatch):
    from services import customer_ownership as co
    s1, s2, s3 = uji["s1"]["id"], uji["s2"]["id"], uji["s3"]["id"]
    aktor = {"id": "user_admin_01", "name": "Budi Santoso"}
    cus = await pelanggan(db, nama="Toko Empat Belas PLG2", sales_id=s1, created_at="2026-10-01")
    asli, hasil_b, giliran = co._tulis_riwayat, {}, []

    async def sela(customer, row, **kw):
        giliran.append(row["sales_id"])
        if len(giliran) == 1:   # A (S1→S2) sudah lolos CAS; B (S2→S3) membaca sesudahnya dan berjalan utuh lebih dulu
            hasil_b["v"] = await co.pindah_pengelola(cus["id"], to_sales_id=s3, reason="pindah B menyela",
                                                     kind="pindah_sales", actor=aktor)
        await asli(customer, row, **kw)
    monkeypatch.setattr(co, "_tulis_riwayat", sela)
    hasil_a = await co.pindah_pengelola(cus["id"], to_sales_id=s2, reason="pindah A lebih dulu",
                                        kind="pindah_sales", actor=aktor)
    assert giliran == [s2, s3]   # riwayat A ditulis SESUDAH riwayat B
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["assigned_sales_id"], c["entity_id"]) == (s3, KSC)
    rows = await riwayat(db, cus["id"])
    # Hitungan tangan: isi_awal S1 [2026-10-01, A) → S2 [A, B) → S3 [B, —) terbuka; urutan valid_from = urutan CAS.
    assert [(b["kind"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("isi_awal", s1, False), ("pindah_sales", s2, False), ("pindah_sales", s3, True)], rows
    assert rows[0]["valid_to"] == rows[1]["valid_from"] == hasil_a["riwayat"]["valid_from"]
    assert rows[1]["valid_to"] == rows[2]["valid_from"] == hasil_b["v"]["riwayat"]["valid_from"]
    assert rows[2]["valid_to"] is None and [b for b in rows if b["terbuka"]] == [rows[2]]
    assert (rows[2]["sales_id"], rows[2]["entity_id"]) == (c["assigned_sales_id"], c["entity_id"])
    assert await db.audit_logs.count_documents({"action": "customer_owner_changed", "entity_id": cus["id"]}) == 2
    from services.customer_ownership import pemilik_pada
    assert (await pemilik_pada(cus["id"], "2026-10-15"))["sales_id"] == s1
    assert (await pemilik_pada(cus["id"], tanggal_buku(None)))["sales_id"] == s3


async def test_PLG2_U15_cas_menolak_potret_basi(db, uji, monkeypatch):
    """`owner_since` ikut syarat CAS: S1→S2→S1 terjadi di antara baca dan CAS pindah X (ABA; pemegang + PT sama dengan
    yang dibaca X) → pindah X ditolak 409, tidak menimpa dengan tim dari potret basi."""
    from fastapi import HTTPException
    from services import customer_ownership as co
    s1, s2, s3 = uji["s1"]["id"], uji["s2"]["id"], uji["s3"]["id"]
    aktor = {"id": "user_admin_01", "name": "Budi Santoso"}
    cus = await pelanggan(db, nama="Toko Lima Belas PLG2", sales_id=s1)
    asli, sudah = co.assert_customer_usable, []

    async def sela(customer):   # dipanggil pintu sesudah membaca pelanggan, sebelum CAS
        await asli(customer)
        if not sudah:
            sudah.append(1)
            await co.pindah_pengelola(cus["id"], to_sales_id=s2, reason="pindah pertama", kind="pindah_sales",
                                      actor=aktor)
            await co.pindah_pengelola(cus["id"], to_sales_id=s1, reason="kembali ke semula", kind="pindah_sales",
                                      actor=aktor)
    monkeypatch.setattr(co, "assert_customer_usable", sela)
    with pytest.raises(HTTPException) as galat:
        await co.pindah_pengelola(cus["id"], to_sales_id=s3, reason="pakai potret basi", kind="pindah_sales",
                                  actor=aktor)
    assert (galat.value.status_code, galat.value.detail["code"]) == (409, "GANTI_BERSAING")
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["assigned_sales_id"] == s1
    rows = await riwayat(db, cus["id"])
    assert [(b["sales_id"], b["terbuka"]) for b in rows] == [(s1, False), (s2, False), (s1, True)], rows


class _KoleksiUnik:
    """Tiruan indeks unik parsial `uq_owner_history_open` (database tiruan tidak menegakkan indeks unik parsial)."""

    def __init__(self, asli):
        self._asli = asli

    def __getattr__(self, nama):
        return getattr(self._asli, nama)

    async def insert_one(self, doc, *a, **kw):
        from pymongo.errors import DuplicateKeyError
        if doc.get("terbuka") and await self._asli.find_one({"customer_id": doc["customer_id"], "terbuka": True}):
            raise DuplicateKeyError("E11000 uq_owner_history_open (tiruan)")
        return await self._asli.insert_one(doc, *a, **kw)


class _DbUnik:
    def __init__(self, asli):
        self._asli = asli

    def __getattr__(self, nama):
        return getattr(self._asli, nama)

    def __getitem__(self, nama):
        k = self._asli[nama]
        return _KoleksiUnik(k) if nama == "customer_owner_history" else k


async def test_PLG2_U16_baris_terbuka_lama_tak_cocok_bentrok_indeks(db, uji, monkeypatch):
    """Data lama: baris terbuka pemegang kini tetapi PT-nya kosong → tutup-yang-diharapkan tidak menemukan baris, sisip
    baris baru bentrok indeks (`DuplicateKeyError`) → dirapikan: baris lama ditutup, baris baru terbuka, tanpa galat."""
    from services import customer_ownership as co
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    aktor = {"id": "user_admin_01", "name": "Budi Santoso"}
    cus = await pelanggan(db, nama="Toko Enam Belas PLG2", sales_id=s1)
    await db.customer_owner_history.insert_one({
        "id": "coh_lama_plg2_u16", "customer_id": cus["id"], "entity_id": "", "sales_id": s1, "sales_name": "",
        "valid_from": "2026-09-01T00:00:00+00:00", "valid_to": None, "terbuka": True, "kind": "impor"})
    monkeypatch.setattr(co, "db", _DbUnik(co.db))
    asli, sisip = co._rapikan, []

    async def intip(customer, s, **kw):
        sisip.append(s is not None)
        await asli(customer, s, **kw)
    monkeypatch.setattr(co, "_rapikan", intip)
    hasil = await co.pindah_pengelola(cus["id"], to_sales_id=s2, reason="pindah data lama", kind="pindah_sales",
                                      actor=aktor)
    assert sisip == [True]   # jalur bentrok indeks benar-benar dilalui
    rows = await riwayat(db, cus["id"])
    # Baris pembuka lama (impor) ada → tanpa isi_awal; impor S1 ditutup di saat pindah; S2 terbuka.
    assert [(b["kind"], b["sales_id"], b["terbuka"]) for b in rows] == [
        ("impor", s1, False), ("pindah_sales", s2, True)]
    assert rows[0]["valid_to"] == rows[1]["valid_from"] == hasil["riwayat"]["valid_from"]
    jejak = await db.audit_logs.find_one({"action": "customer_owner_changed", "entity_id": cus["id"]}, {"_id": 0})
    assert jejak and "riwayat_gagal" not in jejak["after"]


# ═══ U12 — jalur buat: buka_riwayat (dipakai Task 4) ═══════════════════════════════════════════════════════════════
async def test_PLG2_U12_buka_riwayat_jalur_buat(db, uji):
    from services.customer_ownership import buka_riwayat, pemilik_pada
    s1 = uji["s1"]
    cus = await pelanggan(db, nama="Toko Dua Belas PLG2", sales_id=s1["id"], created_at="2026-11-03")
    row = await buka_riwayat(cus, kind="buat", actor={"id": "user_admin_01", "name": "Budi Santoso"})
    assert (row["kind"], row["sales_id"], row["terbuka"], row["valid_to"]) == ("buat", s1["id"], True, None)
    assert row["valid_from"] == cus["created_at"] and row["entity_id"] == KSC
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["owner_since"] == cus["created_at"]
    assert (await buka_riwayat(cus, kind="buat", actor={}))["id"] == row["id"]   # dipanggil ulang → baris yang sama
    assert len(await riwayat(db, cus["id"])) == 1
    assert (await pemilik_pada(cus["id"], "2026-11-03"))["kind"] == "buat"
