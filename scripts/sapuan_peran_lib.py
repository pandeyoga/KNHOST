#!/usr/bin/env python3
"""G2-C2 — logika MURNI alat uji peran (`audit_sales_roles_ux.py`), tanpa server dan tanpa database.

Dipisah dari pengemudi supaya setiap aturan penilaian bisa diuji-merah tanpa backend
(`backend/tests_mem/test_G2C2_T5…T10_*.py`). Butir audit `12_gap_meja_izin_visibilitas.md`:

* SW-01 `rencana_akun` — SEMUA peran bawaan matriks (`DEFAULT_PERMISSIONS`) disapu; akun dipilih dari akun dikenal →
  akun seed berperan itu → akun SEMENTARA (dibuat & dibersihkan pengemudi, hanya data acuan dev: keputusan M47).
* SW-02 `menu_dari_server` — menu dihitung seperti layar (`roles.roleCanSee` + `accessBlocks` + menu modul peran kustom
  `navigationConfig.buildNavGroups` + `hubTabsForRole`) dari jawaban server (`/auth/me`: `hidden_views`,
  `view_resources`, `view_actions`, `permissions`; `/api/roles`: `nav.add/remove`, `base_role`, `custom`), bukan dari
  daftar nama peran.
* SW-03 `Pagar` — 403 dimaafkan hanya bila PAGAR izinnya TERTUTUP bagi peran itu (tidak satu alternatif pun dipegang);
  baris tanpa pagar = struktural (pemanggil tak pernah memanggil di layar itu). `periksa_pagar_usang` memerahkan
  baris yang berkasnya hilang atau tidak lagi memuat cuplikan pagar yang disebut.
* SW-04 `templat_get` + `kumpulkan_contoh` + `isi_contoh` — path berparameter diketuk dengan id contoh dari jawaban
  daftar peran itu sendiri; tanpa contoh = "tak teruji" (dilaporkan, bukan hijau).
* SW-05 `penutupan` — penutupan impor transitif penuh, dengan daftar berkas infrastruktur yang dikecualikan.
* SW-06 `peta_endpoint_izin` — peta endpoint → izin (dibaca dari router) diekspor ke JSON untuk uji jest berbasis sifat.
* SW-08 `bangkitkan_peran` — peran kustom sintetis deterministik per benih.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend/src"
Pasangan = Tuple[str, str]


def _pegang(perms: Optional[Mapping[str, Any]], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


# ═══ SW-01 — semua peran bawaan, akun dari seed atau sementara ═══════════════════════════════════════════════════════
#: Akun demo yang dikenal (`memory/test_credentials.md`, `backend/seed_realistic.py`, `backend/bootstrap.py`). Peran yang
#: tidak tercantum di sini tetap disapu: akunnya dicari di daftar akun, lalu dibuat sementara.
AKUN_DIKENAL: Dict[str, str] = {
    "sales": "sales@kainnusantara.id",
    "sales_admin": "salesadmin@kainnusantara.id",
    "finance": "finance@kainnusantara.id",
    "warehouse": "warehouse@kainnusantara.id",
    "manager": "manager@kainnusantara.id",
    "admin": "admin@kainnusantara.id",
    "designer": "designer@kainnusantara.id",
    "md": "md@kainnusantara.id",
    "warehouse_admin": "wh.admin@kainnusantara.id",
    "sample_admin": "sampleadmin@kainnusantara.id",
    "driver": "driver@kainnusantara.id",
}


def peran_bawaan() -> List[str]:
    """13 peran bawaan = kunci matriks `DEFAULT_PERMISSIONS` (SSOT izin), urut tertulis."""
    import sys
    if str(ROOT / "backend") not in sys.path:
        sys.path.insert(0, str(ROOT / "backend"))
    from permissions_config import DEFAULT_PERMISSIONS
    return list(DEFAULT_PERMISSIONS)


def rencana_akun(peran: Sequence[str], pengguna: Optional[Sequence[Mapping[str, Any]]] = None,
                 dikenal: Optional[Mapping[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """`{peran: {"email", "sumber": dikenal|seed|sementara}}` untuk SETIAP peran.

    `pengguna` = jawaban `GET /api/users` (email, role, status). Akun dikenal dipakai bila ada di daftar itu (atau bila
    daftar tidak tersedia); selain itu akun aktif pertama berperan itu (urut email); selain itu akun sementara."""
    dikenal = AKUN_DIKENAL if dikenal is None else dikenal
    ada = None if pengguna is None else {str(u.get("email") or "").lower(): u for u in pengguna}
    out: Dict[str, Dict[str, Any]] = {}
    for rid in peran:
        email = dikenal.get(rid, "")
        if email and (ada is None or (email.lower() in ada and (ada[email.lower()].get("role") == rid))):
            out[rid] = {"email": email, "sumber": "dikenal"}
            continue
        calon = sorted(str(u.get("email") or "") for u in (pengguna or [])
                       if u.get("role") == rid and (u.get("status") or "active") == "active" and u.get("email"))
        if calon:
            out[rid] = {"email": calon[0], "sumber": "seed"}
        else:
            out[rid] = {"email": "", "sumber": "sementara"}
    return out


# ═══ SW-02 — menu dari server ════════════════════════════════════════════════════════════════════════════════════════
_ROLES_RE = re.compile(r"roles:\s*\[([^\]]*)\]")


def _str_field(blk: str, nama: str) -> Optional[str]:
    m = re.search(rf"\b{nama}:\s*\"([^\"]+)\"", blk)
    return m.group(1) if m else None


def _roles(blk: str) -> Optional[List[str]]:
    m = _ROLES_RE.search(blk)
    if not m:
        return None
    return [r.strip().strip("\"'") for r in m.group(1).split(",") if r.strip()]


def _hapus_komentar(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(^|[^:])//[^\n]*", r"\1", text)


def _objek_teratas(body: str) -> List[str]:
    """Potong isi larik JS menjadi objek `{…}` tingkat teratas (kedalaman kurung kurawal dihitung)."""
    out, depth, start = [], 0, -1
    for i, ch in enumerate(body):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                out.append(body[start:i + 1])
                start = -1
    return out


def parse_nav(text: str) -> List[Dict[str, Any]]:
    """`NAV_STRUCTURE` (`config/navStructure.js`) → entri `{type, id|groupId, roles, hub, view, comingSoon, items}`."""
    m = re.search(r"(?:export\s+)?const NAV_STRUCTURE\s*=\s*\[(.*?)\n\];", text, re.S)
    body = _hapus_komentar(m.group(1) if m else text)
    out = []
    for blk in _objek_teratas(body):
        kind = _str_field(blk, "type")
        if kind == "standalone":
            out.append({"type": "standalone", "id": _str_field(blk, "id"), "roles": _roles(blk) or [],
                        "hub": _str_field(blk, "hub"), "view": _str_field(blk, "view"),
                        "comingSoon": bool(re.search(r"comingSoon:\s*true", blk))})
        elif kind == "group":
            head, _, items_txt = blk.partition("items:")
            items = []
            for it in _objek_teratas(items_txt):
                if _str_field(it, "type") == "heading":
                    continue
                items.append({"id": _str_field(it, "id"), "roles": _roles(it) or [], "hub": _str_field(it, "hub"),
                              "view": _str_field(it, "view"), "comingSoon": bool(re.search(r"comingSoon:\s*true", it))})
            out.append({"type": "group", "groupId": _str_field(head, "groupId"), "roles": _roles(head) or [],
                        "items": items})
    return out


def parse_hub_tabs(text: str) -> Dict[str, List[Dict[str, Any]]]:
    """`HUB_TABS` (`config/hubTabs.js`) → `{hub: [{view, roles (None = semua peran), hidden, inheritsHiddenFrom,
    accessId}]}` (G3-A: `accessId` = syarat akses tab sendiri, dibaca `navigationConfig.hubTabsForRole`)."""
    m = re.search(r"export const HUB_TABS\s*=\s*\{(.*?)\n\};", text, re.S)
    body = _hapus_komentar(m.group(1) if m else text)
    out: Dict[str, List[Dict[str, Any]]] = {}
    for hm in re.finditer(r"\"([\w-]+)\"\s*:\s*\[", body):
        depth, i = 1, hm.end()
        while i < len(body) and depth:
            depth += {"[": 1, "]": -1}.get(body[i], 0)
            i += 1
        tabs = []
        for blk in _objek_teratas(body[hm.end():i - 1]):
            view = _str_field(blk, "view")
            if not view:
                continue
            inh = re.search(r"inheritsHiddenFrom:\s*(\[[^\]]*\]|\"[^\"]+\")", blk)
            tabs.append({"view": view, "roles": _roles(blk), "hidden": bool(re.search(r"\bhidden:\s*true", blk)),
                         "inheritsHiddenFrom": re.findall(r"\"([\w-]+)\"", inh.group(1)) if inh else [],
                         "accessId": _str_field(blk, "accessId") or ""})
        if tabs:
            out[hm.group(1)] = tabs
    return out


@dataclass
class KonteksMenu:
    """Masukan `menu_dari_server` — sama dengan yang dibaca layar sesudah login."""
    role: str
    me: Mapping[str, Any]                                    # jawaban GET /api/auth/me
    peran_server: Mapping[str, Mapping[str, Any]]            # GET /api/roles → {id: entri}
    role_nav_statis: Mapping[str, Mapping[str, Any]]         # ROLE_NAV tertulis (`config/roles.js`, peran bawaan)
    entries: Sequence[Mapping[str, Any]]
    hub_tabs: Mapping[str, Sequence[Mapping[str, Any]]]
    _rule: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self):
        for rid, r in self.role_nav_statis.items():
            self._rule[rid] = {"inherit": r.get("inherit"), "add": set(r.get("add") or ()),
                               "remove": set(r.get("remove") or ())}
        for rid, e in self.peran_server.items():
            if e.get("custom"):
                nav = e.get("nav") or {}
                self._rule[rid] = {"inherit": e.get("base_role") or None, "add": set(nav.get("add") or ()),
                                   "remove": set(nav.get("remove") or ())}

    @property
    def custom(self) -> bool:
        return bool((self.peran_server.get(self.role) or {}).get("custom"))

    def nav_extra(self, rid: str) -> Set[str]:
        e = self.peran_server.get(rid) or {}
        return set((e.get("nav") or {}).get("add") or ()) if not e.get("custom") else set()

    # `roles.accessBlocks` — hanya peran aktif (bukan admin), di kedalaman 0.
    def access_blocks(self, rid: str, ident: Optional[str]) -> bool:
        me = self.me or {}
        if rid != self.role or not ident or self.role == "admin" or not me.get("view_resources"):
            return False
        if ident in set(me.get("hidden_views") or ()):
            return True
        perms = me.get("permissions") or {}
        res = (me.get("view_resources") or {}).get(ident)
        if isinstance(res, list) and res and not any((perms.get(r) or []) for r in res):
            return True
        need = (me.get("view_actions") or {}).get(ident)
        return bool(isinstance(need, list) and need and not any(_pegang(perms, r, a) for r, a in need))

    def can_see(self, roles: Optional[Sequence[str]], rid: str, ident: Optional[str], depth: int = 0) -> bool:
        if depth == 0 and self.access_blocks(rid, ident):
            return False
        rule = self._rule.get(rid)
        if rule and ident and ident in rule["remove"]:
            return False
        if roles is None:
            return True
        if rid in roles:
            return True
        if ident and depth == 0 and ident in self.nav_extra(rid):
            return True
        if not rule:
            return False
        if ident and ident in rule["add"]:
            return True
        if rule["inherit"] and depth < 3:
            return self.can_see(roles, rule["inherit"], ident, depth + 1)
        return False

    def hidden_by_setting(self, ident: str) -> bool:
        if ident in set((self.me or {}).get("hidden_views") or ()):
            return True
        if self.custom:
            return False
        rule = self._rule.get(self.role)
        return bool(rule and ident in rule["remove"])

    def hub_tabs_for(self, hub: str) -> List[str]:
        return [t["view"] for t in self.hub_tabs.get(hub) or ()
                if not t.get("hidden") and self.can_see(t.get("roles"), self.role, t["view"])
                and not any(self.hidden_by_setting(x) for x in t.get("inheritsHiddenFrom") or ())
                and not (t.get("accessId") and self.explicitly_hidden(t["accessId"]))]   # G3-A — `tabAccessBlocked`

    def hub_without_tabs(self, item: Mapping[str, Any]) -> bool:
        hub = item.get("hub")
        if not hub or not any(not t.get("hidden") for t in self.hub_tabs.get(hub) or ()):
            return False
        return not self.hub_tabs_for(hub)

    def explicitly_hidden(self, ident: Optional[str]) -> bool:
        if not ident:
            return False
        if self.access_blocks(self.role, ident):
            return True
        rule = self._rule.get(self.role)
        return bool(rule and ident in rule["remove"])


def menu_dari_server(k: KonteksMenu) -> Set[str]:
    """Layar (id view) yang bisa dibuka peran `k.role` — tiruan `buildNavGroups` + tab hub, dari jawaban server."""
    items: List[Mapping[str, Any]] = []
    for e in k.entries:
        own = k.can_see(e.get("roles"), k.role, e.get("groupId") or e.get("id"))
        if e["type"] == "standalone":
            if own and not k.hub_without_tabs(e) and not e.get("comingSoon"):
                items.append(e)
            continue
        if not own and (not k.custom or k.explicitly_hidden(e.get("groupId"))):
            continue
        anak = [it for it in e.get("items") or () if k.can_see(it.get("roles"), k.role, it.get("id"))
                and not k.hub_without_tabs(it) and not it.get("comingSoon")]
        items.extend(anak)
    views: Set[str] = set()
    for it in items:
        hub = it.get("hub")
        if hub and k.hub_tabs.get(hub):
            views.update(k.hub_tabs_for(hub))
        else:
            views.add(it.get("view") or it.get("id"))
    views.discard(None)
    return views


# ═══ SW-03 — pagar sebagai data per izin ═════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class Pagar:
    """Satu alasan 403 yang sah: pemanggil endpoint itu dipagari di kode.

    `pagar` = alternatif pasangan izin yang membuka pemanggil (alternatif → SEMUA pasangannya wajib); kosong =
    struktural (pemanggil tidak pernah memanggilnya di layar itu). `alamat` = berkas pagar (relatif `frontend/src`),
    `cari` = cuplikan kode pagar yang WAJIB ada di berkas itu (baris basi = merah)."""
    alamat: str
    cari: str
    alasan: str
    pagar: Tuple[Tuple[Pasangan, ...], ...] = ()

    def tertutup_bagi(self, perms: Optional[Mapping[str, Any]]) -> bool:
        """Pagar tertutup (pemanggil tidak memanggil) bagi pemegang `perms`?"""
        if not self.pagar:
            return True
        return not any(all(_pegang(perms, r, a) for r, a in alt) for alt in self.pagar)


def salah_satu(*pasangan: Pasangan) -> Tuple[Tuple[Pasangan, ...], ...]:
    return tuple((p,) for p in pasangan)


def semua(*pasangan: Pasangan) -> Tuple[Tuple[Pasangan, ...], ...]:
    return (tuple(pasangan),)


def alasan_pagar(view: str, path: str, perms: Optional[Mapping[str, Any]],
                 tabel: Mapping[Tuple[str, str], Pagar]) -> Optional[str]:
    """Alasan 403 yang dimaafkan untuk (layar, path) bagi pemegang `perms`, atau None (403 itu temuan)."""
    p = tabel.get((view, path)) or tabel.get(("*", path))
    if p is None or not p.tertutup_bagi(perms):
        return None
    return p.alasan


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def periksa_pagar_usang(tabel: Mapping[Tuple[str, str], Pagar], src: Path = SRC,
                        dipanggil: Optional[Mapping[str, Set[str]]] = None) -> List[Tuple[Tuple[str, str], str]]:
    """Baris maaf yang BASI: berkas alamat hilang · cuplikan pagar tak ada lagi · (bila `dipanggil` diberi) path tidak
    lagi dipanggil di penutupan impor layar itu (`dipanggil[view]` = path literal/templat yang dipanggil)."""
    masalah = []
    for kunci, p in sorted(tabel.items()):
        f = src / p.alamat
        if not f.is_file():
            masalah.append((kunci, f"berkas pagar tidak ada: {p.alamat}"))
            continue
        if _norm_ws(p.cari) not in _norm_ws(f.read_text(encoding="utf-8")):
            masalah.append((kunci, f"cuplikan pagar tidak ada lagi di {p.alamat}: {p.cari!r}"))
        view, path = kunci
        if dipanggil is not None and view != "*" and view in dipanggil and path not in dipanggil[view]:
            masalah.append((kunci, f"layar {view} tidak lagi memanggil {path} (baris maaf tanpa pemanggil)"))
    return masalah


# ═══ SW-05 — penutupan impor transitif penuh ═════════════════════════════════════════════════════════════════════════
IMPORT_RE = re.compile(r'^\s*(?:import\s[^"\']*from\s*|import\s*|export\s[^"\']*from\s*)["\'](\.[^"\']+)["\']', re.M)
#: Berkas infrastruktur yang TIDAK diikuti: tanpa panggilan data layar, tetapi menarik hampir seluruh aplikasi
#: (navigasi, konteks, konfigurasi, pembungkus API, komponen UI dasar).
INFRASTRUKTUR = ("components/ui/", "config/", "context/", "services/apiClient", "utils/", "hooks/use-toast",
                 "lib/", "styles/", "i18n/")


def _resolve(base: Path, rel: str) -> Optional[Path]:
    p = (base.parent / rel).resolve()
    for cand in (p, Path(str(p) + ".jsx"), Path(str(p) + ".js"), p / "index.jsx", p / "index.js"):
        if cand.is_file():
            return cand
    return None


def _infra(f: Path, src: Path) -> bool:
    try:
        rel = f.relative_to(src).as_posix()
    except ValueError:
        return True
    return any(rel.startswith(x) for x in INFRASTRUKTUR)


def penutupan(files: Iterable[Path], src: Path = SRC, depth: Optional[int] = None) -> Set[Path]:
    """Berkas layar + semua berkas lokal yang diimpornya (transitif; `depth=None` = penuh), tanpa infrastruktur."""
    seen = {Path(f).resolve() for f in files}
    frontier = list(seen)
    langkah = 0
    while frontier and (depth is None or langkah < depth):
        nxt = []
        for f in frontier:
            try:
                txt = f.read_text(encoding="utf-8")
            except Exception:  # noqa: BLE001
                continue
            for rel in IMPORT_RE.findall(txt):
                t = _resolve(f, rel)
                if t and t not in seen and src.resolve() in t.parents and not _infra(t, src.resolve()):
                    seen.add(t)
                    nxt.append(t)
        frontier = nxt
        langkah += 1
    return seen


# ═══ SW-04 — path berparameter diketuk dengan id contoh ══════════════════════════════════════════════════════════════
GET_ANY_RE = re.compile(r"axios\.get\(\s*`\$\{API\}(/[^`]*)`")


def norm_path(raw: str) -> str:
    p = raw.split("?")[0]
    p = re.sub(r"(?:\$\{[^}]*\}){2,}", "**", p)
    p = re.sub(r"\$\{[^}]*\}", "*", p)
    p = re.sub(r"\{[^}]*\}", "*", p)
    p = re.sub(r"/+", "/", p)
    return p.rstrip("/") or "/"


def templat_get(files: Iterable[Path]) -> Set[str]:
    """GET berparameter (`${…}` di path) di berkas-berkas ini → templat ber-`*` (satu placeholder per segmen saja)."""
    out = set()
    for f in files:
        try:
            txt = Path(f).read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            continue
        for m in GET_ANY_RE.finditer(txt):
            raw = m.group(1)
            if "${" not in raw.split("?")[0]:
                continue
            t = norm_path(raw)
            if "**" in t or not t.startswith("/") or t.startswith("/*"):
                continue
            out.add(t)
    return out


def _ids_dari(body: Any) -> List[str]:
    rows = body
    if isinstance(body, dict):
        for k in ("items", "rows", "data", "results", "queues"):
            if isinstance(body.get(k), list):
                rows = body[k]
                break
        else:
            rows = []
    ids = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict):
            if r.get("id"):
                ids.append(str(r["id"]))
            for sub in r.get("rows") or [] if isinstance(r.get("rows"), list) else []:   # antrean meja → baris
                if isinstance(sub, dict) and sub.get("ref_id"):
                    ids.append(str(sub["ref_id"]))
    return ids


def kumpulkan_contoh(path: str, body: Any, contoh: Dict[str, List[str]]) -> None:
    """Catat id contoh dari jawaban GET literal `path` (daftar → id; antrean meja → `ref_id` baris)."""
    ids = _ids_dari(body)
    if ids:
        kunci = path.rstrip("/") or "/"
        daftar = contoh.setdefault(kunci, [])
        for i in ids:
            if i not in daftar:
                daftar.append(i)


def isi_contoh(templat: str, contoh: Mapping[str, Sequence[str]]) -> Optional[str]:
    """`/sales-orders/*/lines` + contoh `/sales-orders` → `/sales-orders/<id>/lines`; satu `*` saja, awalan sebelum `*`
    harus punya contoh. None = tak teruji."""
    if templat.count("*") != 1:
        return None
    awal, _, akhir = templat.partition("/*")
    ids = list(contoh.get(awal) or ())
    return f"{awal}/{ids[0]}{akhir}" if ids else None


# ═══ SW-06 — peta endpoint → izin untuk uji jest ═════════════════════════════════════════════════════════════════════
DEC_RE = re.compile(r'@router\.(get|post|patch|put|delete)\(\s*["\']([^"\']+)["\']')
PREFIX_RE = re.compile(r'APIRouter\(\s*prefix\s*=\s*["\']([^"\']*)["\']')
PERM_RE = re.compile(r'require_permission\(\s*request\s*,\s*["\'](\w+)["\']\s*,\s*["\'](\w+)["\']')
ANYPERM_RE = re.compile(r'require_any_permission\(\s*request\s*,\s*\[(.*?)\]', re.S)
PINTU_RE = re.compile(r'require_any_permission\(\s*request\s*,\s*_dqa\.pintu\(\s*["\'](\w+)["\']\s*\)')
PAIR_RE = re.compile(r'\(\s*["\'](\w+)["\']\s*,\s*["\'](\w+)["\']\s*\)')


def peta_endpoint_izin(routers: Path = ROOT / "backend/routers",
                       metode: Sequence[str] = ("GET",)) -> Dict[str, Dict[str, List[List[str]]]]:
    """`{"GET /path/*": {"semua": [[r, a], …], "salah_satu": [[r, a], …]}}` dari `require_permission` (semua wajib) dan
    `require_any_permission` (salah satu cukup; pintu meja `_dqa.pintu("<meja>")` dibaca dari tabel antrean)."""
    import sys
    if str(ROOT / "backend") not in sys.path:
        sys.path.insert(0, str(ROOT / "backend"))
    from services import desk_queue_access as dqa
    out: Dict[str, Dict[str, List[List[str]]]] = {}
    for fp in sorted(routers.glob("*.py")):
        raw = fp.read_text(encoding="utf-8")
        lines = raw.splitlines()
        pm = PREFIX_RE.search(raw)
        prefix = pm.group(1) if pm else "/api"
        prefix = prefix[4:] if prefix.startswith("/api") else prefix
        decs = [(i, m.group(1).upper(), m.group(2)) for i, ln in enumerate(lines) for m in [DEC_RE.search(ln)] if m]
        for idx, (i, method, path) in enumerate(decs):
            if metode and method not in metode:
                continue
            end = decs[idx + 1][0] if idx + 1 < len(decs) else len(lines)
            text = "\n".join(lines[i:end])
            semua_ = [[r, a] for r, a in PERM_RE.findall(text)]
            satu = [[r, a] for blob in ANYPERM_RE.findall(text) for r, a in PAIR_RE.findall(blob)]
            for meja in PINTU_RE.findall(text):
                satu += [list(p) for p in dqa.pintu(meja)]
            if not semua_ and not satu:
                continue
            kunci = f"{method} {norm_path(prefix + path)}"
            cur = out.setdefault(kunci, {"semua": [], "salah_satu": []})
            cur["semua"] += [p for p in semua_ if p not in cur["semua"]]
            cur["salah_satu"] += [p for p in satu if p not in cur["salah_satu"]]
    return dict(sorted(out.items()))


def boleh_endpoint(syarat: Mapping[str, Sequence[Sequence[str]]], perms: Optional[Mapping[str, Any]]) -> bool:
    """Tiruan pintu router: semua `semua` dipegang DAN (tanpa `salah_satu` atau salah satunya dipegang)."""
    if not all(_pegang(perms, r, a) for r, a in syarat.get("semua") or ()):
        return False
    satu = syarat.get("salah_satu") or ()
    return not satu or any(_pegang(perms, r, a) for r, a in satu)


def tulis_peta(path: Path, peta: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    baris = [f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, sort_keys=True)}"
             for k, v in sorted(peta.items())]
    path.write_text("{\n" + ",\n".join(baris) + "\n}\n", encoding="utf-8")


# ═══ SW-08 — peran kustom sintetis ═══════════════════════════════════════════════════════════════════════════════════
DATA_SCOPE = ("semua", "milik_sendiri", "tim")
KATEGORI = ("", "pengawas", "sales", "gudang", "desainer", "sopir")


def bangkitkan_peran(modul: Sequence[Mapping[str, Any]], seed: int, n_acak: int = 6) -> List[Dict[str, Any]]:
    """Daftar spesifikasi peran sintetis `{label, base_role, levels, traits, jenis}` — deterministik per `seed`.

    (a) satu modul per peran untuk tiap tingkat `levels_available` selain "none"; (b) semua modul kecuali satu (bergilir
    menurut benih); (c) `n_acak` subset acak 3–8 modul bertingkat acak, sifat acak (cakupan data, kategori); (e) Tanpa
    Acuan (semua modul "none") dan Manajer Kosong (acuan Manajer, semua "none")."""
    rnd = random.Random(seed)
    ids = [m["id"] for m in modul]
    tingkat = {m["id"]: [x for x in (m.get("levels_available") or ["none", "view", "manage"]) if x != "none"]
               for m in modul}
    kosong = {i: "none" for i in ids}
    out: List[Dict[str, Any]] = []
    for m in ids:
        for lv in tingkat[m]:
            out.append({"jenis": "satu_modul", "label": f"Sintetis {m} {lv}", "base_role": "",
                        "levels": {**kosong, m: lv}, "traits": {}})
    if ids:
        kecuali = ids[seed % len(ids)]
        out.append({"jenis": "semua_kecuali_satu", "label": f"Sintetis tanpa {kecuali}", "base_role": "",
                    "levels": {i: (tingkat[i][-1] if tingkat[i] and i != kecuali else "none") for i in ids},
                    "traits": {}})
    for n in range(n_acak):
        pilih = rnd.sample(ids, k=min(len(ids), rnd.randint(3, 8))) if ids else []
        out.append({"jenis": "acak", "label": f"Sintetis acak {seed}-{n}", "base_role": "",
                    "levels": {**kosong, **{i: rnd.choice(tingkat[i]) for i in pilih if tingkat[i]}},
                    "traits": {"data_scope": rnd.choice(DATA_SCOPE), "kategori_kerja": rnd.choice(KATEGORI)}})
    out.append({"jenis": "tanpa_acuan", "label": "Sintetis Tanpa Acuan", "base_role": "", "levels": dict(kosong),
                "traits": {}})
    out.append({"jenis": "manajer_kosong", "label": "Sintetis Manajer Kosong", "base_role": "manager",
                "levels": dict(kosong), "traits": {}})
    return out


def nilai_layar(codes: Mapping[str, int], view: str, perms: Optional[Mapping[str, Any]],
                tabel: Mapping[Tuple[str, str], Pagar]) -> Tuple[List[str], List[str], str]:
    """(ditolak tanpa penjelasan, dimaafkan, putusan `mati`|`panel`|`ok`) — 403 dimaafkan hanya bila pagarnya tertutup
    bagi `perms` (SW-03). Kode `-2` = path berparameter tanpa contoh (tak teruji; tidak dinilai)."""
    dinilai = {p: c for p, c in codes.items() if c != -2}
    maaf = [p for p, c in dinilai.items() if c == 403 and alasan_pagar(view, p, perms, tabel)]
    tolak = [p for p, c in dinilai.items() if c == 403 and p not in maaf]
    if tolak and len(tolak) + len(maaf) == len(dinilai):
        return tolak, maaf, "mati"
    return tolak, maaf, ("panel" if tolak else "ok")
