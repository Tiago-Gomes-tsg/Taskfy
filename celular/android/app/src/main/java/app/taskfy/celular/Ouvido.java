package app.taskfy.celular;

import android.content.Context;
import java.io.File;
import java.io.IOException;
import java.util.List;
import org.vosk.Model;
import org.vosk.Recognizer;

/** O detector da chamada "Irmã Olho", com o Vosk (Apache 2.0). Roda no aparelho, sem internet, e não guarda o som. */
final class Ouvido {

    private final Model modelo;
    private final Recognizer vosk;
    private final Chamado.Portao portao = new Chamado.Portao();
    private int espera;

    static File pasta(Context context) {
        return new File(context.getFilesDir(), "chamada");
    }

    Ouvido(Context context) throws IOException {
        File folder = pasta(context);
        if (!Modelo.pronto(folder)) throw new IOException("Falta baixar o detector. Desligue e ligue de novo.");
        try {
            modelo = new Model(folder.getPath());
            vosk = new Recognizer(modelo, 16_000, Chamado.gramatica());
        } catch (LinkageError error) {
            throw new IOException("Este celular não consegue usar o detector.", error);
        }
        vosk.setWords(true);
    }

    /** Recebe um passo de som, com `Chamado.PASSO` amostras. Devolve se a chamada foi dita agora. */
    boolean ouvir(short[] step) {
        List<short[]> steps = portao.passar(step);
        if (steps == null) return acabou();
        for (short[] part : steps) {
            if (vosk.acceptWaveForm(part, part.length)) {
                espera = 0;
                if (Chamado.chamou(vosk.getResult())) return true;
            } else if (espera > 0) {
                if (--espera == 0 && acabou()) return true;
            } else if (Chamado.parece(vosk.getPartialResult())) espera = Chamado.ESPERA;
        }
        return false;
    }

    private boolean acabou() {
        espera = 0;
        return Chamado.chamou(vosk.getFinalResult());
    }

    void fechar() {
        vosk.close();
        modelo.close();
    }
}
