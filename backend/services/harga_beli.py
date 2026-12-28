"""PP-07 (A20) — SATU pencari harga beli untuk semua pintu pembelian.

Yang memakainya: penyusun baris PO (`po_susun`), isian form PO, perkiraan di permintaan pembelian, Saran Beli, kontrak berjumlah,
revisi PO, dan kartu Tanya KN. Tidak ada tempat lain yang memutuskan "berapa harga beli barang ini dari pemasok ini".

Urutannya:
1. kontrak harga pemasok yang berlaku (`contract_service.resolve_active`);
2. kontrak berjumlah (Kontrak Pembelian) yang masih berlaku dan masih bersisa;
3. yang paling baru di antara harga terakhir (PO yang sah, beserta diskonnya) dan daftar harga pemasok yang masih berlaku;
4. harga yang dulu diketik di Barang Pemasok, selama barangnya belum pernah di-PO;
5. perkiraan yang diketik orang di permintaannya.

Tidak ada satu pun yang ketemu = KOSONG. Harga jual dan harga pokok tidak pernah menjadi harga beli, dan harga bermata uang asing
belum bisa dipakai (PO, tagihan, dan pembayaran hanya mengenal rupiah). Harga selalu dikembalikan per satuan yang diminta; yang
tidak bisa dihitung ke satuan itu juga kosong, dengan sebab dan jalan keluarnya di `masalah`."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core_utils import parse_decimal, rupiah
from db import db
from services import contract_service as cs
from services import supplier_item_service as sis
from services import uom_rules_service as uomr

#: Kode sumber → sebutannya di layar.
SUMBER = {"contract": "kontrak harga", "blanket": "Kontrak Pembelian", "last_po": "harga terakhir", "price_list": "daftar harga pemasok",
          "supplier_item": "catatan lama di Barang Pemasok", "pr_estimate": "perkiraan di permintaan", "rfq": "penawaran yang dimenangkan",
          "manual": "diketik", "manual_override": "diketik, beda dari kontrak", "special_order_contract": "kontrak pemenang sample", "": "belum ada"}
#: Dasar kontrak yang bukan harga per satuan barang.
BUKAN_PER_SATUAN = ("lot", "lumpsum", "custom", "pick")


async def ke_satuan(prod: Dict[str, Any], harga: float, per: str, satuan: str, explain: Optional[List[str]] = None, *,
                    barang_pemasok: Optional[Dict[str, Any]] = None, engine: Optional[Dict[str, Any]] = None) -> float:
    """Harga per `per` → harga per `satuan`. Aturan satuan umum dulu; tidak ada → isi per satuan pemasok di Barang Pemasok
    (mis. 1 cone = 1,89 kg). Tetap tidak ada → `UomRuleError`."""
    per, satuan = uomr.normalize_unit(per), uomr.normalize_unit(satuan)
    if harga <= 0 or not per or not satuan or per == satuan:
        return harga
    try:
        f = float((await uomr.convert_with_trail(prod, 1, satuan, per, engine=engine))["factor"])
    except uomr.UomRuleError:
        isi, dasar = parse_decimal((barang_pemasok or {}).get("conv_factor") or 0, 6), uomr.normalize_unit(prod.get("base_unit") or "meter")
        if per != uomr.normalize_unit((barang_pemasok or {}).get("supplier_uom")) or isi in (0, 1):
            raise
        f = (float((await uomr.convert_with_trail(prod, 1, satuan, dasar, engine=engine))["factor"]) if satuan != dasar else 1.0) / isi
    if explain is not None:
        explain.append(f"Harga {rupiah(harga)}/{per} → {rupiah(harga * f)}/{satuan}")
    return round(harga * f, 2)


# ─── Dasar PPN dan diskon: ikut harganya ─────────────────────────────────────
def dasar_ppn(dok: Dict[str, Any]) -> Optional[bool]:
    """Harga di dokumen pembelian ini sudah termasuk PPN? Dokumen lama tanpa tanda dibaca dari cara pajaknya dihitung waktu itu; None = tidak
    diketahui, jadi ikut pengaturan PT."""
    if isinstance(dok.get("price_includes_ppn"), bool):
        return dok["price_includes_ppn"]
    return dok["ppn_mode"] == "included" if dok.get("ppn_mode") in ("included", "excluded") else None


async def _jumlah_di(prod: Dict[str, Any], qty: float, satuan: str, tujuan: str) -> float:
    """Jumlah dibandingkan dengan paling sedikit pesan di satuan yang sama; tanpa aturan satuan = angkanya apa adanya."""
    if not qty or not tujuan or uomr.normalize_unit(satuan) == uomr.normalize_unit(tujuan):
        return qty
    try:
        return float((await uomr.convert_with_trail(prod, qty, satuan, tujuan))["base_qty"])
    except uomr.UomRuleError:
        return qty


def _saat(x: Any) -> datetime:
    try:
        d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


async def harga_terakhir(prod: Dict[str, Any], supplier_id: str, entity_id: str, *, kecuali_po: str = "") -> Optional[Dict[str, Any]]:
    """Harga di PO sah terakhir ke pemasok ini: {harga, per, diskon, termasuk_ppn, rujukan, po_id, tanggal}, per satuan PO-nya.
    PO yang batal, ditolak, atau belum pernah disetujui tidak dihitung (`hpp_perkiraan.baris_po_terakhir`)."""
    from services.hpp_perkiraan import baris_po_terakhir
    if not (prod.get("id") and supplier_id):
        return None
    ketemu = await baris_po_terakhir(prod, entity_id, supplier_id=supplier_id, kecuali_po=kecuali_po)
    if not ketemu:
        return None
    po, it = ketemu
    return {"harga": round(float(it.get("price", it.get("unit_price")) or 0), 2), "per": it.get("unit") or prod.get("base_unit") or "meter",
            "diskon": float(it.get("discount_percent") or 0), "termasuk_ppn": po.get("price_includes_ppn"), "rujukan": po.get("po_number") or "",
            "po_id": po.get("id") or "", "tanggal": str(po.get("created_at") or ""), "satuan_dasar": float(it.get("quantity_base") or 0),
            "jumlah": float(it.get("quantity") or 0)}


def _kosong(satuan: str) -> Dict[str, Any]:
    return {"price": 0.0, "unit": satuan, "source": "", "source_price": 0.0, "source_unit": "", "source_ref": "", "masalah": "", "explain": [],
            "contract_id": "", "contract_number": "", "blanket_id": "", "blanket_number": "", "blanket_unit": "", "blanket_remaining": 0.0,
            "supplier_item_id": "", "supplier_sku": "", "supplier_item_name": "", "supplier_uom": "", "supplier_conv_factor": 0,
            "expected_grade": "", "expected_grade_from": "", "discount_percent": 0.0, "price_includes_ppn": None, "payment_term_code": "",
            "lead_time_days": 0, "moq": 0.0, "moq_unit": "", "below_moq": False}


async def cari(*, supplier_id: str, product_id: str, qty: float = 0.0, unit: str = "", entity_id: str = "", prod: Optional[Dict[str, Any]] = None,
               perkiraan: float = 0.0, kecuali_po: str = "", engine: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Harga beli satu barang per `unit` (kosong = satuan dasarnya) dan semua yang ikut dari kesepakatannya: nomor kontrak, kode
    pemasok, termin, lama kirim, paling sedikit pesan, dan apakah harganya sudah termasuk PPN. Hanya membaca."""
    prod = prod or await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    dasar = prod.get("base_unit") or "meter"
    satuan = (unit or "").strip() or dasar
    out = _kosong(satuan)
    explain: List[str] = out["explain"]
    if not supplier_id or not prod:
        return out
    barang = await sis.resolve_for_product(supplier_id=supplier_id, product_id=prod["id"], entity_id=entity_id)
    if barang:
        out.update(supplier_item_id=barang["id"], supplier_sku=barang.get("supplier_sku", ""), supplier_item_name=barang.get("supplier_item_name", ""),
                   supplier_uom=barang.get("supplier_uom", ""), supplier_conv_factor=barang.get("conv_factor", 0),
                   lead_time_days=int(barang.get("lead_time_days") or 0), moq=float(parse_decimal(barang.get("moq") or 0)),
                   moq_unit=barang.get("supplier_uom") or dasar)
        if barang.get("expected_grade"):
            out.update(expected_grade=barang["expected_grade"], expected_grade_from="supplier_item")
        if barang.get("supplier_sku"):
            isi = f" (1 {barang['supplier_uom']} = {barang.get('conv_factor')} {barang.get('base_unit')})" if barang.get("supplier_uom") else ""
            explain.append(f"Barang supplier: {barang['supplier_sku']} — {barang.get('supplier_item_name') or '-'}{isi}")

    async def pakai(sumber: str, harga: float, per: str, rujukan: str, kalimat: str) -> bool:
        """True = harga ini yang berlaku, juga bila tidak bisa dihitung ke satuannya: harga di bawahnya tidak menggantikan
        kesepakatan yang ada."""
        explain.append(kalimat)
        out.update(source=sumber, source_price=round(harga, 2), source_unit=per, source_ref=rujukan)
        try:
            out["price"] = await ke_satuan(prod, harga, per, satuan, explain, barang_pemasok=barang, engine=engine)
        except uomr.UomRuleError:
            out["masalah"] = (f"{SUMBER[sumber][:1].upper()}{SUMBER[sumber][1:]}{' ' + rujukan if rujukan else ''} {rupiah(harga)} per {per}, sedangkan aturan 1 {per} = berapa {satuan} "
                              f"untuk {prod.get('sku') or 'barang ini'} belum ada. Lengkapi gramasi dan lebarnya di Produk & Varian, atau ketik "
                              f"harganya per {satuan}.")
            explain.append(out["masalah"])
        return True

    # 1. kontrak harga
    kontrak = await cs.resolve_active(partner_id=supplier_id, contract_type="purchase", product_id=prod["id"], entity_id=entity_id)
    if kontrak:
        nomor = kontrak.get("contract_number", "")
        tarif, per = float(parse_decimal(kontrak.get("tariff_rate"), 2)), str(kontrak.get("tariff_basis") or dasar).strip().lower()
        per = cs.BASIS_UNIT_MAP.get(per, per)
        out.update(contract_id=kontrak["id"], contract_number=nomor, payment_term_code=str(kontrak.get("payment_term_code") or "").upper(),
                   lead_time_days=int(kontrak.get("lead_time_days") or 0) or out["lead_time_days"])
        if kontrak.get("expected_grade"):
            out.update(expected_grade=kontrak["expected_grade"], expected_grade_from="supplier_contract")
        if float(parse_decimal(kontrak.get("moq") or 0)) > 0:
            out.update(moq=float(parse_decimal(kontrak["moq"])), moq_unit=per if per not in BUKAN_PER_SATUAN else dasar)
        if tarif > 0 and (kontrak.get("currency") or "IDR") != "IDR":
            explain.append(f"Kontrak {nomor} memakai {kontrak['currency']}, belum bisa dipakai untuk PO rupiah.")
        elif tarif > 0 and per in BUKAN_PER_SATUAN:
            explain.append(f"Kontrak {nomor} bukan harga per satuan barang ({per}), jadi harganya tidak dipakai.")
        elif tarif > 0:
            await pakai("contract", tarif, per, nomor, f"Harga dari kontrak {nomor}: {rupiah(tarif)} / {per}")
    # 2. kontrak berjumlah
    from services.blanket_po_service import berjalan
    jatah = await berjalan(supplier_id, prod["id"], entity_id)
    if jatah and not out["source"]:
        b, ci = jatah
        out.update(blanket_id=b["id"], blanket_number=b.get("po_number", ""), blanket_unit=ci["unit"], blanket_remaining=ci["remaining_qty"],
                   price_includes_ppn=b.get("price_includes_ppn"), payment_term_code=str(b.get("payment_term_code") or "").upper())
        if float(ci.get("contract_price") or 0) > 0:
            await pakai("blanket", float(ci["contract_price"]), ci["unit"], b.get("po_number", ""),
                        f"Harga dari Kontrak Pembelian {b.get('po_number')}: {rupiah(ci['contract_price'])} / {ci['unit']}, sisa {ci['remaining_qty']:g} {ci['unit']}")
    elif jatah:
        explain.append(f"Barang ini juga punya Kontrak Pembelian {jatah[0].get('po_number')} dengan sisa {jatah[1]['remaining_qty']:g} {jatah[1]['unit']}.")
    # 3. harga terakhir atau daftar harga, yang lebih baru
    if not out["source"]:
        from services.supplier_service import resolve_price
        akhir = await harga_terakhir(prod, supplier_id, entity_id, kecuali_po=kecuali_po)
        daftar = await resolve_price(supplier_id, prod["id"], qty, qty_unit=satuan)
        daftar = daftar if daftar.get("found") and float(daftar.get("price") or 0) > 0 else None
        if daftar and not (akhir and _saat(akhir["tanggal"]) >= _saat(daftar["entered_at"])):
            out["lead_time_days"] = out["lead_time_days"] or int(daftar.get("lead_time_days") or 0)
            if float(daftar.get("min_qty") or 0) > 0:
                out.update(moq=float(daftar["min_qty"]), moq_unit=daftar["unit"])
            await pakai("price_list", float(daftar["price"]), daftar["unit"], "", f"Harga dari daftar harga pemasok: {rupiah(daftar['price'])} / {daftar['unit']}")
        elif akhir:
            out.update(discount_percent=akhir["diskon"], price_includes_ppn=akhir["termasuk_ppn"])
            await pakai("last_po", akhir["harga"], akhir["per"], akhir["rujukan"], f"Harga terakhir di {akhir['rujukan']}: {rupiah(akhir['harga'])} / {akhir['per']}"
                        + (f", diskon {akhir['diskon']:g}%" if akhir["diskon"] else ""))
            if out["masalah"] and akhir["satuan_dasar"] > 0 and akhir["jumlah"] > 0:   # satuannya sudah tidak beraturan: perbandingan PO itu sendiri
                try:
                    out["price"] = await ke_satuan(prod, akhir["harga"] * akhir["jumlah"] / akhir["satuan_dasar"], dasar, satuan, engine=engine)
                    out["masalah"] = ""
                except uomr.UomRuleError:
                    pass
        elif daftar is None and await db.supplier_price_lists.find_one({"supplier_id": supplier_id, "product_id": prod["id"], "status": "active",
                                                                       "currency": {"$nin": ["IDR", "", None]}}, {"_id": 1}):
            explain.append("Daftar harga pemasok ini bermata uang asing, belum bisa dipakai untuk PO rupiah.")
    # 4. catatan lama di Barang Pemasok
    if not out["source"] and barang and float(parse_decimal(barang.get("last_price") or 0, 2)) > 0 and (barang.get("currency") or "IDR") == "IDR":
        harga, per = float(parse_decimal(barang["last_price"], 2)), barang.get("supplier_uom") or dasar
        await pakai("supplier_item", harga, per, barang.get("supplier_sku", ""), f"Harga terakhir barang supplier: {rupiah(harga)} / {per}")
    # 5. perkiraan yang diketik orang
    if not out["source"] and perkiraan > 0:
        if await sama_harga_jual(prod, perkiraan, satuan):
            explain.append(f"Perkiraan di permintaan ({rupiah(perkiraan)}) sama dengan harga jualnya, jadi tidak dipakai sebagai harga beli.")
        else:
            await pakai("pr_estimate", perkiraan, satuan, "", f"Harga memakai perkiraan di permintaan: {rupiah(perkiraan)}")
    if not out["source"]:
        explain.append("Harga beli dari pemasok ini belum ada.")
    if out["moq"] > 0 and qty > 0 and await _jumlah_di(prod, qty, satuan, out["moq_unit"]) < out["moq"] - 0.001:
        out["below_moq"] = True
        explain.append(f"Jumlah {qty:g} {satuan} di bawah pesanan paling sedikit {out['moq']:g} {out['moq_unit']}. Pastikan dulu ke pemasoknya.")
    return out


async def sama_harga_jual(prod: Dict[str, Any], harga: float, satuan: str) -> bool:
    """Permintaan lama terisi harga jual tanpa keterangan: angka yang persis sama dengan harga jual tidak dianggap harga beli."""
    jual = float(prod.get("price") or 0)
    if jual <= 0 or harga <= 0:
        return False
    try:
        return abs(await ke_satuan(prod, jual, prod.get("base_unit") or "meter", satuan) - harga) <= max(0.02, harga * 0.0005)
    except uomr.UomRuleError:
        return False


def pesan_belum_ada(src: Dict[str, Any], prod: Dict[str, Any], pemasok: str = "") -> str:
    """Kalimat penolakan untuk baris yang harganya kosong."""
    if src.get("masalah"):
        return src["masalah"]
    return (f"Harga beli {prod.get('sku') or prod.get('name') or 'barang ini'}{' dari ' + pemasok if pemasok else ''} belum ada. Isi harganya per "
            f"{src.get('unit') or prod.get('base_unit') or 'satuan'}, atau catat dulu kontraknya.")
