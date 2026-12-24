package app.taskfy.celular;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Volta a ligação quando o celular reinicia ou o aplicativo é atualizado, e confere se ela não caiu. */
public class LigarReceiver extends BroadcastReceiver {

    static final String CONFERIR = "app.taskfy.celular.CONFERIR";

    @Override
    public void onReceive(Context context, Intent intent) {
        Ligacao.de(context).conferir();
    }
}
