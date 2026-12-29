import { test } from "node:test"
import assert from "node:assert/strict"
import { readScript, verifyAnalysis, queueLines, StudioError } from "./script.ts"

test("UTF-8 imports preserve mixed scripts, punctuation and blank lines", async () => {
  const text = "Aanya: नमस्ते 🌱\r\n\r\nKabir: Hello."
  assert.equal(await readScript(new File([text], "Scene.MD")), text)
})
test("rejects incompatible files before replacing the script", async () => {
  for (const file of [new File(["hi"], "bad.txt.exe"), new File([new Uint8Array([255])], "bad.txt"), new File(["\0"], "bad.txt"), new File([" "], "blank.md"), new File(["x".repeat(10001)], "long.txt")]) {
    await assert.rejects(readScript(file))
  }
})
test("preserve ambiguous speakers and reject changed or stale results", () => {
  const text = "“Stop!”"
  const result = { mode: "local", blocks: [{ kind:"dialogue", text, speaker:null, direction:null }] }
  assert.deepEqual(verifyAnalysis(result,text,"local"), result)
  assert.throws(() => verifyAnalysis(result, text + " ", "local"))
  assert.throws(() => verifyAnalysis(result, text, "sarvam"))
  assert.throws(() => verifyAnalysis({ blocks: [{}], mode:"local" }, text,"local"))
})
import { preferred, castVoice, compatible } from "./script.ts"

const line = {id:"line", spoken:"Hello", language:"", emotion:"neutral", sound:"none", selected:null}
const speaker = {voice:"a", language:"en-IN"}
const take = {id:"first", line:"line", state:"done", text:"Hello", ...speaker, emotion:"neutral", sound:"none"}

test("playback excludes stale settings and failed takes by default", () => {
  assert.equal(preferred(line,speaker,[{...take,state:"failed"},take]),take)
  for (const changed of [{voice:"b"}, {language:"hi-IN"}, {emotion:"sad"}, {sound:"sigh"}, {text:"other"}, {line:"other"}]) {
    assert.equal(compatible(line,speaker,{...take,...changed}), false)
  }
  assert.equal(preferred(line,undefined,[take]),undefined)
})
test("an explicit take can differ in settings but must match the original line", () => {
  const selected = {...line, selected:"first", language:"hi-IN"}
  assert.equal(preferred(selected,speaker,[{...take,id:"second",language:"hi-IN"},take]),take)
  assert.equal(preferred(selected,speaker,[{...take,text:"other"}]),undefined)
})
test("casting uses an unassigned voice until the inventory is exhausted", () => {
  assert.equal(castVoice(["a","b"],[speaker]),"b")
  assert.equal(castVoice(["a"],[speaker]),"a")
  assert.equal(castVoice([],[]),undefined)
})

test("prefer distinct voice identities and track changes in delivery settings", () => {
  assert.equal(castVoice(["a_hi","b_en"],[{voice:"a_en"}]),"b_en")
  for (const changed of [{pace:1.5},{pitch:-.1},{loudness:.5}]) {
    assert.equal(compatible(line,speaker,{...take,...changed}),false)
  }
})
import { voiceLabel, submitJob } from "./script.ts"

test("voice labels retain the entire persona style", () => {
  assert.equal(voiceLabel("kavya_hi_conversational"), "Kavya · HI · Conversational")
  assert.equal(voiceLabel("ritu_hi_customer_warm"), "Ritu · HI · Customer Warm")
  assert.notEqual(voiceLabel("a_en_ads_formal"), voiceLabel("a_en_ads_informal"))
})

test("cancel all also cancels the revision-bound request still in flight", async t => {
  let cancelled = false
  const calls = []
  t.mock.method(globalThis, "fetch", async (url,options) => {
    if (url==="/api/session") return Response.json({token:"test-session"})
    assert.equal(new Headers(options.headers).get("Authorization"),"Bearer test-session")
    calls.push([url, JSON.parse(options.body)])
    return Response.json({id:"job1",state:url.endsWith("/cancel") ? "cancelled" : "running"})
  })
  const request = submitJob({id:"studio",revision:7},"line",false,()=>cancelled)
  cancelled = true
  assert.equal((await request).state,"cancelled")
  assert.equal(calls[0][1].revision,7)
  assert.equal(calls[1][0],"/api/jobs/job1/cancel")
})

test("editing selects spoken words after the speaker and preserves blank lines", async () => {
  const {speechRange} = await import("./script.ts")
  const lines = [{text:"A train 🚆.\n\n"}, {text:"Meera: Meera: सुनो।\n", spoken:"Meera: सुनो।"}]
  const [start,end] = speechRange(lines,1)
  const script = lines.map(l=>l.text).join("")
  assert.equal(script.slice(start,end),lines[1].spoken)
  assert.equal(script.slice(0,start)+"Hello"+script.slice(end),"A train 🚆.\n\nMeera: Hello\n")
})

test("line selection follows browser textarea line ending normalization", async () => {
  const {speechRange} = await import("./script.ts")
  const lines = [{text:"First.\r\n\r\n"}, {text:"M:\r\nTwo\r\nlines\r\n", spoken:"Two\r\nlines"}]
  const [start,end] = speechRange(lines,1)
  assert.equal(lines.map(l=>l.text).join("").replaceAll("\r\n","\n").slice(start,end),"Two\nlines")
})

test("long story queue bounds pending work, skips invalid lines and retries only refusals",async()=>{
  const lines = Array.from({length:55},(_,i)=>String(i))
  let peak=0, pending=0, refusals=0
  const accepted=[]
  await assert.rejects(queueLines(lines,0,()=>true,async line=>{
    if (line==="0") throw new StudioError("Line 1 has invalid brackets.",422)
    if (line==="2" && !refusals++) throw new StudioError("Voice queue is full.",429)
    peak=Math.max(peak,++pending)
    accepted.push(line)
    return {state:"queued",id:line}
  },async()=>{pending=0;return []},async()=>{}),/Line 1/)
  assert.equal(peak,8)
  assert.deepEqual(accepted,lines.slice(1))
})

test("bulk submission stops on cancellation, timeouts and persistent backpressure",async()=>{
  for(const [error,expected] of [[new Error("timeout"),1],[new StudioError("Voice queue is full.",429),4]]) {
    let calls=0
    await assert.rejects(queueLines(["a","b"],0,()=>true,async()=>{calls++;throw error},async()=>[],async()=>{}))
    assert.equal(calls,expected)
  }
  let active=true
  await queueLines(["a"],8,()=>active,async()=>assert.fail(),async()=>assert.fail(),async()=>{active=false})
})
test("public studio starts one guest before parallel calls, protects the bearer and gives each POST a unique key", async t => {
  const calls = []
  globalThis.document = {querySelector:()=>({content:"public"})}
  t.after(()=>{delete globalThis.document})
  const {apiFetch} = await import("./session.ts?guest")
  t.mock.method(globalThis,"fetch",async (path,options)=>{
    calls.push({path,options})
    if (path==="/api/account") return Response.json({signedIn:false,remaining:500,limit:500,accountLimit:3000})
    if (path==="/api/session") return Response.json({token:"test"})
    return Response.json({})
  })
  await Promise.all([apiFetch("/api/jobs",{method:"POST"}),apiFetch("/api/jobs",{method:"POST"})])
  assert.deepEqual(calls.map(c=>c.path),["/api/account","/api/session","/api/jobs","/api/jobs"])
  for(const {options} of calls) {
    assert.equal(options.credentials,"same-origin")
    assert.equal(options.redirect,"error")
  }
  const keys = calls.slice(1).map(c=>new Headers(c.options.headers).get("Idempotency-Key"))
  assert.equal(new Set(keys).size,3)
  assert.ok(keys.every(k=>k && k.length===36))
})

test("missing or malformed guest allowance blocks studio initialization",async t=>{
  globalThis.document = {querySelector:()=>({content:"public"})}
  t.after(()=>{delete globalThis.document})
  const {apiFetch} = await import("./session.ts?invalid")
  const calls = []
  t.mock.method(globalThis,"fetch",async path=>{
    calls.push(path)
    return Response.json({signedIn:false,remaining:501,limit:500,accountLimit:3000})
  })
  await assert.rejects(apiFetch("/api/status"))
  assert.deepEqual(calls,["/api/account"])
})

test("legacy browsers can import PDF, dictate, write and analyze with cancellation and deadlines", async t=>{
  const {timed} = await import("./deadline.ts")
  const {apiFetch} = await import("./session.ts?legacy")
  const {any,timeout} = AbortSignal
  t.after(()=>Object.assign(AbortSignal,{any,timeout}))
  AbortSignal.any = AbortSignal.timeout = undefined
  const calls = []
  t.mock.method(globalThis,"fetch",async (path,{signal})=>{
    assert.ok(signal instanceof AbortSignal)
    calls.push(path)
    return Response.json(path==="/api/session" ? {token:"mock"} : {text:"hello"})
  })
  for (const path of ["document","dictate","write","analyze"]) {
    const body = path==="document" ? new Blob(["%PDF"],{type:"application/pdf"}) :
      path==="dictate" ? new Blob(["voice"],{type:"audio/webm"}) : "{}"
    const result = await timed(500, new AbortController().signal, async signal=>
      (await apiFetch("/api/"+path,{method:"POST",body,signal})).json())
    assert.equal(result.text,"hello")
  }
  assert.deepEqual(calls,["/api/session","/api/document","/api/dictate","/api/write","/api/analyze"])
  const parent = new AbortController()
  const wait = signal=>new Promise((_,reject)=>signal.addEventListener("abort",()=>reject(signal.reason)))
  const pending = timed(500,parent.signal,wait)
  parent.abort(new Error("user cancelled"))
  await assert.rejects(pending,e=>e===parent.signal.reason)
  await assert.rejects(timed(500,parent.signal,()=>assert.fail()),/user cancelled/)
  await assert.rejects(timed(5,undefined,wait),{name:"TimeoutError"})
})

test("email login confirmation cannot reuse a guest request started before sign-in", async t=>{
  globalThis.document = {querySelector:()=>({content:"public"})}
  t.after(()=>{delete globalThis.document})
  const {readAccount,accountRequest} = await import("./session.ts?email")
  let signed = false
  const first = Promise.withResolvers()
  t.mock.method(globalThis,"fetch",async (path,options)=>{
    if (path==="/api/auth/login") {
      assert.equal(options.method,"POST")
      assert.equal(options.credentials,"same-origin")
      assert.equal(options.redirect,"error")
      assert.equal(options.cache,"no-store")
      assert.equal(options.headers.get("Content-Type"),"application/json")
      signed = true
      return Response.json({ok:true})
    }
    assert.equal(path,"/api/account")
    if (!signed) return first.promise
    return Response.json({signedIn:true,emailAuth:true,provider:"email",email:"reader@example.invalid",
      remaining:3000,limit:3000,accountLimit:3000})
  })
  const guest = readAccount()
  await accountRequest("auth/login","POST",{email:"reader@example.invalid",password:"fixture only for this test"})
  const confirmed = readAccount(true)
  first.resolve(Response.json({signedIn:false,remaining:500,limit:500,accountLimit:3000}))
  assert.equal((await guest).signedIn,false)
  assert.equal((await confirmed).signedIn,true)
})

test("remaining allowance and result count", async () => {
  const {excessWords, lineCount} = await import("./script.ts")
  for (const n of [499,500,501]) assert.equal(excessWords("go ".repeat(n), {remaining:500}), n===501 ? 1 : 0)
  assert.equal(excessWords("go ".repeat(3001), {remaining:3000}), 1)
  assert.equal(excessWords("go ".repeat(3001), {remaining:0, unlimited:true}), 0)
  assert.equal(excessWords("one two three", {remaining:2}), 1)
  assert.equal(excessWords("...", {remaining:0}), 1)
  assert.equal(excessWords("don't चलो यहाँ 你好", {remaining:1}), 4)
  assert.equal(excessWords("hello", null), 0)
  assert.equal(lineCount(1), "1 line")
  assert.equal(lineCount(2), "2 lines")
})
