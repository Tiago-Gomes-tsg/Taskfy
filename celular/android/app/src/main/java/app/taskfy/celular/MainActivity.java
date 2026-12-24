package app.taskfy.celular;

import android.os.Bundle;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(TaskfyLink.class);
        registerPlugin(GoogleConta.class);
        super.onCreate(savedInstanceState);
        getOnBackPressedDispatcher().addCallback(
            this,
            new OnBackPressedCallback(true) {
                @Override
                public void handleOnBackPressed() {
                    // A página fecha o que estiver aberto ou volta uma tela. Na primeira, o aplicativo sai da frente.
                    getBridge()
                        .getWebView()
                        .evaluateJavascript("Boolean(window.voltar && window.voltar())", (went) -> {
                            if (!"true".equals(went)) moveTaskToBack(true);
                        });
                }
            }
        );
    }
}
