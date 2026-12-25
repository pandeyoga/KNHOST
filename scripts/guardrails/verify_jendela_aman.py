#!/usr/bin/env python3
"""INV-UI-17 — JENDELA YANG MENGIRIM TERTUTUP HANYA BILA BERHASIL, DAN TIDAK MENGOSONGKAN DIRI (P1-D, Des 2026).

Dua kekeliruan yang membuat ketikan orang hilang:
  A. Menutup tanpa melihat hasil: `onSubmitOrder(isi); onClose();`, `setBuka(null); await axios.post(…)`, atau
     `await act(…); setBuka(null)` padahal `act` menelan galatnya. Server menolak → jendela sudah kosong.
     Pakai `useKirim` (hooks/useKirim.js) atau `tutupBilaBerhasil` (utils/tutupBilaBerhasil.js).
  B. Isi awal dipasang ulang setiap induk digambar ulang: `useEffect(() => { setNama(""); … }, [open, doc])` dengan `doc`
     objek dari induk, atau pemuatan yang bergantung pada fungsi dari induk (`onError`).
     Pakai `useSaatBuka(open && doc?.id, …)` dan `useTerbaru(onError)` (hooks/useSaatBuka.js).

Yang memang boleh didaftarkan di `BOLEH` beserta alasannya. Kunci = berkas + aturan + nama yang dipanggil / dipantau.

Pakai:
    python scripts/guardrails/verify_jendela_aman.py
    python scripts/guardrails/verify_jendela_aman.py --self-test
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, G, R, X  # noqa: E402
from _ratchet import iter_sources, strip_comments  # noqa: E402
from verify_ui_baku import atribut  # noqa: E402

RINCIAN = "jendela rincian tanpa isian; konfirmasinya sudah dijawab dan galatnya tampil di daftarnya"
FOKUS = "hanya jalan saat ada dokumen tujuan, dan tujuannya dibersihkan di efek yang sama"
BOLEH: dict[str, dict[str, str]] = {
    "components/ExportMenu.jsx": {"menutup dulu:setOpen": "menu unduh, tanpa isian; galat unduhnya lewat pemberitahuan"},
    "features/crm/CustomerFormModal.jsx": {"menutup dulu:setKembar": "pelanggannya sudah tersimpan; foto yang gagal membuat jendela utama tetap terbuka"},
    "features/documents/PratinjauDokumen.jsx": {"menutup dulu:setIsi": "isi pratinjau dikosongkan sebelum dimuat ulang, bukan isian"},
    "features/finance/PostingFailuresView.jsx": {"menutup dulu:setRinci": RINCIAN},
    "features/incentive/CapaianSourcesPanel.jsx": {"isian diisi ulang:request": "berganti hanya saat rincian lain dibuka; centangnya memang mulai lagi"},
    "features/inventory/bs/BsPenghapusanView.jsx": {"isian diisi ulang:awal": "saringan awal dari tautan, bukan isian"},
    "features/pos/CheckoutDrawer.jsx": {
        "isian diisi ulang:cart": "isi keranjang berubah: pembagian kiriman yang lama memang tidak berlaku lagi",
        "isian diisi ulang:selectedCustomer": "pratinjau stok, lot, dan kredit dari server, bukan isian"},
    "features/purchasing/CashManagementView.jsx": {"menutup dulu:setRinci": RINCIAN},
    "features/purchasing/GrIrView.jsx": {"menutup dulu:setBuka": RINCIAN},
    "features/rfid/U300RadioForm.jsx": {"isian diisi ulang:source": "berganti hanya saat orang memilih sumber setelan lain"},
    "features/tanya/TanyaKnView.jsx": {"menutup dulu:setPack": "jawaban lama dikosongkan, bukan jendela", "menutup dulu:setActive": "jawaban lama dikosongkan, bukan jendela"},
    "features/wms/grn/GoodsReceiptsView.jsx": {"fungsi induk memicu muat ulang:onClearFocus": FOKUS},
    "features/wms/repair/RepairOrdersView.jsx": {"fungsi induk memicu muat ulang:onClearFocus": FOKUS},
}

# Penampung galat, kesibukan, dan hasil/pratinjau: mengosongkannya sebelum mengirim memang benar, itu bukan jendela.
SEMENTARA = re.compile(r"Err|Galat|Gagal|Salah|Msg|Pesan|Notice|Busy|Sibuk|Loading|Reading|Saving|Submitting|Hasil|Result|Info|Warn|Flash|Ok\b"
                       r"|Preview|Pv\b|Copied|Data\b|Missing|Summary|Applied|Rows|BudgetCheck|Answer|TanpaHpp")
# Memuat ulang, bertanya, dan kabar ke induk SESUDAH tersimpan: bukan kiriman.
MUAT = re.compile(r"load|muat|refresh|reload|segar|fetch|ambil|open[A-Z]|buka|show|view|ask|confirm|tanya|changed|onUbah|^done|onDone|onSaved|onReload|onCreate"
                  r"|selesai|tersimpan|\.get$|Promise|setTimeout|\.text$|\.json$|arrayBuffer|clipboard", re.I)
# Melempar galat sendiri: baris penutup sesudahnya tidak ikut jalan saat gagal.
MELEMPAR = re.compile(r"^axios\.|\.send$|Api\.")
RE_KIRIM_PROP = re.compile(r"(?<![\w.])on(?:Submit\w*|Save|Send|Create|Confirm|Reject|Approve|Decide|Cancel|Delete)(?:\?\.)?\(")
RE_TUTUP = re.compile(r"\s*(?:(?:onClose|close|tutup)(?:\?\.)?\(\s*\)|(set[A-Z]\w*)\(\s*(?:null|false)\s*\))")
RE_TUTUP_DULU = re.compile(r"(?<![\w.])(set[A-Z]\w*)\(\s*(?:null|false)\s*\)\s*;")
RE_AWAIT = re.compile(r"(?<![\w.])await\s+([\w.?]+)\(")
RE_EFEK = re.compile(r"(?<![\w.])(useEffect|useCallback)\(")
RE_KOMPONEN = re.compile(r"(?:function\s+[A-Z]\w*\s*\(|const\s+[A-Z]\w*\s*=\s*(?:memo\()?\(?\s*)\{")
RE_JENDELA = re.compile(r"<(?:FormModal|DetailModal|DetailPopup|ConfirmModal|Dialog|Sheet)\b")
RE_SETTER = re.compile(r"(?<![\w.])set(?!Timeout\(|Interval\()[A-Z]\w*\(")


def topeng(code: str) -> str:
    """Isi teks dan templat dikosongkan (panjang tetap) supaya kurung di dalamnya tidak ikut dihitung."""
    out, i, n = list(code), 0, len(code)
    while i < n:
        q = code[i]
        if q in "\"'`" and not (q == "'" and i and code[i - 1].isalpha()):
            j = i + 1
            while j < n and code[j] != q:
                if q != "`" and code[j] == "\n":
                    break
                j += 2 if code[j] == "\\" else 1
            for k in range(i + 1, min(j, n)):
                if out[k] != "\n":
                    out[k] = " "
            i = j + 1
        else:
            i += 1
    return "".join(out)


def pasangan(m: str, buka: int) -> int:
    """Indeks penutup kurung yang dibuka di `buka` (-1 bila tidak ketemu)."""
    tutup = {"(": ")", "{": "}", "[": "]"}[m[buka]]
    dalam = 0
    for i in range(buka, len(m)):
        if m[i] == m[buka]:
            dalam += 1
        elif m[i] == tutup:
            dalam -= 1
            if dalam == 0:
                return i
    return -1


def awal_pernyataan(m: str, i: int) -> bool:
    kiri = m[:i].rstrip()
    return not kiri or kiri[-1] in ";{}"


def di_luar_kurung(isi: str) -> str:
    """Badan efek tanpa isi kurung `( … )`: yang tersisa jalan langsung, bukan nanti di dalam `.then(…)`."""
    out, dalam = [], 0
    for c in isi:
        if c == ")":
            dalam -= 1
        if dalam == 0 or c in "()":
            out.append(c)
        if c == "(":
            dalam += 1
    return "".join(out)


def dalam_try(m: str, i: int) -> bool:
    """Apakah posisi `i` di dalam `try {` pada fungsi yang sama."""
    dalam = 0
    while i > 0:
        i -= 1
        if m[i] == "}":
            dalam += 1
        elif m[i] == "{":
            if dalam:
                dalam -= 1
                continue
            kiri = m[:i].rstrip()
            if re.search(r"\btry$", kiri):
                return True
            if kiri.endswith("=>") or re.search(r"\bfunction\b[^{}]*\)$", kiri[-300:]):
                return False
    return False


def sisa_blok(m: str, i: int) -> str:
    """Teks dari `i` sampai penutup blok yang memuatnya."""
    dalam = 0
    for j in range(i, len(m)):
        if m[j] in "{([":
            dalam += 1
        elif m[j] in "})]":
            if dalam == 0:
                return m[i:j]
            dalam -= 1
    return m[i:]


def menutup(teks: str) -> bool:
    t = RE_TUTUP.match(teks)
    return bool(t) and not (t.group(1) and SEMENTARA.search(t.group(1)))


def temuan(text: str) -> list[tuple[int, str, str]]:
    """[(nomor baris, aturan, nama)]"""
    m = topeng(strip_comments(text))
    impor = set(re.findall(r"\w+", " ".join(re.findall(r"\bimport\s+([^;]*?)\s+from\b", m))))   # fungsi API dari berkas lain melempar galatnya
    hasil: list[tuple[int, str, str]] = []
    baris = lambda i: m[:i].count("\n") + 1  # noqa: E731
    # A1 — mengirim lewat prop tanpa menunggu, lalu menutup.
    for k in RE_KIRIM_PROP.finditer(m):
        akhir = pasangan(m, k.end() - 1)
        if awal_pernyataan(m, k.start()) and akhir > 0 and m[akhir + 1:akhir + 2] == ";" and menutup(m[akhir + 2:]):
            hasil.append((baris(k.start()), "tidak ditunggu", re.sub(r"\W", "", k.group(0))))
    # A2 — menutup dulu, baru mengirim di blok yang sama.
    for k in RE_TUTUP_DULU.finditer(m):
        if SEMENTARA.search(k.group(1)) or not awal_pernyataan(m, k.start()):
            continue
        for a in RE_AWAIT.finditer(sisa_blok(m, k.end())):
            if not MUAT.search(a.group(1)):
                hasil.append((baris(k.start()), "menutup dulu", k.group(1)))
                break
    # A3 — hasil kiriman dibuang di luar `try`, lalu menutup.
    for k in RE_AWAIT.finditer(m):
        nama = k.group(1)
        akhir = pasangan(m, k.end() - 1)
        if akhir < 0 or MUAT.search(nama) or MELEMPAR.search(nama) or nama in impor or not awal_pernyataan(m, k.start()) or m[akhir + 1:akhir + 2] != ";" or dalam_try(m, k.start()):
            continue
        if menutup(m[akhir + 2:]):
            hasil.append((baris(k.start()), "hasil dibuang", nama))
    # B — efek yang mengisi isian bergantung objek / fungsi dari induk.
    komponen = [(k.end() - 1, pasangan(m, k.end() - 1)) for k in RE_KOMPONEN.finditer(m)]
    jendela = bool(RE_JENDELA.search(m))
    for k in RE_EFEK.finditer(m):
        akhir = pasangan(m, k.end() - 1)
        isi = m[k.end():akhir]
        d = re.search(r",\s*\[([^\[\]]*)\]\s*,?\s*$", isi)
        if akhir < 0 or not d or not RE_SETTER.search(isi):
            continue
        milik = [(a, b) for a, b in komponen if a < k.start() and b > 0]
        if not milik:
            continue
        a, b = milik[-1]
        props = {re.split(r"[:=\s]", p.strip())[0] for p in re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", "", m[a + 1:b]).split(",") if p.strip()}
        for dep in (x.strip() for x in d.group(1).split(",")):
            if dep not in props:
                continue
            if re.fullmatch(r"on[A-Z]\w*", dep) and re.search(r"\bawait\b|axios|\.then\(", isi) and jalan_sendiri(m, k):
                hasil.append((baris(k.start()), "fungsi induk memicu muat ulang", dep))
            elif jendela and k.group(1) == "useEffect" and not dep.startswith("focus") \
                    and re.search(rf"(?<![\w.]){re.escape(dep)}\??\.[A-Za-z_]", m) \
                    and any(not SEMENTARA.search(x) for x in RE_SETTER.findall(di_luar_kurung(isi[isi.find("=>") + 2:]))):
                hasil.append((baris(k.start()), "isian diisi ulang", dep))
    return sorted(set(hasil))


def jalan_sendiri(m: str, k: re.Match) -> bool:
    """Efek, atau `useCallback` yang dipanggil sebuah efek (`useEffect(() => { load(); }, [load])`)."""
    if k.group(1) == "useEffect":
        return True
    nama = re.search(r"const\s+(\w+)\s*=\s*$", m[:k.start()])
    return bool(nama) and bool(re.search(rf"useEffect\([^;]*?\b{nama.group(1)}\(", m))


def fungsi_tetap(sumber: dict[str, str], rel: str, nama: str) -> bool:
    """Semua induk mengoper fungsi yang tidak berganti (`setX` atau hasil `useCallback`) → tidak memicu apa-apa."""
    pemakai = 0
    for kom in re.findall(r"export\s+(?:default\s+)?function\s+([A-Z]\w*)", sumber[rel]):
        for induk in sumber.values():
            for t in re.finditer(rf"<{kom}\b", induk):
                k = re.search(rf"\b{nama}=\{{([^{{}}]*)\}}", atribut(induk, t.end()))
                if not re.search(rf"\b{nama}=", atribut(induk, t.end())):
                    continue
                pemakai += 1
                v = k.group(1).strip() if k else ""
                if not (re.fullmatch(r"set[A-Z]\w*", v) or v and re.search(rf"const\s+{re.escape(v)}\s*=\s*useCallback\(", induk)
                        or v and re.search(rf"function\s+\w+\(\{{[^)]*\b{re.escape(v)}\b", induk) and v == nama):
                    return False
    return True


SARAN = {"tidak ditunggu": "tunggu hasilnya: useKirim", "menutup dulu": "tutup sesudah berhasil: tutupBilaBerhasil / useKirim",
         "hasil dibuang": "tutup hanya bila berhasil: tutupBilaBerhasil", "isian diisi ulang": "pakai useSaatBuka dengan id-nya",
         "fungsi induk memicu muat ulang": "bungkus dengan useTerbaru"}


def main() -> int:
    g = Guard("INV-UI-17", "jendela tertutup hanya bila berhasil dan tidak mengosongkan diri saat induknya digambar ulang")
    ada: dict[str, set[str]] = {}
    sumber = dict(iter_sources(lambda rel: False))
    for rel, text in sumber.items():
        g.bump()
        for no, aturan, nama in temuan(text):
            if aturan.startswith("fungsi induk") and fungsi_tetap(sumber, rel, nama):
                continue
            kunci = f"{aturan}:{nama}"
            ada.setdefault(rel, set()).add(kunci)
            if kunci not in BOLEH.get(rel, {}):
                g.add(f"{rel}:{no} [{kunci}] {SARAN[aturan]}")
    for rel, daftar in BOLEH.items():
        for kunci in daftar:
            if kunci not in ada.get(rel, set()):
                g.add(f"BOLEH[{rel}][{kunci}] sudah tidak ada di kode: hapus dari daftar")
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    ambil = lambda t: [(a, n) for _b, a, n in temuan(t)]  # noqa: E731
    cek("kirim tanpa ditunggu lalu menutup = MERAH",
        ambil('const simpan = () => { onSubmitOrder({ a: "}" }); onClose(); };') == [("tidak ditunggu", "onSubmitOrder")])
    cek("kabar sesudah tersimpan lalu menutup = boleh", ambil("const x = () => { onSaved(doc); onClose(); };") == [])
    cek("menutup dulu baru mengirim = MERAH",
        ambil("async function tolak(r) { setTolakTarget(null); try { await axios.post(u, { r }); } catch (e) { setError(e); } }")
        == [("menutup dulu", "setTolakTarget")])
    cek("mengosongkan galat dulu baru mengirim = boleh", ambil("async function x() { setErr(null); await axios.post(u); }") == [])
    cek("menutup lalu memuat daftar = boleh", ambil("async function x() { setBuka(null); await load(); }") == [])
    cek("hasil dibuang lalu menutup = MERAH", ambil("const f = async (r) => { await act(id, r); setTolak(null); };") == [("hasil dibuang", "act")])
    cek("di dalam try (galat meloncat) = boleh", ambil("const f = async (r) => { try { await kirim(r); setTolak(null); } catch (e) { setErr(e); } };") == [])
    modal = "export default function M({ open, doc, onError }) { %s return <FormModal title={doc.name} />; }"
    cek("isian bergantung objek induk = MERAH",
        ambil(modal % 'useEffect(() => { if (!open) return; setTo(""); }, [open, doc]);') == [("isian diisi ulang", "doc")])
    cek("bergantung id-nya = boleh", ambil(modal % 'useEffect(() => { if (!open) return; setTo(""); }, [open, doc.id]);') == [])
    cek("lewat useSaatBuka = boleh", ambil(modal % 'useSaatBuka(open && doc.id, () => { setTo(""); });') == [])
    cek("pemuatan bergantung fungsi induk = MERAH",
        ambil(modal % "const load = useCallback(async () => { try { setData(await axios.get(u)); } catch (e) { onError(e); } }, [onError]); useEffect(() => { load(); }, [load]);")
        == [("fungsi induk memicu muat ulang", "onError")])
    cek("fungsi yang hanya jalan saat tombol ditekan = boleh",
        ambil(modal % "const kirim = useCallback(async () => { setData(await axios.post(u)); onError(); }, [onError]);") == [])
    cek("isian yang diisi jawaban server = boleh",
        ambil(modal % "useEffect(() => { if (!doc.id) return; axios.get(u).then((r) => { setPilihan(r.data); }); }, [doc]);") == [])
    anak = "export default function Anak({ onError }) { return null; }"
    cek("fungsi tetap dari induk (setX / useCallback) dikenali",
        fungsi_tetap({"a": anak, "b": "<Anak onError={setErr} />"}, "a", "onError")
        and fungsi_tetap({"a": anak, "b": "const fail = useCallback(() => {}, []); <Anak onError={fail} />"}, "a", "onError")
        and not fungsi_tetap({"a": anak, "b": "<Anak onError={(e) => setErr(e)} />"}, "a", "onError"))
    cek("setiap pengecualian punya alasan", all(a.strip() for d in BOLEH.values() for a in d.values()))
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
