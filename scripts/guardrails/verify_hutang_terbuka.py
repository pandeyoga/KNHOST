#!/usr/bin/env python3
"""INV-HUTANG-01 (PP-22, PP-13, PP-11) — satu daftar hutang terbuka, satu tempat potongannya, dan harga PO yang sah.

KENAPA. Lonceng, meja, arus kas, kartu pemasok, dan Tanya KN dulu menghitung sisa hutang dan jatuh temponya sendiri-sendiri, jadi pemilik
mendapat beberapa jawaban untuk "berapa hutang kita". Nota debit dibaca di dua tempat dengan aturan berbeda. Harga PO yang belum disetujui
menilai barang yang datang.

YANG MERAH (statik, `ast`, atas `backend/services` dan `backend/routers`):
  [1] fungsi yang membaca DAFTAR tagihan atau voucher biaya masuk lalu menghitung sisa hutangnya sendiri, di luar `BOLEH_HITUNG`. Pakai
      `vendor_bill_service.open_payables`;
  [2] jatuh tempo hutang (`report_basis.jatuh_tempo_tagihan`) dihitung di luar `open_payables`: jadwal kontrabonnya terlewat;
  [3] nota debit yang masih bisa dipotong dicari di luar `nota_debit_service` (saringan `supplier_outcome` + `ap_credit`), atau potongan
      kontrabon jenis `purchase_return` dijumlah di luar situ: pemakaian di tempat lain tidak terhitung;
  [4] tempat membayar atau memotong di `PINTU` tidak lagi memanggil pembacanya (berpindah nama = daftar ini ikut diperbarui);
  [5] harga atau isi satuan PO dibaca langsung dari `isi_berlaku` di luar `BOLEH_ISI`. Pakai `po_persetujuan.po_berlaku`, `po_pricing`, atau
      `receiving_uom_service.barang_tugas`.

Pakai: python scripts/guardrails/verify_hutang_terbuka.py [--self-test]"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import G, Guard, R, ROOT, X  # noqa: E402

INV = "INV-HUTANG-01"
KOLEKSI = ("vendor_bills", "landed_cost_vouchers")
HITUNG = {"bill_financials", "voucher_financials"}
#: (berkas, fungsi) → kenapa bukan pembaca "hutang terbuka".
BOLEH_HITUNG: Dict[Tuple[str, str], str] = {
    ("services/vendor_bill_service.py", "open_payables"): "daftar hutangnya",
    ("services/landed_cost_service.py", "voucher_berhutang"): "bagian biaya masuk dari daftar yang sama",
    ("routers/landed_cost.py", "landed_cost_payables"): "layar Biaya Masuk: semua voucher, termasuk yang lunas",
    ("services/contra_bon_service.py", "_sisa_berubah"): "sisa faktur di satu kontrabon",
    ("services/ap_payment_service.py", "_plan_contra_bon"): "alokasi satu pembayaran",
    ("services/makloon_service.py", "makloon_360"): "nilai tiap tagihan di daftar dokumen mitra; hutangnya dari open_payables",
    ("services/supplier_service.py", "supplier_360"): "nilai tiap tagihan di kartu; hutangnya dari open_payables",
    ("services/makloon_loss_service.py", "deductible_bills"): "tagihan yang bisa dipotong klaim, termasuk yang menunggu faktur",
    ("services/marketing_cost_service.py", "campaign_bills"): "daftar tagihan satu kampanye",
    ("services/po_amendment_service.py", "_uang_pemasok"): "uang yang sudah keluar ke pemasok sebuah PO",
    ("services/po_close_settlement_service.py", "build"): "rekonsiliasi satu PO yang ditutup",
    ("services/supplier_advance_service.py", "kelebihan_bayar"): "tagihan yang dibayar LEBIH, bukan yang bersisa",
}
BOLEH_NOTA = {"services/nota_debit_service.py"}
BOLEH_ISI = {"services/po_persetujuan.py": "pintunya", "services/po_penolakan.py": "mengembalikan isinya", "routers/purchase_orders.py": "menghapusnya saat disetujui",
             "services/po_susun.py": "daftar barang yang disegarkan", "services/hpp_perkiraan.py": "baris PO berlaku", "services/supplier_service.py": "riwayat harga",
             "services/receiving_uom_service.py": "kolom yang dimuat untuk po_berlaku", "services/po_pricing.py": "kolom yang dimuat untuk po_berlaku"}
PINTU: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("services/alert_service.py", "job_ap_due"): ("open_payables",),
    ("services/work_desk_service.py", "_keu_hutang"): ("open_payables", "unbilled_receipts"),
    ("services/cashflow_forecast_service.py", "cashflow_forecast"): ("open_payables",),
    ("services/finance_tower_service.py", "_ap_summary"): ("open_payables",),
    ("services/analytics_engine.py", "_src_ap"): ("open_payables",),
    ("services/ai_tools.py", "list_records"): ("open_payables",),
    ("services/party_statement_service.py", "posisi_pemasok"): ("open_payables",),
    ("services/party_card.py", "supplier_card"): ("open_payables",),
    ("services/ap_party_service.py", "supplier_rows"): ("open_payables",),
    ("services/ap_party_service.py", "supplier_detail"): ("open_payables",),
    ("services/supplier_service.py", "supplier_360"): ("open_payables",),
    ("services/makloon_service.py", "makloon_360"): ("open_payables",),
    ("services/entity_lifecycle_service.py", "_open_balances"): ("open_payables",),
    ("services/subledger_check_service.py", "_pembantu"): ("open_payables", "nota_debit_terbuka"),
    ("services/subledger_check_service.py", "nota_debit_terbuka"): ("pakaian",),
    ("routers/vendor_bills.py", "vendor_bill_payables"): ("open_payables",),
    ("routers/vendor_bills.py", "_ap_reconciliation"): ("open_payables", "nota_debit_terbuka"),
    ("services/contra_bon_service.py", "billable_bills"): ("open_payables",),
    ("services/contra_bon_service.py", "available_credits"): ("tersedia", "uang_muka_tersedia"),
    ("services/contra_bon_service.py", "unbilled_receipts"): ("semua_baris",),
    ("services/grir_service.py", "list_grir"): ("semua_baris",),
    # PP-13 — setiap cara membayar menilai potongan yang sama.
    ("services/ap_payment_service.py", "_plan_vendor_bill"): ("_rencana_potongan",),
    ("services/ap_payment_service.py", "_plan_contra_bon"): ("_rencana_potongan", "potongan_bayar", "tolak_bila_kas_melewati_batas"),
    ("services/ap_payment_service.py", "_rencana_potongan"): ("usulan_potongan", "usulan_kontrabon", "_periksa_nota", "_dilewati"),
    ("services/ap_payment_service.py", "_apply_allocations"): ("teks_dilewati",),
    ("services/contra_bon_service.py", "pay"): ("kembali_menunggu",),
    ("services/contra_bon_service.py", "tarik_potongan"): ("kembali_menunggu", "periksa_bulan_tarik"),
    ("services/nota_debit_service.py", "pemakaian_bisa_ditarik"): ("periksa_bulan_tarik",),
    ("services/ap_payment_service.py", "pay_payable"): ("pesan", "pesan_potongan_bayar", "_lepas_pesanan"),
    ("services/purchase_return_service.py", "_urungkan"): ("tolak_bila_terpotong",),
    # PP-11 — nilai barang masuk dari isi PO yang sah.
    ("services/po_pricing.py", "po_line_net_unit_price"): ("po_berlaku",),
    ("services/inbound_complete_service.py", "complete_task"): ("barang_tugas", "po_line_net_unit_price"),
    ("services/receiving_uom_service.py", "task_context"): ("barang_tugas",),
    ("services/isi_tagihan.py", "cocokkan_po"): ("po_berlaku",),
    ("services/receiving_uom_service.py", "barang_tugas"): ("berpatokan", "menurut_baris"),
    ("services/tagihan_po_service.py", "_ke_satuan_po"): ("berpatokan", "menurut_baris"),
    ("services/vendor_bill_service.py", "_qty_in_po_unit"): ("berpatokan", "menurut_baris"),
    ("routers/purchase_orders.py", "approve_purchase_order"): ("harga_berganti_sesudah_datang",),
}


def _berkas(root: Path) -> Iterator[Tuple[str, ast.Module]]:
    for d in ("services", "routers"):
        for p in sorted((root / "backend" / d).rglob("*.py")):
            yield str(p.relative_to(root / "backend")), ast.parse(p.read_text(encoding="utf-8"))


def _koleksi(n: ast.AST) -> str:
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("db", "_db"):
        return n.attr
    if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in ("db", "_db") and isinstance(n.slice, ast.Constant):
        return str(n.slice.value)
    return ""


def _panggilan(fn: ast.AST) -> set:
    """Nama yang dipanggil, atau dipakai sebagai pilihan yang lalu dipanggil (`(a if x else b)(…)`)."""
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Call):
            for x in (ast.walk(n.func) if isinstance(n.func, ast.IfExp) else [n.func]):
                out |= {x.attr} if isinstance(x, ast.Attribute) else {x.id} if isinstance(x, ast.Name) else set()
    return out


def _daftar(fn: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("find", "aggregate") and _koleksi(n.func.value) in KOLEKSI
               for n in ast.walk(fn))


def _teks(fn: ast.AST) -> set:
    return {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def periksa(root: Path = ROOT, pintu: Dict[Tuple[str, str], Tuple[str, ...]] | None = None) -> Guard:
    g = Guard(INV, "satu daftar hutang terbuka, satu tempat potongannya, dan harga PO yang sah")
    pintu = PINTU if pintu is None else pintu
    fungsi: Dict[Tuple[str, str], set] = {}
    for nama, pohon in _berkas(root):
        g.bump()
        for fn in ast.walk(pohon):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            dipanggil, teks = _panggilan(fn), _teks(fn)
            fungsi[(nama, fn.name)] = dipanggil
            if _daftar(fn) and (dipanggil & HITUNG or "amount_paid" in teks) and (nama, fn.name) not in BOLEH_HITUNG:
                g.add(f"[1] {nama}:{fn.lineno} {fn.name} menghitung sisa hutang dari daftar tagihannya sendiri. Pakai vendor_bill_service.open_payables.")
            if "jatuh_tempo_tagihan" in dipanggil and fn.name != "open_payables":
                g.add(f"[2] {nama}:{fn.lineno} {fn.name} menghitung jatuh tempo hutang sendiri. Pakai butir `due` dari open_payables.")
            if nama not in BOLEH_NOTA:
                for d in ast.walk(fn):
                    if isinstance(d, ast.Dict):
                        isi = {k.value: v.value for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
                        if isi.get("supplier_outcome") == "ap_credit" and isi.get("status") == "approved":
                            g.add(f"[3] {nama}:{d.lineno} mencari nota debit yang bisa dipotong sendiri. Pakai nota_debit_service.tersedia.")
        if nama not in BOLEH_NOTA:
            for fn in ast.walk(pohon):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and {"deductions.ref_id", "purchase_return"} <= _teks(fn) and "amount" in _teks(fn):
                    g.add(f"[3] {nama}:{fn.lineno} {fn.name} menjumlah potongan nota debit sendiri. Pakai nota_debit_service.pakaian.")
        if nama not in BOLEH_ISI:
            for n in ast.walk(pohon):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.split(".")[0] == "isi_berlaku":
                    g.add(f"[5] {nama}:{n.lineno} membaca isi_berlaku sendiri. Pakai po_persetujuan.po_berlaku atau po_pricing.")
    for (berkas, nama), wajib in pintu.items():
        if (berkas, nama) not in fungsi:
            g.add(f"[4] {berkas} tidak punya fungsi {nama} lagi. Perbarui daftar PINTU di pemeriksa ini.")
            continue
        kurang = [w for w in wajib if w not in fungsi[(berkas, nama)]]
        if kurang:
            g.add(f"[4] {berkas}: {nama} tidak memanggil {', '.join(kurang)}.")
    return g


#: (nama kasus, berkas, isi, tanda yang harus muncul; "" = tidak boleh memerah)
KASUS: List[Tuple[str, str, str, str]] = [
    ("sisa dihitung sendiri", "services/x.py", "async def total(db):\n    async for b in db.vendor_bills.find({}):\n        n = bill_financials(b)\n", "[1]"),
    ("sisa dari amount_paid", "services/x.py", "async def total(db):\n    return [b['grand_total'] - b['amount_paid'] async for b in db.vendor_bills.find({})]\n", "[1]"),
    ("voucher dihitung sendiri", "services/x.py", "async def v(db):\n    async for b in db.landed_cost_vouchers.find({}):\n        voucher_financials(b)\n", "[1]"),
    ("jatuh tempo sendiri", "services/x.py", "async def t(b):\n    return await rb.jatuh_tempo_tagihan(b, {})\n", "[2]"),
    ("nota debit dicari sendiri", "services/x.py", "async def n(db):\n    return await db.purchase_returns.find({'status': 'approved', 'supplier_outcome': 'ap_credit'}).to_list(None)\n", "[3]"),
    ("potongan dijumlah sendiri", "services/x.py", "async def n(db):\n    async for c in db.contra_bons.find({'deductions.ref_id': 'r'}):\n        if c['kind'] == 'purchase_return':\n            s = c['amount']\n", "[3]"),
    ("pintu lupa potongan", "services/y.py", "async def bayar(a):\n    return a\n", "[4]"),
    ("isi_berlaku dibaca sendiri", "services/x.py", "def h(po):\n    return po.get('isi_berlaku')\n", "[5]"),
    ("satu tagihan boleh", "services/x.py", "async def satu(db, i):\n    return bill_financials(await db.vendor_bills.find_one({'id': i}))\n", ""),
    ("memakai pintunya", "services/x.py", "async def total():\n    return sum(x['fin']['outstanding'] for x in await open_payables({}))\n", ""),
]


def self_test() -> int:
    salah = []
    for nama, berkas, isi, tanda in KASUS:
        with tempfile.TemporaryDirectory() as t:
            for d in ("services", "routers"):
                (Path(t) / "backend" / d).mkdir(parents=True)
            (Path(t) / "backend" / berkas).write_text(isi, encoding="utf-8")
            hasil = periksa(Path(t), {("services/y.py", "bayar"): ("_rencana_potongan",)} if tanda == "[4]" else {}).violations
            if (tanda and not any(v.startswith(tanda) for v in hasil)) or (not tanda and hasil):
                salah.append(f"{nama}: {hasil or 'tidak memerah'}")
    for s in salah:
        print(f"{R}✗{X} {s}")
    print(f"{R}[FAIL]{X} self-test" if salah else f"{G}[PASS]{X} self-test {len(KASUS)} kasus")
    return 1 if salah else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else periksa().finish())
