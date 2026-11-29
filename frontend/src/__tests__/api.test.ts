import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, waitForJob } from "@/services/api";

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

afterEach(() => vi.restoreAllMocks());

describe("API client", () => {
  it("returns parsed JSON on success", async () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(reply(200, [{ id: "a", name: "Film A" }]));
    const list = await api.experiments.list();
    expect(list[0].name).toBe("Film A");
  });

  it("surfaces the backend detail message as an ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(reply(404, { detail: "Experiment not found." }));
    await expect(api.experiments.get("x")).rejects.toMatchObject({ status: 404, message: "Experiment not found." });
  });

  it("formats FastAPI validation errors", async () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(reply(422, { detail: [{ loc: ["body", "name"], msg: "Field required" }] }));
    await expect(api.experiments.create({})).rejects.toThrow("name: Field required");
  });

  it("reports an unreachable backend clearly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const err = await api.health().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/Cannot reach the API/);
  });

  it("sends a JSON content type only with a JSON body, so reads need no CORS preflight", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(() => reply(200, { id: "e1" }));
    await api.experiments.list();
    const getHeaders = new Headers((spy.mock.calls[0][1] as RequestInit).headers);
    expect(getHeaders.has("Content-Type")).toBe(false);
    await api.experiments.create({ name: "x" });
    const postHeaders = new Headers((spy.mock.calls[1][1] as RequestInit).headers);
    expect(postHeaders.get("Content-Type")).toBe("application/json");
  });

  it("handles 204 responses for deletes", async () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(Promise.resolve(new Response(null, { status: 204 })));
    await expect(api.experiments.remove("x")).resolves.toBeUndefined();
  });

  it("sends uploads as multipart form data without a JSON content type", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockReturnValue(reply(200, { id: "d1" }));
    await api.experiments.upload("e1", new File(["TIME,CH1\n0,1\n"], "a.csv"), { segment_mode: "first", window_end_s: 500 });
    const [, init] = spy.mock.calls[0];
    expect(init?.body).toBeInstanceOf(FormData);
    expect((init?.body as FormData).get("window_end_s")).toBe("500");
    expect(init?.headers).toBeUndefined();
  });

  it("polls a background job until it finishes", async () => {
    const states = ["queued", "running", "done"];
    vi.spyOn(globalThis, "fetch").mockImplementation(() => reply(200, { id: "j", status: states.shift(), progress: 1 }));
    const seen: string[] = [];
    const job = await waitForJob("j", (j) => seen.push(j.status), 1);
    expect(job.status).toBe("done");
    expect(seen).toEqual(["queued", "running", "done"]);
  });
});
