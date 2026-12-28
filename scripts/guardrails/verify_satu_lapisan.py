#!/usr/bin/env python3
"""INV-UI-20 — satu pengatur lapisan: jendela yang dibuka terakhir selalu di atas, termasuk jendela bawaan pustaka.

Kerusakan yang dicegah (T-29, 28 Des 2026): dua pengatur berjalan bersamaan (`utils/lapisan.js` mulai 60, `utils/overlayStack.js`
mulai 1000) ditambah angka tetap 245 di pemilih kain dasar. Pemilihnya muncul di belakang form yang membukanya, form itu ikut terkunci,
dan Esc menutup keduanya. Sekarang tiap jendela meminta angkanya lewat `useZLapis` (`utils/lapisan.js`).

Yang diperiksa (statik):
  A. pengatur kedua tidak kembali: `utils/overlayStack.js` tidak ada, dan hanya `utils/lapisan.js` yang menentukan angka jendela;
  B. tiap jendela (`modal-overlay`, `m-sheet-wrap`, `fixed inset-0`) ber-`style={{ zIndex: … }}` dari `useZLapis`, tanpa kelas `z-…`;
  C. `components/ui/dialog.jsx`: latar dan isinya memakai `useZLapis`, Esc-nya `useEscapeClose`; pemakainya tidak mengirim kelas `z-…`;
  E. tiap jendela digambar di luar isi halaman lewat `components/JendelaPortal.jsx`. Angka lapisan hanya berlaku di dalam wadah yang membuat lapisannya
     sendiri: jendela yang digambar di dalam kolom Aksi yang menempel tertutup kepala tabel (jendela Tahan roll, 28 Des 2026);
  D. angka 1000 ke atas hanya milik pemberitahuan dan panduan, dan urutannya jendela < pemberitahuan < panduan < daftar pilihan.

Bukti di peramban (titik tengah benar-benar terlihat): `scripts/ui/uji_lapisan.js`.

    python scripts/guardrails/verify_satu_lapisan.py [--self-test]
"""
import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import FRONTEND, Guard, B, G, R, X  # noqa: E402
from verify_escape_layers import _buang_komentar  # noqa: E402

SRC = FRONTEND / "src"
PENGATUR, DIALOG = "utils/lapisan.js", "components/ui/dialog.jsx"
TOAST, PANDUAN, GAYA = "components/ui/toast.jsx", "components/GuidedTour.jsx", "styles/components.css"
#: `fixed inset-0` yang bukan jendela → alasannya.
BUKAN_JENDELA = {
    PANDUAN: "panduan selalu di atas semua jendela (9998 ke atas)",
    "components/TourMenu.jsx": "penutup bening di belakang menu Bantuan (`-z-10` di dalam tombolnya)",
}
PORTAL = "components/JendelaPortal.jsx"
#: Jendela yang boleh digambar di tempatnya → alasannya.
TANPA_PORTAL = {
    "features/rfid/RfidGateMonitorView.jsx": "layar penuh monitor gerbang itu sendiri, bukan jendela di atas halaman; tidak pernah dibuka dari dalam tabel",
}
JENDELA = re.compile(r"(?<![\w-])(?:modal-overlay|m-sheet-wrap)(?![\w-])|(?<![\w-])fixed\s+inset-0(?![\w-])")
KELAS_Z = re.compile(r"(?<![\w-])!?-?z-(?:\[-?\d+\]|\d+)(?![\w-])")
ANGKA = re.compile(r"(?<![\w-])!?z-\[(\d+)\]|zIndex:\s*[\"']?(\d+)")


def _tag(teks: str, i: int) -> str:
    """Tag JSX yang memuat posisi `i`: dari `<nama` sampai `>` penutupnya (kurung kurawal dan tanda kutip dilewati)."""
    a = max((m.start() for m in re.finditer(r"<[A-Za-z]", teks[:i])), default=0)
    dalam, kutip, j = 0, "", a
    while j < len(teks):
        c = teks[j]
        if kutip:
            kutip = "" if c == kutip else kutip
        elif c in "\"'`":
            kutip = c
        elif c == "{":
            dalam += 1
        elif c == "}":
            dalam -= 1
        elif c == ">" and dalam == 0 and teks[j - 1] != "=":
            break
        j += 1
    return teks[a:j + 1]


def periksa(rel: str, isi: str) -> List[str]:
    kode, out = _buang_komentar(isi), []
    if rel == PENGATUR:
        return out
    if re.search(r"\.style\.zIndex\s*=(?!=)", kode):
        out.append("menulis `style.zIndex` sendiri. Angka jendela hanya dari `useZLapis` (`utils/lapisan`).")
    if rel == DIALOG:
        if len(re.findall(r"useZLapis\(\)", kode)) != 2:
            out.append("latar dan isi jendela pustaka harus masing-masing memakai `useZLapis()`.")
        if "useEscapeClose(" not in kode or not re.search(r"onEscapeKeyDown=\{[^}]*\{[^}]*preventDefault\(\)", kode):
            out.append("Esc jendela pustaka harus lewat `useEscapeClose` (dan Esc bawaan pustakanya dimatikan).")
        if KELAS_Z.search(kode):
            out.append("jendela pustaka memakai kelas `z-…` tetap.")
        return out
    if rel not in BUKAN_JENDELA:
        for m in JENDELA.finditer(kode):
            tag = _tag(kode, m.start())
            if not re.match(r"<[a-z]", tag) or "className" not in tag:
                continue
            if KELAS_Z.search(tag):
                out.append(f"jendela memakai kelas lapisan tetap `{KELAS_Z.search(tag).group(0)}`. Pakai `useZLapis`.")
            elif not re.search(r"zIndex:\s*[A-Za-z_]\w*", tag) or "useZLapis(" not in kode:
                out.append("jendela tanpa `style={{ zIndex: z }}` dari `useZLapis`: akan tertutup jendela lain.")
            elif rel not in TANPA_PORTAL and "<JendelaPortal" not in kode:
                out.append("jendela digambar di tempat tombolnya. Bungkus dengan `<JendelaPortal>`: di dalam kolom yang menempel ia tertutup kepala tabel.")
    for m in re.finditer(r"<DialogContent\b", kode):
        if KELAS_Z.search(_tag(kode, m.end())):
            out.append("`<DialogContent>` diberi kelas `z-…`: lapisannya sudah diurus `ui/dialog`.")
    if rel not in (TOAST, PANDUAN):
        for a, b in ANGKA.findall(kode):
            if int(a or b) >= 1000:
                out.append(f"angka lapisan tetap {a or b}. Angka 1000 ke atas hanya untuk pemberitahuan dan panduan.")
    return out


def urutan(berkas: Dict[str, str]) -> List[str]:
    ambil = lambda rel, pola: [int(n) for n in re.findall(pola, berkas.get(rel, ""))]  # noqa: E731
    dasar = ambil(PENGATUR, r"const DASAR = (\d+)")
    toast = ambil(TOAST, r"kn-pemberitahuan[^\"]*z-\[(\d+)\]")
    panduan = ambil(PANDUAN, r"z-\[(\d+)\]")
    daftar = ambil(GAYA, r"\[data-radix-popper-content-wrapper\]\s*\{\s*z-index:\s*(\d+)\s*!important")
    if not (dasar and toast and panduan and daftar):
        return ["urutan lapisan tidak terbaca (lapisan.js, toast.jsx, GuidedTour.jsx, components.css)."]
    if not dasar[0] < min(toast) <= max(toast) < min(panduan) <= max(panduan) < daftar[0]:
        return [f"urutan lapisan salah: jendela {dasar[0]}, pemberitahuan {toast}, panduan {panduan}, daftar pilihan {daftar[0]}."]
    return []


def scan() -> Guard:
    g = Guard("INV-UI-20", "satu pengatur lapisan: yang dibuka terakhir selalu di atas")
    berkas = {str(p.relative_to(SRC)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="ignore")
              for p in sorted(SRC.rglob("*")) if p.suffix in (".js", ".jsx", ".css") and "__tests__" not in p.parts}
    if "utils/overlayStack.js" in berkas:
        g.add("utils/overlayStack.js — pengatur lapisan kedua kembali. Satu-satunya pengatur `utils/lapisan.js`.")
    for rel, isi in berkas.items():
        if rel.endswith(".css"):
            continue
        g.bump()
        for v in periksa(rel, isi):
            g.add(f"{rel} — {v}")
    if "createPortal(" not in berkas.get(PORTAL, "") or "onClick={henti}" not in berkas.get(PORTAL, "") or "onSubmit={henti}" not in berkas.get(PORTAL, ""):
        g.add(f"{PORTAL} — jendela harus digambar lewat `createPortal`, dan klik serta kirim-formulirnya tidak naik ke baris tabel atau formulir di belakangnya.")
    for rel in TANPA_PORTAL:
        if not JENDELA.search(berkas.get(rel, "")):
            g.add(f"{rel} — tertulis di TANPA_PORTAL tetapi tidak lagi punya jendela. Hapus dari daftar.")
    for v in urutan(berkas):
        g.add(v)
    return g


def self_test() -> int:
    impor = 'import { useZLapis } from "@/utils/lapisan";\nconst z = useZLapis(open);\n'
    isi = '<div className="modal-overlay fixed inset-0" style={{ zIndex: z }} {...overlayDismiss(() => tutup())}>x</div>'
    benar = impor + f"<JendelaPortal>{isi}</JendelaPortal>"
    n = lambda isi, rel="features/x/A.jsx": len(periksa(rel, isi))  # noqa: E731
    dialog = (SRC / DIALOG).read_text(encoding="utf-8")
    dasar = {PENGATUR: "const DASAR = 1000;", TOAST: '"kn-pemberitahuan fixed z-[9000]"', PANDUAN: "z-[9998] z-[10001]",
             GAYA: "[data-radix-popper-content-wrapper] { z-index: 100000 !important; }"}
    kasus = [
        ("jendela dengan `useZLapis` → hijau", n(benar) == 0),
        ("jendela digambar di tempat tombolnya → MERAH", n(impor + isi) >= 1),
        ("lembar HP tanpa lapisan → MERAH", n('<div className="m-sheet-wrap">x</div>') == 1),
        ("`fixed inset-0` berkelas `z-[180]` → MERAH", n('<div className="fixed inset-0 z-[180] flex">x</div>') == 1),
        ("jendela berangka tetap di `style` → MERAH", n('<div className="modal-overlay" style={{ zIndex: 60 }}>x</div>') == 1),
        ("`zIndex` dari variabel tanpa `useZLapis` → MERAH", n('const z = 5;\n<div className="modal-overlay" style={{ zIndex: z }}>x</div>') == 1),
        ("`<DialogContent>` diberi `!z-[245]` → MERAH", n('<DialogContent data-testid={`${t}-d`} className="!z-[245] flex">x</DialogContent>') == 1),
        ("`overlayClassName=\"!z-[240]\"` → MERAH", n('<Dialog open><DialogContent overlayClassName="!z-[240]" className="flex">x</DialogContent></Dialog>') == 1),
        ("pengamat yang menulis `style.zIndex` → MERAH", n("el.style.zIndex = String(top);", "utils/lain.js") == 1),
        ("angka 5000 di layar → MERAH", n('<span className="absolute z-[5000]">x</span>') == 1),
        ("lapisan kecil di dalam kartu (`z-10`) → hijau", n('<div className="sticky top-0 z-10">x</div>') == 0),
        ("sebutan di komentar → hijau", n("// dulu `fixed inset-0 z-[180]` buatan sendiri\nconst a = 1;") == 0),
        ("jendela pustaka tanpa `useZLapis` di isinya → MERAH", n(dialog.replace("const z = useZLapis()", "const z = 50", 1), DIALOG) == 1),
        ("jendela pustaka tanpa `useEscapeClose` → MERAH", n(dialog.replace("useEscapeClose(terbuka", "tidakAda(terbuka"), DIALOG) == 1),
        ("urutan benar → hijau, pemberitahuan di bawah jendela → MERAH",
         urutan(dasar) == [] and len(urutan({**dasar, TOAST: '"kn-pemberitahuan z-[900]"'})) == 1),
        ("kode nyata saat ini HIJAU", not scan().violations),
    ]
    print(f"{B}== SELF-TEST INV-UI-20 =={X}")
    for nama, ok in kasus:
        print(f"  [{G + 'PASS' + X if ok else R + 'FAIL' + X}] {nama}")
    return sum(1 for _, ok in kasus if not ok)


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    raise SystemExit(scan().finish())
