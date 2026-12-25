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
