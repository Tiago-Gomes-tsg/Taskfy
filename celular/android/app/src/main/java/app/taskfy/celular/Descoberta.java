package app.taskfy.celular;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.SystemClock;
import com.getcapacitor.JSObject;
import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;
import org.json.JSONException;
import org.json.JSONObject;

/** Pergunta quem está na rede. A resposta só traz nome, número e porta. */
final class Descoberta {

    private static final int PORTA = 47811;

    private Descoberta() {}

    private static final int MAIS = 64;

    /** O mesmo aparelho pode aparecer mais de uma vez: qualquer um na rede pode responder com o número dele. */
    static Collection<JSObject> procurar(Context context) throws IOException {
        Map<String, JSObject> found = new LinkedHashMap<>();
        byte[] question = "taskfy-quem-esta-ai-1".getBytes(StandardCharsets.US_ASCII);
        Network network = redeLocal(context);
        if (network == null) return found.values();
        try (DatagramSocket socket = new DatagramSocket(null)) {
            socket.setBroadcast(true);
            socket.setSoTimeout(200);
            network.bindSocket(socket);
            socket.bind(new InetSocketAddress(0));
            socket.send(new DatagramPacket(question, question.length, transmissao(context, network), PORTA));
            byte[] buffer = new byte[2048];
            for (long limit = SystemClock.elapsedRealtime() + 1200; SystemClock.elapsedRealtime() < limit; ) {
                DatagramPacket answer = new DatagramPacket(buffer, buffer.length);
                try {
                    socket.receive(answer);
                    JSONObject device = new JSONObject(new String(buffer, 0, answer.getLength(), StandardCharsets.UTF_8));
                    String id = device.getString("id");
                    if (!id.matches("[0-9a-f]{32}")) continue;
                    if (found.size() >= MAIS) break;
                    found.put(
                        id + "|" + answer.getAddress().getHostAddress() + "|" + device.getInt("port"),
                        new JSObject()
                            .put("id", id)
                            .put("name", device.getString("name"))
                            .put("port", device.getInt("port"))
                            .put("address", answer.getAddress().getHostAddress())
                    );
                } catch (SocketTimeoutException | JSONException ignored) {
                    // Ninguém respondeu ainda, ou outro programa respondeu.
                }
            }
        }
        return found.values();
    }

    /** O Wi-Fi ou o cabo, mesmo com uma VPN ligada ou quando a internet vem dos dados móveis. */
    @SuppressWarnings("deprecation")
    private static Network redeLocal(Context context) {
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        for (Network network : manager.getAllNetworks()) {
            NetworkCapabilities able = manager.getNetworkCapabilities(network);
            if (able == null || able.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) continue;
            if (able.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || able.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) return network;
        }
        return null;
    }

    /** O endereço que alcança todos na rede do Wi-Fi. Alguns roteadores não repassam 255.255.255.255. */
    private static InetAddress transmissao(Context context, Network network) throws IOException {
        LinkProperties link = context.getSystemService(ConnectivityManager.class).getLinkProperties(network);
        if (link != null) {
            for (LinkAddress item : link.getLinkAddresses()) {
                int prefix = item.getPrefixLength();
                if (!(item.getAddress() instanceof Inet4Address) || prefix < 8 || prefix > 30) continue;
                byte[] bytes = item.getAddress().getAddress();
                for (int bit = prefix; bit < 32; bit++) bytes[bit / 8] |= (byte) (0x80 >> (bit % 8));
                return InetAddress.getByAddress(bytes);
            }
        }
        return InetAddress.getByName("255.255.255.255");
    }
}
