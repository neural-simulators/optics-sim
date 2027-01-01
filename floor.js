import { chart } from './plot.js'

const node=id=>document.getElementById(id)
const metric=node('metric')
const quantity=node('quantity')
const seek=node('seek')
const maps=[node('open'),node('screened')]
const buttons=[...document.querySelectorAll('#places button')]
const params=new URLSearchParams(location.search)
const graph=chart(move)
const palette=['06121f','112e50','175183','137f98','27a8a4','8abe97','e1c56b','ffda86','fff7e5']
  .map(hex=>hex.match(/../g).map(pair=>parseInt(pair,16)))

function integer(key,max,fallback) {
  const n=Number(params.get(key))
  return params.has(key)&&Number.isInteger(n)&&n>=0&&n<=max?n:fallback
}
let sample=integer('sample',511,79)
let col=integer('col',14,7)
let row=integer('row',14,7)
let room, readings, commitTimer

function remember() {
  clearTimeout(commitTimer)
  const page=new URLSearchParams({col,row,map:quantity.value,metric:metric.value,sample})
  history.replaceState(null,'','?'+page)
}

function color(v) {
  const z=v*(palette.length-1)
  const i=Math.min(Math.floor(z),palette.length-2)
  if (v<0||v>1) throw new RangeError('Map value outside color scale')
  return palette[i].map((a,k)=>a+(palette[i+1][k]-a)*(z-i))
}

function paint(canvas,field,lo,hi) {
  const ctx=canvas.getContext('2d')
  const image=ctx.createImageData(canvas.width,canvas.height)
  field.forEach((v,i)=>{
    image.data.set([...color((v-lo)/(hi-lo)),255],4*i)
  })
  ctx.putImageData(image,0,0)
}

function drawMaps() {
  const power=quantity.value==='power'
  const key=power?'step_128_W_m2':'first_bin_end_ns'
  node('help').textContent=power
    ? 'The white outlines mark the meter. Arrow keys move it by 25 cm.'
    : 'White outlines mark the meter. Colors show when the first bin with light ends in each cell.'
  const labels=power?['0.01','0.02','0.03','0.04','0.05','0.06']:['9.5','10.5','11.5','12.5','13.5','14.5','15.5']
  node('units').replaceChildren(...labels.map(value=>{
    const span=document.createElement('span')
    span.textContent=value
    return span
  }))
  for (const [i,button] of maps.entries()) {
    paint(button.querySelector('canvas'),room.cases[i][key].flat(),Number(labels[0]),Number(labels.at(-1)))
  }
  const bar=node('color')
  paint(bar,Array.from({length:bar.width},(_,i)=>i/(bar.width-1)),0,1)
  remember()
}

function move(i) {
  sample=Math.max(0,Math.min(511,i))
  seek.value=sample
  const time=room.times_ns[sample].toFixed(2)+' ns'
  node('clock').textContent='At '+time
  seek.setAttribute('aria-valuetext',time)
  graph.move(sample)
  const item=readings.signals[metric.value]
  for (const [j,key] of ['readA','readB'].entries()) {
    const v=item.values[j][sample]
    const display=v>0&&v<.001?v.toExponential(2):v.toFixed(item.digits)
    node(key).textContent=display+' '+item.unit
  }
  clearTimeout(commitTimer)
  commitTimer=setTimeout(remember,140)
}

function plot() {
  graph.render(readings,metric.value,sample)
  move(sample)
  remember()
  node('explain').textContent=readings.signals[metric.value].note
}

function traces(gain) {
  let p=0, q=0
  const signals={power:[],energy:[],irradiance:[],flash:[]}
  for (const g of gain) {
    const before=p
    p+=g*1000
    // Milliwatts times nanoseconds give picojoules. Use trapezoids on 0.25 ns bins.
    q+=(before+p)*.125
    signals.power.push(p)
    signals.energy.push(q)
    signals.irradiance.push(p/250)
    signals.flash.push(g*1000)
  }
  return signals
}

function download(x,y,pair) {
  const lines=['sample,delay_ns,x_m,y_m,T0_power_mW,T0_irradiance_W_m2,T0_switch_pJ,T0_flash_bin_nJ,T1_power_mW,T1_irradiance_W_m2,T1_switch_pJ,T1_flash_bin_nJ']
  room.times_ns.forEach((t,i)=>{
    const values=pair.flatMap(a=>[a.power[i],a.irradiance[i],a.energy[i],a.flash[i]])
    lines.push([i,t,x,y,...values].join(','))
  })
  const link=node('download-meter')
  if (link.href) URL.revokeObjectURL(link.href)
  link.download='meter-x'+x+'-y'+y+'.csv'
  link.href=URL.createObjectURL(new Blob([lines.join('\n')+'\n'],{type:'text/csv'}))
  link.hidden=false
}

function place(c,r) {
  col=Math.max(0,Math.min(14,c))
  row=Math.max(0,Math.min(14,r))
  const x=room.centers_m[col],y=room.centers_m[14-row]
  const fixed=v=>v.toFixed(2).replace('-','−')+' m'
  node('position').textContent='x '+fixed(x)+', y '+fixed(y)
  buttons.forEach(b=>b.setAttribute('aria-pressed',b.value===col+','+row))
  maps.forEach(b=>{
    const marker=b.querySelector('.box')
    marker.style.left=col*6.25+'%'
    marker.style.top=row*6.25+'%'
  })
  const pos=row*15+col
  const pair=room.cases.map(a=>traces(a.patch_gain[pos]))
  const table=node('meter').querySelector('tbody')
  const first=[]
  for (const [j,obs] of pair.entries()) {
    const i=obs.power.findIndex(p=>p>0)
    first.push(i)
    const end=room.times_ns[i]
    const values=[
      (end-.25).toFixed(2)+'–'+end.toFixed(2),
      room.cases[j].direct_128_mW[pos].toFixed(3),
      obs.power.at(-1).toFixed(3),
      obs.irradiance.at(-1).toFixed(5),
      obs.energy.at(-1).toFixed(2)
    ]
    values.forEach((value,k)=>table.rows[k].cells[j+1].textContent=value)
  }
  const change=(pair[1].power.at(-1)/pair[0].power.at(-1)-1)*100
  const delta=(first[1]-first[0])*.25
  const timing=delta===0?'The first signal falls in the same bin in both rooms.':
    'The first detected bin in B starts '+Math.abs(delta).toFixed(2)+' ns '+(delta>0?'later.':'earlier.')
  node('comparison').textContent='At 128 ns the screen '+(change<=0?'reduces':'increases')+
    ' power here by '+Math.abs(change).toFixed(1)+'%. '+timing
  const signal=(key,name,unit,digits,note)=>({name,unit,digits,note,values:pair.map(o=>o[key])})
  readings={
    axis:'Time after emission',unit:'ns',ticks:room.times_ns,
    signals:{
      power:signal('power','Power','mW',3,'This is the power reaching the selected square while the 1 W lamp stays on.'),
      irradiance:signal('irradiance','Irradiance','W/m²',5,'Mean irradiance equals the received power in watts divided by 0.25 m².'),
      energy:signal('energy','Energy','pJ',2,'This sums the energy reaching the square since switch-on, including reflections.'),
      flash:signal('flash','Flash energy','nJ',4,'A single 1 µJ flash replaces the continuous lamp in this plot. Each point gives the energy in one 0.25 ns bin.')
    }
  }
  download(x,y,pair)
  plot()
}

function attach() {
  const offsets={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}
  for (const el of maps) {
    el.onclick=e=>{
      if (!e.detail) return place(7,7)
      const bounds=el.getBoundingClientRect()
      const index=fraction=>Math.round(fraction*16)-1
      place(index((e.clientX-bounds.left)/bounds.width),index((e.clientY-bounds.top)/bounds.height))
    }
    el.onkeydown=e=>{
      if(!Object.hasOwn(offsets,e.key)) return
      e.preventDefault()
      const [dx,dy]=offsets[e.key]
      place(col+dx,row+dy)
    }
  }
  for(const b of buttons) b.onclick=()=>place(...b.value.split(',').map(Number))
  metric.onchange=plot
  quantity.onchange=drawMaps
  seek.oninput=()=>move(Number(seek.value))
  seek.onchange=remember
}

async function init() {
  const response=await fetch('floor.json')
  if(!response.ok) throw new Error('Floor measurements unavailable ('+response.status+')')
  room=await response.json()
  if(room.times_ns.length!==512||room.cases.length!==2||room.centers_m.length!==15)
    throw new Error('Incorrect floor data shape')
  for(const [control,key] of [[quantity,'map'],[metric,'metric']]) {
    if([...control.options].some(opt=>opt.value===params.get(key))) control.value=params.get(key)
  }
  node('loading').hidden=true
  node('lab').hidden=false
  attach()
  drawMaps()
  place(col,row)
}

init().catch(error=>{
  console.error(error)
  node('lab').hidden=true
  node('loading').hidden=false
  node('loading').textContent='Could not load the measurements. Reload the page or open the room movies.'
})
