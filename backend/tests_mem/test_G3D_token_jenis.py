"""G3-D T2 — token naskah PER JENIS dokumen (N3 §3.3 / §3.5 butir 3).

Token generik (`PLACEHOLDERS`) tetap sah di semua jenis; token milik satu jenis (`{{jatuh_tempo}}` faktur, `{{ekspedisi}}`
Surat Jalan) hanya sah di jenis itu, nilainya diambil dari baris info dokumen yang sama dengan yang tercetak. Tidak ada token uang.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


def test_token_per_jenis_terdaftar_di_registri():
    from services.pdf_resolvers import DOC_REGISTRY as R
    assert "jatuh_tempo" in R["invoice"]["tokens"] and "ekspedisi" in R["shipment"]["tokens"]
    for jenis, reg in R.items():
        for nama, spec in (reg.get("tokens") or {}).items():
            assert nama.isidentifier() and spec["label"] and spec["meta"], (jenis, nama)


def test_daftar_token_per_jenis_dan_generik():
    from services import pdf_service as ps
    faktur = {p["token"] for p in ps.placeholder_list("invoice")}
    assert {"nomor", "grand_total", "jatuh_tempo", "no_pesanan"} <= faktur
    assert "jatuh_tempo" not in {p["token"] for p in ps.placeholder_list("purchase_order")}
    assert "jatuh_tempo" not in {p["token"] for p in ps.placeholder_list()}   # tanpa jenis = generik saja
    sj = {p["token"]: p for p in ps.placeholder_list("shipment")}
    assert sj["ekspedisi"]["scope"] == "jenis" and sj["nomor"].get("scope", "umum") == "umum"


def test_token_asing_ditolak_saat_simpan_per_jenis():
    from services import pdf_service as ps
    assert ps.unknown_tokens("Jatuh tempo {{jatuh_tempo}} {{nomor}}", "invoice") == []
    assert ps.unknown_tokens("Jatuh tempo {{jatuh_tempo}}", "purchase_order") == ["jatuh_tempo"]
    assert ps.unknown_tokens("{{jatuh_tempo}}") == ["jatuh_tempo"]


async def test_simpan_token_jenis_lain_ditolak_dan_token_jenisnya_sah(klien, kepala_admin):
    h = kepala_admin
    r = await klien.put("/api/pdf/templates/invoice", headers=h, json={"config": {"intro_text": "Jatuh tempo {{jatuh_tempo}}."}})
    assert r.status_code == 200, r.text
    r = await klien.put("/api/pdf/templates/purchase_order", headers=h, json={"config": {"intro_text": "Tempo {{jatuh_tempo}}"}})
    assert r.status_code == 400 and "jatuh_tempo" in r.text
    r = await klien.put("/api/pdf/templates/__default__", headers=h, json={"config": {"closing_note": "{{jatuh_tempo}}"}})
    assert r.status_code == 400
    d = (await klien.get("/api/pdf/templates/invoice", headers=h)).json()
    assert "jatuh_tempo" in {p["token"] for p in d["placeholders"]}
    d = (await klien.get("/api/pdf/templates/__default__", headers=h)).json()
    assert "jatuh_tempo" not in {p["token"] for p in d["placeholders"]}
    v = (await klien.post("/api/pdf/templates/validate-script", headers=h,
                          json={"text": "{{jatuh_tempo}}", "doc_type": "invoice"})).json()
    assert v["ok"] is True
    v = (await klien.post("/api/pdf/templates/validate-script", headers=h,
                          json={"text": "{{jatuh_tempo}}", "doc_type": "purchase_order"})).json()
    assert v["ok"] is False and v["unknown"] == ["jatuh_tempo"]


async def test_token_jenis_terisi_dari_baris_info_dokumen():
    from services import pdf_service as ps
    doc = {"meta": [{"label": "Jatuh Tempo", "value": "05 Des 2026"}, {"label": "No. Pesanan Penjualan", "value": "SO-1"}],
           "items": []}
    cfg = {"intro_text": "Bayar sebelum {{jatuh_tempo}} untuk {{no_pesanan}} {{ekspedisi}}", "closing_note": ""}
    nilai = await ps.token_values(cfg, "ent_ksc", doc, "invoice")
    assert nilai == {"jatuh_tempo": "05 Des 2026", "no_pesanan": "SO-1"}
    assert ps.render_text(cfg["intro_text"], doc, {}, nilai) == "Bayar sebelum 05 Des 2026 untuk SO-1 {{ekspedisi}}"
    # baris info tidak ada → kosong (bukan galat)
    assert (await ps.token_values({"intro_text": "{{jatuh_tempo}}"}, "ent_ksc", {"meta": []}, "invoice")) == {"jatuh_tempo": ""}
