package app.taskfy.celular;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** O modelo de português do detector da chamada, baixado uma vez, quando a pessoa liga. Sem código do Android. */
final class Modelo {

    static final String ENDERECO = "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip";
    static final long TAMANHO = 32_453_112;
    static final String IMPRESSAO = "6e1ce909032e1afa7a88e68a3d628ecafff302bdf195befab308826c395e93b7";
    private static final long MAIOR = 120_000_000;

    private Modelo() {}

    static boolean pronto(File folder) {
        return new File(folder, "final.mdl").isFile();
    }

    static synchronized void baixar(File folder, Baixar.Andamento progress) throws IOException {
        if (pronto(folder)) return;
        File parent = folder.getParentFile();
        if (parent.getUsableSpace() < MAIOR + TAMANHO) throw new IOException("Não há espaço livre para o detector.");
        File packed = new File(parent, "chamada.zip.part");
        try {
            HttpURLConnection connection = Internet.abrir(ENDERECO, null, null, null, null);
            String print;
            try {
                print = Baixar.gravar(connection.getInputStream(), packed, TAMANHO, progress);
            } finally {
                connection.disconnect();
            }
            if (!print.equals(IMPRESSAO)) throw new IOException("O arquivo baixado não confere com o original. Nada foi instalado.");
            abrir(packed, folder);
        } finally {
            packed.delete();
        }
    }

    /** Tira a pasta de fora do pacote e só troca de lugar quando tudo deu certo. */
    static void abrir(File packed, File folder) throws IOException {
        File fresh = new File(folder.getPath() + "-novo");
        apagar(fresh);
        String root = fresh.getCanonicalPath() + File.separator;
        long total = 0;
        try (ZipInputStream input = new ZipInputStream(new FileInputStream(packed))) {
            byte[] buffer = new byte[64 * 1024];
            for (ZipEntry entry; (entry = input.getNextEntry()) != null; ) {
                String name = entry.getName().substring(entry.getName().indexOf('/') + 1);
                if (entry.isDirectory() || name.isEmpty()) continue;
                File target = new File(fresh, name);
                if (!target.getCanonicalPath().startsWith(root)) throw new IOException("O pacote do detector não é o esperado.");
                target.getParentFile().mkdirs();
                try (FileOutputStream output = new FileOutputStream(target)) {
                    for (int count; (count = input.read(buffer)) >= 0; output.write(buffer, 0, count)) {
                        total += count;
                        if (total > MAIOR) throw new IOException("O pacote do detector não é o esperado.");
                    }
                }
            }
        } catch (IOException error) {
            apagar(fresh);
            throw error;
        }
        apagar(folder);
        if (!pronto(fresh) || !fresh.renameTo(folder)) {
            apagar(fresh);
            throw new IOException("Não consegui guardar o detector.");
        }
    }

    static void apagar(File file) {
        File[] inside = file.listFiles();
        if (inside != null) for (File item : inside) apagar(item);
        file.delete();
    }
}
