// Verify real app.js transport/cache behavior in a small browser-like VM.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const SNAPSHOT_KEY = 'savvy.workspace.snapshot.v1';
const ACCESS_KEY = 'savvy.workspace.access-key';
const settle = () => new Promise(resolve => setImmediate(resolve));

function response(status, body, headers = {}) {
  const entries = new Map(Object.entries({ 'Content-Type': 'application/json', ...headers }).map(([name, value]) => [name.toLowerCase(), value]));
  return { status, ok: status >= 200 && status < 300,
    headers: { get: name => entries.get(name.toLowerCase()) ?? null, has: name => entries.has(name.toLowerCase()) },
    json: async () => JSON.parse(JSON.stringify(body)), text: async () => JSON.stringify(body) };
}

async function harness() {
  const calls = [], events = [], reads = [];
  const secret = 'session-secret-never-cache-1234567890';
  const cachedName = 'Private cached tournament';
  const storage = new Map([[SNAPSHOT_KEY, JSON.stringify({ version: 1, savedAt: '2026-01-01T00:00:00Z', data: { tournament: { name: cachedName, players: [], rounds: 7 } } })]]);
  const session = new Map([[ACCESS_KEY, secret]]);
  const control = { disabled: false, hasAttribute: () => false };
  const reconnect = { disabled: false, hasAttribute: name => name === 'data-offline-allowed' };
  const main = { innerHTML: '', querySelectorAll: () => [control, reconnect], querySelector: () => null,
    insertAdjacentHTML: (_where, html) => { main.innerHTML = html + main.innerHTML; } };
  const elements = new Map([['#main', main], ['#event-label', { textContent: '' }], ['#toast', { textContent: '', className: '' }], ['#workspace-access-form', {}], ['#workspace-access-key', { value: secret }], ['#retry-load', {}]]);
  const document = {
    querySelector: selector => selector === '#workspace-offline-notice' ? (main.innerHTML.includes('id="workspace-offline-notice"') ? { remove: () => { main.innerHTML = ''; } } : null) : elements.get(selector) || null,
    querySelectorAll: () => [], addEventListener: () => {}, dispatchEvent: event => { events.push(event); }
  };
  const queue = [response(401, { error: 'Access key required.' }, { 'X-Savvy-Auth-Required': 'true' })];
  const context = {
    console, document, window: { addEventListener: () => {}, scrollTo: () => {} }, location: { hash: '#simulation' },
    sessionStorage: { getItem: key => session.get(key) || null, setItem: (key, value) => session.set(key, value) },
    localStorage: { getItem: key => { reads.push(key); return storage.get(key) || null; }, setItem: (key, value) => storage.set(key, value) },
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    ArrayBuffer, Blob, Date, setTimeout: () => 1, clearTimeout: () => {},
    fetch: async (url, options) => {
      calls.push({ url, options });
      if (!queue.length) throw new Error(`Unexpected request: ${url}`);
      const item = queue.shift();
      if (item instanceof Error) throw item;
      return item;
    }
  };
  vm.createContext(context);
  // Append an observer in the same lexical scope; the production code is intact.
  vm.runInContext(`${source}\n;globalThis.workspaceTest = { state, fetchResponse, api, cacheWorkspace, loadWorkspace, generate, ensureConfidence, acceptState, refreshForecast };`, context);
  await settle();
  return { app: context.workspaceTest, window:context.window, calls, events, reads, queue, storage, session, main, control, reconnect, secret, cachedName };
}

(async () => {
  const h = await harness();
  const { app } = h;
  assert.match(h.main.innerHTML, /workspace-access-form/, '401 must render the access-key form');
  assert.doesNotMatch(h.main.innerHTML, /Private cached tournament/, 'an authorization failure must not reveal cached tournament data');
  assert.equal(app.state.tournament, null);
  assert.equal(app.state.offline, false, '401 is an access failure, not a network outage');
  assert.equal(h.reads.length, 0, '401 must not attempt to restore a cached workspace');

  h.queue.push(response(502, { error: 'Official source could not be reached.' }, { 'X-Savvy-Auth-Required': 'false' }));
  await assert.rejects(app.api('/api/import/url', { method: 'POST', body: { url: 'https://example.invalid/results' } }), error => error.status === 502);
  assert.equal(app.state.offline, false, 'a backend 502 with its identifying header must keep the workspace online');
  assert.equal(h.events.at(-1).detail.available, true);
  assert.equal(h.calls.at(-1).options.headers.Authorization, `Bearer ${h.secret}`);
  assert.equal(h.calls.at(-1).options.headers['Content-Type'], 'application/json');
  assert.equal(h.calls.at(-1).options.cache, 'no-store');
  assert.deepEqual(JSON.parse(h.calls.at(-1).options.body), { url: 'https://example.invalid/results' });

  app.state.tournament = { name: 'Current event', rounds: 7, players: [] };
  h.queue.push(response(503, { error: 'Offline. Reconnect to calculate new pairings.' }));
  await assert.rejects(app.api('/api/state'), error => error.status === 503);
  assert.equal(app.state.offline, true, 'a service-worker 503 without the backend header must enable read-only mode');
  assert.equal(h.events.at(-1).detail.available, false);
  assert.equal(h.control.disabled, true);
  assert.equal(h.reconnect.disabled, false, 'the reconnect control stays usable in read-only mode');
  assert.match(h.main.innerHTML, /Saved view · connection required/);
  const requestCount = h.calls.length;
  await assert.rejects(app.fetchResponse('/api/forecast', { method: 'POST', body: {} }), /cached read-only view/);
  await assert.rejects(app.fetchResponse('/api/tournament', { method: 'put', body: {} }), /cached read-only view/);
  assert.equal(h.calls.length, requestCount, 'offline mutations must be rejected before reaching fetch');
  h.queue.push(response(200, {}, { 'X-Savvy-Auth-Required': 'false' }));
  await app.fetchResponse('/api/state', { method: 'HEAD' });
  assert.equal(h.calls.at(-1).options.method, 'HEAD', 'read-only checks remain available for reconnection');

  app.state.offline = false;
  const newestForecast = { status: 'ok', round: 2, inputHash: 'latest-generated-input', pairings: [], issues: [], warnings: [], candidates: [], rules: { profile: 'us-chess', firstRoundColor: 'B' }, stats: { nodes: 1, elapsedMs: 1 } };
  app.state.forecast = { inputHash: 'older-cached-input' };
  app.state.accessKey = 'accidental-state-secret';
  app.state.credentials = { Authorization: 'must-not-persist' };
  h.queue.push(response(200, newestForecast, { 'X-Savvy-Auth-Required': 'false' }));
  await app.generate();
  const serialized = h.storage.get(SNAPSHOT_KEY);
  const saved = JSON.parse(serialized);
  assert.equal(saved.version, 1);
  assert.ok(Number.isFinite(Date.parse(saved.savedAt)));
  assert.equal(saved.data.forecast.inputHash, 'latest-generated-input', 'generating must cache the newest forecast, not the previous response');
  assert.equal(saved.data.rules.firstRoundColor, 'B');
  assert.equal(saved.data.tournament.name, 'Current event');
  assert.deepEqual(Object.keys(saved.data).sort(), ['directorStatus', 'engines', 'followStatus', 'forecast', 'ruleCatalog', 'rules', 'sources', 'tournament']);
  for (const credential of [h.secret, 'accidental-state-secret', 'must-not-persist']) assert.ok(!serialized.includes(credential), 'credentials must not enter the persistent workspace snapshot');
  assert.equal(h.session.get(ACCESS_KEY), h.secret, 'the key remains in tab session storage');

  h.queue.push(new Error('Network disconnected'));
  await assert.rejects(app.fetchResponse('/api/state'), /server is unavailable/);
  assert.equal(app.state.offline, true);
  assert.equal(h.events.at(-1).detail.available, false);
  assert.equal(typeof h.main.onclick, 'function', 'an existing workspace has its normal click handler');
  const readsBeforeReconnect = h.reads.length;
  h.queue.push(response(401, { error: 'Access key expired.' }, { 'X-Savvy-Auth-Required': 'true' }));
  await app.loadWorkspace();
  assert.match(h.main.innerHTML, /workspace-access-form/);
  assert.match(h.main.innerHTML, /Access key expired/);
  assert.doesNotMatch(h.main.innerHTML, /Current event|latest-generated-input/);
  assert.equal(h.reads.length, readsBeforeReconnect, 'reconnect 401 must not restore cached private data');
  assert.equal(app.state.offline, false, 'access-key entry must be usable after an offline reconnect');
  assert.equal(h.main.onclick, null, 'the old read-only click handler must not block the access form');
  h.window.SavvyRuleControls = { renderConfidence: () => '<section>Scenario stability</section>' };
  app.state.tournament = { name:'Sensitivity Open', rounds:4, completedRounds:0, players:[{id:'a',name:'A',rating:1800,results:[]},{id:'b',name:'B',rating:1700,results:[]}] };
  app.state.view = 'forecast';
  app.state.forecast = {status:'ok',round:1,inputHash:'sensitivity-1',rulesHash:'rules-1',pairings:[],issues:[],warnings:[]};
  h.queue.push(response(200,{confidence:{method:'scenario-stability',status:'quantified'},inputHash:'sensitivity-1',rulesHash:'rules-1'}));
  app.ensureConfidence(); await settle(); await settle();
  assert.equal(app.state.forecast.confidence.method, 'scenario-stability', 'fresh forecasts automatically receive a background assessment');
  assert.equal(app.state.analysisPending, false);
  const analyzedCalls = h.calls.length;
  app.ensureConfidence(); await settle();
  assert.equal(h.calls.length, analyzedCalls, 'rendering the same forecast must not repeatedly analyze it');
  delete app.state.forecast.confidence;
  app.state.forecast.inputHash = 'sensitivity-2';
  let resolveAnalysis;
  h.queue.push(new Promise(resolve => { resolveAnalysis = resolve; }));
  app.ensureConfidence(); await settle();
  assert.equal(app.state.analysisPending, true);
  app.state.stale = true;
  resolveAnalysis(response(200,{confidence:{status:'quantified'},inputHash:'sensitivity-2',rulesHash:'rules-1'}));
  await settle(); await settle();
  assert.equal(app.state.forecast.confidence, undefined, 'an assessment arriving after an unsaved rule change must not be displayed');
  const snapshot=version=>({workspaceHash:`saved-${version}`,tournament:{name:'Live',rounds:4,completedRounds:0,players:[{id:'a',name:'A',rating:1800,results:[]},{id:'b',name:'B',rating:1700,results:[]}],tracking:{focusPlayerId:version==='one'?'a':'b'}},forecast:{status:'ok',round:1,inputHash:`input-${version}`,rulesHash:'rules',pairings:[],issues:[],warnings:[]}});
  const assessed=version=>response(200,{inputHash:`input-${version}`,rulesHash:'rules',confidence:{status:'partial',targetRound:1,marker:version}});
  app.state.view='players';
  let releaseOld;
  h.queue.push(new Promise(resolve=>{releaseOld=resolve;}));
  app.acceptState(snapshot('one'));app.acceptState(snapshot('two'));app.acceptState(snapshot('three'));
  await settle();
  let analyses=h.calls.filter(call=>call.url==='/api/confidence');
  assert.equal(JSON.parse(analyses.at(-1).options.body).expectedWorkspaceHash,'saved-one','dispatch body captures its own committed snapshot before yielding');
  h.queue.push(assessed('three'));releaseOld(assessed('one'));
  for(let i=0;i<8;i++)await settle();
  analyses=h.calls.filter(call=>call.url==='/api/confidence');
  assert.equal(JSON.parse(analyses.at(-1).options.body).expectedWorkspaceHash,'saved-three');
  assert.equal(analyses.filter(call=>JSON.parse(call.options.body).expectedWorkspaceHash==='saved-two').length,0,'intermediate saves coalesce to the newest state');
  assert.equal(app.state.forecast.confidence.marker,'three','obsolete responses never replace the newest projection, including outside Follow');

  const beforeFailure=h.calls.length;
  h.queue.push(response(400,{error:'Missing assigned colors'}));app.acceptState(snapshot('failed'));
  for(let i=0;i<5;i++)await settle();
  assert.match(app.state.confidenceError,/Missing assigned colors/);app.ensureConfidence();await settle();
  assert.equal(h.calls.length,beforeFailure+1,'a deterministic failure is shown without a retry loop');
  h.queue.push(assessed('failed'));app.refreshForecast();for(let i=0;i<5;i++)await settle();
  assert.equal(app.state.forecast.confidence.marker,'failed','explicit retry uses the shared refresh coordinator');

  const beforeBusy=h.calls.length;app.state.roundResultsBusy=true;app.acceptState(snapshot('after-save'));await settle();
  assert.equal(h.calls.length,beforeBusy,'result-save transactions finish before analysis begins');
  h.queue.push(assessed('after-save'));app.state.roundResultsBusy=false;app.ensureConfidence();for(let i=0;i<5;i++)await settle();
  assert.equal(app.state.forecast.confidence.marker,'after-save');
  h.window.SavvyLiveRounds={renderForecast:()=>'<section>Ranked round-six opponent routes</section>'};
  app.state.view='forecast';
  const partial=snapshot('r6');partial.tournament.completedRounds=4;partial.tournament.rounds=6;
  partial.tournament.players[0].results=[{round:5,opponentId:'b',color:'W',result:'W'}];
  partial.tournament.players[1].results=[{round:5,opponentId:'a',color:'B',result:'L'}];
  partial.forecast.status='blocked';partial.forecast.round=5;
  h.queue.push(response(400,{error:'Fixture stops background analysis'}));app.acceptState(partial);
  assert.match(h.main.innerHTML,/Round 6 forecast/);assert.match(h.main.innerHTML,/Ranked round-six opponent routes/);
  assert.doesNotMatch(h.main.innerHTML,/awaiting a usable forecast/,'Forecast view uses the future projection instead of the blocked current-round candidate');
  for(let i=0;i<5;i++)await settle();
  const newRound=snapshot('r7');newRound.tournament.rounds=7;newRound.tournament.completedRounds=5;
  newRound.tournament.players[0].results=[{round:6,opponentId:'b',color:'W',result:'UNPLAYED'}];
  newRound.tournament.players[1].results=[{round:6,opponentId:'a',color:'B',result:'UNPLAYED'}];
  newRound.roundSummary={completedRounds:5,latestPublishedRound:6,targetRound:7,finalRoundPublished:false,sectionComplete:false};
  h.queue.push(response(400,{error:'Fixture stops round-seven analysis'}));app.acceptState(newRound);
  assert.match(h.main.innerHTML,/Round 7 forecast/);
  for(let i=0;i<5;i++)await settle();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).targetRound,7,'the automatic analysis explicitly requests the visible target round');
  assert.equal(app.state.roundSummary.targetRound,7);
  assert.equal(JSON.parse(h.storage.get(SNAPSHOT_KEY)).data.roundSummary.targetRound,7,'the accepted round summary survives a cached reload');
  const finalRound=JSON.parse(JSON.stringify(newRound));finalRound.workspaceHash='saved-final';finalRound.tournament.players.forEach(player=>{player.results[0].round=7;});
  finalRound.roundSummary={completedRounds:5,latestPublishedRound:7,targetRound:null,finalRoundPublished:true,sectionComplete:false};
  finalRound.forecast.confidence={targetRound:7,marker:'OLD ASSESSMENT'};
  const beforeFinal=h.calls.length;app.acceptState(finalRound);for(let i=0;i<5;i++)await settle();
  assert.match(h.main.innerHTML,/Final round in progress/);assert.doesNotMatch(h.main.innerHTML,/Round 8 forecast|OLD ASSESSMENT|Section complete/);
  assert.equal(h.calls.length,beforeFinal,'a published final round does not request an impossible next-round forecast');
  assert.equal(app.state.forecast.confidence,undefined,'an old derived assessment is cleared at the final published round');
  finalRound.tournament.completedRounds=7;finalRound.roundSummary.completedRounds=7;finalRound.roundSummary.sectionComplete=true;
  app.acceptState(finalRound);assert.match(h.main.innerHTML,/Section complete/);

  console.log('Workspace UI passed: transport/cache, automatic refresh outside Follow, captured snapshots, coalesced saves, stale response rejection, failure recovery and result-save coordination.');
})().catch(error => { console.error(error); process.exitCode = 1; });
