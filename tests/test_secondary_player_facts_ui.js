'use strict';
// Verify shared player facts receive each view's own event and historical cutoff.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const copy=value=>JSON.parse(JSON.stringify(value));
const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setImmediate(resolve));};
function harness(file,extra={}){
  const calls=[],callbacks={};
  const root={addEventListener:(event,callback)=>{callbacks[event]=callback;}};
  const facts={
    plain(player,t,opts={}){calls.push({kind:'plain',player,t,opts});const id=typeof player==='object'?player?.id:player;const p=(t.players||[]).find(p=>String(p.id)===String(id))||player;return String(p?.name??id)+' [facts '+t.name+' / '+(opts.throughRound??'current')+']';},
    html(player,t,opts={}){calls.push({kind:'html',player,t,opts});return esc(facts.plain(player,t,opts))+'<span class="test-facts">facts</span>';},
    message(text,t,opts={}){calls.push({kind:'message',t,opts});return esc(text);}
  };
  const ctx={window:{SavvyPlayerFacts:facts},document:{querySelector:()=>root},console,Date,...extra};
  vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/'+file),'utf8'),ctx);
  return {ctx,calls,callbacks};
}
const players=[
  {id:'a',name:'Ada <img>',rating:1800,results:[{round:1,result:'W',color:'W',played:true,opponentId:'b'}]},
  {id:'b',name:'Ben',rating:1700,results:[{round:1,result:'L',color:'B',played:true,opponentId:'a'}]}
];
(async()=>{
  const before={name:'Before round one',rounds:1,completedRounds:0,players:players.map(p=>({...copy(p),results:[]}))};
  const board={board:1,white:{...copy(before.players[0]),score:0},black:{...copy(before.players[1]),score:0}};
  const tournament={name:'Current club',section:'Open',rounds:1,completedRounds:1,players:copy(players),
    managed:{enabled:true,eventId:'club',revision:3,rounds:[{number:1,status:'closed',results:{1:'W'},snapshot:{pairings:[board],byes:[],requestedByes:[],inputSnapshot:before}}]}};
  const app={tournament,rules:{profile:'us-chess'},directorStatus:{enabled:true,standings:players.map((p,i)=>({...copy(p),score:i?0:1}))}};
  const d=harness('director.js'),director=d.ctx.window.SavvyDirector;
  director.configure({getAppState:()=>app});
  const directorHTML=director.render();
  assert.match(directorHTML,/Ada &lt;img&gt;/);assert.doesNotMatch(directorHTML,/<img>/);
  assert.ok(d.calls.some(c=>c.kind==='html'&&c.t===before&&c.opts.throughRound===0),'Issued history must use its original input snapshot');
  assert.ok(d.calls.some(c=>c.kind==='html'&&c.t===tournament),'Roster and standings use the current managed event');
  assert.match(directorHTML,/name="name" value=""|value="" maxlength="160"/,'The editable name remains an undecorated input');

  const replay={name:'Replay cutoff',rounds:3,completedRounds:1,players:copy(players)};
  const replaySource={...copy(replay),name:'Full replay source'};
  replaySource.players[0].results.push({round:3,result:'W',played:true,color:'W',opponentId:'b'});
  const s=harness('simulation.js',{localStorage:{getItem:()=>null,setItem:()=>{}}}),sim=s.ctx.window.SavvySimulation;
  sim.configure({getAppState:()=>({tournament:{name:'Unrelated live event',players:copy(players)},rules:{profile:'us-chess'},offline:false}),
    renderApp:()=>sim.render(),request:async url=>{
      if(url==='/api/sample')return {metadata:{name:'Full replay source',rounds:3,players:2},tournament:replaySource};
      return {throughRound:1,targetRound:2,tournament:replay,sourceSummary:{rounds:3,players:2,warnings:[],assumptions:[],provenance:{}},
        forecast:{status:'ok',pairings:[board],requestedByes:[],byes:[],issues:[],warnings:[],scheduleContext:{}},
        comparison:{boards:[{player1:players[0],player2:players[1],whiteId:'a',reciprocal:true,colorsKnown:true,opponentMatch:true,colorMatch:true}],observedByes:[],notes:[]},
        roundStatus:{issues:[]},coverage:[]};
    }});
  sim.ensureLoaded();await settle();
  const replayHTML=sim.render();
  assert.match(replayHTML,/Replay cutoff \/ 1/);
  assert.ok(s.calls.some(c=>c.kind==='html'),'Replay prediction and comparison names use shared facts');
  assert.ok(s.calls.every(c=>c.t===replay&&c.opts.throughRound===1),'Replay facts must never use the active event or later source history');

  const editorEvent={name:'Edited historical round',rounds:4,completedRounds:1,players:copy(players)};
  const e=harness('pairing-edits.js'),editor=e.ctx.window.SavvyPairingEdits;
  editor.configure({getAppState:()=>({tournament:editorEvent})});
  const editorHTML=editor.render();
  assert.match(editorHTML,/Ada &lt;img&gt;/);assert.doesNotMatch(editorHTML,/<img>/);
  assert.ok(e.calls.some(c=>c.kind==='plain'&&c.t===editorEvent&&c.opts.throughRound===0),'Historical player options use facts before the edited round');
  assert.doesNotMatch(editorHTML,/<option[^>]*>[^<]*<span/,'Option labels must use plain text, not badge HTML');

  const r=harness('rule-controls.js'),controls=r.ctx.window.SavvyRuleControls;
  const confidenceHTML=controls.renderConfidence({tournament:editorEvent,focusPlayerId:'a',assessment:{status:'partial',
    players:[{playerId:'a',name:'Ada <img>',opponents:[{opponentId:'b',name:'Ben',stabilityPercent:100}]}],scenarios:{},dataCompleteness:{}}});
  assert.match(confidenceHTML,/Ada &lt;img&gt;/);
  assert.ok(r.calls.some(c=>c.kind==='html'&&c.player.id==='a'&&c.t===editorEvent));
  assert.ok(r.calls.some(c=>c.kind==='html'&&c.player.id==='b'&&c.t===editorEvent));
  console.log('Secondary player facts: correct event isolation, historical cutoffs, plain option labels and confidence names passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});

