package app.taskfy.celular;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Reconhece o que não deve viajar sozinho entre os aparelhos: códigos, senhas, cartões e chaves. As regras são as
 * de taskfy/core/private_text.py, e testes/segredos.json confere as duas.
 */
final class Segredos {

    private static final int SEM_CAIXA = Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE;
    private static final Pattern PALAVRAS = Pattern.compile(
        "c[oó]digo|\\bcode\\b|verifica|\\btoken\\b|\\botp\\b|\\bsenha\\b|password|passcode|\\bpin\\b|\\b2fa\\b|autentica|authentic" +
            "|one[- ]time|uso [uú]nico|\\bclave\\b",
        SEM_CAIXA
    );
    private static final Pattern NUMERO = Pattern.compile("(?<![\\d,.])(?:\\d{4,8}|\\d{3}[ -]\\d{3})(?![\\d,]|\\.\\d)");
    private static final Pattern MISTO = Pattern.compile(
        "(?iu:c[oó]digo|\\bcode\\b|\\btoken\\b|\\botp\\b)[^\\n]{0,25}?\\b(?=[A-Z]*\\d)(?=\\d*[A-Z])[A-Z0-9]{5,10}\\b"
    );
    private static final Pattern DITA = Pattern.compile(
        "(?:\\bsenha\\b|password|passcode)[^\\n]{0,30}?(?:\\sé\\s|\\sis\\s|[:=])\\s*\\S{4,}",
        SEM_CAIXA
    );
    private static final Pattern CHAVES = Pattern.compile(
        "-----BEGIN [A-Z ]*PRIVATE KEY|\\bsk-[\\w-]{16,}|\\bgh[pousr]_\\w{20,}|\\bgithub_pat_\\w{20,}|\\bAKIA[0-9A-Z]{16}\\b" +
            "|\\bxox[a-z]-[\\w-]{10,}|\\bAIza[\\w-]{30,}|\\beyJ[\\w-]{10,400}\\.[\\w-]{10,4000}\\.[\\w-]"
    );
    private static final Pattern CARTAO = Pattern.compile("(?<!\\d)\\d(?:[ -]?\\d){12,18}(?!\\d)");
    private static final Pattern ENDERECO = Pattern.compile(
        "[\\w.+-]+@[\\w-]+\\.[\\w.-]+|(?:[\\w-]+\\.)+[A-Za-z]{2,}(?:[/:?#]\\S*)?|[a-z][\\w+.-]*:\\S+|[A-Za-z]:\\\\.*" +
            "|~?(?:/[\\w.@+-]*)+|\\.{1,2}(?:/[\\w.@+-]*)+|\\.\\w[\\w.-]*"
    );
    /** Um endereço com uma senha dentro, como o de um banco de dados. */
    private static final Pattern ENTRADA = Pattern.compile("://[^/\\s@]{0,500}:[^/\\s@]{1,500}@");
    private static final int MAIOR_TEXTO = 100_000;
    private static final Pattern[] TIPOS = {
        Pattern.compile("[a-z]"), Pattern.compile("[A-Z]"), Pattern.compile("\\d"), Pattern.compile("[^A-Za-z0-9]"),
    };

    private Segredos() {}

    /** Uma mensagem que parece trazer um código de verificação ou uma senha. */
    static boolean temCodigo(String text) {
        if (DITA.matcher(text).find() || MISTO.matcher(text).find()) return true;
        return PALAVRAS.matcher(text).find() && NUMERO.matcher(text).find();
    }

    /** Um texto copiado que parece ser uma senha, um código, um cartão ou uma chave. */
    static boolean reservado(String given) {
        String text = given.substring(0, Math.min(given.length(), MAIOR_TEXTO)).strip();
        if (ENTRADA.matcher(text).find() || CHAVES.matcher(text).find()) return true;
        for (Matcher card = CARTAO.matcher(text); card.find(); ) if (cartao(card.group())) return true;
        if (text.length() <= 600 && temCodigo(text)) return true;
        if (text.matches("\\d{4,8}|\\d{3}[ -]\\d{3}")) return true;
        if (text.length() < 8 || text.length() > 64 || text.matches("(?s).*\\s.*") || ENDERECO.matcher(text).matches()) return false;
        int kinds = 0;
        for (Pattern kind : TIPOS) if (kind.matcher(text).find()) kinds++;
        return kinds >= 3;
    }

    /** A conta que todo número de cartão respeita. */
    private static boolean cartao(String text) {
        String digits = text.replaceAll("\\D", "");
        int total = 0;
        for (int index = 0; index < digits.length(); index++) {
            int digit = digits.charAt(digits.length() - 1 - index) - '0';
            if (index % 2 == 1) digit = digit * 2 > 9 ? digit * 2 - 9 : digit * 2;
            total += digit;
        }
        return total > 0 && total % 10 == 0;
    }
}
