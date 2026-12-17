import { describe, expect, it } from "vitest";
import { safeExternalUrl, safeNextPath } from "../../src/lib/safe";

describe("safeNextPath", () => {
  it("keeps same-site paths", () => {
    expect(safeNextPath("/projects/abc?tab=ask#x")).toBe("/projects/abc?tab=ask#x");
    expect(safeNextPath("/settings")).toBe("/settings");
  });
  it("refuses anything that could leave the site", () => {
    for (const bad of ["//evil.com", "/\\evil.com", "/\\/evil.com", "https://evil.com", "javascript:alert(1)",
                       "evil.com", "", null, undefined, "/%5Cevil.com\\"]) {
      expect(safeNextPath(bad as string)).toBe("/library");
    }
  });
});

describe("safeExternalUrl", () => {
  it("allows web links only", () => {
    expect(safeExternalUrl("https://arxiv.org/abs/1706.03762")).toBe("https://arxiv.org/abs/1706.03762");
    for (const bad of ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<script>x</script>",
                       "vbscript:msgbox", "not a url", "", null]) {
      expect(safeExternalUrl(bad as string)).toBeUndefined();
    }
  });
});
