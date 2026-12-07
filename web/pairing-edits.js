'use strict';

// Correct observed external pairings, independently of next-round restrictions.
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const regular = code => ['W','D','L','ADJOURNED'].includes(code);
  const inverse = code => ({W:'L',L:'W',D:'D',ADJOURNED:'ADJOURNED',FORFEIT_WIN:'FORFEIT_LOSS',FORFEIT_LOSS:'FORFEIT_WIN',DOUBLE_FORFEIT:'DOUBLE_FORFEIT',UNPLAYED:'UNPLAYED'})[code] || 'UNPLAYED';
  const outcomes = [['UNPLAYED','Unknown / unplayed'],['W','White wins'],['D','Draw'],['L','Black wins'],['ADJOURNED','Adjourned · ½ for pairing'],['FORFEIT_WIN','White wins by forfeit'],['FORFEIT_LOSS','Black wins by forfeit'],['DOUBLE_FORFEIT','Both forfeit']];
  const byeOutcomes = [['HBYE','Requested half-point bye'],['BYE','Pairing-allocated bye'],['ZERO','Zero-point bye / absence'],['UNPLAYED','Unassigned / unknown']];
  const local = {draft:null,baseKey:'',selectedRound:1,preview:null,reviewed:false,busy:false,error:'',open:false};
  let hooks;
  const app = () => hooks?.getAppState() || {};
  const tournament = () => app().tournament || {};
  const factOptions = options => ({throughRound:Math.max(0,Number(local.draft?.round ?? local.selectedRound)-1),...options});
  const playerText = (player, options={}) => window.SavvyPlayerFacts?.plain(player,tournament(),factOptions(options)) ?? String(typeof player==='object' ? player?.name ?? player?.id ?? '' : player ?? '');
  const playerName = (player, options={}) => window.SavvyPlayerFacts?.html(player,tournament(),factOptions(options)) ?? esc(playerText(player,options));
  const playerMessage = text => window.SavvyPlayerFacts?.message(text,tournament(),factOptions({})) ?? esc(text);
  const key = () => JSON.stringify(tournament());
  const locked = () => local.busy || app().busy || app().offline;
  const stale = () => local.baseKey !== key();
  const redraw = () => hooks?.renderApp();
  const players = () => tournament().players || [];

  function seed(round) {
    const t = tournament(), byId = new Map(players().map(p => [String(p.id),p]));
    const boards = [], byes = [], seen = new Set();
    for (const player of players()) {
      for (const record of player.results || []) {
        if (Number(record.round) !== round) continue;
        const opponent = byId.get(String(record.opponentId || ''));
        if (!record.opponentId && ['BYE','HBYE','ZERO','UNPLAYED'].includes(record.result)) {
          byes.push({playerId:String(player.id),result:record.result,points:record.points ?? 1});
          continue;
        }
        const edge = [String(player.id),String(record.opponentId || '')].sort().join('\u0000');
        if (seen.has(edge)) continue;
        seen.add(edge);
        const other = (opponent?.results || []).find(r => Number(r.round) === round && String(r.opponentId) === String(player.id));
        const reversed = record.color === 'B' || other?.color === 'W';
        const double = record.result === 'FORFEIT_LOSS' && other?.result === 'FORFEIT_LOSS';
        const code = double ? 'DOUBLE_FORFEIT' : reversed ? inverse(record.result) : record.result;
        boards.push({whiteId:reversed ? String(opponent?.id || '') : String(player.id),blackId:reversed ? String(player.id) : String(opponent?.id || ''),result:code,played:regular(code) && record.played !== false,confirmedResult:false});
      }
    }
    local.draft = {round,reason:'',boards,byes,advanceCompletedRound:false};
    local.originalBoards = boards.map(b => ({...b}));
    local.selectedRound = round; local.baseKey = key(); local.preview = null; local.reviewed = false; local.error = '';local.dirty=false;
  }

  function invalidate() {
    local.dirty=true;
    local.preview = null; local.reviewed = false; local.error = '';
    const preview = document.querySelector('#pairing-edit-preview');
    if (preview) preview.hidden = true;
  }

  function playerOptions(selected) {
    return `<option value="">Select player</option>${players().map(p => `<option value="${esc(p.id)}"${String(p.id) === String(selected) ? ' selected' : ''}>${esc(playerText(p))} · #${esc(p.id)}</option>`).join('')}`;
  }

  function describe(record) {
    if (!record) return 'No round record';
    const opponent = players().find(p => String(p.id) === String(record.opponentId));
    return `${record.result}${record.opponentId ? ` vs ${playerText(opponent || record.opponentId,{throughRound:Math.max(0,Number(record.round ?? local.draft?.round ?? local.selectedRound)-1)})}` : ''}${record.color ? ` · ${record.color === 'W' ? 'White' : 'Black'}` : ''}`;
  }

  function previewMarkup() {
    if (!local.preview) return '';
    const summary = local.preview.summary || {}, disabled = locked() || stale() || (summary.requiresOutcomeReview && !local.reviewed);
    return `<section id="pairing-edit-preview" class="notice source-notice" aria-live="polite"><h3>Review round ${esc(summary.round)} correction</h3><p>${esc(summary.changedPlayers)} player records change. Recorded-round boundary: ${esc(summary.previousCompletedRounds)} → ${esc(summary.proposedCompletedRounds)}.</p>${(summary.warnings || []).map(w => `<p>${playerMessage(w)}</p>`).join('')}${summary.changes?.length ? `<ul class="issue-list">${summary.changes.map(c => `<li><strong>${playerName({id:c.playerId,name:c.name})}</strong>: ${esc((c.previous || []).map(describe).join('; ') || 'No round record')} → ${esc(describe(c.proposed))}</li>`).join('')}</ul>` : '<p>No assignment or result changes.</p>'}${summary.cancelledRequests?.length ? `<ul class="issue-list">${summary.cancelledRequests.map(c => `<li><strong>${playerName({id:c.playerId,name:c.name})}</strong>: cancel the round ${esc(c.round)} request for ${esc(c.previousRequest?.points)} points; the reviewed assignment is ${esc(describe(c.actualAssignment))}.</li>`).join('')}</ul>` : ''}${summary.requiresOutcomeReview ? `<label class="toggle-inline"><input id="pairing-edit-reviewed" type="checkbox"${local.reviewed ? ' checked' : ''}${locked() ? ' disabled' : ''}> I reviewed the previous outcomes and bye requests being changed or removed.</label>` : ''}<div class="action-row separated-panel"><button class="primary" data-pairing-edit-action="apply"${disabled ? ' disabled' : ''}>Apply reviewed correction</button><button class="secondary" data-pairing-edit-action="discard"${locked() ? ' disabled' : ''}>Discard preview</button></div></section>`;
  }

  function render() {
    const t = tournament();
    if (!players().length || t.managed?.enabled) return '';
    if (!local.draft) seed(Math.max(1,Number(t.completedRounds || 0),...(players().flatMap(p=>(p.results||[]).map(r=>Number(r.round))).filter(round=>round<=Number(t.completedRounds||0)+1))));
    const d = local.draft, disabled = locked() ? ' disabled' : '';
    return `<section id="pairing-edit-workspace" class="panel"><details class="panel-body"${local.open ? ' open' : ''}><summary><strong>Update published pairings &amp; results</strong></summary><p>Enter confirmed results as games finish. The latest published round is loaded first. Keep unfinished games Unknown, review the update, and apply it before recalculating a forecast. You can also correct an announced pairing here.</p>${app().offline ? '<p class="notice danger">Reconnect before editing published pairings.</p>' : ''}${stale() ? '<p class="notice danger">The workspace changed. Load the round again before preparing a correction.</p>' : ''}${local.error ? `<p class="notice danger" role="alert">${playerMessage(local.error)}</p>` : ''}<div class="field-row"><div class="field"><label for="pairing-edit-round">Round to update</label><input id="pairing-edit-round" type="number" min="1" max="${esc(t.rounds || 50)}" value="${esc(local.selectedRound)}"${disabled}></div><div class="field"><span class="field-label">Load its current records</span><button class="secondary" data-pairing-edit-action="load"${disabled}>Load round</button></div></div><p class="editor-note"><strong>Editing round ${esc(d.round)}.</strong> This replaces all its recorded assignments. Keep every unchanged board and bye in this list. Other rounds and next-round restrictions are preserved. Contradictory bye requests for this round will be listed for cancellation.</p><div class="table-scroll"><table><thead><tr><th>White</th><th>Black</th><th>Outcome</th><th>Played</th><th></th></tr></thead><tbody>${d.boards.map((b,i) => `<tr><td><select data-edit-board="${i}" data-edit-field="whiteId" aria-label="Board ${i+1} White"${disabled}>${playerOptions(b.whiteId)}</select></td><td><select data-edit-board="${i}" data-edit-field="blackId" aria-label="Board ${i+1} Black"${disabled}>${playerOptions(b.blackId)}</select></td><td><select data-edit-board="${i}" data-edit-field="result" aria-label="Board ${i+1} outcome"${disabled}>${outcomes.map(([code,label]) => `<option value="${code}"${b.result === code ? ' selected' : ''}>${label}</option>`).join('')}</select></td><td><input type="checkbox" data-edit-board="${i}" data-edit-field="played" aria-label="Board ${i+1} counts as played"${b.played ? ' checked' : ''}${locked() || !regular(b.result) ? ' disabled' : ''}></td><td><button class="secondary small" data-pairing-edit-action="remove-board" data-row="${i}" aria-label="Remove board ${i+1}"${disabled}>Remove</button></td></tr>`).join('')}</tbody></table></div><button class="secondary small" data-pairing-edit-action="add-board"${disabled}>Add board</button><h3 class="separated-panel">Byes and unassigned players</h3>${d.byes.map((b,i) => `<div class="field-row separated-panel"><div class="field"><label for="pairing-edit-bye-${i}">Player</label><select id="pairing-edit-bye-${i}" data-edit-bye="${i}" data-edit-field="playerId"${disabled}>${playerOptions(b.playerId)}</select></div><div class="field"><label for="pairing-edit-bye-result-${i}">Outcome</label><select id="pairing-edit-bye-result-${i}" data-edit-bye="${i}" data-edit-field="result"${disabled}>${byeOutcomes.map(([code,label]) => `<option value="${code}"${b.result === code ? ' selected' : ''}>${label}</option>`).join('')}</select></div>${b.result === 'BYE' ? `<div class="field"><label for="pairing-edit-bye-points-${i}">Allocated bye points</label><input id="pairing-edit-bye-points-${i}" data-edit-bye="${i}" data-edit-field="points" type="number" min="0" max="1" step="0.5" value="${esc(b.points ?? 1)}"${disabled}></div>` : ''}<button class="secondary small" data-pairing-edit-action="remove-bye" data-row="${i}"${disabled}>Remove bye</button></div>`).join('')}<button class="secondary small" data-pairing-edit-action="add-bye"${disabled}>Add bye or unassigned player</button><div class="field separated-panel"><label for="pairing-edit-reason">Result source or correction reason</label><textarea id="pairing-edit-reason" rows="2" maxlength="500" placeholder="For example: result reported by the players or posted by the director"${disabled}>${esc(d.reason)}</textarea></div>${d.round === Number(t.completedRounds || 0)+1 ? `<label class="toggle-inline separated-panel"><input id="pairing-edit-complete" type="checkbox"${d.advanceCompletedRound ? ' checked' : ''}${disabled}> Mark round ${esc(d.round)} complete after every participant has a reviewed outcome.</label>` : ''}<p class="field-help">Changing opponents resets that board's outcome to Unknown. Select a new outcome only after checking the result for the corrected pairing. Assigned colors on an unfinished board do not count as played color history.</p><div class="action-row separated-panel"><button class="primary" data-pairing-edit-action="preview"${locked() || stale() ? ' disabled' : ''}>Review result update</button></div>${previewMarkup()}</details></section>`;
  }

  async function operate(task) {
    if (locked()) return;
    local.busy = true; local.error = ''; redraw();
    try { await task(); }
    catch (error) { local.error = error.message || 'The correction could not be completed.'; }
    finally { local.busy = false; redraw(); }
  }

  function bind() {
    const root = document.querySelector('#pairing-edit-workspace');
    if (!root) return;
    root.addEventListener('toggle', event => { if (event.target.tagName === 'DETAILS') local.open = event.target.open; }, true);
    root.addEventListener('input', event => {
      if (locked()) return;
      const target = event.target;
      if (target.id === 'pairing-edit-reason') { local.draft.reason = target.value; invalidate(); }
      if (target.id === 'pairing-edit-round') { local.selectedRound = Number(target.value); }
    });
    root.addEventListener('change', event => {
      if (locked()) return;
      const target = event.target, {editBoard,editBye,editField} = target.dataset || {};
      if (target.id === 'pairing-edit-reviewed') { local.reviewed = target.checked; redraw(); return; }
      if (target.id === 'pairing-edit-complete') { invalidate(); local.draft.advanceCompletedRound = target.checked; redraw(); return; }
      if (editBoard != null) {
        const board = local.draft.boards[Number(editBoard)]; if (!board) return;
        invalidate(); board[editField] = editField === 'played' ? target.checked : target.value;
        if (['whiteId','blackId'].includes(editField)) {
          const original = (local.originalBoards || []).find(b => b.whiteId === board.whiteId && b.blackId === board.blackId || b.whiteId === board.blackId && b.blackId === board.whiteId);
          board.result = original ? original.whiteId === board.whiteId ? original.result : inverse(original.result) : 'UNPLAYED';
          board.played = original ? original.played : false;
          board.confirmedResult = false;
        } else if (editField === 'result') {
          board.played = regular(board.result); board.confirmedResult = board.result !== 'UNPLAYED';
        }
        redraw();
      } else if (editBye != null) {
        const bye = local.draft.byes[Number(editBye)]; if (!bye) return;
        invalidate(); bye[editField] = editField === 'points' ? Number(target.value) : target.value; redraw();
      }
    });
    root.addEventListener('click', event => {
      const button = event.target.closest('[data-pairing-edit-action]');
      if (!button || button.disabled || locked()) return;
      const action = button.dataset.pairingEditAction;
      if (action === 'load') {
        if (!Number.isInteger(local.selectedRound) || local.selectedRound < 1 || local.selectedRound > Number(tournament().rounds || 50)) { local.error = 'Choose a round in this tournament.'; redraw(); return; }
        seed(local.selectedRound); redraw();
      } else if (action === 'add-board') { invalidate(); local.draft.boards.push({whiteId:'',blackId:'',result:'UNPLAYED',played:false,confirmedResult:false}); redraw(); }
      else if (action === 'remove-board') { invalidate(); local.draft.boards.splice(Number(button.dataset.row),1); redraw(); }
      else if (action === 'add-bye') { invalidate(); local.draft.byes.push({playerId:'',result:'HBYE',points:.5}); redraw(); }
      else if (action === 'remove-bye') { invalidate(); local.draft.byes.splice(Number(button.dataset.row),1); redraw(); }
      else if (action === 'discard') { local.preview = null; local.reviewed = false; redraw(); }
      else if (action === 'preview') {
        if (stale()) { local.error = 'Load the round again after workspace changes.'; redraw(); return; }
        void operate(async () => {
          local.preview = await hooks.request('/api/pairings/edit/preview',{method:'POST',body:JSON.parse(JSON.stringify(local.draft))});
          local.reviewed = false;
        });
      } else if (action === 'apply') {
        if (!local.preview || stale() || local.preview.summary?.requiresOutcomeReview && !local.reviewed) return;
        const previewId = local.preview.previewId, confirmOutcomeReview = local.reviewed;
        void operate(async () => {
          const response = await hooks.request('/api/pairings/edit/apply',{method:'POST',body:{previewId,confirmOutcomeReview}});
          local.preview = null; local.draft = null; hooks.acceptState(response); hooks.toast?.('Published pairing correction applied.');
        });
      }
    });
  }
  function openRound(round) {
    if(tournament().managed?.enabled||app().offline)return false;
    if(!Number.isInteger(Number(round))||Number(round)<1||Number(round)>Number(tournament().rounds||50))return false;
    if(local.draft&&local.dirty&&(Number(local.draft.round)!==Number(round)||stale())){hooks.toast?.('Finish or reload the open correction before changing rounds.',true);return false;}
    if(!local.draft||Number(local.draft.round)!==Number(round)||stale())seed(Number(round));
    local.open=true;return true;
  }
  window.SavvyPairingEdits = {configure(configuration) {hooks = configuration;},render,bind,openRound};
})();
