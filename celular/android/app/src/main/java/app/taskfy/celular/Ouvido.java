package app.taskfy.celular;

import android.content.Context;
import java.io.File;
import java.io.IOException;
import java.util.List;
import org.vosk.Model;
import org.vosk.Recognizer;

/** O detector da chamada "Irmã Olho", com o Vosk (Apache 2.0). Roda no aparelho, sem internet, e não guarda o som. */
final class Ouvido {

    private static final int QUIETO = 6000; // Passos sem nada para ouvir até o detector sair da memória: dez minutos.

    private final File pasta;
    private Model modelo;
    private Recognizer vosk;
    private final Chamado.Portao portao = new Chamado.Portao();
    private int espera;
    private int quieto;
    private boolean perto;

    static File pasta(Context context) {
        return new File(context.getFilesDir(), "chamada");
    }

    Ouvido(Context context) throws IOException {
        pasta = pasta(context);
        if (!Modelo.pronto(pasta)) throw new IOException("Falta baixar o detector. Desligue e ligue de novo.");
    }

    /** Só quando há o que ouvir, porque o detector ocupa bastante memória. */
    private void abrir() throws IOException {
        try {
            modelo = new Model(pasta.getPath());
            vosk = new Recognizer(modelo, 16_000, Chamado.gramatica());
        } catch (LinkageError error) {
            throw new IOException("Este celular não consegue usar o detector.", error);
        }
        vosk.setWords(true);
    }

    /** Nada para ouvir agora, então o microfone pode ser lido em pedaços maiores e o processador acorda menos. */
    boolean calmo() {
        return quieto > 20;
    }

    /** Recebe um passo de som, com `Chamado.PASSO` amostras. Devolve se a chamada foi dita agora. */
    boolean ouvir(short[] step) throws IOException {
        List<short[]> steps = portao.passar(step, perto);
        if (steps == null) return acabou();
        if (steps.isEmpty()) {
            if (++quieto == QUIETO) fechar();
            return false;
        }
        quieto = 0;
        if (vosk == null) abrir();
        for (short[] part : steps) {
            if (vosk.acceptWaveForm(part, part.length)) {
                espera = 0;
                perto = false;
                if (Chamado.chamou(vosk.getResult())) return true;
            } else if (espera > 0) {
                if (--espera == 0 && acabou()) return true;
            } else {
                String partial = vosk.getPartialResult();
                perto = Chamado.perto(partial);
                if (Chamado.parece(partial)) espera = Chamado.ESPERA;
            }
        }
        return false;
    }

    private boolean acabou() {
        espera = 0;
        perto = false;
        return Chamado.chamou(vosk.getFinalResult());
    }

    void fechar() {
        if (vosk != null) vosk.close();
        if (modelo != null) modelo.close();
        vosk = null;
        modelo = null;
    }
}
