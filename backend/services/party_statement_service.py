"""G5-A (kartu pihak Bagian 2, keputusan pemilik E5) — REKENING KORAN GABUNGAN & POSISI BERSIH per pihak per PT.

Dua sumber angka, dua jawaban (rancangan §6 E5, keputusan builder 10):
* **Rekening koran** = BUKU BESAR. Baris jurnal akun kontrol pihak yang sumbernya milik pihak itu (pemeta
  `party_resolver`), di satu PT, aturan tanggal & status sama dengan `report_basis` (jurnal tidak-void, `date` ≤ akhir
  hari). Akun dibaca dari pemetaan termasuk riwayat (`gl_mapping_service.known_codes`).
  - Pelanggan: Piutang = `penjualan.piutang` (debit − kredit); Titipan & kredit = `penjualan.uang_muka_pelanggan` +
    `retur.store_credit` (kredit − debit); Posisi bersih = saldo piutang − saldo titipan & kredit. Denda tetap tabel
    terpisah (`penjualan.piutang_denda`), tidak menambah posisi bersih.
  - Pemasok: Hutang = `pembelian.hutang` + `hutang.biaya` (Hutang Biaya, G4-C) (kredit − debit); Uang muka =
    `hutang.uang_muka_pemasok` + `hutang.uang_muka_vendor_biaya` (1-1420, G5-B) + baris akun uang muka karyawan (1-1400,
    `kas_bank.uang_muka_karyawan`) pada jurnal milik dokumen uang muka pemasok (`gl_service.jurnal_uang_muka_pemasok`; PT
    yang belum memindah saldonya, Kas & Bank 4) (debit − kredit); jurnal reklas pindah saldo dilewati (memindah saldo
    semua pemasok sekaligus; per pemasok bersih nol). Posisi bersih = saldo hutang − saldo uang muka.
    G5 perbaikan akhir (C-1, ruling pemimpin) — rekening koran memuat SEMUA gerak buku besar pihak: kas bayar & kembali
    Uang Muka Pemasok, potongan uang muka (+ pembaliknya), Hutang Biaya, uang muka vendor biaya. **Jaminan** (UMP jenis
    jaminan: dibayar, dikembalikan, hangus) ditulis di BAGIAN TERSENDIRI (`jaminan`, debit/kredit/saldo) dan TIDAK ikut
    posisi bersih — sama dengan kepala kartu (hutang − uang muka tersedia, tanpa jaminan). Kolom per jenis hutang yang
    boleh dilihat pembaca (`terlihat`, I-1): usaha = 2-1100 + uang muka pemasok, biaya = 2-1120 + 1-1420 + jaminan.
* **Posisi bersih kepala kartu** = BUKU PEMBANTU (angka tersimpan yang sudah dipakai layar lain, `02` D1). Selisih
  keduanya hanya muncul lewat cek harian (Bagian 4).

Satu PT wajib untuk rekening koran (mode Semua PT → 400 di router); kepala kartu mode Semua PT = baris per PT berlabel,
tanpa dijumlah lintas PT (N3).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, safe_doc, to_cents
from db import db
from services import party_resolver as pr
from services.book_date import tanggal_panjang

JUDUL_GABUNGAN = "Rekening Koran Gabungan Pelanggan"
JUDUL_PEMASOK = "Rekening Koran Pemasok"
CATATAN_GABUNGAN = ("Posisi bersih = piutang − titipan & saldo pelanggan di PT ini. Denda ditulis terpisah dan "
                    "tidak ikut posisi bersih.")
CATATAN_PEMASOK = "Posisi bersih = hutang − uang muka ke pemasok di PT ini."
CATATAN_JAMINAN = "Jaminan ditulis terpisah dan tidak ikut posisi bersih."


async def _kode(key: str, entity_id: str) -> List[str]:
    from services.gl_mapping_service import known_codes
    return [c for c in await known_codes(key, entity_id) if c]


def _sen(je: Dict[str, Any], kode: List[str], tanda: int, idx: Optional[set] = None) -> int:
    """Σ (debit − kredit) × tanda baris jurnal berakun `kode` (atau berindeks `idx`)."""
    out = 0
    for i, ln in enumerate(je.get("lines") or []):
        if (idx is not None and i in idx) or (idx is None and ln.get("account_code") in kode):
            out += to_cents(float(ln.get("debit") or 0)) - to_cents(float(ln.get("credit") or 0))
    return out * tanda


def _tutup(opening: Tuple[int, int], rows: List[Dict[str, Any]], a: str, b: str) -> Dict[str, Any]:
    """Saldo berjalan dua kolom (`a` − `b` = bersih) dari sen; baris diberi saldo & bersih dalam rupiah."""
    sa, sb = opening
    out = []
    for r in rows:
        sa += r.pop("_a")
        sb += r.pop("_b")
        out.append({**r, a: from_cents(r[a]), b: from_cents(r[b]), f"saldo_{a}": from_cents(sa),
                    f"saldo_{b}": from_cents(sb), "bersih": from_cents(sa - sb)})
    return {"opening": {a: from_cents(opening[0]), b: from_cents(opening[1]), "bersih": from_cents(opening[0] - opening[1])},
            "rows": out, "closing": {a: from_cents(sa), b: from_cents(sb), "bersih": from_cents(sa - sb)}}


async def _jurnal(entity_id: str, kode: List[str], sampai: str) -> List[Dict[str, Any]]:
    if not kode:
        return []
    q = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": kode},
         "date": {"$lte": f"{sampai}T23:59:59.999999"}}
    rows = [je async for je in db.journal_entries.find(
        q, {"_id": 0, "id": 1, "number": 1, "date": 1, "created_at": 1, "source_type": 1, "source_id": 1,
            "source_label": 1, "description": 1, "ref": 1, "lines": 1, "entity_id": 1})]
    rows.sort(key=lambda j: (str(j.get("date") or "")[:10], str(j.get("created_at") or ""), str(j.get("number"))))
    return rows


# ─── Pelanggan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def gabungan_pelanggan(customer_id: str, entity_id: str, date_from: Optional[str] = None,
                             date_to: Optional[str] = None) -> Dict[str, Any]:
    """Rekening koran gabungan (pelanggan, PT): `{customer, entity, from, to, opening, rows[], closing, penalties, note}`.
    Baris: `date, doc_type, doc_label, doc_number, doc_id, trace_type, reversal, description, piutang, titipan,
    saldo_piutang, saldo_titipan, bersih, je_id, je_number`. Tanggal salah → ValueError berkalimat."""
    from services import credit_profile_service as cps
    from services import customer_statement_service as css
    dari, sampai = css.periode(date_from, date_to)
    k_piutang = await _kode("penjualan.piutang", entity_id)
    k_titipan = await _kode("penjualan.uang_muka_pelanggan", entity_id) + await _kode("retur.store_credit", entity_id)
    k_denda = await _kode("penjualan.piutang_denda", entity_id)
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "name": 1, "code": 1}) or {})
    journals = await _jurnal(entity_id, k_piutang + k_titipan + k_denda, sampai)
    cache: Dict[Tuple[str, str], Any] = {}
    await pr.siapkan_pelanggan(journals, cache)
    awal = [0, 0]
    rows: List[Dict[str, Any]] = []
    denda = {"opening_sen": 0, "rows": []}
    for je in journals:
        src = await pr.sumber_pelanggan(je, cache)
        if src["customer_id"] != customer_id:
            continue
        p, t = _sen(je, k_piutang, 1), _sen(je, k_titipan, -1)
        tgl = str(je.get("date") or "")
        info = {"date": tgl[:10], "doc_type": src["doc_type"],
                "doc_label": pr.DOC_LABEL.get(src["doc_type"], "Penyesuaian"), "doc_number": src["doc_number"],
                "doc_id": src["doc_id"], "trace_type": src["trace_type"], "reversal": bool(src.get("reversal")),
                "description": je.get("description") or "", "je_id": je.get("id") or "",
                "je_number": je.get("number") or ""}
        d = _sen(je, k_denda, 1)
        if d:
            dd = sum(to_cents(float(ln.get("debit") or 0)) for ln in je.get("lines") or []
                     if ln.get("account_code") in k_denda)
            if tgl < dari:
                denda["opening_sen"] += d
            else:
                denda["rows"].append({**info, "debit": from_cents(dd), "credit": from_cents(dd - d), "_d": dd,
                                      "_c": dd - d})
        if not p and not t:
            continue
        if tgl < dari:
            awal[0] += p
            awal[1] += t
            continue
        rows.append({**info, "piutang": p, "titipan": t, "_a": p, "_b": t})
    pt = (await cps.ringkas_pt([entity_id]) or [{"id": entity_id}])[0]
    return {"customer": {"id": customer_id, "name": customer.get("name") or "", "code": customer.get("code") or ""},
            "entity": pt, "from": dari, "to": sampai, **_tutup(tuple(awal), rows, "piutang", "titipan"),
            "penalties": css._tutup(denda), "note": CATATAN_GABUNGAN}   # noqa: SLF001


# ─── Pemasok ───────────────────────────────────────────────────────────────────────────────────────────────────────
#: Akun per jenis hutang (G4-C `vendor_kind.LEDGER`): hutang & uang muka. Jaminan vendor biaya ada di akun uang muka
#: biaya (1-1420) — dipisah per dokumen (`party_resolver.DOC_JAMINAN`).
_AKUN_HUTANG = {"usaha": "pembelian.hutang", "biaya": "hutang.biaya"}
_AKUN_UANG_MUKA = {"usaha": "hutang.uang_muka_pemasok", "biaya": "hutang.uang_muka_vendor_biaya"}


async def rekening_pemasok(supplier_id: str, entity_id: str, date_from: Optional[str] = None,
                           date_to: Optional[str] = None,
                           terlihat: Tuple[str, ...] = ("usaha", "biaya")) -> Dict[str, Any]:
    """Rekening koran (pemasok, PT): `{supplier, entity, from, to, opening, rows[], closing, jaminan, note}`; baris
    `hutang`, `uang_muka`, `saldo_hutang`, `saldo_uang_muka`, `bersih`; `jaminan` = `{opening_balance, rows[] (debit,
    credit, balance), closing_balance}` (tidak ikut posisi bersih). `terlihat` = jenis hutang yang boleh dilihat pembaca
    (`vendor_kind.jenis_terlihat`): akun jenis lain tidak dibaca. Tanggal salah → ValueError berkalimat."""
    from services import credit_profile_service as cps
    from services import customer_statement_service as css
    from services import gl_service as gl
    dari, sampai = css.periode(date_from, date_to)
    k_hutang: List[str] = []
    k_um: List[str] = []
    for lg in ("usaha", "biaya"):
        if lg in terlihat:
            k_hutang += await _kode(_AKUN_HUTANG[lg], entity_id)
            k_um += await _kode(_AKUN_UANG_MUKA[lg], entity_id)
    k_um_lama = ([c for c in await _kode("kas_bank.uang_muka_karyawan", entity_id) if c not in k_um]
                 if "usaha" in terlihat else [])
    supplier = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "name": 1, "code": 1}) or {})
    journals = await _jurnal(entity_id, k_hutang + k_um + k_um_lama, sampai)
    cache: Dict[Tuple[str, str], Any] = {}
    await pr.siapkan_pemasok(journals, cache)
    awal = [0, 0]
    rows: List[Dict[str, Any]] = []
    jaminan = {"opening_sen": 0, "rows": []}
    for je in journals:
        if (je.get("source_type") or "") in pr.CAMPURAN_PEMASOK:
            continue
        src = await pr.sumber_pemasok(je, cache)
        if src["supplier_id"] != supplier_id:
            continue
        h = _sen(je, k_hutang, -1)
        u = _sen(je, k_um, 1)
        lama = {i for i, ln in enumerate(je.get("lines") or []) if ln.get("account_code") in k_um_lama}
        if lama:
            asal = je
            if (je.get("ref") or {}).get("reverses_entry_id"):
                asal = await pr._doc("journal_entries", je["ref"]["reverses_entry_id"], cache) or je   # noqa: SLF001
            if await gl.jurnal_uang_muka_pemasok(asal):
                u += _sen(je, [], 1, lama)
        j = 0
        if src["doc_type"] == pr.DOC_JAMINAN:   # C-1 — jaminan: bagian tersendiri, tidak ikut posisi bersih
            j, u = u, 0
        if not h and not u and not j:
            continue
        tgl = str(je.get("date") or "")
        info = {"date": tgl[:10], "doc_type": src["doc_type"],
                "doc_label": pr.DOC_LABEL_PEMASOK.get(src["doc_type"], "Penyesuaian"),
                "doc_number": src["doc_number"], "doc_id": src["doc_id"], "trace_type": src["trace_type"],
                "reversal": bool(src.get("reversal")), "description": je.get("description") or "",
                "je_id": je.get("id") or "", "je_number": je.get("number") or ""}
        if j:
            dj = sum(to_cents(float(ln.get("debit") or 0)) for ln in je.get("lines") or []
                     if ln.get("account_code") in k_um)
            if tgl < dari:
                jaminan["opening_sen"] += j
            else:
                jaminan["rows"].append({**info, "debit": from_cents(dj), "credit": from_cents(dj - j), "_d": dj,
                                        "_c": dj - j})
        if not h and not u:
            continue
        if tgl < dari:
            awal[0] += h
            awal[1] += u
            continue
        rows.append({**info, "hutang": h, "uang_muka": u, "_a": h, "_b": u})
    pt = (await cps.ringkas_pt([entity_id]) or [{"id": entity_id}])[0]
    return {"supplier": {"id": supplier_id, "name": supplier.get("name") or "", "code": supplier.get("code") or ""},
            "entity": pt, "from": dari, "to": sampai, **_tutup(tuple(awal), rows, "hutang", "uang_muka"),
            "jaminan": css._tutup(jaminan), "note": CATATAN_PEMASOK}   # noqa: SLF001


# ─── Posisi bersih kepala kartu (buku pembantu) ─────────────────────────────────────────────────────────────────────
#: Komponen kepala pelanggan yang bersumber kwitansi/titipan/saldo kredit — tanpa `ar_receipt.view` disamarkan (K-18 per
#: komponen; audit 08-DP-K1). Posisi bersih ikut (dihitung dari komponen itu).
KOMPONEN_TITIPAN = ("uang_muka_pesanan", "titipan", "titipan_siap", "titipan_menunggu", "saldo_kredit",
                    "titipan_total", "bersih")
KALIMAT_TERSAMAR = "Titipan & saldo pelanggan hanya untuk pemegang akses kwitansi."


def _kalimat(bersih_sen: int, positif: str, negatif: str) -> str:
    from core_utils import rupiah
    if bersih_sen > 0:
        return positif.format(rp=rupiah(from_cents(bersih_sen)))
    if bersih_sen < 0:
        return negatif.format(rp=rupiah(from_cents(-bersih_sen)))
    return "Tidak ada sisa di PT ini."


async def _uang_muka_pesanan_sen(customer_id: str, entity_id: str) -> int:
    """Uang muka pesanan pelanggan di PT itu yang belum menjadi pengurang piutang (saringan yang sama dengan Laporan Uang
    Muka Pelanggan, `advance_report_service.saringan_uang_muka`)."""
    from services import gl_service as gl
    from services.advance_report_service import saringan_uang_muka
    sen = 0
    async for o in db.sales_orders.find({"customer_id": customer_id, "entity_id": entity_id,
                                         **saringan_uang_muka()}, {"_id": 0, "items": 0}):
        sen += to_cents(await gl.order_advance_unrecognized(o))
    return sen


async def _tunai_lewat(customer_id: str, entity_id: str, bal: Dict[str, Any]) -> float:
    """Pesanan tunai yang lewat hari surat jalannya dan belum dibayar. `overdue_amount` tersimpan tidak memuatnya (dasar status kredit), padahal
    `piutang` posisi ini memuatnya."""
    if float(bal.get("cash_term_amount") or 0) <= 0:
        return 0.0
    from services import customer_balance_service as cbs
    from services import report_basis as rb
    orders = [o for o in await cbs._orders(customer_id, entity_id) if rb.pesanan_tunai(o)]   # noqa: SLF001 — pesanan yang sama dengan saldonya
    per = await rb.baris_tagihan(orders, {customer_id: {"id": customer_id}}, per=None)
    return rb.ringkas_baris([b for baris in per.values() for b in baris])["overdue"]


async def posisi_pelanggan(customer_id: str, entity_ids: List[str], *, boleh_titipan: bool) -> Dict[str, Any]:
    """Posisi bersih pelanggan per PT: `{single_entity, entity_id, by_entity: [{entity_id, label, piutang,
    uang_muka_pesanan, titipan, titipan_siap, titipan_menunggu, saldo_kredit, titipan_total, bersih, overdue, kalimat}]}`. Tanpa `boleh_titipan`
    (`ar_receipt.view`) komponen `KOMPONEN_TITIPAN` = penanda redaktor (kolom tetap ada)."""
    import nominal_registry as nreg
    from services import customer_balance_service as cbs
    from services import customer_deposit_service as cds
    from services import store_credit_service
    from services.customer_merge_refs import alias_pelanggan
    from services.party_card import _nama_pt
    # PLG-T12 — pelanggan yang sudah digabung: posisi dibaca dari tujuan akhir gabungnya (semua dokumennya ada di sana).
    customer_id = (await alias_pelanggan([customer_id])).get(customer_id, customer_id)
    c = await cds.baca(customer_id) or {}
    names = await _nama_pt(entity_ids)
    rows = []
    for eid in entity_ids:
        bal = await cbs.get(customer_id, eid)
        piutang = to_cents(float(bal.get("ar_delivered") or 0))
        um = await _uang_muka_pesanan_sen(customer_id, eid)
        tt = to_cents(cds.saldo_dari(c, eid))
        # G5-A R1 (T2 I-1) — titipan menunggu kepastian tetap milik pelanggan (posisi bersih memuatnya), dipisah tampil
        tunggu = to_cents((await cds.rincian(customer_id, eid))["menunggu"]) if tt > 0 else 0
        sk = to_cents(float(await store_credit_service.balance(customer_id, eid) or 0))
        total = um + tt + sk
        bersih = piutang - total
        row = {"entity_id": eid, "label": names.get(eid, eid), "piutang": from_cents(piutang),
               "uang_muka_pesanan": from_cents(um), "titipan": from_cents(tt),
               "titipan_siap": from_cents(tt - tunggu), "titipan_menunggu": from_cents(tunggu),
               "saldo_kredit": from_cents(sk),
               "titipan_total": from_cents(total), "bersih": from_cents(bersih),
               "overdue": round(float(bal.get("overdue_amount") or 0) + await _tunai_lewat(customer_id, eid, bal), 2),
               "kalimat": _kalimat(bersih, "Pelanggan masih harus membayar {rp}.", "Titipan pelanggan lebih besar {rp}.")}
        if not boleh_titipan:
            row.update({k: nreg.MASK for k in KOMPONEN_TITIPAN})
            row["kalimat"] = KALIMAT_TERSAMAR
        rows.append(row)
    single = len(entity_ids) == 1
    return {"single_entity": single, "entity_id": entity_ids[0] if single else "all", "by_entity": rows}


async def _jaminan_sen(supplier_id: str, entity_id: str) -> int:
    """G5 perbaikan akhir (C-1) — sisa jaminan vendor biaya yang DIBAYAR & terjurnal pihak itu di PT itu (buku pembantu,
    `supplier_advance_service.sisa_jaminan`). Tidak ikut posisi bersih (ruling pemimpin); sama dengan bagian Jaminan
    rekening koran."""
    from services import supplier_advance_service as sas
    sen = 0
    async for u in db.supplier_prepayments.find({"entity_id": entity_id, "pihak_id": supplier_id, "status": "paid",
                                                 "jenis": "jaminan"}, {"_id": 0}):
        kas = await db.cash_transactions.find_one({"id": (u.get("pembayaran") or {}).get("cash_txn_id") or "__none__"},
                                                  {"_id": 0, "gl_status": 1}) or {}
        if kas.get("gl_status") == "posted":
            sen += to_cents(await sas.sisa_jaminan(u))
    return sen


async def posisi_pemasok(supplier_id: str, entity_ids: List[str],
                         terlihat: Tuple[str, ...] = ("usaha", "biaya")) -> Dict[str, Any]:
    """Posisi bersih pemasok per PT: `{single_entity, entity_id, by_entity: [{entity_id, label, hutang, nota_debit,
    uang_muka, potongan, bersih, jaminan, overdue, bill_count, kalimat}]}` — pembaca yang sama dengan Hutang per Pemasok
    (`vendor_bill_service.open_payables`, `ap_party_service._credits`). `jaminan` = keterangan (tidak dikurangkan).
    G5 perbaikan akhir (I-1) — `terlihat` = jenis hutang yang boleh dilihat pembaca (`vendor_kind.jenis_terlihat`):
    tagihan disaring `vendor_kind.saring_tagihan`, uang muka & nota debit per kolam yang terlihat, jaminan hanya biaya."""
    from services import ap_party_service as aps
    from services import vendor_kind as vk
    from services.party_card import _nama_pt
    from services.vendor_bill_service import open_payables
    names = await _nama_pt(entity_ids)
    per = {e: {"hutang": 0, "overdue": 0, "bill_count": 0} for e in entity_ids}
    ent_q = {"entity_id": entity_ids[0]} if len(entity_ids) == 1 else {"entity_id": {"$in": entity_ids}}
    for item in await open_payables(vk.saring_tagihan({"supplier_id": supplier_id, **ent_q}, tuple(terlihat))):
        e = item["bill"].get("entity_id") or ""
        if e not in per:
            continue
        sisa = to_cents(item["fin"]["outstanding"])
        per[e]["hutang"] += sisa
        per[e]["bill_count"] += 1
        if item["days"] > 0:
            per[e]["overdue"] += sisa
    rows = []
    for e in entity_ids:
        cr = await aps._credits(supplier_id, e, ledgers=tuple(terlihat))   # noqa: SLF001 — satu pembaca potongan
        nd, um = to_cents(cr["debit_notes"]), to_cents(cr["advance"])
        bersih = per[e]["hutang"] - nd - um
        rows.append({"entity_id": e, "label": names.get(e, e), "hutang": from_cents(per[e]["hutang"]),
                     "nota_debit": from_cents(nd), "uang_muka": from_cents(um), "potongan": from_cents(nd + um),
                     "bersih": from_cents(bersih),
                     "jaminan": from_cents(await _jaminan_sen(supplier_id, e) if vk.BIAYA in terlihat else 0),
                     "overdue": from_cents(per[e]["overdue"]),
                     "bill_count": per[e]["bill_count"],
                     "kalimat": _kalimat(bersih, "Kita masih harus membayar {rp}.",
                                         "Uang muka & potongan lebih besar {rp} — siap dipotong.")})
    single = len(entity_ids) == 1
    return {"single_entity": single, "entity_id": entity_ids[0] if single else "all", "by_entity": rows}


# ─── Cetak ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _rp(v: Any) -> str:
    from services.pdf_engine import fmt_rp
    return fmt_rp(v)


def _tabel_jaminan(st: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G5 perbaikan akhir (C-1) — bagian Jaminan rekening koran pemasok di cetakan (tidak ikut posisi bersih)."""
    jm = st.get("jaminan") or {}
    if not (jm.get("rows") or jm.get("opening_balance") or jm.get("closing_balance")):
        return []
    cols = [{"key": "date", "label": "Tanggal", "align": ""}, {"key": "doc", "label": "Dokumen", "align": ""},
            {"key": "desc", "label": "Keterangan", "align": ""}, {"key": "a", "label": "Diserahkan", "align": "num"},
            {"key": "b", "label": "Kembali / hangus", "align": "num"}, {"key": "net", "label": "Saldo", "align": "num"}]
    items = [{"date": tanggal_panjang(st["from"]), "doc": "", "desc": "Saldo awal", "a": "", "b": "",
              "net": _rp(jm.get("opening_balance"))}]
    for r in jm.get("rows") or []:
        items.append({"date": tanggal_panjang(r["date"]), "doc": f"{r['doc_label']} {r['doc_number']}".strip(),
                      "desc": r["description"], "a": _rp(r["debit"]) if r["debit"] else "",
                      "b": _rp(r["credit"]) if r["credit"] else "", "net": _rp(r["balance"])})
    items.append({"date": tanggal_panjang(st["to"]), "doc": "", "desc": "Saldo akhir", "a": "", "b": "",
                  "net": _rp(jm.get("closing_balance"))})
    return [{"title": "Jaminan", "columns": cols, "items": items, "note": CATATAN_JAMINAN}]


def _dokumen(st: Dict[str, Any], *, judul: str, pihak: Dict[str, Any], a: str, b: str, label_a: str,
             label_b: str) -> Dict[str, Any]:
    cols = [{"key": "date", "label": "Tanggal", "align": ""}, {"key": "doc", "label": "Dokumen", "align": ""},
            {"key": "desc", "label": "Keterangan", "align": ""}, {"key": "a", "label": label_a, "align": "num"},
            {"key": "b", "label": label_b, "align": "num"}, {"key": "net", "label": "Posisi bersih", "align": "num"}]
    o, c = st["opening"], st["closing"]
    items = [{"date": tanggal_panjang(st["from"]), "doc": "", "desc": "Saldo awal", "a": _rp(o[a]), "b": _rp(o[b]),
              "net": _rp(o["bersih"])}]
    for r in st["rows"]:
        items.append({"date": tanggal_panjang(r["date"]), "doc": f"{r['doc_label']} {r['doc_number']}".strip(),
                      "desc": r["description"], "a": _rp(r[a]) if r[a] else "", "b": _rp(r[b]) if r[b] else "",
                      "net": _rp(r["bersih"])})
    items.append({"date": tanggal_panjang(st["to"]), "doc": "", "desc": "Saldo akhir", "a": _rp(c[a]), "b": _rp(c[b]),
                  "net": _rp(c["bersih"])})
    pt = st.get("entity") or {}
    periode = f"{tanggal_panjang(st['from'])} – {tanggal_panjang(st['to'])}"
    return {"title": judul, "number": pihak.get("code") or pihak.get("name") or "", "date": periode,
            "party_to": {"title": "Kepada", "name": pihak.get("name") or ""},
            "meta": [{"label": "PT", "value": pt.get("legal_name") or pt.get("short_name") or ""},
                     {"label": "Periode", "value": periode},
                     {"label": "Posisi bersih awal", "value": _rp(o["bersih"])},
                     {"label": "Posisi bersih akhir", "value": _rp(c["bersih"])}],
            "columns": cols, "items": items,
            "totals": [{"label": label_a, "value": _rp(c[a])}, {"label": label_b, "value": _rp(c[b])},
                       {"label": "Posisi bersih", "value": _rp(c["bersih"]), "strong": True}],
            "extra_tables": _tabel_jaminan(st), "notes": st.get("note") or ""}


async def html(st: Dict[str, Any], jenis: str, viewer: Optional[Dict[str, Any]] = None) -> str:
    """HTML berkop PT (gaya dokumen bawaan PT). `jenis` = `pelanggan` | `pemasok`. Nominal per pembaca lewat redaktor
    nominal: pelanggan = rantai `nominal_registry.PIUTANG_PESANAN` (sama dengan rekening koran pelanggan, M36 d),
    pemasok = kelompok `hutang`. `viewer=None` = sistem (tanpa penyamaran)."""
    import nominal_registry as nreg
    from services import nominal, pdf_service
    from services.pdf_engine import render_html
    if jenis == "pelanggan":
        doc = _dokumen(st, judul=JUDUL_GABUNGAN, pihak=st.get("customer") or {}, a="piutang", b="titipan",
                       label_a="Piutang", label_b="Titipan & kredit")
        kelompok = nreg.PIUTANG_PESANAN
    else:
        doc = _dokumen(st, judul=JUDUL_PEMASOK, pihak=st.get("supplier") or {}, a="hutang", b="uang_muka",
                       label_a="Hutang", label_b="Uang muka")
        kelompok = ("hutang",)
    eid = (st.get("entity") or {}).get("id") or ""
    cfg = await pdf_service.get_template_cfg(pdf_service.DEFAULT_CODE, eid)
    out = render_html(cfg, await pdf_service.get_branding(eid), doc)
    if viewer is None:
        return out
    return nominal.samarkan_html_kelompok(out, kelompok, await nominal.tersembunyi_untuk(viewer))[0]
