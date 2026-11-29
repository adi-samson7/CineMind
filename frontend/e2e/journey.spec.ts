/**
 * Real browser, real API, real database seeded with the invented test catalogue.
 * Set E2E_SCREENSHOTS=<folder> to also capture screenshots of each screen.
 */
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "correct-horse-7";

async function shot(page: Page, name: string, project: string) {
  const folder = process.env.E2E_SCREENSHOTS;
  if (folder) await page.screenshot({ path: `${folder}/${project}-${name}.png`, fullPage: false });
}

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, `horizontal overflow on ${page.url()}`).toBeLessThanOrEqual(1);
}

function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  return errors;
}

async function register(page: Page, email: string) {
  await page.goto("/register");
  await page.getByLabel("Display name").fill("Browser Tester");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/onboarding/);
}

async function openTitle(page: Page, name: string) {
  await page.getByRole("combobox", { name: "Search titles and people" }).fill(name);
  // The last option is "See all results", so the title itself comes first.
  await page.getByRole("option", { name: new RegExp(name) }).first().getByRole("button").click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

test("from sign-up to learned recommendations", async ({ page }, info) => {
  const project = info.project.name;
  const errors = watchForErrors(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await shot(page, "01-login", project);

  await register(page, `journey-${project}@example.com`);
  await page.getByRole("button", { name: "Science Fiction: neutral" }).click();
  await page.getByRole("button", { name: "Thriller: neutral" }).click();
  await shot(page, "02-onboarding", project);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("Search for movies and series you love").fill("Fourth");
  await page.getByRole("button", { name: "Select Fourth Recursion" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Show my recommendations" }).click();

  await expect(page.getByRole("heading", { name: "Continue discovering" })).toBeVisible();
  await expect(page.getByText(/% match/).first()).toBeVisible();
  await noHorizontalScroll(page);
  await shot(page, "03-home", project);

  // Rate, favourite, save and review a film.
  await openTitle(page, "Paper Memory");
  await expect(page.getByText("Why this might suit you")).toBeVisible();
  await page.getByRole("button", { name: "Rate 5 of 5" }).press("Enter");
  await expect(page.getByRole("group", { name: "Your rating: 5 of 5" })).toBeVisible();
  await page.getByRole("button", { name: "Favourite", exact: true }).click();
  await expect(page.getByRole("button", { name: "Favourite", exact: true })).toHaveAttribute("aria-pressed", "true");
  await noHorizontalScroll(page);
  await shot(page, "04-movie", project);

  const sentiment = page.getByRole("region", { name: "Audience sentiment" });
  await sentiment.scrollIntoViewIfNeeded();
  await expect(sentiment.getByRole("heading", { name: "By aspect" })).toBeVisible({ timeout: 60_000 });
  await expect(sentiment.getByRole("img", { name: /Positive .*Negative/ })).toBeVisible();
  await shot(page, "05-sentiment", project);

  await page.getByLabel("Your review").fill("A brilliant, gripping story with great characters.");
  await page.getByRole("button", { name: "Save review" }).click();
  await expect(page.getByText("Written on CineMind")).toBeVisible({ timeout: 60_000 });

  // A series: expand a season and log an episode.
  await openTitle(page, "Nine Lanterns");
  await page.getByRole("button", { name: /^Season 1/ }).click();
  await page.getByRole("checkbox", { name: "Episode 1 Episode 1: watched" }).click();
  await expect(page.getByText("1 of 8 episodes watched")).toBeVisible();
  await page.getByRole("button", { name: "Add to watchlist" }).first().click();
  await shot(page, "06-series", project);

  // Reject something.
  await openTitle(page, "Star Breaker");
  await page.getByRole("button", { name: "Dislike", exact: true }).click();
  await page.getByLabel("Explanation").fill("Too much noise");
  await page.getByRole("button", { name: "Save details" }).click();

  await page.goto("/recommendations?tab=movie");
  await expect(page.getByText(/How these are ranked/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Star Breaker" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Paper Memory" })).toHaveCount(0);
  await noHorizontalScroll(page);
  await shot(page, "07-recommendations", project);

  await page.goto("/history");
  await expect(page.getByRole("link", { name: "Paper Memory" })).toBeVisible();
  await expect(page.getByText("1/8 episodes")).toBeVisible();
  await shot(page, "08-history", project);

  await page.goto("/watchlist?tab=watching");
  await expect(page.getByRole("link", { name: "Nine Lanterns" })).toBeVisible();
  await noHorizontalScroll(page);

  await page.goto("/taste");
  await expect(page.getByText("Your entertainment personality")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Story and style patterns" })).toBeVisible();
  await noHorizontalScroll(page);
  await shot(page, "09-taste", project);
  await page.getByRole("heading", { name: "How your taste is changing" }).scrollIntoViewIfNeeded();
  await shot(page, "10-taste-charts", project);

  await page.goto("/discover");
  await page.getByLabel("Describe what you want to watch").fill("underrated Korean crime thrillers");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByText("Korean language", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /Cold Harbor Debt|Night Ledger|Eighth Alley/ }).first()).toBeVisible();
  await noHorizontalScroll(page);
  await shot(page, "11-discover", project);

  await page.getByRole("tab", { name: "Help me decide" }).click();
  await page.getByLabel("Time available (minutes)").fill("120");
  await page.getByRole("button", { name: "Help me decide" }).click();
  await expect(page.getByText("Best match for tonight")).toBeVisible();
  await shot(page, "12-decide", project);

  await page.goto("/movies");
  await expect(page.getByText(/\d+ titles/)).toBeVisible();
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Language").selectOption("ko");
  await expect(page.getByText("3 titles")).toBeVisible();
  await noHorizontalScroll(page);
  await shot(page, "13-movies", project);

  // Compare two films chosen from the comparison page.
  await page.goto("/compare");
  for (const name of ["Mortal Archive", "Titan Strike"]) {
    await page.getByLabel("Search for a title to compare").fill(name);
    await page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
  }
  await expect(page.getByText("Against your taste")).toBeVisible();
  await noHorizontalScroll(page);
  await shot(page, "14-compare", project);

  for (const tab of ["viewing", "recommender", "system"]) {
    await page.goto(`/analytics?tab=${tab}`);
    await expect(page.getByRole("heading", { level: 1, name: "Analytics" })).toBeVisible();
    await expect(page.getByRole("tabpanel").locator("h2, p").first()).toBeVisible();
    await noHorizontalScroll(page);
    await shot(page, `15-analytics-${tab}`, project);
  }

  await page.goto("/about");
  await expect(page.getByText("This product uses the TMDB API but is not endorsed or certified by TMDB.")).toBeVisible();
  await expect(page.getByRole("img", { name: /TMDB\) logo/ })).toBeVisible();

  // Layout matches the viewport.
  const sidebar = page.getByRole("navigation", { name: "Main" });
  const quickBar = page.getByRole("navigation", { name: "Quick" });
  if (project === "mobile") {
    await expect(sidebar).toBeHidden();
    await expect(quickBar).toBeVisible();
    await page.getByRole("button", { name: "Open navigation" }).click();
    await expect(page.getByRole("navigation", { name: "Mobile" })).toBeVisible();
    await shot(page, "16-drawer", project);
    await page.keyboard.press("Escape");
  } else {
    await expect(sidebar).toBeVisible();
    await expect(quickBar).toBeHidden();
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  }

  // Data export, sign out, sign back in: everything persisted.
  const download = page.waitForEvent("download");
  await page.goto("/settings?tab=account");
  await page.getByRole("link", { name: "Export my data" }).click();
  expect((await download).suggestedFilename()).toBe("cinemind-export.json");
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.getByLabel("E-mail").fill(`journey-${project}@example.com`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await openTitle(page, "Paper Memory");
  await expect(page.getByRole("group", { name: "Your rating: 5 of 5" })).toBeVisible();

  await page.goto("/settings?tab=account");
  await page.getByRole("button", { name: "Delete account" }).click();
  await page.getByRole("dialog").getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Permanently delete" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  expect(errors).toEqual([]);
});

test("keyboard users can reach content and search", async ({ page }, info) => {
  test.skip(info.project.name === "mobile", "desktop keyboard behaviour");
  await register(page, "keyboard@example.com");
  await page.getByRole("button", { name: "Finish now" }).click();
  await expect(page.getByRole("heading", { name: "Continue discovering" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  const search = page.getByRole("combobox", { name: "Search titles and people" });
  await search.focus();
  await search.pressSequentially("Glass");
  await expect(page.getByRole("option").first()).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/(movie|tv)\/\d+/);
});
