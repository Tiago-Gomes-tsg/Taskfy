package app.taskfy.celular;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.PowerManager;
import android.os.SystemClock;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import com.getcapacitor.JSObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * A ligação com os computadores enquanto a página está fechada. A página manda as escolhas da pessoa, e elas ficam
 * guardadas só neste aplicativo. Nada liga antes disso.
 */
final class Ligacao implements Linha.Casa {

    /** Quem lê os avisos do celular. Existe só na versão do aplicativo que pede esse acesso. */
    interface Avisos {
        void responder(String key, String text) throws IOException;

        void dispensar(String key);

        /** Lê de novo o que está na tela, com a escolha atual dos aplicativos. */
        void reler();
    }

    private static final String LEITOR = "app.taskfy.celular.AvisosService";
    private static final int ESPERA_S = 50;
    private static final long CADA_MS = 10 * 60_000;
    private static Ligacao atual;

    private final Context context;
    private final ScheduledExecutorService trabalho = Executors.newScheduledThreadPool(2);
    private final Map<String, JSONObject> avisos = new LinkedHashMap<>();
    private final Map<String, Vida> vidas = new LinkedHashMap<>();
    private volatile Avisos leitor;
    private volatile JSONObject escolhas = new JSONObject();
    private volatile Set<String> apps = new HashSet<>();
    private ScheduledFuture<?> contar;

    private Ligacao(Context context) {
        this.context = context;
        Toque.devolver(context);
        ler(guardado(context).getString("escolhas", "{}"));
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        manager.registerDefaultNetworkCallback(
            new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    for (Vida vida : todas()) vida.redeNova();
                }
            }
        );
    }

    static synchronized Ligacao de(Context context) {
        if (atual == null) atual = new Ligacao(context.getApplicationContext());
        return atual;
    }

    static SharedPreferences guardado(Context context) {
        return context.getSharedPreferences("ligacao", Context.MODE_PRIVATE);
    }

    // As escolhas

    private void ler(String text) {
        try {
            JSONObject given = new JSONObject(text);
            Set<String> chosen = new HashSet<>();
            JSONArray list = given.optJSONArray("apps");
            for (int i = 0; list != null && i < list.length(); i++) chosen.add(list.getString(i));
            escolhas = given;
            apps = chosen;
        } catch (JSONException error) {
            escolhas = new JSONObject();
            apps = new HashSet<>();
        }
    }

    boolean escolheu(String name) {
        return escolhas.optBoolean(name);
    }

    boolean querApp(String name) {
        return apps.contains(name);
    }

    void escolher(JSONObject given) {
        String text = given.toString();
        if (!text.equals(escolhas.toString())) {
            guardado(context).edit().putString("escolhas", text).apply();
            ler(text);
            synchronized (avisos) {
                avisos.values().removeIf((notice) -> !apps.contains(notice.optString("app")));
            }
            for (Vida vida : todas()) vida.parar();
            synchronized (this) {
                vidas.clear();
            }
            Avisos reader = leitor;
            if (reader != null) trabalho.execute(reader::reler);
        }
        iniciar();
    }

    /** Se esta versão do aplicativo sabe ler os avisos. */
    static boolean sabeLer(Context context) {
        try {
            context.getPackageManager().getServiceInfo(new ComponentName(context, LEITOR), 0);
            return true;
        } catch (PackageManager.NameNotFoundException error) {
            return false;
        }
    }

    static boolean podeLer(Context context) {
        return sabeLer(context) && NotificationManagerCompat.getEnabledListenerPackages(context).contains(context.getPackageName());
    }

    private boolean precisa() {
        JSONArray peers = escolhas.optJSONArray("peers");
        boolean wanted = escolheu("clip") || escolheu("ring") || (escolheu("notices") && podeLer(context));
        return wanted && peers != null && peers.length() > 0;
    }

    /** Liga o que falta. Pode ser chamado a qualquer hora, e não faz nada se já estiver tudo ligado. */
    synchronized void iniciar() {
        boolean wanted = precisa();
        mostrarNoSistema(CopiarActivity.class, wanted && escolheu("clip"));
        mostrarNoSistema(CopiarTile.class, wanted && escolheu("clip"));
        if (!wanted) {
            for (Vida vida : vidas.values()) vida.parar();
            vidas.clear();
            Toque.calar(context);
            context.stopService(new Intent(context, LigacaoService.class));
            context.getSystemService(AlarmManager.class).cancel(despertador());
            return;
        }
        try {
            ContextCompat.startForegroundService(context, new Intent(context, LigacaoService.class));
        } catch (IllegalStateException | SecurityException ignored) {
            // Longe da tela o Android pode recusar. A ligação segue enquanto ele deixar o aplicativo aberto.
        }
        JSONArray peers = escolhas.optJSONArray("peers");
        for (int i = 0; i < peers.length(); i++) {
            JSONObject peer = peers.optJSONObject(i);
            if (peer == null || vidas.containsKey(peer.optString("id"))) continue;
            try {
                Vida vida = new Vida(new Linha(peer, escolhas.getString("device"), this));
                vidas.put(peer.getString("id"), vida);
                vida.start();
            } catch (JSONException ignored) {
                // Falta um dado deste computador. Ele entra quando a página mandar de novo.
            }
        }
        despertar();
    }

    private void mostrarNoSistema(Class<?> part, boolean show) {
        context
            .getPackageManager()
            .setComponentEnabledSetting(
                new ComponentName(context, part),
                show ? PackageManager.COMPONENT_ENABLED_STATE_ENABLED : PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                PackageManager.DONT_KILL_APP
            );
    }

    private PendingIntent despertador() {
        Intent intent = new Intent(context, LigarReceiver.class).setAction(LigarReceiver.CONFERIR);
        return PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    /** Com o celular parado, o relógio dos programas também para. O alarme do sistema é o que confere a ligação. */
    private void despertar() {
        context
            .getSystemService(AlarmManager.class)
            .setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + CADA_MS, despertador());
    }

    void conferir() {
        iniciar();
        for (Vida vida : todas()) vida.conferir();
    }

    private synchronized List<Vida> todas() {
        return new ArrayList<>(vidas.values());
    }

    // A conversa com cada computador

    private final class Vida extends Thread {

        final Linha linha;
        private boolean acabou;
        private boolean agora;
        private volatile boolean ligada;
        private volatile String problema = "";
        private volatile long ultima = SystemClock.elapsedRealtime();

        Vida(Linha linha) {
            super("ligacao-" + linha.id.substring(0, 6));
            this.linha = linha;
            setDaemon(true);
        }

        @Override
        public void run() {
            int falhas = 0;
            while (!acabou()) {
                try {
                    linha.falar(ligada ? ESPERA_S : 0);
                    ultima = SystemClock.elapsedRealtime();
                    falhas = 0;
                    mudar(true, "");
                } catch (Linha.Recusa error) {
                    // Foi desconectado, ou o Taskfy de lá é antigo. Insistir não adianta.
                    mudar(false, error.codigo == 404 ? "O Taskfy deste computador é antigo. Atualize para a versão 2.26.0." : error.getMessage());
                    dormir(error.codigo == 401 ? 6 * 3600_000L : 30 * 60_000L);
                } catch (IOException | RuntimeException error) {
                    mudar(false, "");
                    if (falhas++ == 0) continue;
                    if (falhas % 3 == 2 && achar()) continue;
                    dormir(Math.min(120_000L, 3000L << Math.min(falhas, 6)));
                }
            }
        }

        private void mudar(boolean on, String why) {
            boolean changed = ligada != on;
            ligada = on;
            problema = why;
            if (changed) LigacaoService.mostrar();
        }

        private boolean achar() {
            try {
                for (JSObject device : Descoberta.procurar(context)) {
                    if (!linha.id.equals(device.getString("id"))) continue;
                    linha.mudou(device.getString("address"), device.getInteger("port"));
                    return true;
                }
            } catch (IOException ignored) {
                // Sem rede agora.
            }
            return false;
        }

        private synchronized boolean acabou() {
            return acabou;
        }

        private synchronized void dormir(long time) {
            try {
                if (!agora && !acabou) wait(time);
            } catch (InterruptedException error) {
                acabou = true;
            }
            agora = false;
        }

        synchronized void acordar() {
            agora = true;
            notifyAll();
        }

        void parar() {
            synchronized (this) {
                acabou = true;
                notifyAll();
            }
            // Fechar uma conexão fala com a rede, e quem pede pode ser a tela.
            trabalho.execute(linha::cortar);
        }

        void redeNova() {
            trabalho.execute(linha::cortar);
            acordar();
        }

        void conferir() {
            if (SystemClock.elapsedRealtime() - ultima > 2 * ESPERA_S * 1000L) redeNova();
        }
    }

    boolean ligada() {
        for (Vida vida : todas()) if (vida.ligada) return true;
        return false;
    }

    JSONArray estado() throws JSONException {
        JSONArray list = new JSONArray();
        for (Vida vida : todas()) list.put(new JSONObject().put("id", vida.linha.id).put("on", vida.ligada).put("problem", vida.problema));
        return list;
    }

    // Os avisos

    void leitor(Avisos given) {
        leitor = given;
        if (given == null) synchronized (avisos) {
            avisos.clear();
        }
        iniciar();
    }

    /** Todos de uma vez, quando o leitor começa ou a escolha dos aplicativos muda. */
    void trocar(Map<String, JSONObject> all) {
        synchronized (avisos) {
            avisos.clear();
            avisos.putAll(all);
        }
        avisar();
    }

    void chegou(String key, JSONObject notice) {
        synchronized (avisos) {
            avisos.remove(key);
            if (notice != null) avisos.put(key, notice);
        }
        avisar();
    }

    /** Junta o que chega quase ao mesmo tempo em um recado só. */
    private synchronized void avisar() {
        if (contar != null && !contar.isDone()) return;
        contar = trabalho.schedule(() -> {
            for (Vida vida : todas()) {
                if (!vida.ligada) continue;
                acordado(() -> {
                    try {
                        vida.linha.falar(0);
                    } catch (IOException ignored) {
                        // A conversa de sempre conta de novo.
                    }
                });
            }
        }, 400, TimeUnit.MILLISECONDS);
    }

    private void acordado(Runnable work) {
        PowerManager.WakeLock lock = context.getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "taskfy:ligacao");
        lock.acquire(20_000);
        try {
            work.run();
        } finally {
            if (lock.isHeld()) lock.release();
        }
    }

    @Override
    public JSONObject permite() throws JSONException {
        return new JSONObject()
            .put("notices", escolheu("notices") && leitor != null)
            .put("clip", escolheu("clip"))
            .put("ring", escolheu("ring"));
    }

    @Override
    public Map<String, JSONObject> avisos() {
        synchronized (avisos) {
            return new LinkedHashMap<>(avisos);
        }
    }

    // O que o computador pede

    @Override
    public String fazer(Linha linha, JSONObject order) throws Exception {
        String[] wrong = { null };
        Exception[] failed = { null };
        acordado(() -> {
            try {
                wrong[0] = cumprir(linha, order);
            } catch (Exception error) {
                failed[0] = error;
            }
        });
        if (failed[0] != null) throw failed[0];
        return wrong[0];
    }

    private String cumprir(Linha linha, JSONObject order) throws Exception {
        Avisos reader = escolheu("notices") ? leitor : null;
        switch (order.getString("kind")) {
            case "ring" -> {
                if (!escolheu("ring")) return "Achar meu celular está desligado no celular.";
                try {
                    Toque.tocar(context, LigacaoService::mostrar);
                } finally {
                    LigacaoService.mostrar();
                }
            }
            case "quiet" -> calar();
            case "reply" -> {
                if (reader == null) return "Os avisos estão desligados no celular.";
                reader.responder(order.getString("key"), order.getString("text"));
            }
            case "dismiss" -> {
                if (reader != null) reader.dispensar(order.getString("key"));
            }
            case "clip" -> {
                if (escolheu("clip")) copiar(linha, order);
            }
            default -> {
                return "O Taskfy do celular é antigo e não conhece este pedido.";
            }
        }
        return null;
    }

    void calar() {
        Toque.calar(context);
        LigacaoService.mostrar();
    }

    private void copiar(Linha linha, JSONObject order) throws Exception {
        ClipboardManager clipboard = context.getSystemService(ClipboardManager.class);
        if (order.has("text")) {
            String text = order.getString("text");
            clipboard.setPrimaryClip(ClipData.newPlainText("Taskfy", text));
            if (text.strip().matches("https?://\\S+")) LigacaoService.chegouLink(context, Uri.parse(text.strip()), linha.nome);
            return;
        }
        byte[] data = linha.imagem(order.getString("image"));
        boolean jpeg = order.optString("type").equals("image/jpeg");
        File folder = new File(context.getCacheDir(), "copiado");
        folder.mkdirs();
        // As últimas ficam, porque a pessoa ainda pode colar a anterior.
        File[] old = folder.listFiles();
        if (old != null) for (File file : old) if (System.currentTimeMillis() - file.lastModified() > 24 * 3600_000L) file.delete();
        File file = new File(folder, "Do computador " + System.currentTimeMillis() + (jpeg ? ".jpg" : ".png"));
        try (FileOutputStream output = new FileOutputStream(file)) {
            output.write(data);
        }
        Uri uri = FileProvider.getUriForFile(context, context.getPackageName() + ".fileprovider", file);
        clipboard.setPrimaryClip(ClipData.newUri(context.getContentResolver(), "Taskfy", uri));
        LigacaoService.chegouFoto(context, uri, file, linha.nome);
    }

    // O que o celular manda

    interface Envio {
        void para(Linha linha) throws IOException;
    }

    /** Manda a todos os computadores ligados. Devolve o nome de quem recebeu, ou conta por que não deu. */
    String mandar(Envio envio) throws IOException {
        List<String> names = new ArrayList<>();
        IOException last = new IOException("Nenhum computador está ao alcance agora.");
        for (Vida vida : todas()) {
            if (!vida.ligada) continue;
            try {
                envio.para(vida.linha);
                names.add(vida.linha.nome);
            } catch (IOException error) {
                last = error;
            }
        }
        if (names.isEmpty()) throw last;
        return String.join(" e ", names);
    }
}
