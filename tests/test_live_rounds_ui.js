'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../web/live-rounds.js'),'utf8');
const followSource=fs.readFileSync(path.join(__dirname,'../web/follow.js'),'utf8');
const opponentsSource=fs.readFileSync(path.join(__dirname,'../web/opponent-forecast.js'),'utf8');
const copy=x=>JSON.parse(JSON.stringify(x));
const settle=async()=>{for(let i=0;i<6;i++)await new Promise(r=>setImmediate(r));};
function fixture(){
  const players='abcde'.split('').map(id=>({id,name:id==='a'?'Alice <script>':id.toUpperCase(),rating:1600,results:[]}));
  for(const [round,a,b,result] of [[1,'a','b','W'],[1,'c','d','W'],[2,'a','c','UNPLAYED'],[2,'b','d','UNPLAYED']]){
    for(const [who,other,color,outcome]of [[a,b,'W',result],[b,a,'B',result==='W'?'L':result]])players.find(p=>p.id===who).results.push({round,opponentId:other,color,result:outcome,played:result!=='UNPLAYED'});
  }
  players[4].results=[{round:1,result:'HBYE',points:.5},{round:2,result:'HBYE',points:.5}];
  return {name:'Club',section:'Open',rounds:5,completedRounds:1,players,tracking:{enabled:true,roundsKnown:true}};
}
function harness({offline=false,managed=false,review=false}={}){
  const callbacks={},followCallbacks={},calls=[],focuses=[],previewNode={hidden:false};
  const root={addEventListener:(type,cb)=>{callbacks[type]=cb;}};
  const followRoot={addEventListener:(type,cb)=>{followCallbacks[type]=cb;}};
  const state={tournament:fixture(),workspaceHash:'saved-1',rules:{profile:'us-chess'},view:'follow',offline,forecast:{status:'blocked',pairings:[]}};
  if(managed)state.tournament.managed={enabled:true};
  const context={window:{addEventListener:()=>{},location:{hash:'#follow'}},document:{querySelector:s=>s==='#follow-published-round'?root:s==='#follow-workspace'?followRoot:s==='[aria-label="Result update review"]'?previewNode:s.startsWith('#live-round-tab-')||s==='#published-round-title'?{focus:()=>focuses.push(s),scrollIntoView:()=>{}}:null},console,URL,Date,setInterval:()=>1,clearInterval:()=>{}};
  vm.createContext(context);vm.runInContext(opponentsSource,context);vm.runInContext(source,context);vm.runInContext(followSource,context);
  const ui=context.window.SavvyLiveRounds,follow=context.window.SavvyFollow;
  let accepts=0,advanced=null,rendered='';
  const redraw=()=>{rendered=follow.render();ui.bind();follow.bind();};
  const hooks={getAppState:()=>state,renderApp:redraw,toast:()=>{},onBusyChange:value=>{state.roundResultsBusy=value;},openPairingEditor:round=>{advanced=round;},acceptState:data=>{accepts++;Object.assign(state,copy(data));redraw();},request:async(url,options)=>{
    calls.push({url,options:copy(options)});
    if(url==='/api/pairings/results/preview')return {previewId:'result-1',summary:{round:2,changedPlayers:2,requiresOutcomeReview:review,previousCompletedRounds:1,proposedCompletedRounds:1,changes:[{name:'Alice <script>',proposed:{color:'W',result:'D'}}],warnings:[]}};
    if(url==='/api/pairings/edit/apply'){
      const tournament=copy(state.tournament);tournament.players[0].results[1].result='D';tournament.players[2].results[1].result='D';
      return {tournament,workspaceHash:'saved-2',forecast:{status:'blocked',pairings:[]}};
    }
    throw Error(`Unexpected ${url}`);
  }};
  ui.configure(hooks);follow.configure(hooks);redraw();
  return {ui,follow,state,calls,focuses,previewNode,html:()=>rendered,accepts:()=>accepts,advanced:()=>advanced,
    click:(action,round)=>callbacks.click({target:{closest:()=>({disabled:false,dataset:{liveAction:action,round}})}}),
    followClick:action=>followCallbacks.click({target:{closest:()=>({disabled:false,dataset:{followAction:action}})}}),
    change:target=>callbacks.change({target}),input:(id,value)=>callbacks.input({target:{id,value}}),
    key:key=>callbacks.keydown({key,target:{getAttribute:()=> 'tab'},preventDefault:()=>{}})};
}
(async()=>{
  let h=harness(),html=h.html();
  assert.match(html,/Published round 2 pairings &amp; results/);
  assert.ok(html.indexOf('follow-published-round')<html.indexOf('follow-next-forecast'));
  assert.ok(html.indexOf('id="follow-focus"')<html.indexOf('id="follow-published-round"'),'player selection is visible above the round tabs');
  assert.match(html,/label id="follow-focus-title" for="follow-focus-player">Forecast for/);
  assert.match(html,/Selection saves automatically and refreshes your forecast/);
  assert.match(html,/role="tablist" aria-label="Published rounds"/);
  assert.match(html,/id="live-round-tab-2" role="tab" aria-selected="true"/);
  assert.match(html,/2 games · 2 awaiting results · 1 byes/);
  assert.match(html,/Alice &lt;script&gt;/);assert.doesNotMatch(html,/<script>/);
  assert.match(html,/Requested half-point bye/);assert.match(html,/Enter results/);
  assert.equal(h.ui.model(h.state.tournament,2).games.length,2,'reciprocal records render once');
  assert.equal(h.calls.length,0,'rendering never writes or imports automatically');
  h.click('round',1);assert.match(h.html(),/Published round 1 pairings &amp; results/);
  h.key('ArrowRight');assert.match(h.html(),/Published round 2 pairings &amp; results/);assert.equal(h.focuses.at(-1),'#live-round-tab-2');
  h.click('edit');assert.match(h.html(),/data-live-result/);
  const game=h.ui.model(h.state.tournament,2).games[0];
  h.change({dataset:{liveResult:game.key},value:'D'});
  h.click('round',1);assert.match(h.html(),/Save or discard your entered results before changing rounds/);assert.match(h.html(),/Published round 2/);
  h.followClick('new');assert.match(h.html(),/before following another event/);
  h.click('review');await settle();
  const patch=h.calls[0];assert.equal(patch.url,'/api/pairings/results/preview');assert.equal(patch.options.body.expectedHash,'saved-1');
  assert.deepEqual(patch.options.body.results,[{whiteId:'a',blackId:'c',result:'D'}]);assert.equal(patch.options.body.boards,undefined);
  assert.equal(h.accepts(),0,'review is read only');assert.match(h.html(),/Review your results/);
  h.click('save');await settle();assert.equal(h.accepts(),1);assert.equal(h.state.workspaceHash,'saved-2');assert.equal(h.ui.hasUnsavedChanges(),false);
  assert.equal(h.state.tournament.players[1].results[1].result,'UNPLAYED');assert.match(h.html(),/Results saved/);
  assert.equal(h.focuses.at(-1),'#published-round-title');

  h=harness({review:true});h.click('edit');h.change({dataset:{liveResult:game.key},value:'D'});h.click('review');await settle();
  assert.match(h.html(),/data-live-action="save" disabled/);
  h.change({id:'live-results-reviewed',checked:true});assert.doesNotMatch(h.html(),/data-live-action="save" disabled/);
  h.input('live-results-reason','Changed source');assert.equal(h.previewNode.hidden,true);h.click('save');await settle();assert.equal(h.calls.length,1);
  h.state.workspaceHash='changed';h.click('review');await settle();assert.equal(h.calls.length,1);assert.match(h.html(),/tournament changed/i);assert.equal(h.ui.hasUnsavedChanges(),true);
  h.click('cancel');assert.equal(h.ui.hasUnsavedChanges(),false);

  h=harness({offline:true});assert.match(h.html(),/data-live-action="edit" disabled/);h.click('edit');assert.doesNotMatch(h.html(),/data-live-result/);
  h.click('round',1);assert.match(h.html(),/Published round 1/);assert.equal(h.calls.length,0);
  h=harness({managed:true});assert.match(h.html(),/Use Run tournament/);assert.doesNotMatch(h.ui.renderPublished(),/data-live-result/);

  h=harness();for(const p of h.state.tournament.players)for(const r of p.results)if(r.round===2)delete r.color;
  html=h.ui.renderPublished();assert.match(html,/Colors unknown/);assert.match(html,/data-live-action="edit" disabled/);
  for(const p of h.state.tournament.players)p.results=[];
  assert.match(h.ui.renderPublished(),/No pairings imported/);assert.match(h.ui.renderPublished(),/Enter pairings manually/);

  h=harness();h.state.tournament.completedRounds=2;
  h.state.forecast={status:'ok',round:3,pairings:[{white:h.state.tournament.players[0],black:h.state.tournament.players[1]}],bye:h.state.tournament.players[4],byePoints:1};
  html=h.ui.renderForecast();assert.match(html,/Round 3 predicted pairings/);assert.match(html,/E · bye \(1 points\)/);
  h.state.tournament.completedRounds=1;
  h.state.forecast={status:'blocked',confidence:{targetRound:3,status:'partial',players:[{playerId:'a',name:'Alice',opponents:[{name:'B',stabilityPercent:100}]}],scenarios:{total:100,evaluated:100,usable:20,blocked:80,successfulCoveragePercent:20,coveragePercent:100}}};
  html=h.ui.renderForecast();assert.match(html,/Usable scenario coverage: 20%/);assert.match(html,/20 of 100 cases produced usable pairings/);assert.match(html,/100 attempted; 80 blocked/);assert.match(html,/Assessment is partial/);
  h.state.tournament.tracking.focusPlayerId='a';
  h.state.forecast.confidence.scenarios.samplingMethod='focus-contrasts-then-spread';
  h.state.forecast.confidence.focusImpact={playerId:'a',pendingGames:[{round:2,whiteId:'a',blackId:'c',whiteName:'Alice <script>',blackName:'C',status:'untested'},{round:2,whiteId:'b',blackId:'d',whiteName:'B',blackName:'D',status:'observed',opponentMayChange:true}],note:'Other outcomes held fixed.'};
  html=h.ui.renderForecast();assert.match(html,/What can change Alice &lt;script&gt;’s forecast/);assert.match(html,/Changed modeled opponent options\/support in matched tests/);assert.match(html,/Individual effect has not been isolated/);assert.match(html,/not a representative sample/);assert.match(html,/Your game/);
  h.state.forecast.round=2;h.state.forecast.issues=['Base forecast needs completed round 2'];assert.doesNotMatch(h.ui.renderForecast(),/Base forecast needs completed round 2/,'a valid round-three projection does not inherit base-round cutoff warnings');
  h.ui.afterImport(h.state.tournament);html=h.ui.renderPublished();h.ui.bind();assert.match(html,/Update applied/);assert.equal(h.focuses.at(-1),'#published-round-title');
  h=harness();
  const players='abcdefghijklm'.split('').map(id=>({id,name:id.toUpperCase(),rating:2000,results:[]}));
  for(const [white,black,result]of[['a','b','W'],['c','d','D'],['e','f','UNPLAYED'],['g','h','UNPLAYED'],['i','j','UNPLAYED'],['k','l','UNPLAYED']])for(const [id,opponent,color,code]of[[white,black,'W',result],[black,white,'B',result==='W'?'L':result]])players.find(p=>p.id===id).results.push({round:5,opponentId:opponent,color,result:code});
  h.state.tournament={name:'R6 partial fixture',rounds:6,completedRounds:4,players,tracking:{focusPlayerId:'a'}};
  h.state.forecast={status:'blocked',round:5,issues:['M is missing round 5'],confidence:{targetRound:6,status:'partial',projection:{unknownParticipation:[{playerId:'m',name:'M',round:5}]},players:[{playerId:'a',name:'A',opponents:[{opponentId:'e',name:'E',supportWeight:.6,stabilityPercent:60,conditions:[{profile:'us-chess',eventChoices:{'participation:5:m':'withdrawn'},results:[{round:5,whiteId:'e',blackId:'f',result:'W'},{round:5,whiteId:'g',blackId:'h',result:'D'},{round:5,whiteId:'i',blackId:'j',result:'L'},{round:5,whiteId:'k',blackId:'l',result:'D'}]}]}]}],scenarios:{total:324,evaluated:48,usable:48,blocked:0,successfulCoveragePercent:14.81}}};
  html=h.ui.renderForecast();assert.match(html,/Round 6 ranked opponent possibilities/);assert.match(html,/4 games remain unfinished · conditional forecasts are available/);assert.match(html,/EXAMPLE ROUTE TO THIS OPPONENT/);assert.match(html,/2 saved game outcomes are fixed/);assert.match(html,/E beats F/);assert.match(html,/M has no round-5 game/);assert.doesNotMatch(html,/No usable assignment|results still needed/);
  h.state.forecast.confidence.scenarios.usable=0;h.state.forecast.confidence.scenarioDetails=[{status:'unassessed',reason:'Known colors are missing'}];
  html=h.ui.renderForecast();assert.match(html,/No tested case produced a usable pairing yet/);assert.match(html,/Known colors are missing/);assert.doesNotMatch(html,/EXAMPLE ROUTE TO THIS OPPONENT/);
  h.state.tournament.forecastSettings={includeMissingResults:false};assert.match(h.ui.renderForecast(),/Forecast with unfinished games/);
  // New published rounds follow the latest tab, while explicit historical browsing is retained.
  h=harness();h.state.tournament.rounds=7;h.state.tournament.completedRounds=5;
  for(const player of h.state.tournament.players)player.results=player.results.filter(r=>r.round===2).map(r=>({...r,round:5,result:r.opponentId?'D':r.result,played:!!r.opponentId}));
  h.ui.afterImport(h.state.tournament);
  assert.match(h.ui.renderPublished(),/Published round 5 pairings &amp; results/);
  h.state.tournament.latestRound=7;
  assert.equal(h.ui.roundSummary(h.state.tournament).latestPublishedRound,5,'metadata alone never advances a published round');
  assert.equal(h.ui.roundSummary(h.state.tournament).targetRound,6);
  for(const player of h.state.tournament.players)player.results.push({...player.results[0],round:6,result:player.id==='e'?'HBYE':'UNPLAYED',played:false});
  assert.match(h.ui.renderPublished(),/Published round 6 pairings &amp; results/,'following latest advances after accepted source data');
  assert.equal(h.ui.roundSummary(h.state.tournament).targetRound,7);
  h.state.forecast.confidence={status:'partial',targetRound:6,players:[{playerId:'a',name:'A',opponents:[{opponentId:'b',name:'STALE OPPONENT',stabilityPercent:77}]}],scenarios:{usable:1,total:1}};
  assert.doesNotMatch(h.ui.renderForecast(),/STALE OPPONENT|77%/,'a previous target assessment cannot appear under round seven');
  assert.match(h.ui.renderForecast(),/Round 7 possible opponents/);
  h.click('round',5);
  html=h.ui.renderPublished();assert.match(html,/Published round 5 pairings &amp; results/);assert.match(html,/Round 6 pairings are available/);assert.match(html,/Show latest round/);
  h.click('latest');assert.match(h.html(),/Published round 6 pairings &amp; results/);
  h.click('edit');const pendingBoard=h.ui.model(h.state.tournament,6).games[0];h.change({dataset:{liveResult:pendingBoard.key},value:'D'});
  for(const player of h.state.tournament.players)player.results.push({...player.results.at(-1),round:7});
  html=h.ui.renderPublished();assert.match(html,/Published round 6 pairings &amp; results/,'incoming rounds do not discard or move unsaved result entries');assert.ok(h.ui.hasUnsavedChanges());
  html=h.ui.renderForecast();assert.match(html,/Final round in progress/);assert.doesNotMatch(html,/Round 8|STALE OPPONENT|Section complete/);
  h.click('cancel');h.click('latest');assert.match(h.html(),/Published round 7 pairings &amp; results/);
  h.state.tournament.completedRounds=7;assert.match(h.ui.renderForecast(),/Section complete/);
  h.state.tournament.completedRounds=4;h.state.tournament.players.forEach(player=>{player.results=player.results.filter(r=>r.round<7);});
  assert.equal(h.ui.roundSummary(h.state.tournament).targetRound,7,'a lagging completed-round counter does not hide a later published round');

  console.log('Live round UI passed: round tabs, keyboard navigation, published/forecast separation, changed-board-only review/save, dirty/stale guards, source focus, offline browsing, unknown colors, byes and usable coverage.');
})().catch(error=>{console.error(error);process.exitCode=1;});
