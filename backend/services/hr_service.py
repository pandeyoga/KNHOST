"""HRD services (FASE H0) — helper murni-orchestration untuk modul HR.

Berisi:
- `next_employee_code()` — number series EMP-NNNNN (deret atomik `next_doc_number`, KP-T5).
- `redact_employee_pii()` — sembunyikan field PII (gaji, NPWP, BPJS no, rekening).
- `get_hr_settings()` / `bawaan_hr()` — config statutory; bawaannya dari registry (`hr.*`, G2-D 4b).
- `org_unit_map()` / `user_map()` / `enrich_employee()` — resolusi nama dept/posisi/akun (hindari N+1).
- `build_org_tree()` — bentuk hierarki Company(entitas) > department > position.

Tanpa JSX/HTTP — mudah diuji. Semua I/O async ke Mongo (motor).
"""
from typing import Any, Dict, List

from db import db

# Field PII yang diredaksi untuk pemirsa tanpa permission hr.view_pii.
PII_FIELDS = [
    "nik", "npwp", "ptkp_status", "bpjs_kes_no", "bpjs_tk_no", "jkk_risk_class",
    "bank_name", "bank_acc_no", "bank_acc_name", "base_salary", "allowances",
]

#: G2-D (4b, audit 05-A5-2 / 14-PY-08) — jalur kunci `hr.*` registry yang menjadi bawaan dokumen HR
#: (`system_settings{scope:"hr"}`, digabung `get_hr_settings` dan disemai `bootstrap.seed_hr_foundation`). Nilai statutori
#: (BPJS, PTKP, lembur, JKK) HANYA di registry (`config_catalog_ops.py`); dulu literal `DEFAULT_HR_SETTINGS` di sini
#: menulis ulang angka yang sama (potret uji `tests_mem/data/potret_bawaan_sebelum_G2D.json`). Tarif tidak berubah (H4).
JALUR_BAWAAN_HR = (
    "bpjs.kes_rate_employee", "bpjs.kes_rate_employer", "bpjs.kes_ceiling",
    "bpjs.jht_rate_employee", "bpjs.jht_rate_employer",
    "bpjs.jp_rate_employee", "bpjs.jp_rate_employer", "bpjs.jp_ceiling",
    "bpjs.jkm_rate_employer",
    "jkk_classes", "ptkp_table", "ter_enabled",
    "overtime.multiplier", "overtime.hours_divisor",
    "feature_toggles.bpjs_kesehatan", "feature_toggles.bpjs_ketenagakerjaan", "feature_toggles.pph21",
    "feature_toggles.npwp_required",
    "employment_types", "payroll_commission_mode",
)


def bawaan_hr() -> Dict[str, Any]:
    """Dokumen bawaan HR (salinan baru tiap panggilan) — `JALUR_BAWAAN_HR` + bawaan registry `hr.<jalur>`."""
    from config_registry import bawaan_bersarang
    return bawaan_bersarang(JALUR_BAWAAN_HR, awalan="hr.")


def __getattr__(name: str) -> Any:
    """Nama lama `DEFAULT_HR_SETTINGS` (dipakai `bootstrap.seed_hr_foundation`) = `bawaan_hr()`."""
    if name == "DEFAULT_HR_SETTINGS":
        return bawaan_hr()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


async def next_employee_code(entity_id: str = "") -> str:
    """Kode karyawan `EMP-#####` — KP-T5 (KP-35): deret ATOMIK lewat `next_doc_number` (jenis `emp`), bukan "baca kode
    terakhir + 1" (dua pendaftaran bersamaan dulu mendapat kode sama). Bawaan = deret bersama seluruh grup, bentuk
    sama; deret pertama disemai dari kode `EMP-` tertinggi yang ada. `entity_id` = PT karyawan (dipakai bila grup
    menjadikan deret ini per PT di Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen)."""
    from core_utils import next_doc_number
    # K-SDM-01 (audit pelatihan 18 Nov) — kode yang SUDAH dipakai dilewati. Pengisi karyawan dari akun di proses awal
    # (`bootstrap.seed_hr_foundation` langkah 3–4) memberi kode "jumlah karyawan + 1" di luar deret ini, sehingga deret
    # tertinggal dan "Tambah Karyawan" pertama sesudah akun baru + server dinyalakan ulang gagal 500 (indeks unik
    # `uq_code`) — layar menulis "Tidak bisa menghubungi server". Tiap putaran menghabiskan satu nomor deret.
    for _ in range(_EMP_CODE_MAX_SKIP):
        code = await next_doc_number("hr_employees", "code", "EMP-", width=5, entity_id=entity_id or None,
                                     scheme="shared", kind="emp")
        if not await db.hr_employees.find_one({"code": code}, {"_id": 1}):
            return code
    return code


_EMP_CODE_MAX_SKIP = 500   # batas aman lompatan kode terpakai (jumlah karyawan yang diisi di luar deret)


def redact_employee_pii(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Set field PII ke None + flag pii_redacted (untuk pemirsa tanpa hr.view_pii)."""
    if not doc:
        return doc
    out = dict(doc)
    for f in PII_FIELDS:
        if f in out:
            out[f] = None
    out["pii_redacted"] = True
    return out


def tanpa_isian_tersembunyi(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Buang isian data pribadi yang kosong dari perubahan orang yang tidak bisa melihatnya: formulirnya mengirim balik
    kolom tersembunyi sebagai kosong, dan itu tidak boleh menghapus nilai yang tersimpan. Nilai baru yang diketik tetap ikut."""
    return {k: v for k, v in updates.items() if k not in PII_FIELDS or v not in (None, "", [], {})}


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Gabung rekursif dua dict. Nilai dict di-merge per-leaf; non-dict ditimpa.

    Dipakai agar update parsial pada config bersarang (mis. `bpjs`) tidak
    menghapus key saudara yang tak dikirim klien.
    """
    out: Dict[str, Any] = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out



async def get_hr_settings(entity_id: str = "", at: Any = None) -> Dict[str, Any]:
    """Ambil config HR (deep-merge default + tersimpan; tersimpan menang per-leaf).

    Deep-merge mencegah HILANGNYA sub-key statutory: bila dokumen tersimpan hanya
    memuat sebagian `bpjs` (mis. tersisa kes_*), key lain (jht/jp/jkm/ceiling) tetap
    diisi dari bawaan registry (`bawaan_hr`), bukan ikut lenyap (anti data-loss).

    FASE E-4 (E4.5) — `entity_id` menambahkan lapisan **badan usaha** di atas nilai
    global. Ini kebutuhan nyata: satu badan usaha bisa PKP dengan karyawan tetap
    (BPJS penuh, PPh21 TER) sementara badan usaha lain non-PKP dengan tenaga
    borongan. Tanpa `entity_id`, hasilnya identik dengan perilaku lama.

    G3-B (4d) — kunci BERTANGGAL (`hr.bpjs.*`, `hr.jkk_classes`, `hr.overtime.*`, `hr.ptkp_table`) tidak diproyeksikan
    ke dokumen HR; jalurnya diisi nilai resolver yang berlaku pada `at` (tanggal/periode dokumen, `saat_tanggal`;
    kosong = sekarang). Proses gaji memanggil dengan akhir periode gaji, sehingga slip periode sebelum tanggal berlaku
    tarif baru tetap memakai tarif lama, juga bila dihitung ulang.
    """
    rec = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
    stored = {k: v for k, v in (rec or {}).items()
              if k not in ("scope", "id", "created_at", "updated_at")}
    merged = deep_merge(bawaan_hr(), stored)
    ent = entity_id if entity_id and entity_id != "all" else ""
    ovr: Dict[str, Any] = {}
    if ent:
        from services.config_resolver import entity_overlay
        ovr = await entity_overlay("hr", entity_id) or {}
        if ovr:
            merged = deep_merge(merged, ovr)
    from services.config_resolver import timpa_bertanggal
    await timpa_bertanggal(merged, "hr", {"entity_id": ent}, at,
                           legacy={"hr": rec or {}, **({ent: {}} if ent else {})})
    if ent:
        merged["entity_id"] = entity_id
        merged["entity_overrides"] = sorted(ovr.keys())
    return merged


async def employee_id_of_user(user_id: str) -> str:
    """PR-T7 — id karyawan milik akun ini, dari SUMBER YANG SAMA dengan `GET /api/hr/employees/me`
    (`hr_employees.user_id`). Hanya membaca baris karyawan pengguna itu sendiri (bukan daftar), jadi tidak butuh
    pagar entitas; dipindah dari `routers/auth.py` supaya router tidak menyentuh koleksi ter-scope secara langsung
    (gate isolasi E0.10)."""
    emp = await db.hr_employees.find_one({"user_id": user_id or ""}, {"_id": 0, "id": 1})
    return (emp or {}).get("id", "") or ""


async def org_unit_map(entity_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Map id -> unit (name/unit_type/parent) untuk resolusi nama dept/posisi."""
    ids = [e for e in (entity_ids or []) if e]
    if not ids:
        return {}
    units = await db.hr_org_units.find(
        {"entity_id": {"$in": ids}},
        {"_id": 0, "id": 1, "name": 1, "unit_type": 1, "parent_id": 1}).to_list(5000)
    return {u["id"]: u for u in units}


async def user_map(user_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Map id -> user (name/role/email) untuk karyawan yang punya akun login."""
    ids = [u for u in (user_ids or []) if u]
    if not ids:
        return {}
    users = await db.users.find(
        {"id": {"$in": ids}},
        {"_id": 0, "id": 1, "name": 1, "role": 1, "email": 1}).to_list(5000)
    return {u["id"]: u for u in users}


def enrich_employee(emp: Dict[str, Any], omap: Dict[str, Any],
                    umap: Dict[str, Any]) -> Dict[str, Any]:
    """Tambahkan field turunan: department_name, position_name, user_name/role, has_account."""
    out = dict(emp)
    dep = omap.get(out.get("department_id"))
    pos = omap.get(out.get("position_id"))
    out["department_name"] = dep["name"] if dep else ""
    out["position_name"] = pos["name"] if pos else ""
    usr = umap.get(out.get("user_id"))
    out["user_name"] = usr["name"] if usr else ""
    out["user_role"] = usr["role"] if usr else ""
    out["user_email"] = usr.get("email", "") if usr else ""
    out["has_account"] = bool(usr)
    return out


def build_org_tree(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bentuk hierarki dari daftar unit (parent_id). Root = unit tanpa parent valid.

    Hasil tiap node: {...unit, children: [...]}. Stabil untuk Company > dept > position.
    """
    by_id: Dict[str, Dict[str, Any]] = {u["id"]: {**u, "children": []} for u in units}
    roots: List[Dict[str, Any]] = []
    for node in by_id.values():
        pid = node.get("parent_id")
        if pid and pid in by_id:
            by_id[pid]["children"].append(node)
        else:
            roots.append(node)
    # urutkan: department dulu lalu position, alfabetis nama
    def _sort(items: List[Dict[str, Any]]):
        items.sort(key=lambda x: (0 if x.get("unit_type") == "department" else 1,
                                  (x.get("name") or "").lower()))
        for it in items:
            _sort(it["children"])
    _sort(roots)
    return roots
