"""G9-A — penjaga: setiap pemanggil `put_object` memakai awalan path yang terdaftar di `penyimpanan_jenis`, sehingga letak
setiap jenis berkas (server atau Cloudflare) selalu keputusan sadar, bukan kebetulan."""
from __future__ import annotations

import re
from pathlib import Path

from services.penyimpanan_jenis import JENIS, jenis_dari

BACKEND = Path(__file__).resolve().parents[1]
_PUT = re.compile(r"(?:(?:storage_service|storage|st)\.put_object|(?<!def )\bsimpan_berkas)\(\s*([^,]+),")
_AWALAN_TEKS = re.compile(r"""^f?["']([^"'{]+/)""")
#: Awalan yang datang dari peubah: berkas → nilai yang mungkin (diperiksa masih benar di bawah).
_LEWAT_PEUBAH = {
    "services/return_attachment_service.py": ["sales_returns/", "purchase_returns/", "interco_returns/", "doc_amendments/"],
    # G4-A — bukti ongkir disalin ke dokumen pembayarannya (tagihan biaya atau kas kecil).
    "services/ongkir_service.py": ["vendor_bills/", "petty_expenses/"],
}


def _pemanggil():
    for p in sorted(BACKEND.glob("routers/*.py")) + sorted(BACKEND.glob("services/**/*.py")):
        nama = p.relative_to(BACKEND).as_posix()
        if nama in ("services/storage_service.py", "services/penyimpanan_awan.py", "services/berkas_awan.py"):
            continue
        teks = p.read_text(encoding="utf-8")
        for m in _PUT.finditer(teks):
            yield nama, teks, m


def _awalan(nama, teks, m):
    """Awalan path sebuah pemanggilan: teks langsung, `build_path(...)`, atau peubah yang diisi sebelumnya."""
    arg = m.group(1).strip()
    if not re.match(r"""f?["']|\w*\.?build_path""", arg):
        isi = re.findall(rf"\b{re.escape(arg)}\s*=\s*(.+)", teks[:m.start()])
        arg = isi[-1].strip() if isi else arg
    # Tetapan tingkat modul (`FOLDER_FOTO`, `COLL`) dibaca nilainya.
    tetap = dict(re.findall(r"""^([A-Z_]+)\s*=\s*["']([^"']+)["']""", teks, re.M))
    arg = re.sub(r"\{([A-Z_]+)\}", lambda x: tetap.get(x.group(1), x.group(0)), arg)
    arg = re.sub(r"build_path\(([A-Z_]+)", lambda x: f'build_path("{tetap.get(x.group(1), "")}"', arg)
    b = re.search(r"""build_path\(\s*f?["']([^"'{]+)""", arg)
    if b:
        return ["kn7/" + b.group(1).rstrip("/") + "/"]
    t = _AWALAN_TEKS.match(arg)
    return [t.group(1)] if t else _LEWAT_PEUBAH.get(nama, [])


def test_semua_pemanggil_put_object_terdaftar():
    ada = list(_pemanggil())
    assert len(ada) >= 20, "pemindai tidak lagi menemukan pemanggilnya"
    salah = []
    for nama, teks, m in ada:
        awalan = _awalan(nama, teks, m)
        baris = teks[:m.start()].count("\n") + 1
        if not awalan:
            salah.append(f"{nama}:{baris} awalan path tidak terbaca")
        salah += [f"{nama}:{baris} awalan '{a}' belum terdaftar" for a in awalan if not jenis_dari(a + "x.jpg")]
    assert not salah, "Daftarkan di services/penyimpanan_jenis.py:\n" + "\n".join(salah)


def test_penjaga_bisa_memerah():
    teks = 'p = storage.build_path("jenis_baru", "jpg")\nawait storage.put_object(p, data, ct)'
    m = _PUT.search(teks)
    assert _awalan("services/x.py", teks, m) == ["kn7/jenis_baru/"] and jenis_dari("kn7/jenis_baru/x.jpg") is None


def test_awalan_tidak_bertindihan_dan_yang_bukan_foto_tetap_di_server():
    semua = [(a, j) for j in JENIS for a in j.awalan]
    assert all(a.endswith("/") for a, _ in semua)
    assert not [(a, b) for a, _ in semua for b, _ in semua if a != b and a.startswith(b)]
    for p in ("exports/a.xlsx", "antrean/doc.jsonl", "rfid_archive/2026/x.gz", "hr/absen.jpg"):
        assert jenis_dari(p) is None, p


def test_bukti_uang_dan_persetujuan_disimpan_terus():
    for p in ("vendor_bills/", "petty_expenses/", "biaya_kirim/", "bank_statement_lines/", "cash_advance_settlements/", "reimbursement_claims/",
              "supplier_prepayments/", "tax_remittances/", "kn7/payment_reports/", "kn7/price_approvals/", "kn7/so_approvals/",
              "doc_amendments/"):
        assert jenis_dari(p + "x.jpg").simpan_terus, p
    for p in ("kn7/visit/", "kn7/customer-verification/", "kn7/product_media/", "initial_registration/"):
        assert not jenis_dari(p + "x.jpg").simpan_terus, p
