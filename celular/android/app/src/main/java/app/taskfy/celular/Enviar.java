package app.taskfy.celular;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.util.Arrays;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Manda um arquivo a um computador do grupo, em pedaços. Quem recebe diz de onde continuar. */
final class Enviar {

    interface Pedido {
        /** Envia um pedaço e devolve a resposta em JSON. */
        String em(long posicao, byte[] pedaco) throws IOException;
    }

    private static final int PEDACO = 4 * 1024 * 1024;
    private static final Pattern POSICAO = Pattern.compile("\"position\":\\s*(\\d{1,18})\\b");

    private Enviar() {}

    static void enviar(File file, Pedido pedido, Baixar.Andamento progress) throws IOException {
        try (RandomAccessFile input = new RandomAccessFile(file, "r")) {
            long total = input.length();
            long position = posicao(pedido.em(0, new byte[0]));
            byte[] buffer = new byte[PEDACO];
            while (position < total) {
                input.seek(position);
                int count = input.read(buffer, 0, (int) Math.min(PEDACO, total - position));
                if (count < 0) throw new IOException("O arquivo mudou durante o envio.");
                long next = posicao(pedido.em(position, Arrays.copyOf(buffer, count)));
                if (next <= position) throw new IOException("O computador não guardou o arquivo. Tente de novo.");
                position = next;
                progress.chegou(position);
            }
        }
    }

    private static long posicao(String answer) throws IOException {
        Matcher found = POSICAO.matcher(answer);
        if (!found.find()) throw new IOException("O computador enviou uma resposta inválida.");
        return Long.parseLong(found.group(1));
    }
}
