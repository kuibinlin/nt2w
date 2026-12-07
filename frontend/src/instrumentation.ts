/** Runs once when the server starts. Node-only code lives in instrumentation-node.ts. */
export async function register() {
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { stopUnlessConfigured } = await import("./instrumentation-node");
    stopUnlessConfigured();
  }
}
