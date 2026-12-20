import type { MetadataRoute } from "next";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["", "/demo", "/privacy"].map((path) => ({ url: "https://citense-web.vercel.app" + path }));
}
