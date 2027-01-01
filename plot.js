// The plot uses physical coordinates. The player alone uses playback seconds.
const svg = document.querySelector('#series')
const cursor = document.querySelector('#cursor')
const plot = document.querySelector('#plot')

function fmt(x, decimals) {
  const v = Number(x.toFixed(decimals)) || 0
  return v.toLocaleString('en-US', {maximumFractionDigits:decimals}).replace('-', '−')
}

function stepSize(span, target) {
  const step = span / target
  const scale = 10 ** Math.floor(Math.log10(step))
  return [1, 2, 2.5, 5, 10].find(s => s * scale >= step) * scale
}

function add(tag, attrs, body = '') {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [k, value] of Object.entries(attrs)) node.setAttribute(k, value)
  node.textContent = body
  svg.append(node)
}

function makePlot(data, signal) {
  const w = plot.clientWidth
  const height = plot.clientHeight
  const min = Math.min(...signal.values.flat())
  const max = Math.max(...signal.values.flat())
  const range = max - min
  const magnitude = Math.max(Math.abs(max), Math.abs(min))
  const flat = range <= 1e-9 * Math.max(1, magnitude)
  const delta = flat ? Math.max(magnitude * 0.1, 0.01) : 0
  const tick = stepSize(flat ? 2 * delta : range, 4)
  const lower = flat ? min - delta : Math.floor(min / tick) * tick
  const upper = flat ? max + delta : Math.ceil(max / tick) * tick
  const divisions = flat ? 2 : Math.round((upper-lower)/tick)
  const digits = Math.max(0, Math.min(8, 1 - Math.floor(Math.log10((upper-lower)/divisions))))
  const labels = Array.from({length:divisions + 1}, (_, i) => fmt(lower + (upper-lower)*i/divisions, digits))
  const left = Math.max(...labels.map(s => s.length)) * 8 + 14
  const right = w - 10
  const y = val => height - 28 - (height-38)*(val - lower)/(upper - lower)
  const x = fraction => left + fraction*(right - left)
  svg.replaceChildren()
  const quantity = signal.unit ? `${signal.name} in ${signal.unit}` : signal.name
  svg.setAttribute('aria-label', `${quantity} by ${data.axis.toLowerCase()} in ${data.unit}, solid A and dashed B`)
  labels.forEach((label, i) => {
    const v = y(lower + (upper-lower)*i/divisions)
    add('line', {x1:left,y1:v,x2:right,y2:v,class:'grid'})
    add('text', {x:left-9,y:v+4,'text-anchor':'end'}, label)
  })
  const first = data.ticks[0]
  const last = data.ticks.at(-1)
  const segments = w < 500 ? 3 : 6
  for (let i=0; i<=segments; i++) {
    const val = first + i*(last-first)/segments
    add('text', {x:x(i/segments),y:height-5,'text-anchor':i===0?'start':i===segments?'end':'middle'},fmt(val,2))
  }
  for (const [j,values] of signal.values.entries()) {
    const points = values.map((value,i) => `${x(i/(values.length-1)).toFixed(2)},${y(value).toFixed(2)}`)
    add('polyline', {class:j?'b':'a',points:points.join(' ')})
  }
  return {left,right}
}

export function chart(seek) {
  let data,signal,frame=0,bounds
  function move(i) {
    frame = i
    if (!bounds) return
    const ratio = i/(data.ticks.length-1)
    const x = bounds.left + ratio*(bounds.right-bounds.left)
    cursor.style.transform = `translateX(${x.toFixed(2)}px)`
  }
  function redraw() {
    if (!data || !plot.clientWidth) return
    bounds = makePlot(data,signal)
    move(frame)
  }
  new ResizeObserver(redraw).observe(plot)
  function locate(event) {
    if (!bounds) return
    const x = event.clientX - plot.getBoundingClientRect().left
    seek(Math.round((x-bounds.left)/(bounds.right-bounds.left)*(data.ticks.length-1)))
  }
  plot.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button!==0) return
    plot.setPointerCapture(event.pointerId)
    locate(event)
  })
  plot.addEventListener('pointermove',event => {
    if (plot.hasPointerCapture(event.pointerId)) locate(event)
  })
  return {
    move,
    render(observations,metric,index) {
      data=observations
      signal=data.signals[metric]
      frame=index
      redraw()
    }
  }
}
