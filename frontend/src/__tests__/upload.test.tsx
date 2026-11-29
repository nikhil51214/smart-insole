import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/upload", useSearchParams: () => new URLSearchParams() }));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn() }) }));
const create = vi.fn();
vi.mock("@/services/api", async (orig) => {
  const real = await orig<typeof import("@/services/api")>();
  return { ...real, api: { ...real.api, experiments: { ...real.api.experiments, create: (b: unknown) => create(b) } } };
});
import UploadPage from "@/app/upload/page";

describe("upload workflow", () => {
  it("blocks creation without a name and does not call the API", async () => {
    render(<UploadPage />);
    await userEvent.click(screen.getByRole("button", { name: /Create experiment/ }));
    expect(await screen.findByText("Experiment name is required.")).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it("creates the experiment and unlocks the upload step", async () => {
    create.mockResolvedValue({ id: "e1", name: "Film B", composition_wt_pct: null, is_synthetic: false, datasets: [], latest: {} });
    render(<UploadPage />);
    await userEvent.type(screen.getByLabelText(/Experiment name/), "Film B");
    await userEvent.click(screen.getByRole("button", { name: /Create experiment/ }));
    await waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ name: "Film B" })));
    expect(await screen.findByText(/Created "Film B"/)).toBeInTheDocument();
  });
});
