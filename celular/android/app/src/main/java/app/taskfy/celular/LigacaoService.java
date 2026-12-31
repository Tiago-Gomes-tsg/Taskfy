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
import android.net.Uri;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import androidx.core.app.ServiceCompat;
import java.io.File;
import java.io.IOException;

/** O aviso fixo que mantém a ligação com o computador enquanto o aplicativo está fechado. */
public class LigacaoService extends Service {

    private static final String CANAL = "ligacao";
    private static final String CHEGOU = "chegou";
    private static final String ACHAR = "achar";
    private static final int FIXO = 2;
    private static final int CHEGADA = 3;
    private static final String CALAR = "calar";
    private static final String GUARDAR = "guardar";
    private static final Handler tela = new Handler(Looper.getMainLooper());
    private static LigacaoService atual;

    /** Redesenha o aviso, quando a ligação muda ou o celular começa a tocar. */
    static void mostrar() {
        tela.post(() -> {
            if (atual != null) atual.desenhar();
        });
    }

    private static void canais(Context context) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CANAL, "Ligação com o computador", NotificationManager.IMPORTANCE_MIN));
        manager.createNotificationChannel(new NotificationChannel(CHEGOU, "Links e fotos do computador", NotificationManager.IMPORTANCE_LOW));
        NotificationChannel find = new NotificationChannel(ACHAR, "Achar meu celular", NotificationManager.IMPORTANCE_HIGH);
        find.setSound(null, null);
        find.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        manager.createNotificationChannel(find);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        atual = this;
        canais(this);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        desenhar();
        String action = intent == null || intent.getAction() == null ? "" : intent.getAction();
        if (action.equals(CALAR)) Ligacao.de(this).calar();
        else if (action.equals(GUARDAR)) guardar(intent.getStringExtra("nome"));
        // Sem intenção, foi o Android que reabriu o serviço depois de fechar o aplicativo.
        else if (intent == null) Ligacao.de(this).iniciar();
        return START_STICKY;
    }

    private PendingIntent servico(String action, int code) {
        return PendingIntent.getService(this, code, new Intent(this, LigacaoService.class).setAction(action), PendingIntent.FLAG_IMMUTABLE);
    }

    private void desenhar() {
        Ligacao ligacao = Ligacao.de(this);
        boolean ringing = Toque.tocando();
        Intent open = new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        Notification.Builder builder = new Notification.Builder(this, ringing ? ACHAR : CANAL)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(getColor(R.color.ic_launcher_background))
            .setContentTitle(ringing ? "Seu celular está aqui" : ligacao.ligada() ? "Ligado ao computador" : ligacao.poupando() ? "Esperando o Wi-Fi" : "Esperando o computador")
            .setContentText(ringing ? "Toque para parar o som" : ligacao.poupando() ? "A ligação com o computador não gasta os seus dados." : "Gasta quase nada. A tela do computador não fica aberta.")
            .setContentIntent(ringing ? servico(CALAR, 1) : PendingIntent.getActivity(this, 1, open, PendingIntent.FLAG_IMMUTABLE))
            .setOngoing(true)
            .setShowWhen(false);
        if (ringing) builder.addAction(botao("Parar", servico(CALAR, 1)));
        else if (ligacao.escolheu("clip")) {
            Intent copy = new Intent(this, CopiarActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            builder.addAction(botao("Copiar para o PC", PendingIntent.getActivity(this, 2, copy, PendingIntent.FLAG_IMMUTABLE)));
        }
        try {
            ServiceCompat.startForeground(this, FIXO, builder.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        } catch (IllegalStateException | SecurityException error) {
            stopSelf();
        }
    }

    private Notification.Action botao(String title, PendingIntent press) {
        return new Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_ligacao), title, press).build();
    }

    // O que chegou e a pessoa pode querer abrir

    static void chegouLink(Context context, Uri link, String from) {
        canais(context);
        Intent open = new Intent(Intent.ACTION_VIEW, link).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        chegou(context, "Link de " + from, link.toString(), open, null);
    }

    static void chegouFoto(Context context, Uri picture, File file, String from) {
        canais(context);
        Intent open = new Intent(Intent.ACTION_VIEW).setDataAndType(picture, Galeria.tipo(file.getName()));
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        Intent save = new Intent(context, LigacaoService.class).setAction(GUARDAR).putExtra("nome", file.getName());
        PendingIntent press = PendingIntent.getService(context, 4, save, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Action keep = new Notification.Action.Builder(Icon.createWithResource(context, R.drawable.ic_ligacao), "Guardar na galeria", press).build();
        chegou(context, "Foto de " + from, "Pronta para colar. Toque para ver.", open, keep);
    }

    private static void chegou(Context context, String title, String text, Intent open, Notification.Action action) {
        int flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        Notification.Builder builder = new Notification.Builder(context, CHEGOU)
            .setSmallIcon(R.drawable.ic_aviso)
            .setColor(context.getColor(R.color.ic_launcher_background))
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(PendingIntent.getActivity(context, 5, open, flags))
            .setAutoCancel(true)
            .setTimeoutAfter(10 * 60_000);
        if (action != null) builder.addAction(action);
        context.getSystemService(NotificationManager.class).notify(CHEGADA, builder.build());
    }

    private void guardar(String name) {
        if (name == null || !name.matches("Do computador \\d+\\.(png|jpg)")) return;
        new Thread(() -> {
            String text;
            try {
                boolean done = Galeria.guardar(this, new File(new File(getCacheDir(), "copiado"), name), name);
                text = done ? "Foto guardada na galeria, em Taskfy." : "Neste Android, abra a foto e use Compartilhar.";
            } catch (IOException error) {
                text = "Não consegui guardar a foto.";
            }
            String said = text;
            tela.post(() -> {
                getSystemService(NotificationManager.class).cancel(CHEGADA);
                android.widget.Toast.makeText(getApplicationContext(), said, android.widget.Toast.LENGTH_LONG).show();
            });
        }).start();
    }

    /** A pessoa tirou o Taskfy da lista dos abertos. A ligação continua. */
    @Override
    public void onTaskRemoved(Intent intent) {
        Ligacao.de(this).conferir();
    }

    @Override
    public void onDestroy() {
        if (atual == this) atual = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
