import { useLayoutEffect, useRef, type MouseEvent, type RefObject } from "react"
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

// Controlled variant of Magic UI's theme reveal. No theme preference is stored.
export function toggleTheme(event:MouseEvent<HTMLButtonElement>, onTheme:()=>void) {
  if (!document.startViewTransition || !matchMedia(motionAllowed).matches) return onTheme()
  const rect = event.currentTarget.getBoundingClientRect()
  const x = (rect.left + rect.width/2) / innerWidth * 100
  const y = (rect.top + rect.height/2) / innerHeight * 100
  const transition = document.startViewTransition(() => flushSync(onTheme))
  transition.ready.then(() => {
    document.documentElement.animate({
      clipPath:[`circle(0% at ${x}% ${y}%)`, `circle(145% at ${x}% ${y}%)`]
    }, {duration:320,easing:"ease-out",pseudoElement:"::view-transition-new(root)"})
  }).catch(() => { /* A second toggle or hidden tab can skip the transition. */ })
}
