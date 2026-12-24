/* Local Tutor worker powered by WebLLM. No API key or application server. */
let engine=null,controller=null,loadingPromise=null,activeRequestId=null,pendingConfirmationResolve=null;
const MODELS={lite:"Llama-3.2-1B-Instruct-q4f16_1-MLC",balanced:"Llama-3.2-3B-Instruct-q4f16_1-MLC",power:"Llama-3.1-8B-Instruct-q4f16_1-MLC"};
const send=(type,requestId,extra={})=>self.postMessage({type,requestId,...extra});
async function load(tier,requestId){
  const model=MODELS[tier]||MODELS.lite;
  if(engine&&engine.modelId===model)return engine;
  if(!navigator.gpu)throw Error("WebGPU is unavailable. Retrieval still works, but local text generation needs a supported browser and device.");
  while(loadingPromise){
    await loadingPromise;
    if(engine&&engine.modelId===model)return engine;
  }
  const task=(async()=>{
    send("progress",requestId,{message:`Preparing ${tier} model. First download can be large.`});
    const webllm=await import("https://esm.run/@mlc-ai/web-llm");
    const next=await webllm.CreateMLCEngine(model,{initProgressCallback:p=>{
      if(activeRequestId===requestId)send("progress",requestId,{message:p.text||"Downloading model…",progress:p.progress});
    }});
    next.modelId=model;engine=next;return engine;
  })();
  loadingPromise=task;
  try{return await task;}
  finally{if(loadingPromise===task)loadingPromise=null;}
}
self.addEventListener("message",async e=>{
  const d=e.data||{};
  if(d.type==="abort"){
    if(d.requestId===activeRequestId){
      activeRequestId=null;controller?.abort();
      if(pendingConfirmationResolve){pendingConfirmationResolve(false);pendingConfirmationResolve=null;}
    }
    return;
  }
  if(d.type==="download-confirmation")return;
  if(d.type!=="generate")return;
  if(activeRequestId!==null&&activeRequestId!==d.requestId){
    controller?.abort();
    if(pendingConfirmationResolve){pendingConfirmationResolve(false);pendingConfirmationResolve=null;}
  }
  activeRequestId=d.requestId;
  const requestId=d.requestId, current=()=>activeRequestId===requestId;
  let localController=null;
  try{
    const tier=d.tier||"lite",model=MODELS[tier]||MODELS.lite;
    if(!engine||engine.modelId!==model){
      const estimate=tier==="power"?"several GB":tier==="lite"?"about 1–2 GB":"about 2–3 GB";
      const accepted=await new Promise(resolve=>{
        pendingConfirmationResolve=resolve;
        const handler=ev=>{
          if(ev.data?.type==="download-confirmation"&&ev.data.requestId===requestId){
            self.removeEventListener("message",handler);
            if(pendingConfirmationResolve===resolve)pendingConfirmationResolve=null;
            resolve(!!ev.data.accepted);
          }
        };
        self.addEventListener("message",handler);send("confirm-download",requestId,{estimate,tier});
      });
      if(!current())return;
      if(!accepted){send("notice",requestId,{message:"Model download cancelled. Your indexed notes remain available."});send("done",requestId);return;}
    }
    const tutor=await load(tier,requestId);if(!current())return;
    localController=new AbortController();controller=localController;
    const stream=await tutor.chat.completions.create({messages:[{role:"system",content:d.systemPrompt},{role:"user",content:d.payload}],temperature:.15,stream:true},{signal:localController.signal});
    for await(const part of stream){
      if(!current())return;
      const token=part.choices?.[0]?.delta?.content;if(token)send("token",requestId,{token});
    }
    if(current())send("done",requestId);
  }catch(err){
    if(current()){
      if(err.name==="AbortError")send("done",requestId);
      else send("error",requestId,{message:err.message||"Tutor generation failed."});
    }
  }finally{if(controller===localController)controller=null;}
});