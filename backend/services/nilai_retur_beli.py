"""PP-12 — nilai retur ke pemasok, satu pintu (`hargai`) untuk retur manual, retur dari QC, dan retur terusan dari retur jual.

Barang yang SUDAH ditagih dinilai dengan harga bersih di tagihannya (sesudah diskon, PPN sesuai fakturnya), dikurangi yang sudah diretur; jadi
nota debit tidak pernah melebihi yang ditagih untuk barang yang sama. Yang BELUM ditagih dinilai dengan harga bersih PO-nya: tidak menjadi
nota debit, hanya menghapus Barang Belum Ditagih (`nilai_belum_ditagih`). Harga yang diketik orang boleh menurunkan nota debitnya, tidak menaikkan.
Ongkos masuk (ongkos kirim, bea) menambah nilai buku rollnya, bukan yang dibayar ke pemasok: tidak ikut ditagihkan, dan selisihnya dibukukan
sebagai selisih nilai buku retur (`gl_service.purchase_return_book_lines`).

Barang yang tidak ada di PO-nya, dan retur tanpa PO, memakai `sumber_harga` (PP-07: `purchase_return_service.harga_retur`). Tidak ada
sumbernya = kosong dan menunggu diisi (`retur_tanpa_harga`), bukan nol; yang ada di PO dengan harga 0 atau didiskon habis memang gratis.

Yang mengurangi sisa tagihannya hanya retur lain yang SUDAH DIBUKUKAN (`purchase_return_doc_state.DIBUKUKAN`), dan hanya tagihan yang sudah
menjadi hutang yang dihitung. Retur draf, yang menunggu, yang ditolak pemasok, dan yang dibatalkan tidak memakan apa pun: hasilnya selalu "bila
dibukukan sekarang". Angka yang dibukukan dihitung lagi di bawah kunci PO-nya, sesudah barangnya keluar (`purchase_return_service._bukukan`)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core_utils import now_iso
from db import db
from services import retur_tanpa_harga as _harga
from services.isi_tagihan import bagi_per_po, baris_po, sen, tagihan_dibukukan
from services.purchase_return_doc_state import DIBUKUKAN

#: Dua kali pembulatan dua desimal (satuan PO → satuan dasar → satuan retur) bukan barang yang berbeda.
EPS_QTY = 0.02
_KOLOM_BARIS = ("qty_belum_ditagih", "nilai_belum_ditagih", "produk_po")


#: Kolom nilai dokumen retur, hasil `hargai`.
_KOLOM_NILAI = ("items", "total_amount", "ppn_rate", "ppn_amount", "grand_total", "harga_belum_diisi", "barang_termasuk_ppn", "nilai_belum_ditagih", "belum_ditagih", "tagihan_dasar", "harga_riwayat")


class AngkaBerubah(ValueError):
    """Nilai returnya bukan lagi yang dilihat orangnya. Rutenya menjawab 409 `angka_berubah`, jadi layarnya memuat nilai barunya."""


def _qty_dasar(it: Dict[str, Any]) -> float:
    return float(it.get("qty_base") or it.get("quantity") or 0)


def _nilai_baris(r: Dict[str, Any]) -> float:
    return float(r.get("line_total", r.get("subtotal", 0)) or 0)


def _di_po(po: Dict[str, Any], pid: str) -> bool:
    return any(x.get("product_id") == pid for x in po.get("items") or [])


async def _produk_po(po: Dict[str, Any], pid: str) -> str:
    """Barang di PO yang datang sebagai barang ini (`retur_tanpa_harga.barang_di_po`); yang tidak ada di PO = dirinya."""
    return await _harga.barang_di_po(po, pid) or pid


async def _ke_dasar(po: Dict[str, Any], prod: Dict[str, Any], jumlah: float) -> float:
    """Jumlah dalam satuan PO → satuan dasar barang, menurut jejak PO itu sendiri bila ada; PO lama tanpa jejak memakai patokan yang sama
    dengan penerimaannya (`uom_service.berpatokan`)."""
    from services.roll_service import to_base_qty
    from services.uom_service import berpatokan
    it = next((x for x in po.get("items") or [] if x.get("product_id") == prod.get("id")), {})
    it = await berpatokan(it, prod, po.get("id") or "") if it else it
    q, qb = float(it.get("quantity") or 0), float(it.get("quantity_base") or 0)
    return jumlah * qb / q if q > 0 and qb > 0 else float(await to_base_qty(prod, jumlah, it.get("unit") or prod.get("base_unit") or ""))


async def harga_po(po: Dict[str, Any], prod: Dict[str, Any], *, tanpa_ppn: bool = False) -> float:
    """Harga bersih PO per satuan dasar, tanpa dibulatkan: sama dengan nilai saat barangnya diterima. `tanpa_ppn`: PO lama yang barangnya
    diterima beserta PPN-nya (`po_pricing.barang_termasuk_ppn`) disebut tanpa PPN."""
    from services.po_pricing import po_line_net_unit_price
    per_po = po_line_net_unit_price({**po, "nilai_tanpa_ppn": True} if tanpa_ppn else po, product_id=prod.get("id") or "")
    isi = await _ke_dasar(po, prod, 1.0) if per_po > 0 else 0.0
    return per_po / isi if isi > 0 else 0.0


async def harga_khusus(po: Dict[str, Any], prod: Dict[str, Any], harga: float) -> bool:
    """Harga per satuan dasar yang dikirim memang harga lain, bukan harga PO-nya yang ikut terisi (sebelum diskon)."""
    it = next((x for x in po.get("items") or [] if x.get("product_id") == prod.get("id")), {})
    return abs(harga - float(it.get("price") or 0) / (await _ke_dasar(po, prod, 1.0) or 1.0)) > 0.011


async def sumber_harga(prod: Dict[str, Any], *, po: Optional[Dict[str, Any]], supplier_id: str, entity_id: str,
                       rolls: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Harga per satuan dasar, tanpa PPN, untuk barang yang tidak ada di PO-nya atau diretur tanpa PO: {price, source, ref}. {} = harganya ada di
    PO-nya (0 = gratis), jadi tidak perlu sumber lain."""
    from services.purchase_return_service import harga_retur
    if po and await _harga.barang_di_po(po, prod.get("id") or ""):
        return {}
    return await harga_retur(prod, supplier_id=supplier_id, entity_id=entity_id, rolls=rolls)


async def _harga_belum_ditagih(po: Dict[str, Any], prod: Dict[str, Any], it: Dict[str, Any], per: float, bersih: float) -> float:
    """Nilai per satuan dasar barang yang belum ditagih = nilai saat diterima. SATU tempat sumber harga selain tagihan: PO-nya; barang yang
    tidak ada di PO memakai yang sudah dicari atau diisi untuk barisnya. `bersih` = bagian harga PO-nya yang bukan PPN."""
    if _di_po(po, prod["id"]):
        return await harga_po(po, prod)
    return float(it.get("price") or 0) * per / bersih


async def _ditagih(po: Dict[str, Any], produk: Dict[str, Dict[str, Any]], kecuali: str) -> Optional[Dict[str, Dict[str, Any]]]:
    """{barang: {nomor tagihannya, qty, neto, ppn, sisa_qty, sisa_neto, sisa_ppn}} dalam satuan dasar dan sen, dari tagihan yang sudah menjadi hutang dikurangi
    retur lain yang sudah dibukukan. None = ada tagihan lama tanpa rincian barang, jadi tidak bisa dibagi per barang."""
    out: Dict[str, Dict[str, float]] = {}
    async for b in db.vendor_bills.find(tagihan_dibukukan([po["id"]]), {"_id": 0}):
        rows, bagian = baris_po(b, po["id"]), bagi_per_po(b)[po["id"]]
        semua = sum(_nilai_baris(r) for r in rows)
        if semua <= 0 and (not rows or bagian["grand_total"] > 0):
            return None
        for r in rows:
            pid, porsi = r.get("product_id"), _nilai_baris(r) / semua if semua else 0.0
            x = out.setdefault(pid, {"qty": 0.0, "neto": 0.0, "ppn": 0.0, "nomor": set()})
            x["nomor"].add(b.get("bill_number") or "")
            x["qty"] += await _ke_dasar(po, produk.get(pid) or {"id": pid}, float(r.get("billed_qty", r.get("quantity", 0)) or 0))
            x["neto"] += sen(bagian["neto"]) * porsi
            x["ppn"] += sen(bagian["ppn_amount"]) * porsi
    for x in out.values():
        x.update(sisa_qty=x["qty"], sisa_neto=x["neto"], sisa_ppn=x["ppn"])
    lain = [r async for r in db.purchase_returns.find({**DIBUKUKAN, "po_id": po["id"], "id": {"$ne": kecuali}, "belum_ditagih": {"$ne": True},
                                                       "remedy.choice": {"$ne": "replace"}}, {"_id": 0})]
    from services.vendor_bill_service import retur_sebelum_ditagih
    sebelum = await retur_sebelum_ditagih(lain)   # terjadi sebelum barangnya ditagih: tidak memotong tagihan
    for r in (x for x in lain if x["id"] not in sebelum):
        total = sen(r.get("total_amount"))
        for it in r.get("items") or []:
            if x := out.get(it.get("produk_po") or it.get("product_id")):
                nilai = sen(it.get("subtotal"))
                x["sisa_qty"] -= _qty_dasar(it) - float(it.get("qty_belum_ditagih") or 0)
                x["sisa_neto"] -= nilai
                x["sisa_ppn"] -= sen(r.get("ppn_amount")) * nilai / total if total > 0 else 0
    return out


def _ambil(x: Dict[str, Any], qty: float) -> tuple:
    """(jumlah, nilai tanpa PPN, PPN) yang bisa dipotong dari tagihannya untuk `qty`, sebesar harga di tagihannya; sisanya di `x` ikut berkurang.
    Yang menghabiskan barangnya mengambil sisa pembulatannya juga, jadi retur yang dicicil jumlahnya tepat sebesar tagihannya."""
    q = min(qty, max(x.get("sisa_qty", 0.0), 0.0))
    if q <= EPS_QTY:
        return 0.0, 0.0, 0.0
    q = qty if qty - q <= EPS_QTY else q
    habis = q >= x["sisa_qty"] - EPS_QTY

    def bagian(k: str) -> float:
        wajar, sisa = x[k] * q / x["qty"], x[f"sisa_{k}"]
        return max(sisa if habis and abs(sisa - wajar) <= x[k] * EPS_QTY / x["qty"] + 100 else min(wajar, sisa), 0.0)
    v, p = bagian("neto"), bagian("ppn")
    x.update(sisa_qty=x["sisa_qty"] - q, sisa_neto=x["sisa_neto"] - v, sisa_ppn=x["sisa_ppn"] - p)
    return q, v, p


async def hargai(items: List[Dict[str, Any]], po: Optional[Dict[str, Any]], *, kecuali: str = "", ganti_barang: bool = False) -> Dict[str, Any]:
    """→ kolom nilai dokumen retur: `items`, `total_amount`, `ppn_rate`, `ppn_amount`, `grand_total`, `harga_belum_diisi`, `barang_termasuk_ppn`, dan
    untuk retur ber-PO `nilai_belum_ditagih`, `belum_ditagih`, `tagihan_dasar`. `items` = baris retur, `price`-nya dari `sumber_harga` bila
    barangnya tidak ada di PO; `harga_ketik` di barisnya = harga yang diketik orang. `ganti_barang`: pemasok mengirim gantinya, jadi
    tagihannya tidak berkurang dan yang dihapus penerimaannya, sebesar harga PO."""
    from services import po_pricing
    from services.muat_data import produk_untuk
    from services.po_persetujuan import po_berlaku
    from services.purchase_return_service import po_ppn_rate
    if not po:   # tanpa PO: tidak ada tagihan yang bisa dirujuk dan tidak ada PPN masukan yang dibalik
        return {**_harga.hitung(items, 0, tanpa_po=True), "items": items, "ppn_rate": 0.0, "barang_termasuk_ppn": False}
    po = po_berlaku(po)   # PP-11 — harga yang sudah disetujui, sama dengan nilai saat barangnya diterima
    produk = await produk_untuk([x.get("product_id") for x in [*items, *(po.get("items") or [])]])
    ditagih = {} if ganti_barang else await _ditagih(po, produk, kecuali)
    # PO lama yang harganya sudah termasuk PPN: barangnya diterima beserta PPN-nya. Notanya menyebut PPN-nya sendiri, Barang Belum Ditagihnya
    # dihapus sebesar penerimaannya (`gl_service.nilai_barang_retur`).
    lama, tarif_po = po_pricing.barang_termasuk_ppn(po), po_ppn_rate(po)
    bersih = po_pricing.tanpa_ppn(po) if lama else 1.0
    baris, nota, ppn, belum, belum_neto = [], 0, 0.0, 0, 0
    for asal in items:
        it = {k: v for k, v in asal.items() if k not in _KOLOM_BARIS}
        pid = await _produk_po(po, it.get("product_id") or "")
        if pid != it.get("product_id"):
            it["produk_po"] = pid
        prod, qty, tertulis = {**(produk.get(it.get("product_id")) or {}), "id": pid}, _qty_dasar(it), float(it.get("quantity") or 0)
        tagihan = (ditagih or {}).get(pid) or {}
        q1, v1, p1 = _ambil(tagihan, qty)
        q2 = qty - q1
        per = tertulis / qty if qty else 0.0
        harga = await _harga_belum_ditagih(po, prod, asal, per, bersih)
        v2 = harga * q2 * 100
        asal_harga = {"price_source": "tagihan", "price_ref": ", ".join(sorted(tagihan["nomor"]))} if q1 else \
            {"price_source": "po" if harga > 0 else _harga.GRATIS, "price_ref": po.get("po_number") or ""} if _di_po(po, pid) else {}
        if it.get("harga_ketik") and v1 > 0:   # pemasok menyetujui potongan yang lebih rendah; yang belum ditagih tetap sebesar penerimaannya
            skala = min(1.0, float(it["harga_ketik"]) * q1 * per * 100 / v1)
            v1, p1 = v1 * skala, p1 * skala
            if skala < 1:
                asal_harga = {"price_source": "manual", "price_ref": ""}
        it.update(asal_harga, harga_belum_diisi=q2 > EPS_QTY and harga <= 0 and not _di_po(po, pid))   # belum diketahui, bukan gratis
        n2 = v2 * bersih
        if ditagih and q2 > EPS_QTY and not _di_po(po, pid):   # bukan barang PO ini, jadi tidak pernah masuk Barang Belum Ditagihnya: dipotong
            q1, v1, p1, q2, v2, n2 = q2, n2, v2 - n2 if lama else n2 * tarif_po / 100, 0.0, 0.0, 0.0   # dari hutang, seperti retur tanpa PO
        v1, v2, n2 = round(v1), round(v2), round(n2)
        nota, ppn, belum, belum_neto = nota + v1, ppn + p1, belum + v2, belum_neto + n2
        baris.append((it, q1, v1, q2, v2, n2, per))
    belum_ditagih = not any(q1 for _, q1, *_ in baris)
    out = []
    for it, q1, v1, q2, v2, n2, per in baris:
        q, v = (q2, n2) if belum_ditagih else (q1, v1)
        it.update(subtotal=v / 100, price=round(v / 100 / (q * per), 2) if q * per else 0.0)
        if it["harga_belum_diisi"]:
            it["price"] = 0.0
        if not belum_ditagih and q2 > EPS_QTY:   # sebagian barangnya belum ditagih: bagian itu tidak ikut nota debit
            it.update(qty_belum_ditagih=round(q2, 4), nilai_belum_ditagih=v2 / 100)
        out.append(it)
    if belum_ditagih:
        nota, belum, ppn = belum_neto, 0, belum - belum_neto if lama else belum_neto * tarif_po / 100
    ppn = round(ppn)
    tarif = ppn / nota * 100 if nota else 0.0
    return {"items": out, "total_amount": nota / 100, "ppn_rate": tarif_po if abs(tarif - tarif_po) < 0.01 or not nota else round(tarif, 4), "ppn_amount": ppn / 100,
            "grand_total": (nota + ppn) / 100, "barang_termasuk_ppn": lama, "nilai_belum_ditagih": belum / 100,
            "belum_ditagih": belum_ditagih and ditagih is not None and not ganti_barang,
            "tagihan_dasar": sorted(await db.vendor_bills.distinct("id", tagihan_dibukukan([po["id"]]))), **_harga.kosongkan(out)}


async def harga_satuan(prod: Dict[str, Any], *, po: Optional[Dict[str, Any]], supplier_id: str, entity_id: str,
                       rolls: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Harga per satuan dasar yang akan dipakai bila returnya disimpan sekarang, untuk ditampilkan di formnya: {price, source, ref}."""
    asal = await sumber_harga(prod, po=po, supplier_id=supplier_id, entity_id=entity_id, rolls=rolls)
    if not po:
        return asal
    panjang = sum(float(r.get("length_remaining") or 0) for r in rolls or [])
    [it] = (await hargai([{"product_id": prod["id"], "quantity": panjang or 1.0, "price": asal.get("price"), "price_source": asal.get("source"),
                           "price_ref": asal.get("ref")}], po))["items"]
    return {"price": it["price"] or 0.0, "source": it["price_source"] or "", "ref": it.get("price_ref") or ""}


async def segarkan(ret: Dict[str, Any], *, ganti_barang: bool = False) -> Dict[str, Any]:
    """Nilai retur yang belum dibukukan menurut keadaan sekarang: tagihannya bisa lahir atau batal, dan barangnya bisa sudah diretur lewat
    dokumen lain sejak returnya dibuat. Dipakai saat dibuka dan sesaat sebelum dibukukan. {} = tidak berubah, atau sudah dibukukan. Retur dari
    sebelum aturan ini: harga di barisnya diperlakukan seperti yang diketik, jadi hanya bisa turun."""
    if not ret.get("po_id") or ret.get("ap_basis") or ret.get("status") in ("rejected", "cancelled"):
        return {}
    po = await db.purchase_orders.find_one({"id": ret["po_id"]}, {"_id": 0})
    if not po:
        return {}
    items = ret.get("items") or []
    if "tagihan_dasar" not in ret:
        items = [{**it, "harga_ketik": float(it.get("price") or 0)} for it in items]
    baru = await hargai(items, po, kecuali=ret["id"], ganti_barang=ganti_barang)
    if all(ret.get(k) == v for k, v in baru.items()):
        return {}
    if dari_tagihan := await _riwayat_tagihan(ret, baru):
        baru["harga_riwayat"] = [*(ret.get("harga_riwayat") or []), *dari_tagihan]
    return baru


async def _riwayat_tagihan(ret: Dict[str, Any], baru: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Harga baris yang berubah karena tagihannya tercatat sesudah returnya dibuat: ikut `harga_riwayat` (PP-07), jadi yang mencatat tagihan itu
    dihitung ikut menentukan nilai returnya, sama dengan yang mengisi harganya."""
    lama = ret.get("items") or []
    ubah = [(i, it, (it.get("price_ref") or "").split(", ")) for i, it in enumerate(baru["items"]) if it.get("price_source") == "tagihan" and i < len(lama)
            and abs(float(lama[i].get("price") or 0) - float(it.get("price") or 0)) > 0.005]
    nomor = sorted({n for *_, ref in ubah for n in ref})
    return [{"by": b.get("created_by") or "", "by_id": b.get("created_by_id") or "", "at": b.get("posted_at") or b.get("created_at") or "", "tagihan": b["bill_number"],
             "prices": [{"line": i, "price": it["price"]} for i, it, ref in ubah if b["bill_number"] in ref]}
            async for b in db.vendor_bills.find({"id": {"$in": baru["tagihan_dasar"]}, "bill_number": {"$in": nomor}},
                                                {"_id": 0, "bill_number": 1, "created_by": 1, "created_by_id": 1, "created_at": 1, "posted_at": 1})] if nomor else []


async def terkini(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Retur seperti akan dibukukan bila disetujui sekarang (A18): yang dilihat penyetujunya sama dengan yang ditulis. Tidak menulis apa pun."""
    ganti = ret.get("source") == "qc_reject" and (ret.get("remedy") or {}).get("choice") == "replace"
    return {**ret, **await segarkan(ret, ganti_barang=ganti)}


async def pastikan_dilihat(ret: Dict[str, Any], kini: Dict[str, Any], dilihat: Any) -> None:
    """Yang dibukukan = yang dilihat penyetujunya. Tagihan atau retur lain atas PO-nya tercatat sesudah itu, atau harganya diganti orang lain →
    nilai barunya ditulis di returnya dan persetujuannya ditolak: dilihat dulu, baru disetujui lagi. `dilihat` None = belum ada nilainya."""
    if abs(float(kini.get("grand_total") or 0) - float(dilihat or 0)) <= 0.005:
        return
    await db.purchase_returns.update_one({"id": ret["id"], "status": ret["status"], "updated_at": ret.get("updated_at")},
                                         {"$set": {**{k: kini[k] for k in _KOLOM_NILAI if k in kini}, "updated_at": now_iso()}})
    lagi = "catat lagi bahwa pemasok menerimanya" if ret["status"] == "approved" else "setujui lagi"
    raise AngkaBerubah(f"Nilai retur {ret.get('number', '')} berubah sejak dibuka: ada tagihan, retur lain, atau harga yang baru tercatat. Periksa nilainya, lalu {lagi}.")
