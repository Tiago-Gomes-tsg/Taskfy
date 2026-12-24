import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const ler = (nome) => readFileSync(new URL(`../android/${nome}`, import.meta.url), 'utf8');

// Sem essa linha o Android usa o compileSdk, e no Android 17 o aplicativo deixa de achar os aparelhos no Wi-Fi.
test('o aplicativo mira a versão do Android escolhida', () => {
  assert.match(ler('app/build.gradle'), /targetSdkVersion rootProject\.ext\.targetSdkVersion/);
  assert.match(ler('variables.gradle'), /targetSdkVersion = 36\b/);
});

// O Play Protect pode recusar, fora da loja, a instalação de quem pede para ler as notificações ou o SMS. E as
// notificações ficam só no celular, por escolha.
test('o aplicativo não pede para ler notificações, SMS nem a tela dos outros', () => {
  const pedidos = ler('app/src/main/AndroidManifest.xml');
  assert.doesNotMatch(pedidos, /NOTIFICATION_LISTENER|_SMS|ACCESSIBILITY/);
  assert.doesNotMatch(ler('app/build.gradle'), /productFlavors/);
});

test('a tela do celular só é mostrada por um serviço do tipo certo, fechado para outros aplicativos', () => {
  const comum = ler('app/src/main/AndroidManifest.xml')
  assert.match(comum, /FOREGROUND_SERVICE_MEDIA_PROJECTION/)
  assert.match(comum, /"\.TelaService"\s+android:exported="false"\s+android:foregroundServiceType="mediaProjection"/)
})
