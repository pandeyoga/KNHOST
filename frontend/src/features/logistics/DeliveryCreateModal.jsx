import { useEffect, useState } from "react";
import KNDatePicker from "../../components/KNDatePicker";
import { KeyRound, Truck, Package } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { createDelivery, fleetAvailability, unassignedShipments, MODE_LABEL } from "./logisticsApi";
import { formatQty } from "../../utils/formatters";

// FB-02 — buat pengiriman dari Surat Jalan yang belum diangkut. L07 LN-071: satu armada boleh membawa SJ
// dari beberapa pesanan (tiap pesanan tetap punya SJ sendiri); pesanan ambil sendiri tidak digabung.
// Moda mengikuti metode pemenuhan pesanan: pesanan AMBIL → "Diambil pelanggan" (kode pickup),
// pesanan KIRIM → ekspedisi (resi + biaya) atau armada sendiri (kendaraan master + sopir).
// Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP; Esc berlapis & klik latar lewat
// cangkang baku, terkunci saat menyimpan; galat di kaki pop-up). Testid `logistics-create-modal`/`-submit` tetap.
// G1-E (SJ-2, keputusan O13-1) — satu baris = satu NOMOR Surat Jalan (server mengelompokkan; `shipment_ids` = semua baris
// barangnya). Memilih baris memilih seluruh nomor itu: satu kertas SJ naik SATU kendaraan (server juga menyertakannya).
const idsOf = (s) => (s?.shipment_ids?.length ? s.shipment_ids : [s?.id].filter(Boolean));
const EMPTY = { courier_name: "", service_level: "", tracking_no: "", shipping_cost: 0, vehicle_id: "", vehicle_plate: "", driver_name: "", driver_user_id: "", eta: "", destination: "", receiver_phone: "", notes: "" };

export default function DeliveryCreateModal({ params, onClose, onCreated, preselectShipmentId = "" }) {
  const [ships, setShips] = useState([]);
  const [fleet, setFleet] = useState({ vehicles: [], drivers: [] });
  const [picked, setPicked] = useState([]);
  const [mode, setMode] = useState("expedition");
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [loadingShips, setLoadingShips] = useState(true);
  // UAT 24 Okt (audit UI tahap 2) — 61 SJ dulu tanpa cari.
  const [shipQ, setShipQ] = useState("");

  useEffect(() => {
    unassignedShipments(params).then((rows) => {
      setShips(rows);
      const pre = rows.find((r) => idsOf(r).includes(preselectShipmentId));
      if (pre) { setPicked(idsOf(pre)); applyShipment(pre, rows); }
    }).catch((e) => setErr(e.response?.data?.detail || "Gagal memuat Surat Jalan.")).finally(() => setLoadingShips(false));
    fleetAvailability(params).then(setFleet).catch(() => setFleet({ vehicles: [], drivers: [] }));
  }, []); // eslint-disable-line

  const isPicked = (s) => idsOf(s).some((id) => picked.includes(id));
  const pickedShip = ships.find(isPicked);
  const pickedOrder = pickedShip?.order_id;
  const isPickupOrder = pickedShip?.fulfillment_method === "ambil";
  const pickedRows = ships.filter(isPicked);
  const pickedOrders = [...new Set(pickedRows.map((s) => s.order_id))];
  // T1 — satu SO × satu gudang di satu kendaraan seharusnya SATU Surat Jalan; SJ terpisah yang terlanjur terbit (kirim per
  // baris) diberi tahu, tidak ditolak (nomor & tagihannya sudah ada).
  const splitSo = pickedRows.filter((s, i) => pickedRows.findIndex((x) => x.order_id === s.order_id
    && x.warehouse_id === s.warehouse_id) !== i).map((s) => s.order_number);
  const shipTerm = shipQ.trim().toLowerCase();
  const shownShips = shipTerm ? ships.filter((s) => isPicked(s) || [s.shipment_no, s.order_number, s.customer_name, s.product_name]
    .some((v) => String(v || "").toLowerCase().includes(shipTerm))) : ships;
  const blocked = (s) => pickedOrder && s.order_id !== pickedOrder && (isPickupOrder || s.fulfillment_method === "ambil");

  function applyShipment(s) {
    if (s.fulfillment_method === "ambil") { setMode("self_pickup"); setF((x) => ({ ...x, destination: "", eta: s.pickup_date || "" })); }
    else { setMode((m) => (m === "self_pickup" ? "expedition" : m)); setF((x) => ({ ...x, destination: x.destination || s.shipping_address || "", eta: x.eta || s.delivery_date || "" })); }
  }
  function toggle(s) {
    const ids = idsOf(s);
    if (isPicked(s)) { const next = picked.filter((x) => !ids.includes(x)); setPicked(next); if (!next.length) { setMode("expedition"); setF(EMPTY); } return; }
    if (blocked(s)) { setErr("Pesanan AMBIL SENDIRI tidak bisa digabung dengan pesanan lain dalam satu pengiriman."); return; }
    setErr(""); setPicked([...picked, ...ids]);
    if (!picked.length) applyShipment(s);
    else if (s.order_id !== pickedOrder) setF((x) => ({ ...x, destination: "" }));
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  function pickDriver(uid) {
    const u = fleet.drivers.find((x) => x.id === uid);
    setF({ ...f, driver_user_id: uid, driver_name: u ? u.name : f.driver_name });
  }
  function pickVehicle(vid) {
    const v = fleet.vehicles.find((x) => x.id === vid);
    const drv = v?.default_driver_user_id ? fleet.drivers.find((x) => x.id === v.default_driver_user_id) : null;
    setF({ ...f, vehicle_id: vid, vehicle_plate: v ? v.plate : f.vehicle_plate, ...(drv && !f.driver_user_id ? { driver_user_id: drv.id, driver_name: drv.name } : {}) });
  }

  async function save() {
    if (!picked.length) { setErr("Pilih minimal 1 Surat Jalan."); return; }
    setBusy(true); setErr("");
    try { const d = await createDelivery({ shipment_ids: picked, mode, ...f, shipping_cost: Number(f.shipping_cost) || 0 }); onCreated(d.id); }
    catch (e) { setErr(e.response?.data?.detail || "Gagal membuat pengiriman."); }
    finally { setBusy(false); }
  }

  const vehicleOpts = [{ value: "", label: "— pilih kendaraan (atau ketik plat manual) —" }, ...fleet.vehicles.map((v) => ({ value: v.id, label: `${v.plate} · ${v.type_label}${v.status !== "available" ? ` (${v.status_label})` : ""}`, disabled: v.status !== "available" }))];
  const modeOpts = isPickupOrder
    ? [{ value: "self_pickup", label: MODE_LABEL.self_pickup }]
    : [{ value: "expedition", label: "Ekspedisi (kurir pihak ketiga)" }, { value: "own_fleet", label: "Armada sendiri" }];

  return (
    <FormModal open onClose={onClose} size="lg" icon={Truck} title="Buat Pengiriman" testId="logistics-create-modal"
      busy={busy} error={err}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={onClose} disabled={busy}>Batal</button>
          <button type="button" data-testid="logistics-create-submit" className="primary-button" onClick={save} disabled={busy || !ships.length || !picked.length}>{busy ? "Menyimpan…" : mode === "self_pickup" ? "Siapkan pengambilan" : "Buat Pengiriman"}</button>
        </div>
      )}>
      <div className="grid gap-1">
        <label className="text-fs-12 font-bold text-kn-text-2">Surat Jalan yang diangkut *</label>
        {loadingShips ? <p className="text-fs-12 text-[#9A9BA3]">Memuat Surat Jalan…</p>
          : ships.length === 0 ? <p className="text-fs-12 text-[#9A9BA3]" data-testid="logistics-no-shipments">Tidak ada Surat Jalan yang menunggu diangkut (semua sudah punya pengiriman).</p> : (
          <>
          {ships.length > 8 && (
            <input data-testid="logistics-ship-search" className="field" placeholder="Cari nomor SJ, pesanan, pelanggan, barang…"
              aria-label="Cari Surat Jalan" value={shipQ} onChange={(e) => setShipQ(e.target.value)} />
          )}
          <div className="max-h-[200px] overflow-auto rounded-lg border border-[#E1E4EA] divide-y divide-[#F0F1F3]">
            {shownShips.length === 0 && <p className="px-2.5 py-2 text-fs-12 text-[#9A9BA3]" data-testid="logistics-ship-nomatch">Tidak ada Surat Jalan yang cocok.</p>}
            {shownShips.map((s) => (
              <label key={s.id} className={`flex items-center gap-2 px-2.5 py-1.5 text-fs-12 cursor-pointer hover:bg-[#F7F9FC] ${blocked(s) ? "opacity-50" : ""}`} data-testid={`logistics-ship-${s.id}`}>
                <input type="checkbox" checked={isPicked(s)} onChange={() => toggle(s)} className="h-4 w-4 accent-kn-action" />
                <span className="font-mono font-bold text-kn-action">{s.shipment_no}</span>
                <span className={`status-pill ${s.fulfillment_method === "ambil" ? "pill-purple" : "pill-info"}`}>{s.fulfillment_method === "ambil" ? "Ambil sendiri" : "Kirim"}</span>
                <span className="font-semibold">{s.order_number}</span>
                <span className="text-kn-text-2 truncate">{[s.customer_name, s.product_name].filter(Boolean).join(" · ") || "Data SJ tidak lengkap"}{Number(s.lines) > 1 ? ` · ${s.lines} barang` : ""}{s.qty_text ? ` · ${s.qty_text}` : Number(s.qty) > 0 ? ` · ${formatQty(s.qty)} ${s.unit || ""}` : ""}</span>
              </label>
            ))}
          </div>
          </>
        )}
      </div>

      {pickedOrders.length > 1 && (
        <div className="notice-bar info !mt-3 !py-1.5" data-testid="logistics-multi-order-notice"><Truck size={13} />
          <span className="text-fs-12">Satu armada untuk <b>{pickedOrders.length} pesanan</b> — tiap pesanan tetap memakai Surat Jalannya sendiri; manifest memuat semuanya. Alamat tujuan kosong = semua alamat pesanan.</span></div>
      )}
      {splitSo.length > 0 && (
        <div className="notice-bar warning !mt-3 !py-1.5" data-testid="logistics-split-so-notice"><Truck size={13} />
          <span className="text-fs-12">Pesanan <b>{[...new Set(splitSo)].join(", ")}</b> naik kendaraan ini dengan lebih dari satu Surat Jalan dari gudang yang sama. Lain kali pakai <b>Kirim satu muatan</b> di Ambil &amp; Kirim agar satu kendaraan = satu Surat Jalan per pesanan.</span></div>
      )}
      {isPickupOrder && (
        <div className="notice-bar info !mt-3 !py-1.5" data-testid="logistics-pickup-notice"><KeyRound size={13} />
          <span className="text-fs-12">Pesanan ini <b>diambil sendiri oleh pelanggan</b>{pickedShip?.pickup_date ? ` (tgl ${pickedShip.pickup_date})` : ""}. Sistem akan membuat <b>kode pickup</b>; tidak ada alamat kirim, sopir, atau kendaraan.</span></div>
      )}

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 mt-3">
        <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Jenis pengiriman</label>
          <KNSelect data-testid="logistics-mode" value={mode} onValueChange={setMode} className="field" disabled={isPickupOrder || !picked.length} options={modeOpts} />
          {!picked.length && <span className="text-fs-12 text-[#9A9BA3]" data-testid="logistics-mode-hint">Pilih Surat Jalan dulu.</span>}</div>
        <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">{mode === "self_pickup" ? "Tanggal ambil" : "ETA (perkiraan tiba)"}</label>
          <KNDatePicker data-testid="logistics-eta" value={f.eta} onChange={(v) => setF((x) => ({ ...x, eta: v }))} placeholder={mode === "self_pickup" ? "Tanggal pelanggan datang" : "Pilih tanggal ETA"} /></div>

        {mode === "expedition" && (<>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2 flex items-center gap-1"><Package size={11} /> Nama kurir / ekspedisi</label>
            <input data-testid="logistics-courier" className="field" placeholder="mis. JNE, SiCepat, Indah Cargo" value={f.courier_name} onChange={set("courier_name")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">No. Resi</label>
            <input data-testid="logistics-tracking" className="field" placeholder="boleh diisi nanti, wajib sebelum berangkat" value={f.tracking_no} onChange={set("tracking_no")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Layanan</label>
            <input data-testid="logistics-service" className="field" placeholder="mis. REG, YES, Cargo" value={f.service_level} onChange={set("service_level")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Biaya kirim <span className="font-normal normal-case">(opsional)</span></label>
            <MoneyInput testId="logistics-shipping-cost" value={f.shipping_cost} onChange={(v) => setF((x) => ({ ...x, shipping_cost: v }))} /></div>
        </>)}
        {mode === "own_fleet" && (<>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2 flex items-center gap-1"><Truck size={11} /> Kendaraan</label>
            {fleet.vehicles.length ? <KNSelect data-testid="logistics-vehicle-select" value={f.vehicle_id} onValueChange={pickVehicle} className="field" options={vehicleOpts} /> : null}
            <input data-testid="logistics-plate" className="field" placeholder="Plat kendaraan (manual bila belum terdaftar)" value={f.vehicle_plate} onChange={(e) => setF({ ...f, vehicle_plate: e.target.value, vehicle_id: "" })} />
            {!fleet.vehicles.length && <p className="text-fs-12 text-[#9A9BA3]">Belum ada kendaraan di master Armada — plat diketik manual.</p>}</div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Sopir</label>
            {fleet.drivers.length ? (
              <KNSelect data-testid="logistics-driver-select" value={f.driver_user_id} onValueChange={pickDriver} className="field"
                options={[{ value: "", label: "— pilih akun sopir —" }, ...fleet.drivers.map((u) => ({ value: u.id, label: `${u.name}${u.status === "on_trip" ? " (di jalan)" : ""}` }))]} />
            ) : null}
            <input data-testid="logistics-driver" className="field" placeholder="Nama sopir (bila tidak punya akun)" value={f.driver_name} onChange={set("driver_name")} /></div>
        </>)}
        {mode !== "self_pickup" && (
          <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">Alamat tujuan</label>
            <input data-testid="logistics-destination" className="field" value={f.destination} onChange={set("destination")} /></div>
        )}
        <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">{mode === "self_pickup" ? "Telepon pelanggan (untuk mengirim kode pickup)" : "Telepon penerima"}</label>
          <input data-testid="logistics-receiver-phone" type="tel" className="field" placeholder="kosong → otomatis dari kontak pelanggan" value={f.receiver_phone} onChange={set("receiver_phone")} /></div>
        <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">Catatan</label>
          <input data-testid="logistics-notes" className="field" value={f.notes} onChange={set("notes")} /></div>
      </div>
    </FormModal>
  );
}
