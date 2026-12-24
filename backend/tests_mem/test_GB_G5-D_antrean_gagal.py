"""G5-D — lencana jurnal gagal dan pita "belum punya HPP" tampil di hampir setiap layar; pencariannya (yang hampir selalu nol)
tidak boleh memindai koleksi yang tumbuh setiap hari. Kebijakan R&D dibaca sekali muat dengan isi yang sama."""
TUMBUH = {"cash_transactions", "ar_receipts", "shipments", "wms_tasks", "vendor_bills", "inventory_movements", "purchase_orders",
          "interco_transactions", "interco_returns", "purchase_returns", "contra_bons", "credit_notes", "fin_depreciation_entries"}


def test_antrean_jurnal_gagal_berindeks():
    from indexes import INDEX_SPECS
    from services.posting_registry import KINDS
    kurang = []
    for nama, spec in KINDS.items():
        if spec["collection"] not in TUMBUH:
            continue
        awal = {ix[0][0] for ix in INDEX_SPECS.get(spec["collection"], [])}
        penanda = [c for c in spec["failed_query"] if c != "status"]   # `status` dokumen terlalu umum untuk menyaring
        if not set(penanda) & awal:
            kurang.append((nama, spec["collection"], penanda))
    assert kurang == []


def test_roll_tanpa_hpp_berindeks():
    from indexes import INDEX_SPECS
    awal = {ix[0][0] for ix in INDEX_SPECS["inventory_rolls"]}
    assert {"unit_cost", "cost_missing"} <= awal


async def test_kebijakan_rnd_sekali_muat_isinya_sama(aplikasi, monkeypatch):
    from services import config_resolver as cr, rnd_gate
    asli, n = cr._stored_rows, []

    async def hitung(*a, **k):
        n.append(1)
        return await asli(*a, **k)
    for pt in ("", "ent_ksc"):
        satu = {k.split(".", 1)[1]: await cr.value_of(k, {"entity_id": pt}) for k in rnd_gate.POLICY_KEYS}
        n.clear()
        with monkeypatch.context() as m:
            m.setattr(cr, "_stored_rows", hitung)
            assert await rnd_gate.policy(pt) == satu
        assert len(n) == 1, pt
