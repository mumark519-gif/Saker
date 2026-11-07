import { useEffect, useRef, useState } from "react";
import { searchPlatform, type PlatformSearchGroup, type PlatformSearchItem } from "../lib/api";

export default function PlatformSearchResults({ query, onSelect }: {
  query:string; onSelect:(item:PlatformSearchItem)=>void;
}) {
  const [groups,setGroups]=useState<PlatformSearchGroup[]>([]);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [retry,setRetry]=useState(0);
  const [paging,setPaging]=useState<string|null>(null);
  const generation=useRef(0);
  const offsets=useRef<Record<string,number>>({});
  const pageLock=useRef(false);
  useEffect(()=>{
    let live=true;
    generation.current+=1; offsets.current={};pageLock.current=false;setPaging(null);
    setGroups([]); setError(null);
    if(query.trim().length<2) { setLoading(false); return; }
    setLoading(true);
    const timer=window.setTimeout(()=>{
      void searchPlatform(query.trim()).then(result=>{if(live)setGroups(result.groups);})
        .catch(()=>{if(live)setError("Content search is unavailable. Navigation still works.");})
        .finally(()=>{if(live)setLoading(false);});
    },250);
    return ()=>{live=false;generation.current+=1;window.clearTimeout(timer);};
  },[query,retry]);
  const loadMore=async(group:PlatformSearchGroup)=>{
    if(pageLock.current)return;
    pageLock.current=true;
    const current=generation.current;
    const offset=(offsets.current[group.type]||0)+5;
    setPaging(group.type);setError(null);
    try {
      const result=await searchPlatform(query.trim(),{group:group.type,offset});
      if(current!==generation.current)return;
      const page=result.groups.find(value=>value.type===group.type);
      if(!page)throw new Error("Missing search group");
      offsets.current[group.type]=offset;
      setGroups(values=>values.map(value=>value.type!==group.type?value:{...value,has_more:page.has_more,
        items:[...value.items,...page.items.filter(item=>!value.items.some(existing=>existing.id===item.id))]}));
    }catch{if(current===generation.current)setError("More results could not be loaded. Try Load more again.");}
    finally{if(current===generation.current){pageLock.current=false;setPaging(null);}}
  };
  if(query.trim().length<2)return null;
  return <section aria-label="Content search results" aria-busy={loading}>
    {loading&&<p role="status">Searching saved content…</p>}
    {error&&<div role="alert">{error}<button onClick={()=>setRetry(value=>value+1)}>Retry search</button></div>}
    {!loading&&!error&&!groups.some(group=>group.items.length)&&<p>No matching content.</p>}
    {groups.filter(group=>group.items.length>0).map(group=><div key={group.type}>
      <small>{group.type}</small>
      {group.items.map(item=><button key={item.id} onClick={()=>onSelect(item)}
        title={item.title}><span>{item.title.slice(0,100)}</span><kbd>{item.status||`Open ${item.surface}`}</kbd></button>)}
      {group.has_more&&<button disabled={paging!==null} onClick={()=>void loadMore(group)}>
        {paging===group.type?"Loading…":`Load more ${group.type}`}</button>}
    </div>)}
  </section>;
}
