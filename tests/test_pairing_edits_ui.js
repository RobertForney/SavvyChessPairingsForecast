'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(process.env.SAVVY_PAIRING_EDITS_SOURCE || path.join(__dirname,'../web/pairing-edits.js'),'utf8');
const copy=value=>JSON.parse(JSON.stringify(value));
const settle=async()=>{for(let i=0;i<5;i++)await new Promise(resolve=>setImmediate(resolve));};
function fixture(){
  const players='abcd'.split('').map(id=>({id,name:id==='a'?'A <script>':id.toUpperCase(),rating:1600,results:[]}));
  for(const [a,b]of[['a','b'],['c','d']])for(const [who,other,color,result]of[[a,b,'W','W'],[b,a,'B','L']])players.find(p=>p.id===who).results=[{round:1,opponentId:other,color,result,played:true}];
  return {name:'Club',rounds:5,completedRounds:1,players,tracking:{enabled:true}};
}
function harness({offline=false,managed=false}={}){
  const callbacks={},calls=[],previewNode={hidden:false};
  const root={addEventListener:(name,cb)=>{callbacks[name]=cb;}};
  const global={tournament:fixture(),offline,busy:false};
  if(managed)global.tournament.managed={enabled:true};
  const context={window:{},document:{querySelector:s=>s==='#pairing-edit-workspace'?root:s==='#pairing-edit-preview'?previewNode:null},console};
  vm.createContext(context);vm.runInContext(source,context);
  const ui=context.window.SavvyPairingEdits;
  let accepts=0;
  ui.configure({getAppState:()=>global,renderApp:()=>ui.render(),acceptState:data=>{accepts++;Object.assign(global,copy(data));},toast:()=>{},request:async(url,options)=>{
    calls.push({url,options:copy(options)});
    if(url.endsWith('/preview'))return {previewId:'manual-1',summary:{round:1,changedPlayers:2,previousCompletedRounds:1,proposedCompletedRounds:1,requiresOutcomeReview:true,warnings:['Verify <history>'],changes:[{name:'A <script>',previous:[{opponentId:'b',color:'W',result:'W'}],proposed:{opponentId:'d',color:'W',result:'UNPLAYED'}}],cancelledRequests:[{name:'A <script>',round:1,previousRequest:{points:.5},actualAssignment:{opponentId:'d',result:'UNPLAYED',color:'W'}}]}};
    return {tournament:{...copy(global.tournament),name:'Corrected'}};
  }});
  ui.render();ui.bind();
  return {ui,global,calls,previewNode,accepts:()=>accepts,input:(id,value)=>callbacks.input({target:{id,value}}),change:(target)=>callbacks.change({target}),click:(action,row)=>callbacks.click({target:{closest:()=>({disabled:false,dataset:{pairingEditAction:action,row:String(row)}})}}),toggle:open=>callbacks.toggle({target:{tagName:'DETAILS',open}})};
}
const field=(index,name,value)=>({dataset:{editBoard:String(index),editField:name},value,checked:value});
(async()=>{
  let h=harness();
  let html=h.ui.render();assert.match(html,/A &lt;script&gt;/);assert.doesNotMatch(html,/<script>/);assert.match(html,/aria-label="Board 1 White"/);assert.match(html,/aria-label="Board 1 outcome"/);assert.match(html,/<summary>/);
  h.toggle(true);assert.match(h.ui.render(),/class="panel-body" open/);
  h.change(field(0,'blackId','d'));h.change(field(1,'blackId','b'));h.input('pairing-edit-reason','TD corrected boards');h.click('preview');await settle();
  let body=h.calls[0].options.body;assert.equal(body.round,1);assert.equal(body.boards[0].blackId,'d');assert.equal(body.boards[0].result,'UNPLAYED');assert.equal(body.boards[0].played,false);assert.equal(body.boards[0].confirmedResult,false);assert.equal(body.boards[1].result,'UNPLAYED');
  html=h.ui.render();assert.match(html,/cancel the round 1 request for 0.5 points/);assert.match(html,/Verify &lt;history&gt;/);assert.match(html,/data-pairing-edit-action="apply" disabled/);
  h.click('apply');await settle();assert.equal(h.calls.length,1);
  h.change({id:'pairing-edit-reviewed',checked:true,dataset:{}});h.click('apply');await settle();assert.equal(h.calls.length,2);assert.equal(h.calls[1].options.body.confirmOutcomeReview,true);assert.equal(h.calls[1].options.body.previewId,'manual-1');assert.equal(h.accepts(),1);

  h=harness();h.change(field(0,'blackId','d'));h.change(field(0,'result','W'));h.input('pairing-edit-reason','Verified corrected result');h.click('preview');await settle();body=h.calls[0].options.body;assert.equal(body.boards[0].result,'W');assert.equal(body.boards[0].confirmedResult,true);assert.equal(body.boards[0].played,true);

  h=harness();h.change(field(0,'whiteId','b'));h.change(field(0,'blackId','a'));h.input('pairing-edit-reason','Only the colors were transposed');h.click('preview');await settle();body=h.calls[0].options.body;assert.equal(body.boards[0].result,'L');assert.equal(body.boards[0].confirmedResult,false);assert.equal(body.boards[0].played,true);

  h=harness();h.input('pairing-edit-reason','Initial reason');h.click('preview');await settle();h.change({id:'pairing-edit-reviewed',checked:true,dataset:{}});h.input('pairing-edit-reason','Reason edited after preview');assert.equal(h.previewNode.hidden,true);h.click('apply');await settle();assert.equal(h.calls.length,1);

  h=harness();h.global.tournament.name='Changed source';assert.match(h.ui.render(),/workspace changed/i);h.click('preview');await settle();assert.equal(h.calls.length,0);h.click('load');h.input('pairing-edit-reason','Reviewed new state');h.click('preview');await settle();assert.equal(h.calls.length,1);

  h=harness({offline:true});assert.match(h.ui.render(),/Reconnect before editing/);h.click('preview');h.change(field(0,'blackId','d'));await settle();assert.equal(h.calls.length,0);
  h=harness({managed:true});assert.equal(h.ui.render(),'');

  h=harness();h.input('pairing-edit-round','2');h.click('load');h.click('add-board');h.change(field(0,'whiteId','a'));h.change(field(0,'blackId','b'));h.change({id:'pairing-edit-complete',checked:true,dataset:{}});h.input('pairing-edit-reason','Next round assignments');h.click('preview');await settle();body=h.calls[0].options.body;assert.equal(body.round,2);assert.equal(body.advanceCompletedRound,true);assert.equal(body.boards[0].result,'UNPLAYED');
  h=harness();assert.equal(h.ui.openRound(2),true);assert.match(h.ui.render(),/class="panel-body" open/);assert.match(h.ui.render(),/id="pairing-edit-round"[^>]*value="2"/);
  h.click('add-board');assert.equal(h.ui.openRound(1),false,'opening another round cannot discard an assignment draft');
  h=harness({managed:true});assert.equal(h.ui.openRound(1),false);
  console.log('Pairing correction UI checks passed: escaping, native labeled controls, open panel, reciprocal-edit draft safety, explicit outcome verification, color-only correction, preview acknowledgement, stale/dirty/offline/managed guards, explicit round selection and direct round opening.');
})().catch(error=>{console.error(error);process.exitCode=1;});
