package app.taskfy.celular;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * Manda ao computador o que a pessoa compartilhou, selecionou ou copiou. O Android só deixa ler o que está copiado
 * quando o aplicativo está na frente, então esta tela transparente abre por um instante.
 */
public class CopiarActivity extends Activity {

    private static final int MAIOR = 30_000_000;
    private boolean leu;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Intent intent = getIntent();
        String action = intent.getAction() == null ? "" : intent.getAction();
        if (action.equals(Intent.ACTION_PROCESS_TEXT)) {
            leu = true;
            texto(intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT), false);
        } else if (action.equals(Intent.ACTION_SEND)) {
            leu = true;
            Uri picture = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (picture != null) imagem(picture);
            else texto(intent.getCharSequenceExtra(Intent.EXTRA_TEXT), false);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused || leu) return;
        leu = true;
        ClipboardManager clipboard = getSystemService(ClipboardManager.class);
        ClipData clip = clipboard.getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) {
            terminar("Não há nada copiado no celular.");
            return;
        }
        ClipDescription about = clip.getDescription();
        ClipData.Item item = clip.getItemAt(0);
        if (item.getUri() != null && about.hasMimeType("image/*")) {
            imagem(item.getUri());
            return;
        }
        boolean secret = about.getExtras() != null && about.getExtras().getBoolean("android.content.extra.IS_SENSITIVE");
        texto(item.coerceToText(this), secret);
    }

    private void texto(CharSequence given, boolean secret) {
        String text = given == null ? "" : given.toString();
        if (text.isBlank()) {
            terminar("Não há texto para copiar.");
            return;
        }
        if (!secret && !Segredos.reservado(text)) {
            mandar((line) -> line.mandarTexto(text));
            return;
        }
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle("Copiar para o PC?")
            .setMessage("Parece ser uma senha, um código ou um número de cartão.")
            .setPositiveButton("Copiar", (dialog, which) -> mandar((line) -> line.mandarTexto(text)))
            .setNegativeButton("Cancelar", (dialog, which) -> finish())
            .setOnCancelListener((dialog) -> finish())
            .show();
    }

    private void imagem(Uri uri) {
        // A permissão para ler a foto vale enquanto esta tela existe.
        new Thread(() -> {
            try {
                byte[] data = preparar(uri);
                terminar("Copiado para " + Ligacao.de(this).mandar((line) -> line.mandarImagem(data)) + ".");
            } catch (IOException error) {
                terminar(error.getMessage());
            } catch (RuntimeException | OutOfMemoryError error) {
                terminar("Não consegui ler esta foto.");
            }
        }).start();
    }

    /** Fotos em PNG e JPEG vão como estão. As outras viram JPEG, que o computador sempre entende. */
    private byte[] preparar(Uri uri) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        try (InputStream input = getContentResolver().openInputStream(uri)) {
            if (input == null) throw new IOException("Não consegui ler esta foto.");
            byte[] buffer = new byte[64 * 1024];
            for (int size; (size = input.read(buffer)) >= 0; ) {
                output.write(buffer, 0, size);
                if (output.size() > MAIOR) throw new IOException("A foto é grande demais. Mande como arquivo, em Arquivos.");
            }
        }
        byte[] data = output.toByteArray();
        boolean ready = data.length > 3 && ((data[0] == (byte) 0xFF && data[1] == (byte) 0xD8) || (data[0] == (byte) 0x89 && data[1] == 'P'));
        if (ready) return data;
        Bitmap picture = BitmapFactory.decodeByteArray(data, 0, data.length);
        if (picture == null) throw new IOException("Não consegui ler esta foto.");
        ByteArrayOutputStream packed = new ByteArrayOutputStream();
        picture.compress(Bitmap.CompressFormat.JPEG, 92, packed);
        return packed.toByteArray();
    }

    private void mandar(Ligacao.Envio envio) {
        new Thread(() -> {
            try {
                terminar("Copiado para " + Ligacao.de(this).mandar(envio) + ".");
            } catch (IOException error) {
                terminar(error.getMessage());
            }
        }).start();
    }

    private void terminar(String text) {
        runOnUiThread(() -> {
            Toast.makeText(getApplicationContext(), text, Toast.LENGTH_LONG).show();
            finish();
        });
    }
}
