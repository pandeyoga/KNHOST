"""PK-18 (GL-02, GL-12, IV-04) — registri jenis dokumen yang menjurnal: SATU tempat panel Posting Gagal membaca
koleksi, saringan "jurnal gagal", nomor, nominal, dan jalur ulang tiap jenis (`02_STANDAR.md` §1 P3).

`KINDS[kind]`:
  label            judul tab panel
  collection       koleksi dokumen sumber (dikenal `scripts/verify_contract.py`)
  failed_query     saringan dokumen yang jurnalnya gagal
  entity_field     field PT dokumen (cakupan pengguna)
  number_field     field nomor dokumen; amount_field = field nominal (str, atau tuple: yang pertama terisi)
  status_field     field status jurnal (`gl_status` dan kerabatnya); error_field = pesan galat terakhir
  failed_at_field  urutan panel (terbaru dulu)
  doc_type         jenis dokumen di `doc_refs_service.DOC_TYPES` (tautan ke dokumennya, `02` L8)
  posters          nama fungsi `gl_service` yang dicakup jenis ini (dibaca penjaga `verify_posting_coverage`)
  retry            `async retry(doc, actor) -> None` — menerbitkan jurnal yang kurang TEPAT SEKALI: semua fungsi
                   `post_*` yang dipanggil memeriksa `_already_posted`, jadi ulang tidak menggandakan jurnal. Gagal lagi →
                   melempar (router: 409 "Posting masih gagal: …", penanda galat diperbarui `post_durable`)
  per_step         (opsional) satu baris panel per unsur larik yang gagal; id baris = `<id dokumen>:<seq>`. Lariknya
                   `items_field` (bawaan `steps`), nominal unsur `item_amount` (bawaan `makloon_step_panel_amount`), sebutan
                   unsur di nomor baris `item_label` (bawaan "langkah") — PK-28 memakai `grir_clearings[]`
  terhenti         (opsional, G7-T) saringan dokumen yang prosesnya berhenti di status ANTARA (`posting`, `voiding`, …).
                   Tanpa isian: `failed_query` dengan "failed" diganti "pending". Hanya yang lebih tua dari
                   `niat.BASI_MENIT` yang tampil (`terhenti()`); `retry` jenis itu harus bisa melanjutkannya
  link             (opsional) tujuan tautan tetap bila jenis dokumennya tidak ada di `DOC_TYPES`; `link_id_field`
                   (opsional) = field id dokumen tujuan (bawaan `id`), mis. entri penyusutan → asetnya

`KINDS` sengaja berupa literal: penjaga statik membacanya tanpa mengimpor aplikasi. Jenis dari PK-05 (`contra_bon`),
PK-06 (`interco_*`) dan PK-30 (`interco_adj`) dipindahkan dari `routers/posting_failures.py` apa adanya.
"""
from typing import Any, Dict, List, Optional

from db import db

#: Jenis lama yang nominalnya diambil dari field pertama yang terisi (perilaku panel sebelum PK-18).
_NOMINAL_LAMA = ("amount", "grand_total", "total_applied", "gl_posting.amount", "qty")


def pick(doc: Dict[str, Any], dotted: str) -> Any:
    for k in dotted.split("."):
        doc = (doc or {}).get(k) if isinstance(doc, dict) else None
    return doc


def _gagal_dari(res: Dict[str, Any]) -> None:
    """Hasil ulang jurnal kembar (PK-06) per sisi → lempar bila masih ada sisi yang gagal."""
    gagal = [v.get("error") for v in (res or {}).values() if isinstance(v, dict) and v.get("status") == "failed"]
    if gagal:
        raise RuntimeError("; ".join(str(g) for g in gagal))


# ── Jalur ulang per jenis ────────────────────────────────────────────────────────────────────────────────────────────
async def _retry_cash(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import gl_service as gl
    from services import uang_dobel
    await uang_dobel.periksa_kas(doc)
    if doc.get("ref_type") == "tax_remittance" and doc.get("ref_id"):   # G1-fix U-M5 — akun setor diperiksa ulang dulu
        from services.tax_remittance_service import periksa_ulang_kas
        await periksa_ulang_kas(doc["ref_id"])
    await gl.post_cash_durable(doc)
    if doc.get("ref_type") == "ar_receipt" and doc.get("ref_id"):
        await db.ar_receipts.update_one({"id": doc["ref_id"]}, {"$set": {"gl_status": "posted", "gl_error": ""}})
    if doc.get("payment_intent_id"):   # PK-05 — ringkasan jurnal di niat bayar ikut diperbarui
        from services.ap_payment_service import refresh_gl_status
        await refresh_gl_status(doc["payment_intent_id"])
    if doc.get("ref_type") == "statutory_remittance" and doc.get("ref_id"):   # PK-22 — setoran kewajiban selesai
        from services.hr_remittance_service import finish_remittance
        await finish_remittance(doc["ref_id"])
    if doc.get("ref_type") == "payroll_run" and doc.get("ref_id"):   # PY-T4 — kas bayar gaji: proses menjadi Dibayar
        from services.hr_payroll_pay import selesaikan_dari_kas
        await selesaikan_dari_kas(doc)
    if doc.get("ref_type") == "cash_deposit" and doc.get("ref_id"):   # PM-T4 — penanda jurnal setoran titipan ikut
        from services.cash_holding_service import tandai_jurnal_kas
        await tandai_jurnal_kas(doc)
    if doc.get("ref_type") == "fund_transfer" and doc.get("ref_id"):   # Kas & Bank 1 — ringkasan jurnal Pindah Dana
        from services.fund_transfer_service import segarkan_jurnal
        await segarkan_jurnal(doc["ref_id"])
    if doc.get("ref_type") == "tax_remittance" and doc.get("ref_id"):   # G1-B — setor pajak menjadi Diposting
        from services.tax_remittance_service import selesaikan_dari_kas
        await selesaikan_dari_kas(doc["ref_id"])
    # G3-E1 (RB-1) — kas "Catat dari mutasi" (langsung atau dokumen dari mutasi): baris mutasinya ikut tertaut.
    from services.bank_line_booking_service import lanjut_dari_kas as _cdm_lanjut
    await _cdm_lanjut(doc)


async def _retry_ar_receipt(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.ar_receipt_service import repost_receipt
    from services.uang_dobel import periksa_induk
    await periksa_induk("ar_receipt", doc)
    await repost_receipt(doc["id"])


async def _retry_purchase_return(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.purchase_return_service import approve_and_adjust_stock
    await approve_and_adjust_stock(doc["id"], approved_by=actor["name"])


async def _retry_goods_receipt(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.goods_receipt_close_service import _ensure_gr_posted
    await _ensure_gr_posted(doc["id"])


async def _retry_shipment(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-18 (GL-12) — `posted` hanya bila jurnal pendapatan surat jalan (`shipment_revenue`) memang ada."""
    from services import gl_service as gl
    if doc.get("gl_status") == "pending":   # G7-T — kirim mati sesudah surat jalan terbit: langkah sesudahnya belum jalan
        from services.shipment_service import sesudah_kirim
        await sesudah_kirim(doc, doc.get("created_by") or (actor or {}).get("name") or "system")
    await gl.post_durable("shipments", doc["id"], lambda: gl.post_order_revenue_and_cogs(doc["order_id"]),
                          source_type="shipment_revenue", source_id=doc["id"], raise_on_fail=True)
    from services import billing_schedule_service as bss   # CR-T2 — baris tagihan lahir dari jurnal yang baru terbit
    await bss.after_shipment_journal(doc)


async def _retry_shipment_billing(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """CR-T2 — jurnal surat jalan sudah terbit tetapi baris jadwal tagihannya gagal dibuat: kait diulang."""
    from services import billing_schedule_service as bss
    await bss.retry_shipment_billing(doc, actor)


async def _retry_bayar_dari_mutasi(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G6-C putaran perbaikan 1 (T2) — tagihan biaya dari mutasi sudah terposting tetapi kait "bayar dari mutasi ini"
    gagal: kait diulang dari baris asalnya (`bank_line_booking_service.ulang_bayar_dari_mutasi`)."""
    from services.bank_line_booking_service import ulang_bayar_dari_mutasi
    await ulang_bayar_dari_mutasi(doc["id"], actor)


async def _retry_aset_tagihan(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G6-C putaran perbaikan 1 (T6) — tagihan biaya berbaris aset terposting tetapi asetnya belum lahir: kait diulang
    (`expense_bill_service.ulang_aset` → `fixed_asset_service.lahirkan_dari_tagihan`, idempoten)."""
    from services.expense_bill_service import ulang_aset
    await ulang_aset(doc["id"], actor)


async def _retry_contra_bon(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.ap_payment_service import repost_contra_bon
    await repost_contra_bon(doc["id"])


async def _retry_interco_transaction(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_service import lanjutkan_konfirmasi
    _gagal_dari(await lanjutkan_konfirmasi(doc["pair_id"], actor["name"]))


async def _retry_interco_cancel(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_service import lanjutkan_batal
    _gagal_dari(await lanjutkan_batal(doc["pair_id"], actor["name"]))


async def _retry_interco_adj(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_service import repost_length_adjustment
    _gagal_dari(await repost_length_adjustment(doc["pair_id"], actor["name"]))


async def _retry_interco_return(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_return_service import lanjutkan_setuju
    _gagal_dari(await lanjutkan_setuju(doc["return_pair_id"], actor["name"]))


async def _retry_interco_return_cancel(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_return_roll_service import ulang_batal
    _gagal_dari(await ulang_batal(doc["return_pair_id"], actor["name"]))


async def _retry_interco_settlement(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.interco_service import lanjutkan_pelunasan
    _gagal_dari(await lanjutkan_pelunasan(doc, actor["name"]))


# ── PK-18 — resep posting yang memanggil BEBERAPA fungsi `post_*` (dipakai aksi dokumen DAN ulang) ─────────────────────
async def _retry_roll_correction(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """ADAPTASI P4 — jurnal selisih qty Ubah data roll yang gagal: diulang dari `gl_plan` (nilai & label saat koreksi),
    source_id yang sama → tidak pernah dobel. Masih gagal → melempar (panel: 409)."""
    from services import gl_service as gl
    if doc.get("status") == "processing":   # G7-T (KB-15) — prosesnya mati, bukan jurnalnya gagal
        from services.roll_correction_service import lanjutkan
        return await lanjutkan(doc)
    plan = doc.get("gl_plan") or {}
    sid = plan.get("source_id") or doc["id"]
    await gl.post_durable(
        "roll_corrections", doc["id"],
        lambda: gl.post_cycle_count_variance(source_id=sid, entity_id=plan.get("entity_id") or doc.get("entity_id") or "",
                                             amount_signed=float(plan.get("amount_signed") or 0),
                                             label=plan.get("label") or doc.get("number") or sid),
        source_type="cycle_count_variance", source_id=sid, raise_on_fail=True)


def step_of(order: Dict[str, Any], seq: int, field: str = "steps") -> Dict[str, Any]:
    return next((s for s in order.get(field) or [] if int(s.get("seq") or 0) == int(seq)), {})


def _moves(step: Dict[str, Any]) -> bool:
    return str(step.get("material_flow") or "moves") != "service_only"


def makloon_step_source(order: Dict[str, Any], seq: int) -> tuple:
    """(source_type, source_id) jurnal UTAMA langkah makloon menurut keadaannya — untuk `post_durable`."""
    step, src = step_of(order, seq), f"{order['id']}:{seq}"
    rets = step.get("material_returns") or []
    if rets:
        part = rets[-1].get("gl_part") or ""
        return "subcon_issue_reversal", src + (f":{part}" if part else "")
    if step.get("status") == "received":
        if _moves(step) and float((step.get("tutup_kiriman") or {}).get("nilai") or 0) > 0.005 \
                and makloon_step_amount(step) <= 0.005:
            # Tinjauan akhir G6 M-3 — langkah ditutup tanpa hasil tambahan: jurnal terima akhirnya Rp 0 (tidak terbit),
            # jurnal utamanya = jurnal nilai penutup (dulu `not_required` walau jurnal penutup terbit/kurang).
            return "subcon_tutup_kiriman", src
        return ("subcon_receipt", src) if _moves(step) else ("subcon_service", step.get("service_bill_id") or "")
    return "subcon_issue", src


def makloon_step_amount(step: Dict[str, Any]) -> float:
    """Nominal jurnal UTAMA langkah. Terima hasil = hasil + sisa − nilai kiriman sebagian yang sudah dijurnal per kiriman
    (G6-B O9-4; langkah menyimpan TOTAL hasil, jurnal akhir hanya bagian kiriman terakhir)."""
    if step.get("status") == "received" and _moves(step):
        return round(_nilai_akhir_dan_tutup(step) - float((step.get("tutup_kiriman") or {}).get("nilai") or 0), 2)
    return makloon_step_panel_amount(step)


def _nilai_akhir_dan_tutup(step: Dict[str, Any]) -> float:
    return float(step.get("output_value") or 0) + float(step.get("byproduct_value") or 0) \
        - float(step.get("kiriman_value") or 0)


def makloon_step_panel_amount(step: Dict[str, Any]) -> float:
    """Nominal baris Posting Gagal langkah makloon. Sama dengan `makloon_step_amount`, kecuali langkah yang DITUTUP
    tanpa hasil tambahan (G6-B R1): jurnal terima akhirnya Rp 0, jurnal yang menunggu = nilai penutup (tinjauan akhir
    G6 M-3; dulu panel menampilkan Rp 0) → hasil + sisa − kiriman per kiriman (terima akhir + nilai penutup)."""
    if step.get("status") == "received":
        if _moves(step):
            return round(_nilai_akhir_dan_tutup(step), 2)
        return round(float(step.get("service_value") or 0), 2)
    return round(float(step.get("material_value") or 0), 2)


async def _post_tagihan_jasa(order: Dict[str, Any], step: Dict[str, Any], seq: int, bill_id: str, label: str) -> None:
    """Jurnal satu tagihan jasa langkah makloon: jasa diterima (GR/IR atau hutang cara lama), faktur dicocokkan (GR/IR →
    hutang), dan G6-B (O9-2 b) selisih faktur dari potret `invoice_variance` tagihan (biaya roll lalu jurnal; keduanya
    idempoten). Dipakai tagihan langkah dan tagihan per kiriman."""
    from services import gl_service as gl
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}) or {}
    if not bill:
        return
    mko, eid = order["id"], order.get("entity_id", "")
    await gl.post_subcon_service(
        bill_id=bill["id"], mko_id=mko, step_seq=int(seq), entity_id=eid,
        net_amount=float(bill.get("net_amount") or 0) + (float(bill.get("claim_deduction") or 0)
                                                         if bill.get("ap_mode") == "saat_faktur" else 0),
        ppn=float(bill.get("ppn_amount") or 0),
        grand_total=float(bill.get("grand_total") or 0), makloon_name=step.get("makloon_name") or "",
        label=label, ap_mode=bill.get("ap_mode") or "")
    # MP-T4b (K-78) — faktur mitra sudah dicocokkan → GR/IR ke hutang (nilai tagihan sesudah potongan klaim).
    if bill.get("ap_mode") == "saat_faktur" and bill.get("status") in ("posted", "paid", "partially_paid") \
            and bill.get("invoice_matched_at"):
        await gl.post_subcon_service_invoice(
            bill_id=bill["id"], entity_id=eid, net_amount=float(bill.get("net_amount") or 0),
            ppn=float(bill.get("ppn_amount") or 0), makloon_name=step.get("makloon_name") or "",
            label=label, invoice_no=bill.get("supplier_invoice_no") or "", mko_id=mko, pembulatan=float(bill.get("pembulatan_faktur") or 0))
        iv = bill.get("invoice_variance") or {}
        if abs(float(iv.get("amount") or 0)) > 0.005:
            from services import makloon_ap_service as _ap
            await _ap.terapkan_selisih_faktur(bill)
            await gl.post_subcon_invoice_variance(
                bill_id=bill["id"], entity_id=eid, split=iv.get("split") or {}, amount=float(iv["amount"]),
                label=label, invoice_no=bill.get("supplier_invoice_no") or "", date=iv.get("at") or "", mko_id=mko)


async def post_makloon_step(order: Dict[str, Any], seq: int) -> None:
    """Semua jurnal langkah `seq` dari nilai yang TERSIMPAN di langkahnya: kirim bahan (Dr 1-1350 / Cr 1-1300 sebesar
    `material_value`), jasa (tagihan `service_bill_id`), terima hasil (Dr 1-1300 / Cr 1-1350 sebesar output + sisa),
    retur bahan (pembalik per retur, `gl_part`). Tiap fungsi idempoten → yang sudah terbit tidak diterbitkan lagi."""
    from services import gl_service as gl
    step = step_of(order, seq)
    mko, eid = order["id"], order.get("entity_id", "")
    label = f"{order.get('mko_number')} step{seq}"
    if _moves(step) and step.get("status") in ("issued", "received", "returned"):
        await gl.post_subcon_issue(mko_id=mko, step_seq=int(seq), entity_id=eid,
                                   amount=float(step.get("material_value") or 0), label=label)
    if step.get("service_bill_id"):
        await _post_tagihan_jasa(order, step, seq, step["service_bill_id"], label)
    # G6-B (O9-4) — kiriman sebagian per kiriman: jasa per tagihan kiriman + terima kiriman (Dr 1-1300 / Cr 1-1350).
    for kir in step.get("partial_receipts") or []:
        if kir.get("mode") != "per_kiriman" or not kir.get("posted"):
            continue
        lbl = f"{label} kiriman {kir.get('n')}"
        if kir.get("bill_id"):
            await _post_tagihan_jasa(order, step, seq, kir["bill_id"], lbl)
        await gl.post_subcon_receipt(mko_id=mko, step_seq=int(seq), entity_id=eid, amount=float(kir.get("value") or 0),
                                     label=lbl, part=kir.get("gl_part") or f"k{kir.get('n')}")
    if _moves(step) and step.get("status") == "received":
        await gl.post_subcon_receipt(mko_id=mko, step_seq=int(seq), entity_id=eid,
                                     amount=makloon_step_amount(step), label=label)
    # G6-B R1 (T5) — langkah ditutup tanpa hasil tambahan: nilai penutup ke roll kiriman (potret, idempoten) lalu jurnal.
    tk = step.get("tutup_kiriman") or {}
    if step.get("status") == "received" and float(tk.get("nilai") or 0) > 0.005:
        from services import makloon_ap_service as _ap_t
        await _ap_t.terapkan_ke_roll(tk["ref"], tk.get("per_roll") or [], naik=True, actor="system",
                                     alasan="makloon_tutup_kiriman")
        await gl.post_subcon_tutup_kiriman(mko_id=mko, step_seq=int(seq), entity_id=eid, split=tk, label=label,
                                           date=tk.get("at") or "")
    # G6-B (O9-5) — klaim "terima dengan catatan" berperlakuan ke beban: biaya roll turun (potret, idempoten) lalu jurnal.
    klaim = step.get("claim") or {}
    sa = (klaim.get("effect") or {}).get("susut_abnormal") or {}
    if klaim.get("status") == "approved" and sa.get("perlakuan") == "ke_beban" and sa.get("per_roll"):
        from services import makloon_ap_service as _ap
        await _ap.terapkan_ke_roll(sa["ref"], sa["per_roll"], naik=False, actor="system", alasan="makloon_susut_abnormal")
        await gl.post_makloon_susut_abnormal(mko_id=mko, step_seq=int(seq), entity_id=eid, split=sa, label=label,
                                             date=sa.get("at") or "")
    for ret in step.get("material_returns") or []:
        await gl.reverse_subcon_issue(mko_id=mko, step_seq=int(seq), entity_id=eid,
                                      amount=float(ret.get("value") or 0), label=label, part=ret.get("gl_part") or "")


async def post_repair_tagihan(ro: Dict[str, Any]) -> None:
    """P1-A (RP1) — jurnal tagihan perbaikan sesudah hasilnya diterima: pindah dari hutang lama (dokumen susulan), faktur mitra, selisihnya. Aman
    diulang."""
    from services import gl_service as gl
    from services import makloon_ap_service as ap
    b = await db.vendor_bills.find_one({"id": ro.get("service_bill_id") or "-"}, {"_id": 0})
    if not b:
        return
    isi = {"entity_id": ro["entity_id"], "label": ro.get("number", "")}
    if b.get("reklas_hutang"):
        await gl.post_repair_order_reklas(ro_id=ro["id"], bill_id=b["id"], amount=float(b["reklas_hutang"]), date=b.get("created_at") or "", **isi)
    if b.get("ap_mode") != ap.MODE_FAKTUR or b.get("status") not in ("posted", "paid", "partially_paid") or not b.get("invoice_matched_at"):
        return
    faktur = {"bill_id": b["id"], "invoice_no": b.get("supplier_invoice_no") or "", "mko_id": ro["id"], **isi}
    await gl.post_subcon_service_invoice(net_amount=float(b.get("net_amount") or 0), ppn=float(b.get("ppn_amount") or 0),
                                         makloon_name=ro.get("partner_name", ""), pembulatan=float(b.get("pembulatan_faktur") or 0), **faktur)
    iv = b.get("invoice_variance") or {}
    if round(float(iv.get("amount") or 0), 2):
        await ap.terapkan_selisih_faktur(b)
        await gl.post_subcon_invoice_variance(split=iv.get("split") or {}, amount=float(iv["amount"]), date=iv.get("at") or "", **faktur)


async def durable_makloon_step(order: Dict[str, Any], seq: int, *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Pintu tahan-gagal satu langkah makloon: hasil ditulis ke `steps.$.gl_status` langkah itu."""
    from services import gl_service as gl
    st, sid = makloon_step_source(order, seq)
    return await gl.post_durable("makloon_orders", order["id"], lambda: post_makloon_step(order, seq),
                                 source_type=st, source_id=sid, field="steps.$.gl_status",
                                 match={"steps.seq": int(seq)}, raise_on_fail=raise_on_fail)


async def _receipt_cash_ids(receipt_id: str) -> List[str]:
    return [c["id"] async for c in db.cash_transactions.find(
        {"ref_type": "ar_receipt", "ref_id": receipt_id}, {"_id": 0, "id": 1}).sort("id", 1)]


def tanggal_pembalik(nilai: Any) -> str:
    """Pelatihan 18 Nov (uji adversarial, kelas V-09) — tanggal jurnal pembalik dokumen yang dibatalkan: tanggal dokumen
    asal bila masih DI DEPAN tanggal buku hari ini (pembalik tidak boleh mendahului jurnal aslinya — aturan yang sama
    dengan `gl_service.reverse_entry` dan batal-bayar tagihan supplier), selain itu "" = hari ini (perilaku lama).
    Hasilnya tanggal buku WIB `YYYY-MM-DD` (sama dengan tanggal jurnal asal; teks ISO ber-zona dari pemilih tanggal
    layar, mis. "2026-12-15T00:00:00.000Z", tidak dipotong mentah)."""
    from services.book_date import tanggal_buku
    if not nilai:
        return ""
    try:
        tgl = tanggal_buku(nilai)
    except (TypeError, ValueError):
        return ""
    return tgl if tgl > tanggal_buku() else ""


async def post_receipt_void(receipt: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """Pembalik kwitansi yang dibatalkan: (PK-19) pembalik reklas uang muka tiap pesanan yang uang mukanya sudah
    direklas ke Piutang (KEB-PDPT), jurnal pembalik tiap kas kwitansi, lalu pembalik reklas deposit. → jurnal
    pembalik pertama (termasuk pembalik yang SUDAH ada, mis. dibalik manual lebih dulu — PK-10). Semua fungsinya
    idempoten per sumber, jadi ulang dari panel tidak menggandakan jurnal.

    Pelatihan 18 Nov (uji adversarial) — kas kwitansi bertanggal MAJU dibalik pada tanggal kasnya (`tanggal_pembalik`);
    dulu selalu hari ini → bulan berjalan mendapat Dr Piutang / Cr Bank tanpa jurnal asalnya."""
    from services import gl_service as gl
    label = f"void {receipt.get('number', '')}"
    hasil: List[Optional[Dict[str, Any]]] = []
    for oid in dict.fromkeys(a.get("order_id") for a in receipt.get("allocations") or [] if a.get("order_id")):
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if not order:
            continue
        adv = round(sum(float(p.get("amount") or 0) for p in order.get("payments") or []
                        if p.get("receipt_id") == receipt["id"] and p.get("gl_bucket") == gl.ADVANCE_BUCKET
                        and float(p.get("amount") or 0) > 0 and not p.get("reverses")), 2)
        if adv > 0.01:
            hasil.append(await gl.post_advance_reclass_reversal(order, receipt["id"], adv, label=label))
    for cid in await _receipt_cash_ids(receipt["id"]):
        kas = await db.cash_transactions.find_one({"id": cid}, {"_id": 0, "txn_date": 1}) or {}
        hasil.append(await gl.post_cash_void(cid, label=label, created_by=created_by,
                                             date=tanggal_pembalik(kas.get("txn_date"))))
    if receipt.get("cash_holding_id"):   # PM-T4 — kwitansi titipan: pembalik jurnal titipannya (bukan kas)
        hasil.append(await gl.reverse_cash_holding(receipt["cash_holding_id"], label=label, created_by=created_by))
    hasil.append(await gl.reverse_deposit_only_receipt(receipt["id"], label=label, created_by=created_by))
    # G6-B — uang muka lain pesanannya yang masih menunggu menutup piutang yang terbuka lagi oleh pembatalan ini
    for oid in dict.fromkeys(a.get("order_id") for a in receipt.get("allocations") or [] if a.get("order_id")):
        await gl.seimbangkan_uang_muka(oid)
    return next((je for je in hasil if isinstance(je, dict) and je.get("id")), None)


async def post_nota_debit(note: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """G6-B — jurnal nota debit, lalu uang muka pesanannya yang masih menunggu menutup piutang tambahan itu. Aman diulang."""
    from services import gl_service as gl
    je = await gl.post_amendment_debit_note(note)
    order = await db.sales_orders.find_one({"id": note.get("order_id")}, {"_id": 0})
    if order:
        await gl.post_advance_reclass(order)
    return je


async def durable_receipt_void(receipt: Dict[str, Any], created_by: str = "system", *,
                               raise_on_fail: bool = False) -> Dict[str, Any]:
    from services import gl_service as gl
    kas = await _receipt_cash_ids(receipt["id"])
    st, sid = ("cash_transaction_void", kas[0]) if kas else ("ar_receipt_deposit_void", receipt["id"])
    if not kas and receipt.get("cash_holding_id") and await gl._already_posted("cash_holding",
                                                                               receipt["cash_holding_id"]):
        st, sid = "cash_holding_reversal", receipt["cash_holding_id"]   # PM-T4
    return await gl.post_durable("ar_receipts", receipt["id"], lambda: post_receipt_void(receipt, created_by),
                                 source_type=st, source_id=sid, field="void_gl_status", raise_on_fail=raise_on_fail)


async def _slip_proses_lain(run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Slip proses gaji LAIN di PT·periode yang sama yang sudah diposting (`posted`/`paying`/`paid`) dengan mode akru
    `accrue_then_settle`. Proses batal/void/draf tidak."""
    from services.incentive_payroll import akru
    out: List[Dict[str, Any]] = []
    async for other in db.hr_payroll_runs.find(
            {"entity_id": run.get("entity_id"), "period": run.get("period"), "id": {"$ne": run.get("id")},
             "status": {"$in": ["posted", "paying", "paid"]}}, {"_id": 0, "id": 1, "commission_mode": 1}):
        if not akru(other.get("commission_mode") or "accrue_then_settle"):
            continue
        out += await db.hr_payslips.find({"run_id": other["id"]}, {"_id": 0}).to_list(5000)
    return out


def _rincian_komisi_slip(slips: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tinjauan akhir I2 — catatan per sales untuk potret bulan komisi = komisi mesin yang DIAKRU per slip (tanpa baris
    Lembar Insentif), dijumlah per akun sales (`user_id`; tanpa akun → per karyawan). Murni, tanpa mesin komisi.

    BTP-5 (R13) — slip yang membawa hasil mesin (`commission_engine`, slip reguler sales) ikut walau komisinya 0 (mis.
    habis dipotong koreksi), dengan `commission_raw`/`carry_in`/`carry_out` untuk catatan saldo potongan
    (`commission_rules.catat_saldo_potongan`) dan `computed_at` (R19 — saat angka slip itu dihitung = waktu final bulan
    itu). Satu sales = satu slip reguler hidup per PT·bulan; bila ada lebih, slip pertama dalam daftar (proses yang
    sedang diposting lebih dulu) yang dipakai."""
    from services.hr_pay_components import commission_parts
    per: Dict[str, Dict[str, Any]] = {}
    for s in slips:
        nilai = commission_parts([s])[0]
        mesin = s.get("commission_engine") or {}
        if abs(nilai) <= 0.005 and not mesin:
            continue
        kunci = s.get("user_id") or f"karyawan:{s.get('employee_id') or ''}"
        r = per.setdefault(kunci, {"sales_id": s.get("user_id") or "", "employee_id": s.get("employee_id") or "",
                                   "total": 0.0})
        r["total"] = round(r["total"] + nilai, 2)
        if mesin and "carry_out" not in r:
            r.update({k: round(float(mesin.get(k) or 0), 2) for k in ("commission_raw", "carry_in", "carry_out")})
            r["computed_at"] = mesin.get("computed_at") or ""   # R19 — waktu final = saat angka slip dihitung
            r["versi_aturan"] = int(mesin.get("versi_aturan") or 0)   # G2-B — slip lama tanpa isian = aturan lama
            r["jenis_uang_dibayar"] = mesin.get("jenis_uang_dibayar")   # G2-B putaran 1 (b1-I3)
    return list(per.values())


async def post_payroll(run: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """PK-22 (FY-06, FY-08) — resep posting gaji: (1) bila slip berkomisi dan mode proses `accrue_then_settle`, akrual
    insentif = Σ komisi SLIP (bukan dihitung ulang dari akun sales) bertanggal buku jurnal gaji — galatnya menggagalkan
    posting (dulu ditelan); (2) jurnal gaji bertanggal `run["journal_date"]`. Keduanya idempoten, jadi ulang dari panel
    tidak menggandakan jurnal. → jurnal gaji (+ `incentive_journal_id`)."""
    from services import gl_service as gl
    slips = run.get("payslips")
    if slips is None:
        slips = await db.hr_payslips.find({"run_id": run["id"]}, {"_id": 0}).to_list(5000)
    date = run.get("journal_date") or ""
    # KM-T4 — baris Lembar Insentif sudah dibebankan saat lembar disahkan: tidak ikut diakru di sini (bukan beban ganda).
    from services.hr_pay_components import commission_parts
    from services.incentive_payroll import akru
    commission, _lembar = commission_parts(slips)
    incentive_je_id = ""
    lewat_akrual = commission > 0.005 and akru(run.get("commission_mode", "accrue_then_settle"))
    if lewat_akrual:
        # Pelatihan 18 Nov (uji variasi V7) — `post_incentive_accrual(total=…)` menyamakan akrual PT·periode dengan
        # `total`. Dulu `total` = komisi proses INI saja: proses susulan kedua di bulan yang sama "mengoreksi" akrual
        # turun/naik ke komisi susulan itu, padahal jurnal gajinya tetap mendebit Hutang Insentif sebesar komisinya →
        # Beban Insentif kurang dan 2-1500 bersaldo debit. Kini total = Σ komisi slip semua proses PT·periode yang
        # sudah diposting (reguler + susulan, mode akru) + proses ini.
        lain = await _slip_proses_lain(run)
        commission = round(commission + commission_parts(lain)[0], 2)
        try:   # tinjauan akhir I2 — catatan per sales potret bulan = komisi slip yang diakru (bukan hitung ulang mesin)
            rincian = _rincian_komisi_slip(list(slips) + lain)
        except Exception as exc:  # noqa: BLE001 — catatan saja: tidak boleh menggagalkan posting gaji
            rincian = [{"sales_id": "", "galat": f"Rincian komisi slip tidak bisa disusun: {exc}"}]
        inc = await gl.post_incentive_accrual(run["entity_id"], run["period"], created_by, total=commission, date=date,
                                              rincian_sales=rincian)
        incentive_je_id = (inc or {}).get("id", "")
        if not incentive_je_id:
            st = await gl.incentive_accrual_status(run["entity_id"], run["period"])
            incentive_je_id = st.get("journal_id") or ""
    je = await gl.post_payroll_run(run, slips, created_by, date=date)
    if je:
        je["incentive_journal_id"] = incentive_je_id
        if not lewat_akrual:
            # BTP-5 (A1-6, R13/R17) — tanpa akrual (mode `pay_on_invoice`: komisi slip dibebankan langsung lewat jurnal
            # gaji; atau mode akru dengan komisi slip 0, mis. habis dipotong koreksi) gaji ini tetap MEMFINALKAN komisi
            # bulan itu → catatan finalisasi + saldo potongan dari hasil mesin slip (`commission_engine`; slip tanpa
            # mesin dilewati), bertaut jurnal GAJI: proses dianulir (jurnalnya dibalik) → catatannya tidak dibaca.
            # Ditulis sesudah jurnal gaji berhasil; galatnya menggagalkan posting (ulang aman: catatan = upsert).
            from services.commission_rules import catat_saldo_potongan
            await catat_saldo_potongan(run["entity_id"], run["period"], _rincian_komisi_slip(list(slips)),
                                       oleh=created_by, sumber="slip_gaji", journal_id=je.get("id") or "")
    return je


async def _retry_incentive_sheet(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """KM-T4 — Lembar Insentif disahkan di PT bermode `sheet` yang jurnalnya gagal: masukan gaji dipastikan ada
    (idempoten per baris), lalu jurnal beban/hutang insentif sekali (`incentive_payroll.ulang_jurnal`)."""
    from services.incentive_payroll import ulang_jurnal
    await ulang_jurnal(doc, actor)


async def _retry_interco_incentive_charge(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """KM-T4 (K-26) — tagihan insentif antar-PT: jurnal PT tertagih, pelunasan yang macet, atau pembalik anulir yang
    gagal diterbitkan lagi (`interco_charge_service.ulang`)."""
    from services.interco_charge_service import ulang
    await ulang(doc, actor)


async def _retry_payroll_run(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.hr_payroll_service import post_run_gl
    run = await post_run_gl(doc["id"], actor)
    if run.get("gl_status") == "failed":
        raise RuntimeError(run.get("gl_error") or "jurnal gaji gagal")


# ── PK-19 — keputusan selisih bayar (`payment_variance_decisions`) ───────────────────────────────────────────────────
async def _je(source_type: str, source_id: str) -> Optional[Dict[str, Any]]:
    return await db.journal_entries.find_one({"source_type": source_type, "source_id": source_id,
                                              "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})


def _variance_label(d: Dict[str, Any]) -> str:
    return f"{d.get('number', '')} · {d.get('receipt_number') or d.get('bill_number') or ''}"


def _alloc_rows(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris alih deposit keputusan: rencana PK-19 yang sudah teralokasi; keputusan lama → `orders`."""
    if d.get("plan"):
        return [r for r in d["plan"] if r.get("allocated")]
    return [{"order_id": o.get("order_id"), "amount": float(o.get("applied") or o.get("amount") or 0)}
            for o in d.get("orders") or [] if o.get("order_id")]


def variance_decision_source(d: Dict[str, Any]) -> tuple:
    """(source_type, source_id) jurnal UTAMA keputusan — untuk `post_durable`."""
    kind = d.get("kind")
    if kind in ("writeoff", "rounding_writeoff"):
        return "payment_variance_writeoff", d["id"]
    if kind == "allocate":
        ar = next((r["order_id"] for r in _alloc_rows(d) if r.get("ar")), "-")
        return "payment_variance_alloc", f"{d['id']}:{ar}"
    if kind == "refund":
        return "cash_transaction", ((d.get("effect") or {}).get("refund") or {}).get("cash_txn_id") or "-"
    return "ap_variance_writeoff", d["id"]


async def post_variance_decision(d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Jurnal keputusan selisih dari isi keputusan yang TERSIMPAN (dipakai keputusan dan ulang): hapus sisa Dr 6-9100 /
    Cr 1-1200 satu per keputusan; alih deposit Dr 2-1400 / Cr 1-1200 per baris (`<id>:<id pesanan>`) untuk pesanan
    yang pendapatannya sudah diakui; refund = jurnal kas `ar_refund` (Dr 2-1400 / Cr kas) lewat pembuat kas; tutup sisa
    hutang Dr 2-1100 / Cr 4-9000. Semua fungsi idempoten per sumber."""
    from services import gl_service as gl
    kind, eid, by = d.get("kind"), d.get("entity_id") or "", d.get("decided_by") or "system"
    if kind in ("writeoff", "rounding_writeoff"):
        return await gl.post_variance_writeoff(decision_id=d["id"], entity_id=eid, amount=float(d.get("amount") or 0),
                                               label=_variance_label(d), created_by=by) \
            or await _je("payment_variance_writeoff", d["id"])
    if kind == "allocate":
        first = None
        for row in _alloc_rows(d):
            if not row.get("ar"):
                continue
            sid = f"{d['id']}:{row['order_id']}"
            je = await gl.post_variance_reallocation(
                decision_id=sid, entity_id=eid, amount=float(row.get("amount") or 0),
                label=f"{d.get('number', '')} · kelebihan bayar dialihkan ke {row.get('order_number') or row['order_id']}",
                created_by=by) or await _je("payment_variance_alloc", sid)
            first = first or je
        return first
    if kind == "refund":
        cash_id = ((d.get("effect") or {}).get("refund") or {}).get("cash_txn_id") or ""
        if not cash_id:
            return None
        from services import cash_ledger
        await cash_ledger.ensure_posted(cash_id)
        return await _je("cash_transaction", cash_id)
    if kind in ("ap_writeoff", "ap_rounding_writeoff"):
        # G4-C (VB-2) — sisi hutang dari potret tagihan keputusan ini (usaha 2-1100 / biaya 2-1120).
        return await gl.post_ap_variance_writeoff(decision_id=d["id"], entity_id=eid,
                                                  akun_hutang=await gl.akun_hutang_rujukan("vendor_bill",
                                                                                          d.get("bill_id") or ""),
                                                  amount=float(d.get("amount") or 0), label=_variance_label(d),
                                                  created_by=by) or await _je("ap_variance_writeoff", d["id"])
    return None


async def durable_variance_decision(d: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    from services import gl_service as gl
    st, sid = variance_decision_source(d)
    return await gl.post_durable("payment_variance_decisions", d["id"], lambda: post_variance_decision(d),
                                 source_type=st, source_id=sid, raise_on_fail=raise_on_fail)


async def post_variance_decision_reversal(d: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """Pembalik jurnal keputusan — hanya yang pernah terbit, kebalikan persis jurnal asalnya: hapus sisa Dr 1-1200 /
    Cr 6-9100; alih deposit Dr 1-1200 / Cr 2-1400 (Σ baris berjurnal) + pembalik reklas uang muka untuk baris yang
    uang mukanya sudah direklas; refund = pembalik jurnal kasnya (PK-10); tutup sisa hutang Dr 4-9000 / Cr 2-1100."""
    from services import gl_service as gl
    kind, eid, did = d.get("kind"), d.get("entity_id") or "", d["id"]
    amount = round(float(d.get("amount") or 0), 2)
    label = f"{d.get('number', '')} · {d.get('reversed_reason') or 'keputusan dianulir'}"
    rev = ("payment_variance_reversal", f"{did}:rev")
    if kind in ("writeoff", "rounding_writeoff"):
        if not await gl._already_posted("payment_variance_writeoff", did):
            return None
        return await gl.post_variance_reversal(decision_id=did, entity_id=eid, amount=amount,
                                               debit_acc=gl.ACC_PIUTANG, credit_acc=gl.ACC_SELISIH_BAYAR,
                                               label=label, created_by=created_by) or await _je(*rev)
    if kind == "allocate":
        first, moved = None, 0.0
        legacy = await gl._already_posted("payment_variance_alloc", did)
        for row in _alloc_rows(d):
            oid, amt = row["order_id"], round(float(row.get("amount") or 0), 2)
            if await gl._already_posted("payment_variance_alloc", f"{did}:{oid}"):
                moved = round(moved + amt, 2)
                continue
            order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
            if not order:
                continue
            asal = [p for p in order.get("payments") or [] if p.get("receipt_id") == did
                    and float(p.get("amount") or 0) > 0 and not p.get("reverses")]
            adv = round(sum(float(p["amount"]) for p in asal if p.get("gl_bucket") == gl.ADVANCE_BUCKET), 2)
            if legacy:
                moved = round(moved + sum(float(p["amount"]) for p in asal if p.get("gl_bucket") != gl.ADVANCE_BUCKET), 2)
            if adv > 0.01 and await gl._already_posted("advance_reclass", oid):
                first = first or await gl.post_advance_reclass_reversal(order, did, adv, label=label)
        if moved > 0.01:
            je = await gl.post_variance_reversal(decision_id=did, entity_id=eid, amount=moved,
                                                 debit_acc=gl.ACC_PIUTANG, credit_acc=gl.ACC_UANG_MUKA_PELANGGAN,
                                                 label=label, created_by=created_by) or await _je(*rev)
            first = je or first
        for row in _alloc_rows(d):   # G6-C — uang muka lain pesanannya menutup piutang yang terbuka lagi
            await gl.seimbangkan_uang_muka(row["order_id"])
        return first
    if kind == "refund":
        cash_id = ((d.get("effect") or {}).get("refund") or {}).get("cash_txn_id") or ""
        return await gl.post_cash_void(cash_id, label=label, created_by=created_by) if cash_id else None
    if kind in ("ap_writeoff", "ap_rounding_writeoff"):
        if not await gl._already_posted("ap_variance_writeoff", did):
            return None
        # G4-C (VB-2) — kebalikan persis jurnal asal: Cr akun hutang potret tagihannya.
        hutang = await gl.akun_hutang_rujukan("vendor_bill", d.get("bill_id") or "")
        return await gl.post_variance_reversal(decision_id=did, entity_id=eid, amount=amount,
                                               debit_acc=gl.ACC_PENDAPATAN_LAIN, credit_acc=hutang,
                                               label=label, created_by=created_by) or await _je(*rev)
    return None


async def durable_variance_reversal(d: Dict[str, Any], created_by: str = "system", *,
                                    raise_on_fail: bool = False) -> Dict[str, Any]:
    from services import gl_service as gl
    if d.get("kind") == "refund":
        st, sid = "cash_transaction_void", ((d.get("effect") or {}).get("refund") or {}).get("cash_txn_id") or "-"
    else:
        st, sid = "payment_variance_reversal", f"{d['id']}:rev"
    return await gl.post_durable("payment_variance_decisions", d["id"],
                                 lambda: post_variance_decision_reversal(d, created_by),
                                 source_type=st, source_id=sid, field="reversal_gl_status", raise_on_fail=raise_on_fail)


async def _retry_payment_variance(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    if doc.get("side") == "ap" and doc.get("status") == "pending":   # G7-T3 — prosesnya mati sesudah keputusannya tersimpan
        from services.payment_variance_service import jalankan_ap
        await jalankan_ap(doc)
        return
    if doc.get("gl_status") == "failed":
        if doc.get("status") in ("pending", "failed"):
            raise RuntimeError("Keputusan ini belum tuntas. Kirim keputusan yang sama lagi dari antrean Selisih Bayar "
                               "untuk melanjutkannya.")
        jr = await durable_variance_decision(doc, raise_on_fail=True)
        je = jr.get("journal") or await db.journal_entries.find_one(
            {"id": jr.get("journal_entry_id") or "-"}, {"_id": 0, "id": 1, "number": 1}) or {}
        await db.payment_variance_decisions.update_one({"id": doc["id"]}, {"$set": {
            "je_id": je.get("id", ""), "je_number": je.get("number", "")}})
    if doc.get("reversal_gl_status") == "failed":
        await durable_variance_reversal(doc, actor.get("name", "system"), raise_on_fail=True)


async def _retry_vendor_bill(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import gl_service as gl
    from services import tagihan_po_service as tps
    await tps.sesudah_jadi_hutang(doc)   # PP-12 — server mati sebelum jurnalnya: ringkasan PO dan nomor faktur di roll ikut dituntaskan
    await gl.post_durable("vendor_bills", doc["id"], lambda: gl.post_vendor_bill(doc), source_type="vendor_bill",
                          source_id=doc["id"], raise_on_fail=True)


async def _retry_landed_cost(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import gl_service as gl
    if doc.get("allocated_total") is None:
        raise RuntimeError("Nominal kapitalisasi voucher tidak tersimpan — tidak bisa diulang otomatis.")
    await gl.post_durable("landed_cost_vouchers", doc["id"],
                          lambda: gl.post_landed_cost(doc, amount=float(doc["allocated_total"]),
                                                      label=doc.get("voucher_number") or doc["id"]),
                          source_type="landed_cost", source_id=doc["id"], raise_on_fail=True)


async def _retry_makloon_step(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    seq = int(str(doc["_baris"]).rsplit(":", 1)[1])
    await durable_makloon_step(doc, seq, raise_on_fail=True)


async def _retry_repair_tagihan(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import repair_tagihan_service
    await repair_tagihan_service.durable(doc["id"], raise_on_fail=True)


async def _retry_cut_waste(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import gl_service as gl
    sid = doc.get("gl_source_id") or f"cutw:{doc['id'].removeprefix('mov_cutw_')}"
    await gl.post_durable("inventory_movements", doc["id"],
                          lambda: gl.post_inventory_writeoff(
                              roll_id=doc.get("roll_id") or "", entity_id=doc.get("owner_entity_id") or "",
                              amount=float(doc.get("gl_amount") or 0), reason=doc.get("gl_reason") or "",
                              label=doc.get("gl_label") or "", source_id=sid),
                          source_type="inventory_writeoff", source_id=sid, raise_on_fail=True)


async def _retry_receipt_void(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    await durable_receipt_void(doc, actor.get("name", "system"), raise_on_fail=True)


async def _retry_fixed_asset(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-23 — kas perolehan (sumber `kas`, id tetap) dipastikan ada, lalu jurnal perolehan."""
    from services.fixed_asset_service import retry_acquisition
    await retry_acquisition(doc, actor)


async def _retry_asset_depreciation(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-23 — jurnal entri penyusutan yang gagal; register aset diperbarui sesudah terbit."""
    from services.fixed_asset_service import repost_depreciation_entry
    await repost_depreciation_entry(doc, actor)


async def _retry_fixed_asset_transfer(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-23 — niat pindah aset antar-PT yang jurnal kembarnya belum lengkap diteruskan (dua buku)."""
    from services.fixed_asset_transfer_service import resume_transfer
    await resume_transfer(doc, actor)


async def _retry_fixed_asset_settlement(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-23 — pembayaran pindah aset yang kasnya tercatat tetapi jurnal kembarnya belum lengkap diteruskan."""
    from services.fixed_asset_transfer_service import resume_settlement
    await resume_settlement(doc, actor)


async def _retry_fixed_asset_disposal(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-23 — pelepasan yang macet di `disposing` dengan jurnal gagal diselesaikan dari niatnya."""
    from services.fixed_asset_service import resume_disposal
    await resume_disposal(doc, actor)


async def _retry_credit_note(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-32 — semua sumber nota (retur per barang, retur per roll, amandemen, batal item, nota debit): ulang = mesin
    nota menuntaskan langkah yang belum `done` (nota lama tanpa `effects`: hanya jurnalnya)."""
    from services.credit_note_service import settle
    await settle(doc["id"], actor, raise_on_fail=True)


async def durable_grir_clearing(po: Dict[str, Any], clearing: Dict[str, Any], *,
                                raise_on_fail: bool = False) -> Dict[str, Any]:
    """PK-28 — pintu tahan-gagal satu kliring GR/IR: hasil ditulis ke `grir_clearings.$.gl_status` unsur itu."""
    from services import gl_service as gl
    seq = int(clearing["seq"])
    return await gl.post_durable("purchase_orders", po["id"], lambda: gl.post_grir_clearing(po, clearing),
                                 source_type="grir_clearing", source_id=f"{po['id']}:{seq}",
                                 field="grir_clearings.$.gl_status", match={"grir_clearings.seq": seq},
                                 raise_on_fail=raise_on_fail)


def grir_clearing_amount(clearing: Dict[str, Any]) -> float:
    return round(float(clearing.get("amount") or 0), 2)


async def _retry_grir_clearing(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    seq = int(str(doc["_baris"]).rsplit(":", 1)[1])
    clearing = step_of(doc, seq, "grir_clearings")
    if not clearing:
        raise RuntimeError("Unsur kliring GR/IR tidak ditemukan.")
    await durable_grir_clearing(doc, clearing, raise_on_fail=True)


async def _retry_petty_cash_settlement(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-24 — LPJ disetujui yang jurnalnya gagal: diteruskan dari langkah JURNAL (`repost_settlement`), lalu SELESAI
    (status `posted_to_gl`, hutang reimburse / sisa dikembalikan, PD induk `settled`)."""
    from services.cash_advance_service import repost_settlement
    await repost_settlement(doc["id"], actor)


async def _retry_reimbursement_claim(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G5-C (KK-1) — klaim reimbursement disetujui yang jurnal pengakuannya gagal: diteruskan dari langkah JURNAL
    (`reimbursement_service.repost`), lalu SELESAI (hutang reimburse terbuka / masukan slip gaji)."""
    from services.reimbursement_service import repost
    await repost(doc["id"], actor)


async def _retry_reimbursement_claim_anulir(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G5-C R2 (N3) — klaim reimbursement yang sudah dianulir (masukan gaji dibatalkan) tetapi jurnal pembaliknya gagal:
    pembalik diulang (`reimbursement_service.ulang_pembalik`, idempoten)."""
    from services.reimbursement_service import ulang_pembalik
    await ulang_pembalik(doc["id"], actor)


async def _retry_cash_holding(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PM-T4 — jurnal titipan tunai sales yang gagal (Dr piutang titipan karyawan / Cr sisi kredit kwitansi): diulang
    lewat pintu yang sama; status kwitansinya ikut diperbarui."""
    from services.cash_holding_service import ulang_jurnal
    from services.uang_dobel import periksa_induk
    await periksa_induk("cash_holding", doc)
    await ulang_jurnal(doc["id"], actor.get("name", "system"))


async def _retry_cash_deposit(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PM-T4 — setoran titipan yang kasnya tercatat tetapi jurnal kasnya gagal: jurnal kas yang sama (id tetap)."""
    from services.cash_holding_service import ulang_jurnal_setoran
    await ulang_jurnal_setoran(doc)


async def _retry_store_credit(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G1-F (UANG-01) — penyesuaian saldo kredit pelanggan (atau pembatalannya) yang barisnya tercatat tetapi jurnalnya
    belum terbit: jurnal itu saja yang diterbitkan (idempoten per penyesuaian)."""
    from services.store_credit_service import ulang_jurnal
    await ulang_jurnal(doc["id"], actor)


async def _retry_store_credit_redeem(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G1-F putaran 2 (K1) — pemakaian saldo kredit yang prosesnya mati di tengah: langkah yang kurang saja."""
    from services.store_credit_service import lanjutkan_tebus
    await lanjutkan_tebus(doc["id"], actor)


async def _retry_finance_case(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """PK-25 — kasus keuangan yang penyelesaiannya tersimpan (niat `pending`) tetapi jurnalnya gagal: `resolve` dipanggil
    lagi dengan isi niat yang tersimpan — efek yang sudah jadi dipakai ulang (id tetap), jurnal ber-kunci per kejadian
    diadopsi bila sudah ada. Masih gagal → melempar (panel: 409 "Posting masih gagal: …")."""
    from services.finance_case_service import resume_resolution
    await resume_resolution(doc, actor)


async def _retry_pindah_saldo_kas(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Kas & Bank 1 (Tugas 3) — jurnal pindah saldo gagal sesudah PT menyala: persetujuan yang terhenti diteruskan dari
    niat tersimpan (jurnal idempoten per usulan, lalu `account_id` kas lama tunggal dan status `disetujui`)."""
    from services.cash_account_cutover_service import lanjutkan
    await lanjutkan(doc["id"], actor)


async def _retry_pindah_uang_muka_pemasok(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Kas & Bank 4 (Tugas 3) — persetujuan pindah saldo uang muka pemasok yang berhenti SESUDAH jurnal reklas terbit
    (usulan `memproses`, `susulan_gl_status: failed`): langkah reklas melempar sesudah jurnalnya terbit, penanda PT gagal
    dinyalakan, atau jurnal susulan gagal. Diteruskan lewat `lanjutkan`: reklas idempoten per usulan (dilewati bila PT
    sudah pindah), penanda, susulan dari keadaan saat diulang (bertanggal buku hari itu), lalu status `disetujui`. Masih
    gagal → melempar (panel: 409)."""
    from services.supplier_advance_cutover_service import lanjutkan
    await lanjutkan(doc["id"], actor)


async def _retry_fund_transfer_cancel(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Kas & Bank 1 (Tugas 4) — Pindah Dana yang sudah dibatalkan tetapi jurnal pembalik salah satu kasnya gagal: kas
    yang belum dibalik diteruskan lewat pembalik kas yang sama (yang sudah dibalik tidak dibalik lagi)."""
    from services.fund_transfer_service import lanjut_batal
    await lanjut_batal(doc["id"], actor)


async def _retry_cash_count_cancel(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Kas & Bank 3 (tinjauan akhir Important 2) — opname kas yang sudah dibatalkan tetapi jurnal pembalik kas
    penyesuaiannya gagal: kas yang belum dibalik diteruskan lewat pembalik kas yang sama."""
    from services.cash_count_service import lanjut_batal
    await lanjut_batal(doc["id"], actor)


# ── Registri ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _retry_uang_muka_pemakaian_balik(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G5-B putaran 2 (NB-R2b) — ulang pembalik jurnal potongan uang muka yang dibatalkan; idempoten per pemakaian."""
    from services import uang_muka_pemakaian_service as ump
    await ump.retry_balik(doc, actor)


async def _retry_uang_muka_pemakaian(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G5-B — ulang jurnal pemakaian uang muka (potongan / hangus); idempoten per pemakaian."""
    from services import uang_muka_pemakaian_service as ump
    await ump.retry(doc, actor)


async def _retry_pengisian_harga_pokok(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """GUDANG-1 — isian harga pokok roll (atau pembatalannya) yang berhenti di tengah: diteruskan dari langkah tercatat."""
    from services import harga_pokok_roll
    await harga_pokok_roll.ulang(doc)


async def _retry_bs_penurunan_nilai(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:   # BSK
    """BSK — penurunan nilai barang BS yang jurnalnya gagal: diteruskan dari langkah tercatat (EFEK bila roll belum
    turun, lalu JURNAL; satu jurnal per dokumen). Masih gagal → melempar."""
    from services import bs_nilai
    await bs_nilai.ulang_penurunan(doc, actor)


async def _retry_bs_penghapusan(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:   # BSK
    """BSK — penghapusan BS yang sudah disetujui tetapi belum selesai (jurnal gagal, atau proses mati sesudah Setujui):
    barang yang belum dikonsumsi diteruskan, lalu satu jurnal per dokumen. Masih gagal → melempar."""
    from services import bs_penghapusan
    await bs_penghapusan.lanjutkan(doc["id"], actor)


async def _retry_return_transit_value(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC — ulang pendaratan nilai transit roll retur qc2 (`return_qc2_stock.land_transit`): nilai roll yang belum
    tertulis diteruskan lalu jurnal Dr persediaan / Cr persediaan retur dalam perjalanan; idempoten per id transit."""
    from services import return_qc2_stock as rq2
    from services import return_qc2_transit as rq2t
    ret = await db.sales_returns.find_one({"id": doc.get("return_id")}, {"_id": 0})
    if not ret:
        raise RuntimeError("Retur asal nilai dalam perjalanan ini tidak ditemukan.")
    tutup = await rq2t.periode_tertutup(doc.get("entity_id", ""), rq2t.JENIS_PENDARATAN)   # RQC-T5 — PERIKSA dulu
    if tutup:
        raise RuntimeError(tutup)
    siapa = (actor or {}).get("name", "")
    if not await rq2t.tuntaskan_terima(ret, doc, siapa):   # G6-C — terputus sebelum roll masuk karantina retur
        return
    if not await rq2.land_transit(ret, doc, siapa, raise_on_fail=True):
        raise RuntimeError("Nilai dalam perjalanan belum bisa didaratkan: roll belum tiba di gudang KN atau sedang "
                           "dinilai pengguna lain. Tunggu sebentar lalu coba lagi.")
    from services.return_qc2_flow import refresh_goods_stage
    await refresh_goods_stage(ret["id"])   # pindai yang terputus belum sempat menghitung tahap barangnya


async def _retry_return_transit_loss(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC-T5 — ulang jurnal penghapusan nilai dalam perjalanan roll retur qc2 yang ditandai hilang
    (`return_qc2_transit.post_loss`, idempoten per id transit; baris yang sudah dibalik tidak dijurnal)."""
    from services import return_qc2_transit as rq2t
    await rq2t.post_loss(doc, raise_on_fail=True)


async def _retry_return_transit_reversal(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC-T5 (perbaikan review) — ulang pembalik jurnal pendaratan / penghapusan baris transit yang ikut dibalik bersama
    penyelesaian qc2 (`return_qc2_transit.balik_jurnal`, idempoten: `reverse_document` sekali per jurnal)."""
    from services import return_qc2_transit as rq2t
    await rq2t.balik_jurnal(doc, (actor or {}).get("name", ""),
                            doc.get("reversal_reason") or "Koreksi penyelesaian retur", raise_on_fail=True)


async def _retry_return_manifest(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC-T6 — ulang jurnal biaya kiriman retur ke Rancamalang revisi terkini (`return_manifest_cost.post_cost`,
    idempoten per `<kiriman>:<rev>`); periode diperiksa dulu."""
    from services import return_manifest_cost as rmc
    await rmc.retry_cost(doc, actor)


async def _retry_return_roll_fate_adjust(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC-T8 — ulang jurnal koreksi panjang hasil QC nasib roll retur qc2 (`return_qc2_nasib.post_adjust`, idempoten
    per id nasib)."""
    from services import return_qc2_nasib as nasib
    await nasib.post_adjust(doc, raise_on_fail=True)


async def _retry_return_roll_fate_writeoff(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """RQC-T8 — ulang jurnal hapus-buku roll retur qc2 yang dibuang (`return_qc2_nasib.post_writeoff`, idempoten per
    roll)."""
    from services import return_qc2_nasib as nasib
    await nasib.post_writeoff(doc, raise_on_fail=True)


# ── G7-T (GJ-02, 03, 04, 07) — proses yang berhenti di status antara karena server mati ───────────────────────────────
async def _retry_gaji_terhenti(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.hr_payroll_service import lanjutkan_terhenti
    run = await lanjutkan_terhenti(doc, actor)
    if run.get("gl_status") == "failed":
        raise RuntimeError(run.get("gl_error") or "jurnal gaji gagal")


async def _retry_setoran_gaji(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.hr_remittance_service import lanjutkan_terhenti
    await lanjutkan_terhenti(doc, actor)


async def _retry_batal_kas(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.kas_void_klaim import lanjutkan_batal
    await lanjutkan_batal(doc, actor)


async def _retry_anulir_kas_kecil(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.petty_expense_service import anulir
    niat = doc.get("anulir_niat") or {}
    await anulir(doc["id"], niat.get("alasan") or "Dilanjutkan sesudah terhenti", niat.get("pelaku") or actor)


async def _retry_sisa_uang_muka(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.cash_advance_service import lanjutkan_sisa
    await lanjutkan_sisa(doc, actor)


async def _retry_niat(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import niat
    await niat.lanjutkan(doc["id"], actor)


async def _retry_koreksi_retur_batal(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.koreksi_sesudah_retur import susulkan
    await susulkan(doc["order_id"], actor)


async def _retry_titipan_pesanan(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.ar_receipt_service import tuntaskan_titipan
    await tuntaskan_titipan(doc["id"], actor)


#: Jenis yang hanya punya keadaan "terhenti" (gagalnya dilempar langsung ke layar asal).
_TANPA_GAGAL = {"id": "__tidak_ada__"}


KINDS: Dict[str, Dict[str, Any]] = {
    # PK-20 — jurnal kas lewat pintu `post_cash_durable` (fungsi pribadi `_post_cash_transaction`, bukan `post_*`).
    "cash_transaction": {
        "label": "Transaksi Kas", "collection": "cash_transactions", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "cash_transaction", "posters": (), "retry": _retry_cash},
    "ar_receipt": {
        "label": "Kwitansi AR", "collection": "ar_receipts", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "ar_receipt", "posters": ("post_deposit_only_receipt",), "retry": _retry_ar_receipt},
    "purchase_return": {
        "label": "Retur Beli", "collection": "purchase_returns", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "purchase_return", "posters": ("post_purchase_return",), "retry": _retry_purchase_return},
    "goods_receipt": {
        "label": "Penerimaan Barang (GR)", "collection": "wms_tasks", "failed_query": {"gl_posting.status": "failed"},
        "entity_field": "gl_posting.entity_id", "number_field": "po_number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_posting.status", "error_field": "gl_posting.error", "failed_at_field": "gl_posting.at",
        "doc_type": "grn", "posters": ("post_goods_receipt",), "retry": _retry_goods_receipt},
    "shipment": {
        "label": "Surat Jalan", "collection": "shipments", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "shipment_no", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "shipment",
        "posters": ("post_order_revenue_and_cogs", "post_shipment_revenue", "post_shipment_cogs", "post_sales_order",
                    "post_order_cogs", "post_advance_reclass"),
        "retry": _retry_shipment},
    # CR-T2 — jadwal tagihan surat jalan (bukan jurnal: kait sesudah jurnal pendapatan `shipment_revenue` terbit)
    "shipment_billing": {
        "label": "Jadwal Tagihan Surat Jalan", "collection": "shipments", "failed_query": {"billing_status": "failed"},
        "terhenti": {"billing_status": "pending", "gl_status": {"$in": ["posted", "not_required"]}},
        "entity_field": "entity_id", "number_field": "shipment_no", "amount_field": _NOMINAL_LAMA,
        "status_field": "billing_status", "error_field": "billing_error", "failed_at_field": "billing_failed_at",
        "doc_type": "shipment", "posters": (), "retry": _retry_shipment_billing},
    "contra_bon": {   # PK-05 — jurnal potongan
        "label": "Kontrabon (jurnal potongan)", "collection": "contra_bons", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "contra_bon", "posters": ("post_contra_bon_deduction",), "retry": _retry_contra_bon},
    # PK-06 — jurnal kembar antar-PT, satu baris per SISI (PT) yang gagal; jurnalnya lewat `twin_journal.post_twin`
    # G1-F putaran 2 — `pending` ikut tampil: status sudah berubah tetapi prosesnya mati sebelum jurnalnya terbit. Selagi
    # masih diproses, Ulang ditolak kunci dokumennya (409).
    "interco_transaction": {
        "label": "Transaksi Antar-PT", "collection": "interco_transactions",
        "failed_query": {"gl_status": {"$in": ["failed", "pending"]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "interco_transaction", "posters": (), "retry": _retry_interco_transaction},
    "interco_cancel": {   # jurnal pembalik transaksi antar-PT yang dibatalkan, per sisi
        "label": "Batal Transaksi Antar-PT", "collection": "interco_transactions",
        "failed_query": {"status": "cancelled", "gl_status_batal": {"$in": ["failed", "pending"]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status_batal", "error_field": "gl_error_batal", "failed_at_field": "updated_at",
        "doc_type": "interco_transaction", "posters": (), "retry": _retry_interco_cancel},
    "interco_return": {
        "label": "Retur Antar-PT", "collection": "interco_returns",
        "failed_query": {"gl_status": {"$in": ["failed", "pending"]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "interco_return", "posters": (), "retry": _retry_interco_return},
    "interco_return_cancel": {   # P1-A — jurnal pembalik retur yang dibatalkan sesudah disetujui, per sisi
        "label": "Batal Retur Antar-PT", "collection": "interco_returns",
        "failed_query": {"status": "cancelled", "gl_status_batal": {"$in": ["failed", "pending"]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": _NOMINAL_LAMA,
        "status_field": "gl_status_batal", "error_field": "gl_error_batal", "failed_at_field": "updated_at",
        "doc_type": "interco_return", "posters": (), "retry": _retry_interco_return_cancel},
    "interco_settlement_payer": {
        "label": "Pelunasan Antar-PT (pembayar)", "collection": "interco_settlements",
        "failed_query": {"gl_status_payer": "failed"}, "entity_field": "payer_entity_id", "number_field": "number",
        "terhenti": {"$or": [{"status": "pending"}, {"gl_status_payer": "pending"}]},   # G7-T (KB-09) — juga yang mati sebelum jurnal
        "amount_field": _NOMINAL_LAMA, "status_field": "gl_status_payer", "error_field": "gl_error_payer",
        "failed_at_field": "updated_at", "doc_type": "interco_settlement", "posters": (),
        "retry": _retry_interco_settlement},
    "interco_settlement_payee": {
        "label": "Pelunasan Antar-PT (penerima)", "collection": "interco_settlements",
        "failed_query": {"gl_status_payee": "failed"}, "entity_field": "payee_entity_id", "number_field": "number",
        "amount_field": _NOMINAL_LAMA, "status_field": "gl_status_payee", "error_field": "gl_error_payee",
        "failed_at_field": "updated_at", "doc_type": "interco_settlement", "posters": (),
        "retry": _retry_interco_settlement},
    # PK-30 — jurnal penyesuaian panjang roll antar-PT; nominal & galat milik jurnal penyesuaian, bukan konfirmasi
    "interco_adj": {
        "label": "Penyesuaian Panjang Antar-PT", "collection": "interco_transactions",
        "failed_query": {"gl_status_adj": "failed"}, "entity_field": "entity_id", "number_field": "number",
        "amount_field": "length_adjustment.delta_total", "amount_abs": True, "status_field": "gl_status_adj",
        "error_field": "gl_error_adj", "failed_at_field": "updated_at", "doc_type": "interco_transaction",
        "posters": (), "retry": _retry_interco_adj},
    # ── PK-18 — jenis baru (baris 6–12 tabel spesifikasi) ──
    "credit_note": {
        "label": "Nota Kredit", "collection": "credit_notes", "failed_query": {"gl_status": "failed"},
        # Nota yang dibatalkan sebelum terbit tetap `pending`: tidak ada yang perlu dituntaskan lagi.
        "terhenti": {"gl_status": "pending", "status": {"$ne": "void"}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "gross_amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "credit_note",
        "posters": ("post_sales_return", "post_sales_return_settlement", "post_amendment_credit_note",
                    "post_amendment_debit_note"),
        "retry": _retry_credit_note},
    # G6-B putaran 4 — returnya dibatalkan sesudah harganya dikoreksi; notanya belum menyusul
    "koreksi_retur_batal": {
        "label": "Koreksi Harga Sesudah Retur Batal", "collection": "credit_notes",
        "failed_query": {"status": "void", "koreksi_susulan": "pending"},
        "terhenti": {"status": "void", "koreksi_susulan": "pending"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "gross_amount",
        "status_field": "koreksi_susulan", "error_field": "koreksi_susulan_galat", "failed_at_field": "updated_at",
        "doc_type": "credit_note", "posters": (), "retry": _retry_koreksi_retur_batal},
    # G1-F (UANG-01) — baris buku ditulis sebelum jurnalnya; `pending` ikut tampil karena hanya tersisa bila prosesnya
    # terhenti di antara keduanya.
    "store_credit_redeem": {   # niat ditulis sebelum pesanan pertama berkurang; `pending` = belum tuntas
        "label": "Pemakaian Saldo Pelanggan", "collection": "store_credit_redemptions",
        "failed_query": {"status": "pending"}, "entity_field": "entity_id", "number_field": "number",
        "amount_field": "requested_amount", "status_field": "gl_status", "error_field": "gl_error",
        "failed_at_field": "updated_at", "doc_type": "", "posters": ("post_store_credit_redemption",),
        "retry": _retry_store_credit_redeem},
    "store_credit_adjust": {
        "label": "Penyesuaian Saldo Pelanggan", "collection": "store_credit_ledger",
        "failed_query": {"type": {"$in": ["adjust", "reversal"]}, "gl_status": {"$in": ["failed", "pending"]}},
        "entity_field": "entity_id", "number_field": "customer_name", "amount_field": "amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "", "link": {"view": "customer-credit", "tab": "", "focus_type": "customer"},
        "link_id_field": "customer_id",
        "posters": ("post_store_credit_adjust",), "retry": _retry_store_credit},
    "vendor_bill": {
        "label": "Faktur Pemasok", "collection": "vendor_bills", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "bill_number", "amount_field": "grand_total",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "vendor_bill", "posters": ("post_vendor_bill",), "retry": _retry_vendor_bill},
    # G6-C putaran perbaikan 1 (T2) — kait "bayar dari mutasi ini" (bukan jurnal) gagal sesudah tagihan biaya dari
    # baris mutasi terposting: tagihan `posted` belum dibayar, baris mutasinya belum tertaut.
    "vendor_bill_bayar_mutasi": {
        "label": "Bayar Tagihan dari Mutasi", "collection": "vendor_bills",
        "failed_query": {"dari_mutasi.bayar_status": "failed", "status": {"$in": ["posted", "partial"]}},
        "entity_field": "entity_id", "number_field": "bill_number", "amount_field": "grand_total",
        "status_field": "dari_mutasi.bayar_status", "error_field": "dari_mutasi.bayar_error",
        "failed_at_field": "dari_mutasi.bayar_failed_at", "doc_type": "vendor_bill", "posters": (),
        "retry": _retry_bayar_dari_mutasi},
    # G6-C putaran perbaikan 1 (T6) — kait melahirkan aset dari tagihan biaya berbaris aset (bukan jurnal: jurnal
    # perolehannya = jurnal tagihan) gagal, atau proses mati di antara tulisan `posted` dan lahirnya aset (`pending`).
    "vendor_bill_aset": {
        "label": "Aset dari Tagihan Biaya", "collection": "vendor_bills",
        "failed_query": {"aset_status": {"$in": ["failed", "pending"]}, "status": {"$in": ["posted", "partial", "paid"]}},
        "entity_field": "entity_id", "number_field": "bill_number", "amount_field": "grand_total",
        "status_field": "aset_status", "error_field": "aset_error", "failed_at_field": "aset_failed_at",
        "doc_type": "vendor_bill", "posters": (), "retry": _retry_aset_tagihan},
    "landed_cost": {
        "label": "Landed Cost", "collection": "landed_cost_vouchers", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "voucher_number", "amount_field": "allocated_total",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "landed_cost", "posters": ("post_landed_cost",), "retry": _retry_landed_cost},
    "makloon_step": {
        "label": "Langkah Makloon", "collection": "makloon_orders", "failed_query": {"steps.gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "mko_number", "amount_field": "steps",
        "status_field": "steps.$.gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "makloon_order", "per_step": True,
        "posters": ("post_subcon_issue", "post_subcon_service", "post_subcon_receipt", "reverse_subcon_issue",
                    "post_subcon_service_invoice",   # MP-T4b (K-78) — faktur mitra dicocokkan: GR/IR → hutang
                    "post_subcon_invoice_variance",   # G6-B (O9-2 b) — selisih faktur ke nilai kain / akun selisih
                    "post_makloon_susut_abnormal",   # G6-B (O9-5) — susut di atas toleransi tanpa klaim ke beban
                    "post_subcon_tutup_kiriman"),   # G6-B R1 — langkah per kiriman ditutup: nilai penutup ke roll
        "retry": _retry_makloon_step},
    # P1-A (RP1) — tagihan ongkos perbaikan di mitra: faktur dicocokkan (GR/IR → hutang, selisih), atau hutang lama yang dipindah ke
    # Belum Ditagih saat tagihannya dibuat.
    "repair_order_tagihan": {
        "label": "Tagihan Perbaikan di Mitra", "collection": "repair_orders", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "actual_cost",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "repair_order",
        "posters": ("post_repair_order_reklas",), "retry": _retry_repair_tagihan},
    "cut_waste": {
        "label": "Susut Potong", "collection": "inventory_movements",
        "failed_query": {"movement_type": "cut_waste", "gl_status": "failed"}, "entity_field": "owner_entity_id",
        "number_field": "gl_label", "amount_field": "gl_amount", "status_field": "gl_status",
        "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "",
        "posters": ("post_inventory_writeoff",), "retry": _retry_cut_waste},
    "ar_receipt_void": {
        "label": "Pembatalan Kwitansi", "collection": "ar_receipts", "failed_query": {"void_gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount",
        "status_field": "void_gl_status", "error_field": "void_gl_error", "failed_at_field": "void_gl_failed_at",
        "doc_type": "ar_receipt",
        "posters": ("post_cash_void", "reverse_deposit_only_receipt", "post_advance_reclass_reversal",
                    "reverse_cash_holding"),   # PM-T4 — pembalik jurnal titipan kwitansi yang dibatalkan
        "retry": _retry_receipt_void},
    "fixed_asset": {
        "label": "Aset Tetap", "collection": "fin_fixed_assets", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "acquisition_cost",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "", "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "posters": ("post_asset_acquisition",), "retry": _retry_fixed_asset},
    # ── PK-22 — jurnal gaji (proses tetap `approved` saat gagal; ulang = posting lagi). Void gagal → status kembali
    # (`posted`) dan galat tampil di layar penggajian (`void_gl_status`; butuh alasan, tidak menunggu di panel).
    # PY-T4 — bayar gaji = kas keluar lewat pembuat kas: jurnalnya yang gagal tampil sebagai Transaksi Kas; ulangnya
    # menyelesaikan proses (`_retry_cash` → `hr_payroll_pay.selesaikan_dari_kas`).
    "payroll_run": {
        "label": "Penggajian", "collection": "hr_payroll_runs",
        "failed_query": {"gl_status": "failed", "status": "approved"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "totals.net",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "payroll_run", "posters": ("post_payroll_run", "post_incentive_accrual"),
        "retry": _retry_payroll_run},
    # ── KM-T4 — Lembar Insentif disahkan di PT bermode `sheet` (gagal → tetap `approved`, ulang = masukan + jurnal) dan
    #    tagihan insentif antar-PT (jurnal PT tertagih lewat `twin_journal.post_twin`, pelunasan, pembalik anulir) ──
    "incentive_sheet": {
        "label": "Lembar Insentif", "collection": "incentive_sheets",
        "failed_query": {"gl_status": "failed", "status": {"$in": ["approved", "paid"]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "totals.amount", "amount_abs": True,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "incentive-sheets", "tab": "", "focus_type": "incentive_sheet"},
        "posters": ("post_incentive_sheet",), "retry": _retry_incentive_sheet},
    "interco_incentive_charge": {
        "label": "Tagihan Insentif Antar-PT", "collection": "interco_charges",
        "failed_query": {"$or": [{"gl_status": "failed"}, {"gl_status_settle_payer": "failed"},
                                 {"gl_status_settle_payee": "failed"}, {"void_gl_status": "failed"}]},
        "entity_field": "to_entity_id", "number_field": "number", "amount_field": "amount", "amount_abs": True,
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "interco", "tab": "loans", "focus_type": "interco_charge"},
        "posters": (), "retry": _retry_interco_incentive_charge},
    # ── PK-24 — pertanggungjawaban kas kecil (LPJ) yang disetujui; jurnal beban per kategori / Cr uang muka ──
    "petty_cash_settlement": {
        "label": "Pertanggungjawaban Kas Kecil (LPJ)", "collection": "cash_advance_settlements",
        "failed_query": {"gl_status": "failed"},
        "terhenti": {"status": "approved", "gl_status": {"$in": ["pending", "posted"]}},   # G7-T (GJ-07)
        "entity_field": "entity_id", "number_field": "number",
        "amount_field": "total_pengeluaran", "status_field": "gl_status", "error_field": "gl_error",
        "failed_at_field": "gl_failed_at", "doc_type": "cash_settlement",
        "posters": ("post_petty_cash_settlement",), "retry": _retry_petty_cash_settlement},
    # ── G5-C (KK-1) — klaim reimbursement karyawan disetujui; jurnal beban per kategori / Cr hutang reimburse ──
    "reimbursement_claim": {
        "label": "Klaim Reimbursement Karyawan", "collection": "reimbursement_claims",
        "failed_query": {"status": "disetujui", "gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "number", "amount_field": "total", "status_field": "gl_status", "error_field": "gl_error",
        "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "petty-cash", "tab": "", "focus_type": "reimbursement_claim"},
        "posters": ("post_reimbursement_claim",), "retry": _retry_reimbursement_claim},
    # G5-C R2 (N3) — Anulir klaim: masukan gaji dibatalkan dulu, lalu jurnal pembalik tahan-gagal; gagal → di sini.
    "reimbursement_claim_anulir": {
        "label": "Anulir Klaim Reimbursement", "collection": "reimbursement_claims",
        # G5-C R3 (R2-n1) — juga `pending` TANPA klaim dokumen: proses Anulir mati di antara NIAT dan jurnal pembalik
        # (yang masih memegang `saga_lock` sedang diproses, bukan gagal).
        "failed_query": {"status": "dianulir", "$or": [{"anulir_gl_status": "failed"},
                                                       {"anulir_gl_status": "pending", "saga_lock": {"$exists": False}}]},
        "entity_field": "entity_id",
        "number_field": "number", "amount_field": "total", "status_field": "anulir_gl_status",
        "error_field": "anulir_gl_error", "failed_at_field": "anulir_gl_failed_at", "doc_type": "",
        "link": {"view": "petty-cash", "tab": "", "focus_type": "reimbursement_claim"},
        "posters": ("post_reimbursement_claim_reversal",), "retry": _retry_reimbursement_claim_anulir},
    # ── PK-23 — penyusutan per (aset, periode) dan pelepasan aset ──
    "asset_depreciation": {
        "label": "Penyusutan Aset", "collection": "fin_depreciation_entries", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "gl_label", "amount_field": "amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "", "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "link_id_field": "asset_id", "posters": ("post_depreciation",), "retry": _retry_asset_depreciation},
    # Jurnal pelepasan gagal → status aset DIKEMBALIKAN (409 di layar). Baris panel hanya untuk pelepasan yang macet
    # di `disposing` (pengembalian status tidak sempat ditulis); ulang = selesaikan pelepasan dari niatnya.
    "fixed_asset_disposal": {
        "label": "Pelepasan Aset", "collection": "fin_fixed_assets",
        # G6-C putaran perbaikan 1 (T9) — juga kas hasil yang sudah lahir tanpa jurnal (proses mati sebelum jurnal):
        # Lepas baru tidak mengambil alih niat berefek, jadi penyelesaiannya di sini.
        "failed_query": {"status": "disposing", "$or": [{"disposal_gl_status": "failed"},
                                                        {"disposal_intent.cash_txn_id": {"$nin": [None, ""]}}]},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "book_value",
        "status_field": "disposal_gl_status", "error_field": "disposal_gl_error",
        "failed_at_field": "disposal_gl_failed_at", "doc_type": "",
        "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "posters": ("post_asset_disposal",), "retry": _retry_fixed_asset_disposal},
    # Pindah antar-PT: jurnal kembar lewat `twin_journal.post_twin` (PK-06). Sisi pengirim di aset lama
    # (`gl_status_transfer`); sisi penerima = jurnal perolehan aset pengganti (jenis `fixed_asset`). Pembayaran: satu
    # baris per sisi (pembayar = PT penerima aset, penerima uang = PT pengirim).
    "fixed_asset_transfer": {
        "label": "Pindah Aset Antar-PT", "collection": "fin_fixed_assets",
        "failed_query": {"gl_status_transfer": "failed"}, "entity_field": "entity_id", "number_field": "number",
        "amount_field": "transfer.intent.plan.price", "status_field": "gl_status_transfer",
        "error_field": "gl_error_transfer", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "posters": (), "retry": _retry_fixed_asset_transfer},
    "fixed_asset_settle_payer": {
        "label": "Bayar Pindah Aset (pembayar)", "collection": "fin_fixed_assets",
        "failed_query": {"gl_status_settle_payer": "failed"}, "entity_field": "transfer.to_entity_id",
        "number_field": "number", "amount_field": "transfer.price", "status_field": "gl_status_settle_payer",
        "error_field": "gl_error_settle_payer", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "posters": (), "retry": _retry_fixed_asset_settlement},
    "fixed_asset_settle_payee": {
        "label": "Bayar Pindah Aset (penerima)", "collection": "fin_fixed_assets",
        "failed_query": {"gl_status_settle_payee": "failed"}, "entity_field": "transfer.from_entity_id",
        "number_field": "number", "amount_field": "transfer.price", "status_field": "gl_status_settle_payee",
        "error_field": "gl_error_settle_payee", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "fixed-assets", "tab": "", "focus_type": "fixed_asset"},
        "posters": (), "retry": _retry_fixed_asset_settlement},
    # ── PK-19 — keputusan selisih bayar: jurnal keputusan (`gl_status`) dan pembaliknya (`reversal_gl_status`) ──
    "payment_variance": {
        "label": "Keputusan Selisih Bayar", "collection": "payment_variance_decisions",
        "failed_query": {"$or": [{"gl_status": "failed"}, {"reversal_gl_status": "failed"}]},
        "terhenti": {"$or": [{"gl_status": "pending"}, {"reversal_gl_status": "pending"},   # G7-T3 — juga yang tanpa jurnal
                             {"side": "ap", "status": "pending", "gl_status": {"$ne": "failed"}}]},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "payment_variance",
        "posters": ("post_variance_writeoff", "post_variance_reallocation", "post_ap_variance_writeoff",
                    "post_variance_reversal"),
        "retry": _retry_payment_variance},
    # ── PK-28 — kliring sisa GR/IR: satu baris panel per unsur `grir_clearings[]` yang gagal ──
    "grir_clearing": {
        "label": "Kliring GR/IR", "collection": "purchase_orders", "failed_query": {"grir_clearings.gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "po_number", "amount_field": "grir_clearings",
        "status_field": "grir_clearings.$.gl_status", "error_field": "gl_error", "failed_at_field": "updated_at",
        "doc_type": "purchase_order", "per_step": True, "items_field": "grir_clearings",
        "item_amount": grir_clearing_amount, "item_label": "kliring",
        "posters": ("post_grir_clearing",), "retry": _retry_grir_clearing},
    # ── PK-25 — penyelesaian kasus keuangan: jurnal kasus (dan jurnal kembar salah PT) gagal → kasus tetap terbuka,
    #    niat `pending`; ulang = lanjutkan penyelesaian dengan isi niat yang tersimpan ──
    "finance_case": {
        "label": "Kasus Keuangan", "collection": "finance_cases", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": ("resolution_intent.payload.amount",
                                                                               "amount"),
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "finance_case", "posters": ("post_finance_case",), "retry": _retry_finance_case,
        # G7-T3 — prosesnya mati sesudah niatnya tersimpan; yang ditolak atau jurnalnya gagal menunggu orang.
        "terhenti": {"resolution_intent.status": "pending", "gl_status": {"$ne": "failed"}}},
    # ── PM-T4 — titipan tunai sales (jurnal titipan) dan setorannya (jurnal kas lewat pembuat kas satu pintu) ──
    "cash_holding": {
        "label": "Titipan Tunai Sales", "collection": "cash_holdings", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "cash-holdings", "tab": "", "focus_type": "cash_holding"},
        "posters": ("post_cash_holding",), "retry": _retry_cash_holding},
    "cash_deposit": {
        "label": "Setoran Titipan Tunai", "collection": "cash_deposits", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "cash-holdings", "tab": "", "focus_type": "cash_deposit"},
        "posters": (), "retry": _retry_cash_deposit},
    # ── Kas & Bank 1 (Tugas 3) — jurnal pindah saldo kas per PT yang gagal SESUDAH PT menyala (usulan `memproses`);
    #    ulang = teruskan persetujuan dari niat tersimpan. Tautan ke layar Kas & Bank › Akun per rekening (Tugas 6). ──
    "pindah_saldo_kas": {
        "label": "Pindah Saldo Kas per Rekening", "collection": "cash_account_cutovers",
        "failed_query": {"gl_status": "failed", "status": "memproses"}, "entity_field": "entity_id",
        "number_field": "label", "amount_field": "total_dipindah", "status_field": "gl_status",
        "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "kas-per-rekening", "tab": "", "focus_type": "cash_account_cutover"},
        "posters": ("post_pindah_saldo_kas",), "retry": _retry_pindah_saldo_kas},
    # ── Kas & Bank 4 (Tugas 3) — pindah saldo uang muka pemasok yang berhenti SESUDAH jurnal reklasnya terbit (usulan
    #    `memproses`, `susulan_gl_status: failed` = langkah lanjutan gagal: penanda PT atau jurnal susulan; jurnal reklas
    #    yang gagal tanpa terbit mengembalikan usulan ke `menunggu`, bukan ke sini); ulang = teruskan persetujuan.
    #    Tautan ke layar Kas & Bank › Pindah saldo uang muka pemasok (Tugas 4b). ──
    "pindah_uang_muka_pemasok": {
        "label": "Pindah Saldo Uang Muka Pemasok", "collection": "supplier_advance_cutovers",
        "failed_query": {"susulan_gl_status": "failed", "status": "memproses"}, "entity_field": "entity_id",
        "number_field": "label", "amount_field": "total", "status_field": "susulan_gl_status",
        "error_field": "susulan_gl_error", "failed_at_field": "susulan_gl_failed_at", "doc_type": "",
        "link": {"view": "uang-muka-pemasok", "tab": "", "focus_type": "supplier_advance_cutover"},
        "posters": ("post_pindah_uang_muka_pemasok",), "retry": _retry_pindah_uang_muka_pemasok},
    # ── Kas & Bank 1 (Tugas 4) — Pindah Dana dibatalkan, jurnal pembalik salah satu kasnya gagal (dokumen `batal`,
    #    `batal_gl_status: failed`); ulang = teruskan pembalik kas yang tersisa. Jurnal kas Pindah Dana yang gagal saat
    #    terbit tampil sebagai Transaksi Kas biasa (`_retry_cash` ikut menyegarkan ringkasan dokumennya). Layar
    #    Kas & Bank › Pindah Dana menyusul (Tugas 6). ──
    "fund_transfer_cancel": {
        "label": "Pembatalan Pindah Dana", "collection": "fund_transfers",
        "failed_query": {"status": "batal", "batal_gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "number", "amount_field": "nominal", "status_field": "batal_gl_status",
        "error_field": "batal_gl_error", "failed_at_field": "batal_gl_failed_at", "doc_type": "",
        "link": {"view": "fund-transfers", "tab": "", "focus_type": "fund_transfer"},
        "posters": (), "retry": _retry_fund_transfer_cancel},
    # ── Kas & Bank 3 (tinjauan akhir Important 2) — opname kas dibatalkan, jurnal pembalik kas penyesuaiannya gagal
    #    (opname `batal`, `batal_gl_status: failed`); ulang = teruskan pembalik kas yang tersisa. Jurnal kas penyesuaian
    #    yang gagal saat Setujui tampil sebagai Transaksi Kas biasa (`cash_transaction`). Tautan = Jejak Dokumen
    #    `cash_count` (layar Kas & Bank › Opname Kas). ──
    # ── G5-B (E7 + VB-4) — pemakaian uang muka pemasok (potongan saat bayar tagihan / faktur jasa makloon, jaminan
    #    hangus); ulang = `uang_muka_pemakaian_service.retry` (satu jurnal per pemakaian). Kas kembali = Transaksi Kas. ──
    "uang_muka_pemakaian": {
        "label": "Pemakaian Uang Muka Pemasok", "collection": "uang_muka_pemakaian",
        "failed_query": {"gl_status": "failed", "status": "diterapkan"}, "entity_field": "entity_id",
        "number_field": "dokumen_nomor", "amount_field": "nominal", "status_field": "gl_status",
        "error_field": "gl_error", "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "ap-by-supplier", "tab": "", "focus_type": "uang_muka_pemakaian"},
        # G5-B putaran 1 (butir 2) — pembalik potongan yang dibatalkan (`batalkan_potongan`, `balik_gl_status`): gagal =
        # 409 tanpa perubahan di pintu batal (diulang dari sana), jadi tidak menunggu di panel ini.
        "posters": ("post_uang_muka_pemakaian", "reverse_uang_muka_pemakaian"), "retry": _retry_uang_muka_pemakaian},
    # G5-B putaran 2 (NB-R2b) — pembalik potongan uang muka yang sudah BATAL tetapi jurnal potongannya masih hidup tanpa
    # pembalik (jurnal terbit belakangan lewat ulang Posting Gagal, atau pembaliknya gagal/tertahan): ulang = satu pembalik.
    "uang_muka_pemakaian_balik": {
        "label": "Pembalik Potongan Uang Muka Pemasok", "collection": "uang_muka_pemakaian",
        "failed_query": {"status": "batal", "balik_gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "dokumen_nomor", "amount_field": "nominal", "status_field": "balik_gl_status",
        "error_field": "balik_gl_error", "failed_at_field": "balik_gl_failed_at", "doc_type": "",
        "link": {"view": "ap-by-supplier", "tab": "", "focus_type": "uang_muka_pemakaian"},
        "posters": (), "retry": _retry_uang_muka_pemakaian_balik},
    "cash_count_cancel": {
        "label": "Pembatalan Opname Kas", "collection": "cash_counts",
        "failed_query": {"status": "batal", "batal_gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "number", "amount_field": "selisih_nominal", "status_field": "batal_gl_status",
        "error_field": "batal_gl_error", "failed_at_field": "batal_gl_failed_at", "doc_type": "cash_count",
        "posters": (), "retry": _retry_cash_count_cancel},
    # ── BSK (Barang BS, spec §7.2/§10) — penurunan nilai roll yang turun mutu (`services/bs_nilai.py`): jurnal gagal
    #    (periode tertutup pada jalur kait, akun nonaktif) → ulang meneruskan dari langkah tercatat. ──
    # GRG-BSK-FIX (review akhir, I2) — juga dokumen yang berhenti SESUDAH EFEK (nilai roll sudah turun, `efek_pada`
    # tercatat) tetapi belum selesai (proses mati sebelum/di jurnal): tanpa ini persediaan ≠ buku besar diam-diam.
    "bs_penurunan_nilai": {
        "label": "Penurunan nilai BS", "collection": "bs_penurunan_nilai",
        "failed_query": {"$or": [{"gl_status": "failed"}, {"status": "pending", "efek_pada": {"$exists": True}}]},
        "entity_field": "entity_id", "number_field": "roll_no", "amount_field": "selisih",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "bs_penurunan_nilai", "posters": ("post_bs_penurunan_mutu",), "retry": _retry_bs_penurunan_nilai},
    # ── GUDANG-1 (U08) — harga pokok roll stok awal yang menyusul (`services/harga_pokok_roll.py`): jurnal gagal, atau proses mati sesudah
    #    niatnya tercatat; ulang = teruskan dari langkah tercatat. Pembatalannya baris sendiri. ──
    "pengisian_harga_pokok": {
        "label": "Harga pokok stok awal", "collection": "pengisian_harga_pokok", "failed_query": {"status": "proses", "gl_status": "failed"},
        "terhenti": {"status": "proses", "gl_status": {"$ne": "failed"}}, "entity_field": "entity_id", "number_field": "nama",
        "amount_field": "nilai", "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "pengisian_harga_pokok", "posters": ("post_harga_pokok_awal",), "retry": _retry_pengisian_harga_pokok},
    "pengisian_harga_pokok_batal": {
        "label": "Pembatalan harga pokok stok awal", "collection": "pengisian_harga_pokok",
        "failed_query": {"status": "membatalkan", "batal_gl_status": "failed"},
        "terhenti": {"status": "membatalkan", "batal_gl_status": {"$ne": "failed"}}, "entity_field": "entity_id", "number_field": "nama",
        "amount_field": "batal.nilai", "status_field": "batal_gl_status", "error_field": "batal_gl_error",
        "failed_at_field": "batal_gl_failed_at", "doc_type": "pengisian_harga_pokok", "posters": (), "retry": _retry_pengisian_harga_pokok},
    # ── BSK (spec §9/§10) — penghapusan BS disetujui yang belum selesai (`services/bs_penghapusan.py`): jurnal
    #    gagal, atau proses mati di langkah mana pun sesudah Setujui (juga sesudah jurnal terbit, `posted` tetapi
    #    belum `selesai`); ulang = teruskan sisa barang lalu satu jurnal per dokumen, lalu selesai. ──
    "bs_penghapusan": {
        "label": "Penghapusan BS", "collection": "bs_penghapusan",
        "failed_query": {"status": "disetujui"},
        "terhenti": {"status": "disetujui", "gl_status": {"$ne": "failed"}},   # G7-T — baris tanpa galat diberi alasan
        "entity_field": "entity_id", "number_field": "number", "amount_field": "total_nilai",
        "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "bs_penghapusan", "posters": ("post_bs_penghapusan",), "retry": _retry_bs_penghapusan},
    # ── RQC (retur QC dua tahap, spec §6.2/§7) — buku pembantu akun Persediaan Retur Dalam Perjalanan: roll retur qc2 yang
    #    dinota-kredit sebelum tiba di gudang KN; jurnal pendaratan saat roll tiba gagal → baris panel. Ulang =
    #    `return_qc2_stock.land_transit` (idempoten per id transit). Tautan = retur asalnya. ──
    # RQC-T5 — juga baris `open` berpenanda gagal (roll diterima saat periode tertutup: nilai & jurnal ditunda); baris yang
    #    sudah dibalik (`reversed`) / hilang bukan lagi urusan pendaratan.
    # G6-C — juga penerimaan yang terputus di tengah: `pending` ditulis sebelum stok & nilainya dikerjakan
    #    (`return_qc2_stock.penanda_mulai`); `landed` tanpa penanda = terputus sebelum penanda itu ada.
    "return_transit_value": {
        "label": "Retur Tiba di Gudang (Persediaan Dalam Perjalanan)", "collection": "return_transit_values",
        "failed_query": {"gl_status": "failed", "status": {"$in": ["open", "landed"]}},
        "terhenti": {"$or": [{"gl_status": "pending", "status": {"$in": ["open", "landed"]}},
                             {"gl_status": {"$in": ["", None]}, "status": "landed"}]},
        "entity_field": "entity_id", "number_field": "return_number",
        "amount_field": "amount", "status_field": "gl_status", "error_field": "gl_error",
        "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "", "focus_type": "sales_return"}, "link_id_field": "return_id",
        "posters": ("post_return_transit_landing",), "retry": _retry_return_transit_value},
    # ── RQC-T5 (spec §5.5(5), §7) — roll retur qc2 ditandai hilang: jurnal penghapusan nilai dalam perjalanan gagal →
    #    baris panel (`loss_gl_status`). Ulang = `return_qc2_transit.post_loss` (idempoten per id transit). ──
    "return_transit_loss": {
        "label": "Retur Hilang di Perjalanan (Penghapusan Persediaan)", "collection": "return_transit_values",
        "failed_query": {"status": "lost", "loss_gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "return_number", "amount_field": "amount", "status_field": "loss_gl_status",
        "error_field": "loss_gl_error", "failed_at_field": "loss_gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "", "focus_type": "sales_return"}, "link_id_field": "return_id",
        "posters": ("post_return_transit_loss",), "retry": _retry_return_transit_loss},
    # ── RQC-T5 (perbaikan review) — penyelesaian qc2 dibalik: pembalik jurnal pendaratan / penghapusan baris transitnya
    #    gagal → baris panel (`reversal_gl_status`); pembalikan penyelesaian tetap selesai (kunci saga dilepas). ──
    "return_transit_reversal": {
        "label": "Pembalik Retur Dalam Perjalanan (Penyelesaian Dibalik)", "collection": "return_transit_values",
        "failed_query": {"status": "reversed", "reversal_gl_status": "failed"}, "entity_field": "entity_id",
        "number_field": "return_number", "amount_field": "amount", "status_field": "reversal_gl_status",
        "error_field": "reversal_gl_error", "failed_at_field": "reversal_gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "", "focus_type": "sales_return"}, "link_id_field": "return_id",
        "posters": (), "retry": _retry_return_transit_reversal},
    # ── RQC-T6 (spec §5.5(4), §7) — biaya kiriman retur ke Rancamalang (manifes `KRT-`): jurnal revisi biaya terkini gagal →
    #    baris panel. Ulang = `return_manifest_cost.retry_cost` (idempoten per `<kiriman>:<rev>`). ──
    "return_manifest": {
        "label": "Biaya Kiriman Retur ke Rancamalang", "collection": "return_manifests",
        "failed_query": {"gl_status": "failed"}, "entity_field": "entity_id", "number_field": "number",
        "amount_field": "cost.amount", "status_field": "gl_status", "error_field": "gl_error",
        "failed_at_field": "gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "kiriman", "focus_type": "return_manifest"},
        "posters": ("post_return_manifest_cost",), "retry": _retry_return_manifest},
    # ── RQC-T8 (spec §5.5(7), §7) — nasib barang retur qc2 (`return_roll_fates`): jurnal koreksi panjang hasil QC
    #    (`adjust_gl_status`) / hapus-buku roll yang dibuang (`writeoff_gl_status`) gagal → baris panel. Ulang =
    #    `return_qc2_nasib.post_adjust` / `post_writeoff` (idempoten per id nasib / roll). Tautan = retur asalnya. ──
    "return_roll_fate_adjust": {
        "label": "Koreksi Panjang Hasil QC Retur", "collection": "return_roll_fates",
        "failed_query": {"adjust_gl_status": "failed"}, "entity_field": "entity_id", "number_field": "label",
        "amount_field": "adjust_amount", "status_field": "adjust_gl_status", "error_field": "adjust_gl_error",
        "failed_at_field": "adjust_gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "", "focus_type": "sales_return"}, "link_id_field": "return_id",
        "posters": ("post_return_qc_qty_adjust",), "retry": _retry_return_roll_fate_adjust},
    "return_roll_fate_writeoff": {
        "label": "Hapus-Buku Roll Retur Dibuang (Nasib QC)", "collection": "return_roll_fates",
        "failed_query": {"writeoff_gl_status": "failed"}, "entity_field": "entity_id", "number_field": "label",
        "amount_field": "writeoff_amount", "status_field": "writeoff_gl_status", "error_field": "writeoff_gl_error",
        "failed_at_field": "writeoff_gl_failed_at", "doc_type": "",
        "link": {"view": "returns", "tab": "", "focus_type": "sales_return"}, "link_id_field": "return_id",
        "posters": ("post_inventory_writeoff",), "retry": _retry_return_roll_fate_writeoff},
    # ── ADAPTASI P4 — Ubah data roll (`roll_corrections`) di PT bermode adaptasi MATI: jurnal selisih qty (akun opname)
    #    lewat `post_durable`; gagal → baris panel, ulang dari rencana tersimpan `gl_plan` (idempoten per source_id).
    #    `posters` kosong: `post_cycle_count_variance` tetap di garis dasar `fungsi` (pemanggil opname masih telanjang).
    "roll_correction": {
        "label": "Koreksi Data Roll", "collection": "roll_corrections", "failed_query": {"gl_status": "failed"},
        "terhenti": {"$or": [{"gl_status": "pending"}, {"status": "processing", "lanjut": True}]},   # G7-T (KB-15)
        "entity_field": "entity_id", "number_field": "number", "amount_field": "gl_plan.amount_signed",
        "amount_abs": True, "status_field": "gl_status", "error_field": "gl_error", "failed_at_field": "gl_failed_at",
        "doc_type": "", "posters": (), "retry": _retry_roll_correction},
    # ── G7-T — proses yang berhenti di status ANTARA karena server mati (bukan jurnal gagal); ulang = lanjutkan ──
    "niat_transaksi": {   # kwitansi, pesanan, dan dokumen lain yang lahir lewat `services/niat.py`
        "label": "Proses Terhenti", "collection": "niat_transaksi", "failed_query": {"gl_status": "failed"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount", "status_field": "gl_status",
        "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "", "posters": (),
        "retry": _retry_niat},
    "payroll_terhenti": {
        "label": "Proses Penggajian Terhenti", "collection": "hr_payroll_runs", "failed_query": _TANPA_GAGAL,
        "terhenti": {"$or": [{"status": {"$in": ["posting", "paying", "voiding"]}},
                             {"proses_berjalan": {"$exists": True}}, {"recalc_claim": {"$exists": True}}]},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "totals.net", "status_field": "status",
        "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "payroll_run", "posters": (),
        "retry": _retry_gaji_terhenti},
    "statutory_remittance": {
        "label": "Setoran BPJS/PPh 21 Terhenti", "collection": "hr_statutory_remittances", "failed_query": _TANPA_GAGAL,
        "terhenti": {"status": {"$in": ["pending", "voiding"]}, "gl_status": {"$ne": "failed"}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount", "status_field": "status",
        "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "hr-payroll-remittances", "tab": "", "focus_type": "statutory_remittance"}, "posters": (),
        "retry": _retry_setoran_gaji},
    "cash_void": {
        "label": "Pembatalan Kas Terhenti", "collection": "cash_transactions", "failed_query": _TANPA_GAGAL,
        "terhenti": {"voiding": True, "voiding_dokumen": {"$in": [None, ""]}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount",
        "status_field": "void_gl_status", "error_field": "void_gl_error", "failed_at_field": "updated_at",
        "doc_type": "cash_transaction", "posters": (), "retry": _retry_batal_kas},
    "petty_expense_void": {
        "label": "Anulir Pengeluaran Kas Kecil Terhenti", "collection": "petty_expenses", "failed_query": _TANPA_GAGAL,
        "terhenti": {"status": "dicatat", "anulir_niat": {"$exists": True}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "amount", "status_field": "status",
        "error_field": "gl_error", "failed_at_field": "updated_at", "doc_type": "",
        "link": {"view": "petty-cash", "tab": "", "focus_type": "petty_expense"}, "posters": (),
        "retry": _retry_anulir_kas_kecil},
    "cash_advance_return": {
        "label": "Pengembalian Sisa Uang Muka Terhenti", "collection": "cash_advance_settlements",
        "failed_query": _TANPA_GAGAL, "terhenti": {"sisa_dikembalikan.status": "returning"},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "sisa_dikembalikan.amount",
        "status_field": "sisa_dikembalikan.status", "error_field": "sisa_dikembalikan.last_error",
        "failed_at_field": "updated_at", "doc_type": "cash_settlement", "posters": (), "retry": _retry_sisa_uang_muka},
    # P1-F (R1-10) — pesanan batal, kedaluwarsa, atau sisanya ditutup; selama kuncinya masih ada, diteruskan lewat kuncinya.
    "titipan_pesanan": {
        "label": "Uang Muka Pesanan Belum Masuk Titipan", "collection": "sales_orders", "failed_query": _TANPA_GAGAL,
        "terhenti": {"advance_to_deposit.deposit_done": False, "saga_lock": {"$exists": False}},
        "entity_field": "entity_id", "number_field": "number", "amount_field": "advance_to_deposit.amount",
        "status_field": "advance_to_deposit.status", "error_field": "advance_to_deposit.error",
        "failed_at_field": "advance_to_deposit.at", "doc_type": "sales_order", "posters": (), "retry": _retry_titipan_pesanan},
}

LABELS: Dict[str, str] = {k: v["label"] for k, v in KINDS.items()}


# ── Pembaca yang dipakai router ──────────────────────────────────────────────────────────────────────────────────────
def _amount(spec: Dict[str, Any], doc: Dict[str, Any]) -> float:
    fields = spec["amount_field"]
    for f in (fields if isinstance(fields, tuple) else (fields,)):
        v = pick(doc, f)
        if v:
            try:
                n = float(v)
            except (TypeError, ValueError):
                continue
            return abs(n) if spec.get("amount_abs") else n
    return 0.0


def _link(spec: Dict[str, Any], doc: Dict[str, Any], number: str) -> Dict[str, Any]:
    from services import doc_refs_service as _refs
    if spec.get("doc_type") in _refs.DOC_TYPES:
        link = _refs.link_of(spec["doc_type"], doc)
        link["number"] = link.get("number") or number
        return link
    if spec.get("link"):   # `link_id_field` (PK-23): id dokumen tujuan bila beda dari dokumen gagalnya
        return {**spec["link"], "focus_id": pick(doc, spec.get("link_id_field") or "id") or doc["id"], "number": number}
    return {}


#: Baris tanpa galat yang statusnya masih `pending`: prosesnya mati di tengah, bukan ditolak.
PESAN_TERHENTI = "Prosesnya terhenti di tengah jalan. Tekan Lanjutkan untuk menuntaskannya."
#: Waktu tulisan terakhir dokumen (mutasi persediaan memakai `timestamp`).
FIELD_WAKTU = ("updated_at", "created_at", "timestamp")


def _jadi_pending(q: Any) -> Any:
    if isinstance(q, dict):
        return {k: _jadi_pending(v) for k, v in q.items()}
    if isinstance(q, list):
        return [_jadi_pending(v) for v in q]
    return "pending" if q == "failed" else q


def terhenti(kind: str) -> Dict[str, Any]:
    """G7-T (GJ-05, KB-09) — dokumen jenis ini yang berhenti di status antara lebih lama dari `niat.BASI_MENIT`: prosesnya
    mati, jadi tidak pernah sempat menulis "gagal"."""
    from services.niat import batas_basi
    basi = batas_basi()
    return {"$and": [menunggu(kind), {f: {"$not": {"$gt": basi}} for f in FIELD_WAKTU}]}


def menunggu(kind: str) -> Dict[str, Any]:
    """Dokumen jenis ini di status antara, berapa pun umurnya (masih berjalan atau terhenti)."""
    return KINDS[kind].get("terhenti") or _jadi_pending(KINDS[kind]["failed_query"])


def panel_query(kind: str) -> Dict[str, Any]:
    """Saringan panel: jurnal gagal ATAU proses terhenti."""
    return {"$or": [KINDS[kind]["failed_query"], terhenti(kind)]}


def sesudah(kind: str, waktu: str) -> Dict[str, Any]:
    return {"$or": [{f: {"$gt": waktu}} for f in FIELD_WAKTU]}


#: Status unsur larik (jenis `per_step`) yang berbaris di panel.
_UNSUR_TAMPIL = ("failed", "pending")


def rows_of(kind: str, doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris panel untuk dokumen gagal `doc` jenis `kind` (`02` L8: `link` = tujuan tautan dokumennya). Jenis
    `per_step`: satu baris per langkah yang gagal, id baris `<id dokumen>:<seq>`."""
    from services.niat import PEMBATAL_NIAT, PESAN_BATAL
    spec = KINDS[kind]
    number = pick(doc, spec["number_field"]) or doc.get("number") or doc["id"]
    base = {"kind": kind, "kind_label": spec["label"], "entity_id": pick(doc, spec["entity_field"]) or "",
            "updated_at": doc.get("updated_at") or doc.get("created_at") or "", "link": _link(spec, doc, number)}
    if spec.get("per_step"):
        amount_of, unsur = spec.get("item_amount") or makloon_step_panel_amount, spec.get("item_label") or "langkah"
        muda = not _basi(doc)   # langkah yang jurnalnya sedang diterbitkan belum terhenti
        return [{**base, "id": f"{doc['id']}:{st.get('seq')}", "number": f"{number} · {unsur} {st.get('seq')}",
                 "amount": amount_of(st), "terhenti": st.get("gl_status") == "pending",
                 "error": st.get("gl_error") or (PESAN_TERHENTI if st.get("gl_status") == "pending" else ""),
                 "failed_at": st.get("gl_failed_at") or base["updated_at"]}
                for st in doc.get(_items_field(spec)) or []
                if st.get("gl_status") == "failed" or (st.get("gl_status") == "pending" and not muda)]
    berhenti = _cocok(spec.get("terhenti"), doc) or "pending" in (pick(doc, spec["status_field"]), doc.get("status"))
    galat = pick(doc, spec["error_field"]) or ""
    if not berhenti:
        galat = galat or doc.get("gl_error") or doc.get("reversal_gl_error") or ""
    dobel = bool(doc.get("dobel_dengan"))   # G7-T — menunggu orang: uang yang sama sudah tercatat di dokumen lain
    return [{**base, "id": doc["id"], "number": number, "amount": _amount(spec, doc), "terhenti": berhenti, "dobel": dobel,
             "bisa_batal": kind == "niat_transaksi" and doc.get("jenis") in PEMBATAL_NIAT,
             **({"pesan_batal": PESAN_BATAL[doc["jenis"]]} if kind == "niat_transaksi" and doc.get("jenis") in PESAN_BATAL else {}),
             "error": galat or (PESAN_TERHENTI if berhenti else ""),
             "failed_at": pick(doc, spec["failed_at_field"]) or base["updated_at"]}]


def _cocok(q: Optional[Dict[str, Any]], doc: Dict[str, Any]) -> bool:
    """Saringan `terhenti` jenis ini terhadap dokumen yang sudah dibaca (nilai tetap, `$in`, `$ne`, `$exists`,
    `$or`)."""
    def nilai(f: str, v: Any) -> bool:
        ada = pick(doc, f)
        if not isinstance(v, dict):
            return ada == v
        return (ada in v["$in"] if "$in" in v else ada != v["$ne"] if "$ne" in v else (ada is not None) == v["$exists"])
    return bool(q) and all(any(_cocok(x, doc) for x in v) if f == "$or" else nilai(f, v) for f, v in q.items())


def _basi(doc: Dict[str, Any]) -> bool:
    from services.niat import batas_basi
    return not any(str(doc.get(f) or "") > batas_basi() for f in FIELD_WAKTU)


def lookup(kind: str, row_id: str) -> Dict[str, Any]:
    """Saringan dokumen untuk id baris panel (jenis `per_step`: `<id>:<seq>` → langkah itu yang gagal)."""
    if KINDS[kind].get("per_step"):
        doc_id, _, seq = str(row_id).rpartition(":")
        if not doc_id or not seq.isdigit():
            return {"id": "__tidak_ada__"}
        return {"id": doc_id, _items_field(KINDS[kind]): {"$elemMatch": {"seq": int(seq), "gl_status": {"$in": list(_UNSUR_TAMPIL)}}}}
    return {"id": row_id}


def _items_field(spec: Dict[str, Any]) -> str:
    return spec.get("items_field") or "steps"


def count_pipeline(kind: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Hitungan baris (bukan dokumen) untuk jenis `per_step`."""
    from services.niat import batas_basi
    arr, basi = _items_field(KINDS[kind]), batas_basi()
    return [{"$match": query}, {"$unwind": f"${arr}"},
            {"$match": {"$or": [{f"{arr}.gl_status": "failed"},
                                {f"{arr}.gl_status": "pending", **{f: {"$not": {"$gt": basi}} for f in FIELD_WAKTU}}]}},
            {"$count": "n"}]


def sort_spec(kind: str) -> List[tuple]:
    return [(KINDS[kind]["failed_at_field"], -1), ("id", -1)]


def sort_key(kind: str, doc: Dict[str, Any]) -> tuple:
    """Kunci urut yang SAMA dengan `sort_spec` (gabungan antar-jenis tetap konsisten dengan urutan kueri)."""
    return (str(pick(doc, KINDS[kind]["failed_at_field"]) or ""), str(doc.get("id") or ""))


def status_of(kind: str, doc: Dict[str, Any], row_id: str = "") -> Dict[str, Any]:
    spec = KINDS[kind]
    if spec.get("per_step"):
        st = step_of(doc, int(str(row_id).rpartition(":")[2] or 0), _items_field(spec))
        return {"gl_status": st.get("gl_status"), "journal_entry_id": st.get("journal_entry_id") or ""}
    f = spec["status_field"]
    jfield = f[:-len("gl_status")] + "journal_entry_id" if f.endswith("gl_status") else "journal_entry_id"
    return {"gl_status": pick(doc, f), "journal_entry_id": pick(doc, jfield) or ""}
