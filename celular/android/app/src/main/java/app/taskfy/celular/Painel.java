package app.taskfy.celular;

import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * O que os widgets mostram em cada momento. A página entrega a semana já montada (src/widgets.js), e o que o computador
 * contou com o aplicativo fechado vem da lista dos avisos de prazo. Sem código do Android, para os testes rodarem no
 * computador. Quem desenha é Widgets.java.
 */
final class Painel {

    static final class Linha {

        final String hora;
        final String titulo;
        final String pagina;
        final boolean atrasada;

        Linha(String hora, String titulo, String pagina, boolean atrasada) {
            this.hora = hora;
            this.titulo = titulo;
            this.pagina = pagina;
            this.atrasada = atrasada;
        }
    }

    static final class Dia {

        /** Como "2 para hoje, 1 atrasada". */
        String resumo = "";
        /** O que vem agora. Nulo: só há a `frase`. */
        Linha agora;
        String frase = "";
        final List<Linha> linhas = new ArrayList<>();
    }

    static final class Fogo {

        final String titulo;
        final int dias;
        final String estado;
        final String texto;

        Fogo(String titulo, int dias, String estado, String texto) {
            this.titulo = titulo;
            this.dias = dias;
            this.estado = estado;
            this.texto = texto;
        }
    }

    private static final long MINUTO = 60_000;
    private static final int DIAS = 14; // Os mesmos que src/widgets.js deixa prontos.
    private static final DateTimeFormatter HORA = DateTimeFormatter.ofPattern("HH:mm");
    private static final String[] SEMANA = { "Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo" };

    private final JSONObject foto;
    private final JSONObject avisos;

    Painel(String foto, String avisos) {
        this.foto = ler(foto);
        this.avisos = ler(avisos);
    }

    private static JSONObject ler(String text) {
        try {
            return new JSONObject(text);
        } catch (JSONException error) {
            return new JSONObject();
        }
    }

    private static List<JSONObject> lista(JSONArray items) {
        List<JSONObject> found = new ArrayList<>();
        for (int i = 0; items != null && i < items.length(); i++) if (items.optJSONObject(i) != null) found.add(items.optJSONObject(i));
        return found;
    }

    /** A cor do tema escolhido no aplicativo, ou a de sempre. */
    String cor(String name, String usual) {
        JSONObject colors = foto.optJSONObject("colors");
        String found = colors == null ? "" : colors.optString(name);
        return found.matches("#[0-9a-fA-F]{6}") ? found : usual;
    }

    // O dia

    private static final class Item {

        final long at;
        final int minutes;
        final boolean study;
        final String title;
        final LocalDate day;
        final LocalTime time;

        Item(JSONObject one) {
            at = one.optLong("at");
            minutes = one.optInt("minutes");
            study = one.optString("kind").equals("study");
            title = one.optString("title");
            day = data(at);
            time = Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()).toLocalTime();
        }

        /** Uma tarefa só com a data vale até 23:59, como no resto do Taskfy. */
        boolean diaInteiro() {
            return !study && time.getHour() == 23 && time.getMinute() == 59;
        }

        long fim() {
            return at + (study ? minutes : 1) * MINUTO;
        }

        String pagina() {
            return study ? "cronograma" : "tarefas";
        }
    }

    private static LocalDate data(long at) {
        return Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()).toLocalDate();
    }

    /** O que está aberto. Entre a página e o computador vale a versão mais nova, como em Lembretes.escolher. */
    private List<Item> itens(LocalDate today) {
        Map<String, JSONObject> all = new HashMap<>();
        for (JSONObject one : lista(foto.optJSONArray("items"))) all.put(one.optString("id"), one);
        String clock = foto.optString("clock");
        for (JSONObject one : lista(avisos.optJSONArray("items"))) {
            String version = one.optString("version");
            JSONObject same = all.get(one.optString("id"));
            boolean newer = same != null ? version.compareTo(same.optString("version")) > 0 : version.length() > 18 && version.substring(0, 18).compareTo(clock) > 0;
            if (newer) all.put(one.optString("id"), one);
        }
        List<Item> found = new ArrayList<>();
        for (JSONObject one : all.values()) {
            if (one.optLong("at") <= 0 || !one.optString("kind").matches("task|study")) continue;
            Item item = new Item(one);
            // Um estudo de outro dia que não foi feito não se acumula como atrasado.
            if (!item.study || !item.day.isBefore(today)) found.add(item);
        }
        found.sort(Comparator.<Item>comparingLong((item) -> item.at).thenComparing((item) -> item.title));
        return found;
    }

    Dia dia(long now) {
        Dia found = new Dia();
        LocalDate today = data(now);
        if (!foto.has("since")) {
            found.frase = "Abra o Taskfy uma vez para ver o seu dia aqui.";
            return found;
        }
        List<Item> ahead = new ArrayList<>(), passed = new ArrayList<>(), late = new ArrayList<>(), next = new ArrayList<>();
        for (Item item : itens(today)) {
            if (item.day.isAfter(today)) next.add(item);
            else if (item.day.isBefore(today)) late.add(0, item);
            else (item.fim() > now ? ahead : passed).add(item);
        }
        int count = ahead.size() + passed.size();
        found.resumo = (count == 0 ? "Nada para hoje" : count + " para hoje") + (late.isEmpty() ? "" : ", " + late.size() + (late.size() == 1 ? " atrasada" : " atrasadas"));
        // O que ainda vem primeiro, depois o que ficou para trás.
        List<Item> all = new ArrayList<>(ahead);
        all.addAll(passed);
        all.addAll(late);
        if (all.isEmpty() && !next.isEmpty()) all.add(next.get(0));
        if (all.isEmpty()) {
            boolean old = data(foto.optLong("since")).plusDays(DIAS).isBefore(today.plusDays(1));
            found.frase = old ? "Faz tempo que você não abre o Taskfy. Toque para atualizar." : "Nada com prazo pela frente. Toque para planejar.";
            return found;
        }
        Item first = all.remove(0);
        found.agora = new Linha(quando(first, today, now), first.title, first.pagina(), atrasada(first, now));
        for (Item item : all) {
            String hour = item.day.isBefore(today) ? DateTimeFormatter.ofPattern("dd/MM").format(item.day) : item.diaInteiro() ? "Hoje" : HORA.format(item.time);
            found.linhas.add(new Linha(hour, item.title, item.pagina(), atrasada(item, now)));
        }
        return found;
    }

    private static boolean atrasada(Item item, long now) {
        return !item.study && item.fim() <= now;
    }

    private static String quando(Item item, LocalDate today, long now) {
        String hour = item.diaInteiro() ? "" : ", " + HORA.format(item.time);
        String size = item.study ? ", " + duracao(item.minutes) : "";
        if (item.day.isBefore(today)) return "Atrasada, " + DateTimeFormatter.ofPattern("dd/MM").format(item.day);
        if (item.day.isAfter(today)) {
            long days = item.day.toEpochDay() - today.toEpochDay();
            DayOfWeek week = item.day.getDayOfWeek();
            return (days == 1 ? "Amanhã" : days < 7 ? SEMANA[week.getValue() - 1] : DateTimeFormatter.ofPattern("dd/MM").format(item.day)) + hour + size;
        }
        if (atrasada(item, now)) return "Atrasada" + hour;
        if (item.diaInteiro()) return "Para hoje";
        if (item.fim() <= now) return "Faltou" + hour + size;
        return (item.at <= now ? "Agora" : "A seguir") + hour + size;
    }

    private static String duracao(int minutes) {
        int hours = minutes / 60;
        if (hours > 0 && minutes % 60 > 0) return hours + "h " + minutes % 60 + "min";
        return hours > 0 ? hours + "h" : minutes + "min";
    }

    // Os foguinhos

    /** As sequências de hoje, com a que pode apagar na frente. Vazio: a página não conhece este dia. */
    List<Fogo> fogos(long now) {
        List<Fogo> found = new ArrayList<>();
        String today = data(now).toString();
        for (JSONObject day : lista(foto.optJSONArray("fires"))) {
            if (!day.optString("day").equals(today)) continue;
            boolean kept = feitoNoComputador(data(now));
            for (JSONObject one : lista(day.optJSONArray("list"))) {
                int count = one.optInt("count");
                String state = one.optString("today");
                if (kept && count > 1 && state.equals("due")) state = "kept";
                String text = switch (state) {
                    case "done" -> "Feito hoje";
                    case "due" -> count > 0 ? "Falta hoje" : "Comece hoje";
                    case "owed" -> "Falta compensar";
                    default -> count > 0 ? "Em dia" : "Sem dias ainda";
                };
                found.add(new Fogo(one.optString("title"), count, state, text));
            }
        }
        found.sort(Comparator.<Fogo>comparingInt((one) -> one.estado.equals("due") && one.dias > 0 ? 0 : 1).thenComparingInt((one) -> -one.dias));
        return found;
    }

    /** A página conhece este dia, e a pessoa ainda não tem nenhuma sequência. */
    boolean semSequencias(long now) {
        for (JSONObject day : lista(foto.optJSONArray("fires"))) if (day.optString("day").equals(data(now).toString())) return true;
        return false;
    }

    /** O computador já falou depois da página, e nenhum foguinho falta hoje. Quantos dias deu, só a página sabe. */
    private boolean feitoNoComputador(LocalDate today) {
        JSONObject marks = avisos.optJSONObject("marks");
        if (marks == null || marks.length() == 0) return false;
        for (JSONObject fire : lista(avisos.optJSONArray("fires"))) if (data(fire.optLong("at")).equals(today)) return false;
        return true;
    }

    /** Quando o desenho muda sozinho: algo começa, algo acaba ou o dia vira. */
    long proximo(long now) {
        LocalDate today = data(now);
        long next = today.plusDays(1).atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli();
        for (Item item : itens(today)) for (long when : new long[] { item.at, item.fim() }) if (when > now && when < next) next = when;
        return next;
    }
}
