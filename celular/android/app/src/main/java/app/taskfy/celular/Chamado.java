package app.taskfy.celular;

import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Quando "Irmã Olho" é uma chamada, e quando há som para ouvir. As regras são as de taskfy/integrations/speech/ear.py,
 * e um teste compara os dois. Sem código do Android, para os testes rodarem no computador.
 */
final class Chamado {

    static final int PASSO = 1600; // Amostras olhadas de cada vez: um décimo de segundo.
    static final String FRASE = "irmã olho";
    private static final String PERTO = "irm";
    private static final int POUCA = 15; // Por cento.
    static final int ESPERA = 4; // Passos ouvidos depois das duas palavras, porque "olho" ainda pode virar "olhou".
    static final String[] PALAVRAS = {
        "irmã olho", "ei irmã olho", "oi irmã olho", "irmã", "olho", "irmão", "irmãos", "olha", "olhou", "olhava",
        "olhar", "olhos", "minha irmã", "minha irmã olhou", "irmã olha", "irmã olhou", "irmã o", "a irmã", "o olho",
        "meu irmão", "hoje", "irmã hoje", "clima", "lima", "firma", "firme", "firma o olho", "forma", "turma", "uma",
        "manhã", "amanhã", "imã", "molho", "folho", "filho", "velho", "de", "da", "do", "que", "a", "o", "e", "no",
        "ei", "oi", "olá", "[unk]",
    };
    private static final Set<String> CUMPRIMENTOS = Set.of("ei", "oi", "olá", "e", "é");
    private static final double CERTEZA = 0.6;
    private static final double JUNTAS = 0.25;
    private static final double SEPARADA = 0.2;

    private Chamado() {}

    static String gramatica() {
        return new JSONArray(List.of(PALAVRAS)).toString();
    }

    /** Recebe a resposta do Vosk, com `result`: uma lista de `word`, `start`, `end` e `conf`. */
    static boolean chamou(String answer) {
        try {
            JSONArray words = new JSONObject(answer).optJSONArray("result");
            if (words == null) return false;
            for (int i = 0; i + 1 < words.length(); i++) {
                JSONObject first = words.getJSONObject(i);
                JSONObject second = words.getJSONObject(i + 1);
                if (!first.getString("word").equals("irmã") || !second.getString("word").equals("olho")) continue;
                if (second.getDouble("start") - first.getDouble("end") > JUNTAS) continue;
                if (Math.min(first.getDouble("conf"), second.getDouble("conf")) < CERTEZA) continue;
                int at = i;
                if (at > 0 && CUMPRIMENTOS.contains(words.getJSONObject(at - 1).getString("word"))) at--;
                if (at > 0 && words.getJSONObject(at).getDouble("start") - words.getJSONObject(at - 1).getDouble("end") < SEPARADA) continue;
                return true;
            }
        } catch (JSONException error) {
            return false;
        }
        return false;
    }

    static boolean parece(String answer) {
        try {
            return new JSONObject(answer).optString("partial").contains(FRASE);
        } catch (JSONException error) {
            return false;
        }
    }

    /** Se o que foi ouvido até agora ainda pode virar a chamada. */
    static boolean perto(String answer) {
        try {
            return new JSONObject(answer).optString("partial").contains(PERTO);
        } catch (JSONException error) {
            return false;
        }
    }

    /** Só deixa passar o começo de um som, para o silêncio, um ventilador ou uma conversa longa quase não gastarem. */
    static final class Portao {

        private static final double PISO = 60;
        private static final double ACIMA = 1.8;
        private static final double SOBE = 1.003;
        private static final int DEPOIS = 6;
        private static final int ANTES = 4;
        // A chamada só vale depois de uma pausa, então o detector descansa até a próxima.
        private static final int PRIMEIROS = 20;
        private static final int MAIOR = 40;
        private static final double PAUSA = 0.08;
        private static final double SALTO = 4.0;

        private double ruido = -1;
        private double costume;
        private int faltam;
        private int ouvidos;
        private boolean pausou = true;
        private boolean basta;
        private final Deque<short[]> antes = new ArrayDeque<>();

        /** Os passos para ouvir agora. Vazio é nada para ouvir, e nulo é a hora de concluir. */
        List<short[]> passar(short[] step, boolean perto) {
            double sum = 0;
            int count = 0;
            for (int i = 0; i < step.length; i += 4, count++) sum += (double) step[i] * step[i];
            double loud = Math.sqrt(sum / Math.max(1, count));
            ruido = ruido < 0 ? loud : Math.min(loud, Math.max(1, ruido) * SOBE);
            if (loud < Math.max(PISO, ruido * ACIMA)) {
                pausou = true;
                basta = false;
                if (faltam > 0) return --faltam > 0 ? List.of(step) : null;
                guardar(step);
                return List.of();
            }
            if (loud < costume * PAUSA) pausou = true;
            else if (pausou || loud > costume * SALTO) {
                pausou = basta = false;
                ouvidos = 0;
                costume = loud;
            }
            costume += (loud - costume) * 0.1;
            if (basta) {
                guardar(step);
                return List.of();
            }
            if (++ouvidos > (perto ? MAIOR : PRIMEIROS)) {
                basta = true;
                faltam = 0;
                return null;
            }
            List<short[]> steps = new ArrayList<>();
            if (faltam == 0) steps.addAll(antes);
            steps.add(step);
            faltam = DEPOIS;
            antes.clear();
            return steps;
        }

        private void guardar(short[] step) {
            antes.add(step);
            if (antes.size() > ANTES) antes.remove();
        }
    }

    /** Quando o microfone descansa. Devolve o motivo, ou vazio para ouvir. */
    static String descanso(String quando, boolean tela, boolean tomada, boolean economia, int bateria) {
        if (tomada) return "";
        if (economia && !quando.equals("sempre")) return "Economia de bateria ligada";
        if (bateria >= 0 && bateria <= POUCA) return "Bateria fraca";
        if (quando.equals("tomada")) return "Só ouve carregando";
        if (!tela && !quando.equals("sempre")) return "Tela apagada";
        return "";
    }
}
