import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ListFilter, Printer, Camera } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import EntityBadge from "../../components/EntityBadge";
import MobileShell from "./MobileShell";
import { susunTab } from "./mobileTabs";
import MobileRegistration from "./MobileRegistration";   // PREP-B — pendaftaran awal gedung (opname awal RFID)
import { printSampleLabel, printInboundRollLabels, reprintRollLabel } from "./MobileTaskActions";
import { isNetworkError, queueScan } from "../../utils/offlineQueue";
import PrinterStatusWidget from "../../components/PrinterStatusWidget";
import AntreanCetakModal from "../rfid/AntreanCetakModal";   // G1-B — label menunggu: pindah printer / batalkan dari HP
import { CetakUlangButton } from "../rfid/CetakUlangDialog";
import { PrintRfidButton } from "../rfid/PrintRfidDialog";
import PageTabs from "../../components/PageTabs";
import { linkView, bukaDokumenNotif } from "./notifText";
import { InboundActions, OutboundActions, SampleCutActions } from "./MobileTaskActions";
import ErrorNotice from "../../components/ErrorNotice";
import { formatDateTime, formatQty } from "../../utils/formatters";
import { statusLabel } from "../../utils/statusVocab";
import { HeldMark } from "../wms/OutboundScanBadges";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana status baku (ikon + teks + warna)
import EmptyState, { isForbidden } from "../../components/EmptyState";   // FIX-8 — memuat/galat/tanpa izin
import { rollStatusLabel } from "../wms/inventory/inventoryConstants";
import { freshClass, useFreshIds, useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_MOBILE_TASKS, LIVE_TOPICS_UNTAGGED } from "../wms/liveWmsTopics";
import SaringanKerja, { KeteranganKerja, useSaringanKerja } from "../wms/SaringanKerja";   // G3-A — sama dengan komputer

// Audit UI HP (warehouse) — nama gudang, bukan id mentah ("wh_jakarta"); dipakai di Belum Tag & hasil pindai.
function useWarehouseNames() {
  const [names, setNames] = useState({});
  useEffect(() => {
    axios.get(`${API}/warehouses`).then((r) => {
      const list = Array.isArray(r.data) ? r.data : r.data?.items || [];
      setNames(Object.fromEntries(list.map((w) => [w.id, w.name || w.code || "Gudang tanpa nama"])));   // FIX-8 (G-OUT-02)
    }).catch(() => {});
  }, []);
  return names;
}

// UAT 24 Okt (audit UI tahap 2) — kode yang ada di data tetapi tak terpetakan dulu tampil mentah ("Waiting_goods",
// "Qc_pending", "Created"). FIX-8 — peta label dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "task_hp",
// istilah sama persis) + cadangan peta umum (bukan kode).
const statusText = (s) => statusLabel(s, "task_hp");
// FIX-2 (B1b UI-54) — tugas menunggu keputusan QC / ditolak QC bukan pekerjaan terima petugas: dihitung terpisah dan
// berpil abu (dulu ikut "30 terbuka" dengan pil oranye yang sama).
const WAITING_QC = ["qc_pending", "qc_check", "qc_rejected"];
// FIX-8 (B1 UI-08, B1b "semua pil oranye") — nada lencana: eskalasi = bahaya, menunggu/ditolak QC = netral (FIX-2),
// sisanya = nada kosakata status (berjalan = info, menunggu = perhatian) — tidak lagi satu warna untuk semua.
const toneFor = (s) => (s === "escalated" ? "danger" : WAITING_QC.includes(s) ? "neutral" : undefined);

function TaskList({ type, focusTaskId, onFocused, currentUser }) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(focusTaskId || "");
  const [lastCut, setLastCut] = useState(null);
  const [lastInbound, setLastInbound] = useState(null);
  const [fromCache, setFromCache] = useState(false);
  const [truncated, setTruncated] = useState(false);   // FIX-7 (B3b LST-01) — header `X-Truncated` FIX-5 kini ditampilkan
  // UAT 24 Okt (audit UI tahap 2) — daftar Masuk 100+ kartu dulu tanpa judul/jumlah/cari.
  const [q, setQ] = useState("");
  // G3-A — daftar = semua PT di gudang tempat kerja; PT hanya label di kartunya (dulu juga saringan). Yang menyaring =
  // pekerjaannya: tanggal, kota, pengantar, pemasok (dikerjakan server, sama dengan layar komputer).
  const kerja = useSaringanKerja(type === "inbound" ? "masuk" : "keluar");
  const [bukaSaring, setBukaSaring] = useState(false);
  const saringRef = useRef({}); saringRef.current = kerja.param;
  const whNames = useWarehouseNames();
  // DS-T9 — `{quiet}` (sinyal seketika jenis tugas ini / `wms`): kartu diganti tanpa kedip, kartu yang terbuka & isian
  // aksinya tetap (kunci = id tugas), gagal diam tidak mengganti daftar dengan galat, tugas baru disorot.
  const loadTurn = useLoadTurn();
  const { freshIds, markFrom } = useFreshIds();
  const load = (opts) => {
    const turn = loadTurn(opts);
    return axios.get(`${API}/wms/tasks`, { params: { jenis: type, ...saringRef.current } }).then((r) => {
      if (!turn.current()) return;
      const next = rememberDocEntities((Array.isArray(r.data) ? r.data : r.data.items || r.data.tasks || []).filter((t) => (type === "sample_cut" ? t.task_subtype === "sample_cut" : ((t.flow_type || t.type) === type && t.task_subtype !== "sample_cut")) && !["completed", "shipped", "cancelled", "done", "dispatched"].includes(t.status)));
      if (turn.quiet) markFrom(rows, next);
      setFromCache(r.headers?.["x-from-cache"] === "true"); setTruncated(String(r.headers?.["x-truncated"] || "0") === "1"); setRows(next);
      setErr("");   // layar galat pulih sendiri begitu muat (juga muat ulang seketika) berhasil
    }).catch((e) => { if (turn.current() && !turn.quiet) setErr(e); })   // FIX-8 (B1b UI-49) — objek galat dibawa: 403 = "tanpa akses", bukan teks mentah; FIX-7: tanda terpotong
      .finally(() => turn.end());
  };
  useEffect(() => { load(); }, [type, kerja.param]); // eslint-disable-line
  useLive(LIVE_TOPICS_MOBILE_TASKS[type] || ["wms"], (o) => load(o), { anyEntity: true });   // tugas lintas PT
  // Pindai → aksi: kartu tugas hasil pindai dibuka & digulir ke layar, lalu fokus dilepas.
  useEffect(() => {
    if (!focusTaskId || rows === null) return;
    setOpen(focusTaskId);
    document.querySelector(`[data-testid="mw-task-${focusTaskId}"]`)?.scrollIntoView({ block: "center" });
    onFocused?.();
  }, [focusTaskId, rows]); // eslint-disable-line
  // Audit UI HP (warehouse/Masuk) — galat muat (mis. sesi baru saja diperbarui → 401 sesaat) kini bisa dicoba ulang.
  if (err) {
    return (
      <div className="p-3">
        <EmptyState kind={isForbidden(err) ? "forbidden" : "error"} what="tugas gudang" error={err}
          onRetry={() => { setErr(""); load(); }} testId="mw-task-error" />
      </div>
    );
  }
  if (rows === null) return <EmptyState kind="loading" what="tugas" testId="mw-task-loading" />;
  const label = { inbound: "barang masuk", outbound: "barang keluar", sample_cut: "potong sample" }[type] || type;
  if (!rows.length && !kerja.aktif) return <div className="p-8 text-center text-fs-14 text-kn-text-2" data-testid="mw-task-empty">Tidak ada tugas {label} yang terbuka.</div>;
  const Actions = { inbound: InboundActions, outbound: OutboundActions, sample_cut: SampleCutActions }[type];
  const term = q.trim().toLowerCase();
  const shownRows = term ? rows.filter((t) => [t.product_name, t.sku, t.po_number, t.order_number, t.customer_name, whNames[t.warehouse_id] || t.warehouse_name, statusText(t.status), t.work_entity_name, t.task_kind_label]
    .some((v) => String(v || "").toLowerCase().includes(term))) : rows;
  return (
    <div className="space-y-2 p-3" data-testid={`mw-task-list-${type}`}>
      <div className="flex items-baseline justify-between px-1">
        <b className="kn-hp-title capitalize" data-testid={`mw-task-title-${type}`}>Tugas {label}</b>
        <span className="kn-hp-support" data-testid={`mw-task-count-${type}`}>
          {term ? `${shownRows.length} dari ${rows.length} terbuka` : (() => {
            const waiting = rows.filter((t) => WAITING_QC.includes(t.status)).length;
            return waiting ? `${rows.length - waiting} perlu dikerjakan · ${waiting} menunggu/ditolak QC` : `${rows.length} terbuka`;
          })()}
        </span>
      </div>
      {kerja.pilihan?.kapan && (
        <div className="space-y-2">
          <button type="button" className="secondary-button btn-touch w-full" aria-expanded={bukaSaring} onClick={() => setBukaSaring((v) => !v)}
            data-testid={`mw-task-saring-${type}`}><ListFilter size={16} aria-hidden="true" /> Saring{kerja.jumlahSaringan ? ` (${kerja.jumlahSaringan})` : ""}</button>
          {bukaSaring && (
            <div className="m-card space-y-2 p-3" data-testid={`mw-task-saring-isi-${type}`}>
              <SaringanKerja kerja={kerja} hp testId={`mw-kerja-${type}`} />
              {kerja.jumlahSaringan > 0 && <button type="button" className="secondary-button btn-touch w-full" onClick={kerja.kosongkan}
                data-testid={`mw-task-saring-kosong-${type}`}>Hapus saringan</button>}
            </div>
          )}
        </div>
      )}
      {(rows.length > 5 || term) && (
        <input className="kn-input-touch" placeholder="Cari produk, PO/SO, gudang…"
          aria-label={`Cari tugas ${label}`} value={q} onChange={(e) => setQ(e.target.value)} data-testid={`mw-task-search-${type}`} />
      )}
      {(term || kerja.aktif) && shownRows.length === 0 && <div className="p-6 text-center text-fs-14 text-kn-text-2" data-testid={`mw-task-nomatch-${type}`}>Tidak ada tugas yang cocok.</div>}
      {truncated && <div className="notice-bar warning text-fs-14" data-testid="mw-task-truncated">Tugas aktif lebih banyak dari yang dapat dimuat HP — yang tampil = tugas TERBARU. Lihat daftar lengkap di layar desktop Operasi Gudang.</div>}
      {fromCache && <div className="notice-bar warning text-fs-14" data-testid="mw-task-from-cache">Offline — menampilkan daftar tugas terakhir yang tersimpan di HP. Aksi akan diantrekan.</div>}
      {lastInbound && (
        <div className="m-card p-3 bg-kn-success-soft space-y-2" data-testid={`mw-inbound-done-${lastInbound.task.id}`}>
          <div className="notice-bar success" data-testid={`mw-action-msg-${lastInbound.task.id}`}>SELESAI · {lastInbound.task.product_name} · {lastInbound.rolls.length} roll baru masuk stok{lastInbound.rolls.length ? `: ${lastInbound.rolls.map((r) => r.roll_no).join(", ")}` : ""}</div>
          {(lastInbound.warnings || []).length > 0 && <div className="notice-bar warning text-fs-14" data-testid={`mw-inbound-warn-${lastInbound.task.id}`}>{lastInbound.warnings.join(" · ")}</div>}
          {lastInbound.rolls.length > 0 && <button className="primary-button btn-touch w-full" onClick={() => printInboundRollLabels(lastInbound.task, lastInbound.rolls)} data-testid={`mw-inbound-print-${lastInbound.task.id}`}><Printer size={16} /> Cetak label {lastInbound.rolls.length} roll</button>}
          {lastInbound.rolls.length > 0 && <PrintRfidButton source={`grn:${lastInbound.task.id}`} rollIds={lastInbound.rolls.map((r) => r.id)} lastJob={null}
            className="secondary-button btn-touch w-full" testId={`mw-inbound-rfid-${lastInbound.task.id}`} title="Cetak label RFID — hasil penerimaan" />}
          <button className="secondary-button btn-touch w-full" onClick={() => setLastInbound(null)} data-testid={`mw-inbound-done-close-${lastInbound.task.id}`}>Tutup</button>
        </div>
      )}
      {lastCut && (
        <div className="m-card p-3 bg-kn-success-soft space-y-2" data-testid={`mw-sample-done-${lastCut.taskId}`}>
          <div className="notice-bar success" data-testid={`mw-action-msg-${lastCut.taskId}`}>DIPOTONG · {lastCut.res.cut_roll_no} → <b>{lastCut.res.child_roll_no}</b> · {lastCut.res.length} {lastCut.res.unit} · {lastCut.res.sales_order_number} — lanjut Berangkatkan di kartu tugas</div>
          <button className="primary-button btn-touch w-full" onClick={() => printSampleLabel(lastCut.res)} data-testid={`mw-sample-print-${lastCut.taskId}`}><Printer size={16} /> Cetak label potongan</button>
          {lastCut.res.child_roll_id && <PrintRfidButton rollIds={[lastCut.res.child_roll_id]} className="secondary-button btn-touch w-full"
            testId={`mw-sample-rfid-${lastCut.taskId}`} title={`Cetak label RFID — ${lastCut.res.child_roll_no || "potongan"}`} />}
          <button className="secondary-button btn-touch w-full" onClick={() => setLastCut(null)} data-testid={`mw-sample-done-close-${lastCut.taskId}`}>Tutup</button>
        </div>
      )}
      {shownRows.map((t) => (
        <div key={t.id} className={`m-card p-3 ${focusTaskId === t.id ? "ring-2 ring-kn-action" : ""} ${freshClass(freshIds, t.id)}`} data-testid={`mw-task-${t.id}`} onClick={() => setOpen(open === t.id ? "" : t.id)}>
          <div className="flex items-center justify-between"><b className="kn-hp-title">{t.product_name || t.sku || "Produk tanpa nama"}</b>
            <StatusBadge status={t.status} domain="task_hp" tone={toneFor(t.status)} testId={`mw-task-status-${t.id}`} /></div>
          {/* FIX-1 (K-B1-02, B2a FLW-IN-07) — tiap kartu menyebut PT pemilik & jenis tugas (daftar kini lintas PT). */}
          <div className="flex flex-wrap items-center gap-1.5 mt-1" data-testid={`mw-task-tags-${t.id}`}>
            {t.task_kind_label && <span className="kn-hp-tag" data-testid={`mw-task-kind-${t.id}`}>{t.task_kind_label}</span>}
            {t.work_entity_id && <EntityBadge entityId={t.work_entity_id} />}
          </div>
          {t.held_reason && <div className="mt-1"><HeldMark task={t} /></div>}
          <div className="kn-hp-info mt-1"><KeteranganKerja task={t} arah={type === "inbound" ? "masuk" : "keluar"} /></div>
          {t.customer_name || t.supplier_name ? <div className="kn-hp-info">{t.customer_name || t.supplier_name}</div> : null}
          <div className="kn-hp-info mt-1">{t.warehouse_name || whNames[t.warehouse_id] || "Gudang"} · qty <b className="tabular-nums">{formatQty(t.quantity)}</b> {t.unit || ""}{t.order_number ? ` · ${t.order_number}` : ""}{t.po_number ? ` · ${t.po_number}` : ""}{t.task_subtype === "sample_cut" ? " · SAMPEL" : ""}</div>
          {open === t.id && Actions && <div onClick={(e) => e.stopPropagation()}><Actions task={t} currentUser={currentUser} onDone={load} onCut={(res) => { setLastCut({ taskId: t.id, res }); load(); }} onCompleted={(res) => { setLastInbound(res); load(); }} /></div>}
        </div>
      ))}
    </div>
  );
}

function ScanPanel({ onOpenTask }) {
  const [epc, setEpc] = useState("");
  const [res, setRes] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [busy, setBusy] = useState(false);
  const [cam, setCam] = useState(false);
  const [antrean, setAntrean] = useState(false);
  const [myBin, setMyBin] = useState(() => localStorage.getItem("kn_my_bin") || "");
  const setBin = (v) => { setMyBin(v); localStorage.setItem("kn_my_bin", v); };
  const videoRef = useRef(null);
  const canCamera = typeof window !== "undefined" && "BarcodeDetector" in window && !!navigator.mediaDevices;
  const whNames = useWarehouseNames();
  // FIX-8 (G-OUT-01/02) — waktu WIB lewat formatter tunggal (dulu zona HP); gudang/bin tanpa id mentah.
  const fmtScan = (s) => s ? `${formatDateTime(s.at)} · ${s.by || "-"}${s.warehouse_id ? ` · ${whNames[s.warehouse_id] || s.warehouse_name || "gudang lain"}` : ""}${s.bin_code ? ` · bin ${s.bin_code}` : s.bin_id ? " · bin tercatat" : ""}` : "";
  const lookup = async (code) => {
    if (!code.trim()) return;
    setBusy(true); setRes(null); setTasks([]);
    try {
      const { data } = await axios.get(`${API}/rfid/lookup`, { params: { code: code.trim(), bin_id: myBin || undefined } });
      const r = data.roll || {};
      const held = ["reserved", "committed", "picked", "packed"].includes(r.status);
      setRes({ kind: held ? "warn" : "ok", title: held ? "TERIKAT PESANAN" : "COCOK", roll: r, productName: data.product_name, lastScan: data.last_scan,
        text: `${r.roll_no} · ${data.product_name || r.sku || ""} · status ${rollStatusLabel(r.status)} · ${whNames[r.warehouse_id] || r.warehouse_name || ""} · sisa ${r.length_remaining == null ? "-" : formatQty(r.length_remaining)} ${r.unit || ""} · ${data.via === "rfid" ? "via tag RFID" : "via label QR"}${data.tagged ? "" : " · roll belum bertag"}` });
      // Pindai → aksi: tugas terbuka yang menyentuh roll ini (dari backend) langsung ditawarkan.
      setTasks(data.open_tasks || []);
    } catch (e) {
      if (isNetworkError(e)) {
        // Offline: jejak pindai disimpan di HP, dikirim saat online. Data roll tak bisa ditampilkan tanpa server.
        queueScan(code.trim(), { bin_id: myBin || undefined });
        setRes({ kind: "warn", title: "OFFLINE — PINDAI TERSIMPAN", text: `${code.trim()} akan tercatat saat sinyal kembali${myBin ? ` (bin ${myBin})` : ""}. Data roll tidak bisa ditampilkan saat offline.` });
      } else { const d = e.response?.data?.detail; setRes({ kind: "bad", title: e.response?.status === 404 ? "KODE TIDAK DIKENAL" : "GAGAL", text: (d && (d.message || d)) || "Pindai gagal, coba lagi." }); }
    }
    finally { setBusy(false); }
  };
  const reprint = () => res?.roll && reprintRollLabel(res.roll, res.productName);
  const TAB_OF = { inbound: "inbound", outbound: "outbound", sample_cut: "sample" };
  const LABEL_OF = { inbound: "Terima", outbound: "Ambil", sample_cut: "Potong" };
  // Kamera HP → BarcodeDetector (QR label berisi nomor roll). Fallback: ketik / pemindai fisik.
  useEffect(() => {
    if (!cam || !canCamera) return undefined;
    let stream; let timer; let stop = false;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (videoRef.current) { videoRef.current.srcObject = stream; await videoRef.current.play(); }
        const det = new window.BarcodeDetector({ formats: ["qr_code", "code_128"] });
        const tick = async () => {
          if (stop) return;
          try { const codes = await det.detect(videoRef.current); if (codes.length) { const v = codes[0].rawValue; setEpc(v); setCam(false); lookup(v); return; } } catch (_) { /* frame belum siap */ }
          timer = setTimeout(tick, 350);
        };
        tick();
      } catch (_) { setCam(false); setRes({ kind: "bad", title: "KAMERA TIDAK TERSEDIA", text: "Izinkan kamera atau ketik nomor roll / EPC." }); }
    })();
    return () => { stop = true; clearTimeout(timer); if (stream) stream.getTracks().forEach((t) => t.stop()); };
  }, [cam]); // eslint-disable-line
  const Icon = res?.kind === "ok" ? CheckCircle2 : AlertTriangle;
  return (
    <div className="p-4 space-y-3" data-testid="mw-scan">
      <p className="kn-hp-support">Pindai QR label (nomor roll) atau tag EPC. Hasil ditampilkan besar: ikon + teks, bukan warna saja.</p>
      {/* Audit UI HP (Pindai) — dua isian kini berlabel & berukuran huruf sama (dulu placeholder saja, 18px vs 13px). */}
      <label className="block">
        <span className="field-label">Nomor roll / tag EPC</span>
        <input className="kn-input-touch min-h-touch-primary" placeholder="Pindai atau ketik…" value={epc} onChange={(e) => setEpc(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") lookup(epc); }} data-testid="mw-scan-input" autoFocus />
      </label>
      <label className="block">
        <span className="field-label">Bin / lokasi saya <span className="normal-case font-normal">(opsional, diingat di HP)</span></span>
        <input className="kn-input-touch" placeholder="mis. A1-01" value={myBin} onChange={(e) => setBin(e.target.value)} data-testid="mw-scan-bin" />
      </label>
      <div className="flex gap-2">
        <button className="primary-button btn-touch btn-primary-cta flex-1" disabled={busy} onClick={() => lookup(epc)} data-testid="mw-scan-btn">{busy ? "Mencari…" : "Pindai"}</button>
        {canCamera && <button className="secondary-button btn-touch" onClick={() => setCam((c) => !c)} data-testid="mw-scan-camera-btn" aria-label="Kamera"><Camera size={20} /></button>}
      </div>
      {cam && <video ref={videoRef} className="w-full rounded-xl bg-black" muted playsInline data-testid="mw-scan-video" />}
      {res && (
        <div className={`rounded-2xl p-5 text-center ${res.kind === "ok" ? "bg-kn-success-soft" : res.kind === "warn" ? "bg-kn-warning-soft" : "bg-kn-danger-soft"}`} data-testid={`mw-scan-result-${res.kind}`}>
          <Icon size={44} className="mx-auto" />
          <div className="text-xl font-bold mt-2">{res.title}</div>
          <div className="kn-hp-info mt-1">{res.text}</div>
          {res.roll && (
            <div className="mt-3 space-y-2 text-left">
              <div className="kn-hp-support" data-testid="mw-scan-last">Pindai ini tercatat{myBin ? ` di bin ${myBin}` : ""}. Terakhir sebelumnya: <b>{res.lastScan ? fmtScan(res.lastScan) : "belum pernah"}</b></div>
              <CetakUlangButton rolls={[{ ...res.roll, product_name: res.productName, qty: res.roll.length_remaining }]} testId="mw-scan-cetak-ulang"
                className="secondary-button btn-touch w-full" ikon={16} />
              <button className="ghost-button btn-touch w-full" onClick={reprint} data-testid="mw-scan-reprint"><Printer size={16} /> Cetak label QR lewat HP ini</button>
              {tasks.length > 0 && <div className="kn-hp-support font-semibold" data-testid="mw-scan-tasks">Tugas terbuka untuk roll ini:</div>}
              {tasks.map((t) => (
                <button key={t.id} className="primary-button btn-touch w-full !justify-between" onClick={() => onOpenTask?.(t.task_subtype === "sample_cut" ? "sample" : (TAB_OF[t.flow_type] || "inbound"), t.id)} data-testid={`mw-scan-task-${t.id}`}>
                  <span>{t.task_subtype === "sample_cut" ? "Potong" : (LABEL_OF[t.flow_type] || t.flow_type)} · {t.product_name || t.sku || "Produk tanpa nama"}{t.task_subtype === "sample_cut" && t.customer_name ? ` · ${t.customer_name}` : ""}</span><span className="text-fs-14 opacity-90">{t.order_number || t.po_number || statusText(t.status)}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="pt-2" data-testid="mw-printer-status"><div className="kn-hp-support font-semibold mb-1">Printer label gudang</div><PrinterStatusWidget compact />
        <button type="button" className="secondary-button btn-touch mt-2 w-full" onClick={() => setAntrean(true)} data-testid="mw-antrean-cetak"><Printer size={16} /> Lihat antrean cetak</button>
        {antrean && <AntreanCetakModal onClose={() => setAntrean(false)} />}</div>
    </div>
  );
}

const UNTAGGED_PAGE = 30;

function UntaggedPanel() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  // Audit UI HP (Belum Tag) — dulu 500 baris dirender sekaligus tanpa cari/halaman.
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(UNTAGGED_PAGE);
  const whNames = useWarehouseNames();
  // DS-T9 — `{quiet}` (roll baru / tag baru): daftar diganti diam, cari & "Tampilkan lagi" tetap, gagal diam tidak menghapus.
  const loadTurn = useLoadTurn();
  const { freshIds, markFrom } = useFreshIds();
  const load = (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setErr(null);
    return axios.get(`${API}/rfid/untagged-rolls`).then((r) => {
      if (!turn.current()) return;
      const next = Array.isArray(r.data) ? r.data : r.data.rolls || r.data.items || [];
      if (turn.quiet) markFrom(rows, next);
      setRows(next); setErr(null);
    })
      .catch((e) => { if (turn.current() && !turn.quiet) { setErr(e); setRows([]); } }).finally(() => turn.end());
  };
  useEffect(() => { load(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  useLive(LIVE_TOPICS_UNTAGGED, (o) => load(o), { anyEntity: true });   // roll lintas PT
  if (err) return <div className="p-3"><ErrorNotice message={err} onRetry={load} testId="mw-untagged-error" /></div>;   // dulu "Semua roll sudah bertag"
  if (rows === null) return <div className="p-6 text-center text-sm">Memuat…</div>;
  if (!rows.length) return <div className="p-8 text-center text-fs-14 text-kn-text-2" data-testid="mw-untagged-empty">Semua roll sudah bertag.</div>;
  const term = q.trim().toLowerCase();
  const filtered = term ? rows.filter((r) => [r.roll_no, r.product_name, r.sku, r.lot, whNames[r.warehouse_id]]
    .some((v) => String(v || "").toLowerCase().includes(term))) : rows;
  const LIMIT = 500;   // batas server (/rfid/untagged-rolls)
  return (
    <div className="space-y-2 p-3" data-testid="mw-untagged-list">
      {/* UAT 24 Okt (audit UI tahap 2) — dulu "500+" di atas tetapi "(470 tersisa)" di bawah: dua angka berbeda dasar. */}
      <div className="kn-hp-support px-1" data-testid="mw-untagged-count">{rows.length >= LIMIT
        ? `Lebih dari ${LIMIT} roll belum bertag — ${LIMIT} pertama dimuat ke HP (termasuk potongan baru).`
        : `${rows.length} roll belum bertag (termasuk potongan baru).`}</div>
      <input className="kn-input-touch" placeholder="Cari nomor roll, produk, SKU, gudang…"
        aria-label="Cari roll belum bertag" value={q} onChange={(e) => { setQ(e.target.value); setShown(UNTAGGED_PAGE); }} data-testid="mw-untagged-search" />
      {filtered.length === 0 && <div className="p-6 text-center text-fs-14 text-kn-text-2" data-testid="mw-untagged-nomatch">Tidak ada roll yang cocok.</div>}
      {filtered.slice(0, shown).map((r) => (
        <div key={r.id} className={`m-card p-3 flex items-center justify-between ${freshClass(freshIds, r.id)}`} data-testid={`mw-untagged-${r.id}`}>
          <div className="min-w-0"><b className="kn-hp-title">{r.roll_no}</b><div className="kn-hp-support">{r.product_name || r.sku || "Produk tanpa nama"} · {whNames[r.warehouse_id] || r.warehouse_name || "Gudang"} · sisa <span className="tabular-nums">{formatQty(r.length_remaining)}</span> {r.unit || ""}</div></div>
          <PrintRfidButton rollIds={[r.id]} testId={`mw-untagged-print-${r.id}`} label="Cetak label" className="secondary-button btn-touch shrink-0"
            title={`Cetak label RFID — ${r.roll_no}`} onCreated={() => load({ quiet: true })} />
        </div>
      ))}
      {filtered.length > shown && (
        <button className="secondary-button btn-touch w-full" onClick={() => setShown((n) => n + UNTAGGED_PAGE)} data-testid="mw-untagged-more">
          Tampilkan {Math.min(UNTAGGED_PAGE, filtered.length - shown)} lagi ({shown} dari {filtered.length} yang dimuat sudah tampil)
        </button>
      )}
    </div>
  );
}

/** Pintu ke Kedatangan Barang: foto surat jalan langsung dari kamera HP → dibaca otomatis. */
export function GrnEntryCard({ onOpen }) {
  return (
    <div className="px-3 pt-3">
      <button type="button" data-testid="mobile-open-grn" onClick={onOpen} className="m-card m-press flex w-full min-h-touch items-center gap-3 p-3 text-left">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-kn-action-soft text-kn-action"><Camera size={20} /></span>
        <span className="min-w-0 flex-1"><b className="block kn-hp-title">Kedatangan Barang</b><span className="kn-hp-support">Foto surat jalan dari kamera HP — dibaca otomatis, lalu cek & hitung.</span></span>
      </button>
    </div>
  );
}

/**
 * Fase 3 · P7 (L-09) — tab "Belum Tag" bergabung ke tab "Pindai" (PageTabs Pindai · Belum Tag) supaya bilah bawah
 * tetap ≤ 5 tab dengan tab baku "Lainnya" (akun, PT, push, satu "Tampilan desktop", Keluar). Testid lama
 * `mobile-tab-btn-untagged` → `mw-pindai-tabs-untagged`.
 */
function ScanTab({ onOpenTask }) {
  const [part, setPart] = useState("scan");
  return (
    <>
      <div className="px-3 pt-2">
        <PageTabs testId="mw-pindai-tabs" value={part} onChange={setPart} ariaLabel="Pindai atau roll belum bertag"
          tabs={[{ key: "scan", label: "Pindai" }, { key: "untagged", label: "Belum Tag" }, { key: "register", label: "Daftar Awal" }]} />
      </div>
      {part === "scan" ? <ScanPanel onOpenTask={onOpenTask} /> : part === "register" ? <MobileRegistration /> : <UntaggedPanel />}
    </>
  );
}

/** Tab "Keluar" = kirim ke pelanggan + potong sample (dulu dua tab; tempatnya kini untuk "Stok"). */
function OutTab({ part, setPart, list }) {
  return (
    <>
      <div className="px-3 pt-2">
        <PageTabs testId="mw-keluar-tabs" value={part} onChange={setPart} ariaLabel="Barang keluar atau potong sample"
          tabs={[{ key: "outbound", label: "Barang keluar" }, { key: "sample_cut", label: "Potong sample" }]} />
      </div>
      {list(part)}
    </>
  );
}

export default function MobileWarehouseApp(props) {
  const [focus, setFocus] = useState(null);
  const [tab, setTab] = useState(props.initialTab);
  useEffect(() => { if (props.initialTab) setTab(props.initialTab); }, [props.initialTab]);
  const [keluar, setKeluar] = useState("outbound");
  const openFull = (navId, view, opts) => {
    if (props.onOpenFull) { props.onOpenFull(navId, view, opts); return; }
    props.onNavigate?.(navId, view);
  };
  // Lonceng (L-09): dokumennya bila ditunjuk, selain itu tautan notifikasi → layar penuh sementara (tombol kembali ke aplikasi HP).
  const openNotif = (n) => {
    if (bukaDokumenNotif(n, { role: props.user?.role, onOpenDocument: props.onOpenDocument })) return true;
    const view = linkView(n);
    if (!view) return false;
    openFull(view, view);
    return true;
  };
  // FIX-1 — ganti cakupan lokasi (tombol PT di kepala) → daftar dimuat ulang (key).
  const list = (type) => <TaskList key={`${type}|${props.locationChoice || ""}`} type={type} focusTaskId={focus?.type === type ? focus.taskId : ""} onFocused={() => setFocus(null)}
    currentUser={props.user} />;   // G3-A — bar Surat Pengambilan Barang menurut izin pengguna
  // Pindai → aksi: buka tab tugasnya dengan kartu tugas itu terbuka.
  const keTugas = (go) => (t, taskId) => {
    const type = { inbound: "inbound", outbound: "outbound", sample: "sample_cut" }[t];
    setFocus({ type, taskId });
    if (type !== "inbound") setKeluar(type);
    go(type === "inbound" ? "inbound" : "outbound");
  };
  const tabs = susunTab(props.user, {
    inbound: { render: () => <><GrnEntryCard onOpen={() => openFull("wms-operations", "goods-receipts")} />{list("inbound")}</> },
    outbound: { render: () => <OutTab part={keluar} setPart={setKeluar} list={list} /> },
    scan: { render: ({ setTab: go }) => <ScanTab onOpenTask={keTugas(go)} /> },
  });
  return <MobileShell {...props} tabs={tabs} tab={tab} onTabChange={setTab} testId="mobile-warehouse-app" onOpenFull={openFull} onOpenNotif={openNotif} />;
}
