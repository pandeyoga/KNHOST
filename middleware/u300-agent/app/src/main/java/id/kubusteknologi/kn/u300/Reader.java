package id.kubusteknologi.kn.u300;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.SystemClock;
import com.rscja.deviceapi.RFIDWithUHFA4;
import com.rscja.deviceapi.entity.AntennaConnectState;
import com.rscja.deviceapi.entity.AntennaState;
import com.rscja.deviceapi.entity.Gen2Entity;
import com.rscja.deviceapi.entity.GPIStateEntity;
import com.rscja.deviceapi.enums.AntennaEnum;
import org.json.*;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import id.kubusteknologi.kn.u300.core.AntennaGuard;
import id.kubusteknologi.kn.u300.core.PortProbe;
import id.kubusteknologi.kn.u300.core.RadioSetup;
import id.kubusteknologi.kn.u300.core.RawRead;
import id.kubusteknologi.kn.u300.core.ReadQueue;

/**
 * Batas integrasi SDK Chainway (RFIDWithUHFA4, AAR 20251103). Callback inventory HANYA menyalin string &
 * cap waktu ke {@link ReadQueue} (AUD-MW-24). Setelan radio = set + baca ulang (AUD-MW-04). Sebelum inventory:
 * port layanan bawaan sesudah init() (RE-05) dan sambungan antena port profil (RE-03). Selama berjalan
 * {@link #lostReason()} mendeteksi modul yang dilepas SDK lain (RE-04). Berhenti = {@code free()} (modul dimatikan);
 * {@code stopInventory()} SDK selalu true sehingga BUKAN konfirmasi berhenti (RL-01). Signature diperiksa dengan javap
 * terhadap AAR; perilaku firmware U300 dibuktikan lewat uji meja K-RFID-03 (bukan di sini).
 */
final class Reader implements RadioSetup.Port {
    /** Paket layanan UHF bawaan yang dimatikan SDK saat init bila {@code sys.uhf.service.enable=1} [AAR]. */
    static final String BUILTIN_PACKAGE="cn.cw.uhf.tcpserver";
    private RFIDWithUHFA4 sdk;
    private final boolean simulation;
    /** RL-06: layanan sedang berhenti — ditulis TANPA kunci monitor sehingga start() yang sedang berjalan melihatnya. */
    private volatile boolean closed;
    final Map<String,Integer> simLevels=new ConcurrentHashMap<>();
    private long gpiCalls,gpiNanos,gpiMaxNanos,gpiFailures;
    private volatile JSONArray setupReport=new JSONArray();
    private volatile JSONObject builtin=new JSONObject();
    Reader(boolean sim){simulation=sim;}
    /** RL-06: dipanggil onDestroy sebelum apa pun; start() berikut/berjalan tidak memulai inventory dan mem-free() modul. */
    void markClosed(){closed=true;}
    /** start() ditolak dengan pesan untuk operator apa adanya (init gagal, layanan bawaan masih aktif, layanan berhenti). */
    static final class Refused extends Exception{Refused(String m){super(m);}}

    /** Pemeriksaan layanan UHF bawaan (audit §7, uji meja butir 9) — hanya API yang ada di AAR + socket standar. */
    JSONObject builtinCheck(Context context,int[] ports){
        JSONObject o=new JSONObject();
        try{
            o.put("checked_at",Json.now());
            if(simulation){o.put("mode","simulation");return o;}
            String prop="";
            try{prop=RFIDWithUHFA4.getInstance().readTcpServiceState();}catch(Throwable e){prop="error:"+e.getClass().getSimpleName();}
            o.put("sys_uhf_service_enable",prop);
            boolean installed;
            try{context.getPackageManager().getPackageInfo(BUILTIN_PACKAGE,0);installed=true;}catch(PackageManager.NameNotFoundException e){installed=false;}
            o.put("builtin_package_installed",installed).put("open_ports",new JSONArray(PortProbe.open("127.0.0.1",ports,200)));
        }catch(JSONException e){throw new IllegalStateException(e);}
        builtin=o;return o;
    }
    JSONObject builtin(){return builtin;}
    /** Uji meja: pakai instance SDK milik Bench untuk adapter RadioSetup.Port (tanpa start inventory agent). */
    synchronized void attach(RFIDWithUHFA4 instance){sdk=instance;}
    JSONArray setupReport(){return setupReport;}

    /** RL-06: layanan berhenti di tengah start() → modul di-free() di sini, inventory tidak dimulai. */
    private void abortIfClosed(String at) throws Refused{if(closed){stop();throw new Refused("Layanan berhenti saat start ("+at+"); inventory tidak dimulai, modul di-free().");}}

    synchronized void start(Context context,Config config,ReadQueue<RawRead> queue) throws Exception{
        if(closed)throw new Refused("Layanan berhenti; reader tidak dimulai.");
        if(simulation){setupReport=RadioSetup.apply(new SimRadio(),config.radio,config.antennas);return;}
        sdk=RFIDWithUHFA4.getInstance();
        if(!sdk.init(context))throw new Refused("SDK init gagal. Kemungkinan modul UHF dipegang layanan bawaan ("+BUILTIN_PACKAGE+", sys.uhf.service.enable="+builtin.optString("sys_uhf_service_enable","?")+", port terbuka "+builtin.optJSONArray("open_ports")+"). Lihat dokumen 03 §Layanan UHF bawaan.");
        abortIfClosed("sesudah init()");
        // RE-05: port layanan bawaan diperiksa SESUDAH init() (broadcast TcpServiceDisable SDK sudah dikirim), sebelum perintah radio lain.
        List<Integer> still=PortProbe.open("127.0.0.1",config.builtinPorts,200);
        JSONObject b=Json.parse(builtin.toString());b.put("open_ports_after_init",new JSONArray(still)).put("action",config.builtinAction);builtin=b;
        if(!still.isEmpty()&&config.builtinBlocksAfterInit())throw new Refused("Layanan UHF bawaan masih aktif setelah init() (port "+still+", builtin_service.action="+config.builtinAction+"); capture tidak dimulai. Lihat dokumen 03 §4.");
        if(config.indicatorsEnabled){output(config.greenOut,false);if(config.yellowOut>0)output(config.yellowOut,false);if(config.buzzerOut>0)output(config.buzzerOut,false);output(config.redOut,true);}
        List<AntennaState> ants=sdk.getANT();if(ants==null||ants.isEmpty())throw new Exception("Daftar antena tidak tersedia");
        List<AntennaState> original=new ArrayList<>();for(AntennaState a:ants)original.add(new AntennaState(a.getAntennaName(),a.isEnable()));   // mask asal (M2)
        Set<String> found=new HashSet<>();
        for(AntennaState a:ants){String id=String.valueOf(a.getAntennaName().getValue());boolean enabled=config.antennas.contains(id);a.setEnable(enabled);if(enabled)found.add(id);}
        if(!found.containsAll(config.antennas)||!sdk.setANT(ants))throw new Exception("Konfigurasi antena gagal");
        List<AntennaState> verified=sdk.getANT();if(verified==null)throw new Exception("Readback antena gagal");
        for(AntennaState a:verified){if(a.isEnable()!=config.antennas.contains(String.valueOf(a.getAntennaName().getValue())))throw new Exception("Readback antena tidak cocok");}
        // RE-03: getANT() selalu 16 port → hanya getAntennaConnectState() yang menunjukkan port profil tanpa antena.
        // Laporan dirakit lokal lalu diterbitkan utuh (telemetry membacanya dari thread jaringan).
        JSONArray report=new JSONArray();
        JSONObject connect=connectStep(config);report.put(connect);
        if(connect.getBoolean("blocks")){
            JSONObject restored=restoreMask(original);connect.put("mask_restore",restored);setupReport=report;
            throw new RadioSetup.Failure(connect.getString("note")+(restored.optBoolean("ok")?" Mask antena asal dikembalikan.":" Mask antena asal GAGAL dikembalikan — periksa status antena (uji meja) sebelum aplikasi lain memancar."),report);
        }
        report.put(Json.obj("item","power_cap","wanted",config.maxConductedDbm,"ok",true,"note","radio.max_conducted_dbm ("+(config.maxConductedFromProfile?"profil":"bawaan")+"); daya port di atasnya ditolak saat profil dibaca (RL-02)"));
        try{for(Object step:iterate(RadioSetup.apply(this,config.radio,config.antennas)))report.put(step);}
        catch(RadioSetup.Failure f){for(Object step:iterate(f.report))report.put(step);setupReport=report;throw new RadioSetup.Failure(f.getMessage(),report);}
        setupReport=report;
        // AUD-MW-24: callback SDK hanya menyalin. Tanpa lock global, tanpa SQLite, tanpa parse.
        sdk.setInventoryCallback(t->{if(t!=null)queue.offer(new RawRead(t.getEPC(),t.getTid(),t.getAnt(),t.getRssi(),SystemClock.elapsedRealtimeNanos(),System.currentTimeMillis()));});
        abortIfClosed("sebelum startInventoryTag");
        if(!sdk.startInventoryTag())throw new Exception("SDK inventory gagal");
    }
    private static List<Object> iterate(JSONArray a){List<Object> l=new ArrayList<>();for(int i=0;i<a.length();i++)l.add(a.opt(i));return l;}
    private static Map<Integer,Boolean> mask(List<AntennaState> l){Map<Integer,Boolean> m=new TreeMap<>();if(l!=null)for(AntennaState a:l)if(a!=null&&a.getAntennaName()!=null)m.put(a.getAntennaName().getValue(),a.isEnable());return m;}
    private static JSONArray enabled(Map<Integer,Boolean> m){JSONArray a=new JSONArray();for(Map.Entry<Integer,Boolean> e:m.entrySet())if(Boolean.TRUE.equals(e.getValue()))a.put(e.getKey());return a;}
    /**
     * Review T2 M2: start ditolak RE-03 → mask antena SEBELUM setANT agent ditulis ulang + baca-balik. setANT SDK mengirim
     * bait awal 1 (kemungkinan "simpan ke flash", S3 UNVERIFIED), jadi {@code free()} (mematikan modul) tidak membatalkan
     * mask tersimpan; tanpa pemulihan, aplikasi demo vendor/layanan bawaan mewarisi port profil yang terbukti tanpa antena.
     * Dikembalikan ke keadaan asal (bukan "profil ∩ tersambung"): agent yang menolak meninggalkan modul seperti ditemukan,
     * sama dengan uji meja; irisan bisa kosong dan arti mask tanpa port aktif di firmware tidak diketahui.
     */
    private JSONObject restoreMask(List<AntennaState> original){
        Map<Integer,Boolean> want=mask(original);
        try{boolean set=sdk.setANT(original);Map<Integer,Boolean> rb=mask(sdk.getANT());
            return Json.obj("enabled_to",enabled(want),"set_ok",set,"enabled_readback",enabled(rb),"ok",set&&rb.equals(want));}
        catch(RuntimeException e){return Json.obj("enabled_to",enabled(want),"ok",false,"error",e.getClass().getSimpleName()+": "+e.getMessage());}
    }
    /** RE-03: status sambungan port SDK (kunci = nomor port) → langkah laporan; galat/null = tidak terbaca (block → gagal). */
    private JSONObject connectStep(Config config){
        Map<Integer,Boolean> state=null;String error=null;
        try{List<AntennaConnectState> l=sdk.getAntennaConnectState();
            if(l==null)error="getAntennaConnectState() null";
            else{state=new TreeMap<>();for(AntennaConnectState c:l)if(c!=null&&c.getAntennaName()!=null)state.put(c.getAntennaName().getValue(),c.isConnected());}
        }catch(RuntimeException e){error=e.getClass().getSimpleName()+": "+e.getMessage();}
        return AntennaGuard.step(state,error,config.antennas,config.antennaConnectCheck);
    }
    /**
     * RE-04: null = modul masih dipegang agent dan inventory berjalan. Selain itu alasan: {@code isPowerOn()} false =
     * PowerOffReceiver SDK di proses ini sudah memanggil {@code free()} karena aplikasi/layanan lain memanggil
     * {@code init()} (field per instance, javap {@code H.isPowerOn}); {@code isInventorying()} false = inventory berhenti
     * tanpa stop dari agent. Kedua field dibaca di bawah monitor SDK (metode SDK {@code synchronized} pada instance, termasuk
     * {@code free()} dari PowerOffReceiver di thread utama) agar tulisannya pasti terlihat (review T2 M4).
     */
    synchronized String lostReason(){
        RFIDWithUHFA4 s=sdk;
        if(simulation||s==null)return null;
        synchronized(s){
            if(!s.isPowerOn())return "isPowerOn=false";
            if(!s.isInventorying())return "isInventorying=false";
        }
        return null;
    }

    /** Level GPI1..GPI4. Waktu panggilan dicatat (uji latensi polling, uji meja butir 8). */
    synchronized Map<String,Integer> inputs(){
        Map<String,Integer> m=new HashMap<>();
        if(simulation){m.putAll(simLevels);return m;}
        if(sdk==null)return m;
        long t0=System.nanoTime();List<GPIStateEntity> values;
        try{values=sdk.inputStatus();}finally{long dt=System.nanoTime()-t0;gpiCalls++;gpiNanos+=dt;gpiMaxNanos=Math.max(gpiMaxNanos,dt);}
        if(values==null){gpiFailures++;throw new IllegalStateException("GPI tidak tersedia");}
        for(GPIStateEntity e:values)m.put(e.getGpiName(),e.getGpiState());return m;
    }
    synchronized JSONObject gpiStats(){return Json.obj("calls",gpiCalls,"avg_us",gpiCalls==0?0:gpiNanos/gpiCalls/1000,"max_us",gpiMaxNanos/1000,"failures",gpiFailures);}
    synchronized void output(int n,boolean on){if(simulation||n<1)return;if(sdk==null)throw new IllegalStateException("Radio belum siap");boolean ok;
        switch(n){case 1:ok=on?sdk.output1On():sdk.output1Off();break;case 2:ok=on?sdk.output2On():sdk.output2Off();break;case 3:ok=on?sdk.output3On():sdk.output3Off();break;case 4:ok=on?sdk.output4On():sdk.output4Off();break;default:throw new IllegalArgumentException("Output 1..4");}if(!ok)throw new IllegalStateException("GPO gagal");}
    /**
     * RL-01: {@code stopInventory()} SDK selalu true (juga saat firmware gagal / modul mati) → hasilnya bukan konfirmasi.
     * Berhenti yang nyata = {@code free()}: UHFCloseAndDisconnect + modul dimatikan (RF padam). Bila modul sudah di-free
     * pihak lain ({@code isPowerOn()} false), {@code free()} SDK kembali tanpa perintah UART/RF — hanya LED/buzzer SDK
     * dipadamkan ({@code B.freeSuccessNotify} jalan lebih dulu).
     */
    synchronized void stop(){if(sdk!=null){try{sdk.stopInventory();}finally{sdk.free();sdk=null;}}}

    // ------------------------------------------------------------ RadioSetup.Port (SDK)
    private static AntennaEnum ant(String id){return AntennaEnum.getValue(Integer.parseInt(id));}
    public int getRegion(){return sdk.getFrequencyMode();}
    public boolean setRegion(int code){return sdk.setFrequencyMode(code);}
    public int getPower(String antenna){return sdk.getAntennaPower(ant(antenna));}
    public boolean setPower(String antenna,int dbm){return sdk.setAntennaPower(ant(antenna),dbm);}
    static Map<String,Integer> gen2Map(Gen2Entity g){
        Map<String,Integer> m=new LinkedHashMap<>();if(g==null)return null;
        m.put("query_session",g.getQuerySession());m.put("query_target",g.getQueryTarget());m.put("q",g.getQ());m.put("start_q",g.getStartQ());m.put("min_q",g.getMinQ());m.put("max_q",g.getMaxQ());
        m.put("query_sel",g.getQuerySel());m.put("query_dr",g.getQueryDR());m.put("query_m",g.getQueryM());m.put("query_trext",g.getQueryTRext());m.put("link_frequency",g.getLinkFrequency());
        m.put("select_target",g.getSelectTarget());m.put("select_action",g.getSelectAction());m.put("select_truncate",g.getSelectTruncate());
        return m;
    }
    public Map<String,Integer> getGen2(){return gen2Map(sdk.getGen2());}
    public boolean setGen2(Map<String,Integer> v){
        Gen2Entity g=sdk.getGen2();if(g==null)return false;
        g.setQuerySession(v.get("query_session"));g.setQueryTarget(v.get("query_target"));g.setQ(v.get("q"));g.setStartQ(v.get("start_q"));g.setMinQ(v.get("min_q"));g.setMaxQ(v.get("max_q"));
        g.setQuerySel(v.get("query_sel"));g.setQueryDR(v.get("query_dr"));g.setQueryM(v.get("query_m"));g.setQueryTRext(v.get("query_trext"));g.setLinkFrequency(v.get("link_frequency"));
        g.setSelectTarget(v.get("select_target"));g.setSelectAction(v.get("select_action"));g.setSelectTruncate(v.get("select_truncate"));
        return sdk.setGen2(g);
    }
    public int getTagFocus(){return sdk.getTagFocus();}
    public boolean setTagFocus(boolean on){return sdk.setTagFocus(on);}
    public int getFastId(){return sdk.getFastId();}
    public boolean setFastId(boolean on){return sdk.setFastID(on);}
    public int getRfLink(){return sdk.getRFLink();}
    public boolean setRfLink(int value){return sdk.setRFLink(value);}
    public boolean setFilter(int bank,int ptr,int len,String data){return sdk.setFilter(bank,ptr,len,data);}

    /** Radio tiruan untuk mode simulasi (tidak memakai modul). */
    static final class SimRadio implements RadioSetup.Port {
        int region=2,tagFocus=1,fastId=0,rfLink=0;final Map<String,Integer> power=new HashMap<>();final Map<String,Integer> gen2=new LinkedHashMap<>();
        SimRadio(){for(int i=1;i<=16;i++)power.put(String.valueOf(i),30);for(String k:RadioSetup.GEN2_KEYS)gen2.put(k,k.equals("query_session")?1:0);}
        public int getRegion(){return region;}public boolean setRegion(int c){region=c;return true;}
        public int getPower(String a){return power.get(a);}public boolean setPower(String a,int d){power.put(a,d);return true;}
        public Map<String,Integer> getGen2(){return new LinkedHashMap<>(gen2);}public boolean setGen2(Map<String,Integer> all){gen2.putAll(all);return true;}
        public int getTagFocus(){return tagFocus;}public boolean setTagFocus(boolean on){tagFocus=on?1:0;return true;}
        public int getFastId(){return fastId;}public boolean setFastId(boolean on){fastId=on?1:0;return true;}
        public int getRfLink(){return rfLink;}public boolean setRfLink(int v){rfLink=v;return true;}
        public boolean setFilter(int b,int p,int l,String d){return true;}
    }
}
