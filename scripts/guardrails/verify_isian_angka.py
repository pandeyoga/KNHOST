#!/usr/bin/env python3
"""INV-UI-16 — ISIAN BERKOMA TIDAK MEMAKAI `type="number"` (P1-D, Des 2026).

`<input type="number">` membaca angka menurut bahasa peramban. Di peramban berbahasa Inggris koma yang diketik dibuang:
"120,5" yard tersimpan 1205 tanpa peringatan. Jumlah, panjang, berat, persen, faktor → `components/DecimalInput.jsx`;
uang → `components/MoneyInput.jsx`. Keduanya mengirim teks bertitik ("120.5") dan sama hasilnya di semua peramban.

`type="number"` hanya untuk BILANGAN BULAT yang tidak pernah berkoma, dan setiap pemakaiannya terdaftar di `BULAT` dengan
alasannya. Kunci = berkas + teks `data-testid` di kode ("" bila atributnya datang dari objek).

Arti teks angka satu untuk seluruh layar, sama dengan server (`utils/decimalInput.js`, `core_utils.baca_angka`; tabel contoh
bersama `frontend/src/utils/__tests__/contohAngka.json`). Pembaca lain memberi arti lain dan menyimpan angka yang salah:
`parseFloat("60,5")` = 60, `parseFloat("1.400,5")` = 1,4, `Number("1.400,5".replace(",", "."))` = NaN lalu 0. Karena itu dilarang:
  · `parseFloat(…)`, `.replace(",", ".")`, dan `Number(e.target.value)` pada isian teks → `parseDecimal` / `parseMoney`;
  · `<input inputMode="decimal">` mentah → `DecimalInput` / `MoneyInput`;
  · nilai awal isian `String(angka)` di berkas yang memakai isian bersama: String(1.234) = "1.234" = seribu lebih → `teksBaku(angka)`.
Pengecualian beralasan ada di `LAIN`.

Angka yang DITAMPILKAN juga satu bentuk ("233,37 yard", "0,8%"): persen, jumlah bersatuan, dan pecahan ditulis lewat `formatQty`,
`formatPct`, atau `formatDecimal` (`utils/formatters.js`). `{x.toFixed(2)}`, `{pct}%`, dan `{qty} {unit}` mentah menulis titik.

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
    "features/wms/location/PutawayPopup.jsx": {"`lp-bagi-n-${t.bin}`": ROLL},
    "features/wms/location/UbahSusunan.jsx": {"testId": "banyak rak, tingkat, dan kotak, serta batas isi dalam roll"},
    "features/wms/warehouses/WarehouseCreateModal.jsx": {"wh-form-bin_capacity": "kapasitas dalam roll"},
}
KOORD, RADIO = "koordinat peta bertitik, disalin dari peta", "setelan radio reader: pembacanya sendiri, tidak menyangkut stok atau uang"
LAIN = {   # berkas → {jenis: alasan}
    "features/hr/AttendanceSetupView.jsx": {"parseFloat": KOORD, "mentah": KOORD},
    "features/rfid/U300RadioForm.jsx": {"mentah": RADIO},
    "features/rfid/u300RadioProfile.js": {"replace": RADIO},
}
PEMBACA = {"utils/decimalInput.js", "utils/parseMoney.js", "components/DecimalInput.jsx", "components/MoneyInput.jsx"}
ANGKA = (r"(?:qty|quantity|pct|percent|rate|persen|yards?|kg|meters?|length|panjang|berat|weight|lebar|width|gsm|gramasi|price|harga|amount|"
         r"nominal|jumlah|factor|tariff|tarif|cost|biaya|moq|ppi|susut|waste|score|target|actual|tolerance|limit|dpp|ppn|bobot|nilai|sisa|remaining|capacity|received|units_total|tol)")
RE_PARSE = re.compile(r"\bparseFloat\(")
RE_KOMA = re.compile(r"\.replace\(\s*(?:\",\"|','|/,/g?)\s*,\s*(?:\"\.\"|'\.')\s*\)")
RE_NUM = re.compile(r"\b(?:Number|parseFloat)\(\s*\w+\.target\.value")
RE_BERSAMA = re.compile(r"import (?:DecimalInput|MoneyInput)\b|import \{[^}]*\bAngka\b")
RE_STRING = re.compile(r"\bString\(\s*(?:\w+(?:\?\.|\.))*\w*" + ANGKA + r"(?:_(?!(?:date|at|id|name|new|type|mode|basis|uom|unit|status|reason|note)(?:_|\b))\w+)?\s*(?:(?:\?\?|\|\|)[^()]*)?\)(?!\s*(?:\.|===|!==|\)\s*\.))", re.I)
RE_INPUT = re.compile(r"<(?:input|Input)\b")
_JALUR = r"(?:\w+(?:\?\.|\.))*\w*"
_CADANGAN = r"(?:\s*(?:\?\?|\|\|)\s*[\d.]+)?\)?(?:\s*(?:\?\?|\|\|)\s*[\d.]+)?\s*\}"
RE_TETAP = re.compile(r"\.toFixed\([1-4]\)\}")   # 5–6 angka = koordinat peta
RE_PERSEN = re.compile(r"(?<!=)\{\s*(?:Number\()?" + _JALUR + r"(?:pct|percent|persen|_rate|\bdisc|Rate|Pct)" + _CADANGAN + r"\s?%")
RE_JUMLAH = re.compile(r"(?<!=)\{\s*(?:Number\()?" + _JALUR + r"(?:qty|quantity|Qty|Quantity)" + _CADANGAN + r"(?=\s+(?:\$?\{|rolls?\b|yards?\b|yd\b|kg\b|meter\b|label\b))")
RE_UKURAN_LAYAR = re.compile(r"(?:width|height|left|right|top|bottom|flexBasis|color-mix)\b[^,;{}]*[`\"']?\$?$")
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


def pembaca_lain(rel: str, text: str) -> list[tuple[int, str, str]]:
    """[(nomor baris, jenis, penggantinya)] teks angka yang dibaca atau ditulis di luar pembaca bersama."""
    if rel in PEMBACA or rel == "utils/formatters.js":
        return []
    code, hasil = strip_comments(text), []
    baris = lambda i: code[:i].count("\n") + 1  # noqa: E731
    for m in RE_PARSE.finditer(code):
        hasil.append((baris(m.start()), "parseFloat", "pakai parseDecimal (utils/decimalInput)"))
    for m in RE_KOMA.finditer(code):
        hasil.append((baris(m.start()), "replace", "pakai parseDecimal atau parseMoney, jangan menukar koma sendiri"))
    for m in RE_INPUT.finditer(code):
        isi = atribut(code, m.end())
        if re.search(r"\binputMode=[\"']decimal[\"']", isi):
            hasil.append((baris(m.start()), "mentah", SARAN))
        elif RE_NUM.search(isi) and not re.search(r"\btype=[\"'](?:number|range)[\"']", isi):
            hasil.append((baris(m.start()), "Number", SARAN))
    for m in re.finditer(r"\bparse(?:Decimal|Money)\(\s*String\(", code):
        hasil.append((baris(m.start()), "String", "berikan nilainya langsung: angka tidak ditafsirkan ulang, String(1.234) terbaca seribu lebih"))
    for m in (*RE_TETAP.finditer(code), *RE_PERSEN.finditer(code), *RE_JUMLAH.finditer(code)):
        if not RE_UKURAN_LAYAR.search(code[max(0, m.start() - 60):m.start()]):
            hasil.append((baris(m.start()), "tampil", f"{m.group(0).strip()}: tulis lewat formatQty, formatPct, atau formatDecimal supaya memakai koma"))
    if RE_BERSAMA.search(code):
        for m in RE_STRING.finditer(code):
            hasil.append((baris(m.start()), "String", f"{m.group(0)}: pakai teksBaku(…) supaya pecahan tiga angka tidak terbaca ribuan"))
    return sorted(hasil)


def main() -> int:
    g = Guard("INV-UI-16", "isian berkoma lewat DecimalInput/MoneyInput, teks angka dibaca satu pembaca; type=\"number\" hanya bilangan bulat terdaftar")
    ada: dict[str, set[str]] = {}
    terpakai: set[tuple[str, str]] = set()
    for rel, text in iter_sources(lambda rel: False):
        g.bump()
        for baris, jenis, saran in pembaca_lain(rel, text):
            if jenis in LAIN.get(rel, {}):
                terpakai.add((rel, jenis))
            else:
                g.add(f"{rel}:{baris} [{jenis}] {saran}")
        for baris, tid in temuan(text):
            ada.setdefault(rel, set()).add(tid)
            if tid not in BULAT.get(rel, {}):
                g.add(f"{rel}:{baris} [{tid or 'tanpa data-testid'}] type=\"number\": {SARAN}. Bilangan bulat → daftarkan di BULAT dengan alasannya")
    for rel, daftar in BULAT.items():
        for tid in daftar:
            if tid not in ada.get(rel, set()):
                g.add(f"BULAT[{rel}][{tid or 'tanpa data-testid'}] sudah tidak ada di kode: hapus dari daftar")
    for rel, daftar in LAIN.items():
        for jenis in daftar:
            if (rel, jenis) not in terpakai:
                g.add(f"LAIN[{rel}][{jenis}] sudah tidak ada di kode: hapus dari daftar")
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
    jenis = lambda rel, t: [x[1] for x in pembaca_lain(rel, t)]  # noqa: E731
    cek("parseFloat dan tukar koma tertangkap", jenis("a.jsx", 'const a = parseFloat(qty) || 0;\nconst b = Number(String(v).replace(",", "."));') == ["parseFloat", "replace"])
    cek("koma ditukar lewat pola juga tertangkap", jenis("a.jsx", "x.replace(/,/g, '.')") == ["replace"])
    cek("pembaca bersama sendiri dan komentar tidak dihitung",
        jenis("utils/decimalInput.js", "parseFloat(x)") == [] and jenis("a.jsx", "// parseFloat(x)\n/* parseFloat(y) */") == [])
    cek("isian berpapan angka desimal yang mentah tertangkap", jenis("a.jsx", '<input inputMode="decimal" value={q} />') == ["mentah"])
    cek("Number(e.target.value) pada isian teks tertangkap, pada bilangan bulat dan geseran tidak",
        jenis("a.jsx", "<input value={q} onChange={(e) => set(Number(e.target.value))} />") == ["Number"]
        and jenis("a.jsx", '<input type="number" onChange={(e) => set(Number(e.target.value))} /><input type="range" onChange={(e) => set(Number(e.target.value))} />') == [])
    awal = 'import DecimalInput from "./DecimalInput";\n'
    cek("nilai awal String(angka) tertangkap di berkas berisian bersama",
        jenis("a.jsx", awal + "useState(String(line.quantity ?? \"\")); f(String(row.unit_price)); g(String(l.qty_remaining || 0));") == ["String"] * 3)
    cek("angka yang dijadikan teks lalu dibaca ulang tertangkap", jenis("a.jsx", 'parseDecimal(String(qty ?? ""))') == ["String"])
    cek("String(angka) yang bukan nilai isian dibiarkan",
        jenis("a.jsx", awal + "String(amount).trim(); String(unit); String(form.qty) === x; String(b.target_date || 1);") == [] and jenis("a.jsx", "String(row.qty)") == [])
    cek("angka tampil mentah tertangkap",
        jenis("a.jsx", "<b>{x.toFixed(2)} kg</b><i>{r.variance_pct}%</i> `${it.quantity} ${it.unit}` <u>{Number(s.warn_pct ?? 0)}%</u> `${r.qty} roll`") == ["tampil"] * 5)
    cek("angka lewat pembentuk bersama, ukuran di layar, dan nilai atribut dibiarkan",
        jenis("a.jsx", "{formatPct(r.pct)} {formatQty(r.qty)} {r.unit} <i style={{ width: `${pct}%` }} /> <A qty={r.qty} {...sama} /> ${g.lat.toFixed(6)}, { a: x.toFixed(2) }") == [])
    cek("setiap pengecualian punya alasan", all(a.strip() for t in (BULAT, LAIN) for d in t.values() for a in d.values()))
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
