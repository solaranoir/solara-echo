import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import App from "../App";
import { viewForHash } from "../appView";
import { SolaraEchoView } from "./SolaraEchoView";
import {
  DISCOVERY_FIXTURE,
  FSPL_5KM_RESPONSE_FIXTURE,
  LOG_DISTANCE_RESPONSE_FIXTURE,
} from "./testFixtures";

function createMockFetch(
  predictResponder: (body: Record<string, unknown>) => Response = () =>
    new Response(JSON.stringify(FSPL_5KM_RESPONSE_FIXTURE), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  discoveryResponse: Response = new Response(JSON.stringify(DISCOVERY_FIXTURE), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  }),
) {
  return vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/v1/solaraecho/models")) {
      return discoveryResponse.clone();
    }
    if (url.includes("/api/v1/solaraecho/predict")) {
      const parsed = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      return predictResponder(parsed);
    }
    return new Response("Not Found", { status: 404 });
  });
}

describe("SolaraEchoView — form validation, rendering, and end-to-end workflow (SE-MVP-S16)", () => {
  it("routes #/solaraecho via Radio Atlas hash view convention", () => {
    expect(viewForHash("#/solaraecho")).toBe("solaraecho");
    window.location.hash = "#/solaraecho";
    render(<App />);
    expect(screen.getByRole("heading", { name: "SOLARAECHO" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "SolaraEcho" }).getAttribute("aria-current")).toBe(
      "page",
    );
  });

  it("completes end-to-end FSPL prediction workflow matching analytical API fixture", async () => {
    const user = userEvent.setup();
    const capturedRequests: Record<string, unknown>[] = [];
    const fetchMock = createMockFetch((body) => {
      capturedRequests.push(body);
      return new Response(JSON.stringify(FSPL_5KM_RESPONSE_FIXTURE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<SolaraEchoView apiBaseUrl="http://api.local" fetchImpl={fetchMock} />);

    // Wait for GET /api/v1/solaraecho/models to populate model cards.
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Free space/i })).toBeTruthy();
      expect(screen.getByRole("button", { name: /Log-distance/i })).toBeTruthy();
    });

    // Official SVG assets are wired into station markers and model cards.
    const images = Array.from(document.querySelectorAll("img"));
    const srcs = images.map((img) => img.getAttribute("src"));
    expect(srcs).toContain("/assets/solaraecho/tx-marker.svg");
    expect(srcs).toContain("/assets/solaraecho/rx-marker.svg");
    expect(srcs).toContain("/assets/solaraecho/model-fspl.svg");
    expect(srcs).toContain("/assets/solaraecho/model-log-distance.svg");

    // Submit the default 5 W, 146.52 MHz, ~5 km FSPL scenario.
    await user.click(screen.getByRole("button", { name: /Run prediction/i }));

    await waitFor(() => {
      expect(screen.getByTestId("readout-path-loss").textContent).toBe("89.75");
    });

    // Request payload matches backend PredictionRequest contract.
    expect(capturedRequests).toHaveLength(1);
    expect(capturedRequests[0]?.model_id).toBe("fspl");
    expect(capturedRequests[0]?.frequency_mhz).toBe(146.52);

    // Primary readouts, units, model version, and explicit geometric disclaimer are visible.
    expect(screen.getByTestId("readout-received-power").textContent).toBe("-52.76");
    expect(screen.getByTestId("readout-distance-km").textContent).toBe("5.00");
    expect(screen.getByTestId("readout-model").textContent).toContain("Free-Space Path Loss");
    expect(screen.getByTestId("geometric-path-line")).toBeTruthy();
    expect(screen.getByTestId("tx-map-marker")).toBeTruthy();
    expect(screen.getByTestId("rx-map-marker")).toBeTruthy();
    expect(screen.getByText(/Geometric coordinate path/i)).toBeTruthy();
    expect(screen.getByText(/not a traced RF trajectory/i)).toBeTruthy();

    // Inspect Link budget, Analysis (Distance Explorer), and Model details tabs.
    await user.click(screen.getByRole("tab", { name: "Link budget" }));
    expect(screen.getByText(/Theoretical received power/i)).toBeTruthy();

    await user.click(screen.getByRole("tab", { name: "Analysis" }));
    expect(screen.getByText(/Hypothetical analytical curve/i)).toBeTruthy();
    const explorerSlider = screen.getByLabelText(/Hypothetical distance slider/i);
    fireEvent.change(explorerSlider, { target: { value: "8000" } });
    const tabpanel = screen.getByRole("tabpanel");
    expect(within(tabpanel).getByText(/8\.00 km/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Actual path" }));
    expect(within(tabpanel).getByText(/5\.00 km/)).toBeTruthy();

    await user.click(screen.getByRole("tab", { name: "Model details" }));
    expect(screen.getByText(/Unobstructed free-space far-field propagation/i)).toBeTruthy();
    expect(screen.getByText("angle_of_arrival_deg")).toBeTruthy();
    expect(screen.getByText("terrain_clearance_m")).toBeTruthy();
    expect(screen.getByText("hf_skywave_reachability")).toBeTruthy();

    // Capture Baseline A and verify snapshot persists after editing inputs.
    await user.click(screen.getByRole("button", { name: "Capture baseline A" }));
    await user.click(screen.getByRole("button", { name: "70cm" }));
    expect(screen.getByText(/Inputs changed · recalculate/i)).toBeTruthy();
    expect(screen.getByTestId("readout-path-loss").textContent).toBe("—");
  });

  it("supports selecting log_distance with explicit parameters and A/B comparison", async () => {
    const user = userEvent.setup();
    const capturedRequests: Record<string, unknown>[] = [];
    const fetchMock = createMockFetch((body) => {
      capturedRequests.push(body);
      const response =
        body.model_id === "log_distance"
          ? LOG_DISTANCE_RESPONSE_FIXTURE
          : FSPL_5KM_RESPONSE_FIXTURE;
      return new Response(JSON.stringify(response), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<SolaraEchoView apiBaseUrl="http://api.local" fetchImpl={fetchMock} />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Log-distance/i })).toBeTruthy();
    });

    // Run FSPL and capture baseline A.
    await user.click(screen.getByRole("button", { name: /Run prediction/i }));
    await waitFor(() => {
      expect(screen.getByTestId("readout-path-loss").textContent).toBe("89.75");
    });
    await user.click(screen.getByRole("button", { name: "Capture baseline A" }));

    // Switch to Log-distance, inspect exposed model parameters, and run prediction.
    await user.click(screen.getByRole("button", { name: /Log-distance/i }));
    expect(screen.getByLabelText(/Reference distance/i)).toBeTruthy();
    expect(screen.getByLabelText(/Reference loss/i)).toBeTruthy();
    expect(screen.getByLabelText(/Path-loss exponent/i)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: /Run prediction/i }));
    await waitFor(() => {
      expect(screen.getByTestId("readout-path-loss").textContent).toBe("85.77");
    });

    const logReq = capturedRequests[1];
    expect(logReq?.model_id).toBe("log_distance");
    expect(logReq?.model_parameters).toEqual({
      reference_distance_m: 100,
      reference_loss_db: 55.77,
      path_loss_exponent: 3,
      shadowing_std_db: 0,
    });

    // Capture Trial B and verify delta (85.77 - 89.7451 = -3.98 dB) and Clear.
    await user.click(screen.getByRole("button", { name: "Capture trial B" }));
    expect(screen.getByText("-3.98")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByText(/A: Not captured · B: Not captured/i)).toBeTruthy();
  });

  it("blocks invalid inputs and surfaces API errors without presenting invalid results", async () => {
    const user = userEvent.setup();
    const fetchMock = createMockFetch(
      () =>
        new Response(
          JSON.stringify({
            error: {
              code: "model_not_applicable",
              message: "distance 50.0 m is below reference_distance_m (100.0 m)",
            },
          }),
          { status: 422, headers: { "Content-Type": "application/json" } },
        ),
    );

    render(<SolaraEchoView apiBaseUrl="http://api.local" fetchImpl={fetchMock} />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Free space/i })).toBeTruthy();
    });

    // Client-side validation: invalid frequency 0 never calls POST /predict.
    const freqInput = screen.getByLabelText(/OPERATING FREQUENCY/i);
    await user.clear(freqInput);
    await user.type(freqInput, "0");
    await user.click(screen.getByRole("button", { name: /Run prediction/i }));

    expect(screen.getByRole("alert").textContent).toContain("greater than 0 MHz");
    expect(screen.getByTestId("readout-path-loss").textContent).toBe("—");
    expect(fetchMock).toHaveBeenCalledTimes(1); // Only initial GET /models

    // Fix frequency, submit, and receive 422 API error -> shown in alert, readout remains "—".
    await user.clear(freqInput);
    await user.type(freqInput, "146.52");
    await user.click(screen.getByRole("button", { name: /Run prediction/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("model_not_applicable");
    });
    expect(screen.getByTestId("readout-path-loss").textContent).toBe("—");
    expect(screen.getByTestId("readout-received-power").textContent).toBe("—");
  });

  it("handles rotary keyboard nudges, station swap, scenario load, theme & observatory mode", async () => {
    const user = userEvent.setup();
    const fetchMock = createMockFetch();

    render(<SolaraEchoView apiBaseUrl="http://api.local" fetchImpl={fetchMock} />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Free space/i })).toBeTruthy();
    });

    // Keyboard rotary dial control on TX antenna gain.
    const txDial = screen.getByRole("slider", { name: /Transmitter antenna gain/i });
    fireEvent.keyDown(txDial, { key: "ArrowUp" });
    expect(txDial.getAttribute("aria-valuenow")).toBe("0.5");
    fireEvent.keyDown(txDial, { key: "ArrowDown" });
    expect(txDial.getAttribute("aria-valuenow")).toBe("0");

    // Step frequency up and down via buttons.
    await user.click(screen.getByRole("button", { name: "Increase frequency" }));
    expect((screen.getByLabelText(/OPERATING FREQUENCY/i) as HTMLInputElement).value).toBe(
      "146.545",
    );
    await user.click(screen.getByRole("button", { name: "Decrease frequency" }));
    expect((screen.getByLabelText(/OPERATING FREQUENCY/i) as HTMLInputElement).value).toBe(
      "146.52",
    );

    // Load bundled demonstration scenario EXP-005 (log_distance) & reset.
    await user.selectOptions(screen.getByLabelText(/Load demonstration scenario/i), "EXP-005");
    expect(screen.getByLabelText(/Reference distance/i)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: /Swap stations/i }));
    await user.click(screen.getByRole("button", { name: /Reset demo/i }));
    expect(screen.queryByLabelText(/Reference distance/i)).toBeNull();

    // Toggle theme and observatory focus mode (Escape exits observatory mode).
    await user.click(screen.getByRole("button", { name: "Light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");

    await user.click(screen.getByRole("button", { name: /Observatory mode/i }));
    expect(screen.getByRole("button", { name: /Exit observatory/i })).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("button", { name: /Observatory mode/i })).toBeTruthy();
  });

  it("exercises precision inputs, map placement, rotary drag, live mode, discovery fallback, and JSON exports", async () => {
    const user = userEvent.setup();
    const originalCreateObjectUrl = URL.createObjectURL;
    const originalRevokeObjectUrl = URL.revokeObjectURL;
    const createObjectUrlSpy = vi.fn(() => "blob:solaraecho");
    const revokeObjectUrlSpy = vi.fn();
    URL.createObjectURL = createObjectUrlSpy;
    URL.revokeObjectURL = revokeObjectUrlSpy;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);

    const fetchMock = createMockFetch(
      (body) =>
        new Response(
          JSON.stringify(
            body.model_id === "log_distance"
              ? LOG_DISTANCE_RESPONSE_FIXTURE
              : FSPL_5KM_RESPONSE_FIXTURE,
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      new Response(JSON.stringify({ error: { code: "unavailable", message: "Registry offline" } }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<SolaraEchoView apiBaseUrl="http://api.local" fetchImpl={fetchMock} />);

    // Model discovery fallback banner appears cleanly.
    await waitFor(() => {
      expect(screen.getByText(/Model discovery unavailable/i)).toBeTruthy();
    });

    // Tuning step select + logarithmic power slider + exact watts input.
    await user.selectOptions(screen.getByLabelText(/TUNING STEP/i), "1");
    fireEvent.change(screen.getByLabelText(/Transmit power logarithmic slider/i), {
      target: { value: "1" },
    });
    fireEvent.change(screen.getByLabelText(/Transmit power \(W\)/i), { target: { value: "5" } });

    // Precision TX and RX inputs.
    fireEvent.change(screen.getByLabelText(/TX Latitude/i), { target: { value: "36.10" } });
    fireEvent.change(screen.getByLabelText(/TX Longitude/i), { target: { value: "-115.20" } });
    fireEvent.change(screen.getByLabelText(/TX Gain/i), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText(/TX Feedline loss/i), { target: { value: "0.5" } });
    fireEvent.change(screen.getByLabelText(/RX Latitude/i), { target: { value: "36.15" } });
    fireEvent.change(screen.getByLabelText(/RX Longitude/i), { target: { value: "-115.20" } });
    fireEvent.change(screen.getByLabelText(/RX Gain/i), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText(/RX Feedline loss/i), { target: { value: "0.5" } });

    // Rotary dial pointer drag + keyboard PageUp / PageDown / Home / End on freq & RX gain dials.
    const freqDial = screen.getByRole("slider", { name: /Frequency tuning dial/i });
    fireEvent.pointerDown(freqDial, { clientX: 50, clientY: 50, pointerId: 1 });
    fireEvent.pointerMove(freqDial, { clientX: 65, clientY: 40, pointerId: 1 });
    fireEvent.pointerUp(freqDial, { pointerId: 1 });
    fireEvent.keyDown(freqDial, { key: "PageUp" });
    fireEvent.keyDown(freqDial, { key: "PageDown" });

    const rxDial = screen.getByRole("slider", { name: /Receiver antenna gain/i });
    fireEvent.keyDown(rxDial, { key: "Home" });
    expect(rxDial.getAttribute("aria-valuenow")).toBe("-20");
    fireEvent.keyDown(rxDial, { key: "End" });
    expect(rxDial.getAttribute("aria-valuenow")).toBe("30");

    // Map placement buttons (TX & RX), SVG click placement, and Fit path.
    const placeTxButtons = screen.getAllByRole("button", { name: "Place TX" });
    const placeRxButtons = screen.getAllByRole("button", { name: "Place RX" });
    await user.click(placeTxButtons[0]!);
    await user.click(placeTxButtons[1]!);

    const mapSvg = screen.getByRole("img", { name: /Geometric coordinate grid/i });
    vi.spyOn(mapSvg, "getBoundingClientRect").mockReturnValue({
      left: 0,
      top: 0,
      width: 800,
      height: 390,
      right: 800,
      bottom: 390,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    fireEvent.click(mapSvg, { clientX: 250, clientY: 180 });
    await user.click(placeRxButtons[0]!);
    await user.click(placeRxButtons[1]!);
    fireEvent.click(mapSvg, { clientX: 550, clientY: 120 });
    await user.click(screen.getByRole("button", { name: "Fit path" }));

    // Edit log_distance parameters (including shadowing & random seed) and toggle live mode.
    await user.click(screen.getByRole("button", { name: /Log-distance/i }));
    fireEvent.change(screen.getByLabelText(/Reference distance/i), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText(/Reference loss/i), { target: { value: "55.77" } });
    fireEvent.change(screen.getByLabelText(/Path-loss exponent/i), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText(/Shadowing/i), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/Random seed/i), { target: { value: "42" } });

    await user.click(screen.getByLabelText(/Live debounced prediction mode/i));
    await waitFor(() => {
      expect(screen.getByTestId("readout-path-loss").textContent).toBe("85.77");
    });

    // Capture A & B and export both prediction JSON and comparison JSON.
    await user.click(screen.getByRole("button", { name: "Capture baseline A" }));
    await user.click(screen.getByRole("button", { name: "Capture trial B" }));
    await user.click(screen.getByRole("button", { name: "Export prediction JSON" }));
    await user.click(screen.getByRole("button", { name: "Export comparison JSON" }));

    expect(createObjectUrlSpy).toHaveBeenCalledTimes(2);
    expect(revokeObjectUrlSpy).toHaveBeenCalledTimes(2);
    expect(clickSpy).toHaveBeenCalledTimes(2);

    URL.createObjectURL = originalCreateObjectUrl;
    URL.revokeObjectURL = originalRevokeObjectUrl;
    clickSpy.mockRestore();
  });
});
