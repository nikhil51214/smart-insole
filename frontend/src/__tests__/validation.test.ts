import { describe, expect, it } from "vitest";
import { emptyFields, toPayload, validateFields } from "@/features/experiments/experiment-form";
import { validateFile } from "@/features/experiments/upload-dropzone";

describe("experiment form validation", () => {
  it("requires a name", () => {
    expect(validateFields(emptyFields())).toBe("Experiment name is required.");
  });
  it("rejects compositions outside 0 to 100 wt%", () => {
    expect(validateFields({ ...emptyFields(), name: "A", composition: "120" })).toMatch(/between 0 and 100/);
  });
  it("rejects non-positive sampling intervals and durations", () => {
    expect(validateFields({ ...emptyFields(), name: "A", sampling_ms: "0" })).toMatch(/Sampling interval/);
    expect(validateFields({ ...emptyFields(), name: "A", duration_s: "-5" })).toMatch(/Duration/);
  });
  it("accepts a valid form and converts units for the API", () => {
    const f = { ...emptyFields(), name: "  Film B ", composition: "10", sampling_ms: "4", duration_s: "500" };
    expect(validateFields(f)).toBeNull();
    expect(toPayload(f)).toMatchObject({ name: "Film B", composition_wt_pct: 10, sampling_interval_s: 0.004, duration_s: 500 });
  });
});

describe("upload file validation", () => {
  it("accepts supported instrument exports", () => {
    expect(validateFile(new File(["x"], "scope.csv"))).toBeNull();
    expect(validateFile(new File(["x"], "scope.XLSX"))).toBeNull();
  });
  it("rejects unsupported formats and empty files", () => {
    expect(validateFile(new File(["x"], "photo.png"))).toMatch(/Unsupported/i);
    expect(validateFile(new File([], "empty.csv"))).toMatch(/empty/i);
  });
});
