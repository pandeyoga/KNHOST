"""G3-A T4 (N10-04) — antrean makloon Meja MD: umur dari langkah berjalan, nilai bahan di mitra, kartu tenggat.

Dulu `makloon_jalan` menghitung umur dari `issued_at` SPK (field itu tidak ada → `created_at` SPK) dan bernilai biaya jasa
RENCANA; tidak ada kartu tenggat walau G2-F sudah memasang tenggat per langkah. Kini memakai baris posisi yang sama dengan
layar Stok di Mitra (`makloon_wip_service.langkah_di_mitra` → `_baris`): umur = hari sejak langkah di mitra dikirim
(tanggal buku WIB), nilai = Σ nilai roll di mitra (hanya pemegang `costing.view`, sama dengan Stok di Mitra), kalimat
posisi server (`posisi_label`), dan `makloon_tenggat` = langkah di mitra yang `status_tenggat` lewat / mendekati
(H-n `makloon.peringatan_sebelum_tenggat_hari` per PT, bawaan 2).

Fixture sisip (hari ini = tanggal buku WIB):
* SPK A: dibuat 30 hari lalu; langkah 1/2 dikirim 5 hari lalu ke "Penenun G3A", tenggat 2 hari lalu; satu roll 100 kg @
  Rp 40.000 di mitra → nilai 100 × 40.000 = Rp 4.000.000; umur 5 (bukan 30); tenggat LEWAT 2 hari.
* SPK B: 1 langkah dikirim kemarin, tenggat besok (sisa 1 ≤ 2) → MENDEKATI.
* SPK C: 1 langkah dikirim hari ini, tenggat 10 hari lagi → aman (tidak di kartu tenggat).
* SPK D: diterima sebagian — langkah 1 diterima 3 hari lalu, langkah 2 belum dikirim → di `makloon_jalan` umur 3, nilai
  di mitra 0 (tidak ada kain di mitra), kalimat "Di gudang, menunggu dikirim ke …".
"""
from __future__ import annotations

import datetime as _dt
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _iso(hari_lalu: int) -> str:
    return (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=hari_lalu)).isoformat()


def _tgl(selisih: int) -> str:
    from services.book_date import tanggal_buku
    return (_dt.date.fromisoformat(tanggal_buku()) + _dt.timedelta(days=selisih)).isoformat()


def _langkah(seq, status, *, mitra="Penenun G3A", issued=None, due="", received=None, mko=""):
    return {"seq": seq, "status": status, "stage_label": "Tenun" if seq == 1 else "Celup", "process_type": "weaving",
            "makloon_id": f"mk_{mitra}", "makloon_name": mitra, "input_unit": "kg", "output_unit": "yard",
            "input_qty": 100.0, "issued_at": issued or "", "received_at": received or "", "due_date": due,
            "issue_ref": f"{mko}:{seq}" if status == "issued" else "", "lots": []}


@pytest.fixture(scope="module")
async def spk(db):
    akhir = uuid.uuid4().hex[:5]
    ids = {k: f"mko_g3a_{k}_{akhir}" for k in "ABCD"}
    dok = {
        "A": ("in_process", [_langkah(1, "issued", issued=_iso(5), due=_tgl(-2), mko=ids["A"]), _langkah(2, "pending")]),
        "B": ("in_process", [_langkah(1, "issued", mitra="Pencelup G3A", issued=_iso(1), due=_tgl(1), mko=ids["B"])]),
        "C": ("in_process", [_langkah(1, "issued", issued=_iso(0), due=_tgl(10), mko=ids["C"])]),
        "D": ("partially_received", [_langkah(1, "received", issued=_iso(9), received=_iso(3)),
                                     _langkah(2, "pending", mitra="Pencelup G3A")]),
    }
    for k, (status, steps) in dok.items():
        await db.makloon_orders.insert_one({
            "id": ids[k], "mko_number": f"MKO-G3A-{k}-{akhir}", "entity_id": KSC, "status": status,
            "final_output_name": f"Kain Jadi {k}", "final_output_unit": "yard", "planned_service_cost": 9_999_999.0,
            "created_at": _iso(30), "updated_at": _iso(1), "steps": steps})
    await db.inventory_rolls.insert_one({
        "id": f"roll_g3a_{akhir}", "status": "subcon", "length_remaining": 100.0, "unit_cost": 40_000.0,
        "bucket_ref": {"id": f"{ids['A']}:1", "type": "subcon", "mko_id": ids["A"]}, "entity_id": KSC})
    return ids


def _antrean(d, qid):
    return next((q for q in d["queues"] if q["id"] == qid), None)


def _baris(q, mko_id):
    return [r for r in (q or {}).get("rows") or [] if r["ref_id"] == mko_id]


async def test_makloon_jalan_umur_nilai_posisi(klien, sesi, akun, kepala_admin, spk):
    r = await klien.get("/api/md/desk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    q = _antrean(r.json(), "makloon_jalan")
    (a,) = _baris(q, spk["A"])
    assert (a["age_days"], a["value"]) == (5, 4_000_000.0), a
    assert a["subtitle"].startswith("Di Penenun G3A · langkah 1/2 · 5 hari · tenggat "), a["subtitle"]
    assert q["value_label"] == "Nilai bahan di mitra"
    (d,) = _baris(q, spk["D"])
    assert (d["age_days"], d["value"]) == (3, 0.0), d
    assert d["subtitle"].startswith("Di gudang, menunggu dikirim ke Pencelup G3A (langkah 2/2)"), d["subtitle"]
    # MD bawaan tidak memegang `costing.view` → nilai tidak dikirim (bukan Rp 0), tanpa total
    rm = await klien.get("/api/md/desk", headers=await sesi(await akun("md")))
    qm = _antrean(rm.json(), "makloon_jalan")
    (am,) = _baris(qm, spk["A"])
    assert am["value"] is None and qm["total_value"] is None, (am, qm["total_value"])


async def test_makloon_tenggat_lewat_dan_mendekati(klien, kepala_admin, spk):
    q = _antrean((await klien.get("/api/md/desk", headers=kepala_admin)).json(), "makloon_tenggat")
    assert q is not None and q["value_kind"] == "count"
    (a,) = _baris(q, spk["A"])
    assert (a["badge"], a["age_kind"], a["age_days"], a["at"]) == ("lewat tenggat", "overdue", 2, _tgl(-2)), a
    (b,) = _baris(q, spk["B"])
    assert (b["badge"], b["age_kind"]) == ("mendekati tenggat", "wait"), b
    assert _baris(q, spk["C"]) == [] and _baris(q, spk["D"]) == []
    urut = [x["ref_id"] for x in q["rows"] if x["ref_id"] in spk.values()]
    assert urut.index(spk["A"]) < urut.index(spk["B"])   # yang lewat lebih dulu


async def test_izin_antrean_makloon(klien, sesi, akun, peran_tanpa_acuan, spk):
    rid = await peran_tanpa_acuan({"design_request": ["view"]}, label="G3A MD Tanpa Makloon")
    d = (await klien.get("/api/md/desk", headers=await sesi(await akun(rid)))).json()
    assert _antrean(d, "makloon_jalan") is None and _antrean(d, "makloon_tenggat") is None
    # peran kustom tanpa acuan pengelola makloon → Meja Saya dirakit berisi kedua kartu makloon
    rid2 = await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="G3A Pengawas Makloon")
    r = await klien.get("/api/desks/me", headers=await sesi(await akun(rid2)))
    assert r.status_code == 200, r.text
    assert [q["id"] for q in r.json()["queues"]] == ["giliran_saya", "makloon_jalan", "makloon_tenggat"]
    (a,) = _baris(_antrean(r.json(), "makloon_jalan"), spk["A"])
    assert a["value"] is None   # tanpa `costing.view`


async def test_zz_peringatan_nol_hanya_yang_lewat(klien, kepala_admin, spk):
    from services import config_resolver as resolver
    await resolver.set_value("makloon.peringatan_sebelum_tenggat_hari", 0, scope_type="entity", scope_id=KSC,
                             reason="uji G3A H-0", actor="uji")
    q = _antrean((await klien.get("/api/md/desk", headers=kepala_admin)).json(), "makloon_tenggat")
    assert _baris(q, spk["A"]) and _baris(q, spk["B"]) == []
