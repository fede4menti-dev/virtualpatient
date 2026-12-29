import type { Meta, StoryObj } from "@storybook/react-vite";

import CASES from "../../../../packages/reporting/tests/display_cases.json";
import { formatNumber, formatQuantity, formatUnit } from "../ui/format";

/**
 * The screen's formatter, run over the cases the report's Python formatter is held to.
 *
 * Each row shows what this screen writes and, beside it, what the shared file says the
 * report writes. The two are compared by apps/web/e2e-storybook/format-agreement.spec.ts,
 * and the Python side is held to the same file by packages/reporting/tests/test_display.py.
 * No side grades its own homework: format.ts has never seen the expected strings, and the
 * expected strings are not derived from it.
 */

const meta: Meta = { title: "Values/Formatter agreement" };
export default meta;

const cases = CASES as unknown as {
  number: [number, string][];
  unit: [string, string][];
  quantity: [number, string, string][];
};

export const SharedCases: StoryObj = {
  render: () => (
    <table className="vp-table" data-testid="format-cases">
      <caption className="text-left font-semibold">
        What this screen's formatter makes of the shared cases
      </caption>
      <thead>
        <tr>
          <th scope="col" className="px-3 text-left">
            Case
          </th>
          <th scope="col" className="px-3 text-left">
            Input
          </th>
          <th scope="col" className="px-3 text-left">
            This screen writes
          </th>
          <th scope="col" className="px-3 text-left">
            The report writes
          </th>
        </tr>
      </thead>
      <tbody>
        {cases.number.map(([value, expected], i) => (
          <tr key={`number-${i}`}>
            <td className="px-3">number</td>
            <td className="px-3 font-mono text-xs">{JSON.stringify(value)}</td>
            <td
              className="px-3"
              data-case={`number:${i}`}
              data-expected={expected}
            >
              {formatNumber(value)}
            </td>
            <td className="px-3">{expected}</td>
          </tr>
        ))}
        {cases.unit.map(([raw, expected], i) => (
          <tr key={`unit-${i}`}>
            <td className="px-3">unit</td>
            <td className="px-3 font-mono text-xs">{raw}</td>
            <td
              className="px-3"
              data-case={`unit:${i}`}
              data-expected={expected}
            >
              {formatUnit(raw)}
            </td>
            <td className="px-3">{expected}</td>
          </tr>
        ))}
        {cases.quantity.map(([value, raw, expected], i) => (
          <tr key={`quantity-${i}`}>
            <td className="px-3">quantity</td>
            <td className="px-3 font-mono text-xs">
              {JSON.stringify(value)} {raw}
            </td>
            <td
              className="px-3"
              data-case={`quantity:${i}`}
              data-expected={expected}
            >
              {formatQuantity(value, raw)}
            </td>
            <td className="px-3">{expected}</td>
          </tr>
        ))}
      </tbody>
    </table>
  ),
};
