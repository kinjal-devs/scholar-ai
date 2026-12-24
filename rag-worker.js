/* Local retrieval worker: chunk notes, embed them, and rank by cosine similarity. */
let extractorPromise;
let chunks=[];
let vectors=[];
let activeRequestId=null;
const MODEL="mixedbread-ai/mxbai-embed-xsmall-v1";
const CHUNK=400, OVERLAP=60;
const send=(type,requestId,extra={})=>self.postMessage({type,requestId,...extra});
const isActive=requestId=>requestId!==null&&requestId===activeRequestId;
async function extractor(requestId){
  if(!extractorPromise){
    extractorPromise=(async()=>{
      send("progress",requestId,{message:"Loading embedding model. First use downloads model files."});
      const {pipeline,env}=await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.2");
      env.allowLocalModels=false; env.useBrowserCache=true;
      return pipeline("feature-extraction",MODEL,{dtype:"q8",progress_callback:p=>{
        if(p.status==="progress"){
          const pct=p.total?Math.round(p.loaded/p.total*100):null;
          send("progress",requestId,{message:`Downloading ${p.file||"embedding model"}${pct===null?"":` · ${pct}%`}`});
        }else if(p.status)send("progress",requestId,{message:`Embedding model: ${p.status}`});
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
  if(d.type==="cancel"){if(d.requestId===activeRequestId)activeRequestId=null;return;}
  if(d.type!=="index"&&d.type!=="retrieve")return;
  const requestId=d.requestId;activeRequestId=requestId;
  try{
    if(d.type==="index"){
      const pipe=await extractor(requestId);if(!isActive(requestId))return;
      const nextChunks=split(d.text||""),nextVectors=[];
      for(let i=0;i<nextChunks.length;i++){
        if(!isActive(requestId))return;
        send("progress",requestId,{message:`Embedding passage ${i+1} of ${nextChunks.length}…`});
        nextVectors.push(await embed(nextChunks[i].text,pipe));
      }
      if(!isActive(requestId))return;
      chunks=nextChunks;vectors=nextVectors;send("indexed",requestId,{chunks});
    }else{
      if(!chunks.length){send("retrieved",requestId,{question:d.question,sources:[],maxScore:0});return;}
      const indexedChunks=chunks.slice(),indexedVectors=vectors.slice();
      const pipe=await extractor(requestId);if(!isActive(requestId))return;
      const q=await embed(d.question,pipe);if(!isActive(requestId))return;
      const ranked=indexedChunks.map((c,i)=>({...c,score:cosine(q,indexedVectors[i])})).sort((a,b)=>b.score-a.score).slice(0,5);
      send("retrieved",requestId,{question:d.question,sources:ranked,maxScore:ranked[0]?.score||0});
    }
  }catch(err){
    if(isActive(requestId))send("error",requestId,{message:/memory|allocation|oom/i.test(err.message||"")?"Embedding model ran out of memory. Try fewer notes or another browser.":`Librarian error: ${err.message||"unknown error"}`});
  }
});