import { useEffect, useState } from "react";

/**
 * The resolved value of design tokens, kept in step with the light and dark themes.
 *
 * WebGL cannot read a CSS custom property: it needs a colour. Resolving the same tokens the
 * rest of the page uses keeps the 3D body and the flat body map one palette rather than two,
 * so a tissue is the same colour whichever view is open, and the contrast the token check
 * measured is the contrast on the canvas.
 */
export function useTokenColors(
  names: readonly string[],
): Record<string, string> {
  const key = names.join(",");
  const [colors, setColors] = useState<Record<string, string>>({});

  useEffect(() => {
    const read = () => {
      const style = getComputedStyle(document.documentElement);
      const next: Record<string, string> = {};
      for (const n of key.split(","))
        next[n] = style.getPropertyValue(n).trim();
      setColors((prev) => {
        const same =
          Object.keys(next).length === Object.keys(prev).length &&
          Object.entries(next).every(([k, v]) => prev[k] === v);
        return same ? prev : next;
      });
    };
    read();
    // The theme is a class on the document element, so watching that one attribute catches
    // every switch, including the one the system makes when the user changes it in the OS.
    const mo = new MutationObserver(read);
    mo.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });
    return () => mo.disconnect();
  }, [key]);

  return colors;
}
