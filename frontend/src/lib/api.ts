/**
 * Browser API client. Requests go to same-origin `/api/*`, which Next.js rewrites to
 * the FastAPI backend (see next.config.ts). The session lives in an httpOnly cookie
 * that JavaScript can't read.
 */

export type OperatingMode = "dry_run" | "review" | "autonomous";

export type SystemInfo = {
  version: string;
  environment: string;
  default_operating_mode: OperatingMode;
  components: Record<string, string>;
};

export type Me = { id: string; email: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public fieldErrors: Record<string, string> = {},
    /** Machine-readable code, e.g. "reauth_required". */
    public code?: string,
    /** The structured `detail` object, when the server sent one. */
    public data?: Record<string, unknown>,
  ) {
    super(message);
  }
}

type FastApiValidationError = { loc: (string | number)[]; msg: string };

function parseError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(status, detail);
  if (detail && typeof detail === "object" && "message" in detail) {
    const d = detail as Record<string, unknown>;
    return new ApiError(status, String(d.message), {}, typeof d.code === "string" ? d.code : undefined, d);
  }
  if (Array.isArray(detail)) {
    // FastAPI 422: map each error to a dotted field path, e.g. "education.0.end_date".
    const fields: Record<string, string> = {};
    for (const e of detail as FastApiValidationError[]) {
      fields[e.loc.filter((p) => p !== "body").join(".")] = e.msg.replace(/^Value error, /, "");
    }
    return new ApiError(status, "Please fix the highlighted fields.", fields);
  }
  return new ApiError(status, status >= 500 ? "Server error. Try again." : `Request failed (${status}).`);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      credentials: "same-origin",
      cache: "no-store",
      // FormData sets its own multipart Content-Type (with boundary).
      headers: init.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init.headers },
    });
  } catch {
    throw new ApiError(0, "Can’t reach the server. Is the backend running?");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) throw parseError(res.status, body);
  return body as T;
}

export const getSystemInfo = (signal?: AbortSignal) => api<SystemInfo>("/system/readiness", { signal });

/** Like `api`, for endpoints that return a file. Errors are parsed the same way. */
export async function apiBlob(path: string, init: RequestInit = {}): Promise<{ blob: Blob; filename: string }> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      credentials: "same-origin",
      cache: "no-store",
      headers: init.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init.headers },
    });
  } catch {
    throw new ApiError(0, "Can’t reach the server. Is the backend running?");
  }
  if (!res.ok) throw parseError(res.status, await res.json().catch(() => null));
  const match = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "");
  return { blob: await res.blob(), filename: match?.[1] ?? "download" };
}
