package app.taskfy.celular;

import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;

/**
 * Um arquivo de outro aparelho lido aos poucos. O WebView pede um trecho com available() e skip(), então nada é
 * aberto antes da primeira leitura, e pular é só começar mais adiante. Se a rede cair no meio, tenta de novo uma vez.
 */
final class Fluxo extends InputStream {

    interface Abrir {
        InputStream em(long posicao) throws IOException;
    }

    private final Abrir abrir;
    private final long total;
    private long posicao;
    private InputStream aberto;
    private boolean fechado;

    Fluxo(long total, Abrir abrir) {
        this.total = total;
        this.abrir = abrir;
    }

    @Override
    public int available() {
        return (int) Math.min(total - posicao, Integer.MAX_VALUE);
    }

    @Override
    public long skip(long amount) throws IOException {
        long passed = Math.max(0, Math.min(amount, total - posicao));
        if (passed > 0) soltar();
        posicao += passed;
        return passed;
    }

    @Override
    public int read() throws IOException {
        byte[] one = new byte[1];
        return read(one, 0, 1) < 0 ? -1 : one[0] & 0xff;
    }

    @Override
    public int read(byte[] buffer, int offset, int length) throws IOException {
        if (length == 0) return 0;
        if (posicao >= total) return -1;
        for (int tentativa = 0; ; tentativa++) {
            try {
                if (fechado) throw new IOException("fechado");
                if (aberto == null) aberto = abrir.em(posicao);
                int count = aberto.read(buffer, offset, (int) Math.min(length, total - posicao));
                if (count < 0) throw new EOFException();
                posicao += count;
                return count;
            } catch (IOException error) {
                soltar();
                if (fechado || tentativa > 0) throw error;
            }
        }
    }

    private void soltar() {
        InputStream old = aberto;
        aberto = null;
        try {
            if (old != null) old.close();
        } catch (IOException ignored) {
            // Já estava fechado.
        }
    }

    @Override
    public void close() {
        fechado = true;
        soltar();
    }
}
