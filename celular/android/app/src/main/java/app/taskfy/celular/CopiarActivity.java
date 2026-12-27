package app.taskfy.celular;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.widget.ImageView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * Manda ao computador o que a pessoa copiou. O Android só deixa ler o que está copiado quando o aplicativo está na
 * frente, então esta tela transparente abre por um instante. Só o Taskfy abre esta: o botão do painel e o do aviso.
 */
public class CopiarActivity extends Activity {

    private static final int MAIOR = 30_000_000;
    private static final int MOSTRADO = 600;
    private boolean leu;

    /** Se outro aplicativo pode ter aberto esta tela. Aí a pessoa vê o que vai antes de ir. */
    protected boolean deFora() {
        return false;
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused || leu || deFora()) return;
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

    protected void texto(CharSequence given, boolean secret) {
        String text = given == null ? "" : given.toString();
        if (text.isBlank()) {
            terminar("Não há texto para copiar.");
            return;
        }
        boolean reserved = secret || Segredos.reservado(text);
        if (!reserved && !deFora()) {
            mandar((line) -> line.mandarTexto(text));
            return;
        }
        String shown = text.length() > MOSTRADO ? text.substring(0, MOSTRADO) + "… (" + text.length() + " letras no total)" : text;
        String warning = reserved ? "Parece ser uma senha, um código ou um número de cartão." : "";
        perguntar(deFora() ? (warning + "\n\n" + shown).strip() : warning, null, (line) -> line.mandarTexto(text));
    }

    private void perguntar(String message, Bitmap picture, Ligacao.Envio envio) {
        AlertDialog.Builder builder = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle("Copiar para o PC?")
            .setPositiveButton("Copiar", (dialog, which) -> mandar(envio))
            .setNegativeButton("Cancelar", (dialog, which) -> finish())
            .setOnCancelListener((dialog) -> finish());
        if (picture == null) {
            builder.setMessage(message);
        } else {
            ImageView view = new ImageView(this);
            view.setImageBitmap(picture);
            view.setContentDescription("Foto que vai para o PC");
            builder.setView(view);
        }
        builder.show();
    }

    /** Uma cópia pequena, só para a pergunta. */
    private static Bitmap miniatura(byte[] data) throws IOException {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data, 0, data.length, options);
        options.inJustDecodeBounds = false;
        options.inSampleSize = Math.max(1, Math.max(options.outWidth, options.outHeight) / 800);
        Bitmap picture = BitmapFactory.decodeByteArray(data, 0, data.length, options);
        if (picture == null) throw new IOException("Não consegui ler esta foto.");
        return picture;
    }

    protected void imagem(Uri uri) {
        // Outro aplicativo escolhe este endereço, e ele seria aberto com as permissões do Taskfy.
        boolean own = uri.getAuthority() != null && uri.getAuthority().contains(getPackageName());
        if (!"content".equals(uri.getScheme()) || own) {
            terminar("Não consegui ler esta foto.");
            return;
        }
        // A permissão para ler a foto vale enquanto esta tela existe.
        new Thread(() -> {
            try {
                byte[] data = preparar(uri);
                if (deFora()) {
                    Bitmap small = miniatura(data);
                    runOnUiThread(() -> {
                        if (!isFinishing() && !isDestroyed()) perguntar("", small, (line) -> line.mandarImagem(data));
                    });
                    return;
                }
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

    protected void terminar(String text) {
        runOnUiThread(() -> {
            Toast.makeText(getApplicationContext(), text, Toast.LENGTH_LONG).show();
            finish();
        });
    }
}
