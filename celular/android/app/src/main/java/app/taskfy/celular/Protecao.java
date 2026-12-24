package app.taskfy.celular;

import android.app.KeyguardManager;
import android.app.admin.DevicePolicyManager;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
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
        "apps", Settings.ACTION_APPLICATION_SETTINGS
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
        facts.put("listeners", new JSArray(NotificationManagerCompat.getEnabledListenerPackages(context)));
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
        String action = TELAS.getOrDefault(page, Settings.ACTION_SETTINGS);
        try {
            context.startActivity(new Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException | SecurityException error) {
            context.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
    }
}
