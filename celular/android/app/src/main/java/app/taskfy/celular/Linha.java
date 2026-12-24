package app.taskfy.celular;

import java.io.IOException;
import java.io.InputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * A conversa com um computador. O celular pergunta "alguma coisa para mim?", e o computador segura a resposta até
 * ter. Veja docs/conexao-entre-aparelhos.md. Sem código do Android, para os testes rodarem no computador.
 */
final class Linha {

    /** Quem guarda os avisos e faz o que o computador pede. */
    interface Casa {
        /** O que a pessoa permitiu: notices, clip e ring. */
        JSONObject permite() throws JSONException;

        /** Os avisos de agora, já filtrados, pela chave de cada um. */
        Map<String, JSONObject> avisos();

        /** Faz um pedido do computador. Devolve o que deu errado, ou nulo. */
        String fazer(Linha linha, JSONObject pedido) throws Exception;
    }

    /** O computador respondeu, e a resposta foi não. */
    static final class Recusa extends IOException {

        final int codigo;

        Recusa(int codigo, String message) {
            super(message);
            this.codigo = codigo;
        }
    }

    private static final int FOLGA_MS = 20_000;
    private static final int MAIOR = 40_000_000;

    final String id;
    final String nome;
    private final String eu;
    private final String impressao;
    private final List<String> senhas;
    private final List<String> enderecos;
    private volatile int porta;
    private final Casa casa;

    private volatile String conversa = "";
    private int feito;
    private volatile JSONObject quer = new JSONObject();
    private JSONArray resultados = new JSONArray();
    private volatile Map<String, String> enviados = new HashMap<>();
    private volatile boolean contou;
    private final Object contando = new Object();
    private volatile HttpsURLConnection aberta;

    Linha(JSONObject peer, String eu, Casa casa) throws JSONException {
        this.id = peer.getString("id");
        this.nome = peer.optString("name", "Computador");
        this.impressao = peer.getString("fingerprint");
        this.porta = peer.getInt("port");
        this.senhas = textos(peer.getJSONArray("tokens"));
        this.enderecos = textos(peer.getJSONArray("addresses"));
        this.eu = eu;
        this.casa = casa;
    }

    private static List<String> textos(JSONArray items) throws JSONException {
        List<String> list = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) list.add(items.getString(i));
        return list;
    }

    /** O roteador pode ter dado outro endereço ao computador. A impressão digital continua valendo. */
    synchronized void mudou(String address, int port) {
        enderecos.remove(address);
        enderecos.add(0, address);
        porta = port;
    }

    /**
     * Pergunta uma vez e faz o que vier. Com `segundos`, a resposta pode demorar isso para chegar, a não ser que haja
     * novidade para contar: essa vai em uma pergunta rápida, e só vale como entregue quando o computador responde.
     * Uma pergunta nova solta a que estava esperando.
     */
    void falar(int segundos) throws IOException {
        try {
            JSONArray events = contar();
            if (events == null) events = perguntar(null, new JSONArray(), segundos);
            for (int i = 0; i < events.length(); i++) atender(events.getJSONObject(i));
        } catch (JSONException error) {
            throw new IOException("O computador enviou uma resposta inválida.", error);
        }
    }

    /** Conta o que mudou, uma vez por vez, para uma resposta atrasada não apagar a seguinte. Nulo: nada a contar. */
    private JSONArray contar() throws IOException, JSONException {
        synchronized (contando) {
            boolean valem = quer.optBoolean("notices") && casa.permite().optBoolean("notices");
            Map<String, JSONObject> now = valem ? casa.avisos() : new HashMap<>();
            Map<String, String> mandados = new HashMap<>();
            JSONArray items = new JSONArray();
            JSONArray gone = new JSONArray();
            for (Map.Entry<String, JSONObject> notice : now.entrySet()) {
                String text = notice.getValue().toString();
                mandados.put(notice.getKey(), text);
                if (!text.equals(enviados.get(notice.getKey()))) items.put(notice.getValue());
            }
            for (String key : enviados.keySet()) if (!now.containsKey(key)) gone.put(key);
            JSONArray results;
            synchronized (this) {
                results = resultados;
                resultados = new JSONArray();
            }
            boolean mudou = valem ? !contou || items.length() + gone.length() > 0 : contou;
            if (conversa.isEmpty() || !(mudou || results.length() > 0)) return null;
            // Na primeira vez vão todos, e o computador não anuncia nenhum como se fosse novo.
            JSONObject news = mudou ? new JSONObject().put("all", !contou || !valem).put("items", items).put("gone", gone) : null;
            String before = conversa;
            JSONArray events;
            try {
                events = perguntar(news, results, 0);
            } catch (IOException error) {
                synchronized (this) {
                    for (int i = 0; i < results.length() && resultados.length() < 20; i++) resultados.put(results.get(i));
                }
                throw error;
            }
            if (before.equals(conversa)) {
                enviados = mandados;
                contou = valem;
            }
            return events;
        }
    }

    private JSONArray perguntar(JSONObject news, JSONArray results, int segundos) throws IOException, JSONException {
        JSONObject question = new JSONObject().put("allows", casa.permite()).put("results", results).put("wait", segundos);
        if (news != null) question.put("notices", news);
        synchronized (this) {
            question.put("line", conversa).put("done", feito).put("wants", quer);
        }
        byte[] data = pedir("POST", "/celular/ligacao", bytes(question), segundos * 1000 + FOLGA_MS);
        JSONObject answer = new JSONObject(new String(data, StandardCharsets.UTF_8));
        synchronized (this) {
            quer = answer.getJSONObject("wants");
            String line = answer.getString("line");
            if (!line.equals(conversa)) {
                // O Taskfy de lá abriu de novo e não lembra de nada.
                conversa = line;
                feito = 0;
                contou = false;
                enviados = new HashMap<>();
            }
        }
        return answer.getJSONArray("events");
    }

    private void atender(JSONObject event) throws JSONException {
        synchronized (this) {
            int number = event.getInt("n");
            // O mesmo pedido volta quando uma resposta se perde. Ele só é feito uma vez.
            if (number <= feito) return;
            feito = number;
        }
        String wrong;
        try {
            wrong = casa.fazer(this, event);
        } catch (Exception error) {
            wrong = error instanceof IOException && error.getMessage() != null ? error.getMessage() : "O celular não conseguiu terminar o pedido.";
        }
        if (wrong == null) return;
        synchronized (this) {
            resultados.put(new JSONObject().put("ok", false).put("text", wrong));
        }
    }

    /** Fecha a pergunta que espera, quando a rede mudou por baixo dela. */
    void cortar() {
        HttpsURLConnection connection = aberta;
        if (connection != null) connection.disconnect();
    }

    void mandarTexto(String text) throws IOException {
        try {
            pedir("POST", "/celular/copiar", bytes(new JSONObject().put("text", text)), 30_000);
        } catch (JSONException error) {
            throw new IOException(error);
        }
    }

    void mandarImagem(byte[] data) throws IOException {
        pedir("POST", "/celular/copiar/imagem", data, 60_000);
    }

    byte[] imagem(String name) throws IOException {
        return pedir("GET", "/celular/imagem/" + URLEncoder.encode(name, "UTF-8"), null, 60_000);
    }

    private static byte[] bytes(JSONObject data) {
        return data.toString().getBytes(StandardCharsets.UTF_8);
    }

    /** Tenta cada endereço conhecido, com as senhas que os dois combinaram. */
    private byte[] pedir(String method, String path, byte[] body, int espera) throws IOException {
        List<String> known;
        synchronized (this) {
            known = new ArrayList<>(enderecos);
        }
        IOException last = new IOException(Conexao.SEM_RESPOSTA);
        for (String address : known) {
            Recusa refused = null;
            for (String token : senhas) {
                try {
                    byte[] answer = pedir(address, token, method, path, body, espera);
                    if (!address.equals(known.get(0))) mudou(address, porta);
                    return answer;
                } catch (Recusa error) {
                    if (error.codigo != 401) throw error;
                    refused = error;
                } catch (IOException error) {
                    last = error;
                    break;
                }
            }
            if (refused != null) throw refused;
        }
        throw last;
    }

    private byte[] pedir(String address, String token, String method, String path, byte[] body, int espera) throws IOException {
        Map<String, String> headers = new HashMap<>();
        headers.put("X-Taskfy-Device", eu);
        headers.put("Authorization", "Bearer " + token);
        boolean esperando = path.equals("/celular/ligacao") && espera > FOLGA_MS;
        HttpsURLConnection connection = Conexao.abrir(address, porta, impressao, method, path, headers, body, espera, (open) -> {
            if (esperando) aberta = open;
        });
        try (InputStream input = Conexao.corpo(connection)) {
            byte[] data = ler(input);
            if (connection.getResponseCode() >= 400) throw new Recusa(connection.getResponseCode(), motivo(data));
            return data;
        } finally {
            if (esperando) aberta = null;
        }
    }

    private static byte[] ler(InputStream input) throws IOException {
        java.io.ByteArrayOutputStream output = new java.io.ByteArrayOutputStream();
        byte[] buffer = new byte[64 * 1024];
        for (int size; (size = input.read(buffer)) >= 0; ) {
            output.write(buffer, 0, size);
            if (output.size() > MAIOR) throw new IOException("O computador enviou algo grande demais.");
        }
        return output.toByteArray();
    }

    private static String motivo(byte[] data) {
        try {
            return new JSONObject(new String(data, StandardCharsets.UTF_8)).getString("error");
        } catch (JSONException error) {
            return "O computador não aceitou o pedido.";
        }
    }
}
