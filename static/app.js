const $=id=>document.getElementById(id);let data=null;const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));$('request').addEventListener('input',()=> $('count').textContent=$('request').value.length+' / 12,000');$('analyze').onclick=async()=>{let text=$('request').value.trim();$('error').textContent='';if(text.length<15){$('error').textContent='Please enter at least 15 characters.';return}let b=$('analyze');b.disabled=true;b.textContent='Reviewing…';try{let r=await fetch('/api/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({request:text})});if(!r.ok){let problem=await r.json().catch(()=>({}));throw Error(problem.detail||'Could not analyse this request.');}data=await r.json();render()}catch(e){$('error').textContent=e.message+' Check that the server is running.'}finally{b.disabled=false;b.textContent='Review request →'}};function render(){ $('results').classList.remove('hidden');$('cc').textContent=data.confirmed.length;$('uc').textContent=data.unclear.length;$('mc').textContent=data.missing.length;$('original').textContent=data.original_request;items('confirmed',data.confirmed,'No requirements could be confidently confirmed.');items('unclear',data.unclear,'No listed vague terms detected; review manually.');$('missing').innerHTML=data.missing.map(x=>`<div><b>${esc(x.field)} · Missing</b><p>${esc(x.question)}</p></div>`).join('')||'No missing fields detected.';$('deliverables').innerHTML=data.deliverables.map((x,i)=>`<label class="check"><input type="checkbox" id="d${i}">${esc(x.item)}</label>`).join('');$('questions').innerHTML=data.questions.map(x=>`<li>${esc(x)}</li>`).join('')||'<li>Confirm whether more details are needed.</li>';$('fields').innerHTML=data.brief.map((x,i)=>`<div class="field"><label>${esc(x.label.toUpperCase())}</label><textarea id="f${i}">${esc(x.value)}</textarea></div>`).join('');$('notice').textContent=data.notice;$('results').scrollIntoView({behavior:'smooth'})}function items(id,a,empty){$(id).innerHTML=a.length?a.map(x=>`<div class="item">${esc(x.text)}${x.evidence?`<span class="evidence">Original phrase: “${esc(x.evidence)}”</span>`:''}${x.why?`<span class="evidence">${esc(x.why)}</span>`:''}</div>`).join():`<p>${empty}</p>`}function brief(){return 'BRIEFREADY — PROJECT BRIEF\n\nORIGINAL REQUEST\n'+data.original_request+'\n\n'+[...document.querySelectorAll('.field textarea')].map((x,i)=>x.previousElementSibling.textContent+'\n'+x.value).join('\n\n')+'\n\nDELIVERABLES\n'+[...document.querySelectorAll('#deliverables label')].map((x,i)=>( $('d'+i).checked?'[x] ':'[ ] ')+x.innerText).join('\n')+'\n\nCLIENT QUESTIONS\n'+[...document.querySelectorAll('#questions li')].map((x,i)=>(i+1)+'. '+x.innerText).join('\n')+'\n\n'+data.notice}async function copy(t,b){try{await navigator.clipboard.writeText(t);let old=b.textContent;b.textContent='Copied ✓';setTimeout(()=>b.textContent=old,1300)}catch{alert('Clipboard blocked. Please select and copy manually.')}}$('copybrief').onclick=e=>copy(brief(),e.currentTarget);$('copyq').onclick=e=>copy([...document.querySelectorAll('#questions li')].map((x,i)=>(i+1)+'. '+x.innerText).join('\n'),e.currentTarget);$('reset').onclick=()=>{$('request').value='';$('count').textContent='0 / 12,000';$('results').classList.add('hidden');window.scrollTo({top:0,behavior:'smooth'})};


// Guided clarification → visual preview → human approval → starter ZIP.
let answers=[], currentQuestion=null, approved=false, previewRevision=0;
function currentBrief(){
  return [...document.querySelectorAll('.field textarea')].map((el,i)=>({
    label:el.previousElementSibling.textContent.trim(),
    value:el.value.trim()
  }));
}
function unresolvedPayload(){
  return {
    original_request:data.original_request,
    missing:data.missing||[],
    unclear:data.unclear||[],
    answered:answers
  };
}
async function loadNextQuestion(){
  $('guidedError').textContent='';
  $('nextQuestion').textContent='Finding the next important decision…';
  $('questionReason').textContent='';
  $('submitAnswer').disabled=true;
  try{
    const r=await fetch('/api/next-question',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(unresolvedPayload())});
    if(!r.ok) throw Error('Could not prepare the next question.');
    currentQuestion=await r.json();
    if(currentQuestion.complete){
      $('nextQuestion').textContent='All identified questions have been addressed.';
      $('questionReason').textContent='You can now prepare a visual preview. Any skipped items will remain marked as unresolved.';
      $('answer').classList.add('hidden');$('submitAnswer').classList.add('hidden');$('skipQuestion').classList.add('hidden');
    }else{
      $('nextQuestion').textContent=currentQuestion.question;
      $('questionReason').textContent=currentQuestion.reason||'Your answer helps define the project scope.';
      $('answer').classList.remove('hidden');$('submitAnswer').classList.remove('hidden');$('skipQuestion').classList.remove('hidden');
    }
    $('progress').textContent=answers.length+' response(s) recorded';
  }catch(e){$('guidedError').textContent=e.message}
  finally{$('submitAnswer').disabled=false}
}
function logAnswers(){
  $('answerLog').innerHTML=answers.map((a,i)=>'<div class="answer-row"><b>'+esc(a.field)+'</b><p>'+esc(a.answer||'Left unresolved — needs client confirmation')+'</p></div>').join('');
}
function addAnswer(answer){
  const field=(currentQuestion&&currentQuestion.question)||'Clarification';
  answers.push({field,question:field,answer});
  logAnswers();$('answer').value='';loadNextQuestion();
}
$('submitAnswer').onclick=()=>{const value=$('answer').value.trim();if(!value){$('guidedError').textContent='Add an answer or choose “Leave unresolved”.';return}addAnswer(value)};
$('skipQuestion').onclick=()=>addAnswer('');
$('makePreview').onclick=()=>{buildPreview();$('previewPanel').classList.remove('hidden');$('previewPanel').scrollIntoView({behavior:'smooth'})};
function buildPreview(){
  approved=false;$('builderPanel').classList.add('hidden');$('approvalState').textContent='Preview updated. Approval is required before starter generation.';
  const projectName=(currentBrief().find(x=>/project overview|overview|project name/i.test(x.label))||{}).value||'Your project preview';
  const confirmed=(data.confirmed||[]).map(x=>x.text);
  const deliverables=(data.deliverables||[]).map(x=>x.item);
  const unresolved=(data.missing||[]).filter(x=>!answers.some(a=>a.field.toLowerCase().includes(String(x.field).toLowerCase())&&a.answer));
  const note=unresolved.length?unresolved.length+' decision(s) remain unresolved. They are shown as To be confirmed; no assumptions have been filled in.':'No original missing fields remain unanswered. Review the preview carefully.';
  $('previewNotes').textContent=note;
  const sections=deliverables.map((x,i)=>'<section><h2>'+esc(x)+'</h2><p>Proposed content area — confirm details before implementation.</p></section>').join('');
  const reqs=confirmed.map(x=>'<li>'+esc(x)+'</li>').join('');
  const pending=unresolved.map(x=>'<li><strong>'+esc(x.field)+':</strong> To be confirmed — '+esc(x.question)+'</li>').join('');
  const answerHtml=answers.filter(x=>x.answer).map(x=>'<li><strong>'+esc(x.question)+'</strong><br>'+esc(x.answer)+'</li>').join('');
  const doc='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0;background:#f5f7fb;color:#1d2c43;font:15px Arial;line-height:1.6}header{padding:18px 7%;background:white;display:flex;justify-content:space-between;border-bottom:1px solid #dfe6ef}main{max-width:850px;margin:35px auto;padding:0 18px}.hero,section{background:white;border:1px solid #dfe6ef;border-radius:14px;padding:24px;margin:14px 0}.tag{color:#315be8;font-size:11px;letter-spacing:1px;font-weight:bold}h1{font-size:38px;line-height:1.15}h2{font-size:19px}li{margin:8px 0}.pending{background:#fff8e9;border-color:#efddb4}.foot{color:#718096;font-size:12px;text-align:center;padding:20px}</style></head><body><header><b>PROJECT PREVIEW</b><span>BriefReady · Draft '+(++previewRevision)+'</span></header><main><div class="hero"><p class="tag">CONCEPT PREVIEW · NOT FINAL</p><h1>'+esc(projectName)+'</h1><p>'+esc(data.original_request)+'</p></div><section><h2>Confirmed requirements</h2><ul>'+reqs+'</ul></section><section><h2>Client clarifications</h2><ul>'+answerHtml+'</ul></section><section class="pending"><h2>Still to be confirmed</h2><ul>'+pending+'</ul></section>'+sections+'<p class="foot">This preview represents the agreed direction only. Production functionality, integrations and data handling require implementation and testing.</p></main></body></html>';
  $('previewFrame').srcdoc=doc;
}
$('requestChanges').onclick=()=>{$('changeBox').classList.toggle('hidden');$('approvalState').textContent='Changes requested. Edit the relevant brief or clarification, then update the preview.'};
$('applyChanges').onclick=()=>{const change=$('changeRequest').value.trim();if(!change){$('approvalState').textContent='Describe the requested change first.';return}answers.push({field:'Requested preview change',question:'Requested preview change',answer:change});logAnswers();$('changeRequest').value='';$('changeBox').classList.add('hidden');buildPreview()};
$('approveScope').onclick=()=>{approved=true;$('approvalState').textContent='Scope approved in this session. You can now generate the starter ZIP.';$('builderPanel').classList.remove('hidden');$('downloadStarter').disabled=false;$('builderPanel').scrollIntoView({behavior:'smooth'})};
$('downloadStarter').onclick=async()=>{
  if(!approved){$('buildError').textContent='Approve the scope first.';return}
  const btn=$('downloadStarter');btn.disabled=true;btn.textContent='Generating…';$('buildError').textContent='';
  try{
    const brief=currentBrief();
    const overview=(brief.find(x=>/overview/i.test(x.label))||{}).value||brief.map(x=>x.label+': '+x.value).join('\n');
    const payload={
      project_name:$('projectName').value.trim()||'My Project',
      overview,confirmed:(data.confirmed||[]).map(x=>x.text),
      clarifications:answers,deliverables:(data.deliverables||[]).map(x=>x.item),approved
    };
    const r=await fetch('/api/build',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    if(!r.ok){const p=await r.json().catch(()=>({}));throw Error(p.detail||'Starter generation failed.')}
    const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download=(payload.project_name.toLowerCase().replace(/[^a-z0-9]+/g,'-')||'project')+'-starter.zip';
    document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
    btn.textContent='Starter downloaded ✓';
  }catch(e){$('buildError').textContent=e.message;btn.disabled=false;btn.textContent='Download starter ZIP'}
};
const originalRender=render;
render=function(){originalRender();$('guided').classList.remove('hidden');answers=[];approved=false;$('previewPanel').classList.add('hidden');$('builderPanel').classList.add('hidden');$('guided').scrollIntoView({behavior:'smooth'});logAnswers();loadNextQuestion()};
