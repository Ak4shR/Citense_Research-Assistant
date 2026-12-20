import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/auth/", "/library", "/projects/", "/papers/", "/compare", "/settings"] },
    sitemap: "https://citense-web.vercel.app/sitemap.xml",
  };
}
