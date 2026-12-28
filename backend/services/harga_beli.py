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
tidak bisa dihitung ke satuan itu juga kosong, dengan sebab dan jalan keluarnya di `masalah`.

Harga, diskon, dan dasar PPN-nya SATU PAKET dari satu sumber: tidak pernah dibaca sendiri-sendiri. `price_includes_ppn` selalu terisi (ya atau
tidak), dan harganya dihitung ke dasar yang diminta. Yang memakai hasil `cari` mengambilnya lewat `paket` (harga dan diskonnya), `bersih`
(sesudah diskon), atau `taksiran` (sesudah diskon, dasar PPN bawaan PT)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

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


def langkah(teks: str, harga: Optional[float] = None, per: str = "", ke: Optional[float] = None, ke_per: str = "") -> Dict[str, Any]:
    """Satu langkah jejak harga. Angkanya isian sendiri (`harga` per `per`, menjadi `ke_harga` per `ke_per`), tidak pernah ditulis di dalam
    `teks`: penyamaran membaca nama isian, bukan isi kalimat."""
    return {"teks": teks, **({"harga": round(float(harga), 2), "per": per} if harga is not None else {}),
            **({"ke_harga": round(float(ke), 2), "ke_per": ke_per or per} if ke is not None else {})}


async def ke_satuan(prod: Dict[str, Any], harga: float, per: str, satuan: str, explain: Optional[List[Dict[str, Any]]] = None, *,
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
        explain.append(langkah("Dihitung ke satuan yang dipesan", harga, per, harga * f, satuan))
    return round(harga * f, 2)


def tanpa_ppn(tax_mode: Any) -> bool:
    return str(tax_mode or "").strip().lower() == "non_ppn"


# ─── Dasar PPN dan diskon: ikut harganya ─────────────────────────────────────
def dasar_ppn(dok: Dict[str, Any]) -> Optional[bool]:
    """Harga di dokumen pembelian ini sudah termasuk PPN? Dokumen tanpa PPN tidak pernah, apa pun tandanya: tidak ada PPN di dalam harganya.
    Dokumen lama tanpa tanda dibaca dari cara pajaknya dihitung waktu itu; None = tidak diketahui, jadi ikut pengaturan PT."""
    if tanpa_ppn(dok.get("tax_mode")):
        return False
    if isinstance(dok.get("price_includes_ppn"), bool):
        return dok["price_includes_ppn"]
    return dok["ppn_mode"] == "included" if dok.get("ppn_mode") in ("included", "excluded") else None


async def aturan(entity_id: str = "", dok: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Yang menentukan arti sebuah harga di PT ini: `termasuk_ppn` = bawaan bila tidak disebut, `faktor` = 1 + tarif PPN efektif (1 bila bukan
    PKP), `diskon` = diskon barang dipakai atau tidak (`purchasing.allow_item_discount`). `dok` = PO yang sudah ada: tarif waktu PO itu dihitung."""
    from services import tax_config_service as tcs
    from services.config_service import get_effective_settings
    p = tcs.potret_dokumen(dok) or tcs.potret(await tcs.tax_settings(entity_id or ""))
    tarif = float(p["ppn_rate"] or 0) * (p["dpp_pembilang"] / p["dpp_penyebut"] if p["dpp_nilai_lain"] else 1.0) if p["is_pkp"] else 0.0
    beli = (await get_effective_settings(entity_id or None)).get("purchasing") or {}
    from config_registry import default_of
    return {"termasuk_ppn": p["ppn_mode"] == "included", "faktor": 1 + tarif / 100,
            "diskon": bool(beli.get("allow_item_discount", default_of("purchasing.allow_item_discount")))}


def _sebut_ppn(termasuk: bool) -> str:
    return "sudah termasuk PPN" if termasuk else "belum termasuk PPN"


def ubah_ppn(harga: float, dari: bool, ke: bool, faktor: float) -> float:
    """Harga yang sama nilainya di dasar PPN lain."""
    return harga if dari == ke or faktor <= 0 else round(harga / faktor if dari else harga * faktor, 2)


def pilih_dasar(tanda: Iterable[Optional[bool]], bawaan: bool) -> bool:
    """Satu dokumen punya satu dasar PPN: dasar semua harganya bila sama, selain itu bawaan PT (yang lain dihitung ke sana)."""
    ada = {t for t in tanda if isinstance(t, bool)}
    return ada.pop() if len(ada) == 1 else bawaan


def paket(src: Dict[str, Any]) -> Dict[str, Any]:
    """Harga dari `cari` beserta diskon dan dasar PPN-nya, siap disebar ke baris dokumen."""
    return {k: src[k] for k in ("price", "discount_percent", "price_includes_ppn")}


def bersih(src: Dict[str, Any]) -> float:
    """Harga sesudah diskonnya, di dasar PPN yang sama."""
    return round(float(src["price"]) * (1 - float(src["discount_percent"] or 0) / 100), 2)


def taksiran(src: Dict[str, Any]) -> float:
    """Yang dibandingkan dengan harga lain: sesudah diskon, di dasar PPN bawaan PT."""
    return ubah_ppn(bersih(src), src["price_includes_ppn"], src["ppn_bawaan"], src["ppn_faktor"])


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


async def harga_terakhir(prod: Dict[str, Any], supplier_id: str, entity_id: str, *, kecuali_po: str = "",
                         pos: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Harga di PO sah terakhir ke pemasok ini: {harga, per, diskon, termasuk_ppn, rujukan, po_id, tanggal}, per satuan PO-nya.
    PO yang batal, ditolak, atau belum pernah disetujui tidak dihitung (`hpp_perkiraan.baris_po_terakhir`). `diskon_pesanan` = potongan
    kepala PO itu, tidak ikut ke PO berikutnya. `ragu` = PO lama tarikan kontrak yang harganya persis harga jual barangnya (dulu kontrak terisi
    harga jual sendiri): bukan harga beli yang bisa dipakai."""
    from services.hpp_perkiraan import baris_po_terakhir
    if not (prod.get("id") and supplier_id):
        return None
    ketemu = await baris_po_terakhir(prod, entity_id, supplier_id=supplier_id, kecuali_po=kecuali_po, pos=pos)
    if not ketemu:
        return None
    po, it = ketemu
    from services.po_persetujuan import MENUNGGU, potret_berlaku
    isi = (po.get("isi_berlaku") or potret_berlaku(po) if po.get("status") == MENUNGGU else None) or po   # perubahan yang belum disetujui belum berlaku
    return {"harga": round(float(it.get("price", it.get("unit_price")) or 0), 2), "per": it.get("unit") or prod.get("base_unit") or "meter",
            "diskon": float(it.get("discount_percent") or 0), "termasuk_ppn": dasar_ppn({**po, **isi}), "diskon_pesanan": float(isi.get("order_discount_percent") or 0),
            "ragu": bool(it.get("blanket_id") or po.get("po_type") == "call_off") and not po.get("nilai_tanpa_ppn")
            and await sama_harga_jual(prod, float(it.get("price") or 0), str(it.get("unit") or "")), "rujukan": po.get("po_number") or "",
            "po_id": po.get("id") or "", "tanggal": str(po.get("created_at") or ""), "satuan_dasar": float(it.get("quantity_base") or 0),
            "jumlah": float(it.get("quantity") or 0)}


def _kosong(satuan: str) -> Dict[str, Any]:
    return {"price": 0.0, "unit": satuan, "source": "", "source_price": 0.0, "source_unit": "", "source_ref": "", "masalah": "", "explain": [],
            "contract_id": "", "contract_number": "", "blanket_id": "", "blanket_number": "", "blanket_unit": "", "blanket_remaining": 0.0,
            "supplier_item_id": "", "supplier_sku": "", "supplier_item_name": "", "supplier_uom": "", "supplier_conv_factor": 0,
            "expected_grade": "", "expected_grade_from": "", "discount_percent": 0.0, "price_includes_ppn": None, "source_includes_ppn": None, "ppn_bawaan": False, "ppn_faktor": 1.0,
            "payment_term_code": "", "tax_mode": "", "tax_note": "",
            "lead_time_days": 0, "moq": 0.0, "moq_unit": "", "below_moq": False}


async def muat(pasangan: Dict[str, str], entity_id: str = "") -> Dict[str, Any]:
    """Bahan `cari` untuk banyak barang sekaligus ({id barang: id pemasok}), dibaca dalam beberapa kueri saja. Aturannya tetap satu, di
    `cari`; ini hanya mengganti pembacaan satu per satu (Saran Beli)."""
    from services.hpp_perkiraan import SARING_PO, URUT_PO
    pids, sids = sorted(pasangan), sorted(set(pasangan.values()))
    pt: Dict[str, Any] = {"entity_id": {"$in": [entity_id, "", None]}} if entity_id else {}
    punya = {(s, p) for p, s in pasangan.items()}
    m: Dict[str, Any] = {"barang": {}, "kontrak": {}, "po": {}, "daftar": {}, "jatah": set(), "pemasok": {}}
    async for r in db.supplier_items.find({"supplier_id": {"$in": sids}, "product_id": {"$in": pids}, "status": "active", **pt}, {"_id": 0}).sort("updated_at", -1):
        m["barang"].setdefault((r["supplier_id"], r["product_id"]), r)
    async for r in db.supplier_contracts.find({"contract_type": "purchase", "partner_id": {"$in": sids}, "status": "active", **pt}, {"_id": 0}):
        m["kontrak"].setdefault(r["partner_id"], []).append(r)
    async for r in db.supplier_price_lists.find({"supplier_id": {"$in": sids}, "product_id": {"$in": pids}, "status": "active"}, {"_id": 0}):
        m["daftar"].setdefault((r["supplier_id"], r["product_id"]), []).append(r)
    async for r in db.purchase_orders.find({"po_type": "blanket", "status": "active", "supplier_id": {"$in": sids}, "contract_items.product_id": {"$in": pids}},
                                           {"_id": 0, "contract_items.product_id": 1}):
        m["jatah"] |= {i["product_id"] for i in r["contract_items"]}
    async for po in db.purchase_orders.find({**SARING_PO, "supplier_id": {"$in": sids}, "items.product_id": {"$in": pids}, **({"entity_id": entity_id} if entity_id else {})},
                                            {"_id": 0, "timeline": 0, "amendments": 0, "payments": 0}).sort(URUT_PO):
        for pid in {i.get("product_id") for i in po.get("items") or []}:
            if (po["supplier_id"], pid) in punya:
                m["po"].setdefault((po["supplier_id"], pid), []).append(po)
    m["aturan"] = await aturan(entity_id)
    m["pemasok"] = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": sids}}, {"_id": 0, "id": 1, "lead_time_days": 1, "status_pkp": 1})}
    return m


async def cari(*, supplier_id: str, product_id: str, qty: float = 0.0, unit: str = "", entity_id: str = "", prod: Optional[Dict[str, Any]] = None,
               perkiraan: float = 0.0, kecuali_po: str = "", engine: Optional[Dict[str, Any]] = None, bahan: Optional[Dict[str, Any]] = None,
               termasuk_ppn: Optional[bool] = None) -> Dict[str, Any]:
    """Harga beli satu barang per `unit` (kosong = satuan dasarnya) dan semua yang ikut dari kesepakatannya: nomor kontrak, kode
    pemasok, termin, lama kirim, paling sedikit pesan, dan apakah harganya sudah termasuk PPN. Hanya membaca. `bahan` = hasil `muat`.
    `termasuk_ppn` = dasar PPN dokumen yang memakainya (None = dasar sumbernya); harganya dihitung ke dasar itu."""
    prod = prod or await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    dasar = prod.get("base_unit") or "meter"
    satuan = (unit or "").strip() or dasar
    out = _kosong(satuan)
    explain: List[Dict[str, Any]] = out["explain"]
    at = bahan["aturan"] if bahan else await aturan(entity_id)
    out.update(price_includes_ppn=at["termasuk_ppn"] if termasuk_ppn is None else termasuk_ppn, ppn_bawaan=at["termasuk_ppn"], ppn_faktor=at["faktor"])
    if not supplier_id or not prod:
        return out
    asal_ppn: Optional[bool] = None   # dasar PPN sumber harganya; None = tidak disebut, jadi bawaan PT
    kunci = (supplier_id, prod["id"])
    barang = bahan["barang"].get(kunci) if bahan else await sis.resolve_for_product(supplier_id=supplier_id, product_id=prod["id"], entity_id=entity_id)
    if barang:
        out.update(supplier_item_id=barang["id"], supplier_sku=barang.get("supplier_sku", ""), supplier_item_name=barang.get("supplier_item_name", ""),
                   supplier_uom=barang.get("supplier_uom", ""), supplier_conv_factor=barang.get("conv_factor", 0),
                   lead_time_days=int(barang.get("lead_time_days") or 0), moq=float(parse_decimal(barang.get("moq") or 0)),
                   moq_unit=barang.get("supplier_uom") or dasar)
        if barang.get("expected_grade"):
            out.update(expected_grade=barang["expected_grade"], expected_grade_from="supplier_item")
        if barang.get("supplier_sku"):
            isi = f" (1 {barang['supplier_uom']} = {barang.get('conv_factor')} {barang.get('base_unit')})" if barang.get("supplier_uom") else ""
            explain.append(langkah(f"Barang supplier: {barang['supplier_sku']} — {barang.get('supplier_item_name') or '-'}{isi}"))

    async def pakai(sumber: str, harga: float, per: str, rujukan: str, kalimat: str) -> bool:
        """True = harga ini yang berlaku, juga bila tidak bisa dihitung ke satuannya: harga di bawahnya tidak menggantikan
        kesepakatan yang ada."""
        explain.append(langkah(kalimat, harga, per))
        out.update(source=sumber, source_price=round(harga, 2), source_unit=per, source_ref=rujukan)
        try:
            out["price"] = await ke_satuan(prod, harga, per, satuan, explain, barang_pemasok=barang, engine=engine)
        except uomr.UomRuleError:
            out["masalah"] = (f"{SUMBER[sumber][:1].upper()}{SUMBER[sumber][1:]}{' ' + rujukan if rujukan else ''} {rupiah(harga)} per {per}, sedangkan aturan 1 {per} = berapa {satuan} "
                              f"untuk {prod.get('sku') or 'barang ini'} belum ada. Lengkapi gramasi dan lebarnya di Produk & Varian, atau ketik "
                              f"harganya per {satuan}.")
            explain.append(langkah(f"Tidak bisa dihitung ke {satuan}: aturan satuannya belum ada"))
        return True

    # 1. kontrak harga
    kontrak = await cs.resolve_active(partner_id=supplier_id, contract_type="purchase", product_id=prod["id"], entity_id=entity_id,
                                      rows=bahan["kontrak"].get(supplier_id, []) if bahan else None)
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
        asal_ppn = dasar_ppn(kontrak)
        if tarif > 0 and (kontrak.get("currency") or "IDR") != "IDR":
            explain.append(langkah(f"Kontrak {nomor} memakai {kontrak['currency']}, belum bisa dipakai untuk PO rupiah."))
        elif tarif > 0 and per in BUKAN_PER_SATUAN:
            explain.append(langkah(f"Kontrak {nomor} bukan harga per satuan barang ({per}), jadi harganya tidak dipakai."))
        elif tarif > 0:
            await pakai("contract", tarif, per, nomor, f"Harga dari kontrak {nomor}")
    # 2. kontrak berjumlah
    from services.blanket_po_service import berjalan, harga_ragu
    ragu = ""
    jatah = await berjalan(supplier_id, prod["id"], entity_id) if not bahan or prod["id"] in bahan["jatah"] else None
    if jatah and not out["source"] and await harga_ragu(jatah[1], prod):   # kontrak lama yang terisi harga jual: dipastikan orangnya dulu
        ragu = (f"Harga di Kontrak Pembelian {jatah[0].get('po_number')} sama persis dengan harga jual {prod.get('sku') or 'barang ini'}, jadi belum dipakai. "
                "Pastikan dulu harga belinya di layar Kontrak Pembelian.")
        explain.append(langkah(ragu))
    elif jatah and not out["source"]:
        b, ci = jatah
        out.update(blanket_id=b["id"], blanket_number=b.get("po_number", ""), blanket_unit=ci["unit"], blanket_remaining=ci["remaining_qty"],
                   payment_term_code=str(b.get("payment_term_code") or "").upper())
        asal_ppn = dasar_ppn(b)
        if float(ci.get("contract_price") or 0) > 0:
            await pakai("blanket", float(ci["contract_price"]), ci["unit"], b.get("po_number", ""),
                        f"Harga dari Kontrak Pembelian {b.get('po_number')}, sisa {ci['remaining_qty']:g} {ci['unit']}")
    elif jatah:
        explain.append(langkah(f"Barang ini juga punya Kontrak Pembelian {jatah[0].get('po_number')} dengan sisa {jatah[1]['remaining_qty']:g} {jatah[1]['unit']}."))
    # 3. harga terakhir atau daftar harga, yang lebih baru
    if not out["source"]:
        from services.supplier_service import resolve_price
        akhir = await harga_terakhir(prod, supplier_id, entity_id, kecuali_po=kecuali_po, pos=bahan["po"].get(kunci, []) if bahan else None)
        if akhir and akhir["ragu"]:
            ragu = (f"Harga terakhir di {akhir['rujukan']} sama persis dengan harga jual {prod.get('sku') or 'barang ini'}, jadi tidak dipakai. "
                    f"Isi harga belinya per {satuan}.")
            explain.append(langkah(ragu))
            akhir = None
        entri = bahan["daftar"].get(kunci, []) if bahan else await db.supplier_price_lists.find(
            {"supplier_id": supplier_id, "product_id": prod["id"], "status": "active"}, {"_id": 0}).to_list(100)
        daftar = await resolve_price(supplier_id, prod["id"], qty, qty_unit=satuan, muat={
            "produk": prod, "entri": entri, "pemasok": bahan["pemasok"].get(supplier_id) if bahan else await db.suppliers.find_one(
                {"id": supplier_id}, {"_id": 0, "lead_time_days": 1}) if entri else None})
        daftar = daftar if daftar.get("found") and float(daftar.get("price") or 0) > 0 else None
        if daftar and not (akhir and _saat(akhir["tanggal"]) >= _saat(daftar["entered_at"])):
            out["lead_time_days"] = out["lead_time_days"] or int(daftar.get("lead_time_days") or 0)
            if float(daftar.get("min_qty") or 0) > 0:
                out.update(moq=float(daftar["min_qty"]), moq_unit=daftar["unit"])
            asal_ppn = dasar_ppn(daftar)
            await pakai("price_list", float(daftar["price"]), daftar["unit"], "", "Harga dari daftar harga pemasok")
        elif akhir:
            out["discount_percent"], asal_ppn = akhir["diskon"], akhir["termasuk_ppn"]
            await pakai("last_po", akhir["harga"], akhir["per"], akhir["rujukan"], f"Harga terakhir di {akhir['rujukan']}"
                        + (f", diskon {akhir['diskon']:g}%" if akhir["diskon"] else "")
                        + (f" (PO itu juga berdiskon pesanan {akhir['diskon_pesanan']:g}%, tidak ikut ke sini)" if akhir["diskon_pesanan"] else ""))
            if out["masalah"] and akhir["satuan_dasar"] > 0 and akhir["jumlah"] > 0:   # satuannya sudah tidak beraturan: perbandingan PO itu sendiri
                try:
                    out["price"] = await ke_satuan(prod, akhir["harga"] * akhir["jumlah"] / akhir["satuan_dasar"], dasar, satuan, engine=engine)
                    out["masalah"] = ""
                except uomr.UomRuleError:
                    pass
        elif any((e.get("currency") or "IDR") != "IDR" for e in entri):
            explain.append(langkah("Daftar harga pemasok ini bermata uang asing, belum bisa dipakai untuk PO rupiah."))
    # 4. catatan lama di Barang Pemasok
    if not out["source"] and barang and not barang.get("last_price_po_id") and float(parse_decimal(barang.get("last_price") or 0, 2)) > 0 and (barang.get("currency") or "IDR") == "IDR":
        harga, per = float(parse_decimal(barang["last_price"], 2)), barang.get("supplier_uom") or dasar
        out["discount_percent"] = float(barang.get("last_price_discount_percent") or 0)
        asal_ppn = dasar_ppn({"price_includes_ppn": barang.get("last_price_includes_ppn")})
        await pakai("supplier_item", harga, per, barang.get("supplier_sku", ""), "Harga terakhir barang supplier")
    # 5. perkiraan yang diketik orang
    if not out["source"] and perkiraan > 0:
        if await sama_harga_jual(prod, perkiraan, satuan):
            explain.append(langkah("Perkiraan di permintaan sama dengan harga jualnya, jadi tidak dipakai sebagai harga beli.", perkiraan, satuan))
        else:
            asal_ppn = None
            await pakai("pr_estimate", perkiraan, satuan, "", "Harga memakai perkiraan di permintaan")
    if not out["source"]:
        explain.append(langkah("Harga beli dari pemasok ini belum ada."))
        out["masalah"] = ragu
    from services.supplier_service import pajak_pemasok
    pajak = await pajak_pemasok(supplier_id, entity_id, pemasok=bahan["pemasok"].get(supplier_id) if bahan else None, kecuali_po=kecuali_po)
    out.update(tax_mode=pajak["tax_mode"], tax_note=pajak["note"])
    if tanpa_ppn(pajak["tax_mode"]):   # PO ke pemasok ini tanpa PPN, jadi harganya juga tidak memuat PPN
        termasuk_ppn = out["price_includes_ppn"] = False
        asal_ppn = False if pajak["tercatat"] or asal_ppn is None else asal_ppn
    if out["price"] > 0:   # satu paket: dasar PPN yang diminta dokumennya, dan diskon yang memang dipakai PT ini
        asal = at["termasuk_ppn"] if asal_ppn is None else asal_ppn
        minta = asal if termasuk_ppn is None else termasuk_ppn
        out.update(price_includes_ppn=minta, source_includes_ppn=asal)
        if minta != asal and at["faktor"] != 1:
            lama, out["price"] = out["price"], ubah_ppn(out["price"], asal, minta, at["faktor"])
            explain.append(langkah(f"Dihitung dari {_sebut_ppn(asal)} ke {_sebut_ppn(minta)}", lama, satuan, out["price"]))
        if out["discount_percent"] and not at["diskon"]:
            lama, out["price"], out["discount_percent"] = out["price"], bersih(out), 0.0
            explain.append(langkah("Diskon barang tidak dipakai di pembelian, jadi harganya ditulis sesudah diskon", lama, satuan, out["price"]))
    if out["moq"] > 0 and qty > 0 and await _jumlah_di(prod, qty, satuan, out["moq_unit"]) < out["moq"] - 0.001:
        out["below_moq"] = True
        explain.append(langkah(f"Jumlah {qty:g} {satuan} di bawah pesanan paling sedikit {out['moq']:g} {out['moq_unit']}. Pastikan dulu ke pemasoknya."))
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
