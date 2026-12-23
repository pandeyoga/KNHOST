import TokoPicker from "../../crm/picker/TokoPicker";

/**
 * PLB-T4 — `TokoPicker` ringkas untuk layar HP. Bentuk `compact` desktop = popover 380 px yang melayang; di HP daftar
 * harus mengalir selebar layar, jadi kotaknya dibuat statis dan penuh lewat penyeleksi anak (tanpa menyalin pemilih).
 */
export default function MobileTokoPicker(props) {
  return (
    <div className="[&>div>div]:!static [&>div>div]:!w-full [&>div>div]:!shadow-none">
      <TokoPicker compact {...props} />
    </div>
  );
}
