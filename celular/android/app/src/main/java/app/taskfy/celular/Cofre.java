package app.taskfy.celular;

import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Cifra as senhas com uma chave do cofre do Android. A chave não sai dele, então uma cópia dos dados não abre em outro lugar. */
final class Cofre {

    private static final String LOJA = "AndroidKeyStore";
    private static final String NOME = "taskfy.contas";
    private static final String FORMA = "AES/GCM/NoPadding";
    private static final int SELO = 128;

    private Cofre() {}

    private static synchronized SecretKey chave(boolean criar) throws Exception {
        KeyStore store = KeyStore.getInstance(LOJA);
        store.load(null);
        SecretKey key = (SecretKey) store.getKey(NOME, null);
        if (key != null) return key;
        if (!criar) throw new GeneralSecurityException("A chave do cofre não existe mais.");
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, LOJA);
        generator.init(new KeyGenParameterSpec.Builder(NOME, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build());
        return generator.generateKey();
    }

    static String fechar(String text) throws Exception {
        Cipher cipher = Cipher.getInstance(FORMA);
        cipher.init(Cipher.ENCRYPT_MODE, chave(true)); // O próprio cofre sorteia o começo, e nunca o repete.
        byte[] closed = cipher.doFinal(text.getBytes(StandardCharsets.UTF_8));
        return Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + "." + Base64.encodeToString(closed, Base64.NO_WRAP);
    }

    static String abrir(String text) throws Exception {
        String[] parts = text.split("\\.", 2);
        if (parts.length != 2) throw new GeneralSecurityException("O cofre está estragado.");
        Cipher cipher = Cipher.getInstance(FORMA);
        cipher.init(Cipher.DECRYPT_MODE, chave(false), new GCMParameterSpec(SELO, Base64.decode(parts[0], Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), StandardCharsets.UTF_8);
    }
}
