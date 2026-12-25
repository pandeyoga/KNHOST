"""G5-D — kesehatan pengaturan: hanya fungsi yang dirujuk yang diurai, isinya sama dengan mengurai seluruh berkas."""
import ast
import os

import pytest


@pytest.fixture()
def ch(monkeypatch):
    from services import config_health as ch
    akar = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    monkeypatch.setattr(ch, "BACKEND", akar)
    monkeypatch.setattr(ch, "FRONTEND", os.path.join(os.path.dirname(akar), "frontend", "src"))
    return ch


def test_potongan_fungsi_sama_dengan_seluruh_berkas(ch):
    import config_registry as registry
    refs = sorted({r for e in registry.all_entries() for r in e["consumers"] if ".py:" in r})
    beda, ragu = [], 0
    for ref in refs:
        path, fn = ch._resolve_path(ref), ref.split(":", 1)[1].strip()
        if not os.path.exists(path):
            continue
        text = ch._read(path)
        try:
            cepat = ch._badan_fungsi_cepat(path, text, fn)
        except ch._TakPasti:
            ragu += 1
            continue
        if cepat != ch._badan_fungsi_penuh(path, text, fn):
            beda.append(ref)
    assert beda == [] and len(refs) > 300   # 400 rujukan saat ditulis; batasnya hanya memastikan daftarnya tidak kosong
    assert ragu <= len(refs) // 20, f"{ragu} dari {len(refs)} masih mengurai seluruh berkas"


def test_laporan_pertama_tidak_mengurai_semua_berkas(ch, monkeypatch):
    for isi in (ch._CACHE, ch._TREES, ch._BARIS, ch._FUNGSI):
        isi.clear()
    besar, asli = [], ast.parse
    monkeypatch.setattr(ch.ast, "parse", lambda teks, *a, **k: besar.append(len(teks)) or asli(teks, *a, **k))
    r = ch._susun()
    assert r["total"] > 400
    assert sum(besar) < 6_000_000, f"{sum(besar)} huruf diurai"
