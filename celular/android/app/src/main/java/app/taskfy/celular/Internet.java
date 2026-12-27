package app.taskfy.celular;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URL;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Enumeration;
import java.util.Locale;
import java.util.zip.GZIPInputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** Pedidos a sites e servidores que a pessoa adicionou. As regras são as de taskfy/integrations/catalogs/client.py. */
final class Internet {

    static final long MAIOR_LIVRO = 2L * 1024 * 1024 * 1024;

    private Internet() {}

    /** Uma senha, e o único servidor que pode recebê-la. */
    static final class Acesso {

        private final String url;
        private final String usuario;
        private final String senha;

        Acesso(String url, String usuario, String senha) {
            this.url = url;
            this.usuario = usuario;
            this.senha = senha;
        }

        String para(URL outro) throws IOException {
            URL nosso = endereco(url);
            boolean mesmaCasa = nosso.getHost().equalsIgnoreCase(outro.getHost());
            boolean mesmo = nosso.getProtocol().equals(outro.getProtocol()) && porta(nosso) == porta(outro);
            boolean melhorou = nosso.getProtocol().equals("http") && outro.getProtocol().equals("https");
            if (!mesmaCasa || !(mesmo || melhorou)) return null;
            byte[] pair = (usuario + ":" + senha).getBytes(StandardCharsets.UTF_8);
            return "Basic " + Base64.getEncoder().encodeToString(pair);
        }
    }

    private static int porta(URL url) {
        return url.getPort() < 0 ? url.getDefaultPort() : url.getPort();
    }

    static URL endereco(String text) throws IOException {
        try {
            URI uri = new URI(text.replace(" ", "%20").replace("[", "%5B").replace("]", "%5D").replace("|", "%7C").replace("\"", "%22"));
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
            if (!(scheme.equals("http") || scheme.equals("https")) || uri.getHost() == null) throw new URISyntaxException(text, "esquema");
            return new URL(uri.toASCIIString());
        } catch (URISyntaxException error) {
            throw new IOException("O endereço precisa começar com http:// ou https://.", error);
        }
    }

    /**
     * Um site da internet pode mandar o Taskfy a qualquer endereço, também com um desvio ou um nome que aponta para a
     * rede de casa. Só o computador que a pessoa escreveu, em `casa`, pode ser um particular.
     */
    private static void conferir(URL url, String casa) throws IOException {
        if (casa != null && endereco(casa).getHost().equalsIgnoreCase(url.getHost())) return;
        InetAddress[] found;
        try {
            found = InetAddress.getAllByName(url.getHost());
        } catch (UnknownHostException error) {
            return; // A conexão dirá que não achou.
        }
        for (InetAddress address : found) {
            if (particular(address)) throw new IOException("O site apontou para um endereço da sua rede, e o Taskfy não abriu.");
        }
    }

    static boolean particular(InetAddress address) {
        if (address.isAnyLocalAddress() || address.isLoopbackAddress() || address.isLinkLocalAddress() || address.isSiteLocalAddress() || address.isMulticastAddress()) return true;
        byte[] part = address.getAddress();
        int first = part[0] & 255;
        if (part.length == 16) return (first & 0xfe) == 0xfc;
        // 100.64.0.0/10 é também o Tailscale.
        return first == 0 || first >= 240 || (first == 100 && (part[1] & 0xc0) == 64);
    }

    /**
     * Abre um endereço e segue os desvios. `autorizacao` vai só ao primeiro endereço, e a senha de `acesso` só ao
     * servidor dela. `casa` é o endereço que a pessoa escolheu, quando este veio das respostas dele. Quem chama fecha com disconnect().
     */
    static HttpURLConnection abrir(String address, Acesso acesso, String autorizacao, String corpo, String trecho) throws IOException {
        return abrir(address, acesso, autorizacao, corpo, trecho, false, address);
    }

    /** Com `compactado`, o site pode responder menor. Quem chama lê com conteudo(). */
    static HttpURLConnection abrir(String address, Acesso acesso, String autorizacao, String corpo, String trecho, boolean compactado, String casa) throws IOException {
        URL url = endereco(address);
        for (int desvios = 0; desvios < 8; desvios++) {
            conferir(url, casa);
            HttpURLConnection connection = (HttpURLConnection) url.openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(15000);
            connection.setReadTimeout(30000);
            connection.setUseCaches(false);
            connection.setRequestProperty("User-Agent", "Taskfy/celular");
            connection.setRequestProperty("Accept-Encoding", compactado ? "gzip" : "identity");
            if (trecho != null) connection.setRequestProperty("Range", trecho);
            String senha = acesso == null ? null : acesso.para(url);
            if (senha != null) connection.setRequestProperty("Authorization", senha);
            if (desvios == 0 && autorizacao != null) connection.setRequestProperty("Authorization", autorizacao);
            int code;
            try {
                if (desvios == 0 && corpo != null) {
                    byte[] bytes = corpo.getBytes(StandardCharsets.UTF_8);
                    connection.setDoOutput(true);
                    connection.setRequestProperty("Content-Type", "application/json");
                    connection.setFixedLengthStreamingMode(bytes.length);
                    connection.getOutputStream().write(bytes);
                    connection.getOutputStream().close();
                }
                code = connection.getResponseCode();
            } catch (SocketTimeoutException error) {
                connection.disconnect();
                throw new IOException("O site demorou demais para responder.", error);
            } catch (IOException error) {
                connection.disconnect();
                throw new IOException("Não foi possível conectar ao site. Confira o endereço e a internet.", error);
            }
            String next = connection.getHeaderField("Location");
            if (code >= 300 && code < 400 && next != null) {
                connection.disconnect();
                url = endereco(new URL(url, next).toString());
                continue;
            }
            if (code >= 200 && code < 300) return connection;
            connection.disconnect();
            throw new IOException(problema(code));
        }
        throw new IOException("O site desvia de um endereço para outro sem parar.");
    }

    static InputStream conteudo(HttpURLConnection connection) throws IOException {
        InputStream input = connection.getInputStream();
        return "gzip".equalsIgnoreCase(connection.getContentEncoding()) ? new GZIPInputStream(input) : input;
    }

    private static String problema(int code) {
        if (code == 401 || code == 403) return "O site recusou o acesso. Confira o usuário e a senha.";
        if (code == 404) return "O site não encontrou esta página.";
        if (code == 429) return "O site pediu para esperar um pouco. Tente de novo em alguns minutos.";
        return "O site respondeu com um erro (" + code + ").";
    }

    /** O tamanho de um vídeo em um servidor que entrega trechos, ou -1 se ele só entrega tudo de uma vez. */
    static long tamanho(HttpURLConnection connection) throws IOException {
        String range = connection.getHeaderField("Content-Range");
        if (connection.getResponseCode() != 206 || range == null || !range.matches("bytes .*/\\d+")) return -1;
        return Long.parseLong(range.substring(range.lastIndexOf('/') + 1));
    }

    /** Alguns sites entregam o PDF dentro de um ZIP. Troca o arquivo pelo PDF que está nele. */
    static void tirarPdf(File file) throws IOException {
        try (FileInputStream input = new FileInputStream(file)) {
            if (input.read() != 'P' || input.read() != 'K') return;
        }
        File unpacked = new File(file.getPath() + ".pdf");
        try {
            try (ZipFile zip = new ZipFile(file)) {
                ZipEntry found = null;
                for (Enumeration<? extends ZipEntry> all = zip.entries(); all.hasMoreElements(); ) {
                    ZipEntry entry = all.nextElement();
                    if (!entry.getName().toLowerCase(Locale.ROOT).endsWith(".pdf")) continue;
                    if (found != null) throw new IOException("O arquivo baixado tem mais de um PDF.");
                    found = entry;
                }
                if (found == null) throw new IOException("O arquivo baixado não tem um PDF que o Taskfy consiga abrir.");
                try (InputStream input = zip.getInputStream(found)) {
                    Baixar.gravar(input, unpacked, MAIOR_LIVRO, null);
                }
            }
            if (!unpacked.renameTo(file) && !(file.delete() && unpacked.renameTo(file))) {
                throw new IOException("Não consegui guardar o arquivo.");
            }
        } finally {
            unpacked.delete();
        }
    }
}
