export function checkAbort(signal?:AbortSignal | null) {
  if (signal?.aborted) throw signal.reason ?? new DOMException("Cancelled", "AbortError")
}

// Keep the deadline active through body consumption, including streamed downloads.
export async function timed<T>(ms:number, parent:AbortSignal | undefined, run:(signal:AbortSignal)=>Promise<T>):Promise<T> {
  checkAbort(parent)
  const controller = new AbortController()
  const cancel = () => controller.abort(parent?.reason)
  const timeout = new DOMException("Request timed out. Please try again.", "TimeoutError")
  const timer = setTimeout(()=>controller.abort(timeout), ms)
  parent?.addEventListener("abort", cancel, {once:true})
  try {
    const result = await run(controller.signal)
    checkAbort(controller.signal)
    return result
  } catch (error) {
    checkAbort(controller.signal)
    throw error
  } finally {
    clearTimeout(timer)
    parent?.removeEventListener("abort", cancel)
  }
}
