package app.taskfy.celular;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.IntentSenderRequest;
import androidx.activity.result.contract.ActivityResultContracts;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.android.gms.auth.api.identity.AuthorizationClient;
import com.google.android.gms.auth.api.identity.AuthorizationRequest;
import com.google.android.gms.auth.api.identity.AuthorizationResult;
import com.google.android.gms.auth.api.identity.ClearTokenRequest;
import com.google.android.gms.auth.api.identity.Identity;
import com.google.android.gms.common.api.ApiException;
import com.google.android.gms.common.api.CommonStatusCodes;
import com.google.android.gms.common.api.Scope;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.json.JSONException;

/**
 * O acesso à conta do Google, pedido ao próprio Android. O Google Play Services guarda a autorização,
 * e o Taskfy só recebe uma chave que vale cerca de uma hora e nunca vai para o disco.
 */
@CapacitorPlugin(name = "TaskfyGoogle")
public class GoogleConta extends Plugin {

    /** A pessoa precisa aceitar o acesso em uma tela do Google. */
    private static final String ENTRAR = "ENTRAR";

    private ActivityResultLauncher<IntentSenderRequest> tela;
    private PluginCall esperando;

    @Override
    public void load() {
        tela = bridge.registerForActivityResult(new ActivityResultContracts.StartIntentSenderForResult(), (result) -> {
            PluginCall call = esperando;
            esperando = null;
            if (call == null) return;
            if (result.getResultCode() != Activity.RESULT_OK && result.getData() == null) {
                call.reject("O acesso não foi aceito.");
                return;
            }
            try {
                entregar(call, cliente().getAuthorizationResultFromIntent(result.getData()));
            } catch (ApiException error) {
                recusar(call, error);
            }
        });
    }

    private AuthorizationClient cliente() {
        return Identity.getAuthorizationClient(getActivity());
    }

    /** Uma chave para os acessos pedidos. Com `ask`, abre a tela do Google quando a pessoa ainda não aceitou. */
    @PluginMethod
    public void access(PluginCall call) {
        List<Scope> scopes = new ArrayList<>();
        try {
            for (Object scope : call.getArray("scopes", new JSArray()).toList()) scopes.add(new Scope(String.valueOf(scope)));
        } catch (JSONException error) {
            call.reject("Pedido inválido.", error);
            return;
        }
        if (scopes.isEmpty()) {
            call.reject("Escolha o que conectar.");
            return;
        }
        boolean ask = Boolean.TRUE.equals(call.getBoolean("ask", false));
        cliente()
            .authorize(AuthorizationRequest.builder().setRequestedScopes(scopes).build())
            .addOnSuccessListener((result) -> {
                PendingIntent page = result.getPendingIntent();
                if (!result.hasResolution() || page == null) entregar(call, result);
                else if (!ask) call.reject("O acesso ao Google venceu ou foi retirado. Conecte de novo.", ENTRAR);
                else abrir(call, page);
            })
            .addOnFailureListener((error) -> recusar(call, error));
    }

    private void abrir(PluginCall call, PendingIntent page) {
        if (esperando != null) esperando.reject("O acesso foi pedido de novo.");
        esperando = call;
        tela.launch(new IntentSenderRequest.Builder(page.getIntentSender()).build());
    }

    private static void entregar(PluginCall call, AuthorizationResult result) {
        if (result.getAccessToken() == null) {
            call.reject("O Google não entregou o acesso. Tente de novo.");
            return;
        }
        call.resolve(new JSObject().put("token", result.getAccessToken()).put("scopes", new JSArray(result.getGrantedScopes())));
    }

    private static void recusar(PluginCall call, Exception error) {
        int code = error instanceof ApiException ? ((ApiException) error).getStatusCode() : CommonStatusCodes.ERROR;
        String text = switch (code) {
            case CommonStatusCodes.CANCELED -> "O acesso não foi aceito.";
            case CommonStatusCodes.NETWORK_ERROR, CommonStatusCodes.TIMEOUT -> "Sem internet para falar com o Google.";
            case CommonStatusCodes.DEVELOPER_ERROR -> "O Google não reconheceu este aplicativo. Confira o nome do pacote e o SHA-1 no cadastro e espere uns minutos.";
            case CommonStatusCodes.API_NOT_CONNECTED -> "Este celular não tem o Google Play Services, que é por onde o acesso é pedido.";
            default -> "O Google não concluiu o acesso (" + code + "). Tente de novo.";
        };
        call.reject(text, String.valueOf(code), error);
    }

    /** Tira da memória do Android uma chave que o Google recusou, para a próxima ser nova. */
    @PluginMethod
    public void forget(PluginCall call) {
        String token = call.getString("token", "");
        if (token == null || token.isEmpty()) {
            call.resolve();
            return;
        }
        cliente().clearToken(ClearTokenRequest.builder().setToken(token).build()).addOnCompleteListener((done) -> call.resolve());
    }

    /** O que o cadastro no Google pede sobre este aplicativo. Nada disso é segredo. */
    @PluginMethod
    @SuppressWarnings("deprecation")
    public void identity(PluginCall call) {
        try {
            String name = getContext().getPackageName();
            PackageManager manager = getContext().getPackageManager();
            Signature[] signatures;
            if (Build.VERSION.SDK_INT >= 28) {
                PackageInfo info = manager.getPackageInfo(name, PackageManager.GET_SIGNING_CERTIFICATES);
                signatures = info.signingInfo.getApkContentsSigners();
            } else {
                signatures = manager.getPackageInfo(name, PackageManager.GET_SIGNATURES).signatures;
            }
            StringBuilder sha1 = new StringBuilder();
            for (byte part : MessageDigest.getInstance("SHA-1").digest(signatures[0].toByteArray())) {
                if (sha1.length() > 0) sha1.append(':');
                sha1.append(String.format(Locale.ROOT, "%02X", part));
            }
            call.resolve(new JSObject().put("name", name).put("sha1", sha1.toString()));
        } catch (Exception error) {
            call.reject("Não consegui ler a assinatura do aplicativo.", error);
        }
    }
}
