import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const ler = (nome) => readFileSync(new URL(`../android/${nome}`, import.meta.url), 'utf8');

// Sem essa linha o Android usa o compileSdk, e no Android 17 o aplicativo deixa de achar os aparelhos no Wi-Fi.
test('o aplicativo mira a versão do Android escolhida', () => {
  assert.match(ler('app/build.gradle'), /targetSdkVersion rootProject\.ext\.targetSdkVersion/);
  assert.match(ler('variables.gradle'), /targetSdkVersion = 36\b/);
});
