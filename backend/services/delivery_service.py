"""delivery_service.py — Pengiriman dokumen via WhatsApp (mode simulasi default) +
riwayat pengiriman + pengaturan integrasi.
"""
from __future__ import annotations
import re
from typing import Any, Dict, Optional

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc
from services import pdf_service as pdfsvc
from services.cetak_pdf import PdfTertunda
from services.pdf_resolvers import DOC_REGISTRY
from services.esign_service import public_base, doc_number
from services.wa import get_wa_provider, available_providers

SETTINGS_ID = "whatsapp"


def normalize_phone(raw: str, default_cc: str = "62") -> str:
    p = re.sub(r"[^\d+]", "", raw or "")
    if p.startswith("+"):
        p = p[1:]
    if p.startswith("0"):
        p = default_cc + p[1:]
    elif p and not p.startswith(default_cc) and len(p) <= 11:
        p = default_cc + p
    return p


async def raw_row() -> tuple:
    """KP-T8 — baris `integration_settings{id: "whatsapp"}` dengan token TERBUKA (hanya untuk server) + galat buka.
    Token polos lama dibungkus saat pertama dibaca bila `KN_SECRETS_KEY` terpasang."""
    from services import wa_connection
    row = await db.integration_settings.find_one({"id": SETTINGS_ID}, {"_id": 0}) or {}
    if not row:
        return {}, ""
    return await wa_connection.bungkus_malas("integration_settings", {"id": SETTINGS_ID}, "", row)


async def get_settings() -> Dict[str, Any]:
    """Pengaturan kirim dokumen. KP-T8 — bila koneksi WhatsApp tunggal ada (`connection_managed`), penyedia & kredensial
    yang tampil (dan dipakai) berasal dari koneksi itu; isian pemakaian (`enabled`, `simulate`) tetap di sini."""
    from services import wa_connection
    row = await db.integration_settings.find_one({"id": SETTINGS_ID}, {"_id": 0}) or {}
    conn = await wa_connection.for_consumer("documents")
    return {
        "id": SETTINGS_ID,
        "provider": conn.get("provider") or "simulated",
        "simulate": row.get("simulate", True),
        "enabled": row.get("enabled", True),
        "phone_number_id": conn.get("phone_number_id", ""),
        "default_country_code": conn.get("default_country_code") or "62",
        "sender_label": conn.get("sender_label") or "Kain Nusantara",
        "has_token": bool(conn.get("access_token") or conn.get("fonnte_token")),
        "connection_managed": bool(conn.get("managed")),
        "connection": wa_connection.ringkas(conn) if conn.get("managed") else None,
        "secrets_key_configured": wa_connection.secret_box.available(),
        "available_providers": available_providers(),
    }


async def save_settings(data: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    """KP-T8 — token disimpan terbungkus. Field koneksi ditolak router bila koneksi tunggal sudah ada."""
    from services import secret_box
    upd: Dict[str, Any] = {}
    for k in ["provider", "simulate", "enabled", "phone_number_id", "default_country_code", "sender_label"]:
        if data.get(k) is not None:
            upd[k] = data[k]
    if data.get("access_token"):  # hanya update bila diisi (jangan timpa dengan kosong)
        upd["access_token"] = secret_box.seal(str(data["access_token"]))
    await db.integration_settings.update_one(
        {"id": SETTINGS_ID},
        {"$set": {"id": SETTINGS_ID, **upd, "updated_by": actor, "updated_at": now_iso()}},
        upsert=True,
    )
    return await get_settings()


async def pastikan_izin(user: Dict[str, Any], doc_type: str, source: Optional[Dict[str, Any]]) -> None:
    """G2-D — satu aturan izin untuk saran nomor, riwayat kirim, dan kirim: izin melihat jenis dokumennya. SPK inspeksi retur
    juga bagian dari returnya, jadi izin melihat retur ATAU melihat inspeksi sudah cukup."""
    from services import owner_scope
    jenis, nilai, _ = owner_scope.IKUT_RETUR.get((DOC_REGISTRY.get(doc_type) or {}).get("collection"), ("", "", ""))
    if jenis and (source or {}).get(jenis) == nilai:
        try:
            await pdfsvc.assert_may_print(user, nilai)
            return
        except HTTPException:
            pass   # tanpa izin retur: diputus izin jenis dokumennya sendiri di bawah
    await pdfsvc.assert_may_print(user, doc_type)


async def pastikan_cakupan(user: Dict[str, Any], doc_type: str, source: Dict[str, Any]) -> None:
    """Cakupan per dokumen yang sama dengan cetak (lokasi manifest, "pesanan saya"); SPK inspeksi retur mengikuti pemilik returnya."""
    from services import owner_scope
    await pdfsvc.assert_doc_scope(user, doc_type, source)
    koleksi = (DOC_REGISTRY.get(doc_type) or {}).get("collection")
    if koleksi in owner_scope.IKUT_RETUR:
        await owner_scope.pagari_jejak(user, koleksi, source)


async def send_whatsapp(doc_type: str, source_id: str, entity_id: Optional[str],
                        to: str, caption: str, message: str, actor: str,
                        trigger: Optional[str] = None, auto: bool = False,
                        rule_id: Optional[str] = None,
                        user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`user` (pelaku manusia, 07-G4) — bila ada: jalur cetak yang sama dengan `GET /pdf/render` (izin modul dokumen
    `assert_may_print` + penyamaran atribut `hidden_for_user`). Tanpa `user` = kirim otomatis oleh sistem
    (`dispatch_event`, aturan auto-kirim) yang tidak punya pelaku — perilakunya tidak berubah."""
    reg = DOC_REGISTRY.get(doc_type)
    if not reg:
        raise ValueError("Jenis dokumen tidak dikenal")
    hidden = None
    nominal_hidden = None
    if user:
        source = await db[reg["collection"]].find_one({"id": source_id}, {"_id": 0})
        await pastikan_izin(user, doc_type, source)   # izin dulu, baru "tidak ditemukan"
        if not source:
            raise LookupError("Dokumen sumber tidak ditemukan")
        await pastikan_cakupan(user, doc_type, source)
        from services.field_visibility import hidden_for_user
        from services.nominal import samar_cetak_untuk
        hidden = await hidden_for_user(user)
        # G3-C (M37 a) — kirim WA manual = jalur cetak yang sama: nominal kelompok tersembunyi pelaku → "Rp ••••".
        nominal_hidden = await samar_cetak_untuk(user, doc_type, source)
    if not (to or "").strip():
        raise ValueError("Nomor WhatsApp tujuan wajib diisi")
    settings = await get_settings()
    if not settings["enabled"]:
        raise ValueError("Integrasi WhatsApp dinonaktifkan")
    from services import wa_connection
    conn = await wa_connection.for_consumer("documents")   # KP-T8 — koneksi tunggal bila ada, bila belum konfigurasi lama

    # Render PDF sebagai lampiran (validasi pipeline; di mode simulasi tak dikirim nyata).
    try:
        pdf, _ctype, built = await pdfsvc.render_document(
            doc_type, source_id, entity_id, fmt="pdf", public_base=public_base(), hidden=hidden,
            **pdfsvc.argumen_pembaca(user, doc_type),
            **({"nominal_hidden": nominal_hidden} if nominal_hidden else {}))
    except LookupError as exc:
        raise LookupError(str(exc))
    except PdfTertunda as exc:
        if auto:   # tidak ada orang yang melihat pesannya: tercatat di riwayat kiriman dokumen itu, bisa dikirim ulang
            await db.document_deliveries.insert_one({
                "id": new_id("wadlv"), "doc_type": doc_type, "source_id": source_id, "entity_id": entity_id,
                "channel": "whatsapp", "to": normalize_phone(to, settings["default_country_code"]), "caption": caption or "",
                "message": message or "", "status": "failed", "provider": conn.get("provider") or "simulated",
                "simulated": bool(settings["simulate"]), "message_id": None, "error": str(exc), "attachment_name": "",
                "attachment_size": 0, "trigger": trigger, "auto": True, "rule_id": rule_id,
                "sent_at": now_iso(), "created_at": now_iso(), "sent_by": actor})
        raise
    number = built["doc"].get("number") or doc_number(built["source"]) or source_id      # nomor yang tercetak di kertasnya
    eid = entity_id or built["source"].get("entity_id")
    phone = normalize_phone(to, settings["default_country_code"])

    provider_name = "simulated" if settings["simulate"] else (conn.get("provider") or "simulated")
    if provider_name != "simulated" and conn.get("secret_error"):
        raise ValueError(conn["secret_error"])
    # token asli (sudah dibuka) untuk provider nyata
    prov_settings = {**settings, **{k: conn[k] for k in wa_connection.KONEKSI_FIELDS}}
    provider = get_wa_provider(provider_name, prov_settings)

    doc_meta = {"doc_type": doc_type, "number": number, "label": reg["label"],
                "filename": pdfsvc.nama_berkas(doc_type, number), "size": len(pdf)}
    cap = caption or f"{reg['label']} {number}"
    # Templating sederhana untuk caption (dipakai aturan auto-kirim & manual).
    cap = (cap.replace("{number}", str(number))
              .replace("{label}", reg["label"])
              .replace("{doc_type}", doc_type))
    res = await provider.send_document(phone, doc_meta, pdf, cap)

    rec = {
        "id": new_id("wadlv"), "doc_type": doc_type, "source_id": source_id, "entity_id": eid,
        "channel": "whatsapp", "to": phone, "caption": cap, "message": message or "",
        "status": res.get("status", "sent"), "provider": res.get("provider", provider_name),
        "simulated": res.get("simulated", provider_name == "simulated"),
        "message_id": res.get("message_id"), "error": res.get("error"),
        "attachment_name": doc_meta["filename"], "attachment_size": doc_meta["size"],
        "trigger": trigger, "auto": bool(auto), "rule_id": rule_id,
        "sent_at": now_iso(), "created_at": now_iso(), "sent_by": actor,
    }
    await db.document_deliveries.insert_one(rec)
    return safe_doc(rec)


async def list_deliveries(doc_type: str, source_id: str):
    rows = await db.document_deliveries.find(
        {"doc_type": doc_type, "source_id": source_id},
        {"_id": 0}).sort("created_at", -1).to_list(100)
    return safe_doc(rows)


# ─── Recipient resolver ──────────────────────────────────────────────────────
# Pemetaan jenis dokumen → lawan-bicara (untuk auto-fill nomor & auto-kirim).
_CUSTOMER_DOCS = {"sales_order", "quotation", "ar_receipt", "sales_return", "special_order", "invoice", "delivery_note", "tax_invoice",
                  "credit_note", "penalty", "payment_plan"}
_SUPPLIER_DOCS = {"purchase_order", "vendor_bill", "purchase_return", "contra_bon"}
_MAKLOON_DOCS = {"makloon_spk", "makloon_sj"}


async def _phone_from_ref(collection: str, ref_id: Optional[str]) -> tuple[str, str]:
    if not ref_id:
        return "", ""
    try:
        row = await db[collection].find_one({"id": ref_id}, {"_id": 0}) or {}
    except Exception:  # noqa: BLE001
        return "", ""
    if collection == "customers":
        from services.customer_identity import kontak_penerima   # PLG-T3 — PIC dulu; tanpa `whatsapp`
        phone = kontak_penerima(row)["phone"]
    else:
        phone = row.get("phone") or row.get("whatsapp") or ""
        if not phone:
            contacts = row.get("contacts") or []
            primary = next((c for c in contacts if c.get("is_primary") and c.get("phone")), None)
            anyc = next((c for c in contacts if c.get("phone")), None)
            phone = (primary or anyc or {}).get("phone", "")
    name = row.get("name") or row.get("legal_name") or row.get("company_name") or ""
    return phone, name


async def resolve_recipient(doc_type: str, source_id: str,
                            entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Cari nomor WA lawan-bicara dokumen (customer/supplier/makloon)."""
    reg = DOC_REGISTRY.get(doc_type)
    if not reg:
        return {"phone": "", "name": "", "mode": None}
    src = await db[reg["collection"]].find_one({"id": source_id}, {"_id": 0}) or {}
    phone = (src.get("customer_phone") or src.get("supplier_phone")
             or src.get("vendor_phone") or src.get("phone") or "")
    name = (src.get("customer_name") or src.get("supplier_name")
            or src.get("vendor_name") or src.get("makloon_name") or "")
    mode = None
    if doc_type == "shipment":      # P1-B (W-2) — penerima di alamat kirimannya, lalu pelanggannya
        from services.logistics_service import penerima_surat_jalan
        k = await penerima_surat_jalan(src)
        phone, name, mode = k["phone"], k["name"] or name, "customer"
    elif doc_type in _CUSTOMER_DOCS:
        mode = "customer"
        if not phone:
            phone, nm = await _phone_from_ref("customers", src.get("customer_id"))
            name = name or nm
    elif doc_type in _SUPPLIER_DOCS:
        mode = "supplier"
        if not phone:
            phone, nm = await _phone_from_ref("suppliers", src.get("supplier_id"))
            name = name or nm
    elif doc_type in _MAKLOON_DOCS:
        mode = "supplier"
        if not phone:
            phone, nm = await _phone_from_ref("makloons", src.get("makloon_id"))
            name = name or nm
    settings = await get_settings()
    return {"phone": normalize_phone(phone, settings["default_country_code"]) if phone else "",
            "raw_phone": phone, "name": name, "mode": mode}


# ─── Auto-send rules (aturan kirim otomatis) ─────────────────────────────────
RULES_COLL = "wa_auto_rules"
_RULE_FIELDS = ("doc_type", "event", "recipient_mode", "fixed_number",
                "caption_template", "enabled")


async def list_rules() -> list:
    rows = await db[RULES_COLL].find({}, {"_id": 0}).sort("created_at", -1).to_list(200)
    for r in rows:   # G3-D — label jenis dari registri (layar tidak menampilkan kode mentah; jenis tak dikenal → kosong)
        r["doc_label"] = (DOC_REGISTRY.get(r.get("doc_type")) or {}).get("label", "")
    return safe_doc(rows)


async def create_rule(data: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    if not data.get("doc_type"):
        raise ValueError("Jenis dokumen wajib dipilih")
    if not data.get("event"):
        raise ValueError("Pemicu (event) wajib dipilih")
    if data.get("doc_type") not in DOC_REGISTRY:
        raise ValueError("Jenis dokumen tidak dikenal")
    mode = data.get("recipient_mode", "customer")
    if mode == "fixed" and not (data.get("fixed_number") or "").strip():
        raise ValueError("Nomor tetap wajib diisi untuk mode 'nomor tetap'")
    rule = {
        "id": new_id("warule"),
        "doc_type": data["doc_type"], "event": data["event"],
        "recipient_mode": mode, "fixed_number": (data.get("fixed_number") or "").strip(),
        "caption_template": (data.get("caption_template") or "").strip(),
        "enabled": bool(data.get("enabled", True)),
        "created_by": actor, "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db[RULES_COLL].insert_one(rule)
    return safe_doc(rule)


async def update_rule(rule_id: str, data: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    upd: Dict[str, Any] = {}
    for k in _RULE_FIELDS:
        if data.get(k) is not None:
            upd[k] = data[k]
    if "fixed_number" in upd:
        upd["fixed_number"] = (upd["fixed_number"] or "").strip()
    if "caption_template" in upd:
        upd["caption_template"] = (upd["caption_template"] or "").strip()
    if "enabled" in upd:
        upd["enabled"] = bool(upd["enabled"])
    upd["updated_at"] = now_iso()
    upd["updated_by"] = actor
    res = await db[RULES_COLL].update_one({"id": rule_id}, {"$set": upd})
    if res.matched_count == 0:
        raise LookupError("Aturan tidak ditemukan")
    row = await db[RULES_COLL].find_one({"id": rule_id}, {"_id": 0})
    return safe_doc(row)


async def delete_rule(rule_id: str) -> Dict[str, Any]:
    res = await db[RULES_COLL].delete_one({"id": rule_id})
    if res.deleted_count == 0:
        raise LookupError("Aturan tidak ditemukan")
    return {"deleted": True, "id": rule_id}


async def dispatch_event(doc_type: str, source_id: str, event: str,
                         entity_id: Optional[str] = None,
                         actor: str = "system") -> Dict[str, Any]:
    """Jalankan aturan auto-kirim yang cocok untuk (doc_type, event).

    Best-effort & non-blocking: kegagalan satu aturan tidak menggagalkan lainnya.
    """
    try:
        settings = await get_settings()
    except Exception:  # noqa: BLE001
        return {"dispatched": 0, "reason": "settings_error"}
    if not settings.get("enabled"):
        return {"dispatched": 0, "reason": "disabled"}
    rules = await db[RULES_COLL].find(
        {"doc_type": doc_type, "event": event, "enabled": True}, {"_id": 0}).to_list(50)
    sent, skipped = [], []
    for rule in rules:
        if rule.get("recipient_mode") == "fixed":
            to = rule.get("fixed_number", "")
        else:
            rec = await resolve_recipient(doc_type, source_id, entity_id)
            to = rec.get("raw_phone") or rec.get("phone") or ""
        if not to:
            skipped.append({"rule_id": rule["id"], "reason": "no_recipient"})
            continue
        try:
            res = await send_whatsapp(doc_type, source_id, entity_id, to,
                                      rule.get("caption_template", ""), "", actor,
                                      trigger=event, auto=True, rule_id=rule["id"])
            sent.append(res)
        except Exception as exc:  # noqa: BLE001
            skipped.append({"rule_id": rule["id"], "reason": str(exc)})
    return {"dispatched": len(sent), "skipped": skipped, "deliveries": sent}
