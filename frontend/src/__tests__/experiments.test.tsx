import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/experiments", useSearchParams: () => new URLSearchParams() }));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn() }) }));

const list = vi.fn();
const remove = vi.fn();
vi.mock("@/services/api", async (orig) => {
  const real = await orig<typeof import("@/services/api")>();
  return { ...real, api: { ...real.api, experiments: { ...real.api.experiments, list: () => list(), remove: (id: string) => remove(id) } } };
});

import ExperimentsPage from "@/app/experiments/page";

const exp = (id: string, name: string, c: number | null, synthetic = false) => ({
  id, name, composition_wt_pct: c, is_synthetic: synthetic, sensor_id: null, sampling_interval_s: 0.004, duration_s: 500, material_notes: null, notes: null,
  created_at: "2026-11-29T10:00:00Z", updated_at: "2026-11-29T10:00:00Z", datasets: [],
  latest: { feature_set_id: "f", n_taps: 3993, median_vpp_v: 0.657, drift_pct: -8.3, stability_label: "decreasing" },
});

beforeEach(() => { list.mockReset(); remove.mockReset(); });

describe("experiments page", () => {
  it("renders stored experiments with their computed metrics", async () => {
    list.mockResolvedValue([exp("a", "PVDF + 10 wt% BaTiO3", 10), exp("s", "[SYNTHETIC] Validation set", null, true)]);
    render(<ExperimentsPage />);
    expect(await screen.findByText("PVDF + 10 wt% BaTiO3")).toBeInTheDocument();
    // The stored "[SYNTHETIC] " prefix is replaced by a visible Synthetic badge.
    expect(screen.getByText("Validation set")).toBeInTheDocument();
    expect(screen.getAllByText(/^Synthetic$/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("3,993").length).toBeGreaterThan(0);
  });

  it("asks for confirmation before deleting and then calls the API", async () => {
    list.mockResolvedValueOnce([exp("a", "Film A", 10)]).mockResolvedValue([]);
    remove.mockResolvedValue(undefined);
    render(<ExperimentsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete Film A" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(remove).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("a"));
  });

  it("shows an error state with retry when the API fails", async () => {
    list.mockRejectedValueOnce(new Error("Cannot reach the API")).mockResolvedValue([]);
    render(<ExperimentsPage />);
    expect(await screen.findByText(/Cannot reach the API/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /retry/i }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
  });
});
