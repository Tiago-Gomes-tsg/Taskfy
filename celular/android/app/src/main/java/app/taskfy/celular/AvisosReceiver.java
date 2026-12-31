package app.taskfy.celular;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** O despertador dos avisos de prazo e do descanso e do cardio da academia. Só o próprio Taskfy e o Android chamam. */
public class AvisosReceiver extends BroadcastReceiver {

    static final String TOCOU = "app.taskfy.celular.AVISAR";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (Avisos.TESTE.equals(intent.getAction())) Avisos.mostrarTeste(context);
        else if (Descanso.TOCOU.equals(intent.getAction())) Descanso.tocou(context);
        else if (Cardio.TOCOU.equals(intent.getAction())) Cardio.tocou(context);
        else Avisos.conferir(context);
    }
}
