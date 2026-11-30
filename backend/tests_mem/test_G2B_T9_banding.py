"""G2-B T9 — banding mesin komisi lama vs baru di data uji (`scripts/komisi/skenario_kb0.py`,
`banding_mesin_komisi.py skenario | banding-skenario`).

U1 skenario data uji dihitung mesin BARU → angka hitung tangan per butir (tabel di laporan G2-B; pohon lama `a75ae29`
memberi kolom "lama"): D26 175.000 (lama 200.000) · D26 beku Okt 100.000 = beku · D15 sesudah final Okt 500.000 = beku,
Nov mentah −100.000 · D15 sebelum bayar 400.000 (lama 500.000) · D16 Okt 500.000 = beku, Nov 0 (lama 50.000) · D05
C 0 / D 100.000 (lama 100.000 / 0) · D09 walk-in 100.000 (lama 0) · D27 Sep 0 = beku (lama 100.000 — bulan beku berubah),
Okt 100.000 · D31 akrual: karyawan diakru, tanpa karyawan tidak (lama keduanya).
U2 `banding-skenario` keluar 1 bila hasil baru bulan beku ≠ angka difinalkan.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

SKRIP = Path(__file__).resolve().parents[2] / "scripts" / "komisi"
HARAPAN = {
    ("D26_jenis_uang", "usr_kb0_d26", "2026-11"): (175_000, 175_000),
    ("D26_bulan_beku", "usr_kb0_d26beku", "2026-10"): (100_000, 100_000),
    ("D15_retur_sesudah_final", "usr_kb0_d15a", "2026-10"): (500_000, 500_000),
    ("D15_retur_sesudah_final", "usr_kb0_d15a", "2026-11"): (0, -100_000),
    ("D15_retur_sebelum_bayar", "usr_kb0_d15b", "2026-11"): (400_000, 400_000),
    ("D16_retur_tukar", "usr_kb0_d16", "2026-10"): (500_000, 500_000),
    ("D16_retur_tukar", "usr_kb0_d16", "2026-11"): (0, 0),
    ("D05_pindah_pelanggan", "usr_kb0_d05c", "2026-11"): (0, 0),
    ("D05_pindah_pelanggan", "usr_kb0_d05d", "2026-11"): (100_000, 100_000),
    ("D09_walkin", "usr_kb0_d09", "2026-11"): (100_000, 100_000),
    ("D27_bayar_mundur", "usr_kb0_d27", "2026-09"): (0, 0),
    ("D27_bayar_mundur", "usr_kb0_d27", "2026-10"): (100_000, 100_000),
    # putaran 1 — retur per roll (hanya Refund 100 m memotong) & koreksi lintas versi (walk-in Okt aturan lama = 0)
    ("D15_retur_per_roll", "usr_kb0_d15roll", "2026-10"): (500_000, 500_000),
    ("D15_retur_per_roll", "usr_kb0_d15roll", "2026-11"): (0, -50_000),
    ("D09_walkin_lintas_versi", "usr_kb0_d09lv", "2026-10"): (0, 0),
    ("D09_walkin_lintas_versi", "usr_kb0_d09lv", "2026-11"): (0, 0),
}


def _skrip():
    if str(SKRIP) not in sys.path:
        sys.path.insert(0, str(SKRIP))
    import banding_mesin_komisi
    import skenario_kb0
    return banding_mesin_komisi, skenario_kb0


async def test_G2B_T9_U1_skenario_data_uji_mesin_baru(db):
    from services import sales_force_service as sf
    from services.gl_service import incentive_accrual_rincian
    _b, sk = _skrip()
    daftar = await sk.isi(db)
    hasil = {}
    for h in daftar["hitung"]:
        c = await sf.compute_commission(h["sales_id"], h["period"], entity_id=h["entity_id"])
        hasil[(h["butir"], h["sales_id"], h["period"])] = (c["total_incentive"], c["commission_raw"])
        if h["beku"] is not None:
            assert c["total_incentive"] == h["beku"], h
    assert hasil == HARAPAN
    a = daftar["akrual"][0]
    from services.gl_service import post_incentive_accrual
    for ulang in (False, True):   # putaran 1 (b2-C1) — juga sesudah akrual dibukukan
        if ulang:
            await post_incentive_accrual(a["entity_id"], a["period"], "uji T9")
        _t, rincian = await incentive_accrual_rincian(a["entity_id"], a["period"])
        per = {r["sales_id"]: r["total"] for r in rincian}
        assert per.get("usr_kb0_d31gaji") == 100_000 and "usr_kb0_d31tanpa" not in per, (ulang, per)


def test_G2B_T9_U2_banding_skenario_menolak_bulan_beku_berubah(tmp_path, capsys):
    b, _sk = _skrip()
    lama, baru = tmp_path / "lama.jsonl", tmp_path / "baru.jsonl"
    baris = {"butir": "X", "entity_id": "ent_ksc", "sales_id": "s", "period": "2026-10", "beku": 100.0}
    lama.write_text(json.dumps({**baris, "total_incentive": 100.0}) + "\n", encoding="utf-8")
    baru.write_text(json.dumps({**baris, "total_incentive": 90.0}) + "\n", encoding="utf-8")
    ns = type("A", (), {"lama": str(lama), "baru": str(baru)})
    assert b._banding_skenario(ns) == 1
    assert "BULAN BEKU BERUBAH" in capsys.readouterr().out
    baru.write_text(json.dumps({**baris, "total_incentive": 100.0}) + "\n", encoding="utf-8")
    assert b._banding_skenario(ns) == 0
