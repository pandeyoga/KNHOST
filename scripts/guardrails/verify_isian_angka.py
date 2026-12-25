#!/usr/bin/env python3
"""INV-UI-16 — ISIAN BERKOMA TIDAK MEMAKAI `type="number"` (P1-D, Des 2026).

`<input type="number">` membaca angka menurut bahasa peramban. Di peramban berbahasa Inggris koma yang diketik dibuang:
"120,5" yard tersimpan 1205 tanpa peringatan. Jumlah, panjang, berat, persen, faktor → `components/DecimalInput.jsx`;
uang → `components/MoneyInput.jsx`. Keduanya mengirim teks bertitik ("120.5") dan sama hasilnya di semua peramban.

`type="number"` hanya untuk BILANGAN BULAT yang tidak pernah berkoma, dan setiap pemakaiannya terdaftar di `BULAT` dengan
alasannya. Kunci = berkas + teks `data-testid` di kode ("" bila atributnya datang dari objek).

Pakai:
    python scripts/guardrails/verify_isian_angka.py
    python scripts/guardrails/verify_isian_angka.py --self-test
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, G, R, X  # noqa: E402
from _ratchet import iter_sources, strip_comments  # noqa: E402
from verify_ui_baku import atribut  # noqa: E402

SARAN = "pakai DecimalInput (jumlah, panjang, berat, persen) atau MoneyInput (uang)"
HARI, ROLL, URUT, LABEL = "jumlah hari/bulan/jam bulat", "jumlah roll", "nomor urut", "jumlah label dicetak"
BULAT = {
    "components/LabelPrinterModal.jsx": {"qty-input": LABEL},
    "components/ReturnPolicyEditor.jsx": {"rp-window-days": HARI},
    "features/admin/CategoryManager.jsx": {"category-sort-order-input": URUT},
    "features/admin/GeminiIntegrationPanel.jsx": {"gemini-daily-limit": "banyak foto per hari"},
    "features/admin/po/POCreateForm.jsx": {"item-qty-rolls-input": ROLL},
    "features/admin/scheduler/SchedulerParts.jsx": {"testId": "jam, menit, dan selang jadwal bulat"},
    "features/admin/scheduler/SchedulerPolicy.jsx": {"esc-hours-input": HARI},
    "features/admin/uom/UomUnitsPanel.jsx": {"admin-uom-precision-input": "banyak angka di belakang koma"},
    "features/crm/CreditProfileRequestModal.jsx": {"credit-request-block-days": HARI},
    "features/crm/CustomerFormModal.jsx": {"customer-term-days": HARI},
    "features/export/ExportCenterView.jsx": {"export-rows-per-sheet": "banyak baris per lembar"},
    "features/export/ScheduleForm.jsx": {"export-schedule-day": "tanggal dalam bulan"},
    "features/finance/FixedAssetAddDialog.jsx": {"asset-life-input": HARI},
    "features/finance/FixedAssetMethodParts.jsx": {"asset-estimate-life": HARI},
    "features/finance/bank/ReconFormatsPanel.jsx": {"recon-format-skip": "banyak baris dilewati"},
    "features/finance/cashcount/CashCountForm.jsx": {"`opk-form-denom-${nilai}`": "banyak lembar uang"},
    "features/finance/payments/PaymentPlanBuilder.jsx": {"ppb-installments": "banyak cicilan", "ppb-netdays": HARI},
    "features/finance/recurring/RecurringTemplateModal.jsx": {"recurring-hari": "tanggal dalam bulan", "recurring-jatuh-tempo": HARI},
    "features/hr/AttendanceSetupView.jsx": {"setup-grace": "menit bulat", "setup-break": "menit bulat", "setup-radius": "jarak dalam meter bulat"},
    "features/inventory/lots/LotActionModals.jsx": {"lot-label-qty": LABEL},
    "features/marketing/PostDetailModal.jsx": {"`mkt-metric-${k}`": "banyak suka, komentar, dan tayangan"},
    "features/marketing/SocialAccounts.jsx": {"mkt-a-followers": "banyak pengikut"},
    "features/purchasing/MakloonFormModal.jsx": {"makloon-leadtime-input": HARI},
    "features/purchasing/RFQDetailPanel.jsx": {"rfq-quote-lead": HARI},
    "features/purchasing/SupplierFormModal.jsx": {"supplier-leadtime-input": HARI},
    "features/purchasing/contrabon/ExchangeScheduleModal.jsx": {"cb-exchange-dom": "tanggal dalam bulan"},
    "features/purchasing/makloon/MkoStepModals.jsx": {k: "banyak warna / ulangan motif" for k in (
        "mko-recv-colors", "mko-recv-repeats", "mko-service-colors", "mko-service-repeats")},
    "features/rfid/PrinterModals.jsx": {"`printer-profile-${k}`": "setelan printer dalam titik/mm bulat", "printer-profile-port": "nomor port"},
    "features/sales/ReturnPoliciesView.jsx": {"policy-window-input": HARI},
    "features/sales/mobile/MobileMdViews.jsx": {"m-smp-decide-lead": HARI},
    "features/settings/ApprovalPolicyEditor.jsx": {"`appol-ed-levelno-${i}`": URUT},
    "features/settings/config/SettingEditor.jsx": {"": "pengaturan berjenis bilangan bulat", "`${testId}-${i}`": "batas umur dalam hari"},
    "features/settings/config/SettingTableEditor.jsx": {"testId": "kolom berjenis bilangan bulat"},
    "features/settings/docnumbering/DocNumberingView.jsx": {"docnum-edit-width": "banyak angka pada nomor"},
    "features/settings/masters/GradeMasterView.jsx": {"grade-new-rank": URUT},
    "features/todo/TemplatFormModal.jsx": {"templat-tenggat": HARI},
    "features/wms/grn/GrnLineRow.jsx": {"`grn-edit-rolls-${n}`": ROLL},
    "features/wms/grn/GrnOcrSampleEditor.jsx": {"": ROLL},
    "features/wms/grn/GrnReviewPanel.jsx": {"grn-line-rolls": ROLL},
    "features/wms/location/StructureEditor.jsx": {"`${testId}-capacity`": "kapasitas dalam roll"},
    "features/wms/warehouses/WarehouseCreateModal.jsx": {"wh-form-bin_capacity": "kapasitas dalam roll"},
}
RE_INPUT = re.compile(r"<(?:input|Input)\b")
RE_TIPE = re.compile(r"\btype=(?:[\"']number[\"']|\{[^{}]*[\"'`]number[\"'`][^{}]*\})")
RE_TESTID = re.compile(r"\bdata-testid=(?:\"([^\"]*)\"|\{((?:[^{}]|\{[^{}]*\})*)\})")


def temuan(text: str) -> list[tuple[int, str]]:
    """[(nomor baris, teks data-testid)] setiap isian `type="number"`."""
    code, hasil = strip_comments(text), []
    for m in RE_INPUT.finditer(code):
        isi = atribut(code, m.end())
        if not RE_TIPE.search(isi):
            continue
        t = RE_TESTID.search(isi)
        hasil.append((code[:m.start()].count("\n") + 1, (t.group(1) or t.group(2) or "").strip() if t else ""))
    return hasil


def main() -> int:
    g = Guard("INV-UI-16", "isian berkoma lewat DecimalInput/MoneyInput; type=\"number\" hanya bilangan bulat terdaftar")
    ada: dict[str, set[str]] = {}
    for rel, text in iter_sources(lambda rel: False):
        g.bump()
        for baris, tid in temuan(text):
            ada.setdefault(rel, set()).add(tid)
            if tid not in BULAT.get(rel, {}):
                g.add(f"{rel}:{baris} [{tid or 'tanpa data-testid'}] type=\"number\": {SARAN}. Bilangan bulat → daftarkan di BULAT dengan alasannya")
    for rel, daftar in BULAT.items():
        for tid in daftar:
            if tid not in ada.get(rel, set()):
                g.add(f"BULAT[{rel}][{tid or 'tanpa data-testid'}] sudah tidak ada di kode: hapus dari daftar")
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    cek("isian number terbaca beserta baris dan testid-nya",
        temuan('<p/>\n<input onChange={(e) => a > b} type="number" data-testid="jumlah" />') == [(2, "jumlah")])
    cek("tipe yang dipilih saat berjalan ikut terbaca", temuan('<input type={uang ? "number" : "text"} data-testid={`x-${i}`} />') == [(1, "`x-${i}`")])
    cek("tanpa testid tetap terbaca", temuan('<input {...sama} type="number" />') == [(1, "")])
    cek("isian teks, isian bersama, dan sumbu grafik tidak dihitung",
        temuan('<input type="text" /><DecimalInput data-testid="a" /><XAxis type="number" />') == [])
    cek("komentar tidak dihitung", temuan('/* <input type="number" /> */ // <input type="number" />') == [])
    cek("setiap pengecualian punya alasan", all(a.strip() for d in BULAT.values() for a in d.values()))
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
