// Original frequency rosette for the redistributable renderer.
(() => {
  const mount = document.getElementById("sceneBackdrop")
  if (!mount) return
  const NS = "http://www.w3.org/2000/svg"
  function el(parent, tag, attrs) {
    const node = document.createElementNS(NS, tag)
    for (const [name,value] of Object.entries(attrs)) node.setAttribute(name, value)
    parent.append(node)
    return node
  }
  const stage = document.createElement("div")
  stage.className = "character-stage"
  mount.append(stage)
  const svg = el(stage,"svg",{id:"companion-figure",class:"character-stage__figure",viewBox:"-150 -150 300 300"})
  const defs = el(svg,"defs",{})
  const gradient = el(defs,"linearGradient",{id:"tone",x1:"0%",y1:"0%",x2:"100%",y2:"100%"})
  const radial = el(defs,"radialGradient",{id:"sphere",cx:".35",cy:".28",r:".74"})
  const stops = [gradient,radial].map(g=>[0,.48,1].map(offset=>el(g,"stop",{offset})))
  const orbit = el(svg,"g",{})
  const shell = el(orbit,"path",{opacity:".19"})
  const line = el(orbit,"path",{fill:"none","stroke-width":"1.25",opacity:".65"})
  const rays = Array.from({length:96},()=>el(orbit,"line",{"stroke-linecap":"round","stroke-width":3.3}))
  const bars = Array.from({length:7},(_,i)=>el(orbit,"rect",{width:6,x:i*10-33,rx:3}))
  const sparks = Array.from({length:16},()=>el(orbit,"circle",{r:1.75}))
  const palette = {black:"#23262f",brown:"#986443",red:"#fc565d",orange:"#ff9447",yellow:"#f7ca43",green:"#45cc84",cyan:"#33c9ca",blue:"#438dff",violet:"#9472ff",magenta:"#ec66ba",gray:"#969da9"}
  const profiles = {blob:[1,1,3],pebble:[1.1,.84,3],bean:[.92,1,2],egg:[.86,1.12,1],squircle:[1,1,4],tablet:[1.14,.8,4],capsule:[1.24,.72,2],cylinder:[.8,1.18,4],hex:[1,1,6],gem:[1,1,5],crystal:[.79,1.16,6],wedge:[1,.86,3],shield:[1,1.1,5],dome:[1,.87,1],arch:[.88,1,4],cloud:[1.15,.8,8],teardrop:[.84,1.15,3],leaf:[1,.82,2]}
  let settings = {}, phase = "idle", x=0,y=0, start=-5000, action="", last=0, frame
  const reduce = matchMedia("(prefers-reduced-motion:reduce)")
  let enabled = false, unsubscribe, targetX = 0, targetY = 0
  const listeners = new AbortController()
  function aim(px,py) {
    if (!enabled || document.hidden || !Number.isFinite(px) || !Number.isFinite(py)) return
    const rect = svg.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    targetX = Math.tanh((px-rect.left-rect.width/2)/(innerWidth*.31))
    targetY = Math.tanh((py-rect.top-rect.height/2)/(innerHeight*.31))
  }
  function setPointerFollow(value) {
    enabled = Boolean(value && !settings.paused && !settings.manualHold)
    if (enabled) {
      unsubscribe ??= window.desktopWindow?.onPointer?.(point=>aim(point.x,point.y))
    } else {
      unsubscribe?.()
      unsubscribe = undefined
      targetX = targetY = 0
    }
  }
  function render(ms) {
    frame=requestAnimationFrame(render)
    if(ms-last<15) return
    const ease = 1-Math.exp(-(ms-last)/90)
    x += (targetX-x)*ease
    y += (targetY-y)*ease
    last=ms
    const s=settings, pose=s.manualHold?s.pose:s.offset
    const still=reduce.matches||s.paused||s.manualHold
    const t=still?0:ms*.001
    const state=s.expression && s.expression!=="runtime"?s.expression:phase
    const strength=({speaking:1,listening:.55,thinking:.68,idle:.18,sleeping:.04})[state]??(.23+(state.charCodeAt(0)%7)*.11)
    const [w,h,count]=profiles[s.shape]||profiles.blob
    const u=still?1:Math.min(1,(ms-start)/750)
    const spin=action==="spin"?360*(1-(1-u)**3):0
    const bounce=action==="bounce"?-22*Math.sin(u*Math.PI):0
    const dx=still?0:x*14, dy=still?0:y*14
    bars.forEach(bar=>bar.setAttribute("transform","translate("+x*10+" "+y*10+")"))
    const wave=s.autoTricks?Math.sin(t*1.7)*3:0
    orbit.setAttribute("transform","translate("+(dx+(pose?.tx||0)*.2)+" "+(dy+bounce+wave+(pose?.ty||0)*.2)+") rotate("+(spin+(pose?.spin||pose?.roll||0))+") scale("+(w*Math.cos((pose?.turn||0)*.009))+" "+(h*Math.cos((pose?.tilt||0)*.009))+")")
    let d=""
    rays.forEach((ray,i)=>{
      const a=i*Math.PI/48
      const r=80+Math.cos(count*a+t*.55)*6+strength*7*Math.sin(7*a+t*4)
      const q=r+10+strength*(9+8*Math.cos(a*11-t*5))
      const c=Math.cos(a),b=Math.sin(a)
      d+=(i?" L":"M")+r*c+" "+r*b
      ray.setAttribute("x1",c*r); ray.setAttribute("y1",b*r)
      ray.setAttribute("x2",c*q); ray.setAttribute("y2",b*q)
    })
    shell.setAttribute("d",d+" Z");line.setAttribute("d",d+" Z")
    bars.forEach((bar,i)=>{
      const height=7+(4-Math.abs(i-3))*(3+strength*12*(.5+.5*Math.sin(i*1.45+6*t)))
      bar.setAttribute("height",height);bar.setAttribute("y",-height/2)
    })
    sparks.forEach((dot,i)=>{
      const a=i*Math.PI/8
      dot.setAttribute("opacity",action==="burst"?1-u:0)
      dot.setAttribute("cx",Math.cos(a)*(80+u*60));dot.setAttribute("cy",Math.sin(a)*(80+u*60))
    })
  }
  function configure(s) {
    settings=s
    setPointerFollow(s.followPointer ?? true)
    const base=palette[s.color]
    const colors=s.inkMode && s.inkMode!=="preset"?[s.inkFrom,s.inkTo,s.inkFrom]:base?[base,base,base]:["#4cdcef","#8284ff","#ed82d0"]
    stops.forEach(row=>row.forEach((v,i)=>v.setAttribute("stop-color",colors[i])))
    gradient.setAttribute("gradientTransform","rotate("+(s.inkAngle||0)+" .5 .5)")
    const ink=s.inkMode==="radial"?"url(#sphere)":"url(#tone)"
    shell.setAttribute("fill",ink);line.setAttribute("stroke",ink)
    rays.forEach((v,i)=>v.setAttribute("stroke",colors[Math.floor(i/32)]))
    for(const node of [...bars,...sparks])node.setAttribute("fill",ink)
  }
  function play(name){action=name; start=performance.now()}
  const options = {signal:listeners.signal}
  window.addEventListener("pointermove", e=>aim(e.clientX,e.clientY), {...options,capture:true,passive:true})
  window.addEventListener("whispera:orb-state",e=>{phase=e.detail?.mode||"idle"}, options)
  window.addEventListener("whispera:character-settings",e=>configure(e.detail), options)
  window.addEventListener("whispera:character-action",e=>play(e.detail.action), options)
  svg.addEventListener("click",()=>play("burst"))
  configure({})
  window.__whisperaVisual={
    mount, setCharacterSettings:configure, runCharacterAction:play, setPointerFollow,
    getPointerState:()=>({enabled,x,y}),
    destroy(){setPointerFollow(false);listeners.abort();cancelAnimationFrame(frame);stage.remove()}
  }
  window.dispatchEvent(new CustomEvent("whispera:visual-ready"))
  frame=requestAnimationFrame(render)
})()
