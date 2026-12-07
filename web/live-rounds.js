'use strict';

// Published games and results stay separate from predictions of a future round.
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const labels = {UNPLAYED:'Result pending',W:'1–0 · White wins',D:'½–½ · Draw',L:'0–1 · Black wins',ADJOURNED:'Adjourned · ½ for pairing',FORFEIT_WIN:'White wins by forfeit',FORFEIT_LOSS:'Black wins by forfeit',DOUBLE_FORFEIT:'Both forfeit'};
  const inverse = {W:'L',L:'W',D:'D',ADJOURNED:'ADJOURNED',FORFEIT_WIN:'FORFEIT_LOSS',FORFEIT_LOSS:'FORFEIT_WIN',UNPLAYED:'UNPLAYED'};
  const points = value => Number(value) === .5 ? '½' : String(value ?? 0);
  const local = {round:null,followLatest:true,editing:false,changes:{},baseHash:null,preview:null,reason:'',reviewed:false,busy:false,error:'',message:'',focus:false,focusControl:null};
  let hooks;
  const app = () => hooks?.getAppState() || {};
  const event = () => app().tournament || {};
  const person=(player)=>window.SavvyPlayerFacts?.html(player,event())||esc(player?.name||player?.playerId||player?.id||player);
  const personText=player=>window.SavvyPlayerFacts?.plain(player,event())||(player?.name||String(player));
  const narrative=value=>window.SavvyPlayerFacts?.message(value,event())||esc(value);
  const dirty = () => Object.keys(local.changes).length > 0;
  const redraw = () => hooks?.renderApp();
  const locked = () => Boolean(local.busy || app().offline || app().stale || app().busy);
  const roundNumbers = t => [...new Set((t.players || []).flatMap(p => (p.results || []).map(r => Number(r.round))))].sort((a,b) => a-b);

  function roundSummary(t=event(),provided=t===event()?app().roundSummary:null) {
    const completedRounds=Number(t.completedRounds||0),latestPublishedRound=Math.max(completedRounds,...roundNumbers(t));
    const total=Number(t.rounds||50),sectionComplete=completedRounds>=total,finalRoundPublished=latestPublishedRound>=total;
    const targetRound=sectionComplete||finalRoundPublished?null:Math.max(completedRounds+1,latestPublishedRound+1);
    if(provided&&Number(provided.completedRounds)===completedRounds&&Number(provided.latestPublishedRound)===latestPublishedRound&&provided.targetRound===targetRound)
      return {...provided,completedRounds,latestPublishedRound,targetRound,finalRoundPublished,sectionComplete};
    return {completedRounds,latestPublishedRound,targetRound,finalRoundPublished,sectionComplete};
  }

  function model(t, round) {
    const byId = new Map((t.players || []).map(p => [String(p.id),p]));
    const records = new Map((t.players || []).map(p => [String(p.id),(p.results || []).filter(r => Number(r.round)===Number(round))]));
    const games=[],byes=[],seen=new Set();
    for (const p of t.players || []) {
      const rows=records.get(String(p.id));
      if(rows.length!==1)continue;
      const r=rows[0];
      if(!r.opponentId){
        const descriptions={BYE:'Allocated bye',HBYE:'Requested half-point bye',ZERO:'Zero-point bye / absence',FORFEIT_WIN:'Unplayed point award',UNPLAYED:'Assignment unknown'};
        byes.push({player:p,label:descriptions[r.result]||'Unplayed award',points:r.points??({BYE:1,HBYE:.5,ZERO:0,FORFEIT_WIN:1}[r.result]),pending:r.result==='UNPLAYED'});
        continue;
      }
      const edge=JSON.stringify([String(p.id),String(r.opponentId)].sort());
      if(seen.has(edge))continue;
      seen.add(edge);
      const other=byId.get(String(r.opponentId)),reverseRows=records.get(String(r.opponentId))||[];
      const reverse=reverseRows.length===1?reverseRows[0]:null;
      const reciprocal=Boolean(other&&reverse&&String(reverse.opponentId)===String(p.id));
      const color=r.color||r.assignedColor,otherColor=reverse?.color||reverse?.assignedColor;
      const colorsKnown=reciprocal&&['W','B'].includes(color)&&['W','B'].includes(otherColor)&&color!==otherColor;
      const white=colorsKnown&&color==='B'?other:p,black=colorsKnown&&color==='B'?p:other;
      const whiteRecord=colorsKnown&&color==='B'?reverse:r,blackRecord=colorsKnown&&color==='B'?r:reverse;
      const double=whiteRecord.result==='FORFEIT_LOSS'&&blackRecord?.result==='FORFEIT_LOSS';
      const consistent=reciprocal&&(double||inverse[whiteRecord.result]===blackRecord.result);
      const code=double?'DOUBLE_FORFEIT':whiteRecord.result;
      games.push({key:edge,white,black,whiteId:String(white.id),blackId:String(black?.id||''),code,
        editable:colorsKnown&&consistent,colorsKnown,consistent,pending:code==='UNPLAYED',
        label:colorsKnown?(labels[code]||code):code==='UNPLAYED'?'Result pending':`${white.name}: ${code} · colors unknown`});
    }
    return {games,byes,pending:games.filter(g=>g.pending).length+byes.filter(b=>b.pending).length};
  }

  function playerCell(player) {
    return player?`<strong>${person(player)}</strong><span class="live-player-rating">${esc((player.pairingRating??player.rating)||'Unrated')}</span>`:'<span class="muted">Opponent unknown</span>';
  }

  function resetEditing() {
    local.editing=false;local.changes={};local.preview=null;local.reason='';local.reviewed=false;local.baseHash=null;
  }

  function renderPublished({disabled=false}={}) {
    const t=event(),rounds=roundNumbers(t);
    if(t.managed?.enabled)return '<section class="panel"><div class="panel-body"><h2>Managed tournament results</h2><p>Use Run tournament to enter results for this event.</p><a class="primary" href="#director">Run tournament</a></div></section>';
    if(!rounds.length)return `<section id="follow-published-round" class="panel live-round-panel" aria-labelledby="published-round-title"><div class="panel-header"><div><h2 id="published-round-title" tabindex="-1">Published pairings &amp; results</h2><p>${(t.players||[]).length} players in the roster</p></div><span class="pill neutral">No pairings imported</span></div><div class="panel-body"><p>Import the published pairings to see who plays whom and enter game results here.</p><div class="action-row"><button class="primary" data-follow-action="open-source">Import pairings from URL</button><button class="secondary" data-live-action="advanced">Enter pairings manually</button></div></div></section>`;
    if(!dirty()&&(local.followLatest||!rounds.includes(local.round)))local.round=rounds.at(-1);
    const round=local.round??rounds.at(-1),view=model(t,round);
    const stale=local.editing&&local.baseHash!==app().workspaceHash;
    const blocked=disabled||locked()||stale;
    const title=`Published round ${round} pairings & results`;
    const rows=view.games.map(game=>{
      const value=local.changes[game.key]?.result??game.code;
      const outcome=local.editing&&game.editable?`<select id="live-result-${esc(game.whiteId)}" aria-label="Result: ${esc(personText(game.white))} vs ${esc(personText(game.black))}" data-live-result="${esc(game.key)}"${blocked?' disabled':''}>${Object.entries(labels).map(([code,label])=>`<option value="${code}"${value===code?' selected':''}>${label}</option>`).join('')}</select>`:`<span class="live-result ${game.pending?'is-pending':''}">${narrative(game.label)}</span>`;
      return `<tr><td data-label="${game.colorsKnown?'White':'First player'}">${playerCell(game.white)}</td><td data-label="${game.colorsKnown?'Black':'Opponent'}">${playerCell(game.black)}${!game.colorsKnown?'<span class="live-row-note">Colors unknown · review assignments before editing</span>':''}${!game.consistent?'<span class="live-row-note">History needs review</span>':''}</td><td data-label="Result">${outcome}</td></tr>`;
    }).join('');
    const preview=local.preview?.summary;
    return `<section id="follow-published-round" class="panel live-round-panel" aria-labelledby="published-round-title">
      <div class="panel-header"><div><p class="tiny-label">${esc(t.name)}${t.section?` · ${esc(t.section)}`:''}</p><h2 id="published-round-title" tabindex="-1">${esc(title)}</h2><p>${view.games.length} games · ${view.pending} awaiting results${view.byes.length?` · ${view.byes.length} byes / awards`:''}</p></div><div class="live-round-actions">${!local.editing?`<button class="primary" data-live-action="edit"${blocked||!view.games.some(g=>g.editable)||!app().workspaceHash?' disabled':''}>Enter results</button>`:''}<button class="secondary" data-follow-action="open-source"${blocked?' disabled':''}>Update from URL</button></div></div>
      ${round<rounds.at(-1)?`<div class="notice live-latest-round" role="status"><strong>Round ${rounds.at(-1)} pairings are available.</strong> You are viewing round ${round}. <button class="secondary" data-live-action="latest" data-offline-allowed${local.busy?' disabled':''}>Show latest round</button></div>`:''}
      <div class="live-round-tabs" role="tablist" aria-label="Published rounds">${rounds.map(n=>`<button id="live-round-tab-${n}" role="tab" aria-selected="${n===round}" aria-controls="live-round-content" tabindex="${n===round?0:-1}" data-live-action="round" data-round="${n}" data-offline-allowed${local.busy?' disabled':''}>Round ${n}<span>${n<=Number(t.completedRounds||0)?'Complete':model(t,n).pending?'Results in progress':'Results recorded'}</span></button>`).join('')}</div>
      <div id="live-round-content" role="tabpanel" aria-labelledby="live-round-tab-${round}" tabindex="0">
      <div class="panel-body live-round-intro">${local.message?`<p class="notice success" role="status">${narrative(local.message)}</p>`:''}${local.error?`<p class="notice danger" role="alert">${narrative(local.error)}</p>`:''}${stale?'<p class="notice danger">The tournament changed while you were entering results. Your entries are kept here; discard them and reload the round before saving.</p>':''}${app().offline?'<p class="notice">Saved view: reconnect before entering results or checking the live source.</p>':''}${local.editing?'<p><strong>Enter confirmed results below.</strong> Leave unfinished games as Result pending. The players and pairings stay fixed.</p>':'<p>These games came from the imported tournament history. Use Enter results when a game finishes.</p>'}</div>
      ${rows?`<div class="table-scroll live-games-scroll"><table class="live-games-table"><thead><tr><th scope="col">White / first player</th><th scope="col">Black / opponent</th><th scope="col">Result</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<div class="panel-body"><p>No game assignments are recorded for this round.</p></div>'}
      ${view.byes.length?`<div class="panel-body live-byes"><h3>Byes &amp; unplayed awards</h3><ul>${view.byes.map(bye=>`<li><strong>${person(bye.player)}</strong><span>${esc(bye.label)}${bye.points!=null?` · ${points(bye.points)} points`:''}</span></li>`).join('')}</ul></div>`:''}
      ${local.editing?`<div class="panel-body live-results-form"><div class="field"><label for="live-results-reason">Result source (optional)</label><input id="live-results-reason" maxlength="500" value="${esc(local.reason)}" placeholder="For example: reported by the players"${blocked?' disabled':''}></div><div class="action-row"><button class="primary" data-live-action="review"${blocked||!dirty()?' disabled':''}>Review ${Object.keys(local.changes).length||''} result${Object.keys(local.changes).length===1?'':'s'}</button><button class="secondary" data-live-action="cancel"${local.busy?' disabled':''}>Discard entries</button></div>${preview?`<section class="notice separated-panel" aria-label="Result update review"><h3>Review your results</h3><p>${esc(preview.changedPlayers/2)} games updated. ${preview.proposedCompletedRounds>preview.previousCompletedRounds?`Round ${esc(round)} will be marked complete.`:'Unfinished games remain pending.'}</p><ul>${(preview.changes||[]).filter(change=>change.proposed?.color==='W'||change.proposed?.assignedColor==='W').map(change=>`<li>${person({id:change.playerId,name:change.name})}: ${esc(labels[change.proposed.result]||change.proposed.result)}</li>`).join('')}</ul>${(preview.warnings||[]).map(w=>`<p>${narrative(w)}</p>`).join('')}${preview.requiresOutcomeReview?`<label class="toggle-inline"><input id="live-results-reviewed" type="checkbox"${local.reviewed?' checked':''}> I reviewed the previously recorded outcomes being changed.</label>`:''}<button class="primary" data-live-action="save"${blocked||preview.requiresOutcomeReview&&!local.reviewed?' disabled':''}>Save results</button></section>`:''}</div>`:''}
      </div><div class="panel-footer"><span>${round<=Number(t.completedRounds||0)?'Round recorded complete':'Unfinished results remain unknown'}</span><button class="text-button" data-live-action="advanced"${local.busy?' disabled':''}>Correct pairings or byes</button></div></section>`;
  }

  function renderForecast({disabled=false}={}) {
    const t=event(),summary=roundSummary(t),next=Number(t.completedRounds||0)+1,target=summary.targetRound;
    const pendingRounds=roundNumbers(t).filter(round=>round>=next),hasCurrent=pendingRounds.length>0;
    if(target==null)return `<section id="follow-next-forecast" class="panel separated-panel"><div class="panel-body"><h2>${summary.sectionComplete?'Section complete':'Final round in progress'}</h2><p>${summary.sectionComplete?'All configured rounds have been completed.':`Round ${summary.latestPublishedRound} pairings are published. Enter confirmed results in the published round; there is no later round to forecast.`}</p></div></section>`;
    const forecast=app().forecast,assessment=forecast?.confidence;
    const focus=(t.players||[]).find(p=>String(p.id)===String(t.tracking?.focusPlayerId));
    const usable=forecast?.status==='ok'&&Number(forecast.round)===target&&!app().stale;
    const confidence=assessment?.targetRound===target&&!app().stale?assessment:null;
    const pending=pendingRounds.reduce((sum,round)=>sum+model(t,round).pending,0);
    const focusRow=focus?confidence?.players?.find(player=>String(player.playerId)===String(focus.id)):null;
    const ranked=Boolean(focusRow?.opponents?.length&&Number(confidence?.scenarios?.usable||0)>0&&window.SavvyOpponentForecast);
    if(target>Number(t.rounds||50))return '<section class="panel separated-panel"><div class="panel-body"><h2>Section complete</h2><p>All configured rounds have been completed.</p></div></section>';
    let body='';
    if(ranked){
      body=window.SavvyOpponentForecast.render({player:focusRow,assessment:confidence,tournament:t});
    }else if(usable){
      const boards=(forecast.pairings||[]).filter(board=>!focus||[board.white.id,board.black.id].some(id=>String(id)===String(focus.id)));
      body=`<p class="field-help">Predicted assignments under the selected rules. These have not been published by the director.</p>${boards.length?`<div class="table-scroll"><table class="live-games-table"><thead><tr><th>Predicted White</th><th>Predicted Black</th></tr></thead><tbody>${boards.map(board=>`<tr><td>${playerCell(board.white)}</td><td>${playerCell(board.black)}</td></tr>`).join('')}</tbody></table></div>`:''}`;
      const awards=[...(forecast.byes||(forecast.bye?[{player:forecast.bye,points:forecast.byePoints??app().rules?.byePoints??1}]:[])),...(forecast.requestedByes||[])];
      const shownAwards=awards.filter(bye=>!focus||String(bye.player.id)===String(focus.id));
      if(shownAwards.length)body+=`<ul class="live-forecast-byes">${shownAwards.map(bye=>`<li>${person(bye.player)} · bye (${points(bye.points)} points)</li>`).join('')}</ul>`;
      if(focus&&!boards.length&&!shownAwards.length)body+='<p>No assignment was returned for the selected player. Check entry, withdrawal and bye details.</p>';
    }else if(confidence&&Number(confidence.scenarios?.usable)===0){
      const reason=confidence.scenarioDetails?.find(s=>s.status==='unassessed')?.reason||confidence.unassessedReasons?.[0]||'Review missing opponents, colors and participation details.';
      body=`<p class="notice danger"><strong>No tested case produced a usable pairing yet.</strong> ${narrative(reason)}</p>`;
    }else if(confidence?.players?.length&&(!focus||confidence.players.some(p=>String(p.playerId)===String(focus.id)))){
      body=`<p>${pending?`${pending} games are still pending. `:''}Possible opponents below come from the assessed outcome and rule scenarios; a complete predicted round is not fixed yet.</p><div class="table-scroll"><table class="live-games-table"><thead><tr><th>Player</th><th>Possible opponents in assessed cases</th></tr></thead><tbody>${confidence.players.filter(p=>!t.tracking?.focusPlayerId||String(p.playerId)===String(t.tracking.focusPlayerId)).map(p=>`<tr><td><strong>${person({id:p.playerId,name:p.name})}</strong></td><td>${(p.opponents||[]).slice(0,3).map(other=>`<span class="live-opponent">${other.opponentId!=null?person({id:other.opponentId,name:other.name}):esc(other.name||'Bye')}${other.stabilityPercent!=null?` <small>${esc(other.stabilityPercent)}% of assessed cases</small>`:''}</span>`).join('')||'No usable assignment assessed'}</td></tr>`).join('')}</tbody></table></div>`;
    }else if(confidence&&focus)body='<p>No usable assignment was assessed for the selected player. Review their entry, withdrawal and bye details and the limitations below.</p>';
    else body=`<p>${pending?`Round ${target} depends on ${pending} unfinished games. Possible opponents are calculated automatically while those results are pending.`:'The forecast is calculated automatically from your saved history and settings.'}</p>`;
    const coverage=confidence?.scenarios;
    const coverageText=coverage?`<p class="notice separated-panel"><strong>Usable scenario coverage: ${esc(coverage.successfulCoveragePercent??0)}%</strong> · ${esc(coverage.usable??0)} of ${esc(coverage.total)} cases produced usable pairings. ${esc(coverage.evaluated)} attempted; ${esc(coverage.blocked??0)} blocked. Opponent support is conditional on usable cases; it is not a probability of the official pairing.</p>${confidence.status!=='quantified'||confidence.alternativeCoverage==='limited'?'<p class="field-help">Assessment is partial or limited. Expand Forecast confidence, coverage &amp; assumptions for missing cases and search limits.</p>':''}`:'';
    const impact=focus&&String(confidence?.focusImpact?.playerId)===String(focus.id)?confidence.focusImpact:null;
    const unresolved=pendingRounds.flatMap(round=>model(t,round).games.filter(game=>game.pending).map(game=>({...game,round})));
    const impacts=focus?(impact?.pendingGames||unresolved.map(game=>({round:game.round,whiteId:game.whiteId,blackId:game.blackId,whiteName:game.white.name,blackName:game.black?.name||'Unknown opponent',status:'untested'}))):[];
    const ownGame=game=>[game.whiteId,game.blackId].map(String).includes(String(focus?.id));
    const impactList=impacts.length?`<p>Unfinished games that may affect ${person(focus)}:</p><ul class="live-impact-list">${[...impacts].sort((a,b)=>Number(ownGame(b))-Number(ownGame(a))).map(game=>`<li><strong>${person({id:game.whiteId,name:game.whiteName})} vs ${person({id:game.blackId,name:game.blackName})}</strong>${ownGame(game)?' <span class="pill neutral">Your game</span>':''}<span>${game.status==='observed'?(game.opponentMayChange?'Changed modeled opponent options/support in matched tests.':'Changed the modeled assignment in matched tests.'):game.status==='not-observed'?(game.complete?'No change across the declared comparisons; this is not a guarantee.':'No change observed in limited matched tests; its effect remains uncertain.'):'Individual effect has not been isolated; this game may still affect your pairing.'}</span></li>`).join('')}</ul>`:'';
    const tr=t.tracking||{},notes=[];
    if(coverage?.samplingMethod==='focus-contrasts-then-spread')notes.push('This is a targeted sensitivity sample, not a representative sample. Percentages describe the assessed tests.');
    if(pending)notes.push('Unentered results change scores, score groups and floats. Hypothetical wins, draws and losses are never saved as real results.');
    if(confidence?.factors?.rules?.uncertainSettings)notes.push(`${confidence.factors.rules.uncertainSettings} pairing-rule settings are uncertain and varied in the assessment.`);
    if(tr.profile==='unknown')notes.push('The pairing procedure is assumed; a different announced procedure can change opponents.');
    if(tr.startingOrderKnown===false)notes.push('Original pairing numbers are unconfirmed; standings rank does not establish the starting order.');
    if(tr.firstRoundColor==null)notes.push('Initial color is unconfirmed, so color assignments depend on the selected hypotheses.');
    if(tr.roundsKnown===false)notes.push('Total rounds are unconfirmed, which can affect final-round exceptions and acceleration.');
    notes.push('Unreported byes, forfeits, withdrawals, rating changes and director decisions may change the pairing.');
    const relevantIssues=Number(forecast?.round)===target?forecast?.issues||[]:[];
    const warnings=[...new Set([...notes,...(confidence?.unassessedReasons||[]).slice(0,2),...relevantIssues.slice(0,2)])];
    const caveats=`<section class="live-forecast-limits separated-panel" aria-label="Forecast accuracy factors"><h3>What can change ${focus?`${person(focus)}’s`:'this'} forecast?</h3>${impactList}${impact?.note?`<p class="field-help">${esc(impact.note)}</p>`:''}<ul class="issue-list">${warnings.map(note=>`<li>${narrative(note)}</li>`).join('')}</ul></section>`;
    const updated=confidence?.generatedAt?`Last calculated: ${esc(new Date(confidence.generatedAt).toLocaleTimeString())}. `:'';
    const unknown=confidence?.projection?.unknownParticipation||[];
    const participationNotice=unknown.length?`<div class="notice" aria-label="Conditional participation assumptions"><strong>Participation is unconfirmed.</strong><p>${unknown.map(p=>`${person({id:p.playerId,name:p.name})} has no round-${esc(p.round)} game, bye or withdrawal record.`).join(' ')} This forecast compares explicit absence, bye and withdrawal scenarios. These assumptions are not saved as tournament facts.</p>${unknown.map(p=>p.note?`<p class="field-help">${esc(p.note)}</p>`:'').join('')}<a href="#players">Confirm the missing participation details to narrow the forecast</a></div>`:'';
    const attribute=app().view==='forecast'?'data-action':'data-follow-action';
    const missingDisabled=pending&&t.forecastSettings?.includeMissingResults===false?`<p class="notice">Unfinished-game analysis is switched off. <button class="secondary" ${attribute}="enable-pending-forecast">Forecast with unfinished games</button></p>`:'';
    const navigation=app().view==='forecast'?'<a class="secondary" href="#follow">Published rounds &amp; results</a>':'<a class="secondary" href="#forecast">Full forecast &amp; rules</a>';
    return `<section id="follow-next-forecast" class="panel separated-panel live-next-forecast"><div class="panel-header"><div><p class="tiny-label">NEXT ROUND · FORECAST</p><h2>Round ${target} ${ranked?'ranked opponent possibilities':usable?'predicted pairings':'possible opponents'}${focus?` · ${person(focus)}`:''}</h2><p>${pending?`${pending} games remain unfinished · ${ranked?'conditional forecasts are available':'exploring possible completions'}`:usable?'A full candidate is available':'Review the available evidence and rules'}</p></div><span class="pill ${usable?'':'warning'}">${usable?'Forecast · unconfirmed':'Conditional forecast'}</span></div><div class="panel-body"><p class="field-help" role="status">${app().analysisPending?'Updating the forecast from the latest saved information…':`${updated}Refreshes automatically after saved results, source updates and player selection.`}</p>${app().confidenceError?`<p class="notice danger" role="alert"><strong>Forecast data issue:</strong> ${narrative(app().confidenceError)}</p>`:''}${missingDisabled}${participationNotice}${dirty()?'<p class="notice">Your entered results are not saved yet. Review and save them to include them in this forecast.</p>':''}${body}${coverageText}${caveats}<div class="action-row separated-panel"><button class="secondary" ${attribute}="analyze-confidence"${disabled||locked()||app().analysisPending?' disabled':''}>${app().analysisPending?'Updating forecast…':`Recalculate round ${target} forecast`}</button>${navigation}</div></div></section>`;
  }

  async function operate(work) {
    if(local.busy||app().offline)return;
    local.busy=true;local.error='';hooks?.onBusyChange?.(true);redraw();
    try{await work();}catch(error){local.error=error.message||'The results could not be updated.';}
    finally{local.busy=false;hooks?.onBusyChange?.(false);redraw();}
  }

  function bind() {
    const root=document.querySelector('#follow-published-round');
    if(!root)return;
    const tabs=document.querySelector('.live-round-tabs'),selected=document.querySelector('[role="tab"][aria-selected="true"]'),first=document.querySelector('.live-round-tabs [role="tab"]');
    if(tabs&&selected&&first)tabs.scrollLeft=Math.max(0,selected.offsetLeft-first.offsetLeft-(tabs.clientWidth-selected.offsetWidth)/2);
    if(local.focus){local.focus=false;const heading=document.querySelector('#published-round-title');heading?.focus?.({preventScroll:true});heading?.scrollIntoView?.({block:'start',behavior:'smooth'});}
    if(local.focusControl){document.getElementById?.(local.focusControl)?.focus?.({preventScroll:true});local.focusControl=null;}
    function selectRound(round,focus=false){
      if(local.busy)return;
      if(dirty()){local.error='Save or discard your entered results before changing rounds.';redraw();if(focus)document.querySelector(`#live-round-tab-${local.round}`)?.focus?.();return;}
      local.round=round;local.followLatest=round===roundNumbers(event()).at(-1);resetEditing();local.error='';local.message='';redraw();
      if(focus)document.querySelector(`#live-round-tab-${round}`)?.focus?.();
    }
    root.addEventListener('keydown',e=>{
      if(e.target.getAttribute?.('role')!=='tab'||!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
      e.preventDefault();const rounds=roundNumbers(event()),index=rounds.indexOf(local.round);
      const round=e.key==='Home'?rounds[0]:e.key==='End'?rounds.at(-1):rounds[(index+(e.key==='ArrowRight'?1:-1)+rounds.length)%rounds.length];
      selectRound(round,true);
    });
    root.addEventListener('change',e=>{
      const target=e.target;
      if(local.busy||app().offline)return;
      if(target.id==='live-round-select'){
        if(dirty()){local.error='Save or discard your entered results before changing rounds.';redraw();return;}
        local.round=Number(target.value);local.followLatest=local.round===roundNumbers(event()).at(-1);resetEditing();local.error='';local.message='';redraw();return;
      }
      if(target.id==='live-results-reviewed'){local.reviewed=target.checked;redraw();return;}
      const key=target.dataset?.liveResult;
      if(key!=null){
        const game=model(event(),local.round).games.find(g=>g.key===key);
        if(!game?.editable)return;
        if(target.value===game.code)delete local.changes[key];
        else local.changes[key]={whiteId:game.whiteId,blackId:game.blackId,result:target.value};
        local.preview=null;local.reviewed=false;local.error='';redraw();
      }
    });
    root.addEventListener('input',e=>{if(e.target.id==='live-results-reason'){local.reason=e.target.value;local.preview=null;local.reviewed=false;const preview=document.querySelector('[aria-label="Result update review"]');if(preview)preview.hidden=true;}});
    root.addEventListener('click',e=>{
      const button=e.target.closest('[data-live-action]');
      if(!button||button.disabled||local.busy)return;
      const action=button.dataset.liveAction;
      if(action==='round'){selectRound(Number(button.dataset.round),true);return;}
      if(action==='latest'){selectRound(roundNumbers(event()).at(-1),true);return;}
      if(app().offline)return;
      if(action==='edit'){local.editing=true;local.baseHash=app().workspaceHash;local.error='';local.message='';const game=model(event(),local.round).games.find(g=>g.editable);local.focusControl=game?`live-result-${game.whiteId}`:null;redraw();}
      if(action==='cancel'){resetEditing();local.error='';redraw();}
      if(action==='advanced'){
        if(dirty()){local.error='Save or discard your entered results before correcting pairings.';redraw();return;}
        hooks?.openPairingEditor?.(local.round||Number(event().completedRounds||0)+1);
      }
      if(action==='review'&&dirty())void operate(async()=>{
        if(local.baseHash!==app().workspaceHash)throw new Error('The tournament changed. Discard these entries and reload the round.');
        local.preview=await hooks.request('/api/pairings/results/preview',{method:'POST',body:{round:local.round,expectedHash:local.baseHash,reason:local.reason||'Manually entered results',results:Object.values(local.changes)}});
        local.reviewed=false;
      });
      if(action==='save'&&local.preview)void operate(async()=>{
        const response=await hooks.request('/api/pairings/edit/apply',{method:'POST',body:{previewId:local.preview.previewId,confirmOutcomeReview:local.reviewed}});
        resetEditing();local.message='Results saved. The next-round forecast now uses your updated history.';local.focus=true;hooks.acceptState(response);hooks.toast?.('Results saved.');
      });
    });
  }

  window.SavvyLiveRounds={configure(value){hooks=value;},renderPublished,renderForecast,bind,model,hasUnsavedChanges:dirty,
    roundSummary,afterImport(t){resetEditing();local.followLatest=true;local.round=roundNumbers(t).at(-1)??null;const summary=roundSummary(t);local.message=`Update applied. Published through round ${summary.latestPublishedRound}; complete through round ${summary.completedRounds}. ${summary.targetRound==null?summary.sectionComplete?'Section complete.':'Final round in progress.':`Round ${summary.targetRound} forecast is updating automatically.`}`;local.error='';local.focus=true;}};
})();
