"""G3-A putaran 3 — cetakan opname = layarnya: izin layar yang sama, dan akun yang bekerja per PT hanya mendapat barang PT
penugasannya. Berlaku untuk cetak dan untuk berkas yang dikirim lewat WhatsApp."""
from __future__ import annotations

from importlib import import_module

import pytest

p2 = import_module("test_GB_G3-A_p2_opname")
op, barang, persetujuan_lama = p2.op, p2.barang, p2.persetujuan_lama
KSC, KANDA, CST, PTS = p2.KSC, p2.KANDA, p2.CST, p2.PTS
pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("persetujuan_lama")]
FISIK = {KSC: 41, KANDA: 42, CST: 43}   # angka fisik per PT = penanda baris di kertasnya


@pytest.fixture(scope="module")
async def peran(op, db, klien, akun, sesi, kepala_admin):
    async def _peran(label: str, inventory: list) -> str:
        r = await klien.post("/api/access/roles", headers=kepala_admin, json={
            "label": label, "description": "peran uji", "base_role": "", "traits": {"lingkup_kerja": "pt"},
            "permissions": {"inventory": inventory, "document": ["view", "print"], "product": ["view"], "warehouse": ["view"]}})
        assert r.status_code == 200, r.text[:300]
        return r.json()["id"]
    hitung, lihat = await _peran("Penghitung Cetak Uji", ["view", "cycle_count"]), await _peran("Pelihat Stok Uji", ["view"])
    dua = await akun(hitung, entitas=(KSC, KANDA))
    return {"dua": {**await sesi(dua), "X-Entity-Id": "all"}, "dua_user": dua, "lihat": await sesi(await akun(lihat, entitas=(KSC, KANDA)))}


def _fisik(teks: str) -> set:
    return {e for e, q in FISIK.items() if f">{q}<" in teks.replace(" ", "").replace("\n", "")}


async def _cetak(klien, h, sid: str):
    return await klien.get(f"/api/pdf/render/cycle_count/{sid}", headers=h, params={"format": "html"})


async def test_cetakan_sama_dengan_layar(klien, op, barang, peran):
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    r = await _cetak(klien, op["petugas"], sid)
    assert r.status_code == 200 and _fisik(r.text) == set(PTS), "petugas gudang: semua PT di gudangnya"
    assert "tidak ditampilkan" not in r.text
    r = await _cetak(klien, peran["dua"], sid)
    assert r.status_code == 200 and _fisik(r.text) == {KSC, KANDA}, _fisik(r.text)
    assert "1 barang milik badan usaha lain tidak ditampilkan" in r.text
    layar = await p2._ok(await klien.get(f"/api/cycle-count/sessions/{sid}", headers=peran["dua"]))
    assert {i["owner_entity_id"] for i in layar["items"]} == {KSC, KANDA}


async def test_tanpa_izin_layar_tanpa_cetakan(klien, op, barang, peran):
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    assert (await klien.get(f"/api/cycle-count/sessions/{sid}", headers=peran["lihat"])).status_code == 403
    assert (await _cetak(klien, peran["lihat"], sid)).status_code == 403
    assert (await klien.get("/api/pdf/documents/cycle_count", headers=peran["lihat"])).status_code == 403
    for h, ada in ((peran["lihat"], False), (peran["dua"], True)):   # tombol cetaknya ikut aturan yang sama
        jenis = {d["doc_type"]: d for d in await p2._ok(await klien.get("/api/pdf/doc-types", headers=h))}
        assert ("cycle_count" in jenis) is ada and "manual_issue" in jenis, sorted(jenis)


async def test_berkas_kiriman_sama_dengan_layar(op, db, barang, klien, peran, monkeypatch):
    """Berkas yang dikirim seseorang lewat WhatsApp = yang boleh ia cetak; kiriman otomatis (tanpa pelaku) tidak berubah."""
    from services import cetak_pdf, delivery_service, pdf_service
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    isi: list = []
    asli = pdf_service.render_html
    monkeypatch.setattr(pdf_service, "render_html", lambda *a, **k: isi.append(asli(*a, **k)) or isi[-1])

    async def _pdf(_html):
        return b"%PDF-1.4 uji"
    monkeypatch.setattr(cetak_pdf, "buat", _pdf)
    for user in (peran["dua_user"], None):
        try:
            await delivery_service.send_whatsapp("cycle_count", sid, None, "0811111111", "", "", "Uji", user=user)
        except Exception:  # noqa: BLE001 — salurannya memang tidak ada di uji; yang diperiksa berkasnya
            pass
    assert [_fisik(x) for x in isi] == [{KSC, KANDA}, set(PTS)]
