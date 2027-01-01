package app.taskfy.celular;

import android.Manifest;
import android.app.Activity;
import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.PowerManager;
import android.os.StatFs;
import android.os.SystemClock;
import android.util.Base64;
import android.webkit.MimeTypeMap;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.view.WindowManager;
import androidx.activity.result.ActivityResult;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.BridgeWebViewClient;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONException;
import org.json.JSONObject;

/** O que a página não faz sozinha. Os métodos são os de celular/src/ponte.js. */
@CapacitorPlugin(
    name = "TaskfyLink",
    permissions = {
        @Permission(alias = "avisos", strings = { Manifest.permission.POST_NOTIFICATIONS }),
        @Permission(alias = "microfone", strings = { Manifest.permission.RECORD_AUDIO }),
    }
)
public class TaskfyLink extends Plugin {

    private static final String RAIZ = "/_taskfy/";

    private final ExecutorService trabalho = Executors.newCachedThreadPool();
    private final Map<String, JSObject> abertos = new ConcurrentHashMap<>();
    private final Set<String> passando = ConcurrentHashMap.newKeySet();

    private volatile Volta entrada;

    private interface Tarefa {
        JSObject fazer() throws Exception;
    }

    private void emSegundoPlano(PluginCall call, Tarefa tarefa) {
        trabalho.execute(() -> {
            try {
                call.resolve(tarefa.fazer());
            } catch (IOException error) {
                call.reject(error.getMessage() == null ? Conexao.SEM_RESPOSTA : error.getMessage());
            } catch (Exception error) {
                call.reject("Não consegui terminar. Tente de novo.", error);
            }
        });
    }

    @Override
    public void load() {
        bridge.setWebViewClient(
            new BridgeWebViewClient(bridge) {
                @Override
                public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                    Uri url = request.getUrl();
                    String path = url.getPath();
                    if (path != null && path.startsWith(RAIZ) && url.toString().startsWith(bridge.getLocalUrl() + RAIZ)) {
                        return entregar(path.substring(RAIZ.length()), request);
                    }
                    return super.shouldInterceptRequest(view, request);
                }
            }
        );
        bridge.getWebView().setWebChromeClient(new TelaCheia(bridge));
        trabalho.execute(() -> Ligacao.de(getContext()).iniciar());
        trabalho.execute(() -> {
            // Sobras de quando o aplicativo fechou no meio de uma gravação. Os downloads parados continuam.
            File[] left = pasta().listFiles((folder, name) -> name.matches("(site|novo-).*\\.part"));
            if (left != null) for (File file : left) file.delete();
        });
        EscutaService.conferir(getContext());
        trabalho.execute(() -> Avisos.conferir(getContext()));
        handleOnNewIntent(getActivity().getIntent());
        MusicaService.aviso = (action, seconds) -> {
            JSObject data = new JSObject();
            data.put("action", action);
            data.put("seconds", seconds);
            notifyListeners("media", data);
        };
        TelaService.aviso = (on, name, reason) ->
            notifyListeners("screen", new JSObject().put("on", on).put("name", name).put("reason", reason));
    }

    @Override
    protected void handleOnDestroy() {
        if (voz != null) voz.fechar();
        cancelarEntrada();
        MusicaService.aviso = null;
        TelaService.aviso = null;
        getContext().stopService(new Intent(getContext(), MusicaService.class));
        trabalho.shutdownNow();
    }

    // Pedidos

    private static HttpsURLConnection abrir(JSObject options, String range) throws IOException {
        String body = options.getString("body");
        byte[] bytes = body == null ? null : body.getBytes(StandardCharsets.UTF_8);
        return abrir(options, options.getString("method", "GET"), options.getString("path", "/"), range, bytes);
    }

    private static HttpsURLConnection abrir(JSObject options, String method, String path, String range, byte[] body) throws IOException {
        Map<String, String> headers = new HashMap<>();
        JSObject given;
        try {
            given = options.getJSObject("headers", new JSObject());
        } catch (JSONException error) {
            throw new IOException("Pedido com cabeçalhos inválidos.", error);
        }
        for (Iterator<String> names = given.keys(); names.hasNext(); ) {
            String name = names.next();
            headers.put(name, given.getString(name));
        }
        if (range != null) headers.put("Range", range);
        return Conexao.abrir(
            options.getString("address", ""),
            options.getInteger("port", 0),
            options.getString("fingerprint"),
            method,
            path,
            headers,
            body
        );
    }

    @PluginMethod
    public void see(PluginCall call) {
        emSegundoPlano(call, () ->
            new JSObject().put("fingerprint", Conexao.ver(call.getString("address", ""), call.getInt("port", 0)))
        );
    }

    @PluginMethod
    public void request(PluginCall call) {
        emSegundoPlano(call, () -> {
            HttpsURLConnection connection = abrir(call.getData(), null);
            try (InputStream input = Conexao.corpo(connection)) {
                return new JSObject()
                    .put("status", connection.getResponseCode())
                    .put("body", new String(tudo(input), StandardCharsets.UTF_8));
            } catch (IOException error) {
                connection.disconnect();
                throw error;
            }
        });
    }

    /** O cofre das contas. Veja Cofre.java. */
    @PluginMethod
    public void seal(PluginCall call) {
        emSegundoPlano(call, () -> new JSObject().put("text", Cofre.fechar(call.getString("text", ""))));
    }

    @PluginMethod
    public void unseal(PluginCall call) {
        emSegundoPlano(call, () -> new JSObject().put("text", Cofre.abrir(call.getString("text", ""))));
    }

    /** Pergunta quem está na rede. A resposta só traz nome, número e porta. */
    @PluginMethod
    public void find(PluginCall call) {
        emSegundoPlano(call, () -> new JSObject().put("devices", new JSArray(Descoberta.procurar(getContext()))));
    }

    // Arquivos

    private File pasta() {
        File folder = new File(getContext().getFilesDir(), "baixados");
        folder.mkdirs();
        return folder;
    }

    private File arquivo(String sha256) throws IOException {
        if (sha256 == null || !sha256.matches("[0-9a-f]{64}")) throw new IOException("Arquivo inválido.");
        return new File(pasta(), sha256);
    }

    private JSONObject lista() {
        try (FileInputStream input = new FileInputStream(new File(pasta(), "lista.json"))) {
            return new JSONObject(new String(tudo(input), StandardCharsets.UTF_8));
        } catch (IOException | JSONException error) {
            return new JSONObject();
        }
    }

    private void gravarLista(JSONObject list) throws IOException {
        File next = new File(pasta(), "lista.json.part");
        try (FileOutputStream output = new FileOutputStream(next)) {
            output.write(list.toString().getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
        }
        if (!next.renameTo(new File(pasta(), "lista.json"))) throw new IOException("Não consegui guardar a lista de arquivos.");
    }

    @PluginMethod
    public void download(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            String sha256 = options.getString("sha256");
            File target = arquivo(sha256);
            long size = options.optLong("size");
            long missing = size - Baixar.parcial(target).length();
            if (missing > pasta().getUsableSpace() - 100_000_000L) throw new IOException("Não há espaço livre para este arquivo.");
            passar(sha256, () -> Baixar.salvar(ler(options), target, sha256, size, andamento(sha256, size)));
            anotar(sha256, target.length(), options);
            return new JSObject();
        });
    }

    /** Manda ao computador um arquivo que está neste celular. */
    @PluginMethod
    public void send(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            String sha256 = options.getString("sha256");
            File file = arquivo(sha256);
            String path = "/files/" + sha256 + "?size=" + file.length() + "&name=" + Uri.encode(options.getString("name", "")) + "&position=";
            passar(sha256, () -> Enviar.enviar(file, (position, piece) -> {
                HttpsURLConnection connection = abrir(options, "POST", path + position, null, piece);
                try (InputStream input = Conexao.corpo(connection)) {
                    String answer = new String(tudo(input), StandardCharsets.UTF_8);
                    if (connection.getResponseCode() >= 400) throw new IOException(recusa(answer));
                    return answer;
                } finally {
                    connection.disconnect();
                }
            }, andamento(sha256, file.length())));
            return new JSObject();
        });
    }

    private static String recusa(String answer) {
        try {
            return new JSONObject(answer).getString("error");
        } catch (JSONException error) {
            return "O computador recusou o arquivo.";
        }
    }

    private interface Passagem {
        void fazer() throws IOException;
    }

    /** Um arquivo passa uma vez só por vez, e a tela fica acesa para o Android não parar o aplicativo no meio. */
    private void passar(String id, Passagem passagem) throws IOException {
        if (!passando.add(id)) throw new IOException("Este arquivo já está sendo copiado.");
        acesa();
        try {
            passagem.fazer();
        } finally {
            passando.remove(id);
            acesa();
        }
    }

    private void acesa() {
        getActivity().runOnUiThread(() -> {
            if (passando.isEmpty()) getActivity().getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else getActivity().getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        });
    }

    private Baixar.Andamento andamento(String id, long total) {
        int[] told = { -1 };
        return (bytes) -> {
            int percent = total > 0 ? (int) ((bytes * 100) / total) : -1;
            if (percent == told[0]) return;
            told[0] = percent;
            notifyListeners("progress", new JSObject().put("id", id).put("percent", percent));
        };
    }

    /** Recebe da página, em pedaços, uma foto, um vídeo ou um arquivo escolhido pela pessoa. */
    @PluginMethod
    public void store(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            String id = options.getString("id", "");
            if (!id.matches("[0-9a-f]{32}")) throw new IOException("Arquivo inválido.");
            File partial = new File(pasta(), "novo-" + id + ".part");
            if (options.optBoolean("cancel")) {
                partial.delete();
                return new JSObject();
            }
            byte[] piece = Base64.decode(options.getString("base64", ""), Base64.DEFAULT);
            if (piece.length > pasta().getUsableSpace() - 100_000_000L) {
                partial.delete();
                throw new IOException("Não há espaço livre para este arquivo.");
            }
            try (FileOutputStream output = new FileOutputStream(partial, true)) {
                output.write(piece);
                if (options.optBoolean("last")) output.getFD().sync();
            }
            if (!options.optBoolean("last")) return new JSObject();
            String sha256 = Baixar.impressao(partial);
            File target = arquivo(sha256);
            if (target.isFile()) partial.delete();
            else if (!partial.renameTo(target)) throw new IOException("Não consegui guardar o arquivo.");
            anotar(sha256, target.length(), options);
            return new JSObject().put("sha256", sha256);
        });
    }

    /** Leva um arquivo daqui à galeria (`gallery`), a outro aplicativo (`share`) ou ao programa que o abre (`view`). */
    @PluginMethod
    public void deliver(PluginCall call) {
        emSegundoPlano(call, () -> {
            String sha256 = call.getString("sha256");
            File file = arquivo(sha256);
            String name;
            synchronized (this) {
                name = lista().getJSONObject(sha256).getString("name");
            }
            String where = call.getString("to", "");
            if (where.equals("gallery")) return new JSObject().put("done", Galeria.guardar(getContext(), file, name));
            Galeria.entregar(getActivity(), file, name, where.equals("share"));
            return new JSObject().put("done", true);
        });
    }

    private static final int MAIOR_RESPOSTA = 64_000_000;

    private static byte[] tudo(InputStream input) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[64 * 1024];
        for (int count; (count = input.read(buffer)) >= 0; ) {
            output.write(buffer, 0, count);
            if (output.size() > MAIOR_RESPOSTA) throw new IOException("A resposta é grande demais.");
        }
        return output.toByteArray();
    }

    @PluginMethod
    public void downloads(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSArray files = new JSArray();
            JSONObject list;
            synchronized (this) {
                list = lista();
            }
            for (Iterator<String> names = list.keys(); names.hasNext(); ) {
                String sha256 = names.next();
                if (arquivo(sha256).isFile()) files.put(list.getJSONObject(sha256));
            }
            return new JSObject().put("files", files);
        });
    }

    @PluginMethod
    public void remove(PluginCall call) {
        emSegundoPlano(call, () -> {
            String sha256 = call.getString("sha256");
            arquivo(sha256).delete();
            Baixar.parcial(arquivo(sha256)).delete();
            synchronized (this) {
                JSONObject list = lista();
                list.remove(sha256);
                gravarLista(list);
            }
            return new JSObject();
        });
    }

    @PluginMethod
    public void localUrl(PluginCall call) {
        call.resolve(new JSObject().put("url", RAIZ + "arquivo/" + call.getString("sha256")));
    }

    @PluginMethod
    public void streamUrl(PluginCall call) {
        String token = UUID.randomUUID().toString();
        abertos.put(token, call.getData());
        call.resolve(new JSObject().put("url", RAIZ + "usar/" + token));
    }

    // A tela do computador ao vivo

    private static final String AO_VIVO = "/controle/ao-vivo/";

    @PluginMethod
    public void directUrl(PluginCall call) {
        String token = UUID.randomUUID().toString();
        abertos.put(token, call.getData());
        call.resolve(new JSObject().put("url", RAIZ + "direto/" + token));
    }

    private static WebResourceResponse direto(JSObject options, String path) throws IOException {
        if (options == null || path == null || !path.startsWith(AO_VIVO)) throw new FileNotFoundException();
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-store");
        InputStream stream = new Direto(() -> abrir(options, "GET", path, null, null));
        return new WebResourceResponse("application/octet-stream", null, 200, "OK", headers, stream);
    }

    /** A tela não apaga enquanto a pessoa usa a do computador. */
    @PluginMethod
    public void awake(PluginCall call) {
        if (Boolean.TRUE.equals(call.getBoolean("on", false))) passando.add(AO_VIVO);
        else passando.remove(AO_VIVO);
        acesa();
        call.resolve();
    }

    /** Esconde as barras do Android para ler. Puxar da borda mostra as barras por um instante, sem mexer na página. */
    @PluginMethod
    public void fullscreen(PluginCall call) {
        boolean on = Boolean.TRUE.equals(call.getBoolean("on", false));
        getActivity().runOnUiThread(() -> {
            android.view.Window window = getActivity().getWindow();
            if (on && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P && Build.VERSION.SDK_INT < Build.VERSION_CODES.VANILLA_ICE_CREAM) {
                // Sem isto, a faixa da câmera fica preta e a página muda de tamanho a cada toque.
                WindowManager.LayoutParams look = window.getAttributes();
                look.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                window.setAttributes(look);
            }
            WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(window, window.getDecorView());
            bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            if (on) bars.hide(WindowInsetsCompat.Type.systemBars());
            else bars.show(WindowInsetsCompat.Type.systemBars());
            call.resolve();
        });
    }

    /** Dados móveis, ou um Wi-Fi que a pessoa marcou como limitado. Vale também por dentro de uma VPN, como o Tailscale. */
    @PluginMethod
    public void metered(PluginCall call) {
        call.resolve(new JSObject().put("on", getContext().getSystemService(android.net.ConnectivityManager.class).isActiveNetworkMetered()));
    }

    // A tela deste celular no computador

    /** Sem a permissão dos avisos não haveria o botão Parar à vista, então ela vem primeiro. */
    @PluginMethod
    public void showScreen(PluginCall call) {
        if (Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") != PermissionState.GRANTED) {
            requestPermissionForAlias("avisos", call, "depoisDoAvisoDaTela");
        } else perguntarTela(call);
    }

    @PermissionCallback
    private void depoisDoAvisoDaTela(PluginCall call) {
        if (getPermissionState("avisos") == PermissionState.GRANTED) perguntarTela(call);
        else call.reject("Permita as notificações do Taskfy, para o aviso com o botão Parar aparecer enquanto o computador vê este celular.");
    }

    private void perguntarTela(PluginCall call) {
        Intent question = getContext().getSystemService(MediaProjectionManager.class).createScreenCaptureIntent();
        startActivityForResult(call, question, "depoisDaTela");
    }

    @ActivityCallback
    private void depoisDaTela(PluginCall call, ActivityResult result) {
        if (call == null) return;
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) {
            call.resolve(new JSObject().put("on", false));
            return;
        }
        try {
            Intent start = TelaService.comecar(getContext(), result.getResultCode(), result.getData(), call.getData().toString());
            ContextCompat.startForegroundService(getContext(), start);
            call.resolve(new JSObject().put("on", true));
        } catch (IllegalStateException error) {
            call.reject("O Android não deixou mostrar a tela. Tente de novo.", error);
        }
    }

    @PluginMethod
    public void hideScreen(PluginCall call) {
        TelaService.parar(getContext());
        call.resolve();
    }

    @PluginMethod
    public void screenState(PluginCall call) {
        call.resolve(new JSObject().put("on", TelaService.mostrando).put("name", TelaService.vendo).put("fingerprint", TelaService.impressao));
    }

    // Sites e servidores que a pessoa adicionou

    private static HttpURLConnection abrirSite(JSObject options, String range) throws IOException {
        JSONObject login = options.optJSONObject("login");
        Internet.Acesso access = login == null
            ? null
            : new Internet.Acesso(login.optString("url"), login.optString("username"), login.optString("password"));
        return Internet.abrir(options.getString("url", ""), access, options.getString("authorization"), options.getString("body"), range, range == null && options.optBoolean("small"), options.optString("home", options.getString("url", "")));
    }

    @PluginMethod
    public void signIn(PluginCall call) {
        emSegundoPlano(call, () -> {
            cancelarEntrada();
            try (Volta volta = new Volta(call.getInt("port", 0))) {
                entrada = volta;
                Uri page = Uri.parse(call.getString("url", "").replace("{port}", String.valueOf(volta.porta())));
                if (!"https".equals(page.getScheme())) throw new IOException("Este endereço não é válido.");
                try {
                    getActivity().startActivity(new Intent(Intent.ACTION_VIEW, page));
                } catch (android.content.ActivityNotFoundException error) {
                    throw new IOException("Nenhum navegador abriu neste celular.", error);
                }
                return new JSObject().put("code", volta.esperar(call.getString("state", ""))).put("port", volta.porta());
            }
        });
    }

    @PluginMethod
    public void cancelSignIn(PluginCall call) {
        cancelarEntrada();
        call.resolve();
    }

    private void cancelarEntrada() {
        try {
            Volta antes = entrada;
            if (antes != null) antes.close();
        } catch (IOException ignorado) {
            // Já estava fechada.
        }
    }

    @PluginMethod
    public void web(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            options.put("small", true);
            HttpURLConnection connection = abrirSite(options, null);
            try (InputStream input = Internet.conteudo(connection)) {
                ByteArrayOutputStream output = new ByteArrayOutputStream();
                byte[] buffer = new byte[64 * 1024];
                for (int count; (count = input.read(buffer)) >= 0; ) {
                    output.write(buffer, 0, count);
                    if (output.size() > 10 * 1024 * 1024) throw new IOException("A resposta do site é grande demais.");
                }
                return new JSObject()
                    .put("url", connection.getURL().toString())
                    .put("base64", Base64.encodeToString(output.toByteArray(), Base64.NO_WRAP));
            } finally {
                connection.disconnect();
            }
        });
    }

    /** Endereço local de uma imagem de um site ou, com `video`, de um vídeo lido aos poucos. */
    @PluginMethod
    public void webUrl(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            if (options.optBoolean("video")) {
                HttpURLConnection connection = abrirSite(options, "bytes=0-0");
                try {
                    long size = Internet.tamanho(connection);
                    if (size < 0) throw new IOException("O servidor não entrega este vídeo aos poucos.");
                    options.put("size", size);
                    options.put("type", connection.getContentType());
                } finally {
                    connection.disconnect();
                }
            } else {
                Internet.endereco(options.getString("url", ""));
            }
            String token = UUID.randomUUID().toString();
            abertos.put(token, options);
            return new JSObject().put("url", RAIZ + (options.optBoolean("video") ? "usar/" : "imagem/") + token);
        });
    }

    @PluginMethod
    public void webDownload(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject options = call.getData();
            File partial = File.createTempFile("site", ".part", pasta());
            try {
                HttpURLConnection connection = abrirSite(options, null);
                String sha256;
                try {
                    long expected = connection.getContentLengthLong();
                    if (expected > pasta().getUsableSpace() - 100_000_000L) throw new IOException("Não há espaço livre para este arquivo.");
                    Baixar.Andamento progress = andamento(options.getString("id"), expected);
                    sha256 = Baixar.gravar(connection.getInputStream(), partial, Internet.MAIOR_LIVRO, progress);
                    if (expected >= 0 && expected != partial.length()) throw new IOException("O download foi interrompido. Tente de novo.");
                } finally {
                    connection.disconnect();
                }
                if (options.getString("name", "").endsWith(".pdf")) {
                    long before = partial.length();
                    Internet.tirarPdf(partial);
                    if (partial.length() != before) sha256 = Baixar.impressao(partial);
                }
                File target = arquivo(sha256);
                if (!target.isFile() && !partial.renameTo(target)) throw new IOException("Não consegui guardar o arquivo.");
                anotar(sha256, target.length(), options);
                return new JSObject().put("sha256", sha256);
            } finally {
                partial.delete();
            }
        });
    }

    private void anotar(String sha256, long size, JSObject options) throws IOException, JSONException {
        JSObject item = new JSObject().put("sha256", sha256).put("size", size);
        for (String name : new String[] { "name", "kind", "title" }) item.put(name, options.getString(name));
        item.put("modified", System.currentTimeMillis() / 1000);
        synchronized (this) {
            JSONObject list = lista();
            list.put(sha256, item);
            gravarLista(list);
        }
    }

    /** Entrega à página um arquivo daqui ou de outro aparelho, inteiro ou só o trecho pedido. */
    private WebResourceResponse entregar(String path, WebResourceRequest request) {
        try {
            String[] parts = path.split("/");
            if (parts.length != 2) throw new FileNotFoundException();
            String name;
            String type = null;
            long total;
            InputStream stream;
            if (parts[0].equals("imagem")) return imagem(abertos.get(parts[1]));
            if (parts[0].equals("direto")) return direto(abertos.get(parts[1]), request.getUrl().getQueryParameter("p"));
            if (parts[0].equals("arquivo")) {
                File file = arquivo(parts[1]);
                JSONObject item;
                synchronized (this) {
                    item = lista().optJSONObject(parts[1]);
                }
                if (item == null) throw new FileNotFoundException();
                name = item.optString("name");
                total = file.length();
                stream = new FileInputStream(file);
            } else {
                JSObject options = abertos.get(parts[1]);
                if (options == null) throw new FileNotFoundException();
                name = options.getString("name", "");
                total = options.optLong("size");
                type = options.getString("type");
                stream = ler(options);
            }
            return responder(name, type, total, stream, request);
        } catch (IOException error) {
            Map<String, String> headers = new HashMap<>();
            headers.put("Cache-Control", "no-store");
            InputStream nothing = new java.io.ByteArrayInputStream(new byte[0]);
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", headers, nothing);
        }
    }

    /** Um arquivo de outro aparelho ou de um servidor, lido aos poucos. */
    private static Fluxo ler(JSObject options) {
        return new Fluxo(options.optLong("size"), (position) -> {
            String wanted = "bytes=" + position + "-";
            HttpURLConnection connection = options.has("url") ? abrirSite(options, wanted) : abrir(options, wanted);
            if (connection.getResponseCode() != 206) {
                connection.disconnect();
                throw new IOException("O arquivo não está mais no outro aparelho.");
            }
            return connection.getInputStream();
        });
    }

    /** Seja qual for a resposta do site, a página só a recebe como imagem. */
    private static WebResourceResponse imagem(JSObject options) throws IOException {
        if (options == null) throw new FileNotFoundException();
        HttpURLConnection connection = abrirSite(options, null);
        String type = connection.getContentType() == null ? "" : connection.getContentType().split(";")[0].trim();
        if (!type.matches("image/[a-z0-9.+-]+") || type.contains("svg")) type = "image/jpeg";
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "private, max-age=3600");
        return new WebResourceResponse(type, null, 200, "OK", headers, connection.getInputStream());
    }

    private static WebResourceResponse responder(String name, String given, long total, InputStream stream, WebResourceRequest request) {
        Map<String, String> headers = new HashMap<>();
        headers.put("Accept-Ranges", "bytes");
        headers.put("Cache-Control", "no-store");
        String range = null;
        for (Map.Entry<String, String> header : request.getRequestHeaders().entrySet()) {
            if (header.getKey().equalsIgnoreCase("Range")) range = header.getValue();
        }
        int dot = name.lastIndexOf('.');
        String extension = name.substring(dot + 1).toLowerCase(Locale.ROOT);
        String type = given != null ? given.split(";")[0].trim() : MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension);
        // Um arquivo recebido nunca é tratado como página, para não rodar código dentro do aplicativo.
        if (type == null || !type.matches("(audio|video|image)/.*") || type.contains("svg")) type = "application/octet-stream";
        java.util.regex.Matcher wanted = java.util.regex.Pattern.compile("bytes=(\\d+)-(\\d*)").matcher(range == null ? "" : range);
        if (!wanted.matches() || Long.parseLong(wanted.group(1)) >= total) {
            headers.put("Content-Length", String.valueOf(total));
            return new WebResourceResponse(type, null, 200, "OK", headers, stream);
        }
        long first = Long.parseLong(wanted.group(1));
        long last = wanted.group(2).isEmpty() ? total - 1 : Math.min(total - 1, Long.parseLong(wanted.group(2)));
        // O próprio WebView pula até o começo do trecho, com available() e skip().
        headers.put("Content-Range", "bytes " + first + "-" + last + "/" + total);
        headers.put("Content-Length", String.valueOf(last - first + 1));
        return new WebResourceResponse(type, null, 206, "Partial Content", headers, stream);
    }

    // Música com a tela apagada

    @PluginMethod
    public void playing(PluginCall call) {
        boolean ask = Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") == PermissionState.PROMPT;
        if (ask) requestPermissionForAlias("avisos", call, "depoisDoAviso");
        else tocar(call);
    }

    /** Sem a permissão a música toca do mesmo jeito. Só os botões na tela de bloqueio podem não aparecer. */
    @PermissionCallback
    private void depoisDoAviso(PluginCall call) {
        tocar(call);
    }

    private void tocar(PluginCall call) {
        MusicaService.Estado state = new MusicaService.Estado(
            call.getString("title", ""),
            Boolean.TRUE.equals(call.getBoolean("playing", false)),
            Math.round(call.getDouble("position", 0.0) * 1000),
            Math.round(call.getDouble("duration", 0.0) * 1000)
        );
        getActivity().runOnUiThread(() -> {
            MusicaService.estado = state;
            try {
                if (MusicaService.atual != null) MusicaService.atual.mostrar();
                else if (state.tocando()) {
                    ContextCompat.startForegroundService(getContext(), new Intent(getContext(), MusicaService.class));
                }
                call.resolve();
            } catch (IllegalStateException error) {
                call.reject("O Android não deixou a música continuar com a tela apagada.", error);
            }
        });
    }

    @PluginMethod
    public void stopped(PluginCall call) {
        getContext().stopService(new Intent(getContext(), MusicaService.class));
        call.resolve();
    }

    // Voz. O Android pede que tudo isto aconteça na thread da tela.

    private Voz voz;

    private void naTela(Runnable work) {
        getActivity().runOnUiThread(() -> {
            if (voz == null) voz = new Voz(getContext());
            work.run();
        });
    }

    @PluginMethod
    public void hear(PluginCall call) {
        if (getPermissionState("microfone") == PermissionState.GRANTED) ouvir(call);
        else requestPermissionForAlias("microfone", call, "depoisDoMicrofone");
    }

    @PermissionCallback
    private void depoisDoMicrofone(PluginCall call) {
        if (getPermissionState("microfone") == PermissionState.GRANTED) ouvir(call);
        else call.reject("Sem o microfone não dá para falar com o agente. Libere nas permissões do aplicativo.");
    }

    private void ouvir(PluginCall call) {
        naTela(() -> voz.ouvir(new Voz.Ouvinte() {
            @Override
            public void ouvindo(boolean noAparelho) {
                notifyListeners("voice", new JSObject().put("listening", true).put("local", noAparelho));
            }

            @Override
            public void parcial(String text) {
                notifyListeners("voice", new JSObject().put("partial", text));
            }

            @Override
            public void volume(int level) {
                notifyListeners("voice", new JSObject().put("level", level));
            }

            @Override
            public void fim(String text, String error) {
                if (error.isEmpty()) call.resolve(new JSObject().put("text", text));
                else call.reject(error);
            }
        }));
    }

    @PluginMethod
    public void stopHearing(PluginCall call) {
        boolean forget = Boolean.TRUE.equals(call.getBoolean("forget", false));
        naTela(() -> {
            if (forget) voz.cancelar();
            else voz.terminar();
            call.resolve();
        });
    }

    @Override
    protected void handleOnPause() {
        // Com o aplicativo fora da tela o microfone nunca fica ligado.
        if (voz != null) voz.cancelar();
    }

    // Chamar por voz com o aplicativo fora da tela

    @Override
    protected void handleOnNewIntent(android.content.Intent intent) {
        if (intent != null && Avisos.ABRIR.equals(intent.getAction())) {
            intent.setAction(android.content.Intent.ACTION_MAIN);
            // A página só abre as telas que ela conhece.
            notifyListeners("open", new JSObject().put("page", intent.getStringExtra("pagina")), true);
            return;
        }
        if (intent == null || !EscutaService.CHAMADA.equals(intent.getAction())) return;
        intent.setAction(android.content.Intent.ACTION_MAIN); // Uma chamada vale uma vez.
        // Guardado até a página abrir e perguntar.
        notifyListeners("wake", new JSObject(), true);
    }

    @PluginMethod
    public void wakeSet(PluginCall call) {
        boolean on = Boolean.TRUE.equals(call.getBoolean("on", false));
        if (on && getPermissionState("microfone") != PermissionState.GRANTED) requestPermissionForAlias("microfone", call, "depoisDaChamada");
        else escolherChamada(call, on);
    }

    @PermissionCallback
    private void depoisDaChamada(PluginCall call) {
        if (getPermissionState("microfone") == PermissionState.GRANTED) escolherChamada(call, true);
        else call.reject("Sem o microfone ela não ouve a chamada. Libere nas permissões do aplicativo.");
    }

    private void escolherChamada(PluginCall call, boolean on) {
        emSegundoPlano(call, () -> {
            // Na primeira vez, o detector vem antes. A página já mostrou o tamanho.
            if (on) Modelo.baixar(Ouvido.pasta(getContext()), andamento("chamada", Modelo.TAMANHO));
            EscutaService.escolher(getContext(), on);
            return new JSObject();
        });
    }

    @PluginMethod
    public void wakeState(PluginCall call) {
        EscutaService.conferir(getContext());
        call.resolve(new JSObject()
            .put("on", EscutaService.escolhida(getContext()))
            .put("running", EscutaService.ligada())
            .put("ready", Modelo.pronto(Ouvido.pasta(getContext())))
            .put("megabytes", Math.round(Modelo.TAMANHO / 1e6))
            .put("problem", EscutaService.problema())
            .put("when", EscutaService.quando(getContext()))
            .put("resting", EscutaService.descanso())
            .put("overlay", android.provider.Settings.canDrawOverlays(getContext()))
            .put("shows", NotificationManagerCompat.from(getContext()).areNotificationsEnabled()));
    }

    /** Quando o microfone fica ligado: `sempre`, `tela` ou `tomada`. */
    @PluginMethod
    public void wakeWhen(PluginCall call) {
        EscutaService.escolherQuando(getContext(), call.getString("when", "tela"));
        call.resolve();
    }

    @PluginMethod
    public void wakeSpent(PluginCall call) {
        try {
            call.resolve(JSObject.fromJSONObject(EscutaService.gasto()));
        } catch (org.json.JSONException error) {
            call.reject("Não consegui contar o gasto.");
        }
    }

    /** A página avisa quando ela ouve ou fala, para o microfone da chamada sair da frente. */
    @PluginMethod
    public void wakeHold(PluginCall call) {
        EscutaService.segurar(Boolean.TRUE.equals(call.getBoolean("on", false)));
        call.resolve();
    }

    // Proteção e saúde

    @PluginMethod
    public void protection(PluginCall call) {
        emSegundoPlano(call, () -> Protecao.fatos(getContext()));
    }

    @PluginMethod
    public void settings(PluginCall call) {
        emSegundoPlano(call, () -> {
            Protecao.abrir(getContext(), call.getString("page", ""));
            return new JSObject();
        });
    }

    // A ligação com o computador com o aplicativo fechado

    /** Recebe as escolhas da pessoa e os computadores. Com `ask`, pede antes para mostrar o aviso fixo. */
    @PluginMethod
    public void linkSet(PluginCall call) {
        boolean ask = Boolean.TRUE.equals(call.getBoolean("ask", false));
        if (ask && Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") != PermissionState.GRANTED) {
            requestPermissionForAlias("avisos", call, "depoisDaLigacao");
        } else depoisDaLigacao(call);
    }

    @PermissionCallback
    private void depoisDaLigacao(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject chosen = call.getObject("choices");
            Ligacao.de(getContext()).escolher(chosen == null ? new JSObject() : chosen);
            return new JSObject();
        });
    }

    @PluginMethod
    public void linkState(PluginCall call) {
        emSegundoPlano(call, () -> {
            Context context = getContext();
            Ligacao.de(context).iniciar();
            return new JSObject()
                .put("shows", NotificationManagerCompat.from(context).areNotificationsEnabled())
                .put("free", context.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(context.getPackageName()))
                .put("computers", Ligacao.de(context).estado());
        });
    }

    // Os avisos de prazo. Veja Avisos.java.

    /** Recebe a lista do que tem hora. Com `ask`, pede antes para mostrar notificações. */
    @PluginMethod
    public void remindersSet(PluginCall call) {
        boolean ask = Boolean.TRUE.equals(call.getBoolean("ask", false));
        if (ask && Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") != PermissionState.GRANTED) {
            requestPermissionForAlias("avisos", call, "depoisDosAvisos");
        } else depoisDosAvisos(call);
    }

    @PermissionCallback
    private void depoisDosAvisos(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject list = call.getObject("list");
            Avisos.escolher(getContext(), list == null ? new JSObject() : list);
            return new JSObject();
        });
    }

    @PluginMethod
    public void remindersState(PluginCall call) {
        emSegundoPlano(call, () -> Avisos.estado(getContext()));
    }

    @PluginMethod
    public void remindersTest(PluginCall call) {
        emSegundoPlano(call, () -> {
            Avisos.testar(getContext());
            return new JSObject();
        });
    }

    // O descanso entre as séries. Veja Descanso.java.

    @PluginMethod
    public void restSet(PluginCall call) {
        boolean ask = call.getObject("rest") != null && Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") == PermissionState.PROMPT;
        if (ask) requestPermissionForAlias("avisos", call, "depoisDoDescanso");
        else depoisDoDescanso(call);
    }

    @PermissionCallback
    private void depoisDoDescanso(PluginCall call) {
        emSegundoPlano(call, () -> {
            Descanso.escolher(getContext(), call.getObject("rest"));
            return new JSObject().put("shows", Descanso.mostra(getContext()));
        });
    }

    // O cronômetro do cardio. Veja Cardio.java.

    @PluginMethod
    public void cardioSet(PluginCall call) {
        boolean ask = call.getObject("timer") != null && Build.VERSION.SDK_INT >= 33 && getPermissionState("avisos") == PermissionState.PROMPT;
        if (ask) requestPermissionForAlias("avisos", call, "depoisDoCardio");
        else depoisDoCardio(call);
    }

    @PermissionCallback
    private void depoisDoCardio(PluginCall call) {
        emSegundoPlano(call, () -> {
            Cardio.escolher(getContext(), call.getObject("timer"));
            return new JSObject().put("shows", Cardio.mostra(getContext()));
        });
    }

    // Os widgets da tela inicial. Veja Widgets.java.

    @PluginMethod
    public void widgetsSet(PluginCall call) {
        emSegundoPlano(call, () -> {
            JSObject list = call.getObject("list");
            Widgets.guardar(getContext(), list == null ? new JSObject() : list);
            return new JSObject();
        });
    }

    @PluginMethod
    public void widgetsState(PluginCall call) {
        emSegundoPlano(call, () -> Widgets.estado(getContext()));
    }

    @PluginMethod
    public void widgetsAdd(PluginCall call) {
        emSegundoPlano(call, () -> new JSObject().put("done", Widgets.pedir(getContext(), call.getString("kind", ""))));
    }

    @PluginMethod
    public void health(PluginCall call) {
        emSegundoPlano(call, () -> {
            Context context = getContext();
            JSObject facts = new JSObject();
            facts.put("system", "Android " + Build.VERSION.RELEASE);
            if (Build.VERSION.SDK_INT >= 31) facts.put("processor", Build.SOC_MANUFACTURER + " " + Build.SOC_MODEL);
            Instant now = Instant.now().truncatedTo(ChronoUnit.SECONDS);
            facts.put("booted_at", now.minusSeconds(SystemClock.elapsedRealtime() / 1000).toString());
            StatFs disk = new StatFs(context.getFilesDir().getPath());
            JSArray volumes = new JSArray();
            volumes.put(
                new JSObject().put("name", "Interno").put("free", disk.getAvailableBytes()).put("total", disk.getTotalBytes())
            );
            facts.put("volumes", volumes);
            ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
            context.getSystemService(ActivityManager.class).getMemoryInfo(memory);
            facts.put("memory", new JSObject().put("total", memory.totalMem).put("available", memory.availMem));
            JSObject battery = bateria(context);
            if (battery != null) facts.put("battery", battery);
            return facts;
        });
    }

    /** Uma estimativa: a carga de agora dividida pela porcentagem, contra a capacidade de fábrica. */
    private static JSObject bateria(Context context) {
        try {
            BatteryManager manager = context.getSystemService(BatteryManager.class);
            double charge = manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER) / 1000.0;
            int percent = manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
            Class<?> profile = Class.forName("com.android.internal.os.PowerProfile");
            Object values = profile.getConstructor(Context.class).newInstance(context);
            double design = (double) profile.getMethod("getAveragePower", String.class).invoke(values, "battery.capacity");
            double full = (charge * 100) / percent;
            // Com pouca carga a conta erra muito, e alguns aparelhos informam valores sem sentido.
            if (percent < 30 || design < 500 || full < design * 0.2 || full > design * 1.3) return null;
            return new JSObject().put("design", Math.round(design)).put("full", Math.round(Math.min(full, design)));
        } catch (ReflectiveOperationException | RuntimeException error) {
            return null;
        }
    }
}
