import type { NextConfig } from "next";

const capacitor = process.env.CAPACITOR_BUILD === "1";

const nextConfig: NextConfig = {
  // 개발 화면을 127.0.0.1·localhost·Tailscale 이름/주소로 열어도 버튼이 동작하게 합니다.
  allowedDevOrigins: ["127.0.0.1", "localhost", "juns-macmini", "100.64.193.121"],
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
