import "server-only";
import { cookies } from "next/headers";
import type { Identity } from "./api";

export function backend() {
  return process.env.BACKEND_URL ?? "http://127.0.0.1:8004";
}

export async function getIdentity(): Promise<Identity | null> {
  const session = (await cookies()).get("cp_session");
  if (!session) return null;
  const response = await fetch(`${backend()}/api/v1/auth/me`, {
    headers: { cookie: `cp_session=${session.value}` },
    cache: "no-store",
    signal: AbortSignal.timeout(6000),
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("Session verification unavailable");
  return response.json();
}
