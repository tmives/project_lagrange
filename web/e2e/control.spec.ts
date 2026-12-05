import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { expect, type Page, test } from "@playwright/test";

const DESIGN = fileURLToPath(new URL("../../examples/designs/eight-coils-wound-design.json", import.meta.url));

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

/** A number shown in a cell; the minus sign may be the typographic one. */
async function number(page: Page, testId: string): Promise<number> {
  const text = await id(page, testId).innerText();
  return Number.parseFloat(text.replace("−", "-"));
}

/** The I, U and P columns of the coil table, one entry per coil. */
async function coilFigures(page: Page): Promise<{ current: number; voltage: number; power: number }[]> {
  const ids = await id(page, "plant-coils")
    .locator('[data-testid^="plant-current-"]')
    .evaluateAll((cells) => cells.map((cell) => cell.getAttribute("data-testid")!.replace("plant-current-", "")));
  return Promise.all(
    ids.map(async (coil) => ({
      current: await number(page, `plant-current-${coil}`),
      voltage: await number(page, `plant-voltage-${coil}`),
      power: await number(page, `plant-power-${coil}`),
    })),
  );
}

/** Pixels at the middle of the 3D view, clear of the legend and the hint. */
async function viewportCentre(page: Page): Promise<Buffer> {
  const box = (await page.locator(".viewport canvas").boundingBox())!;
  const size = 320;
  return page.screenshot({
    clip: { x: box.x + (box.width - size) / 2, y: box.y + (box.height - size) / 2, width: size, height: size },
  });
}

async function openDesign(page: Page) {
  await id(page, "scene-file").setInputFiles({
    name: "eight-coils-wound-design.json",
    mimeType: "application/json",
    buffer: readFileSync(DESIGN),
  });
  await expect(page.locator('[data-testid^="tree-coil-"]')).toHaveCount(8);
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("exit check: a saved design in the Control view, with what its coils draw as the ball moves", async ({ page }) => {
  // A design file opens as its scene, with the limits it was designed under.
  await openDesign(page);
  await expect(id(page, "status-notice")).toHaveCount(0);
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await expect(id(page, "tree-coil-c1")).toContainText("1.583 A");
  await expect(id(page, "app-mode")).toHaveAttribute("data-mode", "design");

  await id(page, "mode-control").click();
  await expect(id(page, "app-mode")).toHaveAttribute("data-mode", "control");
  await expect(id(page, "mode-control")).toHaveAttribute("aria-pressed", "true");

  // Both side panels stay. The right one shows the design in operation instead of the design's parameters.
  await expect(id(page, "plant-panel")).toBeVisible();
  await expect(id(page, "tree-workspace")).toBeVisible();
  for (const gone of ["probe-total-mag", "coil-current", "hold-panel", "drive-mode-select", "optimise-toggle", "add-coil"]) {
    await expect(id(page, gone)).toHaveCount(0);
  }
  await expect(page.getByLabel("Coil 1 enabled")).toBeDisabled();

  // The field lines and the force arrows are on, and drawn for the currents of the hold.
  await expect(id(page, "lines-visible")).toBeChecked();
  await expect(id(page, "arrows-visible")).toBeChecked();
  await expect(id(page, "arrows-quantity")).toHaveValue("net_force");

  // At the centre: 8 coils and the system row; 7.5 A is the design's peak, 5 A its limit.
  await expect(id(page, "plant-status")).toHaveText("Holds within 5 A.");
  await expect(id(page, "plant-coils").locator("tbody tr")).toHaveCount(9);
  await expect(id(page, "plant-total-current")).toHaveText("14.942");
  await expect(id(page, "plant-total-power")).toHaveText("42.7");
  await expect(id(page, "plant-system-current")).toHaveText("14.942 A");
  await expect(id(page, "plant-system-power")).toHaveText("42.7 W (38.9 W at 20 °C)");
  await expect(id(page, "plant-peak-current")).toHaveText("4.186 A of 5 A");
  await expect(id(page, "plant-largest-voltage")).toHaveText("3.95 V");
  await expect(id(page, "plant-hottest")).toContainText("of +40 K");

  // The table adds up: the system row is the sum of the coils, and each coil's power is U times I.
  const centre = await coilFigures(page);
  expect(centre).toHaveLength(8);
  expect(centre.reduce((sum, c) => sum + Math.abs(c.current), 0)).toBeCloseTo(14.942, 2);
  expect(centre.reduce((sum, c) => sum + c.power, 0)).toBeCloseTo(42.7, 0);
  for (const coil of centre) {
    expect(Math.abs(coil.voltage * coil.current - coil.power)).toBeLessThan(0.02 * coil.power + 0.01);
  }
  // The scene carries the solved currents, so every view is of the hold.
  await expect(id(page, "tree-coil-c6")).toContainText("4.186 A");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  const atCentre = await viewportCentre(page);

  // Move the ball by a step: other currents, voltages and powers, and another picture.
  await enter(page, "plant-step", "5");
  await id(page, "plant-nudge-z-minus").click();
  await expect(id(page, "plant-position-z")).toHaveValue("-5");
  await expect(id(page, "plant-total-current")).toHaveText("16.918");
  await expect(id(page, "plant-total-power")).toHaveText("58.9");
  await expect(id(page, "plant-peak-current")).toHaveText("4.914 A of 5 A");
  await expect(id(page, "plant-hottest")).toHaveText("59.5 °C: +34.5 K of +40 K");
  await expect(id(page, "plant-over-temperature")).toHaveCount(0);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  expect(Buffer.compare(atCentre, await viewportCentre(page))).not.toBe(0);

  await id(page, "plant-design-position").click();
  await expect(id(page, "plant-position-z")).toHaveValue("0");
  await expect(id(page, "plant-total-current")).toHaveText("14.942");
  await expect(id(page, "plant-design-position")).toBeDisabled();

  // Opening the design again while it is operated starts afresh: its currents are solved for, not left as saved.
  await openDesign(page);
  await expect(id(page, "app-mode")).toHaveAttribute("data-mode", "control");
  await expect(id(page, "tree-coil-c6")).toContainText("4.186 A");
  await expect(id(page, "plant-total-current")).toHaveText("14.942");
  await expect(id(page, "status-ok")).toHaveText("Up to date");

  // Drag the ball in the 3D view. It is at the middle of the view, and moves in the plane of the slice (XZ).
  const canvas = (await page.locator(".viewport canvas").boundingBox())!;
  const middle = { x: canvas.x + canvas.width / 2, y: canvas.y + canvas.height / 2 };
  await page.mouse.move(middle.x, middle.y);
  await page.mouse.down();
  for (let k = 1; k <= 8; k += 1) await page.mouse.move(middle.x + 10 * k, middle.y - 5 * k);
  // The figures follow the ball while it is held, not only once it is let go.
  await expect(id(page, "plant-total-current")).not.toHaveText("14.942");
  await page.mouse.up();
  const x = Number(await id(page, "plant-position-x").inputValue());
  const z = Number(await id(page, "plant-position-z").inputValue());
  expect(x).toBeGreaterThan(5);
  expect(z).toBeGreaterThan(2);
  await expect(id(page, "plant-position-y")).toHaveValue("0");
  // The figures followed the ball there, and the view was not orbited: the ball is under the pointer.
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "plant-total-current")).not.toHaveText("14.942");
  const dragged = await coilFigures(page);
  expect(dragged.reduce((sum, c) => sum + Math.abs(c.current), 0)).toBeCloseTo(await number(page, "plant-total-current"), 2);

  // A drag that would take the ball out of the workspace stops at the edge of the ball-centre region.
  const grip = { x: middle.x + 80, y: middle.y - 40 };
  await page.mouse.move(grip.x, grip.y);
  await page.mouse.down();
  for (let k = 1; k <= 10; k += 1) await page.mouse.move(grip.x + 60 * k, grip.y);
  await page.mouse.up();
  // The region ends at 41.45 mm; dragging sets positions to 0.1 mm, on the inside.
  await expect(id(page, "plant-position-x")).toHaveValue("41.4");

  // The assumptions behind the figures are stated by the engine.
  await id(page, "assumptions-button").click();
  await expect(id(page, "control-statement")).toContainText("The design is not changed");
  await expect(id(page, "control-assumptions").locator("tbody tr")).toHaveCount(3);
  await page.getByRole("button", { name: "Close" }).click();

  // Back to the design: it is as it was opened, and so is the view.
  await id(page, "mode-design").click();
  await expect(id(page, "plant-panel")).toHaveCount(0);
  await expect(id(page, "app-mode")).toHaveAttribute("data-mode", "design");
  await expect(id(page, "tree-coil-c1")).toContainText("1.583 A");
  await expect(id(page, "tree-coil-c6")).toContainText("1.583 A");
  await expect(id(page, "lines-visible")).not.toBeChecked();
  await expect(id(page, "arrows-visible")).not.toBeChecked();
  await expect(id(page, "drive-mode-select")).toBeVisible();
  await id(page, "tree-target").click();
  await expect(id(page, "target-position-x")).toHaveValue("0");

  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("the Control view on a layout without a ball, and where nothing holds", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await expect(id(page, "tree-target")).toHaveCount(0);

  // The default ball is put at the centre, to be held there: the figures of the hold of the cube.
  await id(page, "mode-control").click();
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await expect(id(page, "plant-status")).toHaveText("Holds within 5 A.");
  await expect(id(page, "plant-coils").locator("tbody tr")).toHaveCount(7);
  await expect(id(page, "plant-coils")).toContainText("2.533");
  // 5.56 W at 20 °C, as hold mode shows it; a little more in the warm windings.
  await expect(id(page, "plant-system-power")).toHaveText("5.82 W (5.56 W at 20 °C)");
  await expect(id(page, "plant-total-current")).toHaveText("7.561");

  // 20 mm down the cube does not hold the ball within 5 A: the currents it would take are shown, and flagged.
  await enter(page, "plant-position-z", "-20");
  await expect(id(page, "plant-status")).toHaveAttribute("data-status", "over_current");
  await expect(id(page, "plant-peak-current")).toHaveText("6.462 A of 5 A");
  await expect(id(page, "plant-coils").locator("tr.over")).not.toHaveCount(0);
  // Kept up, those currents would also take a winding above the heat limit.
  await expect(id(page, "plant-over-temperature")).toBeVisible();

  // Another arrangement can be taken into operation without leaving the view.
  await id(page, "preset-select").selectOption("helmholtz");
  await expect(id(page, "app-mode")).toHaveAttribute("data-mode", "control");
  await expect(id(page, "plant-coils").locator("tbody tr")).toHaveCount(3);

  // Leaving gives the arrangement back as it was loaded.
  await id(page, "mode-design").click();
  await expect(id(page, "plant-panel")).toHaveCount(0);
  await expect(id(page, "probe-total-mag")).toBeVisible();
  await expect(id(page, "status-ok")).toHaveText("Up to date");
});
