import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("default coil: centre field, on-axis check and a rendered viewport", async ({ page }) => {
  // 60/100/30 mm, 200 turns, 3 A: closed form gives 8.9585 mT at the centre.
  await expect(id(page, "probe-total-z")).toHaveText("8.958");
  await expect(id(page, "profile-deviation")).toContainText("target < 1e-4");
  await expect(id(page, "profile-deviation")).toHaveClass(/ok/);
  await expect(id(page, "legend")).toContainText("|B| [mT] · log scale");
  await expect(id(page, "legend")).toContainText("no data (inside winding)");
  await expect(id(page, "legend-meta")).toContainText("128 × 128 samples");
  await expect(page.locator(".viewport canvas")).toBeVisible();
  await expect(id(page, "viewport-error")).toHaveCount(0);
  await expect(id(page, "status-ok")).toBeVisible();
});

test("editing the current rescales the field from the cached basis", async ({ page }) => {
  await enter(page, "coil-current", "1.5");
  await expect(id(page, "probe-total-mag")).toHaveText("4.479");
  await expect(id(page, "coil-ampere-turns")).toContainText("300");
  await expect(id(page, "legend-meta")).toContainText("cached basis");
});

test("flipping polarity negates the field; disabling the coil removes it", async ({ page }) => {
  await id(page, "coil-polarity-neg").click();
  await expect(id(page, "probe-total-z")).toHaveText("-8.958");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");

  await id(page, "coil-enabled").uncheck();
  await expect(id(page, "probe-no-sources")).toBeVisible();
  await expect(id(page, "probe-total-mag")).toHaveText("0");
  await expect(id(page, "legend-state")).toContainText("No active sources");
});

test("display units change the numbers shown, not the model", async ({ page }) => {
  await id(page, "unit-field-G").click();
  await expect(id(page, "probe-total-mag")).toHaveText("89.58");
  await expect(id(page, "tree-workspace")).toContainText("101.6 mm cube");
  await id(page, "unit-length-in").click();
  await expect(id(page, "coil-od")).toHaveValue("3.937");
  await expect(id(page, "tree-workspace")).toContainText("4 in cube");
  await expect(id(page, "workspace-size")).toHaveCount(0);

  await id(page, "tree-workspace").click();
  await expect(id(page, "workspace-size")).toContainText("4 × 4 × 4 in");

  await id(page, "unit-length-mm").click();
  await id(page, "unit-field-mT").click();
  await expect(id(page, "workspace-size")).toContainText("101.6 × 101.6 × 101.6 mm");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("the probe refuses to report inside the winding and flags points near the copper", async ({ page }) => {
  await enter(page, "probe-position-x", "40");
  await expect(id(page, "probe-inside")).toBeVisible();
  await expect(id(page, "probe-total-mag")).toHaveText("no data");

  // 1 mm inside the bore wall: outside the copper, within the 1.6 mm flagged zone.
  await enter(page, "probe-position-x", "29");
  await expect(id(page, "probe-reduced")).toBeVisible();
  await expect(id(page, "probe-inside")).toHaveCount(0);
  await expect(id(page, "probe-total-mag")).not.toHaveText("no data");

  await enter(page, "probe-position-x", "20");
  await expect(id(page, "probe-reduced")).toHaveCount(0);
  await expect(id(page, "probe-inside")).toHaveCount(0);
});

test("an impossible geometry is rejected with a reason and never applied", async ({ page }) => {
  await id(page, "coil-id").fill("120");
  await expect(page.getByRole("alert")).toContainText("Outer diameter must be at least the inner diameter");
  await id(page, "coil-id").press("Enter");
  await expect(id(page, "coil-id")).toHaveValue("60");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
});

test("six-coil cube: gradient mode nulls the centre, uniform X adds the two X coils", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await expect(id(page, "drive-mode-select")).toHaveValue("gradient");
  await expect(id(page, "legend-source")).toHaveText("6 of 6 coils, combined");
  await expect(id(page, "probe-total-mag")).toHaveText("0");

  await id(page, "drive-mode-select").selectOption("uniform_x");
  await expect(id(page, "legend-source")).toHaveText("2 of 6 coils, combined");
  await expect(id(page, "probe-total-x")).toHaveText("2.332");
  await expect(id(page, "probe-total-mag")).toHaveText("2.332");
});
