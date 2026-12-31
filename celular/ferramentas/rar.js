// O leitor de RAR monta duas funções a partir de texto, e a proteção do aplicativo (CSP) não deixa. Aqui elas são trocadas
// por funções comuns que fazem o mesmo, para a proteção continuar inteira.
import { readFileSync } from 'node:fs'

const CHANGES = [
  ['function createNamedFunction(', 'function extendError(',
    `function createNamedFunction(name,body){return Object.defineProperty(function(){return body.apply(this,arguments)},"name",{value:makeLegalFunctionName(name)})}`],
  ['function craftInvokerFunction(', 'function __embind_register_class_function(',
    `function craftInvokerFunction(humanName,argTypes,classType,cppInvokerFunc,cppTargetFunc){
var argCount=argTypes.length;
if(argCount<2){throwBindingError("argTypes array size mismatch! Must at least get return value and 'this' types!")}
var first=argTypes[1]!==null&&classType!==null?1:2;
var stacked=argTypes.slice(1).some(function(type){return type!==null&&type.destructorFunction===undefined});
return function(){
if(arguments.length!==argCount-2){throwBindingError("function "+humanName+" called with "+arguments.length+" arguments, expected "+(argCount-2)+" args!")}
var destructors=stacked?[]:null;
var given=[this,...arguments].slice(first-1);
var types=argTypes.slice(first);
var wired=types.map(function(type,index){return type.toWireType(destructors,given[index])});
var result=cppInvokerFunc(cppTargetFunc,...wired);
if(stacked){runDestructors(destructors)}
else{types.forEach(function(type,index){if(type.destructorFunction!==null){type.destructorFunction(wired[index])}})}
if(argTypes[0].name!=="void"){return argTypes[0].fromWireType(result)}
}}`],
]

/** Falha se a biblioteca mudar, em vez de deixar passar um leitor que não abre no aparelho. */
export function withoutEval(code) {
  for (const [from, to, made] of CHANGES) {
    const [start, end] = [code.indexOf(from), code.indexOf(to)]
    if (start < 0 || end < start) throw new Error(`O leitor de RAR mudou: não achei ${from}`)
    code = code.slice(0, start) + made + code.slice(end)
  }
  if (/new Function\b|new_\(Function/.test(code)) throw new Error('O leitor de RAR ainda cria função a partir de texto.')
  return code
}

export const rar = () => ({
  name: 'rar-sem-eval',
  transform: (code, id) => (/node-unrar-js[\\/]esm[\\/]js[\\/]unrar\.js/.test(id) ? { code: withoutEval(code), map: null } : null),
  // As licenças pedem que o texto delas vá junto.
  generateBundle() {
    this.emitFile({ type: 'asset', fileName: 'licenca-rar.txt', source: readFileSync(new URL('./licenca-rar.txt', import.meta.url)) })
  },
})
