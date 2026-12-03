import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

/** The number at the start of a readout such as "0.4710 × weight". */
async function leadingNumber(page: Page, testId: string): Promise<number> {
  return Number.parseFloat((await id(page, testId).innerText()).replace("−", "-"));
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

test("exit check: one coil above the ball carries its weight at the closed-form current", async ({ page }) => {
  await id(page, "preset-select").selectOption("coil-above-ball");
  await expect(id(page, "tree-target")).toContainText("12.7 mm magnet");
  await expect(id(page, "ball-position")).toContainText("Ball at (0, 0, 0) mm");

  // The default ball: 12.7 mm N42, 8.04 g, weight 78.88 mN straight down.
  await expect(id(page, "ball-weight-mag")).toHaveText("78.88");
  await expect(id(page, "ball-weight-z")).toHaveText("-78.88");

  // At the preset's 3 A the coil carries 3 / 5.6706 of the weight: the ball falls.
  await expect(id(page, "ball-magnetic-weights")).toHaveText("0.5290 × weight");
  await expect(id(page, "ball-net-weights")).toHaveText("0.4710 × weight");
  await expect(id(page, "ball-net-z")).toHaveText("-37.15");
  await expect(id(page, "ball-moment-direction")).toHaveText("(0, 0, -1), along B");

  // The closed-form balance current, W / (|m| N |db_z/dz|) = 5.6706 A.
  await enter(page, "coil-current", "5.6706");
  await expect(id(page, "ball-magnetic-z")).toHaveText("78.88");
  await expect(id(page, "ball-magnetic-weights")).toHaveText("1.0000 × weight");
  await expect.poll(() => leadingNumber(page, "ball-net-weights")).toBeLessThan(1e-5);
  await expect(id(page, "ball-torque-mag")).toHaveText("0");
  await expect(id(page, "ball-earnshaw")).toContainText("not a stable hold");

  // A free ball is pulled the same way whichever way the current runs.
  await id(page, "coil-polarity-neg").click();
  await expect(id(page, "ball-moment-direction")).toHaveText("(0, 0, 1), along B");
  await expect.poll(() => leadingNumber(page, "ball-net-weights")).toBeLessThan(1e-5);
  await id(page, "coil-polarity-pos").click();

  // A little more current and the net force points up.
  await enter(page, "coil-current", "6");
  await expect(id(page, "ball-net-z")).toHaveText("4.582");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("the probe reports the gradient of B and the force on a ball centred there", async ({ page }) => {
  // No ball: the gradient is there, the force is not. Closed form on the axis
  // of the default coil, 40 mm from its centre: dBz/dz = -0.12639 T/m, and
  // dBx/dx = dBy/dy = -1/2 of it.
  await enter(page, "probe-position-z", "40");
  await expect(id(page, "probe-gradient")).toContainText("[T/m]");
  await expect(id(page, "probe-gradient-zz")).toHaveText("-0.1264");
  await expect(id(page, "probe-gradient-xx")).toHaveText("0.06320");
  await expect(id(page, "probe-gradient-xz")).toHaveText("0");
  await expect(id(page, "probe-force-table")).toHaveCount(0);
  await id(page, "unit-field-G").click();
  await expect(id(page, "probe-gradient")).toContainText("[G/cm]");
  await expect(id(page, "probe-gradient-zz")).toHaveText("-12.64");
  await id(page, "unit-field-mT").click();

  await id(page, "preset-select").selectOption("coil-above-ball");
  await expect(id(page, "tree-target")).toBeVisible();
  await enter(page, "coil-current", "5.6706");
  // The gradient that carries the weight, rho g mu0 / Br = 0.0711 T/m, is what the coil makes at the ball.
  await expect(id(page, "probe-gradient-zz")).toHaveText("-0.07110");
  await expect.poll(() => leadingNumber(page, "probe-force-net-weights")).toBeLessThan(1e-5);

  // 10 mm higher the coil pulls harder than the weight; 10 mm lower, less.
  await enter(page, "probe-position-z", "10");
  await expect(id(page, "probe-force-net-z")).toHaveText("38.81");
  await enter(page, "probe-position-z", "-10");
  await expect(id(page, "probe-force-net-z")).toHaveText("-25.16");

  // 5.8 mm under the winding's lower face the probe point is clear of the
  // copper, but a 6.35 mm ball centred there would touch it: no value.
  await enter(page, "probe-position-x", "35");
  await enter(page, "probe-position-z", "50");
  await expect(id(page, "probe-force-touching")).toBeVisible();
  await expect(id(page, "probe-force-net-mag")).toHaveText("no data");
  await expect(id(page, "probe-inside")).toHaveCount(0);
});

test("a ball can be added, edited, fixed in direction and removed", async ({ page }) => {
  await expect(id(page, "tree-target")).toHaveCount(0);
  await expect(id(page, "ball-panel")).toHaveCount(0);
  const before = await viewportCentre(page);

  await id(page, "add-target").click();
  await expect(id(page, "tree-target")).toHaveClass(/selected/);
  await expect(id(page, "target-derived-moment")).toHaveText("1.110 A·m²");
  await expect(id(page, "target-derived-mass")).toHaveText("8.044 g");
  await expect(id(page, "target-derived-weight")).toHaveText("78.88 mN");
  await expect(id(page, "target-derived-lift")).toHaveText("0.07110 T/m");
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(false);

  // At the centre of a single coil the field is uniform to first order: no force, only weight.
  await expect(id(page, "ball-magnetic-mag")).toHaveText("0");
  await expect(id(page, "ball-net-weights")).toHaveText("1.000 × weight");

  // Off centre on the axis the coil pulls the ball back toward its middle:
  // |m| |dBz/dz| = 1.1095 A·m² × 0.18123 T/m = 201.1 mN (closed form).
  await enter(page, "target-position-z", "20");
  await expect(id(page, "ball-position")).toContainText("(0, 0, 20) mm");
  await expect(id(page, "ball-magnetic-z")).toHaveText("-201.1");

  // A fixed moment against the field is pushed out instead, and the force follows the current's sign.
  await id(page, "target-orientation-fixed").click();
  await expect(id(page, "target-direction-z")).toHaveValue("1");
  await id(page, "target-direction-−Z").click();
  await expect(id(page, "ball-magnetic-z")).toHaveText("201.1");
  await expect(id(page, "ball-moment-direction")).toHaveText("(0, 0, -1), fixed");
  await id(page, "target-orientation-free").click();
  await expect(id(page, "ball-magnetic-z")).toHaveText("-201.1");

  // A measured moment and mass replace the values from Br, density and volume.
  await id(page, "target-use-moment").check();
  await expect(id(page, "target-moment")).toHaveValue("1.11");
  await enter(page, "target-moment", "0.555");
  await expect(id(page, "target-derived-moment")).toHaveText("0.5550 A·m²");
  await expect(id(page, "target-remanence")).toBeDisabled();
  await id(page, "target-use-mass").check();
  await enter(page, "target-mass", "10");
  await expect(id(page, "target-derived-weight")).toHaveText("98.07 mN");
  await id(page, "target-use-moment").uncheck();
  await id(page, "target-use-mass").uncheck();
  await expect(id(page, "target-derived-weight")).toHaveText("78.88 mN");

  // The ball stays when another arrangement is loaded, and goes when removed.
  await id(page, "preset-select").selectOption("helmholtz");
  await expect(id(page, "tree-target")).toBeVisible();
  await id(page, "remove-target").click();
  await expect(id(page, "tree-target")).toHaveCount(0);
  await expect(id(page, "ball-panel")).toHaveCount(0);
  await expect(id(page, "status-ok")).toHaveText("Up to date");
});

test("arrows can show the net force on the ball over the slice or the workspace", async ({ page }) => {
  // Without a ball there is no force to show.
  await expect(id(page, "arrows-quantity").locator("option[value=net_force]")).toBeDisabled();

  await id(page, "preset-select").selectOption("coil-above-ball");
  await expect(id(page, "tree-target")).toBeVisible();
  await enter(page, "coil-current", "5.6706");
  await id(page, "arrows-visible").check();
  await expect(id(page, "legend-arrows")).toContainText("B arrows [mT]");
  const field = await viewportCentre(page);

  await id(page, "arrows-quantity").selectOption("net_force");
  await expect(id(page, "legend-arrows")).toHaveCount(0);
  await expect(id(page, "legend-force")).toContainText("Net force on the ball [mN] · log length");
  await expect(id(page, "legend-force")).toContainText("the force on the ball if its centre were there");
  await expect(id(page, "legend-force-max")).toContainText("× weight");
  await expect(id(page, "legend-force-meta")).toContainText("15 × 15 samples");
  // The ball has a radius: it touches the winding at more samples than lie inside the copper.
  await expect(id(page, "legend-force-touching")).toContainText("no arrow where the ball would touch a winding");
  await expect.poll(async () => (await viewportCentre(page)).equals(field)).toBe(false);

  await id(page, "arrows-quantity").selectOption("magnetic_force");
  await expect(id(page, "legend-force")).toContainText("Magnetic force on the ball [mN]");

  await id(page, "arrows-placement").selectOption("volume");
  await id(page, "arrows-quantity").selectOption("net_force");
  await expect(id(page, "legend-force-meta")).toContainText("343 arrows · 7 × 7 × 7 samples");
  await id(page, "arrows-scale").selectOption("linear");
  await expect(id(page, "legend-force-min")).toHaveText("0 (length ∝ |F|)");

  // Changing the current reweights the cached basis; moving the ball does not ask again.
  await enter(page, "coil-current", "4");
  await expect(id(page, "legend-force-meta")).toContainText("cached basis");

  // With the coil off only the weight is left: every arrow is one weight long.
  await id(page, "coil-enabled").uncheck();
  await expect(id(page, "legend-force-no-sources")).toBeVisible();
  await expect(id(page, "legend-force-max")).toHaveText("78.9 (1.00 × weight)");

  // Removing the ball returns the arrows to the field.
  await id(page, "remove-target").click();
  await expect(id(page, "arrows-quantity")).toHaveValue("field");
  await expect(id(page, "legend-force")).toHaveCount(0);
  await expect(id(page, "legend-arrows")).toBeVisible();
  await expect(id(page, "viewport-error")).toHaveCount(0);
});

test("a free ball at a field null has no force value, and the assumptions say what a force means", async ({ page }) => {
  await id(page, "preset-select").selectOption("anti-helmholtz");
  await id(page, "add-target").click();
  await expect(id(page, "ball-undefined")).toContainText("Field null");
  await expect(id(page, "ball-net-mag")).toHaveText("undefined");
  await id(page, "target-orientation-fixed").click();
  await expect(id(page, "ball-undefined")).toHaveCount(0);
  await expect(id(page, "ball-net-mag")).not.toHaveText("undefined");

  await id(page, "assumptions-button").click();
  const dialog = id(page, "assumptions-dialog");
  await expect(dialog).toContainText("Force on the ball");
  await expect(id(page, "force-statement")).toContainText("Earnshaw");
  await expect(id(page, "target-assumptions").locator("tbody tr")).toHaveCount(5);
  await expect(id(page, "target-assumptions")).toContainText("uniformly magnetised sphere");
  await expect(id(page, "target-assumptions")).toContainText("9.80665 m/s²");
});
