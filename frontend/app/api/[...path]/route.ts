import { backend } from "@/lib/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (path[0] !== "v1" || path.some((part) => !/^[\w.-]+$/.test(part) || part === "." || part === "..")) {
    return new Response(null, { status: 404 });
  }
  const headers = new Headers();
  for (const name of ["content-type", "cookie", "origin", "x-csrf-token", "range", "x-browser-ticket"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method, headers, cache: "no-store", redirect: "manual",
      signal: AbortSignal.timeout(30000),
    };
    if (request.body) Object.assign(init, { body: request.body, duplex: "half" });
    const result = await fetch(
      `${backend()}/api/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`, init,
    );
    const output = new Headers();
    for (const name of ["content-type", "content-disposition", "content-range", "accept-ranges",
      "cache-control", "x-correlation-id", "retry-after", "location", "referrer-policy", "content-security-policy", "x-content-type-options"]) {
      const value = result.headers.get(name);
      if (value) output.set(name, value);
    }
    for (const cookie of result.headers.getSetCookie()) output.append("set-cookie", cookie);
    return new Response(request.method === "HEAD" ? null : result.body, { status: result.status, headers: output });
  } catch {
    return Response.json({ error: { code: "backend_unavailable", message: "The API is unavailable. Try again shortly." } },
      { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as DELETE, proxy as PATCH, proxy as HEAD };
