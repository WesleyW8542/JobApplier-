export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000";

export type OperatingMode = "dry_run" | "review" | "autonomous";

export type SystemInfo = {
  version: string;
  environment: string;
  default_operating_mode: OperatingMode;
  components: Record<string, string>;
};

export async function getSystemInfo(signal?: AbortSignal): Promise<SystemInfo> {
  const res = await fetch(`${API_BASE_URL}/api/system/info`, { signal, cache: "no-store" });
  if (!res.ok) throw new Error(`Backend responded ${res.status}`);
  return res.json();
}
