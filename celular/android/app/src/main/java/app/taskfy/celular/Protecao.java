package app.taskfy.celular;

import android.app.KeyguardManager;
import android.app.admin.DevicePolicyManager;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.wifi.WifiInfo;
import android.os.Build;
import android.provider.Settings;
import androidx.core.app.NotificationManagerCompat;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;

/** O que o Android conta sobre a proteção do celular. As regras ficam em src/protecao.js, e nada é mudado aqui. */
final class Protecao {

    /** As únicas telas de configuração que a página pode abrir. */
    private static final Map<String, String> TELAS = Map.of(
        "security", Settings.ACTION_SECURITY_SETTINGS,
        "update", "android.settings.SYSTEM_UPDATE_SETTINGS",
        "developer", Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS,
        "accessibility", Settings.ACTION_ACCESSIBILITY_SETTINGS,
        "notifications", Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS,
        "wifi", Settings.ACTION_WIFI_SETTINGS,
        "sources", Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
        "apps", Settings.ACTION_APPLICATION_SETTINGS,
        "quiet", "android.settings.ZEN_MODE_SETTINGS",
        "battery", Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS
    );

    private Protecao() {}

    static JSObject fatos(Context context) {
        JSObject facts = new JSObject();
        facts.put("lock", context.getSystemService(KeyguardManager.class).isDeviceSecure());
        facts.put("patch", Build.VERSION.SECURITY_PATCH);
        facts.put("encryption", context.getSystemService(DevicePolicyManager.class).getStorageEncryptionStatus());
        facts.put("debugging", Settings.Global.getInt(context.getContentResolver(), Settings.Global.ADB_ENABLED, 0) != 0);
        String enabled = Settings.Secure.getString(context.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        Set<String> services = new LinkedHashSet<>();
        for (String item : (enabled == null ? "" : enabled).split(":")) {
            ComponentName name = ComponentName.unflattenFromString(item);
            if (name != null) services.add(name.getPackageName());
        }
        facts.put("accessibility", new JSArray(services));
        Set<String> listeners = new LinkedHashSet<>(NotificationManagerCompat.getEnabledListenerPackages(context));
        facts.put("listeners", new JSArray(listeners));
        Integer wifi = wifi(context);
        if (wifi != null) facts.put("wifi", wifi);
        return facts;
    }

    /** O tipo de proteção do Wi-Fi em uso, ou nada fora do Wi-Fi e em Android antigo. */
    private static Integer wifi(Context context) {
        if (Build.VERSION.SDK_INT < 31) return null;
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        NetworkCapabilities network = manager.getNetworkCapabilities(manager.getActiveNetwork());
        if (network == null || !(network.getTransportInfo() instanceof WifiInfo info)) return null;
        return info.getCurrentSecurityType();
    }

    static void abrir(Context context, String page) {
        Uri own = Uri.fromParts("package", context.getPackageName(), null);
        // Os detalhes do próprio Taskfy, onde cada fabricante põe os limites dele.
        if (page.equals("taskfy")) {
            context.startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, own).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return;
        }
        if (page.equals("notices")) {
            Intent notices = new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.getPackageName());
            context.startActivity(notices.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return;
        }
        if (page.equals("exact") && Build.VERSION.SDK_INT >= 31) {
            try {
                context.startActivity(new Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, own).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return;
            } catch (ActivityNotFoundException | SecurityException ignored) {
                // Segue para as configurações.
            }
        }
        if (page.equals("overlay")) {
            context.startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, own).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return;
        }
        if (page.equals("battery")) {
            try {
                // O Android pergunta com sim ou não. Onde essa pergunta não existe, abre a lista de sempre.
                context.startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, own).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return;
            } catch (ActivityNotFoundException | SecurityException ignored) {
                // Segue para a lista.
            }
        }
        String action = TELAS.getOrDefault(page, Settings.ACTION_SETTINGS);
        try {
            context.startActivity(new Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException | SecurityException error) {
            context.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
    }
}
