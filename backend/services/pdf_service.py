"""
pdf_service.py — Orkestrasi render dokumen: template config + branding entitas +
resolver context + (opsional) blok e-sign → HTML → PDF.

KP-T6 (KP-18, KP-19, KP-34) — identitas kop (nama, alamat, NPWP, kontak, slogan, situs) dari **Profil PT**
(`business_entities`); `document_branding` hanya menyimpan gambar & tanda tangan (teks lama tetap dibaca sampai PT itu
diselesaikan lewat `resolve_identity`). Konfigurasi template punya lapisan PT (`pdf_templates.entity_id`) khusus untuk
naskah, tempat, tanda tangan, dan tanda air (`PT_LAYER_KEYS`). Token `{{rekening_bank}}` diisi penyedia yang bisa diganti
(`register_token_provider`).
"""
from __future__ import annotations
import base64
import copy
import hashlib
import io
import json
from db import db
from services import cetak_pdf
from services.pdf_engine import render_html
from services.pdf_resolvers import DOC_REGISTRY, DOKUMEN_PELANGGAN, samarkan_kode_pelanggan

# ─── Default template config per dokumen ─────────────────────────────────────
# Sesi #086 — konfigurasi BERLAPIS (pola sipro `doc_layout`): bawaan kode → `__default__`
# (gaya seluruh dokumen) → override per jenis dokumen yang hanya menyimpan PERBEDAAN.
DEFAULT_CODE = "__default__"
DEFAULT_TEMPLATE_CFG = {
    "paper_size": "A4", "orientation": "portrait",
    "margin_top": 16, "margin_right": 14, "margin_bottom": 16, "margin_left": 14,
    "font_family": "'DejaVu Sans'", "font_size": 10,
    "color_primary": "#0058CC", "color_accent": "#1a1a1a",
    "show_logo": True, "show_terbilang": True,
    "watermark_text": "", "watermark_opacity": 6,          # 1..40 (%)
    "footer_text": "", "show_page_numbers": True,
    "title_override": "",
    "custom_fields": [],       # [{label, value}]
    "signature_slots": [],     # override doc.signatures bila diisi [{label, role, name, show_stamp}]
    "hidden_fields": [],       # label meta yang disembunyikan
    # Kop: dirakit sistem | gambar kop desainer | kosong (kertas berkop cetakan)
    "header_mode": "system",   # system | image | none
    "footer_mode": "text",     # text | image | none
    # Naskah pembuka/penutup dengan placeholder {{token}} (divalidasi saat simpan)
    "intro_text": "", "closing_note": "",
    "show_place_date": False, "place": "",
    "show_materai": False, "materai_note": "Bermeterai cukup",
    "show_generated_note": False,
    # Bagian dokumen yang boleh dimatikan (angka tetap milik mesin — hanya tampil/sembunyi)
    "sections": {"parties": True, "meta": True, "items": True, "totals": True,
                 "notes": True, "signatures": True, "refs": True,
                 # PM-T2 — kotak "Instruksi Pembayaran" (rekening tujuan + kode bayar) di bawah total
                 "payment_instruction": True},
    # Gaya tabel rincian
    "table": {"grid": "full", "show_header": True, "header_fill": True, "zebra": False,
              "total_highlight": True, "font_size": 9, "grid_color": "#bbbbbb"},
}
NESTED_KEYS = ("sections", "table")

# Placeholder yang SAH di naskah — diturunkan dari konteks dokumen yang benar-benar terisi.
PLACEHOLDERS = {
    "nomor": "Nomor dokumen", "tanggal": "Tanggal dokumen", "judul": "Judul dokumen",
    "status": "Status dokumen", "perusahaan": "Nama perusahaan penerbit",
    "alamat_perusahaan": "Alamat perusahaan", "npwp_perusahaan": "NPWP perusahaan",
    "pihak": "Nama pihak tujuan (pelanggan/supplier)", "alamat_pihak": "Alamat pihak tujuan",
    "grand_total": "Nilai total dokumen", "terbilang": "Total dalam huruf",
    "jumlah_baris": "Jumlah baris rincian", "hari_ini": "Tanggal cetak (WIB)",
    # KP-T6 (KP-34) — nilainya dari penyedia token (`register_token_provider`), bukan dari konteks dokumen.
    "rekening_bank": "Rekening bank pembayaran PT",
}
#: KP-T6 — keterangan token di layar naskah (dikirim bersama daftar token).
PLACEHOLDER_NOTES = {
    "rekening_bank": ("Rekening tujuan pesanan; bila pesanan belum punya, rekening bawaan penerimaan transfer PT. "
                      "Kosong bila keduanya tidak ada."),
}

# KP-T6 (KP-19) — lapisan PT hanya boleh memuat naskah, tempat-tanggal, tanda tangan, dan tanda air. Tata letak (kertas,
# margin, huruf, warna, kolom) tetap satu untuk semua PT.
PT_LAYER_KEYS = ("intro_text", "closing_note", "footer_text", "show_place_date", "place",
                 "signature_slots", "watermark_text", "watermark_opacity")
GROUP_SCOPE = "all"
_GROUP_VALUES = [GROUP_SCOPE, "", None]   # baris lama tanpa `entity_id` = lapisan grup (sampai dimigrasi)
#: Label isian template untuk pesan galat (L1 — tanpa nama field).
TEMPLATE_KEY_LABELS = {
    "paper_size": "Ukuran kertas", "orientation": "Orientasi", "margin_top": "Margin atas",
    "margin_right": "Margin kanan", "margin_bottom": "Margin bawah", "margin_left": "Margin kiri",
    "font_family": "Huruf", "font_size": "Ukuran huruf", "color_primary": "Warna utama",
    "color_accent": "Warna aksen", "show_logo": "Tampilkan logo", "show_terbilang": "Tampilkan terbilang",
    "watermark_text": "Tanda air", "watermark_opacity": "Ketebalan tanda air", "footer_text": "Teks footer",
    "show_page_numbers": "Nomor halaman", "title_override": "Judul dokumen", "custom_fields": "Field tambahan",
    "signature_slots": "Slot tanda tangan", "hidden_fields": "Baris info yang disembunyikan",
    "header_mode": "Mode kop surat", "footer_mode": "Mode footer", "intro_text": "Teks pembuka",
    "closing_note": "Teks penutup", "show_place_date": "Tempat & tanggal sebelum tanda tangan", "place": "Tempat",
    "show_materai": "Catatan meterai", "materai_note": "Teks meterai",
    "show_generated_note": "Catatan dihasilkan sistem", "sections": "Bagian dokumen", "table": "Gaya tabel",
}
_TOKEN_RE = None


def _token_re():
    global _TOKEN_RE
    if _TOKEN_RE is None:
        import re
        _TOKEN_RE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
    return _TOKEN_RE


def template_type(doc_type: str) -> str:
    """ADAPTASI P1b (K-75 "bukan templat baru") — jenis cetak yang MEMINJAM templat jenis lain (`DOC_REGISTRY[jenis]
    ["template_of"]`, mis. Surat Jalan Barang Keluar Manual → `shipment`): naskah, kop, tanda tangan, tampil/sembunyi, dan
    token jenisnya dibaca dari jenis itu. Jenis peminjam tidak tampil dan tidak bisa disimpan sendiri di Desainer PDF.
    Jenis lain → dirinya sendiri."""
    return (DOC_REGISTRY.get(doc_type or "") or {}).get("template_of") or doc_type


def not_printable_reason(doc_type: str, source: dict | None) -> str:
    """Kalimat penolakan cetak dari kait registri `printable` (mis. BKL hanya `posted`); "" = boleh dicetak."""
    hook = (DOC_REGISTRY.get(doc_type or "") or {}).get("printable")
    return (hook(source) or "") if hook and source else ""


def jenis_tokens(doc_type: str) -> dict:
    """G3-D (N3 §3.5 butir 3) — token milik SATU jenis dokumen: `{nama: {"label", "meta"}}` dari baris registri. Nilainya diambil dari
    baris info (`meta`) dokumen yang sama dengan yang tercetak. Jenis tanpa token / `__default__` / kosong → {}. Jenis peminjam
    templat (`template_type`) memakai token jenis pemilik templatnya; token bernama sama di baris registri peminjam
    menimpa SUMBER nilainya (mis. `{{no_pesanan}}` di Surat Jalan BKL = nomor BKL)."""
    milik = template_type(doc_type)
    dasar = dict((DOC_REGISTRY.get(milik) or {}).get("tokens") or {}) if milik != doc_type else {}
    return {**dasar, **((DOC_REGISTRY.get(doc_type or "") or {}).get("tokens") or {})}


def _jalur(doc: dict, jalur: str):
    """Nilai field bersarang `a.b` dokumen tercetak ("" bila tidak ada)."""
    cur = doc
    for k in jalur.split("."):
        cur = cur.get(k) if isinstance(cur, dict) else None
    return cur


def unknown_tokens(text: str, doc_type: str = "") -> list:
    """Token di `text` yang tidak sah: bukan generik (`PLACEHOLDERS`) dan bukan milik `doc_type` (G3-D)."""
    sah = set(PLACEHOLDERS) | set(jenis_tokens(doc_type))
    return sorted({t for t in _token_re().findall(text or "") if t not in sah})


def render_text(text: str, doc: dict, branding: dict, extra: dict | None = None) -> str:
    """Isi {{token}} dari konteks dokumen (+ `extra` dari penyedia token). Token tak dikenal dibiarkan apa adanya."""
    if not text:
        return ""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    party = doc.get("party_to") or {}
    total = ""
    for t in doc.get("totals") or []:
        if t.get("strong"):
            total = t.get("value") or ""
    vals = {
        "nomor": doc.get("number") or "", "tanggal": doc.get("date") or "",
        "judul": doc.get("title") or "", "status": doc.get("status") or "",
        "perusahaan": branding.get("company_name") or "",
        "alamat_perusahaan": branding.get("address") or "",
        "npwp_perusahaan": branding.get("npwp") or "",
        "pihak": party.get("name") or "", "alamat_pihak": party.get("address") or "",
        "grand_total": total, "terbilang": doc.get("terbilang") or "",
        "jumlah_baris": str(len(doc.get("items") or [])),
        "hari_ini": datetime.now(ZoneInfo("Asia/Jakarta")).strftime("%d %b %Y"),
    }
    vals.update(extra or {})
    return _token_re().sub(lambda m: str(vals.get(m.group(1), m.group(0))), text)


def _clean_cfg(config: dict) -> dict:
    """Ambil hanya kunci yang dikenal; kelompok bersarang digabung per kunci."""
    out = {}
    for k, v in (config or {}).items():
        if k not in DEFAULT_TEMPLATE_CFG:
            continue
        if k in NESTED_KEYS and isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in v.items() if kk in DEFAULT_TEMPLATE_CFG[k]}
        else:
            out[k] = v
    return out


def merge_cfg(base: dict, over: dict) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
           for k, v in base.items()}
    for k, v in (over or {}).items():
        if k in NESTED_KEYS and isinstance(v, dict):
            out[k] = {**out.get(k, {}), **v}
        else:
            out[k] = v
    return out


def diff_cfg(effective_default: dict, full: dict) -> dict:
    """Simpan hanya yang BERBEDA dari bawaan efektif (pola override sipro)."""
    out = {}
    for k, v in full.items():
        base = effective_default.get(k)
        if k in NESTED_KEYS and isinstance(v, dict):
            d = {kk: vv for kk, vv in v.items() if (base or {}).get(kk) != vv}
            if d:
                out[k] = d
        elif v != base:
            out[k] = v
    return out


def qr_data_url(payload: str) -> str:
    import qrcode
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ─── Lapisan template: bawaan kode → `__default__` grup → jenis grup → `__default__` PT → jenis PT ──────────────────
def _is_group(entity_id: str | None) -> bool:
    return entity_id in (None, "", GROUP_SCOPE)


def _layer_filter(doc_type: str, entity_id: str | None = None) -> dict:
    """Saringan satu baris lapisan. Grup = `entity_id` "all" atau baris lama tanpa `entity_id` (KP-T6)."""
    if _is_group(entity_id):
        return {"doc_type": doc_type, "entity_id": {"$in": list(_GROUP_VALUES)}}
    return {"doc_type": doc_type, "entity_id": entity_id}


async def _layer_row(doc_type: str, entity_id: str | None = None, projection: dict | None = None) -> dict:
    return await db.pdf_templates.find_one(_layer_filter(doc_type, entity_id), projection or {"_id": 0}) or {}


def _pt_only(config: dict) -> dict:
    """Lapisan PT hanya membawa `PT_LAYER_KEYS` (kunci lain di baris PT diabaikan saat dibaca)."""
    return {k: v for k, v in _clean_cfg(config).items() if k in PT_LAYER_KEYS}


async def _default_effective() -> dict:
    row = await _layer_row(DEFAULT_CODE)
    cfg = merge_cfg(DEFAULT_TEMPLATE_CFG, {})
    if row and isinstance(row.get("config"), dict):
        cfg = merge_cfg(cfg, _clean_cfg(row["config"]))
    return cfg


async def _group_cfg(doc_type: str) -> dict:
    """Hasil lapisan grup saja (tanpa PT): bawaan kode → `__default__` → jenis dokumen (pemilik templat, `template_type`)."""
    doc_type = template_type(doc_type)
    cfg = await _default_effective()
    if doc_type != DEFAULT_CODE:
        row = await _layer_row(doc_type)
        if row and isinstance(row.get("config"), dict):
            cfg = merge_cfg(cfg, _clean_cfg(row["config"]))
    return cfg


async def _pt_base(doc_type: str, entity_id: str) -> dict:
    """Konfigurasi di BAWAH lapisan PT `doc_type` — pembanding saat menyimpan lapisan itu."""
    if doc_type == DEFAULT_CODE:
        return await _default_effective()
    cfg = await _group_cfg(doc_type)
    row = await _layer_row(DEFAULT_CODE, entity_id)
    if isinstance(row.get("config"), dict):
        cfg = merge_cfg(cfg, _pt_only(row["config"]))
    return cfg


async def get_template_cfg(doc_type: str, entity_id: str | None = None) -> dict:
    """Konfigurasi EFEKTIF. Tanpa `entity_id` = hasil grup (perilaku sebelum KP-T6).

    KP-T6 (`ASUMSI` spesifikasi) — `__default__` PT di atas jenis dokumen grup: PT yang menetapkan kota sekali untuk
    semua dokumennya tidak tertimpa aturan grup per jenis dokumen. Jenis peminjam templat → templat pemiliknya."""
    doc_type = template_type(doc_type)
    return await _with_pt_layers(await _group_cfg(doc_type), doc_type, entity_id)


def _pt_layer_types(doc_type: str) -> tuple:
    return (DEFAULT_CODE,) if doc_type == DEFAULT_CODE else (DEFAULT_CODE, doc_type)


async def _with_pt_layers(cfg: dict, doc_type: str, entity_id: str | None) -> dict:
    """Terapkan lapisan `__default__` PT lalu jenis dokumen PT di atas `cfg` (tanpa PT: `cfg` apa adanya)."""
    if _is_group(entity_id):
        return cfg
    for dt in _pt_layer_types(template_type(doc_type)):
        row = await _layer_row(dt, entity_id)
        if isinstance(row.get("config"), dict):
            cfg = merge_cfg(cfg, _pt_only(row["config"]))
    return cfg


async def pt_override_keys(doc_type: str, entity_id: str) -> list:
    """Kunci yang ditimpa PT untuk jenis dokumen ini (lapisan `__default__` PT + jenis PT)."""
    keys: set = set()
    for dt in _pt_layer_types(template_type(doc_type)):
        row = await _layer_row(dt, entity_id, {"_id": 0, "config": 1})
        keys |= set(_pt_only(row.get("config") or {}))
    return sorted(keys)


async def template_meta(doc_type: str, entity_id: str | None = None) -> dict:
    row = await _layer_row(template_type(doc_type), entity_id)
    return {"customized": bool(row), "version": row.get("version") or 0,
            "updated_at": row.get("updated_at") or "", "updated_by": row.get("updated_by") or "",
            "override_keys": sorted((row.get("config") or {}).keys())}


def _assert_known_tokens(clean: dict, doc_type: str = "") -> None:
    for t in ("intro_text", "closing_note"):
        bad = unknown_tokens(clean.get(t, ""), doc_type)
        if bad:
            sah = list(PLACEHOLDERS) + list(jenis_tokens(doc_type))
            raise ValueError(f"Placeholder tidak dikenal di naskah: {', '.join('{{' + b + '}}' for b in bad)}. "
                             f"Yang sah: {', '.join('{{' + k + '}}' for k in sah)}")


async def save_template_cfg(doc_type: str, config: dict, actor: str = "", entity_id: str | None = GROUP_SCOPE) -> dict:
    """`__default__` grup menyimpan konfigurasi penuh; jenis dokumen hanya menyimpan PERBEDAAN terhadap bawaan efektif,
    sehingga mengganti warna di `__default__` ikut mengubah semua dokumen yang tidak menimpanya (pola sipro).

    KP-T6 — `entity_id` PT: hanya `PT_LAYER_KEYS`, disimpan bila berbeda dari lapisan di bawahnya (`_pt_base`). Kunci
    lain yang dikirim dengan nilai SAMA dengan aturan semua PT dibuang diam-diam (layar mengirim konfigurasi penuh);
    yang nilainya BERBEDA → `ValueError` "Bagian ini hanya bisa diatur untuk semua PT: …"."""
    from core_utils import now_iso
    assert_own_template(doc_type)
    clean = _clean_cfg(config)
    _assert_known_tokens(clean, doc_type)
    group = _is_group(entity_id)
    if group and doc_type == DEFAULT_CODE:
        stored = merge_cfg(DEFAULT_TEMPLATE_CFG, clean)
    elif group:
        base = await _default_effective()
        stored = diff_cfg(base, merge_cfg(base, clean))
    else:
        base = await _pt_base(doc_type, entity_id)
        outside = [k for k, v in clean.items() if k not in PT_LAYER_KEYS and diff_cfg(base, {k: v})]
        if outside:
            raise ValueError("Bagian ini hanya bisa diatur untuk semua PT: "
                             f"{', '.join(TEMPLATE_KEY_LABELS.get(k, k) for k in outside)}.")
        stored = diff_cfg(base, {k: v for k, v in clean.items() if k in PT_LAYER_KEYS})
    scope = GROUP_SCOPE if group else entity_id
    cur = await _layer_row(doc_type, scope, {"_id": 0, "version": 1})
    await db.pdf_templates.update_one(
        _layer_filter(doc_type, scope),
        {"$set": {"doc_type": doc_type, "entity_id": scope, "config": stored, "updated_by": actor,
                  "updated_at": now_iso(), "version": int(cur.get("version") or 0) + 1}},
        upsert=True,
    )
    return await get_template_cfg(doc_type, None if group else scope)


def assert_own_template(doc_type: str) -> None:
    """Jenis peminjam templat tidak punya lapisan sendiri → `ValueError` (400 di layar) yang menunjuk templat pemiliknya."""
    milik = template_type(doc_type)
    if milik != doc_type:
        raise ValueError(f"{(DOC_REGISTRY.get(doc_type) or {}).get('label') or doc_type} memakai templat "
                         f"{(DOC_REGISTRY.get(milik) or {}).get('label') or milik} — ubah templat itu.")


async def reset_template_cfg(doc_type: str, entity_id: str | None = GROUP_SCOPE) -> dict:
    """Buang lapisan itu saja (grup ATAU satu PT); dokumen yang sudah terbit tidak berubah."""
    assert_own_template(doc_type)
    await db.pdf_templates.delete_many(_layer_filter(doc_type, entity_id))
    return await get_template_cfg(doc_type, None if _is_group(entity_id) else entity_id)


async def list_templates() -> list:
    rows = {r["doc_type"]: r for r in await db.pdf_templates.find(
        {"entity_id": {"$in": list(_GROUP_VALUES)}},
        {"_id": 0, "doc_type": 1, "version": 1, "updated_at": 1, "updated_by": 1}).to_list(500)}
    out = [{"doc_type": DEFAULT_CODE, "label": "Bawaan seluruh dokumen (gaya & kop)",
            "module": "__default__", "customized": DEFAULT_CODE in rows,
            **{k: (rows.get(DEFAULT_CODE) or {}).get(k) for k in ("version", "updated_at", "updated_by")}}]
    for k, v in DOC_REGISTRY.items():
        if template_type(k) != k:   # peminjam templat (mis. SJ Barang Keluar Manual → Surat Jalan): bukan templat sendiri
            continue
        r = rows.get(k) or {}
        out.append({"doc_type": k, "label": v["label"], "module": v["module"],
                    "esignable": v.get("esignable", False), "customized": k in rows,
                    "version": r.get("version"), "updated_at": r.get("updated_at"),
                    "updated_by": r.get("updated_by")})
    return out


def placeholder_list(doc_type: str = "") -> list:
    """Token yang boleh dipakai naskah. Tanpa `doc_type` (atau `__default__`) = generik saja; dengan jenis = generik + token
    jenis itu (`scope: "jenis"`, G3-D)."""
    out = [{"token": k, "label": v, "scope": "umum", **({"note": PLACEHOLDER_NOTES[k]} if k in PLACEHOLDER_NOTES else {})}
           for k, v in PLACEHOLDERS.items()]
    out += [{"token": k, "label": v["label"], "scope": "jenis", "note": f"Diambil dari baris info \"{v['meta']}\" dokumen ini."}
            for k, v in jenis_tokens(doc_type).items()]
    return out


# ─── KP-T6 (KP-34) — penyedia token yang bisa diganti (PM-T2 mengganti `rekening_bank`) ──────────────────────────────
_TOKEN_PROVIDERS: dict = {}


def register_token_provider(name: str, fn) -> None:
    """`fn(entity_id, doc) -> str` (async). Hanya untuk token yang terdaftar di `PLACEHOLDERS`."""
    if name not in PLACEHOLDERS:
        raise ValueError(f"Token '{name}' tidak terdaftar di PLACEHOLDERS")
    _TOKEN_PROVIDERS[name] = fn


async def rekening_bank_text(entity_id: str | None, doc: dict) -> str:
    """PM-T2 — potret rekening tujuan pesanan (`doc._receiving_account`, dari resolver pesanan/faktur), lalu rekening
    bawaan penerimaan `transfer` PT (PM-T1; rekening bank aktif satu-satunya PT otomatis menjadi bawaan). Menggantikan
    penyedia KP-T6 "tepat satu rekening bank aktif"."""
    from services import payment_code_service as pcs
    return await pcs.rekening_bank_token(entity_id, doc)


register_token_provider("rekening_bank", rekening_bank_text)


async def token_values(cfg: dict, entity_id: str | None, doc: dict, doc_type: str = "") -> dict:
    """Nilai token dari penyedia + token per jenis (G3-D: dari baris info `meta` dokumen; baris tidak ada → kosong) — hanya
    token yang dipakai naskah konfigurasi ini."""
    used = set(_token_re().findall(f"{cfg.get('intro_text') or ''}\n{cfg.get('closing_note') or ''}"))
    out = {name: str(await fn(entity_id, doc) or "") for name, fn in _TOKEN_PROVIDERS.items() if name in used}
    meta = {m.get("label"): m.get("value") for m in (doc.get("meta") or []) if m.get("label")}
    for name, spec in jenis_tokens(doc_type).items():
        if name in used:
            out[name] = str((_jalur(doc, spec["doc"]) if spec.get("doc") else meta.get(spec["meta"])) or "")
    return out


# ─── KP-T6 (KP-18) — identitas kop: satu sumber = Profil PT ────────────────────────────────────────────────────────
#: (kunci kop, label) — urutan tampil di tabel selisih layar.
IDENTITY_FIELDS = (("company_name", "Nama di kop"), ("address", "Alamat"), ("npwp", "NPWP"), ("phone", "Telepon"),
                   ("email", "Email"), ("tagline", "Slogan"), ("website", "Situs web"))
LEGACY_TEXT_KEYS = tuple(k for k, _ in IDENTITY_FIELDS)
BRANDING_IMAGE_KEYS = ("logo_b64", "header_image_b64", "footer_image_b64", "stamp_b64", "signatures")
TEXT_FIELDS_MESSAGE = "Nama, alamat, NPWP, dan kontak diubah di Profil PT."
IDENTITY_ACTIONS = ("pakai_profil", "salin_ke_profil")
IDENTITY_RESOLVED_MESSAGE = "Identitas kop PT ini sudah diselesaikan."


class IdentityConflict(Exception):
    """409 — identitas kop PT sudah diselesaikan sebelumnya."""


def _txt(v) -> str:
    return str(v or "").strip()


def _profile_address(ent: dict) -> str:
    return ", ".join(x for x in (_txt(ent.get("address")), _txt(ent.get("city"))) if x)


def profile_identity(ent: dict) -> dict:
    """Identitas kop dari Profil PT (`print_name` → nama legal)."""
    return {"company_name": _txt(ent.get("print_name")) or _txt(ent.get("legal_name")) or _txt(ent.get("short_name"))
            or "Perusahaan",
            "address": _profile_address(ent), "npwp": _txt(ent.get("npwp")), "phone": _txt(ent.get("phone")),
            "email": _txt(ent.get("email")), "tagline": _txt(ent.get("tagline")), "website": _txt(ent.get("website"))}


def legacy_identity(row: dict, ent: dict) -> dict:
    """Rumus kop sebelum KP-T6 (teks `document_branding` menang) — dipakai sampai PT diselesaikan."""
    return {"company_name": _txt(row.get("company_name")) or _txt(ent.get("legal_name")) or _txt(ent.get("short_name"))
            or "Perusahaan",
            "address": _txt(row.get("address")) or _profile_address(ent),
            "npwp": _txt(row.get("npwp")) or _txt(ent.get("npwp")), "phone": _txt(row.get("phone")),
            "email": _txt(row.get("email")) or _txt(ent.get("email")), "tagline": _txt(row.get("tagline")),
            "website": _txt(row.get("website"))}


def has_legacy_text(row: dict) -> bool:
    return any(_txt((row or {}).get(k)) for k in LEGACY_TEXT_KEYS)


async def get_branding(entity_id: str | None) -> dict:
    ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0}) if entity_id else None
    ent = ent or {}
    row = await db.document_branding.find_one({"entity_id": entity_id}, {"_id": 0}) if entity_id else None
    row = row or {}
    logo_src = ""
    if row.get("logo_b64"):
        logo_src = f"data:image/png;base64,{row['logo_b64']}" if not str(row["logo_b64"]).startswith("data:") else row["logo_b64"]
    elif ent.get("logo_url"):
        logo_src = ent["logo_url"]

    def _img(key):
        v = row.get(key) or ""
        return v if (not v or str(v).startswith("data:")) else f"data:image/png;base64,{v}"
    profile = profile_identity(ent)
    legacy_mode = bool(row) and not row.get("identity_resolved_at") and has_legacy_text(row)
    ident = legacy_identity(row, ent) if legacy_mode else profile
    conflicts = [{"field": k, "label": lbl, "print_value": ident[k], "profile_value": profile[k]}
                 for k, lbl in IDENTITY_FIELDS if legacy_mode and ident[k] != profile[k]]
    return {
        "entity_id": entity_id,
        **ident,
        "address": ident["address"] or "-",
        "logo_src": logo_src,
        "header_image_src": _img("header_image_b64"),   # kop gambar buatan desainer
        "footer_image_src": _img("footer_image_b64"),
        "stamp_src": _img("stamp_b64"),                 # cap perusahaan
        "signatures": row.get("signatures") or [],   # [{label, role, name, signature_b64}]
        # KP-T6 — dari mana identitas kop dibaca + selisih teks lama ↔ Profil PT (kosong bila sudah memakai Profil PT)
        "identity_source": "teks_lama" if legacy_mode else "profil",
        "identity_conflicts": conflicts,
        "identity_resolved_at": row.get("identity_resolved_at") or "",
        "identity_resolved_by": row.get("identity_resolved_by") or "",
    }


async def save_branding(entity_id: str, data: dict, actor: str = "") -> dict:
    """KP-T6 — hanya gambar & tanda tangan. Teks identitas (field lama) → `ValueError` (400 di router)."""
    from core_utils import now_iso
    if any(k in data and data.get(k) is not None for k in LEGACY_TEXT_KEYS):
        raise ValueError(TEXT_FIELDS_MESSAGE)
    allowed = {k: data.get(k) for k in BRANDING_IMAGE_KEYS if k in data}
    await db.document_branding.update_one(
        {"entity_id": entity_id},
        {"$set": {"entity_id": entity_id, **allowed, "updated_by": actor, "updated_at": now_iso()}},
        upsert=True,
    )
    return await get_branding(entity_id)


def legacy_to_profile(row: dict, ent: dict) -> dict:
    """Isian Profil PT dari teks kop lama yang TERISI ("Salin teks kop ke Profil PT").

    - nama di kop → `print_name` (kosong bila sama dengan nama legal);
    - alamat → `address`; akhiran ", {kota PT}" dibuang karena kop mencetak alamat + kota;
    - NPWP, telepon, email, slogan, situs → isian bernama sama. Teks lama yang kosong tidak menghapus Profil PT."""
    out: dict = {}
    name = _txt(row.get("company_name"))
    if name:
        out["print_name"] = "" if name == _txt(ent.get("legal_name")) else name
    addr = _txt(row.get("address"))
    if addr:
        city = _txt(ent.get("city"))
        if city and addr.lower().endswith(f", {city}".lower()):
            addr = addr[: -len(f", {city}")].rstrip(" ,")
        out["address"] = addr
    for k in ("npwp", "phone", "email", "tagline", "website"):
        if _txt(row.get(k)):
            out[k] = _txt(row.get(k))
    return out


async def resolve_identity(entity_id: str, action: str, reason: str, actor: dict) -> dict:
    """KP-T6 — selesaikan identitas kop PT: `pakai_profil` (tandai selesai) atau `salin_ke_profil` (teks lama → Profil
    PT lewat `validate_entity_input` KP-T1, lalu tandai selesai). 400 alasan kosong / pilihan salah / validasi;
    `IdentityConflict` bila sudah diselesaikan. Kembali: `{branding, copied}` (`copied` = isian Profil PT yang ditulis)."""
    from core_utils import now_iso
    from services import entity_lifecycle_service as lifecycle
    from services import entity_provisioning_service as provisioning
    reason = _txt(reason)
    if not reason:
        raise ValueError("Alasan wajib diisi.")
    if action not in IDENTITY_ACTIONS:
        raise ValueError("Pilihan tidak dikenal. Pilih 'Pakai data Profil PT' atau 'Salin teks kop ke Profil PT'.")
    ent = await lifecycle.get_entity_or_404(entity_id)
    row = await db.document_branding.find_one({"entity_id": entity_id}, {"_id": 0}) or {}
    if row.get("identity_resolved_at"):
        raise IdentityConflict(IDENTITY_RESOLVED_MESSAGE)
    clean: dict = {}
    if action == "salin_ke_profil":
        data = legacy_to_profile(row, ent)
        if data:   # validasi dulu (400 sebelum menulis apa pun)
            clean = await provisioning.validate_entity_input(data, entity_id=entity_id, existing=ent)
    if not row:
        await db.document_branding.update_one({"entity_id": entity_id}, {"$setOnInsert": {"entity_id": entity_id}},
                                              upsert=True)
    res = await db.document_branding.update_one(
        {"entity_id": entity_id, "identity_resolved_at": {"$in": [None, ""]}},
        {"$set": {"identity_resolved_at": now_iso(), "identity_resolved_by": actor.get("name", ""),
                  "identity_resolved_action": action, "identity_resolved_reason": reason}})
    if not res.modified_count:
        raise IdentityConflict(IDENTITY_RESOLVED_MESSAGE)
    if clean:
        await db.business_entities.update_one({"id": entity_id}, {"$set": {**clean, "updated_at": now_iso()}})
    return {"branding": await get_branding(entity_id), "copied": clean}


def _apply_cfg_to_doc(doc: dict, cfg: dict, branding: dict, tokens: dict | None = None) -> dict:
    if cfg.get("title_override"):
        doc["title"] = cfg["title_override"]
    # custom fields → tambah ke meta
    meta = list(doc.get("meta") or [])
    for cf in cfg.get("custom_fields") or []:
        if cf.get("label"):
            meta.append({"label": cf["label"], "value": cf.get("value", "")})
    # sembunyikan field tertentu
    hidden = set(cfg.get("hidden_fields") or [])
    doc["meta"] = [m for m in meta if m["label"] not in hidden]
    # override signature slots dari config, jika tidak ada pakai default doc + isi nama dari branding
    if cfg.get("signature_slots"):
        doc["signatures"] = cfg["signature_slots"]
    # tempel gambar TTD dari branding (match by role/label)
    brand_sig = {(s.get("role") or s.get("label") or "").lower(): s for s in (branding.get("signatures") or [])}
    for s in doc.get("signatures") or []:
        key = (s.get("role") or s.get("label") or "").lower()
        if key in brand_sig and brand_sig[key].get("signature_b64"):
            b = brand_sig[key]["signature_b64"]
            s["signature_src"] = b if str(b).startswith("data:") else f"data:image/png;base64,{b}"
            if not s.get("name") and brand_sig[key].get("name"):
                s["name"] = brand_sig[key]["name"]
        if s.get("show_stamp") and branding.get("stamp_src"):
            s["stamp_src"] = branding["stamp_src"]
    # Bagian yang dimatikan konfigurasi — nilai tidak diubah, hanya tidak dicetak.
    sec = {**DEFAULT_TEMPLATE_CFG["sections"], **(cfg.get("sections") or {})}
    if not sec.get("parties"):
        doc["party_to"] = None
    if not sec.get("meta"):
        doc["meta"] = []
    if not sec.get("items"):
        doc["items"] = []
    if not sec.get("totals"):
        doc["totals"] = []
    if not sec.get("notes"):
        doc["notes"] = ""
    if not sec.get("signatures"):
        doc["signatures"] = []
    if not sec.get("payment_instruction"):
        doc["payment_instruction"] = []
    doc["_hide_refs"] = not sec.get("refs")
    # Naskah pembuka/penutup + tempat-tanggal (placeholder diisi dari konteks nyata).
    doc["intro_text"] = render_text(cfg.get("intro_text") or "", doc, branding, tokens)
    doc["closing_note"] = render_text(cfg.get("closing_note") or "", doc, branding, tokens)
    if cfg.get("show_place_date"):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        hari = doc.get("date") or datetime.now(ZoneInfo("Asia/Jakarta")).strftime("%d %b %Y")
        doc["place_date"] = f"{cfg.get('place') or ''}, {hari}".strip(", ")
    return doc


ESIGN_HASH_VERSION = 2
_VOLATILE_META = {"Dicetak"}


def canonical_content(content: dict) -> dict:
    """CX-10 — isi dokumen yang ditandatangani: output resolver tanpa stempel cetak/metadata turunan."""
    # PM-T2 — `payment_instruction` berubah saat tagihan lunas / rekening tujuan diganti; bukan isi yang ditandatangani.
    c = {k: v for k, v in copy.deepcopy(content or {}).items()
         if not k.startswith("_") and k not in ("esign", "esign_superseded", "refs", "payment_instruction")}
    if isinstance(c.get("meta"), list):
        c["meta"] = [m for m in c["meta"] if not (isinstance(m, dict) and m.get("label") in _VOLATILE_META)]
    return c


def content_hash(content: dict) -> str:
    payload = json.dumps(canonical_content(content), sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def _attach_esign(doc: dict, doc_type: str, source_id: str, public_base: str, chash: str = ""):
    """Tempel blok e-sign + QR HANYA dari tanda tangan atas versi isi yang sama (CX-10)."""
    all_sigs = await db.document_signatures.find(
        {"doc_type": doc_type, "source_id": source_id, "status": "signed"},
        {"_id": 0, "signature_b64": 0, "doc_snapshot": 0}).sort("signed_at", 1).to_list(50)
    sigs = [s for s in all_sigs
            if s.get("hash_version") == ESIGN_HASH_VERSION and s.get("doc_hash") == chash]
    if not sigs:
        if all_sigs:
            doc["esign_superseded"] = {
                "message": "Isi dokumen berubah setelah ditandatangani — tanda tangan lama tidak berlaku untuk versi ini.",
                "last_signed_at": (all_sigs[-1].get("signed_at") or "")[:19].replace("T", " ")}
        return doc
    last = sigs[-1]
    code = last.get("verification_code")
    verify_url = f"{public_base}/verify-document/{code}"
    # FASE G-4 — blok tanda tangan harus BERNAMA: siapa, JABATAN apa, dan KAPAN.
    # Nama saja tidak cukup untuk dokumen kertas yang dipegang pihak luar.
    people = []
    for s in sigs:
        people.append({
            "name": s.get("signer_name") or "-",
            "role": s.get("signer_role") or "",
            "at": (s.get("signed_at") or "")[:19].replace("T", " "),
        })
    doc["esign"] = {
        "code": code,
        "signers": ", ".join(p["name"] for p in people),
        "people": people,
        "signed_at": (last.get("signed_at") or "")[:19].replace("T", " "),
        "hash_short": (last.get("doc_hash") or "")[:24] + "…",
        "verify_url": verify_url,
        "qr_src": qr_data_url(verify_url),
    }
    return doc


async def attach_document_refs(doc: dict, doc_type: str, source_id: str,
                               source: dict, public_base: str) -> dict:
    """FASE G-4 — tempelkan blok **Referensi Dokumen** (+ QR Jejak Dokumen).

    Dipasang di SATU tempat (bukan di 21 resolver) supaya setiap dokumen cetak —
    apa pun jenisnya — otomatis menyebut surat-surat yang berkaitan. Tanpa ini,
    penerima kertas tidak bisa menghubungkan Surat Jalan dengan pesanannya.

    Aturannya configurable lewat Pusat Pengaturan (kelompok "Dokumen, Referensi &
    Tanda Tangan"): tampil/tidak, pakai QR/tidak, dan berapa nomor yang dicetak.

    Kunci yang mengatur blok ini (dibaca lewat `doc_refs_service.pdf_options`):
    `docref.show_in_pdf` · `docref.qr_in_pdf` · `docref.pdf_max_refs`.
    """
    from services import doc_refs_service as refs

    entity_id = source.get("entity_id") or ""
    try:
        opts = await refs.pdf_options(entity_id)
    except Exception:  # noqa: BLE001 — konfigurasi belum ter-seed → pakai bawaan aman
        opts = {"show": True, "qr": True, "max": 6}
    if not opts.get("show"):
        return doc

    # doc_type PDF bisa berbagi koleksi (invoice/delivery_note/picking_list → sales_orders);
    # relasi selalu dibaca dari doc_type KANONIK koleksinya.
    reg = DOC_REGISTRY.get(doc_type) or {}
    canon = (doc_type if doc_type in refs.DOC_TYPES
             else refs.type_of_collection(reg.get("collection", "")))
    if not canon:
        return doc
    line = await refs.reference_line(canon, source_id, limit=int(opts.get("max") or 6))
    if not line.get("items"):
        return doc
    trace_url = f"{public_base}/jejak-dokumen/{canon}/{source_id}" if public_base else ""
    doc["refs_block"] = {
        "text": line["text"],
        "items": line["items"],
        "hidden": line.get("hidden", 0),
        "trace_url": trace_url,
        # UAT 24 Okt (audit UI 106) — teks di kertas: alamat aplikasi + nomor dokumen, bukan URL berisi id internal.
        "trace_host": public_base.split("://", 1)[-1] if public_base else "",
        "qr_src": qr_data_url(trace_url) if (opts.get("qr") and trace_url) else "",
    }
    return doc


async def branding_beberapa(pts) -> dict:
    """G4-A — kop dokumen yang memuat barang beberapa PT: satu PT = kop PT itu; lebih = nama semua PT tanpa alamat, NPWP,
    logo, dan cap milik salah satunya."""
    pts = list(dict.fromkeys(p for p in pts or [] if p))
    if len(pts) == 1:
        return await get_branding(pts[0])
    nama = [(await get_branding(p))["company_name"] for p in pts]
    return {**await get_branding(None), "address": "", **({"company_name": f"{', '.join(nama[:-1])} dan {nama[-1]}"} if nama else {})}


async def cetak_lepas(doc: dict, pts, fmt: str = "pdf"):
    """G4-A — cetakan kerja yang tidak punya nomor dan tidak disimpan (mis. daftar ambil gabungan). → (isi, tipe)."""
    cfg, branding = await get_template_cfg(DEFAULT_CODE, None), await branding_beberapa(pts)
    html = render_html(cfg, branding, _apply_cfg_to_doc(doc, cfg, branding, {}))
    return (html, "text/html") if fmt == "html" else (await cetak_pdf.buat(html), "application/pdf")


async def build_document(doc_type: str, source_id: str, entity_id: str | None,
                         cfg_override: dict | None = None, public_base: str = "",
                         override_layer: str = "", pembaca: dict | None = None) -> dict:
    """Return {source, cfg, branding, doc} — dipakai render html/pdf. `pembaca` = akun pencetak, untuk jenis yang isinya
    disaring per pembaca (`argumen_pembaca`); kosong = pemanggil sistem, isinya utuh.

    FASE G-4 — `public_base` kosong (render dari job/penjadwal/WhatsApp/skrip) TIDAK
    boleh menghasilkan QR tanpa host: kertas yang dipegang orang jadi tidak bisa
    dibuka. Karena itu di sini ada fallback ke URL aplikasi yang terkonfigurasi.

    KP-T6 — konfigurasi berlapis PT (`get_template_cfg(doc_type, eid)`). `override_layer="all"` (pratinjau perancang
    saat menyunting aturan semua PT): `cfg_override` menggantikan hasil grup, lalu lapisan PT tetap diterapkan di
    atasnya — pratinjau = yang benar-benar tercetak untuk PT itu. Selain itu `cfg_override` ditaruh paling atas.
    """
    from services.app_url import configured_app_url
    public_base = (public_base or configured_app_url() or "").rstrip("/")
    reg = DOC_REGISTRY.get(doc_type)
    if not reg:
        raise ValueError(f"doc_type '{doc_type}' tidak dikenal")
    source = await ambil_sumber(doc_type, source_id)
    if not source:
        raise LookupError(f"Dokumen sumber {doc_type}/{source_id} tidak ditemukan")
    # G1-fix (Z-M2) — SJ dicetak lewat id anggota (kartu Jejak Dokumen) = SJ kepala: blok tanda tangan & rujukan kepala.
    source = await canonical_source(doc_type, source)
    source_id = source.get("id") or source_id
    if pembaca and reg.get("untuk_pembaca"):
        source = await reg["untuk_pembaca"](source, pembaca)
    alasan = not_printable_reason(doc_type, source)   # ADAPTASI P1b — mis. BKL belum diposting
    if alasan:
        raise ValueError(alasan)
    beberapa = source.get("entity_ids") if reg.get("kop_beberapa_pt") else None   # G4-A — kop = PT pemilik barangnya
    eid = (beberapa[0] if len(beberapa) == 1 else None) if beberapa else entity_id or source.get("entity_id")
    # FASE G-0 — `finance.base_currency` kini benar-benar dipakai: seluruh nominal pada
    # dokumen cetak (invoice, surat jalan, PO) mengikuti mata uang pembukuan entitas.
    from services.config_currency import base_currency
    from services.pdf_engine import set_document_currency
    set_document_currency(await base_currency(eid))
    if cfg_override and override_layer == GROUP_SCOPE:
        cfg = await _with_pt_layers(merge_cfg(await _group_cfg(doc_type), _clean_cfg(cfg_override)), doc_type, eid)
    else:
        cfg = await get_template_cfg(doc_type, eid)
        if cfg_override:
            cfg = merge_cfg(cfg, _clean_cfg(cfg_override))
    branding = await branding_beberapa(beberapa) if beberapa else await get_branding(eid)
    from services import versi_warna
    doc = await versi_warna.cetak(doc_type, source, await reg["resolver"](source, db))   # VP-3 — "(versi 1)" bila pesanannya tercampur
    if doc_type in DOKUMEN_PELANGGAN:   # KODE (R-10) — kode format baru tersamar di dokumen pelanggan (cetak/WA/e-sign)
        doc = samarkan_kode_pelanggan(doc)
    from services.cetak_pemasok import sembunyikan_pelanggan
    doc = await sembunyikan_pelanggan(doc, doc_type, source, db)   # surat ke pemasok menyebut nomor pesanan, bukan nama pelanggan
    chash = content_hash(doc)  # CX-10 — hash isi sebelum template/branding/esign/refs
    snapshot = canonical_content(doc)
    from services.pdf_lampiran import susun
    doc = susun(doc, cfg)   # P1-E (N2) — tata letak saja, sesudah sidik isi
    tokens = await token_values(cfg, eid, doc, doc_type)   # KP-T6 — sebelum naskah diisi
    doc = _apply_cfg_to_doc(doc, cfg, branding, tokens)
    doc = await _attach_esign(doc, doc_type, source_id, public_base, chash)
    if not doc.get("_hide_refs"):
        doc = await attach_document_refs(doc, doc_type, source_id, source, public_base)
    return {"source": source, "cfg": cfg, "branding": branding, "doc": doc, "reg": reg,
            "content_hash": chash, "content_snapshot": snapshot}


def nama_berkas(doc_type: str, nomor: str = "") -> str:
    """P1-B (W-2) — nama berkas PDF untuk unduhan dan lampiran WhatsApp: "Surat Jalan KSC-SJ-00048.pdf". Nama jenis dari registri; tanda
    yang tidak boleh ada di nama berkas diganti."""
    import re
    label = re.sub(r"\s*\([^)]*\)", "", (DOC_REGISTRY.get(doc_type) or {}).get("label") or "Dokumen")
    teks = re.sub(r"\s*/\s*", "-", f"{label} {str(nomor or '').strip()}".strip())
    return re.sub(r'[\\:*?"<>|\x00-\x1f]+', "-", teks).encode("ascii", "ignore").decode() + ".pdf"


async def assert_may_print(user: dict, doc_type: str) -> None:
    """07-G3/G4 — pemeriksaan SATU pintu sebelum dokumen dirender untuk pengguna (cetak PDF dan kirim WA): pelaku wajib
    memegang izin LIHAT modul dokumen jenis itu (`DOC_REGISTRY[jenis]["module"]`). Izin cetak/kirim saja tidak cukup:
    peran gudang berizin cetak tidak boleh mencetak Tagihan Supplier. Dipanggil SEBELUM dokumen dibaca (404 tidak
    membocorkan keberadaan dokumen kepada yang tidak berhak). 403 berkalimat manusia (standar Z6).

    G1-fix — pintu yang sama dipakai daftar Pusat Dokumen (Z-I1) dan tanda tangan elektronik (Z-M)."""
    mods = modul_lihat(doc_type)
    if not mods:
        return
    from dependencies import denied, has_permission
    aksi = aksi_lihat(doc_type)
    for m in mods:
        if await has_permission(user, m, aksi):
            return
    raise denied([(m, aksi) for m in mods])


# ─── G1-fix (Z-I1/Z-I2/Z-I4/Z-I5) — SATU predikat "boleh melihat/mencetak dokumen jenis X" ────────────────────────────
# Dipakai server (cetak, WA manual, tanda tangan, daftar Pusat Dokumen, `/pdf/doc-types`, kartu Jejak Dokumen) dan
# dikirim ke layar (`/pdf/doc-types` per pengguna: jenis yang modulnya boleh dilihat + `can_print`). Wewenang hanya dari
# izin (`02_STANDAR.md` §3 Z1/Z2): izin modul dokumen + `document.print`; cakupan per dokumen dari aturan yang SAMA
# dengan rincian dokumennya (lokasi gudang manifest, "pesanan saya").
def module_of(doc_type: str) -> str:
    return (DOC_REGISTRY.get(doc_type) or {}).get("module") or ""


#: G4-C R1 (I8-2) — jenis dokumen yang izin lihatnya punya PENGGANTI per jenis hutang: Tagihan Pemasok (`vendor_bills`)
#: berjenis Hutang Biaya dibaca dengan `expense_bill.view`. Isi per dokumen disaring `assert_doc_scope` / `list_scope`
#: (`vendor_kind.jenis_terlihat`), jadi pemegang satu izin hanya mencetak/melihat jenisnya sendiri.
MODUL_PENGGANTI: dict = {"vendor_bill": ("expense_bill",)}


def modul_lihat(doc_type: str) -> tuple:
    m = module_of(doc_type)
    return (m, *MODUL_PENGGANTI.get(doc_type, ())) if m else ()


def aksi_lihat(doc_type: str) -> str:
    """Izin yang membuka layar rincian jenis itu pada modulnya: `view`, kecuali registri menyebut lain (`aksi_lihat`)."""
    return (DOC_REGISTRY.get(doc_type) or {}).get("aksi_lihat") or "view"


def argumen_pembaca(user: dict | None, doc_type: str) -> dict:
    """G3-A — argumen `render_document` untuk jenis yang satu dokumennya memuat barang beberapa PT (kait registri
    `untuk_pembaca`): kertasnya disaring sama dengan layar pencetaknya. Jenis lain → kosong."""
    return {"pembaca": user} if user and (DOC_REGISTRY.get(doc_type) or {}).get("untuk_pembaca") else {}


def _ada(perms: dict, res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


def boleh_lihat_jenis(perms: dict | None, doc_type: str) -> bool:
    """Izin lihat modul dokumen jenis itu. `perms=None` = pemanggil sistem (boleh)."""
    if perms is None:
        return True
    mods = modul_lihat(doc_type)
    return not mods or any(_ada(perms, m, aksi_lihat(doc_type)) for m in mods)


def boleh_cetak(perms: dict | None, doc_type: str) -> bool:
    """`document.print` + izin lihat modul dokumen jenis itu (= pemeriksaan `GET /pdf/render`). `perms=None` = sistem."""
    if perms is None:
        return True
    return _ada(perms, "document", "print") and boleh_lihat_jenis(perms, doc_type)


async def perms_of(user: dict) -> dict:
    """Izin peran pengguna (matriks yang sama dengan `has_permission`)."""
    from dependencies import permission_matrix
    return (await permission_matrix()).get((user or {}).get("role") or "") or {}


async def jenis_untuk(user: dict) -> list:
    """`/pdf/doc-types` per pengguna (Z-I1/Z-I2): hanya jenis yang modulnya boleh dilihat; `can_print` = predikat cetak
    yang sama dengan server. Layar menyaring tombol Pratinjau/Unduh/Kirim WA/Tanda tangan dari sini."""
    perms = await perms_of(user)
    return [{"doc_type": k, "label": v["label"], "esignable": v.get("esignable", False),
             "collection": v["collection"], "module": v["module"], "can_print": boleh_cetak(perms, k)}
            for k, v in DOC_REGISTRY.items() if boleh_lihat_jenis(perms, k)]


async def canonical_source(doc_type: str, source: dict | None) -> dict | None:
    """Dokumen sumber kanonik jenis itu (kait registri `canonical`): Surat Jalan per muatan → dokumen KEPALA nomor itu,
    sehingga cetak/tanda tangan dari dokumen anggota mana pun memakai tanda tangan & rujukan kepala (Z-M2)."""
    hook = (DOC_REGISTRY.get(doc_type) or {}).get("canonical")
    if not source or not hook:
        return source
    return await hook(source) or source


async def ambil_sumber(doc_type: str, source_id: str) -> dict | None:
    """Dokumen sumber satu jenis cetak. `DOC_REGISTRY[jenis]["sumber"]` = pembacanya sendiri, untuk yang bukan satu dokumen utuh di koleksinya."""
    reg = DOC_REGISTRY.get(doc_type) or {}
    if not reg:
        return None
    return await reg["sumber"](source_id) if reg.get("sumber") else await db[reg["collection"]].find_one({"id": source_id}, {"_id": 0})


async def assert_doc_scope(user: dict, doc_type: str, source: dict) -> None:
    """Cakupan per dokumen yang SAMA dengan rincian dokumennya (dipanggil sesudah pagar PT `assert_entity_access`):

    * `logistics_deliveries` (manifest, Z-I4) — pagar lokasi gudang = `GET /logistics/deliveries/{id}/manifest`
      (`location_scope.assert_delivery`, 404);
    * `sales_orders` (Pesanan, Penawaran, Faktur Komersial, Rekap Pengiriman, Surat Pengambilan; Z-I5) — "pesanan saya"
      (`sales_ownership.assert_may_open`, 403 = rincian pesanan);
    * G1-E — koleksi ber-pemilik lain (`entity_scope.OWNER_SCOPE`: retur, kwitansi, nota kredit, faktur, rencana bayar,
      uang muka, …) — pagar pemilik yang sama dengan rinciannya (`owner_scope.pagari_dokumen`, 403)."""
    from entity_scope import OWNER_SCOPE
    from fastapi import HTTPException
    coll = (DOC_REGISTRY.get(doc_type) or {}).get("collection")
    if coll == "logistics_deliveries":
        from services import location_scope
        await location_scope.assert_delivery(user, source)
    elif coll == "perjalanan_kirim":   # G4-A — satu truk boleh membawa barang beberapa PT
        from services import perjalanan_service
        await perjalanan_service.pastikan_boleh_dibuka(user, source)
    elif coll == "sales_orders":
        from services import sales_ownership
        sales_ownership.assert_may_open(source, user)
    elif coll in OWNER_SCOPE:
        from services.owner_scope import pagari_dokumen
        await pagari_dokumen(user, coll, source)
    elif coll == "vendor_bills":   # G4-C R1 (I8-2) — jenis hutang tak terlihat = 404 (sama dengan rincian tagihan)
        from services import vendor_kind as vk
        if vk.ledger_tagihan(source) not in await vk.jenis_terlihat(user):
            raise HTTPException(status_code=404, detail="Dokumen sumber tidak ditemukan")


async def list_scope(user: dict, doc_type: str, query: dict, warehouse_ids=None) -> dict:
    """Saringan daftar Pusat Dokumen yang sama dengan `assert_doc_scope` (`warehouse_ids` = pagar lokasi pelaku,
    `EntityContext.warehouse_ids`)."""
    from entity_scope import OWNER_SCOPE
    from services import sales_ownership
    coll = (DOC_REGISTRY.get(doc_type) or {}).get("collection")
    if coll == "logistics_deliveries":
        from services import location_scope
        from services.tugas_sopir import hanya_tugasnya, saring_milik
        clause = await saring_milik({}, user) if await hanya_tugasnya(user) else await location_scope.delivery_clause(warehouse_ids)
        return sales_ownership.merge(query, clause) if clause else query
    if coll == "perjalanan_kirim":
        from services import perjalanan_service
        return sales_ownership.merge(query, await perjalanan_service.saring_akun(user, warehouse_ids))
    if coll == "sales_orders":
        return sales_ownership.apply_scope(query, user)
    if coll in OWNER_SCOPE:   # G1-E — retur, kwitansi, nota kredit, faktur, uang muka, …
        from services.owner_scope import saring
        return await saring(user, coll, query)
    if coll == "vendor_bills":   # G4-C R1 (I8-2) — per jenis hutang yang terlihat pelaku
        from services import vendor_kind as vk
        return vk.saring_tagihan(query, await vk.jenis_terlihat(user))
    return query


async def render_document(doc_type: str, source_id: str, entity_id: str | None,
                          fmt: str = "pdf", cfg_override: dict | None = None, public_base: str = "",
                          hidden: set | None = None, override_layer: str = "",
                          nominal_hidden: frozenset | None = None, pembaca: dict | None = None):
    built = await build_document(doc_type, source_id, entity_id, cfg_override, public_base, override_layer, pembaca)
    if hidden:  # L01 LN-012 — atribut tersembunyi untuk peran pencetak diganti "—"
        from services.field_visibility import ensure_product_grades, redact
        await ensure_product_grades(built["doc"], set(hidden))
        built["doc"] = redact(built["doc"], hidden, placeholder="—")
        if "supplier" in hidden:   # G2-D — nama pemasok sebagai tujuan surat dan di dalam keterangan
            from services import nama_pemasok
            built["doc"] = nama_pemasok.samarkan_surat(built["doc"], await nama_pemasok.pola())
    if nominal_hidden:   # G3-C (M37 a) — nominal kelompok tersembunyi → "Rp ••••", terbilang → "—"; kolom tetap ada
        from services.nominal import samarkan_cetak
        built["doc"] = samarkan_cetak(built["doc"], doc_type, nominal_hidden, pasti=True)
    html = render_html(built["cfg"], built["branding"], built["doc"])
    if fmt == "html":
        return html, "text/html", built
    return await cetak_pdf.buat(html), "application/pdf", built
