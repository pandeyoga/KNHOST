"""G1-A T6 — butir rendah jalur uang (rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 6):

  T6a 09-CC-04 — jejak "putus sendiri" (Admin di bawah `kontrol.admin_boleh_sendiri`) mencatat aksi SEBENARNYA
                 (tolak/batal), bukan selalu "approve".
  T6b 09-CC-05 — Meja Keuangan "Hutang supplier jatuh tempo" memuat tagihan pemasok tanpa PO (`open_payables`).
  T6c 09-CC-06 — butir tutup buku "Uang muka cocok" menyebut tanggal penilaiannya bila periode sudah lewat.
  T6d 10-CC-03 — alasan minimal tolak/batal uang masuk = satu pengaturan `payment.alasan_min_huruf` (bawaan 5, K-14).
  T6e 10-IZ-03 — pembulatan selisih bayar otomatis tercatat sebagai pelaku sistem, bukan Admin.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


# ═══ T6a — 09-CC-04 ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_G1A_T6a_jejak_putus_sendiri_mencatat_aksi_sebenarnya(db):
    """Admin menolak dokumen yang ia ajukan sendiri, kontrol dua orang harga khusus + `kontrol.admin_boleh_sendiri` (bawaan ya) →
    lolos, jejak persetujuan `action == "reject"` (dulu selalu "approve")."""
    from services import dual_control as dc
    from services import config_resolver as resolver
    admin = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}
    dok = {"id": "doc_g1a6a", "number": "UJI-G1A6A", "entity_id": "ent_ksc", "created_by": "Budi Santoso",
           "submitted_by_id": "user_admin_01"}
    await resolver.set_value(dc.kunci_min_orang("harga_khusus"), "2", scope_type="entity", scope_id="ent_ksc",
                             actor="uji", reason="uji G1A T6a")
    try:
        res = await dc.tolak_bila_pelaku_sama("harga_khusus", dok, admin, "ent_ksc", pengaju=["user_admin_01"],
                                              tindakan="reject")
        assert res["admin_sendiri"] is True, res
        from services import approval_matrix_service as amx
        jejak = await db[amx.LOG_COLL].find({"doc_id": "doc_g1a6a"}, {"_id": 0}).to_list(5)
        assert [j["action"] for j in jejak] == ["reject"], jejak
        assert "menolak sendiri" in jejak[0]["note"], jejak[0]["note"]
        # tanpa `tindakan` → tetap "approve" (pemanggil lama)
        await dc.tolak_bila_pelaku_sama("harga_khusus", {**dok, "id": "doc_g1a6a2"}, admin, "ent_ksc",
                                        pengaju=["user_admin_01"])
        j2 = await db[amx.LOG_COLL].find({"doc_id": "doc_g1a6a2"}, {"_id": 0}).to_list(5)
        assert [j["action"] for j in j2] == ["approve"], j2
    finally:
        await resolver.set_value(dc.kunci_min_orang("harga_khusus"), "1", scope_type="entity", scope_id="ent_ksc",
                                 actor="uji", reason="uji G1A T6a pulih")


#: Perbaikan putaran 1 — nama variabel keputusan dua arah (setujui/tolak) di fungsi pemutus.
_VAR_KEPUTUSAN = {"decision", "approve", "action"}
_KATA_TOLAK = ("tolak", "reject", "batal", "cancel")


def _pemanggil_dual_control():
    """[(berkas, fungsi, baris, panggilan, fungsi_ast)] setiap panggilan `tolak_bila_pelaku_sama` di layanan & rute."""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    out = []
    for f in sorted(list((root / "services").rglob("*.py")) + list((root / "routers").rglob("*.py"))):
        if f.name == "dual_control.py":
            continue
        teks = f.read_text(encoding="utf-8")
        if "tolak_bila_pelaku_sama" not in teks:
            continue
        for fn in ast.walk(ast.parse(teks)):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and (getattr(node.func, "attr", None) or getattr(node.func, "id", None)) \
                        == "tolak_bila_pelaku_sama":
                    out.append((str(f.relative_to(root)), fn.name, node.lineno, node, fn))
    return out


def test_G1A_T6a_semua_pemutus_dua_arah_meneruskan_tindakan():
    """Perbaikan putaran 1 (I1/I2) — uji lintas pemanggil: setiap fungsi yang memutus SETUJU DAN TOLAK (punya variabel
    keputusan `decision`/`approve`/`action`) atau fungsi tolak/batal wajib meneruskan `tindakan=` ke
    `dual_control.tolak_bila_pelaku_sama`, dan nilainya diturunkan dari variabel keputusannya (bukan "approve" tetap).
    Pemanggil baru yang lupa meneruskan aksi tertangkap di sini; jejak putus-sendiri tidak lagi mencatat "setuju" untuk
    penolakan."""
    import ast
    salah = []
    pemanggil = _pemanggil_dual_control()
    assert len(pemanggil) >= 40, len(pemanggil)            # pemindai benar-benar menemukan pemanggil
    for berkas, nama, baris, call, fn in pemanggil:
        nama_dalam = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        params = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
        var = _VAR_KEPUTUSAN & (params | nama_dalam)
        tolak = any(k in nama.lower() for k in _KATA_TOLAK)
        if berkas.endswith("routers/payment_variance.py"):
            var = set()   # `decide` di sini memilih jenis keputusan selisih, bukan setuju/tolak
        if berkas.endswith("services/finance_case_service.py") and nama == "resolve":
            var = set()   # PP-14 — `action` di sini jenis penyelesaian kasus (mis. kembalikan uang), bukan setuju/tolak
        if not var and not tolak:
            continue
        kw = {k.arg: k.value for k in call.keywords}
        if "tindakan" not in kw:
            salah.append(f"{berkas}:{nama}:{baris} tanpa tindakan")
            continue
        ekspr = kw["tindakan"]
        if var and not ({n.id for n in ast.walk(ekspr) if isinstance(n, ast.Name)} & var):
            salah.append(f"{berkas}:{nama}:{baris} tindakan tidak dari variabel keputusan {sorted(var)}")
        if tolak and not var and not (isinstance(ekspr, ast.Constant) and ekspr.value in ("reject", "cancel")):
            salah.append(f"{berkas}:{nama}:{baris} fungsi tolak/batal harus tindakan reject/cancel")
    assert not salah, "\n".join(salah)


# ═══ T6b — 09-CC-05 ══════════════════════════════════════════════════════════════════════════════════════════════
def _hari(n: int) -> str:
    import datetime
    from services.book_date import tanggal_buku
    return (datetime.date.fromisoformat(tanggal_buku()) + datetime.timedelta(days=n)).isoformat()


async def test_G1A_T6b_hutang_jatuh_tempo_memuat_tagihan_tanpa_po(klien, db, kepala_admin):
    """Tagihan pemasok tanpa PO (kampanye, jasa makloon, biaya masuk) yang lewat / ≤ 7 hari jatuh tempo tampil di antrean
    "Hutang supplier jatuh tempo" (FIXTURE tagihan & PO). PO yang sudah bertagihan tidak tampil dua kali. PP-22 (PG-1122) — PO tanpa
    tagihan tampil hanya sebesar barang yang sudah diterima; yang barangnya belum datang bukan hutang."""
    def _tagihan(bid, total, due, po_id=None, paid=0.0):
        return {"id": bid, "bill_number": f"VB-{bid[-5:].upper()}", "entity_id": "ent_ksc", "supplier_id": "sup_g1a6b",
                "supplier_name": "Pemasok G1A6b", "status": "posted", "grand_total": float(total),
                "subtotal": float(total), "amount_paid": float(paid), "payment_status": "unpaid", "payments": [],
                "timeline": [], "po_id": po_id, "bill_date": _hari(-30), "due_date": due, "created_at": now_iso()}
    await db.vendor_bills.insert_many([
        _tagihan("vb_g1a6b_tanpa_po", 750_000, _hari(-3)),                     # lewat 3 hari → tampil
        _tagihan("vb_g1a6b_jauh", 400_000, _hari(30)),                         # jatuh tempo jauh → tidak
        _tagihan("vb_g1a6b_lunas", 300_000, _hari(-1), paid=300_000),          # lunas → tidak
        _tagihan("vb_g1a6b_po", 900_000, _hari(20), po_id="po_g1a6b_bertagihan")])
    await db.purchase_orders.insert_many([
        {"id": "po_g1a6b_bertagihan", "po_number": "PO-G1A6B-1", "supplier_name": "Pemasok G1A6b",
         "supplier_id": "sup_g1a6b", "status": "receiving", "payment_due_date": _hari(-2), "grand_total": 900_000,
         "amount_paid": 0, "payment_status": "unpaid", "entity_id": "ent_ksc", "created_at": now_iso()},
        {"id": "po_g1a6b_tanpa_tagihan", "po_number": "PO-G1A6B-2", "supplier_name": "Pemasok G1A6b",
         "supplier_id": "sup_g1a6b", "status": "receiving", "payment_due_date": _hari(2), "grand_total": 500_000,
         "items": [{"line_id": "L1", "product_id": "prd_g1a6b", "product_name": "Kain G1A6b", "unit": "meter", "quantity": 50, "price": 10_000, "received_qty": 20}],
         "amount_paid": 0, "payment_status": "unpaid", "entity_id": "ent_ksc", "created_at": now_iso()},
        {"id": "po_g1a6b_belum_datang", "po_number": "PO-G1A6B-3", "supplier_name": "Pemasok G1A6b",
         "supplier_id": "sup_g1a6b", "status": "pending", "payment_due_date": _hari(-4), "grand_total": 700_000,
         "items": [{"line_id": "L1", "product_id": "prd_g1a6b", "product_name": "Kain G1A6b", "unit": "meter", "quantity": 70, "price": 10_000, "received_qty": 0}],
         "amount_paid": 0, "payment_status": "unpaid", "entity_id": "ent_ksc", "created_at": now_iso()}])
    fin = (await klien.get("/api/finance/desk", headers=kepala_admin)).json()["queues"]
    rows = {r["ref_id"]: r for q in fin if q["id"] == "hutang_jatuh_tempo" for r in q["rows"]}
    assert "vb_g1a6b_tanpa_po" in rows and "po_g1a6b_tanpa_tagihan" in rows, sorted(rows)
    assert not {"vb_g1a6b_jauh", "vb_g1a6b_lunas", "po_g1a6b_bertagihan", "po_g1a6b_belum_datang"} & set(rows), sorted(rows)
    assert rows["po_g1a6b_tanpa_tagihan"]["value"] == 200_000   # 20 dari 50 yang sudah datang
    b = rows["vb_g1a6b_tanpa_po"]
    assert (b["ref_type"], b["number"], b["value"], b["age_kind"], b["entity_id"]) == (
        "vendor_bill", "VB-PA_PO", 750_000, "overdue", "ent_ksc"), b
    assert b["at"].startswith(_hari(-3)) and b["supplier_id"] == "sup_g1a6b" and "tanpa PO" in b["subtitle"]


# ═══ T6c — 09-CC-06 ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_G1A_T6c_uang_muka_cocok_menyebut_tanggal_penilaian(db):
    """Menutup bulan lalu: butir "Uang muka cocok" menilai keadaan hari ini (bukan akhir periode) — kalimatnya kini
    menyebut keduanya dan `rincian` membawa tanggalnya. Bulan berjalan: kalimat lama "(keadaan hari ini)"."""
    import datetime
    from pembantu import pt_uji
    from services import closing_checklist as ceklis
    from services.book_date import tanggal_buku
    eid = await pt_uji("G1A6C")
    hari_ini = tanggal_buku()
    lalu = (datetime.date.fromisoformat(hari_ini[:8] + "01") - datetime.timedelta(days=1)).isoformat()[:7]
    c = await ceklis.build("month", lalu, eid)
    it = next(x for x in c["items"] if x["key"] == "uang_muka_cocok")
    assert "bukan per akhir periode" in it["detail"] and "dinilai dengan keadaan" in it["detail"].lower(), it["detail"]
    assert "(keadaan hari ini)" not in it["detail"], it["detail"]
    assert it["rincian"]["dinilai_per"] == hari_ini[:10] and it["rincian"]["akhir_periode"].startswith(lalu), it["rincian"]
    c = await ceklis.build("month", hari_ini[:7], eid)
    it = next(x for x in c["items"] if x["key"] == "uang_muka_cocok")
    assert "(keadaan hari ini)" in it["detail"] and "bukan per akhir periode" not in it["detail"], it["detail"]


# ═══ T6d — 10-CC-03 ══════════════════════════════════════════════════════════════════════════════════════════════
K_ALASAN = "payment.alasan_min_huruf"


async def _setoran_diajukan(db, dep_id: str, ent: str = "ent_ksc") -> None:
    """FIXTURE: setoran titipan `diajukan` (tanpa alokasi — tolak tidak mengubah titipan)."""
    await db.cash_deposits.insert_one({"id": dep_id, "number": f"STT-{dep_id[-8:]}", "entity_id": ent,
                                       "holder_user_id": "usr_g1a6d_sales", "holder_name": "Sales G1A6d",
                                       "amount": 100_000.0, "allocations": [], "status": "diajukan",
                                       "created_at": now_iso(), "updated_at": now_iso()})


async def test_G1A_T6d_alasan_minimal_satu_pengaturan(db):
    """Bawaan 5 huruf (K-14) — dulu titipan/setoran 3 huruf. PT diatur 3 → 4 huruf lolos; PT lain tetap 5."""
    from fastapi import HTTPException
    import config_registry
    from services import cash_holding_service as cth
    from services import config_resolver as resolver
    from services import payment_report_service as prs
    e = config_registry.require(K_ALASAN)
    assert (e["type"], e["default"], e["unit"], tuple(e["permission"])) == ("int", 5, "huruf", ("cash", "configure"))
    fin = {"id": "usr_g1a6d_fin", "name": "Fina G1A6d", "role": "finance"}
    await _setoran_diajukan(db, "cdp_g1a6d_1")
    with pytest.raises(HTTPException) as ei:
        await cth.tolak_setoran("cdp_g1a6d_1", fin, "abcd")          # 4 huruf: dulu lolos (≥ 3)
    assert (ei.value.status_code, ei.value.detail) == (400, "Isi alasannya (paling sedikit 5 huruf)."), ei.value.detail
    with pytest.raises(HTTPException) as ei:
        await prs.tolak({"id": "rep_g1a6d", "entity_id": "ent_ksc"}, {"id": "so_g1a6d"}, "abcd", fin)
    assert (ei.value.status_code, ei.value.detail) == (400, "Alasan tolak wajib diisi (min. 5 huruf)."), ei.value.detail
    await resolver.set_value(K_ALASAN, 3, scope_type="entity", scope_id="ent_ksc", actor="uji", reason="uji G1A T6d")
    try:
        d = await cth.tolak_setoran("cdp_g1a6d_1", fin, "abcd")
        assert d["status"] == "ditolak", d
        await _setoran_diajukan(db, "cdp_g1a6d_2", ent="ent_kanda")   # PT lain tetap 5
        with pytest.raises(HTTPException) as ei:
            await cth.tolak_setoran("cdp_g1a6d_2", fin, "abcd")
        assert ei.value.detail == "Isi alasannya (paling sedikit 5 huruf)."
    finally:
        await resolver.set_value(K_ALASAN, 5, scope_type="entity", scope_id="ent_ksc", actor="uji",
                                 reason="uji G1A T6d pulih")


# ═══ T6e — 10-IZ-03 ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_G1A_T6e_pembulatan_otomatis_dicatat_pelaku_sistem(klien, db, sesi, akun):
    """Kwitansi kurang Rp 1.000 dari tagihan (di dalam toleransi bawaan Rp 5.000) → selisih diputus otomatis sebagai
    pembulatan. Keputusan tercatat atas nama pelaku sistem, bukan Admin palsu (dulu `{**aktor, "role": "admin"}`);
    pencatat kwitansinya disebut sebagai pemicu.

    FIXTURE: pelanggan + pesanan terkirim Rp 1.000.000 berjurnal pendapatan (pola `test_PMT4`); kwitansi lewat ALUR API
    oleh akun Finance (pemegang `cash.create`)."""
    from services import gl_service as gl
    from services import payment_variance_service as pvs
    h_admin = await sesi("admin@kainnusantara.id")
    r = await klien.post("/api/bank-accounts", headers=h_admin, json={
        "name": "Kas G1A6e", "account_type": "cash", "bank_name": "", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["cash"], "default_receiving_methods": ["cash"], "entity_id": "ent_ksc"})
    assert r.status_code == 200, r.text
    kas = r.json()["id"]
    await db.customers.insert_one({"id": "cus_g1a6e", "name": "Toko G1A6e", "entity_id": "ent_ksc", "status": "active"})
    so = {"id": "so_g1a6e", "number": "SO-G1A6E", "entity_id": "ent_ksc", "customer_id": "cus_g1a6e",
          "customer_name": "Toko G1A6e", "status": "shipped", "grand_total": 1_000_000.0, "ppn_amount": 0.0,
          "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "NET30", "items": [],
          "created_at": now_iso(), "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))
    await gl.post_sales_order(so)
    fin = await akun("finance")
    r = await klien.post("/api/ar-receipts", headers=await sesi(fin), json={
        "customer_id": "cus_g1a6e", "entity_id": "ent_ksc", "amount": 999_000, "method": "cash", "account_id": kas,
        "allocations": [{"order_id": "so_g1a6e", "amount": 999_000}], "notes": "uji G1A T6e"})
    assert r.status_code == 200, r.text
    kw = r.json()
    d = await db[pvs.COLL].find_one({"receipt_id": kw["id"]}, {"_id": 0})
    assert d and d["auto"] is True and d["kind"] == "rounding_writeoff", d
    assert (d["decided_by"], d["decided_by_role"]) == ("Sistem (pembulatan selisih)", "system"), d
    assert d.get("pemicu", {}).get("id") == fin["id"] and fin["name"] in d.get("note", ""), d
