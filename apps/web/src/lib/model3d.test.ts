import { describe, expect, it } from "vitest";

import { formatDimensions, readModel3DFacts } from "./model3d";

describe("readModel3DFacts", () => {
  it("reads the generator's model3d block", () => {
    const facts = readModel3DFacts({
      model3d: {
        format: "glb",
        vertex_count: 288,
        triangle_count: 576,
        material_count: 1,
        texture_count: 0,
        dimensions: [1, 0.28, 1],
        validation: { valid: true, errors: [], warnings: ["1 degenerate (zero-area) triangles"] },
      },
    });
    expect(facts).toEqual({
      format: "glb",
      vertexCount: 288,
      triangleCount: 576,
      materialCount: 1,
      textureCount: 0,
      dimensions: [1, 0.28, 1],
      valid: true,
      errors: [],
      warnings: ["1 degenerate (zero-area) triangles"],
    });
  });

  it("returns null when there is no 3D block and tolerates malformed fields", () => {
    expect(readModel3DFacts({})).toBeNull();
    expect(readModel3DFacts(null)).toBeNull();
    const facts = readModel3DFacts({ model3d: { dimensions: [1, "x", 2], validation: null } });
    expect(facts?.dimensions).toBeNull();
    expect(facts?.valid).toBe(false);
    expect(facts?.triangleCount).toBe(0);
  });
});

describe("formatDimensions", () => {
  it("formats metres with two decimals", () => {
    expect(formatDimensions([1, 0.28, 1])).toBe("1.00 × 0.28 × 1.00 m");
    expect(formatDimensions(null)).toBe("—");
  });
});
