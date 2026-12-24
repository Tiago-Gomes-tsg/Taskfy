package app.taskfy.celular;

import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeWebChromeClient;

/** O Capacitor recusa a tela cheia dos vídeos. Aqui ela funciona, deitada e sem deixar a tela apagar. */
final class TelaCheia extends BridgeWebChromeClient {

    private final Bridge bridge;
    private FrameLayout frame;
    private CustomViewCallback closing;

    TelaCheia(Bridge bridge) {
        super(bridge);
        this.bridge = bridge;
    }

    @Override
    public void onShowCustomView(View view, CustomViewCallback callback) {
        if (frame != null) {
            callback.onCustomViewHidden();
            return;
        }
        closing = callback;
        frame = new FrameLayout(bridge.getActivity());
        frame.setBackgroundColor(Color.BLACK);
        frame.setKeepScreenOn(true);
        frame.addView(view);
        ViewGroup root = (ViewGroup) bridge.getActivity().getWindow().getDecorView();
        root.addView(frame, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        barras().setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        barras().hide(WindowInsetsCompat.Type.systemBars());
        bridge.getActivity().setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
    }

    @Override
    public void onHideCustomView() {
        if (frame == null) return;
        ((ViewGroup) frame.getParent()).removeView(frame);
        frame.removeAllViews();
        frame = null;
        barras().show(WindowInsetsCompat.Type.systemBars());
        bridge.getActivity().setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
        closing.onCustomViewHidden();
        closing = null;
    }

    private WindowInsetsControllerCompat barras() {
        return WindowCompat.getInsetsController(bridge.getActivity().getWindow(), bridge.getWebView());
    }
}
