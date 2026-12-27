package app.taskfy.celular;

import java.time.Instant;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Quando avisar de cada prazo, com as regras de notification_service.py e ScheduleService.reminders. A página entrega a
 * lista, e o computador conta o que mudou lá com o aplicativo fechado. Sem código do Android, para os testes rodarem no
 * computador. Quem mostra é Avisos.java.
 */
final class Lembretes {

    static final class Aviso {

        final String marca;
        final String titulo;
        final String texto;
        final String pagina;
        final boolean semSom;

        Aviso(String marca, String titulo, String texto, String pagina, boolean semSom) {
            this.marca = marca;
            this.titulo = titulo;
            this.texto = texto;
            this.pagina = pagina;
            this.semSom = semSom;
        }
    }

    private static final long MINUTO = 60_000;
    /** Um começo que ficou para trás, com o celular desligado, não interessa mais. */
    private static final long PASSOU = 30 * MINUTO;
    private static final long FOGO_ATE = 3 * 60 * MINUTO;
    private static final int JUNTOS = 3;
    private static final int MAIS = 1000;
    private static final long ESQUECER = 60L * 24 * 60 * MINUTO;

    private JSONObject dado;

    Lembretes(String text) {
        try {
            dado = new JSONObject(text);
        } catch (JSONException error) {
            dado = new JSONObject();
        }
    }

    String texto() {
        return dado.toString();
    }

    boolean ligado() {
        return dado.optBoolean("on");
    }

    private Map<String, JSONObject> itens() {
        Map<String, JSONObject> found = new java.util.LinkedHashMap<>();
        for (JSONObject item : lista(dado.optJSONArray("items"))) found.put(item.optString("id"), item);
        return found;
    }

    private static List<JSONObject> lista(JSONArray items) {
        List<JSONObject> found = new ArrayList<>();
        for (int i = 0; items != null && i < items.length() && i < MAIS; i++) {
            JSONObject item = items.optJSONObject(i);
            if (item != null) found.add(item);
        }
        return found;
    }

    /** A lista da página. O que o computador contou e ela ainda não conhece continua valendo. */
    void escolher(JSONObject given, long now) throws JSONException {
        boolean was = ligado();
        if (!given.optBoolean("on")) {
            dado = new JSONObject().put("on", false);
            return;
        }
        String clock = given.optString("clock");
        Map<String, JSONObject> next = new java.util.LinkedHashMap<>();
        for (JSONObject item : lista(given.optJSONArray("items"))) next.put(item.optString("id"), item);
        for (Map.Entry<String, JSONObject> old : itens().entrySet()) {
            String version = old.getValue().optString("version");
            JSONObject same = next.get(old.getKey());
            boolean newer = same != null ? version.compareTo(same.optString("version")) > 0 : version.length() > 18 && version.substring(0, 18).compareTo(clock) > 0;
            if (newer) next.put(old.getKey(), old.getValue());
        }
        JSONObject told = dado.optJSONObject("told");
        dado = new JSONObject()
            .put("on", true)
            .put("lead", given.optInt("lead", 15))
            .put("items", new JSONArray(next.values()))
            .put("fires", new JSONArray(lista(given.optJSONArray("fires"))))
            .put("told", told == null ? new JSONObject() : told)
            .put("marks", new JSONObject()); // Cada computador conta de novo, para nada se perder na troca.
        // O que já estava atrasado quando os avisos ligaram aparece na tela, não em uma pilha de avisos.
        if (!was) vencidos(now);
    }

    /** O que o computador `id` contou por último. Nulo: os avisos estão desligados. */
    String marca(String id) {
        if (!ligado()) return null;
        JSONObject marks = dado.optJSONObject("marks");
        return marks == null ? "" : marks.optString(id);
    }

    /** O que mudou no computador. Entre duas versões de uma tarefa vale a mais nova, como na sincronização. */
    void doComputador(String id, JSONObject given) throws JSONException {
        if (!ligado()) return;
        Map<String, JSONObject> all = itens();
        for (JSONObject item : lista(given.optJSONArray("items"))) {
            JSONObject before = all.get(item.optString("id"));
            if (item.optString("id").isEmpty()) continue;
            if (before == null || item.optString("version").compareTo(before.optString("version")) > 0) all.put(item.optString("id"), item);
        }
        dado.put("items", new JSONArray(all.values()));
        // O computador só conhece o foguinho de hoje. Os dos outros dias são os que a página calculou.
        JSONArray day = given.optJSONArray("day");
        if (day != null) {
            List<JSONObject> fires = lista(given.optJSONArray("fires"));
            for (JSONObject fire : lista(dado.optJSONArray("fires"))) {
                if (fire.optLong("at") < day.optLong(0) || fire.optLong("at") >= day.optLong(1)) fires.add(fire);
            }
            dado.put("fires", new JSONArray(fires));
        }
        JSONObject marks = dado.optJSONObject("marks");
        dado.put("marks", (marks == null ? new JSONObject() : marks).put(id, given.optString("mark")));
    }

    // As contas

    /** Um momento de uma tarefa: o aviso antes do prazo, o do atraso, ou o começo de um estudo. */
    private static final class Hora {

        final String marca;
        final String tipo;
        final long quando;
        final JSONObject item;

        Hora(String tipo, long quando, JSONObject item) {
            // O prazo faz parte da marca, então uma tarefa adiada avisa outra vez.
            this.marca = tipo + "|" + item.optString("id") + "|" + item.optLong("at");
            this.tipo = tipo;
            this.quando = quando;
            this.item = item;
        }
    }

    private List<Hora> horas() {
        List<Hora> found = new ArrayList<>();
        long lead = Math.max(0, dado.optLong("lead", 15)) * MINUTO;
        for (JSONObject item : itens().values()) {
            long at = item.optLong("at");
            if (at <= 0) continue;
            if (item.optString("kind").equals("task")) {
                found.add(new Hora("deadline", at - lead, item));
                found.add(new Hora("overdue", at + MINUTO, item));
            } else found.add(new Hora(item.optString("kind"), at, item));
        }
        for (JSONObject fire : lista(dado.optJSONArray("fires"))) if (fire.optLong("at") > 0) found.add(new Hora("fire", fire.optLong("at"), fire));
        return found;
    }

    /** O que avisar agora. Cada um sai uma vez só. */
    List<Aviso> vencidos(long now) throws JSONException {
        if (!ligado()) return new ArrayList<>();
        JSONObject told = dado.getJSONObject("told");
        for (Iterator<String> names = told.keys(); names.hasNext(); ) if (now - told.optLong(names.next()) > ESQUECER) names.remove();
        List<Hora> hours = horas();
        Map<String, Boolean> late = new HashMap<>();
        for (Hora hour : hours) if (hour.tipo.equals("overdue") && hour.quando <= now) late.put(hour.item.optString("id"), true);
        List<Aviso> tasks = new ArrayList<>();
        List<Aviso> found = new ArrayList<>();
        int overdue = 0;
        for (Hora hour : hours) {
            if (hour.quando > now) continue;
            boolean known = told.has(hour.marca);
            // Enquanto ele estiver na lista, ninguém esquece que já avisou.
            told.put(hour.marca, now);
            if (known) continue;
            String title = hour.item.optString("title");
            long at = hour.item.optLong("at");
            switch (hour.tipo) {
                case "deadline" -> {
                    if (!late.containsKey(hour.item.optString("id"))) tasks.add(new Aviso(hour.marca, "Prazo próximo", title + " (" + data(at) + ")", "tarefas", false));
                }
                case "overdue" -> {
                    overdue++;
                    tasks.add(new Aviso(hour.marca, "Tarefa atrasada", title + " (" + data(at) + ")", "tarefas", diaInteiro(at)));
                }
                case "study" -> {
                    int minutes = hour.item.optInt("minutes");
                    if (now - at > PASSOU) continue;
                    String start = now - at < 10 * MINUTO ? "Agora" : "Começou às " + DateTimeFormatter.ofPattern("HH:mm").format(local(at));
                    found.add(new Aviso(hour.marca, title, start + ", por " + duracao(minutes) + ".", "cronograma", false));
                }
                case "focus" -> {
                    if (now - at <= PASSOU) found.add(new Aviso(hour.marca, "Tempo de foco", duracao(hour.item.optInt("minutes")) + " de foco completos.", "foco", false));
                }
                case "fire" -> {
                    if (now - at <= FOGO_ATE) found.add(new Aviso(hour.marca, title, hour.item.optString("text"), "cronograma", false));
                }
                default -> {
                    // De uma versão mais nova do computador.
                }
            }
        }
        if (tasks.size() > JUNTOS) {
            boolean quiet = true;
            for (Aviso one : tasks) quiet &= one.semSom;
            List<String> parts = new ArrayList<>();
            if (overdue > 0) parts.add(overdue + " atrasada(s)");
            if (tasks.size() > overdue) parts.add((tasks.size() - overdue) + " com prazo próximo");
            tasks = new ArrayList<>(List.of(new Aviso("tarefas", "Tarefas", String.join(" e ", parts) + ".", "tarefas", quiet)));
        }
        tasks.addAll(found);
        return tasks;
    }

    /** Quando acordar de novo. Zero: não há o que esperar. */
    long proximo(long now) {
        if (!ligado()) return 0;
        JSONObject told = dado.optJSONObject("told");
        long next = 0;
        for (Hora hour : horas()) {
            if (told != null && told.has(hour.marca)) continue;
            long when = Math.max(now, hour.quando);
            if (next == 0 || when < next) next = when;
        }
        return next;
    }

    /** Se um aviso que já está na tela ainda diz a verdade. Tarefa concluída, apagada ou adiada tira o dela. */
    boolean vale(String mark) {
        if (!ligado()) return false;
        if (mark.equals("tarefas")) return true;
        for (Hora hour : horas()) if (hour.marca.equals(mark)) return true;
        return false;
    }

    // Os textos, iguais aos do PC

    private static ZonedDateTime local(long at) {
        return Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault());
    }

    private static boolean diaInteiro(long at) {
        LocalTime time = local(at).toLocalTime();
        return time.getHour() == 23 && time.getMinute() == 59;
    }

    private static String data(long at) {
        return DateTimeFormatter.ofPattern(diaInteiro(at) ? "dd/MM/yyyy" : "dd/MM/yyyy HH:mm").format(local(at));
    }

    private static String duracao(int minutes) {
        int hours = minutes / 60;
        if (hours > 0 && minutes % 60 > 0) return hours + "h " + minutes % 60 + "min";
        return hours > 0 ? hours + "h" : minutes + "min";
    }
}
