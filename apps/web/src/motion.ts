import { useLayoutEffect, useRef } from "react"
import { gsap } from "gsap"

// Link the selected words to their inspector without moving keyboard targets.
export function useLineMotion(selection: string | number | null | undefined) {
  const studio = useRef<HTMLElement>(null)

  useLayoutEffect(() => {
    const root = studio.current
    if (!root || selection == null) return

    const motion = gsap.matchMedia()
    motion.add("(prefers-reduced-motion: no-preference)", () => {
      const prose = root.querySelector('.line[aria-pressed="true"] .prose')
      const detail = root.querySelector(".direction .detail")
      if (prose) gsap.from(prose, { opacity: 0.78, duration: 0.14, ease: "power1.out" })
      if (detail) gsap.from(detail, { y: 5, opacity: 0.75, duration: 0.2, ease: "power2.out" })
    })
    return () => motion.revert()
  }, [selection])

  return studio
}

export function useReveal(ref:{current:HTMLElement|null}, key:unknown) {
  useLayoutEffect(()=>{
    const node = ref.current
    if (!node || key==null) return
    const motion = gsap.matchMedia()
    motion.add("(prefers-reduced-motion: no-preference)",()=>{
      gsap.from(node,{y:8,opacity:0,duration:.22,ease:"power2.out",clearProps:"transform,opacity"})
    })
    return ()=>motion.revert()
  },[ref,key])
}

export function useWorkspaceMotion(ref:{current:HTMLElement|null}, project?:string) {
  useLayoutEffect(()=>{
    const root = ref.current
    if (!root || !project) return
    window.scrollTo(0,0)
    root.querySelector<HTMLElement>('.line[aria-pressed="true"]')?.focus({preventScroll:true})
    const motion = gsap.matchMedia()
    motion.add("(prefers-reduced-motion: no-preference)",()=>{
      const panels = root.querySelectorAll(".canvas,.cast,.direction,.transport")
      const people = root.querySelectorAll(".person")
      const enter = gsap.timeline({defaults:{opacity:0,y:8,ease:"power2.out",clearProps:"transform,opacity"}})
      enter.from(panels,{duration:.32,stagger:.045})
      if (people.length) enter.from(people,{duration:.24,stagger:{each:.03,amount:Math.min(.24,people.length*.03)}},.11)
    })
    return ()=>motion.revert()
  },[ref,project])
}

export async function leaveComposer(signal:AbortSignal) {
  const composer = document.querySelector(".welcome .intro")
  if (!composer || !matchMedia("(prefers-reduced-motion: no-preference)").matches) return
  const tween = gsap.to(composer,{opacity:0,y:-8,duration:.15,ease:"power2.in"})
  await tween
  if (signal.aborted) tween.revert()
}
