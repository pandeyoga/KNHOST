#!/usr/bin/env python3
"""INV-USANG-01 — simpanan orang lain tidak tertimpa diam-diam.

KENAPA. Formulir ubah dulu mengirim seluruh isinya dan server menimpanya begitu saja: orang yang membuka layar lebih dulu dan
menyimpan belakangan mengembalikan rekening, harga, atau termin yang baru diganti rekannya, tanpa ada yang tahu.

APA YANG DIPERIKSA (statik).
  1. Setiap rute PATCH/PUT di `routers/` yang menerima isian uang atau rekening (nama isiannya cocok `UANG`), atau isian bebas yang
     tidak bisa dilihat mesin (`GenericPatch`, `Dict`, badan yang dibaca sendiri), memakai pintunya: `dilihat =
     Depends(simpan_usang.penanda)` dan nilainya benar-benar sampai ke `simpan_usang.periksa` (langsung, atau lewat fungsi layanan
     yang menerima `dilihat`).
  2. Yang belum atau tidak perlu terdaftar di `DAFTAR` dengan alasannya. Daftar itu hanya boleh berkurang (`BATAS`): rute yang sudah
     memakai pintu atau sudah tidak ada wajib dihapus dari daftar.
  3. Pintu di luar PATCH/PUT yang menimpa isian uang (`WAJIB`) tetap memuat pemeriksaannya.
  4. Isian uang yang didaftarkan ke pintu punya nama di `simpan_usang.LABEL`, supaya kalimat penolakannya tidak berbunyi "Isian lain".

Perilakunya diuji di `backend/tests_mem/test_GB_P1-C_*.py`.

Pakai: python scripts/guardrails/verify_simpan_usang.py [--daftar] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard  # noqa: E402

UANG = re.compile(
    r"(^|_)(price|prices|harga|tarif|tariff|rate|rates|cost|costs|biaya|ongkir|amount|nominal|budget|anggaran|limit|salary|gaji|upah|fee|fees|bank|rekening"
    r"|account_no|account_number|holder_name|payment_term|payment_terms|termin|saldo|balance|dana_tetap|discount|diskon|min_charge|hpp|debit|credit|gross|withheld|deduction|overhead|bbm|tol|parkir)(_|$)")
BEBAS = re.compile(r"\b(GenericPatch|Dict|dict|Any)\b")


class Rute(NamedTuple):
    berkas: str
    fungsi: str
    jalur: str
    uang: Tuple[str, ...]     # isian uang yang terlihat di modelnya
    bebas: bool               # badan tanpa daftar isian yang tegas
    pintu: bool

    @property
    def kunci(self) -> str:
        return f"{self.berkas}::{self.fungsi}"


#: Bersebab sama, pintunya belum dipasang. Yang disentuh berikutnya memakai pintunya lalu keluar dari daftar ini.
BELUM = "belum dipasang: simpanan terakhir masih menang"
DAFTAR: List[Tuple[str, List[str]]] = [
    ("jalur lama yang sudah dimatikan (410), tidak menulis apa pun", [
        "approval_rules.py::update_approval_rule", "customers.py::update_customer_credit", "settings.py::update_settings"]),
    ("layarnya membawa versi dokumen; versi lama ditolak 409", [
        "access_roles.py::patch_role", "admin.py::update_permissions", "approval_policies.py::put_policy", "rencana_kirim.py::ubah_rencana",
        "sales_orders.py::update_order"]),
    ("hanya mengisi yang masih kosong; yang sudah terisi ditolak 409", ["inventory.py::set_opening_cost"]),
    ("layar pelanggan hanya mengirim isian yang diubah; plafon dan blokir kredit lewat pengajuan perubahan kredit", ["customers.py::update_customer"]),
    ("masih draf: yang menyetujui atau memposting melihat isi terakhirnya, dan sesudah itu tidak bisa diubah lewat sini", [
        "cash_advances.py::update_cash_advance", "cash_advances.py::update_settlement", "expense_bills.py::update_expense_bill",
        "gl.py::update_journal_proposal_draft", "incentive.py::patch_incentive_sheet_line", "manual_receipt.py::update_manual_receipt",
        "petty_expenses.py::update_petty_expense", "price_approvals.py::patch_price_approval", "reimbursements.py::update_reimbursement",
        "supplier_prepayments.py::update_supplier_prepayment", "tax_remittances.py::update_setor_pajak"]),
    ("tidak memuat uang atau rekening", [
        "ai_analytics.py::update_schedule", "categories.py::update_category", "cycle_count.py::update_item", "design_gallery.py::update_gallery",
        "design_requests.py::update_request", "design_studio.py::update_colorway", "doc_numbering.py::put_doc_numbering",
        "documents.py::update_template", "entities.py::update_entity", "goods_receipts.py::patch_dn", "handheld.py::set_profile",
        "hr.py::update_org_unit", "hr_attendance.py::patch_attendance", "hr_attendance.py::update_device", "hr_attendance.py::update_geofence",
        "hr_attendance.py::update_shift", "inbound_scan_label.py::put_label_pattern", "integrations.py::update_integrations",
        "logistik_rencana.py::ubah_ekspedisi", "marketing.py::update_post", "ocr_samples.py::patch_sample", "pdf.py::put_branding",
        "pdf.py::put_template", "penyimpanan_foto.py::simpan", "product_routes.py::update_route", "qc_inspection.py::put_qc_plan",
        "restock_sources.py::put_source", "rfid_printers.py::put_printer_profile", "rfid_v2.py::put_config", "rfid_v2_ops.py::put_protocol",
        "sales_p04.py::put_grade_rules", "saved_views.py::update_saved_view", "scheduler.py::update_settings", "special_orders.py::patch_special_order", "todo.py::ubah_templat",
        "todo.py::ubah_tugas", "uoms.py::update_uom", "users.py::update_user", "warehouses.py::put_warehouse_structure",
        "warehouses.py::update_warehouse"]),
    (BELUM, [
        "budgets.py::update_budget", "entity_masters.py::update_master_row", "fixed_assets.py::patch_fixed_asset", "hr.py::update_hr_settings",
        "hr_pay_rules.py::put_tax_opening", "hr_payroll.py::update_pay_component", "hr_payroll.py::update_payroll_settings",
        "incentive.py::put_target", "incentive_rates.py::update_rate", "marketing.py::update_campaign", "payment_plans.py::update_plan",
        "process_recipes.py::update_recipe", "production.py::update_bom", "recurring_templates.py::update_recurring_bill",
        "recurring_templates.py::update_recurring_journal", "return_manifests.py::set_manifest_cost", "return_policies.py::update_sales_return_policy",
        "rnd.py::patch_spec", "sales_return_exceptions.py::set_logistics", "settings.py::update_payment_term", "vehicle_logs.py::update_vehicle_log"]),
]
BATAS = 82          # jumlah yang terdaftar; hanya boleh turun
BATAS_BELUM = 21    # di antaranya yang memang belum dipasang; hanya boleh turun
#: Pintu lain yang menimpa isian uang: {berkas::fungsi: (pemeriksaan yang wajib dipanggilnya, …)}.
WAJIB: Dict[str, Tuple[str, ...]] = {
    "routers/config.py::write_values": ("_satu_penyimpan", "_tulis_semua"),
    "routers/config.py::_tulis_semua": ("_tolak_usang",),
    "routers/config.py::reset_value": ("_satu_penyimpan", "_tolak_usang"),
    "routers/config.py::clear_value_layer": ("_satu_penyimpan", "_tolak_usang"),
    "services/po_amendment_service.py::amend_po": ("_tolak_layar_usang", "_tolak_tanpa_penanda"),
    "services/pricelist_service.py::create_price": ("periksa_berlaku",),
    "services/customer_price_service.py::_giliran": ("kunci_pesanan",),
    "services/customer_price_service.py::create_price": ("_giliran", "_sudah_diajukan", "periksa_berlaku"),
    "services/customer_price_service.py::patch_price": ("_giliran",),
    "services/customer_price_service.py::giliran_setuju": ("_giliran", "_harga_berubah"),
    "routers/price_approvals.py::approve_price_approval": ("giliran_setuju",),
}


# ── membaca kode ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _fungsi(pohon: ast.AST) -> Iterator[ast.AST]:
    return (n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def _argumen(f: ast.AST) -> List[Tuple[ast.arg, Optional[ast.expr]]]:
    a = f.args
    posisi = [*a.posonlyargs, *a.args]
    return [*zip(posisi, [None] * (len(posisi) - len(a.defaults)) + list(a.defaults)), *zip(a.kwonlyargs, a.kw_defaults)]


def _model(berkas: Dict[str, str]) -> Dict[str, Dict[str, Tuple[List[str], List[Tuple[str, str]]]]]:
    """{berkas: {kelas: (induknya, [(isian, tipenya)])}}"""
    out: Dict[str, Dict[str, Any]] = {}
    for rel, teks in berkas.items():
        if "BaseModel" not in teks and "schemas" not in rel and "class " not in teks:
            continue
        for k in (n for n in ast.walk(ast.parse(teks)) if isinstance(n, ast.ClassDef)):
            isi = [(x.target.id, ast.unparse(x.annotation)) for x in k.body if isinstance(x, ast.AnnAssign) and isinstance(x.target, ast.Name)]
            out.setdefault(rel, {})[k.name] = ([ast.unparse(b).split(".")[-1] for b in k.bases], isi)
    return out


def _isian(model: Dict[str, Dict[str, Any]], rel: str, nama: str, sudah: Optional[Set[str]] = None) -> Optional[List[Tuple[str, str]]]:
    """Isian sebuah kelas beserta induk dan kelas di dalamnya; None = bukan kelas milik kita."""
    sudah = sudah if sudah is not None else set()
    if nama in sudah:
        return []
    sudah.add(nama)
    asal = rel if nama in model.get(rel, {}) else next((r for r in sorted(model) if nama in model[r]), None)
    if asal is None:
        return None
    induk, isi = model[asal][nama]
    out = list(isi)
    for lain in [*induk, *(w for _k, t in isi for w in re.findall(r"\b[A-Z]\w+", t))]:
        out += _isian(model, asal, lain, sudah) or []
    return out


def _panggilan(f: ast.AST) -> Iterator[ast.Call]:
    return (n for n in ast.walk(f) if isinstance(n, ast.Call))


def _sampai(f: ast.AST, layanan: Dict[str, List[ast.AST]], sudah: Optional[Set[str]] = None) -> bool:
    """`dilihat` milik fungsi ini benar-benar sampai ke `simpan_usang.periksa`."""
    sudah = sudah if sudah is not None else set()
    for c in _panggilan(f):
        nilai = [*c.args, *(k.value for k in c.keywords)]
        if not any(isinstance(x, ast.Name) and x.id == "dilihat" for v in nilai for x in ast.walk(v)):
            continue
        nama = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
        if nama in ("periksa", "pilah", "periksa_berlaku") and "simpan_usang" in ast.unparse(c.func):
            return True
        if nama in sudah:
            continue
        sudah.add(nama)
        if any(any(a.arg == "dilihat" for a, _d in _argumen(g)) and _sampai(g, layanan, sudah) for g in layanan.get(nama, [])):
            return True
    return False


def rute(berkas: Dict[str, str]) -> List[Rute]:
    """Semua rute PATCH/PUT; `berkas` = {jalur relatif terhadap backend: isi}."""
    model = _model(berkas)
    layanan: Dict[str, List[ast.AST]] = {}
    for rel, teks in berkas.items():
        if "dilihat" in teks:
            for f in _fungsi(ast.parse(teks)):
                layanan.setdefault(f.name, []).append(f)
    out: List[Rute] = []
    for rel, teks in sorted(berkas.items()):
        if not rel.startswith("routers/"):
            continue
        for f in _fungsi(ast.parse(teks)):
            for d in f.decorator_list:
                if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ("patch", "put")):
                    continue
                jalur = ast.unparse(d.args[0]).strip("'\"") if d.args else ""
                uang, bebas, ada_badan, penanda = set(), False, False, False
                for a, bawaan in _argumen(f):
                    tipe = ast.unparse(a.annotation) if a.annotation else ""
                    if bawaan is not None and "simpan_usang.penanda" in ast.unparse(bawaan):
                        penanda = a.arg == "dilihat"
                        continue
                    if "Request" in tipe or f"{{{a.arg}" in jalur or tipe in ("str", "int", "Response"):
                        continue
                    kelas = [w for w in re.findall(r"\b[A-Z]\w+", tipe) if w not in ("Optional", "List", "Body", "Annotated")]
                    if bawaan is not None and "Depends" in ast.unparse(bawaan):
                        continue
                    for w in kelas:
                        isi = None if BEBAS.fullmatch(w) else _isian(model, rel, w)
                        if isi is None:
                            bebas = bebas or bool(BEBAS.fullmatch(w))
                            continue
                        ada_badan = True
                        uang |= {k for k, _t in isi if UANG.search(k)}
                        bebas = bebas or any(BEBAS.search(t) for k, t in isi if k != "dilihat")
                    ada_badan = ada_badan or bool(kelas)
                bebas = bebas or not ada_badan   # badannya dibaca sendiri di dalam fungsi
                out.append(Rute(rel[len("routers/"):], f.name, jalur, tuple(sorted(uang)), bebas, penanda and _sampai(f, layanan)))
    return out


def baca() -> Dict[str, str]:
    return {str(p.relative_to(BACKEND)).replace("\\", "/"): p.read_text(encoding="utf-8")
            for p in [*BACKEND.glob("*.py"), *(BACKEND / "routers").rglob("*.py"), *(BACKEND / "services").rglob("*.py")]}


def periksa(berkas: Dict[str, str], daftar: List[Tuple[str, List[str]]], batas: int, batas_belum: int, wajib: Dict[str, Tuple[str, ...]]) -> Tuple[List[str], int]:
    """(pelanggaran, jumlah cek)."""
    salah: List[str] = []
    semua = rute(berkas)
    perlu = {r.kunci: r for r in semua if (r.uang or r.bebas) and not r.pintu}
    tercatat = [k for _alasan, isi in daftar for k in isi]
    for k, r in sorted(perlu.items()):
        if k not in tercatat and f"routers/{k}" not in wajib:
            apa = f"isian uang {', '.join(r.uang)}" if r.uang else "badan yang isiannya tidak terlihat"
            salah.append(f"routers/{k} ({r.jalur}): {apa}, tetapi tidak memakai pintu `simpan_usang` "
                         "(`dilihat = Depends(simpan_usang.penanda)` lalu `simpan_usang.periksa(...)`)")
    for k in sorted({k for k in tercatat if tercatat.count(k) > 1}):
        salah.append(f"{k}: tercatat dua kali")
    for k in tercatat:
        if k not in perlu:
            salah.append(f"{k}: sudah memakai pintu, sudah berganti nama, atau sudah tidak ada; hapus dari DAFTAR dan turunkan BATAS")
    belum = next((len(isi) for alasan, isi in daftar if alasan == BELUM), 0)
    for nama, n, atas in (("BATAS", len(tercatat), batas), ("BATAS_BELUM", belum, batas_belum)):
        if n != atas:
            salah.append(f"{nama} tertulis {atas}, isinya {n}: daftar hanya boleh berkurang, dan angkanya ikut turun")
    for kunci, panggil in wajib.items():
        rel, nama = kunci.split("::")
        f = next((x for x in _fungsi(ast.parse(berkas.get(rel, ""))) if x.name == nama), None)
        ada = {c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "") for c in _panggilan(f)} if f else set()
        for p in panggil:
            if p not in ada:
                salah.append(f"{kunci}: tidak lagi memanggil `{p}`, jadi layar usang bisa menimpa simpanan orang lain")
    label = _label(berkas.get("services/simpan_usang.py", ""))
    for rel, teks in sorted(berkas.items()):
        if "simpan_usang" not in teks:
            continue
        for c in _panggilan(ast.parse(teks)):
            for k in (k for k in c.keywords if k.arg == "uang" and isinstance(k.value, (ast.Tuple, ast.List))):
                for x in (x.value for x in k.value.elts if isinstance(x, ast.Constant)):
                    if x not in label:
                        salah.append(f"{rel}:{c.lineno}: isian uang `{x}` belum punya nama di `simpan_usang.LABEL`")
    return salah, len(semua) + len(wajib) + len(tercatat)


def _label(teks: str) -> Set[str]:
    for n in ast.walk(ast.parse(teks)):
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "LABEL" and isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


# ── bukti merah ───────────────────────────────────────────────────────────────────────────────────────────────────────
_PINTU = 'LABEL: Dict[str, str] = {"price": "Harga"}\n'
_BAIK = """
class HargaPatch(BaseModel):
    price: float
class CatatanPatch(BaseModel):
    notes: str
@router.patch("/harga/{hid}")
async def ubah(hid: str, payload: HargaPatch, request: Request, dilihat=Depends(simpan_usang.penanda)):
    return await layanan.ubah_harga(hid, payload, dilihat)
@router.patch("/catatan/{cid}")
async def catat(cid: str, payload: CatatanPatch, request: Request):
    return await db.catatan.update_one({"id": cid}, {"$set": payload.dict()})
"""
_LAYANAN = """
async def ubah_harga(hid, payload, dilihat=None):
    isi = await simpan_usang.periksa({}, payload, dilihat, uang=("price",))
    return isi
"""


def _self_test() -> int:
    dasar = {"routers/harga.py": _BAIK, "services/layanan.py": _LAYANAN, "services/simpan_usang.py": _PINTU}

    def coba(ganti=None, daftar=(), batas=0, belum=0, wajib=None):
        return periksa({**dasar, **(ganti or {})}, list(daftar), batas, belum, wajib or {})[0]

    def rute_ganti(lama, baru):
        assert lama in _BAIK
        return {"routers/harga.py": _BAIK.replace(lama, baru)}
    lepas = rute_ganti(", dilihat=Depends(simpan_usang.penanda)", "")
    kasus = [
        ("rute yang memakai pintunya lewat layanan", coba(), 0),
        ("rute uang tanpa penanda", coba(lepas), 1),
        ("penanda diterima tetapi tidak diteruskan", coba(rute_ganti("payload, dilihat)", "payload)")), 1),
        ("penanda diteruskan tetapi layanannya tidak memeriksa", coba({"services/layanan.py": _LAYANAN.replace("simpan_usang.periksa({}, payload, dilihat,", "rapikan({}, payload,")}), 1),
        ("isian uang di dalam baris", coba(rute_ganti("class CatatanPatch(BaseModel):\n    notes: str", "class Baris(BaseModel):\n    harga: float\nclass CatatanPatch(BaseModel):\n    baris: List[Baris]")), 1),
        ("badan bebas", coba(rute_ganti("payload: CatatanPatch", "payload: GenericPatch")), 1),
        ("badan dibaca sendiri", coba(rute_ganti("cid: str, payload: CatatanPatch, request", "cid: str, request")), 1),
        ("terdaftar beralasan", coba(lepas, [("alasan", ["harga.py::ubah"])], 1), 0),
        ("daftar bertambah tanpa angkanya", coba(lepas, [("alasan", ["harga.py::ubah"])], 0), 1),
        ("masih terdaftar padahal sudah memakai pintu", coba(None, [("alasan", ["harga.py::ubah"])], 1), 1),
        ("yang belum dipasang bertambah", coba(lepas, [(BELUM, ["harga.py::ubah"])], 1, 0), 1),
        ("pintu lain masih memeriksa", coba(wajib={"services/layanan.py::ubah_harga": ("periksa",)}), 0),
        ("pintu lain berhenti memeriksa", coba({"services/lain.py": "async def tetapkan(x):\n    return x\n"}, wajib={"services/lain.py::tetapkan": ("periksa_berlaku",)}), 1),
        ("isian uang tanpa nama", coba({"services/simpan_usang.py": 'LABEL: Dict[str, str] = {"notes": "Catatan"}\n'}), 1),
    ]
    buruk = [f"{nama}: diharapkan {harap} pelanggaran, dapat {len(dapat)} {dapat}" for nama, dapat, harap in kasus if len(dapat) != harap]
    for x in buruk:
        print("  ✗", x)
    print(f"== SELF-TEST simpan_usang: {len(kasus) - len(buruk)}/{len(kasus)} kasus benar ==")
    return 1 if buruk else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return _self_test()
    berkas = baca()
    if "--daftar" in sys.argv:
        for r in rute(berkas):
            print("pintu " if r.pintu else "      ", r.kunci, r.jalur, ",".join(r.uang), "(badan bebas)" if r.bebas else "")
        return 0
    g = Guard("INV-USANG-01", "Simpanan orang lain tidak tertimpa diam-diam")
    salah, n = periksa(berkas, DAFTAR, BATAS, BATAS_BELUM, WAJIB)
    g.bump(n)
    for x in salah:
        g.add(x)
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
