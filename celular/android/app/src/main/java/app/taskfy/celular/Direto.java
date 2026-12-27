package app.taskfy.celular;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.HttpsURLConnection;

/**
 * A resposta de outro aparelho entregue à página em bytes: dois com o número da resposta e depois o corpo. O pedido só
 * sai na primeira leitura, porque o WebView espera parado enquanto uma resposta é montada.
 */
final class Direto extends InputStream {

    interface Abrir {
        HttpsURLConnection abrir() throws IOException;
    }

    static final int SEM_REDE = 599;
    private static final int MAIOR = 64_000_000;

    private final Abrir abrir;
    private InputStream pronto;

    Direto(Abrir abrir) {
        this.abrir = abrir;
    }

    private InputStream pronto() {
        if (pronto != null) return pronto;
        int status = SEM_REDE;
        byte[] body = {};
        HttpsURLConnection connection = null;
        try {
            connection = abrir.abrir();
            // Lida até o fim, a conexão serve ao próximo pedido.
            try (InputStream input = Conexao.corpo(connection)) {
                ByteArrayOutputStream output = new ByteArrayOutputStream();
                byte[] buffer = new byte[64 * 1024];
                for (int count; (count = input.read(buffer)) >= 0; ) {
                    output.write(buffer, 0, count);
                    if (output.size() > MAIOR) throw new IOException("A resposta é grande demais.");
                }
                body = output.toByteArray();
            }
            status = connection.getResponseCode();
        } catch (IOException error) {
            if (connection != null) connection.disconnect();
            body = ("{\"error\":\"" + Conexao.SEM_RESPOSTA + "\"}").getBytes(StandardCharsets.UTF_8);
        }
        byte[] whole = new byte[body.length + 2];
        whole[0] = (byte) (status >> 8);
        whole[1] = (byte) status;
        System.arraycopy(body, 0, whole, 2, body.length);
        return pronto = new ByteArrayInputStream(whole);
    }

    @Override
    public int read() throws IOException {
        return pronto().read();
    }

    @Override
    public int read(byte[] buffer, int offset, int length) throws IOException {
        return pronto().read(buffer, offset, length);
    }
}
