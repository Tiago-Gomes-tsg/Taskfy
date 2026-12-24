package app.taskfy.celular;

import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.function.Consumer;

/**
 * Ouve e fala com o que já vem no Android. O microfone só liga quando a pessoa aperta para falar. Prefere o
 * reconhecimento que funciona dentro do aparelho, e só usa o serviço de voz do sistema quando falta o português nele.
 */
final class Voz {

    /** O que acontece durante a escuta. Tudo chega na thread da tela. */
    interface Ouvinte {
        void ouvindo(boolean noAparelho);
        void parcial(String text);
        void volume(int level);
        void fim(String text, String error);
    }

    private static final String IDIOMA = "pt-BR";
    private static final Locale BRASIL = Locale.forLanguageTag(IDIOMA);

    private final Context context;
    private final Handler tela = new Handler(Looper.getMainLooper());
    private SpeechRecognizer escuta;
    private Ouvinte ouvinte;
    private TextToSpeech fala;
    private boolean pronta;
    private final List<Runnable> esperando = new ArrayList<>();
    private int pedido;
    private Consumer<Boolean> aoCalar;

    Voz(Context context) {
        this.context = context;
    }

    private boolean temNoAparelho() {
        return Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context);
    }

    void ouvir(Ouvinte listener) {
        cancelar();
        ouvinte = listener;
        if (temNoAparelho()) comecar(true);
        else if (SpeechRecognizer.isRecognitionAvailable(context)) comecar(false);
        else acabar("", "Este celular não tem reconhecimento de voz. Instale o Reconhecimento e síntese de fala do Google.");
    }

    private void comecar(boolean noAparelho) {
        SpeechRecognizer atual = noAparelho && Build.VERSION.SDK_INT >= 31
            ? SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
            : SpeechRecognizer.createSpeechRecognizer(context);
        escuta = atual;
        atual.setRecognitionListener(new RecognitionListener() {
            @Override
            public void onReadyForSpeech(Bundle params) {
                if (escuta == atual) ouvinte.ouvindo(noAparelho);
            }

            @Override
            public void onBeginningOfSpeech() {}

            @Override
            public void onRmsChanged(float decibels) {
                // Costuma ir de -2 a 10.
                if (escuta == atual) ouvinte.volume(Math.max(0, Math.min(100, Math.round((decibels + 2) * 100 / 12))));
            }

            @Override
            public void onBufferReceived(byte[] buffer) {}

            @Override
            public void onEndOfSpeech() {}

            @Override
            public void onError(int error) {
                if (escuta != atual) return;
                // 12 e 13: o idioma não existe ou não foi baixado no reconhecimento do aparelho.
                if (noAparelho && (error == 12 || error == 13) && SpeechRecognizer.isRecognitionAvailable(context)) {
                    atual.destroy();
                    comecar(false);
                    return;
                }
                acabar("", motivo(error));
            }

            @Override
            public void onResults(Bundle results) {
                if (escuta == atual) acabar(texto(results), "");
            }

            @Override
            public void onPartialResults(Bundle results) {
                if (escuta == atual && !texto(results).isEmpty()) ouvinte.parcial(texto(results));
            }

            @Override
            public void onEvent(int type, Bundle params) {}
        });
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, IDIOMA)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        atual.startListening(intent);
    }

    private static String texto(Bundle results) {
        ArrayList<String> found = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        return found == null || found.isEmpty() || found.get(0) == null ? "" : found.get(0).trim();
    }

    private static String motivo(int error) {
        switch (error) {
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT:
                return "Não ouvi nada. Tente de novo, mais perto do celular.";
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS:
                return "O Taskfy não pode usar o microfone. Libere nas permissões do aplicativo.";
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT:
                return "O reconhecimento deste celular precisa de internet, e ela não respondeu.";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY:
                return "O microfone está ocupado. Tente de novo em instantes.";
            default:
                return "Não entendi a fala. Tente de novo.";
        }
    }

    private void acabar(String text, String error) {
        Ouvinte quem = ouvinte;
        soltar();
        if (quem != null) quem.fim(text, text.isEmpty() && error.isEmpty() ? motivo(SpeechRecognizer.ERROR_NO_MATCH) : error);
    }

    /** Termina a gravação e espera o texto. */
    void terminar() {
        if (escuta != null) escuta.stopListening();
    }

    /** Esquece o que foi dito. Quem esperava recebe um texto vazio. */
    void cancelar() {
        if (escuta != null) escuta.cancel();
        Ouvinte quem = ouvinte;
        soltar();
        if (quem != null) quem.fim("", "");
    }

    private void soltar() {
        if (escuta != null) escuta.destroy();
        escuta = null;
        ouvinte = null;
    }

    /** `name` é a voz escolhida, ou vazio para a melhor. `done` recebe se falou até o fim. */
    void falar(String text, String name, float tom, float ritmo, float volume, Consumer<Boolean> done) {
        calar();
        aoCalar = done;
        int meu = ++pedido;
        abrir(() -> {
            if (meu != pedido) return;
            if (!pronta) {
                calou(meu, false);
                return;
            }
            usar(name);
            fala.setPitch(tom);
            fala.setSpeechRate(ritmo);
            dizer(text, volume, meu);
        });
    }

    /** As vozes do Brasil que funcionam sem internet, para a resposta não sair do celular. */
    void vozes(Consumer<List<Voice>> done) {
        abrir(() -> done.accept(pronta ? doBrasil() : List.of()));
    }

    /** Liga o leitor do Android, se ainda não estiver ligado. Quem pede enquanto ele liga espera junto. */
    private void abrir(Runnable then) {
        if (fala != null && pronta) {
            then.run();
            return;
        }
        esperando.add(then);
        if (esperando.size() > 1) return;
        if (fala != null) fala.shutdown();
        fala = new TextToSpeech(context, status -> tela.post(() -> {
            pronta = status == TextToSpeech.SUCCESS && fala != null && preparar();
            List<Runnable> all = new ArrayList<>(esperando);
            esperando.clear();
            for (Runnable one : all) one.run();
        }));
    }

    private List<Voice> doBrasil() {
        List<Voice> found = new ArrayList<>();
        Set<Voice> voices = fala.getVoices();
        for (Voice voice : voices == null ? Set.<Voice>of() : voices) {
            if (voice.getLocale().equals(BRASIL) && !voice.isNetworkConnectionRequired()) found.add(voice);
        }
        // As femininas primeiro, quando a voz conta isso, e depois as melhores.
        found.sort(Comparator.comparing((Voice voice) -> !feminina(voice))
            .thenComparing(voice -> -voice.getQuality()).thenComparing(Voice::getName));
        return found;
    }

    /** O Android não tem este dado. Alguns fabricantes escrevem no nome ou nas características. */
    static boolean feminina(Voice voice) {
        return (voice.getName() + voice.getFeatures()).toLowerCase(Locale.ROOT).contains("female");
    }

    private void usar(String name) {
        List<Voice> found = doBrasil();
        if (found.isEmpty()) return;
        Voice chosen = found.get(0);
        for (Voice voice : found) if (voice.getName().equals(name)) chosen = voice;
        fala.setVoice(chosen);
    }

    private boolean preparar() {
        if (fala.setLanguage(BRASIL) < TextToSpeech.LANG_AVAILABLE) return false;
        fala.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override
            public void onStart(String id) {}

            @Override
            public void onDone(String id) {
                tela.post(() -> calou(Integer.parseInt(id), true));
            }

            @Override
            public void onError(String id) {
                tela.post(() -> calou(Integer.parseInt(id), false));
            }
        });
        return true;
    }

    private void dizer(String text, float volume, int id) {
        Bundle how = new Bundle();
        how.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, volume);
        String some = text.substring(0, Math.min(text.length(), TextToSpeech.getMaxSpeechInputLength() - 1));
        if (fala.speak(some, TextToSpeech.QUEUE_FLUSH, how, String.valueOf(id)) != TextToSpeech.SUCCESS) calou(id, false);
    }

    private void calou(int id, boolean spoke) {
        if (id != pedido || aoCalar == null) return;
        Consumer<Boolean> done = aoCalar;
        aoCalar = null;
        done.accept(spoke);
    }

    void calar() {
        if (fala != null && pronta) fala.stop();
        calou(pedido, false);
    }

    void fechar() {
        cancelar();
        calar();
        pedido++;
        esperando.clear();
        if (fala != null) fala.shutdown();
        fala = null;
    }
}
