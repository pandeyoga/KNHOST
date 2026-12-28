#!/usr/bin/env python3
"""INV-BACA-01 — yang menghitung atau memutus stok, uang, dan persetujuan membaca SEMUA baris, atau berhenti dengan pesan (PP-05).

Arti `to_list(n)` ada di `backend/batas_baca.py`: tanpa urutan dan tanpa `.limit()` = semuanya, dan itu dijaga saat berjalan. Yang tidak
bisa dikenali saat berjalan adalah bacaan yang MEMANG memotong. Penjaga ini mencari bentuk itu di backend produksi, pada koleksi yang
menentukan stok, uang, atau putusan:

  urut     find(…).sort(…).to_list(n)      sekian baris teratas
  limit    find(…)….limit(n)               sekian baris
  $limit   aggregate([… {"$limit": n} …])  sekian baris
  jumlah   aggregate(…).to_list(n)         sekian kelompok
  iris     hasil_bacaan[:n]                sekian baris pertama dari hasil bacaan

(n ≤ 10 dianggap memeriksa ada tidaknya; `len(...)` dianggap utuh; `.skip(…).limit(…)` = satu halaman, sisanya bisa diminta.) Bentuk baru MERAH, kecuali kalimatnya ditandai:

  # daftar: <alasan>      untuk dilihat orang; jawabannya menyebut "n dari M" dan bisa dilanjutkan
  # contoh: <alasan>      beberapa baris sebagai contoh atau pratinjau, dan layarnya menyebutnya contoh
  # bergilir: <alasan>    pekerjaan latar; sisanya dikerjakan putaran berikutnya

  seri     find(…)….skip(…) tanpa pemecah seri: urutannya wajib berakhir di `id` (`pagination.urut_pasti`, atau ditulis `("id", …)`)

Bentuk `seri` berlaku untuk SEMUA koleksi dan tidak bisa ditandai: baris bernilai sama tertukar tempat antar halaman, jadi sebagian tidak
pernah tampil. Agregasi berhalaman (`$skip`) mengurut sampai `id` atau kunci kelompoknya.

Yang sudah ada saat aturan ini dibuat (28 Des 2026) sudah diperiksa satu per satu dan dicatat di `baselines/bacaan_lengkap.json`; catatan itu
hanya boleh menyusut. Untuk membaca semuanya: `to_list(None)`, `batas_baca.lengkap(...)`, atau `services/muat_data.per_kelompok`.

Pakai:  python scripts/guardrails/verify_bacaan_lengkap.py [--self-test | --lapor | --init]
"""
from __future__ import annotations

import ast
import collections
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, G, Guard, R, ROOT, X  # noqa: E402

DASAR = ROOT / "scripts" / "guardrails" / "baselines" / "bacaan_lengkap.json"
LEWAT = ("/tests/", "/tests_mem/", "/scripts/", "/_legacy/")
LEWAT_NAMA = re.compile(r"(test|_poc|^poc_|^seed_|^_smoke|^_)", re.I)
TANDA = re.compile(r"#\s*(daftar|contoh|bergilir):\s*\S.{9,}")
SEDIKIT = 10
#: Awal nama koleksi yang isinya menentukan stok, uang, atau putusan. Koleksi yang namanya baru diketahui saat berjalan ikut diperiksa.
PUTUSAN = ("inventory_", "cycle_count", "wms_tasks", "warehouse_transfers", "putaway_orders", "initial_registration", "roll_", "rfid_tags", "bs_",
           "goods_receipts", "inspection", "qc_", "supplier_claims", "manual_", "makloon_", "mfg_", "material_reserv", "sales_orders", "special_orders",
           "internal_requests", "shipments", "logistics_deliveries", "sales_returns", "purchase_", "vendor_bills", "contra_bons", "landed_cost",
           "payment_", "journal_entries", "gl_", "cash_", "bank_", "ar_", "ap_", "credit_", "customer_balances", "customer_prices", "entity_prices",
           "interco_", "fin_", "budget", "price_", "pricelist", "approval_", "doc_amendments", "amendment", "hr_payroll", "hr_payslips", "hr_overtime",
           "hr_leave", "incentive", "sales_incentives", "tax_", "input_tax", "invoices", "period_clos", "expense", "supplier_contracts",
           "document_deliveries", "vehicle_usage", "stock_", "reserv", "rnd_reval", "sample_sales", "md_samples")


class Temuan(NamedTuple):
    berkas: str
    baris: int
    fungsi: str
    koleksi: str
    bentuk: str
    ukuran: str
    tanda: str

    @property
    def kunci(self) -> str:
        return f"{self.berkas}::{self.fungsi}::{self.koleksi}::{self.bentuk}"


def _konstanta(pohon: ast.Module) -> Dict[str, str]:
    return {t.id: n.value.value for n in pohon.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}


def _memotong(n: Optional[ast.AST], sedikit: int = SEDIKIT) -> bool:
    if n is None or (isinstance(n, ast.Constant) and (not isinstance(n.value, int) or n.value <= sedikit)):
        return False
    return "len(" not in ast.unparse(n)


def periksa(sumber: str, berkas: str = "contoh.py") -> List[Temuan]:
    pohon, baris = ast.parse(sumber), sumber.splitlines()
    tetap = _konstanta(pohon)
    induk = {a: n for n in ast.walk(pohon) for a in ast.iter_child_nodes(n)}

    def leluhur(n: ast.AST):
        while n in induk:
            n = induk[n]
            yield n

    def fungsi(n: ast.AST) -> str:
        nama = [x.name for x in leluhur(n) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        return ".".join(reversed(nama)) or "(modul)"

    def tanda(n: ast.AST) -> str:
        """Tanda di kalimat yang memuatnya, atau di baris tepat di atasnya."""
        kalimat = next((x for x in [n, *leluhur(n)] if isinstance(x, ast.stmt)), n)
        akhir = kalimat.body[0].lineno - 1 if getattr(kalimat, "body", None) else kalimat.end_lineno
        cocok = TANDA.search("\n".join(baris[max(kalimat.lineno - 2, 0):akhir]))
        return cocok.group(1) if cocok else ""

    def pangkal(x: ast.AST):
        """(pembuka kursornya, langkah-langkahnya) dari rantai `db.koleksi.find(…).sort(…)`."""
        langkah: Dict[str, ast.Call] = {}
        while isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute):
            if x.func.attr in ("find", "aggregate"):
                return x, langkah
            langkah.setdefault(x.func.attr, x)
            x = x.func.value
        return None, langkah

    def koleksi(buka: ast.Call) -> str:
        k = buka.func.value
        if isinstance(k, ast.Attribute):
            return k.attr
        if isinstance(k, ast.Subscript):
            s = k.slice
            return s.value if isinstance(s, ast.Constant) else tetap.get(getattr(s, "id", ""), f"[{ast.unparse(s)}]")
        return f"[{ast.unparse(k)}]"[:60]

    out: List[Temuan] = []

    def berseri(urut: Optional[ast.Call]) -> bool:
        """Urutannya berakhir di kolom unik: `id`/`_id` tertulis, `urut_pasti(...)`, atau tetapan modul yang memuatnya."""
        if urut is None:
            return False
        for x in [a for u in urut.args for a in ast.walk(u)]:
            if isinstance(x, ast.Constant) and x.value in ("id", "_id") or isinstance(x, ast.Name) and (x.id == "urut_pasti" or x.id in tetapan_seri):
                return True
        return False
    tetapan_seri = {t.id for n in pohon.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)
                    and any(isinstance(x, ast.Constant) and x.value in ("id", "_id") for x in ast.walk(n.value))}

    def catat(n: ast.AST, kol: str, bentuk: str, ukuran: ast.AST) -> None:
        if kol.startswith("[") or kol.startswith(PUTUSAN):
            out.append(Temuan(berkas, n.lineno, fungsi(n), kol, bentuk, ast.unparse(ukuran), tanda(n)))

    for n in ast.walk(pohon):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
            continue
        if n.func.attr == "limit" and n.args:
            buka, langkah = pangkal(n.func.value)
            if buka is not None and _memotong(n.args[0]) and "skip" not in langkah:
                catat(n, koleksi(buka), "limit", n.args[0])
        elif n.func.attr == "skip" and n.args:
            buka, langkah = pangkal(n.func.value)
            if buka is not None and buka.func.attr == "find" and not berseri(langkah.get("sort")):
                out.append(Temuan(berkas, n.lineno, fungsi(n), koleksi(buka), "seri", ast.unparse(langkah["sort"].args[0]) if "sort" in langkah else "tanpa urutan", ""))
        elif n.func.attr == "to_list":
            buka, langkah = pangkal(n.func.value)
            ukuran = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "length"), None)
            if buka is None or not _memotong(ukuran) or "limit" in langkah:
                continue
            if buka.func.attr == "find" and "sort" in langkah:
                catat(n, koleksi(buka), "urut", ukuran)
            elif buka.func.attr == "aggregate" and "$limit" not in ast.unparse(buka):
                catat(n, koleksi(buka), "jumlah", ukuran)
        elif n.func.attr == "aggregate":
            for d in ast.walk(n):
                if isinstance(d, ast.Dict):
                    for k, v in zip(d.keys, d.values):
                        if isinstance(k, ast.Constant) and k.value == "$limit" and _memotong(v):
                            catat(n, koleksi(n), "$limit", v)
    for f in ast.walk(pohon):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            hasil: Dict[str, str] = {}
            for n in ast.walk(f):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    for c in ast.walk(n.value):
                        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "to_list":
                            buka, _ = pangkal(c.func.value)
                            if buka is not None:
                                hasil[n.targets[0].id] = koleksi(buka)
            for n in ast.walk(f):
                if (isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice) and n.slice.lower is None and n.slice.step is None
                        and isinstance(n.value, ast.Name) and n.value.id in hasil and _memotong(n.slice.upper)
                        and not isinstance(n.slice.upper, ast.UnaryOp)):
                    catat(n, hasil[n.value.id], "iris", n.slice.upper)
    return sorted(set(out), key=lambda t: (t.baris, t.bentuk))


def berkas_produksi(akar: Path = BACKEND) -> List[Path]:
    return [f for f in sorted(akar.rglob("*.py")) if not any(p in f"/{f.relative_to(akar)}" for p in LEWAT) and not LEWAT_NAMA.search(f.name)]


def semua_temuan() -> List[Temuan]:
    return [t for f in berkas_produksi() for t in periksa(f.read_text(errors="ignore"), str(f.relative_to(BACKEND)))]


def dasar() -> Dict[str, int]:
    return json.loads(DASAR.read_text())["tempat"] if DASAR.exists() else {}


def nilai(temuan: List[Temuan], tercatat: Dict[str, int]) -> List[Temuan]:
    """Yang tidak bertanda dan melebihi catatan awalnya."""
    kini: Dict[str, List[Temuan]] = collections.defaultdict(list)
    for t in temuan:
        if not t.tanda:
            kini[t.kunci].append(t)
    return [t for k, isi in kini.items() for t in isi[tercatat.get(k, 0):]]


def main() -> int:
    g = Guard("INV-BACA-01", "Hitungan dan putusan stok, uang, persetujuan membaca semua baris")
    temuan, tercatat = semua_temuan(), dasar()
    g.bump(len(temuan))
    for t in nilai(temuan, tercatat):
        if t.bentuk == "seri":
            g.add(f"backend/{t.berkas}:{t.baris} {t.fungsi}() membagi {t.koleksi} per halaman tetapi urutannya ({t.ukuran}) bisa seri, jadi ada baris yang "
                  "tidak pernah tampil. Pakai pagination.fetch_page, urut_pasti(...), atau akhiri urutannya dengan (\"id\", arah).")
            continue
        g.add(f"backend/{t.berkas}:{t.baris} {t.fungsi}() hanya membaca {t.ukuran} baris dari {t.koleksi} ({t.bentuk}). Bila hasilnya dihitung atau "
              "menentukan sesuatu: baca semuanya dengan to_list(None). Bila memang daftar untuk dilihat: tandai `# daftar: <alasan>`.")
    ada: Set[str] = {t.kunci for t in temuan}
    usang = [k for k in tercatat if k not in ada]
    if usang:
        print(f"catatan: {len(usang)} tempat di garis dasar sudah tidak memotong lagi; boleh dibuang dari {DASAR.name}.")
    return g.finish()


def lapor() -> int:
    temuan = semua_temuan()
    hitung = collections.Counter(t.tanda or ("tercatat" if t.kunci in dasar() else "BARU") for t in temuan)
    print(json.dumps({"jumlah": len(temuan), "per_tanda": hitung, "per_bentuk": collections.Counter(t.bentuk for t in temuan)}, indent=1))
    for t in temuan:
        print(f"{t.berkas}:{t.baris}\t{t.fungsi}\t{t.koleksi}\t{t.bentuk}\t{t.ukuran}\t{t.tanda}")
    return 0


def init() -> int:
    if DASAR.exists():
        print("Garis dasar sudah ada; hanya boleh menyusut.")
        return 1
    c = collections.Counter(t.kunci for t in semua_temuan() if not t.tanda)
    DASAR.write_text(json.dumps({"_catatan": "INV-BACA-01 (PP-05, 28 Des 2026). Tempat yang memotong bacaan dan sudah diperiksa: daftar untuk dilihat, "
                                             "contoh, atau pekerjaan bergilir. Hanya boleh menyusut; yang baru ditandai di kodenya. "
                                             "Kunci: berkas::fungsi::koleksi::bentuk.", "tempat": dict(sorted(c.items()))}, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(c)} tempat dicatat")
    return 0


KASUS = [
    ("urutan yang memotong", 'async def f():\n    x = await db.inventory_rolls.find({}).sort("a", 1).to_list(500)', 1),
    ("batas lewat nama", 'async def f(n):\n    x = await db.vendor_bills.find({}).sort("a", 1).to_list(n)', 1),
    (".limit pada async for", 'async def f():\n    async for d in db.sales_orders.find({}).sort("a", 1).limit(200):\n        pass', 1),
    ("$limit di agregasi", 'async def f():\n    x = await db.journal_entries.aggregate([{"$match": {}}, {"$limit": 2000}]).to_list(2000)', 1),
    ("agregasi dibatasi jumlahnya", 'async def f():\n    x = await db.inventory_rolls.aggregate([{"$group": {"_id": "$a"}}]).to_list(200)', 1),
    ("hasil bacaan diiris", 'async def f():\n    rows = await db.inventory_rolls.find({}).to_list(None)\n    return rows[:500]', 1),
    ("koleksi dari konstanta", 'KOL = "cycle_count_sessions"\nasync def f():\n    x = await db[KOL].find({}).sort("a", 1).to_list(500)', 1),
    ("koleksi baru diketahui saat berjalan", 'async def f(k):\n    x = await db[k].find({}).sort("a", 1).to_list(500)', 1),
    ("tanda tanpa alasan tidak dianggap", 'async def f():\n    x = await db.vendor_bills.find({}).sort("a", 1).to_list(99)  # daftar: ya', 1),
    ("semua baris", 'async def f():\n    x = await db.inventory_rolls.find({}).sort("a", 1).to_list(None)', 0),
    ("tanpa urutan = semua (batas_baca)", "async def f():\n    x = await db.inventory_rolls.find({}).to_list(500)", 0),
    ("sebanyak yang diminta", 'async def f(ids):\n    x = await db.inventory_rolls.find({"id": {"$in": ids}}).sort("a", 1).to_list(len(ids) + 1)', 0),
    ("memeriksa ada tidaknya", 'async def f():\n    x = await db.vendor_bills.find({}).sort("a", 1).to_list(5)', 0),
    ("ditandai di kalimatnya", 'async def f():\n    x = await db.vendor_bills.find({}).sort("a", 1).to_list(200)  # daftar: dua ratus tagihan terbaru', 0),
    ("ditandai di atasnya", 'async def f():\n    # contoh: lima puluh nomor untuk pesan\n    x = await db.vendor_bills.find({}).sort(\n        "a", 1).to_list(50)', 0),
    ("satu halaman", 'async def f(p):\n    x = await db.vendor_bills.find({}).sort([("a", 1), ("id", 1)]).skip(p * 50).limit(50).to_list(50)', 0),
    ("halaman tanpa pemecah seri", 'async def f(p):\n    x = await db.notifications.find({}).sort("tanggal", -1).skip(p).limit(20).to_list(20)  # daftar: dua puluh terbaru', 1),
    ("halaman tanpa urutan", "async def f(p):\n    x = await db.vendor_bills.find({}).skip(p).limit(20).to_list(20)", 1),
    ("halaman berpemecah seri", 'S = [("a", 1), ("id", 1)]\nasync def f(p, u):\n    a = db.x.find({}).sort(S).skip(p)\n    b = db.x.find({}).sort(urut_pasti(u)).skip(p)\n    c = db.x.find({}).sort([("a", 1), ("id", 1)]).skip(p)', 0),
    ("koleksi yang tidak menentukan", 'async def f():\n    x = await db.notifications.find({}).sort("a", 1).to_list(200)', 0),
]


def self_test() -> int:
    gagal = 0
    for nama, src, harap in KASUS:
        dapat = len(nilai(periksa(src), {}))
        ok = dapat == harap
        gagal += not ok
        print(f"  {G + 'ok' + X if ok else R + 'GAGAL' + X} {nama} (harap {harap}, dapat {dapat})")
    satu = periksa(KASUS[0][1])
    dua = satu + satu
    for nama, dapat, harap in (("yang tercatat boleh tinggal", len(nilai(satu, {satu[0].kunci: 1})), 0),
                               ("tambahan di fungsi yang sama tetap merah", len(nilai(dua, {satu[0].kunci: 1})), 1)):
        ok = dapat == harap
        gagal += not ok
        print(f"  {G + 'ok' + X if ok else R + 'GAGAL' + X} {nama} (harap {harap}, dapat {dapat})")
    print(f"{len(KASUS) + 2 - gagal}/{len(KASUS) + 2} kasus")
    return 1 if gagal else 0


if __name__ == "__main__":
    pilih = {"--self-test": self_test, "--lapor": lapor, "--init": init}
    sys.exit(next((f for k, f in pilih.items() if k in sys.argv), main)())
