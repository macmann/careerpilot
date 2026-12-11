export type Identity = {
  id: string;
  email: string;
  display_name: string;
  role: "admin" | "user";
  platform_admin: boolean;
  workspace_name: string;
  workspace_id: string;
  csrf: string;
  must_change_password: boolean;
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public correlation?: string) {
    super(message);
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (typeof options.body === "string") headers.set("Content-Type", "application/json");
  const response = await fetch(`/api/v1${path}`, { ...options, headers, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.error?.message ?? "The request could not be completed.",
      body?.error?.correlation_id);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}
