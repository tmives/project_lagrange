import { readFile } from "node:fs/promises";

import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

const number = async (page: Page, testId: string) => Number.parseFloat(await id(page, testId).innerText());

const coilCount = (page: Page) => page.locator(".statusbar");

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

/** Settings of a search small enough for a test: six coils on a 3 x 3 x 3 lattice, one start. */
async function smallSearch(page: Page, effort: "quick" | "thorough") {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "optimise-toggle").click();
  await expect(id(page, "optimise-panel")).toBeVisible();
  // The panel opens on the guided design; the layout search is its other goal.
  await id(page, "optimise-goal-layout").click();
  // Six coils do not divide into sets of four: two go on the axis.
  await id(page, "optimise-count").selectOption("6");
  await expect(id(page, "optimise-symmetry")).toHaveValue("rot4");
  await expect(id(page, "optimise-on-axis")).toHaveValue("2");
  await expect(id(page, "optimise-problem")).toHaveCount(0);
  await id(page, "optimise-nodes").selectOption("3");
  await id(page, "optimise-fine").uncheck();
  await id(page, "optimise-effort").selectOption(effort);
  await id(page, "optimise-results").selectOption("2");
}

test("a scene is saved to a file and opened again", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await expect(coilCount(page)).toContainText("6 coils");

  const download = page.waitForEvent("download");
  await id(page, "scene-save").click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("fluxlab-six-coil-cube.json");
  const text = await readFile(await file.path(), "utf8");
  const saved = JSON.parse(text);
  expect(saved.schema_version).toBe(1);
  expect(saved.coils).toHaveLength(6);
  expect(saved.workspace.coil_keepout_m).toBe(0.005);

  // Another scene, then the file: the saved scene is back, as a scene that is not a preset.
  await id(page, "preset-select").selectOption("single");
  await expect(coilCount(page)).toContainText("1 coil,");
  await id(page, "scene-file").setInputFiles({
    name: file.suggestedFilename(),
    mimeType: "application/json",
    buffer: Buffer.from(text),
  });
  await expect(coilCount(page)).toContainText("6 coils");
  await expect(id(page, "preset-select")).toHaveValue("");
  await expect(id(page, "preset-select").locator("option:checked")).toHaveText("six-coil-cube");
  await expect(id(page, "status-ok")).toHaveText("Up to date");

  // A file that is not a scene, one from a newer schema and one the model rejects leave the scene alone.
  const open = async (name: string, document: unknown) => {
    await id(page, "scene-file").setInputFiles({
      name,
      mimeType: "application/json",
      buffer: Buffer.from(typeof document === "string" ? document : JSON.stringify(document)),
    });
  };
  await open("notes.json", "{not json");
  await expect(id(page, "status-notice")).toContainText("Could not open notes.json: The file is not JSON");
  await open("newer.json", { ...saved, schema_version: 2 });
  await expect(id(page, "status-notice")).toContainText("saved with scene schema 2");
  const broken = structuredClone(saved);
  broken.coils[0].geometry.outer_radius_m = 0.01;
  await open("broken.json", broken);
  await expect(id(page, "status-notice")).toContainText("Could not open broken.json");
  await expect(coilCount(page)).toContainText("6 coils");
});

test("what a layout search assumes is stated by the engine", async ({ page }) => {
  await id(page, "assumptions-button").click();
  await expect(id(page, "search-statement")).toContainText("does not show that no better layout exists");
  await expect(id(page, "search-assumptions").locator("tbody tr")).toHaveCount(5);
});

test("a search runs in the background with a live best-so-far, and its layouts open as scenes", async ({ page }) => {
  test.setTimeout(400_000);
  await smallSearch(page, "quick");
  await expect(id(page, "optimise-winding")).toContainText("Every coil gets the winding of X+");
  await id(page, "optimise-start").click();

  // The job runs on the server: the panel follows it, and the scene stays editable meanwhile.
  await expect(id(page, "optimise-state")).toHaveAttribute("data-state", /queued|running/);
  await expect(id(page, "optimise-toggle")).toContainText("running");
  // The banner at the top shows the search too, whether or not the panel is open.
  await expect(id(page, "job-banner")).toHaveAttribute("data-kind", "layout");
  await expect(id(page, "job-banner-title")).toContainText("Running · Layout search");
  await expect(id(page, "optimise-count")).toBeDisabled();
  await expect(id(page, "optimise-best-held")).toContainText("of 27 positions", { timeout: 120_000 });
  await expect(id(page, "optimise-best-power")).toContainText("W");
  await expect(id(page, "optimise-stage")).toContainText(/Searching|Refining|Scoring/);
  await id(page, "optimise-close").click();
  await expect(id(page, "optimise-panel")).toHaveCount(0);
  await id(page, "preset-select").selectOption("single");
  await expect(coilCount(page)).toContainText("1 coil,");
  await id(page, "optimise-toggle").click();

  // The end: the layouts found beside the cube, under the conditions they were scored with.
  await expect(id(page, "optimise-state")).toHaveAttribute("data-state", "done", { timeout: 300_000 });
  await expect(id(page, "optimise-toggle")).toContainText("done");
  await expect(id(page, "optimise-conditions")).toContainText("Scored on 3 × 3 × 3 positions");
  await expect(id(page, "optimise-conditions")).toContainText("at 5 A and 0.5 mT");
  await expect(id(page, "optimise-row-reference")).toContainText("Six-coil cube");
  await expect(id(page, "optimise-row-reference-held")).toHaveText("23/27");
  expect(await number(page, "optimise-row-reference-power")).toBeCloseTo(76.9, 0);
  const power = await number(page, "optimise-row-0-power");
  // The cube is one of the layouts the search starts from: the best layout found is at least as good.
  expect(power).toBeLessThanOrEqual(76.9);
  await expect(id(page, "optimise-verdict-0")).toContainText("the six-coil cube");

  // A layout opens as an ordinary scene, scored beside the cube: the scorecard is the one the search reported.
  await id(page, "optimise-open-0").click();
  await expect(coilCount(page)).toContainText("6 coils");
  await expect(id(page, "preset-select").locator("option:checked")).toHaveText("Optimised layout 1, 6 coils");
  await expect(id(page, "score-panel")).toBeVisible();
  await expect(id(page, "score-nodes")).toHaveValue("3");
  await expect(id(page, "score-held")).toContainText("of 27 positions", { timeout: 150_000 });
  await expect(id(page, "score-reference")).toHaveText("Six-coil cube");
  await expect(id(page, "score-busy")).toHaveCount(0, { timeout: 150_000 });
  const rescored = await number(page, "score-power-worst");
  expect(Math.abs(rescored - power) / power).toBeLessThan(0.005);
  await expect(id(page, "score-flag-inside_keepout")).toHaveCount(0);

  // It is editable like any scene, and it can be saved.
  await page.getByTestId("tree-coil-c1").click();
  await expect(id(page, "optimise-row-0")).toBeVisible();
  const download = page.waitForEvent("download");
  await id(page, "scene-save").click();
  expect((await download).suggestedFilename()).toBe("fluxlab-optimised-layout-1-6-coils.json");

  // The search is kept by the server: a reload shows it again, until it is cleared.
  await page.reload();
  await id(page, "optimise-toggle").click();
  await expect(id(page, "optimise-state")).toHaveAttribute("data-state", "done");
  await expect(id(page, "optimise-row-0")).toBeVisible();
  await id(page, "optimise-dismiss").click();
  await expect(id(page, "optimise-state")).toHaveCount(0);
  await expect(id(page, "optimise-start")).toHaveText("Start search");
});

test("a running search is cancelled, and what it had found is kept", async ({ page }) => {
  test.setTimeout(300_000);
  await smallSearch(page, "thorough");
  await id(page, "optimise-start").click();
  await expect(id(page, "optimise-best-held")).toContainText("of 27 positions", { timeout: 120_000 });
  await expect(id(page, "optimise-progress")).toBeVisible();

  await id(page, "optimise-cancel").click();
  await expect(id(page, "optimise-state")).toHaveAttribute("data-state", "cancelled", { timeout: 30_000 });
  await expect(id(page, "optimise-progress")).toHaveCount(0);
  await expect(id(page, "optimise-count")).toBeEnabled();
  await expect(id(page, "optimise-start")).toHaveText("Search again");

  await id(page, "optimise-open-best").click();
  await expect(coilCount(page)).toContainText("6 coils");
  await expect(id(page, "preset-select").locator("option:checked")).toHaveText("Best so far, 6 coils");

  // A shape that cannot be searched is refused before anything is asked of the server.
  await id(page, "optimise-symmetry").selectOption("rot3");
  await id(page, "optimise-count").selectOption("7");
  await expect(id(page, "optimise-symmetry")).toHaveValue("rot3");
  await expect(id(page, "optimise-on-axis")).toHaveValue("1");
  await expect(id(page, "optimise-symmetry").locator('option[value="rot4"]')).toBeDisabled();
  await expect(id(page, "optimise-problem")).toHaveCount(0);
  await id(page, "optimise-dismiss").click();
});
