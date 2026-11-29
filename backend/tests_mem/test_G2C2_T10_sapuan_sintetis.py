"""G2-C2 T10 (SW-08, SW-01, SW-02) — sapuan peran kustom sintetis dijalankan di aplikasi TIRUAN (bukan server nyata).

Pengemudi yang sama dengan CLI (`scripts/audit_sales_roles_ux.py`: `akun_sementara`, `menu_akun`, `sapu_akun`,
`jalankan`) memakai klien ASGI `tests_mem`. Peran dibuat lewat `POST /api/access/roles`, akun sementara lewat
`POST /api/users` + login (alur API, M47: hanya database uji).

* Peran kustom "Pajak" (Tanpa Acuan, `tax_invoice.create` saja): menu dari server memuat Meja Keuangan (pintu G2-C2)
  dan layar itu hidup; tab hub "Posisi" (`finance-tower`, id sama dengan hub, dibuka modul Piutang) ikut terlihat
  padahal `GET /finance/tower` menuntut `accounting.view` → sapuan MEMERAHKANNYA sebagai layar mati. Ini temuan nyata
  yang dulu tidak tertangkap (sapuan lama tidak menyapu peran kustom); perbaikannya di luar jalur ini (menu dirakit
  dari izin, G3-A / Fase 3) dan dicatat di laporan.
* Peran kustom pemegang `accounting.view` + `tax_invoice.create`: tab Posisi hidup (bukan temuan).
* `jalankan(roles=["qc"])`: peran bawaan tanpa akun seed tersapu lewat akun SEMENTARA (SW-01).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))


@pytest.fixture(scope="module")
def aud():
    import audit_sales_roles_ux as m
    return m


async def _sapu(aud, klien, kepala_admin, rid, layar):
    import check_nav_map as nav
    _, kepala = await aud.akun_sementara(klien, kepala_admin, rid)
    peran_server = {e["id"]: e for e in aud._daftar((await klien.get("/api/roles", headers=kepala_admin)).json(), "roles")}
    _, perms, views = await aud.menu_akun(klien, kepala, peran_server, nav.parse_role_nav())
    h = await aud.sapu_akun(klien, kepala, perms, views & set(layar), aud.view_to_file())
    return views, h


async def test_SW08_peran_pajak_kustom_meja_hidup_posisi_mati(aud, klien, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"tax_invoice": ["create"]}, label="Sintetis Pajak")
    views, h = await _sapu(aud, klien, kepala_admin, rid, ["finance-desk", "finance-tower"])
    assert {"finance-desk", "finance-tower"} <= views, sorted(views)
    mati = dict(h["layar_mati"])
    assert "finance-desk" not in mati and "finance-desk" not in dict(h["panel_mati"])
    assert mati.get("finance-tower") == ["/finance/tower"], h


async def test_SW08_peran_akuntansi_posisi_hidup(aud, klien, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"tax_invoice": ["create"], "accounting": ["view"]}, label="Sintetis Akuntan")
    views, h = await _sapu(aud, klien, kepala_admin, rid, ["finance-desk", "finance-tower"])
    assert {"finance-desk", "finance-tower"} <= views
    assert h["layar_mati"] == [] and h["panel_mati"] == [], h


async def test_SW01_jalankan_peran_tanpa_akun_seed(aud, klien, kepala_admin):
    keluaran = []
    kode, hasil = await aud.jalankan(klien, roles=["qc"], kepala_admin=kepala_admin, cetak=keluaran.append)
    assert set(hasil) == {"qc"} and hasil["qc"]["akun"].endswith("(sementara)") and hasil["qc"]["peran"] == "qc"
    assert kode in (0, 1) and any("qc" in str(x) for x in keluaran)
