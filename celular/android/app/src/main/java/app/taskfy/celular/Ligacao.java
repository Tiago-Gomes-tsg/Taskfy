package app.taskfy.celular;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.PowerManager;
import android.os.SystemClock;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import com.getcapacitor.JSObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.time.DateTimeException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * A ligação com os computadores enquanto a página está fechada. A página manda as escolhas da pessoa, e elas ficam
 * guardadas só neste aplicativo. Nada liga antes disso.
 */
final class Ligacao implements Linha.Casa {

    private static final int ESPERA_S = 50;
    private static final long CADA_MS = 10 * 60_000;
    private static Ligacao atual;

    private final Context context;
    private final ExecutorService trabalho = Executors.newFixedThreadPool(2);
    private final Map<String, Vida> vidas = new LinkedHashMap<>();
    private volatile JSONObject escolhas = new JSONObject();
    private volatile boolean medida; // A rede de agora gasta o pacote de dados.

    private Ligacao(Context context) {
        this.context = context;
        Toque.devolver(context);
        ler(guardado(context).getString("escolhas", "{}"));
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        medida = manager.isActiveNetworkMetered();
        manager.registerDefaultNetworkCallback(
            new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    for (Vida vida : todas()) vida.redeNova();
                }

                @Override
                public void onCapabilitiesChanged(Network network, NetworkCapabilities able) {
                    boolean now = !able.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
                    if (now == medida) return;
                    medida = now;
                    for (Vida vida : todas()) vida.redeNova();
                }
            }
        );
        // Quem pega o celular encontra a ligação pronta, mesmo que ela tenha caído com a tela apagada.
        ContextCompat.registerReceiver(context, new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                for (Vida vida : todas()) vida.conferir();
            }
        }, new IntentFilter(Intent.ACTION_SCREEN_ON), ContextCompat.RECEIVER_NOT_EXPORTED);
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
            escolhas = new JSONObject(text);
        } catch (JSONException error) {
            escolhas = new JSONObject();
        }
    }

    boolean escolheu(String name) {
        return escolhas.optBoolean(name);
    }

    synchronized void escolher(JSONObject given) {
        String text = given.toString();
        if (!text.equals(escolhas.toString())) {
            guardado(context).edit().putString("escolhas", text).apply();
            ler(text);
            for (Vida vida : todas()) vida.parar();
            vidas.clear();
        }
        iniciar();
    }

    /** Fora do Wi-Fi a ligação não gasta o pacote de dados, a não ser que a pessoa libere. */
    boolean poupando() {
        return medida && !escolheu("data");
    }

    private boolean precisa() {
        JSONArray peers = escolhas.optJSONArray("peers");
        return (escolheu("keep") || escolheu("clip") || escolheu("ring")) && peers != null && peers.length() > 0;
    }

    /** Liga o que falta. Pode ser chamado a qualquer hora, e não faz nada se já estiver tudo ligado. */
    synchronized void iniciar() {
        boolean wanted = precisa();
        mostrarNoSistema(CompartilharActivity.class, wanted && escolheu("clip"));
        // As versões de antes desligavam esta, e o Android guarda isso.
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
                if (poupando()) {
                    mudar(false, "Esperando o Wi-Fi, para não gastar os seus dados.");
                    falhas = 0;
                    // A rede nova acorda antes disso.
                    dormir(CADA_MS);
                    continue;
                }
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
                    // Computador desligado: depois de meia hora, tenta menos, para poupar a bateria. Ligar a tela tenta na hora.
                    dormir(falhas > 20 ? CADA_MS : Math.min(120_000L, 3000L << Math.min(falhas, 6)));
                }
            }
        }

        private void mudar(boolean on, String why) {
            boolean changed = ligada != on || !problema.equals(why);
            ligada = on;
            problema = why;
            if (changed) LigacaoService.mostrar();
        }

        private boolean achar() {
            try {
                for (JSObject device : Descoberta.procurar(context)) {
                    if (!linha.id.equals(device.getString("id"))) continue;
                    if (linha.achou(device.getString("address"), device.getInteger("port"))) return true;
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
            trabalho.execute(linha::encerrar);
        }

        void redeNova() {
            trabalho.execute(linha::cortar);
            acordar();
        }

        void conferir() {
            if (!ligada) acordar();
            else if (SystemClock.elapsedRealtime() - ultima > 2 * ESPERA_S * 1000L) redeNova();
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
            .put("clip", escolheu("clip"))
            .put("ring", escolheu("ring"));
    }

    @Override
    public String prazos(Linha linha) {
        return Avisos.marca(context, linha.id);
    }

    @Override
    public void prazos(Linha linha, JSONObject lista) {
        acordado(() -> {
            try {
                Avisos.doComputador(context, linha.id, lista);
            } catch (JSONException ignored) {
                // Uma lista que não dá para ler não troca a que está valendo.
            }
        });
    }

    /** Um computador removido em outro deixa de ser atendido já, sem esperar a página abrir. */
    @Override
    public synchronized void sairam(Linha linha, JSONObject removidos) {
        JSONArray peers = escolhas.optJSONArray("peers");
        if (peers == null || !vidas.containsKey(linha.id)) return;
        JSONArray stay = new JSONArray();
        for (int i = 0; i < peers.length(); i++) {
            JSONObject peer = peers.optJSONObject(i);
            if (peer == null) continue;
            String id = peer.optString("id");
            if (id.equals(linha.id) || !saiu(peer.optString("pairedAt"), removidos.optString(id))) {
                stay.put(peer);
                continue;
            }
            Vida vida = vidas.remove(id);
            if (vida != null) vida.parar();
        }
        if (stay.length() == peers.length()) return;
        try {
            escolhas = new JSONObject(escolhas.toString()).put("peers", stay);
        } catch (JSONException error) {
            return;
        }
        guardado(context).edit().putString("escolhas", escolhas.toString()).apply();
        LigacaoService.mostrar();
    }

    private static boolean saiu(String entrou, String removido) {
        if (entrou.isEmpty() || removido.isEmpty()) return false;
        try {
            Instant moment = OffsetDateTime.parse(removido).toInstant();
            // Um momento que ainda não chegou não vale, como em src/conexao.js.
            return !moment.isAfter(Instant.now().plusSeconds(24 * 3600)) && !OffsetDateTime.parse(entrou).toInstant().isAfter(moment);
        } catch (DateTimeException error) {
            return false;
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
            // Mandar é um toque da pessoa, então vale tentar mesmo fora do Wi-Fi.
            if (!vida.ligada && !poupando()) continue;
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
