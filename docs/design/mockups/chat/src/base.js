/* Shared by the three mockups: the library, the pages, one scripted turn. */
const $ = (sel, root = document) => root.querySelector(sel)
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)]
const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild }

const QUESTION = 'Quelles pénalités en cas de retard de livraison, et quel délai avons-nous annoncé ?'
const STARTERS = [QUESTION, 'Qui prononce la vérification d’aptitude, et sous quel délai ?', 'Les niveaux de service de l’annexe 2 sont-ils repris dans le mémoire ?']

/* The library: eight analysed documents of one call for tenders. `score` is the
   ranker's, relative to the best one; `why` the section that earned it. */
const DOCS = [
  { id: 'ccap', short: 'CCAP', title: 'CCAP — Refonte du portail usagers', sub: 'Cahier des clauses administratives particulières', pages: 28, sections: 31, score: 0.94, why: 'Article 14 — Pénalités de retard', chosen: true },
  { id: 'mt', short: 'Mémoire', title: 'Mémoire technique — offre v3', sub: 'Réponse au marché n° 2026-INF-014', pages: 62, sections: 48, score: 0.81, why: '5.2 Planning de réalisation', chosen: true },
  { id: 'cctp', short: 'CCTP', title: 'CCTP — Refonte du portail usagers', sub: 'Cahier des clauses techniques particulières', pages: 46, sections: 52, score: 0.63, why: '3.4 Calendrier et jalons', chosen: true },
  { id: 'sla', short: 'Annexe 2', title: 'Annexe 2 — Niveaux de service', sub: 'Engagements en phase d’exploitation', pages: 12, sections: 14, score: 0.38, why: '4.1 Pénalités pour indisponibilité' },
  { id: 'ae', short: 'AE', title: 'Acte d’engagement', sub: 'Marché n° 2026-INF-014', pages: 6, sections: 9, score: 0.31, why: 'Article 3 — Délais d’exécution' },
  { id: 'ccag', short: 'CCAG-TIC', title: 'CCAG-TIC 2021', sub: 'Cahier des clauses administratives générales', pages: 38, sections: 57, score: 0.27, why: 'Chapitre 3 — Délais' },
  { id: 'rc', short: 'RC', title: 'Règlement de la consultation', sub: 'Marché n° 2026-INF-014', pages: 14, sections: 18, score: 0.12, why: '6.2 Critères de jugement des offres' },
  { id: 'copil', short: 'Copil 4', title: 'Compte rendu — Copil n° 4', sub: 'Comité de pilotage du 12 novembre 2026', pages: 5, sections: 7, score: 0.09, why: '3. Points de planning' },
]
const docOf = (id) => DOCS.find((d) => d.id === id)

/* The sections opened for the question, in the order they were read. */
const READS = [
  { doc: 'ccap', sec: 'ccap-14', title: 'Article 14 — Pénalités de retard', page: 17, at: 16 },
  { doc: 'mt', sec: 'mt-52', title: '5.2 Planning de réalisation', page: 34, at: 27 },
  { doc: 'cctp', sec: 'cctp-34', title: '3.4 Calendrier et jalons', page: 12, at: 13 },
]

const PENS = [['#ffe14d', '#7a5a00'], ['#ff9ec4', '#8a1a4b'], ['#a8ec8f', '#22601a'], ['#9ad8ff', '#0f4f77']]
/* Which pen a citation takes: its own by default (as Ask does); a mockup may give one pen per document. */
let PEN_OF = (n) => PENS[(n - 1) % 4]
const penStyle = (n) => `--pen:${PEN_OF(n)[0]};--pen-ink:${PEN_OF(n)[1]}`

const CITES = {
  1: { doc: 'ccap', sec: 'ccap-14', section: 'Article 14 — Pénalités de retard', page: 17, verified: true, quote: '1/1000 du montant hors taxes de la tranche concernée par jour calendaire de retard' },
  2: { doc: 'ccap', sec: 'ccap-14', section: 'Article 14 — Pénalités de retard', page: 17, verified: false, quote: '10 % du montant du marché' },
  3: { doc: 'cctp', sec: 'cctp-34', section: '3.4 Calendrier et jalons', page: 12, verified: true, quote: 'au plus tard six mois après la notification du marché' },
  4: { doc: 'mt', sec: 'mt-52', section: '5.2 Planning de réalisation', page: 34, verified: true, quote: 'en 26 semaines à compter de la réunion de lancement' },
  5: { doc: 'mt', sec: 'mt-52', section: '5.2 Planning de réalisation', page: 34, verified: true, quote: 'dans les dix jours ouvrés suivant la notification' },
}
const ANSWER = [
  'En cas de retard de livraison, le CCAP prévoit une pénalité de ', { q: 1 }, ', plafonnée à ', { q: 2 },
  '. Le CCTP impose la mise en production du lot 1 ', { q: 3 }, '. Le mémoire technique annonce une livraison ', { q: 4 },
  '. Attention : les deux délais ne partent pas de la même date. Le CCTP compte à partir de la notification, le mémoire à partir de la réunion de lancement, qui se tient ', { q: 5 }, '.',
]

/* ---- pages ---- */
const Q = (n, text) => `<span class="q" data-n="${n}" style="${penStyle(n)}">${text}</span>`
const PAGES = {
  ccap: { cls: '', run: ['Métropole de Lorvaine · Marché n° 2026-INF-014 · CCAP', '17 / 28'], html: `
    <p><span class="pg-sub">13.3 Prolongation des délais.</span> Une prolongation du délai d’exécution peut être accordée par le pouvoir adjudicateur lorsqu’une cause n’engageant pas la responsabilité du titulaire fait obstacle à l’exécution du marché dans le délai contractuel. La demande est présentée dans les quinze jours suivant la survenance de l’événement.</p>
    <div class="sec" data-sec="ccap-14">
    <div class="pg-art">Article 14 — Pénalités de retard</div>
    <p data-block="1"><span class="pg-sub">14.1 Retard de livraison.</span> Par dérogation à l’article 14.1 du CCAG-TIC, lorsque le délai contractuel d’exécution d’une tranche est dépassé du fait du titulaire, celui-ci encourt, sans mise en demeure préalable, une pénalité égale à ${Q(1, '1/1000 du montant hors taxes de la tranche concernée par jour calendaire de retard')}.</p>
    <p data-block="2"><span class="pg-sub">14.2 Plafonnement.</span> Le montant cumulé des pénalités de retard est plafonné à 10 % du montant hors taxes du marché. Au-delà de ce plafond, le pouvoir adjudicateur peut prononcer la résiliation du marché aux torts du titulaire, dans les conditions de l’article 22.</p>
    <p><span class="pg-sub">14.3 Exonération.</span> Le titulaire est exonéré des pénalités dont le montant total ne dépasse pas 1 000 € HT pour l’ensemble du marché.</p>
    <p><span class="pg-sub">14.4 Indisponibilité.</span> Les pénalités applicables en phase d’exploitation sont fixées à l’annexe 2 « Niveaux de service ». Elles se cumulent avec les pénalités de retard.</p>
    </div>
    <div class="pg-art">Article 15 — Réception des prestations</div>
    <p><span class="pg-sub">15.1 Vérification d’aptitude.</span> La vérification d’aptitude au bon fonctionnement est prononcée par le pouvoir adjudicateur dans un délai de quinze jours ouvrés à compter de la livraison. Elle porte sur la conformité des prestations aux spécifications du CCTP.</p>
    <p><span class="pg-sub">15.2 Vérification de service régulier.</span> La vérification de service régulier débute à la date d’admission de la vérification d’aptitude et dure deux mois. Pendant cette période, la disponibilité mesurée du portail ne peut être inférieure à 99,5 %.</p>
    <p><span class="pg-sub">15.3 Admission.</span> À l’issue de la vérification de service régulier, le pouvoir adjudicateur prononce l’admission, l’ajournement, la réfaction ou le rejet des prestations.</p>` },
  cctp: { cls: '', run: ['Métropole de Lorvaine · Marché n° 2026-INF-014 · CCTP', '12 / 46'], html: `
    <p>Le titulaire désigne un directeur de projet, interlocuteur unique du pouvoir adjudicateur, présent à chaque comité de pilotage. Les comités de suivi se tiennent toutes les deux semaines.</p>
    <div class="sec" data-sec="cctp-34">
    <div class="pg-art">3.4 Calendrier et jalons</div>
    <p>Le titulaire organise la réalisation du lot 1 selon les jalons ci-dessous. T0 désigne la date de notification du marché.</p>
    <table><tr><th>Jalon</th><th>Livrable attendu</th><th>Échéance</th></tr>
    <tr><td>J1</td><td>Cadrage et spécifications détaillées</td><td>T0 + 6 semaines</td></tr>
    <tr><td>J2</td><td>Maquettes validées, charte accessible RGAA</td><td>T0 + 10 semaines</td></tr>
    <tr><td>J3</td><td>Recette usine, reprise à blanc des données</td><td>T0 + 20 semaines</td></tr>
    <tr><td>J4</td><td>Mise en production du lot 1</td><td>T0 + 6 mois</td></tr></table>
    <p data-block="3">La mise en production du lot 1 intervient ${Q(3, 'au plus tard six mois après la notification du marché')}. Ce délai inclut la vérification d’aptitude et la reprise des données de l’ancien portail.</p>
    <p>Tout décalage d’un jalon est signalé au pouvoir adjudicateur au moins dix jours ouvrés avant son échéance, avec un plan de rattrapage.</p>
    </div>
    <div class="pg-art">3.5 Reprise des données</div>
    <p>Le titulaire reprend les comptes usagers, les démarches en cours et l’historique des pièces justificatives de l’ancien portail, soit environ 184 000 comptes et 2,1 millions de documents. Deux reprises à blanc précèdent la reprise réelle.</p>
    <p>Les anomalies de reprise sont tracées dans un journal remis au pouvoir adjudicateur à l’issue de chaque essai.</p>` },
  mt: { cls: 'mt', run: ['Mémoire technique · Refonte du portail usagers', '34 / 62'], html: `
    <p>Notre organisation repose sur une équipe stable de neuf personnes, dont le directeur de projet et l’architecte sont affectés au marché pendant toute sa durée.</p>
    <div class="sec" data-sec="mt-52">
    <div class="pg-art">5.2 Planning de réalisation</div>
    <p data-block="4">Notre équipe s’engage sur une livraison du lot 1 ${Q(4, 'en 26 semaines à compter de la réunion de lancement')}, selon quatre phases successives.</p>
    <svg viewBox="0 0 520 128" style="display:block;width:100%;margin:1.4cqw 0 0.4cqw" font-family="Helvetica Neue, Arial, sans-serif" font-size="10" fill="#3f3f46">
      <g stroke="#d4d4d8" stroke-width="1"><path d="M130 14V118M205 14V118M280 14V118M355 14V118M430 14V118M505 14V118"/></g>
      <g fill="#71717a" font-size="9"><text x="130" y="10" text-anchor="middle">S1</text><text x="205" y="10" text-anchor="middle">S6</text><text x="280" y="10" text-anchor="middle">S11</text><text x="355" y="10" text-anchor="middle">S16</text><text x="430" y="10" text-anchor="middle">S21</text><text x="505" y="10" text-anchor="middle">S26</text></g>
      <text x="0" y="33">Cadrage</text><rect x="130" y="23" width="75" height="14" rx="2" fill="#1e3a8a"/>
      <text x="0" y="59">Conception</text><rect x="190" y="49" width="75" height="14" rx="2" fill="#3b82f6"/>
      <text x="0" y="85">Réalisation</text><rect x="250" y="75" width="180" height="14" rx="2" fill="#1e3a8a"/>
      <text x="0" y="111">Recette, mise en prod.</text><rect x="415" y="101" width="90" height="14" rx="2" fill="#3b82f6"/>
    </svg>
    <p class="pg-cap">Figure 12 — Planning prévisionnel du lot 1</p>
    <p data-block="5">La réunion de lancement se tient ${Q(5, 'dans les dix jours ouvrés suivant la notification')}. Les phases de conception et de réalisation se chevauchent de deux semaines afin de sécuriser le jalon de recette usine.</p>
    </div>
    <div class="pg-art">5.3 Risques sur le planning</div>
    <p>Le chemin critique porte sur la reprise des données : deux essais à blanc sont planifiés en semaines 17 et 21. Un troisième essai peut être ajouté sans décaler la mise en production.</p>
    <p>La disponibilité des référents métier pendant la recette est le second risque identifié ; nous proposons d’arrêter le calendrier des ateliers dès la réunion de lancement.</p>` },
}

function sheet(docId) {
  const p = PAGES[docId]
  const el = h(`<div class="sheet ${p.cls}" data-doc="${docId}"><div class="sheet-in"><div class="pg-run"><span>${p.run[0]}</span><span>${p.run[1]}</span></div>${p.html}</div></div>`)
  return el
}
function cover(docId) {
  const d = docOf(docId)
  return h(`<div class="sheet cover ${docId === 'mt' ? 'mt' : ''}"><div class="sheet-in"><div class="cv-org">${docId === 'mt' ? 'Atelier Numérique Ouest' : docId === 'ccag' ? 'République française' : 'Métropole de Lorvaine'}</div><div class="cv-rule"></div><div class="cv-title">${d.title.replace(' — ', '<br>')}</div><div class="cv-sub">${d.sub}</div><div class="cv-meta">${d.pages} pages<br>${docId === 'ccag' ? 'Arrêté du 30 mars 2021' : 'Novembre 2026'}</div></div></div>`)
}

/* Lay the highlighter on citation n, in a sheet; its numbered tab goes in the margin. */
function lightQuote(sheetEl, n, land) {
  const c = CITES[n]
  $$(`.flag[data-n="${n}"]`, sheetEl).forEach((f) => f.remove())
  let target
  if (c.verified) {
    target = $(`.q[data-n="${n}"]`, sheetEl)
    if (!target) return null
    target.classList.add('on')
    if (land) { target.classList.remove('land'); void target.offsetWidth; target.classList.add('land') }
  } else {
    // Words the server did not find: no highlighter, the block itself is outlined.
    target = $(`[data-block="${n}"]`, sheetEl)
    if (!target) return null
    target.classList.add('sec', 'block-cited')
  }
  const r = target.getClientRects()[0], s = sheetEl.getBoundingClientRect()
  // Two tabs never sit on each other: the later one slides under the earlier.
  let top = r.top - s.top
  for (const other of $$('.flag', sheetEl).map((f) => f.offsetTop).sort((x, y) => x - y)) if (Math.abs(top - other) < 22) top = other + 22
  const flag = h(`<span class="flag ${c.verified ? '' : 'unverified'}" data-n="${n}" style="${penStyle(n)};top:${(top / s.height) * 100}%">${n}</span>`)
  sheetEl.appendChild(flag)
  return target
}
function clearQuotes(root = document) {
  $$('.q', root).forEach((q) => q.classList.remove('on', 'land'))
  $$('.flag', root).forEach((f) => f.remove())
  $$('.block-cited', root).forEach((b) => b.classList.remove('sec', 'block-cited'))
  $$('.sec.reading', root).forEach((b) => b.classList.remove('reading'))
}

/* ---- one scripted turn ---- */
let run = 0 // every state change bumps it: a script that is no longer the current one stops
const alive = (id) => id === run
const FAST = matchMedia('(prefers-reduced-motion: reduce)').matches
function sleep(ms, id) {
  return new Promise((resolve, reject) => setTimeout(() => (alive(id) ? resolve() : reject(new Error('stale'))), FAST ? 0 : ms))
}
const quiet = (p) => p.catch((e) => { if (e.message !== 'stale') throw e })

const CHECK = '<svg class="ui-icon ui-icon--11" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
const checkHtml = (c) => c.verified ? `<span class="check ok">${CHECK}Vérifiée</span>` : '<span class="check ko">Introuvable dans le texte</span>'
function citeBtn(n) {
  return `<button type="button" class="cite ${CITES[n].verified ? '' : 'cite--unverified'}" data-n="${n}" style="${penStyle(n)}" aria-label="Citation ${n} : voir le passage">${n}</button>`
}
/* Write the answer into `el`. `id` null: all at once. `onCite(n)` as each citation goes out. */
async function writeAnswer(el, id, onCite = () => {}) {
  el.innerHTML = ''
  const live = id !== null
  const caret = h('<span class="caret"></span>')
  if (live) el.appendChild(caret)
  const put = (node) => (live ? el.insertBefore(node, caret) : el.appendChild(node))
  for (const part of ANSWER) {
    if (typeof part === 'string') {
      for (const w of part.split(/(\s+)/)) {
        if (!w) continue
        if (w.trim()) { const s = document.createElement('span'); if (live) s.className = 'word'; s.textContent = w; put(s) } else put(document.createTextNode(w))
        if (live && w.trim()) await sleep(38, id)
      }
    } else {
      const c = CITES[part.q]
      put(document.createTextNode('« '))
      put(c.verified ? h(`<mark class="pen" style="${penStyle(part.q)}">${c.quote}</mark>`) : h(`<span>${c.quote}</span>`))
      put(document.createTextNode(' »'))
      if (live) await sleep(420, id)
      put(h(citeBtn(part.q)))
      onCite(part.q)
      if (live) await sleep(260, id)
    }
  }
  caret.remove()
}
function sourceCard(n, i = 0) {
  const c = CITES[n], d = docOf(c.doc)
  return h(`<button type="button" class="source ${c.verified ? '' : 'unverified'}" data-n="${n}" style="${penStyle(n)};animation-delay:${i * 70}ms">
    <span class="source-head"><span class="source-n">${n}</span><span class="source-where">${d.short} · page ${c.page}</span>${checkHtml(c)}</span>
    <span class="source-section">${c.section}</span><span class="source-quote">« ${c.quote} »</span></button>`)
}
/* Deterministic heights for the bars of a document's sections. */
function barHeights(doc) {
  let seed = [...doc.id].reduce((a, ch) => a * 31 + ch.charCodeAt(0), 7)
  return Array.from({ length: doc.sections }, () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return 0.3 + ((seed >> 8) % 70) / 100 })
}

/* ---- shell ---- */
function initShell(states) {
  const root = document.documentElement
  $('#theme').addEventListener('click', () => root.classList.toggle('light'))
  const side = $('.sidebar')
  // Folded by itself on a narrow window, until the burger is used.
  let touched = false
  const fold = () => { if (!touched) side.classList.toggle('open', innerWidth >= 1240) }
  fold(); addEventListener('resize', fold)
  $('#burger').addEventListener('click', () => { touched = true; side.classList.toggle('open'); setTimeout(() => dispatchEvent(new Event('resize')), 230) })
  const demo = $('.demo')
  for (const [key, label] of states) demo.insertBefore(h(`<button type="button" data-state="${key}">${label}</button>`), $('a', demo))
  demo.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) go(b.dataset.state) })
}
function markState(key) { $$('.demo button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.state === key))) }
