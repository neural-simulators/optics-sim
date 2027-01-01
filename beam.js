const byId = id => document.getElementById(id)
const names = {water:'Water', ethanol:'Ethanol', glycerin:'Glycerin', matched:'Glass match'}
const descriptions = {
  shift:'Both the jar and the surface move. The source and detector stay fixed.',
  zero_pose:'The jar stays centered. The liquid keeps its recorded shape relative to the jar.',
  level:'The jar moves as before. With the surface flat, the rays cross each boundary head-on.'
}
const modeButtons = [...document.querySelectorAll('input[name="motion"]')]
const query = new URLSearchParams(location.search)
const selected = query.get('liquid')
let liquid = Object.hasOwn(names,selected) ? selected : 'water'
let mode = Object.hasOwn(descriptions,query.get('mode')) ? query.get('mode') : 'shift'
let sample = Number(query.get('sample') ?? 62)
const seek = byId('time')
const graph = byId('history')
const play = byId('run')
const readings = {}
const flights = new Map()
let records, geometry, trace, point, frameRequest, epoch
const center = 46
const beam = [42,center,50]
const flatPaths = beam.map(x=>[110000,x*1000,x*1000,x*1000])
const signed = mm => (mm < -.005 ? '−' : mm >= .005 ? '+' : '') + Math.abs(mm).toFixed(2)+' mm'
const label = i => records[i].time_s.toFixed(3)+' s'

function remember() {
  const params = new URLSearchParams({liquid,mode,sample})
  window.history.replaceState(null,'','?'+params)
  byId('movies').href = './#moving-jar?liquids=1&sample='+sample
}

function buildTable() {
  for (const [key,name] of Object.entries(names)) {
    const row = document.createElement('label')
    const title = document.createElement('span')
    const radio = document.createElement('input')
    radio.type = 'radio'
    radio.name = 'liquid'
    radio.value = key
    if (key==='matched') row.title='A liquid with the same index as the glass'
    radio.checked = key===liquid
    radio.onchange = () => { liquid=key; refresh() }
    title.append(radio, name)
    const index = document.createElement('span')
    index.textContent = geometry.indices[key].toFixed(3)
    readings[key] = document.createElement('span')
    readings[key].id = 'reading-'+key
    row.append(title,index,readings[key])
    byId('choices').append(row)
  }
  for (const input of modeButtons) {
    input.checked = input.value===mode
    input.onchange = () => { mode=input.value; refresh() }
  }
}

function svg(tag,attrs,text='') {
  const child=document.createElementNS('http://www.w3.org/2000/svg',tag)
  for (const [key,value] of Object.entries(attrs)) child.setAttribute(key,value)
  child.textContent=text
  graph.append(child)
  return child
}

let left,right
function axes() {
  const w=graph.clientWidth, h=graph.clientHeight
  left=34
  right=w-14
  const x=i=>left+i*(right-left)/(records.length-1)
  const y=v=>11+(h-40)*(8-v)/16
  graph.replaceChildren()
  for (const value of [-8,-4,0,4,8]) {
    const row=y(value)
    svg('line',{x1:left,y1:row,x2:right,y2:row,class:value===0?'zero':'grid'})
    svg('text',{x:left-8,y:row+4,'text-anchor':'end'},String(value).replace('-','−'))
  }
  const n=w<430?4:6
  for (let i=0;i<=n;i++) {
    const j=Math.round(i*(records.length-1)/n)
    svg('text',{x:x(j),y:h-6,'text-anchor':i===0?'start':i===n?'end':'middle'},Number(records[j].time_s.toFixed(1))+' s')
  }
  svg('polyline',{points:trace.map((v,i)=>x(i)+','+y(v)).join(' ')})
  const cursor=svg('line',{id:'trace-marker',x1:0,y1:y(-8),x2:0,y2:y(8)})
  const marker=svg('rect',{width:8,height:8,x:-4,y:-4})
  point=i=>{
    cursor.setAttribute('transform','translate('+x(i)+' 0)')
    marker.setAttribute('transform','translate('+x(i)+' '+y(trace[i])+')')
  }
  point(sample)
}

function surfaces(eta) {
  // Equal horizontal and vertical scales. The opposite side has azimuth pi.
  const path=side=>eta.map((value,i)=>{
    const r=10+79*i/(eta.length-1)
    return (i?'L':'M')+side*r+' '+(-110-side*value/1000)
  }).join('')
  const a=path(-1), b=path(1)
  return {line:a+b,fill:a+'V0H-10Z'+b+'V0H10Z'}
}
const contours=[]
const flat = {line:'M-89 -110H-10M10 -110H89',fill:'M-89 -110H-10V0H-89ZM10 -110H89V0H10Z'}

function draw(i) {
  const pose=mode==='zero_pose'?0:records[i].pose_x_m*1000
  byId('vessel').setAttribute('transform','translate('+pose+' 0)')
  const profile=mode==='level'?flat:(contours[i]??=surfaces(geometry.surface_um[i]))
  byId('liquid').setAttribute('d',profile.fill)
  byId('surface').setAttribute('d',profile.line)
  const guides=mode==='level'?flatPaths:geometry.paths_um[mode][liquid][i]
  const paths=guides.map((guide,j)=>{
    const [z,face,base,end]=guide.map(v=>v/1000)
    return [beam[j]+' -224',beam[j]+' '+(-z),face+' 0',base+' 6',end+' 50']
  })
  byId('rays').setAttribute('d',paths.map(p=>'M'+p.join('L')).join(''))
  byId('envelope').setAttribute('d','M'+[...paths[0],...paths[2].reverse()].join('L')+'Z')
  byId('spot').setAttribute('transform','translate('+(center+trace[i])+' 0)')
  byId('spot-label').textContent=signed(trace[i])
}

function show(i) {
  sample=Math.max(0,Math.min(records.length-1,i))
  seek.value=sample
  seek.setAttribute('aria-valuetext',label(sample))
  byId('clock').textContent=label(sample)
  for (const key of Object.keys(readings)) {
    readings[key].textContent=signed(records[sample][key+'_'+mode+'_mm'])
  }
  const light=flights.get([sample,mode,liquid].join('/'))
  byId('delay').textContent=light.mean_ps.toFixed(1)+' ps'
  byId('received').textContent=light.transmittance.toFixed(4)+' mW'
  draw(sample)
  point(sample)
}

function refresh() {
  trace=records.map(r=>r[liquid+'_'+mode+'_mm'])
  byId('fluid-label').textContent=names[liquid]
  byId('selection').textContent=names[liquid]
  byId('medium').textContent=liquid==='matched'?'the glass-matched liquid':names[liquid].toLowerCase()
  byId('description').textContent=descriptions[mode]
  const extent=Math.max(...trace)-Math.min(...trace)
  const error=Math.max(...trace.map((v,i)=>Math.abs(v-records[i][liquid+'_shift_mm'])))
  byId('observation').textContent=mode==='shift'
    ? 'The two extreme positions are '+extent.toFixed(2)+' mm apart. Compare 0, 1.2 and 2.4 s to see the effect of sloshing at the same jar position.'
    : 'The largest change from the moving jar with this liquid is '+error.toFixed(2)+' mm.'
  axes()
  show(sample)
  remember()
}

function pause() {
  if (frameRequest===undefined) return
  cancelAnimationFrame(frameRequest)
  frameRequest=undefined
  play.textContent='Play'
  remember()
}

function animate(t) {
  if (epoch===undefined) epoch=t-records[sample].time_s*4000
  const next=Math.floor((t-epoch)*30/1000+1e-7)
  if (next!==sample) show(next)
  if (sample===records.length-1) pause()
  else frameRequest=requestAnimationFrame(animate)
}

function jump(i) {
  pause()
  show(i)
  remember()
}

function attach() {
  play.disabled=false
  play.onclick=()=>{
    if (frameRequest!==undefined) return pause()
    if (sample===records.length-1) show(0)
    epoch=undefined
    play.textContent='Pause'
    frameRequest=requestAnimationFrame(animate)
  }
  let pending
  seek.oninput=()=>{
    pause()
    show(Number(seek.value))
    clearTimeout(pending)
    pending=setTimeout(remember,140)
  }
  seek.onchange=()=>{ clearTimeout(pending); remember() }
  for (const b of document.querySelectorAll('[data-frame]')) b.onclick=()=>jump(Number(b.dataset.frame))
  graph.onpointerdown=e=>{
    const pos=e.clientX-graph.getBoundingClientRect().left
    jump(Math.round((pos-left)/(right-left)*(records.length-1)))
  }
  document.addEventListener('visibilitychange',()=>{ if(document.hidden) pause() })
  window.addEventListener('pagehide',pause)
  new IntersectionObserver(entries=>{ if(!entries[0].isIntersecting) pause() }).observe(byId('cross'))
  new ResizeObserver(axes).observe(graph)
}

async function read(name) {
  const response=await fetch(name)
  if (!response.ok) throw new Error('Unable to load '+name+' ('+response.status+')')
  return name.endsWith('.json')?response.json():response.text()
}

function table(csv) {
  // Both exports have simple, unquoted fields and two possible text columns.
  const [head,...rows]=csv.trim().split(/\r?\n/)
  const columns=head.split(',')
  return rows.map(row=>Object.fromEntries(row.split(',').map((v,i)=>{
    const name=columns[i]
    return [name,name==='liquid'||name==='mode'?v:Number(v)]
  })))
}

async function init() {
  const [view,windowCsv,flightCsv]=await Promise.all([
    read('beam.json'),read('traces/moving-jar-window.csv'),read('traces/moving-jar-flight.csv')
  ])
  records=table(windowCsv)
  for (const row of table(flightCsv)) {
    if (row.time_s!==records[row.sample]?.time_s || row.index!==view.indices[row.liquid] ||
        Math.abs(row.shift_mm-records[row.sample][row.liquid+'_'+row.mode+'_mm'])>1e-9)
      throw new Error('Flight times and detector positions disagree')
    flights.set([row.sample,row.mode,row.liquid].join('/'),row)
  }
  if (flights.size!==records.length*Object.keys(names).length*modeButtons.length)
    throw new Error('Missing beam readings')
  geometry=view
  if (records.length!==289 || records.length!==view.surface_um.length || records.some((r,i)=>r.sample!==i)) {
    throw new Error('Mismatched jar and detector samples')
  }
  if (!Number.isInteger(sample)||sample<0||sample>=records.length) sample=62
  buildTable()
  byId('loading').hidden=true
  byId('lab').hidden=false
  refresh()
  attach()
}

init().catch(err=>{
  console.error(err)
  byId('lab').hidden=true
  byId('loading').hidden=false
  byId('loading').textContent='Could not load the jar paths. Reload the page or use the data CSV.'
})
