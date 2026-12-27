package app.taskfy.celular;

import android.Manifest;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import androidx.core.app.ServiceCompat;
import androidx.core.content.ContextCompat;
import java.io.IOException;

/**
 * O microfone que espera "Irmã Olho" com o aplicativo fora da tela. Só existe enquanto a pessoa deixa ligado, e o
 * aviso fixo mostra isso. O som passa pelo detector e é esquecido: nada é gravado, e este serviço não usa a internet.
 */
public class EscutaService extends Service {

    static final String CHAMADA = "app.taskfy.celular.CHAMADA";
    private static final String CANAL = "escuta";
    private static final String CHAMOU = "chamou";
    private static final String DESLIGAR = "desligar";
    private static final int FIXO = 6;
    private static final int AVISO = 7;
    private static final int TAXA = 16_000;
    /** Se a página não disser que terminou, ela volta a ouvir sozinha. */
    private static final long DESCANSO_MS = 90_000;
    private static final Handler tela = new Handler(Looper.getMainLooper());
    private static EscutaService atual;
    private static boolean segurando;
    private static volatile String problema = "";

    private Thread escuta;
    private volatile boolean ouvindo;
    private PowerManager.WakeLock acordado;
    private final Runnable voltar = () -> segurar(false);

    // De fora

    static boolean escolhida(Context context) {
        return Ligacao.guardado(context).getBoolean("chamada", false);
    }

    static boolean ligada() {
        return atual != null;
    }

    static String problema() {
        return problema;
    }

    /** Guarda a escolha e liga ou desliga. O Android só deixa ligar o microfone com o aplicativo na tela. */
    static void escolher(Context context, boolean on) {
        Ligacao.guardado(context).edit().putBoolean("chamada", on).apply();
        problema = "";
        conferir(context);
    }

    static void conferir(Context context) {
        Intent intent = new Intent(context, EscutaService.class);
        boolean allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        if (!escolhida(context) || !allowed) {
            context.stopService(intent);
            return;
        }
        if (atual != null) return;
        try {
            ContextCompat.startForegroundService(context, intent);
        } catch (IllegalStateException | SecurityException error) {
            problema = "O Android não deixou ligar o microfone agora. Abra o Taskfy de novo.";
        }
    }

    /** Solta o microfone enquanto ela ouve a pergunta ou fala, e volta depois. */
    static void segurar(boolean on) {
        tela.post(() -> {
            segurando = on;
            if (atual == null) return;
            tela.removeCallbacks(atual.voltar);
            if (on) {
                atual.parar();
                tela.postDelayed(atual.voltar, DESCANSO_MS);
            } else atual.comecar();
        });
    }

    // O serviço

    @Override
    public void onCreate() {
        super.onCreate();
        atual = this;
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CANAL, "Esperando a chamada por voz", NotificationManager.IMPORTANCE_LOW));
        manager.createNotificationChannel(new NotificationChannel(CHAMOU, "Você chamou", NotificationManager.IMPORTANCE_HIGH));
        // Com a tela apagada o processador dorme, e o detector precisa dele.
        acordado = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "taskfy:escuta");
        acordado.setReferenceCounted(false);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        Intent off = new Intent(this, EscutaService.class).setAction(DESLIGAR);
        Notification notice = new Notification.Builder(this, CANAL)
            .setSmallIcon(R.drawable.ic_ligacao)
            .setContentTitle("Esperando “Irmã Olho”")
            .setContentText("Microfone ligado, sem internet. Nada é gravado.")
            .setContentIntent(abrir(false))
            .setOngoing(true)
            .setShowWhen(false)
            .addAction(new Notification.Action.Builder(null, "Desligar", PendingIntent.getService(this, 8, off, PendingIntent.FLAG_IMMUTABLE)).build())
            .build();
        try {
            ServiceCompat.startForeground(this, FIXO, notice, android.os.Build.VERSION.SDK_INT >= 30 ? ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE : 0);
        } catch (IllegalStateException | SecurityException error) {
            problema = "O Android não deixou ligar o microfone agora. Abra o Taskfy de novo.";
            stopSelf();
            return START_NOT_STICKY;
        }
        if (intent != null && DESLIGAR.equals(intent.getAction())) {
            escolher(this, false);
            return START_NOT_STICKY;
        }
        if (!segurando) comecar();
        // Reaberto pelo sistema, o microfone viria mudo. Quem liga de novo é o aplicativo na tela.
        return START_NOT_STICKY;
    }

    private void comecar() {
        if (escuta != null) return;
        ouvindo = true;
        acordado.acquire();
        Thread fresh = new Thread(this::esperar, "escuta");
        escuta = fresh;
        fresh.start();
    }

    private void parar() {
        ouvindo = false;
        Thread old = escuta;
        escuta = null;
        if (old != null) {
            try {
                // O próximo a usar o microfone precisa encontrá-lo livre.
                old.join(1000);
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
            }
        }
        if (acordado.isHeld()) acordado.release();
    }

    private void esperar() {
        Thread mine = Thread.currentThread();
        AudioRecord microfone = null;
        Ouvido ouvido = null;
        try {
            ouvido = new Ouvido(this);
            int size = Math.max(AudioRecord.getMinBufferSize(TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), TAXA * 2);
            microfone = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size);
            if (microfone.getState() != AudioRecord.STATE_INITIALIZED) throw new IOException("O microfone não abriu.");
            microfone.startRecording();
            while (ouvindo && escuta == mine) {
                short[] sound = new short[Chamado.PASSO];
                for (int at = 0, read; at < sound.length; at += read) {
                    read = microfone.read(sound, at, sound.length - at);
                    if (read <= 0) throw new IOException("O microfone parou.");
                }
                if (ouvido.ouvir(sound)) {
                    tela.post(this::chamou);
                    return;
                }
            }
        } catch (IOException | RuntimeException error) {
            problema = error.getMessage() == null ? "O detector parou." : error.getMessage();
            tela.post(() -> {
                if (escuta == mine) stopSelf();
            });
        } finally {
            if (microfone != null) microfone.release();
            if (ouvido != null) ouvido.fechar();
        }
    }

    private PendingIntent abrir(boolean called) {
        return PendingIntent.getActivity(this, called ? 9 : 10, intencao(called), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private Intent intencao(boolean called) {
        Intent intent = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return called ? intent.setAction(CHAMADA) : intent;
    }

    /** Abre a conversa. Bloqueado, ou sem a permissão de aparecer sobre os outros, fica um aviso para tocar. */
    private void chamou() {
        if (atual != this || !ouvindo) return;
        segurar(true);
        boolean locked = getSystemService(KeyguardManager.class).isKeyguardLocked();
        if (!locked && Settings.canDrawOverlays(this)) {
            startActivity(intencao(true));
            return;
        }
        Notification notice = new Notification.Builder(this, CHAMOU)
            .setSmallIcon(R.drawable.ic_ligacao)
            .setContentTitle("Você me chamou?")
            .setContentText("Toque para falar.")
            .setContentIntent(abrir(true))
            .setAutoCancel(true)
            .setTimeoutAfter(20_000)
            .build();
        getSystemService(NotificationManager.class).notify(AVISO, notice);
        // Quem não tocou no aviso não espera um minuto e meio para chamar de novo.
        tela.removeCallbacks(voltar);
        tela.postDelayed(voltar, 20_000);
    }

    @Override
    public void onDestroy() {
        if (atual == this) atual = null;
        tela.removeCallbacks(voltar);
        parar();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
