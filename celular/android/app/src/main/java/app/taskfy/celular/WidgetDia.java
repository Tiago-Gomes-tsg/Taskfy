package app.taskfy.celular;

import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

/** O que vem agora e as tarefas do dia. O despertador dos dois widgets também toca aqui. */
public class WidgetDia extends AppWidgetProvider {

    @Override
    public void onReceive(Context context, Intent intent) {
        if (Widgets.VIROU.equals(intent.getAction())) Widgets.desenhar(context);
        else super.onReceive(context, intent);
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        Widgets.desenhar(context);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        Widgets.desenhar(context);
    }

    @Override
    public void onDisabled(Context context) {
        Widgets.desenhar(context); // O último saiu da tela: o despertador sai também.
    }
}
