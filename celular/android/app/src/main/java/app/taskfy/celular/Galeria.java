package app.taskfy.celular;

import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import androidx.core.content.FileProvider;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Locale;

/** Leva um arquivo do Taskfy à galeria ou a outro aplicativo que a pessoa escolher. */
final class Galeria {

    private Galeria() {}

    static String tipo(String name) {
        String extension = name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
        String type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension);
        return type == null ? "application/octet-stream" : type;
    }

    /** Copia uma foto ou um vídeo. Antes do Android 10 isso exigiria acesso a todos os arquivos, então não faz. */
    static boolean guardar(Context context, File file, String name) throws IOException {
        String type = tipo(name);
        boolean video = type.startsWith("video/");
        if (Build.VERSION.SDK_INT < 29 || !(video || type.startsWith("image/"))) return false;
        Uri place = video
            ? MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            : MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY);
        ContentValues values = new ContentValues();
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        values.put(MediaStore.MediaColumns.MIME_TYPE, type);
        values.put(MediaStore.MediaColumns.RELATIVE_PATH, video ? "Movies/Taskfy" : "Pictures/Taskfy");
        values.put(MediaStore.MediaColumns.IS_PENDING, 1);
        ContentResolver resolver = context.getContentResolver();
        Uri item = resolver.insert(place, values);
        if (item == null) throw new IOException("A galeria não aceitou o arquivo.");
        try (InputStream input = new FileInputStream(file); OutputStream output = resolver.openOutputStream(item)) {
            if (output == null) throw new IOException("A galeria não aceitou o arquivo.");
            byte[] buffer = new byte[256 * 1024];
            for (int count; (count = input.read(buffer)) >= 0; ) output.write(buffer, 0, count);
        } catch (IOException error) {
            resolver.delete(item, null, null);
            throw error;
        }
        values.clear();
        values.put(MediaStore.MediaColumns.IS_PENDING, 0);
        resolver.update(item, values, null, null);
        return true;
    }

    /** O outro aplicativo recebe acesso só a este arquivo, e só para ler. */
    static void entregar(Context context, File file, String name, boolean share) throws IOException {
        Uri uri = FileProvider.getUriForFile(context, context.getPackageName() + ".fileprovider", file, name);
        Intent intent = new Intent(share ? Intent.ACTION_SEND : Intent.ACTION_VIEW);
        if (share) intent.setType(tipo(name)).putExtra(Intent.EXTRA_STREAM, uri);
        else intent.setDataAndType(uri, tipo(name));
        intent.setClipData(android.content.ClipData.newRawUri(name, uri));
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            context.startActivity(share ? Intent.createChooser(intent, null) : intent);
        } catch (ActivityNotFoundException error) {
            throw new IOException("Nenhum aplicativo deste celular abre este tipo de arquivo.", error);
        }
    }
}
