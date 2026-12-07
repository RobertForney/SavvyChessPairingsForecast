'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ctx={window:{},FormData:class{constructor(form){this.values=form.values;}get(key){return this.values[key]??null;}has(key){return Object.hasOwn(this.values,key)&&this.values[key]!==false;}getAll(key){return Array.isArray(this.values[key])?this.values[key]:this.has(key)?[this.values[key]]:[];}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/rule-controls.js'),'utf8'),ctx);
const ui=ctx.window.SavvyRuleControls;
const catalog={version:1,profiles:{'us-chess':{label:'US Chess',priorities:[{rank:1,label:'No rematches',hard:true}]},'fide-dutch':{label:'FIDE Dutch',priorities:[{rank:1,label:'Dutch prescribed criteria',hard:true}]}},controls:[
 {key:'firstRoundColor',label:'Initial color',type:'select',profiles:['us-chess','fide-dutch'],options:[{value:'W',label:'White'},{value:'B',label:'Black'}],default:'W',kind:'procedure',scenarioEligible:true,typicalAlternatives:['W','B']},
 {key:'pairingOrder',label:'Player order',type:'select',profiles:['us-chess'],options:[{value:'rating',label:'Rating'},{value:'pairing-number',label:'TPN'}],default:'rating',defaults:{'fide-dutch':'pairing-number'},kind:'procedure',scenarioEligible:true},
 {key:'colorPolicy',label:'Color procedure',type:'select',profiles:['us-chess'],options:[{value:'us-chess',label:'US priorities'},{value:'strict',label:'Custom limits'}],default:'us-chess',kind:'procedure',scenarioEligible:true},
 {key:'maxColorImbalance',label:'Imbalance',type:'number',min:1,max:6,profiles:['us-chess'],default:2,kind:'custom',enabledWhen:{colorPolicy:'strict'},scenarioEligible:true},
 {key:'teamPolicy',label:'Teams',type:'select',profiles:['us-chess','fide-dutch'],options:[{value:'off',label:'Off'},{value:'prefer',label:'Prefer',profiles:['us-chess']},{value:'forbid',label:'Forbid'}],default:'off',kind:'discretion',scenarioEligible:true},
 {key:'searchMillis',label:'Search time',type:'number',min:50,max:5000,profiles:['us-chess','fide-dutch'],default:1200,kind:'execution'}]};
const base={profile:'us-chess',firstRoundColor:'W',pairingOrder:'rating',colorPolicy:'us-chess',maxColorImbalance:2,teamPolicy:'off',searchMillis:1200};
function form(values,nodes={}){return {values,querySelector(selector){if(selector==='[data-rule-profile]')return nodes.profile?{}:null;if(selector.startsWith('[name=')){const key=selector.match(/name="([^"]+)"/)[1];return own(nodes,key)?nodes[key]:null;}if(selector==='[name="sensitivity.includeMissingResults"]')return {};return null;}};}
const own=(v,k)=>Object.prototype.hasOwnProperty.call(v,k);
const omitted=ui.read(form({firstRoundColor:''}),{catalog,rules:base,omitKeys:['firstRoundColor']});
assert.equal(omitted.rules.firstRoundColor,'W','unknown event metadata must not be parsed as an omitted forecast control');
let html=ui.render({catalog,rules:base,forecastSettings:{ruleKnowledge:{firstRoundColor:'known'}}});
assert.match(html,/Known · confirmed for this event/);assert.match(html,/Confirmed event setting/);assert.match(html,/data-rule-control/);assert.match(html,/Priorities apply in order/);assert.match(html,/name="maxColorImbalance"[^>]*disabled/);
html=ui.render({catalog,rules:{...base,profile:'fide-dutch'},showKnowledge:false,includeProfile:false,omitKeys:['firstRoundColor'],lockedKeys:['teamPolicy']});
assert.doesNotMatch(html,/name="profile"/);assert.doesNotMatch(html,/name="firstRoundColor"/);assert.doesNotMatch(html,/ruleKnowledge\./);assert.match(html,/name="teamPolicy"[^>]*disabled/);assert.match(html,/value="prefer" disabled/);assert.match(html,/Settings fixed or unsupported/);
let read=ui.read(form({firstRoundColor:'B',teamPolicy:'forbid','ruleKnowledge.firstRoundColor':'known','ruleAlternatives.firstRoundColor':['"W"','"B"']}),{catalog,rules:base,forecastSettings:{maxScenarios:12}});
assert.equal(read.rules.firstRoundColor,'B');assert.equal(read.forecastSettings.ruleKnowledge.firstRoundColor,'known');assert.deepEqual(Array.from(read.forecastSettings.ruleAlternatives.firstRoundColor),['W','B']);assert.equal(read.forecastSettings.maxScenarios,12);
read=ui.read(form({profile:'fide-dutch',pairingOrder:'rating',firstRoundColor:'B'},{profile:true}),{catalog,rules:base,forecastSettings:{ruleKnowledge:{firstRoundColor:'known'}}});
assert.equal(read.rules.profile,'fide-dutch');assert.equal(read.rules.pairingOrder,'pairing-number');assert.equal(read.rules.firstRoundColor,'B');
read=ui.read(form({'ruleAlternatives.maxColorImbalance':''}),{catalog,rules:{...base,colorPolicy:'strict'},forecastSettings:{ruleAlternatives:{firstRoundColor:[]}}});
assert.deepEqual(Object.keys(read.forecastSettings.ruleAlternatives),[], 'blank alternatives use default scenarios rather than submitting invalid empty arrays');
assert.throws(()=>ui.read(form({teamPolicy:'prefer'}),{catalog,rules:{...base,profile:'fide-dutch'}}),/unsupported/);
assert.throws(()=>ui.read(form({colorPolicy:'strict',maxColorImbalance:'9'}),{catalog,rules:{...base,colorPolicy:'strict'}}),/numeric range/);
assert.match(ui.renderConfidence({stale:true,assessment:{status:'quantified'}}),/Earlier percentages are hidden/);
assert.match(ui.renderConfidence({offline:true}),/Reconnect/);
const assessment={status:'partial',headline:'Incomplete <coverage>',scenarios:{total:4,evaluated:3,usable:2,blocked:1,unassessed:1,coveragePercent:75,successfulCoveragePercent:50,totalWeight:1,usableWeight:.5},dataCompleteness:{expectedRecords:8,resolvedRecords:7,completeRecords:6,percent:75},players:[{playerId:'one',name:'Ada <One>',reference:{opponentId:'two',color:'W'},confidencePercent:25,selectedOpponentSupportPercent:50,selectedAssignmentSupportPercent:25,opponents:[{opponentId:'two',name:'Ben',stabilityPercent:50,lowerPercent:25,upperPercent:75,supportWeight:.25,assessedWeight:.5}]}],unassessedReasons:['Budget <exhausted>'],alternativeCoverage:'limited'};
html=ui.renderConfidence({assessment,focusPlayerId:'one'});
assert.match(html,/75%/);assert.match(html,/6 \/ 8 records/);assert.doesNotMatch(html,/7 \/ 8 records/);assert.match(html,/3 \/ 4 scenarios evaluated/);assert.match(html,/0.25 \/ 0.5 assessed weight/);assert.match(html,/25%–75%/);assert.match(html,/Minimum support for the primary forecast opponent/);assert.match(html,/not calibrated real-world probabilities/);assert.match(html,/Budget &lt;exhausted&gt;/);assert.match(html,/Ada &lt;One&gt;/);assert.doesNotMatch(html,/<exhausted>/);
assessment.factors={missingResults:{outcomeCombinations:'1'+'0'.repeat(350)}};assert.match(ui.renderConfidence({assessment}),/10\^350/);
const knownPending={completedRounds:1,players:[{results:[{round:2,result:'UNPLAYED'}]}]};
let grouped=ui.summarizeIssues(knownPending,['A: results exist after completed round 1; finish reviewing the round cutoff.','B: results exist after completed round 1; finish reviewing the round cutoff.','Missing played colors']);
assert.equal(grouped.length,2);assert.ok(grouped.includes('Missing played colors'));assert.ok(grouped.some(value=>value.includes('Keep unfinished games unknown')));
knownPending.players[0].results.push({round:4,result:'W'});
assert.equal(ui.summarizeIssues(knownPending,['A: results exist after completed round 1; finish reviewing the round cutoff.']).length,1);
assert.match(ui.summarizeIssues(knownPending,['A: results exist after completed round 1; finish reviewing the round cutoff.'])[0],/finish reviewing/);
console.log('Shared rule controls: profile support, defaults, knowledge, alternatives, locks, weighted confidence and pending-round guards passed.');

