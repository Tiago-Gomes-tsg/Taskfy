// Monta o aplicativo que vai para a página do projeto e confere que nada desta máquina ficou dentro.
// Uso: npm run publico. Precisa do mesmo que o aplicativo comum: JAVA_HOME, ANDROID_HOME e TASKFY_ASSINATURA.
import { execSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { homedir, hostname, userInfo } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import JSZip from 'jszip'

const HERE = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const values = (path) => (path && existsSync(path) ? readFileSync(path, 'utf8') : '').split(/\r?\n/)
  .filter((line) => line.includes('=') && !line.startsWith('#')).map((line) => [line.split('=')[0].trim(), line.slice(line.indexOf('=') + 1).trim()])

/** O que não pode aparecer: [o que é, o texto]. O texto nunca é mostrado. */
export function forbidden() {
  let email = ''
  try { email = execSync('git config user.email', { cwd: HERE, encoding: 'utf8' }).trim() } catch { /* sem e-mail no git */ }
  return [
    ...values(join(HERE, '.env.local')).map(([name, value]) => [`${name}, de .env.local`, value]),
    ...values(process.env.TASKFY_ASSINATURA).filter(([name]) => name === 'senha').map(([, value]) => ['a senha da assinatura', value]),
    ['o e-mail do git', email], ['a pasta do usuário', homedir()], ['a pasta do usuário', homedir().replaceAll('\\', '/')],
    ['o nome do computador', hostname()], ['o usuário do computador', userInfo().username], ['a pasta do projeto', HERE], ['a pasta do projeto', HERE.replaceAll('\\', '/')],
  ].filter(([, text]) => text.length > 3)
}

/** Procura em cada arquivo de dentro do aplicativo, também em UTF-16, como o Android guarda alguns textos. */
export async function search(apk, texts) {
  const found = new Set()
  for (const file of Object.values((await JSZip.loadAsync(apk)).files)) {
    if (file.dir) continue
    const bytes = (await file.async('nodebuffer')).toString('latin1').toLowerCase()
    for (const [what, text] of texts) {
      const plain = text.toLowerCase()
      if (['utf8', 'utf16le'].some((code) => bytes.includes(Buffer.from(plain, code).toString('latin1')))) found.add(`${what}, em ${file.name}`)
    }
  }
  return [...found]
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const run = (command, folder = HERE) => execSync(command, { cwd: folder, stdio: 'inherit' })
  run('npx vite build --mode publico')
  run('npx cap copy android')
  run(process.platform === 'win32' ? '.\\gradlew.bat assembleRelease' : './gradlew assembleRelease', join(HERE, 'android'))
  const apk = readFileSync(join(HERE, 'android/app/build/outputs/apk/release/app-release.apk'))
  const found = await search(apk, forbidden())
  if (found.length) throw new Error(`O aplicativo não foi entregue. Ficou dentro dele: ${found.join('; ')}.`)
  mkdirSync(join(HERE, 'dist-publico'), { recursive: true })
  writeFileSync(join(HERE, 'dist-publico/Taskfy-celular.apk'), apk)
  const sum = createHash('sha256').update(apk).digest('hex')
  writeFileSync(join(HERE, 'publicado.sha256'), `${sum}  Taskfy-celular.apk\n`) // O GitHub só publica o arquivo com esta soma.
  console.log(`dist-publico/Taskfy-celular.apk, sem nada desta máquina.\nSHA-256: ${sum}`)
}
