"""G2-C2 T5–T9 — logika alat uji peran (`scripts/sapuan_peran_lib.py`, `scripts/audit_sales_roles_ux.py`) tanpa server.

Butir `12_gap_meja_izin_visibilitas.md`:
* SW-01 — semua 13 peran bawaan matriks tersapu; peran tanpa akun seed (qc, md_quality) → akun sementara, bukan hilang.
* SW-02 — menu dihitung dari jawaban server (`hidden_views`/`view_resources`/`view_actions`/`permissions`, menu modul
  peran kustom), ditiru seperti layar; bukan dari daftar nama peran.
* SW-03 — 403 dimaafkan per IZIN pagar: tertutup bagi peran itu = maaf; dipegang = merah. Baris basi terdeteksi.
* SW-04 — path berparameter diketuk dengan id contoh; tanpa contoh = tak teruji (-2), tidak dihitung hijau.
* SW-05 — penutupan impor transitif penuh (rantai panel meja sampai `bodies/*`).
* SW-06 — peta endpoint → izin (JSON) untuk jest tidak basi terhadap router.
* SW-08 — pembangkit peran sintetis deterministik per benih.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import sapuan_peran_lib as lib  # noqa: E402

SRC = REPO / "frontend/src"
PETA = SRC / "features/__tests__/data/petaEndpointIzin.json"


# ── SW-01 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_SW01_semua_peran_bawaan_dan_akun_sementara():
    peran = lib.peran_bawaan()
    assert len(peran) == 13 and {"md", "md_quality", "qc", "sample_admin", "warehouse_admin", "driver"} <= set(peran)
    pengguna = [{"email": "sales@kainnusantara.id", "role": "sales"}, {"email": "md@kainnusantara.id", "role": "md"},
                {"email": "b.qc@pt.id", "role": "qc"}, {"email": "a.qc@pt.id", "role": "qc"},
                {"email": "nonaktif@pt.id", "role": "md_quality", "status": "inactive"}]
    r = lib.rencana_akun(peran, pengguna)
    assert set(r) == set(peran)
    assert r["sales"] == {"email": "sales@kainnusantara.id", "sumber": "dikenal"}
    assert r["qc"] == {"email": "a.qc@pt.id", "sumber": "seed"}                  # akun seed berperan itu (urut email)
    assert r["md_quality"]["sumber"] == "sementara"                              # akun nonaktif tidak dipakai
    assert r["driver"]["sumber"] == "sementara"                                  # akun dikenal tidak ada di daftar
    assert lib.rencana_akun(["driver"])["driver"]["sumber"] == "dikenal"          # tanpa daftar akun: percaya dikenal


# ── SW-02 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
NAV = """export const NAV_STRUCTURE = [
  { type: "standalone", id: "home", label: "Beranda", roles: ["sales", "finance"], view: "home" },
  { type: "group", groupId: "keuangan", label: "Keuangan", roles: ["finance"], items: [
      { id: "finance-tower", label: "Beranda Keuangan", roles: ["finance"], hub: "finance-tower" },
      { id: "ar-aging", label: "Piutang", roles: ["finance"], view: "ar-aging" },
  ] },
];"""
HUB = """export const HUB_TABS = {
  "finance-tower": [
    { view: "finance-desk", label: "Meja Keuangan", roles: ["admin", "manager"] },
    { view: "finance-tower", label: "Posisi", roles: ["admin", "manager"] },
    { view: "rahasia", label: "Alias", roles: ["admin"], hidden: true },
  ],
};"""


def _k(role, me, peran_server=None, role_nav=None):
    return lib.KonteksMenu(role=role, me=me, peran_server=peran_server or {}, role_nav_statis=role_nav or {},
                           entries=lib.parse_nav(NAV), hub_tabs=lib.parse_hub_tabs(HUB))


def test_SW02_menu_dari_server_peran_kustom_dan_pagar_aksi():
    # Peran kustom Pajak: menu modul (`nav.add` server) memuat hub & tab Meja Keuangan. Tab "Posisi" ber-id SAMA dengan
    # hub (`finance-tower`) ikut terbuka karena id hub ada di `nav.add` — persis perilaku layar (`roleCanSee`), dan itulah
    # temuan yang ditangkap sapuan sintetis (layar Posisi menuntut `accounting.view`).
    srv = {"pajak": {"custom": True, "base_role": "", "nav": {"add": ["keuangan", "finance-tower", "finance-desk"],
                                                              "remove": []}}}
    me = {"role": "pajak", "permissions": {"tax_invoice": ["create"]}, "hidden_views": [],
          "view_resources": {"finance-desk": ["tax_invoice"]},
          "view_actions": {"finance-desk": [["tax_invoice", "create"], ["payment_variance", "decide"]]}}
    assert lib.menu_dari_server(_k("pajak", me, srv)) == {"finance-desk", "finance-tower"}
    # Izin aksi meja dicabut → tab Meja Keuangan hilang (syarat `view_actions`), tab hub lain tetap.
    me2 = {**me, "permissions": {"tax_invoice": ["view"]}}
    assert lib.menu_dari_server(_k("pajak", me2, srv)) == {"finance-tower"}
    # Hub tanpa satu tab pun = tidak digambar (bukan pintu mati).
    srv3 = {"pajak": {**srv["pajak"], "nav": {"add": ["keuangan", "finance-desk"], "remove": []}}}
    assert lib.menu_dari_server(_k("pajak", me2, srv3)) == set()
    # Disembunyikan di pengaturan peran.
    assert "finance-desk" not in lib.menu_dari_server(_k("pajak", {**me, "hidden_views": ["finance-desk"]}, srv))


def test_SW02_peran_bawaan_menu_tertulis_dikurangi_blokir_server():
    me = {"role": "finance", "permissions": {"accounting": ["view"]}, "hidden_views": [],
          "view_resources": {"ar-aging": ["ar_receipt"]}, "view_actions": {}}
    rn = {"finance": {"inherit": None, "add": {"finance-desk"}, "remove": set()}}
    views = lib.menu_dari_server(_k("finance", me, {"finance": {"custom": False, "nav": {"add": []}}}, rn))
    assert views == {"home", "finance-desk"}        # ar-aging diblokir sumber daya; Posisi tidak tertulis untuk finance
    # PR-T6 — menu tambahan peran bawaan dari server (`nav.add`) ikut.
    views2 = lib.menu_dari_server(_k("finance", me, {"finance": {"custom": False, "nav": {"add": ["finance-tower"]}}}, rn))
    assert "finance-tower" in views2


def test_SW02_konfigurasi_nyata_sales_tidak_melihat_meja_keuangan():
    import access_modules as am
    from permissions_config import DEFAULT_PERMISSIONS
    import check_nav_map as nav
    me = {"role": "sales", "permissions": DEFAULT_PERMISSIONS["sales"], "hidden_views": [],
          "view_resources": am.view_resources_index(), "view_actions": am.view_actions_index()}
    k = lib.KonteksMenu(role="sales", me=me, peran_server={"sales": {"custom": False, "nav": {"add": []}}},
                        role_nav_statis=nav.parse_role_nav(),
                        entries=lib.parse_nav((SRC / "config/navStructure.js").read_text(encoding="utf-8")),
                        hub_tabs=lib.parse_hub_tabs((SRC / "config/hubTabs.js").read_text(encoding="utf-8")))
    views = lib.menu_dari_server(k)
    assert {"orders", "customers-crm"} & views and "finance-desk" not in views and "sales-admin-desk" not in views


# ── SW-03 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_SW03_maaf_per_izin_pagar_dan_baris_basi():
    p = lib.Pagar("features/orders/OrderDetailPanel.jsx", "can(perms", "dipagari", lib.salah_satu(("wms", "view")))
    tabel = {("orders", "/shipments"): p, ("*", "/md/desk"): lib.Pagar("x.js", "y", "struktural")}
    assert lib.alasan_pagar("orders", "/shipments", {"order": ["view"]}, tabel) == "dipagari"
    assert lib.alasan_pagar("orders", "/shipments", {"wms": ["view"]}, tabel) is None       # pagar dipegang → temuan
    assert lib.alasan_pagar("rfq", "/shipments", {}, tabel) is None                        # layar lain tidak dimaafkan
    assert lib.alasan_pagar("rfq", "/md/desk", {"*": ["*"]}, tabel) == "struktural"          # struktural: selalu
    semua_ = lib.Pagar("a", "b", "c", lib.semua(("cash", "create"), ("ar_receipt", "create")))
    assert semua_.tertutup_bagi({"cash": ["create"]}) and not semua_.tertutup_bagi({"cash": ["*"], "ar_receipt": ["create"]})
    _, _, v = lib.nilai_layar({"/a": 200, "/shipments": 403, "/x/*": -2}, "orders", {"wms": ["view"]}, tabel)
    assert v == "panel"
    _, _, v = lib.nilai_layar({"/x/*": -2}, "orders", {}, tabel)
    assert v == "ok"                                                                       # tak teruji tidak dinilai
    basi = lib.periksa_pagar_usang({("orders", "/shipments"): lib.Pagar("features/orders/OrderDetailPanel.jsx",
                                                                         "user.role === 'finance'", "basi"),
                                    ("x", "/y"): lib.Pagar("features/tidak/ada.jsx", "z", "basi")}, SRC)
    assert [k for k, _ in basi] == [("orders", "/shipments"), ("x", "/y")]
    tanpa = lib.periksa_pagar_usang({("orders", "/shipments"): p}, SRC, dipanggil={"orders": {"/sales-orders"}})
    assert len(tanpa) == 1 and "tanpa pemanggil" in tanpa[0][1]


def test_SW03_tabel_nyata_tanpa_baris_basi_dan_tanpa_alasan_nama_peran():
    import sapuan_peran_pagar as pp
    assert lib.periksa_pagar_usang(pp.PAGAR_DI_KODE, SRC) == []
    for k, p in pp.PAGAR_DI_KODE.items():
        assert "role ===" not in p.alasan and "isManager" not in p.alasan, k
    # baris purchasing kini dipagari izin buat PO (bukan "role === 'finance'")
    assert pp.PAGAR_DI_KODE[("purchasing", "/warehouses")].tertutup_bagi({"purchase_order": ["view"]})
    assert not pp.PAGAR_DI_KODE[("purchasing", "/warehouses")].tertutup_bagi({"purchase_order": ["create_bahan"]})


# ── SW-04 / SW-05 ───────────────────────────────────────────────────────────────────────────────────────────────────
def test_SW04_isi_contoh_dan_templat(tmp_path):
    f = tmp_path / "x.jsx"
    f.write_text("axios.get(`${API}/sales-orders/${id}`);\naxios.get(`${API}/sales-orders/${id}/lines?x=${y}`);\n"
                 "axios.get(`${API}/a/${b}${c}`);\naxios.get(`${API}/lit?q=${z}`);\n", encoding="utf-8")
    assert lib.templat_get([f]) == {"/sales-orders/*", "/sales-orders/*/lines"}
    contoh = {}
    lib.kumpulkan_contoh("/sales-orders", [{"id": "so1"}, {"id": "so2"}], contoh)
    lib.kumpulkan_contoh("/desks/me", {"queues": [{"id": "q", "rows": [{"ref_id": "r1"}]}]}, contoh)
    assert contoh["/sales-orders"] == ["so1", "so2"] and contoh["/desks/me"] == ["q", "r1"]
    assert lib.isi_contoh("/sales-orders/*/lines", contoh) == "/sales-orders/so1/lines"
    assert lib.isi_contoh("/purchase-orders/*", contoh) is None


def test_SW05_penutupan_transitif_penuh_tanpa_infrastruktur():
    rd = SRC / "features/desks/RoleDesk.jsx"
    dua = lib.penutupan([rd], SRC, depth=2)
    penuh = lib.penutupan([rd], SRC)
    rel = {f.relative_to(SRC.resolve()).as_posix() for f in penuh}
    assert any(r.startswith("features/documents/preview/bodies/") for r in rel)
    assert not any(r.startswith("features/documents/preview/bodies/") for r in
                   {f.relative_to(SRC.resolve()).as_posix() for f in dua})
    assert not any(r.startswith(("config/", "context/", "components/ui/")) for r in rel)


def test_SW04_driver_memetakan_cabang_berbaris_banyak():
    import audit_sales_roles_ux as aud
    v2f = aud.view_to_file()
    assert any(f.name == "FinanceDesk.jsx" for f in v2f["finance-desk"])          # dulu tidak terpetakan
    assert any(f.name == "AdminView.jsx" for f in v2f["md-products"])             # komponen lewat prop ikut


# ── SW-06 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_SW06_peta_endpoint_izin_tidak_basi():
    peta = lib.peta_endpoint_izin()
    assert PETA.is_file(), "jalankan: python scripts/audit_sales_roles_ux.py --ekspor-peta " + str(PETA.relative_to(REPO))
    assert json.loads(PETA.read_text(encoding="utf-8")) == json.loads(json.dumps(peta)), \
        "peta basi — jalankan ulang --ekspor-peta"
    assert ["payment_variance", "decide"] in peta["GET /finance/desk"]["salah_satu"]      # pintu meja dari tabel
    assert lib.boleh_endpoint(peta["GET /finance/desk"], {"tax_invoice": ["create"]})
    assert not lib.boleh_endpoint(peta["GET /finance/desk"], {"customer": ["view"]})


# ── SW-08 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_SW08_pembangkit_deterministik_dan_lengkap():
    modul = [{"id": "a", "levels_available": ["none", "view", "manage"]}, {"id": "b", "levels_available": ["none", "view"]},
             {"id": "c", "levels_available": ["none", "manage"]}]
    p1 = lib.bangkitkan_peran(modul, seed=3, n_acak=4)
    assert p1 == lib.bangkitkan_peran(modul, seed=3, n_acak=4)
    assert p1 != lib.bangkitkan_peran(modul, seed=4, n_acak=4)
    jenis = [p["jenis"] for p in p1]
    assert jenis.count("satu_modul") == 4 and jenis.count("acak") == 4
    assert {"semua_kecuali_satu", "tanpa_acuan", "manajer_kosong"} <= set(jenis)
    for p in p1:
        assert set(p["levels"]) == {"a", "b", "c"}
        assert all(v == "none" or v in next(m["levels_available"] for m in modul if m["id"] == k)
                   for k, v in p["levels"].items())
    assert next(p for p in p1 if p["jenis"] == "manajer_kosong")["base_role"] == "manager"
