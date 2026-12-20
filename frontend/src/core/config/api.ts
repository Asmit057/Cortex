/**
 * Base URL of the versioned backend API.
 *
 * NEXT_PUBLIC_API_URL may be given with or without the /api/v1 suffix
 * (http://localhost:8000 or http://localhost:8000/api/v1). Next.js inlines it
 * at build time, so changing it requires a rebuild.
 */
const configured = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export const API_V1_URL = configured.endsWith("/api/v1")
  ? configured
  : `${configured}/api/v1`;
