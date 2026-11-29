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
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, rupiah, to_cents
from db import db

AKSI_UANG_MUKA = "uang_muka_supplier"       # kasus "lebih bayar pemasok" → uang muka (Dr uang muka / Cr 2-1100)
AKSI_REFUND = "terima_refund_supplier"      # kasus → pemasok mengembalikan uang (Dr kas / Cr uang muka)
KOLOM = ("dari_kas", "dipotong_terjurnal", "dari_kasus", "refund_kasus")
TANDA = {"dari_kas": 1, "dipotong_terjurnal": -1, "dari_kasus": 1, "refund_kasus": -1}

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


async def _baca(entity_id: str, *, berdiri: bool = False, pt_luas: bool = True) -> Tuple[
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
    buku, Uang muka terbuka) tidak memindai jurnal PT."""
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
    # (1) Kas `ap_advance` — kelebihan bayar tagihan PT itu (juga keputusan selisih bayar "jadi uang muka").
    kas = [t async for t in db.cash_transactions.find(
        {"ref_type": "ap_advance", "entity_id": entity_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1, "ref_id": 1, "ref_number": 1, "amount": 1, "voiding": 1,
         "counterparty_name": 1})]
    tagihan = {b["id"]: b async for b in db.vendor_bills.find(
        {"id": {"$in": sorted({t.get("ref_id") or "" for t in kas})}},
        {"_id": 0, "id": 1, "supplier_id": 1, "supplier_name": 1, "bill_number": 1})}
    # (2) Potongan kontrabon `supplier_advance` PT itu (jurnal Cr uang muka terbit saat kontrabon dibayar,
    #     `ap_payment_service._post_journals`).
    potongan = [(cb, d) async for cb in db.contra_bons.find(
        {"entity_id": entity_id, "deductions.kind": "supplier_advance"},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "supplier_id": 1, "supplier_name": 1, "deductions": 1})
        for d in cb.get("deductions") or []
        if d.get("kind") == "supplier_advance" and d.get("posts_gl") and to_cents(d.get("amount")) > 0]
    # (3) Kasus "lebih bayar pemasok" PT itu — uang muka (jurnal `finance_case` `{kasus}:ap_adv…`) dan pengembalian
    #     dana (kas masuk `ref_type=finance_case`).
    kasus = [c async for c in db.finance_cases.find(
        {"entity_id": entity_id, "$or": [{"resolution_intent.action": {"$in": [AKSI_UANG_MUKA, AKSI_REFUND]}},
                                         {"resolution.action": {"$in": [AKSI_UANG_MUKA, AKSI_REFUND]}}]},
        {"_id": 0, "id": 1, "number": 1, "supplier_id": 1, "resolution_intent": 1, "resolution": 1})]
    jurnal_kasus: Dict[str, List[Dict[str, Any]]] = {}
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
    # ── Jurnalnya, berkelompok ────────────────────────────────────────────────────────────────────────────────────────
    jurnal = await _jurnal_banyak(
        [("cash_transaction", t["id"]) for t in kas]
        + [("contra_bon_deduction", f"{cb['id']}:{d.get('id')}") for cb, d in potongan]
        + [("cash_transaction", t["id"]) for ts in kas_refund.values() for t in ts])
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
                n = nilai(keadaan)
                if n == "hitung":
                    catat(sid, "dari_kasus", to_cents(je.get("total_debit")))
                elif n == "tertunda" and ditahan:
                    ditandai.add(je["id"])   # gelombang akhir M5 — kasus ini sudah ditahan: satu kalimat per kasus
                elif n == "tertunda":
                    tahan(je, "kasus_tertunda", nomor, (
                        f"Jurnal {je.get('number') or je['id']} kasus {nomor} (uang muka pemasok) sedang dibalik. Muat "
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

    # ── PT-luas (pola KB-1 `pembalik_tertunda`): jurnal uang muka pemasok yang sedang dibalik, apa pun dokumennya ─────
    if pt_luas and not berdiri:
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


async def subledger(entity_id: str) -> Dict[str, Any]:
    """Buku pembantu uang muka pemasok PT `entity_id` (§7.9.1). → `{baris: [{supplier_id, nama, dari_kas,
    dipotong_terjurnal, dari_kasus, refund_kasus, sisa}], total, advance_balance_info: [{supplier_id, nama,
    advance_balance, sisa, kalimat}]}` — `advance_balance_info` = pemasok yang saldo kartunya (`advance_balance`, semua PT)
    berbeda dengan buku pembantu PT ini (keterangan saja)."""
    gerak, _tertunda, nama = await _baca(entity_id, pt_luas=False)   # penahan dibuang → tanpa pemindaian PT-luas
    return await _susun(gerak, nama)


async def sisa_pemasok(entity_id: str, supplier_id: str, *, kecuali_kasus: str = "") -> float:
    """G1-A (09-CC-01, keputusan B7) — sisa uang muka satu pemasok di PT `entity_id`, dasar pengembalian dana lewat kasus.

    = buku pembantu PT itu untuk pemasok itu (dokumen berjurnal, `_baca`) − niat pengembalian dana kasus LAIN di PT itu
    yang masih `pending` dan kasnya belum terjurnal (dua kasus tidak boleh sama-sama mengembalikan uang muka yang sama).
    `kecuali_kasus` = kasus yang sedang diperiksa. `suppliers.advance_balance` (semua PT) tidak dipakai."""
    gerak, _tertunda, _nama = await _baca(entity_id, pt_luas=False)
    sen = sum(TANDA[g["kolom"]] * g["sen"] for g in gerak if g["supplier_id"] == supplier_id)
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
    return from_cents(sen)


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


async def _susun(gerak: List[Dict[str, Any]], nama: Dict[str, str]) -> Dict[str, Any]:
    baris = _baris(gerak, nama)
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
    return {"entity_id": entity_id, "pt": await _nama_pt(entity_id), "pemasok_pindah": pindah,
            "aktif_sejak": await mode.aktif_sejak(entity_id),
            "karyawan": {"pemegang": kelompok, "total": from_cents(sen_karyawan), "akun": kode_k},
            "pemasok": {**sl, "akun": akun_pemasok}, "akun": akun}
