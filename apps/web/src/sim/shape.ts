/**
 * The smallest check that a reply is the shape the screen will read.
 *
 * A tester replaced one field of a server reply with something unexpected and the whole app
 * went to a stack trace, taking every typed input with it. A screen cannot be written to
 * survive every possible reply, but it can refuse one that is not the shape it expects, and
 * say so where the error belongs, with the form still filled in.
 *
 * This is deliberately shallow: it checks the handful of fields a screen reads before it
 * draws anything, not every leaf. Anything deeper that still goes wrong is caught by the
 * error boundary, which keeps the shell and its safety notices on screen.
 */

export type Shape =
  | "string"
  | "number"
  | "boolean"
  | "object"
  | "array"
  | "string[]"
  | "number[]";

function matches(value: unknown, shape: Shape): boolean {
  switch (shape) {
    case "string":
      return typeof value === "string";
    case "number":
      return typeof value === "number" && Number.isFinite(value);
    case "boolean":
      return typeof value === "boolean";
    case "object":
      return (
        typeof value === "object" && value !== null && !Array.isArray(value)
      );
    case "array":
      return Array.isArray(value);
    case "string[]":
      return Array.isArray(value) && value.every((x) => typeof x === "string");
    case "number[]":
      return (
        Array.isArray(value) &&
        value.every((x) => typeof x === "number" && Number.isFinite(x))
      );
  }
}

/**
 * The name of the first field that is missing or of the wrong type, or null when the reply
 * has every field named. A path may be nested: "plasma.p50".
 */
export function firstBadField(
  body: unknown,
  fields: Readonly<Record<string, Shape>>,
): string | null {
  if (typeof body !== "object" || body === null) return "the whole reply";
  for (const [path, shape] of Object.entries(fields)) {
    let value: unknown = body;
    for (const step of path.split(".")) {
      if (typeof value !== "object" || value === null) {
        value = undefined;
        break;
      }
      value = (value as Record<string, unknown>)[step];
    }
    if (!matches(value, shape)) return path;
  }
  return null;
}

/** What to tell the reader when a reply is not the shape this screen reads. */
export function wrongShapeMessage(field: string, what: string): string {
  return (
    `The server's answer is not the ${what} this screen reads: ${field} is missing or of the ` +
    "wrong type. Nothing you typed has been lost. This usually means the app and the demo " +
    "server are different versions: stop the server and start it again with ./demo.sh"
  );
}
