"""G2-D T4 (4a; audit 05-A2-1, 05-A2-3, 08-NL-07, 09-NL-01) — kelompok umur hutang & GR/IR dari `ap.aging_buckets`.

Dulu literal 30/60/90 di `vendor_bill_service.ap_aging_bucket` (Hutang › Tagihan, Hutang per Pemasok, kartu pemasok),
`finance_tower_service._ap_summary` (Menara Keuangan) dan `grir_service.bucket_of` (GR/IR). Kini satu kunci per PT
(beberapa/semua PT = nilai grup). Id kolom tetap; judul kolom dikirim server.

Angka sama (bawaan): fungsi lama disalin di uji ini (`_lama_*`) dan dibandingkan untuk umur −5…400 hari.
Fixture sisip: dua tagihan pemasok `posted` (lewat 20 dan 100 hari) di PT uji; alur baca lewat API.
"""
from __future__ import annotations

import itertools
from datetime import date, timedelta

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio

_urut = itertools.count(1)
UMUR = (-5, 0, 1, 15, 16, 29, 30, 31, 45, 46, 60, 61, 75, 76, 89, 90, 91, 400)


def _lama_ap(d: int) -> str:   # vendor_bill_service.ap_aging_bucket di 99bf0e7
    if d <= 0:
        return "not_due"
    return "1-30" if d <= 30 else "31-60" if d <= 60 else "61-90" if d <= 90 else ">90"


def _lama_grir(d: int) -> str:   # grir_service.bucket_of di 99bf0e7
    return "0-30" if d <= 30 else "31-60" if d <= 60 else "61-90" if d <= 90 else ">90"


async def _atur(key, nilai, eid):
    from services import config_resolver as resolver
    await resolver.set_value(key, nilai, scope_type="entity", scope_id=eid, reason="uji G2D T4", actor="uji")


def test_T4_U1_bawaan_angka_sama():
    from services.grir_service import bucket_labels, bucket_of
    from services.vendor_bill_service import AP_AGING_KEYS, AP_AGING_LABELS, ap_aging_bucket, ap_aging_labels
    for d in UMUR:
        assert ap_aging_bucket(d) == _lama_ap(d), d
        assert bucket_of(d) == _lama_grir(d), d
    assert ap_aging_labels() == [{"key": k, "label": AP_AGING_LABELS[k]} for k in AP_AGING_KEYS]
    assert [x["label"] for x in bucket_labels()] == ["0–30 hari", "31–60 hari", "61–90 hari", "Lebih dari 90 hari"]


def test_T4_U2_batas_lain_kolom_lain():
    from services.grir_service import bucket_of
    from services.vendor_bill_service import ap_aging_bucket, ap_aging_labels
    b = [15, 45, 75]
    assert [ap_aging_bucket(d, b) for d in (0, 15, 16, 45, 46, 75, 76)] == [
        "not_due", "1-30", "31-60", "31-60", "61-90", "61-90", ">90"]
    assert [x["label"] for x in ap_aging_labels(b)] == [
        "Belum jatuh tempo", "1–15 hari", "16–45 hari", "46–75 hari", "> 75 hari"]
    assert [bucket_of(d, b) for d in (0, 15, 16, 76)] == ["0-30", "0-30", "31-60", ">90"]
    # Dua batas: kolom ketiga tidak pernah terisi dan judulnya tidak dikirim.
    assert ap_aging_bucket(50, [10, 40]) == ">90"
    assert [x["key"] for x in ap_aging_labels([10, 40])] == ["not_due", "1-30", "31-60", ">90"]


async def test_T4_U3_ringkasan_hutang_mengikuti_pengaturan_pt(klien, db, kepala_admin):
    from services.book_date import tanggal_buku
    eid = await pt_uji(f"G2DT4A{next(_urut)}")
    hari_ini = date.fromisoformat(tanggal_buku())
    for no, lewat, nilai in (("VB-G2DT4-1", 20, 1_000_000), ("VB-G2DT4-2", 100, 2_000_000)):
        await db.vendor_bills.insert_one({
            "id": f"vb_{eid}_{no}", "entity_id": eid, "bill_number": no, "supplier_id": "sup_g2dt4",
            "supplier_name": "Pemasok G2D T4", "status": "posted", "payment_status": "unpaid", "grand_total": nilai,
            "amount_paid": 0, "due_date": (hari_ini - timedelta(days=lewat)).isoformat(),
            "bill_date": (hari_ini - timedelta(days=lewat + 30)).isoformat()})

    async def ringkas():
        r = await klien.get("/api/vendor-bills/payables/summary", headers=kepala_admin, params={"entity_id": eid})
        assert r.status_code == 200, r.text
        return r.json()

    j = await ringkas()                                    # bawaan 30/60/90: 20 hari → 1–30, 100 hari → > 90
    assert (j["aging"]["1-30"], j["aging"][">90"]) == (1_000_000.0, 2_000_000.0)
    assert [x["label"] for x in j["aging_labels"]][1:] == ["1–30 hari", "31–60 hari", "61–90 hari", "> 90 hari"]
    await _atur("ap.aging_buckets", [15, 45, 120], eid)
    j = await ringkas()                                    # 20 hari → 16–45; 100 hari → 46–120
    assert (j["aging"]["1-30"], j["aging"]["31-60"], j["aging"]["61-90"], j["aging"][">90"]) == (
        0.0, 1_000_000.0, 2_000_000.0, 0.0)
    assert [x["label"] for x in j["aging_labels"]][1:] == ["1–15 hari", "16–45 hari", "46–120 hari", "> 120 hari"]
    assert {b["bill_number"]: b["aging_label"] for b in j["bills"]} == {
        "VB-G2DT4-1": "16–45 hari", "VB-G2DT4-2": "46–120 hari"}
    # Hutang per Pemasok + rinciannya memakai batas yang sama.
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=kepala_admin, params={"entity_id": eid})
    assert r.status_code == 200, r.text
    assert r.json()["totals"]["aging"]["31-60"] == 1_000_000.0
    assert [x["label"] for x in r.json()["aging_labels"]][1:] == ["1–15 hari", "16–45 hari", "46–120 hari",
                                                                 "> 120 hari"]
    # PT lain tidak ikut berubah.
    from services.vendor_bill_service import batas_umur_hutang
    assert await batas_umur_hutang("ent_ksc") == [30, 60, 90]
    # U-17 (27 Des) — Posisi Keuangan memakai pintu yang sama: tagihan yang belum jatuh tempo punya kelompok sendiri, seperti di
    # Hutang dan di Piutang. Dulu dilebur ke "0–30 hari", jadi hutang yang belum waktunya dibayar tampak seperti sudah berumur.
    await db.vendor_bills.insert_one({
        "id": f"vb_{eid}_3", "entity_id": eid, "bill_number": "VB-G2DT4-3", "supplier_id": "sup_g2dt4",
        "supplier_name": "Pemasok G2D T4", "status": "posted", "payment_status": "unpaid", "grand_total": 5_000_000,
        "amount_paid": 0, "due_date": (hari_ini + timedelta(days=9)).isoformat(), "bill_date": hari_ini.isoformat()})
    from services.finance_tower_service import _ap_summary
    ap, j = await _ap_summary({"entity_id": eid}), await ringkas()
    assert ap["aging"]["not_due"] == 5_000_000.0
    assert ap["aging"] == j["aging"] and ap["aging_labels"] == j["aging_labels"]
    assert ap["outstanding"] == 8_000_000.0
    assert ap["top"][0] == {"party": "Pemasok G2D T4", "party_id": "sup_g2dt4", "amount": 8_000_000.0, "bill_count": 3,
                            "days": 100, "number": "VB-G2DT4-1"}


async def test_T4_U4_grir_judul_mengikuti_pengaturan(klien, kepala_admin):
    eid = await pt_uji(f"G2DT4B{next(_urut)}")
    from services.grir_service import list_grir
    j = await list_grir(eid)
    assert [x["label"] for x in j["bucket_labels"]] == ["0–30 hari", "31–60 hari", "61–90 hari", "Lebih dari 90 hari"]
    await _atur("ap.aging_buckets", [7, 14, 21], eid)
    j = await list_grir(eid)
    assert [x["label"] for x in j["bucket_labels"]] == ["0–7 hari", "8–14 hari", "15–21 hari", "Lebih dari 21 hari"]
