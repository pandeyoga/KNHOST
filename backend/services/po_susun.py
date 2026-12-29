"""PP-07 (A19) — SATU penyusun PO untuk semua pintu.

PO lahir dari banyak pekerjaan: form Buat PO, permintaan pembelian (satu, gabungan, atau dari pesanan khusus), pemenang penawaran,
tarikan Kontrak Pembelian, bahan order makloon, dan kartu Tanya KN. Semuanya memanggil `rakit` di sini, jadi barang yang sama
menghasilkan harga, satuan, pajak, gudang, termin, dan persetujuan yang sama. Pintunya hanya menyebut asal dan isinya; tidak ada
pintu yang merakit baris atau kepala PO sendiri (dijaga `verify_susun_po.py`, INV-PO-BELI-01).

Urutan pemakaiannya: `pemasok_sah` → `periksa_barang` → `susun` (baris) → `rakit` (dokumen utuh, belum disimpan) → simpan →
`sesudah_lahir`. Kontrak berjumlah yang sisanya dipakai dikunci pemanggilnya selama itu (`kunci_kontrak`).

Aturan "barang ini boleh dibeli dari pemasok ini" (VP-4) dipasang di SATU tempat: `periksa_barang`."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, next_doc_number, now_iso, rupiah, safe_doc, timeline_entry
from db import db
from services import harga_beli, po_persetujuan
from services.book_date import tanggal_buku
from services import uom_rules_service as uomr
from services.config_service import compute_order_pricing

logger = logging.getLogger(__name__)
SEBUTAN = "Pesanan Pembelian (PO)"


# ─── Pemasok ─────────────────────────────────────────────────────────────────
async def pemasok_sah(supplier_id: str, nama: str = "", kontak: str = "", *, entity_id: str, sebutan: str = SEBUTAN) -> Dict[str, Any]:
    """`{id, name, contact, npwp, doc}` pemasok yang boleh menerima pembelian baru: ada, masih aktif, pemasok barang, dan bukan PT
    sendiri. Nama ketikan mengikuti pagar yang sama dan pengaturan "PO wajib memilih pemasok dari daftar"."""
    from services import vendor_kind as vk
    nama = (nama or "").strip()
    if supplier_id:
        s = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}))
        if not s:
            raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
        if s.get("status") == "inactive":   # P16b (MASTER-05) — pemasok yang dihentikan; PO lamanya tetap jalan
            raise HTTPException(status_code=400, detail=(
                f"Supplier “{s.get('name', '')}” sudah dinonaktifkan, jadi tidak bisa dipakai untuk pembelian baru. "
                "Aktifkan kembali di Pemasok bila memang masih dipakai, atau pilih pemasok lain."))
        await vk.assert_pemasok_produk(s, doc_label=sebutan)   # FASE E-7 — PT grup lewat Antar Entitas · G4-C — bukan pemasok biaya
        return {"id": s["id"], "name": s.get("name", ""), "npwp": s.get("npwp", ""), "doc": s,
                "contact": kontak or " | ".join(x for x in (s.get("pic_name", ""), s.get("phone", "")) if x)}
    if not nama:
        raise HTTPException(status_code=400, detail="Supplier wajib dipilih atau diisi")
    # Nama bebas pun tidak boleh menjadi pintu belakang ke PT grup.
    from services import group_partner_service as grp
    if ent := await grp.match_group_entity(name=nama):
        await grp.assert_supplier_not_group_entity({"group_entity_id": ent["id"], "partner_kind": "entity"}, doc_label=sebutan)
    from services.config_resolver import value_of
    if bool(await value_of("purchasing.require_supplier_master", {"entity_id": entity_id})):
        raise HTTPException(status_code=400, detail=(
            "PO wajib memilih supplier master (Pengaturan → Pembelian & Tagihan Supplier → 'PO wajib memilih supplier master' aktif). "
            f"Daftarkan '{nama}' di menu Pemasok terlebih dahulu."))
    return {"id": "", "name": nama, "npwp": "", "contact": kontak, "doc": {}}


# ─── Barang ──────────────────────────────────────────────────────────────────
async def periksa_barang(baris: List[Dict[str, Any]], *, pemasok: Dict[str, Any], entity_id: str, sebutan: str = "PO", alasan_jalur: str = "",
                         periksa_jalur: bool = True) -> Dict[str, Dict[str, Any]]:
    """Barang yang akan dibeli: ada di katalog, sekali saja di PO itu, jumlahnya lebih dari nol, belum dihentikan, dan jalurnya
    memang beli. → {id: barang}. Dipanggil semua pintu, juga untuk baris baru di revisi PO."""
    from services import restock_source_service as rss, rnd_gate
    from services.po_line_guard import duplicate_line_message
    from services.special_order_beli import bebas_rilis
    ids = [str(b.get("product_id") or "") for b in baris]
    if kembar := duplicate_line_message(ids):   # KN-B15
        raise HTTPException(status_code=400, detail=kembar)
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": list(set(ids))}}, {"_id": 0})}
    for b in baris:
        if not (p := produk.get(b.get("product_id"))):
            raise HTTPException(status_code=404, detail=f"Produk {b.get('product_id')} tidak ditemukan")
        if float(b.get("quantity") or 0) <= 0:
            raise HTTPException(status_code=400, detail=f"Jumlah {p.get('sku') or 'barang'} harus lebih dari 0.")
    bebas = await bebas_rilis(list(produk.values()))   # G7-T3 — SKU pesanan khusus yang jalurnya diputus beli
    await rnd_gate.assert_orderable([p for p in produk.values() if p["id"] not in bebas], entity_id=entity_id, where=sebutan)
    if periksa_jalur:   # P05 DEC-07 — barang yang biasanya dimakloon butuh alasan untuk dibeli jadi
        try:
            await rss.check_lines([(produk[i], "purchase") for i in ids], reason=alasan_jalur, entity_id=entity_id, where=sebutan)
        except rss.RestockRouteError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    # ── TEMPAT ATURAN PEMASOK (VP-4, docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md §3) ──
    # `boleh_beli.wajib(pemasok["id"], ids, entity_id, di=sebutan)` dipanggil di sini, satu kali untuk semua pintu. Belum dipasang:
    # masih ada pertanyaan yang belum dijawab pemilik.
    return produk


async def susun(isian: Dict[str, Any], prod: Dict[str, Any], *, pemasok: Dict[str, Any], entity_id: str, engine: Dict[str, Any],
                grade_boleh_turun: bool = False, kecuali_po: str = "", termasuk_ppn: Optional[bool] = None) -> Dict[str, Any]:
    """SATU baris PO. `isian`: product_id, quantity, unit, price (0 = dicari), discount_percent (None = ikut sumber harganya),
    expected_grade, qty_rolls, unit_factor, unit_factor_to, inspection_requested, perkiraan, kontrak {id, nomor, satuan} (tarikan
    Kontrak Pembelian), dan `harga_tetap` = harga yang sudah diputuskan di luar pencari (penawaran yang menang, kontrak yang ditarik, pemenang
    sample): {source, price, discount_percent, termasuk_ppn, kalimat, contract_id, contract_number}. `termasuk_ppn` = dasar PPN PO-nya bila sudah pasti.

    Harga, diskon, dan dasar PPN selalu dari satu sumber: harga yang diketik orang memakai diskon yang diketiknya dan dasar PPN PO-nya; selain
    itu ketiganya ikut sumbernya, dan `rakit` menyamakan dasar PPN semua barisnya."""
    from domain_registry import DomainValidationError
    from services import dual_qty_service as dual, grade_service
    dasar, sku = prod.get("base_unit") or "meter", prod.get("sku") or ""
    satuan, jumlah = (str(isian.get("unit") or "")).strip() or dasar, float(isian.get("quantity") or 0)
    try:   # Fase B (D-07) — jumlah stok wajib berjejak; satuan tanpa aturan ditolak, bukan dihitung satu banding satu
        jejak = await uomr.convert_with_trail(prod, jumlah, satuan, dasar, engine=engine, context="purchase_order", line=isian)
    except uomr.UomRuleError as exc:
        raise HTTPException(status_code=400, detail=f"Barang {sku}: {exc}") from exc
    src = await harga_beli.cari(supplier_id=pemasok["id"], product_id=prod["id"], qty=jumlah, unit=satuan, entity_id=entity_id, prod=prod,
                                perkiraan=float(isian.get("perkiraan") or 0), kecuali_po=kecuali_po, engine=engine, termasuk_ppn=termasuk_ppn)
    jejak_harga, sumber, harga, diskon = src["explain"], src["source"], float(isian.get("price") or 0), isian.get("discount_percent")
    kontrak, tetap = isian.get("kontrak") or {}, isian.get("harga_tetap") or {}
    sama = src["price"] > 0 and abs(harga - src["price"]) <= 0.005
    dasar_harga: Optional[bool] = src["price_includes_ppn"]   # None = harga ketikan orang: dasar PPN PO-nya
    if tetap:
        sumber, harga, diskon, dasar_harga = tetap["source"], float(tetap["price"]), tetap.get("discount_percent") or 0, tetap.get("termasuk_ppn")
        jejak_harga.append(harga_beli.langkah(tetap["kalimat"], harga, satuan))
    elif harga > 0 and not sama:   # diketik orang: dipakai, dan bedanya dengan kontrak dicatat
        dasar_harga = None
        if src["source"] in ("contract", "blanket") and src["price"] > 0:
            jejak_harga.append(harga_beli.langkah(f"Harga diisi manual, menggantikan {harga_beli.SUMBER[src['source']]} {src['source_ref']}", src["price"], satuan, harga))
            sumber = "manual_override"
        else:
            jejak_harga.append(harga_beli.langkah("Harga diisi manual", harga, satuan))
            sumber = "manual"
    else:
        harga = src["price"]
        if harga <= 0:
            raise HTTPException(status_code=400, detail=harga_beli.pesan_belum_ada(src, prod, pemasok.get("name", "")))
        diskon = src["discount_percent"] if diskon is None else diskon
    mutu = isian.get("expected_grade") or src["expected_grade"]
    try:   # Fase A · PS-09/D-19
        eg = grade_service.resolve_expected_grade(mutu, prod, allow_derive=grade_boleh_turun)
    except DomainValidationError as exc:
        raise HTTPException(status_code=400, detail=f"Item {sku}: {exc.message}") from exc
    row = {
        "product_id": prod["id"], "sku": sku, "product_name": prod.get("name", ""),
        "line_code": str(prod.get("line_code") or "").strip().lower(),   # FASE L — lini yang mengerjakan pembelian ini
        "expected_grade": eg["grade"], "expected_grade_source": eg["source"] if isian.get("expected_grade") or not mutu else src["expected_grade_from"],
        "inspection_requested": bool(isian.get("inspection_requested")),   # FIX-6
        "quantity": isian["quantity"], "unit": satuan, "base_unit": dasar, "quantity_base": jejak["base_qty"], "uom_trail": jejak,
        "price": round(harga, 2), "discount_percent": float(diskon or 0), "received_qty": 0.0,
        **(await dual.stamp({**isian, "unit": satuan})), "received_rolls": None,   # FASE U — roll yang dipesan = rencana
        # FASE E/F — kode dan satuan versi pemasok, kontraknya, dan asal harganya
        **{k: src[k] for k in ("supplier_item_id", "supplier_sku", "supplier_item_name", "supplier_uom", "supplier_conv_factor", "contract_id", "contract_number")},
        "price_source": sumber, "sourcing_explain": jejak_harga, **{k: tetap[k] for k in ("contract_id", "contract_number") if tetap.get(k)},
    }
    jatah = kontrak if kontrak else {"id": src["blanket_id"], "nomor": src["blanket_number"], "satuan": src["blanket_unit"]} if sumber == "blanket" else {}
    if jatah.get("id"):
        row.update(blanket_id=jatah["id"], blanket_number=jatah.get("nomor", ""), blanket_qty=await _di_satuan(prod, jumlah, satuan, jatah.get("satuan") or satuan, engine))
        if not kontrak:   # nilainya menurut kontrak, di dasar PPN kontraknya
            row["blanket_value"] = round(row["blanket_qty"] * float(src["source_price"]), 2)
    # Ikut dari sumbernya ke kepala PO; tidak disimpan di baris.
    row["_ikut"] = {"termin": src["payment_term_code"], "lama_kirim": src["lead_time_days"], "di_bawah_moq": src["below_moq"], "moq": src["moq"],
                    "moq_unit": src["moq_unit"], "termasuk_ppn": dasar_harga}
    return row


async def _di_satuan(prod: Dict[str, Any], jumlah: float, dari: str, ke: str, engine: Any = None) -> float:
    if uomr.normalize_unit(dari) == uomr.normalize_unit(ke):
        return jumlah
    return float((await uomr.convert_with_trail(prod, jumlah, dari, ke, engine=engine))["base_qty"])


# ─── Kontrak berjumlah ───────────────────────────────────────────────────────
@asynccontextmanager
async def kunci_kontrak(supplier_id: str, product_ids: Iterable[str], entity_id: str, pelaku: str, *, dan: Iterable[str] = ()) -> AsyncIterator[None]:
    """Selama PO disusun dan disimpan, sisa Kontrak Pembelian yang mungkin dipakainya tidak dibaca orang lain. `dan` = kontrak yang sudah
    dipakai PO itu (revisi)."""
    from services import blanket_po_service as bps
    ids = set(await db.purchase_orders.distinct("id", {
        "po_type": "blanket", "status": "active", "supplier_id": supplier_id, "entity_id": entity_id,
        "contract_items.product_id": {"$in": [p for p in product_ids if p]}})) if supplier_id else set()
    async with bps.terkunci({*ids, *dan}, pelaku):
        yield


# ─── Kepala PO ───────────────────────────────────────────────────────────────
async def termin(kode: str, entity_id: str, *, supplier_id: str, baris: Iterable[Dict[str, Any]] = (), induk: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Termin bayar: yang dipilih orang → kontrak berjumlah yang ditarik → termin kontrak bila SEMUA barangnya berkontrak dengan termin
    yang sama → termin pemasoknya."""
    from services.supplier_service import resolve_payment_term, tolak_termin_nonaktif
    kode, dari_induk = (kode or "").strip().upper(), str((induk or {}).get("payment_term_code") or "").upper()
    if kode and kode != dari_induk:
        await tolak_termin_nonaktif(kode, entity_id)
    if not kode:
        dari_baris = {(b.get("_ikut") or {}).get("termin") or "" for b in baris}
        kode = dari_induk or (next(iter(dari_baris)) if len(dari_baris) == 1 else "")
    if not kode and supplier_id:
        kode = str(((await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "payment_term_code": 1})) or {}).get("payment_term_code") or "").upper()
    hasil = await resolve_payment_term(kode, entity_id)
    if kode and not hasil:
        raise HTTPException(status_code=400, detail=f"Termin pembayaran '{kode}' tidak ada di master.")
    return hasil


def harga_termasuk_ppn(pilihan: Optional[bool], baris: Iterable[Dict[str, Any]], induk: Optional[Dict[str, Any]], bawaan: bool, tax_mode: str = "") -> bool:
    """Dasar PPN satu PO: PO tanpa PPN tidak pernah "sudah termasuk PPN" → yang dipilih orang → kontrak yang ditarik → dasar semua harganya bila
    sama → pengaturan PT. Baris yang dasarnya lain dihitung ke sana oleh `rakit`, jadi nilainya tetap: PPN di harga lamanya tidak ikut dibayar."""
    if harga_beli.tanpa_ppn(tax_mode):
        return False
    if pilihan is not None:
        return pilihan
    if induk:
        dari_kontrak = harga_beli.dasar_ppn(induk)
        return bawaan if dari_kontrak is None else dari_kontrak
    tanda = [(b.get("_ikut") or {}).get("termasuk_ppn") for b in baris]
    return harga_beli.pilih_dasar([bawaan if t is None else t for t in tanda], bawaan)


def samakan_ppn(baris: Iterable[Dict[str, Any]], ppn: bool, faktor: float) -> List[str]:
    """Harga tiap baris di dasar PPN PO-nya. → kalimat untuk yang dihitung ulang, supaya angkanya tidak mengejutkan. Angkanya di jejak barisnya."""
    out = []
    for b in baris:
        asal = (b.get("_ikut") or {}).get("termasuk_ppn")
        baru = b["price"] if asal is None else harga_beli.ubah_ppn(float(b["price"]), asal, ppn, faktor)
        if baru != b["price"]:
            kalimat = f"dihitung dari {'sudah' if asal else 'belum'} termasuk PPN ke {'sudah' if ppn else 'belum'} termasuk PPN"
            if b.get("blanket_id") and b.get("blanket_value") is None:   # tarikan: sisa kontraknya tetap dihitung di dasar PPN kontraknya
                b["blanket_value"] = round(float(b.get("blanket_qty") or 0) * float(b["price"]), 2)
            b.update(sourcing_explain=[*(b.get("sourcing_explain") or []), harga_beli.langkah(f"Harga {kalimat}", b["price"], b.get("unit") or "", baru)], price=baru)
            out.append(f"{b.get('sku')}: harganya {kalimat}, supaya semua harga di PO ini satu dasar.")
    return out


def perkiraan_datang(tanggal: str, baris: Iterable[Dict[str, Any]], pemasok: Dict[str, Any]) -> str:
    """Tanggal yang dipilih; kosong = hari ini ditambah lama kirim terlama yang tercatat (kontrak, Barang Pemasok, daftar harga, atau
    pemasoknya). Tidak ada satu pun yang tercatat = tetap kosong."""
    from datetime import timedelta
    from services.book_date import hari_ini
    if (tanggal or "").strip():
        return tanggal.strip()
    bawaan = int((pemasok.get("doc") or {}).get("lead_time_days") or 0)
    lama = max((int((b.get("_ikut") or {}).get("lama_kirim") or 0) or bawaan for b in baris), default=bawaan)
    return (hari_ini() + timedelta(days=lama)).isoformat() if lama > 0 else ""


async def rakit(baris: List[Dict[str, Any]], *, entity_id: str, pemasok: Dict[str, Any], tujuan: Dict[str, Any], actor: Dict[str, Any],
                asal: Dict[str, Any], judul: str, rincian: str = "", tanggal: str = "", catatan: str = "", diskon_pesanan: float = 0.0, tax_mode: str = "",
                kode_termin: str = "", termasuk_ppn: Optional[bool] = None, induk: Optional[Dict[str, Any]] = None, po_type: str = "standard",
                paksa: str = "", periksa_harga: bool = True, po_id: str = "", pembuat: str = "", anggaran: Optional[Dict[str, Any]] = None,
                galat_anggaran: Any = None, coba: bool = False,
                peringatan_lain: Optional[List[str]] = None) -> Dict[str, Any]:
    """Dokumen PO utuh, belum disimpan: pajak, termin, jatuh tempo, persetujuan, anggaran, dan jejaknya. `asal` = kolom milik pintunya
    (permintaan, penawaran, kontrak). `paksa` = sebab persetujuan yang tidak bergantung nilainya. Nomornya diambil di sini;
    `coba` = hanya memeriksa, jadi tidak mengambil nomor."""
    from services import blanket_po_service as bps, budget_service
    from services.po_board_service import PO_BOARD_EMPTY
    from services.supplier_service import pajak_pemasok, payment_due_date, ppn_mode_of
    from role_registry import role_label
    satu_termin = await termin(kode_termin, entity_id, supplier_id=pemasok["id"], baris=baris, induk=induk)
    at = await harga_beli.aturan(entity_id)
    pajak = await pajak_pemasok(pemasok["id"], entity_id, pemasok=pemasok.get("doc") or None)
    tax_mode = (tax_mode or "").strip().lower() or pajak["tax_mode"]   # tidak dipilih = ikut status pajak pemasoknya
    if pajak["tercatat"] and harga_beli.tanpa_ppn(tax_mode):   # harga dari pemasok bukan PKP tidak memuat PPN, apa pun tanda di penawaran atau kontraknya
        for b in baris:
            b["_ikut"] = {**(b.get("_ikut") or {}), "termasuk_ppn": False}
    ppn_termasuk = harga_termasuk_ppn(termasuk_ppn, baris, induk, at["termasuk_ppn"], tax_mode)
    disamakan = samakan_ppn(baris, ppn_termasuk, at["faktor"])
    datang = perkiraan_datang(tanggal, baris, pemasok)
    peringatan = [f"{b['sku']}: jumlahnya di bawah pesanan paling sedikit {b['_ikut']['moq']:g} {b['_ikut']['moq_unit']}. Pastikan dulu ke pemasoknya."
                  for b in baris if (b.get("_ikut") or {}).get("di_bawah_moq")] + disamakan + (peringatan_lain or [])
    if pajak["tercatat"] and not harga_beli.tanpa_ppn(tax_mode):
        peringatan.append(f"{pemasok['name']} tercatat bukan PKP, tetapi PO ini kena PPN. Periksa lagi pilihannya.")
    from services import placement_rules as pr   # ATURAN-GUDANG — peringatan dini; penolakannya saat barangnya datang
    if sebab := await pr.sebab_ditolak(tujuan["warehouse"]["id"], [{"product_id": b["product_id"], "owner_entity_id": entity_id} for b in baris], singgah=pr.DATANG, mutu=False):
        peringatan.append(sebab)
    bersih = [{k: v for k, v in b.items() if k != "_ikut"} for b in baris]
    pricing = await compute_order_pricing(bersih, entity_id, diskon_pesanan, cfg_section="purchasing", tax_override=tax_mode,
                                          ppn_mode_override=ppn_mode_of(ppn_termasuk))
    items, total, akhir = pricing["items"], pricing["total_amount"], pricing["grand_total"]
    if not induk:   # PO pintu lain yang memakai Kontrak Pembelian melewati sisanya → disetujui dulu, sama dengan tarikan yang berlebih
        lebih = [x for bid in sorted({i["blanket_id"] for i in items if i.get("blanket_id")}) for x in await bps.lebih_baris(bid, items)]
        paksa = paksa or ("blanket_overcall" if lebih else "")
        rincian = "; ".join(x for x in (rincian, "melewati sisa kontrak: " + "; ".join(lebih) if lebih else "") if x)
    appr = await po_persetujuan.nilai(entity_id, total, pemasok["id"], items, periksa_harga=periksa_harga, paksa=paksa, termasuk_ppn=ppn_termasuk)
    nama = pembuat or actor.get("name") or "Admin"
    tl = [timeline_entry("created", judul, nama, f"{len(items)} item · {rupiah(total)}" + (f" · {rincian}" if rincian else ""))]
    if appr["needs_approval"]:
        dev = appr["price_deviation"]
        tl.append(timeline_entry("submitted_for_approval", f"Menunggu persetujuan {role_label(appr['required_role'])}", nama,
                                 f"deviasi harga +{dev['max_deviation_pct']}%" if dev["flagged"] else "melewati sisa kontrak" if paksa == "blanket_overcall" else "nilai melebihi batas"))
    now = now_iso()
    gudang = tujuan["warehouse"]
    po = {
        "id": po_id or new_id("po"),
        "po_number": "" if coba else await next_doc_number("purchase_orders", "po_number", "PO-", entity_id=entity_id),
        "po_type": po_type, "parent_po_id": (induk or {}).get("id", ""), "parent_po_number": (induk or {}).get("po_number", ""),
        "supplier_id": pemasok["id"], "supplier_name": pemasok["name"], "supplier_contact": pemasok["contact"], "supplier_npwp": pemasok["npwp"],
        "warehouse_id": gudang["id"], "warehouse_name": gudang.get("name", ""), "warehouse_city": gudang.get("city", ""),
        "ship_to_site_id": tujuan.get("site_id", ""), "ship_to_site_name": tujuan.get("site_name", ""),
        "items": items, "line_codes": sorted({i["line_code"] for i in items if i.get("line_code")}),
        "contract_ids": sorted({i["contract_id"] for i in items if i.get("contract_id")}),
        "total_amount": total,   # invarian: GROSS; diskon & pajak di kolom terpisah
        **{k: pricing[k] for k in ("items_discount_total", "order_discount_percent", "order_discount_amount", "discount_total", "net_subtotal", "dpp",
                                   "ppn_rate", "ppn_mode", "is_pkp", "ppn_amount", "tax_snapshot", "grand_total")},
        "tax_mode": tax_mode, "price_includes_ppn": ppn_termasuk, "nilai_tanpa_ppn": True,   # lihat `po_pricing.harga_neto`
        # Bulan anggarannya: tanggal datang yang dipilih orang, atau hari PO dibuat. Tanggal datang yang dihitung sendiri tidak menggesernya.
        "budget_date": (tanggal or "").strip() or tanggal_buku(),
        "payment_term_code": satu_termin.get("code", ""), "payment_term": satu_termin, "payment_due_date": payment_due_date(satu_termin, datang),
        "entity_id": entity_id, "expected_delivery_date": datang, "notes": catatan,
        **po_persetujuan.kolom(appr, total),
        "amount_paid": 0.0, "returned_amount": 0.0, "outstanding": round(akhir, 2), "payment_status": "unpaid", "payments": [],
        "version": 1, "amendments": [], "budget_dimension": "", "budget_key": "", **(anggaran or {}),
        **PO_BOARD_EMPTY, "timeline": tl,
        "created_by": nama, "created_by_id": actor.get("id", ""), "created_at": now, "updated_at": now,
        **asal,
    }
    try:   # R6.3 / K-12 — anggaran mencakup semua PO, dari pintu mana pun
        cek = await budget_service.enforce_po_budget(po, "po_create", actor)
    except ValueError as exc:
        raise (galat_anggaran or (lambda e: HTTPException(status_code=400, detail=str(e))))(exc) from exc
    po["budget_check"] = cek
    if cek.get("warnings"):
        po["timeline"].append(timeline_entry("budget_warning", "Peringatan anggaran", nama, " · ".join(cek["warnings"])[:400]))
    if peringatan:
        po["purchase_warnings"] = peringatan
    return po


# ─── Sesudah tersimpan ───────────────────────────────────────────────────────
async def kiriman_ulang(penanda: Any) -> Tuple[str, Optional[Dict[str, Any]]]:
    """→ (kunci kirim permintaan ini, PO yang sudah lahir darinya). Prosesnya mati sesudah PO tersimpan, lalu orangnya menekan simpan
    lagi: PO pertama yang diteruskan, bukan PO kedua. Tanpa kunci kirim = ("", None)."""
    from services import niat
    kunci = niat.kunci_niat("purchase_order", penanda)
    lahir = await db.purchase_orders.find_one({"kunci_kirim": kunci, "status": {"$nin": ["cancelled", "rejected"]}}, {"_id": 0}) if kunci else None
    if lahir:
        await sesudah_lahir(lahir)
    return kunci, lahir


async def sesudah_lahir(po: Dict[str, Any]) -> None:
    """Yang mengikuti PO baru: tugas barang masuk atau kabar ke penyetuju, pemakaian kontraknya, dan harga terakhir pemasok. Aman diulang."""
    from routers.purchase_orders import _create_inbound_tasks_for_po
    from services import contract_service as cs
    from services.alokasi_pesanan import kedatangan_berubah
    from services.notification_service import notify_po_awaiting_approval
    if po["status"] == "pending":
        await _create_inbound_tasks_for_po(po)
        await kedatangan_berubah(po)   # G5-B — pesanan yang menunggu barangnya langsung terikat ke PO ini
    elif po["status"] == "waiting_approval":
        await notify_po_awaiting_approval(po)
    await catat_harga_terakhir(po)
    for cid in sorted({i["contract_id"] for i in po.get("items") or [] if i.get("contract_id")}):
        try:
            await cs.mark_used(cid)
        except Exception as exc:  # noqa: BLE001 — hitungan pemakaian tidak boleh menggagalkan PO yang sudah tersimpan
            logger.warning("[po_susun] pemakaian kontrak %s belum tercatat: %s", cid, exc)   # KN-C10
    for bid in kontrak_dipakai(po):
        await segarkan_kontrak(bid)


async def sesudah_berubah(po: Dict[str, Any], *, lama: Optional[Dict[str, Any]] = None) -> None:
    """PO disetujui, diubah, ditolak, ditutup, atau batal → harga terakhir pemasok dan sisa Kontrak Pembelian dibaca ulang. Aman diulang."""
    for d in (po, lama or {}):
        if d:
            await catat_harga_terakhir(d)
    for bid in {b for d in (po, lama or {}) for b in kontrak_dipakai(d)}:
        await segarkan_kontrak(bid)


def kontrak_dipakai(po: Dict[str, Any]) -> List[str]:
    return sorted({po.get("parent_po_id") or "", *(i.get("blanket_id") or "" for i in po.get("items") or [])} - {""})


async def segarkan_kontrak(blanket_id: str) -> None:
    from services import blanket_po_service as bps
    if b := await db.purchase_orders.find_one({"id": blanket_id, "po_type": "blanket"}, {"_id": 0}):
        await bps.recompute_blanket_drawdown(b, persist=True)


async def catat_harga_terakhir(po: Dict[str, Any]) -> None:
    """Barang Pemasok yang barangnya ada di PO ini membaca ulang harga terakhirnya. Dipanggil saat PO lahir, disetujui, diubah, ditolak,
    atau dibatalkan: angkanya selalu dihitung dari PO yang sah, bukan ditambah atau dikurangi."""
    from services.supplier_item_service import segarkan_harga_terakhir
    ids = {i.get("product_id") for i in [*(po.get("items") or []), *((po.get("isi_berlaku") or {}).get("items") or [])]} - {None, ""}
    for sid in {po.get("supplier_id") or "", (po.get("isi_berlaku") or {}).get("supplier_id") or ""} - {""}:
        try:
            await segarkan_harga_terakhir(sid, ids)
        except Exception as exc:  # noqa: BLE001 — salinan untuk layar; harga PO berikutnya tetap dibaca dari PO-nya
            logger.warning("[po_susun] harga terakhir pemasok %s belum disegarkan: %s", sid, exc)
