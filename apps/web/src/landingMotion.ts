import { useLayoutEffect, useRef, type RefObject } from "react"
import { flushSync } from "react-dom"
import { gsap } from "gsap"
import "./landingMotion.css"

const motionAllowed = "(prefers-reduced-motion: no-preference)"

export function useLandingMotion(root:RefObject<HTMLDivElement|null>, create:boolean, info:string) {
  const lastMode = useRef(create)
  useLayoutEffect(() => {
    const page = root.current
    if (!page) return
    const motion = gsap.matchMedia()
    motion.add(motionAllowed, () => {
      const group = page.querySelectorAll(".mast, .headline, .modes, .composer, .below")
      if (group.length) gsap.from(group, {
        opacity:0, y:10, duration:.36, stagger:.045, ease:"power2.out", clearProps:"transform,opacity"
      })
      // Pointer, touch and keyboard presses share the same brief recoil.
      let recoil:gsap.core.Tween | undefined
      function press(event:Event) {
        if (event instanceof KeyboardEvent && (event.repeat || !["Enter"," "].includes(event.key))) return
        const button = event.target instanceof Element && event.target.closest("button.press:enabled")
        if (!button) return
        recoil?.revert()
        recoil = gsap.fromTo(button, {scale:.975}, {
          scale:1, duration:.22, ease:"power2.out", clearProps:"transform",
          onComplete:()=>{ recoil = undefined }
        })
      }
      page.addEventListener("pointerdown",press)
      page.addEventListener("keydown",press)
      return () => {
        page.removeEventListener("pointerdown",press)
        page.removeEventListener("keydown",press)
        recoil?.revert()
      }
    })
    return () => motion.revert()
  },[root])

  useLayoutEffect(() => {
    if (lastMode.current === create) return
    lastMode.current = create
    const area = root.current?.querySelector(".writing-area")
    if (!area) return
    const motion = gsap.matchMedia()
    motion.add(motionAllowed, () => {
      gsap.from(area,{opacity:.45,y:5,duration:.19,ease:"power2.out",clearProps:"opacity,transform"})
    })
    return () => motion.revert()
  },[root,create])

  useLayoutEffect(() => {
    const dialog = info && root.current?.querySelector("dialog.info")
    if (!dialog) return
    const motion = gsap.matchMedia()
    motion.add(motionAllowed, () => {
      gsap.from(dialog,{opacity:0,y:8,duration:.2,ease:"power2.out",clearProps:"opacity,transform"})
    })
    return () => motion.revert()
  },[root,info])
}

// Fixed cells respond to movement and settle independently.
export function usePointerWave() {
  useLayoutEffect(() => {
    const motion = gsap.matchMedia()
    motion.add(motionAllowed + " and (hover:hover) and (pointer:fine) and (min-width:769px)", () => {
      const field=document.createElement("canvas")
      field.className="pointer-wave"
      field.setAttribute("aria-hidden","true")
      const ctx=field.getContext("2d")
      if (!ctx) return
      const cells=new Map<string,{x:number,y:number,level:number,target:number}>()
      let frame=0, last=0, previous=0, px=0, py=0
      const reset=()=>{
        cancelAnimationFrame(frame)
        frame=0
        cells.clear()
        field.remove()
      }
      const draw=(now:number)=>{
        const dt=Math.min(50,now-previous)
        previous=now
        const active=now-last<210
        if (active) {
          for (let row=Math.floor(py/44)-2;row<=Math.floor(py/44)+2;row++) {
            const y=row*44+22
            for (let col=Math.floor(px/12)-10;col<=Math.floor(px/12)+10;col++) {
              const x=col*12+6
              const weight=1-((x-px)/120)**2-((y-py)/76)**2
              if (weight<=0) continue
              const key=col+","+row
              const cell=cells.get(key) ?? {x,y,level:0,target:0}
              cell.target=weight*(.55+.3*Math.sin(col*2.4+row*4+now*.012)+.15*Math.cos(col*.9-now*.018))
              cells.set(key,cell)
            }
          }
        }
        ctx.strokeStyle=document.documentElement.dataset.theme==="light" ? "#ad6100" : "#ffc15a"
        ctx.lineWidth=3
        ctx.lineCap="round"
        for (const [key,cell] of cells) {
          const {x,y,target}=cell
          ctx.clearRect(x-3,y-21,6,42)
          cell.level+=(target-cell.level)*(1-Math.exp(-dt/(target>cell.level ? 42 : 150)))
          cell.target=0
          if (cell.level<.015 && !target) { cells.delete(key); continue }
          ctx.globalAlpha=Math.min(.56,cell.level*.85)
          ctx.beginPath()
          ctx.moveTo(x,y-17*cell.level)
          ctx.lineTo(x,y+17*cell.level)
          ctx.stroke()
        }
        frame=active || cells.size ? requestAnimationFrame(draw) : 0
      }
      function move(e:PointerEvent) {
        if (e.pointerType!=="mouse" || e.buttons || !(e.target instanceof Element) ||
          e.target.closest(".composer,input,textarea,select,button,a,label,summary,dialog,[contenteditable],[role=menu],[role=button]")) {
          last=-Infinity
          return
        }
        const host=e.target.closest(".foot,.welcome,#root")
        if (!host) return
        if (field.parentElement!==host) {
          reset()
          field.width=innerWidth
          field.height=innerHeight
          host.append(field)
        }
        px=e.clientX
        py=e.clientY
        last=performance.now()
        if (!frame) {
          previous=last-16
          frame=requestAnimationFrame(draw)
        }
      }
      const events=new AbortController()
      const options={signal:events.signal}
      document.addEventListener("pointermove",move,options)
      window.addEventListener("blur",reset,options)
      window.addEventListener("resize",reset,options)
      document.addEventListener("scroll",reset,{...options,capture:true})
      return () => { events.abort(); reset() }
    })
    return () => motion.revert()
  },[])
}
// Build horizontal runs of revealed squares. Only the advancing edge is uneven.
function pixelSweep() {
  const size=Math.max(18,Math.ceil(Math.max(innerWidth,innerHeight)/52))
  const cols=Math.ceil(innerWidth/size), rows=Math.ceil(innerHeight/size)
  const cells=Array.from({length:rows},(_,r)=>Array.from({length:cols},(_,c)=>
    (cols-1-c+r*.75+((c*13+r*7+c*r*3)%17)/4)/(cols+rows*.75+4)))
  return Array.from({length:33},(_,step)=>{
    let path="M0 0"
    cells.forEach((row,r)=>{
      let start=-1
      for (let c=0;c<=cols;c++) {
        if (c<cols && row[c]<step/32) {
          if (start<0) start=c
        } else if (start>=0) {
          path+=`M${start*size} ${r*size}H${c*size}v${size}H${start*size}Z`
          start=-1
        }
      }
    })
    return {clipPath:`path("${path}")`,easing:"steps(1,end)"}
  })
}

export function toggleTheme(onTheme:()=>void) {
  if (!document.startViewTransition || !matchMedia(motionAllowed).matches ||
      !CSS.supports("clip-path",'path("M0 0")')) return onTheme()
  const transition = document.startViewTransition(() => flushSync(onTheme))
  const skip = () => transition.skipTransition()
  window.addEventListener("resize",skip)
  transition.finished.finally(()=>window.removeEventListener("resize",skip))
  transition.ready.then(() => {
    document.documentElement.animate(pixelSweep(), {
      duration:innerWidth<769 ? 440 : 560,pseudoElement:"::view-transition-new(root)"
    })
  }).catch(skip)
}
