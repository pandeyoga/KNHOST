#!/usr/bin/env python3
"""INV-ISI-TAGIHAN-01 (PP-12) — isi tagihan pemasok diperiksa satu aturan, dari cara mencatat yang mana pun.

KENAPA. Tagihan dari PO, faktur jasa makloon, tagihan biaya, tagihan kampanye, dan biaya masuk dulu memeriksa nomor, tanggal, PPN, dan
selisihnya masing-masing: faktur yang sama ditolak di satu pintu dan lolos di pintu lain. Pemeriksanya sekarang satu
(`backend/services/isi_tagihan.py`), begitu juga tempat menyimpannya. Pintu baru (foto, Tanya KN, impor) wajib lewat situ.

YANG MERAH (statik, `ast`, atas `backend/services` dan `backend/routers`):
  [1] tagihan (`vendor_bills`, `landed_cost_vouchers`) disimpan di luar `isi_tagihan.lahirkan` / `lahirkan_biaya_masuk`;
  [2] pengaturan ambang isi tagihan dibaca di luar pemeriksanya: batas yang sama dihitung dengan cara kedua;
  [3] `evaluate_match` dipanggil di luar pemeriksanya: pencocokan PO kedua;
  [4] nomor, tanggal, atau PPN tagihan ditulis langsung ke dokumennya, tanpa hasil `kepala` dan `pajak`;
  [5] tempat mencatat, menyetujui, atau menilai retur di `PINTU` tidak lagi memanggil pemeriksanya (berpindah nama = daftar ini ikut diperbarui);
  [6] tagihan dicari menurut `po_id` saja: faktur untuk beberapa PO hanya terbaca di PO pertamanya;
  [7] retur atas sebuah PO dibaca dengan `stock_adjusted` tertulis sendiri, bukan `purchase_return_doc_state.DIBUKUKAN`: retur yang belum
      disetujui atau barangnya sudah kembali ikut terhitung;
  [8] nilai dokumen dibaca `grand_total or total_amount`: yang nilainya nol (seluruhnya gratis) terbaca sebesar jumlah sebelum diskonnya.

Pakai: python scripts/guardrails/verify_isi_tagihan.py [--self-test]"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import G, Guard, R, ROOT, X  # noqa: E402

INV = "INV-ISI-TAGIHAN-01"
PEMERIKSA = "services/isi_tagihan.py"
KOLEKSI = ("vendor_bills", "landed_cost_vouchers")
SIMPAN = {"insert_one", "insert_many", "replace_one", "find_one_and_replace"}
UBAH = {"update_one", "update_many", "find_one_and_update"}
KUNCI = {"purchasing.bill_diff_max_rupiah", "purchasing.bill_date_max_past_days", "purchasing.bill_date_max_future_days",
         "makloon.toleransi_selisih_faktur_pct", "makloon.selisih_faktur_diabaikan_rp", "tagihan_biaya.wajib_lampiran"}
BACA = {"find", "find_one", "count_documents", "distinct", "aggregate"}
#: Simulator Pusat Pengaturan menghitung contoh dengan nilai yang belum disimpan, memakai pencocok yang sama.
BOLEH_KUNCI = {"services/config_simulator.py"}
BOLEH_COCOK = {"services/config_simulator.py": "contoh hitungan di Pusat Pengaturan",
               "services/contra_bon_service.py": "alasan pengecualian kontrabon dari satu tagihan (tanpa basis data)"}
#: Berkas yang sedang dikerjakan paket lain; dibetulkan di sana.
BOLEH_NOL = {"services/dispatch_payment_gate.py"}
ISI = {"supplier_invoice_no", "nomor_kunci", "bill_date", "ppn_amount", "supplier_npwp"}
#: Tempat mencatat → pemeriksa yang wajib dipanggilnya (langsung atau lewat pembantu di berkas yang sama).
PINTU: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("services/tagihan_po_service.py", "susun"): ("kepala", "pajak", "cocokkan_po"),
    ("services/makloon_ap_service.py", "_isi_faktur"): ("kepala", "pajak"),
    ("services/makloon_ap_service.py", "kolom_terima"): ("kepala", "pajak"),
    ("services/expense_bill_service.py", "_isi"): ("kepala", "pajak"),
    ("services/marketing_cost_service.py", "create_campaign_bill"): ("kepala", "pajak", "lahirkan"),
    ("routers/landed_cost.py", "create_landed_cost"): ("kepala", "pajak", "lahirkan_biaya_masuk"),
    ("routers/input_tax.py", "create_input_tax"): ("periksa_nsfp",),
    ("routers/vendor_bills.py", "approve_vendor_bill"): ("cocokkan_lagi",),
    # Hutang dan nota debit selalu ke pemasok PO-nya, dan pemasok PO tidak berganti selama ada tagihan atau retur atas PO itu.
    ("services/isi_tagihan.py", "cocokkan_po"): ("beda_pemasok",),
    ("routers/vendor_bills.py", "_do_submit"): ("kunci_po", "cocokkan_po", "pesan_melebihi"),
    ("services/po_amendment_service.py", "_terapkan"): ("alasan_pemasok_terkunci", "saringan_po"),
    ("services/purchase_return_service.py", "create_purchase_return"): ("hargai", "beda_pemasok"),
    # Yang dibukukan = yang dilihat, di setiap pintu yang memutus retur.
    ("services/purchase_return_service.py", "approve_and_adjust_stock"): ("beda_pemasok", "pastikan_dilihat"),
    ("services/purchase_return_service.py", "supplier_accept"): ("beda_pemasok", "pastikan_dilihat"),
    ("services/purchase_return_service.py", "_retotal"): ("hargai",),
    ("services/purchase_return_service.py", "_tuntaskan_finalisasi"): ("_kunci_po", "segarkan", "pastikan_dilihat"),
    ("services/purchase_return_service.py", "_tuntaskan_batal"): ("_kunci_po",),
    ("routers/vendor_bills.py", "_batalkan_tagihan"): ("kunci_po",),
    ("services/qc_service.py", "_create_qc_return"): ("hargai",),
}


def _koleksi(n: ast.AST) -> str:
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("db", "_db", "database"):
        return n.attr
    if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in ("db", "_db", "database") and isinstance(n.slice, ast.Constant):
        return str(n.slice.value)
    return ""


def _berkas(root: Path) -> Iterator[Tuple[str, ast.Module]]:
    for d in ("services", "routers"):
        for p in sorted((root / "backend" / d).rglob("*.py")):
            yield str(p.relative_to(root / "backend")), ast.parse(p.read_text(encoding="utf-8"))


def _set(call: ast.Call) -> set:
    """Kunci tetap di `$set` / `$setOnInsert` panggilan ubah ini."""
    out = set()
    for d in ast.walk(call):
        if isinstance(d, ast.Dict):
            for k, v in zip(d.keys, d.values):
                if isinstance(k, ast.Constant) and k.value in ("$set", "$setOnInsert") and isinstance(v, ast.Dict):
                    out |= {x.value for x in v.keys if isinstance(x, ast.Constant)}
    return out


def _kolom_dibaca(n: ast.AST) -> str:
    """`x.get("kolom")`, juga di dalam satu pembungkus (`to_cents(...)`)."""
    if isinstance(n, ast.Call) and not isinstance(n.func, ast.Attribute) and len(n.args) == 1:
        n = n.args[0]
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args and isinstance(n.args[0], ast.Constant):
        return str(n.args[0].value)
    return ""


def _panggilan(fn: ast.AST) -> set:
    return {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "") for n in ast.walk(fn) if isinstance(n, ast.Call)}


def _kunci(saring: ast.AST) -> set:
    return {k.value for d in ast.walk(saring) if isinstance(d, ast.Dict) for k in d.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def _po_tunggal(call: ast.Call, cara: str) -> bool:
    """Saringan tertulis `{"po_id": …}` (atau `distinct("po_id")`) tanpa `po_ids`."""
    if not call.args:
        return False
    if cara == "distinct" and isinstance(call.args[0], ast.Constant) and call.args[0].value == "po_id":
        return True
    kunci = _kunci(call.args[1] if cara == "distinct" and len(call.args) > 1 else call.args[0])
    return "po_id" in kunci and not any(k.startswith("po_ids") for k in kunci)


def periksa(root: Path = ROOT) -> Guard:
    g = Guard(INV, "isi tagihan pemasok diperiksa satu aturan, dari cara mencatat yang mana pun")
    fungsi: Dict[str, Dict[str, set]] = {}
    for nama, pohon in _berkas(root):
        g.bump()
        fungsi[nama] = {f.name: _panggilan(f) for f in ast.walk(pohon) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if nama == PEMERIKSA:
            continue
        for n in ast.walk(pohon):
            if isinstance(n, ast.Constant) and n.value in KUNCI and nama not in BOLEH_KUNCI:
                g.add(f"[2] {nama}:{n.lineno} membaca pengaturan {n.value} sendiri. Pakai isi_tagihan.ambang, tanggal_faktur, atau wajib_lampiran.")
            if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and nama not in BOLEH_NOL:
                kolom = [_kolom_dibaca(v) for v in n.values]
                if "grand_total" in kolom and "total_amount" in kolom[kolom.index("grand_total"):]:
                    g.add(f"[8] {nama}:{n.lineno} membaca nilai nol sebagai tidak terisi. Pakai core_utils.total_dokumen.")
            if not isinstance(n, ast.Call):
                continue
            cara = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if cara == "evaluate_match" and nama not in BOLEH_COCOK:
                g.add(f"[3] {nama}:{n.lineno} mencocokkan tagihan dengan PO sendiri. Pakai isi_tagihan.cocokkan_po.")
            if not isinstance(n.func, ast.Attribute) or _koleksi(n.func.value) not in (*KOLEKSI, "purchase_returns"):
                continue
            kol = _koleksi(n.func.value)
            if kol == "purchase_returns":
                if cara in BACA and n.args and {"po_id", "stock_adjusted"} <= _kunci(n.args[0]):
                    g.add(f"[7] {nama}:{n.lineno} menilai sendiri retur mana yang sudah dibukukan. Pakai purchase_return_doc_state.DIBUKUKAN.")
                continue
            if cara in SIMPAN or (cara in UBAH and any(k.arg == "upsert" and getattr(k.value, "value", None) is True for k in n.keywords)):
                pintu = "lahirkan_biaya_masuk" if kol == KOLEKSI[1] else "lahirkan"
                g.add(f"[1] {nama}:{n.lineno} menyimpan {kol} baru sendiri. Periksa dengan isi_tagihan.kepala dan pajak, lalu simpan dengan isi_tagihan.{pintu}.")
            elif kol == KOLEKSI[0] and cara in BACA and _po_tunggal(n, cara):
                g.add(f"[6] {nama}:{n.lineno} mencari tagihan menurut po_id saja. Pakai isi_tagihan.saringan_po, bagi_per_po, atau po_yang_ditagih.")
            elif cara in UBAH and (tulis := _set(n) & ISI):
                g.add(f"[4] {nama}:{n.lineno} menulis {', '.join(sorted(tulis))} ke {kol} langsung. Tulis hasil isi_tagihan.kepala dan pajak.")
    for (berkas, nama), wajib in PINTU.items():
        g.bump()
        ada = fungsi.get(berkas, {}).get(nama)
        if ada is None:
            g.add(f"[5] {berkas}:{nama} tidak ditemukan. Kalau berpindah nama, perbarui PINTU di pemeriksa ini.")
            continue
        jangkau, antre = set(ada), list(ada)
        while antre:
            for x in fungsi[berkas].get(antre.pop(), set()) - jangkau:
                jangkau.add(x)
                antre.append(x)
        if kurang := [w for w in wajib if w not in jangkau]:
            g.add(f"[5] {berkas}:{nama} tidak lagi memanggil {', '.join(kurang)}: isi atau nilainya tidak lagi memakai aturan bersama.")
    return g


def uji_diri() -> int:
    """Pohon asli harus hijau; tiap aturan dilanggar satu per satu di salinannya dan harus merah dengan nomornya."""
    rusak: List[Tuple[str, str, str, str]] = [   # (nomor, berkas, dicari, diganti); dicari "" = berkas baru
        ("[1]", "services/foto_tagihan.py", "", "async def simpan(b):\n    await db.vendor_bills.insert_one(b)\n"),
        ("[1]", "services/foto_tagihan.py", "", "async def simpan(b):\n    await db['landed_cost_vouchers'].update_one({}, {'$set': b}, upsert=True)\n"),
        ("[2]", "services/foto_tagihan.py", "", "K = 'purchasing.bill_diff_max_rupiah'\n"),
        ("[3]", "services/foto_tagihan.py", "", "def cocok(po, b):\n    return evaluate_match(po, b, 'received', {}, 0, 5)\n"),
        ("[4]", "services/foto_tagihan.py", "", "async def ubah(i):\n    await db.vendor_bills.update_one({'id': i}, {'$set': {'ppn_amount': 1}})\n"),
        ("[5]", "services/marketing_cost_service.py", "isi.pajak(", "hitung_sendiri("),
        ("[5]", "services/tagihan_po_service.py", "async def susun(", "async def rakit("),
        ("[5]", "services/qc_service.py", "_nilai.hargai(", "hitung_sendiri("),
        ("[6]", "services/foto_tagihan.py", "", "async def baca(p):\n    return await db.vendor_bills.find({'po_id': p, 'status': 'posted'}, {'_id': 0}).to_list(None)\n"),
        ("[7]", "services/foto_tagihan.py", "", "async def baca(p):\n    return await db.purchase_returns.find({'po_id': p, 'stock_adjusted': True}, {'_id': 0}).to_list(None)\n"),
        ("[6]", "services/foto_tagihan.py", "", "async def baca(ids):\n    return await db.vendor_bills.distinct('po_id', {'status': 'posted'})\n"),
    ]
    gagal = [f"pohon asli merah: {v}" for v in periksa().violations]
    rusak += [("[8]", "services/foto_tagihan.py", "", f"def nilai(b):\n    return {x}\n") for x in (
        "float(b.get('grand_total') or b.get('total_amount') or 0)", "to_cents(b.get('grand_total')) or to_cents(b.get('total_amount'))")]
    rusak += [("[5]", "services/isi_tagihan.py", "if beda := beda_pemasok(", "if beda := tidak_diperiksa("),
              ("[5]", "services/purchase_return_service.py", "await pastikan_dilihat(ret, kini, dilihat)", "pass")]
    benar = "async def baca(i):\n    return await db.vendor_bills.find_one({'id': i, 'supplier_invoice_no': 'x'})\n\n\n" \
            "async def po(i):\n    return await db.vendor_bills.find({**saringan_po([i]), 'status': 'posted'}, {'_id': 0, 'po_id': 1}).to_list(None)\n\n\n" \
            "async def bayar(i):\n    await db.vendor_bills.update_one({'id': i}, {'$set': {'amount_paid': 1}})\n"
    for no, berkas, cari, ganti in [*rusak, ("", "services/foto_tagihan.py", "", benar)]:
        with tempfile.TemporaryDirectory() as t:
            akar = Path(t)
            (akar / "backend").mkdir()
            for d in ("services", "routers"):
                (akar / "backend" / d).mkdir()
            for f in {PEMERIKSA, *(b for b, _ in PINTU), *BOLEH_COCOK, berkas}:
                p = ROOT / "backend" / f
                if p.exists():
                    (akar / "backend" / f).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            p = akar / "backend" / berkas
            if cari and cari not in p.read_text(encoding="utf-8"):
                gagal.append(f"contoh {no} {berkas}: '{cari}' tidak ada lagi")
                continue
            p.write_text(p.read_text(encoding="utf-8").replace(cari, ganti) if cari else ganti, encoding="utf-8")
            hasil = periksa(akar).violations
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
