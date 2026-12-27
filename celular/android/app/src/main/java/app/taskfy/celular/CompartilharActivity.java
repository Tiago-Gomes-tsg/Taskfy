package app.taskfy.celular;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;

/**
 * Manda ao computador o que a pessoa compartilhou ou selecionou em outro aplicativo. Qualquer aplicativo pode abrir esta
 * tela sozinho, então ela sempre mostra o que vai e espera a pessoa tocar em Copiar.
 */
public class CompartilharActivity extends CopiarActivity {

    @Override
    protected boolean deFora() {
        return true;
    }

    @Override
    @SuppressWarnings("deprecation")
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Intent intent = getIntent();
        if (Intent.ACTION_PROCESS_TEXT.equals(intent.getAction())) {
            texto(intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT), false);
        } else if (Intent.ACTION_SEND.equals(intent.getAction())) {
            Uri picture = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (picture != null) imagem(picture);
            else texto(intent.getCharSequenceExtra(Intent.EXTRA_TEXT), false);
        } else {
            finish();
        }
    }
}
