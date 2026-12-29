"""PP-15 — SATU pemeriksa "ini sudah pernah dicatat?" untuk yang tidak bisa dikenali dari nomornya: faktur tanpa nomor, tagihan bulanan yang
drafnya lahir dari templat, ongkir yang sudah punya catatan perjalanan, aset, dan surat jalan pemasok.

Nomor faktur yang sama tetap DITOLAK (`isi_tagihan.tolak_nomor_ganda`). Yang di sini hanya MUNGKIN sama, jadi orangnya ditanya: server menjawab
409 `MUNGKIN_KEMBAR` beserta catatan yang mirip, layar mana pun menanyakan "Tetap catat?" (`frontend/src/services/tanyaKembar.js`), lalu
permintaan yang sama dikirim lagi dengan kepala `X-Tetap-Catat`. Kepala itu dibaca sekali per permintaan (`TetapCatatMiddleware`), jadi pintu
baru tidak perlu isian tambahan."""
from __future__ import annotations

from contextvars import ContextVar
from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterable, List

from fastapi import HTTPException

from core_utils import rupiah
from db import db
from services.isi_tagihan import kunci_nama, kunci_nomor, sen

KODE, KODE_BAYAR = "MUNGKIN_KEMBAR", "MUNGKIN_PEMBAYARAN"
#: Pertanyaan, bukan jawaban akhir: kunci kirim yang sama boleh dikirim lagi sesudah orangnya menjawab (`idempotency`).
PERTANYAAN = (KODE, KODE_BAYAR)
K_HARI = "tagihan_biaya.kembar_hari"
#: Tempat uang ke pemasok atau vendor dicatat → (sebutan, kolom nomor, kolom id pihak, kolom nama pihak, kolom tanggal, kolom nilai, status mati).
SUMBER = {
    "vendor_bills": ("tagihan", "bill_number", "supplier_id", "supplier_name", "bill_date", "grand_total", ("cancelled", "void", "voided", "awaiting_invoice")),
    "landed_cost_vouchers": ("biaya masuk", "voucher_number", "supplier_id", "provider_name", "voucher_date", "grand_total", ("cancelled",)),
    "mkt_campaign_costs": ("biaya kampanye", "number", "", "vendor_name", "date", "amount", ("void", "voided")),
}


#: Orangnya sudah melihat catatan yang mirip dan menjawab "tetap catat" untuk permintaan ini.
_TETAP: ContextVar[bool] = ContextVar("tetap_catat", default=False)
KEPALA = b"x-tetap-catat"


def dijawab_tetap() -> bool:
    return _TETAP.get()


class TetapCatatMiddleware:
    def __init__(self, app: Callable[..., Any]):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            _TETAP.set(any(k.lower() == KEPALA and v == b"1" for k, v in scope.get("headers") or []))
        await self.app(scope, receive, send)


def tolak(kalimat: str, mirip: Iterable[Dict[str, Any]]) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": KODE, "message": kalimat, "mirip": list(mirip)})


def _sebut(x: Dict[str, Any]) -> str:
    from services.book_date import tanggal_panjang
    tgl = f" tanggal {tanggal_panjang(x['tanggal'])}" if x.get("tanggal") else ""
    return f"{x['jenis']} {x['nomor']}{tgl}" + (f" senilai {rupiah(x['nilai'])}" if x.get("nilai") is not None else "")


async def cari_tagihan(*, entity_id: str, pihak_id: str = "", nama: str = "", nomor: str = "", tanggal: str, nilai: float = 0.0, kecuali: str = "",
                       sebulan: bool = False, templat: str = "") -> List[Dict[str, Any]]:
    """Catatan aktif lain untuk pihak yang sama: nilainya sama dan tanggalnya berdekatan (`tagihan_biaya.kembar_hari`), atau, `sebulan`, apa pun
    di bulan yang sama. Bila nomornya sama-sama terisi tidak ada yang perlu ditanya: berbeda = faktur lain, sama = ditolak
    (`isi_tagihan`). Begitu juga draf dari templat bulanan LAIN
    (`templat` = templat drafnya sendiri): sewa gudang dan sewa kantor ke pemilik yang sama."""
    from services.config_resolver import value_of
    k, n = kunci_nama(nama), kunci_nomor(nomor)
    if not tanggal or not (pihak_id or k):
        return []
    hari = date.fromisoformat(tanggal[:10])
    jarak = int(await value_of(K_HARI, {"entity_id": entity_id or ""}) or 0)
    awal, akhir = (tanggal[:7] + "-01", tanggal[:7] + "-31") if sebulan else tuple((hari + timedelta(days=d)).isoformat() for d in (-jarak, jarak))
    out = []
    for coll, (sebut, kol_no, kol_id, kol_nama, kol_tgl, kol_nilai, mati) in SUMBER.items():
        q = {"entity_id": entity_id, "id": {"$ne": kecuali}, "status": {"$nin": list(mati)}, kol_tgl: {"$gte": awal, "$lte": akhir + "~"}}
        async for x in db[coll].find(q, {"_id": 0, "id": 1, kol_no: 1, kol_nama: 1, "supplier_id": 1, "supplier_invoice_no": 1, kol_tgl: 1, kol_nilai: 1, "total_cost": 1, "recurring_template_id": 1}):
            if templat and x.get("recurring_template_id") not in (None, "", templat):
                continue
            sama = (pihak_id and kol_id and x.get(kol_id) == pihak_id) or (k and kunci_nama(x.get(kol_nama)) == k)
            total = float(x.get(kol_nilai) if x.get(kol_nilai) is not None else x.get("total_cost") or 0)
            if sama and (sebulan or (sen(total) == sen(nilai) and not (n and kunci_nomor(x.get("supplier_invoice_no"))))):
                out.append({"jenis": sebut, "id": x["id"], "nomor": x.get(kol_no) or "", "tanggal": str(x.get(kol_tgl) or "")[:10], "nilai": round(total, 2)})
    return sorted(out, key=lambda x: x["tanggal"], reverse=True)[:5]


async def tanya_tagihan(*, nama: str, sebulan: bool = False, **cari: Any) -> None:
    """Berhenti dan bertanya bila ada catatan yang mirip dan orangnya belum menjawab "tetap catat"."""
    if dijawab_tetap():
        return
    if mirip := await cari_tagihan(nama=nama, sebulan=sebulan, **cari):
        siapa = nama or "pihak ini"
        raise tolak((f"{siapa} sudah punya {_sebut(mirip[0])} di bulan yang sama. Pastikan ini bukan tagihan yang sama." if sebulan else
                     f"{siapa} sudah punya {_sebut(mirip[0])}, nilainya sama. Pastikan ini bukan catatan yang sama."), mirip)


def kunci_nilai(entity_id: str, nilai: Any) -> str:
    """Kunci pendek (`kunci_pesanan`) untuk dua orang yang mencatat biaya bernilai sama bersamaan."""
    return f"kembar:{entity_id or ''}:{sen(nilai or 0)}"


#: Kas bayar pemasok → (koleksi dokumennya, kolom id pemasok, kolom nomor, sebutan).
KAS_PEMASOK = {"vendor_bill": ("vendor_bills", "supplier_id", "bill_number", "tagihan"), "contra_bon": ("contra_bons", "supplier_id", "number", "kontrabon"),
               "landed_cost": ("landed_cost_vouchers", "supplier_id", "voucher_number", "biaya masuk"),
               "supplier_prepayment": ("supplier_prepayments", "pihak_id", "number", "uang muka")}


async def _sudah_tercatat(entity_id: str, pihak_id: str, nominal: float, awal: str, akhir: str, account_id: str) -> List[Dict[str, Any]]:
    """Pembayaran ke pemasok ini yang sudah tercatat di aplikasi sebesar mutasinya dan kasnya belum dicocokkan dengan mutasi bank mana pun."""
    out = []
    async for k in db.cash_transactions.find({"entity_id": entity_id, "direction": "out", "ref_type": {"$in": list(KAS_PEMASOK)}, "status": {"$ne": "void"}, "voiding": {"$ne": True},
                                              "reconciled_amount": {"$not": {"$gt": 0}}, "txn_date": {"$gte": awal, "$lte": akhir}},
                                             {"_id": 0, "id": 1, "number": 1, "ref_type": 1, "ref_id": 1, "txn_date": 1, "amount": 1, "account_id": 1}):
        coll, kol_id, kol_no, sebut = KAS_PEMASOK[k["ref_type"]]
        if sen(k.get("amount") or 0) != sen(nominal) or not (d := await db[coll].find_one({"id": k.get("ref_id"), kol_id: pihak_id}, {"_id": 0, "id": 1, kol_no: 1})):
            continue
        out.append({"jenis": sebut, "id": d["id"], "nomor": d.get(kol_no) or "", "tanggal": str(k.get("txn_date") or "")[:10], "nilai": round(float(nominal), 2), "bisa_dibayar": False,
                    "status": "lunas", "kas_id": k["id"], "kas_nomor": k.get("number") or "", "bisa_dicocokkan": not account_id or k.get("account_id") == account_id})
    return out


async def tanya_pembayaran(*, entity_id: str, pihak_id: str, nama: str, nominal: float, tanggal: str, account_id: str = "") -> None:
    """Uang keluar di mutasi bank akan dicatat sebagai tagihan BARU, padahal pemasok itu punya tagihan yang sisanya persis sebesar uangnya. Mutasi
    membuktikan uangnya keluar, bukan bahwa tagihannya baru. Yang ditawarkan: tagihan yang belum lunas dan tanggalnya tidak sesudah mutasinya
    (longgar `tagihan_biaya.kembar_hari`); yang belum disahkan dan biaya masuk hanya disebut, karena belum bisa dibayar dari mutasi. Pembayaran yang
    SUDAH tercatat dan kasnya belum dicocokkan disebut lebih dulu: mutasinya dicocokkan ke kas itu (`kas_id`), bukan dicatat lagi."""
    if dijawab_tetap() or not pihak_id:
        return
    from services.config_resolver import value_of
    hari, jarak = date.fromisoformat(tanggal[:10]), timedelta(days=int(await value_of(K_HARI, {"entity_id": entity_id or ""}) or 0))
    akhir = (hari + jarak).isoformat() + "~"
    tercatat, mirip = await _sudah_tercatat(entity_id, pihak_id, nominal, (hari - jarak).isoformat(), akhir, account_id), []
    for coll, terbuka, bisa in (("vendor_bills", ("draft", "pending_approval", "posted", "partial"), ("posted", "partial")), ("landed_cost_vouchers", ("applied",), ())):
        sebut, kol_no, kol_id, _nm, kol_tgl, kol_nilai, _mati = SUMBER[coll]
        async for x in db[coll].find({"entity_id": entity_id, kol_id: pihak_id, "status": {"$in": list(terbuka)}, kol_tgl: {"$lte": akhir}, "dari_mutasi.line_id": {"$exists": False}},
                                     {"_id": 0, "id": 1, kol_no: 1, kol_tgl: 1, kol_nilai: 1, "amount_paid": 1, "status": 1}):
            if sen(x.get(kol_nilai) or 0) - sen(x.get("amount_paid") or 0) == sen(nominal):
                mirip.append({"jenis": sebut, "id": x["id"], "nomor": x.get(kol_no) or "", "tanggal": str(x.get(kol_tgl) or "")[:10], "nilai": round(float(nominal), 2),
                              "bisa_dibayar": x["status"] in bisa, "status": x["status"]})
    mirip.sort(key=lambda x: (x["bisa_dibayar"], x["tanggal"]), reverse=True)
    if tercatat:
        x = tercatat[0]
        raise HTTPException(status_code=409, detail={"code": KODE_BAYAR, "mirip": [*tercatat, *mirip][:5], "message": (
            f"Pembayaran {rupiah(nominal)} ke {nama or 'pemasok ini'} untuk {x['jenis']} {x['nomor']} sudah tercatat ({x['kas_nomor']}) dan belum dicocokkan. "
            "Bila mutasi ini uang yang sama, cocokkan dan jangan catat lagi.")})
    if mirip:
        raise HTTPException(status_code=409, detail={"code": KODE_BAYAR, "mirip": mirip[:5], "message": (
            f"{nama or 'Pemasok ini'} punya {_sebut(mirip[0])} yang belum dibayar. Bila mutasi ini pembayarannya, bayar tagihan itu dan jangan catat tagihan baru.")})


async def tanya_aset(*, entity_id: str, nama: str, nilai: float, tanggal: str, seri: str = "") -> None:
    """PG-1110 — aset bernama, bernilai, dan berbulan perolehan sama sudah ada (dari tagihan maupun Tambah aset). Nomor seri yang sama-sama terisi
    dan berbeda = barang lain."""
    if dijawab_tetap() or not kunci_nama(nama):
        return
    async for a in db.fin_fixed_assets.find({"entity_id": entity_id, "status": {"$nin": ["cancelled", "void", "voided"]},
                                             "acquisition_date": {"$gte": tanggal[:7] + "-01", "$lte": tanggal[:7] + "-31~"}},
                                            {"_id": 0, "id": 1, "number": 1, "name": 1, "acquisition_cost": 1, "acquisition_date": 1, "serial_number": 1}):
        if kunci_nomor(seri) and kunci_nomor(a.get("serial_number")) not in ("", kunci_nomor(seri)):
            continue
        if kunci_nama(a.get("name")) == kunci_nama(nama) and sen(a.get("acquisition_cost")) == sen(nilai):
            x = {"jenis": "aset", "id": a["id"], "nomor": a.get("number") or "", "tanggal": str(a.get("acquisition_date") or "")[:10], "nilai": a.get("acquisition_cost")}
            raise tolak(f"Aset {nama} sudah ada: {_sebut(x)}. Pastikan ini barang yang berbeda.", [x])


# ── surat jalan pemasok dan mitra ──────────────────────────────────────────────────────────────────────────────────────
def kunci_sj(nomor: Any) -> str:
    """Sama dengan `goods_receipt_service.norm_dn`: huruf besar, tanpa spasi, titik, garis."""
    from services.goods_receipt_service import norm_dn
    return norm_dn(nomor)


async def cari_surat_jalan(entity_id: str, pihak_id: str, nomor: str, *, nama: str = "", kecuali: Iterable[str] = (), product_id: str = "",
                           di_luar_kedatangan: bool = False) -> List[Dict[str, Any]]:
    """PG-299, PG-877 — surat jalan pemasok atau mitra ini yang sudah dicatat, dari pintu mana pun: Kedatangan Barang, terima per PO, Barang Masuk
    Manual, dan order makloon. Terima per PO dicatat per barang, jadi surat jalan yang sama untuk barang LAIN di PO itu bukan kembar
    (`product_id`). Draf belum memasukkan barang, jadi belum dihitung. Yang diterima lewat Kedatangan dihitung sekali, di Kedatangannya; Kedatangan sendiri menolak nomor kembar sesamanya
    (`di_luar_kedatangan`)."""
    k, n, luput, out = kunci_sj(nomor), kunci_nama(nama), set(kecuali), []
    if not k or not (pihak_id or n):
        return []
    if not pihak_id:   # Barang Masuk Manual boleh mengetik nama pemasoknya saja
        for coll in ("suppliers", "makloons"):
            async for s in db[coll].find({"entity_id": {"$in": [entity_id, "all", "", None]}}, {"_id": 0, "id": 1, "name": 1}):
                pihak_id = pihak_id or (s["id"] if kunci_nama(s.get("name")) == n else "")

    def masuk(sebut: str, did: str, no: str, tgl: str, tertulis: Any) -> None:
        if did not in luput and kunci_sj(tertulis) == k:
            out.append({"jenis": sebut, "id": did, "nomor": no or "", "tanggal": str(tgl or "")[:10], "nilai": None})
    async for g in db.goods_receipts.find({"id": "-"} if di_luar_kedatangan else {"entity_id": entity_id, "partner_id": pihak_id, "status": {"$nin": ["cancelled", "void", "draft"]}},
                                          {"_id": 0, "id": 1, "number": 1, "dn": 1, "created_at": 1}):
        masuk("Kedatangan Barang", g["id"], g.get("number"), g.get("created_at"), (g.get("dn") or {}).get("number"))
    async for r in db.manual_receipts.find({"entity_id": entity_id, "status": {"$nin": ["draft", "cancelled", "void"]}, "supplier_dn_number": {"$gt": ""}},
                                           {"_id": 0, "id": 1, "number": 1, "date": 1, "supplier_dn_number": 1, "supplier_id": 1, "supplier_name": 1}):
        if not ((pihak_id and r.get("supplier_id") == pihak_id) or (n and kunci_nama(r.get("supplier_name")) == n)):
            continue
        masuk("Barang Masuk Manual", r["id"], r.get("number"), r.get("date"), r["supplier_dn_number"])
    if not pihak_id:
        return out
    pos = {p["id"]: p.get("po_number") async for p in db.purchase_orders.find({"entity_id": entity_id, "supplier_id": pihak_id}, {"_id": 0, "id": 1, "po_number": 1})}
    async for t in db.wms_tasks.find({"po_id": {"$in": list(pos)}, "status": {"$ne": "cancelled"}, "supplier_dn_number": {"$gt": ""},
                                      **({"product_id": product_id} if product_id else {})},
                                     {"_id": 0, "id": 1, "po_id": 1, "sku": 1, "supplier_dn_number": 1, "completed_at": 1, "grn_id": 1, "grn_ids": 1}):
        if not (t.get("grn_id") or t.get("grn_ids")):
            masuk(f"penerimaan {t.get('sku') or ''} di", t["id"], pos.get(t["po_id"]), t.get("completed_at"), t["supplier_dn_number"])
    async for o in db.makloon_orders.find({"entity_id": entity_id, "steps.makloon_id": pihak_id}, {"_id": 0, "id": 1, "mko_number": 1, "steps": 1}):
        for s in o.get("steps") or []:
            if s.get("makloon_id") == pihak_id and not s.get("receive_grn_id"):   # yang lewat Kedatangan sudah dihitung di sana
                masuk("order makloon", f"{o['id']}:{s.get('seq')}", o.get("mko_number"), s.get("received_at"), s.get("supplier_dn"))
    return out


async def tanya_surat_jalan(entity_id: str, pihak_id: str, nomor: str, *, nama: str = "", kecuali: Iterable[str] = (), product_id: str = "",
                            di_luar_kedatangan: bool = False) -> None:
    if dijawab_tetap():
        return
    if mirip := await cari_surat_jalan(entity_id, pihak_id, nomor, nama=nama, kecuali=kecuali, product_id=product_id, di_luar_kedatangan=di_luar_kedatangan):
        raise tolak(f"Surat jalan {nomor}{' dari ' + nama if nama else ''} sudah dicatat di {_sebut(mirip[0])}. Barangnya jangan dimasukkan dua kali.", mirip)
