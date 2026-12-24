package app.taskfy.celular;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import java.io.IOException;

/** Toca bem alto, mesmo no silencioso, para a pessoa achar o celular. */
final class Toque {

    private static final long DURA_MS = 60_000;
    private static final String VOLUME = "volume_antes";
    private static final AudioAttributes ALARME = new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ALARM)
        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
        .build();
    private static final Handler tempo = new Handler(Looper.getMainLooper());
    private static MediaPlayer som;
    private static Runnable fim;

    private Toque() {}

    static synchronized boolean tocando() {
        return fim != null;
    }

    static synchronized void tocar(Context context, Runnable mudou) throws IOException {
        if (tocando()) calar(context);
        Uri uri = RingtoneManager.getActualDefaultRingtoneUri(context, RingtoneManager.TYPE_ALARM);
        if (uri == null) uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE);
        fim = () -> {
            calar(context);
            mudou.run();
        };
        tempo.postDelayed(fim, DURA_MS);
        aumentar(context);
        Vibrator vibrator = context.getSystemService(Vibrator.class);
        if (vibrator != null) vibrator.vibrate(VibrationEffect.createWaveform(new long[] { 0, 700, 400 }, 0), ALARME);
        MediaPlayer player = new MediaPlayer();
        try {
            player.setAudioAttributes(ALARME);
            player.setDataSource(context, uri);
            player.setLooping(true);
            player.prepare();
            player.start();
            som = player;
        } catch (IOException | RuntimeException error) {
            player.release();
            throw new IOException("O celular só conseguiu vibrar. Escolha um som de alarme nele.", error);
        }
    }

    static synchronized void calar(Context context) {
        if (fim != null) tempo.removeCallbacks(fim);
        fim = null;
        if (som != null) som.release();
        som = null;
        Vibrator vibrator = context.getSystemService(Vibrator.class);
        if (vibrator != null) vibrator.cancel();
        devolver(context);
    }

    private static void aumentar(Context context) {
        AudioManager audio = context.getSystemService(AudioManager.class);
        SharedPreferences kept = Ligacao.guardado(context);
        if (!kept.contains(VOLUME)) kept.edit().putInt(VOLUME, audio.getStreamVolume(AudioManager.STREAM_ALARM)).commit();
        volume(audio, audio.getStreamMaxVolume(AudioManager.STREAM_ALARM));
    }

    /** O volume de antes fica gravado, para voltar mesmo que o Android feche o aplicativo no meio. */
    static void devolver(Context context) {
        SharedPreferences kept = Ligacao.guardado(context);
        if (!kept.contains(VOLUME)) return;
        volume(context.getSystemService(AudioManager.class), kept.getInt(VOLUME, 5));
        kept.edit().remove(VOLUME).apply();
    }

    private static void volume(AudioManager audio, int value) {
        try {
            audio.setStreamVolume(AudioManager.STREAM_ALARM, value, 0);
        } catch (SecurityException ignored) {
            // O Não perturbe não deixa mudar. O som sai no volume em que estava.
        }
    }
}
