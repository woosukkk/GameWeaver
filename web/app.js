const membersEl = document.querySelector('#members');
const form = document.querySelector('#planner-form');
const errorEl = document.querySelector('#error');
const authEl = document.querySelector('#auth');
const workspaceEl = document.querySelector('#workspace');
let lastInput = null;
let currentPlanId = null;
let currentProjectKey = null;
let currentPlan = null;
let scopeRequestId = 0;
let scopeApplying = false;

const defaults = [
  {name:'민수',skills:'Unity:4, Programming:4, AI:2, Git:3',preferred:'Gameplay Programmer',avoid:'UI',hours:12,learning:'Enemy AI'},
  {name:'지수',skills:'Unity:3, UI:5, Game Design:4, Art:3',preferred:'UI Designer',avoid:'',hours:10,learning:'Progression'}
];

function memberCard(data={}) {
  const values={name:data.name||'',skills:data.skills||'',hours:data.hours||10,preferred:data.preferred||'',avoid:data.avoid||'',learning:data.learning||'',experience:data.experience||'',projects:data.projects||''};
  const el=document.createElement('article');
  el.className='member';
  el.innerHTML='<h3>팀원</h3><button class="remove" type="button" aria-label="팀원 삭제">삭제</button><div class="grid member-core"><label>이름<input data-k="name" required></label><label>역할로 채우기<select data-k="role"><option value="">직접 입력</option><option value="programmer">프로그래머</option><option value="designer">기획</option><option value="artist">아티스트</option><option value="ui">UI 디자이너</option><option value="tester">테스트·만능</option></select></label><label>기술 스택 · 숙련도 <small>0–5</small><input data-k="skills" required placeholder="Unity:4, UI:3"></label><label>주당 가용 시간<input data-k="hours" type="number" min="1" max="80" required></label></div><details class="member-extra"><summary>역할·경험 추가</summary><div class="grid three"><label>선호 역할<input data-k="preferred" placeholder="Gameplay Programmer"></label><label>기피 역할<input data-k="avoid" placeholder="UI"></label><label>학습 관심 분야<input data-k="learning" placeholder="Enemy AI"></label><label>게임 개발 경험<input data-k="experience" placeholder="Unity 2D 프로젝트 1회"></label><label>관련 프로젝트<input data-k="projects" placeholder="게임잼 액션 게임"></label></div></details>';
  Object.entries(values).forEach(([key,value])=>{el.querySelector(`[data-k="${key}"]`).value=value});
  el.querySelector('[data-k=role]').onchange=event=>applyRole(el,event.target.value);
  el.querySelector('.remove').onclick=()=>membersEl.children.length>2?el.remove():showError('팀원은 최소 2명이어야 합니다.');
  membersEl.append(el);
}

defaults.forEach(memberCard);
document.querySelector('#add-member').onclick=()=>membersEl.children.length<6?memberCard():showError('팀원은 최대 6명까지 입력할 수 있습니다.');
const list=value=>(value||'').split(',').map(v=>v.trim()).filter(Boolean);
const skills=value=>Object.fromEntries(list(value).map(item=>{const [name,level='3']=item.split(':');return [name.trim(),Math.max(0,Math.min(5,Number(level)||0))]}));

function input() {
  const fd=new FormData(form);
  return {project:{name:fd.get('name'),genre:fd.get('genre'),engine:fd.get('engine'),dimension:fd.get('dimension'),platform:fd.get('platform'),duration_weeks:Number(fd.get('duration')),deadline:fd.get('deadline'),goal:fd.get('goal'),content_scale:fd.get('contentScale'),reference_games:list(fd.get('references')),mandatory_features:list(fd.get('features')),excluded_features:list(fd.get('excluded')),completed_features:list(fd.get('completed')),available_assets:list(fd.get('assets')),constraints:list(fd.get('constraints')),description:fd.get('description'),use_ai:fd.get('useAi')==='on',ai_coding:fd.get('aiCoding')==='on'},members:[...membersEl.children].map((el,i)=>({id:`member_${String(i+1).padStart(2,'0')}`,name:el.querySelector('[data-k=name]').value,skills:skills(el.querySelector('[data-k=skills]').value),preferred_roles:list(el.querySelector('[data-k=preferred]').value),avoid_roles:list(el.querySelector('[data-k=avoid]').value),available_hours_per_week:Number(el.querySelector('[data-k=hours]').value),learning_interests:list(el.querySelector('[data-k=learning]').value),experience:el.querySelector('[data-k=experience]').value,related_projects:list(el.querySelector('[data-k=projects]').value)}))};
}

// partial (chat drafts): null means "not known yet", so it never wipes what the form already has.
function fillForm(data,partial=false) {
  const project=data.project||{};
  const fields={name:project.name,genre:project.genre,engine:project.engine,dimension:project.dimension,platform:project.platform,duration:project.duration_weeks,deadline:project.deadline,goal:project.goal,contentScale:project.content_scale,references:project.reference_games,features:project.mandatory_features,excluded:project.excluded_features,completed:project.completed_features,assets:project.available_assets,constraints:project.constraints,description:project.description};
  Object.entries(fields).forEach(([name,value])=>{const field=form.elements.namedItem(name);if(field&&!(partial&&value==null))field.value=Array.isArray(value)?value.join(', '):(value??'')});
  if(!partial)form.elements.namedItem('useAi').checked=project.use_ai!==false;
  if(!partial||typeof project.ai_coding==='boolean')form.elements.namedItem('aiCoding').checked=project.ai_coding===true; // the chat asks this too
  if(!data.members?.length)return; // a partial intake draft keeps the cards already on screen
  const kept=partial?Object.fromEntries(input().members.map(member=>[member.name,member])):{}; // chat drafts don't carry these extra fields
  membersEl.replaceChildren();
  data.members.forEach(member=>{const old=kept[member.name]||{};memberCard({name:member.name,skills:Object.entries(member.skills||{}).map(([name,level])=>`${name}:${level}`).join(', '),hours:member.available_hours_per_week,preferred:(member.preferred_roles||[]).join(', '),avoid:(member.avoid_roles||old.avoid_roles||[]).join(', '),learning:(member.learning_interests||old.learning_interests||[]).join(', '),experience:member.experience??old.experience,projects:(member.related_projects||old.related_projects||[]).join(', ')})});
}

async function request(path,payload,method) {
  errorEl.textContent='';document.querySelector('#view-error').textContent='';
  const options={method:method||(payload?'POST':'GET')};
  if(payload){options.headers={'Content-Type':'application/json'};const csrf=document.cookie.split('; ').find(value=>value.startsWith('gameweaver_csrf='));if(csrf)options.headers['X-CSRF-Token']=decodeURIComponent(csrf.split('=').slice(1).join('='));options.body=JSON.stringify(payload)}
  if(options.method==='DELETE'){const csrf=document.cookie.split('; ').find(value=>value.startsWith('gameweaver_csrf='));options.headers={'X-CSRF-Token':csrf?decodeURIComponent(csrf.split('=').slice(1).join('=')):''}}
  const res=await fetch(path,options),data=await res.json();
  if(!res.ok) throw new Error(data.error||'요청에 실패했습니다.');
  return data;
}

// The form's error line lives in the design view; other views show errors under the plan title.
function showError(message){(workspaceEl.dataset.view&&workspaceEl.dataset.view!=='design'?document.querySelector('#view-error'):errorEl).textContent=message}
form.onsubmit=async event=>{event.preventDefault();await busy(form.querySelector('.primary'),async()=>{try{lastInput=input();render(await planRequest('/api/plan',lastInput));loadSaved()}catch(error){showError(error.message)}})};
document.querySelector('#refine').onclick=async event=>{const revision=document.querySelector('#revision').value.trim();if(!revision)return;await busy(event.currentTarget,async()=>{try{render(await planRequest('/api/refine',{input:lastInput,request:revision,parent_plan_id:currentPlanId}));loadSaved()}catch(error){showError(error.message)}})};

function taskCard(assignment,index,taskById,memberById,evidenceById) {
  const task=taskById[assignment.task_id],member=memberById[assignment.member_id];
  const skills=Object.entries(task.required_skills||{}).map(([name,level])=>`${name} ${level}/5`).join(',');
  const dependencies=(Array.isArray(task.dependencies)?task.dependencies:[]).map(id=>taskById[id]?.name).filter(Boolean);
  const sources=(Array.isArray(task.evidence_source_ids)?task.evidence_source_ids:[]).filter(id=>typeof id==='string').map(id=>evidenceById[id]?.title).filter(title=>typeof title==='string'&&title.trim());
  const completion=[['deliverables','산출물'],['acceptance_criteria','완료 기준']].map(([key,label])=>{const items=Array.isArray(task[key])?task[key].filter(item=>typeof item==='string'&&item.trim()):[];return `<p><b>${label}:</b> ${items.length?items.map(escapeHtml).join(' · '):'미등록'}</p>`}).join('');
  return `<article class="task" data-thread="${Object.keys(memberById).indexOf(assignment.member_id)%6}"><span class="task-num">${String(index+1).padStart(2,'0')}</span><div><h4>${escapeHtml(task.name)} <span class="badge">${escapeHtml(task.category)}</span></h4><p>${escapeHtml(member.name)} · ${escapeHtml(assignment.reason)}</p><p>요구 기술: ${escapeHtml(skills)}${dependencies.length?` · 선행: ${dependencies.map(escapeHtml).join(', ')}`:''}</p>${completion}${sources.length?`<p>계획 근거: ${sources.map(escapeHtml).join(' · ')}</p>`:''}</div><div class="task-score"><b>${assignment.match_score}</b><span>적합도</span></div></article>`;
}

function planMarkdown(data,input) {
  // Export only plan facts; member contact info and RAG excerpts stay out of shared files.
  const text=value=>String(value??'').replace(/\s+/g,' ').trim(),cell=value=>text(value).replace(/\|/g,'\\|')||'-';
  const memberName=Object.fromEntries((input.members||[]).map(member=>[member.id,member.name]));
  const taskById=Object.fromEntries(data.tasks.map(task=>[task.id,task]));
  const owner=Object.fromEntries(data.assignments.map(item=>[item.task_id,memberName[item.member_id]]));
  const schedule=Object.fromEntries((data.schedule||[]).map(item=>[item.task_id,item]));
  const startWeek=task=>schedule[task.id]?Math.floor(schedule[task.id].start_week)+1:null;
  const ordered=[...data.tasks].sort((a,b)=>(schedule[a.id]?.start_week??99)-(schedule[b.id]?.start_week??99));
  const list=value=>Array.isArray(value)?value.filter(item=>typeof item==='string'&&item.trim()).map(text):[];
  const analysis=data.project_analysis||{},errors=list(data.validation?.errors);
  const lines=[`# ${text(analysis.name)} 실행 계획`,'',
    `- 장르·엔진: ${text(analysis.genre)} · ${text(analysis.engine)}`,
    `- 개발 기간: ${text(input.project?.duration_weeks)}주 · 팀원 ${data.member_workload?.length||0}명`,
    `- 계획 버전: v${data.version||1} · ${statusLabel(data.status)}`,
    `- 검증: ${data.validation?.valid?'통과':'확인 필요'}`,...errors.map(error=>`  - ${error}`),'',
    '## 이번 주 시작할 작업',''];
  const thisWeek=ordered.filter(task=>startWeek(task)===1);
  lines.push(...(thisWeek.length?thisWeek.map(task=>`- [ ] ${text(task.name)} (${text(owner[task.id])}, ${task.estimated_hours}시간)`):['- 없음']),'',
    '## 전체 업무','','| # | 업무 | 담당 | 예상 | 시작 | 선행 작업 |','| --- | --- | --- | ---: | --- | --- |');
  ordered.forEach((task,index)=>{const deps=(task.dependencies||[]).map(id=>taskById[id]?.name).filter(Boolean);lines.push(`| ${index+1} | ${cell(task.name)} | ${cell(owner[task.id])} | ${task.estimated_hours}h | ${startWeek(task)?`${startWeek(task)}주차`:'-'} | ${cell(deps.join(', '))} |`)});
  lines.push('','## 팀 작업량','',...(data.member_workload||[]).map(item=>`- ${text(memberName[item.member_id])}: ${item.assigned_hours} / ${item.available_hours}시간`),'','## 업무별 완료 기준');
  ordered.forEach(task=>{lines.push('',`### ${text(task.name)}`,'',...list(task.deliverables).map(item=>`- 산출물: ${item}`),...list(task.acceptance_criteria).map(item=>`- [ ] ${item}`))});
  return lines.join('\n')+'\n';
}

function scopeMarkup(report,applied=false) {
  const number=value=>typeof value==='number'&&Number.isFinite(value)?String(Math.round(value*10)/10):'—';
  const comparison=(label,values)=>{values=values||{};const validation=values.validation||{},errors=Array.isArray(validation.errors)?validation.errors.filter(value=>typeof value==='string'):[];return `<div><h4>${label}</h4><dl><div><dt>예상 공수</dt><dd>${number(values.total_hours)}시간</dd></div><div><dt>팀 가용 시간</dt><dd>${number(values.available_hours)}시간</dd></div><div><dt>초과 공수</dt><dd>${number(values.overload_hours)}시간</dd></div><div><dt>예상 종료</dt><dd>${number(values.end_week)}주</dd></div></dl><p class="${validation.valid===true&&!errors.length?'validation-ok':'validation-error'}">${validation.valid===true&&!errors.length?'검증 통과':'추가 확인 필요'}</p>${errors.map(error=>`<p class="validation-error">${escapeHtml(error)}</p>`).join('')}</div>`};
  const groups=[['keep','필수 유지'],['reducible','축소 가능'],['deferred','다음 버전 연기']].map(([key,title])=>{const items=Array.isArray(report[key])?report[key]:[];return `<section><h4>${title} <span>${items.length}</span></h4>${items.length?`<ul>${items.map(item=>`<li><b>${escapeHtml(item.name||'이름 없음')}</b><span>${number(item.estimated_hours)}시간</span><small>${escapeHtml(item.reason||'')}</small></li>`).join('')}</ul>`:'<p class="scope-empty">해당 작업 없음</p>'}</section>`}).join('');
  return `<div class="scope-comparison">${comparison(applied?'적용 전':'현재 계획',report.before)}${comparison(applied?'적용 후':'축소안',report.after)}</div><div class="scope-groups">${groups}</div>`;
}

function renderScopeReduction(report,applied=false) {
  const panel=document.querySelector('#scope-panel'),button=document.querySelector('#apply-scope');
  panel.hidden=!report?.needed&&!applied;
  button.disabled=true;
  button.hidden=applied;
  document.querySelector('#retry-scope').hidden=true;
  if(panel.hidden)return;
  document.querySelector('#scope-message').textContent=report.message||'필수 기능과 선행 작업을 유지하고 선택 작업을 다음 버전으로 미룹니다.';
  document.querySelector('#scope-status').textContent=applied?`${report.source_version?`v${report.source_version} 계획`:'기존 계획'}에서 ${report.saved_hours||0}시간을 연기한 새 초안입니다.`:`${report.saved_hours||0}시간 절감 예상${report.can_edit===false?' · 보기 전용 권한':''}`;
  document.querySelector('#scope-content').innerHTML=scopeMarkup(report,applied);
  button.disabled=applied||!report.can_apply||report.can_edit===false;
  button.onclick=()=>applyScopeReduction(report.source_plan_id||currentPlanId);
}

async function loadScopeReduction(planId,appliedReport) {
  const requestId=++scopeRequestId,panel=document.querySelector('#scope-panel');
  panel.hidden=true;
  document.querySelector('#apply-scope').disabled=true;
  if(appliedReport&&typeof appliedReport==='object'){renderScopeReduction(appliedReport,true);return;}
  if(!planId)return;
  try {
    const report=await request(`/api/plans/${planId}/scope-reduction`);
    if(requestId!==scopeRequestId||String(planId)!==String(currentPlanId))return;
    renderScopeReduction(report);
  } catch(error) {
    if(requestId!==scopeRequestId||String(planId)!==String(currentPlanId))return;
    panel.hidden=false;
    document.querySelector('#scope-message').textContent='범위 축소안을 불러오지 못했습니다. 다시 시도해 주세요.';
    document.querySelector('#scope-status').textContent=error.message;
    document.querySelector('#scope-content').textContent='';
    document.querySelector('#apply-scope').hidden=true;
    const retry=document.querySelector('#retry-scope');retry.hidden=false;retry.onclick=()=>loadScopeReduction(planId);
  }
}

async function applyScopeReduction(planId) {
  const button=document.querySelector('#apply-scope');
  if(scopeApplying||button.disabled||String(planId)!==String(currentPlanId))return;
  const requestId=scopeRequestId;
  scopeApplying=true;button.disabled=true;
  document.querySelector('#scope-status').textContent='축소안을 새 계획 버전으로 저장하고 있습니다…';
  try {
    const data=await request(`/api/plans/${planId}/scope-reduction`,{});
    if(requestId!==scopeRequestId||String(planId)!==String(currentPlanId)){loadSaved();return;}
    if(!data.input?.project||!Array.isArray(data.input.members))throw new Error('새 계획의 입력을 불러오지 못했습니다. 최근 계획에서 다시 열어 주세요.');
    lastInput=data.input;fillForm(lastInput);render(data);loadSaved();
  } catch(error) {
    if(requestId===scopeRequestId&&String(planId)===String(currentPlanId))document.querySelector('#scope-status').textContent=error.message;
  } finally {
    scopeApplying=false;
    if(requestId===scopeRequestId&&String(planId)===String(currentPlanId))button.disabled=false;
  }
}

function render(data) {
  const results=document.querySelector('#results'),taskById=Object.fromEntries(data.tasks.map(t=>[t.id,t])),memberById=Object.fromEntries(lastInput.members.map(m=>[m.id,m]));
  const evidenceById=Object.fromEntries((data.knowledge_references||[]).map(item=>[item.source_id,item]));
  const thread=memberId=>lastInput.members.findIndex(member=>member.id===memberId)%6,ownerByTask=Object.fromEntries(data.assignments.map(item=>[item.task_id,item.member_id]));
  currentPlanId=data.plan_id||data.id||currentPlanId;currentProjectKey=data.project_key||lastInput.project.id||currentProjectKey;if(currentProjectKey)lastInput.project.id=currentProjectKey;
  document.querySelector('#ai-mode').textContent=data.ai?.used?`AI 계획 · ${data.ai.model}`:'규칙 기반 계획';
  document.querySelector('#plan-version').textContent=`v${data.version||1} · ${statusLabel(data.status)}`;
  document.querySelector('#result-name').textContent=`${data.project_analysis.name} 실행 계획`;
  document.querySelector('#result-summary').textContent=data.project_analysis.summary||`${data.project_analysis.genre} · ${data.project_analysis.engine} · ${data.project_analysis.development_priority}`;
  document.querySelector('#metrics').innerHTML=[['업무',data.tasks.length],['팀원',data.project_analysis.team_size],['예상 시간',Math.round(data.tasks.reduce((sum,task)=>sum+task.estimated_hours,0)*10)/10],['기간(주)',lastInput.project.duration_weeks]].map(([k,v])=>`<div class="metric"><b>${v}</b><span>${k}</span></div>`).join('');
  const scheduleByTask=Object.fromEntries((data.schedule||[]).map(item=>[item.task_id,item]));
  const firstAssignments=[...data.assignments].sort((a,b)=>(scheduleByTask[a.task_id]?.start_week??99)-(scheduleByTask[b.task_id]?.start_week??99)).slice(0,3);
  document.querySelector('#next-actions').innerHTML=firstAssignments.map((assignment,index)=>{const task=taskById[assignment.task_id],member=memberById[assignment.member_id],schedule=scheduleByTask[assignment.task_id],dependencies=task.dependencies.map(id=>taskById[id]?.name).filter(Boolean),startWeek=schedule?Math.floor(schedule.start_week)+1:null;return `<article data-thread="${thread(assignment.member_id)}"><span>${String(index+1).padStart(2,'0')}</span><div><h4>${escapeHtml(task.name)}</h4><p><b>${escapeHtml(member.name)}</b> · ${task.estimated_hours}시간${startWeek?` · ${startWeek}주차 시작`:''}</p><small>${dependencies.length?`선행 작업: ${dependencies.map(escapeHtml).join(', ')}`:'바로 시작 가능'}</small></div></article>`}).join('');
  const validation=document.querySelector('#validation');validation.textContent=data.validation.valid?'검증 통과':'확인 필요';validation.className=`badge ${data.validation.valid?'':'invalid'}`;
  const readiness=document.querySelector('#plan-readiness');readiness.textContent=data.validation.valid?'바로 시작 가능':'검토 필요';readiness.className=`result-live${data.validation.valid?'':' invalid'}`;
  const confirmButton=document.querySelector('#confirm-plan');confirmButton.disabled=!data.validation.valid||data.status==='completed';confirmButton.textContent=data.status==='completed'?'완료된 계획':data.status==='confirmed'?'확정됨':'이 계획 확정';
  document.querySelector('#core-loop').innerHTML=(data.project_analysis.core_loop?.length?data.project_analysis.core_loop:['입력 분석','핵심 구현','플레이테스트']).map(item=>`<span>${escapeHtml(item)}</span>`).join('');
  const notice=document.querySelector('#ai-notice');notice.hidden=!data.ai?.fallback_reason;notice.textContent=data.ai?.fallback_reason||'';
  const auto=data.auto_research,researchNotice=document.querySelector('#research-notice');researchNotice.hidden=!auto;if(auto)researchNotice.textContent=auto.saved?`자료가 부족해서(${auto.reasons.join(', ')}) 웹 자료 ${auto.saved}건을 찾아 이 계획의 근거로 썼어요. '근거와 문서'에 저장했어요.`:`자료가 부족했지만(${auto.reasons.join(', ')}) 웹에서 새 자료를 찾지 못했어요.`;
  const adjusted=data.tasks.filter(task=>task.ai_coding),codingNotice=document.querySelector('#ai-coding-notice');codingNotice.hidden=!adjusted.length;if(adjusted.length)codingNotice.textContent=`AI 코딩 도구 가정: 프로그래밍 업무 ${adjusted.length}개의 시간을 담당자 숙련도에 맞춰 조정했어요(${adjusted.map(task=>`${task.name} ${task.ai_coding.base_hours}→${task.estimated_hours}시간`).join(', ')}). 실제 시간을 기록하면 다음 계획부터 실측으로 바뀝니다.`;
  document.querySelector('#tasks').innerHTML=data.assignments.map((assignment,index)=>taskCard(assignment,index,taskById,memberById,evidenceById)).join('');
  document.querySelector('#harness').innerHTML=group('참고 지식',data.harness.contexts)+group('배정 규칙',data.harness.rules)+group('계산 도구',data.harness.tools)+`<div class="harness-group"><h4>진행 순서</h4><div class="flow">${data.harness.workflow.map(x=>`<span>${escapeHtml(x)}</span>`).join('')}</div></div>`;
  // One card per person: who does what, in start order, with their load. Details stay in the folded task list.
  document.querySelector('#load-compare').innerHTML=lastInput.members.map(member=>{const load=data.member_workload.find(item=>item.member_id===member.id),pct=load&&load.available_hours?Math.round(load.assigned_hours/load.available_hours*100):0;return `<div class="load-row" role="listitem" data-thread="${thread(member.id)}"><span>${escapeHtml(member.name)}</span><div class="bar" aria-hidden="true"><i style="width:${Math.min(100,pct)}%"></i></div><b>${pct}%</b></div>`}).join(''); // one glance to compare who carries how much
  document.querySelector('#people').innerHTML=lastInput.members.map(member=>{const load=data.member_workload.find(item=>item.member_id===member.id),ratio=load?Math.min(100,Math.round(load.assigned_hours/load.available_hours*100)):0,mine=data.assignments.filter(item=>item.member_id===member.id).map(item=>taskById[item.task_id]).filter(Boolean).sort((a,b)=>(scheduleByTask[a.id]?.start_week??99)-(scheduleByTask[b.id]?.start_week??99));return `<article class="person-card" data-thread="${thread(member.id)}"><header><h4>${escapeHtml(member.name)}</h4><small>${load?`${load.assigned_hours} / ${load.available_hours}시간`:''}</small></header><div class="bar" role="img" aria-label="가용 시간의 ${ratio}% 배정"><i style="width:${ratio}%"></i></div><ol>${mine.map(task=>{const week=scheduleByTask[task.id];return `<li><b>${escapeHtml(task.name)}</b><span>${task.estimated_hours}시간${task.ai_coding?' (가정)':''}${week?` · ${Math.floor(week.start_week)+1}주차`:''}</span></li>`}).join('')||'<li class="empty">맡은 업무가 없어요</li>'}</ol></article>`}).join('');
  const weeks=lastInput.project.duration_weeks;document.querySelector('#timeline').innerHTML=(data.schedule||[]).map(item=>{const task=taskById[item.task_id],left=item.start_week/weeks*100,width=Math.max(2,(item.end_week-item.start_week)/weeks*100);return `<div class="timeline-item" data-thread="${thread(item.member_id||ownerByTask[item.task_id])}" style="--weeks:${weeks}"><b>${escapeHtml(task.name)}</b><div class="timeline-track"><i style="left:${left}%;width:${width}%"></i></div><small>${item.start_week}–${item.end_week}주</small></div>`}).join('');
  document.querySelector('#validation-errors').innerHTML=data.validation.valid?'<p class="validation-ok">모든 검증을 통과했습니다.</p>':data.validation.errors.map(error=>`<p class="validation-error">${escapeHtml(error)}</p>`).join('');
  document.querySelector('#outcomes').innerHTML=data.tasks.map((task,index)=>`<div class="outcome" data-task="${escapeHtml(task.id)}" data-estimate="${task.estimated_hours}"><div class="outcome-name"><b>${escapeHtml(task.name)}</b><small>예상 ${task.estimated_hours}h</small></div><div class="status-pick" role="radiogroup" aria-label="${escapeHtml(task.name)} 상태">${[['todo','시작 전'],['in_progress','진행 중'],['done','완료'],['blocked','차단']].map(([value,label])=>`<label><input type="radio" name="status-${index}" data-k="status" value="${value}"${value==='todo'?' checked':''}><span>${label}</span></label>`).join('')}</div><details class="outcome-more"><summary>시간·이슈 기록</summary><div class="outcome-fields"><label>실제 시간<input data-k="actual" type="number" min="0" step="0.5" value="0"></label><label>재작업<input data-k="rework" type="number" min="0" step="0.5" value="0"></label><label>이슈<input data-k="issues" type="number" min="0" step="1" value="0"></label><label>차단 사유<input data-k="blockers" placeholder="에셋 지연, 기술 문제"></label></div></details></div>`).join('');
  // The server only accepts progress and retrospectives for confirmed plans; a draft is confirmed on the first record.
  const recordable=['confirmed','completed'].includes(data.status);document.querySelector('#save-retrospective').disabled=!recordable;
  document.querySelector('#outcome-status').textContent=recordable?'':data.validation.valid?'상태를 처음 바꾸면 이 계획을 확정하고 기록을 시작합니다.':'검증을 통과한 계획만 진행 기록을 남길 수 있습니다.';
  const cases=data.case_references||[],casePanel=document.querySelector('#case-panel');casePanel.hidden=!cases.length;document.querySelector('#case-references').innerHTML=cases.map(item=>`<article><b>${escapeHtml(item.project_name)}</b><p>${escapeHtml(item.summary)}</p><small>Plan #${item.plan_id}</small></article>`).join('');
  const evidence=data.knowledge_references||[];document.querySelector('#knowledge-panel').hidden=!evidence.length;document.querySelector('#knowledge-references').innerHTML=evidence.map(item=>{const citation=String(item.citation||'');const source=citation.startsWith('https://')?`<a href="${escapeHtml(citation)}" target="_blank" rel="noopener">출처 보기</a>`:citation.startsWith('gameweaver://documents/')?'내 프로젝트 문서':'GameWeaver 도메인 지식';return `<article><b>${escapeHtml(item.title||item.source_id)}</b><p>${escapeHtml(item.excerpt||item.lesson||'')}</p><small>${escapeHtml(item.topic||item.document_type||'knowledge')} · ${source}</small></article>`}).join('');
  currentPlan=data;
  results.hidden=false;showView('plan');results.classList.add('entering');
  loadFeedback(currentPlanId);
  loadMembers(currentProjectKey);
  loadDocuments(currentProjectKey);
  loadScopeReduction(currentPlanId,data.scope_change);
}

async function loadFeedback(planId){try{const feedback=await request(`/api/plans/${planId}/feedback`);for(const item of feedback.outcomes){const row=[...document.querySelectorAll('.outcome')].find(node=>node.dataset.task===item.task_id);if(!row)continue;row.querySelector('[data-k=actual]').value=item.actual_hours;row.querySelector('[data-k=rework]').value=item.rework_hours;row.querySelector('[data-k=issues]').value=item.playtest_issues;row.querySelector('[data-k=blockers]').value=(item.blockers||[]).join(', ');const status=item.status||(item.completed?'done':'in_progress');row.dataset.saved=status;row.querySelectorAll('[data-k=status]').forEach(input=>{input.checked=input.value===status})}const retro=feedback.retrospective;if(retro){document.querySelector('#retro-satisfaction').value=retro.satisfaction;document.querySelector('#retro-core-loop').checked=Boolean(retro.core_loop_achieved);document.querySelector('#retro-summary').value=retro.summary;document.querySelector('#retro-well').value=retro.went_well;document.querySelector('#retro-problems').value=retro.problems;document.querySelector('#retro-recommendations').value=retro.recommendations}}catch(_){}showProgress()}
function progressSummary(rows) {
  const done=rows.filter(row=>row.status==='done'),blocked=rows.filter(row=>row.status==='blocked').length;
  const sum=(items,key)=>Math.round(items.reduce((total,row)=>total+(Number(row[key])||0),0)*10)/10;
  const rate=rows.length?Math.round(done.length/rows.length*100):0;
  return `완료 ${done.length}/${rows.length} (${rate}%)${blocked?` · 차단 ${blocked}`:''} · 완료 업무 실제 ${sum(done,'actual')}시간 / 예상 ${sum(done,'estimate')}시간`;
}
function showProgress(){const rows=[...document.querySelectorAll('.outcome')].map(row=>({status:row.querySelector('[data-k=status]:checked').value,actual:row.querySelector('[data-k=actual]').value,estimate:row.dataset.estimate}));document.querySelector('#progress-summary').textContent=progressSummary(rows)}
document.querySelector('#outcomes').addEventListener('change',recordProgress);
async function loadMembers(projectKey){try{const {members}=await request(`/api/projects/${projectKey}/members`);document.querySelector('#team-members').textContent=members.map(member=>`${member.email} (${member.role})`).join(' · ');const viewer=members.find(member=>member.email===document.querySelector('#user-email').textContent)?.role==='viewer';document.querySelectorAll('#outcomes input,#research,#draft-gdd,#draft-retro').forEach(element=>{element.disabled=viewer});if(viewer)document.querySelector('#outcome-status').textContent='보기 전용 멤버는 진행 기록을 바꿀 수 없어요.'}catch(_){}}
async function loadDocuments(projectKey){if(!projectKey)return;try{const {documents}=await request(`/api/documents?project_key=${encodeURIComponent(projectKey)}`),listEl=document.querySelector('#document-list');listEl.innerHTML=documents.map(item=>`<div class="document-item"><span><b>${escapeHtml(item.title)}</b><small> · ${({gdd:'GDD',playtest:'플레이테스트',research:'AI 수집'})[item.document_type]||'문서'}${String(item.source_url||'').startsWith('https://')?` · <a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener">출처</a>`:''}</small></span><button type="button" data-document="${item.id}">삭제</button></div>`).join('');listEl.querySelectorAll('button').forEach(button=>button.onclick=async()=>{await request(`/api/documents/${button.dataset.document}`,null,'DELETE');loadDocuments(projectKey)})}catch(_){}}

async function loadSaved() {
  try {
    const {projects}=await request('/api/projects'),container=document.querySelector('#saved'),listEl=document.querySelector('#saved-list');
    container.hidden=!projects.length;
    listEl.innerHTML=projects.map(item=>`<button data-id="${item.id}"><b>${escapeHtml(item.project_name)} · v${item.version||1}</b><small>${escapeHtml(statusLabel(item.status))} · ${escapeHtml(item.created_at)}</small></button>`).join('');
    listEl.querySelectorAll('button').forEach(button=>button.onclick=async()=>{const saved=await request(`/api/plans/${button.dataset.id}`);lastInput=saved.input;fillForm(lastInput);render({...saved.result,id:saved.id,project_key:saved.project_key,version:saved.version,status:saved.status})});
  } catch (_) {}
}

function showUser(user){authEl.hidden=true;workspaceEl.hidden=false;document.querySelector('#user-email').textContent=user.email;document.querySelector('#logout').hidden=false;document.querySelector('#accept-invite').hidden=false;document.querySelector('#export-data').hidden=false;loadSaved();showView(location.hash.slice(1))}
async function initialize(){const [health,me]=await Promise.all([request('/api/health'),request('/api/auth/me').catch(()=>({user:null}))]);document.querySelector('#server-status').innerHTML=`<i></i> ${health.ai_configured?'AI 연결됨':'AI 없이 동작'}`;document.querySelector('#intake').hidden=!health.ai_configured;document.querySelector('.manual-entry').open=!health.ai_configured;if(me.user)showUser(me.user);else authEl.hidden=false}// the sign-in form starts hidden so a signed-in reload never flashes it
async function authenticate(path){const error=document.querySelector('#auth-error');error.textContent='';try{showUser((await request(path,{email:document.querySelector('#auth-email').value,password:document.querySelector('#auth-password').value})).user)}catch(exc){error.textContent=exc.message}}
document.querySelector('#auth-form').onsubmit=event=>{event.preventDefault();authenticate('/api/auth/login')};
document.querySelector('#register').onclick=()=>authenticate('/api/auth/register');
document.querySelector('#logout').onclick=async()=>{await request('/api/auth/logout',{});location.reload()};
document.querySelector('#accept-invite').onclick=async()=>{const token=prompt('받은 초대 토큰을 입력하세요.');if(!token)return;try{await request('/api/invitations/accept',{token});loadSaved()}catch(error){showError(error.message)}};
async function busy(button,action){button.disabled=true;document.body.classList.add('loading');try{await action()}finally{button.disabled=false;document.body.classList.remove('loading')}}
document.querySelector('#confirm-plan').onclick=async event=>busy(event.currentTarget,async()=>{if(!currentPlanId||!currentPlan)return;try{if(!['confirmed','completed'].includes(currentPlan.status))await confirmPlan();showView('schedule')}catch(error){showError(error.message)}});// confirming saves the status, then the team goes to who does what
document.querySelector('#delete-project').onclick=async()=>{if(!currentProjectKey||!confirm('이 프로젝트의 모든 계획 버전을 삭제할까요?'))return;await request(`/api/projects/${currentProjectKey}`,null,'DELETE');document.querySelector('#results').hidden=true;showView('design');loadSaved()};
const exportStatus=message=>{document.querySelector('#invite-result').textContent=message};
document.querySelector('#copy-markdown').onclick=async()=>{if(!currentPlan)return;try{await navigator.clipboard.writeText(planMarkdown(currentPlan,lastInput));exportStatus('Markdown을 클립보드에 복사했습니다.')}catch(_){exportStatus('클립보드에 접근할 수 없습니다. 파일로 저장해 주세요.')}};
document.querySelector('#save-markdown').onclick=()=>{if(!currentPlan)return;const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([planMarkdown(currentPlan,lastInput)],{type:'text/markdown;charset=utf-8'}));link.download=`${String(currentPlan.project_analysis?.name||'gameweaver').replace(/[\\/:*?"<>|\s]+/g,'-')}-v${currentPlan.version||1}.md`;link.click();URL.revokeObjectURL(link.href)};
document.querySelector('#invite-member').onclick=async()=>{const email=prompt('초대할 팀원의 가입 이메일을 입력하세요.');if(!email||!currentProjectKey)return;try{const result=await request(`/api/projects/${currentProjectKey}/invitations`,{email,role:'editor'});document.querySelector('#invite-result').textContent=`초대 토큰: ${result.invitation_token} (7일간 유효)`}catch(error){showError(error.message)}};
document.querySelector('#save-retrospective').onclick=async event=>busy(event.currentTarget,async()=>{if(!currentPlanId)return;try{const payload={satisfaction:Number(document.querySelector('#retro-satisfaction').value),core_loop_achieved:document.querySelector('#retro-core-loop').checked,summary:document.querySelector('#retro-summary').value.trim(),went_well:document.querySelector('#retro-well').value.trim(),problems:document.querySelector('#retro-problems').value.trim(),recommendations:document.querySelector('#retro-recommendations').value.trim()};if(!payload.summary)throw new Error('회고 요약을 입력하세요.');await request(`/api/plans/${currentPlanId}/retrospective`,payload);document.querySelector('#retro-status').textContent='프로젝트 완료됨';loadSaved()}catch(error){showError(error.message)}});
document.querySelector('#document-form').onsubmit=async event=>{event.preventDefault();if(!currentProjectKey)return showError('먼저 계획을 생성하세요.');const payload={project_key:currentProjectKey,document_type:document.querySelector('#document-type').value,title:document.querySelector('#document-title').value.trim(),source_url:document.querySelector('#document-url').value.trim(),content:document.querySelector('#document-content').value.trim()};try{await request('/api/documents',payload);document.querySelector('#document-form').reset();document.querySelector('#document-status').textContent='저장됨 · 다음 계획부터 검색에 반영';loadDocuments(currentProjectKey)}catch(error){showError(error.message)}};
function group(title,items){return `<div class="harness-group"><h4>${title}</h4><div class="chips">${items.map(x=>`<span class="chip">${escapeHtml(x)}</span>`).join('')}</div></div>`}
function statusLabel(status){return {draft:'초안',confirmed:'확정',completed:'완료'}[status]||'초안'}
function escapeHtml(value){return String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[char])}

// Views are hash routes (#plan, #schedule …). Plan views stay locked until a plan is rendered.
const viewNames=['design','plan','schedule','progress','evidence'];
function showView(requested){
  const results=document.querySelector('#results'),hasPlan=!results.hidden,name=!hasPlan?'design':viewNames.includes(requested)?requested:'plan';
  results.classList.remove('entering');
  workspaceEl.dataset.view=name;
  document.querySelectorAll('.view').forEach(view=>{view.hidden=view.dataset.view!==name});
  document.querySelectorAll('.workspace-nav a').forEach(link=>{const view=link.hash.slice(1);link.setAttribute('aria-disabled',String(!hasPlan&&view!=='design'));if(view===name){link.setAttribute('aria-current','page');document.querySelector('#view-label').textContent=link.lastChild.textContent}else link.removeAttribute('aria-current')});
  if(location.hash!==`#${name}`)history[name===requested?'pushState':'replaceState'](null,'',`#${name}`);
  window.scrollTo({top:0,behavior:'instant'});
  document.querySelector('.workspace-nav [aria-current]').scrollIntoView({block:'nearest',inline:'nearest'}); // mobile: nav is a swipe row
}
window.addEventListener('hashchange',()=>showView(location.hash.slice(1)));

// Role presets fill skills in the planner's own skill names; ENGINE becomes the chosen engine.
const rolePresets={programmer:['ENGINE:4, Programming:4, AI:2','Gameplay Programmer'],designer:['ENGINE:2, Game Design:4, Level Design:3, Writing:2','Game Designer'],artist:['ENGINE:2, Art:4, Animation:3','Artist'],ui:['ENGINE:3, UI:4, Art:3','UI Designer'],tester:['ENGINE:3, Programming:2, Testing:3, Game Design:2','QA']};
function applyRole(card,role){const preset=rolePresets[role];if(!preset)return;card.querySelector('[data-k=skills]').value=preset[0].replace('ENGINE',form.elements.namedItem('engine').value);card.querySelector('[data-k=preferred]').value=preset[1]}

async function confirmPlan(planId=currentPlanId,plan=currentPlan){await request(`/api/plans/${planId}/confirm`,{});plan.status='confirmed';if(plan!==currentPlan)return;document.querySelector('#confirm-plan').textContent='확정됨';document.querySelector('#plan-version').textContent=`v${plan.version||1} · ${statusLabel('confirmed')}`;document.querySelector('#save-retrospective').disabled=false;document.querySelector('#outcome-status').textContent='';loadSaved()}
function outcomeOf(row){return {task_id:row.dataset.task,actual_hours:Number(row.querySelector('[data-k=actual]').value),rework_hours:Number(row.querySelector('[data-k=rework]').value),playtest_issues:Number(row.querySelector('[data-k=issues]').value),blockers:list(row.querySelector('[data-k=blockers]').value),status:row.querySelector('[data-k=status]:checked').value}}
// Only the changed row goes to the plan it belongs to, so a stale or half-loaded screen can't overwrite other tasks.
async function saveOutcome(planId,row,outcome){const statusEl=document.querySelector('#outcome-status');try{await request(`/api/plans/${planId}/outcomes`,{outcomes:[outcome]});row.dataset.saved=outcome.status;if(planId===currentPlanId)statusEl.textContent=`저장됨 · ${row.querySelector('b').textContent}`}catch(error){if(planId!==currentPlanId)return;row.querySelectorAll('[data-k=status]').forEach(input=>{input.checked=input.value===(row.dataset.saved||'todo')});showProgress();statusEl.textContent=error.message}}
// Progress saves itself on change. A draft asks once to be confirmed first; declining undoes the change.
async function recordProgress(event){
  showProgress();
  const row=event.target.closest('.outcome'),planId=currentPlanId,plan=currentPlan;
  if(!row||!planId||!plan)return;
  const outcome=outcomeOf(row);
  if(!['confirmed','completed'].includes(plan.status)){
    const undo=()=>{row.querySelectorAll('[data-k=status]').forEach(input=>{input.checked=input.defaultChecked});if(event.target.type!=='radio')event.target.value=event.target.defaultValue;showProgress()};
    if(!plan.validation?.valid||!confirm('이 계획을 확정하고 진행 기록을 시작할까요?'))return undo();
    try{await confirmPlan(planId,plan)}catch(error){document.querySelector('#outcome-status').textContent=error.message;return undo()}
  }
  saveOutcome(planId,row,outcome);
}

// Conversational intake: the browser keeps the conversation, the server asks the next question and returns a validated draft.
let intakeMessages=[],intakeDraft=null,intakeAssumed=[],intakeReviewAsked=false;
function intakeBubble(role,text){const item=document.createElement('li');item.className=role;item.textContent=text;const log=document.querySelector('#intake-log');log.append(item);log.scrollTop=log.scrollHeight}
function intakeSummary({project,members}){return [project.name,project.genre,`${project.engine} ${project.dimension}`,`${project.duration_weeks}주 ${project.goal}`,`팀 ${members.length}명`].join(' · ')}
async function sendIntake(text){
  text=text.trim();const input=document.querySelector('#intake-input'),send=document.querySelector('#intake-form button'),quick=document.querySelector('#intake-quick');
  if(!text||send.disabled)return;
  intakeBubble('user',text);intakeMessages.push({role:'user',content:text});input.value='';input.disabled=send.disabled=true;quick.replaceChildren();
  intakeBubble('assistant thinking','생각 중…');
  try{
    const turn=await request('/api/intake',{messages:intakeMessages,draft:intakeDraft,assumed:intakeAssumed,review_asked:intakeReviewAsked}).finally(()=>document.querySelector('#intake-log .thinking')?.remove());
    if(!intakeDraft){['name','features','description'].forEach(name=>{form.elements.namedItem(name).value=''});membersEl.replaceChildren()} // drop the sample project once the chat takes over
    intakeMessages.push({role:'assistant',content:turn.reply});intakeBubble('assistant',turn.reply);input.placeholder=turn.quick_replies[0]?`예: ${turn.quick_replies[0]}`:'답을 적어 주세요';/* the hint follows the current question, not the opening example */intakeDraft=turn.draft;intakeAssumed=turn.assumed;intakeReviewAsked=turn.review_asked;fillForm(turn.draft,true);
    quick.replaceChildren(...turn.quick_replies.map(label=>{const button=document.createElement('button');button.type='button';button.textContent=label;return button}));
    if(turn.missing.some(item=>item.startsWith('팀원'))){const table=document.createElement('button');table.type='button';table.className='table-entry';table.dataset.action='table';table.textContent='표로 입력하기';quick.append(table)} // names, skills and hours fit a table better than a sentence
    // The plan button appears only after the user approved the summary (the server decides `done`).
    document.querySelector('#intake-missing').textContent=turn.done?'준비 완료':turn.review_asked?'요약 확인 중':`남은 항목 ${turn.missing.length}개`;
    document.querySelector('#intake-done').hidden=!turn.done;if(turn.done)document.querySelector('#intake-summary').textContent=intakeSummary(turn.draft);
  }catch(error){intakeMessages.pop();intakeBubble('system',`${error.message} 다시 보내거나 아래 직접 입력으로 이어갈 수 있어요.`)}
  finally{input.disabled=send.disabled=false;input.focus()}
}
// Plan creation streams one JSON line per stage (checking data, web research, AI drafts, validation, saving) so a
// 1-2 minute wait shows what is happening; the last line carries the plan or an error.
function planStep(event){const steps=document.querySelector('#planning-steps');steps.querySelector('.active')?.classList.replace('active','done');steps.querySelectorAll('.done i').forEach(mark=>{mark.textContent='✓'});const item=document.createElement('li');item.className='active';item.innerHTML=`<i aria-hidden="true">●</i><span><b></b>${event.items?.length?'<ul></ul>':''}</span>`;item.querySelector('b').textContent=event.message;(event.items||[]).forEach(title=>{const line=document.createElement('li');line.textContent=title;item.querySelector('ul').append(line)});steps.append(item);steps.closest('.planning-progress').scrollTop=steps.scrollHeight}
async function planRequest(path,payload){
  errorEl.textContent='';document.querySelector('#view-error').textContent='';document.querySelector('#planning-steps').replaceChildren();
  const csrf=document.cookie.split('; ').find(value=>value.startsWith('gameweaver_csrf='));
  const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/x-ndjson','X-CSRF-Token':csrf?decodeURIComponent(csrf.split('=').slice(1).join('=')):''},body:JSON.stringify(payload)});
  if(!res.ok){const data=await res.json().catch(()=>({}));throw new Error(data.error||'요청에 실패했습니다.')}
  const reader=res.body.getReader(),decoder=new TextDecoder();let buffer='';
  for(;;){const {value,done}=await reader.read();buffer+=decoder.decode(value||new Uint8Array(),{stream:!done});let end;while((end=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,end).trim();buffer=buffer.slice(end+1);if(!line)continue;const event=JSON.parse(line);if(event.error)throw new Error(event.error);if(event.result)return event.result;planStep(event)}if(done)break}
  throw new Error('계획 응답이 중간에 끊겼어요. 최근 계획에 저장됐는지 확인하거나 다시 시도해 주세요.');
}

// AI help for the remaining manual work. Drafts only fill the form for the plan they were asked for; the user still saves.
async function assist(button,path,payload,done){const planId=currentPlanId,label=button.textContent;if(!planId)return;button.disabled=true;button.textContent='AI 작업 중…';try{const result=await request(`/api/plans/${planId}/${path}`,payload);if(planId===currentPlanId)done(result)}catch(error){showError(error.message)}finally{button.disabled=false;button.textContent=label}}
const assistStatus=message=>{document.querySelector('#assist-status').textContent=message};
document.querySelector('#research').onclick=event=>assist(event.currentTarget,'research',{},result=>{assistStatus(result.saved?`자료 ${result.saved}건을 찾아 'AI 수집' 문서로 저장했어요. 다음 계획부터 근거로 쓰여요.`:'새로 저장할 자료를 찾지 못했어요.');loadDocuments(currentProjectKey)});
document.querySelector('#draft-gdd').onclick=event=>assist(event.currentTarget,'draft',{kind:'gdd'},result=>{document.querySelector('#document-type').value='gdd';document.querySelector('#document-title').value=result.title;document.querySelector('#document-content').value=result.content;assistStatus('GDD 초안을 채웠어요. 확인하고 고친 뒤 문서 저장을 눌러 주세요.')});
document.querySelector('#draft-retro').onclick=event=>assist(event.currentTarget,'draft',{kind:'retrospective'},result=>{[['summary','retro-summary'],['went_well','retro-well'],['problems','retro-problems'],['recommendations','retro-recommendations']].forEach(([key,id])=>{document.querySelector(`#${id}`).value=result[key]});document.querySelector('.retro-more').open=true;document.querySelector('#retro-status').textContent='AI 초안을 채웠어요. 확인하고 고친 뒤 저장해 주세요.'});
document.querySelector('#export-data').onclick=async()=>{try{const data=await request('/api/export'),link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));link.download=`gameweaver-export-${new Date().toISOString().slice(0,10)}.json`;link.click();URL.revokeObjectURL(link.href)}catch(error){showError(error.message)}};

// A value the user fixes in the manual form is user-stated: send it with the next turn and stop asking to confirm it.
const draftKeys={duration:'duration_weeks',contentScale:'content_scale',references:'reference_games',features:'mandatory_features',excluded:'excluded_features',completed:'completed_features',assets:'available_assets'};
form.addEventListener('change',event=>{if(!intakeDraft)return;const current=input(),key=event.target.closest('.member')?'members':draftKeys[event.target.name]||event.target.name;if(key==='members')intakeDraft.members=current.members;else if(key in current.project)intakeDraft.project[key]=current.project[key];else return;intakeAssumed=intakeAssumed.filter(item=>item!==key);intakeReviewAsked=false});
document.querySelector('#intake-form').onsubmit=event=>{event.preventDefault();sendIntake(document.querySelector('#intake-input').value)};
document.querySelector('#intake-quick').onclick=event=>{if(!event.target.matches('button'))return;if(event.target.dataset.action==='table')openTeamTable();else sendIntake(event.target.textContent)};
// The manual member cards already sync into the chat draft (form change listener), so the table is the existing form.
function openTeamTable(){document.querySelector('.manual-entry').open=true;while(membersEl.children.length<2)memberCard();membersEl.closest('section').scrollIntoView({behavior:'smooth',block:'start'});membersEl.querySelector('input')?.focus({preventScroll:true});document.querySelector('#intake-input').placeholder='표를 채운 뒤 "표에 적었어"라고 보내 주세요'}
document.querySelector('#intake-plan').onclick=()=>{if(!form.checkValidity()){document.querySelector('.manual-entry').open=true;form.reportValidity();return}form.requestSubmit()};
initialize().catch(error=>showError(error.message));
