'use strict';
// Real display modules must keep saved facts separate from tested scenario facts.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const copy=value=>JSON.parse(JSON.stringify(value));
const context={window:{}};
vm.createContext(context);
for(const filename of ['player-facts.js','opponent-forecast.js']){
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../web',filename),'utf8'),context);
}
const ui=context.window.SavvyOpponentForecast;
const facts=context.window.SavvyPlayerFacts;
const tracker='Tracker <img src=x onerror="boom">';
const opponent='Ben & "B"';
const tournament={name:'Independent partial round',section:'Open',rounds:4,completedRounds:1,latestRound:2,
  players:[
    {id:'a',name:tracker,rating:2000,results:[
      {round:1,opponentId:'b',color:'W',result:'D',played:true},
      {round:2,opponentId:'c',color:'B',result:'W',played:true}
    ]},
    {id:'b',name:opponent,rating:1900,results:[
      {round:1,opponentId:'a',color:'B',result:'D',played:true},
      {round:2,opponentId:'d',color:'W',result:'UNPLAYED',played:false}
    ]},
    {id:'c',name:'Cara',rating:1800,results:[
      {round:1,opponentId:'d',color:'W',result:'D',played:true},
      {round:2,opponentId:'a',color:'W',result:'L',played:true}
    ]},
    {id:'d',name:'Dev',rating:1700,results:[
      {round:1,opponentId:'c',color:'B',result:'D',played:true},
      {round:2,opponentId:'b',color:'B',result:'UNPLAYED',played:false}
    ]}
  ]};
const before=copy(tournament);
const baseExample={profile:'us-chess',rules:{firstRoundColor:'W'},eventChoices:{},
  results:[{round:2,whiteId:'b',blackId:'d',result:'W'}],
  focusFacts:{playerId:'a',name:tracker,throughRound:2,points:1.5,pointsComplete:true,dueColor:'W',dueReason:'alternation'},
  opponentFacts:{playerId:'b',name:opponent,throughRound:2,points:1.5,pointsComplete:true,dueColor:'B',dueReason:'alternation'},
  assignments:[{color:'B',opponentColor:'W',kind:'game',support:1}],
  colors:['B'],alternativesComplete:true};
function render(example=copy(baseExample),overrides={}){
  const player={playerId:'a',name:tracker,opponents:[{
    opponentId:'b',name:opponent,supportWeight:1,stabilityPercent:100,
    observedCases:1,conditions:[example],...overrides
  }]};
  return ui.render({player,assessment:{targetRound:3,factors:{}},tournament});
}
function matchupParts(html){
  return html.split('<div class="scenario-matchup" aria-label="Scenario pairing">').slice(1);
}
function side(part,color){
  const start=part.indexOf('>'+color+' in this scenario</p>');
  assert.ok(start>=0,'A tested assignment must explicitly label '+color);
  const content=part.slice(start);
  return {
    name:content.match(/class="player-reference-name">([^<]*)</)[1],
    points:content.match(/class="scenario-score">Scenario points: <strong>([^<]*)</)[1],
    due:content.match(/scenario due ([WB?—])/)[1]
  };
}

let html=render();
assert.equal(facts.facts('a',tournament).points,1.5,'Saved win in the unfinished round counts as current recorded points');
assert.equal(facts.facts('b',tournament).points,.5,'A pending game does not receive a hypothetical win in current badges');
assert.match(html,/class="player-points">1½ pts</);
assert.match(html,/class="player-points">½ pts\*</,'Opponent current score remains partial');
let allocation=matchupParts(html)[0];
assert.deepEqual(side(allocation,'White'),{name:'Ben &amp; &quot;B&quot;',points:'1½',due:'B'});
assert.deepEqual(side(allocation,'Black'),{name:'Tracker &lt;img src=x onerror=&quot;boom&quot;&gt;',points:'1½',due:'W'});
assert.match(allocation,/Before round 3 in this tested completion/);
assert.equal(facts.facts('b',tournament).dueColor,'W','Current due color must not be replaced by the scenario due color');
assert.doesNotMatch(html,/<img\b/);
assert.doesNotMatch(html,/<script\b/);
assert.match(html,/Ben &amp; &quot;B&quot;/);

const alternatives=copy(baseExample);
alternatives.assignments=[
  {color:'B',opponentColor:'W',kind:'game',support:.5},
  {color:'W',opponentColor:'B',kind:'game',support:.5}
];
alternatives.colors=['B','W'];
html=render(alternatives);
const allocations=matchupParts(html);
assert.equal(allocations.length,2,'Both supported color allocations must be visible');
assert.match(html,/1 other tested color allocation for this route/);
assert.equal(side(allocations[0],'White').name,'Ben &amp; &quot;B&quot;');
assert.equal(side(allocations[0],'Black').due,'W');
assert.equal(side(allocations[1],'White').name,'Tracker &lt;img src=x onerror=&quot;boom&quot;&gt;');
assert.equal(side(allocations[1],'Black').name,'Ben &amp; &quot;B&quot;');

const legacy=copy(baseExample);
delete legacy.focusFacts;
delete legacy.opponentFacts;
delete legacy.assignments;
html=render(legacy);
assert.match(html,/Scenario points and assigned colors are unavailable/);
assert.match(html,/Recalculate the forecast/);
assert.doesNotMatch(html,/class="scenario-score"/,'A legacy route must not fabricate zero scenario points');
const missingOpponent=copy(baseExample);
delete missingOpponent.opponentFacts;
html=render(missingOpponent);
assert.match(html,/Scenario points unavailable in this saved analysis/);
assert.doesNotMatch(html,/Scenario points: <strong>0/);
const unknownPoints=copy(baseExample);
unknownPoints.opponentFacts.points=null;
unknownPoints.opponentFacts.pointsComplete=false;
html=render(unknownPoints);
assert.equal(side(matchupParts(html)[0],'White').points,'?*','Unknown scenario points remain unknown');

for(const [kind,label,wrong] of [
  ['requestedBye','Requested bye','Pairing bye'],
  ['pairingBye','Pairing bye','Requested bye']
]){
  const bye=copy(baseExample);
  bye.assignments=[{kind,color:null,opponentColor:null,support:1}];
  bye.opponentFacts=null;
  bye.results=[];
  html=render(bye,{opponentId:null,name:'Bye'});
  assert.ok(html.includes(label+' · no played color'),kind+' must retain its actual bye type');
  assert.ok(!html.includes(wrong+' · no played color'));
  assert.doesNotMatch(html,/White in this scenario|Black in this scenario/,'A bye has no assigned played color');
}

assert.deepEqual(tournament,before,'Rendering scenarios must never mutate saved names, outcomes or point totals');
console.log('Scenario player facts: real modules preserve partial scores, both projected sides/colors, unknown legacy facts, bye types, escaping and source immutability.');

