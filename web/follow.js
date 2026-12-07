'use strict';

// A player can start following an event before the roster or pairings exist.
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
  const profiles = { unknown: 'Not known yet', 'us-chess': 'US Chess Swiss', 'fide-dutch': 'FIDE Dutch Swiss', other: 'Another pairing system' };
  const policies = { unknown: 'Not known yet', single: 'One pairing pool', separate: 'Schedules stay separate', merge: 'Separate schedules, then merge' };
  const state = { loading: false, error: '', preview: null, status: null, statusKey: null, statusPending: false, newOpen: false, newDraft: null, draft: null, draftKey: '', autoCheck: null, timer: null, checkedAt: null, checkPending: false, backgroundMessage: '', sourceDraft: '', sourceKind:null, sourceSection:null, sourceRound:null, pasteDraft: '', settingsDirty:false, inferencePreview:null, inferenceKey:null, inferenceApplied:null };
  let hooks;
  const app = () => hooks?.getAppState() || {};
  const tournament = () => app().tournament || {};
  const tracking = () => tournament().tracking || {};
  const person=(player,t=tournament())=>window.SavvyPlayerFacts?.html(player,t)||esc(player?.name||player?.playerId||player?.id||player);
  const personText=(player,t=tournament())=>window.SavvyPlayerFacts?.plain(player,t)||(player?.name||player?.id||String(player));
  const narrative=(value,t=tournament())=>window.SavvyPlayerFacts?.message(value,t)||esc(value);
  const offline = () => Boolean(app().offline);
  const busy = () => state.loading || offline() || Boolean(app().roundResultsBusy);
  const redraw = () => hooks?.renderApp();
  const count = value => Array.isArray(value) ? value.length : Number.isFinite(Number(value)) ? Number(value) : 0;
  const datetime = value => {
    if (!value) return 'Not checked yet';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? 'Not recorded' : date.toLocaleString();
  };
  const options = (values, selected) => Object.entries(values).map(([key, label]) => `<option value="${esc(key)}"${String(selected) === key ? ' selected' : ''}>${esc(label)}</option>`).join('');

  function roundSummary(t=tournament(),provided=t===tournament()?app().roundSummary:null) {
    if(window.SavvyLiveRounds?.roundSummary)return window.SavvyLiveRounds.roundSummary(t,provided);
    const completedRounds=Number(t.completedRounds||0),latestPublishedRound=Math.max(completedRounds,...(t.players||[]).flatMap(p=>(p.results||[]).map(r=>Number(r.round)||0)));
    const total=Number(t.rounds||50),sectionComplete=completedRounds>=total,finalRoundPublished=latestPublishedRound>=total;
    return {completedRounds,latestPublishedRound,targetRound:sectionComplete||finalRoundPublished?null:Math.max(completedRounds+1,latestPublishedRound+1),finalRoundPublished,sectionComplete};
  }
  const updateRounds=p=>roundSummary(p?.tournament||tournament(),p?.summary?.roundSummary);
  const roundProgress=summary=>`Published through round ${summary.latestPublishedRound} · Complete through round ${summary.completedRounds} · ${summary.targetRound==null?summary.sectionComplete?'Section complete':'Final round in progress':`Forecast round ${summary.targetRound}`}`;
  function coverageReasons(p) {
    return (p?.summary?.missingHistory||[]).map(item=>`${item.name||(p.tournament?.players||[]).find(player=>String(player.id)===String(item.playerId))?.name||item.playerId} has no round ${item.round} game, bye or withdrawal record. Participation remains unconfirmed; no bye or withdrawal is inferred.`);
  }
  function roundUpdateBanner() {
    if(!state.preview)return '';
    const proposed=updateRounds(state.preview),accepted=roundSummary();
    if(proposed.latestPublishedRound<=accepted.latestPublishedRound)return '';
    return `<section class="notice source-notice live-round-update" role="status" aria-labelledby="follow-round-update-title"><h2 id="follow-round-update-title">Round ${proposed.latestPublishedRound} pairings found</h2><p>Review and apply this update to show published round ${proposed.latestPublishedRound}${proposed.targetRound==null?'.':` and forecast round ${proposed.targetRound}.`} Your saved event is still published through round ${accepted.latestPublishedRound}.</p>${coverageReasons(state.preview).slice(0,3).map(reason=>`<p>${narrative(reason,state.preview.tournament)}</p>`).join('')}<button class="primary" data-follow-action="review-update"${busy()?' disabled':''}>Review round ${proposed.latestPublishedRound} update</button></section>`;
  }

  function key() {
    const t = tournament();
    return JSON.stringify([t.name, t.section, t.completedRounds, t.players?.length, t.tracking]);
  }

  function values() {
    const t = tournament(), tr = tracking();
    const draftKey = JSON.stringify([t.name,t.section,tr,app().rules,t.forecastSettings]);
    if(state.draft&&(state.settingsDirty||state.draftKey===draftKey))return state.draft;
    state.draftKey = draftKey;
    state.draft = {
      name: t.name || '', section: t.section || '', playerQuery: tr.playerQuery || '', sourceUrl: tr.sourceUrl || '',
      rounds: t.tracking ? (tr.roundsKnown ? String(t.rounds) : '') : (t.rounds ? String(t.rounds) : ''),
      profile: tr.profile || 'unknown', firstRoundColor: tr.firstRoundColor || '',
      focusPlayerId: tr.focusPlayerId || '', startingOrderKnown: tr.startingOrderKnown === true,
      acceleration: tr.acceleration || 'unknown', rules:{...app().rules},forecastSettings:JSON.parse(JSON.stringify(t.forecastSettings||{})),
      schedulePolicy: tr.schedulePolicy || t.sourceSettings?.schedulePolicy || (t.sourceSettings?.mergeRound ? 'merge' : 'unknown'), mergeRound: (tr.mergeRound ?? t.sourceSettings?.mergeRound) == null ? '' : String(tr.mergeRound ?? t.sourceSettings?.mergeRound)
    };
    return state.draft;
  }

  function readForm(form, strict = false) {
    const data = new FormData(form);
    const value = name => String(data.get(name) || '').trim();
    const result = { name: value('name'), section: value('section'), playerQuery: value('playerQuery'), sourceUrl: value('sourceUrl'),
      rounds: value('rounds') ? Number(value('rounds')) : null,
      profile: value('profile') || 'unknown', firstRoundColor: value('firstRoundColor') || null,
      acceleration: value('acceleration') || 'unknown',
      focusPlayerId: data.has('focusPlayerId') ? value('focusPlayerId') || null : form.dataset.followForm==='new' ? null : tracking().focusPlayerId || null, startingOrderKnown: data.has('startingOrderKnown'),
      schedulePolicy: value('schedulePolicy') || 'unknown', mergeRound: value('schedulePolicy') === 'merge' && value('mergeRound') ? Number(value('mergeRound')) : null };
    if (tournament().sourceSettings?.schedulePolicyUntilRound != null) result.confirmSchedulePolicy = data.has('confirmSchedulePolicy');
    if (window.SavvyRuleControls && app().ruleCatalog && form.querySelector?.('[data-rule-control]')) {
      const current = form.dataset.followForm === 'new' ? state.newDraft : state.draft;
      try {
        const read = window.SavvyRuleControls.read(form, {catalog:app().ruleCatalog,rules:current?.rules||app().rules,forecastSettings:current?.forecastSettings||tournament().forecastSettings||{},omitKeys:['firstRoundColor'],profile:(form.dataset.followForm==='new'||result.profile!==tracking().profile)&&['us-chess','fide-dutch'].includes(result.profile)?result.profile:undefined});
        result.rules = read.rules; result.forecastSettings = read.forecastSettings;
        if(result.firstRoundColor&&(form.dataset.followForm==='new'||result.firstRoundColor!==tracking().firstRoundColor)) result.rules.firstRoundColor=result.firstRoundColor;
      } catch(error) { if(strict) throw error; result.rules=current?.rules||app().rules;result.forecastSettings=current?.forecastSettings||tournament().forecastSettings; }
    }
    return result;
  }

  async function operate(work) {
    if (!hooks || busy()) return;
    state.loading = true;
    state.error = '';
    redraw();
    try { await work(); }
    catch (error) {
      state.error = error.message || 'The tournament could not be updated.';
      if (error.status === 409) {state.preview=null;state.inferencePreview=null;state.inferenceKey=null;}
      hooks.toast?.(state.error, true);
    } finally { state.loading = false; redraw(); }
  }

  function stopTimer() {
    if (state.timer != null) clearInterval(state.timer);
    state.timer = null;
  }

  function sourceSelection(saved = false) {
    const tr = tracking();
    let linkedReport = '';
    try {
      const parsed = new URL((!saved && state.sourceDraft) || tr.sourceUrl || '');
      if (['www.chessroster.com','chessroster.com'].includes(parsed.hostname)) {
        const report = parsed.searchParams.get('reportType');
        linkedReport = ['current-pairings','currentPairings','pairings'].includes(report) ? 'pairings' : report === 'registration' ? 'registration' : ['standings','wallchart'].includes(report) ? 'standings' : '';
      }
    } catch { /* A partially entered URL is not a source selection. */ }
    const reportType = (!saved && state.sourceKind) || linkedReport || tr.sourceReportType || (Number(tournament().completedRounds || 0) === 0 ? 'registration' : 'auto');
    const section = !saved && state.sourceSection !== null ? state.sourceSection : tr.sourceSection || '';
    const round = !saved && state.sourceRound !== null ? state.sourceRound : tr.sourceRound || '';
    return {reportType,section:String(section).trim() || undefined,round:reportType === 'registration' || round === '' ? undefined : Number(round)};
  }

  function syncTimer() {
    if(state.autoCheck===null&&tournament().players?.length&&tracking().sourceUrl)state.autoCheck=true;
    const eligible = state.autoCheck && app().view === 'follow' && !offline() && tracking().sourceUrl;
    if (!eligible) { stopTimer(); return; }
    if (state.timer == null) state.timer = setInterval(() => {
      if (app().view !== 'follow' || offline() || !state.autoCheck || !tracking().sourceUrl) { stopTimer(); return; }
      if (state.loading || state.checkPending || state.preview || state.settingsDirty || window.SavvyLiveRounds?.hasUnsavedChanges?.() || app().roundResultsBusy) return;
      void checkSource(true);
    }, 120000);
  }

  async function checkSource(background = false) {
    const url = background ? tracking().sourceUrl : state.sourceDraft || tracking().sourceUrl;
    if (!url) { state.error = 'Enter the published standings URL or paste/upload an export.'; redraw(); return; }
    if (background) {
      if (busy() || state.checkPending) return;
      state.checkPending = true;
      const baseKey = app().workspaceHash || key();
      let applying=false;
      try {
        const preview = await hooks.request('/api/follow/preview', { method: 'POST', body: { url, ...sourceSelection(true) } });
        if ((app().workspaceHash || key()) !== baseKey) return;
        state.checkedAt = new Date().toISOString();
        const changed=Boolean(preview.summary?.addedPlayers||preview.summary?.updatedPlayers||preview.summary?.addedResults||preview.summary?.updatedResults||preview.summary?.requestedByes?.added||preview.summary?.requestedByes?.conflicts||preview.summary?.learnedSetup?.length||preview.summary?.setupDifferences?.length||preview.summary?.conflicts?.length||preview.summary?.corrections?.length);
        if(!changed){state.backgroundMessage='Live source checked: no new pairings or results.';}
        else if(preview.autoApplySafe===true&&!state.settingsDirty&&!window.SavvyLiveRounds?.hasUnsavedChanges?.()&&!app().roundResultsBusy){
          applying=true;state.loading=true;redraw();
          const data=await hooks.request('/api/follow/apply',{method:'POST',body:{previewId:preview.previewId,automatic:true}});
          state.backgroundMessage=`Live results updated. ${roundProgress(roundSummary(data.tournament,data.roundSummary))}. The forecast is refreshing automatically.`;
          state.statusKey=null;invalidateInference();hooks.acceptState(data);
        }else{
          state.preview=preview;
          const proposed=updateRounds(preview),accepted=roundSummary();
          state.backgroundMessage=state.settingsDirty||window.SavvyLiveRounds?.hasUnsavedChanges?.()?'A source update is waiting. Save or discard your entries, then review it.':proposed.latestPublishedRound>accepted.latestPublishedRound?`Round ${proposed.latestPublishedRound} pairings found. Review and apply the update${proposed.targetRound==null?'':` to forecast round ${proposed.targetRound}`}.`:'A source correction needs review before it changes your tournament.';
        }
        // Keep unsaved form fields and keyboard focus in place during a check.
        const target = document.querySelector('#follow-background-status');
        if (target) target.textContent = state.backgroundMessage;
        const review = document.querySelector('[data-follow-action="review-update"]');
        if (review) review.hidden = !state.preview;
        const liveStatus=document.querySelector('#follow-live-status');if(liveStatus)liveStatus.textContent=state.backgroundMessage;
        if(state.preview&&!state.settingsDirty&&!window.SavvyLiveRounds?.hasUnsavedChanges?.())redraw();
      } catch (error) {
        state.backgroundMessage = error.message || 'The source check failed. Your tournament is unchanged.';
        const target = document.querySelector('#follow-background-status');
        if (target) target.textContent = state.backgroundMessage;
        const liveStatus=document.querySelector('#follow-live-status');if(liveStatus)liveStatus.textContent=state.backgroundMessage;
      } finally { state.checkPending = false;if(applying){state.loading=false;redraw();} }
      return;
    }
    return operate(async () => {
      state.preview = await hooks.request('/api/follow/preview', { method: 'POST', body: { url, ...sourceSelection() } });
      state.checkedAt = new Date().toISOString();
    });
  }

  async function upload(file) {
    if (!file) return;
    return operate(async () => {
      if (file.size > 8 * 1024 * 1024) throw new Error('Choose an export smaller than 8 MB.');
      const response = await hooks.request('/api/import', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) }, body: await file.arrayBuffer() });
      state.preview = await hooks.request('/api/follow/preview', { method: 'POST', body: { tournament: response.tournament } });
      state.checkedAt = new Date().toISOString();
    });
  }

  function setupForm(create = false) {
    const t = tournament(), v = create ? state.newDraft || { name: '', section: '', playerQuery: '', sourceUrl: '', rounds: '', profile: 'unknown', firstRoundColor: '', acceleration: 'unknown', schedulePolicy: 'unknown', mergeRound: '', startingOrderKnown: false } : values();
    const prefix = create ? 'follow-new' : 'follow-settings';
    const locked = busy() ? ' disabled' : '';
    return `<form id="${prefix}" data-follow-form="${create ? 'new' : 'settings'}" class="panel-body">
      <div class="simulation-controls">
        <div class="field"><label for="${prefix}-name">Tournament name</label><input id="${prefix}-name" name="name" value="${esc(v.name)}" maxlength="240" required${locked}></div>
        <div class="field"><label for="${prefix}-section">Section</label><input id="${prefix}-section" name="section" value="${esc(v.section)}" placeholder="Set when announced" maxlength="120"${locked}></div>
        <div class="field"><label for="${prefix}-player">Your name or member ID</label><input id="${prefix}-player" name="playerQuery" value="${esc(v.playerQuery)}" placeholder="You can identify yourself later" maxlength="160"${locked}></div>
      </div>
      <div class="field extra-top-space"><label for="${prefix}-source">Published standings URL</label><input id="${prefix}-source" name="sourceUrl" type="url" value="${esc(v.sourceUrl)}" placeholder="https://… — optional until results are published"${locked}><p class="field-help">Save the results page you plan to follow. A JavaScript-only page may require a downloadable export.</p></div>
      <details class="separated-panel"><summary>Details you can confirm when the event begins</summary><div class="simulation-controls extra-top-space">
        <div class="field"><label for="${prefix}-rounds">Total rounds</label><input id="${prefix}-rounds" name="rounds" type="number" min="1" max="50" value="${esc(v.rounds)}" placeholder="Not known yet"${locked}></div>
        <div class="field"><label for="${prefix}-profile">Pairing system</label><select id="${prefix}-profile" name="profile"${locked}>${options(profiles, v.profile)}</select></div>
        <div class="field"><label for="${prefix}-color">Top seed’s first-round color</label><select id="${prefix}-color" name="firstRoundColor"${locked}>${options({ '': 'Not known yet', W: 'White', B: 'Black' }, v.firstRoundColor)}</select></div>
        <div class="field"><label for="${prefix}-acceleration">Acceleration</label><select id="${prefix}-acceleration" name="acceleration"${locked}>${options({ unknown: 'Not known yet', none: 'No acceleration', baku: 'FIDE Baku', manual: 'Manual virtual points' }, v.acceleration || 'unknown')}</select><p class="field-help">Baku requires confirmed total rounds and the FIDE Dutch procedure. Configure manual virtual points in <a href="#players">Players &amp; results</a> when the announced schedule is known.</p></div>
        <div class="field"><label for="${prefix}-schedule">Schedules / pairing pools</label><select id="${prefix}-schedule" name="schedulePolicy"${locked}>${options(policies, v.schedulePolicy)}</select></div>
        <div class="field"><label for="${prefix}-merge">First merged round</label><input id="${prefix}-merge" name="mergeRound" type="number" min="1" max="50" value="${esc(v.mergeRound)}" placeholder="Only for merging schedules"${locked}></div>
      </div><p class="field-help">Unknown details stay unknown. Standings rank is not the original pairing number. Another pairing system can be tracked, but Swiss forecasts may be unavailable.</p><label class="toggle-inline"><input type="checkbox" name="startingOrderKnown"${v.startingOrderKnown ? ' checked' : ''}${locked}> Original pairing numbers are confirmed</label></details>
      ${!create && t.sourceSettings?.schedulePolicyUntilRound != null ? `<div class="notice separated-panel"><p>The imported schedule grouping supports forecasts only through round ${esc(t.sourceSettings.schedulePolicyUntilRound)}. Confirm the merge round or the ongoing schedule policy before forecasting later rounds.</p><label class="toggle-inline"><input type="checkbox" name="confirmSchedulePolicy"${v.confirmSchedulePolicy ? ' checked' : ''}${locked}> I confirm the selected pairing-pool policy for subsequent rounds</label></div>` : ''}
      ${!create && t.players?.length && !window.SavvyLiveRounds ? `<div class="field separated-panel"><label for="${prefix}-focus">Find yourself in the published roster</label><select id="${prefix}-focus" name="focusPlayerId"${locked}><option value="">Select when your entry appears</option>${t.players.map(p => `<option value="${esc(p.id)}"${String(v.focusPlayerId) === String(p.id) ? ' selected' : ''}>${esc(personText(p))}${p.usChessId ? ` · US Chess ${esc(p.usChessId)}` : ''}</option>`).join('')}</select></div>` : ''}
      ${window.SavvyRuleControls && app().ruleCatalog ? `<details class="separated-panel"><summary>Forecast rules and plausible alternatives</summary><p class="field-help">Use the announced variations when known. Assumed settings can be varied during confidence analysis. The announced pairing system above determines which supported controls apply.</p>${window.SavvyRuleControls.render({catalog:app().ruleCatalog,profile:v.rules?.profile||app().rules?.profile||(['us-chess','fide-dutch'].includes(v.profile)?v.profile:'us-chess'),rules:v.rules||app().rules,forecastSettings:v.forecastSettings||t.forecastSettings||{},prefix:`${prefix}-rule`,includeProfile:false,omitKeys:['firstRoundColor'],disabled:busy()})}</details>` : ''}      ${create && (t.players?.length || t.tracking?.createdAt) ? '<p class="notice separated-panel">Starting another event replaces this device’s active server workspace. Export the current tournament first if you need to keep it.</p>' : ''}
      <div class="action-row separated-panel"><button class="primary" type="submit"${locked}>${create ? 'Start following this event' : 'Save known details'}</button>${create ? '<button type="button" class="secondary" data-follow-action="cancel-new">Cancel</button>' : ''}</div>
    </form>`;
  }

  function readiness() {
    const t = tournament(), tr = tracking();
    const status = app().followStatus || state.status || {};
    const ready = status.readiness || status;
    const rawIssues = [...new Set([...(ready.issues || []), ...(ready.missingDetails || [])].map(item => typeof item === 'string' ? item : item.message || item.label || '').filter(Boolean))];
    const issues=window.SavvyRuleControls?.summarizeIssues?.(t,rawIssues)||rawIssues;
    const roster = t.players?.length || 0;
    return `<section class="panel separated-panel"><div class="panel-header"><div><h2>Ready for the next round?</h2><p>Only published evidence and confirmed event settings support a forecast.</p></div><span class="pill ${ready.ready ? '' : 'warning'}">${ready.ready ? 'Ready to forecast' : 'More information needed'}</span></div><div class="panel-body">
      <div class="preview-stats"><div class="preview-stat"><strong>${roster}</strong><span>Published players</span></div><div class="preview-stat"><strong>${Number(ready.completedRounds ?? t.completedRounds ?? 0)}</strong><span>Reviewed rounds</span></div><div class="preview-stat"><strong>${tr.roundsKnown ? Number(t.rounds) : 'Unknown'}</strong><span>Total rounds</span></div></div>
      ${!roster ? '<p>No opponent list is needed to start following. Add the published roster or standings when they appear.</p>' : ''}
      ${issues.length ? `<ul class="issue-list">${issues.map(issue => `<li>${narrative(issue)}</li>`).join('')}</ul>` : !ready.ready ? '<p>Confirm the pairing system and add enough round history to establish who can meet next.</p>' : '<p>The known section is ready. Forecasts remain dependent on announced byes, withdrawals and director choices.</p>'}
      <p class="source-attribution">Last source check: ${esc(datetime(state.checkedAt || tr.lastCheckedAt || tr.lastRefreshedAt || ready.lastUpdatedAt))}</p>
      <a class="secondary" href="#forecast">${ready.ready ? 'See my pairing forecast' : 'Review forecast requirements'}</a>
    </div></section>`;
  }

  function focusForecast() {
    const focus = tracking().focusPlayerId;
    if (!focus) return '';
    const forecast = app().forecast;
    const player = tournament().players?.find(p => String(p.id) === String(focus));
    if (!player) return '';
    const board = forecast?.status === 'ok' && !app().stale && !offline() ? forecast.pairings?.find(b => [b.white.id, b.black.id].some(id => String(id) === String(focus))) : null;
    const other = board ? String(board.white.id) === String(focus) ? board.black : board.white : null;
    return `<section class="notice separated-panel"><strong>Following ${person(player)}</strong><p>${other ? `The current candidate pairs you with ${person(other)} ${forecast.orientationUnconfirmed ? `under the selected ${String(board.white.id) === String(focus) ? 'White' : 'Black'} color hypothesis` : `as ${String(board.white.id) === String(focus) ? 'White' : 'Black'}`}. This is a forecast, not a published assignment.` : 'Your future opponent is not known yet. New published results and confirmed availability can change the next pairing.'}</p><a href="#forecast">Open the forecast and its assumptions</a></section>`;
  }

  function inferenceKey() { return JSON.stringify([tournament(),app().rules]); }
  function invalidateInference() { state.inferencePreview=null;state.inferenceKey=null;state.inferenceApplied=null;const panel=document.querySelector?.("#follow-inference");if(panel&&typeof panel.outerHTML==="string")panel.outerHTML=inferencePanel(); }
  function inferencePanel() {
    if(state.inferencePreview&&state.inferenceKey!==inferenceKey()) {state.inferencePreview=null;state.inferenceKey=null;}
    if(state.inferenceApplied&&state.inferenceApplied.key!==inferenceKey())state.inferenceApplied=null;
    const persisted=tracking().inferredHypothesis;
    const result=state.inferencePreview;
    const locked=busy()||state.settingsDirty||app().stale||tournament().managed?.enabled||(tournament().players?.length||0)<2;
    const labels=app().ruleCatalog?.profiles||{};
    const accelerationLabel=value=>({none:'Ordinary, unaccelerated',baku:'FIDE Baku acceleration',manual:'Manual virtual points'}[typeof value==='object'?value?.mode:value]||String(value||'Ordinary, unaccelerated'));
    const number=value=>Number.isFinite(Number(value))?Number(value).toLocaleString():'0';
    const fit=(metrics,kind)=>`${number(metrics?.[`${kind}Matched`])} / ${number(metrics?.[`${kind}Comparable`])}`;
    const metricKey=candidate=>JSON.stringify(['opponent','color','bye'].map(kind=>[candidate.metrics?.[`${kind}Matched`]||0,candidate.metrics?.[`${kind}Comparable`]||0]));
    const seen=new Set();
    const candidates=(result?.candidates||[]).map((candidate,index)=>{
      const sameFit=seen.has(metricKey(candidate));seen.add(metricKey(candidate));
      const unsupported=['blocked','unassessed'].includes(candidate.status);
      const settings=Object.entries(candidate.rules||{}).filter(([key])=>{
        if(key==='avoidSameTeam')return false;
        const control=app().ruleCatalog?.controls?.find(item=>item.key===key);
        if(control?.profiles&&!control.profiles.includes(candidate.rules.profile))return false;
        const condition=control?.enabledWhen;
        if(!condition)return true;
        if(condition.key)return !condition.values||condition.values.includes(candidate.rules[condition.key]);
        return Object.entries(condition).every(([name,value])=>candidate.rules[name]===value);
      }).map(([key,value])=>`<li>${esc(app().ruleCatalog?.controls?.find(control=>control.key===key)?.label||key)}: <strong>${esc(typeof value==='object'?JSON.stringify(value):String(value))}</strong></li>`).join('');
      return `<article class="panel separated-panel"><div class="panel-header"><div><h3>${esc(labels[candidate.rules?.profile]?.label||profiles[candidate.rules?.profile]||candidate.rules?.profile||'Supported procedure')} · ${esc(accelerationLabel(candidate.acceleration))}</h3><p>${sameFit?'Same measured fit as an earlier hypothesis':'Evidence-fit order '+(index+1)} · ${esc(candidate.status||'Not assessed')}</p></div><button class="secondary" data-follow-action="inference-apply" data-candidate-id="${esc(candidate.id)}"${locked||unsupported?' disabled':''}>Use this hypothesis</button></div><div class="panel-body"><div class="preview-stats"><div class="preview-stat"><strong>${fit(candidate.metrics,'opponent')}</strong><span>Opponent boards matched</span></div><div class="preview-stat"><strong>${fit(candidate.metrics,'color')}</strong><span>Played colors matched</span></div><div class="preview-stat"><strong>${fit(candidate.metrics,'bye')}</strong><span>Pairing byes matched</span></div></div><p class="field-help">Each count is matched / comparable published assignments. Equal measured fit is a tie, not a probability.</p><details><summary>Settings and round-by-round evidence</summary><ul class="issue-list">${settings}</ul><div class="table-scroll"><table><thead><tr><th>Round</th><th>Status</th><th>Opponents</th><th>Colors</th><th>Byes</th></tr></thead><tbody>${(candidate.rounds||[]).map(round=>`<tr><td>${esc(round.round)}</td><td>${esc(round.status)}</td><td>${fit(round.metrics,'opponent')}</td><td>${fit(round.metrics,'color')}</td><td>${fit(round.metrics,'bye')}${round.issues?.length?`<ul class="issue-list">${round.issues.map(issue=>`<li>${narrative(issue)}</li>`).join('')}</ul>`:''}</td></tr>`).join('')}</tbody></table></div>${candidate.assumptions?.length?`<ul class="issue-list">${candidate.assumptions.map(note=>`<li>${esc(note)}</li>`).join('')}</ul>`:''}</details></div></article>`;
    }).join('');
    return `<section class="panel separated-panel" id="follow-inference"><div class="panel-header"><div><h2>Learn from published pairings</h2><p>Compare supported rule choices against the first published rounds before choosing a next-round hypothesis.</p></div><span class="pill neutral">Evidence fit</span></div><div class="panel-body"><p>Published opponents and colors can favor one supported setup, including ordinary versus Baku acceleration. A match does not establish which rules the director actually used.</p><div class="action-row"><button class="secondary" data-follow-action="inference-compare"${locked?' disabled':''}>Compare published pairings</button></div>${state.settingsDirty?'<p class="field-help">Save your edited event settings first. Earlier inference previews have been cleared.</p>':''}${tournament().managed?.enabled?'<p class="field-help">Inference cannot replace a managed event’s issued procedure or history.</p>':''}${state.inferenceApplied||persisted?'<div class="notice success separated-panel"><strong>Inferred hypothesis selected</strong><p>A setup was selected from observed pairing evidence for prospective forecasting. It remains an inference, not confirmed event rules. Existing results and issued history were not rewritten.</p></div>':''}${result?`<div class="separated-panel"><p><strong>${esc(result.status==='ranked'?'Ranked evidence comparison':result.status==='partial'?'Partial evidence comparison':'Comparison unavailable')}</strong></p><p class="field-help">Published rounds used: ${(result.roundsUsed||[]).map(esc).join(', ')||'None'}. ${number(result.limits?.hypothesesAssessed)} / ${number(result.limits?.hypothesesTotal)} hypotheses assessed${result.limits?.complete===false?' within a limited search':''}.</p>${result.notice?`<p class="notice">${esc(result.notice)}</p>`:''}${result.assumptions?.length?`<details class="comparison-assumptions"><summary>Assumptions and limits</summary><ul class="issue-list">${result.assumptions.map(note=>`<li>${esc(note)}</li>`).join('')}</ul></details>`:''}${candidates||'<p>No supported hypothesis could be compared. Review the published history and the stated limits.</p>'}</div>`:''}<p class="field-help">Comparison is explicit and read-only. Using a reviewed hypothesis changes future forecast settings; it does not mark them confirmed or rewrite historical rounds.</p></div></section>`;
  }
  function confidence() {
    if(!window.SavvyRuleControls) return '';
    const pending=Boolean(app().analysisPending), stale=Boolean(app().stale||state.settingsDirty);
    const t=tournament(),summary=roundSummary(t),next=Number(t.completedRounds||0)+1;
    if(summary.targetRound==null)return `<section class="panel separated-panel"><div class="panel-body"><h2>${summary.sectionComplete?'Section complete':'Final round in progress'}</h2><p>${roundProgress(summary)}. No later pairing is forecast.</p></div></section>`;
    const records=(t.players||[]).flatMap(player=>(player.results||[]).filter(record=>Number(record.round)===next).map(record=>({...record,playerId:String(player.id)})));
    const target=summary.targetRound;
    const unknown=new Set(records.filter(record=>record.result==='UNPLAYED'&&record.opponentId).map(record=>[record.playerId,String(record.opponentId)].sort().join(':'))).size;
    const locked=busy()||pending||stale||(t.players?.length||0)<2||target>Number(t.rounds||50);
    const progress=records.length?`<section class="panel separated-panel"><div class="panel-header"><div><h2>Forecast round ${esc(target)}</h2><p>${Number(t.completedRounds||0)} completed rounds · Round ${esc(next)} assignments imported · ${unknown} games awaiting results</p></div><span class="pill warning">${unknown?'Scenario forecast':'Reviewed results'}</span></div><div class="panel-body"><p>${unknown?`Round ${target} depends on the unfinished games in round ${next}. The analysis tests possible wins, draws and losses. It keeps unentered results unknown in your event.`:'Review every result and mark the imported round complete in Players & results when all participants have a final outcome.'}</p><ol class="issue-list"><li>Use <a href="#players">Players &amp; results → Update published pairings &amp; results</a> to enter confirmed round ${esc(next)} results. Keep the other boards unknown.</li><li>Review and apply the update, then return here and choose <strong>Analyze round ${esc(target)} scenarios</strong>.</li><li>Read possible opponents together with scenario coverage and the remaining assumptions. Recalculate as more results arrive.</li></ol><p class="field-help">Already published pairings are evidence. Scenario outcomes are never recorded as actual results.</p></div></section>`:'';
    const current=app().forecast?.confidence,assessment=current&&(current.targetRound==null||Number(current.targetRound)===target)?current:null;
    const forecast=app().forecast?{...app().forecast,confidence:assessment}:null;
    return `<div id="follow-confidence">${progress}${window.SavvyRuleControls.renderConfidence({assessment,forecast,focusPlayerId:tracking().focusPlayerId,tournament:tournament(),stale,offline:offline()})}${app().confidenceError?`<p class="notice danger">${narrative(app().confidenceError)}</p>`:''}<div class="action-row confidence-actions"><button class="secondary" data-follow-action="analyze-confidence"${locked?' disabled':''}>${pending?'Analyzing confidence…':`Analyze round ${target} scenarios`}</button><span class="field-help">${state.settingsDirty?'Save the edited event settings before analyzing confidence.':'Checks rule uncertainty, unresolved results and equal-priority alternatives without changing published records.'}</span></div></div>`;
  }
  function preview() {
    const p = state.preview;
    if (!p) return '';
    const summary = p.summary || {},rounds=updateRounds(p);
    const warnings = [summary.warnings, summary.issues, summary.conflicts].flatMap(items => Array.isArray(items) ? items : []).map(item => typeof item === 'string' ? item : item.message || JSON.stringify(item));
    for (const correction of summary.corrections || []) warnings.push(`${correction.name||correction.playerId}: round ${correction.round} changes a previously recorded result. Review this correction before applying.`);
    warnings.push(...coverageReasons(p));
    const disabled = busy() || p.applyAllowed === false || summary.applyAllowed === false ? ' disabled' : '';
    return `<section id="follow-import-preview" class="panel separated-panel" aria-label="Standings update preview"><div class="panel-header"><div><h2 id="follow-preview-title" tabindex="-1">Review the new standings</h2><p>No changes have been applied to your event.</p><p><strong>${esc(roundProgress(rounds))}</strong></p></div><span class="pill warning">Review required</span></div><div class="panel-body">
      <div class="preview-stats"><div class="preview-stat"><strong>${count(summary.addedPlayers)}</strong><span>New players</span></div><div class="preview-stat"><strong>${count(summary.addedResults ?? summary.newResults) + count(summary.updatedResults)}</strong><span>New / updated round records</span></div><div class="preview-stat"><strong>${count(summary.conflicts) + count(summary.corrections)}</strong><span>Corrections / conflicts</span></div></div>
      ${summary.message ? `<p>${esc(summary.message)}</p>` : ''}${warnings.length ? `<div class="notice"><ul>${warnings.slice(0, 30).map(warning => `<li>${narrative(warning,p.tournament||tournament())}</li>`).join('')}</ul>${warnings.length > 30 ? `<p>${warnings.length - 30} more issues are included in the source review.</p>` : ''}</div>` : ''}
      ${summary.sourceDetails ? `<p class="field-help">Source: ${esc(summary.sourceDetails.provider || 'Published table')} · ${esc(summary.sourceDetails.reportType || summary.sourceDetails.reportKind || 'Tournament data')}</p>` : ''}
      ${summary.learnedSetup?.length ? `<p>Learned setup: ${summary.learnedSetup.map(item=>`${esc(item.field)} = ${esc(item.value)} (${item.certainty === 'assumed' ? 'assumed' : 'published'})`).join('; ')}.</p>` : ''}
      ${summary.setupDifferences?.length ? `<details class="separated-panel"><summary>Review setup differences (${summary.setupDifferences.length})</summary><ul class="issue-list">${summary.setupDifferences.map(item=>`<li>${item.name?person({id:item.playerId,name:item.name}):'Tournament'}: ${esc(item.field)} · retained ${esc(typeof item.reviewed === 'object' ? JSON.stringify(item.reviewed) : item.reviewed)} · published ${esc(typeof item.published === 'object' ? JSON.stringify(item.published) : item.published)}</li>`).join('')}</ul></details>` : ''}
      ${summary.requestedByes ? `<p>${count(summary.requestedByes.added)} requested byes added; ${count(summary.requestedByes.conflicts)} requested-bye conflicts retained for review.</p>` : ''}
      <p class="field-help">The update preserves your confirmed event setup. Missing rows do not withdraw a player. Reported totals alone cannot supply missing opponents or colors.</p>
      <div class="table-scroll"><table><thead><tr><th>Player</th><th>Rating</th><th>Schedule</th><th>Requested byes</th><th>Recorded rounds</th></tr></thead><tbody>${(p.tournament?.players || []).slice(0, 8).map(player => `<tr><td>${person(player,p.tournament)}</td><td>${esc(player.rating || 'Unrated')}</td><td>${esc(player.schedule || '—')}</td><td>${(player.scheduledByes||[]).map(bye=>`${esc(bye.round)} (${esc(bye.points)})`).join(', ') || '—'}</td><td>${player.results?.length || 0}</td></tr>`).join('')}</tbody></table></div>
      <div class="action-row separated-panel"><button class="primary" data-follow-action="apply"${disabled}>Apply reviewed standings${rounds.targetRound==null?rounds.sectionComplete?' · section complete':' · final round in progress':` &amp; forecast round ${rounds.targetRound}`}</button><button class="secondary" data-follow-action="discard"${busy() ? ' disabled' : ''}>Discard this update</button></div>
    </div></section>`;
  }

  function sourceControls() {
    const locked = busy() ? ' disabled' : '';
    const selection = sourceSelection();
    return `<section class="panel separated-panel"><div class="panel-header"><div><h2>Import tournament data by URL</h2><p>Start from registrations, then follow published pairings and results. Review each update before applying it.</p></div></div><div class="panel-body">
      <p class="field-help">Paste the link for your section, choose Published pairings and results, and import through the current paired round. After you apply the update, the published games appear at the top of Follow. Choose Enter results there as games finish; the forecast appears below them.</p>
      <form id="follow-source-form"><div class="field"><label for="follow-check-url">Registration, pairings or standings URL</label><input id="follow-check-url" name="url" type="url" value="${esc(state.sourceDraft || tracking().sourceUrl || '')}" placeholder="https://…" required${locked}></div><div class="simulation-controls extra-top-space"><div class="field"><label for="follow-source-kind">Data to import</label><select id="follow-source-kind" name="reportType"${locked}>${options({registration:'Registration list · roster only',pairings:'Published pairings and results',standings:'Standings and game history',auto:'Report selected by the URL'},selection.reportType)}</select></div><div class="field"><label for="follow-source-section">Source section (optional)</label><input id="follow-source-section" name="sourceSection" value="${esc(selection.section || '')}" placeholder="Blank: detect one section or schedule family"${locked}></div><div class="field"><label for="follow-source-round">Source round (optional)</label><input id="follow-source-round" name="sourceRound" type="number" min="1" max="99" value="${esc(selection.round || '')}" placeholder="All published rounds"${locked}></div></div><div class="action-row"><button class="secondary" type="submit"${locked}>Check published standings</button></div></form>
      <p class="field-help">ChessRoster reports and King Registration entry lists have dedicated public-page importers. Registration mode excludes all published results. Select a section when an event contains unrelated sections; other publishers require a supported table or export.</p>
      ${!window.SavvyLiveRounds||!tournament().players?.length?`<label class="toggle-inline separated-panel"><input id="follow-auto-check" type="checkbox"${state.autoCheck ? ' checked' : ''}${locked || !tracking().sourceUrl ? ' disabled' : ''}> Follow live results every two minutes while Follow is open</label>`:''}<p class="field-help">Live following applies new assignments and confirmed results on unchanged boards automatically. Changes to recorded outcomes, opponents or setup stay here for review. Unsaved edits pause live updates.</p>
      <p id="follow-background-status" class="field-help" role="status">${esc(state.backgroundMessage)}</p><button class="secondary" data-follow-action="review-update"${!state.preview ? ' hidden' : ''}>Review checked standings</button>
      <details class="separated-panel"><summary>Use a file or pasted results instead</summary><div class="field extra-top-space"><label for="follow-file">Results export</label><input type="file" id="follow-file" accept=".csv,.tsv,.json,.xlsx,.trf,.trf16,.txt,.html,.htm"${locked}><p class="field-help">The source is reviewed and merged into this event; it does not replace confirmed settings.</p></div><form id="follow-paste-form"><div class="field"><label for="follow-paste">Pasted standings or CSV</label><textarea id="follow-paste" name="text" rows="6" placeholder="Paste a supported results table or CSV export" required${locked}>${esc(state.pasteDraft)}</textarea></div><button class="secondary" type="submit"${locked}>Preview pasted results</button></form></details>
    </div></section>`;
  }

  function focusSelector() {
    const t=tournament(),tr=tracking(),selected=(t.players||[]).find(p=>String(p.id)===String(tr.focusPlayerId));
    let cutoff=sourceSelection(true).round;
    try{cutoff=cutoff||new URL(tr.sourceUrl).searchParams.get('round');}catch{}
    const enabled=state.autoCheck!==false&&Boolean(tr.sourceUrl);
    return `<section id="follow-focus" class="panel separated-panel follow-focus-panel" aria-labelledby="follow-focus-title"><div class="panel-body"><div class="follow-focus-main"><div class="field"><label id="follow-focus-title" for="follow-focus-player">Forecast for</label><select id="follow-focus-player" aria-describedby="follow-focus-help"${busy()?' disabled':''}><option value="">All players · choose your name to focus</option>${[...(t.players||[])].sort((a,b)=>a.name.localeCompare(b.name)).map(p=>`<option value="${esc(p.id)}"${String(p.id)===String(tr.focusPlayerId)?' selected':''}>${esc(personText(p))}${p.usChessId?` · ${esc(p.usChessId)}`:''}</option>`).join('')}</select><p id="follow-focus-help" class="field-help">Choose your name here. Selection saves automatically and refreshes your forecast.</p></div><p class="follow-focus-summary">${selected?`Following <strong>${person(selected)}</strong>`:'Showing the whole section. Choose a player for a personal forecast.'}<br><span class="field-help">Forecasts refresh automatically after results, source updates and saved settings.</span></p></div>${tr.sourceUrl?`<div class="follow-live-controls"><label class="toggle-inline"><input id="follow-live-updates" type="checkbox"${enabled?' checked':''}${busy()?' disabled':''}> Follow live results automatically</label><button class="secondary" data-follow-action="check-live-now"${busy()||state.checkPending?' disabled':''}>Check live now</button>${cutoff?`<p class="field-help">Source is limited through round ${esc(cutoff)}. Results in that round still update. <button class="text-button" data-follow-action="follow-latest"${busy()?' disabled':''}>Follow latest published rounds</button></p>`:'<p class="field-help">Checks the saved public URL every two minutes while Follow is open. Corrections need review; unsaved entries pause updates.</p>'}<p id="follow-live-status" class="field-help" role="status">${esc(state.backgroundMessage||`${enabled?'Live following on':'Live following off'} · Last checked: ${datetime(state.checkedAt)}`)}</p></div>`:''}</div></section>`;
  }

  function render() {
    const t = tournament();
    if(state.preview?.baseHash&&app().workspaceHash&&state.preview.baseHash!==app().workspaceHash){state.preview=null;state.backgroundMessage='Saved data changed after the last source check. The next live check will use the updated history.';}
    const live=Boolean(t.players?.length&&!state.newOpen&&window.SavvyLiveRounds);
    const pendingPreview=state.preview?preview():'';
    return `<div id="follow-workspace" aria-busy="${state.loading}"><div class="page-heading"><div><p class="eyebrow">YOUR TOURNAMENT</p><h1>Follow the next pairing</h1><p>${live?'Choose a player below, enter results in the round tabs, and follow the forecast as information changes.':'Start with the event you’re joining. Add details and published results as they become known.'}</p></div><div class="heading-actions">${live?'<button class="primary" data-follow-action="show-forecast">View forecast ↓</button>':''}<button class="secondary" data-follow-action="new"${busy() ? ' disabled' : ''}>Follow another event</button></div></div>
      ${offline() ? '<div class="notice source-notice"><strong>Saved view · connection required</strong><p>Reconnect to check published standings, save event details or calculate another forecast.</p></div>' : ''}
      ${state.error ? `<div class="notice danger source-notice" role="alert">${narrative(state.error)}</div>` : ''}
      ${roundUpdateBanner()}
      ${live?`${focusSelector()}${pendingPreview}${window.SavvyLiveRounds.renderPublished({disabled:busy()||state.settingsDirty})}${window.SavvyLiveRounds.renderForecast({disabled:busy()||state.settingsDirty})}<details class="panel separated-panel live-secondary-panel"><summary>Forecast confidence, coverage &amp; assumptions</summary>${confidence()}</details><details id="follow-source-panel" class="panel separated-panel live-secondary-panel"${state.sourceOpen?' open':''}><summary>Update from the live tournament URL</summary>${sourceControls()}</details><details class="panel separated-panel live-secondary-panel"><summary>Tournament settings · ${esc(t.name)} · ${esc(t.section)}</summary>${setupForm(false)}</details><details class="panel separated-panel live-secondary-panel"><summary>Readiness &amp; advanced forecast options</summary>${readiness()}${inferencePanel()}</details>`:state.newOpen || (!t.tracking && !t.players?.length) ? `<section class="panel"><div class="panel-header"><h2>Start following an event</h2></div>${setupForm(true)}</section>` : `<section class="panel"><div class="panel-header"><div><h2>${esc(t.name || 'Set up your event')}</h2><p>You can save the event with the roster, opponent and rule details still unknown.</p></div></div>${setupForm(false)}</section>${!t.players?.length?sourceControls()+pendingPreview:''}${focusForecast()}${confidence()}${inferencePanel()}${readiness()}${t.players?.length?sourceControls()+pendingPreview:''}`}
      <p class="field-help separated-panel">Historical sample replay remains available for testing. Your live tournament uses its own settings, roster and published results.</p></div>`;
  }

  function bind() {
    const root = document.querySelector('#follow-workspace');
    if (!root) return;
    root.addEventListener('input', event => {
      const target = event.target;
      if (target.id === 'follow-check-url') {
        state.sourceDraft = target.value; state.sourceKind = null;
        const select = document.querySelector('#follow-source-kind');
        if (select) select.value = sourceSelection().reportType;
      }
      if (target.id === 'follow-source-section') state.sourceSection = target.value;
      if (target.id === 'follow-source-round') state.sourceRound = target.value;
      if (target.id === 'follow-paste') state.pasteDraft = target.value;
      if (target.closest?.('#follow-settings')) {state.draft=readForm(target.closest('#follow-settings'));state.settingsDirty=true;invalidateInference();}
      if (target.closest?.('#follow-new')) state.newDraft = readForm(target.closest('#follow-new'));
    });
    root.addEventListener('change', event => {
      const target = event.target;
      if (busy()) return;
      if(target.id==='follow-focus-player'){
        if(window.SavvyLiveRounds?.hasUnsavedChanges?.()){state.error='Save or discard your entered results before changing the forecast player.';redraw();return;}
        const focusPlayerId=target.value;
        void operate(async()=>{const data=await hooks.request('/api/follow/settings',{method:'PUT',body:{focusPlayerId}});if(state.draft)state.draft.focusPlayerId=focusPlayerId;state.statusKey=null;hooks.acceptState(data);hooks.toast?.('Forecast player saved. Updating possible opponents.');});
        return;
      }
      if (target.id === 'follow-source-kind') {state.sourceKind = target.value;if(target.value === 'registration')state.sourceRound='';redraw();}
      if (target.closest?.('#follow-settings')) {state.draft=readForm(target.closest('#follow-settings'));state.settingsDirty=true;invalidateInference();}
      if (target.closest?.('#follow-new')) state.newDraft = readForm(target.closest('#follow-new'));
      if (['profile','colorPolicy','strictColors'].includes(target.name) && target.closest?.('[data-follow-form]')) redraw();
      if (['follow-auto-check','follow-live-updates'].includes(target.id)) { state.autoCheck = target.checked; syncTimer(); }
      if (target.id === 'follow-file') void upload(target.files?.[0]);
    });
    root.addEventListener('submit', event => {
      const form = event.target;
      event.preventDefault();
      if (busy() || !form.reportValidity()) return;
      if (form.id === 'follow-source-form') { state.sourceDraft = String(new FormData(form).get('url') || '').trim(); void checkSource(); return; }
      if (form.id === 'follow-paste-form') {
        state.pasteDraft = String(new FormData(form).get('text') || '');
        void operate(async () => { state.preview = await hooks.request('/api/follow/preview', { method: 'POST', body: { text: state.pasteDraft, filename: 'standings.csv', section: tournament().section || undefined } }); });
        return;
      }
      if (!form.dataset.followForm) return;
      if (window.SavvyLiveRounds?.hasUnsavedChanges?.()) {state.error='Save or discard your entered game results before changing tournament settings.';redraw();return;}
      let body; try { body = readForm(form,true); } catch(error) { state.error=error.message;hooks.toast?.(error.message,true);redraw();return; } const create = form.dataset.followForm === 'new';
      if (!create) state.draft = body;
      else state.newDraft = body;
      void operate(async () => {
        const data = await hooks.request(create ? '/api/follow/new' : '/api/follow/settings', { method: create ? 'POST' : 'PUT', body });
        state.draft = null; state.statusKey = null; state.newOpen = false; state.sourceDraft = ''; state.settingsDirty=false;
        if (create) { state.preview = null; state.autoCheck = null; state.newDraft = null; state.pasteDraft = ''; state.sourceKind=null;state.sourceSection=null;state.sourceRound=null;state.checkedAt = null; stopTimer(); }
        invalidateInference();hooks.acceptState(data);
        hooks.toast?.(create ? 'Following this event. Add published standings when they appear.' : 'Known tournament details saved.');
      });
    });
    root.addEventListener('click', event => {
      const button = event.target.closest('[data-follow-action]');
      if (!button || button.disabled || busy()) return;
      const action = button.dataset.followAction;
      if (action === 'open-source') {state.sourceOpen=true;redraw();const source=document.querySelector('#follow-check-url');source?.focus?.();source?.scrollIntoView?.({block:'center',behavior:'smooth'});return;}
      if(action==='show-forecast'){const panel=document.querySelector('#follow-next-forecast');panel?.setAttribute?.('tabindex','-1');panel?.focus?.({preventScroll:true});panel?.scrollIntoView?.({block:'start',behavior:'smooth'});return;}
      if(action==='check-live-now'){void checkSource(true);return;}
      if(action==='enable-pending-forecast'){
        if(state.settingsDirty||window.SavvyLiveRounds?.hasUnsavedChanges?.()){state.error='Save or discard your edits before changing forecast assumptions.';redraw();return;}
        void operate(async()=>{const data=await hooks.request('/api/follow/settings',{method:'PUT',body:{forecastSettings:{...(tournament().forecastSettings||{}),includeMissingResults:true}}});state.draft=null;state.statusKey=null;hooks.acceptState(data);});return;
      }
      if(action==='follow-latest'){
        if(state.settingsDirty||window.SavvyLiveRounds?.hasUnsavedChanges?.()){state.error='Save or discard your edits before changing the live source cutoff.';redraw();return;}
        const url=new URL(tracking().sourceUrl);url.searchParams.delete('round');
        void operate(async()=>{const data=await hooks.request('/api/follow/settings',{method:'PUT',body:{sourceUrl:url.href,sourceRound:''}});state.sourceDraft=url.href;state.sourceRound='';state.statusKey=null;hooks.acceptState(data);}).then(()=>{if(tracking().sourceUrl===url.href)void checkSource(true);});
        return;
      }
      if (action === 'inference-compare') {
        if(state.settingsDirty||app().stale||tournament().managed?.enabled||(tournament().players?.length||0)<2) return;
        const snapshot=inferenceKey();
        void operate(async()=>{
          state.inferencePreview=null;state.inferenceKey=null;
          const result=await hooks.request('/api/inference',{method:'POST',body:{}});
          if(snapshot!==inferenceKey()||state.settingsDirty) throw new Error('The event changed during comparison. Compare the current published pairings again.');
          state.inferencePreview=result;state.inferenceKey=snapshot;
        });
      }
      if (action === 'inference-apply') {
        if(state.settingsDirty||app().stale||tournament().managed?.enabled||state.inferenceKey!==inferenceKey()) {state.inferencePreview=null;state.inferenceKey=null;redraw();return;}
        const candidate=(state.inferencePreview?.candidates||[]).find(item=>String(item.id)===String(button.dataset.candidateId));
        if(!candidate||['blocked','unassessed'].includes(candidate.status)||!state.inferencePreview?.previewId) return;
        const previewId=state.inferencePreview.previewId;
        void operate(async()=>{
          const data=await hooks.request('/api/inference/apply',{method:'POST',body:{previewId,candidateId:candidate.id}});
          invalidateInference();hooks.acceptState(data);
          state.draft=null;state.statusKey=null;state.inferenceApplied={id:candidate.id,key:inferenceKey()};
          hooks.toast?.('Inferred hypothesis selected for the next forecast. It is not confirmed event rules.');
        });
      }      if (action === 'analyze-confidence') {
        if(app().stale||state.settingsDirty||app().analysisPending) return;
        if(hooks.refreshForecast){hooks.refreshForecast();return;}
        void operate(async()=>{const current=app();const data=await hooks.request('/api/confidence',{method:'POST',body:{forecastSettings:tournament().forecastSettings,targetRound:roundSummary().targetRound,expectedWorkspaceHash:current.workspaceHash,inputHash:current.forecast?.inputHash,rulesHash:current.forecast?.rulesHash}});hooks.acceptConfidence?.(data);});
      }      if (action === 'new') {
        if(window.SavvyLiveRounds?.hasUnsavedChanges?.()){state.error='Save or discard your entered game results before following another event.';redraw();return;}
        state.newOpen = true; state.error = ''; redraw();
      }
      if (action === 'cancel-new') { state.newOpen = false; redraw(); }
      if (action === 'review-update') {redraw();const heading=document.querySelector('#follow-preview-title');heading?.focus?.({preventScroll:true});heading?.scrollIntoView?.({block:'start',behavior:'smooth'});return;}
      if (action === 'discard') { state.preview = null; state.backgroundMessage = ''; redraw(); }
      if (action === 'apply' && state.preview) {
        if(window.SavvyLiveRounds?.hasUnsavedChanges?.()){state.error='Save or discard your entered game results before applying a source update.';redraw();return;}
        const previewId = state.preview.previewId;
        void operate(async () => {
          const data = await hooks.request('/api/follow/apply', { method: 'POST', body: { previewId } });
          state.preview = null; state.backgroundMessage = ''; state.statusKey = null;
          window.SavvyLiveRounds?.afterImport?.(data.tournament);
          invalidateInference();hooks.acceptState(data);
          hooks.toast?.(`Reviewed standings applied. ${roundProgress(roundSummary(data.tournament,data.roundSummary))}. ${roundSummary(data.tournament,data.roundSummary).targetRound==null?'':'The forecast is updating automatically.'}`);
        });
      }
    });
  }

  async function ensureLoaded() {
    if (app().view !== 'follow') { stopTimer(); return; }
    syncTimer();
    if (offline() || state.statusPending || app().followStatus) return;
    const current = key();
    if (state.statusKey === current) return;
    state.statusKey = current;
    state.statusPending = true;
    try { state.status = await hooks.request('/api/follow/status'); }
    catch (error) { state.error = error.message || 'The follow status could not be checked.'; }
    finally { state.statusPending = false; if (app().view === 'follow') redraw(); }
  }

  window.addEventListener?.('hashchange', () => { if (window.location?.hash !== '#follow') stopTimer(); });
  window.SavvyFollow = { configure(configuration) { hooks = configuration; }, render, bind, ensureLoaded, onViewChange(view) { if (view !== 'follow') stopTimer(); } };
})();
