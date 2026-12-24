'use strict';
const $=id=>document.getElementById(id), send=(action,value,more={})=>window.webkit.messageHandlers.host.postMessage({action,value:value??'',...more})
const state={ready:false,busy:'ready',slot:'wav',position:0,library:[],voice:'',model:'',index:'',pitch:0,mix:30,playing:false}
const fmt=n=>n<=-120?'−∞':n.toFixed(2), pct=(x,a=0,b=1)=>Math.min(b,Math.max(a,x))
const colors=k=>getComputedStyle(document.body).getPropertyValue('--'+k).trim()
function texture(){
 const c=document.createElement('canvas');c.width=170;c.height=128
 const ctx=c.getContext('2d'),pixels=ctx.createImageData(c.width,c.height),d=pixels.data
 for(let i=0;i<d.length;i+=4){d[i]=d[i+1]=d[i+2]=Math.random()*255;d[i+3]=225}
 ctx.putImageData(pixels,0,0)
 document.body.style.setProperty('--grain','url('+c.toDataURL()+')')
 document.querySelectorAll('.vent').forEach(el=>el.innerHTML='<i></i>'.repeat(4))
}
function skin(){
 const i=$('skin').selectedIndex
 document.body.dataset.skin=i
 document.body.classList.toggle('digital',i>=1&&i<=3)
 draw()
}
$('skin').onchange=()=>{skin();send('skin',$('skin').value)}
function knob(id,title,min,max,reset,step){
 const el=document.createElement('div');el.className='dial';el.id=id
 let ticks=''
 for(let i=-12;i<=12;i++)ticks+='<path transform="rotate('+(i*11)+' 50 50)" d="M50,1 v'+(i%3?3:5)+'" stroke="'+(i===0?'var(--accent)':'var(--ink)')+'" stroke-width="'+(i%3?1:1.7)+'"/>'
 el.innerHTML='<label for="'+id+'value">'+title+'</label><div class="rotary" title="Drag vertically. Double-click to reset."><svg viewBox="0 0 100 100">'+ticks+'</svg><div class="wheel"><div class="marker"></div></div></div><div class="buttons"><button aria-label="Decrease '+title+'">−</button><input id="'+id+'value" aria-label="'+title+'"><button aria-label="Increase '+title+'">+</button></div>'
 $('knobs').append(el)
 const dial=el.querySelector('.rotary'),field=el.querySelector('input'),[minus,plus]=el.querySelectorAll('button')
 const set=n=>{
  state[id]=Number.isFinite(n)?pct(Math.round(n),min,max):state[id]
  field.value=id==='mix'?state[id]+'%':(state[id]>0?'+':'')+state[id]
  dial.style.setProperty('--angle',(-132+264*(state[id]-min)/(max-min))+'deg')
 }
 el.set=set; set(reset)
 dial.onpointerdown=e=>{
  if(field.disabled)return
  const y=e.clientY,v=state[id]
  dial.setPointerCapture(e.pointerId)
  dial.onpointermove=move=>set(v+(y-move.clientY)*(max-min)/175)
 }
 dial.onlostpointercapture=()=>dial.onpointermove=null
 dial.ondblclick=()=>{if(!field.disabled)set(reset)}
 field.onfocus=()=>field.select()
 field.oninput=()=>{const n=parseInt(field.value);if(Number.isFinite(n))state[id]=pct(n,min,max)}
 field.onblur=()=>set(parseInt(field.value))
 field.onkeydown=e=>{
  if(e.key==='Enter')field.blur()
  if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();set(state[id]+(e.key==='ArrowUp'?step:-step))}
 }
 minus.onclick=()=>set(state[id]-step)
 plus.onclick=()=>set(state[id]+step)
}
knob('pitch','Pitch · semitones',-24,24,0,1)
knob('mix','Index blend',0,100,30,1)
$('quality').onchange=()=>$('mix').set($('quality').value==='Standard'?50:30)
function list(query=''){
 const choices=$('voices');choices.replaceChildren()
 const filtered=state.library.filter(v=>v.toLowerCase().includes(query.toLowerCase()))
 for(const name of filtered.length?filtered:[state.library.length?'No matches':'No saved voices']){
  const b=document.createElement('button');b.textContent=b.title=name;b.disabled=!filtered.length
  b.onclick=()=>{closeList();send('load',name)}
  choices.append(b)
 }
 choices.hidden=false
}
function closeList(){$('voices').hidden=true;$('search').value=state.voice}
$('search').onfocus=()=>{$('search').select();list()}
$('search').oninput=e=>list(e.target.value)
$('search').onkeydown=e=>{
 if(e.key==='ArrowDown'){$('voices').querySelector('button')?.focus();e.preventDefault()}
 if(e.key==='Enter')$('voices').querySelector('button')?.click()
 if(e.key==='Escape'){closeList();$('search').blur()}
}
$('expand').onclick=()=>{if($('voices').hidden)list();else closeList()}
document.addEventListener('pointerdown',e=>{if(!$('searchbox').contains(e.target))closeList()})
document.addEventListener('focusin',e=>{if(!$('searchbox').contains(e.target))closeList()})
for(const key of ['wav','pth','index'])$(key).onclick=()=>send('pick',key)
for(const key of ['save','clear','toggle','stop','reveal'])$(key).onclick=()=>send(key)
$('a').onclick=()=>send('listen','wav')
$('b').onclick=()=>send('listen','out')
$('print').onclick=()=>send(state.busy?'cancel':'convert','',{pitch:state.pitch,mix:state.mix,mode:$('mode').value,quality:$('quality').value})
document.onkeydown=e=>{
 if(e.code==='Space'&&e.target.tagName!=='INPUT'&&e.target.tagName!=='SELECT'&&!e.repeat){e.preventDefault();$('toggle').click()}
}
$('trace').onclick=e=>{
 if(!state.wav){$('wav').click();return}
 send('seek',state.wav.seconds*pct((e.offsetX-13)/(e.target.clientWidth-26)))
}
function settings(){
 const locked=!!state.busy
 document.body.classList.toggle('busy',locked)
 $('lamp').classList.toggle('on',state.ready)
 $('power').textContent=state.ready?'Applio • Local':'Applio'
 for(const control of document.querySelectorAll('button,input,select'))control.disabled=locked&&control.id!=='skin'
 $('print').disabled=locked&&state.busy!=='convert'
 $('print').textContent=state.busy==='convert'?'Cancel':state.busy==='setup'?'Setting up…':state.ready?'Convert to WAV':'Set Up Engine'
 for(const [id,value,blank] of [['wav',state.source,'Choose WAV'],['pth',state.model,'Choose .pth'],['index',state.index,'Choose .index']]){
  $(id).classList.toggle('chosen',!!value);$(id).textContent=$(id).title=value||blank
 }
 $('save').disabled=locked||!!state.voice||!state.model
 $('clear').disabled=locked||!state.index
 $('mix').classList.toggle('off',!state.index)
 $('mix').title=state.index?'Amount of voice index retrieval':'Choose a matching index to enable blend'
 for(const el of $('mix').querySelectorAll('button,input'))el.disabled=locked||!state.index
 for(const id of ['toggle','stop','a'])$(id).disabled=locked||!state.wav
 $('b').disabled=locked||!state.out
 $('reveal').disabled=locked||!state.output
 $('reveal').title=state.output||'Reveal the saved WAV in Finder'
 $('b').title=state.output||'Play the last export'
 $('empty').style.display=state.wav?'none':'flex'
}
function surface(id){
 const el=$(id),w=el.clientWidth,h=el.clientHeight,r=window.devicePixelRatio||1
 const ctx=el.getContext('2d')
 if(el.width!==Math.round(w*r)||el.height!==Math.round(h*r)){el.width=Math.round(w*r);el.height=Math.round(h*r)}
 ctx.setTransform(r,0,0,r,0,0);ctx.clearRect(0,0,w,h)
 return {ctx,w,h}
}
function meter(key,id,title,reading){
 const {ctx:c,w,h}=surface(id),file=state[key],live=state.playing&&file
 let db=file?.peak??-120
 if(live){
  const n=file.bins.length,a=Math.floor(state.position/file.seconds*n)
  db=20*Math.log10(Math.max(1e-10,...file.bins.slice(a,a+Math.ceil(n*.065/file.seconds))))
 }
 $(reading).textContent=title+'  '+(file?fmt(file.peak):'—')+' dBFS'
 let t=pct((db+48)/48)
 if(document.body.classList.contains('digital')){
  let ink=colors('led')
  c.font='bold '+Math.min(h*.23,w*.14)+'px Menlo';c.fillStyle=ink;c.textAlign='center';c.shadowColor=ink;c.shadowBlur=6
  c.fillText(file?fmt(db):'— —',w/2,h*.47);c.shadowBlur=0
  for(let i=0;i<48;i++){
   c.globalAlpha=i<t*48?1:.17;c.fillStyle=i>=46?'#ff635b':i>=42?'#ffc85a':ink
   c.fillRect(w*(.07+.86*i/48),h*.59,w*.013,h*.135)
  }
  c.globalAlpha=1;c.fillStyle='#dde4e5';c.font='10px Menlo'
  ;[-48,-36,-24,-12,0].forEach((n,i)=>c.fillText(n,w*(.07+i*.215),h*.88))
  return
 }
 c.save();c.scale(w/240,h/144);c.translate(120,151)
 const theta=d=>-.82+1.64*pct((d+48)/48)
 function line(d,r1,r2,width,color){
  c.save();c.rotate(theta(d));c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.moveTo(0,-r1);c.lineTo(0,-r2);c.stroke();c.restore()
 }
 for(const [start,end,color] of [[-48,-6,'#412614'],[-6,0,'#ac2417']]){
  c.strokeStyle=color;c.lineWidth=start===-6?4:2;c.beginPath();c.arc(0,0,105,theta(start)-Math.PI/2,theta(end)-Math.PI/2);c.stroke()
 }
 for(let d=-48;d<=0;d+=2){
  const big=d%6===0
  line(d,105,big?115:111,big?1.65:1,d>=-6?'#a01d10':'#351f0e')
  if(big){c.save();c.rotate(theta(d));c.translate(0,-125);c.rotate(-theta(d)*.65);c.textAlign='center';c.font='bold 11px Helvetica';c.fillStyle=d>=-6?'#9f2513':'#432712';c.fillText(d,0,3);c.restore()}
 }
 c.textAlign='center';c.fillStyle='#714416';c.font='bold 11px Helvetica';c.fillText('PEAK',0,-66)
 c.shadowBlur=5;c.shadowOffsetX=3;c.shadowColor='#2e100983';line(db,0,117,2.2,'#301e10')
 c.fillStyle='#291d16';c.beginPath();c.arc(0,0,24,0,Math.PI*2);c.fill()
 c.fillStyle='#ffdea4';c.font='bold 11px Menlo';c.fillText(title,0,-11)
 c.restore()
}
function clock(sec){
 sec=Math.round(sec*10)/10
 return Math.floor(sec/60)+':'+(sec%60).toFixed(1).padStart(4,'0')
}
function waveform(){
 const {ctx:c,w,h}=surface('trace'),f=state[state.slot],width=w-26,mid=h*.54,ink=colors('led')
 c.fillStyle=ink;c.globalAlpha=.13
 for(let i=0;i<=16;i++)c.fillRect(13+width*i/16,25,1,h-34)
 c.globalAlpha=.45;c.fillRect(13,mid,width,1);c.globalAlpha=1
 $('name').textContent=f?(state.slot==='out'?'B  •  ':'A  •  ')+f.name:'INPUT  /  WAV'
 $('time').textContent=f?(f.rate/1000)+' kHz  ·  '+f.channels+' CH    '+clock(state.position)+' / '+clock(f.seconds):''
 if(!f)return
 const cursor=width*state.position/f.seconds,high=Math.max(.001,...f.bins)
 c.shadowBlur=4;c.shadowColor=colors('glow')
 for(let i=0;i<width;i++){
  let from=Math.floor(f.bins.length*i/width),to=Math.max(from+1,Math.floor(f.bins.length*(i+1)/width))
  let a=Math.max(...f.bins.slice(from,to))/high
  let size=Math.max(.5,a*(h-38)*.48)
  c.fillStyle=i<=cursor?colors('warm'):ink;c.fillRect(13+i,mid-size,.84,2*size)
 }
 c.fillStyle='#fffbeb';c.fillRect(13+cursor,23,1.5,h-28)
}
function draw(){
 meter('wav','inMeter','IN','input');meter('out','outMeter','OUT','output');waveform()
 $('toggle').textContent=state.playing?'Ⅱ':'▶'
 $('a').classList.toggle('on',!!state.wav&&state.slot==='wav');$('b').classList.toggle('on',!!state.out&&state.slot==='out')
}
window.update=function(data){
 if(data.reset)Object.assign(state,{wav:null,out:null,output:null,slot:'wav',position:0})
 Object.assign(state,data)
 if(data.skin){$('skin').value=data.skin;if($('skin').selectedIndex<0)$('skin').selectedIndex=0;skin()}
 if('voice' in data)closeList()
 if(data.result){
  const r=data.result
  data.status=fmt(r.input)+' → '+fmt(r.output)+' '+r.unit+'  ·  '+(r.subtype==='FLOAT'?'32-bit float':'24-bit')+'  ·  '+(r.note||'Saved '+data.output)
 }
 if(data.status)$('status').textContent=$('status').title=data.status
 if(!('position' in data))settings()
 draw()
}
texture();skin();settings();window.onresize=draw

