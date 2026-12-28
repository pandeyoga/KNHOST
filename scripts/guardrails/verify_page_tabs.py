#!/usr/bin/env python3
"""INV-UI-12 — TAB MAKSIMAL 2 TINGKAT: tab/pil buatan sendiri HANYA BOLEH BERKURANG (ratchet, fase 3 · P1, L-01).

MASALAH YANG DICEGAH (audit UI tahap 2, L-01)
==============================================
Satu layar bisa punya bilah hub (pil hitam) → tab layar → pil/segmen → tombol-toggle, dengan EMPAT gaya berbeda.
Aturan fase 3 (§1.4): tingkat 1 = HubTabs (bilah hub), tingkat 2 = `components/PageTabs.jsx`; saringan =
`components/FilterChips.jsx` atau KNSelect, BUKAN tab; kebutuhan tingkat ke-3 → chip, seksi berjudul, atau pop-up.

Pola usang yang dihitung per berkas (komentar diabaikan):
  1. PIL HITAM — kelas aktif `bg-[#1C1C1E]` dipilih lewat ternary dengan `rounded-full` di className yang sama
     (gaya HubTabs lama & segmen buatan sendiri);
  2. TOMBOL-TOGGLE — `x ? "primary-button …" : "secondary-button …"` (tab dibuat dari tombol aksi);
  3. `TabBtn` buatan sendiri (definisi/pemakaian);
  4. `cfg-group-btn` (daftar grup Pusat Pengaturan sebagai tab vertikal).
Jumlah per berkas TIDAK BOLEH NAIK dari baseline; berkas BARU tidak boleh memakai pola itu. Turun = hijau.

Satu aturan tab (pemilik 28 Des 2026, U09, T-42) — dua pemeriksaan tambahan di berkas yang sama:
  INV-UI-13  Tiap hub di `config/hubTabs.js` paling banyak TUJUH tab tampak (tanpa `hidden: true`; komentar diabaikan; tab `lebur` menggantikan
             tab tujuannya, jadi tidak menambah).
             Hub pada baseline `baselines/hub_tab_limit.json` tidak boleh melebihi angka baseline-nya.
  INV-UI-14  Satu bentuk tab. Pindah isi halaman = bilah putih paling atas (`HubTabs`, atau `PageTabs` di layar tanpa tab menu);
             tab kedua = kepala kartu isinya. Letaknya dibaca `hooks/useTempatTab.js`, bukan dipilih layarnya. Karena itu:
             (a) hanya `HubTabs` dan `PageTabs` yang boleh menggambar bilah tab (`tab-bar`, `role="tablist"`, `role="tab"`);
             (b) `FilterChips` tidak dipakai sebagai tab (nilainya `tab`, `bagian`, dan sejenisnya; pil bulat hanya saringan atau isian);
             (c) satu berkas layar tab menu memuat paling banyak satu `PageTabs`/`StatusTabs` di luar jendela (tidak ada tingkat ketiga).
             Letak dan jarak yang sebenarnya diukur di peramban: `scripts/ui/ukur_keadaan.js`, butir "aturan tab".

Pakai:
    python scripts/guardrails/verify_page_tabs.py
    python scripts/guardrails/verify_page_tabs.py --self-test
    python scripts/guardrails/verify_page_tabs.py --update     # kencangkan baseline (hanya turun)
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, G, R, X  # noqa: E402
from _ratchet import (BASE_DIR, SRC, compare, iter_sources, load_baseline, strip_comments,  # noqa: E402
                      tightened, write_baseline)

NAME = "page_tabs"
STANDARD = {"components/PageTabs.jsx", "components/FilterChips.jsx", "components/HubTabs.jsx"}
PILL_ACTIVE = re.compile(r"\?\s*[\"'`][^\"'`]*?bg-\[#1C1C1E\]")
TOGGLE = re.compile(r"\?\s*[\"'`]primary-button[^\"'`]*[\"'`]\s*:\s*[\"'`]secondary-button")
TABBTN = re.compile(r"\bTabBtn\b")
CFG_GROUP = re.compile(r"(?<![\w-])cfg-group-btn(?![\w-])")
NOTE = ("Baseline ratchet INV-UI-12 (pil hitam · tombol-toggle primary/secondary · TabBtn · cfg-group-btn per berkas), "
        "dibuat fase 3 · P1 26 Okt 2026 sesudah HubTabs dibakukan. Hanya boleh TURUN; kencangkan dengan --update (P8).")


def count(text: str) -> int:
    code = strip_comments(text)
    pills = sum(1 for m in PILL_ACTIVE.finditer(code) if "rounded-full" in code[max(0, m.start() - 400):m.end() + 200])
    return pills + len(TOGGLE.findall(code)) + len(TABBTN.findall(code)) + len(CFG_GROUP.findall(code))


# ─── INV-UI-13 (batas tab per hub) & INV-UI-14 (satu bentuk tab) ──────────────────────────────────
MAX_TABS = 7
HUBTABS_REL = "config/hubTabs.js"
ROUTER_REL = "AppViewRouter.jsx"
IMPORTS_REL = "appViewImports.js"
LIMIT_BASE = "hub_tab_limit"
LIMIT_NOTE = ("Baseline INV-UI-13: hub yang masih melebihi tujuh tab tampak. Angka hanya boleh turun (--update). Produk & Harga (8, "
              "yang kedelapan hanya tampil bagi Admin) menunggu rancangan ulangnya.")
# (a) — yang boleh menggambar bilah tab. Dua sisanya bukan bilah tab: daftar jenis tegak di Pusat Persetujuan, dan Produk & Varian yang
# dirancang ulang terpisah (hapus barisnya saat selesai).
PENGGAMBAR = {"components/PageTabs.jsx", "components/HubTabs.jsx", "features/approvals/ApprovalTypeList.jsx", "features/catalog/CatalogWorkspace.jsx"}
GAMBAR_RX = re.compile(r"(?<![\w-])tab-bar(?![\w-])|role=\"tab(?:list)?\"")
# (b) — nama nilai yang berarti "isi mana yang tampil".
CHIP_TAB_RX = re.compile(r"<FilterChips\b(?:[^>]|=>)*?\bvalue=\{(?:tab|activeTab|bagian|bagianAktif|view|section|part|panel|other)\}", re.S)
# (a) — tombol bergaris bawah yang warna garisnya berganti = tab buatan sendiri tanpa `role` (dulu di Antar-PT).
GARIS_TAB_RX = re.compile(r"\bborder-b-2\b[^`]*\?\s*[\"'][^\"']*border-kn-action[^\"']*text-kn-action|\bborder-b-2\b[^`]*\?\s*[\"'][^\"']*text-kn-action[^\"']*border-kn-action")
TAB_JSX_RX = re.compile(r"<(?:PageTabs|StatusTabs)\b")
# (c) — tab di dalam JENDELA yang ditulis di berkas layarnya (tidak dihitung sebagai tingkat halaman).
JENDELA_BERTAB = {"features/finance/BankAccountsView.jsx": 1}
HUB_RX = re.compile(r'^\s{2}"([\w-]+)":\s*\[(.*?)^\s{2}\],', re.S | re.M)
TAB_RX = re.compile(r'\{[^{}]*?\bview:\s*"([\w-]+)"[^{}]*\}')


def hub_visible_tabs(hubtabs_src: str) -> dict:
    """hub → daftar view tab TAMPAK (tanpa `hidden: true`), dari `hubTabs.js` tanpa komentar."""
    code = strip_comments(hubtabs_src)
    out = {}
    for m in HUB_RX.finditer(code):
        out[m.group(1)] = [t.group(1) for t in TAB_RX.finditer(m.group(2))
                           if not re.search(r"\bhidden\s*:\s*true", t.group(0))]
    return out


def hub_tabs_sekaligus(hubtabs_src: str) -> dict:
    """hub → tab yang bisa tampil SEKALIGUS bagi satu orang. `lebur: "x"` = tampil hanya bagi yang tidak punya tab `x` (config/hubTabs.js), jadi
    ia menggantikan `x`, bukan menambahnya. Beberapa tab yang melebur ke tab yang sama: yang tampil bersamaan tetap dihitung."""
    code = strip_comments(hubtabs_src)
    out = {}
    for m in HUB_RX.finditer(code):
        tetap, lebur = [], {}
        for t in TAB_RX.finditer(m.group(2)):
            if re.search(r"\bhidden\s*:\s*true", t.group(0)):
                continue
            ke = re.search(r'\blebur:\s*"([\w-]+)"', t.group(0))
            if ke:
                lebur.setdefault(ke.group(1), []).append(t.group(1))
            else:
                tetap.append(t.group(1))
        out[m.group(1)] = tetap + [v for ke, xs in lebur.items() for v in (xs[1:] if ke in tetap else xs)]
    return out


def tab_limit_violations(hubs: dict, base: dict) -> list:
    out = []
    for hub, tabs in sorted(hubs.items()):
        limit = max(MAX_TABS, int(base.get(hub, 0)))
        if len(tabs) > limit:
            asal = f"baseline {base[hub]}" if hub in base else f"maks {MAX_TABS}"
            out.append(f"hub `{hub}` punya {len(tabs)} tab tampak ({asal}). Layar baru = tab di hub lain, atau satukan "
                       "dua layar (rencana 01 §5 butir 2, U09).")
    return out


def router_components(router_src: str) -> dict:
    """view → nama komponen yang dirender `AppViewRouter.jsx` untuk view itu."""
    code = strip_comments(router_src)
    out = {}
    for m in re.finditer(r"\{([^{}]*?activeView[^{}]*?)&&\s*\(?\s*(?:<>\s*)?<([A-Z]\w*)", code, re.S):
        for v in re.findall(r'"([\w-]+)"', m.group(1)):
            out.setdefault(v, m.group(2))
    return out


def component_files(imports_src: str, router_src: str) -> dict:
    """nama komponen → path impor relatif `src` (lazy di appViewImports.js atau impor langsung di router)."""
    out = {n: p for n, p in re.findall(r'export const (\w+)\s*=\s*lazy\(\(\)\s*=>\s*import\("\./([^"]+)"\)\)', imports_src)}
    for n, p in re.findall(r'import\s+(\w+)\s+from\s+"\./([^"]+)"', router_src):
        out.setdefault(n, p)
    return out


def resolve_src(rel_noext: str):
    for cand in (rel_noext, rel_noext + ".jsx", rel_noext + ".js", rel_noext + "/index.jsx", rel_noext + "/index.js"):
        if (SRC / cand).is_file():
            return cand
    return None


def bentuk_lain(sources) -> list:
    """INV-UI-14 (a) dan (b): `sources` = [(rel, teks)] → daftar pelanggaran."""
    out = []
    for rel, text in sources:
        code = strip_comments(text)
        if rel not in PENGGAMBAR and (GAMBAR_RX.search(code) or GARIS_TAB_RX.search(code)):
            out.append(f"{rel} menggambar bilah tab sendiri. Pakai components/PageTabs.jsx.")
        if CHIP_TAB_RX.search(code):
            out.append(f"{rel} memakai FilterChips sebagai tab. Pindah isi = components/PageTabs.jsx; pil bulat hanya saringan atau isian.")
    return out


def tingkat_ketiga(hubs: dict, router_src: str, imports_src: str, read=None) -> list:
    """INV-UI-14 (c): berkas layar tab menu yang memuat lebih dari satu bilah tab."""
    if read is None:   # berkas nyata di frontend/src
        read, locate = (lambda rel: (SRC / rel).read_text(encoding="utf-8", errors="ignore")), resolve_src
    else:              # uji-diri: berkas tiruan ber-ekstensi .jsx
        locate = lambda rel: rel if rel.endswith((".js", ".jsx")) else rel + ".jsx"  # noqa: E731
    comps, files = router_components(router_src), component_files(imports_src, router_src)
    out = {}
    for view in sorted({v for tabs in hubs.values() for v in tabs}):
        rel = files.get(comps.get(view, ""))
        rel = locate(rel) if rel else None
        n = len(TAB_JSX_RX.findall(strip_comments(read(rel)))) if rel else 0
        if n > JENDELA_BERTAB.get(rel, 0) + 1:
            out.setdefault(rel, []).append(view)
    return [f"{rel} (tab menu: {', '.join(v)}) memuat lebih dari satu bilah tab: tingkat ketiga. Pakai saringan di bilah daftar, bagian "
            "berjudul, atau jendela." for rel, v in sorted(out.items())]


def _load_json(name: str) -> dict:
    p = BASE_DIR / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _write_json(name: str, data: dict) -> None:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    (BASE_DIR / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def check_mnt1() -> tuple:
    """→ (kode keluar, pelanggaran INV-UI-13, pelanggaran INV-UI-14)."""
    hub_src = (SRC / HUBTABS_REL).read_text(encoding="utf-8")
    router_src = (SRC / ROUTER_REL).read_text(encoding="utf-8")
    imports_src = (SRC / IMPORTS_REL).read_text(encoding="utf-8")
    hubs = hub_visible_tabs(hub_src)
    limit_base = (_load_json(LIMIT_BASE).get("hubs") or {})
    g13 = Guard("INV-UI-13", f"paling banyak {MAX_TABS} tab tampak per hub (baseline hanya boleh turun)")
    g13.bump(len(hubs))
    if not hubs:
        g13.add("HUB_TABS tidak terbaca dari config/hubTabs.js (format berubah?) — perbarui penjaga ini.")
    sekaligus = hub_tabs_sekaligus(hub_src)
    for v in tab_limit_violations(sekaligus, limit_base):
        g13.add(v)
    over = {h: len(t) for h, t in sekaligus.items() if len(t) > MAX_TABS}
    print(f"  hub > {MAX_TABS} tab: {over or '-'} (baseline {limit_base or '-'})")
    g14 = Guard("INV-UI-14", "satu bentuk tab: bilah atas, lalu kepala kartu; tidak ada bilah buatan sendiri, pil sebagai tab, atau tingkat ketiga")
    sources = list(iter_sources(lambda r: False))
    g14.bump(len(sources))
    for v in bentuk_lain(sources) + tingkat_ketiga(hubs, router_src, imports_src):
        g14.add(v)
    if "--update" in sys.argv and not g13.violations:
        _write_json(LIMIT_BASE, {"_catatan": LIMIT_NOTE, "hubs": {h: min(n, len(sekaligus.get(h, []))) for h, n in
                                                                  limit_base.items() if len(sekaligus.get(h, [])) > MAX_TABS}})
        print("  baseline INV-UI-13 dikencangkan.")
    return g13.finish() | g14.finish(), len(g13.violations), len(g14.violations)


def current_counts() -> dict:
    out = {}
    for rel, text in iter_sources(lambda r: r in STANDARD):
        n = count(text)
        if n:
            out[rel] = n
    return out


def main() -> int:
    cur = current_counts()
    if "--init" in sys.argv:
        p = write_baseline(NAME, cur, NOTE)
        print(f"baseline ditulis: {p} ({len(cur)} berkas, {sum(cur.values())} pola)")
        return 0
    base = load_baseline(NAME)
    g = Guard("INV-UI-12", "tab maksimal 2 tingkat — tab/pil buatan sendiri hanya boleh berkurang")
    if not (BASE_DIR / f"{NAME}.json").exists():   # baseline kosong (0 pola) = sudah bersih, bukan hilang
        g.add("baseline scripts/guardrails/baselines/page_tabs.json tidak ada — jalankan dengan --init SEKALI.")
        return g.finish()
    g.bump(len(cur) + len(base))
    naik, baru, turun = compare(cur, base)
    for rel, n, b in naik:
        g.add(f"{rel} — tab/pil buatan sendiri NAIK {b} → {n}. Tingkat 2 = PageTabs; saringan = FilterChips/KNSelect.")
    for rel, n, _ in baru:
        g.add(f"{rel} — berkas BARU memakai tab/pil buatan sendiri ({n}×). Pakai components/PageTabs.jsx "
              "(tab) atau components/FilterChips.jsx (saringan).")
    print(f"  berkas berpola: {len(cur)} (baseline {len(base)}) · pola: {sum(cur.values())} (baseline {sum(base.values())})")
    if turun:
        print(f"  turun di {len(turun)} berkas (ratchet bisa dikencangkan dengan --update):")
        for rel, n, b in turun[:12]:
            print(f"    ↓ {rel}: {b} → {n}")
    if "--update" in sys.argv and not naik and not baru:
        p = write_baseline(NAME, tightened(cur, base), NOTE)
        print(f"  baseline dikencangkan: {p}")
    rc = g.finish()
    rc13_14, n13, n14 = check_mnt1()   # MN-T1 — INV-UI-13 & INV-UI-14
    total = len(g.violations) + n13 + n14
    # Satu baris ringkasan terakhir (dibaca alat penghitung penjaga): jumlah gabungan tiga invarian berkas ini.
    print(f"{G + '[PASS]' if not total else R + '[FAIL]'}{X} {total} pelanggaran total "
          f"(INV-UI-12 {len(g.violations)} · INV-UI-13 {n13} · INV-UI-14 {n14})")
    return rc | rc13_14


def self_test() -> int:
    gagal = 0

    def cek(nama, ok):
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    pill = ('<button className={`px-3 py-1 rounded-full border ${on ? "bg-[#1C1C1E] text-white" : "bg-white"}`}>A</button>')
    cek("pil hitam aktif (rounded-full + ternary) terhitung", count(pill) == 1)
    cek("bg-[#1C1C1E] tanpa ternary (tombol gelap biasa) tidak dihitung",
        count('<button className="rounded-full bg-[#1C1C1E] text-white">Bayar</button>') == 0)
    cek("tombol-toggle primary/secondary terhitung",
        count('<button className={tab === k ? "primary-button !py-1.5" : "secondary-button !py-1.5"} />') == 1)
    cek("primary-button biasa tidak dihitung", count('<button className="primary-button !py-1.5">Simpan</button>') == 0)
    cek("TabBtn & cfg-group-btn terhitung", count('const TabBtn = () => <button className="cfg-group-btn" />;\n<TabBtn />') == 3)
    cek("komentar tidak dihitung", count('// dulu TabBtn + "cfg-group-btn"\n/* rounded-full ? "bg-[#1C1C1E]" */') == 0)
    naik, baru, turun = compare({"a.jsx": 2, "n.jsx": 1}, {"a.jsx": 1, "b.jsx": 3})
    cek("naik + berkas baru → merah; turun dicatat", naik == [("a.jsx", 2, 1)] and baru == [("n.jsx", 1, 0)] and turun == [("b.jsx", 0, 3)])
    # MN-T1 — INV-UI-13
    def hubsrc(name, n, hidden=0, comment=0):
        tabs = "".join(f'    {{ view: "v{i}", label: "T{i}", roles: ["admin"] }},\n' for i in range(n))
        tabs += "".join(f'    {{ view: "h{i}", label: "H{i}", roles: ["admin"], hidden: true, aliasOf: "v0" }},\n' for i in range(hidden))
        tabs += "".join(f'    // {{ view: "c{i}", label: "C{i}", roles: ["admin"] }},\n' for i in range(comment))
        return f'export const HUB_TABS = {{\n  "{name}": [\n{tabs}  ],\n}};\n'
    cek("INV-UI-13: hub 7 tab (+ tersembunyi & komentar) → hijau",
        tab_limit_violations(hub_visible_tabs(hubsrc("x", 7, hidden=2, comment=3)), {}) == [])
    cek("INV-UI-13: hub 8 tab → merah", len(tab_limit_violations(hub_visible_tabs(hubsrc("x", 8)), {})) == 1)
    cek("INV-UI-13: hub baseline 8 → hijau", tab_limit_violations(hub_visible_tabs(hubsrc("pp", 8)), {"pp": 8}) == [])
    cek("INV-UI-13: hub baseline 8 menjadi 9 → merah",
        len(tab_limit_violations(hub_visible_tabs(hubsrc("pp", 9)), {"pp": 8})) == 1)
    def lebur(n, *ke):
        return hubsrc("x", n).replace("  ],", "".join(f'    {{ view: "l{i}", label: "L", roles: ["admin"], lebur: "{k}" }},\n' for i, k in enumerate(ke)) + "  ],")
    cek("INV-UI-13: tab yang melebur ke tab lain tidak menambah; dua yang melebur ke tab yang sama menambah satu; tujuannya tidak ada → dihitung",
        [len(hub_tabs_sekaligus(lebur(7, *k))["x"]) for k in (["v0"], ["v0", "v0"], ["lain"])] == [7, 8, 8])
    # MN-T1 — INV-UI-14
    hubs = hub_visible_tabs('export const HUB_TABS = {\n  "h": [\n    { view: "a", label: "A", roles: ["admin"] },\n'
                            '    { view: "b", label: "B", roles: ["admin"], hidden: true, aliasOf: "a" },\n  ],\n};\n')
    router = ('{activeView === "a" && <AView x={1} />}\n{activeView === "b" && <BView />}\n'
              '{(activeView === "z" || activeView === "a2") && (\n  <ZView />\n)}\n')
    imports = ('export const AView = lazy(() => import("./features/x/AView"));\n'
               'export const BView = lazy(() => import("./features/x/BView"));\n')
    satu, dua = "<PageTabs tabs={[]} />", "<PageTabs tabs={[]} />\n<StatusTabs tabs={[]} />"
    baca = lambda isi: (lambda rel: isi)  # noqa: E731
    cek("INV-UI-14: satu PageTabs di layar tab menu (kepala kartu) → hijau", tingkat_ketiga(hubs, router, imports, read=baca(satu)) == [])
    cek("INV-UI-14: dua bilah tab di layar tab menu → merah", len(tingkat_ketiga(hubs, router, imports, read=baca(dua))) == 1)
    cek("INV-UI-14: tab tersembunyi (alias) dan komentar tidak dihitung",
        tingkat_ketiga({"h": []}, router, imports, read=baca(dua)) == [] and tingkat_ketiga(hubs, router, imports, read=baca("// <PageTabs/><PageTabs/>")) == [])
    cek("INV-UI-14: bilah tab buatan sendiri → merah", len(bentuk_lain([("features/x/A.jsx", '<div className="tab-bar" />')])) == 1
        and len(bentuk_lain([("features/x/A.jsx", '<div role="tablist" />')])) == 1)
    cek("INV-UI-14: tombol bergaris bawah yang berganti warna → merah", len(bentuk_lain([("features/x/A.jsx",
        '<button className={`px-3 border-b-2 ${on ? "border-kn-action text-kn-action" : "border-transparent"}`} />')])) == 1)
    cek("INV-UI-14: komponen baku dan komentar → hijau", bentuk_lain([("components/PageTabs.jsx", '<div role="tablist" className="tab-bar" />'),
                                                                     ("features/x/A.jsx", "// role=\"tab\" tab-bar")]) == [])
    cek("INV-UI-14: pil bulat sebagai tab → merah", len(bentuk_lain([("features/x/A.jsx", '<FilterChips testId="b"\n value={bagian} onChange={f} />')])) == 1)
    cek("INV-UI-14: pil bulat sebagai saringan atau isian → hijau", bentuk_lain([("features/x/A.jsx", '<FilterChips value={status} onChange={f} />')]) == [])
    cek("INV-UI-14: kondisi ganda `(a || b) && (<Comp` terbaca",
        router_components(router).get("a2") == "ZView" and router_components(router).get("b") == "BView")
    print(f"{G if not gagal else R}  SELF-TEST {'HIJAU' if not gagal else 'MERAH'} ({gagal} gagal){X}")
    return gagal


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    raise SystemExit(main())
