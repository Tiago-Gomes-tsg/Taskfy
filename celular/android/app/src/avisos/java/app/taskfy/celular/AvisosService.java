package app.taskfy.celular;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Process;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import androidx.core.app.NotificationCompat;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Lê os avisos dos aplicativos que a pessoa escolheu. Os outros não passam daqui, e o texto que parece ter um código
 * ou uma senha também não.
 */
public class AvisosService extends NotificationListenerService implements Ligacao.Avisos {

    private static final int FALAS = 5;
    private static final Set<String> SEM_INTERESSE = Set.of(
        Notification.CATEGORY_TRANSPORT,
        Notification.CATEGORY_PROGRESS,
        Notification.CATEGORY_SERVICE,
        Notification.CATEGORY_CALL
    );

    @Override
    public void onListenerConnected() {
        Ligacao.de(this).leitor(this);
        reler();
    }

    @Override
    public void onListenerDisconnected() {
        Ligacao.de(this).leitor(null);
    }

    @Override
    public void reler() {
        Map<String, JSONObject> all = new LinkedHashMap<>();
        try {
            for (StatusBarNotification item : getActiveNotifications()) {
                JSONObject notice = ler(item);
                if (notice != null) all.put(item.getKey(), notice);
            }
        } catch (SecurityException error) {
            return;
        }
        Ligacao.de(this).trocar(all);
    }

    @Override
    public void onNotificationPosted(StatusBarNotification item) {
        if (!interessa(item)) return;
        Ligacao.de(this).chegou(item.getKey(), ler(item));
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification item) {
        if (Ligacao.de(this).querApp(item.getPackageName())) Ligacao.de(this).chegou(item.getKey(), null);
    }

    private boolean interessa(StatusBarNotification item) {
        Ligacao ligacao = Ligacao.de(this);
        return ligacao.escolheu("notices") && ligacao.querApp(item.getPackageName()) && item.getUser().equals(Process.myUserHandle());
    }

    /** O que vai ao computador, ou nulo se este aviso não interessa. */
    private JSONObject ler(StatusBarNotification item) {
        Notification notification = item.getNotification();
        Bundle extras = notification.extras;
        int skipped = Notification.FLAG_GROUP_SUMMARY | Notification.FLAG_LOCAL_ONLY | Notification.FLAG_ONGOING_EVENT;
        if (!interessa(item) || item.getPackageName().equals(getPackageName()) || (notification.flags & skipped) != 0) return null;
        if (SEM_INTERESSE.contains(String.valueOf(notification.category)) || extras.containsKey(Notification.EXTRA_MEDIA_SESSION)) return null;
        if (extras.getInt(Notification.EXTRA_PROGRESS_MAX) > 0) return null;
        Ranking ranking = new Ranking();
        if (getCurrentRanking().getRanking(item.getKey(), ranking) && ranking.getImportance() <= android.app.NotificationManager.IMPORTANCE_MIN) return null;
        String title = texto(extras, Notification.EXTRA_TITLE);
        String text = corpo(notification, extras);
        if (title.isBlank() && text.isBlank()) return null;
        boolean hidden = notification.visibility == Notification.VISIBILITY_SECRET || Segredos.temCodigo(title + "\n" + text);
        try {
            return new JSONObject()
                .put("key", item.getKey())
                .put("app", item.getPackageName())
                .put("name", nome(item.getPackageName()))
                .put("title", hidden ? "" : title)
                .put("text", hidden ? "" : text)
                .put("hidden", hidden)
                .put("when", item.getPostTime())
                .put("reply", resposta(notification) != null);
        } catch (JSONException error) {
            return null;
        }
    }

    private static String texto(Bundle extras, String name) {
        CharSequence value = extras.getCharSequence(name);
        return value == null ? "" : value.toString().strip();
    }

    /** As últimas falas de uma conversa, ou o texto mais completo que o aviso tiver. */
    private static String corpo(Notification notification, Bundle extras) {
        NotificationCompat.MessagingStyle talk = NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(notification);
        if (talk != null && !talk.getMessages().isEmpty()) {
            List<NotificationCompat.MessagingStyle.Message> lines = talk.getMessages();
            StringBuilder text = new StringBuilder();
            for (NotificationCompat.MessagingStyle.Message line : lines.subList(Math.max(0, lines.size() - FALAS), lines.size())) {
                if (text.length() > 0) text.append('\n');
                if (talk.isGroupConversation() && line.getPerson() != null) text.append(line.getPerson().getName()).append(": ");
                if (line.getText() != null) text.append(line.getText());
            }
            if (!text.toString().isBlank()) return text.toString().strip();
        }
        String big = texto(extras, Notification.EXTRA_BIG_TEXT);
        return big.isEmpty() ? texto(extras, Notification.EXTRA_TEXT) : big;
    }

    private String nome(String app) {
        try {
            PackageManager manager = getPackageManager();
            return manager.getApplicationLabel(manager.getApplicationInfo(app, 0)).toString();
        } catch (PackageManager.NameNotFoundException error) {
            return app;
        }
    }

    /** O botão de responder, quando o aplicativo oferece um que aceita texto livre. */
    private static Notification.Action resposta(Notification notification) {
        if (notification.actions == null) return null;
        for (Notification.Action action : notification.actions) {
            if (action.getRemoteInputs() == null || action.actionIntent == null) continue;
            for (RemoteInput input : action.getRemoteInputs()) if (input.getAllowFreeFormInput()) return action;
        }
        return null;
    }

    @Override
    public void responder(String key, String text) throws IOException {
        StatusBarNotification[] found = getActiveNotifications(new String[] { key });
        Notification.Action action = found == null || found.length == 0 || !interessa(found[0]) ? null : resposta(found[0].getNotification());
        if (action == null) throw new IOException("Este aviso não aceita mais resposta. Responda no celular.");
        Bundle values = new Bundle();
        for (RemoteInput input : action.getRemoteInputs()) if (input.getAllowFreeFormInput()) values.putCharSequence(input.getResultKey(), text);
        Intent filled = new Intent();
        RemoteInput.addResultsToIntent(action.getRemoteInputs(), filled, values);
        try {
            action.actionIntent.send(this, 0, filled);
        } catch (PendingIntent.CanceledException error) {
            throw new IOException("O aplicativo não aceitou a resposta. Responda no celular.", error);
        }
    }

    @Override
    public void dispensar(String key) {
        cancelNotification(key);
    }
}
