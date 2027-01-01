import {chart} from './plot.js'

const node = id => document.getElementById(id)
const all = query => Array.from(document.querySelectorAll(query))
const icons = {
  list:'M4 6h16M4 12h16M4 18h16',
  book:'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  files:'M5 4h10l4 4v13H5z M14 4v5h5M8 13h8M8 17h6',
  external:'M14 4h6v6M20 4l-9 9M10 5H5v14h14v-5',
  left:'m14 6-6 6 6 6',right:'m10 6 6 6-6 6',
  close:'M5 5l14 14M19 5 5 19',
  play:'M7 4v16l13-8z',pause:'M6 5h4v14H6zM14 5h4v14h-4z',
  previous:'M5 5v14M19 5 8 12l11 7z',next:'M19 5v14M5 5l11 7-11 7z',
  expand:'M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6',
  contract:'M10 4v6H4M14 4v6h6M20 14h-6v6M4 14h6v6',
  loop:'M3 11V9a3 3 0 0 1 3-3h14l-3-3M20 6l-3 3M21 13v2a3 3 0 0 1-3 3H4l3 3M4 18l3-3',
  save:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  link:'M10 14a4 4 0 0 1 0-6l4-4a4.25 4.25 0 0 1 6 6l-2 2M14 10a4 4 0 0 1 0 6l-4 4a4.25 4.25 0 0 1-6-6l2-2'
}
function icon(el, name, label) {
  el.querySelector('svg')?.remove()
  const solid = ['play','pause'].includes(name)
  el.insertAdjacentHTML('afterbegin',`<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor"
    fill="${solid?'currentColor':'none'}" stroke-width="${solid?0:1.8}" stroke-linecap="round" stroke-linejoin="round">
    <path d="${icons[name]}"/></svg>`)
  if (label) el.setAttribute('aria-label',label)
  if (el.getAttribute('aria-label')) el.title=el.getAttribute('aria-label')
}
all('[data-icon]').forEach(el=>icon(el,el.dataset.icon))
const groups = [
  ['Optics, solids and liquids','JSFR'],
  ['Optics and liquids','WVAQ'],
  ['Optics and solids','MPLK'],
  ['Optics only','TDEB']
]
const player=node('player'), video=node('video'), seek=node('seek')
const metric=node('metric'), graph=chart(i=>jump(i))
const listDialog=node('listDialog'), methodDialog=node('methodDialog')
let cases, observations, descriptions, slugs
let slug, clip, data, info, sample=0, view=0, panel='both', preview=true, pending=null
let callback=null, copying=null, generation=0

function catalog(container) {
  for (const [title,keys] of groups) {
    const section = document.createElement('section')
    const heading = document.createElement('h2')
    heading.textContent = title
    section.append(heading)
    for (const id of slugs.filter(s=>keys.includes(cases[s].key))) {
      const a = document.createElement('a')
      a.href = '#'+id
      a.dataset.slug = id
      const img = document.createElement('img')
      img.src = `media/${id}-thumb.webp`
      img.alt=''
      img.width=52
      img.height=38
      a.append(img,descriptions[cases[id].key].short)
      a.onclick = e => {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
        e.preventDefault()
        if (listDialog.open) listDialog.close()
        openFamily(id)
      }
      section.append(a)
    }
    container.append(section)
  }
}

function address(includeFrame=false) {
  const q = new URLSearchParams()
  if (view) q.set('view','field')
  if (panel!=='both') q.set('panel',panel)
  if (metric.value!==info.metric) q.set('signal',metric.value)
  if (clip.liquid_check && node('liquids').open) q.set('liquids','1')
  if (includeFrame) q.set('sample',sample)
  return '#'+slug+(q.size?'?'+q:'')
}

function remember() {
  history.replaceState(null,'',address())
}

function openFamily(name) {
  if (location.hash !== '#'+name) history.pushState(null,'','#'+name)
  showRoute()
}

function timeLabel(i) {
  const digits = data.unit==='s' ? 3 : 2
  return data.ticks[i].toFixed(digits)+(data.unit==='°'?'':' ')+data.unit
}
function reading(value,unit) {
  const mag=Math.abs(value)
  const decimals=mag>=100?1:mag>=10?2:3
  const number=mag>0 && mag<.0005 ? value.toExponential(2) : value.toFixed(decimals)
  return number.replace('-','−')+(['%','°',''].includes(unit)?'':' ')+unit
}
function clamp(i) {
  return Math.max(0,Math.min(clip.count-1,i))
}

function paint(i,force=false) {
  i=clamp(i)
  if (i===sample&&!force) return
  sample=i
  const signal=data.signals[metric.value]
  seek.value=i
  seek.setAttribute('aria-valuetext',timeLabel(i))
  node('time').textContent=timeLabel(i)
  node('sample').textContent=`Sample ${i+1} of ${clip.count}`
  node('readA').textContent=reading(signal.values[0][i],signal.unit)
  node('readB').textContent=reading(signal.values[1][i],signal.unit)
  node('previous').disabled=i===0
  node('next').disabled=i===clip.count-1
  graph.move(i)
}

function showMetric() {
  graph.render(data,metric.value,sample)
  paint(sample,true)
}

function stopTracking() {
  if (callback!==null) video.cancelVideoFrameCallback(callback)
  callback=null
}
function track() {
  if (video.paused || document.hidden || callback!==null || !video.requestVideoFrameCallback) return
  callback=video.requestVideoFrameCallback((_,frame)=>{
    callback=null
    if (video.paused || document.hidden) return
    if (!video.seeking) paint(Math.round(frame.mediaTime*clip.fps))
    track()
  })
}
function buttonState() {
  const idle=video.paused || video.ended
  icon(node('play'),idle?'play':'pause',idle?(preview?'Play from start':'Play'):'Pause')
}

function applySeek() {
  if (pending===null || video.readyState<1) return
  video.currentTime=(pending+.25)/clip.fps
  pending=null
}

function jump(i) {
  video.pause()
  stopTracking()
  preview=false
  pending=clamp(i)
  paint(pending,true)
  applySeek()
  buttonState()
}

async function start() {
  const token=generation
  if (video.ended || preview || sample===clip.count-1) {
    preview=false
    pending=0
    paint(0,true)
  }
  applySeek()
  try {
    await video.play()
  } catch (err) {
    if (token===generation && err.name!=='AbortError') {
      console.error(err)
      node('video-error').hidden=false
    }
  }
  buttonState()
}

function toggle() {
  if (video.paused) start()
  else video.pause()
}

function updatePanel(value) {
  panel=value
  player.dataset.panel=value
  for (const b of all('button[data-panel]')) b.setAttribute('aria-pressed',String(b.dataset.panel===value))
  video.setAttribute('aria-label',`${info.title}, ${clip.views[view]}, ${value==='both'?info.labels.join(' and '):info.labels[value==='a'?0:1]}`)
}

function setSource(resume=false) {
  generation++
  stopTracking()
  video.pause()
  node('video-error').hidden=true
  const media='media/'+clip.videos[view].name
  const mp4=media+'.mp4'
  node('fallback').href=mp4
  node('scale-note').hidden = ['F','R'].includes(clip.key) || (!view && !['D','E'].includes(clip.key))
  node('download').href=mp4
  node('download').lastChild.textContent=`Download ${clip.views[view].toLowerCase()} video`
  video.poster=media+'.webp'
  video.src=mp4
  video.defaultPlaybackRate=Number(node('rate').value)
  video.playbackRate=video.defaultPlaybackRate
  pending=preview?null:sample
  all('button[data-view]').forEach((b,i)=>{
    b.textContent=clip.views[i]
    b.setAttribute('aria-pressed',String(i===view))
  })
  updatePanel(panel)
  buttonState()
  if (resume) start()
}

function milestones() {
  const area=node('moments')
  area.replaceChildren()
  const add=(label,i)=>{
    const b=document.createElement('button')
    b.type='button'
    b.textContent=label+' ('+timeLabel(i)+')'
    b.onclick=()=>{
      jump(i)
      node('player').scrollIntoView({block:'start'})
    }
    area.append(b)
  }
  if (clip.key==='T') {
    add('First signal in A',clip.events[0][0].sample)
    add('First signal in B',clip.events[1][0].sample)
  } else if (clip.key==='V') {
    add('Focus in A',clip.events[0][0].sample)
    add('Focus in B',clip.events[1][0].sample)
  } else if (clip.key==='B') add('Brewster’s angle',160)
  else if (clip.key==='P') add('Compare the spectra',192)
  else if (clip.key==='J') {
    data.signals.target_mW.values.forEach((arr,index)=>{
      add('Peak power in '+(index?'B':'A'),arr.indexOf(Math.max(...arr)))
    })
  } else if (clip.key==='R') {
    clip.events.forEach((events,j)=>add('Last entry in '+(j?'B':'A'),events.at(-1).sample))
  } else if (clip.key==='S') add('After the drive',data.ticks.findIndex(t=>t>.845))
  area.hidden=!area.childElementCount
}

function liquidComparison(study, expand) {
  const box=node('liquids')
  box.hidden=!study
  box.open=Boolean(study && expand)
  if (!study) return
  const rows=node('liquid-rows')
  rows.replaceChildren()
  const names={water:'Water',ethanol:'Ethanol',matched:'Exact match',glycerin:'Glycerin'}
  for (const s of study.summary) {
    const row=rows.insertRow()
    const th=document.createElement('th')
    th.scope='row'
    th.textContent=names[s.liquid]
    row.append(th)
    const angle=s.rod_delta_deg
    const sign=angle>0?'+':angle<0?'−':''
    row.insertCell().textContent=s.n.toFixed(3)
    row.insertCell().textContent=sign+Math.abs(angle).toFixed(2)+'°'
    row.insertCell().textContent=s.mean_profile_change_pct.toFixed(2)+'%'
  }
  node('indices-source').href=study.source
  node('liquid-summary').href=`traces/${slug}-liquids.csv`
  node('liquid-traces').href=`traces/${slug}-liquid-traces.csv`
}

function showRoute() {
  if (location.hash==='#experiment'&&clip) {
    node('experiment').focus()
    remember()
    return
  }
  const [key,raw]=location.hash.slice(1).split('?')
  const params=new URLSearchParams(raw)
  const same=slug===key
  slug=slugs.includes(key)?key:slugs[0]
  clip=cases[slug]
  data=observations[slug]
  info=descriptions[clip.key]
  view=params.get('view')==='field'?1:0
  panel=['a','b'].includes(params.get('panel'))?params.get('panel'):'both'
  const at=Number(params.get('sample'))
  preview=!(params.has('sample') && Number.isInteger(at) && at===clamp(at))
  sample=preview?clip.poster:at
  node('experiment').toggleAttribute('data-wave',['D','E'].includes(clip.key))
  document.title=info.title+' | Optics Sim'
  for (const id of ['title','question','finding','guide','setup','limits']) node(id).textContent=info[id]
  video.setAttribute('aria-label',`${info.title}. A, ${info.labels[0]}. B, ${info.labels[1]}.`)
  node('labelA').textContent=info.labels[0]
  node('labelB').textContent=info.labels[1]
  for (const [i,side] of ['A','B'].entries()) {
    const name=info.labels[i].split(', n =')[0]
    node('name'+side).textContent=name
    node('name'+side).parentElement.parentElement.title=info.labels[i]
  }
  liquidComparison(clip.liquid_check,params.get('liquids')==='1')
  node('floor-link').hidden=clip.key!=='T'
  node('control').hidden=!clip.control
  node('control').open=false
  if (clip.control) {
    node('control-title').textContent=`Longer recording (${Number(clip.control.duration.toFixed(3))} ${clip.control.unit})`
    node('longer').textContent=info.longer
    node('long-traces').href=`traces/${slug}-extended.csv`
  }
  node('total').textContent='/ '+timeLabel(clip.count-1)
  node('axis').textContent=data.axis+' ('+data.unit+')'
  node('solver').textContent=clip.engine
  node('inputs').textContent=clip.modalities.map(m=>({optics:'Optics',solid:'solid',fluid:'liquid'})[m]).join(', ')
  node('shape').textContent=`${clip.count} samples, ${clip.shape[2]} × ${clip.shape[1]} cells`
  node('cadence').textContent=`${clip.fps} frames per second`
  node('csv').href=`traces/${slug}.csv`
  node('copy-failed').hidden=true
  node('technical').open=false
  seek.max=clip.count-1
  metric.replaceChildren(...Object.entries(data.signals).map(([id,s])=>new Option(s.unit?`${s.name} (${s.unit})`:s.name,id)))
  metric.value=Object.hasOwn(data.signals,params.get('signal'))?params.get('signal'):info.metric
  all('[data-slug]').forEach(a=>{
    if (a.dataset.slug===slug) a.setAttribute('aria-current','page')
    else a.removeAttribute('aria-current')
  })
  milestones()
  showMetric()
  setSource()
  if (node('liquids').open) node('liquids').scrollIntoView({block:'center'})
  else window.scrollTo(0,0)
  if (!same) {
    const selected=node('catalog').querySelector('[aria-current]')
    node('rail').scrollTop=Math.max(0,selected.offsetTop+selected.offsetHeight-node('rail').clientHeight+24)
  }
  if (!key || !slugs.includes(key)) remember()
}

async function share() {
  const url=new URL(address(true),location.href).href
  const b=node('share')
  clearTimeout(copying)
  try {
    await navigator.clipboard.writeText(url)
    b.lastChild.textContent='Link copied'
    copying=setTimeout(()=>{b.lastChild.textContent='Copy link to sample'},2000)
  } catch (err) {
    console.warn('Clipboard unavailable',err)
    node('copy-failed').hidden=false
    node('share-url').value=url
    node('share-url').select()
  }
}

function listeners() {
  window.addEventListener('hashchange',showRoute)
  node('back').onclick=()=>openFamily(slugs[(slugs.indexOf(slug)-1+slugs.length)%slugs.length])
  node('forward').onclick=()=>openFamily(slugs[(slugs.indexOf(slug)+1)%slugs.length])
  for (const b of all('button[data-panel]')) b.onclick=()=>{updatePanel(b.dataset.panel);remember()}
  for (const b of all('button[data-view]')) b.onclick=()=>{
    if (view===Number(b.dataset.view)) return
    view=Number(b.dataset.view)
    setSource(!video.paused)
    remember()
  }
  node('play').onclick=video.onclick=toggle
  node('previous').onclick=()=>jump(sample-1)
  node('next').onclick=()=>jump(sample+1)
  node('share').onclick=share
  metric.onchange=()=>{showMetric();remember()}
  seek.oninput=()=>jump(Number(seek.value))
  node('rate').onchange=e=>{video.playbackRate=Number(e.target.value)}
  node('loop').onclick=()=>{
    video.loop=!video.loop
    node('loop').setAttribute('aria-pressed',String(video.loop))
  }
  node('fullscreen').hidden=!document.fullscreenEnabled
  node('fullscreen').onclick=async()=>{
    if (document.fullscreenElement) await document.exitFullscreen()
    else await player.requestFullscreen()
  }
  document.onfullscreenchange=()=>{
    const full=Boolean(document.fullscreenElement)
    icon(node('fullscreen'),full?'contract':'expand',full?'Exit fullscreen':'Enter fullscreen')
  }
  for (const [button,modal] of [['browse',listDialog],['methods',methodDialog]]) {
    node(button).onclick=()=>{video.pause();modal.showModal()}
    modal.querySelector('.close').onclick=()=>modal.close()
    modal.onclick=e=>{
      if (e.target!==modal) return
      const b=modal.getBoundingClientRect()
      if (e.clientX<b.left||e.clientY<b.top||e.clientX>b.right||e.clientY>b.bottom) modal.close()
    }
  }
  video.onloadedmetadata=applySeek
  video.onplay=()=>{buttonState();track()}
  video.onpause=()=>{
    stopTracking()
    if (video.readyState>=2 && !video.seeking && !preview && pending===null) paint(Math.floor(video.currentTime*clip.fps+.0001))
    buttonState()
  }
  video.onended=()=>{paint(clip.count-1);buttonState()}
  video.ontimeupdate=()=>{
    if (!video.requestVideoFrameCallback&&!preview&&!video.paused&&!video.seeking) paint(Math.floor(video.currentTime*clip.fps))
  }
  video.onerror=()=>{node('video-error').hidden=false}
  document.onkeydown=e=>{
    if (e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||listDialog.open||methodDialog.open) return
    if (e.target.closest('select,input,summary')) return
    if (e.key==='ArrowLeft'||e.key==='ArrowRight') {
      e.preventDefault()
      jump(sample+(e.key==='ArrowLeft'?-1:1))
    } else if (e.code==='Space'&&!e.target.closest('button,a')) {
      e.preventDefault()
      toggle()
    }
  }
  document.addEventListener('visibilitychange',()=>{if (document.hidden) video.pause()})
  new IntersectionObserver(entries=>{
    if (!entries[0].isIntersecting&&!document.fullscreenElement) video.pause()
  }).observe(player)
}

async function load(file) {
  const response=await fetch(file)
  if (!response.ok) throw new Error(`${file} returned ${response.status}`)
  return response.json()
}

async function init() {
  const resources=await Promise.all(['clips.json','measurements.json','experiments.json'].map(load))
  cases=resources[0]
  observations=resources[1]
  descriptions=resources[2]
  slugs=Object.keys(cases)
  catalog(node('catalog'))
  catalog(node('mobileCatalog'))
  listeners()
  node('workspace').hidden=false
  node('status').hidden=true
  showRoute()
}

init().catch(err=>{
  console.error(err)
  node('workspace').hidden=true
  node('status').hidden=false
  node('status').innerHTML='The measurements could not load. <a href="videos.html">Browse the videos and CSV files</a>'
})
