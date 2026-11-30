"""PM-T2 — cara bayar & rekening tujuan di pesanan, kode bayar, dan instruksi bayar (`docs/blueprint/unit/PM-T2.md`,
keputusan K-34, K-35).

Pelanggan menerima dokumen yang menyebut KE REKENING MANA harus membayar dan DENGAN KODE APA, diambil dari master
(PM-T1: daftar induk cara bayar + rekening ber-peruntukan) — bukan nomor yang diketik sales di naskah templat. Rekening PT
lain tidak mungkin terpilih (`resolve_destination`). Kode bayar (`payment_codes`, awalan id `pyc_`) menjadi kunci
pencocokan mutasi bank di PM-T3 (`find_in_text`).

Kode: `{awalan}-{5 karakter}` dari `ALFABET` (tanpa 0, 1, I, O), dibuat `secrets`, unik LINTAS PT (indeks wajib
`payment_codes.uq_pay_code`); tabrakan → diulang paling banyak `MAKS_ULANG` kali. Satu kode per (pesanan, baris tagihan)
(`uq_pay_code_line`). Kode tingkat pesanan lahir saat pesanan bayar-dulu dikonfirmasi (`ensure_for_order`, dari
`so_lifecycle_service.confirm_core`) — LB-T2: sudah sejak tahan bayar dimulai (pesanan disetujui,
`pay_hold_service.start`), dengan persen dari gerbang bayar `dispatch_payment_gate.evaluate`; kode per baris tagihan
lahir lewat `ensure_for_line` (dipanggil modul jadwal tagihan CR-T2 bila sudah ada — belum ada di HEAD).

VA/QRIS dinamis = PM-T5 (`tahan`, K-35): kode di sini hanya teks berita transfer, tanpa penyedia pembayaran.
"""
from __future__ import annotations

import logging
import re
import secrets
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso, rupiah
from db import db

logger = logging.getLogger(__name__)

COLL = "payment_codes"
ALFABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # tanpa 0, 1, I, O (mudah tertukar saat diketik di berita transfer)
PANJANG = 5
MAKS_ULANG = 5
STATUS = ("aktif", "lunas", "batal")
PERUNTUKAN = "penerimaan_pelanggan"
AWALAN_KEY = "payment.kode_bayar_awalan"
TUTUP = ("cancelled", "rejected", "void", "expired")
EPS = 1.0   # toleransi pembulatan Rupiah (sama dengan gerbang bayar-sebelum-kirim)

PESAN_WAJIB = "Pilih cara bayar untuk pesanan ini."
PESAN_PT_LAIN = "Rekening tujuan bukan milik PT pesanan ini."
PESAN_TIDAK_ADA = "Rekening tujuan tidak ditemukan."
PESAN_TIDAK_MENERIMA = "Rekening ini tidak bisa menerima pembayaran pelanggan lewat {nama}."
LABEL_SEBELUM_KIRIM = "sebelum barang dikirim"
CATATAN = {
    "tutup": "Pesanan sudah ditutup — tidak ada tagihan yang perlu dibayar.",
    "bayar_dulu": "Instruksi bayar tersedia setelah pesanan dikonfirmasi.",
    "tempo": "Instruksi bayar tersedia setelah barang dikirim.",
    "tanpa_cara": "Cara bayar pesanan ini belum ditentukan.",
    "bukan_bank": "Cara bayar pesanan ini tidak memakai rekening bank — instruksi transfer tidak dibuat.",
    "tanpa_rekening": "Rekening tujuan belum dipilih — pilih lewat Edit / Override SO.",
    "tidak_tampil": ("Rekening tujuan belum ditandai tampil di dokumen pelanggan — minta Finance mengaturnya di Kas & "
                     "Bank."),
    "lunas": "Semua tagihan berkode pesanan ini sudah dibayar.",
}
_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


class KodeBayarError(RuntimeError):
    """Kode bayar tidak bisa dibuat (tabrakan berulang)."""


def _acak() -> str:
    return "".join(secrets.choice(ALFABET) for _ in range(PANJANG))


def _bersih(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if doc is None:
        return None
    return {k: v for k, v in doc.items() if k != "_id"}


# ── Cara bayar & rekening tujuan pesanan (langkah 1–4 spesifikasi) ─────────────────────────────────────────────────
def potret_rekening(row: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Potret rekening tujuan yang disimpan di pesanan (D3): dokumen lama tetap menyebut rekening saat itu."""
    r = row or {}
    return {"bank_name": str(r.get("bank_name") or ""), "account_number": str(r.get("account_number") or ""),
            "holder_name": str(r.get("holder_name") or "")}


def teks_rekening(acc: Optional[Dict[str, Any]]) -> str:
    """"{bank} {nomor} a.n. {atas nama}" (tanpa atas nama: "{bank} {nomor} ({nama rekening})")."""
    a = acc or {}
    head = " ".join(x for x in (str(a.get("bank_name") or "").strip(), str(a.get("account_number") or "").strip()) if x)
    holder = str(a.get("holder_name") or "").strip()
    if head and holder:
        return f"{head} a.n. {holder}"
    name = str(a.get("name") or "").strip()
    return f"{head} ({name})" if head and name else (head or holder or name)


async def resolve_destination(entity_id: str, method: str, account_id: str, *, wajib: bool = False) -> Dict[str, Any]:
    """Cara bayar + rekening tujuan pesanan PT `entity_id`, sebelum apa pun ditulis. Galat → 400 berkalimat.

    1. Cara bayar kosong: `wajib` → 400; selain itu keduanya kosong (rekening yang dikirim diabaikan).
    2. Kode/alias → kanonik; harus aktif untuk PT itu dan dipakai untuk penerimaan (pesan PM-T1).
    3. Cara bayar ber-rekening bank tanpa rekening → rekening bawaan (PT, cara bayar) PM-T1; tanpa bawaan → kosong.
    4. Rekening terisi: milik PT pesanan, aktif, peruntukan penerimaan pelanggan, melayani cara bayar itu → potret."""
    from services import bank_account_change_service as bacs
    from services import payment_method_service as pms
    method, account_id = (method or "").strip(), (account_id or "").strip()
    if not method:
        if wajib:
            raise HTTPException(status_code=400, detail=PESAN_WAJIB)
        return {"payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    try:
        row = await pms.wajib(entity_id, method, arah="masuk")
    except pms.CaraBayarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    kode = row["code"]
    if account_id:
        acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0, "id": 1, "entity_id": 1})
        if not acc:
            raise HTTPException(status_code=400, detail=PESAN_TIDAK_ADA)
        if (acc.get("entity_id") or "") != (entity_id or ""):
            raise HTTPException(status_code=400, detail=PESAN_PT_LAIN)
    penerima = await bacs.daftar_penerima(entity_id, kode)   # aktif · penerimaan pelanggan · melayani cara bayar ini
    if not account_id:
        if row.get("needs_account") != "bank":
            return {"payment_method_code": kode, "receiving_account_id": "", "receiving_account": {}}
        bawaan = next((r for r in penerima if r.get("is_default")), None)
        if not bawaan:
            return {"payment_method_code": kode, "receiving_account_id": "", "receiving_account": {}}
        account_id = bawaan["id"]
    pilih = next((r for r in penerima if r["id"] == account_id), None)
    if not pilih:
        raise HTTPException(status_code=400, detail=PESAN_TIDAK_MENERIMA.format(nama=row.get("name") or kode))
    return {"payment_method_code": kode, "receiving_account_id": pilih["id"], "receiving_account": potret_rekening(pilih)}


async def receiving_options(entity_id: str) -> Dict[str, Any]:
    """Pilihan form override: cara bayar penerimaan aktif PT + rekening penerima per cara bayar ber-rekening."""
    from services import bank_account_change_service as bacs
    from services import payment_method_service as pms
    metode = await pms.active_for(entity_id, "masuk")
    akun: Dict[str, List[Dict[str, Any]]] = {}
    for m in metode:
        if m.get("needs_account") in ("bank", "kas"):
            akun[m["code"]] = await bacs.daftar_penerima(entity_id, m["code"])
    return {"payment_methods": [pms.untuk_layar(m) for m in metode], "receiving_accounts": akun}


# ── Termin bayar-dulu ─────────────────────────────────────────────────────────────────────────────────────────────
async def _termin(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import entity_master_service as ems
    code = str(order.get("payment_term_code") or order.get("payment_term") or "")
    if not code:
        return None
    return await ems.resolve_row("payment-terms", code, order.get("entity_id") or "", include_inactive=True)


def persen_bayar_dulu(term: Optional[Dict[str, Any]]) -> float:
    """Persen nilai pesanan yang wajib dibayar sebelum kirim: termin ber-DP = persen DP; termin tunai tanpa DP = 100 %;
    termin tempo = 0 (belum ada kode sampai jadwal tagihan CR-T2)."""
    if not term:
        return 0.0
    dp = float(term.get("dp_percent") or 0)
    if dp > 0:
        return min(dp, 100.0)
    return 100.0 if str(term.get("type") or "") == "cash" else 0.0


# ── Kode bayar ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _sisip(awalan: str, isi: Dict[str, Any], kunci: Dict[str, Any]) -> Dict[str, Any]:
    """Sisip satu kode acak; tabrakan indeks `code` → ulang (≤ `MAKS_ULANG`). Tabrakan indeks (pesanan, baris) = proses
    lain sudah membuat kode untuk tagihan yang sama → kode itu yang dipakai (idempoten di bawah balapan)."""
    from indexes import is_duplicate_on
    for _ in range(MAKS_ULANG):
        doc = {**isi, "id": new_id("pyc"), "code": f"{awalan}-{_acak()}"}
        try:
            await db[COLL].insert_one(dict(doc))
            return doc
        except DuplicateKeyError as exc:
            if is_duplicate_on(exc, "code"):
                continue
            ada = await db[COLL].find_one(kunci, {"_id": 0})
            if ada:
                return ada
            raise
    raise KodeBayarError(f"Kode bayar tidak bisa dibuat sesudah {MAKS_ULANG} kali mencoba (kode bertabrakan).")


def _awalan_bersih(nilai: Any) -> str:
    from config_registry import default_of
    teks = str(nilai or "").strip()
    return teks if re.fullmatch(r"[A-Z]{2,4}", teks) else str(default_of(AWALAN_KEY))


def _isi_kode(order: Dict[str, Any], *, amount: float, due_date: str, plan_id: str, line_id: str,
              order_level: bool, percent: float = 0.0) -> Dict[str, Any]:
    return {"entity_id": order.get("entity_id") or "", "order_id": order["id"],
            "order_number": order.get("number") or "", "customer_id": order.get("customer_id") or "",
            "plan_id": plan_id, "line_id": line_id, "order_level": order_level, "percent": percent,
            "amount": round(float(amount or 0), 2), "due_date": due_date or "", "status": "aktif",
            "created_at": now_iso(), "updated_at": now_iso()}


def _nilai_tagihan(order: Dict[str, Any]) -> float:
    """Nilai tagihan pesanan untuk kode tingkat pesanan: grand total + tagihan tambahan nota debit (PK-32)."""
    grand = float(order.get("grand_total") if order.get("grand_total") is not None else order.get("total_amount") or 0)
    return grand + sum(float(x.get("gross") or 0) for x in order.get("extra_billing_lines") or [] if isinstance(x, dict))


async def ensure_for_order(order: Dict[str, Any], percent: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Kode tingkat pesanan untuk pesanan BAYAR-DULU (termin tunai atau ber-DP); idempoten per pesanan. Pesanan tempo
    → `None`. `amount` = nilai pesanan × persen wajib (potret saat kode lahir). Dipanggil saat tahan bayar dimulai dan
    sesudah `confirm_core`.

    LB-T2 — `percent` = persen wajib dari gerbang bayar (`dispatch_payment_gate.evaluate`, lewat
    `pay_hold_service.persen_kode`), termasuk `pay_before_ship` (K-27) dan `finance.tahan_kirim_tunai`; bila
    diberikan menggantikan persen termin. Kode yang sudah ada dan BELUM terikat baris jadwal tagihan ikut dibetulkan
    bila nominalnya tidak lagi sama dengan nilai pesanan × persen itu (kode lahir sebelum K-27 diperhitungkan, atau
    nilai pesanan berubah lewat override sebelum dikonfirmasi); kode yang sudah terikat baris mengikuti baris itu
    (`ensure_for_line`)."""
    from services.config_resolver import value_of
    if not order or not order.get("id"):
        return None
    pct = min(float(percent), 100.0) if percent is not None else persen_bayar_dulu(await _termin(order))
    if pct <= 0:
        return None
    amount = round(_nilai_tagihan(order) * pct / 100.0, 2)   # PK-32 — nilai tagihan
    ada = await db[COLL].find_one({"order_id": order["id"], "order_level": True}, {"_id": 0})
    if ada:
        if (percent is not None and not ada.get("line_id") and ada.get("status") == "aktif"
                and abs(float(ada.get("amount") or 0) - amount) > 0.005):
            res = await db[COLL].update_one(
                {"id": ada["id"], "line_id": "", "status": "aktif", "amount": ada.get("amount")},
                {"$set": {"amount": amount, "percent": pct, "updated_at": now_iso()}})
            if res.modified_count:
                logger.info("[kode_bayar] %s %s: nominal %s → %s (%s%% gerbang bayar)", order.get("number"),
                            ada["code"], ada.get("amount"), amount, pct)
            ada = await db[COLL].find_one({"id": ada["id"]}, {"_id": 0}) or ada
        return ada
    awalan = _awalan_bersih(await value_of(AWALAN_KEY, {"entity_id": order.get("entity_id") or ""}))
    isi = _isi_kode(order, amount=amount, due_date="", plan_id="", line_id="",
                    order_level=True, percent=pct)
    kode = await _sisip(awalan, isi, {"order_id": order["id"], "order_level": True})
    await db.sales_orders.update_one(
        {"id": order["id"], "$or": [{"payment_code": {"$exists": False}}, {"payment_code": ""}, {"payment_code": None}]},
        {"$set": {"payment_code": kode["code"]}})
    return kode


async def _tandai_baris(plan_id: str, line_id: str, code: str) -> None:
    await db.payment_plans.update_one({"id": plan_id, "lines.line_id": line_id}, {"$set": {"lines.$.pay_code": code}})


async def ensure_for_line(plan: Dict[str, Any], line: Dict[str, Any]) -> Dict[str, Any]:
    """Kode per baris tagihan (`payment_plans.lines[]`), idempoten per (pesanan, `line_id`). Baris `dp` memakai ulang
    kode tingkat pesanan (diisi `plan_id`, `line_id`; LB-T2 — nominal & persen kode ikut baris uang muka, supaya kode
    yang lahir saat tahan bayar dengan persen gerbang, mis. 100 % K-27 pada termin DP 50 %, tidak menagih dua kali
    bersama kode surat jalan). Baris mendapat `pay_code`."""
    from services.config_resolver import value_of
    order_id = str(plan.get("doc_id") or plan.get("order_id") or "")
    line_id = str(line.get("line_id") or "")
    if not order_id or not line_id:
        raise ValueError("Baris tagihan tanpa pesanan atau tanpa line_id.")
    ada = await db[COLL].find_one({"order_id": order_id, "line_id": line_id}, {"_id": 0})
    if ada:
        await _tandai_baris(plan["id"], line_id, ada["code"])
        return ada
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {"id": order_id}
    if line.get("kind") == "dp":
        res = await db[COLL].update_one({"order_id": order_id, "order_level": True, "line_id": ""},
                                        {"$set": {"plan_id": plan["id"], "line_id": line_id,
                                                  "amount": round(float(line.get("amount") or 0), 2),
                                                  "percent": float(line.get("percent") or 0),
                                                  "updated_at": now_iso()}})
        if res.modified_count:
            kode = await db[COLL].find_one({"order_id": order_id, "line_id": line_id}, {"_id": 0})
            await _tandai_baris(plan["id"], line_id, kode["code"])
            return kode
    awalan = _awalan_bersih(await value_of(AWALAN_KEY, {"entity_id": order.get("entity_id") or ""}))
    isi = _isi_kode(order, amount=float(line.get("amount") or 0), due_date=str(line.get("due_date") or "")[:10],
                    plan_id=str(plan["id"]), line_id=line_id, order_level=False)
    kode = await _sisip(awalan, isi, {"order_id": order_id, "line_id": line_id})
    await _tandai_baris(plan["id"], line_id, kode["code"])
    return kode


def _calon_kode(text: str) -> List[str]:
    """Calon kode dalam teks berita transfer: awalan 2–4 huruf, pemisah opsional (`-`, spasi, `.`, `_`, `/`), lima
    karakter `ALFABET`. Huruf kecil diterima ("kn 7f3k2")."""
    t = (text or "").upper()
    out: List[str] = []
    for n in (2, 3, 4):
        pola = re.compile(rf"(?<![A-Z0-9])([A-Z]{{{n}}})[\s\-_./]?([{ALFABET}]{{{PANJANG}}})(?![A-Z0-9])")
        for m in pola.finditer(t):
            k = f"{m.group(1)}-{m.group(2)}"
            if k not in out:
                out.append(k)
    return out


async def find_in_text(text: str) -> list:
    """Kode bayar (dokumen `payment_codes`) yang muncul dalam sebuah teks — untuk pencocokan mutasi bank (PM-T3)."""
    calon = _calon_kode(text)
    if not calon:
        return []
    rows = await db[COLL].find({"code": {"$in": calon}}, {"_id": 0}).to_list(len(calon) + 1)
    urut = {k: i for i, k in enumerate(calon)}
    return sorted(rows, key=lambda r: urut.get(r.get("code"), 99))


# ── G2-A T1 (10-CC-02) — keadaan kode: SATU pembaca nominal/sisa/status, dipakai instruksi bayar dan pembetul ─────────
ALASAN_TUTUP = "Pesanan sudah ditutup (batal/ditolak/kedaluwarsa)"
ALASAN_BARIS = "Baris tagihan kode ini tidak berlaku lagi (jadwal diganti atau nilainya 0)"
ALASAN_TANPA_BAYAR_DULU = "Pesanan tidak lagi wajib bayar sebelum kirim"
NOTIF_BERUBAH = "instruksi_bayar_berubah"
_SAMA = 0.005   # pembanding nominal tersimpan (sen) — sama dengan pembetul lama `ensure_for_order`


async def _persen_pesanan(order: Dict[str, Any]) -> float:
    """Persen kode tingkat pesanan: gerbang bayar (`pay_hold_service.persen_kode`, satu hitungan dengan tahan bayar dan
    pagar surat jalan) bila gerbang berlaku untuk pesanan ini, selain itu persen termin (sama dengan `confirm_core`)."""
    from services import pay_hold_service as phs
    pct = await phs.persen_kode(order)
    if pct is None:
        pct = persen_bayar_dulu(await _termin(order))
    return min(float(pct or 0), 100.0)


def _hasil_kode(c: Dict[str, Any], status: str, amount: float, sisa: float, alasan: str = "",
                percent: Optional[float] = None) -> Dict[str, Any]:
    out = {"id": c["id"], "code": c.get("code") or "", "status": status, "amount": round(float(amount), 2),
           "sisa": round(max(float(sisa), 0.0), 2), "alasan": alasan}
    if percent is not None:
        out["percent"] = percent
    return out


async def keadaan_kode(order: Dict[str, Any], codes: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Keadaan SEKARANG tiap kode bayar pesanan (tanpa tulisan): `[{id, code, status, amount, sisa, alasan[, percent]}]`.

    * Pesanan `TUTUP` (batal/ditolak/void/kedaluwarsa) → kode `aktif` menjadi `batal`; kode `lunas` tetap (riwayat).
    * Kode baris jadwal (`line_id`): jadwal void, baris hilang, atau nilai baris 0 → `batal`; selain itu nominal = nilai
      baris, sisa = sisa baris dari pembaca jatuh tempo tunggal `billing_schedule_service.lines_for_orders` (sama dengan
      harapan F1 `_sisa_baris_jadwal`).
    * Kode tingkat pesanan tanpa baris: persen `_persen_pesanan` (0 → `batal`); nominal = nilai tagihan × persen (kode
      yang sudah `lunas` dan masih tertutup terbayar mempertahankan nominalnya); sisa = nominal − terbayar.
    * Status `lunas` bila sisa ≤ `EPS` (Rp 1, toleransi gerbang bayar), selain itu `aktif` — kode `lunas` yang
      terbayarnya turun (kwitansi batal) kembali `aktif`."""
    from services import billing_schedule_service as bss
    from services.payment_plan_service import source_paid
    if codes is None:
        codes = await db[COLL].find({"order_id": order.get("id")}, {"_id": 0}).to_list(200)
    if not codes:
        return []
    if order.get("status") in TUTUP:
        return [_hasil_kode(c, "batal" if (c.get("status") or "aktif") == "aktif" else c.get("status"),
                            float(c.get("amount") or 0), 0.0,
                            ALASAN_TUTUP if (c.get("status") or "aktif") == "aktif" else "") for c in codes]
    terbayar = round(source_paid(order), 2)
    plan_ids = sorted({c["plan_id"] for c in codes if c.get("line_id") and c.get("plan_id")})
    plans = {p["id"]: p async for p in db.payment_plans.find({"id": {"$in": plan_ids}}, {"_id": 0})} if plan_ids else {}
    sisa_baris: Dict[tuple, float] = {}
    if plans:
        rows = ((await bss.lines_for_orders([order])).get(order["id"]) or {}).get("rows") or []
        sisa_baris = {(r.get("plan_id"), r.get("line_id")): float(r.get("outstanding") or 0) for r in rows}
    pct: Optional[float] = None
    out: List[Dict[str, Any]] = []
    for c in codes:
        lama = round(float(c.get("amount") or 0), 2)
        if c.get("line_id"):
            plan = plans.get(c.get("plan_id") or "")
            ln = next((x for x in (plan or {}).get("lines") or [] if x.get("line_id") == c["line_id"]), None)
            nilai = round(float((ln or {}).get("amount") or 0), 2)
            if not plan or plan.get("status") == "void" or ln is None or nilai <= _SAMA:
                out.append(_hasil_kode(c, "batal", lama, 0.0, ALASAN_BARIS))
                continue
            sisa = sisa_baris.get((plan["id"], c["line_id"]))
            if sisa is None:
                sisa = nilai - float(ln.get("paid_amount") or 0)
            out.append(_hasil_kode(c, "lunas" if sisa <= EPS else "aktif", nilai, sisa))
            continue
        if pct is None:
            pct = await _persen_pesanan(order)
        if pct <= 0:
            out.append(_hasil_kode(c, "batal", lama, 0.0, ALASAN_TANPA_BAYAR_DULU))
            continue
        target = round(_nilai_tagihan(order) * pct / 100.0, 2)
        # Kode yang sudah lunas mempertahankan nominal riwayatnya HANYA selama nilai × persen tertutup terbayar; nilai
        # naik melewati terbayar → dibuka lagi `aktif` bernominal baru (perbaikan putaran 1, I-1).
        tetap = c.get("status") == "lunas" and terbayar + EPS >= lama and target <= terbayar + EPS
        nominal = lama if tetap else target
        sisa = nominal - terbayar
        out.append(_hasil_kode(c, "lunas" if sisa <= EPS else "aktif", nominal, sisa, percent=pct))
    return out


async def _beri_tahu_berubah(order: Dict[str, Any], berubah: List[Dict[str, Any]],
                             actor: Optional[Dict[str, Any]]) -> None:
    """Penanggung jawab tagih + co-sales aktif (`penanggung_tagih.penerima_kabar_aman`, aturan O1-6 yang sama dengan
    notifikasi pembayaran lain) dan pembuat pesanan diberi tahu nominal instruksi bayar yang berubah — instruksi yang
    sudah dikirim ke pelanggan perlu dikirim ulang. Per orang (`create_addressed`), pelaku dikecualikan; galat dicatat.

    Perbaikan putaran 1 (M-1) — hanya kode yang tampil di instruksi bayar transfer (`instruction_for`, aturan yang sama
    dengan cetak/salin/WA): pesanan tanpa instruksi transfer tidak pernah mengirim instruksi, jadi tidak ada yang perlu
    dikirim ulang.

    G2-fix (tinjauan akhir uang I-1) — dulu tim + `sales_id` + pembuat: pemilik nonaktif membuat penagih baru (sales
    pelanggan sekarang) tidak tahu nominal berubah, sehingga pelanggan membayar nominal lama."""
    from services import notification_service as ns
    from services import penanggung_tagih
    try:
        tampil = {it["pay_code"] for it in (await instruction_for(order))["items"]}
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kode_bayar] instruksi %s gagal dibaca untuk pemberitahuan: %s", order.get("id"), exc)
        return
    berubah = [b for b in berubah if b["code"] in tampil]
    if not berubah:
        return
    orang = list(await penanggung_tagih.penerima_kabar_aman(order))
    orang += [str(order["created_by"])] if order.get("created_by") else []
    pelaku = str((actor or {}).get("id") or "")
    nomor = order.get("number") or order.get("id") or ""
    for b in berubah:
        try:
            await ns.create_addressed(
                also_users=tuple(dict.fromkeys(orang)), exclude_users=(pelaku,) if pelaku else (),
                notif_type=NOTIF_BERUBAH, severity="warning", entity_id=order.get("entity_id") or None,
                title=f"Instruksi bayar {nomor} berubah",
                body=(f"Kode {b['code']}: {rupiah(b['dari'])} → {rupiah(b['ke'])}. Kirim ulang instruksi bayar ke "
                      "pelanggan (rincian pesanan → Salin instruksi bayar)."),
                link=f"/?view=orders&id={order.get('id', '')}", ref=f"{b['id']}:{b['ke']:.2f}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[kode_bayar] pemberitahuan instruksi berubah %s gagal: %s", nomor, exc)


async def segarkan(order_id: str, *, actor: Optional[Dict[str, Any]] = None, alasan: str = "") -> Dict[str, Any]:
    """SATU pembetul kode bayar pesanan (10-CC-02): tulis nominal & status hasil `keadaan_kode`. Tiap kode ditulis
    bersyarat nilai lamanya (status + nominal) dan mendapat satu butir `riwayat` per perubahan; panggilan ulang tanpa
    perubahan tidak menulis apa pun. Kode yang (kembali) `aktif` dengan nominal berubah dan tampil di instruksi transfer
    → sales pemilik diberi tahu (instruksi bayar perlu dikirim ulang). Dipanggil sesudah amandemen, override, tutup sisa, batal/kedaluwarsa, jadwal
    tagihan berubah, dan uang masuk/keluar pesanan. → `{diubah, kode}`."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        return {"diubah": 0, "kode": []}
    codes = await db[COLL].find({"order_id": order_id}, {"_id": 0}).to_list(200)
    hasil = await keadaan_kode(order, codes)
    asal = {c["id"]: c for c in codes}
    pelaku = str((actor or {}).get("name") or "Sistem")
    n, berubah = 0, []
    for h in hasil:
        c = asal[h["id"]]
        st_lama, amt_lama = c.get("status") or "aktif", round(float(c.get("amount") or 0), 2)
        if st_lama == h["status"] and abs(amt_lama - h["amount"]) <= _SAMA:
            continue
        now = now_iso()
        butir = {"at": now, "oleh": pelaku, "status_dari": st_lama, "status_ke": h["status"], "dari": amt_lama,
                 "ke": h["amount"], "alasan": h["alasan"] or alasan}
        isi = {"status": h["status"], "amount": h["amount"], "updated_at": now}
        if "percent" in h and abs(amt_lama - h["amount"]) > _SAMA:
            isi["percent"] = h["percent"]
        res = await db[COLL].update_one({"id": c["id"], "status": c.get("status"), "amount": c.get("amount")},
                                        {"$set": isi, "$push": {"riwayat": butir}})
        if not res.modified_count:
            continue   # proses lain baru saja menulis kode ini — keadaannya dihitung ulang panggilan berikutnya
        n += 1
        logger.info("[kode_bayar] %s %s: %s %s → %s %s (%s)", order.get("number"), c.get("code"), st_lama, amt_lama,
                    h["status"], h["amount"], butir["alasan"])
        if st_lama in ("aktif", "lunas") and h["status"] == "aktif" and abs(amt_lama - h["amount"]) > _SAMA:
            berubah.append({"id": c["id"], "code": c.get("code") or "", "dari": amt_lama, "ke": h["amount"]})
    if berubah:
        await _beri_tahu_berubah(order, berubah, actor)
    return {"diubah": n, "kode": hasil}


async def segarkan_aman(order_id: str, *, actor: Optional[Dict[str, Any]] = None, alasan: str = "") -> None:
    """`segarkan` untuk alur dokumen: galat dicatat, tidak dilempar (dokumen pemicunya tetap sah; kode bisa dibetulkan
    panggilan berikutnya)."""
    try:
        await segarkan(order_id, actor=actor, alasan=alasan)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kode_bayar] pembetul kode bayar %s (%s) gagal: %s", order_id, alasan, exc)


# ── Instruksi bayar ───────────────────────────────────────────────────────────────────────────────────────────────
def label_tanggal(iso: str) -> str:
    """"2026-12-15" → "15 Des 2026" (tanggal kalender, tanpa geser zona)."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    if not m:
        return str(iso or "")
    return f"{int(m.group(3))} {_BULAN[int(m.group(2)) - 1]} {m.group(1)}"


def _teks_blok(nomor: str, item: Dict[str, Any], account: Dict[str, Any]) -> str:
    return "\n".join([
        f"Pembayaran untuk pesanan {nomor}",
        f"Jumlah        : {rupiah(item['amount'])}",
        f"Jatuh tempo   : {item['due_label']}",
        f"Transfer ke   : {teks_rekening(account)}",
        f"Berita/kode   : {item['pay_code']}",
    ])


async def _baris_rencana(codes: List[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    ids = sorted({c["plan_id"] for c in codes if c.get("plan_id")})
    if not ids:
        return {}
    out: Dict[tuple, Dict[str, Any]] = {}
    async for p in db.payment_plans.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "lines": 1}):
        for ln in p.get("lines") or []:
            if ln.get("line_id"):
                out[(p["id"], ln["line_id"])] = ln
    return out


def _label_kode(c: Dict[str, Any], baris: Optional[Dict[str, Any]]) -> str:
    if baris and baris.get("label"):
        return str(baris["label"])
    pct = float(c.get("percent") or 0)
    if c.get("order_level") and 0 < pct < 100:
        return f"Uang muka {pct:g}%"
    return "Pembayaran sebelum kirim" if c.get("order_level") else "Tagihan"


async def instruction_for(order: Dict[str, Any]) -> Dict[str, Any]:
    """Instruksi bayar pesanan (sudah dimuat): `{order_number, method_name, account, items, text, note}`.

    `items` = satu blok per kode bayar AKTIF yang belum lunas, hanya bila cara bayar ber-rekening bank dan rekening tujuan
    ber-`show_on_documents` (aturan yang sama untuk dokumen cetak, salin, dan WhatsApp). `note` = sebab bila kosong.

    G2-A T1 (10-CC-02) — aktif/lunas dan jumlah dari `keadaan_kode` (pembaca yang sama dengan pembetul `segarkan`):
    `amount` butir = SISA yang belum dibayar (sama dengan harapan kwitansi otomatis dari mutasi), bukan nominal lahir."""
    from services import payment_method_service as pms
    eid = order.get("entity_id") or ""
    kode_cb = str(order.get("payment_method_code") or "")
    account = potret_rekening(order.get("receiving_account")) if order.get("receiving_account_id") else {}
    out: Dict[str, Any] = {"order_number": order.get("number") or "", "method_name": "", "account": account,
                           "items": [], "text": "", "note": ""}
    cara = None
    if kode_cb:
        out["method_name"] = await pms.nama(eid, kode_cb)
        cara = await pms._baris(eid, kode_cb) or pms.BENIH_BY_CODE.get(kode_cb)   # noqa: SLF001 — termasuk nonaktif
    if order.get("status") in TUTUP:
        out["note"] = CATATAN["tutup"]
        return out
    semua = await db[COLL].find({"order_id": order.get("id")}, {"_id": 0}).to_list(200)
    keadaan = {k["id"]: k for k in await keadaan_kode(order, semua)} if semua else {}
    codes = [c for c in semua if keadaan[c["id"]]["status"] == "aktif"]
    if not codes:
        if any(k["status"] == "lunas" for k in keadaan.values()):
            out["note"] = CATATAN["lunas"]
            return out
        out["note"] = CATATAN["bayar_dulu" if persen_bayar_dulu(await _termin(order)) > 0 else "tempo"]
        return out
    if not kode_cb:
        out["note"] = CATATAN["tanpa_cara"]
        return out
    if (cara or {}).get("needs_account") != "bank":
        out["note"] = CATATAN["bukan_bank"]
        return out
    if not order.get("receiving_account_id"):
        out["note"] = CATATAN["tanpa_rekening"]
        return out
    acc = await db.bank_accounts.find_one({"id": order["receiving_account_id"]}, {"_id": 0, "show_on_documents": 1})
    if not (acc or {}).get("show_on_documents"):
        out["note"] = CATATAN["tidak_tampil"]
        return out
    baris = await _baris_rencana(codes)
    codes.sort(key=lambda c: (not c.get("order_level"), c.get("due_date") or "", c.get("created_at") or ""))
    for c in codes:
        ln = baris.get((c.get("plan_id"), c.get("line_id"))) if c.get("plan_id") else None
        due = str(c.get("due_date") or "")
        out["items"].append({"label": _label_kode(c, ln), "amount": keadaan[c["id"]]["sisa"],
                             "due_date": due, "due_label": label_tanggal(due) if due else LABEL_SEBELUM_KIRIM,
                             "pay_code": c["code"]})
    if not out["items"]:
        out["note"] = CATATAN["lunas"]
        return out
    out["text"] = "\n\n".join(_teks_blok(out["order_number"], it, account) for it in out["items"])
    return out


async def instruction(order_id: str) -> dict:
    """`{order_number, method_name, account, items: [{label, amount, due_date, due_label, pay_code}], text, note}` untuk
    tagihan berkode yang belum lunas; `items` kosong bila belum ada kode atau rekening."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        return {"order_number": "", "method_name": "", "account": {}, "items": [], "text": "", "note": ""}
    return await instruction_for(order)


async def blocks_for_document(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Blok cetak `payment_instruction` (Konfirmasi Pesanan, Faktur): satu blok per tagihan berkode yang belum lunas."""
    try:
        ins = await instruction_for(order)
    except Exception as exc:  # noqa: BLE001 — dokumen tetap tercetak; blok instruksi dilewati dan dicatat
        logger.warning("[PM-T2] instruksi bayar gagal disusun untuk %s: %s", order.get("id"), exc)
        return []
    return [{"label": it["label"], "pay_code": it["pay_code"],
             "lines": _teks_blok(ins["order_number"], it, ins["account"]).split("\n")} for it in ins["items"]]


# ── G2-A T3 (10-DP-05, keputusan pemilik M4) — harga/jumlah/termin terkunci selama instruksi bayar berlaku ──────────
KUNCI_UBAH = "sales.ubah_pesanan_sesudah_instruksi_bayar"
#: Keputusan lead (perbaikan putaran 1, C-1) — instruksi tingkat pesanan mengunci hanya sebelum pesanan dilepas ke
#: gudang: status "belum dilepas" pagar B3 (`pay_hold_service.STATUS_SEBELUM_GUDANG`, dibaca di `_belum_dilepas`) +
#: `draft` (dikembalikan untuk direvisi sesudah disetujui).
STATUS_DRAF = ("draft",)


def _belum_dilepas(order: Dict[str, Any]) -> bool:
    from services.pay_hold_service import STATUS_SEBELUM_GUDANG
    return order.get("status") in STATUS_DRAF + tuple(STATUS_SEBELUM_GUDANG)
PESAN_KUNCI_LAPORAN = ("Pesanan {nomor} punya laporan bayar {laporan} yang menunggu dicek Finance. Harga, jumlah, dan "
                       "termin pesanan tidak bisa diubah sebelum laporan itu diputus — minta Finance menerima atau "
                       "menolaknya dulu.")
PESAN_KUNCI_INSTRUKSI = ("Instruksi bayar pesanan {nomor} sudah dikirim ke pelanggan ({rincian}). Harga, jumlah, dan "
                         "termin tidak bisa diubah selama instruksi itu belum dibayar, supaya pelanggan tidak membayar "
                         "angka yang salah. Bila pesanan memang harus berubah: ajukan batal pesanan lalu buat pesanan "
                         "baru, atau koreksi lewat nota sesudah pelanggan membayar.")


async def alasan_kunci_ubah(order: Optional[Dict[str, Any]]) -> str:
    """Kalimat penolakan bila harga, jumlah, atau termin pesanan TIDAK boleh diubah sekarang; "" = boleh (M4).

    1. Laporan bayar `menunggu`/`memproses` (`payment_report_service.laporan_tertunda`) → selalu terkunci: Finance
       memutus dulu (Terima memeriksa nominal laporan terhadap sisa tagihan pesanan).
    2. Pengaturan `sales.ubah_pesanan_sesudah_instruksi_bayar` = `tolak` (bawaan, M4) dan instruksi bayar TINGKAT
       PESANAN (CBD/DP, termasuk kode pesanan yang dipakai ulang baris `dp`) BERLAKU selama pesanan belum dilepas ke
       gudang (`_belum_dilepas`) — butir `instruction_for` (kode aktif bersisa, cara bayar ber-rekening bank,
       rekening tampil di dokumen: aturan yang sama dengan cetak/salin/WA; B1: instruksi ada sejak disetujui) →
       terkunci, dengan jalan keluarnya. Instruksi yang sudah dibayar (kode lunas) tidak mengunci lagi.

    Keputusan lead (perbaikan putaran 1, C-1): kode tagihan SJ pesanan tempo yang sudah dikirim, dan kode apa pun yang
    masih aktif sesudah pesanan dilepas/dikirim, TIDAK mengunci koreksi — nominalnya disegarkan `segarkan`."""
    o = order or {}
    if not o.get("id") or o.get("status") in TUTUP:
        return ""
    from services import payment_report_service as prs
    nomor = o.get("number") or o["id"]
    laporan = (await prs.laporan_tertunda([o["id"]])).get(o["id"]) or []
    if laporan:
        return PESAN_KUNCI_LAPORAN.format(nomor=nomor, laporan=", ".join(x for x in laporan if x) or "-")
    from services.nilai_pengaturan import nilai
    if not _belum_dilepas(o):
        return ""
    if str(await nilai(KUNCI_UBAH, o.get("entity_id") or "")).strip().lower() == "boleh":
        return ""
    pesanan = {c["code"] async for c in db[COLL].find({"order_id": o["id"], "order_level": True},
                                                      {"_id": 0, "code": 1})}
    items = [it for it in (await instruction_for(o))["items"] if it["pay_code"] in pesanan]
    if not items:
        return ""
    rincian = ", ".join(f"kode {it['pay_code']} {rupiah(it['amount'])}" for it in items)
    return PESAN_KUNCI_INSTRUKSI.format(nomor=nomor, rincian=rincian)


async def rekening_bank_token(entity_id: Optional[str], doc: Dict[str, Any]) -> str:
    """Penyedia token naskah `{{rekening_bank}}` (KP-T6): potret rekening tujuan pesanan, lalu rekening bawaan
    `transfer` PT; tanpa keduanya kosong."""
    acc = (doc or {}).get("_receiving_account") or {}
    if acc.get("account_number"):
        return teks_rekening(acc)
    if not entity_id:
        return ""
    from services import bank_account_change_service as bacs
    try:
        rows = await bacs.daftar_penerima(entity_id, "transfer")
    except HTTPException:
        return ""   # cara bayar transfer dimatikan untuk PT ini
    bawaan = next((r for r in rows if r.get("is_default")), None)
    return teks_rekening(bawaan) if bawaan else ""
