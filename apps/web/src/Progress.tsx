import "./progress.css"

export function Progress({label,done,total,unit="lines"}:{
  label:string,done?:number,total?:number,unit?:string
}) {
  const count = done!==undefined && total ? `${done} of ${total} ${total===1 ? unit.slice(0,-1) : unit}` : ""
  return <div className="generation">
    <div role="status" aria-atomic="true">{label}{count && <span>{count}</span>}</div>
    <div className="generation-track" role="progressbar" aria-label={label}
      aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-valuetext={count || undefined}>
      <div style={done!==undefined && total ? {width:100*done/total+"%"} : undefined}/>
    </div>
  </div>
}
