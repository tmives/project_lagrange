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

test("field lines are off until asked for, then drawn with their own legend", async ({ page }) => {
  await expect(id(page, "lines-visible")).not.toBeChecked();
  await expect(id(page, "legend-lines")).toHaveCount(0);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  const before = await viewportCentre(page);

  await id(page, "lines-visible").check();
  await expect(id(page, "legend-lines")).toContainText("Field lines · colour |B| [mT]");
  // 48 lines from the bore of the one coil; the outermost two run into its winding.
  await expect(id(page, "legend-lines-meta")).toContainText("48 lines");
  await expect(id(page, "legend-lines-winding")).toHaveText("2 ends on a winding: not followed into copper");
  await expect(id(page, "legend-lines-scale")).toHaveText("Same colour scale as the heatmap.");
  await expect(id(page, "legend-lines-accuracy")).toContainText("0.1 %");
  await expect(id(page, "legend-lines-source")).toHaveCount(0);
  await expect(id(page, "legend")).toContainText("|B| [mT] · log scale");
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(false);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);

  await id(page, "lines-visible").uncheck();
  await expect(id(page, "legend-lines")).toHaveCount(0);
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(true);
});

test("start points, count, colouring and units restate the lines, not the model", async ({ page }) => {
  await id(page, "lines-visible").check();
  await expect(id(page, "legend-lines-meta")).toContainText("48 lines");

  await enter(page, "lines-density", "12");
  await expect(id(page, "legend-lines-meta")).toContainText("12 lines");
  await id(page, "lines-density").fill("0");
  await expect(page.getByRole("alert")).toContainText("Between 1 and 256");
  await id(page, "lines-density").press("Enter");
  await expect(id(page, "lines-density")).toHaveValue("12");

  // A 6 x 6 grid of start points on the slice; the four inside the winding section give no line.
  await id(page, "lines-seeding").selectOption("slice");
  await expect(id(page, "lines-density")).toHaveValue("6");
  await expect(id(page, "legend-lines-meta")).toContainText("32 lines");
  await expect(id(page, "legend-lines-inside")).toHaveText("no line from inside a winding (4 start points)");

  // Without the heatmap the lines carry their own colour bar and the statement of whose field is shown.
  await id(page, "slice-visible").uncheck();
  await expect(id(page, "legend-lines-scale")).toHaveCount(0);
  await expect(id(page, "legend-lines-source")).toHaveText("1 of 1 coil, combined");
  await expect(id(page, "legend-lines-max")).not.toBeEmpty();
  const maximum_mT = Number(await id(page, "legend-lines-max").innerText());
  await id(page, "unit-field-G").click();
  await expect(id(page, "legend-lines")).toContainText("Field lines · colour |B| [G]");
  expect(Number(await id(page, "legend-lines-max").innerText())).toBeCloseTo(10 * maximum_mT, 0);

  await id(page, "lines-color").selectOption("plain");
  await expect(id(page, "legend-lines-max")).toHaveCount(0);
  await expect(id(page, "legend-lines")).not.toContainText("colour |B|");

  await id(page, "coil-enabled").uncheck();
  await expect(id(page, "legend-lines-state")).toContainText("No active sources");
  await expect(id(page, "legend-lines-meta")).toContainText("0 lines");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
});

test("six coils: loops, a null, the chosen coils, and no field recomputed on edits", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "lines-visible").check();
  await expect(id(page, "legend-lines-meta")).toContainText("48 lines");
  await expect(id(page, "legend-lines-closed")).toHaveText("36 closed loops");
  await expect(id(page, "legend-lines-winding")).toContainText("12 ends on a winding");

  // Gradient mode: lines started on the lattice run along the symmetry axes into the null at the centre.
  await id(page, "lines-seeding").selectOption("volume");
  await expect(id(page, "lines-density")).toHaveValue("4");
  await expect(id(page, "legend-lines-meta")).toContainText("64 lines");
  await expect(id(page, "legend-lines-null")).toContainText("ends at a field null");

  // Six identical windings share one field table, and edits to currents or poses reuse it.
  await id(page, "drive-mode-select").selectOption("uniform_x");
  await expect(id(page, "legend-lines-null")).toHaveCount(0);
  await expect(id(page, "legend-lines-meta")).toContainText("64 lines");
  await expect(id(page, "legend-lines-meta")).toContainText("cached table");

  await id(page, "slice-visible").uncheck();
  await expect(id(page, "legend-lines-source")).toHaveText("2 of 6 coils, combined");
  await id(page, "slice-source").selectOption("c1");
  await expect(id(page, "legend-lines-source")).toContainText("only");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});
