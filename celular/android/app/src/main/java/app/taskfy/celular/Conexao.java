package app.taskfy.celular;

import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Consumer;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** Pedidos a outro aparelho do grupo. Sem código do Android, para os testes rodarem no computador. */
final class Conexao {

    static final String SEM_RESPOSTA = "O outro aparelho não respondeu.";

    private Conexao() {}

    /** Aceita um certificado só, pela impressão digital. Sem ela, apenas anota qual apareceu e recusa. */
    private static final class Guarda implements X509TrustManager {

        private final String esperada;
        volatile String vista;

        Guarda(String esperada) {
            this.esperada = esperada;
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
            try {
                vista = hex(MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));
            } catch (java.security.NoSuchAlgorithmException error) {
                throw new CertificateException(error);
            }
            if (!vista.equals(esperada)) throw new CertificateException("impressão digital diferente");
        }

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
            throw new CertificateException("não atende pedidos");
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }

    static String hex(byte[] bytes) {
        StringBuilder text = new StringBuilder();
        for (byte value : bytes) text.append(String.format(java.util.Locale.ROOT, "%02x", value));
        return text.toString();
    }

    /** Uma conexão parada é fechada pelo computador depois de 30 segundos. Antes disso ela serve de novo. */
    private static final long REUSO_MS = 20_000;
    private static final int ESPERA_MS = 30_000;

    private static final class Guardada {

        Guarda guarda;
        SSLSocketFactory fabrica;
        long uso;
        int pedidos;
    }

    private static final Map<String, Guardada> conhecidas = new HashMap<>();

    /** O sistema reaproveita uma conexão quando a fábrica é a mesma. Abrir outra custa três idas e voltas na rede. */
    private static synchronized Guardada conhecida(String address, int port, String fingerprint) throws GeneralSecurityException {
        String key = address + "|" + port + "|" + fingerprint;
        Guardada known = conhecidas.get(key);
        long now = System.nanoTime() / 1_000_000;
        if (known == null || now - known.uso > REUSO_MS) {
            known = new Guardada();
            known.guarda = new Guarda(fingerprint);
            known.fabrica = fabrica(known.guarda);
            conhecidas.put(key, known);
        }
        known.uso = now;
        known.pedidos++;
        return known;
    }

    /** O tempo parada conta a partir da resposta, que pode ter demorado. */
    private static synchronized void usada(Guardada known) {
        known.uso = System.nanoTime() / 1_000_000;
    }

    /** Devolve se ela já tinha servido antes. */
    private static synchronized boolean esquecer(String address, int port, String fingerprint, Guardada known) {
        conhecidas.remove(address + "|" + port + "|" + fingerprint, known);
        return known.pedidos > 1;
    }

    private static SSLSocketFactory fabrica(Guarda guarda) throws GeneralSecurityException {
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, new TrustManager[] { guarda }, new SecureRandom());
        return context.getSocketFactory();
    }

    /** O nome não prova nada numa rede de casa. Quem prova é a impressão digital, conferida pela Guarda. */
    private static final HostnameVerifier QUALQUER_NOME = (name, session) -> true;

    private static HttpsURLConnection preparar(String address, int port, String path, SSLSocketFactory fabrica, int espera) throws IOException {
        if (!address.matches("[0-9a-zA-Z.:-]{1,253}") || !path.startsWith("/")) throw new IOException("Endereço inválido.");
        String host = address.contains(":") ? "[" + address + "]" : address;
        HttpsURLConnection connection = (HttpsURLConnection) new URL("https://" + host + ":" + port + path).openConnection();
        connection.setSSLSocketFactory(fabrica);
        connection.setHostnameVerifier(QUALQUER_NOME);
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(espera);
        connection.setUseCaches(false);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("Accept-Encoding", "identity");
        return connection;
    }

    /** A impressão digital do certificado de quem atende. Nenhum pedido chega a ser enviado. */
    static String ver(String address, int port) throws IOException {
        Guarda guarda = new Guarda(null);
        HttpsURLConnection connection;
        try {
            connection = preparar(address, port, "/", fabrica(guarda), ESPERA_MS);
        } catch (GeneralSecurityException error) {
            throw new IOException(error);
        }
        try {
            connection.connect();
        } catch (IOException expected) {
            if (guarda.vista == null) throw new IOException(SEM_RESPOSTA, expected);
        } finally {
            connection.disconnect();
        }
        return guarda.vista;
    }

    /**
     * Envia o pedido depois de conferir o certificado. Quem lê a resposta até o fim deixa a conexão para o próximo
     * pedido. Quem para no meio fecha com disconnect().
     */
    static HttpsURLConnection abrir(
        String address,
        int port,
        String fingerprint,
        String method,
        String path,
        Map<String, String> headers,
        byte[] body
    ) throws IOException {
        return abrir(address, port, fingerprint, method, path, headers, body, ESPERA_MS, (connection) -> {});
    }

    /** `espera` é quanto a resposta pode demorar, em milissegundos. `aberta` recebe a conexão antes disso. */
    static HttpsURLConnection abrir(
        String address,
        int port,
        String fingerprint,
        String method,
        String path,
        Map<String, String> headers,
        byte[] body,
        int espera,
        Consumer<HttpsURLConnection> aberta
    ) throws IOException {
        if (fingerprint == null || !fingerprint.matches("[0-9a-f]{64}")) throw new IOException("Falta a identidade do aparelho.");
        Guardada known;
        try {
            known = conhecida(address, port, fingerprint);
        } catch (GeneralSecurityException error) {
            throw new IOException(error);
        }
        Guarda guarda = known.guarda;
        HttpsURLConnection connection = preparar(address, port, path, known.fabrica, espera);
        aberta.accept(connection);
        try {
            connection.setRequestMethod(method);
            for (Map.Entry<String, String> header : headers.entrySet()) {
                connection.setRequestProperty(header.getKey(), header.getValue());
            }
            if (body != null) {
                connection.setDoOutput(true);
                // Com o tamanho fixo, o Android não repete sozinho um pedido que já foi enviado.
                connection.setFixedLengthStreamingMode(body.length);
                connection.getOutputStream().write(body);
                connection.getOutputStream().close();
            }
            connection.getResponseCode();
            usada(known);
            return connection;
        } catch (IOException error) {
            connection.disconnect();
            boolean repetir = esquecer(address, port, fingerprint, known) && body == null;
            // A conexão guardada podia ter morrido. Só uma leitura se repete sozinha.
            if (repetir) return abrir(address, port, fingerprint, method, path, headers, null, espera, aberta);
            boolean outro = guarda.vista != null && !guarda.vista.equals(fingerprint);
            throw new IOException(outro ? "Outro aparelho respondeu neste endereço." : SEM_RESPOSTA, error);
        }
    }

    static InputStream corpo(HttpsURLConnection connection) throws IOException {
        InputStream stream = connection.getResponseCode() >= 400 ? connection.getErrorStream() : connection.getInputStream();
        return stream == null ? new java.io.ByteArrayInputStream(new byte[0]) : stream;
    }
}
