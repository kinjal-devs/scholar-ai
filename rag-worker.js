/* Local retrieval worker: chunk notes, embed them, and rank by cosine similarity. */
let extractorPromise;
let chunks=[];
let vectors=[];
const MODEL="mixedbread-ai/mxbai-embed-xsmall-v1";
const CHUNK=400, OVERLAP=60;
const send=(type,extra={})=>self.postMessage({type,...extra});
async function extractor(){
  if(!extractorPromise){
    extractorPromise=(async()=>{
      send("progress",{message:"Loading embedding model. First use downloads model files."});
      const {pipeline,env}=await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.2");
      env.allowLocalModels=false; env.useBrowserCache=true;
      return pipeline("feature-extraction",MODEL,{dtype:"q8",progress_callback:p=>{
        if(p.status==="progress"){
          const pct=p.total?Math.round(p.loaded/p.total*100):null;
          send("progress",{message:`Downloading ${p.file||"embedding model"}${pct===null?"":` · ${pct}%`}`});
        }else if(p.status)send("progress",{message:`Embedding model: ${p.status}`});
      }});
    })();
  }
  return extractorPromise;
}
function split(text){
  const clean=text.replace(/\r/g,"").trim(),out=[];let start=0;
  while(start<clean.length){
    let end=Math.min(start+CHUNK,clean.length);
    if(end<clean.length){const b=clean.lastIndexOf(" ",end);if(b>start+CHUNK*.65)end=b;}
    const value=clean.slice(start,end).trim();if(value)out.push({id:`S${out.length+1}`,text:value});
    if(end>=clean.length)break;start=Math.max(end-OVERLAP,start+1);
  }return out;
}
function normalize(a){const n=Math.sqrt(a.reduce((s,v)=>s+v*v,0))||1;return a.map(v=>v/n);}
async function embed(text,pipe){const result=await pipe(text,{pooling:"mean",normalize:true});return normalize(Array.from(result.data));}
function cosine(a,b){let s=0;for(let i=0;i<Math.min(a.length,b.length);i++)s+=a[i]*b[i];return s;}
self.addEventListener("message",async e=>{
  const d=e.data||{};
  try{
    if(d.type==="index"){
      const pipe=await extractor();chunks=split(d.text||"");vectors=[];
      for(let i=0;i<chunks.length;i++){send("progress",{message:`Embedding passage ${i+1} of ${chunks.length}…`});vectors.push(await embed(chunks[i].text,pipe));}
      send("indexed",{chunks});
    }else if(d.type==="retrieve"){
      if(!chunks.length){send("retrieved",{question:d.question,sources:[],maxScore:0});return;}
      const pipe=await extractor(),q=await embed(d.question,pipe);
      const ranked=chunks.map((c,i)=>({...c,score:cosine(q,vectors[i])})).sort((a,b)=>b.score-a.score).slice(0,5);
      send("retrieved",{question:d.question,sources:ranked,maxScore:ranked[0]?.score||0});
    }
  }catch(err){send("error",{message:/memory|allocation|oom/i.test(err.message||"")?"Embedding model ran out of memory. Try fewer notes or another browser.":`Librarian error: ${err.message||"unknown error"}`});}
});