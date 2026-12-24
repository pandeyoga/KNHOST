"""G3-B T1 — pembaca umum "nilai pada tanggal X" + nilai awal dari penyimpanan lama (rencana
`docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`; audit 29 Nov 05 §D, §E-2; 00 §(c) c7 butir 3).

Mekanisme diuji dengan kunci contoh yang DIJADIKAN bertanggal di dalam uji (monkeypatch entri registry, dipulihkan
sesudahnya) supaya terpisah dari konversi kunci nyata (T3–T6). Fixture: baris `system_settings` dan `config_values`
disisipkan langsung (fixture, bukan alur).

Hitungan tangan:
- U3: grup lama 11 % (penyimpanan lama), PT KSC lama 10 %; jadwal grup 13 % mulai 1 Jan 2027.
  · tanpa PT: 31 Des 2026 → 11 (nilai awal), 2 Jan 2027 → 13; sesudah jadwal diterapkan, 31 Des 2026 tetap 11.
  · PT KSC: 10 di kedua tanggal (nilai khusus PT menang atas grup, sama dengan hari ini).
- U4: baris tercatat pertama 1 Jun 2025 (12, sebelumnya 11 dari penyimpanan lama) → 1 Jan 2025 → 11; 1 Jul 2025 → 12.
"""
from __future__ import annotations

import datetime as _dt
from datetime import timedelta, timezone

import pytest

import config_registry as registry
from pembantu import awal_bulan_mendatang
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

WIB = timezone(timedelta(hours=7))
KSC = "ent_ksc"
PPN = "tax.ppn_rate"


def _jadikan_bertanggal(monkeypatch, key: str, awal: bool = True) -> None:
    entry = registry.require(key)
    monkeypatch.setitem(entry, "bertanggal", True)
    monkeypatch.setitem(entry, "awal_dari_lama", awal)


async def _bersihkan(db, *keys: str) -> None:
    await db.config_values.delete_many({"key": {"$in": list(keys)}})


async def _set_lama(db, scope: str, path: str, value) -> None:
    await db.system_settings.update_one({"scope": scope}, {"$set": {path: value}}, upsert=True)


async def _unset_lama(db, scope: str, path: str) -> None:
    await db.system_settings.update_one({"scope": scope}, {"$unset": {path: ""}})


# ── U1 — satu cara mengubah "tanggal dokumen" menjadi titik baca ─────────────────────────────────────────────────────
def test_G3B_T1_U1_saat_tanggal():
    hari = resolver.saat_tanggal("2026-12-31")
    assert hari == _dt.datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=WIB)
    assert resolver.saat_tanggal("2026-12") == _dt.datetime(2026, 12, 31, 23, 59, 59, tzinfo=WIB)
    assert resolver.saat_tanggal("2026-02") == _dt.datetime(2026, 2, 28, 23, 59, 59, tzinfo=WIB)
    t = _dt.datetime(2026, 5, 1, 3, 0, tzinfo=timezone.utc)
    assert resolver.saat_tanggal(t) == t
    assert resolver.saat_tanggal(_dt.date(2026, 12, 31)) == hari
    assert resolver.saat_tanggal("2026-12-31T08:00:00+07:00") == _dt.datetime(2026, 12, 31, 1, 0, tzinfo=timezone.utc)
    now = _dt.datetime.now(timezone.utc)
    assert abs((resolver.saat_tanggal(None) - now).total_seconds()) < 5
    assert abs((resolver.saat_tanggal("") - now).total_seconds()) < 5
    with pytest.raises(ValueError):
        resolver.saat_tanggal("bukan tanggal")


# ── U2 — kunci bertanggal dibaca pada tanggal itu; kunci tidak bertanggal dibaca SEKARANG ─────────────────────────────
async def test_G3B_T1_U2_bertanggal_pada_tanggal_tidak_bertanggal_sekarang(aplikasi, db):
    dated, biasa = "hr.pph21.biaya_jabatan_pct", "kas.opname_kas_besar_hari"
    await _bersihkan(db, dated, biasa)
    assert registry.require(dated)["bertanggal"] and not registry.require(biasa)["bertanggal"]
    await resolver.set_value(dated, 6.0, reason="uji G3-B", effective_from="2027-01-01")
    await resolver.set_value(biasa, 30, reason="uji G3-B", effective_from="2099-01-01")
    hasil = await resolver.nilai_pada_banyak([dated, biasa], {}, "2026-12-31")
    assert hasil[dated]["value"] == registry.default_of(dated)
    assert hasil[biasa]["value"] == registry.default_of(biasa)
    nanti = await resolver.nilai_pada_banyak([dated, biasa], {}, "2099-12-31")
    assert nanti[dated]["value"] == 6.0
    # kunci tidak bertanggal: nilai SEKARANG (jadwal 2099 belum berlaku hari ini), bukan nilai pada 2099
    assert nanti[biasa]["value"] == registry.default_of(biasa)
    assert await resolver.nilai_pada(dated, {}, "2027-01-01") == 6.0
    await _bersihkan(db, dated, biasa)


# ── U3 — kunci lama yang dijadikan bertanggal: nilai lama = nilai awal lapisannya ────────────────────────────────────
async def test_G3B_T1_U3_nilai_lama_berlaku_sejak_awal(aplikasi, db, monkeypatch):
    _jadikan_bertanggal(monkeypatch, PPN)
    await _bersihkan(db, PPN)
    await _set_lama(db, "global", PPN, 11.0)
    await _set_lama(db, KSC, PPN, 10.0)
    try:
        # sekarang = perilaku hari ini (tanpa baris): grup 11, PT KSC 10
        assert await resolver.nilai_pada(PPN, {}, None) == 11.0
        assert await resolver.nilai_pada(PPN, {"entity_id": KSC}, None) == 10.0
        res = await resolver.resolve(PPN, {"entity_id": KSC})
        assert res["value"] == 10.0 and res["source_layer"] == "entity"
        # jadwal grup 13 % mulai 1 Jan 2027
        await resolver.set_value(PPN, 13.0, reason="uji G3-B tarif baru", effective_from="2027-01-01")
        assert await resolver.nilai_pada(PPN, {}, "2026-12-31") == 11.0
        assert await resolver.nilai_pada(PPN, {}, "2027-01-02") == 13.0
        assert await resolver.nilai_pada(PPN, {"entity_id": KSC}, "2026-12-31") == 10.0
        assert await resolver.nilai_pada(PPN, {"entity_id": KSC}, "2027-01-02") == 10.0

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        doc = await db.system_settings.find_one({"scope": "global"}, {"_id": 0})
        assert doc["tax"]["ppn_rate"] == 11.0          # tidak diproyeksikan: penyimpanan lama tetap nilai awal
        assert await resolver.nilai_pada(PPN, {}, "2026-12-31") == 11.0
        assert await resolver.nilai_pada(PPN, {}, "2027-03-01") == 13.0
    finally:
        await _bersihkan(db, PPN)
        await _set_lama(db, "global", PPN, registry.default_of(PPN))
        await _unset_lama(db, KSC, PPN)


# ── U4 — nilai awal sesudah perubahan tercatat = nilai SEBELUM perubahan pertama ──────────────────────────────────────
async def test_G3B_T1_U4_nilai_awal_dari_baris_pertama(aplikasi, db, monkeypatch):
    _jadikan_bertanggal(monkeypatch, PPN)
    await _bersihkan(db, PPN)
    await _set_lama(db, "global", PPN, 12.0)        # hasil proyeksi baris 1 Jun 2025 (sebelum kunci bertanggal)
    await db.config_values.insert_one({
        "id": "cfgv_g3b_u4", "key": PPN, "scope_type": "global", "scope_id": "", "value": 12.0,
        "prev_value": 11.0, "prev_source_layer": "legacy_global", "effective_from": "2025-06-01T00:00:00+07:00",
        "effective_to": "", "reason": "fixture", "changed_by": "fixture", "changed_by_id": "", "approved_by": "",
        "risk": "high", "changed_at": "2025-06-01T00:00:00+00:00", "created_at": "2025-06-01T00:00:00+00:00",
        "applied_at": "2025-06-01T00:00:00+00:00"})
    try:
        assert await resolver.nilai_pada(PPN, {}, "2025-01-01") == 11.0
        assert await resolver.nilai_pada(PPN, {}, "2025-07-01") == 12.0
        assert await resolver.nilai_pada(PPN, {}, None) == 12.0
        # baris pertama yang sebelumnya bawaan sistem (tidak ada nilai lama) → tanpa nilai awal: bawaan
        await db.config_values.update_one({"id": "cfgv_g3b_u4"}, {"$set": {"prev_source_layer": "code_default"}})
        assert await resolver.nilai_pada(PPN, {}, "2025-01-01") == registry.default_of(PPN)
    finally:
        await _bersihkan(db, PPN)
        await _set_lama(db, "global", PPN, registry.default_of(PPN))


# ── U5 — "Ikuti nilai grup" pada kunci bertanggal tidak menghapus riwayat ─────────────────────────────────────────────
async def test_G3B_T1_U5_cabut_nilai_pt_tidak_menghapus_masa_lalu(aplikasi, db, monkeypatch):
    _jadikan_bertanggal(monkeypatch, PPN)
    await _bersihkan(db, PPN)
    await _set_lama(db, "global", PPN, 12.0)
    await _set_lama(db, KSC, PPN, 10.0)
    try:
        lalu = _dt.datetime.now(timezone.utc) - timedelta(days=30)
        await resolver.clear_layer(PPN, scope_type="entity", scope_id=KSC, actor="uji", reason="uji G3-B cabut")
        assert await resolver.nilai_pada(PPN, {"entity_id": KSC}, None) == 12.0
        assert await resolver.nilai_pada(PPN, {"entity_id": KSC}, lalu) == 10.0
        ent = await db.system_settings.find_one({"scope": KSC}, {"_id": 0}) or {}
        assert (ent.get("tax") or {}).get("ppn_rate") == 10.0     # nilai awal tidak dihapus
    finally:
        await _bersihkan(db, PPN)
        await _unset_lama(db, KSC, PPN)


# ── U6 — pembaca dokumen lama ikut nilai resolver untuk jalur bertanggal ─────────────────────────────────────────────
async def test_G3B_T1_U6_dokumen_lama_ditimpa_nilai_bertanggal(aplikasi, db, monkeypatch):
    from services import hr_service
    from services.config_service import get_effective_settings
    _jadikan_bertanggal(monkeypatch, PPN)
    kes = "hr.bpjs.kes_rate_employee"
    _jadikan_bertanggal(monkeypatch, kes)
    await _bersihkan(db, PPN, kes)
    await _set_lama(db, "global", PPN, 12.0)
    try:
        await resolver.set_value(PPN, 13.0, reason="uji G3-B", effective_from="2020-01-01")
        assert (await db.system_settings.find_one({"scope": "global"}))["tax"]["ppn_rate"] == 12.0
        assert (await get_effective_settings(None))["tax"]["ppn_rate"] == 13.0
        assert (await get_effective_settings(KSC))["tax"]["ppn_rate"] == 13.0
        sejak = awal_bulan_mendatang()   # belum tiba: nilai hari ini (baris terakhir) masih nilai lama
        await resolver.set_value(kes, 2.0, reason="uji G3-B", effective_from=sejak.isoformat())
        sebelum = (sejak - _dt.timedelta(days=1)).isoformat()
        assert (await hr_service.get_hr_settings(KSC, at=sebelum))["bpjs"]["kes_rate_employee"] == 1.0
        assert (await hr_service.get_hr_settings(KSC, at=sejak.isoformat()))["bpjs"]["kes_rate_employee"] == 2.0
        assert (await hr_service.get_hr_settings(KSC))["bpjs"]["kes_rate_employee"] == 1.0
    finally:
        await _bersihkan(db, PPN, kes)
        await _set_lama(db, "global", PPN, registry.default_of(PPN))


# ── U7 — nilai awal dari penyimpanan lama hanya untuk kunci bertanggal ───────────────────────────────────────────────
def test_G3B_T1_U7_awal_dari_lama_wajib_bertanggal():
    with pytest.raises(ValueError, match="awal_dari_lama"):
        registry.E("g3b.uji_tidak_sah", group="pajak-pembukuan", section="pajak", label="Uji", help="Uji.",
                   impact="Uji.", type="int", default=0, min=0, max=1, unit="kali", consumers=("x.py:y",),
                   permission=("settings", "manage"), scopes=("global",), bertanggal=False, awal_dari_lama=True)
    assert registry.get("g3b.uji_tidak_sah") is None


# ── U8 (perbaikan putaran 1, C1) — tulisan mundur tidak berurutan tidak menulis ulang masa lalu ─────────────────────
# Nilai awal lapisan = nilai SEBELUM tulisan pertama yang DICATAT (urut `created_at`), bukan baris yang berlaku paling
# awal: `prev_value` dicatat saat menulis, jadi baris mundur yang ditulis belakangan membawa nilai tulisan sebelumnya.
# Hitungan: dokumen HR lama Kesehatan karyawan 1,0 %; tulis 2,0 berlaku 1 Nov 2026; lalu 3,0 berlaku 1 Okt 2026 →
#   Sep 1,0 (dulu menjadi 2,0) · Okt 3,0 · Nov 2,0. Koreksi tanggal (nilai sama 4,5: 1 Nov lalu 1 Okt) → Sep 4,0,
#   Okt 4,5. Jadwal 2099 lalu tulisan mundur 1 Agt → Jul 4,0 · Agt 5,0 · 2099 6,0.
async def test_G3B_T1_U8_tulisan_mundur_tidak_berurutan(aplikasi, db):
    kes, er = "hr.bpjs.kes_rate_employee", "hr.bpjs.kes_rate_employer"
    assert registry.require(kes)["awal_dari_lama"] and registry.require(er)["awal_dari_lama"]
    await _bersihkan(db, kes, er)
    await _set_lama(db, "hr", "bpjs.kes_rate_employee", 1.0)
    await _set_lama(db, "hr", "bpjs.kes_rate_employer", 4.0)
    try:
        await resolver.set_value(kes, 2.0, reason="uji G3-B tulisan 1", effective_from="2026-11-01T00:00:00+07:00")
        assert await resolver.nilai_pada(kes, {}, "2026-09-30") == 1.0
        await resolver.set_value(kes, 3.0, reason="uji G3-B tulisan 2 mundur",
                                 effective_from="2026-10-01T00:00:00+07:00")
        assert [await resolver.nilai_pada(kes, {}, t) for t in ("2026-09-30", "2026-10-31", "2026-11-30")] \
            == [1.0, 3.0, 2.0]
        # koreksi tanggal: tarif 4,5 % "berlaku 1 Nov", lalu dikoreksi "berlaku 1 Okt" (nilai sama)
        await resolver.set_value(er, 4.5, reason="uji G3-B tanggal salah", effective_from="2026-11-01T00:00:00+07:00")
        await resolver.set_value(er, 4.5, reason="uji G3-B koreksi tanggal",
                                 effective_from="2026-10-01T00:00:00+07:00")
        assert [await resolver.nilai_pada(er, {}, t) for t in ("2026-09-30", "2026-10-31", "2026-11-30")] \
            == [4.0, 4.5, 4.5]
        # jadwal masa depan lalu tulisan mundur: masa sebelum keduanya tetap nilai lama
        await resolver.set_value(er, 6.0, reason="uji G3-B jadwal", effective_from="2099-01-01")
        await resolver.set_value(er, 5.0, reason="uji G3-B mundur", effective_from="2026-08-01T00:00:00+07:00")
        assert [await resolver.nilai_pada(er, {}, t) for t in ("2026-07-31", "2026-08-31", "2099-01-31")] \
            == [4.0, 5.0, 6.0]
    finally:
        await _bersihkan(db, kes, er)
        await _set_lama(db, "hr", "bpjs.kes_rate_employee", 1.0)
        await _set_lama(db, "hr", "bpjs.kes_rate_employer", 4.0)


# ── U9 (perbaikan putaran 1, catatan peninjau) — baris lama tanpa `prev_source_layer` tidak ditebak ─────────────────
# Baris tanpa asal (ditulis sebelum field itu ada) tidak membuktikan nilai sebelumnya → nilai lama yang tersimpan
# sekarang dipakai sebagai nilai awal (= perilaku sebelum kunci bertanggal), bukan bawaan sistem.
async def test_G3B_T1_U9_baris_tanpa_asal_memakai_nilai_lama(aplikasi, db, monkeypatch):
    _jadikan_bertanggal(monkeypatch, PPN)
    await _bersihkan(db, PPN)
    await _set_lama(db, "global", PPN, 11.0)
    await db.config_values.insert_one({
        "id": "cfgv_g3b_u9", "key": PPN, "scope_type": "global", "scope_id": "", "value": 13.0,
        "effective_from": "2025-06-01T00:00:00+07:00", "reason": "fixture tanpa asal", "changed_by": "fixture",
        "changed_at": "2025-06-01T00:00:00+00:00", "created_at": "2025-06-01T00:00:00+00:00",
        "applied_at": "2025-06-01T00:00:00+00:00"})
    try:
        assert await resolver.nilai_pada(PPN, {}, "2025-01-01") == 11.0
        assert await resolver.nilai_pada(PPN, {}, "2025-07-01") == 13.0
    finally:
        await _bersihkan(db, PPN)
        await _set_lama(db, "global", PPN, registry.default_of(PPN))
