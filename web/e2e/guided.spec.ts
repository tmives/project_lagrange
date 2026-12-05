import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

const number = async (page: Page, testId: string) => Number.parseFloat(await id(page, testId).innerText());

const coilCount = (page: Page) => page.locator(".statusbar");

const sceneName = (page: Page) => id(page, "preset-select").locator("option:checked");

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

/** The six-coil cube and a guided design small enough for a test: 3 x 3 x 3 positions, quick. */
async function smallDesign(page: Page) {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "optimise-toggle").click();
  await expect(id(page, "optimise-panel")).toHaveAttribute("data-goal", "guided");
  await id(page, "guided-nodes").selectOption("3");
  await id(page, "guided-fine").uncheck();
  await id(page, "guided-effort").selectOption("quick");
  await id(page, "guided-results").selectOption("2");
}

test("the two switches of the guided design name the four modes", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "optimise-toggle").click();
  const mode = id(page, "guided-mode");

  // What is designed for comes from the scene.
  await expect(id(page, "guided-given-workspace")).toHaveText("101.6 × 101.6 × 101.6 mm");
  await expect(id(page, "guided-given-ball")).toContainText("12.7 mm");
  await expect(id(page, "guided-given-coils")).toHaveText("6");
  await expect(id(page, "guided-objective")).toContainText("least winding volume");

  await expect(id(page, "guided-search-poses")).not.toBeChecked();
  await expect(id(page, "guided-identical")).toHaveAttribute("aria-pressed", "true");
  await expect(mode).toHaveAttribute("data-mode", "size");
  await expect(mode).toContainText("Coil sizing on the current layout");
  await expect(id(page, "guided-count")).toHaveCount(0);

  await id(page, "guided-per-coil").click();
  await expect(mode).toHaveAttribute("data-mode", "size_each");
  await expect(mode).toContainText("Per-coil sizing on the current layout");

  // Poses and sizes together are one search, named as such, with a word on its runtime.
  await id(page, "guided-search-poses").check();
  await expect(mode).toHaveAttribute("data-mode", "joint");
  await expect(mode).toContainText("Joint layout & coil sizing");
  await expect(id(page, "guided-mode-long")).toContainText("Longer runtime");
  await expect(id(page, "guided-count")).toBeVisible();

  await id(page, "guided-identical").click();
  await expect(mode).toHaveAttribute("data-mode", "layout_then_size");
  await expect(mode).toContainText("Layout search, then coil sizing");
  await expect(id(page, "guided-mode-long")).toHaveCount(0);

  // The limits: a watt budget by default; an empty current or voltage limit is free.
  await expect(id(page, "guided-budget")).toHaveValue("100");
  await expect(id(page, "guided-max-current")).toHaveValue("");
  await expect(id(page, "guided-max-voltage")).toHaveValue("");
  await expect(id(page, "guided-limits-text")).toContainText("each design reports the current and voltage");
  await id(page, "guided-max-current").fill("6");
  await expect(id(page, "guided-limits-text")).toContainText("Holds are kept within 4 A");
  await id(page, "guided-max-current").fill("");
  await expect(id(page, "guided-limits-text")).toContainText("wound for a nominal 12 V");

  // The lattice is finer than the layout search's, and the designs are checked on a finer one still.
  await expect(id(page, "guided-nodes")).toHaveValue("7");
  await expect(id(page, "guided-fine")).toBeChecked();
  await expect(id(page, "guided-fine").locator("xpath=..")).toContainText("9 × 9 × 9");
  await expect(id(page, "guided-lattice-hint")).toContainText("only just hold the positions they are searched on");

  // A layout that cannot be searched is refused before anything is asked of the server.
  await id(page, "guided-count").selectOption("8");
  await id(page, "guided-symmetry").selectOption("rot3");
  await expect(id(page, "guided-problem")).toHaveCount(0);
  await id(page, "guided-length-min").fill("90");
  await expect(id(page, "guided-problem")).toContainText("smallest length is above the largest");
  await expect(id(page, "guided-start")).toBeDisabled();

  // What the guided design assumes is stated by the engine.
  await id(page, "assumptions-button").click();
  await expect(id(page, "guided-statement")).toContainText("does not change the scene until a design is applied");
  await expect(id(page, "guided-assumptions").locator("tbody tr")).toHaveCount(7);
});

test("a guided design runs under the banner, leaves the scene alone, and is applied and taken back", async ({ page }) => {
  test.setTimeout(400_000);
  await smallDesign(page);
  await id(page, "guided-start").click();

  // The banner across the top says what runs, which phase and how far, with the way to stop it.
  const banner = id(page, "job-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toHaveAttribute("data-kind", "guided");
  await expect(banner).toHaveAttribute("data-state", /queued|running/);
  await expect(id(page, "job-banner-title")).toContainText("Running", { timeout: 60_000 });
  await expect(id(page, "job-banner-title")).toContainText("Coil sizing on the current layout", { timeout: 60_000 });
  await expect(id(page, "job-banner-phase")).toContainText(/Phase [12] of 2 · (Coil sizing|Scoring the designs found)/);
  await expect(id(page, "job-banner-progress")).toBeVisible();
  await expect(id(page, "job-banner-percent")).toContainText("%");
  await expect(id(page, "job-banner-cancel")).toBeVisible();
  await expect(id(page, "job-banner-best")).toContainText("cm³", { timeout: 120_000 });
  await expect(id(page, "optimise-toggle")).toContainText("running");
  await expect(id(page, "guided-search-poses")).toBeDisabled();

  // The corner status goes on reporting the ordinary computing of the scene.
  await expect(id(page, "status-ok")).toHaveText("Up to date");

  // The scene is not touched while the job runs: it stays the cube, and it can be edited.
  await expect(sceneName(page)).toHaveText("Six-coil cube");
  await expect(coilCount(page)).toContainText("6 coils");
  await id(page, "guided-close").click();
  await expect(id(page, "optimise-panel")).toHaveCount(0);
  await expect(banner).toBeVisible();

  // The end: the banner says so and leads to the results.
  await expect(banner).toHaveAttribute("data-state", "done", { timeout: 300_000 });
  await expect(id(page, "job-banner-phase")).toContainText("Finished");
  await expect(id(page, "job-banner-progress")).toHaveCount(0);
  await id(page, "job-banner-show").click();
  await expect(id(page, "guided-result")).toHaveAttribute("data-mode", "size");
  await expect(id(page, "guided-conditions")).toContainText("Least winding volume with the ball held on 3 × 3 × 3 positions");
  await expect(id(page, "guided-conditions")).toContainText("a budget of 100 W in the warm copper, current free, voltage free");

  // The scene as it is stands beside the designs; nothing has been applied.
  await expect(id(page, "guided-row-reference")).toContainText("Current scene");
  await expect(sceneName(page)).toHaveText("Six-coil cube");
  await expect(id(page, "guided-applied")).toHaveCount(0);
  await expect(id(page, "guided-row-0")).toHaveAttribute("data-meets", "all");
  await expect(id(page, "guided-row-0-held")).toHaveText("27/27");
  const volume = await number(page, "guided-row-0-volume");
  const cube = await number(page, "guided-row-reference-volume");
  expect(cube).toBeCloseTo(905, 0);
  expect(volume).toBeGreaterThan(100);
  expect(await number(page, "guided-row-0-power")).toBeLessThanOrEqual(100);
  // With the current left free the design says what its drivers must give.
  await expect(id(page, "guided-row-0-current")).toHaveText(/^\d[\d.]* \/ \d[\d.]*$/);
  expect(await number(page, "guided-row-0-voltage")).toBeLessThanOrEqual(12.01);
  await expect(id(page, "guided-summary")).toContainText("it needs");

  // Applying a design makes it the scene, scored beside the scene it replaces, within the limits it was wound for.
  await id(page, "guided-apply-0").click();
  await expect(sceneName(page)).toHaveText("Guided design 1, 6 coils");
  await expect(id(page, "guided-applied")).toContainText("Design 1 is applied to the scene");
  await expect(id(page, "guided-applied-0")).toHaveText("applied");
  await expect(id(page, "score-panel")).toBeVisible();
  await expect(id(page, "score-held")).toContainText("27 of 27 positions", { timeout: 150_000 });
  await expect(id(page, "score-reference")).toHaveText("Current scene");

  // And it can be taken back: the cube is the scene again.
  await id(page, "guided-restore").click();
  await expect(sceneName(page)).toHaveText("Six-coil cube");
  await expect(id(page, "guided-applied")).toHaveCount(0);
  await expect(id(page, "guided-row-0")).toBeVisible();

  // The job is kept by the server: a reload shows it again, until it is dismissed.
  await page.reload();
  await expect(id(page, "job-banner")).toHaveAttribute("data-state", "done");
  await id(page, "job-banner-show").click();
  await expect(id(page, "guided-row-0-volume")).toHaveText(String(volume));
  await id(page, "job-banner-dismiss").click();
  await expect(id(page, "job-banner")).toHaveCount(0);
  await expect(id(page, "guided-start")).toHaveText("Start design");
});

test("a joint search is cancelled from the banner, and its best design is kept", async ({ page }) => {
  test.setTimeout(300_000);
  await smallDesign(page);
  await id(page, "guided-search-poses").check();
  await id(page, "guided-per-coil").click();
  await id(page, "guided-count").selectOption("6");
  await expect(id(page, "guided-on-axis")).toHaveValue("2");
  await id(page, "guided-effort").selectOption("thorough");
  await id(page, "guided-start").click();

  await expect(id(page, "job-banner-title")).toContainText("Joint layout & coil sizing", { timeout: 60_000 });
  await expect(id(page, "job-banner-phase")).toContainText(/Phase \d of 4/);
  await expect(id(page, "job-banner-best")).toContainText("cm³", { timeout: 150_000 });

  await id(page, "job-banner-cancel").click();
  await expect(id(page, "job-banner")).toHaveAttribute("data-state", "cancelled", { timeout: 60_000 });
  await expect(id(page, "job-banner-phase")).toHaveText("Cancelled");
  await expect(id(page, "guided-state")).toHaveAttribute("data-state", "cancelled");
  await expect(id(page, "guided-start")).toHaveText("Design again");

  // The best so far can be looked at as the scene, and the cube put back.
  await id(page, "guided-apply-best").click();
  await expect(sceneName(page)).toHaveText("Best so far, 6 coils");
  await id(page, "guided-restore").click();
  await expect(sceneName(page)).toHaveText("Six-coil cube");
  await id(page, "job-banner-dismiss").click();
  await expect(id(page, "job-banner")).toHaveCount(0);
});
