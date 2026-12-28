"""PK-43 (UX-16) — DAFTAR PERIKSA SEBELUM TUTUP BUKU: angka diambil dari sistem, satu PT, satu periode.

`GET /api/finance/closing/checklist` (router `closing.py`) memanggil `build(...)`. Tiap butir = satu fungsi di `CHECKS`
(berurutan; unit lain MENAMBAH butir dengan dekorator `@butir(...)` tanpa mengubah endpoint). Satu butir gagal dihitung
tidak menggagalkan butir lain: galat atau lewat batas waktu → `status="unknown"`, `detail` berisi sebabnya.

Bentuk butir: `{key, label, status, value, detail, link}`; `status` ∈ `ok` · `warning` · `blocking` · `unknown` · `info`
(ADAPTASI B-5: keterangan tanpa vonis — mis. `stok_cocok` untuk PT bermode adaptasi);
`link` = `{view, preset}` (layar tujuan + preset `useViewPreset`) atau `None`. `can_close` = tidak ada butir `blocking`.
Hanya empat butir yang menghalangi (periode berakhir, tidak bentrok, bulan sebelumnya, suspense nol) — semuanya aturan
server `close_period` (PK-11, K-15, P1-A C1). Butir lain memperingatkan saja; aturan tutup buku di server tidak diubah.

Sumber angka tiap butir memakai fungsi pemilik angkanya (`02` D1): `closing_service` (batas periode, bentrok, hari ini
WIB), `gl_service` (suspense, neraca saldo, rekonsiliasi persediaan, saldo akun per tanggal), `posting_registry`
(jenis dokumen gagal posting), `interco_service` (rumus sisa & refund), `period_unlock_service`, `fixed_asset_service`.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

from core_utils import from_cents, rupiah, to_cents
from db import db
from services import closing_service as cs
from services import gl_service as gl

#: Batas waktu teknis per butir (detik) — bukan aturan bisnis: hitungan berat (neraca saldo, rekonsiliasi persediaan)
#: yang melewatinya jatuh ke `unknown` supaya butir lain tetap tampil.
BATAS_DETIK = 20.0

#: Field tanggal dokumen gagal posting (urutan pencarian; jenis dokumen di registri memakai nama berbeda).
FIELD_TANGGAL = ("tanggal_buku", "txn_date", "receipt_date", "bill_date", "settle_date", "return_date", "doc_date",
                 "date", "acquisition_date", "period", "created_at")


@dataclass
class Konteks:
    entity_id: str
    period_type: str
    period_key: str
    start: str
    end: str
    today: str


Fungsi = Callable[[Konteks], Awaitable[Dict[str, Any]]]
#: Daftar butir berurutan: (key, label, link, hanya_bulanan, fungsi).
CHECKS: List[tuple] = []


def butir(key: str, label: str, link: Optional[Dict[str, Any]] = None, *, hanya_bulanan: bool = False):
    """Daftarkan satu butir daftar periksa (urutan = urutan pendaftaran)."""
    def _daftar(fn: Fungsi) -> Fungsi:
        CHECKS.append((key, label, link, hanya_bulanan, fn))
        return fn
    return _daftar


def _hasil(status: str, value: Any = None, detail: str = "") -> Dict[str, Any]:
    return {"status": status, "value": value, "detail": detail}


def _tgl(iso: str) -> str:
    from services.book_date import tanggal_panjang
    try:
        return tanggal_panjang(iso)
    except Exception:  # noqa: BLE001 — teks pesan saja
        return iso


def _pick(doc: Dict[str, Any], dotted: str) -> Any:
    cur: Any = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


# ── 1–4: butir yang menghalangi (aturan server yang sudah ada) ─────────────────────────────────────────────────────
@butir("periode_berakhir", "Periode sudah berakhir")
async def _periode_berakhir(k: Konteks) -> Dict[str, Any]:
    if k.end < k.today:
        return _hasil("ok", None, f"Periode berakhir {_tgl(k.end)}.")
    return _hasil("blocking", None, cs._not_ended_message(k.period_type, k.period_key, k.end))


@butir("tidak_bentrok", "Tidak bentrok dengan penutupan lain")
async def _tidak_bentrok(k: Konteks) -> Dict[str, Any]:
    rec = await cs._blocking_closing(k.entity_id, k.period_type, k.start, k.end)
    if not rec:
        return _hasil("ok", None, "Tidak ada penutupan aktif yang tumpang tindih.")
    label = rec.get("period_label") or rec.get("period_key") or ""
    return _hasil("blocking", label, f"Bentrok dengan penutupan {label} yang masih aktif. Buka kembali dulu "
                                     "untuk menutup ulang.")


@butir("bulan_sebelumnya", "Bulan sebelumnya sudah ditutup")
async def _bulan_sebelumnya(k: Konteks) -> Dict[str, Any]:
    lama = await cs.periksa_urutan(k.entity_id, k.period_type, k.period_key, k.start)
    if not lama:
        return _hasil("ok", None, "Tidak ada bulan sebelumnya yang berisi jurnal dan masih terbuka.")
    return _hasil("blocking" if lama["blocks"] else "warning", lama["period_label"], lama["message"])


# MN-T2 — dua butir membuka seksinya di layar Tutup Buku (dulu tab Suspense / Rekonsiliasi di Jurnal & Buku Besar).
@butir("suspense_nol", "Saldo akun penampung nol", {"view": "closing", "preset": {"seksi": "akun-sementara"}})
async def _suspense_nol(k: Konteks) -> Dict[str, Any]:
    saldo = await gl.suspense_balance(k.entity_id, k.end)
    if abs(saldo) <= cs.EPS:
        return _hasil("ok", 0.0, f"Saldo akun penampung (Suspense) per {_tgl(k.end)} Rp 0.")
    return _hasil("blocking", saldo, f"Saldo akun penampung (Suspense) per {_tgl(k.end)} {rupiah(saldo)} — "
                                     "reklasifikasi dulu di seksi Akun sementara (Tutup Buku).")


# ── 5 dst.: butir peringatan ─────────────────────────────────────────────────────────────────────────────────────────
@butir("posting_gagal", "Tidak ada jurnal yang gagal diposting", {"view": "posting-failures", "preset": None})
async def _posting_gagal(k: Konteks) -> Dict[str, Any]:
    from services import posting_registry as reg
    per_jenis: Dict[str, int] = {}
    for kind, spec in reg.KINDS.items():
        q = {"$and": [reg.panel_query(kind), {spec["entity_field"]: k.entity_id}]}   # G7-T — juga proses yang terhenti
        proj = {"_id": 0, **{f: 1 for f in FIELD_TANGGAL}}
        if spec.get("per_step"):
            proj[spec.get("items_field") or "steps"] = 1
        n = 0
        async for d in db[spec["collection"]].find(q, proj):
            tgl = next((str(v) for v in (_pick(d, f) for f in FIELD_TANGGAL) if v), "")
            if tgl and tgl[:10] > k.end:
                continue   # dokumen sesudah periode ini
            if spec.get("per_step"):
                n += len(reg.rows_of(kind, d))
            else:
                n += 1
        if n:
            per_jenis[spec["label"]] = n
    total = sum(per_jenis.values())
    if not total:
        return _hasil("ok", 0, f"Tidak ada dokumen bertanggal sampai {_tgl(k.end)} yang jurnalnya gagal.")
    rinci = ", ".join(f"{lbl} {n}" for lbl, n in per_jenis.items())
    return _hasil("warning", total, f"{total} dokumen bertanggal sampai {_tgl(k.end)} jurnalnya gagal ({rinci}). "
                                    "Ulangi di Posting Gagal.")


@butir("neraca_saldo", "Neraca saldo seimbang", {"view": "general-ledger", "preset": {"tab": "trial"}})
async def _neraca_saldo(k: Konteks) -> Dict[str, Any]:
    tb = await gl.trial_balance(as_of=k.end, scope={"entity_id": k.entity_id})
    selisih = round(float(tb.get("total_debit") or 0) - float(tb.get("total_credit") or 0), 2)
    if tb.get("balanced"):
        return _hasil("ok", selisih, f"Debit = kredit per {_tgl(k.end)} ({rupiah(tb.get('total_debit') or 0)}).")
    return _hasil("warning", selisih, f"Debit − kredit per {_tgl(k.end)} berselisih {rupiah(selisih)}.")


@butir("stok_cocok", "Nilai stok sama dengan akun persediaan", {"view": "closing", "preset": {"seksi": "persediaan"}})
async def _stok_cocok(k: Konteks) -> Dict[str, Any]:
    # ADAPTASI P1a (B-5, A-1) — PT bermode adaptasi mencatat stok tanpa jurnal: selisih nilai stok vs akun persediaan
    # memang belum dibukukan (true-up saldo awal saat keuangan mulai dipakai) → info, bukan peringatan.
    from services import adaptasi_service
    if await adaptasi_service.mode_aktif(k.entity_id):
        return _hasil("info", None, adaptasi_service.INFO_BELUM_DIBUKUKAN)
    rec = await gl.inventory_reconciliation([k.entity_id])
    row = next((r for r in rec.get("rows") or [] if r.get("entity_id") == k.entity_id), None)
    if row is None:
        return _hasil("unknown", None, "PT ini tidak ditemukan di rekonsiliasi persediaan.")
    teks = (f"Nilai stok {rupiah(row['subledger_value'])} · akun persediaan {rupiah(row['gl_balance'])} · selisih "
            f"{rupiah(row['difference'])} (keadaan hari ini).")
    if row.get("saldo_awal_pertama") and not row.get("reconciled"):   # G1-I — pernah bermode adaptasi
        teks = f"{teks} {adaptasi_service.SALDO_AWAL_BELUM}"
    return _hasil("ok" if row.get("reconciled") else "warning", row.get("difference"), teks)


# G6-A T6 (MK-1; laporan 15 N9-03) — WIP makloon 1-1350 dan GR/IR 2-1150 (akun kontrol sejak G6-A T5) dibanding buku
# pembantunya (`makloon_rekon_service`, keadaan hari ini seperti `stok_cocok`). `value` = jumlah selisih rupiah.
@butir("wip_makloon_cocok", "Saldo WIP makloon & GR/IR sama dengan buku pembantunya",
       {"view": "closing", "preset": {"seksi": "wip-makloon"}})
async def _wip_makloon_cocok(k: Konteks) -> Dict[str, Any]:
    from services import makloon_rekon_service as mrs
    r = await mrs.rekonsiliasi(k.entity_id)
    w, g = r["wip"], r["gr_ir"]
    teks_w = (f"WIP makloon {w['akun']}: buku {rupiah(w['saldo_akun'])} · barang di mitra + jasa tertunda "
              f"{rupiah(w['buku_pembantu'])} · selisih {rupiah(w['selisih'])}")
    teks_g = (f"GR/IR {g['akun']}: tak terhubung ke PO/SPK {rupiah(g['tak_terhubung'])} · jasa makloon diterima vs "
              f"tagihan menunggu faktur selisih {rupiah(g['selisih_makloon'])}")
    # Spesifikasi T6 (putaran perbaikan 1) — nilai = jumlah selisih dalam rupiah (|WIP| + |GR/IR|, akun di luar toleransi
    # saja); disamarkan bersama rincian & kalimat untuk pelaku tanpa izin harga pokok (`nominal_registry` butir_rekon_wip).
    nilai_sen = sum(abs(to_cents(b["selisih"])) for b in (w, g) if not b["cocok"])
    # G6-B (putaran perbaikan 1, T3-I3) — faktur jasa makloon berselisih yang menunggu persetujuan: hutang mitra belum
    # lahir (masih GR/IR pada nilai diterima) sampai diputus — disebut supaya tidak terlewat saat tutup buku.
    tunggu_n, tunggu_sen = 0, 0
    async for b in db.vendor_bills.find({"entity_id": k.entity_id, "status": "awaiting_invoice",
                                         "invoice_variance_request.status": "menunggu"},
                                        {"_id": 0, "invoice_variance_request.amount": 1}):
        tunggu_n += 1
        tunggu_sen += abs(to_cents(float((b.get("invoice_variance_request") or {}).get("amount") or 0)))
    teks_t = (f" {tunggu_n} faktur jasa makloon berselisih (total selisih {rupiah(from_cents(tunggu_sen))}) menunggu "
              "persetujuan di Pusat Persetujuan › Tagihan supplier; hutang mitranya baru lahir sesudah diputus."
              if tunggu_n else "")
    rincian = {"wip": w, "gr_ir": g,
               "selisih_faktur_menunggu": {"jumlah": tunggu_n, "selisih": from_cents(tunggu_sen)}}
    return {**_hasil("ok" if not (nilai_sen or tunggu_n) else "warning", from_cents(nilai_sen),
                     f"{teks_w} — {teks_g} (keadaan hari ini).{teks_t}"), "rincian": rincian}


@butir("bank_cocok", "Mutasi bank sampai akhir periode sudah dicocokkan", {"view": "bank-reconciliation", "preset": None})
async def _bank_cocok(k: Konteks) -> Dict[str, Any]:
    q = {"entity_id": k.entity_id, "status": "unmatched", "stmt_date": {"$lte": gl._gl_day_end(k.end)}}
    n = await db.bank_statement_lines.count_documents(q)
    if not n:
        return _hasil("ok", 0, f"Tidak ada mutasi bank sampai {_tgl(k.end)} yang belum dicocokkan.")
    # G6-A T7 (laporan 14 RB-05) — mutasi KELUAR yang belum dicocokkan = pengeluaran yang belum dicatat (kas/jurnalnya
    # belum ada); disebut terpisah. Hitungan butir tidak berubah.
    keluar = await db.bank_statement_lines.count_documents({**q, "direction": "out"})
    teks_keluar = (f" {keluar} mutasi keluar di antaranya belum dicatat (catat dari baris mutasi di Rekonsiliasi Bank)."
                   if keluar else "")
    return {**_hasil("warning", n, f"{n} mutasi bank sampai {_tgl(k.end)} belum dicocokkan.{teks_keluar}"),
            "rincian": {"keluar": keluar, "masuk": n - keluar}}


# Kas & Bank 1 (Tugas 4, spesifikasi §5.2) — Pindah Dana dua tahap yang uangnya masih di jalan per akhir periode, dan
# saldo akun dana dalam perjalanan (`kas_bank.kas_transit`) per tanggal itu: keduanya semestinya nol saat tutup buku.
@butir("dana_dalam_perjalanan", "Dana dalam perjalanan nol",
       {"view": "fund-transfers", "preset": {"status": "dalam_perjalanan"}})
async def _dana_dalam_perjalanan(k: Konteks) -> Dict[str, Any]:
    from services import fund_transfer_service as fts
    from services import gl_mapping_service as glm
    from services.nilai_pengaturan import nilai
    dok = await fts.dalam_perjalanan(k.entity_id, k.end)
    saldo = await gl.accounts_balance_cents(await glm.known_codes("kas_bank.kas_transit", k.entity_id), k.entity_id,
                                            as_of=k.end)
    tol = to_cents(float(await nilai("finance.rounding_tolerance_rupiah", k.entity_id)))   # KF-T7 — ambang sen
    # `value` = jumlah dokumen (angka, seperti butir hitungan lain di layar); rincian rupiah di `rincian`.
    rincian = {"jumlah": dok["jumlah"], "total": dok["total"], "saldo_akun": from_cents(saldo), "nomor": dok["nomor"]}
    teks_saldo = f"Saldo akun dana dalam perjalanan per {_tgl(k.end)} {rupiah(from_cents(saldo))}."
    if not dok["jumlah"] and abs(saldo) <= tol:
        return {**_hasil("ok", 0, f"Tidak ada Pindah Dana yang masih dalam perjalanan per {_tgl(k.end)}. "
                                  f"{teks_saldo}"), "rincian": rincian}
    rinci = ", ".join(dok["nomor"]) + (" …" if dok["jumlah"] > len(dok["nomor"]) else "")
    teks_dok = (f"{dok['jumlah']} Pindah Dana masih dalam perjalanan per {_tgl(k.end)} ({rupiah(dok['total'])}: "
                f"{rinci}) — catat Terima saat dana masuk rekening tujuan. " if dok["jumlah"] else "")
    return {**_hasil("warning", dok["jumlah"], teks_dok + teks_saldo), "rincian": rincian}


# ── G6-A T7 (09-BR-05 / B10, laporan 14 §6) — kas yang masih menunggu keputusan, tunai belum disetor, reimbursement ──
NOMOR_DISEBUT = 5   # nomor dokumen yang ditulis di kalimat butir (sisanya "…"; lengkapnya di `rincian`)


def _sebut(nomor: List[str]) -> str:
    return ", ".join(nomor[:NOMOR_DISEBUT]) + (" …" if len(nomor) > NOMOR_DISEBUT else "")


async def _nomor(coll: str, q: Dict[str, Any]) -> List[str]:
    return [str(d.get("number") or d.get("id") or "") async for d in db[coll].find(q, {"_id": 0, "number": 1, "id": 1})]


def _sampai(nilai: Any, akhir: str) -> bool:
    """Tinjauan akhir G6 (kursi tutup M-2) — tanggal BUKU WIB dokumen ≤ `akhir`: stempel ber-zona (UTC `now_iso`) diubah ke
    WIB, tanggal yang diketik apa adanya (`book_date.tanggal_buku`). Saringan kueri `≤ "<akhir>T23:59:59"` tetap dipakai
    sebagai himpunan calon (WIB di depan UTC, jadi tidak ada yang terlewat); bentuk tak dikenal → 10 huruf pertama."""
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(nilai) <= akhir
    except ValueError:
        return str(nilai or "")[:10] <= akhir


#: (koleksi, field tanggal, label) — dokumen kas yang menunggu orang kedua (`approval_backlog_service.QUEUES`).
KAS_MENUNGGU = (("cash_out_requests", "txn_date", "kas keluar manual (PKK)"),
                ("cash_counts", "tanggal", "selisih opname kas"),
                ("petty_expenses", "tanggal", "pengeluaran kas kecil"))


@butir("kas_menunggu", "Tidak ada kas yang menunggu persetujuan",
       {"view": "cash-management", "preset": {"status": "menunggu_persetujuan"}})
async def _kas_menunggu(k: Konteks) -> Dict[str, Any]:
    per: Dict[str, List[str]] = {}
    for coll, fld, label in KAS_MENUNGGU:
        nomor = [str(d.get("number") or d.get("id") or "") async for d in db[coll].find(
            {"entity_id": k.entity_id, "status": "menunggu_persetujuan", fld: {"$lte": gl._gl_day_end(k.end)}},
            {"_id": 0, "number": 1, "id": 1, fld: 1}) if _sampai(d.get(fld), k.end)]
        if nomor:
            per[label] = nomor
    total = sum(len(v) for v in per.values())
    rincian = {label: {"jumlah": len(v), "nomor": v} for label, v in per.items()}
    if not total:
        return {**_hasil("ok", 0, f"Tidak ada kas bertanggal sampai {_tgl(k.end)} yang menunggu persetujuan."),
                "rincian": rincian}
    teks = "; ".join(f"{len(v)} {label}: {_sebut(v)}" for label, v in per.items())
    return {**_hasil("warning", total, f"Menunggu persetujuan orang kedua — {teks}. Putuskan di Persetujuan Saya "
                                       "sebelum menutup buku."), "rincian": rincian}


@butir("tunai_belum_disetor", "Tunai yang dipegang pencatat sudah disetor", {"view": "cash-holdings", "preset": None})
async def _tunai_belum_disetor(k: Konteks) -> Dict[str, Any]:
    from services import cash_holding_service as chs
    titipan: List[str] = []
    sisa_sen = 0
    async for h in db.cash_holdings.find({"entity_id": k.entity_id, "status": {"$in": list(chs.TERBUKA)},
                                          "received_at": {"$lte": gl._gl_day_end(k.end)}},
                                         {"_id": 0, "number": 1, "id": 1, "amount": 1, "deposited_amount": 1,
                                          "received_at": 1}):
        if not _sampai(h.get("received_at"), k.end):
            continue
        titipan.append(str(h.get("number") or h.get("id") or ""))
        sisa_sen += to_cents(float(h.get("amount") or 0)) - to_cents(float(h.get("deposited_amount") or 0))
    setoran: List[str] = []
    setoran_sen = 0
    async for d in db.cash_deposits.find({"entity_id": k.entity_id, "status": chs.DIAJUKAN},
                                         {"_id": 0, "number": 1, "id": 1, "amount": 1}):
        setoran.append(str(d.get("number") or d.get("id") or ""))
        setoran_sen += to_cents(float(d.get("amount") or 0))
    rincian = {"titipan": {"jumlah": len(titipan), "nomor": titipan, "total": from_cents(sisa_sen)},
               "setoran": {"jumlah": len(setoran), "nomor": setoran, "total": from_cents(setoran_sen)}}
    n = len(titipan) + len(setoran)
    if not n:
        return {**_hasil("ok", 0, f"Tidak ada tunai titipan sampai {_tgl(k.end)} yang belum disetor."),
                "rincian": rincian}
    bagian = []
    if titipan:
        bagian.append(f"{len(titipan)} titipan tunai belum disetor ({rupiah(from_cents(sisa_sen))}): {_sebut(titipan)}")
    if setoran:
        bagian.append(f"{len(setoran)} setoran belum diterima kasir ({rupiah(from_cents(setoran_sen))}): "
                      f"{_sebut(setoran)}")
    return {**_hasil("warning", n, "; ".join(bagian) + " (keadaan hari ini)."), "rincian": rincian}


@butir("reimbursement_belum_dibayar", "Reimbursement yang disetujui sudah dibayar",
       {"view": "petty-cash", "preset": {"bagian": "reimbursement", "status": "belum_dibayar"}})
async def _reimbursement_belum_dibayar(k: Konteks) -> Dict[str, Any]:
    from services import reimbursement_service as rs
    nomor = await _nomor(rs.COLL, {"entity_id": k.entity_id, "status": rs.DISETUJUI, "hutang.status": "open"})
    if not nomor:
        return _hasil("ok", 0, "Tidak ada reimbursement disetujui yang belum dibayar.")
    return {**_hasil("warning", len(nomor), f"{len(nomor)} reimbursement disetujui belum dibayar (hutang reimburse "
                                            f"karyawan): {_sebut(nomor)} (keadaan hari ini)."),
            "rincian": {"jumlah": len(nomor), "nomor": nomor}}


# Kas & Bank 4 (Tugas 3, spesifikasi §5.5) — saldo akun uang muka (1-1400 uang muka karyawan; akun uang muka pemasok
# bila PT sudah pindah) dibanding daftar uang muka terbuka (`supplier_advance_service.uang_muka_terbuka`). Peringatan
# saja: 1-1400 juga memuat biaya dibayar dimuka, jadi selisihnya bisa wajar. Tautan (Tugas 4b): Kas Kecil bagian "Uang
# muka terbuka" — Kas Kecil memilih bagiannya lewat `preset.bagian` (sama dengan bagian "Dana tetap").
# Tugas 4a (§5.5 "dan jumlah PD lewat tenggat") — PD cair PT ini yang LPJ-nya lewat tenggat (pembaca tenggat Tugas 2
# `cash_advance_service.jatuh_tempo_lpj`, keadaan hari ini) ikut memperingatkan; jumlah & nomornya di `rincian`
# (`pd_lewat_tenggat`).
# Gelombang akhir (tinjauan akhir M9) — `value` = jumlah MASALAH (akun berselisih + PD lewat tenggat), bukan hanya akun
# berselisih: butir yang memperingatkan karena PD lewat tenggat tidak lagi bernilai 0. Rinciannya di `rincian.masalah`
# (`akun_berselisih`, `pd_lewat_tenggat`) dan kalimat dibuka "Perlu dilihat: …". Kontrak layar: `ClosingChecklistPanel`
# `UNIT.uang_muka_cocok` = "masalah".
PD_LEWAT_DISEBUT = 5   # nomor PD lewat tenggat yang ditulis di kalimat butir (sisanya "…"; lengkapnya di `rincian`)


@butir("uang_muka_cocok", "Saldo akun uang muka sama dengan daftar uang muka terbuka",
       {"view": "petty-cash", "preset": {"bagian": "uang-muka-terbuka"}})
async def _uang_muka_cocok(k: Konteks) -> Dict[str, Any]:
    from services import cash_advance_service as cas
    from services import supplier_advance_service as sas
    from services.nilai_pengaturan import nilai
    tol = to_cents(float(await nilai("finance.rounding_tolerance_rupiah", k.entity_id)))   # KF-T7 — ambang sen
    d = await sas.uang_muka_terbuka(k.entity_id)
    beda = [a for a in d["akun"] if abs(to_cents(a["selisih"])) > tol]
    lewat = [str(j["pd"].get("number") or j["pd"].get("id") or "") for j in await cas.jatuh_tempo_lpj([k.entity_id])]
    # G1-A (09-CC-06) — angkanya keadaan HARI INI (daftar uang muka terbuka tidak punya potret per tanggal). Saat menutup
    # periode yang sudah lewat, kalimatnya menyebut tanggal penilaian dan akhir periode supaya tidak dibaca "per akhir
    # periode"; `rincian.dinilai_per` / `akhir_periode` untuk layar.
    lampau = str(k.end or "")[:10] < str(k.today or "")[:10]
    keadaan = (f"(dinilai dengan keadaan {_tgl(str(k.today)[:10])}, bukan per akhir periode {_tgl(str(k.end)[:10])} — "
               f"uang muka yang lahir atau selesai sesudah {_tgl(str(k.end)[:10])} ikut terhitung)"
               if lampau else "(keadaan hari ini)")
    # G5-B (08-DP-K9) — Uang Muka Pemasok yang sudah diajukan/disetujui tetapi belum dibayar, dan pemakaian uang muka
    # (potongan tagihan, kembali, hangus) yang jurnalnya gagal: dua butir yang dulu tidak tampil di daftar periksa.
    ump_belum = [u.get("number") or u.get("id") async for u in db.supplier_prepayments.find(
        {"entity_id": k.entity_id, "status": {"$in": ["submitted", "approved"]}}, {"_id": 0, "number": 1, "id": 1})]
    pakai_gagal = [p.get("dokumen_nomor") or p.get("id") async for p in db.uang_muka_pemakaian.find(
        {"entity_id": k.entity_id, "gl_status": "failed", "status": {"$in": ["dipesan", "diterapkan"]}},
        {"_id": 0, "dokumen_nomor": 1, "id": 1})]
    rincian = {"akun": d["akun"], "pemasok_pindah": d["pemasok_pindah"],
               "pd_lewat_tenggat": {"jumlah": len(lewat), "nomor": lewat},
               "uang_muka_pemasok_belum_dibayar": {"jumlah": len(ump_belum), "nomor": ump_belum},
               "pemakaian_uang_muka_gagal": {"jumlah": len(pakai_gagal), "nomor": pakai_gagal},
               "masalah": {"akun_berselisih": len(beda), "pd_lewat_tenggat": len(lewat),
                           **({"pemakaian_uang_muka_gagal": len(pakai_gagal)} if pakai_gagal else {})},
               "dinilai_per": str(k.today or "")[:10], "akhir_periode": str(k.end or "")[:10]}
    teks = " — ".join(f"{a['akun']} {a['nama']}: buku {rupiah(a['saldo'])} · daftar {rupiah(a['daftar'])} · selisih "
                      f"{rupiah(a['selisih'])}" for a in d["akun"])
    if lewat:
        disebut = ", ".join(lewat[:PD_LEWAT_DISEBUT]) + (" …" if len(lewat) > PD_LEWAT_DISEBUT else "")
        teks_lewat = (f"{len(lewat)} PD lewat tenggat LPJ: {disebut} — ingatkan pemegangnya (Meja Keuangan › LPJ uang "
                      "muka lewat tenggat).")
    else:
        teks_lewat = "Tidak ada PD yang lewat tenggat LPJ."
    ket = " ".join(dict.fromkeys(a["keterangan"] for a in beda if a["keterangan"]))
    masalah = " dan ".join(x for x in (f"{len(beda)} akun berselisih" if beda else "",
                                       f"{len(lewat)} PD lewat tenggat LPJ" if lewat else "",
                                       f"{len(pakai_gagal)} jurnal pemakaian uang muka pemasok gagal" if pakai_gagal
                                       else "") if x)
    teks_ump = (f"{len(ump_belum)} uang muka pemasok sudah diajukan/disetujui tetapi belum dibayar: "
                f"{', '.join(ump_belum[:PD_LEWAT_DISEBUT])}{' …' if len(ump_belum) > PD_LEWAT_DISEBUT else ''}."
                if ump_belum else "")
    teks_gagal = ("Ulangi jurnal pemakaian uang muka di Keuangan › Posting Gagal." if pakai_gagal else "")
    kalimat = " ".join(x for x in (f"Perlu dilihat: {masalah}." if masalah else "", f"{teks} {keadaan}.", ket,
                                   teks_lewat, teks_ump, teks_gagal) if x)
    jumlah = len(beda) + len(lewat) + len(pakai_gagal)
    return {**_hasil("warning" if masalah else "ok", jumlah, kalimat), "rincian": rincian}


# G6-A T7 (09-DP-05, 09-BR-05) — Hutang Usaha 2-1100 dan Hutang Biaya 2-1120 dicocokkan PER JENIS dengan sisa tagihannya
# (rumus satu sumber dengan Hutang › Tagihan: `routers.vendor_bills._ap_reconciliation[_biaya]`, pembaca tagihan terbuka
# `vendor_bill_service.open_payables`). Keadaan hari ini (tagihan tidak punya potret per tanggal). `value` = jenis berselisih.
@butir("hutang_cocok", "Saldo hutang usaha & hutang biaya sama dengan sisa tagihannya",
       {"view": "vendor-bills", "preset": None})
async def _hutang_cocok(k: Konteks) -> Dict[str, Any]:
    from routers.vendor_bills import _ap_reconciliation, _ap_reconciliation_biaya
    from services import vendor_kind as vk
    from services.nilai_pengaturan import nilai
    from services.vendor_bill_service import open_payables
    tol = to_cents(float(await nilai("finance.rounding_tolerance_rupiah", k.entity_id)))
    sen = {vk.USAHA: 0, vk.BIAYA: 0}
    for item in await open_payables({"entity_id": k.entity_id}):
        if item["jenis"] == "tagihan":   # biaya masuk dihitung `_ap_reconciliation` sendiri
            sen[vk.ledger_tagihan(item["bill"])] += to_cents(item["fin"]["outstanding"])
    rincian = {vk.USAHA: await _ap_reconciliation([k.entity_id], sen[vk.USAHA]),
               vk.BIAYA: await _ap_reconciliation_biaya([k.entity_id], sen[vk.BIAYA])}
    beda = [j for j, r in rincian.items() if abs(to_cents(r["unexplained"])) > tol]
    teks = " — ".join(f"{vk.LABEL_LEDGER[j]}: buku {rupiah(r['gl_balance'])} · seharusnya {rupiah(r['expected_gl'])} "
                      f"(sisa tagihan {rupiah(r['bills_outstanding'])}) · selisih {rupiah(r['unexplained'])}"
                      for j, r in rincian.items())
    # P1-A (RP1) — ongkos perbaikan di mitra dari sebelum tagihannya lahir otomatis: sebab selisih yang jalan keluarnya pasti.
    from services.repair_tagihan_service import ringkas_perlu_tagihan
    n, nilai_rpr = await ringkas_perlu_tagihan(k.entity_id)
    teks_rpr = (f" {n} perbaikan di mitra belum punya tagihan ({rupiah(nilai_rpr)}): buat tagihannya di Gudang › Perbaikan, saringan Perlu "
                "tagihan." if n else "")
    return {**_hasil("warning" if beda or n else "ok", len(beda), f"{teks} (keadaan hari ini).{teks_rpr}"),
            "rincian": {**rincian, "perbaikan_perlu_tagihan": {"jumlah": n, "nilai": nilai_rpr}}}


# Tinjauan akhir G6 (kursi pihak I-3; rancangan kartu pihak §6, E8) — cek harian buku pembantu G6-D: saldo akun pihak
# (piutang, denda, titipan, saldo kredit, hutang usaha/biaya, uang muka) vs Σ buku pembantu per pihak, keadaan HARI INI
# (`subledger_check_service.butir_tutup_buku`, satu rumus dengan job harian & panel Posting Gagal). Peringatan, tidak
# menahan. `value` = status PT (hijau/kuning/merah); angka per buku di `rincian.buku` (registri nominal: jenis
# `tutup_buku` → butir ini → `cek_buku_pembantu`).
@butir("buku_pembantu_cocok", "Buku pembantu per pihak sama dengan buku besar",
       {"view": "posting-failures", "preset": None})
async def _buku_pembantu_cocok(k: Konteks) -> Dict[str, Any]:
    from services import subledger_check_service as slc
    b = await slc.butir_tutup_buku(k.entity_id, k.end)
    return {**_hasil("ok" if b["status"] == "ok" else "warning", b["value"], b["detail"]), "rincian": b["rincian"]}


# G6-A T9 (VB-3, M23; 09-DP-06) — draf tagihan/jurnal berulang untuk periode ini yang belum diajukan/diputus, termasuk
# draf periode tertutup yang dipindah ke periode ini (`dipindah_dari`). `value` = jumlah draf.
@butir("draf_berulang", "Draf tagihan & jurnal berulang periode ini sudah diproses",
       {"view": "recurring-bills", "preset": None})
async def _draf_berulang(k: Konteks) -> Dict[str, Any]:
    bulan = {"$gte": k.start[:7], "$lte": k.end[:7]}
    tgl = {"$gte": k.start, "$lte": gl._gl_day_end(k.end)}
    per: Dict[str, List[str]] = {}
    dipindah = 0
    for coll, status, nomor, tanggal, label in (
            ("vendor_bills", ["draft", "pending_approval"], "bill_number", "bill_date", "tagihan biaya"),
            ("journal_proposals", ["draft", "pending"], "id", "payload.date", "usulan jurnal")):
        async for d in db[coll].find({"entity_id": k.entity_id, "recurring_template_id": {"$exists": True, "$ne": ""},
                                      "status": {"$in": status},
                                      "$or": [{"period": bulan}, {tanggal: tgl}]},
                                     {"_id": 0, nomor: 1, "id": 1, "recurring_name": 1, "dipindah_dari": 1}):
            per.setdefault(label, []).append(f"{d.get('recurring_name') or ''} ({d.get(nomor) or d.get('id')})".strip())
            dipindah += 1 if d.get("dipindah_dari") else 0
    total = sum(len(v) for v in per.values())
    rincian = {label: {"jumlah": len(v), "nomor": v} for label, v in per.items()}
    rincian["dipindah_dari_periode_tertutup"] = dipindah
    if not total:
        return {**_hasil("ok", 0, "Tidak ada draf tagihan atau jurnal berulang periode ini yang tertunda."),
                "rincian": rincian}
    teks = "; ".join(f"{len(v)} {label}: {_sebut(v)}" for label, v in per.items())
    tambah = (f" {dipindah} di antaranya dipindah dari periode yang sudah ditutup." if dipindah else "")
    return {**_hasil("warning", total, f"Draf berulang belum diajukan/diputus — {teks}.{tambah}"), "rincian": rincian}


async def _sisa_dokumen_antar_pt(entity_id: str) -> Dict[str, int]:
    """Σ sisa dokumen antar-PT TERBUKA (keadaan hari ini, sen) — rumus `interco_service`: dagang (sisa − refund yang
    belum dibayar), pinjaman (`outstanding`), pindah aset belum dibayar (`transfer.price`). Sisi piutang = PT ini
    penjual / pemberi pinjaman / pengirim aset; sisi utang = pembeli / peminjam / penerima aset."""
    from services import interco_service as ics
    out = {"piutang": 0, "utang": 0}
    for sisi, fld in (("piutang", "seller_entity_id"), ("utang", "buyer_entity_id")):
        async for d in db.interco_transactions.find({"role": "seller", fld: entity_id,
                                                     "status": {"$nin": ["draft", "cancelled"]}}, {"_id": 0}):
            if d.get("status") in ics.OPEN_STATUSES:
                sisa = (float(d.get("grand_total") or 0) - float(d.get("settled_amount") or 0)
                        - float(d.get("returned_amount") or 0))
                out[sisi] += to_cents(sisa)
            out[sisi] -= to_cents(ics.refund_left_of(d))   # retur sesudah lunas: penjual berutang kembali (PK-31)
    for sisi, fld in (("piutang", "lender_entity_id"), ("utang", "borrower_entity_id")):
        async for r in db.interco_loans.find({"role": "lender", fld: entity_id,
                                              "status": {"$in": ["disbursed", "partially_repaid"]}},
                                             {"_id": 0, "outstanding": 1}):
            out[sisi] += to_cents(float(r.get("outstanding") or 0))
    for sisi, fld in (("piutang", "transfer.from_entity_id"), ("utang", "transfer.to_entity_id")):
        async for a in db.fin_fixed_assets.find({fld: entity_id, "transfer.settled": False}, {"_id": 0, "transfer": 1}):
            out[sisi] += to_cents(float((a.get("transfer") or {}).get("price") or 0))
    return out


@butir("antar_pt_cocok", "Saldo antar-PT di buku besar sama dengan dokumennya",
       {"view": "interco-transactions", "preset": {"tab": "balances"}})
async def _antar_pt_cocok(k: Konteks) -> Dict[str, Any]:
    from services import gl_mapping_service as glm
    from services.nilai_pengaturan import nilai
    tol = to_cents(float(await nilai("finance.rounding_tolerance_rupiah", k.entity_id)))   # KF-T7 — ambang sen
    gl_ar = await gl.accounts_balance_cents(await glm.known_codes("antar_pt.piutang_ic", k.entity_id), k.entity_id,
                                            as_of=k.end)
    gl_ap = -await gl.accounts_balance_cents(await glm.known_codes("antar_pt.utang_ic", k.entity_id), k.entity_id,
                                             as_of=k.end)
    dok = await _sisa_dokumen_antar_pt(k.entity_id)
    s_ar, s_ap = gl_ar - dok["piutang"], gl_ap - dok["utang"]
    value = {"gl_receivable": from_cents(gl_ar), "doc_receivable": from_cents(dok["piutang"]),
             "gl_payable": from_cents(gl_ap), "doc_payable": from_cents(dok["utang"])}
    detail = (f"Piutang: buku {rupiah(from_cents(gl_ar))} · dokumen {rupiah(from_cents(dok['piutang']))} · selisih "
              f"{rupiah(from_cents(s_ar))} — Utang: buku {rupiah(from_cents(gl_ap))} · dokumen "
              f"{rupiah(from_cents(dok['utang']))} · selisih {rupiah(from_cents(s_ap))}. Buku per {_tgl(k.end)}, "
              "dokumen keadaan hari ini.")
    return _hasil("ok" if abs(s_ar) <= tol and abs(s_ap) <= tol else "warning", value, detail)


@butir("buka_periode_aktif", "Tidak ada izin Buka Periode yang masih berlaku", {"view": "period-unlock", "preset": None})
async def _buka_periode_aktif(k: Konteks) -> Dict[str, Any]:
    from services import period_unlock_service as pus
    aktif = await pus.active_unlocks([k.entity_id])
    if not aktif:
        return _hasil("ok", 0, "Tidak ada izin Buka Periode yang masih berlaku.")
    rinci = ", ".join(r.get("period_label") or r.get("period_key") or "" for r in aktif)
    return _hasil("warning", len(aktif), f"{len(aktif)} izin Buka Periode masih berlaku ({rinci}).")


@butir("penyusutan", "Penyusutan aset periode ini sudah dijalankan", {"view": "fixed-assets", "preset": None},
       hanya_bulanan=True)
async def _penyusutan(k: Konteks) -> Dict[str, Any]:
    from services import depreciation_methods as dm
    period = k.period_key[:7]
    belum = 0
    async for a in db.fin_fixed_assets.find({"entity_id": k.entity_id, "status": "active"}, {"_id": 0}):
        if dm.asset_start(a) > period:   # G3-E2 — bulan mulai dipotret aset (aturan bulan pertama per PT)
            continue   # belum mulai disusutkan
        sisa = (max(round(float(a.get("acquisition_cost") or 0) - float(a.get("salvage_value") or 0), 2), 0.0)
                - float(a.get("accumulated_depreciation") or 0))
        if sisa <= cs.EPS or int(a.get("depreciated_months") or 0) >= int(a.get("useful_life_months") or 0):
            continue   # sudah habis disusutkan
        if not await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": period}, {"_id": 1}):
            belum += 1
    if not belum:
        return _hasil("ok", 0, "Semua aset aktif sudah disusutkan untuk periode ini (atau tidak ada yang perlu).")
    return _hasil("warning", belum, f"{belum} aset belum disusutkan untuk {cs._period_label('month', period)}.")


@butir("gaji", "Penggajian periode ini sudah diposting", {"view": "hr-payroll-runs", "preset": None},
       hanya_bulanan=True)
async def _gaji(k: Konteks) -> Dict[str, Any]:
    from services import hr_payroll_service as hps
    runs = [r async for r in db.hr_payroll_runs.find(
        {"entity_id": k.entity_id, "period": k.period_key[:7], "status": {"$nin": list(hps.DEAD_STATUSES)}},
        {"_id": 0, "number": 1, "status": 1})]
    if not runs:
        return _hasil("ok", 0, "Tidak ada penggajian periode ini")
    belum = [r for r in runs if r.get("status") not in ("posted", "paying", "paid")]
    if not belum:
        return _hasil("ok", len(runs), "Penggajian periode ini sudah diposting.")
    rinci = ", ".join(f"{r.get('number') or '—'} ({hps.RUN_STATUS_LABEL.get(r.get('status'), r.get('status'))})"
                      for r in belum)
    return _hasil("warning", len(belum), f"Penggajian belum diposting: {rinci}.")


# ── Penyusun ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _jalankan(fn: Fungsi, k: Konteks) -> Dict[str, Any]:
    try:
        return await asyncio.wait_for(fn(k), timeout=BATAS_DETIK)
    except asyncio.TimeoutError:
        return _hasil("unknown", None, f"Tidak terbaca: hitungan melewati batas waktu {int(BATAS_DETIK)} detik.")
    except Exception as exc:  # noqa: BLE001 — satu butir gagal tidak menggagalkan butir lain
        return _hasil("unknown", None, f"Tidak terbaca: {exc}")


async def build(period_type: str, period_key: str, entity_id: str) -> Dict[str, Any]:
    start, end = await cs.period_bounds(period_type, period_key, entity_id)
    k = Konteks(entity_id=entity_id, period_type=period_type, period_key=period_key, start=start, end=end,
                today=cs._today_wib())
    items: List[Dict[str, Any]] = []
    for key, label, link, hanya_bulanan, fn in CHECKS:
        if hanya_bulanan and period_type != "month":
            continue
        items.append({"key": key, "label": label, **await _jalankan(fn, k), "link": link})
    return {"period_type": period_type, "period_key": period_key,
            "period_label": cs._period_label(period_type, period_key), "start_date": start, "end_date": end,
            "entity_id": entity_id, "can_close": not any(it["status"] == "blocking" for it in items),
            "items": items}
