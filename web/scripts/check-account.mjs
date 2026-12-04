// The private database harness supplies a disposable login and public device code over stdin.
import { chromium } from "@playwright/test";
import { readFileSync } from "node:fs";

const { port, email, password, code } = JSON.parse(readFileSync(0, "utf8"));
const origin = "http://127.0.0.1:" + port;
const browser = await chromium.launch({
  channel: process.env.AGAMA_TEST_ACCOUNT_BROWSER,
});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(10000);
  page.on("response", (response) => {
    if (response.request().isNavigationRequest() && response.status() >= 400)
      console.error(
        "Account browser navigation returned HTTP",
        response.status(),
      );
  });
  await page.goto(origin + "/");
  await page.getByRole("link", { name: "Your account" }).click();
  await page.locator('input[name="login"]').fill(email);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await page.getByRole("heading", { name: "Your workspace" }).waitFor();
  await page.goto(origin + "/account/oauth/device/");
  await page.getByLabel("User code").fill(code);
  await page.getByRole("button", { name: "Check code" }).click();
  await page.getByText(code, { exact: true }).waitFor();
  await page.getByRole("button", { name: "Allow device" }).click();
  await page.getByRole("heading", { name: "Device decision saved" }).waitFor();
  await page.getByRole("link", { name: "Open workspace" }).click();
  await page.getByRole("link", { name: "Billing and credits" }).click();
  await page.getByRole("button", { name: "Test checkout" }).first().click();
  await page.getByRole("button", { name: "Confirm simulated payment" }).click();
  await page.getByText(/640 available credits/).waitFor();
  await page.getByRole("button", { name: "Open test billing portal" }).click();
  await page.getByRole("button", { name: "Cancel at period end" }).click();
  await page.getByText("Cancellation scheduled for the period end.").waitFor();
  console.log("BROWSER ACCOUNT AND SANDBOX BILLING FLOW PASSED");
} finally {
  await browser.close();
}
