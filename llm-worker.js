/* Local Tutor worker powered by WebLLM. No API key or application server. */
let engine=null,controller=null,loading=false;
const MODELS={lite:"Llama-3.2-1B-Instruct-q4f16_1-MLC",balanced:"Llama-3.2-3B-Instruct-q4f16_1-MLC",power:"Llama-3.1-8B-Instruct-q4f16_1-MLC"};
const send=(type,extra={})=>self.postMessage({type,...extra});
async function load(tier){
  const model=MODELS[tier]||MODELS.balanced;
  if(engine&&engine.modelId===model)return engine;
  if(!navigator.gpu)throw Error("WebGPU is unavailable. Retrieval still works, but local text generation needs a supported browser and device.");
  if(loading)throw Error("A model is already loading.");loading=true;
  try{
    send("progress",{message:`Preparing ${tier} model. First download can be large.`});
    const webllm=await import("https://esm.run/@mlc-ai/web-llm");
    const next=await webllm.CreateMLCEngine(model,{initProgressCallback:p=>send("progress",{message:p.text||"Downloading model…",progress:p.progress})});
    next.modelId=model;engine=next;return engine;
  }catch(err){
    const msg=/memory|allocation|oom/i.test(err.message||"")?"Model exceeded available memory. Choose Lite or close other heavy tabs.":`Tutor could not load: ${err.message||"unknown error"}`;
    send("notice",{message:msg});throw Error(msg);
  }finally{loading=false;}
}
self.addEventListener("message",async e=>{
  const d=e.data||{};
  if(d.type==="abort"){controller?.abort();return;}
  if(d.type==="download-confirmation"){return;}
  if(d.type!=="generate")return;
  try{
    const tier=d.tier||"balanced",model=MODELS[tier]||MODELS.balanced;
    if(!engine||engine.modelId!==model){
      const estimate=tier==="power"?"several GB":tier==="lite"?"about 1–2 GB":"about 2–3 GB";
      const accepted=await new Promise(resolve=>{
        const handler=ev=>{if(ev.data?.type==="download-confirmation"){self.removeEventListener("message",handler);resolve(!!ev.data.accepted);}};
        self.addEventListener("message",handler);send("confirm-download",{estimate,tier});
      });
      if(!accepted){send("notice",{message:"Model download cancelled. Your indexed notes remain available."});send("done");return;}
    }
    const tutor=await load(tier);controller=new AbortController();
    const stream=await tutor.chat.completions.create({messages:[{role:"system",content:d.systemPrompt},{role:"user",content:d.payload}],temperature:.15,stream:true},{signal:controller.signal});
    for await(const part of stream){const token=part.choices?.[0]?.delta?.content;if(token)send("token",{token});}
    send("done");
  }catch(err){if(err.name==="AbortError")send("done");else send("error",{message:err.message||"Tutor generation failed."});}
  finally{controller=null;}
});