'use strict';

// Reusable player identity context. Derived display facts never change names/data.
(() => {
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const awards={W:1,L:0,D:.5,ADJOURNED:.5,BYE:1,HBYE:.5,ZERO:0,FORFEIT_WIN:1,FORFEIT_LOSS:0,UNPLAYED:0};
  const played=new Set(['W','D','L','ADJOURNED']);
  let hooks={},cache=new WeakMap();
  function context(t){
    if(!t||typeof t!=='object')return {byId:new Map(),byName:new Map(),horizon:0};
    if(cache.has(t))return cache.get(t);
    const byId=new Map(),byName=new Map();let horizon=Math.max(Number(t.completedRounds||0),Number(t.latestRound||0));
    for(const p of t.players||[]){byId.set(String(p.id),p);const same=byName.get(p.name)||[];same.push(p);byName.set(p.name,same);for(const r of p.results||[])horizon=Math.max(horizon,Number(r.round)||0);}
    const value={byId,byName,horizon};cache.set(t,value);return value;
  }
  function resolve(value,t){
    const c=context(t),id=typeof value==='object'?value?.id??value?.playerId:value;
    const display=typeof value==='object'?value?.name:String(value??'');
    const byName=c.byName.get(display)||[];
    const player=c.byId.get(String(id))||(byName.length===1?byName[0]:null)||(value&&typeof value==='object'&&Array.isArray(value.results)?value:null);
    return {player,name:(typeof value==='object'?value?.name:null)||player?.name||display||String(id??'Unknown player')};
  }
  function facts(value,t,options={}){
    const {player,name}=resolve(value,t);
    if(!player)return {name,points:null,dueColor:null,dueReason:'unknown',pointsComplete:false,pendingRounds:[],missingRounds:[],unknownColorRounds:[]};
    const app=hooks.getAppState?.();
    if(options.throughRound==null&&app?.tournament===t&&app.playerFacts?.[String(player.id)])return app.playerFacts[String(player.id)];
    const horizon=options.throughRound==null?context(t).horizon:Number(options.throughRound);
    const rows=(player.results||[]).filter(r=>Number(r.round)<=horizon).sort((a,b)=>Number(a.round)-Number(b.round));
    const pendingRounds=[],missingRounds=[],unknownColorRounds=[],duplicateRounds=[],provisionalRounds=[],history=[];
    const seen=new Set();let points=Number(player.initialScore||0),unknown=false;
    for(const row of rows){
      const round=Number(row.round);if(seen.has(round)){duplicateRounds.push(round);continue;}seen.add(round);
      if(row.result==='UNPLAYED')pendingRounds.push(round);
      else if(Object.hasOwn(awards,row.result))points+=Number(row.points??awards[row.result]);
      else unknown=true;
      if(row.result==='ADJOURNED')provisionalRounds.push(round);
      if(played.has(row.result)&&row.played!==false){if(['W','B'].includes(row.color))history.push(row.color);else unknownColorRounds.push(round);}
    }
    const until=Math.min(horizon,Number(player.withdrawnAfterRound??horizon));
    for(let round=Number(player.entryRound||1);round<=until;round++)if(!seen.has(round))missingRounds.push(round);
    const colorBalance=history.filter(c=>c==='W').length-history.filter(c=>c==='B').length;
    const incomplete=missingRounds.length||unknownColorRounds.length||duplicateRounds.length||unknown;
    const dueReason=incomplete?'unknown':colorBalance?'equalization':history.length?'alternation':'none';
    const dueColor=dueReason==='unknown'||dueReason==='none'?null:colorBalance?(colorBalance>0?'B':'W'):(history.at(-1)==='W'?'B':'W');
    return {playerId:String(player.id),name:player.name,throughRound:horizon,points:duplicateRounds.length||unknown?null:points,pointsComplete:!unknown&&!pendingRounds.length&&!missingRounds.length&&!duplicateRounds.length&&!provisionalRounds.length,dueColor,dueReason,colorBalance:incomplete?null:colorBalance,colorHistory:history.join(''),pendingRounds,missingRounds,unknownColorRounds,duplicateRounds,provisionalRounds,partial:Boolean(incomplete||pendingRounds.length||provisionalRounds.length||unknown)};
  }
  function points(value){if(value==null)return '?';const n=Number(value);if(!Number.isFinite(n))return '?';return Number.isInteger(n)?String(n):n%1===.5?`${Math.floor(n)||''}½`:String(Math.round(n*1000)/1000);}
  const due=f=>f.dueColor|| (f.dueReason==='none'?'—':'?');
  function summary(value,t,options={}){const f=facts(value,t,options);return `${options.throughRound!=null?`R${options.throughRound} · `:''}${f.points==null?'?':points(f.points)} pts${f.pointsComplete===false?'*':''} · due ${due(f)}`;}
  function plain(value,t,options={}){return `${resolve(value,t).name} · ${summary(value,t,options)}`;}
  function meta(value,t,options={}){
    const f=facts(value,t,options),color=f.dueColor==='W'?'White':f.dueColor==='B'?'Black':f.dueReason==='none'?'No preference':'Unknown';
    const notes=[`Known recorded score through round ${f.throughRound??'?'}`,f.pendingRounds?.length?`${f.pendingRounds.length} result(s) pending`:'',f.missingRounds?.length?`${f.missingRounds.length} round record(s) missing`:'',f.unknownColorRounds?.length?'Played color history is incomplete':'',f.provisionalRounds?.length?'Adjourned-game half points are provisional':''].filter(Boolean).join('; ');
    return `<span class="player-facts" title="${esc(notes)}"><span class="player-points">${options.throughRound!=null?`R${esc(options.throughRound)} · `:''}${f.points==null?'?':esc(points(f.points))} pts${f.pointsComplete===false?'*':''}</span><span class="player-due" title="${esc(`Due ${color}; preference from recorded played colors, not a guaranteed allocation`)}">due ${esc(due(f))}</span></span>`;
  }
  function html(value,t,options={}){return `<span class="player-reference"><span class="player-reference-name">${esc(resolve(value,t).name)}</span> ${meta(value,t,options)}</span>`;}
  function message(text,t,options={}){
    const input=String(text??''),names=[...context(t).byName.keys()].filter(Boolean).sort((a,b)=>b.length-a.length);
    if(!names.length)return esc(input);
    const pattern=new RegExp(names.map(name=>name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'g');
    let output='',cursor=0;for(const match of input.matchAll(pattern)){const end=match.index+match[0].length;if(/[\p{L}\p{N}_]/u.test(input[match.index-1]||'')||/[\p{L}\p{N}_]/u.test(input[end]||''))continue;output+=esc(input.slice(cursor,match.index))+html({name:match[0]},t,options);cursor=end;}return output+esc(input.slice(cursor));
  }
  window.SavvyPlayerFacts={configure(value){hooks=value||{};},beginRender(){cache=new WeakMap();},facts,points,summary,plain,meta,html,message};
})();
