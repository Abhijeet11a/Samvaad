import { test } from "node:test"
import assert from "node:assert/strict"
import { readScript, verifyAnalysis } from "./script.ts"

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
