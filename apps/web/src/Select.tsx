import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react"
import { createPortal } from "react-dom"
import { Check, ChevronDown, Search } from "lucide-react"
import "./design.css"

type Option = {value:string,label:string,disabled?:boolean,keywords?:string}
type Props = {
  value:string, options:Option[], onChange:(value:string)=>void, disabled?:boolean,
  "aria-label":string, className?:string, placeholder?:string
}

// The portal stays inside the current modal so keyboard focus never leaves its focus trap.
export function Select({value,options,onChange,disabled,className="",placeholder="Select", "aria-label":name}:Props) {
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open,setOpen] = useState(false)
  const [query,setQuery] = useState("")
  const [index,setIndex] = useState(0)
  const [position,setPosition] = useState<CSSProperties>({})
  const items = options.filter(o=>[o.label,o.keywords].join(" ").toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
  const selected = options.find(o=>o.value===value)
  function show() {
    setQuery("")
    setIndex(Math.max(0,options.findIndex(o=>o.value===value)))
    setOpen(true)
  }
  function close() {
    setOpen(false)
    button.current?.focus({preventScroll:true})
  }
  function choose(item?:Option) {
    if (!item || item.disabled) return
    close()
    onChange(item.value)
  }
  useLayoutEffect(()=>{
    if (!open) return
    const anchor = button.current!
    function place() {
      const rect = anchor.getBoundingClientRect()
      const width = Math.min(innerWidth-24,Math.max(rect.width,260))
      const above = innerHeight-rect.bottom<260 && rect.top>innerHeight-rect.bottom
      setPosition({width,left:Math.max(12,Math.min(rect.left,innerWidth-width-12)),
        ...(above ? {bottom:innerHeight-rect.top+5} : {top:rect.bottom+5}),
        maxHeight:Math.max(100,Math.min(340,(above ? rect.top : innerHeight-rect.bottom)-16))})
    }
    function outside(event:Event) {
      if (event.target instanceof Node && !menu.current?.contains(event.target) && !anchor.contains(event.target)) setOpen(false)
    }
    place()
    menu.current?.querySelector("input")?.focus({preventScroll:true})
    document.addEventListener("pointerdown",outside,true)
    document.addEventListener("focusin",outside,true)
    window.addEventListener("resize",place)
    window.addEventListener("scroll",place,true)
    return ()=>{
      document.removeEventListener("pointerdown",outside,true)
      document.removeEventListener("focusin",outside,true)
      window.removeEventListener("resize",place)
      window.removeEventListener("scroll",place,true)
    }
  },[open])
  useEffect(()=>{
    if (open) document.getElementById(id+"-"+index)?.scrollIntoView({block:"nearest"})
  },[id,open,index,query])
  useEffect(()=>{ if(disabled) setOpen(false) },[disabled])
  return <>
    <button ref={button} type="button" className={"choice "+className} aria-label={name}
      aria-expanded={open} aria-haspopup="listbox" aria-controls={open?id:undefined}
      disabled={disabled} onClick={()=>open?close():show()}
      onKeyDown={e=>{
        if (["ArrowDown","ArrowUp"].includes(e.key)) { e.preventDefault(); show() }
        else if (e.key.length===1 && e.key!==" " && !e.ctrlKey && !e.altKey && !e.metaKey) {
          e.preventDefault(); show(); setIndex(0); setQuery(e.key)
        }
      }}><span>{selected?.label || placeholder}</span><ChevronDown/></button>
    {open && createPortal(<div className="choice-menu" ref={menu} style={position}
      onClick={e=>e.stopPropagation()} onKeyDown={e=>{
        e.stopPropagation()
        if (e.key==="Tab") { close(); return }
        if (!["ArrowDown","ArrowUp","Escape","Enter","Home","End"].includes(e.key)) return
        e.preventDefault()
        if (e.key==="Escape") close()
        else if (e.key==="Enter") choose(items[index])
        else if (items.length) {
          const delta = e.key==="ArrowUp" ? -1 : 1
          setIndex(e.key==="Home"?0:e.key==="End"?items.length-1:(index+delta+items.length)%items.length)
        }
      }}>
      <div className="choice-search"><input role="combobox" aria-label={"Search "+name}
        aria-controls={id} aria-expanded="true" aria-autocomplete="list" autoComplete="off"
        aria-activedescendant={items[index]?id+"-"+index:undefined} placeholder="Search…" value={query}
        onChange={e=>{setQuery(e.target.value);setIndex(0)}}/><Search aria-hidden/></div>
      <div role="listbox" aria-label={name} id={id}>
        {items.map((item,i)=><div key={item.value} role="option" id={id+"-"+i} aria-selected={item.value===value}
          aria-disabled={item.disabled} data-active={index===i} onMouseDown={e=>e.preventDefault()}
          onClick={()=>choose(item)}>{item.label}{item.value===value && <Check/>}</div>)}
      </div>
      {!items.length && <p role="status">No matches. Try a different search.</p>}
    </div>,button.current?.closest("dialog") || document.body)}
  </>
}
