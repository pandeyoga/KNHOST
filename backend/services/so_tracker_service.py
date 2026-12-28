"""Pelacak SO di setiap meja — pesanan aktif (baru muncul, hilang saat selesai/batal) beserta
tahap berikutnya dan SIAPA yang menindaklanjuti. `can_act` = peran meja ini pemilik tahap itu."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import doc_status_registry
from db import db

CLOSED = ["done", "cancelled", "rejected", "expired", "void"]
#: G5-C — kata statusnya dari kamus status pesanan (dulu daftar sendiri: "Dicadangkan" di sini, "Dipesan" di layar lain).
#: Empat kode terakhir hanya ada di pesanan lama.
STATUS_LABEL = {**{kode: teks for kode, (teks, selesai) in doc_status_registry.JENIS["sales_order"]["status"].items() if not selesai},
                "pending": "Draf", "packing": "Dikemas", "packed": "Dikemas", "dispatched": "Dikirim"}
DESK_ROLES = {
    "sales_admin": {"sales_admin"}, "finance": {"finance"}, "md": {"md"},
    "warehouse_admin": {"warehouse_admin", "warehouse"}, "sample_admin": {"sample_admin"},
}
ROLE_LABEL = {"sales": "Sales", "sales_admin": "Admin Sales", "sample_admin": "Admin Sample", "manager": "Manager", "finance": "Finance",
              "warehouse_admin": "Admin Gudang", "warehouse": "Staf Gudang", "logistics": "Logistik",
              "admin": "Admin", "director": "Direktur", "owner": "Pemilik"}


SHIP_STAGES = ("confirmed", "partially_picked", "picked", "packing", "packed", "partially_shipped")


#: Status sebelum gudang yang bisa tertahan bayar (LB-T6) — hold dihitung juga untuk status ini.
PRE_GUDANG = ("reserved", "waiting_approval", "waiting_stock", "approved")


def sisa_tagihan(o: Dict[str, Any]) -> float:
    """Sisa tagihan pesanan: nilai + tagihan tambahan nota debit (PK-32) dikurangi yang sudah dibayar."""
    return (float(o.get("grand_total") or o.get("total_amount") or 0)
            + sum(float(x.get("gross") or 0) for x in o.get("extra_billing_lines") or [])
            - float(o.get("paid_total") or 0))


def next_step(o: Dict[str, Any], hold: Optional[Dict[str, Any]] = None, lapor: bool = False) -> Dict[str, Any]:
    """Tahap berikutnya + peran pemiliknya, diturunkan dari status SO (+ gerbang termin CBD/DP, F-10)."""
    st = o.get("status") or ""
    verified = (o.get("verification") or {}).get("status") == "verified"
    outstanding = sisa_tagihan(o)
    if st in ("draft", "pending", ""):
        return {"step": "Dilengkapi & diajukan", "roles": ["sales"], "action": "Buka SO"}
    # Trial 22 Okt (E8/E10) — tahap mengikuti alur "Periksa & lepas ke gudang".
    rel = o.get("release") or {}
    pa = o.get("pending_approvals") or []
    if any(p.get("type") == "special_price" and p.get("status") == "rejected" for p in pa):
        return {"step": "Harga khusus ditolak — ajukan harga lain / lanjut harga normal / batalkan",
                "roles": ["sales"], "action": "Buka SO"}
    if st == "waiting_approval":
        r = o.get("required_approval_role") or "manager"
        return {"step": "Diputuskan Manajer" + (" — dilepas otomatis sesudah ACC" if rel.get("requested") else ""),
                "roles": [r], "action": "Putuskan"}
    if o.get("credit_hold") and st in ("approved", "reserved", *SHIP_STAGES):
        # C5 — pelanggan menunggak sesudah pesanan dibuat: bola di Finance (catat bayar / izin kredit), bukan gudang
        from services.syarat_kirim import sebab_kredit
        return {"step": f"Ditahan: {sebab_kredit(o)}", "roles": ["finance"], "action": "Beri izin atau catat bayar"}
    if st == "waiting_stock" or (o.get("has_backorder") and st in ("approved", "reserved")):
        return {"step": "Keputusan pemenuhan stok", "roles": ["sales_admin"], "action": "Atur pemenuhan"}
    if st == "approved" and o.get("pay_hold"):
        # LB-T6 — wajib bayar dulu (CBD/DP) & belum dibayar: bola di Finance, bukan Admin Sales / gudang. Memakai
        # penanda `pay_hold` (bukan `hold` mentah) supaya pengecualian `pay_hold_service` (sample, SO pesanan khusus)
        # dan pesanan lama tanpa penanda tetap seperti dulu.
        return {"step": ("Lapor bayar menunggu dicek Finance" if lapor else "Menunggu bayar — Finance"),
                "roles": ["finance"], "action": "Cek pembayaran"}
    if st in ("approved", "reserved"):
        if rel.get("requested") and rel.get("hold"):
            return {"step": "Ditahan Admin Sales — lepas ke gudang bila sudah boleh", "roles": ["sales_admin"],
                    "action": "Lepas ke gudang"}
        return {"step": "Diperiksa & dilepas ke gudang", "roles": ["sales_admin"], "action": "Periksa & lepas"}
    if st in SHIP_STAGES and hold and hold.get("blocked"):
        # F-10 — termin CBD/DP belum terbayar: gudang tidak bisa kirim; bolanya di Finance (catat bayar / pengecualian).
        return {"step": f"Dibayar sesuai termin {hold.get('term_code') or ''} sebelum kirim".replace("  ", " "),
                "roles": ["finance"], "action": "Catat pembayaran"}
    if st in ("confirmed", "partially_picked", "picked", "packing", "packed"):
        return {"step": "Diambil, dicek muat & diberangkatkan", "roles": ["warehouse_admin", "warehouse"],
                "action": "Buka tugas gudang"}
    if st == "partially_shipped":
        return {"step": "Kirim sisa barang", "roles": ["warehouse_admin", "warehouse"], "action": "Buka tugas gudang"}
    if outstanding > 0.009:
        return {"step": "Ditagih & dilunasi", "roles": ["finance"], "action": "Tagih"}
    # F-06 — POD semua Surat Jalan menutup SO otomatis; yang ditunggu = bukti terima di Logistik.
    return {"step": "Bukti terima (POD) semua Surat Jalan — SO tertutup otomatis", "roles": ["logistics", "warehouse_admin"],
            "action": "Catat POD"}


def sample_next_step(o: Dict[str, Any]) -> Dict[str, Any]:
    """UAT 24 Okt (audit UI meja Admin Sample) — tahap SO sampel mengikuti antrean `/sample-orders/desk`
    (bayar → teruskan ke gudang → potong → kirim), bukan alur SO roll biasa."""
    st = o.get("status") or ""
    if st in ("draft", "pending", ""):
        return {"step": "Dilengkapi & diajukan", "roles": ["sales"], "action": "Buka SO"}
    if o.get("sample_payment_status") == "reapproval_required":
        return {"step": "Persetujuan ULANG bayar sample (tagihan berubah sesudah potong)", "roles": ["sample_admin", "finance"],
                "action": "Setujui Bayar"}
    if st == "waiting_approval" and o.get("sample_payment_status") == "approved":   # G2-C — bayarnya beres, nilainya belum
        return {"step": "Persetujuan nilai pesanan", "roles": ["manager"], "action": "Setujui pesanan"}
    if st == "waiting_approval":
        return {"step": "Persetujuan pembayaran sample", "roles": ["sample_admin", "finance"], "action": "Setujui Bayar"}
    if st in ("approved", "reserved"):
        return {"step": "Diteruskan ke gudang untuk dipotong", "roles": ["sample_admin"], "action": "Teruskan ke Gudang"}
    if st in ("confirmed", "partially_picked", "picked", "packing", "packed"):
        return {"step": "Dipotong dari roll & disiapkan gudang", "roles": ["warehouse_admin", "warehouse"], "action": "Pantau"}
    return {"step": "Sampai ke pelanggan (bukti terima)", "roles": ["logistics", "warehouse_admin"], "action": "Pantau"}


def _age(ts: str, now: datetime) -> int:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return max(0, (now - dt).days)
    except (TypeError, ValueError):
        return 0


async def so_tracker(desk: str, actor: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    roles: Set[str] = DESK_ROLES.get(desk) or {actor.get("role") or ""}
    now = datetime.now(timezone.utc)
    sample_desk = desk == "sample_admin"
    # Meja Admin Sample melacak SO SAMPEL (dulu: SO roll biasa yang tak satu pun tahapnya milik Admin Sample).
    # Meja lain memuat SO biasa dan SOS (§5.6); tahap tiap baris mengikuti jenis pesanannya.
    q = {**scope, "status": {"$nin": CLOSED}}
    if sample_desk:
        q["order_type"] = "sample"
    proj = {"_id": 0, "id": 1, "order_number": 1, "number": 1, "customer_name": 1, "sales_name": 1,
            "status": 1, "verification": 1, "release": 1, "pending_approvals": 1, "grand_total": 1, "total_amount": 1, "paid_total": 1, "extra_billing_lines": 1,
            "required_approval_role": 1, "has_backorder": 1, "created_at": 1, "updated_at": 1, "entity_id": 1,
            "sample_payment_status": 1, "order_type": 1, "pay_hold": 1, "credit_hold": 1, "credit_hold_info.reasons": 1}
    rows: List[Dict[str, Any]] = []
    orders = await db.sales_orders.find(q, proj).to_list(5000)
    from services import dispatch_payment_gate as _gate
    holds = await _gate.holds_for_orders(o["id"] for o in orders if o.get("status") in SHIP_STAGES + PRE_GUDANG)
    from services import payment_report_service as _prs
    ada_lapor = {r["order_id"] for r in await db.payment_reports.find(
        {"order_id": {"$in": [o["id"] for o in orders if o.get("pay_hold")]},
         "status": {"$in": [_prs.MENUNGGU, _prs.MEMPROSES]}}, {"_id": 0, "order_id": 1}).to_list(5000)}
    for o in orders:
        ns = sample_next_step(o) if o.get("order_type") == "sample" else next_step(o, holds.get(o["id"]), o["id"] in ada_lapor)
        upd = o.get("updated_at") or o.get("created_at") or ""
        rows.append({
            "id": o["id"], "order_type": o.get("order_type") or "regular", "entity_id": o.get("entity_id", ""),
            "number": o.get("order_number") or o.get("number") or o["id"],
            "customer_name": o.get("customer_name") or "", "sales_name": o.get("sales_name") or "",
            "status": o.get("status"), "status_label": STATUS_LABEL.get(o.get("status") or "", o.get("status") or "-"),
            "next_step": ns["step"], "owner_roles": ns["roles"],
            "owner_label": " / ".join(ROLE_LABEL.get(r, r) for r in ns["roles"]),
            "can_act": bool(roles & set(ns["roles"])), "action": ns["action"],
            "grand_total": float(o.get("grand_total") or o.get("total_amount") or 0),
            "outstanding": round(max(sisa_tagihan(o), 0.0), 2),   # G7-L4 — Pantau Keuangan menampilkan sisa tagihan
            "created_at": o.get("created_at") or "", "updated_at": upd,
            "age_days": _age(o.get("created_at") or "", now), "idle_days": _age(upd, now),
        })
    rows.sort(key=lambda r: (not r["can_act"], r["updated_at"] or ""))
    return {"desk": desk, "rows": rows, "count": len(rows), "actionable": sum(r["can_act"] for r in rows),
            "generated_at": now.isoformat()}


def desk_for(desk: Optional[str]) -> str:
    return desk if desk in DESK_ROLES or desk == "me" else "me"
