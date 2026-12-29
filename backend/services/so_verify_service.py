"""FASE E-8 (E8.13) — **VERIFIKASI ADMINISTRATIF** pesanan oleh Admin Sales.

KENAPA BERKAS INI ADA (temuan A7 `ANALISIS_DOMAIN_SALES.md`)
==========================================================
Sampai E-7 hanya ada SATU gerbang sebelum pesanan boleh dikonfirmasi: **persetujuan
nilai** yang menuntut peran manajer. Akibatnya pekerjaan administratif rutin —
"alamat kirimnya lengkap? syarat bayarnya sudah dipilih? PPN-nya benar? pelanggan
minta faktur pajak tapi NPWP-nya kosong?" — menumpuk di meja manajer, sementara
tidak ada satu pun tempat yang mencatat siapa yang sudah MEMERIKSA kelengkapan itu.

Berkas ini memisahkan keduanya:

* **Verifikasi (Admin Sales)** — kelengkapan dokumen. Bukan cap stempel: bila ada
  cacat yang menghalangi (alamat/syarat bayar/isi pesanan) verifikasi **DITOLAK**
  dengan daftar yang bisa ditindak, bukan "gagal" telanjang.
* **Persetujuan (Manajer)** — nilai, kredit, harga khusus. Tidak disentuh di sini.

Hasil verifikasi menempel pada dokumen pesanannya (`sales_orders.verification`),
jadi TIDAK ada koleksi baru dan tidak ada yang perlu didaftarkan di
`ENTITY_REGISTRY.md`.
"""
from typing import Any, Dict, List, Optional

from db import db
from services import pintu_status
from core_utils import now_iso, safe_doc
from services.alamat_cetak import alamat_faktur
from services.customer_identity import kekurangan_alamat

#: Status pesanan yang masih pantas diverifikasi (belum jalan ke gudang).
VERIFIABLE_STATUSES = ("draft", "reserved", "waiting_stock", "waiting_approval", "approved")

#: Status pesanan yang sudah lewat titik verifikasi.
PAST_STATUSES = ("confirmed", "partially_picked", "picked", "partially_shipped",
                 "shipped", "done", "cancelled")

CONFIG_REQUIRE_VERIFY = "sales_admin.require_verification_before_confirm"


class VerifyError(Exception):
    """Kegagalan ber-alasan (dipetakan ke 409 oleh router)."""

    def __init__(self, message: str, checks: Optional[List[Dict[str, Any]]] = None):
        super().__init__(message)
        self.checks = checks or []


async def _config_bool(key: str, entity_id: str) -> bool:
    from services import config_resolver
    try:
        return bool(await config_resolver.value_of(key, {"entity_id": entity_id}))
    except Exception:  # noqa: BLE001 — config tak boleh menjatuhkan alur pesanan
        return False


def _periksa_alamat_kirim(order: Dict[str, Any]) -> Dict[str, Any]:
    """Baris "alamat": wajib hanya untuk pesanan yang dikirim (G2-A — ambil sendiri tidak butuh alamat)."""
    baris = {"id": "alamat", "label": "Alamat & penerima lengkap", "blocking": True, "ok": True, "detail": "Lengkap",
             "hint": "Surat jalan tanpa nama penerima & telepon membuat kurir menelepon sales."}
    from services import rencana_kirim as rk
    if rk.dipecah(order):      # P1-B — tiap kiriman punya alamatnya sendiri; dulu hanya alamat kepala pesanan yang diperiksa
        belum = [(i, kekurangan_alamat(r.get("alamat"))) for i, r in enumerate(rk.baca(order), 1) if r["cara"] != "ambil"]
        belum = [(i, k) for i, k in belum if k]
        return baris if not belum else {**baris, "ok": False, "detail": "Belum ada: " + "; ".join(f"kiriman {i} {', '.join(k)}" for i, k in belum),
                                        "hint": "Buka pesanannya, tekan Ubah di bagian kiriman, lalu lengkapi alamatnya."}
    if (order.get("fulfillment_method") or "kirim").strip().lower() == "ambil":
        return {**baris, "detail": "Ambil sendiri, tidak butuh alamat"}
    alamat = order.get("shipping_address") or {}
    kurang = kekurangan_alamat(alamat)
    if not kurang:
        return baris
    ada = any(str(alamat.get(k) or "").strip() for k in ("address", "city"))
    return {**baris, "ok": False, "detail": "Belum ada: " + ", ".join(kurang) if ada else "Belum ada alamat kirim",
            "hint": "Buka pesanannya, tekan Ubah Pesanan, lalu pilih atau tambah alamat kirim."}


async def build_checklist(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Daftar periksa kelengkapan — `blocking=True` berarti menghalangi verifikasi.

    Setiap baris memakai bahasa yang bisa ditindak petugas ("Isi nama penerima &
    telepon"), bukan nama kolom basis data.
    """
    checks: List[Dict[str, Any]] = [_periksa_alamat_kirim(order)]

    term = str(order.get("payment_term_code") or "").strip()
    checks.append({
        "id": "syarat_bayar", "label": "Syarat pembayaran dipilih", "blocking": True,
        "ok": bool(term),
        "detail": order.get("payment_term_name") or term or "Belum dipilih",
        "hint": "Tanpa syarat bayar, jatuh tempo & penagihan tidak bisa dihitung.",
    })

    items = order.get("items") or []
    # Pesanan yang SELURUHNYA backorder (mis. `SO-0009`) adalah keadaan sah di sistem
    # ini: barang dijanjikan dari PO yang sudah di jalan, barisnya belum dialokasikan.
    # Menghitung `items` saja membuat pesanan seperti itu MUSTAHIL diverifikasi
    # selamanya — dan pesanan itulah yang paling butuh diperiksa, karena dialah yang
    # akan menunggu barang. Karena itu baris backorder ikut dihitung sebagai isi.
    backorders = [b for b in (order.get("backorders") or [])
                  if float(b.get("backorder_qty") or 0) > 0]
    baris = len(items) + len(backorders)
    qty_ok = baris > 0 and all(float(it.get("quantity") or 0) > 0 for it in items)
    if items and backorders:
        detail_isi = f"{len(items)} baris + {len(backorders)} baris kurang stok"
    elif backorders:
        detail_isi = f"{len(backorders)} baris kurang stok (belum dialokasikan)"
    elif items:
        detail_isi = f"{len(items)} baris"
    else:
        detail_isi = "Belum ada item"
    checks.append({
        "id": "isi_pesanan", "label": "Isi pesanan wajar (ada item, jumlah > 0)",
        "blocking": True, "ok": qty_ok,
        "detail": detail_isi,
        "hint": "Pesanan tanpa baris tidak bisa dipenuhi gudang.",
    })

    is_pkp = order.get("is_pkp") is not False
    ppn = float(order.get("ppn_amount") or 0)
    nilai = float(order.get("net_subtotal") or order.get("total_amount") or 0)
    if is_pkp and nilai <= 0:
        # Belum ada nilai yang bisa dikenai pajak (pesanan murni backorder). Menandai
        # ini "PPN NOL — periksa mode PPN" adalah peringatan palsu: peringatan palsu
        # melatih petugas mengabaikan seluruh peringatan.
        checks.append({
            "id": "pajak", "label": "Perlakuan PPN sesuai status badan usaha",
            "blocking": False, "ok": True,
            "detail": "PKP · nilai pesanan belum terbentuk — PPN dihitung saat baris dialokasikan",
            "hint": "Salah perlakuan PPN baru ketahuan saat faktur pajak ditolak Coretax.",
        })
    else:
        pajak_ok = (ppn > 0) if is_pkp else (ppn == 0)
        checks.append({
            "id": "pajak", "label": "Perlakuan PPN sesuai status badan usaha",
            "blocking": False, "ok": pajak_ok,
            "detail": ("PKP · PPN " + ("terisi" if ppn > 0 else "NOL — periksa mode PPN"))
                      if is_pkp else
                      ("Non-PKP · PPN " + ("nol (benar)" if ppn == 0
                                           else "TERISI — seharusnya nol")),
            "hint": "Salah perlakuan PPN baru ketahuan saat faktur pajak ditolak Coretax.",
        })

    cust: Dict[str, Any] = {}
    if order.get("customer_id"):
        cust = safe_doc(await db.customers.find_one(      # CR-T1 — plafon tidak dibaca di sini
            {"id": order["customer_id"]}, {"_id": 0, "npwp": 1, "addresses": 1, "city": 1})) or {}
    npwp = str(cust.get("npwp") or "").strip()
    # G2-A — alamat tagih boleh menyusul: diberi tahu, tidak menahan. Syarat faktur pajak tidak berubah (baris di bawah).
    tagih = alamat_faktur(order, cust)
    checks.append({
        "id": "alamat_tagih", "label": "Alamat tagih untuk faktur", "blocking": False, "ok": tagih["lengkap"],
        "detail": tagih["alamat"] or "Belum ada alamat",
        "hint": "Faktur baru mencetak kotanya saja. Lengkapi di Alamat pelanggan.",
    })
    minta_faktur = bool(order.get("needs_tax_invoice"))
    checks.append({
        "id": "npwp", "label": "NPWP pelanggan (bila minta Faktur Pajak)",
        "blocking": False, "ok": (not minta_faktur) or bool(npwp),
        "detail": npwp or ("Pelanggan minta faktur tetapi NPWP kosong" if minta_faktur
                           else "Tidak diminta"),
        "hint": "Faktur pajak tanpa NPWP pembeli tidak bisa diunggah.",
    })

    hold = bool(order.get("credit_hold"))
    checks.append({
        "id": "kredit", "label": "Tidak tertahan batas kredit", "blocking": False,
        "ok": not hold,
        "detail": "Tertahan — butuh keputusan manajer" if hold else "Aman",
        "hint": "Penahanan kredit adalah keputusan manajer, bukan verifikasi Anda.",
    })
    return checks


def summarize(checks: List[Dict[str, Any]]) -> Dict[str, Any]:
    blokir = [c for c in checks if c["blocking"] and not c["ok"]]
    peringatan = [c for c in checks if not c["blocking"] and not c["ok"]]
    return {
        "blocking_gaps": [c["label"] for c in blokir],
        "warnings": [c["label"] for c in peringatan],
        "ready": not blokir,
        "checked": len(checks),
    }


async def order_preview(order: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan data pesanan untuk dialog verifikasi/pemenuhan.

    Checklist tanpa datanya membuat Admin memverifikasi buta — ringkasan ini
    menaruh pelanggan, alamat, termin, baris barang + kondisi stok, dan total
    di samping daftar periksa.
    """
    items = order.get("items") or []
    pids = list({it.get("product_id") for it in items if it.get("product_id")})
    stok: Dict[str, float] = {}
    if pids:
        # FIX-2 (B3a SSOT-4) — Tersedia PT pesanan menurut definisi tunggal (`stock_figures`, makloon dikurangi).
        from services.stock_figures import available_by_owner
        from services.fulfillment_decision_service import produk_bs
        ent, bs = order.get("entity_id") or "", produk_bs(order, pids)
        for ids, semua in (([p for p in pids if p not in bs], False), (sorted(bs), True)):   # baris BS justru memakai roll BS
            for (pid, owner), v in (await available_by_owner(ids, untuk_pesanan=True, semua_mutu=semua) if ids else {}).items():
                if owner == ent:
                    stok[pid] = round(stok.get(pid, 0.0) + float(v["qty"]), 4)

    rows = []
    for it in items:
        pid = it.get("product_id") or ""
        qty = float(it.get("quantity") or 0)
        avail = stok.get(pid, 0.0)
        rows.append({
            "product_id": pid,
            "product_name": it.get("product_name") or "",
            "sku": it.get("sku") or "",
            "quantity": qty,
            "unit": it.get("unit") or "",
            "price": float(it.get("price") or 0),
            "discount_percent": float(it.get("discount_percent") or 0),
            "line_total": float(it.get("line_total") or it.get("subtotal") or 0),
            "available_qty": avail,
            "stock_ok": avail + 0.0001 >= qty,
        })

    backs = [{"product_name": b.get("product_name") or "", "sku": b.get("sku") or "",
              "backorder_qty": float(b.get("backorder_qty") or 0), "unit": b.get("unit") or ""}
             for b in (order.get("backorders") or [])
             if float(b.get("backorder_qty") or 0) > 0]

    from services.rencana_kirim import semua_tujuan
    # Pesanan AMBIL SENDIRI: alamat kirim tidak relevan dan TIDAK dikirim ke layar (anti-bocor).
    is_pickup = (order.get("fulfillment_method") or "kirim").strip().lower() == "ambil"
    addr = {} if is_pickup else (order.get("shipping_address") or {})
    disc = float(order.get("discount_total") or 0)
    net = float(order.get("net_subtotal") or order.get("total_amount") or 0)
    gross = float(order.get("total_amount") or 0) or round(net + disc, 2)
    return {
        "customer_name": order.get("customer_name") or "",
        "customer_city": order.get("customer_city") or "",
        "fulfillment_method": "ambil" if is_pickup else "kirim",
        "pickup_date": (order.get("pickup_date") or "") if is_pickup else "",
        "shipping_address": {
            "recipient_name": addr.get("recipient_name") or "",
            "phone": addr.get("phone") or "",
            "address": addr.get("address") or "",
            "city": addr.get("city") or "",
        },
        # P1-B — semua kiriman pesanan ini, bukan hanya alamat yang pertama
        "kiriman": semua_tujuan(order),
        "payment_term": order.get("payment_term_name") or order.get("payment_term_code") or "",
        "created_at": order.get("created_at") or "",
        "sales_name": order.get("sales_name") or "",
        "notes": order.get("notes") or "",
        "status": order.get("status") or "",
        "items": rows,
        "backorders": backs,
        # Keputusan pemilik K-03 (26 Okt) — rincian sama dengan PDF SO & detail pesanan: Subtotal (bruto) · Diskon ·
        # DPP (harga sebelum PPN) · DPP nilai lain (11/12) · PPN · Total (termasuk PPN). Dulu layar menulis
        # "Subtotal" = net_subtotal (SUDAH dipotong diskon) lalu "Diskon" lagi → diskon tampak terpotong dua kali.
        "totals": {
            "gross_subtotal": gross,   # Σ harga × qty, sebelum diskon
            "net_subtotal": net,
            "discount_total": disc,
            "dpp": float(order.get("dpp") or 0),
            # None = dokumen lama tanpa bendera → layar mengenali dari DPP ≈ 11/12 (utils/taxBreakdown).
            "dpp_nilai_lain": (bool(order["dpp_nilai_lain"]) if order.get("dpp_nilai_lain") is not None else None),
            "ppn_mode": order.get("ppn_mode") or "excluded",
            "ppn_amount": float(order.get("ppn_amount") or 0),
            "ppn_rate": float(order.get("ppn_rate") or 0),
            "grand_total": float(order.get("grand_total") or 0),
            "is_pkp": order.get("is_pkp") is not False,
        },
    }


async def preview(order: Dict[str, Any]) -> Dict[str, Any]:
    """Pratinjau daftar periksa (read-only) — dipakai dialog sebelum menekan Verifikasi."""
    checks = await build_checklist(order)
    return {
        "order_id": order.get("id"), "order_number": order.get("number"),
        "status": order.get("status"),
        "verifiable": order.get("status") in VERIFIABLE_STATUSES,
        "verification": order.get("verification") or None,
        "order_preview": await order_preview(order),
        "checks": checks, **summarize(checks),
    }


async def verify(order: Dict[str, Any], actor: Dict[str, Any], note: str = "") -> Dict[str, Any]:
    """Tandai pesanan TERVERIFIKASI secara administratif.

    Menolak (VerifyError) bila masih ada cacat yang menghalangi — verifikasi yang
    selalu berhasil sama saja dengan tidak ada verifikasi.
    """
    if order.get("status") in PAST_STATUSES:
        raise VerifyError(
            f"Pesanan {order.get('number')} sudah melewati tahap verifikasi "
            f"(status sekarang: {order.get('status')}).")
    checks = await build_checklist(order)
    ringkas = summarize(checks)
    if not ringkas["ready"]:
        raise VerifyError(
            "Belum bisa diverifikasi — lengkapi dulu: " + " · ".join(ringkas["blocking_gaps"]),
            checks)

    rec = {
        "status": "verified",
        "by": actor.get("name", ""),
        "by_id": actor.get("id", ""),
        "by_role": actor.get("role", ""),
        "at": now_iso(),
        "note": (note or "").strip()[:400],
        "warnings": ringkas["warnings"],
        "checks": [{"id": c["id"], "label": c["label"], "ok": c["ok"], "detail": c["detail"]}
                   for c in checks],
    }
    await pintu_status.tulis(
        "sales_orders", {"id": order["id"]},
        {"$set": {"verification": rec, "updated_at": now_iso()},
         "$push": {"status_history": {"status": order.get("status"),
                                      "stage": "verified_by_sales_admin",
                                      "timestamp": rec["at"], "user": rec["by"],
                                      "note": "Kelengkapan administratif diverifikasi"}}},
        hanya_dari={"status": order.get("status"), "verification.at": (order.get("verification") or {}).get("at")})
    return {"order_id": order["id"], "order_number": order.get("number"),
            "status": order.get("status"),   # layar memilih langkah berikutnya (ajukan / konfirmasi)
            "verification": rec, **ringkas}


async def assert_ready_to_confirm(order: Dict[str, Any]) -> None:
    """Gerbang verifikasi sebelum Konfirmasi SO (config, bawaan HIDUP sejak audit
    training 2026-06 · T1 — dokumen training menjanjikan gerbang ini).

    Pemilik tetap bisa mematikannya di Pusat Pengaturan → Persetujuan & Ambang
    kapan pun tanpa deploy (per badan usaha atau global).
    """
    if (order.get("verification") or {}).get("status") == "verified":
        return
    if not await _config_bool(CONFIG_REQUIRE_VERIFY, order.get("entity_id") or ""):
        return
    from fastapi import HTTPException
    raise HTTPException(
        status_code=409,
        detail=("Verifikasi kelengkapan dulu (alamat · syarat bayar · isi pesanan) "
                "sebelum pesanan ini dikonfirmasi — buka Meja Admin Sales → "
                "antrean “Perlu diverifikasi”."))
