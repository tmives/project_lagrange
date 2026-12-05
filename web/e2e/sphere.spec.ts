import { readFile } from "node:fs/promises";

import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

const number = async (page: Page, testId: string) => Number.parseFloat(await id(page, testId).innerText());

/** A scorecard is seconds of solving: wait for the one of the present layout. */
async function scored(page: Page, held: string | RegExp) {
  await expect(id(page, "score-held")).toHaveText(held, { timeout: 150_000 });
  await expect(id(page, "score-busy")).toHaveCount(0, { timeout: 150_000 });
}

/** Pixels at the middle of the 3D view, clear of the legend and the hint. */
async function viewportCentre(page: Page): Promise<Buffer> {
  const box = (await page.locator(".viewport canvas").boundingBox())!;
  const size = 240;
  return page.screenshot({
    clip: { x: box.x + (box.width - size) / 2, y: box.y + (box.height - size) / 2, width: size, height: size },
  });
}

/** The six-coil cube around a spherical workspace: the sphere inside the default 4-inch box. */
async function cubeAroundSphere(page: Page) {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "tree-workspace").click();
  await id(page, "workspace-shape-sphere").click();
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 101.6 mm");
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("the workspace is a box by default and can be made a sphere", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "tree-workspace").click();

  // The default: the 4-inch box.
  await expect(id(page, "workspace-shape-box")).toHaveAttribute("aria-pressed", "true");
  await expect(id(page, "workspace-shape-sphere")).toHaveAttribute("aria-pressed", "false");
  await expect(id(page, "workspace-size")).toHaveText("101.6 × 101.6 × 101.6 mm");
  await expect(id(page, "workspace-keepout")).toHaveText("111.6 × 111.6 × 111.6 mm");
  await expect(id(page, "workspace-radius")).toHaveCount(0);
  await expect(id(page, "workspace-sphere-hint")).toHaveCount(0);
  const boxed = await viewportCentre(page);

  // As a sphere it is the largest one inside the box, with the same margins around it.
  await id(page, "workspace-shape-sphere").click();
  await expect(id(page, "workspace-shape-sphere")).toHaveAttribute("aria-pressed", "true");
  await expect(id(page, "workspace-lower-x")).toHaveCount(0);
  for (const axis of ["x", "y", "z"]) await expect(id(page, `workspace-center-${axis}`)).toHaveValue("0");
  await expect(id(page, "workspace-radius")).toHaveValue("50.8");
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 101.6 mm");
  await expect(id(page, "tree-workspace")).toContainText("sphere ⌀ 101.6 mm");
  await expect(id(page, "workspace-ball-region")).toHaveText("none: the scene has no ball");
  await expect(id(page, "workspace-keepout")).toHaveText("sphere ⌀ 111.6 mm");
  await expect(id(page, "workspace-sphere-hint")).toContainText("box lattice drawn in to fill the ball");
  await expect.poll(async () => Buffer.compare(boxed, await viewportCentre(page))).not.toBe(0);

  // With the default ball: the sphere less the ball's radius and 3 mm all round.
  await id(page, "add-target").click();
  await id(page, "tree-workspace").click();
  await expect(id(page, "workspace-ball-region")).toHaveText("sphere ⌀ 82.9 mm");
  await enter(page, "workspace-radius", "40");
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 80 mm");
  await expect(id(page, "workspace-ball-region")).toHaveText("sphere ⌀ 61.3 mm");
  await expect(id(page, "workspace-keepout")).toHaveText("sphere ⌀ 90 mm");
  await enter(page, "workspace-radius", "0");
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 80 mm");
  await enter(page, "workspace-radius", "50.8");
  await enter(page, "workspace-ball-clearance", "60");
  await expect(id(page, "workspace-ball-region")).toContainText("none:");
  await enter(page, "workspace-ball-clearance", "3");

  // The cube's coils stand around the box that bounds the sphere, so they are clear of its keep-out by
  // 7.55 mm: the sphere bulges toward a coil's bore, and the rim of the bore is what comes nearest.
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);
  await enter(page, "workspace-coil-keepout", "12");
  await expect(id(page, "workspace-keepout")).toHaveText("sphere ⌀ 125.6 mm");
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);
  await enter(page, "workspace-coil-keepout", "13");
  await expect(id(page, "workspace-keepout-violation")).toHaveText("Inside the keep-out: X+, X-, Y+, Y-, Z+, Z-.");
  await enter(page, "workspace-coil-keepout", "5");
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);

  // It can sit off the origin, and reads in inches like every length.
  await enter(page, "workspace-center-z", "10");
  await expect(id(page, "workspace-center-z")).toHaveValue("10");
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 101.6 mm");
  await enter(page, "workspace-center-z", "0");
  await id(page, "unit-length-in").click();
  await expect(id(page, "workspace-radius")).toHaveValue("2");
  await expect(id(page, "workspace-size")).toHaveText("sphere ⌀ 4 in");
  await expect(id(page, "tree-workspace")).toContainText("sphere ⌀ 4 in");
  await id(page, "unit-length-mm").click();

  // A saved scene names the shape, and opens as it was saved.
  const download = page.waitForEvent("download");
  await id(page, "scene-save").click();
  const file = await download;
  const text = await readFile(await file.path(), "utf8");
  expect(JSON.parse(text).workspace).toEqual({
    shape: "sphere",
    center_m: [0, 0, 0],
    radius_m: 0.0508,
    grid_spacing_m: 0.0127,
    ball_clearance_m: 0.003,
    coil_keepout_m: 0.005,
  });
  await id(page, "preset-select").selectOption("single");
  await expect(id(page, "tree-workspace")).toContainText("101.6 mm cube");
  await id(page, "scene-file").setInputFiles({ name: "sphere.json", mimeType: "application/json", buffer: Buffer.from(text) });
  await expect(id(page, "tree-workspace")).toContainText("sphere ⌀ 101.6 mm");

  // A scene saved before workspaces had a shape is a box.
  const legacy = JSON.parse(text);
  legacy.workspace = { bounds_m: [[-0.04, -0.04, -0.04], [0.04, 0.04, 0.04]], grid_spacing_m: 0.01 };
  await id(page, "scene-file").setInputFiles({
    name: "legacy.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(legacy)),
  });
  await expect(id(page, "tree-workspace")).toContainText("80 mm cube");

  // Back to a box: the cube around the sphere, so a cube comes back as it was.
  await id(page, "scene-file").setInputFiles({ name: "sphere.json", mimeType: "application/json", buffer: Buffer.from(text) });
  await id(page, "tree-workspace").click();
  await id(page, "workspace-shape-box").click();
  await expect(id(page, "workspace-size")).toHaveText("101.6 × 101.6 × 101.6 mm");
  await expect(id(page, "workspace-lower-x")).toHaveValue("-50.8");
  await expect(id(page, "workspace-upper-z")).toHaveValue("50.8");
  await expect(id(page, "tree-workspace")).toContainText("101.6 mm cube");
  await expect(id(page, "workspace-keepout")).toHaveText("111.6 × 111.6 × 111.6 mm");

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("the score and the map of the hold sample the sphere", async ({ page }) => {
  test.setTimeout(400_000);
  await cubeAroundSphere(page);
  await id(page, "slice-visible").uncheck();

  // 5 x 5 x 5 positions drawn in to fill the ball-centre sphere: the cube holds more of them than of a box's,
  // and its worst position costs far less, because the corners of the box are not asked for.
  await id(page, "score-toggle").click();
  await expect(id(page, "score-nodes")).toHaveValue("5");
  await scored(page, "120 of 125 positions");
  expect(await number(page, "score-power-worst")).toBeCloseTo(48.93, 1);
  expect(await number(page, "score-power-median")).toBeCloseTo(9.285, 1);
  expect(await number(page, "score-peak_current-worst")).toBeCloseTo(7.593, 1);
  await expect(id(page, "score-flag-over_current")).toContainText("Not held within 5 A at 5 of 125 positions");
  await expect(id(page, "legend-score-held")).toContainText("held within the limit (108)");

  // The worst position is on the sphere of the ball's centres, 41.45 mm from the middle.
  await id(page, "score-power-go").click();
  await id(page, "tree-target").click();
  const position = await Promise.all(["x", "y", "z"].map((axis) => id(page, `target-position-${axis}`).inputValue()));
  expect(Math.hypot(...position.map(Number))).toBeCloseTo(41.45, 1);

  // The same coils on the box around the sphere are another score, set beside this one.
  await id(page, "score-keep").click();
  await id(page, "tree-workspace").click();
  await id(page, "workspace-shape-box").click();
  await scored(page, "108 of 125 positions");
  expect(await number(page, "score-power-worst")).toBeCloseTo(127.8, 0);
  expect(await number(page, "score-ref-power-worst")).toBeCloseTo(48.93, 1);
  await expect(id(page, "score-reference-held")).toHaveText("120 of 125 positions");
  await id(page, "score-off").click();

  // A map on the slice plane cuts the sphere in a disc.
  await id(page, "workspace-shape-sphere").click();
  await id(page, "slice-visible").check();
  const field = await viewportCentre(page);
  await id(page, "slice-quantity").selectOption("held");
  await id(page, "slice-map-nodes").selectOption("5");
  await expect(id(page, "legend-map-meta")).toContainText("5 × 5 positions", { timeout: 120_000 });
  await expect(id(page, "legend-map-held")).toHaveText(/^\d+ of 25 positions held within 5 A$/);
  expect(Buffer.compare(field, await viewportCentre(page))).not.toBe(0);
  await id(page, "slice-quantity").selectOption("B");
  await expect(id(page, "legend-map")).toHaveCount(0);

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("arrows and field lines in the workspace keep to the sphere", async ({ page }) => {
  await cubeAroundSphere(page);
  await id(page, "slice-visible").uncheck();

  // The lattice fills the cube around the sphere; the samples outside the sphere get no arrow, and say so.
  await id(page, "arrows-visible").check();
  await id(page, "arrows-placement").selectOption("volume");
  await expect(id(page, "legend-arrows-meta")).toContainText("178 arrows · 7 × 7 × 7 samples");
  await expect(id(page, "legend-arrows-outside")).toHaveText("no arrow outside the spherical workspace (164 samples)");
  await expect(id(page, "legend-arrows-null")).toHaveText("no arrow where the field is zero (1 sample)");
  // On the slice plane the arrows are the plane's, whatever the workspace.
  await id(page, "arrows-placement").selectOption("slice");
  await expect(id(page, "legend-arrows-outside")).toHaveCount(0);
  await id(page, "arrows-visible").uncheck();

  // Lines start inside the sphere only: 32 of the 64 points of the lattice.
  await id(page, "lines-visible").check();
  await id(page, "lines-seeding").selectOption("volume");
  await expect(id(page, "legend-lines-meta")).toContainText("32 lines");

  // In a box every sample has its arrow again.
  await id(page, "lines-visible").uncheck();
  await id(page, "tree-workspace").click();
  await id(page, "workspace-shape-box").click();
  await id(page, "arrows-visible").check();
  await id(page, "arrows-placement").selectOption("volume");
  await expect(id(page, "legend-arrows-meta")).toContainText("342 arrows · 7 × 7 × 7 samples");
  await expect(id(page, "legend-arrows-outside")).toHaveCount(0);

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("a guided design is made for the sphere and checked on it", async ({ page }) => {
  test.setTimeout(400_000);
  await cubeAroundSphere(page);
  await id(page, "slice-visible").uncheck();
  await id(page, "optimise-toggle").click();
  await expect(id(page, "optimise-panel")).toHaveAttribute("data-goal", "guided");
  await expect(id(page, "guided-given-workspace")).toHaveText("sphere ⌀ 101.6 mm");
  await id(page, "guided-nodes").selectOption("3");
  await id(page, "guided-fine").uncheck();
  await id(page, "guided-effort").selectOption("quick");
  await id(page, "guided-results").selectOption("2");
  await id(page, "guided-start").click();

  const banner = id(page, "job-banner");
  await expect(banner).toHaveAttribute("data-state", "done", { timeout: 300_000 });
  await expect(id(page, "guided-result")).toHaveAttribute("data-mode", "size");
  await expect(id(page, "guided-conditions")).toContainText("Least winding volume with the ball held on 3 × 3 × 3 positions");
  await expect(id(page, "guided-row-0")).toHaveAttribute("data-meets", "all");
  await expect(id(page, "guided-row-0-held")).toHaveText("27/27");
  // Sized for the sphere, the coils take less copper than the cube's.
  expect(await number(page, "guided-row-0-volume")).toBeLessThan(await number(page, "guided-row-reference-volume"));

  // Applied, the design is scored on the same sphere, and the workspace is still the sphere.
  await id(page, "guided-apply-0").click();
  await expect(id(page, "score-held")).toContainText("27 of 27 positions", { timeout: 150_000 });
  await expect(id(page, "tree-workspace")).toContainText("sphere ⌀ 101.6 mm");
  await id(page, "tree-workspace").click();
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);
  await id(page, "guided-restore").click();
  await id(page, "job-banner-dismiss").click();
  await expect(id(page, "job-banner")).toHaveCount(0);
});
