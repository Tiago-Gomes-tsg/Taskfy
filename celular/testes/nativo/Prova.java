package app.taskfy.celular;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.HashMap;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONObject;

/** Usa no computador as classes do aplicativo que não dependem do Android. */
class Prova {

    public static void main(String[] args) throws Exception {
        System.setOut(new java.io.PrintStream(System.out, true, StandardCharsets.UTF_8));
        try {
            System.out.print(fazer(args));
        } catch (IOException error) {
            System.out.print("ERRO " + error.getMessage());
        }
    }

    /** As regras da chamada por voz, com os casos de tests/chamada.json. */
    private static String chamada(String file) throws Exception {
        JSONObject cases = new JSONObject(Files.readString(java.nio.file.Path.of(file)));
        JSONArray calls = new JSONArray();
        for (Object item : cases.getJSONArray("calls")) {
            JSONArray result = new JSONArray();
            for (Object word : ((JSONObject) item).getJSONArray("words")) {
                JSONArray parts = (JSONArray) word;
                result.put(new JSONObject().put("word", parts.get(0)).put("start", parts.get(1)).put("end", parts.get(2)).put("conf", parts.get(3)));
            }
            calls.put(Chamado.chamou(new JSONObject().put("result", result).toString()));
        }
        JSONArray all = new JSONArray();
        for (Object one : cases.getJSONArray("gates")) all.put(portao((JSONObject) one));
        JSONArray rests = new JSONArray();
        for (String at : new String[] { "sempre", "tela", "tomada" }) {
            rests.put(Chamado.descanso(at, true, false, false, 80));
            rests.put(Chamado.descanso(at, false, false, false, 80));
            rests.put(Chamado.descanso(at, true, false, true, 80));
            rests.put(Chamado.descanso(at, true, false, false, 10));
            rests.put(Chamado.descanso(at, false, true, true, 10));
        }
        return new JSONObject().put("calls", calls).put("heard", all).put("rests", rests).toString();
    }

    private static JSONArray portao(JSONObject given) {
        JSONArray heard = new JSONArray();
        Chamado.Portao gate = new Chamado.Portao();
        for (Object item : given.getJSONArray("steps")) {
            for (int i = 0; i < ((JSONArray) item).getInt(1); i++) {
                short[] step = new short[Chamado.PASSO];
                for (int at = 0; at < step.length; at++) step[at] = (short) (((JSONArray) item).getInt(0) * (at % 2 == 0 ? 1 : -1));
                java.util.List<short[]> steps = gate.passar(step, given.getBoolean("near"));
                heard.put(steps == null ? -1 : steps.size());
            }
        }
        return heard;
    }

    /** Os avisos de prazo, comandados por passos: [o que fazer, com o quê, a hora]. */
    private static String lembretes() throws Exception {
        JSONArray answers = new JSONArray();
        Lembretes all = new Lembretes("");
        for (Object one : new JSONArray(new String(System.in.readAllBytes(), StandardCharsets.UTF_8))) {
            JSONArray step = (JSONArray) one;
            long now = step.optLong(2);
            Object answer = JSONObject.NULL;
            switch (step.getString(0)) {
                case "escolher" -> all.escolher(step.getJSONObject(1), now);
                case "computador" -> all.doComputador("pc", step.getJSONObject(1));
                case "reabrir" -> all = new Lembretes(all.texto());
                case "proximo" -> answer = all.proximo(now);
                case "marca" -> answer = all.marca("pc") == null ? JSONObject.NULL : all.marca("pc");
                case "guardado" -> answer = all.texto().contains("Pagar");
                case "valem" -> {
                    int count = 0;
                    for (String mark : shown) if (all.vale(mark)) count++;
                    answer = count;
                }
                case "vencidos" -> {
                    JSONArray list = new JSONArray();
                    for (Lembretes.Aviso item : all.vencidos(now)) {
                        shown.add(item.marca);
                        list.put(new JSONArray().put(item.titulo).put(item.texto).put(item.pagina).put(item.semSom));
                    }
                    answer = list;
                }
            }
            answers.put(answer);
        }
        return answers.toString();
    }

    /** O que os widgets mostram: [a foto da página, a lista dos avisos], e depois uma hora de cada vez. */
    private static String painel() throws Exception {
        JSONArray given = new JSONArray(new String(System.in.readAllBytes(), StandardCharsets.UTF_8));
        Painel all = new Painel(given.getJSONObject(0).toString(), given.getJSONObject(1).toString());
        JSONArray answers = new JSONArray();
        for (int i = 2; i < given.length(); i++) {
            long now = given.getLong(i);
            Painel.Dia day = all.dia(now);
            JSONArray lines = new JSONArray();
            for (Painel.Linha one : day.linhas) lines.put(one.hora + " " + one.titulo + (one.atrasada ? " !" : ""));
            JSONArray fires = new JSONArray();
            for (Painel.Fogo one : all.fogos(now)) fires.put(one.titulo + " " + one.dias + " " + one.texto);
            answers.put(new JSONObject().put("resumo", day.resumo).put("frase", day.frase).put("linhas", lines).put("fogos", fires).put("proximo", all.proximo(now))
                .put("agora", day.agora == null ? "" : day.agora.hora + " | " + day.agora.titulo + " | " + day.agora.pagina));
        }
        return answers.toString();
    }

    private static final java.util.List<String> shown = new java.util.ArrayList<>();

    /** Uma conversa inteira com o computador, comandada por linhas JSON. */
    private static String linha(String peer, String device) throws Exception {
        JSONObject allows = new JSONObject().put("clip", true).put("ring", true);
        boolean[] refuse = { false };
        String[] mark = { null };
        java.util.List<String> done = java.util.Collections.synchronizedList(new java.util.ArrayList<>());
        Linha line = new Linha(new JSONObject(peer), device, new Linha.Casa() {
            public JSONObject permite() {
                return allows;
            }

            public String prazos(Linha linha) {
                return mark[0];
            }

            public void prazos(Linha linha, JSONObject list) {
                done.add(list.toString());
            }

            public String fazer(Linha linha, JSONObject order) throws Exception {
                if (order.has("image")) order.put("size", linha.imagem(order.getString("image")).length);
                done.add(order.toString());
                return refuse[0] ? "O celular não deixou." : null;
            }
        });
        java.io.BufferedReader input = new java.io.BufferedReader(new java.io.InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String text; (text = input.readLine()) != null; ) {
            JSONArray order = new JSONArray(text);
            String answer = "";
            try {
                switch (order.getString(0)) {
                    case "falar" -> line.falar(order.getInt(1));
                    case "esperar" -> new Thread(() -> {
                        try {
                            line.falar(20);
                        } catch (IOException error) {
                            done.add("ERRO " + error.getMessage());
                        }
                    }).start();
                    case "recusar" -> refuse[0] = true;
                    case "marca" -> mark[0] = order.getString(1);
                    case "texto" -> line.mandarTexto(order.getString(1));
                    case "imagem" -> line.mandarImagem(java.util.Base64.getDecoder().decode(order.getString(1)));
                    default -> answer = "?";
                }
            } catch (IOException error) {
                answer = "ERRO " + error.getMessage();
            }
            synchronized (done) {
                System.out.println(new JSONObject().put("answer", answer).put("done", new JSONArray(done)));
                done.clear();
            }
        }
        return "";
    }

    private static String fazer(String[] args) throws Exception {
        if (args[0].equals("cortado")) return cortado();
        if (args[0].equals("volta")) {
            try (Volta volta = new Volta(Integer.parseInt(args[1]))) {
                System.out.println(volta.porta());
                return "codigo " + volta.esperar(args[2]);
            }
        }
        if (args[0].equals("site")) return site(args);
        if (args[0].equals("chamada")) return chamada(args[1]);
        if (args[0].equals("modelo")) {
            Modelo.abrir(new File(args[1]), new File(args[2]));
            return Modelo.pronto(new File(args[2])) ? "pronto" : "falta";
        }
        if (args[0].equals("lembretes")) return lembretes();
        if (args[0].equals("painel")) return painel();
        if (args[0].equals("linha")) return linha(args[1], args[2]);
        if (args[0].equals("segredos")) {
            JSONArray texts = new JSONArray(new String(System.in.readAllBytes(), StandardCharsets.UTF_8));
            JSONArray found = new JSONArray();
            for (int i = 0; i < texts.length(); i++) {
                found.put(new JSONArray().put(Segredos.temCodigo(texts.getString(i))).put(Segredos.reservado(texts.getString(i))));
            }
            return found.toString();
        }
        if (args[0].equals("zip")) {
            File file = new File(args[1]);
            Internet.tirarPdf(file);
            return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
        }
        int port = Integer.parseInt(args[1]);
        if (args[0].equals("ver")) return Conexao.ver("127.0.0.1", port);
        String fingerprint = args[2];
        Map<String, String> headers = new HashMap<>();
        headers.put("X-Taskfy-Device", args[3]);
        headers.put("Authorization", "Bearer " + args[4]);
        if (args[0].equals("pedir")) {
            byte[] body = args[6].isEmpty() ? null : args[6].getBytes(StandardCharsets.UTF_8);
            HttpsURLConnection reply = Conexao.abrir("127.0.0.1", port, fingerprint, body == null ? "GET" : "POST", args[5], headers, body);
            return reply.getResponseCode() + " " + new String(Conexao.corpo(reply).readAllBytes(), StandardCharsets.UTF_8);
        }
        if (args[0].equals("direto")) {
            StringBuilder answers = new StringBuilder();
            for (int i = 0; i < 3; i++) {
                byte[] whole = new Direto(() -> Conexao.abrir("127.0.0.1", port, fingerprint, "GET", args[5], headers, null)).readAllBytes();
                answers.append((whole[0] & 0xff) << 8 | whole[1] & 0xff).append(' ').append(whole.length - 2).append(' ');
            }
            return answers.toString();
        }
        if (args[0].equals("varios")) {
            StringBuilder times = new StringBuilder();
            for (int i = 0; i < 12; i++) {
                long start = System.nanoTime();
                HttpsURLConnection reply = Conexao.abrir("127.0.0.1", port, fingerprint, "POST", args[5], headers, args[6].getBytes(StandardCharsets.UTF_8));
                times.append(reply.getResponseCode()).append(':');
                Conexao.corpo(reply).readAllBytes();
                times.append((System.nanoTime() - start) / 100_000 / 10.0).append(' ');
            }
            return times.toString();
        }
        long size = Long.parseLong(args[6]);
        Fluxo stream = new Fluxo(size, (position) -> {
            headers.put("Range", "bytes=" + position + "-");
            HttpsURLConnection reply = Conexao.abrir("127.0.0.1", port, fingerprint, "GET", args[5], headers, null);
            if (reply.getResponseCode() != 206) throw new IOException("sem o arquivo");
            return reply.getInputStream();
        });
        if (args[0].equals("trecho")) {
            long skipped = stream.skip(Long.parseLong(args[7]));
            return skipped + " " + stream.available() + " " + Conexao.hex(stream.readAllBytes());
        }
        File target = new File(args[8]);
        if (args[0].equals("enviar")) {
            String path = "/files/" + args[7] + "?size=" + size + "&name=Do%20celular.bin&position=";
            Enviar.enviar(target, (position, piece) -> {
                HttpsURLConnection reply = Conexao.abrir("127.0.0.1", port, fingerprint, "POST", path + position, headers, piece);
                String answer = new String(Conexao.corpo(reply).readAllBytes(), StandardCharsets.UTF_8);
                if (reply.getResponseCode() >= 400) throw new IOException(answer);
                return answer;
            }, (bytes) -> System.out.print(bytes + " "));
            return "enviado";
        }
        Baixar.salvar(stream, target, args[7], size, null);
        return "baixado " + target.length();
    }

    private static String site(String[] args) throws IOException {
        Internet.Acesso access = args[2].isEmpty() ? null : new Internet.Acesso(args[2], "eu", "segredo");
        String range = args[4].isEmpty() ? null : args[4];
        HttpURLConnection reply = Internet.abrir(args[1], access, args[3].isEmpty() ? null : args[3], null, range, false, args.length > 5 ? args[5] : args[1]);
        return Internet.tamanho(reply) + " " + new String(reply.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
    }

    /** A rede cai uma vez no meio. A leitura continua de onde parou. */
    private static String cortado() throws IOException {
        byte[] all = "0123456789".getBytes(StandardCharsets.US_ASCII);
        int[] times = { 0 };
        InputStream stream = new Fluxo(10, (position) -> {
            int end = times[0]++ == 0 ? 6 : 10;
            return new ByteArrayInputStream(all, (int) position, end - (int) position);
        });
        return new String(stream.readAllBytes(), StandardCharsets.US_ASCII) + " " + times[0];
    }
}
