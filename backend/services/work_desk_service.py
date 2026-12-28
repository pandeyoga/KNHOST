"""FASE E-8 (E8.7/E8.15/E8.20) — **MEJA KERJA BERBASIS ANTREAN** (Admin Sales & Finance).

KENAPA BERKAS INI ADA
=====================
Temuan A9 (`ANALISIS_DOMAIN_SALES.md`): keputusan yang harus diambil Admin Sales
tersebar di **lima layar milik domain lain** (Pembelian, Gudang, Keuangan, CRM,
Antar Entitas). Orang yang seharusnya menjaga alur pesanan justru harus berkeliling
menu untuk tahu "apa yang menunggu saya hari ini" — dan karena tidak ada satu tempat
yang menghitungnya, pekerjaan basi tanpa ada yang sadar.

Yang dibangun di sini **bukan mesin baru**: seluruh angka diambil dari mesin yang
sudah terbukti (papan pending SO, backorder, retur, permintaan internal, pengingat
penagihan, selisih bayar, denda). Modul ini hanya **menyusunnya jadi antrean kerja**
dengan satu tindakan jelas per baris.

DUA MEJA, SESUAI KEPUTUSAN PEMILIK (E8.10b#2)
---------------------------------------------
* **Meja Admin Sales** (8 antrean) — alur pesanan: verifikasi → konfirmasi → dokumen
  → pemenuhan → retur → permintaan internal. **Faktur pajak & uang masuk TIDAK di
  sini** (itu Finance) supaya pemisahan tugas terlihat di layar, bukan cuma di izin.
* **Meja Finance** (5 antrean) — uang masuk & pajak keluaran: faktur pajak siap
  terbit, uang masuk perlu dicatat, selisih bayar, denda perlu diterbitkan, jatuh tempo.

Tiap baris membawa: konteks pelanggan · nilai · **umur (hari)** · tindakan tunggal.
Umur dipakai sebagai isyarat SLA: makin tua, makin merah di layar.
"""
import asyncio
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db import db
from core_utils import now_iso, safe_doc
from services import kelompok_antrean
from services.book_date import hari_ini

#: Label Indonesia untuk kode yang dulu tampil mentah di baris meja (masukan pemilik 16 Nov: "Shipped", "printing").
REQUEST_TYPE_LABEL = {"printing": "Printing", "labdip": "Labdip", "handfeel": "Handfeel", "proofing": "Proofing"}
_TARGET_LABEL = {"motif": "Motif", "pattern": "Pattern / Pola", "artwork": "Artwork Printing"}

ROW_LIMIT = 200   # G5-D — antreannya dibaca utuh supaya `count`/`total_value` benar di data besar; yang dikirim tetap ≤ 200.
# cek UI UAT v3: dulu 60 & count ikut terpotong → dokumen terbaru tak terlihat, angka menyesatkan
#: Antrean yang sedang dibuka di Meja Peran (`?antrean=<id>`): barisnya dikirim sampai `BARIS_UTUH`, supaya cari, saringan, dan
#: halamannya mencakup semua pekerjaan antrean itu. Antrean lain tetap ≤ `ROW_LIMIT`.
ANTREAN_UTUH: ContextVar[str] = ContextVar("antrean_utuh", default="")
BARIS_UTUH = 5000

# ── Status pesanan per tahap alur ────────────────────────────────────────────
STATUS_DOKUMEN = ("confirmed", "partially_picked", "picked", "partially_shipped", "shipped")
STATUS_PAJAK_LAYAK = ("confirmed", "partially_picked", "picked", "partially_shipped",
                      "shipped", "done")
RETUR_ANTREAN = ("pending_approval", "approved", "pending_process", "quarantine")
PIN_ANTREAN = ("draft", "submitted", "open", "pending")

# Keputusan pemilik K-03 (26 Okt) — kolom nilai antrean SO/PO = total dokumen TERMASUK PPN (grand_total), diberi label
# tegas seperti Meja Saya (`role_desk_service.TOTAL_LABEL`), Pusat Dokumen & PDF. Dulu berlabel generik "Nilai".
TOTAL_LABEL = "Total (termasuk PPN)"


def _doc_total(d: Dict[str, Any]) -> float:
    """Nilai dokumen SO/PO untuk antrean = `grand_total` (setelah diskon, TERMASUK PPN). Dokumen lama tanpa
    `grand_total` → `total_amount`/`total`. Dulu `grand_total or total_amount`: dokumen bernilai 0 (diskon 100%)
    jatuh ke nilai BRUTO."""
    g = d.get("grand_total")
    if g is not None:
        return float(g or 0)
    return float(d.get("total_amount") or d.get("total") or 0)


def _age_days(iso: Optional[str]) -> int:
    if not iso:
        return 0
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if not t.tzinfo:
            t = t.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - t).days)
    except Exception:  # noqa: BLE001
        return 0


def _q(scope: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(scope or {})
    out.update(extra)
    return out


async def return_claim_values(returns: List[Dict[str, Any]]) -> Dict[str, float]:
    """F-17 (uji pra-UAT 2026-10-21) — nilai retur pelanggan = Σ qty klaim × harga transaksi baris SO-nya.
    Dokumen retur tidak menyimpan nilai (dulu antrean memakai `total_refund`/`total_amount` yang tidak pernah
    diisi → Rp0). Harga = harga satuan baris SO untuk produk itu (sebelum PPN); `total_refund` tetap menang bila ada."""
    # Audit pola Lurik (23 Okt, uji layar) — qty retur dalam SATUAN DASAR (yard/kg); dulu dikali harga baris SO
    # per satuan pesanan (mis. per meter) → antrean Manajer/Finance/Admin Sales menulis nilai ±9% lebih besar.
    from services.harga_berlaku import harga_banyak, harga_item
    prices = await harga_banyak([r.get("order_id") or "" for r in returns])
    out: Dict[str, float] = {}
    for r in returns:
        if float(r.get("total_refund") or 0) > 0:
            out[r["id"]] = float(r["total_refund"])
            continue
        total = 0.0
        for it in r.get("items") or []:
            qty = float(it.get("quantity_returned") or it.get("quantity") or it.get("qty") or 0)
            price = float(it.get("price") or it.get("unit_price") or harga_item(prices.get(r.get("order_id") or "") or {}, it))
            total += qty * price
        out[r["id"]] = round(total, 2)
    return out


def _harga_per_satuan(p: Dict[str, Any]) -> str:
    """Biaya → harga final pesanan khusus per SATUAN PESANAN (tersimpan per satuan dasar; G1-H X1-04)."""
    faktor = float(p.get("unit_factor") or 1)
    biaya, final = (float(p.get(k) or 0) * faktor for k in ("cost_price", "final_unit_price"))
    return (f"{'biaya' if p.get('cost_kind') == 'makloon' else 'kontrak'} Rp {biaya:,.0f} → "
            f"final Rp {final:,.0f}/{p.get('unit', 'meter')}")


def _row(*, ref_type: str, ref_id: str, number: str, title: str, subtitle: str = "",
         value: Optional[float] = 0.0, age_days: int = 0, badge: str = "",
         action: str = "", action_kind: str = "open", extra: Optional[Dict[str, Any]] = None,
         at: Any = "", entity_id: str = "", age_kind: str = "wait") -> Dict[str, Any]:
    """`at` (M31, pemilik 16 Nov) — waktu masuk antrean (tanggal yang sama dengan dasar `age_days`); baris kartu meja
    menulis "menunggu n hari · masuk {tanggal}" alih-alih perkiraan.
    MEJA-1 — `entity_id` = PT dokumen (lencana PT di layar); `age_kind` = "wait" (menunggu sejak `at`) atau
    "overdue" (lewat jatuh tempo: `at` = tanggal jatuh tempo, `age_days` = hari telat)."""
    # 12-CC-03 — `value=None` = baris TANPA nilai (bukan Rp 0); tidak dijumlah di `_queue`, layar menulis kosong.
    return {"ref_type": ref_type, "ref_id": ref_id, "number": number, "title": title,
            "subtitle": subtitle, "value": None if value is None else round(float(value or 0), 2),
            "age_days": int(age_days), "badge": badge,
            "action": action, "action_kind": action_kind,
            "entity_id": entity_id or "", "age_kind": age_kind,
            **({"at": at.isoformat() if hasattr(at, "isoformat") else str(at)} if at else {}), **(extra or {})}


async def _tanpa_sisa_pembulatan(tagih: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris penagihan tanpa sisa yang hanya pembulatan (mis. Rp 1): tidak ada gunanya menagih pelanggan untuk itu.

    Batasnya pengaturan yang sudah ada, `finance.rounding_tolerance_rupiah` ("Selisih yang dianggap pembulatan"). Piutangnya
    sendiri tidak berubah dan tetap terbaca di layar Piutang; hanya daftar kerja Meja Admin Sales yang tidak menagihnya.
    """
    from services.nilai_pengaturan import nilai
    batas = {e: float(await nilai("finance.rounding_tolerance_rupiah", e)) for e in {r.get("entity_id") or "" for r in tagih}}
    return [r for r in tagih if float(r.get("outstanding") or 0) > batas[r.get("entity_id") or ""]]


def _kurang_campur(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pesanan yang kurangnya lebih dari satu satuan ("120 yard · 5 kg"): jumlahnya tidak digabung menjadi satu angka."""
    per: Dict[str, float] = {}
    for ln in lines:
        per[ln.get("unit") or ""] = round(per.get(ln.get("unit") or "", 0.0) + float(ln.get("backorder_qty") or 0), 2)
    if len(per) < 2:
        return {}
    from services.special_order_status import angka
    return {"per_satuan": per, "value_text": " · ".join(f"{angka(n)} {u}".strip() for u, n in per.items())}


def _queue(qid: str, label: str, hint: str, rows: List[Dict[str, Any]], *,
           action_label: str = "", owner: str = "sales_admin",
           value_kind: str = "money", value_label: str = "Nilai", total: bool = True) -> Dict[str, Any]:
    """Bungkus satu antrean + ringkasannya.

    `value_kind` ada karena tidak semua antrean menghitung RUPIAH: antrean
    "Perlu dipenuhi" menghitung **jumlah barang yang kurang** (yard/meter). Tanpa
    penanda ini layar akan menuliskan `Rp 200` untuk 200 yard — angka yang salah
    arti, dan jenis kekeliruan yang membuat pengguna berhenti percaya pada ringkasan.

    12-NM-03 — antrean `count` TIDAK membawa nilai uang: nilai tiap baris dipaksa 0 (layar tidak menampilkannya, tetapi
    muatan jaringan tidak boleh memuat nominal yang tak ditampilkan). 12-CC-02 — `total=False` untuk antrean yang
    isinya tidak sebanding (harga satuan lintas produk, retur jual + beli): `total_value` = None ("tanpa total").
    """
    n_rows = len(rows)
    if value_kind == "count":
        rows = [{**r, "value": 0.0} for r in rows]
    total_value = (round(sum(r["value"] or 0 for r in rows), 2) if total else None)
    oldest = max([r["age_days"] for r in rows], default=0)
    per_satuan: Dict[str, float] = {}
    if value_kind == "qty":   # yard dan kg tidak dijumlahkan; dihitung di sini supaya baris di luar batas ikut
        for r in rows:
            for u, n in (r.get("per_satuan") or {r.get("unit") or "": float(r["value"] or 0)}).items():
                per_satuan[u] = round(per_satuan.get(u, 0.0) + n, 2)
    if owner in kelompok_antrean.NAMA_MEJA:   # Meja Peran: yang paling lama menunggu di atas (U13), dan yang terpotong selalu yang terbaru
        rows = sorted(rows, key=lambda r: (r.get("age_kind") != "overdue", -int(r["age_days"] or 0)))
    batas = BARIS_UTUH if qid == ANTREAN_UTUH.get() else ROW_LIMIT
    rows = [r for r in rows if not r.get("_hitung")][:batas]   # G5-D — baris `_hitung` tanpa rincian, hanya ikut dihitung di atas
    return {
        "id": qid, "label": label, "hint": hint, "owner": owner,
        # `count`/`total_value` = SELURUH antrean; `shown` = baris yang dikirim (dibatasi ROW_LIMIT, tertua dulu).
        "count": n_rows, "shown": len(rows),
        "total_value": total_value,
        "value_kind": value_kind, "value_label": value_label, **({"per_satuan": per_satuan} if per_satuan else {}),
        "oldest_age_days": oldest,
        "action_label": action_label,
        "rows": rows,
    }


#: G2-D (4a, audit 05-A2-10) — jendela pengingat tagih Meja Admin Sales & Meja Keuangan: lewat jatuh tempo + yang jatuh
#: tempo ≤ n hari lagi (`ar.collection_horizon_days`, bawaan 30; satu angka grup — meja lintas PT).
K_JENDELA_TAGIH = "ar.collection_horizon_days"
#: G2-D (audit 12-CC-05) — warna umur baris kartu antrean (`DeskQueueCard`): ≥ merah hari (atau lewat jatuh tempo) merah,
#: ≥ jingga hari jingga. Satu angka grup.
K_UMUR_JINGGA, K_UMUR_MERAH = "desk.umur_jingga_hari", "desk.umur_merah_hari"
#: G2-D (audit 05-A2-10) — antrean "Hutang jatuh tempo" Meja Keuangan: lewat atau ≤ n hari lagi = pengingat hutang
#: jatuh tempo `notif.ap_due_soon_days` PT dokumen (bawaan 7; sama dengan kartu pemasok).
K_HUTANG_JATUH_TEMPO = "notif.ap_due_soon_days"


async def jendela_tagih() -> int:
    from services.nilai_pengaturan import nilai
    return int(await nilai(K_JENDELA_TAGIH, ""))


async def cap_warna_umur(payload: Dict[str, Any]) -> Dict[str, Any]:
    """G2-D — cap `age_tone` ("danger" · "warning" · "") di tiap baris antrean meja dari `desk.umur_jingga_hari` /
    `desk.umur_merah_hari` (bawaan 3 / 7 = aturan layar sebelum G2-D). Layar memakai cap ini; meja yang tidak lewat
    pembantu ini memakai aturan bawaan yang sama di layar."""
    from services.nilai_pengaturan import nilai
    jingga, merah = int(await nilai(K_UMUR_JINGGA, "")), int(await nilai(K_UMUR_MERAH, ""))
    for q in (payload or {}).get("queues") or []:
        for r in q.get("rows") or []:
            d = int(r.get("age_days") or 0)
            r["age_tone"] = ("danger" if r.get("age_kind") == "overdue" or d >= merah
                             else "warning" if d >= jingga else "")
    return payload


#: G2-C2 (12-IZ-06) — antrean yang barisnya DIPRATINJAU sebagai pesanan lewat `order_id` (bukan `ref_id`): sama dengan
#: kunci `queue:<id>` di `frontend/src/features/desks/deskPanels.js` `DESK_DOC_OF`.
PRATINJAU_SO_LEWAT_ORDER_ID = ("uang_masuk", "bayar_sebelum_kirim", "lapor_bayar", "mutasi_berkode")


async def tandai_pratinjau(queues: List[Dict[str, Any]], actor: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """G2-C2 (12-IZ-06) — `can_preview` per baris untuk pelaku bercakupan data terbatas ("milik sendiri"/"tim").

    Aturannya = aturan endpoint baca pratinjaunya, tidak ditulis ulang: pesanan → `sales_ownership.owns` (pagar
    `GET /sales-orders/{id}`); permintaan desain → penerima tugas ∈ `owner_ids` (pagar `routers/design_requests.
    _get_guarded`). Baris yang pratinjaunya pasti ditolak → `can_preview=false` (layar memakai panel umum, tanpa
    panggilan 403). Pelaku bercakupan "semua" → bidang tidak ditulis (tanpa kueri tambahan)."""
    from services.data_scope import own_scoped, owner_ids_now
    if not actor or not own_scoped(actor):
        return queues

    def so_of(q: Dict[str, Any], r: Dict[str, Any]) -> str:
        if r.get("ref_type") == "sales_order":
            return str(r.get("ref_id") or "")
        return str(r.get("order_id") or "") if q.get("id") in PRATINJAU_SO_LEWAT_ORDER_ID else ""

    so_ids = {so_of(q, r) for q in queues for r in q.get("rows") or []} - {""}
    dr_ids = {r.get("ref_id") for q in queues for r in q.get("rows") or [] if r.get("ref_type") == "design_request"}
    from services import sales_ownership
    so = {d["id"]: d async for d in db.sales_orders.find(
        {"id": {"$in": list(so_ids)}}, {"_id": 0, "id": 1, "created_by": 1, "sales_id": 1, "sales_team": 1})} if so_ids else {}
    dr = {d["id"]: d.get("assigned_to") async for d in db.design_requests.find(
        {"id": {"$in": list(dr_ids - {None, ""})}}, {"_id": 0, "id": 1, "assigned_to": 1})} if dr_ids else {}
    penerima = set(owner_ids_now(actor) or [actor.get("id", "")])
    for q in queues:
        for r in q.get("rows") or []:
            sid = so_of(q, r)
            if sid:
                r["can_preview"] = bool(so.get(sid)) and sales_ownership.owns(so[sid], actor)
            elif r.get("ref_type") == "design_request":
                r["can_preview"] = dr.get(r.get("ref_id")) in penerima
    return queues


def _lines_of(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """MEJA-3 (R6) — satu aturan baris barang untuk pratinjau/pop-up meja: `quantity` + `unit` = satuan jual pesanan
    (pasangan yang sama dengan Faktur Komersial), BUKAN `base_quantity`/`base_unit`. `warehouse` = nama gudang unik
    (urutan muncul) dari alokasi + gudang barang, digabung ", "; kosong bila tak ada."""
    out: List[Dict[str, Any]] = []
    for it in order.get("items") or []:
        names: List[str] = []
        for n in [a.get("warehouse_name") for a in (it.get("allocations") or [])] + [it.get("warehouse_name")]:
            if n and n not in names:
                names.append(n)
        out.append({"product_name": it.get("product_name") or "", "sku": it.get("sku") or "",
                    "quantity": float(it.get("quantity") or 0), "unit": it.get("unit") or "",
                    "warehouse": ", ".join(names)})
    return out


async def _order_lines_by_id(order_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Satu kueri `sales_orders` untuk barang banyak pesanan → `_lines_of`."""
    if not order_ids:
        return {}
    docs = await db.sales_orders.find({"id": {"$in": list(order_ids)}}, {"_id": 0, "id": 1, "items": 1}).to_list(len(order_ids) + 50)
    return {d["id"]: _lines_of(d) for d in docs}


def _so_extra(o: Dict[str, Any]) -> Dict[str, Any]:
    """MEJA-3 — isian baris pesanan untuk pratinjau konfirmasi (sales · kota · batas booking)."""
    return {"sales_name": o.get("sales_name") or "", "customer_city": o.get("customer_city") or "",
            "booking_until": o.get("reservation_expires_at") or ""}


async def _orders(scope: Dict[str, Any], statuses, *, verified: Optional[bool] = None,
                  saring: Optional[Dict[str, Any]] = None, kolom: Optional[tuple] = None) -> List[Dict[str, Any]]:
    """`kolom` (G5-D) = hanya kolom ini yang dibaca, untuk antrean yang dihitung semuanya tetapi tampil sebagian."""
    flt = _q(scope, {"status": {"$in": list(statuses)}, "order_type": {"$ne": "sample"}, **(saring or {})})
    rows = await db.sales_orders.find(flt, {"_id": 0, **{k: 1 for k in kolom}} if kolom else {
        "_id": 0, "id": 1, "number": 1, "customer_name": 1, "customer_city": 1,
        "grand_total": 1, "total_amount": 1, "created_at": 1, "status": 1, "stage": 1,
        "sales_name": 1, "verification": 1, "entity_id": 1, "is_pkp": 1, "ppn_amount": 1,
        "payment_status": 1, "pending_approvals": 1, "required_approval_role": 1,
        "release": 1, "has_backorder": 1, "reservation_expires_at": 1, "dpp": 1, "customer_id": 1, "pay_hold": 1,
    }).sort("created_at", 1).to_list(None)
    out = []
    for o in rows:
        ver = ((o.get("verification") or {}).get("status") == "verified")
        if verified is True and not ver:
            continue
        if verified is False and ver:
            continue
        out.append(safe_doc(o))
    return out


# ═══════════════════════════════════════════════════════════════════════════
# MEJA ADMIN SALES
# ═══════════════════════════════════════════════════════════════════════════
async def sales_admin_desk(actor: Dict[str, Any], scope: Dict[str, Any],
                           entity_ids: List[str], perms: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`perms` (izin pelaku) — G2-C2 (12-IZ-02): antrean disaring di server menurut tabel `desk_queue_access`
    (`None` = tanpa saringan, untuk pemanggil internal/uji lama)."""
    queues: List[Dict[str, Any]] = []

    # Trial 22 Okt (E8, keputusan pemilik) — SATU langkah Admin Sales: "Periksa & lepas ke gudang". Dulu tiga antrean
    # beruntun (Perlu diverifikasi → Terverifikasi-ajukan → Siap dikonfirmasi) untuk pesanan yang sama. Id antrean lama
    # dipertahankan supaya pemanggil (HP, POC) tidak putus; isinya mengikuti alur baru (`so_release_service`).
    from services import so_release_service as _rel
    terbuka = await _orders(scope, _rel.OPEN_FOR_REVIEW)
    belum = [o for o in terbuka if not (o.get("release") or {}).get("requested")]
    sudah = [o for o in terbuka if (o.get("release") or {}).get("requested")]

    def _ket(o: Dict[str, Any]) -> str:
        w = _rel.release_state(o)["waiting"]
        if not w and o.get("has_backorder"):
            return "siap dilepas · sebagian Pending (sisa menyusul saat barang datang)"
        return {"acc": "menunggu ACC Manajer", "ditolak": "harga khusus DITOLAK — menunggu sales",
                "stok": "kurang stok — putuskan pemenuhan",
                "bayar": "menunggu bayar (dicek Finance)",
                "kredit": "pelanggan menunggak, menunggu bayar atau izin Finance"}.get(w, "siap dilepas")   # C5

    # 1 — perlu diperiksa & dilepas
    queues.append(_queue(
        "perlu_verifikasi", "Perlu diperiksa & dilepas ke gudang",
        "Satu langkah: periksa kelengkapan (alamat · syarat bayar · PPN · NPWP) lalu lepas ke gudang. Yang masih "
        "menunggu ACC Manajer dilepas otomatis sesudah ACC.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"],
              title=o.get("customer_name", "—"),
              subtitle=f"{o.get('customer_city') or '—'} · {o.get('sales_name') or '—'} · {_ket(o)}",
              value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge=o.get("stage") or o.get("status"),
              action="Periksa & lepas", action_kind="verify",
              extra=_so_extra(o), entity_id=o.get("entity_id", "")) for o in belum],
        action_label="Periksa & lepas", value_label=TOTAL_LABEL))

    # 2 — ditahan Admin Sales ("Tahan dulu") → tombol Lepas ke gudang
    # LB-T6 — pesanan yang menunggu bayar (dicek Finance) belum "siap dilepas": bolanya di Finance, bukan di sini.
    tahan = [o for o in sudah if (o.get("release") or {}).get("hold")
             and _rel.release_state(o)["waiting"] not in ("bayar", "kredit")]
    baris_tahan = await _order_lines_by_id([o["id"] for o in tahan])
    queues.append(_queue(
        "siap_dikonfirmasi", "Ditahan — siap dilepas",
        "Sudah diperiksa tetapi ditahan Admin Sales (mis. pelanggan minta tunda). Tekan Lepas ke gudang bila sudah boleh.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"],
              title=o.get("customer_name", "—"), subtitle=f"Ditahan {(o.get('release') or {}).get('by') or ''} · {_ket(o)}",
              value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="ditahan",
              action="Lepas ke gudang", action_kind="release",
              extra={**_so_extra(o), "order_lines": baris_tahan.get(o["id"], [])}, entity_id=o.get("entity_id", "")) for o in tahan],
        action_label="Lepas ke gudang", value_label=TOTAL_LABEL))

    # 3 — sudah diperiksa, menunggu keputusan manajer → dilepas otomatis sesudah ACC (memantau)
    tunggu = [o for o in sudah if not (o.get("release") or {}).get("hold")
              and _rel.release_state(o)["waiting"] == "acc"]
    queues.append(_queue(
        "menunggu_manajer", "Menunggu keputusan manajer",
        "Sudah diperiksa. Nilai · harga khusus diputus manajer; pesanan dilepas ke gudang OTOMATIS sesudah ACC.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"],
              title=o.get("customer_name", "—"),
              subtitle="Sudah diperiksa · dilepas otomatis sesudah ACC",
              value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="menunggu ACC",
              action="Lihat", action_kind="open",
              extra=_so_extra(o), entity_id=o.get("entity_id", "")) for o in tunggu],
        action_label="Lihat", value_label=TOTAL_LABEL))

    # 4 — siap cetak Surat Jalan / Invoice
    dok = await _orders(scope, STATUS_DOKUMEN)
    queues.append(_queue(
        "siap_cetak_dokumen", "Siap cetak Surat Jalan / Invoice",
        "Dokumen pengiriman & tagihan untuk pesanan yang sudah dikonfirmasi.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"],
              # Masukan 16 Nov — dulu subtitle = kode tahap mentah berbahasa Inggris ("Shipped") yang mengulang
              # lencana; kini kota · sales penanggung jawab.
              title=o.get("customer_name", "—"),
              subtitle=" · ".join(x for x in (o.get("customer_city"), o.get("sales_name")) if x),
              value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge=o.get("status"),
              action="Cetak", action_kind="print", extra=_so_extra(o), entity_id=o.get("entity_id", "")) for o in dok],
        action_label="Cetak", value_label=TOTAL_LABEL))

    # 5 — perlu dipenuhi (kurang stok) → TIGA tombol keputusan pemenuhan (US16)
    from services import stock_bucket_service as sbs
    pend = await sbs.pending_so_board(dict(scope or {}))
    per_order: Dict[str, Dict[str, Any]] = {}
    for b in pend:
        cur = per_order.setdefault(b["order_id"], {
            "order_number": b["order_number"], "customer_name": b.get("customer_name", "—"),
            "lines": [], "created_at": b.get("created_at"), "coverage": "covered",
            "entity_id": b.get("owner_entity_id") or b.get("entity_id", "")})
        cur["lines"].append(b)
        if b.get("coverage") != "covered":
            cur["coverage"] = b.get("coverage") or "partial"
    for oid in await _fully_decided(list(per_order)):
        per_order.pop(oid, None)
    queues.append(_queue(
        "perlu_dipenuhi", "Perlu dipenuhi (kurang stok)",
        "Pilih SATU: ambil dari PT lain · reorder ke supplier · tahan untuk barang masuk.",
        [_row(ref_type="sales_order", ref_id=oid, number=v["order_number"],
              title=v["customer_name"],
              subtitle=" · ".join(f"{ln['product_name']} kurang "
                                  f"{ln['backorder_qty']:g} {ln['unit']}"
                                  for ln in v["lines"]),
              value=sum(float(ln.get("backorder_qty") or 0) for ln in v["lines"]),
              age_days=_age_days(v.get("created_at")), at=v.get("created_at"),
              badge=v["coverage"], action="Putuskan pemenuhan", action_kind="fulfill",
              extra={"lines": v["lines"], "unit": (v["lines"][0].get("unit") if v["lines"] else ""),
                     **_kurang_campur(v["lines"])}, entity_id=v.get("entity_id", ""))
         for oid, v in per_order.items()],
        action_label="Putuskan pemenuhan",
        # Yang dijumlahkan di sini JUMLAH BARANG yang kurang, bukan rupiah.
        value_kind="qty", value_label="Kurang"))

    # 6 — jatuh tempo & pengingat (Admin Sales memantau SELURUH pelanggan)
    from services.customer_service import collection_reminders
    tagih = await collection_reminders(actor, days_ahead=await jendela_tagih(),
                                       entity_id=entity_ids[0] if len(entity_ids) == 1 else None,
                                       entity_ids=entity_ids)
    tagih = await _tanpa_sisa_pembulatan(tagih)
    queues.append(_queue(
        "jatuh_tempo", "Jatuh tempo & pengingat",
        "Tagihan lewat/nyaris jatuh tempo. Pencatatan uangnya di Meja Keuangan.",
        [_row(ref_type="sales_order", ref_id=r["order_id"], number=r["order_number"],
              title=r.get("customer_name", "—"),
              subtitle=(f"lewat {r['days_late']} hari" if r.get("overdue")
                        else f"jatuh tempo {abs(r['days_late'])} hari lagi"),
              value=r.get("outstanding") or 0,
              age_days=max(0, int(r.get("days_late") or 0)),
              at=(r.get("due_date") or "") if r.get("overdue") else "",
              age_kind="overdue" if r.get("overdue") else "wait",
              badge=("sudah diingatkan" if r.get("reminded") else "lewat" if r.get("overdue") else "segera"),
              action="Follow-up", action_kind="open", entity_id=r.get("entity_id", ""),
              # Meja gelombang 2 (Task 8) — meja menukar aksi jadi "Catat sudah diingatkan" hanya bila belum `reminded`
              # (tindak lanjut ≤ 7 hari, sama dengan layar penagihan & Meja Keuangan).
              extra={"customer_id": r.get("customer_id", ""), "order_id": r.get("order_id"),
                     "reminded": bool(r.get("reminded"))}) for r in tagih],
        action_label="Follow-up"))

    # UAT 24 Okt (P14) — pelanggan tanpa sales penanggung jawab. Sejak sales hanya melihat pelanggannya sendiri,
    # pelanggan seperti ini tidak bisa dipilih sales mana pun (kecuali walk-in PT) → Admin Sales wajib menetapkan.
    # G2-B (KB-0, 11-D-08) — + pelanggan yang sales penanggung jawabnya sudah NONAKTIF (keluar): checkout menolak tim
    # berisi sales nonaktif (`sales_order_helpers.tim_pesanan`), jadi Admin Sales wajib menetapkan sales aktif.
    nonaktif = {u["id"]: u.get("name") or "" async for u in db.users.find(
        {"status": {"$ne": "active"}}, {"_id": 0, "id": 1, "name": 1})}
    tanpa = await db.customers.find(
        {"$and": [{k: v for k, v in dict(scope or {}).items() if k in ("entity_id", "$or")},
                  {"shared_walk_in": {"$ne": True}}, {"status": {"$nin": ["inactive", "nonaktif", "merged"]}},   # PLG-T11 — digabung tidak antre
                  {"$or": [{"assigned_sales_id": {"$in": [None, ""]},
                            "$or": [{"sales_team": {"$exists": False}}, {"sales_team": {"$size": 0}}]},
                           {"assigned_sales_id": {"$in": sorted(nonaktif)}},
                           # putaran 1 (b2-I2) — anggota tim pelanggan (PIC/co-sales) nonaktif juga ditolak checkout
                           {"sales_team.sales_id": {"$in": sorted(nonaktif)}}]}]},
        {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "created_at": 1, "entity_id": 1,
         "assigned_sales_id": 1, "sales_team": 1}).sort("created_at", 1).to_list(None)

    def _keluar(c: Dict[str, Any]) -> List[str]:
        ids = [c.get("assigned_sales_id") or "", *[m.get("sales_id") or "" for m in c.get("sales_team") or []]]
        return [nonaktif.get(i) or i for i in dict.fromkeys(ids) if i in nonaktif]

    def _sub(c: Dict[str, Any]) -> str:
        kota = c.get("city") or "—"
        keluar = _keluar(c)
        return f"Sales {', '.join(keluar)} nonaktif · {kota}" if keluar else kota

    queues.append(_queue(
        "pelanggan_tanpa_sales", "Pelanggan tanpa sales aktif",
        "Pelanggan tanpa sales penanggung jawab, atau yang salesnya sudah nonaktif. Tetapkan sales aktif di data "
        "pelanggan supaya bisa dipesan.",
        [_row(ref_type="customer", ref_id=c["id"], number=c.get("code") or "—", title=c.get("name", "—"),
              subtitle=_sub(c), value=1, age_days=_age_days(c.get("created_at")), at=c.get("created_at"),
              badge="sales nonaktif" if _keluar(c) else "tanpa sales",
              action="Tetapkan sales", action_kind="open", entity_id=c.get("entity_id", "")) for c in tanpa],
        action_label="Tetapkan sales", value_kind="qty", value_label="Pelanggan"))

    # 7 — retur menunggu proses dokumen (diajukan sales, diproses Admin Sales)
    ret = await db.sales_returns.find(   # RQC-T10 — retur qc2 `approved` = menunggu Finance (Meja Keuangan), bukan dokumen
        _q(scope, {"status": {"$in": list(RETUR_ANTREAN)}, "$nor": [{"flow": "qc2", "status": "approved"}]}),
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "order_number": 1,
         "status": 1, "created_at": 1, "total_refund": 1, "items": 1, "return_type": 1, "order_id": 1, "entity_id": 1}
    ).sort("created_at", 1).to_list(None)
    ret_value = await return_claim_values(ret)   # F-17 — dulu Rp0
    queues.append(_queue(
        "retur", "Retur menunggu proses dokumen",
        "Sales mengajukan, Anda memproses dokumennya. Persetujuan akhir tetap manajer.",
        [_row(ref_type="sales_return", ref_id=r["id"], number=r.get("number", "—"),
              title=r.get("customer_name", "—"),
              subtitle=f"atas {r.get('order_number') or '—'} · {len(r.get('items') or [])} baris",
              value=ret_value.get(r["id"], 0.0), age_days=_age_days(r.get("created_at")), at=r.get("created_at"),
              badge=r.get("status", ""), action="Proses", action_kind="open", entity_id=r.get("entity_id", ""))
         for r in map(safe_doc, ret)],
        action_label="Proses"))

    # Cek UI UAT v3 (S15) — retur tukar barang sudah Store Credit tapi pesanan pengganti belum dibuat (dulu tak ada antrean).
    # G6-C — syaratnya `return_state.menunggu_pengganti`, sama dengan `return_replacement_service.create`.
    from services import return_state as _rst
    tukar = [r for r in await db.sales_returns.find(
        {"$and": [dict(scope or {}), _rst.SARING_MENUNGGU_PENGGANTI]},
        {"_id": 0}).sort("updated_at", 1).to_list(None) if _rst.menunggu_pengganti(r)]
    tukar_val = await return_claim_values(tukar) if tukar else {}
    queues.append(_queue(
        "retur_tukar", "Retur tukar — buat pesanan pengganti",
        "Finance sudah memutus barangnya ditukar: buat pesanan pengganti di panel \"Pesanan pengganti\".",
        [_row(ref_type="sales_return", ref_id=r["id"], number=r.get("number", "—"), title=r.get("customer_name", "—"),
              subtitle=f"atas {r.get('order_number') or '—'}", value=tukar_val.get(r["id"], 0.0),
              age_days=_age_days(r.get("updated_at") or r.get("created_at")), at=r.get("updated_at") or r.get("created_at"), badge="tukar barang",
              action="Buat pengganti", action_kind="open", entity_id=r.get("entity_id", "")) for r in tukar],
        action_label="Buat pengganti"))

    # G6-C — uang retur bisa keluar sebelum barangnya kembali: barang yang belum tiba di gudang selalu ada yang diingatkan.
    from services import return_qc2_desk as _rqd
    queues.append(_queue(
        "retur_belum_kembali", "Barang retur belum kembali", _rqd.HINT_BELUM_KEMBALI,
        await _rqd.not_back_rows(scope), action_label="Buka", value_kind="count", value_label="Retur"))

    # 8 — permintaan internal dari sales (E8.8) → jadikan transaksi antar-PT
    pin = await db.internal_requests.find(
        _q(scope, {"status": {"$in": list(PIN_ANTREAN)}}),
        {"_id": 0, "id": 1, "number": 1, "reason": 1, "status": 1, "created_at": 1,
         "est_value": 1, "est_value_basis": 1, "items": 1, "requested_by_name": 1, "source_order_number": 1, "entity_id": 1}
    ).sort("created_at", 1).to_list(None)
    from services import internal_request_service as _irs
    pin = await _irs.saji(pin)   # P1-E — taksiran = harga jual × jumlah, juga untuk dokumen lama
    queues.append(_queue(
        "permintaan_internal", "Permintaan internal dari sales",
        "Sales meminta barang dari PT lain — Anda yang memilih sumbernya & mengesahkan.",
        [_row(ref_type="internal_request", ref_id=r["id"], number=r.get("number", "—"),
              title=r.get("reason") or "—",
              subtitle=(f"untuk {r.get('source_order_number')}" if r.get("source_order_number")
                        else f"{len(r.get('items') or [])} barang"),
              value=r.get("est_value") or 0, age_days=_age_days(r.get("created_at")), at=r.get("created_at"),
              badge=r.get("status", ""), action="Tindak", action_kind="open", entity_id=r.get("entity_id", ""))
         for r in map(safe_doc, pin)],
        action_label="Tindak"))

    # Fase 4 OD — pesanan khusus yang butuh tindakan Admin Sales (ACC pelanggan · kunci harga · siap kirim).
    from dependencies import has_permission as _has_perm
    boleh_biaya_od = await _has_perm(actor or {}, "od_pricing", "view_cost")
    try:
        from services import special_order_phase2 as _p2
        od_rows = await _p2.desk_rows(scope)
    except Exception:  # noqa: BLE001
        od_rows = {"acc_pelanggan": [], "kunci_harga": [], "siap_kirim": []}
    queues.append(_queue(
        "od_acc_pelanggan", "Pesanan khusus — menunggu ACC pelanggan",
        "Sample sudah diputus pemenang. Hubungi pelanggan, catat ACC / revisi / tolak + bukti di rincian OD.",
        [_row(ref_type="special_order", ref_id=o["id"], number=o.get("number", "—"), title=o.get("customer_name", "—"),
              subtitle=f"{', '.join(REQUEST_TYPE_LABEL.get(t, t) for t in (o.get('request_types') or []))} · sample {((o.get('basis') or {}).get('sample') or {}).get('number') or ((o.get('basis') or {}).get('design') or {}).get('code') or '—'}",
              value=o["nilai"]["grand_total"], age_days=_age_days(o.get("updated_at")), at=o.get("updated_at"), badge="ACC pelanggan",
              action="Catat ACC", action_kind="open", entity_id=o.get("entity_id", "")) for o in od_rows["acc_pelanggan"]],
        action_label="Catat ACC"))
    queues.append(_queue(
        "od_kunci_harga", "Pesanan khusus — perlu kunci harga",
        "Pelanggan sudah ACC. Tetapkan margin & kunci harga final → PR/PO lahir otomatis untuk item yang jalurnya "
        "sudah jelas; sisanya MD memilih jalur di Meja MD.",
        [_row(ref_type="special_order", ref_id=o["id"], number=o.get("number", "—"), title=o.get("customer_name", "—"),
              # 12-CC-01 — harga kontrak (HPP OD) hanya untuk pemegang `od_pricing.view_cost` (izin yang sama dengan
              # penyaring biaya OD `od_pricing_service`); selain itu subjudul tanpa angka biaya.
              subtitle=(_harga_per_satuan(o.get("pricing_preview") or {})
                        if boleh_biaya_od and float((o.get("pricing_preview") or {}).get("cost_price") or 0) > 0
                        else f"{len([i for i in o.get('items') or [] if i.get('status') != 'cancelled']) or 1} item · harga per item di rincian OD"),
              value=(o.get("pricing_preview") or {}).get("total") or 0, age_days=_age_days(o.get("customer_decision_at") or o.get("updated_at")), at=o.get("customer_decision_at") or o.get("updated_at"),
              badge="Kunci harga", action="Kunci harga", action_kind="open", entity_id=o.get("entity_id", "")) for o in od_rows["kunci_harga"]],
        action_label="Kunci harga"))
    if od_rows["siap_kirim"]:
        queues.append(_queue(
            "od_siap_kirim", "Pesanan khusus — barang siap, pengiriman belum disiapkan",
            "PO sudah diterima gudang tetapi Surat Jalan belum lahir. Buka OD → 'Siapkan pengiriman'.",
            [_row(ref_type="special_order", ref_id=o["id"], number=o.get("number", "—"), title=o.get("customer_name", "—"),
                  subtitle=o.get("shipping_error") or "SO belum dikonversi", value=o["nilai"]["grand_total"],
                  age_days=_age_days(o.get("updated_at")), at=o.get("updated_at"), badge="Siap kirim", action="Siapkan", action_kind="open", entity_id=o.get("entity_id", "")) for o in od_rows["siap_kirim"]],
            action_label="Siapkan"))

    # Trial 22 Okt (E10) — harga khusus DITOLAK pada pesanan yang sudah diperiksa: keputusan di tangan sales (ajukan
    # harga lain · lanjut harga normal · batalkan). Admin Sales memantau; pesanan dilepas otomatis begitu beres.
    tolak = [o for o in sudah if _rel.release_state(o)["waiting"] == "ditolak"]
    queues.append(_queue(
        "harga_ditolak", "Harga khusus ditolak — menunggu sales",
        "Sales memilih: ajukan harga lain · lanjut harga normal · batalkan. Sesudah itu pesanan lanjut otomatis.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"], title=o.get("customer_name", "—"),
              subtitle=f"Sales {o.get('sales_name') or '—'}", value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="ditolak", action="Lihat", action_kind="open",
              extra=_so_extra(o), entity_id=o.get("entity_id", "")) for o in tolak],
        action_label="Lihat", value_label=TOTAL_LABEL))

    from services import customer_desk_queues as _cdq   # PLB-T6 — kasus pelanggan di meja
    queues.append(_queue(
        "toko_tanpa_belanja", "Toko tanpa belanja — menunggu keputusan",
        "Toko yang lewat batas hari tanpa belanja. Putuskan: pertahankan, pindah sales/PT, atau lepas.",
        await _cdq.baris_toko_tanpa_belanja(scope), action_label="Putuskan", value_kind="qty", value_label="Toko"))
    queues.append(_queue(
        "permintaan_pegang", "Permintaan pegang toko lepas",
        "Sales mengajukan diri memegang toko yang belum punya pemegang. Setujui atau tolak.",
        await _cdq.baris_permintaan_pegang(scope), action_label="Putuskan", value_kind="qty", value_label="Permintaan"))
    queues.append(_queue(
        "verifikasi_toko", "Verifikasi toko menunggu keputusan",
        "Sales mengirim foto depan toko dan lokasinya. Periksa lalu setujui atau tolak.",
        await _cdq.baris_verifikasi_toko(scope), action_label="Putuskan", value_kind="qty", value_label="Toko"))
    if perms is not None:
        from services import desk_queue_access as _dqa
        queues = _dqa.saring("sales_admin", queues, perms)
    queues = await tandai_pratinjau(queues, actor)   # G2-C2 (12-IZ-06)
    return {"desk": "sales_admin", "desk_label": "Meja Admin Sales",
            "generated_at": now_iso(), "entity_ids": entity_ids,
            "queues": queues,
            "totals": {"open_items": sum(q["count"] for q in queues)},
            "not_my_desk": ["Faktur Pajak keluaran", "Pencatatan uang masuk (kwitansi AR)",
                            "Keputusan selisih bayar"]}


# ═══════════════════════════════════════════════════════════════════════════
# MEJA FINANCE
# ═══════════════════════════════════════════════════════════════════════════
async def opname_kas_queue(entity_ids: List[str]) -> Dict[str, Any]:
    """Antrean "Opname kas jatuh tempo" — SATU pembangun untuk Meja Keuangan dan Meja Saya (G3-A, keputusan pemilik
    M43 a: antrean kasir muncul di Meja Saya siapa pun yang memegang izin kasnya). Saringan izin di pemanggil
    (`desk_queue_access`: `cash.create` + `cash.view`)."""
    # Kas & Bank 3 (C3, §5.3) — rekening tunai yang opnamenya jatuh tempo (`kas.opname_*_hari`), dihitung sejak fitur
    # aktif dan hanya rekening yang punya kas sesudah itu (`cash_count_service.jatuh_tempo`).
    from services import cash_count_service as _ccs
    from services.cash_ledger import CASH_TYPE_LABEL as _LABEL_KAS
    opk_rows = []
    for j in await _ccs.jatuh_tempo(entity_ids):
        acc, akhir = j["account"], j.get("opname_terakhir") or {}
        jenis = {"kas_besar": "Kas besar"}.get(j["cash_type"]) or _LABEL_KAS.get(j["cash_type"], j["cash_type"])
        opk_rows.append(_row(
            ref_type="bank_account", ref_id=acc["id"], number=acc.get("name") or acc["id"], title=jenis,
            # G2-fix putaran 5 — saldo buku berubah sesudah opname terakhir yang diputus → kalimat hitung ulang.
            subtitle=j.get("hitung_ulang") or (
                f"opname terakhir {akhir.get('number') or ''} · tiap {j['jarak_hari']} hari" if akhir
                else f"belum pernah diopname · tiap {j['jarak_hari']} hari"),
            value=j["saldo_buku"], age_days=j["hari_lewat"], at=j["jatuh_tempo"], age_kind="overdue",
            badge="lewat", action="Opname", action_kind="open", entity_id=acc.get("entity_id", ""),
            extra={"account_id": acc["id"], "cash_type": j["cash_type"], "jarak_hari": j["jarak_hari"],
                   "jatuh_tempo": j["jatuh_tempo"], "opname_terakhir_id": akhir.get("id") or "",
                   "opname_terakhir_nomor": akhir.get("number") or "",
                   "opname_terakhir_pada": akhir.get("dihitung_pada") or ""}))
    return _queue(
        "opname_kas_jatuh_tempo", "Opname kas jatuh tempo",
        "Rekening tunai yang sudah waktunya dihitung fisik: kasir tiap hari, kas kecil dan kas besar tunai tiap minggu "
        "(jarak diatur di Pengaturan › Bank & uang yang nyangkut › Opname kas).",
        opk_rows, action_label="Opname", owner="finance", value_label="Saldo buku")


async def _pt_faktur_per_pesanan(scope: Dict[str, Any], entity_ids: List[str], value_of: Any) -> Optional[Dict[str, Any]]:
    """G5-D — cakupan antrean "Siap terbitkan Faktur Pajak": PT di `entity_ids` yang fakturnya terbit per pesanan
    (`tax.pemicu_faktur`) dan punya pesanan ber-PPN. None = tidak ada."""
    pt, batas = [], (scope or {}).get("entity_id")
    boleh = {batas} if isinstance(batas, str) else set((batas or {}).get("$in") or entity_ids or [])
    for eid in [e for e in entity_ids or [] if e in boleh]:   # `entity_ids` bisa lebih luas dari cakupan pesanan (orang gudang)
        if await db.sales_orders.find_one({"entity_id": eid, "ppn_amount": {"$gt": 0}}, {"_id": 0, "id": 1}) and \
                str(await value_of("tax.pemicu_faktur", {"entity_id": eid})) == "pesanan":
            pt.append(eid)
    return {**scope, "entity_id": {"$in": pt}} if pt else None


# G5-D — Meja Keuangan dibaca per bagian yang saling bebas, bersamaan (`finance_desk`): dulu ±90 bacaan antre satu per satu.
async def _keu_pajak(scope: Dict[str, Any], entity_ids: List[str]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # 1 — siap terbitkan Faktur Pajak: pesanan layak pajak yang belum ber-faktur aktif
    # TX-T2 (K-32) — PT berpemicu `surat_jalan` tidak menerbitkan per pesanan (draf lahir per surat jalan di Faktur
    # Keluaran); tombol "Terbitkan" di sini akan ditolak 409, jadi pesanannya tidak masuk antrean ini.
    # G5-D — PT itu dan PT tanpa pesanan ber-PPN tidak dibaca sama sekali; dari PT lain semua pesanannya dihitung dengan kolom
    # seperlunya, rincian barisnya (toko, NPWP, nilai pajak) hanya untuk yang tampil.
    from services.config_resolver import value_of
    lingkup_pajak = await _pt_faktur_per_pesanan(scope, entity_ids, value_of)
    ber_ppn = {"is_pkp": {"$ne": False}, "ppn_amount": {"$gt": 0}}
    layak = await _orders(lingkup_pajak, STATUS_PAJAK_LAYAK, saring=ber_ppn, kolom=(
        "id", "created_at", "grand_total", "total_amount")) if lingkup_pajak is not None else []
    ids = [o["id"] for o in layak]
    ber_faktur = set()
    if ids:
        async for f in db.tax_invoices.find(
                {"order_id": {"$in": ids}, "status": {"$ne": "batal"}, "trigger": {"$ne": "ongkir"}},
                {"_id": 0, "order_id": 1}):
            ber_faktur.add(f["order_id"])
    semua_kandidat = [o for o in layak if o["id"] not in ber_faktur]
    tampil = [o["id"] for o in semua_kandidat[:ROW_LIMIT]]
    rinci = {o["id"]: o for o in await _orders({"id": {"$in": tampil}}, STATUS_PAJAK_LAYAK)} if tampil else {}
    kandidat = [rinci[i] for i in tampil if i in rinci]
    npwp_of: Dict[str, str] = {}
    cids = list({o.get("customer_id") for o in kandidat if o.get("customer_id")})
    if cids:
        npwp_of = {c["id"]: c.get("npwp") or "" for c in await db.customers.find(
            {"id": {"$in": cids}}, {"_id": 0, "id": 1, "npwp": 1}).to_list(len(cids))}
    queues.append(_queue(
        "siap_faktur_pajak", "Siap terbitkan Faktur Pajak",
        "Pesanan ber-PPN yang belum punya faktur pajak keluaran aktif.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o["number"],
              title=o.get("customer_name", "—"),
              subtitle=f"PPN {float(o.get('ppn_amount') or 0):,.0f}".replace(",", "."),
              value=_doc_total(o),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge=o.get("status", ""),
              action="Terbitkan", action_kind="issue_tax",
              extra={"ppn_amount": float(o.get("ppn_amount") or 0),
                     "dpp": (float(o["dpp"]) if o.get("dpp") is not None else None),
                     "customer_id": o.get("customer_id") or "", "customer_npwp": npwp_of.get(o.get("customer_id") or "", "")},
              entity_id=o.get("entity_id", "")) for o in kandidat]
        # sisanya hanya ikut jumlah, nilai, dan umur tertua (`_queue` mengirim paling banyak ROW_LIMIT baris)
        + [{"_hitung": True, "value": round(_doc_total(o), 2), "age_days": _age_days(o.get("created_at"))} for o in semua_kandidat[ROW_LIMIT:]],
        action_label="Terbitkan", owner="finance", value_label=TOTAL_LABEL))
    return queues


async def _keu_uang_masuk(actor: Dict[str, Any], scope: Dict[str, Any], entity_ids: List[str]) -> tuple:
    queues: List[Dict[str, Any]] = []
    # 2 & 5 — uang masuk perlu dicatat + jatuh tempo (dari pengingat penagihan)
    from services.customer_service import collection_reminders
    tagih = await collection_reminders(actor, days_ahead=await jendela_tagih(),
                                       entity_id=entity_ids[0] if len(entity_ids) == 1 else None,
                                       entity_ids=entity_ids)
    # Cek UI UAT v3 (S3) — pesanan TUNAI dianggap lunas di kasir sehingga tidak masuk daftar tagih; pesanan tunai
    # yang sudah dikirim/diambil tetapi belum dibayar dulu tidak terlihat Finance sama sekali.
    from services.customer_service import NON_AR_METHODS, order_payment_method, _order_grand_total, _order_paid
    _seen = {r["order_id"] for r in tagih}
    # G2-C2 — pintu meja kini salah satu izin antrean (M43 b): pemegang izin kwitansi bercakupan "milik sendiri"
    # (mis. Sales) ikut membuka meja ini. Baris tunai & CBD (di bawah) membaca `sales_orders` langsung, jadi ikut cakupan
    # pemilik yang sama dengan daftar pesanan (`sales_ownership.apply_scope`; cakupan "semua" tidak berubah).
    from services import sales_ownership as _own
    async for o in db.sales_orders.find(
            _own.apply_scope({**_ent_q(scope), "status": {"$in": ["shipped", "partially_shipped", "dispatched",
                                                                  "delivered", "done"]},
                              "payment_status": {"$ne": "paid"}, "order_type": {"$ne": "sample"}}, actor),
            {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1, "grand_total": 1, "total_amount": 1,
             "extra_billing_lines": 1,   # PK-32 — nilai tagihan
             "payments": 1, "paid_total": 1, "payment_term_code": 1, "payment_profile_method": 1, "created_at": 1, "entity_id": 1}):
        if o["id"] in _seen or order_payment_method(o) not in NON_AR_METHODS:
            continue
        sisa = round(max(_order_grand_total(o) - _order_paid(o), 0.0), 2)
        if sisa > 0.01:
            tagih.append({"order_id": o["id"], "order_number": o.get("number", ""), "customer_id": o.get("customer_id", ""),
                          "customer_name": o.get("customer_name", ""), "outstanding": sisa, "days_late": 0,
                          "overdue": False, "cash_unrecorded": True, "entity_id": o.get("entity_id", "")})
    queues.append(_queue(
        "uang_masuk", "Uang masuk perlu dicatat & dialokasikan",
        "Catat kwitansi AR lalu alokasikan ke invoice — inilah wewenang inti Anda.",
        [_row(ref_type="customer", ref_id=r["customer_id"], number=r["order_number"],
              title=r.get("customer_name", "—"),
              subtitle=("tunai — barang sudah keluar, pembayaran belum dicatat" if r.get("cash_unrecorded")
                        else "lewat " + str(r["days_late"]) + " hari" if r.get("overdue")
                        else "belum jatuh tempo"),
              value=r.get("outstanding") or 0,
              age_days=max(0, int(r.get("days_late") or 0)),
              at=(r.get("due_date") or "") if r.get("overdue") else "",
              age_kind="overdue" if r.get("overdue") else "wait",
              badge="lewat" if r.get("overdue") else "segera",
              action="Catat kwitansi", action_kind="receipt",
              extra={"order_id": r["order_id"], "row_key": r["order_id"],
                     # G7-L4 — tunai yang barangnya sudah keluar = sudah dibayar, tinggal dicatat (kartu "Uang masuk").
                     **({"tunai_belum_dicatat": True} if r.get("cash_unrecorded") else {})},
              entity_id=r.get("entity_id", "")) for r in tagih],
        action_label="Catat kwitansi", owner="finance"))
    return queues, tagih


async def _keu_bayar_sebelum_kirim(actor: Dict[str, Any], scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # 2b — cek UI UAT v3 (S2): SO bertermin CBD/DP yang TERTAHAN menunggu bayar (F-10). Sejak F-16 SO yang belum
    # dikirim tidak punya jatuh tempo → tidak masuk "Uang masuk"; tanpa antrean ini Finance tak punya pintu mencatat
    # pembayaran sebelum kirim.
    from services import dispatch_payment_gate as _gate, sales_ownership as _own
    from core_utils import rupiah   # (impor lokal: nama ini juga diimpor lokal di bawah — hindari UnboundLocalError)
    cand = await db.sales_orders.find(
        _own.apply_scope({**_ent_q(scope), "status": {"$in": ["reserved", "waiting_approval", "approved", "confirmed",
                                                              "partially_picked", "picked", "packing", "packed",
                                                              "partially_shipped"]},
                          "order_type": {"$ne": "sample"}}, actor),
        {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1, "created_at": 1, "entity_id": 1}).to_list(None)
    holds = await _gate.holds_for_orders(o["id"] for o in cand)
    # LB-T6 — pesanan yang sudah punya laporan bayar menunggu/memproses tampil di `lapor_bayar` (satu pintu keputusan),
    # bukan di sini; laporan ditolak/diterima → kembali/lepas sesuai gerbang.
    from services import payment_report_service as _prs0
    sedang_dilaporkan = {r["order_id"] for r in await db.payment_reports.find(
        {**_ent_q(scope), "order_id": {"$in": [o["id"] for o in cand]},
         "status": {"$in": [_prs0.MENUNGGU, _prs0.MEMPROSES]}}, {"_id": 0, "order_id": 1}).to_list(None)}
    tahan = [(o, holds[o["id"]]) for o in cand if (holds.get(o["id"]) or {}).get("blocked")
             and o["id"] not in sedang_dilaporkan]
    queues.append(_queue(
        "bayar_sebelum_kirim", "Menunggu pembayaran sebelum kirim (CBD/DP)",
        "Barang tertahan di gudang sampai pembayaran mencapai termin. Catat kwitansi — kiriman otomatis terbuka.",
        [_row(ref_type="customer", ref_id=o.get("customer_id", ""), number=o.get("number", ""),
              title=o.get("customer_name", "—"),
              subtitle=f"{h['term_code']} · wajib {rupiah(h['required'])} sebelum kirim · kurang {rupiah(h['shortfall'])}",
              value=h["shortfall"], age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="tertahan bayar",
              action="Catat kwitansi", action_kind="receipt",
              extra={"order_id": o["id"], "row_key": o["id"]}, entity_id=o.get("entity_id", "")) for o, h in tahan],
        action_label="Catat kwitansi", owner="finance"))
    # C5 — pelanggan menunggak atau lewat plafon sesudah pesanannya dibuat: barangnya ditahan sampai dibayar atau diizinkan
    ditahan = await db.sales_orders.find(
        _own.apply_scope({**_ent_q(scope), "credit_hold": True, "status": {"$nin": ["cancelled", "expired", "rejected", "done", "shipped", "draft"]}}, actor),
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "status": 1, "grand_total": 1, "total_amount": 1, "extra_billing_lines": 1, "credit_hold_info": 1,
         "entity_id": 1, "updated_at": 1}).to_list(None)
    from services.customer_service import _order_grand_total
    di_gudang = ("confirmed", "partially_picked", "picked", "partially_shipped")
    queues.append(_queue(
        "ditahan_kredit", "Barang ditahan: pelanggan menunggak",
        "Pelanggannya punya tagihan telat atau melewati batas kredit sesudah pesanan dibuat. Catat pembayarannya, atau beri izin kredit beralasan; "
        "barangnya turun ke gudang sendiri.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"),
              subtitle=" ".join(r.get("message") or "" for r in (o.get("credit_hold_info") or {}).get("reasons") or []) or "Menunggu keputusan izin kredit.",
              value=round(_order_grand_total(o), 2), age_days=_age_days((o.get("credit_hold_info") or {}).get("since") or o.get("updated_at")),
              at=(o.get("credit_hold_info") or {}).get("since") or o.get("updated_at"),
              badge="sudah di gudang" if o.get("status") in di_gudang else "belum ke gudang", action="Buka pesanan", action_kind="open",
              extra={"row_key": o["id"]}, entity_id=o.get("entity_id", "")) for o in ditahan],
        action_label="Buka pesanan", owner="finance"))
    return queues


async def _keu_laporan_bayar(actor: Dict[str, Any], scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # 2c — LB-T4 (ketetapan R2): laporan bayar CBD/DP menunggu keputusan Finance (Terima → kwitansi otomatis; Tolak →
    # alasan). Antrean pintu `POST /payment-reports/{id}/terima|tolak` (terdaftar di `verify_approval_queues`).
    # `memproses` ikut tampil: laporan yang tertinggal di tengah Terima bisa dicoba lagi (klaim basi diambil alih) —
    # R18-b: yang klaimnya basi berlencana "macet — ulangi" (Terima atau Tolak di panel mengambil alih klaimnya).
    # R21 — lencana laporan biasa "menunggu dicek" (bukan "menunggu", yang di layar berarti "Menunggu manajer").
    from dependencies import has_permission
    if await has_permission(actor, "payment_report", "decide"):
        from services import payment_report_service as _prs
        laporan = await db.payment_reports.find(
            {**_ent_q(scope), "status": {"$in": [_prs.MENUNGGU, _prs.MEMPROSES]}},
            {"_id": 0, "id": 1, "number": 1, "status": 1, "entity_id": 1, "order_id": 1, "order_number": 1,
             "customer_name": 1, "amount": 1, "transfer_date": 1, "account_name": 1, "attachments.is_deleted": 1,
             "created_by_name": 1, "created_at": 1, "claim.at": 1, "jenis": 1, "customer_id": 1}
        ).sort("created_at", 1).to_list(None)
        queues.append(_queue(
            "lapor_bayar", "Lapor bayar menunggu dicek",
            "Sales melaporkan pelanggan sudah membayar. Cek bukti lalu Terima (kwitansi + jurnal otomatis, pesanan lepas "
            "ke gudang bila lunas) atau Tolak dengan alasan.",
            [_row(ref_type="payment_report", ref_id=lp["id"], number=lp.get("number", ""),
                  title=lp.get("customer_name", "—"),
                  # G5-A T2 — laporan titipan (tanpa pesanan) berlabel "Titipan (tanpa pesanan)"
                  subtitle=f"{lp.get('order_number', '') or _prs.LABEL_TITIPAN} · transfer "
                           f"{lp.get('transfer_date', '')} · {lp.get('account_name', '')}",
                  value=float(lp.get("amount") or 0), age_days=_age_days(lp.get("created_at")), at=lp.get("created_at"),
                  badge=("macet — ulangi" if _prs.klaim_basi(lp) else
                         "sedang diproses" if lp.get("status") == _prs.MEMPROSES else "menunggu dicek"),
                  action="Putuskan", action_kind="decide_payment_report",
                  extra={"order_id": lp.get("order_id", ""), "order_number": lp.get("order_number", ""),
                         "jenis": lp.get("jenis") or "", "customer_id": lp.get("customer_id") or "",
                         "amount": float(lp.get("amount") or 0), "transfer_date": lp.get("transfer_date", ""),
                         "account_label": lp.get("account_name", ""),
                         "attachments_count": len([a for a in lp.get("attachments") or [] if not a.get("is_deleted")]),
                         "reported_by_name": lp.get("created_by_name", ""), "row_key": lp["id"]},
                  entity_id=lp.get("entity_id", "")) for lp in laporan],
            action_label="Putuskan", owner="finance"))

    # 2d — F1 (spec kwitansi otomatis §5.4): mutasi bank berkode bayar yang tidak lolos "cocok sempurna" → kartu
    # beralasan (`f1.status == "kartu"`, baris tetap `unmatched`). Hanya untuk yang boleh mencatat uang masuk
    # (`cash.create` DAN `ar_receipt.create`). Bukan antrean keputusan: tidak ada pintu putusan baru (aksi = form
    # "Catat kwitansi" → `POST /bank-reconciliation/lines/{id}/receipt`, pintu uang yang ada).
    if await has_permission(actor, "cash", "create") and await has_permission(actor, "ar_receipt", "create"):
        kartu = await db.bank_statement_lines.find(
            {**_ent_q(scope), "status": "unmatched", "f1.status": "kartu"}, {"_id": 0}
        ).sort("stmt_date", 1).to_list(None)
        rek_nama: Dict[str, str] = {}
        rids = list({k.get("bank_account_id") for k in kartu if k.get("bank_account_id")})
        if rids:
            rek_nama = {a["id"]: a.get("name") or a.get("bank_name") or a.get("account_number") or "" for a in
                        await db.bank_accounts.find({"id": {"$in": rids}}, {"_id": 0, "id": 1, "name": 1,
                                                                            "bank_name": 1, "account_number": 1}
                                                    ).to_list(len(rids))}
        cust_nama: Dict[str, str] = {}
        cids = list({(k.get("pay_code_hits") or [{}])[0].get("customer_id") for k in kartu} - {None, ""})
        if cids:
            cust_nama = {c["id"]: c.get("name") or "" for c in await db.customers.find(
                {"id": {"$in": cids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(cids))}
        baris_kartu = []
        for k in kartu:
            hits = k.get("pay_code_hits") or []
            hit = hits[0] if hits else {}
            f1 = k.get("f1") or {}
            kode = [h.get("code", "") for h in hits if h.get("code")]
            kode_txt = ", ".join(kode)
            nama = cust_nama.get(hit.get("customer_id") or "", "")
            baris_kartu.append(_row(
                ref_type="bank_statement_line", ref_id=k["id"], number=hit.get("order_number") or kode_txt,
                title=nama or k.get("counterparty") or "—",
                subtitle=" · ".join([str(k.get("stmt_date") or ""), rek_nama.get(k.get("bank_account_id") or "", ""),
                                     kode_txt, f1.get("alasan") or ""]),
                value=float(k.get("amount") or 0), age_days=_age_days(k.get("created_at")),
                at=k.get("created_at"), badge=f1.get("alasan_kode", ""),
                action="Catat kwitansi", action_kind="receipt_from_line",
                extra={"line_id": k["id"], "order_id": hit.get("order_id") or f1.get("order_id") or "",
                       "order_number": hit.get("order_number") or "", "customer_id": hit.get("customer_id") or "",
                       "bank_account_id": k.get("bank_account_id") or "", "stmt_date": k.get("stmt_date") or "",
                       "ref": k.get("ref") or "", "codes": kode, "alasan": f1.get("alasan") or "",
                       "alasan_kode": f1.get("alasan_kode") or "", "report_id": f1.get("report_id") or "",
                       # kwitansi terbuka yang disebut kartu (calon jalur A beda rekening/pecahan, lunas oleh kwitansi
                       # terbuka, mutasi serupa sudah dicatat): layar tidak menawarkan "Catat kwitansi" (uang mungkin
                       # sama) — hanya Rekonsiliasi
                       "receipt_id": f1.get("receipt_id") or "",
                       "row_key": k["id"]},
                entity_id=k.get("entity_id", "")))
        queues.append(_queue(
            "mutasi_berkode", "Mutasi berkode perlu dicek",
            "Mutasi bank berkode bayar yang belum bisa menjadi kwitansi otomatis. Baca alasannya, lalu Catat kwitansi "
            "dari mutasi atau buka Rekonsiliasi.",
            baris_kartu, action_label="Catat kwitansi", owner="finance"))
    return queues


async def _keu_selisih_denda(scope: Dict[str, Any], entity_ids: List[str]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # 3 — selisih bayar (lebih/kurang bayar) dalam batas kewenangan Finance
    from services import payment_variance_service as pvs
    ent_scope: Any = scope.get("entity_id") if isinstance(scope, dict) else ""
    selisih = await pvs.pending(ent_scope or "")
    # Pelatihan 18 Nov (F01) — `pvs.pending` mengembalikan `receipt_id`, `delta`, `direction`, `receipt_date`,
    # `age_days` (bukan `id`/`variance`/`created_at`): dulu baris ber-ref_id kosong → tombol meja macet "Memproses…"
    # (busyRef "" === ref_id "") dan NILAI Rp 0.
    queues.append(_queue(
        "selisih_bayar", "Selisih bayar perlu diputuskan",
        "Lebih/kurang bayar yang belum diputus. Di luar batas kewenangan → manajer.",
        [_row(ref_type="ar_receipt", ref_id=r.get("receipt_id") or r.get("id", ""), number=r.get("number", "—"),
              title=r.get("customer_name", "—"),
              subtitle={"under": "kurang bayar", "over": "lebih bayar"}.get(str(r.get("direction") or ""), "selisih"),
              value=abs(float(r.get("delta") or 0)),
              age_days=int(r.get("age_days") or 0), at=r.get("receipt_date") or "", badge="perlu keputusan",
              action="Putuskan", action_kind="decide_variance", entity_id=r.get("entity_id", ""),
              extra={"order_ids": list(r.get("target_order_ids") or [])})
         for r in map(safe_doc, selisih)],
        action_label="Putuskan", owner="finance"))

    # 4 — denda perlu diterbitkan (draf hasil hitungan sistem)
    denda = await db.penalties.find(
        _q(scope, {"status": "draft"}),
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "amount": 1, "created_at": 1,
         "doc_number": 1, "doc_type": 1, "doc_id": 1, "days_late": 1, "entity_id": 1}
    ).sort("created_at", 1).to_list(None)
    queues.append(_queue(
        "denda_draft", "Denda perlu diterbitkan",
        "Nota denda hasil hitungan sistem — Anda yang menerbitkan; pembebasan → manajer.",
        [_row(ref_type="penalty", ref_id=d["id"], number=d.get("number", "—"),
              title=d.get("customer_name", "—"),
              subtitle=f"atas {d.get('doc_number') or '—'}",
              value=d.get("amount") or 0, age_days=_age_days(d.get("created_at")), at=d.get("created_at"),
              badge="draf", action="Terbitkan", action_kind="issue_penalty", entity_id=d.get("entity_id", ""),
              extra={"doc_type": d.get("doc_type", ""), "doc_id": d.get("doc_id", "")})
         for d in map(safe_doc, denda)],
        action_label="Terbitkan", owner="finance"))
    return queues


def _keu_jatuh_tempo(tagih: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    lewat = [r for r in tagih if r.get("overdue")]
    queues.append(_queue(
        "jatuh_tempo", "Jatuh tempo (sudah lewat)",
        "Tagihan yang sudah melewati tanggal jatuh tempo.",
        [_row(ref_type="sales_order", ref_id=r["order_id"], number=r["order_number"],
              title=r.get("customer_name", "—"),
              subtitle=f"lewat {r['days_late']} hari · sales {r.get('sales_name') or '—'}",
              value=r.get("outstanding") or 0, age_days=int(r.get("days_late") or 0),
              at=r.get("due_date") or "", age_kind="overdue",
              badge="sudah diingatkan" if r.get("reminded") else "lewat", action="Tagih", action_kind="open",
              # Meja gelombang 2 (Task 7) — `reminded` = ada tindak lanjut "diingatkan" dalam masa tenang tagih
              # (`ar.followup_cooldown_days`, G2-D); meja tidak menawarkan catat ulang.
              extra={"customer_id": r.get("customer_id", ""), "order_id": r.get("order_id"),
                     "reminded": bool(r.get("reminded"))}, entity_id=r.get("entity_id", "")) for r in lewat],
        action_label="Tagih", owner="finance"))
    return queues


async def _keu_hutang(scope: Dict[str, Any], entity_ids: List[str], perms: Optional[Dict[str, Any]]) -> tuple:
    queues: List[Dict[str, Any]] = []
    # 6 — HUTANG jatuh tempo (PB-01 lanjutan): PO ber-`payment_due_date` (turun dari termin
    # kontrak/supplier) yang belum lunas, lewat atau ≤ n hari lagi (`notif.ap_due_soon_days` PT, bawaan 7; G2-D) —
    # lencana merah bila lewat.
    from services.nilai_pengaturan import nilai
    today = hari_ini()
    batas_pt = {e: (today + timedelta(days=int(await nilai(K_HUTANG_JATUH_TEMPO, e)))).isoformat()
                for e in (entity_ids or [])}
    horizon = max(batas_pt.values(), default=(today + timedelta(days=int(await nilai(K_HUTANG_JATUH_TEMPO, ""))))
                  .isoformat())

    def _batas(eid: Any) -> str:   # batas jatuh tempo PT dokumen (PT di luar daftar = batas terjauh)
        return batas_pt.get(str(eid or ""), horizon)
    pos = await db.purchase_orders.find(
        _q(scope, {"payment_due_date": {"$gt": "", "$lte": horizon},
                   "status": {"$nin": ["cancelled", "closed", "draft", "rejected"]},
                   "po_type": {"$ne": "blanket"},
                   "payment_status": {"$ne": "paid"}}),
        {"_id": 0, "id": 1, "po_number": 1, "supplier_name": 1, "supplier_id": 1, "payment_due_date": 1,
         "grand_total": 1, "total_amount": 1, "amount_paid": 1, "outstanding": 1,
         "payment_term_code": 1, "parent_po_number": 1, "status": 1, "entity_id": 1}
    ).sort("payment_due_date", 1).to_list(None)
    hutang_rows = []
    # G1-A (09-CC-05) — tagihan pemasok yang masih bersisa (SATU pembaca `vendor_bill_service.open_payables`): tagihan
    # tanpa PO (kampanye, jasa makloon, voucher biaya masuk, nanti tagihan biaya) ikut, lewat / ≤ n hari jatuh tempo. PO
    # yang sudah punya tagihan berhutang tidak tampil lagi sebagai PO (jatuh temponya milik tagihan).
    from services.isi_tagihan import po_yang_ditagih
    from services.vendor_bill_service import PAYABLE_BILL_STATUSES, open_payables
    po_bertagihan = await po_yang_ditagih([p["id"] for p in pos], PAYABLE_BILL_STATUSES)
    pos = [p for p in pos if p["id"] not in po_bertagihan]
    # G4-C T8 (M25) — tagihan biaya hanya untuk pemegang `expense_bill.view`, tagihan usaha hanya untuk pemegang
    # `vendor_bill.view` (antreannya sendiri tetap berpintu `vendor_bill.view`, `desk_queue_access`).
    from services import vendor_kind as _vk
    for it in await open_payables(_vk.saring_tagihan(dict(scope or {}), _vk.jenis_terlihat_dari_izin(perms))):
        due_s = it.get("due") or ""
        if not due_s or due_s > _batas(it["bill"].get("entity_id")):
            continue
        b = it["bill"]
        late = (today - datetime.fromisoformat(due_s).date()).days
        hutang_rows.append(_row(
            ref_type="vendor_bill", ref_id=b["id"], number=b.get("bill_number") or "—",
            title=b.get("supplier_name") or "—",
            subtitle=(f"lewat {late} hari" if late > 0 else ("jatuh tempo hari ini" if late == 0
                      else f"{-late} hari lagi"))
                     + (f" · PO {b['po_number']}" if b.get("po_number") else (" · tagihan" if b.get("po_id")
                        else " · tagihan tanpa PO")),
            value=it["fin"]["outstanding"], age_days=max(0, late),
            at=due_s if late > 0 else "", age_kind="overdue" if late > 0 else "wait",
            entity_id=b.get("entity_id", ""),
            badge="lewat" if late > 0 else "segera",
            action="Bayar", action_kind="open",
            extra={"payment_due_date": due_s, "overdue": late > 0, "supplier_id": b.get("supplier_id", ""),
                   "bill_id": b["id"]}))
    for p in pos:
        base = float(p.get("grand_total") or p.get("total_amount") or 0)
        sisa = float(p.get("outstanding") if p.get("outstanding") is not None
                     else base - float(p.get("amount_paid") or 0))
        if sisa <= 0.01 or p["payment_due_date"] > _batas(p.get("entity_id")):
            continue
        due = datetime.fromisoformat(p["payment_due_date"]).date()
        late = (today - due).days
        hutang_rows.append(_row(
            ref_type="purchase_order", ref_id=p["id"], number=p.get("po_number", "—"),
            title=p.get("supplier_name", "—"),
            subtitle=(f"lewat {late} hari" if late > 0 else ("jatuh tempo hari ini" if late == 0
                      else f"{-late} hari lagi")) + f" · {p.get('payment_term_code') or 'tanpa termin'}"
                     + (f" · kontrak {p['parent_po_number']}" if p.get("parent_po_number") else ""),
            value=sisa, age_days=max(0, late),
            at=p["payment_due_date"] if late > 0 else "", age_kind="overdue" if late > 0 else "wait",
            entity_id=p.get("entity_id", ""),
            badge="lewat" if late > 0 else "segera",
            action="Bayar", action_kind="open",
            # MN-T3 — `supplier_id`: tombol "Bayar" membuka kartu pemasok (tagihan PO itu dibayar dari sana).
            extra={"payment_due_date": p["payment_due_date"], "overdue": late > 0,
                   "supplier_id": p.get("supplier_id", "")}))
    hutang_rows.sort(key=lambda r: (r.get("payment_due_date") or "", r.get("number") or ""))
    queues.append(_queue(
        "hutang_jatuh_tempo", "Hutang supplier jatuh tempo",
        "Tagihan pemasok (dengan atau tanpa PO) dan PO yang belum ditagih, belum lunas, lewat / ≤7 hari menuju jatuh "
        "tempo bayar.",
        hutang_rows, action_label="Bayar", owner="finance"))
    return queues, hutang_rows


async def _keu_tagihan_biaya(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # 6b — G4-C T9 (VB-2): tagihan BIAYA pemasok non-produk yang menunggu orang kedua (di atas batas satu orang,
    # `kontrol.tagihan_biaya.*`). Antrean sendiri (izin `expense_bill.approve` + `.view`, `desk_queue_access`); tagihan
    # pemasok produk menunggu ACC tetap di papan `/home/finance` (`vendor_bill`).
    # R1 (M9-1) — satu definisi tagihan biaya (`vendor_kind.Q_TAGIHAN_BIAYA`); M9-3 — urut waktu DIAJUKAN (dasar umur).
    from services import vendor_kind as _vkb
    # R2 — syarat jenis lewat `saring_tagihan` (masuk `$and`), bukan `{**scope, **Q}`: `$or` cakupan tidak tertimpa.
    biaya_tunggu = await db.vendor_bills.find(
        _vkb.saring_tagihan(_q(scope, {"status": "pending_approval"}), (_vkb.BIAYA,)),
        {"_id": 0, "id": 1, "bill_number": 1, "supplier_name": 1, "supplier_id": 1, "supplier_invoice_no": 1,
         "grand_total": 1, "submitted_at": 1, "submitted_by": 1, "created_at": 1, "entity_id": 1}
    ).to_list(None)
    biaya_tunggu.sort(key=lambda b: str(b.get("submitted_at") or b.get("created_at") or ""))

    def _sub_biaya(b: Dict[str, Any]) -> str:
        bagian = [f"faktur {b['supplier_invoice_no']}" if b.get("supplier_invoice_no") else "",
                  f"diajukan {b['submitted_by']}" if b.get("submitted_by") else ""]
        return " · ".join(x for x in bagian if x) or "tagihan biaya"
    queues.append(_queue(
        "tagihan_biaya", "Tagihan biaya menunggu ACC",
        "Tagihan biaya pemasok non-produk di atas batas satu orang (Pengaturan › Kontrol dua orang): diputus orang "
        "kedua, bukan pengajunya.",
        [_row(ref_type="vendor_bill", ref_id=b["id"], number=b.get("bill_number") or "—",
              title=b.get("supplier_name") or "—", subtitle=_sub_biaya(b),
              value=float(b.get("grand_total") or 0),
              age_days=_age_days(b.get("submitted_at") or b.get("created_at")),
              at=b.get("submitted_at") or b.get("created_at"), badge="menunggu ACC",
              action="Buka", action_kind="open", entity_id=b.get("entity_id", ""),
              extra={"supplier_id": b.get("supplier_id", ""), "bill_id": b["id"]}) for b in biaya_tunggu],
        action_label="Buka", owner="finance"))
    return queues


async def _keu_uang_muka(scope: Dict[str, Any]) -> tuple:
    queues: List[Dict[str, Any]] = []
    # 7 — KEB-PDPT: uang muka pesanan yang BELUM dikirim. Kebijakan: kas ini kewajiban
    # (2-1400) sampai barang keluar. Pesanan historis yang pendapatannya sudah diakui
    # sebelum kebijakan berlaku ditandai "diakui (historis)" — putuskan per kasus.
    from services import gl_service as _gl
    belum_kirim = await db.sales_orders.find(
        _q(scope, {"status": {"$nin": list(_gl.FULLY_SHIPPED_STATUSES | set(_gl.DEAD_STATUSES))},
                   "paid_total": {"$gt": 0}}),
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "paid_total": 1, "payments": 1,
         "grand_total": 1, "total_amount": 1, "status": 1, "created_at": 1, "entity_id": 1}
    ).sort("created_at", 1).to_list(None)
    diakui_ids = {j["source_id"] async for j in db.journal_entries.find(
        {"source_type": "sales_order", "status": {"$ne": "void"},
         "source_id": {"$in": [o["id"] for o in belum_kirim]}}, {"_id": 0, "source_id": 1})}
    um_rows = []
    for o in belum_kirim:
        diakui = o["id"] in diakui_ids   # legacy: jurnal per pesanan lahir sebelum kirim
        tertahan = await _gl.order_advance_unrecognized(o)
        if not diakui and tertahan <= 0.01:
            continue   # uang muka sudah seluruhnya direklas (pro-rata) → bukan kewajiban lagi
        um_rows.append(_row(
            ref_type="sales_order", ref_id=o["id"], number=o.get("number", "—"),
            title=o.get("customer_name", "—"),
            subtitle=(("PENDAPATAN SUDAH DIAKUI sebelum kirim (historis) · "
                       if diakui else "tertahan di 2-1400 Uang Muka Pelanggan · ")
                      + f"status {o.get('status', '')}"),
            value=(o.get("paid_total") or 0) if diakui else tertahan,
            age_days=_age_days(o.get("created_at")), at=o.get("created_at"),
            badge="diakui (historis)" if diakui else "kewajiban",
            action="Buka", action_kind="open",
            extra={"revenue_recognized": diakui,
                   "advance_total": _gl.order_advance_total(o), "advance_unrecognized": tertahan},
            entity_id=o.get("entity_id", "")))
    queues.append(_queue(
        "uang_muka_belum_kirim", "Uang muka pesanan belum dikirim",
        "Kas sudah masuk, barang belum keluar: kewajiban sampai dikirim. Lencana merah = "
        "pendapatan historis yang diakui sebelum kebijakan baru.",
        um_rows, action_label="Buka", owner="finance"))
    return queues, um_rows


async def _keu_nota_sample_retur(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # Keputusan owner 2026-10-21 — nota kredit batal item OD pada SO terbit menunggu tinjauan Finance.
    from core_utils import rupiah
    pend = await db.credit_notes.find({**_ent_q(scope), "source": "od_item_cancel", "status": "pending_finance"},
                                      {"_id": 0}).sort("created_at", 1).to_list(None)
    queues.append(_queue(
        "nota_batal_item", "Nota kredit batal item menunggu Finance",
        "Item Pesanan Khusus dibatalkan pada SO yang sudah terbit: koreksi nilai bila perlu, lalu terbitkan atau batalkan.",
        [_row(ref_type="sales_order", ref_id=n["order_id"], number=n.get("number", ""), title=n.get("customer_name", "—"),
              subtitle=" · ".join(x for x in [n.get("order_number", ""), ((n.get("lines") or [{}])[0].get("product_name") or ""),
                                              (f"kelebihan bayar {rupiah(n['excess_payment'])}" if n.get("excess_payment") else "")] if x),
              value=float(n.get("gross_amount") or 0), age_days=_age_days(n.get("created_at")), at=n.get("created_at"),
              badge="menunggu Finance", action="Tinjau", action_kind="open",
              extra={"order_id": n["order_id"], "order_number": n.get("order_number", ""),
                     "credit_note_id": n["id"]}, entity_id=n.get("entity_id", "")) for n in pend],
        action_label="Tinjau", owner="finance"))

    # Cek UI UAT v3 (S12) — sample berbayar menunggu ACC bayar: dulu hanya terlihat di Pesanan Sample (filter), bukan di meja.
    sos = await db.sales_orders.find({**_ent_q(scope), "order_type": "sample", "sample_billing": "paid",
                                      "sample_payment_status": {"$in": ["awaiting_approval", "reapproval_required"]},
                                      "status": {"$nin": ["cancelled", "expired"]}},
                                     {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "grand_total": 1,
                                      "created_at": 1, "sample_payment_status": 1, "entity_id": 1,
                                      "sample_billing": 1, "paid_total": 1, "pending_approvals": 1}).sort("created_at", 1).to_list(None)
    from services.so_approvals import bayar_sampel_ditolak as _tolak   # G2-C — yang ditolak dibuka, bukan disetujui dari baris
    queues.append(_queue(
        "sample_acc_bayar", "Sample berbayar — menunggu ACC bayar",
        "Pastikan pembayaran / kesepakatan bayar ada, lalu setujui. Persetujuan ulang muncul bila nilai aktual potong berubah > ±5%.",
        [_row(ref_type="sample_order", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"),
              subtitle="persetujuan ulang (nilai aktual berubah)" if o.get("sample_payment_status") == "reapproval_required" else "sample berbayar baru",
              value=_doc_total(o), age_days=_age_days(o.get("created_at")), at=o.get("created_at"),
              badge="bayar ditolak" if _tolak(o) else "ACC ulang" if o.get("sample_payment_status") == "reapproval_required" else "ACC bayar",
              action="Lihat" if _tolak(o) else "Setujui bayar", action_kind="open" if _tolak(o) else "approve_payment", entity_id=o.get("entity_id", ""),
              # Meja gelombang 2 (Task 7) — dialog setujui bayar di meja memeriksa uang masuk tanpa muat ulang pesanan.
              extra={"sample_billing": o.get("sample_billing") or "", "grand_total": float(o.get("grand_total") or 0),   # sama dengan Meja Sample
                     "paid_total": float(o.get("paid_total") or 0),
                     "sample_payment_status": o.get("sample_payment_status") or ""}) for o in sos],
        action_label="Setujui bayar", owner="finance", value_label=TOTAL_LABEL))

    # Cek UI UAT v3 (S14) — retur selesai QC menunggu keputusan nilai/penyelesaian Finance; dulu hanya lewat lonceng.
    sr = await db.sales_returns.find({**_ent_q(scope), "status": "inspected", "compensation.status": {"$ne": "decided"},
                                      "return_type": {"$ne": "penggantian"}},   # tukar barang = keputusan Manajer
                                     {"_id": 0}).sort("updated_at", 1).to_list(None)
    sr_val = await return_claim_values(sr) if sr else {}
    queues.append(_queue(
        "retur_putus_nilai", "Retur selesai QC — putuskan nilai",
        "Barang retur sudah diperiksa QC: putuskan kompensasi (cutloss/diskon) atau lanjutkan penyelesaian.",
        [_row(ref_type="sales_return", ref_id=r["id"], number=r.get("number", ""), title=r.get("customer_name", "—"),
              subtitle=" · ".join(x for x in [r.get("order_number", ""), ((r.get("items") or [{}])[0].get("product_name") or "")] if x),
              value=sr_val.get(r["id"], 0.0), age_days=_age_days(r.get("updated_at") or r.get("created_at")), at=r.get("updated_at") or r.get("created_at"),
              badge="selesai QC", action="Putuskan", action_kind="open", entity_id=r.get("entity_id", "")) for r in sr],
        action_label="Putuskan", owner="finance"))
    return queues


async def _keu_retur_opname_lpj(entity_ids: List[str], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    queues: List[Dict[str, Any]] = []
    # RQC-T10 — retur alur qc2 (spec §5.5(3)/(7), P7/P9): uang pelanggan menunggu Finance, ongkir perlu ditagih, draf klaim
    from services import return_qc2_desk as _rqd
    queues.append(_queue("retur_qc2_proses_uang", "Retur disetujui — proses uang pelanggan", _rqd.HINT_UANG,
                         await _rqd.finance_rows(entity_ids), action_label="Proses uang", owner="finance"))
    queues.append(_queue("retur_ongkir_tagih", "Ongkir retur perlu ditagih", _rqd.HINT_ONGKIR,
                         await _rqd.ongkir_rows(entity_ids), action_label="Buka", owner="finance", value_label="Ongkir"))
    queues.append(_queue("retur_klaim_periksa", "Draf klaim pemasok menunggu diperiksa", _rqd.HINT_KLAIM,
                         await _rqd.claim_rows(entity_ids), action_label="Periksa", owner="finance",
                         value_label="Nilai klaim"))

    from services import retur_tanpa_harga
    queues += await retur_tanpa_harga.antrean({"entity_id": {"$in": entity_ids}}, actor)   # PP-07 — isi yang sama dengan Meja Saya

    queues.append(await opname_kas_queue(entity_ids))   # G3-A — pembangun bersama Meja Keuangan & Meja Saya

    # Kas & Bank 4 (C7, §5.2) — PD cair yang LPJ-nya belum diajukan sampai tenggat (`cash_advance_service.jatuh_tempo_lpj`):
    # tenggat dipotret saat cair, PD lama dihitung dari waktu fitur aktif; LPJ diajukan = terpenuhi (baris hilang).
    from services import cash_advance_service as _cas
    from services.book_date import tanggal_panjang as _tgl_panjang
    lpj_rows = []
    for j in await _cas.jatuh_tempo_lpj(entity_ids):
        pd, p = j["pd"], j["pemegang"]
        pembuat = pd.get("created_by") or ""
        lpj_rows.append(_row(
            ref_type="cash_advance", ref_id=pd["id"], number=pd.get("number") or pd["id"], title=p["nama"] or "—",
            subtitle=" · ".join(x for x in [pd.get("kegiatan") or "", f"jatuh tempo {_tgl_panjang(j['jatuh_tempo'])}",
                                            (f"dibuat {pembuat}" if p["jenis"] == "karyawan" and pembuat else "")] if x),
            value=float(pd.get("total_amount") or 0), age_days=j["hari_lewat"], at=j["jatuh_tempo"], age_kind="overdue",
            badge="lewat", action="Buka", action_kind="open", entity_id=pd.get("entity_id", ""),
            extra={"pemegang": p, "lpj_jatuh_tempo": j["jatuh_tempo"], "hari_lewat": j["hari_lewat"],
                   "kegiatan": pd.get("kegiatan") or "", "pembuat": pembuat}))
    queues.append(_queue(
        "lpj_uang_muka_lewat_tenggat", "LPJ uang muka lewat tenggat",
        "Uang muka karyawan yang sudah cair tetapi LPJ-nya belum diajukan sampai tenggat (diatur di Pengaturan › Bank & "
        "uang yang nyangkut › Uang muka karyawan (PD) & LPJ). Ingatkan pemegangnya.",
        lpj_rows, action_label="Buka", owner="finance", value_label="Nominal"))
    return queues


async def finance_desk(actor: Dict[str, Any], scope: Dict[str, Any],
                       entity_ids: List[str], perms: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`perms` (izin pelaku) — G2-C2 (12-IZ-01/02): antrean disaring di server menurut tabel `desk_queue_access`;
    angka ringkasan (`ap_overdue`, `advance_liability`) hanya bila antrean sumbernya terlihat. `None` = tanpa saringan."""
    pajak, (masuk, tagih), tahan, lapor, selisih, (hutang, hutang_rows), biaya, (muka, um_rows), nota, lain = await asyncio.gather(
        _keu_pajak(scope, entity_ids), _keu_uang_masuk(actor, scope, entity_ids), _keu_bayar_sebelum_kirim(actor, scope),
        _keu_laporan_bayar(actor, scope), _keu_selisih_denda(scope, entity_ids), _keu_hutang(scope, entity_ids, perms),
        _keu_tagihan_biaya(scope), _keu_uang_muka(scope), _keu_nota_sample_retur(scope), _keu_retur_opname_lpj(entity_ids, actor))
    queues = [*pajak, *masuk, *tahan, *lapor, *selisih, *_keu_jatuh_tempo(tagih), *hutang, *biaya, *muka, *nota, *lain]

    if perms is not None:
        from services import desk_queue_access as _dqa
        queues = _dqa.saring("finance", queues, perms)
    queues = await tandai_pratinjau(queues, actor)   # G2-C2 (12-IZ-06)
    terlihat = {q["id"] for q in queues}
    totals: Dict[str, Any] = {"open_items": sum(q["count"] for q in queues)}
    if "hutang_jatuh_tempo" in terlihat:
        totals["ap_overdue"] = sum(1 for r in hutang_rows if r.get("overdue"))
    if "uang_muka_belum_kirim" in terlihat:
        totals["advance_liability"] = round(sum(r["value"] for r in um_rows if not r.get("revenue_recognized")), 2)
        totals["advance_recognized_legacy"] = sum(1 for r in um_rows if r.get("revenue_recognized"))
    return {"desk": "finance", "desk_label": "Meja Keuangan",
            "generated_at": now_iso(), "entity_ids": entity_ids,
            "queues": queues,
            "totals": totals,
            "not_my_desk": ["Membuat / mengonfirmasi pesanan",
                            "Keputusan pemenuhan (ambil dari PT lain · reorder)",
                            # MN-T1/PK-38 (K-17): Finance kini MELIHAT dan MEMBAYAR hutang (tagihan pemasok, kontrabon);
                            # yang tetap bukan wewenangnya: membuat tagihan, memverifikasi/menyetujui kontrabon, landed cost.
                            "Membuat tagihan pemasok · memverifikasi & menyetujui kontrabon · landed cost"]}


async def _fully_decided(order_ids: List[str]) -> List[str]:
    """Trial 22 Okt — SO yang SELURUH kekurangannya sudah diputus (PR ke supplier / ambil PT lain / tunggu barang)
    dan dokumen pemenuhannya masih hidup: tidak ada lagi yang perlu diputus di meja ini. Dulu tetap tampil
    "Belum ada penutup" karena PR belum dihitung sebagai pasokan → Admin Sales mengira belum ditindak.
    Pemantauannya di panel Pending (PR/PO + ETA). PR yang dibatalkan/ditolak → kembali ke antrean."""
    if not order_ids:
        return []
    out = []
    async for o in db.sales_orders.find({"id": {"$in": order_ids}}, {"_id": 0, "id": 1, "fulfillment_decision": 1}):
        dec = o.get("fulfillment_decision") or {}
        rem = dec.get("remaining") or {}
        if not dec.get("parts") or not rem or any(float(v or 0) > 0.01 for v in rem.values()):
            continue
        alive = True
        for part in dec["parts"]:
            if part.get("ref_type") in ("purchase_requisition", "pr") and part.get("ref_id"):
                pr = await db.purchase_requisitions.find_one({"id": part["ref_id"]}, {"_id": 0, "status": 1})
                alive = alive and bool(pr) and pr.get("status") not in ("cancelled", "rejected")
            elif part.get("ref_type") in ("interco_transaction", "interco") and part.get("ref_id"):
                ic = await db.interco_transactions.find_one({"id": part["ref_id"]}, {"_id": 0, "status": 1})
                alive = alive and bool(ic) and ic.get("status") not in ("cancelled", "rejected", "void")
        if alive:
            out.append(o["id"])
    return out


# ═══════════════════════════════════════════════════════════════════════════
# MEJA MD (Merchandiser) — Sesi #087
# ═══════════════════════════════════════════════════════════════════════════
def _ent_q(scope: Dict[str, Any]) -> Dict[str, Any]:
    """Filter entitas dari scope pesanan (kunci `entity_id` sama di semua koleksi)."""
    return {"entity_id": scope["entity_id"]} if scope.get("entity_id") is not None else {}


def _dqa_pegang(perms: Optional[Dict[str, Any]], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


async def makloon_queues(eq: Dict[str, Any], *, nilai_terlihat: bool) -> List[Dict[str, Any]]:
    """G3-A (N10-04) — antrean makloon (Meja MD & sumber `makloon` Meja Saya), dari baris posisi yang SAMA dengan layar
    Stok di Mitra (`makloon_wip_service.langkah_di_mitra`):

    * `makloon_jalan` — satu baris per SPK berjalan (`in_process`/`partially_received`). Umur = hari sejak langkah yang
      kainnya di mitra dikirim (dulu `issued_at` SPK yang tidak ada → `created_at`); di antara dua langkah = sejak langkah
      terakhir diterima. Nilai = Σ nilai roll di mitra (dulu biaya jasa RENCANA) — hanya bila `nilai_terlihat`
      (`costing.view`, aturan Stok di Mitra); selain itu `None` dan tanpa total. Subjudul = kalimat posisi server.
    * `makloon_tenggat` — satu baris per langkah di mitra yang tenggatnya LEWAT (umur = hari telat) atau MENDEKATI
      (H-n per PT, `makloon.peringatan_sebelum_tenggat_hari`; umur = sejak dikirim). Lewat lebih dulu."""
    from services import makloon_wip_service as wip
    from services.book_date import tanggal_buku, tanggal_panjang
    today = tanggal_buku()
    mkos = await db.makloon_orders.find({**eq, "status": {"$in": ["in_process", "partially_received"]}},
                                        {"_id": 0, "timeline": 0}).sort("created_at", 1).to_list(None)
    per_spk: Dict[str, List[Dict[str, Any]]] = {}
    for b in await wip.langkah_di_mitra(mkos, today):
        per_spk.setdefault(b["mko_id"], []).append(b)
    jalan, tenggat = [], []
    for m in mkos:
        di_mitra = per_spk.get(m["id"]) or []
        cur = di_mitra[0] if di_mitra else None
        terima = max((str(x.get("received_at") or "") for x in m.get("steps") or [] if x.get("status") == "received"),
                     default="")
        sejak = (cur or {}).get("kirim_tanggal") or terima or m.get("created_at") or ""
        umur = cur["umur_hari"] if cur and cur.get("umur_hari") is not None else _age_days(terima or m.get("created_at"))
        nilai = round(sum(x["nilai_di_mitra"] for x in di_mitra), 2) if nilai_terlihat else None
        sisa = " · ".join(" ".join(y for y in ("di mitra", wip.angka(x["sisa_qty"]), x["input_unit"],
                                                 f"({x['sisa_roll']} roll)") if y)
                          for x in di_mitra if x["sisa_qty"] > 0)
        jalan.append(_row(ref_type="makloon_order", ref_id=m["id"], number=m.get("mko_number") or m.get("number", ""),
                          title=m.get("final_output_name") or "SPK makloon",
                          subtitle=" · ".join(x for x in (wip.posisi_label(m, today), sisa) if x),
                          value=nilai, age_days=umur, at=sejak,
                          badge="partially_received" if m.get("status") == "partially_received" else "in_process",
                          action="Buka", action_kind="open", entity_id=m.get("entity_id", "")))
        for x in di_mitra:
            if x["status_tenggat"] not in ("lewat", "mendekati"):
                continue
            lewat = x["status_tenggat"] == "lewat"
            kapan = (f"lewat {-x['sisa_hari']} hari" if lewat
                     else (f"{x['sisa_hari']} hari lagi" if x["sisa_hari"] > 0 else "hari ini"))
            tenggat.append(_row(
                ref_type="makloon_order", ref_id=m["id"], number=m.get("mko_number") or m.get("number", ""),
                title=f"{x['stage_label'] or 'Proses'} di {x['makloon_name'] or 'mitra'}",
                subtitle=" · ".join(y for y in (
                    f"langkah {x['seq']}/{x['step_count']}", f"tenggat {tanggal_panjang(x['due_date'])} ({kapan})",
                    f"janji kirim {tanggal_panjang(x['promised_date'])}" if x.get("promised_date") else "",
                    m.get("final_output_name") or "") if y),
                value=0, age_days=(-x["sisa_hari"] if lewat else (x["umur_hari"] or 0)),
                at=(x["due_date"] if lewat else x["kirim_tanggal"]), age_kind="overdue" if lewat else "wait",
                badge="lewat tenggat" if lewat else "mendekati tenggat", action="Buka", action_kind="open",
                extra={"seq": x["seq"], "due_date": x["due_date"], "sisa_hari": x["sisa_hari"],
                       "status_tenggat": x["status_tenggat"]}, entity_id=m.get("entity_id", "")))
    tenggat.sort(key=lambda r: (r["sisa_hari"], r["number"], r["seq"]))
    # T-26 — order Beli + Proses yang PO bahannya belum jadi. Antreannya hanya muncul bila ada isinya.
    from services import makloon_po_bahan as mpb
    tanpa_po = []
    for m in await mpb.tandai(await db.makloon_orders.find({**eq, "mode": mpb.BELI, "status": "draft"}, {"_id": 0, "timeline": 0}).sort("created_at", 1).to_list(None)):
        if belum := m["po_bahan_belum"]:
            tanpa_po.append(_row(ref_type="makloon_order", ref_id=m["id"], number=m.get("mko_number") or "", title=m.get("material_name") or "Bahan",
                                 subtitle=" · ".join(x for x in (f"{wip.angka(m.get('material_qty') or 0)} {m.get('material_unit') or ''} belum dipesan",
                                                                  "sedang dibuat" if belum["sedang"] else "") if x), value=0,
                                 age_days=_age_days(m.get("created_at")), at=m.get("created_at"), badge="PO bahan belum dibuat", action="Buka", action_kind="open",
                                 entity_id=m.get("entity_id", "")))
    return [
        *([_queue("makloon_tanpa_po", "Bahan makloon belum dipesan",
                  "Ordernya sudah tersimpan, tetapi PO bahannya gagal dibuat. Buka ordernya, lalu tekan Buat PO bahan.",
                  tanpa_po, action_label="Buka", owner="md", value_kind="count", value_label="Order")] if tanpa_po else []),
        _queue("makloon_jalan", "SPK makloon berjalan",
               "Pekerjaan di mitra makloon yang belum selesai diterima. Kejar mitra sesuai tahap berjalan.",
               jalan, action_label="Buka", owner="md", value_label="Nilai bahan di mitra", total=nilai_terlihat),
        _queue("makloon_tenggat", "SPK makloon mendekati / lewat tenggat",
               "Langkah yang kainnya masih di mitra dan tenggatnya sudah lewat atau tinggal beberapa hari (jarak "
               "peringatan diatur di Pengaturan › Pembelian › Makloon). Catat progres atau janji kirim baru.",
               tenggat, action_label="Buka", owner="md", value_kind="count", value_label="Langkah"),
    ]


async def md_desk(actor: Dict[str, Any], scope: Dict[str, Any],
                  entity_ids: List[str], perms: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`perms` (izin pelaku) — G3-A: antrean disaring di server menurut `desk_queue_access.MD` (gagal-tertutup).
    `None` = tanpa saringan (pemanggil dalam)."""
    eq = _ent_q(scope)
    queues: List[Dict[str, Any]] = []

    # 1 — permintaan desain menunggu keputusan / penugasan MD
    reqs = await db.design_requests.find(
        {**eq, "status": {"$in": ["submitted", "assigned", "in_progress", "delivered", "revision"]}},
        {"_id": 0}).sort("requested_at", 1).to_list(None)
    # Cek UI UAT v3 (S13) — "approved" = desain sudah di-ACC (terminal), dulu tampil "belum ditugaskan".
    label_st = {"submitted": "belum ditugaskan", "assigned": "ditugaskan · belum mulai",
                "in_progress": "dikerjakan desainer", "delivered": "perlu diputuskan", "revision": "revisi desainer"}
    queues.append(_queue(
        "desain", "Permintaan desain",
        "Setujui, tugaskan ke desainer, lalu putuskan karya yang diserahkan.",
        [_row(ref_type="design_request", ref_id=r["id"], number=r.get("number", ""),
              title=r.get("customer_name") or r.get("so_number")
                    or f"Internal · {_TARGET_LABEL.get(r.get('target_type') or r.get('design_type') or '', 'desain')}",
              subtitle=r.get("brief") or "", value=0,
              age_days=_age_days(r.get("requested_at") or r.get("created_at")), at=r.get("requested_at") or r.get("created_at"),
              badge=label_st.get(r.get("status"), r.get("status", "")),
              action="Buka", action_kind="open",
              extra={"revision_count": int(r.get("revision_count") or 0)}, entity_id=r.get("entity_id", "")) for r in reqs],
        action_label="Buka", owner="md", value_kind="count", value_label="Permintaan"))

    # 2 — sample / labdip menunggu penilaian atau keputusan
    samples = await db.md_samples.find(
        {**eq, "status": {"$in": ["in_progress", "sent", "assessed"]}}, {"_id": 0}).to_list(None)
    lbl = {"in_progress": "putaran berjalan", "sent": "dikirim ke pelanggan", "assessed": "perlu diputuskan"}
    # Cek UI UAT v3 (S13) — pemenang sudah dipilih tetapi SKU gagal lahir (spesifikasi belum lengkap): tanpa antrean
    # ini pesanan khusus macet di "kunci harga" tanpa ada meja yang melihatnya.
    stuck = await db.md_samples.find(
        {**eq, "status": "decided", "decision.master_error": {"$nin": [None, ""]}}, {"_id": 0}).to_list(None)
    open_specs = {d["id"] for d in await db.md_specs.find(
        {"id": {"$in": [s.get("spec_id") for s in stuck if s.get("spec_id")]}, "status": {"$in": ["draft", "review"]}},
        {"_id": 0, "id": 1}).to_list(None)}
    for s in stuck:
        if s.get("spec_id") in open_specs:
            s["status"] = "sku_pending"
            samples.append(s)
    lbl["sku_pending"] = "SKU belum lahir · lengkapi spesifikasi"
    queues.append(_queue(
        "sample", "Sample & labdip",
        "Putaran sample yang menunggu penilaian pelanggan atau keputusan ACC/tolak, serta sample diputus yang SKU-nya belum lahir.",
        [_row(ref_type="md_sample", ref_id=s["id"], number=s.get("number", ""),
              title=s.get("title") or s.get("design_title") or s.get("spec_number") or "—",
              subtitle=f"{len(s.get('rounds') or [])} putaran · target {s.get('target_date') or '-'}",
              value=float(s.get("cost_total") or 0),
              age_days=_age_days(s.get("created_at")), at=s.get("created_at"), badge=lbl.get(s.get("status"), s.get("status", "")),
              action="Buka", action_kind="open",
              extra={"revision_count": _sample_revision_count(s),
                     **({"sku_pending": True} if s.get("status") == "sku_pending" else {})},
              entity_id=s.get("entity_id", "")) for s in samples],
        # Masukan 16 Nov — dulu nilai "Rp 0" per baris (biaya sample jarang diisi) tidak bermakna → antrean jumlah.
        action_label="Buka", owner="md", value_kind="count", value_label="Sample"))

    # 2b — Cek UI UAT v3 (S13): OD yang harganya sudah dikunci tetapi pengadaan per item belum terealisasi
    # (jalur supplier/makloon belum dipilih atau realisasi gagal). Dulu tidak tampil di meja mana pun.
    from services import special_order_fulfillment as _ful
    from services.special_order_status import angka as _angka
    od_rows = []
    async for od in db.special_orders.find({**eq, "pricing.locked": True,
                                            "status": {"$nin": ["cancelled", "done", "shipped", "completed"]}}, {"_id": 0}):
        try:
            prog = await _ful.progress(od, periksa_makloon=False)
        except Exception:  # noqa: BLE001 — satu OD rusak tidak boleh mematikan meja
            continue
        todo = [n for n in prog["items"] if n["status"] not in ("realized", "waiting_material")]
        if todo:
            od_rows.append(_row(ref_type="special_order", ref_id=od["id"], number=od.get("number", ""),
                                title=od.get("customer_name", "—"),
                                subtitle=" · ".join(f"{n.get('description') or n['key']}: "
                                                    + ("pilih jalur" if not n.get("effective_route") else
                                                       f"beli pengganti {_angka(n['pengganti'])} {n['unit']} (ditolak QC)" if n.get("pengganti") else
                                                       f"beli sisa {_angka(n['sisa_beli'])} {n['unit']}" if n.get("sisa_beli") else "realisasi")
                                                    for n in todo),
                                value=0, age_days=_age_days((od.get("pricing") or {}).get("locked_at") or od.get("updated_at")), at=(od.get("pricing") or {}).get("locked_at") or od.get("updated_at"),
                                badge=f"{len(todo)} item belum diadakan", action="Buka", action_kind="open",
                                entity_id=od.get("entity_id", "")))
    queues.append(_queue(
        "od_pemenuhan", "Pesanan khusus — pilih jalur & realisasi pengadaan",
        "Harga final sudah dikunci. Pilih jalur tiap item (Supplier PR → PO / Makloon PR → MKO), lalu Realisasi pengadaan "
        "— SKU baru yang belum dirilis hanya bisa direalisasi Manajer (rilis produk = wewenang Manajer).",
        od_rows, action_label="Buka", owner="md", value_kind="count", value_label="Pesanan"))

    # 3 — pengajuan pembelian bahan (PR) yang belum diajukan / masih menunggu / disetujui tapi belum direalisasi
    # M5 (pemilik 16 Nov) — PR disetujui yang realisasinya masih terbuka ikut tampil (dulu hilang dari meja); field
    # nyata PR = reason/needed_by_date/created_by/preferred_supplier_name/total_est_amount (dulu dibaca nama lain → kosong).
    prs = await db.purchase_requisitions.find(
        {**eq, "$or": [{"status": {"$in": ["draft", "pending_approval"]}},
                       {"status": "approved", "realization_status": {"$in": ["open", "partially_realized"]}}]},
        {"_id": 0}).to_list(None)
    pr_badge = {"draft": "draf", "pending_approval": "menunggu persetujuan", "approved": "disetujui · belum direalisasi"}
    pr_putus = await _pr_putus_aktor(actor, prs)
    queues.append(_queue(
        "pr", "Permintaan pembelian bahan",
        "PR draf perlu diajukan; PR menunggu persetujuan perlu dikejar; PR disetujui perlu direalisasi (PO / SPK makloon).",
        [_row(ref_type="purchase_requisition", ref_id=p["id"], number=p.get("number") or p.get("pr_number", ""),
              title=p.get("reason") or p.get("purpose") or p.get("notes") or _pr_items_title(p),
              subtitle=_pr_subtitle(p),
              value=float(p.get("total_est_amount") or p.get("total") or p.get("estimated_total") or _pr_total(p)),
              age_days=_age_days(p.get("created_at")), at=p.get("created_at"),
              badge=pr_badge.get(p.get("status"), p.get("status", "")),
              action="Buka", action_kind="open", entity_id=p.get("entity_id", ""),
              extra=pr_putus.get(p["id"])) for p in prs],
        action_label="Buka", owner="md"))

    # 3b — M5: SPK makloon berjalan (dikirim ke mitra, belum selesai diterima). G3-A (N10-04) — + kartu tenggat; umur,
    # nilai & kalimat posisi dari baris posisi Stok di Mitra (`makloon_queues`). Nilai = `costing.view` (aturan G2-F).
    from dependencies import has_permission as _has_perm_md
    nilai_makloon = (_dqa_pegang(perms, "costing", "view") if perms is not None
                     else await _has_perm_md(actor, "costing", "view"))
    queues.extend(await makloon_queues(eq, nilai_terlihat=nilai_makloon))

    # 3c — M5: jasa makloon sudah diterima, menunggu faktur mitra (GR/IR, K-63/K-82)
    # P1-A — juga ongkos perbaikan di mitra (`repair_order_id`): tagihannya sama-sama menunggu faktur.
    bills = await db.vendor_bills.find({**eq, "status": "awaiting_invoice", "$or": [
        {k: {"$nin": [None, ""]}} for k in ("makloon_order_id", "repair_order_id")]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    mko_no = {m["id"]: m.get("mko_number") or m.get("number", "") for m in await db.makloon_orders.find(
        {"id": {"$in": list({b.get("makloon_order_id") or "-" for b in bills})}}, {"_id": 0, "id": 1, "mko_number": 1, "number": 1})
        .to_list(None)} if bills else {}
    queues.append(_queue(
        "makloon_faktur", "Jasa mitra menunggu faktur",
        "Jasa sudah diterima; hutang lahir saat faktur mitra dicocokkan. Minta faktur ke mitra.",
        [_row(ref_type="repair_order" if b.get("repair_order_id") else "makloon_order", ref_id=b.get("repair_order_id") or b.get("makloon_order_id", ""),
              number=b.get("repair_number") or mko_no.get(b.get("makloon_order_id"), "") or b.get("bill_number", ""),
              title=b.get("supplier_name") or "Mitra makloon",
              subtitle=" · ".join(x for x in (b.get("bill_number") or "",
                                              "perbaikan" if b.get("repair_order_id") else f"langkah {b['step_seq']}" if b.get("step_seq") else "",
                                              b.get("stage_code") or "") if x),
              value=float(b.get("net_amount") or b.get("total_amount") or 0),
              age_days=_age_days(b.get("created_at")), at=b.get("created_at"),
              # G6-B (T3-I3) — faktur sudah datang, selisihnya di atas toleransi menunggu persetujuan.
              badge=("selisih faktur menunggu persetujuan"
                     if (b.get("invoice_variance_request") or {}).get("status") == "menunggu" else "menunggu faktur"),
              action="Buka", action_kind="open", entity_id=b.get("entity_id", "")) for b in bills],
        action_label="Buka", owner="md", value_label="Nilai jasa"))

    # 3d — M5: PO bahan dari PR yang belum selesai diterima
    pos = await db.purchase_orders.find(
        {**eq, "$or": [{"source": "pr"}, {"pr_id": {"$nin": [None, ""]}}, {"source_pr_number": {"$nin": [None, ""]}}],
         "po_type": {"$ne": "blanket"}, "status": {"$in": ["waiting_approval", "pending", "receiving", "partial"]}},
        {"_id": 0}).sort("created_at", 1).to_list(None)
    queues.append(_queue(
        "po_bahan", "PO bahan berjalan",
        "PO dari permintaan pembelian bahan yang belum selesai diterima gudang.",
        [_row(ref_type="purchase_order", ref_id=o["id"], number=o.get("po_number") or o.get("number", ""),
              title=o.get("supplier_name") or "—",
              subtitle=" · ".join(x for x in (f"dari {o.get('source_pr_number') or o.get('pr_number')}"
                                              if (o.get("source_pr_number") or o.get("pr_number")) else "",
                                              f"tiba {str(o.get('expected_delivery_date'))[:10]}"
                                              if o.get("expected_delivery_date") else "") if x),
              value=float(o.get("grand_total") or o.get("total_amount") or 0),
              age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge=o.get("status", ""),
              action="Buka", action_kind="open", entity_id=o.get("entity_id", "")) for o in pos],
        action_label="Buka", owner="md", value_label=TOTAL_LABEL))

    # 4 — SPK inspeksi dengan tahanan warna/handfeel (butuh acuan MD)
    # 23 Okt — SPK QC retur pelanggan memeriksa barang KEMBALIAN terhadap klaim per roll, bukan terhadap sample
    # acuan; dulu semuanya ikut antrean ini (14 baris palsu di Meja MD setelah QC retur pindah ke SPK).
    ins = await db.inspections.find(
        {**eq, "status": {"$in": ["draft", "in_progress"]}, "baseline_sample_id": {"$in": [None, ""]},
         "kind": {"$ne": "return_customer"}},
        {"_id": 0}).to_list(None)
    queues.append(_queue(
        "acuan", "SPK inspeksi tanpa acuan sample",
        "Inspeksi berjalan tanpa sample ACC — warna & handfeel hanya jadi pengamatan. Tetapkan acuannya.",
        [_row(ref_type="inspection", ref_id=i["id"], number=i.get("number", ""),
              title=i.get("supplier_name") or i.get("customer_name") or i.get("ref_doc_number") or "—",
              subtitle=_ins_kind_label(i), value=0, age_days=_age_days(i.get("spk_date") or i.get("created_at")), at=i.get("spk_date") or i.get("created_at"),
              badge=i.get("status", ""), action="Buka", action_kind="open", entity_id=i.get("entity_id", "")) for i in ins],
        action_label="Buka", owner="md", value_kind="count", value_label="SPK"))

    if perms is not None:
        from services import desk_queue_access as _dqa
        queues = _dqa.saring("md", queues, perms)
    return {"desk": "md", "queues": queues,
            "not_my_desk": ["Konfirmasi pesanan & keputusan pemenuhan (Admin Sales)",
                            "Uang masuk, faktur pajak & pembayaran supplier (Finance)",
                            "Operasi gudang & pengiriman (Admin Gudang)"]}


# ═══════════════════════════════════════════════════════════════════════════
# MEJA ADMIN GUDANG — Sesi #087 (termasuk jembatan Gudang → Logistik)
# ═══════════════════════════════════════════════════════════════════════════
def _sample_revision_count(s: Dict[str, Any]) -> int:
    """Revisi ke-N sample R&D = round tertinggi (per supplier×jenis) dikurangi 1."""
    top = max((int(r.get("round_no") or 1) for r in s.get("rounds") or []), default=0)
    return max(0, top - 1)


def _ins_kind_label(i: Dict[str, Any]) -> str:
    from services.inspection_service import KIND_LABEL
    kind = i.get("kind", "")
    ref = i.get("ref_doc_number") or i.get("po_number") or i.get("so_number") or ""
    return " · ".join(x for x in [KIND_LABEL.get(kind, kind), ref, i.get("product_name") or ""] if x)


async def _pr_putus_aktor(actor: Dict[str, Any], prs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """PR menunggu persetujuan yang BOLEH diputuskan pelaku → `{pr_id: {awaiting_approval, requester}}`.

    Sumber tunggal = Matriks Persetujuan (`approval_matrix_service.my_queue`, tahap `purchase_request`; layar "Persetujuan
    Saya"): `can_decide` sudah memuat izin, Aturan Persetujuan, dan pengaju ≠ pemutus. Tidak ada aturan baru di sini.
    PR yang tidak boleh diputus pelaku (atau tidak ada di antrean) tidak diberi bidang → baris tetap pindah layar.
    `step_seq` tidak ada untuk PR (hanya klaim makloon); `approvePr/rejectPr` hanya mengirim `notes`.
    """
    from services import approval_matrix_service as amx
    menunggu = [p for p in prs if p.get("status") == "pending_approval"]
    out: Dict[str, Dict[str, Any]] = {}
    pts = {p.get("entity_id") or "" for p in menunggu}
    # Perbaikan akhir G3 (M5) — `my_queue(…, "")` membaca PR menunggu SEMUA PT. Dipakai hanya bila ada PR tanpa PT
    # (satu panggilan itu sudah mencakup semuanya); selain itu satu panggilan per PT baris. Putusan per dokumen tetap
    # sama: `evaluate`/`dual_control` membaca PT dari dokumennya, bukan dari cakupan panggilan.
    for eid in ([""] if "" in pts else sorted(pts)):
        try:
            q = await amx.my_queue(actor, eid, "purchase_request")
        except Exception:  # noqa: BLE001 — meja tetap tampil; baris jatuh ke navigasi lama
            continue
        for it in q.get("items") or []:
            if it.get("can_decide") and it.get("ready", True):
                out[it["id"]] = {"awaiting_approval": True, "requester": it.get("requester") or ""}
    return out


def _pr_items_title(p: Dict[str, Any]) -> str:
    items = p.get("items") or []
    if not items:
        return "PR tanpa baris"
    head = items[0]
    lead = f"{head.get('product_name') or head.get('description') or head.get('sku') or 'bahan'}"
    return lead if len(items) == 1 else f"{lead} +{len(items) - 1} lainnya"


def _pr_total(p: Dict[str, Any]) -> float:
    return round(sum(float(i.get("subtotal") or (float(i.get("quantity") or 0) * float(i.get("est_price") or 0)))
                     for i in p.get("items") or []), 2)


def _teks_qty(v: Any) -> str:
    """Jumlah di keterangan baris, gaya Indonesia: "1.006,94". (`:g` memotong angka panjang dan menulis titik sebagai desimal.)"""
    from services.special_order_status import angka
    return angka(v)


def _pr_subtitle(p: Dict[str, Any]) -> str:
    items = p.get("items") or []
    qty = sum(float(i.get("quantity") or 0) for i in items)
    unit = (items[0].get("unit") if items else "") or ""
    need = p.get("needed_by_date") or p.get("needed_by")
    parts = [f"{_teks_qty(qty)} {unit}".strip() if qty else "", p.get("warehouse_name") or "",
             p.get("preferred_supplier_name") or p.get("supplier_name") or "",
             f"butuh {str(need)[:10]}" if need else "", p.get("created_by") or p.get("requested_by") or ""]
    return " · ".join(x for x in parts if x)


def _delivery_subtitle(d: Dict[str, Any]) -> str:
    mode = {"own_fleet": "armada sendiri", "courier": "ekspedisi", "expedition": "ekspedisi",
            "pickup": "diambil", "self_pickup": "diambil pelanggan"}.get(d.get("mode"), d.get("mode") or "")
    who = d.get("driver_name") or d.get("courier_name") or ""
    parts = [", ".join(d.get("shipment_nos") or []), mode, who, d.get("vehicle_plate") or "",
             f"tiba {str(d.get('eta'))[:10]}" if d.get("eta") else "",
             f"gagal: {d.get('fail_reason')}" if d.get("fail_reason") else ""]
    return " · ".join(x for x in parts if x)


def _po_receive_subtitle(p: Dict[str, Any]) -> str:
    """'diterima 200 dari 400 yard · 2 baris · tiba 2026-09-03' — cukup untuk memutuskan tanpa membuka PO."""
    items = p.get("items") or []
    ordered = sum(float(i.get("quantity") or 0) for i in items)
    received = sum(float(i.get("received_qty") or 0) for i in items)
    unit = (items[0].get("unit") if items else "") or ""
    eta = (p.get("expected_delivery_date") or "")[:10]
    parts = [f"diterima {_teks_qty(received)} dari {_teks_qty(ordered)} {unit}".strip(), f"{len(items)} baris"]
    if eta:
        parts.append(f"tiba {eta}")
    return " · ".join(parts)


async def warehouse_admin_desk(actor: Dict[str, Any], scope: Dict[str, Any],
                               entity_ids: List[str], perms: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`perms` (izin pelaku) — G3-A: antrean disaring di server menurut `desk_queue_access.WAREHOUSE_ADMIN`."""
    from services.lingkup_gudang import saring_antrean   # G3-A — pekerjaan semua PT di gudang petugasnya
    queues: List[Dict[str, Any]] = []

    # 1 — SJ sudah dispatch gudang tetapi BELUM diangkut logistik (jembatan WMS→Logistik)
    sj = await db.shipments.find(
        {**await saring_antrean(scope, "shipments"), "status": "dispatched", "$or": [{"logistics_id": {"$exists": False}}, {"logistics_id": {"$in": [None, ""]}}]},
        {"_id": 0, "rolls": 0}).sort("created_at", 1).to_list(None)
    # Cek UI UAT v3 — dokumen SJ menyimpan qty di `qty` (bukan `quantity`) dan tidak menyimpan nama pelanggan:
    # dulu baris bernilai 0 dan berjudul nomor SO. Nama pelanggan diambil dari SO-nya.
    sj_cust = {o["id"]: o.get("customer_name", "") for o in await db.sales_orders.find(
        {"id": {"$in": list({s.get("order_id") for s in sj if s.get("order_id")})}},
        {"_id": 0, "id": 1, "customer_name": 1}).to_list(None)}
    # Trial 22 Okt (A2) — satu SJ (nomor sama) bisa terdiri dari beberapa catatan per produk → satu baris antrean.
    by_no: Dict[str, Dict[str, Any]] = {}
    for s_ in sj:
        k = s_.get("shipment_no") or s_["id"]
        if k in by_no:
            by_no[k]["qty"] = float(by_no[k].get("qty") or 0) + float(s_.get("qty") or s_.get("quantity") or 0)
            by_no[k]["product_name"] = f"{by_no[k].get('_n', 1) + 1} baris"
            by_no[k]["_n"] = by_no[k].get("_n", 1) + 1
        else:
            by_no[k] = dict(s_)
    sj = list(by_no.values())
    queues.append(_queue(
        "sj_belum_diangkut", "Surat Jalan belum diangkut logistik",
        "Barang sudah keluar gudang tetapi belum ada pengiriman — buat pengiriman (armada/ekspedisi).",
        [_row(ref_type="shipment", ref_id=s["id"], number=s.get("shipment_no", ""),
              title=s.get("customer_name") or sj_cust.get(s.get("order_id"), "") or s.get("order_number") or "—",
              subtitle=s.get("product_name") or "",
              value=float(s.get("qty") or s.get("quantity") or 0),
              age_days=_age_days(s.get("created_at") or s.get("dispatched_at")), at=s.get("created_at") or s.get("dispatched_at"),
              badge="dispatched", action="Buat pengiriman", action_kind="create_delivery",
              extra={"unit": s.get("unit") or "", "order_number": s.get("order_number") or ""}, entity_id=s.get("entity_id", "")) for s in sj],
        action_label="Buat pengiriman", owner="warehouse_admin", value_kind="qty", value_label="Jumlah"))

    # 2 — tugas outbound belum tuntas
    tasks = await db.wms_tasks.find(
        {**await saring_antrean(scope, "wms_tasks"), "flow_type": "outbound", "status": {"$in": ["pending", "created", "picking", "packing", "qc_pending"]}},
        {"_id": 0}).to_list(None)
    # F-10 — SO bertermin CBD/DP yang belum dibayar: lencana "tertahan bayar" atau "ditahan kredit" (C5), tanpa angka uang.
    from services.syarat_kirim import catatan_meja   # C5 — juga pelanggan yang menunggak
    tahan = await catatan_meja(t.get("order_id") for t in tasks)
    queues.append(_queue(
        "outbound", "Barang keluar yang belum dikirim",
        "Barang yang masih harus diambil atau dikemas. Pesanan pelanggan menunggu.",
        [_row(ref_type="wms_task", ref_id=t["id"], number=t.get("order_number") or t.get("id", ""),
              title=t.get("product_name") or t.get("customer_name") or "—",
              subtitle=" · ".join(x for x in [t.get("warehouse_name", ""), t.get("customer_name", ""),
                                              f"diambil {_teks_qty(t.get('picked_qty'))} dari {_teks_qty(t.get('quantity'))} {t.get('unit') or ''}".strip(),
                                              (tahan.get(t.get("order_id")) or {}).get("catatan", "")] if x),
              value=float(t.get("quantity") or 0),
              age_days=_age_days(t.get("created_at")), at=t.get("created_at"),
              badge=(tahan.get(t.get("order_id")) or {}).get("lencana") or t.get("status", ""),
              action="Buka WMS", action_kind="open",
              extra={"order_id": t.get("order_id"), "unit": t.get("unit") or "yard", "status": t.get("status", ""),
                     "warehouse_id": t.get("warehouse_id") or "",
                     "payment_blocked": t.get("order_id") in tahan}, entity_id=t.get("entity_id", "")) for t in tasks],
        action_label="Buka WMS", owner="warehouse_admin", value_kind="qty", value_label="Jumlah"))

    # 2b — keputusan owner 2026-10-21: retur pelanggan menunggu terima / QC (tanpa nilai uang)
    from services.role_desk_service import return_receipt_qc_queue
    queues.append(await return_receipt_qc_queue(scope, owner="warehouse_admin"))
    # RQC-T10 — retur alur qc2 (spec §5.3, §5.5(2)/(4)): barang menunggu kiriman ke Rancamalang · kembalikan ke pelanggan
    from services import return_qc2_desk as _rqd
    sq_retur = await saring_antrean(scope, "sales_returns")
    queues.append(_queue("retur_qc2_menunggu_kiriman", "Barang retur menunggu dikirim ke Rancamalang", _rqd.HINT_KIRIM,
                         await _rqd.shipment_wait_rows(sq_retur), action_label="Buat kiriman", owner="warehouse_admin",
                         value_kind="count", value_label="Retur"))
    queues.append(_queue("retur_qc2_kembalikan", "Retur ditolak — kembalikan barang ke pelanggan", _rqd.HINT_KEMBALI,
                         await _rqd.return_back_rows(sq_retur), action_label="Kembalikan", owner="warehouse_admin",
                         value_kind="count", value_label="Retur"))

    # 3 — PO menunggu penerimaan barang
    pos = await db.purchase_orders.find(
        {**await saring_antrean(scope, "purchase_orders"), "status": {"$in": ["pending", "receiving"]}}, {"_id": 0}).to_list(None)
    queues.append(_queue(
        "inbound", "PO menunggu penerimaan",
        "Barang dari pemasok yang belum atau baru sebagian diterima. Siapkan penerimaan dan pemeriksaannya.",
        [_row(ref_type="purchase_order", ref_id=p["id"], number=p.get("po_number", ""),
              title=p.get("supplier_name", "—"), subtitle=_po_receive_subtitle(p),
              value=_doc_total(p),
              age_days=_age_days(p.get("created_at")), at=p.get("created_at"),
              badge="Menunggu barang" if p.get("status") == "pending" else "Penerimaan sebagian",
              action="Terima barang", action_kind="open",
              extra={"expected_delivery_date": p.get("expected_delivery_date", "")}, entity_id=p.get("entity_id", "")) for p in pos],
        action_label="Terima barang", owner="warehouse_admin", value_label=TOTAL_LABEL))

    # 3b — GQ-1: pesanan yang barangnya menunggu hasil QC permintaan sales. SPK-nya lahir sendiri (`qc_pesanan`), jadi barisnya
    # menyebut sudah sampai mana dan membuka SPK itu; "Buat SPK QC" hanya untuk pesanan lama yang SPK-nya belum terbit.
    from services import qc_pesanan
    qso = await db.sales_orders.find(
        {**await saring_antrean(scope, "sales_orders"), "qc_request.mode": {"$in": list(qc_pesanan.MODE)}, "qc_request.status": {"$ne": "passed"},
         "qc_request.ringkas.total": {"$ne": 0}, "status": {"$in": list(qc_pesanan.AKTIF)}},
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "qc_request": 1, "created_at": 1, "grand_total": 1, "entity_id": 1}).to_list(None)
    spk_qc: Dict[str, Dict[str, Any]] = {}
    async for d in db.inspections.find({"kind": "sales_order", "ref_doc_id": {"$in": [o["id"] for o in qso]}, "status": {"$in": list(qc_pesanan.BUKA)}},
                                       {"_id": 0, "id": 1, "number": 1, "ref_doc_id": 1, "assigned_name": 1}).sort("created_at", 1):
        spk_qc.setdefault(d["ref_doc_id"], d)
    queues.append(_queue(
        "qc_pesanan", "Pesanan menunggu hasil QC",
        "Sales meminta barangnya diperiksa dulu. Barang belum bisa dimuat sebelum petugas QC mengirim hasilnya.",
        [_row(ref_type="sales_order", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"),
              subtitle=qc_pesanan.kalimat_antrean(o, spk_qc.get(o["id"])),
              value=0, age_days=_age_days(o.get("created_at")), at=o.get("created_at"), entity_id=o.get("entity_id", ""),
              **({"badge": "ada yang tidak lolos" if (o["qc_request"].get("ringkas") or {}).get("ditolak") else "sedang diperiksa" if spk_qc[o["id"]].get("assigned_name") else "belum ada petugas",
                  "action": "Buka SPK QC", "action_kind": "open",
                  "extra": {"link_view": "inspections", "inspection_id": spk_qc[o["id"]]["id"], "inspection_number": spk_qc[o["id"]].get("number", "")}} if o["id"] in spk_qc else
                 {"badge": "perlu SPK QC", "action": "Buat SPK QC", "action_kind": "create_qc_spk", "extra": {"link_view": "inspections"}})) for o in qso],
        action_label="Buka SPK QC", owner="warehouse_admin", value_kind="count", value_label="Pesanan"))

    # 4 — SPK inspeksi belum ditugaskan
    ins = await db.inspections.find(
        {**await saring_antrean(scope, "inspections"), "status": "draft"}, {"_id": 0}).to_list(None)
    queues.append(_queue(
        "spk", "SPK inspeksi belum ditugaskan",
        "Tugaskan petugas inspect supaya barang tidak tertahan di karantina.",
        [_row(ref_type="inspection", ref_id=i["id"], number=i.get("number", ""),
              title=i.get("supplier_name") or i.get("customer_name") or i.get("ref_doc_number") or "—",
              subtitle=_ins_kind_label(i), value=0, age_days=_age_days(i.get("spk_date") or i.get("created_at")), at=i.get("spk_date") or i.get("created_at"),
              badge="draf", action="Tugaskan", action_kind="open", entity_id=i.get("entity_id", "")) for i in ins],
        action_label="Tugaskan", owner="warehouse_admin", value_kind="count", value_label="SPK"))

    # 5 — opname & transfer menunggu persetujuan
    cc = await db.cycle_count_sessions.find({**await saring_antrean(scope, "cycle_count_sessions"), "status": "submitted"}, {"_id": 0}).to_list(None)
    tr = await db.warehouse_transfers.find({**await saring_antrean(scope, "warehouse_transfers"), "status": "waiting_approval"}, {"_id": 0}).to_list(None)
    rows = [_row(ref_type="cycle_count", ref_id=c["id"], number=c.get("number", ""), title=c.get("name") or c.get("warehouse_name", "—"),
                 subtitle=f"{len(c.get('items') or [])} item dihitung · {len(c.get('discrepancies') or [])} selisih · menunggu ACC",
                 value=0, age_days=_age_days(c.get("created_at")), at=c.get("created_at"),
                 badge="opname", action="Setujui", action_kind="open", entity_id=c.get("entity_id", "")) for c in cc]
    from services.handheld_tasks import wh_names   # nama gudang tidak tersimpan di dokumen transfer
    nama_wh = await wh_names([t.get(k) for t in tr for k in ("source_warehouse_id", "dest_warehouse_id")])
    rows += [_row(ref_type="warehouse_transfer", ref_id=t["id"], number=t.get("code", ""),
                  title=(f"{nama_wh.get(t.get('source_warehouse_id')) or 'Gudang asal'} → "
                         f"{nama_wh.get(t.get('dest_warehouse_id')) or 'Gudang tujuan'}"),
                  subtitle=f"{len(t.get('items') or [])} baris", value=0, age_days=_age_days(t.get("created_at")), at=t.get("created_at"),
                  badge="transfer", action="Setujui", action_kind="open", entity_id=t.get("entity_id", "")) for t in tr]
    queues.append(_queue(
        "persetujuan_gudang", "Opname & transfer menunggu persetujuan",
        "Selisih opname dan transfer antar gudang yang menunggu keputusan Anda.",
        rows, action_label="Setujui", owner="warehouse_admin", value_kind="count", value_label="Dokumen"))

    # 6 — pengiriman gagal / terkirim belum ditutup
    lg = await db.logistics_deliveries.find(
        {**await saring_antrean(scope, "logistics_deliveries"), "status": {"$in": ["failed", "delivered"]}, "digantikan": None}, {"_id": 0}).to_list(None)
    queues.append(_queue(
        "logistik", "Pengiriman gagal / belum ditutup",
        "Jadwalkan ulang yang gagal; tutup (Selesaikan) yang sudah terkirim.",
        [_row(ref_type="logistics_delivery", ref_id=d["id"], number=d.get("number", ""),
              title=d.get("customer_name") or d.get("order_number") or "—",
              subtitle=_delivery_subtitle(d), value=0,
              age_days=_age_days(d.get("created_at")), at=d.get("created_at"), badge="gagal" if d.get("status") == "failed" else "terkirim",
              action="Buka", action_kind="open", entity_id=d.get("entity_id", "")) for d in lg],
        action_label="Buka", owner="warehouse_admin", value_kind="count", value_label="Pengiriman"))

    if perms is not None:
        from services import desk_queue_access as _dqa
        queues = _dqa.saring("warehouse_admin", queues, perms)
    return {"desk": "warehouse_admin", "queues": queues,
            "not_my_desk": ["Konfirmasi pesanan & harga (Admin Sales)",
                            "Pembayaran supplier & uang masuk (Finance)",
                            "Keputusan desain & sample (MD)"]}
