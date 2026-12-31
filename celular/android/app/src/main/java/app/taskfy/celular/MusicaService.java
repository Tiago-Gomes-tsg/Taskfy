package app.taskfy.celular;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.drawable.Icon;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.wifi.WifiManager;
import android.os.IBinder;
import android.os.PowerManager;
import androidx.core.app.ServiceCompat;

/** Mantém o aplicativo acordado enquanto a página toca e leva os botões do sistema até ela. */
public class MusicaService extends Service {

    record Estado(String titulo, boolean tocando, long posicao, long duracao) {}

    interface Aviso {
        void botao(String action, double seconds);
    }

    static MusicaService atual;
    static Estado estado = new Estado("", false, 0, 0);
    static Aviso aviso;

    private static final String CANAL = "musica";
    private MediaSession session;
    private PowerManager.WakeLock acordado;
    private WifiManager.WifiLock rede;

    private static void avisar(String action, double seconds) {
        if (aviso != null) aviso.botao(action, seconds);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        atual = this;
        NotificationChannel channel = new NotificationChannel(CANAL, "Música", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        acordado = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "taskfy:musica");
        acordado.setReferenceCounted(false);
        WifiManager wifi = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        rede = wifi.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "taskfy:musica");
        rede.setReferenceCounted(false);
        session = new MediaSession(this, "Taskfy");
        session.setCallback(
            new MediaSession.Callback() {
                @Override
                public void onPlay() {
                    avisar("play", 0);
                }

                @Override
                public void onPause() {
                    avisar("pause", 0);
                }

                @Override
                public void onSkipToNext() {
                    avisar("next", 0);
                }

                @Override
                public void onSkipToPrevious() {
                    avisar("previous", 0);
                }

                @Override
                public void onSeekTo(long position) {
                    avisar("seek", position / 1000.0);
                }
            }
        );
        session.setActive(true);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && intent.getAction() != null) avisar(intent.getAction(), 0);
        mostrar();
        return START_NOT_STICKY;
    }

    void mostrar() {
        Estado now = estado;
        if (now.tocando()) {
            acordado.acquire(6 * 60 * 60 * 1000L);
            rede.acquire();
        } else {
            soltar();
        }
        session.setMetadata(
            new MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE, now.titulo())
                .putString(MediaMetadata.METADATA_KEY_ARTIST, "Taskfy")
                .putLong(MediaMetadata.METADATA_KEY_DURATION, now.duracao() > 0 ? now.duracao() : -1)
                .build()
        );
        long actions =
            PlaybackState.ACTION_PLAY |
            PlaybackState.ACTION_PAUSE |
            PlaybackState.ACTION_PLAY_PAUSE |
            PlaybackState.ACTION_SKIP_TO_NEXT |
            PlaybackState.ACTION_SKIP_TO_PREVIOUS |
            PlaybackState.ACTION_SEEK_TO;
        int state = now.tocando() ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED;
        session.setPlaybackState(
            new PlaybackState.Builder().setActions(actions).setState(state, now.posicao(), now.tocando() ? 1f : 0f).build()
        );
        Intent open = new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        Notification notification = new Notification.Builder(this, CANAL)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(getColor(R.color.ic_launcher_background))
            .setContentTitle(now.titulo())
            .setContentText("Taskfy")
            .setContentIntent(PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE))
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(now.tocando())
            .addAction(botao("previous", "Anterior", android.R.drawable.ic_media_previous, 1))
            .addAction(
                now.tocando()
                    ? botao("pause", "Pausar", android.R.drawable.ic_media_pause, 2)
                    : botao("play", "Tocar", android.R.drawable.ic_media_play, 3)
            )
            .addAction(botao("next", "Próxima", android.R.drawable.ic_media_next, 4))
            .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0, 1, 2))
            .build();
        ServiceCompat.startForeground(this, 1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
    }

    private Notification.Action botao(String action, String title, int icon, int code) {
        Intent intent = new Intent(this, MusicaService.class).setAction(action);
        PendingIntent press = PendingIntent.getService(this, code, intent, PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Action.Builder(Icon.createWithResource(this, icon), title, press).build();
    }

    private void soltar() {
        if (acordado.isHeld()) acordado.release();
        if (rede.isHeld()) rede.release();
    }

    @Override
    public void onTaskRemoved(Intent root) {
        stopSelf();
    }

    @Override
    public void onDestroy() {
        atual = null;
        soltar();
        session.release();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
