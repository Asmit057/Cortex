import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  env: {
    // On Vercel the backend is served from the same domain under /api (vercel.json)
    NEXT_PUBLIC_API_URL:
      process.env.NEXT_PUBLIC_API_URL ||
      (process.env.VERCEL ? "/" : "http://localhost:8000"),
  },
};

export default nextConfig;
