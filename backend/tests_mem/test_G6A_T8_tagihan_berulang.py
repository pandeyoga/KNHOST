"""G6-A T8 (VB-3a; rancangan vendor biaya §5.7, §8 VB-3 U1–U7; keputusan F7, M23) — templat TAGIHAN berulang.

Templat (`recurring_templates`, `kind="tagihan"`) melahirkan DRAF tagihan biaya sekali per bulan pada hari terbitnya, lewat
job `recurring_drafts` (`recurring_template_service.lahirkan`). Draf memakai pintu tagihan biaya yang sama (ubah, ajukan,
setujui, kontrol dua orang): tidak ada yang terposting tanpa manusia.

Jaminan "satu draf per templat × periode": klaim templat (`lahir_klaim`, CAS `next_period`) → draf ber-id tetap
`vbill_rec_<sha1(templat:periode)>` + `recurring_key` (indeks unik wajib-ada di MongoDB asli) → majukan `next_period`.
Ulang, serentak, atau mati di tengah tetap satu draf; draf yang dibatalkan tidak lahir ulang.

M23 — tanggal lahir di periode yang sudah DITUTUP → draf bertanggal tanggal terbuka pertama sesudahnya, `dipindah_dari`
= tanggal semula (jejak).

Hitungan: templat sewa Rp 800.000/bulan tanpa PPN, hari terbit 5 → draf November bertanggal 2026-11-05 total
Rp 800.000; draf diubah ke Rp 900.000 lalu diajukan (≤ batas dua orang bawaan Rp 1.000.000, `min_orang` 1 → diposting
pengajunya) → jurnal Dr 6-4100 900.000 / Cr 2-1120 900.000.
"""
from __future__ import annotations

import asyncio
import datetime as dt

import pytest

from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
URL = "/api/recurring-bills"
SEWA = [{"description": "Sewa gudang bulanan", "expense_account_code": "6-4100", "amount": 800000}]
S: dict = {}


def _bulan_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()[:7]


@pytest.fixture(scope="module", autouse=True)
def _hari_ini_tetap():
    """Tinjauan akhir G6 I-1 — "hari ini" tanggal buku (WIB) dibekukan 20 Nov 2026 untuk seluruh modul: tanggal lahir
    di uji ini tertulis mati (Nov 2026–Feb 2027), dan templat bermula `_bulan_ini()`. Tanpa ini modul merah permanen
    sejak 1 Des 2026 WIB. Satu sumber "hari ini" produk = `services.book_date._sekarang` (`periodic_posting`)."""
    from services import book_date
    beku = dt.datetime(2026, 11, 20, 10, 0, tzinfo=book_date.WIB).astimezone(dt.timezone.utc)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: beku)
        yield


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin):
    if S:
        return S
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G6-A T8")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang G6A",
                                                                             "default_expense_account_code": "6-4100"})
    assert r.status_code == 200, r.text
    S.update(vid=r.json()["id"], h={**kepala_admin, "X-Entity-Id": KSC})
    return S


def _isi(s, **lain):
    return {"name": lain.pop("name", "Sewa gudang Soreang"), "vendor_id": s["vid"], "lines": lain.pop("lines", SEWA),
            "tax_mode": "non_ppn", "nominal_mode": lain.pop("nominal_mode", "tetap"),
            "hari_terbit": lain.pop("hari_terbit", 5), "mulai": lain.pop("mulai", _bulan_ini()),
            "berakhir": lain.pop("berakhir", "2027-12-31"), **lain}


async def _templat(klien, s, **lain):
    r = await klien.post(URL, headers=s["h"], json=_isi(s, **lain))
    assert r.status_code == 200, r.text
    return r.json()


async def _lahir(tgl: str):
    from services import recurring_template_service as rts
    return await rts.lahirkan(dt.date.fromisoformat(tgl))


async def _draf(db, tid):
    return await db.vendor_bills.find({"recurring_template_id": tid}, {"_id": 0}).sort("period", 1).to_list(50)


async def test_G6A_T8_U9_validasi_simpan_tanpa_tulisan(klien, db, siap):
    from core_utils import now_iso
    await db.suppliers.insert_one({"id": "sup_t8_produk", "name": "Pabrik Kain T8", "entity_id": KSC,
                                   "status": "active", "created_at": now_iso()})
    salah = [({"vendor_id": "sup_t8_produk"}, 400, "pemasok produk"),
             ({"lines": [{"description": "Kas", "expense_account_code": "1-1100", "amount": 1000}]}, 400, "akun beban"),
             ({"mulai": "2020-01"}, 400, "bulan ini"),
             ({"berakhir": ""}, 400, "berakhir"),
             ({"hari_terbit": 29}, 400, "1–28"),
             ({"nominal_mode": "kira"}, 400, "tetap"),
             ({"name": "ab"}, 400, "Nama")]
    n0 = await db.recurring_templates.count_documents({})
    for ubah, kode, kata in salah:
        r = await klien.post(URL, headers=siap["h"], json=_isi(siap, **ubah))
        assert r.status_code == kode and kata in r.text, (ubah, r.text)
    assert await db.recurring_templates.count_documents({}) == n0


async def test_G6A_T8_U1_ganda_hari_sama_satu_draf(klien, db, siap):
    t = await _templat(klien, siap, name="Sewa U1")
    assert (t["kind"], t["status"], t["next_period"], t["entity_id"]) == ("tagihan", "aktif", _bulan_ini(), KSC)
    await _lahir("2026-11-30")
    await _lahir("2026-11-30")
    rows = await _draf(db, t["id"])
    assert len(rows) == 1, rows
    d = rows[0]
    assert (d["status"], d["bill_type"], d["ap_ledger"], d["period"], d["bill_date"], d["grand_total"]) == \
        ("draft", "expense", "biaya", "2026-11", "2026-11-05", 800000.0)
    assert d["recurring_key"] == f"{t['id']}:2026-11" and d["created_by_id"] == t["created_by_id"]
    assert await db.journal_entries.count_documents({"source_id": d["id"]}) == 0   # draf belum berjurnal
    assert (await db.recurring_templates.find_one({"id": t["id"]}))["next_period"] == "2026-12"
    S["u1"] = t["id"]


async def test_G6A_T8_U2_mati_dua_bulan_dua_draf_berurutan(db, siap):
    await _lahir("2027-01-20")
    rows = await _draf(db, S["u1"])
    assert [r["period"] for r in rows] == ["2026-11", "2026-12", "2027-01"]
    assert [r["bill_date"] for r in rows] == ["2026-11-05", "2026-12-05", "2027-01-05"]
    assert (await db.recurring_templates.find_one({"id": S["u1"]}))["next_period"] == "2027-02"


async def test_G6A_T8_U3_sesudah_berakhir_tanpa_draf_dan_selesai(klien, db, siap):
    t = await _templat(klien, siap, name="Sewa U3", berakhir="2026-12-31")
    await _lahir("2027-02-10")
    assert [r["period"] for r in await _draf(db, t["id"])] == ["2026-11", "2026-12"]
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc["status"] == "selesai" and any(x.get("aksi") == "selesai" for x in doc["riwayat"])


async def test_G6A_T8_U4_draf_diubah_lalu_diajukan_jurnal_nilai_baru(klien, db, siap):
    t = await _templat(klien, siap, name="Sewa U4", nominal_mode="perkiraan")
    await _lahir("2026-11-30")
    d = (await _draf(db, t["id"]))[0]
    assert d["nominal_mode"] == "perkiraan"
    baru = [{**SEWA[0], "amount": 900000}]
    r = await klien.patch(f"/api/expense-bills/{d['id']}", headers=siap["h"], json={
        "vendor_id": siap["vid"], "supplier_invoice_no": "INV-SEWA-NOV", "bill_date": d["bill_date"], "lines": baru,
        "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{d['id']}/submit", headers=siap["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    je = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": d["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == \
        {("6-4100", 900000.0, 0.0), ("2-1120", 0.0, 900000.0)}
    ubah = next(x for x in r.json()["timeline"] if x["event"] == "edited")
    assert "800.000" in ubah["note"] and "900.000" in ubah["note"]   # nilai templat & nilai draf


async def test_G6A_T8_U5_templat_diubah_draf_lama_tetap(klien, db, siap):
    t = await _templat(klien, siap, name="Sewa U5")
    await _lahir("2026-11-30")
    r = await klien.patch(f"{URL}/{t['id']}", headers=siap["h"],
                          json={"lines": [{**SEWA[0], "amount": 950000}]})
    assert r.status_code == 200 and r.json()["versi"] == 2, r.text
    await _lahir("2026-12-06")
    rows = await _draf(db, t["id"])
    assert [r["grand_total"] for r in rows] == [800000.0, 950000.0]


async def test_G6A_T8_U6_batal_tidak_lahir_ulang_dan_jeda_tidak_menyusul(klien, db, siap):
    t = await _templat(klien, siap, name="Sewa U6")
    await _lahir("2026-11-30")
    d = (await _draf(db, t["id"]))[0]
    r = await klien.post(f"/api/expense-bills/{d['id']}/cancel", headers=siap["h"], json={"notes": "tidak jadi sewa"})
    assert r.status_code == 200, r.text
    await db.recurring_templates.update_one({"id": t["id"]}, {"$set": {"next_period": "2026-11"}})   # dipaksa ulang
    await _lahir("2026-11-30")
    assert [x["status"] for x in await _draf(db, t["id"])] == ["cancelled"]
    await db.recurring_templates.update_one({"id": t["id"]}, {"$set": {"next_period": "2026-12"}})
    assert (await klien.post(f"{URL}/{t['id']}/pause", headers=siap["h"])).status_code == 200
    await _lahir("2027-02-10")
    assert len(await _draf(db, t["id"])) == 1                                  # jeda: tidak lahir
    import services.book_date as bd
    beku = dt.datetime(2027, 2, 10, 5, 0, tzinfo=dt.timezone.utc)
    asli = bd._sekarang
    bd._sekarang = lambda: beku
    try:
        r = await klien.post(f"{URL}/{t['id']}/resume", headers=siap["h"])
    finally:
        bd._sekarang = asli
    assert r.status_code == 200 and r.json()["next_period"] == "2027-02", r.text
    lewat = next(x for x in r.json()["riwayat"] if x.get("aksi") == "lanjut")
    assert lewat["dilewati"] == ["2026-12", "2027-01"]


async def test_G6A_T8_U7_dua_pemanggil_serentak_satu_draf(klien, db, siap):
    from services import recurring_template_service as rts
    t = await _templat(klien, siap, name="Sewa U7")
    hari = dt.date(2026, 12, 20)
    await asyncio.gather(rts.lahirkan(hari), rts.lahirkan(hari), rts.lahirkan(hari))
    assert [r["period"] for r in await _draf(db, t["id"])] == ["2026-11", "2026-12"]


async def test_G6A_T8_U8_periode_tertutup_dipindah_ke_tanggal_terbuka(klien, db, siap):
    from pembantu import tutup_periode
    t = await _templat(klien, siap, name="Sewa U8")
    await tutup_periode(KSC, "2026-11")
    try:
        await _lahir("2026-12-10")
        rows = await _draf(db, t["id"])
        assert [(r["period"], r["bill_date"], r.get("dipindah_dari", "")) for r in rows] == \
            [("2026-11", "2026-12-01", "2026-11-05"), ("2026-12", "2026-12-05", "")]
        assert "dipindah" in rows[0]["timeline"][0]["note"]
    finally:
        await db.period_closings.delete_many({"entity_id": KSC, "period_key": "2026-11"})


async def test_G6A_T8_U11_ubah_jenis_pemasok_ditahan_templat_berjalan(klien, siap):
    """Rancangan §5.1 — ubah jenis vendor ditolak selama templat tagihan berulangnya masih berjalan."""
    r = await klien.get(f"/api/suppliers/{siap['vid']}/vendor-kind/preview", headers=siap["h"], params={"to": "produk"})
    assert r.status_code == 200, r.text
    assert any(p["jenis"] == "templat_berulang" for p in r.json()["penahan"]), r.json()
    r = await klien.post(f"/api/suppliers/{siap['vid']}/vendor-kind", headers=siap["h"],
                         json={"vendor_kind": "produk", "reason": "uji G6-A T8 ubah jenis"})
    assert r.status_code == 409 and "templat tagihan berulang" in r.text, r.text


async def test_G6A_T8_U10_izin_dan_pembanding_orang_kedua(klien, db, siap, peran_tanpa_acuan, peran_manajer_kosong,
                                                         akun, sesi):
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update", "approve"]}, label="Templat Biaya T8")
    pembuat = await akun(rid, entitas=(KSC,))
    h = await sesi(pembuat, entitas=KSC)
    r = await klien.post(URL, headers=h, json=_isi(siap, name="Listrik U10"))
    assert r.status_code == 200, r.text
    t = r.json()
    assert (await klien.get(URL, headers=h)).status_code == 200
    h_kosong = await sesi(await akun(await peran_manajer_kosong(), entitas=(KSC,)), entitas=KSC)
    assert (await klien.get(URL, headers=h_kosong)).status_code == 403
    assert (await klien.post(URL, headers=h_kosong, json=_isi(siap, name="Listrik X"))).status_code == 403
    await _lahir("2026-11-30")
    d = (await _draf(db, t["id"]))[0]
    from services import expense_bill_service as ebs
    assert pembuat["id"] in ebs.pengaju(d)                     # pembuat templat = pembanding orang kedua
    await resolver.set_value("kontrol.tagihan_biaya.min_orang", "2", scope_type="entity", scope_id=KSC,
                             reason="uji G6-A T8 dua orang")
    try:
        r = await klien.post(f"/api/expense-bills/{d['id']}/submit", headers=siap["h"])
        assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
        r = await klien.post(f"/api/expense-bills/{d['id']}/approve", headers=h)
        assert r.status_code == 403, r.text
    finally:
        await resolver.clear_layer("kontrol.tagihan_biaya.min_orang", scope_type="entity", scope_id=KSC,
                                   reason="pulihkan uji")


def _palsu_sisip(monkeypatch, db, *, pola: dict, menang: bool = False):
    """`vendor_bills.insert_one` draf berulang melempar DuplicateKeyError ber-`keyPattern` `pola`; `menang` = dokumen
    pemenang (pemanggil serentak) sudah tersimpan lebih dulu."""
    from pymongo.errors import DuplicateKeyError
    kelas = type(db.vendor_bills)
    asli = kelas.insert_one

    async def palsu(self, doc, *a, **k):
        if getattr(self, "name", "") == "vendor_bills" and doc.get("recurring_key"):
            if menang:
                await asli(self, dict(doc), *a, **k)
            idx = "_".join(f"{f}_1" for f in pola)
            raise DuplicateKeyError(f"E11000 duplicate key error collection: vendor_bills index: {idx}", 11000,
                                    {"keyPattern": pola, "errmsg": "E11000"})
        return await asli(self, doc, *a, **k)
    monkeypatch.setattr(kelas, "insert_one", palsu)


async def test_G6A_T8_U12_duplikat_selain_kunci_berulang_tidak_memajukan_periode(klien, db, siap, monkeypatch):
    """Putaran perbaikan 1 (T8 I-1, probe a2 P3) — sisip draf gagal karena indeks unik LAIN (nomor tagihan kembar,
    penghitung tertinggal sesudah pulih data) → templat TIDAK maju, tidak ada riwayat "lahir" dengan dokumen fiktif,
    `terakhir_gagal` tercatat; sesudah penyebabnya hilang draf lahir pada pemanggilan berikutnya."""
    t = await _templat(klien, siap, name="Sewa U12")
    _palsu_sisip(monkeypatch, db, pola={"bill_number": 1})
    await _lahir("2026-11-30")
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc["next_period"] == "2026-11", doc["next_period"]
    assert not any(x.get("aksi") == "lahir" for x in doc.get("riwayat") or [])
    assert "bill_number" in doc["terakhir_gagal"]["alasan"] and "lahir_klaim" not in doc
    assert await _draf(db, t["id"]) == []
    monkeypatch.undo()
    await _lahir("2026-11-30")
    assert [r["period"] for r in await _draf(db, t["id"])] == ["2026-11"]
    assert (await db.recurring_templates.find_one({"id": t["id"]}))["next_period"] == "2026-12"


async def test_G6A_T8_U13_duplikat_kunci_berulang_pemenang_dipakai(klien, db, siap, monkeypatch):
    """Pemanggil serentak sudah menyimpan draf periode itu (duplikat `recurring_key`) → draf pemenang dipakai, satu
    draf, templat maju."""
    t = await _templat(klien, siap, name="Sewa U13")
    _palsu_sisip(monkeypatch, db, pola={"recurring_key": 1}, menang=True)
    await _lahir("2026-11-30")
    rows = await _draf(db, t["id"])
    assert [r["period"] for r in rows] == ["2026-11"]
    doc = await db.recurring_templates.find_one({"id": t["id"]}, {"_id": 0})
    assert doc["next_period"] == "2026-12"
    assert [x.get("dokumen_id") for x in doc["riwayat"] if x.get("aksi") == "lahir"] == [rows[0]["id"]]
