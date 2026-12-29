// Covers: REQ-003, REQ-031
import { expect, test } from "@playwright/test";

/**
 * F-203: a comma typed into a number box used to be dropped by the browser without a word,
 * so "2,5" became 25 and the browser called it valid. Most of the world writes a decimal
 * comma, and a ten-fold dose read from a typed comma is the worst kind of quiet mistake.
 *
 * These run on the doctor screen's own boxes, so they check the shared field as the app
 * actually uses it, not a component in isolation.
 */

const CASES: readonly { typed: string; reads: string; why: string }[] = [
  {
    typed: "2,5",
    reads: "2.5",
    why: "the ordinary case: a decimal comma mid-number",
  },
  { typed: ",5", reads: "0.5", why: "a comma first, with nothing before it" },
  {
    typed: "88,4",
    reads: "88.4",
    why: "a creatinine written the European way",
  },
  { typed: "0,125", reads: "0.125", why: "more than one decimal place" },
  {
    typed: "2,",
    reads: "2",
    why: "a comma and then nothing: the number stands as typed",
  },
];

for (const c of CASES) {
  test(`"${c.typed}" is read as ${c.reads} (${c.why})`, async ({ page }) => {
    await page.goto("/simulate");
    const dose = page.getByRole("spinbutton", { name: "Dose (mg)" }).first();
    await dose.fill("");
    await dose.pressSequentially(c.typed, { delay: 10 });
    await expect(dose).toHaveValue(c.reads);
  });
}

test("the box says a comma was read as a decimal point", async ({ page }) => {
  await page.goto("/simulate");
  const dose = page.getByRole("spinbutton", { name: "Dose (mg)" }).first();
  await dose.fill("");
  await dose.pressSequentially("2,5", { delay: 10 });
  await expect(page.getByTestId("field-comma")).toContainText(
    /comma was read as a decimal point/i,
  );
});

test("a number typed with a decimal point says nothing about commas", async ({
  page,
}) => {
  await page.goto("/simulate");
  const dose = page.getByRole("spinbutton", { name: "Dose (mg)" }).first();
  await dose.fill("");
  await dose.pressSequentially("2.5", { delay: 10 });
  await expect(dose).toHaveValue("2.5");
  await expect(page.getByTestId("field-comma")).toHaveCount(0);
});

test("the note goes when the number it explained does", async ({ page }) => {
  await page.goto("/simulate");
  const dose = page.getByRole("spinbutton", { name: "Dose (mg)" }).first();
  await dose.fill("");
  await dose.pressSequentially("2,5", { delay: 10 });
  await expect(page.getByTestId("field-comma")).toHaveCount(1);
  await dose.fill("");
  await dose.pressSequentially("7", { delay: 10 });
  await expect(dose).toHaveValue("7");
  await expect(page.getByTestId("field-comma")).toHaveCount(0);
});

test("a comma left waiting does not turn the next number into a fraction", async ({
  page,
}) => {
  // The comma belongs to the value it was typed into. Clearing the box ends the wait.
  await page.goto("/simulate");
  const dose = page.getByRole("spinbutton", { name: "Dose (mg)" }).first();
  await dose.fill("");
  await dose.pressSequentially("7,", { delay: 10 });
  await expect(dose).toHaveValue("7");
  await dose.fill("");
  await dose.fill("9");
  await expect(dose).toHaveValue("9");
});
