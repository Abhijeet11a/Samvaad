import test from "node:test"
import assert from "node:assert/strict"
import {defaults,position,restore,peaks,mayClip} from "./mix.ts"

test("restore line mix after edits, rejecting duplicates and corrupt values",()=>{
  const b = {...defaults("b"),gap:200}
  assert.deepEqual(restore(["a","b","c"],[b,b,defaults("gone"),{...defaults("c"),volume:200}]),
    [b,defaults("a"),defaults("c")])
})
test("signed pauses preserve clip order and allow overlap",()=>{
  const clips = position([defaults("a"),{...defaults("b"),gap:-500},{...defaults("c"),gap:250}],()=>300)
  assert.deepEqual(clips.map(c=>c.start),[0,0,550])
})
test("waveform uses absolute peak amplitudes",()=>{
  assert.equal(peaks(new Float32Array([0,-.5,.25])).path,"M0 26v48")
})
test("warn about overlapping full-scale clips but allow safe gain and adjacent boundaries",()=>{
  const first = {start:0,end:500,volume:50}
  assert.equal(mayClip([first,{...first,volume:51}]),true)
  assert.equal(mayClip([first,first]),false)
  assert.equal(mayClip([first,{start:500,end:700,volume:100}]),false)
})
