"""G3-D T1 — inventaris jenis dokumen + penjaga registri cetak (N3-a).

Setiap jenis nomor (`doc_number_kinds`) wajib punya jenis cetak di `DOC_REGISTRY` (lewat `KIND_PRINT`) atau pengecualian
tertulis beralasan (`NOT_PRINTED`). Jenis nomor baru tanpa keputusan memerahkan uji ini.
"""
from __future__ import annotations

import os

import doc_number_kinds as dnk
from services import doc_print_inventory as inv

BERKAS = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "dokumen", "INVENTARIS_JENIS_DOKUMEN.md")


def test_penjaga_lulus_di_kode_sekarang():
    assert inv.pelanggaran() == []


def test_setiap_jenis_nomor_punya_keputusan_cetak():
    tanpa = [k for k in dnk.KINDS if k not in inv.KIND_PRINT and k not in inv.NOT_PRINTED]
    assert tanpa == []
    assert not (set(inv.KIND_PRINT) & set(inv.NOT_PRINTED))


def test_jenis_nomor_baru_tanpa_entri_memerahkan(monkeypatch):
    baru = dict(dnk.KINDS)
    baru["zzz"] = {"kind": "zzz", "label": "Dokumen Uji Baru", "group": "Keuangan", "collection": "zzz_docs"}
    monkeypatch.setattr(dnk, "KINDS", baru)
    pesan = inv.pelanggaran()
    assert len(pesan) == 1 and "zzz" in pesan[0] and "belum punya entri registri cetak" in pesan[0]


def test_pengecualian_tanpa_alasan_atau_basi_memerahkan(monkeypatch):
    monkeypatch.setitem(inv.NOT_PRINTED, "cf", {"status": "tidak_dicetak", "alasan": " ", "paket": ""})
    monkeypatch.setitem(inv.NOT_PRINTED, "tidak_ada", {"status": "ditunda", "alasan": "x", "paket": ""})
    pesan = " | ".join(inv.pelanggaran())
    assert "tanpa alasan tertulis" in pesan and "entri basi" in pesan and "ditunda tanpa paket" in pesan


def test_jenis_registri_tanpa_peta_memerahkan(monkeypatch):
    from services import pdf_resolvers
    monkeypatch.setitem(pdf_resolvers.DOC_REGISTRY, "jenis_liar", {"label": "Liar", "collection": "x", "module": "order",
                                                                     "esignable": False, "resolver": None})
    assert any("jenis_liar" in p for p in inv.pelanggaran())


def test_berkas_inventaris_sama_dengan_bangkitan():
    with open(BERKAS, encoding="utf-8") as f:
        assert f.read() == inv.render_markdown(), "Bangkitkan ulang docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md (lihat §5 berkas)."


def test_bkk_bkm_dan_slip_tercatat_sebagai_ditunda():
    assert inv.NOT_PRINTED["slip"]["status"] == "ditunda" and inv.NOT_PRINTED["slip"]["paket"]
    # G5-C (BK-1) — BKK/BKM sudah dibangun: transaksi kas dicetak lewat jenis nomor `bkk`/`bkm` (dokumen Bukti Kas).
    assert inv.NOT_PRINTED["cash"]["status"] == "tidak_dicetak" and "Bukti Kas" in inv.NOT_PRINTED["cash"]["alasan"]
    assert (inv.KIND_PRINT["bkk"], inv.KIND_PRINT["bkm"]) == ("cash_voucher_out", "cash_voucher_in")
