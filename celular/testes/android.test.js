import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const ler = (nome) => readFileSync(new URL(`../android/${nome}`, import.meta.url), 'utf8');

// Sem essa linha o Android usa o compileSdk, e no Android 17 o aplicativo deixa de achar os aparelhos no Wi-Fi.
test('o aplicativo mira a versão do Android escolhida', () => {
  assert.match(ler('app/build.gradle'), /targetSdkVersion rootProject\.ext\.targetSdkVersion/);
  assert.match(ler('variables.gradle'), /targetSdkVersion = 36\b/);
});

// O Play Protect pode recusar, fora da loja, a instalação de quem pede para ler os avisos ou o SMS.
test('só a versão com avisos pede para ler os avisos, e nenhuma pede SMS ou acessibilidade', () => {
  const comum = ler('app/src/main/AndroidManifest.xml');
  const avisos = ler('app/src/avisos/AndroidManifest.xml');
  assert.doesNotMatch(comum, /NOTIFICATION_LISTENER|_SMS|ACCESSIBILITY/);
  assert.match(avisos, /BIND_NOTIFICATION_LISTENER_SERVICE/);
  assert.doesNotMatch(avisos, /_SMS|ACCESSIBILITY/);
});
