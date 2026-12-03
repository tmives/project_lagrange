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

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("exit check: scorecards of the six-coil cube and of eight coils, side by side", async ({ page }) => {
  test.setTimeout(400_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await expect(id(page, "score-panel")).toHaveCount(0);

  // Scoring adds the default ball and solves the hold on 5 x 5 x 5 positions of the ball-centre region.
  await id(page, "score-toggle").click();
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await expect(id(page, "score-nodes")).toHaveValue("5");
  await scored(page, "108 of 125 positions");

  // The cube does not hold everywhere within 5 A: it is ranked on its worst-case power all the same, and flagged.
  await expect(id(page, "score-objective")).toHaveAttribute("data-flagged", "true");
  await expect(id(page, "score-objective")).toContainText("flagged");
  expect(await number(page, "score-power-worst")).toBeCloseTo(127.8, 0);
  expect(await number(page, "score-power-median")).toBeCloseTo(10.18, 1);
  expect(await number(page, "score-peak_current-worst")).toBeCloseTo(11.43, 1);
  expect(await number(page, "score-time_constant-worst")).toBeCloseTo(9.206, 1);
  await expect(id(page, "score-field-worst")).toHaveText("0.5000");
  await expect(id(page, "score-over-current")).toHaveText("17");
  await expect(id(page, "score-flag-over_current")).toContainText("Not held within 5 A at 17 of 125 positions");
  await expect(id(page, "score-flag-over_current")).toContainText("takes 11.4 A");
  await expect(id(page, "score-flag-reserve_short")).toHaveCount(0);
  // The reserve counts the ball's turning: at its worst the cube keeps more than half the ball's weight.
  expect(await number(page, "score-reserve-worst")).toBeGreaterThan(0.5);
  await expect(id(page, "score-jumps")).toContainText("of 300 neighbouring pairs");
  // The scored positions are drawn and explained.
  await expect(id(page, "legend-score-held")).toContainText("held within the limit (96)");
  await expect(id(page, "legend-score-over_current")).toContainText("(17)");

  // Keep the cube and load the eight-coil layout: score mode and the ball stay.
  await id(page, "score-keep").click();
  await expect(id(page, "score-reference")).toHaveText("Six-coil cube");
  await id(page, "preset-select").selectOption("eight-coil-corners");
  await expect(page.locator('[data-testid^="tree-coil-"]')).toHaveCount(8);
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await scored(page, "100 of 125 positions");

  // Eight corner coils need less current and less power at their worst position, but hold fewer positions and have little reserve.
  expect(await number(page, "score-power-worst")).toBeCloseTo(84.6, 0);
  expect(await number(page, "score-power-median")).toBeCloseTo(33.84, 0);
  expect(await number(page, "score-peak_current-worst")).toBeCloseTo(5.984, 1);
  expect(await number(page, "score-reserve-worst")).toBeLessThan(0.1);
  await expect(id(page, "score-flag-over_current")).toContainText("25 of 125 positions");
  await expect(id(page, "score-flag-reserve_short")).toContainText("Force reserve below 0.50 × weight");

  // Side by side with the reference, and ranked against it.
  expect(await number(page, "score-ref-power-worst")).toBeCloseTo(127.8, 0);
  expect(await number(page, "score-ref-peak_current-worst")).toBeCloseTo(11.43, 1);
  await expect(id(page, "score-reference-held")).toHaveText("108 of 125 positions");
  await expect(id(page, "score-reference-flags")).toHaveText("over current, over temperature");
  await expect(id(page, "score-verdict")).toContainText("Ahead of the reference on worst-case power: 84.6 W against 128 W.");
  await expect(id(page, "score-verdict")).toContainText("It holds 100 of 125 positions within the limit, the reference 108 of 125.");
  await expect(id(page, "score-caveat")).toHaveCount(0);

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("moving a coil by hand rescores the layout, and going to the worst position", async ({ page }) => {
  test.setTimeout(240_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "score-toggle").click();
  // A coarse lattice keeps this quick: the corners, the edge and face middles and the centre.
  await id(page, "score-nodes").selectOption("3");
  await scored(page, /of 27 positions$/);
  await expect(id(page, "score-meta")).toContainText("27 positions");
  const power = await number(page, "score-power-median");
  await id(page, "score-keep").click();

  // Pull the top coil 30 mm away from the workspace: the layout is scored again. It costs more power at the
  // typical position, and is set against the kept scorecard.
  await id(page, "tree-coil-c5").click();
  const z = Number(await id(page, "coil-position-z").inputValue());
  await enter(page, "coil-position-z", String(z + 30));
  await expect(id(page, "score-busy")).toContainText("Rescoring");
  await expect(id(page, "score-busy")).toHaveCount(0, { timeout: 150_000 });
  expect(await number(page, "score-power-median")).toBeGreaterThan(power * 1.2);
  await expect(id(page, "score-verdict")).toContainText("the reference on worst-case power");
  expect(await number(page, "score-ref-power-median")).toBeCloseTo(power, 1);

  // A stricter limit is another score, and the reference no longer compares like with like.
  await enter(page, "score-max-current", "3");
  await expect(id(page, "score-busy")).toHaveCount(0, { timeout: 150_000 });
  await expect(id(page, "score-flag-over_current")).toContainText("Not held within 3 A");
  await expect(id(page, "score-caveat")).toHaveText("The reference was scored with other limits.");

  // "go" puts the ball where the power is worst; the score does not depend on where the ball is.
  await id(page, "score-power-go").click();
  await id(page, "tree-target").click();
  const position = await Promise.all(["x", "y", "z"].map((axis) => id(page, `target-position-${axis}`).inputValue()));
  // A node of the 3 x 3 x 3 lattice: on a face of the ball-centre region or on a middle plane.
  for (const v of position) expect([0, 41.45]).toContain(Math.abs(Number(v)));
  expect(position.some((v) => Number(v) !== 0)).toBe(true);
  await expect(id(page, "score-busy")).toHaveCount(0);

  await id(page, "score-off").click();
  await expect(id(page, "score-panel")).toHaveCount(0);
  await expect(id(page, "legend-score")).toHaveCount(0);
});

test("a map of the hold on the slice plane", async ({ page }) => {
  test.setTimeout(240_000);
  await id(page, "preset-select").selectOption("six-coil-cube");
  // Without a ball there is no hold to map.
  await expect(id(page, "slice-quantity").locator('option[value="power"]')).toBeDisabled();
  await id(page, "add-target").click();
  const field = await viewportCentre(page);

  await id(page, "slice-quantity").selectOption("held");
  await id(page, "slice-map-nodes").selectOption("5");
  await expect(id(page, "legend-map-meta")).toContainText("5 × 5 positions", { timeout: 120_000 });
  await expect(id(page, "legend-map-held")).toHaveText(/^\d+ of 25 positions held within 5 A$/);
  await expect(id(page, "legend-map-held")).toBeVisible();
  // The field slice and its legend give way to the map.
  await expect(id(page, "legend-meta")).toHaveCount(0);
  expect(Buffer.compare(field, await viewportCentre(page))).not.toBe(0);
  const meta = await id(page, "legend-map-meta").innerText();

  // Another quantity is another reading of the same solves: nothing is computed again.
  const heldPicture = await viewportCentre(page);
  await id(page, "slice-quantity").selectOption("power");
  await expect(id(page, "legend-map")).toContainText("Total power [W] · log scale");
  await expect(id(page, "legend-map-meta")).toHaveText(meta);
  expect(await number(page, "legend-map-max")).toBeGreaterThan(await number(page, "legend-map-min"));
  expect(Buffer.compare(heldPicture, await viewportCentre(page))).not.toBe(0);

  // Moving the ball does not ask for the map again either.
  await id(page, "tree-target").click();
  await enter(page, "target-position-z", "-10");
  await expect(id(page, "ball-position")).toContainText("-10");
  await expect(id(page, "legend-map-meta")).toHaveText(meta);

  // The reserve is solved for only when it is shown.
  await id(page, "slice-quantity").selectOption("reserve");
  await expect(id(page, "legend-map")).toContainText("Force reserve [× weight]");
  await expect(id(page, "legend-map")).toHaveAttribute("aria-busy", "false", { timeout: 120_000 });
  expect(await number(page, "legend-map-max")).toBeGreaterThan(0.5);

  // Another plane cuts the region elsewhere.
  await id(page, "slice-plane").selectOption("xy");
  await expect(id(page, "legend-map")).toHaveAttribute("aria-busy", "true");
  await expect(id(page, "legend-map")).toHaveAttribute("aria-busy", "false", { timeout: 120_000 });

  // Back to the field.
  await id(page, "slice-quantity").selectOption("B");
  await expect(id(page, "legend-map")).toHaveCount(0);
  await expect(id(page, "legend-meta")).toContainText("128 × 128 samples");

  // What a map and a scorecard mean is stated by the engine.
  await id(page, "assumptions-button").click();
  await expect(id(page, "map-statement")).toContainText("not held");
  await expect(id(page, "map-assumptions").locator("tbody tr")).toHaveCount(5);
});

test("the ball-centre region and the coil keep-out of the workspace", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "tree-workspace").click();
  await expect(id(page, "workspace-ball-region")).toHaveText("none: the scene has no ball");
  await expect(id(page, "workspace-keepout")).toHaveText("111.6 × 111.6 × 111.6 mm");
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);

  // With the default ball: the workspace less the ball's radius and 3 mm on every face.
  const bare = await viewportCentre(page);
  await id(page, "add-target").click();
  await id(page, "tree-workspace").click();
  await expect(id(page, "workspace-ball-region")).toHaveText("82.9 × 82.9 × 82.9 mm");
  expect(Buffer.compare(bare, await viewportCentre(page))).not.toBe(0);

  await enter(page, "workspace-ball-clearance", "5");
  await expect(id(page, "workspace-ball-region")).toHaveText("78.9 × 78.9 × 78.9 mm");
  await enter(page, "workspace-ball-clearance", "60");
  await expect(id(page, "workspace-ball-region")).toContainText("none:");
  await enter(page, "workspace-ball-clearance", "3");

  // The cube's coils sit on the keep-out; a wider margin puts them inside it, which is reported.
  await enter(page, "workspace-coil-keepout", "8");
  await expect(id(page, "workspace-keepout")).toHaveText("117.6 × 117.6 × 117.6 mm");
  await expect(id(page, "workspace-keepout-violation")).toHaveText("Inside the keep-out: X+, X-, Y+, Y-, Z+, Z-.");
  await enter(page, "workspace-coil-keepout", "5");
  await expect(id(page, "workspace-keepout-violation")).toHaveCount(0);

  // The outlines can be switched off.
  const outlined = await viewportCentre(page);
  await id(page, "show-regions").uncheck();
  expect(Buffer.compare(outlined, await viewportCentre(page))).not.toBe(0);
});
