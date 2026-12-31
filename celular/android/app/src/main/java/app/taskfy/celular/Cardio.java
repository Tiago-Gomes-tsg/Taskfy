package app.taskfy.celular;

import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import androidx.core.app.NotificationCompat;
import org.json.JSONObject;

/**
 * O cronômetro do cardio com o aplicativo fechado ou a tela apagada, do mesmo jeito que o descanso: o Android conta na
 * notificação, e o despertador dele avisa quando a meta chega. Quem grava a série é a tela. Veja src/cardio.js.
 */
final class Cardio {

    static final String TOCOU = "app.taskfy.celular.CARDIO";
    private static final String CONTANDO = "cardio";
    private static final String META = "cardio_meta";
    private static final int NUMERO = 25;
    private static final int NUMERO_META = 26;
    private static final long PASSOU = 10 * 60_000;

    private Cardio() {}

    private static SharedPreferences guardado(Context context) {
        return context.getSharedPreferences("cardio", Context.MODE_PRIVATE);
    }

    private static NotificationManager avisos(Context context) {
        return context.getSystemService(NotificationManager.class);
    }

    /** Um cronômetro no lugar do anterior. Nulo para de contar. `paused` tem os segundos de um pausado, ou -1. */
    static synchronized void escolher(Context context, JSONObject timer) {
        guardado(context).edit().clear().commit();
        context.getSystemService(AlarmManager.class).cancel(despertador(context));
        avisos(context).cancel(NUMERO);
        avisos(context).cancel(NUMERO_META);
        if (timer == null) return;
        String name = timer.optString("name");
        long paused = timer.optLong("paused", -1);
        long goal = timer.optLong("goal");
        NotificationCompat.Builder notice = Descanso.nova(context, canal(context, CONTANDO), paused < 0 ? name : name + " em pausa")
            .setSilent(true).setOngoing(true).setCategory(NotificationCompat.CATEGORY_STOPWATCH);
        if (paused < 0) notice.setWhen(timer.optLong("since")).setShowWhen(true).setUsesChronometer(true);
        else notice.setShowWhen(false).setContentText(paused / 60 + " min " + paused % 60 + " s");
        avisos(context).notify(NUMERO, notice.build());
        if (paused >= 0 || goal <= System.currentTimeMillis()) return;
        guardado(context).edit().putString("name", name).putLong("since", timer.optLong("since")).putLong("goal", goal).commit();
        Descanso.marcar(context, goal, despertador(context));
    }

    /** O despertador tocou. O cronômetro continua até a pessoa terminar. */
    static synchronized void tocou(Context context) {
        SharedPreferences kept = guardado(context);
        long goal = kept.getLong("goal", 0);
        if (goal == 0) return;
        long now = System.currentTimeMillis();
        if (now < goal) {
            Descanso.marcar(context, goal, despertador(context));
            return;
        }
        String name = kept.getString("name", "");
        long minutes = Math.round((goal - kept.getLong("since", goal)) / 60_000.0);
        kept.edit().clear().commit();
        if (now - goal >= PASSOU) return;
        avisos(context).notify(NUMERO_META, Descanso.nova(context, canal(context, META), "Meta alcançada: " + name)
            .setContentText(minutes > 0 ? minutes + " min. Toque para terminar e registrar" : "Toque para terminar e registrar")
            .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_HIGH)
            .setDefaults(NotificationCompat.DEFAULT_SOUND).setVibrate(new long[] { 0, 400, 200, 400 })
            .setAutoCancel(true).setTimeoutAfter(PASSOU).build());
    }

    private static PendingIntent despertador(Context context) {
        Intent intent = new Intent(context, AvisosReceiver.class).setAction(TOCOU);
        return PendingIntent.getBroadcast(context, NUMERO, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static String canal(Context context, String which) {
        NotificationChannel counting = new NotificationChannel(CONTANDO, "Cronômetro do cardio", NotificationManager.IMPORTANCE_LOW);
        counting.setDescription("O tempo do cardio ou de um exercício por tempo, sem som");
        NotificationChannel reached = new NotificationChannel(META, "Meta do cardio", NotificationManager.IMPORTANCE_HIGH);
        reached.setDescription("Avisa quando o tempo que você escolheu termina");
        reached.enableVibration(true);
        reached.setVibrationPattern(new long[] { 0, 400, 200, 400 });
        avisos(context).createNotificationChannel(counting);
        avisos(context).createNotificationChannel(reached);
        return which;
    }

    /** Se o aviso da meta aparece neste celular. */
    static boolean mostra(Context context) {
        canal(context, META);
        return avisos(context).areNotificationsEnabled() && avisos(context).getNotificationChannel(META).getImportance() != NotificationManager.IMPORTANCE_NONE;
    }
}
