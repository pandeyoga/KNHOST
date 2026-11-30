"""G3-B T2 — satu pembaca "nilai pada tanggal X" untuk SEMUA kunci bertanggal (rencana
`docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`; audit 29 Nov 00 §(c) c7 butir 3).

Statik: tiap kunci registry `bertanggal` punya paling sedikit satu fungsi pemakai Python (`consumers`
"berkas.py:fungsi") yang membacanya lewat `config_resolver.nilai_pada` / `nilai_pada_banyak` — bukan `value_of`
(selalu "sekarang") atau `resolve(at=…)` sendiri-sendiri dengan cara hitung tanggal masing-masing.

Perilaku: pembaca lama yang dialihkan memberi angka yang sama — PPh 21 (`aturan_pph21`), pengali capaian komisi
(`aturan_capaian`), jenis uang dibayar (`jenis_uang_dibayar`) — termasuk jadwal yang mulai sesudah tanggal baca.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

import config_registry as registry
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

BACKEND = Path(__file__).resolve().parents[1]
#: `timpa_bertanggal` = `nilai_pada_banyak` untuk pembaca dokumen lama.
PEMBACA = {"nilai_pada", "nilai_pada_banyak", "timpa_bertanggal"}


def _fungsi(berkas: str, nama: str):
    pohon = ast.parse((BACKEND / berkas).read_text(encoding="utf-8"))
    for node in ast.walk(pohon):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == nama:
            return node
    return None


def _memanggil_pembaca(node) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            nama = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if nama in PEMBACA:
                return True
    return False


def test_G3B_T2_U1_tiap_kunci_bertanggal_dibaca_lewat_pembaca_umum():
    kunci = [e for e in registry.all_entries() if e["bertanggal"] and e["status"] == "active"]
    assert len(kunci) >= 10
    tanpa = []
    for e in kunci:
        cocok = False
        for c in e["consumers"]:
            berkas, _, nama = c.partition(":")
            if not berkas.endswith(".py") or not nama:
                continue
            node = _fungsi(berkas, nama)
            if node is not None and _memanggil_pembaca(node):
                cocok = True
                break
        if not cocok:
            tanpa.append(e["key"])
    assert tanpa == [], f"kunci bertanggal tanpa pemakai lewat nilai_pada/nilai_pada_banyak: {tanpa}"


async def test_G3B_T2_U2_pemakai_lama_tetap_sama(aplikasi, db):
    """Jadwal yang mulai sesudah tanggal baca tidak ikut terbaca; sesudah tanggalnya terbaca (perilaku lama)."""
    from services import commission_rules, hr_payroll_service as pay, komisi_kb0
    keys = ("hr.pph21.biaya_jabatan_pct", "commission.achievement_multiplier", "insentif.jenis_uang_dibayar")
    await db.config_values.delete_many({"key": {"$in": list(keys)}})
    try:
        await resolver.set_value("hr.pph21.biaya_jabatan_pct", 6.0, reason="uji G3-B T2", effective_from="2027-01-01")
        assert (await pay.aturan_pph21("2026-12-31"))["biaya_jabatan_pct"] == 5.0
        assert (await pay.aturan_pph21("2027-01-31"))["biaya_jabatan_pct"] == 6.0
        await resolver.set_value("commission.achievement_multiplier", True, reason="uji G3-B T2",
                                 effective_from="2027-01-01")
        assert (await commission_rules.aturan_capaian(
            "ent_ksc", at=commission_rules.akhir_bulan_wib("2026-12")))["aktif"] is False
        assert (await commission_rules.aturan_capaian(
            "ent_ksc", at=commission_rules.akhir_bulan_wib("2027-01")))["aktif"] is True
        await resolver.set_value("insentif.jenis_uang_dibayar", ["kas"], reason="uji G3-B T2",
                                 effective_from="2027-01-01")
        assert await komisi_kb0.jenis_uang_dibayar("ent_ksc", "2026-12") == frozenset({"kas", "deposit",
                                                                                       "titipan_bank"})
        assert await komisi_kb0.jenis_uang_dibayar("ent_ksc", "2027-01") == frozenset({"kas"})
    finally:
        await db.config_values.delete_many({"key": {"$in": list(keys)}})


def test_G3B_T2_U3_dampak_kunci_lama_bertanggal_menyebut_nilai_lama():
    """Perbaikan putaran 1 (I3, keputusan lead) — teks "Kalau diubah" setiap kunci lama yang dijadikan bertanggal (PPN,
    BPJS, lembur, denda) menulis kalimat baku: nilai baru tidak berlaku untuk dokumen bertanggal sebelumnya."""
    kalimat = getattr(registry, "KALIMAT_BERTANGGAL", "")
    assert kalimat == "Dokumen bertanggal sebelum tanggal berlaku tetap memakai nilai lama."
    kunci = [e for e in registry.all_entries() if e.get("awal_dari_lama")]
    assert len(kunci) == 27
    assert [e["key"] for e in kunci if kalimat not in e["impact"]] == []
    assert "SEMUA tagihan baru" not in registry.require("tax.ppn_rate")["impact"]
