#!/usr/bin/env python3
"""INV-CASH-03 — uang yang sudah tercatat hanya mundur lewat pintunya (P1-F).

KELAS CACAT YANG DICEGAH:
  1. Kas dibatalkan (`status: "void"`) oleh tulisan sendiri-sendiri. Sebagian memeriksa "sudah dicocokkan dengan mutasi
     bank" lalu menulis tanpa syarat itu, sebagian tidak memeriksanya: kas batal sementara mutasi banknya tetap "cocok".
     Satu-satunya penulis = `services/kas_void_klaim.py` (`batal_kas`, `batalkan`, `void_dokumen`), syaratnya ikut tertulis.
  2. Titipan pelanggan berubah tanpa tanda langkah (`sekali=`): proses yang mati di tengah lalu diteruskan mengurangi atau
     menambah titipan dua kali.
  3. Pelunasan tagihan turun (`$inc` `amount_paid` negatif) tanpa uang muka dari kelebihan bayarnya: uangnya kembali, uang
     mukanya tertinggal, dan hutang di buku besar tidak sama dengan tagihannya. Fungsi yang menurunkannya wajib melewati
     `services/uang_muka_mundur.py`: `tahan` (sudah dipakai → ditolak), `tuntaskan`, dan `LEPAS_TAGIHAN` di tulisannya.
  4. Jurnal retur dibalik padahal kas pengembalian uangnya sudah dicocokkan dengan mutasi bank. Kas itu tidak berjurnal
     sendiri, jadi `reverse_document("sales_return" | "purchase_return", …)` hanya boleh di dalam blok yang menahan kasnya
     (`kas_void_klaim.selama_dibalik`, atau pembungkusnya `kunci_uang_retur.kas_retur_ditahan`), dan fungsi yang membuka blok
     itu membatalkan kasnya lewat `void_dokumen`.
  5. PP-41 (PG-1141) — kas batal tanpa tanggal batalnya: buku kas per tanggal lama berubah, buku besarnya tidak. Tulisan `void` di pintunya memuat
     `void_date`, atau klaim (`PENANDA`) yang ditutup `selesai`; mutasi rekening dan ringkasan rekonsiliasi membaca `baris_batal_dari`.

Statik (`ast`) atas `backend/routers/**` dan `backend/services/**`. Yang diikuti pada aturan 1: `db.cash_transactions`,
`db["cash_transactions"]`, `db[COLL]` dengan `COLL = "cash_transactions"`, `pintu_status.*("cash_transactions", …)`, dan isi
`{"status": "void"}` yang ditulis langsung atau lewat variabel di fungsi yang sama.

`TERTINGGAL` = penulis lama yang belum pindah; hanya boleh berkurang (jumlah turun = MERAH sampai angkanya disesuaikan).
Kini kosong: pembatalan retur yang terakhir sudah pindah.

    python scripts/guardrails/verify_uang_mundur.py
    python scripts/guardrails/verify_uang_mundur.py --self-test
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, G, R, X, buka_pintu_status  # noqa: E402

KAS, PINTU = "cash_transactions", "services/kas_void_klaim.py"
TULIS = {"update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace", "bulk_write"}
TITIPAN = {"adjust_deposit", "_adjust_deposit"}
MUNDUR = {"tahan", "tuntaskan", "LEPAS_TAGIHAN"}
RETUR, TAHAN_RETUR = {"sales_return", "purchase_return"}, {"selama_dibalik", "kas_retur_ditahan"}
#: Biaya masuk menolak bayar melebihi sisanya, jadi pelunasannya tidak pernah menyisakan uang muka untuk ditarik (PP-41).
TANPA_LEBIH = "landed_cost_vouchers"
#: berkas → jumlah tulisan `void` lama.
TERTINGGAL: Dict[str, int] = {}


def _koleksi_kas(node: ast.AST, konstanta: set) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == KAS
    if isinstance(node, ast.Subscript):
        s = node.slice
        return (isinstance(s, ast.Constant) and s.value == KAS) or (isinstance(s, ast.Name) and s.id in konstanta)
    return False


def _memuat_void(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Dict) and any(
        isinstance(k, ast.Constant) and k.value == "status" and isinstance(v, ast.Constant) and v.value == "void"
        for k, v in zip(n.keys, n.values)) for n in ast.walk(node))


def void_tanpa_tanggal(sumber: str) -> List[int]:
    """Baris isi tulisan `status: "void"` (atau penutup klaimnya, `void_journal_entry_id`) tanpa `void_date` di pintunya."""
    out = []
    for n in ast.walk(ast.parse(buka_pintu_status(sumber))):
        if not isinstance(n, ast.Dict):
            continue
        for k, v in zip(n.keys, n.values):
            if not (isinstance(k, ast.Constant) and k.value == "$set" and isinstance(v, ast.Dict)):
                continue
            nama = {x.value if isinstance(x, ast.Constant) else getattr(x, "id", "") for x in v.keys}
            if (_memuat_void(v) and "PENANDA" not in nama or "void_journal_entry_id" in nama) and "void_date" not in nama:
                out.append(v.lineno)
    return sorted(out)


#: Pembaca buku kas bertanggal: kas batal tetap di tanggalnya, pembatalannya baris sendiri.
PEMBACA_BERTANGGAL = {"services/bank_service.py": "account_ledger", "services/bank_recon_service.py": "_hitung_buku"}


def pembaca_tanpa_baris_batal(sumber: str, fungsi: str) -> bool:
    f = next((n for n in ast.walk(ast.parse(sumber)) if isinstance(n, ast.AsyncFunctionDef) and n.name == fungsi), None)
    return f is None or not any(isinstance(n, ast.Call) and _nama(n) == "baris_batal_dari" for n in ast.walk(f))


def kas_void(sumber: str) -> List[int]:
    """Baris tulisan `status: "void"` pada kas."""
    pohon = ast.parse(buka_pintu_status(sumber))
    konstanta = {t.id for n in pohon.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                 and n.value.value == KAS for t in n.targets if isinstance(t, ast.Name)}
    out = set()
    for f in [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        isi = {t.id for n in ast.walk(f) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _memuat_void(n.value)
               for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
        for n in ast.walk(f):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in TULIS
                    and _koleksi_kas(n.func.value, konstanta)):
                continue
            tulisan = n.args[1:] if n.func.attr != "bulk_write" else n.args
            if any(_memuat_void(a) or any(isinstance(x, ast.Name) and x.id in isi for x in ast.walk(a)) for a in tulisan):
                out.add(n.lineno)
    return sorted(out)


def titipan_tanpa_tanda(sumber: str) -> List[int]:
    """Baris perubahan titipan pelanggan tanpa `sekali=` (atau dengan teks kosong)."""
    out = set()
    for n in ast.walk(ast.parse(sumber)):
        if not isinstance(n, ast.Call):
            continue
        nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if nama in TITIPAN:
            tanda = next((k.value for k in n.keywords if k.arg == "sekali"), n.args[3] if nama == "adjust_deposit" and len(n.args) > 3 else None)
            if tanda is None or (isinstance(tanda, ast.Constant) and not tanda.value):
                out.add(n.lineno)
    return sorted(out)


def _negatif(node: ast.AST) -> bool:
    return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) or isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub) \
        or isinstance(node, ast.Call) and any(_negatif(a) for a in node.args)


def pelunasan_turun(sumber: str) -> List[int]:
    """Baris `$inc` `amount_paid` negatif di fungsi yang tidak melewati ketiga langkah `uang_muka_mundur`."""
    pohon = ast.parse(sumber)
    alias = {(a.asname or a.name).split(".")[-1] for n in ast.walk(pohon) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names
             if a.name.split(".")[-1] == "uang_muka_mundur"}
    semua, lewat = set(), set()
    for f in [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        baris = {v.lineno for d in ast.walk(f) if isinstance(d, ast.Dict) for k, isi in zip(d.keys, d.values)
                 if isinstance(k, ast.Constant) and k.value == "$inc" and isinstance(isi, ast.Dict)
                 for kk, v in zip(isi.keys, isi.values) if isinstance(kk, ast.Constant) and kk.value == "amount_paid" and _negatif(v)}
        if any(isinstance(n, ast.Attribute) and n.attr == TANPA_LEBIH for n in ast.walk(f)):
            continue
        semua |= baris
        if baris and MUNDUR <= {n.attr for n in ast.walk(f) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in alias}:
            lewat |= baris
    return sorted(semua - lewat)


def _nama(call: ast.AST) -> str:
    f = call.func if isinstance(call, ast.Call) else None
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _dalam(node: ast.AST, ditahan: bool = False) -> Iterator[Tuple[ast.Call, bool]]:
    """Semua panggilan di dalam `node`, beserta apakah ia berada di blok yang menahan kas returnya."""
    if isinstance(node, ast.Call):
        yield node, ditahan
    di_blok = ditahan or isinstance(node, ast.AsyncWith) and any(_nama(i.context_expr) in TAHAN_RETUR for i in node.items)
    isi = set(map(id, node.body)) if isinstance(node, ast.AsyncWith) else None
    for anak in ast.iter_child_nodes(node):
        yield from _dalam(anak, di_blok if isi is None or id(anak) in isi else ditahan)


def retur_tanpa_tahan(sumber: str) -> List[Tuple[int, str]]:
    """(baris, sebab): jurnal retur dibalik di luar blok yang menahan kasnya, atau kas yang ditahan tidak dibatalkan."""
    out = []
    for f in [n for n in ast.walk(ast.parse(sumber)) if isinstance(n, ast.AsyncFunctionDef)]:
        panggilan = list(_dalam(f))
        out += [(c.lineno, "membalik jurnal retur tanpa menahan kas pengembalian uangnya — bungkus dengan "
                           "`kas_void_klaim.selama_dibalik` / `kunci_uang_retur.kas_retur_ditahan`.") for c, ditahan in panggilan
                if _nama(c) == "reverse_document" and c.args and isinstance(c.args[0], ast.Constant) and c.args[0].value in RETUR and not ditahan]
        nama = {_nama(c) for c, _ in panggilan}
        if nama & TAHAN_RETUR and "void_dokumen" not in nama and f.name not in TAHAN_RETUR:
            out.append((f.lineno, "menahan kas retur tetapi tidak membatalkannya — lewat `kas_void_klaim.void_dokumen`."))
    return sorted(set(out))


def periksa(berkas: Dict[str, str], tertinggal: Optional[Dict[str, int]] = None) -> List[str]:
    sisa, out = dict(TERTINGGAL if tertinggal is None else tertinggal), []
    for rel, sumber in berkas.items():
        baris = kas_void(sumber) if KAS in sumber and rel != PINTU else []
        boleh = sisa.pop(rel, 0)
        if len(baris) > boleh:
            out += [f"{rel}:{b} membatalkan kas langsung — lewat `services/kas_void_klaim.py` (`batal_kas` / `void_dokumen`)."
                    for b in baris[boleh:]]
        elif len(baris) < boleh:
            out.append(f"TERTINGGAL {rel}: kini {len(baris)} dari {boleh} — sesuaikan atau hapus entrinya.")
        out += [f"{rel}:{b} mengubah titipan pelanggan tanpa `sekali=` — proses yang diteruskan mengubahnya dua kali."
                for b in (titipan_tanpa_tanda(sumber) if "adjust_deposit" in sumber else [])]
        out += [f"{rel}:{b} menurunkan pelunasan tagihan tanpa uang muka dari kelebihan bayarnya — lewat `services/uang_muka_mundur.py` "
                "(`tahan`, `tuntaskan`, `LEPAS_TAGIHAN`)." for b in (pelunasan_turun(sumber) if '"amount_paid"' in sumber else [])]
        out += [f"{rel}:{b} kas batal tanpa `void_date` — saldo kas per tanggal lama berubah." for b in (void_tanpa_tanggal(sumber) if rel == PINTU else [])]
        if rel in PEMBACA_BERTANGGAL and pembaca_tanpa_baris_batal(sumber, PEMBACA_BERTANGGAL[rel]):
            out.append(f"{rel} `{PEMBACA_BERTANGGAL[rel]}` tidak membaca `kas_void_klaim.baris_batal_dari` — kas batal hilang dari tanggal lamanya.")
        out += [f"{rel}:{b} {sebab}" for b, sebab in (retur_tanpa_tahan(sumber) if "_return" in sumber or "_ditahan" in sumber else [])]
    return out + [f"TERTINGGAL {rel}: berkasnya tidak ada lagi — hapus entrinya." for rel in sisa]


def _berkas() -> Dict[str, str]:
    return {p.relative_to(BACKEND).as_posix(): p.read_text(encoding="utf-8") for d in ("routers", "services")
            for p in sorted((BACKEND / d).rglob("*.py")) if "__pycache__" not in p.parts}


def self_test() -> int:
    void = "    await db.cash_transactions.update_one({'id': i}, {'$set': {'status': 'void'}})\n"
    turun = 'from services import uang_muka_mundur as umm\nasync def f(b, a):\n{0}    await db.vendor_bills.update_one({{"id": b}}, {{"$inc": {{"amount_paid": {1}}}{2}}})\n'
    balik, tahan = "{0}await gl.reverse_document('sales_return', i)\n", "    async with kas_retur_ditahan(i, [i], t) as kas:\n"
    batal = "    for k in kas:\n        await kvk.void_dokumen(k, alasan='', oleh='')\n"
    kasus = [
        ("void langsung", {"services/a.py": "async def f(i):\n" + void}, {}, 1),
        ("void lewat subskrip", {"services/a.py": "async def f(i):\n    await db['cash_transactions'].find_one_and_update({}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("void lewat konstanta koleksi", {"services/a.py": "COLL = 'cash_transactions'\nasync def f(i):\n    await db[COLL].update_many({}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("void lewat variabel", {"services/a.py": "async def f(i):\n    s = {'status': 'void'}\n    await db.cash_transactions.update_one({}, {'$set': s})\n"}, {}, 1),
        ("void lewat pintu status", {"services/a.py": "async def f(i):\n    await pintu_status.tulis('cash_transactions', {'id': i}, {'$set': {'status': 'void'}})\n"}, {}, 1),
        ("di pintunya", {PINTU: "async def f(i):\n" + void.replace("'void'}", "'void', 'void_date': t}")}, {}, 0),
        ("di pintunya tanpa tanggal batal", {PINTU: "async def f(i):\n" + void}, {}, 1),
        ("klaim di pintunya", {PINTU: "async def f(i):\n" + void.replace("'void'}", "'void', PENANDA: t}")}, {}, 0),
        ("klaim ditutup tanpa tanggal batal", {PINTU: "async def f(i):\n    await db[COLL].update_one({}, {'$set': {'void_journal_entry_id': j}})\n"}, {}, 1),
        ("mutasi rekening tanpa kas batal", {"services/bank_service.py": "async def account_ledger(a):\n    return await _txns_for(a)\n"}, {}, 1),
        ("mutasi rekening dengan kas batal", {"services/bank_service.py": "async def account_ledger(a):\n    return await baris_batal_dari(a)\n"}, {}, 0),
        ("syarat bacaan, bukan tulisan", {"services/a.py": "async def f(i):\n    await db.cash_transactions.update_one({'status': 'void'}, {'$set': {'note': 'x'}})\n"}, {}, 0),
        ("dokumen lain", {"services/a.py": "async def f(i):\n    await db.ar_receipts.update_one({'id': i}, {'$set': {'status': 'void'}})\n# cash_transactions\n"}, {}, 0),
        ("tertinggal terdaftar", {"services/a.py": "async def f(i):\n" + void}, {"services/a.py": 1}, 0),
        ("tertinggal bertambah", {"services/a.py": "async def f(i):\n" + void + void}, {"services/a.py": 1}, 1),
        ("tertinggal sudah pindah", {"services/a.py": "x = 1\n"}, {"services/a.py": 1}, 1),
        ("tertinggal hilang", {}, {"services/a.py": 1}, 1),
        ("titipan tanpa tanda", {"services/a.py": "async def f(a):\n    await ar.adjust_deposit('c', 1, 'pt')\n"}, {}, 1),
        ("titipan bertanda kosong", {"services/a.py": "async def f(a):\n    await _adjust_deposit('c', 1, 'pt', sekali='')\n"}, {}, 1),
        ("titipan bertanda", {"services/a.py": "async def f(a):\n    await ar.adjust_deposit('c', 1, 'pt', sekali=f'{a}:pakai')\n"}, {}, 0),
        ("pelunasan turun langsung", {"services/a.py": turun.format("", "-a", "")}, {}, 1),
        ("pelunasan turun lewat pembulatan", {"services/a.py": turun.format("", "round(-a, 2)", "")}, {}, 1),
        ("pelunasan turun tanpa ditahan dulu", {"services/a.py": turun.format("    await umm.tuntaskan(a)\n", "-a", ', "$unset": umm.LEPAS_TAGIHAN')}, {}, 1),
        ("pelunasan turun, tagihannya tertinggal ditahan", {"services/a.py": turun.format("    await umm.tuntaskan(await umm.tahan(a))\n", "-a", "")}, {}, 1),
        ("pelunasan turun lewat pintunya", {"services/a.py": turun.format("    await umm.tuntaskan(await umm.tahan(a))\n", "-a", ', "$unset": umm.LEPAS_TAGIHAN')}, {}, 0),
        ("pelunasan bertambah", {"services/a.py": turun.format("", "a", "")}, {}, 0),
        ("jurnal retur dibalik tanpa menahan kas", {"services/a.py": "async def f(i):\n" + balik.format("    ")}, {}, 1),
        ("jurnal retur beli dibalik lewat lambda", {"services/a.py": "async def f(i):\n    await gl.post_durable('x', i, lambda: gl.reverse_document('purchase_return', i))\n"}, {}, 1),
        ("jurnal retur dibalik sesudah bloknya selesai", {"services/a.py": "async def f(i, t):\n" + tahan + "        pass\n" + balik.format("    ") + batal}, {}, 1),
        ("kas retur ditahan, tidak dibatalkan", {"services/a.py": "async def f(i, t):\n" + tahan + balik.format("        ")}, {}, 1),
        ("jurnal retur lewat pintunya", {"services/a.py": "async def f(i, t):\n" + tahan + balik.format("        ") + batal}, {}, 0),
        ("pelunasan biaya masuk turun", {"services/a.py": "async def f(v, x):\n    await db.landed_cost_vouchers.update_one({'id': v}, {'$inc': {'amount_paid': -x}})\n"}, {}, 0),
        ("jurnal dokumen lain dibalik", {"services/a.py": "async def f(i):\n    await gl.reverse_document('return_transit_loss', i)\n"}, {}, 0),
    ]
    gagal = [n for n, b, t, harap in kasus if bool(periksa(b, t)) != bool(harap)]
    for n in gagal:
        print(f"  {R}✗{X} {n}")
    print(f"{R}[SELF-TEST GAGAL]{X}" if gagal else f"{G}[SELF-TEST OK]{X} {len(kasus)} kasus.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-CASH-03", "Uang yang sudah tercatat hanya mundur lewat pintunya")
    berkas = _berkas()
    g.bump(len(berkas))
    for v in periksa(berkas):
        g.add(v)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
