"use strict";
const $=id=>document.getElementById(id);
let demo=null, step=-1, selected=null;
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
function render(){
  $("progress").replaceChildren(...Array.from({length:6},(_,i)=>node("span","",i<=step?"done":"")));
  if(step<0){$("number").textContent="";$("stepTitle").textContent="Ready to discover?";$("description").textContent="Run the demo to import a sample Exa-format response, then walk through the handoff.";$("advance").textContent="Run demo →";$("status").textContent="No data loaded.";$("count").textContent="";$("rows").replaceChildren(node("p","Results appear here after discovery.","muted"));$("details").replaceChildren(node("p","Select an opportunity to inspect its source and review history.","muted"));$("raw").textContent="Run the demo to view results.";return;}
  const s=demo.steps[step];
  $("number").textContent="Step "+(step+1)+" / "+demo.steps.length;
  $("stepTitle").textContent=s.title;$("description").textContent=s.description;
  $("advance").textContent=step===demo.steps.length-1?"Replay from start ↺":"Next step →";
  $("status").textContent=["2 new · 1 duplicate collapsed","Review recorded · source quotations saved","Competing claim refused","0 new · 3 unchanged","1 changed · previous review stale","Agent B owns the record · history retained"][step];
  $("count").textContent="("+s.rows.length+")";
  if(!s.rows.some(r=>r.id===selected))selected=s.rows.find(r=>r.source_url.includes("26-001"))?.id??s.rows[0].id;
  $("rows").replaceChildren(...s.rows.map(r=>{const b=node("button","","row"+(r.id===selected?" selected":""));b.append(node("span",r.status+(r.review_stale?" · REVIEW STALE":""),"pill"+(r.review_stale?" warn":"")),node("div",r.title),node("small",r.owner?"Owner: "+r.owner:"Unclaimed"),node("small",r.source_url));b.addEventListener("click",()=>{selected=r.id;render()});b.setAttribute("aria-pressed",String(r.id===selected));return b;}));
  const r=s.rows.find(r=>r.id===selected), detail=$("details"), snapshot=r.evidence.snapshots[0], review=r.evidence.reviews[0];
  detail.replaceChildren(node("span",r.evidence.snapshots.length+" source version(s)","pill"),node("div",r.title,"details-title"),node("blockquote",snapshot.text));
  if(review){detail.append(node("p",r.review_stale?"Prior deadline (stale): "+review.deadline:"Reviewed deadline: "+review.deadline,r.review_stale?"warn":"muted"),node("blockquote",review.deadline_quote),node("p","Eligibility: "+review.eligibility,"muted"));}
  detail.append(node("p",r.evidence.events.length+" audit trail events · "+snapshot.origin,"muted"));
  $("raw").textContent=JSON.stringify(s,null,2);
}
$("advance").addEventListener("click",async()=>{
  if(step>=0){step=step===demo.steps.length-1?0:step+1;render();return;}
  $("advance").disabled=true;$("status").textContent="Running the Python ledger…";
  try{const response=await fetch("/api/demo");if(!response.ok)throw new Error("HTTP "+response.status);demo=await response.json();if(!Array.isArray(demo.steps)||demo.steps.length!==6)throw new Error("Unexpected demo response");step=0;render();}
  catch(err){$("status").textContent="Demo could not run. Please retry. ("+err.message+")";}finally{$("advance").disabled=false;}
});
$("restart").addEventListener("click",()=>{step=-1;selected=null;demo=null;render()});
render();
