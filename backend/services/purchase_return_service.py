"""Depth #1 — Retur Beli (Purchase Return / Nota Debit).

Kebalikan dari Goods Receipt: barang dikembalikan ke supplier →
- KURANGI `inventory_rolls` available (FIFO owner-scoped, split bila parsial)
- catat movement `return_out` (keluar)
- terbitkan Nota Debit (DN-NNNNN) → mengurangi hutang (AP) PO terkait
- rebuild_balance segmen terdampak

Koleksi kanonik: `purchase_returns` (prefix pret_).
Status: draft → pending_approval → approved | rejected.
"""
import logging
import re
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from db import db
from services import harga_roll
from services import hak_roll, pintu_status
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from core_utils import now_iso, new_id, DEFAULT_ENTITY_ID, safe_doc, to_cents, from_cents
from services.book_date import tanggal_buku
from services.roll_service import rebuild_balance
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
from services import purchase_return_state as prs
from services import retur_beli_roll as _pegang   # P2-A — roll yang ditahan retur lewat pemasok
from services import purchase_return_doc_state as _prds   # FIX-6 — tabel transisi status dokumen (CAS + riwayat)
from services import retur_tanpa_harga as _harga   # PP-07 — nilai retur, dan retur yang menunggu harganya
from request_context import active_entity_or
from services import line_scope as _lines      # FASE L — satu pintu normalisasi lini
from services import doc_refs_service as _refs  # INV-REF-04 — sapu tautan sebelum hapus
logger = logging.getLogger(__name__)


RETURNED_STATUS = "returned_supplier"  # status terminal roll (tidak masuk bucket manapun)


async def next_return_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("purchase_returns", "number", "PRET-", width=5, entity_id=entity_id or None,
                                 scheme="shared", kind="pret")


def po_ppn_rate(po: Optional[Dict[str, Any]]) -> float:
    """Tarif efektif PO = ppn_amount ÷ dasar (net_subtotal/dpp) → sudah memuat DPP nilai lain. PP-07 — harga retur PO yang "sudah termasuk
    PPN" memakai harga tanpa PPN-nya (`nilai_retur_beli.hargai`), jadi dasarnya juga tanpa PPN, untuk PO lama sekalipun."""
    from services.po_pricing import tanpa_ppn
    _po_ppn = float((po or {}).get("ppn_amount", 0) or 0)
    _po_base = float((po or {}).get("net_subtotal") or (po or {}).get("dpp") or (po or {}).get("total_amount") or 0)
    _po_base *= tanpa_ppn(po or {})
    return round(_po_ppn / _po_base * 100.0, 4) if (_po_ppn > 0 and _po_base > 0) else 0.0


async def next_debit_note_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("purchase_returns", "debit_note_number", "DN-", width=5, entity_id=entity_id or None,
                                 scheme="shared", kind="dn_retur_beli")


def _tolak_beda_pemasok(ret: Dict[str, Any], po: Optional[Dict[str, Any]], langkah: str) -> None:
    """PP-12 — nota debit selalu ke pemasok PO-nya (`isi_tagihan.beda_pemasok`): diperiksa saat dibuat, disetujui, dan diterima pemasoknya."""
    from services.isi_tagihan import beda_pemasok
    if po and (beda := beda_pemasok(ret, po)):
        raise ValueError(f"Retur ini tidak bisa dicatat: {beda}. {langkah}")


async def create_purchase_return(payload, created_by: str, doc_id: str = "") -> Dict[str, Any]:
    """Buat dokumen retur beli (draft/pending). `doc_id` (G7-T2) = id tetap: diulang sesudah server mati tidak membuat yang kedua."""
    if doc_id and (ada := await db.purchase_returns.find_one({"id": doc_id}, {"_id": 0})):
        if (ada.get("saga_lock") or {}).get("action") == AKSI_AJUKAN:
            await _ajukan_dan_lepas(ada)
        return await _taut_asal(ada)
    supplier_id = payload.supplier_id
    supplier_name = ""
    sup: Dict[str, Any] = {}
    if supplier_id:
        sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}) or {}
        if not sup:
            raise ValueError("Supplier tidak ditemukan")
        from services import vendor_kind as _vk   # G4-C (VB-1) — retur beli hanya ke pemasok produk (R1: 409)
        _vk.tolak_bukan_produk(sup, "retur pembelian")
        supplier_name = sup.get("name", "")

    po = None
    warehouse_id = payload.warehouse_id
    # FASE E-1 (E1.10) — retur beli milik badan usaha konteks bila tak disebut.
    entity_id = payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID)
    if payload.po_id:
        po = await db.purchase_orders.find_one({"id": payload.po_id}, {"_id": 0})
        if not po:
            raise ValueError("Purchase Order tidak ditemukan")
        if not sup and po.get("supplier_id"):   # G4-C R1 (keputusan lead, probe P5) — pemasok dari PO juga dipagari
            from services import vendor_kind as _vk
            _vk.tolak_bukan_produk(await db.suppliers.find_one({"id": po["supplier_id"]}, {"_id": 0}) or {},
                                   "retur pembelian")
        supplier_id = supplier_id or po.get("supplier_id", "")
        supplier_name = supplier_name or po.get("supplier_name", "")
        _tolak_beda_pemasok({"supplier_id": supplier_id, "supplier_name": supplier_name}, po, "Pilih pemasok itu, atau kosongkan PO-nya.")
        warehouse_id = warehouse_id or po.get("warehouse_id", "")
        entity_id = (payload.entity_id or po.get("entity_id")
                     or active_entity_or(DEFAULT_ENTITY_ID))

    if not supplier_name:
        raise ValueError("Supplier wajib dipilih")
    if not warehouse_id:
        raise ValueError("Gudang wajib dipilih")

    # R4 (§J) — hormati kebijakan retur supplier & asal barang (impor vs lokal).
    if not sup and supplier_id:
        sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}) or {}
    from services.return_policy_service import resolve_supplier_return_policy
    pol = resolve_supplier_return_policy(sup, po)
    if pol.get("recommend_regrade_local") and not getattr(payload, "bypass_import_policy", False):
        raise ValueError(
            f"Barang IMPOR dari '{supplier_name}' tidak dapat diretur ke supplier "
            f"(returnable_to_supplier=false). Rekomendasi: REGRADE + jual lokal "
            f"(gunakan release karantina dengan grade B/C atau transfer/regrade R3).")

    # Enrich items dengan nama produk + subtotal
    from services import nilai_retur_beli as _nilai
    from services.muat_data import produk_untuk
    products = await produk_untuk(it.product_id for it in payload.items)
    items: List[Dict[str, Any]] = []
    for it in payload.items:
        prod = products.get(it.product_id)
        if not prod:
            raise ValueError(f"Produk {it.product_id} tidak ditemukan")
        # H4 — UOM otoritatif dari master produk (base_unit), bukan dari klien.
        unit = prod.get("base_unit") or (it.unit if it.unit else "") or "meter"
        roll_ids = list(getattr(it, "roll_ids", []) or [])
        roll_meta: List[Dict[str, Any]] = []
        # Audit pola Lurik (22 Okt) — qty & harga yang dikirim dalam satuan lain (mis. satuan PO "meter") DIKONVERSI ke
        # satuan dasar; dulu angkanya dipakai mentah lalu diberi label satuan dasar (100 meter tercatat 100 yard).
        from services.roll_service import to_base_qty
        in_unit = (getattr(it, "unit", "") or "").strip() or unit
        qty_in = float(it.quantity or 0)
        qty = round(await to_base_qty(prod, qty_in, in_unit), 2) if qty_in > 0 else 0.0
        price = it.price if it.price > 0 else 0.0
        if price > 0 and qty_in > 0 and qty > 0 and abs(qty - qty_in) > 1e-6:
            price = round(price * qty_in / qty, 2)        # harga per satuan kirim → per satuan dasar
        khusus = {"harga_ketik": price} if po and price > 0 and await _nilai.harga_khusus(po, prod, price) else {}
        if roll_ids:
            # Retur PRESISI: qty, lot & harga diturunkan dari roll asal yang dipilih.
            sel = await db.inventory_rolls.find(
                {"id": {"$in": roll_ids}, "product_id": it.product_id}, {"_id": 0}).to_list(1000)
            if not sel:
                raise ValueError(f"Roll asal untuk {prod.get('sku')} tidak ditemukan.")
            asing = {r["owner_entity_id"] for r in sel if r.get("owner_entity_id")} - {entity_id}
            if asing:   # G3-A — nota debit & jurnal PT ini tidak boleh mengeluarkan stok PT lain
                from services.work_labels import entity_names
                nama = await entity_names([*asing, entity_id])
                rolls = ", ".join(str(r.get("roll_no") or r["id"]) for r in sel if r.get("owner_entity_id") in asing)
                raise ValueError(f"Roll {rolls} milik {', '.join(sorted(nama.get(x) or x for x in asing))}, bukan "
                                 f"{nama.get(entity_id) or entity_id}. Buat returnya atas nama PT pemilik rollnya.")
            roll_qty = round(sum(float(r.get("length_remaining", 0) or 0) for r in sel), 2)
            if qty > 0:   # P18 PRET-05 — jangan diam-diam memotong qty yang diminta ke panjang roll
                if qty > roll_qty + 0.01:
                    raise ValueError(f"Qty retur {prod.get('sku') or it.product_id} ({qty_in:g} {in_unit}) melebihi sisa roll "
                                     f"yang dipilih ({roll_qty:g} {prod.get('base_unit', '')}). Kurangi qty atau pilih roll lain.")
            qty = roll_qty if qty <= 0 else min(qty, roll_qty)   # keduanya satuan dasar
            roll_meta = [{"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "lot": r.get("lot", ""), "grade": r.get("grade") or "",
                          "length_remaining": float(r.get("length_remaining", 0) or 0),
                          "supplier_invoice_no": r.get("supplier_invoice_no", ""),
                          "po_number": r.get("po_number", "")} for r in sel]
        asal = {}
        if price <= 0:
            asal = await _nilai.sumber_harga(prod, po=po, supplier_id=supplier_id, entity_id=entity_id, rolls=sel if roll_ids else [])
            price = asal.get("price") or 0.0   # tidak diketahui → returnya tetap tersimpan, nilainya kosong sampai diisi (`retur_tanpa_harga`)
        items.append({
            "product_id": it.product_id, "sku": prod.get("sku", ""),
            "product_name": prod.get("name", ""), "quantity": float(qty),
            "unit": unit, "price": price, "price_source": asal.get("source") or "manual", "price_ref": asal.get("ref") or "", **khusus,
            **({"quantity_input": qty_in, "unit_input": in_unit} if in_unit != unit and qty_in > 0 else {}),
            "reason": it.reason, "condition": it.condition,
            "roll_ids": roll_ids, "rolls": roll_meta,
            # 23 Okt — qty & detail (alasan, kondisi, checklist) PER ROLL, bentuk sama dengan retur pelanggan.
            "roll_qtys": {m["roll_id"]: round(m["length_remaining"], 2) for m in roll_meta},
            "roll_details": {k: (v.dict() if hasattr(v, "dict") else dict(v or {}))
                             for k, v in (getattr(it, "roll_details", None) or {}).items()},
            "lots": sorted({m["lot"] for m in roll_meta if m.get("lot")}),
            # FASE L — snapshot lini kerja MD (retur beli masuk papan lini yang sama
            # dengan pembeliannya).
            "line_code": _lines.norm(prod.get("line_code")),
            # FASE U — jumlah roll yang dikembalikan ke supplier = roll NYATA yang dipilih
            # (bukan diketik): `roll_ids` sudah ada sejak FASE E, sekarang ikut terbaca
            # sebagai satuan kedua di layar, PDF, dan CSV.
            "qty_rolls": (len(roll_meta) if roll_meta else None),
        })
        from services.return_rolls_service import normalize_roll_details
        normalize_roll_details(items[-1], summarize_reason=False, default_condition=it.condition)

    supplier_flow = bool(getattr(payload, "supplier_flow", False))
    if supplier_flow:
        await _pegang.wajib_pilih_roll(items, entity_id)
    number = await next_return_number(entity_id)   # KP-T5 — PT dokumen (N1)
    now = now_iso()
    ret_id = doc_id or new_id("pret")
    # PP-12 — barang yang sudah ditagih dinilai dari tagihannya, yang belum dari PO; PPN-nya ikut (KN-B21). Tanpa PO: dari harga barisnya.
    nilai = await _nilai.hargai(items, po, kecuali=ret_id)
    doc = {
        "id": ret_id, "number": number,
        "supplier_id": supplier_id, "supplier_name": supplier_name,
        "po_id": payload.po_id, "po_number": (po or {}).get("po_number", ""),
        "warehouse_id": warehouse_id,
        "warehouse_name": await _wh_name(warehouse_id),
        "entity_id": entity_id,
        **nilai,
        # FASE L — turunan baris (chip penyaring lini di layar Retur Beli).
        "line_codes": _lines.codes_from_items(items),
        "reason": payload.reason, "notes": payload.notes,
        "status": "pending_approval" if payload.submit_now else "draft",
        "debit_note_number": "", "stock_adjusted": False,
        # R4 — supplier RMA lifecycle + link retur jual→beli + snapshot kebijakan (§J)
        "supplier_flow": supplier_flow,
        "supplier_status": prs.REQUESTED if supplier_flow else prs.SUP_NONE,
        "supplier_outcome": "",
        "origin_type": pol.get("origin_type", "local"),
        "origin_sales_return_id": getattr(payload, "origin_sales_return_id", "") or "",
        "origin_sales_return_number": "",
        "return_policy_snapshot": {
            "origin_type": pol.get("origin_type"),
            "returnable_to_supplier": pol.get("returnable_to_supplier"),
            "refund_modes": (pol.get("policy") or {}).get("refund_modes", []),
        },
        "shipped_at": None, "accepted_at": None, "goods_back_at": None,
        "created_by": created_by, "approved_by": None, "approved_at": None,
        "rejected_by": None, "rejected_at": None, "reject_reason": None,
        "created_at": now, "updated_at": now,
    }
    if supplier_flow and payload.submit_now and _pegang.roll_ids(doc):   # PP-06 — lahir bersama kuncinya: mati selagi memegang rollnya diteruskan
        from services import atomic_claim as _saga
        doc["saga_lock"] = _saga.kunci_baru(AKSI_AJUKAN, created_by, {"actor": created_by, "gagal": "hapus"})
    await db.purchase_returns.insert_one(doc)
    doc.pop("_id", None)
    if doc.get("saga_lock"):
        await _ajukan_dan_lepas(doc)
        doc = await db.purchase_returns.find_one({"id": ret_id}, {"_id": 0}) or doc      # jumlahnya mengikuti panjang roll yang ditahan
        doc.pop("saga_lock", None)
    return await _taut_asal(doc)


AKSI_AJUKAN = "purchase_return_ajukan"


async def _ajukan_dan_lepas(doc: Dict[str, Any]) -> None:
    """Pegang rollnya di bawah kunci yang lahir bersama statusnya; tidak bisa dipegang → `ValueError` dengan sebabnya, pengajuannya sudah diurungkan."""
    from services import niat as _niat
    from services import pegangan
    pegangan.pegang_kunci("purchase_returns", doc)
    hasil = await _niat.jalankan("purchase_returns", doc, _tuntaskan_ajukan)
    if hasil.get("batal"):
        raise ValueError(hasil["batal"])


async def _tuntaskan_ajukan(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """PP-06 (PG-849) — semua rollnya dipegang, atau tidak satu pun dan pengajuannya kembali seperti sebelum ditekan. Aman diulang."""
    try:
        await _pegang.ajukan(ret, n["actor"])
    except ValueError as exc:
        if n["gagal"] == "hapus":      # belum pernah ada sebelum tombolnya ditekan
            await _refs.safe_unlink_all("purchase_return", ret["id"])
            await db.purchase_returns.delete_one({"id": ret["id"], "status": "pending_approval", "saga_lock.token": ret["saga_lock"]["token"]})
        else:
            await _prds.transition(ret["id"], "submit_batal", "draft", actor_name=n["actor"], note=str(exc)[:300], frm=["pending_approval"])
        # returnya tidak jadi ada (atau kembali draf): jangan menyuruh membatalkan retur bernomor yang tidak bisa dicari
        sebab = str(exc).replace(f" untuk retur {ret.get('number', '')}. {_pegang.SARAN}", ". Lepas dulu dari dokumen itu, atau keluarkan rollnya dari retur ini.")
        return {"batal": f"Retur belum {'dibuat' if n['gagal'] == 'hapus' else 'diajukan'}. {sebab}"}
    await _taut_asal(ret)
    return {}


async def _taut_asal(doc: Dict[str, Any]) -> Dict[str, Any]:
    if doc.get("po_id"):
        await _refs.safe_link(("purchase_return", doc["id"]), ("purchase_order", doc["po_id"]),
                              "reverses", note="retur beli atas PO")
    # FASE E-9 (E9.6) — sambungan TERAKHIR rantai retur: kalau barang yang diretur ke
    # supplier ini datang kembali lewat RETUR ANTAR-PT, kedua dokumen harus saling
    # menunjuk. Tanpa ini rantai "retur pelanggan → retur antar-PT → retur beli" putus
    # di sambungan ketiga dan tidak ada layar yang bisa menjawab "kainnya ke mana?".
    await _link_interco_return_chain(doc)
    return safe_doc(doc)


async def _link_interco_return_chain(ret: Dict[str, Any]) -> None:
    """Tautkan retur beli ke RETUR ANTAR-PT yang mengembalikan barangnya (E9.6).

    Jejaknya dibaca dari roll: `acquired`/`acquired_history` menunjuk tugas gudang,
    dan tugas gudang retur antar-PT membawa `interco_return_pair_id`.
    """
    roll_ids = [rid for it in ret.get("items", []) for rid in (it.get("roll_ids") or [])]
    if not roll_ids:
        return
    try:
        rolls = await db.inventory_rolls.find(
            {"id": {"$in": roll_ids}},
            {"_id": 0, "acquired": 1, "acquired_history": 1}).to_list(500)
        refs = set()
        for r in rolls:
            for acq in [r.get("acquired") or {}] + list(r.get("acquired_history") or []):
                if acq.get("via") == "transfer" and acq.get("ref_id"):
                    refs.add(acq["ref_id"])
        if not refs:
            return
        trfs = await db.warehouse_transfers.find(
            {"id": {"$in": list(refs)}, "interco_return_pair_id": {"$nin": [None, ""]}},
            {"_id": 0, "interco_return_pair_id": 1}).to_list(200)
        pairs = {t["interco_return_pair_id"] for t in trfs if t.get("interco_return_pair_id")}
        if not pairs:
            return
        from services import doc_refs_service as _refs
        for pair in pairs:
            # Sisi PENERIMA barang (nota kredit) = badan usaha yang kini meretur ke supplier.
            icr = await db.interco_returns.find_one(
                {"return_pair_id": pair, "role": "receiver"},
                {"_id": 0, "id": 1, "number": 1}) or {}
            if not icr.get("id"):
                continue
            await _refs.safe_link(("interco_return", icr["id"]),
                                  ("purchase_return", ret["id"]), "child",
                                  note="Barang yang kembali dari badan usaha lain diteruskan ke supplier")
            await db.purchase_returns.update_one(
                {"id": ret["id"]},
                {"$set": {"origin_interco_return_id": icr["id"],
                          "origin_interco_return_number": icr.get("number", ""),
                          "updated_at": now_iso()}})
            # Dokumen yang dikembalikan ke pemanggil WAJIB ikut membawa tautannya —
            # kalau hanya Mongo yang diperbarui, layar yang baru saja membuat retur
            # ini tidak pernah menampilkan asal barangnya (harus muat-ulang dulu).
            ret["origin_interco_return_id"] = icr["id"]
            ret["origin_interco_return_number"] = icr.get("number", "")
    except Exception as exc:  # noqa: BLE001 — pelengkap jejak, bukan syarat sah dokumen
        print(f"[purchase_return] tautan rantai retur antar-PT gagal: {exc}")


async def submit_purchase_return(return_id: str, submitted_by: str = "") -> Dict[str, Any]:
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if ret["status"] != "draft":
        raise ValueError("Hanya draft yang bisa disubmit")
    # FIX-6 — tabel transisi dokumen retur beli (CAS + status_history). PP-06 — bersama kuncinya: mati selagi memegang rollnya diteruskan.
    from services import atomic_claim as _saga
    kunci = {"saga_lock": _saga.kunci_baru(AKSI_AJUKAN, submitted_by, {"actor": submitted_by, "gagal": "draf"})} \
        if ret.get("supplier_flow") and _pegang.roll_ids(ret) else {}
    doc = await _prds.transition(return_id, "submit", "pending_approval", actor_name=submitted_by, extra_filter={"saga_lock": {"$exists": False}},
                                 set_fields={"submitted_at": now_iso(), "submitted_by": submitted_by, **kunci})
    if not doc:
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang.")
    if kunci:
        await _ajukan_dan_lepas(doc)
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


async def approve_and_adjust_stock(return_id: str, approved_by: str, notes: str = "", nilai_diperiksa: Any = None) -> Dict[str, Any]:
    """Approve retur beli. PP-07 — `nilai_diperiksa` = nilai yang dilihat penyetujunya dan dipakai memeriksa wewenangnya (kosong = yang
    tersimpan di returnya); yang akan dibukukan lain dari itu → `AngkaBerubah`, bukan disetujui dengan nilai yang belum dilihat.

    - DIRECT (supplier_flow=False): langsung konsumsi roll available → Nota Debit → kurangi AP → jurnal GL.
      (supplier_status di-set 'accepted_supplier', outcome default 'ap_credit'.)
    - RMA (supplier_flow=True): approve menahan rollnya (P2-A, `retur_beli_roll`) lalu status→approved; stok & DN & GL BELUM.
      Efek fisik/finansial menyusul via ship_to_supplier → supplier_accept/supplier_reject → goods_back.
    """
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    # IX-17 — retur yang approved tetapi jurnalnya gagal boleh dilanjutkan (idempotent: stok/AP tidak diulang).
    if ret["status"] == "approved" and ret.get("gl_status") == "failed":
        return await _finalize_supplier_return_financials(
            ret, actor=approved_by, notes=notes or ret.get("decision_notes", ""),
            outcome=ret.get("supplier_outcome") or prs.OUTCOME_AP_CREDIT)
    if ret["status"] not in ("draft", "pending_approval"):
        raise ValueError(f"Retur {ret['number']} sudah {ret['status']}")
    _tolak_beda_pemasok(ret, await db.purchase_orders.find_one({"id": ret.get("po_id") or "-"}, {"_id": 0}), "Tolak retur ini, lalu buat lagi untuk pemasok yang mengirim barangnya.")
    await _barang_retur_qc_ada(ret)
    from services.nilai_retur_beli import pastikan_dilihat, terkini
    kini, dilihat = await terkini(ret), ret.get("grand_total") if nilai_diperiksa is None else nilai_diperiksa   # PP-12 — menurut tagihan dan PO-nya sekarang
    _harga.wajib_berharga(kini)
    await pastikan_dilihat(ret, kini, dilihat)

    if ret.get("supplier_flow"):
        await _pegang.wajib_pilih_roll(ret.get("items") or [], ret.get("entity_id") or "")
        from services import atomic_claim as _saga
        from services import niat as _niat
        kunci = await _saga.claim("purchase_returns", return_id, "purchase_return_approve_rma", actor=approved_by, precondition={
            "status": ret["status"], "grand_total": ret.get("grand_total")}, niat={
                "actor": approved_by, "notes": notes, "sejak_diajukan": await _pegang.yang_dipegang(ret)})
        await _niat.jalankan("purchase_returns", kunci, _tuntaskan_setuju)
        return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))

    # DIRECT — finalisasi penuh (stok + DN + AP + GL).
    return await _finalize_supplier_return_financials(
        ret, actor=approved_by, notes=notes, outcome=prs.OUTCOME_AP_CREDIT, dilihat=dilihat)


async def _tuntaskan_setuju(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    """RMA disetujui: rollnya ditahan dulu, baru statusnya (P2-A). Ada roll yang tidak bisa ditahan → tidak jadi, semuanya dilepas."""
    from services import niat as _niat
    if ret["status"] == "approved":   # server mati sesudah statusnya tertulis
        return
    try:
        await _pegang.tahan(ret, n["actor"])
        if beda := (await _pegang.ikuti_panjang(ret)).get("panjang_disesuaikan"):      # retur lama yang belum memegang rollnya sejak diajukan
            raise ValueError(f"Panjang roll di retur ini sudah berubah: {', '.join(beda)}. Tolak retur ini, lalu buat lagi dengan panjang yang sekarang.")
    except ValueError as exc:      # yang sudah ditahan sejak diajukan tetap ditahan: returnya masih menunggu
        await _pegang.lepas(ret, n["actor"], f"persetujuan retur {ret.get('number', '')} tidak jadi",
                            [r for r in _pegang.roll_ids(ret) if r not in (n.get("sejak_diajukan") or [])])
        raise _niat.belum_berubah(exc)
    if not await _prds.transition(ret["id"], "approve", "approved", actor_name=n["actor"], note=n["notes"], frm=["draft", "pending_approval"],
                                  set_fields={"approved_by": n["actor"], "approved_at": now_iso(), "decision_notes": n["notes"],
                                              "supplier_status": ret.get("supplier_status") or prs.REQUESTED}):
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang.")


async def _barang_retur_qc_ada(ret: Dict[str, Any]) -> None:
    """G7-T (KB-12) — retur dari tolak QC memotong hutang tanpa mengambil stok lagi (rollnya sudah keluar saat QC), jadi
    barang yang benar-benar keluar lewat retur ini diperiksa: retur kembar dari keputusan QC yang dulu terputus tidak
    boleh menagih barang yang sama dua kali."""
    if ret.get("source") != "qc_reject":
        return
    minta = round(sum(float(i.get("qty_base") or 0) for i in ret.get("items") or []), 2)
    keluar = 0.0
    async for m in db.inventory_movements.find({"ref_type": "purchase_return", "ref_id": ret["id"],
                                                "movement_type": "qc_reject_return"}, {"_id": 0, "quantity": 1}):
        keluar += abs(float(m.get("quantity") or 0))
    if keluar < minta - 0.05:
        raise ValueError(f"Barang retur {ret.get('number', '')} tidak lengkap: {keluar:g} dari {minta:g} keluar lewat retur "
                         "ini. Keputusan QC-nya terputus di tengah jalan atau returnya kembar. Lanjutkan keputusan QC "
                         "tugas itu, atau tolak retur ini.")


async def _finalize_supplier_return_financials(ret: Dict[str, Any], actor: str, notes: str,
                                               outcome: str, refund_account_code: str = "",
                                               refund_account_id: str = "", tolakan: Optional[Dict[str, Any]] = None,
                                               dilihat: Any = None) -> Dict[str, Any]:
    """Konsumsi roll (returned_supplier) + Nota Debit + kurangi AP PO + jurnal GL retur beli.
    Dipakai oleh alur DIRECT (approve) & RMA (supplier_accept). Idempotent via stock_adjusted.
    PK-20 — refund: rekening penerima (`refund_account_id`, kosong = rekening tunggal PT untuk jenis kas akun refund)
    diperiksa SEBELUM stok/AP/jurnal; kas refund lewat `cash_ledger.record_return_cash` (pembuat kas satu pintu).
    `tolakan` = isi retur sesudah roll yang ditolak pemasok dikeluarkan (`_tolakan_pemasok`), ditulis bersama hasilnya. `dilihat` = nilai yang
    dilihat penyetujunya; kosong = nilai saat perintahnya datang."""
    return_id = ret["id"]
    now = now_iso()
    entity_id = ret["entity_id"]
    from services.nilai_retur_beli import terkini
    kini = await terkini({**ret, **(tolakan or {})})   # PP-12 — harga di tagihan atau PO-nya dibaca dulu; tetap tidak ada = bukan Rp 0
    if not ret.get("ap_basis"):   # yang jurnalnya gagal dan diulang sudah punya dasar
        _harga.wajib_berharga(kini)
    from services import gl_service as _glp
    await _glp.preflight_posting(entity_id, now)  # IX-17 — periode tertutup ditolak sebelum stok/AP
    if (outcome or "").lower() == prs.OUTCOME_REFUND:
        from services import cash_ledger as _cl
        _acc = refund_account_code or ret.get("refund_account_code") or ""
        refund_account_id = (await _cl.periksa_rekening(
            entity_id, refund_account_id or ret.get("refund_account_id") or "", _cl.cash_type_for(_acc)))["account_id"]

    # GN-07 — klaim retur sebelum roll dikurangi: dua finalisasi bersamaan → satu 409, bukan dua konsumsi. G7-T2 — kuncinya
    # dipegang sampai jurnal dan kasnya tercatat, dan menyimpan isiannya: server yang mati di tengah diteruskan.
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("purchase_returns", return_id, "purchase_return_finalize_stock", actor=actor, precondition={
        "status": ret.get("status"), "grand_total": ret.get("grand_total"), "stock_adjusted": True if ret.get("stock_adjusted") else {"$ne": True},
        **({"supplier_status": ret.get("supplier_status"), "updated_at": ret.get("updated_at")} if tolakan else {})}, niat={
        "actor": actor, "notes": notes, "outcome": outcome, "nilai": kini.get("grand_total") if dilihat is None else dilihat, "refund_account_code": refund_account_code,
        "refund_account_id": refund_account_id, **({"tolakan": tolakan} if tolakan else {})})
    await _niat.jalankan("purchase_returns", kunci, _tuntaskan_finalisasi)
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


KUNCI_PO = "purchase_return_po"


@asynccontextmanager
async def _kunci_po(ret: Dict[str, Any], actor: str):
    """PP-12 — pembukuan dan pembatalan retur bergantian dengan tagihan (`tagihan_po_service.kunci_po`), pembatalan tagihan, dan retur lain
    atas PO yang sama: nilai dan dasar jurnalnya dibaca dari keadaan yang tidak sedang diubah siapa pun. Urutannya selalu dokumennya, PO-nya,
    lalu roll dan hutang. PO yang sedang dipakai ditunggu sebentar; masih dipakai → 409 dan returnya utuh.

    Kuncinya mencatat returnya. Server mati di tengah → kuncinya tetap terpasang, jadi tidak ada tagihan yang membaca pembukuan setengah jadi,
    dan retur itu sendiri mengambilnya lagi saat diteruskan (`paksa`: kunci returnya sudah dimenangkan, jadi proses lamanya pasti mati)."""
    from services import atomic_claim as saga
    from services import niat
    po_id = ret.get("po_id")
    if not po_id or not await db.purchase_orders.find_one({"id": po_id}, {"_id": 1}):
        yield
        return
    try:
        lk = await saga.ambil_alih("purchase_orders", po_id, KUNCI_PO, paksa=True, retur=ret["id"]) or await saga.claim_tunggu(
            "purchase_orders", po_id, KUNCI_PO, actor=actor, niat={"retur": ret["id"]})
    except HTTPException as exc:
        diteruskan = (ret.get(saga.LOCK) or {}).get("sejak")   # percobaan pertamanya mungkin sudah menulis: kunci returnya jangan dilepas
        raise (exc if diteruskan else niat.belum_berubah(exc))
    try:
        yield
    finally:
        await saga.release("purchase_orders", po_id, lk[saga.LOCK]["token"])


async def lanjutkan_dari_po(po: Dict[str, Any], aktor: Dict[str, Any]) -> Any:
    """Kunci PO yang ditinggalkan retur yang servernya mati. Returnya yang diteruskan: ia mengambil kunci ini lagi lalu melepasnya. Retur yang
    sudah tuntas (atau belum sempat mulai) tidak punya kunci lagi, jadi kunci PO-nya tinggal dilepas."""
    from services import niat
    ret = await db.purchase_returns.find_one({"id": po["saga_lock"]["niat"]["retur"]}, {"_id": 0})
    if ret and niat.pelanjut_kunci((ret.get("saga_lock") or {}).get("action")):
        return await lanjutkan(ret, aktor)

    async def lepas(_po: Dict[str, Any], _n: Dict[str, Any]) -> None:
        return None
    return await niat.teruskan("purchase_orders", po, KUNCI_PO, lepas)


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """G7-T2 — retur beli yang servernya mati di tengah: setujui, kirim, barang kembali, dan batalkan."""
    from services import niat as _niat
    aksi = doc["saga_lock"]["action"]
    return await _niat.teruskan("purchase_returns", doc, aksi, {
        "purchase_return_finalize_stock": _tuntaskan_finalisasi, "purchase_return_ship_to_supplier": _tuntaskan_kirim,
        "purchase_return_approve_rma": _tuntaskan_setuju, "purchase_return_cancel_rma": _tuntaskan_batal_rma,
        "purchase_return_reject": _tuntaskan_tolak, AKSI_AJUKAN: _tuntaskan_ajukan,
        "purchase_return_partial_goods_back": _tuntaskan_kembali, "purchase_return_goods_back": _tuntaskan_kembali,
        "purchase_return_reverse": _tuntaskan_batal}[aksi])


async def _tuntaskan_finalisasi(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Pembukuan retur di bawah kunci `ret`, lalu kunci PO-nya."""
    async with _kunci_po(ret, n["actor"]):
        await _bukukan(ret, n)


async def _bukukan(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Semua tulisan finalisasi, di bawah kunci `ret` dan PO-nya; tiap langkah aman diulang. Jurnal atau penyelesaian yang ditolak sesudah stoknya
    tercatat melepas kuncinya (IX-17: returnya disetujui ulang untuk melanjutkan)."""
    from services import gl_service as _glp
    from services import niat as _niat
    return_id, now, warehouse_id, entity_id = ret["id"], now_iso(), ret["warehouse_id"], ret["entity_id"]
    actor, notes, outcome = n["actor"], n["notes"], n["outcome"]
    refund_account_code, refund_account_id = n["refund_account_code"], n["refund_account_id"]
    remedy = (ret.get("remedy") or {}).get("choice") if ret.get("source") == "qc_reject" else None
    from services import nilai_retur_beli as _nilai
    if "nilai" in n and not ret.get("ap_basis") and (ret.get("stock_adjusted") or not await _sudah_keluar(ret)):
        try:   # PP-12 — PO-nya sudah terkunci: nilainya tidak bisa berubah lagi sesudah ini. Lain dari yang dilihat = ditolak selagi belum ada yang keluar.
            # Yang dibandingkan retur seutuhnya, seperti yang tampil di layar; roll yang ditolak pemasok baru dikeluarkan sesudahnya.
            await _nilai.pastikan_dilihat(ret, await _nilai.terkini(ret), n["nilai"])
        except _nilai.AngkaBerubah as exc:
            raise _niat.belum_berubah(exc)
    isi_baru: Dict[str, Any] = {}
    if not ret.get("stock_adjusted"):
        isi_baru = n.get("tolakan") or {}   # P2-A — ditulis bersama `stock_adjusted` di bawah
        ret = {**ret, **isi_baru}
    if not ret.get("stock_adjusted"):
        segments, effects = set(), []
        try:
            lama = await _sudah_keluar(ret)
            for baris, item in enumerate(ret.get("items", [])):
                if float(item.get("quantity", 0)) <= 0:
                    continue
                effects += await _consume_return_rolls(item, warehouse_id, entity_id, ret, baris=baris,
                                                       lama=[e for e in lama if e["baris"] == baris])
        except ValueError as exc:
            await _undo_return_effects(effects, ret)
            await _saldo_produk(ret)
            raise _niat.belum_berubah(exc)
        for e in effects:
            segments.add((e["product_id"], e["warehouse_id"], entity_id))
        for (pid, wid, eid) in segments:
            await rebuild_balance(pid, wid, eid)
        await hak_roll.sesudah_fakta({"product_id": e["product_id"], "owner_entity_id": entity_id} for e in effects
                                     if e["prev_status"] == "available")
        await _lepas_sisa(ret)
        # PK-27 (IV-06) — nilai buku roll yang keluar (potret, ditulis sekali bersama `stock_adjusted`, `02` D3);
        # panggilan ulang (stok sudah disesuaikan) memakai nilai tersimpan.
        book = {"book_value": from_cents(sum(e["value_sen"] for e in effects)),
                "book_value_rolls": [{"roll_id": e["roll_id"], "qty": e["qty"], "unit_cost": e["unit_cost"],
                                      "value": from_cents(e["value_sen"])} for e in effects]}
    else:
        book = {}
    # PP-12 — nilainya dihitung di sini: PO-nya terkunci dan barangnya sudah keluar, jadi tidak ada lagi yang bisa berubah sebelum dasarnya ditulis.
    if nilai_kini := await _nilai.segarkan(ret, ganti_barang=remedy == "replace"):
        isi_baru, ret = {**isi_baru, **nilai_kini}, {**ret, **nilai_kini}

    # FIX-6 (D2) — "ganti barang" bukan pengurang tagihan: tidak menerbitkan Nota Debit (nomor dokumen = nomor retur).
    # KP-T5 — Nota Debit bernomor menurut PT dokumen (N1).
    debit_note = ret.get("debit_note_number") or ("" if remedy == "replace" else await next_debit_note_number(entity_id))
    # PK-28 (IV-03) — dasar jurnal retur (akun yang didebit) ditentukan SEKALI dan disimpan bersama niatnya; ulang
    # posting memakai dasar tersimpan (faktur yang terbit sesudahnya tidak mengubah dasar retur ini).
    # R0 (integrasi FIX-6, keputusan pemilik 10 Nov D2) — "ganti barang" SELALU membalik GR-IR (barang pengganti
    # menerbitkan GR baru; tagihan tetap). Jurnal `gr_ir` PK-28 = pembalik GR-IR neto tanpa PPN — satu pintu posting.
    ap_basis = ret.get("ap_basis") or ("gr_ir" if remedy == "replace"
                                        else await _glp.purchase_return_basis(ret, outcome))
    _approved_set = {
        **isi_baru, "stock_adjusted": True, "debit_note_number": debit_note,
        "approved_by": ret.get("approved_by") or actor,
        "approved_at": ret.get("approved_at") or now,
        "decision_notes": notes,
        "supplier_status": prs.ACCEPTED, "supplier_outcome": ("replacement" if remedy == "replace" else outcome),
        "accepted_at": ret.get("accepted_at") or now, "accepted_by": ret.get("accepted_by") or actor,
        "gl_status": "pending", "ap_basis": ap_basis, **book,
    }
    # FIX-6 — status lewat tabel transisi dokumen (CAS status asal + status_history); kunci saga dicabut.
    if ret.get("status") == "approved":   # RMA diterima supplier / lanjutan IX-17: status tidak berganti
        await db.purchase_returns.update_one({"id": return_id, "status": "approved"},
                                             {"$set": {**_approved_set, "updated_at": now}})
    elif not await _prds.transition(return_id, "approve", "approved", actor_name=actor, note=notes,
                                    frm=["draft", "pending_approval"], set_fields=_approved_set):
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang.")
    if remedy:
        # FIX-6 (keputusan pemilik 10 Nov, D2) — tolak QC + retur: efek AP & PO pilihan per kasus. Jurnalnya TIDAK di sini
        # (R0): lewat satu pintu `post_purchase_return` di bawah dengan `ap_basis` di atas.
        from services import purchase_return_remedy as _prr
        fresh = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
        try:
            res = await _prr.apply_on_approve(fresh, actor)
        except Exception as exc:  # noqa: BLE001 — terlihat & bisa dilanjutkan (IX-17: setujui ulang)
            await db.purchase_returns.update_one({"id": return_id}, {"$set": {
                "gl_status": "failed", "gl_error": str(exc)[:300], "updated_at": now_iso()}})
            raise _niat.belum_berubah(ValueError(
                f"Retur tercatat, tetapi penyelesaian '{(fresh.get('remedy') or {}).get('label', '')}' "
                f"gagal: {exc}. Setujui ulang untuk melanjutkan."))
        await db.purchase_returns.update_one({"id": return_id}, {"$set": {"remedy_result": res}})

    is_refund = (outcome or "").lower() == prs.OUTCOME_REFUND
    # IX-16 — SATU kontrak nilai: gross (= grand_total = net barang + PPN) dipakai AP, GL dan kas.
    gross_value = round(float(ret.get("grand_total") or (float(ret.get("total_amount", 0) or 0)
                                                        + float(ret.get("ppn_amount", 0) or 0))), 2)
    # ap_credit → kurangi hutang (AP) pada PO terkait. refund → AP tak berubah (supplier bayar tunai).
    # R0 — retur ber-pilihan FIX-6: AP sudah diurus `apply_on_approve` (ganti barang = tagihan tetap, D2).
    if ret.get("po_id") and not is_refund and not ret.get("ap_adjusted") and not remedy:
        # KN-B20 — basis hutang PO termasuk PPN (grand_total), maka nilai retur yang
        # dikurangkan juga termasuk PPN-nya; dulu PO yang diretur penuh menyisakan
        # hutang sebesar PPN selamanya.
        from services.purchase_return_remedy import hutang_po_sekali
        await hutang_po_sekali(ret["po_id"], f"{return_id}:hutang", gross_value)
        await db.purchase_returns.update_one({"id": return_id}, {"$set": {"ap_adjusted": True}})

    # R5.3 (PRET-GL) — pemisahan GL by outcome:
    #   ap_credit → Dr Hutang/GR-IR / Cr Persediaan [+ reversal PPN]  (potong AP via Nota Debit)
    #   refund    → Dr Kas/Bank        / Cr Persediaan [+ reversal PPN]  (supplier kembalikan dana)
    fresh = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    from services import gl_service
    from services import cash_ledger as _cl
    # Kas & Bank 1 — akun kas jurnal refund = `akun_refund` (sub-akun rekening penerima bila PT sudah memakai akun per
    # rekening); kode pemilih (jenis kas) tetap disimpan di retur.
    ak = await _cl.akun_refund(entity_id, refund_account_id,
                               refund_account_code or ret.get("refund_account_code") or "")
    acc = ak["kode_pilihan"]
    jurnal = await gl_service.post_durable("purchase_returns", return_id, lambda: gl_service.post_purchase_return(
        fresh, amount=gross_value,
        ppn=float(fresh.get("ppn_amount", 0) or fresh.get("ppn", 0) or 0),
        label=debit_note or fresh.get("number", ""),   # ganti barang: tanpa Nota Debit → nomor retur
        outcome=outcome, cash_account_code=(ak["account_code"] if is_refund else ""), ap_basis=ap_basis,
        book_value=fresh.get("book_value")), source_type="purchase_return", source_id=return_id)
    if jurnal["gl_status"] == "failed":
        raise _niat.belum_berubah(ValueError(
            f"Stok/AP retur tercatat, tetapi jurnal gagal: {jurnal['gl_error']}. Setujui ulang untuk melanjutkan posting."))
    await _record_book_value_posting(fresh, gross_value)   # PK-27
    # refund tunai → catat kas MASUK (buku kas/bank).
    if is_refund:
        try:
            from services import cash_ledger
            ctxn = await cash_ledger.record_return_cash(
                direction="in", amount=gross_value, account_code=ak["account_code"], cash_type=ak["cash_type"],
                category="Refund Retur Beli (Supplier)",
                description=f"Refund tunai supplier — retur beli {debit_note} ({fresh.get('supplier_name', '')})",
                entity_id=entity_id, ref_type="purchase_return", ref_id=return_id,
                journal_entry_id=jurnal["journal_entry_id"], created_by=actor, account_id=refund_account_id)
            if ctxn:
                await db.purchase_returns.update_one({"id": return_id}, {"$set": {
                    "cash_txn_id": ctxn.get("id"), "cash_txn_number": ctxn.get("number"),
                    "refund_account_code": acc, "refund_account_id": ctxn.get("account_id", ""),
                    "updated_at": now_iso()}})
        except Exception as e:  # noqa: BLE001
            import logging
            logging.getLogger("cash.refund").exception(
                "Gagal catat kas refund retur beli %s: %s", return_id, e)


async def _lepas_sisa(ret: Dict[str, Any]) -> None:
    """G7-T2 — sisa roll yang hanya sebagian diretur: tahanannya selama retur berjalan selesai bersama returnya. Dulu sisanya
    tertinggal di karantina tanpa ada yang bisa membebaskannya."""
    ditolak = {e.get("roll_id") for e in ret.get("supplier_rejected_rolls") or []}
    await _pegang.lepas(ret, "Sistem", f"sisa roll yang tidak ikut diretur ({ret.get('number', '')})",
                        [r for r in _pegang.roll_ids(ret) if r not in ditolak])


_status_asal = _pegang.status_asal


async def _saldo_produk(ret: Dict[str, Any]) -> None:
    """Saldo semua gudang untuk barang retur ini dihitung ulang dari rollnya (sesudah pengeluaran yang diurungkan)."""
    async for b in db.inventory_balances.find({"product_id": {"$in": [i.get("product_id") for i in ret.get("items") or []]},
                                               "owner_entity_id": ret["entity_id"]}, {"_id": 0, "product_id": 1, "warehouse_id": 1}):
        await rebuild_balance(b["product_id"], b["warehouse_id"], ret["entity_id"])


async def _record_book_value_posting(ret: Dict[str, Any], gross_value: float) -> None:
    """PK-27 (IV-06) — `book_value_diff` (nilai buku roll − nilai nota tanpa PPN) dan `book_value_posted` (selisih itu
    sudah ada di jurnal retur: nol, atau jurnal memuat baris `retur.selisih_retur_beli`). Retur lama tanpa
    `book_value` tidak disentuh."""
    from services import gl_service
    if ret.get("book_value") is None:
        return
    ppn = float(ret.get("ppn_amount", 0) or ret.get("ppn", 0) or 0)
    diff = gl_service.purchase_return_book_diff(amount=round(gl_service.nilai_barang_retur(ret, gross_value, ppn) + gl_service.retur_belum_ditagih(ret), 2), book_value=ret["book_value"])
    je = await db.journal_entries.find_one(
        {"source_type": "purchase_return", "source_id": ret["id"], "status": {"$ne": "void"}}, {"_id": 0, "lines": 1})
    posted = to_cents(diff) == 0 or any(ln.get("mapping_key") == gl_service.PURCHASE_RETURN_VARIANCE_KEY
                                        for ln in (je or {}).get("lines") or [])
    await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {
        "book_value_diff": diff, "book_value_posted": bool(posted)}})


# ─── R4 — Supplier RMA lifecycle ─────────────────────────────────────────────

async def _claim_window_check(ret: Dict[str, Any], sent_at: str) -> Dict[str, Any]:
    """KLR-09 — batas klaim supplier = tanggal klaim diajukan/dikirim (bukan tanggal barang berangkat/diterima supplier)."""
    from services import return_policy_service as rps
    ids = [rid for it in ret.get("items", []) for rid in (it.get("roll_ids") or [])]
    if not ids:
        return {"sent_at": sent_at, "receivings": [], "late_roll_ids": [], "within_window": None}
    rolls = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "po_id": 1, "acquired": 1,
                                                                "acquired_history": 1, "created_at": 1, "received_at": 1}).to_list(len(ids))
    assume = await rps.return_assumptions(ret.get("entity_id", ""))
    rows = await rps.supplier_deadlines(rolls, int(assume["supplier_window_days"]))
    late = [rid for g in rows if g.get("deadline") and tanggal_buku(sent_at) > g["deadline"][:10] for rid in g["roll_ids"]]
    return {"sent_at": sent_at, "receivings": rows, "late_roll_ids": late,
            "within_window": (not late) if rows else None, "evaluated_on": "claim_sent_date"}


#: Cara barang retur sampai ke pemasok (kata yang sama di layar, rincian, dan cetakan).
CARA_KIRIM = {"own_fleet": "Armada sendiri", "expedition": "Ekspedisi", "supplier_pickup": "Diambil pemasok"}


def _isian_kirim(ship_method: str, carrier: str, tracking_no: str, ship_date: str) -> Dict[str, str]:
    """Periksa isian "Kirim ke pemasok". Ekspedisi wajib menyebut nama kurirnya; nomor resi boleh menyusul kosong."""
    from services.doc_posting_claim import tanggal_dokumen
    cara, kurir, resi = (ship_method or "").strip(), (carrier or "").strip(), (tracking_no or "").strip()
    if cara and cara not in CARA_KIRIM:
        raise ValueError("Cara kirim tidak dikenal. Pilihan: " + ", ".join(CARA_KIRIM.values()) + ".")
    if cara == "expedition" and not kurir:
        raise ValueError("Isi nama ekspedisi yang membawa barang retur.")
    return {"ship_method": cara, "carrier": kurir, "tracking_no": resi if cara in ("", "expedition") else "",
            "ship_date": tanggal_dokumen(ship_date, kata="kirim")}


async def ship_to_supplier(return_id: str, actor: str, notes: str = "",
                           carrier: str = "", tracking_no: str = "", ship_method: str = "",
                           ship_date: str = "") -> Dict[str, Any]:
    """requested_supplier → shipped_supplier. Barang dikirim ke supplier (`shipped_at` = saat dicatat, `ship_date` =
    tanggal barang berangkat).
    Akuntansi: roll TETAP milik KN (subledger persediaan tidak berubah). P2-A — semua rollnya harus dipegang retur ini: ditahan sejak
    disetujui, atau sekarang untuk retur lama. Satu saja tidak bisa → ditolak dengan nomor roll dan dokumen pemakainya."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if not ret.get("supplier_flow"):
        raise ValueError("Aksi RMA hanya untuk retur beli ber-alur supplier (supplier_flow).")
    if ret.get("status") != "approved":
        raise ValueError(f"Retur harus 'approved' dulu (status: {ret.get('status')}).")
    prs.assert_transition(ret.get("supplier_status") or prs.REQUESTED, prs.SHIPPED)
    kirim = _isian_kirim(ship_method, carrier, tracking_no, ship_date)
    # INV-ATOMIC-01 — klaim retur beli (belum SHIPPED) sebelum roll dikarantina/balance ditulis.
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("purchase_returns", return_id, "purchase_return_ship_to_supplier", actor=actor,
                              precondition={"status": "approved", "supplier_status": ret.get("supplier_status")},
                              niat={"actor": actor, "notes": (notes or "").strip(), "kirim": kirim})
    await _niat.jalankan("purchase_returns", kunci, _tuntaskan_kirim)
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


async def _tuntaskan_kirim(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import atomic_claim as _saga
    from services import niat as _niat
    return_id, actor, kirim, now = ret["id"], n["actor"], n["kirim"], now_iso()
    try:
        await _pegang.tahan(ret, actor)
    except ValueError as exc:
        raise _niat.belum_berubah(exc)   # yang bisa ditahan tetap ditahan: returnya memang sudah disetujui
    claim_check = await _claim_window_check(ret, ret.get("submitted_at") or ret.get("created_at") or now)
    await db.purchase_returns.update_one({"id": return_id}, _saga.finish_set({
        "supplier_status": prs.SHIPPED, "shipped_at": now, "shipped_by": actor, "claim_window_check": claim_check,
        "ship_notes": n["notes"], **kirim, "updated_at": now}))


async def supplier_accept(return_id: str, actor: str, outcome: str = prs.OUTCOME_AP_CREDIT,
                          notes: str = "", refund_account_code: str = "",
                          rejected_rolls: Optional[List[Dict[str, Any]]] = None,
                          refund_account_id: str = "", nilai_diperiksa: Any = None) -> Dict[str, Any]:
    """shipped_supplier → accepted_supplier. Supplier terima retur → finalisasi (stok + DN + AP + GL). PP-12 — `nilai_diperiksa` = nilai retur
    yang dilihat pencatatnya (kosong = yang tersimpan, yaitu yang disetujui); yang akan dibukukan lain dari itu → `AngkaBerubah`.

    23 Okt — supplier boleh menerima SEBAGIAN: `rejected_rolls` [{roll_id, reason}] keluar dari retur SEBELUM
    finalisasi (tidak dikonsumsi, tidak masuk Nota Debit/GL) dan menunggu "barang kembali" per roll
    (`supplier_rejected_goods_back`). Roll itu tetap milik KN (karantina) selama berada di supplier."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if not ret.get("supplier_flow"):
        raise ValueError("Aksi RMA hanya untuk retur beli ber-alur supplier.")
    if outcome not in prs.SUPPLIER_OUTCOMES:
        raise ValueError(f"Outcome supplier tidak valid: '{outcome}'. Pilihan: {', '.join(sorted(prs.SUPPLIER_OUTCOMES))}.")
    prs.assert_transition(ret.get("supplier_status"), prs.ACCEPTED)
    _tolak_beda_pemasok(ret, await db.purchase_orders.find_one({"id": ret.get("po_id") or "-"}, {"_id": 0}), "Catat \"Pemasok menolak\", lalu buat retur untuk pemasok yang mengirim barangnya.")
    from services.nilai_retur_beli import pastikan_dilihat, terkini
    kini, dilihat = await terkini(ret), ret.get("grand_total") if nilai_diperiksa is None else nilai_diperiksa
    _harga.wajib_berharga(kini)
    await pastikan_dilihat(ret, kini, dilihat)
    sudah = {e.get("roll_id") for e in ret.get("supplier_rejected_rolls") or []}   # tercatat oleh percobaan lama yang tidak tuntas
    rej = [r for r in (rejected_rolls or []) if (r or {}).get("roll_id") and r["roll_id"] not in sudah]
    return await _finalize_supplier_return_financials(
        ret, actor=actor, notes=notes, outcome=outcome, refund_account_code=refund_account_code,
        refund_account_id=refund_account_id, tolakan=await _tolakan_pemasok(ret, rej, actor) if rej else None, dilihat=dilihat)


async def _retotal(ret: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Nilai baris & dokumen dihitung ulang sesudah roll keluar dari retur (PPN mengikuti tarif PO asal). PP-12 — retur atas PO memakai
    hitungan yang sama dengan saat dibuat."""
    if "tagihan_dasar" in ret and (po := await db.purchase_orders.find_one({"id": ret.get("po_id")}, {"_id": 0})):
        from services import nilai_retur_beli as _nilai
        return {**await _nilai.hargai(items, po, kecuali=ret["id"]), "line_codes": _lines.codes_from_items(items)}
    return {**_harga.hitung(items, ret.get("ppn_rate"), tanpa_po=not ret.get("po_id")), "items": items, "line_codes": _lines.codes_from_items(items)}


async def decide_rolls(return_id: str, decisions: List[Dict[str, Any]], actor: Dict[str, Any]) -> Dict[str, Any]:
    """23 Okt — Terima/Tolak per roll SEBELUM retur supplier disetujui (izin `purchase_return.decide_rolls`).
    Roll ditolak keluar dari retur (tetap stok KN); semua roll ditolak → retur ditolak."""
    from services import return_rolls_service as rrs
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if ret.get("status") not in ("draft", "pending_approval"):
        raise ValueError("Keputusan per roll hanya sebelum retur disetujui (draf / menunggu persetujuan).")
    items = [dict(it) for it in ret.get("items") or []]
    want, nos = await rrs.prepare_roll_decisions(items, decisions, "retur supplier")
    now, who = now_iso(), actor.get("name", "")
    log = rrs.apply_roll_decisions(items, want, nos, who, now, qty_key="quantity", summarize_reason=False)
    upd: Dict[str, Any] = {**await _retotal(ret, items), "updated_at": now,
                           "roll_decision_log": rrs.decision_log_entry(ret.get("roll_decision_log"), actor, now, log)}
    if not any(float(it.get("quantity") or 0) > 0 for it in items):
        upd.update({"status": "rejected", "rejected_by": who, "rejected_at": now,
                    "reject_reason": f"Semua roll retur ditolak: {rrs.rejected_summary(log)}"})
    res = await pintu_status.tulis("purchase_returns", {"id": return_id, "status": ret["status"], "saga_lock": {"$exists": False}},
                                   {"$set": upd}, aktor=actor,
                                   catatan=upd.get("reject_reason", ""))
    if not res.matched_count:
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi keputusan.")
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


async def _tolakan_pemasok(ret: Dict[str, Any], rejected: List[Dict[str, Any]], actor: str) -> Dict[str, Any]:
    """Isi retur sesudah roll yang ditolak pemasok dikeluarkan. Hanya dihitung; ditulis bersama hasil penerimaannya (P2-A, temuan 10:
    dulu ditulis lebih dulu, jadi rekening yang salah atau server mati meninggalkan retur yang isinya sudah berubah)."""
    from services import return_rolls_service as rrs
    items = [dict(it) for it in ret.get("items") or []]
    decisions = [{"roll_id": r["roll_id"], "decision": "reject", "reason": r.get("reason", "")} for r in rejected]
    want, nos = await rrs.prepare_roll_decisions(items, decisions, "retur supplier")
    now = now_iso()
    log = rrs.apply_roll_decisions(items, want, nos, actor, now, qty_key="quantity", summarize_reason=False)
    for it in items:
        for e in it.get("rejected_rolls") or []:
            if e.get("roll_id") in want and e.get("at") == now:
                e["by_supplier"] = True
    if not any(float(it.get("quantity") or 0) > 0 for it in items):
        raise ValueError("Supplier menolak SEMUA roll — pakai aksi 'Supplier tolak' lalu 'Barang kembali'.")
    qty_of = {e["roll_id"]: e for it in items for e in (it.get("rejected_rolls") or []) if e.get("roll_id") in want}
    pending = list(ret.get("supplier_rejected_rolls") or []) + [
        {"roll_id": x["roll_id"], "roll_no": x["roll_no"], "qty": qty_of.get(x["roll_id"], {}).get("qty", 0),
         "unit": qty_of.get(x["roll_id"], {}).get("unit", ""), "reason": x["reason"], "by": actor, "at": now,
         "goods_back_at": "", "goods_back_by": ""} for x in log]
    return {**await _retotal(ret, items), "supplier_rejected_rolls": pending, "supplier_partial": True,
            "roll_decision_log": rrs.decision_log_entry(ret.get("roll_decision_log"), {"name": actor, "role": "supplier"}, now, log)}


async def _grade_kembali(regrade: Optional[List[Dict[str, Any]]], roll_ids: List[str]) -> Dict[str, str]:
    """SSOT-15 — PERIKSA grade pilihan tiap roll sebelum apa pun ditulis: harus grade aktif di Master Grade, dan varian
    grade-nya tidak nonaktif. Kosong = grade tetap."""
    from services import grade_service, grade_variant_service
    out = {g["roll_id"]: grade_service.normalize_or_raise(g["grade"]) for g in regrade or []
           if g.get("roll_id") in roll_ids and (g.get("grade") or "").strip()}
    async for roll in db.inventory_rolls.find({"id": {"$in": list(out)}}, {"_id": 0}):
        # Sesudah kembali roll berstatus tersedia; yang diperiksa di sini variannya, bukan karantinanya di pemasok.
        await grade_variant_service.periksa({**roll, "status": "available", "supplier_return_ref": None}, out[roll["id"]])
    return out


async def supplier_rejected_goods_back(return_id: str, actor: str, regrade: List[Dict[str, Any]] = None,
                                       warehouse_id: str = "", notes: str = "",
                                       pelaku: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """23 Okt — roll yang DITOLAK supplier pada penerimaan sebagian kembali ke gudang KN (karantina → tersedia,
    + regrade). Tanpa jurnal: roll tidak pernah keluar subledger (sama dengan `goods_back`)."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    pending = [e for e in ret.get("supplier_rejected_rolls") or [] if not e.get("goods_back_at")]
    if not pending:
        raise ValueError("Tidak ada roll tolakan supplier yang menunggu barang kembali.")
    grade_by_roll = await _grade_kembali(regrade, [e["roll_id"] for e in pending])
    return await _barang_kembali(ret, "purchase_return_partial_goods_back", [e["roll_id"] for e in pending], grade_by_roll, actor,
                                 {"supplier_rejected_rolls": {"$elemMatch": {"goods_back_at": ""}}}, warehouse_id=warehouse_id,
                                 notes=notes, pelaku=pelaku)


async def _barang_kembali(ret: Dict[str, Any], aksi: str, barang: List[str], mutu: Dict[str, str], actor: str, syarat: Dict[str, Any], *,
                          warehouse_id: str, notes: str, pelaku: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Kunci bersama "barang kembali" (semua atau yang ditolak pemasok sebagian). Gudang dan mutu asal tiap roll ikut tersimpan:
    pelanjutnya (G7-T2) tahu asalnya walau rollnya sudah pindah."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    asal = {r["id"]: {"gudang": r.get("warehouse_id") or "", "mutu": r.get("grade") or "A"} async for r in db.inventory_rolls.find(
        {"id": {"$in": barang}}, {"_id": 0, "id": 1, "warehouse_id": 1, "grade": 1})}
    if warehouse_id:   # ATURAN-GUDANG — kembali ke gudang asalnya selalu boleh
        from services.placement_rules import tolak_bila_melanggar
        rolls = await db.inventory_rolls.find({"id": {"$in": barang}}, {"_id": 0, "id": 1, "product_id": 1, "owner_entity_id": 1}).to_list(None)
        await tolak_bila_melanggar(warehouse_id, [{**r, "grade": mutu.get(r["id"]) or asal[r["id"]]["mutu"], "gudang_asal": asal[r["id"]]["gudang"]} for r in rolls],
                                   saran="Pilih gudang lain.")
    kunci = await _saga.claim("purchase_returns", ret["id"], aksi, precondition=syarat, actor=actor, niat={
        "perbuatan": new_id("kb"), "actor": actor, "barang": barang, "mutu": mutu, "asal": asal, "gudang": warehouse_id, "notes": notes,
        "pelaku": {k: (pelaku or {"name": actor}).get(k) for k in ("id", "name", "role") if (pelaku or {"name": actor}).get(k)}})
    await _niat.jalankan("purchase_returns", kunci, _tuntaskan_kembali)
    return safe_doc(await db.purchase_returns.find_one({"id": ret["id"]}, {"_id": 0}))


async def _tuntaskan_kembali(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import atomic_claim as _saga
    kunci, now, actor, segments = ret["saga_lock"], now_iso(), n["actor"], set()
    sebagian = kunci["action"] == "purchase_return_partial_goods_back"
    regraded, dilewati = 0, []
    for rid in n["barang"]:
        if not await _boleh_kembali(ret, rid, kunci.get("sejak") or kunci["started_at"]):
            dilewati.append(await _pegang.sebab(rid, ret))
            continue
        regraded += await _roll_back_to_stock(
            ret, rid, n["gudang"], n["mutu"].get(rid), now, segments, asal=n["asal"].get(rid) or {}, pelaku=n["pelaku"],
            sejak=kunci.get("sejak") or kunci["started_at"], perbuatan=n["perbuatan"],
            label="Barang kembali (ditolak supplier sebagian)" if sebagian else "Barang kembali (supplier tolak)")
    for (pid, wid, eid) in segments:
        if pid and wid and eid:
            await rebuild_balance(pid, wid, eid)
    await hak_roll.sesudah_fakta({"product_id": pid, "owner_entity_id": eid} for pid, _, eid in segments)
    catatan = " ".join(x for x in (n["notes"], f"Tidak diubah: roll {', '.join(dilewati)}." if dilewati else "") if x)
    if sebagian:
        rows = [{**e, "goods_back_at": now, "goods_back_by": actor} if e.get("roll_id") in n["barang"] else e
                for e in ret.get("supplier_rejected_rolls") or []]
        akhir = {"supplier_rejected_rolls": rows, "partial_goods_back_at": now, "partial_goods_back_by": actor,
                 "partial_goods_back_notes": catatan, "goods_back_regraded": int(ret.get("goods_back_regraded") or 0) + regraded}
    else:
        akhir = {"supplier_status": prs.GOODS_BACK, "goods_back_at": now, "goods_back_by": actor, "goods_back_notes": catatan,
                 "goods_back_regraded": regraded}
    await db.purchase_returns.update_one({"id": ret["id"]}, _saga.finish_set({**akhir, "updated_at": now}))


async def _boleh_kembali(ret: Dict[str, Any], rid: str, sejak: str) -> bool:
    """P2-A — "barang kembali" hanya untuk roll yang dipegang retur ini. Roll yang sudah keluar lewat retur lain atau dipakai pesanan
    tidak disentuh; dulu ia hidup lagi sebagai stok, atau lepas dari pesanannya. Retur yang dikirim sebelum aturan ini tidak menandai
    roll karantina: rollnya masih karantina dan tidak dipegang siapa pun = miliknya."""
    roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}) or {}
    return _rs.sudah(roll, "purchase_return_goods_back", ret["id"], sejak) or (roll.get("status") == "quarantine" and (
        _pegang.dipegang(roll, ret["id"]) or not (roll.get("supplier_return_ref") or {}).get("id")))


async def _roll_back_to_stock(ret: Dict[str, Any], rid: str, warehouse_id: str, new_grade: Optional[str],
                              now: str, segments: set, *, label: str, pelaku: Dict[str, Any], asal: Dict[str, Any], sejak: str,
                              perbuatan: str) -> int:
    """Satu roll retur supplier kembali tersedia di gudang KN (+regrade) + catatan mutasi. Return 1 bila di-regrade.

    SSOT-15 — grade diganti lewat pintu grade (`grade_service.set_roll_grade`, sesudah roll tersedia): riwayat grade dan
    pindah varian tercatat, dan roll yang menjadi BS diturunkan nilainya dengan jurnal (dulu grade ditulis langsung).

    G1-I (X1-10) — roll tidak pernah keluar dari saldo selama di pemasok (karantina), jadi `goods_back` tidak menambah
    saldo; bila kembali ke gudang LAIN, saldo pindah lewat pasangan `transfer_out`/`transfer_in`."""
    roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
    if not roll:
        return 0
    dari_wh = asal.get("gudang") or roll.get("warehouse_id")
    dest_wh = warehouse_id or dari_wh
    # G7-T2 (B1) — yang belum diperiksa QC kedatangan menunggu QC lagi, kecuali gudang menilai mutunya saat barang kembali
    ke = "quarantine" if roll.get("qc_task_id") and not new_grade and _status_asal(roll, ret) == "quarantine" else "available"
    upd = {"status": ke, "warehouse_id": dest_wh, "supplier_return_ref": None, "updated_at": now}
    regraded = 0
    if new_grade and new_grade != (asal.get("mutu") or "A"):
        upd["regraded_from"] = asal.get("mutu") or "A"
        regraded = 1
    # FIX-10 — CAS status seperti dibaca (dulu `{id}` saja) + jejak status roll; saldo oleh pemanggil (segments).
    if not _rs.sudah(roll, "purchase_return_goods_back", ret["id"], sejak) and not await _rs.transition(
                                rid, ke, from_=roll.get("status") or "", action="purchase_return_goods_back",
                                reason=f"{label} {ret.get('number', '')}".strip(),
                                ref={"type": "purchase_return", "id": ret["id"], "no": ret.get("number", "")},
                                extra_set={k: v for k, v in upd.items() if k not in ("status", "updated_at")},
                                rebuild=False):
        return 0
    if ke == "quarantine":
        from services.roll_hold_service import selaraskan
        await selaraskan(rid)   # ditahan mutu selagi dipegang retur
    from services.return_intake_service import catat_mutasi, id_tetap
    await catat_mutasi({
        "product_id": roll.get("product_id", ""),
        "warehouse_id": dest_wh, "owner_entity_id": roll.get("owner_entity_id", ""),
        "type": "goods_back", "movement_type": "goods_back", "direction": "in",
        "quantity": float(roll.get("length_remaining", 0) or 0), "unit": roll.get("unit", "meter"),
        "roll_id": rid, "lot": roll.get("lot") or "", "lot_id": roll.get("lot_id") or "",
        # FASE U — satu baris mutasi menunjuk SATU roll fisik.
        "qty_rolls": 1, "ref_type": "purchase_return", "ref_id": ret["id"],
        "source_document": ret["number"],
        "notes": f"{label} {ret['number']}" + (f" · regrade {upd.get('regraded_from')}→{new_grade}" if regraded else ""),
        "timestamp": now}, (perbuatan, rid, "kembali"))
    if dari_wh and dari_wh != dest_wh:
        from services.movement_service import record_movement
        qty = float(roll.get("length_remaining", 0) or 0)
        for jenis, wh, q in (("transfer_out", dari_wh, -qty), ("transfer_in", dest_wh, qty)):
            await record_movement(product_id=roll.get("product_id", ""), warehouse_id=wh,
                                  owner_entity_id=roll.get("owner_entity_id", ""), movement_type=jenis, quantity=q,
                                  unit=roll.get("unit", "meter"), roll_id=rid, lot=roll.get("lot", ""),
                                  lot_id=roll.get("lot_id") or "", source_document=ret["number"],
                                  from_warehouse_id=dari_wh, to_warehouse_id=dest_wh,
                                  movement_id=id_tetap("mov", perbuatan, rid, jenis),
                                  extra={"ref_type": "purchase_return", "ref_id": ret["id"],
                                         "notes": f"{label} {ret['number']} — kembali ke gudang lain"})
    segments.add((roll.get("product_id"), dest_wh, roll.get("owner_entity_id")))
    # KN-B13 — gudang ASAL juga di-rebuild; dulu hanya tujuan → kuantitas karantina
    # hantu tertinggal selamanya di gudang asal.
    if dari_wh and dari_wh != dest_wh:
        segments.add((roll.get("product_id"), dari_wh, roll.get("owner_entity_id")))
    if regraded:
        from services import grade_service
        await grade_service.set_roll_grade(rid, new_grade, source="supplier_return", actor=pelaku, sejak=sejak,
                                           reason=f"{label} {ret.get('number', '')}".strip())
    return regraded


async def supplier_reject(return_id: str, actor: str, reason: str = "") -> Dict[str, Any]:
    """shipped_supplier → rejected_supplier. Supplier tolak retur (barang akan dikembalikan ke KN)."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if not ret.get("supplier_flow"):
        raise ValueError("Aksi RMA hanya untuk retur beli ber-alur supplier.")
    prs.assert_transition(ret.get("supplier_status"), prs.REJECTED)
    now = now_iso()
    await pintu_status.tulis("purchase_returns", {"id": return_id}, {"$set": {
        "supplier_status": prs.REJECTED, "supplier_rejected_at": now, "supplier_rejected_by": actor,
        "supplier_reject_reason": reason, "updated_at": now}}, hanya_dari={"supplier_status": ret.get("supplier_status")})
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


async def goods_back(return_id: str, actor: str, regrade: List[Dict[str, Any]] = None,
                     warehouse_id: str = "", notes: str = "", pelaku: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """rejected_supplier → goods_back. Barang kembali ke KN → roll quarantine→available (+regrade).
    Tanpa jurnal GL (nilai persediaan tak berubah; roll tak pernah keluar subledger). Idempotent."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if not ret.get("supplier_flow"):
        raise ValueError("Aksi RMA hanya untuk retur beli ber-alur supplier.")
    prs.assert_transition(ret.get("supplier_status"), prs.GOODS_BACK)
    grade_by_roll = await _grade_kembali(regrade, [r for it in ret.get("items", []) for r in it.get("roll_ids") or []])
    # INV-ATOMIC-01 — klaim retur beli (supplier_status belum GOODS_BACK) sebelum roll/mutasi ditulis:
    # dua "barang kembali" bersamaan tidak boleh menulis mutasi masuk ganda.
    return await _barang_kembali(ret, "purchase_return_goods_back", [r for it in ret.get("items", []) for r in it.get("roll_ids") or []],
                                 grade_by_roll, actor, {"supplier_status": ret.get("supplier_status")}, warehouse_id=warehouse_id,
                                 notes=notes, pelaku=pelaku)


async def delete_purchase_return(return_id: str, *, boleh: Tuple[str, ...] = ("draft",)) -> Dict[str, Any]:
    """Hapus retur — HANYA status draft (belum ada dampak stok/AP). `boleh` diperluas hanya untuk mengurungkan retur yang
    baru saja dibuat permintaan yang sama."""
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if ret.get("status") not in boleh:
        raise ValueError(f"Hanya retur draft yang bisa dihapus (status saat ini: {ret.get('status')}).")
    # INV-REF-04 — retur draf sudah menaut PO/GRN-nya sejak lahir (`reverses`).
    # Tanpa sapuan ini, PO yang MASIH HIDUP memegang ref `reversed_by` ke retur
    # yang sudah tidak ada — jejak menunjuk hantu.
    await _refs.safe_unlink_all("purchase_return", return_id)
    if not (await db.purchase_returns.delete_one({"id": return_id, "status": ret["status"], "saga_lock": {"$exists": False}})).deleted_count:
        await _taut_asal(ret)   # P2-A — sedang disetujui orang lain (rollnya sudah ditahan)
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang.")
    await _pegang.lepas(ret, "Sistem", f"retur {ret.get('number', '')} dihapus")   # PP-06 — ditahan sejak diajukan
    return {"id": return_id, "number": ret.get("number", ""), "deleted": True}


async def reject_purchase_return(return_id: str, rejected_by: str, reason: str) -> Dict[str, Any]:
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur tidak ditemukan")
    if ret["status"] not in ("draft", "pending_approval"):
        raise ValueError(f"Retur {ret['number']} sudah {ret['status']}")
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("purchase_returns", return_id, "purchase_return_reject", actor=rejected_by, precondition={
        "status": ret["status"]}, niat={"actor": rejected_by, "reason": reason})
    await _niat.jalankan("purchase_returns", kunci, _tuntaskan_tolak)
    return safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))


async def _tuntaskan_tolak(ret: Dict[str, Any], n: Dict[str, Any]) -> None:
    """P2-A (temuan 6) — status dan barangnya di bawah satu kunci. Dulu server yang mati di antaranya meninggalkan roll tolak QC di luar
    stok selamanya, karena retur yang sudah ditolak tidak bisa ditolak lagi."""
    if ret["status"] != "rejected" and not await _prds.transition(
            ret["id"], "reject", "rejected", actor_name=n["actor"], note=n["reason"],
            set_fields={"rejected_by": n["actor"], "rejected_at": now_iso(), "reject_reason": n["reason"]}):
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang.")
    await _pegang.lepas(ret, n["actor"], f"retur {ret.get('number', '')} ditolak")   # PP-06 — ditahan sejak diajukan
    # FIX-6 — pembalikan jelas: retur dari TOLAK QC ditolak → roll yang dipisah kembali ke gudang sebagai rusak.
    from services import purchase_return_remedy as _prr
    back = await _prr.on_reject(ret, n["actor"], n["reason"])
    if back:
        await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {"rejected_rolls_back_damaged": back}})


# ─── R4 — Chain: buat Retur Beli dari Retur Jual ─────────────────────────────

async def create_from_sales_return(sales_return_id: str, actor: str,
                                   roll_ids: List[str] = None, supplier_id: str = "",
                                   warehouse_id: str = "", reason: str = "", notes: str = "",
                                   bypass_import_policy: bool = False) -> Dict[str, Any]:
    """Barang cacat dari customer (retur jual) diteruskan sebagai retur ke SUPPLIER.
    Sumber = roll karantina/available hasil retur jual. Menautkan kedua dokumen 2 arah.
    Menghormati kebijakan impor (§J) via create_purchase_return."""
    from schemas_purchasing import PurchaseReturnCreate, PurchaseReturnItem

    sr = await db.sales_returns.find_one({"id": sales_return_id}, {"_id": 0})
    if not sr:
        raise ValueError("Retur jual tidak ditemukan")
    if sr.get("linked_purchase_return_id"):
        raise ValueError(f"Retur jual {sr.get('number')} sudah tertaut retur beli "
                         f"{sr.get('linked_purchase_return_number') or sr.get('linked_purchase_return_id')}.")

    q: Dict[str, Any] = {"return_id": sales_return_id, "origin_type": "return",
                         "status": {"$in": ["quarantine", "available"]},
                         "length_remaining": {"$gt": 0}}
    if roll_ids:
        q["id"] = {"$in": list(roll_ids)}
    rolls = await db.inventory_rolls.find(q, {"_id": 0}).to_list(1000)
    # FIX-6 (D5) — karantina retur yang belum dinilai (retur jual belum diselesaikan) bukan stok bernilai perusahaan.
    rolls = [r for r in rolls if ((r.get("return_intake") or {}).get("state") != "received")]
    if not rolls:
        raise ValueError("Tidak ada roll karantina/available dari retur jual ini untuk diretur ke supplier "
                         "(roll yang baru dipindai diterima ikut sesudah retur jual diselesaikan).")

    # LN-093 — sesudah retur internal, roll milik PT pemasok (CST): retur beli terbit di PT pemilik roll.
    owners = {r.get("owner_entity_id") for r in rolls if r.get("owner_entity_id")}
    entity_id = (owners.pop() if len(owners) == 1 else sr.get("entity_id")) or DEFAULT_ENTITY_ID
    wh_id = warehouse_id or rolls[0].get("warehouse_id", "")

    # L09 LN-093 — supplier & PO diambil dari PROVENANCE tiap roll (bukan PO terbaru produk
    # yang sama). Satu retur jual bisa bercabang ke beberapa supplier/PO. Supplier manual hanya
    # dipakai untuk roll yang asalnya tidak tercatat.
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    unknown: List[str] = []
    for r in rolls:
        sup, po_id = await roll_supplier_provenance(r)
        if not sup:
            if not supplier_id:
                unknown.append(r.get("roll_no") or r["id"])
                continue
            sup, po_id = supplier_id, ""
        groups.setdefault((sup, po_id), []).append(r)
    if unknown:
        raise ValueError("Supplier asal tidak tercatat pada roll " + ", ".join(unknown[:10])
                         + " — pilih supplier secara manual untuk roll tersebut.")

    payloads = []
    for (sup, po_id), grp in groups.items():
        by_prod: Dict[str, Dict[str, Any]] = {}
        for r in grp:
            g = by_prod.setdefault(r.get("product_id"), {"qty": 0.0, "roll_ids": [], "unit": r.get("unit") or ""})
            g["qty"] += float(r.get("length_remaining", 0) or 0)
            g["roll_ids"].append(r["id"])
        items = [PurchaseReturnItem(
            product_id=pid, quantity=round(g["qty"], 2), unit=g["unit"],
            reason=reason or "cacat", condition="damaged", roll_ids=g["roll_ids"],
        ) for pid, g in by_prod.items()]
        payloads.append(PurchaseReturnCreate(
            supplier_id=sup, po_id=po_id, warehouse_id=wh_id, items=items,
            reason=reason or "Retur ke supplier (barang cacat dari retur jual)", notes=notes,
            entity_id=entity_id, submit_now=True, created_by=actor,
            supplier_flow=True, origin_sales_return_id=sales_return_id,
            bypass_import_policy=bypass_import_policy,
        ))
    # INV-ATOMIC-01 — klaim retur jual (belum tertaut retur beli) SESUDAH validasi, sebelum
    # retur beli lahir; dua klik → satu 409, bukan dua retur beli dari satu retur jual.
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("sales_returns", sales_return_id, "sales_return_create_purchase_return", actor=actor,
                              precondition={"linked_purchase_return_id": {"$in": [None, ""]}},
                              niat={"actor": actor, "isian": [{"id": new_id("pret"), **p.model_dump()} for p in payloads]})
    return await _niat.jalankan("sales_returns", kunci, _terbitkan_dari_retur_jual)


async def lanjutkan_dari_retur_jual(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "sales_return_create_purchase_return", _terbitkan_dari_retur_jual)


async def _terbitkan_dari_retur_jual(sr: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    from schemas_purchasing import PurchaseReturnCreate
    from services import atomic_claim as _saga
    from services import niat as _niat
    sales_return_id, actor = sr["id"], n["actor"]
    created: List[Dict[str, Any]] = []
    failure: Exception = None
    for p in n["isian"]:
        try:
            pr = await create_purchase_return(PurchaseReturnCreate(**p), created_by=actor, doc_id=p["id"])
        except Exception as e:  # noqa: BLE001
            failure = e
            break
        await db.purchase_returns.update_one({"id": pr["id"]},
            {"$set": {"origin_sales_return_number": sr.get("number", ""), "updated_at": now_iso()}})
        pr["origin_sales_return_number"] = sr.get("number", "")
        created.append(pr)
    if not created:
        raise _niat.belum_berubah(failure)   # retur beli belum lahir → kuncinya lepas

    links = [{"id": p["id"], "number": p["number"], "supplier_id": p.get("supplier_id", ""),
              "supplier_name": p.get("supplier_name", ""), "po_id": p.get("po_id", ""),
              "po_number": p.get("po_number", "")} for p in created]
    await db.sales_returns.update_one({"id": sales_return_id},
        _saga.finish_set({"linked_purchase_return_id": created[0]["id"],
                          "linked_purchase_return_number": ", ".join(p["number"] for p in created),
                          "linked_purchase_returns": links, "updated_at": now_iso()}))
    if failure:
        raise ValueError(f"Retur beli {', '.join(p['number'] for p in created)} sudah dibuat, tetapi "
                         f"cabang supplier berikutnya gagal: {failure}")
    out = dict(created[0])
    out["split_purchase_returns"] = links
    out["number"] = ", ".join(p["number"] for p in created)
    return out


async def roll_supplier_provenance(roll: Dict[str, Any]) -> Tuple[str, str]:
    """(supplier_id, po_id) asal roll: field roll dulu, lalu PO dari riwayat penerimaan roll itu sendiri."""
    if roll.get("supplier_id"):
        return roll["supplier_id"], roll.get("po_id") or ""
    for acq in reversed([roll.get("acquired") or {}] + list(roll.get("acquired_history") or [])):
        if acq.get("via") not in ("inbound", "grn", "goods_receipt", "purchase"):
            continue
        po_id = acq.get("po_id") or acq.get("ref_id") or ""
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "supplier_id": 1}) if po_id else None
        if po and po.get("supplier_id"):
            return po["supplier_id"], po_id
    return "", ""


# ─── Helpers ─────────────────────────────────────────────────────────────────

RETURNABLE_STATUSES = ["available", "quarantine"]
_FREE_LEN = {"$subtract": ["$length_remaining", {"$ifNull": ["$length_reserved", 0]}]}


async def _efek_keluar(roll: Dict[str, Any], ret: Dict[str, Any]) -> Dict[str, Any]:
    """Satu roll (atau potongan) yang sudah berstatus dikembalikan untuk retur ini: mutasinya (sekali) dan keterangan untuk
    mengurungkannya. Dibaca dari rollnya sendiri, jadi berlaku juga untuk yang keluar sebelum server mati (G7-T2)."""
    from services.return_intake_service import catat_mutasi
    ref, take = roll["returned_ref"], round(float(roll["length_remaining"]), 2)
    induk = ref.get("induk") or None
    mov_id = await catat_mutasi({
        "product_id": roll["product_id"], "warehouse_id": roll.get("warehouse_id", ""),
        "owner_entity_id": roll["owner_entity_id"], "type": "return_out", "movement_type": "return_out",
        "direction": "out", "quantity": -take, "unit": roll.get("unit", "meter"),
        "roll_id": roll["id"], "parent_roll_id": induk, "qty_rolls": 1,
        "ref_type": "purchase_return", "ref_id": ret["id"], "source_document": ret["number"],
        "lot": roll.get("lot", ""),
        "notes": (f"Retur beli {ret['number']} (roll {ref.get('induk_no') if induk else roll.get('roll_no', '')}"
                  f"{' → potongan' if induk else ''}) → {ret.get('supplier_name', '')}"),
        "timestamp": now_iso()}, (ret["id"], roll["id"], "keluar"))
    # PK-27 (IV-06) — biaya roll yang keluar (nilai buku), dipakai jurnal retur beli.
    uc = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
    return {"roll_id": roll["id"], "parent_roll_id": induk, "qty": take, "movement_id": mov_id, "baris": ref.get("baris", 0),
            "prev_status": roll.get("returned_from_status") or "available", "product_id": roll["product_id"],
            "warehouse_id": roll.get("warehouse_id", ""), "unit_cost": uc, "value_sen": to_cents(take * uc)}


async def _sudah_keluar(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G7-T2 — roll yang sudah dikeluarkan percobaan sebelumnya yang servernya mati: dipakai lagi, bukan mengeluarkan roll lain."""
    from services.roll_service import lanjutkan_belah
    await lanjutkan_belah(ret["id"])
    out = []
    for r in await db.inventory_rolls.find({"returned_ref.type": "purchase_return", "returned_ref.id": ret["id"],
                                            "status": RETURNED_STATUS}, {"_id": 0}).to_list(10000):
        induk = r["returned_ref"].get("induk")
        if induk and await db.inventory_rolls.find_one({"id": induk, "potongan_diurungkan": r["id"]}, {"_id": 1}):
            await db.inventory_rolls.delete_one({"id": r["id"], "status": RETURNED_STATUS})   # panjangnya sudah kembali ke induk
            continue
        out.append(await _efek_keluar(r, ret))
    return out


async def _consume_return_rolls(item: Dict[str, Any], warehouse_id: str, owner: str, ret: Dict[str, Any], *, baris: int = 0,
                                lama: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """GN-07 — satu jalur konsumsi retur beli: owner/produk/status divalidasi, qty dikonversi ke satuan
    dasar, CAS per roll atas panjang BEBAS. Penuh → roll itu returned_supplier; sebagian → potongan
    retur menjadi roll ANAK (identitas fisik sendiri), induk berkurang. applied ≠ requested → ValueError.
    G5-B — retur per jumlah memakai yang belum dijanjikan ke pesanan dulu; baru kalau kurang memakai yang sudah dijanjikan (barang
    cacat tetap boleh dikembalikan). Janjinya dihitung ulang pemanggil sesudah semua barisnya selesai.
    `lama` = efek baris ini yang sudah terjadi (`_sudah_keluar`): hanya kekurangannya yang diambil."""
    from services.roll_service import insert_child_roll, to_base_qty
    prod = await db.products.find_one({"id": item["product_id"]}, {"_id": 0}) or {}
    need = round(await to_base_qty(prod, float(item["quantity"]), item.get("unit")), 2)
    roll_ids = list(dict.fromkeys(item.get("roll_ids") or []))
    base_q: Dict[str, Any] = {"product_id": item["product_id"], "owner_entity_id": owner,
                              "length_remaining": {"$gt": 0}}
    if roll_ids:
        found = await db.inventory_rolls.find({"id": {"$in": roll_ids}},
                                              {"_id": 0, "id": 1, "owner_entity_id": 1, "product_id": 1}).to_list(1000)
        if len(found) != len(roll_ids) or any(r.get("owner_entity_id") != owner or
                                              r.get("product_id") != item["product_id"] for r in found):
            raise ValueError(f"Roll retur {item.get('sku') or item['product_id']} tidak ditemukan, bukan milik "
                             "badan usaha retur, atau bukan barang baris ini.")
        await _pegang.tolak_bila_dipegang(await db.inventory_rolls.find({"id": {"$in": roll_ids}}, {
            "_id": 0, "id": 1, "roll_no": 1, "supplier_return_ref": 1}).to_list(None), ret["id"])
        from services import pemegang_roll   # PP-06 — di bengkel, diajukan hapus, disisihkan: sebut pemegangnya. Yang dipesan sebagian dipakai bagian bebasnya.
        dipilih = await db.inventory_rolls.find({"id": {"$in": roll_ids}, "status": {"$in": RETURNABLE_STATUSES}}, {"_id": 0}).to_list(None)
        if sebab := await pemegang_roll.alasan([{**r, "length_reservations": []} for r in dipilih], abaikan=("tahanan", "qc_datang", "retur", "klaim_bs"), milik=[ret["id"]]):
            raise ValueError(sebab)
        q = {**base_q, "id": {"$in": roll_ids}, "status": {"$in": RETURNABLE_STATUSES},
             **await _pegang.penanda_boleh({"id": {"$in": roll_ids}}, ret["id"])}
        order = {rid: i for i, rid in enumerate(roll_ids)}
        sort_key = lambda r: order.get(r["id"], 9999)  # noqa: E731
    else:
        q = {**base_q, "warehouse_id": warehouse_id, "status": "available", **_rs.BEBAS}
        sort_key = lambda r: (r.get("created_at", ""), float(r.get("length_remaining", 0)))  # noqa: E731
    ref = {"type": "purchase_return", "id": ret["id"], "baris": baris}
    effects = list(lama or [])
    applied = round(sum(e["qty"] for e in effects), 2)
    hak = await hak_roll.hitung([item["product_id"]], owner) if not roll_ids else hak_roll.Hak()
    for _attempt in range(4):
        rolls = sorted(await db.inventory_rolls.find(q, {"_id": 0}).to_list(10000), key=sort_key)
        for r in rolls:
            if need - applied <= 0.01:
                break
            rlen, reserved = float(r["length_remaining"]), float(r.get("length_reserved") or 0)
            sisih = hak.lain(r["id"]) if _attempt == 0 else 0.0
            take = round(min(rlen - reserved - sisih, need - applied), 2)
            if take <= 0.01:
                continue
            if reserved <= 0 and take >= rlen - 0.01:
                won = await _rs.transition(
                    r["id"], RETURNED_STATUS, from_=r["status"], action="purchase_return_out",
                    reason=f"retur beli {ret.get('number', '')} → supplier",
                    ref={"type": "purchase_return", "id": ret["id"], "no": ret.get("number", "")},
                    extra_filter={**{k: v for k, v in q.items() if k not in ("id", "status")},
                                  "length_remaining": r["length_remaining"], "length_reserved": {"$not": {"$gt": 0}}},
                    extra_set={"returned_ref": ref, "returned_from_status": r["status"]}, rebuild=False,
                    return_doc=True, projection={"_id": 0})   # saldo dibangun ulang pemanggil
                if not won:
                    continue
                keluar = won
            else:
                from services.roll_service import tanda_belah
                child = {**r, "id": new_id("roll"), "length_initial": take, "length_remaining": take,
                         "status": RETURNED_STATUS, "returned_from_status": r["status"],
                         "returned_ref": {**ref, "induk": r["id"], "induk_no": r.get("roll_no", "")},
                         "is_remnant": False, "created_at": now_iso(), "updated_at": now_iso()}
                won = await db.inventory_rolls.find_one_and_update(
                    {**q, "id": r["id"], "status": r["status"], "$expr": {"$gte": [_FREE_LEN, take - 0.001]}, **harga_roll.syarat(r)},
                    [{"$set": {"length_remaining": {"$round": [{"$subtract": ["$length_remaining", take]}, 2]},
                               "length_initial": {"$round": [{"$subtract": ["$length_initial", take]}, 2]},
                               "belah_tertunda": {"$concatArrays": [{"$ifNull": ["$belah_tertunda", []]},   # G7-T
                                                                    [{"$literal": tanda_belah(child, r, ret["id"])}]]},
                               "updated_at": now_iso()}}], projection={"_id": 0, "id": 1})
                if not won:
                    continue
                keluar = await insert_child_roll(child, r)
            effects.append(await _efek_keluar(keluar, ret))
            applied = round(applied + effects[-1]["qty"], 2)
        if need - applied <= 0.01:
            break
    if abs(need - applied) > 0.01:
        await _undo_return_effects(effects, ret)
        raise ValueError(f"Stok tak cukup untuk retur {item.get('sku') or item['product_id']} "
                         f"(terambil {applied:g} dari {need:g} satuan dasar). Tidak ada stok yang berubah.")
    return effects


async def janji_terdampak(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G5-B — sebelum barangnya keluar: pesanan yang barangnya sudah tiba dan ikut terambil retur ini (`hak_roll.terdampak`).
    Urutannya sama dengan `_consume_return_rolls`: roll pilihan apa adanya; per jumlah = yang belum dijanjikan dulu."""
    if ret.get("dampak_diajukan") is not None and ret.get("status") == "pending_approval":   # PP-06 — ditahan sejak diajukan
        return ret["dampak_diajukan"]
    from services.roll_service import to_base_qty
    ambil: Dict[str, float] = {}
    if ret.get("stock_adjusted"):
        return []
    for it in ret.get("items") or []:
        prod = await db.products.find_one({"id": it["product_id"]}, {"_id": 0}) or {}
        perlu = round(await to_base_qty(prod, float(it["quantity"]), it.get("unit")), 2)
        pilih = list(dict.fromkeys(it.get("roll_ids") or []))
        q = {"product_id": it["product_id"], "owner_entity_id": ret.get("entity_id"), "status": "available", "length_remaining": {"$gt": 0},
             **({"id": {"$in": pilih}} if pilih else {"warehouse_id": ret.get("warehouse_id")})}
        rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "length_remaining": 1, "length_reserved": 1, "created_at": 1}).to_list(10000)
        rolls.sort(key=lambda r: (pilih.index(r["id"]) if pilih else 0, r.get("created_at", ""), float(r["length_remaining"])))
        hak = hak_roll.Hak() if pilih or not rolls else await hak_roll.hitung([it["product_id"]], ret.get("entity_id") or "")
        for sisih in (hak.lain, lambda _id: 0.0):
            for r in rolls:
                ada = float(r["length_remaining"]) - float(r.get("length_reserved") or 0) - ambil.get(r["id"], 0.0) - sisih(r["id"])
                if perlu > 0.01 and ada > 0.01:
                    ambil[r["id"]] = round(ambil.get(r["id"], 0.0) + min(ada, perlu), 2)
                    perlu = round(perlu - min(ada, perlu), 2)
    return await hak_roll.terdampak(ambil)


async def _undo_return_effects(effects: List[Dict[str, Any]], ret: Dict[str, Any]) -> None:
    """Balik HANYA kontribusi retur ini (finalisasi belum terjadi): roll penuh dipulihkan statusnya,
    potongan anak dihapus dan panjangnya dikembalikan ke induk ($inc). G7-T2 — mutasinya dihapus dulu dan induknya mencatat potongan
    yang dikembalikan: mati di sela mana pun, `_sudah_keluar` membacanya kembali tanpa kehilangan atau menggandakan panjang."""
    for e in effects:
        await db.inventory_movements.delete_one({"id": e["movement_id"]})
        if e["parent_roll_id"]:
            anak = await db.inventory_rolls.find_one({"id": e["roll_id"], "status": RETURNED_STATUS}, {"_id": 0})
            if anak:
                await _kembalikan_ke_induk(e["parent_roll_id"], anak)
                await db.inventory_rolls.delete_one({"id": e["roll_id"], "status": RETURNED_STATUS})
        else:
            await _rs.transition(e["roll_id"], e["prev_status"], from_=RETURNED_STATUS, action="purchase_return_undo",
                                 reason="retur beli batal di tengah — status asal dipulihkan",
                                 ref={"type": "purchase_return", "id": ret["id"], "no": ret.get("number", "")},
                                 extra_filter={"returned_ref.id": ret["id"]}, extra_set={"returned_ref": None},
                                 rebuild=False)   # saldo di bawah
    for seg in {(e["product_id"], e["warehouse_id"]) for e in effects}:
        await rebuild_balance(seg[0], seg[1], ret.get("entity_id", ""))


async def _kembalikan_ke_induk(induk_id: str, anak: Dict[str, Any]) -> None:
    """Panjang (dan taksiran berat) potongan kembali ke induknya, sekali per potongan."""
    qty = round(float(anak["length_remaining"]), 2)
    inc = {"length_remaining": qty, "length_initial": qty}
    if (anak.get("weight_provenance") or {}).get("from_roll_id") == induk_id:
        inc["weight_kg"] = float(anak.get("weight_kg") or 0)
    await db.inventory_rolls.update_one({"id": induk_id, "potongan_diurungkan": {"$ne": anak["id"]}}, {
        "$inc": inc, "$push": {"potongan_diurungkan": anak["id"]}, "$set": {"updated_at": now_iso()}})


def _biaya_beli(roll: Dict[str, Any]) -> float:
    """Biaya roll sebelum ongkos masuk (`landed_cost_service`): ongkos kirim dan bea bukan yang dibayar ke pemasok barangnya."""
    return float(roll.get("base_unit_cost") or 0) or (0.0 if float(roll.get("landed_cost_total") or 0) > 0 else float(roll.get("unit_cost") or 0))


async def harga_retur(prod: Dict[str, Any], *, supplier_id: str, entity_id: str, rolls: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """PP-07 — sumber harga retur per SATUAN DASAR yang tidak bisa dibaca dari tagihan atau PO-nya: {price, source, ref}, tanpa PPN. Dipanggil lewat
    `nilai_retur_beli.sumber_harga`. Urutannya: biaya beli roll yang dipilih → PO asal rollnya → PO sah terakhir ke pemasok itu → daftar
    harganya. Barang gratis (0 di PO asal rollnya) tetap 0 (`source` "gratis"). Tidak ada satu pun = 0, dan orangnya yang mengisi: harga jual bukan harga beli."""
    from services import harga_beli
    rolls = rolls or []
    if bebas := await _gratis(rolls, prod):   # sebelum sumber mana pun: barang bonus tidak pernah dinilai dari pembelian lain
        return {"price": 0.0, "source": _harga.GRATIS, "ref": bebas}
    # KN-B24 — rata-rata BERBOBOT panjang, bukan rata-rata polos biaya roll.
    nilai = [(_biaya_beli(r), float(r.get("length_remaining", 0) or 0)) for r in rolls]
    nilai = [(c, w) for c, w in nilai if c > 0 and w > 0]
    if nilai:
        return {"price": round(sum(c * w for c, w in nilai) / sum(w for _, w in nilai), 2), "source": "roll", "ref": ""}
    for r in rolls:
        _, po_id = await roll_supplier_provenance(r)
        asal = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) if po_id else None
        if harga := await _po_item_price(asal, prod):
            return {"price": harga, "source": "po", "ref": asal.get("po_number") or ""}
    akhir = await harga_beli.harga_terakhir(prod, supplier_id, entity_id)
    if akhir and not akhir["ragu"]:
        lama = await db.purchase_orders.find_one({"id": akhir["po_id"]}, {"_id": 0})
        if harga := await _po_item_price(lama, prod):
            return {"price": harga, "source": "last_po", "ref": akhir["rujukan"]}
    src = await harga_beli.cari(supplier_id=supplier_id, product_id=prod.get("id") or "", unit=prod.get("base_unit") or "", entity_id=entity_id, prod=prod, termasuk_ppn=False)
    return {"price": harga_beli.bersih(src), "source": src["source"], "ref": src["source_ref"]}


async def _gratis(rolls: List[Dict[str, Any]], prod: Dict[str, Any]) -> str:
    """Nomor PO asal SEMUA roll yang dipilih bila barangnya di sana berharga 0 (barang bonus). "" = bukan barang gratis."""
    dari = []
    for r in rolls:
        _, po_id = await roll_supplier_provenance(r)
        dari.append(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) if po_id else None)
    nol = [p for p in dari if await _harga.barang_di_po(p, prod.get("id") or "") and await _po_item_price(p, prod) <= 0]
    return (nol[0].get("po_number") or "PO asalnya") if nol and len(nol) == len(dari) else ""


async def _po_item_price(po, prod) -> float:
    """Harga baris PO per SATUAN DASAR produk, sesudah diskon dan tanpa PPN (`nilai_retur_beli.harga_po`). Roll yang mutunya turun: harga
    barang di PO-nya."""
    from services.nilai_retur_beli import harga_po
    pid = await _harga.barang_di_po(po, prod.get("id") or "")
    return round(await harga_po(po, {**prod, "id": pid}, tanpa_ppn=True), 2) if pid else 0.0


async def _wh_name(warehouse_id) -> str:
    if not warehouse_id:
        return ""
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "name": 1})
    return (wh or {}).get("name", "")


# ─── R5.4b — REVERSAL / KOREKSI retur beli (Nota Debit) ──────────────────────

async def reverse_settlement(return_id: str, actor: str, reason: str = "") -> Dict[str, Any]:
    """R5.4b — Batalkan/koreksi retur beli yang sudah DIFINALISASI (barang keluar + Nota Debit + GL),
    aman terhadap integritas (append-only, idempotent).

    Membalik (pola sama dgn reversal retur jual):
      a) JE `purchase_return` (Persediaan/Hutang-GRIR/Kas + reversal PPN) dibalik (Dr↔Cr → net 0).
      b) Barang DIKEMBALIKAN ke persediaan: roll `returned_supplier` → available (length utuh) atau
         length parsial dipulihkan; catat movement `return_out_reversal` + rebuild_balance.
      c) AP PO dipulihkan (bila ap_credit): `returned_amount` dikurangi + recompute status bayar PO.
      d) Refund kas di-void (bila refund).
      e) Nota Debit di-void (nomor disimpan utk audit) + status → `cancelled` + metadata reversal.

    Guard: hanya retur terfinalisasi (stock_adjusted & supplier ACCEPTED); belum di-reversal;
    roll retur (yg dikonsumsi penuh) masih `returned_supplier` & tak dipesan/dikomit transaksi lain.
    """
    ret = await db.purchase_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError("Retur beli tidak ditemukan")
    # Idempotent — sudah dibatalkan/di-reversal.
    if ret.get("reversed") or ret.get("status") == "cancelled":
        return safe_doc(ret)
    if ret.get("supplier_flow") and ret.get("status") == "approved" and ret.get("supplier_status") == prs.REQUESTED:
        return await _batal_sebelum_kirim(ret, actor, reason)
    if not ret.get("stock_adjusted") or ret.get("supplier_status") != prs.ACCEPTED:
        raise ValueError(
            "Hanya retur beli yang sudah difinalisasi (barang keluar + Nota Debit + jurnal GL) "
            f"yang bisa di-reversal. Status: '{ret.get('status')}' / supplier: "
            f"'{prs.SUPPLIER_STATUS_LABEL.get(ret.get('supplier_status') or '', '—')}'.")

    movements, rolls_by_id = await _barang_keluar(return_id)
    if not movements:
        raise ValueError(
            "Tidak ada mutasi barang keluar untuk retur ini — reversal otomatis tidak aman (jurnal & AP tidak dibalik "
            "tanpa barang kembali). Lakukan koreksi manual.")

    # ── GUARDS ──────────────────────────────────────────────────────────────
    # Roll retur harus masih ada agar bisa dikembalikan. (Roll yang dikonsumsi PENUH
    # kini 'returned_supplier' = terminal/keluar ke supplier — aman dipulihkan; tak perlu
    # cek reservasi karena roll tidak mungkin dikomit selagi berstatus returned_supplier.)
    for m in movements:
        rid = m.get("roll_id")
        roll = rolls_by_id.get(rid)
        if not roll:
            raise ValueError(
                f"Roll sumber retur (id {rid}) sudah tidak ada. Reversal otomatis tidak aman — "
                "lakukan koreksi manual di jurnal.")

    # FIX-6 (D2) — efek PO pilihan tolak QC: tugas pengganti yang sudah menerima barang → koreksi ditolak.
    from services import purchase_return_remedy as _prr
    await _prr.assert_can_undo(ret)

    # ── ACTIONS (idempotent) ─────────────────────────────────────────────────
    # INV-ATOMIC-01 (T-01 Opsi B) — klaim retur SESUDAH guard, SEBELUM JE/roll/AP/kas ditulis.
    from services import atomic_claim as _saga
    from services import niat as _niat
    terkunci = await _saga.claim("purchase_returns", return_id, "purchase_return_reverse",
                                 precondition={"reversed": {"$ne": True}, "status": {"$ne": "cancelled"},
                                               "stock_adjusted": True}, actor=actor, niat={"actor": actor, "reason": reason})
    ringkas = await _niat.jalankan("purchase_returns", terkunci, _tuntaskan_batal)
    fresh = safe_doc(await db.purchase_returns.find_one({"id": return_id}, {"_id": 0}))
    fresh["_reversal_summary"] = ringkas
    return fresh


async def _batal_sebelum_kirim(ret: Dict[str, Any], actor: str, reason: str) -> Dict[str, Any]:
    """P2-A — retur lewat pemasok yang disetujui tetapi belum dikirim: rollnya bebas lagi. Belum ada nota debit, jurnal, atau hutang
    yang berubah."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("purchase_returns", ret["id"], "purchase_return_cancel_rma", actor=actor, precondition={
        "status": "approved", "supplier_status": prs.REQUESTED, "stock_adjusted": {"$ne": True}}, niat={"actor": actor, "reason": reason})
    n = await _niat.jalankan("purchase_returns", kunci, _tuntaskan_batal_rma)
    return {**safe_doc(await db.purchase_returns.find_one({"id": ret["id"]}, {"_id": 0})), "_reversal_summary": {"rolls_restored": n}}


async def _tuntaskan_batal_rma(ret: Dict[str, Any], n: Dict[str, Any]) -> int:
    from services import atomic_claim as _saga
    dilepas = await _pegang.lepas(ret, n["actor"], f"retur beli {ret.get('number', '')} dibatalkan sebelum dikirim")
    now = now_iso()
    _fin = _saga.finish_set({"status": "cancelled", "reversed": True, "reversed_by": n["actor"], "reversed_at": now,
                             "reversal_reason": n["reason"], "updated_at": now})
    _fin["$push"] = {"status_history": _prds.history_entry("cancelled", n["actor"], n["reason"], "reverse")}
    await pintu_status.tulis("purchase_returns", {"id": ret["id"], **_saga.milik(ret)}, _fin, aktor=n["actor"], catatan=n["reason"],
                             hanya_dari="approved")
    return dilepas


async def _barang_keluar(return_id: str) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Mutasi keluar retur ini (SSOT roll yang dikeluarkan) dan rollnya kini."""
    # FIX-3b (B2b PRT-01/02) — retur yang lahir dari TOLAK QC menulis mutasi `movement_type=qc_reject_return` (tanpa
    # field `type`): dulu tidak ketemu → 0 roll dipulihkan padahal jurnal & AP tetap dibalik. Kini dua jenis dicari.
    movements = await db.inventory_movements.find(
        {"ref_type": "purchase_return", "ref_id": return_id,
         "$or": [{"type": "return_out"}, {"movement_type": {"$in": ["return_out", "qc_reject_return"]}}]}, {"_id": 0}
    ).to_list(10000)
    return movements, {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [m.get("roll_id") for m in movements if m.get("roll_id")]}}, {"_id": 0})}


async def _tuntaskan_batal(terkunci: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Pembatalan retur di bawah kuncinya, lalu kunci PO-nya (PP-12)."""
    async with _kunci_po(terkunci, n["actor"]):
        return await _urungkan(terkunci, n)


async def _urungkan(terkunci: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Semua tulisan pembatalan, di bawah kunci returnya dan PO-nya; tiap langkah aman diulang (G7-T2)."""
    from services import atomic_claim as _saga
    from services import gl_service
    from services import niat as _niat
    from services import purchase_return_remedy as _prr
    from services.return_intake_service import catat_mutasi
    ret, return_id, actor, reason, now = terkunci, terkunci["id"], n["actor"], n["reason"], now_iso()
    sejak = terkunci["saga_lock"].get("sejak") or terkunci["saga_lock"]["started_at"]
    outcome = (ret.get("supplier_outcome") or prs.OUTCOME_AP_CREDIT).lower()
    is_refund = outcome == prs.OUTCOME_REFUND
    movements, rolls_by_id = await _barang_keluar(return_id)
    # G1-F (KB-14) — nota debitnya sudah memotong kontrabon: dinilai SESUDAH kunci nota dipegang (kunci yang sama dengan
    # `contra_bon_service.add_deduction`), jadi pemotongan dan pembatalan bersamaan tidak bisa sama-sama lolos.
    from services.nota_debit_service import tolak_bila_terpotong
    if sebab := await tolak_bila_terpotong(ret):
        raise _niat.belum_berubah(HTTPException(status_code=409, detail=sebab))
    # a) Balik JE retur beli. P1-F — kas pengembalian uangnya ditahan dulu: sudah dicocokkan dengan mutasi bank → ditolak utuh.
    from services import kas_void_klaim as kvk
    rev_jes: List[Dict[str, Any]] = []
    try:
        async with kvk.selama_dibalik("purchase_return", [return_id], pemilik=return_id, dokumen="purchase_returns") as kas:
            await gl_service.post_durable(
                "purchase_returns", return_id, lambda: gl_service.jurnal_pertama(gl_service.reverse_document(
                    "purchase_return", return_id, reason=reason or "Pembatalan/koreksi retur beli", actor_name=actor), rev_jes),
                source_type=gl_service.jenis_pembalik("purchase_return"), source_id=return_id, field="batal_gl_status", raise_on_fail=True)
    except kvk.KasTidakDibatalkan as exc:
        galat = HTTPException(status_code=409, detail=str(exc))
        raise (galat if exc.terlanjur else _niat.belum_berubah(galat)) from exc

    # b) Kembalikan barang ke persediaan (undo konsumsi roll).
    tugas = await _prr.tugas_qc(ret)   # P2-A — asal tolak QC: rollnya menunggu keputusan QC lagi
    combos: set = set()
    restored = 0
    for m in movements:
        rid = m.get("roll_id")
        roll = rolls_by_id.get(rid)
        if not roll:
            continue
        qty = abs(round(float(m.get("quantity", 0) or 0), 2))
        kembali = _rs.sudah(roll, "purchase_return_reverse", return_id, sejak)   # sebelum server mati; mutasi dan saldonya dilengkapi di bawah
        if not kembali and roll.get("status") == RETURNED_STATUS:
            kembali = True
            # dikonsumsi PENUH → kembalikan status ASAL (length masih utuh): yang belum diperiksa QC atau ditolak QC (FIX-3b
            # PRT-05) kembali ke KARANTINA, bukan langsung tersedia dijual. CAS status.
            await _rs.transition(rid, _status_asal(roll, ret, m.get("movement_type")), from_=RETURNED_STATUS, actor=actor, action="purchase_return_reverse",
                                 reason=f"retur beli {ret.get('number', '')} dibatalkan — barang kembali ke stok"
                                        + (f": {reason}" if reason else ""),
                                 ref={"type": "purchase_return", "id": return_id, "no": ret.get("number", "")},
                                 extra_set={"returned_ref": None, "supplier_return_ref": None, "unreturned_at": now, "unreturned_by": actor,
                                            **({"qc_task_id": tugas} if tugas else {})},
                                 rebuild=False)   # saldo dibangun ulang di bawah (combos)
        elif not kembali:
            # dikonsumsi PARSIAL (length dikurangi) → tambahkan kembali length.
            await db.inventory_rolls.update_one({"id": rid, "retur_dibatalkan": {"$ne": m["id"]}}, {
                "$inc": {"length_remaining": qty, "length_initial": qty}, "$push": {"retur_dibatalkan": m["id"]},
                "$set": {"updated_at": now}})
        if kembali:
            from services.roll_hold_service import selaraskan
            await selaraskan(rid)   # yang kembali ke karantina tetapi ditahan MD Quality selagi di pemasok tetap ditahan
        await catat_mutasi({
            "product_id": roll.get("product_id", ""),
            "warehouse_id": roll.get("warehouse_id", ""),
            "owner_entity_id": roll.get("owner_entity_id", ""),
            "type": "return_out_reversal", "movement_type": "return_out_reversal", "direction": "in",
            "quantity": qty, "unit": roll.get("unit", "meter"), "roll_id": rid,
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if rid else None),
            "ref_type": "purchase_return", "ref_id": return_id,
            "source_document": ret.get("number", ""),
            "notes": f"Reversal retur beli {ret.get('number','')} — barang dikembalikan ke stok",
            "timestamp": now}, (return_id, m["id"], "batal"))
        restored += 1
        if roll.get("product_id") and roll.get("warehouse_id"):
            combos.add((roll["product_id"], roll["warehouse_id"], roll.get("owner_entity_id", "")))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)
    await hak_roll.sesudah_fakta({"product_id": pid, "owner_entity_id": eid} for pid, _, eid in combos)

    if tugas:
        await _prr.buka_lagi_qc(ret, tugas, actor, reason)

    # c) Pulihkan AP PO (ap_credit) — kembalikan returned_amount. FIX-6 — "ganti barang" tidak pernah memotong AP.
    if ret.get("po_id") and not is_refund and ret.get("ap_adjusted", True):
        await _prr.hutang_po_sekali(ret["po_id"], f"{return_id}:hutang_balik", -float(ret.get("grand_total") or (
            float(ret.get("total_amount", 0) or 0) + float(ret.get("ppn_amount", 0) or 0))))

    # d) Void refund kas (refund).
    for kas_id in kas:
        await kvk.void_dokumen(kas_id, alasan=reason, oleh=actor)

    # c2) FIX-6 (D2) — balik efek PO pilihan tolak QC (PO dibuka lagi / ditutup kurang).
    remedy_undo = await _prr.undo(ret, actor, reason)

    # e) Void Nota Debit + status → cancelled + metadata reversal (append-only).
    _fin = _saga.finish_set({
        "status": "cancelled", "reversed": True, "reversed_by": actor, "reversed_at": now,
        "reversal_reason": reason, "reversal_je_ids": [j.get("id") for j in rev_jes],
        "debit_note_voided": True, "stock_adjusted": False, "updated_at": now,
        **({"remedy_undo": remedy_undo} if remedy_undo else {})})
    _fin["$push"] = {"status_history": _prds.history_entry("cancelled", actor, reason, "reverse")}
    await pintu_status.tulis("purchase_returns", {"id": return_id, **_saga.milik(terkunci)}, _fin, aktor=actor, catatan=reason,
                             hanya_dari=terkunci.get("status"))

    return {"reversal_jes": len(rev_jes), "rolls_restored": restored, "outcome": outcome, "refund_voided": is_refund}
