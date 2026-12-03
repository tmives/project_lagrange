import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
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

test("exit check: on the six-coil cube the hold stops being feasible at 5 A as the ball moves down", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await expect(id(page, "hold-panel")).toHaveCount(0);

  // Hold mode adds the default ball at the centre of the cube and solves for the currents.
  await id(page, "drive-mode-select").selectOption("hold");
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");
  await expect(id(page, "hold-status")).toHaveAttribute("data-status", "feasible");

  // Centre of the cube: the top coil carries 2.533 A, the four side coils 0.945 A each, 5.56 W in all.
  await expect(id(page, "hold-coils").locator("tbody tr")).toHaveCount(7);
  await expect(id(page, "hold-coils")).toContainText("2.533");
  await expect(id(page, "hold-coils")).toContainText("1.247");
  await expect(id(page, "hold-coils")).toContainText("0.945");
  await expect(id(page, "hold-total-power")).toHaveText("5.56");
  await expect(id(page, "hold-peak-current")).toHaveText("2.533 A of 5 A");
  await expect(id(page, "hold-field")).toHaveText("0.5000 mT, floor 0.5000");

  // The solved currents are the scene's currents: the force readout shows the balance.
  await expect(id(page, "ball-magnetic-weights")).toHaveText(/^1\.0000? × weight$/);
  await expect(id(page, "ball-magnetic-z")).toHaveText("78.88");

  // The balance is not a stable hold: here the ball leaves in every direction, fastest sideways.
  await expect(id(page, "hold-unstable-count")).toHaveText("3 of 3");
  await expect(id(page, "hold-time-constant")).toHaveText("57.27 ms");
  await expect(id(page, "hold-stiffness")).toHaveText("-2.45, -2.45, -0.704 N/m");

  // Force reserve: with the moment frozen there is none at the centre; counting the ball's turning there is.
  await expect(id(page, "hold-reserve-frozen")).toContainText("0 × weight");
  await expect.poll(async () => Number.parseFloat(await id(page, "hold-reserve").innerText())).toBeGreaterThan(1.5);
  await expect(id(page, "hold-authority-direct")).toHaveText("0.3054, 0, 0");

  // Coil currents are not entered in this mode.
  await page.locator('[data-testid^="tree-coil-"]').first().click();
  await expect(id(page, "coil-current")).toBeDisabled();
  await expect(id(page, "coil-resistance")).toHaveText("0.4815 Ω");

  // Down the vertical axis: 15 mm below the centre still holds, 20 mm below does not.
  const before = await viewportCentre(page);
  await enter(page, "hold-step", "5");
  for (let k = 0; k < 3; k += 1) await id(page, "hold-nudge-z-minus").click();
  await expect(id(page, "hold-position-z")).toHaveValue("-15");
  await expect(id(page, "hold-status")).toHaveAttribute("data-status", "feasible");
  await expect(id(page, "hold-status")).toContainText("at the limit");
  expect(Buffer.compare(before, await viewportCentre(page))).not.toBe(0);

  await id(page, "hold-nudge-z-minus").click();
  await expect(id(page, "hold-position-z")).toHaveValue("-20");
  await expect(id(page, "hold-status")).toHaveAttribute("data-status", "over_current");
  await expect(id(page, "hold-status")).toContainText("Not feasible at 5 A: the least-power hold needs 6.462 A");
  await expect(id(page, "hold-peak-current")).toHaveText("6.462 A of 5 A");
  await expect(id(page, "hold-least-peak")).toHaveText("5.235 A");
  // The currents shown still balance the ball.
  await expect(id(page, "ball-magnetic-weights")).toHaveText(/^1\.0000? × weight$/);

  // A higher limit makes the same point feasible; back up at the centre 5 A is enough again.
  await enter(page, "hold-max-current", "7");
  await expect(id(page, "hold-status")).toHaveText("Holds within 7 A.");
  await enter(page, "hold-max-current", "5");
  await enter(page, "hold-position-z", "0");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");
  await expect(id(page, "hold-total-power")).toHaveText("5.56");

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("hold with a commanded direction, and leaving hold mode", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "drive-mode-select").selectOption("hold");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");

  // Commanded along the direction the free ball already has: the same hold.
  await id(page, "hold-orientation-commanded").click();
  await expect(id(page, "hold-direction")).toContainText("(0, 0, 1)");
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");
  await expect(id(page, "hold-total-power")).toHaveText("5.56");
  await expect(id(page, "ball-moment-direction")).toContainText("(0, 0, 1)");

  // Pointing sideways at the centre of the cube, no currents carry the weight.
  await id(page, "hold-direction-+X").click();
  await expect(id(page, "hold-status")).toHaveAttribute("data-status", "no_balance");
  await expect(id(page, "hold-coils")).toHaveCount(0);

  await id(page, "hold-orientation-free").click();
  await expect(id(page, "hold-status")).toHaveText("Holds within 5 A.");

  // Leaving hold mode keeps the solved currents, which can then be edited by hand.
  await id(page, "hold-off").click();
  await expect(id(page, "hold-panel")).toHaveCount(0);
  await expect(id(page, "ball-magnetic-weights")).toHaveText(/^1\.0000? × weight$/);
  await page.locator('[data-testid^="tree-coil-"]').first().click();
  await expect(id(page, "coil-current")).toBeEnabled();

  // The assumptions behind the hold figures are stated by the engine.
  await id(page, "assumptions-button").click();
  await expect(id(page, "hold-statement")).toContainText("balance point");
  await expect(id(page, "hold-assumptions").locator("tbody tr")).toHaveCount(5);
});
