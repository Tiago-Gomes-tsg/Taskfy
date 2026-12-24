package app.taskfy.celular;

import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.ArrayList;

/**
 * Ouve com o que já vem no Android. Quem fala é a voz de src/voz. O microfone só liga quando a pessoa aperta para
 * falar. Prefere o reconhecimento que funciona dentro do aparelho, e só usa o serviço de voz do sistema quando falta o português nele.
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

    private final Context context;
    private SpeechRecognizer escuta;
    private Ouvinte ouvinte;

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

    void fechar() {
        cancelar();
    }
}
