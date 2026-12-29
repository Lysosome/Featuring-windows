
// Windows host. Stands in for the WebKit message handler that the Mac app provides.
window.webkit={messageHandlers:{host:{postMessage:message=>window.pywebview?.api?.post?.(message)}}}
{
 let depth=0
 const files=e=>e.dataTransfer?.types.includes('Files'),mark=on=>document.body.classList.toggle('drag',on)
 document.addEventListener('dragenter',e=>{e.preventDefault();if(files(e)){depth++;mark(true)}})
 document.addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect=files(e)?'copy':'none'})
 document.addEventListener('dragleave',()=>{depth=Math.max(0,depth-1);if(!depth)mark(false)})
 document.addEventListener('drop',e=>{e.preventDefault();depth=0;mark(false)})
}
