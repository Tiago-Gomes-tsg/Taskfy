package app.taskfy.celular;

import android.app.ActivityManager;
import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.PowerManager;
import android.service.notification.StatusBarNotification;
import androidx.core.app.NotificationCompat;
import com.getcapacitor.JSObject;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Os avisos de prazo com o aplicativo fechado. Nada fica rodando: só o próximo aviso está marcado no despertador do
 * Android, e quando ele toca o seguinte é marcado. As regras estão em Lembretes.java, e a lista vem de src/avisos.js.
 */
final class Avisos {

    static final String CANAL = "prazos";
    static final String ABRIR = "app.taskfy.celular.ABRIR";
    static final String TESTE = "app.taskfy.celular.TESTAR_AVISO";
    private static final String PROVA = "teste";
    private static final int NUMERO = 20;
    private static final long TESTE_MS = 10_000;

    private Avisos() {}

    private static SharedPreferences guardado(Context context) {
        return context.getSharedPreferences("avisos", Context.MODE_PRIVATE);
    }

    private static Lembretes ler(Context context) {
        return new Lembretes(lista(context));
    }

    /** O que os widgets leem, para saber do que mudou no computador. */
    static String lista(Context context) {
        return guardado(context).getString("lista", "{}");
    }

    // Quem muda a lista

    static synchronized void escolher(Context context, JSONObject given) throws JSONException {
        Lembretes all = ler(context);
        all.escolher(given, System.currentTimeMillis());
        seguir(context, all);
    }

    static synchronized String marca(Context context, String computer) {
        return ler(context).marca(computer);
    }

    static synchronized void doComputador(Context context, String computer, JSONObject given) throws JSONException {
        Lembretes all = ler(context);
        all.doComputador(computer, given);
        seguir(context, all);
    }

    /** O despertador tocou, o celular reiniciou ou o aplicativo abriu. */
    static synchronized void conferir(Context context) {
        try {
            seguir(context, ler(context));
        } catch (JSONException error) {
            // Uma lista estragada não pode impedir o aplicativo de abrir. A página manda outra.
            guardado(context).edit().clear().apply();
        }
    }

    private static void seguir(Context context, Lembretes all) throws JSONException {
        long now = System.currentTimeMillis();
        java.util.List<Lembretes.Aviso> due = all.vencidos(now);
        // Guardado antes de mostrar: se o aplicativo cair no meio, o aviso não se repete.
        guardado(context).edit().putString("lista", all.texto()).commit();
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        for (StatusBarNotification shown : manager.getActiveNotifications()) {
            if (shown.getId() == NUMERO && shown.getTag() != null && !shown.getTag().equals(PROVA) && !all.vale(shown.getTag())) manager.cancel(shown.getTag(), NUMERO);
        }
        for (Lembretes.Aviso one : due) mostrar(context, one);
        marcar(context, all.proximo(now), despertador(context, AvisosReceiver.TOCOU, 21));
        Widgets.desenhar(context); // O que o computador contou também muda os widgets.
    }

    // O despertador do Android

    private static PendingIntent despertador(Context context, String action, int code) {
        Intent intent = new Intent(context, AvisosReceiver.class).setAction(action);
        return PendingIntent.getBroadcast(context, code, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static boolean naHora(Context context) {
        return Build.VERSION.SDK_INT < 31 || context.getSystemService(AlarmManager.class).canScheduleExactAlarms();
    }

    private static void marcar(Context context, long when, PendingIntent press) {
        AlarmManager manager = context.getSystemService(AlarmManager.class);
        if (when == 0) {
            manager.cancel(press);
            return;
        }
        try {
            if (naHora(context)) {
                manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, when, press);
                return;
            }
        } catch (SecurityException ignored) {
            // A permissão saiu entre a pergunta e o pedido.
        }
        manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, when, press);
    }

    /** Pelo mesmo caminho dos avisos de verdade, para o teste valer com o aplicativo fechado e a tela apagada. */
    static void testar(Context context) {
        marcar(context, System.currentTimeMillis() + TESTE_MS, despertador(context, TESTE, 22));
    }

    static void mostrarTeste(Context context) {
        mostrar(context, new Lembretes.Aviso(PROVA, "Aviso de teste", "Funcionou. Os avisos das suas tarefas chegam assim.", "tarefas", false));
    }

    // A notificação

    private static void canal(Context context) {
        NotificationChannel channel = new NotificationChannel(CANAL, "Avisos de prazo", NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription("Tarefas com prazo, começo dos estudos, foguinhos e fim do foco");
        channel.enableVibration(true);
        context.getSystemService(NotificationManager.class).createNotificationChannel(channel);
    }

    /** O toque que abre uma tela do aplicativo, de um aviso ou de um widget. */
    static PendingIntent abrir(Context context, String page) {
        Intent open = new Intent(context, MainActivity.class).setAction(ABRIR).putExtra("pagina", page).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        // Um número por tela, para um não trocar o destino do outro.
        return PendingIntent.getActivity(context, 30 + Math.floorMod(page.hashCode(), 1000), open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static void mostrar(Context context, Lembretes.Aviso one) {
        canal(context);
        Notification notice = new NotificationCompat.Builder(context, CANAL)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(context.getColor(R.color.ic_launcher_background))
            .setContentTitle(one.titulo)
            .setContentText(one.texto)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(one.texto))
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setSilent(one.semSom)
            .setAutoCancel(true)
            .setContentIntent(abrir(context, one.pagina))
            .build();
        context.getSystemService(NotificationManager.class).notify(one.marca, NUMERO, notice);
    }

    /** O que pode estar impedindo os avisos. A página explica cada um. */
    static synchronized JSObject estado(Context context) {
        canal(context);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        boolean restricted = Build.VERSION.SDK_INT >= 28 && context.getSystemService(ActivityManager.class).isBackgroundRestricted();
        return new JSObject()
            .put("shows", manager.areNotificationsEnabled())
            .put("channel", manager.getNotificationChannel(CANAL).getImportance() != NotificationManager.IMPORTANCE_NONE)
            .put("exact", naHora(context))
            .put("restricted", restricted)
            .put("quiet", manager.getCurrentInterruptionFilter() > NotificationManager.INTERRUPTION_FILTER_ALL)
            .put("free", context.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(context.getPackageName()))
            .put("next", ler(context).proximo(System.currentTimeMillis()));
    }
}
