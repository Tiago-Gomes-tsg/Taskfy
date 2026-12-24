package app.taskfy.celular;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Grava arquivos e confere o conteúdo. */
final class Baixar {

    interface Andamento {
        void chegou(long bytes);
    }

    private Baixar() {}

    static File parcial(File target) {
        return new File(target.getPath() + ".part");
    }

    /**
     * Guarda uma cópia de outro aparelho só se o conteúdo for o esperado. Se a rede cair, o que chegou fica, e a
     * próxima tentativa continua dali.
     */
    static void salvar(Fluxo from, File target, String sha256, long size, Andamento progress) throws IOException {
        File partial = parcial(target);
        if (partial.length() > size) partial.delete();
        MessageDigest digest = novo();
        byte[] buffer = new byte[256 * 1024];
        long total = 0;
        if (partial.isFile()) {
            try (FileInputStream before = new FileInputStream(partial)) {
                for (int count; (count = before.read(buffer)) >= 0; total += count) digest.update(buffer, 0, count);
            }
        }
        try (InputStream input = from; FileOutputStream output = new FileOutputStream(partial, true)) {
            from.skip(total);
            for (int count; (count = input.read(buffer)) >= 0; ) {
                total += count;
                digest.update(buffer, 0, count);
                output.write(buffer, 0, count);
                if (progress != null) progress.chegou(total);
            }
            output.getFD().sync();
        }
        if (!Conexao.hex(digest.digest()).equals(sha256)) {
            partial.delete();
            throw new IOException("O arquivo mudou no outro aparelho. Atualize a lista e tente de novo.");
        }
        if (!partial.renameTo(target)) throw new IOException("Não consegui guardar o arquivo.");
    }

    /** Grava tudo o que chegar e devolve a impressão digital do conteúdo. */
    static String gravar(InputStream from, File target, long limit, Andamento progress) throws IOException {
        MessageDigest digest = novo();
        try (InputStream input = from; FileOutputStream output = new FileOutputStream(target)) {
            byte[] buffer = new byte[256 * 1024];
            long total = 0;
            for (int count; (count = input.read(buffer)) >= 0; ) {
                total += count;
                if (total > limit) throw new IOException("O arquivo é grande demais (limite de 2 GB).");
                digest.update(buffer, 0, count);
                output.write(buffer, 0, count);
                if (progress != null) progress.chegou(total);
            }
            output.getFD().sync();
        }
        return Conexao.hex(digest.digest());
    }

    static String impressao(File file) throws IOException {
        MessageDigest digest = novo();
        try (FileInputStream input = new FileInputStream(file)) {
            byte[] buffer = new byte[256 * 1024];
            for (int count; (count = input.read(buffer)) >= 0; ) digest.update(buffer, 0, count);
        }
        return Conexao.hex(digest.digest());
    }

    private static MessageDigest novo() throws IOException {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException error) {
            throw new IOException(error);
        }
    }
}
