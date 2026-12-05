import { readFile } from "node:fs/promises";

import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

const number = async (page: Page, testId: string) => Number.parseFloat(await id(page, testId).innerText());

/** A picture for the record, when a folder for it is given. */
async function shot(page: Page, name: string) {
  const folder = process.env.FLUXLAB_SHOTS;
  if (folder) await page.screenshot({ path: `${folder}/${name}.png` });
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("coil temperatures in a hold, on a map of the hold and in the scorecard", async ({ page }) => {
  test.setTimeout(300_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "drive-mode-select").selectOption("hold");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");

  // At the centre the top coil carries 2.533 A: 3.09 W, which it sheds 11 K above the air.
  await expect(page.locator('[data-testid^="hold-temperature-"]')).toHaveCount(6);
  await expect(id(page, "hold-hottest")).toHaveText(/^35\.\d °C: \+10\.\d K of \+40 K$/);
  await expect(id(page, "hold-over-temperature")).toHaveCount(0);

  // 15 mm down the hold is at the current limit, and 5 A is more than the placeholder winding carries without end.
  await enter(page, "hold-position-z", "-15");
  await expect(id(page, "hold-status")).toHaveAttribute("data-status", "feasible");
  await expect(id(page, "hold-hottest")).toHaveText("73.3 °C: +48.3 K of +40 K");
  await expect(id(page, "hold-over-temperature")).toContainText("above the heat limit of +40 K");
  await expect(page.locator('[data-testid^="hold-temperature-"].over')).toHaveCount(1);
  await shot(page, "fluxlab_winding_hold_temperature");

  // The heat limit and the heat model are settings of the hold; the temperatures follow them.
  await enter(page, "hold-max-rise", "50");
  await expect(id(page, "hold-hottest")).toHaveText("73.3 °C: +48.3 K of +50 K");
  await expect(id(page, "hold-over-temperature")).toHaveCount(0);
  await id(page, "hold-heat-more").click();
  await enter(page, "hold-ambient", "20");
  // Cooler air is cooler copper, which resists less: the rise is a little smaller too.
  await expect(id(page, "hold-hottest")).toHaveText("67.3 °C: +47.3 K of +50 K");
  await enter(page, "hold-ambient", "25");
  await enter(page, "hold-max-rise", "40");
  await expect(id(page, "hold-over-temperature")).toBeVisible();

  // The reserve is taken within the peak current: more of it leaves more force to spare.
  await enter(page, "hold-position-z", "0");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");
  await expect.poll(() => number(page, "hold-reserve")).toBeGreaterThan(1.5);
  const reserve = await number(page, "hold-reserve");
  await enter(page, "hold-peak-limit", "7.5");
  await expect.poll(() => number(page, "hold-reserve"), { timeout: 30_000 }).toBeGreaterThan(reserve * 1.2);
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");
  await enter(page, "hold-peak-limit", "5");

  // A coil says what it settles at, and what it carries without end.
  await page.locator('[data-testid^="tree-coil-"]').first().click();
  await expect(id(page, "coil-temperature")).toContainText("°C");
  await expect(id(page, "coil-temperature")).toContainText("4.61 A");

  // The map of the hold has the rise of the hottest coil as one more reading of the same solves.
  await id(page, "slice-quantity").selectOption("temperature");
  await id(page, "slice-map-nodes").selectOption("5");
  await expect(id(page, "legend-map-meta")).toContainText("5 × 5 positions", { timeout: 120_000 });
  await expect(id(page, "legend-map")).toContainText("Coil temperature rise [K]");
  await expect(id(page, "legend-map-temperature")).toHaveText(/The heat limit is \+40 K: \d+ of \d+ held positions are above it\./);
  expect(await number(page, "legend-map-max")).toBeGreaterThan(await number(page, "legend-map-min"));
  await shot(page, "fluxlab_winding_map_temperature");
  await id(page, "slice-quantity").selectOption("B");

  // The scorecard counts the positions held only for a while.
  await id(page, "score-toggle").click();
  await expect(id(page, "score-held")).toHaveText("108 of 125 positions", { timeout: 150_000 });
  await expect(id(page, "score-busy")).toHaveCount(0, { timeout: 150_000 });
  expect(await number(page, "score-temperature-worst")).toBeCloseTo(48.3, 1);
  await expect(id(page, "score-flag-over_temperature")).toContainText("Held, but not for long, at 12 of 108 positions held");
  await expect(id(page, "score-flag-over_temperature")).toContainText("+48.3 K at the worst");

  await id(page, "assumptions-button").click();
  await expect(id(page, "winding-statement")).toContainText("has not been measured");
  await expect(id(page, "winding-assumptions").locator("tbody tr")).toHaveCount(5);
});

test("the winding spec of a scene: the table, the drivers, turns and wire for the drivers, and the files", async ({ page }) => {
  test.setTimeout(240_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await expect(id(page, "winding-panel")).toHaveCount(0);
  await id(page, "winding-toggle").click();
  await expect(id(page, "winding-table")).toBeVisible();

  // The six coils are wound alike: one column. The placeholder winding is no wire of the table, and 5 A is too much for it.
  const group = page.locator('[data-testid^="winding-group-"]');
  await expect(group).toHaveText(["All 6 coils"]);
  const first = (await group.getAttribute("data-testid"))!.replace("winding-group-", "");
  const cell = (key: string) => id(page, `winding-${key}-${first}`);
  await expect(cell("turns")).toHaveText("200");
  await expect(cell("wire")).toHaveText("1.51 mm (near AWG 15)");
  await expect(cell("fill")).toHaveText("0.600");
  await expect(cell("resistance")).toHaveText(/^0\.48[12] Ω \(0\.567 Ω warm\)$/);
  await expect(cell("continuous")).toContainText("4.61 A = 922.8 A·t");
  await expect(cell("hold-rise")).toHaveText("+48.3 K");
  await expect(cell("hold-rise")).toHaveClass(/over/);
  await expect(id(page, "winding-over-heat")).toContainText("The coils do not carry 5 A without end");
  await expect(id(page, "winding-loose")).toBeVisible();
  await expect(id(page, "winding-driver")).toContainText("6 bipolar channels, 5 A each; 12 V supply (suggested)");

  // Turns and wire for the drivers: the most turns of one gauge that carry 5 A within the heat limit.
  await id(page, "winding-rewind").click();
  await expect(cell("turns")).toHaveText("173");
  await expect(cell("wire")).toHaveText("AWG 14 (1.63 mm)");
  await expect(cell("hold-rise")).toHaveText("+34.5 K");
  await expect(cell("hold-rise")).not.toHaveClass(/over/);
  await expect(id(page, "winding-over-heat")).toHaveCount(0);
  await expect(id(page, "winding-loose")).toHaveCount(0);
  await expect(id(page, "winding-rewind-error")).toHaveCount(0);
  await expect(id(page, "winding-copper")).toHaveText("4.86 kg");
  // The scene is the rewound one: the coil has the new turns, at the same ampere-turns.
  await page.locator('[data-testid^="tree-coil-"]').first().click();
  await expect(id(page, "coil-resistance")).toHaveText("0.3602 Ω");

  // What the drivers must give follows the peak current and the supply.
  await enter(page, "winding-peak-limit", "7.5");
  await expect(id(page, "winding-driver")).toContainText("5 A continuous, 7.5 A peak each");
  await expect(cell("peak")).toContainText("1298 A·t");
  const suggested = Number.parseFloat(await cell("rate").innerText());
  await enter(page, "winding-supply", "24");
  await expect(id(page, "winding-driver")).toContainText("24 V supply for a resistive voltage of");
  await expect.poll(async () => Number.parseFloat(await cell("rate").innerText())).toBeGreaterThan(suggested * 2);
  await shot(page, "fluxlab_winding_spec");

  // The table as a file to wind from, and the design as one file.
  const csvDownload = page.waitForEvent("download");
  await id(page, "winding-export-csv").click();
  const csv = await csvDownload;
  expect(csv.suggestedFilename()).toMatch(/-windings\.csv$/);
  const lines = (await readFile(await csv.path(), "utf8")).trim().split("\n");
  expect(lines).toHaveLength(7);
  expect(lines[0]).toMatch(/^coil,x_mm,y_mm,z_mm,axis_x,axis_y,axis_z,inner_diameter_mm,outer_diameter_mm,length_mm,turns,awg,/);
  expect(lines[1]!.split(",").slice(7, 12)).toEqual(["60", "100", "30", "173", "14"]);

  const jsonDownload = page.waitForEvent("download");
  await id(page, "winding-export-json").click();
  const json = await jsonDownload;
  expect(json.suggestedFilename()).toMatch(/-design\.json$/);
  const design = JSON.parse(await readFile(await json.path(), "utf8"));
  expect(design.fluxlab_design).toBe(1);
  expect(design.scene.coils).toHaveLength(6);
  expect(design.winding.coils.map((coil: { turns: number }) => coil.turns)).toEqual([173, 173, 173, 173, 173, 173]);
  expect(design.winding.driver).toMatchObject({ channels: 6, bipolar: true, peak_current_A: 7.5, supply_voltage_V: 24 });
  expect(design.scorecard).toBeNull();

  await id(page, "winding-close").click();
  await expect(id(page, "winding-panel")).toHaveCount(0);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("a search over the shape of the winding with the layout, and the spec of what it found", async ({ page }) => {
  test.setTimeout(500_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "optimise-toggle").click();
  await id(page, "optimise-goal-layout").click();
  await id(page, "optimise-count").selectOption("6");
  await id(page, "optimise-nodes").selectOption("3");
  await id(page, "optimise-fine").uncheck();
  await id(page, "optimise-effort").selectOption("quick");
  await id(page, "optimise-results").selectOption("2");

  // Wound as in the scene, the search leaves the windings alone; wound for the drivers, it can search their shape too.
  await expect(id(page, "optimise-winding")).toContainText("it does not change a winding");
  await id(page, "optimise-winding-mode").selectOption("identical");
  await expect(id(page, "optimise-identical")).toHaveCount(0);
  await expect(id(page, "optimise-winding")).toContainText("keep it within +40 K at 5 A");
  await expect(id(page, "optimise-winding-inner-vary")).toBeChecked();
  await expect(id(page, "optimise-winding-fill")).toHaveValue("0.6");
  await enter(page, "optimise-winding-build-max", "40");
  await id(page, "optimise-winding-length-vary").uncheck();
  await expect(id(page, "optimise-winding-length-kept")).toContainText("30");
  // A range the wrong way round is refused before anything is asked of the server.
  await enter(page, "optimise-winding-inner-min", "120");
  await expect(id(page, "optimise-problem")).toBeVisible();
  await expect(id(page, "optimise-start")).toBeDisabled();
  await enter(page, "optimise-winding-inner-min", "30");
  await expect(id(page, "optimise-problem")).toHaveCount(0);
  await enter(page, "optimise-peak-limit", "7.5");
  await shot(page, "fluxlab_winding_optimise_options");

  await id(page, "optimise-start").click();
  await expect(id(page, "optimise-state")).toHaveAttribute("data-state", "done", { timeout: 400_000 });
  await expect(id(page, "optimise-conditions")).toContainText("within 7.5 A");
  await expect(id(page, "optimise-conditions")).toContainText("Every coil was wound for the drivers");

  // The cube is scored in the same winding rule: 173 turns of AWG 14 in the placeholder section, within the heat limit.
  await expect(id(page, "optimise-row-reference-winding")).toHaveText("173 × AWG 14");
  await expect(id(page, "optimise-row-reference-temperature")).toHaveText(/^\+3\d\.\d$/);
  await expect(id(page, "optimise-row-0-winding")).toHaveText(/^\d+ × AWG \d+$/);
  await expect(id(page, "optimise-row-0-size")).toHaveText(/^[\d.]+ \/ [\d.]+ \/ 30$/);
  await expect(id(page, "optimise-row-0-temperature")).toHaveText(/^\+\d+\.\d$/);
  expect(await number(page, "optimise-row-0-temperature")).toBeLessThanOrEqual(40);
  expect(await number(page, "optimise-row-0-copper")).toBeGreaterThan(0);
  await expect(id(page, "optimise-row-0-voltage")).toHaveText(/^[\d.]+ \((12|24|36|48)\)$/);
  await shot(page, "fluxlab_winding_optimise_results");

  // Its spec: the layout opens as the scene, with the table of what to wind.
  await id(page, "optimise-spec-0").click();
  await expect(id(page, "winding-table")).toBeVisible();
  const group = page.locator('[data-testid^="winding-group-"]');
  await expect(group).toHaveText(["All 6 coils"]);
  const first = (await group.getAttribute("data-testid"))!.replace("winding-group-", "");
  const found = await id(page, "optimise-row-0-winding").innerText();
  await expect(id(page, `winding-turns-${first}`)).toHaveText(found.split(" × ")[0]!);
  await expect(id(page, "winding-over-heat")).toHaveCount(0);
  await expect(id(page, "winding-loose")).toHaveCount(0);
  await expect(id(page, "winding-driver")).toContainText("6 bipolar channels, 5 A continuous, 7.5 A peak each");
  await shot(page, "fluxlab_winding_optimise_spec");

  await id(page, "optimise-dismiss").click();
});
