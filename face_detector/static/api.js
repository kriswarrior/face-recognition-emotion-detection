"use strict";
async function showReference(){
  const response=await fetch("/openapi.json");
  if(!response.ok)throw new Error("No se pudo obtener el esquema OpenAPI");
  const schema=await response.json();
  for(const [path,methods] of Object.entries(schema.paths)){
    for(const [method,operation] of Object.entries(methods)){
      const card=document.createElement("details");card.className="panel api-endpoint";
      const title=document.createElement("summary");title.textContent=`${method.toUpperCase()} ${path} · ${operation.summary||""}`;
      const pre=document.createElement("pre");pre.textContent=JSON.stringify(operation,null,2);
      card.append(title,pre);document.getElementById("api-paths").append(card);
    }
  }
  for(const [name,definition] of Object.entries(schema.components?.schemas||{})){
    const card=document.createElement("details");card.className="panel api-endpoint";
    const title=document.createElement("summary");title.textContent=name;
    const pre=document.createElement("pre");pre.textContent=JSON.stringify(definition,null,2);
    card.append(title,pre);document.getElementById("api-schemas").append(card);
  }
}
showReference().catch(error=>{document.getElementById("api-paths").textContent=error.message;});
