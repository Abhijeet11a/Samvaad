export const limit = 10000
export type Mode = "local" | "sarvam"
export type Block = {
  speaker: string | null
  kind: "dialogue" | "narration"
  text: string
  direction: string | null
}
export type Analysis = { blocks: Block[], mode: Mode }

export async function readScript(file: File) {
  if (!/\.(txt|md)$/i.test(file.name)) throw Error("Choose a .txt or .md file.")
  if (file.size > limit * 4 + 3) throw Error("Import up to 10,000 characters.")
  let text: string
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
  } catch {
    throw Error("Save your script as UTF-8 text and try again.")
  }
  if (!text.trim() || text.includes("\0")) throw Error("Choose a non-empty text file.")
  if (Array.from(text).length > limit) throw Error("Import up to 10,000 characters.")
  return text
}

export function verifyAnalysis(value: Analysis, text: string, mode: Mode) {
  const optionalString = (v: unknown) => v === null || typeof v === "string"
  if (value?.mode !== mode || !Array.isArray(value.blocks) ||
      !value.blocks.every(b => b && typeof b.text === "string" &&
        ["dialogue", "narration"].includes(b.kind) &&
        optionalString(b.direction) && optionalString(b.speaker)) ||
      value.blocks.map(b => b.text).join("") !== text) {
    throw Error("The analysis did not match your script. Your original is unchanged.")
  }
  return value
}
