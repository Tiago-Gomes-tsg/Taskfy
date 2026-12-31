package app.taskfy.celular;

import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import androidx.core.app.NotificationCompat;
import org.json.JSONObject;

/**
 * O descanso entre as séries com o aplicativo fechado ou a tela apagada. Nada fica rodando: o próprio Android conta na
 * notificação, e o despertador dele avisa no menor e no maior tempo. As horas vêm de src/descanso.js.
 */
final class Descanso {

    static final String TOCOU = "app.taskfy.celular.DESCANSO";
    private static final String CONTANDO = "descanso";
    private static final String FIM = "descanso_fim";
    private static final int NUMERO = 23;
    private static final int NUMERO_FIM = 24;
    private static final long PASSOU = 10 * 60_000;

    private Descanso() {}

    private static SharedPreferences guardado(Context context) {
        return context.getSharedPreferences("descanso", Context.MODE_PRIVATE);
    }

    private static NotificationManager avisos(Context context) {
        return context.getSystemService(NotificationManager.class);
    }

    /** Um descanso novo no lugar do anterior. Nulo para de contar. */
    static synchronized void escolher(Context context, JSONObject rest) {
        parar(context);
        if (rest == null || rest.optLong("most") <= System.currentTimeMillis()) return;
        guardado(context).edit().putLong("least", rest.optLong("least")).putLong("most", rest.optLong("most")).putString("next", rest.optString("next")).commit();
        boolean ready = rest.optLong("least") <= System.currentTimeMillis();
        contar(context, ready);
        marcar(context, ready ? rest.optLong("most") : rest.optLong("least"));
    }

    private static void parar(Context context) {
        guardado(context).edit().clear().commit();
        context.getSystemService(AlarmManager.class).cancel(despertador(context));
        avisos(context).cancel(NUMERO);
        avisos(context).cancel(NUMERO_FIM);
    }

    /** O despertador tocou. */
    static synchronized void tocou(Context context) {
        SharedPreferences kept = guardado(context);
        long now = System.currentTimeMillis();
        long least = kept.getLong("least", 0);
        long most = kept.getLong("most", 0);
        String next = kept.getString("next", "");
        if (most == 0) return;
        if (now < least) {
            marcar(context, least);
            return;
        }
        parar(context);
        if (now < most) {
            kept.edit().putLong("least", least).putLong("most", most).putString("next", next).commit();
            marcar(context, most);
            avisar(context, "Já pode começar, se estiver pronto", next, most);
        } else if (now - most < PASSOU) avisar(context, "Descanso terminado", next, 0);
    }

    // O despertador do Android

    private static PendingIntent despertador(Context context) {
        Intent intent = new Intent(context, AvisosReceiver.class).setAction(TOCOU);
        return PendingIntent.getBroadcast(context, NUMERO, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static void marcar(Context context, long when) {
        marcar(context, when, despertador(context));
    }

    static void marcar(Context context, long when, PendingIntent press) {
        AlarmManager manager = context.getSystemService(AlarmManager.class);
        try {
            if (Build.VERSION.SDK_INT < 31 || manager.canScheduleExactAlarms()) {
                // Como o relógio do celular: o Android espaça os outros alarmes com a tela apagada, e um descanso é curto.
                manager.setAlarmClock(new AlarmManager.AlarmClockInfo(when, Avisos.abrir(context, "academia")), press);
                return;
            }
        } catch (SecurityException ignored) {
            // A permissão saiu entre a pergunta e o pedido.
        }
        manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, when, press);
    }

    // As notificações

    private static void canais(Context context) {
        NotificationChannel counting = new NotificationChannel(CONTANDO, "Contagem do descanso", NotificationManager.IMPORTANCE_LOW);
        counting.setDescription("O tempo que falta entre as séries da academia, sem som");
        NotificationChannel over = new NotificationChannel(FIM, "Fim do descanso", NotificationManager.IMPORTANCE_HIGH);
        over.setDescription("Avisa que já dá para fazer a próxima série");
        over.enableVibration(true);
        over.setVibrationPattern(new long[] { 0, 400, 200, 400 });
        avisos(context).createNotificationChannel(counting);
        avisos(context).createNotificationChannel(over);
    }

    /** Se o aviso do fim aparece neste celular. */
    static boolean mostra(Context context) {
        canais(context);
        return avisos(context).areNotificationsEnabled() && avisos(context).getNotificationChannel(FIM).getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    private static NotificationCompat.Builder nova(Context context, String channel, String title, String next) {
        canais(context);
        return nova(context, channel, title).setContentText(next.isEmpty() ? null : "A seguir: " + next);
    }

    static NotificationCompat.Builder nova(Context context, String channel, String title) {
        return new NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(context.getColor(R.color.ic_launcher_background))
            .setContentTitle(title)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setContentIntent(Avisos.abrir(context, "academia"));
    }

    /** O próprio Android faz os números girarem até `when`. */
    private static void girar(NotificationCompat.Builder notice, long when) {
        notice.setWhen(when).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true);
    }

    private static void contar(Context context, boolean ready) {
        SharedPreferences kept = guardado(context);
        long when = kept.getLong(ready ? "most" : "least", 0);
        NotificationCompat.Builder notice = nova(context, CONTANDO, ready ? "Já pode começar. Descanso até o fim" : "Descanso", kept.getString("next", ""))
            .setSilent(true).setOngoing(true).setCategory(NotificationCompat.CATEGORY_STOPWATCH)
            .setTimeoutAfter(when - System.currentTimeMillis() + PASSOU);
        girar(notice, when);
        avisos(context).notify(NUMERO, notice.build());
    }

    private static void avisar(Context context, String title, String next, long until) {
        NotificationCompat.Builder notice = nova(context, FIM, title, next)
            .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_HIGH)
            .setDefaults(NotificationCompat.DEFAULT_SOUND).setVibrate(new long[] { 0, 400, 200, 400 })
            .setAutoCancel(true).setTimeoutAfter(PASSOU);
        if (until > 0) girar(notice, until);
        avisos(context).notify(NUMERO_FIM, notice.build());
    }
}
