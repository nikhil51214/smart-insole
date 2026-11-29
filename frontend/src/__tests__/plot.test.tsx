import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Replace the Plotly bundle with a stub that exposes what it was given.
vi.mock("next/dynamic", () => ({
  default: () => (props: { data: { type: string }[]; layout: { height: number; xaxis: { title: { text: string } } } }) => (
    <div data-testid="plotly-stub" data-types={props.data.map((d) => d.type).join(",")} data-height={props.layout.height}>{props.layout.xaxis?.title?.text}</div>
  ),
}));
vi.mock("next-themes", () => ({ useTheme: () => ({ resolvedTheme: "light" }) }));
import { Plot } from "@/components/charts/plot";

describe("Plot", () => {
  it("renders the chart with the requested height and axis titles", () => {
    render(<Plot height={250} data={[{ type: "bar", x: ["0 wt%"], y: [0.2] }]} layout={{ xaxis: { title: { text: "Composition" } } }} />);
    const stub = screen.getByTestId("plotly-stub");
    expect(stub).toHaveAttribute("data-height", "250");
    expect(stub).toHaveTextContent("Composition");
  });

  it("falls back from WebGL traces to SVG traces when WebGL is unavailable", () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    render(<Plot data={[{ type: "scattergl", x: [0, 1], y: [1, 2] }, { type: "bar", x: [1], y: [1] }]} />);
    expect(screen.getByTestId("plotly-stub")).toHaveAttribute("data-types", "scatter,bar");
  });
});
