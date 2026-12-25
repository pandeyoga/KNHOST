#!/usr/bin/env python3
"""verify_scope_guard.py — GUARDRAIL **G-SCOPE-01** (usulan audit B3b §8, FIX-1 9 Nov 2026).

Kelas bug: endpoint `…/{id}…` di router WMS-RFID membaca/menulis dokumen hanya lewat `find_one({"id": …})` tanpa
pemeriksa cakupan PT/lokasi → pengguna PT A / lokasi Soreang membuka dokumen PT B / Jakarta bila tahu id-nya
(FRM-23 `/inbound/qc/tasks/{id}/rolls`, SCP-1 lima endpoint roll RFID, tag-history, riwayat perbaikan roll).

Cek STATIK (AST): setiap fungsi rute ber-parameter path di router cakupan WMS-RFID wajib memanggil salah satu penjaga
yang dikenal (langsung atau lewat helper modul berawalan `_`): `assert_entity_access`, `assert_active_entity_access`,
`guard_doc`, `location_scope.*`, pemuat dokumen bertanda cakupan (`_guard*`, `_load_session`, `_session`, `_qc_task`,
`_roll*`, `pa._get`/layanan PA bercakupan, `rps.*`/`rfid.*` bercakupan `resolve_scope_ids`), atau izin konfigurasi
perangkat `require_permission(request, "rfid_device", …)` (infrastruktur; PR-T2 menggantikan `require_role(["admin"])`).
Pengecualian SENGAJA dicatat di `ALLOW` beserta alasannya.
P1-G — rute yang MENULIS lebih ketat: pemeriksaan LOKASI kerja (`PAGAR_LOKASI`) wajib dilewati di semua jalur (`_jalur.selalu`),
bukan hanya PT dan bukan hanya di satu cabang; pengecualiannya `TANPA_LOKASI`, beralasan, baris basi = merah.
Pelengkap RUNTIME: `backend/tests/test_fix1_cakupan.py::test_g_scope_01_sweep_get_by_id` (sapuan OpenAPI, id milik
PT & lokasi lain → 403/404).

CARA PAKAI
    python scripts/guardrails/verify_scope_guard.py            # gate (exit 1 bila ada endpoint tanpa penjaga)
    python scripts/guardrails/verify_scope_guard.py --self-test # bukti-merah: pola bocor HARUS tertangkap
"""
import ast
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jalur import ada, selalu  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
ROUTERS = ROOT / "backend" / "routers"
SCOPE_ROUTERS = [
    "wms.py", "putaway_orders.py", "transfers.py", "cycle_count.py", "initial_registration.py", "qc_inspection.py",
    "inspections.py", "warehouses.py", "rfid.py", "rfid_printers.py", "inventory.py", "inbound_receiving.py",
    "inbound_receiving_extra.py", "inbound_scan_label.py", "outbound_picking.py", "outbound_picking_extra.py",
    "logistics.py", "goods_receipts.py", "cutting.py", "repair_orders.py",
]
GUARD_RE = re.compile(
    r"assert_entity_access|assert_active_entity_access|guard_doc|location_scope\.|_assert_\w+\(|_guard\w*\(|"
    r"_load_session\(|_session\(|_qc_task\(|_roll\w*\(|pa\._get\(|resolve_scope_ids\(|_scope\(request\)|"
    r"require_permission\(request, [\"']rfid_device[\"']|_guarded\(|ctx\.can_access\(|can_access\(|_act\(|_doc_scope\(|_grn\(|_load\(|"
    r"resolve_list_scope\(|resolve_work_scope\(|"
    # G3-A — `assert_entity_access` + kaitan fisik gudang (orang gudang bekerja per gudang, lintas PT)
    r"pastikan_akses\(|wajib_di_gudang\(|"
    # kanal PERANGKAT (X-Device-Key) — identitas = perangkat terdaftar di gedungnya, bukan sesi pengguna
    r"_device\(request\)|ing\.authenticate\(")
# Endpoint ber-parameter path yang SENGAJA tanpa penjaga dokumen — WAJIB beralasan.
ALLOW = {
    ("warehouses.py", "get_warehouse_gate_policy"): "kebijakan gate gedung = konfigurasi gedung, bukan dokumen PT",
    ("rfid.py", "get_gate_status"): "status perangkat gate (daring/kunci) = konfigurasi perangkat, tanpa dokumen PT",
    ("rfid_printers.py", "get_printer_profile"): "profil printer = konfigurasi perangkat, tanpa dokumen PT",
    ("inbound_receiving.py", "complete_inbound_receiving"):
        "penjaga di layanan: complete_task(ctx=…) → assert_entity_access(task, wms_tasks) (PT + lokasi)",
    ("goods_receipts.py", "get_dn_profile"): "param = id mitra; profil dibaca per PT aktif pemanggil",
    ("goods_receipts.py", "patch_dn_profile"): "param = id mitra; profil ditulis per PT aktif pemanggil",
    ("cutting.py", "set_caps"): "kemampuan potong lokasi = konfigurasi (izin sample_order.cutting_config)",
}
#: P1-G — pemanggilan yang memeriksa GUDANG dokumennya terhadap lokasi kerja pelaku.
PAGAR_LOKASI = {
    "assert_entity_access", "assert_active_entity_access", "guard_doc", "pastikan_akses", "ambil_dokumen", "doc_in_scope",
    "assert_dokumen", "assert_warehouse", "assert_doc_side", "warehouse_ids_for", "wajib_di_gudang", "wajib_barang_retur",
    "resolve_list_scope", "resolve_work_scope", "authenticate"}
#: Router yang meneruskan `ctx` ke layanannya; layanan itu memagari lokasi saat memuat dokumennya.
LEWAT_LAYANAN = {"goods_receipts.py": "goods_receipt_service.load(grn_id, ctx) → assert_active_entity_access"}
#: Rute tulis yang SENGAJA tanpa pemeriksaan lokasi — wajib beralasan, hanya boleh berkurang.
_PERANGKAT = "pengaturan perangkat (izin rfid_device.configure), bukan pekerjaan gudang"
TANPA_LOKASI = {
    ("rfid.py", "patch_device"): _PERANGKAT, ("rfid.py", "del_device"): _PERANGKAT, ("rfid.py", "post_device_api_key"): _PERANGKAT,
    ("rfid_printers.py", "put_printer_profile"): _PERANGKAT,
    ("cutting.py", "set_caps"): "kemampuan potong lokasi = konfigurasi (izin sample_order.cutting_config)",
    ("inventory.py", "set_opening_cost"): "mengisi HPP = pekerjaan kantor (izin product.create), PT-nya dipagari",
    ("inbound_receiving.py", "complete_inbound_receiving"): "penjaga di layanan: complete_task(ctx=…) → assert_entity_access",
    ("goods_receipts.py", "grn_dn_profile_patch"): "cara membaca surat jalan per mitra dan PT aktif, tanpa gudang",
}
# G4-A — `logistics.py`: pintu pengiriman yang menjawab dengan dokumen pengirimannya wajib lewat `_balas`, penyaring yang sama
# dengan pintu bacanya (biaya kirim, kode ambil). Yang hanya menjawab potongan kecil (foto, tanda sudah dihapus) tidak ikut.
POTONGAN = {"add_photo", "delete_photo", "delete_position", "get_photo_bytes", "list_deliveries", "count_deliveries"}
G, R, B, X = "\033[92m", "\033[91m", "\033[1m", "\033[0m"


def _route_path(dec):
    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in (
            "get", "post", "put", "patch", "delete") and dec.args and isinstance(dec.args[0], ast.Constant):
        return dec.func.attr, str(dec.args[0].value)
    return None


def scan_source(name: str, src: str):
    tree = ast.parse(src)
    helpers = {n.name: ast.get_source_segment(src, n) or "" for n in tree.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("_")}
    bad = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        routes = [r for r in (_route_path(d) for d in node.decorator_list) if r]
        if not routes or not any("{" in p for _, p in routes):
            continue
        if (name, node.name) in ALLOW:
            continue
        body = ast.get_source_segment(src, node) or ""
        called = set(re.findall(r"\b(_\w+)\(", body))
        text = body + "".join(helpers.get(c, "") for c in called)
        if not GUARD_RE.search(text):
            bad.append((name, node.name, routes[0][0].upper(), routes[0][1]))
    return bad


def tulis_tanpa_lokasi(name: str, src: str):
    """P1-G — rute tulis ber-id yang punya jalur tanpa pemeriksaan lokasi kerja."""
    fungsi = {n.name: n for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    rute = {k: [r for r in map(_route_path, n.decorator_list) if r] for k, n in fungsi.items()}
    pagar = set(PAGAR_LOKASI)

    def kena(n):
        if not isinstance(n, ast.Call):
            return False
        nama = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
        return nama in pagar or name in LEWAT_LAYANAN and isinstance(n.func, ast.Attribute) and any(
            isinstance(a, ast.Name) and a.id == "ctx" for a in [*n.args, *[k.value for k in n.keywords]])

    while True:   # pembantu berkas ini yang memuat pagar = pagar
        baru = {k for k, n in fungsi.items() if k not in pagar and not rute[k] and ada(n, kena)}
        if not baru:
            break
        pagar |= baru
    return [(name, k, r[0][0].upper(), r[0][1]) for k, r in rute.items()
            if any("{" in p for _, p in r) and any(m != "get" for m, _ in r) and not selalu(fungsi[k].body, kena)]


def balasan_tanpa_saring(src: str):
    """Baris fungsi rute `/deliveries…` yang mengembalikan dokumen pengiriman dari layanannya tanpa `_balas`."""
    def dari_layanan(x):
        x = x.value if isinstance(x, ast.Await) else x
        return isinstance(x, ast.Call) and (
            isinstance(x.func, ast.Attribute) and isinstance(x.func.value, ast.Name) and x.func.value.id == "lg" and x.func.attr not in POTONGAN
            or isinstance(x.func, ast.Name) and x.func.id == "_guard")

    def bocor(x, nama):
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "_balas":
            return False
        if isinstance(x, ast.Subscript) or isinstance(x, ast.Call) and ast.unparse(x.func) == "trips.manifest":      # satu isian; daftar barang tanpa biaya
            return False
        return dari_layanan(x) or isinstance(x, ast.Name) and x.id in nama or any(bocor(a, nama) for a in ast.iter_child_nodes(x))

    bad = []
    for node in ast.parse(src).body:
        if not isinstance(node, ast.AsyncFunctionDef) or not any(r and "/deliveries" in r[1] for r in map(_route_path, node.decorator_list)):
            continue
        nama = {t.id for n in ast.walk(node) if isinstance(n, ast.Assign) and dari_layanan(n.value) for t in n.targets if isinstance(t, ast.Name)}
        if any(isinstance(n, ast.Return) and n.value and bocor(n.value, nama) for n in ast.walk(node)):
            bad.append(node.lineno)
    return bad


def main() -> int:
    if "--self-test" in sys.argv:
        leak = ('from fastapi import APIRouter\nrouter = APIRouter()\n'
                '@router.get("/x/{task_id}/rolls")\nasync def f(task_id: str, request):\n'
                '    task = await db.wms_tasks.find_one({"id": task_id})\n    return task\n')
        ok = ('@router.get("/x/{task_id}/plan")\nasync def g(task_id, request):\n'
              '    return await _qc_task(task_id, request)\n')
        caught = scan_source("demo.py", leak)
        clean = scan_source("demo.py", "from fastapi import APIRouter\nrouter = APIRouter()\n" + ok)
        lokasi = ('async def _w(ctx, x):\n    if ctx.warehouse_ids:\n        await location_scope.assert_dokumen(ctx, "a", x, "b")\n'
                  '@router.post("/r/{x}/tag")\nasync def f(x, request):\n    ctx = await entity_ctx(request)\n    %s\n    return await svc.tag(x)\n')
        harap = (("resolve_scope_ids(ctx, None)", 1), ("await _w(ctx, x)", 0), ("assert_entity_access(d, 'inventory_rolls', ctx)", 0),
                 ("if x == 'a':\n        await _w(ctx, x)", 1), ("await svc.baca(x, ctx)", 1))
        salah = [isi for isi, n in harap if len(tulis_tanpa_lokasi("demo.py", lokasi % isi)) != n]
        if salah or len(tulis_tanpa_lokasi("goods_receipts.py", lokasi % "await svc.baca(x, ctx)")) or tulis_tanpa_lokasi(
                "demo.py", (lokasi % "pass").replace("post(", "get(")):
            print(f"{R}[SELF-TEST GAGAL]{X} pagar lokasi rute tulis: {salah}")
            return 1
        polos = '@router.post("/deliveries/{x}/transition")\nasync def f(x):\n    doc = await lg.transition(x)\n    return doc\n'
        if caught and not clean and balasan_tanpa_saring(polos) and not balasan_tanpa_saring(polos.replace("return doc", "return await _balas(doc, 1)")):
            print(f"{G}[SELF-TEST OK]{X} pola bocor tertangkap, pola berpenjaga lolos")
            return 0
        print(f"{R}[SELF-TEST GAGAL]{X} caught={caught} clean={clean}")
        return 1
    bad, tulis = [], []
    for name in SCOPE_ROUTERS:
        p = ROUTERS / name
        if p.exists():
            bad += scan_source(name, p.read_text(encoding="utf-8"))
            tulis += tulis_tanpa_lokasi(name, p.read_text(encoding="utf-8"))
    basi = sorted(set(TANPA_LOKASI) - {(x[0], x[1]) for x in tulis})
    tulis = [x for x in tulis if (x[0], x[1]) not in TANPA_LOKASI]
    print(f"{B}G-SCOPE-01 — endpoint /{{id}} WMS-RFID wajib berpenjaga cakupan{X} ({len(SCOPE_ROUTERS)} router)")
    for name, fn, meth, path in bad:
        print(f"  {R}[TANPA PENJAGA]{X} {name}:{fn} {meth} {path}")
    for name, fn, meth, path in tulis:
        print(f"  {R}[TULIS TANPA PAGAR LOKASI]{X} {name}:{fn} {meth} {path} — pakai `location_scope.assert_dokumen` atau pagar "
              "dokumennya di semua jalur")
    for name, fn in basi:
        print(f"  {R}[PENGECUALIAN BASI]{X} TANPA_LOKASI {name}:{fn} sudah berpagar atau tidak ada; hapus barisnya")
    polos = balasan_tanpa_saring((ROUTERS / "logistics.py").read_text(encoding="utf-8"))
    for baris in polos:
        print(f"  {R}[BALASAN TANPA SARING]{X} logistics.py:{baris} jawab lewat `_balas(doc, actor)`")
    if bad or polos or tulis or basi:
        print(f"{R}MERAH{X}: {len(bad)} endpoint tanpa pemeriksa cakupan PT/lokasi, {len(tulis)} rute tulis tanpa pagar lokasi, "
              f"{len(basi)} pengecualian basi, {len(polos)} balasan pengiriman tanpa penyaring")
        return 1
    print(f"{G}HIJAU{X}: semua endpoint ber-parameter path memanggil penjaga (pengecualian beralasan: {len(ALLOW)}), "
          f"rute tulisnya berpagar lokasi (pengecualian beralasan: {len(TANPA_LOKASI)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
