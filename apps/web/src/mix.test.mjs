import {generationPhase} from "./mix.ts"
import test from "node:test"
import assert from "node:assert/strict"
import {defaults,position,restore,peaks,mayClip,playbackOrigin,playbackWindow} from "./mix.ts"

test("generation shows real counts only while matching takes are known",()=>{
  assert.deepEqual(generationPhase(false,true,false,0,7),{label:"Checking recordings…"})
  assert.deepEqual(generationPhase(true,false,true,3,7),{label:"Synthesizing voices…",done:3,total:7})
  assert.deepEqual(generationPhase(true,false,false,3,7),{label:"Recordings ready",done:3,total:7})
  assert.deepEqual(generationPhase(true,false,true,7,7),{label:"Generating a new take…"})
  assert.deepEqual(generationPhase(true,false,false,7,7),{label:"Loading audio…"})
})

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

test("delayed device startup and replay schedule sample zero, seek only skips elapsed audio",()=>{
  const origin = playbackOrigin(3,.125)
  assert.equal(origin,3.25)
  assert.deepEqual(playbackWindow(origin,0,0),{begin:3.25,offset:0})
  assert.deepEqual(playbackWindow(origin,500,200),{begin:3.55,offset:0})
  assert.deepEqual(playbackWindow(origin,100,350),{begin:3.25,offset:.25})
  assert.equal(playbackWindow(playbackOrigin(6,.01),0,0).offset,0)
})
