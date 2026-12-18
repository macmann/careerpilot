"use client";

import {useQuery, useQueryClient, useMutation} from "@tanstack/react-query";
import {useState} from "react";
import {api} from "@/lib/api";
import {useIdentity} from "./shell";
import {ErrorMessage} from "./ui";

type Site={title:string; employer:string; city:string; employment:string; url:string};
type Scope={role:string;city:string;employment:string;minimum:number;daily:number;pending:number};
type Status={used:number;available:boolean; confirmed:boolean;version:number;scope?:Scope;destinations:Site[]};
type Review={scope:Scope;sites:Site[];review:string;constraints:string;schedule:{timezone:string;weekdays:number[];from_time:string;until_time:string}};
const path="/agent/delegation";

export function Delegation({compact=false}:{compact?:boolean}) {
  const identity=useIdentity();
  const client=useQueryClient();
  const headers={"x-csrf-token":identity.csrf};
  const {data,error}=useQuery({queryKey:["agent","delegation"],queryFn:()=>api<Status>(path),refetchInterval:30000});
  const [transfer,setTransfer]=useState(false);
  const [submit,setSubmit]=useState(false);
  const review=useMutation({mutationFn:(scope:Scope)=>api<Review>(path+"/review",{method:"POST",headers,body:JSON.stringify(scope)}),
    onMutate:()=>{setTransfer(false);setSubmit(false)}});
  const plan=review.data;
  const write=useMutation({mutationFn:(revoke:boolean)=>api(path,{method:revoke?"DELETE":"PUT",headers,
    body:revoke?undefined:JSON.stringify({...plan?.scope,review:plan?.review,transfer,submit})}),
    onSuccess:()=>{review.reset();void client.invalidateQueries({queryKey:["agent-inbox"]});void client.invalidateQueries({queryKey:["agent"]});void client.invalidateQueries({queryKey:["applications"]})}});
  if (!data) return compact?null:<ErrorMessage error={error}/>;
  const label=data.confirmed?"Autopilot · delegation "+data.version:data.available?"Autopilot requires confirmation":"Autopilot unavailable";
  const limit=data.confirmed&&data.scope&&data.used>=data.scope.daily;
  if(compact) return data.confirmed?<p><strong>{label}</strong> · {data.scope?.role} · {data.used} of {data.scope?.daily} daily slots used · {limit?"Workload limit reached":"Only approved employer forms while active"}</p>:null;
  return <section className="form dashboard-section">
    <h3>{label}</h3>
    {limit&&<p role="status">Workload limit reached. New automatic submissions will wait.</p>}
    <p>Find jobs for me uses discovery and assessment. Prepare applications for me uses supervised mode. Save your schedule and limits above before delegating. Changing those settings revokes delegation.</p>
    {!data.available&&<p>No verified applicant portal is available for automatic submission. You can still prepare applications and review them yourself.</p>}
    {data.scope&&<><p>{data.scope.role} · {data.scope.city}, Germany · {data.scope.employment} · minimum {data.scope.minimum}% · {data.scope.daily} daily · {data.scope.pending} pending</p>
    <button className="button" disabled={write.isPending} onClick={()=>write.mutate(true)}>Revoke delegation</button></>}
    {data.available&&<form className="form" onChange={()=>review.reset()} onSubmit={event=>{
      event.preventDefault();
      const f=new FormData(event.currentTarget);
      const site=data.destinations[Number(f.get("destination"))];
      review.mutate({role:site.title,city:site.city,employment:site.employment,minimum:Number(f.get("minimum")),daily:Number(f.get("daily")),pending:Number(f.get("pending"))});
    }}>
      <label>Role and location<select name="destination" required>{data.destinations.map((s,i)=><option key={s.url} value={i}>{s.title} · {s.city}, Germany · {s.employment}</option>)}</select></label>
      <div className="field-grid">
      <label>Minimum match (%)<input type="number" required name="minimum" defaultValue={90} min={1} max={100}/></label>
      <label>Daily submissions<input type="number" required name="daily" defaultValue={5} min={1} max={20}/></label>
      <label>Maximum pending<input type="number" required name="pending" defaultValue={5} min={1} max={100}/></label>
      </div>
      <button className="button" disabled={review.isPending||write.isPending}>Review delegation</button>
    </form>}
    {plan&&data.available&&<div className="form">
      <strong>Review automatic applications</strong>
      <p>{plan.scope.role} · {plan.scope.city} · {plan.scope.employment} · at least {plan.scope.minimum}% · {plan.scope.daily} per day · {plan.scope.pending} pending</p>
      <p>{plan.schedule.weekdays.map(i=>["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][i]).join(", ")} · {plan.schedule.from_time.slice(0,5)}–{plan.schedule.until_time.slice(0,5)} {plan.schedule.timezone}</p>
      <p>{plan.constraints}</p>
      {plan.sites.map(s=><p key={s.url} style={{overflowWrap:"anywhere"}}>{s.employer} · {s.url}</p>)}
      <label className="check"><input type="checkbox" checked={transfer} onChange={e=>setTransfer(e.target.checked)}/>Allow transfer of my verified name, email and approved CV to these destinations.</label>
      <label className="check"><input type="checkbox" checked={submit} onChange={e=>setSubmit(e.target.checked)}/>Submit eligible applications automatically while my agent is active.</label>
      <button className="button primary" disabled={!transfer||!submit||write.isPending} onClick={()=>write.mutate(false)}>Confirm Autopilot</button>
    </div>}
    <ErrorMessage error={review.error??write.error}/>
  </section>;
}

type Registry={enabled:boolean;supervised:boolean;autonomous:boolean;permission_reference:string;destinations:Site[]};
export function ApplicantSettings(){
  const identity=useIdentity();
  const path="/platform/applicant";
  const {data,refetch,error}=useQuery({queryKey:["platform","applicant"],queryFn:()=>api<{policy?:Registry;gates:Record<string,boolean>}>(path)});
  const save=useMutation({mutationFn:(body:unknown)=>api(path,{method:"PUT",headers:{"x-csrf-token":identity.csrf},body:JSON.stringify(body)}),onSuccess:()=>{void refetch()}});
  const policy=data?.policy;
  return <details>
    <summary>Direct employer forms</summary>
    <p>Only add destinations with written permission. Changing this registry invalidates previous delegations. Login and saved credentials are disabled.</p>
    <ErrorMessage error={error??save.error}/>
    {data&&<form key={JSON.stringify(policy)} className="form" onSubmit={event=>{
      event.preventDefault();
      const f=new FormData(event.currentTarget);
      const input=event.currentTarget.elements.namedItem("sites") as HTMLTextAreaElement;
      try{
        const destinations=JSON.parse(input.value);
        save.mutate({destinations,permission_reference:f.get("reference"),enabled:f.has("enabled"),supervised:f.has("supervised"),autonomous:f.has("autonomous")});
      }catch{input.setCustomValidity("Enter a JSON array of approved destinations.");input.reportValidity()}
    }}>
      <p>Deployment gates · {Object.entries(data.gates).map(([k,v])=>k+" "+(v?"on":"off")).join(" · ")}</p>
      <label>Permission reference<input required maxLength={120} name="reference" defaultValue={policy?.permission_reference}/></label>
      <label>Approved destinations (JSON array)<textarea name="sites" rows={8} required onInput={e=>e.currentTarget.setCustomValidity("")} defaultValue={JSON.stringify(policy?.destinations??[],null,2)}/></label>
      <small>Each entry needs url, employer, title, city, country (DE), employment (full-time or part-time) and sha256 of the approved HTML.</small>
      <label className="check"><input name="enabled" type="checkbox" defaultChecked={policy?.enabled}/>Allow restricted form inspection</label>
      <label className="check"><input name="supervised" type="checkbox" defaultChecked={policy?.supervised}/>Allow individually approved applications</label>
      <label className="check"><input name="autonomous" type="checkbox" defaultChecked={policy?.autonomous}/>Allow candidate delegation</label>
      <button className="button" disabled={save.isPending}>Save employer permissions</button>
      {save.isSuccess&&<p role="status">Employer permissions saved.</p>}
    </form>}
  </details>;
}
