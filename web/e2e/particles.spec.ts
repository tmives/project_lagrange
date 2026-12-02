import { expect, type Page, test } from "@playwright/test";

const id = (page: Page, testId: string) => page.getByTestId(testId);

async function enter(page: Page, testId: string, value: string) {
  await id(page, testId).fill(value);
  await id(page, testId).press("Enter");
}

/** Pixels at the middle of the 3D view, clear of the legend and the hint. */
async function viewportCentre(page: Page): Promise<Buffer> {
  const box = (await page.locator(".viewport canvas").boundingBox())!;
  const size = 320;
  return page.screenshot({
    clip: { x: box.x + (box.width - size) / 2, y: box.y + (box.height - size) / 2, width: size, height: size },
  });
}

const clockText = (page: Page) => id(page, "legend-particles-clock").innerText();

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(id(page, "probe-total-mag")).toHaveText("8.958");
  await expect(id(page, "legend-meta")).toContainText("128 × 128 samples");
});

test("particles are off until asked for, then fly, and stop where they are on pause", async ({ page }) => {
  await expect(id(page, "particles-visible")).not.toBeChecked();
  await expect(id(page, "legend-particles")).toHaveCount(0);
  await expect(id(page, "particles-play")).toBeDisabled();
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  const before = await viewportCentre(page);

  await id(page, "particles-visible").check();
  await expect(id(page, "legend-particles-title")).toHaveText("Particles · electron, 100 eV");
  await expect(id(page, "legend-particles-meta")).toContainText("200 particles");
  await expect(id(page, "legend-particles-speed")).toHaveText("5.93 Mm/s (2.0 % of c)");
  await expect(id(page, "legend-particles-orbit")).toContainText("2.56 mm radius");
  await expect(id(page, "legend-particles-timescale")).toHaveText("1 s shows 4.28 ns");
  await expect(id(page, "legend-particles-ends")).toHaveText(/^\d+ leave the workspace · \d+ hit a winding$/);
  await expect(id(page, "legend-particles-error")).toContainText(/within 0\.\d+ % of the strongest field/);
  // The slice legend already says whose field this is.
  await expect(id(page, "legend-particles-source")).toHaveCount(0);
  await expect(id(page, "viewport-error")).toHaveCount(0);

  // Playing: the clock runs and the picture keeps changing.
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(false);
  const early = await clockText(page);
  await expect.poll(() => clockText(page)).not.toBe(early);
  const frame = await viewportCentre(page);
  await expect.poll(async () => (await viewportCentre(page)).equals(frame)).toBe(false);

  // Paused: both stand still, and the particles stay on screen.
  await id(page, "particles-play").click();
  await expect(id(page, "particles-play")).toHaveText("Play");
  await expect(id(page, "legend-particles-clock")).toContainText("(paused)");
  // The frame in flight when the button was pressed is the last one drawn.
  await page.waitForTimeout(300);
  const paused = await clockText(page);
  const still = await viewportCentre(page);
  await page.waitForTimeout(700);
  expect(await clockText(page)).toBe(paused);
  expect((await viewportCentre(page)).equals(still)).toBe(true);
  expect(still.equals(before)).toBe(false);

  await id(page, "particles-play").click();
  await expect(id(page, "particles-play")).toHaveText("Pause");
  await expect.poll(() => clockText(page)).not.toBe(paused);

  await id(page, "particles-visible").uncheck();
  await expect(id(page, "legend-particles")).toHaveCount(0);
  await expect.poll(async () => (await viewportCentre(page)).equals(before)).toBe(true);
});

test("species, energy, count, start points and speed restate the particles", async ({ page }) => {
  await id(page, "particles-visible").check();
  await expect(id(page, "legend-particles-meta")).toContainText("200 particles");

  await enter(page, "particles-count", "50");
  await expect(id(page, "legend-particles-meta")).toContainText("50 particles");
  await id(page, "particles-count").fill("0");
  await expect(page.getByRole("alert")).toContainText("Between 1 and 2000");
  await id(page, "particles-count").press("Enter");
  await expect(id(page, "particles-count")).toHaveValue("50");

  // Faster playback shows more flight time per second; it does not ask the server again.
  const computed = await id(page, "legend-particles-meta").innerText();
  await id(page, "particles-speed").selectOption("2");
  await expect(id(page, "legend-particles-timescale")).toHaveText("1 s shows 8.57 ns");
  await id(page, "particles-trail").selectOption("long");
  expect(await id(page, "legend-particles-meta").innerText()).toBe(computed);

  await id(page, "particles-reseed").click();
  await expect(id(page, "legend-particles-meta")).not.toHaveText(computed);
  await expect(id(page, "legend-particles-meta")).toContainText("50 particles");
  await expect(id(page, "legend-particles-meta")).toContainText("cached basis");

  // A proton of the same energy is heavier: slower, and barely turned by this field.
  await id(page, "particles-species").selectOption("proton");
  await expect(id(page, "legend-particles-title")).toHaveText("Particles · proton, 100 eV");
  await expect(id(page, "legend-particles-speed")).toHaveText("138 km/s");
  await expect(id(page, "legend-particles-orbit")).toContainText("110 mm radius");
  await enter(page, "particles-energy", "2500");
  await expect(id(page, "legend-particles-title")).toHaveText("Particles · proton, 2.5 keV");

  // From the probe, which sits in the bore: every particle starts at the same point.
  await id(page, "particles-seeding").selectOption("probe");
  await expect(id(page, "legend-particles-meta")).toContainText("50 particles");
  // With the probe inside the copper there is nowhere to start.
  await enter(page, "probe-position-x", "40");
  await expect(id(page, "legend-particles-missing")).toContainText("50 of 50 not released");
  await expect(id(page, "legend-particles-meta")).toContainText("0 particles");
  await enter(page, "probe-position-x", "0");
  await id(page, "particles-seeding").selectOption("slice");
  await expect(id(page, "legend-particles-meta")).toContainText("50 particles");

  await id(page, "coil-enabled").uncheck();
  await expect(id(page, "legend-particles-state")).toHaveText("No active sources: particles fly straight.");
  await expect(id(page, "legend-particles-orbit")).toHaveCount(0);
  // The winding of a coil that is switched off is still in the way.
  await expect(id(page, "legend-particles-ends")).toContainText("hit a winding");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
});

test("particles follow the chosen coils in the six-coil cube, and the dialog states what they are", async ({ page }) => {
  await id(page, "preset-select").selectOption("six-coil-cube");
  await id(page, "slice-visible").uncheck();
  await id(page, "particles-visible").check();
  await expect(id(page, "legend-particles-source")).toHaveText("6 of 6 coils, combined");
  await expect(id(page, "legend-particles-meta")).toContainText("200 particles");
  // The coils sit outside the workspace: nothing to hit.
  await expect(id(page, "legend-particles-ends")).not.toContainText("winding");

  await id(page, "drive-mode-select").selectOption("uniform_x");
  await expect(id(page, "legend-particles-source")).toHaveText("2 of 6 coils, combined");
  await expect(id(page, "legend-particles-meta")).toContainText("cached basis");
  await id(page, "slice-source").selectOption("c1");
  await expect(id(page, "legend-particles-source")).toContainText("only");
  await expect(id(page, "status-ok")).toHaveText("Up to date");
  await expect(id(page, "viewport-error")).toHaveCount(0);

  await page.getByRole("button", { name: "Assumptions" }).click();
  const assumptions = id(page, "particle-assumptions");
  await expect(assumptions.locator("tbody tr")).toHaveCount(5);
  await expect(assumptions).toContainText("F = q v × B");
  await expect(id(page, "assumptions-dialog")).toContainText("test charge");
});
