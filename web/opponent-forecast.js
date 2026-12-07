'use strict';

// Conditional opponent routes are witnessed scenarios, never promised pairings.
(() => {
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const profiles={'us-chess':'US Chess Swiss','fide-dutch':'FIDE Dutch Swiss'};
  const ruleLabels={firstRoundColor:'Initial top-seed color',usColorMethod:'Color allocation method',usTranspositionStyle:'Transposition method',usEqualizationPriority:'Equalize colors before ratings'};
  const ruleValue=value=>value===true?'Enabled':value===false?'Disabled':({W:'White',B:'Black','look-ahead':'Look ahead','top-down':'Top down',shift:'Shift intervening players',swap:'Direct swap'}[value]||String(value));
  const participationLabels={withdrawn:'withdraws after the preceding round and is out of the forecast round',zero:'has a zero-point absence and returns for the forecast round',half:'receives a half-point bye and returns for the forecast round',full:'receives a full-point bye and returns for the forecast round'};
  function identity(t,id,fallback){return {id,name:fallback||(t.players||[]).find(p=>String(p.id)===String(id))?.name||String(id)};}
  function person(t,id,fallback){const p=identity(t,id,fallback);return window.SavvyPlayerFacts?.html(p,t)||esc(p.name);}
  function name(t,id,fallback){const p=identity(t,id,fallback);return window.SavvyPlayerFacts?.plain(p,t)||p.name;}
  function scenarioPlayer(facts,t,role){
    if(!facts)return '<p class="field-help">Scenario points unavailable in this saved analysis. Recalculate the forecast.</p>';
    const due=facts.dueColor||(facts.dueReason==='none'?'—':'?');
    const score=window.SavvyPlayerFacts?.points(facts.points)??(facts.points==null?'?':String(facts.points));
    return `<div class="scenario-player"><p class="tiny-label">${esc(role)}</p><strong>${person(t,facts.playerId,facts.name)}</strong><p class="scenario-score">Scenario points: <strong>${esc(score)}${facts.pointsComplete===false?'*':''}</strong> · scenario due ${esc(due)}</p><p class="field-help">Before round ${esc(Number(facts.throughRound)+1)} in this tested completion</p></div>`;
  }
  function scenarioMatchup(example,t){
    const assignments=(example.assignments||[]).filter(a=>Number(a.support)>0);
    if(!example.focusFacts||!assignments.length)return '<p class="field-help">Scenario points and assigned colors are unavailable in this saved analysis. Recalculate the forecast.</p>';
    const allocations=assignments.map(a=>{
      if(a.kind!=='game')return `<div class="scenario-matchup">${scenarioPlayer(example.focusFacts,t,`${a.kind==='requestedBye'?'Requested bye':a.kind==='pairingBye'?'Pairing bye':'Unplayed award'} · no played color`)}</div>`;
      const white=a.color==='W'?example.focusFacts:example.opponentFacts;
      const black=a.color==='B'?example.focusFacts:example.opponentFacts;
      if(!['W','B'].includes(a.color))return '<p class="field-help">Assigned colors are unknown for this saved route. Recalculate the forecast.</p>';
      return `<div class="scenario-matchup" aria-label="Scenario pairing">${scenarioPlayer(white,t,'White in this scenario')}${scenarioPlayer(black,t,'Black in this scenario')}</div>`;
    });
    return `${allocations[0]}${allocations.length>1?`<details class="scenario-alternatives"><summary>${allocations.length-1} other tested color allocation${allocations.length===2?'':'s'} for this route</summary>${allocations.slice(1).join('')}</details>`:''}`;
  }
  function outcomeText(row,t){
    const white=name(t,row.whiteId,row.whiteName),black=name(t,row.blackId,row.blackName);
    return row.result==='W'?`${white} beats ${black}`:row.result==='L'?`${black} beats ${white}`:row.result==='D'?`${white} draws with ${black}`:`${white} vs ${black}: ${row.result}`;
  }
  function participationText(key,value,t){
    const parts=key.split(':'),id=parts.slice(2).join(':');
    return `${name(t,id)}: round ${parts[1]} participation assumed — ${participationLabels[value]||value}.`;
  }
  function route(example,t,assessment,index){
    const results=example.results||[];
    const participation=Object.entries(example.eventChoices||{}).filter(([key])=>key.startsWith('participation:'));
    const profile=profiles[example.profile]||example.profile||'Selected pairing procedure';
    const axes=(assessment.factors?.axes||[]).filter(axis=>axis.scope==='rule'&&axis.profile===example.profile);
    const rules=axes.filter(axis=>Object.hasOwn(example.rules||{},axis.key)).map(axis=>`${ruleLabels[axis.key]||axis.key.replace(/([a-z])([A-Z])/g,'$1 $2')}: ${ruleValue(example.rules[axis.key])}`);
    const acceleration=example.eventChoices?.acceleration;
    return `<section class="opponent-route" aria-label="Tested route ${index+1}"><p class="tiny-label">${index?'ANOTHER TESTED ROUTE':'EXAMPLE ROUTE TO THIS OPPONENT'}</p>${scenarioMatchup(example,t)}${results.length?`<ul>${results.map(row=>`<li>${esc(outcomeText(row,t))}</li>`).join('')}</ul>`:'<p>No further game outcomes were assumed in this tested case.</p>'}${participation.map(([key,value])=>`<p class="notice opponent-participation">${esc(participationText(key,value,t))}</p>`).join('')}<p class="field-help">${esc(profile)}${acceleration?` · ${esc(acceleration==='none'?'No acceleration':acceleration)}`:''}${example.colors?.length?` · Your tested colors: ${example.colors.map(color=>color==='W'?'White':color==='B'?'Black':color).map(esc).join(' / ')}`:''}</p>${rules.length?`<details><summary>Rule assumptions for this route</summary><ul>${rules.map(rule=>`<li>${esc(rule)}</li>`).join('')}</ul></details>`:''}${example.alternativesComplete===false?'<p class="field-help">Additional equal-priority pairings were not ruled out in this case.</p>':''}</section>`;
  }
  function render({player,assessment,tournament}){
    const ranked=player.opponents||[];
    if(!ranked.length)return '';
    let previous,rank=0;
    const cards=ranked.map((opponent,index)=>{
      const support=opponent.supportWeight??opponent.stabilityPercent;
      if(index===0||support!==previous)rank=index+1;
      previous=support;
      const conditions=Array.isArray(opponent.conditions)?opponent.conditions:opponent.conditions?.examples||[];
      return `<li class="opponent-card"><div class="opponent-card-header"><span class="opponent-rank" aria-label="Rank ${rank}">${rank}</span><div><h3>${opponent.opponentId!=null?person(tournament,opponent.opponentId,opponent.name):esc(opponent.name||'Bye')}</h3><p>${opponent.stabilityPercent!=null?`${esc(opponent.stabilityPercent)}% support in assessed scenarios`:'Observed in assessed scenarios'}${opponent.observedCases!=null?` · ${esc(opponent.observedCases)} tested case${opponent.observedCases===1?'':'s'}`:''}</p></div></div>${conditions.length?`${route(conditions[0],tournament,assessment,0)}${conditions.length>1?`<details class="opponent-more-routes"><summary>${conditions.length-1} more tested route${conditions.length===2?'':'s'}</summary>${conditions.slice(1).map((example,i)=>route(example,tournament,assessment,i+1)).join('')}</details>`:''}`:'<p class="field-help">The saved analysis has no result conditions for this opponent. Recalculate to assess routes from the current unfinished games.</p>'}</li>`;
    });
    const next=Number(tournament.completedRounds||0)+1;
    const fixed=window.SavvyLiveRounds?.model?.(tournament,next).games.filter(game=>!game.pending)||[];
    const fixedText=fixed.length?`<details class="opponent-fixed-results"><summary>${fixed.length} saved game outcome${fixed.length===1?' is':'s are'} fixed in every scenario</summary><ul>${fixed.map(game=>`<li>${person(tournament,game.white.id,game.white.name)} vs ${game.black?person(tournament,game.black.id,game.black.name):'Unknown opponent'}: ${esc(game.label)}</li>`).join('')}</ul></details>`:'';
    const unavailable=player.unavailableSupportPercent>0?`<p class="notice">${esc(player.unavailableSupportPercent)}% of assessed scenario support has this player out of the forecast round. Availability remains conditional; those cases are separate from a pairing bye.</p>`:'';
    return `<div class="opponent-ranking"><p><strong>Ranked opponent possibilities</strong> for ${person(tournament,player.playerId,player.name)}. Each route shows a tested completion of the unfinished games.</p><p class="field-help">Name badges show current recorded points and due-color preferences. Each scenario separately shows both players' points before the forecast round and their assigned White/Black sides. Routes are examples under the stated assumptions. Other completions may lead to the same opponent, and a tested route can allow several pairings. Support is conditional on assessed scenarios, rather than a probability of the director's pairing.</p>${unavailable}${fixedText}<ol class="opponent-cards">${cards.slice(0,5).join('')}</ol>${cards.length>5?`<details><summary>Show ${cards.length-5} more possible opponent${cards.length===6?'':'s'}</summary><ol class="opponent-cards" start="6">${cards.slice(5).join('')}</ol></details>`:''}</div>`;
  }
  window.SavvyOpponentForecast={render,outcomeText,participationText};
})();
