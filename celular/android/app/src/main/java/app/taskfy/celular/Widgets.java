package app.taskfy.celular;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.widget.RemoteViews;
import com.getcapacitor.JSObject;
import java.util.List;
import org.json.JSONObject;

/**
 * Os widgets da tela inicial: o dia e os foguinhos. O que eles mostram está em Painel.java. São desenhados quando algo
 * muda e quando chega a hora do próximo item, por um despertador que não acorda o celular: com a tela apagada, o desenho
 * espera. Sem widget na tela, nada é marcado.
 */
final class Widgets {

    static final String VIROU = "app.taskfy.celular.WIDGETS";
    private static final long FOLGA = 10 * 60_000;
    private static final int MAIS = 10;

    private Widgets() {}

    private static SharedPreferences guardado(Context context) {
        return context.getSharedPreferences("widgets", Context.MODE_PRIVATE);
    }

    static void guardar(Context context, JSONObject given) {
        guardado(context).edit().putString("foto", given.toString()).apply();
        desenhar(context);
    }

    private static int[] postos(Context context, AppWidgetManager manager, Class<?> kind) {
        return manager.getAppWidgetIds(new ComponentName(context, kind));
    }

    static synchronized void desenhar(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        if (manager == null) return; // Um aparelho sem tela inicial com widgets.
        int[] days = postos(context, manager, WidgetDia.class);
        int[] fires = postos(context, manager, WidgetFoguinho.class);
        AlarmManager alarm = context.getSystemService(AlarmManager.class);
        PendingIntent press = PendingIntent.getBroadcast(context, 23, new Intent(context, WidgetDia.class).setAction(VIROU), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        if (days.length + fires.length == 0) {
            alarm.cancel(press);
            return;
        }
        long now = System.currentTimeMillis();
        Painel all = new Painel(guardado(context).getString("foto", "{}"), Avisos.lista(context));
        for (int id : days) manager.updateAppWidget(id, dia(context, all, now, manager.getAppWidgetOptions(id)));
        for (int id : fires) manager.updateAppWidget(id, foguinhos(context, all, now, manager.getAppWidgetOptions(id)));
        alarm.setWindow(AlarmManager.RTC, all.proximo(now) + 1000, FOLGA, press);
    }

    // O desenho

    private static int cor(Painel all, String name, String usual) {
        return Color.parseColor(all.cor(name, usual));
    }

    private static int texto(Painel all) {
        return cor(all, "text", "#FFF7EC");
    }

    private static int fraco(Painel all) {
        return cor(all, "muted", "#BDADC0");
    }

    private static int destaque(Painel all) {
        return cor(all, "primary", "#FF79A8");
    }

    private static int perigo(Painel all) {
        return cor(all, "danger", "#FF7C93");
    }

    /** A altura e a largura em pé, sem o que a letra grande do Android ocupa a mais. */
    private static int medida(Context context, Bundle options, String name, int usual) {
        int found = options.getInt(name);
        return Math.round((found > 0 ? found : usual) / Math.max(1, context.getResources().getConfiguration().fontScale));
    }

    static RemoteViews dia(Context context, Painel all, long now, Bundle options) {
        Painel.Dia day = all.dia(now);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_dia);
        views.setInt(R.id.fundo, "setColorFilter", cor(all, "bg", "#19151F"));
        views.setOnClickPendingIntent(R.id.widget, Avisos.abrir(context, "hoje"));
        views.setTextViewText(R.id.resumo, day.resumo);
        views.setTextColor(R.id.resumo, fraco(all));
        views.setTextColor(R.id.hoje, texto(all));
        views.setTextColor(R.id.titulo, texto(all));
        views.setTextViewText(R.id.titulo, day.agora == null ? day.frase : day.agora.titulo);
        views.setInt(R.id.titulo, "setMaxLines", day.agora == null ? 2 : 1);
        views.setViewVisibility(R.id.quando, day.agora == null ? View.GONE : View.VISIBLE);
        if (day.agora != null) {
            views.setTextViewText(R.id.quando, day.agora.hora);
            views.setTextColor(R.id.quando, day.agora.atrasada ? perigo(all) : destaque(all));
            views.setOnClickPendingIntent(R.id.agora, Avisos.abrir(context, day.agora.pagina));
        } else views.setOnClickPendingIntent(R.id.agora, Avisos.abrir(context, "hoje"));
        // Com uma linha só de altura, fica o que vem agora.
        int height = medida(context, options, AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 110);
        views.setViewVisibility(R.id.topo, height < 90 ? View.GONE : View.VISIBLE);
        views.removeAllViews(R.id.linhas);
        int fit = Math.min(MAIS, (height - 84) / 26);
        for (Painel.Linha one : day.linhas.subList(0, Math.max(0, Math.min(fit, day.linhas.size())))) {
            RemoteViews line = new RemoteViews(context.getPackageName(), R.layout.widget_linha);
            line.setTextViewText(R.id.hora, one.hora);
            line.setTextColor(R.id.hora, one.atrasada ? perigo(all) : fraco(all));
            line.setTextViewText(R.id.titulo, one.titulo);
            line.setTextColor(R.id.titulo, texto(all));
            line.setOnClickPendingIntent(R.id.linha, Avisos.abrir(context, one.pagina));
            views.addView(R.id.linhas, line);
        }
        return views;
    }

    static RemoteViews foguinhos(Context context, Painel all, long now, Bundle options) {
        List<Painel.Fogo> fires = all.fogos(now);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_foguinho);
        views.setInt(R.id.fundo, "setColorFilter", cor(all, "bg", "#19151F"));
        views.setOnClickPendingIntent(R.id.widget, Avisos.abrir(context, "cronograma"));
        views.removeAllViews(R.id.linhas);
        views.setViewVisibility(R.id.frase, fires.isEmpty() ? View.VISIBLE : View.GONE);
        views.setTextColor(R.id.frase, texto(all));
        views.setTextViewText(R.id.frase, all.semSequencias(now) ? "Monte o cronograma para acender um foguinho." : "Abra o Taskfy para ver os foguinhos.");
        int height = medida(context, options, AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 60);
        boolean tall = height >= 90, low = height < 56;
        int fit = Math.max(1, medida(context, options, AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 110) / (tall ? 90 : 140));
        for (Painel.Fogo one : fires.subList(0, Math.min(fit, fires.size()))) {
            RemoteViews fire = new RemoteViews(context.getPackageName(), tall ? R.layout.widget_fogo_alto : R.layout.widget_fogo);
            int color = one.estado.equals("done") ? cor(all, "secondary", "#FFC170") : one.estado.equals("due") && one.dias > 0 ? destaque(all) : fraco(all);
            fire.setInt(R.id.chama, "setColorFilter", color);
            fire.setTextViewText(R.id.dias, String.valueOf(one.dias));
            fire.setTextColor(R.id.dias, texto(all));
            fire.setTextViewText(R.id.titulo, one.titulo);
            fire.setTextColor(R.id.titulo, texto(all));
            fire.setTextViewText(R.id.quando, one.texto);
            fire.setTextColor(R.id.quando, one.estado.equals("due") ? destaque(all) : fraco(all));
            // Baixinho, fica o que mais importa: o nome, ou que falta o de hoje.
            fire.setViewVisibility(low && one.estado.equals("due") ? R.id.titulo : R.id.quando, low ? View.GONE : View.VISIBLE);
            views.addView(R.id.linhas, fire);
        }
        return views;
    }

    // A tela Widgets do aplicativo

    static JSObject estado(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        return new JSObject()
            .put("can", manager != null && manager.isRequestPinAppWidgetSupported())
            .put("dia", manager == null ? 0 : postos(context, manager, WidgetDia.class).length)
            .put("foguinho", manager == null ? 0 : postos(context, manager, WidgetFoguinho.class).length);
    }

    /** Pede para a tela inicial pôr o widget. Ela pergunta à pessoa. */
    static boolean pedir(Context context, String kind) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        Class<?> wanted = "foguinho".equals(kind) ? WidgetFoguinho.class : WidgetDia.class;
        return manager != null && manager.isRequestPinAppWidgetSupported() && manager.requestPinAppWidget(new ComponentName(context, wanted), null, null);
    }
}
