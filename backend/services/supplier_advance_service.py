"""Kas & Bank bagian 4 (C8) — buku pembantu uang muka pemasok per PT, penahan pindah saldonya, dan daftar uang muka
terbuka (karyawan & pemasok) dibanding saldo akunnya.

Rancangan: `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.4, §5.5, §7.9.1, §7.9.2.

* **Buku pembantu** (`subledger`, §7.9.1) — dihitung dari DOKUMEN PT itu, per pemasok, hanya yang jurnalnya sudah terbit
  (dan tidak dibalik): kas `ap_advance` PT itu (kelebihan bayar tagihan & keputusan selisih bayar "jadi uang muka")
  − potongan kontrabon `supplier_advance` yang SUDAH terjurnal + kasus "lebih bayar pemasok" aksi `uang_muka_supplier`
  − pengembalian dana kasus aksi `terima_refund_supplier`. Ini sumber yang sama dengan jurnal yang menyentuh akun uang muka
  pemasok (`gl_service.akun_uang_muka_pemasok`), jadi sesudah PT pindah: saldo akun uang muka pemasok = total buku
  pembantu. `suppliers.advance_balance` (satu angka per pemasok untuk SEMUA PT, tidak turun oleh potongan kontrabon) hanya
  keterangan (`advance_balance_info`), bukan penahan.
* **Penahan** (`penahan`, §7.9.2) — dokumen uang muka pemasok PT itu yang jurnalnya belum terbit (kontrabon belum dibayar
  yang memuat potongan uang muka, jurnal potongan gagal, kas uang muka yang jurnalnya gagal/tertunda/sedang dibatalkan,
  penyelesaian kasus yang belum tuntas) dan baris pemasok bernilai negatif ("periksa kasus"). Selama ada penahan, pindah
  saldo tidak bisa disiapkan atau disetujui.
* **Uang muka terbuka** (`uang_muka_terbuka`, §5.5; baca saja) — karyawan: PD terbuka per pemegang (cair belum di-LPJ,
  atau sisa LPJ yang belum kembali) dibanding saldo akun uang muka karyawan (1-1400); pemasok: buku pembantu dibanding saldo
  akun uang muka pemasok PT (PT sudah pindah), atau digabung ke 1-1400 dengan catatan (PT belum pindah). Dipakai layar
  dan butir tutup buku `uang_muka_cocok`.

G5-B (E7 + VB-4 + O9-3; konflik 2 gap 00 §c0) — SATU buku pembantu untuk dua KOLAM per jenis hutang (`ledger`, = potret
`ap_ledger` tagihan): `usaha` (pemasok produk & mitra makloon; akun `akun_uang_muka_pemasok`) dan `biaya` (pemasok
non-produk; akun `hutang.uang_muka_vendor_biaya`, bawaan 1-1420). Sumber baru: Uang Muka Pemasok (UMP) dibayar & terjurnal
(+, `dari_ump`), pemakaian `uang_muka_pemakaian` terjurnal (− potongan tagihan/faktur makloon `dipotong_tagihan`, −
pengembalian & jaminan hangus `kembali_hangus`). Kas lebih bayar `ap_advance` dan potongan kontrabon dibaca per jenis hutang
dokumennya; kasus "lebih bayar pemasok" hanya kolam usaha. `uang_muka_tersedia(PT, pihak, jenis hutang)` = sumber
terjurnal (lebih bayar, kasus, UMP; TANPA jaminan) − pemakaian bernama (potongan kontrabon, pemakaian dipesan/diterapkan)
− pengembalian dana kasus, tertua dulu (FIFO). Semua pembaca membaca per (pihak, PT, jenis hutang), bukan
`suppliers.advance_balance` (keterangan, semua PT).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, rupiah, to_cents
from db import db

AKSI_UANG_MUKA = "uang_muka_supplier"       # kasus "lebih bayar pemasok" → uang muka (Dr uang muka / Cr 2-1100)
AKSI_REFUND = "terima_refund_supplier"      # kasus → pemasok mengembalikan uang (Dr kas / Cr uang muka)
KOLOM = ("dari_kas", "dipotong_terjurnal", "dari_kasus", "refund_kasus", "dari_ump", "dipotong_tagihan",
         "kembali_hangus")
TANDA = {"dari_kas": 1, "dipotong_terjurnal": -1, "dari_kasus": 1, "refund_kasus": -1, "dari_ump": 1,
         "dipotong_tagihan": -1, "kembali_hangus": -1}
#: G5-B — jenis hutang kolam uang muka (= `gl_service.LEDGER_USAHA` / `LEDGER_BIAYA`).
USAHA, BIAYA = "usaha", "biaya"
#: G5-B — pemakaian yang masih menahan uang muka (dipesan pintu yang sedang berjalan, atau sudah diterapkan).
PEMAKAIAN_HIDUP = ("dipesan", "diterapkan")
PINTU_POTONG = ("bayar_tagihan", "faktur_makloon")
KOLAM_KUNCI = "uang_muka_kunci"


def _q_ledger(ledger: str) -> Any:
    return BIAYA if ledger == BIAYA else {"$ne": BIAYA}


def _lg(v: Any) -> str:
    return BIAYA if str(v or "") == BIAYA else USAHA

KET_1400_BIAYA = "Akun ini juga memuat biaya dibayar dimuka; selisih sebesar biaya dibayar dimuka itu wajar."
KET_1400_PEMASOK = ("Akun ini masih memuat uang muka pemasok sampai PT ini memindah saldonya ke akun Uang Muka "
                    "Pemasok (Pindah saldo uang muka pemasok).")


async def _jurnal_banyak(kunci: List[Tuple[str, str]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(source_type, source_id): jurnal tidak-void} — satu kueri per jenis jurnal (bukan satu per dokumen)."""
    per: Dict[str, set] = {}
    for st, sid in kunci:
        per.setdefault(st, set()).add(sid)
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for st, sids in per.items():
        async for je in db.journal_entries.find({"source_type": st, "source_id": {"$in": sorted(sids)},
                                                 "status": {"$ne": "void"}}, {"_id": 0}):
            out.setdefault((st, je.get("source_id") or ""), je)
    return out


async def _dibalik(jes: List[Dict[str, Any]]) -> set:
    """Id jurnal yang pembaliknya SUDAH terbit — aturannya tetap satu (`gl_service.reversal_of`), tetapi hanya jurnal yang
    bertanda dibalik atau dirujuk jurnal pembalik (dicari berkelompok) yang diperiksa satu per satu."""
    from services import gl_service as gl
    if not jes:
        return set()
    dirujuk = {(r.get("ref") or {}).get("reverses_entry_id") async for r in db.journal_entries.find(
        {"ref.reverses_entry_id": {"$in": [je["id"] for je in jes]}, "status": {"$ne": "void"}},
        {"_id": 0, "ref.reverses_entry_id": 1})}
    warisan = set(await _jurnal_banyak(
        [(gl.jenis_pembalik(je.get("source_type")), je.get("source_id") or "") for je in jes]))
    calon = [je for je in jes if je["id"] in dirujuk
             or (gl.jenis_pembalik(je.get("source_type")), je.get("source_id") or "") in warisan
             or any(je.get(k) for k in ("reversed_by_entry_id", "reversal_id", "reversed"))]
    return {je["id"] for je in calon if await gl.reversal_of(je)}


def _keadaan(je: Optional[Dict[str, Any]], dibalik: set) -> str:
    """Keadaan jurnal dokumen: `belum` (tidak ada jurnal), `dibalik` (pembalik terbit — bersih nol), `membalik`
    (pembalikan sedang berjalan, `reversed_by_entry_id: "pending"` — jurnal asli masih berdiri), `terjurnal`."""
    if not je:
        return "belum"
    if je["id"] in dibalik:
        return "dibalik"
    return "membalik" if je.get("reversed_by_entry_id") == "pending" else "terjurnal"


def _kata(keadaan: str, batal: bool = False) -> str:
    return "sedang dibatalkan" if batal else "sedang dibalik" if keadaan == "membalik" else "belum terbit"


async def _baca(entity_id: str, *, berdiri: bool = False, pt_luas: bool = True, ledger: str = USAHA) -> Tuple[
        List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, str]]:
    """Semua dokumen uang muka pemasok PT itu → (gerak `[{supplier_id, kolom, sen}]`, tertunda `[{jenis, nomor,
    kalimat}]`, nama pemasok dari dokumen `{supplier_id: nama}`).

    Bawaan (buku pembantu & penahan): dokumen dihitung bila jurnalnya terbit dan tidak sedang dibalik/dibatalkan; jurnal
    yang belum terbit, sedang dibalik, atau kas yang sedang dibatalkan → `tertunda` (penahan §7.9.2). `berdiri=True`
    (jurnal susulan pindah saldo): dokumen dihitung selama jurnal aslinya masih berdiri di buku besar — termasuk yang
    pembalikannya belum terbit — karena pembalik itu kelak dialihkan ke akun uang muka pemasok
    (`gl_service.baris_uang_muka_pemasok`).

    `pt_luas=False` (gelombang akhir M10) — pemeriksaan PT-luas jurnal uang muka pemasok yang sedang dibalik (hanya
    menambah `tertunda`, tidak mengubah gerak) dilewati: pembaca yang hanya butuh buku pembantu (`subledger`: butir tutup
    buku, Uang muka terbuka) tidak memindai jurnal PT.

    G5-B — `ledger` = kolam yang dibaca (`usaha` bawaan = perilaku sebelum G5-B ditambah UMP & pemakaian; `biaya` =
    uang muka & jaminan vendor non-produk, 1-1420)."""
    from services import gl_service as gl
    gerak: List[Dict[str, Any]] = []
    tertunda: List[Dict[str, Any]] = []
    nama: Dict[str, str] = {}
    ditandai: set = set()   # id jurnal yang sudah menjadi penahan (pemeriksaan PT-luas tidak menggandakannya)

    def catat(sid: str, kolom: str, sen: int) -> None:
        if sen:
            gerak.append({"supplier_id": sid or "", "kolom": kolom, "sen": sen})

    def nilai(keadaan: str, batal: bool = False) -> str:
        """`hitung` | `tertunda` | `lewat` untuk satu dokumen."""
        if keadaan == "dibalik":
            return "lewat"
        if keadaan == "belum":
            return "tertunda"
        return "hitung" if berdiri or (keadaan == "terjurnal" and not batal) else "tertunda"

    def tahan(je: Optional[Dict[str, Any]], jenis: str, nomor: str, kalimat: str) -> None:
        tertunda.append({"jenis": jenis, "nomor": nomor, "kalimat": kalimat})
        if je:
            ditandai.add(je["id"])

    # ── Dokumen ───────────────────────────────────────────────────────────────────────────────────────────────────────
    # (1) Kas `ap_advance` — kelebihan bayar tagihan PT itu (juga keputusan selisih bayar "jadi uang muka"). G5-B —
    #     kolam = jenis hutang potret tagihan yang dilebihbayar (tagihan biaya → kolam biaya, 1-1420).
    kas = [t async for t in db.cash_transactions.find(
        {"ref_type": "ap_advance", "entity_id": entity_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1, "ref_id": 1, "ref_number": 1, "amount": 1, "voiding": 1,
         "counterparty_name": 1})]
    tagihan = {b["id"]: b async for b in db.vendor_bills.find(
        {"id": {"$in": sorted({t.get("ref_id") or "" for t in kas})}},
        {"_id": 0, "id": 1, "supplier_id": 1, "supplier_name": 1, "bill_number": 1, "ap_ledger": 1})}
    kas = [t for t in kas if _lg((tagihan.get(t.get("ref_id") or "") or {}).get("ap_ledger")) == ledger]
    # (2) Potongan kontrabon `supplier_advance` PT itu (jurnal Cr uang muka terbit saat kontrabon dibayar,
    #     `ap_payment_service._post_journals`). G5-B — kolam = jenis hutang potret kontrabon.
    potongan = [(cb, d) async for cb in db.contra_bons.find(
        {"entity_id": entity_id, "deductions.kind": "supplier_advance", "ap_ledger": _q_ledger(ledger)},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "supplier_id": 1, "supplier_name": 1, "deductions": 1})
        for d in cb.get("deductions") or []
        if d.get("kind") == "supplier_advance" and d.get("posts_gl") and to_cents(d.get("amount")) > 0]
    # (3) Kasus "lebih bayar pemasok" PT itu — uang muka (jurnal `finance_case` `{kasus}:ap_adv…`) dan pengembalian
    #     dana (kas masuk `ref_type=finance_case`). G5-B — hanya kolam usaha (pemasok non-produk ditolak di kasus).
    kasus = [] if ledger == BIAYA else [c async for c in db.finance_cases.find(
        {"entity_id": entity_id, "$or": [{"resolution_intent.action": {"$in": [AKSI_UANG_MUKA, AKSI_REFUND]}},
                                         {"resolution.action": {"$in": [AKSI_UANG_MUKA, AKSI_REFUND]}}]},
        {"_id": 0, "id": 1, "number": 1, "supplier_id": 1, "resolution_intent": 1, "resolution": 1, "uang_muka_ditarik": 1})]
    jurnal_kasus: Dict[str, List[Dict[str, Any]]] = {}
    if kasus:
        async for je in db.journal_entries.find({"source_type": "finance_case", "entity_id": entity_id,
                                                 "source_id": {"$regex": r":ap_adv(:|$)"}, "status": {"$ne": "void"}},
                                                {"_id": 0}):
            jurnal_kasus.setdefault((je.get("source_id") or "").split(":")[0], []).append(je)
    kas_refund: Dict[str, List[Dict[str, Any]]] = {}
    async for t in db.cash_transactions.find(
            {"ref_type": "finance_case", "ref_id": {"$in": [c["id"] for c in kasus]}, "direction": "in",
             "entity_id": entity_id, "status": {"$ne": "void"}},
            {"_id": 0, "id": 1, "number": 1, "ref_id": 1, "amount": 1, "voiding": 1}):
        kas_refund.setdefault(t["ref_id"], []).append(t)
    # (4) G5-B — Uang Muka Pemasok (UMP) yang sudah dibayar (jurnal kas Dr uang muka / Cr kas).
    umps = [u async for u in db.supplier_prepayments.find(
        {"entity_id": entity_id, "status": "paid", "ledger": _q_ledger(ledger)},
        {"_id": 0, "id": 1, "number": 1, "pihak_id": 1, "pihak_nama": 1, "amount": 1, "pembayaran": 1})]
    # (5) G5-B — pemakaian uang muka (potong tagihan / faktur makloon, hangus: jurnal `uang_muka_pemakaian`; kembali:
    #     jurnal kas masuk).
    pakai = [p async for p in db.uang_muka_pemakaian.find(
        {"entity_id": entity_id, "ledger": _q_ledger(ledger), "status": {"$in": list(PEMAKAIAN_HIDUP)}},
        {"_id": 0, "id": 1, "pintu": 1, "status": 1, "pihak_id": 1, "pihak_nama": 1, "nominal": 1, "kas_id": 1,
         "dokumen_nomor": 1})]
    # ── Jurnalnya, berkelompok ────────────────────────────────────────────────────────────────────────────────────────
    jurnal = await _jurnal_banyak(
        [("cash_transaction", t["id"]) for t in kas]
        + [("contra_bon_deduction", f"{cb['id']}:{d.get('id')}") for cb, d in potongan]
        + [("cash_transaction", t["id"]) for ts in kas_refund.values() for t in ts]
        + [("cash_transaction", (u.get("pembayaran") or {}).get("cash_txn_id") or "") for u in umps]
        + [("cash_transaction", p.get("kas_id") or "") if p.get("pintu") == "kembali"
           else ("uang_muka_pemakaian", p["id"]) for p in pakai])
    dibalik = await _dibalik(list(jurnal.values()) + [je for js in jurnal_kasus.values() for je in js])

    for t in kas:
        b = tagihan.get(t.get("ref_id") or "") or {}
        sid = b.get("supplier_id") or ""
        nama.setdefault(sid, b.get("supplier_name") or t.get("counterparty_name") or "")
        je = jurnal.get(("cash_transaction", t["id"]))
        keadaan, batal = _keadaan(je, dibalik), bool(t.get("voiding"))
        n = nilai(keadaan, batal)
        if n == "hitung":
            catat(sid, "dari_kas", to_cents(t.get("amount")))
        elif n == "tertunda":
            nomor = t.get("number") or t["id"]
            tahan(je, "kas_tertunda", nomor, (
                f"Jurnal kas uang muka pemasok {nomor} ({rupiah(t.get('amount'))}, tagihan "
                f"{t.get('ref_number') or b.get('bill_number') or '—'}) {_kata(keadaan, batal)}. Ulangi di "
                "Keuangan › Posting Gagal, atau tunggu pembatalan/pembalikannya selesai."))

    for cb, d in potongan:
        sid = cb.get("supplier_id") or ""
        nama.setdefault(sid, cb.get("supplier_name") or "")
        sen = to_cents(d.get("amount"))
        je = jurnal.get(("contra_bon_deduction", f"{cb['id']}:{d.get('id')}"))
        keadaan = _keadaan(je, dibalik)
        n = nilai(keadaan)
        nomor = cb.get("number") or cb["id"]
        if n == "hitung":
            catat(sid, "dipotong_terjurnal", sen)
        elif n != "tertunda" or cb.get("status") == "cancelled":
            continue
        elif keadaan == "membalik":
            tahan(je, "potongan_gagal", nomor, (
                f"Jurnal potongan uang muka pemasok {rupiah(from_cents(sen))} kontrabon {nomor} sedang dibalik. Muat "
                "ulang sebentar lagi; bila tidak berubah, laporkan nomornya ke Admin."))
        elif d.get("applied_at") or cb.get("status") == "paid":
            tahan(je, "potongan_gagal", nomor, (
                f"Jurnal potongan uang muka pemasok {rupiah(from_cents(sen))} kontrabon {nomor} belum terbit. "
                "Ulangi di Keuangan › Posting Gagal."))
        else:
            tahan(je, "kontrabon_belum_dibayar", nomor, (
                f"Kontrabon {nomor} ({cb.get('supplier_name') or 'pemasok'}) memuat potongan uang muka pemasok "
                f"{rupiah(from_cents(sen))} yang belum dibayar. Bayar atau batalkan kontrabonnya dulu."))

    for c in kasus:
        niat = c.get("resolution_intent") or {}
        aksi = niat.get("action") or (c.get("resolution") or {}).get("action") or ""
        sid = (niat.get("payload") or {}).get("supplier_id") or c.get("supplier_id") or ""
        nomor = c.get("number") or c["id"]
        ditahan = niat.get("status") == "pending"
        if ditahan:
            tahan(None, "kasus_tertunda", nomor, (
                f"Penyelesaian kasus {nomor} (uang muka pemasok) belum tuntas — jurnalnya belum terbit. Ulangi di "
                "Keuangan › Posting Gagal."))
        if aksi == AKSI_UANG_MUKA:
            for je in jurnal_kasus.get(c["id"], []):
                keadaan = _keadaan(je, dibalik)
                batal = bool(c.get("uang_muka_ditarik"))   # P1-F — ditarik bersama pembayaran asalnya, pembaliknya belum terbit
                n = nilai(keadaan, batal)
                if n == "hitung":
                    catat(sid, "dari_kasus", to_cents(je.get("total_debit")))
                elif n == "tertunda" and ditahan:
                    ditandai.add(je["id"])   # gelombang akhir M5 — kasus ini sudah ditahan: satu kalimat per kasus
                elif n == "tertunda":
                    tahan(je, "kasus_tertunda", nomor, (
                        f"Jurnal {je.get('number') or je['id']} kasus {nomor} (uang muka pemasok) {_kata(keadaan, batal)}. Muat "
                        "ulang sebentar lagi; bila tidak berubah, laporkan nomornya ke Admin."))
            continue
        for t in kas_refund.get(c["id"], []):
            je = jurnal.get(("cash_transaction", t["id"]))
            keadaan, batal = _keadaan(je, dibalik), bool(t.get("voiding"))
            n = nilai(keadaan, batal)
            if n == "hitung":
                catat(sid, "refund_kasus", to_cents(t.get("amount")))
            elif n == "tertunda" and ditahan:
                if je:
                    ditandai.add(je["id"])   # gelombang akhir M5 — kasus ini sudah ditahan: satu kalimat per kasus
            elif n == "tertunda":
                tahan(je, "kasus_tertunda", nomor, (
                    f"Kas pengembalian dana {t.get('number') or t['id']} kasus {nomor} ({rupiah(t.get('amount'))}): "
                    f"jurnalnya {_kata(keadaan, batal)}. Ulangi di Keuangan › Posting Gagal, atau tunggu "
                    "pembatalan/pembalikannya selesai."))

    for u in umps:   # G5-B (4)
        sid = u.get("pihak_id") or ""
        nama.setdefault(sid, u.get("pihak_nama") or "")
        je = jurnal.get(("cash_transaction", (u.get("pembayaran") or {}).get("cash_txn_id") or ""))
        keadaan = _keadaan(je, dibalik)
        n = nilai(keadaan)
        if n == "hitung":
            catat(sid, "dari_ump", to_cents(u.get("amount")))
        elif n == "tertunda":
            nomor = u.get("number") or u["id"]
            tahan(je, "ump_tertunda", nomor, (
                f"Jurnal pembayaran uang muka pemasok {nomor} ({rupiah(u.get('amount'))}, "
                f"{u.get('pihak_nama') or 'pemasok'}) {_kata(keadaan)}. Ulangi di Keuangan › Posting Gagal."))

    for p in pakai:  # G5-B (5)
        sid = p.get("pihak_id") or ""
        nama.setdefault(sid, p.get("pihak_nama") or "")
        kunci = (("cash_transaction", p.get("kas_id") or "") if p.get("pintu") == "kembali"
                 else ("uang_muka_pemakaian", p["id"]))
        je = jurnal.get(kunci)
        keadaan = _keadaan(je, dibalik)
        n = nilai(keadaan)
        kolom = "dipotong_tagihan" if p.get("pintu") in PINTU_POTONG else "kembali_hangus"
        nomor = p.get("dokumen_nomor") or p["id"]
        if n == "hitung":
            catat(sid, kolom, to_cents(p.get("nominal")))
        elif n == "tertunda":
            sebab = ("sedang diproses (belum diterapkan)" if p.get("status") == "dipesan" else _kata(keadaan))
            tahan(je, "pemakaian_tertunda", nomor, (
                f"Pemakaian uang muka {rupiah(p.get('nominal'))} ({nomor}, {p.get('pihak_nama') or 'pemasok'}) — "
                f"jurnalnya {sebab}. Lanjutkan pembayarannya, atau ulangi di Keuangan › Posting Gagal."))

    # ── PT-luas (pola KB-1 `pembalik_tertunda`): jurnal uang muka pemasok yang sedang dibalik, apa pun dokumennya ─────
    if pt_luas and not berdiri and ledger == USAHA:
        async for je in db.journal_entries.find({"entity_id": entity_id, "reversed_by_entry_id": "pending",
                                                 "status": {"$ne": "void"}}, {"_id": 0}):
            if je["id"] not in ditandai and await gl.jurnal_uang_muka_pemasok(je):
                tahan(je, "pembalik_tertunda", je.get("number") or je["id"], (
                    f"Jurnal {je.get('number') or je['id']} (uang muka pemasok) sedang dibalik. Muat ulang sebentar "
                    "lagi; bila tidak berubah, prosesnya terhenti: laporkan nomornya ke Admin."))
    return gerak, tertunda, nama


def _baris(gerak: List[Dict[str, Any]], nama: Dict[str, str]) -> List[Dict[str, Any]]:
    per: Dict[str, Dict[str, int]] = {}
    for g in gerak:
        per.setdefault(g["supplier_id"], {k: 0 for k in KOLOM})[g["kolom"]] += g["sen"]
    out = []
    for sid, sen in per.items():
        sisa = sum(TANDA[k] * v for k, v in sen.items())
        out.append({"supplier_id": sid, "nama": nama.get(sid) or "", "_sisa": sisa,
                    **{k: from_cents(v) for k, v in sen.items()}, "sisa": from_cents(sisa)})
    out.sort(key=lambda r: ((r["nama"] or "").lower(), r["supplier_id"]))
    return out


async def subledger(entity_id: str, ledger: str = USAHA) -> Dict[str, Any]:
    """Buku pembantu uang muka pemasok PT `entity_id` (§7.9.1). → `{baris: [{supplier_id, nama, dari_kas,
    dipotong_terjurnal, dari_kasus, refund_kasus, dari_ump, dipotong_tagihan, kembali_hangus, sisa}], total,
    advance_balance_info: [{supplier_id, nama, advance_balance, sisa, kalimat}]}` — `advance_balance_info` = pemasok yang
    saldo kartunya (`advance_balance`, semua PT) berbeda dengan buku pembantu PT ini (keterangan saja; hanya kolam usaha).
    G5-B — `ledger` = kolam (`usaha` bawaan, `biaya` = uang muka & jaminan vendor non-produk)."""
    gerak, _tertunda, nama = await _baca(entity_id, pt_luas=False, ledger=ledger)   # penahan dibuang
    return await _susun(gerak, nama, info=ledger == USAHA)


async def sisa_pemasok(entity_id: str, supplier_id: str, *, kecuali_kasus: str = "") -> float:
    """G1-A (09-CC-01, keputusan B7) — sisa uang muka satu pemasok di PT `entity_id`, dasar pengembalian dana lewat kasus.

    = buku pembantu PT itu untuk pemasok itu (dokumen berjurnal, `_baca`) − niat pengembalian dana kasus LAIN di PT itu
    yang masih `pending` dan kasnya belum terjurnal (dua kasus tidak boleh sama-sama mengembalikan uang muka yang sama).
    `kecuali_kasus` = kasus yang sedang diperiksa. `suppliers.advance_balance` (semua PT) tidak dipakai.
    G5-B — juga dikurangi pemakaian yang sudah dipesan tetapi belum terjurnal (potongan kontrabon yang belum dibayar,
    potongan bayar tagihan/faktur makloon yang sedang berjalan) dan jaminan UMP yang masih bersisa (jaminan tidak
    dikembalikan lewat kasus): pengembalian tidak boleh memakai uang muka yang sudah dijanjikan ke dokumen lain.

    P1-F (R1-9) — janji dan niat dibaca SEBELUM buku pembantunya. Dibaca sesudahnya, potongan yang jurnalnya terbit di
    antara dua bacaan tidak terhitung di mana pun, dan uang muka yang sama keluar dua kali. Urutan ini paling buruk
    menghitungnya dua kali: ditolak, lalu berhasil saat diulang."""
    sen = -await _dipesan_belum_terjurnal(entity_id, supplier_id, USAHA)
    async for c in db.finance_cases.find({"entity_id": entity_id, "id": {"$ne": kecuali_kasus or "__tanpa__"},
                                          "resolution_intent.status": "pending",
                                          "resolution_intent.action": AKSI_REFUND},
                                         {"_id": 0, "id": 1, "supplier_id": 1, "resolution_intent": 1}):
        p = (c.get("resolution_intent") or {}).get("payload") or {}
        if (p.get("supplier_id") or c.get("supplier_id") or "") != supplier_id:
            continue
        sudah = 0
        async for t in db.cash_transactions.find({"ref_type": "finance_case", "ref_id": c["id"], "direction": "in",
                                                  "entity_id": entity_id, "status": {"$ne": "void"}},
                                                 {"_id": 0, "id": 1, "amount": 1}):
            if await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": t["id"],
                                                  "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
                sudah += to_cents(t.get("amount"))   # sudah terhitung di buku pembantu (`refund_kasus`)
        sen -= max(0, to_cents(p.get("amount")) - sudah)
    gerak, _tertunda, _nama = await _baca(entity_id, pt_luas=False)
    return from_cents(sen + sum(TANDA[g["kolom"]] * g["sen"] for g in gerak if g["supplier_id"] == supplier_id))


async def pesan_lebih_sisa(entity_id: str, supplier: Dict[str, Any], nominal: float, sisa: float) -> str:
    """Kalimat penolakan pengembalian dana yang melebihi sisa uang muka PT kasus, menyebut PT yang memegang uang muka
    pemasok itu (dihitung hanya saat menolak)."""
    from services.cash_ledger import _nama_pt
    sid = supplier.get("id") or ""
    lain: List[str] = []
    async for e in db.business_entities.find({"id": {"$nin": [entity_id, "all", ""]}}, {"_id": 0, "id": 1}):
        s = await sisa_pemasok(e["id"], sid)
        if s > 0.005:
            lain.append(f"{await _nama_pt(e['id'])} ({rupiah(s)})")
    kalimat = (f"Pengembalian {rupiah(nominal)} melebihi sisa uang muka {supplier.get('name') or sid} di "
               f"{await _nama_pt(entity_id)} ({rupiah(sisa)}).")
    if lain:
        kalimat += (f" Uang muka pemasok ini tercatat di {', '.join(lain)} — catat pengembaliannya lewat kasus di PT "
                    "asal uang muka.")
    return kalimat


async def _susun(gerak: List[Dict[str, Any]], nama: Dict[str, str], *, info: bool = True) -> Dict[str, Any]:
    baris = _baris(gerak, nama)
    if not info:   # G5-B — kolam biaya: tanpa pembanding `advance_balance` (keterangan lama kolam usaha)
        total = sum(r.pop("_sisa") for r in baris)
        return {"baris": baris, "total": from_cents(total), "advance_balance_info": []}
    kartu = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": [r["supplier_id"] for r in baris]}},
                                                        {"_id": 0, "id": 1, "name": 1, "advance_balance": 1})}
    info = []
    for r in baris:
        s = kartu.get(r["supplier_id"]) or {}
        r["nama"] = s.get("name") or r["nama"] or r["supplier_id"] or "(pemasok tanpa kartu)"
        if s and to_cents(s.get("advance_balance")) != r["_sisa"]:
            info.append({"supplier_id": r["supplier_id"], "nama": r["nama"],
                         "advance_balance": from_cents(to_cents(s.get("advance_balance"))), "sisa": r["sisa"],
                         "kalimat": (f"Saldo uang muka di kartu pemasok {r['nama']} {rupiah(s.get('advance_balance'))} "
                                     f"(semua PT, tidak berkurang oleh potongan kontrabon) berbeda dengan buku pembantu "
                                     f"PT ini {rupiah(r['sisa'])} — hanya keterangan.")})
    total = sum(r.pop("_sisa") for r in baris)
    return {"baris": baris, "total": from_cents(total), "advance_balance_info": info}


async def total_berdiri(entity_id: str) -> int:
    """Total buku pembantu (sen) dari dokumen yang jurnal aslinya masih berdiri di buku besar — termasuk yang
    pembalikannya belum terbit (`_baca(berdiri=True)`). Dipakai jurnal susulan pindah saldo sesudah penanda menyala."""
    gerak, _tertunda, _nama = await _baca(entity_id, berdiri=True)
    return sum(TANDA[g["kolom"]] * g["sen"] for g in gerak)


async def penahan(entity_id: str) -> List[Dict[str, Any]]:
    """Penahan pindah saldo uang muka pemasok PT `entity_id` (§7.9.2) → `[{jenis, nomor, kalimat}]` (kosong = boleh):
    dokumen yang jurnal uang mukanya belum terbit, sedang dibalik, atau kasnya sedang dibatalkan
    (`kontrabon_belum_dibayar`, `potongan_gagal`, `kas_tertunda`, `kasus_tertunda`), jurnal uang muka pemasok PT yang
    sedang dibalik tanpa dokumen terbaca (`pembalik_tertunda`), dan pemasok bernilai negatif (`baris_negatif`)."""
    hasil = await bacaan_pindah(entity_id)
    return hasil["penahan"]


async def bacaan_pindah(entity_id: str) -> Dict[str, Any]:
    """Satu bacaan untuk pratinjau pindah saldo: buku pembantu + penahan (dokumen dibaca sekali)."""
    gerak, tertunda, nama = await _baca(entity_id)
    sl = await _susun(gerak, nama)
    negatif = [{"jenis": "baris_negatif", "nomor": r["nama"], "kalimat": (
        f"Uang muka pemasok {r['nama']} di PT ini bernilai negatif ({rupiah(r['sisa'])}) — periksa kasus "
        "pengembalian dana dan potongan kontrabon pemasok itu (mungkin uang mukanya tercatat di PT lain).")}
        for r in sl["baris"] if to_cents(r["sisa"]) < 0]
    return {**sl, "penahan": tertunda + negatif}


# ── Uang muka terbuka (karyawan & pemasok) vs saldo akun ─────────────────────────────────────────────────────────────
_PROYEKSI_PD = {"_id": 0, "id": 1, "number": 1, "entity_id": 1, "kegiatan": 1, "status": 1, "pemegang": 1,
                "created_by": 1, "created_by_id": 1, "total_amount": 1, "disbursement.amount": 1,
                "disbursement.disbursed_at": 1, "lpj_jatuh_tempo": 1}
_PROYEKSI_LPJ = {"_id": 0, "number": 1, "cash_advance_id": 1, "sisa_dikembalikan": 1}
SISA_DI_TANGAN = ("open", "returning")


async def pd_terbuka(entity_id: str) -> List[Dict[str, Any]]:
    """PD PT itu yang uangnya masih di tangan pemegang (yang tersisa di akun uang muka karyawan): dicairkan dan LPJ-nya
    belum terjurnal (sisa = nominal cair), atau LPJ terjurnal dengan sisa yang belum dikembalikan (open/returning).
    Dibaca terarah: PD `disbursed` + PD `settled` yang LPJ-nya masih bersisa di tangan (bukan seluruh riwayat), dengan
    proyeksi. Pemegang = `cash_advance_service.pemegang` (Tugas 2). Tenggat LPJ (`lpj_jatuh_tempo`, `tenggat_status`,
    `tenggat_hari_lewat`) = `cash_advance_service.tenggat_banyak` — sama dengan Kas Kecil, juga untuk PD yang cair
    sebelum fitur tenggat aktif (tanpa potret; gelombang akhir M7)."""
    from services import cash_advance_service as cas
    lpj = {s.get("cash_advance_id"): s async for s in db.cash_advance_settlements.find(
        {"entity_id": entity_id, "status": "posted_to_gl", "sisa_dikembalikan.status": {"$in": list(SISA_DI_TANGAN)}},
        _PROYEKSI_LPJ)}
    pds = [p async for p in db.cash_advances.find(
        {"entity_id": entity_id, "$or": [{"status": "disbursed"}, {"status": "settled", "id": {"$in": sorted(lpj)}}]},
        _PROYEKSI_PD)]
    cair_tanpa = [p["id"] for p in pds if p.get("status") == "disbursed" and p["id"] not in lpj]
    if cair_tanpa:   # LPJ sudah terjurnal tanpa sisa, tetapi status PD belum diperbarui
        lpj.update({s.get("cash_advance_id"): s async for s in db.cash_advance_settlements.find(
            {"cash_advance_id": {"$in": cair_tanpa}, "status": "posted_to_gl"}, _PROYEKSI_LPJ)})
    tenggat = await cas.tenggat_banyak(pds)
    out = []
    for p in pds:
        cair = to_cents((p.get("disbursement") or {}).get("amount") or p.get("total_amount"))
        s = lpj.get(p["id"])
        if s:
            sr = s.get("sisa_dikembalikan") or {}
            sisa = to_cents(sr.get("amount")) if sr.get("status") in SISA_DI_TANGAN else 0
        else:
            sisa = cair if p.get("status") == "disbursed" else 0
        if sisa <= 0:
            continue
        t = tenggat.get(p["id"]) or {}
        out.append({"id": p["id"], "number": p.get("number", ""), "kegiatan": p.get("kegiatan", ""),
                    "status": p.get("status", ""), "pemegang": cas.pemegang(p), "dicairkan": from_cents(cair),
                    "dipertanggungjawabkan": from_cents(cair - sisa) if s else 0.0, "sisa": from_cents(sisa),
                    "lpj_number": (s or {}).get("number", ""), "lpj_jatuh_tempo": t.get("jatuh_tempo") or "",
                    "tenggat_status": t.get("status"), "tenggat_hari_lewat": int(t.get("hari_lewat") or 0),
                    "_sen": sisa})
    out.sort(key=lambda r: (r["pemegang"]["nama"].lower(), r["number"]))
    return out


async def uang_muka_terbuka(entity_id: str) -> Dict[str, Any]:
    """`GET /api/uang-muka/terbuka?entity_id=` — daftar uang muka terbuka PT itu dibanding saldo akunnya (keadaan hari
    ini). → `{entity_id, pt, pemasok_pindah, aktif_sejak, karyawan: {pemegang: [{pemegang, pd, total}], total},
    pemasok: {baris, total, advance_balance_info, akun}, akun: [{akun, nama, saldo, daftar, selisih, isi, keterangan}]}`.
    PT belum pindah: satu baris akun 1-1400 dengan daftar = karyawan + pemasok (+ catatan); sudah pindah: 1-1400 vs
    karyawan dan akun uang muka pemasok vs buku pembantu. Pemegang dikelompokkan per orang (kunci kanonik
    `cash_advance_service.kunci_kanonik_banyak`: karyawan yang tertaut akun login = pengguna itu; gelombang akhir M4)."""
    from services import cash_advance_service as cas
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    from services import supplier_advance_mode as mode
    from services.cash_ledger import _nama_pt
    pds = await pd_terbuka(entity_id)
    kunci = await cas.kunci_kanonik_banyak(pds)
    per: Dict[str, Dict[str, Any]] = {}
    for p in pds:
        k = kunci.get(p["id"]) or ""
        if not cas.kunci_dikenal(k):   # PD sangat lama tanpa id pembuat: per nama
            k = f"{p['pemegang']['jenis']}:{p['pemegang']['id'] or p['pemegang']['nama']}"
        g = per.setdefault(k, {"pemegang": p["pemegang"], "pd": [], "_sen": 0})
        if p["pemegang"]["jenis"] == "pengguna" and g["pemegang"]["jenis"] != "pengguna":
            g["pemegang"] = p["pemegang"]   # satu orang: tampil sebagai penggunanya
        g["_sen"] += p["_sen"]
        g["pd"].append({x: v for x, v in p.items() if x != "_sen"})
    kelompok = sorted(({"pemegang": g["pemegang"], "pd": g["pd"], "total": from_cents(g["_sen"])} for g in per.values()),
                      key=lambda g: ((g["pemegang"]["nama"] or "").lower(), g["pemegang"]["id"]))
    sen_karyawan = sum(p["_sen"] for p in pds)
    sl = await subledger(entity_id)
    sen_pemasok = to_cents(sl["total"])
    pindah = await mode.aktif(entity_id)
    kode_k = await glm.account_for("kas_bank.uang_muka_karyawan", entity_id)
    kode_p = await glm.account_for("hutang.uang_muka_pemasok", entity_id)
    nama_akun = await gl.effective_accounts([kode_k, kode_p], entity_id)
    saldo_k = await gl.accounts_balance_cents(await glm.known_codes("kas_bank.uang_muka_karyawan", entity_id),
                                              entity_id)

    def baris(kode: str, saldo: int, daftar: int, isi: List[str], ket: List[str]) -> Dict[str, Any]:
        return {"akun": kode, "nama": (nama_akun.get(kode) or {}).get("name", ""), "saldo": from_cents(saldo),
                "daftar": from_cents(daftar), "selisih": from_cents(saldo - daftar), "isi": isi,
                "keterangan": " ".join(ket)}

    if pindah:
        saldo_p = await gl.accounts_balance_cents(await glm.known_codes("hutang.uang_muka_pemasok", entity_id),
                                                  entity_id)
        akun = [baris(kode_k, saldo_k, sen_karyawan, ["karyawan"], [KET_1400_BIAYA]),
                baris(kode_p, saldo_p, sen_pemasok, ["pemasok"], [])]
        akun_pemasok = kode_p
    else:
        akun = [baris(kode_k, saldo_k, sen_karyawan + sen_pemasok, ["karyawan", "pemasok"],
                      [KET_1400_PEMASOK, KET_1400_BIAYA])]
        akun_pemasok = kode_k
    # G5-B (VB-4; 09 §4.1-4) — uang muka & jaminan vendor non-produk (1-1420) vs buku pembantu kolam biaya. Baris tampil
    # bila PT memakai tagihan biaya atau akun/daftarnya tidak nol (PT lain tidak melihat baris kosong baru).
    from services import expense_bill_service as ebs
    sl_b = await subledger(entity_id, BIAYA)
    kode_b = await glm.account_for("hutang.uang_muka_vendor_biaya", entity_id)
    saldo_b = await gl.accounts_balance_cents(await glm.known_codes("hutang.uang_muka_vendor_biaya", entity_id),
                                              entity_id)
    sen_b = to_cents(sl_b["total"])
    if saldo_b or sen_b or await ebs.aktif(entity_id):
        nama_b = await gl.effective_accounts([kode_b], entity_id)
        nama_akun.update(nama_b)
        akun.append(baris(kode_b, saldo_b, sen_b, ["vendor_biaya"], []))
    return {"entity_id": entity_id, "pt": await _nama_pt(entity_id), "pemasok_pindah": pindah,
            "aktif_sejak": await mode.aktif_sejak(entity_id),
            "karyawan": {"pemegang": kelompok, "total": from_cents(sen_karyawan), "akun": kode_k},
            "pemasok": {**sl, "akun": akun_pemasok}, "vendor_biaya": {**sl_b, "akun": kode_b}, "akun": akun}


# ══ G5-B — pembaca "uang muka tersedia" per (PT, pihak, jenis hutang) + kunci kolam ══════════════════════════════════
async def versi_kolam(entity_id: str, pihak_id: str, ledger: str) -> int:
    """Versi kunci kolam (PT, pihak, jenis hutang); 0 = belum pernah ada penulis pengurang. Dibaca SEBELUM menilai
    tersedia; penulis pengurang menaikkannya dengan tulisan bersyarat versi itu (`naikkan_versi`)."""
    k = await db[KOLAM_KUNCI].find_one({"id": kunci_kolam(entity_id, pihak_id, ledger)}, {"_id": 0, "versi": 1}) or {}
    return int(k.get("versi") or 0)


def kunci_kolam(entity_id: str, pihak_id: str, ledger: str) -> str:
    return f"{entity_id}|{pihak_id}|{_lg(ledger)}"


async def naikkan_versi(entity_id: str, pihak_id: str, ledger: str, versi: int) -> bool:
    """Tulisan bersyarat: versi kolam masih `versi` → `versi + 1`. False = ada penulis pengurang lain di sela (pemanggil
    membatalkan catatan pemakaiannya dan menolak 409, tanpa uang bergerak)."""
    from core_utils import now_iso
    kid = kunci_kolam(entity_id, pihak_id, ledger)
    if versi <= 0:
        # Penulis PERTAMA kolam: `_id` = kunci kolam → sisipan kedua ditolak Mongo walau indeks unik `id`
        # (REQUIRED_UNIQUE_INDEXES `uang_muka_kunci.uq_id`) belum terpasang (G5-B putaran 1, butir 1).
        try:
            await db[KOLAM_KUNCI].insert_one({"_id": kid, "id": kid, "versi": 1, "updated_at": now_iso()})
            return True
        except Exception as exc:  # noqa: BLE001 — kunci ganda: penulis lain lebih dulu
            if "E11000" in str(exc) or "duplicate" in str(exc).lower():
                return False
            raise
    res = await db[KOLAM_KUNCI].update_one({"id": kid, "versi": versi},
                                           {"$inc": {"versi": 1}, "$set": {"updated_at": now_iso()}})
    return bool(res.modified_count)


async def _pakai_bernama(entity_id: str, pihak_id: str, ledger: str) -> Tuple[Dict[str, int], int]:
    """Pemakaian bernama per dokumen sumber (sen) + pemakaian tanpa sumber: potongan kontrabon `supplier_advance` yang
    masih dipegang kontrabon (bukan batal) dan pemakaian `uang_muka_pemakaian` yang dipesan/diterapkan."""
    from services import contra_bon_service as cbs
    per: Dict[str, int] = {}
    async for cb in db.contra_bons.find({"entity_id": entity_id, "supplier_id": pihak_id,
                                         "status": {"$in": list(cbs.HOLDING_STATUSES)},
                                         "deductions.kind": "supplier_advance", "ap_ledger": _q_ledger(ledger)},
                                        {"_id": 0, "deductions": 1}):
        for d in cb.get("deductions") or []:
            if d.get("kind") == "supplier_advance" and d.get("ref_id"):
                per[d["ref_id"]] = per.get(d["ref_id"], 0) + to_cents(d.get("amount"))
    async for p in db.uang_muka_pemakaian.find({"entity_id": entity_id, "pihak_id": pihak_id,
                                                "ledger": _q_ledger(ledger),
                                                "status": {"$in": list(PEMAKAIAN_HIDUP)}},
                                               {"_id": 0, "sumber": 1}):
        for x in p.get("sumber") or []:
            per[x.get("id") or ""] = per.get(x.get("id") or "", 0) + to_cents(x.get("nominal"))
    return per, 0


def _tgl(nilai: Any) -> str:
    """Tanggal buku WIB sumber uang muka (dulu 10 huruf pertama stempel UTC)."""
    from services.tanggal_hutang import tanggal
    return tanggal(nilai) or str(nilai or "")[:10]


async def sumber_uang_muka(entity_id: str, pihak_id: str, ledger: str) -> List[Dict[str, Any]]:
    """Dokumen sumber uang muka TERJURNAL pihak itu di PT itu (kolam jenis hutang), tertua dulu, TANPA jaminan:
    kas lebih bayar `ap_advance`, kasus "lebih bayar pemasok" (kolam usaha), UMP jenis uang muka yang dibayar. → `[{jenis,
    id, nomor, tanggal, total}]` (sen)."""
    out: List[Dict[str, Any]] = []
    bills = [b["id"] async for b in db.vendor_bills.find({"supplier_id": pihak_id, "entity_id": entity_id,
                                                          "ap_ledger": _q_ledger(ledger)}, {"_id": 0, "id": 1})]
    kas = [t async for t in db.cash_transactions.find(
        {"ref_type": "ap_advance", "ref_id": {"$in": bills}, "entity_id": entity_id, "status": {"$ne": "void"},
         "voiding": {"$ne": True}}, {"_id": 0, "id": 1, "number": 1, "amount": 1, "txn_date": 1, "gl_status": 1})] \
        if bills else []
    for t in kas:
        # Kas lama tanpa `gl_status` (sebelum PK-20) = terjurnal seperti dibaca BASIS; `pending`/`failed` belum.
        if (t.get("gl_status") or "posted") == "posted":
            out.append({"jenis": "ap_advance", "id": t["id"], "nomor": t.get("number", ""),
                        "tanggal": _tgl(t.get("txn_date")), "total": to_cents(t.get("amount"))})
    if _lg(ledger) == USAHA:
        async for c in db.finance_cases.find({"entity_id": entity_id, "resolution.action": AKSI_UANG_MUKA,
                                              "uang_muka_ditarik": {"$exists": False},   # P1-F — `uang_muka_mundur`
                                              "$or": [{"supplier_id": pihak_id},
                                                      {"resolution.payload.supplier_id": pihak_id}]},
                                             {"_id": 0, "id": 1, "number": 1, "resolved_at": 1, "created_at": 1}):
            sen = await _total_kasus(entity_id, c["id"])
            if sen > 0:
                out.append({"jenis": "kasus", "id": c["id"], "nomor": c.get("number", ""),
                            "tanggal": _tgl(c.get("resolved_at") or c.get("created_at")), "total": sen})
    async for u in db.supplier_prepayments.find({"entity_id": entity_id, "pihak_id": pihak_id, "status": "paid",
                                                 "jenis": {"$ne": "jaminan"}, "ledger": _q_ledger(ledger)},
                                                {"_id": 0, "id": 1, "number": 1, "amount": 1, "pembayaran": 1}):
        kas_u = await db.cash_transactions.find_one({"id": (u.get("pembayaran") or {}).get("cash_txn_id") or "__none__"},
                                                    {"_id": 0, "gl_status": 1}) or {}
        if kas_u.get("gl_status") == "posted":
            out.append({"jenis": "ump", "id": u["id"], "nomor": u.get("number", ""),
                        "tanggal": _tgl((u.get("pembayaran") or {}).get("txn_date")),
                        "total": to_cents(u.get("amount"))})
    out.sort(key=lambda x: (x["tanggal"], x["nomor"], x["id"]))
    return out


async def _total_kasus(entity_id: str, case_id: str) -> int:
    """Nilai uang muka kasus "lebih bayar pemasok" (sen) = Σ debit jurnal `ap_adv` kasus itu yang tidak void dan tidak dibalik."""
    sen = 0
    async for je in db.journal_entries.find({"source_type": "finance_case", "entity_id": entity_id,
                                             "source_id": {"$regex": f"^{case_id}:ap_adv(:|$)"}, "reversed": {"$ne": True},
                                             "status": {"$ne": "void"}}, {"_id": 0, "total_debit": 1}):
        sen += to_cents(je.get("total_debit"))
    return sen


async def sumber_menurut_ref(ref_id: str) -> Optional[Dict[str, Any]]:
    """G5-B putaran 2 (OS-1) — dokumen sumber uang muka menurut `ref_id` potongan kontrabon `supplier_advance`: kas lebih
    bayar (`cash_transactions`, rujukan lama), Uang Muka Pemasok dibayar (`ump_…`, tanpa jaminan), atau kasus "lebih bayar
    pemasok" (`fcs_…`). → `{jenis, id, nomor, total (sen), tanggal}` atau None (dokumennya tidak ada)."""
    if not ref_id:
        return None
    t = await db.cash_transactions.find_one({"id": ref_id}, {"_id": 0, "amount": 1, "number": 1, "txn_date": 1})
    if t:
        return {"jenis": "ap_advance", "id": ref_id, "nomor": t.get("number", ""), "total": to_cents(t.get("amount")),
                "tanggal": _tgl(t.get("txn_date"))}
    u = await db.supplier_prepayments.find_one({"id": ref_id, "status": "paid", "jenis": {"$ne": "jaminan"}},
                                               {"_id": 0, "amount": 1, "number": 1, "pembayaran": 1})
    if u:
        return {"jenis": "ump", "id": ref_id, "nomor": u.get("number", ""), "total": to_cents(u.get("amount")),
                "tanggal": _tgl((u.get("pembayaran") or {}).get("txn_date"))}
    c = await db.finance_cases.find_one({"id": ref_id, "resolution.action": AKSI_UANG_MUKA},
                                        {"_id": 0, "number": 1, "entity_id": 1, "resolved_at": 1, "created_at": 1})
    if c:
        return {"jenis": "kasus", "id": ref_id, "nomor": c.get("number", ""),
                "tanggal": _tgl(c.get("resolved_at") or c.get("created_at")),
                "total": await _total_kasus(c.get("entity_id") or "", ref_id)}
    return None


async def pemakaian_per_sumber(ref_ids: List[str]) -> Dict[str, int]:
    """Σ pemakaian hidup (dipesan/diterapkan: potong bayar tagihan, faktur makloon, kembali, hangus) per dokumen sumber."""
    out: Dict[str, int] = {}
    if not ref_ids:
        return out
    async for p in db.uang_muka_pemakaian.find({"status": {"$in": list(PEMAKAIAN_HIDUP)}, "sumber.id": {"$in": ref_ids}},
                                               {"_id": 0, "sumber": 1}):
        for x in p.get("sumber") or []:
            if x.get("id") in ref_ids:
                out[x["id"]] = out.get(x["id"], 0) + to_cents(x.get("nominal"))
    return out


async def _refund_kasus(entity_id: str, pihak_id: str) -> List[Tuple[str, int]]:
    """Pengembalian dana lewat kasus (terjurnal + niat yang tertunda) pihak itu di PT itu → `[(nomor kasus, sen)]` — pengurang
    kolam usaha tanpa rujukan dokumen sumber (dibagi tertua dulu)."""
    out = []
    async for c in db.finance_cases.find({"entity_id": entity_id,
                                          "$or": [{"resolution.action": AKSI_REFUND},
                                                  {"resolution_intent.action": AKSI_REFUND}]},
                                         {"_id": 0, "id": 1, "number": 1, "supplier_id": 1, "resolution": 1,
                                          "resolution_intent": 1}):
        r = (c.get("resolution_intent") or {}) if (c.get("resolution_intent") or {}).get("action") == AKSI_REFUND \
            else (c.get("resolution") or {})
        if ((r.get("payload") or {}).get("supplier_id") or c.get("supplier_id") or "") != pihak_id:
            continue
        if r.get("status") in ("failed", "cancelled"):
            continue
        out.append((c.get("number") or c["id"], to_cents((r.get("payload") or {}).get("amount"))))
    return out


async def pemakai_sumber(entity_id: str, pihak_id: str, ledger: str, ref_ids: List[str]) -> List[str]:
    """P1-F — sebutan dokumen yang masih memakai uang muka dari sumber `ref_ids` (kosong = belum dipakai). Pengembalian dana lewat
    kasus tidak menunjuk sumbernya: terhitung pemakai hanya bila sumber lain pihak itu tidak cukup menanggungnya."""
    from services import contra_bon_service as cbs
    out = [f"kontrabon {cb.get('number') or cb['id']}" async for cb in db.contra_bons.find(
        {"status": {"$in": list(cbs.HOLDING_STATUSES)}, "deductions": {"$elemMatch": {"kind": "supplier_advance", "ref_id": {"$in": ref_ids}}}},
        {"_id": 0, "id": 1, "number": 1})]
    out += [f"tagihan {p.get('dokumen_nomor') or p['id']}" async for p in db.uang_muka_pemakaian.find(
        {"status": {"$in": list(PEMAKAIAN_HIDUP)}, "sumber.id": {"$in": ref_ids}}, {"_id": 0, "id": 1, "dokumen_nomor": 1})]
    refund = await _refund_kasus(entity_id, pihak_id) if _lg(ledger) == USAHA else []
    if refund:
        per, _ = await _pakai_bernama(entity_id, pihak_id, ledger)
        lain = sum(max(0, x["total"] - per.get(x["id"], 0)) for x in await sumber_uang_muka(entity_id, pihak_id, ledger) if x["id"] not in ref_ids)
        if sum(n for _k, n in refund) > lain:
            out += [f"kasus pengembalian dana {k}" for k, _n in refund]
    return out


async def uang_muka_tersedia(entity_id: str, pihak_id: str, ledger: str = USAHA,
                             per_tanggal: str = "") -> Dict[str, Any]:
    """Uang muka yang BOLEH dipotong ke tagihan pihak itu di PT itu (kolam jenis hutang). → `{versi, tersedia (rupiah),
    sumber: [{jenis, id, nomor, tanggal, total, dipakai, sisa}]}` (tertua dulu). Versi kunci kolam dibaca LEBIH DULU
    (penulis pengurang menaikkannya bersyarat versi ini). Jaminan tidak pernah termasuk.

    G1-I (X1-08) — `per_tanggal` (tanggal bayar): uang muka yang baru dibayar SESUDAH tanggal itu tidak dihitung dan
    dilaporkan di `belum_berlaku` (`[{nomor, tanggal, sisa}]`)."""
    versi = await versi_kolam(entity_id, pihak_id, ledger)
    sumber = await sumber_uang_muka(entity_id, pihak_id, ledger)
    per, _ = await _pakai_bernama(entity_id, pihak_id, ledger)
    refund = sum(n for _k, n in await _refund_kasus(entity_id, pihak_id)) if _lg(ledger) == USAHA else 0
    rows = []
    for x in sumber:
        dipakai = min(x["total"], per.get(x["id"], 0))
        sisa = x["total"] - dipakai
        ambil = min(sisa, refund)   # pengembalian kasus memakai yang tertua dulu
        refund -= ambil
        sisa -= ambil
        rows.append({**x, "dipakai": from_cents(x["total"] - sisa), "sisa": from_cents(sisa),
                     "total": from_cents(x["total"]), "_sisa": sisa})
    nanti = [r for r in rows if per_tanggal and r["tanggal"] > per_tanggal]
    rows = [r for r in rows if r not in nanti]
    tersedia = sum(r["_sisa"] for r in rows)
    belum = [{"nomor": r.get("nomor", ""), "tanggal": r["tanggal"], "sisa": r["sisa"]} for r in nanti if r["_sisa"] > 0]
    for r in rows:
        r.pop("_sisa")
    return {"versi": versi, "tersedia": from_cents(tersedia), "sumber": rows,
            **({"belum_berlaku": belum} if per_tanggal else {})}


def bagi_fifo(sumber: List[Dict[str, Any]], nominal: float) -> List[Dict[str, Any]]:
    """Atribusi nominal pemakaian ke dokumen sumber (tertua dulu) → `[{jenis, id, nomor, nominal}]`. Nominal melebihi
    sisa sumber → `ValueError`."""
    sisa_sen = to_cents(nominal)
    out = []
    for x in sumber:
        if sisa_sen <= 0:
            break
        ambil = min(to_cents(x.get("sisa")), sisa_sen)
        if ambil > 0:
            out.append({"jenis": x["jenis"], "id": x["id"], "nomor": x.get("nomor", ""), "nominal": from_cents(ambil)})
            sisa_sen -= ambil
    if sisa_sen > 0:
        raise ValueError("Nominal melebihi uang muka yang tersedia.")
    return out


async def _dipesan_belum_terjurnal(entity_id: str, pihak_id: str, ledger: str) -> int:
    """Pemakaian yang sudah dipesan tetapi belum terjurnal (sen): potongan kontrabon `supplier_advance` yang belum
    dibayar/terjurnal, pemakaian `uang_muka_pemakaian` tanpa jurnal; ditambah sisa jaminan (bukan uang muka biasa)."""
    from services import contra_bon_service as cbs
    sen = 0
    async for cb in db.contra_bons.find({"entity_id": entity_id, "supplier_id": pihak_id,
                                         "status": {"$in": list(cbs.HOLDING_STATUSES)},
                                         "deductions.kind": "supplier_advance", "ap_ledger": _q_ledger(ledger)},
                                        {"_id": 0, "id": 1, "deductions": 1}):
        for d in cb.get("deductions") or []:
            if d.get("kind") != "supplier_advance" or to_cents(d.get("amount")) <= 0:
                continue
            if not await db.journal_entries.find_one({"source_type": "contra_bon_deduction",
                                                      "source_id": f"{cb['id']}:{d.get('id')}",
                                                      "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
                sen += to_cents(d.get("amount"))
    async for p in db.uang_muka_pemakaian.find({"entity_id": entity_id, "pihak_id": pihak_id,
                                                "ledger": _q_ledger(ledger),
                                                "status": {"$in": list(PEMAKAIAN_HIDUP)}},
                                               {"_id": 0, "id": 1, "pintu": 1, "kas_id": 1, "nominal": 1}):
        st, sid = (("cash_transaction", p.get("kas_id") or "") if p.get("pintu") == "kembali"
                   else ("uang_muka_pemakaian", p["id"]))
        if not await db.journal_entries.find_one({"source_type": st, "source_id": sid, "status": {"$ne": "void"}},
                                                  {"_id": 0, "id": 1}):
            sen += to_cents(p.get("nominal"))
    async for u in db.supplier_prepayments.find({"entity_id": entity_id, "pihak_id": pihak_id, "status": "paid",
                                                 "jenis": "jaminan", "ledger": _q_ledger(ledger)},
                                                {"_id": 0, "id": 1, "amount": 1}):
        sen += to_cents(await sisa_jaminan(u))
    return sen


async def sisa_jaminan(ump: Dict[str, Any]) -> float:
    """Sisa jaminan (atau uang muka) satu UMP = nominal − pemakaian bernama yang menunjuknya (kembali / hangus / potong)."""
    per: Dict[str, int] = {}
    async for p in db.uang_muka_pemakaian.find({"sumber.id": ump["id"], "status": {"$in": list(PEMAKAIAN_HIDUP)}},
                                               {"_id": 0, "sumber": 1}):
        for x in p.get("sumber") or []:
            if x.get("id") == ump["id"]:
                per[ump["id"]] = per.get(ump["id"], 0) + to_cents(x.get("nominal"))
    async for cb in db.contra_bons.find({"deductions.ref_id": ump["id"]}, {"_id": 0, "status": 1, "deductions": 1}):
        from services import contra_bon_service as cbs
        if cb.get("status") not in cbs.HOLDING_STATUSES:
            continue
        for d in cb.get("deductions") or []:
            if d.get("ref_id") == ump["id"]:
                per[ump["id"]] = per.get(ump["id"], 0) + to_cents(d.get("amount"))
    return from_cents(max(0, to_cents(ump.get("amount")) - per.get(ump["id"], 0)))


# ═══ P1-F (R1-2) — kasus "Jadikan uang muka supplier" hanya dari kelebihan bayar yang nyata ═══════════════════════
class KelebihanTidakAda(ValueError):
    """Tidak ada (atau tidak cukup) kelebihan bayar yang belum dijadikan uang muka. Kalimatnya siap tampil."""


async def kelebihan_bayar(entity_id: str, supplier_id: str, *, bill_id: str = "") -> List[Dict[str, Any]]:
    """Tagihan produk pemasok ini di PT ini yang pembayarannya melebihi nilainya (mis. nilainya turun sesudah dibayar), dikurangi yang
    sudah dijadikan uang muka → `[{bill_id, nomor, sisa, rev}]`, tertua dulu. Kelebihan yang sudah diputus "Jadikan uang muka" saat
    membayar tidak ada di sini: uangnya dicatat terpisah dari tagihannya. Kasus lama yang belum menunjuk tagihan ikut mengurangi."""
    q: Dict[str, Any] = {"entity_id": entity_id, "supplier_id": supplier_id, "status": {"$in": ["posted", "paid"]},
                         "ap_ledger": _q_ledger(USAHA), "amount_paid": {"$gt": 0},
                         "kelebihan_ditahan": {"$exists": False}}   # pembayarannya sedang dibatalkan (`uang_muka_mundur`)
    if bill_id:
        q["id"] = bill_id
    out: List[Dict[str, Any]] = []
    async for b in db.vendor_bills.find(q, {"_id": 0, "id": 1, "bill_number": 1, "grand_total": 1, "total_amount": 1, "amount_paid": 1,
                                            "ap_variance_closed": 1, "kelebihan_dipakai": 1, "kelebihan_rev": 1}).sort("created_at", 1):
        nilai = to_cents(b.get("grand_total")) or to_cents(b.get("total_amount"))
        sisa = to_cents(b.get("amount_paid")) + to_cents(b.get("ap_variance_closed")) - nilai \
            - sum(to_cents(x.get("nominal")) for x in b.get("kelebihan_dipakai") or [])
        if sisa > 0:
            out.append({"bill_id": b["id"], "nomor": b.get("bill_number") or b["id"], "sisa": sisa, "rev": b.get("kelebihan_rev")})
    lama = 0
    if out:
        async for c in db.finance_cases.find({"entity_id": entity_id, "$or": [{"supplier_id": supplier_id},
                                                                              {"resolution_intent.payload.supplier_id": supplier_id}],
                                              "resolution_intent.action": AKSI_UANG_MUKA,
                                              "resolution_intent.steps.kelebihan_bayar": {"$exists": False}, "status": "resolved",
                                              "uang_muka_ditarik": {"$exists": False}},
                                             {"_id": 0, "resolution": 1, "resolution_intent.payload.amount": 1}):
            lama += to_cents((c.get("resolution") or {}).get("amount") or ((c["resolution_intent"].get("payload") or {}).get("amount")))
    for x in out:
        potong = min(lama, x["sisa"])
        x["sisa"], lama = x["sisa"] - potong, lama - potong
    return [{**x, "sisa": from_cents(x["sisa"])} for x in out if x["sisa"] > 0]


async def periksa_kelebihan(entity_id: str, supplier_id: str, nama: str, amount: float, *, bill_id: str = "") -> List[Dict[str, Any]]:
    """Kelebihan bayar yang cukup untuk `amount`, atau `KelebihanTidakAda` dengan jalan yang benar."""
    dasar = await kelebihan_bayar(entity_id, supplier_id, bill_id=bill_id)
    ada = sum(to_cents(x["sisa"]) for x in dasar)
    if to_cents(amount) > ada:
        awal = (f"Kelebihan bayar {nama} yang belum dicatat hanya {rupiah(from_cents(ada))}, kurang dari {rupiah(amount)}." if ada else
                f"Tidak ada kelebihan bayar ke {nama} yang belum dicatat di PT ini.")
        raise KelebihanTidakAda(f"{awal} Transfer yang lebih besar dari tagihannya dicatat saat membayar tagihan itu (pilih Jadikan uang "
                                "muka); uang yang dibayar sebelum ada tagihan dicatat di Uang Muka Pemasok.")
    return dasar


async def pakai_kelebihan(entity_id: str, supplier_id: str, nama: str, amount: float, kunci: str, *, bill_id: str = "") -> List[Dict[str, Any]]:
    """Kelebihan bayar ditandai sudah menjadi uang muka, sekali per `kunci` → `[{bill_id, nomor, nominal}]`. Bersyarat: dua kasus atas
    kelebihan yang sama bersamaan → yang kalah mendapat `KelebihanTidakAda` dan tandanya sendiri dilepas lagi."""
    dapat = [{"bill_id": b["id"], "nomor": b.get("bill_number") or b["id"], "nominal": float(x["nominal"])} async for b in db.vendor_bills.find(
        {"kelebihan_dipakai.kunci": kunci}, {"_id": 0, "id": 1, "bill_number": 1, "kelebihan_dipakai": 1})
        for x in b["kelebihan_dipakai"] if x["kunci"] == kunci]
    try:
        while (kurang := to_cents(amount) - sum(to_cents(x["nominal"]) for x in dapat)) > 0:
            x = (await periksa_kelebihan(entity_id, supplier_id, nama, from_cents(kurang), bill_id=bill_id))[0]
            nominal = from_cents(min(kurang, to_cents(x["sisa"])))
            res = await db.vendor_bills.update_one(
                {"id": x["bill_id"], "kelebihan_rev": x["rev"], "kelebihan_dipakai.kunci": {"$ne": kunci}, "kelebihan_ditahan": {"$exists": False}},
                {"$push": {"kelebihan_dipakai": {"kunci": kunci, "nominal": nominal}}, "$inc": {"kelebihan_rev": 1}})
            if res.matched_count:
                dapat.append({"bill_id": x["bill_id"], "nomor": x["nomor"], "nominal": nominal})
    except KelebihanTidakAda:
        await db.vendor_bills.update_many({"kelebihan_dipakai.kunci": kunci}, {"$pull": {"kelebihan_dipakai": {"kunci": kunci}},
                                                                               "$inc": {"kelebihan_rev": 1}})
        raise
    return dapat
