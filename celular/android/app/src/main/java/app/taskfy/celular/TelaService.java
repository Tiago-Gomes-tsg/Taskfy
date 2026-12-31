package app.taskfy.celular;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.graphics.drawable.Icon;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.util.DisplayMetrics;
import android.view.Display;
import androidx.core.app.ServiceCompat;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Mostra a tela deste celular em um computador do grupo, só para ver. Começa por um toque da pessoa e pela pergunta do
 * Android, e o aviso com o botão Parar fica visível até o fim.
 */
public class TelaService extends Service {

    interface Aviso {
        void mudou(boolean ligada, String nome, String motivo);
    }

    private static final String CANAL = "tela";
    private static final String PARAR = "parar";
    private static final int FIXO = 4;
    private static final int MAIOR_LADO = 1280;
    private static final int QUALIDADE = 60;
    private static final long INTERVALO_MS = 100;
    /** O computador esquece um celular calado por 5 segundos. */
    private static final long REPETIR_MS = 2000;
    private static final long DESISTIR_MS = 15_000;

    static volatile Aviso aviso;
    /** O nome do computador que está vendo, ou vazio. */
    static volatile String vendo = "";
    static volatile String impressao = "";
    static volatile boolean mostrando;

    private final Object trava = new Object();
    private HandlerThread fila;
    private Handler mao;
    private MediaProjection projecao;
    private VirtualDisplay espelho;
    private ImageReader leitor;
    private Image nova;
    private int largura;
    private int altura;
    private Map<String, String> cabecalhos;
    private JSONObject destino;
    private String nome = "";
    private volatile boolean ligada;

    static Intent comecar(Context context, int result, Intent consent, String target) {
        return new Intent(context, TelaService.class).putExtra("result", result).putExtra("consent", consent).putExtra("target", target);
    }

    static void parar(Context context) {
        if (mostrando) context.startService(new Intent(context, TelaService.class).setAction(PARAR));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || PARAR.equals(intent.getAction())) {
            encerrar("");
            return START_NOT_STICKY;
        }
        if (ligada) return START_NOT_STICKY;
        try {
            destino = new JSONObject(intent.getStringExtra("target"));
            nome = destino.optString("name", "computador");
            cabecalhos = new HashMap<>();
            JSONObject given = destino.getJSONObject("headers");
            for (Iterator<String> names = given.keys(); names.hasNext(); ) {
                String key = names.next();
                cabecalhos.put(key, given.getString(key));
            }
            // O Android exige o aviso na tela antes da primeira imagem.
            ServiceCompat.startForeground(this, FIXO, desenhar(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
            Intent consent = intent.getParcelableExtra("consent");
            projecao = getSystemService(MediaProjectionManager.class).getMediaProjection(intent.getIntExtra("result", 0), consent);
            abrir();
        } catch (JSONException | RuntimeException error) {
            encerrar("O Android não deixou mostrar a tela.");
        }
        return START_NOT_STICKY;
    }

    private Notification desenhar() {
        NotificationChannel channel = new NotificationChannel(CANAL, "Tela deste celular no computador", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        PendingIntent stop = PendingIntent.getService(this, 6, new Intent(this, TelaService.class).setAction(PARAR), PendingIntent.FLAG_IMMUTABLE);
        Intent open = new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return new Notification.Builder(this, CANAL)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(getColor(R.color.ic_launcher_background))
            .setContentTitle(nome + " está vendo este celular")
            .setContentText("Tudo o que aparecer aqui também aparece lá.")
            .setContentIntent(PendingIntent.getActivity(this, 1, open, PendingIntent.FLAG_IMMUTABLE))
            .addAction(new Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_ligacao), "Parar", stop).build())
            .setOngoing(true)
            .setShowWhen(false)
            .build();
    }

    private void abrir() {
        ligada = true;
        vendo = nome;
        impressao = destino.optString("fingerprint");
        mostrando = true;
        fila = new HandlerThread("tela");
        fila.start();
        mao = new Handler(fila.getLooper());
        projecao.registerCallback(
            new MediaProjection.Callback() {
                @Override
                public void onStop() {
                    encerrar("");
                }

                /** Quando a pessoa escolhe mostrar um aplicativo só, o tamanho é o dele. */
                @Override
                public void onCapturedContentResize(int width, int height) {
                    medir(width, height);
                }
            },
            mao
        );
        DisplayMetrics metrics = medidas();
        synchronized (trava) {
            preparar(metrics.widthPixels, metrics.heightPixels);
            espelho = projecao.createVirtualDisplay(
                "Taskfy", largura, altura, metrics.densityDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, leitor.getSurface(), null, mao
            );
        }
        new Thread(this::enviar, "tela-envio").start();
        avisar(true, "");
    }

    private DisplayMetrics medidas() {
        DisplayMetrics metrics = new DisplayMetrics();
        getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY).getRealMetrics(metrics);
        return metrics;
    }

    @Override
    public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        DisplayMetrics metrics = medidas();
        // Desde o Android 14 é o próprio sistema que avisa o tamanho novo.
        if (android.os.Build.VERSION.SDK_INT < 34) medir(metrics.widthPixels, metrics.heightPixels);
    }

    private void medir(int width, int height) {
        synchronized (trava) {
            if (!ligada || espelho == null || width <= 0 || height <= 0) return;
            int[] before = { largura, altura };
            ImageReader old = leitor;
            Image waiting = nova;
            preparar(width, height);
            if (before[0] == largura && before[1] == altura) {
                leitor.close();
                leitor = old;
                nova = waiting;
                return;
            }
            espelho.resize(largura, altura, medidas().densityDpi);
            espelho.setSurface(leitor.getSurface());
            if (waiting != null) waiting.close();
            old.close();
        }
    }

    /** Cria quem recebe as imagens, já no tamanho em que elas viajam. */
    private void preparar(int width, int height) {
        double scale = Math.min(1, (double) MAIOR_LADO / Math.max(width, height));
        largura = Math.max(2, (int) Math.round(width * scale) & ~1);
        altura = Math.max(2, (int) Math.round(height * scale) & ~1);
        nova = null;
        leitor = ImageReader.newInstance(largura, altura, PixelFormat.RGBA_8888, 4);
        leitor.setOnImageAvailableListener(this::chegou, mao);
    }

    /** Só a imagem mais nova espera a vez. */
    private void chegou(ImageReader reader) {
        synchronized (trava) {
            if (reader != leitor) return;
            Image image = reader.acquireLatestImage();
            if (image == null) return;
            if (nova != null) nova.close();
            nova = image;
        }
    }

    private byte[] fotografar() {
        synchronized (trava) {
            if (nova == null) return null;
            try (Image image = nova) {
                nova = null;
                Image.Plane plane = image.getPlanes()[0];
                ByteBuffer pixels = plane.getBuffer();
                // As linhas podem vir com sobra no fim.
                Bitmap wide = Bitmap.createBitmap(plane.getRowStride() / plane.getPixelStride(), image.getHeight(), Bitmap.Config.ARGB_8888);
                wide.copyPixelsFromBuffer(pixels);
                Bitmap exact = wide.getWidth() == image.getWidth() ? wide : Bitmap.createBitmap(wide, 0, 0, image.getWidth(), image.getHeight());
                ByteArrayOutputStream output = new ByteArrayOutputStream();
                exact.compress(Bitmap.CompressFormat.JPEG, QUALIDADE, output);
                if (exact != wide) exact.recycle();
                wide.recycle();
                return output.toByteArray();
            }
        }
    }

    private void enviar() {
        byte[] last = null;
        long sent = 0;
        long answered = agora();
        while (ligada) {
            long start = agora();
            try {
                byte[] fresh = fotografar();
                if (fresh != null) last = fresh;
                if (last != null && (fresh != null || start - sent > REPETIR_MS)) {
                    sent = start;
                    if (!mandar(last)) {
                        encerrar(nome + " parou de ver este celular.");
                        return;
                    }
                    answered = agora();
                }
            } catch (IOException error) {
                if (agora() - answered > DESISTIR_MS) {
                    encerrar(nome + " não respondeu, e a tela deixou de ser mostrada.");
                    return;
                }
            } catch (RuntimeException error) {
                encerrar("Este celular não conseguiu mostrar a tela.");
                return;
            }
            try {
                Thread.sleep(Math.max(10, INTERVALO_MS - (agora() - start)));
            } catch (InterruptedException error) {
                return;
            }
        }
    }

    private static long agora() {
        return System.nanoTime() / 1_000_000;
    }

    /** Devolve se o computador quer continuar. */
    private boolean mandar(byte[] jpeg) throws IOException {
        HttpsURLConnection connection = Conexao.abrir(
            destino.optString("address"), destino.optInt("port"), destino.optString("fingerprint"), "POST", "/celular/tela", cabecalhos, jpeg, 10_000, (opened) -> {}
        );
        try (InputStream input = Conexao.corpo(connection)) {
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            for (int count; (count = input.read(buffer)) >= 0; ) {
                output.write(buffer, 0, count);
                if (output.size() > 100_000) return false;
            }
            if (connection.getResponseCode() >= 400) return false;
            return new JSONObject(new String(output.toByteArray(), StandardCharsets.UTF_8)).optBoolean("go");
        } catch (JSONException error) {
            return false;
        }
    }

    private void encerrar(String reason) {
        boolean was;
        synchronized (trava) {
            was = ligada;
            ligada = false;
            vendo = "";
            impressao = "";
            mostrando = false;
            if (nova != null) nova.close();
            nova = null;
            if (espelho != null) espelho.release();
            espelho = null;
            if (leitor != null) leitor.close();
        }
        if (projecao != null) projecao.stop();
        if (fila != null) fila.quitSafely();
        if (was) {
            new Thread(() -> {
                try {
                    mandar(new byte[0]);
                } catch (IOException ignorado) {
                    // Sem resposta, o computador percebe sozinho em alguns segundos.
                }
            }).start();
        }
        if (was || !reason.isEmpty()) avisar(false, reason);
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    private void avisar(boolean on, String reason) {
        Aviso listener = aviso;
        if (listener != null) listener.mudou(on, nome, reason);
    }

    @Override
    public void onDestroy() {
        if (ligada) encerrar("");
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
