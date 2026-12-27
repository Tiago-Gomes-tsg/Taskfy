package app.taskfy.celular;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;

/** Espera o navegador voltar de um site em que a pessoa entrou. Só este aparelho alcança o endereço. */
final class Volta implements AutoCloseable {

    private static final int DURACAO = 5 * 60 * 1000;

    private final ServerSocket servidor;

    Volta(int porta) throws IOException {
        InetAddress aqui = InetAddress.getByAddress(new byte[] { 127, 0, 0, 1 });
        ServerSocket aberto;
        try {
            aberto = new ServerSocket(porta, 8, aqui);
        } catch (IOException ocupada) {
            aberto = new ServerSocket(0, 8, aqui);
        }
        servidor = aberto;
    }

    int porta() {
        return servidor.getLocalPort();
    }

    /** O código que o site mandou, ou vazio se a pessoa não aceitou. Outra página do navegador também pode chamar o endereço, então o estado é conferido. */
    String esperar(String estado) throws IOException {
        long fim = System.nanoTime() / 1_000_000 + DURACAO;
        while (true) {
            long falta = fim - System.nanoTime() / 1_000_000;
            if (falta <= 0) throw new IOException("O acesso não foi aceito a tempo. Tente de novo.");
            servidor.setSoTimeout((int) falta);
            Socket pedido;
            try {
                pedido = servidor.accept();
            } catch (SocketTimeoutException error) {
                continue;
            } catch (IOException error) {
                throw new IOException("A conexão foi cancelada.", error);
            }
            try (Socket socket = pedido) {
                String linha = linha(socket);
                Map<String, String> campos = campos(linha);
                boolean certo = campos != null && MessageDigest.isEqual(estado.getBytes(StandardCharsets.UTF_8), campos.getOrDefault("state", "").getBytes(StandardCharsets.UTF_8));
                String codigo = certo ? campos.getOrDefault("code", "") : "";
                responder(socket, certo, !certo ? "Página não encontrada." : codigo.isEmpty() ? "O acesso não foi aceito. Volte ao Taskfy." : "Pronto. Pode voltar ao Taskfy.");
                if (certo) return codigo;
            } catch (IOException | IllegalArgumentException error) {
                // Um pedido quebrado não encerra a espera.
            }
        }
    }

    /** A primeira linha do pedido, sem deixar que ele demore ou cresça sem fim. */
    private static String linha(Socket socket) throws IOException {
        long fim = System.nanoTime() / 1_000_000 + 5000;
        StringBuilder text = new StringBuilder();
        InputStream input = socket.getInputStream();
        while (text.length() < 8192) {
            int falta = (int) (fim - System.nanoTime() / 1_000_000);
            if (falta <= 0) return null;
            socket.setSoTimeout(falta);
            int next = input.read();
            if (next < 0 || next == '\n') return text.toString().trim();
            text.append((char) next);
        }
        return null;
    }

    private static Map<String, String> campos(String linha) throws IOException {
        if (linha == null || !linha.startsWith("GET /callback?")) return null;
        Map<String, String> found = new HashMap<>();
        for (String par : linha.split(" ")[1].substring("/callback?".length()).split("&")) {
            int igual = par.indexOf('=');
            if (igual > 0) found.put(par.substring(0, igual), URLDecoder.decode(par.substring(igual + 1), "UTF-8"));
        }
        return found;
    }

    private static void responder(Socket socket, boolean certo, String texto) throws IOException {
        byte[] page = ("<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\"><title>Taskfy</title>"
            + "<body style=\"font:20px sans-serif;margin:3rem 1.5rem\">" + texto + "</body></html>").getBytes(StandardCharsets.UTF_8);
        OutputStream output = socket.getOutputStream();
        output.write(("HTTP/1.1 " + (certo ? "200 OK" : "404 Not Found") + "\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: " + page.length
            + "\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        output.write(page);
        output.flush();
    }

    @Override
    public void close() throws IOException {
        servidor.close();
    }
}
