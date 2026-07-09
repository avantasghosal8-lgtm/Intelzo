import type { NextConfig } from "next";

// Deliberately no `headers()` override adding X-Frame-Options or a
// restrictive Content-Security-Policy `frame-ancestors` — /session's entire
// purpose is being iframed by arbitrary third-party tenant sites (see
// public/widget.js). Don't add either without also adding a matching
// allowlist check, or the widget breaks everywhere it's installed.
const nextConfig: NextConfig = {};

export default nextConfig;
