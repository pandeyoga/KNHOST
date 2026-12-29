"""PR-T9 — perubahan izin peran bawaan bertahan setelah server dinyalakan ulang (docs/blueprint/unit/PR-T9.md).

"Nyalakan ulang" = `await bootstrap.run_bootstrap()`. Satu database per modul; urutan uji penting dan sengaja:
basis data baru (U1, U2, U6) → reset lengkap (U12) → pencabutan bertahan (U3, U13, U4, U5) → peran kustom mengikuti
peran dasar (U8–U10, U14, U11) → butir migrasi baru (U7) → tiruan instalasi lama (U15).
`matriks_bawaan_sebelum_PRT9.json` dibuat dari kode SEBELUM unit ini (izin efektif peran bawaan di basis data baru).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import bootstrap
from permissions_config import DEFAULT_PERMISSIONS

pytestmark = pytest.mark.anyio

SEBELUM = json.loads((Path(__file__).parent / "data" / "matriks_bawaan_sebelum_PRT9.json").read_text())
SIMPAN: dict = {}
# Tambahan izin bawaan yang SENGAJA dibuat unit sesudah PR-T9 (berkas "sebelum" tetap foto kode sebelum PR-T9).
TAMBAHAN_SESUDAH = {r: {"inventory": {"configure"}, "goods_receipt": {"configure"}, "makloon": {"configure"}}
                    for r in ("admin", "manager")}   # KF-T1
for _r in ("admin", "manager", "finance"):   # PK-17 — kelola rekening kas & bank
    TAMBAHAN_SESUDAH.setdefault(_r, {})["cash"] = {"configure"}
for _r in DEFAULT_PERMISSIONS:   # PR-T2 — izin pengganti gerbang nama peran (sumber daya & aksi baru, templat asisten)
    for _res, _acts in bootstrap._prt2_default_pairs(_r).items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_acts)
# Butir di `migrations_applied`: 15 butir PR-T9 + `prt2:gerbang-peran` (PR-T2) + `prt4:sifat-peran` dan
# `prt4:izin-kpi-sales` (PR-T4) + `prt5:katalog` (PR-T5) + `crt1:izin-kredit` (CR-T1 — `customer.manage_credit` dibuang).
# PK-22 — + `pk22:izin-penggajian` (pemegang `hr.manage_payroll` diberi `payroll.*`).
# G2-B (KB-0) — + `kb0:izin-penerima-komisi` (peran berkategori sales diberi `commission_earner.receive`).
# G3-C — + `g3c:izin-nominal` (visibilitas nominal: peran yang hari ini melihat angka kelompok diberi `nominal.*`).
# G2-fix (Z-I4) — + `g2c1:izin-lihat-kode-ambil` (peran tersimpan yang melihat kode ambil diberi `view_pickup_code`).
# G3-E1 (RB-1) — + `g3e1:izin-catat-mutasi` (pemegang `cash.create` diberi `bank_line.post`, M44).
# G4-C (M25 a) — + `g4c:izin-bayar-tagihan-biaya` (pemegang `vendor_bill.pay` tersimpan diberi `expense_bill.pay`).
# G5-C (KK-1/BK-1) — + `g5c:izin-kas-kecil` (pemegang izin kas lama diberi `petty_expense.*`, M44).
JUMLAH_MIGRASI = 27   # G4-C g4c:izin-bayar-tagihan-biaya + G5-C g5c:izin-kas-kecil (26 di masing-masing cabang)
# RQC (retur QC dua tahap, spec §9) — + `rqc:izin-proses-uang-retur` (pemegang `sales_return.approve` tersimpan diberi
# `sales_return.post`, `services/return_qc2_migrasi.py`).
JUMLAH_MIGRASI += 1
# KODE (kode produk baru R-11) — + `kode:visibilitas-pemasok` (pemegang `field_visibility.origin` tersimpan diberi
# `field_visibility.supplier`, `services/kode_produk_service.migrasi_izin_pemasok`).
JUMLAH_MIGRASI += 1
# PP-02 — + `pp02:jalan-lama` (hak yang hanya diperiksa alamat lama yang sudah ditutup: `permissions_config.PP02_REMOVED_PAIRS`).
JUMLAH_MIGRASI += 1
# STOK-1 — + `stok1:visibilitas-rak` (`field_visibility.rak`, `services/kode_produk_service.migrasi_izin_rak`).
JUMLAH_MIGRASI += 1
# ALUR-KIRIM — + `alur-kirim:jalan-lama` (`wms.create`: "Buat tugas ambil" dengan tangan sudah ditutup).
JUMLAH_MIGRASI += 1
# Pencabutan izin bawaan yang SENGAJA dibuat unit sesudah PR-T9.
DICABUT_SESUDAH = {r: {"vendor_bill": {"view"}, "landed_cost": {"view"}, "input_tax": {"view"}}
                   for r in ("warehouse", "warehouse_admin")}   # PK-17 (IA-02)
for _r in ("admin", "manager", "sales_admin", "finance"):   # PR-T4 — KPI & komisi sales lain (dulu nama peran)
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("order", set()).add("view_sales_kpi")
# PR-T5 (PR-07) — 14 pasangan yang tidak pernah diperiksa server dihapus dari katalog (termasuk sumber daya `sales_pov`).
import permissions_config as _pc  # noqa: E402
for _r, _perms in SEBELUM.items():
    for _res, _act in (*_pc.PRT5_REMOVED_PAIRS, *_pc.PP02_REMOVED_PAIRS, *_pc.ALUR_KIRIM_REMOVED_PAIRS):
        if _act in (_perms.get(_res) or []):
            DICABUT_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).add(_act)
# KP-T4 (K-47) — Finance menyetujui/menolak tagihan vendor kampanye (dulu lewat nama peran, pintu tanpa izin).
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("vendor_bill", set()).update({"approve", "reject"})
# PK-45 — pesanan tanpa PPN (K-33). Izin kredit PK-45 `customer.manage_credit` dicabut CR-T1 (blok CR-T1 di bawah).
for _r, _tambah in {"admin": {"order": {"tax_override"}},
                    "manager": {"order": {"tax_override"}}}.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# BTP-1 — `order.approve_cancel` (setujui pembatalan & tutup sisa pesanan): bawaan admin, manager, finance.
for _r in ("admin", "manager", "finance"):
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("order", set()).add("approve_cancel")
# MN-T1 (K-09, K-17) — Finance melihat & membayar hutang, Finance & Manajer mencairkan uang muka
# (`permissions_config.MNT1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.MNT1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PK-38 (K-17, IA-12) — Finance membayar kontrabon (view + pay; bukan verify/approve).
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("contra_bon", set()).update({"view", "pay"})
# KP-T8 (KP-32, K-47) — kunci integrasi dijaga izin sendiri `integration.manage` (bawaan Admin; `KPT8_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KPT8_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PK-30 (IC-10) — harga/PPN antar-PT di luar kontrak: Admin & Manajer (`permissions_config.PK30_OVERRIDE_TERMS_ROLES`).
for _r in _pc.PK30_OVERRIDE_TERMS_ROLES:
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("interco", set()).add("override_terms")
# PM-T1 (K-34) — Admin & Manajer menyetujui perubahan rekening kas/bank (`cash.approve`, `PMT1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PMT1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# CR-T1 (K-27–K-29) — profil kredit pelanggan: lihat & ajukan (Admin, Manajer, Finance, Admin Sales, Sales), putus (Admin,
# Manajer; Sales tidak — K-28) — `permissions_config.CRT1_DEFAULT_PAIRS`.
for _r, _tambah in _pc.CRT1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# AG-T2 (K-45) — Asisten Keuangan `ai_finance.view`: Admin, Manajer, Finance (`permissions_config.AGT2_DEFAULT_PAIRS`).
for _r, _tambah in _pc.AGT2_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# AG-T3 (K-44, K-45) — kartu tindakan golongan B `ai_finance.create`: Admin, Manajer, Finance
# (`permissions_config.AGT3_DEFAULT_PAIRS`).
for _r, _tambah in _pc.AGT3_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# AG-T5 (K-17, K-44) — kartu tindakan golongan C `ai_finance.pay` (Admin, Manajer, Finance) dan orang kedua
# `ai_finance.approve` (Admin, Manajer) (`permissions_config.AGT5_DEFAULT_PAIRS`).
for _r, _tambah in _pc.AGT5_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PK-24 (IA-05, K-17) — bayar reimburse & terima pengembalian sisa uang muka `cash_settlement.pay`: Admin, Manajer,
# Finance; `cash_advance.disburse` Manajer & Finance sudah dari MN-T1 (`permissions_config.PK24_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PK24_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PK-22 (FY-09, K-41) — lima izin penggajian `payroll.*`: Admin, Manajer (`permissions_config.PK22_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PK22_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# KM-T1 — Meja Insentif `incentive.view` (Admin, Manajer, Finance) dan `incentive.configure` (Admin, Manajer)
# (`permissions_config.KMT1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KMT1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PM-T4 — titipan tunai sales `cash_holding.view` (Admin, Manajer, Finance, Sales, Admin Sales), `.create` (Admin,
# Manajer, Sales), `.approve` (Admin, Manajer, Finance) (`permissions_config.PMT4_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PMT4_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# KM-T2 — kolom margin di Capaian `incentive.view_margin` (Admin, Manajer) (`permissions_config.KMT2_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KMT2_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# CR-T3 — izin kredit `credit_override.view` (Admin, Manajer, Sales, Admin Sales, Finance, MD, Admin Sample) dan
# `.create` (Admin, Manajer, Sales, Admin Sales) (`permissions_config.CRT3_DEFAULT_PAIRS`).
for _r, _tambah in _pc.CRT3_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# PY-T4 (K-41) — Finance membayar gaji dan menyetor BPJS/PPh 21 `payroll.pay` (`permissions_config.PYT4_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PYT4_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# KM-T3 — Lembar Insentif `incentive.prepare` (Admin, Manajer, Admin Sales, Finance) dan `incentive.approve` (Admin,
# Manajer) (`permissions_config.KMT3_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KMT3_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G2-B (KB-0) — izin penanda penerima komisi `commission_earner.receive` (Sales; `permissions_config` blok G2-B).
TAMBAHAN_SESUDAH.setdefault("sales", {}).setdefault("commission_earner", set()).add("receive")
for _r in ("admin", "manager", "sales_admin"):   # G2-B (M31) — atur tim sales pesanan
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("order", set()).add("set_sales_team")
# R0 (integrasi `main` FIX-6, keputusan pemilik 10 Nov 2026) — MD mengunduh lembar perbaikan master / ekspor produk
# (`product.export`, `DEFAULT_PERMISSIONS["md"]`; matriks tersimpan menerimanya lewat `sync_permission_modules`).
TAMBAHAN_SESUDAH.setdefault("md", {}).setdefault("product", set()).add("export")


def _himpunan(perms: dict) -> dict:
    return {k: set(v) for k, v in (perms or {}).items() if v}


async def _peran(klien, h, rid: str) -> dict:
    r = await klien.get(f"/api/access/roles/{rid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _nyalakan_ulang() -> None:
    await bootstrap.run_bootstrap()


# MP-T1 (K-73) — izin baru "Kelola Rute Produk" untuk Admin, MD, Manajer.
for _r in ("admin", "md", "manager"):
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("product_route", set()).add("update")
# MP-T5c (K-77) — izin "Buat PO bahan" untuk MD (dan Admin, pemegang semua aksi).
for _r in ("admin", "md"):
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("purchase_order", set()).add("create_bahan")
# MP-T4a (K-66) — "Teruskan kain ke mitra berikut" (Admin, Manajer, MD). MD sudah melihat Order Makloon sebelumnya.
for _r in ("admin", "manager", "md"):
    TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault("makloon_order", set()).add("forward")
# K-SDM-01 (pemilik 17 Nov 2026: "SDM/HR itu dipegang finance juga") — Finance: `hr.view/create/update/view_pii/
# manage_attendance/manage_payroll` + `payroll.create/post` (`permissions_config.KSDM01_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KSDM01_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# A2 (pelatihan 18 Nov) — MD Quality: `esign.view` (panel tanda tangan di layar SPK penerimaan; dulu 403).
for _r, _tambah in _pc.A2_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G2-F (O10-2) — catat progres mitra `makloon_order.update` (`permissions_config.G2F_DEFAULT_PAIRS`).
for _r, _tambah in _pc.G2F_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# K-FIN-01 (pemilik 17 Nov 2026 malam: "untuk sekarang finance juga memiliki akses yang sama dengan manager dan jangan
# dipisah") — Finance menerima seluruh izin bawaan Manajer yang belum ia pegang (`permissions_config.KFIN01_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KFIN01_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)

# LB-T1 — Lapor Bayar CBD & DP: `payment_report.create/decide` (`permissions_config.LBT1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.LBT1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G1-B (TAX-S) — setor pajak `tax_remittance.view/create/post/void`: Admin, Manajer, Finance
# (`permissions_config.G1B_DEFAULT_PAIRS`).
for _r, _tambah in _pc.G1B_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G2-E (MK-3, O11-3) — SPK menyimpang dari rantai artikel `makloon_order.deviate_route`: Admin, Manajer
# (`permissions_config.G2E_DEFAULT_PAIRS`); Finance lewat K-FIN-01 (blok di atas sudah menghitungnya).
for _r, _tambah in _pc.G2E_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G5-D (MK-5, O12-2) — perkiraan hasil jadi `makloon_estimate.view`: peran bawaan pemegang `makloon_order.view`
# (`permissions_config.G5D_DEFAULT_PAIRS`); Finance lewat K-FIN-01 (blok di atas sudah menghitungnya).
for _r, _tambah in _pc.G5D_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G2-C1 Fase 0 (audit 06 F4, W2) — `inventory.override_grade` (Admin, Manajer; Finance lewat K-FIN-01) dan
# `logistics.view_pickup_code` (pemegang `logistics.view` bawaan kecuali Gudang & Sopir) — `G2C1_FASE0_PAIRS`.
for _r, _tambah in _pc.G2C1_FASE0_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
for _res, _aksi in (("inventory", {"override_grade"}), ("logistics", {"view_pickup_code"})):   # K-FIN-01 (Finance)
    TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault(_res, set()).update(_aksi)
# G2-C1 (M7 b) — izin memutuskan dokumen sendiri per aksi kontrol dua orang: bawaan Admin (`G2C1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.G2C1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G3-C — visibilitas nominal `nominal.harga_jual|harga_pokok`: peran yang hari ini melihat angka kelompok itu
# (`permissions_config.G3C_NOMINAL_PAIRS`); Finance lewat K-FIN-01 (Manajer memegang keduanya).
for _r, _tambah in _pc.G3C_NOMINAL_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("nominal", set()).update(DEFAULT_PERMISSIONS["finance"]["nominal"])
# G3-E1 (RB-1) — catat dari mutasi bank `bank_line.*`: Admin, Manajer, Finance (`G3E1_DEFAULT_PAIRS`).
for _r, _tambah in _pc.G3E1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# G4-E (N5-1) — tugas `task.view/create` untuk semua peran bawaan; Admin & Manajer semua aksi (`G4E_DEFAULT_PAIRS`); Finance
# setara Manajer (K-FIN-01).
for _r, _tambah in _pc.G4E_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("task", set()).update(DEFAULT_PERMISSIONS["finance"]["task"])
# G4-C (VB-1, F3) — vendor non-produk `vendor_biaya.view/create/update/delete`: Admin, Manajer
# (`permissions_config.G4C_VB1_DEFAULT_PAIRS`); Finance lewat K-FIN-01 (setara Manajer).
for _r, _tambah in _pc.G4C_VB1_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("vendor_biaya", set()).update(_pc.G4C_VENDOR_BIAYA_ACTIONS)
# G4-C (VB-2) — tagihan biaya `expense_bill.*`: Admin, Manajer (`G4C_VB2_DEFAULT_PAIRS`); Finance lewat K-FIN-01.
for _r, _tambah in _pc.G4C_VB2_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("expense_bill", set()).update(
    _pc.G4C_VB2_DEFAULT_PAIRS["manager"]["expense_bill"])
# G5-C (KK-1/BK-1) — pengeluaran kas kecil `petty_expense.*` & reimbursement `reimbursement.*`: Admin, Manajer; pembuat LPJ
# bawaan → `reimbursement.view/create` (`G5C_DEFAULT_PAIRS`); Finance setara Manajer (K-FIN-01).
for _r, _tambah in _pc.G5C_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
for _res in ("petty_expense", "reimbursement", "cash_voucher"):
    TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault(_res, set()).update(DEFAULT_PERMISSIONS["finance"][_res])
# G5-B (E7) — uang muka pemasok `supplier_prepayment.*`: Admin, Manajer (`G5B_UMP_DEFAULT_PAIRS`); Finance lewat K-FIN-01.
for _r, _tambah in _pc.G5B_UMP_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
TAMBAHAN_SESUDAH.setdefault("finance", {}).setdefault("supplier_prepayment", set()).update(_pc.G5B_UMP_ACTIONS)
# PLB-T9 (spec §6.7) — putus verifikasi toko `customer.verify`: Admin, Manajer, Admin Sales, dan Finance (K-FIN-01)
# (`permissions_config.PLB9_DEFAULT_PAIRS`).
for _r, _tambah in _pc.PLB9_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# GRG — setujui kirim bahan makloon di luar toleransi `makloon_order.approve_issue_deviation`: Admin, Manajer, Finance
# (`permissions_config.GRG_DEFAULT_PAIRS`).
for _r, _tambah in _pc.GRG_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# BSK-T3 (spec §12) — sumber daya baru `bs` (Barang BS) `view/create/configure` per peran (`BSK3_DEFAULT_PAIRS`; Finance
# ditulis eksplisit).
for _r, _tambah in _pc.BSK3_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# BSK-T4 (spec §12) — `bs.approve` (turunkan nilai BS bernilai): Admin, Manajer, Finance (`BSK4_DEFAULT_PAIRS`).
for _r, _tambah in _pc.BSK4_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# RQC (spec §9, P5) — proses uang retur alur dua tahap `sales_return.post`: Admin, Manajer, dan Finance (K-FIN-01, ditulis
# eksplisit) (`permissions_config.RQC_DEFAULT_PAIRS`).
for _r, _tambah in _pc.RQC_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# ADAPTASI P0 (spec 2026-12-20 mode adaptasi inventory §7) — `inventory.manual_in/manual_out/correct_roll`: pemegang
# `inventory.update` hari ini + Admin, Finance ditulis eksplisit (`permissions_config.ADP_DEFAULT_PAIRS`).
for _r, _tambah in _pc.ADP_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# KODE (kode produk baru R-11) — visibilitas pemasok `field_visibility.supplier`: semua pemegang `field_visibility.origin`
# (`permissions_config.KODE_DEFAULT_PAIRS`).
for _r, _tambah in _pc.KODE_DEFAULT_PAIRS.items():
    for _res, _aksi in _tambah.items():
        TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)
# Gelombang besar — sumber daya baru: e-katalog (G8-A), dasbor penjualan (G5-A), sorotan etalase (G5-B). GUDANG-1 (U08): isi harga
# pokok roll `costing.set` untuk Finance dan Admin.
# STOK-1 (W10): rak dan gudang roll `field_visibility.rak`, semua peran kecuali sales.
for _pasangan in (_pc.STOK1_DEFAULT_PAIRS, _pc.G8A_DEFAULT_PAIRS, _pc.G5A_DEFAULT_PAIRS, _pc.G5B_DEFAULT_PAIRS, _pc.GUDANG1_DEFAULT_PAIRS):
    for _r, _tambah in _pasangan.items():
        for _res, _aksi in _tambah.items():
            TAMBAHAN_SESUDAH.setdefault(_r, {}).setdefault(_res, set()).update(_aksi)

async def test_U01_izin_efektif_sama_dengan_sebelum(klien, kepala_admin):
    r = await klien.get("/api/access/roles", headers=kepala_admin)
    roles = {x["id"]: x for x in r.json()["roles"]}
    assert len(SEBELUM) == 13
    for rid, perms in SEBELUM.items():
        sekarang = _himpunan(roles[rid]["permissions"])
        for res, acts in TAMBAHAN_SESUDAH.get(rid, {}).items():
            sekarang[res] = sekarang.get(res, set()) - acts
        for res, acts in DICABUT_SESUDAH.get(rid, {}).items():
            assert not (sekarang.get(res, set()) & acts), (rid, res)
            sekarang[res] = sekarang.get(res, set()) | acts
        assert {k: v for k, v in sekarang.items() if v} == _himpunan(perms), rid


async def test_U02_sales_kwitansi_dari_bawaan_tidak_bertanda_diubah(klien, kepala_admin):
    s = await _peran(klien, kepala_admin, "sales")
    assert sorted(s["permissions"]["ar_receipt"]) == ["create", "view"]
    assert s["modified"] is False
    assert s["modified_parts"] == []


async def test_U06_start_biasa_tidak_menulis(db):
    awal = await db.permission_settings.find_one({"id": "default"})
    await _nyalakan_ulang()
    await _nyalakan_ulang()
    akhir = await db.permission_settings.find_one({"id": "default"})
    assert akhir["updated_at"] == awal["updated_at"]
    assert len(akhir["migrations_applied"]) == JUMLAH_MIGRASI
    assert len(set(akhir["migrations_applied"])) == JUMLAH_MIGRASI


async def test_U12_kembalikan_bawaan_ikut_menu(klien, kepala_admin):
    r = await klien.patch("/api/access/roles/finance", headers=kepala_admin, json={"hidden_views": ["finance-cases"]})
    assert r.status_code == 200, r.text
    f = await _peran(klien, kepala_admin, "finance")
    assert f["modified"] is True
    assert f["modified_parts"] == ["menu"]
    r = await klien.post("/api/access/roles/finance/reset", headers=kepala_admin)
    assert r.status_code == 200, r.text
    f = await _peran(klien, kepala_admin, "finance")
    assert f["hidden_views"] == []
    assert f["modified"] is False


async def test_U03_pencabutan_admin_bertahan(klien, kepala_admin):
    r = await klien.patch("/api/access/roles/sales", headers=kepala_admin, json={"levels": {"ar": "none"}})
    assert r.status_code == 200, r.text
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    assert "ar_receipt" not in s["permissions"], s["permissions"].get("ar_receipt")


async def test_U13_kembalikan_bawaan_lalu_start(klien, kepala_admin):
    r = await klien.post("/api/access/roles/sales/reset", headers=kepala_admin)
    assert r.status_code == 200, r.text
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    assert sorted(s["permissions"]["ar_receipt"]) == ["create", "view"]
    assert s["modified"] is False


async def test_U04_tambahan_admin_bertahan(klien, kepala_admin):
    g = await _peran(klien, kepala_admin, "warehouse")
    perms = {k: list(v) for k, v in g["permissions"].items()}
    perms["order"] = sorted(set(perms.get("order", [])) | {"confirm"})
    r = await klien.patch("/api/access/roles/warehouse", headers=kepala_admin, json={"permissions": perms})
    assert r.status_code == 200, r.text
    await _nyalakan_ulang()
    g = await _peran(klien, kepala_admin, "warehouse")
    assert "confirm" in g["permissions"]["order"]


async def test_U05_finance_tanpa_persetujuan_bertahan(klien, kepala_admin):
    r = await klien.patch("/api/access/roles/finance", headers=kepala_admin, json={"levels": {"approval": "none"}})
    assert r.status_code == 200, r.text
    await _nyalakan_ulang()
    f = await _peran(klien, kepala_admin, "finance")
    assert "approval" not in f["permissions"]


async def test_U08_peran_kustom_tanpa_perubahan_ikut_izin_baru(klien, kepala_admin, monkeypatch):
    r = await klien.post("/api/access/roles", headers=kepala_admin,
                         json={"label": "Sales Senior", "base_role": "sales", "description": "uji PR-T9"})
    assert r.status_code == 200, r.text
    SIMPAN["senior"] = r.json()["id"]
    r = await klien.post("/api/access/roles", headers=kepala_admin,
                         json={"label": "Sales Sempit", "base_role": "sales", "levels": {"logistics": "view"},
                               "description": "uji PR-T9"})
    assert r.status_code == 200, r.text
    SIMPAN["sempit"] = r.json()["id"]
    monkeypatch.setitem(DEFAULT_PERMISSIONS["sales"], "vehicle_log",
                        list(DEFAULT_PERMISSIONS["sales"]["vehicle_log"]) + ["update"])
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    sr = await _peran(klien, kepala_admin, SIMPAN["senior"])
    assert "update" in s["permissions"]["vehicle_log"]
    assert "update" in sr["permissions"]["vehicle_log"]
    assert sr["pending_from_base_count"] == 0


async def test_U09_peran_kustom_yang_modulnya_diubah_tertunda(klien, kepala_admin):
    sp = await _peran(klien, kepala_admin, SIMPAN["sempit"])
    assert "update" not in (sp["permissions"].get("vehicle_log") or [])
    assert sp["pending_from_base"] == {"vehicle_log": ["update"]}
    assert sp["pending_from_base_count"] == 1


async def test_U10_ikuti_peran_dasar(klien, kepala_admin):
    r = await klien.post(f"/api/access/roles/{SIMPAN['sempit']}/follow-base", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    assert "update" in r.json()["permissions"]["vehicle_log"]
    assert r.json()["pending_from_base_count"] == 0
    r = await klien.post(f"/api/access/roles/{SIMPAN['sempit']}/follow-base", headers=kepala_admin, json={})
    assert r.status_code == 400, r.text
    assert r.json()["detail"].startswith("Tidak ada izin baru")


async def test_U14_tanpa_izin_ubah_peran_ditolak(klien, akun, sesi, peran_tanpa_acuan, peran_sopir):
    rid = await peran_tanpa_acuan({"permission": ["view"]}, label="Hanya Lihat Peran")
    for peran in (rid, peran_sopir):
        u = await akun(peran)
        r = await klien.post(f"/api/access/roles/{SIMPAN['sempit']}/follow-base", headers=await sesi(u), json={})
        assert r.status_code == 403, (peran, r.text)


async def test_U11_manajer_kosong_tidak_ikut(klien, kepala_admin, peran_manajer_kosong, monkeypatch):
    kosong = await peran_manajer_kosong()
    monkeypatch.setitem(DEFAULT_PERMISSIONS["manager"], "uom", list(DEFAULT_PERMISSIONS["manager"]["uom"]) + ["update"])
    await _nyalakan_ulang()
    m = await _peran(klien, kepala_admin, "manager")
    k = await _peran(klien, kepala_admin, kosong)
    assert "update" in m["permissions"]["uom"]
    assert not k["permissions"].get("uom")
    assert "update" in (k["pending_from_base"].get("uom") or [])


async def test_U07_butir_migrasi_baru_sekali_jalan(klien, kepala_admin, db, monkeypatch):
    butir = {"id": "revoke:sales:vehicle_log", "kind": "revoke", "role": "sales", "resource": "vehicle_log"}
    monkeypatch.setattr(bootstrap, "PERMISSION_MIGRATIONS",
                        list(getattr(bootstrap, "PERMISSION_MIGRATIONS", [])) + [butir], raising=False)
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    assert "vehicle_log" not in s["permissions"]
    perms = {k: list(v) for k, v in s["permissions"].items()}
    perms["vehicle_log"] = ["view"]
    r = await klien.patch("/api/access/roles/sales", headers=kepala_admin, json={"permissions": perms})
    assert r.status_code == 200, r.text
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    assert s["permissions"]["vehicle_log"] == ["view"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert rec["migrations_applied"].count("revoke:sales:vehicle_log") == 1


async def test_U15_instalasi_lama_garis_dasar(klien, kepala_admin, db):
    await db.permission_settings.update_one({"id": "default"}, {
        "$unset": {"migrations_applied": "", "matrix.sales.ar_receipt": ""},
        "$set": {"defaults_applied.sales.ar_receipt": ["view"]}})
    await _nyalakan_ulang()
    s = await _peran(klien, kepala_admin, "sales")
    assert "ar_receipt" not in s["permissions"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert "create" in rec["defaults_applied"]["sales"]["ar_receipt"]
    assert len(rec["migrations_applied"]) == JUMLAH_MIGRASI
