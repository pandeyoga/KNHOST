"""PK-05 — Bayar hutang pemasok (faktur langsung atau kontrabon) lewat SATU pintu: niat bayar (`ap_payment_intents`).

Kontrak posting (docs/blueprint/02_STANDAR.md §1):
  0. Cari niat (id tetap dari kunci idempotensi) — selesai → kembalikan hasil tersimpan; menunggu → lanjutkan.
  1. PERIKSA tanpa menulis apa pun: status dokumen, pemegang kontrabon, nominal, rekening, akun & periode jurnal.
  2. NIAT: klaim dokumen sasaran (saga) → sisip niat `pending` berisi rencana alokasi.
  3. EFEK berurutan, tiap langkah idempoten: (a) faktur, (b) kas, (c) dokumen kontrabon.
  4. JURNAL sesudah semua buku pembantu; galat DITANGKAP → `gl_status: failed` (panel Posting Gagal).
  5. SELESAI: niat `done`, klaim dilepas, ringkasan PO disegarkan.
Pemeriksaan hak atas PT dilakukan pemanggil (router) sebelum memanggil layanan ini.

G5-B (E7; keputusan pemilik E7 "dipotong otomatis saat bayar tagihan berikutnya", M10 "pemasok menagih penuh, dipotong
saat bayar") — POTONG UANG MUKA saat membayar tagihan langsung: `amount` tetap NOMINAL KAS (pemanggil lama — mutasi bank,
kartu asisten, bayar banyak — tidak berubah kasnya); potongan bawaan = min(uang muka tersedia pihak itu di PT itu
[kolam jenis hutang tagihan], sisa tagihan − kas) bila `finance.potong_uang_muka_pemasok` ya (`usulan_potongan`). Pembayar
boleh mengirim potongan lebih kecil (sampai 0) dengan alasan wajib; potongan + kas tidak boleh melebihi sisa tagihan.
NIAT memesan pemakaian (`uang_muka_pemakaian_service.pesan`, tulisan bersyarat versi kunci kolam) sesudah tagihan
diklaim; EFEK menulis pelunasan non-kas `uang_muka:deduction` ke tagihan; JURNAL `post_uang_muka_pemakaian` (Dr hutang /
Cr uang muka) lewat pintu tahan-gagal.

PP-13 — NOTA DEBIT retur beli ditawarkan dengan cara yang sama (`finance.potong_nota_debit_pemasok`), dan lebih dulu daripada uang muka: barang
yang sudah dikembalikan tidak dibayar. Pelunasannya `nota_debit:deduction` tanpa jurnal, karena jurnal returnya sudah mendebit hutang
(`nota_debit_service`). Kontrabon menawarkan keduanya juga (PG-519): yang dipilih saat bayar menjadi potongan kontrabonnya.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import DEFAULT_ENTITY_ID, new_id, now_iso, rupiah, safe_doc, timeline_entry
from db import db

COLL = "ap_payment_intents"
KINDS: Dict[str, Tuple[str, str]] = {
    "vendor_bill": ("vendor_bills", "ap_pay_vendor_bill"),
    "contra_bon": ("contra_bons", "ap_pay_contra_bon"),
}
STEPS = ("intent", "bills", "cash", "document", "journal")
EPS = 0.01


class ApPaymentError(ValueError):
    """Galat bisnis bayar hutang dengan kalimat siap tampil. `status_code` 400 atau 409."""

    def __init__(self, message: str, status_code: int = 400, code: str = "", intent_id: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.intent_id = intent_id

    def detail(self) -> Any:
        if self.code:
            return {"code": self.code, "message": str(self), "intent_id": self.intent_id}
        return str(self)


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def intent_id_for(kind: str, target_id: str, key: str) -> str:
    return "apn_" + _sha(f"{kind}|{target_id}|{key}")[:24]


def _h(intent_id: str) -> str:
    return intent_id.split("_", 1)[1]


def _request_hash(amount: Optional[float], paid_at: str, bank_account_id: str, method: str,
                  potongan: Optional[float] = None, alasan: str = "", nota: Optional[float] = None) -> str:
    isi = [None if amount is None else _r(amount), paid_at or "", bank_account_id or "", method or ""]
    if potongan is not None or (alasan or "").strip():   # G5-B — hanya bila dikirim: niat lama tetap bersidik sama
        isi += [None if potongan is None else _r(potongan), (alasan or "").strip()]
    if nota is not None:   # PP-13 — sama: hanya bila dikirim
        isi += ["nota", _r(nota)]
    return _sha(json.dumps(isi))


async def _entity_name(entity_id: str) -> str:
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "legal_name": 1,
                                                                "name": 1}) or {}
    return e.get("short_name") or e.get("legal_name") or e.get("name") or entity_id


async def _target(kind: str, target_id: str) -> Dict[str, Any]:
    coll = KINDS[kind][0]
    doc = await db[coll].find_one({"id": target_id}, {"_id": 0})
    if not doc:
        raise ApPaymentError("Tagihan tidak ditemukan." if kind == "vendor_bill" else "Kontrabon tidak ditemukan.", 404)
    return doc


async def pagar_dari_mutasi(kind: str, target_id: str, bank_line_id: str = "") -> None:
    """G6-C putaran perbaikan 1 (RB-2) — tagihan biaya yang lahir dari baris mutasi bank ("dibayar dari mutasi ini",
    `vendor_bills.dari_mutasi`) hanya dibayar dari baris itu (Catat dari mutasi). Bayar pemasok / kontrabon dari sumber
    lain → 409 yang menunjuk mutasinya; tanpa itu baris mutasi tertahan selamanya oleh tagihan yang lunas di tempat lain."""
    if kind == "vendor_bill":
        bills = [await db.vendor_bills.find_one({"id": target_id}, {"_id": 0, "bill_number": 1, "dari_mutasi": 1})]
    else:
        cb = await db.contra_bons.find_one({"id": target_id}, {"_id": 0, "bills": 1}) or {}
        ids = [b.get("bill_id") for b in cb.get("bills") or [] if b.get("bill_id")]
        bills = [b async for b in db.vendor_bills.find({"id": {"$in": ids}, "dari_mutasi.line_id": {"$exists": True}},
                                                         {"_id": 0, "bill_number": 1, "dari_mutasi": 1})]
    for b in bills:
        dm = (b or {}).get("dari_mutasi") or {}
        if not dm.get("line_id") or (kind == "vendor_bill" and bank_line_id == dm["line_id"]):
            continue
        ln = await db.bank_statement_lines.find_one({"id": dm["line_id"]}, {"_id": 0, "amount": 1, "stmt_date": 1,
                                                                            "bank_account_id": 1}) or {}
        acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id") or dm.get("bank_account_id") or ""},
                                              {"_id": 0, "name": 1}) or {}
        raise ApPaymentError(
            f"Tagihan {b.get('bill_number') or ''} dibuat dari mutasi bank {ln.get('stmt_date') or dm.get('stmt_date', '')}"
            f" {rupiah(float(ln.get('amount') or 0))} di {acc.get('name') or 'rekening mutasinya'} dan dibayar dari "
            "mutasi itu — selesaikan dari Keuangan › Rekonsiliasi Bank, baris mutasinya (Catat dari mutasi), bukan dari "
            "Bayar pemasok atau kontrabon.", 409)


# ═════════════════════════════════════════════════════════════════════════════
#  Bacaan pendukung layar
# ═════════════════════════════════════════════════════════════════════════════
async def pending_for(kind: str, target_id: str) -> Optional[Dict[str, Any]]:
    doc = await db[COLL].find_one({"kind": kind, "target_id": target_id, "status": "pending"}, {"_id": 0})
    return safe_doc(doc) if doc else None


async def payable_accounts(kind: str, target_id: str) -> List[Dict[str, Any]]:
    """Rekening kas/bank AKTIF milik PT dokumen (bukan PT aktif pengguna)."""
    from services.bank_service import account_cash_type
    doc = await _target(kind, target_id)
    ent = doc.get("entity_id") or DEFAULT_ENTITY_ID
    rows = await db.bank_accounts.find({"entity_id": ent, "is_active": {"$ne": False}}, {"_id": 0}).sort(
        "name", 1).to_list(200)
    return [{"id": a["id"], "name": a.get("name", ""), "bank_name": a.get("bank_name", ""),
             "account_number": a.get("account_number", ""), "cash_type": account_cash_type(a)} for a in rows]


# ═════════════════════════════════════════════════════════════════════════════
#  1. PERIKSA (tanpa tulisan)
# ═════════════════════════════════════════════════════════════════════════════
async def _check_account(bank_account_id: str, entity_id: str) -> Dict[str, Any]:
    if not bank_account_id:
        raise ApPaymentError("Pilih rekening atau kas sumber pembayaran.", 400)
    acc = await db.bank_accounts.find_one({"id": bank_account_id}, {"_id": 0})
    if not acc or acc.get("is_active") is False or (acc.get("entity_id") or "") != entity_id:
        raise ApPaymentError(f"Rekening itu bukan milik {await _entity_name(entity_id)} atau sudah nonaktif.", 400)
    return acc


async def _preflight(cash_docs: List[Dict[str, Any]], deductions: List[Dict[str, Any]], cb: Optional[Dict[str, Any]],
                     pemakaian: Optional[Dict[str, Any]] = None, paid_at: str = ""):
    from services import gl_service as gl
    try:
        if pemakaian:   # G5-B — jurnal potongan uang muka (Dr hutang / Cr uang muka) diperiksa sebelum tulisan apa pun
            await gl.post_uang_muka_pemakaian(pemakaian, dry_run=True)
        for c in cash_docs:
            await gl.preflight_cash(c)
        for d in deductions:
            if d.get("posts_gl"):
                await gl.post_contra_bon_deduction(
                    cb_id=cb["id"], deduction_id=d["deduction_id"], entity_id=cb.get("entity_id", ""),
                    kind=d["kind"], amount=d["amount"], date=paid_at, dry_run=True)
    except gl.ClosedPeriodError as exc:
        raise ApPaymentError(str(exc), 409) from exc
    except gl.JournalValidationError as exc:
        raise ApPaymentError(f"Pembayaran belum bisa dicatat: {exc}. Tidak ada yang berubah.", 409) from exc


def _cash_doc(*, cid: str, number: str, ref_type: str, ref_id: str, ref_number: str, amount: float,
              entity_id: str, acc: Dict[str, Any], cash_type: str, paid_at: str, category: str, description: str,
              counterparty: str, intent_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": cid, "number": number, "cash_type": cash_type, "direction": "out", "amount": _r(amount),
            "category": category, "description": description, "entity_id": entity_id,
            "owner_entity_id": entity_id, "ref_type": ref_type, "ref_id": ref_id, "ref_number": ref_number,
            "account_id": acc.get("id", ""), "counterparty_name": counterparty, "payment_intent_id": intent_id,
            "txn_date": paid_at or now_iso(), "status": "posted", "created_by": actor.get("name", ""),
            "created_at": now_iso(), "updated_at": now_iso()}


# ─── G5-B — potongan uang muka saat bayar tagihan ─────────────────────────────────────────────────────────────────────
K_POTONG = "finance.potong_uang_muka_pemasok"


K_POTONG_NOTA = "finance.potong_nota_debit_pemasok"


async def _usulan_nota(supplier_id: str, ent: str, ledger: str, sisa: float, ruang: float, tanggal: str, *, kecuali: Optional[set] = None,
                       kecuali_cb: str = "", dipilih: Optional[float] = None) -> Dict[str, Any]:
    """PP-13 (PG-511) — nota debit retur beli pemasok yang bisa memotong hutangnya. `usulan` = min(tersedia, SISA HUTANG) bila pengaturannya ya,
    berapa pun kasnya; `dipakai` = yang dipilih pembayar, atau usulannya sejauh kasnya menyisakan `ruang`. Hutang Biaya tidak punya nota debit."""
    from services import nota_debit_service as nds
    from services import vendor_kind as vk
    from services.config_resolver import value_of
    if ledger != vk.USAHA:
        return {"aktif": False, "tersedia": 0.0, "usulan": 0.0, "dipakai": 0.0, "sumber": [], "rincian": [], "belum_berlaku": []}
    aktif = bool(await value_of(K_POTONG_NOTA, {"entity_id": ent}))
    t = await nds.tersedia(supplier_id, ent, kecuali_cb=kecuali_cb, per_tanggal=tanggal)
    sumber = [x for x in t["sumber"] if x["id"] not in (kecuali or set())]
    ada = _r(sum(x["sisa"] for x in sumber))
    usulan = _r(min(ada, sisa)) if aktif else 0.0
    dipakai = _r(min(usulan, ruang)) if dipilih is None else _r(dipilih)
    return {"aktif": aktif, "tersedia": ada, "usulan": usulan, "dipakai": dipakai, "sumber": sumber, "rincian": nds.bagi(sumber, dipakai),
            "belum_berlaku": [{"nomor": x["nomor"], "sisa": x["sisa"]} for x in t["belum_berlaku"] if x["id"] not in (kecuali or set())]}


async def usulan_potongan(bill: Dict[str, Any], amount: float = 0.0, tanggal: str = "", nota: Optional[float] = None) -> Dict[str, Any]:
    """Usulan potongan untuk membayar `bill` dengan kas `amount` (tanpa tulisan). → `{aktif, ledger, pihak_id, tersedia, ruang, usulan, versi,
    sumber, rincian, nota_debit, ditahan}`. Kolam = (PT tagihan, pemasok tagihan, jenis hutang tagihan); jaminan
    tidak pernah ikut. `usulan` = min(tersedia, sisa tagihan − usulan nota debit) bila pengaturan `finance.potong_uang_muka_pemasok` PT
    ya, selain itu 0 (pembayar tetap boleh memilih potongan sendiri). Usulannya tidak mengecil karena kasnya besar: `dipakai` = yang
    diterapkan bila pembayar tidak memilih (sejauh kasnya menyisakan ruang), dan yang kurang dari usulan butuh alasan.
    G5 perbaikan akhir (T5 M2) — `rincian` = atribusi `dipakai` ke dokumen sumber (tertua dulu, `[{jenis, id, nomor, nominal}]`) untuk kalimat konfirmasi (form Bayar, Bayar
    banyak, kartu Asisten). G1-I (X1-08) — `tanggal` = tanggal bayar: uang muka yang dibayar sesudahnya tidak dihitung dan
    disebut di `belum_berlaku` (`[{nomor, tanggal, sisa}]`).

    PP-13 — `nota_debit` = usulan nota debit retur beli, dipakai lebih dulu (`nota` = nominal pilihan pembayar); `ditahan` = uang muka dan nota
    debit yang sedang dipegang kontrabon yang belum dibayar (PG-1123)."""
    from services import vendor_kind as vk
    from services.vendor_bill_service import bill_financials
    ent, lg = bill.get("entity_id") or DEFAULT_ENTITY_ID, vk.ledger_tagihan(bill)
    return await _usulan(bill.get("supplier_id") or "", ent, lg, bill_financials(bill)["outstanding"], _r(amount), tanggal, nota)


async def usulan_kontrabon(cb: Dict[str, Any], amount: float = 0.0, tanggal: str = "", nota: Optional[float] = None) -> Dict[str, Any]:
    """PP-13 (PG-519) — sama dengan `usulan_potongan`, untuk membayar kontrabon: uang muka dan nota debit yang BELUM menjadi potongannya."""
    from services import contra_bon_service as cbs
    from services import payment_variance_service as pvs
    kini = cbs.recompute(dict(cb))
    sudah = {d.get("ref_id") for d in cb.get("deductions") or [] if d.get("ref_id")}
    ent = cb.get("entity_id") or DEFAULT_ENTITY_ID
    u = await _usulan(cb.get("supplier_id") or "", ent, "biaya" if cb.get("ap_ledger") == "biaya" else "usaha",
                      kini["totals"]["outstanding"], _r(amount), tanggal, nota, sudah=sudah, cb_id=cb.get("id") or "")
    return {**u, "toleransi": _r((await pvs.variance_policy(ent))["ap_tolerance"])}   # PG-522 — receh yang ditutup otomatis, disebut di form


async def _usulan(supplier_id: str, ent: str, lg: str, sisa: float, kas: float, tanggal: str, nota: Optional[float], *, sudah: Optional[set] = None,
                  cb_id: str = "") -> Dict[str, Any]:
    from services import contra_bon_service as cbs
    from services import supplier_advance_service as sas
    from services.config_resolver import value_of
    aktif = bool(await value_of(K_POTONG, {"entity_id": ent}))
    ruang = _r(max(0.0, sisa - kas))
    nd = await _usulan_nota(supplier_id, ent, lg, sisa, ruang, tanggal, kecuali=sudah, kecuali_cb=cb_id, dipilih=nota)
    t = await sas.uang_muka_tersedia(ent, supplier_id, lg, per_tanggal=tanggal)
    sumber = [x for x in t["sumber"] if x["id"] not in (sudah or set())]
    ada, ruang_um = _r(sum(_r(x["sisa"]) for x in sumber)), _r(max(0.0, ruang - nd["dipakai"]))
    usulan = _r(min(ada, max(0.0, sisa - nd["usulan"]))) if aktif else 0.0
    dipakai = _r(min(ada, ruang_um)) if aktif else 0.0
    return {"aktif": aktif, "ledger": lg, "pihak_id": supplier_id, "tersedia": ada, "ruang": ruang_um, "usulan": usulan, "dipakai": dipakai, "versi": t["versi"],
            "sumber": sumber, "belum_berlaku": t.get("belum_berlaku") or [], "rincian": sas.bagi_fifo(sumber, dipakai) if dipakai > EPS else [],
            "nota_debit": nd, "ruang_nota": ruang, "ditahan": await cbs.potongan_ditahan(supplier_id, ent, lg, cb_id)}


def _dilewati(jenis: str, usulan: float, nominal: float, sumber: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """PP-13 — bagian usulan yang tidak dipotongkan: `[{jenis, amount, nomor}]`, kosong bila semuanya dipotong."""
    kurang = _r(usulan - nominal)
    return [{"jenis": jenis, "amount": kurang, "nomor": ", ".join(x.get("nomor") or "" for x in sumber if x.get("nomor"))}] if kurang > EPS else []


def teks_dilewati(dilewati: List[Dict[str, Any]], alasan: str = "") -> str:
    """"Tidak dipotong nota debit Rp 400.000 (DN-1) dan uang muka Rp 1.000.000 (UMP-1). Alasan: …"; "" bila tidak ada yang dilewati."""
    if not dilewati:
        return ""
    bagian = " dan ".join(f"{'nota debit' if x['jenis'] == 'nota_debit' else 'uang muka'} {rupiah(x['amount'])}" + (f" ({x['nomor']})" if x.get("nomor") else "")
                          for x in dilewati)
    return f"Tidak dipotong {bagian}." + (f" Alasan: {alasan}" if alasan else "")


def _periksa_nota(u: Dict[str, Any], dipilih: Optional[float]) -> Dict[str, Any]:
    """PERIKSA potongan nota debit pilihan pembayar terhadap batasnya. → `{nominal, usulan, tersedia, sumber}`."""
    from services import nota_debit_service as nds
    nd = u["nota_debit"]
    nominal, batas = nd["dipakai"], _r(min(nd["tersedia"], u["ruang_nota"]))
    if dipilih is not None and nominal > batas + EPS:
        nanti = ", ".join(x["nomor"] for x in nd["belum_berlaku"])
        raise ApPaymentError(f"Potongan nota debit {rupiah(nominal)} melebihi yang bisa dipakai ({rupiah(batas)}: nota debit tersedia "
                             f"{rupiah(nd['tersedia'])}, sisa sesudah kas {rupiah(u['ruang_nota'])})."
                             + (f" Nota {nanti} baru disetujui sesudah tanggal bayar ini." if nanti else ""), 400)
    return {"nominal": nominal, "usulan": nd["usulan"], "tersedia": nd["tersedia"], "sumber": nds.bagi(nd["sumber"], nominal)}


async def _rencana_potongan(dok: Dict[str, Any], amount: float, potongan: Optional[float], alasan: str, paid_at: str = "",
                            nota: Optional[float] = None, *, kontrabon: bool = False) -> Dict[str, Any]:
    """PERIKSA potongan (tanpa tulisan). Tanpa isian → usulannya, sejauh kasnya menyisakan ruang. Dengan isian: 0 ≤ potongan ≤ min(tersedia,
    sisa − kas). Lebih kecil dari usulan, karena diturunkan ATAU karena kasnya diisi penuh → alasan wajib (≥ 5 huruf); yang dilewati dan
    alasannya ikut ke riwayat bayar dan linimasa (`dilewati`, `alasan`)."""
    from services import supplier_advance_service as sas
    from services import tanggal_hutang as _th
    from services.book_date import tanggal_buku
    tgl = _th.tanggal(paid_at) or tanggal_buku()
    u = await (usulan_kontrabon if kontrabon else usulan_potongan)(dok, amount, tgl, nota)
    nd, alasan = _periksa_nota(u, nota), (alasan or "").strip()
    nominal = u["dipakai"] if potongan is None else _r(potongan)
    batas = _r(min(u["tersedia"], u["ruang"]))
    if nominal < 0:
        raise ApPaymentError("Potongan uang muka tidak boleh negatif.", 400)
    if nominal > batas + EPS and u["belum_berlaku"] and nominal > u["tersedia"] + EPS:
        raise ApPaymentError(_th.pesan_uang_muka_belum_ada(u["belum_berlaku"], tgl), 400)
    if nominal > batas + EPS:
        raise ApPaymentError(
            f"Potongan uang muka {rupiah(nominal)} melebihi yang bisa dipakai ({rupiah(batas)}: uang muka tersedia "
            f"{rupiah(u['tersedia'])}, sisa tagihan sesudah kas {rupiah(u['ruang'])}).", 400)
    dilewati = _dilewati("nota_debit", nd["usulan"], nd["nominal"], u["nota_debit"]["sumber"]) + _dilewati("uang_muka", u["usulan"], nominal, u["sumber"])
    if dilewati and len(alasan) < 5:
        raise ApPaymentError(f"{teks_dilewati(dilewati)} Kurangi uang yang dibayar supaya dipotong, atau tulis alasannya (min. 5 karakter).", 400)
    return {"nominal": nominal, "usulan": u["usulan"], "tersedia": u["tersedia"], "ledger": u["ledger"], "pihak_id": u["pihak_id"], "versi": u["versi"],
            "sumber": sas.bagi_fifo(u["sumber"], nominal) if nominal > EPS else [], "alasan": alasan if dilewati else "", "dilewati": dilewati, "nota": nd}


async def potong_saat_faktur(bill_id: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """G5-B (O9-3; telusur N9-07 "uang muka dipotongkan saat faktur") — sesudah faktur jasa mitra makloon dicocokkan
    (tagihan jasa `posted`, hutang lahir), uang muka mitra itu di PT tagihan (kolam usaha) dipotong OTOMATIS sebesar
    min(tersedia, sisa tagihan) bila `finance.potong_uang_muka_pemasok` PT ya. Tanpa kas.

    Kontrak `02` §1: PERIKSA jurnal potongan (tanpa tulisan) → KLAIM tagihan (saga, status `posted`) → NIAT pemakaian
    `faktur_makloon` (id tetap `umf_<tagihan>`, kunci kolam bersyarat versi) → EFEK pelunasan non-kas
    `uang_muka:deduction` (tulisan bersyarat sisa) → pemakaian diterapkan → kunci dilepas → JURNAL tahan-gagal.
    Tidak menggagalkan pencocokan faktur: periode/akun ditolak, kunci kolam berubah, atau tagihan sedang dibayar →
    `{"dilewati": kalimat}` (catatan linimasa tagihan) dan potongan menyusul otomatis saat tagihan dibayar. Panggilan
    ulang = satu pemakaian, satu jurnal."""
    from pymongo import ReturnDocument
    from services import atomic_claim as _saga
    from services import gl_service as gl
    from services import niat
    from services import supplier_advance_service as _sas
    from services import uang_muka_pemakaian_service as _ump
    from services.vendor_bill_service import bill_financials
    pid = f"umf_{bill_id}"
    lama = await _ump.ambil(pid)
    if lama and lama.get("status") == "diterapkan":
        await _ump.jurnal(pid)
        return await _ump.ambil(pid)
    pay_id = f"pay_{pid}"

    async def tuntaskan(b: Dict[str, Any]) -> None:
        """Pelunasannya sudah ada di tagihan `b`: status tagihan dan pemakaiannya menyusul (aman diulang)."""
        if _r(b.get("amount_paid")) + EPS >= _r(bill_financials(b)["grand_total"]):
            await db.vendor_bills.update_one({"id": bill_id, "status": "posted"}, {"$set": {"status": "paid"}})
        await _ump.terapkan(pid)
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
    if lama and lama.get("status") == "dipesan" and any(p.get("id") == pay_id for p in (bill or {}).get("payments") or []):
        await tuntaskan(bill)   # G7-T3 — prosesnya mati di antara pelunasan dan pemakaiannya
        await _ump.jurnal(pid)
        return await _ump.ambil(pid)
    if not bill or bill.get("status") != "posted":
        return None
    u = await usulan_potongan(bill, 0.0)
    nominal = _r(lama["nominal"]) if lama and lama.get("status") == "dipesan" else u["usulan"]
    if nominal <= EPS:
        return None

    async def lewati(sebab: str) -> Dict[str, Any]:
        kalimat = (f"Uang muka mitra belum dipotong saat faktur: {sebab} Potongan diusulkan lagi saat tagihan ini "
                   "dibayar.")
        await db.vendor_bills.update_one({"id": bill_id}, {"$push": {"timeline": timeline_entry(
            "uang_muka_dilewati", "Potong uang muka dilewati", actor.get("name", ""), kalimat)}})
        return {"dilewati": kalimat}
    sumber = lama["sumber"] if lama and lama.get("status") == "dipesan" else _sas.bagi_fifo(u["sumber"], nominal)
    # G1-I (X1-08) — faktur mitra bisa bertanggal sebelum dicocokkan / sebelum uang mukanya dibayar.
    from services import tanggal_hutang as _th
    dipakai = {x["id"] for x in sumber}
    tgl_potong = _th.tanggal_potong_faktur(bill, (await _th.tanggal_hutang([bill])).get(bill_id) or "",
                                           [x for x in u["sumber"] if x["id"] in dipakai])
    pem = {"id": pid, "entity_id": bill.get("entity_id") or DEFAULT_ENTITY_ID, "pihak_id": bill.get("supplier_id", ""),
           "pihak_nama": bill.get("supplier_name") or bill.get("makloon_name") or "", "ledger": u["ledger"],
           "pintu": "faktur_makloon", "dokumen_jenis": "vendor_bill", "dokumen_id": bill_id,
           "dokumen_nomor": bill.get("bill_number", ""), "nominal": nominal, "sumber": sumber,
           "tanggal": (lama or {}).get("tanggal") or tgl_potong or now_iso()}
    try:
        await gl.post_uang_muka_pemakaian(pem, dry_run=True)
    except (gl.ClosedPeriodError, gl.JournalValidationError) as exc:
        return await lewati(f"{exc}.")
    try:
        klaim = await _saga.claim("vendor_bills", bill_id, "potong_uang_muka_faktur", precondition={"status": "posted"},
                                  actor=actor.get("name", ""), niat={"pelaku": niat.pelaku(actor)})
    except HTTPException:
        return await lewati("tagihan sedang diproses pintu lain.")
    token = klaim[_saga.LOCK]["token"]
    try:
        try:
            await _ump.pesan(pid=pid, entity_id=pem["entity_id"], pihak_id=pem["pihak_id"],
                             pihak_nama=pem["pihak_nama"], ledger=pem["ledger"], pintu="faktur_makloon",
                             dokumen_jenis="vendor_bill", dokumen_id=bill_id, dokumen_nomor=pem["dokumen_nomor"],
                             nominal=nominal, sumber=sumber, versi=u["versi"], actor=actor, tanggal=pem["tanggal"])
        except _ump.UangMukaBerubah:
            return await lewati("uang mukanya baru saja dipakai dokumen lain.")
        entry = {"id": pay_id, "amount": nominal, "method": "uang_muka:deduction", "cash_txn_id": "",
                 "cash_txn_number": "", "cash_type": "", "pemakaian_id": pid, "paid_by": actor.get("name", ""),
                 "paid_at": now_iso(), "notes": "Dipotong uang muka mitra saat faktur jasa dicocokkan · "
                 + ", ".join(x.get("nomor") or "" for x in sumber)}
        res = await db.vendor_bills.find_one_and_update(
            {"id": bill_id, "status": "posted", "payments.id": {"$ne": pay_id},
             "$expr": {"$lte": [{"$add": [{"$ifNull": ["$amount_paid", 0]}, nominal]},
                                {"$add": [{"$ifNull": ["$grand_total", 0]}, EPS]}]}},
            {"$inc": {"amount_paid": nominal}, "$set": {"updated_at": now_iso()},
             "$push": {"payments": entry, "timeline": timeline_entry(
                 "paid", "Dipotong uang muka mitra", actor.get("name", ""), f"{rupiah(nominal)} · faktur jasa")}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if res is None and not await db.vendor_bills.find_one({"id": bill_id, "payments.id": pay_id}, {"_id": 1}):
            await _ump.batal(pid, "sisa tagihan berubah sebelum potongan diterapkan")
            return await lewati("sisa tagihan baru saja berubah.")
        await tuntaskan(res or await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}))
    finally:
        await _saga.release("vendor_bills", bill_id, token)
    await _ump.jurnal(pid)
    return await _ump.ambil(pid)


async def lanjutkan_potong_faktur(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `potong_uang_muka_faktur`."""
    from services import niat
    return await niat.teruskan("vendor_bills", doc, "potong_uang_muka_faktur",
                               lambda b, n: potong_saat_faktur(b["id"], n["pelaku"]))


def _pemakaian_niat(bill: Dict[str, Any], pot: Dict[str, Any], iid: str, paid_at: str) -> Dict[str, Any]:
    """Bentuk pemakaian (untuk PERIKSA jurnal dan sisip NIAT) — id tetap dari niat bayar."""
    return {"id": f"ump_{_h(iid)}", "entity_id": bill.get("entity_id") or DEFAULT_ENTITY_ID,
            "pihak_id": pot["pihak_id"], "pihak_nama": bill.get("supplier_name", ""), "ledger": pot["ledger"],
            "pintu": "bayar_tagihan", "dokumen_jenis": "vendor_bill", "dokumen_id": bill["id"],
            "dokumen_nomor": bill.get("bill_number", ""), "nominal": pot["nominal"], "sumber": pot["sumber"],
            "tanggal": paid_at or now_iso()}


async def _plan_vendor_bill(bill: Dict[str, Any], amount: Optional[float], paid_at: str, bank_account_id: str,
                            method: str, variance: Optional[Dict[str, Any]], iid: str,
                            actor: Dict[str, Any], potongan: Optional[float] = None,
                            alasan_potongan: str = "", nota: Optional[float] = None) -> Dict[str, Any]:
    from services import contra_bon_service as cbs
    from services import payment_variance_service as pvs
    from services.bank_service import account_cash_type
    from services.vendor_bill_service import bill_financials
    if bill.get("status") != "posted":
        raise ApPaymentError(f"Bill status '{bill.get('status')}' belum bisa dibayar (harus posted).", 400)
    amount = _r(amount)
    if amount < 0:
        raise ApPaymentError("Nominal pembayaran tidak boleh negatif.", 400)
    holder = await cbs.active_holder_of(bill["id"])
    if holder:
        raise ApPaymentError(
            f"Tagihan {bill.get('bill_number')} sedang dipegang kontrabon {holder.get('number')} "
            f"({cbs.STATUS_LABEL.get(holder.get('status'), holder.get('status'))}). Bayar lewat kontrabon itu, "
            f"atau {cbs.cara_lepas(holder)}.", 409)
    fin = bill_financials(bill)
    # G5-B — potongan uang muka (kas tetap `amount`; potongan mengisi sisa tagihan sesudah kas).
    pot = await _rencana_potongan(bill, amount, potongan, alasan_potongan, paid_at, nota)
    nd, nom_um = pot["nota"], pot["nominal"]
    nom_pot = _r(nom_um + nd["nominal"])
    if amount <= EPS and nom_pot <= EPS:
        raise ApPaymentError("Nominal pembayaran harus > 0", 400)
    assessment = await pvs.assess_bill(bill, _r(amount + nom_pot))
    over = _r(max(0.0, amount + nom_pot - fin["outstanding"]))
    # G5-B (VB-4, rancangan vendor biaya §5.3) — lebih bayar tagihan biaya kini menjadi uang muka vendor biaya (1-1420)
    # lewat keputusan selisih bayar yang sama; akunnya dari potret `ap_ledger` tagihan (`akun_uang_muka_vendor`), tidak
    # pernah ke uang muka pemasok produk (dulu ditolak 400 sampai VB-4, G4-C §11.9).
    if over > EPS:
        kind_ok = str((variance or {}).get("kind") or "") in ("ap_advance",)
        if assessment["direction"] != pvs.DIR_ROUNDING and not kind_ok:
            # Pelatihan 18 Nov (uji variasi V5) — nominal ditulis rupiah (dulu "Pembayaran (2000000.0) melebihi sisa
            # hutang (1864800.0)").
            raise ApPaymentError(
                f"Pembayaran {rupiah(amount)} melebihi sisa hutang {rupiah(fin['outstanding'])}. Bila memang ingin "
                "membayar lebih, pilih keputusan 'Kelebihan jadi uang muka supplier' (selisih pembayaran).", 400)
    applied = _r(min(amount, fin["outstanding"] - nom_pot))
    ent = bill.get("entity_id") or DEFAULT_ENTITY_ID
    h = _h(iid)
    pemakaian = _pemakaian_niat(bill, pot, iid, paid_at) if nom_um > EPS else None
    nota_id = f"ndp_{h}" if nd["nominal"] > EPS else ""
    dasar = {"bill_id": bill["id"], "bill_number": bill.get("bill_number", ""), "applied_at": None}
    alok = []   # non-kas dulu: nota debit, uang muka, lalu kas (pola kontrabon: potongan dulu)
    if nota_id:
        alok.append({**dasar, "amount": nd["nominal"], "source": "nota_debit", "payment_entry_id": f"pay_{h}_nd", "nota_pemakaian_id": nota_id})
    if pemakaian:
        alok.append({**dasar, "amount": nom_um, "source": "uang_muka", "payment_entry_id": f"pay_{h}_um", "pemakaian_id": pemakaian["id"]})
    if amount <= EPS:   # G5-B — bayar dengan potongan saja: tanpa kas, tanpa rekening
        await _preflight([], [], None, pemakaian)
        return {"entity_id": ent, "amount": 0.0, "advance_amount": 0.0, "deduction_total": nom_pot,
                "cash_type": "", "acc": {}, "cash": None, "advance": None, "allocations": alok,
                "deductions": [], "assessment": assessment, "target_number": bill.get("bill_number", ""),
                "precondition": {"status": "posted"}, "potongan": pot, "pemakaian": pemakaian, "nota_id": nota_id}
    acc = await _check_account(bank_account_id, ent)
    cash_type = account_cash_type(acc)
    cash = _cash_doc(cid=f"cash_{h}", number="", ref_type="vendor_bill", ref_id=bill["id"],
                     ref_number=bill.get("bill_number", ""), amount=applied, entity_id=ent, acc=acc,
                     cash_type=cash_type, paid_at=paid_at, category="pembelian",
                     description=f"Pembayaran {bill.get('bill_number')} — {bill.get('supplier_name', '')} ({method})",
                     counterparty=bill.get("supplier_name", ""), intent_id=iid, actor=actor)
    adv = None
    if over > EPS:
        adv = _cash_doc(cid=f"cash_{h}a", number="", ref_type="ap_advance", ref_id=bill["id"],
                        ref_number=bill.get("bill_number", ""), amount=over, entity_id=ent, acc=acc,
                        cash_type=cash_type, paid_at=paid_at, category="uang muka supplier",
                        description=(f"Kelebihan bayar {bill.get('bill_number')} — {bill.get('supplier_name', '')} "
                                     "menjadi uang muka"),
                        counterparty=bill.get("supplier_name", ""), intent_id=iid, actor=actor)
    await _preflight([c for c in (cash, adv) if c and c["amount"] > EPS], [], None, pemakaian)
    if applied > EPS:
        alok.append({**dasar, "amount": applied, "source": "cash", "payment_entry_id": f"pay_{h}_1"})
    return {"entity_id": ent, "amount": applied, "advance_amount": over if adv else 0.0, "deduction_total": nom_pot,
            "cash_type": cash_type, "acc": acc, "cash": cash if applied > EPS else None, "advance": adv,
            "allocations": alok, "deductions": [], "assessment": assessment,
            "target_number": bill.get("bill_number", ""), "precondition": {"status": "posted"}, "potongan": pot,
            "pemakaian": pemakaian, "nota_id": nota_id}


def cb_payable_statuses(pol: Dict[str, Any]) -> Tuple[str, ...]:
    """Status kontrabon yang boleh dibayar menurut kebijakan PT (`contra_bon_service.policy`). S5 (pelatihan 18 Nov) —
    satu definisi untuk pintu bayar ini dan Hutang per Pemasok (`ap_party_service`), yang menyalakan tombol Bayar."""
    if pol.get("block_pay_before_approval"):
        return ("approved", "scheduled_payment")
    return ("verified", "approved", "scheduled_payment")


async def _plan_contra_bon(cb: Dict[str, Any], amount: Optional[float], paid_at: str, bank_account_id: str,
                           method: str, iid: str, actor: Dict[str, Any], potongan: Optional[float] = None,
                           alasan_potongan: str = "", nota: Optional[float] = None) -> Dict[str, Any]:
    from services import contra_bon_service as cbs
    from services import payment_variance_service as pvs
    from services.bank_service import account_cash_type
    pol = await cbs.policy(cb.get("entity_id", ""))
    allowed = cb_payable_statuses(pol)
    if cb["status"] not in allowed:
        raise ApPaymentError(
            f"Kontrabon berstatus '{cbs.STATUS_LABEL.get(cb['status'], cb['status'])}' belum bisa dibayar. "
            + ("Wajib disetujui lebih dulu (kebijakan Pusat Pengaturan)." if pol["block_pay_before_approval"]
               else "Verifikasi 3-way match dulu."), 400)
    if cb["status"] == "verified" and cb.get("naik_sesudah_disetujui"):   # PP-13 — juga di PT yang membolehkan bayar sebelum disetujui
        raise ApPaymentError(f"Nilai bersih kontrabon {cb.get('number') or ''} naik sesudah disetujui. Setujui lagi dulu, baru dibayar.", 409)
    stored_outstanding = (cb.get("totals") or {}).get("outstanding")
    cbs.recompute(cb)
    outstanding = cb["totals"]["outstanding"]
    # PP-13 (PG-519) — uang muka dan nota debit yang belum menjadi potongan kontrabon ini ditawarkan juga saat dibayar. Kas tidak diisi =
    # sisa sesudah potongannya; kas diisi (mutasi bank) = potongan hanya mengisi sisanya, sama dengan bayar tagihan langsung.
    # Dinilai SEKALI: potongan yang diambil orang lain sesudahnya kalah saat dipesan (409), bukan diam-diam menjadi bayar sebagian.
    kosong = amount in (None, "")
    amount = _r(amount)
    if amount < 0:
        raise ApPaymentError("Nominal pembayaran tidak boleh negatif.", 400)
    toleransi = float((await pvs.variance_policy(cb.get("entity_id") or DEFAULT_ENTITY_ID))["ap_tolerance"] or 0)
    if amount > outstanding + max(EPS, toleransi):
        raise ApPaymentError(f"Nominal {rupiah(amount)} melebihi sisa bersih kontrabon ({rupiah(outstanding)}).", 400)
    pot = await _rencana_potongan(cb, amount, potongan, alasan_potongan, paid_at, nota, kontrabon=True)
    if kosong:
        amount = _r(outstanding - pot["nominal"] - pot["nota"]["nominal"])
    # PP-13 (PG-522) — selisih receh berlaku sama dengan bayar tagihan langsung: batasnya toleransi selisih bayar pemasok.
    lebih = _r(amount - outstanding)
    lebih = lebih if lebih > EPS else 0.0
    if lebih:   # PP-13 — receh pun tidak membuat uang yang keluar melewati batas satu orang
        try:
            await cbs.tolak_bila_kas_melewati_batas(cb, _r(cb["totals"]["paid_total"] + amount), actor)
        except cbs.ContraBonConflict as exc:
            raise ApPaymentError(str(exc), 409) from exc
    amount = _r(amount - lebih)
    baru = [cbs.potongan_bayar(jenis, x, ded_id=f"cbd_{_h(iid)}_{jenis[:2]}{i}", actor=actor, sesudah=cbs.potongan_sudah_diterapkan(cb), intent_id=iid)
            for jenis, sumber in (("nota_debit", pot["nota"]["sumber"]), ("uang_muka", pot["sumber"])) for i, x in enumerate(sumber)]
    nom_pot = _r(sum(d["amount"] for d in baru))
    if amount <= EPS and nom_pot <= EPS and outstanding > EPS:
        raise ApPaymentError("Nominal pembayaran harus lebih besar dari nol.", 400)
    # NB-1 (perbaikan G4 putaran susulan) — "pembayaran pertama" = tahap potongan belum ditutup (penanda
    # `potongan_diterapkan` / jejak kontrabon lama), bukan "daftar pembayaran kosong": sesudah batal bayar, bayar ulang
    # hanya melunasi sisa bersih tanpa menerapkan potongan lagi.
    first = not cbs.potongan_sudah_diterapkan(cb)
    deductions = []
    ded_total = 0.0
    for d in [*((cb.get("deductions") or []) if first else []), *baru]:
        amt = _r(d.get("amount"))
        ded_total = _r(ded_total + amt)
        deductions.append({"deduction_id": d["id"], "kind": d.get("kind", ""), "amount": amt,
                           "posts_gl": bool(d.get("posts_gl")), "journal_id": "",
                           "label": f"{cb.get('number')} · {d.get('ref_number') or d.get('label', '')}"})
    if first:   # G1-I (X1-08) — uang muka yang dipotongkan harus sudah dibayar pada tanggal bayar ini
        from services import tanggal_hutang as _th
        if tolak := await _th.alasan_tolak_potongan_kontrabon(cb.get("deductions") or [], paid_at):
            raise ApPaymentError(tolak, 409)
    # Rencana alokasi: potongan dulu, lalu kas — urutan faktur seperti di dokumen (sama dengan perilaku lama).
    h = _h(iid)
    room = {b["bill_id"]: _r(_r(b.get("applied_amount")) - _r(b.get("settled_amount"))) for b in cb.get("bills", [])}
    allocations: List[Dict[str, Any]] = []
    bills_db = {b["id"]: b async for b in db.vendor_bills.find(
        {"id": {"$in": [b["bill_id"] for b in cb.get("bills", [])]}}, {"_id": 0})}
    extra_paid: Dict[str, float] = {}
    # PP-13 (PG-521) — satu pelunasan per potongan, supaya satu potongan yang salah bisa ditarik tanpa menyentuh yang lain.
    for source, total, ded_id in (*(("deduction", d["amount"], d["deduction_id"]) for d in deductions), ("cash", amount, "")):
        left = _r(total)
        for b in cb.get("bills", []):
            if left <= EPS:
                break
            take = _r(min(room[b["bill_id"]], left))
            if take <= EPS:
                continue
            bill = bills_db.get(b["bill_id"])
            if not bill:
                raise ApPaymentError(f"Tagihan {b.get('bill_number')} di kontrabon ini tidak ditemukan.", 400)
            if bill.get("status") not in ("posted", "paid"):
                raise ApPaymentError(
                    f"Tagihan {bill.get('bill_number')} berstatus '{bill.get('status')}' — tidak bisa dilunasi lewat "
                    "kontrabon. Perbarui daftar faktur kontrabon.", 400)
            paid_after = _r(_r(bill.get("amount_paid")) + extra_paid.get(b["bill_id"], 0) + take)
            if paid_after > _r(bill.get("grand_total")) + EPS:
                raise ApPaymentError(
                    f"Pelunasan {bill.get('bill_number')} melebihi sisa hutang atau tagihan baru berubah. Muat ulang.", 409)
            extra_paid[b["bill_id"]] = _r(extra_paid.get(b["bill_id"], 0) + take)
            room[b["bill_id"]] = _r(room[b["bill_id"]] - take)
            left = _r(left - take)
            allocations.append({"bill_id": b["bill_id"], "bill_number": b.get("bill_number", ""), "amount": take,
                                "source": source, "payment_entry_id": f"pay_{h}_{len(allocations) + 1}",
                                "applied_at": None, **({"deduction_id": ded_id} if ded_id else {})})
        if left > EPS:
            raise ApPaymentError(f"Sisa {rupiah(left)} tidak bisa dialokasikan — nilai yang dibayar melebihi sisa "
                                 "tagihan di kontrabon ini.", 400)
    ent = cb.get("entity_id") or DEFAULT_ENTITY_ID
    cash = acc = None
    cash_type = ""
    if amount > EPS:
        acc = await _check_account(bank_account_id, ent)
        cash_type = account_cash_type(acc)
        cash = _cash_doc(cid=f"cash_{h}", number="", ref_type="contra_bon", ref_id=cb["id"],
                         ref_number=cb.get("number", ""), amount=amount, entity_id=ent, acc=acc, cash_type=cash_type,
                         paid_at=paid_at, category="pembelian",
                         description=(f"Pembayaran kontrabon {cb.get('number')} — {cb.get('supplier_name', '')} "
                                      f"({len(cb.get('bills') or [])} faktur, {method or 'transfer'})"),
                         counterparty=cb.get("supplier_name", ""), intent_id=iid, actor=actor)
    # Sisa receh: ditutup per tagihan yang seluruh sisanya ada di kontrabon ini. Kelebihan receh: uang muka, pada tagihan terakhirnya.
    receh = {bid: r for bid, r in room.items() if r > EPS}
    seluruhnya = all(_r(bills_db[bid].get("grand_total")) - _r(bills_db[bid].get("amount_paid")) - extra_paid.get(bid, 0) <= r + EPS for bid, r in receh.items())
    selisih, adv = None, None
    if receh and seluruhnya and _r(sum(receh.values())) <= toleransi + EPS:
        selisih = {"side": "ap", "direction": pvs.DIR_ROUNDING, "delta": -_r(sum(receh.values())), "tagihan": sorted(receh)}
    elif lebih > EPS and acc:
        ujung = bills_db[cb["bills"][-1]["bill_id"]]
        adv = _cash_doc(cid=f"cash_{h}a", number="", ref_type="ap_advance", ref_id=ujung["id"], ref_number=ujung.get("bill_number", ""), amount=lebih,
                        entity_id=ent, acc=acc, cash_type=cash_type, paid_at=paid_at, category="uang muka supplier",
                        description=f"Kelebihan bayar kontrabon {cb.get('number')} — {cb.get('supplier_name', '')} menjadi uang muka",
                        counterparty=cb.get("supplier_name", ""), intent_id=iid, actor=actor)
        selisih = {"side": "ap", "direction": pvs.DIR_ROUNDING, "delta": lebih, "tagihan": [ujung["id"]]}
    await _preflight([c for c in (cash, adv) if c], deductions, cb, paid_at=paid_at)
    pre = {"status": cb["status"]}
    if stored_outstanding is not None:
        pre["totals.outstanding"] = stored_outstanding
    return {"entity_id": ent, "amount": amount, "advance_amount": lebih if adv else 0.0, "deduction_total": ded_total,
            "cash_type": cash_type, "acc": acc or {}, "cash": cash, "advance": adv, "allocations": allocations,
            "deductions": deductions, "assessment": selisih, "target_number": cb.get("number", ""),
            "precondition": pre, "potongan": pot if nom_pot > EPS or pot["dilewati"] else {}, "potongan_baru": baru, "versi_uang_muka": pot["versi"]}


# ═════════════════════════════════════════════════════════════════════════════
#  Pintu utama
# ═════════════════════════════════════════════════════════════════════════════
#: Izin membayar tiap pintu (yang bisa menggantikan pembayarnya).
IZIN_BAYAR = {"contra_bon": (("contra_bon", "pay"),), "vendor_bill": (("vendor_bill", "pay"),), "biaya": (("expense_bill", "pay"),)}


async def _orang_kedua(kind: str, doc: Dict[str, Any], plan: Dict[str, Any], actor: Dict[str, Any], iid: str, bank_line_id: str) -> None:
    """PP-14 — aturan orang kedua bayar hutang untuk SEMUA pintunya (tagihan langsung, beberapa sekaligus, kontrabon, mutasi bank, Tanya KN):
    yang membayar bukan yang mengesahkan. Kelebihan bayar menjadi uang muka pemasok, jadi ikut aturan uang muka."""
    from services import uang_keluar as uk
    ent, cbn = plan["entity_id"], kind == "contra_bon"
    kas = _r(_r(plan["amount"]) + _r(plan["advance_amount"]))
    if cbn:
        dibayar, pengaju, sebab = _r((doc.get("totals") or {}).get("paid_total")), [doc.get("approved_by_id") or doc.get("approved_by")], "Anda yang menyetujui kontrabonnya"
    else:
        dibayar = _r(doc.get("amount_paid"))
        pengaju = [doc.get("approved_by_id") or doc.get("approved_by") or doc.get("created_by_id") or doc.get("created_by")]
        sebab = "Anda yang mencatat atau menyetujui tagihannya"
    izin = IZIN_BAYAR["biaya" if doc.get("ap_ledger") == "biaya" and not cbn else kind]
    lebih = _r(plan["advance_amount"])
    if lebih > EPS and (plan["assessment"] or {}).get("direction") != "rounding":
        # Dari mutasi, uangnya sudah keluar dari bank: cukup orang selain pembuat tagihannya yang mencatat.
        await uk.periksa("uang_muka_pemasok_langsung", doc, actor, entity_id=ent, nominal=lebih, pengaju=pengaju if bank_line_id else [actor.get("id"), actor.get("name")],
                         sebab=(f"{rupiah(lebih)} di atas sisa tagihannya menjadi uang muka pemasok" + (", dan tagihannya Anda yang mencatat" if bank_line_id else "") +
                                ". Bayar sebesar sisanya, lalu ajukan kelebihannya lewat Uang Muka Pemasok"),
                         izin=(("expense_bill" if doc.get("ap_ledger") == "biaya" else "supplier_prepayment", "approve"),))
    await uk.periksa("bayar_hutang", doc, actor, entity_id=ent, nominal=_r(dibayar + kas), nominal_kini=kas, pengaju=pengaju, sebab=sebab, izin=izin,
                     pihak=doc.get("supplier_id") or "", kunci=iid,
                     rujukan=[("cash_transactions", {"payment_intent_id": iid, "status": {"$ne": "void"}}),
                              ("ap_payment_intents", {"id": iid, "status": {"$nin": ["done", "cancelled"]}})],
                     batal=[("cash_transactions", {"payment_intent_id": iid, "status": "void"})])


async def pay_payable(*, kind: str, target_id: str, actor: Dict[str, Any], amount: Optional[float],
                      paid_at: str = "", bank_account_id: str = "", method: str = "transfer", notes: str = "",
                      idempotency_key: str = "", bank_line_id: str = "",
                      variance: Optional[Dict[str, Any]] = None, potongan_uang_muka: Optional[float] = None,
                      alasan_potongan: str = "", potongan_nota_debit: Optional[float] = None) -> Dict[str, Any]:
    if kind not in KINDS:
        raise ApPaymentError(f"Jenis dokumen tidak dikenal: {kind}", 400)
    await pagar_dari_mutasi(kind, target_id, bank_line_id)   # G6-C putaran perbaikan 1 (RB-2)
    key = idempotency_key or (f"bank_line:{bank_line_id}" if bank_line_id else "") or new_id("acak")
    iid = intent_id_for(kind, target_id, key)
    req_hash = _request_hash(amount, paid_at, bank_account_id, method, potongan_uang_muka, alasan_potongan, potongan_nota_debit)
    existing = await db[COLL].find_one({"id": iid}, {"_id": 0})
    if existing:
        if existing.get("request_hash") != req_hash:
            raise ApPaymentError("Permintaan ini memakai kunci yang sama dengan pembayaran lain yang isinya berbeda. "
                                 "Muat ulang lalu ulangi.", 409)
        if existing["status"] == "done":
            return await _result(existing, replayed=True)
        if existing["status"] == "cancelled":
            raise ApPaymentError("Pembayaran dengan kunci ini sudah dibatalkan. Muat ulang lalu ulangi.", 409)
        return await _run(existing, actor)
    other = await pending_for(kind, target_id)
    if other:
        raise ApPaymentError(
            f"Masih ada pembayaran {rupiah(other.get('amount', 0))} untuk dokumen ini yang belum selesai diproses. "
            "Lanjutkan pembayaran itu dulu.", 409, code="AP_PAYMENT_PENDING", intent_id=other["id"])

    doc = await _target(kind, target_id)
    # G6-A T2 + G1-I (X1-08) — tidak ada tagihan (barang, biaya, jasa makloon) yang dibayar sebelum hutangnya dibukukan.
    from services import tanggal_hutang as _th
    tagihan = [doc] if kind == "vendor_bill" else [b async for b in db.vendor_bills.find(
        {"id": {"$in": [x.get("bill_id") for x in doc.get("bills") or []]}}, _th.KOLOM)]
    if tolak := await _th.alasan_tolak_tanggal_bayar(tagihan, paid_at):
        raise ApPaymentError(tolak, 409)
    # PM-T1 — cara bayar dari daftar induk (kata lama → kode kanonik; tak dikenal / nonaktif → 400) sebelum niat lahir.
    from services import payment_method_service as _pms
    try:
        method = (await _pms.wajib(doc.get("entity_id") or "", method or "transfer", arah="keluar"))["code"]
    except _pms.CaraBayarError as exc:
        raise ApPaymentError(str(exc), 400) from exc
    if kind == "vendor_bill":
        plan = await _plan_vendor_bill(doc, amount, paid_at, bank_account_id, method, variance, iid, actor,
                                       potongan_uang_muka, alasan_potongan, potongan_nota_debit)
    else:
        plan = await _plan_contra_bon(doc, amount, paid_at, bank_account_id, method, iid, actor, potongan_uang_muka, alasan_potongan,
                                      potongan_nota_debit)
    if _r(((plan.get("potongan") or {}).get("nota") or {}).get("nominal")) > EPS:
        from services.nota_debit_service import periksa_bulan_potong
        try:
            await periksa_bulan_potong(plan["entity_id"], paid_at)
        except HTTPException as exc:
            raise ApPaymentError(str(exc.detail), exc.status_code) from exc
    await _id_pesanan_baru(plan)

    await _orang_kedua(kind, doc, plan, actor, iid, bank_line_id)   # PP-14 — sesudah semua pemeriksaan, sebelum tulisan pertama
    # 2. NIAT — klaim dokumen sasaran lalu sisip niat
    from services import atomic_claim as _saga
    from services import niat
    coll, action = KINDS[kind]
    try:
        claimed = await _saga.claim(coll, target_id, action, precondition=plan["precondition"], actor=actor.get("name", ""),
                                    niat={"intent_id": iid, "pemakaian_id": (plan.get("pemakaian") or {}).get("id", ""),
                                          "nota_id": plan.get("nota_id", ""), "potongan_baru": [d["id"] for d in plan.get("potongan_baru") or []],
                                          "pelaku": niat.pelaku(actor)})
    except HTTPException as exc:
        msg = exc.detail.get("message") if isinstance(exc.detail, dict) else str(exc.detail)
        raise ApPaymentError(msg, 409) from exc
    token = claimed[_saga.LOCK]["token"]
    if kind == "vendor_bill":   # P1-F (R1-16) — kontrabon yang terbit di sela pemeriksaan dan penguncian
        from services import contra_bon_service as _cbs
        pemegang = await _cbs.active_holder_of(target_id)
        if pemegang:
            await _saga.release(coll, target_id, token)
            raise ApPaymentError(f"Tagihan {plan['target_number']} baru saja dimasukkan ke kontrabon {pemegang.get('number')}. Bayar lewat "
                                 f"kontrabon itu, atau {_cbs.cara_lepas(pemegang)}.", 409)
    ent = plan["entity_id"]
    cash, adv = plan["cash"], plan["advance"]
    # G5-B — NIAT pemakaian uang muka SESUDAH tagihan diklaim: tulisan bersyarat versi kunci kolam yang dibaca saat
    # menilai (kalah balapan → 409, tidak ada uang yang bergerak).
    pemakaian = plan.get("pemakaian")
    if pemakaian:
        from services import uang_muka_pemakaian_service as _ump
        pot = plan["potongan"]
        try:
            await _ump.pesan(pid=pemakaian["id"], entity_id=ent, pihak_id=pemakaian["pihak_id"],
                             pihak_nama=pemakaian["pihak_nama"], ledger=pemakaian["ledger"], pintu="bayar_tagihan",
                             dokumen_jenis="vendor_bill", dokumen_id=target_id, dokumen_nomor=plan["target_number"],
                             nominal=pemakaian["nominal"], sumber=pemakaian["sumber"], versi=pot["versi"], actor=actor,
                             tanggal=pemakaian["tanggal"], extra={"payment_intent_id": iid, "alasan": pot["alasan"]})
        except HTTPException as exc:
            await _saga.release(coll, target_id, token)
            raise ApPaymentError(str(exc.detail), exc.status_code) from exc
    pesanan = {"pemakaian_id": (pemakaian or {}).get("id", ""), "nota_id": plan.get("nota_id", ""), "potongan_baru": [d["id"] for d in plan.get("potongan_baru") or []]}
    try:   # PP-13 — nota debit (tagihan) atau potongan pilihan (kontrabon) dipesan sesudah dokumennya diklaim, sebelum uang bergerak
        if plan.get("nota_id"):
            from services import nota_debit_service as _nds
            nd = plan["potongan"]["nota"]
            alasan = plan["potongan"]["alasan"]
            await _nds.pesan(pid=plan["nota_id"], entity_id=ent, supplier_id=doc.get("supplier_id") or "", dokumen_id=target_id, dokumen_nomor=plan["target_number"],
                             nominal=nd["nominal"], sumber=nd["sumber"], actor=actor, tanggal=paid_at, extra={"payment_intent_id": iid, "alasan": alasan})
        if plan.get("potongan_baru"):
            from services import contra_bon_service as _cbs
            await _cbs.pesan_potongan_bayar(doc, token, plan["potongan_baru"], plan["versi_uang_muka"], actor)
    except (HTTPException, ValueError) as exc:
        await _lepas_pesanan(kind, target_id, pesanan, "potongannya sudah dipakai dokumen lain")
        await _saga.release(coll, target_id, token)
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        raise ApPaymentError(detail.get("message") if isinstance(detail, dict) else str(detail), 409) from exc
    # AG-T5 — pembayaran dari kartu tindakan asisten: id kartu menempel di niat, kas, dan catatan bayar dokumen.
    from ai_card_context import card_field
    kartu = card_field()
    for c in (cash, adv):
        if c:
            c.update(kartu)
    from services import cash_ledger
    try:
        if cash:
            cash["number"] = await cash_ledger.next_cash_number(ent)   # PK-20 — satu pemberi nomor kas
        if adv:
            adv["number"] = await cash_ledger.next_cash_number(ent)
        intent = {
            "id": iid, "entity_id": ent, "kind": kind, "target_id": target_id, "target_number": plan["target_number"],
            "request_hash": req_hash, "idempotency_key": idempotency_key, "amount": plan["amount"],
            "advance_amount": plan["advance_amount"], "deduction_total": plan["deduction_total"],
            "paid_at": paid_at or now_iso(), "bank_account_id": bank_account_id, "cash_type": plan["cash_type"],
            "method": method or "transfer", "notes": notes, "bank_line_id": bank_line_id,
            "allocations": plan["allocations"], "deductions": plan["deductions"],
            "cash_txn_id": cash["id"] if cash else "", "cash_txn_number": cash["number"] if cash else "",
            "advance_cash_txn_id": adv["id"] if adv else "", "advance_cash_txn_number": adv["number"] if adv else "",
            "cash_doc": cash, "advance_cash_doc": adv, "assessment": plan["assessment"], "variance": variance or {},
            # G5-B — potongan uang muka (usulan, nominal, alasan, sumber) + id pemakaiannya
            "potongan_uang_muka": plan.get("potongan") or {}, **pesanan,
            "status": "pending", "step": "intent", "gl_status": "pending", "gl_error": "", "lock_token": token,
            "error": "", "attempts": 0, "variance_decision_id": "", "created_by": actor.get("name", ""),
            "created_by_id": actor.get("id", ""), "created_at": now_iso(), "updated_at": now_iso(), "done_at": "",
            **kartu,
        }
        await db[COLL].insert_one(dict(intent))
    except Exception:
        await _lepas_pesanan(kind, target_id, pesanan, "niat bayar gagal disimpan")
        await _saga.release(coll, target_id, token)
        raise
    return await _run(intent, actor)


async def _id_pesanan_baru(plan: Dict[str, Any]) -> None:
    """Percobaan sebelumnya dengan kunci yang sama terhenti sebelum niatnya tersimpan, dan pesanan uang muka atau notanya sudah dilepas: percobaan
    ini memesan dengan id baru, jadi tombol yang sama cukup ditekan sekali lagi."""
    from services import nota_debit_service as _nds
    from services import uang_muka_pemakaian_service as _ump

    async def bebas(ambil: Any, pid: str) -> str:
        n, baru = 1, pid
        while (await ambil(baru) or {}).get("status") == "batal":
            n += 1
            baru = f"{pid}_{n}"
        return baru
    pem = plan.get("pemakaian")
    for kolom, ambil, lama in (("pemakaian_id", _ump.ambil, (pem or {}).get("id", "")), ("nota_pemakaian_id", _nds.ambil, plan.get("nota_id", ""))):
        if not lama or (baru := await bebas(ambil, lama)) == lama:
            continue
        for a in plan.get("allocations") or []:
            if a.get(kolom) == lama:
                a[kolom] = baru
        if kolom == "pemakaian_id":
            pem["id"] = baru
        else:
            plan["nota_id"] = baru


async def pisahkan_potongan(bill: Dict[str, Any], pay: Dict[str, Any], ded_id: str, nominal: float) -> Dict[str, Any]:
    """PP-13 — kontrabon lama menggabungkan semua potongannya dalam satu pelunasan. Bagian potongan `ded_id` dijadikan barisnya sendiri supaya
    bisa ditarik sendiri; jumlah yang sudah dibayar tidak berubah. → baris potongan itu."""
    if nominal + EPS >= _r(pay.get("amount")):
        baris = [{**p, "deduction_id": ded_id} if p["id"] == pay["id"] else p for p in bill["payments"]]
        satu = pay["id"]
    else:
        satu = f"{pay['id']}_{ded_id}"
        baris = [{**p, "amount": _r(_r(p["amount"]) - nominal)} if p["id"] == pay["id"] else p for p in bill["payments"]]
        baris.append({**pay, "id": satu, "amount": nominal, "deduction_id": ded_id})
    if not (await db.vendor_bills.update_one({"id": bill["id"], "payments": bill["payments"]}, {"$set": {"payments": baris}})).matched_count:
        raise HTTPException(status_code=409, detail=f"Tagihan {bill.get('bill_number') or ''} baru saja berubah. Muat ulang lalu ulangi.")
    return next(p for p in baris if p["id"] == satu)


async def _lepas_pesanan(kind: str, target_id: str, p: Dict[str, Any], why: str) -> None:
    """Pembayarannya tidak jadi: uang muka, nota debit, dan potongan kontrabon yang dipesankan dilepas. Yang sudah diterapkan tidak berubah."""
    if p.get("pemakaian_id"):
        from services import uang_muka_pemakaian_service as _ump
        await _ump.batal(p["pemakaian_id"], why)
    if p.get("nota_id"):
        from services import nota_debit_service as _nds
        await _nds.batal(p["nota_id"], why)
    if kind == "contra_bon" and p.get("potongan_baru"):
        from services import contra_bon_service as _cbs
        await _cbs.lepas_potongan_bayar(target_id, p["potongan_baru"])


async def resume(intent_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as _saga
    from services import niat
    intent = await db[COLL].find_one({"id": intent_id}, {"_id": 0})
    if not intent:
        raise ApPaymentError("Pembayaran tidak ditemukan.", 404)
    if intent["status"] != "pending":
        raise ApPaymentError("Pembayaran ini tidak sedang menunggu (sudah selesai atau dibatalkan).", 409)
    coll, action = KINDS[intent["kind"]]
    tgt = await db[coll].find_one({"id": intent["target_id"]}, {"_id": 0, _saga.LOCK: 1}) or {}
    lock = tgt.get(_saga.LOCK)
    if not lock:   # dilepas admin lewat Kunci Saga → klaim ulang tanpa syarat sisa
        try:
            claimed = await _saga.claim(coll, intent["target_id"], action, actor=actor.get("name", ""),
                                        niat={"intent_id": intent_id, "pelaku": niat.pelaku(actor)})
        except HTTPException as exc:
            raise ApPaymentError("Dokumen sedang diproses aksi lain. Muat ulang lalu ulangi.", 409) from exc
        intent["lock_token"] = claimed[_saga.LOCK]["token"]
        await db[COLL].update_one({"id": intent_id}, {"$set": {"lock_token": intent["lock_token"]}})
    elif lock.get("token") != intent.get("lock_token"):
        raise ApPaymentError("Dokumen sedang diproses aksi lain. Muat ulang lalu ulangi.", 409)
    return await _run(intent, actor)


async def putuskan_selisih(hasil: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """FASE G-3 — sesudah dibayar: keputusan selisih yang dikirim bersama pembayarannya (atau pembulatan), sekali per niat. Uang sudah keluar,
    jadi keputusan yang ditolak hanya dicatat sebabnya di linimasa tagihan. Servernya mati sebelum selesai → `sapu_putusan_selisih`."""
    intent = await db[COLL].find_one({"id": hasil["intent"]["id"]}, {"_id": 0})
    kas_lebih = hasil.get("advance_cash") or (await db.cash_transactions.find_one({"id": intent["advance_cash_txn_id"]}, {"_id": 0})
                                              if intent.get("advance_cash_txn_id") else None)
    d = await (_putuskan_receh_kontrabon if intent["kind"] == "contra_bon" else _putuskan_tagihan)(intent, kas_lebih, actor)
    await db[COLL].update_one({"id": intent["id"]}, {"$unset": {"putusan_menunggu": ""}, **({"$set": {"variance_decision_id": d.get("id", "") or "dibuat"}} if d else {})})
    return d


async def _putuskan(intent: Dict[str, Any], bill_id: str, nilai: Dict[str, Any], pilihan: Dict[str, Any], kas_lebih: Optional[Dict[str, Any]],
                    actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Satu keputusan per (niat, tagihan): yang sudah tersimpan sebelum prosesnya mati diteruskan, tidak dibuat lagi."""
    from services import payment_variance_service as pvs
    try:
        lama = await db[pvs.COLL].find_one({"payment_intent_id": intent["id"], "bill_id": bill_id, "status": {"$ne": "reversed"}}, {"_id": 0})
        if lama:
            return lama if lama.get("status") == "done" else await pvs.jalankan_ap(lama)
        bill = safe_doc(await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}))
        return await pvs.decide_bill(bill, nilai, {**pilihan, "payment_intent_id": intent["id"]}, actor, advance_cash=kas_lebih)
    except pvs.VarianceError as exc:
        await db.vendor_bills.update_one({"id": bill_id}, {"$push": {"timeline": timeline_entry(
            "variance_failed", "Keputusan selisih gagal", actor.get("name", ""), str(exc))}})
        return None


async def _putuskan_tagihan(intent: Dict[str, Any], kas_lebih: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import payment_variance_service as pvs
    nilai, pilihan = intent.get("assessment") or {}, intent.get("variance") or {}
    if intent.get("variance_decision_id") or nilai.get("direction") in (None, pvs.DIR_NONE) \
            or (nilai["direction"] != pvs.DIR_ROUNDING and not pilihan.get("kind")):
        return None
    return await _putuskan(intent, intent["target_id"], nilai, pilihan, kas_lebih, actor)


async def _putuskan_receh_kontrabon(intent: Dict[str, Any], kas_lebih: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PP-13 (PG-522) — selisih receh kontrabon diputus otomatis, sama dengan bayar tagihan langsung: kurang bayar menutup sisa tagihannya
    (berjurnal), lebih bayar menjadi uang muka. Keputusannya per tagihan, dan ikut dibatalkan bila pembayaran kontrabonnya dibatalkan."""
    from services import contra_bon_service as cbs
    from services import payment_variance_service as pvs
    nilai, putusan, ditutup = intent.get("assessment") or {}, None, []
    if not nilai or intent.get("variance_decision_id"):
        return None
    for bid in nilai["tagihan"]:
        a = await pvs.assess_bill(safe_doc(await db.vendor_bills.find_one({"id": bid}, {"_id": 0})) or {}, 0.0)
        ada = await db[pvs.COLL].find_one({"payment_intent_id": intent["id"], "bill_id": bid, "status": {"$ne": "reversed"}}, {"_id": 1})
        if nilai["delta"] > 0:
            a.update({"direction": pvs.DIR_ROUNDING, "delta": nilai["delta"]})
        elif a["direction"] != pvs.DIR_ROUNDING and not ada:   # sisa tagihannya sudah lunas atau berubah sejak dibayar
            continue
        d = await _putuskan(intent, bid, a, {"note": f"Kontrabon {intent.get('target_number') or ''}"}, kas_lebih, actor)
        if d:
            putusan = d
            ditutup.append({"decision_id": d["id"], "decision_number": d.get("number", ""), "bill_id": bid,
                            "amount": _r(d["amount"]) if nilai["delta"] < 0 else 0.0, "payment_intent_id": intent["id"]})
    if ditutup:
        await cbs.catat_pembulatan(intent["target_id"], ditutup, actor)
    return putusan


async def sapu_putusan_selisih(tua: str, basi: str) -> int:
    """Pembayaran yang selesai tetapi servernya mati sebelum selisihnya diputus: diputus sekarang, satu kali. Dipanggil `niat.sapu`."""
    n = 0
    async for x in db[COLL].find({"status": "done", "putusan_menunggu": True, "updated_at": {"$lt": basi, "$gt": tua}},
                                 {"_id": 0, "id": 1, "updated_at": 1, "created_by": 1, "created_by_id": 1}):
        if not (await db[COLL].update_one({"id": x["id"], "updated_at": x["updated_at"], "putusan_menunggu": True}, {"$set": {"updated_at": now_iso()}})).matched_count:
            continue   # penyapu lain lebih dulu
        await putuskan_selisih({"intent": x}, {"id": x.get("created_by_id", ""), "name": x.get("created_by", "")})
        n += 1
    return n


async def lanjutkan_kunci(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G7-T3 — pelanjut kunci bayar (`niat.PELANJUT_KUNCI`). Niat bayarnya sudah tersimpan → diteruskan sampai selesai. Belum
    tersimpan (belum ada uang yang bergerak) atau dibatalkan → uang muka yang dipesankan dan kuncinya dilepas."""
    from pymongo import ReturnDocument
    from services import atomic_claim as _saga
    from services import niat
    aksi = doc[_saga.LOCK]["action"]
    coll = next(c for c, a in KINDS.values() if a == aksi)
    kunci = (await niat.ambil_kunci(coll, doc, aksi))[_saga.LOCK]
    n = kunci["niat"]
    intent = await db[COLL].find_one_and_update({"id": n["intent_id"], "status": {"$ne": "cancelled"}}, {"$set": {
        "lock_token": kunci["token"]}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if intent and intent["status"] == "done":
        await _finish(intent)
        await putuskan_selisih({"intent": intent}, n["pelaku"])
        return
    if intent:
        try:
            hasil = await resume(intent["id"], n["pelaku"])
        except ApPaymentError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail()) from exc
        await putuskan_selisih(hasil, n["pelaku"])
        return
    await _lepas_pesanan(next(k for k, (c, _a) in KINDS.items() if c == coll), doc["id"], n, "prosesnya terhenti sebelum pembayarannya tersimpan")
    await _saga.release(coll, doc["id"], kunci["token"])


async def cancel(intent_id: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    if len((reason or "").strip()) < 5:
        raise ApPaymentError("Alasan pembatalan wajib (min. 5 karakter).", 400)
    intent = await db[COLL].find_one({"id": intent_id}, {"_id": 0})
    if not intent:
        raise ApPaymentError("Pembayaran tidak ditemukan.", 404)
    if intent["status"] != "pending" or intent.get("step") != "intent" \
            or any(a.get("applied_at") for a in intent.get("allocations", [])):
        raise ApPaymentError("Pembayaran ini sudah mengubah kas atau hutang, jadi tidak bisa dibatalkan. "
                             "Lanjutkan sampai selesai.", 409)
    await _cancel_intent(intent, f"dibatalkan {actor.get('name', '')}: {reason.strip()}")
    return safe_doc(await db[COLL].find_one({"id": intent_id}, {"_id": 0}))


async def _cancel_intent(intent: Dict[str, Any], why: str) -> None:
    from services import atomic_claim as _saga
    coll = KINDS[intent["kind"]][0]
    await db[COLL].update_one({"id": intent["id"], "status": "pending"}, {"$set": {
        "status": "cancelled", "error": why, "updated_at": now_iso(), "cancelled_at": now_iso()}})
    await _lepas_pesanan(intent["kind"], intent["target_id"], intent, f"niat bayar dibatalkan: {why}")   # G5-B, PP-13
    await _saga.release(coll, intent["target_id"], intent.get("lock_token", ""))


# ═════════════════════════════════════════════════════════════════════════════
#  3–5. Langkah efek, jurnal, selesai — tiap fungsi idempoten
# ═════════════════════════════════════════════════════════════════════════════
class _FirstAllocationRejected(Exception):
    pass


async def _set_step(intent: Dict[str, Any], step: str) -> None:
    intent["step"] = step
    await db[COLL].update_one({"id": intent["id"]}, {"$set": {"step": step, "error": "", "updated_at": now_iso()}})


_CARA_BAYAR = {"transfer": "transfer", "cash": "tunai", "tunai": "tunai", "giro": "giro", "qris": "QRIS"}


async def _catatan_bayar(intent: Dict[str, Any], amt: float) -> str:
    """S4 (pelatihan 18 Nov) — catatan Riwayat tagihan: "Rp 1.864.800 · transfer dari BCA Operasional KSC · kas KSC/CASH-…".
    Dulu "Rp … via transfer (kas_kecil)" — istilah teknis dan tanpa nama rekening, padahal rekening yang salah justru
    alasan pembayaran dibatalkan."""
    acc = await db.bank_accounts.find_one({"id": intent.get("bank_account_id") or "__none__"}, {"_id": 0, "name": 1}) or {}
    cara = _CARA_BAYAR.get(str(intent.get("method") or "").lower(), intent.get("method") or "")
    rek = acc.get("name") or {"kas_kecil": "kas kecil", "kas_besar": "kas besar/bank",
                               "kas_kasir": "kas kasir"}.get(intent.get("cash_type") or "", "")
    return (f"{rupiah(amt)}" + (f" · {cara}" if cara else "") + (f" dari {rek}" if rek else "")
            + (f" · kas {intent['cash_txn_number']}" if intent.get("cash_txn_number") else ""))


async def _apply_allocations(intent: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from pymongo import ReturnDocument
    from services import nota_debit_service as _nds
    from services import uang_muka_pemakaian_service as _ump
    statuses = ["posted"] if intent["kind"] == "vendor_bill" else ["posted", "paid"]
    applied_any = any(a.get("applied_at") for a in intent["allocations"])
    for idx, al in enumerate(intent["allocations"]):
        if al.get("applied_at"):
            if al["source"] == "uang_muka":
                # G5 perbaikan akhir (T5 M1) — niat lama yang `applied_at`-nya tertulis sebelum pemakaian diterapkan (proses
                # mati di antaranya): lanjutkan menerapkan (idempoten, bersyarat `dipesan`) supaya jurnalnya terbit.
                await _ump.terapkan(al.get("pemakaian_id", ""))
            elif al["source"] == "nota_debit":
                await _nds.terapkan(al.get("nota_pemakaian_id", ""))
            continue
        pid, amt = al["payment_entry_id"], _r(al["amount"])
        via_cb = intent["kind"] == "contra_bon"
        um = al["source"] == "uang_muka"   # G5-B — pelunasan non-kas dari uang muka pemasok
        nota = al["source"] == "nota_debit"   # PP-13 — pelunasan non-kas dari nota debit retur beli
        entry = {"id": pid, "amount": amt,
                 "method": ("kontrabon" if al["source"] == "cash" else "kontrabon:deduction") if via_cb
                 else ("uang_muka:deduction" if um else _nds.METODE if nota else intent.get("method", "transfer")),
                 "cash_txn_id": intent.get("cash_txn_id", "") if al["source"] == "cash" else "",
                 "cash_txn_number": intent.get("cash_txn_number", "") if al["source"] == "cash" else "",
                 "cash_type": intent.get("cash_type", ""), "notes": intent.get("notes", ""),
                 "payment_intent_id": intent["id"], "paid_by": actor.get("name", ""), "paid_at": intent["paid_at"]}
        if intent.get("ai_card_id"):   # AG-T5
            entry["ai_card_id"] = intent["ai_card_id"]
        pot = intent.get("potongan_uang_muka") or {}
        turun = f" · potongan diturunkan: {pot['alasan']}" if pot.get("alasan") else ""
        if um:
            entry.update({"cash_type": "", "pemakaian_id": al.get("pemakaian_id", ""),
                          "notes": "Dipotong uang muka " + ", ".join(x.get("nomor") or x.get("id", "") for x in pot.get("sumber") or []) + turun})
        if nota:
            entry.update({"cash_type": "", "nota_pemakaian_id": al.get("nota_pemakaian_id", ""), "notes": "Dipotong nota debit " + ", ".join(
                x.get("nomor") or x.get("id", "") for x in (pot.get("nota") or {}).get("sumber") or []) + turun})
        if al.get("deduction_id"):
            entry["deduction_id"] = al["deduction_id"]
        if via_cb:
            entry.update({"contra_bon_id": intent["target_id"], "contra_bon_number": intent["target_number"],
                          "notes": f"Pelunasan lewat kontrabon {intent['target_number']}"
                                   + ("" if al["source"] == "cash" else " (potongan non-kas)")})
        note = (f"{rupiah(amt)} · {intent['target_number']}" + ("" if al["source"] == "cash" else " (potongan)")) \
            if via_cb else (f"{rupiah(amt)} · dipotong uang muka pemasok" if um else f"{rupiah(amt)} · dipotong nota debit retur beli" if nota
                            else await _catatan_bayar(intent, amt))
        if pot.get("dilewati") and idx == len(intent["allocations"]) - 1 or pot.get("dilewati") and al["source"] == "cash":   # PP-13 — sekali per tagihan
            entry.update({"potongan_dilewati": pot["dilewati"], "alasan_dilewati": pot.get("alasan", "")})
            note += f" · {teks_dilewati(pot['dilewati'], pot.get('alasan', ''))}"
        res = await db.vendor_bills.find_one_and_update(
            {"id": al["bill_id"], "status": {"$in": statuses}, "payments.id": {"$ne": pid},
             "$expr": {"$lte": [{"$add": [{"$ifNull": ["$amount_paid", 0]}, amt]},
                                {"$add": [{"$ifNull": ["$grand_total", 0]}, EPS]}]}},
            {"$inc": {"amount_paid": amt}, "$set": {"updated_at": now_iso()},
             "$push": {"payments": entry, "timeline": timeline_entry(
                 "paid", "Pelunasan lewat kontrabon" if via_cb else "Pembayaran dicatat", actor.get("name", ""),
                 note)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not res:
            res = await db.vendor_bills.find_one({"id": al["bill_id"], "payments.id": pid}, {"_id": 0})
            if not res:
                if not applied_any:
                    raise _FirstAllocationRejected(al["bill_number"])
                raise ApPaymentError(f"Pelunasan {al['bill_number']} ditolak: sisa hutang berubah. "
                                     "Lanjutkan pembayaran ini sesudah memeriksa tagihannya.", 409)
        # G7-T3 — juga saat diteruskan: proses yang mati di antara pelunasan dan status menyisakan tagihan lunas berstatus terposting.
        if _r(res.get("amount_paid")) + EPS >= _r(res.get("grand_total")) and res.get("status") == "posted":
            await db.vendor_bills.update_one({"id": al["bill_id"], "status": "posted"}, {"$set": {"status": "paid"}})
        if um:   # G5-B — efek tagihan tertulis → pemakaian diterapkan. G5 perbaikan akhir (T5 M1): SEBELUM `applied_at`
            await _ump.terapkan(al.get("pemakaian_id", ""))   # (mati di antaranya → lanjutan menerapkan ulang)
        elif nota:
            await _nds.terapkan(al.get("nota_pemakaian_id", ""))
        al["applied_at"] = now_iso()
        applied_any = True
        await db[COLL].update_one({"id": intent["id"]}, {"$set": {f"allocations.{idx}.applied_at": al["applied_at"],
                                                                  "updated_at": now_iso()}})


async def _insert_cash(intent: Dict[str, Any]) -> None:
    """PK-20 — langkah sisip kas lewat pembuat kas satu pintu (`cash_ledger.create_cash`) dengan id turunan niat
    (`txn_id`) dan nomor yang sudah dipesan saat niat lahir. Pembuat kas langsung menjurnal kasnya (pintu tahan-gagal);
    jurnal gagal → kas tersimpan `failed`, langkah ini tetap selesai dan langkah jurnal mencatat peringatannya."""
    from services import cash_ledger
    for c in (intent.get("cash_doc"), intent.get("advance_cash_doc")):
        if not c or _r(c.get("amount")) <= EPS:
            continue
        tambahan = {k: c[k] for k in ("number", "ref_number", "counterparty_name", "payment_intent_id", "ai_card_id")
                    if c.get(k)}
        try:
            await cash_ledger.create_cash(
                entity_id=c["entity_id"], direction=c.get("direction") or "out", amount=_r(c["amount"]),
                ref_type=c["ref_type"], ref_id=c["ref_id"], account_id=c.get("account_id", ""),
                cash_type=c.get("cash_type", ""), txn_date=c.get("txn_date", ""), category=c.get("category", ""),
                description=c.get("description", ""), actor=c.get("created_by", "") or "system",
                owner_entity_id=c.get("owner_entity_id", ""), txn_id=c["id"], extra=tambahan)
        except cash_ledger.CashPostingError:
            intent.setdefault("_kas_gagal", set()).add(c["id"])   # jangan dicoba ulang di langkah jurnal putaran ini


async def _update_document(intent: Dict[str, Any], actor: Dict[str, Any]) -> None:
    if intent["kind"] != "contra_bon":
        return
    from services import contra_bon_service as cbs
    cb = await db.contra_bons.find_one({"id": intent["target_id"]}, {"_id": 0})
    if not cb:
        raise ApPaymentError("Kontrabon tidak ditemukan.", 404)
    pay_id = f"cbp_{_h(intent['id'])}"
    if any(p.get("id") == pay_id for p in (cb.get("payments") or [])):
        return
    ded_ids = {d["deduction_id"] for d in intent.get("deductions", [])}
    if intent["amount"] <= EPS and ded_ids and all(
            d.get("applied_at") for d in (cb.get("deductions") or []) if d.get("id") in ded_ids):
        return
    per_bill: Dict[str, float] = {}
    for al in intent["allocations"]:
        per_bill[al["bill_id"]] = _r(per_bill.get(al["bill_id"], 0) + al["amount"])
    for b in cb.get("bills", []):
        if b["bill_id"] in per_bill:
            b["settled_amount"] = _r(_r(b.get("settled_amount")) + per_bill[b["bill_id"]])
    for d in (cb.get("deductions") or []):
        if d.get("id") in ded_ids and not d.get("applied_at"):
            d["applied_at"] = now_iso()
            d["applied_by"] = actor.get("name", "")
    pot = intent.get("potongan_uang_muka") or {}   # PP-13 — potongan yang dilewati, dengan alasannya
    lewat = {"potongan_dilewati": pot["dilewati"], "alasan_dilewati": pot.get("alasan", "")} if pot.get("dilewati") else {}
    status_sebelum = cb.get("status")   # perbaikan G4 (X-1) — status dipulihkan bila pembayaran ini dibatalkan
    if intent["amount"] > EPS:
        cb.setdefault("payments", []).append({
            "id": pay_id, "amount": intent["amount"], "method": intent.get("method") or "transfer",
            "status_sebelum": status_sebelum,
            "cash_type": intent.get("cash_type", ""), "cash_txn_id": intent.get("cash_txn_id", ""),
            "cash_txn_number": intent.get("cash_txn_number", ""), "bank_account_id": intent.get("bank_account_id", ""),
            "bank_line_id": intent.get("bank_line_id", ""), "notes": intent.get("notes", ""),
            "payment_intent_id": intent["id"], "paid_by": actor.get("name", ""), "paid_at": intent["paid_at"],
            "allocations": [{"bill_id": a["bill_id"], "bill_number": a["bill_number"], "amount": a["amount"],
                             "source": "cash"} for a in intent["allocations"] if a["source"] == "cash"],
            **({"ai_card_id": intent["ai_card_id"]} if intent.get("ai_card_id") else {}), **lewat})
    cbs.recompute(cb)
    if cb["totals"]["outstanding"] <= EPS:
        cb["status"] = "paid"
        cb["paid_at"] = now_iso()
    # NB-1 — pembayaran (pertama) menutup tahap potongan: penanda eksplisit, tidak disimpulkan dari daftar pembayaran.
    cb[cbs.K_POTONGAN_DITERAPKAN] = True
    cb["potongan_diterapkan_at"] = cb.get("potongan_diterapkan_at") or now_iso()
    ded_total = intent.get("deduction_total", 0)
    cb.setdefault("timeline", []).append(cbs._tl(
        "dibayar", "Pembayaran dicatat", actor.get("name", ""),
        f"{rupiah(intent['amount'])}" + (f" + potongan {rupiah(ded_total)}" if ded_total > EPS else "")
        + (f" · kas {intent['cash_txn_number']}" if intent.get("cash_txn_number") else " · tanpa kas (habis dipotong)")
        + (f" · {teks_dilewati(pot['dilewati'], pot.get('alasan', ''))}" if lewat else "")))
    fields = {k: cb[k] for k in ("bills", "deductions", "payments", "totals", "status", "timeline",
                                 cbs.K_POTONGAN_DITERAPKAN, "potongan_diterapkan_at") if k in cb}
    if cb.get("paid_at"):
        fields["paid_at"] = cb["paid_at"]
    fields["updated_at"] = now_iso()
    res = await db.contra_bons.update_one(
        {"id": cb["id"], "saga_lock.token": intent.get("lock_token"), "payments.id": {"$ne": pay_id}},
        {"$set": fields, "$inc": {"version": 1}})
    if res.matched_count == 0:
        raise ApPaymentError("Kontrabon ini baru saja diubah orang lain. Muat ulang lalu ulangi.", 409)


async def _post_journals(intent: Dict[str, Any]) -> None:
    from services import gl_service as gl
    errors: List[str] = []
    if intent["kind"] == "contra_bon" and intent.get("deductions"):
        ded_err = ""
        for i, d in enumerate(intent["deductions"]):
            if not d.get("posts_gl"):
                continue
            try:
                je = await gl.post_contra_bon_deduction(
                    cb_id=intent["target_id"], deduction_id=d["deduction_id"], entity_id=intent["entity_id"],
                    kind=d["kind"], amount=d["amount"], label=d.get("label", ""),
                    date=intent.get("paid_at") or "")   # G6-A R1 — tanggal bayar, bukan hari ini (sama dengan kas)
                if je:
                    await db[COLL].update_one({"id": intent["id"]},
                                              {"$set": {f"deductions.{i}.journal_id": je.get("id", "")}})
            except Exception as exc:  # noqa: BLE001 — jurnal gagal tidak membatalkan pembayaran (§1 P4)
                ded_err = str(exc)[:300]
        await db.contra_bons.update_one({"id": intent["target_id"]}, {"$set": {
            "gl_status": "failed" if ded_err else "posted", "gl_error": ded_err, "updated_at": now_iso()}})
        if ded_err:
            errors.append(ded_err)
    if intent.get("pemakaian_id"):   # G5-B — jurnal potongan uang muka (Dr hutang / Cr uang muka), tahan-gagal
        from services import uang_muka_pemakaian_service as _ump
        res = await _ump.jurnal(intent["pemakaian_id"])
        if res.get("gl_status") == "failed":
            errors.append((res.get("gl_error") or "jurnal potongan uang muka gagal")[:300])
    from services import cash_ledger
    for cid in (intent.get("cash_txn_id"), intent.get("advance_cash_txn_id")):
        if not cid:
            continue
        cash = await db.cash_transactions.find_one({"id": cid}, {"_id": 0})
        if not cash:
            continue
        if cid in intent.get("_kas_gagal", ()):   # PK-20 — baru saja gagal di pembuat kas: penandanya sudah tertulis
            errors.append((cash.get("gl_error") or "jurnal kas gagal")[:300])
            continue
        try:
            await cash_ledger.ensure_posted(cid)
        except cash_ledger.CashPostingError as exc:  # kas sudah ditandai gagal oleh pintu tahan-gagal
            errors.append(exc.error[:300])
    intent.pop("_kas_gagal", None)
    await db[COLL].update_one({"id": intent["id"]}, {"$set": {
        "gl_status": "failed" if errors else "posted", "gl_error": "; ".join(errors)[:500], "updated_at": now_iso()}})


async def _finish(intent: Dict[str, Any]) -> None:
    from services import atomic_claim as _saga
    from services.vendor_bill_service import sync_po_billing
    from services.payment_variance_service import DIR_NONE
    coll, nilai = KINDS[intent["kind"]][0], intent.get("assessment") or {}
    ada_selisih = bool(nilai) and nilai.get("direction") != DIR_NONE and not intent.get("variance_decision_id")
    await db[COLL].update_one({"id": intent["id"]}, {"$set": {
        "status": "done", "done_at": now_iso(), "error": "", "updated_at": now_iso(),
        **({"putusan_menunggu": True} if ada_selisih else {})}})   # sampai `putuskan_selisih` selesai
    await _saga.release(coll, intent["target_id"], intent.get("lock_token", ""))
    bill_ids = list({a["bill_id"] for a in intent["allocations"]})
    from services.isi_tagihan import po_tagihan
    po_ids = {p async for b in db.vendor_bills.find({"id": {"$in": bill_ids}}, {"_id": 0, "po_id": 1, "po_ids": 1}) for p in po_tagihan(b)}
    for pid in po_ids:
        await sync_po_billing(pid)
    if intent.get("cash_txn_id"):
        from services import doc_refs_service as refs
        await refs.safe_link((intent["kind"], intent["target_id"]), ("cash_transaction", intent["cash_txn_id"]),
                             "settles", note="pembayaran hutang")


async def _run(intent: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as _saga
    coll = KINDS[intent["kind"]][0]
    await db[COLL].update_one({"id": intent["id"]}, {"$inc": {"attempts": 1}})
    try:
        if intent["step"] == "intent":
            try:
                await _apply_allocations(intent, actor)
            except _FirstAllocationRejected:
                await _cancel_intent(intent, "alokasi pertama ditolak: sisa hutang tidak cukup")
                raise ApPaymentError("Pembayaran gagal — sisa hutang tidak cukup atau bill baru saja berubah "
                                     "(kemungkinan pembayaran paralel). Muat ulang lalu coba lagi.", 409)
            await _set_step(intent, "bills")
        if intent["step"] == "bills":
            await _insert_cash(intent)
            await _set_step(intent, "cash")
        if intent["step"] == "cash":
            await _update_document(intent, actor)
            await _set_step(intent, "document")
        if intent["step"] == "document":
            await _post_journals(intent)
            await _set_step(intent, "journal")
    except Exception as exc:
        fresh = await db[COLL].find_one({"id": intent["id"]}, {"_id": 0, "status": 1})
        if (fresh or {}).get("status") == "pending":
            await db[COLL].update_one({"id": intent["id"]}, {"$set": {"error": str(exc)[:500],
                                                                      "updated_at": now_iso()}})
            await _saga.mark_failed(coll, intent["target_id"], f"niat bayar {intent['id']}: {exc}",
                                    intent.get("lock_token", ""))
        raise
    await _finish(intent)
    return await _result(await db[COLL].find_one({"id": intent["id"]}, {"_id": 0}), replayed=False)


async def _result(intent: Dict[str, Any], *, replayed: bool) -> Dict[str, Any]:
    cash = await db.cash_transactions.find_one({"id": intent.get("cash_txn_id")}, {"_id": 0}) \
        if intent.get("cash_txn_id") else None
    adv = await db.cash_transactions.find_one({"id": intent.get("advance_cash_txn_id")}, {"_id": 0}) \
        if intent.get("advance_cash_txn_id") else None
    warning = ""
    if intent.get("gl_status") == "failed":
        warning = (f"Pembayaran tercatat, tetapi jurnalnya belum terbit: {intent.get('gl_error') or 'galat'}. "
                   "Buka Keuangan › Posting Gagal untuk mengulang.")
    pemakaian = None
    if intent.get("pemakaian_id"):   # G5-B
        pemakaian = await db.uang_muka_pemakaian.find_one({"id": intent["pemakaian_id"]}, {"_id": 0})
    return {"intent": safe_doc(intent), "cash_transaction": safe_doc(cash) if cash else None,
            "advance_cash": safe_doc(adv) if adv else None, "replayed": replayed, "warning": warning,
            "potongan_uang_muka": safe_doc(pemakaian) if pemakaian else None,
            "potongan_nota_debit": safe_doc(await db.nota_debit_pemakaian.find_one({"id": intent["nota_id"]}, {"_id": 0})) if intent.get("nota_id") else None}


def intent_summary(intent: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": intent.get("id"), "status": intent.get("status"), "step": intent.get("step"),
            "gl_status": intent.get("gl_status"), "cash_txn_number": intent.get("cash_txn_number", ""),
            "amount": intent.get("amount", 0)}


async def refresh_gl_status(intent_id: str) -> str:
    intent = await db[COLL].find_one({"id": intent_id}, {"_id": 0})
    if not intent:
        return ""
    ok = True
    for cid in (intent.get("cash_txn_id"), intent.get("advance_cash_txn_id")):
        if cid:
            c = await db.cash_transactions.find_one({"id": cid}, {"_id": 0, "gl_status": 1}) or {}
            ok = ok and c.get("gl_status") in ("posted", "not_required")
    if intent["kind"] == "contra_bon" and any(d.get("posts_gl") for d in intent.get("deductions", [])):
        cb = await db.contra_bons.find_one({"id": intent["target_id"]}, {"_id": 0, "gl_status": 1}) or {}
        ok = ok and cb.get("gl_status") == "posted"
    if intent.get("pemakaian_id"):   # G5-B
        p = await db.uang_muka_pemakaian.find_one({"id": intent["pemakaian_id"]}, {"_id": 0, "gl_status": 1}) or {}
        ok = ok and p.get("gl_status") in ("posted", "not_required")
    st = "posted" if ok else "failed"
    await db[COLL].update_one({"id": intent_id}, {"$set": {"gl_status": st, **({"gl_error": ""} if ok else {}),
                                                           "updated_at": now_iso()}})
    return st


async def repost_journals(intent_id: str) -> Dict[str, Any]:
    """Ulang HANYA jurnal yang kurang (idempoten). Dipakai panel Posting Gagal."""
    intent = await db[COLL].find_one({"id": intent_id}, {"_id": 0})
    if not intent:
        raise ApPaymentError("Pembayaran tidak ditemukan.", 404)
    await _post_journals(intent)
    await refresh_gl_status(intent_id)
    return safe_doc(await db[COLL].find_one({"id": intent_id}, {"_id": 0}))


async def repost_contra_bon(cb_id: str) -> None:
    """Panel Posting Gagal jenis `contra_bon`: ulang jurnal potongan lewat niat-niat kontrabon itu."""
    found = False
    async for it in db[COLL].find({"kind": "contra_bon", "target_id": cb_id, "status": "done"}, {"_id": 0, "id": 1}):
        found = True
        await repost_journals(it["id"])
    if not found:
        raise ApPaymentError("Tidak ada pembayaran kontrabon ini yang bisa diulang jurnalnya.", 404)
    cb = await db.contra_bons.find_one({"id": cb_id}, {"_id": 0, "gl_status": 1, "gl_error": 1}) or {}
    if cb.get("gl_status") == "failed":
        raise ApPaymentError(cb.get("gl_error") or "jurnal potongan masih gagal", 409)
