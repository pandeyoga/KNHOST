"""Bersihkan SEMUA transaksi penjualan + pelanggan lama (keputusan pemilik 17 Des 2026, data latihan sales).

RUNBOOK PRODUKSI (VPS, kontainer `kn-backend`, kode `main` 5cf0cdd4)
----------------------------------------------------------------------
0. Cadangkan dulu (backup.sh) — skrip ini MENGHAPUS data.
1. Salin berkas:
     docker exec kn-backend mkdir -p /app/backend/scripts/latih_sales
     docker cp bersihkan_penjualan.py kn-backend:/app/backend/scripts/latih_sales/
     (folder butuh `__init__.py`; bila belum ada: docker exec kn-backend touch /app/backend/scripts/latih_sales/__init__.py)
2. Cek (baca saja, tidak mengubah apa pun):
     docker exec -w /app/backend kn-backend python scripts/latih_sales/bersihkan_penjualan.py
3. Terapkan:
     docker exec -w /app/backend kn-backend python scripts/latih_sales/bersihkan_penjualan.py --terapkan
4. Cek ulang (harus "tidak ada yang perlu diubah"):
     docker exec -w /app/backend kn-backend python scripts/latih_sales/bersihkan_penjualan.py
   Jalankan SEBELUM skrip skenario latihan sales. Bila skenario sudah terlanjur dibuat, pakai
   `--lindungi-sejak <ISO waktu mulai skenario>`: pelanggan yang dibuat sejak waktu itu (dan semua dokumennya)
   tidak disentuh.

Hitungan pada salinan `kn_salin_prod` (backup 17 Des 09.48 WIB) — mode cek "TOTAL perubahan: 2791":
  pelanggan 14 · pesanan 37 · pesanan khusus 20 · surat jalan 28 · pengiriman 1 · tugas gudang 36 · verifikasi RFID 4 ·
  kwitansi 15 · mutasi kas 14 · titipan 1 · setoran 1 · rencana bayar 20 · kode bayar 20 · denda 3 · selisih bayar 4 ·
  retur 2 · inspeksi (QC pesanan + retur) 2 · nota kredit 1 · store credit 1 · notifikasi 1347 · mutasi bank 3 ·
  jurnal 75 (shipment_revenue 27, shipment_cogs 28, cash_transaction 14, cash_transaction_void 1, cash_holding 1,
  payment_variance_writeoff 2, sales_return 1, incentive_accrual 1) · mutasi stok 178 · roll dipulihkan 112 +
  2 potongan sampel digabung ke induk + 1 reservasi panjang dilepas · 40 roll jejak QC pesanan dicabut ·
  1 lot karantina retur kosong · 17 segmen saldo dihitung ulang. Sesudahnya: debit = kredit (selisih 0,00),
  roll available 46438 → 46549, pesanan 0, pelanggan 0; cek ulang = "tidak ada yang perlu diubah".
  Angka produksi bisa lebih besar bila ada transaksi sesudah 09.48 — baca hasil mode cek sebelum menerapkan.

Yang DIHAPUS: pesanan penjualan (reguler/sampel/backorder), pesanan khusus, surat jalan & pengiriman, tugas gudang
pesanan, sesi verifikasi RFID pesanan, tagihan/rencana bayar/kode bayar, kwitansi + mutasi kas + titipan + setoran +
mutasi bank yang menunjuknya, denda, selisih bayar, retur + inspeksi retur + nota kredit + store credit, jurnal yang
lahir dari semua itu (+ akrual insentif), fakta penjualan/penagihan/insentif/piutang harian, notifikasi/tugas/insight
yang menunjuk dokumen terhapus, pelanggan + riwayat pemegang + profil/permintaan kredit + saldo + klaim/kasus +
kunjungan sales + harga khusus + permintaan harga + permintaan desain pelanggan.
Roll yang tersentuh penjualan kembali `available` di gudangnya dengan nilai (unit_cost) seperti sebelum dijual;
potongan (child) pesanan digabung kembali ke roll induk; saldo `inventory_balances` + agregat lot dihitung ulang
memakai `roll_service.rebuild_balance` (jalur kode yang sama dengan aplikasi).
TETAP: produk, roll/stok, gudang, akun & pemetaan, pengaturan, pengguna & izin, pembelian, makloon, antar-PT,
kas kecil & kas non-penjualan, penggajian, audit log, nomor urut.

RQC (retur QC dua tahap, `flow="qc2"`; perbaikan review akhir I3) — ikut dihapus bersama returnya: nilai dalam perjalanan
(`return_transit_values`, buku pembantu akun 1-1320), kiriman ke Rancamalang yang semua rollnya milik retur terhapus
(`return_manifests`), nasib barang (`return_roll_fates`), temuan QC pelanggan (`customer_return_findings`), draf klaim
pemasok (`return_supplier_claims`), penurunan nilai grade (`return_grade_impairments`), beserta jurnalnya (pendaratan /
penghapusan transit + pembaliknya, biaya kiriman, koreksi panjang QC, penurunan nilai, hapus-buku, ongkir retur lama).
Roll anak karantina retur (pelanggan memotong sendiri) DIHAPUS — induknya kembali utuh dari jalur pesanan; dulu anak ikut
"dipulihkan" sebagai stok bernilai padahal jurnal nilainya dihapus. PERIKSA MANUAL (mode terapkan DITOLAK sampai
dibereskan): retur beli yang lahir dari retur jual, potongan cutloss retur, kiriman yang mencampur roll retur terhapus
dan retur yang tetap, roll retur yang sudah dipesan/dijual lagi ke pesanan yang TIDAK dihapus.
Sesudah `--terapkan` skrip membandingkan selisih per PT (nilai roll − saldo persediaan; Σ nilai dalam perjalanan −
saldo 1-1320) sebelum dan sesudah: pembersihan tidak boleh menggeser keduanya (keluar kode 1 bila bergeser).

Mode bawaan = CEK. Perubahan hanya dengan `--terapkan`. Idempoten.
"""
import argparse
import asyncio
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Set, Tuple

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from db import db  # noqa: E402

CATATAN = "Pembersihan data latihan sales 17 Des 2026 — penjualan dihapus, roll kembali ke stok"

# Mutasi stok yang BUKAN penjualan — tidak pernah dihapus walau menunjuk dokumen yang sama.
MUTASI_TETAP = {"initial_stock", "inbound_receiving", "qc_accept", "transfer_in", "transfer_out",
                "ownership_transfer_in", "ownership_transfer_out", "subcon_issue", "subcon_consume",
                "subcon_receipt", "return_out", "return_out_reversal", "adjustment", "cycle_count"}
# Jurnal yang boleh dihapus (awalan source_type). Pembelian/makloon/gaji/saldo awal/antar-PT tidak termasuk.
JURNAL_BOLEH = ("shipment_", "sales_", "credit_note", "cash_transaction", "cash_holding", "cash_deposit",
                "payment_variance", "incentive", "penalty", "ar_", "store_credit", "sample_", "so_", "delivery",
                "customer_", "deposit", "roll_cut", "cut_waste",
                # RQC (I3) — jurnal turunan retur jual (hanya yang menunjuk dokumen terhapus yang menjadi calon):
                # pendaratan/penghapusan transit 1-1320 (+ `_reversal`), biaya kiriman ke Rancamalang, koreksi panjang
                # hasil QC, penurunan nilai grade, hapus-buku roll retur dibuang, ongkir retur alur lama.
                "return_transit", "return_manifest", "return_qc_qty_adjust", "return_grade_impairment",
                "inventory_writeoff", "return_logistics")
#: RQC (I3) — field roll yang ditulis langkah retur/nasib QC; dicabut saat roll dipulihkan ke keadaan sebelum dijual.
FIELD_RETUR_ROLL = ("return_id", "return_intake", "return_restore", "return_history", "returned_identity",
                    "returned_from_customer_ids", "released_at", "released_by", "return_fate_id", "writeoff_amount",
                    "writeoff_at", "writeoff_unit_cost", "writeoff_base_unit_cost", "grade_impairment_amount",
                    "regraded_from", "regraded_at")
#: status retur beli yang tidak lagi memegang barang/jurnal (retur beli lain dari retur jual = periksa manual)
PR_TUTUP = ("cancelled", "rejected", "void")
# Koleksi antrean/notifikasi yang dipindai token (id/nomor dokumen terhapus).
KOLEKSI_PINDAI = ("notifications", "ai_insights", "todo_tasks", "sys_wa_outbox", "document_deliveries",
                  "esign_requests", "ai_action_proposals", "finance_cases", "handheld_requests")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ids(docs: Iterable[Dict[str, Any]], key: str = "id") -> Set[str]:
    return {d[key] for d in docs if d.get(key)}


def _nums(docs: Iterable[Dict[str, Any]], *keys: str) -> Set[str]:
    out: Set[str] = set()
    for d in docs:
        for k in keys:
            v = d.get(k)
            if isinstance(v, str) and v:
                out.add(v)
    return out


def _ref_strings(doc: Any, prefix: str, key_hint: Tuple[str, ...]) -> Set[str]:
    """Semua string berawalan `prefix` di bawah kunci yang mengandung salah satu `key_hint` (rekursif)."""
    out: Set[str] = set()

    def walk(x: Any, k: str = "") -> None:
        if isinstance(x, dict):
            for kk, vv in x.items():
                walk(vv, kk)
        elif isinstance(x, list):
            for vv in x:
                walk(vv, k)
        elif isinstance(x, str) and x.startswith(prefix) and any(h in k.lower() for h in key_hint):
            out.add(x)
    walk(doc)
    return out


async def _find(coll: str, q: Dict[str, Any], proj: Dict[str, int] = None) -> List[Dict[str, Any]]:
    p = {"_id": 0}
    if proj:
        p.update(proj)
    return await db[coll].find(q, p).to_list(None)


class Rencana:
    """Kumpulan dokumen yang akan dihapus/diubah — dihitung sekali, dipakai mode cek maupun terapkan."""

    def __init__(self) -> None:
        self.hapus: Dict[str, Dict[str, Any]] = {}   # koleksi → filter
        self.hitung: Dict[str, int] = {}
        self.del_ids: Set[str] = set()
        self.del_nums: Set[str] = set()
        self.je_hapus: List[Dict[str, Any]] = []
        self.je_lewati: List[Dict[str, Any]] = []
        self.mutasi: List[Dict[str, Any]] = []
        self.roll_pulih: List[Dict[str, Any]] = []
        self.roll_anak: List[Dict[str, Any]] = []
        self.roll_resv: List[Dict[str, Any]] = []
        self.roll_hapus: List[Dict[str, Any]] = []   # RQC (I3) — roll anak karantina retur (dihapus, bukan dipulihkan)
        self.periksa: List[str] = []                 # RQC (I3) — keadaan yang tidak aman dibersihkan otomatis
        self.pindai: Dict[str, List[Any]] = {}
        self.bank_lines: List[str] = []

    async def tambah(self, coll: str, q: Dict[str, Any], id_key: str = "id",
                     num_keys: Tuple[str, ...] = ("number",)) -> List[Dict[str, Any]]:
        docs = await _find(coll, q)
        if coll in self.hapus:   # gabungkan filter
            self.hapus[coll] = {"$or": [self.hapus[coll], q]}
        else:
            self.hapus[coll] = q
        self.del_ids |= _ids(docs, id_key)
        self.del_nums |= _nums(docs, *num_keys)
        return docs


async def rqc(r: Rencana, ret_ids: Set[str], cust: Set[str]) -> None:
    """RQC (I3) — dokumen turunan retur jual pemeriksaan dua tahap (dan retur beli dari retur jual) untuk retur terhapus.
    Jurnalnya ikut lewat jalur calon jurnal (`source_id` = id dokumen, `<id>:<sufiks>`, atau id jurnal di dokumen)."""
    ret_in = {"$in": list(ret_ids)}
    c_in = {"$in": list(cust)}
    await r.tambah("return_transit_values", {"return_id": ret_in}, num_keys=())
    await r.tambah("return_roll_fates", {"return_id": ret_in}, num_keys=())
    await r.tambah("customer_return_findings", {"$or": [{"return_id": ret_in}, {"customer_id": c_in}]}, num_keys=())
    await r.tambah("return_supplier_claims", {"return_id": ret_in})
    await r.tambah("return_grade_impairments", {"return_id": ret_in}, num_keys=())
    kiriman = []
    for m in await _find("return_manifests", {}, {"id": 1, "number": 1, "rolls": 1, "origin": 1}):
        asal = {x.get("return_id") for x in m.get("rolls") or [] if x.get("return_id")}
        if asal and asal <= ret_ids:
            kiriman.append(m["id"])
        elif asal & ret_ids:
            r.periksa.append(f"kiriman retur {m.get('number') or m['id']} memuat roll retur yang dihapus DAN roll retur "
                             "yang tetap — keluarkan roll retur terhapus dari kiriman itu dulu")
        elif not asal and (m.get("origin") or {}).get("customer_id") in cust:
            kiriman.append(m["id"])   # draf kosong dari toko pelanggan terhapus
    await r.tambah("return_manifests", {"id": {"$in": kiriman}})
    for p in await _find("purchase_returns", {"origin_sales_return_id": ret_in, "status": {"$nin": list(PR_TUTUP)}},
                         {"id": 1, "number": 1, "status": 1, "origin_sales_return_id": 1}):
        r.periksa.append(f"retur beli {p.get('number') or p['id']} ({p.get('status')}) lahir dari retur jual "
                         f"{p.get('origin_sales_return_id')} — barang & jurnalnya milik pembelian; batalkan/bereskan dulu")
    for x in await _find("inventory_rolls", {"cutloss_piece.return_id": ret_in},
                         {"id": 1, "roll_no": 1, "cutloss_piece": 1}):
        r.periksa.append(f"potongan cutloss retur {x.get('roll_no') or x['id']} (retur "
                         f"{(x.get('cutloss_piece') or {}).get('return_id')}) — pemecahan roll tidak dibalik otomatis")


async def susun(lindungi_sejak: str) -> Rencana:
    r = Rencana()
    semua_cust = await _find("customers", {}, {"id": 1, "name": 1, "created_at": 1})
    lindungi = {c["id"] for c in semua_cust if lindungi_sejak and str(c.get("created_at") or "") >= lindungi_sejak}
    cust = {c["id"] for c in semua_cust} - lindungi
    r.lindungi = lindungi
    r.cust = cust
    r.cust_names = {(c.get("name") or "").strip().upper() for c in semua_cust if c["id"] in cust and c.get("name")}
    bukan_lindungi = {"customer_id": {"$nin": list(lindungi)}}
    c_in = {"$in": list(cust)}

    # ── dokumen inti penjualan ────────────────────────────────────────────────
    so = await r.tambah("sales_orders", bukan_lindungi)
    so_ids = _ids(so)
    so_in = {"$in": list(so_ids)}
    # Nomor pesanan khusus (SORD-…) juga dipakai di NAMA produk kustom yang tetap → bukan token pindai notifikasi.
    spo = await r.tambah("special_orders", bukan_lindungi, num_keys=())
    spo_in = {"$in": list(_ids(spo))}
    shp = await r.tambah("shipments", {"order_id": so_in}, num_keys=("shipment_no",))
    await r.tambah("logistics_deliveries", {"$or": [{"order_id": so_in}, {"customer_id": c_in}]})
    ret = await r.tambah("sales_returns", {"$or": [{"order_id": so_in}, {"customer_id": c_in}]})
    ret_ids = _ids(ret)
    ret_in = {"$in": list(ret_ids)}
    await rqc(r, ret_ids, cust)
    await r.tambah("wms_tasks", {"$or": [{"order_id": so_in}, {"source_id": ret_in}, {"return_id": ret_in}]},
                   num_keys=())
    await r.tambah("rfid_verify_sessions", {"order_id": so_in}, num_keys=())
    insp = await r.tambah("inspections", {"ref_doc_type": {"$in": ["sales_order", "sales_return"]},
                                          "ref_doc_id": {"$in": list(so_ids | ret_ids)}})
    # Roll yang di-QC 4-point untuk pesanan/retur: jejak QC itu ikut dicabut (grade kembali seperti sebelum dijual)
    # kecuali roll juga tercantum di dokumen inspeksi lain yang tetap (QC penerimaan PO).
    insp_ids, insp_nums = _ids(insp), _nums(insp, "number")
    insp_rolls = {ln.get("roll_id") for d in insp for ln in d.get("lines") or [] if ln.get("roll_id")}
    tetap_rolls = {ln.get("roll_id") for d in await _find("inspections", {"id": {"$nin": list(insp_ids)}}, {"lines": 1})
                   for ln in d.get("lines") or [] if ln.get("roll_id")}
    r.qc_rolls = [x for x in await _find("inventory_rolls", {"$or": [
        {"id": {"$in": list(insp_rolls)}}, {"inspected_4point_spk": {"$in": list(insp_nums)}},
        {"inspection.inspection_doc_id": {"$in": list(insp_ids)}}]},
        {"id": 1, "grade": 1, "grade_history": 1, "grade_source": 1, "inspection": 1, "inspected_4point_spk": 1,
         "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1}) if x["id"] not in tetap_rolls]
    r.insp_ids, r.insp_nums = insp_ids, insp_nums
    # Lot yang dibentuk oleh retur (karantina retur) — dihapus bila tak ada roll lagi di dalamnya.
    r.lot_retur = _ids(await _find("inventory_lots", {"source_ref.type": "sales_return", "source_ref.id": ret_in},
                                   {"id": 1}))
    cn = await r.tambah("credit_notes", {"$or": [{"customer_id": c_in}, {"return_id": ret_in}, {"order_id": so_in}]})
    await r.tambah("store_credit_ledger", {"customer_id": c_in}, num_keys=())
    await r.tambah("store_credit_redemptions", {"customer_id": c_in}, num_keys=())
    pp = await r.tambah("payment_plans", {"$or": [{"doc_id": so_in}, {"customer_id": c_in}]})
    await r.tambah("payment_codes", {"$or": [{"order_id": so_in}, {"plan_id": {"$in": list(_ids(pp))}}]},
                   num_keys=("code",))
    await r.tambah("penalties", {"$or": [{"customer_id": c_in}, {"doc_id": so_in}]})
    rcp = await r.tambah("ar_receipts", {"customer_id": c_in})
    rcp_ids = _ids(rcp)
    await r.tambah("ar_receipt_failures", {"$or": [{"customer_id": c_in}, {"receipt_id": {"$in": list(rcp_ids)}}]},
                   num_keys=())
    pvd = await r.tambah("payment_variance_decisions",
                         {"side": "ar", "$or": [{"customer_id": c_in}, {"receipt_id": {"$in": list(rcp_ids)}}]})
    hold = await r.tambah("cash_holdings", {"$or": [{"receipt_id": {"$in": list(rcp_ids)}}, {"customer_id": c_in}]})
    hold_ids = _ids(hold)
    dep_ids = []
    for d in await _find("cash_deposits", {"allocations.0": {"$exists": True}}):
        hs = {a.get("holding_id") for a in d.get("allocations") or []}
        if hs and hs <= hold_ids:
            dep_ids.append(d["id"])
    dep = await r.tambah("cash_deposits", {"id": {"$in": dep_ids}})
    await r.tambah("collection_followups", {"$or": [{"customer_id": c_in}, {"order_id": so_in}]}, num_keys=())
    await r.tambah("price_approvals", {"$or": [{"customer_id": c_in}, {"so_id": so_in}]}, num_keys=())
    await r.tambah("credit_overrides", {"$or": [{"customer_id": c_in}, {"order_id": so_in}]}, num_keys=())
    await r.tambah("credit_gate_rejections", {"customer_id": c_in}, num_keys=())
    await r.tambah("design_requests", {"$or": [{"customer_id": c_in}, {"so_id": so_in}, {"special_order_id": spo_in}]})
    await r.tambah("special_order_reconciliation", {"special_order_id": spo_in}, num_keys=())
    for coll in ("invoices", "tax_invoices"):
        await r.tambah(coll, {"$or": [{"customer_id": c_in}, {"order_id": so_in}, {"so_id": so_in},
                                      {"source_id": so_in}]})
    for coll in ("sales_incentives", "incentive_sheets"):
        await r.tambah(coll, {} if not lindungi else {"_tidak_ada_": True})

    # ── kas yang lahir dari kwitansi/titipan/setoran/retur ───────────────────
    hapus_docs = so + shp + ret + cn + rcp + pvd + hold + dep
    cash_ref_ids = set()
    for d in hapus_docs:
        cash_ref_ids |= _ref_strings(d, "cash_", ("cash", "txn"))
    induk = rcp_ids | hold_ids | set(dep_ids) | ret_ids | _ids(cn)
    await r.tambah("cash_transactions", {"$or": [{"id": {"$in": list(cash_ref_ids)}},
                                                 {"ref_id": {"$in": list(induk)}}]})

    # ── turunan pelanggan ─────────────────────────────────────────────────────
    for coll in ("customer_owner_history", "customer_balances", "customer_credit_profiles",
                 "customer_prices", "customer_claim_requests", "customer_dormancy_cases", "customer_feedbacks",
                 "hr_visits", "visit_plans", "crm_interactions", "payment_reports"):
        await r.tambah(coll, {"customer_id": c_in}, num_keys=("number",))
    await r.tambah("credit_profile_requests", {"customer_id": c_in})
    await r.tambah("data_hygiene_log", {"collection": "customers", "doc_id": c_in}, num_keys=())
    await r.tambah("customers", {"id": c_in}, num_keys=("code",))

    # ── jejak dokumen generik (penanda giliran, matriks persetujuan, amandemen, dokumen cetak) ──
    del_list = list(r.del_ids)
    await r.tambah("turn_marks", {"doc_id": {"$in": del_list}}, id_key="doc_id_x", num_keys=())
    await r.tambah("doc_events", {"doc_id": {"$in": del_list}}, num_keys=())   # G2-B
    await r.tambah("approval_matrix_log", {"doc_id": {"$in": del_list}}, num_keys=())
    await r.tambah("doc_amendments", {"doc_id": {"$in": del_list}})
    await r.tambah("generated_documents", {"source_id": {"$in": del_list}}, num_keys=())

    # ── fakta turunan (dibangun ulang sesudahnya) ─────────────────────────────
    await r.tambah("fact_sales_lines", {"so_id": so_in}, id_key="_x", num_keys=())
    await r.tambah("fact_shipment_sales", {"$or": [{"so_id": so_in}, {"customer_id": c_in}]}, id_key="_x", num_keys=())
    await r.tambah("fact_collections", {"$or": [{"so_id": so_in}, {"customer_id": c_in}]}, id_key="_x", num_keys=())
    await r.tambah("fact_ar_daily", {"customer_id": c_in}, id_key="_x", num_keys=())

    # ── jurnal ────────────────────────────────────────────────────────────────
    je_ref = set()
    semua_hapus = []
    for coll, q in r.hapus.items():
        if coll.startswith("fact_"):
            continue
        semua_hapus += await _find(coll, q)
    for d in semua_hapus:
        je_ref |= _ref_strings(d, "je_", ("je", "journal", "entry"))
    ids_now = r.del_ids
    cand = await _find("journal_entries", {"$or": [
        {"id": {"$in": list(je_ref)}},
        {"source_id": {"$in": list(ids_now)}},
        {"source_type": {"$regex": "^incentive"}} if not lindungi else {"_tidak_ada_": True},
        {"ref.order_id": so_in}, {"ref.receipt_id": {"$in": list(rcp_ids)}},
    ]}, {"id": 1, "number": 1, "source_type": 1, "source_id": 1, "total_debit": 1, "total_credit": 1, "ref": 1})
    # source_id berbentuk "<id>:<sufiks>"
    for j in await _find("journal_entries", {"source_id": {"$regex": ":"}},
                         {"id": 1, "number": 1, "source_type": 1, "source_id": 1, "total_debit": 1,
                          "total_credit": 1, "ref": 1}):
        if str(j.get("source_id")).split(":")[0] in ids_now:
            cand.append(j)
    # jurnal pembalik yang menunjuk jurnal terhapus
    seen = {}
    for j in cand:
        seen[j["id"]] = j
    while True:
        extra = await _find("journal_entries", {"id": {"$nin": list(seen)}, "$or": [
            {"ref.reverses_entry_id": {"$in": list(seen)}}, {"reversal_of": {"$in": list(seen)}},
            {"reverses": {"$in": list(seen)}}]},
            {"id": 1, "number": 1, "source_type": 1, "source_id": 1, "total_debit": 1, "total_credit": 1, "ref": 1})
        if not extra:
            break
        for j in extra:
            seen[j["id"]] = j
    for j in seen.values():
        st = str(j.get("source_type") or "")
        (r.je_hapus if st.startswith(JURNAL_BOLEH) else r.je_lewati).append(j)
    r.del_ids |= {j["id"] for j in r.je_hapus}
    r.del_nums |= {j["number"] for j in r.je_hapus if j.get("number")}

    # ── mutasi bank yang menunjuk kas/kwitansi terhapus atau dari pelanggan terhapus ──
    cash_del = _ids(await _find("cash_transactions", r.hapus["cash_transactions"], {"id": 1}))
    for b in await _find("bank_statement_lines", {}):
        refs = {b.get("matched_txn_id")} | set(b.get("matched_txn_ids") or []) | \
               {a.get("txn_id") for a in b.get("allocations") or []}
        teks = f"{b.get('description') or ''} {b.get('counterparty') or ''}".upper()
        if refs & (cash_del | rcp_ids) or (str(b.get("direction") or "in") in ("in", "credit", "cr")
                                           and any(n and n in teks for n in r.cust_names)):
            r.bank_lines.append(b["id"])

    # ── persediaan ────────────────────────────────────────────────────────────
    rolls = await _find("inventory_rolls", {"$or": [
        {"reserved_ref.type": "sales_order", "reserved_ref.id": so_in},
        {"return_id": ret_in}, {"origin_type": "return", "origin_ref": ret_in}]})
    cut_moves = await _find("inventory_movements", {"movement_type": {"$in": ["sample_cut", "roll_cut"]},
                                                    "roll_id": {"$in": [x["id"] for x in rolls]}},
                            {"roll_id": 1})
    anak_ids = {m["roll_id"] for m in cut_moves}
    for x in rolls:
        intake = x.get("return_intake") or {}
        if intake.get("mode") == "child" and intake.get("return_id") in ret_ids:
            r.roll_hapus.append(x)   # RQC (I3) — anak karantina retur: induknya kembali utuh lewat jalur pesanan
        elif x["id"] in anak_ids and x.get("parent_roll_id"):
            r.roll_anak.append(x)
        else:
            r.roll_pulih.append(x)
    for x in r.roll_pulih + r.roll_hapus:   # RQC (I3) — roll retur yang sudah dipesan/dijual lagi ke pesanan yang tetap
        ref = x.get("reserved_ref") or x.get("committed_to") or {}
        if isinstance(ref, dict) and ref.get("type") == "sales_order" and ref.get("id") not in so_ids:
            r.periksa.append(f"roll {x.get('roll_no') or x['id']} sudah dipesan pesanan {ref.get('id')} yang TIDAK "
                             "dihapus — lepaskan dulu")
    r.roll_resv = await _find("inventory_rolls", {"length_reservations.ref.id": so_in},
                              {"id": 1, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1,
                               "length_reservations": 1})
    toks_mov = list(so_ids | r.del_nums | _ids(shp) | _nums(shp, "shipment_no") | ret_ids | _nums(so, "number"))
    r.mutasi = await _find("inventory_movements", {
        "movement_type": {"$nin": list(MUTASI_TETAP)},
        "$or": [{"source_document": {"$in": toks_mov}}, {"reference_id": so_in}, {"ref_id": {"$in": list(so_ids | ret_ids)}},
                {"roll_id": {"$in": [x["id"] for x in r.roll_anak + r.roll_hapus]}}]},
        {"id": 1, "movement_type": 1, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1})
    # mutasi child (termasuk yang tipe-nya tetap) ikut hilang bersama roll child
    r.mutasi_anak_tetap = await _find("inventory_movements", {
        "roll_id": {"$in": [x["id"] for x in r.roll_anak + r.roll_hapus]}, "movement_type": {"$in": list(MUTASI_TETAP)}},
        {"id": 1})

    # ── antrean/notifikasi yang menunjuk dokumen terhapus ────────────────────
    toks = sorted({t for t in (r.del_ids | r.del_nums | cust) if t and len(t) >= 6}, key=len, reverse=True)
    pola = [re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in toks[i:i + 400]) + r")(?![A-Za-z0-9_])")
            for i in range(0, len(toks), 400)] if toks else []
    for coll in KOLEKSI_PINDAI:
        hits = []
        async for d in db[coll].find({}):
            s = json.dumps(d, default=str, ensure_ascii=False)
            if any(p.search(s) for p in pola):
                hits.append(d["_id"])
        r.pindai[coll] = hits
    # Rantai eskalasi notifikasi tetap utuh: induk & eskalasinya dihapus bersama (SCH-5).
    notif = await _find("notifications", {"$or": [{"type": "escalation"}, {"escalation_level": {"$gt": 0}}]},
                        {"_id": 1, "id": 1, "escalated_from": 1})
    by_nid = {n.get("id"): n for n in notif if n.get("id")}
    hapus_oid = set(r.pindai.get("notifications") or [])
    oid_to_nid = {n["_id"]: n.get("id") for n in notif}
    while True:
        nids = {oid_to_nid.get(o) for o in hapus_oid if o in oid_to_nid}
        tambah = set()
        for n in notif:
            if n["_id"] in hapus_oid:
                par = by_nid.get(n.get("escalated_from") or "")
                if par and par["_id"] not in hapus_oid:
                    tambah.add(par["_id"])
            elif (n.get("escalated_from") or "") in nids:
                tambah.add(n["_id"])
        if not tambah:
            break
        hapus_oid |= tambah
    r.pindai["notifications"] = list(hapus_oid)
    return r


async def hitung(r: Rencana) -> int:
    total = 0
    print(f"DB = {os.environ.get('DB_NAME')}  ·  pelanggan dilindungi: {len(r.lindungi)}  ·  pelanggan dihapus: {len(r.cust)}")
    print("\n== Dokumen yang dihapus per koleksi ==")
    for coll, q in sorted(r.hapus.items()):
        n = await db[coll].count_documents(q)
        r.hitung[coll] = n
        total += n
        if n:
            print(f"  {coll:32s} {n:6d}")
    for coll, ids in r.pindai.items():
        total += len(ids)
        if ids:
            print(f"  {coll:32s} {len(ids):6d}  (menunjuk dokumen terhapus)")
    if r.bank_lines:
        total += len(r.bank_lines)
        print(f"  {'bank_statement_lines':32s} {len(r.bank_lines):6d}  (mutasi bank dari pelanggan/kwitansi terhapus)")
    print("\n== Jurnal yang dihapus (per source_type: jumlah · debit) ==")
    agg: Dict[str, List[float]] = defaultdict(lambda: [0, 0.0])
    for j in r.je_hapus:
        a = agg[j.get("source_type") or "?"]
        a[0] += 1
        a[1] += float(j.get("total_debit") or 0)
    for k, (n, d) in sorted(agg.items()):
        print(f"  {k:32s} {n:4d}  {d:,.2f}")
    total += len(r.je_hapus)
    if r.je_lewati:
        print("  !! DILEWATI (tipe jurnal bukan penjualan, menunjuk dokumen terhapus — periksa manual):")
        for j in r.je_lewati:
            print(f"     {j.get('number')} {j.get('source_type')} {j.get('source_id')}")
    print("\n== Persediaan ==")
    print(f"  roll dikembalikan ke stok      {len(r.roll_pulih):6d}  status asal: "
          f"{dict(Counter(x.get('status') for x in r.roll_pulih))}")
    print(f"  potongan digabung ke induk     {len(r.roll_anak):6d}  "
          f"{[(x.get('roll_no'), x.get('parent_roll_no'), x.get('length_initial')) for x in r.roll_anak]}")
    print(f"  roll dengan reservasi panjang  {len(r.roll_resv):6d}")
    print(f"  roll anak karantina retur      {len(r.roll_hapus):6d}  (dihapus; induk kembali utuh lewat pesanan)")
    print(f"  mutasi stok dihapus            {len(r.mutasi) + len(r.mutasi_anak_tetap):6d}  "
          f"{dict(Counter(m.get('movement_type') for m in r.mutasi))}")
    print(f"  roll jejak QC pesanan dicabut  {len(r.qc_rolls):6d}")
    print(f"  lot karantina retur            {len(r.lot_retur):6d}  (dihapus bila kosong sesudah roll dipulihkan)")
    total += len(r.roll_pulih) + len(r.roll_anak) + len(r.roll_resv) + len(r.mutasi) + len(r.qc_rolls) + len(r.lot_retur)
    total += len(r.roll_hapus)
    if r.periksa:
        print("\n!! PERIKSA MANUAL — mode terapkan DITOLAK sampai ini dibereskan:")
        for p in r.periksa:
            print(f"   - {p}")
    print(f"\nTOTAL perubahan: {total}")
    return total


async def pulihkan_roll(r: Rencana) -> Set[Tuple[str, str, str]]:
    seg: Set[Tuple[str, str, str]] = set()
    now = now_iso()
    hist = {"status": "available", "timestamp": now, "user": "Sistem", "note": CATATAN, "action": "latih_sales_reset"}
    unset_kirim = {k: "" for k in ("shipped_at", "delivered_at", "picked_at", "packed_at", "shipment_id",
                                   "shipment_no", "delivery_id", "dispatched_at", "committed_at", "reserved_at")}
    ret_fields = FIELD_RETUR_ROLL
    # 0) RQC (I3) — roll anak karantina retur dihapus (nilainya lahir dari jurnal retur yang ikut dihapus)
    for c in r.roll_hapus:
        await db.inventory_rolls.delete_one({"id": c["id"]})
        seg.add((c["product_id"], c["warehouse_id"], c.get("owner_entity_id") or ""))
    # 1) potongan pesanan → panjang kembali ke induk, child dihapus
    for c in r.roll_anak:
        take = round(float(c.get("length_initial") or 0), 2)
        par = await db.inventory_rolls.find_one({"id": c["parent_roll_id"]}, {"_id": 0})
        if par:
            st: Dict[str, Any] = {
                "length_initial": round(float(par.get("length_initial") or 0) + take, 2),
                "length_remaining": round(float(par.get("length_remaining") or 0) + take, 2),
                "updated_at": now}
            if c.get("weight_kg") and par.get("weight_kg") is not None:
                st["weight_kg"] = round(float(par["weight_kg"]) + float(c["weight_kg"]), 3)
            uns = {}
            if (par.get("remnant") or {}).get("prev_grade"):
                st["grade"] = par["remnant"]["prev_grade"]
                uns["remnant"] = ""
            upd: Dict[str, Any] = {"$set": st, "$push": {"status_history": {
                **hist, "status": par.get("status"), "note": f"{CATATAN} (potongan {c.get('roll_no')} digabung kembali)"}}}
            if uns:
                upd["$unset"] = uns
            await db.inventory_rolls.update_one({"id": par["id"]}, upd)
            from services.roll_service import apply_remnant_rule
            await apply_remnant_rule(par["id"], par["product_id"], par.get("owner_entity_id") or "")
            seg.add((par["product_id"], par["warehouse_id"], par.get("owner_entity_id") or ""))
            await db.inventory_rolls.delete_one({"id": c["id"]})
        else:   # induk hilang → potongan berdiri sendiri sebagai stok
            r.roll_pulih.append(c)
        seg.add((c["product_id"], c["warehouse_id"], c.get("owner_entity_id") or ""))
    # 2) roll penjualan/retur → available
    for x in r.roll_pulih:
        st = {"status": "available", "reserved_ref": None, "committed_to": None, "earmarked_for": None,
              "updated_at": now}
        uns = {k: "" for k in unset_kirim if k in x}
        rr = x.get("return_restore") if isinstance(x.get("return_restore"), dict) else None
        if rr:
            for k, v in rr.items():
                if k in ("status", "reserved_ref", "delivered_at", "shipped_at", "committed_to", "earmarked_for"):
                    continue
                if v is None:
                    if k in x:
                        uns[k] = ""
                else:
                    st[k] = v
        for k in ret_fields:
            if k in x:
                uns[k] = ""
        if x.get("origin_type") == "return" and not rr:
            st["origin_type"], st["origin_ref"] = None, None
        upd: Dict[str, Any] = {"$set": st, "$push": {"status_history": {**hist, "from": x.get("status")}}}
        if uns:
            upd["$unset"] = uns
        await db.inventory_rolls.update_one({"id": x["id"]}, upd)
        seg.add((st.get("product_id") or x["product_id"], st.get("warehouse_id") or x["warehouse_id"],
                 st.get("owner_entity_id") or x.get("owner_entity_id") or ""))
        seg.add((x["product_id"], x["warehouse_id"], x.get("owner_entity_id") or ""))
    # 3) reservasi panjang (belum dipotong) milik pesanan terhapus dilepas
    so_ids = {i for i in r.del_ids if i.startswith("so_")}
    for x in r.roll_resv:
        sisa = [e for e in x.get("length_reservations") or [] if ((e.get("ref") or {}).get("id")) not in so_ids]
        await db.inventory_rolls.update_one({"id": x["id"]}, {"$set": {
            "length_reservations": sisa, "length_reserved": round(sum(float(e.get("qty") or 0) for e in sisa), 2),
            "updated_at": now}})
        seg.add((x["product_id"], x["warehouse_id"], x.get("owner_entity_id") or ""))
    for m in r.mutasi:
        seg.add((m["product_id"], m["warehouse_id"], m.get("owner_entity_id") or ""))
    # 4) jejak QC 4-point pesanan/retur dicabut (dokumen inspeksinya ikut dihapus) — grade kembali ke sebelum QC
    for q in r.qc_rolls:
        x = await db.inventory_rolls.find_one({"id": q["id"]}, {"_id": 0, "grade": 1, "grade_history": 1,
                                                                "grade_source": 1, "inspection": 1,
                                                                "inspected_4point_spk": 1})
        if not x:
            continue
        gh = x.get("grade_history") or []
        buang = [h for h in gh if str(h.get("source") or "") == "qc_inspection"]
        st = {"grade_history": [h for h in gh if h not in buang], "updated_at": now}
        if buang and buang[0].get("grade_before") and buang[0].get("grade_before") != x.get("grade"):
            st["grade"] = buang[0]["grade_before"]
        uns = {}
        if x.get("grade_source") == "qc_inspection":
            uns.update({"grade_source": "", "grade_updated_at": ""})
        ins = x.get("inspection") or {}
        if (x.get("inspected_4point_spk") in r.insp_nums or ins.get("inspection_doc_id") in r.insp_ids
                or ins.get("inspection_doc_number") in r.insp_nums or ins.get("inspection_number") in r.insp_nums):
            uns.update({k: "" for k in ("inspection", "inspected_4point", "inspected_4point_at", "inspected_4point_by",
                                        "inspected_4point_spk")})
        upd: Dict[str, Any] = {"$set": st}
        if uns:
            upd["$unset"] = uns
        await db.inventory_rolls.update_one({"id": q["id"]}, upd)
        seg.add((q["product_id"], q["warehouse_id"], q.get("owner_entity_id") or ""))
    return seg


async def terapkan(r: Rencana) -> None:
    seg = await pulihkan_roll(r)
    ids_mut = [m["id"] for m in r.mutasi] + [m["id"] for m in r.mutasi_anak_tetap]
    if ids_mut:
        res = await db.inventory_movements.delete_many({"id": {"$in": ids_mut}})
        print(f"  inventory_movements dihapus: {res.deleted_count}")
    if r.je_hapus:
        res = await db.journal_entries.delete_many({"id": {"$in": [j["id"] for j in r.je_hapus]}})
        print(f"  journal_entries dihapus: {res.deleted_count}")
    if r.bank_lines:
        res = await db.bank_statement_lines.delete_many({"id": {"$in": r.bank_lines}})
        print(f"  bank_statement_lines dihapus: {res.deleted_count}")
    for coll, ids in r.pindai.items():
        if ids:
            res = await db[coll].delete_many({"_id": {"$in": ids}})
            print(f"  {coll} dihapus: {res.deleted_count}")
    # pelanggan & dokumen terakhir (filter memakai id pelanggan/pesanan yang sudah dihitung)
    for coll, q in r.hapus.items():
        res = await db[coll].delete_many(q)
        if res.deleted_count:
            print(f"  {coll} dihapus: {res.deleted_count}")
    # saldo persediaan + agregat lot — jalur kode aplikasi
    from services.roll_service import rebuild_balance
    for p, w, o in sorted(seg):
        await rebuild_balance(p, w, o)
    print(f"  inventory_balances dihitung ulang: {len(seg)} segmen")
    kosong = [lid for lid in r.lot_retur if not await db.inventory_rolls.count_documents({"lot_id": lid})]
    if kosong:
        res = await db.inventory_lots.delete_many({"id": {"$in": kosong}})
        print(f"  inventory_lots (lot karantina retur kosong) dihapus: {res.deleted_count}")
    # fakta analitik & insentif dibangun ulang dari dokumen yang tersisa
    try:
        from services import analytics_facts
        print(f"  fakta penjualan: {await analytics_facts.rebuild_facts()}")
    except Exception as exc:  # noqa: BLE001
        print(f"  !! rebuild fakta penjualan gagal: {exc}")
    try:
        from services import incentive_facts
        print(f"  fakta insentif: {await incentive_facts.rebuild()}")
    except Exception as exc:  # noqa: BLE001
        print(f"  !! rebuild fakta insentif gagal: {exc}")


async def ringkasan_akhir() -> None:
    agg = await db.journal_entries.aggregate([
        {"$match": {"status": "posted"}}, {"$unwind": "$lines"},
        {"$group": {"_id": None, "d": {"$sum": "$lines.debit"}, "c": {"$sum": "$lines.credit"}}}]).to_list(1)
    d = round((agg[0]["d"] if agg else 0), 2)
    c = round((agg[0]["c"] if agg else 0), 2)
    tak = 0
    async for j in db.journal_entries.find({"status": "posted"}, {"_id": 0, "lines": 1}):
        if abs(sum(float(x.get("debit") or 0) - float(x.get("credit") or 0) for x in j.get("lines") or [])) > 0.01:
            tak += 1
    print(f"\nBuku besar: debit {d:,.2f} · kredit {c:,.2f} · selisih {d - c:,.2f} · jurnal tak seimbang {tak}")
    st = await db.inventory_rolls.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}]).to_list(None)
    print("Status roll: " + ", ".join(f"{x['_id']}={x['n']}" for x in sorted(st, key=lambda y: str(y['_id']))))
    print(f"Pesanan: {await db.sales_orders.count_documents({})} · pelanggan: {await db.customers.count_documents({})}")


def _transit_sen(t: Dict[str, Any]) -> int:
    """Sisa nilai baris `return_transit_values` di akun 1-1320 (sen; rumus INV-RQC-02 `_transit_di_akun_sen`)."""
    from core_utils import to_cents
    st_, nilai = t.get("status"), to_cents(float(t.get("amount") or 0))
    if st_ == "open" or (st_ == "landed" and (t.get("value_state") != "done" or t.get("gl_status") != "posted")) \
            or (st_ == "lost" and t.get("loss_gl_status") != "posted"):
        return nilai
    if st_ == "reversed" and t.get("reversal_gl_status") not in ("posted", "not_required"):
        asal = t.get("reversed_from")
        if (asal == "landed" and t.get("gl_status") == "posted") or (asal == "lost" and t.get("loss_gl_status") == "posted"):
            return -nilai
    return 0


async def cek_akun() -> Dict[str, Tuple[int, int]]:
    """RQC (I3) — per PT dalam sen: (nilai roll − saldo akun persediaan, Σ nilai dalam perjalanan − saldo 1-1320).
    Pembersihan menghapus dokumen DAN jurnalnya berpasangan, jadi kedua selisih tidak boleh bergeser. Gagal dihitung →
    {} + pesan (pembanding sesudah terapkan dilewati)."""
    try:
        return await _cek_akun()
    except Exception as exc:  # noqa: BLE001 — cek tambahan; pembersihan tidak bergantung padanya
        print(f"  !! selisih akun tidak bisa dihitung: {exc.__class__.__name__}: {exc}")
        return {}


async def _cek_akun() -> Dict[str, Tuple[int, int]]:
    from core_utils import to_cents
    from services import gl_service, report_basis
    out: Dict[str, List[int]] = {}
    for row in (await gl_service.inventory_reconciliation())["rows"]:
        out[row["entity_id"]] = [to_cents(row["difference"]), 0]
    transit: Dict[str, int] = defaultdict(int)
    async for t in db.return_transit_values.find({}, {"_id": 0}):
        transit[t.get("entity_id") or ""] += _transit_sen(t)
    for eid in set(out) | set(transit):
        gl = await report_basis.saldo_akun_sen("retur.persediaan_perjalanan", [eid] if eid else None, None)
        out.setdefault(eid, [0, 0])[1] = transit.get(eid, 0) - gl
    return {k: (v[0], v[1]) for k, v in out.items()}


def cetak_akun(judul: str, akun: Dict[str, Tuple[int, int]]) -> None:
    print(f"\n{judul} (selisih per PT: nilai roll − saldo persediaan · Σ dalam perjalanan − saldo 1-1320)")
    for eid, (inv, tr) in sorted(akun.items()):
        print(f"  {eid or '(tanpa PT)':20s} {inv / 100:>18,.2f} · {tr / 100:>14,.2f}")


async def main(argv: List[str] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--terapkan", action="store_true", help="benar-benar menghapus/mengubah (bawaan: cek saja)")
    ap.add_argument("--lindungi-sejak", default="", help="ISO waktu: pelanggan dibuat sejak ini TIDAK disentuh")
    a = ap.parse_args(argv)
    r = await susun(a.lindungi_sejak)
    total = await hitung(r)
    akun0 = await cek_akun()
    cetak_akun("== Selisih akun sekarang ==", akun0)
    if not a.terapkan:
        print("\nMode CEK — tidak ada yang diubah. Jalankan dengan --terapkan untuk menerapkan."
              if total else "\nMode CEK — tidak ada yang perlu diubah.")
        await ringkasan_akhir()
        return 0
    if r.periksa:
        print("\nDITOLAK — ada keadaan PERIKSA MANUAL (lihat di atas). Tidak ada yang diubah.")
        return 2
    if not total:
        print("\nTidak ada yang perlu diubah.")
        await ringkasan_akhir()
        return 0
    print("\n== MENERAPKAN ==")
    await terapkan(r)
    await ringkasan_akhir()
    akun1 = await cek_akun()
    cetak_akun("== Selisih akun sesudah ==", akun1)
    if not akun0 or not akun1:
        print("\n!! Pembanding selisih akun dilewati (tidak bisa dihitung) — jalankan verify_data_integrity.")
        return 0
    geser = {e: (akun0.get(e, (0, 0)), v) for e, v in akun1.items() if v != akun0.get(e, (0, 0))}
    if geser:
        print("\n!! PERHATIAN — selisih akun BERGESER oleh pembersihan (periksa jurnal yang dilewati di atas):")
        for e, (a0, a1) in sorted(geser.items()):
            print(f"   {e}: persediaan {a0[0] / 100:,.2f} → {a1[0] / 100:,.2f} · "
                  f"dalam perjalanan {a0[1] / 100:,.2f} → {a1[1] / 100:,.2f}")
        return 1
    print("\nSelisih akun per PT tidak bergeser (persediaan & dalam perjalanan konsisten).")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
