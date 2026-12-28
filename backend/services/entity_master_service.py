"""entity_master_service (FASE E-4 · E4a) — MASTER BERLAPIS: **global → badan usaha**.

KENAPA ADA BERKAS INI
Keputusan pemilik #6: *"semua master/konfigurasi yang masih bersama harus jadi per
entitas"*. Tetapi memindahkan master SHARED → SCOPED secara naif akan **menghilangkan
baris lama dari layar** (baris tanpa `entity_id` tidak cocok filter apa pun) dan memaksa
admin menyalin 6 syarat pembayaran × puluhan badan usaha satu per satu.

Pola yang dipakai (sama dengan `incentive_rates`/`approval_rules` sejak FASE E-0):
    baris `entity_id="all"`  = **GLOBAL**, berlaku untuk semua badan usaha (bawaan)
    baris `entity_id="ent_x"` = **OVERRIDE**, hanya untuk badan usaha itu — dan MENANG
Satu kunci (`key_field`, mis. `code`) hanya boleh muncul sekali per lapisan, sehingga
"harga efektif"-nya master selalu tunggal: override kalau ada, kalau tidak global.

Yang DISENGAJA di sini:
  * `patch` pada baris GLOBAL saat satu badan usaha sedang aktif **DITOLAK** dengan
    kalimat menuntun. Alasannya nyata: admin yang sedang bekerja "di CV Kanda Suka"
    dan menekan Simpan pada baris Global akan mengubah nilai untuk SEMUA badan usaha
    tanpa sadar. Jalur yang benar: tombol **Buat khusus <badan usaha>** (`override`).
  * `revert` MENGHAPUS baris override (bukan menonaktifkan). Baris override yang
    "nonaktif" tetap sebuah override — ia akan tetap menutupi baris global dan
    membingungkan. Jejaknya tersimpan di audit log, bukan di master.
  * Di mode "Semua Entitas" (`view_all`) baris baru lahir sebagai **GLOBAL**, karena
    tidak ada satu badan usaha yang bisa memilikinya.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc
from entity_scope import EntityContext, assert_write_entity
from services import baca_sekali, simpan_usang

# Nilai field entitas yang dianggap GLOBAL. `""`/`None` ditoleransi karena data
# demo/lama pernah menulis kosong sebelum migrasi E4b berjalan.
GLOBAL_ID = "all"
GLOBAL_VALUES: Tuple[Any, ...] = ("all", "", None)


@dataclass(frozen=True)
class MasterSpec:
    kind: str                 # slug di URL, mis. "payment-terms"
    collection: str
    label: str                # nama untuk manusia (bahasa Indonesia)
    key_field: str            # kunci keunikan per lapisan
    name_field: str           # field yang dipakai sebagai judul baris
    id_prefix: str
    fields: Tuple[str, ...]   # field yang boleh dibuat/diubah lewat API generik
    sort: Tuple[Tuple[str, int], ...] = (("sort", 1),)
    active_field: str = "active"
    manage: bool = True       # False = hanya ditampilkan (punya layar sendiri)
    screen: str = ""          # deep-link `?view=` layar khusus (bila manage=False)
    hint: str = ""            # penjelasan singkat di layar


MASTERS: Dict[str, MasterSpec] = {
    "payment-terms": MasterSpec(
        kind="payment-terms", collection="payment_terms", label="Syarat Pembayaran",
        key_field="code", name_field="name", id_prefix="pterm",
        fields=("code", "name", "type", "net_days", "dp_percent",
                "installment_count", "sort", "active", "notes"),
        sort=(("sort", 1), ("code", 1)),
        hint="Dipakai pesanan penjualan, POS, dan penagihan. Badan usaha non-PKP "
             "biasanya butuh syarat bayar sendiri.",
    ),
    "expense-categories": MasterSpec(
        kind="expense-categories", collection="expense_categories", label="Kategori Biaya",
        key_field="code", name_field="label", id_prefix="excat",
        fields=("code", "label", "account_code", "sort", "active", "notes"),
        sort=(("sort", 1), ("code", 1)),
        hint="Memetakan pengeluaran kas kecil & penyelesaian uang muka ke akun buku besar. "
             "Akun tujuan bisa berbeda antar badan usaha. Dikelola di "
             "Pengaturan › Keuangan & Pajak › Kategori Beban.",
    ),
    "document-templates": MasterSpec(
        kind="document-templates", collection="document_templates",
        label="Template Dokumen & Kop Surat",
        key_field="document_type", name_field="name", id_prefix="tmpl",
        fields=("document_type", "name", "header", "footer", "columns", "logo_url",
                "paper_size", "orientation", "margin_mm", "signature_left",
                "signature_right", "section_order", "notes", "status"),
        sort=(("document_type", 1),),
        active_field="status",
        hint="Kop surat & tata letak Surat Jalan / Invoice. Tiap badan usaha punya nama, "
             "alamat, dan logo sendiri sehingga template ini wajib bisa ditimpa. Dikelola di "
             "Pengaturan › Dokumen & Notifikasi › Template Dokumen.",
    ),
    "sales-return-policies": MasterSpec(
        kind="sales-return-policies", collection="sales_return_policies",
        label="Kebijakan Retur Jual",
        key_field="name", name_field="name", id_prefix="srpol",
        fields=("name", "scope", "scope_ref", "window_days", "restocking_fee_pct",
                "require_inspection", "enforce_window", "link_to_supplier_window",
                "condition_requirements", "valid_from", "valid_until", "notes", "status"),
        sort=(("created_at", -1),),
        active_field="status",
        manage=False, screen="return-policies",
        # Fase 3 · P2 (P16-K1) — letak layar mengikuti menu Pengaturan baru.
        hint="Jendela retur, biaya restocking, dan kewajiban inspeksi. Dikelola di "
             "Pengaturan › Penjualan › Kebijakan Retur.",
    ),
    "incentive-rates": MasterSpec(
        kind="incentive-rates", collection="incentive_rates", label="Tarif Insentif Sales",
        key_field="category", name_field="category", id_prefix="irate",
        fields=(),
        sort=(("category", 1),),
        # Fase 3 · P2 (D-03) — dulu menunjuk "CRM › Tarif Insentif" () padahal layarnya di Pengaturan.
        manage=False, screen="incentive-rates",
        hint="Tarif komisi per kategori produk + bawaan komisi. Dikelola di "
             "SDM › Kinerja & Insentif › Skema & Tarif.",
    ),
    "approval-rules": MasterSpec(
        kind="approval-rules", collection="approval_rules", label="Aturan Persetujuan",
        key_field="doc_type", name_field="doc_type", id_prefix="aprule",
        fields=(),
        sort=(("doc_type", 1), ("sort", 1)),
        manage=False, screen="approval-rules",
        hint="Ambang nilai & peran yang wajib menyetujui. Dikelola di "
             "Pengaturan › Persetujuan › Aturan Persetujuan.",
    ),
    # ── FASE L (2026-08-18) — LINI PRODUK: pembagian kerja MD (woven/knit/printing)
    # yang HARUS bisa bertambah tanpa ubah kode. Dibuat master berlapis supaya satu
    # badan usaha boleh punya lini yang tidak dipakai badan usaha lain (mis. hanya
    # KSC yang mengerjakan printing), tanpa memaksa seluruh grup.
    # Nilai benih ada di `domain_registry.PRODUCT_LINES`; pembacanya satu:
    # `services/master_registry.py`.
    "product-lines": MasterSpec(
        kind="product-lines", collection="product_lines", label="Lini Produk",
        key_field="code", name_field="name", id_prefix="pline",
        fields=("code", "name", "sort", "active", "notes",
                # INV-LINE-02 — pengikat ke fisika kain ("" = tidak mengikat, mis. printing)
                "fabric_type_required",
                # USULAN satuan saat membuat produk/PO. BUKAN sumber satuan kendali
                # (itu tetap `fabric_type.control_uom` + `products.base_unit`).
                "measure_unit_default",
                # urutan tahap untuk papan PO & SPK makloon (FASE T memakai kode master tahap)
                "stage_sequence",
                # usulan jenis sampling saat membuat permintaan sample (FASE S)
                "sample_types_default"),
        sort=(("sort", 1), ("code", 1)),
        hint="Pembagian kerja MD: woven / knit / printing (bisa ditambah). Menentukan "
             "penyaring 12 layar, pagar akses staf (Akun & Akses → Lini), urutan tahap "
             "papan PO, dan usulan jenis sampling.",
    ),
    # ── FASE T (2026-08-19) — TAHAPAN PROSES: daftar langkah kerja pemilik
    # (benang · tenun · rajut · pfp · pfd · celup · SCREEN · printing · proofing ·
    # inspect) yang HARUS bisa bertambah tanpa programmer. Dibuat berlapis karena
    # satu badan usaha boleh punya langkah yang tidak dipakai badan usaha lain
    # (mis. hanya KSC yang membuat kasa sendiri).
    # Nilai benih: `domain_registry.PROCESS_STAGES`; pembacanya satu:
    # `services/master_registry.py` (sama seperti lini produk FASE L).
    "process-stages": MasterSpec(
        kind="process-stages", collection="process_stages", label="Tahapan Proses",
        key_field="code", name_field="name", id_prefix="pstg",
        fields=("code", "name", "kind", "applies_to_lines", "seq", "active", "notes",
                # mitra wajib? (SPK tanpa mitra hanya DIPERINGATKAN — keputusan 3b)
                "needs_vendor",
                # sambungan ke mesin tarif/estimasi makloon
                "process_type", "target_use",
                # changes_stage=False → kain TIDAK berubah (qty keluar = qty masuk)
                "changes_stage", "from_stage", "to_stage",
                "tariff_basis_default",
                # FASE T (1c) — apakah KAIN bergerak: moves | service_only | either
                "material_flow", "material_flow_default"),
        sort=(("seq", 1), ("code", 1)),
        # Fase 4 · R6 (G5-61 sisa) — teks bantu tampil ke pengguna: tanpa nama field ber-backtick; istilah sama
        # dengan label kolom di layar (dulu ditimpa layar lewat `HINT_OVERRIDE` di EntityMastersView).
        hint="Langkah kerja yang dipantau papan PO & SPK makloon. “Mesin tarif/estimasi” "
             "menyambung ke tarif; “Mengubah kain? Tidak” = jasa yang tidak mengubah kain "
             "(mis. pembuatan screen/kasa); “Aliran kain” menentukan apakah kain benar-benar "
             "dikirim ke mitra atau hanya jasa.",
    ),
    # ── FASE S (2026-08-23) — JENIS SAMPLING: labdip · handfeel · proofing (boleh
    # LEBIH DARI SATU dalam satu permintaan). Dibuat master karena DUA kelakuan yang
    # dulu tertanam di kode kini jadi data di baris ini:
    #   `requires_design`     — dulu `if stype == "proofing"` di rnd_sample_service
    #   `measurement_fields`  — dulu 5 field TETAP di `schemas_rnd.RoundMeasurements`,
    #                           sehingga handfeel/proofing kehilangan kolom yang relevan
    # Berlapis (global → badan usaha) karena satu badan usaha boleh punya jenis yang
    # tidak dipakai badan usaha lain (mis. hanya KSC yang mengerjakan proofing).
    # Benih: `domain_registry.SAMPLE_TYPES`; pembacanya satu: `services/master_registry.py`.
    "sample-types": MasterSpec(
        kind="sample-types", collection="sample_types", label="Jenis Sampling",
        key_field="code", name_field="name", id_prefix="stype",
        fields=("code", "name", "applies_to_lines", "seq", "active", "notes",
                # proofing → wajib kode desain (perilaku lama, kini data)
                "requires_design",
                # hasil ukur yang WAJIB diisi saat menutup round jenis ini
                "measurement_fields"),
        sort=(("seq", 1), ("code", 1)),
        hint="Jenis sampling yang bisa diminta ke supplier; satu permintaan boleh menempuh "
             "beberapa jenis sekaligus. “Wajib kode desain?” memaksa kode desain; “Hasil ukur "
             "wajib” menentukan kolom hasil ukur di form setor hasil.",
    ),
    # ── FASE I — ALASAN KELUHAN RETUR ──────────────────────────────────────────
    # Pemilik ingin lembar retur menyebut SEBABNYA. Dijadikan master (bukan enum
    # beku) karena sebab keluhan tumbuh dari lapangan: kode yang hari ini belum ada
    # ("bau", "tepi bergelombang") harus bisa ditambah tanpa programmer — dan
    # laporan "keluhan apa yang paling sering" hanya berarti kalau kodenya stabil.
    # Berlapis global → badan usaha: satu badan usaha boleh punya kode sendiri.
    # Benih: `domain_registry.COMPLAINT_REASONS`; pembacanya satu:
    # `services/master_registry.py`.
    "complaint-reasons": MasterSpec(
        kind="complaint-reasons", collection="complaint_reasons",
        label="Alasan Keluhan Retur",
        key_field="code", name_field="name", id_prefix="creas",
        fields=("code", "name", "applies_to_lines", "seq", "active", "notes",
                # keluhan yang WAJIB dibuktikan lewat inspeksi fisik
                "needs_inspection",
                # wajar diteruskan sebagai klaim ke supplier/makloon
                "claimable",
                "ongkir_ditanggung"),   # RQC — penanggung ongkir retur: kn / pelanggan (kosong = kn)
        sort=(("seq", 1), ("code", 1)),
        hint="Sebab keluhan yang bisa dipilih saat mencatat retur pelanggan. “Wajib diperiksa "
             "fisik?” memaksa retur diperiksa lewat SPK Inspeksi sebelum kredit/ganti diberikan; "
             "“Bisa diklaim ke supplier?” menandai keluhan yang wajar diteruskan sebagai klaim "
             "ke supplier.",
    ),
    # ── PM-T1 (K-34) — CARA BAYAR: satu daftar untuk semua layar "dibayar lewat apa". Berlapis supaya satu cara bayar
    # bisa dimatikan untuk satu PT ("Buat khusus PT" → nonaktif). Benih: `services/payment_method_service.BENIH`;
    # pembacanya satu: `services/payment_method_service.py` (`normalize`, `get`, `active_for`, `is_cash`).
    "payment-methods": MasterSpec(
        kind="payment-methods", collection="payment_methods", label="Cara Bayar",
        key_field="code", name_field="name", id_prefix="pmeth",
        fields=("code", "name", "needs_account", "needs_reference", "needs_due_date", "is_new_money",
                "directions", "aliases", "sort", "active", "notes"),
        sort=(("sort", 1), ("code", 1)),
        hint="Pilihan “dibayar lewat apa” di kwitansi, bayar tagihan pemasok, kontrabon, biaya masuk, uang muka, denda, "
             "selisih bayar, dan pelunasan antar-PT. Nonaktifkan untuk satu PT lewat “Buat khusus”. “Kata lama” "
             "dipetakan ke kode ini (mis. tunai → Tunai).",
    ),
}

# Koleksi yang dikelola mesin ini — dipakai gate & migrasi supaya daftarnya satu sumber.
LAYERED_COLLECTIONS: Tuple[str, ...] = tuple(s.collection for s in MASTERS.values())


# Keputusan owner 2026-10-21 (ROLE-01 lanjutan) — izin TULIS per jenis master = izin domain
# layar khususnya ("satu data → satu izin"), sehingga dapat diatur per peran di matriks izin.
# Aksi kosong = mengikuti operasi (create/update/delete). Jenis tanpa entri tetap settings.manage.
WRITE_PERMISSION: Dict[str, Tuple[str, str]] = {
    "payment-terms": ("entity", ""),                   # entity.create/update/delete
    "expense-categories": ("cash_settlement", "manage"),
    "document-templates": ("template", ""),
    "product-lines": ("product", ""),                  # master produk (MD)
    "process-stages": ("process_recipe", ""),          # tahapan dipakai resep proses
    "sample-types": ("rnd", "manage"),                 # jenis sampling R&D
    "complaint-reasons": ("sales_return", "policy"),   # kebijakan retur
    "payment-methods": ("cash", "configure"),          # PM-T1 — daftar cara bayar (kelola Kas & Bank)
}
OP_ACTION = {"create": "create", "update": "update", "override": "create", "revert": "delete"}


def write_permission(kind: str, op: str) -> Tuple[str, str]:
    """(modul, aksi) yang dituntut untuk menulis master `kind` dengan operasi `op`."""
    module, action = WRITE_PERMISSION.get(kind, ("settings", "manage"))
    return module, (action or OP_ACTION[op])


def spec(kind: str) -> MasterSpec:
    s = MASTERS.get(kind)
    if not s:
        raise HTTPException(status_code=404, detail=f"Master '{kind}' tidak dikenal")
    return s


def is_global(doc: Dict[str, Any]) -> bool:
    return doc.get("entity_id") in GLOBAL_VALUES


async def _entity_names() -> Dict[str, str]:
    rows = await db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1,
                                                "legal_name": 1}).to_list(500)
    return {r["id"]: (r.get("short_name") or r.get("legal_name") or r["id"]) for r in rows}


def _is_active(doc: Dict[str, Any], s: MasterSpec) -> bool:
    """Aktif/tidak — beberapa master memakai `active: bool`, lain `status: str`."""
    if s.active_field == "status":
        return str(doc.get("status") or "active") != "inactive"
    return doc.get(s.active_field, True) is not False


def decorate(doc: Dict[str, Any], s: MasterSpec, active_entity_id: str,
             names: Dict[str, str], view_all: bool = False) -> Dict[str, Any]:
    """Menempeli baris dengan **asal lapisan** supaya UI tidak perlu menebak."""
    out = dict(doc)
    out.pop("_id", None)
    glob = is_global(doc)
    owner = "" if glob else str(doc.get("entity_id") or "")
    out["entity_scope"] = "global" if glob else "entity"
    out["owner_entity_id"] = owner
    out["owner_label"] = names.get(owner, owner)
    if glob:
        out["source_label"] = "Global"
    elif owner == active_entity_id:
        out["source_label"] = "Badan usaha ini"
    else:
        out["source_label"] = names.get(owner, owner)
    # Baris global hanya boleh diubah dari mode "Semua Entitas" (lihat docstring modul).
    out["can_edit_here"] = bool(view_all) if glob else (owner == active_entity_id or view_all)
    out["is_active"] = _is_active(doc, s)
    return out


async def list_layered(kind: str, ctx: EntityContext, entity_id: Optional[str] = None,
                       include_inactive: bool = False) -> Dict[str, Any]:
    """Semua baris yang BERLAKU untuk satu badan usaha: global + override-nya.

    Bukan `resolve_list_scope` biasa: baris global WAJIB ikut tampil, kalau tidak
    layar akan terlihat kosong padahal nilainya sedang dipakai.
    """
    s = spec(kind)
    target = entity_id or ("" if getattr(ctx, "view_all", False) else ctx.active_entity_id)
    if target and target not in ("all", *ctx.allowed_entity_ids):
        raise HTTPException(status_code=403, detail="Tidak berwenang atas badan usaha ini")

    if target and target != "all":
        q: Dict[str, Any] = {"$or": [{"entity_id": target},
                                     {"entity_id": {"$in": list(GLOBAL_VALUES)}}]}
    else:
        # Mode gabungan: perlihatkan global + seluruh override yang boleh dilihat.
        q = {"$or": [{"entity_id": {"$in": list(GLOBAL_VALUES)}},
                     {"entity_id": {"$in": list(ctx.allowed_entity_ids)}}]}

    rows = await db[s.collection].find(q, {"_id": 0}).to_list(1000)
    names = await _entity_names()
    view_all = bool(getattr(ctx, "view_all", False))
    out = [decorate(r, s, target, names, view_all) for r in rows]
    if not include_inactive:
        out = [r for r in out if r["is_active"]]

    # Baris global yang SUDAH ditimpa ditandai supaya UI bisa meredupkannya.
    overridden = {r.get(s.key_field) for r in out if r["entity_scope"] == "entity"}
    for r in out:
        r["is_overridden"] = bool(r["entity_scope"] == "global"
                                  and r.get(s.key_field) in overridden)

    for field, direction in reversed(s.sort):
        out.sort(key=lambda r, f=field: (r.get(f) is None, r.get(f) or 0 if isinstance(r.get(f), (int, float)) else str(r.get(f) or "")),
                 reverse=direction < 0)

    return {
        "kind": s.kind, "label": s.label, "hint": s.hint, "key_field": s.key_field,
        "name_field": s.name_field, "manage": s.manage, "screen": s.screen,
        "entity_id": target, "rows": out,
        "summary": {
            "total": len(out),
            "global": sum(1 for r in out if r["entity_scope"] == "global"),
            "entity": sum(1 for r in out if r["entity_scope"] == "entity"),
            "overridden": sum(1 for r in out if r["is_overridden"]),
        },
    }


async def effective_rows(kind: str, entity_id: str = "",
                         include_inactive: bool = False) -> List[Dict[str, Any]]:
    """Baris EFEKTIF untuk satu badan usaha — **tanpa kembar**.

    Dipakai semua konsumen (dropdown syarat bayar, pemetaan akun kategori biaya,
    pemilihan template cetak). Override badan usaha menutupi baris global ber-kunci
    sama; baris global tanpa override tetap ikut.
    """
    s = spec(kind)
    ent = (entity_id or "").strip()
    if ent and ent != "all":
        q: Dict[str, Any] = {"$or": [{"entity_id": ent},
                                     {"entity_id": {"$in": list(GLOBAL_VALUES)}}]}
    else:
        q = {"entity_id": {"$in": list(GLOBAL_VALUES)}}
    rows = await db[s.collection].find(q, {"_id": 0}).to_list(1000)
    if not include_inactive:
        rows = [r for r in rows if _is_active(r, s)]

    best: Dict[Any, Dict[str, Any]] = {}
    for r in rows:
        key = r.get(s.key_field)
        cur = best.get(key)
        if cur is None or (is_global(cur) and not is_global(r)):
            best[key] = r
    out = list(best.values())
    for field, direction in reversed(s.sort):
        out.sort(key=lambda r, f=field: (r.get(f) is None, r.get(f) or 0 if isinstance(r.get(f), (int, float)) else str(r.get(f) or "")),
                 reverse=direction < 0)
    return [safe_doc(r) for r in out]


def _target_entity_for_write(ctx: EntityContext, requested: Optional[str]) -> str:
    """Badan usaha pemilik baris baru. Mode gabungan → GLOBAL (tak ada pemiliknya)."""
    req = (requested or "").strip()
    if req in ("all", *[v for v in GLOBAL_VALUES if isinstance(v, str) and v]):
        return GLOBAL_ID
    if getattr(ctx, "view_all", False):
        return GLOBAL_ID
    if req:
        if req not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=403, detail="Tidak berwenang atas badan usaha ini")
        return req
    return ctx.active_entity_id


async def _assert_key_free(s: MasterSpec, key_value: Any, entity_id: str,
                           exclude_id: str = "") -> None:
    q: Dict[str, Any] = {s.key_field: key_value}
    if entity_id == GLOBAL_ID:
        q["entity_id"] = {"$in": list(GLOBAL_VALUES)}
    else:
        q["entity_id"] = entity_id
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    if await db[s.collection].find_one(q, {"_id": 0, "id": 1}):
        where = "Global" if entity_id == GLOBAL_ID else "badan usaha ini"
        raise HTTPException(
            status_code=409,
            detail=f"{s.label}: '{key_value}' sudah ada pada lapisan {where}.")


#: PP-02: batas angka syarat pembayaran. Dulu hanya diperiksa cara lama `/payment-terms`; layar Master per PT menerima DP 999%.
BATAS_ANGKA: Dict[str, Tuple[Tuple[str, str, Optional[float]], ...]] = {
    "payment-terms": (("net_days", "Jatuh tempo (hari)", None), ("dp_percent", "DP %", 100), ("installment_count", "Jumlah angsuran", None)),
}


def _periksa_angka(kind: str, data: Dict[str, Any]) -> None:
    for kunci, sebutan, paling_besar in BATAS_ANGKA.get(kind, ()):
        nilai = data.get(kunci)
        if nilai in (None, ""):
            continue
        try:
            angka = float(nilai)
        except (TypeError, ValueError):
            angka = -1.0
        if not 0 <= angka <= (float("inf") if paling_besar is None else paling_besar) or angka == float("inf"):
            raise HTTPException(status_code=422, detail=f"{sebutan} harus angka " + (
                f"0 sampai {paling_besar}." if paling_besar is not None else "0 atau lebih."))


async def _validasi(s: MasterSpec, data: Dict[str, Any], pemilik: str, *, lama: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Pemeriksaan isian per jenis master (PM-T1: cara bayar; PP-02: akun kategori biaya, angka syarat pembayaran, status).
    Jenis lain diteruskan apa adanya. `pemilik` = PT pemilik barisnya; `lama` = baris yang diubah (kosong saat membuat)."""
    _periksa_angka(s.kind, data)
    if s.active_field == "status":
        from services import master_status
        await master_status.periksa(s.collection, data, (lama or {}).get("id", ""))
    if s.kind == "payment-methods":
        from services.payment_method_service import validasi_baris
        return validasi_baris(data, baru=lama is None)
    if s.kind == "expense-categories" and "account_code" in data:
        # PP-02 (PG-572): dulu hanya cara lama yang memeriksa akunnya, dan persediaan pun diterima. Akun yang salah baru ketahuan
        # saat pengeluaran ditolak atau pertanggungjawaban gagal dijurnal. Akun lama yang tidak diubah tetap boleh disimpan.
        kode = str(data["account_code"] or "").strip()
        if kode != str((lama or {}).get("account_code") or "").strip():
            from services.expense_vendor_service import akun_beban
            data = {**data, "account_code": await akun_beban(kode, None if pemilik in GLOBAL_VALUES else pemilik)}
    return data


async def create(kind: str, data: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    s = spec(kind)
    if not s.manage:
        raise HTTPException(status_code=400,
                            detail=f"{s.label} dikelola di layarnya sendiri.")
    target = _target_entity_for_write(ctx, data.get("entity_id"))
    payload = await _validasi(s, {k: v for k, v in data.items() if k in s.fields}, target)
    key_value = payload.get(s.key_field)
    if key_value in (None, ""):
        raise HTTPException(status_code=422, detail=f"Field '{s.key_field}' wajib diisi.")
    await _assert_key_free(s, key_value, target)
    doc = {
        "id": new_id(s.id_prefix),
        "entity_id": target,
        **payload,
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    doc.setdefault(s.active_field, "active" if s.active_field == "status" else True)
    await db[s.collection].insert_one(dict(doc))
    names = await _entity_names()
    return decorate(doc, s, ctx.active_entity_id, names,
                    bool(getattr(ctx, "view_all", False)))


async def _load(s: MasterSpec, doc_id: str) -> Dict[str, Any]:
    doc = await db[s.collection].find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail=f"{s.label} tidak ditemukan")
    return doc


def _assert_can_edit(s: MasterSpec, doc: Dict[str, Any], ctx: EntityContext) -> None:
    view_all = bool(getattr(ctx, "view_all", False))
    if is_global(doc):
        if not view_all:
            raise HTTPException(
                status_code=409,
                detail=(f"Baris ini **Global** — dipakai semua badan usaha. Mengubahnya dari "
                        f"konteks satu badan usaha akan mengubah nilai untuk semuanya. "
                        f"Tekan \u201cBuat khusus\u201d untuk membuat salinan hanya untuk badan "
                        f"usaha aktif, atau pindah ke mode \u201cSemua Entitas\u201d bila memang "
                        f"ingin mengubah nilai global."))
        return
    owner = str(doc.get("entity_id") or "")
    if owner not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas badan usaha ini")


async def _assert_deactivation_safe(s: MasterSpec, doc: Dict[str, Any],
                                   upd: Dict[str, Any]) -> None:
    """FASE T (INV-DOMAIN-06 aturan A) — jangan matikan tahap yang MASIH dipakai dokumen.

    Kenapa dijaga di API dan bukan hanya di gate: gate berjalan saat seseorang
    menjalankannya, sedangkan pemilik menonaktifkan tahap dari layar kapan saja.
    Kalau tahap yang masih dipakai 7 langkah SPK hilang dari master, papan menampilkan
    langkah **tanpa nama** dan mesin jatuh ke jalur kompatibilitas tanpa ada yang tahu.
    Penolakan di sini menyebut ANGKA pemakainya supaya pemiliknya tahu apa yang harus
    dibereskan lebih dulu — bukan sekadar "tidak boleh".
    """
    if s.kind == "payment-terms":
        return await _assert_termin_aman(doc, upd)
    if s.kind in PEMAKAI_KODE:
        return await _assert_kode_tetap(s, doc, upd)
    if s.kind != "process-stages":
        return
    turning_off = (upd.get("active") is False
                   or str(upd.get("status") or "") == "inactive")
    code = str(upd.get("code") or doc.get("code") or "").strip().lower()
    renaming = "code" in upd and str(upd["code"]).strip().lower() != str(
        doc.get("code") or "").strip().lower()
    if not (turning_off or renaming) or not code:
        return
    old_code = str(doc.get("code") or "").strip().lower()
    n = await db.makloon_orders.count_documents({"steps.stage_code": old_code})
    if not n:
        return
    action = "dinonaktifkan" if turning_off else "diganti kodenya"
    raise HTTPException(
        status_code=409,
        detail=(f"Tahapan '{old_code}' tidak bisa {action}: masih dipakai {n} SPK makloon. "
                "Kalau tahap ini benar-benar sudah tidak dipakai, pindahkan dulu SPK-nya "
                "ke tahap lain (atau selesaikan/batalkan SPK-nya), baru nonaktifkan. "
                "Menonaktifkannya sekarang membuat langkah pada SPK itu kehilangan nama "
                "di papan."))


# ── G1-F (SSOT-10) — pemakai KODE syarat pembayaran ─────────────────────────────────────────────────────────────────
#: (koleksi, field kode, saringan tambahan, sebutan). Dokumen menyimpan kode; hari, DP, dan jenis termin dicari lewat kode
#: itu, jadi kode yang berganti memutus jatuh tempo, gerbang bayar, dan PO dari pemasoknya.
PEMAKAI_TERMIN: Tuple[Tuple[str, str, Dict[str, Any], str], ...] = (
    ("sales_orders", "payment_term_code", {}, "pesanan penjualan"),
    ("purchase_orders", "payment_term_code", {}, "PO"),
    ("suppliers", "payment_term_code", {}, "pemasok"),
    ("makloons", "payment_term_code", {}, "mitra makloon"),
    ("supplier_contracts", "payment_term_code", {}, "kontrak pemasok"),
    ("customer_credit_profiles", "default_term_code", {}, "profil kredit pelanggan (termin bawaan)"),
    ("customer_credit_profiles", "allowed_term_codes", {}, "profil kredit pelanggan (termin yang diizinkan)"),
    ("credit_profile_requests", "changes.to", {"status": "diajukan"}, "pengajuan profil kredit"),
    ("payment_plans", "term_code", {}, "rencana bayar"),
)
#: G2-D — pemakai kode daftar induk lain, bentuk yang sama (koleksi, field kode, saringan tambahan, sebutan).
PEMAKAI_KODE: Dict[str, Tuple[Tuple[str, str, Dict[str, Any], str], ...]] = {
    "payment-terms": PEMAKAI_TERMIN,
    "product-lines": (
        ("products", "line_code", {}, "barang"), ("product_templates", "line_code", {}, "artikel"),
        ("sales_orders", "line_codes", {}, "pesanan penjualan"), ("purchase_orders", "line_codes", {}, "PO"),
        ("purchase_requisitions", "line_codes", {}, "permintaan pembelian"), ("rfqs", "line_codes", {}, "RFQ"),
        ("internal_requests", "line_codes", {}, "permintaan barang"), ("makloon_orders", "line_code", {}, "SPK makloon"),
        ("md_specs", "line_code", {}, "spesifikasi R&D"), ("md_samples", "line_code", {}, "sample R&D"),
        ("design_requests", "line_code", {}, "permintaan desain"), ("design_gallery", "line_code", {}, "desain"),
        ("users", "allowed_line_codes", {}, "pengguna (lini kerja)"),
        ("sample_types", "applies_to_lines", {}, "jenis sampling"), ("process_stages", "applies_to_lines", {}, "tahap proses"),
        ("complaint_reasons", "applies_to_lines", {}, "alasan keluhan")),
    "sample-types": (
        ("md_samples", "sample_types", {}, "sample R&D"), ("md_specs", "sample_type_hint", {}, "spesifikasi R&D"),
        ("special_orders", "items.request_types", {}, "pesanan khusus"),
        ("product_lines", "sample_types_default", {}, "lini produk (usulan jenis sampling)")),
    "expense-categories": (
        ("petty_expenses", "category", {}, "pengeluaran kas kecil"),
        ("cash_advance_settlements", "expense_lines.category", {}, "penyelesaian uang muka"),
        ("reimbursement_claims", "lines.category", {}, "penggantian biaya")),
    "payment-methods": (
        ("ar_receipts", "payment_method_code", {}, "kwitansi"), ("sales_orders", "payment_method_code", {}, "pesanan penjualan"),
        ("sales_orders", "payments.method", {}, "pembayaran pesanan"), ("bank_accounts", "payment_method_codes", {}, "rekening"),
        ("payment_reports", "method", {}, "laporan pembayaran"), ("ap_payment_intents", "method", {}, "pembayaran pemasok"),
        ("vendor_bills", "payments.method", {}, "pembayaran tagihan pemasok"), ("contra_bons", "payments.method", {}, "pembayaran kontrabon"),
        ("contra_bons", "schedule.method", {}, "jadwal kontrabon"), ("cash_advances", "payment_method", {}, "uang muka karyawan"),
        ("supplier_prepayments", "pembayaran.method", {}, "uang muka pemasok"),
        ("landed_cost_vouchers", "payments.method", {}, "biaya masuk"), ("interco_settlements", "method", {}, "pelunasan antar-PT"),
        ("penalties", "payments.method", {}, "pembayaran denda"), ("cash_transactions", "method", {}, "mutasi kas & bank")),
}


async def _termin_bawaan_di(code: str, hanya: Optional[str], kecuali: List[str]) -> List[str]:
    """PT ("" = semua PT) yang setelan "Termin bawaan"-nya (`finance.default_payment_term_code`) = kode ini."""
    from services.config_service import default_payment_term_code
    ids = [hanya] if hanya else ["", *[e for e in await db.business_entities.distinct("id") if e not in kecuali]]
    return [e for e in ids if (await default_payment_term_code(e)).strip().upper() == code.upper()]


async def _pemakai_kode(s: MasterSpec, doc: Dict[str, Any]) -> List[str]:
    """Kalimat "12 pesanan penjualan", … untuk dokumen yang membaca baris INI. Baris khusus PT: dokumen PT itu.
    Baris global: semua dokumen kecuali milik PT yang punya baris khusus berkode sama."""
    code = str(doc.get("code") or "").strip()
    pemilik = "" if is_global(doc) else str(doc.get("entity_id") or "")
    khusus: List[str] = [] if pemilik else [e for e in await db[s.collection].distinct(
        "entity_id", {"code": code}) if e not in GLOBAL_VALUES]
    out = []
    for koleksi, field, saring, sebutan in PEMAKAI_KODE[s.kind]:
        n = await db[koleksi].count_documents({field: code, **saring,
                                               "entity_id": ({"$in": [pemilik, *GLOBAL_VALUES]} if pemilik
                                                             else {"$nin": khusus})})
        if n:
            out.append(f"{n} {sebutan}")
    if s.kind == "payment-terms" and await _termin_bawaan_di(code, pemilik or None, khusus):
        out.append("setelan Termin bawaan")
    return out


async def _assert_kode_tetap(s: MasterSpec, doc: Dict[str, Any], upd: Dict[str, Any]) -> None:
    """Kode yang dipakai dokumen tidak boleh diganti (409 dengan jumlah pemakai; nama dan isian lain tetap boleh)."""
    code = str(doc.get("code") or "").strip()
    if not code or "code" not in upd or str(upd["code"] or "").strip() == code:
        return
    pemakai = await _pemakai_kode(s, doc)
    if pemakai:
        raise HTTPException(status_code=409, detail=(
            f"Kode {s.label} “{code}” tidak bisa diganti: masih dipakai {', '.join(pemakai)}. Ganti namanya saja, atau buat "
            "yang baru lalu nonaktifkan yang lama."))


async def _assert_termin_aman(doc: Dict[str, Any], upd: Dict[str, Any]) -> None:
    """Kode termin yang dipakai tidak boleh diganti (409 dengan jumlah pemakai; nama dan isian lain tetap boleh).
    Menonaktifkan boleh — dokumen lama tetap membaca barisnya — kecuali kode itu termin bawaan pesanan baru."""
    code = str(doc.get("code") or "").strip()
    if not code:
        return
    await _assert_kode_tetap(MASTERS["payment-terms"], doc, upd)
    if upd.get("active") is False and doc.get("active", True) is not False:
        khusus = not is_global(doc)
        lain = [] if khusus else [e for e in await db.payment_terms.distinct("entity_id", {"code": code})
                                  if e not in GLOBAL_VALUES]
        if await _termin_bawaan_di(code, str(doc.get("entity_id")) if khusus else None, lain):
            raise HTTPException(status_code=409, detail=(
                f"Termin “{code}” masih menjadi Termin bawaan pesanan baru. Pilih termin bawaan lain dulu di Pusat "
                "Pengaturan, baru nonaktifkan."))


async def patch(kind: str, doc_id: str, data: Dict[str, Any], ctx: EntityContext, *,
                dilihat: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(baris sesudah disimpan, isian yang benar-benar ditulis). `dilihat` = nilai isian itu saat layarnya dibuka (PP-02): isian yang
    sudah diganti orang lain → 409, dan yang tidak diubah penyimpannya tidak ikut mengembalikan nilai lama."""
    s = spec(kind)
    if not s.manage:
        raise HTTPException(status_code=400,
                            detail=f"{s.label} dikelola di layarnya sendiri.")
    doc = await _load(s, doc_id)
    _assert_can_edit(s, doc, ctx)
    upd = {k: v for k, v in (data or {}).items() if k in s.fields}
    if not upd:
        raise HTTPException(status_code=422, detail="Tidak ada field yang bisa diubah.")
    upd = await simpan_usang.periksa(doc, upd, dilihat, uang=("net_days", "dp_percent", "installment_count", "account_code"),
                                     nol_bermakna=("net_days",))   # tempo 0 hari = tunai, kosong = belum diatur
    if not upd:   # yang dikirim tidak diubah penyimpannya
        return await _tampil(s, doc, ctx), {}
    upd = await _validasi(s, upd, doc.get("entity_id") or GLOBAL_ID, lama=doc)
    if s.key_field in upd and upd[s.key_field] != doc.get(s.key_field):
        await _assert_key_free(s, upd[s.key_field],
                               doc.get("entity_id") or GLOBAL_ID, exclude_id=doc_id)
    await _assert_deactivation_safe(s, doc, upd)
    baru = await simpan_usang.tulis_isian(s.collection, doc, {**upd, "updated_at": now_iso()})
    return await _tampil(s, baru, ctx), upd


async def _tampil(s: MasterSpec, doc: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    return decorate(doc, s, ctx.active_entity_id, await _entity_names(), bool(getattr(ctx, "view_all", False)))


async def override(kind: str, doc_id: str, ctx: EntityContext) -> Dict[str, Any]:
    """Salin baris GLOBAL menjadi baris khusus badan usaha aktif."""
    s = spec(kind)
    if not s.manage:
        raise HTTPException(status_code=400,
                            detail=f"{s.label} dikelola di layarnya sendiri.")
    target = assert_write_entity(ctx, f"membuat {s.label} khusus badan usaha")
    doc = await _load(s, doc_id)
    if not is_global(doc):
        raise HTTPException(status_code=409,
                            detail="Baris ini sudah khusus badan usaha — tidak perlu ditimpa lagi.")
    await _assert_key_free(s, doc.get(s.key_field), target)
    clone = {k: v for k, v in doc.items() if k not in ("id", "entity_id", "created_at",
                                                       "updated_at", "_id")}
    new_doc = {
        "id": new_id(s.id_prefix), "entity_id": target, **clone,
        "overrides_id": doc_id,
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db[s.collection].insert_one(dict(new_doc))
    names = await _entity_names()
    return decorate(new_doc, s, target, names, False)


async def revert(kind: str, doc_id: str, ctx: EntityContext) -> Dict[str, Any]:
    """Lepas override badan usaha → nilai kembali mengikuti baris GLOBAL."""
    s = spec(kind)
    if not s.manage:
        raise HTTPException(status_code=400,
                            detail=f"{s.label} dikelola di layarnya sendiri.")
    doc = await _load(s, doc_id)
    if is_global(doc):
        raise HTTPException(
            status_code=409,
            detail=("Baris Global tidak bisa \u201cdikembalikan ke global\u201d. "
                    "Nonaktifkan saja bila tidak dipakai lagi."))
    owner = str(doc.get("entity_id") or "")
    if owner not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas badan usaha ini")
    if s.kind in PEMAKAI_KODE and not await db[s.collection].find_one(
            {"code": doc.get("code"), "entity_id": {"$in": list(GLOBAL_VALUES)}}, {"_id": 0, "id": 1}):
        pemakai = await _pemakai_kode(s, doc)   # G1-F (SSOT-10) — tidak ada baris global yang menggantikan
        if pemakai:
            raise HTTPException(status_code=409, detail=(
                f"{s.label} “{doc.get('code')}” hanya ada di badan usaha ini dan masih dipakai {', '.join(pemakai)}. "
                "Nonaktifkan saja supaya dokumen lama tetap terbaca."))
    await db[s.collection].delete_one({"id": doc_id})
    fallback = await db[s.collection].find_one(
        {s.key_field: doc.get(s.key_field), "entity_id": {"$in": list(GLOBAL_VALUES)}},
        {"_id": 0})
    return {
        "removed_id": doc_id,
        "key": doc.get(s.key_field),
        "fell_back_to_global": bool(fallback),
        "snapshot": safe_doc(doc),
    }


async def resolve_row(kind: str, key_value: Any, entity_id: str = "",
                      include_inactive: bool = False) -> Optional[Dict[str, Any]]:
    """SATU baris efektif untuk satu kunci — override badan usaha MENANG atas global.

    Dipakai konsumen yang mencari satu nilai (mis. `net_days` untuk kode syarat bayar
    `NET30`, atau template `surat_jalan`). Dulu mereka memanggil
    `find_one({"code": code})` sehingga hasilnya **acak** begitu ada dua lapisan:
    Mongo mengembalikan baris mana pun yang lebih dulu ditemukan.
    """
    s = spec(kind)
    ent = (entity_id or "").strip()

    async def baca(saring: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if s.collection in baca_sekali.INDUK:   # G5-D — termin yang sama dibaca sekali selama satu checkout
            return await baca_sekali.satu(s.collection, saring)
        return await db[s.collection].find_one(saring, {"_id": 0})
    if ent and ent not in GLOBAL_VALUES:
        doc = await baca({s.key_field: key_value, "entity_id": ent})
        if doc and (include_inactive or _is_active(doc, s)):
            return safe_doc(doc)
    doc = await baca({s.key_field: key_value, "entity_id": {"$in": list(GLOBAL_VALUES)}})
    if doc and (include_inactive or _is_active(doc, s)):
        return safe_doc(doc)
    # Cadangan terakhir: baris tanpa lapisan yang jelas (data belum termigrasi).
    doc = await baca({s.key_field: key_value})
    if doc and (include_inactive or _is_active(doc, s)):
        return safe_doc(doc)
    return None


def hari_termin_dari(term: Optional[Dict[str, Any]]) -> Optional[int]:
    """`net_days` baris termin untuk dipotret pesanan; None = baris tanpa hari (pembaca memakai aturan `report_basis`)."""
    try:
        return max(0, int(term["net_days"])) if term and term.get("net_days") not in (None, "") else None
    except (TypeError, ValueError):
        return None


async def effective_map(kind: str, entity_id: str = "") -> Dict[Any, Dict[str, Any]]:
    """Peta `kunci → baris efektif` untuk satu badan usaha (mis. code → syarat bayar)."""
    s = spec(kind)
    rows = await effective_rows(kind, entity_id)
    return {r.get(s.key_field): r for r in rows if r.get(s.key_field) is not None}


async def groups_summary(ctx: EntityContext) -> List[Dict[str, Any]]:
    """Ringkasan tiap kelompok master untuk kartu di layar."""
    names = await _entity_names()
    target = "" if getattr(ctx, "view_all", False) else ctx.active_entity_id
    out: List[Dict[str, Any]] = []
    for s in MASTERS.values():
        rows = await db[s.collection].find(
            {"$or": [{"entity_id": {"$in": list(GLOBAL_VALUES)}},
                     {"entity_id": target or {"$in": list(ctx.allowed_entity_ids)}}]},
            {"_id": 0}).to_list(1000)
        rows = [r for r in rows if _is_active(r, s)]
        out.append({
            "kind": s.kind, "label": s.label, "hint": s.hint,
            "manage": s.manage, "screen": s.screen,
            "total": len(rows),
            "global": sum(1 for r in rows if is_global(r)),
            "entity": sum(1 for r in rows if not is_global(r)),
        })
    return out
