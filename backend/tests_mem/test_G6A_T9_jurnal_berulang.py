"""G6-A T9 (VB-3b; rancangan vendor biaya §5.7 "Draf jurnal", §8 VB-3 U5; keputusan F2, F7, M19, M23; 09-NL-07) — templat
JURNAL berulang, pengingat akhir templat, dan butir tutup buku `draf_berulang`.

Templat jurnal (`kind="jurnal"`, izin `accounting.*`) melahirkan usulan jurnal berstatus BARU `draft` di
`journal_proposals` (bertanggal akhir periode, K-13 `periodic_posting.journal_date`). Draf bisa diubah pemegang
`accounting.create`, lalu disetujui lewat pintu usulan jurnal yang ada (kontrol `kontrol.jurnal_manual.*`; pembanding =
pembuat templat + pengubah draf). Isi templat diperiksa `create_manual_entry(hanya_periksa=True)`: akun kontrol & akun
rekening ditolak; Hutang Biaya 2-1120 ditolak dengan kalimat yang mengarah ke Tagihan Berulang.

M19 — sewa dibayar di muka dibebankan bulanan: Dr 6-4100 Beban / Cr 1-1400 Uang muka & biaya dibayar dimuka
Rp 500.000 per bulan (akun dipilih Finance di baris templat, tidak ditebak).

Pengingat: pengaturan `tagihan_biaya.pengingat_akhir_templat_hari` (bawaan 30; 0 = tanpa pengingat; per PT) → satu
pemberitahuan ke pembuat templat bila tanggal berakhir ≤ n hari lagi.
"""
from __future__ import annotations

import datetime as dt

import pytest

from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
URL = "/api/recurring-journals"
KUNCI = "tagihan_biaya.pengingat_akhir_templat_hari"
BARIS = [{"account_code": "6-4100", "debit": 500000, "credit": 0, "description": "Beban sewa bulan ini"},
         {"account_code": "1-1400", "debit": 0, "credit": 500000, "description": "Sewa dibayar di muka"}]
S: dict = {}


def _bulan_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()[:7]


@pytest.fixture(scope="module", autouse=True)
def _hari_ini_tetap():
    """Tinjauan akhir G6 I-1 — "hari ini" tanggal buku (WIB) dibekukan 20 Nov 2026 untuk seluruh modul: tanggal lahir
    di uji ini tertulis mati (Nov 2026–Jan 2027, `berakhir` 2027-01-10), dan templat bermula `_bulan_ini()`. Tanpa ini
    modul merah permanen sejak 1 Des 2026 WIB (U5 sejak 10 Jan 2027). Satu sumber "hari ini" produk =
    `services.book_date._sekarang` (`periodic_posting`)."""
    from services import book_date
    beku = dt.datetime(2026, 11, 20, 10, 0, tzinfo=book_date.WIB).astimezone(dt.timezone.utc)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: beku)
        yield


def _isi(**lain):
    return {"name": lain.pop("name", "Amortisasi sewa kantor"), "description": "Amortisasi sewa dibayar di muka",
            "lines": lain.pop("lines", BARIS), "hari_terbit": lain.pop("hari_terbit", 25),
            "mulai": lain.pop("mulai", _bulan_ini()), "berakhir": lain.pop("berakhir", ""), **lain}


async def _lahir(tgl: str):
    from services import recurring_template_service as rts
    return await rts.lahirkan(dt.date.fromisoformat(tgl))


async def _draf(db, tid):
    return await db.journal_proposals.find({"recurring_template_id": tid}, {"_id": 0}).sort("period", 1).to_list(20)


@pytest.fixture(scope="module")
async def h(kepala_admin):
    return {**kepala_admin, "X-Entity-Id": KSC}


async def test_G6A_T9_U2_isi_templat_ditolak(klien, db, h):
    salah = [([{"account_code": "6-4100", "debit": 1000, "credit": 0}, {"account_code": "1-1200", "debit": 0,
                                                                      "credit": 1000}], "akun kontrol"),
             ([{"account_code": "6-4100", "debit": 1000, "credit": 0}, {"account_code": "2-1120", "debit": 0,
                                                                      "credit": 1000}], "Tagihan Berulang"),
             ([{"account_code": "6-4100", "debit": 1000, "credit": 0}, {"account_code": "1-1400", "debit": 0,
                                                                      "credit": 900}], "seimbang")]
    n0 = await db.recurring_templates.count_documents({})
    for lines, kata in salah:
        r = await klien.post(URL, headers=h, json=_isi(lines=lines))
        assert r.status_code == 400 and kata in r.text, (lines, r.text)
    assert await db.recurring_templates.count_documents({}) == n0


async def test_G6A_T9_U2b_isi_templat_akun_rekening_ditolak(klien, db, h):
    """Putaran perbaikan 1 (minor T9) — kasus akun rekening brief U2: akun bagan ber-`bank_account_id` (sub-akun rekening
    Kas & Bank 1) ditolak 400 berkalimat yang sama dengan jurnal manual, tanpa templat tersimpan; saat disimpan maupun
    saat diubah."""
    from services import cash_account_mode as mode
    rek = {"id": "rek_g6a_t9", "name": "BCA G6A T9", "entity_id": KSC, "account_type": "bank",
           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0}
    await db.bank_accounts.insert_one(dict(rek))
    kode = await mode.buat_subakun(rek)
    assert (await db.gl_accounts.find_one({"code": kode}, {"_id": 0}))["bank_account_id"] == rek["id"]
    lines = [{"account_code": "6-4100", "debit": 1000, "credit": 0},
             {"account_code": kode, "debit": 0, "credit": 1000}]
    n0 = await db.recurring_templates.count_documents({})
    r = await klien.post(URL, headers=h, json=_isi(name="Rekening U2b", lines=lines))
    assert r.status_code == 400, r.text
    assert f"Akun {kode} adalah akun rekening BCA G6A T9" in r.json()["detail"], r.text
    assert await db.recurring_templates.count_documents({}) == n0
    r = await klien.post(URL, headers=h, json=_isi(name="Rekening U2b sah"))
    assert r.status_code == 200, r.text
    r = await klien.patch(f"{URL}/{r.json()['id']}", headers=h, json={"lines": lines})
    assert r.status_code == 400 and "akun rekening" in r.text, r.text


async def test_G6A_T9_U1_U3_draf_jurnal_akhir_periode_satu_kali(klien, db, h):
    r = await klien.post(URL, headers=h, json=_isi())
    assert r.status_code == 200, r.text
    t = r.json()
    assert (t["kind"], t["total"], t["berakhir"]) == ("jurnal", 500000.0, "")
    await _lahir("2026-11-30")
    await _lahir("2026-11-30")
    rows = await _draf(db, t["id"])
    assert len(rows) == 1, rows
    d = rows[0]
    assert (d["status"], d["period"], d["payload"]["date"], d["total_debit"], d["proposed_by_id"]) == \
        ("draft", "2026-11", "2026-11-30", 500000.0, t["created_by_id"])
    assert [(ln["account_code"], ln["debit"], ln["credit"]) for ln in d["payload"]["lines"]] == \
        [("6-4100", 500000.0, 0.0), ("1-1400", 0.0, 500000.0)]
    assert await db.journal_entries.count_documents({"description": {"$regex": "Amortisasi"}}) == 0
    # Draf TIDAK masuk antrean "menunggu orang kedua" (Persetujuan Saya hanya untuk usulan `pending`).
    r = await klien.get("/api/gl/journal-proposals", headers=h, params={"status": "draft"})
    assert r.status_code == 200 and any(x["id"] == d["id"] for x in r.json()["items"])
    S["t1"], S["d1"] = t, d


async def test_G6A_T9_U4_ubah_draf_lalu_setujui_dua_orang(klien, db, h, peran_tanpa_acuan, akun, sesi):
    rid = await peran_tanpa_acuan({"accounting": ["view", "create"]}, label="Jurnal Berulang T9")
    pembuat = await akun(rid, entitas=(KSC,))
    hp = await sesi(pembuat, entitas=KSC)
    r = await klien.post(URL, headers=hp, json=_isi(name="Akrual listrik T9", hari_terbit=20))
    assert r.status_code == 200, r.text
    t = r.json()
    await _lahir("2026-11-30")
    d = (await _draf(db, t["id"]))[0]
    baru = [{**BARIS[0], "debit": 550000}, {**BARIS[1], "credit": 550000}]
    r = await klien.patch(f"/api/gl/journal-proposals/{d['id']}", headers=h,
                          json={"date": d["payload"]["date"], "description": "Akrual listrik November", "lines": baru})
    assert r.status_code == 200 and r.json()["total_debit"] == 550000.0, r.text
    await resolver.set_value("kontrol.jurnal_manual.min_orang", "2", scope_type="entity", scope_id=KSC,
                             reason="uji G6-A T9 dua orang")
    try:
        r = await klien.post(f"/api/gl/journal-proposals/{d['id']}/approve", headers=hp)
        assert r.status_code == 403, r.text                                  # pembuat templat
        rid2 = await peran_tanpa_acuan({"accounting": ["view", "create"]}, label="Penyetuju Jurnal T9")
        h2 = await sesi(await akun(rid2, entitas=(KSC,)), entitas=KSC)
        r = await klien.post(f"/api/gl/journal-proposals/{d['id']}/approve", headers=h2)
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await resolver.clear_layer("kontrol.jurnal_manual.min_orang", scope_type="entity", scope_id=KSC,
                                   reason="pulihkan uji")
    je = r.json()["journal"]
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == \
        {("6-4100", 550000.0, 0.0), ("1-1400", 0.0, 550000.0)}
    assert str(je["date"])[:10] == "2026-11-30" and je.get("approved_by")


async def test_G6A_T9_U5_pengingat_akhir_templat(klien, db, h):
    # Putaran t1_config: global → terbaca; lapisan PT → hanya PT itu; nilai tak sah → 400.
    for body, kode in (({"key": KUNCI, "value": 45, "scope_type": "global", "scope_id": ""}, 200),
                       ({"key": KUNCI, "value": 0, "scope_type": "entity", "scope_id": KANDA}, 200),
                       ({"key": KUNCI, "value": "x", "scope_type": "global", "scope_id": ""}, 400)):
        r = await klien.put("/api/config/values", headers=h, json={"items": [{**body, "reason": "uji G6-A T9"}]})
        assert r.status_code == kode, r.text
    assert await resolver.value_of(KUNCI, {"entity_id": KSC}) == 45
    assert await resolver.value_of(KUNCI, {"entity_id": KANDA}) == 0
    r = await klien.post(URL, headers=h, json=_isi(name="Sewa berakhir T9", berakhir="2027-01-10", hari_terbit=28))
    t = r.json()
    await _lahir("2026-11-30")     # 2027-01-10 − 2026-11-30 = 41 hari ≤ 45 → ingatkan
    await _lahir("2026-12-01")     # tetap satu
    n = await db.notifications.count_documents({"ref": f"recurring_end_soon:{t['id']}"})
    assert n == 1
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc.get("pengingat_akhir_at")
    hk = {**h, "X-Entity-Id": KANDA}
    r = await klien.post(URL, headers=hk, json=_isi(name="Sewa Kanda T9", berakhir="2027-01-10", hari_terbit=28))
    assert r.status_code == 200, r.text
    await _lahir("2026-11-30")
    assert await db.notifications.count_documents({"ref": f"recurring_end_soon:{r.json()['id']}"}) == 0


async def test_G6A_T9_U6_butir_tutup_buku_draf_berulang(klien, h):
    r = await klien.get("/api/finance/closing/checklist", headers=h,
                        params={"period_type": "month", "period_key": "2026-11", "entity_id": KSC})
    it = next(x for x in r.json()["items"] if x["key"] == "draf_berulang")
    assert it["status"] == "warning" and it["value"] >= 1, it
    assert S["d1"]["id"] in str(it["rincian"]) or "Amortisasi sewa kantor" in it["detail"], it
    r = await klien.get("/api/finance/closing/checklist", headers=h,
                        params={"period_type": "month", "period_key": "2026-09", "entity_id": KSC})
    it = next(x for x in r.json()["items"] if x["key"] == "draf_berulang")
    assert it["status"] == "ok" and it["value"] == 0, it


async def test_G6A_T9_U7_izin_jurnal_berulang(klien, peran_manajer_kosong, akun, sesi):
    h0 = await sesi(await akun(await peran_manajer_kosong(), entitas=(KSC,)), entitas=KSC)
    assert (await klien.get(URL, headers=h0)).status_code == 403
    assert (await klien.post(URL, headers=h0, json=_isi(name="X T9"))).status_code == 403


async def test_G6A_T9_U8_duplikat_selain_kunci_berulang_tidak_memajukan_periode(klien, db, h, monkeypatch):
    """Putaran perbaikan 1 (minor T9, pola T8 I-1) — sisip draf usulan gagal karena indeks unik selain kunci draf →
    templat tidak maju, tanpa riwayat "lahir"; duplikat `recurring_key` dengan pemenang tersimpan → pemenang dipakai."""
    from pymongo.errors import DuplicateKeyError
    r = await klien.post(URL, headers=h, json=_isi(name="Amortisasi U8"))
    assert r.status_code == 200, r.text
    t = r.json()
    kelas = type(db.journal_proposals)
    asli = kelas.insert_one
    pola = {"pola": {"number": 1}, "menang": False}

    async def palsu(self, doc, *a, **k):
        if getattr(self, "name", "") == "journal_proposals" and doc.get("recurring_key"):
            if pola["menang"]:
                await asli(self, dict(doc), *a, **k)
            raise DuplicateKeyError("E11000 duplicate key error", 11000, {"keyPattern": pola["pola"]})
        return await asli(self, doc, *a, **k)
    monkeypatch.setattr(kelas, "insert_one", palsu)
    await _lahir("2026-11-30")
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc["next_period"] == _bulan_ini() and doc.get("terakhir_gagal")
    assert not any(x.get("aksi") == "lahir" for x in doc.get("riwayat") or []) and await _draf(db, t["id"]) == []
    pola.update(pola={"recurring_key": 1}, menang=True)
    await _lahir("2026-11-30")
    rows = await _draf(db, t["id"])
    assert len(rows) == 1
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc["next_period"] > _bulan_ini()
    assert [x.get("dokumen_id") for x in doc["riwayat"] if x.get("aksi") == "lahir"] == [rows[0]["id"]]
