#!/usr/bin/env python3
"""INV-SATU-FAKTUR-01 (PP-15) — satu faktur, satu surat jalan, satu perjalanan hanya dicatat dan dibayar sekali.

KENAPA. Ongkir, biaya masuk, tagihan biaya, dan draf bulanan dulu memeriksa nomor faktur hanya di daftarnya sendiri, dan surat jalan hanya
diperiksa di Kedatangan. Faktur ekspedisi yang sama dibayar dua kali, dan kain satu surat jalan masuk stok dua kali.

YANG MERAH (statik, `ast`, atas `backend/services` dan `backend/routers`):
  [1] pintu di `PINTU` tidak lagi bertanya ke pemeriksanya (berpindah nama = daftar ini ikut diperbarui);
  [2] nomor surat jalan pemasok disimpan berkas yang tidak dikenal: pintu barang masuk baru wajib lewat `mungkin_kembar.tanya_surat_jalan`;
  [3] tempat nomor faktur dicatat (`isi_tagihan.SUMBER_NOMOR`) tidak ikut dicari `mungkin_kembar.SUMBER`.

Pakai: python scripts/guardrails/verify_satu_faktur.py [--self-test]"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import G, Guard, R, ROOT, X  # noqa: E402

INV = "INV-SATU-FAKTUR-01"
#: Tempat mencatat → yang wajib dipanggilnya sebelum menyimpan.
PINTU: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("services/isi_tagihan.py", "lahirkan"): ("_simpan_sekali",),
    ("services/isi_tagihan.py", "lahirkan_biaya_masuk"): ("_simpan_sekali",),
    ("services/isi_tagihan.py", "_simpan_sekali"): ("kunci_pesanan", "tanya_tagihan", "_nomor_dipakai"),
    ("services/bank_line_booking_service.py", "_catat_tagihan_biaya"): ("tanya_pembayaran",),
    ("services/isi_tagihan.py", "tolak_nomor_ganda"): ("_nomor_dipakai", "_pesan_di_tempat_lain"),
    ("services/expense_bill_service.py", "buat"): ("tanya_tagihan", "tanya_belum_dibayar", "pesan_untuk_tagihan", "tanya_aset"),
    ("services/expense_bill_service.py", "ajukan"): ("tanya_tagihan",),
    ("services/expense_bill_service.py", "ubah"): ("periksa_nilai_tagihan",),
    ("services/marketing_cost_service.py", "record_cost"): ("tanya_tagihan",),
    ("services/marketing_cost_service.py", "create_campaign_bill"): ("tanya_tagihan",),
    ("services/fixed_asset_service.py", "create_asset"): ("tanya_aset",),
    ("services/return_logistics_service.py", "_simpan"): ("tolak_bila_pengganti_tercatat", "rekening"),
    ("services/ongkir_service.py", "catat"): ("_tolak_bila_di_retur",),
    ("services/makloon_order_service.py", "receive_step"): ("_periksa_nomor_mitra",),
    ("services/makloon_order_service.py", "record_service_step"): ("_periksa_nomor_mitra",),
    ("services/makloon_order_service.py", "_periksa_nomor_mitra"): ("tanya_surat_jalan", "tolak_nomor_ganda"),
    ("services/goods_receipt_service.py", "start_count"): ("tanya_surat_jalan",),
    ("services/inbound_complete_service.py", "complete_task"): ("tanya_surat_jalan",),
    ("routers/landed_cost.py", "create_landed_cost"): ("tanya_tagihan",),
    ("routers/manual_receipt.py", "create_manual_receipt"): ("tanya_surat_jalan",),
    ("routers/manual_receipt.py", "post_manual_receipt"): ("tanya_surat_jalan",),
    ("routers/petty_expenses.py", "create_petty_expense"): ("tanya_kas_kecil",),
}
KOLOM_SJ = {"supplier_dn", "supplier_dn_number"}
#: Berkas yang boleh menulis nomor surat jalan pemasok → alasannya.
KENAL_SJ = {
    "services/inbound_complete_service.py": "terima per PO", "services/manual_receipt_service.py": "Barang Masuk Manual",
    "services/makloon_order_service.py": "order makloon", "services/goods_receipt_close_service.py": "meneruskan nomor Kedatangan",
    "services/makloon_kiriman_service.py": "meneruskan nomor Kedatangan", "services/makloon_receipt_qc.py": "tugas QC, menyalin nomor penerimaannya",
    "services/lot_trace_service.py": "membaca riwayat lot"}


def _nama(c: ast.Call) -> str:
    return c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")


def _kunci_kamus(akar: Path, berkas: str, nama: str) -> Set[str]:
    for n in ast.parse((akar / "backend" / berkas).read_text(encoding="utf-8")).body:
        sasaran = n.target if isinstance(n, ast.AnnAssign) else (n.targets[0] if isinstance(n, ast.Assign) else None)
        if getattr(sasaran, "id", "") == nama and isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


def periksa(akar: Path = ROOT) -> Guard:
    g = Guard(INV, "satu faktur, surat jalan, dan perjalanan dicatat sekali")
    pohon: Dict[str, ast.AST] = {}
    for d in ("services", "routers"):
        for p in sorted((akar / "backend" / d).glob("*.py")):
            teks, rel = p.read_text(encoding="utf-8"), f"{d}/{p.name}"
            if rel in {b for b, _ in PINTU} or any(k in teks for k in KOLOM_SJ):
                pohon[rel] = ast.parse(teks)
    for (berkas, fungsi), wajib in PINTU.items():
        g.bump(len(wajib))
        fn = next((n for n in ast.walk(pohon.get(berkas, ast.Module([], []))) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fungsi), None)
        dipanggil = {_nama(c) for c in ast.walk(fn) if isinstance(c, ast.Call)} if fn else set()
        for w in wajib:
            if w not in dipanggil:
                g.add(f"[1] {berkas} `{fungsi}` tidak lagi memanggil `{w}`")
    for rel, t in pohon.items():
        for n in (x for x in ast.walk(t) if isinstance(x, ast.Dict)):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value in KOLOM_SJ and not isinstance(v, (ast.Constant, ast.Dict)) and rel not in KENAL_SJ and rel != "services/mungkin_kembar.py":
                    g.add(f"[2] {rel}:{n.lineno} menyimpan `{k.value}` di luar pintu yang dikenal")
        g.bump()
    kurang = _kunci_kamus(akar, "services/isi_tagihan.py", "SUMBER_NOMOR") - _kunci_kamus(akar, "services/mungkin_kembar.py", "SUMBER")
    for x in sorted(kurang):
        g.add(f"[3] `{x}` ada di SUMBER_NOMOR tetapi tidak dicari mungkin_kembar.SUMBER")
    return g


def uji_diri() -> int:
    rusak: List[Tuple[str, str, str, str]] = [
        ("[1]", "services/expense_bill_service.py", "mungkin_kembar.tanya_tagihan(", "tidak_ditanya("),
        ("[1]", "services/makloon_order_service.py", "mungkin_kembar.tanya_surat_jalan(", "tidak_ditanya("),
        ("[1]", "services/bank_line_booking_service.py", "mungkin_kembar.tanya_pembayaran(", "tidak_ditanya("),
        ("[1]", "services/ongkir_service.py", "await _tolak_bila_di_retur(rows)", "pass"),
        ("[2]", "services/foto_kedatangan.py", "", "async def simpan(x):\n    await db.kiriman.insert_one({'id': 1, 'supplier_dn_number': x})\n"),
        ("[3]", "services/isi_tagihan.py", '    "landed_cost_vouchers": (', '    "faktur_foto": ("a", "b", ("draft",)),\n    "landed_cost_vouchers": ('),
    ]
    benar = "async def baca(x):\n    return await db.goods_receipts.find_one({'id': x}, {'supplier_dn_number': 1})\n"
    gagal = [f"pohon asli merah: {v}" for v in periksa().violations]
    with tempfile.TemporaryDirectory() as t:
        akar = Path(t)
        for d in ("services", "routers"):
            (akar / "backend" / d).mkdir(parents=True)
        for f in {b for b, _ in PINTU} | set(KENAL_SJ) | {"services/mungkin_kembar.py"}:
            (akar / "backend" / f).write_text((ROOT / "backend" / f).read_text(encoding="utf-8"), encoding="utf-8")
        for no, berkas, cari, ganti in [*rusak, ("", "services/foto_kedatangan.py", "", benar)]:
            p = akar / "backend" / berkas
            asli = p.read_text(encoding="utf-8") if p.exists() else ""
            if cari and cari not in asli:
                gagal.append(f"contoh {no} {berkas}: '{cari}' tidak ada lagi")
                continue
            p.write_text(asli.replace(cari, ganti) if cari else ganti, encoding="utf-8")
            hasil = periksa(akar).violations
            p.write_text(asli, encoding="utf-8")
            if no and not any(v.startswith(no) for v in hasil):
                gagal.append(f"{no} {berkas}: pelanggaran tidak terlihat")
            if not no and hasil:
                gagal.append(f"kode yang benar dituduh: {hasil}")
    for x in gagal:
        print(f"{R}✗{X} {x}")
    print(f"{R if gagal else G}[UJI DIRI {'GAGAL' if gagal else 'LULUS'}]{X} {len(rusak)} pelanggaran buatan, 1 contoh benar")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else periksa().finish())
