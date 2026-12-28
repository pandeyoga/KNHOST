"""G4-C (VB-1, rancangan vendor biaya §5.1, keputusan F2–F4, M17) — master VENDOR NON-PRODUK (pemasok biaya).

Satu koleksi `suppliers` (bukan koleksi baru): baris `vendor_kind="non_produk"`, selalu `entity_id="all"` (F4: dipakai
bersama semua PT; tagihannya per PT) — PT tidak pernah diambil dari isi permintaan (N1). Kode dari urutan `SUP-`
bersama. Field yang dipakai: identitas, NPWP, PIC, `goods_type` (= "Jenis jasa"), termin, rekening (`bank`), akun beban
bawaan baris tagihan (`default_expense_account_code`), catatan, status.

Ubah jenis SATU vendor (`ubah_jenis`) berpenahan: dokumen pembelian yang masih berjalan (PO, kontrabon, kontrak), potongan
yang belum dipakai (nota debit retur beli, uang muka) — semuanya berbuku di Hutang Usaha / uang muka pemasok produk dan
tidak punya jalan pakai di jenis biaya (09-DP-07). Tagihan lama TIDAK berpindah: tetap di akun potretnya (M21). Ubah
jenis massal hanya lewat skrip F10 (paket uang muka, G5-B).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db
from services import nama_pemasok, simpan_usang
from services import vendor_kind as vk

#: Field yang boleh diisi/diubah lewat layar Pemasok Non-produk.
FIELD_UBAH = ("name", "npwp", "status_pkp", "pic_name", "phone", "email", "address", "city", "goods_type", "payment_term_code",
              "default_expense_account_code", "bank", "notes", "status")
#: Status PO SELESAI (bukan dokumen pembelian aktif) — penahan ubah jenis. G4-C R1/R2 (T2c) — satu sumber lapisan layanan
#: `supplier_service.PO_SELESAI` (`closed_short` PO biasa + `closed` Blanket PO yang ditutup; probe C3-P5).
def _po_selesai() -> List[str]:
    from services.supplier_service import PO_SELESAI
    return sorted(PO_SELESAI)
_CB_SELESAI = ("paid", "cancelled")


async def akun_beban(code: str, entity_id: Optional[str] = None) -> str:
    """Kode akun beban aktif & boleh diposting (templat grup bila `entity_id` kosong). Kosong → "". Salah → 400."""
    from services import gl_service as gl
    code = (code or "").strip()
    if not code:
        return ""
    await gl.seed_default_coa()
    acc = (await gl.effective_accounts([code], entity_id or None)).get(code)
    if not acc or acc.get("type") != "expense" or acc.get("is_postable") is False or acc.get("is_active") is False:
        raise HTTPException(status_code=400, detail=f"Akun {code} bukan akun beban aktif yang boleh diposting.")
    return code


async def pilihan_akun_beban(entity_id: Optional[str] = None) -> List[Dict[str, str]]:
    """Akun beban aktif & boleh diposting (templat grup, atau bagan efektif PT) untuk pemilih akun layar biaya — tanpa
    izin buku besar (kode & nama saja, tanpa saldo)."""
    from services import gl_service as gl
    await gl.seed_default_coa()
    rows = await gl.list_accounts(active_only=True, entity_id=entity_id or None)
    return sorted(({"code": a["code"], "name": a.get("name", "")} for a in rows
                   if a.get("type") == "expense" and a.get("is_postable") is not False and a.get("code")),
                  key=lambda a: a["code"])


async def _kode_baru() -> str:
    from services.supplier_service import kode_pemasok_baru
    return await kode_pemasok_baru()


def _rapikan(data: Dict[str, Any]) -> Dict[str, Any]:
    from routers.suppliers import _clean_bank
    from services.isi_tagihan import periksa_status_pkp
    from services.text_normalize import nama_orang, nama_usaha, phone_id
    out: Dict[str, Any] = {}
    for k in FIELD_UBAH:
        if k not in data:
            continue
        v = data[k]
        if k == "name":
            v = nama_usaha(str(v or ""))
        elif k == "pic_name":
            v = nama_orang(str(v or ""))
        elif k == "phone":
            try:
                v = phone_id(str(v or "")) if v else ""
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        elif k == "bank":
            v = _clean_bank(v)
        elif k == "status_pkp":
            v = periksa_status_pkp(v)
        elif k == "status":
            v = "inactive" if str(v or "") == "inactive" else "active"
        elif isinstance(v, str):
            v = v.strip()
        out[k] = v
    return out


async def buat(data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import group_partner_service as _grp
    isi = _rapikan(data)
    if not str(isi.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="Nama pemasok wajib diisi.")
    await _grp.assert_new_supplier_allowed(isi["name"], isi.get("npwp", ""))
    isi["default_expense_account_code"] = await akun_beban(isi.get("default_expense_account_code", ""))
    now = now_iso()
    doc = {"id": new_id("sup"), "code": await _kode_baru(), "vendor_kind": vk.NON_PRODUK, "entity_id": "all",
           "name": "", "npwp": "", "pic_name": "", "phone": "", "email": "", "address": "", "city": "",
           "goods_type": "", "payment_term_code": "", "default_expense_account_code": "", "bank": {}, "notes": "",
           **isi, "status": "active", "origin_type": "local", "created_by": actor.get("name", ""),
           "created_by_id": actor.get("id", ""), "created_at": now, "updated_at": now}
    await db.suppliers.insert_one(dict(doc))
    nama_pemasok.lupakan()
    await audit(actor.get("name", ""), "expense_vendor_created", "supplier", doc["id"],
                {"code": doc["code"], "name": doc["name"], "vendor_kind": vk.NON_PRODUK})
    return safe_doc(doc)


async def hutang_biaya_per_pt(scope_q: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G4-C T10 — sisa tagihan biaya terbuka per PT (`vendor_bill_service.open_payables`, saringan pemanggil sudah
    memuat pemasok, cakupan PT, dan jenis Hutang Biaya). → `[{entity_id, bill_count, outstanding}]` urut PT."""
    from core_utils import from_cents, to_cents
    from services.vendor_bill_service import open_payables
    per: Dict[str, Dict[str, int]] = {}
    for it in await open_payables(scope_q):
        e = it["bill"].get("entity_id") or ""
        row = per.setdefault(e, {"n": 0, "sen": 0})
        row["n"] += 1
        row["sen"] += to_cents(it["fin"]["outstanding"])
    return [{"entity_id": e, "bill_count": v["n"], "outstanding": from_cents(v["sen"])} for e, v in sorted(per.items())]


async def sisa_per_pemasok(scope_q: Dict[str, Any]) -> Dict[str, float]:
    """G7-L4 — sisa tagihan biaya terbuka per pemasok untuk kolom "Sisa hutang" daftar; sumber sama dengan
    `hutang_biaya_per_pt` (`open_payables`), saringan pemanggil sudah memuat pemasok, cakupan PT, dan jenis hutang."""
    from core_utils import from_cents, to_cents
    from services.vendor_bill_service import open_payables
    per: Dict[str, int] = {}
    for it in await open_payables(scope_q):
        sid = it["bill"].get("supplier_id") or ""
        per[sid] = per.get(sid, 0) + to_cents(it["fin"]["outstanding"])
    return {k: from_cents(v) for k, v in per.items()}


async def ambil(vendor_id: str) -> Dict[str, Any]:
    doc = await db.suppliers.find_one({"id": vendor_id, **vk.Q_NON_PRODUK}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Pemasok non-produk tidak ditemukan.")
    return safe_doc(doc)


async def ubah(vendor_id: str, data: Dict[str, Any], actor: Dict[str, Any], dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from dependencies import audit
    await ambil(vendor_id)
    lama = await db.suppliers.find_one({"id": vendor_id}, {"_id": 0})
    data = {k: v for k, v in data.items() if k in FIELD_UBAH}
    if not data:
        raise HTTPException(status_code=400, detail="Tidak ada isian yang bisa diubah.")
    isi = _rapikan(await simpan_usang.periksa(lama, data, dilihat, uang=("bank", "payment_term_code")))   # P1-C
    if not isi:   # semua isian yang dikirim tidak diubah penyimpannya
        return safe_doc(lama)
    if "name" in isi and not isi["name"]:
        raise HTTPException(status_code=400, detail="Nama pemasok wajib diisi.")
    if "name" in isi or "npwp" in isi:
        from services import group_partner_service as _grp
        await _grp.assert_new_supplier_allowed(isi.get("name", lama.get("name", "")), isi.get("npwp", lama.get("npwp", "")))
    if "default_expense_account_code" in isi:
        isi["default_expense_account_code"] = await akun_beban(isi["default_expense_account_code"])
    isi["updated_at"] = now_iso()
    from services import rekening_diganti
    if "bank" in isi:   # PP-14
        isi.update(rekening_diganti.tanda(lama.get("bank") or {}, isi["bank"], rekening_diganti.PEMASOK, actor))
    baru = await simpan_usang.tulis_isian("suppliers", lama, isi)
    await rekening_diganti.kabari_pemasok(baru, isi)
    nama_pemasok.lupakan()
    await audit(actor.get("name", ""), "expense_vendor_updated", "supplier", vendor_id,
                {k: v for k, v in isi.items() if k != "updated_at"}, before={k: lama.get(k) for k in isi})
    return safe_doc(baru)


async def penahan_ubah_jenis(sup: Dict[str, Any], tujuan: str) -> List[Dict[str, Any]]:
    """Dokumen yang menahan ubah jenis `sup` ke `tujuan` (kosong = boleh). Tiap butir: `{jenis, jumlah, kalimat}`."""
    sid = sup["id"]
    out: List[Dict[str, Any]] = []

    async def tambah(jenis: str, coll: str, q: Dict[str, Any], kalimat: str) -> None:
        n = await db[coll].count_documents(q)
        if n:
            out.append({"jenis": jenis, "jumlah": n, "kalimat": kalimat.format(n=n)})
    await tambah("kontrabon", "contra_bons", {"supplier_id": sid, "status": {"$nin": list(_CB_SELESAI)}},
                 "{n} kontrabon belum selesai (bayar atau batalkan dulu)")
    # G6-A (VB-3; rancangan §5.1) — templat tagihan berulang yang masih berjalan akan melahirkan tagihan biaya untuk
    # pemasok yang jenisnya sudah bukan non-produk.
    await tambah("templat_berulang", "recurring_templates",
                 {"vendor_id": sid, "kind": "tagihan", "status": {"$in": ["aktif", "jeda"]}},
                 "{n} templat tagihan berulang masih berjalan (akhiri dulu)")
    if tujuan == vk.NON_PRODUK:
        await tambah("po", "purchase_orders", {"supplier_id": sid, "status": {"$nin": _po_selesai()}},
                     "{n} PO masih berjalan (selesaikan atau tutup dulu)")
        await tambah("kontrak", "supplier_contracts", {"partner_id": sid, "status": "active"},
                     "{n} kontrak pemasok aktif (akhiri dulu)")
        from services import contra_bon_service as cbs
        kredit = await cbs.available_credits(sid, "all")
        if kredit["purchase_returns"]:
            out.append({"jenis": "nota_debit", "jumlah": len(kredit["purchase_returns"]),
                        "kalimat": f"{len(kredit['purchase_returns'])} nota debit retur beli belum dipotong"})
        # G5-B (09-DP-07) — voucher biaya masuk (landed cost) yang belum selesai atas nama pemasok ini.
        await tambah("biaya_masuk", "landed_cost_vouchers",
                     {"provider_name": sup.get("name") or "__tanpa_nama__",
                      "status": {"$in": ["draft", "pending_approval", "applied"]}},
                     "{n} voucher biaya masuk belum selesai (bayar atau batalkan dulu)")
    # G5-B (konflik 2 gap 00 §c0; 09-DP-02/DP-07) — sisa uang muka tersedia di PT MANA PUN dan jenis hutang mana pun
    # (pembaca kolam per PT), dan Uang Muka Pemasok yang belum dibayar: ubah jenis memindah kolam uang muka berikutnya
    # (1-1410 ↔ 1-1420), jadi sisa lama tertinggal di kolam lama. Berlaku dua arah.
    # G5-B putaran 1 (butir 7, tinjauan T10 I10-1) — dari uang muka TERSEDIA pembaca kolam, bukan `advance_balance`
    # (keterangan yang naik saat UMP dibayar tetapi tidak turun oleh potongan: dulu menahan tanpa sisa, selamanya).
    uang_muka = await _sisa_uang_muka(sid)
    if uang_muka:
        out.append({"jenis": "uang_muka", "jumlah": uang_muka,
                    "kalimat": "masih ada sisa uang muka ke pemasok ini (pakai atau kembalikan dulu)"})
    await tambah("uang_muka_pemasok", "supplier_prepayments",
                 {"pihak_id": sid, "status": {"$in": ["draft", "submitted", "approved", "rejected"]}},
                 "{n} uang muka pemasok belum dibayar (bayar atau batalkan dulu)")
    # G5-B putaran 2 (NB-R7; ruling pemimpin, brief T10 "sisa uang muka/UMP/jaminan") — jaminan yang masih terbuka
    # menahan: tercatat di kolam akun per jenis hutang (1-1420), ubah jenis menaruh dokumen berikutnya di kolam lain.
    jaminan = await _jaminan_terbuka(sid)
    if jaminan:
        out.append({"jenis": "jaminan", "jumlah": jaminan,
                    "kalimat": f"{jaminan} jaminan ke pemasok ini masih terbuka (kembalikan atau hanguskan dulu)"})
    return out


async def _jaminan_terbuka(supplier_id: str) -> int:
    """G5-B putaran 2 (NB-R7) — jumlah jaminan (UMP jenis `jaminan` yang sudah dibayar, PT mana pun) yang sisanya > 0."""
    from services import supplier_advance_service as sas
    n = 0
    async for u in db.supplier_prepayments.find({"pihak_id": supplier_id, "jenis": "jaminan", "status": "paid"},
                                                {"_id": 0, "id": 1, "amount": 1}):
        if await sas.sisa_jaminan(u) > 0.005:
            n += 1
    return n


async def _sisa_uang_muka(supplier_id: str) -> int:
    """G5-B — jumlah (PT, jenis hutang) yang uang muka TERSEDIA-nya untuk pemasok ini tidak nol (satu pembaca
    `supplier_advance_service.uang_muka_tersedia`, sama dengan potong bayar tagihan & kontrabon: lebih bayar, kasus, UMP
    terjurnal, dikurangi pemakaian/potongan/pengembalian). Jaminan terbuka menahan lewat `_jaminan_terbuka` (NB-R7)."""
    from services import contra_bon_service as cbs
    from services import supplier_advance_service as sas
    n = 0   # jaminan terbuka dihitung terpisah (`_jaminan_terbuka`, NB-R7)
    for ent in await cbs._pt_uang_muka(supplier_id):
        for lg in (sas.USAHA, sas.BIAYA):
            if (await sas.uang_muka_tersedia(ent, supplier_id, lg))["tersedia"] > 0.005:
                n += 1
    return n


async def pratinjau_ubah_jenis(sup: Dict[str, Any], tujuan: str) -> Dict[str, Any]:
    if tujuan not in vk.JENIS:
        raise HTTPException(status_code=400, detail="Jenis pemasok harus Produk atau Non-produk.")
    tagihan_terbuka = await db.vendor_bills.count_documents(
        {"supplier_id": sup["id"], "status": {"$in": ["draft", "pending_approval", "posted"]}})
    return {"supplier_id": sup["id"], "dari": vk.jenis(sup), "ke": tujuan, "penahan": await penahan_ubah_jenis(sup, tujuan),
            "tagihan_terbuka": tagihan_terbuka,
            "catatan": ("Tagihan yang sudah ada tetap di akun hutangnya semula sampai lunas." if tagihan_terbuka else "")}


async def ubah_jenis(sup: Dict[str, Any], tujuan: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from pymongo import ReturnDocument
    if len((alasan or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan ubah jenis wajib diisi (min. 5 karakter).")
    if sup.get("partner_kind") == "entity" or sup.get("group_entity_id"):
        raise HTTPException(status_code=409, detail="Pemasok “Entitas grup” tidak bisa diubah jenisnya.")
    p = await pratinjau_ubah_jenis(sup, tujuan)
    if p["dari"] == tujuan:
        raise HTTPException(status_code=409, detail=f"Pemasok ini sudah berjenis {vk.LABEL[tujuan]}.")
    if p["penahan"]:
        raise HTTPException(status_code=409, detail="Jenis pemasok belum bisa diubah: "
                            + "; ".join(x["kalimat"] for x in p["penahan"]) + ".")
    sets: Dict[str, Any] = {"vendor_kind": tujuan, "kind_changed_at": now_iso(), "kind_changed_by": actor.get("name", ""),
                            "updated_at": now_iso()}
    if tujuan == vk.NON_PRODUK:
        sets["entity_id"] = "all"   # F4 — pemasok non-produk dipakai bersama semua PT
    baru = await db.suppliers.find_one_and_update({"id": sup["id"], "vendor_kind": sup.get("vendor_kind")},
                                                  {"$set": sets}, projection={"_id": 0},
                                                  return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Data vendor baru saja berubah. Muat ulang lalu ulangi.")
    await audit(actor.get("name", ""), "supplier_kind_changed", "supplier", sup["id"],
                {"vendor_kind": tujuan, "entity_id": sets.get("entity_id", sup.get("entity_id"))},
                before={"vendor_kind": vk.jenis(sup), "entity_id": sup.get("entity_id")}, reason=alasan.strip())
    return safe_doc(baru)
