"""F4 — SSOT Status SO 2-level: STAGE (induk, linear) + SUB-STATUS (anak, kontekstual).

Prinsip (KEPUTUSAN OWNER §2):
- STAGE linear: Reserved → Approved → Confirmed → Picked → Shipped → Delivered (+ Cancelled).
- SUB-STATUS: alasan "kenapa berhenti di sini" (boleh kosong / >1).
- ADDITIVE & TIDAK MENGUBAH transisi: `status` lama tetap SSOT transisi; `stage`+`sub_status`
  adalah field TURUNAN dari `status` + konteks (backorder, approval). Aman & idempotent.

Perubahan kunci: SO yang SUDAH di-approve tetapi masih kurang stok berhenti di stage **APPROVED**,
bukan Confirmed — order naik ke Confirmed hanya saat stok benar-benar siap.

Fase 4 · R8 (keputusan pemilik #2, 26 Okt 2026) — "Backorder"/"Menunggu stok" = SO berstatus `waiting_stock` SAJA
(`menunggu_stok`). SO tahap lain yang masih bersisa kurang stok = `sebagian_menunggu_stok` ("Sebagian menunggu
stok"), sama dengan `alert_ops_service.BACKORDER_STATUS` & `features/orders/soStatusView.hasPartialBackorder`.
"""
from typing import Any, Dict, List, Tuple

# Stage (induk)
STAGE_RESERVED = "Reserved"
STAGE_APPROVED = "Approved"
STAGE_CONFIRMED = "Confirmed"
STAGE_PICKED = "Picked"
STAGE_SHIPPED = "Shipped"
STAGE_DELIVERED = "Delivered"
STAGE_CANCELLED = "Cancelled"

# Urutan linear (untuk timeline & perbandingan progres). Cancelled di luar jalur.
STAGE_FLOW: List[str] = [
    STAGE_RESERVED, STAGE_APPROVED, STAGE_CONFIRMED,
    STAGE_PICKED, STAGE_SHIPPED, STAGE_DELIVERED,
]
VALID_STAGES = set(STAGE_FLOW) | {STAGE_CANCELLED}

# R8 (keputusan pemilik #2) — dua sub-status stok: seluruhnya menunggu (status `waiting_stock`) vs sisa di tahap lain.
# G5-C — keduanya berlabel "Pending" (barangnya belum ada); kodenya tetap supaya data lama terbaca.
SUB_BACKORDER = "menunggu_stok"
SUB_PARTIAL_STOCK = "sebagian_menunggu_stok"
SUB_DILEPAS = "barang_dilepas"   # PP-28 — pesanan draf lama yang barangnya sudah dilepas


def sudah_diverifikasi(order: Dict[str, Any]) -> bool:
    """Admin Sales sudah memeriksa pesanan ini (atau pesanannya lahir dari Pesanan Khusus yang sudah diperiksa)."""
    v = (order or {}).get("verification")
    return bool((order or {}).get("admin_verified")) or (isinstance(v, dict) and v.get("status") == "verified")


def _approval_subs(order: Dict[str, Any]) -> List[str]:
    """Sub-status alasan approval. F4 (fondasi): approval berbasis NILAI.
    F5 akan merinci harga/kredit/nilai lewat `pending_approvals`."""
    subs: List[str] = []
    for pa in (order.get("pending_approvals") or []):
        if pa.get("status") == "pending":
            t = pa.get("type")
            subs.append({
                "nilai": "menunggu_approval_nilai",
                "kredit": "menunggu_approval_kredit",
                "special_price": "menunggu_approval_harga",
                "makloon": "menunggu_approval_makloon",
                # Cek UI UAT v3 (S12) — sample berbayar dulu tampil "Menunggu approval nilai".
                "pembayaran_sampel": "menunggu_persetujuan_bayar_sample",
            }.get(t, "menunggu_approval_nilai"))
    if not subs and order.get("required_approval_role"):
        subs.append("menunggu_approval_nilai")
    return subs or ["menunggu_validasi"]


#: CR-T3 — status yang tidak lagi diberi sub-status "Tahan kredit" (selesai / batal / terkirim penuh).
TANPA_TAHAN = {"cancelled", "expired", "done", "delivered", "shipped", "dispatched"}


#: LB-T2 — pesanan disetujui yang wajib bayar dulu dan belum dibayar (`pay_hold`, `services/pay_hold_service.py`).
SUB_MENUNGGU_BAYAR = "menunggu_bayar"


def derive_stage_substatus(order: Dict[str, Any]) -> Tuple[str, List[str]]:
    """Petakan `status` (+ konteks) → (stage, [sub_status]). Pure function. CR-T3 — `credit_hold: true` mendahulukan
    sub-status `tahan_kredit` ("Tahan kredit") selama pesanan belum selesai/terkirim penuh. LB-T2 — `pay_hold` pada
    pesanan `approved` → `menunggu_bayar` ("Menunggu bayar") menggantikan "Stok siap — bisa di-confirm"."""
    stage, subs = _derive_dasar(order)
    o = order or {}
    # C5 — tugas gudangnya menunggu bayar (sisa pesanan yang stoknya baru tiba, pesanan khusus yang barangnya sudah diterima)
    tugas_menunggu = "bayar" in ((o.get("tugas_tertahan") or {}).get("sebab") or []) and o.get("status") not in TANPA_TAHAN
    if (o.get("pay_hold") and o.get("status") == "approved") or tugas_menunggu:
        subs = [SUB_MENUNGGU_BAYAR, *[s for s in subs if s not in (SUB_MENUNGGU_BAYAR, "siap_confirm")]]
    if o.get("credit_hold") and (o.get("status") or "reserved") not in TANPA_TAHAN:
        return stage, ["tahan_kredit", *[s for s in subs if s not in ("tahan_kredit", "siap_confirm")]]   # C5 — ditahan ≠ "bisa di-confirm"
    return stage, subs


def _tanpa_barang(o: Dict[str, Any]) -> bool:
    """Tidak ada satu roll pun yang ditahan. Bacaan yang tidak memuat pembagiannya (`allocations`) tidak menyimpulkan apa pun."""
    return "allocations" in o and not any(float(a.get("quantity") or 0) > 0.001 for a in o.get("allocations") or [])


def _derive_dasar(order: Dict[str, Any]) -> Tuple[str, List[str]]:
    o = order or {}
    status = o.get("status") or "reserved"
    # KN-D14 — baris backorder yang sudah `fulfilled` tidak dihapus dari daftar, jadi
    # daftar tidak kosong BUKAN bukti masih menunggu stok: hitung yang sisa qty-nya > 0.
    has_bo = bool(o.get("has_backorder")) or any(
        float(b.get("backorder_qty", 0) or 0) > 0.001 and b.get("status") != "fulfilled"
        for b in (o.get("backorders") or []))
    appr_required = bool(o.get("approval_required"))

    if status == "cancelled":
        return STAGE_CANCELLED, ["dibatalkan"]
    if status == "expired":
        return STAGE_CANCELLED, ["kedaluwarsa"]
    if status in ("done", "delivered"):
        return STAGE_DELIVERED, []
    if status == "shipped":
        return STAGE_SHIPPED, []
    if status == "dispatched":
        # Status warisan pra-F4 — dokumen lama yang memakainya sudah DIKIRIM;
        # tanpa pemetaan ini ia jatuh ke fallback Reserved dan pill-nya berbohong.
        return STAGE_SHIPPED, []
    # Trial 22 Okt (E4) — SO yang sudah jalan di gudang tetapi masih punya sisa backorder diberi tanda.
    # R8 — tanda itu "Sebagian menunggu stok"; "Menunggu stok" (backorder) hanya untuk status `waiting_stock`.
    bo_sub = [SUB_PARTIAL_STOCK] if has_bo else []
    if status == "partially_shipped":
        return STAGE_SHIPPED, ["sebagian_dikirim", *bo_sub]
    if status == "picked":
        return STAGE_PICKED, ["siap_kirim"]
    if status == "partially_picked":
        return STAGE_PICKED, ["sebagian_dipick", *bo_sub]
    if status == "confirmed":
        return STAGE_CONFIRMED, ["siap_pick", *bo_sub]
    if status == "approved" and has_bo and _tanpa_barang(o):
        return STAGE_APPROVED, [SUB_BACKORDER]   # PP-28 — tidak ada satu roll pun yang ditahan: Pending seluruhnya, bukan sebagian
    if status == "approved":
        # SO yang sudah di-approve tetapi kurang stok BERHENTI di Approved (R8: sebagian menunggu stok).
        return (STAGE_APPROVED, [SUB_PARTIAL_STOCK]) if has_bo else (STAGE_APPROVED, ["siap_confirm"])
    if status == "waiting_approval":
        return STAGE_RESERVED, _approval_subs(o)
    if status == "waiting_stock":
        # Pure backorder pra-approval — masih di Reserved. SATU-SATUNYA "Menunggu stok (backorder)".
        return STAGE_RESERVED, [SUB_BACKORDER]
    if status == "draft":   # PP-28 — pesanan lama dari "Lepas reservasi": dulu tertulis "Siap disahkan" padahal barangnya sudah dilepas
        return STAGE_RESERVED, [SUB_DILEPAS]
    if status == "reserved":
        # F5 — bila ada pending_approvals (harga/kredit/nilai) → tampilkan alasannya.
        if any(p.get("status") == "pending" for p in (o.get("pending_approvals") or [])):
            return STAGE_RESERVED, _approval_subs(o)
        belum = appr_required and not sudah_diverifikasi(o)   # G5-C — yang sudah diperiksa tidak disebut "belum"
        return STAGE_RESERVED, ["menunggu_validasi" if belum else "siap_disahkan"]
    # fallback aman
    return STAGE_RESERVED, []


def read_sub_status(order: Dict[str, Any]) -> List[str]:
    """R8 — `sub_status` TERSIMPAN untuk dibaca layar. Dokumen yang diturunkan sebelum keputusan pemilik #2 bisa
    menyimpan `menunggu_stok` untuk SO tahap lain (mis. Dikirim sebagian) → dibaca `sebagian_menunggu_stok`.
    Data tidak diubah; tulisan berikutnya (`stage_fields`) sudah memakai kunci baru."""
    o = order or {}
    subs = o.get("sub_status")
    if not isinstance(subs, list):
        return derive_stage_substatus(o)[1]
    status = o.get("status")
    if status == "reserved" and "menunggu_validasi" in subs and sudah_diverifikasi(o):
        subs = ["siap_disahkan" if k == "menunggu_validasi" else k for k in subs]   # G5-C — tersimpan sebelum diperiksa
    if status == "draft":
        return [SUB_DILEPAS]
    if not status or status == "waiting_stock" or (status == "approved" and _tanpa_barang(o)):
        return list(subs)
    out: List[str] = []
    for k in subs:
        k = SUB_PARTIAL_STOCK if k == SUB_BACKORDER else k
        if k not in out:
            out.append(k)
    return out


def stage_fields(order: Dict[str, Any]) -> Dict[str, Any]:
    """Kembalikan dict `{stage, sub_status}` untuk di-$set ke dokumen SO."""
    stage, sub = derive_stage_substatus(order)
    return {"stage": stage, "sub_status": sub}


def stage_index(stage: str) -> int:
    try:
        return STAGE_FLOW.index(stage)
    except ValueError:
        return -1


# Label manusiawi (dipakai juga sebagai referensi FE / dokumentasi).
SUBSTATUS_LABELS: Dict[str, str] = {
    "menunggu_validasi": "Belum diverifikasi Admin Sales",
    "menunggu_approval_nilai": "Menunggu approval nilai",
    "menunggu_approval_kredit": "Menunggu approval kredit",
    "menunggu_approval_harga": "Menunggu approval harga khusus",
    "menunggu_approval_makloon": "Menunggu approval stok cadangan makloon",
    "menunggu_persetujuan_bayar_sample": "Menunggu persetujuan bayar sample (Finance/Admin Sample)",
    "siap_disahkan": "Siap disahkan",
    "menunggu_stok": "Pending (menunggu barang)",          # status `waiting_stock` (R8), atau disetujui tanpa satu roll pun (PP-28)
    "sebagian_menunggu_stok": "Sebagian Pending",          # SO tahap lain yang masih bersisa kurang stok (R8)
    "barang_dilepas": "Barangnya sudah dilepas",           # draf lama; Pesan ulang barangnya di rincian pesanan (PP-28)
    "siap_confirm": "Stok siap — bisa di-confirm",
    "siap_pick": "Siap pick (gudang)",
    "sedang_pick": "Sedang dipick",
    "sebagian_dipick": "Sebagian dipick",
    "siap_kirim": "Siap kirim",
    "sebagian_dikirim": "Sebagian dikirim",
    "dibatalkan": "Dibatalkan",
    "kedaluwarsa": "Kedaluwarsa",
    "tahan_kredit": "Tahan kredit",   # CR-T3 — gerbang kredit menahan pesanan (`credit_hold`)
    "menunggu_bayar": "Menunggu bayar",   # LB-T2 — wajib bayar dulu, menunggu pembayaran dicek Finance (`pay_hold`)
}


async def backfill_so_status(database) -> Dict[str, int]:
    """Backfill `stage`+`sub_status` ke SEMUA sales_orders (idempotent, additive).
    Tidak menyentuh `status`. Return statistik {updated, total, invalid}."""
    orders = await database.sales_orders.find(
        {}, {"_id": 0, "id": 1, "status": 1, "has_backorder": 1, "backorders": 1, "credit_hold": 1, "pay_hold": 1, "tugas_tertahan": 1,
             "approval_required": 1, "required_approval_role": 1, "pending_approvals": 1, "verification.status": 1,
             "admin_verified": 1, "allocations.quantity": 1}
    ).to_list(None)
    updated = 0
    invalid = 0
    for o in orders:
        sf = stage_fields(o)
        if sf["stage"] not in VALID_STAGES:
            invalid += 1
            continue
        await database.sales_orders.update_one({"id": o["id"]}, {"$set": sf})
        updated += 1
    return {"updated": updated, "total": len(orders), "invalid": invalid}


#: PP-28 — jalan maju dan jalan batal tiap keadaan pesanan. Tiap jalan = (nama tombol atau kejadiannya, pintunya "berkas:fungsi atau konstanta",
#: keadaan berikutnya). Pesanan tidak boleh berada di keadaan tanpa salah satunya: dulu "Lepas reservasi" membuat draf yang tidak bisa dijalankan
#: dari mana pun. Diperiksa `scripts/guardrails/verify_jalan_pesanan.py` (INV-JALAN-PESANAN-01): keadaannya sama dengan kamus status, pintunya
#: ada dan benar-benar menerima keadaan itu, dan dari mana pun bisa sampai ke selesai. `petunjuk` = kalimat di pesan penolakan.
_BATAL = ("Batal", "services/so_cancel_service.py:CANCEL_BLOCKED", "cancelled")
_TUTUP = ("Tutup sisa", "services/so_close_remaining_service.py:STATUS_BOLEH", "shipped")
_ULANG = ("Pesan ulang barangnya", "services/lepas_reservasi.py:bisa_dipesan_ulang", "reserved")
_PERIKSA = ("Periksa & lepas ke gudang", "services/so_release_service.py:OPEN_FOR_REVIEW", "confirmed")
_GUDANG = "services/fulfillment_status.py:_recompute_so_status"
JALAN: Dict[str, Dict[str, Any]] = {
    "draft": {"maju": (_ULANG,), "batal": (_BATAL,),
              "petunjuk": "Barangnya sudah dilepas. Tekan Pesan ulang barangnya di rincian pesanan, atau batalkan pesanannya."},
    "reserved": {"maju": (_PERIKSA,), "batal": (_BATAL,),
                 "petunjuk": "Ajukan untuk disetujui, lepas rollnya, atau batalkan pesanannya."},
    "waiting_approval": {"maju": (("Setujui", "routers/so_approvals.py:_apply_decision", "approved"), _PERIKSA), "batal": (_BATAL,),
                         "petunjuk": "Menunggu persetujuan admin/manager — setujui atau tolak dari Pusat Persetujuan."},
    "waiting_stock": {"maju": (("Barangnya datang", "services/backorder_service.py:ACTIVE", "reserved"), _ULANG), "batal": (_BATAL,),
                      "petunjuk": "Pesanan ini Pending: menunggu barang datang. Akan otomatis lanjut saat barang masuk."},
    "approved": {"maju": (_PERIKSA,), "batal": (_BATAL,),
                 "petunjuk": "Lepas pesanannya ke gudang saat barangnya sudah ditahan."},
    "confirmed": {"maju": (("Ambil di gudang", _GUDANG, "picked"),), "batal": (_BATAL,),
                  "petunjuk": "Proses pengambilan barang (pick) di gudang."},
    "partially_picked": {"maju": (("Ambil di gudang", _GUDANG, "picked"),), "batal": (_BATAL,),
                         "petunjuk": "Lanjutkan pick sisa barang, lalu kirim."},
    "picked": {"maju": (("Berangkatkan", _GUDANG, "shipped"),), "batal": (_BATAL,),
               "petunjuk": "Kirim barang (dispatch) untuk membuat Surat Jalan."},
    "partially_shipped": {"maju": (("Berangkatkan", _GUDANG, "shipped"),), "batal": (_TUTUP,),
                          "petunjuk": "Lanjutkan pengiriman sisa barang."},
    "shipped": {"maju": (("Bukti terima", "services/so_delivery_service.py:complete_if_all_pod", "done"),),
                "batal": (("Batalkan surat jalan", "services/batal_sj.py:batalkan", ""),),
                "petunjuk": "Tandai diterima customer untuk menyelesaikan pesanan."},
}
_PETUNJUK_AKHIR = {
    "done": "Pesanan sudah selesai (terkirim & diterima).", "delivered": "Pesanan sudah selesai (terkirim & diterima).",
    "cancelled": "Pesanan sudah dibatalkan.",
    "expired": "Masa tahannya sudah lewat dan barangnya sudah dilepas. Buat pesanan baru bila masih diperlukan.",
}


def allowed_action_hint(status: str) -> str:
    """Bug poin 14 — petunjuk aksi relevan per status (dipakai pesan 409 yang memandu)."""
    return (JALAN.get(status) or {}).get("petunjuk") or _PETUNJUK_AKHIR.get(
        status, "Periksa kembali tahap pesanan sebelum menjalankan aksi ini.")
