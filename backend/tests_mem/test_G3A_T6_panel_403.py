"""G3-A T6 — panel yang 403 di meja/rincian (temuan sapuan & uji sifat G2-C2 butir 2–4).

* Penutupan impor rincian sample R&D (`SampleDetailPanel`, dibuka di Meja Saya/MD/Gudang dan Master Produk) memuat
  `GET /rnd/revalidation/pic-queue|partners` (lewat `rndApi.js`) yang menuntut `rnd.assess`/`rnd.create` — pemegang
  `rnd.view` saja tercatat panel mati, padahal panel tidak pernah memanggilnya. Kini kedua pemanggil ada di
  `rnd/rndRevalidationApi.js`; hanya `PicQueuePanel`/`ExistingSkuSection` (pemanggil sebenarnya) yang memuatnya.
* Manifest pengiriman: bar dokumen memuat `GET /pdf/doc-types` (`document.view`); sopir bawaan (tanpa izin itu) mendapat
  403 di rincian pengiriman. Kini bar tidak digambar tanpa `document.view` (jest `mejaG3APanel`); baris pagar sapuan
  memakai pagar itu.
* Form Terima pembayaran memuat alasan & takaran selisih (`GET /payment-variances/meta`, `POST /payment-variances/assess`,
  dulu `payment_variance.view` saja) — pencatat kwitansi tanpa izin lihat selisih tidak bisa memilih alasan selisih.
  Kini pintu keduanya = `payment_variance.view` ATAU `ar_receipt.create` (alat bantu form kwitansi: kebijakan & label
  alasan tanpa nominal, takaran atas isian pelaku sendiri). Memutus selisih tetap wewenang terpisah (server).
* Tabel pagar sapuan: 0 baris basi dengan pemeriksaan penuh (berkas, cuplikan, DAN path masih dipanggil layarnya — sama
  dengan `--periksa-pagar`), peta endpoint → izin untuk uji jest tidak basi.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
PETA = REPO / "frontend/src/features/__tests__/data/petaEndpointIzin.json"


@pytest.fixture(scope="module")
def aud():
    import audit_sales_roles_ux as m
    return m


def test_penutupan_rincian_sample_tanpa_endpoint_uji_ulang(aud):
    panel = set(aud.paths_for_files([aud.SRC / "features/rnd/SampleDetailPanel.jsx"]))
    assert not {p for p in panel if p.startswith("/rnd/revalidation")}, sorted(panel)
    assert "/rnd/revalidation/pic-queue" in set(aud.paths_for_files([aud.SRC / "features/rnd/PicQueuePanel.jsx"]))
    assert "/rnd/revalidation/partners" in set(aud.paths_for_files([aud.SRC / "features/rnd/ExistingSkuSection.jsx"]))
    meja = set(aud.paths_for_files(aud.view_to_file()["my-desk"]))
    assert not {p for p in meja if p.startswith("/rnd/revalidation")}


def test_tabel_pagar_nol_basi_pemeriksaan_penuh(aud):
    import sapuan_peran_lib as lib
    import sapuan_peran_pagar as pp
    v2f = aud.view_to_file()
    dipanggil = {v: set(aud.paths_for_files(f)) | set(aud.templates_for_files(f)) for v, f in v2f.items()}
    assert lib.periksa_pagar_usang(pp.PAGAR_DI_KODE, aud.SRC, dipanggil) == []
    p = pp.PAGAR_DI_KODE[("my-desk", "/pdf/doc-types")]
    assert p.tertutup_bagi({"logistics": ["view", "update"]})            # sopir bawaan: dimaafkan (bar tidak digambar)
    assert not p.tertutup_bagi({"logistics": ["view"], "document": ["view"]})
    assert not p.tertutup_bagi({"inspection": ["assign"]})


def test_peta_endpoint_izin_tidak_basi():
    import sapuan_peran_lib as lib
    peta = lib.peta_endpoint_izin()
    assert json.loads(PETA.read_text(encoding="utf-8")) == json.loads(json.dumps(peta))
    assert lib.boleh_endpoint(peta["GET /payment-variances/meta"], {"ar_receipt": ["create"]})
    assert not lib.boleh_endpoint(peta["GET /payment-variances/meta"], {"customer": ["view"]})


async def test_alasan_dan_takaran_selisih_untuk_pencatat_kwitansi(klien, sesi, akun, peran_tanpa_acuan):
    # tinjauan G3 (putaran terakhir): `ar_receipt.create` berprasyarat lihat harga jual (M39/M36 d)
    rid = await peran_tanpa_acuan({"ar_receipt": ["create", "view"], "nominal": ["harga_jual"]},
                                  label="G3A Pencatat Kwitansi")
    h = await sesi(await akun(rid))
    r = await klien.get("/api/payment-variances/meta", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["reasons"], r.json()
    r = await klien.post("/api/payment-variances/assess", headers=h, json={"customer_id": "", "amount": 0})
    assert r.status_code == 200, r.text
    # memutus selisih tetap menuntut izinnya sendiri
    r = await klien.get("/api/payment-variances", headers=h)
    assert r.status_code == 403, r.text
    tanpa = await peran_tanpa_acuan({"customer": ["view"]}, label="G3A Bukan Kwitansi")
    h2 = await sesi(await akun(tanpa))
    assert (await klien.get("/api/payment-variances/meta", headers=h2)).status_code == 403
    r = await klien.post("/api/payment-variances/assess", headers=h2, json={"customer_id": "", "amount": 0})
    assert r.status_code == 403, r.text
