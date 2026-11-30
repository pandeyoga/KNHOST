"""CR-T5 (RP-05) — REKENING KORAN PELANGGAN disusun dari BARIS JURNAL akun piutang, bukan dari dokumen.

Saldo rekening koran = Σ debit − Σ kredit baris jurnal berakun piutang usaha (`known_codes("penjualan.piutang")`, semua
akun yang pernah dipakai PT itu) yang SUMBERNYA milik pelanggan itu, di PT itu — sehingga per tanggal berapa pun saldonya
sama dengan buku besar (aturan tanggal & status sama dengan `report_basis.saldo_akun_sen`: jurnal tidak-void, `date` ≤
akhir hari). Bagian `penalties` memakai akun piutang denda (`penjualan.piutang_denda`) dan tidak menambah saldo utama.

Pemetaan sumber jurnal → pelanggan ada di SATU fungsi (`customer_of_journal`, sejak G5-A T3 di
`services/party_resolver.py`): pengakuan penjualan (lewat pesanan),
kas kwitansi (lewat kwitansi), nota kredit/debit, retur, keputusan selisih bayar, kasus keuangan, saldo kredit, titipan
mutasi bank, denda; jurnal pembalik mengikuti jurnal asalnya (`ref.reverses_entry_id`). Jurnal akun piutang yang tidak
terpetakan (mis. jurnal manual) tidak tampil — selisihnya sudah dilaporkan INV-BAL-02
(`customer_balance_service.reconcile_gl`).

Catatan (RISIKO unit): uang muka yang belum menjadi pengurang piutang di buku besar tidak muncul di sini; layar menulis
"Titipan dan uang muka ada di kotak Eksposur."
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, safe_doc, to_cents
from db import db
from services.book_date import tanggal_buku, tanggal_panjang

# G5-A T3 — pemeta jurnal → pelanggan pindah ke `services/party_resolver.py` (satu pemeta untuk rekening koran, posting,
# isi jurnal lama, dan cek harian); nama lama tetap diekspor dari sini supaya pemanggil lama tidak berubah.
from services.party_resolver import (  # noqa: E402,F401
    DOC_KWITANSI, DOC_LABEL, DOC_NOTA_DENDA, DOC_NOTA_KREDIT, DOC_PENYESUAIAN, DOC_SURAT_JALAN, _LEWAT_DOKUMEN,
    _LEWAT_PESANAN, _PROYEKSI, _dasar, _doc, _muat, _pelanggan_pesanan, customer_of_journal,
    siapkan_pelanggan as _siapkan, sumber_pelanggan as _sumber,
)
PESAN_SEMUA_PT = "Pilih satu PT untuk rekening koran."
PESAN_TANGGAL = "Tanggal rekening koran harus berupa tanggal yang sah (tahun-bulan-tanggal)."
PESAN_URUTAN = "Tanggal \"Dari\" tidak boleh sesudah tanggal \"Sampai\"."
CATATAN_TITIPAN = "Titipan dan uang muka ada di kotak Eksposur."
JUDUL_PDF = "Rekening Koran Pelanggan"


def _sah(tgl: str) -> bool:
    try:
        return len(tgl) == 10 and tanggal_buku(tgl) == tgl
    except ValueError:
        return False


def periode(date_from: Optional[str], date_to: Optional[str]) -> Tuple[str, str]:
    """(`from`, `to`): `to` bawaan hari ini (WIB); `from` bawaan tanggal 1 bulan `to`. Galat → ValueError berkalimat."""
    to = str(date_to or "").strip() or tanggal_buku()
    if not _sah(to):
        raise ValueError(PESAN_TANGGAL)
    dari = str(date_from or "").strip() or f"{to[:8]}01"
    if not _sah(dari):
        raise ValueError(PESAN_TANGGAL)
    if dari > to:
        raise ValueError(PESAN_URUTAN)
    return dari, to


def _bagian() -> Dict[str, Any]:
    return {"opening_sen": 0, "rows": []}


def _tutup(b: Dict[str, Any]) -> Dict[str, Any]:
    saldo = b["opening_sen"]
    rows = []
    for r in b["rows"]:
        saldo += r.pop("_d") - r.pop("_c")
        rows.append({**r, "balance": from_cents(saldo)})
    return {"opening_balance": from_cents(b["opening_sen"]), "rows": rows, "closing_balance": from_cents(saldo)}


async def statement(customer_id: str, entity_id: str, date_from: Optional[str] = None,
                    date_to: Optional[str] = None) -> Dict[str, Any]:
    """Rekening koran (pelanggan, PT) untuk `from`–`to`: `{customer, entity, from, to, opening_balance, rows[],
    closing_balance, penalties: {opening_balance, rows[], closing_balance}, note}`. `opening_balance` = Σ debit − Σ kredit
    sebelum `from`. Baris: `date, doc_type, doc_label, doc_number, doc_id, trace_type, description, debit, credit,
    balance, je_id, je_number`."""
    from services import credit_profile_service as cps
    from services.gl_mapping_service import known_codes
    dari, sampai = periode(date_from, date_to)
    utama_kode = [c for c in await known_codes("penjualan.piutang", entity_id) if c]
    denda_kode = [c for c in await known_codes("penjualan.piutang_denda", entity_id) if c]
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "name": 1, "code": 1,
                                                                             "addresses": 1, "city": 1}) or {})
    q = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": utama_kode + denda_kode},
         "date": {"$lte": f"{sampai}T23:59:59.999999"}}
    journals = [je async for je in db.journal_entries.find(
        q, {"_id": 0, "id": 1, "number": 1, "date": 1, "created_at": 1, "source_type": 1, "source_id": 1,
            "source_label": 1, "description": 1, "ref": 1, "lines": 1})]
    journals.sort(key=lambda j: (str(j.get("date") or "")[:10], str(j.get("created_at") or ""), str(j.get("number"))))
    cache: Dict[Tuple[str, str], Any] = {}
    await _siapkan(journals, cache)
    utama, denda = _bagian(), _bagian()
    for je in journals:
        src = await _sumber(je, cache)
        if src["customer_id"] != customer_id:
            continue
        for b, kode in ((utama, utama_kode), (denda, denda_kode)):
            d = sum(to_cents(float(ln.get("debit") or 0)) for ln in je.get("lines") or [] if ln.get("account_code") in kode)
            c = sum(to_cents(float(ln.get("credit") or 0)) for ln in je.get("lines") or [] if ln.get("account_code") in kode)
            if not d and not c:
                continue
            if str(je.get("date") or "") < dari:
                b["opening_sen"] += d - c
                continue
            b["rows"].append({"date": str(je.get("date") or "")[:10], "doc_type": src["doc_type"],
                              "doc_label": DOC_LABEL.get(src["doc_type"], "Penyesuaian"),
                              "doc_number": src["doc_number"], "doc_id": src["doc_id"],
                              "trace_type": src["trace_type"], "reversal": bool(src.get("reversal")),
                              "description": je.get("description") or "",
                              "debit": from_cents(d), "credit": from_cents(c), "_d": d, "_c": c,
                              "je_id": je.get("id") or "", "je_number": je.get("number") or ""})
    pt = (await cps.ringkas_pt([entity_id]) or [{"id": entity_id}])[0]
    return {"customer": {"id": customer_id, "name": customer.get("name") or "", "code": customer.get("code") or ""},
            "entity": pt, "from": dari, "to": sampai, **_tutup(utama), "penalties": _tutup(denda),
            "note": CATATAN_TITIPAN}


def _rp(v: Any) -> str:
    from services.pdf_engine import fmt_rp
    return fmt_rp(v)


def statement_document(st: Dict[str, Any]) -> Dict[str, Any]:
    """Isi dokumen mesin PDF (`pdf_engine.render_html`) untuk rekening koran — kop & gaya dari PT (pemanggil)."""
    cols = [{"key": "date", "label": "Tanggal", "align": ""}, {"key": "doc", "label": "Dokumen", "align": ""},
            {"key": "desc", "label": "Keterangan", "align": ""}, {"key": "debit", "label": "Tagihan", "align": "num"},
            {"key": "credit", "label": "Pembayaran / Kredit", "align": "num"},
            {"key": "balance", "label": "Saldo", "align": "num"}]

    def isi(b: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = [{"date": tanggal_panjang(st["from"]), "doc": "", "desc": "Saldo awal", "debit": "", "credit": "",
                "balance": _rp(b["opening_balance"])}]
        for r in b["rows"]:
            out.append({"date": tanggal_panjang(r["date"]), "doc": f"{r['doc_label']} {r['doc_number']}".strip(),
                        "desc": r["description"], "debit": _rp(r["debit"]) if r["debit"] else "",
                        "credit": _rp(r["credit"]) if r["credit"] else "", "balance": _rp(r["balance"])})
        out.append({"date": tanggal_panjang(st["to"]), "doc": "", "desc": "Saldo akhir", "debit": "", "credit": "",
                    "balance": _rp(b["closing_balance"])})
        return out

    pt = st.get("entity") or {}
    cust = st.get("customer") or {}
    pen = st["penalties"]
    return {
        "title": JUDUL_PDF, "number": cust.get("code") or cust.get("name") or "",
        "date": f"{tanggal_panjang(st['from'])} – {tanggal_panjang(st['to'])}",
        "party_to": {"title": "Kepada", "name": cust.get("name") or ""},
        "meta": [{"label": "PT", "value": pt.get("legal_name") or pt.get("short_name") or ""},
                 {"label": "Periode", "value": f"{tanggal_panjang(st['from'])} – {tanggal_panjang(st['to'])}"},
                 {"label": "Saldo awal", "value": _rp(st["opening_balance"])},
                 {"label": "Saldo akhir", "value": _rp(st["closing_balance"])}],
        "columns": cols, "items": isi(st),
        "totals": [{"label": "Saldo akhir", "value": _rp(st["closing_balance"]), "strong": True}],
        "extra_tables": ([{"title": "Denda", "columns": cols, "items": isi(pen),
                           "note": "Denda tidak menambah saldo piutang usaha di atas."}]
                         if pen["rows"] or pen["opening_balance"] else []),
        "notes": st.get("note") or "",
    }


async def statement_html(st: Dict[str, Any], viewer: Optional[Dict[str, Any]] = None) -> str:
    """HTML rekening koran berkop PT (gaya dokumen bawaan PT, `pdf_service.get_template_cfg("__default__", PT)`).

    Putaran susulan tinjauan G3 (M36 d) — `viewer` = pengguna pencetak: tagihan & pembayaran di rekening koran adalah
    angka PER PESANAN (rantai harga jual), jadi "Rp …" disamarkan "Rp ••••" bila kelompok `nominal_registry.
    PIUTANG_PESANAN` tersembunyi baginya. `viewer=None` = sistem (tanpa penyamaran)."""
    import nominal_registry as nreg
    from services import nominal, pdf_service
    from services.pdf_engine import render_html
    eid = (st.get("entity") or {}).get("id") or ""
    cfg = await pdf_service.get_template_cfg(pdf_service.DEFAULT_CODE, eid)
    html = render_html(cfg, await pdf_service.get_branding(eid), statement_document(st))
    if viewer is None:
        return html
    return nominal.samarkan_html_kelompok(html, nreg.PIUTANG_PESANAN, await nominal.tersembunyi_untuk(viewer))[0]
