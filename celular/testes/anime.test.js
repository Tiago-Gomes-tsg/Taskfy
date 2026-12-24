import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import { before, test } from 'node:test'
import * as anime from '../src/anime.js'
import * as dados from '../src/dados.js'
import { fillSearch, pageUrl, readKnown } from '../src/catalogo.js'
import { completeUrl, decode } from '../src/internet.js'

before(() => dados.open('anime'))

test('reconhece os mesmos links que o PC', () => {
  const kinds = {
    'https://www.youtube.com/playlist?list=PLawMwIG7C-Hw': ['playlist', 'PLawMwIG7C-Hw'],
    'https://youtu.be/abcdefghijk?t=3': ['video', 'abcdefghijk'],
    'https://www.youtube.com/watch?v=abcdefghijk&list=RDabc': ['video', 'abcdefghijk'],
    'https://www.youtube.com/@canal': ['youtube', undefined],
    'https://www.crunchyroll.com/pt-br/series/G1/one-piece': ['service', 'Crunchyroll'],
    'https://crunchyroll.com.exemplo.net/x': ['other', undefined],
    'https://outro-site.com/x': ['other', undefined],
  }
  for (const [url, expected] of Object.entries(kinds)) {
    const { kind, value } = anime.classify(url)
    assert.deepEqual([kind, value], expected, url)
  }
  assert.equal(anime.classify('https://www.crunchyroll.com/pt-br/series/G1/one-piece').title, 'One piece')
})

test('usa o número do título só quando todos têm', () => {
  assert.deepEqual(anime.numbered([{ id: 'a', title: 'Série | EP 12 - Fim' }, { id: 'b', title: 'Série | Episódio 13' }]).map(([number]) => number), [12, 13])
  assert.deepEqual(anime.numbered([{ id: 'a', title: 'Série EP 12' }, { id: 'b', title: 'Trailer' }]).map(([number]) => number), [1, 2])
})

test('uma série de serviço guarda episódios, posição e o que foi visto', async () => {
  const [uid] = await anime.add('https://www.netflix.com/title/123')
  await assert.rejects(anime.add('https://www.netflix.com/title/123'), /já está na sua lista/)
  await assert.rejects(anime.add('https://site-qualquer.com/ver'), /não aceita este site/)
  await anime.setEpisodeCount(dados.find(uid), 3)
  const [first, second] = anime.episodesOf(uid)
  await anime.savePosition(first.uid, 100, 1000)
  assert.deepEqual([dados.find(first.uid).position_ms, dados.find(first.uid).watched_at], [100_000, null])
  await anime.savePosition(first.uid, 950, 1000)
  assert.ok(dados.find(first.uid).watched_at)
  await anime.setEpisodeCount(dados.find(uid), 1)
  assert.equal(dados.find(second.uid), null)
  assert.equal(anime.outside(dados.find(uid), first), 'https://www.netflix.com/title/123')
  await anime.remove(dados.find(uid))
  assert.deepEqual([dados.list('anime'), dados.list('episode')], [[], []])
})

test('monta os endereços de páginas, buscas e repositórios', () => {
  assert.equal(pageUrl('https://a.com/P{pageNumber:2}.jpg?w={maxWidth}', 3), 'https://a.com/P03.jpg?w=1600')
  assert.equal(pageUrl('https://a.com/1\nhttps://a.com/2', 1), 'https://a.com/2')
  assert.equal(fillSearch('https://a.com/?q={searchTerms}&p={startPage?}', ' dom $& casmurro '), 'https://a.com/?q=dom%20%24%26%20casmurro&p=')
  assert.equal(completeUrl('192.168.0.5:25600/opds'), 'http://192.168.0.5:25600/opds')
  assert.equal(completeUrl('exemplo.com/opds'), 'https://exemplo.com/opds')
  for (const bad of ['', 'file:///c:/x', 'https://eu:senha@a.com']) assert.throws(() => completeUrl(bad))
  assert.equal(decode(new Uint8Array([...'<?xml version="1.0" encoding="ISO-8859-1"?><a>'].map((l) => l.charCodeAt(0)).concat(0xe9))).at(-1), 'é')
})

test('lê os sites conhecidos sem catálogo OPDS', () => {
  const pepper = readKnown(JSON.stringify([{ name: 'ep01_Potion-of-Flight', total_pages: 3, translated_languages: ['en', 'pt'] }]), 'https://www.peppercarrot.com/0_sources/episodes.json')
  assert.deepEqual([pepper.entries[0].title, pepper.entries[0].count], ['Episódio 1: Potion of Flight', 4])
  assert.match(pageUrl(pepper.entries[0].pages, 0), /low-res\/pt_Pepper-and-Carrot_by-David-Revoy_E01P00\.jpg$/)
  assert.throws(() => readKnown('oi', 'https://www.peppercarrot.com/0_sources/episodes.json'), /mudou de formato/)
  assert.equal(readKnown('[]', 'https://outro.com/'), null)
})
