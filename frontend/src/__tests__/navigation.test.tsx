import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ usePathname: () => "/drift/something" }));
import { NAV, Sidebar } from "@/components/layout/sidebar";

describe("sidebar navigation", () => {
  it("lists all thirteen dashboard sections", () => {
    render(<Sidebar />);
    expect(NAV).toHaveLength(13);
    for (const { label, href } of NAV) expect(screen.getByRole("link", { name: new RegExp(label) })).toHaveAttribute("href", href);
  });

  it("marks the current section and flags the future gait module", () => {
    render(<Sidebar />);
    expect(screen.getByRole("link", { name: /Drift compensation/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /Overview/ })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("link", { name: /Gait monitoring/ })).toHaveTextContent(/future/i);
  });
});
