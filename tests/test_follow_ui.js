// Follow the real UI state machine without requiring a browser dependency.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const code = fs.readFileSync(path.join(__dirname, '../web/follow.js'), 'utf8');
const sharedCode = fs.readFileSync(path.join(__dirname, '../web/rule-controls.js'), 'utf8');
const copy = value => JSON.parse(JSON.stringify(value));
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };

function harness({ offline = false, sourceUrl = '', followStatus = false, shared = false, inferenceStatus = 'ranked', autoApplySafe = false, previewSummary = {} } = {}) {
  const callbacks = {}, windowCallbacks = {}, calls = [], timers = new Map();
  const root = { addEventListener: (name, callback) => { callbacks[name] = callback; } };
  const liveNodes = { '#follow-background-status': { textContent: '' }, '[data-follow-action="review-update"]': { hidden: true } };
  const initial = { name: '<script>Event</script>', section: '', rounds: 50, completedRounds: 0, players: [],
    tracking: { createdAt: '2026-11-20T05:00:00Z', profile: 'unknown', roundsKnown: false, sourceUrl, playerQuery: '', firstRoundColor: null, startingOrderKnown: false, schedulePolicy: 'unknown' } };
  const globalState = { tournament: copy(initial), rules: { profile: 'us-chess' }, view: 'follow', offline, forecast: { status: 'blocked', pairings: [] } };
  if (followStatus) globalState.followStatus = { readiness: { ready: false, issues: ['Confirm the pairing system.'] } };
  const responseTournament = { ...copy(initial), completedRounds: 1, players: [{ id: 'one', name: 'Player <One>', results: [{ round: 1, result: 'W', opponentId: 'two', color: 'W' }] }, { id: 'two', name: 'Other', results: [{ round: 1, result: 'L', opponentId: 'one', color: 'B' }] }] };
  let confidenceAccepts = 0;
  if(shared)globalState.ruleCatalog={profiles:{'us-chess':{label:'US Chess',priorities:[{rank:1,label:'No rematches'}]},'fide-dutch':{label:'FIDE Dutch',priorities:[]}},controls:[{key:'usColorMethod',label:'Color method',type:'select',profiles:['us-chess'],options:[{value:'look-ahead',label:'Look ahead'},{value:'top-down',label:'Top down'}],default:'look-ahead',kind:'procedure',scenarioEligible:true},{key:'searchMillis',label:'Search time',type:'number',profiles:['us-chess','fide-dutch'],default:1200,min:50,max:5000,kind:'execution'}]};
  let renders = 0, accepts = 0, failPath = '', failStatus, timerId = 0;
  class TestFormData {
    constructor(form) { this.values = form.values; }
    get(key) { return this.values[key] ?? null; }
    has(key) { return Object.hasOwn(this.values, key) && this.values[key] !== false; }
    getAll(key) {return Array.isArray(this.values[key])?this.values[key]:this.has(key)?[this.values[key]]:[];}
  }
  const context = {
    window: { location: { hash: '#follow' }, addEventListener: (name, callback) => { windowCallbacks[name] = callback; } },
    document: { querySelector: selector => selector === '#follow-workspace' ? root : liveNodes[selector] },
    FormData: TestFormData, Date, URL, console, setInterval: callback => { const id = ++timerId; timers.set(id, callback); return id; }, clearInterval: id => timers.delete(id)
  };
  vm.createContext(context);
  if(shared)vm.runInContext(sharedCode,context);
  vm.runInContext(code, context);
  const follow = context.window.SavvyFollow;
  follow.configure({
    getAppState: () => globalState,
    renderApp: () => { renders++; void follow.ensureLoaded(); },
    acceptConfidence:data=>{confidenceAccepts++;globalState.forecast.confidence=copy(data.confidence);},
    acceptState: data => { accepts++; Object.assign(globalState, copy(data)); }, toast: () => {},
    request: async (url, options = {}) => {
      calls.push({ url, options });
      if (url === failPath) { const error = new Error('Server says <retry>'); error.status = failStatus; throw error; }
      if(url==='/api/inference')return {version:1,status:inferenceStatus,previewId:'inference-preview-1',roundsUsed:[1,2],candidates:inferenceStatus==='unavailable'?[]:[{id:'ordinary-one',rules:{profile:'us-chess',firstRoundColor:'W'},acceleration:'none',status:'complete',metrics:{opponentMatched:8,opponentComparable:10,colorMatched:6,colorComparable:8,byeMatched:1,byeComparable:1},rounds:[{round:1,status:'ok',metrics:{opponentMatched:4,opponentComparable:5,colorMatched:3,colorComparable:4,byeMatched:1,byeComparable:1},issues:['Review <history>']}],assumptions:['Initial color <unknown>']},{id:'baku-two',rules:{profile:'fide-dutch',firstRoundColor:'B'},acceleration:'baku',status:'partial',metrics:{opponentMatched:8,opponentComparable:10,colorMatched:6,colorComparable:8,byeMatched:1,byeComparable:1},rounds:[],assumptions:[]}],assumptions:['Only supported <choices> compared.'],limits:{hypothesesTotal:8,hypothesesAssessed:2,complete:false},notice:'Measured fit <only>; not actual rule confirmation.'};
      if(url==='/api/inference/apply')return {tournament:{...copy(globalState.tournament),name:'Applied inferred event'},rules:{profile:'us-chess',firstRoundColor:'W'},forecast:{status:'ok',pairings:[]}};      if(url==='/api/confidence')return {confidence:{status:'partial',scenarios:{total:4,evaluated:3,usable:2,blocked:1,unassessed:1,coveragePercent:75,successfulCoveragePercent:50},dataCompleteness:{percent:75,completeRecords:6,expectedRecords:8},players:[],unassessedReasons:['Budget <limited>']}};
      if (url === '/api/follow/status') return { tracking: globalState.tournament.tracking, readiness: { ready: false, issues: ['Confirm <system>'], completedRounds: globalState.tournament.completedRounds } };
      if (url === '/api/import') return { tournament: copy(responseTournament) };
      if (url === '/api/follow/preview') return { previewId: 'preview-1', baseHash: 'before', autoApplySafe, summary: { addedPlayers: 2, addedResults: 2, updatedResults: 0, corrections: [{ name: 'A <player>', round: 1 }], conflicts: [], warnings: ['Check <colors>'], ...previewSummary }, tournament: copy(responseTournament) };
      if (url === '/api/follow/apply') return { tournament: { ...copy(responseTournament), tracking: copy(globalState.tournament.tracking) }, forecast: { status: 'ok', pairings: [] } };
      if (url === '/api/follow/new') return { tournament: { ...copy(initial), name: options.body.name, section: options.body.section, tracking: { ...copy(initial.tracking), ...options.body } }, forecast: { status: 'blocked', pairings: [] } };
      if (url === '/api/follow/settings') return { rules:options.body.rules||globalState.rules, tournament: { ...copy(globalState.tournament), name: options.body.name??globalState.tournament.name, forecastSettings:options.body.forecastSettings??globalState.tournament.forecastSettings, tracking: { ...copy(globalState.tournament.tracking), ...options.body } } };
      throw new Error(`Unexpected URL: ${url}`);
    }
  });
  follow.bind();
  const form = (id, values, kind) => ({ id, values, dataset: { followForm: kind }, reportValidity: () => true,querySelector:selector=>shared&&selector==='[data-rule-control]'?{}:null });
  const submit = (id, values, kind) => callbacks.submit({ target: form(id, values, kind), preventDefault: () => {} });
  const click = (action,candidateId) => callbacks.click({ target: { closest: () => ({ disabled: false, dataset: { followAction: action,candidateId } }) } });
  const change = (id, value, checked, files) => callbacks.change({ target: { id, value, checked, files, closest: () => null } });
  const input = (id, value) => callbacks.input({ target: { id, value, closest: () => null } });
  const edit=(values)=>callbacks.input({target:{id:'follow-settings-rule-usColorMethod',closest:selector=>selector==='#follow-settings'?form('follow-settings',values,'settings'):null}});
  return { edit,confidenceAccepts:()=>confidenceAccepts,follow, globalState, calls, timers, click, change, input, submit, context, liveNodes, renders: () => renders, accepts: () => accepts, fail: (url, status) => { failPath = url; failStatus = status; }, responseTournament };
}

(async () => {
  const unknownInitialColor = harness({shared:true});
  unknownInitialColor.globalState.ruleCatalog.controls.push({key:'firstRoundColor',label:'Initial top-seed color',type:'select',profiles:['us-chess','fide-dutch'],options:[{value:'W',label:'White'},{value:'B',label:'Black'}],default:'W',scenarioEligible:true});
  unknownInitialColor.click('new');
  unknownInitialColor.submit('follow-new',{name:'A new event',profile:'unknown',firstRoundColor:'',schedulePolicy:'unknown'},'new');
  await settle();
  assert.ok(unknownInitialColor.calls.some(call=>call.url==='/api/follow/new'),'new events must allow an unknown initial color with the real rule catalog');
  const selectedSource = harness();
  selectedSource.change('follow-source-kind', 'pairings');
  selectedSource.input('follow-source-section', 'Open');
  selectedSource.input('follow-source-round', '1');
  selectedSource.submit('follow-source-form', {url:'https://www.chessroster.com/tournaments/example/reports'});
  await settle();
  const selectedRequest = selectedSource.calls.find(call=>call.url==='/api/follow/preview').options.body;
  assert.equal(selectedRequest.reportType,'pairings');
  assert.equal(selectedRequest.section,'Open');
  assert.equal(selectedRequest.round,1);
  const registrationSource = harness();
  registrationSource.input('follow-source-round','7');
  registrationSource.change('follow-source-kind','registration');
  registrationSource.submit('follow-source-form',{url:'https://www.kingregistration.com/event/example'});
  await settle();
  const registrationRequest = registrationSource.calls.find(call=>call.url==='/api/follow/preview').options.body;
  assert.equal(registrationRequest.reportType,'registration');
  assert.equal(registrationRequest.round,undefined,'registration mode never applies a historical-round filter');
  const h = harness();
  let html = h.follow.render();
  assert.match(html, /Follow the next pairing/);
  assert.match(html, /Not known yet/);
  assert.match(html, /No opponent list is needed to start following/);
  assert.match(html, /&lt;script&gt;Event&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>Event/);
  assert.match(html, /<strong>Unknown<\/strong><span>Total rounds/);
  assert.doesNotMatch(html, /value="us-chess" selected/);
  assert.doesNotMatch(html, /value="W" selected/);
  assert.match(html, /name="acceleration"[^>]*><option value="unknown" selected>Not known yet/);
  await h.follow.ensureLoaded();
  await settle();
  assert.equal(h.calls.filter(c => c.url === '/api/follow/status').length, 1, 'status render must not loop');
  assert.match(h.follow.render(), /Confirm &lt;system&gt;/);

  h.click('new');
  h.submit('follow-new', { name: 'Any club event', section: '', playerQuery: '12345678', sourceUrl: '', rounds: '', profile: 'unknown', firstRoundColor: '', schedulePolicy: 'unknown', mergeRound: '' }, 'new');
  await settle();
  const creation = h.calls.find(c => c.url === '/api/follow/new');
  assert.equal(creation.options.body.rounds, null);
  assert.equal(creation.options.body.firstRoundColor, null);
  assert.equal(creation.options.body.profile, 'unknown');
  assert.equal(creation.options.body.startingOrderKnown, false);
  assert.equal(creation.options.body.schedulePolicy, 'unknown');
  assert.equal(creation.options.body.acceleration, 'unknown');
  assert.equal(creation.options.body.playerQuery, '12345678');
  assert.ok(!Object.hasOwn(creation.options.body, 'opponentId'));
  assert.equal(h.accepts(), 1);

  h.input('follow-check-url', 'https://ratings.uschess.org/event/example');
  h.submit('follow-source-form', { url: 'https://ratings.uschess.org/event/example' });
  await settle();
  assert.equal(h.accepts(), 1, 'checking results must never apply them');
  html = h.follow.render();
  assert.match(html, /Review the new standings/);
  assert.match(html, /Check &lt;colors&gt;/);
  assert.match(html, /A &lt;player&gt;: round 1 changes/);
  assert.match(html, /2<\/strong><span>New \/ updated round records/);
  assert.equal(h.calls.filter(c => c.url === '/api/follow/apply').length, 0);
  h.click('apply');
  await settle();
  assert.equal(h.accepts(), 2);
  assert.equal(h.calls.filter(c => c.url === '/api/follow/apply').length, 1);
  assert.equal(h.calls.find(c => c.url === '/api/follow/apply').options.body.previewId, 'preview-1');
  assert.equal(h.globalState.tournament.tracking.playerQuery, '12345678');

  h.submit('follow-paste-form', { text: 'name,rating\nA,1800' });
  await settle();
  assert.equal(h.calls.at(-1).options.body.filename, 'standings.csv');
  h.click('discard');
  h.change('follow-file', '', false, [{ name: 'standings.csv', size: 18, arrayBuffer: async () => new ArrayBuffer(18) }]);
  await settle();
  const imported = h.calls.find(c => c.url === '/api/import');
  assert.equal(imported.options.headers['X-Filename'], 'standings.csv');
  assert.equal(h.calls.at(-1).url, '/api/follow/preview');
  assert.equal(h.accepts(), 2, 'uploads must stay in review until applied');
  h.fail('/api/follow/apply', 409);
  h.click('apply');
  await settle();
  assert.match(h.follow.render(), /Server says &lt;retry&gt;/);
  assert.doesNotMatch(h.follow.render(), /Review the new standings/);

  const auto = harness({ sourceUrl: 'https://ratings.uschess.org/event/example', followStatus: true });
  auto.change('follow-auto-check', '', true);
  assert.equal(auto.timers.size, 1);
  const rendersBefore = auto.renders();
  [...auto.timers.values()][0]();
  await settle();
  assert.equal(auto.calls.filter(c => c.url === '/api/follow/preview').length, 1);
  assert.equal(auto.calls.filter(c => c.url === '/api/follow/apply').length, 0);
  assert.equal(auto.renders(), rendersBefore+1, 'a correction needing review becomes visible on Follow');
  assert.equal(auto.liveNodes['[data-follow-action="review-update"]'].hidden, false);
  [...auto.timers.values()][0]();
  await settle();
  assert.equal(auto.calls.length, 1, 'an existing review must not be replaced by polling');
  auto.globalState.offline = true;
  [...auto.timers.values()][0]();
  assert.equal(auto.timers.size, 0);
  assert.equal(auto.calls.length, 1);

  const streamed=harness({sourceUrl:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=current-pairings',followStatus:true,autoApplySafe:true});
  streamed.change('follow-auto-check','',true);[...streamed.timers.values()][0]();await settle();
  assert.equal(streamed.accepts(),1,'a safe streamed result becomes saved history automatically');
  assert.equal(streamed.calls.find(call=>call.url==='/api/follow/apply').options.body.automatic,true);
  const paused=harness({sourceUrl:'https://example.org/results',followStatus:true,autoApplySafe:true});
  let resultDraft=false;
  paused.context.window.SavvyLiveRounds={hasUnsavedChanges:()=>resultDraft,renderPublished:()=>'',renderForecast:()=>''};
  paused.change('follow-auto-check','',true);[...paused.timers.values()][0]();resultDraft=true;await settle();
  assert.equal(paused.calls.filter(call=>call.url==='/api/follow/apply').length,0,'a result entered while the source fetch runs prevents automatic apply');
  const beforePause=paused.calls.length;[...paused.timers.values()][0]();await settle();assert.equal(paused.calls.length,beforePause,'live following pauses during unsaved result entry');

  const select=harness({followStatus:true});select.globalState.tournament.players=copy(select.responseTournament.players);
  select.change('follow-focus-player','one');await settle();
  assert.deepEqual(copy(select.calls.find(call=>call.url==='/api/follow/settings').options.body),{focusPlayerId:'one'});
  assert.equal(select.globalState.tournament.name,'<script>Event</script>','focus selection preserves event setup');
  assert.equal(select.globalState.tournament.tracking.focusPlayerId,'one');

  const cutoff=harness({sourceUrl:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=standings&round=1',followStatus:true});
  cutoff.globalState.tournament.tracking.sourceRound=1;cutoff.click('follow-latest');await settle();
  const latest=cutoff.calls.find(call=>call.url==='/api/follow/settings').options.body;
  assert.equal(latest.sourceRound,'');assert.equal(new URL(latest.sourceUrl).searchParams.has('round'),false,'latest mode removes both saved and URL cutoffs');

  const leave = harness({ sourceUrl: 'https://ratings.uschess.org/event/example', followStatus: true });
  leave.change('follow-auto-check', '', true);
  leave.context.window.location.hash = '#forecast';
  leave.globalState.view = 'forecast';
  leave.follow.onViewChange('forecast');
  assert.equal(leave.timers.size, 0);

  const stopped = harness({ offline: true });
  stopped.click('new');
  stopped.submit('follow-source-form', { url: 'https://ratings.uschess.org/event/example' });
  await stopped.follow.ensureLoaded();
  await settle();
  assert.equal(stopped.calls.length, 0);
  assert.match(stopped.follow.render(), /Saved view · connection required/);

  const focus = harness({ followStatus: true });
  focus.globalState.tournament.players = copy(focus.responseTournament.players);
  focus.globalState.tournament.tracking.focusPlayerId = 'one';
  focus.globalState.forecast = { status: 'ok', pairings: [{ white: { id: 'one', name: 'Player <One>' }, black: { id: 'two', name: 'Other' } }] };
  assert.match(focus.follow.render(), /current candidate pairs you with Other as White/);
  focus.globalState.forecast.orientationUnconfirmed = true;
  assert.match(focus.follow.render(), /under the selected White color hypothesis/);
  assert.doesNotMatch(focus.follow.render(), /Other as White/);
  focus.globalState.stale = true;
  assert.doesNotMatch(focus.follow.render(), /current candidate pairs you/);

  const acceleration = harness({ followStatus: true });
  acceleration.submit('follow-settings', { name: 'Declared Baku event', rounds: '7', profile: 'fide-dutch', acceleration: 'baku', schedulePolicy: 'single' }, 'settings');
  await settle();
  const savedAcceleration = acceleration.calls.find(call => call.url === '/api/follow/settings');
  assert.equal(savedAcceleration.options.body.acceleration, 'baku');
  assert.match(acceleration.follow.render(), /value="baku" selected>FIDE Baku/);
  assert.match(acceleration.follow.render(), /Baku requires confirmed total rounds and the FIDE Dutch procedure/);

  const shared = harness({shared:true,followStatus:true});
  html=shared.follow.render();assert.match(html,/Forecast rules and plausible alternatives/);assert.match(html,/name="usColorMethod"/);assert.match(html,/How stable is this forecast/);
  shared.globalState.tournament.players=copy(shared.responseTournament.players);
  shared.submit('follow-settings',{name:'Known event',profile:'us-chess',firstRoundColor:'B',usColorMethod:'top-down',searchMillis:'1500','ruleKnowledge.usColorMethod':'known','ruleAlternatives.usColorMethod':['"look-ahead"']},'settings');
  await settle();
  const configured=shared.calls.find(call=>call.url==='/api/follow/settings');
  assert.equal(configured.options.body.rules.usColorMethod,'top-down');assert.equal(configured.options.body.rules.firstRoundColor,'B');assert.equal(configured.options.body.forecastSettings.ruleKnowledge.usColorMethod,'known');assert.deepEqual(Array.from(configured.options.body.forecastSettings.ruleAlternatives.usColorMethod),['look-ahead']);
  shared.click('analyze-confidence');await settle();assert.equal(shared.confidenceAccepts(),1);assert.match(shared.follow.render(),/75%/);assert.match(shared.follow.render(),/Budget &lt;limited&gt;/);
  shared.globalState.analysisPending=true;html=shared.follow.render();assert.match(html,/data-follow-action="analyze-confidence" disabled>Analyzing confidence/);shared.click('analyze-confidence');await settle();assert.equal(shared.confidenceAccepts(),1);
  shared.globalState.analysisPending=false;shared.edit({name:'Unsaved event',profile:'us-chess',usColorMethod:'look-ahead'});html=shared.follow.render();assert.match(html,/Earlier percentages are hidden/);assert.match(html,/Save the edited event settings/);shared.click('analyze-confidence');await settle();assert.equal(shared.confidenceAccepts(),1);
  const learned=harness({shared:true,followStatus:true});learned.globalState.tournament.players=copy(learned.responseTournament.players);learned.globalState.tournament.completedRounds=2;
  html=learned.follow.render();assert.match(html,/Learn from published pairings/);assert.equal(learned.calls.length,0,'inference must never run automatically');
  learned.click('inference-compare');await settle();assert.equal(learned.calls.filter(call=>call.url==='/api/inference').length,1);assert.deepEqual(Object.keys(learned.calls.at(-1).options.body),[]);assert.equal(learned.accepts(),0,'comparison must be read only');
  html=learned.follow.render();assert.match(html,/8 \/ 10/);assert.match(html,/6 \/ 8/);assert.match(html,/1 \/ 1/);assert.match(html,/Same measured fit/);assert.match(html,/FIDE Baku acceleration/);assert.match(html,/Ordinary, unaccelerated/);assert.match(html,/Review &lt;history&gt;/);assert.match(html,/Initial color &lt;unknown&gt;/);assert.match(html,/2 \/ 8 hypotheses assessed/);assert.match(html,/Equal measured fit is a tie, not a probability/);assert.equal(learned.calls.filter(call=>call.url==='/api/inference/apply').length,0);
  learned.click('inference-apply','ordinary-one');await settle();const chosen=learned.calls.find(call=>call.url==='/api/inference/apply');assert.equal(chosen.options.body.previewId,'inference-preview-1');assert.equal(chosen.options.body.candidateId,'ordinary-one');assert.equal(learned.accepts(),1);assert.match(learned.follow.render(),/Inferred hypothesis selected/);assert.match(learned.follow.render(),/not confirmed event rules/);
  const changedInference=harness({shared:true,followStatus:true});changedInference.globalState.tournament.players=copy(changedInference.responseTournament.players);changedInference.click('inference-compare');await settle();changedInference.edit({name:'Edited',profile:'us-chess'});assert.doesNotMatch(changedInference.follow.render(),/Use this hypothesis/);changedInference.click('inference-apply','ordinary-one');await settle();assert.equal(changedInference.calls.filter(call=>call.url==='/api/inference/apply').length,0);
  const conflict=harness({shared:true,followStatus:true});conflict.globalState.tournament.players=copy(conflict.responseTournament.players);conflict.click('inference-compare');await settle();conflict.fail('/api/inference/apply',409);conflict.click('inference-apply','ordinary-one');await settle();assert.match(conflict.follow.render(),/Server says &lt;retry&gt;/);assert.doesNotMatch(conflict.follow.render(),/Use this hypothesis/);
  const unavailable=harness({shared:true,followStatus:true,inferenceStatus:'unavailable'});unavailable.globalState.tournament.players=copy(unavailable.responseTournament.players);unavailable.click('inference-compare');await settle();assert.match(unavailable.follow.render(),/Comparison unavailable/);assert.match(unavailable.follow.render(),/No supported hypothesis could be compared/);
  const managed=harness({shared:true,followStatus:true});managed.globalState.tournament.players=copy(managed.responseTournament.players);managed.globalState.tournament.managed={enabled:true};managed.click('inference-compare');await settle();assert.equal(managed.calls.length,0);assert.match(managed.follow.render(),/Inference cannot replace/);
  const cachedInference=harness({shared:true,offline:true,followStatus:true});cachedInference.globalState.tournament.players=copy(cachedInference.responseTournament.players);cachedInference.click('inference-compare');await settle();assert.equal(cachedInference.calls.length,0);
  const persisted=harness({shared:true,followStatus:true});persisted.globalState.tournament.tracking.inferredHypothesis={profile:'fide-dutch',acceleration:'baku',description:'Unconfirmed hypothesis'};assert.match(persisted.follow.render(),/Inferred hypothesis selected/);assert.match(persisted.follow.render(),/not confirmed event rules/);
  persisted.globalState.tournament.tracking.profile='us-chess';persisted.globalState.tournament.tracking.firstRoundColor='W';persisted.globalState.rules={profile:'fide-dutch',firstRoundColor:'B'};
  assert.match(persisted.follow.render(),/data-rule-profile-value="fide-dutch"/);
  persisted.submit('follow-settings',{name:'Metadata only',profile:'us-chess',firstRoundColor:'W'},'settings');await settle();const preservedHypothesis=persisted.calls.find(call=>call.url==='/api/follow/settings');assert.equal(preservedHypothesis.options.body.profile,'us-chess');assert.equal(preservedHypothesis.options.body.firstRoundColor,'W');assert.equal(preservedHypothesis.options.body.rules.profile,'fide-dutch');assert.equal(preservedHypothesis.options.body.rules.firstRoundColor,'B');
  const currentReport=harness({sourceUrl:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=current-pairings'});
  const firstUse=harness({shared:true});const firstUseHTML=firstUse.follow.render();assert.ok(firstUseHTML.indexOf('Import tournament data by URL')<firstUseHTML.indexOf('How stable is this forecast?'),'An empty event should invite the URL import before analysis.');
  currentReport.submit('follow-source-form',{url:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=current-pairings'});await settle();
  assert.equal(currentReport.calls.find(call=>call.url==='/api/follow/preview').options.body.reportType,'pairings');
  const standingsReport=harness({sourceUrl:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=standings&round=1'});
  standingsReport.submit('follow-source-form',{url:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=standings&round=1'});await settle();
  assert.equal(standingsReport.calls.find(call=>call.url==='/api/follow/preview').options.body.reportType,'standings');
  const live=harness({shared:true});live.globalState.tournament.completedRounds=1;
  live.globalState.tournament.players='abcd'.split('').map(id=>({id,name:id,results:[]}));
  for(const [round,a,b,code]of[[1,'a','b','D'],[1,'c','d','D'],[2,'a','c','UNPLAYED'],[2,'b','d','UNPLAYED']])for(const[id,other,color]of[[a,b,'W'],[b,a,'B']])live.globalState.tournament.players.find(p=>p.id===id).results.push({round,opponentId:other,color,result:code,played:code!=='UNPLAYED'});
  html=live.follow.render();assert.match(html,/Forecast round 3/);assert.match(html,/2 games awaiting results/);assert.match(html,/Analyze round 3 scenarios/);assert.match(html,/Update published pairings/);
  live.globalState.forecast.confidence={status:'partial',targetRound:3,projection:{actualCompletedRounds:1,analysisThroughRound:2,provisional:true},players:[],scenarios:{},dataCompleteness:{}};
  html=live.follow.render();assert.match(html,/Round 3 scenario forecast/);assert.match(html,/Completed rounds: 1/);
  const roundReview=harness({sourceUrl:'https://www.chessroster.com/tournaments/example/reports?section=3&reportType=standings',previewSummary:{missingHistory:[{playerId:'missing',name:'BUPESHNATH <ARJUN>',round:6}]}});
  roundReview.globalState.tournament.rounds=7;roundReview.globalState.tournament.completedRounds=5;
  roundReview.globalState.tournament.players=copy(roundReview.responseTournament.players);
  roundReview.globalState.tournament.players.forEach(player=>{player.results[0].round=5;});
  roundReview.responseTournament.rounds=7;roundReview.responseTournament.completedRounds=5;
  roundReview.responseTournament.players.forEach(player=>{player.results=[{...player.results[0],round:5},{...player.results[0],round:6,result:'UNPLAYED',played:false}];});
  roundReview.click('check-live-now');await settle();
  html=roundReview.follow.render();
  assert.match(html,/Round 6 pairings found/);assert.match(html,/forecast round 7/);
  assert.ok(html.indexOf('follow-round-update-title')<html.indexOf('follow-import-preview'),'the new-round transition is visible above the detailed review');
  assert.match(html,/Published through round 6 · Complete through round 5 · Forecast round 7/);
  assert.match(html,/Apply reviewed standings &amp; forecast round 7/);
  assert.match(html,/BUPESHNATH &lt;ARJUN&gt; has no round 6 game, bye or withdrawal record/);
  assert.match(html,/no bye or withdrawal is inferred/);
  assert.equal(roundReview.globalState.tournament.players[0].results.length,1,'preview never advances the saved event');
  // Diagnostics annotate the raw name once, using proposed-event facts.
  roundReview.context.window.SavvyPlayerFacts={plain:p=>`${p.name} [PLAIN FACTS]`,html:p=>p.name,message:(text,t)=>`${text} [${t===roundReview.globalState.tournament?'SAVED':'PROPOSED'} FACTS]`};
  html=roundReview.follow.render();
  assert.doesNotMatch(html.match(/<section class="notice source-notice live-round-update"[\s\S]*?<\/section>/)[0],/PLAIN FACTS/);
  const missingWarnings=html.match(/<li>[^<]*BUPESHNATH[\s\S]*?<\/li>/g)||[];
  assert.ok(missingWarnings.some(w=>w.includes('PROPOSED FACTS')),'coverage warnings use the preview event');
  assert.ok(missingWarnings.every(w=>!w.includes('PLAIN FACTS')),'coverage diagnostics annotate each raw name only once');
  roundReview.click('apply');await settle();html=roundReview.follow.render();
  assert.equal(roundReview.globalState.tournament.players[0].results.at(-1).round,6);
  assert.doesNotMatch(html,/Round 6 pairings found/,'the review banner disappears only after the update is accepted');
  assert.equal(roundReview.calls.filter(call=>call.url==='/api/follow/apply').length,1);

  console.log('Follow UI: unknown setup, source review, explicit apply, polling, offline and live-round projection checks passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
