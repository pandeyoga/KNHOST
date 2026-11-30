"""G3-A T2 (keputusan pemilik M43 a) — antrean kasir muncul di Meja Saya pemegang izin kasnya.

Dulu "Opname kas jatuh tempo" hanya ada di Meja Keuangan; peran kustom Kasir (tanpa modul Piutang/Akuntansi) memegang
`cash.create` tetapi tidak punya Meja Saya (tanpa kategori → 404) dan hub Beranda Keuangan tidak terjangkau dari menunya
(catatan G2-C2 "menyimpang 5"). Kini pembangun antreannya SATU (`work_desk_service.opname_kas_queue`) dan dipakai dua meja.

Fixture: `cash_count_service.jatuh_tempo` diganti satu rekening jatuh tempo (logika jatuh temponya diuji
`test_KB3_3_opname` U15 lewat Meja Keuangan). Hitungan tangan: saldo buku Rp 250.000, jatuh tempo 2 hari lalu →
baris bernilai 250.000, `age_kind` overdue, `age_days` 2, sama persis dengan baris Meja Keuangan.
* Kasir {cash.create, cash.view} → 200; antrean = Giliran saya + `opname_kas_jatuh_tempo`.
* {cash.view} saja → 404; {cash.create} tanpa `cash.view` tidak membuat meja (predikat tabel).
* Finance bawaan (tata letak pengawas) → Meja Saya tanpa antrean kas (uji T1-U4), Meja Keuangan tetap memuatnya.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


@pytest.fixture
def satu_rekening_jatuh_tempo(monkeypatch):
    tempo = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()

    async def _jatuh_tempo(entity_ids):
        return [{"account": {"id": "acc_g3a_kasir", "name": "Kas Kasir G3A", "entity_id": KSC},
                 "cash_type": "kas_kasir", "jarak_hari": 1, "saldo_buku": 250_000.0, "dasar": tempo,
                 "jatuh_tempo": tempo, "hari_lewat": 2, "opname_terakhir": None}]
    monkeypatch.setattr("services.cash_count_service.jatuh_tempo", _jatuh_tempo)


def _antrean(d, qid):
    return next(q for q in d["queues"] if q["id"] == qid)


async def test_kasir_tanpa_acuan_mendapat_antrean_opname(klien, sesi, akun, kepala_admin, peran_tanpa_acuan,
                                                         satu_rekening_jatuh_tempo):
    rid = await peran_tanpa_acuan({"cash": ["create", "view"]}, label="G3A Kasir")
    r = await klien.get("/api/desks/me", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text
    d = r.json()
    assert [q["id"] for q in d["queues"]] == ["giliran_saya", "opname_kas_jatuh_tempo"]
    (baris,) = _antrean(d, "opname_kas_jatuh_tempo")["rows"]
    assert (baris["ref_id"], baris["value"], baris["age_kind"], baris["age_days"], baris["action"]) == (
        "acc_g3a_kasir", 250_000.0, "overdue", 2, "Opname")
    # baris yang sama dengan Meja Keuangan (satu pembangun)
    rf = await klien.get("/api/finance/desk", headers=kepala_admin)
    assert rf.status_code == 200, rf.text
    (baris_f,) = _antrean(rf.json(), "opname_kas_jatuh_tempo")["rows"]
    assert baris == baris_f


async def test_izin_kas_tidak_lengkap_tanpa_meja(klien, sesi, akun, peran_tanpa_acuan, satu_rekening_jatuh_tempo):
    from services import desk_queue_access as dqa
    rid = await peran_tanpa_acuan({"cash": ["view"]}, label="G3A Kas Lihat")
    r = await klien.get("/api/desks/me", headers=await sesi(await akun(rid)))
    assert r.status_code == 404, r.text
    # `cash.create` tanpa `cash.view` tidak bisa disimpan lewat editor peran (tingkat modul memuat Lihat) — dicek di tabel.
    assert dqa.boleh_rakit({"cash": ["create"]}) is False
    assert dqa.boleh_rakit({"cash": ["create", "view"]}) is True
