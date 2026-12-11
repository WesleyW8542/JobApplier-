import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "ja_session";
const PUBLIC_PATHS = ["/login", "/register"];

/**
 * Optimistic redirect only: sends visitors without a session cookie to /login.
 * It does NOT validate the session. The backend authorizes every API request.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSession = request.cookies.has(SESSION_COOKIE);
  const isPublic = PUBLIC_PATHS.includes(pathname);

  if (!hasSession && !isPublic) {
    const url = new URL("/login", request.url);
    if (pathname !== "/") url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  // Skip API calls (proxied to the backend), Next internals and static files.
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)"],
};
