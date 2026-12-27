// Que Taskfy é este e de onde vem o próximo. Os endereços são os mesmos de taskfy/core/about.py.
export const version = import.meta.env?.VITE_VERSAO ?? ''
/** O aplicativo da página do projeto, igual para todo mundo. Veja ferramentas/publico.js. */
export const isPublic = Boolean(import.meta.env?.VITE_PUBLICO)
export const RELEASES = 'https://github.com/Tiago-Gomes-tsg/Taskfy/releases/latest'
export const PHONE_APP = `${RELEASES}/download/Taskfy-celular.apk`
