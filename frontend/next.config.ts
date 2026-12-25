import type { NextConfig } from "next";

const capacitor = process.env.CAPACITOR_BUILD === "1";

const nextConfig: NextConfig = {
  productionBrowserSourceMaps: false,
  poweredByHeader: false,
  output: capacitor ? "export" : undefined,
  trailingSlash: capacitor,
  images: { unoptimized: true },
  turbopack: {
    root: "..",
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
