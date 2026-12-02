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
  await expect(id(page, "legend-meta")).toContainText("128 × 128 samples");
});

test("arrows are off until asked for, then drawn over the slice with their own legend", async ({ page }) => {
  await expect(id(page, "arrows-visible")).not.toBeChecked();
  await expect(id(page, "legend-arrows")).toHaveCount(0);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  const before = await viewportCentre(page);

  await id(page, "arrows-visible").check();
  await expect(id(page, "legend-arrows")).toContainText("B arrows [mT] · log length");
  // 15 x 15 samples on the slice; the 12 inside the winding section get no arrow.
  await expect(id(page, "legend-arrows-meta")).toContainText("213 arrows · 15 × 15 samples");
  await expect(id(page, "legend-arrows-inside")).toHaveText("no arrow inside a winding (12 samples)");
  await expect(id(page, "legend-arrows-max")).toHaveText("10.8");
  await expect(id(page, "legend")).toContainText("|B| [mT] · log scale");
  await expect(id(page, "legend-arrows-source")).toHaveCount(0);
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(false);
  await expect(id(page, "viewport-error")).toHaveCount(0);

  await id(page, "arrows-visible").uncheck();
  await expect(id(page, "legend-arrows")).toHaveCount(0);
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(true);
});

test("length scale, density and display units restate the arrows, not the model", async ({ page }) => {
  await id(page, "arrows-visible").check();
  await expect(id(page, "legend-arrows-min")).toHaveText("0.408");

  await id(page, "arrows-scale").selectOption("linear");
  await expect(id(page, "legend-arrows")).toContainText("linear length");
  await expect(id(page, "legend-arrows-min")).toHaveText("0 (length ∝ |B|)");
  await expect(id(page, "legend-arrows-max")).toHaveText("10.8");

  await enter(page, "arrows-density", "21");
  await expect(id(page, "legend-arrows-meta")).toContainText("21 × 21 samples");
  await id(page, "arrows-density").fill("2");
  await expect(page.getByRole("alert")).toContainText("Between 3 and 41");
  await id(page, "arrows-density").press("Enter");
  await expect(id(page, "arrows-density")).toHaveValue("21");
  await expect(id(page, "legend-arrows-meta")).toContainText("21 × 21 samples");

  await id(page, "unit-field-G").click();
  await expect(id(page, "legend-arrows")).toContainText("B arrows [G] · linear length");
  await expect(id(page, "probe-total-mag")).toHaveText("89.58");

  await id(page, "coil-enabled").uncheck();
  await expect(id(page, "legend-arrows-state")).toContainText("No active sources");
  await expect(id(page, "legend-arrows-meta")).toContainText("0 arrows");
});

test("arrows fill the workspace, follow the chosen coils and reuse the cached basis", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "arrows-visible").check();
  await id(page, "arrows-placement").selectOption("volume");
  await expect(id(page, "arrows-density")).toHaveValue("7");
  // Gradient mode: the lattice has a sample on the null at the centre, where B has no direction.
  await expect(id(page, "legend-arrows-meta")).toContainText("342 arrows · 7 × 7 × 7 samples");
  await expect(id(page, "legend-arrows-null")).toHaveText("no arrow where the field is zero (1 sample)");

  // Without the heatmap the arrows carry the statement of whose field is shown.
  await id(page, "slice-visible").uncheck();
  await expect(id(page, "legend-source")).toHaveCount(0);
  await expect(id(page, "legend-arrows-source")).toHaveText("6 of 6 coils, combined");

  await id(page, "drive-mode-select").selectOption("uniform_x");
  await expect(id(page, "legend-arrows-source")).toHaveText("2 of 6 coils, combined");
  await expect(id(page, "legend-arrows-meta")).toContainText("343 arrows");
  await expect(id(page, "legend-arrows-meta")).toContainText("cached basis");
  await expect(id(page, "legend-arrows-null")).toHaveCount(0);

  await id(page, "slice-source").selectOption("c1");
  await expect(id(page, "legend-arrows-source")).toContainText("only");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});
