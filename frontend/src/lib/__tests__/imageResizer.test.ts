import { describe, expect, it } from "vitest";
import { computeTargetDimensions } from "../imageResizer";

describe("computeTargetDimensions", () => {
  it("keeps images smaller than 1024px unchanged", () => {
    expect(computeTargetDimensions(800, 600, 1024)).toEqual({ width: 800, height: 600 });
  });

  it("scales landscape images down proportionally to maxDim 1024", () => {
    expect(computeTargetDimensions(2048, 1024, 1024)).toEqual({ width: 1024, height: 512 });
  });

  it("scales portrait images down proportionally to maxDim 1024", () => {
    expect(computeTargetDimensions(1080, 1920, 1024)).toEqual({ width: 576, height: 1024 });
  });
});
