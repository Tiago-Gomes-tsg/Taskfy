import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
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

test('o microfone da chamada é um serviço à parte, fechado para outros aplicativos e desligado de fábrica', () => {
  assert.match(ler('app/src/main/AndroidManifest.xml'), /"\.EscutaService"\s+android:exported="false"\s+android:foregroundServiceType="microphone"/)
  const servico = ler('app/src/main/java/app/taskfy/celular/EscutaService.java')
  assert.match(servico, /getBoolean\("chamada", false\)/)
  // Sem escolha, o microfone descansa com a tela apagada, e as opções da página são as que o serviço conhece.
  assert.match(servico, /getString\("chamadaQuando", "tela"\)/)
  const pagina = readFileSync(new URL('../src/chamada.js', import.meta.url), 'utf8')
  assert.deepEqual([...pagina.split('WHEN = ')[1].split('\n')[0].matchAll(/\['(\w+)'/g)].map((one) => one[1]), ['tela', 'tomada', 'sempre'])
  // O detector ouve tudo, então nada nele pode falar com a internet.
  for (const nome of ['EscutaService', 'Ouvido']) assert.doesNotMatch(ler(`app/src/main/java/app/taskfy/celular/${nome}.java`), /java\.net|HttpsURLConnection|Conexao/)
})

test('os avisos de prazo usam o despertador do Android, voltam depois de reiniciar e não deixam nada rodando', () => {
  const pedidos = ler('app/src/main/AndroidManifest.xml')
  assert.match(pedidos, /"\.AvisosReceiver"\s+android:exported="false"/)
  assert.match(pedidos, /USE_EXACT_ALARM/)
  const fonte = (nome) => ler(`app/src/main/java/app/taskfy/celular/${nome}.java`)
  assert.match(fonte('LigarReceiver'), /Avisos\.conferir/)
  assert.doesNotMatch(fonte('Avisos'), /startForegroundService|Timer|java\.net/)
  // As telas que um aviso ou um widget abre são as que a página aceita.
  const pagina = readFileSync(new URL('../src/avisos.js', import.meta.url), 'utf8')
  const telas = new Set([...fonte('Lembretes').matchAll(/"(tarefas|cronograma|foco)", (?:false|quiet|diaInteiro)/g)].map((um) => um[1]))
  for (const [, tela] of `${fonte('Widgets')}${fonte('Painel')}`.matchAll(/(?:abrir\(context, |study \? |: )"(hoje|tarefas|cronograma)"/g)) telas.add(tela)
  for (const [, tela] of fonte('Descanso').matchAll(/abrir\(context, "(\w+)"/g)) telas.add(tela)
  assert.deepEqual([...telas].sort(), [...pagina.split('PAGES = ')[1].split('\n')[0].matchAll(/'(\w+)'/g)].map((um) => um[1]).sort())
})

test('o descanso conta e avisa com o aplicativo fechado, sem nada rodando', () => {
  const fonte = (nome) => ler(`app/src/main/java/app/taskfy/celular/${nome}.java`)
  assert.match(fonte('Descanso'), /setAlarmClock/)
  assert.match(fonte('Descanso'), /setChronometerCountDown\(true\)/)
  assert.doesNotMatch(fonte('Descanso'), /start\w*Service|Timer|java\.net/)
  assert.match(fonte('AvisosReceiver'), /Descanso\.TOCOU[^\n]+Descanso\.tocou/)
  assert.match(fonte('TaskfyLink'), /void restSet\(/)
})

test('o cardio conta e avisa a meta com o aplicativo fechado, sem nada rodando', () => {
  const fonte = (nome) => ler(`app/src/main/java/app/taskfy/celular/${nome}.java`)
  assert.match(fonte('Cardio'), /setUsesChronometer\(true\)/)
  assert.doesNotMatch(fonte('Cardio'), /start\w*Service|Timer|java\.net/)
  assert.match(fonte('AvisosReceiver'), /Cardio\.TOCOU[^\n]+Cardio\.tocou/)
  assert.match(fonte('TaskfyLink'), /void cardioSet\(/)
})

test('os widgets não acordam o celular, não se atualizam por tempo e só o Android chama', () => {
  const pedidos = ler('app/src/main/AndroidManifest.xml')
  const fonte = ler('app/src/main/java/app/taskfy/celular/Widgets.java')
  assert.match(fonte, /setWindow\(AlarmManager\.RTC,/)
  assert.doesNotMatch(fonte, /WAKEUP|start\w*Service|java\.net/)
  for (const nome of ['dia', 'foguinho']) {
    assert.match(ler(`app/src/main/res/xml/widget_${nome}.xml`), /updatePeriodMillis="0"/)
    assert.match(pedidos, new RegExp(`"\\.Widget${nome.replace(/^./, (letra) => letra.toUpperCase())}"\\s+android:exported="false"`))
  }
})

test('a tela do celular só é mostrada por um serviço do tipo certo, fechado para outros aplicativos', () => {
  const comum = ler('app/src/main/AndroidManifest.xml')
  assert.match(comum, /FOREGROUND_SERVICE_MEDIA_PROJECTION/)
  assert.match(comum, /"\.TelaService"\s+android:exported="false"\s+android:foregroundServiceType="mediaProjection"/)
})

// O ícone de uma notificação é o que diz de quem ela é. O Android pinta de uma cor só tudo o que não é transparente.
test('toda notificação leva o olho do Taskfy', () => {
  const pasta = new URL('../android/app/src/main/java/app/taskfy/celular/', import.meta.url)
  const icones = readdirSync(pasta).flatMap((nome) => [...readFileSync(new URL(nome, pasta), 'utf8').matchAll(/setSmallIcon\(([^)]+)\)/g)].map((one) => one[1]))
  assert.ok(icones.length >= 7)
  assert.deepEqual([...new Set(icones)], ['R.drawable.ic_aviso'])
  assert.deepEqual([...new Set(ler('app/src/main/res/drawable/ic_aviso.xml').match(/#\w{6}/g))], ['#FFFFFF'])
})
